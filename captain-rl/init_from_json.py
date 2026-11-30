"""Start the twin-thruster training FROM THE EXISTING CAPTAIN (not from zero).

The old checkpoints (runs/*.pt) are gone; the exported captains in out/ still hold the
actor's weights and the observation normaliser. This rebuilds a train.py checkpoint from one:

    py init_from_json.py out/captain.json      runs_twin_river/init.pt
    py init_from_json.py out/captain_pool.json runs_twin_pool/init.pt

The critic (training-only) starts fresh; exploration starts small so the captain keeps
what it knows while it learns the new boat.
"""
import json
import os
import sys

import numpy as np
import torch

from train import Captain
from vec_workers import RunningNorm


def main(src, dst):
    doc = json.load(open(src))
    m = Captain()
    lin = [l for l in m.actor if isinstance(l, torch.nn.Linear)]
    assert len(lin) == len(doc["layers"]), "layer count differs"
    with torch.no_grad():
        for l, d in zip(lin, doc["layers"]):
            W, b = torch.tensor(d["W"], dtype=torch.float32), torch.tensor(d["b"], dtype=torch.float32)
            assert W.shape == l.weight.shape, (W.shape, l.weight.shape)
            l.weight.copy_(W)
            l.bias.copy_(b)
        m.log_std.fill_(-1.0)
    norm = RunningNorm(doc["obs_dim"])
    norm.mean = np.array(doc["obs_mean"], dtype=np.float64)
    norm.var = np.array(doc["obs_std"], dtype=np.float64) ** 2 - 1e-8
    norm.count = 2e5                       # adapts to the new boat's numbers over a few iterations
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    torch.save({"model": m.state_dict(), "norm": norm, "it": doc.get("trained_iterations"), "difficulty": 0.3,
                "from": os.path.basename(src)}, dst)
    print(f"{src} (trained {doc.get('trained_iterations')} iterations) -> {dst}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
