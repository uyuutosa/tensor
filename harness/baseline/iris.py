# document: paper/v3/cases/iris/iris.lyx
"""Softmax regression on the 150 iris flowers (condition B: xarray)."""
import numpy as np
import xarray as xr
from xr_io import read, result

X = read("iris_X.csv", "n", "f")  # f2
Y = read("iris_Y.csv", "n", "c")  # f3
N = 150  # f4
W = xr.DataArray(np.zeros((X.sizes["f"], Y.sizes["c"])), dims=("f", "c"))  # f5
b = xr.DataArray(np.zeros(Y.sizes["c"]), dims=("c",))  # f6
eta = 0.5  # f7
for t in range(500):  # f8
    z = (X * W).sum("f") + b  # f9
    p = np.exp(z) / np.exp(z).sum("c")  # f10
    G = 1 / N * (X * (p - Y)).sum("n")  # f11
    g = 1 / N * (p - Y).sum("n")  # f12
    W = W - eta * G  # f13
    b = b - eta * g  # f14
L = -1 / N * (Y * np.log(p)).sum(("n", "c"))  # f15
A = 1 / N * (Y * p).sum(("n", "c"))  # f16
result("L", L)
result("A", A)
