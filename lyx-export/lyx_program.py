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
    "Phi", "Psi", "Omega",
}
WRAPPED_NAME = {"mathrm", "mathbf", "text", "operatorname"}
WRAPPED_INDEX = {"mathsf", "mathrm", "text", "name", "mathit"}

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
        labels = None
        if j < len(s) and s[j] == "_":
            script, i = _skip_script(s, j)
            labels = _labels(script)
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
        m = LOOP_RE.match(body)
        if m:
            stmts.append(Stmt("loop", f.line_no, body, count=int(m.group(2))))
            continue
        if "\\leftarrow" in body:
            lhs, rhs = body.split("\\leftarrow", 1)
            rhs = rhs.strip()
            tgt = _target(lhs, f.line_no)
            t = TEXT_RE.match(rhs)
            if t:
                path = t.group(1).replace("\\_", "_").strip()
                stmts.append(Stmt("load", f.line_no, body, target=tgt, path=path))
            elif NUMBER_RE.match(rhs):
                stmts.append(Stmt("fill", f.line_no, body, target=tgt, value=rhs))
            else:
                uses = [v.name for v in scan_vars(rhs)]
                stmts.append(Stmt("update", f.line_no, body, target=tgt, rhs=rhs, uses=uses))
            continue
        if "=" in body:
            lhs, rhs = body.split("=", 1)
            tgt = _target(lhs, f.line_no)
            uses = [v.name for v in scan_vars(rhs)]
            stmts.append(Stmt("equation", f.line_no, body, target=tgt, rhs=rhs, uses=uses))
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


def emit_program(formulas, source: str) -> str:
    """Emit a C++ program that runs the document (see the module docstring)."""
    stmts = classify(formulas)
    loops = [k for k, s in enumerate(stmts) if s.kind == "loop"]
    if len(loops) > 1:
        raise DocumentError(f"line {stmts[loops[1]].line}: only one iteration (t = 1, …, N) is supported")
    body_range = range(0)
    if loops:
        start = loops[0] + 1
        updates = [k for k in range(start, len(stmts)) if stmts[k].kind == "update"]
        end = (updates[-1] + 1) if updates else len(stmts)
        body_range = range(start, end)

    def where(s: Stmt) -> str:
        return f"{source}:{s.line}"

    decls: List[str] = []
    code: List[str] = []
    reports: List[str] = []
    defined: Dict[str, str] = {}  # name -> "plain" | "optional"
    order: List[str] = []

    def ref(name: str) -> str:
        return f"*{_cid(name)}" if defined[name] == "optional" else _cid(name)

    def binds(s: Stmt) -> str:
        seen: List[str] = []
        for u in s.uses:
            if u == (s.target.name if s.kind == "equation" else None):
                continue
            if u not in seen:
                seen.append(u)
        for u in seen:
            if u not in defined:
                raise DocumentError(
                    f"{where(s)}: '{u}' is used before anything gives it a value "
                    "(no data, initial value or equation above defines it)")
        return ", ".join(f'bind<"{u}">({ref(u)})' for u in seen)

    indent = "    "
    for k, s in enumerate(stmts):
        in_loop = k in body_range
        pad = indent * (2 if in_loop else 1)
        if loops and k == loops[0]:
            code.append(f'#line {s.line} "{source}"')
            code.append(f"{indent}for (int iteration = 1; iteration <= {s.count}; ++iteration) {{")
            continue
        if loops and k == body_range.stop and body_range.stop > body_range.start:
            code.append(f"{indent}}}")
            code.append(f'{indent}std::printf("iterations: {stmts[loops[0]].count}\\n");')
        name = s.target.name
        if s.kind in ("load", "fill"):
            if in_loop:
                raise DocumentError(f"{where(s)}: data and initial values go before the iteration")
            targs = _labels_targs(s.target.labels)
            code.append(f'#line {s.line} "{source}"')
            if s.kind == "load":
                code.append(f'{pad}auto {_cid(name)} = tp::load_csv<double{targs}>(ext, "{s.path}", "{where(s)}");')
            else:
                code.append(f'{pad}auto {_cid(name)} = tp::fill<double{targs}>(ext, {s.value}, "{where(s)}");')
            defined[name] = "plain"
            order.append(name)
        elif s.kind == "equation":
            lit = _raw(s.body)
            b = binds(s)
            if name not in defined:
                decls.append(f'#line {s.line} "{source}"')
                decls.append(f"{indent}std::optional<tensor::tex::ct::detail::result_t<double, {lit}>> {_cid(name)};")
                defined[name] = "optional"
                order.append(name)
            code.append(f'#line {s.line} "{source}"')
            if defined[name] == "optional":
                code.append(f"{pad}{_cid(name)} = {lit}_tex({b});")
            else:
                code.append(f"{pad}{_cid(name)} = decltype({_cid(name)})::from_dynamic({lit}_tex({b}).to_dynamic());")
            if name not in reports:
                reports.append(name)
        elif s.kind == "update":
            if name not in defined:
                raise DocumentError(f"{where(s)}: '{name}' is updated before it has a value")
            sub = s.target.labels
            lhs = f"\\mathrm{{{name}next}}" + (f"_{{{','.join(sub)}}}" if sub else "")
            lit = _raw(f"{lhs}={s.rhs}")
            b = binds(s)
            ty = (f"std::remove_reference_t<decltype(*{_cid(name)})>" if defined[name] == "optional"
                  else f"decltype({_cid(name)})")
            code.append(f'#line {s.line} "{source}"')
            code.append(f"{pad}{_cid(name)} = {ty}::from_dynamic({lit}_tex({b}).to_dynamic());")
            if name not in reports:
                reports.append(name)
    if loops and body_range.stop == len(stmts) and body_range.stop > body_range.start:
        code.append(f"{indent}}}")
        code.append(f'{indent}std::printf("iterations: {stmts[loops[0]].count}\\n");')

    out = [
        f"// Generated by lyx_to_tex.py --program from {source}.",
        "// Equations are _tex literals checked by the compiler; conditions become",
        "// tensor::tex::program calls. Run it from the document's directory.",
        "#include <tensor/tex/program.hpp>",
        "#include <tensor/tex/static.hpp>",
        "",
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
        "    tp::Extents ext;",
        *decls,
        *code,
    ]
    for name in reports:
        out.append(f'    tp::report("{name}", {ref(name)}, out);')
    out += [
        "    return 0;",
        "} catch (std::exception const& e) {",
        '    std::fprintf(stderr, "error: %s\\n", e.what());',
        "    return 1;",
        "}",
    ]
    return "\n".join(out) + "\n"
