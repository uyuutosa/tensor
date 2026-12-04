# SPDX-License-Identifier: MIT
"""Run a baseline program under the checks its document's declarations give (condition C).

    python xr_check.py PROGRAM CONTRACT.json [RESULTS]

The documents are checked against what they declare: the indices of each
statement's target, and which indices are of one kind. A named-axis program
can be held to the same declarations, but only while it runs. This runner
executes PROGRAM with two checks added, and stops at the first statement that
breaks one:

- ``AXIS_SET_MISMATCH``: after a tagged assignment (``# f10``), the value
  assigned has the axes the document gives the statement's target (as a set:
  xarray matches axes by name, so their order is not part of the value).
  Indices the document iterates over (``s`` in ``K_{s,l}`` inside a loop over
  ``s``) are not axes of the value.
- ``RENAME_KIND``: ``rename`` maps an axis only to another index of the same
  declared kind, as a use of a variable under other indices must in the
  document.

A broken check is printed on stderr as one line ``SCH-CONTRACT <json>`` and the
runner exits with 3. CONTRACT.json is written by ``sch.py`` from the document:
``{"statements": {"f10": ["s", "c"], ...}, "kinds": {"f": "features", ...}}``.
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

import xarray as xr

TAG = re.compile(r"#\s*(f\d+)\s*$")


class ContractError(Exception):
    pass


def main():
    prog, contract = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text())
    sys.argv = [str(prog), *sys.argv[3:]]  # xr_io reads the results directory from argv[1]
    src = prog.read_text(encoding="utf-8")
    ids = {n: m.group(1) for n, ln in enumerate(src.splitlines(), 1) if (m := TAG.search(ln))}
    want = contract["statements"]
    kinds = contract["kinds"]

    def report(code, fid, line, names, message, **extra):
        print("SCH-CONTRACT " + json.dumps({"code": code, "id": fid, "line": line, "names": names,
                                            "message": message, **extra}), file=sys.stderr)
        raise ContractError(message)

    def check(fid, line, value):
        dims = list(value.dims) if isinstance(value, xr.DataArray) else []
        expected = want[fid]
        if set(dims) != set(expected) or len(dims) != len(expected):
            missing = [d for d in expected if d not in dims]
            extra = [d for d in dims if d not in expected]
            report("AXIS_SET_MISMATCH", fid, line, missing + extra,
                   f"{fid}: the value has the axes ({', '.join(dims)}); the document declares "
                   f"({', '.join(expected)})", expected=expected, actual=dims)
        return value

    rename = xr.DataArray.rename

    def checked_rename(self, new_name_or_name_dict=None, **names):
        mapping = dict(new_name_or_name_dict) if isinstance(new_name_or_name_dict, dict) else {}
        mapping.update(names)
        frame = sys._getframe(1)
        while frame and frame.f_code.co_filename != str(prog):
            frame = frame.f_back
        line = frame.f_lineno if frame else None
        for old, new in mapping.items():
            if old in self.dims and (kinds.get(old) is None or kinds.get(old) != kinds.get(new)):
                why = (f"'{old}' and '{new}' are of different kinds ({kinds.get(old)}, {kinds.get(new)})"
                       if kinds.get(old) and kinds.get(new) else
                       f"no statement says '{old}' and '{new}' are of one kind")
                report("RENAME_KIND", ids.get(line), line, [old, new], f"rename {old} -> {new}: {why}")
        return rename(self, new_name_or_name_dict, **names)

    xr.DataArray.rename = checked_rename

    tree = ast.parse(src, str(prog))

    class Insert(ast.NodeTransformer):
        def generic_visit(self, node):
            super().generic_visit(node)
            for field in ("body", "orelse"):
                stmts = getattr(node, field, None)
                if isinstance(stmts, list):
                    setattr(node, field, [x for s in stmts for x in self.wrap(s)])
            return node

        def wrap(self, s):
            fid = ids.get(s.lineno)
            if fid not in want or not isinstance(s, (ast.Assign, ast.AugAssign)):
                return [s]
            call = ast.Call(ast.Name("__sch_check", ast.Load()),
                            [ast.Constant(fid), ast.Constant(s.lineno), s.value], [])
            if isinstance(s, ast.Assign):
                s.value = call
                return [ast.fix_missing_locations(ast.copy_location(s, s))]
            # x += e: check x after the update.
            target = s.target
            load = ast.Name(target.id, ast.Load()) if isinstance(target, ast.Name) else None
            after = ast.Expr(ast.Call(ast.Name("__sch_check", ast.Load()),
                                      [ast.Constant(fid), ast.Constant(s.lineno), load], []))
            return [s, ast.fix_missing_locations(ast.copy_location(after, s))] if load else [s]

    tree = Insert().visit(tree)
    ast.fix_missing_locations(tree)
    sys.path.insert(0, str(prog.parent))
    env = {"__name__": "__main__", "__file__": str(prog), "__sch_check": check}
    try:
        exec(compile(tree, str(prog), "exec"), env)
    except ContractError:
        sys.exit(3)


if __name__ == "__main__":
    main()
