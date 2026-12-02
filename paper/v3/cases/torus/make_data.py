"""Coil geometry, Runge-Kutta tableau and start points for the torus paper.

Writes the CSV files the LyX paper reads. Lengths in metres; currents in units
of one toroidal-field coil current (the field-line direction does not depend
on mu0/4pi).

    python make_data.py [I_P] [n_lines]
"""
import sys
import numpy as np
from scipy.integrate._ivp import dop853_coefficients as dop

R0 = 3.0
N_TF, R_TF = 12, 1.4
I_P = float(sys.argv[1]) if len(sys.argv) > 1 else 1 / 12
N_LINES = int(sys.argv[2]) if len(sys.argv) > 2 else 160
A_ELM, TH_ELM, DTH, DPH = 1.2, np.radians(40), np.radians(12), np.radians(20)


def polyline(pts, base, elm):
    """Start points, end points, base and ELM unit currents of a closed polyline."""
    n = len(pts)
    return pts, np.roll(pts, -1, axis=0), np.full(n, base), np.full(n, elm)


def torus_point(phi, th, a):
    phi, th = np.broadcast_arrays(np.asarray(phi, float), np.asarray(th, float))
    R = R0 + a * np.cos(th)
    return np.c_[R * np.cos(phi), R * np.sin(phi), a * np.sin(th)]


segs = []
for c in range(N_TF):  # rectangular toroidal-field coils: a square-section donut
    phi = 2 * np.pi * c / N_TF
    R = np.array([R0 - R_TF, R0 + R_TF, R0 + R_TF, R0 - R_TF])
    Z = np.array([-R_TF, -R_TF, R_TF, R_TF])
    segs.append(polyline(np.c_[R * np.cos(phi), R * np.sin(phi), Z], 1.0, 0.0))
ph = np.linspace(0, 2 * np.pi, 96, endpoint=False)  # plasma current ring
segs.append(polyline(np.c_[R0 * np.cos(ph), R0 * np.sin(ph), 0 * ph], I_P, 0.0))
for row in (+1, -1):  # ELM coils: two rows of six window frames, n = 3 (alternating sign)
    for k in range(6):
        pc = (k + 0.5) * np.pi / 3
        thc = row * TH_ELM
        f = np.linspace(pc - DPH, pc + DPH, 7)
        t = np.linspace(thc - DTH, thc + DTH, 4)
        frame = np.r_[torus_point(f[:-1], thc - DTH, A_ELM),
                      torus_point(pc + DPH + 0 * t[:-1], t[:-1], A_ELM),
                      torus_point(f[::-1][:-1], thc + DTH, A_ELM),
                      torus_point(pc - DPH + 0 * t[:-1], t[::-1][:-1], A_ELM)]
        segs.append(polyline(frame, 0.0, (-1.0) ** k))
A0 = np.vstack([s[0] for s in segs]); A1 = np.vstack([s[1] for s in segs])
J = np.concatenate([s[2] for s in segs]); M = np.concatenate([s[3] for s in segs])


def save(name, a, shape=None):
    with open(name, "w") as f:
        if shape:
            f.write("# shape: " + ",".join(map(str, shape)) + "\n")
            a = a.reshape(-1, 1)
        np.savetxt(f, a, delimiter=",", fmt="%.17g")


if __name__ == "__main__":
    save("coil_start.csv", A0); save("coil_end.csv", A1)
    save("coil_current_base.csv", J.reshape(-1, 1)); save("coil_current_elm.csv", M.reshape(-1, 1))
    save("coil_length2.csv", ((A1 - A0) ** 2).sum(1).reshape(-1, 1))
    S = 12
    save("butcher_a.csv", dop.A[:S, :S]); save("butcher_b.csv", dop.B[:S].reshape(-1, 1))
    save("delta.csv", np.eye(3))
    eps = np.zeros((3, 3, 3))
    for i, j, l, v in [(0,1,2,1),(1,2,0,1),(2,0,1,1),(0,2,1,-1),(2,1,0,-1),(1,0,2,-1)]:
        eps[i, j, l] = v
    save("levi_civita.csv", eps, (3, 3, 3))
    save("omega.csv", np.array([[0, -1, 0], [1, 0, 0], [0, 0, 0]], float))
    save("lam.csv", np.array([[1.0], [1.0], [0.0]]))
    r = np.linspace(0.08, 0.9, N_LINES)
    save("starts.csv", np.c_[R0 + r, 0 * r, 0 * r])
    print(f"segments {len(A0)}, lines {N_LINES}")
