#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""sch — a command-line harness over executable LyX documents.

It gives a program (a person's script or a language model's tool calls) the
operations it needs to inspect, change, check, run and verify a document,
each with structured JSON output instead of compiler text:

    sch.py structure DOC                     statements with stable ids, kinds of index
    sch.py check DOC                         translate + compile; structured diagnostics
    sch.py edit DOC --id f12 --body '...'    replace one formula, write a new document
    sch.py move DOC --id f14 --depth 2       nest one statement deeper or shallower
    sch.py run DOC [--timeout S]             compile, run in a scratch copy; scalars and files
    sch.py verify RUN.json ORACLE.json       compare a run with a fixed oracle

Every command prints one JSON object. The exit code is 0 when the command
did its job (a failing check is still a successful ``check``), 2 for a usage
or environment problem. A formula's id (``f1``, ``f2``, ...) is its position
among the document's formulas; it does not change when another formula's
text is edited.

The harness does not decide what is correct. ``check`` reports what the
translator and the compiler reject, ``run`` reports what the program
computed, and ``verify`` compares that with an oracle written beforehand
and kept outside the candidate's reach.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "lyx-export"))
from lyx_to_tex import INSET_BEGIN, INSET_END, extract_formulas  # noqa: E402
from lyx_program import DocumentError, classify, emit_program  # noqa: E402

CXX = os.environ.get("CXX", "g++")

# Compiler diagnostics (tensor::tex::ct::error::<name>) -> the check of the
# equation paper (C1-C9) they implement.
COMPILE_RULES = {
    "syntax_error": "C1",
    "sum_index_not_in_body": "C2",
    "lhs_rhs_index_mismatch": "C3",
    "repeated_index_in_subscript": "C4",
    "unbound_variable": "C5",
    "bound_name_not_in_equation": "C5",
    "name_bound_twice": "C5",
    "subscript_does_not_match_tensor_labels": "C6",
    "variable_with_two_subscript_sets": "C7",
    "lhs_variable_on_rhs": "C7",
    "index_upper_on_one_side_lower_on_the_other": "C8",
    "index_occurs_more_than_twice_in_a_product": "C9",
    "number_more_precise_than_kept": "literal",
    "capacity_exceeded": "capacity",
    "rule_signature_mismatch": "rule",
}

# Translator messages (properties of the document) -> a code.
DOCUMENT_CODES = [
    (r"is used before anything gives it a value|is (?:written|updated) before it has a value", "UNDEFINED"),
    (r"no statement says .* are of one kind|is of the kind .* and '", "RENAME_KIND"),
    (r"keeps each index's height", "RENAME_HEIGHT"),
    (r"the same indices in another order", "RENAME_ORDER"),
    (r"is already of the kind", "KIND_TWICE"),
    (r"indices \(.*\) but is written with|is written with \d+ indices but has", "INDEX_COUNT"),
    (r"Kronecker delta|\\delta", "DELTA"),
    (r"independent", "INDEPENDENCE"),
    (r"iteration|the \\(?:sum|max|min) runs over", "ITERATION"),
    (r"left-hand side .* must be one variable", "LHS"),
]

RUNTIME_CODES = [
    (r"has extent \d+, but an earlier tensor gave it \d+", "EXTENT_MISMATCH"),
    (r"cannot open|No such file|could not read", "DATA"),
]


def out(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False, indent=1))
    sys.exit(code)


def fail(msg):
    out({"ok": False, "error": msg}, 2)


def read_doc(path):
    p = Path(path)
    if not p.exists():
        fail(f"{path} does not exist")
    return p, p.read_text(encoding="utf-8").splitlines(keepends=True)


def formulas_with_ids(lines):
    fs = extract_formulas(lines)
    return [(f"f{k + 1}", f) for k, f in enumerate(fs)]


