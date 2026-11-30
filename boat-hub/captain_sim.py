"""Training + test ground for the twin-thruster captain (2026-12-10).

A 2D physics simulator of the real boat, driving the REAL hub code:
  pool_pilot.HeadingPilot (heading hold, twin model), captain_guard.WallGuard / DeckHold,
  plus faithful ports of the hub's drive tick (scoop, motor start / kick / cap) and of the
  app's captain (src/lib/laptopCaptain.js: search / approach / final / settle, scoop timing).

The boat: 600 x 400 mm foam tub, 1.4-1.8 kg, two 2212 thrusters at the stern 2 x ~100 mm off
the centre line, forward-only ESCs (a motor can only push forward; it stalls at low output
and needs a kick to start), skid-mixed by the Pixhawk (left = thr + steer, right = thr - steer).
Usually the drone (1.6-2.1 kg) sits on the electronics cover: heavier, slower to turn, and its
props / arms catch the wind (gusty yaw push).
Water: the 3.05 x 1.83 m pool (walls; a lowered scoop that reaches a wall JAMS on it until it
is lifted with the motors eased off), or a river (0 - 1 m/s current, eddies that also turn the
boat, chop that shakes the accelerometer, GPS velocity for the deck hold).
Sensors: the Pixhawk gyro (late), the accelerometer (RAW_IMU 40 Hz, filtered), the camera AI
(4-6 pictures/s, 0.15-0.35 s late, misses some), GPS velocity + compass (river).

    py captain_sim.py --train          # everything below, writes sim_results/
    py captain_sim.py --eval  N        # old vs new captain, N episodes per scenario
    py captain_sim.py --sysid          # can TRAIN (learn from your driving) fit a twin boat?
"""
import argparse
import json
import math
import os
import sys
import time
from collections import deque
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pool_pilot as PP  # noqa: E402
import captain_guard as CG  # noqa: E402

OUT = os.path.join(HERE, "sim_results")
DT = 0.02                    # physics
CTRL = 0.05                  # hub + captain tick (20 Hz)
G = 9.81
POOL_W, POOL_H = 3.05, 1.83
HULL_L, HULL_W = 0.60, 0.40
SCOOP_LEN = 0.14             # a lowered scoop reaches this far ahead of the bow
MOUTH_HALF = 0.16            # half width of the scoop mouth


def wrap180(d):
    return (d + 180.0) % 360.0 - 180.0


# ----------------------------------------------------------------------------- the boat
def random_boat(rng, drone=None, river=False):
    drone = rng.random() < 0.8 if drone is None else drone
    m_boat = rng.uniform(1.4, 1.8)
    m_drone = rng.uniform(1.6, 2.1) if drone else 0.0
    t40 = rng.uniform(3.0, 10.0)                     # thrust of one motor at 40 % (N)
    pq = rng.uniform(1.6, 2.2)                       # thrust ~ output^pq
    v_top = rng.uniform(0.8, 1.6) * (1.0 if not drone else rng.uniform(0.85, 1.0))
    xuu = 2 * t40 / v_top ** 2
    b = {
        "drone": bool(drone), "m": m_boat + m_drone,
        "Iz": m_boat * (HULL_L ** 2 + HULL_W ** 2) / 12 * 1.3 + m_drone * 0.25 ** 2 * 0.8,
        "tfull": [t40 / 0.4 ** pq * rng.uniform(0.88, 1.12) for _ in range(2)],   # motor mismatch
        "pq": pq, "d": rng.uniform(0.08, 0.13),
        "xu": rng.uniform(0.5, 2.0), "xuu": xuu, "yv": 10 * rng.uniform(0.6, 1.6), "yvv": 40 * rng.uniform(0.6, 1.6),
        "nr": rng.uniform(0.15, 0.5) * (1.4 if drone else 1.0), "nrr": rng.uniform(0.05, 0.25),
        "esc_tau": rng.uniform(0.05, 0.12), "stall": rng.uniform(0.07, 0.14),
        "wind_sd": (0.10 if drone else 0.035) * (1.5 if river else 0.4), "wind_bias": rng.normal(0, 0.02),
        "scoop_travel": rng.uniform(0.6, 1.1),       # real servo, end to end (s)
        # delays
        "gyro_lag": rng.uniform(0.04, 0.2), "act_lag": rng.uniform(0.08, 0.3), "cmd_lag": rng.uniform(0.03, 0.12),
        "cam_lag": rng.uniform(0.15, 0.35), "ai_hz": rng.uniform(4.0, 6.0), "miss": rng.uniform(0.03, 0.15),
        "cam_h": 0.25, "pitch": math.radians(rng.uniform(20, 30)), "hfov": math.radians(65.0),
        "range": rng.uniform(3.0, 5.0),
        "imu_sd": 30.0 if not river else 55.0, "chop": 0.0 if not river else rng.uniform(0.2, 1.0),
    }
    b["vfov"] = 2 * math.atan(math.tan(b["hfov"] / 2) * 0.75)
    return b


