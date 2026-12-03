"""Exact Solov'ev equilibrium: psi = c (R^2 Z^2 + k^2/4 (R^2 - R0^2)^2), F constant, mu0 = 1."""
import numpy as np
from scipy.interpolate import CubicSpline
R0, k, F, Rout, q0 = 3.0, 1.6, 24.0, 3.7, 1.5
xb = k * k / 4 * (Rout**2 - R0**2) ** 2
xs, ws = np.polynomial.legendre.leggauss(40); xs, ws = (xs + 1) / 2, ws / 2
al = 2 * np.pi * np.arange(256) / 256


def surface(x):
    X = R0**2 + np.sqrt(4 * x) / k * np.cos(al)
    return np.sqrt(X), np.sqrt(x) * np.sin(al) / np.sqrt(X)


def dphi(x):  # d(toroidal flux)/dx
    s = np.sqrt(4 * x) / k; ds = s / (2 * x); X = R0**2 + s * np.cos(al); rt = np.sqrt(x); Z = rt * np.sin(al) / np.sqrt(X)
    Xx, Xa = ds * np.cos(al), -s * np.sin(al)
    Zx = np.sin(al) / (2 * rt * np.sqrt(X)) - .5 * Z / X * Xx; Za = rt * np.cos(al) / np.sqrt(X) - .5 * Z / X * Xa
    return F * (np.abs(Xx * Za - Xa * Zx) / (2 * X)).mean() * 2 * np.pi


Phi = lambda x: (ws * x * np.array([dphi(x * v) for v in xs])).sum()
c = dphi(1e-6) / (2 * np.pi * q0)
Phib = Phi(xb)
xt = np.linspace(1e-4, 1, 400) ** 2 * xb
rhot = np.sqrt(np.array([Phi(x) for x in xt]) / Phib); it = np.array([2 * np.pi * c / dphi(x) for x in xt])
rootx = CubicSpline(np.r_[-rhot[::-1], 0, rhot], np.r_[-np.sqrt(xt)[::-1], 0, np.sqrt(xt)])   # sqrt(psi/c) of rho
iota = CubicSpline(np.r_[-rhot[::-1], rhot], np.r_[it[::-1], it])
pressure = lambda r: 2 * c * c * (1 + k * k) * (xb - rootx(r) ** 2)


def boundary(Mb=8):
    R, Z = surface(xb)
    return [(m, 0, (R * np.cos(m * al)).mean() * (2 if m else 1), (Z * np.sin(m * al)).mean() * 2) for m in range(Mb + 1)]


def label(R, Z):  # sqrt(psi/psi_b), exact
    return np.sqrt((R**2 * Z**2 + k * k / 4 * (R**2 - R0**2) ** 2) / xb)
