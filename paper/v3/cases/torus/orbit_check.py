"""Compare recorded field lines of the LyX paper with an independent integration.

    python orbit_check.py <device dir> <orbit csv> [lines] [turns]

The check uses its own Biot-Savart (angle form of the exact segment field), the ODE in the toroidal
angle in cylindrical coordinates, and scipy's adaptive DOP853 at a tolerance of 1e-12.
"""
import sys
import numpy as np
from scipy.integrate import solve_ivp

d, orbit = sys.argv[1], sys.argv[2]
n_lines = int(sys.argv[3]) if len(sys.argv) > 3 else 8
turns = int(sys.argv[4]) if len(sys.argv) > 4 else 20
L = lambda f: np.loadtxt(f"{d}/{f}.csv", delimiter=",")
A, E, I = L("coil_start"), L("coil_end"), L("coil_current_base")
X0 = L("starts").reshape(-1, 3)
t = (E - A) / np.linalg.norm(E - A, axis=1)[:, None]


def field(x):
    u, w = x - A, x - E
    s1, s2 = (u * t).sum(1), (w * t).sum(1)
    perp = u - s1[:, None] * t
    h2 = (perp ** 2).sum(1)
    f = I * (s1 / np.sqrt(h2 + s1 ** 2) - s2 / np.sqrt(h2 + s2 ** 2)) / h2
    return (f[:, None] * np.cross(t, perp)).sum(0)


def rhs(phi, y):
    R, z = y
    c, s = np.cos(phi), np.sin(phi)
    b = field(np.array([R * c, R * s, z]))
    bt = -b[0] * s + b[1] * c
    return [R * (b[0] * c + b[1] * s) / bt, R * b[2] / bt]


# the file holds one row per step, or all values in one row; keep the first steps only
need = 48 * turns
rows = []
with open(orbit) as f:
    for line in f:
        if line.startswith("#"):
            continue
        rows.append(np.array(line.split(","), float))
        if len(rows) >= need:
            break
P = np.array(rows).reshape(len(rows), -1, 3)
pick = np.linspace(0, P.shape[1] - 1, n_lines + 2).round().astype(int)[1:-1]
ph = 2 * np.pi * np.arange(1, turns + 1)
for k in pick:
    x = X0[k]
    s = solve_ivp(rhs, (0, ph[-1]), [np.hypot(x[0], x[1]), x[2]], method="DOP853", t_eval=ph, rtol=1e-12, atol=1e-13)
    q = P[47::48, k]
    r = np.c_[np.hypot(q[:, 0], q[:, 1]), q[:, 2]]
    if s.status != 0:  # leaves the confined region in both, or is reported
        print("line %3d R %.3f Z %+.3f  leaves in the check; paper ends at R %.2f" % (k, np.hypot(*x[:2]), x[2], r[-1, 0]))
        continue
    e = np.hypot(*(r - s.y.T).T)
    print("line %3d R %.3f Z %+.3f  one turn %.1e m  %d turns %.1e m" % (k, np.hypot(*x[:2]), x[2], e[0], turns, e.max()))
