"""Hub-side safety around the captain (2026-12-10). Both run inside the boat hub's 20 Hz
drive loop and OVERRIDE what the app's captain asks while they act.

WallGuard - the pool loop the user saw: the boat reaches the end of the pool with the scoop
    down, the scoop jams on the wall, and the captain keeps pushing into it, again and again.
    The forward-only ESCs can't reverse out, so the guard:
      1. notices it: a bump on the Pixhawk's accelerometer (RAW_IMU) - the hull LOSING speed
         fast (the deceleration added up over ~0.1 s = the speed lost; a wave slap is a short
         spike that loses almost none) - or pushing with no progress (the plastic's box in the
         picture doesn't move / come closer) while the motors run. (Not GPS speed: pushing
         upstream in a river the boat can stand still over the ground and be fine.)
      2. ESCAPES: scoop UP at once (no waiting for its travel), motors off for a moment,
         turn ON THE SPOT away from the wall (one motor), drive clear for a moment;
      3. skips that bottle's direction for AVOID_S (it is at the wall: the scoop can't get
         it there - the boat would just jam again);
      4. three escapes inside a minute = it is stuck for real: it STOPS (scoop up, motors
         off) and says so, until the captain is started again. No endless loop.

DeckHold - the drone takes off from / lands on the boat: scoop up, stop chasing plastic and
    keep the boat still. With GPS velocity (a river): point the bow upstream into the drift
    and push just enough to cancel it. Without a drift (a pool, still water): motors off.

All the numbers are tuned in captain_sim.py (`--train`) and kept in TUNED below.
"""
import math
import time
from collections import deque


def wrap180(d):
    return (d + 180.0) % 360.0 - 180.0


# Tuned by captain_sim.py --train (pool + river, with and without the drone). Defaults first.
TUNED = {
    "bump_dv": 0.12,        # forward speed lost within bump_win_s (m/s) that counts as hitting something
    "bump_any_dv": 0.18,    # any horizontal speed change this big in that time counts too
    "bump_win_s": 0.12,
    "kick_ignore_s": 0.8,   # the motor start kick shakes the boat: no bump this soon after starting
    "stuck_s": 2.2,         # pushing this long with no progress = stuck
    "turn_steer": 0.25,     # stuck turning: steering at least this hard ...
    "turn_rate": 4.0,       # ... while turning slower than this (deg/s)
    "progress": 0.025,      # the box's bottom edge must move at least this much (picture fraction)
    "close_bottom": 0.35,   # ... only judged when the plastic is this close (bottom edge this low)
    "stop_s": 0.7,          # escape: motors off this long (the scoop starts up at once)
    "turn_deg": 140.0,      # escape: turn this far away on the spot
    "turn_max_s": 3.0,
    "away_s": 1.2,          # escape: then drive clear this long
    "avoid_s": 25.0,        # skip plastic in that direction this long
    "avoid_deg": 30.0,
    "trip_n": 3,            # this many escapes ...
    "trip_window_s": 60.0,  # ... in this long = stop for good
}


