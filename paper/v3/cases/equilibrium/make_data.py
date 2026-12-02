"""Data for the equilibrium paper: grid, quadrature weights, coils, constraint points.

    python make_data.py [N]

Everything else (Green's functions, Chebyshev interpolation, the coil solve and the
Picard iteration) is computed by the paper itself.
"""
import sys
import numpy as np

N = int(sys.argv[1]) if len(sys.argv) > 1 else 40
RMIN, RMAX, ZMIN, ZMAX = 1.45, 4.55, -1.6, 1.6
COILS = [(2.9, -2.1), (5.1, 1.3), (5.1, -1.3), (1.2, 1.6), (1.2, -1.6), (3.0, 2.1)]   # PF coils (R, Z)
POINTS = [(3.8, 0.0), (2.3, 0.0), (3.0, 0.8), (3.1, -1.15)]   # three boundary points, then the X-point


def cheb(n, lo, hi):
    th = (2 * np.arange(n) + 1) * np.pi / (2 * n)
    w = np.array([2 / n * (1 - 2 * sum(np.cos(2 * m * t) / (4 * m * m - 1) for m in range(1, n // 2 + 1)))
                  for t in th])                                   # Fejér's first rule
    return lo + (hi - lo) * (np.cos(th) + 1) / 2, w * (hi - lo) / 2


def save(name, a):
    np.savetxt(name, np.atleast_2d(np.asarray(a, float)).reshape(len(a), -1), delimiter=",", fmt="%.17g")


if __name__ == "__main__":
    r, wr = cheb(N, RMIN, RMAX)
    z, wz = cheb(N, ZMIN, ZMAX)
    save("grid_r.csv", r); save("grid_z.csv", z)
    save("weight_r.csv", wr); save("weight_z.csv", wz)
    save("eye.csv", np.eye(N))
    save("modes.csv", np.arange(N)); save("halves.csv", np.r_[0.5, np.ones(N - 1)])
    save("coil_r.csv", [c[0] for c in COILS]); save("coil_z.csv", [c[1] for c in COILS])
    save("coil_eye.csv", np.eye(len(COILS)))
    save("point_r.csv", [p[0] for p in POINTS]); save("point_z.csv", [p[1] for p in POINTS])
    # Constraint rows e: psi(boundary point k) - psi(X) for k = 1..3, then dpsi/dR and dpsi/dZ at X.
    sig = np.zeros((5, 4)); tau = np.zeros((5, 4)); ups = np.zeros((5, 4))
    for e in range(3):
        sig[e, e], sig[e, 3] = 1, -1
    tau[3, 3] = 1; ups[4, 3] = 1
    save("select_psi.csv", sig); save("select_dr.csv", tau); save("select_dz.csv", ups)
    print(f"grid {N}x{N}, {len(COILS)} coils, {len(POINTS)} points")