class World:
    def __init__(self, rng, kind, boat, current=0.0):
        self.rng, self.kind, self.B = rng, kind, boat
        self.t = 0.0
        # state: position (east, north), heading psi (rad, clockwise from north), body u, v, r
        self.p = np.zeros(2)
        self.psi = 0.0
        self.u = self.v = self.r = 0.0
        self.out = [0.0, 0.0]          # ESC outputs (lagged)
        self.spin = [False, False]
        self.scoop = 0.0               # 0 up .. 1 down (servo position)
        self.scoop_cmd = 0.0
        self.jam = False
        self.wind = 0.0
        self.ax_f = self.ay_f = 0.0    # the accelerometer's own filter
        self.bottles = []              # [{"p": array, "got": bool, "id": int}]
        self.contact_s = 0.0
        self.jam_s = 0.0
        self.push_jam_s = 0.0
        self.push_jam_run = 0.0
        self.push_jam_max = 0.0
        self.jams = 0
        self.hits = 0
        self._was_contact = False
        self.cur_dir = rng.uniform(0, 2 * math.pi)
        self.cur = current
        self.eddies = []
        if kind == "river":
            for _ in range(4):
                self.eddies.append({"c": rng.uniform(-15, 15, 2), "g": rng.normal(0, 0.25) * min(1.0, current + 0.2),
                                    "rad": rng.uniform(1.5, 4.0)})

    # --- water
    def current_at(self, q):
        if self.kind != "river":
            return np.zeros(2), 0.0
        base = self.cur * np.array([math.sin(self.cur_dir), math.cos(self.cur_dir)])
        v = base.copy()
        vort = 0.0
        for e in self.eddies:
            d = q - e["c"]
            rr = float(np.hypot(*d)) + 1e-6
            s = e["g"] * (rr / e["rad"]) * math.exp(0.5 * (1 - (rr / e["rad"]) ** 2))   # Lamb-like vortex
            v += s * np.array([-d[1], d[0]]) / rr
            vort += 2 * e["g"] / e["rad"] * math.exp(0.5 * (1 - (rr / e["rad"]) ** 2)) * (1 - 0.5 * (rr / e["rad"]) ** 2)
        return v, vort

    def axes(self):
        f = np.array([math.sin(self.psi), math.cos(self.psi)])
        rt = np.array([math.cos(self.psi), -math.sin(self.psi)])
        return f, rt

    # --- one physics step
    def step(self, thr_l_cmd, thr_r_cmd):
        B, dt = self.B, DT
        T = []
        for i, cmd in enumerate((thr_l_cmd, thr_r_cmd)):
            self.out[i] += (cmd - self.out[i]) * (1 - math.exp(-dt / B["esc_tau"]))
            o = self.out[i]
            if not self.spin[i] and o >= B["stall"]:
                self.spin[i] = True
            elif self.spin[i] and o < 0.5 * B["stall"]:
                self.spin[i] = False
            T.append(B["tfull"][i] * max(0.0, o) ** B["pq"] if self.spin[i] else 0.0)
        # the scoop servo (a jammed scoop can't lift while the boat still pushes it into the wall)
        rate = dt / B["scoop_travel"]
        if self.scoop_cmd > self.scoop:
            self.scoop = min(self.scoop_cmd, self.scoop + rate)
        elif self.scoop_cmd < self.scoop and not (self.jam and T[0] + T[1] > 1.0):
            self.scoop = max(self.scoop_cmd, self.scoop - rate)
        if self.jam and self.scoop < 0.4:
            self.jam = False
        f, rt = self.axes()
        cur, vort = self.current_at(self.p)
        ur = self.u - cur @ f
        vr = self.v - cur @ rt
        s = self.scoop
        X = T[0] + T[1] - (B["xu"] + 2 * s) * ur - B["xuu"] * (1 + 2.5 * s) * ur * abs(ur)
        Y = -B["yv"] * vr - B["yvv"] * vr * abs(vr)
        self.wind += -self.wind * dt / 2.0 + B["wind_sd"] * math.sqrt(2 * dt / 2.0) * self.rng.normal()
        rr = self.r + vort / 2.0                         # the water's own spin turns the boat too
        N = (T[0] - T[1]) * B["d"] - B["nr"] * rr - B["nrr"] * rr * abs(rr) + self.wind + B["wind_bias"]
        m = B["m"]
        mx, my = 1.1 * m, 1.6 * m
        u0, v0 = self.u, self.v
        self.u += dt * (X + my * self.v * self.r) / mx
        self.v += dt * (Y - mx * self.u * self.r) / my
        self.r += dt * N / B["Iz"]
        V = self.u * f + self.v * rt
        self.p = self.p + V * dt
        self.psi += self.r * dt
        if self.kind == "pool":
            self._walls()
        # the accelerometer (body x forward, y right), filtered like the Pixhawk's, in milli-g
        ax = (self.u - u0) / dt - v0 * self.r
        ay = (self.v - v0) / dt + u0 * self.r
        k = 1 - math.exp(-dt / 0.03)
        self.ax_f += (ax - self.ax_f) * k
        self.ay_f += (ay - self.ay_f) * k
        pushing = T[0] + T[1] > 1.0
        if self.jam:
            self.jam_s += dt
            if pushing:
                self.push_jam_s += dt
                self.push_jam_run += dt
                self.push_jam_max = max(self.push_jam_max, self.push_jam_run)
            else:
                self.push_jam_run = 0.0
        else:
            self.push_jam_run = 0.0
        self._bottles()
        self.t += dt
        return T

    def _walls(self):
        f, rt = self.axes()
        pts = [(x, y, False) for x in (HULL_L / 2, -HULL_L / 2) for y in (HULL_W / 2, -HULL_W / 2)]
        if self.scoop > 0.3:
            for y in (MOUTH_HALF, -MOUTH_HALF):
                pts.append((HULL_L / 2 + SCOOP_LEN * self.scoop, y, True))
        m, I = self.B["m"], self.B["Iz"]
        contact = False
        for xb, yb, is_scoop in pts:
            rp = xb * f + yb * rt
            q = self.p + rp
            for axis, lo, hi in ((0, 0.0, POOL_W), (1, 0.0, POOL_H)):
                n = None
                if q[axis] < lo:
                    pen, n = lo - q[axis], np.eye(2)[axis]
                elif q[axis] > hi:
                    pen, n = q[axis] - hi, -np.eye(2)[axis]
                if n is None:
                    continue
                contact = True
                self.p = self.p + pen * n
                V = self.u * f + self.v * rt
                vp = V + self.r * np.array([rp[1], -rp[0]])
                vn = vp @ n
                jam_here = is_scoop and self.scoop > 0.5
                if jam_here and not self.jam:
                    self.jam = True
                    self.jams += 1
                if vn < 0:
                    e = 0.0 if jam_here else 0.25
                    rxn = rp[0] * n[1] - rp[1] * n[0]
                    j = -(1 + e) * vn / (1 / m + rxn ** 2 / I)
                    V = V + j * n / m
                    self.r -= rxn * j / I
                    tng = np.array([-n[1], n[0]])
                    vt = (V + self.r * np.array([rp[1], -rp[0]])) @ tng
                    rxt = rp[0] * tng[1] - rp[1] * tng[0]
                    mu = 2.0 if (jam_here or self.jam) else 0.3
                    jt = max(-mu * j, min(mu * j, -vt / (1 / m + rxt ** 2 / I)))
                    V = V + jt * tng / m
                    self.r -= rxt * jt / I
                    self.u, self.v = V @ f, V @ rt
                    if -vn > 0.05 and not self._was_contact:
                        self.hits += 1
        if self.jam:                                   # pinned at the scoop tip: no sliding along the wall
            self.v *= 0.5
            self.r *= 0.5
            self.u = min(self.u, 0.0)
        self.contact_s += DT if contact else 0.0
        self._was_contact = contact

    def _bottles(self):
        f, rt = self.axes()
        bow = HULL_L / 2
        for b in self.bottles:
            if b["got"]:
                continue
            cur, _ = self.current_at(b["p"])
            b["p"] = b["p"] + (cur + b["drift"]) * DT
            if self.kind == "pool":
                b["p"] = np.clip(b["p"], 0.04, [POOL_W - 0.04, POOL_H - 0.04])
            d = b["p"] - self.p
            x, y = d @ f, d @ rt
            if self.scoop > 0.8 and bow - 0.02 < x < bow + SCOOP_LEN * self.scoop and abs(y) < MOUTH_HALF:
                b["got"] = True
                b["t"] = self.t
            elif abs(x) < bow + 0.06 and abs(y) < HULL_W / 2 + 0.04:
                # the hull pushes it away (bow wave / contact)
                push = (np.sign(y) if abs(y) > 0.02 else 1.0) * rt * 0.03 + (f * 0.04 if x > 0 else -f * 0.02)
                b["p"] = b["p"] + push


