# The preprint split into three papers

Version 3 of *The Equation Is the Type* (`../v3/`, Zenodo DOI
10.5281/zenodo.24762562) put three claims in one preprint. They are split here
so that each can be cited with its own evidence:

| Folder | Paper | What it claims |
| --- | --- | --- |
| `type/` | *The Equation Is the Type: Compile-Time Checking of Named-Tensor Equations Written in LaTeX* | the typing discipline (with index heights), what acceptance guarantees, the mutation analysis, coverage and cost |
| `documents/` | *Documents as Programs: Running the Method Section of a Paper with Index-Checked Equations* | the document language, renames checked against index kinds, the renaming-typo experiment |
| `cases/` | *Eight Papers That Run: Case Studies of Index-Checked Scientific Documents* | the eight case studies, their checks and controls, and what the type did not catch |

The three share `preamble.tex` and `refs.bib`. The companion-paper entries in
`refs.bib` (`sato2026type`, `sato2026documents`, `sato2026cases`) get their
DOIs (reserved at Zenodo: type 10.5281/zenodo.24786239, documents 10.5281/zenodo.24786242, cases 10.5281/zenodo.24786244).

## Build

```bash
cd type   # or documents, cases
pdflatex main && bibtex main && pdflatex main && pdflatex main
```

## Where the numbers come from

| Paper | Numbers | Script |
| --- | --- | --- |
| type | mutation analysis | `bench/eq_mutation/run_mutation.py` (results in `bench/eq_mutation/results/`) |
| type | coverage (with the index-height rows) | `bench/ct_tex/coverage.py` → `bench/ct_tex/results/coverage.json` |
| type | compile and run-time cost (re-measured with index heights, 2026-12-03) | `bench/ct_tex/compile_cost.sh`, `bench/ct_tex/runtime_cost.cpp`; the `-fsyntax-only` column by `gen_tu.py` + `g++ -fsyntax-only`, median of 5 |
| documents | fixtures and the renaming typo | the steps of `.github/workflows/lyx-export-ci.yml` |
| cases | the eight papers | `../v3/cases/run.sh` and the check scripts in `../v3/cases/` |
| cases | the Ricci paper with upper and lower indices | `cases/ricci_heights/ricci.lyx`, run with `../v3/cases/run.sh`; compared with `../v3/cases/ricci/ricci.lyx` for spin 0 / 0.9 and charge 0 / 0.5 |
