"""numpy mirror of the equilibrium paper, step for step (AGM elliptic integrals, Chebyshev
interpolation, Newton–Schulz inverse, Picard iteration). Used to check the paper's numbers.

    python reference.py [picard iterations]
"""
import sys
import numpy as np

T = int(sys.argv[1]) if len(sys.argv) > 1 else 150
L = lambda f: np.loadtxt(f, delimiter=",")
R = L("grid_r.csv"); Z = L("grid_z.csv"); w = L("weight_r.csv"); v = L("weight_z.csv")
m = L("modes.csv"); h = L("halves.csv")
Rc = L("coil_r.csv"); Zc = L("coil_z.csv")
xi = L("point_r.csv"); zeta = L("point_z.csv")
sig = L("select_psi.csv"); tau = L("select_dr.csv"); ups = L("select_dz.csv")
PI = 3.141593

# Green's functions: grid -> grid (r,z,p,q) and coils -> grid (r,z,c)
Rr, Zz, Rp, Zq = R[:, None, None, None], Z[None, :, None, None], R[None, None, :, None], Z[None, None, None, :]
d = (Rr + Rp) ** 2 + (Zz - Zq) ** 2
o = ((Rr - Rp) ** 2 + (Zz - Zq) ** 2 < 0.000001).astype(float)
mu = 4 * Rr * Rp / (d + o * w[None, None, :, None] * v[None, None, None, :] / PI)
D = (R[:, None, None] + Rc[None, None, :]) ** 2 + (Z[None, :, None] - Zc[None, None, :]) ** 2
ka = 4 * R[:, None, None] * Rc[None, None, :] / D
A, B, S = np.ones_like(mu), np.sqrt(1 - mu), np.zeros_like(mu)
al, be, Ga = np.ones_like(ka), np.sqrt(1 - ka), np.zeros_like(ka)
s = 1.0
for j in range(8):
    u = (A - B) / 2; y = np.sqrt(A * B)
    Pi = (al - be) / 2; Om = np.sqrt(al * be)
    S = S + s * u * u; Ga = Ga + s * Pi * Pi
    A = (A + B) / 2; B = y
    al = (al + be) / 2; be = Om
    s = 2 * s
G = 2 * PI * np.sqrt(Rr * Rp / mu) * S / A
H = 2 * PI * np.sqrt(R[:, None, None] * Rc[None, None, :] / ka) * Ga / al

# Chebyshev interpolation at the constraint points
th = np.arccos((R - 3) / 1.55); vt = np.arccos(Z / 1.6)
C = 0.05 * h[:, None] * np.cos(m[:, None] * th[None, :])          # (a, r)
Lb = 0.05 * h[:, None] * np.cos(m[:, None] * vt[None, :])         # (b, z)
ph = np.arccos((xi - 3) / 1.55); vp = np.arccos(zeta / 1.6)
cR = np.cos(m[None, :] * ph[:, None]); cZ = np.cos(m[None, :] * vp[:, None])    # (k, a)
dR = m[None, :] * np.sin(m[None, :] * ph[:, None]) / np.sin(ph)[:, None] / 1.55
dZ = m[None, :] * np.sin(m[None, :] * vp[:, None]) / np.sin(vp)[:, None] / 1.6
Q = np.einsum("ka,ar,kb,bz->krz", cR, C, cZ, Lb)
QR = np.einsum("ka,ar,kb,bz->krz", dR, C, cZ, Lb)
QZ = np.einsum("ka,ar,kb,bz->krz", cR, C, dZ, Lb)
Lc = np.einsum("ek,krz->erz", sig, Q) + np.einsum("ek,krz->erz", tau, QR) + np.einsum("ek,krz->erz", ups, QZ)
M = np.einsum("erz,rzc->ec", Lc, H)
N = M.T @ M + 0.0001 * np.eye(len(Rc))
X = np.eye(len(Rc)) / np.trace(N)
for i in range(60):
    X = 2 * X - X @ N @ X
K = X @ M.T                                                       # (c, e)

Um = ((Z[None, :] > -0.8) & (Z[None, :] < 1.0) & (R[:, None] > 1.8) & (R[:, None] < 4.2)).astype(float)
ZX = zeta[3]
I = np.zeros((len(R), len(Z)))
I[np.abs(R - 3).argmin(), np.abs(Z).argmin()] = 0.0833333
for t in range(T):
    pp = np.einsum("rzpq,pq->rz", G, I)
    b = -np.einsum("erz,rz->e", Lc, pp)
    J = K @ b
    psi = pp + H @ J
    pa = (psi - 1000 * (1 - Um)).max()
    pb = np.einsum("rz,rz->", Q[3], psi)
    ph_ = (psi - pa) / (pb - pa)
    q = Um * (ph_ >= 0) * (ph_ < 1) * (Z[None, :] > ZX) * (1 - ph_)
    f = (0.3 * R[:, None] / 3 + 0.7 * 3 / R[:, None]) * q * np.sqrt(q)
    e = w[:, None] * v[None, :] * f
    I = 0.7 * I + 0.3 * 0.0833333 * e / e.sum()
print("J =", np.round(J, 6))
print("psi_axis =", pa, " psi_boundary =", pb)
np.save("ref_psi.npy", psi); np.save("ref_I.npy", I)
