# Audit: cjcj x86-64 SysV/Win64 ABI, 3-Instruction ZGC Read Barrier, Carrier TLS, and EH Lowering

Audited against `/tmp/wt_cjcj_integrated` (`packages/codegen/src/` and `packages/driver/src/ToolOptions.cj`).
Run via `python3 run_compiler_codegen_x86_64_barrier.py` (supports `CJCJ_ROOT` env var or `--cjcj DIR`).

## Verified Properties (Z3 SMT + Live Clang/LLC/OPT Oracle)

1. **3-instruction inline ZGC read barrier & provenance (`IRBuilderGC.cj`, `IRBuilder.cj`)**:
   - Exact inverse of `ZPointer::uncolor` (`shr $16`) for all 48-bit canonical addresses and all 16-bit color masks; null (`0`) always fast-paths to `0`.
   - Address-bit invariance of `(tagged & LoadBadMask) == 0`, 4-phase color/bad-mask bijection, and strong (`LoadBadMask`, `+8`) vs weak (`MarkBadMask`, `+16`) soundness.
   - `CallGCReadRef` (`IRBuilderGC.cj:1095-1111`) vs `KeepsIntrinsicBaseObj` (`:234-249`): native AS1 `load` emitted only when `HasLLVMStoreCJStrength()` holds and no `record_mut` `this`/`$BP`, `null`/`inttoptr`, non-AS1, or plain-local sentinel is present.
   - Two-tier fail-closed `!cj.heap.slot` provenance (`IRBuilderGC.cj:256-399`, `:896-903`): rejects `Argument` (PEA stack-promoted / `@local!`), `AllocaInst`, `AddrSpaceCastInst`, `IntToPtr`, `Constant`, `malloc.local.*`, unproven static slots, and owner/slot base mismatches.
   - `CreateReferenceLoad` (`IRBuilder.cj:568-606`): every non-plain, non-untagged-local reference load routes through `CallGCRead` or `CallGCReadStaticRef`.
2. **x86-64 SysV & Win64 C ABI (`ArenaCGCFunctionType.cj`, `ArenaCGTypeLayouts.cj`, `IRBuilderMemory.cj`, `ApplyImpl.cj`, `CGModule.cj`)**:
   - SysV 16-byte eightbyte classification, `@C[packed]` unaligned -> `INDIRECT` (`byval`), aligned `@C[packed]` -> register passing, atomic spill on 6-GPR / 8-SSE exhaustion, `EXPAND` literal-pair second eightbyte fixed at offset 8.
   - Win64 `{1, 2, 4, 8}` direct integer coercion and caller-allocated copy (`arg.copy`) without LLVM `byval`.
   - `@C[packed]` GEP alignment propagation (`AlignmentAtOffset`, `IRBuilderMemory.cj:124-130`) proved sound and maximal over 64-bit bitvectors; `AppendStructAlignmentPadding` minimal aligned tail; indirect CFunc wrapper parameter-index shift (`paramIdx + 1`).
   - Live Clang oracle cross-checks 32 non-`Float16` aggregate shapes x param/return on both `x86_64-linux-gnu` and `x86_64-w64-mingw32`, plus `llc` verification of `byval align 1 == align 8` stack slots and exact 3-byte `store i24`.
3. **Carrier TLS register (`R15`) preservation & native stubs (`CangjieRuntimeABI.cj`, `ArenaCGModuleDeclarations.cj`, `ArrayImpl.cj`)**:
   - Every parking intrinsic (`SLEEP`, `CJ_MUTEX_LOCK`, `FUTURE_WAIT`, `MOITIOR_WAIT`, `MULTICONDITION_WAIT`) is intercepted by `ParksCallerFrame`, preserving callee-saved registers and reloading `R15` upon carrier migration.
   - `FOREIGN` declaration mutual exclusion (`FAST_NATIVE_ATTR` vs `CJ2C_ATTR`).
