# Wave 34 source findings

These are **18 SAT witnesses on the original source**, grouped by behavior. Run `python3 discrepancies.py` to print the assignments in [witnesses.json](witnesses.json). The normal runner checks them separately from its 175 negative controls. The witnesses establish local behavior under the stated inputs. They do not establish that every input can be produced by a well-formed Cangjie program.

## Semantic analysis

### 1. A nominal parent can re-enable extensions

- `packages/sema/src/TypeManager.cj:4501` — `TypeManager.collectNominalSuperTys`
- `packages/sema/src/TypeManager.cj:4515` — `TypeManager.hasNominalSuperTy`

Both functions discard `withExtended` at lines 4495 and 4509. Their recursive calls inherit the default `true` from `ReadAllSuperTys` at line 1850 and `HasSuperTy` at line 1892.

**Z3 SAT** in both paths. Let C inherit B and let B implement I only through an extension. Set `enabled=false, edge=true, extension=true`. The recursive queries observe I (`observed=true`), although a nominal-only closure excludes I. This matters to the nominal baseline at `packages/sema/src/TypeCheckExtend.cj:411` in `CheckExtendOrphanRule`. Whether the intended switch excludes ancestor extensions too should be made explicit.

**Fix.** Pass `withExtended: withExtended` to both recursive calls if the switch governs the whole closure. Test cold and cached reads of the same three declarations.

### 2. Nested receiver substitutions differ between extension queries

`packages/sema/src/TypeManager.cj:4547` in `TypeManager.getAllExtendInterfaceTyHelper` descends through the receiver shape. At `packages/sema/src/TypeManager.cj:4584`, `TypeManager.HasExtendInterfaceTyHelper` binds only an argument that directly casts to `GenericsTy`. The two paths apply their maps at lines 4555 and 4594.

**Z3 SAT** for `nested_extend`. Take an applicable unconstrained extension of `Box<List<T>>` implementing `I<T>` and the actual receiver `Box<List<Int64>>`. With `T=1, Int64=2, sameShape=true, direct=false`, collection produces argument 2 and the membership helper retains argument 1. This demonstrates a difference before subsequent subtype checks. It does not predict all downstream diagnostics.

**Fix.** Share the recursive receiver mapping with the validation path at `TypeManager.CheckGenericDeclInstantiation`, line 2332. Test membership against enumeration on nested receivers.

### 3. Argument-name checks rely on separate arity validation

- `packages/sema/src/TypeCheckCall.cj:314` — `CheckArgsWithParamName`
- `packages/sema/src/TypeCheckCall.cj:3780` — `CheckArgsWithParamNameWithSig`

**Z3 SAT** for each helper in isolation. A fixed non-C signature has one required positional parameter. Two positional arguments mark slot 0 and skip slot 1. All required slots are covered and the helpers return true. The fixed-arity checks in `CheckCandidate` at lines 3811–3826 and 3838 protect the ordinary path. This is a caller precondition, not evidence that the compiler accepts this call.

**Fix.** Document the precondition or explicitly reject excess positional arguments in the fixed-arity branch, preserving variadic handling.

## Macro processing

The checkout declares `cjcj::macro_pkg` in `packages/macro/src/`.

### 4. Synthetic argument positions can overlap

`packages/macro/src/MacroEvaluation.cj:300` — `refreshTokensPos`. The foreign-token branch writes the token but leaves `lastColumn` unchanged. The current-file branch at line 298 advances it.

**Z3 SAT** for `foreign_token_overlap`. Start at column 10 with two consecutive non-current tokens of length 2. Line 291 initializes column 13. Both tokens occupy `[13,15)`. The copy passed to the parser at line 454 can therefore contain coincident spans.

**Fix.** Advance the cursor after each synthetic token using its computed end and the intended spacing rule.

### 5. The first argument token must be single-line

`packages/macro/src/MacroEvaluation.cj:291` — `refreshTokensPos` calls `inputTokens[0].Length()` before classifying the token. `packages/lex/src/Token.cj:72` in `Token.Length` asserts equal begin and end lines.

**Z3 SAT** for `multiline_first_token`. One token beginning on line 1 and ending on line 2 passes the nonempty guard but violates the assertion. This requires a multiline token at the front of the argument vector.

**Fix.** Derive the cursor from the actual end position or process multiline tokens before calling the single-line helper.

