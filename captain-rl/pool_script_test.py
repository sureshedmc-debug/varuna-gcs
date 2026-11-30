"""Test the rule-based pool pilot (boat-hub/pool_script.py) on the twin pool sim, demo layout.

    py pool_script_test.py                  # 256 boats, full difficulty, 60 s each
    py pool_script_test.py 128 0.5 '{"k_turn": 2.0}'

It sees only what the hub would: dead-reckoned pose, the gyro, the camera's bottle map
(with misses and false sightings), the scoop. The sim's wall guard acts as the hub's does.
"""
import json
import os
import sys

os.environ["VARUNA_TWIN"] = "1"
os.environ["VARUNA_POOL"] = "1"
os.environ.pop("VARUNA_MIX", None)

import numpy as np  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "boat-hub"))
import twin_world as TW  # noqa: E402
from pool_script import PoolScript  # noqa: E402

TW.POOL_DEMO_SHARE = 1.0


def run(n=256, difficulty=1.0, secs=60.0, over=None, seed=11, drone=None):
    env = TW.TwinPool(n, seed=seed, difficulty=difficulty)
    env.max_steps = 10 ** 9
    if drone is not None:
        pass
    pilots = [PoolScript(**(over or {})) for _ in range(n)]
    nb = env.b_alive.sum(1).astype(int)
    t_all = np.full(n, np.nan)
    guard0 = env.stats["guard"].copy()
    jams = np.zeros(n)
    hard = np.zeros(n)
    for k in range(int(secs / env.ctrl_dt)):
        a = np.zeros((n, 2), np.float32)
        r = np.ones(n, np.int64)
        guard = env.guard_active()
        for i in range(n):
            mem = env.m_pos[i][env.m_valid[i]]
            thr, steer, sc, _ = pilots[i].step(float(env.t[i]), env.est_pos[i], float(env.est_psi[i]),
                                               float(env.est_r[i]), [tuple(p) for p in mem],
                                               float(env.ramp[i]), int(env.ramp_load[i]), bool(guard[i]),
                                               tuple(env.pool_lw[i]), u=float(env.est_uv[i, 0]))
            a[i] = (2 * thr - 1, steer)
            r[i] = sc
        jam0 = env.jam.copy()
        c0 = env.stats["collide"].copy()
        u0 = env.u.copy()
        env.step(a, r)
        # a touch the hub's IMU bump check would feel (it needs > 0.12 m/s lost at once)
        hard += (env.stats["collide"] > c0) & (u0 > 0.12)
        env.soc[:] = 1.0
        jams += env.jam & ~jam0
        got = (env.stats["binned"] >= nb) & np.isnan(t_all)
        t_all[got] = env.t[got]
    binned = env.stats["binned"]
    return {
        "boats": n, "difficulty": difficulty, "bottles_per_run": round(float(nb.mean()), 2),
        "all_binned": round(float(np.mean(~np.isnan(t_all))), 3),
        "binned_share": round(float(binned.sum() / nb.sum()), 3),
        "median_s_all": round(float(np.nanmedian(t_all)), 1) if (~np.isnan(t_all)).any() else None,
        "wall_touches": round(float((env.stats["guard"] - guard0).mean()), 2),
        "hard_bumps": round(float(hard.mean()), 2),
        "jams": round(float(jams.mean()), 2),
        "phases": dict(zip(*np.unique([p.phase for p in pilots], return_counts=True))),
    }


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 256
    diff = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
    over = json.loads(sys.argv[3]) if len(sys.argv) > 3 else None
    res = run(n, diff, over=over)
    res["phases"] = {k: int(v) for k, v in res["phases"].items()}
    print(json.dumps(res))
