# tensor

A header-only C++20 library in which an equation written in LaTeX is checked by the compiler and runs as a program: `R"(c_{ik} = \sum_{j} a_{ij} b_{jk})"_tex` does not compile when an index is wrong, and a LyX document with its data, conditions and iterations runs as it is written.

**Status:** research software, version 0.2.0 (not tagged on PyPI). No ABI or API stability. README checked against the code on 2026-12-06.

## Contents

- [See it run](#see-it-run)
- [What it is](#what-it-is)
- [Architecture at a glance](#architecture-at-a-glance)
- [Repository map](#repository-map)
- [Quick start](#quick-start)
- [How we work](#how-we-work)
- [Documentation map](#documentation-map)
- [Current state and open work](#current-state-and-open-work)
- [Cite, get help, licence](#cite-get-help-licence)

## See it run

Narrated recordings of LyX documents checked and run on every save. Click a picture to play it on the project site; all files are also on the [`demo-videos` release](https://github.com/uyuutosa/tensor/releases/tag/demo-videos).

| | | |
| :---: | :---: | :---: |
| [![Equations checked on every save](book/videos/lyx-checked-equations-en.jpg)](https://uyuutosa.github.io/tensor/videos.html#video-checked-equations) | [![A paper that runs: softmax regression](book/videos/lyx-run-iris-en.jpg)](https://uyuutosa.github.io/tensor/videos.html#video-run-iris) | [![Field lines of a torus](book/videos/lyx-torus-field-lines-en-1280.jpg)](https://uyuutosa.github.io/tensor/videos.html#video-torus-field-lines) |
| **Equations checked on every save** — an index typo is rejected at its line (EN / JA, 1:40) | **A paper that runs** — softmax regression on the Iris data (EN / JA, 2:00) | **Field lines of a torus** — Biot–Savart and DOP853 (EN / JA, 2:40) |
| [![The same paper with other coils](book/videos/lyx-torus-devices-en-1280.jpg)](https://uyuutosa.github.io/tensor/videos.html#video-torus-devices) | [![A free-boundary equilibrium](book/videos/lyx-equilibrium-heliotron-1280.jpg)](https://uyuutosa.github.io/tensor/videos.html#video-equilibrium) | [![Christoffel symbols, Ricci tensor, Boozer coordinates](book/videos/lyx-tensor-papers-1280.jpg)](https://uyuutosa.github.io/tensor/videos.html#video-tensor-papers) |
| **The same paper with other coils** — a tokamak and a heliac (EN / JA, 2:40) | **A free-boundary equilibrium** and a heliotron (JA, 4:55) | **Christoffel symbols, the Ricci tensor, Boozer coordinates** (JA, 4:15) |
| [![The stress tensor and a 3-D equilibrium](book/videos/lyx-stress-variational.jpg)](https://uyuutosa.github.io/tensor/videos.html#video-stress-variational) | | |
| **The stress tensor and a 3-D equilibrium** by minimising the energy (JA, 3:20) | | |

## What it is

Tensors in this library carry axis labels (`a_i`, `b_j`) and combine by Einstein-style broadcasting (`a_i + b_j → c_{ij}`). On that base the project asks one question: can the equations of a paper be the program, so that the compiler catches what a reviewer would have to catch by reading?

- **Equations as types (`tensor::tex::ct`).** A LaTeX string is parsed during compilation. A sum over an absent index, a free index missing on one side, a subscript that differs from a bound tensor's labels, or an upper index where a lower one is declared does not compile, and the error names the index. Upper and lower indices of one name are summed without `\sum`. Operation rules (`\max_i`, Iverson brackets, the elliptic integrals `K` and `E`, `solve`, …) are checked the same way.
- **Documents as programs (`lyx-export/lyx_to_tex.py --program`).** A LyX document declares its data (`X ← \text{x.csv}`), initial values, iterations (indented items) and records; the translator writes C++, the compiler checks every equation against the document's declarations, and the program runs. Renaming an axis is allowed only between indices declared to be of one kind. Eight case-study papers run this way, from softmax regression to a 3-D equilibrium.
- **A harness for models that repair documents (`harness/`).** `sch.py` answers every operation on a document (structure, check, edit, run, verify against an oracle) in JSON. With it, repair tasks compare language models repairing the same computation written as an xarray program and as a checked document, with and without an oracle.
- **The library underneath.** Runtime and compile-time named axes (`DynamicTensor`, `TypedTensor`), tape-based reverse-mode autograd, swappable kernel backends (reference CPU, Eigen, WebGPU through Dawn), and a Python package built with nanobind.

**Not in scope:** production-scale machine learning (distributed training, sharding, operator coverage on par with Eigen, xtensor or libtorch). [ADR-0021](./docs/arc42/09-decisions/0021-strategic-narrowing-to-specialist-reference-positioning.md) records why.

The work is written up in three preprints on Zenodo (see [Cite](#cite-get-help-licence)). The history of the 2026 rewrite, phase by phase, is in [`CHANGELOG.md`](./CHANGELOG.md).

## Architecture at a glance

```
LyX document ──lyx_to_tex.py──► C++ with _tex literals ──g++──► checked program ──► results
                                       │                              ▲
                                       ▼                              │
                        include/tensor/tex   (parser, ct checks, program)
                        include/tensor/core  (named axes, broadcast, contract, backends)
                        include/tensor/autograd

harness/sch.py ── structure / check / edit / run / verify ──► JSON  ◄── harness/loop.py (a model with tools)
```

The core follows a hexagonal layout: the domain (`tensor::core`) is small and readable, and speed comes from adapters behind the `KernelBackend` port. The building blocks are described in [arc42 §5](./docs/arc42/05-building-blocks/) and the decisions in [the ADR index](./docs/arc42/09-decisions/).

## Repository map

| Directory | What it holds |
| --- | --- |
| [`include/tensor/`](./include/tensor/) | The header-only library: `core/` (axes, shapes, tensors, broadcast, contraction, backends), `autograd/`, `tex/` (parser, evaluator, compile-time checks in `static.hpp`, document programs in `program.hpp`) |
| [`lyx-export/`](./lyx-export/README.md) | `lyx_to_tex.py` (LyX to `_tex` C++, `--checked`, `--program`), the LyX plugin, test fixtures |
| [`harness/`](./harness/README.md) | `sch.py`, repair tasks and their grading (`tasks.py`), the xarray baseline, the model loop (`loop.py`) and trial results |
| [`paper/`](./paper/) | Preprint sources: `split/` (the three current papers), `v3/` (with the eight case studies in `v3/cases/`), `v2/` |
| [`bench/`](./bench/) | Mutation analysis of the checks (`eq_mutation/`), coverage and cost of `tex::ct` (`ct_tex/`), the backend benchmark |
| [`tests/`](./tests/) | doctest suites run by `ctest` |
| [`python/`](./python/) | The `tensor-named-axis` Python package (nanobind), its notebooks and tests |
| [`tutorials/`](./tutorials/), [`book/`](./book/) | C++ notebooks (xeus-cpp) and the Jupyter Book published to [the project site](https://uyuutosa.github.io/tensor/) |
| [`docs/`](./docs/INDEX.md) | arc42 architecture, ADRs, detailed design, user manual (Diátaxis), reports, impl plans |
| [`huggingface/space/`](./huggingface/space/) | Source of a Gradio demo (not deployed) |
| [`tools/`](./tools/), [`binder/`](./binder/) | Release and vendoring scripts; Binder environment |
| [`archive/`](./archive/README.md) | The 2016 implementation and retired material |
| [`libs/pentaglyph-docs/`](./libs/pentaglyph-docs/) | The documentation kit, vendored as a git subtree |

## Quick start

### Check and run a LyX document

Needs Python 3.10+ and `g++` 11+ (C++20). Nothing to build: the library is header-only.

```bash
git clone https://github.com/uyuutosa/tensor.git && cd tensor

# Every equation becomes a compile-time checked literal
python3 lyx-export/lyx_to_tex.py lyx-export/fixtures/lyx23_native.lyx --checked --output /tmp/notes.cpp
g++ -std=c++20 -fsyntax-only -Iinclude /tmp/notes.cpp            # compiles: the indices agree

# Run a paper: softmax regression on the Iris data (about 4 s)
bash paper/v3/cases/run.sh paper/v3/cases/iris/iris.lyx /tmp/iris   # prints the loss L and accuracy A
```

Change `b_{j}` to `b_{k}` in the first formula of `lyx23_native.lyx` and the compile fails with `lhs_rhs_index_mismatch` at `lyx23_native.lyx:82`. To check on every save from inside LyX, see [the LyX plugin](./lyx-export/README.md#use-it-as-a-lyx-plugin-recommended).

### Drive a document through the harness

```bash
python3 harness/sch.py structure lyx-export/fixtures/program/rename_kinds.lyx
python3 harness/sch.py check     lyx-export/fixtures/program/rename_kinds.lyx   # {"ok": true, ...}
```

[`harness/README.md`](./harness/README.md) covers `edit`, `run`, `verify`, the repair tasks and how to run trials with a model.

### Build and test the C++ library

Needs CMake 3.25+, [Ninja](https://ninja-build.org), a C++20 compiler (GCC 11+, Clang 13+, MSVC 19.30+) and a full clone of [vcpkg](https://vcpkg.io) with `VCPKG_ROOT` set (a shallow clone cannot read the pinned baseline). The first configure builds the dependencies and takes several minutes.

```bash
cmake --preset=default
cmake --build --preset=default
ctest --preset=default
```

CI builds and tests the `debug-werror` and `release-werror` presets the same way on Linux, macOS and Windows on every push; these three lines were not re-run for this README.

Options: `-DTENSOR_KERNEL_BACKEND=eigen` or `=webgpu` (WebGPU needs `vcpkg install 'dawn[core,vulkan]'` and a Vulkan, Metal or D3D12 driver); `-DTENSOR_BUILD_BENCH=ON` for the backend benchmark.

### Try the Python package

The notebooks in [`python/notebooks/`](./python/notebooks/) open in Colab and install the package from this repository on first run (3–5 minutes while the extension compiles): start with [`00_python-sdk-tour`](https://colab.research.google.com/github/uyuutosa/tensor/blob/main/python/notebooks/00_python-sdk-tour.ipynb). Locally: `pip install git+https://github.com/uyuutosa/tensor.git` (needs a C++20 compiler; not run for this README).

## How we work

1. Branch from `main` (`feature/…`, `fix/…`, `docs/…`); Conventional Commits.
2. Open a pull request against `main`. CI runs the C++ tests on Linux, macOS and Windows, the LyX export and harness checks ([`lyx-export-ci.yml`](./.github/workflows/lyx-export-ci.yml)), the notebooks and the wheel builds.
3. Merge with a merge commit. Each push to `main` redeploys [the project site](https://uyuutosa.github.io/tensor/).

[`CONTRIBUTING.md`](./CONTRIBUTING.md) has the full workflow and the pre-PR checklist; [`CODE_OF_CONDUCT.md`](./CODE_OF_CONDUCT.md) the project norms.

## Documentation map

| If you want to… | Read |
| --- | --- |
| write and run a document | [`lyx-export/README.md`](./lyx-export/README.md) |
| run or extend the repair harness | [`harness/README.md`](./harness/README.md) |
| see what each check guarantees and what it costs | the preprint *The Equation Is the Type* ([`paper/split/type/`](./paper/split/type/)) |
| try the library in C++ or Python | [the C++ tutorial](./docs/user-manual/tutorials/cpp-named-axis-basics.md), [the Python tutorial](./docs/user-manual/tutorials/python-getting-started.md) |
| choose a tensor type or a backend | [named tensor types](./docs/user-manual/how-to/named-tensor-types.md), [`set_backend`](./docs/user-manual/how-to/use-set-backend.md) |
| read the design and the decisions | [`docs/INDEX.md`](./docs/INDEX.md), [the ADR index](./docs/arc42/09-decisions/) |
| know what changed and when | [`CHANGELOG.md`](./CHANGELOG.md) |

## Current state and open work

Works today: the compile-time checks of `tex::ct` with index heights; `--program` with data, iterations, records, checked renames, a built-in Kronecker delta and independent indices run in threads; the eight case-study papers in [`paper/v3/cases/`](./paper/v3/cases/); the harness with 39 repair tasks and 424 graded trials of Claude Haiku 5.5 and Sonnet 5.5 ([results](./harness/README.md#let-a-model-repair-a-task)).

Open:

- **Harness:** Opus on the new tasks, more trials per cell, a task statement that says whether a constant may be fitted to the oracle, and oracles for the remaining case studies ([`harness/README.md` § Not yet](./harness/README.md#not-yet)). `sch.py run` is not isolated: run untrusted candidates in a container.
- **Release:** version 0.2.0 is merged but not tagged; a tag publishes wheels to PyPI and waits on the trusted-publisher setup.
- **Documentation:** the user manual and the tutorials describe the library up to 0.2.0 and do not yet cover `--program` or the harness.
- Risks and technical debt are tracked in [arc42 §11](./docs/arc42/11-risks/).

## Cite, get help, licence

The preprints (Zenodo):

- *The Equation Is the Type: Compile-Time Checking of Named-Tensor Equations Written in LaTeX* — [10.5281/zenodo.24786239](https://doi.org/10.5281/zenodo.24786239)
- *Documents as Programs: Running the Method Section of a Paper with Index-Checked Equations* — [10.5281/zenodo.24786242](https://doi.org/10.5281/zenodo.24786242)
- *Eight Papers That Run: Case Studies of Index-Checked Scientific Documents* — [10.5281/zenodo.24786244](https://doi.org/10.5281/zenodo.24786244)

The combined version 3 is [10.5281/zenodo.24762562](https://doi.org/10.5281/zenodo.24762562). To cite the software, use [`CITATION.cff`](./CITATION.cff).

Questions and bug reports: [GitHub issues](https://github.com/uyuutosa/tensor/issues). Maintainer: uyuutosa.

Licence: MIT ([`LICENSE`](./LICENSE)). The narration of the demo videos is credited on [the video page](./book/videos.md#credits).