# ----------------------------------------------------------------------------- sensors seen by the hub
class SimYaw:
    """pool_pilot's YawTrack API, on simulation time."""

    def __init__(self):
        self.hist = deque(maxlen=400)
        self.now = 0.0

    def push(self, t, h, r):
        self.hist.append((t, h, r))

    def latest(self):
        if not self.hist:
            return None
        t, h, r = self.hist[-1]
        return t, h, r, self.now - t

    def heading_at(self, t):
        if not self.hist:
            return None
        if t >= self.hist[-1][0]:
            return self.hist[-1][1] + self.hist[-1][2] * min(0.5, t - self.hist[-1][0])
        if t <= self.hist[0][0]:
            return None
        for i in range(len(self.hist) - 1, 0, -1):
            ta, ha, _ = self.hist[i - 1]
            tb, hb, _ = self.hist[i]
            if ta <= t <= tb:
                return ha + (hb - ha) * (t - ta) / max(1e-6, tb - ta)
        return None


# ----------------------------------------------------------------------------- the hub's drive tick (port)
class SimHub:
    """boat_hub.BoatDrive's pilot path: command() + _tick() (guard / deck, scoop, motor)."""

    def __init__(self, model, new=True, guard_over=None, start=0.15, kick=(0.30, 0.3), cap=0.40,
                 scoop_travel_s=1.33):
        self.new = new
        self.model = dict(model)
        self.yaw = SimYaw()
        self.pilot = PP.HeadingPilot(self.yaw)
        self.guard = CG.WallGuard(**(guard_over or {}))
        self.deck = CG.DeckHold()
        self.start, self.kick, self.cap = start, kick, cap
        self.travel = scoop_travel_s
        self.cmd = None
        self.spin_since = None
        self.scoop_pos, self.scoop_at, self.scoop_up_until = "up", -9.0, -9.0
        self.override = None
        self.gps = None
        self.compass = None
        self.last_fin = 0.0

    def command(self, now, c):
        thr = max(0.0, min(self.cap, c["thr"]))
        avoid = False
        aim = c.get("aim")
        if aim is not None:
            bearing = self.pilot.bearing(self.model, aim["off"], aim["ft"])
            if self.new:
                self.guard.note_aim(now, aim.get("bottom"), aim["off"], bearing)
            if self.new and self.guard.avoided(bearing, now):
                avoid = True
            else:
                self.pilot.aim(self.model, aim["off"], aim["ft"], aim["id"])
        elif c.get("hold"):
            if self.new and self.guard.blocking(now):
                avoid = True
            else:
                self.pilot.hold()
        elif thr <= 0:
            self.pilot.reset()
        if self.cmd is None or now - self.cmd["at"] > 3.0:
            self.guard.reset()
        self.cmd = dict(c, thr=thr, at=now, avoid=avoid)

    def _scoop_full(self, want, now):
        if now < self.scoop_up_until:
            want = "up"
        ok = (want == "up" and self.new) or now - self.scoop_at >= self.travel
        if want != self.scoop_pos and ok:
            self.scoop_pos, self.scoop_at = want, now
        return self.scoop_pos

    def _motor(self, thr, now):
        if thr <= 0.005:
            self.spin_since = None
            return 0.0
        thr = max(thr, self.start)
        if self.spin_since is None:
            self.spin_since = now
        if now - self.spin_since < self.kick[1]:
            thr = max(thr, self.kick[0])
        return min(thr, self.cap)

    def tick(self, now):
        """-> (thr, steer, scoop 'up'|'down') sent to the Pixhawk, or None (no command: stopped)."""
        self.yaw.now = now
        c = self.cmd
        if not c or now - c["at"] > 0.3:
            self.spin_since = None
            return 0.0, 0.0, self.scoop_pos
        scoop = self._scoop_full(c.get("scoop", "up"), now)
        ov = None
        last = self.yaw.latest()
        heading, rate = (last[1], last[2]) if last else (None, 0.0)
        if self.new:
            if self.gps is not None:
                self.guard.feed_gps_speed(self.gps[2], math.hypot(self.gps[0], self.gps[1]))
            if self.deck.active(now):
                ov = self.deck.step(now, self.gps, self.compass, heading, c["thr"])
            else:
                ov = self.guard.step(now, 0.0 if c["avoid"] else c["thr"], heading, rate, self.last_fin)
                if ov is None and c["avoid"]:
                    ov = {"mode": "stop", "why": "skip"}
        self.override = ov
        if ov is not None:
            scoop = self._scoop_full("up", now)
            if ov["mode"] == "stop":
                out = (0.0, 0.0)
            else:
                self.pilot.set_target(ov["heading"])
                if ov["mode"] == "turn":
                    out = self.pilot.step(self.model, 0.0, now, turn=True)
                else:
                    out = self.pilot.step(self.model, ov.get("thr", self.start), now)
        else:
            out = self.pilot.step(self.model, max(c["thr"], self.start) if c["thr"] > 0.005 else 0.0, now)
        thr, fin = out if out else (0.0, 0.0)
        self.last_fin = fin
        return self._motor(thr, now), fin, scoop


