"""Independent check of the stellarator: the vacuum field inside the same boundary from Laplace's equation
(method of fundamental solutions), compared with the field of the paper at its points. vacuum_check.py <results> <A> (data files must match)."""
import sys
import numpy as np
from scipy.integrate import solve_ivp
d, A = sys.argv[1], float(sys.argv[2]); NFP, kap, r0 = 5, 2.0, 1 / A
L = lambda f: np.loadtxt(f"{d}/{f}.csv", delimiter=",", comments="#")
b1, b2 = r0 * (1 + kap) / 2, r0 * (1 - kap) / 2


def surf(t, z, s=1.0):
    R = 1 + s * (b1 * np.cos(t) + b2 * np.cos(t - NFP * z)); Z = s * (b1 * np.sin(t) - b2 * np.sin(t - NFP * z))
    return np.c_[R * np.cos(z), R * np.sin(z), Z]


def grid(nt, nz):
    t, z = np.meshgrid(2 * np.pi * np.arange(nt) / nt, 2 * np.pi / NFP * np.arange(nz) / nz, indexing="ij"); return t.ravel(), z.ravel()


ts, zs = grid(40, 32); tc, zc = grid(60, 48)
src = [surf(ts, zs + 2 * np.pi / NFP * k, 1.7) for k in range(NFP)]
def grad(x):  # gradient of the sum of 1/distance over the periods: (points, sources, 3)
    g = 0
    for s in src:
        v = x[:, None] - s[None]; g = g - v / (v**2).sum(2)[..., None] ** 1.5
    return g
h = 1e-5; xc = surf(tc, zc)
n = np.cross(surf(tc + h, zc) - surf(tc - h, zc), surf(tc, zc + h) - surf(tc, zc - h)); n /= np.linalg.norm(n, axis=1)[:, None]
tor = lambda x: np.c_[-x[:, 1], x[:, 0], 0 * x[:, 0]] / (x[:, 0] ** 2 + x[:, 1] ** 2)[:, None]
M = (grad(xc) * n[:, None]).sum(2); q = np.linalg.lstsq(M, -(tor(xc) * n).sum(1), rcond=1e-13)[0]
B = lambda x: tor(x) + np.einsum("psi,s->pi", grad(x), q)
t2, z2 = tc + .07, zc + .011; x2 = surf(t2, z2); n2 = np.cross(surf(t2 + h, z2) - surf(t2 - h, z2), surf(t2, z2 + h) - surf(t2, z2 - h)); n2 /= np.linalg.norm(n2, axis=1)[:, None]
print("reference: B.n/B on the edge, off the fitted points: max %.1e" % abs((B(x2) * n2).sum(1) / np.linalg.norm(B(x2), axis=1)).max())
R, Z, zeta, rho = L("R"), L("Z"), np.loadtxt("zeta.csv"), np.loadtxt("rho.csv")
cart = lambda v: np.c_[v[:, 0] * np.cos(zeta) - v[:, 2] * np.sin(zeta), v[:, 0] * np.sin(zeta) + v[:, 2] * np.cos(zeta), v[:, 1]]
# components of the paper are (R, Z, phi)
Bx = cart(L("N") / L("J")[:, None]); x = np.c_[R * np.cos(zeta), R * np.sin(zeta), Z]; Br = B(x)
s = (Bx * Br).sum() / (Br * Br).sum()
for name, m in (("all points", rho > -1), ("rho<0.9", rho < .9)):
    e = np.linalg.norm(Bx - s * Br, axis=1)[m] / np.linalg.norm(s * Br, axis=1)[m]; print(name, "|B - Bref|/|Bref| rms %.2e max %.2e" % (np.sqrt((e**2).mean()), e.max()))
e = np.linalg.norm(Bx - (Bx * tor(x)).sum() / (tor(x) ** 2).sum() * tor(x), axis=1) / np.linalg.norm(Bx, axis=1); print("control (plain 1/R field instead of the reference): rms %.2e" % np.sqrt((e**2).mean()))


def f(p, y):  # dR/dphi, dZ/dphi
    Rr, Zz = y; b = B(np.array([[Rr * np.cos(p), Rr * np.sin(p), Zz]]))[0]
    br, bp = b[0] * np.cos(p) + b[1] * np.sin(p), -b[0] * np.sin(p) + b[1] * np.cos(p); return [Rr * br / bp, Rr * b[2] / bp]


def line(y, n): return solve_ivp(f, (0, 2 * np.pi / NFP * n), y, t_eval=2 * np.pi / NFP * np.arange(n + 1), rtol=1e-9, atol=1e-11).y.T
y = np.array([1.0, 0.0])
for _ in range(4):  # Newton for the axis on Z=0
    F = line(y, 1)[-1] - y; D = np.c_[[(line(y + dl, 1)[-1] - line(y - dl, 1)[-1]) / 2e-5 for dl in (np.array([1e-5, 0]), np.array([0, 1e-5]))]].T
    y = y - np.linalg.solve(D - np.eye(2), F)
D = np.c_[[(line(y + dl, 1)[-1] - line(y - dl, 1)[-1]) / 2e-5 for dl in (np.array([1e-5, 0]), np.array([0, 1e-5]))]].T
print("axis R (zeta=0): %.6f" % y[0], "iota from the turning of neighbouring lines, per period, mod 1: %.5f" % (np.arccos(np.trace(D) / 2) / 2 / np.pi * NFP))
from basis import radial
u = np.array([float(v) for v in open(f"{d}/u.csv").read().replace("\n", ",").split(",") if v.strip() and not v.startswith("#")])
u = np.loadtxt("combine.csv", delimiter=",") @ u
m, nn, isr = (np.loadtxt(g + ".csv") for g in ("mode_m", "mode_n", "is_r"))
G0 = []; cnt = {}
for k in range(len(u)):
    key = (m[k], nn[k]); j = cnt.get(key, 0) if isr[k] else 0; cnt[key] = j + 1 if isr[k] else 0
    G0.append(radial(0, j, np.zeros(1), 1)[0][0] if isr[k] and m[k] == 0 else 0.)
print("axis R of the paper: %.6f" % (1 + (u * G0).sum()))
