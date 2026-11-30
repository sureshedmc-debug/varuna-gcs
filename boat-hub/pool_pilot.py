"""The pool captain's own feel for the boat: LEARN how it handles while you drive it,
TRAIN its steering on what it learned, then DRIVE straight at the plastic.

Why not steer straight from the camera picture? The picture reaches the laptop late
(phone -> Wi-Fi / Tailscale -> AI), the stick commands reach the Pixhawk late, and the
single rudder only turns the boat when the propeller blows hard over it. Steering from
the picture then overshoots and weaves. So the work is split in two:

  fast  - here, 20x a second: hold a HEADING with the Pixhawk's gyro (ATTITUDE.yawspeed,
          added up on the Pixhawk's own clock), with gains trained for THIS boat, THIS
          throttle and THIS link delay. Nothing in sight / under the bow: it keeps the
          heading - the boat goes straight and corrects itself when it drifts.
  slow  - the camera AI: a picture of the plastic only says WHICH WAY it lies: the
          boat's heading when the picture was taken + the angle in the picture. A late
          picture can no longer swing the boat - that direction is fixed in the world.

1. LEARN  (FS-i6 CH6 UP = you drive, armed, "Start learning" on the Boat tab): every
   50 ms it keeps your fin stick, throttle, the gyro turn rate and heading, and where
   the camera AI sees plastic in the picture.
2. TRAIN  fits   dr/dt = a * fin * thr^p - b * r + c
          (r turn rate deg/s, + = right; fin -1..1 the stick; thr 0..1; fin and thr act
          after a delay)  ->  how fast the boat turns at each throttle, how late it
          reacts, which fin trim keeps it straight; from the camera sightings: the
          picture's field of view and its delay; from TIMESYNC pings: the link's round
          trip. Then it tries ~400 steering settings on that model, with the numbers
          varied (+-30 % turn power, up to +50 % delay, extra drift) so it still works on
          the real boat, and keeps the best.
3. DRIVE  (CH6 DOWN, Start): aim at the plastic, hold the heading, and when a big turn
          is needed boost the throttle (the rudder bites harder) for at most 1 s, to
          1.5x the throttle limit, never above 60 %.

TWIN THRUSTERS (2026-12-10, drive "twin", the default now): no rudder - two forward-only
ESCs, one each side of the stern, mixed by the Pixhawk (skid steering, SERVO1 73 / SERVO3 74):
left = throttle + steer, right = throttle - steer, both clipped to 0..1 (a forward-only ESC
can't push backwards). The turning push is the thrust difference, thrust ~ output^p:
          u = (left^p - right^p) / 2        dr/dt = a * u - b * r + c
so the boat can also turn ON THE SPOT (throttle 0, steer only: one motor runs). Big heading
errors slow the forward throttle (slow_deg / slow_min) so it pivots tight instead of arcing
wide - no "boost" needed (that was for the rudder). The old single-rudder boat is drive "fin".

Files: boat-hub/captain/recording.json (what it learned from) and captain/model.json
(twin boat: recording_twin.json, model_twin.json, starter_twin.json - a fin boat's learning
never mixes with the twin boat's).

NOT TRAINED YET: it still drives, on STARTER settings - cautious steering gains tuned
in simulation on a wide range of boats (3x weaker to 3x stronger turning, slow or fast
to react, up to 0.9 s delay with the link). Which way the fins turn the boat it finds out by itself
from the gyro in the first second or two of steering (flips if the boat turns the
wrong way) and remembers it (captain/starter.json). Training makes it sharper.
"""
import json
import math
import os
import shutil
import threading
import time
from collections import deque

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "captain")
DRIVES = ("twin", "fin")
DEFAULT_DRIVE = "twin"


def _files(drive):
    tag = "" if drive == "fin" else "_" + drive
    return (os.path.join(DIR, f"recording{tag}.json"), os.path.join(DIR, f"model{tag}.json"),
            os.path.join(DIR, f"starter{tag}.json"))


REC_FILE, MODEL_FILE, STARTER_FILE = _files("fin")         # the fin boat's (kept for old callers)

DT = 0.05                      # 20 Hz: the drive loop, the recording and the training model
HARD_MAX = 0.6                 # never more throttle than this from the laptop
DEFAULT_FOV = 65.0             # phone main camera, horizontal, degrees (until learned)
DEFAULT_CAM_LAG = 0.15         # picture vs gyro delay, s (until learned)
BOOST_X, BOOST_MAX_S, BOOST_COOL_S = 1.5, 1.0, 1.5
BOOST_ERR = 25.0               # heading error (deg) that starts a turn boost
MAX_REC_S = 30 * 60            # keep at most 30 min of driving
GYRO_STALE_S = 0.6             # no gyro for this long: don't drive
MIN_FIT_PCT = 35.0             # a model that explains less of the turning than this is refused
WILD_R = 45.0                  # deg/s: faster than the fins ever turn this boat = turned by hand / hit a wall

# Untrained: the starter model (nominal boat 45 deg/s at 30 % full fin, 0.5 s time
# constant; gains picked by _run_sims over 3x weaker .. 3x stronger boats, 0.5 .. 0.9 s
# delay with the link, +-6 deg/s drift: 98 % of the turns overshoot less than 30 deg).
STARTER = {"a": 300.0, "b": 2.0, "c": 0.0, "p": 1.0, "delay_s": 0.15,
           "kp": 1.28, "kd": 0.43, "ki": 0.064, "pred_s": 0.28, "boost_err": BOOST_ERR,
           "fov_deg": DEFAULT_FOV, "cam_lag_s": DEFAULT_CAM_LAG, "starter": True, "drive": "fin"}
# Twin thrusters, untrained: gains trained by captain_sim.py --train-starter over boats with and
# without the 2 kg drone on top (see STARTER_TWIN_NOTE). Filled in below.
STARTER_TWIN = {"a": 500.0, "b": 2.0, "c": 0.0, "p": 2.0, "delay_s": 0.12,
                "kp": 1.0, "kd": 0.3, "ki": 0.05, "pred_s": 0.2, "boost_err": 999.0,
                "slow_deg": 60.0, "slow_min": 0.3,
                "fov_deg": DEFAULT_FOV, "cam_lag_s": DEFAULT_CAM_LAG, "starter": True, "drive": "twin"}
STARTER_TWIN_NOTE = "not trained yet"
A_RANGE = {"fin": (30.0, 300.0), "twin": (80.0, 3000.0)}   # sane turning strength per drive


def starter_for(drive):
    return dict(STARTER_TWIN if drive == "twin" else STARTER)


