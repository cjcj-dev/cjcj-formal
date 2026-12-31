# Wave 35 findings

The 13 SAT queries in [findings.smt2](findings.smt2) compare source paths without mutations. Run `z3 findings.smt2` to print their models in file order. They are excluded from the 518 proof and mutant pairs. Paths below are relative to `CJCJ_ROOT`. These are local translation discrepancies. Reachability from a particular frontend program or toolchain configuration was not tested.

## Wrapping Float64 conversion differs between BCHIR and both code generators

- **Source** — `packages/chir/src/bchir/BCHIRInterpreter.cj:730` in `CastOrRaiseExceptionForFloat` dispatches to `FloatCastWrappingInt` at `packages/chir/src/bchir/BCHIRInterpreter.cj:1613`. It reduces the truncated integer to the destination width at line 1624. `GenerateFloatToIntegerConvExpr` at `packages/codegen/src/TypeCastImpl.cj:841` uses the saturating intrinsic for every non-throwing strategy. `ChirWasmEmitter.emitNumericCast` at `packages/wasmemit/src/ChirToWasm.cj:2297` chooses a trap for throwing or checked conversions and returns the maximum on the other upper-overflow paths at lines 2328–2335.
- **Z3 SAT** — `float_wrapping` sets `binary64 = 128.0` and selects wrapping Int8. BCHIR returns `0x80` (−128). LLVM and direct Wasm both return `0x7f` (127).
- **Recommended fix** — Give WRAPPING a separate lowering consistent with BCHIR. Truncate toward zero, reduce finite values modulo the destination power of two and handle nonfinite values explicitly. Add the same boundary cases to constant evaluation and runtime tests.

## Direct Wasm accepts invalid Rune values

- **Source** — `ChirWasmEmitter.intBitWidth` at `packages/wasmemit/src/ChirToWasm.cj:497` gives Rune the default width zero. `emitNumericCast` at `packages/wasmemit/src/ChirToWasm.cj:2223` skips its integer branch and returns the unchanged i32 in the same-register case at line 2360. `GenerateUnicodeScalarValueCheck` at `packages/codegen/src/TypeCastImpl.cj:934` rejects surrogates. `CastOrRaiseExceptionForInt` at `packages/chir/src/bchir/BCHIRInterpreter.cj:692` enforces the same scalar ranges.
- **Z3 SAT** — `wasm_rune` sets UInt32 `code = 55296` (U+D800). The direct emitter returns 55296. The native rejection predicate is true.
- **Recommended fix** — Validate the original signed or unsigned operand before narrowing it to i32. Reject negatives, U+D800 through U+DFFF and values above U+10FFFF. Apply the guard on equal-register paths too.

## Unsigned negation in direct Wasm

- **Source** — `ChirWasmEmitter.emitExpr` at `packages/wasmemit/src/ChirToWasm.cj:1590` passes `false` for the unsigned-subtraction flag. `emitFinishSmallInt` at `packages/wasmemit/src/ChirToWasm.cj:1805` consequently uses the upper clamp at line 1816. The 64-bit path at `packages/wasmemit/src/ChirToWasm.cj:1567` and line 1571 restricts both special branches to signed operands and falls through to subtraction at line 1579. `OverflowChecker.IsUIntOverflow` at `packages/chir/src/OverflowChecking.cj:61` uses subtraction from zero. `IsUnsignedSubOverflow` at `packages/chir/src/OverflowChecking.cj:275` detects underflow and clamps to zero.
- **Z3 SAT** — `wasm_neg_sat_8`, `wasm_neg_sat_16`, `wasm_neg_sat_32` and `wasm_neg_sat_64` all use unsigned input 1. The emitter returns 255, 65535, 4294967295 and 18446744073709551615 respectively. BCHIR returns zero in all four cases. For `wasm_neg_throw`, UInt64 input 1 returns UInt64.Max without panic while the CHIR overflow flag is true.
- **Recommended fix** — Reuse the unsigned subtraction lowering for `0 - x`, including its underflow direction and the 64-bit nonzero guard. This finding applies when unsigned NEG is present in the input IR.

## Checked payloads have different failure representations

- **Source** — `BCHIRInterpreter.PushIfNotOverflow` at `packages/chir/src/bchir/BCHIRInterpreter.cj:1365` builds an Option-shaped tuple. Native `EmitOverflowCheck` at `packages/codegen/src/OverflowDispatcher.cj:809` selects `EmitIntegerOption`. Direct Wasm `ChirWasmEmitter.emitFinishSmallInt` at `packages/wasmemit/src/ChirToWasm.cj:1779` shares the panic branch between CHECKED and THROWING.
- **Z3 SAT** — `wasm_checked_payload` uses a CHECKED Int8 ADD with operands 127 and 1. The BCHIR None tag and the Wasm panic predicate are both true. These represent different observable outcomes. The Wasm arithmetic proofs verify overflow detection and register arithmetic only.
- **Recommended fix** — Preserve the checked Option result on this path or reject such CHIR explicitly if the direct emitter requires checked operations to be expanded earlier. Verify the actual lowering route for checked library intrinsics separately.

## Signed checked remainder at MIN and −1

- **Source** — `GenerateOverflowDivOrMod` at `packages/codegen/src/OverflowDispatcher.cj:667` constructs the MIN/−1 flag for both operations and passes it to the checked path at line 671. `EmitCheckedDivOrMod` at `packages/codegen/src/OverflowDispatcher.cj:607` substitutes divisor 1 and at line 614 uses the same flag for None. `IsSignedModOverflow` at `packages/chir/src/OverflowChecking.cj:253` returns a clear flag and zero. `BCHIRInterpreter.BinRegOpInt` at `packages/chir/src/bchir/BCHIRInterpreter.cj:1322` forwards that flag to `PushIfNotOverflow`.
- **Z3 SAT** — `Int8_mod_tag`, `Int16_mod_tag`, `Int32_mod_tag` and `Int64_mod_tag` use dividend −128, −32768, −2147483648 and −9223372036854775808 respectively with divisor −1. Each has `native_none = true` and `chir_overflow = false`, giving Some(0) on the BCHIR checked binary path.
- **Contract and recommended fix** — `packages/codegen/src/IntegerLowering_test.cj:99` explicitly expects None for the native checked intrinsic. Line 95 expects zero for ordinary remainder. Preserve the LLVM safety guard and distinguish the intrinsic's tag policy from ordinary remainder in constant evaluation. Test the same checked operation across both routes before changing that policy.

## Direct Wasm lacks an integer power case

- **Source** — `ChirWasmEmitter.nonTryEquivalent` at `packages/wasmemit/src/ChirToWasm.cj:1284` maps TRY_EXP to EXP. The binary group in `emitExpr` at `packages/wasmemit/src/ChirToWasm.cj:1612` omits EXP. The default at line 1761 records a diagnostic and emits a placeholder. `Run` at `packages/wasmemit/src/ChirToWasm.cj:439` rejects the module. Native `EmitSmallIntegerPower` at `packages/codegen/src/OverflowDispatcher.cj:264` supports this input.
- **Z3 SAT** — `wasm_exp_unsupported` gives `Int64(2) ** UInt64(3) = 8` and diagnostic placeholder 0. The missing dispatch was established by inspecting the source. Z3 checks the difference in values. The failed emission produces no executable.
- **Recommended fix** — Expand constant powers before direct emission or add exponentiation by squaring with the appropriate overflow strategy.

## Remaining scope

No additional discrepancy was identified in the modeled CHIR interval and identity rules, native Option niche and layout paths, or `packages/lltext/src/` layout functions. The modeled layouts and proof domains are described in [README.md](README.md).
