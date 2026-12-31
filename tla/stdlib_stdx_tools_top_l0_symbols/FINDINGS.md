# Wave 30 · Symbol & Branch Formal Suite 4

The suite covers **29 distinct report L0 declarations with 2,113 source decision points**. Sorting the three requested sections together gives 26 entries at or above 38 decisions, including the entire tie at the cutoff. All 26 are included. The other three are the deriving resolver, the formatter's argument parser and the lint JSON reader.

| Report repository | Symbols | Decisions | Verified local L2 |
|---|---:|---:|---:|
| cangjie-runtime | 7 | 1,038 | 7 |
| cangjie-stdx | 10 | 568 | 10 |
| cjcj-tools | 12 | 507 | 12 |

The replay produced **90 UNSAT proof queries, 72 rejected controls and 8 SAT source witnesses**. The witnesses fall into six groups below. Four groups have direct source-level consequences. The last two depend on a fallible platform operation or an internal input state. All eight are separate from the intentionally broken controls.

## Reproduce

```sh
export TMPDIR=/root/cj_build/.tmp_work
cd /tmp/wave29_step_abc/stdlib_stdx_tools_top_l0_symbols
python3 run.py
python3 verify.py
```

Python 3 with z3-solver is required. The tested Z3 version was 5.5.0. The runner checks the exact SHA-256 of each target file and the supporting files listed in `dependencies.sha256`. It uses absolute checkout paths under `/root/cj_build`. The model run is read-only. A failed source lock, empty proof domain, unknown solver response, surviving mutant, missing expected witness or failed FSM assertion stops the run.

`verify.py` runs a fresh subprocess and records its actual exit status and output in the suite. It uses the adjacent engine's `extract_symbols`, `resolve`, `build_evidence.paired`, `fingerprint` and `score`. It checks the qualified name, location and decision count against the report, verifies that every declaration has a model-specific UNSAT line and REJECT line, and scores the selected files. All 29 resolve to L1 without evidence. Removing the controls and aggregate summary gives zero paired receipts. Including the replay gives 29 L2 matches.

The existing engine scans two external wave directories. This local check passes the suite's parent through its `wave25` slot, hence the compatibility key `wave25/stdlib_stdx_tools_top_l0_symbols`. The results are in [coverage.txt](coverage.txt), [replay.log](replay.log) and [verification_evidence.txt](verification_evidence.txt). The last file is JSON with a text extension so the engine's suite fingerprint excludes its own receipt. The shared report, engine, shared evidence and production repositories were left unchanged. A default engine run does not discover Wave 30 automatically.

## Source findings and counterexamples

Paths below are relative to the corresponding checkout. Numeric tags in the transcripts are zero-based model arm indices unless identified as wire IDs. All witnesses describe the pinned code under the listed assumptions. No Cangjie or Windows binaries were run.

### F1 · Two visitor arms lose children in stdx

In `src/stdx/syntax/ast_visitor.cj:76`, the first matching type for an `ImportMulti` is `ImportContent`. The specialized arm is at line 78. The subtype is declared at `src/stdx/syntax/package.cj:380`, and its child list is exposed at line 451. The general handler at `src/stdx/syntax/ast_visitor.cj:464` does nothing. The handler at line 475 would walk each child.

The same ordering occurs at `src/stdx/syntax/ast_visitor.cj:86` before the string-literal arm at line 88. See `src/stdx/syntax/expr.cj:2001` for inheritance and line 2092 for string parts. The base handler at `src/stdx/syntax/ast_visitor.cj:529` visits no parts. The specialized handler at lines 537–545 walks literal and interpolation nodes.

| Z3 input with traversal continuing | Selected arm | Children required | Children visited |
|---|---:|---:|---:|
| ImportMulti, tag 38 | ImportContent, 36 | 1 | 0 |
| LitConstStrExpr, tag 48 | LitConstExpr, 46 | 1 | 0 |

`ImportSingle` and `LitConstRuneExpr` are also shadowed, but their handlers have no child walks. Ordering the four specialized cases first restores exact dispatch for all 100 listed classes in the model.

### F2 · Call qualifiers collide in the tools LSP

`packages/lsp/server/src/Completion.cj:52` starts a reverse parenthesis scan. Lines 56–60 count parentheses inside strings, and lines 61–64 discard the call prefix if depth remains nonzero. For the two inputs `f(")").bar` and `g(")").bar` at zero-based ASCII offset 8, the executable scanner model returns `.bar` for both. Z3 chooses callee bytes 102 and 103, quoted byte 41 and residual depth 1. This defeats the differing-token check in `packages/lsp/server/src/main.cj:806`–808 and can allow stale hover data when the other request conditions hold. A token-aware reverse scan would ignore quoted delimiters.

### F3 · The lint argument ordinal always ends in st

`packages/cjlint/src/TaintRules.cj:234` computes a one-based position for a free function. Line 236 hardcodes the English suffix. Z3 finds a qualifying argument with zero-based index 1, position 2 and required suffix code 2 (`nd`). The emitted text contains `2st`. This affects presentation. Using “argument 2” would avoid ordinal rules altogether.

