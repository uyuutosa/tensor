# SPDX-License-Identifier: MIT
"""Reading and writing for the baseline programs (condition B: named-axis Python).

The programs in this directory compute what the documents compute, written as
an author would write them with xarray: one statement per formula, each line
tagged with the formula id it stands for (``# f8``). This module only does the
file handling the documents get from their conditions, so that a run of a
program and a run of a document can be judged by the same oracle:

- ``read("x.csv", "n", "f")``: a tensor from a CSV file, its axes named by the call;
- ``result(name, value)``: at the end, a scalar is printed as ``name = value`` and
  a tensor is written to ``<results>/<name>.csv`` (row-major, as the documents do);
- ``record(path, value)``: append a tensor to a file each time (``x_l -> file``).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import xarray as xr

RESULTS = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("results")


def read(path: str, *dims: str) -> xr.DataArray:
    """A tensor from a CSV file; one axis per name (a column file has one)."""
    a = np.loadtxt(path, delimiter=",", ndmin=2, dtype=float)
    if len(dims) == 1:
        a = a.reshape(-1)
    elif len(dims) != 2:
        raise ValueError(f"{path}: a CSV file holds one or two axes, not {len(dims)}")
    return xr.DataArray(a, dims=dims)


def _row(value: xr.DataArray) -> str:
    return ",".join(f"{v:.10g}" for v in np.asarray(value, dtype=float).reshape(-1))


def result(name: str, value) -> None:
    """Report a result: a scalar on stdout, a tensor as a CSV file."""
    if not isinstance(value, xr.DataArray) or value.ndim == 0:
        print(f"{name} = {float(value):.6g}")
        return
    RESULTS.mkdir(parents=True, exist_ok=True)
    head = f"# shape: {','.join(str(n) for n in value.shape)}  labels: {','.join(value.dims)}\n"
    (RESULTS / f"{name}.csv").write_text(head + _row(value) + "\n")


def record(path: str, value: xr.DataArray) -> None:
    """Append a tensor to a file, one line per call."""
    p = Path(path)
    if not p.exists():
        p.write_text(f"# shape: {','.join(str(n) for n in value.shape)}  labels: {','.join(value.dims)}\n")
    with p.open("a") as f:
        f.write(_row(value) + "\n")
