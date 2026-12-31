# Wave 25 Audit Findings — `llvm_cangjie_upstream_passes`

- **Repository**: `cjcj-llvm` (`/root/cj_build/wt_cjcj_llvm_009`, HEAD `f9cdabdf87147eb786b62c9c3b05a5f84d4fef0e`, upstream `llvmorg-23.1.8`)
- **Tooling**: `/root/cj_build/build_wt_cjcj_llvm_009/bin/{opt,llc,llvm-readobj}` + Z3 SMT (`run.py` / `probes.py`)
- **Summary**: **6 real defects / discrepancies** identified and reproduced against the pinned fork (5 functional/lowering defects, 1 low-severity debug-info ID guard omission).

---

## Finding 1 (High): `FixupStatepointCallerSaved` skips statepoint ID `5` for non-Cangjie GC strategies

- **Anchors**:
  - `llvm/lib/CodeGen/FixupStatepointCallerSaved.cpp:624`
  - `llvm/lib/CodeGen/StackMaps.cpp:331-333` (`StatepointOpers::isCJStackCheck()`)
  - Compare with properly guarded sites: `FixupStatepointCallerSaved.cpp:605`, `SelectionDAG/StatepointLowering.cpp:599`, `TargetFrameLoweringImpl.cpp:187`, `X86MCInstLower.cpp:882`, `AArch64AsmPrinter.cpp:1537`, `AArch64InstrInfo.cpp:95`.
- **Root Cause**:
  `StatepointOpers::isCJStackCheck()` returns `getID() == Cangjie::CJStatepointID::StackCheck` (`5`) without checking the function's GC strategy. In `FixupStatepointCallerSavedImpl::run(MachineFunction &MF)`, line 624 filters statepoints with `if (!SO.isCJStackCheck())` without checking `F.hasCangjieGC()`.
- **Impact**:
  For any non-Cangjie GC strategy (e.g. `gc "statepoint-example"` or `gc "coreclr"`), a statepoint that happens to use patchpoint ID `5` is completely bypassed by `FixupStatepointCallerSaved`. When register-allocated GC roots are enabled (`-max-registers-for-gc-values=N`) and `-fixup-allow-gcptr-in-csr=false` (the default), the pass fails to spill register GC roots to stack slots, emitting `Location::Register` entries in `.llvm_stackmaps` instead of `Location::Indirect`.
- **Reproducer** (verified live in `probes.py::_probe_discrepancy_witnesses`):
  Compile two identical `gc "statepoint-example"` functions (`@id0` with ID `0`, `@id5` with ID `5`) with `llc -mtriple=x86_64-unknown-linux-gnu -O2 -max-registers-for-gc-values=4 -filetype=obj` and inspect with `llvm-readobj --stackmap`:
  - `Record ID: 0`: locations `#4`/`#5` are `Indirect [R#7 + 8]` (spilled to `[rsp+8]`).
  - `Record ID: 5`: locations `#4`/`#5` are `Register R#3` (`%rbx`, unspilled).
- **Fix**:
  Guard the skip with `if (!(F.hasCangjieGC() && SO.isCJStackCheck()))`.

---

## Finding 2 (Medium-High): AArch64 `emitCJStackCheck` uses signed `b.gt` instead of unsigned `b.hi`

- **Anchors**:
  - `llvm/lib/Target/AArch64/CangjieAArch64AsmPrinter.cpp:150-155` (`AArch64AsmPrinter::emitCJStackCheck`)
  - Compare with unsigned checks: `llvm/lib/Target/X86/CangjieX86MCInstLower.cpp:84` (`X86::COND_BE` / `jbe`), `llvm/lib/Target/AArch64/CangjieAArch64AsmPrinter.cpp:645` (`AArch64CC::LS` / `b.ls` in `emitCJReturnPoll`).
- **Root Cause**:
  `emitCJStackCheck` emits `subs xzr, sp, x9` followed by `MCInstBuilder(Bcc).addImm(AArch64CC::GT)` (`b.gt`), a **signed** greater-than branch (`Z == 0 && N == V`), rather than unsigned `AArch64CC::HI` (`b.hi`, `C == 1 && Z == 0`).
- **Impact**:
  Z3 proves `ULE(sp, limit) == !SGT(sp, limit)` holds only when `sp` and `limit` have the same bit 63 (`run.py::abi`). Whenever `sp` and `protectAddr` lie on opposite sides of `2^63`, AArch64 takes the opposite branch from x86_64:
  - If the runtime writes a high-bit preemption sentinel such as `UINT64_MAX` (`-1` signed) into TLS `protectAddr` while `sp < 2^63` (e.g. `sp = 0x0000_7fff_ffff_f000`), x86_64 `jbe` enters the slow path whereas AArch64 `b.gt` skips it.
  - If `sp >= 2^63` (e.g. AArch64 TBI / MTE tagged stack pointers or high-half stack mapping) while `protectAddr < 2^63` (e.g. `4096`), AArch64 `b.gt` is false and enters `CJ_MCC_StackGrowStub` / `CJ_MCC_ThrowStackOverflowError` on every call.
