# Paper, version 3 — "The Equation Is the Type"

Preprint source for *The Equation Is the Type: Compile-Time Checking of
Named-Tensor Equations Written in LaTeX, from One Equation to Papers That Run*
(Zenodo, version `paper-v3-preprint`). It extends `paper/v2/` (version 2):
Appendix C of the paper lists what in version 2 no longer describes the
library, and Appendix B the claims of version 1 that are withdrawn.

## Build

```bash
pdflatex main && bibtex main && pdflatex main && pdflatex main
```

Tested with TeX Live 2021 (`pdflatex`, `bibtex`); packages: times, tikz,
listings, booktabs, cleveref.

## Where the numbers come from

| Section | Script | Raw results |
| --- | --- | --- |
| 6.1 mutation analysis | `bench/eq_mutation/run_mutation.py` | `bench/eq_mutation/results/` |
| 6.2 coverage | `bench/ct_tex/coverage.py` | `bench/ct_tex/results/coverage.json` |
| 6.3 cost | `bench/ct_tex/compile_cost.sh`, `bench/ct_tex/runtime_cost.cpp` | `bench/ct_tex/results/` |
| 7 case studies | `cases/run.sh` and the check scripts in each case | see [`cases/README.md`](./cases/README.md) |

Every bibliography entry in `refs.bib` carries the URL it was checked
against; the entries added in version 3 were checked against their DOI
records at Crossref on 2026-12-03.
