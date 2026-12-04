# document: lyx-export/fixtures/program/rk4_einstein.lyx
"""The Runge-Kutta oscillator written with upper and lower indices (condition B: xarray).

xarray has no index heights: x^l and x_l are the same axis "l". Sums over a
repeated upper and lower index are written as sums.
"""
import numpy as np
import xarray as xr
from xr_io import read, result

x = read("x0.csv", "l")  # f2
A = read("rotation.csv", "l", "j")  # f3
a = read("rk4_a.csv", "s", "m")  # f4
b = read("rk4_b.csv", "m")  # f5
h = 0.1  # f6
e = read("x0.csv", "l")  # f7
K = xr.DataArray(np.zeros((b.sizes["m"], x.sizes["l"])), dims=("m", "l"))  # f8
for t in range(10):  # f9
    for s in range(4):  # f10
        Y = x + h * (a.isel(s=s) * K).sum("m")  # f11
        K[dict(m=s)] = (A * Y.rename(l="j")).sum("j")  # f12
    x = x + h * (b * K).sum("m")  # f13
c = (e * x).sum("l")  # f14
delta = xr.DataArray(np.eye(x.sizes["l"]), dims=("l", "j"))
r = (delta * x * x.rename(l="j")).sum(("l", "j"))  # f15
result("c", c)
result("r", r)
