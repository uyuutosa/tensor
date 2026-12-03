# harness — operations on executable documents, with JSON answers

`sch.py` is a command-line harness over the LyX documents that
`lyx-export/lyx_to_tex.py --program` runs. It gives a program — a script, or a
language model calling tools — the operations it needs to inspect, change,
check, run and verify a document. Every answer is one JSON object, not
compiler text.

Status: first version (2026-12-03); repair tasks added 2026-12-04. It is the base for comparing how well
language models repair scientific documents with and without index-checked
equations; that comparison is not built yet (see *Not yet*), but its task set is.

## Run the commands

From the repository root (needs Python 3.10+ and `g++` with C++20):

```bash
python3 harness/sch.py structure lyx-export/fixtures/program/rename_kinds.lyx
python3 harness/sch.py check     lyx-export/fixtures/program/rename_kinds.lyx
python3 harness/sch.py edit      lyx-export/fixtures/program/rename_kinds.lyx \
        --id f10 --body 'Y_{s,c}=\sum_{f}X_{s,c}W_{f,c}' --out /tmp/typo.lyx
python3 harness/sch.py run       lyx-export/fixtures/program/rename_kinds.lyx > /tmp/run.json
python3 harness/sch.py verify    /tmp/run.json harness/oracles/rename_kinds.json
```

`/tmp/typo.lyx` reads its data files from its own directory, so copy
`rename_x.csv` and `rename_w.csv` next to it before running it.

| Command | Answer |
| --- | --- |
| `structure DOC` | the statements (data, initial values, iterations, equations, updates, records, index kinds) with a stable id per formula (`f1`, `f2`, … in document order), their targets, labels and uses |
| `check DOC` | translate and compile (`-fsyntax-only`); `ok` and a list of diagnostics |
| `edit DOC --id fN --body LATEX --out NEW` | a copy of the document with formula `fN` replaced; the inset keeps its layout, so the other formulas keep their lines |
| `run DOC [--timeout S] [--out DIR]` | build at `-O2` and run in a scratch copy of the document's directory (the original is not touched); printed scalars, result files and their statistics (`n`, `min`, `max`, `max_abs`), build and run seconds |
| `verify RUN.json ORACLE.json` | compare a run with an oracle; `passed` and one entry per check |

`--implicit-renames` (on `check` and `run`) uses the old, unchecked rename by
position.

## Read a diagnostic

```json
{"stage": "translate", "code": "RENAME_KIND", "rule": "document", "line": 118, "id": "f10",
 "formula": "Y_{s,c}=\\sum_{f}X_{s,c}W_{f,c}", "names": ["X", "f", "c"],
 "message": "'X' is declared with _{s,f} but written with _{s,c}: no statement says ..."}
```

- `stage`: `translate` (a property of the document), `compile` (the equation's
  index check), `build`, or `run`.
- `code`: for the compiler, the diagnostic class (`lhs_rhs_index_mismatch`, …);
  for the translator and the run, a short code (`RENAME_KIND`, `INDEX_COUNT`,
  `UNDEFINED`, `EXTENT_MISMATCH`, `TIMEOUT`, …).
- `rule`: the check of the equation paper (`C1`–`C9`) a compiler diagnostic
  implements, or `document` / `run time` / `budget`.
- `id`, `line`, `formula`: where. `names`: the offending names, in the order the
  diagnostic gives them (for `lhs_rhs_index_mismatch`: missing, then extra).

A diagnostic says what was rejected. It does not say what the fix is: the
expected labels of a binding error are those of the data, which may themselves
be the thing to change.

## Write an oracle

An oracle is written before any candidate is run and is not given to the
candidate to edit.

```json
{"name": "rename_kinds", "doc": "lyx-export/fixtures/program/rename_kinds.lyx",
 "source": "computed by hand ...",
 "scalars": {"u": {"value": 49, "atol": 1e-9}},
 "files": {"Trace.csv": {"max_abs_le": 1e-8}, "Largest.csv": {"min_ge": 1e-5}}}
```

`scalars` compares printed scalars within `atol + rtol·|value|`; `files` bounds a
statistic of a result file (`<stat>_le` or `<stat>_ge`), or compares a small
file (at most 256 numbers; `run` reports their values) point by point with
`values` and `atol`/`rtol`. `oracles/` holds one per fixture and two for the
case studies (iris; the Ricci tensor with charge, compared with the exact
Reissner–Nordström components); all eight pass with the current code. `source`
says where the expected value comes from.

