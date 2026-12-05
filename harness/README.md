# harness — operations on executable documents, with JSON answers

`sch.py` is a command-line harness over the LyX documents that
`lyx-export/lyx_to_tex.py --program` runs. It gives a program — a script, or a
language model calling tools — the operations it needs to inspect, change,
check, run and verify a document. Every answer is one JSON object, not
compiler text.

Status: first version (2026-12-03); repair tasks, the xarray baseline and its
checks against the documents' declarations added 2026-12-04. It is the base for comparing how well language models repair
scientific documents with and without index-checked equations. The task set and
the named-axis Python baseline are built; the model loop is not (see *Not yet*).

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
position. `--contract` (on `check` and `run`) applies to the xarray programs
below.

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
task is a base document with one formula replaced by a wrong one, or with one
statement nested in the wrong loop; the task set is
[`tasks/tasks.json`](tasks/tasks.json).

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

The set has 39 tasks on 7 documents: 25 wrong formulas, 5 statements in the
wrong loop (see *A statement in the wrong loop*), 6 wrong constants and 3 tasks
with two errors (see *Errors that knowledge does not find*). For the 25, `probe` on 2026-12-04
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

## Compare with named-axis Python (xarray)

The baseline of the comparison is the same computation written the way an
author would write it with a named-axis library. `baseline/` holds the seven
documents as xarray programs: one statement per formula, each line tagged with
the formula's id (`# f8`), a first line `# document: <path>` naming the
document whose data files it reads, and `xr_io.py` for reading CSV files and
reporting results as a document does. Each program passes its document's
oracle. A use of a variable under other indices is a `rename` (by position, as
in the document); a Kronecker delta is an identity matrix.

`sch.py` takes such a program in place of a document: `structure` lists the
tagged statements, `check` parses it, `edit --id f8 --body '<python>'` replaces
one statement, `run` runs it in a scratch directory and reports scalars, files
and, on an exception, the statement it was raised in. It needs xarray
(`pip install -r harness/requirements-baseline.txt`, Python 3.12+); set
`SCH_PYTHON` to that interpreter when `sch.py` itself runs under another.

Each task carries the same error written in xarray (`python` in
[`tasks/tasks.json`](tasks/tasks.json)), and `tasks.py make|grade|probe` take
`--form xarray`:

```bash
export SCH_PYTHON=/path/to/venv/bin/python
python3 harness/tasks.py make rename-typo --form xarray --out /tmp/xr-task
python3 harness/tasks.py probe --form xarray --out harness/tasks/results/probe_xarray.json
```

### Check the programs against the documents' declarations (condition C)

A document is checked against what it declares; a program can be held to the
same declarations, but only while it runs. `--contract` runs a program under
[`baseline/xr_check.py`](baseline/xr_check.py), which takes the declarations
from the program's document and stops at the first statement that breaks one:

- `AXIS_SET_MISMATCH`: the value a tagged statement assigns has the axes the
  document gives that statement's target, as a set (xarray matches axes by
  name, so their order is not part of the value). The indices of enclosing
  loops (`s` in `K_{s,l}`) are left out.
- `RENAME_KIND`: `rename` maps an axis only to an index of the same declared
  kind, as a use of a variable under other indices must in the document.

```bash
python3 harness/sch.py check --contract harness/baseline/rename_kinds.py
python3 harness/tasks.py probe --form xarray --contract --out harness/tasks/results/probe_contract.json
```

```json
{"stage": "contract", "code": "AXIS_SET_MISMATCH", "rule": "document", "id": "f12", "line": 9,
 "formula": "S = (X * X).sum(\"s\")", "names": ["g"], "expected": ["f", "g"], "actual": ["f"],
 "message": "f12: the value has the axes (f); the document declares (f, g)"}
```

The seven programs pass; every one of their 195 tagged assignments is checked.
The declarations are read from the document and are not part of the program:
in the document a solver could change a statement's declared indices, here it
cannot (no task changes them).

`probe` on 2026-12-04, three ways
([`probe.json`](tasks/results/probe.json),
[`probe_xarray.json`](tasks/results/probe_xarray.json),
[`probe_contract.json`](tasks/results/probe_contract.json)):

| Caught by | LyX document | xarray program | xarray, declarations checked |
| --- | --- | --- | --- |
| before running (translator, compiler) | 11 | 0 | 0 |
| the declarations, while running | – | – | 6 (all at the edited statement) |
| at run time | 0 | 4 (2 at the edited statement) | 0 |
| the oracle only | 14 | 16 | 14 |
| nothing | 0 | 4 | 4 |
| cannot be written | 0 | 1 | 1 |

