"""Data for the Kerr geodesic paper: start points, Kronecker deltas, stencil, DOP853 tableau."""
import numpy as np
from scipy.integrate._ivp import dop853_coefficients as dop
S = lambda f, a: np.savetxt(f, np.atleast_2d(a) if np.ndim(a) > 1 else np.reshape(a, (-1, 1)), delimiter=",", fmt="%.17g")
S("eye.csv", np.eye(4)); S("eta.csv", np.diag([-1., 1, 1, 1]))
S("space.csv", np.array([0., 1, 1, 1])); S("time.csv", np.array([1., 0, 0, 0])); S("axis.csv", np.array([0., 0, 0, 1]))
S("plane.csv", np.diag([0., 1, 1, 0])); S("turn.csv", np.array([[0, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 0.]]))
S("offset.csv", np.array([-2., -1, 0, 1, 2])); S("weight.csv", np.array([1., -8, 0, 8, -1]) / 12)
c = np.zeros((4, 5)); c[0, 2] = 1; S("centre.csv", c)
S("butcher_a.csv", dop.A[:12, :12]); S("butcher_b.csv", dop.B[:12])
# light rays from x = 20 M towards -x in the equatorial plane, impact parameters b = y
b = np.r_[np.linspace(-9, 9, 37)]
x = np.c_[0 * b, 0 * b + 20, b, 0 * b]
s = np.tile([0., -1, 0, 0], (len(b), 1))   # direction in space; the paper computes u^t
S("start_x.csv", x); S("start_u.csv", s)
