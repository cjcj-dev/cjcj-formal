# deep_cjcj_codegen_llvm_w37: findings

Sources: cjcj `f0dec73963`, cjcj-llvm `ec186bcc40e2` (both read-only, clean).
425 theorems UNSAT, 425 negative controls caught, 5000 ms solver timeout with one 15000 ms retry on unknown.

## Result

**No source defect was confirmed in any of the five areas.** Every theorem kept in the suite is UNSAT on the current
source, so there is no SAT counterexample against real code to report. The SAT results in the `/neg` lines come from
mutated copies of the source and are not defects.

| Area | Model prefixes | Theorems | Confirmed defects |
|---|---|---|---|
| 1. HomePlan / IRBuilderCall lifetime, sret, alloca placement | `home`, `life`, `call` | 80 | none |
| 2. Calling convention, layout, offset and alignment agreement | `abi`, `wasm` | 127 | none |
| 3. EH invoke / landingpad / personality | `eh` | 28 | none |
| 4. vtable / itable dispatch, closure adapter, ExtensionDef | `vt` | 40 | none |
| 5. Statepoint bases, barriers, safepoints, StackMap | `gc`, `bar`, `sp`, `map` | 150 | none |

## Suspicions examined and ruled out

- **TypeInfo offsets on wasm32.** `CangjieRuntimeLayout.h` and `RuntimeLayout.cj` hold the 8-byte-pointer offsets, which
  are wrong for a 4-byte-pointer struct. The raw-offset user `lowerDynamicAllocation`
  (`llvm_passes/lib/CJRuntimeLowering.cpp:2891`) returns early unless the target is x86_64/AArch64 with 64-bit pointers in
  address spaces 0 and 1. Theorems `abi_lowerDynamicAllocation_offsets_64bit_only` and `_offsets_native_arch`.
- **Wrapped array size in the same function.** With only the payload check, the product can wrap: Z3 gives
  for example length 6917523482838313048 and width 536870913 when the `Arg <= Limit` guard is removed. The source has that guard, and
  `abi_lowerDynamicAllocation_array_size_covers_payload` is UNSAT with it.
- **iOS data layout** (`packages/codegen/src/CGModule.cj:1236`). `IsMacOS()` (`packages/option/src/Triple.cj:141`)
  includes iOS, so an Apple-vendor iOS triple gets the Mach-O string.
- **`checkCangjieStackSize` using an empty optional after its report call.** The report function is `[[noreturn]]`.

## Not checked

- `AddParam` (`packages/codegen/src/ArenaCGCFunctionType.cj`): SysV accounting for a 128-bit integer with one GPR left
  looked unusual. I believe no FFI type reaches it, but did not verify that. It is a question, not a finding.
- `llvm_passes/lib/Transforms/Scalar/CJExceptionTailOutline.cpp:347`: the personality setter is null-guarded, but if the
  caller has no personality and the module has no `__cj_personality_v0$`, the helper is created without one. Whether that
  module state can occur was not checked.
- The data-layout strings in `GetDataLayoutString` were not compared with the ones cjcj-llvm computes. The iOS note above only
  covers which branch is taken.
- `llvm_passes/lib/Transforms/Scalar/CJSimpleOpt.cpp:401-414` uses fixed mutex offsets with no visible target check in that file. Whether the wasm32 runtime
  uses the same mutex layout was not checked.
- catchswitch/catchpad funclets have no theorem. EH coverage is invoke, landingpad and personality only.
- Class vs interface lookup selection inside `GenerateFuncPtrForNonAutoEnv` has no theorem: the parser loses the path
  condition of a multi-statement `let x = if (...)`. The option-like-ref case of `EnumLayout` was dropped for a similar reason.
- Nothing was compiled or run; these are source-level proofs.

## What a theorem means

- `engine.py` parses the real function body and computes the Z3 path condition of each selected return, call or loop
  step. The theorem is `path condition => spec`. The site must also be reachable (SAT), so vacuous proofs fail.
- `numeric.py` does arithmetic theorems: struct offsets from the parsed type list against both constant files,
  `AlignedUpTo`, array size in 64-bit words against the exact 96-bit size, the closure-adapter CFG, ExtensionDef flags.
  For the array size, only `covers_payload` compares with the exact product; `aligned` and `bounded` hold for any payload word.
- Each negative control is a single edit to the parsed source (dropped operand, flipped operator, removed exit, changed
  constant or field type) that makes the theorem SAT. Theorems about one function can share the same killing edit.
- Assumptions: textually equal calls in one function return equal values; opaque calls are unconstrained; integers are
  mathematical except in the bit-vector theorems; unparsed control flow only weakens a path condition.
- Many specs restate a guard the code needs. They catch a guard being lost or inverted. They do not show that the callee
  behind the guard is itself correct.

## Anchor checks

`scripts/check_source_anchors.py --require-all` checks all 425 anchors. The five-repository symbol
report includes 220 anchors under `cjcj/packages`. The other 205 refer to `cjcj/llvm_passes` or
`cjcj-llvm` and remain outside the five-repository inventory.
