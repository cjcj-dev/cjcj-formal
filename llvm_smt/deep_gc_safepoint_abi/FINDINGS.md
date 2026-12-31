# Wave 35 `deep_gc_safepoint_abi` findings

Trees (read-only): cjcj `f0dec73963`, cjcj-llvm `ec186bcc40e2` (`wt_010_fix_w25_llvm`), cjcj-runtime `c9732ff`.
`run.py` parses the real function bodies and constants from these trees; every mutant is a textual edit of that same source.
SAT witnesses for D1-D3 below are reproduced by `python3 discrepancies.py`.

## D1 (confirmed, missed optimisation): LLVM reads the array component from the wrong TypeInfo field

- **Where:** cjcj-llvm `llvm/lib/CodeGen/CJBarrierLowering.cpp:57` (`CIT_SUPER = 10`), used by `getArrayAllocationBytes` at lines 1312 and 1315.
- **Conflict:** the component type is field **14** in both `llvm/include/llvm/CodeGen/CangjieRuntimeLayout.h` (`TypeInfo::superTypeInfoIndex`) and cjcj `packages/codegen/src/RuntimeLayout.cj:46`. cjcj writes it there (`ArenaCGTypeInfos.cj:271`). Field 10 is `fieldOffsets`.
- **Z3 SAT:** `componentIndexReadByLLVM = 10, componentIndexWrittenByCjcj = 14`.
- **Effect (by reading):** operand 10 is the `.offsets` i32 array or null, never a `ConstantStruct` TypeInfo, so `getArrayAllocationBytes` returns 0 for every `CJ_MCC_NewArray`. `isAllocation` then never treats a constant-length `CJ_MCC_NewArray` as a bounded allocation, so its barrier elision is lost. The result is conservative; no miscompile was found. The fixed-width entries (`NewArray8/16/32/64`, `NewObjArray`) do not use this field.
- **Fix:** replace the three local `CIT_*` constants with `CangjieRuntimeLayout::TypeInfo::typeIndex`, `instanceSizeIndex` and `superTypeInfoIndex`. Add a constant-length `CJ_MCC_NewArray` barrier test, because the fix enables a path that is currently dead.

## D2 (latent, 32-bit managed pointers only): array header under-counted by 8 bytes

- **Where:** cjcj-llvm `CJBarrierLowering.cpp:1333`, `getArrayAllocationBytes`: `HeaderBytes = 2 * DL.getPointerSize(1)`.
- **Conflict:** this gives 8 on a 32-bit target. The array header is 16 on every target (`CangjieRuntimeLayout::ArrayHeaderSize`; cjcj-runtime `packages/rt_wasm/wasm_heap.cj` `CJW_ARRAY_HEADER_SIZE`).
- **Z3 SAT:** `length = 65522` one-byte elements: `computedBytes = 65530` (accepted as within the 65536-byte first segment), `actualBytes = 65538` (segmented initialisation).
- **Effect:** the allocation could be treated as raw-null storage although the bound does not hold. Reaching it needs a 32-bit target that runs this lowering with segmented array initialisation; that was not established. On 64-bit targets the header is proved equal to the runtime's (`abi_array_alloc_bytes_elem*`).
- **Fix:** use `CangjieRuntimeLayout::ArrayHeaderSize`.

## D3 (unconfirmed precondition): PEA treats an unknown finalizer state as "no finalizer"

- **Where:** cjcj `llvm_passes/lib/Transforms/IPO/CJPartialEscapeAnalysis.cpp:797`, `isFinalizableAllocation`; callers at 1591 and 4730.
- **Behaviour:** a TypeInfo with no `HasFinalizer` attribute and no initializer returns `false`.
- **Z3 SAT:** `attr = False, init = False, flags = 2` (the runtime's `TYPE_FLAG_HAS_FINALIZER`): the function answers "not finalizable".
- **Effect:** stack promotion would skip the finalizer, but only if an external class TypeInfo reaches PEA with a sized layout and without the attribute. cjcj sets the attribute in `Finalizer` (`ArenaCGTypeInfos.cj:306`, called at 198 and 453). Whether every imported declaration gets it was **not** checked, so this is not claimed as a live bug.
- **Fix:** return `true` when there is no initializer, or assert the attribute contract where declarations are created.

## Results by repository

- **cjcj:** D3 only. The f0dec73963 guard holds: no `lifetime.start` on a managed-pointer or generic-sret slot, and none after its initialising store. The mutant body was compared with `git show f0dec73963^:packages/codegen/src/HomePlan.cj` and is identical after removing comments and whitespace; Z3 reports it SAT.
- **cjcj-llvm:** D1 and D2. The statepoint struct-field operand width/sign fix is proved for i64 operands with 32- and 64-bit indices, and for ARM i32.
- **cjcj-runtime:** no discrepancy found in the modelled functions.

## Scope and limits

- **Lifetime:** `StartLifetime`, `HomeLayout`, `SameLayout` and `CreateSRetForUnknownSize` are executed from source. LLVM and CHIR queries are symbolic. The `CreateSRetGeneric` branch is not executed in the store-order theorem; it is covered only by the general theorem that a managed-pointer slot never gets a marker. In CJGCLiveAnalysis only `covers`, `getConstantMemorySize` and `getGCWriteRange` are modelled, not the memset insertion/motion code.
- **Barriers:** the theorems cover colour predicates, colour construction, phase flips and the store buffer for single-threaded execution. Self-heal CAS loops, relocation, marking and concurrency are not modelled. Colour states are limited to the reachable phases, which `initialize` and all four flips are proved to establish and preserve.
- **Store buffer:** proofs use the first `CURRENT_OFFSET` definition in source (824, non-AArch64). The two AArch64 variants (832, 848) are not proved.
- **PEA:** escape-state transitions, finalizer test, header sizes and size rounding are proved. The full escape graph and dynamic-array promotion are not.
- **Loop versioning:** `emitBoundsCheckGuard` is interpreted at i32 (IndexMax and the infinite-loop guards also at i64) against a closed form of the unit-step loop. One symbolic offset is used. SLE, SGT, UGT and UGE checks, and the pass's loop-matching and length-invariance legality tests, are not covered; the length is assumed invariant.
- **Powers:** exponents 0-8 are proved for all 256 8-bit bases, signed and unsigned, with overflow; wrapping is proved for exponents 2, 3, 5 and 8. Wider integer types are not proved.
- **Array size:** exactness is proved for element sizes 1, 2, 4, 8, 16 and 32; other sizes (for example 24) are not in the suite because that proof was close to the timeout.
- **TypeInfo offsets:** constants have no function body, so those models are anchored on functions that belong to the consuming code.
- **Solver:** every check has an explicit 5000 ms timeout. An `unknown` is retried with up to two other seeds; a final `unknown` fails the run. The path conditions of all 214 theorems were checked satisfiable once, so none is vacuous.
