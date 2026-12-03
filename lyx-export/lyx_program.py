# SPDX-License-Identifier: MIT
"""Run a LyX document: its equations plus its conditions become a C++ program.

``lyx_to_tex.py --program`` uses this module. A document is read as an
algorithm written the way a paper writes one:

- ``X_{n,f} \\leftarrow \\text{iris\\_X.csv}`` — data: read the tensor from a
  CSV file next to the document. The subscript gives the axis labels.
- ``W_{f,c} \\leftarrow 0`` / ``\\eta \\leftarrow 0.1`` — an initial value. The
  extent of each axis comes from the data files that use the same label.
- ``t = 1, \\ldots, 500`` — iterate: the statements that follow, up to the last
  update (``\\leftarrow`` with an expression on the right), run 500 times.
- ``z_{n,c} = \\sum_{f} X_{n,f} W_{f,c} + b_{c}`` — a definition. It becomes a
  ``_tex`` literal, so the compiler checks its indices against the data.
- ``W_{f,c} \\leftarrow W_{f,c} - \\eta G_{f,c}`` — an update. Its right-hand
  side is checked the same way (an equation may not use its own left-hand
  variable, so the check runs on a renamed left-hand side).
- ``x_{n,l} \\rightarrow \\text{orbit.csv}`` — record: append the tensor to a
  CSV file each time the statement runs.
- ``R_{p}`` after ``R_{r} \\leftarrow ...`` — the same values along an axis
  named ``p``: a variable written under other indices than it was declared
  with has its axes renamed by position (no Kronecker delta needed).
- ``i,j,k,l \\in \\mathrm{space}`` — the indices i, j, k, l are of one kind
  (they run over the same axis). A rename may only map an index to another
  of its kind: with ``X_{s,f}`` declared, ``X_{s,c}`` is an error unless the
  document says ``f`` and ``c`` are of one kind — otherwise a typo of ``f``
  would silently become a new axis ``c`` (and pass whenever the extents agree).
  ``--implicit-renames`` restores the old behaviour, renaming by position
  without the check.
- ``\\delta_{p,k}`` — the Kronecker delta, when the document does not define
  ``\\delta`` itself: 1 where the two indices are equal, 0 elsewhere. It takes
  the traces a rename cannot write (``\\sum_{p,k} \\delta_{p,k} R_{k,p}``) and
  needs no identity matrix read from a file.
- ``\\forall n`` — the index ``n`` is independent: no step combines different
  ``n`` (checked). The steps then run once per part of ``n``, each part in its
  own thread (``TENSOR_THREADS``, default: the hardware threads), and the
  records and results are joined in order — the same values as one run.

An iteration's body is the deeper paragraphs after it when the document is
indented (an algorithm in a list); iterations then nest. Inside an iteration
over ``s``, the index ``s`` is fixed: ``a_{s,m}`` binds row ``s`` of ``a`` and
``K_{n,s,l} \\leftarrow ...`` writes slice ``s`` of ``K`` (explicit
Runge–Kutta stages, as a paper writes them).

Any other formula is prose and is ignored. The program prints every scalar it
computes and writes the learned parameters and the tensors defined after the
loop to CSV files.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

GREEK = {
    "alpha", "beta", "gamma", "delta", "epsilon", "varepsilon", "zeta", "eta", "theta", "vartheta",
    "iota", "kappa", "lambda", "mu", "nu", "xi", "pi", "rho", "sigma", "tau", "upsilon", "phi",
    "varphi", "chi", "psi", "omega", "Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma",
    "Phi", "Psi", "Omega", "ell",
}
WRAPPED_NAME = {"mathrm", "mathbf", "text", "operatorname"}
# Operation rules of tensor::tex::ct (kRules): \operatorname{f}( ... ) is a call, not a variable.
RULES = {"abs", "sign", "floor", "ceil", "erf", "K", "E", "pow", "atan2", "hypot", "max", "min", "solve"}


def _is_call(s: str, cmd: str, name: Optional[str], j: int) -> bool:
    if cmd != "operatorname" or name not in RULES:
        return False
    rest = s[j:].lstrip()
    return rest.startswith("(") or rest.startswith("\\left(")
WRAPPED_INDEX = {"mathsf", "mathrm", "text", "name", "mathit"}

INDEPENDENT_RE = re.compile(r"^\\forall\s*([A-Za-z])$")
KIND_RE = re.compile(r"^((?:\\?[A-Za-z]+\s*,\s*)*\\?[A-Za-z]+)\s*\\in(?![A-Za-z])\s*(\S.*)$")
LOOP_RE = re.compile(r"^([A-Za-z])\s*=\s*1\s*,\s*\\(?:ldots|dots|cdots)\s*,\s*(\d+)$")
NUMBER_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")
TEXT_RE = re.compile(r"^\\(?:text|texttt|mathtt)\{(.*)\}$")


class DocumentError(Exception):
    """A problem in the document, reported at its line."""


@dataclass
class Var:
    name: str
    labels: Optional[List[str]]  # None: written without a subscript


@dataclass
class Stmt:
    kind: str  # load | fill | equation | update | loop
    line: int
    body: str
    target: Optional[Var] = None
    rhs: str = ""
    path: str = ""
    value: str = ""
    count: int = 0
    letter: str = ""
    depth: int = 0
    uses: List[str] = field(default_factory=list)


def _group(s: str, i: int) -> Tuple[str, int]:
    """Return the text of the brace group at s[i] == '{' and the index after it."""
    depth, j = 0, i
    while j < len(s):
        if s[j] == "{":
            depth += 1
        elif s[j] == "}":
            depth -= 1
            if depth == 0:
                return s[i + 1 : j], j + 1
        j += 1
    raise DocumentError(f"unbalanced braces in '{s}'")


def _skip_script(s: str, i: int) -> Tuple[str, int]:
    """s[i] is '_' or '^': return the script text and the index after it."""
    i += 1
    while i < len(s) and s[i] == " ":
        i += 1
    if i >= len(s):
        return "", i
    if s[i] == "{":
        return _group(s, i)
    m = re.match(r"\\[A-Za-z]+", s[i:])
    if m:
        return m.group(0), i + len(m.group(0))
    return s[i], i + 1


def _labels(script: str) -> List[str]:
    script = script.strip()
    parts = [p.strip() for p in script.split(",")] if "," in script else None
    if parts is None:
        m = re.fullmatch(r"\\([A-Za-z]+)\{([A-Za-z]+)\}", script)
        if m and m.group(1) in WRAPPED_INDEX:
            return [m.group(2)]
        return [c for c in script if c.isalpha()]
    out = []
    for p in parts:
        m = re.fullmatch(r"\\([A-Za-z]+)\{([A-Za-z]+)\}", p)
        out.append(m.group(2) if m and m.group(1) in WRAPPED_INDEX else p)
    return out


def _base(label: str) -> str:
    """The index name without its height: '^a' -> 'a'."""
    return label[1:] if label.startswith("^") else label


def _ident(label: str) -> str:
    """A label as part of an identifier: '^a' -> 'Ua'."""
    return label.replace("^", "U")


def _read_scripts(s: str, k: int) -> Tuple[Optional[List[str]], int]:
    """Read the sub- and superscripts that follow a name at s[k].

    Scripts may come in any order and be separated by {} (T^{a}{}_{b}). An
    upper index is returned with a leading '^' ('^a'), the label it has in the
    type. Returns (None, k) when no script follows.
    """
    labels: Optional[List[str]] = None
    j = k
    while True:
        q = j
        while q < len(s) and s[q] == " ":
            q += 1
        m = re.match(r"\{\s*\}\s*(?=[_^])", s[q:])
        if m and labels is not None:
            j = q + len(m.group(0))
            continue
        if q < len(s) and s[q] in "_^":
            mark = s[q]
            script, j = _skip_script(s, q)
            labels = (labels or []) + [("^" + lab if mark == "^" else lab) for lab in _labels(script)]
            continue
        break
    return (labels, j) if labels is not None else (None, k)


def _write_scripts(labels: List[str]) -> str:
    """The scripts of a label list: ['^a', 'b', 'c'] -> '^{a}_{b,c}'."""
    out, run, mark = [], [], ""

    def flush():
        if not run:
            return
        names = [n if len(n) == 1 else f"\\mathsf{{{n}}}" for n in run]
        out.append(f"{mark}{{{','.join(names)}}}")

    for lab in labels:
        m = "^" if lab.startswith("^") else "_"
        if m != mark:
            flush()
            run, mark = [], m
        run.append(_base(lab))
    flush()
    return "".join(out)


def scan_vars(expr: str) -> List[Var]:
    """Variables of an expression in order of appearance, with their subscripts."""
    out: List[Var] = []
    i = 0
    s = expr
    while i < len(s):
        c = s[i]
        name = None
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+)", s[i:])
            if not m:
                i += 2
                continue
            cmd = m.group(1)
            i += len(m.group(0))
            if cmd in WRAPPED_NAME:
                j = i
                while j < len(s) and s[j] == " ":
                    j += 1
                if j < len(s) and s[j] == "{":
                    name, i = _group(s, j)
                    if _is_call(s, cmd, name, i):
                        name = None
            elif cmd in GREEK:
                name = cmd
        elif c in "_^":
            _, i = _skip_script(s, i)
            continue
        elif c.isalpha():
            name = c
            i += 1
        else:
            i += 1
            continue
        if name is None:
            continue
        j = i
        while j < len(s) and s[j] == " ":
            j += 1
        labels, j2 = _read_scripts(s, j)
        if labels is not None:
            i = j2
        out.append(Var(name, labels))
    return out


def _target(lhs: str, line: int) -> Var:
    vs = scan_vars(lhs)
    if len(vs) != 1:
        raise DocumentError(f"line {line}: the left-hand side '{lhs.strip()}' must be one variable")
    return vs[0]


def classify(formulas) -> List[Stmt]:
    stmts: List[Stmt] = []
    for f in formulas:
        body = f.body.strip()
        depth = getattr(f, "depth", 0)
        m = INDEPENDENT_RE.match(body)
        if m:
            stmts.append(Stmt("independent", f.line_no, body, letter=m.group(1), depth=depth))
            continue
        m = KIND_RE.match(body)
        if m and "=" not in body and "\\leftarrow" not in body:
            names = [x.strip().lstrip("\\") for x in m.group(1).split(",")]
            stmts.append(Stmt("kind", f.line_no, body, rhs=" ".join(m.group(2).split()), uses=names, depth=depth))
            continue
        m = LOOP_RE.match(body)
        if m:
            stmts.append(Stmt("loop", f.line_no, body, count=int(m.group(2)), letter=m.group(1), depth=depth))
            continue
        w = re.split(r"\\(?:rightarrow|to)(?![A-Za-z])", body, maxsplit=1)
        if len(w) == 2 and TEXT_RE.match(w[1].strip()):
            path = TEXT_RE.match(w[1].strip()).group(1).replace("\\_", "_").strip()
            stmts.append(Stmt("write", f.line_no, body, target=_target(w[0], f.line_no), path=path, depth=depth))
            continue
        if "\\leftarrow" in body:
            lhs, rhs = body.split("\\leftarrow", 1)
            rhs = rhs.strip()
            tgt = _target(lhs, f.line_no)
            t = TEXT_RE.match(rhs)
            if t:
                path = t.group(1).replace("\\_", "_").strip()
                stmts.append(Stmt("load", f.line_no, body, target=tgt, path=path, depth=depth))
            elif NUMBER_RE.match(rhs):
                stmts.append(Stmt("fill", f.line_no, body, target=tgt, value=rhs, depth=depth))
            else:
                uses = [v.name for v in scan_vars(rhs)]
                stmts.append(Stmt("update", f.line_no, body, target=tgt, rhs=rhs, uses=uses, depth=depth))
            continue
        if "=" in body:
            lhs, rhs = body.split("=", 1)
            tgt = _target(lhs, f.line_no)
            uses = [v.name for v in scan_vars(rhs)]
            stmts.append(Stmt("equation", f.line_no, body, target=tgt, rhs=rhs, uses=uses, depth=depth))
    return stmts


def _raw(body: str) -> str:
    for d in ("", "lyx", "tex", "tensor", "raw"):
        if f"){d}\"" not in body:
            return f'R"{d}({body}){d}"'
    raise DocumentError("could not find a safe raw-string delimiter")


def _cid(name: str) -> str:
    return "v_" + name


def _labels_targs(labels: Optional[List[str]]) -> str:
    return "".join(f', "{lab}"' for lab in (labels or []))


def fix_indices(expr: str, fixed: Dict[str, str], where: str) -> Tuple[str, Dict[str, Tuple[str, List[str]]]]:
    """Remove iteration-fixed indices from variable subscripts.

    Inside "for s = 1, ..., S", the index s in a_{s,m} names one value of s,
    not an axis. The rewritten expression has a_{m}; the returned map says
    which variables are sliced, along which label, and their full labels.
    """
    out: List[str] = []
    sliced: Dict[str, Tuple[str, List[str]]] = {}
    i, s = 0, expr
    while i < len(s):
        c = s[i]
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+)", s[i:])
            if not m:
                out.append(s[i : i + 2])
                i += 2
                continue
            cmd = m.group(1)
            j = i + len(m.group(0))
            if cmd in ("sum", "max", "min"):
                k = j
                while k < len(s) and s[k] == " ":
                    k += 1
                if k < len(s) and s[k] == "_":
                    script, k2 = _skip_script(s, k)
                    for lab in _labels(script):
                        if lab in fixed:
                            raise DocumentError(f"{where}: the \\{cmd} runs over '{lab}', which the iteration fixes")
                    out.append(s[i:k2])
                    i = k2
                    continue
            name = None
            if cmd in WRAPPED_NAME:
                k = j
                while k < len(s) and s[k] == " ":
                    k += 1
                if k < len(s) and s[k] == "{":
                    name, j = _group(s, k)
            elif cmd in GREEK:
                name = cmd
            out.append(s[i:j])
            i = j
            if name is None:
                continue
        elif c in "_^":
            script, j = _skip_script(s, i)
            out.append(s[i:j])
            i = j
            continue
        elif c.isalpha():
            name = c
            out.append(c)
            i += 1
        else:
            out.append(c)
            i += 1
            continue
        labels, k2 = _read_scripts(s, i)
        if labels is not None:
            k = i
            hit = [lab for lab in labels if _base(lab) in fixed]
            if hit:
                if len(hit) > 1:
                    raise DocumentError(f"{where}: '{name}' has more than one index fixed by an iteration")
                if name in sliced and sliced[name][0] != hit[0]:
                    raise DocumentError(f"{where}: '{name}' is used both with and without the fixed index")
                sliced[name] = (hit[0], labels)
                rest = [lab for lab in labels if lab != hit[0]]
                out.append(_write_scripts(rest) if rest else "")
            else:
                out.append(s[k:k2])
            i = k2
    return "".join(out), sliced


def _kinds(stmts: List["Stmt"], source: str) -> Dict[str, str]:
    """The kind of each index named in a ``i,j,k \\in K`` statement."""
    kinds: Dict[str, str] = {}
    for s in stmts:
        if s.kind != "kind":
            continue
        for n in s.uses:
            if n in kinds and kinds[n] != s.rhs:
                raise DocumentError(f"{source}:{s.line}: the index '{n}' is already of the kind {kinds[n]}")
            kinds[n] = s.rhs
    return kinds


def rename_uses(expr: str, declared: Dict[str, List[str]], where: str,
                kinds: Optional[Dict[str, str]] = None) -> Tuple[str, Dict[str, Tuple[str, List[str]]]]:
    """Rewrite each use of a variable under other indices than it was declared with.

    A paper that declares R_{r} and then writes R_{p} means the same values
    along an axis named p: the axes are renamed by position. The use becomes a
    variable of its own (bound to the renamed tensor); the returned map gives,
    for each such name, the variable it renames and its new labels.

    With ``kinds`` (the default in a program), each renamed index must be of the
    same kind as the one it replaces (``i,j \\in K`` in the document); without
    it the axes are renamed by position unchecked (``--implicit-renames``).
    """
    out: List[str] = []
    renames: Dict[str, Tuple[str, List[str]]] = {}
    i, s = 0, expr
    while i < len(s):
        c = s[i]
        start = i
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+)", s[i:])
            if not m:
                out.append(s[i : i + 2])
                i += 2
                continue
            cmd = m.group(1)
            j = i + len(m.group(0))
            if cmd in ("sum", "max", "min"):
                k = j
                while k < len(s) and s[k] == " ":
                    k += 1
                if k < len(s) and s[k] == "_":
                    _, k = _skip_script(s, k)
                out.append(s[i:k])
                i = k
                continue
            name = None
            if cmd in WRAPPED_NAME:
                k = j
                while k < len(s) and s[k] == " ":
                    k += 1
                if k < len(s) and s[k] == "{":
                    name, j = _group(s, k)
                    if _is_call(s, cmd, name, j):
                        name = None
            elif cmd in GREEK:
                name = cmd
            i = j
            if name is None:
                out.append(s[start:i])
                continue
        elif c in "_^":
            _, j = _skip_script(s, i)
            out.append(s[i:j])
            i = j
            continue
        elif c.isalpha():
            name = c
            i += 1
        else:
            out.append(c)
            i += 1
            continue
        decl = declared.get(name)
        labels, k2 = _read_scripts(s, i)
        if labels is None or decl is None:
            out.append(s[start:i])
            continue
        if labels == decl:
            out.append(s[start:k2])
        elif sorted(labels) == sorted(decl):
            if kinds is None:
                # --implicit-renames keeps the old reading: matched by name.
                out.append(s[start:k2])
            else:
                # The same indices in another order. Matched by name, this is the
                # variable itself; read as ordinary notation, a transpose. The two
                # readings disagree and nothing would say so, so refuse it.
                raise DocumentError(
                    f"{where}: '{name}' is declared with {_write_scripts(decl)} but written with "
                    f"{_write_scripts(labels)}, the same indices in another order. Indices are matched "
                    f"by name, so this would be '{name}' itself, not its transpose. Write "
                    f"{_write_scripts(decl)}; for a transpose, give the result its own indices "
                    f"(as in B{_write_scripts(labels)}={name}{_write_scripts(decl)})")
        else:
            if len(labels) != len(decl):
                raise DocumentError(
                    f"{where}: '{name}' has {len(decl)} indices ({','.join(decl)}) but is written with "
                    f"{len(labels)} ({','.join(labels)})")
            for d, w in zip(decl, labels):
                if d.startswith("^") != w.startswith("^"):
                    raise DocumentError(
                        f"{where}: '{name}' is declared with {_write_scripts(decl)} but written with "
                        f"{_write_scripts(labels)}: a rename keeps each index's height (raising or "
                        "lowering an index needs the metric)")
                if kinds is not None and _base(d) != _base(w):
                    kd, kw = kinds.get(_base(d)), kinds.get(_base(w))
                    if kd is None or kd != kw:
                        why = (f"'{_base(d)}' is of the kind {kd} and '{_base(w)}' of the kind {kw}" if kd and kw
                               else f"no statement says '{_base(d)}' and '{_base(w)}' are of one kind")
                        raise DocumentError(
                            f"{where}: '{name}' is declared with {_write_scripts(decl)} but written with "
                            f"{_write_scripts(labels)}: {why}. If the axis is meant to be renamed, write "
                            f"'{_base(d)},{_base(w)} \\in <kind>' in the document; otherwise the index is a typo")
            new = f"{name}To{''.join(_ident(lab) for lab in labels)}"
            if new in declared:
                raise DocumentError(f"{where}: cannot rename '{name}': the name '{new}' is taken")
            renames[new] = (name, labels)
            out.append(f"\\mathrm{{{new}}}{_write_scripts(labels)}")
        i = k2
    return "".join(out), renames


DELTA_RE = re.compile(r"\\delta(?![A-Za-z])")


def _rewrite_delta(expr: str, made: Dict[str, Tuple[str, str]], where: str) -> str:
    """Replace each \\delta_{a,b} by a variable of its own (\\mathrm{deltaab}_{a,b})."""
    out: List[str] = []
    i = 0
    for m in DELTA_RE.finditer(expr):
        labs, k2 = _read_scripts(expr, m.end())
        if labs is None or len(labs) != 2 or not all(re.fullmatch(r"\^?[A-Za-z]+", x) for x in labs):
            raise DocumentError(f"{where}: the Kronecker delta \\delta needs two indices, as in \\delta_{{p,k}}")
        a, b = labs
        if _base(a) == _base(b):
            raise DocumentError(f"{where}: \\delta{_write_scripts(labs)} has one index twice; write two indices")
        name = f"delta{_ident(a)}{_ident(b)}"
        if made.get(name, (a, b)) != (a, b):
            raise DocumentError(f"{where}: two Kronecker deltas would share the name '{name}'")
        made[name] = (a, b)
        out.append(expr[i : m.start()])
        out.append(f"\\mathrm{{{name}}}{_write_scripts(labs)}")
        i = k2
    out.append(expr[i:])
    return "".join(out)


def _builtin_deltas(stmts: List[Stmt], source: str) -> Dict[str, Tuple[str, str]]:
    """Give \\delta_{a,b} its meaning when the document does not define \\delta.

    Each delta in an equation or update becomes a variable of its own, which the
    program makes as an identity matrix (tex::program::eye) before its first use.
    """
    if any(s.target is not None and s.target.name == "delta" for s in stmts):
        return {}
    made: Dict[str, Tuple[str, str]] = {}
    for s in stmts:
        if s.kind not in ("equation", "update"):
            continue
        where = f"{source}:{s.line}"
        s.body = _rewrite_delta(s.body, made, where)
        s.rhs = _rewrite_delta(s.rhs, made, where)
        s.uses = [v.name for v in scan_vars(s.rhs)]
    return made


def _structure(stmts: List[Stmt], start: int, end: int) -> list:
    """Nest statements: a loop's body is the deeper paragraphs that follow it
    (an indented algorithm), or, in a flat document, the statements up to the
    last update after it."""
    nodes: list = []
    k = start
    while k < end:
        s = stmts[k]
        if s.kind != "loop":
            nodes.append(("stmt", s))
            k += 1
            continue
        if k + 1 < end and stmts[k + 1].depth > s.depth:
            j = k + 1
            while j < end and stmts[j].depth > s.depth:
                j += 1
        else:
            updates = [u for u in range(k + 1, end) if stmts[u].kind in ("update", "write")]
            j = (updates[-1] + 1) if updates else end
        nodes.append(("loop", s, _structure(stmts, k + 1, j)))
        k = j
    return nodes


def _independent(stmts: List[Stmt], source: str) -> Optional[Tuple[str, int]]:
    """The index declared independent by "\\forall n", checked: no step may
    combine different rows of it. Then the steps can run on parts of the index
    (in threads) and the parts joined, with the same result as one run."""
    decl = [s for s in stmts if s.kind == "independent"]
    if not decl:
        return None
    if len(decl) > 1:
        raise DocumentError(f"{source}:{decl[1].line}: only one index can be declared independent")
    d = decl[0]
    n = d.letter
    first = next((k for k, s in enumerate(stmts) if s.kind == "loop"), len(stmts))
    if stmts.index(d) > first or d.depth:
        raise DocumentError(f"{source}:{d.line}: declare the independent index before the iteration")
    for s in stmts:
        if s.kind == "loop" and s.letter == n:
            raise DocumentError(f"{source}:{s.line}: '{n}' is declared independent, so it cannot be iterated")
    carries = {s.target.name for s in stmts if s.target and n in map(_base, s.target.labels or [])}
    for s in stmts:
        if s.kind not in ("equation", "update") or n in map(_base, s.target.labels or []):
            continue
        mixed = sorted({u for u in s.uses if u in carries})
        if mixed:
            raise DocumentError(
                f"{source}:{s.line}: '{s.target.name}' has no index {n} but uses {', '.join(mixed)}, which "
                f"has: this step combines different {n}, so {n} is not independent")
    return n, d.line


def emit_program(formulas, source: str, implicit_renames: bool = False) -> str:
    """Emit a C++ program that runs the document (see the module docstring)."""
    stmts = classify(formulas)
    kinds = None if implicit_renames else _kinds(stmts, source)
    stmts = [s for s in stmts if s.kind != "kind"]
    deltas = _builtin_deltas(stmts, source)
    split = _independent(stmts, source)
    stmts = [s for s in stmts if s.kind != "independent"]
    tree = _structure(stmts, 0, len(stmts))
    pre: List[str] = []  # data, read once before the parts (independent index)

    decls: List[str] = []
    reports: List[str] = []
    defined: Dict[str, str] = {}  # name -> "plain" | "optional"
    labels: Dict[str, List[str]] = {}

    def where(s: Stmt) -> str:
        return f"{source}:{s.line}"

    def ref(name: str) -> str:
        return f"*{_cid(name)}" if defined[name] == "optional" else _cid(name)

    def fixed_axis(s: Stmt, u: str, lab: str, written: List[str]) -> Tuple[str, List[str]]:
        """The declared axis that a fixed index occupies (by position) and the other axes."""
        full = labels.get(u) or []
        if len(written) != len(full):
            raise DocumentError(f"{where(s)}: '{u}' is written with {len(written)} indices but has {len(full)} axes")
        pos = written.index(lab)
        return full[pos], [x for k, x in enumerate(full) if k != pos]

    def binds(s: Stmt, uses: List[str], sliced, fixed: Dict[str, str], skip: Optional[str],
              renames: Optional[Dict[str, Tuple[str, List[str]]]] = None) -> str:
        renames = renames or {}
        seen: List[str] = []
        for u in uses:
            if u != skip and u not in seen:
                seen.append(u)
        parts = []
        for u in seen:
            if u in renames:
                old, new_labels = renames[u]
                if u in sliced:
                    raise DocumentError(f"{where(s)}: '{old}' is renamed and sliced by an iteration in one use")
                parts.append(f'bind<"{u}">(tp::relabel<double{_labels_targs(new_labels)}>(ext, {ref(old)}, '
                             f'"{where(s)}"))')
                continue
            if u not in defined:
                raise DocumentError(
                    f"{where(s)}: '{u}' is used before anything gives it a value "
                    "(no data, initial value or equation above defines it)")
            if u in sliced:
                lab, written = sliced[u]
                axis, rest = fixed_axis(s, u, lab, written)
                parts.append(f'bind<"{u}">(tp::slice<double{_labels_targs(rest)}>({ref(u)}, "{axis}", '
                             f'{fixed[_base(lab)]}, "{where(s)}"))')
            else:
                parts.append(f'bind<"{u}">({ref(u)})')
        return ", ".join(parts)

    def delta_uses(node) -> List[Tuple[str, Stmt]]:
        if node[0] == "loop":
            return [d for n in node[2] for d in delta_uses(n)]
        return [(u, node[1]) for u in node[1].uses if u in deltas]

    def make_deltas(node, pad: str) -> List[str]:
        """Make the Kronecker deltas the node uses that do not exist yet."""
        code: List[str] = []
        for u, s in delta_uses(node):
            if u in defined:
                continue
            if u in labels:
                raise DocumentError(f"{where(s)}: the name '{u}' of a Kronecker delta is taken")
            a, b = deltas[u]
            if split and split[0] in (_base(a), _base(b)):
                raise DocumentError(f"{where(s)}: \\delta_{{{a},{b}}} uses the independent index {split[0]}")
            line = [f'#line {s.line} "{source}"']
            if split:
                pre.extend(line + [f'    auto {_cid(u)} = tp::eye<double, "{a}", "{b}">(ext_all, "{where(s)}");'])
            else:
                code.extend(line + [f'{pad}auto {_cid(u)} = tp::eye<double, "{a}", "{b}">(ext, "{where(s)}");'])
            defined[u] = "plain"
            labels[u] = [a, b]
        return code

    def emit(nodes, level: int, fixed: Dict[str, str]) -> List[str]:
        pad = "    " * level
        code: List[str] = []
        for node in nodes:
            if level == top:
                code += make_deltas(node, pad)
            if node[0] == "loop":
                s, body = node[1], node[2]
                if s.letter in fixed:
                    raise DocumentError(f"{where(s)}: '{s.letter}' is already the index of an enclosing iteration")
                cv = f"i_{s.letter}"
                code.append(f'#line {s.line} "{source}"')
                code.append(f"{pad}for (std::size_t {cv} = 0; {cv} < {s.count}; ++{cv}) {{")
                code += emit(body, level + 1, {**fixed, s.letter: cv})
                code.append(f"{pad}}}")
                if level == top:
                    guard = "if (part.first()) " if split else ""
                    code.append(f'{pad}{guard}std::printf("iterations: {s.count}\\n");')
                continue
            s = node[1]
            name = s.target.name
            code.append(f'#line {s.line} "{source}"')
            if s.kind in ("load", "fill"):
                if fixed:
                    raise DocumentError(f"{where(s)}: data and initial values go before the iteration")
                targs = _labels_targs(s.target.labels)
                if s.kind == "load" and split:
                    pre.append(f'#line {s.line} "{source}"')
                    pre.append(f'    auto {_cid(name)}_all = tp::load_csv<double{targs}>(ext_all, "{s.path}", '
                               f'"{where(s)}");')
                    code.append(f"{pad}auto {_cid(name)} = part.take({_cid(name)}_all);")
                elif s.kind == "load":
                    code.append(f'{pad}auto {_cid(name)} = tp::load_csv<double{targs}>(ext, "{s.path}", "{where(s)}");')
                else:
                    code.append(f'{pad}auto {_cid(name)} = tp::fill<double{targs}>(ext, {s.value}, "{where(s)}");')
                defined[name] = "plain"
                labels[name] = list(s.target.labels or [])
            elif s.kind == "write":
                if name not in defined:
                    raise DocumentError(f"{where(s)}: '{name}' is written before it has a value")
                code.append(f'{pad}rec.write("{s.path}", {ref(name)}, "{where(s)}");')
            elif s.kind == "equation":
                if any(_base(lab) in fixed for lab in (s.target.labels or [])):
                    raise DocumentError(f"{where(s)}: to fill one slice of '{name}', write it with \\leftarrow")
                lhs_txt, rhs_txt = s.body.split("=", 1)
                rhs_txt, ren = rename_uses(rhs_txt, labels, where(s), kinds)
                body, sliced = fix_indices(f"{lhs_txt}={rhs_txt}", fixed, where(s))
                lit = _raw(body)
                b = binds(s, [v.name for v in scan_vars(rhs_txt)], sliced, fixed, name, ren)
                if name not in defined:
                    decls.append(f'#line {s.line} "{source}"')
                    decls.append(f"    std::optional<tensor::tex::ct::detail::result_t<double, {lit}>> {_cid(name)};")
                    defined[name] = "optional"
                    labels[name] = list(s.target.labels or [])
                if defined[name] == "optional":
                    code.append(f"{pad}{_cid(name)} = {lit}_tex({b});")
                else:
                    code.append(f"{pad}{_cid(name)} = decltype({_cid(name)})::from_dynamic({lit}_tex({b}).to_dynamic());")
                if name not in reports:
                    reports.append(name)
            elif s.kind == "update":
                if name not in defined:
                    raise DocumentError(f"{where(s)}: '{name}' is updated before it has a value")
                sub = list(s.target.labels or [])
                hit = [lab for lab in sub if _base(lab) in fixed]
                rest = [lab for lab in sub if _base(lab) not in fixed]
                rhs_txt, ren = rename_uses(s.rhs, labels, where(s), kinds)
                rhs, sliced = fix_indices(rhs_txt, fixed, where(s))
                lhs = f"\\mathrm{{{name}next}}" + (_write_scripts(rest) if rest else "")
                lit = _raw(f"{lhs}={rhs}")
                b = binds(s, [v.name for v in scan_vars(rhs_txt)], sliced, fixed, None, ren)
                if hit:
                    axis, _ = fixed_axis(s, name, hit[0], sub)
                    code.append(f'{pad}tp::assign_slice({ref(name)}, "{axis}", {fixed[_base(hit[0])]}, {lit}_tex({b}), '
                                f'"{where(s)}");')
                else:
                    ty = (f"std::remove_reference_t<decltype(*{_cid(name)})>" if defined[name] == "optional"
                          else f"decltype({_cid(name)})")
                    code.append(f"{pad}{_cid(name)} = {ty}::from_dynamic({lit}_tex({b}).to_dynamic());")
                if name not in reports:
                    reports.append(name)
        return code

    top = 2 if split else 1
    code = emit(tree, top, {})
    out = [
        f"// Generated by lyx_to_tex.py --program from {source}.",
        "// Equations are _tex literals checked by the compiler; conditions become",
        "// tensor::tex::program calls. Run it from the document's directory.",
        "#include <tensor/tex/program.hpp>",
        "#include <tensor/tex/static.hpp>",
        "",
        "#include <cstddef>",
        "#include <cstdio>",
        "#include <exception>",
        "#include <filesystem>",
        "#include <optional>",
        "#include <string>",
        "#include <type_traits>",
        "",
        "using namespace tensor::tex::ct::literals;",
        "using tensor::tex::ct::bind;",
        "namespace tp = tensor::tex::program;",
        "",
        "int main(int argc, char** argv) try {",
        '    std::string const out = argc > 1 ? argv[1] : "results";',
        "    std::filesystem::create_directories(out);",
    ]
    if split:
        letter, line = split
        out += ["    tp::Extents ext_all;", *pre,
                f'#line {line} "{source}"',
                f'    tp::Split split(ext_all, "{letter}", "{source}:{line}");',
                "    split.run([&](tp::Part& part) {",
                "        tp::Extents& ext = part.ext;",
                "        tp::Recorder& rec = part.rec;",
                "        (void)ext;",
                "        (void)rec;",
                *["    " + d for d in decls], *code]
        out += [f'        part.keep("{name}", {ref(name)});' for name in reports]
        out += ["    });", "    split.finish(out);"]
    else:
        out += ["    tp::Extents ext;", "    tp::Recorder rec;", *decls, *code]
        out += [f'    tp::report("{name}", {ref(name)}, out);' for name in reports]
    out += [
        "    return 0;",
        "} catch (std::exception const& e) {",
        '    std::fprintf(stderr, "error: %s\\n", e.what());',
        "    return 1;",
        "}",
    ]
    return "\n".join(out) + "\n"
