#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""tasks — repair tasks built from the executable documents, and their grading.

A task is a document that passes its oracle, with one formula replaced by a
wrong one (an index typo, a dropped sum, a sign, a numeral, ...) or one
statement nested in the wrong loop (``moves``: the update of a Runge-Kutta step
inside the loop over its stages). The task
set is ``tasks/tasks.json``; the wrong formula is stored there, the right one
is the base document's own formula, and the oracle is the base document's.

    tasks.py list                         the tasks, one line each
    tasks.py make TASK --out DIR          a working copy for a solver: the broken
                                          document, its data files, TASK.md;
                                          with --bare, the document's prose loses
                                          the sentences that state a value a task
                                          changes (``prose_cuts`` of its base)
    tasks.py grade TASK DOC               run DOC, verify it with the task's oracle,
                                          and say which formulas differ from the base
    tasks.py probe [--only ID ...]        for every task: what catches the error
                                          (translator, compiler, run, oracle, nothing);
                                          with --form xarray --contract, the checks of
                                          condition C come first

Each command takes ``--form``: ``document`` (the LyX document, the default) or
``xarray``, the baseline of the comparison: the same computation written as a
named-axis Python program (``harness/baseline/``), with the same error made in
the same statement and judged by the same oracle. A task whose error cannot be
written in xarray says so (``python_why`` in the task set).

Every command prints one JSON object, like ``sch.py``. The oracle and the
right formula are never written into the directory ``make`` produces.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCH = HERE / "sch.py"
SPEC = HERE / "tasks" / "tasks.json"


def out(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False, indent=1))
    sys.exit(code)


def fail(msg):
    out({"ok": False, "error": msg}, 2)


def sch(*args, timeout=None):
    r = subprocess.run([sys.executable, str(SCH), *map(str, args)], capture_output=True, text=True,
                       timeout=timeout)
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "error": (r.stderr or r.stdout).strip()[-400:]}


def _finite(x):
    """A value for strict JSON: inf and nan as strings."""
    return str(x) if isinstance(x, float) and (x != x or x in (float("inf"), float("-inf"))) else x


def load_spec():
    spec = json.loads(SPEC.read_text())
    return spec["bases"], {t["id"]: t for t in spec["tasks"]}


def task_and_base(task_id):
    bases, tasks = load_spec()
    if task_id not in tasks:
        fail(f"no task {task_id!r}; `tasks.py list` shows them")
    t = tasks[task_id]
    return t, bases[t["base"]]


def formulas(doc):
    """Each statement's text and how deep it is nested: a statement in the wrong loop
    differs from the base as much as a wrong formula does."""
    s = sch("structure", doc)
    if not s.get("ok"):
        fail(f"cannot read {doc}: {s.get('error')}")
    return {st["id"]: (st["body"], st.get("depth", 0)) for st in s["statements"]}


def base_source(base, form):
    """The correct document or program of a base."""
    return ROOT / (base["program"] if form == "xarray" else base["doc"])


def edits(task, form):
    """The task's edits for a form, as (id, text); None if the error cannot be written in it."""
    if form == "xarray":
        return None if task.get("python") is None else [(e["id"], e["code"]) for e in task["python"]]
    return [(e["id"], e["body"]) for e in task.get("edits", [])]


def moves(task):
    """The task's moves, as (id, depth): a statement nested deeper or shallower than in the base.
    A depth is the number of enclosing loops in both forms, so one list serves both."""
    return [(m["id"], m["depth"]) for m in task.get("moves", [])]


def mutated_ids(task, form):
    return {fid for fid, _ in edits(task, form) or []} | {fid for fid, _ in moves(task)}


