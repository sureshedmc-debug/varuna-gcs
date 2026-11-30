"""
Drone camera: 1280x720, served to the app as H.264 (camera module) or MJPEG.

One capture process feeds every viewer. It is the lightest way to get 720p
out of a Raspberry Pi 3:

  * Pi camera module (CSI) → rpicam-vid (or libcamera-vid on older OS) with the
    Pi's hardware H.264 encoder (camera_codec = h264, the default): about a
    third of MJPEG's bandwidth and half its CPU. The app decodes it in the
    browser (WebCodecs) from /api/camera/h264. camera_codec = mjpeg makes
    rpicam-vid encode MJPEG instead.
  * USB webcam  → with camera_codec = h264, 640x480 @ 30 fps into the Pi's
    hardware H.264 encoder: GStreamer's v4l2h264enc fed by the webcam's MJPEG
    when gst-launch-1.0 is installed, else ffmpeg h264_v4l2m2m on its raw YUYV.
    ~1000 kbit/s, no B-frames, SPS/PPS + IDR every 15 frames. No CPU encoding,
    low bandwidth, and the same low-delay player as the camera module.
    Without that encoder, or with camera_codec = mjpeg, ffmpeg asks the camera
    for its own MJPEG at 1280x720/30 and copies the frames through untouched;
    if it can't do MJPEG at that size, raw YUYV that ffmpeg encodes (heavier),
    then 640x480.
  * url  → a phone (or IP camera) on the drone sending video over the network,
    e.g. the VARUNA Cam app at http://<phone IP>:8080/video (camera_url).
    With camera_codec = h264, VARUNA Cam's H.264 stream (/h264 next to /video)
    is used: the phone's hardware encoder, smooth at 720p30 in 2-3 Mbit/s, its
    bitrate fitted to the Wi-Fi by the phone. Otherwise, or if the phone has no
    /h264 (older VARUNA Cam, IP cameras), its MJPEG. Either passes straight
    through; nothing runs but an HTTP read, so it works on a laptop backend too
    (see phone-link/README.md).
  * test → a generated test picture (laptop testing / no camera), in H.264 or
    MJPEG like the camera module.

Every H.264 frame also goes, as it is, to the ground station PC as RTP over
UDP port 5000 (RtpSender below; the PC subscribes by saying hello), so the
app's feed and the PC's detector share one hardware encode.

With H.264, /video_feed and /api/camera/snapshot still get JPEGs: while
someone watches /video_feed (browsers without WebCodecs) ffmpeg decodes the
stream to JPEGs, and a snapshot decodes the latest keyframe.

camera_source "auto" (the default) uses whichever camera is there: the phone
if camera_url is set, else the camera module if one is connected, else the USB
webcam. If the one in use fails
or is unplugged it switches to the other by itself, and changing
camera_source or camera_quality live (System → Live tuning in the app)
restarts the capture with the new setting.

An MJPEG process's output is a stream of JPEGs; each frame is cut out at its
start (FFD8) and end (FFD9) markers. An H.264 one is cut into frames at its NAL
units (H264Splitter). The latest frames are kept for every viewer. If the
process dies (camera unplugged), it is restarted every few seconds.
"""

import glob
import json
import logging
import os
import shutil
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import stabilize
from config import video_settings

log = logging.getLogger("drone.camera")

SOI, EOI = b"\xff\xd8", b"\xff\xd9"
STALL_S = 10          # restart a capture process that sends nothing for this long (while starting)
PROC_STALL_S = 1.0    # ...or, once its frames were flowing, that goes quiet this long
RETRY_S = 0.5         # a capture that ended: start it again after this
NO_CAMERA_RETRY_S = 1.0  # no camera / every setting failed: look again after this
H264_RETRY_S = 15     # on an MJPEG fallback after H.264 worked: go back to try H.264 this often
                      # (the ground station's RTP stream is H.264 only)
IDLE_S = 30           # camera off this long after the last viewer left (less heat); back on in ~2 s
START_WAIT_S = 8      # how long a snapshot waits for the camera to come out of standby
PHONE_PROBE_S = 1.0   # the phone camera's server must accept a connection this fast
PHONE_SCAN_AFTER_S = 6   # silent this long: look for the phone at another address (DHCP gave it a new one)
PHONE_SCAN_EVERY_S = 15
DISCOVERY_PORT = 47800   # VARUNA Cam (2.5+) answers "VARUNA_CAM?" here with where its video is
PHONE_ASK_EVERY_S = 1.0  # no video: ask the phone's last addresses this often
PHONE_SWEEP_EVERY_S = 3.0  # nobody answers there: ask every address on this computer's networks this often


def _looks_like_varuna_cam(ip, port):
    """VARUNA Cam's /status answers with its state and an h264 section."""
    try:
        with socket.create_connection((ip, port), timeout=1.0):
            pass
        with urllib.request.urlopen(f"http://{ip}:{port}/status", timeout=2.0) as r:
            body = r.read(4096)
        return b'"state"' in body and b'"h264"' in body
    except (OSError, ValueError):
        return False


def _own_ips():
    ips = set()
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    return ips


def discover_phones(timeout=0.7, ask=(), sweep=False):
    """The VARUNA Cams that answer "VARUNA_CAM?" (VARUNA Cam 2.5+), as [(ip, port)].

    Asks the addresses in `ask` directly (again every 0.25 s: a phone saving
    power on Wi-Fi can miss one), broadcasts on this computer's networks (some
    hotspots, like Android's, drop broadcasts), and with `sweep` also asks every
    address on those networks once — 254 tiny packets each, which finds the phone
    wherever DHCP put it. Without `sweep` it returns as soon as one in `ask` answers."""
    found = []
    nets = _local_networks()
    again = list(ask) + [f"{b}.255" for b in nets] + ["255.255.255.255"]
    once = []
    if sweep:
        own = _own_ips()
        once = [f"{b}.{n}" for b in nets for n in range(1, 255)
                if f"{b}.{n}" not in own and f"{b}.{n}" not in ask]
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return found
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if hasattr(socket, "SIO_UDP_CONNRESET"):
            # Windows: an address with nothing listening ("port unreachable")
            # must not make the next receive fail.
            s.ioctl(socket.SIO_UDP_CONNRESET, False)
        s.bind(("0.0.0.0", 0))
        s.settimeout(0.05)

        def send(targets):
            for t in targets:
                try:
                    s.sendto(b"VARUNA_CAM?", (t, DISCOVERY_PORT))
                except OSError:
                    pass

        send(again)
        send(once)
        end = time.time() + timeout
        resend = time.time() + 0.25
        while time.time() < end:
            if time.time() >= resend:
                send(again)
                resend = time.time() + 0.25
            try:
                data, (ip, _port) = s.recvfrom(1024)
            except (socket.timeout, ConnectionResetError):
                continue
            except OSError:
                break
            try:
                info = json.loads(data.decode("utf-8", "replace"))
            except ValueError:
                continue
            if isinstance(info, dict) and info.get("varuna_cam"):
                item = (ip, int(info.get("port") or 8080))
                if item not in found:
                    found.append(item)
                if not sweep and ip in ask:
                    break
    finally:
        s.close()
    return found


def known_phones():
    """The phones VARUNA Cam may run on, best first: the ones you named
    (VARUNA_PHONE_IPS, from phone-link's phone_ip.txt), then every NetBird peer
    this computer can see. Over NetBird the phone needs no shared Wi-Fi with
    the laptop at all - each is asked directly at its 100.x address."""
    raw = os.environ.get("VARUNA_PHONE_IPS", "")
    out = [ip for ip in raw.replace(",", " ").split() if ip]
    try:
        import netbird
        for ip in netbird.phone_ips():
            if ip not in out:
                out.append(ip)
    except Exception:                      # noqa: BLE001 - no NetBird here: Wi-Fi as before
        pass
    return out


def _local_networks():
    """The /24 networks this computer is on now ("10.247.245"), main one first."""
    ips = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))     # no packet is sent: this only picks the main interface
            ips.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        ips += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    nets = []
    for ip in ips:
        if ip.startswith(("127.", "169.254.")):
            continue
        base = ip.rsplit(".", 1)[0]
        if base not in nets:
            nets.append(base)
    return nets


def _port_open(ip, port):
    # A phone saving power on Wi-Fi can miss the first try: give it two.
    for timeout in (1.0, 1.5):
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                return True
        except OSError:
            pass
    return False


