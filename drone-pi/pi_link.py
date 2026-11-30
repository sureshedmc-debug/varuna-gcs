#!/usr/bin/env python3
"""The drone Pi's link for the app: same network first, Tailscale second.

The VARUNA GCS desktop app talks to the drone at http://127.0.0.1:8000 (its
settings file is locked). This small program sits on that port and passes every
connection - the API, the live video, the websocket - straight through to the
drone Pi's own backend on port 8000, over the best road it can find:

  1. the SAME NETWORK (Wi-Fi / hotspot): the Pi's local address. Found from what
     Tailscale already knows about the Pi's local address, the last one that
     worked (pi_lan.txt), varuna-drone.local, and - if none answer - by asking
     every address on the laptop's own networks.
  2. TAILSCALE (varuna-drone, 100.x) when the Pi isn't on the same network.

It re-checks every few seconds. When the road changes (the laptop joins the Pi's
Wi-Fi, or leaves it), the open connections are closed so the app reconnects at
once over the new one.

    py pi_link.py            run the link (Ctrl+C stops it)
    py pi_link.py --check    find the Pi once, print where, exit 0 (found) or 1

Settings (environment, all optional):
    VARUNA_PI_NAME   Tailscale name of the Pi            (default varuna-drone)
    VARUNA_PI_LAN    the Pi's local address, tried first (e.g. 192.168.1.40)
    VARUNA_PI_PORT   the Pi backend's port               (default 8000)
    VARUNA_LINK_PORT the port the app uses on this laptop (default 8000)
"""
import asyncio
import concurrent.futures
import ipaddress
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PI_NAME = os.environ.get("VARUNA_PI_NAME", "varuna-drone")
PI_PORT = int(os.environ.get("VARUNA_PI_PORT", "8000"))
LINK_PORT = int(os.environ.get("VARUNA_LINK_PORT", "8000"))
LAN_FILE = os.path.join(HERE, "pi_lan.txt")
STATUS_FILE = os.path.join(HERE, "pi_link_status.json")
CHECK_S = 5.0          # how often the road is re-checked
SCAN_EVERY_S = 30.0    # the full local-network sweep, when nothing else answers
PING_TIMEOUT_S = 1.5
TS_EXE = (r"C:\Program Files\Tailscale\tailscale.exe", r"C:\Program Files (x86)\Tailscale\tailscale.exe",
          "/usr/bin/tailscale", "/usr/local/bin/tailscale")


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def is_private(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    # 100.64/10 is Tailscale's own range: not "the same network"
    return a.version == 4 and a.is_private and not a.is_loopback and a not in ipaddress.ip_network("100.64.0.0/10")


def is_pi(host, timeout=PING_TIMEOUT_S):
    """True if the drone backend answers on host:PI_PORT."""
    try:
        with urllib.request.urlopen(f"http://{host}:{PI_PORT}/api/ping", timeout=timeout) as r:
            data = json.loads(r.read(2000) or b"{}")
        return str(data.get("vehicle", "")).lower() == "drone"
    except Exception:
        return False


def tailscale_view():
    """(tailscale ip, local ip Tailscale reaches it by or None, online) for the Pi."""
    exe = next((p for p in TS_EXE if os.path.exists(p)), "tailscale")
    try:
        out = subprocess.run([exe, "status", "--json"], capture_output=True, timeout=6, text=True,
                             encoding="utf-8", errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        data = json.loads(out.stdout or "{}")
    except Exception:
        return None, None, False
    want = PI_NAME.lower()
    for node in (data.get("Peer") or {}).values():
        name = str(node.get("DNSName") or "").split(".")[0].lower() or str(node.get("HostName") or "").lower()
        if name != want:
            continue
        ts_ip = next((ip for ip in node.get("TailscaleIPs") or [] if ":" not in ip), None)
        cur = str(node.get("CurAddr") or "")            # "10.174.188.194:41641" when direct
        local = cur.rsplit(":", 1)[0].strip("[]") if cur else ""
        return ts_ip, (local if is_private(local) else None), bool(node.get("Online"))
    return None, None, False


def my_networks():
    """The laptop's own IPv4 /24 networks (Wi-Fi, hotspot, Ethernet), not Tailscale."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:  # the address used to reach the outside world
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    nets, seen = [], set()
    for ip in ips:
        if is_private(ip):
            net = ipaddress.ip_network(ip + "/24", strict=False)
            if net not in seen:
                seen.add(net)
                nets.append((net, ip))
    return nets


def sweep():
    """Ask every address on the laptop's own networks; the first drone backend wins."""
    def port_open(ip):
        try:
            with socket.create_connection((ip, PI_PORT), timeout=0.4):
                return ip
        except OSError:
            return None
    for net, mine in my_networks():
        hosts = [str(h) for h in net.hosts() if str(h) != mine]
        with concurrent.futures.ThreadPoolExecutor(64) as pool:
            open_ = [ip for ip in pool.map(port_open, hosts) if ip]
        for ip in open_:
            if is_pi(ip):
                return ip
    return None


class Finder:
    """Keeps `best` = (host, "lan"|"tailscale") pointing at the Pi."""

    def __init__(self):
        self.best = None
        self.lock = threading.Lock()
        self.last_scan = 0.0
        self.changed = None   # set by the server: called when the road changes

    def saved_lan(self):
        try:
            return open(LAN_FILE, encoding="utf-8").read().strip() or None
        except OSError:
            return None

    def save_lan(self, ip):
        if ip != self.saved_lan():
            try:
                with open(LAN_FILE, "w", encoding="utf-8") as f:
                    f.write(ip + "\n")
            except OSError:
                pass

    def find_lan(self, ts_local):
        tried = []
        mdns = None
        try:
            mdns = socket.gethostbyname(PI_NAME + ".local")
        except OSError:
            pass
        for ip in (os.environ.get("VARUNA_PI_LAN"), ts_local, self.saved_lan(), mdns,
                   (self.best[0] if self.best and self.best[1] == "lan" else None)):
            if ip and ip not in tried and is_private(ip):
                tried.append(ip)
                if is_pi(ip):
                    return ip
        if time.time() - self.last_scan >= SCAN_EVERY_S:
            self.last_scan = time.time()
            return sweep()
        return None

    def check(self):
        ts_ip, ts_local, ts_online = tailscale_view()
        lan = self.find_lan(ts_local)
        if lan:
            self.save_lan(lan)
            best = (lan, "lan")
        else:
            best = None
            for host in (ts_ip, PI_NAME):
                if host and is_pi(host, timeout=3):
                    best = (host, "tailscale")
                    break
        with self.lock:
            old, self.best = self.best, best
        if best != old:
            if best:
                road = "the same network" if best[1] == "lan" else "Tailscale"
                log(f"Drone Pi reached over {road}: {best[0]}:{PI_PORT}")
            else:
                log("Drone Pi not found (same network or Tailscale) - is it powered and on Wi-Fi?")
            if self.changed:
                self.changed()
        try:
            with open(STATUS_FILE, "w", encoding="utf-8") as f:
                json.dump({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "host": best[0] if best else None,
                           "road": best[1] if best else None, "tailscale_ip": ts_ip,
                           "tailscale_online": ts_online}, f)
        except OSError:
            pass
        return best

    def run(self):
        while True:
            try:
                self.check()
            except Exception as e:  # never let the checker die
                log(f"check failed: {e}")
            time.sleep(CHECK_S)


async def pipe(reader, writer):
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except (ConnectionError, OSError, asyncio.CancelledError):
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def serve(finder):
    loop = asyncio.get_running_loop()
    open_conns = set()

    def drop_all():  # the road changed: make the app reconnect over the new one
        def close():
            for w in list(open_conns):
                try:
                    w.close()
                except Exception:
                    pass
        loop.call_soon_threadsafe(close)
    finder.changed = drop_all

    async def handle(c_reader, c_writer):
        with finder.lock:
            best = finder.best
        if not best:
            c_writer.close()
            return
        try:
            p_reader, p_writer = await asyncio.wait_for(asyncio.open_connection(best[0], PI_PORT), 4)
        except (OSError, asyncio.TimeoutError):
            c_writer.close()
            # that road just failed: look again now instead of waiting for the next check
            loop.run_in_executor(None, finder.check)
            return
        for s in (c_writer, p_writer):
            sock = s.get_extra_info("socket")
            if sock is not None:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # video: no batching delay
        open_conns.update((c_writer, p_writer))
        try:
            await asyncio.gather(pipe(c_reader, p_writer), pipe(p_reader, c_writer))
        finally:
            open_conns.discard(c_writer)
            open_conns.discard(p_writer)

    server = await asyncio.start_server(handle, "127.0.0.1", LINK_PORT)
    log(f"App link ready on 127.0.0.1:{LINK_PORT} -> drone Pi (same network first, Tailscale second)")
    async with server:
        await server.serve_forever()


def main():
    finder = Finder()
    if "--check" in sys.argv:
        best = finder.check()
        print(json.dumps({"host": best[0], "road": best[1]} if best else {"host": None}))
        sys.exit(0 if best else 1)
    try:
        socket.create_connection(("127.0.0.1", LINK_PORT), timeout=0.5).close()
        log(f"Port {LINK_PORT} is already in use on this laptop (the phone backend?). Close it first.")
        sys.exit(2)
    except OSError:
        pass
    finder.check()
    threading.Thread(target=finder.run, daemon=True).start()
    try:
        asyncio.run(serve(finder))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
