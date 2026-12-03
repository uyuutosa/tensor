#!/usr/bin/env bash
# Compile-time cost of N equations: ct literal vs runtime-parsed (same engine).
# Median of 5 runs of `g++ -std=c++20 -O2 -c`; wall seconds and max RSS (KiB).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; inc="$here/../../include"; tmp="$(mktemp -d)"
echo '{"runs": ['
first=1
for n in 1 10 50 100; do
  for mode in ct rt; do
    python3 "$here/gen_tu.py" "$mode" "$n" > "$tmp/tu.cpp"
    for r in 1 2 3 4 5; do
      out=$(/usr/bin/time -f "%e %M" g++ -std=c++20 -O2 -I"$inc" -c "$tmp/tu.cpp" -o "$tmp/tu.o" 2>&1 >/dev/null | tail -1)
      [ $first -eq 1 ] && first=0 || echo ","
      printf '{"n": %d, "mode": "%s", "rep": %d, "wall_s": %s, "max_rss_kib": %s}' "$n" "$mode" "$r" ${out}
    done
  done
done
echo ']}'
rm -rf "$tmp"