# ---------------------------------------------------------------- structure
def cmd_structure(args):
    p, lines = read_doc(args.doc)
    if is_program(p):
        out({"ok": True, "doc": p.name, "document": str(program_document(p, lines).relative_to(ROOT)),
             "statements": [{"id": fid, "line": n, "depth": program_depth(lines[n - 1]), "body": code}
                            for fid, n, code in program_statements(lines)]})
    pairs = formulas_with_ids(lines)
    by_line = {f.line_no: fid for fid, f in pairs}
    stmts = classify([f for _, f in pairs])
    kinds = {}
    rows = []
    for s in stmts:
        row = {"id": by_line.get(s.line), "kind": s.kind, "line": s.line, "depth": s.depth, "body": s.body}
        if s.target is not None:
            row["target"] = {"name": s.target.name, "labels": s.target.labels or []}
        if s.kind in ("equation", "update"):
            row["uses"] = sorted(set(s.uses))
        if s.kind in ("load", "write"):
            row["path"] = s.path
        if s.kind == "fill":
            row["value"] = s.value
        if s.kind == "loop":
            row.update(index=s.letter, count=s.count)
        if s.kind == "independent":
            row["index"] = s.letter
        if s.kind == "kind":
            for n in s.uses:
                kinds[n] = s.rhs
            row.update(indices=s.uses, of_kind=s.rhs)
        rows.append(row)
    prose = [{"id": fid, "line": f.line_no, "body": f.body} for fid, f in pairs
             if f.line_no not in {s.line for s in stmts}]
    out({"ok": True, "doc": p.name, "statements": rows, "kinds": kinds, "prose_formulas": len(prose)})


# ---------------------------------------------------------------- check
def _line_to_id(lines):
    return {f.line_no: fid for fid, f in formulas_with_ids(lines)}


def _formula_at(lines, line):
    for fid, f in formulas_with_ids(lines):
        if f.line_no == line:
            return fid, f.body
    return None, None


def _quoted(msg):
    """The quoted names in a message (identifiers and index lists, not phrases)."""
    return [q for q in re.findall(r"'([^']*)'", msg) if re.fullmatch(r"[\w^{}\\,]+", q)]


def translate(p, lines, implicit):
    """Return (cpp, diagnostic or None)."""
    try:
        cpp = emit_program(extract_formulas(lines), p.name, implicit)
        return cpp, None
    except DocumentError as e:
        msg = str(e)
        m = re.match(r"(?:[^:\s]+:)?(\d+): (.*)", msg, re.S) or re.match(r"line (\d+): (.*)", msg, re.S)
        line = int(m.group(1)) if m else None
        text = m.group(2) if m else msg
        code = next((c for pat, c in DOCUMENT_CODES if re.search(pat, text)), "DOCUMENT")
        fid, body = _formula_at(lines, line) if line else (None, None)
        return None, {"stage": "translate", "code": code, "rule": "document", "line": line, "id": fid,
                      "formula": body, "names": _quoted(text), "message": text}


def compile_diag(p, lines, stderr):
    m = re.search(r"error::(\w+)<(.*?)>['’]", stderr)
    at = re.search(re.escape(p.name) + r":(\d+):", stderr)
    line = int(at.group(1)) if at else None
    fid, body = _formula_at(lines, line) if line else (None, None)
    if m:
        name = m.group(1)
        names = re.findall(r'FixedString<\d+>\{"((?:[^"\\]|\\.)*)"\}', m.group(2))
        sa = re.search(r"static assertion failed: (.*)", stderr)
        return {"stage": "compile", "code": name, "rule": COMPILE_RULES.get(name, "other"), "line": line, "id": fid,
                "formula": body, "names": names, "message": sa.group(1).strip() if sa else name}
    if "axis labels differ" in stderr:
        return {"stage": "compile", "code": "result_type_mismatch", "rule": "C3", "line": line, "id": fid,
                "formula": body, "names": [], "message": "the result's labels differ from the declared type"}
    first = next((ln for ln in stderr.splitlines() if "error" in ln), stderr.strip()[:300])
    return {"stage": "compile", "code": "compiler_error", "rule": "other", "line": line, "id": fid,
            "formula": body, "names": [], "message": first.strip()[:400]}