def yaw_drive(fin, thr, p, drive="twin"):
    """The turning push the motors make for a steer stick (fin, -1..1) and throttle (0..1).
    fin: the rudder only bites with the propeller wash: fin * thr^p.
    twin: the Pixhawk's skid mix, forward-only ESCs: (left^p - right^p) / 2."""
    fin = np.asarray(fin, dtype=float)
    thr = np.asarray(thr, dtype=float)
    if drive == "fin":
        return fin * np.power(np.maximum(thr, 0.0), p)
    left = np.clip(thr + fin, 0.0, 1.0)
    right = np.clip(thr - fin, 0.0, 1.0)
    return 0.5 * (np.power(left, p) - np.power(right, p))


def stick_for(U, thr, p, drive="twin"):
    """The steer stick that makes the turning push U at this throttle (saturates at +-1)."""
    U = np.asarray(U, dtype=float)
    thr = np.asarray(thr, dtype=float)
    if drive == "fin":
        return np.clip(U / np.power(np.maximum(thr, 0.05), p), -1.0, 1.0)
    lo = np.full(np.broadcast(U, thr).shape, -1.0)
    hi = np.ones_like(lo)
    for _ in range(22):                       # yaw_drive grows with the stick: halve the interval
        mid = 0.5 * (lo + hi)
        below = yaw_drive(mid, thr, p, "twin") < U
        lo = np.where(below, mid, lo)
        hi = np.where(below, hi, mid)
    return 0.5 * (lo + hi)


def slow_for_turn(model, err_deg):
    """Twin: share of the throttle limit to use at this heading error (pivot on big turns)."""
    sd = float(model.get("slow_deg", 999.0))
    if model.get("drive", "fin") != "twin" or sd >= 900:
        return 1.0 if np.ndim(err_deg) == 0 else np.ones_like(err_deg)
    k = 1.0 - np.abs(err_deg) / sd
    return np.clip(k, float(model.get("slow_min", 0.0)), 1.0)
SIGN_LAG_S = 0.4               # the boat answers the fin this long later (probe)
SIGN_FLIP_DEG = 12.0           # turned this much the WRONG way while steering: fins are reversed
SIGN_SURE_DEG = 40.0           # turned this much the right way: the fin direction is known
SIGN_WAIT_S = 2.0              # after a flip: the boat is still swinging, don't judge for this long

# What the learning drive needs before Train is allowed (seconds).
NEED = {"moving": 60, "right": 8, "left": 8, "straight": 10, "slow": 10, "fast": 10}
NEED_WORDS = {
    "moving": "driving", "right": "right turns", "left": "left turns",
    "straight": "straight runs", "slow": "slow (<30 %)", "fast": "fast (40 %+)",
}


def wrap180(d):
    return (d + 180.0) % 360.0 - 180.0


def _now():
    return time.time()


class YawTrack:
    """The boat's heading, added up from the Pixhawk's gyro (ATTITUDE.yawspeed) on the
    Pixhawk's own clock (time_boot_ms), so Wi-Fi jitter doesn't bend it. Each sample is
    stamped in laptop time as boot time + the smallest (arrival - boot) seen in the
    last 30 s: the clock offset plus the fastest the link ever is."""

    def __init__(self):
        self.lock = threading.Lock()
        self.hist = deque(maxlen=25 * 120)        # (t_hub, heading deg unwrapped, rate deg/s)
        self.offs = deque()                       # (t_arrival, arrival - boot)
        self.last_boot = None
        self.h = 0.0
        self.r = 0.0
        self.t_arr = 0.0

    def feed(self, boot_ms, yawspeed, t_arr=None):
        t_arr = _now() if t_arr is None else t_arr
        boot = boot_ms / 1000.0
        r = math.degrees(yawspeed)
        with self.lock:
            if self.last_boot is not None:
                if boot <= self.last_boot:
                    if self.last_boot - boot < 5.0:
                        return                    # a repeat / out of order
                    self.offs.clear()             # the Pixhawk restarted
                    self.hist.clear()
                elif boot - self.last_boot <= 1.0:
                    self.h += 0.5 * (r + self.r) * (boot - self.last_boot)
            self.last_boot, self.r, self.t_arr = boot, r, t_arr
            self.offs.append((t_arr, t_arr - boot))
            while self.offs and t_arr - self.offs[0][0] > 30.0:
                self.offs.popleft()
            off = min(o for _, o in self.offs)
            self.hist.append((boot + off, self.h, r))

    def latest(self):
        """(t_hub of the sample, heading, rate, age since it arrived) or None."""
        with self.lock:
            if not self.hist:
                return None
            t, h, r = self.hist[-1]
            return t, h, r, _now() - self.t_arr

    def heading_at(self, t):
        with self.lock:
            hist = list(self.hist)
        if not hist:
            return None
        if t >= hist[-1][0]:
            dt = min(0.5, t - hist[-1][0])
            return hist[-1][1] + hist[-1][2] * dt
        if t <= hist[0][0]:
            return None
        lo, hi = 0, len(hist) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if hist[mid][0] <= t:
                lo = mid
            else:
                hi = mid
        (ta, ha, _), (tb, hb, _) = hist[lo], hist[hi]
        k = (t - ta) / max(1e-6, tb - ta)
        return ha + (hb - ha) * k


