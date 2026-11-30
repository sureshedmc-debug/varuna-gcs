"""VARUNA boat hub - runs on the LAPTOP (port 8001), the app's link to the boat.

Since 2026-12-02 the boat has NO ESP32. A Pixhawk (ArduRover, boat frame) drives
it; the FS-iA6B receiver is plugged into the Pixhawk (PPM), and the boat phone sits
on the Pixhawk's USB port (OTG) running VARUNA Boat Link 4:

  boat phone --GPS_INPUT (the phone's GPS)--> Pixhawk
  boat phone --MJPEG :8080--> hub /video_feed --> app (camera AI + captain)
  hub <--MAVLink over Wi-Fi / Tailscale, TCP :5760 (the phone relays it)--> Pixhawk

Pixhawk outputs: MAIN 1 fins (steering, the CH1 stick), MAIN 3 ESC(s) (throttle,
CH3), MAIN 5 scoop (follows CH5), AUX 1 the relay (brushes; only the Pixhawk
switches it). See WIRING_AND_SETUP.md and pixhawk/varuna_boat.param.

Who drives (the FS-i6's CH6 switch is the Pixhawk's mode switch):
  CH6 UP    -> MANUAL: your sticks, always, at once (the Pixhawk itself, and the
               phone also throws away any laptop stick command)
  CH6 DOWN  -> HOLD (stopped) until the app gives the boat a job:
     pool     the app's captain (src/lib/laptopCaptain.js) drives it in MANUAL by RC
              override of CH1 fins / CH3 throttle / CH5 scoop, relay on while it works.
              It says WHERE the plastic is; the heading pilot here (pool_pilot.py) steers
              by the Pixhawk's gyro with gains it trained after LEARNING the boat while
              you drove it (CH6 UP, /api/captain/learn, /api/captain/train)
     outdoors the drone's finds (GPS points) go to the Pixhawk as an AUTO mission:
              relay on, each point (with a short hold), relay off, then HOLD. The
              Pixhawk drives it by itself, even if the laptop link drops.

Safety: an app command older than 0.3 s, Stop, or the app's socket closing ends the
override at once and puts the boat in HOLD; overrides that stop arriving lapse on
the Pixhawk after RC_OVERRIDE_TIME (1 s). The hub never arms the boat (arm it with
the FS-i6: throttle down, fin stick full right for 2 s).

    py boat_hub.py                         (port 8001, phone http://varuna-boat:8080)
    py boat_hub.py --phone http://100.x.y.z:8080 --port 8091
    py boat_hub.py --mav tcp:127.0.0.1:5762   (a simulated Pixhawk, or COM5 for one on this laptop's USB)
"""

import argparse
import asyncio
import json
import math
import os
import re
import sys
import threading
import time
from collections import deque
from urllib.parse import urlparse

import requests
import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse

HERE = os.path.dirname(os.path.abspath(__file__))
# The Pixhawk link (MAVLink thread, modes, parameters, verified mission upload) is
# the boat Pi's tested one: boat-pi/mav_link.py (only imported, never changed).
sys.path.insert(0, os.path.join(HERE, "..", "boat-pi"))
from mav_link import BoatLink, LinkError, haversine_m, mavlink  # noqa: E402
from pool_pilot import PoolBrain  # noqa: E402
from captain_guard import DeckHold, WallGuard  # noqa: E402
from rl_captain import RLCaptain  # noqa: E402
from water_quality import DEFAULTS as WATER_DEFAULTS, PixhawkTurbidity  # noqa: E402
from esp32_link import PhoneEsp32  # noqa: E402
from phone_finder import PhoneFinder  # noqa: E402

# The boat phone's address right now: the same network first, Tailscale as the fallback.
FINDER = None
# The phone relays the Pixhawk over Wi-Fi / Tailscale: a heartbeat can be a few seconds late
# without the Pixhawk being gone (boat-pi's 3.5 s is for a cable). Lost only after this long.
PHONE_FC_TIMEOUT_S = 7.0

CONFIG_FILE = os.path.join(HERE, "hub_config.json")
HARD_MAX_THROTTLE = 0.6          # never more than 60 % from the laptop, whatever the app asks
# The BLDC + its sensorless ESC does not start at low throttle (2026-12-05: the 20 % motor
# test and the captain's 17-25 % did nothing; you drive it at 35-50 %). So: any throttle the
# captain asks for is at least the START point, and from standstill it gets a short KICK so
# the ESC catches the motor. hub_config.json "motor_start_pct" / "motor_kick_pct" change them.
MOTOR_START_PCT = 35
MOTOR_KICK_PCT, MOTOR_KICK_S = 50, 0.5
# TWIN THRUSTERS (2026-12-10, hub_config "drive": "twin", the default): two 2212 2200 KV motors
# on forward-only 30 A ESCs with 62 mm props UNDER WATER, mixed by the Pixhawk (skid steering).
# Water loads a prop ~800x more than air: at full throttle one would pull far more than 30 A
# (estimate ~60-80 A at 3S). So the laptop never sends more than TWIN_MAX_PCT (hub_config
# "max_throttle_pct" changes it - measure the current with a watt meter first). A prop in
# water starts the sensorless ESC easily: lower start point, short kick.
TWIN_MAX_PCT = 40
TWIN_START_PCT, TWIN_KICK_PCT, TWIN_KICK_S = 15, 30, 0.3
# The scoop is only ever fully UP or fully DOWN (2026-12-05: it stopped half way when the
# captain changed its mind mid-travel, or went to the FS-i6 knob's middle when a command
# paused). The hub owns CH5 while the AI has the boat: a change waits until the scoop has
# finished its travel, and with no command it stays where it last was. Travel time =
# scoop.lua's speed (scoop_speed_pct of a ~4000 us/s servo) + its soft start + margin.
SCOOP_AUTO_UP_S = 3.0            # plastic in the scoop: it stays up this long, whatever the captain asks
CMD_FRESH_S = 0.3                # an app command older than this = stop
AUTO_SCOOP_GAP_S = 4.0           # at most one auto scoop lift this often (one bottle = one lift)
SEND_HZ = 20                     # RC override to the Pixhawk while the captain drives
PHONE_MAV_PORT = 5760            # VARUNA Boat Link relays the Pixhawk's USB here
PILOT_SWITCH_US = 1230           # CH6 at or below this = UP = the pilot (the Pixhawk's MODE1 range)
GPS_MODES = ("AUTO", "RTL", "SMART_RTL", "GUIDED", "LOITER")
MAV_CMD_DO_SET_RELAY = 181

# What to tell the user when the boat can't be driven from the laptop now.
MODE_HELP = {
    "offline": "Pixhawk not connected: open VARUNA Boat Link on the boat phone, Pixhawk on its USB (OTG), "
               "phone on the laptop hotspot or Tailscale",
    "manual": "Your FS-i6 has the boat: flip the CH6 switch DOWN so the AI can drive",
    "radio_lost": "No signal from the FS-i6: turn the radio on (the Pixhawk keeps the boat stopped without it)",
    "disarmed": "The Pixhawk is not armed: CH6 UP, throttle down and the CH1 fin stick full right for 2 s, "
                "then flip CH6 DOWN",
    "gps_mission": "The Pixhawk is driving a GPS mission: press Stop first",
}