# ----------------------------------------------------------------------------- the app's captain (port)
CAP_NEW = {"final_ms": 1200, "final_thr": 0.6, "scoop_keep_ms": 1200, "scoop_lead_s": 1.8}
CAP_OLD = {"final_ms": 1800, "final_thr": 1.0, "scoop_keep_ms": 2000, "scoop_lead_s": 1.8}


class SimCaptain:
    """laptopCaptain.js tick(), with the drone 'sweep' whenever nothing is in view."""
    SCOOP_DOWN_Y, SCOOP_EARLIEST_Y, FINAL_Y = 0.62, 0.4, 0.85
    LOST_MS, AIM_FRESH_MS, SETTLE_MS = 700, 700, 2500

    def __init__(self, limit=0.3, new=True, over=None):
        self.limit, self.new = limit, new
        self.P = dict(CAP_NEW if new else CAP_OLD, **(over or {}))
        self.finalUntil = self.settleUntil = 0.0
        self.lastSeen = 0.0
        self.scoopFor = None
        self.scoopSeen = 0.0
        self.bot = None
        self.lastId = None
        self.collected_claims = 0

    def tick(self, now_ms, view, hub_status):
        """view = latest camera AI result {ft, boxes: {id: (off, bottom)}, seen_at: {id: ms}}."""
        L = self.limit
        out = {"thr": 0.0, "aim": None, "hold": False, "scoop": "up", "phase": "search"}
        if self.new and hub_status.get("override") and hub_status.get("override") != "skip":
            self.finalUntil = self.settleUntil = 0.0
            self.scoopFor = None
            return dict(out, thr=L, hold=True, phase=hub_status["override"])
        if now_ms < self.finalUntil:
            return dict(out, thr=L * self.P["final_thr"], hold=True, scoop="down", phase="final")
        if self.finalUntil and now_ms >= self.finalUntil:
            self.finalUntil = 0.0
            self.settleUntil = now_ms + self.SETTLE_MS
            self.collected_claims += 1
            self.scoopFor, self.bot, self.lastId = None, None, None
        if now_ms < self.settleUntil:
            return dict(out, phase="settle")
        skip = self.new and hub_status.get("override") == "skip"
        t = None
        if view and not skip:
            best = None
            for i, (off, bottom) in view["boxes"].items():
                if now_ms - view["seen_at"].get(i, -1e9) <= self.AIM_FRESH_MS and (best is None or bottom > best[2]):
                    best = (i, off, bottom)
            if best and self.lastId in view["boxes"] and now_ms - view["seen_at"].get(self.lastId, -1e9) <= self.AIM_FRESH_MS:
                best = (self.lastId,) + tuple(view["boxes"][self.lastId])
            t = best
        if t:
            i, off, bottom = t
            self.lastSeen = now_ms
            if i != self.lastId:
                self.lastId, self.bot = i, None
            aim = {"off": off, "ft": view["ft"], "id": str(i), "bottom": bottom}
            lower = self._scoop_now(i, bottom, now_ms)
            if bottom >= self.FINAL_Y and abs(off) < 0.6:
                self.finalUntil = now_ms + self.P["final_ms"]
                return dict(out, thr=L * self.P["final_thr"], aim=aim, scoop="down", phase="final")
            return dict(out, thr=L, aim=aim, scoop="down" if lower else "up", phase="approach")
        if self.lastSeen and now_ms - self.lastSeen < self.LOST_MS:
            return dict(out, thr=L * 0.6, hold=True, scoop=self._kept(now_ms), phase="approach")
        # nothing in view: the drone keeps seeing plastic -> turn slowly and look
        return dict(out, thr=L * 0.7, aim={"off": 0.55, "ft": view["ft"] if view else now_ms / 1000, "id": "sweep",
                                             "bottom": None}, scoop=self._kept(now_ms), phase="sweep")

    def _scoop_now(self, i, bottom, now_ms):
        if self.scoopFor == i:
            self.scoopSeen = now_ms
            return True
        ts = now_ms / 1000
        b = self.bot
        if not b or b["id"] != i:
            self.bot = {"id": i, "y": bottom, "ts": ts, "rate": 0.0}
        elif bottom != b["y"] and ts > b["ts"] + 0.05:
            r = (bottom - b["y"]) / (ts - b["ts"])
            self.bot = {"id": i, "y": bottom, "ts": ts, "rate": b["rate"] + (r - b["rate"]) * 0.4 if b["rate"] else r}
        rate = self.bot["rate"]
        eta = (self.FINAL_Y - bottom) / rate if rate > 0.01 else 1e9
        if bottom >= self.SCOOP_DOWN_Y or (bottom >= self.SCOOP_EARLIEST_Y and eta <= self.P["scoop_lead_s"]):
            self.scoopFor, self.scoopSeen = i, now_ms
            return True
        return False

    def _kept(self, now_ms):
        if self.scoopFor is not None and now_ms - self.scoopSeen < self.P["scoop_keep_ms"]:
            return "down"
        self.scoopFor = None
        return "up"