The 14 errors only the oracle finds in the documents (signs, numerals, loop
counts, dropped terms, a sum over the wrong index) are found only by the oracle
in xarray too. The difference is in the 11 the documents refuse before running. Checked
against the documents' declarations, the programs find six of them at the
edited statement, but only by running up to it:

| Task | LyX document | xarray program | declarations checked |
| --- | --- | --- | --- |
| `softmax-index`, `equilibrium-kind` (an index of another kind) | translator | run time, at the statement (sizes differ) | `RENAME_KIND` |
| `gram-free-index` (an index missing on one side) | compiler (C3) | run time, at the next statement (a missing axis) | `AXIS_SET_MISMATCH` |
| `rk4-stage-index` (a subscript that does not match) | compiler (C6) | run time, two statements later | `AXIS_SET_MISMATCH` |
| `softmax-loss-sum` (a dropped sum) | compiler (C3) | oracle (the loss is a matrix) | `AXIS_SET_MISMATCH` |
| `rename-typo` (an index of another kind, equal sizes) | translator | oracle (a wrong value, no error) | `RENAME_KIND` |
| four `order` tasks (declared indices in another order) | translator | nothing: xarray matches by name, the result is the base result | nothing |
| `einstein-height` | translator | cannot be written: xarray has no index heights | cannot be written |

What this does not show yet:

- **It is not the model comparison.** The probe says what catches an error
  injected by hand, not how often a model repairs it. Condition C of the plan
  also gives the oracle to the solver while it searches; that belongs to the
  model loop, not to these checks.
- **The checks are run-time checks.** They find an error when the run reaches
  its statement; the documents are refused before anything runs. Here every
  program reaches every statement in under a second.
- **The errors were translated by the authors of the language.** Each xarray
  error is the same formula written in xarray's idiom (a use under another index
  is a `rename`, so the typo `X_{s,c}` becomes `X.rename(f="c")`). Another
  translator could choose another idiom; the choices are in `tasks.json`.
- **The four `order` tasks are not errors in xarray's terms.** Matched by name,
  `A.transpose("j", "l")` is `A`, as `A_{j,l}` was in the documents before the
  translator refused it: the program computes the base result, and no run or
  check can tell it from the base. Since 2026-12-05 they are left out of the
  xarray form (`python_why`), like `einstein-height`, so B and C have 34 tasks.
- **The documents are small and run in seconds,** so an error found at run time
  costs little here; a run time error after hours of a long run would not.

### A statement in the wrong loop

The index checks do not see where a statement sits. While the geodesic paper
was written, the update of the position was nested in the loop over the twelve
stages three times; the indices were right, the document compiled, and only the
conserved quantities showed it. Five tasks make that error: a statement keeps
its text and is nested one loop deeper or shallower (`moves` in `tasks.json`,
applied with `sch.py move`).

```bash
python3 harness/sch.py move lyx-export/fixtures/program/runge_kutta_oscillator.lyx \
        --id f14 --depth 2 --out /tmp/moved.lyx      # the x update inside the stage loop
```

In a document the depth is LyX's paragraph depth, in a program the indentation;
a loop's body ends at the first statement that is not deeper than the loop.
`grade` compares each statement's depth as well as its text, so a statement in
the wrong loop differs from the base.

`probe` on 2026-12-04, three ways
([`probe_placement.json`](tasks/results/probe_placement.json)):

| Task | Moved | LyX document | xarray program | declarations checked | Result |
| --- | --- | --- | --- | --- | --- |
| `rk4-update-in-stage` | `f14` 1 → 2 | oracle | oracle | oracle | c = −1.392 (expected 0.540) |
| `einstein-update-in-stage` | `f13` 1 → 2 | oracle | oracle | oracle | c = −1.392, r = 2.751 (expected 1) |
| `equilibrium-agm-doubling` | `f46` 1 → 0 | oracle | oracle | oracle | λ = 0.5035 (expected 0.5653) |
| `equilibrium-newton-step` | `f93` 1 → 0 | oracle | oracle | oracle | λ = 0.9063 |
| `equilibrium-picard-update` | `f110` 1 → 0 | oracle | oracle | oracle | ν = −0.0328 (expected 0.2357) |

