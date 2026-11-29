"""Print the headline table from results/summary.json."""
import json
import sys

s = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "results/summary.json"))
for reg in ("distinct", "equal"):
    print(reg, "mutants", s[reg]["mutants"], "ct compile/runtime agreement", s[reg]["ct_compile_vs_runtime_agreement"])
    for t in ["tensor-ct", "numpy", "einops", "xarray", "haliax"]:
        d = s[reg][t]
        print(f"  {t:10s} appl={d['applicable']:4d} n/a={d['not_a_mutant']:4d} static={d['static']:4d} "
              f"runtime={d['runtime']:4d} shape={d['shape']:4d} silent={d['silent']:4d} equiv={d['equiv']:4d}")