def find_phone(port, near):
    """The address of a VARUNA Cam on the network of `near` or on any network
    this computer is on now (the laptop may have moved to another Wi-Fi or a
    hotspot with the phone), or None."""
    parts = str(near).split(".")
    old = ".".join(parts[:3]) if len(parts) == 4 and all(p.isdigit() for p in parts) else None
    local = _local_networks()
    # Only networks this computer is on (the old one first if it still is).
    bases = ([old] if old in local else []) + [b for b in local if b != old]
    if not bases and old:
        bases = [old]
    for base in bases:
        ips = [f"{base}.{i}" for i in range(1, 255) if f"{base}.{i}" != near]
        with ThreadPoolExecutor(64) as ex:
            open_ = [ip for ip, ok in zip(ips, ex.map(lambda ip: _port_open(ip, port), ips)) if ok]
        # Only the few that answer get the (slower) VARUNA Cam check.
        for ip in open_:
            if _looks_like_varuna_cam(ip, port) or _looks_like_varuna_cam(ip, port):
                return ip
    return None
ENCODE_LAG_S = 0.1    # camera module: exposure → encoded frame on the pipe (ISP + encoder, roughly)
CSI_CHECK_S = 30      # how long a "camera module there or not" answer is trusted
FAILED_SKIP_S = 60    # auto: after a camera fails every setting, prefer the other one this long
H264_KEEP = 120       # H.264 frames kept for viewers (a few seconds)
JPEG_DEMAND_S = 10    # H.264: keep decoding it to JPEG for /video_feed this long after the last request
START4 = b"\x00\x00\x00\x01"
URL_CMD = "<url>"     # marks a "capture command" that is an HTTP MJPEG stream, not a process
URL_H264_CMD = "<url-h264>"   # … an HTTP H.264 (Annex-B) stream from VARUNA Cam
PHONE_ENCODE_LAG_S = 0.05     # phone: exposure → H.264 frame on the network (encoder), roughly

# Standard JPEG Huffman tables (ITU-T T.81, Annex K.3). Many USB webcams leave
# them out of their MJPEG frames ("AVI1" style); browsers usually cope, but
# image viewers and some decoders don't, so missing tables are put back.
_BITS_DC_L = [0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0]
_VALS_DC = list(range(12))
_BITS_DC_C = [0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0]
_BITS_AC_L = [0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 0x7D]
_VALS_AC_L = bytes.fromhex(
    "01020300041105122131410613516107227114328191a1082342b1c11552d1f0"
    "2433627282090a161718191a25262728292a3435363738393a43444546474849"
    "4a535455565758595a636465666768696a737475767778797a83848586878889"
    "8a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5"
    "c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8"
    "f9fa")
_BITS_AC_C = [0, 2, 1, 2, 4, 4, 3, 4, 7, 5, 4, 4, 0, 1, 2, 0x77]
_VALS_AC_C = bytes.fromhex(
    "000102031104052131061241510761711322328108144291a1b1c109233352f0"
    "156272d10a162434e125f11718191a262728292a35363738393a434445464748"
    "494a535455565758595a636465666768696a737475767778797a828384858687"
    "88898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3"
    "c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae2e3e4e5e6e7e8e9eaf2f3f4f5f6f7f8"
    "f9fa")


def _dht_segment():
    body = b""
    for cls_id, bits, vals in ((0x00, _BITS_DC_L, bytes(_VALS_DC)), (0x01, _BITS_DC_C, bytes(_VALS_DC)),
                               (0x10, _BITS_AC_L, _VALS_AC_L), (0x11, _BITS_AC_C, _VALS_AC_C)):
        assert sum(bits) == len(vals), "corrupt Huffman table"
        body += bytes([cls_id]) + bytes(bits) + vals
    return b"\xff\xc4" + (len(body) + 2).to_bytes(2, "big") + body


DHT = _dht_segment()


def ensure_dht(frame):
    """Insert the standard Huffman tables if the frame has none (before start-of-scan)."""
    sos = frame.find(b"\xff\xda")
    if sos == -1 or frame.find(b"\xff\xc4", 0, sos) != -1:
        return frame
    return frame[:2] + DHT + frame[2:]


def iter_jpegs(stream, stop):
    """JPEG frames from an MJPEG byte stream, cut at their FFD8 / FFD9 markers."""
    buf = bytearray()
    while not stop.is_set():
        chunk = stream.read(65536)
        if not chunk:
            return
        buf += chunk
        while True:
            start = buf.find(SOI)
            if start == -1:
                buf.clear()
                break
            end = buf.find(EOI, start + 2)
            if end == -1:
                if start:
                    del buf[:start]
                if len(buf) > 8_000_000:   # garbage; resync
                    buf.clear()
                break
            frame = bytes(buf[start:end + 2])
            del buf[:end + 2]
            yield frame


def h264_codec_string(sps):
    """The WebCodecs name of the stream ("avc1.PPCCLL") from its SPS NAL unit
    (without start code): profile, constraint flags and level."""
    return "avc1." + bytes(sps[1:4]).hex().upper()


class H264Splitter:
    """Cuts an Annex-B H.264 byte stream into frames (access units) and calls
    on_frame(data, keyframe, sps) for each, data with 4-byte start codes. A
    frame is only known to be complete when the next one starts, so each is
    handed on one frame late."""

    def __init__(self, on_frame):
        self.on_frame = on_frame
        self.buf = bytearray()
        self.scan = 3            # where the search for the next start code resumes
        self.synced = False
        self.nals = []           # the frame being collected
        self.has_slice = False
        self.key = False
        self.sps = None
        self.frames = 0

    def feed(self, chunk):
        buf = self.buf
        buf += chunk
        if not self.synced:
            i = buf.find(b"\x00\x00\x01")
            if i == -1:
                del buf[:max(0, len(buf) - 2)]
                return
            del buf[:i]
            self.synced, self.scan = True, 3
        # buf starts at a 3-byte start code; each one after it ends a NAL unit.
        while True:
            j = buf.find(b"\x00\x00\x01", self.scan)
            if j == -1:
                # VARUNA Cam 2.2 ends each frame with an access-unit delimiter: the
                # frame is complete now, no need to wait for the next one to start.
                if self.has_slice and len(buf) > 3 and buf[3] & 0x1F == 9:
                    self._emit()
                self.scan = max(3, len(buf) - 3)
                if len(buf) > 8_000_000:              # garbage: resync
                    buf.clear()
                    self.synced = False
                return
            # Trailing zeros belong to the next start code (00 00 00 01) or are padding.
            self._nal(bytes(buf[3:j]).rstrip(b"\x00"))
            del buf[:j]
            self.scan = 3

    def _nal(self, nal):
        if not nal:
            return
        kind = nal[0] & 0x1F
        is_slice = kind in (1, 5)
        # A new frame starts at an SEI / SPS / PPS / AUD, or at a slice that begins
        # a picture (first_mb_in_slice = 0, so its first bit is 1).
        if self.has_slice and (kind in (6, 7, 8, 9) or (is_slice and len(nal) > 1 and nal[1] & 0x80)):
            self._emit()
        if kind == 9:
            return                                    # AUDs are dropped
        if kind == 7:
            self.sps = nal
        self.nals.append(START4 + nal)
        if is_slice:
            self.has_slice = True
            self.key = self.key or kind == 5

    def flush(self):
        """What has come so far ends a frame (its writer went quiet): hand it on
        now instead of one frame later, when the next one starts."""
        buf = self.buf
        if self.synced and len(buf) > 3:
            self._nal(bytes(buf[3:]).rstrip(b"\x00"))
            buf.clear()
            self.synced, self.scan = False, 3
        if self.has_slice:
            self._emit()

    def _emit(self):
        self.frames += 1
        self.on_frame(b"".join(self.nals), self.key, self.sps if self.key else None)
        self.nals, self.has_slice, self.key = [], False, False


# ffmpeg input options for H.264 piped in frame by frame. Small reads (-blocksize)
# and minimal probing get each frame out one frame late; the defaults, or
# -fflags nobuffer, hold back ~16 frames (a second).
FF_H264_IN = ["-blocksize", "512", "-flags", "low_delay", "-threads", "1", "-probesize", "32",
              "-analyzeduration", "0", "-f", "h264", "-i", "pipe:0"]


def h264_to_jpeg(ffmpeg, keyframe, timeout=5):
    """One JPEG from one H.264 keyframe (with its SPS/PPS), or None."""
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", "pipe:0",
                            "-frames:v", "1", "-q:v", "3", "-f", "mjpeg", "pipe:1"],
                           input=keyframe, capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.stdout.startswith(SOI) else None