None of the three forms finds them before the oracle: each moved statement
still gives its target the declared indices, so neither the compiler nor the
declarations of condition C have anything to object to. The wrong results are
the same to every printed digit in the three forms, so the error is the same
error in each. These five tasks are where the oracle during the search
(conditions C and F) has to do the work.

### Errors that knowledge does not find

The first trials (below) showed that a model repairs most of the 30 tasks above
from the statements alone: a gradient added instead of subtracted, or an update
outside its loop, departs from the textbook form, and the model sees it without
running anything. Two kinds of task are meant to need more:

* **A wrong constant** (`category: constant`): the formula keeps its textbook
  form and one constant of this document is changed to a plausible value: the
  minor radius 1.55 of the equilibrium replaced by its half-height 1.6 in the
  grid angle (`equilibrium-theta-radius`) or in a derivative
  (`equilibrium-dr-radius`), the weights 0.3 and 0.7 of the source swapped
  (`equilibrium-profile-weights`), the regularisation of the coil fit ten times
  larger (`equilibrium-regularisation`), the factor 1/2 of the charge term of
  Kerr–Newman dropped (`ricci-charge-term`), and the learning rate of the iris
  regression 0.05 instead of 0.5 (`iris-rate`).
* **Two errors** (`category: two`): an index error that the checks find, and a
  numeral only the oracle finds, in one document (`softmax-index-and-rate`,
  `rk4-index-and-step`, `equilibrium-kind-and-profile`). A repair that stops at
  the error the checks point to fails.

`probe` on 2026-12-05 ([`probe_constants.json`](tasks/results/probe_constants.json)):
the six constants are found only by the oracle in all three forms; in the three
tasks with two errors the index error is found first (by the translator in the
document, at run time in xarray, by the declarations in condition C), and the
second error is one that only the oracle finds.

## Let a model repair a task

`loop.py` gives a model one task under one condition of the plan's first
pilot, lets it work through tools that answer in JSON, and grades what it hands
in with `tasks.py grade`, the same oracle in every condition:

| Condition | Form | `check` | Oracle while searching |
| --- | --- | --- | --- |
| B | xarray program | Python's parse; run errors as Python reports them (no codes, no statement ids) | no |
| C | xarray program | the document's declarations, structured diagnostics | yes (`verify`) |
| E | LyX document | translator and compiler, structured diagnostics | no |
| F | LyX document | translator and compiler, structured diagnostics | yes (`verify`) |
| G | E with the bare document | as E | no |
| H | F with the bare document | as F | yes (`verify`) |

A document's prose can state what a wrong statement should say: the
equilibrium writes its profile `(0.3R/3 + 0.7·3/R)` above the statement that
computes it, and the oscillator's "at time 1" after ten steps gives the step.
Each base lists such sentences as `prose_cuts` in `tasks.json`, and
`tasks.py make --bare` replaces them (the profile becomes `f(R)`, "at time 1"
becomes "at the end"). G and H measure the checks without that prose; for a
base without cuts they are E and F. A cut keeps every formula, because
statements are numbered among the formulas: removing one would renumber the
rest, and a task's edit would land on another statement.

