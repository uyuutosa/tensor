"""Mutation analysis of index errors in published tensor equations.

Each corpus entry is an *abstract program*: a left-hand side (name, index
list), a product of factors (variable, index list), an explicit summation set,
and a binding of variables to tensors (each tensor has DECLARED axis labels and
a storage order). Mutation operators perturb one part of the abstract
program. Each tool realises the abstract program in its own concrete syntax:

  tensor-ct   LaTeX `_tex` literal bound to TypedTensors; uses every field.
              Verdict from the C++ compiler (g++ -fsyntax-only); values from
              tex_eval (same analyzer, run-time path).
  numpy       numpy.einsum spec; uses LHS + factor subscripts; operands are
              bound POSITIONALLY (storage order); no summation marker.
  einops      einops.einsum with multi-letter names; same information as numpy.
  xarray      xr.dot(*named arrays, dim=sum).transpose(*lhs); names come from
              the data, so factor subscripts are not written by the user.
  haliax      jax.jit(hax.dot(*named arrays, axis=sum).rearrange(lhs)).

If a mutation does not change a tool's concrete program, it is "not a mutant"
for that tool (N/A) — e.g. forgetting \\sum cannot be written in numpy.einsum,
and permuting a factor's subscript cannot be written in xarray.

Outcome of a mutant in a tool (compared with that tool's original program on
the same random data):
  static   rejected before any tensor data is touched (C++ compile / JAX trace)
  runtime  raised an exception at run time
  shape    completed, but the result has a different shape (labels) than the
           original — a deferred error that surfaces downstream
  silent   completed with the original shape and DIFFERENT values
  equiv    completed with the original values (an equivalent mutant)
For named tools, results are compared by axis name; for positional tools, by
position.

Usage:
  .venv/bin/python run_mutation.py --tex-eval ../../build/v2/bench/eq_mutation/tex_eval \
      --include ../../include --out results/
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import copy
import itertools
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
import warnings
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore")

# ─── Corpus ──────────────────────────────────────────────────────────────
# Product-sum equations taken from the literature (source given per entry).
# Variables are single letters; axis labels may be words.

CORPUS = [
    dict(id="matmul", source="Golub & Van Loan, Matrix Computations (matrix product)",
         lhs=("c", ["i", "k"]), factors=[("a", ["i", "j"]), ("b", ["j", "k"])], sums=["j"]),
    dict(id="matvec", source="Golub & Van Loan (matrix-vector product)",
         lhs=("y", ["i"]), factors=[("A", ["i", "j"]), ("x", ["j"])], sums=["j"]),
    dict(id="bilinear", source="bilinear form x^T A y",
         lhs=("s", []), factors=[("x", ["i"]), ("A", ["i", "j"]), ("y", ["j"])], sums=["i", "j"]),
    dict(id="outer", source="outer product",
         lhs=("c", ["i", "j"]), factors=[("a", ["i"]), ("b", ["j"])], sums=[]),
    dict(id="bmm", source="batched matrix product (torch.bmm semantics)",
         lhs=("c", ["batch", "i", "k"]), factors=[("a", ["batch", "i", "j"]), ("b", ["batch", "j", "k"])],
         sums=["j"]),
    dict(id="attn_scores", source="Vaswani et al. 2017 Eq.1 (QK^T); Chiang et al. TMLR 2023 Sec.4",
         lhs=("s", ["batch", "head", "query", "key"]),
         factors=[("q", ["batch", "head", "query", "dim"]), ("k", ["batch", "head", "key", "dim"])],
         sums=["dim"]),
    dict(id="attn_output", source="Vaswani et al. 2017 Eq.1 (softmax(.)V)",
         lhs=("o", ["batch", "head", "query", "dim"]),
         factors=[("p", ["batch", "head", "query", "key"]), ("v", ["batch", "head", "key", "dim"])],
         sums=["key"]),
    dict(id="mh_proj_in", source="Vaswani et al. 2017 Sec.3.2.2 (Q W_i^Q, all heads)",
         lhs=("q", ["batch", "seq", "head", "hdim"]),
         factors=[("x", ["batch", "seq", "model"]), ("W", ["head", "model", "hdim"])], sums=["model"]),
    dict(id="mh_proj_out", source="Vaswani et al. 2017 Sec.3.2.2 (Concat(head_i) W^O)",
         lhs=("y", ["batch", "seq", "model"]),
         factors=[("o", ["batch", "seq", "head", "hdim"]), ("W", ["head", "hdim", "model"])],
         sums=["head", "hdim"]),
    dict(id="linear_attn_kv", source="Katharopoulos et al. ICML 2020 Eq.5 (sum_j phi(K_j) V_j^T)",
         lhs=("m", ["batch", "head", "fdim", "vdim"]),
         factors=[("f", ["batch", "head", "seq", "fdim"]), ("v", ["batch", "head", "seq", "vdim"])],
         sums=["seq"]),
    dict(id="tucker_mode1", source="Kolda & Bader, SIAM Review 2009, Sec.2.5 (n-mode product)",
         lhs=("y", ["r", "j", "k"]), factors=[("x", ["i", "j", "k"]), ("U", ["r", "i"])], sums=["i"]),
    dict(id="cp_reconstruct", source="Kolda & Bader 2009, Sec.3 (CP decomposition)",
         lhs=("x", ["i", "j", "k"]), factors=[("a", ["i", "r"]), ("b", ["j", "r"]), ("c", ["k", "r"])],
         sums=["r"]),
    dict(id="bilinear_pool", source="Tenenbaum & Freeman 2000 / bilinear layer (torch.nn.Bilinear)",
         lhs=("z", ["batch", "out"]),
         factors=[("W", ["out", "i", "j"]), ("x", ["batch", "i"]), ("y", ["batch", "j"])], sums=["i", "j"]),
    dict(id="gcn_layer", source="Kipf & Welling ICLR 2017 Eq.2 (A X W)",
         lhs=("h", ["node", "out"]),
         factors=[("A", ["node", "nbr"]), ("x", ["nbr", "feat"]), ("W", ["feat", "out"])],
         sums=["nbr", "feat"]),
    dict(id="mps_pair", source="Schollwoeck, Ann. Phys. 2011 (MPS two-site contraction)",
         lhs=("t", ["l", "s", "u", "r"]), factors=[("A", ["l", "s", "b"]), ("B", ["b", "u", "r"])], sums=["b"]),
    dict(id="moe_combine", source="Shazeer et al. ICLR 2017 Eq.1 (sum_i G(x)_i E_i(x))",
         lhs=("y", ["batch", "model"]),
         factors=[("g", ["batch", "expert"]), ("e", ["batch", "expert", "model"])], sums=["expert"]),
    dict(id="ba_gradient", source="Triggs et al. 2000 (J^T r, per view)",
         lhs=("g", ["view", "param"]),
         factors=[("J", ["view", "point", "uv", "param"]), ("r", ["view", "point", "uv"])],
         sums=["point", "uv"]),
]

TOOLS = ["tensor-ct", "numpy", "einops", "xarray", "haliax"]


@dataclass
class Program:
    lhs_name: str
    lhs: list[str]
    factors: list[tuple[str, list[str]]]
    sums: list[str]
    bind: dict[str, str]  # equation variable -> tensor (named after its original variable)
    op: str = "original"
    detail: str = ""

    def key(self):
        return (tuple(self.lhs), tuple((v, tuple(i)) for v, i in self.factors), tuple(self.sums),
                tuple(sorted(self.bind.items())))


def original(e) -> Program:
    return Program(e["lhs"][0], list(e["lhs"][1]), [(v, list(i)) for v, i in e["factors"]], list(e["sums"]),
                   {v: v for v, _ in e["factors"]})


# ─── Mutation operators ──────────────────────────────────────────────────

def mutants(e) -> list[Program]:
    base = original(e)
    labels = sorted({l for _, idx in base.factors for l in idx} | set(base.lhs))
    out: list[Program] = []

    def add(p: Program, op: str, detail: str):
        p.op, p.detail = op, detail
        out.append(p)

    for fi, (v, idx) in enumerate(base.factors):
        # M1 permute a factor's subscript (adjacent transpositions)
        for a in range(len(idx) - 1):
            p = copy.deepcopy(base)
            p.factors[fi][1][a], p.factors[fi][1][a + 1] = p.factors[fi][1][a + 1], p.factors[fi][1][a]
            add(p, "M1-subscript-permute", f"{v}: swap positions {a},{a + 1}")
        # M2 substitute one index by another index of the equation
        for a, l in enumerate(idx):
            for other in labels:
                if other in idx:
                    continue
                p = copy.deepcopy(base)
                p.factors[fi][1][a] = other
                add(p, "M2-index-substitute", f"{v}: {l}->{other}")
        # M3 drop one index
        for a, l in enumerate(idx):
            p = copy.deepcopy(base)
            del p.factors[fi][1][a]
            add(p, "M3-index-drop", f"{v}: drop {l}")
        # M4 add an index used elsewhere
        for other in labels:
            if other in idx:
                continue
            p = copy.deepcopy(base)
            p.factors[fi][1].append(other)
            add(p, "M4-index-add", f"{v}: add {other}")
    # M5 summation set
    for s in base.sums:
        p = copy.deepcopy(base)
        p.sums.remove(s)
        add(p, "M5-sum-drop", f"forget sum over {s}")
        for other in labels:
            if other in base.sums:
                continue
            p = copy.deepcopy(base)
            p.sums[p.sums.index(s)] = other
            add(p, "M5-sum-substitute", f"sum {s}->{other}")
    for other in labels:
        if other in base.sums:
            continue
        p = copy.deepcopy(base)
        p.sums.append(other)
        add(p, "M5-sum-add", f"also sum {other}")
    # M6 LHS order / M7 LHS set
    for a in range(len(base.lhs) - 1):
        p = copy.deepcopy(base)
        p.lhs[a], p.lhs[a + 1] = p.lhs[a + 1], p.lhs[a]
        add(p, "M6-lhs-permute", f"swap positions {a},{a + 1}")
    for a, l in enumerate(base.lhs):
        p = copy.deepcopy(base)
        del p.lhs[a]
        add(p, "M7-lhs-drop", f"drop {l}")
    for other in labels:
        if other in base.lhs:
            continue
        p = copy.deepcopy(base)
        p.lhs.append(other)
        add(p, "M7-lhs-add", f"add {other}")
    # M8 bind two variables to each other's tensors
    vars_ = [v for v, _ in base.factors]
    for a, b in itertools.combinations(range(len(vars_)), 2):
        p = copy.deepcopy(base)
        p.bind[vars_[a]], p.bind[vars_[b]] = vars_[b], vars_[a]
        add(p, "M8-operand-swap", f"{vars_[a]}<->{vars_[b]}")
    return out


# ─── Data ────────────────────────────────────────────────────────────────

def extents_for(e, regime: str) -> dict[str, int]:
    labels = []
    for _, idx in e["factors"]:
        for l in idx:
            if l not in labels:
                labels.append(l)
    for l in e["lhs"][1]:
        if l not in labels:
            labels.append(l)
    if regime == "distinct":
        return {l: 2 + n for n, l in enumerate(labels)}
    return {l: 3 for l in labels}


def make_data(e, ext, seed=0):
    rng = np.random.default_rng(seed)
    return {v: rng.standard_normal([ext[l] for l in idx]) for v, idx in e["factors"]}  # storage = declared order


# ─── Concrete syntax per tool ────────────────────────────────────────────

def latex_sub(idx):
    if not idx:
        return ""
    if len(idx) == 1:
        l = idx[0]
        return f"_{{{l}}}" if len(l) == 1 else f"_{{\\mathsf{{{l}}}}}"
    return "_{" + ",".join(idx) + "}"


def latex(p: Program) -> str:
    rhs = " ".join(f"{v}{latex_sub(i)}" for v, i in p.factors)
    if p.sums:
        rhs = f"\\sum{latex_sub(p.sums)} {rhs}"
    return f"{p.lhs_name}{latex_sub(p.lhs)} = {rhs}"


def concrete(tool: str, p: Program):
    if tool == "tensor-ct":
        return (latex(p), tuple(sorted(p.bind.items())))
    if tool in ("numpy", "einops"):
        return (tuple(p.lhs), tuple(tuple(i) for _, i in p.factors), tuple(p.bind[v] for v, _ in p.factors))
    # named-value tools: names come from data; user writes sum dims, output order, which tensors.
    return (tuple(sorted(p.sums)), tuple(p.lhs), tuple(sorted(p.bind[v] for v, _ in p.factors)))


# ─── Runners ─────────────────────────────────────────────────────────────

@dataclass
class Result:
    status: str  # ok / static / runtime
    labels: list[str] = field(default_factory=list)
    values: np.ndarray | None = None
    message: str = ""


def run_numpy(e, p, data, ext):
    letters = {}
    for l in sorted({l for _, i in p.factors for l in i} | set(p.lhs)):
        letters[l] = chr(ord("a") + len(letters))
    spec = ",".join("".join(letters[l] for l in i) for _, i in p.factors) + "->" + "".join(letters[l] for l in p.lhs)
    try:
        r = np.einsum(spec, *[data[p.bind[v]] for v, _ in p.factors])
        return Result("ok", list(p.lhs), np.asarray(r))
    except Exception as ex:  # noqa: BLE001 — classify any failure as a run-time rejection
        return Result("runtime", message=f"{type(ex).__name__}: {ex}")


def run_einops(e, p, data, ext):
    import einops

    pattern = ", ".join(" ".join(i) for _, i in p.factors) + " -> " + " ".join(p.lhs)
    try:
        r = einops.einsum(*[data[p.bind[v]] for v, _ in p.factors], pattern)
        return Result("ok", list(p.lhs), np.asarray(r))
    except Exception as ex:  # noqa: BLE001
        return Result("runtime", message=f"{type(ex).__name__}: {ex}")


def declared(e):
    return {v: list(i) for v, i in e["factors"]}


def run_xarray(e, p, data, ext):
    import xarray as xr

    dec = declared(e)
    try:
        das = [xr.DataArray(data[p.bind[v]], dims=dec[p.bind[v]]) for v, _ in p.factors]
        r = xr.dot(*das, dim=list(p.sums)).transpose(*p.lhs)
        return Result("ok", list(r.dims), np.asarray(r.values))
    except Exception as ex:  # noqa: BLE001
        return Result("runtime", message=f"{type(ex).__name__}: {ex}")


def run_haliax(e, p, data, ext):
    import haliax as hax
    import jax

    jax.config.update("jax_enable_x64", True)  # compare in FP64 like every other tool
    dec = declared(e)
    axes = {l: hax.Axis(l, n) for l, n in ext.items()}
    try:
        arrs = [hax.named(jax.numpy.asarray(data[p.bind[v]]), tuple(axes[l] for l in dec[p.bind[v]]))
                for v, _ in p.factors]
    except Exception as ex:  # noqa: BLE001
        return Result("runtime", message=f"{type(ex).__name__}: {ex}")

    def f(*xs):
        return hax.dot(*xs, axis=tuple(axes[s] for s in p.sums)).rearrange(tuple(axes[l] for l in p.lhs))

    try:
        lowered = jax.jit(f).lower(*arrs)  # trace time: no data flows yet
    except Exception as ex:  # noqa: BLE001
        return Result("static", message=f"trace: {type(ex).__name__}: {ex}")
    try:
        r = lowered.compile()(*arrs)
        return Result("ok", [a.name for a in r.axes], np.asarray(r.array))
    except Exception as ex:  # noqa: BLE001
        return Result("runtime", message=f"{type(ex).__name__}: {ex}")


def cpp_label_list(idx):
    return ", ".join(f'"{l}"' for l in idx)


def compile_ct(e, p, include: Path, workdir: Path, tag: str) -> Result:
    dec = declared(e)
    lines = ["#include <tensor/tex/static.hpp>", "#include <vector>",
             "using namespace tensor::tex::ct::literals;", "using tensor::core::TypedTensor;",
             "using tensor::tex::ct::bind;", "int main() {"]
    for v, idx in e["factors"]:
        n = 1
        lines.append(f"  TypedTensor<double{', ' if idx else ''}{cpp_label_list(idx)}> T_{v}"
                     f"{{{{{', '.join('2' for _ in idx)}}}, std::vector<double>({2 ** len(idx)})}};")
    binds = ", ".join(f'bind<"{v}">(T_{p.bind[v]})' for v, _ in p.factors)
    lhs = e["lhs"][1]
    lines.append(f"  TypedTensor<double{', ' if lhs else ''}{cpp_label_list(lhs)}> r = "
                 f"R\"({latex(p)})\"_tex({binds});")
    lines += ["  (void)r;", "}"]
    src = workdir / f"{tag}.cpp"
    src.write_text("\n".join(lines) + "\n")
    t0 = time.perf_counter()
    cp = subprocess.run(["g++", "-std=c++20", "-fsyntax-only", f"-I{include}", str(src)],
                        capture_output=True, text=True)
    dt = time.perf_counter() - t0
    if cp.returncode == 0:
        return Result("ok", message=f"{dt:.3f}")
    first = next((ln for ln in cp.stderr.splitlines() if "error:" in ln), cp.stderr[:200])
    inst = next((ln for ln in cp.stderr.splitlines() if "In instantiation of" in ln), "")
    return Result("static", message=(first.split("error:", 1)[-1].strip() + " | " + inst.strip())[:400])


def run_tex_eval(e, p, data, tex_eval: Path) -> Result:
    dec = declared(e)
    buf = [latex(p), str(len(p.factors))]
    for v, _ in p.factors:
        t = p.bind[v]
        idx = dec[t]
        arr = data[t]
        buf.append(" ".join([v, str(len(idx))] + [f"{l} {n}" for l, n in zip(idx, arr.shape)] +
                            [repr(float(x)) for x in arr.ravel()]))
    cp = subprocess.run([str(tex_eval)], input="\n".join(buf) + "\n", capture_output=True, text=True)
    out = cp.stdout.strip().split()
    if not out or out[0] != "OK":
        return Result("runtime", message=cp.stdout.strip()[4:])
    rank = int(out[1])
    labels = [out[2 + 2 * k] for k in range(rank)]
    shape = [int(out[3 + 2 * k]) for k in range(rank)]
    vals = np.array([float(x) for x in out[2 + 2 * rank:]]).reshape(shape)
    return Result("ok", labels, vals)


# ─── Classification ──────────────────────────────────────────────────────

def classify(ref: Result, got: Result, named: bool) -> str:
    if got.status in ("static", "runtime"):
        return got.status
    if named:
        if sorted(got.labels) != sorted(ref.labels):
            return "shape"
        order = [got.labels.index(l) for l in ref.labels]
        v = np.transpose(got.values, order) if order else got.values
    else:
        v = got.values
    if v.shape != ref.values.shape:
        return "shape"
    return "equiv" if np.allclose(v, ref.values, rtol=1e-9, atol=1e-9) else "silent"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tex-eval", type=Path, required=True)
    ap.add_argument("--include", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("-j", type=int, default=os.cpu_count() or 4)
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)

    runners = {"numpy": run_numpy, "einops": run_einops, "xarray": run_xarray, "haliax": run_haliax}
    records = []
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        # 1) compile verdicts for tensor-ct (regime-independent), in parallel
        jobs = {}
        with cf.ThreadPoolExecutor(max_workers=args.j) as pool:
            for e in CORPUS:
                for n, m in enumerate([original(e)] + mutants(e)):
                    tag = f"{e['id']}_{n}"
                    jobs[tag] = pool.submit(compile_ct, e, m, args.include.resolve(), work, tag)
            compiled = {k: f.result() for k, f in jobs.items()}

    for regime in ("distinct", "equal"):
        for e in CORPUS:
            ext = extents_for(e, regime)
            data = make_data(e, ext)
            base = original(e)
            muts = mutants(e)
            refs = {t: (runners[t](e, base, data, ext) if t in runners else run_tex_eval(e, base, data, args.tex_eval))
                    for t in TOOLS}
            for t, r in refs.items():
                assert r.status == "ok", (e["id"], t, r.message)
            assert compiled[f"{e['id']}_0"].status == "ok", compiled[f"{e['id']}_0"].message
            for n, m in enumerate(muts, start=1):
                rec = dict(regime=regime, eq=e["id"], op=m.op, detail=m.detail, latex=latex(m))
                for t in TOOLS:
                    if concrete(t, m) == concrete(t, base):
                        rec[t] = "n/a"
                        continue
                    if t == "tensor-ct":
                        cverdict = compiled[f"{e['id']}_{n}"]
                        rt = run_tex_eval(e, m, data, args.tex_eval)
                        # the run-time path has no declared result type: emulate it by label set
                        rt_reject = rt.status != "ok" or sorted(rt.labels) != sorted(e["lhs"][1]) or \
                            rt.labels != e["lhs"][1]
                        rec["ct_runtime_path_agrees"] = (cverdict.status == "static") == rt_reject
                        # What the mutant would compute under named semantics if it were NOT
                        # rejected (used to count conservative rejections of equivalent mutants).
                        rec["ct_value_if_run"] = classify(refs[t], rt, named=True)
                        if cverdict.status == "static":
                            rec[t] = "static"
                            rec["ct_diagnostic"] = cverdict.message
                        else:
                            rec[t] = classify(refs[t], rt, named=True)
                    else:
                        got = runners[t](e, m, data, ext)
                        rec[t] = classify(refs[t], got, named=t in ("xarray", "haliax"))
                        if got.message:
                            rec[f"{t}_msg"] = got.message[:200]
                records.append(rec)

    (args.out / "mutants.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n")
    summary = summarise(records)
    env = dict(python=sys.version.split()[0], platform=platform.platform(), numpy=np.__version__,
               gxx=subprocess.run(["g++", "--version"], capture_output=True, text=True).stdout.splitlines()[0])
    for mod in ("einops", "xarray", "jax", "haliax"):
        try:
            from importlib.metadata import version
            env[mod] = version(mod)
        except Exception:  # noqa: BLE001
            env[mod] = "?"
    (args.out / "summary.json").write_text(json.dumps(dict(env=env, corpus=len(CORPUS), **summary), indent=2))
    print(json.dumps(summary, indent=2))


def summarise(records):
    cats = ["static", "runtime", "shape", "silent", "equiv"]
    out = {}
    for regime in ("distinct", "equal"):
        rs = [r for r in records if r["regime"] == regime]
        out[regime] = {"mutants": len(rs)}
        for t in TOOLS:
            applicable = [r for r in rs if r[t] != "n/a"]
            counts = {c: sum(r[t] == c for r in applicable) for c in cats}
            changed = len(applicable) - counts["equiv"]
            out[regime][t] = dict(applicable=len(applicable), not_a_mutant=len(rs) - len(applicable), **counts,
                                  silent_rate=round(counts["silent"] / len(applicable), 4) if applicable else None)
        agree = [r["ct_runtime_path_agrees"] for r in rs if "ct_runtime_path_agrees" in r]
        out[regime]["ct_compile_vs_runtime_agreement"] = f"{sum(agree)}/{len(agree)}"
        fp = [r for r in rs if r["tensor-ct"] == "static" and r.get("ct_value_if_run") == "equiv"]
        out[regime]["ct_rejected_but_equivalent_by_name"] = dict(
            count=len(fp), by_operator={op: sum(r["op"] == op for r in fp) for op in sorted({r["op"] for r in fp})})
        by_op = {}
        for r in rs:
            d = by_op.setdefault(r["op"], {t: {} for t in TOOLS})
            for t in TOOLS:
                d[t][r[t]] = d[t].get(r[t], 0) + 1
        out[regime]["by_operator"] = by_op
    return out


if __name__ == "__main__":
    main()
