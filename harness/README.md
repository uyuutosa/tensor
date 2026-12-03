# harness — operations on executable documents, with JSON answers

`sch.py` is a command-line harness over the LyX documents that
`lyx-export/lyx_to_tex.py --program` runs. It gives a program — a script, or a
language model calling tools — the operations it needs to inspect, change,
check, run and verify a document. Every answer is one JSON object, not
compiler text.

Status: first version (2026-12-03). It is the base for comparing how well
language models repair scientific documents with and without index-checked
equations; that comparison is not built yet (see *Not yet*).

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
statistic of a result file (`<stat>_le` or `<stat>_ge`). `oracles/` holds one
per fixture and two for the case studies (iris; the Ricci tensor with charge,
whose trace must vanish while its components do not); all eight pass with the
current code. `source` says where the expected value comes from.

## Not yet

- **Isolation.** `run` uses a scratch copy and a timeout, but the program runs as
  the calling user, with network access. Run untrusted candidates in a container
  or a VM.
- **The comparison.** The task set (documents with injected errors), the baseline
  conditions (named-axis Python with the same oracles) and the model loop are the
  next steps. The harness reports compile and run seconds; token counts belong
  to the loop.
- **Oracles for the other case studies** need their check scripts
  (`paper/v3/cases/*/check.py`) wrapped as oracles.

## Check the harness

The CI step "Drive a document through the harness" in
`.github/workflows/lyx-export-ci.yml` runs every command on the rename fixture:
a typo and a forgotten sum come back as `RENAME_KIND` and `C3` at `f10`, the
document passes its oracle, and the typo run with the old renames fails it.