### 6. Re-evaluation loses lexical width

`packages/macro/src/MacroEvaluation.cj:670` — `refreshNewTokensPosition` saves only begins. `MacroEvaluation.CreateChildMacroCall` at `packages/macro/src/MacroEvaluation.cj:1174` restores the end using the value byte count. Compare `GetTokenLenth` at `packages/macro/src/MacroCommon.cj:92`.

**Z3 SAT** for `quoted_restore`. A quoted string with one payload byte and start column 5 originally ends at 8. Restoration ends it at 6. The restored vector is local to this path, so the witness alone does not show a downstream error.

**Fix.** Save and restore both endpoints, or eliminate the restore if the temporary copy is discarded.

### 7. Position maps collapse distinct coordinates

- `packages/macro/src/MacroProcess.cj:231` and `:235` — `RefreshNewTokensPos` uses `Hash64()` as the identity for first-writer detection.
- `packages/macro/src/MacroProcess.cj:288` and `:289` — `RefreshTokensPosMap` uses `Hash32()` as the current-file map key.
- `packages/basic/src/Position.cj:215` and `:219` — `Position.Hash64` and `Position.Hash32` combine overlapping fields.

**Z3 SAT** for `origin_key_32` and `origin_key_64`. File 1, line 1, column 196609 and file 1, line 2, column 1 produce the same 32-bit key 131073 and the same 64-bit key 4295098369. Both positions fit the normal packed coordinate domain. The maps cannot disambiguate these positions by key alone.

**Fix.** Use a key with equality over the full file, line and column, or compare full coordinates inside each bucket.

### 8. Escape matching assumes a single file

`packages/macro/src/MacroEvaluation.cj:70` — `isEscapedAt`. The equality used here ignores file identity, as defined by `Position.==` at `packages/basic/src/Position.cj:94–98`.

**Z3 SAT** for `escape_file_identity`. The escaped position (file 1, line 7, column 4) matches the probe (file 2, line 7, column 4). A mixed-origin vector is required for this to matter.

**Fix.** Enforce one file per escape vector or compare via `CompareFileLineCol`.

### 9. Token counts, payload lengths and delimiter counts can exceed wire widths

`TokenSerialization.GetTokensBytes` at `packages/macro/src/TokenSerialization.cj:115`, `:119` and `:133` narrows three fields without the explicit range checks used by `appendPosition`.

| Z3 SAT field | Input | Wire width | Low bits |
|---|---:|---:|---:|
| `tokens.size` | 4294967296 | 32 | 0 |
| `valueBytes.size` | 4294967296 | 32 | 0 |
| `token.delimiterNum` | 65536 | 16 | 0 |

The witness proves that the wire field cannot represent the input. A checked conversion may reject it before any bytes are written. The total-size check in `GetTokensBytesWithHead` occurs after serialization.

**Fix.** Check each field against its encoded width before conversion and return a serialization diagnostic for an out-of-domain value.

### 10. Embedded NUL changes the payload length

`packages/macro/src/TokenSerialization.cj:76–78` — `readNativeString`. The corresponding list path is `readString` at `packages/macro/src/TokenSerialization.cj:97–99`. The writer at lines 118–122 emits raw bytes.

**Z3 SAT** in both decoders. A one-byte payload containing zero becomes two bytes, backslash and digit zero. The reconstructed width also uses the resulting value size at lines 163 and 198. This may be intentional source escaping, but byte-for-byte round trips exclude this input.

**Fix.** Preserve raw values through transport and escape only for display, or explicitly define and validate the canonical wire spelling.

### 11. Token readers assume complete records

`packages/macro/src/TokenSerialization.cj:145` — `TokenSerialization.GetTokensFromBytes` excludes only an empty list before `readUInt32` at lines 37–42. Lines 148–158 rely on complete fields and payloads. The native counterpart `TokenSerialization.GetTokensFromNativeBuffer` at lines 174–192 has a non-null check and relies on the caller for the buffer extent.

**Z3 SAT** for `short_count` and `short_record`. A list of length 1 is nonempty but the count needs 4 bytes. With one ordinary record declaring one payload byte, the initial count, kind and length occupy 10 bytes. The complete encoding requires 25. These are format preconditions. No native buffer was executed.

**Fix.** Supply an explicit extent and validate the remaining length before each field, payload and optional delimiter. Report incomplete input through the decoder's error path.