# ----------------------------------------------------------------------------- one episode
def place_bottles(rng, w, kind, n):
    out = []
    for k in range(n):
        if kind == "pool":
            if k == 0:                                     # the trouble case: a bottle by a wall
                side = rng.integers(4)
                gap = rng.uniform(0.04, 0.2)
                p = [rng.uniform(0.3, POOL_W - 0.3), gap] if side == 0 else \
                    [rng.uniform(0.3, POOL_W - 0.3), POOL_H - gap] if side == 1 else \
                    [gap, rng.uniform(0.3, POOL_H - 0.3)] if side == 2 else [POOL_W - gap, rng.uniform(0.3, POOL_H - 0.3)]
            else:
                while True:
                    p = [rng.uniform(0.45, POOL_W - 0.45), rng.uniform(0.45, POOL_H - 0.45)]
                    if math.hypot(p[0] - w.p[0], p[1] - w.p[1]) > 0.8:
                        break
            drift = rng.normal(0, 0.004, 2)
        else:
            a = rng.uniform(-1.0, 1.0) + w.psi
            d = rng.uniform(2.0, 7.0)
            p = [w.p[0] + d * math.sin(a), w.p[1] + d * math.cos(a)]
            drift = rng.normal(0, 0.03, 2)                 # wind on the bottle vs the boat
        out.append({"p": np.array(p, float), "got": False, "id": k, "drift": drift})
    return out


def camera_view(w, B, rng):
    """Boxes the camera AI would report for the bottles: {id: (off, bottom)}."""
    f, rt = w.axes()
    cam = w.p + f * (HULL_L / 2)
    boxes = {}
    for b in w.bottles:
        if b["got"] or rng.random() < B["miss"]:
            continue
        d = b["p"] - cam
        x, y = d @ f, d @ rt
        if x < 0.05 or math.hypot(x, y) > B["range"]:
            continue
        brg = math.atan2(y, x)
        if abs(brg) > B["hfov"] / 2:
            continue
        dep = math.atan2(B["cam_h"], math.hypot(x, y))
        yf = 0.5 + (dep - B["pitch"]) / B["vfov"] + 0.02
        if yf > 1.0 or yf < 0.0:
            continue
        off = math.tan(brg) / math.tan(B["hfov"] / 2)
        boxes[b["id"]] = (max(-1.0, min(1.0, off + rng.normal(0, 0.015))), min(1.0, yf + rng.normal(0, 0.008)))
    return boxes


