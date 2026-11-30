"""The trained AI captain (captain-rl/, the ONE merged pool + river captain) inside the hub.

20 times a second it builds the numbers the captain was trained on (captain-rl/boat_sim.py
obs(), + input 63 = "in a pool") from what the hub knows, runs the network (plain numpy,
from the exported JSON), and - only when driving was asked for - sends the result through
BoatDrive like any other captain command. So everything that guards the boat still holds:

  - the FS-i6 wins (CH6 UP = you drive; the hub only overrides while CH6 is DOWN and armed)
  - the hub never arms; Stop always works (it also stops this captain)
  - the wall guard and the deck hold override it (scoop up + motors off on a wall, hold
    still for the drone), exactly as they do the app's captain

Watch mode (the default) computes and shows what it WOULD do and sends nothing.

Where things come from:
  heading / turn rate   the Pixhawk's gyro (pool_pilot.YawTrack), the compass outdoors
  position / speed      GPS outdoors; indoors (pool) dead reckoning from the motor outputs,
                        reset to the start spot, nudged onto a wall at each bump
  plastic               the app's camera AI: POST /api/rl/seen [{off, bottom, ft, id}]
                        (off -1..1 across the picture, bottom = the box's lower edge 0..1)
  wall / stuck          the hub's wall guard (inputs 5 and 39 in the pool, as in training)

Frame: x = north, y = east (metres); heading from north, clockwise. Body: x forward, y right.
"""
import json
import math
import os
import threading
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATHS = [os.path.join(HERE, "rl", "captain_twin.json"),
               os.path.join(HERE, "..", "captain-rl", "out", "captain_twin.json")]
# the pool has its own captain (2026-12-11): the pool-only one beat the merged one in the pool
# (same test: 66% of bottles binned, 1.6 wall touches a run). Pool mode uses it when it's there;
# without it pool mode falls back to the merged captain above.
POOL_MODEL_PATHS = [os.path.join(HERE, "rl", "captain_pool_twin.json"),
                    os.path.join(HERE, "..", "captain-rl", "out", "captain_pool_twin.json")]

# must match captain-rl/boat_sim.py, pool_sim.py, twin_world.py
DT = 0.05
K_TARGETS, K_WEEDS, RAMP_CAP, BIN_CAP = 4, 2, 6, 30
RAY_MAX = 15.0
RAY_DEG = (0, 30, -30, 65, -65, 110, -110, 180)
THR_CAP = 0.4
POOL_L, POOL_W, START_IN = 3.05, 1.83, 0.55
POOL_WP_R, ANCHOR_MAX = 0.45, 0.6
SEARCH_RADIUS_M = 6.0
M_PER_DEG = 111320.0
RAMP_LOWER, RAMP_HOLD, RAMP_TIP = 0, 1, 2
RAMP_WORDS = ("scoop down", "scoop raised", "scoop tipped up (empty it)")
# the boat (twin_world.TWIN_NOMINAL + the drone on deck): for dead reckoning in the pool
T_MAX, THR_EXP, MASS, XU, XUU, RAMP_XUU = 30.0, 1.8, 3.4, 0.5, 3.2, 2.2
# the camera (until measured): the phone at the bow, looking down a little
CAM_DEFAULT = {"cam_height_m": 0.30, "cam_tilt_deg": 18.0, "cam_vfov_deg": 50.0, "cam_hfov_deg": 65.0,
               "cam_fwd_m": 0.25}
SEEN_FORGET_S = 60.0


class Net:
    """The exported captain (captain-rl/export.py JSON): normalise -> ELU MLP -> 5 outputs."""

    def __init__(self, path):
        doc = json.load(open(path))
        self.path = path
        self.obs_dim = int(doc["obs_dim"])
        self.mean = np.array(doc["obs_mean"], np.float64)
        self.std = np.array(doc["obs_std"], np.float64)
        self.clip = float(doc.get("obs_clip", 8))
        self.layers = [(np.array(l["W"], np.float64), np.array(l["b"], np.float64)) for l in doc["layers"]]
        self.iterations = doc.get("trained_iterations")
        self.steps = doc.get("trained_steps") or 0
        self.name = doc.get("name", "captain")

    def __call__(self, o):
        h = np.clip((np.asarray(o, np.float64) - self.mean) / self.std, -self.clip, self.clip)
        for i, (W, b) in enumerate(self.layers):
            h = W @ h + b
            if i < len(self.layers) - 1:
                h = np.where(h > 0, h, np.expm1(np.minimum(h, 0)))
        return h


