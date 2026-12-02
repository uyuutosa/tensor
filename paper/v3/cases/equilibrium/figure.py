"""Draw the equilibrium the paper computed (results/*.csv) into equilibrium.png."""
import sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

d = sys.argv[1] if len(sys.argv) > 1 else "results"
L = lambda f: np.loadtxt(f, delimiter=",", comments="#")
R, Z = L("grid_r.csv"), L("grid_z.csv")
psi = L(f"{d}/psi.csv").reshape(len(R), len(Z))
I = L(f"{d}/I.csv").reshape(len(R), len(Z))
w, v = L("weight_r.csv"), L("weight_z.csv")
J = L(f"{d}/J.csv").ravel()
lam = float(open(f"{d}/lambda.csv").read().split()[-1]) if False else None
cr, cz = L("coil_r.csv"), L("coil_z.csv")
RR, ZZ = np.meshgrid(R, Z, indexing="ij")
fig, ax = plt.subplots(figsize=(6.4, 6.4), facecolor="#0b0d12")
ax.set_facecolor("#0b0d12")
dens = I / np.outer(w, v)
ax.contourf(RR, ZZ, np.ma.masked_less_equal(dens, 0), 24, cmap="inferno")
ax.contour(RR, ZZ, psi, 40, colors="#6fb3ff", linewidths=0.5, alpha=0.7)
pb = float(sys.argv[2]) if len(sys.argv) > 2 else None
if pb is not None:
    ax.contour(RR, ZZ, psi, [pb], colors="#ff6a4d", linewidths=1.6)
for (rc, zc, j) in zip(cr, cz, J):
    ax.add_patch(plt.Rectangle((rc - 0.09, zc - 0.09), 0.18, 0.18, color="#9aa7ff"))
    ax.text(rc, zc + 0.16, f"{j / 0.0833333:+.2f}", color="#c8ccd4", ha="center", fontsize=8)
ax.set_xlim(0.9, 5.4); ax.set_ylim(-2.4, 2.4); ax.set_aspect("equal")
ax.set_xlabel("R [m]", color="#c8ccd4"); ax.set_ylabel("Z [m]", color="#c8ccd4")
ax.tick_params(colors="#8a90a0")
for s in ax.spines.values():
    s.set_color("#3a3f4b")
ax.set_title("Free-boundary equilibrium: flux surfaces, plasma current, separatrix\n"
             "(PF coil currents in units of the plasma current)", color="#e8eaf0", fontsize=10)
fig.tight_layout()
fig.savefig("equilibrium.png", dpi=150, facecolor=fig.get_facecolor())