def build(task, base, dest, form="document", bare=False):
    """Write the broken document (or program) and the data it reads into dest; return its path.

    With ``bare``, the base's ``prose_cuts`` are applied to the copy first: prose that states
    a value some task changes (the step that ten steps to time 1 imply, the profile written
    above its statement), so that a repair cannot be read off the text around the statements."""
    if bare and form != "document":
        fail("--bare applies to --form document: the programs have no prose")
    todo = edits(task, form)
    if todo is None:
        fail(f"{task['id']}: the error cannot be written in {form}: {task.get('python_why')}")
    doc_src = ROOT / base["doc"]
    src = base_source(base, form)
    dest.mkdir(parents=True, exist_ok=True)
    s = sch("structure", doc_src)
    for st in s["statements"]:
        if st["kind"] == "load":
            f = doc_src.parent / st["path"]
            if f.is_file():
                (dest / st["path"]).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dest / st["path"])
    if form == "xarray":
        shutil.copy2(HERE / "baseline" / "xr_io.py", dest / "xr_io.py")
    doc = dest / src.name
    shutil.copy2(src, doc)
    if bare:
        text = doc.read_text()
        for cut in base.get("prose_cuts", []):
            if text.count(cut["text"]) != 1:
                fail(f"{task['id']}: a prose cut of its base is not found exactly once: {cut['text'][:60]!r}")
            if cut["text"].count("Formula") != cut["with"].count("Formula"):
                # Statements are numbered by their place among the formulas: removing one
                # renumbers the rest, and the task's edits would land on other statements.
                fail(f"{task['id']}: a prose cut of its base adds or removes a formula")
            text = text.replace(cut["text"], cut["with"])
        doc.write_text(text)
    for fid, text in todo:
        r = sch("edit", doc, "--id", fid, "--body", text, "--out", doc)
        if not r.get("ok"):
            fail(f"{task['id']}: cannot apply the edit to {fid}: {r.get('error')}")
    for fid, depth in moves(task):
        r = sch("move", doc, "--id", fid, "--depth", depth, "--out", doc)
        if not r.get("ok"):
            fail(f"{task['id']}: cannot move {fid} to depth {depth}: {r.get('error')}")
    return doc


def statement(task, base, doc, form="document"):
    what = "program" if form == "xarray" else "document"
    keep = "The data files and `xr_io.py` are" if form == "xarray" else "The data files are"
    # The heading names no task: a task's id says where its error is (iris-rate, ...).
    # The count is left open: a task of category "two" has two wrong statements.
    return ("# Repair task\n\n"
            f"The {what} `{doc.name}` computes the following.\n\n{base['purpose']}\n\n"
            f"At least one statement of the {what} is wrong, in what it says or in which loop it\n"
            f"sits. Change the {what} so that it computes what it is meant to compute. {keep}\n"
            "correct and must not be changed.\n")


def cmd_list(args):
    bases, tasks = load_spec()
    out({"ok": True, "tasks": [{"id": t["id"], "base": t["base"], "category": t["category"],
                                "in_xarray": t.get("python") is not None}
                               for t in tasks.values()], "bases": sorted(bases)})


def cmd_make(args):
    t, base = task_and_base(args.task)
    dest = Path(args.out)
    if dest.exists() and any(dest.iterdir()):
        fail(f"{dest} is not empty")
    doc = build(t, base, dest, args.form, args.bare)
    (dest / "TASK.md").write_text(statement(t, base, doc, args.form))
    out({"ok": True, "task": t["id"], "form": args.form, "doc": str(doc), "statement": str(dest / "TASK.md")})


def grade(t, base, doc, timeout, form="document"):
    with tempfile.TemporaryDirectory(prefix="tasks-grade-") as d:
        run = sch("run", doc, "--timeout", timeout)
        rp = Path(d) / "run.json"
        rp.write_text(json.dumps(run))
        ver = sch("verify", rp, ROOT / base["oracle"])
    want = formulas(base_source(base, form))
    got = formulas(doc)
    changed = sorted(set(want) ^ set(got) | {k for k in want if k in got and want[k] != got[k]},
                     key=lambda k: int(k[1:]))
    return {"passed": bool(ver.get("passed")), "checks": ver.get("checks", []),
            "run_ok": run.get("ok"), "stage": run.get("stage"), "diagnostics": run.get("diagnostics", []),
            "differs_from_base": changed, "restores_base": not changed}


def cmd_grade(args):
    t, base = task_and_base(args.task)
    res = grade(t, base, Path(args.doc), args.timeout, args.form)
    out({"ok": True, "task": t["id"], "form": args.form, **res})


