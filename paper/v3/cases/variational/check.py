"""Error of the axisymmetric result against the exact flux surfaces."""
import sys
import numpy as np, solovev as E
d = sys.argv[1]; L = lambda f: np.loadtxt(f"{d}/{f}.csv", delimiter=",", comments="#")
rho = np.loadtxt("rho.csv"); R, Z = L("R"), L("Z")
e = E.label(R, Z) - E.rootx(rho) / np.sqrt(E.xb)
print("flux label error: max %.2e rms %.2e" % (abs(e).max(), np.sqrt((e**2).mean())))