def _body(n, e, pos, psi):
    dn, de = n - pos[0], e - pos[1]
    c, s = math.cos(psi), math.sin(psi)
    return dn * c + de * s, -dn * s + de * c


def _ray(shore, pos, a):
    if shore is None:
        return RAY_MAX
    dx, dy = math.cos(a), math.sin(a)
    best = RAY_MAX
    for i in range(len(shore)):
        p0, p1 = shore[i], shore[(i + 1) % len(shore)]
        ex, ey = p1[0] - p0[0], p1[1] - p0[1]
        wx, wy = p0[0] - pos[0], p0[1] - pos[1]
        den = dx * ey - dy * ex
        if abs(den) < 1e-6:
            den = 1e-6
        t = (wx * ey - wy * ex) / den
        sg = (wx * dy - wy * dx) / den
        if t > 0 and 0 <= sg <= 1 and t < best:
            best = t
    return max(0.0, min(RAY_MAX, best))


class RLCaptain:
    def __init__(self, cfg, link, drive, events=None):
        self.cfg, self.link, self.drive = cfg, link, drive
        self.events = events
        self.lock = threading.Lock()
        self.net = None              # the merged pool + river captain (outdoors)
        self.pool_net = None         # the pool's own captain (pool mode)
        self.load_error = ""
        self.load()
        self.on = False              # running (watching or driving)
        self.driving = False         # sending its commands to the boat
        self.pool = False
        self.pool_started = False
        self.why = "off"
        self.ticks = 0
        self.t = 0.0
        self._reset_memory()
        self.out = {"thr": 0.0, "steer": 0.0, "ramp": RAMP_HOLD, "left": 0.0, "right": 0.0}
        self.goal = "-"
        self.last_obs = None
        threading.Thread(target=self._run, daemon=True, name="rl-captain").start()

    # ------------------------------------------------------------------ setup
    def load(self):
        self.load_error = ""
        self.net, err = self._load_first(MODEL_PATHS)
        self.pool_net, pool_err = self._load_first(POOL_MODEL_PATHS)
        if self.net is None and self.pool_net is None:
            self.load_error = err or pool_err or \
                "no trained captain yet (captain-rl: export captain_twin into boat-hub/rl/)"
            return False
        if self.net is None:
            self.load_error = err or "no outdoor captain (boat-hub/rl/captain_twin.json): pool only"
        return True

    @staticmethod
    def _load_first(paths):
        err = ""
        for p in paths:
            if os.path.exists(p):
                try:
                    return Net(p), ""
                except (OSError, ValueError, KeyError) as e:
                    err = f"{os.path.basename(p)}: {e}"
        return None, err

    def _net(self):
        """The captain for where the boat is: the pool's own in pool mode, else the merged one."""
        if self.pool and self.pool_net is not None:
            return self.pool_net
        return self.net if self.net is not None else self.pool_net

    def _reset_memory(self):
        self.ramp = 0.0              # where it believes the scoop is: -1 tipped .. 0 up .. 1 lowered
        self.prev_thr = self.prev_steer = 0.0
        self.prev_ramp = RAMP_HOLD
        self.r_hist = [0.0, 0.0, 0.0]
        self.s_hist = [0.0, 0.0]
        self.bottles = []            # [n, e, seen_t, misses]
        self.shore = None
        self.wps, self.wp_i = [], 0
        self.home = None
        self.origin = None           # (lat0, lng0, cos) outdoors
        self.ramp_load = 0
        self.bin = 0
        self.caught = 0
        self.last_sight = -1e9
        self.px = self.py = self.ppsi = self.pu = 0.0
        self.heading0 = None         # gyro heading (deg, unwrapped) at the start spot
        self.bumps = 0
        self.last_escape = 0.0
        self.go_home = False
        self.nearest = float("nan")
        self.home_flag = False
        self.dist_home = float("nan")

    def say(self, text, level="info"):
        if self.events is not None:
            self.events.add(text, level)

    # ------------------------------------------------------------------ the app's side
    def start(self, drive=False, pool=None):
        if self.net is None and self.pool_net is None and not self.load():
            return False, self.load_error
        want_pool = self._want_pool() if pool is None else bool(pool)
        if not want_pool and self.net is None:
            return False, self.load_error or "no outdoor captain loaded"
        with self.lock:
            self.pool = want_pool
            self._reset_memory()
            self.pool_started = False
            self.on, self.driving = True, bool(drive)
            self.why = "starting"
        if self.pool:
            msg = ("AI captain (pool): put the boat on the start mark, facing down the pool, "
                   "then press Start spot")
        else:
            msg = "AI captain (outdoor): waiting for GPS and the compass"
        self.say(("AI captain DRIVING. " if drive else "AI captain watching (it sends nothing). ") + msg, "ok")
        return True, msg

    def stop(self, why=""):
        with self.lock:
            was = self.on
            self.on = self.driving = False
            self.why = "off"
        if was:
            self.drive.safe(why or "AI captain stopped")
            if why:
                self.say(f"AI captain stopped: {why}")

    def start_spot(self):
        """The boat is on the start mark, facing down the pool: dead reckoning starts here."""
        with self.lock:
            if not (self.on and self.pool):
                return False, "Start the AI captain in pool mode first"
            last = self._yaw()
            if last is None:
                return False, "No gyro from the Pixhawk yet"
            self._reset_memory()
            self.heading0 = last[1]
            self.px, self.py = -POOL_L / 2 + START_IN, 0.0
            self.home = (self.px, self.py)
            hx, hy = POOL_L / 2, POOL_W / 2
            cs = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
            self.shore = [(a[0] + (b[0] - a[0]) * j / 4, a[1] + (b[1] - a[1]) * j / 4)
                          for a, b in zip(cs, cs[1:] + cs[:1]) for j in range(4)]
            self.wps = [((hx - 0.65) * math.cos(2 * math.pi * k / 6 + math.pi),
                         (hy - 0.45) * math.sin(2 * math.pi * k / 6 + math.pi)) for k in range(6)]
            self.pool_started = True
        self.say("AI captain: start spot set - the pool map starts here", "ok")
        return True, "Start spot set"

    def set_area(self, shore=None, home=None):
        """Outdoors: the bank / shore outline [[lat, lng], ...] and home [lat, lng] (from the app's map).
        Without a shore the captain believes it is in open water (the wall guard still catches the bank)."""
        with self.lock:
            self.area = {"shore": [(float(p[0]), float(p[1])) for p in (shore or [])][:400],
                         "home": (float(home[0]), float(home[1])) if home else None}
            self._apply_area()
        return len(self.area["shore"])

    def _apply_area(self):
        a = getattr(self, "area", None)
        if not a or self.pool or self.origin is None:
            return
        self.shore = [self._ne(*p) for p in a["shore"]] if len(a["shore"]) >= 3 else None
        if a["home"]:
            self.home = self._ne(*a["home"])

    def park(self, on=True):
        self.go_home = bool(on)

    def seen(self, items):
        """Plastic the app's camera AI sees: [{off, bottom, ft, id}] (or {fwd, right} in metres)."""
        with self.lock:
            if not self.on:
                return 0
            now = self.t
            k = 0
            for it in items[:40]:
                fr = self._place(it)
                if fr is None:
                    continue
                fwd, right, age = fr
                pos, psi = self._pose()
                if pos is None:
                    continue
                c, s = math.cos(psi), math.sin(psi)
                n, e = pos[0] + fwd * c - right * s, pos[1] + fwd * s + right * c
                best, bd = None, 0.35
                for b in self.bottles:
                    d = math.hypot(b[0] - n, b[1] - e)
                    if d < bd:
                        best, bd = b, d
                if best is not None:
                    best[0], best[1], best[2], best[3] = 0.5 * (best[0] + n), 0.5 * (best[1] + e), now - age, 0
                else:
                    self.bottles.append([n, e, now - age, 0])
                self.last_sight = now
                k += 1
            return k

    def _cam(self, key):
        try:
            return float(self.cfg.get(key, CAM_DEFAULT[key]))
        except (TypeError, ValueError):
            return CAM_DEFAULT[key]

    def _place(self, it):
        """(forward m, right m, age s) of one sighting, from the boat's centre."""
        try:
            if "fwd" in it and "right" in it:
                return float(it["fwd"]), float(it["right"]), float(it.get("age", 0))
            off, bottom = float(it["off"]), float(it["bottom"])
        except (KeyError, TypeError, ValueError):
            return None
        age = max(0.0, time.time() - float(it["ft"])) if it.get("ft") else 0.0
        below = math.radians(self._cam("cam_tilt_deg") + (bottom - 0.5) * self._cam("cam_vfov_deg"))
        if below < math.radians(2):
            return None                                   # at or above the horizon: no range
        rng = self._cam("cam_height_m") / math.tan(below)
        if rng > 25:
            return None
        bearing = math.atan(max(-1.0, min(1.0, off)) * math.tan(math.radians(self._cam("cam_hfov_deg") / 2)))
        fwd = self._cam("cam_fwd_m") + rng * math.cos(bearing)
        return fwd, rng * math.sin(bearing), age

    # ------------------------------------------------------------------ sensors
    def _want_pool(self):
        mode = self.cfg.get("boat_mode", "auto")
        if mode in ("pool", "outdoor"):
            return mode == "pool"
        s = self.link.snapshot()
        return not (s.get("gps_fix") or 0) >= 3

    def _yaw(self):
        b = getattr(self.drive, "brain", None)
        return b.yaw.latest() if b is not None else None

    def _pose(self):
        """((north, east), heading rad) in the captain's frame, or (None, None)."""
        if self.pool:
            if not self.pool_started:
                return None, None
            return (self.px, self.py), self.ppsi
        s = self.link.snapshot()
        if s.get("lat") is None or s.get("heading") is None or self.origin is None:
            return None, None
        return self._ne(s["lat"], s["lng"]), math.radians(s["heading"])

    def _ne(self, lat, lng):
        lat0, lng0, c = self.origin
        return (lat - lat0) * M_PER_DEG, (lng - lng0) * M_PER_DEG * c

    # ------------------------------------------------------------------ 20 Hz
    def _run(self):
        nxt = time.time()
        while True:
            nxt += DT
            try:
                if self.on:
                    self._tick()
            except Exception as e:                       # never let the loop die
                self.why = f"error: {e}"
                self.say(f"AI captain: {e}", "warn")
                time.sleep(1)
            time.sleep(max(0.0, nxt - time.time()))
            if time.time() - nxt > 1.0:
                nxt = time.time()

    def _tick(self):
        with self.lock:
            self.t += DT
            self.ticks += 1
            o = self._obs_pool() if self.pool else self._obs_outdoor()
            if o is None:
                send = None
            else:
                self.last_obs = o
                send = self._decide(o)
        if self.driving:
            if send is None:
                self.drive.safe()                          # not ready: nothing to send (the hub stops)
            else:
                self.drive.command(send["thr"], send["steer"], send["scoop"], rl=True, steer_raw=self.out["steer"])

    def _guard_inputs(self):
        """(stuck / the guard has the boat, touched a wall in the last second) from the hub's guard."""
        g = self.drive.guard
        now = time.time()
        if g.escapes and g.escapes[-1] > self.last_escape:
            self.last_escape = g.escapes[-1]
            self.bumps += 1
            if self.pool:
                self._anchor()
        active = g.tripped or g.state != "idle"
        return float(active), float(now - self.last_escape < 1.0)

    def _obs_pool(self):
        if not self.pool_started:
            self.why = "pool: put the boat on the start mark, facing down the pool, and press Start spot"
            return None
        last = self._yaw()
        if last is None or last[3] > 1.0:
            self.why = "pool: waiting for the Pixhawk's gyro"
            return None
        s = self.link.snapshot()
        soc = self._soc(s)
        r = math.radians(last[2])
        self.ppsi = math.radians(last[1] - self.heading0) % (2 * math.pi)
        # speed from the motors (the sim's numbers): thrust - water drag (- the lowered scoop's)
        batt = 0.82 + 0.18 * soc
        thrust = T_MAX * batt * (self.out["left"] ** THR_EXP + self.out["right"] ** THR_EXP)
        low = max(0.0, min(1.0, self.ramp))
        drag = XU * self.pu + (XUU + low * RAMP_XUU) * self.pu * abs(self.pu)
        self.pu += (thrust - drag) / (MASS * 1.05) * DT
        self.px += self.pu * math.cos(self.ppsi) * DT
        self.py += self.pu * math.sin(self.ppsi) * DT
        stuck, touched = self._guard_inputs()
        if stuck:
            self.pu = 0.0
        pos = (self.px, self.py)
        self._catching(pos, self.ppsi)
        self.bottles = [b for b in self.bottles if self.t - b[2] <= SEEN_FORGET_S]
        clean = self.caught > 0 and not self.bottles and self.ramp_load == 0 and self.t - self.last_sight > 8
        home_flag = self.go_home or clean or self.bin >= 0.8 * BIN_CAP or soc < 0.2
        wp = self.wps[self.wp_i % len(self.wps)]
        if math.hypot(self.px - wp[0], self.py - wp[1]) < POOL_WP_R:
            self.wp_i += 1
            wp = self.wps[self.wp_i % len(self.wps)]
        self.r_hist = [r] + self.r_hist[:2]
        o = self._base(self.pu, 0.0, r, soc, home_flag)
        self._world(o, pos, self.ppsi, wp)
        o[5] = stuck                                     # pool: "stuck / the guard has it" (twin_world.TwinPool.obs)
        o[39] = touched                                  # pool: "touched a wall in the last second"
        if len(o) > 63:
            o[63] = 1.0                                  # merged captain: in a pool
        self.goal = ("parking on the start spot" if home_flag else
                     f"plastic {self.nearest:.1f} m away" if self.bottles else "searching the pool")
        self.why = "pool"
        return np.clip(o, -5, 5)

    def _obs_outdoor(self):
        s = self.link.snapshot()
        if s.get("heading") is None:
            self.why = "waiting for the compass"
            return None
        if (s.get("gps_fix") or 0) < 3 or s.get("lat") is None:
            self.why = "waiting for GPS"
            return None
        if self.origin is None:
            self.origin = (s["lat"], s["lng"], math.cos(math.radians(s["lat"])))
            self.home = (0.0, 0.0)
            self.wps = [(SEARCH_RADIUS_M * math.cos(math.radians(60 * k)),
                         SEARCH_RADIUS_M * math.sin(math.radians(60 * k))) for k in range(6)]
            self._apply_area()
        pos = self._ne(s["lat"], s["lng"])
        psi = math.radians(s["heading"])
        g = self.link.gpsv
        vn, ve = (g[0], g[1]) if g is not None and time.time() - g[2] < 2 else (0.0, 0.0)
        u = vn * math.cos(psi) + ve * math.sin(psi)
        v = -vn * math.sin(psi) + ve * math.cos(psi)
        last = self._yaw()
        r = math.radians(last[2]) if last is not None and last[3] < 1.0 else 0.0
        soc = self._soc(s)
        self._guard_inputs()
        self._catching(pos, psi)
        self.bottles = [b for b in self.bottles if self.t - b[2] <= SEEN_FORGET_S]
        wp = self.wps[self.wp_i % len(self.wps)]
        if math.hypot(pos[0] - wp[0], pos[1] - wp[1]) < 3.0:
            self.wp_i += 1
            wp = self.wps[self.wp_i % len(self.wps)]
        home_flag = self.go_home or self.bin >= 0.8 * BIN_CAP or soc < 0.2
        self.r_hist = [r] + self.r_hist[:2]
        o = self._base(u, v, r, soc, home_flag)
        self._world(o, pos, psi, wp)
        self.goal = ("going home" if home_flag else
                     f"plastic {self.nearest:.1f} m away" if self.bottles else "searching")
        self.why = "outdoor"
        return np.clip(o, -5, 5)

    def _soc(self, s):
        p = s.get("battery_percent")
        return max(0.0, min(1.0, p / 100.0)) if p is not None else 1.0

    def _catching(self, pos, psi):
        """What went into the lowered scoop counts as caught; lifting / tipping empties it into the bin."""
        if self.ramp > 0.85:
            keep = []
            for b in self.bottles:
                bx, by = _body(b[0], b[1], pos, psi)
                if 0.32 < bx < 1.02 and abs(by) < 0.34 and self.ramp_load < RAMP_CAP:
                    self.ramp_load += 1
                    self.caught += 1
                else:
                    keep.append(b)
            self.bottles = keep
        if self.ramp <= -0.95 and self.ramp_load > 0:
            self.bin = min(BIN_CAP, self.bin + self.ramp_load)
            self.ramp_load = 0

    def _anchor(self):
        """A wall: move the position guess so the boat's outline just touches the nearest wall."""
        low = max(0.0, min(1.0, self.ramp))
        bx = (0.30, 0.30, -0.30, -0.30, 0.30 + 0.52 * low, 0.30 + 0.52 * low)
        by = (0.20, -0.20, 0.20, -0.20, 0.21 + 0.16 * low, -(0.21 + 0.16 * low))
        c, s = math.cos(self.ppsi), math.sin(self.ppsi)
        wx = [self.px + x * c - y * s for x, y in zip(bx, by)]
        wy = [self.py + x * s + y * c for x, y in zip(bx, by)]
        hx, hy = POOL_L / 2, POOL_W / 2
        cl = [hx - max(wx), min(wx) + hx, hy - max(wy), min(wy) + hy]
        k = min(range(4), key=lambda i: cl[i])
        d = cl[k]
        if abs(d) >= ANCHOR_MAX:
            return
        if k == 0:
            self.px += d
        elif k == 1:
            self.px -= d
        elif k == 2:
            self.py += d
        else:
            self.py -= d

    def _base(self, u, v, r, soc, home_flag):
        o = np.zeros(self._net().obs_dim)
        o[0], o[1], o[2] = u, v, r
        o[3] = self.ramp
        o[4] = self.ramp_load / RAMP_CAP
        o[5] = 0.0                                       # weed load (no weed sensor)
        o[6] = self.bin / BIN_CAP
        o[7] = soc
        o[8] = 1.0 if home_flag else 0.0
        o[9], o[10] = self.prev_thr, self.prev_steer
        o[11 + self.prev_ramp] = 1.0
        o[14:17] = self.r_hist
        o[17:19] = self.s_hist
        self.home_flag = home_flag
        return o

    def _world(self, o, pos, psi, wp):
        bb = sorted(((*_body(b[0], b[1], pos, psi), self.t - b[2]) for b in self.bottles),
                    key=lambda q: math.hypot(q[0], q[1]))
        for k, (x, y, age) in enumerate(bb[:K_TARGETS]):
            j = 19 + 5 * k
            o[j], o[j + 1], o[j + 2] = x / 10, y / 10, min(math.hypot(x, y), 30) / 10
            o[j + 3], o[j + 4] = min(max(age, 0), 60) / 30, 1.0
        self.nearest = math.hypot(bb[0][0], bb[0][1]) if bb else float("nan")
        # weeds 39..48: none known (the pool uses 39 for "touched a wall", set by the caller)
        for k, deg in enumerate(RAY_DEG):
            o[49 + k] = _ray(self.shore, pos, psi + math.radians(deg)) / RAY_MAX
        hx, hy = _body(self.home[0], self.home[1], pos, psi)
        o[57], o[58], o[59] = hx / 20, hy / 20, math.hypot(hx, hy) / 20
        self.dist_home = math.hypot(hx, hy)
        px, py = _body(wp[0], wp[1], pos, psi)
        o[60], o[61], o[62] = px / 20, py / 20, math.hypot(px, py) / 20

    def _decide(self, o):
        out = self._net()(o)
        thr = max(0.0, min(1.0, (out[0] + 1) / 2))
        steer = max(-1.0, min(1.0, out[1]))
        ra = int(np.argmax(out[2:5]))
        # its memory = what the boat really did: while the wall guard / deck hold has the boat,
        # motors off (or one motor turning it) and the scoop up - as twin_world.TwinPool.step records it
        m_thr, m_steer, m_ra = thr, steer, ra
        ov = self.drive.override if self.driving else None
        if ov:
            m_thr, m_ra = 0.0, RAMP_HOLD
            m_steer = (1.0 if self.drive.last_fin > 0 else -1.0) if ov.get("mode") == "turn" else 0.0
        # the scoop: LOWER = down (1), HOLD = raised (0), TIP = tipped into the bin (-1)
        target = 1.0 if m_ra == RAMP_LOWER else -1.0 if m_ra == RAMP_TIP else 0.0
        self.ramp += max(-1.1 * DT, min(1.1 * DT, target - self.ramp))
        self.s_hist = [self.prev_steer, self.s_hist[0]]
        self.prev_thr, self.prev_steer, self.prev_ramp = m_thr, m_steer, m_ra
        # the twin mix, exactly as trained (twin_world._physics): each ESC 0..THR_CAP
        left = max(0.0, min(1.0, thr + steer)) * THR_CAP
        right = max(0.0, min(1.0, thr - steer)) * THR_CAP
        self.out = {"thr": thr, "steer": steer, "ramp": ra, "left": left, "right": right}
        # what the Pixhawk's skid steering turns back into the same two outputs
        scoop = "down" if ra == RAMP_LOWER else "up"       # the real scoop: down, or up (raised = tipping)
        return {"thr": (left + right) / 2, "steer": (left - right) / 2, "scoop": scoop}

    # ------------------------------------------------------------------ status
    @staticmethod
    def _model_info(net):
        if net is None:
            return None
        return {"file": os.path.relpath(net.path, HERE), "iterations": net.iterations,
                "steps_m": round(net.steps / 1e6, 1), "inputs": net.obs_dim}

    def status(self):
        with self.lock:
            o = self.out
            nearest = self.nearest
            return {
                "success": True, "on": self.on, "driving": self.driving, "pool": self.pool,
                "pool_started": self.pool_started, "why": self.why, "goal": self.goal if self.on else "-",
                "model": self._model_info(self._net()),
                "outdoor_model": self._model_info(self.net),
                "pool_model": self._model_info(self.pool_net),
                "error": self.load_error,
                # the captain parks an empty scoop in "tip"; the real scoop just sits up, so say so
                "would": {"throttle": round(o["thr"], 3), "steer": round(o["steer"], 3),
                          "scoop": RAMP_WORDS[RAMP_HOLD if o["ramp"] == RAMP_TIP and self.ramp_load == 0 else o["ramp"]],
                          "left_pct": round(o["left"] * 100), "right_pct": round(o["right"] * 100)},
                "plastic_known": len(self.bottles), "shore_known": self.shore is not None,
                "nearest_plastic_m": None if math.isnan(nearest) else round(nearest, 2),
                "scoop_holds": self.ramp_load, "bin": self.bin, "wall_bumps": self.bumps,
                "pool_pos": ({"down_m": round(self.px + POOL_L / 2, 2), "across_m": round(self.py, 2),
                              "heading_deg": round(math.degrees(self.ppsi)), "speed": round(self.pu, 2)}
                             if self.pool and self.pool_started else None),
                "ticks": self.ticks,
            }
