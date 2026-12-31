# Wave 36 developer tools findings

All locations are relative to `TOOLS_ROOT`. The 20 named SAT witnesses below replay with `python3 run.py --witnesses`. They concern **unmodified source**. They are separate from the negative controls. A witness establishes a counterexample to the stated stronger property in the extracted slice. It does not by itself establish reachability through the CLI or a particular editor. No checkout was patched.

## cjpm

### Numeric versions and requirement parsing

The public constructors trust their input. The manifest route checks syntax and component range in `packages/cjpm/src/config/verify.cj:195`, `isValidVersion`. The following are direct constructor cases. They do not show that the manifest route accepts the same inputs.

| Location and symbol | Concrete Z3 SAT counterexample | Recommended fix |
|---|---|---|
| `packages/cjpm/src/config/dep_version.cj:35` · `SingleVersion.init` | `negative_component` · Input `-1.0.0` gives signed components `(-1,0,0)`, below the nominal minimum. | Enforce nonnegative values before constructing a version. |
| `packages/cjpm/src/config/dep_version.cj:36` · `SingleVersion.init` | `short_version` · Input `1` has one field. The minor read uses index 1. | Require exactly three fields before any indexed read. |
| `packages/cjpm/src/config/dep_version.cj:37` · `SingleVersion.init` | `extra_version` · Input `1.2.3.4` has four fields. The last read is index 2, so it decodes like `1.2.3`. | Reject residual fields. |
| `packages/cjpm/src/config/dep_version.cj:154` · `RequireVersion.init` | `missing_upper_field` · Input `[1.0.0` starts a range with index 0 and field count 1. Index 1 is outside the split array. | Check that a second field exists before reading it. |
| `packages/cjpm/src/config/dep_version.cj:154` · `RequireVersion.init` | `missing_upper_sign` · With fields `["[1.0.0",""]`, upper size 0 gives slice start −1. This case assumes an empty field survives splitting. | Validate the closing delimiter before slicing, including empty endpoints. |

**Selection policy.** At `packages/cjpm/src/implement/dep_engine.cj:826`, `DepRecord.getNextAvailable` returns the first unbanned version. Both `DepRecord.init` at line 688 and `DepRecord.combineRecords` at line 792 sort descending. Z3 SAT witness `selection_policy` has versions 0.0.3, 0.0.2 and 0.0.1, no lock, no bans and a sole lower requirement of 0.0.1. The result is 0.0.3. Minimal version selection would pick 0.0.1. Highest-first is intentional here. Document this policy and keep a regression test. If MVS is required, specify the interaction with upper bounds and pins before changing the resolver.

### Graph invariants

- `packages/cjpm/src/util/graph.cj:43` · `DAGBuilder.add`. Z3 SAT `release_self_edge` starts empty, adds ID 0 with incoming [0], and passes the duplicate guard. Line 23 uses the release no-op `assertion` in `packages/cjpm/src/util/errors.cj:58`. Line 33 skips the absent predecessor, while line 43 stores its ID. The incoming relation has a self-edge and the reverse relation lacks it. Reject unknown predecessors before changing roots or adjacency in every build. The acyclicity proof assumes prior membership.
- `packages/cjpm/src/util/graph.cj:101` · `DAG.filterGraph`. Z3 SAT `optional_data` adds ID 0 to an empty graph with `data=None`. The node exists and its data key is absent. Lines 38–40 in `DAGBuilder.add` only store present values. `filterGraph` indexes the map unconditionally. The same assumption occurs at lines 104 and 112 and in `DAG.filterVertices` at lines 121 and 126. Require total data at construction or pass an option to filtering predicates.

### Build cache

The following witnesses refer to `TaskId.fromString` in `packages/cjpm/src/implement/build_parallel.cj`. The reader at line 2509, `IncrementalCache.readCacheFromJson`, has an exception fallback to a clean build. These findings concern decoding itself. No process crash is inferred.

