# document: lyx-export/fixtures/program/rename_kinds.lyx
"""The product Y = XW and the Gram matrix S of X (condition B: xarray)."""
from xr_io import read, result

X = read("rename_x.csv", "s", "f")  # f4
W = read("rename_w.csv", "f", "c")  # f5
Y = (X * W).sum("f")  # f10
u = Y.sum(("s", "c"))  # f11
S = (X * X.rename(f="g")).sum("s")  # f12
t = S.sum(("f", "g"))  # f13
result("u", u)
result("t", t)
