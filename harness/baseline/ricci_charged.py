# document: paper/v3/cases/ricci/ricci.lyx
"""The Ricci tensor of the Kerr-Newman metric by finite differences (condition B: xarray).

A use of a variable under other indices than it was defined with is written
as a rename (``D.rename(c="i", p="j", q="l")``), matched by position as in the
document. The Kronecker deltas are identity matrices.
"""
import numpy as np
import xarray as xr
from xr_io import read, record, result


def eye(a, b, n=4):
    return xr.DataArray(np.eye(n), dims=(a, b))


M = 1  # f2
a = 0.0  # f3
Q = 0.5  # f4
s = read("points.csv", "n", "k")  # f5
Eta = read("eta.csv", "p", "q")  # f6
sigma = read("space.csv", "k")  # f9
tau = read("time.csv", "p")  # f10
zp = read("axis.csv", "p")  # f11
Pl = read("plane.csv", "p", "k")  # f12
Tu = read("turn.csv", "p", "k")  # f13
f = read("offset.csv", "g")  # f14
w = read("weight.csv", "g")  # f15
d = 0.01  # f16
Sh = read("shift.csv", "o", "k")  # f18
Wo = read("shift_weight.csv", "o", "e")  # f19
h = 0.02  # f20
C = read("centre.csv", "c", "g")  # f21
Co = read("shift_centre.csv", "o")  # f22
X = s + h * Sh + d * f * eye("c", "k")  # f23
rho = (sigma * X * X).sum("k") - a * a  # f24
z = (zp.rename(p="k") * X).sum("k")  # f25
y = 0.5 * (rho + np.sqrt(rho * rho + 4 * a * a * z * z))  # f26
r = np.sqrt(y)  # f27
H = (M * r * y - Q * Q / 2 * y) / (y * y + a * a * z * z)  # f28
e = ((r * Pl + a * Tu) * X).sum("k")  # f29
ell = tau + e / (y + a * a) + z * zp / r  # f30
G = Eta + 2 * H * ell * ell.rename(p="q")  # f31
D = 1 / d * (w * G).sum("g")  # f32
Omega = 0.5 * (D.rename(c="i", p="j", q="l") + D.rename(c="j", p="i", q="l") - D.rename(c="l", p="i", q="j"))  # f36
Hc = (C * H).sum(("c", "g"))  # f37
phi = (C * Eta.rename(p="k").rename(q="p") * ell).sum(("c", "g", "p"))  # f38
psi = (C * Eta.rename(p="l") * ell.rename(p="q")).sum(("c", "g", "q"))  # f39
gi = Eta.rename(p="k", q="l") - 2 * Hc * phi * psi  # f40
Gamma = (gi * Omega).sum("l")  # f41
S = 1 / h * (Wo * Gamma).sum("o")  # f43
Go = (Co * Gamma).sum("o")  # f44
Gb = Go.rename(i="p", j="q")  # f46
Gc = Gb.rename(k="l")  # f47
Tr = (eye("p", "k") * Gb.rename(q="l")).sum(("k", "p"))  # f48
Gl = Gc.rename(p="i", q="j")  # f49
Ga = Gb.rename(p="j", q="l")  # f50
Gd = Gc.rename(p="i", q="k")  # f51
Ra = (eye("e", "k") * S).sum(("e", "k"))  # f52
Rb = (eye("q", "k") * S.rename(j="q").rename(e="j")).sum(("k", "q"))  # f53
Rc = (Tr * Gl).sum("l")  # f54
Rd = (Ga * Gd).sum(("k", "l"))  # f55
R = Ra - Rb + Rc - Rd  # f56
record("tensor.csv", R.transpose("n", "i", "j"))  # f57
gc = (Co * gi).sum("o")  # f58
Rm = (gc * R.rename(i="p", j="l")).sum("l")  # f59
Trace = (eye("p", "k") * Rm).sum(("k", "p"))  # f60
Square = (eye("k", "l") * eye("p", "q") * Rm * Rm.rename(k="q", p="l")).sum(("k", "p", "q", "l"))  # f61
Rl = (R * R).sum("i")  # f62
Largest = np.sqrt(Rl.sum("j"))  # f63
Gsize = np.sqrt((Ra * Ra).sum(("i", "j")))  # f64
result("Trace", Trace)
result("Square", Square)
result("Largest", Largest)
result("Gsize", Gsize)
