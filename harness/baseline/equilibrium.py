# document: lyx-export/fixtures/program/equilibrium/equilibrium.lyx
"""A free-boundary Grad-Shafranov equilibrium by Picard iteration (condition B: xarray)."""
import numpy as np
import xarray as xr
from xr_io import read, result

R = read("grid_r.csv", "r")  # f5
Z = read("grid_z.csv", "z")  # f6
rho = read("grid_r.csv", "p")  # f7
eta = read("grid_z.csv", "q")  # f8
w = read("weight_r.csv", "p")  # f9
v = read("weight_z.csv", "q")  # f10
delta = read("eye.csv", "p", "r")  # f11
Delta = read("eye.csv", "q", "z")  # f12
Rc = read("coil_r.csv", "c")  # f13
Zc = read("coil_z.csv", "c")  # f14
Phi = (R + rho) * (R + rho) + (Z - eta) * (Z - eta)  # f22
o = ((R - rho) * (R - rho) + (Z - eta) * (Z - eta) < 0.000001).astype(float)  # f23
mu = 4 * R * rho / (Phi + o * w * v / 3.141593)  # f24
kappa = 4 * R * Rc / ((R + Rc) * (R + Rc) + (Z - Zc) * (Z - Zc))  # f25
A = xr.ones_like(Phi)  # f26
B = xr.zeros_like(Phi)  # f27
S = xr.zeros_like(Phi)  # f28
alpha = xr.ones_like(kappa)  # f29
beta = xr.zeros_like(kappa)  # f30
Gamma = xr.zeros_like(kappa)  # f31
sigma = 1.0  # f32
B = np.sqrt(1 - mu)  # f33
beta = np.sqrt(1 - kappa)  # f34
for j in range(8):  # f35
    u = (A - B) / 2  # f36
    y = np.sqrt(A * B)  # f37
    Pi = (alpha - beta) / 2  # f38
    Omega = np.sqrt(alpha * beta)  # f39
    S = S + sigma * u * u  # f40
    Gamma = Gamma + sigma * Pi * Pi  # f41
    A = (A + B) / 2  # f42
    B = y  # f43
    alpha = (alpha + beta) / 2  # f44
    beta = Omega  # f45
    sigma = 2 * sigma  # f46
G = 2 * 3.141593 * np.sqrt(R * rho / mu) * S / A  # f51
H = 2 * 3.141593 * np.sqrt(R * Rc / kappa) * Gamma / alpha  # f52
xi = read("point_r.csv", "k")  # f53
zeta = read("point_z.csv", "k")  # f54
chi = read("x_point.csv", "k")  # f55
m = read("modes.csv", "a")  # f57
n = read("modes.csv", "b")  # f58
h = read("halves.csv", "a")  # f59
g = read("halves.csv", "b")  # f60
theta = np.arccos((R - 3) / 1.55)  # f61
vartheta = np.arccos(Z / 1.6)  # f62
Ch = 0.166667 * h * np.cos(m * theta)  # f63
Lam = 0.166667 * g * np.cos(n * vartheta)  # f64
phi = np.arccos((xi - 3) / 1.55)  # f65
varphi = np.arccos(zeta / 1.6)  # f66
Q = (np.cos(m * phi) * Ch * np.cos(n * varphi) * Lam).sum(("a", "b"))  # f67
U = (m * np.sin(m * phi) / (1.55 * np.sin(phi)) * Ch * np.cos(n * varphi) * Lam).sum(("a", "b"))  # f68
V = (np.cos(m * phi) * Ch * n * np.sin(n * varphi) / (1.6 * np.sin(varphi)) * Lam).sum(("a", "b"))  # f69
Sigma = read("select_psi.csv", "e", "k")  # f73
tau = read("select_dr.csv", "e", "k")  # f74
upsilon = read("select_dz.csv", "e", "k")  # f75
L = (Sigma * Q + tau * U + upsilon * V).sum("k")  # f76
M = (L * H).sum(("r", "z"))  # f77
epsilon = read("coil_eye.csv", "c", "d")  # f78
varepsilon = read("coil_eye.csv", "c", "f")  # f79
iota = read("coil_eye.csv", "d", "f")  # f80
Md = (epsilon * M).sum("c")  # f81
N = (M * Md).sum("e") + 0.0001 * epsilon  # f82
O = (N * iota).sum("d")  # f83
X = xr.zeros_like(epsilon)  # f86
X = epsilon / (epsilon * N).sum(("c", "d"))  # f87
for i in range(60):  # f88
    Y = (varepsilon * X).sum("c")  # f89
    T = (O * Y).sum("f")  # f90
    Xf = (X * iota).sum("d")  # f91
    Tf = (varepsilon * T).sum("c")  # f92
    X = 2 * X - (Xf * Tf).sum("f")  # f93
P = (X * Md).sum("d")  # f94
W = (Z > -0.8) * (Z < 1) * (R > 1.8) * (R < 4.2)  # f97
x = (chi * zeta).sum("k")  # f98
I = read("start.csv", "p", "q")  # f99
for t in range(40):  # f100
    F = (G * I).sum(("p", "q"))  # f101
    Xi = -(L * F).sum(("r", "z"))  # f102
    J = (P * Xi).sum("e")  # f103
    psi = F + (H * J).sum("c")  # f104
    lam = (psi - 1000 * (1 - W)).max(("r", "z"))  # f105
    nu = (chi * Q * psi).sum(("k", "r", "z"))  # f106
    s = (psi - lam) / (nu - lam)  # f107
    Theta = W * (s >= 0) * (s < 1) * (Z > x) * (1 - s)  # f108
    E = w * v * (delta * Delta * (0.3 * R / 3 + 0.7 * 3 / R) * Theta * np.sqrt(Theta)).sum(("r", "z"))  # f109
    I = 0.7 * I + 0.3 * 0.083333 * E / E.sum(("p", "q"))  # f110
result("sigma", sigma)
result("x", x)
result("lambda", lam)
result("nu", nu)