def check(p, lines, implicit, keep=None):
    t0 = time.time()
    cpp, diag = translate(p, lines, implicit)
    if diag:
        return {"ok": False, "seconds": round(time.time() - t0, 3), "diagnostics": [diag]}, None
    # Without `keep` the file is only needed for the compiler call, so the
    # directory is removed afterwards; every check used to leave one behind.
    with contextlib.nullcontext(keep) if keep else tempfile.TemporaryDirectory(prefix="sch-") as d:
        src = Path(d) / "p.cpp"
        src.write_text(cpp, encoding="utf-8")
        r = subprocess.run([CXX, "-std=c++20", "-fsyntax-only", f"-I{ROOT / 'include'}", str(src)],
                           capture_output=True, text=True)
    res = {"ok": r.returncode == 0, "seconds": round(time.time() - t0, 3),
           "diagnostics": [] if r.returncode == 0 else [compile_diag(p, lines, r.stderr)]}
    return res, cpp


def cmd_check(args):
    p, lines = read_doc(args.doc)
    if is_program(p):
        if not args.contract:
            out({"doc": p.name, **program_check(p, lines)})
        # Condition C: the checks of the document, made while the program runs.
        t0 = time.time()
        res = program_exec(p, lines, args.timeout, contract=True)
        ok = res["ok"] or res.get("stage") == "run"  # an exception is a run failure, not a broken check
        out({"doc": p.name, "ok": ok, "seconds": round(time.time() - t0, 3),
             "diagnostics": [] if ok else res["diagnostics"]})
    res, _ = check(p, lines, args.implicit_renames)
    res["doc"] = p.name
    out(res)


# ---------------------------------------------------------------- edit
def cmd_edit(args):
    p, lines = read_doc(args.doc)
    if is_program(p):
        program_edit(p, lines, args)
    pairs = dict(formulas_with_ids(lines))
    if args.id not in pairs:
        fail(f"no formula {args.id} (the document has f1..f{len(pairs)})")
    f = pairs[args.id]
    start = f.line_no - 1
    head = lines[start].rstrip("\n")
    if not head.startswith(INSET_BEGIN):
        fail(f"{args.id}: line {f.line_no} is not a formula inset")
    end = start + 1
    while end < len(lines) and not lines[end].startswith(INSET_END):
        end += 1
    inline = head[len(INSET_BEGIN):].strip().startswith("$")
    body = " ".join(args.body.split())
    if "\n" in args.body.strip() or "\\end_inset" in body or "\\begin_inset" in body:
        fail("the new formula must be one line of LaTeX")
    # Keep the layout of the old inset, so the lines of the other formulas
    # (and their diagnostics) do not move.
    if inline:
        new = [f"{INSET_BEGIN} ${body}$\n"]
    elif end - start == 1:
        new = [f"{INSET_BEGIN} \\[{body}\\]\n"]
    else:
        new = [f"{INSET_BEGIN} \\[\n", body + "\n", "\\]\n"]
    lines2 = lines[:start] + new + lines[end:]
    dest = Path(args.out)
    dest.write_text("".join(lines2), encoding="utf-8")
    out({"ok": True, "doc": dest.name, "id": args.id, "before": f.body, "after": body,
         "line_shift": len(new) - (end - start)})


# ---------------------------------------------------------------- move
class _Mark(str):
    """A nesting line written by ``move`` (as opposed to one the document already had)."""


def _drop_empty_nesting(lines):
    """Remove a \\begin_deeper directly followed by \\end_deeper (or the reverse), blank
    lines between, when ``move`` wrote at least one of the two: the pair holds no
    paragraph, so it changes nothing. Pairs the document already had are kept."""
    pair = {"\\begin_deeper": "\\end_deeper", "\\end_deeper": "\\begin_deeper"}
    changed = True
    while changed:
        changed = False
        marks = [k for k, ln in enumerate(lines) if ln.strip() in pair]
        for a, b in zip(marks, marks[1:]):
            if (pair[lines[a].strip()] == lines[b].strip() and all(not ln.strip() for ln in lines[a + 1:b])
                    and (isinstance(lines[a], _Mark) or isinstance(lines[b], _Mark))):
                del lines[b], lines[a]
                changed = True
                break
    return [str(ln) for ln in lines]