def cmd_probe(args):
    if args.contract and args.form != "xarray":
        fail("--contract applies to --form xarray: the documents are checked against their declarations anyway")
    bases, tasks = load_spec()
    ids = args.only or list(tasks)
    base_runs = {}
    rows = []
    for tid in ids:
        if tid not in tasks:
            fail(f"no task {tid!r}")
        t = tasks[tid]
        base = bases[t["base"]]
        todo = edits(t, args.form)
        if todo is None:
            rows.append({"task": tid, "base": t["base"], "category": t["category"], "caught_by": "not expressible",
                         "why": t.get("python_why")})
            continue
        mutated = mutated_ids(t, args.form)
        with tempfile.TemporaryDirectory(prefix="tasks-probe-") as d:
            doc = build(t, base, Path(d) / "doc", args.form)
            row = {"task": tid, "base": t["base"], "category": t["category"], "mutated": sorted(mutated)}
            chk = sch("check", doc, *(["--contract", "--timeout", args.timeout] if args.contract else []))
            row["check_seconds"] = chk.get("seconds")
            if not chk.get("ok"):
                dg = chk["diagnostics"][0]
                row.update(caught_by=dg["stage"], code=dg["code"], rule=dg["rule"], at=dg.get("id"),
                           located=dg.get("id") in mutated)
                if args.form == "document" and dg["stage"] == "translate" and dg["code"].startswith("RENAME"):
                    # What the old translator (renames by position, unchecked) does with it.
                    old = sch("run", doc, "--implicit-renames", "--timeout", args.timeout)
                    rp = Path(d) / "old.json"
                    rp.write_text(json.dumps(old))
                    ver = sch("verify", rp, ROOT / base["oracle"])
                    row["implicit_renames"] = ("does not compile" if old.get("stage") in ("check", "build")
                                               else "fails at run time" if not old.get("ok")
                                               else "passes the oracle" if ver.get("passed")
                                               else "fails the oracle")
                rows.append(row)
                continue
            run = sch("run", doc, "--timeout", args.timeout)
            row["run_seconds"] = run.get("run_seconds")
            if not run.get("ok"):
                dg = run["diagnostics"][0]
                row.update(caught_by="run", code=dg["code"], rule=dg["rule"], at=dg.get("id"),
                           located=dg.get("id") in mutated)
                if dg.get("exception"):
                    row["exception"] = dg["exception"]
                rows.append(row)
                continue
            rp = Path(d) / "run.json"
            rp.write_text(json.dumps(run))
            ver = sch("verify", rp, ROOT / base["oracle"])
            failed = [c for c in ver.get("checks", []) if not c["passed"]]
            if t["base"] not in base_runs:
                base_runs[t["base"]] = sch("run", base_source(base, args.form), "--timeout", args.timeout)
            b = base_runs[t["base"]]
            same = (run.get("scalars") == b.get("scalars") and run.get("file_stats") == b.get("file_stats"))
            row.update(caught_by="oracle" if failed else "nothing",
                       failed_checks=[{"check": c["check"], "expected": c["expected"], "got": _finite(c["got"])}
                                      for c in failed],
                       result_differs_from_base=not same, located=None)
            if not failed:
                row["scalars"] = run.get("scalars")
                row["base_scalars"] = b.get("scalars")
            rows.append(row)
    for r in rows:
        print(f"{r['task']}: {r['caught_by']}", file=sys.stderr)
    summary = {}
    for r in rows:
        summary.setdefault(r["caught_by"], []).append(r["task"])
    res = {"ok": True, "form": args.form, "contract": args.contract, "tasks": len(rows), "summary": summary,
           "rows": rows}
    if args.out:
        Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n")
    out(res)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").set_defaults(f=cmd_list)
    m = sub.add_parser("make"); m.add_argument("task"); m.add_argument("--out", required=True)
    m.add_argument("--bare", action="store_true",
                   help="cut the prose that states a value a task changes (the base's prose_cuts)")
    m.set_defaults(f=cmd_make)
    g = sub.add_parser("grade"); g.add_argument("task"); g.add_argument("doc")
    g.add_argument("--timeout", default="600"); g.set_defaults(f=cmd_grade)
    p = sub.add_parser("probe"); p.add_argument("--only", nargs="*"); p.add_argument("--timeout", default="600")
    p.add_argument("--out", help="also write the result here")
    p.add_argument("--contract", action="store_true",
                   help="with --form xarray: check each program under its document's declarations (condition C)")
    p.set_defaults(f=cmd_probe)
    for sp in (m, g, p):
        sp.add_argument("--form", choices=("document", "xarray"), default="document",
                       help="the LyX document (default) or the xarray baseline program")
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