class H264Jpegs:
    """JPEGs decoded from the H.264 stream for /video_feed (browsers without
    WebCodecs). ffmpeg runs only while someone watches it."""

    def __init__(self, ffmpeg, publish):
        self.ffmpeg, self.publish = ffmpeg, publish
        self.wanted_at = 0.0
        self._queue = deque()
        self._skip = True          # decoding must start at a keyframe
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._thread = None

    def want(self):
        self.wanted_at = time.time()
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._queue.clear()
                self._skip = True
                self._thread = threading.Thread(target=self._run, name="camera-jpeg", daemon=True)
                self._thread.start()

    def wanted(self):
        return time.time() - self.wanted_at < JPEG_DEMAND_S

    def offer(self, data, keyframe):
        if not self.wanted():
            return
        with self._lock:
            if len(self._queue) >= 8:          # ffmpeg can't keep up: drop to the next keyframe
                self._queue.clear()
                self._skip = True
            if self._skip and not keyframe:
                return
            self._skip = False
            self._queue.append(data)
        self._event.set()

    def _next(self):
        with self._lock:
            return self._queue.popleft() if self._queue else None

    def _run(self):
        # The one place the Pi decodes video in software, so it is kept light:
        # no deblocking (the slowest part of H.264 decoding on the Pi's CPU,
        # hardly visible at this size) and 640-wide JPEGs (a quarter of the encoding).
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-skip_loop_filter", "all"] + FF_H264_IN + \
              ["-vf", "scale=640:-2:flags=fast_bilinear", "-f", "mjpeg", "-q:v", "6", "-flush_packets", "1", "pipe:1"]
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, bufsize=0)
        except OSError as exc:
            log.warning("Camera: cannot start ffmpeg to make JPEGs: %s", exc)
            return
        stop = threading.Event()

        def read():
            for jpeg in iter_jpegs(proc.stdout, stop):
                self.publish(jpeg)

        threading.Thread(target=read, name="camera-jpeg-out", daemon=True).start()
        try:
            while self.wanted() and proc.poll() is None:
                if not self._event.wait(1.0):
                    continue
                self._event.clear()
                while (data := self._next()) is not None:
                    proc.stdin.write(data)
        except OSError:
            pass
        finally:
            stop.set()
            try:
                proc.kill()
            except Exception:
                pass


def jpeg_size(frame):
    """(width, height) from a JPEG's start-of-frame marker, or None."""
    i = 2
    while i + 9 < len(frame):
        if frame[i] != 0xFF:
            return None
        marker = frame[i + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            return int.from_bytes(frame[i + 7:i + 9], "big"), int.from_bytes(frame[i + 5:i + 7], "big")
        if marker == 0xDA:
            return None
        i += 2 + int.from_bytes(frame[i + 2:i + 4], "big")
    return None


def phone_h264_url(url):
    """VARUNA Cam's H.264 stream next to its MJPEG one (/video → /h264), or None
    for an address that isn't one of its video paths."""
    parts = urllib.parse.urlsplit(url)
    if parts.path.rstrip("/") not in ("/video", "/video_feed", "/mjpeg"):
        return None
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, "/h264", "", ""))


class _HttpStream:
    """An HTTP response read like a pipe: read(n) returns what has arrived (up to
    n bytes) instead of waiting for all n, so each frame goes out as it lands."""

    def __init__(self, resp):
        self.resp = resp

    def read(self, n):
        return self.resp.read1(n)


def _is_usb_node(dev):
    """True if /dev/videoN belongs to a USB device. With the camera module
    enabled, /dev/video0 is the Pi's own CSI receiver, not a webcam."""
    sys_dev = f"/sys/class/video4linux/{os.path.basename(dev)}/device"
    if not os.path.exists(sys_dev):
        return True                                        # no sysfs (not Linux): trust the name
    return "/usb" in os.path.realpath(sys_dev)


def find_usb_camera():
    """First USB video capture device, by its stable /dev/v4l/by-id name."""
    for path in sorted(glob.glob("/dev/v4l/by-id/*-video-index0")):
        return os.path.realpath(path)
    # /dev/video10+ are the Pi's codecs and ISP.
    for path in sorted(glob.glob("/dev/video[0-9]"), key=lambda p: int(p[10:])):
        if _is_usb_node(path):
            return path
    return None


def usb_steady_rate(dev):
    """Keep a USB webcam at its full frame rate in dim light: by default most
    halve it (longer exposures) when the light drops, and the video stutters.
    Best effort: v4l2-ctl may be missing, or the camera may not have the control."""
    if not dev or not shutil.which("v4l2-ctl"):
        return
    for ctrl in ("exposure_dynamic_framerate=0", "exposure_auto_priority=0"):
        try:
            subprocess.run(["v4l2-ctl", "-d", dev, "-c", ctrl], capture_output=True, timeout=3)
        except Exception:                                          # noqa: BLE001
            pass


def find_csi_tool():
    for name in ("rpicam-vid", "libcamera-vid"):
        p = shutil.which(name)
        if p:
            return p
    return None


_csi_cache = {"at": 0.0, "present": None}


def csi_camera_present(max_age=CSI_CHECK_S):
    """True if a camera module is connected. Asking means starting rpicam-hello,
    so the answer is reused for max_age seconds."""
    if _csi_cache["present"] is not None and time.time() - _csi_cache["at"] < max_age:
        return _csi_cache["present"]
    present = False
    hello = shutil.which("rpicam-hello") or shutil.which("libcamera-hello")
    if hello:
        try:
            out = subprocess.run([hello, "--list-cameras"], capture_output=True, text=True, timeout=15)
            present = "Available cameras" in out.stdout and "No cameras available" not in out.stdout
        except (OSError, subprocess.SubprocessError):
            present = False
    _csi_cache.update(at=time.time(), present=present)
    return present


# ---------------------------------------------------------------- RTP to the ground station
# The same hardware-encoded H.264 frames the app gets from /api/camera/h264 also
# go out as RTP over UDP (RFC 6184, payload type 96, 90 kHz clock) to the ground
# station PC's detector (drone-pi/ground_station.py), with nothing encoded twice.
#
# Who gets them:
#   * any PC that says hello: it sends RTP_HELLO to this Pi's UDP RTP_PORT from
#     the socket it receives on (port 5000), every RTP_HELLO_EVERY_S; it keeps
#     getting the stream for RTP_HELLO_KEEP_S after its last hello. Works over
#     Tailscale and the Wi-Fi alike, and resumes within a hello of a link drop.
#   * VARUNA_RTP_TARGETS="host:port,host:port" (environment): always sent, for a
#     receiver that can't say hello (e.g. gst-launch-1.0 udpsrc port=5000 ...).
# A subscriber keeps the camera out of standby, like a viewer in the app.
#
# Each frame's first packet carries a header extension (RFC 8285 one-byte form,
# id 1) with the frame's capture time in µs (this Pi's clock), so the ground
# station can look up the drone's GPS fix at the moment the picture was taken.
# Receivers that don't know the extension (gstreamer's rtph264depay) skip it.
RTP_PORT = int(os.environ.get("VARUNA_RTP_PORT", "5000"))
RTP_HELLO = b"VARUNA_RTP_HELLO"
RTP_HELLO_KEEP_S = 5.0
RTP_HELLO_EVERY_S = 0.5      # what the ground station sends at (documentation; its side)
RTP_MAX_PAYLOAD = 1200       # fits Tailscale's 1280-byte MTU with IP/UDP/RTP headers
RTP_PT = 96
RTP_EXT_ID = 1
RTP_RESOLVE_EVERY_S = 10.0
_START_RE = None             # compiled lazily (re is only needed here)


def split_annexb(data):
    """The NAL units of an Annex-B buffer (3- or 4-byte start codes), without them."""
    global _START_RE
    if _START_RE is None:
        import re
        _START_RE = re.compile(b"\x00\x00\x01")
    out = []
    starts = [m.end() for m in _START_RE.finditer(data)]
    for i, s in enumerate(starts):
        e = (starts[i + 1] - 3) if i + 1 < len(starts) else len(data)
        nal = data[s:e].rstrip(b"\x00") if i + 1 < len(starts) else data[s:e]
        if nal:
            out.append(nal)
    return out