def _layout_around(lines, start, end):
    """The paragraph holding lines[start:end+1]: (index of its \\begin_layout, its name,
    index of its \\end_layout)."""
    b = start
    while b >= 0 and not lines[b].startswith("\\begin_layout "):
        b -= 1
    e = end
    while e < len(lines) and not lines[e].startswith("\\end_layout"):
        e += 1
    if b < 0 or e >= len(lines):
        fail("the formula is not inside a paragraph")
    return b, lines[b].split(None, 1)[1].strip(), e


def cmd_move(args):
    """Change how deep a statement is nested, keeping its text and its place in the order.

    In a document the depth is LyX's paragraph depth (each \\begin_deeper adds one); the
    formula is taken out of its paragraph into a paragraph of its own at the new depth. A
    loop's body is the deeper statements that follow it, so moving a statement out of a
    loop also ends the loop there. In a program the depth is the indentation, four spaces
    a level."""
    p, lines = read_doc(args.doc)
    if args.depth < 0:
        fail("the depth is 0 or more")
    if is_program(p):
        rows = {fid: (n, code) for fid, n, code in program_statements(lines)}
        if args.id not in rows:
            fail(f"no statement {args.id} in {p.name}")
        n, code = rows[args.id]
        old = program_depth(lines[n - 1])
        lines2 = list(lines)
        lines2[n - 1] = " " * (4 * args.depth) + lines[n - 1].lstrip(" ")
        Path(args.out).write_text("".join(lines2), encoding="utf-8")
        out({"ok": True, "doc": Path(args.out).name, "id": args.id, "before": old, "after": args.depth})
    pairs = dict(formulas_with_ids(lines))
    if args.id not in pairs:
        fail(f"no formula {args.id} (the document has f1..{len(pairs)})")
    f = pairs[args.id]
    start = f.line_no - 1
    end = start
    while end < len(lines) and not lines[end].startswith(INSET_END):
        end += 1
    b, layout, e = _layout_around(lines, start, end)
    d0, d = f.depth, args.depth
    before = lines[b + 1:start]
    after = lines[end + 1:e]
    down, up = [_Mark("\\end_deeper\n")] * max(d0 - d, 0), [_Mark("\\begin_deeper\n")] * max(d - d0, 0)
    new = []
    if any(ln.strip() for ln in before):
        new += [lines[b], *before, "\\end_layout\n", "\n"]
    new += down + up + ["\\begin_layout Standard\n", "\n", *lines[start:end + 1], "\n", "\\end_layout\n", "\n"]
    new += [_Mark("\\begin_deeper\n")] * max(d0 - d, 0) + [_Mark("\\end_deeper\n")] * max(d - d0, 0)
    if any(ln.strip() for ln in after):
        new += [lines[b], *after, "\\end_layout\n"]
    lines2 = _drop_empty_nesting(lines[:b] + new + lines[e + 1:])
    moved = dict(formulas_with_ids(lines2))
    others = {k: g.depth for k, g in pairs.items() if k != args.id}
    if moved.get(args.id) is None or moved[args.id].depth != d or \
            any(moved[k].depth != v for k, v in others.items()):
        fail(f"{args.id}: could not move it to depth {d} without moving other statements")
    Path(args.out).write_text("".join(lines2), encoding="utf-8")
    out({"ok": True, "doc": Path(args.out).name, "id": args.id, "before": d0, "after": d})


# ---------------------------------------------------------------- run
SCALAR_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*) = (-?[0-9.]+(?:[eE][+-]?\d+)?|-?inf|-?nan)$")


