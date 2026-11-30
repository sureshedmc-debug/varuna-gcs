"""The boat as it is now (2026-12-10), for re-training the existing captain:

  * TWO thrusters under water at the stern (2212 2200 KV, 62 mm props), forward-only 30 A
    ESCs, NO rudder / fins: it turns by running one motor harder (the Pixhawk's skid mix:
    left = throttle + steer, right = throttle - steer). Full steer with no throttle = one
    motor only = it turns on the spot. A motor can't push backwards.
  * The ESCs never get more than THR_CAP of full (a prop in water pulls far more current than
    in air: 40 % keeps a 30 A ESC safe). Below `stall` an ESC doesn't spin its motor.
  * Usually (80 %) the DRONE (1.6 - 2.1 kg) sits on the electronics cover: heavier, slower to
    turn, and its arms / props catch the wind.
  * Outdoors it is a RIVER (55 - 80 m long, bending, 0 - 1 m/s current down it; bottles float
    down, new ones drift in) or a pond.
  * The pool (pool_sim.PoolBoat): the LOWERED SCOOP can JAM on a wall. Jammed, it can't lift
    while the motors push, and pushing on (the "mad" loop) costs a lot; easing off and lifting
    frees it. A lowered scoop with the wall close ahead costs a little: lift it early.

Used by train.py --twin (boat_sim.make_env picks these when VARUNA_TWIN=1).
"""
import math
import os

import numpy as np

import boat_sim as BS
import pool_sim as PS
import river_world as RW
from boat_sim import BOAT, F, RAMP_X, RHO_A, TAU, VecBoat

THR_CAP = 0.4
RIVER_SHARE = 0.75          # outdoor runs that are a river (the rest: ponds)
CURRENT_MAX = 1.0           # m/s, at full difficulty
W_TIP_PARK = 0.01           # pool: per control step with the scoop tipped back and empty (2026-12-11)
POOL_DEMO_SHARE = 0.85      # pool runs laid out like the demo: bottles in front / front-left / front-right
POOL_SPAWN_S = 0.0          # pool: new bottles mid-run every ~N s (0 = off: the demo has none)
POOL_SPAWN_MAX = 5          # ... while fewer than this are in the water

TWIN_NOMINAL = dict(BS.NOMINAL)
TWIN_NOMINAL.update({
    "t_max": (30.0, 0.40),      # N per motor at FULL ESC output, under water (only THR_CAP of it is used)
    "thr_exp": (1.8, 0.15),
    "motor_tau": (0.10, 0.50),
    "latency": (0.15, 0.60),    # laptop hub -> phone -> Pixhawk -> ESC
    "fin_eta": (1e-6, 0.0),     # no fins
    "fin_max": (0.52, 0.0),
    "fin_rate": (7.0, 0.0),
    "l_fin": (0.33, 0.0),
    "y_mot": (0.10, 0.15),      # m, centre line -> each thruster
    "mass": (1.6, 0.15),        # boat alone; the drone is added per run
    "a_cdA_front": (0.05, 0.30),  # nothing tall on the boat any more (+ the drone, per run)
    "a_cdA_side": (0.05, 0.30),
    "x_cp": (0.0, 1.0),
    "batt_min": (20.0, 0.40),
    "stall": (0.05, 0.40),      # ESC output below which the motor doesn't start
})


