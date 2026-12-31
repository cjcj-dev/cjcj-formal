# Wave 34 findings

The eight SAT witnesses below compare production paths on the same operands. These checks are separate from the 258 negative controls. All source paths are relative to `CJCJ_ROOT`, HEAD `cc2b1bf7f3eb36b9f63b58c9e07cec346a24d99d`.

These are source-level discrepancies at the indicated CHIR and bytecode boundaries. They assume unannotated operations with the stated strategy. The direct emitter is the implementation in `packages/wasmemit`. A Wasm target using LLVM does not necessarily execute that code. The witnesses do not establish which source-language programs reach each path.

## 1. Direct Wasm accepts invalid Rune values

**Sites.** `packages/wasmemit/src/ChirToWasm.cj:490` (`ChirWasmEmitter.intBitWidth`), `:822` (`wasmValType`), `:1623` (`emitExpr`) and `:2223`, `:2360` (`emitNumericCast`).

Rune falls through to zero integer width and an i32 stack representation. The integer conversion guard requires a positive destination width. For an Int32 operand, the same-stack-type return then leaves the operand unchanged. The Int64 path at line 2366 wraps to i32 before any Rune check.

**Z3 SAT.** For a throwing Int32 to Rune cast with input `55296` (`0xD800`), the exception predicate is true in BCHIR and false in direct Wasm. The input is a surrogate. `BCHIRInterpreter.CastOrRaiseExceptionForInt` at `packages/chir/src/bchir/BCHIRInterpreter.cj:684` rejects it. The LLVM path calls `GenerateIntegerToRuneTypeCast` at `packages/codegen/src/TypeCastImpl.cj:543` and validates it in `GenerateUnicodeScalarValueCheck` at line 908.

**Recommended fix.** Check the original integer before narrowing, including negative signed inputs, values above `0x10FFFF` and the inclusive surrogate interval `0xD800..0xDFFF`. Route invalid values to the overflow path independently of arithmetic overflow annotations.

## 2. Direct Wasm saturates unsigned negation in the wrong direction

**Sites.** `ChirWasmEmitter.emitExpr` at `packages/wasmemit/src/ChirToWasm.cj:1590` passes `false` as the unsigned-subtraction flag for small integers. `emitFinishSmallInt` at lines 1805 and 1816 consequently chooses the upper limit on underflow. The UInt64 case takes the wrapping fallback at line 1579 because both earlier strategy branches require signed input.

**Z3 SAT.** Each row is a saturating unary NEG of the indicated unsigned type.

| Input | BCHIR result | Direct Wasm result |
|---|---:|---:|
| UInt8(1) | 0 | 255 |
| UInt16(1) | 0 | 65,535 |
| UInt32(1) | 0 | 4,294,967,295 |
| UInt64(1) | 0 | 18,446,744,073,709,551,615 |

`OverflowChecker.IsUIntOverflow` at `packages/chir/src/OverflowChecking.cj:61` implements NEG as subtraction from zero. `IsUnsignedSubOverflow` at line 276 selects zero on underflow. LLVM `GenerateSaturatingUnaryIntOp` at `packages/codegen/src/OverflowDispatcher.cj:783` also selects zero.

**Recommended fix.** Evaluate the operand and emit zero for saturating unsigned NEG, or route NEG through the unsigned subtraction implementation at every width.

## 3. Throwing UInt64 negation silently wraps in direct Wasm

**Sites.** `ChirWasmEmitter.emitExpr` at `packages/wasmemit/src/ChirToWasm.cj:1567` and `:1579`. Only signed i64 inputs take the throwing branch.

**Z3 SAT.** With strategy THROWING and UInt64 operand `1`, the source subtraction `0 - 1` underflows. `BCHIRInterpreter.EvaluateUnary` at `packages/chir/src/bchir/BCHIRInterpreter.cj:1201` and `PushIfNotOverflow` at line 1356 raise overflow. The emitted i64 subtraction returns `0xFFFFFFFFFFFFFFFF` without a panic.

**Recommended fix.** For throwing UInt64 NEG, branch to overflow on nonzero input and return zero otherwise. Keep wrapping NEG modular.

## 4. Wrapping float-to-integer conversion disagrees across BCHIR and both lowerings

**Sites.** `BCHIRInterpreter.CastOrRaiseExceptionForFloat` at `packages/chir/src/bchir/BCHIRInterpreter.cj:731` calls `FloatCastWrappingInt` at line 1613. `GenerateFloatToIntegerConvExpr` at `packages/codegen/src/TypeCastImpl.cj:841` uses a saturating intrinsic for every non-throwing strategy. `IRBuilder2.CallIntrinsicFloatToIntegerSat` selects the intrinsic at `packages/codegen/src/IRBuilderIntrinsic.cj:269`. Direct Wasm `ChirWasmEmitter.emitNumericCast` at `packages/wasmemit/src/ChirToWasm.cj:2297`, `:2328` and `:2335` also clamps positive overflow.

**Z3 SAT.** For WRAPPING Float64 `128.0` to Int8, truncation toward zero produces 128. BCHIR keeps bits `0x80` (−128). LLVM and direct Wasm produce `0x7F` (+127). This disagreement concerns WRAPPING. The throwing guard proofs pass.

**Recommended fix.** Establish one wrapping conversion contract across constant evaluation and runtime. To preserve the current BCHIR behavior, implement finite truncation followed by reduction modulo the destination width, with a separate nonfinite path. Avoid out-of-range plain LLVM float-to-int conversion. Add paired constant and dynamic tests for 128.0, the lower endpoint, infinity and NaN.

## 5. Checked arithmetic in direct Wasm can panic instead of returning overflow data

**Scope.** This is conditional on an ADD expression carrying the CHECKED strategy word 1. The witness does not establish that a particular frontend or checked intrinsic produces that wire form.

**Sites.** `ChirWasmEmitter.overflowStrategyOf` at `packages/wasmemit/src/ChirToWasm.cj:529`, `emitBinaryOp` at lines 2127 and 2132, and `emitFinishSmallInt` at lines 1779 and 1788. The latter groups CHECKED with THROWING. In BCHIR, `BinRegOpInt` at `packages/chir/src/bchir/BCHIRInterpreter.cj:1317` forwards overflow to `PushIfNotOverflow` at line 1365, which builds a tuple. LLVM `EmitOverflowCheck` at `packages/codegen/src/OverflowDispatcher.cj:809` builds an integer option for CHECKED.

**Z3 SAT.** For checked UInt8 ADD with operands `255` and `1`, the wide sum is 256. BCHIR returns an overflow tag without throwing. Direct Wasm calls the overflow panic helper.

**Recommended fix.** Give CHECKED a result-producing path consistent with the CHIR representation. If the emitter only supports a normalized input form, reject unnormalized CHECKED expressions with an explicit diagnostic before emitting code.

## Other checked areas

No additional discrepancy was found in the modeled CHIR optimizer rewrites, lltext layout rules, codegen integer arithmetic and niche handling, or LLVM scalar and barrier transformations. This statement is limited to the contracts and premises in the models.