def cmd_run(args):
    p, lines = read_doc(args.doc)
    if is_program(p):
        program_run(p, lines, args)
    with tempfile.TemporaryDirectory(prefix="sch-run-") as d:
        work = Path(d) / "doc"
        work.mkdir()
        # A scratch directory with the data files the document reads: the run
        # may write files (records) next to the document, and the original
        # directory stays untouched. Only the files named by the document's
        # data statements are copied.
        for s in classify(extract_formulas(lines)):
            if s.kind == "load":
                src_f = (p.parent / s.path).resolve()
                if not src_f.is_relative_to(p.parent.resolve()) or not src_f.is_file():
                    continue  # the run reports the missing file with its line
                dst = work / s.path
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_f, dst)
        res, cpp = check(p, lines, args.implicit_renames, keep=d)
        res["doc"] = p.name
        if not res["ok"]:
            res["stage"] = "check"
            out(res)
        t0 = time.time()
        b = subprocess.run([CXX, "-std=c++20", "-O2", f"-I{ROOT / 'include'}", str(Path(d) / "p.cpp"),
                            "-o", str(Path(d) / "p"), "-lpthread"], capture_output=True, text=True)
        res["build_seconds"] = round(time.time() - t0, 3)
        if b.returncode:
            res.update(ok=False, stage="build", diagnostics=[compile_diag(p, lines, b.stderr)])
            out(res)
        results = Path(d) / "results"
        t0 = time.time()
        try:
            r = subprocess.run([str(Path(d) / "p"), str(results)], cwd=work, capture_output=True, text=True,
                               timeout=args.timeout)
        except subprocess.TimeoutExpired:
            res.update(ok=False, stage="run", diagnostics=[{"stage": "run", "code": "TIMEOUT", "rule": "budget",
                                                             "message": f"did not finish in {args.timeout} s"}])
            out(res)
        res["run_seconds"] = round(time.time() - t0, 3)
        scalars = {}
        for ln in r.stdout.splitlines():
            m = SCALAR_RE.match(ln.strip())
            if m:
                scalars[m.group(1)] = float(m.group(2))
        res["scalars"] = scalars
        files = {}
        copied = {s.path for s in classify(extract_formulas(lines)) if s.kind == "load"}
        for f in sorted(list(results.glob("*.csv")) + [x for x in work.glob("*.csv") if x.name not in copied]):
            files[f.name] = f.read_text()
        if args.out:
            Path(args.out).mkdir(parents=True, exist_ok=True)
            for name, text in files.items():
                (Path(args.out) / name).write_text(text)
        res["files"] = sorted(files)
        res["file_stats"] = {name: _stats(text) for name, text in files.items()}
        # The values themselves of small files, for oracles that compare point by point.
        res["file_values"] = {name: v for name, text in files.items() if len(v := _values(text)) <= 256}
        if r.returncode:
            msg = (r.stderr.strip() or r.stdout.strip())[-400:]
            m = re.search(re.escape(p.name) + r":(\d+): (.*)", msg)
            line = int(m.group(1)) if m else None
            fid, body = _formula_at(lines, line) if line else (None, None)
            code = next((c for pat, c in RUNTIME_CODES if re.search(pat, msg)), "RUNTIME")
            res.update(ok=False, stage="run", diagnostics=[{"stage": "run", "code": code, "rule": "run time",
                                                             "line": line, "id": fid, "formula": body,
                                                             "names": _quoted(msg), "message": msg}])
        out(res)


def _values(text):
    vals = []
    for ln in text.splitlines():
        if ln.startswith("#"):
            continue
        for x in ln.split(","):
            try:
                vals.append(float(x))
            except ValueError:
                pass
    return vals


def _stats(text):
    vals = _values(text)
    if not vals:
        return {"n": 0}
    return {"n": len(vals), "min": min(vals), "max": max(vals), "max_abs": max(abs(v) for v in vals)}


