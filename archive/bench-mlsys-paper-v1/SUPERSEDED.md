# Superseded (v1 paper, 2026-05)

This directory backed Tables 3–4 of the v1 preprint (Zenodo 10.5281/zenodo.20255164).
It is kept for the record only. It does **not** support the v1 claims:

* `backends/tensor_reference.py` and `tensor_eigen.py` are numpy stand-ins;
  they never call the tensor library. Table 4's "tensor / reference" and
  "tensor / Eigen" rows therefore measured numpy.
* `datasets/loader.py` loads only synthetic scenes; ETH3D, Strecha and BAL
  were never loaded although the v1 text says they were.
* `static_catch_suite/` has 10 bug entries and no controls (the text says
  50 + 25 and 450 programs). Python translations were scored "Silent" when
  they merely exited 0 — without comparing against a reference — so named
  libraries that computed the correct result were reported as silent.
  The tensor translations pre-labelled the wrong result instead of writing
  the bug.

The v2 evaluation replaces all of this: `bench/eq_mutation/` (mutation
analysis over published equations, real tools, value comparison) and
`bench/ct_tex/` (compile-time and run-time cost of the real library).
