# CJO serialization, macro expansion, incremental compilation

Audited against cjcj `624869487a` (`/tmp/wt_cjcj_integrated`). Paths below are relative to `packages/`.
The task names `packages/serialize` and `packages/incremental`; neither exists. The code lives in
`modules/src` with `flatbuffers/src`, and in `incremental_compilation/src`.

## What a PASS means

`run_compiler_cjo_macro_meta.py` enumerates hand-transcribed models over small finite domains and compares
them with separately written oracles. It does not run cjcj, and it says nothing beyond those domains.
Each guard has a negative control: removing it from the model must produce a counterexample.
`anchors.json` detects changes to the cited source text, not transcription errors.

    python3 llvm_smt/compiler_cjo_macro_meta/run_compiler_cjo_macro_meta.py
    python3 scripts/check_source_anchors.py --cjcj /tmp/wt_cjcj_integrated --no-siblings

## Invariants that held

| Id | Invariant | Domain | Source |
|---|---|---|---|
| P1.1 | SaveType then LoadType is an isomorphism, generic bound cycles included | all graphs of up to 3 types | modules/src/CjoTypeWriter.cj:29, CjoTypeLoader.cj:188-275 |
| P1.2 | A checked 1-based index stays in its table and hits row `wire-1` | tables of 0-6 rows, edge values to 2^32-1 | modules/src/CjoPackageIndex.cj:48, 175 |
| P1.3 | FullId forms for invalid, local and imported decls are disjoint | 10 decls | modules/src/CjoTypeWriter.cj:232, CjoTypeLoader.cj:160 |
| P1.4 | A buffer the verifier accepts is never read out of bounds | one table and vector, two layouts, corruptions and truncations | flatbuffers/src/CjoVerifier.cj:105-165, FlatBufferRuntime.cj:640 |
| P2.1 | Token codec keeps kind, text, delimiter and End; the escape shift is idempotent | lists of up to 2 single-line, NUL-free tokens | macro/src/TokenSerialization.cj:103-201 |
| P2.2 | Splicing keeps tokens outside call spans, once and in order | up to 5 tokens, all disjoint spans | macro/src/MacroEvaluation.cj:34, 1108 |
| P2.3 | Children settle before parents, calls run once, failure propagates | trees of up to 5 calls; any polling order up to 4 | macro/src/MacroEvaluation.cj:518, 1240 |
| P2.4 | Parent context is the enclosing macro chain; interpolation adds no scope | trees of up to 5 calls | macro/src/MacroEvaluation.cj:141, MacroCallResolve.cj:57 |
| P2.5 | Child messages come only from descendants, same in-process and in the worker | trees of up to 4 calls, outside the F7 cases | macro/src/MacroCall.cj:652, MacroEvalMsgSerializer.cj:333 |
| P2.6, P2.7 | Cache keys are injective; no entry outlives its library version or generation | 2 slots, 3 keys, 6 operations | macro/src/MacroExpansionCache.cj:42, 101-157 |
| P2.8 | Re-evaluation ends if macros do not emit each other in a cycle | all emission graphs of 3 macros | macro/src/MacroEvaluation.cj:106, 1463 |
| P3.1 | Memoized queries equal a fresh evaluation; no-op edits recompute nothing | 1152 programs, 3 revisions | incremental_compilation/src/RevisionTable.cj:94, 164-219 |
| P3.2 | A query cycle is reported exactly when one is reachable | all graphs of 3 queries | incremental_compilation/src/RevisionTable.cj:168 |
| P3.3 | Every decl whose compiled result changes is invalidated | all graphs of 3 decls with API, body and inlined uses | incremental_compilation/src/PollutionAnalyzer.cj:1055, 1130, 1230 |
| P3.4 | A change of version, arguments, specs, aliases, cached CJO or closure output forces rollback | 64 combinations | incremental_compilation/src/IncrementalScopeAnalysis.cj:435, PollutionAnalyzer.cj:412, CompilationCacheSerialization.cj:145 |
| P3.5 | CGU manifest codec round-trips and rejects damaged input | up to 3 CGUs, byte damage and truncation | incremental_compilation/src/CGUObjectCache.cj:300-388 |
| P3.6 | A crash during commit leaves no manifest entry without its object | 2 CGUs, crash after every step | incremental_compilation/src/CGUObjectCache.cj:484-534 |

Model limits worth knowing:

- P1.1 assumes TypeManager interns non-generic types.
- P1.4 leaves out alignment, depth and table-count limits, which only reject more.
- P3.3 leaves out layout, vtable, boxing, extension and instantiation edges. It assumes CHIR inlining implies a body use.
- P3.4 is a truth table for the gate. It does not show that the listed conditions are the only ones needed.
- P3.6 treats the manifest write as atomic.

## [FIND] Source discrepancies

None of these blocks the suite, and none was reproduced with a real cjcj. F1-F8 are reproduced in the model only.

| Id | Discrepancy | Reach | Source |
|---|---|---|---|
| F1 | `unescapeField` is not the inverse of `escapeField`: backslash followed by `n`, `p`, `c`, `s` or `h` decodes to the wrong text | text worker protocol, any such item or name | macro/src/MacroEvalMsgSerializer.cj:35-43 |
| F2 | A list holding one empty string decodes as an empty list | text worker protocol | macro/src/MacroEvalMsgSerializer.cj:112-133 |
| F3 | `GetFormatExprByIndex` checks for 0 but not the upper bound, so it can read a neighbouring word as an expression offset | malformed `.cjo`; stays inside the buffer | modules/src/CjoSignatureMaterializer.cj:363-367 |
| F4 | The re-evaluation loop has no round or depth limit, and no other bound was found in `macro/src`. The model diverges for a macro that emits itself | user code, if nothing outside `macro/src` stops it | macro/src/MacroEvaluation.cj:1463-1469 |
| F5 | A NUL byte in a token becomes the two characters `\0`. End is rebuilt from columns, so a multi-line token would get End on its first line (read, not modelled) | tokens with NUL or line breaks | macro/src/TokenSerialization.cj:64-78, 85-100, 133-166 |
| F6 | Two files with one `filePath` in a single walk share the first result. The uniqueness test uses `fileName` and only gates the parallel path | not shown that a driver can pass duplicate paths | incremental_compilation/src/ASTCacheCalculator.cj:345-353, 456-470; RevisionTable.cj:179-181 |
| F7 | In-process child messages include the asking macro itself and calls without items; worker messages do not | macros nested under the same name, or children without items | macro/src/MacroCall.cj:565-572, 652-667; MacroEvalMsgSerializer.cj:333-341 |
| F8 | `SetTypeTy` loads arguments before caching, so a self-referring non-generic type entry recurses without end | malformed `.cjo`; the writer cannot produce it | modules/src/CjoTypeLoader.cj:263-275 |

Suggested order: F1 and F4 first, since neither needs malformed input; then F7, F2 and F5; then the
malformed-input cases F3 and F8. F6 needs a reachability check before any change.

- F1: decode in one left-to-right pass.
- F4: add a round limit with a diagnostic.
- F3: add the bound that `LoadFlatExprRaw` already has.