class TwinMixin:
    """Twin thrusters + the drone. Put first in the class list."""

    def __init__(self, n, **kw):
        kw["nominal"] = TWIN_NOMINAL
        z = lambda *s: np.zeros((n,) + s, F)  # noqa: E731
        self.drone = np.zeros(n, bool)
        self.jam = np.zeros(n, bool)
        self.lip_clear = np.ones(n, F)
        self.jam_new = np.zeros(n, bool)
        self.out_l, self.out_r = z(), z()            # what each ESC is given (0..1 of full)
        self._tt_last = z()
        self._ramp_hold = z()
        super().__init__(n, **kw)
        self.stats["jam"] = z()
        self.stats["jam_push"] = z()

    def reset_envs(self, idx):
        if len(idx) == 0:
            return
        if hasattr(self, "stats") and "jam" not in self.stats:
            n = self.n
            self.stats["jam"] = np.zeros(n, F)
            self.stats["jam_push"] = np.zeros(n, F)
        super().reset_envs(idx)
        rng, k = self.rng, len(idx)
        has = rng.uniform(0, 1, k) < 0.8
        m_b = self.p["mass"][idx].copy()
        m_d = np.where(has, rng.uniform(1.6, 2.1, k), 0.0).astype(F)
        self.p["mass"][idx] = m_b + m_d
        # the drone's mass sits in the middle: the boat gets heavier more than it gets harder to turn
        self.p["iz_k"][idx] *= ((m_b + 0.35 * m_d) / (m_b + m_d)).astype(F)
        self.p["a_cdA_front"][idx] += np.where(has, 0.07, 0.0).astype(F)
        self.p["a_cdA_side"][idx] += np.where(has, 0.09, 0.0).astype(F)
        self.drone[idx] = has
        self.jam[idx] = False
        self.out_l[idx] = 0
        self.out_r[idx] = 0
        self._tt_last[idx] = 0
        self._ramp_hold[idx] = self.ramp[idx]
        self.fin[idx] = 0

    def _physics(self, thr, steer):
        """Skid mix -> two forward-only, capped, lagged ESCs -> two under-water thrusters."""
        self._psi0 = self.psi.copy()
        p, dt, n = self.p, self.dt, self.n
        ar = np.arange(n)
        # a jammed scoop can't lift while the motors push it into the wall
        held = self.jam & (self._tt_last > 1.0)
        self.ramp = np.where(held, np.maximum(self.ramp, self._ramp_hold), self.ramp).astype(F)
        cl = np.clip(thr + steer, 0, 1) * THR_CAP
        cr = np.clip(thr - steer, 0, 1) * THR_CAP
        tt = np.zeros(n, F)
        for _ in range(self.sub):
            self.cmd_buf[ar, self.buf_i % self.LAT_BUF] = np.stack([cl, cr, np.zeros(n, F)], -1)
            j = (self.buf_i - self.lat_steps) % self.LAT_BUF
            cmd = self.cmd_buf[ar, j]
            self.buf_i += 1
            self.out_l, self.out_r = cmd[:, 0], cmd[:, 1]
            kk = np.minimum(1.0, dt / p["motor_tau"])
            on_l = self.out_l >= p["stall"]
            on_r = self.out_r >= p["stall"]
            self.thr_l += (np.where(on_l, self.out_l, 0) - self.thr_l) * kk
            self.thr_r += (np.where(on_r, self.out_r, 0) - self.thr_r) * kk
            batt = 0.82 + 0.18 * self.soc
            tl = p["t_max"] * batt * np.power(np.maximum(self.thr_l, 0), p["thr_exp"])
            tr = p["t_max"] * batt * np.power(np.maximum(self.thr_r, 0), p["thr_exp"])
            tt = tl + tr
            c, s = np.cos(self.psi), np.sin(self.psi)
            cu = self.vel_c[:, 0] * c + self.vel_c[:, 1] * s
            cv = -self.vel_c[:, 0] * s + self.vel_c[:, 1] * c
            ur, vr = self.u - cu, self.v - cv
            g = 1 + self.gust
            wn, we = self.wind[:, 0] * g, self.wind[:, 1] * g
            awu = wn * c + we * s - self.u
            awv = -wn * s + we * c - self.v
            lowered = np.clip(self.ramp, 0, 1)
            vb = vr + RAMP_X * self.r
            f_ramp_y = -lowered * p["ramp_yvv"] * vb * np.abs(vb)
            y_air = 0.5 * RHO_A * p["a_cdA_side"] * awv * np.abs(awv)
            X = (tt - p["xu"] * ur - p["xuu"] * ur * np.abs(ur)
                 - lowered * (p["ramp_xuu"] * (1 + 0.4 * np.minimum(self.weed_load, 3))) * ur * np.abs(ur)
                 + 0.5 * RHO_A * p["a_cdA_front"] * awu * np.abs(awu))
            Y = -p["yv"] * vr - p["yvv"] * vr * np.abs(vr) + f_ramp_y + y_air
            N = ((tl - tr) * p["y_mot"] - p["nr"] * self.r - p["nrr"] * self.r * np.abs(self.r)
                 + RAMP_X * f_ramp_y + p["x_cp"] * y_air + self.wave)
            m = p["mass"]
            mu, mv = m * 1.05, m * 1.25
            iz = p["iz_k"] * m * (BOAT["L"] ** 2 + BOAT["B"] ** 2) / 12 * 1.2
            du = (X + mv * self.v * self.r) / mu
            dv = (Y - mu * self.u * self.r) / mv
            self.u += du * dt
            self.v += dv * dt
            self.r += (N / iz) * dt
            self.pos[:, 0] += (self.u * c - self.v * s) * dt
            self.pos[:, 1] += (self.u * s + self.v * c) * dt
            self.psi = (self.psi + self.r * dt) % TAU
            self.gust += (-self.gust * dt / 3.0) + 0.3 * self.diff * math.sqrt(2 * dt / 3.0) * self.rng.standard_normal(n).astype(F)
            self.wave += (-self.wave * dt / 0.5) + 0.03 * self.diff * math.sqrt(2 * dt / 0.5) * self.rng.standard_normal(n).astype(F)
            self.soc -= dt * (0.02 + (tt / (2 * p["t_max"] * THR_CAP ** 1.8)) ** 1.2) / (p["batt_min"] * 60)
        self._tt_last = tt.astype(F)
        self._ramp_hold = self.ramp.copy()
        return tt


