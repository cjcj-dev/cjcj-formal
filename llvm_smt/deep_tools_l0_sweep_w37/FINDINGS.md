# Wave 37 source findings

All paths are relative to `TOOLS_ROOT`. Each ID below names a concrete Z3 SAT witness in `counterexamples.json`, regenerated in memory by `run.py`. These queries use the original source paths and are separate from the 265 mutation tests. They establish local counterexamples under the stated inputs or internal states. No Cangjie executable was run. In particular, direct constructor calls and synthetic AST states do not establish that a CLI accepts those inputs.

## HLE

| Source and symbol | Concrete Z3 SAT counterexample | Recommended fix |
|---|---|---|
| `packages/hle/src/tool/type_parser.cj:80` `Scanner.nextToken` | `scanner_identifier` — input `A`, rune 65, position 0, size 1. After increment the identifier condition reads `s[1]`. | Test `pos < s.size` before the full continuation predicate. |
| `packages/hle/src/tool/type_parser.cj:87` `Scanner.nextToken` | `scanner_number` — input `7`, rune 55, position 0, size 1, next digit probe at 1. | Short-circuit the digit test at EOF. |
| `packages/hle/src/tool/type_parser.cj:93` `Scanner.nextToken` | `scanner_quote` — lone opening quote, rune 34, position 0, size 1, closing-quote probe at 1. | Bound the scan and report an unterminated string before consuming the close. |
| `packages/hle/src/tool/type_parser.cj:81` `Scanner.nextToken` | `scanner_bytes` — in `"é" A)` the identifier starts at rune 4 and UTF-8 byte 5. Slicing the original string from byte 4 yields a space (32). The scanner stores runes at line 46. | Construct the identifier from `s[start..pos]` or maintain byte offsets separately. |
| `packages/hle/src/tool/type_parser.cj:85` `Scanner.nextToken` | `scanner_decimal` — input `9223372036854775808)` reaches prefix 922337203685477580 and digit 8. The update yields 9223372036854775808, exceeding signed Int64 by one. | Reject a prefix greater than `(Int64.Max - digit) / 10` before multiplying. |
| `packages/hle/src/tool/type_parser.cj:168` `TypeParser.parseTypeRef` | `qualified_lookahead` — for `(ref A . B . C)`, after B, stored tag 1 (identifier) differs from peeked tag 2 (dot). The second dot never enters the loop. | Assign `tok = scanner.peek()` after appending each segment. |
| `packages/hle/src/tool/type_conversion.cj:148`, `packages/hle/src/tool/type_conversion.cj:149` `genTo` and `packages/hle/src/tool/type_conversion.cj:443` `fromJSValue` | `to_map_arity`, `from_map_arity` — a one-argument `HashMap<T>` has arity 1 and both directions require index 1. A bare map also reaches the first unwrap via line 246. | Validate presence and two arguments before generating either conversion. |
| `packages/hle/src/tool/type_conversion.cj:158`, `packages/hle/src/tool/type_conversion.cj:161` `genTo` and `packages/hle/src/tool/type_conversion.cj:458` `fromJSValue` | `callback_absent` — bare `Callback` or `AsyncCallback` dispatches from line 246 without the optional array. `callback_empty` — directly constructing the two-field Callback reference with array length 0 makes index 0 invalid. | Validate callback arity before unwrapping or indexing, and emit a translation diagnostic. |
| `packages/hle/src/tool/common.cj:833` `TypeType.generate` and `packages/hle/src/tool/type_conversion.cj:101` `toCJType` | `alias_void` — one number plus one void gives alias count 1 and printer count 2. The alias bypasses enum generation, then prints the unsupported `JSValue` fallback at line 109. | Share one union projection and specify whether void belongs with null and undefined. |

## CJPM