# ---------------------------------------------------------------- verify
def cmd_verify(args):
    run = json.loads(Path(args.run).read_text())
    oracle = json.loads(Path(args.oracle).read_text())
    checks = []
    if not run.get("ok"):
        out({"ok": True, "passed": False, "reason": "the run failed", "stage": run.get("stage"), "checks": []})
    for name, spec in oracle.get("scalars", {}).items():
        got = run.get("scalars", {}).get(name)
        want, rtol, atol = spec["value"], spec.get("rtol", 0.0), spec.get("atol", 0.0)
        ok = got is not None and abs(got - want) <= atol + rtol * abs(want)
        checks.append({"check": name, "expected": want, "got": got, "rtol": rtol, "atol": atol, "passed": ok})
    for name, spec in oracle.get("files", {}).items():
        st = run.get("file_stats", {}).get(name)
        if "values" in spec:
            got = run.get("file_values", {}).get(name)
            want, rtol, atol = spec["values"], spec.get("rtol", 0.0), spec.get("atol", 0.0)
            worst = None
            if got is not None and len(got) == len(want):
                worst = max(abs(g - w) / (atol + rtol * abs(w)) for g, w in zip(got, want))
            checks.append({"check": f"{name}:values", "expected": f"{len(want)} values within atol {atol} + rtol {rtol}",
                           "got": None if worst is None else f"worst {worst:.3g} of the tolerance",
                           "passed": worst is not None and worst <= 1.0})
            spec = {k: v for k, v in spec.items() if k not in ("values", "rtol", "atol")}
        for key, bound in spec.items():
            stat, op = key.rsplit("_", 1)  # e.g. max_abs_le, min_ge
            got = None if st is None else st.get(stat)
            ok = got is not None and (got <= bound if op == "le" else got >= bound)
            checks.append({"check": f"{name}:{key}", "expected": bound, "got": got, "passed": ok})
    out({"ok": True, "passed": bool(checks) and all(c["passed"] for c in checks), "checks": checks,
         "oracle": oracle.get("name", Path(args.oracle).stem)})


# ---------------------------------------------------------------- Python programs
# The baseline of the comparison (condition B, harness/baseline/): a document
# written as a named-axis Python program (xarray). One statement per formula,
# each line tagged with the formula id it stands for ("# f8"); a header line
# "# document: <path>" names the document whose data files it reads. The
# commands above take such a program in place of a document: structure lists
# the tagged statements, check parses it, edit replaces one statement, run
# runs it in a scratch directory and reports what a document's run reports.

PY_TAG = re.compile(r"^(\s*)(.*?)\s*#\s*(f\d+)\s*$")
PY_DOC = re.compile(r"^#\s*document:\s*(\S+)")
PYTHON = os.environ.get("SCH_PYTHON", sys.executable)

# Python exceptions -> a code, by the message (first match wins).
PY_CODES = [
    (r"conflicting sizes|cannot reindex|different sizes? |not aligned|size .* does not match|cannot be broadcast"
     r"|shape mismatch|could not be broadcast", "EXTENT_MISMATCH"),
    (r"not found in array dimensions|Dimensions? .* (?:do|does) not exist|not a valid dimension|not found in "
     r"(?:the )?dim|missing dimensions|dimensions? .* not found|no dimension", "DIM_NOT_FOUND"),
    (r"conflicts with|already exists|duplicate dim", "DIM_CONFLICT"),
    (r"must be a superset of existing dimensions|dimensions? .* do not match|different dimensions", "DIM_MISMATCH"),
    (r"No such file|cannot open|could not read", "DATA"),
]


def is_program(p):
    return p.suffix == ".py"


def program_statements(lines):
    """(id, line, code) for each tagged statement."""
    rows = []
    for n, ln in enumerate(lines, 1):
        m = PY_TAG.match(ln.rstrip("\n"))
        if m and not m.group(2).startswith("#"):
            rows.append((m.group(3), n, m.group(2)))
    return rows