def rtp_packets(data, seq, ts90, ssrc, capture_us=None, mtu=RTP_MAX_PAYLOAD):
    """RTP packets for one H.264 access unit (Annex-B). Returns (packets, next seq).

    Single NAL unit packets when a NAL fits, FU-A fragments when it doesn't. The
    marker bit is set on the frame's last packet."""
    import struct
    nals = split_annexb(data)
    payloads = []
    for nal in nals:
        if len(nal) <= mtu:
            payloads.append(nal)
            continue
        hdr, body = nal[0], nal[1:]
        fu_ind = (hdr & 0xE0) | 28
        kind = hdr & 0x1F
        step = mtu - 2
        for off in range(0, len(body), step):
            start = off == 0
            end = off + step >= len(body)
            fu_hdr = (0x80 if start else 0) | (0x40 if end else 0) | kind
            payloads.append(bytes((fu_ind, fu_hdr)) + body[off:off + step])
    packets = []
    for i, p in enumerate(payloads):
        last = i == len(payloads) - 1
        ext = i == 0 and capture_us is not None
        b0 = 0x80 | (0x10 if ext else 0)
        b1 = (0x80 if last else 0) | RTP_PT
        head = struct.pack("!BBHII", b0, b1, seq & 0xFFFF, ts90 & 0xFFFFFFFF, ssrc)
        if ext:
            # 0xBEDE, 3 words: [id 1, len 8] + 8-byte µs + 3 bytes padding
            head += struct.pack("!HH", 0xBEDE, 3) + bytes(((RTP_EXT_ID << 4) | 7,)) \
                + struct.pack("!Q", int(capture_us) & 0xFFFFFFFFFFFFFFFF) + b"\x00\x00\x00"
        packets.append(head + p)
        seq += 1
    return packets, seq & 0xFFFF


# USB webcam → hardware H.264 (ground-station spec).
# 20 fps (was 30, 2026-12-08): a third less USB traffic and colour conversion on
# the Pi 3B+, whose supply was browning out. The laptop detects 10x a second, so
# nothing is lost. VARUNA_USB_FPS=30 in the service's environment brings 30 back.
USB_FPS = int(os.environ.get("VARUNA_USB_FPS", "20") or 20)
USB_KBPS = 1000
USB_IDR_EVERY = 15


def gst_usb_h264(gst, dev, jpeg_decoder="jpegdec"):
    """gst-launch-1.0: the webcam's 640x480/30 MJPEG → decoded → the Pi's hardware
    H.264 encoder (v4l2h264enc) → Annex-B byte stream on stdout, one access unit
    at a time, SPS/PPS in front of every IDR (every USB_IDR_EVERY frames).
    Baseline profile: no B-frames, so no frame waits for a later one."""
    controls = (f"controls,repeat_sequence_header=1,h264_i_frame_period={USB_IDR_EVERY},"
                f"video_bitrate={USB_KBPS * 1000},video_bitrate_mode=1")
    return [gst, "-q",
            "v4l2src", f"device={dev}", "do-timestamp=true", "!",
            f"image/jpeg,width=640,height=480,framerate={USB_FPS}/1", "!",
            "jpegparse", "!", jpeg_decoder, "!", "videoconvert", "!", "video/x-raw,format=I420", "!",
            "v4l2h264enc", f"extra-controls={controls}", "!",
            "video/x-h264,profile=(string)baseline,level=(string)4", "!",
            "h264parse", "config-interval=-1", "!",
            "video/x-h264,stream-format=(string)byte-stream,alignment=(string)au", "!",
            "fdsink", "fd=1", "sync=false"]


def _parse_targets(text, default_port):
    out = []
    for part in (text or "").replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        host, _, port = part.rpartition(":") if ":" in part else (part, "", "")
        if not host:
            host, port = part, ""
        try:
            out.append((host, int(port) if port else default_port))
        except ValueError:
            log.warning("RTP: bad target %r (use host:port)", part)
    return out


class UdpFanout:
    """A UDP socket on `port` that sends to every subscriber: PCs that said
    `hello` within `keep_s`, plus fixed `targets` from the environment. Used for
    the RTP video (here) and the GPS JSON (mav_link.py)."""

    def __init__(self, name, port, hello, static_env, keep_s=RTP_HELLO_KEEP_S, on_hello=None):
        self.name, self.port, self.hello, self.keep_s = name, port, hello, keep_s
        self.on_hello = on_hello
        self._static = _parse_targets(os.environ.get(static_env, ""), port)
        self._resolved = []          # [(ip, port)] of the static targets
        self._subs = {}              # (ip, port) -> last hello time
        self._lock = threading.Lock()
        self._sock = None
        self._started = False
        self.sent = 0
        self.errors = 0

    def start(self):
        if self._started:
            return
        self._started = True
        threading.Thread(target=self._run, name=f"{self.name}-hello", daemon=True).start()

    def _bind(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 20)
        except OSError:
            pass
        s.bind(("0.0.0.0", self.port))
        s.settimeout(1.0)
        return s

    def _run(self):
        resolved_at = 0.0
        while True:
            if self._sock is None:
                try:
                    self._sock = self._bind()
                    log.info("%s: UDP %d ready (subscribers say hello here)", self.name, self.port)
                except OSError as exc:
                    log.warning("%s: cannot open UDP %d: %s (retrying)", self.name, self.port, exc)
                    time.sleep(1.0)
                    continue
            now = time.time()
            if self._static and now - resolved_at > RTP_RESOLVE_EVERY_S:
                resolved_at = now
                res = []
                for host, port in self._static:
                    try:
                        res.append((socket.gethostbyname(host), port))
                    except OSError:
                        pass                     # not on the tailnet / Wi-Fi right now
                self._resolved = res
            try:
                data, addr = self._sock.recvfrom(256)
            except socket.timeout:
                continue
            except OSError:
                continue                         # ICMP "unreachable" from a gone subscriber
            if data.strip().startswith(self.hello):
                with self._lock:
                    new = addr not in self._subs
                    self._subs[addr] = time.time()
                if new:
                    log.info("%s: sending to %s:%d", self.name, addr[0], addr[1])
                if self.on_hello:
                    try:
                        self.on_hello()
                    except Exception:
                        pass

    def targets(self):
        now = time.time()
        with self._lock:
            for a in [a for a, t in self._subs.items() if now - t > self.keep_s]:
                del self._subs[a]
                log.info("%s: %s:%d stopped saying hello", self.name, a[0], a[1])
            subs = list(self._subs)
        return subs + [t for t in self._resolved if t not in subs]

    def active(self):
        return bool(self.targets())

    def send_all(self, packets):
        s = self._sock
        if s is None:
            return
        for addr in self.targets():
            for p in packets:
                try:
                    s.sendto(p, addr)
                    self.sent += 1
                except OSError:
                    self.errors += 1             # link down / buffer full: UDP drops it, like the network would
                    break

    def view(self):
        return {"port": self.port, "subscribers": [f"{a[0]}:{a[1]}" for a in self.targets()],
                "packets_sent": self.sent, "send_errors": self.errors}


