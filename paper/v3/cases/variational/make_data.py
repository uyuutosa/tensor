"""make_data.py <case> [L M N]: data files of the variational equilibrium paper.
   solovev : axisymmetric, exact solution known
   ellipse:<A>[:<beta>] : rotating ellipse, kappa 2, 5 periods, no net current (the paper finds iota);
                          pressure p0 (1 - rho^2) with 2 p0 / B0^2 = beta (default 0: vacuum)"""
import sys
import numpy as np
from basis import setup, basis
case = sys.argv[1]; LMN = [int(v) for v in sys.argv[2:5]]
if case == "solovev":
    import solovev as E
    L, M, N = LMN or (10, 8, 0); NFP, nz, ni = 1, 1, 0
    b = E.boundary()
else:
    A, beta, kap = float(case.split(":")[1]), float((case.split(":") + ["0"])[2]), 2.0
    L, M, N = LMN or (4, 4, 2); NFP, nz, ni = 5, 12 if N < 3 else 16, 5
    r0 = 1 / A
    b = [(0, 0, 1.0, 0.0), (1, 0, r0 * (1 + kap) / 2, r0 * (1 + kap) / 2), (1, NFP, r0 * (1 - kap) / 2, -r0 * (1 - kap) / 2)]
S = setup(L, M, N, NFP, L + 4, 4 * M, nz, [x[:3] for x in b], [(x[0], x[1], x[3]) for x in b])
r, t, z = S["pts"]
if case == "solovev":
    flux, io, p = 2 * r * E.Phib / (2 * np.pi), E.iota(r), E.pressure(r)
else:
    flux, io = 2 * r, 0 * r
    p = beta / 2 * (2 / (kap * r0 * r0)) ** 2 * (1 - r * r)  # B0 = 2 / (kappa r0^2) for the flux rho^2
from basis import radial
rows = [(m, n, *radial(m, j, r, 1), 1, 0, 0, 0) for m, n, j in S["mR"]]
rows += [(m, n, *radial(m, j, r, 1), 0, 1, 0, 0) for m, n, j in S["mZ"]]
rows += [(m, n, *radial(m, j, r, 0), 0, 0, 1, 0) for m, n, j in S["mL"]]
blocks, T = {}, np.eye(len(rows) + ni)  # per (kind, m, n), combine the radial functions so that they are orthonormal in an energy-like product
x, wx = np.polynomial.legendre.leggauss(60); x, wx = (x + 1) / 2, wx / 2
for k, v in enumerate(rows): blocks.setdefault((v[4:8], v[0], v[1]), []).append(k)
for (kind, m, n), ix in blocks.items():
    fixed = not kind[2]; g = [radial(m, j, x, fixed) for j in range(len(ix))]
    B = np.array([[(wx * x * (a[1] * c[1] * (1 if fixed else x * x) + (m * m / x**2 if fixed else m * m + n * n) * a[0] * c[0])).sum() for c in g] for a in g])
    T[np.ix_(ix, ix)] = np.linalg.inv(np.linalg.cholesky(B)).T
    G, H = (np.array([rows[i][q] for i in ix]) for q in (2, 3)); Tk = T[np.ix_(ix, ix)].T
    for i, a, c in zip(ix, Tk @ G, Tk @ H): rows[i] = (m, n, a, c, *kind)
rows += [(0, 0, r ** (2 * j), 0 * r, 0, 0, 1, 1) for j in range(ni)]
sv = lambda f, a: np.savetxt(f + ".csv", np.atleast_2d(a).T if np.ndim(a) == 1 else a, delimiter=",", fmt="%.17g")
sv("combine", T)  # raw coefficients = combine @ u
sv("mode_m", [x[0] for x in rows]); sv("mode_n", [x[1] for x in rows])
sv("radial", np.array([x[2] for x in rows])); sv("radial_slope", np.array([x[3] for x in rows]))
for i, f in enumerate(("is_r", "is_z", "is_lambda", "is_iota")): sv(f, np.array([x[4 + i] for x in rows], float))
g = [(radial(m, 0, r, 0)) for m, n, *_ in b]
sv("edge_m", [x[0] for x in b]); sv("edge_n", [x[1] for x in b]); sv("edge_r", [x[2] for x in b]); sv("edge_z", [x[3] for x in b])
sv("edge_radial", np.array([x[0] for x in g])); sv("edge_slope", np.array([x[1] for x in g]))
sv("theta", t); sv("zeta", z); sv("weight", S["W"]); sv("flux", flux); sv("iota", io); sv("pressure", p); sv("rho", r)
sv("er", [1., 0, 0]); sv("ez", [0., 1, 0]); sv("ep", [0., 0, 1])
print(case, "unknowns", len(rows), "points", r.size)