# ---------------------------------------------------------------------- learning
class Learner:
    """Keeps the learning drive: samples [t, fin, thr, r, h] and camera sightings
    [ft, off, id]. Survives a restart of the hub (captain/recording.json)."""

    def __init__(self, drive="fin"):
        self.drive = drive
        self.rec_file = _files(drive)[0]
        self.model_file = _files(drive)[1]
        self.lock = threading.Lock()
        self.on = False
        self.samples = []
        self.seen = []
        self.recording_t = 0.0                    # last time a sample was kept
        self.dirty = False
        self._load()

    def _load(self):
        try:
            with open(self.rec_file, encoding="utf-8") as f:
                d = json.load(f)
            self.samples = [list(map(float, s)) for s in d.get("samples", [])]
            self.seen = [[float(a), float(b), str(c)] for a, b, c in d.get("seen", [])]
        except (OSError, ValueError, TypeError):
            self.samples, self.seen = [], []

    def save(self):
        with self.lock:
            if not self.dirty:
                return
            d = {"saved": time.strftime("%Y-%m-%d %H:%M:%S"),
                 "samples": [[round(x, 4) for x in s] for s in self.samples],
                 "seen": [[round(a, 3), round(b, 4), c] for a, b, c in self.seen]}
            self.dirty = False
        os.makedirs(DIR, exist_ok=True)
        tmp = self.rec_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, self.rec_file)

    def set_on(self, on):
        with self.lock:
            self.on = bool(on)
        if not on:
            self.save()

    def sample(self, t, fin, thr, r, h):
        with self.lock:
            if not self.on or (self.samples and t <= self.samples[-1][0] + 1e-3):
                return
            self.samples.append([t, max(-1.0, min(1.0, fin)), max(0.0, min(1.0, thr)), r, h])
            if len(self.samples) > MAX_REC_S / DT:
                del self.samples[:len(self.samples) - int(MAX_REC_S / DT)]
            self.recording_t = _now()
            self.dirty = True

    def sighting(self, ft, off, tid):
        with self.lock:
            if not self.on:
                return
            if self.seen and ft <= self.seen[-1][0]:
                return
            self.seen.append([float(ft), max(-1.0, min(1.0, float(off))), str(tid)])
            if len(self.seen) > 20000:
                del self.seen[:len(self.seen) - 20000]
            self.dirty = True

    def forget(self):
        """Move the recording and the model aside (never deleted)."""
        with self.lock:
            self.samples, self.seen, self.dirty = [], [], False
        stamp = time.strftime("%Y-%m-%d_%H%M%S")
        old = os.path.join(DIR, f"old_{stamp}")
        moved = False
        for p in (self.rec_file, self.model_file):
            if os.path.exists(p):
                os.makedirs(old, exist_ok=True)
                shutil.move(p, os.path.join(old, os.path.basename(p)))
                moved = True
        return old if moved else None

    def data(self):
        with self.lock:
            return list(self.samples), list(self.seen)

    def coverage(self):
        with self.lock:
            s = np.array(self.samples, dtype=float) if self.samples else np.zeros((0, 5))
            n_seen = len(self.seen)
        fin, thr = (s[:, 1], s[:, 2]) if len(s) else (np.zeros(0), np.zeros(0))
        # moving: throttle on, or (twin) a hard steer, which runs one motor
        mv = (thr > 0.08) | ((np.abs(fin) > 0.3) if self.drive == "twin" else False) if len(s) else np.zeros(0, bool)
        # each sample counts for the time since the one before (the gyro may come slower than 20 Hz)
        w = np.clip(np.diff(s[:, 0], prepend=s[0, 0] - DT), 0.0, 0.25) if len(s) else np.zeros(0)
        got = {
            "moving": float(w[mv].sum()),
            "right": float(w[mv & (fin > 0.35)].sum()),
            "left": float(w[mv & (fin < -0.35)].sum()),
            "straight": float(w[mv & (np.abs(fin) < 0.12)].sum()),
            "slow": float(w[mv & (thr < 0.3)].sum()),
            "fast": float(w[mv & (thr >= 0.4)].sum()),
        }
        items = [{"key": k, "label": NEED_WORDS[k], "have_s": round(got[k], 1), "need_s": NEED[k],
                  "done": got[k] >= NEED[k]} for k in NEED]
        return {"items": items, "ready": all(i["done"] for i in items), "sightings": n_seen,
                "recorded_s": round(float(w.sum()), 1)}


# ---------------------------------------------------------------------- the model
def _segments(samples, min_len=40):
    """Split at gaps, resample each piece onto an even 20 Hz grid: [t, fin, thr, r, h]."""
    if len(samples) < min_len:
        return []
    a = np.array(samples, dtype=float)
    a = a[np.argsort(a[:, 0])]
    cut = np.where(np.diff(a[:, 0]) > 0.25)[0] + 1
    out = []
    for part in np.split(a, cut):
        if len(part) < min_len or part[-1, 0] - part[0, 0] < min_len * DT * 0.8:
            continue
        tg = np.arange(part[0, 0], part[-1, 0], DT)
        out.append(np.column_stack([tg] + [np.interp(tg, part[:, 0], part[:, k]) for k in (1, 2, 3, 4)]))
    return out


def _simulate_fit(seg, a, b, c, n, p, drive="fin"):
    fin, thr, r = seg[:, 1], seg[:, 2], seg[:, 3]
    u = yaw_drive(fin, thr, p, drive)
    rs = np.empty_like(r)
    rs[0] = r[0]
    for k in range(len(r) - 1):
        uk = u[k - n] if k >= n else 0.0
        rs[k + 1] = rs[k] + DT * (a * uk - b * rs[k] + c)
    return rs


def stick_direction(samples, drive="fin"):
    """The basics from a learning drive too bumpy for the full model: which way the boat
    turns for a fin stick, and roughly how hard. Every hard turn you drove (fin past 60 %,
    throttle over 25 %, at least 0.75 s) is one vote; turns spoiled by a hand / a wall
    (gyro over WILD_R) don't count. Returns None (too few turns) or
    {"normal", "sure", "votes", "agree", "a_abs", "right", "left"}."""
    votes = []                                  # (turn rate the stick's way, fin*thr, fin > 0)
    for seg in _segments(samples):
        f, t, r = seg[:, 1], seg[:, 2], seg[:, 3]
        idx = np.where((np.abs(f) > 0.6) & ((t > 0.25) if drive == "fin" else True))[0]
        if not len(idx):
            continue
        for run in np.split(idx, np.where(np.diff(idx) > 1)[0] + 1):
            if len(run) < 15:
                continue
            a, b = run[0] + 5, min(len(r), run[-1] + 6)         # the boat answers ~0.25 s later
            if b - a < 8 or np.abs(r[run[0]:b]).max() > WILD_R:
                continue
            fm, tm = float(f[run].mean()), float(t[run].mean())
            votes.append((math.copysign(1.0, fm) * float(r[a:b].mean()), abs(float(yaw_drive(fm, tm, 1.0 if drive == "fin" else 2.0, drive))), fm > 0))
    if len(votes) < 4:
        return None
    pos = sum(v[0] > 0 for v in votes)
    normal = pos * 2 >= len(votes)
    agree = pos if normal else len(votes) - pos
    right, left = sum(1 for v in votes if v[2]), sum(1 for v in votes if not v[2])
    good = [abs(v[0]) / max(v[1], 0.05) for v in votes if (v[0] > 0) == normal]
    # dr/dt = a*fin*thr - b*r: a steady turn r = a*u/b; the run's mean is ~0.8 of steady
    st = starter_for(drive)
    a_abs = float(np.clip(st["b"] * float(np.median(good)) / 0.8, *A_RANGE[drive])) if good else st["a"]
    # sure = most turns agree, both ways were driven, and the turning is clearly more than gyro noise
    sv = np.array([v[0] for v in votes])
    tstat = abs(float(sv.mean())) / (float(sv.std(ddof=1)) / math.sqrt(len(sv)) + 1e-9)
    return {"normal": normal, "sure": agree >= 0.7 * len(votes) and right > 0 and left > 0 and tstat >= 2.5,
            "votes": len(votes), "agree": agree, "a_abs": round(a_abs, 1), "right": right, "left": left}


