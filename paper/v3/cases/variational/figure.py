"""figure.py <directory of study.sh>: every number is read from the results."""
import os, sys
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, numpy as np, solovev as E, pressure_check as pc
O = sys.argv[1]; L = lambda d, f: np.loadtxt(f"{O}/{d}/res/{f}.csv", delimiter=",", comments="#")
raw = lambda d: np.loadtxt(f"{O}/{d}/combine.csv", delimiter=",") @ pc.load(f"{O}/{d}/res")
chk = lambda d, A, b, *lmn: pc.check(raw(d), A, b, *lmn)
fig, ax = plt.subplots(2, 3, figsize=(14, 8.4)); ax = ax.ravel()
R, Z = L("s10", "R").reshape(14, 32), L("s10", "Z").reshape(14, 32)
gr, gz = np.meshgrid(np.linspace(2, 3.8, 200), np.linspace(-1.4, 1.4, 200)); lab = E.label(gr, gz); rho = np.loadtxt(f"{O}/s10/rho.csv").reshape(14, 32)[:, 0]
ax[0].contour(gr, gz, lab, levels=E.rootx(rho)[2::2] / np.sqrt(E.xb), colors="0.6", linewidths=3); ax[0].plot(np.c_[R, R[:, :1]][2::2].T, np.c_[Z, Z[:, :1]][2::2].T, "r", lw=.8)
ax[0].set(aspect="equal", xlabel="R", ylabel="Z", title="axisymmetric: paper (red), exact (grey)")
er, n = [], []
for l in (6, 8, 10, 12):
    e = E.label(L(f"s{l}", "R"), L(f"s{l}", "Z")) - E.rootx(np.loadtxt(f"{O}/s{l}/rho.csv")) / np.sqrt(E.xb); er.append([abs(e).max(), np.sqrt((e**2).mean())]); n.append(raw(f"s{l}").size)
ax[1].semilogy(n, er, "o-"); ax[1].legend(["largest", "rms"]); ax[1].set(xlabel="unknowns", title="axisymmetric: error of the flux label")
for d, col, t in (("v653", "0.5", "no pressure"), ("p04", "C3", "beta 0.04")):
    R, Z = L(d, "R").reshape(10, 20, 16), L(d, "Z").reshape(10, 20, 16)
    for k, s in ((0, "-"), (8, "--")):
        for j in range(0, 10, 3): ax[2].plot(np.r_[R[j, :, k], R[j, 0, k]], np.r_[Z[j, :, k], Z[j, 0, k]], s, color=col, lw=1, label=t if j + k == 0 else None)
ax[2].legend(); ax[2].set(aspect="equal", xlabel="R", ylabel="Z", title="stellarator, two sections half a period apart")
for a, d in ((10, "v863"), (20, "r20"), (40, "r40")): ax[3].loglog(a, .5 - raw(d)[-5], "C0o", label="paper" if a == 10 else None)
v = .5 - raw("v863")[-5]; ax[3].loglog([10, 40], [v, v / 16], "k:", label="slope -2"); ax[3].set_xticks([10, 20, 40], ["10", "20", "40"]); ax[3].minorticks_off(); ax[3].legend(); ax[3].set(xlabel="aspect ratio A", title="no pressure: 0.5 - iota on the axis")
c = {b: chk(d, 10, b, 6, 5, 3) for b, d in ((0, "v653"), (.005, "p005"), (.01, "p01"), (.02, "p02"), (.03, "p03"), (.04, "p04"))}; m = lambda o: (o["Rax"] + o["Rax2"]) / 2
b = np.array(list(c)); ax[4].plot(100 * b, [m(o) - m(c[0]) for o in c.values()], "o-", label="paper, A = 10"); io = c[0]["iax"] / 2 + c[0]["ied"] / 2
ax[4].plot(100 * b, b / (4 * io**2), "k:", label="beta R / 4 iota^2 (small beta, large A)"); ax[4].legend(); ax[4].set(xlabel="beta [%]", title="shift of the magnetic axis")
ax[5].semilogy(100 * b[1:], [o["res_p"] for o in list(c.values())[1:]], "o-", label="276 unknowns"); ax[5].semilogy([2], [chk("p02l", 10, .02, 4, 4, 2)["res_p"]], "s", label="116 unknowns")
ax[5].axhline(1 / 3, c="k", ls=":", label="control: 1.5 times the pressure"); ax[5].set(ylim=(.01, 1), xlabel="beta [%]", title="|J x B - grad p| / |grad p|"); ax[5].legend()
for q, d, d0, A, bb in (("A=20", "q20", "r20", 20, .002), ("A=40", "q40", "r40", 40, .001)):
    o, o0 = chk(d, A, bb, 6, 5, 3), chk(d0, A, 0, 6, 5, 3); print(q, "shift %.6f, beta R / 4 iota^2 = %.6f" % (m(o) - m(o0), o["beta_true"] / (4 * ((o0["iax"] + o0["ied"]) / 2) ** 2)))
print("A=10 beta .005 shift %.6f formula %.6f" % (m(c[.005]) - m(c[0]), c[.005]["beta_true"] / 4 / io**2)); print("control", chk("p02", 10, .03, 6, 5, 3)["res_p"])
fig.tight_layout(); fig.savefig("variational.png", dpi=110)
