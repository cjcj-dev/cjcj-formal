# Frontend functional findings

Paths below start at the checkout root. These queries check source-level contracts with symbolic inputs. They do not establish how often an end user encounters a particular compiler path. The affected declarations in `inventory.FINDING_SITES` stay in the denominator and are excluded from the passing manifest. No production files were changed.

## Optional callbacks in binary type checking

All locations in this section are in `packages/sema/src/TypeCheckExpr/BinaryExpr.cj`. The public overloads of `SynBinaryExpr` (1409 and 1523) and `ChkBinaryExpr` (1530 and 1559) default the context and callbacks to `None`. A caller can omit them. The failing cases below assume normal completion up to the indicated statement.

| Site | Z3 SAT input and effect | Recommended change |
|---|---|---|
| `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:237` · `SynBinaryOperand` | `synthesizer_some=false`. The Some arm at 234 returns, so only None reaches the unwrap. | Make the callback mandatory or return an invalid type with a diagnostic on None. |
| `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:245` · `ChkBinaryOperand` | `checker_some=false`. After the return at 243, the attempted callback cannot be present. | Require a checker or return false on None. |
| `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:902` · `SynLogicalExpr` | `op=AND, desugarExpr=None, leftExpr=Some, rightExpr=Some, checker=None`. The guard at 1420 allows both operands and 1425 forwards the absent checker. Line 902 unwraps it. Line 908 repeats the operation for the right operand, though the first failure already ends this trace. | Resolve the checker before either operand. Handle an absent checker through the normal invalid-expression path. |
| `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:1512` · `SynBinaryExpr` | `op=PIPELINE, desugarExpr=None, leftExpr=Some, rightExpr=Some, ctx=None`. The flow arm requires a context. | Supply a context at the public boundary or reject the operation before dispatch. |
| `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:937` · `SynFlowExpr` | Same pipeline with `ctx=Some, synthesizer=None`. The wrapper unwraps the absent synthesizer. | Require both dependencies together for flow synthesis. |
| `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:1393` · `CheckBinaryExprCaseBuiltIn` | Three pipeline witnesses for `(ctx, synthesizer, checker)` are `(None, Some, Some)`, `(Some, None, Some)` and `(Some, Some, None)`. A missing dependency fails during argument evaluation before `ChkFlowExpr`. | Destructure all three Options before calling the flow checker. Return a diagnostic failure if any is absent. |

The two helper witnesses follow directly from the early-return CFG. The logical and flow witnesses use source operator predicates and the corresponding unwrap sites. They concern the API defaults. Normal callers that always supply the dependencies avoid these failures.

## Non-ASCII input passes ASCII identifier predicates

`packages/utils/src/Unicode.cj:373` · `IsASCIIIdStart` masks the input with `0xffu32`. `IsASCIIIdContinue` at `packages/utils/src/Unicode.cj:379` reuses that result. `IsCangjieIdentifier` at `packages/utils/src/Unicode.cj:418` and `:422` accepts the ASCII test as sufficient even when Unicode membership fails.

**Z3 SAT** for U+2665 (`♥`, decimal 9829) gives a masked value of 101 (`e`), start true, continuation true, and membership false in both arrays from `packages/utils/src/UnicodeTables.cj`. With successful scalar decoding, the checks admit `♥` and `a♥`. The lexer wrappers at `packages/lex/src/Lexer.cj:139` and `:146` already reject values above 127 before using these helpers.

**Fix** by testing the full scalar against the ASCII ranges or returning false above 127. Retain the XID fallback in the identifier validator and test both examples alongside genuine non-ASCII identifiers.

## Macro source positions lose information

These are mapping defects arising from use of a lossy integer as a complete position key. The witnesses use positive coordinates representable by the production Position type, all with file ID 1.

| Site | Z3 SAT input and effect | Recommended change |
|---|---|---|
| `packages/basic/src/Position.cj:219` · `Position.Hash32`, used at `packages/parse/src/ParseMacro.cj:496` · `Parser.PopulateMacroOriginPositions` | Two argument tokens at (line 1, column 1) and (line 65537, column 1) both produce 65537. After both writes, the first lookup returns line 65537. `DescPositionMap.put` at `packages/basic/src/MacroCallDiagInfo.cj:80` replaces the value. `Node.GetMacroCallNewPos` at `packages/ast/src/Node.cj:624` uses that key. | Use a full coordinate tuple with exact comparison. Retain ordering by line and column for floor queries. |
| `packages/basic/src/Position.cj:223` · `Position.RestorePosFromHash`, used at `packages/basic/src/MacroCallDiagInfo.cj:195` · `MacroCallDiagInfo.MapPos` | For a current-file lower-bound query on (65537, 1), with a matching entry and LSP mode off, the key 65537 decodes as (1, 1). The line comparison rejects even the exact entry. This needs only one stored token. | Compare the stored full line and column. Limit any compact representation to a checked domain with a wide fallback. |
| `packages/basic/src/Position.cj:215` · `Position.Hash64`, used at `packages/macro/src/MacroProcess.cj:231` and `:236` · `RefreshNewTokensPos` | Original (2, 1) and (3, 65537) both produce 4295098369. For non-trivia tokens mapped to columns 10 and 20, `hasPosition64` suppresses the second insertion. A lookup by this key yields 10 instead of 20. `Node.GetMacroCallNewPos` at `packages/ast/src/Node.cj:626` uses the same key. | Include file, full line and full column in origin identity. If retaining the integer as a hash, resolve equal hashes by comparing full coordinates. |

## Scope and unconfirmed checks

No separate confirmed source defect was established in `conditional_compilation`, `flatbuffers`, `frontend`, `frontend_tool`, `incremental_compilation`, `lex`, `mangle`, `meta_transformation`, `modules` or `option`. The `ast` and `parse` sites above participate in the position-mapping defect. The `macro_pkg` files are under `packages/macro`.

During contract selection, 624 index and 29 slice candidates admitted a violating assignment under the limited local facts. Such models may omit caller preconditions, previous assignments, container invariants or loop invariants. These safety obligations remain unproved and are excluded from the positive safety count. A separate proved site may cover the same symbol. Five explicit enum maps did not follow zero-based declaration order. Their full index tables passed independent uniqueness checks. The source uses explicit codes, so a different order alone is insufficient evidence of an error.
