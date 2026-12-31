# Wave 36 findings

The suite replayed 332 proofs as UNSAT and 332 negative controls as SAT with zero drift. All 332 anchors matched 111 distinct declarations across 33 files. The suite pins 36 source files in `sources.json`. No anchor failed, was skipped, or had an ambiguous, mismatched, or unresolved symbol.

The nine SAT counterexamples below come from the separate `observe` queries in `witnesses.json`. Each describes a modeled boundary or assumption. Replay does not establish that a compiler invocation can reach every state. Where a model narrows an integer, it keeps the low bits. A checked conversion could instead report an error. Source paths are relative to `CJCJ_ROOT`. The fixes are recommendations only.

## `raw_counter` — Opening delimiter exceeds the counter

`Lexer.ScanMultiLineRawString` at `packages/lex/src/Lexer.cj:2405` · Model at `lexical.py:96`

**Z3 SAT** — `hashes=4294967296`, `maximum=4294967295`

The opening run fits an Int64 byte count but exceeds the UInt32 counter declared on line 2406. The increment on line 2408 would need one more representable value. The delimiter matching proofs assume the count already fits.

**Recommended fix** — Check for `UInt32.Max` before incrementing and diagnose an overlong delimiter at the opening token. Preserve the exact count for all accepted delimiters.

## `position_add` — First-line column exceeds Int64

`Lexer.GetPos` at `packages/lex/src/Lexer.cj:1257` · Model at `lexical.py:192`

**Z3 SAT** — `offset=1`, `base=9223372036854775807`, `mathematical_column=9223372036854775808`

On the first line, the line start is zero. Adding one byte to the maximum custom base column on line 1276 puts the result outside Int64. Subtracting the line start first would still leave this result out of range.

**Recommended fix** — Compute the displacement from the line start first. Check that adding it to the base fits Int64 and report an invalid position if it does not.

## `token_end` — The start fits but the exclusive end does not

`TokenStream.append` at `packages/lex/src/TokenStream.cj:210` · Model at `lexical.py:197`

**Z3 SAT** — `begin=4294967295`, `exclusive_end=4294967296`, `stored=0`

For a one-byte spelling, the UInt32 conversions on lines 224–225 retain the start and lose the high bit of the end. The resulting interval is reversed when `TokenStream.textOf` at `packages/lex/src/TokenStream.cj:306` passes it to `slice` on line 311.

**Recommended fix** — Use source offsets only when the start is nonnegative, fits UInt32, and the length is at most `UInt32.Max - start`. Otherwise use the existing interned spelling path.

## `partial_assign` — Assignment leaves deferred literal results unchanged

`IntLiteral.Assign` at `packages/ast/src/IntLiteral.cj:199` · Model at `lexical.py:275`

**Z3 SAT** — `value=257`, `wrapped_after_assign=0`, `saturated_after_assign=0`

For positive UInt8 overflow, 257 wraps to 1 and saturates to 255. A destination initialized with zero deferred results retains both zeros after the assignments on lines 200–204. The full copy in `IntLiteral.CopyBodyStateFrom` at `packages/ast/src/IntLiteral.cj:207` also transfers the deferred values and `outOfMax`.

**Recommended fix** — Use the full copy wherever callers need deferred overflow results. If partial assignment is intentional, document that contract and require recomputation before consuming those results.

## `function_boundary` — Distinct parameter lists share a mangled suffix

`MangleFuncTypeAnnotation` at `packages/mangle/src/ASTMangler.cj:86` · Model at `mangling.py:124`

**Z3 SAT** — `arity_left=1`, `arity_right=2`, `bytes_left=5063863926503253109`, `bytes_right=5063863926503253109`

Both outer functions return `Unit`. The left takes one callback of type `(Int32, Bool) -> Unit`. The right takes a callback of type `(Int32) -> Unit` followed by a separate `Bool`. Lines 94–97 leave the nested parameter list unterminated. When `ASTManglerImpl.MangleFuncParameters` at `packages/mangle/src/ASTMangler.cj:248` concatenates ordinary parameters, both modeled byte strings read `FFuib$$u` in big-endian order.

**Recommended fix** — Encode the nested parameter count with a delimiter or length-prefix the entire function type. Add this pair as a regression test and version the encoding if existing consumers persist these names.

## `revision_contract` — Reuse assumes inputs stay fixed within a revision

`RevisionQueryEngine.CanReuse` at `packages/incremental_compilation/src/RevisionTable.cj:140` · Model at `incremental.py:218`

**Z3 SAT** — `revision=1`, `before=11`, `after=12`, `can_reuse=True`

The model changes an input after verification in revision 1. `RevisionQueryEngine.SetInput` at `packages/incremental_compilation/src/RevisionTable.cj:94` stamps the change with the same revision on line 101. The equality check on line 142 still permits reuse. This sequence violates the input immutability contract documented on lines 74–76.

**Recommended fix** — Finish input updates before evaluating queries. Enforce that order by rejecting changed inputs after verification starts until the caller begins a new revision.

## `opaque_constant` — An unrecognized tag passes the local check

`CjoVerifier.verifyConstant` at `packages/flatbuffers/src/CjoVerifier.cj:213` · Model at `metadata.py:93`

**Z3 SAT** — `tag=14`, `accepted=True`

Tag 14 matches none of the scalar, table, or string cases on lines 215–220. The default branch on line 221 returns true without a tag-specific payload check. The witness covers this helper only. Other checks can still reject the enclosing record.

**Recommended fix** — List permitted payload-free tags explicitly and reject unsupported tags by default. If the format allows opaque extensions, define how readers validate their extent and skip them.

## `position_width` — A wide coordinate changes sign on round trip

`ASTWriter.PositionBytes` at `packages/modules/src/CjoTypeWriter.cj:385` · Model at `metadata.py:128`

**Z3 SAT** — `input=2147483648`, `decoded=-2147483648`

Lines 405–406 send line and column to `AppendI32` at `packages/modules/src/CjoTypeWriter.cj:470`. Narrowing on line 471 retains the bits `0x80000000`. The signed reads on lines 438–439 of `CjoSignatureMaterializer.LoadFlatPosition` at `packages/modules/src/CjoDeclLoader.cj:432` interpret those bits as the minimum Int32.

**Recommended fix** — Check both coordinates against the signed 32-bit range before serialization and report any unrepresentable position. If wide coordinates must round-trip, version the format and update both writer and reader together.

## `type_capacity` — A new one-based type ID becomes zero

`ASTWriter.SaveType` at `packages/modules/src/CjoTypeWriter.cj:29` · Model at `metadata.py:198`

**Z3 SAT** — `size=4294967295`, `stored=0`

For a new type, the next one-based ID on line 44 is 4294967296. Its low 32 bits equal the zero sentinel returned for initial types on line 31. Using zero in the slot calculation on line 50 would produce index −1.

**Recommended fix** — After existing-ID lookups and before changing the map or vector, reject a new allocation when the current count is at least `UInt32.Max`. Keep zero reserved for the sentinel.
