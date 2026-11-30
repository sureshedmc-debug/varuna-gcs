"""Merge the pool captain and the river captain into ONE captain (distillation).

A new network (64 inputs: the usual 63 + "in a pool" = 1/0) is taught to copy
  - the pool captain's choices in pools   (input 63 = 1)
  - the river captain's choices in rivers (input 63 = 0)
on the states the NEW network itself drives into (DAgger): it starts by watching the
teachers drive, then takes over more and more and is corrected where it goes wrong.
Afterwards train.py --twin --mix fine-tunes it on half pools / half rivers.

    py distill.py runs_twin_pool/best.pt runs_twin_river/best.pt runs_twin_mix/init.pt
"""
import os
import sys

os.environ["VARUNA_MIX"] = "1"
os.environ["VARUNA_TWIN"] = "1"

import numpy as np  # noqa: E402
import torch  # noqa: E402
import torch.nn as nn  # noqa: E402

import boat_sim as BS  # noqa: E402
from train import Captain, mlp  # noqa: E402
from vec_workers import RunningNorm  # noqa: E402

assert BS.OBS_DIM == 64
N_ENV, ROUNDS, STEPS, EPOCHS = 256, 12, 600, 4


class Teacher:
    """A finished 63-input captain (pool or river) with its own normaliser."""

    def __init__(self, path):
        st = torch.load(path, weights_only=False)
        self.actor = mlp(63, 5)
        sd = {k[len("actor."):]: v for k, v in st["model"].items() if k.startswith("actor.")}
        self.actor.load_state_dict(sd)
        self.actor.eval()
        self.norm = st["norm"]
        self.it = st.get("it")

    @torch.no_grad()
    def __call__(self, o):
        return self.actor(torch.from_numpy(self.norm(o[:, :63])))


def make(pool, seed, difficulty):
    os.environ["VARUNA_POOL"] = "1" if pool else "0"
    env = BS.make_env(N_ENV, seed=seed, difficulty=difficulty)
    del os.environ["VARUNA_POOL"]
    return env


def main(pool_ckpt, river_ckpt, dst, difficulty=0.6):
    teachers = {True: Teacher(pool_ckpt), False: Teacher(river_ckpt)}
    student = Captain()
    opt = torch.optim.Adam(student.actor.parameters(), lr=3e-4)
    norm = RunningNorm(BS.OBS_DIM)
    data_o, data_t = [], []                      # raw observations, teacher outputs
    for rnd in range(ROUNDS):
        beta = max(0.0, 1.0 - rnd / 4)           # share of steps the teacher drives (DAgger)
        for pool in (True, False):
            env = make(pool, seed=1000 * rnd + pool, difficulty=difficulty)
            t = teachers[pool]
            for _ in range(STEPS):
                o = env.obs()
                out_t = t(o)
                norm.update(o)
                data_o.append(o.copy())
                data_t.append(out_t.numpy())
                with torch.no_grad():
                    out_s = student.actor(torch.from_numpy(norm(o)))
                drive_t = np.random.rand(env.n) < beta
                out = np.where(drive_t[:, None], out_t.numpy(), out_s.numpy())
                a = np.clip(out[:, :2] + np.random.normal(0, 0.1, (env.n, 2)), -1, 1).astype(np.float32)
                r = out[:, 2:].argmax(1)
                _, te, tr = env.step(a, r)
                done = np.nonzero(te | tr)[0]
                if len(done):
                    env.reset_envs(done)
        # learn from everything gathered so far (keep the newest 1.2 M states)
        O = np.concatenate(data_o)[-1_200_000:]
        T = torch.from_numpy(np.concatenate(data_t)[-1_200_000:])
        X = torch.from_numpy(norm(O))
        for ep in range(EPOCHS):
            perm = torch.randperm(len(X))
            tot = 0.0
            for k in range(0, len(X), 4096):
                i = perm[k:k + 4096]
                out = student.actor(X[i])
                mse = ((out[:, :2] - T[i, :2]) ** 2).mean()
                ce = nn.functional.kl_div(out[:, 2:].log_softmax(1), T[i, 2:].softmax(1), reduction="batchmean")
                loss = mse + 0.5 * ce
                opt.zero_grad()
                loss.backward()
                opt.step()
                tot += loss.item() * len(i)
        print(f"round {rnd + 1}/{ROUNDS}: teacher drives {beta:.0%}, {len(X):,} states, copy error {tot / len(X):.4f}",
              flush=True)
    with torch.no_grad():
        student.log_std.fill_(-1.0)
    norm.count = 2e5
    os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
    torch.save({"model": student.state_dict(), "norm": norm, "it": 0, "difficulty": difficulty,
                "from": f"distilled: pool it {teachers[True].it}, river it {teachers[False].it}"}, dst)
    print(f"saved the merged captain -> {dst}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
