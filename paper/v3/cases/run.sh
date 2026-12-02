#!/usr/bin/env bash
# run.sh <doc.lyx> [out-dir] [sed-expression]
#
# Turn a LyX paper into a program (lyx_to_tex.py --program), compile it with
# this repository's headers and run it in the document's directory, where its
# data files are. Scalars are printed; other results go to <out-dir>, and so do
# the records (-> \text{f.csv}) once the run ends.
#
# The optional sed expression is applied to a copy of the document first, to
# change a value the document sets, e.g. 's/a\\leftarrow0.0/a\\leftarrow0.9/'.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
dir=$(cd "$(dirname "$1")" && pwd)
doc="$dir/$(basename "$1")"
out=${2:-$(mktemp -d "${TMPDIR:-/tmp}/case.XXXXXX")}
mkdir -p "$out"
out=$(cd "$out" && pwd)
tmp=$(mktemp -d "${TMPDIR:-/tmp}/build.XXXXXX")
trap 'rm -rf "$tmp"; rm -f "$dir/.run.lyx"' EXIT

src="$doc"
if [ -n "${3:-}" ]; then
    src="$dir/.run.lyx"
    sed "$3" "$doc" > "$src"
    cmp -s "$doc" "$src" && { echo "run.sh: the sed expression changed nothing" >&2; exit 2; }
fi
python3 "$root/lyx-export/lyx_to_tex.py" "$src" --program --output "$tmp/p.cpp"
g++ -std=c++20 -O2 -I"$root/include" "$tmp/p.cpp" -o "$tmp/p" -lpthread

# Records append to files next to the document: start them empty, move them out afterwards.
records=$(grep -o '\\rightarrow\\text{[^}]*}' "$src" | sed 's/.*text{//; s/}//; s/\\_/_/g' | sort -u || true)
for f in $records; do rm -f "$dir/$f"; done
(cd "$dir" && "$tmp/p" "$out")
for f in $records; do [ -f "$dir/$f" ] && mv "$dir/$f" "$out/$f"; done
echo "results: $out" >&2