### F4 · Duplicate compaction can be skipped on large collections

`stdlib/libs/std/collection/array_list.cj:3101` enables wrapping arithmetic. At line 3196 the code squares the equal count. For an all-equal span of 3,037,000,502, the scan counts 3,037,000,500 before final placement. The distance is 3,037,000,501. Z3 computes a signed 64-bit square of **−9,223,372,036,709,301,616**. The comparison then skips compaction even though the mathematical square exceeds the distance. This is an arithmetic and performance issue conditional on such an allocation. The model found no violation of sorted-side or permutation properties. The guarded division at `stdlib/libs/std/sort/unstable_sort.cj:388` avoids the overflow. The quotient/remainder proof checks its equivalence to the mathematical threshold for every positive count.

### F5 · Windows rollback failure is ignored

`stdlib/libs/std/fs/native/file_system_win.c:1322` moves the old destination to a sibling backup. If the retry at line 1339 fails, line 1341 discards the restoration result and lines 1345–1346 return the retry error. Z3 admits first move error 5, two directories, successful backup on attempt zero, failed retry and failed restore. The function reports failure with the old destination potentially still at the backup name. The witness assumes independent API failures. It establishes a missing recovery check, without asserting that a particular Windows filesystem produced this trace or that the backup was deleted. A recovery diagnostic could retain both errors and the backup path.

### F6 · Two absent CHIR references serialize to unreadable IDs

The internal setter at `src/stdx/chir/base.cj:49`–56 accepts optional annotation values. The two annotation types are defined at `src/stdx/chir/chir_anno.cj:268` and `src/stdx/chir/chir_anno.cj:477`. The writer emits an annotation with ID 0 for an explicitly stored None. This differs from an annotation omitted from the list.

| Z3 witness | Writer in src/stdx/chir/serialize.cj | Reader in src/stdx/chir/deserialize.cj |
|---|---|---|
| WrappedRawMethod, tag 12, present false, emitted true, ID 0 | 263–267 | 894–895 → 785–786 → 697–698 throws |
| OverrideSrcFuncType, tag 13, present false, emitted true, ID 0 | 269–273 | 897–898 → 342–343 → 249–250 throws |

The writer sites are `src/stdx/chir/serialize.cj:265` and `src/stdx/chir/serialize.cj:271`. The corresponding read sites at `src/stdx/chir/deserialize.cj:894` and `src/stdx/chir/deserialize.cj:897` always resolve these IDs. No production caller storing None was established. Treat this as a conditional round-trip defect in the internal format. Omitting absent references eliminates zero-ID reads in the model. The bodyless-function skip and the separate −1 sentinel for optional indices have different semantics.

## Per-declaration audit

Each row identifies the declaration's first line, the audited decisions and any finding. A dash means no defect was established within the stated model. Full paths, model names and coordinates are also listed in [coverage.txt](coverage.txt).

### stdlib · wt_010_stdlib

| Symbol and file under stdlib/libs/std | Decision model | Finding |
|---|---|---|
| TokenKind.== · ast/token_kind.cj:185 | Extract 168 outer and inner matches. Check both operands, mismatch and unknown fallback against enum identity. | — |
| TokenKind.toString · ast/token_kind.cj:867 | Check the 168 labels, the AT_EXCLAMATION spelling at 921 and invalid fallback at 1037. | — |
| Array.getPartition · collection/array_list.cj:3102 | Median sampling, first equal, two-sided swaps, crossing, placement, square and duplicate compaction. | F4 |
| Array.getPartition · sort/unstable_sort.cj:304 | Comparator overload, same eight phases, guarded zero and quotient threshold. | — |
| Float64.format · convert/formattable.cj:227 | Flag, width, precision, digit overflow, suffix, leftover bytes, slow path, caps, default precision, NaN and sign routes. | — |
| CJ_FS_Rename · fs/native/file_system_win.c:1238 | Allocation and attribute failures, move eligibility, root trimming, prefix capacity, 64 backup attempts, rollback, reparse, tree and readonly cleanup. | F5 |
| constExprType · deriving/resolve/exprs.cj:26 | 33 expression kinds, resource-dependent try type, return and assignment side effects, unknown None. | — |

### stdx · wt_010_perf_stdx