An oracle that checks too little passes wrong documents. The repair tasks below
found two such oracles, and both were strengthened (2026-12-04):

- The oscillator's `c = cos 1` cannot tell which way the oscillator turns,
  since cos is even. The oracle now also checks that the second coordinate
  reaches −sin 1.
- The Ricci tensor's trace and square did not change when the product of
  Christoffel symbols had the wrong sign, although the components changed
  tenfold: that term is built from a null vector. The oracle now compares all
  128 components with the exact solution.

## Make and grade repair tasks

`tasks.py` builds repair tasks from the documents that pass their oracles. A
task is a base document with one formula replaced by a wrong one; the task set
is [`tasks/tasks.json`](tasks/tasks.json).

```bash
python3 harness/tasks.py list
python3 harness/tasks.py make softmax-sign --out /tmp/task      # the broken document, its data, TASK.md
python3 harness/tasks.py grade softmax-sign /tmp/task/softmax_regression.lyx
python3 harness/tasks.py probe --out harness/tasks/results/probe.json
```

`make` writes the broken document, the data files it reads and a statement of
what the document is meant to compute; it writes neither the oracle nor the
right formula. `grade` runs a candidate, verifies it with the task's oracle and
lists the formulas that differ from the base document (`restores_base` is true
when none do). `probe` records, for every task, what catches the error.

### What catches each error

The set has 25 tasks on 7 documents. `probe` on 2026-12-04
([`tasks/results/probe.json`](tasks/results/probe.json)):

| Caught by | Tasks | Kinds of error |
| --- | --- | --- |
| the translator, before compiling | 8 | the declared indices in another order (4), an index of another kind (3), an index of the wrong height (1) |
| the compiler (`-fsyntax-only`) | 3 | an index missing on one side (C3, 2), a subscript that does not match the variable (C6, 1) |
| the oracle only | 14 | signs (6), numerals and loop counts (4), a dropped factor or term (2), a dropped or misplaced sum (2) |
| nothing | 0 | |

All eleven errors caught before running were reported at the formula that
holds them. With the old unchecked renames (`--implicit-renames`), the four
uses of an index of another kind or height compile two that then fail at run
time, one that runs and fails the oracle, and one that does not compile; the
four uses in another order run and pass the oracle, because the old reading
matched them by name and computed the base document's result.

A sum over the wrong index can pass the type: `\sum_{n}\exp z_{n,c}` in the
denominator of a softmax over classes is well-formed, and only the oracle
finds it.

### Not repair tasks

`tasks.json` also lists, under `excluded`, an edit that changes no result: in
the Ricci document the derivative of the contracted Christoffel symbol is below
5e-11 (det g = −1 in Kerr–Schild coordinates), so its sign cannot be seen in any
result.

The four `order` tasks were first excluded for the same reason. With `A_{l,j}`
declared, the translator read `A_{j,l}` as `A` itself (matched by name), so each
computed what its base document computes, while a reader would see a transpose.
Since 2026-12-04 the translator refuses such a use (`RENAME_ORDER`), and they
are tasks: the program and a reader no longer disagree without a message.

## Not yet

- **Isolation.** `run` uses a scratch copy and a timeout, but the program runs as
  the calling user, with network access. Run untrusted candidates in a container
  or a VM.
- **The comparison.** The baseline conditions (named-axis Python with the same
  oracles) and the model loop are the next steps. The harness reports compile
  and run seconds; token counts belong to the loop.
- **Errors in where a statement sits.** A statement inside the wrong loop is a
  likely error, but `edit` replaces a formula's text and cannot move it; no task
  covers it yet.
- **Oracles for the other case studies** need their check scripts
  (`paper/v3/cases/*/check.py`) wrapped as oracles.

## Check the harness

The CI step "Drive a document through the harness" in
`.github/workflows/lyx-export-ci.yml` runs every command on the rename fixture:
a typo and a forgotten sum come back as `RENAME_KIND` and `C3` at `f10`, the
document passes its oracle, and the typo run with the old renames fails it.
