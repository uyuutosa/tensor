"""Independent check of a stellarator with pressure: the strong form J x B - grad p, evaluated from the coefficients u on a
fresh grid with spectral derivatives, the net toroidal current, and the axis. pressure_check.py <results> <A> <beta> <L> <M> <N>"""
import sys
import numpy as np
from basis import setup, radial


def load(d, f="u.csv"): return np.array([float(v) for v in open(f"{d}/{f}").read().replace("\n", ",").split(",") if v.strip() and not v.startswith("#")])


def fields(u, A, L, M, N, rho, nt=48, nz=32, NFP=5, kap=2.0, zero=None):
    """R, Z and lambda with derivatives on (rho, theta, zeta), then B and its covariant components."""
    r0 = 1 / A; b = [(0, 0, 1.0, 0.0), (1, 0, r0 * (1 + kap) / 2, r0 * (1 + kap) / 2), (1, NFP, r0 * (1 - kap) / 2, -r0 * (1 - kap) / 2)]
    S = setup(L, M, N, NFP, 2, 4, 1, [x[:3] for x in b], [(x[0], x[1], x[3]) for x in b]); nR, nZ, nL = (len(S[k]) for k in ("mR", "mZ", "mL")); ni = u.size - nR - nZ - nL
    th, ze = 2 * np.pi * np.arange(nt) / nt, 2 * np.pi / NFP * np.arange(nz) / nz; sh = (rho.size, nt, nz); f = {k: np.zeros((4, *sh)) for k in "RZL"}

    def add(k, m, n, c, fixed, par):
        g, dg = radial(m, 0 if c[0] is None else c[0], rho, fixed); al = m * th[:, None] - n * ze[None]; C, Sn = np.cos(al), np.sin(al)
        v = (C, -m * Sn, n * Sn) if par == "c" else (Sn, m * C, -n * C)
        f[k] += c[1] * np.array([g[:, None, None] * v[0], dg[:, None, None] * v[0], g[:, None, None] * v[1], g[:, None, None] * v[2]])
    for (m, n, rr, zz) in b: add("R", m, n, (0, rr), 0, "c"); add("Z", m, n, (0, zz), 0, "s")
    i = 0
    for k, l, fx, par in (("R", "mR", 1, "c"), ("Z", "mZ", 1, "s"), ("L", "mL", 0, "s")):
        for m, n, j in S[l]: add(k, m, n, (j, u[i]), fx, par); i += 1
    io = sum(u[i + j] * rho ** (2 * j) for j in range(ni))[:, None, None]; psi = 2 * rho[:, None, None]
    R, Rr, Rt, Rz = f["R"]; Z, Zr, Zt, Zz = f["Z"]; J = R * (Rr * Zt - Rt * Zr)
    Bt, Bz = psi * (io - f["L"][3]) / J, psi * (1 + f["L"][2]) / J; BR, BZ, Bp = Bt * Rt + Bz * Rz, Bt * Zt + Bz * Zz, Bz * R
    cov = np.array([BR * Rr + BZ * Zr, BR * Rt + BZ * Zt, BR * Rz + BZ * Zz + Bp * R])
    return dict(R=R, Z=Z, J=J, Bt=Bt, Bz=Bz, B2=BR**2 + BZ**2 + Bp**2, cov=cov, g=(Rr, Rt, Rz, Zr, Zt, Zz), io=io, nz=nz, nt=nt)


def check(u, A, beta, L, M, N, n=40, full=False):
    x = np.cos(np.pi * np.arange(n + 1) / n); rho = .03 + .97 * (1 + x) / 2; c = np.r_[2, np.ones(n - 1), 2] * (-1.) ** np.arange(n + 1)
    D = np.outer(c, 1 / c) / (x[:, None] - x[None] + np.eye(n + 1)); D = (D - np.diag(D.sum(1))) * 2 / .97
    F = fields(u, A, L, M, N, rho); d = lambda a: np.einsum("ij,jkl->ikl", D, a)
    kt, kz = np.fft.fftfreq(F["nt"], 1 / F["nt"]), 5 * np.fft.fftfreq(F["nz"], 1 / F["nz"])
    dt = lambda a: np.fft.ifft(1j * kt[:, None] * np.fft.fft(a, axis=1), axis=1).real; dz = lambda a: np.fft.ifft(1j * kz * np.fft.fft(a, axis=2), axis=2).real
    Br, Bt, Bz = F["cov"]; J = F["J"]; jr, jt, jz = (dt(Bz) - dz(Bt)), (dz(Br) - d(Bz)), (d(Bt) - dt(Br))   # sqrt(g) J^i
    p0 = beta / 2 * (2 / (2.0 / A**2)) ** 2; pr = -2 * p0 * rho[:, None, None]
    Fr, Ft, Fz = jt * F["Bz"] - jz * F["Bt"] - pr, -jr * F["Bz"], jr * F["Bt"]
    Rr, Rt, Rz, Zr, Zt, Zz = F["g"]; R = F["R"]   # |F|^2 with the inverse metric: F = F_i grad(x^i)
    G = np.zeros((3, 3, *J.shape)); e = [(Rr, Zr, 0 * R), (Rt, Zt, 0 * R), (Rz, Zz, R)]
    for i in range(3):
        for j in range(3): G[i, j] = sum(a * b for a, b in zip(e[i], e[j]))
    V = np.array([Fr, Ft, Fz]); gi = np.linalg.inv(np.moveaxis(G, (0, 1), (-2, -1))); sz = lambda V: np.einsum("iabc,abcij,jabc->abc", V, gi, V)
    P = sz(np.array([pr + 0 * J, 0 * J, 0 * J])); B2 = F["B2"] / 2; M2 = sz(np.array([d(B2), dt(B2), dz(B2)]))
    w = np.gradient(-rho)[:, None, None] * J; ok = (rho > .1)[:, None, None] * w; av = lambda q: np.sqrt((ok * q).sum() / ok.sum())
    cur = Bt.mean((1, 2)); tot = (Bz * 1).mean((1, 2))[0]
    out = dict(res_p=av(sz(V)) / av(P) if beta else np.nan, res_b=av(sz(V)) / av(M2), iax=u[-5], ied=u[-5:].sum(), cur=abs(cur).max() / abs(tot))
    ax = fields(u, A, L, M, N, np.array([1e-6])); out["Rax"] = ax["R"][0, :, 0].mean(); out["Rax2"] = ax["R"][0, :, 16].mean(); out["W"] = w
    ed = fields(u, A, L, M, N, np.array([1.0])); out["beta_axis"] = beta
    b0 = np.sqrt(ax["B2"]).mean(); out["beta_true"] = 2 * p0 / b0**2
    return (out, F, rho) if full else out


if __name__ == "__main__":
    d, A, beta, L, M, N = sys.argv[1], *map(float, sys.argv[2:4]), *map(int, sys.argv[4:7]); o = check(np.loadtxt("combine.csv", delimiter=",") @ load(d), A, beta, L, M, N)
    print("beta %.3f (2p0/B^2 on the axis %.4f): |JxB-grad p| / |grad p| = %.2e, / |grad B^2/2| = %.2e; net current %.1e; iota axis %.5f edge %.5f; axis R %.5f %.5f" % (beta, o["beta_true"], o["res_p"], o["res_b"], o["cur"], o["iax"], o["ied"], o["Rax"], o["Rax2"]))