- **Reproducer** (verified live in `probes.py::_probe_abi_cc_poll_grow` and Z3 witness in `run.py::abi`):
  `llc -mtriple=aarch64-unknown-linux-gnu -O2` emits `ldr x9, [x28, #40]; subs xzr, sp, x9; b.gt .Lstack.check.end0`, whereas `llc -mtriple=x86_64-unknown-linux-gnu -O2` emits `cmpq 40(%r15), %rsp; jbe .Lstack.overflow0`.
- **Fix**:
  Change `AArch64CC::GT` to `AArch64CC::HI` at `CangjieAArch64AsmPrinter.cpp:153`.

---

## Finding 3 (Medium-High): Signed comparison and unchecked 64-bit wraparound in TLAB allocation fast paths (x86_64 & AArch64)

- **Anchors**:
  - `llvm/lib/Target/X86/CangjieX86MCInstLower.cpp:552` (`emitMccNewObjectForCopyGC`: `X86::COND_G` / `jg`)
  - `llvm/lib/Target/X86/X86MCInstLower.cpp:3233` (`emitCJNewArrayFastPath`: `X86::COND_G` / `jg`)
  - `llvm/lib/Target/AArch64/CangjieAArch64AsmPrinter.cpp:360` (`emitMccNewObjectForCopyGC`: `AArch64CC::GT` / `b.gt`)
  - `llvm/lib/Target/AArch64/CangjieAArch64AsmPrinter.cpp:456` (`emitCJNewArrayFastPath`: `AArch64CC::GT` / `b.gt`)
- **Root Cause**:
  All four inline TLAB bump-pointer fast paths compute `newTop = allocPtr + size` (`leaq (%rax,%rdx), %r8` on x86_64; `add x7, x5, x2` on AArch64) without testing for unsigned 64-bit carry/overflow, and branch to the slow path on `newTop > limit` using **signed** greater-than (`jg` / `b.gt`) instead of unsigned `ja` / `b.hi` plus carry check.
- **Impact**:
  Z3 proves (`run.py::abi`, `TLAB bump-pointer unsigned no-wrap bounds check`) that both signed comparison (`signed_cmp`) and unsigned comparison without carry (`omit_carry`) admit counterexamples where `allocPtr <= limit < 2^63` yet `allocPtr + size` exceeds `limit` (crossing `2^63` into negative signed integers, or wrapping past `2^64` below `limit`), causing the fast path to skip the slow call, overwrite Klass/ArrayLength at `allocPtr`, and advance `tlab.top` to an out-of-bounds or wrapped address. This is especially relevant for `emitCJNewArrayFastPath`, where `size` is a runtime argument.
- **Reproducer** (verified live in `probes.py::_probe_discrepancy_witnesses`):
  Compiling a `CJStatepointID::NewArrayFast` (`6`) statepoint emits `leaq (%rax,%rdx), %r8; cmpq 8(%r9), %r8; jg .LNewArraySlowPath0` on x86_64 and `add x7, x5, x2; cmp x7, x6; b.gt .LNewArraySlowPath0` on AArch64.
- **Fix**:
  Compute `newTop = allocPtr + size` with flag-setting addition (`ADD64rr` + `COND_B` / `jc` on x86_64; `ADDSXrs` + `b.cs` on AArch64, or check `size > limit - allocPtr` unsigned) and branch to slow path using unsigned `X86::COND_A` (`ja`) / `AArch64CC::HI` (`b.hi`).

---

## Finding 4 (Medium): `InstCombine` / `Loads.cpp` bypasses `VNCoercion.cpp`'s `addrspace(1)`-to-integer coercion ban in `gc "cangjie"` functions

- **Anchors**:
  - Guarded path: `llvm/lib/Transforms/Utils/VNCoercion.cpp:21-48` (`isNonIntegralOrGCPointer`)
  - Unguarded paths: `llvm/lib/Analysis/Loads.cpp:610,635` (`getAvailableLoadStore`, called by `FindAvailableLoadedValue`) and `llvm/lib/Transforms/InstCombine/InstCombineLoadStoreAlloca.cpp:1101-1108` (`InstCombinerImpl::visitLoadInst`)
- **Root Cause**:
  Because Cangjie's DataLayout leaves `addrspace(1)` integral (no `ni:1`), `VNCoercion.cpp` adds `isNonIntegralOrGCPointer` specifically so GVN will not convert `ptr addrspace(1)` references to/from `i64` in `gc "cangjie"` functions (since the moving GC cannot track or relocate references held in integer SSA values across safepoints). However, `Loads.cpp::getAvailableLoadStore` only calls `CastInst::isBitOrNoopPointerCastable(SrcTy, AccessTy, DL)`, which returns `true` for `(ptr addrspace(1), i64)` in both directions, and `InstCombineLoadStoreAlloca.cpp:1106` unconditionally materializes `Builder.CreateBitOrPointerCast(...)` (`ptrtoint` / `inttoptr`).