class WallGuard:
    def __init__(self, **over):
        self.P = dict(TUNED, **over)
        self.imu = deque(maxlen=120)          # (t, ax mg, ay mg)
        self.aims = deque(maxlen=200)         # (t, bottom, off)
        self.gps = deque(maxlen=60)           # (t, speed m/s)
        self.steers = deque(maxlen=120)       # (t, steer sent, turn rate)
        self.escapes = deque()
        self.avoid = []                       # [(bearing, until)]
        self.reset()

    def reset(self):
        """A fresh start (the captain started again): forget the stuck count and the skips."""
        self.state = "idle"
        self.since = 0.0
        self.target = None
        self.turn_dir = 1.0
        self.drive_since = None
        self.last_drive = 0.0
        self.tripped = False
        self.why = ""
        self.last_aim_bearing = None
        self.last_aim_t = 0.0
        self.last_avoided_t = 0.0
        self.escapes.clear()
        self.avoid = []
        self.events = []                      # (level, text) for the Boat tab, taken by the hub
        self.count = 0

    # --- sensors
    def feed_imu(self, t, ax_mg, ay_mg):
        self.imu.append((float(t), float(ax_mg), float(ay_mg)))

    def feed_gps_speed(self, t, speed):
        self.gps.append((float(t), float(speed)))

    def note_aim(self, t, bottom, off, bearing):
        if bottom is not None:
            try:
                self.aims.append((float(t), float(bottom), float(off)))
            except (TypeError, ValueError):
                pass
        if bearing is not None:
            self.last_aim_bearing, self.last_aim_t = float(bearing), float(t)

    # --- the bottles it skips
    def avoided(self, bearing, now):
        if bearing is None:
            return False
        self.avoid = [(b, u) for b, u in self.avoid if u > now]
        hit = any(abs(wrap180(bearing - b)) < self.P["avoid_deg"] for b, u in self.avoid)
        if hit:
            self.last_avoided_t = now
        return hit

    def blocking(self, now):
        """The captain is still going for a skipped bottle (its last aim was skipped)."""
        return now - self.last_avoided_t < 1.0

    # --- detection
    def _bump(self, now):
        P = self.P
        if self.drive_since is None and now - self.last_drive > 1.0:
            return None                       # not moving: a bump is a hand / a wave, not a wall
        if self.drive_since is not None and now - self.drive_since < P["kick_ignore_s"]:
            return None
        recent = [s for s in self.imu if now - s[0] <= 0.3]
        if len(recent) < 2:
            return None
        base = [s for s in self.imu if now - s[0] > 0.3]
        if len(base) >= 5:
            mx = sorted(s[1] for s in base)[len(base) // 2]
            my = sorted(s[2] for s in base)[len(base) // 2]
        else:
            mx = my = 0.0
        g = 9.81 / 1000.0
        # speed change over every window of bump_win_s in the last 0.3 s (milli-g x time -> m/s)
        for i in range(1, len(recent)):
            dvx = dvy = 0.0
            for j in range(i, 0, -1):
                t1, ax, ay = recent[j]
                t0 = recent[j - 1][0]
                if recent[i][0] - t0 > P["bump_win_s"]:
                    break
                dt = max(0.0, min(0.06, t1 - t0))
                dvx += (ax - mx) * g * dt
                dvy += (ay - my) * g * dt
            # speeding up (the motors starting) is not a bump: only lost speed or a sideways shove
            if -dvx > P["bump_dv"] or math.hypot(min(dvx, 0.0), dvy) > P["bump_any_dv"]:
                return dvy * 1000.0                      # + = pushed to the right
        return None

    def _stuck(self, now, rate):
        P = self.P
        if self.drive_since is None or now - self.drive_since < P["stuck_s"]:
            return None
        # turning hard (one motor much stronger) but the boat doesn't turn: its nose is on a wall
        st = [s for s in self.steers if now - s[0] <= P["stuck_s"]]
        if len(st) >= 10 and st[0][0] <= now - P["stuck_s"] + 0.3 and all(abs(s[1]) > P["turn_steer"] for s in st) \
                and max(abs(s[2]) for s in st[-10:]) < P["turn_rate"]:
            return "trying to turn but the boat isn't turning (nose on a wall?)"
        w = [a for a in self.aims if now - a[0] <= P["stuck_s"]]
        if len(w) >= 4 and now - w[-1][0] < 0.8:
            bots = [a[1] for a in w]
            offs = [a[2] for a in w]
            if (sum(bots) / len(bots) > P["close_bottom"] and max(bots) - min(bots) < P["progress"]
                    and max(offs) - min(offs) < 0.06 and abs(rate or 0.0) < 6.0):
                return "pushing but the plastic in the picture isn't getting closer"
        return None

    # --- the drive loop
    def step(self, now, thr_cmd, heading, rate=0.0, steer=0.0):
        """Every drive tick. thr_cmd = what the captain asks (0..1). Returns None (the
        captain drives) or an override {mode: stop | turn | go, heading, why}."""
        P = self.P
        driving = thr_cmd > 0.005
        if driving:
            if self.drive_since is None:
                self.drive_since = now
            self.last_drive = now
            self.steers.append((now, float(steer or 0.0), float(rate or 0.0)))
        else:
            self.drive_since = None
            self.steers.clear()
        if self.tripped:
            return {"mode": "stop", "why": self.why}
        if self.state == "idle":
            side = self._bump(now)
            why = None
            if side is not None:
                why = "hit something (wall?)"
                if abs(side) > 60:                             # side = sideways speed change, mm/s
                    self.turn_dir = -1.0 if side > 0 else 1.0   # hit on the right: turn left
                else:
                    self.turn_dir = -self.turn_dir
            else:
                why = self._stuck(now, rate)
                if why:
                    self.turn_dir = -self.turn_dir
            if not why:
                return None
            return self._start(now, heading, why)
        if self.state == "stop":
            if now - self.since >= P["stop_s"]:
                self.state, self.since = "turn", now
            return {"mode": "stop", "why": self.why}
        if self.state == "turn":
            if heading is None or abs(wrap180(self.target - heading)) < 20.0 or now - self.since > P["turn_max_s"]:
                self.state, self.since = "away", now
            else:
                return {"mode": "turn", "heading": self.target, "why": self.why}
        if self.state == "away":
            if now - self.since >= P["away_s"]:
                self.state = "idle"
                self.drive_since = now if driving else None   # a fresh push: no bump from the old one
                self.imu.clear()
                self.aims.clear()
                self.steers.clear()
                self.gps.clear()
                return None
            return {"mode": "go", "heading": self.target, "why": self.why}
        return None

    def _start(self, now, heading, why):
        P = self.P
        self.count += 1
        self.escapes.append(now)
        while self.escapes and now - self.escapes[0] > P["trip_window_s"]:
            self.escapes.popleft()
        bearing = self.last_aim_bearing if now - self.last_aim_t < 2.0 else heading
        if bearing is not None:
            self.avoid.append((bearing, now + P["avoid_s"]))
        if len(self.escapes) >= P["trip_n"]:
            self.tripped = True
            self.why = (f"stuck {len(self.escapes)} times in a minute ({why}): stopped with the scoop up. "
                        "Move the boat (or that bottle) away from the wall, then press Start again")
            self.events.append(("warn", "Captain STOPPED: " + self.why))
            return {"mode": "stop", "why": self.why}
        self.why = f"{why}: scoop up, turning away"
        self.state, self.since = "stop", now
        self.target = (heading or 0.0) + self.turn_dir * P["turn_deg"]
        self.events.append(("warn", f"Captain: {why} - scoop up at once, motors off, turning "
                                    f"{'right' if self.turn_dir > 0 else 'left'} {P['turn_deg']:.0f}° away"))
        return {"mode": "stop", "why": self.why}

    def status(self, now=None):
        now = time.time() if now is None else now
        return {"state": "tripped" if self.tripped else self.state, "why": self.why if self.state != "idle" or self.tripped else "",
                "active": self.tripped or self.state != "idle", "escapes_min": len(self.escapes),
                "skipping": len([1 for b, u in self.avoid if u > now]), "avoid": self.blocking(now)}


class DeckHold:
    """Hold the boat still while the drone takes off / lands on it."""

    KP, KI = 0.5, 0.25           # throttle per m/s of drift (P), and its integral
    DRIFT_MPS = 0.2              # less drift than this (smoothed): nothing to hold against
    MAX_THR = 0.4

    def __init__(self):
        self.until = 0.0
        self.why = ""
        self.reset_ctl()

    def reset_ctl(self):
        self.v = None                 # smoothed ground velocity (north, east) m/s
        self.up = None                # the upstream bearing (true north degrees)
        self.I = 0.0
        self.t = None

    def set(self, on, secs=60.0, why="", now=None):
        now = time.time() if now is None else now
        if on:
            if not self.active(now):
                self.reset_ctl()
            self.until = now + max(5.0, min(600.0, float(secs)))
            self.why = why or "drone on the deck"
        else:
            self.until = 0.0
            self.reset_ctl()

    def active(self, now=None):
        return (time.time() if now is None else now) < self.until

    def step(self, now, gps, compass, heading_rel, limit):
        """gps = (v_north, v_east, t) or None; compass = true heading deg or None;
        heading_rel = the gyro heading the pilot steers in. Returns an override."""
        why = f"holding still: {self.why}"
        dt = 0.05 if self.t is None else max(0.0, min(0.5, now - self.t))
        self.t = now
        if gps is None or compass is None or heading_rel is None or now - gps[2] > 1.5:
            return {"mode": "stop", "why": why}
        vn, ve = float(gps[0]), float(gps[1])
        k = 1.0 - math.exp(-dt / 1.5)                   # ~1.5 s smoothing: GPS speed is noisy
        self.v = (vn, ve) if self.v is None else (self.v[0] + k * (vn - self.v[0]), self.v[1] + k * (ve - self.v[1]))
        sp = math.hypot(*self.v)
        if sp > self.DRIFT_MPS:
            down = math.degrees(math.atan2(self.v[1], self.v[0]))
            want = down + 180.0
            self.up = want if self.up is None else self.up + 0.08 * wrap180(want - self.up)
        if self.up is None:
            return {"mode": "stop", "why": why}           # no drift: motors off is holding still
        err = wrap180(self.up - compass)
        target = heading_rel + err
        cmax = min(self.MAX_THR, max(0.05, float(limit)))
        if abs(err) > 60.0:
            return {"mode": "turn", "heading": target, "why": why + " (turning into the current)"}
        ch, sh = math.cos(math.radians(compass)), math.sin(math.radians(compass))
        along = self.v[0] * ch + self.v[1] * sh               # + = moving forward over the ground
        self.I = max(0.0, min(cmax, self.I - self.KI * along * dt))
        thr = max(0.0, min(cmax, self.I - self.KP * along))
        return {"mode": "go", "heading": target, "thr": thr, "why": why}

    def status(self, now=None):
        now = time.time() if now is None else now
        on = self.active(now)
        return {"on": on, "why": self.why if on else "", "left_s": round(max(0.0, self.until - now), 1)}
