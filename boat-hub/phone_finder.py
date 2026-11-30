"""Find the boat phone on the SAME network first, Tailscale only as the fallback.

The boat phone (VARUNA Boat Link) lists its addresses on its status page
(http://<phone>:8080/ : "ADDRESSES ... 192.168.0.53 (wlan0) ..."). Every few seconds
this reads that page through whatever address works now (the configured one - usually
the Tailscale name - or the last good one), tries each local-network address it lists,
and also looks on this laptop's own Wi-Fi network for a Boat Link. A local address
that answers is used for the video, the ESP32 and the Pixhawk's MAVLink (direct,
fast); when none answers it falls back to the configured address (Tailscale).

Why: on a phone hotspot or a shared Wi-Fi the direct path is ~10 ms; Tailscale can
end up on a relay server abroad (seconds), and then the Pixhawk heartbeat arrives late.
"""
import concurrent.futures as cf
import ipaddress
import re
import socket
import threading
import time
from urllib.parse import urlparse

import requests

PORT = 8080
CHECK_S = 5.0                 # how often to look again
LOCAL_TIMEOUT_S = 1.2         # a local address must answer this fast
ADDR_RE = re.compile(r"(\d{1,3}(?:\.\d{1,3}){3})\s+\(([\w.-]+)\)")
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
MOBILE_IFACES = ("ccmni", "rmnet", "tun", "ppp", "pdp", "v4-", "clat", "dummy", "lo")


def local_candidates(page_text):
    """The phone's own same-network addresses from its status page (Wi-Fi and its hotspot)."""
    out = []
    for ip, iface in ADDR_RE.findall(page_text or ""):
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if a in TAILSCALE or a.is_loopback or not a.is_private:
            continue
        if iface.lower().startswith(MOBILE_IFACES):
            continue
        if ip not in out:
            out.append(ip)
    return out


def my_networks():
    """This laptop's IPv4 /24 networks (Wi-Fi / Ethernet), not Tailscale."""
    ips = []
    try:
        import psutil                                # the real adapters that are up (Wi-Fi, Ethernet)
        up = {k for k, v in psutil.net_if_stats().items() if v.isup}
        ips = [a.address for k, v in psutil.net_if_addrs().items() if k in up
               for a in v if a.family == socket.AF_INET]
    except Exception:
        try:
            ips = [i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
        except OSError:
            pass
    nets = set()
    for ip in ips:
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if a.is_private and a not in TAILSCALE and not a.is_loopback and not a.is_link_local:
            nets.add(ipaddress.ip_network(f"{ip}/24", strict=False))
    return sorted(nets, key=str)


def is_boat_link(host, timeout=LOCAL_TIMEOUT_S):
    """(True, seconds) if VARUNA Boat Link answers at host:8080."""
    t = time.time()
    try:
        r = requests.get(f"http://{host}:{PORT}/status.json", timeout=timeout)
        ok = r.ok and "VARUNA Boat Link" in r.text
        return ok, time.time() - t
    except requests.RequestException:
        return False, None


def _port_open(ip, timeout=0.4):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        s.connect((ip, PORT))
        return True
    except OSError:
        return False
    finally:
        s.close()


class PhoneFinder:
    """host(): the address to use for the boat phone right now."""

    def __init__(self, configured_url_fn, on_change=None, log=None, scan=True):
        self.configured_url_fn = configured_url_fn   # the config's phone_url (Tailscale name or a fixed IP)
        self.on_change = on_change                   # callback(old_host, new_host, how)
        self.log = log or (lambda text, level="info": None)
        self.scan = scan
        self.lock = threading.Lock()
        self.local = None            # a same-network address that answered
        self.known = []              # addresses the phone listed last time
        self.how = "configured"
        self.last_scan = 0.0
        self.rtt = None
        threading.Thread(target=self._run, daemon=True, name="phone-finder").start()

    # --- what the rest of the hub uses
    def configured_host(self):
        return urlparse(self.configured_url_fn()).hostname or "boat-phone"

    def host(self):
        with self.lock:
            return self.local or self.configured_host()

    def url(self):
        u = urlparse(self.configured_url_fn())
        port = u.port or PORT
        return f"{u.scheme or 'http'}://{self.host()}:{port}"

    def status(self):
        with self.lock:
            return {"host": self.local or self.configured_host(), "local": self.local, "via": self.how,
                    "phone_addresses": list(self.known), "rtt_ms": None if self.rtt is None else round(self.rtt * 1000)}

    # --- the search
    def _set(self, local, how):
        with self.lock:
            old = self.local or self.configured_host()
            self.local, self.how = local, how
            new = self.local or self.configured_host()
        if new != old:
            if local:
                self.log(f"Boat phone found on the same network at {local}: using it directly (fast)", "ok")
            else:
                self.log(f"Boat phone not reachable on the local network: using {new} (Tailscale)", "warn")
            if self.on_change:
                try:
                    self.on_change(old, new, how)
                except Exception:
                    pass

    def _read_addresses(self):
        """The phone's address list, read through any address that works."""
        tried = []
        with self.lock:
            first = [self.local] if self.local else []
        for h in first + [self.configured_host()] + [a for a in self.known if a not in first]:
            if not h or h in tried:
                continue
            tried.append(h)
            try:
                r = requests.get(f"http://{h}:{PORT}/", timeout=4 if h == self.configured_host() else LOCAL_TIMEOUT_S)
                if r.ok and "Boat Link" in r.text:
                    return local_candidates(r.text)
            except requests.RequestException:
                continue
        return None

    def _scan_my_networks(self):
        """Look for Boat Link on this laptop's own /24 networks (the phone's page wasn't readable)."""
        hosts = [str(h) for net in my_networks() for h in net.hosts()]
        if not hosts or len(hosts) > 1024:
            return []
        with cf.ThreadPoolExecutor(64) as ex:
            open_ = [ip for ip, ok in zip(hosts, ex.map(_port_open, hosts)) if ok]
        return [ip for ip in open_ if is_boat_link(ip)[0]]

    def check_once(self):
        cands = self._read_addresses()
        if cands is not None:
            with self.lock:
                self.known = cands
        else:
            cands = list(self.known)
        best = None
        for ip in cands:
            ok, dt = is_boat_link(ip)
            if ok and (best is None or dt < best[1]):
                best = (ip, dt)
        how = "phone's list"
        if best is None and self.scan and time.time() - self.last_scan > 30:
            self.last_scan = time.time()
            for ip in self._scan_my_networks():
                ok, dt = is_boat_link(ip)
                if ok and (best is None or dt < best[1]):
                    best, how = (ip, dt), "network scan"
        if best:
            with self.lock:
                self.rtt = best[1]
            self._set(best[0], how)
        else:
            self._set(None, "configured")
        return best

    def _run(self):
        time.sleep(0.5)
        while True:
            try:
                ip = urlparse(self.configured_url_fn()).hostname or ""
                try:
                    a = ipaddress.ip_address(ip)
                    fixed_local = a.is_private and a not in TAILSCALE
                except ValueError:
                    fixed_local = False
                if fixed_local:
                    self._set(None, "configured")      # a local IP was set by hand: use it as it is
                else:
                    self.check_once()
            except Exception as e:
                self.log(f"Phone finder: {e}", "warn")
            time.sleep(CHECK_S)