def fit_yaw(samples, drive="fin"):
    """Least squares over windows of 0.2 s for each (delay, thrust power); the best one
    by how well it re-plays the whole drive (the 'fit %'). Returns a dict or raises."""
    segs = _segments(samples)
    if not segs:
        raise ValueError("no usable driving in the recording yet")
    if max(float(np.abs(seg[:, 3]).max()) for seg in segs) < 3.0:
        raise ValueError("the gyro showed the boat hardly turning while you drove: check that " +
                         ("the fins move" if drive == "fin" else "the two motors speed up and slow down") +
                         " with the CH1 stick in MANUAL and the Pixhawk is mounted firmly")
    m = 4
    best = None
    for p in (1.0, 1.5, 2.0):
        for n in range(0, 21):                  # 0 .. 1.0 s
            X, Y = [], []
            for seg in segs:
                fin, thr, r = seg[:, 1], seg[:, 2], seg[:, 3]
                u = yaw_drive(fin, thr, p, drive)
                L = len(r)
                if L <= n + m + 1:
                    continue
                ud = np.concatenate([np.zeros(n), u[:L - n]]) if n else u
                cu = np.concatenate([[0.0], np.cumsum(ud)])
                cr = np.concatenate([[0.0], np.cumsum(r)])
                k = np.arange(n, L - m)
                X.append(np.column_stack([DT * (cu[k + m] - cu[k]), -DT * (cr[k + m] - cr[k]), np.full(len(k), m * DT)]))
                Y.append(r[k + m] - r[k])
            if not X:
                continue
            Xa, Ya = np.vstack(X), np.concatenate(Y)
            coef, *_ = np.linalg.lstsq(Xa, Ya, rcond=None)
            a, b, c = (float(v) for v in coef)
            if b <= 0.05 or abs(a) < 1e-3:
                continue
            num = den = 0.0
            for seg in segs:
                rs = _simulate_fit(seg, a, b, c, n, p, drive)
                num += float(np.sum((seg[:, 3] - rs) ** 2))
                den += float(np.sum((seg[:, 3] - seg[:, 3].mean()) ** 2))
            fit = 100.0 * (1.0 - math.sqrt(num / den)) if den > 1e-9 else 0.0
            if best is None or fit > best["fit_pct"]:
                best = {"a": a, "b": b, "c": c, "p": p, "delay_s": n * DT, "fit_pct": fit}
    if best is None:
        raise ValueError("could not fit the turning: drive more turns, left and right")
    return best


def fit_camera(seen, samples):
    """The picture's field of view and its delay vs the gyro, from plastic seen while
    the boat turned: the direction of a still object (heading at the picture + angle in
    the picture) must stay the same. Returns (dict | None, note)."""
    if len(seen) < 30 or len(samples) < 40:
        return None, "not enough camera sightings (keep a bottle in view while turning)"
    s = np.array(samples, dtype=float)
    s = s[np.argsort(s[:, 0])]
    ts, hs = s[:, 0], s[:, 4]
    groups, cur = [], []
    for ft, off, tid in sorted(seen):
        if cur and (tid != cur[-1][2] or ft - cur[-1][0] > 0.6):
            groups.append(cur)
            cur = []
        cur.append((ft, off, tid))
    if cur:
        groups.append(cur)
    keep = []
    for g in groups:
        ft = np.array([x[0] for x in g])
        if len(g) < 8 or ft[-1] - ft[0] < 1.0 or ft[0] < ts[0] + 1.0 or ft[-1] > ts[-1]:
            continue
        hh = np.interp(ft, ts, hs)
        if hh.max() - hh.min() < 6.0:
            continue
        keep.append((ft, np.array([x[1] for x in g])))
    turned = sum(float(np.ptp(np.interp(ft, ts, hs))) for ft, _ in keep)
    if turned < 20.0:
        return None, f"the boat turned only {turned:.0f}° with plastic in view (needs 20°+)"
    fovs = np.arange(40.0, 112.0, 2.0)
    k = np.tan(np.radians(fovs / 2.0))
    best = None
    n_all = sum(len(ft) for ft, _ in keep)
    for lag in np.arange(-0.2, 0.81, 0.02):
        cost = np.zeros(len(fovs))
        for ft, off in keep:
            hh = np.interp(ft - lag, ts, hs)
            b = hh[:, None] + np.degrees(np.arctan(off[:, None] * k[None, :]))
            A = np.column_stack([np.ones(len(ft)), ft - ft[0]])
            P = A @ np.linalg.pinv(A)
            res = b - P @ b
            cost += np.sum(res ** 2, axis=0)
        i = int(np.argmin(cost))
        if best is None or cost[i] < best[0]:
            best = (float(cost[i]), float(lag), float(fovs[i]))
    rms = math.sqrt(best[0] / max(1, n_all))
    if rms > 6.0:
        return None, f"camera sightings too scattered (±{rms:.1f}°) - kept the defaults"
    return {"fov_deg": best[2], "cam_lag_s": round(best[1], 2), "rms_deg": round(rms, 2)}, \
        f"learned from {len(keep)} views, {turned:.0f}° of turning"