DEFAULT_CONFIG = {
    "phone_url": "http://boat-phone:8080",
    "video_mode": "pull",         # pull: newest frame only (low delay on any link); mjpeg: the phone's stream
    "mav": "",                    # "" = tcp:<phone>:5760 (the phone relays the Pixhawk); or COM5 / tcp:host:port
    "boat_mode": "auto",          # auto: drone GPS finds waiting -> Pixhawk AUTO mission, else the pool captain
                                  # pool: always the captain;  outdoor: only GPS missions
    "drive": "twin",              # twin: 2 thrusters steer by thrust (Pixhawk skid steering); fin: one rudder
    "steer_reverse": False,       # fins turn the wrong way for the captain: true
    "throttle_reverse": False,
    "scoop_up_us": 1000,          # CH5 values the captain sends for the scoop
    "scoop_down_us": 2000,
    "hold_s": 3,                  # GPS mission: seconds at each point
    "speed_mps": 0,               # GPS mission speed (0 = the Pixhawk's WP_SPEED / CRUISE_SPEED)
    "max_target_m": 500,          # GPS points farther than this from the boat are refused
    "relay_sw_invert": False,     # set by pixhawk_setup.py on firmware without RELAY1_INVERTED
    "vision": {                   # the Boat tab's camera AI settings
        "match_threshold": 0.55,
        "camera_long_range": False,
        "camera_long_range_max_m": 30,
        "wildlife_enabled": False,
    },
    "water": dict(WATER_DEFAULTS),  # the turbidity probe on the Pixhawk ADC 6.6V port (water_quality.py)
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        for k, v in saved.items():
            if k in ("vision", "water") and isinstance(v, dict):
                cfg[k].update(v)
            elif k in cfg or k == "ops_settings":
                cfg[k] = v
    except FileNotFoundError:
        pass
    except Exception as e:   # a broken file: keep the defaults, say so
        print(f"[hub] {CONFIG_FILE} unreadable ({e}); using defaults")
    return cfg


# --phone / --mav given on the command line (tests, a one-off run) are used for this run
# only: saving keeps the file's own phone_url / mav, so the next plain start is not
# pointed at them.
CLI_ONLY = {}


def save_config(cfg):
    out = dict(cfg)
    for k, v in CLI_ONLY.items():
        if out.get(k) == v["cli"]:
            out[k] = v["file"]
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    os.replace(tmp, CONFIG_FILE)


def mav_address(cfg):
    """Where the Pixhawk's MAVLink is: the config's "mav", else the boat phone's relay."""
    m = str(cfg.get("mav") or "").strip()
    if m:
        return m
    host = FINDER.host() if FINDER is not None else (urlparse(cfg["phone_url"]).hostname or "varuna-boat")
    return f"tcp:{host}:{PHONE_MAV_PORT}"


class Events:
    def __init__(self):
        self.items = deque(maxlen=120)
        self.lock = threading.Lock()

    def add(self, text, level="info"):
        with self.lock:
            self.items.append({"t": time.time(), "text": text, "level": level})
        print(f"[hub] {text}")

    def list(self):
        with self.lock:
            return list(self.items)


EVENTS = Events()


# ----------------------------------------------------------------------------- phone camera
PULL_WORKERS = 6        # "pull" video: this many /shot.jpg requests in flight (covers a slow mobile round trip)
PULL_MAX_FPS = 20       # ... and never more frames than this per second
JPEG_SOI = bytes([0xFF, 0xD8])


class PhoneCam:
    """Gets the phone's camera once and keeps the newest frame for every viewer.

    video_mode "pull" (default): asks the phone for its NEWEST frame (/shot.jpg), a few
    requests at a time. Nothing queues up, so the picture is never more than about one
    round trip old, even when Tailscale goes through a slow relay (the MJPEG stream
    backed up ~10 s there: the phone pushed frames faster than the relay carried them).
    video_mode "mjpeg": the phone's continuous /video stream (fine on a fast direct link).
    """

    def __init__(self, url_fn, mode_fn=lambda: "pull"):
        self.url_fn = url_fn
        self.mode_fn = mode_fn
        self.pull_lock = threading.Lock()
        self.pull_started = 0.0      # request start time of the newest frame shown (pull mode)
        self.pull_ok_t = 0.0
        self.pull_fail = 0
        self.cond = threading.Condition()
        self.frame = None
        self.seq = 0
        self.frame_time = 0.0
        self.stamps = deque(maxlen=90)
        self.connected = False
        self.error = ""
        self.viewers = 0
        self.last_viewer_t = 0.0
        self.reachable_t = 0.0       # the phone answered a light check (while nobody watches)
        threading.Thread(target=self._run, daemon=True, name="phone-cam").start()
        threading.Thread(target=self._probe, daemon=True, name="phone-probe").start()

    def _probe(self):
        # While nobody watches, a tiny check every 5 s tells the app "the camera is
        # there", so the Boat tab's camera AI opens the video (which then flows).
        while True:
            if not self.wanted():
                try:
                    r = requests.get(self.url_fn().rstrip("/") + "/status.json", timeout=3)
                    if r.status_code < 500:
                        self.reachable_t = time.time()
                except Exception:
                    pass
            time.sleep(5)

    def wanted(self):
        # Only pull the video while the app is watching (or did in the last 10 s):
        # no viewer = no Wi-Fi / mobile data and no phone CPU spent on it.
        return self.viewers > 0 or time.time() - self.last_viewer_t < 10

    def _publish(self, jpg):
        now = time.time()
        with self.cond:
            self.frame = jpg
            self.seq += 1
            self.frame_time = now
            self.stamps.append(now)
            self.connected = True
            self.cond.notify_all()

    def _pull_worker(self, k):
        gap = PULL_WORKERS / PULL_MAX_FPS
        time.sleep(k * gap / PULL_WORKERS)            # spread the workers out
        while True:
            if not self.wanted() or self.mode_fn() != "pull":
                time.sleep(0.3)
                continue
            t0 = time.time()
            try:
                r = requests.get(self.url_fn().rstrip("/") + "/shot.jpg", timeout=(3, 4))
                ok = r.status_code == 200 and r.content[:2] == JPEG_SOI
                if not ok:
                    raise RuntimeError(f"phone answered {r.status_code}")
                with self.pull_lock:
                    self.pull_ok_t, self.pull_fail = time.time(), 0
                    newer = t0 > self.pull_started and r.content != self.frame
                    if newer:
                        self.pull_started = t0
                if newer:                                  # an older reply that came late is dropped
                    self._publish(r.content)
            except Exception as e:  # noqa: BLE001
                with self.pull_lock:
                    self.pull_fail += 1
                self.error = str(e)[:160]
                time.sleep(1.0)
            time.sleep(max(0.0, gap - (time.time() - t0)))

    def _run(self):
        for k in range(PULL_WORKERS):
            threading.Thread(target=self._pull_worker, args=(k,), daemon=True, name=f"phone-shot-{k}").start()
        was = None
        while True:
            if not self.wanted():
                if self.connected:
                    self.connected = False
                time.sleep(0.3)
                continue
            if self.mode_fn() == "pull":
                url = self.url_fn().rstrip("/") + "/shot.jpg"
                ok = time.time() - self.pull_ok_t < 4
                if ok and was is not True:
                    self.error = ""
                    EVENTS.add(f"Boat camera connected ({url}, newest frame only: low delay)")
                    was = True
                elif not ok and self.pull_fail >= 3:
                    if self.connected:
                        self.connected = False
                    if was is not False:
                        EVENTS.add(f"Boat camera not reachable at {url} - is VARUNA Boat Link open and Tailscale on?", "warn")
                        was = False
                time.sleep(0.5)
                continue
            url = self.url_fn().rstrip("/") + "/video"
            try:
                with requests.get(url, stream=True, timeout=(4, 6)) as r:
                    r.raise_for_status()
                    self.error = ""
                    if was is not True:
                        EVENTS.add(f"Boat camera connected ({url})")
                    was = True
                    self._read(r)
            except Exception as e:
                self.error = str(e)[:160]
            if self.connected:
                self.connected = False
            if was is not False:
                EVENTS.add(f"Boat camera not reachable at {url} - is VARUNA Boat Link open and Tailscale on?", "warn")
                was = False
            time.sleep(2)

    def _read(self, r):
        buf = b""
        for chunk in r.iter_content(chunk_size=16384):
            if not self.wanted() or self.mode_fn() == "pull":
                return
            buf += chunk
            while True:
                a = buf.find(b"\xff\xd8")
                if a < 0:
                    buf = buf[-2:]
                    break
                b = buf.find(b"\xff\xd9", a + 2)
                if b < 0:
                    if a > 0:
                        buf = buf[a:]
                    if len(buf) > 4_000_000:
                        buf = b""
                    break
                jpg = buf[a:b + 2]
                buf = buf[b + 2:]
                self._publish(jpg)

    def fps(self):
        s = [t for t in self.stamps if time.time() - t < 3]
        return round((len(s) - 1) / (s[-1] - s[0]), 1) if len(s) > 2 and s[-1] > s[0] else 0.0

    def wait(self, after_seq, timeout=2.0):
        with self.cond:
            if self.seq <= after_seq:
                self.cond.wait(timeout)
            if self.seq <= after_seq:
                return None
            return self.seq, self.frame, self.frame_time

    def status(self):
        fresh = self.connected and time.time() - self.frame_time < 3
        idle_ok = not self.wanted() and time.time() - self.reachable_t < 12
        return {"connected": fresh or idle_ok, "streaming": fresh, "fps": self.fps() if fresh else 0,
                "url": self.url_fn(), "error": "" if (fresh or idle_ok) else self.error, "viewers": self.viewers}


# ----------------------------------------------------------------------------- the Pixhawk (through the boat phone)
class PhoneMav(BoatLink):
    """boat-pi's BoatLink, pointed at the boat phone's MAVLink relay (tcp:<phone>:5760)
    instead of a serial port, and also reading RC_CHANNELS (the CH6 switch: who drives)."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.rc = None               # {"ch": [ch1..ch18 us], "count", "rssi", "t"}
        self.brain = None            # the pool captain's PoolBrain (gets the gyro and TIMESYNC replies)
        self.water_v = (None, 0.0)   # (volts, time): the turbidity probe = the Pixhawk's battery 2 voltage
        self.on_imu = None           # callback(t, ax mg, ay mg): the wall guard's bump sensor
        self.gpsv = None             # (v_north, v_east, t) m/s from GLOBAL_POSITION_INT: the deck hold
        super().__init__(mav_address(cfg), 115200)

    @property
    def fc_connected(self):
        return self.target_system is not None and (time.time() - self.last_fc_heartbeat) < PHONE_FC_TIMEOUT_S

    def reconnect(self, why=""):
        """The phone's best address changed: drop the link, it reconnects to the new one."""
        if why:
            EVENTS.add(why)
        self._close()

    def _candidates(self):
        a = mav_address(self.cfg)
        self.configured = (a, 115200)
        return [(a, 115200)]

    def _summary(self):
        a = mav_address(self.cfg)
        seen = " ".join(str(v) for v in self._tried.values())
        if not self._tried:
            return "Looking for the Pixhawk..."
        if "cannot open" in seen or "error" in seen:
            where = a[4:] if a.startswith("tcp:") else a
            return (f"The boat phone does not answer at {where}: is VARUNA Boat Link open, and the phone on the "
                    "laptop hotspot / Tailscale?")
        return ("The boat phone answers but there is no Pixhawk heartbeat: is the Pixhawk powered and plugged "
                "into the phone (USB OTG), and did the phone allow USB access?")

    def _handle(self, msg):
        if msg.get_type() == "RC_CHANNELS" and (self.target_system is None
                                                 or msg.get_srcSystem() == self.target_system):
            self.rc = {"ch": [int(getattr(msg, f"chan{i}_raw", 0) or 0) for i in range(1, 19)],
                       "count": int(msg.chancount), "rssi": int(msg.rssi), "t": time.time()}
        elif msg.get_type() == "BATTERY_STATUS" and int(msg.id) == 1 and (
                self.target_system is None or msg.get_srcSystem() == self.target_system):
            mv = int(msg.voltages[0]) if msg.voltages else 65535
            if mv != 65535:
                self.water_v = (mv / 1000.0, time.time())
        b = self.brain
        if b is not None and (self.target_system is None or msg.get_srcSystem() == self.target_system):
            t = msg.get_type()
            if t == "ATTITUDE":
                b.yaw.feed(msg.time_boot_ms, msg.yawspeed)
            elif t == "TIMESYNC":
                b.on_timesync(msg.tc1, msg.ts1)
            elif t == "RAW_IMU" and self.on_imu is not None:
                self.on_imu(time.time(), msg.xacc, msg.yacc)       # ArduPilot sends milli-g
            elif t == "GLOBAL_POSITION_INT":
                self.gpsv = (msg.vx / 100.0, msg.vy / 100.0, time.time())
        super()._handle(msg)

    def _request_streams(self):
        super()._request_streams()
        self.set_message_rate(65, 20)                  # RC_CHANNELS: the CH6 switch + the learning drive's sticks
        self.set_message_rate(30, 25)                  # ATTITUDE: the gyro the pool captain steers by
        self.set_message_rate(27, 40)                  # RAW_IMU: the accelerometer = the wall guard's bump sensor
        self.set_message_rate(33, 5)                   # GLOBAL_POSITION_INT: GPS velocity for the deck hold
        self.set_message_rate(147, 4)                  # BATTERY_STATUS: battery 2 = the turbidity probe

    def mode(self):
        with self._state_lock:
            return self.state["flight_mode"]

    def download_mission(self):
        """Read the mission stored in the Pixhawk (MAVLink mission download), item by item."""
        self._require_fc()
        with self._cmd_lock:
            while not self._mission_q.empty():
                self._mission_q.get_nowait()
            self._mission_listen = True
            try:
                ts, tc = self.target_system, self.target_component

                def ask(send, want, pred, tries=3):
                    for _ in range(tries):
                        if not self._send(send):
                            raise LinkError("Lost the link to the Pixhawk while reading the mission.")
                        end = time.time() + 2.0
                        while time.time() < end:
                            try:
                                msg = self._mission_q.get(timeout=max(0.05, end - time.time()))
                            except Exception:
                                break
                            if msg.get_type() == "MISSION_ACK" and msg.type != mavlink.MAV_MISSION_ACCEPTED:
                                raise LinkError("The Pixhawk refused to send its mission.")
                            if msg.get_type() in want and pred(msg):
                                return msg
                    raise LinkError("The Pixhawk did not send its mission. Try Read again.")

                count = ask(lambda m: m.mav.mission_request_list_send(ts, tc, mavlink.MAV_MISSION_TYPE_MISSION),
                            ("MISSION_COUNT",), lambda m: True).count
                items = []
                for seq in range(count):
                    got = ask(lambda m: m.mav.mission_request_int_send(ts, tc, seq, mavlink.MAV_MISSION_TYPE_MISSION),
                              ("MISSION_ITEM_INT", "MISSION_ITEM"), lambda m: m.seq == seq)
                    k = 1e7 if got.get_type() == "MISSION_ITEM_INT" else 1.0
                    items.append({"seq": seq, "command": int(got.command), "frame": int(got.frame),
                                  "param1": got.param1, "param2": got.param2, "param3": got.param3,
                                  "param4": got.param4, "lat": got.x / k, "lng": got.y / k, "alt": got.z})
                self._send(lambda m: m.mav.mission_ack_send(ts, tc, mavlink.MAV_MISSION_ACCEPTED,
                                                            mavlink.MAV_MISSION_TYPE_MISSION))
                return items
            finally:
                self._mission_listen = False


class Jobs:
    """One background thread for Pixhawk commands that wait for an answer (mode
    changes, the relay, reading parameters), so the 20 Hz override loop never waits."""

    def __init__(self):
        self.q = deque()
        self.names = set()
        self.cv = threading.Condition()
        threading.Thread(target=self._run, daemon=True, name="pixhawk-jobs").start()

    def put(self, name, fn):
        with self.cv:
            if name in self.names:
                return False
            self.names.add(name)
            self.q.append((name, fn))
            self.cv.notify()
        return True

    def _run(self):
        while True:
            with self.cv:
                while not self.q:
                    self.cv.wait()
                name, fn = self.q.popleft()
            try:
                fn()
            except LinkError as e:
                EVENTS.add(f"Pixhawk: {e}", "warn")
            except Exception as e:                     # never let the thread die
                EVENTS.add(f"Pixhawk job {name} failed: {e}", "warn")
            finally:
                with self.cv:
                    self.names.discard(name)


class BoatDrive:
    """The pool: the app's captain drives the boat THROUGH the Pixhawk - MANUAL mode
    plus RC override of CH1 (fins), CH3 (throttle) and CH5 (scoop), 20x a second, only
    while the CH6 switch is DOWN and the Pixhawk is armed. Also: the relay (DO_SET_RELAY,
    so the Pixhawk switches it), and the Boat tab's short tests."""

    def __init__(self, cfg, link, jobs, brain=None):
        self.cfg, self.link, self.jobs = cfg, link, jobs
        self.brain = brain           # pool_pilot.PoolBrain: learns the boat, holds the heading
        self.pilot_block = ""        # why the heading pilot can't drive: untrained | no_gyro
        self.lock = threading.Lock()
        self.cmd = None              # {"thr", "steer", "scoop", "brushes", "at"} from the captain
        self.manual = None           # Boat tab test: {"what", "until", "scoop" | "relay"}
        self.overriding = False
        self.release_left = 0
        self.hold_wanted = False     # the captain drove: HOLD when it stops (switch still on AI)
        self.relay = None            # what the Pixhawk last accepted for the relay (None = unknown)
        self.relay_req = None        # what we want it to be (None = leave it to the GPS mission)
        self.relay_t = 0.0
        self.mode_t = 0.0
        self.sent = 0
        self.channels = [0] * 8      # the last override (us; 0 = the radio's own)
        self.rcp = {}                # RC1/RC3 calibration + FS_THR_VALUE from the Pixhawk
        self.rcp_for = None
        self.thr_watch = None
        self.kick_said = 0.0
        self.scoop_pos = "up"        # the scoop's last FULL position (the hub never sends a middle one)
        self.scoop_at = 0.0          # when that position was sent (a change waits for the travel)
        self.scoop_up_until = 0.0    # plastic in the scoop: keep it up until then
        self.scoop_owned = False     # the captain drove since CH6 went DOWN: the hub holds CH5
        self.spin_since = None       # when the captain's throttle went from 0 to running (the start kick)
        self.twin = cfg.get("drive", "twin") == "twin"
        self.guard = WallGuard()     # hit a wall / pushing with no progress -> scoop up, turn away (captain_guard.py)
        self.deck = DeckHold()       # the drone takes off / lands on the boat -> hold still
        self.override = None         # what the guard / deck hold did on the last tick
        self.last_fin = 0.0          # the steering sent last tick (the guard's "turning but not turning")
        link.on_imu = self.guard.feed_imu
        threading.Thread(target=self._run, daemon=True, name="boat-drive").start()

    # --- the app's side
    def command(self, thr, steer, scoop="up", brushes=False, lights=False, pilot=False, aim=None, hold=False,
                rl=False, steer_raw=None):
        """pilot=True: the captain gives a DIRECTION, not a fin position - aim = {off: -1 left
        .. 1 right edge of the picture, ft: the picture's time, id}, or hold = keep the
        heading - and the heading pilot (pool_pilot.py) steers; thr is the throttle limit."""
        thr = max(0.0, min(self.max_thr(), float(thr)))
        steer = max(-1.0, min(1.0, float(steer or 0)))
        pilot = bool(pilot) and self.brain is not None
        now = time.time()
        avoid = False
        if pilot:
            b = self.brain
            if isinstance(aim, dict):
                try:
                    model = b.drive_model()
                    off, ft = float(aim["off"]), float(aim["ft"])
                    bearing = b.pilot.bearing(model, off, ft)
                    self.guard.note_aim(now, aim.get("bottom"), off, bearing)
                    if self.guard.avoided(bearing, now):
                        avoid = True                   # that bottle is at the wall it just escaped from
                    else:
                        b.pilot.aim(model, off, ft, str(aim.get("id", "")))
                except (KeyError, TypeError, ValueError):
                    pass
            elif hold:
                if self.guard.blocking(now):
                    avoid = True                       # still finishing a run at the skipped bottle
                else:
                    b.pilot.hold()
            elif thr <= 0:
                b.pilot.reset()                        # nothing in sight: next time hold the heading of then
        with self.lock:
            if self.cmd is None or now - self.cmd["at"] > 3.0:
                self.guard.reset()                     # the captain (re)started: a fresh count
            self.cmd = {"thr": thr, "steer": steer, "scoop": scoop, "brushes": bool(brushes), "at": now,
                        "pilot": pilot, "avoid": avoid, "rl": bool(rl),
                        "steer_raw": steer if steer_raw is None else float(steer_raw)}

    def safe(self, why=""):
        with self.lock:
            had = self.cmd is not None or self.manual is not None
            self.cmd = None
            self.manual = None
        if why and had:
            EVENTS.add(f"Captain stopped: {why}")

    def test(self, what, secs, scoop=None, relay=False):
        """A short test from the Boat tab: the scoop (CH5 override) or the relay."""
        with self.lock:
            if self.cmd and time.time() - self.cmd["at"] <= CMD_FRESH_S:
                return False
            self.manual = {"what": what, "until": time.time() + secs, "scoop": scoop, "relay": relay}
        return True

    def manual_state(self):
        with self.lock:
            m = dict(self.manual) if self.manual else None
        return m if m and time.time() < m["until"] else None

    def fresh_cmd(self):
        with self.lock:
            c = dict(self.cmd) if self.cmd else None
        return c if c and time.time() - c["at"] <= CMD_FRESH_S else None

    def who(self, s=None):
        """Who can drive now: offline | radio_lost | manual (CH6 UP) | disarmed | gps_mission | ai."""
        link = self.link
        if not link.fc_connected:
            return "offline"
        s = s or link.snapshot()
        rc = link.rc
        if not rc or time.time() - rc["t"] > 2.0 or rc["count"] == 0:
            return "radio_lost"
        ch6 = rc["ch"][5]
        if ch6 in (0, 65535):
            return "radio_lost"
        if ch6 <= PILOT_SWITCH_US:
            return "manual"
        fs = self.rcp.get("FS_THR_VALUE") or 0
        if not self.overriding and fs and 0 < rc["ch"][2] < fs:
            return "radio_lost"                        # the receiver's failsafe throttle
        if not s["armed"]:
            return "disarmed"
        if s["flight_mode"] in GPS_MODES:
            return "gps_mission"
        return "ai"

    # --- stick values
    def _p(self, name, default):
        v = self.rcp.get(name)
        return float(v) if v else float(default)

    def _thr_us(self, thr):
        # Zero = RC3_TRIM (the stick's bottom after the radio calibration; the forward-only
        # ESC stops there), full = RC3_MAX. Reversing is the Pixhawk's job (RC3_REVERSED).
        lo, top = self._p("RC3_TRIM", 1000), self._p("RC3_MAX", 2000)
        return int(round(lo + thr * (top - lo)))

    def _steer_us(self, steer):
        if self.cfg.get("steer_reverse"):
            steer = -steer
        mid = self._p("RC1_TRIM", 1500)
        span = (self._p("RC1_MAX", 2000) - mid) if steer >= 0 else (mid - self._p("RC1_MIN", 1000))
        return int(round(mid + steer * span))

    def _fin_us(self, fin):
        # The heading pilot's fin: the STICK itself (it learned which way the boat turns),
        # so no steer_reverse here.
        mid = self._p("RC1_TRIM", 1500)
        span = (self._p("RC1_MAX", 2000) - mid) if fin >= 0 else (mid - self._p("RC1_MIN", 1000))
        return int(round(mid + max(-1.0, min(1.0, fin)) * span))

    # --- the motor's start point
    def _pct(self, key, default):
        try:
            v = float(self.cfg.get(key, default))
        except (TypeError, ValueError):
            v = float(default)
        return max(0.0, min(HARD_MAX_THROTTLE, v / 100.0))

    def start_floor(self):
        return self._pct("motor_start_pct", TWIN_START_PCT if self.twin else MOTOR_START_PCT)

    def max_thr(self):
        return self._pct("max_throttle_pct", TWIN_MAX_PCT if self.twin else 60)

    def _kick(self):
        return (self._pct("motor_kick_pct", TWIN_KICK_PCT if self.twin else MOTOR_KICK_PCT),
                TWIN_KICK_S if self.twin else MOTOR_KICK_S)

    def _run_thr(self, thr):
        """The throttle the captain wants, raised to the motor's start point (0 stays 0)."""
        return max(thr, self.start_floor()) if thr > 0.005 else 0.0

    def _motor_thr(self, thr, now):
        """What really goes to CH3: at least the start point, and a short kick from standstill."""
        if thr <= 0.005:
            self.spin_since = None
            return 0.0
        thr = max(thr, self.start_floor())
        if self.spin_since is None:
            self.spin_since = now
            if now - self.kick_said > 15:
                self.kick_said = now
                EVENTS.add(f"Captain: motor start - {round(self._kick()[0] * 100)}% kick, "
                           f"then at least {round(self.start_floor() * 100)}%")
        kick, kick_s = self._kick()
        if now - self.spin_since < kick_s:
            thr = max(thr, kick)
        return min(thr, self.max_thr())

    def _pilot_out(self, c):
        b = self.brain
        if b is None:
            self.pilot_block = "untrained"
            return None
        out = b.pilot.step(b.drive_model(), self._run_thr(c["thr"]))   # not trained yet: the starter settings
        while b.notes:
            EVENTS.add(*b.notes.popleft())
        if out is None:
            self.pilot_block = "no_gyro"
            return None
        self.pilot_block = ""
        return out

    def _guard_tick(self, c, s, now):
        """The wall guard / deck hold: an override for this tick, or None (the captain drives)."""
        b = self.brain
        last = b.yaw.latest() if b else None
        heading, rate = (last[1], last[2]) if last else (None, 0.0)
        g = self.link.gpsv
        if g is not None and s.get("gps_fix", 0) >= 3:
            self.guard.feed_gps_speed(g[2], math.hypot(g[0], g[1]))
        ov = None
        if self.deck.active(now):
            ov = self.deck.step(now, g if s.get("gps_fix", 0) >= 3 else None, s.get("heading"), heading, c["thr"])
            ov["by"] = "deck"
        else:
            gd = self.guard.step(now, c["thr"] if not c.get("avoid") else 0.0, heading, rate, self.last_fin)
            if gd is not None:
                ov = dict(gd, by="guard")
            elif c.get("avoid"):
                ov = {"mode": "stop", "why": "skipping a bottle at the wall", "by": "avoid"}
        while self.guard.events:
            EVENTS.add(*reversed(self.guard.events.pop(0)))
        self.override = ov
        return ov

    def _override_out(self, ov, c, now):
        b = self.brain
        model = b.drive_model()
        if ov["mode"] == "stop":
            self.pilot_block = ""
            return 0.0, 0.0
        b.pilot.set_target(ov["heading"])
        if ov["mode"] == "turn":
            return b.pilot.step(model, 0.0, now, turn=True)
        thr = ov.get("thr", self.start_floor())
        return b.pilot.step(model, thr, now)

    def _scoop_us(self, scoop):
        return int(self.cfg["scoop_down_us"] if scoop == "down" else self.cfg["scoop_up_us"])

    def scoop_travel_s(self):
        """How long the scoop takes from one end to the other (scoop.lua's speed)."""
        try:
            pct = float((self.cfg.get("ops_settings") or {}).get("scoop_speed_pct") or 50)
        except (TypeError, ValueError):
            pct = 50.0
        span = abs(float(self.cfg["scoop_down_us"]) - float(self.cfg["scoop_up_us"]))
        return span / (4000.0 * max(10.0, min(100.0, pct)) / 100.0) + 0.25 + 0.25

    def _scoop_full(self, want, now):
        """The captain's wish -> a FULL position, never reversed mid-travel."""
        want = "down" if want == "down" else "up"
        if now < self.scoop_up_until:
            want = "up"                                # plastic is in it: up and stay up
        # UP goes at once, even half way down (2026-12-10: a scoop still going down when the boat
        # reached the pool wall jammed on it). DOWN waits until the last move has finished.
        if want != self.scoop_pos and (want == "up" or now - self.scoop_at >= self.scoop_travel_s()):
            self.scoop_pos, self.scoop_at = want, now
        return self.scoop_pos

    def scoop_lift_now(self):
        """The camera saw plastic come into the scoop: up at once (CH5), and stay up."""
        now = time.time()
        with self.lock:
            self.scoop_up_until = now + SCOOP_AUTO_UP_S
            if self.scoop_pos != "up":
                self.scoop_pos, self.scoop_at = "up", now   # lifting a full scoop never waits

    def _load_params(self):
        got = {}
        for n in ("RC1_MIN", "RC1_TRIM", "RC1_MAX", "RC3_MIN", "RC3_TRIM", "RC3_MAX", "FS_THR_VALUE", "SERVO3_TRIM"):
            v = self.link.get_param(n, timeout=2.0)
            if v is not None:
                got[n] = v
        self.rcp = got
        if got:
            EVENTS.add("Pixhawk stick calibration read (RC1 / RC3)", "ok")

    def _set_relay(self, on):
        val = (not on) if self.cfg.get("relay_sw_invert") else on
        r = self.link.command_long(MAV_CMD_DO_SET_RELAY, [0, 1 if val else 0])
        if r == mavlink.MAV_RESULT_ACCEPTED:
            if self.relay != on:
                EVENTS.add(f"Relay (AUX OUT 1) {'ON' if on else 'OFF'}")
            self.relay = on
        else:
            raise LinkError(f"the relay command was refused ({r}); is RELAY1_PIN set (pixhawk_setup.py)?")

    def relay_off(self):
        self.relay_req = False
        self.relay_t = 0.0

    def main3_us(self):
        out = self.link.snapshot().get("servo_out") or []
        return int(out[2]) if len(out) > 2 and out[2] else None

    def check_main3(self, what, secs):
        """Watch the Pixhawk's MAIN OUT 3 (the ESC) for `secs` and say what it really sent."""
        rest = int(self._p("SERVO3_TRIM", 1000))      # MAIN OUT 3's own rest (motor stopped)
        top, end = None, time.time() + secs
        while time.time() < end:
            v = self.main3_us()
            if v is not None:
                top = v if top is None else max(top, v)
            time.sleep(0.1)
        if top is None:
            EVENTS.add(f"{what}: no output report from the Pixhawk (SERVO_OUTPUT_RAW) to check MAIN OUT 3", "warn")
        elif top >= rest + 40:
            EVENTS.add(f"{what}: the Pixhawk DID send throttle - MAIN OUT 3 went to {top} us (rest {rest} us). "
                       "If the motor did not turn, the fault is after the Pixhawk: the ESC plug on MAIN 3 (signal wire "
                       "on the top pin, ground on the bottom), the ESC's battery power, ESC calibration, or the "
                       "motor's 3 wires.", "warn")
        else:
            EVENTS.add(f"{what}: MAIN OUT 3 stayed at {top} us - the Pixhawk did not send throttle "
                       "(armed? mode? check the Pixhawk messages)", "warn")

    def _watch_captain_throttle(self, c, s, now):
        """While the captain asks for throttle, check once that MAIN OUT 3 really follows."""
        w = self.thr_watch
        if not (c and c["thr"] >= 0.08 and s["armed"] and s["flight_mode"] == "MANUAL" and self.overriding):
            self.thr_watch = None
            return
        if w is None:
            self.thr_watch = {"since": now, "top": 0, "said": False}
            return
        v = self.main3_us()
        if v:
            w["top"] = max(w["top"], v)
        if not w["said"] and now - w["since"] > 2.5:
            w["said"] = True
            rest = int(self._p("SERVO3_TRIM", 1000))      # MAIN OUT 3's own rest (motor stopped)
            run = self._run_thr(c["thr"])
            want = self._thr_us(run)
            if w["top"] >= rest + 40:
                EVENTS.add(f"Captain: throttle {round(run * 100)}% -> MAIN OUT 3 {w['top']} us (the Pixhawk drives "
                           "the ESC). Motor still? Then it's the ESC / its plug / its power / the motor.", "info")
            else:
                EVENTS.add(f"Captain asks {round(run * 100)}% ({want} us on CH3) but MAIN OUT 3 stays at "
                           f"{w['top'] or '?'} us: the Pixhawk is not passing the throttle on", "warn")

    def motor_test(self, pct, secs):
        """The Pixhawk's own motor test (it stops by itself). Returns (ok, message)."""
        try:
            started = time.time()
            r = self.link.command_long(mavlink.MAV_CMD_DO_MOTOR_TEST, [1, 0, float(pct), float(secs), 1, 0])
        except LinkError as e:
            return False, str(e)
        if r == mavlink.MAV_RESULT_ACCEPTED:
            return True, f"Motor test: {pct:g}% for {secs:g} s"
        why = self.link._latest_warning(started) or "refused"
        return False, f"The Pixhawk refused the motor test: {why} (disarm first, safety switch off)"

    # --- the loop
    def _run(self):
        while True:
            try:
                self._tick()
            except Exception as e:                     # never let the loop die
                EVENTS.add(f"Drive loop: {e}", "warn")
                time.sleep(1)
            time.sleep(1.0 / SEND_HZ)

    def _tick(self):
        link, now = self.link, time.time()
        if not link.fc_connected:
            self.overriding, self.release_left, self.relay, self.rcp_for = False, 0, None, None
            return
        if self.rcp_for != link.target_system:
            self.rcp_for = link.target_system
            self.jobs.put("rc_params", self._load_params)
        s = link.snapshot()
        who = self.who(s)
        c = self.fresh_cmd()
        m = self.manual_state()
        vals = None
        if self.brain is not None and who == "manual":
            # the learning drive (only while Learn is on, and only while your sticks really drive: MANUAL)
            self.brain.record(link.rc, self.rcp, s["armed"] and s["flight_mode"] == "MANUAL")
        if who != "ai":
            self.scoop_owned = False                   # CH6 UP etc.: the knob has the scoop again
        if c and who == "ai":
            self.scoop_owned = True
            vals = {5: self._scoop_us(self._scoop_full(c["scoop"], now))}
            if s["flight_mode"] != "MANUAL":
                self.spin_since = None
                if now - self.mode_t > 1.5:
                    self.mode_t = now
                    self.jobs.put("mode", lambda: link.set_mode("MANUAL"))
            elif c.get("pilot"):
                ov = self._guard_tick(c, s, now)
                if ov is not None:
                    vals[5] = self._scoop_us(self._scoop_full("up", now))   # scoop up at once
                    out = self._override_out(ov, c, now)
                else:
                    out = self._pilot_out(c)
                thr, fin = out if out else (0.0, 0.0)          # not trained / no gyro: stopped, fins centred
                self.last_fin = fin
                vals.update({1: self._fin_us(fin), 3: self._thr_us(self._motor_thr(thr, now))})
            elif c.get("rl"):
                # the trained AI captain (rl_captain.py): throttle + skid steering, behind the wall guard
                ov = self._guard_tick(c, s, now)
                if ov is not None:
                    vals[5] = self._scoop_us(self._scoop_full("up", now))   # scoop up at once
                    out = self._override_out(ov, c, now) if self.brain is not None else (0.0, 0.0)
                    thr, fin = out if out else (0.0, 0.0)
                    self.last_fin = fin
                    vals.update({1: self._fin_us(fin), 3: self._thr_us(self._motor_thr(thr, now))})
                else:
                    self.last_fin = c["steer_raw"]
                    vals.update({1: self._steer_us(c["steer"]), 3: self._thr_us(self._motor_thr(c["thr"], now))})
            else:
                vals.update({1: self._steer_us(c["steer"]), 3: self._thr_us(self._motor_thr(c["thr"], now))})
            self.hold_wanted = True
            self.relay_req = bool(c["brushes"])
            self._watch_captain_throttle(c, s, now)
        elif m and m.get("scoop") and who in ("ai", "disarmed"):
            vals = {5: self._scoop_us(m["scoop"])}
        if vals:
            link.rc_override_channels(vals, others=None)
            self.channels = [vals.get(i, 0) for i in range(1, 9)]
            self.overriding, self.release_left = True, 3
            self.sent += 1
        else:
            self.spin_since = None
            if who == "ai" and self.scoop_owned:
                # The AI has the boat but no command right now: fins + throttle back to the
                # radio (the motor stops in HOLD), the scoop STAYS at its full position - never
                # the knob's middle.
                with self.lock:
                    last = self.cmd["at"] if self.cmd else 0.0
                wish = self.scoop_pos if now - last < 2.0 else "up"     # a pause: stay; stopped: up
                link.rc_override_channels({1: 0, 3: 0, 5: self._scoop_us(self._scoop_full(wish, now))}, others=None)
                self.release_left = 3
            elif self.release_left > 0:
                link.rc_override_channels({1: 0, 3: 0, 5: 0}, others=None)   # back to the FS-i6 at once
                self.release_left -= 1
            self.overriding = False
            self.channels = [0] * 8
            if not c and self.hold_wanted:
                self.hold_wanted = False
                if s["flight_mode"] == "MANUAL" and who in ("ai", "disarmed"):
                    self.jobs.put("mode", lambda: link.set_mode("HOLD"))   # switch on AI: stopped = HOLD
        # The relay: on while the captain wants the brushes or a relay test runs, then off once.
        if m and m.get("relay"):
            self.relay_req = True
        elif not (c and who == "ai") and self.relay_req:
            self.relay_req = False
        want = self.relay_req
        if want is not None:
            if want == self.relay:
                if want is False:
                    self.relay_req = None              # off and confirmed: leave it alone now
            elif now - self.relay_t > 1.5:
                self.relay_t = now
                self.jobs.put("relay", lambda w=want: self._set_relay(w))

    def _pilot_status(self, c):
        b = self.brain
        if b is None:
            return None
        active = bool(c and c.get("pilot"))
        return {"trained": b.model is not None, "starter": b.model is None, "learning": b.learner.on,
                "block": self.pilot_block if active else "", **(b.pilot.info if active else {})}

    def status(self):
        s = self.link.snapshot()
        who = self.who(s)
        c = self.fresh_cmd()
        rc = self.link.rc or {}
        return {
            "connected": bool(s["fc_connected"]),
            "link": "pixhawk",
            "port": mav_address(self.cfg),
            "mode": who,
            "flight_mode": s["flight_mode"] if s["fc_connected"] else "OFFLINE",
            "armed": bool(s["armed"]) if s["fc_connected"] else False,
            "radio": list(rc.get("ch", [])[:6]),
            "outputs": list((s.get("servo_out") or [])[:5]),
            "rssi": rc.get("rssi"),
            "relay": self.relay,
            "driving": bool(c) and who == "ai" and self.overriding and s["flight_mode"] == "MANUAL",
            "channels": list(self.channels),
            "throttle": c["thr"] if c else 0.0,
            "steer": c["steer"] if c else 0.0,
            "pilot": self._pilot_status(c),
            "max_throttle": self.max_thr(),
            "drive": "twin" if self.twin else "fin",
            "guard": {**self.guard.status(), "override": (self.override or {}).get("by") if c else None,
                      "override_why": (self.override or {}).get("why", "") if c else ""},
            "deck": self.deck.status(),
            "error": "" if s["fc_connected"] else (s.get("link_error") or "Pixhawk not connected"),
            "steer_reverse": bool(self.cfg.get("steer_reverse")),
        }


MAV_CMD_NAV_LOITER_TIME = 19
MAV_CMD_DO_JUMP = 177
PLAN_MAX_POINTS = 300


class PlannedMission:
    """The Mission tab's boat plan (like Mission Planner / QGroundControl): waypoints in
    YOUR order, each with a hold time, an optional speed change and brushes on/off,
    then HOLD or RTL at the end, optionally repeated. Uploaded to the Pixhawk (and read
    back to check), then driven by the Pixhawk itself in AUTO - also if the laptop link
    drops. CH6 UP on the FS-i6 always takes the boat back (the mission pauses)."""

    def __init__(self, cfg, link, drive, gps):
        self.cfg, self.link, self.drive, self.gps = cfg, link, drive, gps
        self.lock = threading.RLock()
        self.state = "none"          # none | ready (uploaded) | running | paused | done | replaced
        self.name = ""
        self.wps = []                # the plan as the app sent it (after checks)
        self.opts = {}
        self.nav_seq = {}            # mission seq -> waypoint index (0-based)
        self.count = 0
        self.first_nav = 1
        self.reached = []            # waypoint indexes reached (this run)
        self.last_reached = None
        self.upload_t = 0.0
        self.left_auto_t = None
        self.busy = False
        self.message = ""
        link.on_item_reached(self._reached)
        threading.Thread(target=self._run, daemon=True, name="planned-mission").start()

    # --- building
    @staticmethod
    def clean(wps):
        out, bad = [], 0
        for w in (wps or [])[:PLAN_MAX_POINTS]:
            try:
                lat, lng = float(w.get("lat")), float(w.get("lng", w.get("lon")))
            except (TypeError, ValueError, AttributeError):
                bad += 1
                continue
            if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
                bad += 1
                continue
            kind = w.get("type") if w.get("type") in ("waypoint", "loiter") else "waypoint"
            try:
                hold = max(0, min(3600, int(float(w.get("hold_s") or 0))))
            except (TypeError, ValueError):
                hold = 0
            try:
                speed = max(0.0, min(5.0, float(w.get("speed_mps") or 0)))
            except (TypeError, ValueError):
                speed = 0.0
            brushes = w.get("brushes") if w.get("brushes") in ("on", "off") else ""
            out.append({"lat": lat, "lng": lng, "type": kind, "hold_s": hold, "speed_mps": speed, "brushes": brushes})
        return out, bad

    def build(self, wps, opts, here=None):
        """MAVLink items + {seq: waypoint index} + the first NAV seq."""
        inv = bool(self.cfg.get("relay_sw_invert"))
        relay = lambda on: {"command": MAV_CMD_DO_SET_RELAY, "param1": 0,   # noqa: E731
                            "param2": (0 if on else 1) if inv else (1 if on else 0)}
        home = here or (wps[0]["lat"], wps[0]["lng"])
        items = [{"command": mavlink.MAV_CMD_NAV_WAYPOINT, "lat": home[0], "lng": home[1]}]   # 0: home slot
        if opts.get("speed_mps", 0) > 0:
            items.append({"command": mavlink.MAV_CMD_DO_CHANGE_SPEED, "param1": 1,
                          "param2": float(opts["speed_mps"]), "param3": -1})
        if opts.get("brushes_all"):
            items.append(relay(True))
        first_nav = len(items)
        nav = {}
        for i, w in enumerate(wps):
            nav[len(items)] = i
            if w["type"] == "loiter":
                items.append({"command": MAV_CMD_NAV_LOITER_TIME, "param1": max(1, w["hold_s"]),
                              "lat": w["lat"], "lng": w["lng"]})
            else:
                items.append({"command": mavlink.MAV_CMD_NAV_WAYPOINT, "param1": w["hold_s"],
                              "lat": w["lat"], "lng": w["lng"]})
            if w["speed_mps"] > 0:                       # from this point on
                items.append({"command": mavlink.MAV_CMD_DO_CHANGE_SPEED, "param1": 1,
                              "param2": w["speed_mps"], "param3": -1})
            if w["brushes"]:
                items.append(relay(w["brushes"] == "on"))
        repeat = int(opts.get("repeat") or 0)
        if repeat > 0:
            items.append({"command": MAV_CMD_DO_JUMP, "param1": first_nav, "param2": repeat})
        if opts.get("brushes_all"):
            items.append(relay(False))
        if opts.get("end") == "rtl":
            items.append({"command": mavlink.MAV_CMD_NAV_RETURN_TO_LAUNCH})
        return items, nav, first_nav

    # --- actions
    def upload(self, name, wps, opts):
        with self.lock:
            if self.busy:
                return {"success": False, "message": "Busy talking to the Pixhawk - one moment"}
            self.busy = True
        try:
            if not self.link.fc_connected:
                return {"success": False, "message": MODE_HELP["offline"]}
            if self.link.mode() in GPS_MODES and self.state == "running":
                return {"success": False, "message": "The boat is driving the mission: Pause it first, then upload"}
            if self.gps.summary()["state"] == "running":
                return {"success": False, "message": "Live collect is driving the boat: stop it first"}
            clean, bad = self.clean(wps)
            if not clean:
                return {"success": False, "message": "No valid waypoints in the plan"}
            opts = {"speed_mps": max(0.0, min(5.0, float(opts.get("speed_mps") or 0))),
                    "end": "rtl" if opts.get("end") == "rtl" else "hold",
                    "repeat": max(0, min(50, int(opts.get("repeat") or 0))),
                    "brushes_all": bool(opts.get("brushes_all"))}
            s = self.link.snapshot()
            here = (s["lat"], s["lng"]) if s["lat"] is not None and (s["gps_fix"] or 0) >= 3 else None
            items, nav, first_nav = self.build(clean, opts, here)
            if self.link.mode() in GPS_MODES:
                self.link.set_mode("HOLD")                 # never change the mission under a running AUTO
            self.gps.clear()                               # the Pixhawk's mission is this plan now
            with self.gps.lock:
                self.gps.state = "off"
            self.link.upload_mission(items)                # raises on any failure; read back + checked
            with self.lock:
                self.name, self.wps, self.opts = str(name or "Boat mission")[:60], clean, opts
                self.nav_seq, self.count, self.first_nav = nav, len(items), first_nav
                self.reached, self.state, self.upload_t, self.left_auto_t = [], "ready", time.time(), None
                self.message = (f"'{self.name}' is in the Pixhawk: {len(clean)} waypoint(s), {len(items)} items "
                                f"(read back and checked). Press Start.")
            EVENTS.add(self.message, "ok")
            return {"success": True, "message": self.message + (f" ({bad} bad point(s) left out)" if bad else ""),
                    "items": len(items), "waypoints": len(clean)}
        except LinkError as e:
            return {"success": False, "message": f"Upload failed: {e}"}
        finally:
            self.busy = False

    def start(self, from_wp=None):
        with self.lock:
            if self.state in ("none", "replaced"):
                return {"success": False, "message": "Upload the plan to the boat first"}
            if self.busy:
                return {"success": False, "message": "Busy talking to the Pixhawk - one moment"}
            self.busy = True
        try:
            s = self.link.snapshot()
            who = self.drive.who(s)
            if who in ("offline", "manual", "radio_lost", "disarmed"):
                return {"success": False, "message": MODE_HELP[who]}
            if s["lat"] is None or (s["gps_fix"] or 0) < 3:
                return {"success": False, "message": f"No GPS fix on the boat yet ({s['satellites'] or 0} satellites): "
                                                     "the boat phone needs a clear view of the sky"}
            far_m = float(self.cfg.get("plan_max_m") or 3000)
            far = [i + 1 for i, w in enumerate(self.wps) if haversine_m(s["lat"], s["lng"], w["lat"], w["lng"]) > far_m]
            if far:
                return {"success": False, "message": f"Waypoint(s) {', '.join(map(str, far[:5]))} are more than "
                                                     f"{far_m:g} m from the boat: is this the right plan / place?"}
            self.drive.safe()
            self.drive.relay_req = None                    # the mission switches the relay now
            resume = from_wp is None and self.state == "paused"
            if not resume:
                idx = max(0, min(len(self.wps) - 1, int(from_wp or 1) - 1))
                seq = next((q for q, i in self.nav_seq.items() if i == idx), self.first_nav)
                if idx == 0:
                    seq = 1                                 # from the top: also the speed / brushes items
                self.link.set_current_item(seq, next((q for q, i in self.nav_seq.items() if i == idx), None))
                with self.lock:
                    self.reached = [i for i in self.reached if i < idx]
                    self.last_reached = None
            self.link.set_mode("AUTO")
            with self.lock:
                self.state, self.left_auto_t = "running", None
                self.message = (f"{'Carrying on with' if resume else 'Driving'} '{self.name}' (AUTO): "
                                "the Pixhawk steers by itself. CH6 UP takes the boat back.")
            EVENTS.add(self.message, "ok")
            return {"success": True, "message": self.message}
        except LinkError as e:
            return {"success": False, "message": f"Not started: {e}"}
        finally:
            self.busy = False

    def read_back(self):
        """What is in the Pixhawk now, turned back into waypoints for the map."""
        items = self.link.download_mission()
        navs = (mavlink.MAV_CMD_NAV_WAYPOINT, MAV_CMD_NAV_LOITER_TIME)
        nav_idx = [k for k, it in enumerate(items) if k > 0 and it["command"] in navs]
        first_nav, last_nav = (nav_idx[0], nav_idx[-1]) if nav_idx else (len(items), len(items))
        wps, last = [], None
        jump, end, brushes_all, speed_all = 0, "hold", False, 0.0
        for k, it in enumerate(items):
            if k == 0:                                     # item 0 = home
                continue
            c = it["command"]
            if c in navs:
                last = {"lat": it["lat"], "lng": it["lng"], "type": "loiter" if c == MAV_CMD_NAV_LOITER_TIME else "waypoint",
                        "hold_s": int(it["param1"] or 0), "speed_mps": 0, "brushes": ""}
                wps.append(last)
            elif c == mavlink.MAV_CMD_DO_CHANGE_SPEED:
                if k < first_nav:
                    speed_all = round(float(it["param2"]), 2)
                elif last is not None:
                    last["speed_mps"] = round(float(it["param2"]), 2)
            elif c == MAV_CMD_DO_SET_RELAY:
                on = (it["param2"] > 0.5) != bool(self.cfg.get("relay_sw_invert"))
                if k < first_nav:
                    brushes_all = brushes_all or on
                elif k > last_nav and brushes_all and not on:
                    pass                                   # the mission-end "brushes off"
                elif last is not None:
                    last["brushes"] = "on" if on else "off"
            elif c == MAV_CMD_DO_JUMP:
                jump = int(it["param2"])
            elif c == mavlink.MAV_CMD_NAV_RETURN_TO_LAUNCH:
                end = "rtl"
        return {"speed_mps": speed_all,"success": True, "count": len(items), "waypoints": wps, "end": end, "repeat": jump,
                "brushes_all": brushes_all, "items": items,
                "message": f"Read {len(items)} items ({len(wps)} waypoints) from the Pixhawk"}

    # --- what the Pixhawk reports
    def _reached(self, seq):
        with self.lock:
            if self.state != "running" or seq not in self.nav_seq:
                return
            i = self.nav_seq[seq]
            self.last_reached = i
            if i not in self.reached:
                self.reached.append(i)
            last = max(self.nav_seq.values())
            if i == last and not self.opts.get("repeat") and self.opts.get("end") != "rtl":
                self.state = "done"
                self.message = f"'{self.name}' finished: the boat holds at the last waypoint"
        EVENTS.add(f"Reached waypoint {i + 1}", "ok")

    def _run(self):
        while True:
            time.sleep(1.0)
            try:
                self._watch()
            except Exception as e:  # noqa: BLE001
                EVENTS.add(f"Planned mission: {e}", "warn")

    def _watch(self):
        if self.state in ("ready", "running", "paused", "done") and self.gps.last_upload > self.upload_t:
            with self.lock:
                self.state = "replaced"
                self.message = "Live collect sent its own mission to the Pixhawk: upload the plan again to use it"
            return
        if self.state != "running" or self.busy:
            return
        mode = self.link.mode() if self.link.fc_connected else None
        if mode == "AUTO" or mode is None:
            self.left_auto_t = None
            return
        self.left_auto_t = self.left_auto_t or time.time()
        if time.time() - self.left_auto_t > 2.0:
            with self.lock:
                at_end = self.wps and self.last_reached == len(self.wps) - 1
                done_rtl = mode == "RTL" and self.opts.get("end") == "rtl"
                done = done_rtl or (at_end and mode == "HOLD")
                self.state = "done" if done else "paused"
                self.message = ("Mission done: the boat is coming home (RTL)" if done_rtl else
                                f"'{self.name}' finished: the boat holds at the last waypoint" if done else
                                f"The boat left AUTO ({mode}): mission paused. Start carries on from where it was.")
            EVENTS.add(self.message, "ok" if done else "warn")

    def summary(self):
        s = self.link.snapshot()
        with self.lock:
            cur = self.nav_seq.get(s.get("mission_seq")) if self.state == "running" else None
            return {"state": self.state, "name": self.name, "message": self.message, "busy": self.busy,
                    "waypoints": self.wps, "options": self.opts, "items": self.count,
                    "current": None if cur is None else cur + 1, "reached": [i + 1 for i in self.reached],
                    "mode": s.get("flight_mode"), "who": self.drive.who(s)}


def _nearest_order(start, pts):
    """Greedy nearest-next order from `start` (lat, lng)."""
    left, out, cur = list(pts), [], start
    while left:
        nxt = min(left, key=lambda t: haversine_m(cur[0], cur[1], t["lat"], t["lng"]))
        out.append(nxt)
        left.remove(nxt)
        cur = (nxt["lat"], nxt["lng"])
    return out


class GpsMissions:
    """Outdoors: GPS points (the drone's finds, or a planned list) become a Pixhawk AUTO
    mission - relay ON, every point (hold a few seconds), relay OFF, then HOLD (or RTL).
    The Pixhawk drives it on its own, also if the laptop link drops. New finds while it
    runs are added by re-planning (nearest first) and uploading again."""

    def __init__(self, cfg, link, drive, on_collected):
        self.cfg, self.link, self.drive, self.on_collected = cfg, link, drive, on_collected
        self.lock = threading.RLock()
        self.targets = {}            # id -> {"id", "lat", "lng", "label", "state"}  pending|going|collected|skipped
        self.state = "off"           # off | running | paused | done
        self.kind = "live"           # live (drone finds) | plan (/api/mission/upload)
        self.name = "Live collect"
        self.hold_s = None
        self.speed = None
        self.rtl_end = False
        self.seq_ids = {}            # mission seq -> target id
        self.reached = []
        self.dirty = False
        self.busy = False
        self.last_upload = 0.0
        self.left_auto_t = None
        self.message = ""
        link.on_item_reached(self._reached)
        threading.Thread(target=self._run, daemon=True, name="gps-missions").start()

    # --- points
    def add(self, items, kind="live"):
        n = 0
        with self.lock:
            if kind != self.kind:
                self.targets = {k: v for k, v in self.targets.items() if v["state"] == "collected"}
                self.kind = kind
                self.name = "Live collect" if kind == "live" else self.name
            for it in items or []:
                try:
                    lat, lng = float(it.get("lat")), float(it.get("lng", it.get("lon")))
                except (TypeError, ValueError):
                    continue
                if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
                    continue
                tid = str(it.get("id") or f"{lat:.6f},{lng:.6f}")[:80]
                label = str(it.get("object_class") or it.get("label") or "plastic")[:40]
                old = self.targets.get(tid)
                if old and old["state"] in ("collected", "skipped"):
                    continue
                if old:
                    if haversine_m(old["lat"], old["lng"], lat, lng) > 1.0:
                        old.update(lat=lat, lng=lng)
                        self.dirty = True
                    continue
                self.targets[tid] = {"id": tid, "lat": lat, "lng": lng, "label": label, "state": "pending"}
                self.dirty = True
                n += 1
        return n

    def waiting(self):
        with self.lock:
            return [t for t in self.targets.values() if t["state"] in ("pending", "going")]

    # --- start / stop
    def start(self, hold_s=None, speed=None):
        """Plan + upload + AUTO. Returns {success, message} ({empty: True} if no points)."""
        with self.lock:
            if self.busy:
                return {"success": False, "message": "Still sending the mission to the Pixhawk - one moment"}
            if not self.waiting():
                return {"success": False, "empty": True, "message": "No GPS points waiting for the boat"}
            self.busy = True
        try:
            s = self.link.snapshot()
            who = self.drive.who(s)
            if who in ("offline", "manual", "radio_lost", "disarmed"):
                return {"success": False, "message": MODE_HELP[who]}
            if s["lat"] is None or (s["gps_fix"] or 0) < 3:
                return {"success": False, "message": f"No GPS fix on the boat yet ({s['satellites'] or 0} satellites): "
                                                     "the boat phone needs a clear view of the sky"}
            if hold_s is not None:
                self.hold_s = hold_s
            if speed is not None:
                self.speed = speed
            self.drive.safe()
            self._go(s)
            return {"success": True, "message": self.message}
        except LinkError as e:
            self.message = f"Mission not started: {e}"
            EVENTS.add(self.message, "warn")
            return {"success": False, "message": self.message}
        finally:
            self.busy = False

    def _go(self, s):
        """Upload the waiting points (nearest first) and drive them in AUTO."""
        cfg = self.cfg
        with self.lock:
            pts = self.waiting()
            far_m = float(cfg.get("max_target_m") or 500)
            here = (s["lat"], s["lng"])
            far = [t for t in pts if haversine_m(here[0], here[1], t["lat"], t["lng"]) > far_m]
            for t in far:
                t["state"] = "skipped"
            if far:
                EVENTS.add(f"{len(far)} GPS point(s) more than {far_m:g} m away skipped", "warn")
            pts = _nearest_order(here, [t for t in pts if t not in far])
            if not pts:
                raise LinkError("every GPS point is too far from the boat")
            self.dirty = False
        hold = self.hold_s if self.hold_s is not None else cfg.get("hold_s", 3)
        speed = self.speed if self.speed is not None else cfg.get("speed_mps", 0)
        inv = bool(cfg.get("relay_sw_invert"))
        on, off = (0, 1) if inv else (1, 0)
        items = [{"command": mavlink.MAV_CMD_NAV_WAYPOINT, "lat": here[0], "lng": here[1]},     # 0: home slot
                 {"command": MAV_CMD_DO_SET_RELAY, "param1": 0, "param2": on}]                 # brushes on
        if speed and float(speed) > 0:
            items.append({"command": mavlink.MAV_CMD_DO_CHANGE_SPEED, "param1": 1, "param2": float(speed), "param3": -1})
        first_nav = len(items)
        seq_ids = {}
        for t in pts:
            seq_ids[len(items)] = t["id"]
            items.append({"command": mavlink.MAV_CMD_NAV_WAYPOINT, "param1": max(0, int(hold)),
                          "lat": t["lat"], "lng": t["lng"]})
        items.append({"command": MAV_CMD_DO_SET_RELAY, "param1": 0, "param2": off})        # brushes off
        if self.rtl_end:
            items.append({"command": mavlink.MAV_CMD_NAV_RETURN_TO_LAUNCH})
        if self.link.mode() == "AUTO":
            self.link.set_mode("HOLD")                 # never change the mission under a running AUTO
        self.drive.relay_req = None                    # the mission switches the relay now
        self.link.upload_mission(items)
        self.link.set_current_item(1, first_nav)
        self.link.set_mode("AUTO")
        with self.lock:
            self.seq_ids = seq_ids
            for t in pts:
                t["state"] = "going"
            self.state = "running"
            self.last_upload = time.time()
            self.left_auto_t = None
            self.message = f"The Pixhawk is driving to {len(pts)} GPS point(s) (AUTO)"
        EVENTS.add(self.message, "ok")

    def stop(self, why="Stop", rtl=False, paused=False):
        with self.lock:
            was = self.state
            self.state = "paused" if paused and was == "running" else ("off" if was != "done" else "done")
            for t in self.targets.values():
                if t["state"] == "going":
                    t["state"] = "pending"
        msgs = []
        if self.link.fc_connected:
            mode = self.link.mode()
            want = "RTL" if rtl else "HOLD"
            if rtl or mode in GPS_MODES:
                try:
                    msgs.append(self.link.set_mode(want))
                except LinkError as e:
                    msgs.append(str(e))
            if was in ("running", "paused") or rtl:
                self.drive.relay_off()
        if was == "running":
            self.message = f"{why}: the boat is in {'RTL' if rtl else 'HOLD'}"
            EVENTS.add(self.message, "warn")
        return " ".join(m for m in msgs if m)

    def skip(self, tid):
        with self.lock:
            t = self.targets.get(str(tid))
            if t and t["state"] != "collected":
                t["state"] = "skipped"
                self.dirty = True
                return True
        return False

    def retry(self, tid):
        with self.lock:
            t = self.targets.get(str(tid))
            if t and t["state"] == "skipped":
                t["state"] = "pending"
                self.dirty = True
                return True
        return False

    def clear(self):
        with self.lock:
            self.targets = {k: v for k, v in self.targets.items() if v["state"] == "collected"}
            self.dirty = False

    # --- what the Pixhawk reports
    def _reached(self, seq):
        with self.lock:
            tid = self.seq_ids.get(seq)
            t = self.targets.get(tid) if tid else None
            if not t or t["state"] == "collected":
                return
            t["state"] = "collected"
            self.reached.append(tid)
            self.reached = self.reached[-500:]
            left = [x for x in self.targets.values() if x["state"] == "going"]
            if not left and self.state == "running":
                self.state = "done"
                self.message = "All GPS points reached: relay off, the boat holds there"
        EVENTS.add(f"Reached GPS point {len(self.reached)} ({t['label']})", "ok")
        try:
            self.on_collected(t["label"])
        except Exception:
            pass

    def _run(self):
        while True:
            time.sleep(1.0)
            try:
                self._watch()
            except Exception as e:
                EVENTS.add(f"GPS mission: {e}", "warn")

    def _watch(self):
        if self.busy:
            return
        if self.state == "done" and self.dirty and self.waiting():
            # Live collect waits for new finds: the boat goes on by itself while its
            # switch is still on AI and nobody took it (it holds at the last point).
            if self.link.fc_connected and self.link.mode() == "HOLD" and self.drive.who() == "ai":
                self.busy = True
                try:
                    self._go(self.link.snapshot())
                except LinkError as e:
                    self.message = f"Could not go to the new points: {e}"
                    EVENTS.add(self.message, "warn")
                    self.dirty = False
                finally:
                    self.busy = False
            return
        if self.state != "running":
            return
        mode = self.link.mode() if self.link.fc_connected else None
        if mode == "AUTO" or mode is None:
            self.left_auto_t = None
        else:
            # The FS-i6 took the boat (CH6 UP), a failsafe acted, or someone changed the mode.
            self.left_auto_t = self.left_auto_t or time.time()
            if time.time() - self.left_auto_t > 2.0:
                with self.lock:
                    self.state = "paused"
                    for t in self.targets.values():
                        if t["state"] == "going":
                            t["state"] = "pending"
                    self.message = f"The boat left AUTO ({mode}): press Start to carry on"
                EVENTS.add(self.message, "warn")
            return
        if self.dirty and time.time() - self.last_upload > 5.0:
            self.busy = True
            try:
                self._go(self.link.snapshot())
            except LinkError as e:
                self.message = f"Could not add the new points: {e}"
                EVENTS.add(self.message, "warn")
                self.last_upload = time.time()
            finally:
                self.busy = False

    def summary(self):
        with self.lock:
            ts = list(self.targets.values())
            counts = {k: sum(1 for t in ts if t["state"] == k) for k in ("pending", "going", "collected", "skipped")}
            return {
                "state": self.state, "kind": self.kind, "name": self.name, "message": self.message,
                "busy": self.busy,
                "targets": [dict(t) for t in ts][-200:],
                "collected": [t["id"] for t in ts if t["state"] == "collected"],
                "reached": list(self.reached),
                "counts": {**counts, "collected": counts["collected"]},
            }


# ----------------------------------------------------------------------------- the app captain's report
class CaptainReport:
    """What the app's captain (src/lib/laptopCaptain.js) is doing, as it reports it.
    The Boat tab and the VARUNA Assistant read it back in the shapes they already
    know (/api/ops/status, telemetry `captain` / `live`)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.r = {"on": False, "paused": False, "phase": "off", "why": "", "thr": 0.0, "steer": 0.0, "scoop": "up",
                  "target": None, "collected": 0, "limit": 0.25}
        self.say = None              # {"text", "level", "t"}: the line the assistant says
        self.at = 0.0
        self.last_label = "plastic"  # what it last went for (for the catch log)


    def update(self, rep):
        """Returns how many new pieces the captain collected since the last report."""
        with self.lock:
            before = int(self.r.get("collected") or 0)
            for k in self.r:
                if k in rep:
                    self.r[k] = rep[k]
            if rep.get("target"):
                self.last_label = str(rep["target"].get("label") or "plastic")
            self.at = time.time()
            now = int(self.r.get("collected") or 0)
            return now - before if now > before else 0

    def set_say(self, text, level="info"):
        with self.lock:
            self.say = {"text": str(text)[:200], "level": level, "t": time.time()}

    def gone(self):
        with self.lock:
            self.r.update({"on": False, "phase": "off", "thr": 0.0, "steer": 0.0, "scoop": "up", "target": None})

    def get(self):
        with self.lock:
            return dict(self.r), (dict(self.say) if self.say else None)


# ----------------------------------------------------------------------------- catch counter
CATCH_FILE = os.path.join(HERE, "catch_log.json")
BIN_CAPACITY = 30


class CatchLog:
    """Every piece the captain (or the ramp camera) collected: {t, label, source}. Kept in
    catch_log.json next to this file, so the counts survive a restart."""

    def __init__(self):
        self.lock = threading.Lock()
        self.items = []
        self.bin_since = 0.0         # "Reset bin" time: the bin counts items after it
        try:
            with open(CATCH_FILE, encoding="utf-8") as f:
                d = json.load(f)
            self.items = [i for i in d.get("items", []) if isinstance(i, dict)][-5000:]
            self.bin_since = float(d.get("bin_since") or 0)
        except FileNotFoundError:
            pass
        except Exception as e:
            print(f"[hub] {CATCH_FILE} unreadable ({e}); starting a new catch log")

    def _save(self):
        tmp = CATCH_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"items": self.items, "bin_since": self.bin_since}, f)
        os.replace(tmp, CATCH_FILE)

    def add(self, label, source="captain", score=None):
        with self.lock:
            self.items.append({"t": time.time(), "label": str(label or "plastic")[:40], "source": source,
                               **({"score": round(float(score), 3)} if isinstance(score, (int, float)) else {})})
            self.items = self.items[-5000:]
            self._save()

    def empty_bin(self):
        with self.lock:
            self.bin_since = time.time()
            self._save()

    def summary(self, limit=40):
        with self.lock:
            items = list(self.items)
            since = self.bin_since
        day0 = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        today = [i for i in items if i["t"] >= day0]

        def by_label(lst):
            out = {}
            for i in lst:
                out[i["label"]] = out.get(i["label"], 0) + 1
            return out

        in_bin = sum(1 for i in items if i["t"] >= since)
        return {
            "success": True,
            "today": {"total": len(today), "by_label": by_label(today)},
            "all_time": {"total": len(items), "by_label": by_label(items)},
            "bin": {"count": in_bin, "capacity": BIN_CAPACITY, "pct": round(100 * in_bin / BIN_CAPACITY, 1)},
            "items": list(reversed(items[-max(0, int(limit)):])) if limit else [],
        }


# ----------------------------------------------------------------------------- web API
def build_app(cfg, cam, link, drive, gps, catch, plan=None, water=None, esp=None, rl=None):
    app = FastAPI(title="VARUNA boat hub")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    started = time.time()
    cap = CaptainReport()
    HOMING = {"search": "search", "approach": "track", "final": "capture", "settle": "confirm"}
    SETTINGS_KEYS = ("phone_url", "mav", "boat_mode", "steer_reverse", "scoop_up_us", "scoop_down_us",
                     "hold_s", "speed_mps", "max_target_m")

    def vision_block(r):
        t = r.get("target") or None
        s = catch.summary(0)
        return {
            "homing": {"state": HOMING.get(r["phase"], "idle") if r["on"] else "idle",
                       "item": (t or {}).get("label") or (cap.last_label if r["phase"] == "settle" else None),
                       "item_id": (t or {}).get("label"), "distance_m": None,
                       "collected": r["collected"], "attempts": r["collected"], "missed": 0},
            "catch": {"bin": s["bin"], "today": s["today"]},
            "link": {"alive": bool(r["on"])},
            "events": [],
        }
    # The Boat tab's switches (Auto scoop, Auto motor, matched only...): the captain follows them.
    ops_settings = {"auto_collect": True, "motor_on_signal": True, "require_match": False,
                    "alert_on_signal": True, "camera_alert": True, "motor_run_s": 10, "alert_duration_s": 8,
                    "scoop_speed_pct": 50}
    ops_settings.update(cfg.get("ops_settings") or {})

    # Auto scoop: the Boat tab camera saw plastic come INTO the scoop. The Pixhawk's
    # scoop.lua lifts it (SCOOP_TRIG + 1), holds it up, then follows the CH5 knob again;
    # moving the knob ends a lift at once (the FS-i6 always wins). No RC override.
    auto_scoop = {"last": 0.0, "trig": None, "lift_set": None, "count": 0, "state": "", "label": ""}

    def fire_auto_scoop(label):
        try:
            if auto_scoop["trig"] is None:
                v = link.get_param("SCOOP_TRIG")
                if v is None:
                    auto_scoop["state"] = "old_script"
                    EVENTS.add("Auto scoop needs the new scoop script on the Pixhawk: plug the Pixhawk into "
                               "the laptop and run SETUP_PIXHAWK.bat once", "warn")
                    return
                auto_scoop["trig"] = v
            lift = float(cfg["scoop_up_us"])
            if auto_scoop["lift_set"] != lift:
                link.set_param("SCOOP_LIFT", lift)
                auto_scoop["lift_set"] = lift
            n = (int(auto_scoop["trig"]) + 1) % 1000
            link.set_param("SCOOP_TRIG", n)
            auto_scoop.update(trig=n, count=auto_scoop["count"] + 1, state="ok", label=label)
            EVENTS.add(f"Auto scoop: {label} in the scoop, lifting it")
        except LinkError as e:
            auto_scoop.update(trig=None, lift_set=None, state="error")
            EVENTS.add(f"Auto scoop failed: {e}", "warn")

    def test_blocked(need_ai=True):
        """Why a Boat tab test can't run now ("" = it can)."""
        who = drive.who()
        if who in ("offline", "radio_lost", "manual"):
            return MODE_HELP[who]
        if need_ai and who == "gps_mission":
            return MODE_HELP[who]
        return ""

    def live_block(r):
        g = gps.summary()
        if r["on"]:
            state = "running"
        elif g["state"] == "running":
            state = "running"
        elif r.get("paused") or g["state"] == "paused":
            state = "paused"
        else:
            state = "off"
        return {"state": state, "gps": g["state"], "message": g["message"],
                "counts": {"collected": r["collected"] + g["counts"]["collected"], "pending": g["counts"]["pending"],
                           "going": g["counts"]["going"], "skipped": g["counts"]["skipped"]},
                "collected": g["collected"] if g["kind"] == "live" else [],
                "targets": g["targets"] if g["kind"] == "live" else []}

    def mission_block():
        g = gps.summary()
        if g["kind"] != "plan":
            return None
        return {"name": g["name"], "state": g["state"], "reached": g["reached"], "count": len(g["targets"]),
                "message": g["message"]}

    def telemetry():
        dr = drive.status()
        s = link.snapshot()
        r, say = cap.get()
        return {
            "success": True,
            "vehicle": "boat",
            "hub": True,
            "lat": s["lat"], "lng": s["lng"], "altitude": 0.0, "relative_alt": s["relative_alt"],
            "speed": round(s["groundspeed"] or 0.0, 2), "groundspeed": round(s["groundspeed"] or 0.0, 2),
            "heading": None if s["heading"] is None else round(s["heading"], 1),
            "flight_mode": s["flight_mode"] if s["fc_connected"] else "OFFLINE",
            "armed": bool(s["armed"]) and bool(s["fc_connected"]),
            "battery_voltage": None if s["battery_voltage"] is None else round(s["battery_voltage"], 2),
            "battery_percent": s["battery_percent"],
            "satellites": s["satellites"], "gps_fix": s["gps_fix"], "throttle": s["throttle"],
            "roll": s["roll"], "pitch": s["pitch"], "yaw": s["yaw"],
            "home": None if s["home_lat"] is None else {"lat": s["home_lat"], "lng": s["home_lng"]},
            "fc_connected": bool(s["fc_connected"]),
            "link_error": s["link_error"],
            "messages": s["messages"],
            "uptime_s": round(time.time() - started),
            "camera": cam.status(),
            "trainer": dr,
            "mission": mission_block(),
            # The captain's own words for the VARUNA Assistant (it says each new line).
            "captain": {"say": say["text"], "level": say["level"]} if say else None,
            "live": live_block(r),
            "vision": vision_block(r),
            "events": EVENTS.list()[-40:],
            "t": round(time.time(), 2),
        }

    def ops_status():
        dr = drive.status()
        s = link.snapshot()
        r, say = cap.get()
        man = drive.manual_state()
        t = r.get("target") or None
        driving = r["on"] and r["phase"] in ("approach", "final")
        banner = None
        if t and r["on"]:
            banner = {"kind": "matched" if t.get("matched") else "moving"}
        elif t:
            banner = {"kind": "idle"}
        cycle = {"state": "to_extreme" if r["phase"] == "final" else "holding" if r["phase"] == "settle" else "idle"}
        cc_state = {"approach": "approach", "final": "collecting", "settle": "cooldown"}.get(r["phase"], "idle")
        thr_now = dr["throttle"] if dr["driving"] else 0.0
        alerts = []
        if r["on"] and dr["mode"] in MODE_HELP:
            alerts.append(MODE_HELP[dr["mode"]])
        g = gps.summary()
        if g["state"] in ("running", "paused") and g["message"]:
            alerts.append(g["message"])
        control = ("full_driving" if driving else "full_waiting") if r["on"] else "watch_only"
        return {
            "success": True,
            "hub": True,
            "live": live_block(r),
            "banner": banner,
            "target": None,
            "auto": {"match_threshold": cfg["vision"].get("match_threshold", 0.55), "settings": dict(ops_settings),
                     "cycle": cycle},
            "captain": {"phone": True, "plastic": 1 if t else 0, "last_sent_s": round(time.time() - cap.at, 1) if cap.at else None,
                        "captain": {"control": control, "ready": r["on"] and r["phase"] not in ("no_link", "no_camera", "starting"),
                                    "throttle": r["thr"], "steer": r["steer"],
                                    "goal": (f"{'matched ' if t and t.get('matched') else ''}{t.get('label', 'plastic')}" if t else r["phase"]),
                                    "why": r["why"], "note": say["text"] if say and r["on"] else ""}},
            "pixhawk": {"connected": dr["connected"], "armed": dr["armed"], "mode": dr["flight_mode"],
                        "speed_mps": round(s["groundspeed"] or 0.0, 2) if s["fc_connected"] else None,
                        "heading_deg": s["heading"] if s["fc_connected"] else None,
                        "messages": s["messages"]},
            "phone": {"brain": "pixhawk", "gps_ok": bool(s["fc_connected"] and (s["gps_fix"] or 0) >= 3)},
            "camera": cam.status(),
            "motor": {"enabled": ops_settings["motor_on_signal"], "on": thr_now > 0, "power_pct": round(thr_now * 100),
                      "ready": dr["connected"], "not_ready": "" if dr["connected"] else "Pixhawk not connected",
                      "left_s": 0},
            "camera_collect": {"enabled": True, "state": cc_state, "collected": r["collected"], "why": r["why"]},
            "alert": alert_block(),
            "scoop": {"pos_us": dr["channels"][4] or (dr["radio"][4] if len(dr["radio"]) > 4 else cfg["scoop_up_us"]),
                      "zero_us": cfg["scoop_up_us"], "extreme_us": cfg["scoop_down_us"], "moving": bool(man and man.get("scoop")),
                      "auto_lifts": auto_scoop["count"], "auto_state": auto_scoop["state"]},
            "manual_servo": {},
            "alerts": alerts,
            "events": EVENTS.list()[-60:],
            "trainer": dr,
            "gps_mission": g,
            "throttle_limit": r["limit"],
        }

    def alert_block():
        # the LED strip + buzzer: the boat ESP32's relay (through the boat phone)
        if esp is None:
            return {"enabled": False, "on": False, "left_s": 0, "ready": False, "not_ready": "no ESP32 link"}
        e = esp.status()
        return {"enabled": True, "on": e["relay"], "left_s": e["alert_left_s"], "ready": e["connected"],
                "not_ready": e["message"]}

    def alert_quietly(why):
        # "the boat camera sees plastic": flash + beep, at most once per alert length
        if esp is None or not ops_settings.get("camera_alert", True):
            return
        secs = float(ops_settings.get("alert_duration_s") or 8)
        now = time.time()
        if now - alert_quietly.last < secs:
            return
        alert_quietly.last = now

        def go():
            ok, msg = esp.alert(secs)
            EVENTS.add(f"{why}: {msg}" if ok else f"{why}, but no alert: {msg}", "info" if ok else "warn")
        threading.Thread(target=go, daemon=True).start()
    alert_quietly.last = 0.0

    def stop_everything(why, rtl=False, paused=False, disarm=False):
        """Stop always works: the captain's override ends, GPS mission -> HOLD (or RTL), relay off."""
        if esp is not None:
            threading.Thread(target=esp.off, daemon=True).start()   # LED + buzzer off, never waited for
        if rl is not None:
            rl.stop(why)
        drive.safe(why)
        msg = gps.stop(why, rtl=rtl, paused=paused)
        if link.fc_connected and not rtl:
            mode = link.mode()
            if mode in GPS_MODES or (mode == "MANUAL" and drive.who() in ("ai", "disarmed")):
                try:
                    msg = link.set_mode("HOLD")
                except LinkError as e:
                    msg = str(e)
            if disarm:
                try:
                    link.brake_disarm()
                    msg = "Disarmed: motors off"
                except LinkError as e:
                    msg = str(e)
        drive.relay_off()
        return msg

    @app.get("/api/ping")
    def ping():
        return {"success": True, "vehicle": "boat", "hub": True, "version": 2, "brain": "pixhawk"}

    @app.get("/api/telemetry")
    def tele():
        return telemetry()

    @app.get("/api/telemetry/history")
    def tele_history(limit: int = 300):
        return link.recent_track(max(1, min(600, int(limit))))

    @app.get("/api/hub/status")
    def hub_status():
        return telemetry()

    @app.websocket("/api/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        try:
            while True:
                await sock.send_text(json.dumps(telemetry()))
                await asyncio.sleep(1.0)
        except Exception:
            pass

    @app.get("/video_feed")
    async def video_feed():
        cam.viewers += 1
        cam.last_viewer_t = time.time()

        async def gen():
            last = 0
            try:
                while True:
                    got = await asyncio.to_thread(cam.wait, last, 2.0)
                    cam.last_viewer_t = time.time()
                    if got is None:
                        continue
                    last, jpg, t = got
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpg)).encode()
                           + b"\r\nX-Frame-Time: " + f"{t:.3f}".encode() + b"\r\nX-Frame-Seq: " + str(last).encode()
                           + b"\r\n\r\n" + jpg + b"\r\n")
            finally:
                cam.viewers -= 1
                cam.last_viewer_t = time.time()

        return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame",
                                 headers={"Cache-Control": "no-store"})

    @app.get("/api/camera/snapshot")
    def snapshot():
        if not cam.frame:
            return Response("no frame yet", status_code=503, media_type="text/plain")
        return Response(cam.frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    # --- the camera AI's settings (kept here so they survive app restarts)
    @app.get("/api/vision/config")
    def vision_config():
        return {"success": True, **cfg["vision"]}

    @app.post("/api/vision/config")
    async def set_vision_config(req: Request):
        patch = await req.json()
        for k, v in (patch or {}).items():
            if k in cfg["vision"]:
                cfg["vision"][k] = v
        save_config(cfg)
        return {"success": True, "config": {"success": True, **cfg["vision"]}}

    @app.post("/api/vision/observe")
    async def observe(req: Request):
        await req.body()
        return {"success": True}     # the captain is in the app

    # --- the Boat tab (/api/ops/*): status, switches, short tests
    @app.get("/api/ops/status")
    def get_ops_status():
        return ops_status()

    @app.post("/api/ops/settings")
    async def set_ops_settings(req: Request):
        patch = await req.json()
        for k, v in (patch or {}).items():
            if k in ops_settings and isinstance(v, (bool, int, float)):
                ops_settings[k] = v
        cfg["ops_settings"] = dict(ops_settings)
        save_config(cfg)
        return {"success": True, "message": "Saved", "settings": dict(ops_settings)}

    @app.post("/api/ops/scoop")
    async def ops_scoop(req: Request):
        a = (await req.json() or {}).get("action")
        if a == "abort":
            drive.safe()
            return {"success": True, "message": "Scoop test stopped (back to the CH5 knob)"}
        why = test_blocked()
        if why:
            return {"success": False, "message": why}
        ok = drive.test(f"scoop {a}", 3.0, scoop="down" if a == "extreme" else "up")
        return {"success": ok, "message": ("Scoop going down for 3 s" if a == "extreme" else "Scoop coming up for 3 s") if ok
                else "The captain is driving: stop it first"}

    @app.get("/api/boat/deck")
    def deck_status():
        return {"success": True, **drive.deck.status()}

    @app.post("/api/boat/deck")
    async def deck_set(req: Request):
        """The drone takes off from / lands on the boat: hold the boat still (while the
        captain drives; Stop still stops everything). {on, secs, why}"""
        body = await req.json() or {}
        on = bool(body.get("on"))
        try:
            secs = float(body.get("secs") or 60)
        except (TypeError, ValueError):
            secs = 60.0
        why = str(body.get("why") or "drone on the deck")[:60]
        drive.deck.set(on, secs, why)
        msg = (f"Deck hold ON for {secs:.0f} s ({why}): scoop up, the boat holds still" if on
               else "Deck hold OFF: the captain carries on")
        EVENTS.add(msg, "info")
        return {"success": True, "message": msg, **drive.deck.status()}

    @app.post("/api/scoop/auto")
    async def scoop_auto(req: Request):
        """The camera: plastic just came into the scoop. Lift it (if Auto scoop is ON)."""
        body = await req.json() or {}
        label = str(body.get("label") or "plastic")[:40]
        if not ops_settings.get("auto_collect", True):
            return {"success": False, "message": "Auto scoop is OFF"}
        if not link.fc_connected:
            return {"success": False, "message": MODE_HELP["offline"]}
        now = time.time()
        if now - auto_scoop["last"] < AUTO_SCOOP_GAP_S:
            return {"success": True, "skipped": True, "message": "Already lifting the scoop"}
        auto_scoop["last"] = now
        drive.scoop_lift_now()                     # CH5 up at once (the AI has the boat), no link round trip
        drive.jobs.put("auto_scoop", lambda: fire_auto_scoop(label))
        return {"success": True, "message": f"Lifting the scoop ({label} in it)"}

    @app.post("/api/ops/motor")
    async def ops_motor(req: Request):
        a = (await req.json() or {}).get("action")
        if a != "test":
            stop_everything("motor stop pressed")
            return {"success": True, "message": "Motor stopped"}
        why = test_blocked(need_ai=False)
        if why and drive.who() != "manual":
            return {"success": False, "message": why}
        pct = max(20, round(drive.start_floor() * 100))   # 20 % doesn't start this motor: its start point
        ok, msg = await asyncio.to_thread(drive.motor_test, pct, 2)
        if ok:
            EVENTS.add(f"Motor test: {pct}% for 2 s (the motor's start point)", "warn")
            threading.Thread(target=drive.check_main3, args=("Motor test", 3.0), daemon=True).start()
        return {"success": ok, "message": msg}

    @app.post("/api/ops/alert")
    async def ops_alert(req: Request):
        # The LED strip + buzzer: the relay on the boat ESP32 (on the boat phone's USB hub).
        a = (await req.json() or {}).get("action")
        if esp is None:
            return {"success": False, "message": "No ESP32 link in this hub"}
        if a != "test":
            ok, msg = await asyncio.to_thread(esp.off)
            return {"success": ok, "message": msg}
        secs = float(ops_settings.get("alert_duration_s") or 8)
        ok, msg = await asyncio.to_thread(esp.alert, secs)
        if ok:
            EVENTS.add(f"Alert: {msg}")
        return {"success": ok, "message": msg}

    @app.get("/api/esp32")
    def esp32_status():
        return {"success": True, **(esp.status() if esp is not None else {"connected": False, "message": "no ESP32 link"})}

    @app.post("/api/ops/captain")
    def ops_captain():
        stop_everything("Stop captain pressed")
        return {"success": True, "message": "Captain stopped, boat in HOLD"}

    # --- stop / hold / home
    @app.post("/api/mavlink/hold")
    @app.post("/api/live/pause")
    async def hub_hold(req: Request):
        await req.body()
        paused = req.url.path.endswith("/pause")
        msg = await asyncio.to_thread(stop_everything, "Pause pressed" if paused else "Stop pressed", False, paused)
        mode = link.mode() if link.fc_connected else "OFFLINE"
        say = "Stopped: boat in HOLD" if mode == "HOLD" else f"Stopped (the boat is in {mode})"
        return {"success": True, "message": say + (f" - {msg}" if msg and mode != "HOLD" else "")}

    @app.post("/api/mavlink/stop")
    @app.post("/api/mavlink/brake")
    async def hub_brake(req: Request):
        await req.body()
        msg = await asyncio.to_thread(stop_everything, "Emergency stop", False, False, True)
        return {"success": True, "message": msg or "Stopped"}

    @app.post("/api/live/stop")
    async def live_stop(req: Request):
        try:
            rtl = bool((await req.json() or {}).get("rtl"))
        except Exception:
            rtl = False
        msg = await asyncio.to_thread(stop_everything, "Stop pressed", rtl)
        return {"success": True, "message": msg or ("Going home (RTL)" if rtl else "Stopped: boat in HOLD")}

    @app.post("/api/mavlink/rtl")
    async def hub_rtl(req: Request):
        await req.body()
        s = link.snapshot()
        if not s["fc_connected"]:
            return {"success": False, "message": MODE_HELP["offline"]}
        if (s["gps_fix"] or 0) < 3 or s["home_lat"] is None:
            await asyncio.to_thread(stop_everything, "Home pressed")
            return {"success": False, "message": "No GPS fix / home yet, so the boat can't drive home by itself: "
                                                 "it is in HOLD, bring it back with the FS-i6"}
        msg = await asyncio.to_thread(stop_everything, "Home pressed", True)
        ok = link.mode() == "RTL"
        return {"success": ok, "message": "Going home (RTL)" if ok else (msg or "RTL refused")}

    @app.post("/api/mavlink/arm")
    async def hub_arm(req: Request):
        b = await req.json() or {}
        if b.get("arm"):
            return {"success": False, "message": "Arm the boat with the FS-i6 (CH6 UP, throttle down, fin stick full "
                                                 "right for 2 s). The app never arms it."}
        try:
            msg = await asyncio.to_thread(link.arm, False)
            return {"success": True, "message": msg}
        except LinkError as e:
            return {"success": False, "message": str(e)}

    @app.post("/api/mavlink/mode")
    async def hub_mode(req: Request):
        mode = str((await req.json() or {}).get("mode") or "").upper().strip()
        if mode not in ("HOLD", "MANUAL", "AUTO", "RTL", "SMART_RTL", "LOITER"):
            return {"success": False, "message": f"Mode {mode or '?'} is not used on this boat"}
        if mode != "AUTO":
            drive.safe(f"mode {mode}")
        try:
            return {"success": True, "message": await asyncio.to_thread(link.set_mode, mode)}
        except LinkError as e:
            return {"success": False, "message": str(e)}

    # --- live collect: the drone's finds (pool -> the app's captain, outdoors -> the Pixhawk)
    @app.post("/api/live/targets")
    async def live_targets(req: Request):
        b = await req.json() or {}
        n = gps.add(b.get("targets") or [], "live")
        return {"success": True, "added": n, "waiting": len(gps.waiting())}

    @app.post("/api/live/start")
    async def live_start(req: Request):
        try:
            b = await req.json() or {}
        except Exception:
            b = {}
        mode = cfg.get("boat_mode", "auto")
        if mode == "pool" or (mode == "auto" and not gps.waiting()):
            # The pool (no GPS points): the app starts its own camera captain.
            who = drive.who()
            if who in ("offline",):
                return {"success": False, "message": MODE_HELP[who]}
            return {"success": True, "use_captain": True, "message": "The AI captain drives (pool)"}
        speed = b.get("speed_mps")
        r = await asyncio.to_thread(gps.start, None, float(speed) if isinstance(speed, (int, float)) and speed > 0 else None)
        if r.get("empty") and mode == "outdoor":
            r["message"] = "No GPS points from the drone yet: fly the drone over the water first"
        return r

    @app.get("/api/live/status")
    def live_status():
        r, _ = cap.get()
        return {"success": True, **live_block(r)}

    @app.post("/api/live/skip")
    async def live_skip(req: Request):
        return {"success": gps.skip((await req.json() or {}).get("id"))}

    @app.post("/api/live/retry")
    async def live_retry(req: Request):
        return {"success": gps.retry((await req.json() or {}).get("id"))}

    @app.post("/api/live/clear")
    async def live_clear(req: Request):
        await req.body()
        if gps.summary()["state"] == "running":
            await asyncio.to_thread(stop_everything, "Points cleared")
        gps.clear()
        return {"success": True, "message": "GPS points cleared"}

    # --- planned GPS missions (a list of points)
    @app.post("/api/mission/upload")
    async def mission_upload(req: Request):
        b = await req.json() or {}
        wps = b.get("waypoints") or []
        if gps.summary()["state"] == "running":
            return {"success": False, "message": "A GPS mission is running: stop it first"}
        gps.clear()
        n = gps.add(wps, "plan")
        gps.name = str(b.get("name") or "Mission")[:60]
        gps.rtl_end = bool(b.get("rtl"))
        gps.hold_s = int(b["hold_s"]) if isinstance(b.get("hold_s"), (int, float)) else None
        gps.speed = float(b["speed_mps"]) if isinstance(b.get("speed_mps"), (int, float)) else None
        if not n:
            return {"success": False, "message": "No valid GPS points in the mission"}
        return {"success": True, "message": f"Mission '{gps.name}' ready: {n} point(s). Press Start.", "count": n}

    @app.post("/api/mission/start")
    async def mission_start(req: Request):
        await req.body()
        return await asyncio.to_thread(gps.start)

    @app.post("/api/mission/pause")
    async def mission_pause(req: Request):
        await req.body()
        await asyncio.to_thread(stop_everything, "Mission paused", False, True)
        return {"success": True, "message": "Mission paused: boat in HOLD"}

    @app.post("/api/mission/clear")
    async def mission_clear(req: Request):
        await req.body()
        if gps.summary()["state"] == "running":
            await asyncio.to_thread(stop_everything, "Mission cleared")
        gps.clear()
        return {"success": True, "message": "Mission cleared"}

    @app.get("/api/mission/status")
    def mission_status():
        return {"success": True, **gps.summary()}

    @app.get("/api/mission/list")
    def mission_list():
        return []

    # --- the Mission tab's boat plan (Mission Planner style): keeps your order and actions
    def no_plan():
        return {"success": False, "message": "Mission planning is not available in this hub"}

    @app.get("/api/plan/status")
    def plan_status():
        if plan is None:
            return no_plan()
        s = link.snapshot()
        return {"success": True, **plan.summary(), "boat": {
            "connected": s["fc_connected"], "lat": s["lat"], "lng": s["lng"], "heading": s.get("heading"),
            "gps_fix": s["gps_fix"], "satellites": s["satellites"], "armed": s["armed"],
            "home": [s["home_lat"], s["home_lng"]] if s.get("home_lat") is not None else None,
            "speed": s.get("groundspeed")}}

    @app.post("/api/plan/upload")
    async def plan_upload(req: Request):
        if plan is None:
            return no_plan()
        b = await req.json() or {}
        return await asyncio.to_thread(plan.upload, b.get("name"), b.get("waypoints") or [], b.get("options") or {})

    @app.post("/api/plan/start")
    async def plan_start(req: Request):
        if plan is None:
            return no_plan()
        try:
            b = await req.json() or {}
        except Exception:
            b = {}
        return await asyncio.to_thread(plan.start, b.get("from_wp"))

    @app.post("/api/plan/pause")
    async def plan_pause(req: Request):
        await req.body()
        msg = await asyncio.to_thread(stop_everything, "Mission paused", False, True)
        return {"success": True, "message": "Paused: the boat holds where it is" + (f" ({msg})" if msg and "HOLD" not in str(msg) else "")}

    @app.post("/api/plan/rtl")
    async def plan_rtl(req: Request):
        await req.body()
        return await hub_rtl(req)

    @app.get("/api/plan/read")
    async def plan_read():
        if plan is None:
            return no_plan()
        try:
            return await asyncio.to_thread(plan.read_back)
        except LinkError as e:
            return {"success": False, "message": str(e)}

    # --- catch counter (Boat Vision tab, the assistant, the report)
    @app.get("/api/catch")
    def catch_summary(limit: int = 40):
        return catch.summary(limit)

    @app.post("/api/catch/item")
    async def catch_item(req: Request):
        b = await req.json() or {}
        catch.add(b.get("label") or "plastic", "ramp camera", b.get("score"))
        return {"success": True}

    @app.post("/api/catch/empty")
    def catch_empty():
        catch.empty_bin()
        EVENTS.add("Bin emptied: bin count reset")
        return {"success": True, "message": "Bin count reset"}

    @app.get("/api/vision/status")
    def vision_status():
        r, _ = cap.get()
        return {"success": True, **vision_block(r), "config": dict(cfg["vision"])}

    @app.get("/api/camera/status")
    def camera_status():
        return {"success": True, **cam.status()}

    # --- water quality: the turbidity probe on the Pixhawk (water_quality.py)
    def water_state():
        if water is None:
            return {"success": True, "connected": False, "ntu": None, "quality": None, "calibrated": False,
                    "error": "No water sensor on the boat", "enabled": False}
        st = water.status()
        st["success"] = True
        st["measuring"] = water.measuring()
        st["days"] = water.days()[:60]
        st["gps_fix"] = (link.snapshot().get("gps_fix") or 0)
        return st

    @app.get("/api/water/status")
    def water_status():
        return water_state()

    @app.get("/api/water/track")
    def water_track(limit: int = 4000, since: float = 0):
        if water is None:
            return []
        return water.track_points(max(1, min(20000, limit)), since or None)

    @app.get("/api/water/readings")
    def water_readings(limit: int = 100):
        if water is None:
            return []
        return list(reversed(water.readings[-max(1, min(500, limit)):]))

    @app.post("/api/water/measure")
    def water_measure():
        if water is None:
            return {"success": False, "message": "No water sensor on the boat"}
        try:
            return {"success": True, "message": water.start_measure("operator"), "status": water_state()}
        except ValueError as e:
            return {"success": False, "message": str(e)}

    @app.post("/api/water/calibrate")
    async def water_calibrate(req: Request):
        if water is None:
            return {"success": False, "message": "No water sensor on the boat"}
        try:
            body = await req.json() or {}
        except Exception:  # noqa: BLE001
            body = {}
        try:
            msg = water.calibrate(str(body.get("action", "")).strip().lower(), body.get("ntu"))
            return {"success": True, "message": msg, "status": water_state()}
        except (ValueError, TypeError) as e:
            return {"success": False, "message": str(e)}

    @app.get("/api/water/csv/{day}")
    def water_csv(day: str):
        text = water.day_csv(day) if water else None
        if text is None:
            return JSONResponse({"success": False, "message": f"No water data for {day}"}, status_code=404)
        return Response(text, media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="varuna-water-{day}.csv"'})

    @app.get("/api/water/readings.csv")
    def water_readings_csv():
        return Response(water.readings_csv() if water else "", media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="varuna-water-readings.csv"'})

    # --- no sensor for this on this boat: an honest empty answer (not an error)
    @app.get("/api/wildlife")
    def wildlife(limit: int = 30):
        return {"success": True, "state": "clear", "pauses_today": 0, "paused_s_today": 0, "sightings": []}

    # --- the relay (brushes): the Pixhawk switches it
    @app.post("/api/collector")
    async def collector(req: Request):
        b = await req.json() or {}
        on = b.get("on")
        on = (not drive.relay) if on is None else bool(on)
        if not link.fc_connected:
            return {"success": False, "message": MODE_HELP["offline"]}
        try:
            await asyncio.to_thread(drive._set_relay, on)
            drive.relay_req = None if on else False
            return {"success": True, "message": f"Relay {'ON' if on else 'OFF'}", "on": on}
        except LinkError as e:
            return {"success": False, "message": str(e)}

    SCOOP_RC = {"success": False, "message": "The scoop follows your FS-i6 CH5 knob (and the AI captain in the pool)."}

    @app.post("/api/servo")
    @app.post("/api/servo/release")
    async def servo(req: Request):
        await req.body()
        return SCOOP_RC

    @app.get("/api/sim/detections")
    def sim_detections(frame_time: float = 0):
        return {"success": True, "detections": []}

    @app.post("/api/sim/duck")
    def sim_duck(ahead_m: float = 9):
        return {"success": False, "message": "Not a simulator"}

    # --- the captain's output
    @app.websocket("/api/trainer/ws")
    async def trainer_ws(sock: WebSocket):
        await sock.accept()
        EVENTS.add("Captain connected")
        try:
            while True:
                msg = json.loads(await sock.receive_text())
                kind = msg.get("type")
                if kind == "report":          # what the captain is doing (for the Boat tab and the assistant)
                    was = cap.r.get("phase")
                    if msg.get("phase") in ("approach", "final") and was not in ("approach", "final"):
                        alert_quietly(f"Boat camera sees {(msg.get('target') or {}).get('label') or 'plastic'}")
                    for _ in range(min(5, cap.update(msg))):
                        catch.add(cap.last_label, "captain")
                    continue
                if kind == "say":             # a line for the VARUNA Assistant to say
                    cap.set_say(msg.get("text", ""), msg.get("level", "info"))
                    continue
                if kind == "event":           # a line for the Boat tab's messages
                    EVENTS.add(str(msg.get("text", ""))[:200], msg.get("level", "info"))
                    continue
                if rl is not None and rl.driving:
                    pass                      # the trained AI captain has the boat (Stop ends it)
                elif msg.get("drive"):
                    drive.command(msg.get("thr", 0), msg.get("steer", 0), msg.get("scoop", "up"),
                                  msg.get("brushes", False), msg.get("lights", False),
                                  pilot=msg.get("pilot", False), aim=msg.get("aim"), hold=msg.get("hold", False))
                else:
                    drive.safe()
                await sock.send_text(json.dumps({**drive.status(), "settings": dict(ops_settings),
                                                 "match_threshold": cfg["vision"].get("match_threshold", 0.55)}))
        except (WebSocketDisconnect, Exception):
            pass
        finally:
            if not (rl is not None and rl.driving):
                drive.safe("the app's captain disconnected")
            cap.gone()

    @app.post("/api/trainer/stop")
    async def trainer_stop(req: Request):
        await req.body()
        await asyncio.to_thread(stop_everything, "STOP pressed")
        return {"success": True, "message": "Stopped: override off, boat in HOLD"}

    @app.get("/api/trainer/status")
    def trainer_status():
        return {"success": True, **drive.status()}

    @app.post("/api/trainer/settings")
    async def trainer_settings(req: Request):
        patch = await req.json() or {}
        if "steer_reverse" in patch:
            cfg["steer_reverse"] = bool(patch["steer_reverse"])
        for k in ("scoop_up_us", "scoop_down_us"):
            if k in patch:
                cfg[k] = max(800, min(2200, int(patch[k])))
        if "hold_s" in patch:
            cfg["hold_s"] = max(0, min(120, int(patch["hold_s"])))
        if "speed_mps" in patch:
            cfg["speed_mps"] = max(0.0, min(5.0, float(patch["speed_mps"])))
        if "max_target_m" in patch:
            cfg["max_target_m"] = max(20, min(5000, int(patch["max_target_m"])))
        if "boat_mode" in patch:
            if patch["boat_mode"] not in ("auto", "pool", "outdoor"):
                return JSONResponse({"success": False, "message": "boat_mode: auto, pool or outdoor"}, status_code=400)
            cfg["boat_mode"] = patch["boat_mode"]
        if "phone_url" in patch:
            u = str(patch["phone_url"]).strip().rstrip("/")
            if not re.match(r"^https?://[\w.\-:\[\]]+$", u):
                return JSONResponse({"success": False, "message": "Enter http://name-or-ip:8080"}, status_code=400)
            cfg["phone_url"] = u
            EVENTS.add(f"Boat phone address set to {u}")
        if "mav" in patch:
            cfg["mav"] = str(patch["mav"] or "").strip()
        save_config(cfg)
        return {"success": True, "message": "Saved", "config": {k: cfg.get(k) for k in SETTINGS_KEYS}}

    @app.get("/api/phone/link")
    def phone_link():
        return {"success": True, **(FINDER.status() if FINDER else {})}

    @app.get("/api/trainer/settings")
    def get_trainer_settings():
        return {"success": True, **{k: cfg.get(k) for k in SETTINGS_KEYS}}

    # --- the pool captain learns this boat (pool_pilot.py): learn while you drive, then train
    def learn_reply(extra=None):
        snap = link.snapshot()
        return {**drive.brain.learn_status(drive.who(snap)), "armed": bool(snap.get("armed")),
                "flight_mode": snap.get("flight_mode") if snap.get("fc_connected") else None, **(extra or {})}

    # --- the trained AI captain (rl_captain.py: captain-rl's merged pool + river captain)
    @app.get("/api/rl/status")
    def rl_status():
        return rl.status() if rl else {"success": False, "message": "No AI captain in this hub"}

    @app.post("/api/rl/start")
    async def rl_start(req: Request):
        body = await req.json() or {}
        want_drive = bool(body.get("drive"))
        if want_drive and not body.get("confirm"):
            return JSONResponse({"success": False, "message": "Driving needs confirm: true"}, status_code=400)
        c = drive.fresh_cmd()
        if want_drive and c and not c.get("rl"):
            return {"success": False, "message": "The app's captain is driving: stop it first"}
        pool = body.get("pool")
        ok, msg = await asyncio.to_thread(rl.start, want_drive, None if pool is None else bool(pool))
        return {"success": ok, "message": msg, **(rl.status() if ok else {})}

    @app.post("/api/rl/stop")
    async def rl_stop(req: Request):
        await req.body()
        rl.stop("Stop pressed")
        return {"success": True, "message": "AI captain stopped"}

    @app.post("/api/rl/start_spot")
    async def rl_start_spot(req: Request):
        await req.body()
        ok, msg = rl.start_spot()
        return {"success": ok, "message": msg}

    @app.post("/api/rl/park")
    async def rl_park(req: Request):
        body = await req.json() or {}
        rl.park(body.get("on", True))
        return {"success": True}

    @app.post("/api/rl/seen")
    async def rl_seen(req: Request):
        body = await req.json() or {}
        return {"success": True, "placed": rl.seen(body.get("items") or [])}

    @app.post("/api/rl/area")
    async def rl_area(req: Request):
        body = await req.json() or {}
        try:
            n = rl.set_area(body.get("shore"), body.get("home"))
        except (TypeError, ValueError, IndexError):
            return JSONResponse({"success": False, "message": "shore: [[lat, lng], ...], home: [lat, lng]"}, status_code=400)
        return {"success": True, "shore_points": n}

    @app.post("/api/rl/reload")
    async def rl_reload(req: Request):
        await req.body()
        if rl.on:
            return {"success": False, "message": "Stop the AI captain first"}
        ok = rl.load()
        return {"success": ok, "message": "Loaded" if ok else rl.load_error, **rl.status()}

    @app.get("/api/captain/learn")
    def captain_learn_status():
        return learn_reply()

    @app.post("/api/captain/learn")
    async def captain_learn(req: Request):
        body = await req.json() or {}
        on = bool(body.get("on"))
        drive.brain.learner.set_on(on)
        msg = ("Captain learning ON: flip CH6 UP, arm, and drive the boat by hand" if on
               else "Captain learning OFF (what it saw is kept)")
        EVENTS.add(msg, "ok")
        return learn_reply({"message": msg})

    @app.post("/api/captain/seen")
    async def captain_seen(req: Request):
        body = await req.json() or {}
        for it in (body.get("items") or [])[:300]:
            try:
                drive.brain.learner.sighting(float(it["ft"]), float(it["off"]), str(it.get("id", "")))
            except (KeyError, TypeError, ValueError):
                pass
        return {"success": True}

    @app.post("/api/captain/train")
    async def captain_train(req: Request):
        await req.body()
        if drive.fresh_cmd():
            return {"success": False, "message": "Stop the captain first, then train"}
        if drive.brain.training:
            return {"success": False, "message": "Already training"}
        drive.brain.learner.set_on(False)
        res = await asyncio.to_thread(drive.brain.train_now)
        EVENTS.add(res["message"], "ok" if res["ok"] else "warn")
        return learn_reply({"success": res["ok"], "message": res["message"]})

    @app.post("/api/captain/forget")
    async def captain_forget(req: Request):
        await req.body()
        if drive.fresh_cmd():
            return {"success": False, "message": "Stop the captain first"}
        where = drive.brain.forget()
        msg = "The captain forgot this boat" + (f" (a copy is kept in {where})" if where else "")
        EVENTS.add(msg, "warn")
        return learn_reply({"message": msg})

    return app


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--phone", default="", help="boat phone base URL, e.g. http://varuna-boat:8080")
    ap.add_argument("--mav", default="", help="the Pixhawk's MAVLink (default tcp:<phone>:5760)")
    a = ap.parse_args()
    cfg = load_config()
    if a.phone:
        CLI_ONLY["phone_url"] = {"file": cfg["phone_url"], "cli": a.phone.rstrip("/")}
        cfg["phone_url"] = a.phone.rstrip("/")
    if a.mav:
        CLI_ONLY["mav"] = {"file": cfg["mav"], "cli": a.mav}
        cfg["mav"] = a.mav
    global FINDER
    holder = {}
    FINDER = PhoneFinder(lambda: cfg["phone_url"], log=EVENTS.add,
                         on_change=lambda old, new, how: holder["link"].reconnect(
                             f"Pixhawk link moving from {old} to {new}") if "link" in holder else None)
    cam = PhoneCam(FINDER.url, lambda: cfg.get("video_mode") or "pull")
    link = PhoneMav(cfg)
    holder["link"] = link
    brain = PoolBrain(link, drive=cfg.get("drive", "twin"))
    link.brain = brain
    link.start()
    jobs = Jobs()
    drive = BoatDrive(cfg, link, jobs, brain)
    catch = CatchLog()
    gps = GpsMissions(cfg, link, drive, lambda label: catch.add(label, "boat (GPS)"))
    plan = PlannedMission(cfg, link, drive, gps)
    esp = PhoneEsp32(FINDER.url)
    water = PixhawkTurbidity(cfg["water"], link, lambda: save_config(cfg), esp=esp)
    water.start()
    rl = RLCaptain(cfg, link, drive, EVENTS)
    EVENTS.add(f"Boat hub on port {a.port}; boat phone {cfg['phone_url']}; Pixhawk via {mav_address(cfg)}")
    uvicorn.run(build_app(cfg, cam, link, drive, gps, catch, plan, water, esp, rl), host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
