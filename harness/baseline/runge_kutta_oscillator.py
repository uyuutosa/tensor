# document: lyx-export/fixtures/program/runge_kutta_oscillator.lyx
"""Ten classical Runge-Kutta steps for the harmonic oscillator (condition B: xarray)."""
import numpy as np
import xarray as xr
from xr_io import read, record, result

x = read("x0.csv", "l")  # f1
A = read("rotation.csv", "l", "j")  # f2
a = read("rk4_a.csv", "s", "m")  # f3
b = read("rk4_b.csv", "m")  # f4
delta = read("identity2.csv", "j", "l")  # f5
h = 0.1  # f6
e = read("x0.csv", "l")  # f7
K = xr.DataArray(np.zeros((b.sizes["m"], x.sizes["l"])), dims=("m", "l"))  # f8
for t in range(10):  # f9
    for s in range(4):  # f10
        Y = x + h * (a.isel(s=s) * K).sum("m")  # f11
        Z = (delta * Y).sum("l")  # f12
        K[dict(m=s)] = (A * Z).sum("j")  # f13
    x = x + h * (b * K).sum("m")  # f14
    record("trajectory.csv", x)  # f15
c = (e * x).sum("l")  # f16
r = (x * x).sum("l")  # f17
result("c", c)
result("r", r)
