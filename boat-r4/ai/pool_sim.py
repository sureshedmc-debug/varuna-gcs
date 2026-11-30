"""The presentation pool: a 10 x 6 ft (3.05 x 1.83 m) rectangular swimming pool, indoors.

What changes from the pond (boat_sim.VecBoat):
  * the water is that rectangle (+-3 %: real pools are never exactly to spec), no weeds,
    no current, at most a fan's breeze;
  * the boat always starts on a marked spot 0.55 m in from one short wall, on the
    centre line, facing down the pool (placed by hand: +-8 cm, +-8 deg);
  * 1-5 bottles, never closer than 0.3 m to a wall or 0.7 m to the start spot;
  * NO GPS (useless indoors and bigger than the pool): the phone keeps its position by
    dead reckoning from the start spot: heading from the gyro (with drift), speed from
    the throttle (each run +-25 % wrong, sideways skid unknown). The map of the walls is
    known relative to the start spot, so the wall distances it sees drift as its
    estimate drifts;
  * the camera's plastic positions arrive 1-10 times a second (the laptop detector);
  * throttle is capped at THR_CAP of full (slow, tidy driving);
  * touching a wall (hull, or the lowered scoop and its wings) bounces the boat back
    and costs a lot; the third touch ends the run. Home = back on the start spot, stopped.
"""
import numpy as np

from boat_sim import F, M_BOTTLES, TAU, VecBoat

POOL_L, POOL_W = 3.05, 1.83          # m (10 x 6 ft)
START_IN = 0.55                       # m from the short wall to the boat's centre at the start
THR_CAP = 0.4                         # the motors never get more than this share of full throttle (slow, precise)
MAX_BUMPS = 3
WALL_GAP = 0.45                       # bottles at least this far from every wall (place them so at the demo)
START_GAP = 0.8                       # ... and from the start spot
BUMP_FELT = 0.9                       # the phone's accelerometer feels 9 bumps in 10
ANCHOR_MAX = 0.6                      # a bump moves the position guess onto a wall at most this far
TOUCH_GAP = 20                        # control steps (1 s) clear of the walls before another touch counts


def rect_poly(L, W, k=16):
    """A rectangle centred on (0, 0), long side along north, as k points (4 per side)."""
    per = k // 4
    hx, hy = L / 2, W / 2
    corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    pts = []
    for i in range(4):
        a, b = np.array(corners[i]), np.array(corners[(i + 1) % 4])
        for j in range(per):
            pts.append(a + (b - a) * j / per)
    return np.array(pts, F)


