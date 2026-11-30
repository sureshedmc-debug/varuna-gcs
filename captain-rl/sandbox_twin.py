"""Captain game: play with the twin-thruster captains in real time - the river with the MERGED
captain (runs_twin_mix/best.pt), the pool with the hub's own pool captain
(boat-hub/rl/captain_pool_twin.json, the exact file the hub runs; 2026-12-11).

    py sandbox_twin.py                     # then open http://localhost:8092
    py sandbox_twin.py some/other.pt --port 8092 --difficulty 0.5

Same simulator and same inputs the captain was trained on (twin_world.py): two forward-only
thrusters, no rudder, the drone on deck (or not), the 10 x 6 ft pool with the hub's wall guard
and the jamming scoop, or a flowing river. No training happens here.

In the page you can: drop bottles (click the water), switch pool / river, change the current and
the wind, kick the boat, and take the controls yourself (keyboard) to compare with the captain.
"""
import argparse
import json
import os
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

os.environ["VARUNA_TWIN"] = "1"
os.environ["VARUNA_MIX"] = "1"          # the merged captain has 64 inputs (the last one = "in a pool")

import numpy as np  # noqa: E402
import torch  # noqa: E402

import twin_world as TW  # noqa: E402
from boat_sim import BOAT, CAM_FOV, CAM_RANGE, F, OBS_DIM  # noqa: E402
from train import Captain  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
lock = threading.Lock()
state = {}
cmds = []
keys = {"thr": 0.0, "steer": 0.0, "ramp": 1, "at": 0.0}     # the human driver (ramp: 0 down, 1 up, 2 tip)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model", nargs="?", default=os.path.join(HERE, "runs_twin_mix", "best.pt"))
    ap.add_argument("--port", type=int, default=8092)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--difficulty", type=float, default=0.5, help="physics spread / sensor noise 0..1")
    args = ap.parse_args()
    torch.set_num_threads(2)

    st = torch.load(args.model, weights_only=False)
    model = Captain()
    model.load_state_dict(st["model"])
    model.eval()
    norm = st["norm"]
    assert OBS_DIM == 64, "the merged captain needs VARUNA_MIX=1"
    label_mix = f"{os.path.relpath(args.model, HERE)} · iteration {st.get('it')}"
    # the pool: the hub's pool captain, run with the hub's own maths (boat-hub/rl_captain.Net)
    sys.path.insert(0, os.path.join(HERE, "..", "boat-hub"))
    from rl_captain import POOL_MODEL_PATHS, Net
    pool_path = next((p for p in POOL_MODEL_PATHS if os.path.exists(p)), None)
    pool_net = Net(pool_path) if pool_path else None
    label_pool = (f"hub pool captain {os.path.basename(pool_path)} · iteration {pool_net.iterations}"
                  if pool_net else label_mix + " (no pool captain found)")

    g = {"mode": "pool", "driver": "captain", "env": None, "seed": args.seed,
         "current": 0.4, "wind": 0.0, "drone": True}
    totals = {"binned": 0, "crashes": 0, "guard": 0, "jams": 0}
    msg = ["Pool: the captain starts at the short wall. Click the water to drop a bottle."]
    start = {}

    def build(mode, keep_bottles=False):
        TW.RIVER_SHARE = 1.0                                  # outdoors = always a river here
        g["seed"] += 1
        cls = TW.TwinPool if mode == "pool" else TW.TwinRiver
        if mode != "pool":
            TW.RW._riv.clear()
        env = cls(1, seed=g["seed"], difficulty=args.difficulty)
        env.max_steps = 10 ** 9
        g["env"], g["mode"] = env, mode
        set_drone(g["drone"])
        start["pos"], start["psi"] = env.pos[0].copy(), float(env.psi[0])
        start["dir"] = float(np.sign(env.vel_c[0, 0]) or 1.0)          # which way this river flows
        if mode == "river":
            # a fresh river gets a moderate current; the slider changes it afterwards
            g["current"] = 0.4
        apply_env()
        for k in totals:
            totals[k] = 0
        return env

    def set_drone(on):
        env = g["env"]
        if bool(env.drone[0]) == on:
            return
        m_d = 1.85
        sign = 1.0 if on else -1.0
        env.p["mass"][0] += sign * m_d
        env.p["a_cdA_front"][0] += sign * 0.07
        env.p["a_cdA_side"][0] += sign * 0.09
        env.drone[0] = on

    def apply_env():
        env = g["env"]
        env.wind[0] = (g["wind"], 0.0)
        if g["mode"] == "river":
            env.vel_c[0] = (start["dir"] * g["current"], 0.0)
        else:
            env.vel_c[0] = 0.0

    def to_start():
        env = g["env"]
        env.pos[0], env.psi[0] = start["pos"], start["psi"]
        for a in ("u", "v", "r", "thr_l", "thr_r", "fin", "ramp", "ramp_load", "weed_load", "bin",
                  "out_l", "out_r", "_tt_last"):
            getattr(env, a)[0] = 0
        env.cmd_buf[0] = 0
        env.jam[0] = False
        env.m_valid[0] = False
        env.goal_kind[0] = -1
        if g["mode"] == "pool":
            env.g_stop[0] = env.g_turn[0] = 0
            env.est_pos[0], env.est_psi[0], env.est_uv[0] = env.home[0], 0.0, 0
            env.psi[0] = 0.0
            env.touching[0] = False
            env.clear_steps[0] = 999
            env.bumps[0] = 0
        env._sense(np.array([0]), first=True)
        env.phi[0] = env._potential(np.array([0]))[0]

    env = build("pool")

    def handle(cmd):
        env = g["env"]
        kind = cmd.get("do")
        if kind == "bottle":
            pt = np.array([[float(cmd["n"]), float(cmd["e"])]], F)
            free = np.where(~env.b_alive[0])[0]
            if not env._inside(pt)[0]:
                msg[0] = "That spot is outside the water."
            elif not len(free):
                msg[0] = f"Already {env.b_alive.shape[1]} bottles (the most the sim tracks)."
            else:
                env.b_pos[0, free[0]] = pt[0]
                env.b_alive[0, free[0]] = True
                if g["mode"] == "pool":
                    hx, hy = env.pool_lw[0] / 2
                    gap = min(hx - abs(pt[0, 0]), hy - abs(pt[0, 1]))
                    msg[0] = ("Bottle right by the wall: the captain was trained with bottles at least "
                              "0.45 m from the walls (place them so at the demo)." if gap < 0.45 else "Bottle dropped.")
                else:
                    msg[0] = "Bottle dropped: it floats down with the current."
        elif kind == "random":
            k = 0
            for _ in range(400):
                free = np.where(~env.b_alive[0])[0]
                if k >= int(cmd.get("count", 4)) or not len(free):
                    break
                if g["mode"] == "pool":
                    hx, hy = env.pool_lw[0] / 2 - 0.45
                    p = np.array([np.random.uniform(-hx, hx), np.random.uniform(-hy, hy)], F)
                    if np.linalg.norm(p - env.home[0]) < 0.8:
                        continue
                else:
                    p = env.pos[0] + np.random.uniform(-15, 15, 2).astype(F)
                if not env._inside(p[None])[0]:
                    continue
                env.b_pos[0, free[0]] = p
                env.b_alive[0, free[0]] = True
                k += 1
            msg[0] = f"Dropped {k} bottles."
        elif kind == "clear":
            env.b_alive[0] = False
            env.m_valid[0] = False
            msg[0] = "Water cleared: the captain should head back to its start spot."
        elif kind == "mode":
            build("river" if cmd.get("mode") == "river" else "pool")
            msg[0] = ("River: the boat starts by the upstream bank. Bottles drift down; new ones float in."
                      if g["mode"] == "river" else "Pool: the captain starts at the short wall.")
        elif kind == "new":
            build(g["mode"])
            msg[0] = "A new " + ("river" if g["mode"] == "river" else "pool") + " with new bottles. Counters reset."
        elif kind == "start":
            to_start()
            msg[0] = "Boat put back at its start spot."
        elif kind == "driver":
            g["driver"] = "you" if cmd.get("driver") == "you" else "captain"
            msg[0] = ("YOU drive: W/S or Up/Down = throttle, A/D or Left/Right = steer, "
                      "Space = scoop down/up, T = tip into the bin." if g["driver"] == "you"
                      else "The trained captain drives.")
        elif kind == "current":
            g["current"] = max(0.0, min(1.5, float(cmd.get("v", 0))))
            apply_env()
            msg[0] = (f"River current {g['current']:.2f} m/s" + (" (trained up to 1.0)" if g["current"] > 1.0 else "")
                      if g["mode"] == "river" else "The pool has no current (river only).")
        elif kind == "wind":
            g["wind"] = max(-6.0, min(6.0, float(cmd.get("v", 0))))
            apply_env()
            msg[0] = f"Wind {g['wind']:+.1f} m/s"
        elif kind == "drone":
            g["drone"] = bool(cmd.get("on"))
            set_drone(g["drone"])
            msg[0] = "Drone on deck (+1.85 kg)." if g["drone"] else "Drone off the deck."
        elif kind == "kick":
            env.r[0] += np.random.choice([-1, 1]) * 1.6
            env.v[0] += np.random.choice([-1, 1]) * 0.25
            msg[0] = "Kicked the boat (spin + sideways shove)."

    obs = env.obs()
    nxt = time.time()
    k = 0
    while True:
        with lock:
            while cmds:
                handle(cmds.pop(0))
                env = g["env"]
                obs = env.obs()
            hk = dict(keys)
        if g["driver"] == "you":
            if time.time() - hk["at"] > 0.6:              # page lost focus: let go of the controls
                hk.update(thr=0.0, steer=0.0)
            a = np.array([[2 * hk["thr"] - 1, hk["steer"]]], F)
            r = np.array([int(hk["ramp"])])
        elif g["mode"] == "pool" and pool_net is not None:
            # exactly as the hub: clip the inputs, the pool captain has no "in a pool" input
            out = pool_net(np.clip(obs[0, :pool_net.obs_dim], -5, 5))
            a = np.array([[max(-1.0, min(1.0, out[0])), max(-1.0, min(1.0, out[1]))]], F)
            r = np.array([int(np.argmax(out[2:5]))])
        else:
            with torch.no_grad():
                at, rt, _ = model.act(torch.from_numpy(norm(obs)), deterministic=True)
            a, r = at.numpy().astype(F), rt.numpy()
        binned0 = float(env.stats["binned"][0])
        guard0 = float(env.stats.get("guard", np.zeros(1))[0])
        jam_before = bool(env.jam[0])
        env.step(a, r)
        if g["mode"] == "river":
            TW.RW.drift(env, env.ctrl_dt)
        env.soc[0] = 1.0                                   # the battery never runs down here
        totals["binned"] += int(env.stats["binned"][0] - binned0)
        if "guard" in env.stats:
            totals["guard"] += int(env.stats["guard"][0] - guard0)
        if env.jam[0] and not jam_before:
            totals["jams"] += 1
        if env.stats["collide"][0] > 0:
            env.stats["collide"][0] = 0
            if g["mode"] == "pool":
                # in the pool a wall touch is not the end: the hub's wall guard takes the boat
                # (motors off, scoop up, turn to the middle) and then gives it back to the captain
                totals["crashes"] += 1
                msg[0] = "Wall touch: the hub's wall guard took over, then gave the boat back."
            else:
                totals["crashes"] += 1
                msg[0] = "Hit the bank: put back at the start."
                to_start()
        at_home = np.linalg.norm(env.pos[0] - env.home[0]) < (0.4 if g["mode"] == "pool" else 2.0)
        if at_home and env.home_flag[0] > 0.5 and env.bin[0] > 0:
            env.bin[0] = 0                                 # someone empties the bin at the start spot
        obs = env.obs()
        k += 1
        alive = env.b_alive[0]
        guard = bool(g["mode"] == "pool" and env.guard_active()[0])
        if guard:
            doing = "HUB WALL GUARD has the boat: motors off, scoop up, turning away"
        elif env.jam[0]:
            doing = "scoop JAMMED on the wall"
        elif env.home_flag[0] > 0.5 and not alive.any():
            doing = "at the start spot, water clean" if at_home else "water clean: going back to the start"
        elif env.ramp[0] < -0.5:
            doing = "scoop tipped back (emptying / parked)"
        elif env.ramp[0] > 0.85:
            doing = "scoop DOWN: collecting"
        elif env.m_valid[0].any():
            doing = "plastic in camera view: lining up"
        else:
            doing = "searching: no plastic in camera view"
        thr = float(np.clip((a[0, 0] + 1) / 2, 0, 1))
        steer = float(np.clip(a[0, 1], -1, 1))
        snap = dict(
            k=k, t=round(float(env.t[0]), 2), mode=g["mode"], driver=g["driver"],
            label=label_pool if g["mode"] == "pool" else label_mix,
            pos=env.pos[0].round(3).tolist(), psi=round(float(env.psi[0]), 4),
            est=(env.est_pos[0].round(3).tolist() + [round(float(env.est_psi[0]), 4)]) if g["mode"] == "pool" else None,
            ramp=round(float(env.ramp[0]), 3), ramp_choice=int(r[0]),
            thr=round(thr, 3), steer=round(steer, 3),
            esc_l=round(float(env.out_l[0] / TW.THR_CAP), 3), esc_r=round(float(env.out_r[0] / TW.THR_CAP), 3),
            u=round(float(env.u[0]), 2),
            bottles=env.b_pos[0][alive].round(3).tolist(),
            seen=env.m_pos[0][env.m_valid[0]].round(2).tolist(),
            weeds=[[*env.w_pos[0, j].round(2).tolist(), round(float(env.w_rad[0, j]), 2)]
                   for j in range(env.w_on.shape[1]) if env.w_on[0, j]],
            ramp_load=int(env.ramp_load[0]), bin=int(env.bin[0]),
            jam=bool(env.jam[0]), guard=guard, drone=bool(env.drone[0]),
            mass=round(float(env.p["mass"][0]), 2),
            current=[round(float(x), 3) for x in env.vel_c[0]], wind=round(g["wind"], 2),
            totals=dict(totals), doing=doing, msg=msg[0],
            poly=env.poly[0].round(2).tolist(), home=env.home[0].round(2).tolist(),
            boat=[BOAT["L"], BOAT["B"]], cam=[round(CAM_FOV, 3), CAM_RANGE],
        )
        with lock:
            state.clear()
            state.update(snap)
        nxt += env.ctrl_dt
        time.sleep(max(0.0, nxt - time.time()))
        if time.time() - nxt > 1.0:                         # fell behind: don't try to catch up
            nxt = time.time()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=HERE, **kw)

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/state"):
            with lock:
                return self._json(dict(state))
        if self.path in ("/", "/index.html"):
            self.path = "/sandbox_twin.html"
        return super().do_GET()

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        try:
            cmd = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._json({"error": "bad json"}, 400)
        if self.path == "/keys":
            with lock:
                keys["thr"] = max(0.0, min(1.0, float(cmd.get("thr", 0))))
                keys["steer"] = max(-1.0, min(1.0, float(cmd.get("steer", 0))))
                keys["ramp"] = int(cmd.get("ramp", 1)) if int(cmd.get("ramp", 1)) in (0, 1, 2) else 1
                keys["at"] = time.time()
            return self._json({"ok": True})
        if self.path != "/cmd":
            return self._json({"error": "unknown"}, 404)
        with lock:
            cmds.append(cmd)
        return self._json({"ok": True})


if __name__ == "__main__":
    port = 8092
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"captain game: open http://localhost:{port}  (Ctrl+C to stop)", flush=True)
    try:
        main()
    except KeyboardInterrupt:
        pass