4. **EH `invoke` / `landingpad` / `resume` / `catch` & cleanup lowering (`ArenaEmitFunctionIR.cj`, `IRBuilderControlFlow.cj`, `IRBuilderCall.cj`, `EmitCjStringLiteralIR.cj`, `EmitPackageIR.cj`, `ColdRaiseOutliner.cj`)**:
   - Landingpad clause well-formedness & personality attachment, cold overflow helper unwind-scope isolation, cleanup-pad + noexcept `PackageInitFail` + `resume token` propagation, and `ColdRaiseOutliner::IsTransferableLiveIn` GC safety.

## Confirmed Real Codegen Findings (`[FIND]`)

1. **`[FIND-1]` `packages/codegen/src/ArenaCGCFunctionType.cj:264-270, 451-475`** — x86-64 SysV `Float16` aggregate ABI mismatch & 2-byte stack return-address overwrite. `RegisterType` ignores `LLVMHalfTypeKind (1)`, lowering `{Float16}` (2B) to `float` (4B) and `{Float16; 3}` (6B) to `double` (8B) instead of `half`/`<4 x half>` (verified against Clang). `ProcessParam` (:266-267) skips `StoreCoercion` on SysV and emits a raw `store float`/`store double` into the 2B/6B entry alloca; `llc -O2` emits `movss %xmm0, 6(%rsp)` and `movsd %xmm0, 2(%rsp)`, overwriting 2 bytes of the saved return address at `8(%rsp)`.
2. **`[FIND-2]` `packages/codegen/src/ApplyImpl.cj:584-589`** — `HandleVarargTypePromotion` matches `TYPE_FLOAT16 | TYPE_FLOAT32` and emits `fpext half to double`. Live Clang confirms neither `x86_64-linux-gnu` nor `x86_64-w64-mingw32` promotes `_Float16` in variadic calls; promoting `1.0h` (`0x3c00`) to `1.0d` (`0x3ff0000000000000`) makes `va_arg(ap, _Float16)` read `0x0000` (`0.0h`).
3. **`[FIND-3]` `packages/codegen/src/CGModule.cj:1237-1254`** — `GetDataLayoutString` omits `i128:128` on x86-64 Linux (:1253), MinGW/Win64 (:1251), x86-64 Darwin LTO (:1241), and AArch64 Linux (fallthrough :1253), yielding `offsetof({i8, i128}, 1) = 8` instead of `16` under `opt -passes=instcombine`. Also `ArenaCGCFunctionType.cj:210, 221` counts any integer type as 1 GPR instead of 2 for `i128` on SysV.
4. **`[FIND-4]` `packages/codegen/src/IRBuilderGC.cj:755-759`** — `CreateRefStore` fetches the `record_mut` `$BP` companion parameter via `LLVMGetPreviousParam(base)` instead of `LLVMGetNextParam(base)`. Signatures place `$BP` at `thisIndex + 1` (`ArenaCGModuleDeclarations.cj:138-145`, `CGFunction.cj:104-109`, `IRBuilderGC.cj:219-224`); `LLVMGetPreviousParam(this)` yields `NULL` without `sret` or the AS0 `sret` buffer pointer with `sret`.
5. **`[FIND-5]` `packages/codegen/src/ArrayImpl.cj:225-228, 685-688`** — `GenerateStore` and `GenerateStoreElementRef` unconditionally call `AddFnAttr(fn, CJ2C_ATTR)` on stored `FOREIGN` function pointers, overriding `ArenaCGModuleDeclarations.cj:482-484` and attaching `"cj2c"` in `--freestanding` and `@FastNative` builds.
6. **`[FIND-6]` `packages/codegen/src/EmitPackageIR.cj:1493-1499`** — `CreateUnwindBlockForTryCatchWrapper`'s secondary catch-all landingpad (`rethrowBb`) invokes `CreateExecAtExitCallbacksCall()` without first calling `CallExceptionIntrinsicGetExceptionValue()` + `CallPostThrowExceptionIntrinsic(...)` (unlike primary pad :1441-1444 and reset `secondaryPad` :1790-1793), leaving pending runtime exception state uncleared while `atExit` callbacks run.