# ---------------------------------------------------------------------- training
def _scenarios(model, rtt, rng, wide=False):
    """Turns to practise, on the learned boat with its numbers varied. wide=True: the
    starter's range (no boat learned yet): 3x weaker .. 3x stronger, slow to quick."""
    out = []
    a, b, c = abs(model["a"]), model["b"], model["c"]
    base_d = model["delay_s"] + rtt + DT
    lims = (0.2, 0.3, 0.4) if model.get("drive") == "twin" else (0.2, 0.3, 0.45)
    for e0 in (15.0, 40.0, 80.0, 150.0, -15.0, -40.0, -80.0, -150.0):
        for lim in lims:
            for j in range(6 if wide else 4):
                if wide and model.get("drive") == "twin":
                    # twin boats measured in captain_sim (16 boats, with / without the drone):
                    # turning strength 0.45x .. 1.8x the median, damping 0.7x .. 1.3x, delay 0.4x .. 1.2x
                    fa = (1.0, 0.45, 1.8, 0.45, 1.8, float(np.exp(rng.uniform(np.log(0.45), np.log(1.8)))))[j]
                    fb = (1.0, 0.7, 1.3, 1.3, 0.7, rng.uniform(0.7, 1.3))[j]
                    fd = (1.0, 1.4, 0.6, 1.0, 1.4, rng.uniform(0.6, 1.4))[j]
                    cc = c + (0.0, 15.0, -15.0, -30.0, 30.0, rng.uniform(-30, 30))[j]
                elif wide:
                    fa = (1.0, 1 / 3, 3.0, 1 / 3, 3.0, float(np.exp(rng.uniform(np.log(1 / 3), np.log(3)))))[j]
                    fb = (1.0, 0.5, 2.0, 2.0, 0.5, rng.uniform(0.5, 2.0))[j]
                    fd = (1.0, 1.8, 0.6, 1.0, 1.8, rng.uniform(0.6, 2.2))[j]
                    cc = c + (0.0, 6.0, -6.0, -10.0, 10.0, rng.uniform(-10, 10))[j]
                else:
                    fa = (1.0, 0.7, 1.3, rng.uniform(0.7, 1.3))[j]
                    fb = (1.0, 1.3, 0.7, rng.uniform(0.7, 1.3))[j]
                    fd = (1.0, 1.5, 0.7, rng.uniform(0.8, 1.5))[j]
                    cc = c + (0.0, 3.0, -3.0, rng.uniform(-3, 3))[j]
                out.append((e0, lim, a * fa, b * fb, cc, max(1, int(round(base_d * fd / DT)))))
    return out


def _run_sims(model, rtt, combos, secs=8.0, wide=False):
    """Every gain set in `combos` on every scenario at once. A combo is a dict of the model's
    gains (kp, kd, pred, slow_deg, slow_min). Returns (cost per combo, details)."""
    drive = model.get("drive", "fin")
    rng = np.random.default_rng(7)
    sc = _scenarios(model, rtt, rng, wide)
    C, S = len(combos), len(sc)
    N = C * S
    col = lambda k, d: np.repeat([float(x.get(k, d)) for x in combos], S)
    kp, kd, pr = col("kp", 1.0), col("kd", 0.0), col("pred", 0.0)
    sd, sm = col("slow_deg", 999.0), col("slow_min", 0.0)
    e0 = np.tile([x[0] for x in sc], C)
    lim = np.tile([x[1] for x in sc], C)
    a_t = np.tile([x[2] for x in sc], C)
    b_t = np.tile([x[3] for x in sc], C)
    c_t = np.tile([x[4] for x in sc], C)
    dly = np.tile([x[5] for x in sc], C).astype(int)
    a_n, p, c_n = abs(model["a"]), model["p"], model["c"]
    d_nom = model["delay_s"] + rtt + DT
    ki = 0.05 * kp
    i_max = max(15.0 if drive == "fin" else 50.0, 3.0 * abs(c_n))   # twin: motor mismatch pushes harder
    Lbuf = int(dly.max()) + 2
    fbuf = np.zeros((Lbuf, N))
    tbuf = np.zeros((Lbuf, N))
    idx = np.arange(N)
    h = np.zeros(N)
    r = np.zeros(N)
    I = np.full(N, -c_n)
    boost = (np.abs(e0) > BOOST_ERR) & (drive == "fin")
    cost = np.zeros(N)
    over = np.zeros(N)
    chat = np.zeros(N)
    slow = np.zeros(N)
    last_f = np.zeros(N)
    steps = int(secs / DT)
    sgn = np.sign(e0)
    for k in range(steps):
        t = k * DT
        e = wrap180(e0 - (h + r * pr * d_nom))
        if drive == "twin":
            share = np.clip(1.0 - np.abs(e) / sd, sm, 1.0)
            thr = lim * share
            slow += (1.0 - share) * DT
        else:
            boost &= (t < BOOST_MAX_S) & (np.abs(e) > BOOST_ERR * 0.5)
            thr = np.where(boost, np.minimum(BOOST_X * lim, HARD_MAX), lim)
        U = (kp * e - kd * r + I) / a_n
        fin = stick_for(U, thr, p, drive)
        I = np.clip(I + np.where(np.abs(e) < 20.0, ki * e * DT, 0.0), -i_max, i_max)
        fbuf[k % Lbuf] = fin
        tbuf[k % Lbuf] = thr
        fd = np.where(k >= dly, fbuf[(k - dly) % Lbuf, idx], 0.0)
        td = np.where(k >= dly, tbuf[(k - dly) % Lbuf, idx], lim)
        r = r + DT * (a_t * yaw_drive(fd, td, p, drive) - b_t * r + c_t)
        h = h + r * DT
        et = e0 - h
        cost += np.abs(et) * DT
        over = np.maximum(over, -et * sgn)
        chat += np.abs(fin - last_f)
        last_f = fin
    final = np.abs(e0 - h)
    J = (cost / np.abs(e0) + 0.05 * over + 0.02 * chat / secs + np.where(final > 5.0, 5.0, 0.0)
         + 0.15 * slow / secs)                       # twin: slowing down costs a little time
    J = J.reshape(C, S)
    return J.mean(axis=1) + 0.5 * J.max(axis=1) / 3.0, combos, {
        "final": final.reshape(C, S), "over": over.reshape(C, S), "cost": cost.reshape(C, S)}


def gain_grid(drive):
    # twin: the measured boats are strongly damped (b ~4/s, vs ~2 with fins) and turn fast
    # (a ~1600): they need far more gain for the same turn time
    kps = np.geomspace(0.25, 16.0, 12) if drive == "fin" else np.geomspace(1.0, 64.0, 13)
    kds = np.concatenate([[0.0], np.geomspace(0.3, 6.0, 9)])
    preds = (0.0, 0.5, 1.0)
    slows = ((999.0, 0.0),) if drive == "fin" else ((40.0, 0.25), (70.0, 0.25), (70.0, 0.5), (120.0, 0.4), (999.0, 0.0))
    return [{"kp": float(kp), "kd": float(kd), "pred": float(pr), "slow_deg": sd, "slow_min": sm}
            for kp in kps for kd in kds for pr in preds for sd, sm in slows]


