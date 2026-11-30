"""Pool pilot (2026-12-11): a plain, rule-based captain for the 10 x 6 ft pool demo.

The demo: 1-4 bottles in front of the boat (straight ahead, front-left, front-right). The boat
starts on the start mark facing down the pool, drives to each bottle, scoops it, tips it into
the bin, and stops when none are left. That's it - no learning, nothing random, the same
every time.

It uses exactly what the hub's AI captain knows (rl_captain.py) - no GPS indoors:
  pose     dead reckoning from the start spot (x down the pool, y across, heading), speed
  turn     the Pixhawk gyro (rad/s, + = turning right)
  plastic  the bottle map built from the camera AI (pool frame, metres)
  scoop    where the scoop is believed to be (-1 tipped .. 0 up .. 1 down) and what's on it
  guard    the hub's wall guard has the boat (it then drives; this pilot just waits)

and answers like the AI captain: throttle 0..1, steer -1..1 (the Pixhawk's skid mix:
left = throttle + steer, right = throttle - steer; throttle 0 + steer = turn on one motor),
scoop 0 = down, 1 = up, 2 = tip into the bin.

The pool is small for this boat: 0.41 of the motor cap already makes 0.7 m/s and water drag
hardly slows it, so it drives on SPEED (0.3 m/s, 0.2 near a bottle), turns gently, and keeps
a lowered scoop (0.82 m ahead of the centre, 0.74 m wide) off the walls.

Shared by the hub (rl_captain.py, pool mode "pilot"), the training sim's test
(captain-rl/pool_script_test.py) and the captain game (captain-rl/sandbox_twin.py).
"""
import math

LOWER, HOLD, TIP = 0, 1, 2
POOL_L, POOL_W = 3.05, 1.83
# body-frame points (x forward, y right, from the centre) - as captain-rl/pool_sim._footprint
HULL_PTS = ((0.30, 0.20), (0.30, -0.20), (-0.30, 0.20), (-0.30, -0.20))


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


