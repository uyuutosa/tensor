"""Residual force of the equilibrium, relative to the largest force, at the interior points.

    python check.py <results dir of stress.lyx>
"""
import sys

import numpy as np

L = lambda f: np.loadtxt(f"{sys.argv[1]}/{f}.csv", delimiter=",", comments="#").ravel()
a, f, s = L("Left"), L("Force"), L("sc")
ok = s > 0.15  # inside normalised flux 0.15 of the boundary is left out
print("points", ok.sum(), "residual/max force: mean %.3f max %.3f rms %.2e" % (
    a[ok].mean() / f[ok].max(), a[ok].max() / f[ok].max(), np.sqrt((a[ok] ** 2).mean()) / f[ok].max()))