def train(model, rtt, wide=False):
    combos = gain_grid(model.get("drive", "fin"))
    J = np.concatenate([_run_sims(model, rtt, combos[i:i + 400], wide=wide)[0] for i in range(0, len(combos), 400)])
    i = int(np.argmin(J))
    g = combos[i]
    _, _, det = _run_sims(model, rtt, [g], wide=wide)
    d_nom = model["delay_s"] + rtt + DT
    one = dict(model, slow_deg=g["slow_deg"], slow_min=g["slow_min"])
    t_in, over = _one_turn(one, rtt, g["kp"], g["kd"], g["pred"], 40.0, 0.3)
    out = {"kp": g["kp"], "kd": g["kd"], "ki": 0.05 * g["kp"], "pred_s": g["pred"] * d_nom,
           "boost_err": BOOST_ERR if model.get("drive", "fin") == "fin" else 999.0, "score": float(J[i]),
           "turn40_s": t_in, "turn40_over_deg": over, "worst_final_deg": float(det["final"][0].max())}
    if model.get("drive") == "twin":
        out.update(slow_deg=g["slow_deg"], slow_min=g["slow_min"])
    return out


def _one_turn(model, rtt, kp, kd, pr, e0, lim, secs=10.0):
    a, b, c, p = abs(model["a"]), model["b"], model["c"], model["p"]
    drive = model.get("drive", "fin")
    d = model["delay_s"] + rtt + DT
    n = max(1, int(round(d / DT)))
    fs, ts = deque([0.0] * n), deque([lim] * n)
    h = r = 0.0
    I = -c
    boost = abs(e0) > BOOST_ERR and drive == "fin"
    t_in, over = None, 0.0
    for k in range(int(secs / DT)):
        t = k * DT
        e = wrap180(e0 - (h + r * pr * d))
        if drive == "twin":
            thr = lim * float(slow_for_turn(model, e))
        else:
            boost = boost and t < BOOST_MAX_S and abs(e) > BOOST_ERR * 0.5
            thr = min(BOOST_X * lim, HARD_MAX) if boost else lim
        fin = float(stick_for((kp * e - kd * r + I) / a, thr, p, drive))
        if abs(e) < 20:
            I += 0.05 * kp * e * DT
        fs.append(fin)
        ts.append(thr)
        fd, td = fs.popleft(), ts.popleft()
        r += DT * (a * float(yaw_drive(fd, td, p, drive)) - b * r + c)
        h += r * DT
        if t_in is None and abs(e0 - h) < 5.0:
            t_in = round(t, 2)
        over = max(over, (h - e0) * math.copysign(1, e0))
    return t_in, round(over, 1)


# ---------------------------------------------------------------------- driving
class HeadingPilot:
    """Holds the heading toward the plastic. Inputs: aims from the camera (picture
    offset + the picture's time), or 'hold'. Output: throttle and fin stick."""

    def __init__(self, yaw):
        self.yaw = yaw
        self.lock = threading.Lock()
        self.target = None
        self.tid = None
        self.I = None
        self.boost_until = 0.0
        self.cool_until = 0.0
        self.info = {}
        self.probe = deque()         # starter model: (time, fin, thr) to check the fin direction
        self.probe_deg = 0.0         # + turned the way the fin asked, - the other way
        self.on_sign = None          # callback(model, flipped) when the starter's fin direction changes / is sure

    def _probe_sign(self, model, now, fin, thr, r):
        """Starter model only: does the boat turn the way the fin asks? Compares each fin
        command with the gyro SIGN_LAG_S later. Called with self.lock held."""
        if not model.get("starter") or model.get("sign_sure"):
            return None
        if now < model.get("probe_wait_until", 0.0):
            return None                                 # just flipped: let the boat answer the new fin first
        self.probe.append((now, fin, thr))
        old = None
        while self.probe and now - self.probe[0][0] >= SIGN_LAG_S:
            old = self.probe.popleft()
        drive = model.get("drive", "fin")
        if (old is None or abs(old[1]) < 0.2 or abs(r) > WILD_R
                or abs(float(yaw_drive(old[1], old[2], model.get("p", 1.0), drive))) < (0.004 if drive == "fin" else 0.02)):
            return None                                 # no real turning push, or a hand / wall spun it
        want = 1.0 if model["a"] > 0 else -1.0          # the model: fin>0 turns right when a>0
        self.probe_deg += want * math.copysign(1.0, old[1]) * r * DT
        flips = model.get("flips", 0)
        if self.probe_deg <= -SIGN_FLIP_DEG * (2 ** flips):   # each flip back needs twice the evidence
            model["a"] = -model["a"]
            model["flips"] = flips + 1
            model["probe_wait_until"] = now + SIGN_WAIT_S
            if model["flips"] >= 3:
                model["sign_sure"] = True               # still unsure after 3 flips: keep this one
            self.probe_deg, self.I = 0.0, None
            self.probe.clear()
            return "flipped"
        if self.probe_deg >= SIGN_SURE_DEG:
            model["sign_sure"] = True
            return "sure"
        return None

    def reset(self):
        with self.lock:
            self.target, self.tid, self.I = None, None, None
            self.boost_until = 0.0

    def aim(self, model, off, ft, tid):
        fov = model.get("fov_deg", DEFAULT_FOV)
        lag = model.get("cam_lag_s", DEFAULT_CAM_LAG)
        h = self.yaw.heading_at(float(ft) - lag)
        if h is None:
            last = self.yaw.latest()
            if not last:
                return
            h = last[1]
        b = h + math.degrees(math.atan(max(-1.0, min(1.0, float(off))) * math.tan(math.radians(fov / 2.0))))
        with self.lock:
            if self.target is None or tid != self.tid:
                self.target, self.tid = b, tid
            else:
                self.target += 0.5 * wrap180(b - self.target)

    def hold(self):
        with self.lock:
            if self.target is None:
                last = self.yaw.latest()
                if last:
                    self.target = last[1]

    def bearing(self, model, off, ft):
        """The world direction (gyro heading frame) of a picture offset at the picture's time."""
        fov = model.get("fov_deg", DEFAULT_FOV)
        h = self.yaw.heading_at(float(ft) - model.get("cam_lag_s", DEFAULT_CAM_LAG))
        if h is None:
            last = self.yaw.latest()
            if not last:
                return None
            h = last[1]
        return h + math.degrees(math.atan(max(-1.0, min(1.0, float(off))) * math.tan(math.radians(fov / 2.0))))

    def set_target(self, heading):
        """Steer to this heading (the wall guard's escape turn, the deck hold's upstream)."""
        with self.lock:
            if self.target is None or abs(wrap180(heading - self.target)) > 1.0:
                self.target, self.tid = float(heading), "set"

    def heading(self):
        last = self.yaw.latest()
        return None if not last else last[1]

    def step(self, model, limit, now=None, turn=False):
        """(throttle, fin stick) or None when the gyro is missing. turn=True with limit 0
        (twin): turn on the spot to the target heading, no forward throttle."""
        now = _now() if now is None else now
        last = self.yaw.latest()
        if not last or last[3] > GYRO_STALE_S:
            self.info = {"why": "no gyro from the Pixhawk"}
            return None
        _, h, r, _ = last
        limit = max(0.0, min(HARD_MAX, float(limit)))
        with self.lock:
            if self.target is None:
                self.target = h
            if self.I is None:
                self.I = -model["c"]
            e = wrap180(self.target - (h + r * model["pred_s"]))
            drive = model.get("drive", "fin")
            if limit <= 0.0 and not (turn and drive == "twin"):
                self.boost_until = 0.0
                self.info = {"target": round(self.target % 360, 1), "heading": round(h % 360, 1), "err": round(e, 1),
                             "rate": round(r, 1), "boost": False, "fin": 0.0}
                return 0.0, 0.0
            if drive == "twin":
                boost = False
                thr = limit * float(slow_for_turn(model, e))
            else:
                if self.boost_until and (now >= self.boost_until or abs(e) < model["boost_err"] * 0.5):
                    self.boost_until = 0.0
                    self.cool_until = now + BOOST_COOL_S
                if not self.boost_until and abs(e) > model["boost_err"] and now >= self.cool_until:
                    self.boost_until = now + BOOST_MAX_S
                boost = bool(self.boost_until)
                thr = min(BOOST_X * limit, HARD_MAX) if boost else limit
            a = abs(model["a"])
            u = float(stick_for((model["kp"] * e - model["kd"] * r + self.I) / a, thr, model["p"], drive))
            if abs(e) < 20.0:
                i_max = max(15.0 if model.get("drive", "fin") == "fin" else 50.0, 3.0 * abs(model["c"]))
                self.I = max(-i_max, min(i_max, self.I + model["ki"] * e * DT))
            fin = u if model["a"] > 0 else -u            # the stick that turns the boat the way we want
            sign = self._probe_sign(model, now, fin, thr, r)
            self.info = {"target": round(self.target % 360, 1), "heading": round(h % 360, 1), "err": round(e, 1),
                         "rate": round(r, 1), "boost": boost, "fin": round(fin, 3), "thr": round(thr, 3)}
            if model.get("starter"):
                self.info["starter"] = True
                self.info["fins_reversed"] = model["a"] < 0
                self.info["fin_dir_known"] = bool(model.get("sign_sure"))
        if sign and self.on_sign:
            try:
                self.on_sign(model, sign)
            except Exception:
                pass
        return thr, fin