class TwinRiver(TwinMixin, VecBoat):
    """Outdoors: mostly river stretches with 0..1 m/s current, sometimes a pond."""

    def reset_envs(self, idx):
        if len(idx) == 0:
            return
        super().reset_envs(idx)
        for i in np.atleast_1d(idx):
            RW._riv.pop(int(i), None)
        riv = np.atleast_1d(idx)[self.rng.uniform(0, 1, len(idx)) < RIVER_SHARE]
        if len(riv):
            RW.setup(self, riv)
            d = self.diff[riv]
            cs = (0.05 + (CURRENT_MAX - 0.05) * d * self.rng.uniform(0, 1, len(riv)) ** 0.8).astype(F)
            self.vel_c[riv, 0] = np.sign(self.vel_c[riv, 0]) * cs
            self.vel_c[riv, 1] = 0

    def step(self, act, ramp_act):
        out = super().step(act, ramp_act)
        RW.drift(self, self.ctrl_dt)
        return out


class TwinPool(TwinMixin, PS.PoolBoat):
    """The 10 x 6 ft pool with the scoop that can jam on its walls."""

    # THE HUB'S WALL GUARD (boat-hub/captain_guard.py), as on the real boat: a scoop jam or a wall
    # bump -> it takes over: motors off + scoop up at once (GUARD_STOP_S), then it turns on one
    # motor toward the middle of the pool (up to GUARD_TURN_S). The captain can't drive meanwhile
    # and pays for every takeover, so it learns not to cause them: lift the scoop early, keep off
    # the walls. (Learning the escape itself by trial and error is close to impossible: it needs
    # both motors fully off AND "raise" held for half a second.)
    GUARD_STOP_S, GUARD_TURN_S = 0.7, 2.0

    def reset_envs(self, idx):
        if not hasattr(self, "g_stop"):
            self.g_stop = np.zeros(self.n, F)
            self.g_turn = np.zeros(self.n, F)
        super().reset_envs(idx)
        self.g_stop[idx] = 0
        self.g_turn[idx] = 0
        if "guard" not in self.stats:
            self.stats["guard"] = np.zeros(self.n, F)
        self._demo_layout(np.atleast_1d(idx))

    def _demo_layout(self, idx):
        """The demo (2026-12-11): 1-4 bottles in FRONT of the boat, front-left or front-right of it
        (within 55 deg of straight ahead, 0.6 - 2 m away); it drives there, collects them, done.
        Most runs are laid out like that; the rest keep pool_sim's anywhere-in-the-pool layout."""
        rng = self.rng
        demo = idx[rng.uniform(0, 1, len(idx)) < POOL_DEMO_SHARE]
        for i in demo:
            hx, hy = self.pool_lw[i] / 2 - PS.WALL_GAP
            nb = int(rng.integers(1, 5))
            pts = []
            for _ in range(300):
                if len(pts) == nb:
                    break
                d, a = rng.uniform(0.6, 2.0), np.radians(rng.uniform(-55, 55))
                p = self.home[i] + d * np.array([np.cos(a), np.sin(a)], F)
                if abs(p[0]) > hx or abs(p[1]) > hy:
                    continue
                if any(np.linalg.norm(p - q) < 0.15 for q in pts):
                    continue
                pts.append(p)
            if not pts:
                continue
            self.b_alive[i] = False
            self.b_pos[i, :len(pts)] = np.array(pts, F)
            self.b_alive[i, :len(pts)] = True
            self.m_valid[i] = False
        if len(demo):
            self._sense(demo, first=True)
            self.phi[demo] = self._potential(demo)

    def guard_active(self):
        return (self.g_stop > 0) | (self.g_turn > 0)

    # What the captain is told (2026-12-10 fix): the pool has no weeds, so two inputs that are
    # always 0 there carry what the hub knows from the accelerometer / no progress:
    #   obs[5]  = 1 while the scoop is jammed on a wall (pushing gets the boat nowhere)
    #   obs[39] = 1 for a second after the hull touched a wall (the bump)
    def obs(self):
        o = super().obs()
        o[:, 5] = self.jam | self.guard_active()                     # stuck, or the hub has taken over
        o[:, 39] = self.clear_steps < PS.TOUCH_GAP
        if o.shape[1] > 63:
            o[:, 63] = 1.0                                           # merged captain: "you are in a pool"
        return o

    def _shore(self, old_pos):
        cs_before = self.clear_steps.copy()
        hit, near, pen = super()._shore(old_pos)
        new_touch = self.touching & (cs_before > PS.TOUCH_GAP)
        wx, wy = self._footprint()
        hx, hy = self.pool_lw[:, 0:1] / 2, self.pool_lw[:, 1:2] / 2
        lip = (np.abs(wx[:, 4:6]) > hx - 0.005) | (np.abs(wy[:, 4:6]) > hy - 0.005)
        lip = lip.any(1) & (self.ramp > 0.5)
        # the lowered scoop's lip: how far from the nearest wall (for the "lift it early" cost)
        self.lip_clear = np.minimum((hx - np.abs(wx[:, 4:6])).min(1), (hy - np.abs(wy[:, 4:6])).min(1))
        was = self.jam.copy()
        self.jam_new = lip & ~self.jam
        self.jam = (self.jam | lip) & (self.ramp > 0.4)          # lifted: free again
        freed = was & ~self.jam
        pushing = self._tt_last > 1.0
        if self.jam.any():                                          # pinned at the scoop's lip
            c, s = np.cos(self.psi), np.sin(self.psi)
            self.u = np.where(self.jam, np.minimum(self.u, 0), self.u).astype(F)
            self.v = np.where(self.jam, 0.3 * self.v, self.v).astype(F)
            self.r = np.where(self.jam, 0.3 * self.r, self.r).astype(F)
        touching = self.touching
        dt = self.ctrl_dt
        self.stats["jam"] += self.jam * dt
        self.stats["jam_push"] += (self.jam & pushing) * dt
        push_share = np.clip(self._tt_last / 3.0, 0, 1)             # how hard the motors push (graded: easing off pays at once)
        extra = (np.where(self.jam_new, 3.0, 0.0)                   # jamming the scoop
                 + np.where(self.jam, 0.1 + 0.5 * push_share, 0.0)  # every step jammed; more the harder it pushes
                 + np.where(touching & ~self.jam, 0.1 * push_share, 0.0))  # pushing on a wall
        # the guard takes over on a new jam or a new bump (not while it is already acting)
        trig = (self.jam_new | new_touch) & ~self.guard_active()
        self.g_stop = np.where(trig, self.GUARD_STOP_S, self.g_stop).astype(F)
        self.stats["guard"] += trig
        extra = extra + np.where(trig, 3.0, 0.0)
        return hit, near, (pen + extra).astype(F)

    def step(self, act, ramp_act):
        dt = self.ctrl_dt
        stop = self.g_stop > 0
        turn = (self.g_turn > 0) & ~stop
        if stop.any() or turn.any():
            act = act.copy()
            ramp_act = ramp_act.copy()
            # toward the middle of the pool (the pool is centred on 0, 0)
            want = np.arctan2(-self.pos[:, 1], -self.pos[:, 0])
            err = (want - self.psi + np.pi) % TAU - np.pi
            act[stop, 0], act[stop, 1] = -1.0, 0.0                   # motors off
            act[turn, 0], act[turn, 1] = -1.0, np.sign(err[turn])    # one motor: turn on the spot
            ramp_act[stop | turn] = 1                                # scoop up
            done_turn = turn & (np.abs(err) < 0.5)
            self.g_turn = np.where(done_turn, 0, self.g_turn).astype(F)
        rew, te, tr = super().step(act, ramp_act)
        ended = (self.g_stop > 0) & (self.g_stop - dt <= 0)
        self.g_stop = np.maximum(0, self.g_stop - dt).astype(F)
        self.g_turn = np.where(ended, self.GUARD_TURN_S, np.maximum(0, self.g_turn - dt)).astype(F)
        # lift the scoop early: lowered with its lip near ANY wall and no bottle right in front of it
        bx, by = self._body(self.b_pos)
        x0 = BOAT["L"] / 2
        bottle_close = ((bx > x0) & (bx < x0 + 0.6) & (np.abs(by) < 0.25) & self.b_alive).any(1)
        low = self.ramp > 0.5
        near_wall = np.clip((0.3 - getattr(self, "lip_clear", np.ones(self.n, F))) / 0.3, 0, 1)
        rew = rew - np.where(low & ~bottle_close, 0.12 * near_wall, 0.0).astype(F)
        # 2026-12-11 fix: the captain learnt to PARK the scoop tipped back (nothing on it) and then
        # circle forever, ignoring bottles it could see. Tipped is only for emptying: holding it
        # there empty costs a little (raised = 0 is the place to carry it).
        parked = (self.ramp < -0.5) & (self.ramp_load == 0)
        rew = rew - np.where(parked, W_TIP_PARK, 0.0).astype(F)
        # ... and new bottles turn up during the run (thrown in, or floating out from a corner), so
        # "the pool is clean" never means "stop hunting": it has to go back to work when one appears
        self._spawn_bottles(dt)
        return rew, te, tr

    def _spawn_bottles(self, dt):
        if POOL_SPAWN_S <= 0:
            return
        go =(self.rng.uniform(0, 1, self.n) < dt / POOL_SPAWN_S) & (self.b_alive.sum(1) < POOL_SPAWN_MAX)
        for i in np.where(go)[0]:
            free = np.where(~self.b_alive[i])[0]
            if not len(free):
                continue
            hx, hy = self.pool_lw[i] / 2 - PS.WALL_GAP
            for _ in range(20):
                p = np.array([self.rng.uniform(-hx, hx), self.rng.uniform(-hy, hy)], F)
                if np.linalg.norm(p - self.pos[i]) > 0.7:
                    self.b_pos[i, free[0]] = p
                    self.b_alive[i, free[0]] = True
                    break


def make_twin_env(n, **kw):
    if os.environ.get("VARUNA_POOL") == "1":
        return TwinPool(n, **kw)
    return TwinRiver(n, **kw)
