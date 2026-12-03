#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""tasks — repair tasks built from the executable documents, and their grading.

A task is a document that passes its oracle, with one formula replaced by a
wrong one (an index typo, a dropped sum, a sign, a numeral, ...). The task
set is ``tasks/tasks.json``; the wrong formula is stored there, the right one
is the base document's own formula, and the oracle is the base document's.

    tasks.py list                         the tasks, one line each
    tasks.py make TASK --out DIR          a working copy for a solver: the broken
                                          document, its data files, TASK.md
    tasks.py grade TASK DOC               run DOC, verify it with the task's oracle,
                                          and say which formulas differ from the base
    tasks.py probe [--only ID ...]        for every task: what catches the error
                                          (translator, compiler, run, oracle, nothing)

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
    s = sch("structure", doc)
    if not s.get("ok"):
        fail(f"cannot read {doc}: {s.get('error')}")
    return {st["id"]: st["body"] for st in s["statements"]}


def build(task, base, dest):
    """Write the broken document and the data it reads into dest; return its path."""
    src = ROOT / base["doc"]
    dest.mkdir(parents=True, exist_ok=True)
    s = sch("structure", src)
    for st in s["statements"]:
        if st["kind"] == "load":
            f = src.parent / st["path"]
            if f.is_file():
                (dest / st["path"]).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dest / st["path"])
    doc = dest / src.name
    shutil.copy2(src, doc)
    for e in task["edits"]:
        r = sch("edit", doc, "--id", e["id"], "--body", e["body"], "--out", doc)
        if not r.get("ok"):
            fail(f"{task['id']}: cannot apply the edit to {e['id']}: {r.get('error')}")
    return doc


def statement(task, base, doc):
    return (f"# Repair task {task['id']}\n\n"
            f"The document `{doc.name}` computes the following.\n\n{base['purpose']}\n\n"
            "One formula of the document is wrong. Change the document so that it computes what it is\n"
            "meant to compute. The data files are correct and must not be changed.\n")


def cmd_list(args):
    bases, tasks = load_spec()
    out({"ok": True, "tasks": [{"id": t["id"], "base": t["base"], "category": t["category"]}
                               for t in tasks.values()], "bases": sorted(bases)})


def cmd_make(args):
    t, base = task_and_base(args.task)
    dest = Path(args.out)
    if dest.exists() and any(dest.iterdir()):
        fail(f"{dest} is not empty")
    doc = build(t, base, dest)
    (dest / "TASK.md").write_text(statement(t, base, doc))
    out({"ok": True, "task": t["id"], "doc": str(doc), "statement": str(dest / "TASK.md")})


def grade(t, base, doc, timeout):
    with tempfile.TemporaryDirectory(prefix="tasks-grade-") as d:
        run = sch("run", doc, "--timeout", timeout)
        rp = Path(d) / "run.json"
        rp.write_text(json.dumps(run))
        ver = sch("verify", rp, ROOT / base["oracle"])
    want = formulas(ROOT / base["doc"])
    got = formulas(doc)
    changed = sorted(set(want) ^ set(got) | {k for k in want if k in got and want[k] != got[k]},
                     key=lambda k: int(k[1:]))
    return {"passed": bool(ver.get("passed")), "checks": ver.get("checks", []),
            "run_ok": run.get("ok"), "stage": run.get("stage"), "diagnostics": run.get("diagnostics", []),
            "differs_from_base": changed, "restores_base": not changed}


def cmd_grade(args):
    t, base = task_and_base(args.task)
    res = grade(t, base, Path(args.doc), args.timeout)
    out({"ok": True, "task": t["id"], **res})


def cmd_probe(args):
    bases, tasks = load_spec()
    ids = args.only or list(tasks)
    base_runs = {}
    rows = []
    for tid in ids:
        if tid not in tasks:
            fail(f"no task {tid!r}")
        t = tasks[tid]
        base = bases[t["base"]]
        mutated = {e["id"] for e in t["edits"]}
        with tempfile.TemporaryDirectory(prefix="tasks-probe-") as d:
            doc = build(t, base, Path(d) / "doc")
            row = {"task": tid, "base": t["base"], "category": t["category"], "mutated": sorted(mutated)}
            chk = sch("check", doc)
            row["check_seconds"] = chk.get("seconds")
            if not chk.get("ok"):
                dg = chk["diagnostics"][0]
                row.update(caught_by=dg["stage"], code=dg["code"], rule=dg["rule"], at=dg.get("id"),
                           located=dg.get("id") in mutated)
                if dg["stage"] == "translate" and dg["code"].startswith("RENAME"):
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
                rows.append(row)
                continue
            rp = Path(d) / "run.json"
            rp.write_text(json.dumps(run))
            ver = sch("verify", rp, ROOT / base["oracle"])
            failed = [c for c in ver.get("checks", []) if not c["passed"]]
            if t["base"] not in base_runs:
                base_runs[t["base"]] = sch("run", ROOT / base["doc"], "--timeout", args.timeout)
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
    res = {"ok": True, "tasks": len(rows), "summary": summary, "rows": rows}
    if args.out:
        Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n")
    out(res)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").set_defaults(f=cmd_list)
    m = sub.add_parser("make"); m.add_argument("task"); m.add_argument("--out", required=True)
    m.set_defaults(f=cmd_make)
    g = sub.add_parser("grade"); g.add_argument("task"); g.add_argument("doc")
    g.add_argument("--timeout", default="600"); g.set_defaults(f=cmd_grade)
    p = sub.add_parser("probe"); p.add_argument("--only", nargs="*"); p.add_argument("--timeout", default="600")
    p.add_argument("--out", help="also write the result here"); p.set_defaults(f=cmd_probe)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