class PoolBrain:
    """Everything above, for the boat hub: the gyro track, the learning drive, the
    link round trip (MAVLink TIMESYNC), the trained model and the heading pilot."""

    def __init__(self, link, drive=DEFAULT_DRIVE):
        self.link = link
        self.drive = drive if drive in DRIVES else DEFAULT_DRIVE
        self.yaw = YawTrack()
        self.learner = Learner(self.drive)
        self.pilot = HeadingPilot(self.yaw)
        self.pilot.on_sign = self._starter_sign
        self.model = load_model(self.drive)
        self.starter = load_starter(self.drive)
        self.notes = deque(maxlen=20)            # lines for the Boat tab's messages (the hub forwards them)
        self.rtts = deque(maxlen=30)
        self._pending = {}
        self.training = False
        self.last_train = None                   # the last Train result (ok or why not)
        threading.Thread(target=self._ping, daemon=True, name="captain-timesync").start()
        threading.Thread(target=self._saver, daemon=True, name="captain-saver").start()

    # --- the link's round trip
    def _ping(self):
        while True:
            time.sleep(2.0)
            try:
                if not self.link.fc_connected:
                    continue
                ts1 = time.time_ns()
                self._pending[ts1] = time.time()
                for k in [k for k, v in self._pending.items() if time.time() - v > 5]:
                    self._pending.pop(k, None)
                self.link._send(lambda m, ts=ts1: m.mav.timesync_send(0, ts))
            except Exception:
                pass

    def on_timesync(self, tc1, ts1):
        if not tc1:
            return
        t0 = self._pending.pop(ts1, None)
        if t0 is not None:
            self.rtts.append(time.time() - t0)

    def rtt(self):
        if not self.rtts:
            return None
        return float(np.median(list(self.rtts)))

    def _saver(self):
        while True:
            time.sleep(10)
            try:
                self.learner.save()
            except Exception:
                pass

    # --- driving
    def drive_model(self):
        """The trained model, or (not trained yet) the starter settings."""
        return self.model or self.starter

    def _learn_basics(self, samples, fit_pct):
        """The full model didn't fit: learn the fin direction and turn strength for the
        starter settings from the hard turns, so the captain still steers the right way."""
        d = stick_direction(samples, self.drive)
        why = (f"Your drive was too bumpy for the full model ({fit_pct:.0f} % fit: the motor cutting in and out, "
               "the pool walls, or the boat turned by hand).")
        if d is None or not d["sure"]:
            got = "" if d is None else (f" Only {d['agree']} of {d['votes']} hard turns went one way"
                                         f" ({d['right']} right, {d['left']} left).")
            return {"ok": False, "message": why + got + " Drive 3 or more hard turns each way (stick full over, "
                    "throttle 35-50 %, 2 s each) with the motor running, then Train again. The captain still "
                    "drives on its starter settings."}
        self.starter = starter_for(self.drive)
        self.starter["a"] = d["a_abs"] if d["normal"] else -d["a_abs"]
        self.starter["sign_sure"] = True
        self.pilot.reset()
        self._save_starter(self.starter, "your drive")
        way = "the NORMAL way (stick right = boat turns right)" if d["normal"] else "REVERSED (stick right = boat turns left)"
        what = "the fins work" if self.drive == "fin" else "the two motors steer"
        return {"ok": True, "basic": True, "message": (
            why + f" Learned the basics instead: {d['agree']} of {d['votes']} hard turns show {what} {way}, "
            f"and how hard it turns. The captain now steers with that (starter settings). For the full model: "
            "drive smooth turns with the motor running and don't touch the boat while learning.")}

    def _save_starter(self, model, source):
        try:
            os.makedirs(DIR, exist_ok=True)
            with open(_files(self.drive)[2], "w", encoding="utf-8") as f:
                json.dump({"fins_reversed": model["a"] < 0, "sure": bool(model.get("sign_sure")),
                           "a_abs": round(abs(float(model["a"])), 1), "from": source,
                           "at": time.strftime("%Y-%m-%d %H:%M")}, f)
        except OSError:
            pass

    def _starter_sign(self, model, what):
        if what == "flipped":
            how = "reversed" if model["a"] < 0 else "the normal way"
            what = "the fins work" if self.drive == "fin" else "the motors steer (left/right swapped?)"
            self.notes.append((f"The boat turned the wrong way: {what} {how}, so the captain "
                               "flipped its steering", "warn"))
        else:
            self.notes.append(("Captain checked the steering direction on the water: steering is right", "ok"))
        self._save_starter(model, "on the water")

    # --- learning
    def record(self, rc, rcp, armed, steer_reverse=False):
        """Called 20x a second while the pilot drives (CH6 UP)."""
        if not self.learner.on or not armed or not rc:
            return
        last = self.yaw.latest()
        if not last or last[3] > GYRO_STALE_S or time.time() - rc["t"] > 0.5:
            return
        ch1, ch3 = rc["ch"][0], rc["ch"][2]
        if ch1 <= 0 or ch3 <= 0:
            return
        mid = float(rcp.get("RC1_TRIM") or 1500)
        hi, lo = float(rcp.get("RC1_MAX") or 2000), float(rcp.get("RC1_MIN") or 1000)
        fin = (ch1 - mid) / max(1.0, hi - mid) if ch1 >= mid else (ch1 - mid) / max(1.0, mid - lo)
        t3, m3 = float(rcp.get("RC3_TRIM") or 1000), float(rcp.get("RC3_MAX") or 2000)
        thr = (ch3 - t3) / max(1.0, m3 - t3)
        t, h, r, _ = last
        self.learner.sample(t, fin, thr, r, h)

    def learn_status(self, who=None):
        cov = self.learner.coverage()
        recording = self.learner.on and time.time() - self.learner.recording_t < 1.0
        rtt = self.rtt()
        return {"success": True, "on": self.learner.on, "recording": recording, "who": who,
                "coverage": cov, "training": self.training, "trained": self.model is not None,
                "model": self.model_summary(), "last_train": self.last_train,
                "link_rtt_s": round(rtt, 3) if rtt is not None else None,
                "gyro": self.yaw.latest() is not None and self.yaw.latest()[3] < GYRO_STALE_S}

    def model_summary(self):
        m = self.model
        if not m:
            return None
        return {k: m.get(k) for k in ("created", "fit_pct", "delay_s", "link_rtt_s", "fov_deg", "cam_lag_s",
                                      "camera_learned", "camera_note", "turn_rates", "trim", "turn40_s", "react_s",
                                      "turn40_over_deg", "learned_s", "fins_reversed")}

    def train_now(self, force=False):
        samples, seen = self.learner.data()
        cov = self.learner.coverage()
        if not cov["ready"] and not force:
            short = [f"{i['label']} {i['have_s']:.0f}/{i['need_s']} s" for i in cov["items"] if not i["done"]]
            self.last_train = {"ok": False, "message": "Drive more first: " + ", ".join(short)}
            return self.last_train
        self.training = True
        try:
            fit = fit_yaw(samples, self.drive)
            if fit["fit_pct"] < MIN_FIT_PCT:
                self.last_train = self._learn_basics(samples, fit["fit_pct"])
                return self.last_train
            cam, cam_note = fit_camera(seen, samples)
            rtt = self.rtt()
            rtt = 0.25 if rtt is None else min(1.5, rtt)
            model = dict(fit)
            model["drive"] = self.drive
            model["fov_deg"] = cam["fov_deg"] if cam else DEFAULT_FOV
            model["cam_lag_s"] = cam["cam_lag_s"] if cam else DEFAULT_CAM_LAG
            model["camera_learned"] = bool(cam)
            model["camera_note"] = cam_note
            model["link_rtt_s"] = round(rtt, 3)
            gains = train(model, rtt)
            model.update(gains)
            a, p, b, c = abs(fit["a"]), fit["p"], fit["b"], fit["c"]
            model["turn_rates"] = {f"{int(x * 100)}": round(a * float(abs(yaw_drive(1.0, x, p, self.drive))) / b, 1)
                                   for x in (0.0, 0.2, 0.3, 0.45, 0.6)}
            model["trim"] = {f"{int(x * 100)}": round(float(stick_for(-c / fit["a"], x, p, self.drive)), 3) for x in (0.2, 0.3, 0.45)}
            model["fins_reversed"] = fit["a"] < 0
            model["learned_s"] = cov["recorded_s"]
            model["react_s"] = round(fit["delay_s"] + DT, 2)        # the boat starts turning this long after the stick
            model["created"] = time.strftime("%Y-%m-%d %H:%M")
            for k in ("a", "b", "c", "delay_s", "fit_pct"):
                model[k] = round(float(model[k]), 4)
            os.makedirs(DIR, exist_ok=True)
            with open(_files(self.drive)[1], "w", encoding="utf-8") as f:
                json.dump(model, f, indent=1)
            self.model = model
            self.pilot.reset()
            r30 = model["turn_rates"]["30"]
            self.last_train = {"ok": True, "message": (
                f"Trained: the turning fits {model['fit_pct']:.0f} %. At 30 % throttle it turns up to {r30:.0f}°/s "
                f"and reacts {model['react_s'] + rtt:.2f} s after a command (link included). A 40° turn settles in "
                f"{model['turn40_s'] if model['turn40_s'] is not None else '>10'} s.")}
            return self.last_train
        except ValueError as e:
            self.last_train = {"ok": False, "message": str(e)}
            return self.last_train
        finally:
            self.training = False

    def forget(self):
        where = self.learner.forget()
        self.model = None
        self.pilot.reset()
        self.last_train = None
        return where


def load_starter(drive="fin"):
    """The starter settings, with the steering direction found on an earlier run."""
    m = starter_for(drive)
    try:
        with open(_files(drive)[2], encoding="utf-8") as f:
            s = json.load(f)
        if s.get("a_abs"):
            lo, hi = A_RANGE[drive]
            m["a"] = float(min(hi, max(lo, float(s["a_abs"]))))
        if s.get("fins_reversed"):
            m["a"] = -m["a"]
        if s.get("sure"):
            m["sign_sure"] = True
    except (OSError, ValueError, AttributeError):
        pass
    return m


def load_model(drive="fin"):
    try:
        with open(_files(drive)[1], encoding="utf-8") as f:
            m = json.load(f)
        need = ("a", "b", "c", "p", "delay_s", "kp", "kd", "ki", "pred_s", "boost_err")
        if not all(k in m for k in need) or m.get("drive", "fin") != drive:
            return None
        return m
    except (OSError, ValueError):
        return None
