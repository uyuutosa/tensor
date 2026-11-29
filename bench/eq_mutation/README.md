# Mutation analysis of index errors in published equations

`run_mutation.py` takes 17 product–sum equations from the literature (sources
listed in `CORPUS`), applies eight mutation operators (M1 permute a factor's
subscript, M2 substitute an index, M3 drop an index, M4 add an index, M5
change the summation set, M6 permute the LHS, M7 change the LHS set, M8 swap
two operands) and runs every mutant in five tools on the same random FP64 data:

| tool | what the user writes |
| --- | --- |
| `tensor-ct` | the LaTeX `_tex` literal bound to `TypedTensor`s — verdict from `g++ -fsyntax-only`, values from `bin/tex_eval` (same analyzer, run-time path) |
| `numpy` | `np.einsum` spec, operands bound by position |
| `einops` | `einops.einsum` pattern, operands bound by position |
| `xarray` | `xr.dot(..., dim=sums).transpose(*lhs)` on named arrays |
| `haliax` | `jax.jit(hax.dot(..., axis=sums).rearrange(lhs))` on named arrays |

A mutation that does not change a tool's concrete program is "not a mutant"
for that tool (e.g. forgetting `\sum` cannot be written in `np.einsum`).
Outcomes: `static` (compile / JAX trace), `runtime`, `shape` (completes with a
different shape), `silent` (same shape, different values), `equiv`. Two extent
regimes: all axes distinct (2, 3, 4, …) and all axes equal (3).

```bash
uv venv .venv --python 3.11 && uv pip install --python .venv/bin/python -r requirements.lock.txt
g++ -std=c++20 -O2 -I../../include tex_eval.cpp -o bin/tex_eval
.venv/bin/python -W ignore run_mutation.py --tex-eval bin/tex_eval --include ../../include --out results
python3 show.py
```

Raw per-mutant records: `results/mutants.jsonl`; totals and per-operator
counts: `results/summary.json` (includes tool versions).