def program_depth(line):
    """How deep a program line is nested: its indentation, four spaces a level."""
    return (len(line) - len(line.lstrip(" "))) // 4


def program_document(p, lines):
    for ln in lines[:5]:
        m = PY_DOC.match(ln)
        if m:
            return ROOT / m.group(1)
    fail(f"{p.name}: no '# document: <path>' line at the top")


def _program_at(lines, line):
    for fid, n, code in program_statements(lines):
        if n == line:
            return fid, code
    return None, None


def program_check(p, lines):
    t0 = time.time()
    try:
        compile("".join(lines), p.name, "exec")
        return {"ok": True, "seconds": round(time.time() - t0, 3), "diagnostics": []}
    except SyntaxError as e:
        fid, code = _program_at(lines, e.lineno)
        return {"ok": False, "seconds": round(time.time() - t0, 3),
                "diagnostics": [{"stage": "parse", "code": "SYNTAX", "rule": "python", "line": e.lineno, "id": fid,
                                 "formula": code, "names": [], "message": str(e.msg)}]}


def program_edit(p, lines, args):
    rows = {fid: (n, code) for fid, n, code in program_statements(lines)}
    if args.id not in rows:
        fail(f"no statement {args.id} in {p.name}")
    n, before = rows[args.id]
    body = args.body.strip()
    if "\n" in body:
        fail("the new statement must be one line of Python")
    m = PY_TAG.match(lines[n - 1].rstrip("\n"))
    lines2 = list(lines)
    lines2[n - 1] = f"{m.group(1)}{body}  # {args.id}\n"
    dest = Path(args.out)
    dest.write_text("".join(lines2), encoding="utf-8")
    out({"ok": True, "doc": dest.name, "id": args.id, "before": before, "after": body, "line_shift": 0})


def program_contract(doc, dlines):
    """What the document declares, for the checks of condition C: the indices of each
    statement's target (heights dropped, the indices of enclosing loops removed) and
    the kind of each index."""
    pairs = formulas_with_ids(dlines)
    by_line = {f.line_no: fid for fid, f in pairs}
    statements, kinds, loops = {}, {}, []
    for s in classify([f for _, f in pairs]):
        loops = [(d, x) for d, x in loops if d < s.depth]
        if s.kind == "loop":
            loops.append((s.depth, s.letter))
        elif s.kind == "kind":
            kinds.update({n: s.rhs for n in s.uses})
        elif s.target is not None and s.kind in ("load", "fill", "equation", "update"):
            iterated = {x for _, x in loops}
            statements[by_line[s.line]] = [lb.lstrip("^_") for lb in (s.target.labels or [])
                                           if lb.lstrip("^_") not in iterated]
    return {"document": str(doc.relative_to(ROOT)), "statements": statements, "kinds": kinds}


def program_run(p, lines, args):
    out(program_exec(p, lines, args.timeout, getattr(args, "contract", False), args.out))


