# Audit of the Cangjie backend passes

Source: `/root/cj_build/wt_cjcj_llvm_009`. Paths below are under `llvm/lib/`.
Run `python3 run_llvm_cj_backend_passes.py` (`-v` lists every case).

The proofs are about hand-written bit-vector models of the lowering, not about the C++ itself.
`anchors.json` ties each model to source text, so a changed line fails the run; it does not show
that the model matches the line. The audit read only part of the larger files (see the end).

## Findings

Reproduced with `build_wt_cjcj_llvm_009/bin/llc`. That binary is 47 s older than the HEAD commit,
so it may not match HEAD exactly.

### 1. `CodeGen/CJMetadata.cpp:621`, `742-743`: return-poll flag lost for `\01` names

On ELF, `M->getFunction(Name)` returns null for a function whose IR name starts with `\01`. This
branch has no `"\1" + Name` fallback; the Mach-O branch has one at 615-618. The function still emits
a return poll, but its descriptor flags are 2 where 3 is expected.

The runtime reads the flag in `has_barrier` (`runtime/src/Heap/z/zStackWatermark.cpp:125-140`), so
it treats the frame as having no barrier. In the walker loop there, that only skips setting the
watermark at the frame; the frame is still processed. This is a wrong descriptor flag with no
demonstrated GC unsoundness; the effect at run time was not traced further.
COFF shares the branch but was not run.

### 2. `CodeGen/CJMetadata.cpp:497`: first character always dropped on Mach-O

`getName().substr(1)` is applied without checking for a leading underscore.

- `\01_verbatim` loses its stack-trace strings (all zero).
- `\01xplain` is looked up as `@plain` and takes that function's debug info. By reading, it would
  take that function's `cj_stack_trace_omit` too.

The runner prints this as two `[FIND]` lines, so the total shows 3. On ELF, line 499 also gives
zero strings for `\01` names.

### Reach

The only `\01_` name found in cjcj codegen is in a test (`BitcodeExportableSymbols_test.cj:55`).
Whether the front end emits such names for real functions was not confirmed.

## Conditional: correct only if something else holds

- `Target/WebAssembly/WebAssemblyCJLowerLandingPads.cpp:96-119`: landingpad clauses are never
  inspected; every pad becomes catch_all. The front end does emit typed clauses
  (`ArenaEmitFunctionIR.cj:76-94`). Correct if the handler re-tests the type and rethrows; not checked.
- Same file, `107-108`: landingpad values become undef with no diagnostic.
- Same file, `88-94`: `resume e` drops `e` and calls `CJ_MCC_WasmRethrow()`. Correct while `e` is
  still the current exception.
- `llc -mtriple=wasm32-unknown-wasi` without `-mattr=+exception-handling` stops with "Cannot select:
  catchret". The cause is in `WebAssemblyTargetMachine.cpp`, not this pass; cjcj driver tests pass
  the attribute.
- `Target/AArch64/CangjieAArch64AsmPrinter.cpp:359-360`, `459-460`: the TLAB limit compare is
  signed, exact only for sizes below 2^62. The bound on the size operand was not traced.

## Looked at and dropped

- AArch64 `MOVZXi LeftSize` (202, 214): no truncation seen; a 100000-byte local gave 48, because
  only the callee-save area is passed.
- Store-barrier slow call as a safepoint: none seen in the runtime code read. Not fully confirmed.
- x86 stack-grow size: a leaf with two callee saves gave RAX=32, as the model expects. The proof
  assumes a frame that is a multiple of 16.

## Model limits

- The 700-entry dictionary split is proved for up to 65536 items; the 100-entry split at full
  32-bit width. The wider 700 query passes but took about 11 s.
- Wasm output was inspected for one sample in each of the two EH forms.

## Not read

Approximate line ranges:

- `CJBarrierLowering.cpp`: 369-399, 455-1110, 1257-1293, 1347-1368, 1593-2022, 2059-2880,
  3040-3077, 3311-3339, 3396-4935
- `CJStackPointerInserter.cpp`: 326-338, 365-424, 519-1112, 1320-1432, 1762-1804, 1990-2151
- `CJMetadata.cpp`: 153-192, 286-332, 369-383, 411-472, 579-599, 633-676, 808-1006, 1090-1116
- `CangjieAArch64AsmPrinter.cpp`: 321-340, 479-714, 754-827
- `CangjieX86MCInstLower.cpp`: 350-637
- `CJFrameSymmetryVerifier.cpp`: 471-498 (not confirmed as read)

`WebAssemblyCJLowerLandingPads.cpp` was read in full. No missed root or mis-elided barrier was found
in what was read; the unread ranges could hold one.

## Registration

`scripts/verify_all.py` lists suites by name and lies outside this directory, so this suite is not in it.