- **Impact**:
  `opt -passes=instcombine` rewrites:
  - `store ptr addrspace(1) %p, ptr %slot; %bits = load i64, ptr %slot` into `%bits.cast = ptrtoint ptr addrspace(1) %p to i64`
  - `store i64 %x, ptr %slot; %p = load ptr addrspace(1), ptr %slot` into `%p.cast = inttoptr i64 %x to ptr addrspace(1)`
  whereas `opt -passes=gvn` preserves the loads on the exact same IR.
- **Reproducer** (verified live in `probes.py::_probe_preservation`):
  Run `opt -passes=gvn -S` vs `opt -passes=instcombine -S` on `@gvn_no_coerce`.
- **Fix**:
  Reject `(ptr addrspace(1) <-> integer)` casts in `Loads.cpp::getAvailableLoadStore` (or `InstCombineLoadStoreAlloca.cpp:1101-1108`) whenever `Inst->getFunction()->hasCangjieGC()` and either type is/contains a Cangjie GC pointer (matching `VNCoercion.cpp:21-48`).

---

## Finding 5 (Low): Unguarded `CJStatepointID::SafepointStub` (`4`) checks in `DwarfDebug.cpp` (and `AArch64AsmPrinter.cpp`)

- **Anchors**:
  - `llvm/lib/CodeGen/AsmPrinter/DwarfDebug.cpp:2137-2140` and `2346-2349` (`IsCangjieSafepoint`)
  - `llvm/lib/Target/AArch64/AArch64AsmPrinter.cpp:1594-1597` (`LowerSTATEPOINT`)
- **Root Cause**:
  Both `IsCangjieSafepoint` lambdas in `DwarfDebug.cpp` classify any `STATEPOINT` with ID `4` (`CJStatepointID::SafepointStub`) as a Cangjie safepoint without checking `MF.getFunction().hasCangjieGC()`. Likewise, `AArch64AsmPrinter.cpp:1594` omits the `MF->getFunction().hasCangjieGC()` check used at line 1537 before calling `SM.recordCJStackMap(MI, true)` under `--cj-safepoint-outline` (the AArch64 case is currently benign for `.llvm_stackmaps` emission because `StackMaps::getStackMapCollector` redirects non-Cangjie functions back to the base `SM`).
- **Impact**:
  In non-Cangjie GC functions with debug info, a statepoint with ID `4` is skipped during `prologue_end` selection (`DwarfDebug.cpp:2360`) as though it were a Cangjie safepoint stub.
- **Fix**:
  Check `MF.getFunction().hasCangjieGC()` alongside `StatepointOpers(I).getID() == Cangjie::CJStatepointID::SafepointStub` in both files.

---

## Finding 6 (Low-Medium): `emitCangjieStackCheck` undercounts AArch64 frame size and diverges from x86_64 stack-check elision

- **Anchors**:
  - `llvm/lib/CodeGen/AsmPrinter/AsmPrinter.cpp:5478-5524` (`isNonStackOverflowFunc` and `AsmPrinter::emitCangjieStackCheck`)
  - `llvm/lib/Target/AArch64/AArch64AsmPrinter.cpp:1543-1546` (calls `emitCangjieStackCheck(MI)`)
  - `llvm/lib/Target/X86/X86MCInstLower.cpp:889-892` (calls `emitCJStackCheck(MI)` directly)
  - `llvm/lib/Target/AArch64/AArch64PrologueEpilogue.cpp:786` (`preCJStackCheck` records `AFI->getLocalStackSize()`, not total `MFI.getStackSize()`)
- **Root Cause**:
  1. `AsmPrinter::emitCangjieStackCheck` compares `MI.peekCJStackSize() & 0x7fffffff` against `CangjieStackCheckSize`. On AArch64, `MI.peekCJStackSize()` stores only `AddSize` (`LocalStackSize`), omitting `CalleeSavedStackSize` (up to 160 bytes for X19–X30 + D8–D15), so `isNonStackOverflowFunc` undercounts the true frame allocation.
  2. `isNonStackOverflowFunc` only scans `isStatepointOpcode` instructions and ignores plain (non-statepoint) calls (`gc-leaf-function` / C calls), while x86_64 `LowerSTATEPOINT` bypasses `emitCangjieStackCheck` entirely and always emits `emitCJStackCheck(MI)`.
- **Fix**:
  Use `MF->getFrameInfo().getStackSize()` (not `MI.peekCJStackSize()`) in `isNonStackOverflowFunc`, reject non-statepoint calls, and apply the same policy consistently on x86_64 and AArch64.

