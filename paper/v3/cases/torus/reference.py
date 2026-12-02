"""numpy reference: the same field-line tracing as the LyX paper (explicit DOP853 stages)."""
import sys
import numpy as np

d = sys.argv[1] if len(sys.argv) > 1 else "."
E0 = np.loadtxt(f"{d}/coil_start.csv", delimiter=","); E1 = np.loadtxt(f"{d}/coil_end.csv", delimiter=",")
KAPPA = float(__import__("os").environ.get("KAPPA", "0"))
I = np.loadtxt(f"{d}/coil_current_base.csv", delimiter=",") + KAPPA * np.loadtxt(f"{d}/coil_current_elm.csv", delimiter=",")
A = np.loadtxt(f"{d}/butcher_a.csv", delimiter=","); b = np.loadtxt(f"{d}/butcher_b.csv", delimiter=",")
x0 = np.loadtxt(f"{d}/starts.csv", delimiter=",")

def F(Y):  # Y: (n, 3) -> dx/dphi
    a = Y[:, None, :] - E0[None]; b = Y[:, None, :] - E1[None]
    la = np.sqrt((a * a).sum(-1)); lb = np.sqrt((b * b).sum(-1)); ab = (a * b).sum(-1)
    f = I[None] * (la + lb) / (la * lb * (la * lb + ab))
    B = (np.cross(a, b) * f[..., None]).sum(1)
    G = Y[:, 0] * B[:, 1] - Y[:, 1] * B[:, 0]
    S = Y[:, 0] ** 2 + Y[:, 1] ** 2
    return S[:, None] * B / G[:, None]

def trace(x, h, steps):
    out = [x.copy()]
    for _ in range(steps):
        K = np.zeros((len(A),) + x.shape)
        for s in range(len(A)):
            K[s] = F(x + h * np.tensordot(A[s], K, 1))
        x = x + h * np.tensordot(b, K, 1)
        out.append(x.copy())
    return np.array(out)

if __name__ == "__main__":
    per, turns = int(sys.argv[2]), int(sys.argv[3])
    orb = trace(x0, 2 * np.pi / per, per * turns)
    np.save(f"{d}/ref_orbit.npy", orb)
    print(orb.shape, orb[-1, :2])