| Source and symbol | Concrete Z3 SAT counterexample | Recommended fix |
|---|---|---|
| `packages/cjpm/src/toml/parser.cj:507` `Parser.addContext` | `empty_array_context` — `a = []` followed by `[a.b]` selects an empty array as the prefix. Size 0 produces last index −1. The array operator at `packages/cjpm/src/toml/toml_value.cj:245` throws a TomlException on a miss. | Require a nonempty array of tables before descending and report the conflicting key at its source position. |
| `packages/cjpm/src/toml/parser.cj:562` `Parser.setValue` | `empty_array_value` — when an implicit dotted prefix reuses an empty array, as in `a = []` then `a.b = 1`, context descent computes 0 − 1 = −1. | Apply the same checked table lookup on the value-writing path. |
| `packages/cjpm/src/toml/parser.cj:523` `Parser.addContext` | `static_table_append` — `a = []` then `[[a]]` has existing table-array flag false, size 0. The TomlArray arm appends an object and size becomes 1. | Distinguish a literal array from a declared array of tables before appending. |
| `packages/cjpm/src/toml/parser.cj:335` `Parser.valueFloat` | `float_diagnostic` — `1.2.3` has two periods, both followed by digits, so the period check succeeds. If Float64 conversion throws, the catch reports “Invalid integer” and calls the error a range failure. | Label the error as a float conversion failure and distinguish malformed syntax from overflow. |
| `packages/cjpm/src/toml/lexer.cj:215` `Lexer.errorf` | `toml_line_zero` — a bare key `a` ending at EOF reaches `LexStateMachine.lexKeyEnd` at `packages/cjpm/src/toml/lex_state.cj:345`. Physical line 1 becomes reported line 0 at byte 0. | Decrement only after a consumed newline, or preserve the offending token's recorded position. |
| `packages/cjpm/src/config/workspace.cj:59` `CommonInfo.replaceTargetInfo` | `workspace_retry` — initially false, merge fails at line 73. First return false, replacement flag true, retry on the same object returns true through line 56 without merging. | Commit the flag after successful merge. Stage mutations to shared maps if retries must be atomic. |
| `packages/cjpm/src/config/dep_version.cj:127` `RequireVersion.init` | `require_tab` — leading byte 9 in `\t[1.0.0,2.0.0]` is whitespace admitted by the requirement pattern at `packages/cjpm/src/config/verify.cj:29`. Only byte 32 is removed. The first part enters the single-version branch at line 133. | Normalize the exact whitespace class accepted by the grammar before testing delimiters. |
| `packages/cjpm/src/config/dep_version.cj:37` `SingleVersion.init` | `short_version`, `extra_version` — calling the constructor directly with `1.2` indexes component 2 of 2. With `1.2.3.4` it reads only 3 of 4. Standard version validation at `packages/cjpm/src/config/verify.cj:195` restricts the grammar. | Require exactly three components at the constructor boundary or accept a validated representation. |
| `packages/cjpm/src/config/dep_version.cj:154` `RequireVersion.init` | `unpaired_range` — direct input `[1.0.0` has one part, index 0 and attempted access 1. `empty_upper` — if the upper part is empty, its suffix starts at −1. The constructor assumes the upstream regex check at `packages/cjpm/src/config/verify.cj:225`. | Check for a second part and closing delimiter before indexing or slicing. |

## CJLint

| Source and symbol | Concrete Z3 SAT counterexample | Recommended fix |
|---|---|---|
| `packages/cjlint/src/LockRules.cj:43` `checkTryLocks` | `lint_same_line` — two distinct try nodes in file 1 on line 7 at columns 3 and 40 both have key `1:7`. Line 44 skips the second subtree. | Key by node identity or include a complete source offset. |
| `packages/cjlint/src/LockRules.cj:57`, `packages/cjlint/src/LockRules.cj:78` `checkTryLocks` | `lint_lock_depth` — two acquisitions of the same reentrant mutex and one finally release leave outstanding depth 1. The Boolean record is released and line 88 skips the diagnostic. | Count outstanding acquisitions per identity and merge counts conservatively at control-flow joins. |
| `packages/cjlint/src/LockRules.cj:166` `ThreadSafetyCheck.blockSafe` | `lint_checked_retry` — for an unlocked single call with unsafe callee, line 167 adds it to checked before line 170 returns false. A repeated visit with the same checker skips it, so the single-call block can return true. | Keep active recursion separate from completed results, remove active entries on every exit and cache failure as well as success. |

## Other packages

No additional source discrepancy was established by the selected checks in cjfmt, lsp, cjcompat, cjcov, cjhead, cjprof, or cjtrace-recover. The last three had no residual bodies. Passing results apply only to the stated models.