class RtpSender:
    """H.264 access units → RTP packets → every ground station subscribed."""

    def __init__(self, on_viewer=None):
        import random
        self.out = UdpFanout("RTP video", RTP_PORT, RTP_HELLO, "VARUNA_RTP_TARGETS", on_hello=on_viewer)
        self.ssrc = random.getrandbits(32)
        self.seq = random.getrandbits(16)
        self.frames = 0

    def start(self):
        self.out.start()

    def send(self, data, capture_us):
        try:
            if not self.out.active():
                return
            packets, self.seq = rtp_packets(data, self.seq, capture_us * 9 // 100, self.ssrc, capture_us)
            self.out.send_all(packets)
            self.frames += 1
        except Exception:                        # never let the copy break the app's video
            log.exception("RTP send")

    def view(self):
        return dict(self.out.view(), frames=self.frames)


class CameraManager:
    def __init__(self, cfg):
        self.cfg = cfg
        self._stop = threading.Event()
        self._thread = None
        self._proc = None
        self._url_resp = None      # the open phone-camera stream (camera_source url)
        self._cond = threading.Condition()
        self.frame = None
        self.frame_seq = 0
        self.frames_captured = 0
        self._stamps = deque(maxlen=60)
        self.status_text = "STARTING"
        self.last_error = None
        self.source = None
        self.device = None
        self.pipeline = None
        self.resolution = None
        self.started_at = None
        self._setting = None       # the settings the capture was started with (_setting_key)
        self._failed_at = {}       # source → when every setting of it last failed
        self._worked = set()       # capture settings (names) that have produced frames since start
        self._retried = False      # a setting that worked before failed once: tried it once more
        self._back_to_best_at = None   # MJPEG fallback: end it at this time to try H.264 again
        self.codec = None          # "h264" or "mjpeg": what the running capture sends
        self._sizes = deque(maxlen=120)                  # (time, bytes) of recent frames
        self._h264 = deque(maxlen=H264_KEEP)             # (seq, keyframe, capture time µs, Annex-B data)
        self.h264_seq = 0
        self.h264_codec = None     # WebCodecs codec name, from the stream's SPS
        self._jpegs = H264Jpegs(cfg["ffmpeg_path"], self._publish_jpeg)
        self._jpeg_at = 0.0
        self._capture_lag = 0.0
        # The camera only runs while someone watches (video streams, snapshots):
        # camera + encoder running nonstop is what heats the Pi. It runs for the
        # first IDLE_S after start, so a missing camera shows up in the status.
        self._demand_at = time.time()
        self._demand = threading.Event()
        self._was_ok = False       # the last capture delivered pictures (standby still counts as connected)
        self._phone_lost_at = None # the phone camera's server stopped answering then
        self._phone_scan_at = 0.0
        self._ask_at = 0.0
        self._sweep_at = 0.0
        # The ground station's copy of the video (RTP over UDP): a subscriber is a viewer.
        self.rtp = RtpSender(on_viewer=self.touch)

    # ------------------------------------------------------------------ lifecycle
    def start(self):
        self.rtp.start()
        # The thread runs even when the camera is "off", so turning it on from
        # the app later needs no restart.
        self._thread = threading.Thread(target=self._run, name="camera", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._kill()
        if self._thread:
            self._thread.join(timeout=3)

    def _kill(self):
        r = self._url_resp
        if r is not None:
            try:
                r.close()
            except Exception:
                pass
        p, self._proc = self._proc, None
        if p and p.poll() is None:
            try:
                p.terminate()
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass

    # ------------------------------------------------------------------ pipelines
    def _attempts(self):
        """Capture commands to try, best first, for the configured source:
        (name, resolution, command, "h264" or "mjpeg")."""
        w, h, fps = self.cfg["camera_width"], self.cfg["camera_height"], self.cfg["camera_fps"]
        q = self.cfg["camera_quality"]
        ff = self.cfg["ffmpeg_path"]
        base = [ff, "-hide_banner", "-loglevel", "error", "-nostdin"]
        out = ["-f", "mjpeg", "-flush_packets", "1", "pipe:1"]
        # ffmpeg's -q:v runs 2 (best) … 31 (worst); map quality 0-100 onto it.
        qv = str(max(2, min(31, round(31 - q * 0.29))))
        # H.264 frames can't be skipped for a slow viewer the way JPEGs can, so the
        # camera itself runs at the stream rate. A keyframe every second lets a
        # viewer join or recover from a lost frame quickly without spending much
        # of the bitrate on keyframes (they are several times bigger).
        h264 = self.cfg["camera_codec"] == "h264"
        # H.264 size, rate and bitrate: the phone app's preset (video_preset),
        # so the Pi's video is as smooth as VARUNA Cam's; "custom" = the old knobs.
        vw, vh, sfps, kbps = video_settings(self.cfg)
        intra = max(5, sfps)
        # Short exposures against propeller vibration (the phone's fast shutter).
        fast = ["--exposure", "sport"] if self.cfg.get("camera_fast_shutter", "on") == "on" else []
        source = self.cfg["camera_source"]
        if source == "auto":
            source = self._auto_source()
            if not source:
                return "none", None, []
        if source == "url":
            url = (self.cfg["camera_url"] or "").strip()
            if not url:
                return "url", None, []
            attempts = [("phone camera (MJPEG over the network)", "as sent", [URL_CMD, url], "mjpeg")]
            h264_url = phone_h264_url(url) if h264 else None
            if h264_url:
                attempts.insert(0, ("phone camera (H.264 over the network)", "as sent",
                                    [URL_H264_CMD, h264_url], "h264"))
            return "url", url, attempts
        if source == "test":
            mjpeg = ("test pattern", f"{w}x{h}",
                     base + ["-re", "-f", "lavfi", "-i", f"testsrc2=size={w}x{h}:rate={fps}",
                             "-c:v", "mjpeg", "-q:v", qv] + out, "mjpeg")
            if not h264:
                return "test", "testsrc", [mjpeg]
            return "test", "testsrc", [
                ("test pattern H.264", f"{vw}x{vh}",
                 base + ["-re", "-f", "lavfi", "-i", f"testsrc2=size={vw}x{vh}:rate={sfps}", "-c:v", "libx264",
                         "-preset", "ultrafast", "-tune", "zerolatency", "-profile:v", "high", "-g", str(intra),
                         "-bf", "0", "-b:v", f"{kbps}k", "-x264-params", "repeat-headers=1",
                         "-f", "h264", "-flush_packets", "1", "pipe:1"], "h264"),
                mjpeg,
            ]
        if source == "csi":
            tool = find_csi_tool()
            if not tool:
                return "csi", None, []

            def vid(codec, width, height, extra):
                return [tool, "-t", "0", "-n", "--codec", codec, "--width", str(width), "--height", str(height)] \
                    + extra + ["--flush", "-o", "-"]

            h264_args = ["--framerate", str(sfps), "--bitrate", str(kbps * 1000), "--intra", str(intra),
                         "--inline", "--profile", "high", "--level", "4.1"] + fast
            mjpegs = [
                ("camera module MJPEG", f"{w}x{h}",
                 vid("mjpeg", w, h, ["--framerate", str(fps), "--quality", str(q)] + fast), "mjpeg"),
                ("camera module MJPEG", "640x480", vid("mjpeg", 640, 480, ["--framerate", str(fps)]), "mjpeg"),
            ]
            if not h264:
                return "csi", "camera module", mjpegs
            # If the hardware encoder won't start at the preset's size, 640x480;
            # then MJPEG, which always works. An older camera stack without the
            # "sport" exposure mode gets the same settings without it.
            first = [("camera module H.264", f"{vw}x{vh}", vid("h264", vw, vh, h264_args), "h264")]
            if fast:
                first.append(("camera module H.264", f"{vw}x{vh}",
                              vid("h264", vw, vh, [a for a in h264_args if a not in fast]), "h264"))
            return "csi", "camera module", first + [
                ("camera module H.264", "640x480", vid("h264", 640, 480, h264_args), "h264"),
            ] + mjpegs
        dev = self.cfg["camera_device"]
        dev = find_usb_camera() if dev in ("", "auto") else dev
        if not dev:
            return "usb", None, []
        v4l = base + ["-f", "v4l2", "-thread_queue_size", "64"]
        # H.264 from a USB webcam: its raw 640x480 picture straight into the Pi's
        # hardware encoder (h264_v4l2m2m). Nothing is decoded or encoded on the
        # CPU, so it stays cool, and it needs a fraction of the bandwidth of the
        # webcam's own MJPEG (whose JPEG size the Pi can't change). 640x480 is
        # about the detector's input size anyway. Without the encoder (Pi 5, an
        # ffmpeg without it) it falls through to the MJPEG settings below.
        # The ground-station spec: 640x480 at 30 fps, ~1000 kbit/s, no B-frames,
        # SPS/PPS repeated with an IDR every 15 frames (a lost packet heals in
        # half a second). First GStreamer's v4l2h264enc fed by the webcam's MJPEG
        # (gst-launch-1.0, if installed); then ffmpeg's h264_v4l2m2m on the
        # webcam's raw YUYV, which drives the same hardware encoder block.
        usb_h264 = []
        if h264:
            gst = shutil.which("gst-launch-1.0")
            if gst:
                for dec in ("v4l2jpegdec", "jpegdec"):     # the Pi's JPEG decoder if the kernel has it, else the CPU's
                    usb_h264.append((f"USB camera MJPEG → GStreamer v4l2h264enc ({dec})", "640x480", gst_usb_h264(gst, dev, dec), "h264"))
            usb_h264.append(
                ("USB camera → hardware H.264", "640x480",
                 v4l + ["-input_format", "yuyv422", "-video_size", "640x480", "-framerate", str(USB_FPS), "-i", dev,
                        "-c:v", "h264_v4l2m2m", "-pix_fmt", "yuv420p", "-b:v", f"{USB_KBPS}k", "-g", str(USB_IDR_EVERY),
                        "-bf", "0", "-bsf:v", "dump_extra", "-f", "h264", "-flush_packets", "1", "pipe:1"], "h264"))
        # Otherwise MJPEG: the webcam's own JPEGs pass through with no work on the
        # Pi; the Pi 3 couldn't keep up with re-encoding them.
        return "usb", dev, usb_h264 + [
            ("USB camera MJPEG (pass-through)", f"{w}x{h}",
             v4l + ["-input_format", "mjpeg", "-video_size", f"{w}x{h}", "-framerate", str(fps), "-i", dev,
                    "-c:v", "copy"] + out, "mjpeg"),
            ("USB camera raw → MJPEG", f"{w}x{h}",
             v4l + ["-input_format", "yuyv422", "-video_size", f"{w}x{h}", "-framerate", str(fps), "-i", dev,
                    "-c:v", "mjpeg", "-q:v", qv] + out, "mjpeg"),
            ("USB camera MJPEG (pass-through)", "640x480",
             v4l + ["-input_format", "mjpeg", "-video_size", "640x480", "-i", dev, "-c:v", "copy"] + out, "mjpeg"),
            ("USB camera raw → MJPEG", "640x480",
             v4l + ["-video_size", "640x480", "-i", dev, "-c:v", "mjpeg", "-q:v", qv] + out, "mjpeg"),
        ]

    def _auto_source(self):
        """auto: the USB webcam if one is plugged in, else the camera module. A
        camera that just failed every setting goes behind the other one. A
        camera URL, when set, comes first: it was set on purpose."""
        if (self.cfg["camera_url"] or "").strip():
            return "url"
        usb = bool(find_usb_camera())
        csi = bool(find_csi_tool()) and csi_camera_present()
        # The camera module first: its hardware H.264 is the lightest, sharpest
        # stream and the only one with no CPU work at 720p.
        order = ["csi", "usb"]
        if usb and csi and time.time() - self._failed_at.get("csi", 0.0) < FAILED_SKIP_S:
            order.reverse()
        for source in order:
            if usb if source == "usb" else csi:
                return source
        return None

    def _run(self):
        attempt_index = 0
        last = None
        while not self._stop.is_set():
            setting = self.cfg["camera_source"]
            self._setting = self._setting_key()
            if setting == "off":
                self.source = self.device = self.pipeline = self.resolution = self.codec = None
                self.status_text = "OFF"
                self.last_error = "The camera is turned off (camera_source = off)."
                self._stop.wait(2)
                continue
            if self._idle():
                self._standby()
                continue
            source, device, attempts = self._attempts()
            if (setting, source) != last:          # another camera: start from its best setting
                attempt_index, last = 0, (setting, source)
            self.source, self.device = source, device
            if not attempts:
                self._was_ok = False
                self.status_text = "NO CAMERA"
                self.last_error = {
                    "none": "No camera found. Plug in a USB webcam or connect the Pi camera module — whichever is there is used automatically.",
                    "csi": "rpicam-vid / libcamera-vid is not installed, or no camera module is connected.",
                    "usb": "No USB camera found.",
                    "url": "camera_source is url but no camera_url is set (e.g. http://<phone IP>:8080/video).",
                }.get(source, "No camera found.")
                self._stop.wait(NO_CAMERA_RETRY_S)
                continue
            if source == "url" and not self._phone_ready():
                # The phone's server is not up (VARUNA Cam stopped, the phone off
                # the Wi-Fi): check again every second, so its video comes the
                # moment it starts, instead of waiting out capture timeouts.
                self._was_ok = False
                self.status_text = "WAITING"
                self.last_error = f"Waiting for VARUNA Cam at {self.cfg['camera_url']} (start it on the phone)."
                self._stop.wait(PHONE_PROBE_S)
                continue
            name, res, cmd, fmt = attempts[attempt_index % len(attempts)]
            self.codec = fmt
            self._setting = self._setting_key()
            # Running a fallback while the best (H.264) setting has worked before
            # (it failed once - encoder or webcam still busy after a restart):
            # end the fallback now and then to try the best one again.
            best = attempts[0]
            self._back_to_best_at = (time.time() + H264_RETRY_S
                                     if attempt_index % len(attempts) and best[3] == "h264" and best[0] in self._worked
                                     else None)
            ok = self._capture(name, res, cmd, fmt)
            self._back_to_best_at = None
            if ok:
                self._worked.add(name)
                self._retried = False
            if self._stop.is_set():
                break
            if self._setting_changed() or self._idle():
                attempt_index = 0                  # next start: the best setting first
                continue                           # settings changed in the app, or nobody watching
            if not ok and name in self._worked and not self._retried:
                # It worked before: a busy device right after a restart. Once more, then fall back.
                self._retried = True
                log.info("Camera: %s worked before - trying it once more", name)
                self._stop.wait(1.0)
                continue
            if not ok:
                attempt_index += 1                 # this setting doesn't work: try the next one
                if attempt_index % len(attempts) == 0:
                    self._failed_at[source] = time.time()
                    if source == "csi":
                        _csi_cache["present"] = None   # re-check: maybe it was unplugged
                    self._was_ok = False
                    self.status_text = "ERROR"
                    self._stop.wait(NO_CAMERA_RETRY_S)   # all failed: wait, then start over
            else:
                _csi_cache["present"] = None       # it was streaming and stopped: re-check, retry
                # The phone's MJPEG backup ran: next time try its H.264 again first
                # (it was only missing while the app restarted).
                if fmt == "mjpeg" and attempts[0][3] == "h264":
                    attempt_index = 0
                self._stop.wait(RETRY_S)

    def _phone_ready(self):
        """Whether the phone camera's server accepts a connection now. If it has
        been silent a few seconds, look for VARUNA Cam elsewhere on the network
        and follow it there (the phone's address can change when it reconnects)."""
        url = self.cfg.get("camera_url") or ""
        u = urllib.parse.urlsplit(url)
        if not u.hostname:
            return True                    # nothing to probe: let the capture report it
        port = u.port or 80
        now = time.time()
        # Ask VARUNA Cam where it is (it answers "VARUNA_CAM?"): at its last
        # addresses, and if nobody answers there, at every address on this
        # computer's networks. Follow it at once if it is somewhere else — a new
        # address after reconnecting, or another device now has the old one.
        if now - self._ask_at >= PHONE_ASK_EVERY_S:
            self._ask_at = now
            ask = [u.hostname] + [ip for ip in known_phones() if ip != u.hostname]
            found = discover_phones(0.4, ask=ask)
            if not found and now - self._sweep_at >= PHONE_SWEEP_EVERY_S:
                self._sweep_at = now
                found = discover_phones(0.8, ask=ask, sweep=True)
            ips = [ip for ip, _p in found]
            if ips and u.hostname not in ips:
                pick = next((ip for ip in known_phones() if ip in ips), ips[0])
                return self._follow_phone(u, pick)
            if u.hostname in ips:
                self._phone_lost_at = None
                return True
        try:
            with socket.create_connection((u.hostname, port), timeout=PHONE_PROBE_S):
                self._phone_lost_at = None
                return True
        except OSError:
            pass
        now = time.time()
        if self._phone_lost_at is None:
            self._phone_lost_at = now
        # Another of the known phones (a second drone phone) has VARUNA Cam on: use it straight away.
        for ip in known_phones():
            if ip != u.hostname and _looks_like_varuna_cam(ip, port):
                return self._follow_phone(u, ip)
        if now - self._phone_lost_at >= PHONE_SCAN_AFTER_S and now - self._phone_scan_at >= PHONE_SCAN_EVERY_S:
            self._phone_scan_at = now
            found = find_phone(port, u.hostname)
            if found:
                return self._follow_phone(u, found)
        return False

    def _follow_phone(self, u, ip):
        """Use VARUNA Cam at `ip` from now on (video and the phone's GPS)."""
        netloc = f"{ip}:{u.port}" if u.port else ip
        new = urllib.parse.urlunsplit((u.scheme, netloc, u.path, u.query, u.fragment))
        log.warning("Camera: VARUNA Cam is now at %s (was %s) — following it", ip, u.hostname)
        self.cfg.set_runtime("camera_url", new)
        self._phone_lost_at = None
        # Start there next time too (phone-link's phone_ip.txt, set by its start script).
        path = os.environ.get("VARUNA_PHONE_IP_FILE")
        if path:
            try:
                with open(path, "w", encoding="ascii") as f:
                    f.write(ip + "\n")
            except OSError:
                pass
        return True

    def touch(self):
        """A viewer wants pictures: keep the camera on (start it if in standby)."""
        self._demand_at = time.time()
        self._demand.set()

    def _idle(self):
        return time.time() - self._demand_at > IDLE_S

    def _standby(self):
        if self.status_text != "STANDBY":
            log.info("Camera: nobody watching for %d s — camera off until someone does", IDLE_S)
            with self._cond:
                self._h264.clear()             # old frames must not reach the next viewer
                self.frame = None
            self.status_text = "STANDBY"
        self._demand.wait(2)
        self._demand.clear()

    def _setting_key(self):
        key = (self.cfg["camera_source"], self.cfg["camera_quality"], self.cfg["camera_codec"],
               self.cfg["camera_url"], self.cfg.get("video_stabilize", "on"),
               self.cfg.get("camera_fast_shutter", "on"))
        if self.codec == "h264":
            key += (self.cfg.get("video_preset", "nb540"), self.cfg["video_bitrate_kbps"], self.cfg["stream_fps"])
        return key

    def _setting_changed(self):
        return self._setting_key() != self._setting

    def _capture(self, name, res, cmd, fmt):
        """Run one capture process until it ends. True if it produced frames."""
        if cmd and cmd[0] == URL_CMD:
            return self._capture_url(name, cmd[1])
        if cmd and cmd[0] == URL_H264_CMD:
            return self._capture_url_h264(name, cmd[1])
        log.info("Camera: starting %s at %s", name, res)
        if name.startswith("USB camera"):
            usb_steady_rate(self.device)
        self.pipeline, self.resolution = name, res
        self.status_text = "STARTING"
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        except OSError as exc:
            self.last_error = f"Cannot start {cmd[0]}: {exc}"
            log.warning(self.last_error)
            return False
        proc = self._proc
        errlines = deque(maxlen=6)
        threading.Thread(target=self._drain_stderr, args=(proc, errlines), daemon=True).start()
        self.started_at = time.time()
        # A capture process can hang without exiting (camera unplugged mid-stream):
        # the read below would then block forever and the video never come back.
        threading.Thread(target=self._watchdog, args=(proc,), daemon=True).start()
        stream = proc.stdout
        if fmt == "h264":
            with self._cond:
                self._h264.clear()             # frames of an earlier stream can't be mixed in
            # A frame is complete only when the next one starts arriving (one frame
            # period later), and it reached the pipe ENCODE_LAG_S after its exposure.
            self._capture_lag = 1.0 / max(1, video_settings(self.cfg)[2]) + ENCODE_LAG_S
            splitter = H264Splitter(self._publish_h264)
            while not self._stop.is_set():
                chunk = stream.read(65536)
                if not chunk:
                    break
                splitter.feed(chunk)
            got = splitter.frames
        else:
            got = 0
            for frame in iter_jpegs(stream, self._stop):
                self._publish(ensure_dht(frame))
                got += 1
                if self._back_to_best_at and time.time() >= self._back_to_best_at:
                    log.info("Camera: MJPEG fallback - trying H.264 again")
                    break
        self._kill()
        if errlines:
            self.last_error = " ".join(errlines)[-300:]
        if got:
            log.warning("Camera stream ended after %d frames: %s", got, self.last_error or "process exited")
            self.status_text = "RECONNECTING"
        else:
            log.warning("Camera: %s at %s failed: %s", name, res, self.last_error or "no frames")
        return got > 0

    def _capture_url(self, name, url):
        """Read a phone's MJPEG stream until it ends. True if it produced frames.
        A read that waits STALL_S for data (phone gone, 4G dropped) ends it, and
        _run tries again."""
        log.info("Camera: opening %s at %s", name, url)
        self.pipeline, self.resolution = name, None
        self.status_text = "STARTING"
        self.started_at = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "varuna-drone"})
            resp = urllib.request.urlopen(req, timeout=STALL_S)
        except Exception as exc:
            self.last_error = (f"Cannot open the phone camera at {url}: {exc}. Is the camera app running, "
                               "and the phone on the same network?")
            log.warning(self.last_error)
            return False
        ctype = resp.headers.get("Content-Type", "")
        if "multipart" not in ctype.lower() and "jpeg" not in ctype.lower():
            resp.close()
            self.last_error = (f"{url} sends {ctype or 'something'}, not an MJPEG video stream. VARUNA Cam "
                               "serves it at /video.")
            log.warning(self.last_error)
            return False
        self._url_resp = resp
        got = 0
        # On the MJPEG backup of a phone that also sends H.264: look now and then
        # whether its H.264 is there again, and go back to it (smoother, less delay).
        h264_back = self.cfg["camera_codec"] == "h264" and phone_h264_url(url) is not None
        next_check = time.time() + 8
        try:
            for frame in iter_jpegs(_HttpStream(resp), self._stop):
                if not got:
                    size = jpeg_size(frame)
                    self.resolution = f"{size[0]}x{size[1]}" if size else None
                self._publish(ensure_dht(frame))
                got += 1
                if self._setting_changed() or self._idle():
                    break
                if h264_back and time.time() >= next_check:
                    next_check = time.time() + 8
                    try:
                        with urllib.request.urlopen(urllib.parse.urljoin(url, "/status"), timeout=2) as r:
                            if (json.loads(r.read()) or {}).get("h264"):
                                log.info("Camera: the phone sends H.264 again; switching back to it")
                                break
                    except Exception:
                        pass
        except Exception as exc:          # timeout, connection reset, 4G gone
            self.last_error = f"The phone camera stream stopped: {exc}"
        finally:
            self._url_resp = None
            try:
                resp.close()
            except Exception:
                pass
        if got:
            log.warning("Phone camera stream ended after %d frames: %s", got, self.last_error or "closed")
            self.status_text = "RECONNECTING"
        else:
            self.last_error = self.last_error or f"The phone camera at {url} sent no pictures."
            log.warning(self.last_error)
        return got > 0

    def _capture_url_h264(self, name, url):
        """Read VARUNA Cam's H.264 stream until it ends. True if it produced frames.
        A phone without /h264 (older VARUNA Cam) fails here at once, and _run
        goes on to its MJPEG stream."""
        log.info("Camera: opening %s at %s", name, url)
        self.pipeline, self.resolution = name, None
        self.status_text = "STARTING"
        self.started_at = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "varuna-drone"})
            resp = urllib.request.urlopen(req, timeout=STALL_S)
        except Exception as exc:
            self.last_error = (f"Cannot open the phone's H.264 video at {url}: {exc}. Is VARUNA Cam 2 "
                               "running, and the phone on the same network?")
            log.warning(self.last_error)
            return False
        ctype = resp.headers.get("Content-Type", "")
        if "h264" not in ctype.lower():
            resp.close()
            self.last_error = f"{url} sends {ctype or 'something'}, not H.264."
            log.warning(self.last_error)
            return False
        width, height, fps = 1280, 720, 30
        try:                              # the picture size, for the status and stabilisation
            st_url = urllib.parse.urljoin(url, "/status")
            with urllib.request.urlopen(st_url, timeout=3) as r:
                h = (json.loads(r.read()) or {}).get("h264") or {}
            if h.get("width"):
                width, height = int(h["width"]), int(h["height"])
                fps = int(round(h.get("fps") or 30)) or 30
                fps = 30 if fps < 20 else fps      # the phone's rate as it starts; it runs at 30
                self.resolution = f"{width}x{height}"
        except Exception:
            pass
        with self._cond:
            self._h264.clear()             # frames of an earlier stream can't be mixed in
        # A frame is complete when the next one starts (one frame later), and the
        # phone's encoder takes a little after the exposure.
        self._capture_lag = 1.0 / 30 + PHONE_ENCODE_LAG_S
        stab = None
        if self.cfg.get("video_stabilize", "on") == "on":
            if not stabilize.available():
                log.warning("Stabilisation is on but OpenCV is missing (pip install opencv-python-headless)")
            else:
                try:
                    stab = stabilize.Stabilizer(self.cfg["ffmpeg_path"], width, height, fps, self.cfg,
                                                self._publish_h264, H264Splitter)
                    self.pipeline = "phone camera (H.264, stabilised)"
                    self._capture_lag += int(self.cfg.get("stabilize_delay_ms", 300)) / 1000 + 0.12
                except OSError as exc:
                    log.warning("Stabilisation can't start (%s); the video goes on without it", exc)
        self._stab = stab

        raw = {"since_key": stab is None}

        def from_phone(data, keyframe, sps):
            if stab is not None and stab.offer(data, keyframe, sps):
                return
            if not raw["since_key"]:
                # Stabilisation just stopped: the phone's own frames go out from
                # its next keyframe (the earlier ones need pictures the app never had).
                if not keyframe:
                    return
                raw["since_key"] = True
                self._capture_lag = 1.0 / 30 + PHONE_ENCODE_LAG_S
                self.pipeline = "phone camera (H.264)"
            self._publish_h264(data, keyframe, sps)
        splitter = H264Splitter(from_phone)
        self._url_resp = resp
        stream = _HttpStream(resp)
        try:
            while not self._stop.is_set():
                chunk = stream.read(65536)
                if not chunk:
                    break
                splitter.feed(chunk)
                if self._setting_changed() or self._idle():
                    break
        except Exception as exc:          # timeout, connection reset, Wi-Fi gone
            self.last_error = f"The phone's H.264 video stopped: {exc}"
        finally:
            if stab is not None:
                stab.close()
            self._stab = None
            self._url_resp = None
            try:
                resp.close()
            except Exception:
                pass
        got = splitter.frames
        if got:
            log.warning("Phone H.264 video ended after %d frames: %s", got, self.last_error or "closed")
            self.status_text = "RECONNECTING"
        else:
            self.last_error = self.last_error or f"The phone at {url} sent no H.264 frames."
            log.warning(self.last_error)
        return got > 0

    def _watchdog(self, proc):
        """Kill the capture process if it stops delivering frames (STALL_S), so
        _capture's blocking read returns and the camera is restarted."""
        while proc.poll() is None and not self._stop.is_set():
            time.sleep(0.25)
            if self._idle():
                try:
                    proc.kill()
                except Exception:
                    pass
                return
            if self._setting_changed():
                log.info("Camera: settings changed to %s — restarting the capture", self._setting_key())
                try:
                    proc.kill()
                except Exception:
                    pass
                return
            last = self._stamps[-1] if self._stamps else 0.0
            started = self.started_at or 0.0
            # Starting up may take a few seconds; once frames flow, a second of
            # silence means the camera or encoder is gone: restart at once.
            limit = PROC_STALL_S if last > started else STALL_S
            if time.time() - max(last, started) > limit:
                log.warning("Camera: no frames for %g s — restarting the capture", limit)
                self.last_error = f"The camera stopped sending pictures for {limit:g} s (unplugged?)."
                try:
                    proc.kill()
                except Exception:
                    pass
                return

    @staticmethod
    def _drain_stderr(proc, errlines):
        try:
            for raw in iter(proc.stderr.readline, b""):
                line = raw.decode("utf-8", "replace").strip()
                if line:
                    errlines.append(line)
        except Exception:
            pass

    def _captured(self, now, size):
        """Bookkeeping for a frame from the camera (called holding _cond)."""
        self._was_ok = True
        self.frames_captured += 1
        self._stamps.append(now)
        self._sizes.append((now, size))
        self.status_text = "STREAMING"
        self.last_error = None

    def _publish(self, frame):
        with self._cond:
            self._captured(time.time(), len(frame))
            self.frame = frame
            self.frame_seq += 1
            self._cond.notify_all()

    def _publish_jpeg(self, frame):
        """A JPEG decoded from the H.264 stream."""
        with self._cond:
            self._jpeg_at = time.time()
            self.frame = frame
            self.frame_seq += 1
            self._cond.notify_all()

    def _publish_h264(self, data, keyframe, sps):
        now = time.time()
        with self._cond:
            self._captured(now, len(data))
            if sps:
                self.h264_codec = h264_codec_string(sps)
            self.h264_seq += 1
            # Stamped with when it was taken (estimated), to look up the drone's pose then.
            cap_us = int((now - self._capture_lag) * 1e6)
            self._h264.append((self.h264_seq, keyframe, cap_us, data))
            self._cond.notify_all()
        self.rtp.send(data, cap_us)          # the ground station's copy: same frame, no second encode
        self._jpegs.offer(data, keyframe)

    # ------------------------------------------------------------------ consumers
    def wait_frame(self, after_seq, timeout=2.0):
        """Block until a frame newer than after_seq exists. Returns (seq, jpeg) or (after_seq, None)."""
        with self._cond:
            if self.frame_seq <= after_seq:
                self._cond.wait(timeout)
            if self.frame_seq > after_seq and self.frame is not None:
                return self.frame_seq, self.frame
            return after_seq, None

    def want_jpeg(self):
        """With H.264, JPEGs for /video_feed are only made while it is watched:
        call this at least every JPEG_DEMAND_S while you need them."""
        if self.codec == "h264":
            self._jpegs.want()

    def _latest_keyframe(self):
        with self._cond:
            return next((f[3] for f in reversed(self._h264) if f[1]), None)

    def wait_h264(self, after_seq, timeout=2.0):
        """H.264 frames newer than after_seq, oldest first, waiting up to timeout
        for one: a list of (seq, keyframe, time µs, data)."""
        with self._cond:
            if not self._h264 or self._h264[-1][0] <= after_seq:
                self._cond.wait(timeout)
            out = []
            for f in reversed(self._h264):
                if f[0] <= after_seq:
                    break
                out.append(f)
            out.reverse()
            return out

    def snapshot(self):
        self.touch()
        deadline = time.time() + START_WAIT_S
        while not self._live() and time.time() < deadline and self.status_text not in ("NO CAMERA", "ERROR", "OFF"):
            time.sleep(0.2)                    # coming out of standby
        if not self._live():
            return None
        if self.codec != "h264":
            return self.frame
        if self._jpegs.wanted() and self.frame is not None and time.time() - self._jpeg_at < 1.0:
            return self.frame                  # /video_feed is being decoded: its latest picture
        key = self._latest_keyframe()
        return h264_to_jpeg(self.cfg["ffmpeg_path"], key) if key else None

    def _live(self):
        return bool(self._stamps) and (time.time() - self._stamps[-1]) < 3.0

    @property
    def connected(self):
        """Pictures now, or in standby after a capture that worked."""
        return self._live() or (self._was_ok and self.status_text in ("STANDBY", "STARTING"))

    def stream_kbps(self):
        now = time.time()
        recent = [(t, n) for t, n in self._sizes if now - t < 3.0]
        if len(recent) < 2:
            return 0
        return round(sum(n for _, n in recent) * 8 / 1000 / max(recent[-1][0] - recent[0][0], 1.0))

    def measured_fps(self):
        now = time.time()
        st = [t for t in self._stamps if now - t < 3.0]
        if len(st) < 2:
            return 0.0
        # At least a 1 s span, so the burst of buffered frames a camera emits
        # right after starting doesn't read as double the real rate.
        return round((len(st) - 1) / max(st[-1] - st[0], 1.0), 1)

    def available(self):
        """Cameras the Pi can see right now (the camera-module answer is the cached one)."""
        return {"usb": find_usb_camera(), "csi": bool(_csi_cache["present"])}

    def _target(self):
        if self.cfg["camera_codec"] == "h264" and self.source != "url":
            w, h, fps, kbps = video_settings(self.cfg)
            return f"{w}x{h} @ {fps} fps, {kbps / 1000:g} Mbit/s ({self.cfg.get('video_preset', 'nb540')})"
        return f"{self.cfg['camera_width']}x{self.cfg['camera_height']} @ {self.cfg['camera_fps']} fps"

    def get_status(self):
        connected = bool(self.connected)
        return {
            "camera_connected": connected,
            "status_text": "STREAMING" if self._live() else self.status_text,
            "standby": self.status_text == "STANDBY",
            "measured_fps": self.measured_fps(),
            "target": self._target(),
            "resolution": self.resolution,
            "pipeline": self.pipeline,
            "codec": self.codec,
            "stabilised": bool(getattr(self, "_stab", None)) and not self._stab.failed,
            "h264_codec": self.h264_codec if self.codec == "h264" else None,
            "stream_kbps": self.stream_kbps() if connected else 0,
            "camera_source": self.cfg["camera_source"],
            "source": self.source,
            "device": self.device,
            "available": self.available(),
            "frames_captured": self.frames_captured,
            "frame_bytes": len(self.frame) if self.frame else 0,
            "last_error": None if connected else self.last_error,
            "rtp": self.rtp.view(),        # the ground station's RTP copy (UDP RTP_PORT)
        }
