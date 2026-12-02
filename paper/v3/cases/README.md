# Case studies — papers that run

The eight papers of Section 7 of the version-3 preprint (`../main.tex`), as
LyX documents with their data files and the scripts that check their
results. Each document is turned into a C++ program by
`lyx-export/lyx_to_tex.py --program`; every equation in it is index-checked
by the compiler. The documents are written in Japanese.

Run a document from the repository root:

```bash
paper/v3/cases/run.sh paper/v3/cases/iris/iris.lyx /tmp/iris        # results in /tmp/iris
paper/v3/cases/run.sh <doc.lyx> <out> 's/a\\leftarrow0.9\$/a\\leftarrow0$/'   # change a value first
```

`run.sh` compiles with `g++ -std=c++20 -O2`, runs the program in the
document's directory (where its data files are), prints the scalars, writes
the other tensors to `<out>/<name>.csv`, and moves the records
(`x \rightarrow \text{f.csv}`) to `<out>` as well. The optional sed
expression is applied to a temporary copy of the document.

The check scripts need NumPy (and SciPy for `torus/orbit_check.py`):
`uv run --no-project --with numpy --with scipy python <script>`, run in the
case directory.

`<doc>.tex` is the source the document was made from (and the PDF built
from); the `.lyx` file is what runs. They differ only in a few values, the
ones the reported runs used: iris `\eta = 0.5` (`.tex`: 0.1), geodesic spin
`a = 0.9` (0), Ricci charge `Q = 0.5` (0), torus `\kappa = 0.12` (0.06), and
the step count of `boozer/lines` (a placeholder `NSTEP` in the `.tex`).

| Case | Document | Check | Result (version-3 code) | Run time |
| --- | --- | --- | --- | --- |
| iris | `iris/iris.lyx` | printed loss against the same steps in NumPy | `L = 0.0662757`, mean probability of the true class `A = 0.959979` | 3 s |
| torus | `torus/torus.lyx` (tokamak); `torus/heliotron/heliotron.lyx` (same equations, heliotron coils, κ = 0) | `torus/orbit_check.py heliotron <out>/orbit.csv 16 10` (own Biot–Savart, SciPy DOP853, tolerance 1e-12) | heliotron, κ = 0, 10 turns (480 steps): the 12 closed lines differ by ≤ 1.7e-5 m after one turn; after ten, 11 of them by ≤ 7.7e-4 m and the outermost by 1.1e-2 m; the 4 outer lines leave in both | 480 steps: 70 s (tokamak, 360 segments), 353 s (heliotron, 1728 segments); the documents set 14400 steps |
| equilibrium | `equilibrium/equilibrium.lyx`, `equilibrium/equilibrium_rules.lyx` | `equilibrium/reference.py` (same discretisation in NumPy) | ψ differs by ≤ 8.4e-6 (ψ max 1.31), grid currents by ≤ 1.2e-8, total current 0.0833330; the version with rules prints the same axis and separatrix flux (λ = 0.69828, ν = 0.243199) | 9 s, 6 s |
| geodesic | `geodesic/geodesic.lyx` | `geodesic/check.py <spin> <out>` (conserved E, L_z, null condition) | spin 0.9: 1.6e-9, 2.1e-9, 7.4e-9; spin 0: 8.9e-10, 1.5e-9, 2.9e-9 | 11 s |
| ricci | `ricci/ricci.lyx` | printed `Largest` (largest component), `Trace`, `Square` at 8 points | vacuum ≤ 6.4e-9 (spin 0), ≤ 1.5e-8 (0.9); Q = 0.5: `Square` = 4Q⁴/r⁸ within 4e-6 relative | 7 s |
| boozer | `boozer/lines/lines.lyx` → `boozer/make_data.py <lines out>` → `boozer/boozer.lyx` | `boozer/modes.py <out>`; printed residuals | ν from the magnetic differential equation vs. measured on the lines (`Em`): ≤ 2.5e-5 rad on the outer 8 surfaces (2.3e-4 on the innermost, ι = 0.336 near 1/3); solvability `Sv` ≤ 3e-11 | lines 196 s (8 threads), boozer 9 s |
| stress | `stress/stress.lyx` (α = 1; control α = 1.5) | `stress/check.py <out>` | RMS 1.2 %, max 2.2 %; control RMS 10.7 %, max 17.8 % | 7 s |
| variational | `variational/variational.lyx` | `variational/check.py <out>` (Solov'ev flux label); `vacuum_check.py <out> <A>` and `pressure_check.py` for the stellarator cases, whose inputs `python make_data.py <case> L M N` writes (e.g. `ellipse:10 6 5 3`; this overwrites the committed inputs) | Solov'ev case of the committed inputs: flux-label error max 6.0e-5. Stellarator vacuum (axis ι 0.41202 vs. 0.41201 from independent field lines): run of 2026-12-01, not repeated for version 3 | 18 s |

The Boozer inputs `x.csv`, `chi.csv`, `bsq.csv`, `chidot.csv` and
`winddot.csv` (4–14 MB) are not in the repository: run `boozer/lines/lines.lyx`
and then, in `boozer/`, `python make_data.py <its results directory>`.

Numbers in the paper's text that are not in this table (sizes of single
terms, the grid study of the stress paper, the stellarator scans) come from
runs of the same documents between 30 November and 2 December 2026.
