"""Figure of the force-balance paper: results directory of alpha = 1.0, then of alpha = 1.5."""
import os
import sys

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

os.chdir(os.path.dirname(os.path.abspath(__file__)))
P = np.loadtxt("points.csv", delimiter=",")


def load(d):
    v = {f: np.loadtxt(f"{d}/{f}.csv", delimiter=",", comments="#").ravel() for f in ("Left", "Force", "sc")}
    ok = v["sc"] > 0.15
    return v["Left"] / v["Force"][ok].max(), ok


fig, ax = plt.subplots(1, 3, figsize=(13, 4))
for a, d, t in ((ax[0], sys.argv[1], "α = 1.0"), (ax[1], sys.argv[2], "α = 1.5 (control)")):
    e, ok = load(d)
    s = a.scatter(P[ok, 0], P[ok, 2], c=100 * e[ok], s=90, cmap="magma_r", vmin=0, vmax=18)
    a.set(xlabel="R [m]", ylabel="Z [m]", aspect="equal", title=f"remaining force [%], {t}")
    plt.colorbar(s, ax=a)
# grid study: the same equilibrium and check on N x N Chebyshev grids (rms over the points)
N, r = np.array([20, 30, 40, 60]), np.array([4.61e-2, 2.10e-2, 1.20e-2, 5.36e-3])
ax[2].loglog(N, 100 * r, "o-", label="measured")
ax[2].loglog(N, 100 * r[0] * (20 / N) ** 2, "k:", label="∝ N⁻²")
ax[2].set(xlabel="grid N of the equilibrium", ylabel="remaining force [%] (rms)", title="α = 1.0")
ax[2].set_xticks(N, [str(n) for n in N])
ax[2].legend()
fig.tight_layout()
fig.savefig("stress.png", dpi=110)