- `packages/cjpm/src/implement/build_parallel.cj:1061` · `TaskId.fromString`. Z3 SAT `task_dir_delimiter` gives directory `src|extra`. `TaskId.toString` at line 1000 emits `read~pkg|src|extra`. Splitting at every vertical bar and taking field 1 produces `src`. The final directory fields at lines 1072, 1081 and 1090 use the same convention. Use a versioned structured encoding or length prefixes. For legacy entries split only up to the final field. This assumes the directory can contain a vertical bar.
- `packages/cjpm/src/implement/build_parallel.cj:1059` · `TaskId.fromString`. Z3 SAT `task_missing_separator` gives `read`, one part and a read at index 1. Validate the tag delimiter first.
- `packages/cjpm/src/implement/build_parallel.cj:1071` · `TaskId.fromString`. Z3 SAT `task_short_compile` gives `compile~pkg|native|true|false`, four fields and a read at index 4.
- `packages/cjpm/src/implement/build_parallel.cj:1080` · `TaskId.fromString`. Z3 SAT `task_short_monitor` gives `monitor~pkg|native|true`, three fields and a read at index 3.
- `packages/cjpm/src/implement/build_parallel.cj:1089` · `TaskId.fromString`. Z3 SAT `task_short_link` gives `link~pkg|native|true|false`, four fields and a read at index 4.

For each short variant, validate its required field count before decoding and discard the malformed entry with a typed error. Preserve the optional final directory in legacy IDs. No additional discrepancy was found in the modeled workspace membership and lock ordering cases.

## cjfmt

- `packages/cjfmt/src/Frontend.cj:379` · `Syntax.sameProgram`. Z3 SAT `ordinary_comment_slot` has equal AST shape, token sequence, comment sequence and directive ranges, with comment slot 0 changing to 1 and acceptance true. For example, compare `/* note */ let x = 1` with `let /* note */ x = 1`. Splitting comments from tokens discards their relative placement. Track the neighboring token indices for comments whose attachment must be stable.
- `packages/cjfmt/src/Frontend.cj:435` · `commentKey`. Z3 SAT `comment_kind_collision` gives the identical key `/**a` for regular `/* *a */` and documentation `/**a*/` comments. The first body starts with a star and the other has a longer opener. Use a separate kind field or a length-delimited tuple.

Both are acceptance-check limitations. The witnesses do not show that the renderer emits either transformation. No further discrepancy was found for the modeled indentation transitions.

## cjlint

- `packages/cjlint/src/Controls.cj:121` · `DiagnosticControls.directives`. Z3 SAT `embedded_directive` gives `// nocjlint-ignore !G.FUN.02`, offset 5 and a recognized rule. The parser searches for the substring and checks only its right boundary. Require an allowed left boundary or a token following comment decoration.
- `packages/cjlint/src/Controls.cj:135` · `DiagnosticControls.directives`. Z3 SAT `multiline_directive` puts `/*` on line 4 and `cjlint-ignore !G.FUN.02 */` on line 5. The single-line directive stores 4 and fails to suppress on 5. If the physical marker line is intended, count preceding line breaks in the comment. Otherwise document opening-line semantics and reject misplaced single-line markers. The modeled region stack still matches the most recent start.

## lsp

- `packages/lsp/protocol/src/Documents.cj:50` · `ProtocolOffset`. Z3 SAT `clamped_positions` maps columns 5 and 6 of `aaaa` to byte 4. Also, line 40 returns EOF for a nonexistent line. Clamping is intentional behavior to account for in the contract. Restrict the bijection to valid boundaries and document normalization for out-of-range inputs.
- `packages/lsp/protocol/src/Documents.cj:86` · `DocumentStore.Change`. Z3 SAT `reversed_clamped_range` changes `aaaa` with start (0,6), end (0,5) and replacement `X`. Both offsets are 4, so the reversed check passes and the result is `aaaaX` of length 5. If input ranges must be ordered before normalization, compare line and column pairs before computing offsets.
- `packages/lsp/server/src/main.cj:676` · `SemanticSnapshot.publishAnalysis`. Z3 SAT `duplicate_plugin_records` supplies two identical local plugin records and one matching frontend mirror. The mirror is removed at line 684, leaving two items. The source specifically handles cross-channel mirrors. For global deduplication, use a per-publication identity including plugin, code, span, severity and message, and merge associated fixes. The witness assumes repeated plugin records reach this method.

## cjdoc

No `cjdoc` implementation or production Markdown renderer exists in the supplied checkout. No source discrepancy can be assessed for this package. LSP's `SemanticSnapshot.query` at `packages/lsp/server/src/main.cj:819` explicitly emits plaintext hover content. The separate label-escaping and link-lookup contracts in `cjdoc_spec.py` have no production anchors.