class PoolBoat(VecBoat):
    def __init__(self, n, **kw):
        self.home_r, self.home_u, self.wp_r, self.shore_soft = 0.30, 0.12, 0.45, 0.45
        z = lambda *s: np.zeros((n,) + s, F)  # noqa: E731
        self.dr_scale, self.gyro_drift, self.bumps, self.pool_lw = z(), z(), z(), z(2)
        self.touching = np.zeros(n, bool)
        self.clear_steps = np.full(n, 999, np.int32)     # control steps since the hull last touched a wall
        self.cam_every = np.ones(n, np.int32)
        self.est_pos, self.est_psi, self.est_uv, self.est_r = z(2), z(), z(2), z()
        super().__init__(n, **kw)

    # ------------------------------------------------------------------ a new run
    def reset_envs(self, idx):
        if len(idx) == 0:
            return
        super().reset_envs(idx)                      # physics randomisation, counters, sensors
        rng, k = self.rng, len(idx)
        d = self.diff[idx]
        sc = 0.35 + 0.65 * d
        U = lambda lo=-1.0, hi=1.0, *s: rng.uniform(lo, hi, (k,) + s).astype(F)  # noqa: E731
        L = POOL_L * (1 + U(-0.03, 0.03))
        W = POOL_W * (1 + U(-0.03, 0.03))
        self.pool_lw[idx, 0], self.pool_lw[idx, 1] = L, W
        for j, i in enumerate(idx):
            self.poly[i] = rect_poly(L[j], W[j])
        # start spot (what the phone believes exactly) and where the hand really put the boat
        self.home[idx, 0], self.home[idx, 1] = -L / 2 + START_IN, 0.0
        self.pos[idx] = self.home[idx] + U(-0.08, 0.08, 2)
        self.psi[idx] = (U(-1, 1) * np.radians(8)) % TAU
        # indoors: no current, at most a fan, no waves
        self.vel_c[idx] = 0
        ws, wd = 0.4 * d * U(0, 1), U(0, TAU)
        self.wind[idx, 0], self.wind[idx, 1] = ws * np.cos(wd), ws * np.sin(wd)
        self.w_on[idx] = False
        self.soc[idx] = U(0.9, 1.0)
        # bottles: 1-5, clear of the walls and of the start spot
        nb = rng.integers(1, 6, k)
        self.b_alive[idx] = False
        for j, i in enumerate(idx):
            got = 0
            for _ in range(200):
                if got == nb[j]:
                    break
                p = np.array([rng.uniform(-L[j] / 2 + WALL_GAP, L[j] / 2 - WALL_GAP),
                              rng.uniform(-W[j] / 2 + WALL_GAP, W[j] / 2 - WALL_GAP)], F)
                if np.linalg.norm(p - self.home[i]) < START_GAP:
                    continue
                if got and (np.linalg.norm(self.b_pos[i, :got] - p, axis=1) < 0.12).any():
                    continue
                self.b_pos[i, got] = p
                self.b_alive[i, got] = True
                got += 1
        # search: a loop round the middle of the pool
        wa = np.linspace(0, TAU, 6, endpoint=False).astype(F)[None] + np.pi
        self.wps[idx, :, 0] = (L[:, None] / 2 - 0.65) * np.cos(wa)
        self.wps[idx, :, 1] = (W[:, None] / 2 - 0.45) * np.sin(wa)
        # dead reckoning starts from the marked spot and the marked direction
        self.est_pos[idx] = self.home[idx]
        self.est_psi[idx] = 0.0
        self.est_uv[idx] = 0
        self.dr_scale[idx] = 1 + 0.25 * sc * U()
        self.gyro_drift[idx] = np.radians(0.15) * sc * U()
        self.cam_every[idx] = rng.integers(2, 21, k)          # 20 Hz / 2..20 = 10..1 camera updates a second
        self.bumps[idx] = 0
        self.touching[idx] = False
        self.clear_steps[idx] = 999
        self.m_valid[idx] = False
        self.m_miss[idx] = 0
        self.m_seen[idx] = 0
        self.goal_kind[idx] = -1
        self._sense(idx, first=True)
        self.phi[idx] = self._potential(idx)

    # ------------------------------------------------------------------ indoors: no GPS
    def _estimate(self, idx, sc, k, rng):
        dt = self.ctrl_dt
        gyro = self.r[idx] + self.gyro_drift[idx] + np.radians(0.5) * sc * rng.standard_normal(k)
        self.est_r[idx] = gyro
        self.est_psi[idx] = (self.est_psi[idx] + gyro * dt) % TAU
        u_est = self.u[idx] * self.dr_scale[idx] + 0.02 * sc * rng.standard_normal(k)
        self.est_uv[idx, 0] = u_est
        self.est_uv[idx, 1] = 0.0                                    # sideways skid: unknown
        self.est_pos[idx, 0] += u_est * np.cos(self.est_psi[idx]) * dt
        self.est_pos[idx, 1] += u_est * np.sin(self.est_psi[idx]) * dt

    def _cam_tick(self, idx):
        return ((self.steps[idx] % self.cam_every[idx]) == 0)[:, None]

    # ------------------------------------------------------------------ slow motors
    def _physics(self, thr, steer):
        self._psi0 = self.psi.copy()
        return super()._physics(thr * THR_CAP, steer)

    # ------------------------------------------------------------------ walls: bounce, count, end on the 3rd
    def _footprint(self, pos=None, psi=None):
        """Hull corners and (when lowered) the scoop's lip and wing tips, in the world."""
        pos = self.pos if pos is None else pos
        psi = self.psi if psi is None else psi
        low = np.clip(self.ramp, 0, 1)
        n = self.n
        bx = np.stack([np.full(n, 0.30), np.full(n, 0.30), np.full(n, -0.30), np.full(n, -0.30),
                       0.30 + 0.52 * low, 0.30 + 0.52 * low], 1).astype(F)
        by = np.stack([np.full(n, 0.20), np.full(n, -0.20), np.full(n, 0.20), np.full(n, -0.20),
                       0.21 + 0.16 * low, -(0.21 + 0.16 * low)], 1).astype(F)
        c, s = np.cos(psi)[:, None], np.sin(psi)[:, None]
        return pos[:, None, 0] + bx * c - by * s, pos[:, None, 1] + bx * s + by * c

    def _anchor(self, felt):
        """A felt bump: the boat is against a wall. Move the position guess so its footprint just
        touches the nearest wall of the (nominal) pool - what the phone does (CaptainPilot.poolAnchor)."""
        if not felt.any():
            return
        wx, wy = self._footprint(self.est_pos, self.est_psi)
        hx, hy = POOL_L / 2, POOL_W / 2
        # clearance of the most-out footprint point to each wall: +x, -x, +y, -y
        cl = np.stack([hx - wx.max(1), wx.min(1) + hx, hy - wy.max(1), wy.min(1) + hy], 1)
        k = np.argmin(cl, 1)
        d = cl[np.arange(self.n), k]
        ok = felt & (np.abs(d) < ANCHOR_MAX)
        sx = np.where(k == 0, d, np.where(k == 1, -d, 0.0))
        sy = np.where(k == 2, d, np.where(k == 3, -d, 0.0))
        self.est_pos[ok, 0] += sx[ok]
        self.est_pos[ok, 1] += sy[ok]

    def _shore(self, old_pos):
        wx, wy = self._footprint()
        out = np.zeros(self.n, bool)
        for j in range(wx.shape[1]):
            out |= ~self._inside(np.stack([wx[:, j], wy[:, j]], 1))
        if out.any():
            # contact: pushed back out of the wall, the into-the-wall speed bounces back a little,
            # sliding along it is rubbed down, and the boat may still pivot (a real hull pivots off a wall)
            hx, hy = self.pool_lw[:, 0:1] / 2, self.pool_lw[:, 1:2] / 2
            px = np.maximum(wx - hx, 0).max(1) - np.maximum(-hx - wx, 0).max(1)    # + = through the +x wall
            py = np.maximum(wy - hy, 0).max(1) - np.maximum(-hy - wy, 0).max(1)
            self.pos[out, 0] -= px[out] * 1.05
            self.pos[out, 1] -= py[out] * 1.05
            c, sn = np.cos(self.psi), np.sin(self.psi)
            vx, vy = self.u * c - self.v * sn, self.u * sn + self.v * c           # world velocity
            hitx, hity = out & (px != 0), out & (py != 0)
            vx = np.where(hitx & (vx * px > 0), -0.2 * vx, np.where(hity, 0.6 * vx, vx))
            vy = np.where(hity & (vy * py > 0), -0.2 * vy, np.where(hitx, 0.6 * vy, vy))
            self.u = np.where(out, vx * c + vy * sn, self.u).astype(F)
            self.v = np.where(out, -vx * sn + vy * c, self.v).astype(F)
            self.r = np.where(out, 0.6 * self.r, self.r).astype(F)
        # a touch counts once: pressing on (bounced back, pushing again) is the same touch
        # until the hull has been clear of every wall for a second
        new = out & (self.clear_steps > TOUCH_GAP)
        self.clear_steps = np.where(out, 0, self.clear_steps + 1).astype(np.int32)
        self.touching = out
        self._anchor(new & (self.rng.random(self.n) < BUMP_FELT))
        self.bumps += new
        self.stats["collide"] += new
        hit = new & (self.bumps >= MAX_BUMPS)
        near = self._rays(self.pos, self.psi).min(1)
        # a new touch costs 8 (about half a binned bottle); staying on the wall 1 a second
        return hit, near, (np.where(new, 8.0, 0.0) + np.where(out, 0.05, 0.0)).astype(F)