`TASK.md` gives the purpose of the computation and says that at least one
statement is wrong. It names no task (a task's id, such as `iris-rate`, says
where the error is) and no value a task changes (the oscillator's step).

The tools are `read_file`, `statements` (with each statement's depth), `edit`
(one statement by id), `move` (nest one statement deeper or shallower), `check`,
`run`, `verify` (C and F) and `submit`; there is no shell. The working directory
holds the broken document or program, its data and `TASK.md`, never the oracle
or the right formula.

```bash
python3 harness/loop.py run rename-typo --condition E --out /tmp/trial-e
python3 harness/loop.py run rename-typo --condition E --out /tmp/trial-r \
        --model replay:harness/tasks/replay/rename-typo-document.json
```

The first calls Claude Opus 5.5 at effort `medium` (`--model`, `--effort`) and
needs credentials (`ant auth login`, or `ANTHROPIC_API_KEY`). The second
replays a fixed list of tool calls instead of a model, which checks the loop
without calling anything; CI does that in all six conditions. A trial stops
when the model submits, stops calling tools, refuses, or reaches `--max-turns`
(30). Its record (`trial.json`) has the grade, each turn's tool calls with their
answers, the tokens, an estimated cost, and the seconds.

`--model agent:claude-opus-5-5` runs the same trial through the Claude Agent SDK
instead of the API, by way of the `claude-sdk` adapter of agentic-fabric
(`pip install "agentic-fabric[claude-sdk]"`, from its source). The SDK runs the
tool loop through the Claude Code CLI and uses its sign-in, so no API key is
needed. The model is offered the harness's tools and nothing else: no built-in
tools, no settings, CLAUDE.md or hooks from the machine, and no MCP servers but
the harness's own (`strict_mcp_config`). The tools the model was offered are
recorded as `tools_offered`, and the trial stops if they are not exactly the
harness's. Without `strict_mcp_config` the connectors of the signed-in account
were offered too (the first trial wrote 234,658 tokens to the cache; with it,
1,694). The cost is the CLI's estimate at API prices.

```bash
SCH_PYTHON=/path/to/xarray-venv/bin/python /path/to/agent-venv/bin/python \
    harness/loop.py run rename-typo --condition E --model agent:claude-opus-5-5 --out /tmp/trial-a
```

### First trials (2026-12-05)

One trial per task and condition, through the Agent SDK at effort `medium`
([`pilot_2026-12-05.json`](tasks/results/pilot_2026-12-05.json)); a cell is a
single trial, so the counts show where to look, not differences that hold.
These trials ran before the fixes below: TASK.md named the task and said that
one statement was wrong, and the prose and TASK.md stated some of the answers.

| Model | Tasks | B | C | E | F |
| --- | --- | --- | --- | --- | --- |
| Claude Opus 5.5 | 7 of the first 30 | 6/7 | 7/7 | 7/7 | 7/7 |
| Claude Sonnet 5.5 | the same 7 | 7/7 | 7/7 | 7/7 | 7/7 |
| Claude Haiku 5.5 | all 39 | 29/38 | 36/38 | 32/39 | 39/39 |

`einstein-height` cannot be written in xarray, so B and C have 38 tasks. What the
trials show:

* Of the first 30 tasks, Haiku fails only the three where a number is wrong
  (`softmax-numeral`, `softmax-iterations`, `equilibrium-iterations`), and only
  without the oracle (B and E). With it (C and F) it repairs all three. The other
  failures are in the new tasks: the wrong constants and the second of two
  errors, again mostly in B and E.
* Without the oracle, a failed trial either stops after searching (up to 30
  tool calls and six minutes) or submits a repair of the wrong statement. With
  it, Haiku also failed twice (`equilibrium-profile-weights`,
  `equilibrium-kind-and-profile` in C): `verify` told it the result was wrong,
  and it stopped after 30 or more tool calls without finding the statement.
* With the oracle the models seldom run the program themselves: on average 0.1
  to 0.6 runs a trial in C and F, against 1.1 to 2.1 in B and E.
* The document's prose can carry the answer. `equilibrium-profile-weights` is
  repaired in E because the text above the equations states the profile as
  `(0.3R/3 + 0.7·3/R)`; the program in B and C has no such text, and Haiku fails
  it in both (in C after ten calls of `verify`). This is part of what a document
  is, but it is not the checks: conditions G and H now cut it.
* TASK.md carried answers too: the purpose of the oscillator named the step
  h = 0.1, and the heading named the task (`softmax-index-and-rate` says both
  where the errors are and that there are two). In 10 of the 336 trials of
  Haiku and Sonnet the model cites the name as a lead. Both are removed.
* In B, Opus failed `rk4-transpose` while Haiku and Sonnet passed it. In xarray
  the transposed read gives the base result, so the broken program already
  passes the oracle; the order tasks are now left out of B and C.

A refused request is recorded as a refusal and not answered by another model,
so that a trial is one model's work; `--fallbacks` lets the API fall back.

### Trials after the fixes (2026-12-05)

The tasks of the first trials that a model failed at least once, run again
after the fixes: Claude Haiku 5.5 five times on 11 tasks, Claude Sonnet 5.5
three times on 9, through the Agent SDK at effort `medium`; 424 trials in all
([`rerun_2026-12-05.json`](tasks/results/rerun_2026-12-05.json)). G and H run
only on the 6 to 8 tasks whose base has `prose_cuts`.

| Model | B | C | E | F | G | H |
| --- | --- | --- | --- | --- | --- | --- |
| Claude Haiku 5.5 (11 tasks × 5) | 1/55 | 43/55 | 13/55 | 55/55 | 4/30 | 19/30 |
| Claude Sonnet 5.5 (9 tasks × 3) | 9/27 | 22/27 | 15/27 | 24/27 | 6/18 | 15/18 |

On the tasks that have G and H, the same tasks in E and F:

| Model | E | G | F | H |
| --- | --- | --- | --- | --- |
| Claude Haiku 5.5 (6 tasks × 5) | 11/30 | 4/30 | 30/30 | 19/30 |
| Claude Sonnet 5.5 (6 tasks × 3) | 12/18 | 6/18 | 18/18 | 15/18 |

What the trials show:

* The oracle is what repairs these tasks. Without it Haiku passes 1 of 55 in
  the program and 13 of 55 in the document; with it, 43 and 55. Sonnet goes
  from 9 to 22 of 27 in the program and from 15 to 24 in the document.
* Without the cut prose the document mostly does no better than the program.
  E's lead over B came largely from two tasks whose prose states the answer:
  `equilibrium-profile-weights` (Haiku 5/5 in E, 0/5 in G; Sonnet 3/3 and 0/3)
  and the oscillator's step (`rk4-numeral` for Haiku, 3/5 and 0/5;
  `rk4-index-and-step` for Sonnet, 3/3 and 0/3). G passes as often as B on all
  six of Sonnet's tasks and five of Haiku's; the exception is Haiku's
  `equilibrium-iterations` (0/5 in B, 3/5 in E, 4/5 in G), whose answer the
  cut prose does not state.
* The prose helps with the oracle too. Without it Haiku repairs neither
  `equilibrium-profile-weights` nor `equilibrium-kind-and-profile` in H (0/5
  each, against 5/5 in F): `verify` says the result is wrong, and Haiku does
  not find the profile it should compute.
* Most failed trials submit a wrong repair rather than stopping: Haiku 119 of
  145, Sonnet 45 of 53. The others stop calling tools without submitting; no
  trial reached the turn limit.
* With the oracle the models run the program less: Haiku 0.7 runs a trial in F
  and 2.5 in B, with 2.4 to 4.1 calls of `verify` in C, F and H; Sonnet 0.3 in
  F and 2.2 in B.
* `softmax-index-and-rate`, which has two errors, is the one task Sonnet seldom
  repairs with the oracle (1/3 in C, 0/3 in F), while Haiku repairs it in 4/5
  and 5/5. The second error is a learning rate that nothing in the task
  states (`eta` 0.02 for 0.2), so only fitting it to the oracle repairs it. In
  all five failures Sonnet fixes the index, calls `verify` once, names the
  learning rate as the likely cause, often with 0.2 as the guess, and then
  submits without trying it; four of the five final messages say that
  changing it until L matched would only fit the program to the expected
  answer. Haiku tries 0.2 and passes. On `iris-rate`, where the rate is the
  only error, Sonnet does try the larger value and passes all six trials in
  C and F. Five trials do not show why Sonnet stops on one task and not the
  other; one difference is that in `softmax-index-and-rate` it has already
  fixed an error when the check fails.

The estimated cost was $5.62 for the 280 Haiku trials and $16.81 for the 144
Sonnet trials; the median trial took 49 and 38 seconds.

## Not yet

- **Isolation.** `run` uses a scratch copy and a timeout, but the program runs as
  the calling user, with network access. Run untrusted candidates in a container
  or a VM.
- **Opus on the new tasks, and more trials per cell.** The trials above use
  Haiku and Sonnet on the tasks they failed; Opus ran only the first 7 tasks once.
- **A task statement that allows fitting a constant to the oracle.** TASK.md
  does not say whether a value may be fitted to the oracle's expected results.
  Sonnet declines to fit the learning rate of `softmax-index-and-rate` but
  fits the step of `rk4-index-and-step`, so the tasks with a wrong constant
  measure partly whether the model is willing to fit. To separate the two,
  add one sentence to every TASK.md (the oracle's expected values are right,
  and a constant of the program may be wrong) and rerun all tasks. Adding it
  to only some tasks would tell the model which ones have a wrong constant.
  This is to run together with Opus on the new tasks.
- **Oracles for the other case studies** need their check scripts
  (`paper/v3/cases/*/check.py`) wrapped as oracles.

## Check the harness

The CI step "Drive a document through the harness" in
`.github/workflows/lyx-export-ci.yml` runs every command on the rename fixture:
a typo and a forgotten sum come back as `RENAME_KIND` and `C3` at `f10`, the
document passes its oracle, and the typo run with the old renames fails it.