def episode(args):
    seed, kind, new, model, cap_over, guard_over, extra = args
    rng = np.random.default_rng(seed)
    extra = extra or {}
    current = extra.get("current", rng.uniform(0.0, 1.0)) if kind in ("river", "deck") else 0.0
    B = random_boat(rng, drone=extra.get("drone"), river=kind != "pool")
    w = World(rng, "river" if kind == "deck" else kind, B, current)
    if kind == "pool":
        w.p = np.array([0.55, POOL_H / 2 + rng.uniform(-0.3, 0.3)])
        w.psi = math.pi / 2 + rng.normal(0, 0.15)          # facing down the pool (east)
    else:
        w.psi = rng.uniform(0, 2 * math.pi)
    n_b = 3 if kind == "pool" else (4 if kind == "river" else 0)
    w.bottles = place_bottles(rng, w, kind, n_b)
    limit = extra.get("limit", rng.uniform(0.22, 0.35))
    hub = SimHub(model, new=new, guard_over=guard_over)
    cap = SimCaptain(limit, new=new, over=cap_over)
    T_END = {"pool": 120.0, "river": 150.0, "deck": 45.0}[kind]
    # delayed pipes
    gyro_q, act_q, cmd_q = deque(), deque(), deque()
    view = None
    frames = deque()                                      # (ready_at, frame time, boxes)
    next_frame = 0.0
    seen_at = {}
    boxes_last = {}
    h_gyro = 0.0
    psi0 = w.psi
    thr_l = thr_r = 0.0
    nxt_ctrl = 0.0
    imu_next = 0.0
    gps_next = 0.0
    deck_on = kind == "deck"
    deck_start = None
    deck_pos = []
    escapes = false_escapes = 0
    trips = 0
    last_state = "idle"
    rec = [] if extra.get("record") else None
    rec_next = 0.0
    phase = ""
    while w.t < T_END:
        now = w.t
        # sensors -> hub (late)
        gyro_q.append((now + B["gyro_lag"], now, math.degrees(w.psi - psi0), math.degrees(w.r)))
        while gyro_q and gyro_q[0][0] <= now:
            _, ts, h, r = gyro_q.popleft()
            hub.yaw.push(ts, h + rng.normal(0, 0.05), r + rng.normal(0, 0.4))
        if now >= imu_next:
            imu_next = now + 0.025
            ax = w.ax_f * 1000 / G + rng.normal(0, B["imu_sd"])
            ay = w.ay_f * 1000 / G + rng.normal(0, B["imu_sd"])
            if B["chop"] and rng.random() < 0.02 * B["chop"]:
                ax += rng.normal(0, 250)
                ay += rng.normal(0, 250)
            hub.guard.feed_imu(now + 0.03, ax, ay)
        if kind != "pool" and now >= gps_next:
            gps_next = now + 0.2
            f, rt = w.axes()
            V = w.u * f + w.v * rt
            hub.gps = (V[1] + rng.normal(0, 0.07), V[0] + rng.normal(0, 0.07), now)
            hub.compass = (math.degrees(w.psi) + 4.0 + rng.normal(0, 2.0)) % 360.0
        # camera AI
        if now >= next_frame:
            next_frame = now + 1.0 / B["ai_hz"]
            frames.append((now + B["cam_lag"], now, camera_view(w, B, rng)))
        while frames and frames[0][0] <= now:
            _, ft, bx = frames.popleft()
            for i in bx:
                seen_at[i] = ft * 1000 + B["cam_lag"] * 1000   # when the captain got it
            boxes_last = bx
            view = {"ft": ft, "boxes": dict(boxes_last), "seen_at": seen_at}
        # control ticks
        if now >= nxt_ctrl:
            nxt_ctrl = now + CTRL
            if deck_on and deck_start is None and now > 2.0:
                deck_start = now
                hub.deck.set(True, 60, "drone taking off", now=now)
            ov = hub.override
            status = {"override": None if ov is None else ("skip" if ov.get("why") == "skip" else "guard")}
            if view is not None:
                view["boxes"] = {i: v for i, v in view["boxes"].items()}
            c = cap.tick(now * 1000, view, status) if not deck_on else {"thr": limit, "hold": True, "scoop": "up", "aim": None}
            phase = c.get("phase", "deck")
            cmd_q.append((now + B["cmd_lag"], c))
            while cmd_q and cmd_q[0][0] <= now:
                hub.command(now, cmd_q.popleft()[1])
            thr, fin, scoop = hub.tick(now)
            st = hub.guard.status(now)["state"]
            if st != last_state:
                if st == "stop" and last_state == "idle":
                    escapes += 1
                    if kind != "pool":
                        false_escapes += 1
                if st == "tripped":
                    trips += 1
                last_state = st
            act_q.append((now + B["act_lag"], thr, fin, scoop))
        while act_q and act_q[0][0] <= now:
            _, thr, fin, scoop = act_q.popleft()
            thr_l = min(1.0, max(0.0, thr + fin))       # the Pixhawk's skid mix, forward-only ESCs
            thr_r = min(1.0, max(0.0, thr - fin))
            w.scoop_cmd = 1.0 if scoop == "down" else 0.0
        w.step(thr_l, thr_r)
        if rec is not None and now >= rec_next:
            rec_next = now + 0.1
            gs = hub.guard.status(now)["state"]
            rec.append([round(now, 1), round(float(w.p[0]), 3), round(float(w.p[1]), 3), round(math.degrees(w.psi) % 360, 1),
                        round(w.scoop, 2), round(w.out[0], 2), round(w.out[1], 2), phase,
                        gs if gs != "idle" else ("deck" if hub.deck.active(now) else ""), int(w.jam),
                        [[round(float(b["p"][0]), 2), round(float(b["p"][1]), 2), int(b["got"])] for b in w.bottles]])
        if deck_start is not None and now - deck_start > 8.0:
            deck_pos.append(w.p.copy())
    got = [b for b in w.bottles if b["got"]]
    res = {"kind": kind, "new": new, "seed": seed, "drone": B["drone"], "current": round(current, 2),
           "collected": len(got), "bottles": n_b, "first_s": min((b["t"] for b in got), default=None),
           "wall_bottle": bool(kind == "pool" and w.bottles and w.bottles[0]["got"]),
           "jams": w.jams, "jam_s": round(w.jam_s, 2), "push_jam_s": round(w.push_jam_s, 2),
           "push_jam_max": round(w.push_jam_max, 2), "hits": w.hits, "escapes": escapes,
           "false_escapes": false_escapes, "trips": trips}
    if rec is not None:
        res["frames"] = rec
        res["boat"] = {"drone": B["drone"], "mass_kg": round(B["m"], 2), "current": round(current, 2),
                       "cur_dir": round(math.degrees(w.cur_dir), 1), "limit": round(limit, 2)}
    if deck_pos:
        P = np.array(deck_pos)
        res["deck_drift_m"] = round(float(np.hypot(*(P[-1] - P[0]))), 2)
        res["deck_max_m"] = round(float(np.max(np.hypot(P[:, 0] - P[0, 0], P[:, 1] - P[0, 1]))), 2)
    return res


def run_many(jobs, procs=None):
    procs = procs or max(1, (os.cpu_count() or 4) - 1)
    with Pool(procs) as pool:
        return pool.map(episode, jobs, chunksize=1)


