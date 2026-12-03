"""Coverage of common equations that are not plain contractions (RQ2 of the equation paper).

    python3 bench/ct_tex/coverage.py > bench/ct_tex/results/coverage.json

Each row is one or more `_tex` literals bound to `TypedTensor`s whose labels are
the subscripts written in the equation. The verdict is `g++ -fsyntax-only` on
the translation unit: "accepted", or the name of the diagnostic class the
compiler instantiated (for example `repeated_index_in_subscript`).
"""
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CXX = os.environ.get("CXX", "g++")

# (id, source, [(equation, {variable: labels})])
ROWS = [
    ("softmax", "vaswani2017attention",
     [(r"p_{q,k} = \frac{\exp{s_{q,k}}}{\sum_{j}\exp{t_{q,j}}}", {"s": "q,k", "t": "q,j"})]),
    ("layernorm", "ba2016layernorm",
     [(r"m_{b} = \frac{1}{64}\sum_{f} x_{b,f}", {"x": "b,f"}),
      (r"y_{b,f} = \frac{x_{b,f} - m_{b}}{\sqrt{v_{b} + 0.00001}}", {"x": "b,f", "m": "b", "v": "b"})]),
    ("rmsnorm", "zhang2019rmsnorm",
     [(r"y_{b,f} = \frac{x_{b,f}}{\sqrt{\frac{1}{64}\sum_{e} z_{b,e} z_{b,e} + 0.00001}} g_{f}",
       {"x": "b,f", "z": "b,e", "g": "f"})]),
    ("cross_entropy", "",
     [(r"l_{b} = -\sum_{c} y_{b,c} \log{p_{b,c}}", {"y": "b,c", "p": "b,c"})]),
    ("residual_projection", "",
     [(r"y_{b,o} = x_{b,o} + \sum_{f} h_{b,f} W_{f,o}", {"x": "b,o", "h": "b,f", "W": "f,o"})]),
    ("scaled_scores", "vaswani2017attention",
     [(r"s_{q,k} = \frac{1}{\sqrt{64}} \sum_{d} a_{q,d} c_{k,d}", {"a": "q,d", "c": "k,d"})]),
    ("gelu_tanh", "hendrycks2016gelu",
     [(r"y_{i} = 0.5 x_{i} (1 + \tanh{(0.797885 (x_{i} + 0.044715 x_{i} x_{i} x_{i}))})", {"x": "i"})]),
    # Constructs that version 2 rejected.
    ("trace_diagonal", "",
     [(r"c = \sum_{i} a_{i,i}", {"a": "i,j"})]),
    ("trace_delta", "",
     [(r"c = \sum_{i,j} \delta_{i,j} a_{i,j}", {"delta": "i,j", "a": "i,j"})]),
    ("gram_same_variable", "",
     [(r"g_{i,j} = \sum_{f} x_{i,f} x_{j,f}", {"x": "i,f"})]),
    ("gram_renamed", "",
     [(r"g_{i,j} = \sum_{f} x_{i,f} y_{j,f}", {"x": "i,f", "y": "j,f"})]),
    ("convolution", "",
     [(r"y_{i} = \sum_{k} w_{k} x_{i+k}", {"w": "k", "x": "i"})]),
    ("max_pooling", "",
     [(r"y_{i} = \max_{k} x_{i,k}", {"x": "i,k"})]),
    # Constructs added since version 2.
    ("relu_iverson", "",
     [(r"y_{i} = \left[x_{i} > 0\right] x_{i}", {"x": "i"})]),
    ("argmax_indicator", "",
     [(r"a_{i,k} = \left[x_{i,k} \ge m_{i}\right]", {"x": "i,k", "m": "i"})]),
    ("linear_solve", "",
     [(r"x_{d} = \operatorname{solve}\left(A_{c,d}, b_{c}\right)", {"A": "c,d", "b": "c"})]),
    ("elliptic_k", "",
     [(r"y_{i} = \operatorname{K}\left(m_{i}\right)", {"m": "i"})]),
    # Index heights (an upper and a lower index of one name are summed).
    ("einstein_matvec", "",
     [(r"v^{a} = A^{a}{}_{b} x^{b}", {"A": "^a,b", "x": "^b"})]),
    ("trace_heights", "",
     [(r"c = A^{i}{}_{i}", {"A": "^i,i"})]),
    ("ricci_contraction", "",
     [(r"Q_{b,d} = R^{a}{}_{b,a,d}", {"R": "^a,b,a,d"})]),
    ("height_mismatch", "",
     [(r"y^{i} = x^{i} + z_{i}", {"x": "^i", "z": "i"})]),
    ("index_thrice", "",
     [(r"c = x^{a} y_{a} z_{a}", {"x": "^a", "y": "a", "z": "a"})]),
]


def tensor_type(labels):
    labs = [x for x in labels.split(",") if x]
    return "TypedTensor<double" + "".join(f',"{x}"' for x in labs) + ">", len(labs)


def unit(eqs):
    out = ["#include <tensor/tex/static.hpp>",
           "using namespace tensor::tex::ct::literals;",
           "using tensor::core::TypedTensor;",
           "using tensor::tex::ct::bind;",
           "int main() {"]
    for k, (eq, vars_) in enumerate(eqs):
        binds = []
        for j, (v, labels) in enumerate(vars_.items()):
            t, n = tensor_type(labels)
            ext = "{" + ",".join(["2"] * n) + "}"
            name = f"t{k}_{j}"
            out.append(f"  {t} {name}{{{ext},{{1}}}};")
            binds.append(f'bind<"{v.replace(chr(92), chr(92) * 2)}">({name})')
        out.append(f'  auto r{k} = R"({eq})"_tex({", ".join(binds)}); (void)r{k};')
    out.append("}")
    return "\n".join(out) + "\n"


def verdict(src):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "u.cpp")
        open(path, "w").write(src)
        r = subprocess.run([CXX, "-std=c++20", "-fsyntax-only", "-I" + os.path.join(ROOT, "include"), path],
                           capture_output=True, text=True)
    if r.returncode == 0:
        return "accepted"
    m = re.search(r"error::(\w+)<", r.stderr)
    return m.group(1) if m else "error: " + r.stderr.strip().splitlines()[0][:160]


def main():
    res = []
    for rid, cite, eqs in ROWS:
        v = verdict(unit(eqs))
        res.append({"id": rid, "cite": cite, "equations": [e for e, _ in eqs], "verdict": v})
        print(f"{rid:22s} {v}", file=sys.stderr)
    cxx = subprocess.run([CXX, "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    json.dump({"compiler": cxx, "rows": res}, sys.stdout, indent=1, ensure_ascii=False)
    print()


if __name__ == "__main__":
    main()
