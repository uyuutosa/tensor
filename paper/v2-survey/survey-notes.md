# v2 literature survey — working notes (verified 2026-11-29)

All entries below were checked against the URL given. "UNVERIFIED" marks anything not yet checked.

## Lineage A — Einstein / index notation embedded in a host language (compile-time index checks)
- FTensor — Walter Landry, "Implementing a high performance tensor library", Scientific Programming 11(4), 2003. `Index<'i',3>` char template params; compile-time checking of index use; implicit summation over repeated indices. https://wlandry.net/Projects/FTensor/ (journal details UNVERIFIED — check IOS Press / Hindawi DOI)
- TTL / ttl26 — github.com/ldalessa/ttl26, C++26 Einstein-notation expression templates, `ttl::index<"i">` / `"j"_i` string-NTTP indices, repeated ⇒ summed. No paper. https://github.com/ldalessa/ttl26
- Fastor (Poya et al.) — compile-time einsum over index packs. UNVERIFIED citation details.
- TensorOperations.jl `@tensor` — analysis at macro-expansion time; v5.7.0 (2026) rejects index expressions violating Einstein summation rules at macro-expansion time (PR #289). https://zenodo.org/records/21812188 , https://github.com/QuantumKitHub/TensorOperations.jl/releases
- Tullio.jl — einsum macro, range inference, AD. https://github.com/mcabbott/Tullio.jl
- Tensor Comprehensions — Vasilache et al., arXiv 1802.04730 (2018); generalized Einstein notation, index variables implicit, RHS-only indices = reductions, range inference. https://arxiv.org/abs/1802.04730
- TACO — Kjolstad et al., OOPSLA 2017 (UNVERIFIED here; v1 bib has it).
- Albert (index-notation EDSL in Haskell) — Bernardy & Jansson, "Domain-Specific Tensor Languages", JFP 2025, arXiv 2312.02664. https://www.cambridge.org/core/journals/journal-of-functional-programming/article/domainspecific-tensor-languages/19B95794B66C66E117DFCFC7A21E22D5

## Lineage B — Named axes
- Nexus — Tongfei Chen, "Typesafe Abstractions for Tensor Operations", SCALA '17, arXiv 1710.06892. Axis labels as singleton types in HList; incompatible ops fail at COMPILATION. (closest "compile-time named axes" ancestor; sizes not static) https://arxiv.org/abs/1710.06892
- Rush, "Tensor Considered Harmful" (2019 blog, harvardnlp NamedTensor). https://nlp.seas.harvard.edu/NamedTensor
- Chiang, Rush, Barak, "Named Tensor Notation", TMLR 2023 (Jan), arXiv 2102.13196, OpenReview hVT7SHlilx. (v1 bib WRONG: 2 authors / 2024) https://arxiv.org/abs/2102.13196
- einx — Fervers, Bullinger, Bodensteiner, Arens, "It's All Just Vectorization: einx, a Universal Notation for Tensor Operations", ICLR 2026 (oral), arXiv 2607.27987. (v1 bib WRONG author "Flick, Florian") https://arxiv.org/abs/2607.27987
- einops — Rogozhnikov, ICLR 2022 (v1 bib).
- Haliax (Stanford CRFM, powers Levanter) https://pypi.org/project/haliax/ ; Penzai (DeepMind) — v1 bib.
- Sepulveda-Jimenez, "A Typed Named Tensor Notation for Deep Learning", Zenodo preprint 2026-04-28, extends CRB23 with axis sorts. https://zenodo.org/records/19862532
- torchtyping (named dims, runtime via typeguard); jaxtyping (Kidger) — runtime/trace-time shape+dtype checks; static checkers see only array type. https://github.com/patrick-kidger/jaxtyping

## Lineage C — Static shape type systems / analyses
- Remora — Slepak, Shivers, Manolios, "An array-oriented language with static rank polymorphism" (ESOP 2014) https://www.khoury.northeastern.edu/home/jrslepak/typed-j.pdf ; tutorial arXiv 1912.13451.
- Futhark size types — Henriksen & Elsman, "Towards size-dependent types for array programming", ARRAY 2021, doi 10.1145/3460944.3464310; Bailly, Henriksen, Elsman, FHPNC 2023, doi 10.1145/3609024.3609412.
- Dex — Paszke et al., "Getting to the point: index sets and parallelism-preserving autodiff for pointful array programming", PACMPL 5(ICFP) art. 88, 2021, doi 10.1145/3473593 (distinguished paper).
- Hasktorch typed tensors (shape/dtype/device at type level) https://hackage.haskell.org/package/hasktorch-0.2.1.2/docs/Torch-Typed-Tensor.html
- PEP 646 Variadic Generics (Python 3.11), motivated by array shapes. https://peps.python.org/pep-0646/
- GraTen — Hattori, Kobayashi, Sato, "Gradual Tensor Shape Checking", ESOP 2023, LNCS pp.197–224, doi 10.1007/978-3-031-30044-8_8, arXiv 2203.08402.
- Migeed, Reed, Ansel, Palsberg, "Generalizing Shape Analysis with Gradual Types", ECOOP 2024, LIPIcs 313, 29:1–29:28, doi 10.4230/LIPIcs.ECOOP.2024.29.
- Suwa & Igarashi, "Compile-Time Tensor Shape Checking via Staged Shape-Dependent Types", ECOOP 2026, LIPIcs 372, doi 10.4230/LIPIcs.ECOOP.2026.28 (arXiv 2604.23807). FRONTIER. Positional shapes, staging, ocaml-torch examples, no names, no einsum.
- Pythia — Lagouvardos, Dolby, Grech, Antoniadis, Smaragdakis, "Static Analysis of Shape in TensorFlow Programs", ECOOP 2020, LIPIcs 166, 15:1–15:29, doi 10.4230/LIPIcs.ECOOP.2020.15. 11/14 shape bugs.
- PyTea — Jhoo, Kim, Song, Park, Lee, Yi, "A static analyzer for detecting tensor shape errors in DNN training code", ICSE 2022 companion (doi 10.1145/3510454.3528638), arXiv 2112.09037.
- ShapeFlow — dynamic shape interpreter for TensorFlow, arXiv 2011.13452.

## Lineage D — Empirical evidence that shape bugs matter
- Humbatova et al., "Taxonomy of Real Faults in Deep Learning Systems", ICSE 2020, doi 10.1145/3377811.3380395 (Wrong Tensor Shape category).
- Wu et al., "An Empirical Study on Tensor Shape Faults in Deep Learning Systems", arXiv 2106.02887 (SFData, 146 programs) — venue UNVERIFIED.
- Islam et al., ESEC/FSE 2019 bug characteristics — UNVERIFIED details. Zhang et al. ISSTA 2018 TF bugs — UNVERIFIED details.
- Deep-Bench (2025) arXiv 2502.18726 — LLM DL codegen bug taxonomy includes shape mismatch. DeepGroundRepair arXiv 2610.16897 (2026) shape-aware repair of LLM DL programs.

## Lineage E — Math notation as code / C++ compile-time DSLs
- latexify_py (Google) — the REVERSE direction: Python code → LaTeX. https://github.com/google/latexify_py
- Fortress (Sun) — math-notation language. UNVERIFIED citation.
- mp-units / P3045 "Quantities and units library" (candidate C++29) — closest analogue: type-level labels checked by the C++ compiler. https://www.open-std.org/jtc1/sc22/wg21/docs/papers/2026/p3045r9
- P3094 std::basic_fixed_string (string NTTP). https://www.open-std.org/jtc1/sc22/wg21/docs/papers/2025/p3094r6.html
- CTRE (compile-time regex), lexy, CTPG — constexpr parsing precedents. UNVERIFIED citations.

## Delta (after survey)
NOT new (must cite & concede): compile-time index consistency (FTensor 2003, TTL, TensorOperations.jl macro-time), compile-time named axes (Nexus 2017), gradual/staged shape checking (GraTen 2023, Migeed 2024, Suwa–Igarashi 2026), named-tensor semantics (CRB23), shape static analysis (Pythia, PyTea).
Candidate delta: (1) the published LaTeX equation itself is the program — not an operator-overloaded or macro imitation — and round-trips to typeset; (2) named-tensor semantics with EXPLICIT \sum (no implicit Einstein summation, which silently sums accidental repeats — a bug class Einstein-convention checkers accept); (3) the equation is cross-checked against the declared axis labels of the host-language tensors it is bound to (equation ↔ data-structure conformance), which Einstein libraries cannot do because their indices are per-expression placeholders, not tensor-declared axes; (4) in a mainstream compiler, no macro system or external tool; (5) gradual fallback to runtime with the same checks.
Framing: paper↔code fidelity — "the equation in the paper is the type of the code". Motivated by shape errors being the dominant DL fault class, incl. LLM-generated code.
Evaluation: mutation analysis over a corpus of published equations (CRB23 examples etc.): fraction of index mutants rejected at compile time vs Einstein-convention rules vs runtime einsum/named libs; equivalent mutants must be accepted (false positives); compile-time cost; runtime overhead.