def program_exec(p, lines, timeout, contract=False, out_dir=None):
    """Run a program in a scratch directory; with contract, under the checks of its document."""
    doc = program_document(p, lines)
    dlines = doc.read_text(encoding="utf-8").splitlines(keepends=True)
    loads = {s.path for s in classify(extract_formulas(dlines)) if s.kind == "load"}
    res = {"doc": p.name, **program_check(p, lines)}
    if not res["ok"]:
        res["stage"] = "check"
        return res
    with tempfile.TemporaryDirectory(prefix="sch-run-") as d:
        work = Path(d) / "doc"
        work.mkdir()
        for path in loads:
            # A working copy (tasks.py make) has the data beside the program;
            # the programs in harness/baseline read the document's.
            src_f = p.parent / path if (p.parent / path).is_file() else doc.parent / path
            if src_f.is_file():
                (work / path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_f, work / path)
        prog = work / p.name
        prog.write_text("".join(lines), encoding="utf-8")
        results = Path(d) / "results"
        env = dict(os.environ, PYTHONPATH=str(HERE / "baseline"))
        cmd = [PYTHON, prog.name, str(results)]
        if contract:
            cfile = Path(d) / "contract.json"
            cfile.write_text(json.dumps(program_contract(doc, dlines)))
            cmd = [PYTHON, str(HERE / "baseline" / "xr_check.py"), str(prog), str(cfile), str(results)]
        t0 = time.time()
        try:
            r = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            res.update(ok=False, stage="run", diagnostics=[{"stage": "run", "code": "TIMEOUT", "rule": "budget",
                                                             "message": f"did not finish in {timeout} s"}])
            return res
        res["run_seconds"] = round(time.time() - t0, 3)
        res["scalars"] = {m.group(1): float(m.group(2)) for ln in r.stdout.splitlines()
                          if (m := SCALAR_RE.match(ln.strip()))}
        files = {f.name: f.read_text() for f in sorted(list(results.glob("*.csv")) +
                                                      [x for x in work.glob("*.csv") if x.name not in loads])}
        if out_dir:
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            for name, text in files.items():
                (Path(out_dir) / name).write_text(text)
        res["files"] = sorted(files)
        res["file_stats"] = {name: _stats(text) for name, text in files.items()}
        res["file_values"] = {name: v for name, text in files.items() if len(v := _values(text)) <= 256}
        if r.returncode:
            err = r.stderr.strip()
            broken = [ln[len("SCH-CONTRACT "):] for ln in err.splitlines() if ln.startswith("SCH-CONTRACT ")]
            if broken:
                dg = json.loads(broken[-1])
                fid = dg.get("id")
                code = next((c for f, _, c in program_statements(lines) if f == fid), None)
                res.update(ok=False, stage="contract", diagnostics=[{
                    "stage": "contract", "rule": "document", "formula": code, **dg}])
                return res
            frames = re.findall(r'File "(?:[^"]*/)?' + re.escape(p.name) + r'", line (\d+)', err)
            line = int(frames[-1]) if frames else None
            fid, code = _program_at(lines, line) if line else (None, None)
            last = err.splitlines()[-1] if err else ""
            exc = last.split(":", 1)[0].strip()
            msg = last[len(exc) + 1:].strip() if ":" in last else last
            kind = next((c for pat, c in PY_CODES if re.search(pat, last)), exc or "RUNTIME")
            res.update(ok=False, stage="run", diagnostics=[{"stage": "run", "code": kind, "rule": "run time",
                                                             "line": line, "id": fid, "formula": code,
                                                             "names": _quoted(msg), "exception": exc,
                                                             "message": msg[-400:]}])
        return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("structure"); s.add_argument("doc"); s.set_defaults(f=cmd_structure)
    c = sub.add_parser("check"); c.add_argument("doc"); c.add_argument("--implicit-renames", action="store_true")
    c.add_argument("--contract", action="store_true",
                   help="a Python program: run it under its document's declarations (condition C)")
    c.add_argument("--timeout", type=float, default=600)
    c.set_defaults(f=cmd_check)
    e = sub.add_parser("edit"); e.add_argument("doc"); e.add_argument("--id", required=True)
    e.add_argument("--body", required=True); e.add_argument("--out", required=True); e.set_defaults(f=cmd_edit)
    mv = sub.add_parser("move"); mv.add_argument("doc"); mv.add_argument("--id", required=True)
    mv.add_argument("--depth", type=int, required=True); mv.add_argument("--out", required=True)
    mv.set_defaults(f=cmd_move)
    r = sub.add_parser("run"); r.add_argument("doc"); r.add_argument("--timeout", type=float, default=600)
    r.add_argument("--out", help="also copy the result files here"); r.add_argument("--implicit-renames", action="store_true")
    r.add_argument("--contract", action="store_true", help="a Python program: run it under its document's declarations")
    r.set_defaults(f=cmd_run)
    v = sub.add_parser("verify"); v.add_argument("run"); v.add_argument("oracle"); v.set_defaults(f=cmd_verify)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