| Symbol and file under src/stdx | Decision model | Finding |
|---|---|---|
| ASTVisitor.visit · syntax/ast_visitor.cj:35 | Comment prewalk, 100 type arms, inheritance precedence, leaf return and exception fallback. | F1 |
| SyntaxNodeImplTranslator.transNonTerminal · syntax/syntax_node_impl_translator.cj:121 | 103 tags including grouped strings and composite types, forwarding node, position and parent, unsupported fallback. | — |
| FlatbufferNodeTranslator.getSyntaxImplKind · syntax/parser_impl.cj:504 | Cross-check 56 operator and modifier wire IDs against stdlib getTokenID over all UInt16 values, including holes. | — |
| Attribute.getNextAttribute · chir/attribute.cj:133 | Complete 46-state walk from AttrBegin to absorbing AttrEnd. | — |
| Attribute.toUInt64 · chir/attribute.cj:184 | Real slots 0–43, sentinel placeholder 0 and invalid 64. | — |
| DporPopDriver.recordWindow · unittest/concurrent/dpor_pop.cj:587 | Integrity, guide matching, both salvage paths, marks prefix, exclusions, scan starts, notable actor cursors, HB, dependence, parsimony, sleep snapshots, blocking, sibling and rescue. | — |
| Attribute.toString · chir/attribute.cj:83 | Stable names including three exceptional spellings and two UNKNOWN sentinels. | — |
| FlatbufferNodeTranslator.transExpr · syntax/parser_impl.cj:3069 | 40 wrapper and handler pairs, offset range, child and interpolation forwarding, unsupported exception. | — |
| SyntaxNodeImplCreator.createFuncDeclImpl · syntax/syntax_node_impl_creator.cj:445 | All six kinds, invalid kind, identifier and generic checks, operator rules, annotation and modifier prefixes, parameter and optional suffix layout. | — |
| CHIRSerializerImpl.serializeBase · chir/serialize.cj:191 | 15 annotation arms, unknown skip, five linkages, four skip kinds, paired vectors, validity, optional references, indices and location offsets. | F6 |

### tools · wt_010_tools

| Symbol and file under packages | Decision model | Finding |
|---|---|---|
| diagnosticLevel · cjlint/src/Reference.cj:125 | 53 mandatory message keys, three family exceptions, remaining and unknown keys default to suggestions. | — |
| CompileTask.copy · cjpm/src/implement/build_parallel.cj:132 | All 46 field selectors against constructor fields, including three nested option clears. | — |
| ImmutableCheck.run · cjlint/src/ImmutableRules.cj:273 | Generic, write and location filters, setters and name stripping, inherited offsets, imports, owners and generic changes. | — |
| createPackageCompileTasks.createForTarget.createForSingleSourceSet · cjpm/src/implement/build_parallel.cj:1504 | Product coercion, plugin ABI, path and name, split compile/link, source stages, producer lookup, monitor suffix, assets and cross flags. | — |
| ExternalFlowCheck.analyze · cjlint/src/TaintRules.cj:146 | Source precedence, propagation, store updates, operand joins, globals, returns, fallback locations, guard cache and argument position. | F3 |
| LEXSTATE.value · cjpm/src/toml/lex_state.cj:57 | 43 codes in declaration order with LEXPARTIALTIME moved to 42. | — |
| qualifiedTokenAt · lsp/server/src/Completion.cj:24 | Byte fallback and boundaries, whitespace, three separators, call depth, unmatched input, chaining and reassembly. | F2 |
| SemanticDocument.collect · lsp/src/Semantics.cj:487 | Invalid and damaged nodes, main desugaring, declarations, annotation hovers, macros, constructors, member/type targets and named arguments. | — |
| ShadowCheck.enter · cjlint/src/ShadowRules.cj:72 | File and static context, function blocks, same-name stacks, source-order deferral, visibility and instance membership. | — |
| RenameTransaction.validatePackages · lsp/server/src/Rename.cj:138 | Dependency ordering and cycles, cancellation, project peers, import order, creation/cleanup, export and local identity, offset mapping, conflicts and graph equality. | — |
| parseArguments · cjfmt/src/Options.cj:28 | Two-byte switches, terminator, deferred invalids, help/version, attached and separate values, directory precedence, region syntax and bounds. | — |
| JsonReader.value · cjlint/src/Json.cj:114 | Depth 128, post-space dispatch, objects and arrays, keys, separators, duplicates, literals and decimal/exponent states. | — |

## Interpretation and limits

- The decision total is the report's static ranking metric. L2 means successful replay of selected formal properties. It gives no runtime branch percentage or proof of every execution.
- Dispatch tables and copy selectors are extracted from pinned source. More complex algorithms use hand-transcribed transitions. The solver checks each proof domain is satisfiable before asking for a violating state. Every REJECT line is a separate SAT query for a broken rule. Expected source witnesses are printed as FIND and never counted as controls.
- Both partition machines use comparator classes below, equal and above the pivot with distinct element identities. Each checks all 29,523 post-pivot arrays of length 2–10 and 32 sampling examples through length 128. The comparator is a consistent total order. Large-input arithmetic is checked separately.
- The scheduling model assumes applied guide entries have logged segments and matching mark/head lengths. It enumerates 1,364 actor sequences of lengths 1–5, uses four symbolic sleep positions and treats HB, adjacency, dependence, parsimony and sleep helper outputs as inputs. It checks the driver's use of these answers.
- The package scheduler enumerates 512 three-package graphs including self-imports. Identity comparison uses four abstract distinct keys. Shadowing uses up to three prior declarations. Lint checks are per transfer or candidate, with upstream analysis results as inputs.
- Float and number machines compare representative byte-class words through lengths five and six against independent grammars. Bounds, arithmetic and state properties use SMT. JSON child reads, string decoding, path checks, semantic compilation, platform APIs and actual floating-point rendering are abstracted. The Windows capacity calculation assumes ordinary representable path lengths.

