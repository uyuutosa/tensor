# Cost of compile-time equation checking

* `compile_cost.sh` — a translation unit with N ∈ {1, 10, 50, 100} distinct
  matrix-product equations, either as `_tex` literals (`ct`) or as run-time
  strings through `evaluate_dynamic` (`rt`, same engine). `g++ -O2 -c`, median
  of 5; wall seconds and max RSS. Output `results/compile_cost.json`.
* `runtime_cost.cpp` — `c_{ik} = \sum_j a_{ij} b_{jk}` for n ∈ {16, 32, 64,
  128} via the `_tex` literal, `evaluate_dynamic`, `tensor::core::contract`,
  and the v1 run-time `tex::Evaluator`; median of 30 after 5 warm-ups.
  Output `results/runtime_cost.json`; CPU in `results/cpu.txt`.

```bash
./compile_cost.sh > results/compile_cost.json
g++ -std=c++20 -O2 -DNDEBUG -I../../include runtime_cost.cpp -o /tmp/rc && /tmp/rc > results/runtime_cost.json
```

All four run-time paths are naive loops on the CPU (no BLAS routing).