def summarize(rs):
    if not rs:
        return {}
    a = lambda k: float(np.mean([r[k] for r in rs]))
    out = {"n": len(rs), "collected_per_run": round(a("collected"), 2),
           "collect_rate": round(sum(r["collected"] for r in rs) / max(1, sum(r["bottles"] for r in rs)), 3),
           "jams_per_run": round(a("jams"), 2), "push_jam_s": round(a("push_jam_s"), 2),
           "mad_loops": round(float(np.mean([r["push_jam_max"] > 3.0 or r["jams"] >= 3 for r in rs])), 3),
           "escapes_per_run": round(a("escapes"), 2), "false_escapes_per_run": round(a("false_escapes"), 2),
           "trips_per_run": round(a("trips"), 3)}
    if rs[0]["kind"] == "pool":
        out["wall_bottle_rate"] = round(float(np.mean([r["wall_bottle"] for r in rs])), 3)
    if "deck_drift_m" in rs[0]:
        out["deck_drift_m"] = round(a("deck_drift_m"), 2)
        out["deck_max_m"] = round(a("deck_max_m"), 2)
        out["deck_drift_p90"] = round(float(np.percentile([r["deck_drift_m"] for r in rs], 90)), 2)
    return out


def score(sp, sr):
    """Bigger is better: collect, never loop at the wall, few false alarms in the river."""
    return (sp["collected_per_run"] + 0.6 * sr["collected_per_run"] - 3.0 * sp["mad_loops"] - 0.4 * sp["push_jam_s"]
            - 1.0 * sr["false_escapes_per_run"] - 1.5 * sp["trips_per_run"])


# ----------------------------------------------------------------------------- system id (learn from driving)
def learning_drive(seed, secs=150.0):
    """A person drives the sim boat like the Learn page asks (turns both ways, slow and fast,
    straight runs, pivots); returns pool_pilot samples [t, fin, thr, r, h] and the boat."""
    rng = np.random.default_rng(seed)
    B = random_boat(rng, river=False)
    w = World(rng, "open", B)
    samples = []
    fin = thr = 0.0
    seg_end = 0.0
    act = deque()
    t = 0.0
    while t < secs:
        if t >= seg_end:
            seg_end = t + rng.uniform(1.0, 3.0)
            kind = rng.choice(["straight", "turn", "pivot", "slow"])
            thr = {"straight": rng.uniform(0.2, 0.4), "turn": rng.uniform(0.15, 0.4), "pivot": 0.0,
                   "slow": rng.uniform(0.12, 0.25)}[kind]
            fin = {"straight": rng.normal(0, 0.03), "turn": rng.choice([-1, 1]) * rng.uniform(0.3, 1.0),
                   "pivot": rng.choice([-1, 1]) * rng.uniform(0.4, 1.0), "slow": rng.uniform(-0.4, 0.4)}[kind]
        act.append((t + B["act_lag"], thr, fin))
        L = R = None
        while act and act[0][0] <= t:
            _, a_t, a_f = act.popleft()
            L, R = min(1, max(0, a_t + a_f)), min(1, max(0, a_t - a_f))
        if L is not None:
            w._cmd = (L, R)
        w.step(*getattr(w, "_cmd", (0.0, 0.0)))
        if int(round(t / DT)) % 3 == 0:                 # gyro samples every ~50-60 ms
            samples.append([t, fin, thr, math.degrees(w.r) + rng.normal(0, 0.4), math.degrees(w.psi)])
        t += DT
    return samples, B


def sysid(n=12):
    rows = []
    for k in range(n):
        smp, B = learning_drive(1000 + k)
        try:
            fit = PP.fit_yaw(smp, "twin")
        except ValueError as e:
            rows.append({"seed": 1000 + k, "error": str(e)})
            continue
        rows.append({"seed": 1000 + k, "drone": B["drone"], "fit_pct": round(fit["fit_pct"], 1), "a": round(fit["a"], 1),
                     "b": round(fit["b"], 2), "c": round(fit["c"], 2), "p": fit["p"], "delay_s": fit["delay_s"]})
    return rows


# ----------------------------------------------------------------------------- training
def train_starter(rows):
    """The untrained twin captain's gains: tuned on the median learned boat, over the WIDE
    range (3x weaker .. 3x stronger turning, slow / quick, drift), so it works on any of them."""
    ok = [r for r in rows if "a" in r]
    nominal = {"a": float(np.median([r["a"] for r in ok])), "b": float(np.median([r["b"] for r in ok])),
               "c": 0.0, "p": float(np.median([r["p"] for r in ok])),
               "delay_s": float(np.median([r["delay_s"] for r in ok])), "drive": "twin"}
    g = PP.train(nominal, 0.15, wide=True)        # 0.15 s: the sim's laptop -> Pixhawk command lag
    return nominal, g


def model_from(nominal, g):
    m = dict(PP.STARTER_TWIN)
    m.update({k: nominal[k] for k in ("a", "b", "p", "delay_s")})
    m.update({"kp": g["kp"], "kd": g["kd"], "ki": g["ki"], "pred_s": g["pred_s"], "slow_deg": g["slow_deg"],
              "slow_min": g["slow_min"], "c": 0.0, "sign_sure": True})
    return m


def eval_pair(model, n, cap_over=None, guard_over=None, seed0=0, kinds=("pool", "river", "deck")):
    out = {}
    for new in (False, True):
        for kind in kinds:
            if kind == "deck" and not new:
                continue
            jobs = [(seed0 + i, kind, new, model, cap_over if new else None, guard_over if new else None, None)
                    for i in range(n)]
            out[f"{'new' if new else 'old'}_{kind}"] = summarize(run_many(jobs))
    return out


