# Paper, version 2 — "The Equation Is the Type"

Preprint source for *The Equation Is the Type: Compile-Time Checking of
Named-Tensor Equations Written in LaTeX* (Zenodo, version `paper-v2-preprint`).
It supersedes `paper/mlsys-2027/` (version 1); Appendix B of the paper lists
every claim of version 1 that is withdrawn.

## Build

```bash
pdflatex main && bibtex main && pdflatex main && pdflatex main
```

Tested with TeX Live 2021 (`pdflatex`, `bibtex`); packages: times, tikz,
listings, booktabs, cleveref.

## Where the numbers come from

| Section | Script | Raw results |
| --- | --- | --- |
| 5.1 mutation analysis | `bench/eq_mutation/run_mutation.py` | `bench/eq_mutation/results/` |
| 5.2 coverage | equations listed in Table 5; analyser `tensor::tex::ct::analyze` | — |
| 5.3 cost | `bench/ct_tex/compile_cost.sh`, `bench/ct_tex/runtime_cost.cpp` | `bench/ct_tex/results/` |

Every bibliography entry in `refs.bib` carries the URL it was checked
against; the literature map behind Section 2 is `paper/v2-survey/survey-notes.md`.