class PoolScript:
    # tuned on captain-rl's twin pool sim (pool_script_test.py)
    P = dict(v_far=0.30, v_near=0.18, near_m=0.6, thr_per_v=0.55, k_v=0.8, thr_min=0.08, thr_max=0.55,
             k_turn=1.0, k_rate=0.6, steer_max=0.45, pivot_deg=35.0, pivot_steer=0.45, turn_r_in=0.35,
             lower_m=1.6, lower_deg=25.0, keep_deg=45.0, zone_x=1.15, pass_x=0.30,
             lead0=0.0, lead_k=0.0, arc_r0=0.25, arc_k=0.55, react_s=0.4, free0=0.45, free_k=1.0, slow_k=0.5, arc_max_deg=150.0, escape_margin=-9.0, escape_clear=0.15,
             escape_done_deg=50.0, escape_steer=1.0,
             look_wait_s=1.0, look_s=8.0, done_s=2.0, recheck_s=8.0, recheck_steer=0.3, tip_s=3.0)

    def __init__(self, **over):
        self.P = dict(self.P, **over)
        self.reset()

    def reset(self):
        self.target = None          # (x, y) it is going for
        self.ignore = []            # [(x, y, until_t)]: just passed / caught there
        self.tip_until = 0.0
        self.last_seen_t = None
        self.started_t = None
        self.got_any = False
        self._u = 0.0
        self.escape = 0             # turning away from a wall: +1 right / -1 left
        self.phase = "start"

    # ------------------------------------------------------------------
    def step(self, t, pos, psi, r, bottles, ramp, ramp_load, guard=False, pool=(POOL_L, POOL_W), u=0.0):
        """-> (throttle 0..1, steer -1..1, scoop LOWER/HOLD/TIP, phase)"""
        P = self.P
        if self.started_t is None:
            self.started_t = t
        if ramp_load > 0:
            self.got_any = True
        if guard:                                   # the hub's wall guard drives: wait, scoop up
            self.target = None
            self.escape = 0
            self.phase = "wall guard"
            return 0.0, 0.0, HOLD, self.phase
        c, s = math.cos(psi), math.sin(psi)
        hx, hy = pool[0] / 2, pool[1] / 2
        self._u = u

        # ---- tipping: something on the scoop and nothing right in front to add to it
        if ramp_load > 0 and t >= self.tip_until and not self._close_ahead(pos, c, s, bottles):
            self.tip_until = t + P["tip_s"]
        if ramp_load == 0 and ramp < -0.9:
            self.tip_until = min(self.tip_until, t)          # emptied
        tipping = t < self.tip_until

        thr, steer, scoop, phase = self._drive(t, pos, psi, c, s, r, u, bottles, ramp, hx, hy)
        if tipping:
            scoop, thr = TIP, 0.0
            phase = "tipping into the bin"

        # ---- the walls. With forward-only motors the boat can't stop or spin on the spot: the
        # tightest turn is one motor on, an arc of ~0.4 m radius, and it coasts for ~2 s. So keep
        # an escape: after the reaction time there must still be a turn (left or right) whose arc
        # keeps the hull - and the scoop as it is now - off every wall. Turn the moment that's
        # about to be lost.
        fut = (pos[0] + max(0.0, u) * P["react_s"] * c, pos[1] + max(0.0, u) * P["react_s"] * s)   # one control tick late
        pts = HULL_PTS + self._scoop_pts(ramp)
        if self.escape:
            g = self._arc_gap(pos, psi, self.escape, pts, hx, hy)
            done = abs(_wrap(math.atan2(-pos[1], -pos[0]) - psi)) < math.radians(P["escape_done_deg"])
            if done or g > P["escape_clear"]:
                self.escape = 0
        if not self.escape:
            best = max((self._arc_gap(fut, psi, d, pts, hx, hy), d) for d in (1, -1))
            if best[0] < P["escape_margin"]:
                # take the better of the two arcs from where the boat is now
                self.escape = max((self._arc_gap(pos, psi, d, pts, hx, hy), d) for d in (1, -1))[1]
        if self.escape:
            thr, steer = 0.0, self.escape * P["escape_steer"]
            if scoop == LOWER:
                scoop = HOLD
            phase = "near the wall: turning away"
        elif scoop == LOWER and ramp < 0.5:
            # lowering: only if the fully lowered scoop would still leave an escape
            full = HULL_PTS + self._scoop_pts(1.0)
            if max(self._arc_gap(fut, psi, d, full, hx, hy) for d in (1, -1)) < P["escape_margin"]:
                scoop = HOLD
                phase = "near the wall: scoop up"
        self.phase = phase
        return thr, steer, scoop, phase

    def _arc_gap(self, pos, psi, d, pts, hx, hy):
        """Smallest wall gap of the given body points if the boat starts turning one way now
        (d=+1 right / -1 left, one motor), until the bow points into the pool. Measured on the
        sim: the motor and the yaw take time to build, so it first carries on ~straight
        (0.25 m + 0.5 s x speed), then turns on an arc of 0.3 m + 0.3 s x speed."""
        P = self.P
        u = max(0.0, self._u)
        lead = P["lead0"] + P["lead_k"] * u
        R, step = P["arc_r0"] + P["arc_k"] * u, math.radians(15)
        x, y, h = pos[0], pos[1], psi
        c, s = math.cos(h), math.sin(h)
        g = self._gap((x, y), c, s, pts, hx, hy)
        for k in (1, 2, 3):
            g = min(g, self._gap((x + lead * k / 3 * c, y + lead * k / 3 * s), c, s, pts, hx, hy))
        x, y = x + lead * c, y + lead * s
        for _ in range(int(math.radians(P["arc_max_deg"]) / step)):
            x += R * step * math.cos(h + d * step / 2)
            y += R * step * math.sin(h + d * step / 2)
            h += d * step
            g = min(g, self._gap((x, y), math.cos(h), math.sin(h), pts, hx, hy))
            if abs(_wrap(math.atan2(-y, -x) - h)) < math.radians(P["escape_done_deg"]):
                break
        return g

    @staticmethod
    def _scoop_pts(ramp):
        low = max(0.0, min(1.0, ramp))
        if low <= 0.02:
            return ()
        lx, wy = 0.30 + 0.52 * low, 0.21 + 0.16 * low
        return ((lx, 0.0), (lx, wy), (lx, -wy))

    # ------------------------------------------------------------------
    def _drive(self, t, pos, psi, c, s, r, u, bottles, ramp, hx, hy):
        P = self.P
        # choose the bottle: the nearest, favouring the ones already in front
        self.ignore = [g for g in self.ignore if g[2] > t]
        best, bcost = None, 1e9
        for (bx, by) in bottles:
            if any(math.hypot(bx - g[0], by - g[1]) < 0.25 for g in self.ignore):
                continue
            fx, fy = self._body(bx, by, pos, c, s)
            cost = math.hypot(fx, fy) + 0.6 * abs(math.atan2(fy, fx))
            if self.target and math.hypot(bx - self.target[0], by - self.target[1]) < 0.3:
                cost -= 0.4                                  # keep going for the one it chose
            if cost < bcost:
                best, bcost = (bx, by), cost
        if best is not None:
            self.last_seen_t = t
        self.target = best

        if best is None:
            idle = t - (self.last_seen_t if self.last_seen_t is not None else self.started_t)
            if self.got_any and idle > P["done_s"] + P["recheck_s"]:
                return 0.0, 0.0, HOLD, "done: pool clean"
            if self.got_any and idle > P["done_s"]:
                # one slow look round before calling it clean (the camera only sees ahead)
                return 0.0, P["recheck_steer"], HOLD, "checking for more"
            if self.got_any:
                return 0.0, 0.0, HOLD, "checking for more"
            if t - self.started_t < P["look_wait_s"]:
                return 0.0, 0.0, HOLD, "looking for plastic"      # the camera's first pictures
            if t - self.started_t < P["look_s"]:
                return 0.0, P["pivot_steer"], HOLD, "looking for plastic"   # turn slowly, look
            return 0.0, 0.0, HOLD, "nothing seen"

        fx, fy = self._body(best[0], best[1], pos, c, s)
        d, e = math.hypot(fx, fy), math.atan2(fy, fx)
        if fx < P["pass_x"] and abs(fy) < 0.3:               # under the bow / passed: done with it
            self.ignore.append((best[0], best[1], t + 4.0))
            self.target = None
            return self._thr(P["v_near"], u), 0.0, LOWER if ramp > 0.5 else HOLD, "got it"
        # keep off the walls all the time (a turn needs ~0.5 m+ of water ahead): head for the bottle
        # only if there's room ahead on that heading, else the nearest heading that has it
        need = P["free0"] + P["free_k"] * max(0.0, u)
        lip = 0.30 + 0.52 * max(0.0, min(1.0, ramp))
        e_safe = e
        if self._free(pos, psi + e, lip, hx, hy) < need:
            for k in range(1, 19):
                for sgn in ((1, -1) if e >= 0 else (-1, 1)):
                    h = e + sgn * math.radians(10 * k)
                    if self._free(pos, psi + h, lip, hx, hy) >= need:
                        e_safe = h
                        break
                if e_safe != e:
                    break
        walled = e_safe != e
        e = _wrap(e_safe)
        if abs(e) > math.radians(P["pivot_deg"]):
            # the boat can't spin on the spot: a bottle inside its tightest turning circle can't be
            # reached by turning - go straight on a little first
            R, side = P["turn_r_in"], (1.0 if fy >= 0 else -1.0)
            if fx * fx + (fy - side * R) ** 2 < R * R:
                return self._thr(P["v_near"], u), 0.0, HOLD, "making room to turn"
            return 0.0, math.copysign(P["pivot_steer"], e), HOLD, "turning to the bottle"
        v = P["v_near"] + (P["v_far"] - P["v_near"]) * min(1.0, max(0.0, (d - P["lower_m"]) / P["near_m"]))
        # slow down as the water ahead runs out (it coasts ~2 s)
        v = min(v, max(0.0, P["slow_k"] * (self._free(pos, psi, lip, hx, hy) - P["free0"])))
        thr = self._thr(v * max(0.4, math.cos(e)), u)
        if walled:
            return thr, self._steer(e, r), HOLD, "keeping off the wall"
        steer = self._steer(e, r)
        # the scoop must be fully down BEFORE the bottle is within ~1 m of the boat's centre, or the
        # bow wave / raised scoop pushes it aside: lower it early, and coast if it's still coming down
        if d < P["lower_m"] and abs(e) < math.radians(P["lower_deg"] if ramp < 0.5 else P["keep_deg"]):
            if ramp < 0.85 and fx < P["zone_x"] and abs(fy) < 0.45:
                thr = 0.0
            return thr, steer, LOWER, "scoop down: collecting"
        return thr, steer, HOLD, "driving to the bottle"

    def _thr(self, v_des, u):
        P = self.P
        thr = P["thr_per_v"] * v_des + P["k_v"] * (v_des - u)
        if thr <= 0:
            return 0.0
        return max(P["thr_min"], min(P["thr_max"], thr))

    def _steer(self, e, r):
        P = self.P
        return max(-P["steer_max"], min(P["steer_max"], P["k_turn"] * e - P["k_rate"] * r))

    @staticmethod
    def _body(x, y, pos, c, s):
        dx, dy = x - pos[0], y - pos[1]
        return dx * c + dy * s, -dx * s + dy * c

    @staticmethod
    def _free(pos, h, lip, hx, hy):
        """Open water ahead (m) if the boat pointed at heading h: from its bow / lowered scoop lip
        and the two front corners, straight on to the walls."""
        c, s = math.cos(h), math.sin(h)
        best = 9.0
        for bx, by in ((lip, 0.0), (0.30, 0.22), (0.30, -0.22)):
            x, y = pos[0] + bx * c - by * s, pos[1] + bx * s + by * c
            tx = (hx - x) / c if c > 1e-6 else ((-hx - x) / c if c < -1e-6 else 9.0)
            ty = (hy - y) / s if s > 1e-6 else ((-hy - y) / s if s < -1e-6 else 9.0)
            best = min(best, tx, ty)
        return best

    @staticmethod
    def _gap(pos, c, s, pts, hx, hy):
        g = 9.0
        for bx, by in pts:
            x, y = pos[0] + bx * c - by * s, pos[1] + bx * s + by * c
            g = min(g, hx - abs(x), hy - abs(y))
        return g

    def _close_ahead(self, pos, c, s, bottles):
        for (bx, by) in bottles:
            fx, fy = self._body(bx, by, pos, c, s)
            if 0.2 < fx < 0.8 and abs(fy) < 0.2:
                return True
        return False