def search(model, n_cfg, n_ep, seed=5):
    rng = np.random.default_rng(seed)
    tried = []
    cands = [({}, {})]
    for _ in range(n_cfg - 1):
        cap = {"final_ms": int(rng.choice([900, 1100, 1300, 1600])), "final_thr": float(rng.choice([0.5, 0.6, 0.8, 1.0])),
               "scoop_keep_ms": int(rng.choice([800, 1200, 1600])), "scoop_lead_s": float(rng.choice([1.4, 1.8, 2.2]))}
        gd = {"bump_dv": float(rng.choice([0.08, 0.1, 0.12, 0.15, 0.2])), "bump_any_dv": float(rng.choice([0.14, 0.18, 0.25])),
              "stuck_s": float(rng.choice([1.4, 1.8, 2.2, 2.8])), "progress": float(rng.choice([0.015, 0.025, 0.04])),
              "turn_deg": float(rng.choice([110, 140, 170])), "away_s": float(rng.choice([0.8, 1.2, 1.8])),
              "stop_s": float(rng.choice([0.4, 0.7, 1.0]))}
        cands.append((cap, gd))
    for i, (cap, gd) in enumerate(cands):
        jp = [(20000 + k, "pool", True, model, cap, gd, None) for k in range(n_ep)]
        jr = [(30000 + k, "river", True, model, cap, gd, None) for k in range(max(8, n_ep // 2))]
        sp, sr = summarize(run_many(jp)), summarize(run_many(jr))
        sc = score(sp, sr)
        tried.append({"cap": cap, "guard": gd, "score": round(sc, 3), "pool": sp, "river": sr})
        progress(stage="search", done=i + 1, of=len(cands), tried=tried)
        print(f"  config {i + 1}/{len(cands)} score {sc:6.2f}  pool {sp['collected_per_run']:.2f}/run "
              f"loops {sp['mad_loops']:.2f} jam-push {sp['push_jam_s']:.1f}s  river {sr['collected_per_run']:.2f}/run "
              f"false {sr['false_escapes_per_run']:.2f}", flush=True)
    tried.sort(key=lambda x: -x["score"])
    return tried


_PROG = {}


def progress(**kw):
    """sim_results/progress.json: what the viewer (captain_sim_view.html) shows live."""
    _PROG.update(kw)
    _PROG["t"] = time.time()
    tmp = os.path.join(OUT, "progress.tmp")
    with open(tmp, "w") as f:
        json.dump(_PROG, f)
    os.replace(tmp, os.path.join(OUT, "progress.json"))


def show(model, cap_over=None, guard_over=None, tag="replays", seeds=(1, 2, 3)):
    """Record runs to watch: the old captain vs the new one in the pool, the river, the deck hold."""
    out = []
    for kind in ("pool", "river", "deck"):
        for seed in seeds:
            for new in ((False, True) if kind != "deck" else (True,)):
                r = episode((seed, kind, new, model, cap_over if new else None, guard_over if new else None,
                             {"record": True}))
                r["title"] = f"{kind} #{seed} - {'NEW captain' if new else 'OLD captain'}"
                out.append(r)
    json.dump(out, open(os.path.join(OUT, f"{tag}.json"), "w"))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--train", action="store_true")
    ap.add_argument("--eval", type=int, default=0)
    ap.add_argument("--sysid", action="store_true")
    ap.add_argument("--configs", type=int, default=36)
    ap.add_argument("--episodes", type=int, default=32)
    ap.add_argument("--final", type=int, default=200)
    ap.add_argument("--show", action="store_true", help="record runs to watch in captain_sim_view.html")
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    t0 = time.time()
    if args.show and not args.train:
        model = dict(PP.load_starter("twin"), sign_sure=True)
        show(model)
        print("wrote sim_results/replays.json")
        return
    if args.sysid or args.train:
        progress(stage="learning drives", done=0, of=4, tried=[])
        print("1/4 learning drives -> fit the twin model (what TRAIN does with your driving)", flush=True)
        rows = sysid(16)
        for r in rows:
            print("   ", r, flush=True)
        json.dump(rows, open(os.path.join(OUT, "sysid.json"), "w"), indent=1)
        if not args.train:
            return
        print("2/4 starter gains over the wide range of boats", flush=True)
        progress(stage="starter gains (heading control over 1000s of boats)", sysid=rows)
        nominal, g = train_starter(rows)
        model = model_from(nominal, g)
        print("    nominal", nominal, "\n    gains", g, flush=True)
        json.dump({"nominal": nominal, "gains": g, "model": model}, open(os.path.join(OUT, "starter_twin.json"), "w"), indent=1)
        show(model, tag="replays_before")
        progress(stage="search", done=0, of=args.configs, starter=g, replays="replays_before.json")
        print(f"3/4 captain + wall guard search: {args.configs} configs x {args.episodes} pool + river runs", flush=True)
        tried = search(model, args.configs, args.episodes)
        json.dump(tried, open(os.path.join(OUT, "search.json"), "w"), indent=1)
        best = tried[0]
        print("    best", best["cap"], best["guard"], best["score"], flush=True)
        progress(stage="final test", best=best)
        show(model, best["cap"], best["guard"], tag="replays_after")
        progress(replays="replays_after.json")
        print(f"4/4 final test, old vs new captain, {args.final} runs each (fresh seeds)", flush=True)
        res = eval_pair(model, args.final, best["cap"], best["guard"], seed0=90000)
        json.dump({"best": best, "eval": res, "model": model, "minutes": round((time.time() - t0) / 60, 1)},
                  open(os.path.join(OUT, "final.json"), "w"), indent=1)
        for k, v in res.items():
            print(f"    {k}: {v}", flush=True)
        progress(stage="done", final=res)
    elif args.eval:
        model = PP.load_starter("twin")
        model["sign_sure"] = True
        res = eval_pair(model, args.eval, seed0=90000)
        for k, v in res.items():
            print(f"    {k}: {v}", flush=True)
    print(f"done in {(time.time() - t0) / 60:.1f} min", flush=True)


if __name__ == "__main__":
    main()
