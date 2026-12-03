"""Reshape the line paper's records (start-of-step values) into the Boozer paper's data. No physics here."""
import numpy as np
T, keep = 28800, np.arange(3, 12)
import sys
src = sys.argv[1] if len(sys.argv) > 1 else "lines"  # the results directory of lines/lines.lyx
rd = lambda f, **k: np.loadtxt(f"{src}/{f}" if f != "starts.csv" else "lines/starts.csv", delimiter=",", comments="#", **k)
def S(f, a):
    a = np.asarray(a)
    with open(f, "w") as o:
        if a.ndim > 2: o.write("# shape: " + ",".join(map(str, a.shape)) + "\n"); a = a.reshape(-1, 1)
        np.savetxt(o, a if a.ndim == 2 else a.reshape(-1, 1), delimiter=",", fmt="%.17g")
x0 = rd("starts.csv"); x = np.r_[x0[None], rd("path.csv", max_rows=T).reshape(-1, 12, 3)][:T]
S("x.csv", x[:, keep]); S("chi.csv", np.r_[np.zeros((1, 12)), rd("chi.csv", max_rows=T)][:T][:, keep])
for f in ("bsq", "chidot", "winddot"): S(f + ".csv", rd(f + ".csv")[::12][:T][:, keep])
t = (np.arange(T) + .5) / T
S("phi.csv", np.arange(T) * 2 * np.pi / 384); S("tau.csv", t)
m, k = zip(*[(m, k) for m in range(0, 11) for k in range(-5, 6) if m > 0 or k >= 0])
m, k = np.array(m, float), np.array(k, float)
S("m.csv", m); S("n.csv", 12 * k); z = (m == 0) & (k == 0); S("zero.csv", z * 1.); S("factor.csv", np.where(z, 1., 2.))
S("lam.csv", [1., 1, 0]); S("ez.csv", [0., 0, 1]); print(len(m), "modes")
