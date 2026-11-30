"""After the pool and river runs: ONE captain, exported, in the hub.

    py merge_all.py            waits until both runs have finished (their logs idle 15 min), then
    py merge_all.py --now      starts at once

  1. export the two finished captains (out/captain_twin_pool.*, out/captain_twin_river.*)
  2. distill.py: one new 64-input network copies both (pool in pools, river in rivers)
  3. train.py --twin --mix: fine-tunes it on half pools / half rivers (3 h at most)
  4. export it (out/captain_twin.*) and copy the JSON to boat-hub/rl/captain_twin.json,
     where the hub's AI captain (rl_captain.py) loads it (POST /api/rl/reload, or restart the hub)
"""
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
LOGS = [os.path.join(HERE, d, "log.csv") for d in ("runs_twin_pool", "runs_twin_river")]
HUB_RL = os.path.join(HERE, "..", "boat-hub", "rl")


def say(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def best(run):
    for name in ("best.pt", "latest.pt"):
        p = os.path.join(HERE, run, name)
        if os.path.exists(p):
            return p
    raise SystemExit(f"{run}: no captain saved")


def run(args, mix=False):
    env = dict(os.environ)
    env.pop("VARUNA_POOL", None)
    if mix:
        env["VARUNA_MIX"] = "1"
    else:
        env.pop("VARUNA_MIX", None)
    say("> " + " ".join(args))
    r = subprocess.run([PY] + args, cwd=HERE, env=env)
    if r.returncode:
        raise SystemExit(f"failed ({r.returncode}): {' '.join(args)}")


def main():
    if "--now" not in sys.argv:
        say("waiting for the pool and river runs to finish (logs idle for 15 min)...")
        while True:
            idle = [time.time() - os.path.getmtime(p) for p in LOGS if os.path.exists(p)]
            if len(idle) == len(LOGS) and min(idle) > 15 * 60:
                break
            time.sleep(60)
    pool, river = best("runs_twin_pool"), best("runs_twin_river")
    say(f"pool captain: {pool}\n         river captain: {river}")
    run(["export.py", pool, "--name", "captain_twin_pool"])
    run(["export.py", river, "--name", "captain_twin_river"])
    init = os.path.join(HERE, "runs_twin_mix", "init.pt")
    run(["distill.py", pool, river, init], mix=True)
    run(["train.py", "--twin", "--mix", "--fresh", "--init", init, "--envs", "1024", "--workers", "4",
         "--threads", "2", "--hours", "3", "--patience-hours", "1", "--eval-every", "20", "--lr", "1e-4"], mix=True)
    run(["export.py", best("runs_twin_mix"), "--name", "captain_twin"], mix=True)
    os.makedirs(HUB_RL, exist_ok=True)
    dst = os.path.join(HUB_RL, "captain_twin.json")
    shutil.copy2(os.path.join(HERE, "out", "captain_twin.json"), dst)
    say(f"done: the merged captain is in {os.path.normpath(dst)} - the hub loads it on its next start "
        "(or POST /api/rl/reload)")


if __name__ == "__main__":
    main()
