# document: lyx-export/fixtures/program/softmax_regression.lyx
"""Softmax regression by gradient descent on six samples (condition B: xarray)."""
import numpy as np
import xarray as xr
from xr_io import read, result

X = read("x.csv", "n", "f")  # f1
Y = read("y.csv", "n", "c")  # f2
N = 6  # f3
W = xr.DataArray(np.zeros((X.sizes["f"], Y.sizes["c"])), dims=("f", "c"))  # f4
b = xr.DataArray(np.zeros(Y.sizes["c"]), dims=("c",))  # f5
eta = 0.2  # f6
for t in range(200):  # f7
    z = (X * W).sum("f") + b  # f8
    p = np.exp(z) / np.exp(z).sum("c")  # f9
    W = W - eta / N * (X * (p - Y)).sum("n")  # f10
    b = b - eta / N * (p - Y).sum("n")  # f11
L = -1 / N * (Y * np.log(p)).sum(("n", "c"))  # f12
result("L", L)
