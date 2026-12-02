"""Figures from the Boozer paper's results (results directory as argument)."""
import os
import sys

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

os.chdir(os.path.dirname(os.path.abspath(__file__)))
d = sys.argv[1]


def rd(f):
    return np.loadtxt(f"{d}/{f}.csv", delimiter=",", comments="#")


m, n = np.loadtxt("m.csv"), np.loadtxt("n.csv")
io, f = rd("iota"), rd("f")
B = rd("Bc").reshape(9, -1)
mean = B[:, (m == 0) & (n == 0)][:, 0]
s = 6
th, ph = np.meshgrid(np.linspace(0, 2 * np.pi, 240), np.linspace(0, 2 * np.pi / 3, 240))
F = sum(B[s, c] * np.cos(m[c] * th - n[c] * ph) for c in range(len(m)))
fig, ax = plt.subplots(1, 3, figsize=(17, 5.2))
plt.colorbar(ax[0].contourf(ph, th, F, 30, cmap="viridis"), ax=ax[0])
for a in np.arange(-3, 7, 1.0):
    ax[0].plot(ph[:, 0], a + io[s] * ph[:, 0], "w-", lw=0.9)
ax[0].set(ylim=(0, 2 * np.pi), xlabel="Boozer φ", ylabel="Boozer θ", title=f"|B| on the surface ι = {io[s]:.4f}; field lines are straight")
for c in range(len(m)):  # surface 0 is left out: its rotational transform is not converged
    if not (m[c] == 0 and n[c] == 0) and np.abs(B[1:, c] / mean[1:]).max() > 0.03:
        ax[1].plot(io[1:], B[1:, c] / mean[1:], "o-", ms=3, label=f"({int(m[c])},{int(n[c])})")
ax[1].legend(fontsize=8, ncol=2)
ax[1].set(xlabel="ι", title="|B| spectrum / mean: (m, n)")
x = np.linspace(0.33, 0.45, 400)
ax[2].plot(x, 1 / (5 * x - 2), "k:", lw=0.8)
ax[2].plot(io[1:], f[1:], "ro")
ax[2].axvline(0.4, c="b", lw=0.8)
ax[2].set(ylim=(-40, 40), xlabel="ι", title="MDE response to cos(5θ−2φ): resonant at ι = 2/5")
fig.tight_layout()
fig.savefig("boozer.png", dpi=85)
