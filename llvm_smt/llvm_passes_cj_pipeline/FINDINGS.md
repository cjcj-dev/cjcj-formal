# Wave 24 Formal Suite 9 — Cangjie Custom LLVM IR Passes (`llvm_passes/`) Audit & Verification Findings

## Executive Summary

This report documents the source-level audit and Z3 SMT formal verification of **all 97 non-testcase files** (46 `.cpp`, 48 `.h`, `CMakeLists.txt`, and 2 `test/*.ll`) under `/root/cj_build/wt_010_cjcj/llvm_passes/` (100.0% file coverage verified by [`anchors.json`](file:///tmp/wave24_codex_formal/llvm_passes_cj_pipeline/anchors.json) and [`run.py`](file:///tmp/wave24_codex_formal/llvm_passes_cj_pipeline/run.py)).

Across the custom Cangjie LLVM IR pipeline — spanning ZGC barrier splitting/elision, safepoint placement & strip-mining, statepoint/stackmap rewriting & GC liveness, partial escape analysis, `@local!` finalizer removal, object reuse, alias analysis, generic intrinsic optimization, devirtualization, runtime lowering, Wasm JSPI roots, and scalar/loop optimizations — we proved **28 Z3 SMT soundness & IR-transformation refinement theorems** (plus **10/10 negative-control mutants caught**) and identified **8 concrete defects** in the real C++ pass implementations (**5 high-severity default-enabled miscompilation bugs**, **2 medium-severity flag-gated soundness/reliability defects**, and **1 low-severity inverted-return dead-code defect**).

| # | Severity | Scope | Location (`file:line`) | Summary |
|---|---|---|---|---|
| **1** | **HIGH** | Default pipeline | `llvm_passes/lib/CJBarrierOpt.cpp:446-464` (line 451) | `BarrierNeed::scanPathLoop` ignores `false` return of `scanPreForSafepoint` -> unsound ZGC write-barrier elision across safepoint |
| **2** | **HIGH** | Default pipeline | `llvm_passes/lib/CJBarrierOpt.cpp:715-734, 855-925, 1044-1089` | `hasProvenNonHeapDestination` + `hasGlobalOrArgumentOrigin` misclassify AS0 `CallInst`/`LoadInst`/`IntToPtr` as proven stack -> strips ZGC barriers on global/heap slots (+ missing `VectorType` in `containsRefInStruct`/`containsRefInArray`, wrong `F->getFunctionType()` in `argumentCheck`) |
| **3** | **HIGH** | Default pipeline (3 sub-bugs) | `llvm_passes/lib/Analysis/CJFunctionVarLifeTime.cpp:55-84`; `llvm_passes/lib/Transforms/Scalar/CJObjectReuseOpt.cpp:364, 387, 540` | Missing loop-backedge liveness extension (3A), inverted `{idx, 0}` empty interval on write-only objects (3B), wrong index checked in `HaveBeenReplacedIndex` (3C) -> live object storage overwritten across iterations |
| **4** | **HIGH** | Default pipeline (4 sub-bugs) | `llvm_passes/lib/CJAliasAnalysis.cpp:86, 106-136, 206-215` | `checkHeapMallocAlias` returns `NoAlias` across loop iterations via `DT->dominates` (4A); non-`"ea_val"` AS1-cast `AllocaInst` returns `NoAlias` against itself (4B); missing `MaxLookup == 0` guard causes unsigned underflow (4C); `getModRefInfo` returns `NoModRef` for safepoint-capable `cj-heapmalloc` (4D) |
| **5** | **HIGH** | Default pipeline | `llvm_passes/lib/Transforms/Scalar/CJGenericIntrinsicOpt.cpp:184-191, 315` | `isStackToStackCopy` checks only `!isGCPointerType` (AS0) instead of `isa<AllocaInst>` -> lowers global/argument generic ref barriers to raw `llvm.memcpy`, dropping ZGC barriers |
| **6** | **MEDIUM** | Flag-gated (`-cj-tsan`) | `llvm_passes/lib/Transforms/Instrumentation/CJThreadSanitizer.cpp:155-235` | `rewriteAtomic` replaces managed AS1 atomic ref ops with `__tsan_atomic64_*` via `ptrtoint`/`inttoptr`, dropping ZGC barriers and violating `CJIRInvariantVerifier` Invariant C |
| **7** | **MEDIUM** | Flag-gated (`-cj-agg-safepoint`) | `llvm_passes/lib/PlaceSafepoints.cpp:524-545` | Integer division by zero (`TrueInt / FalseInt`, `FalseInt / TrueInt`) when a `!prof` weight is `0`; heuristic backedge safepoint elision on non-binding profile metadata |
| **8** | **LOW** | Default pipeline (missed opt) | `llvm_passes/lib/InsertCJTBAA.cpp:74-88` (line 87) | `getMallocType` returns `TBAAUnit.SrcTy == nullptr` (inverted boolean), preventing direct TBAA tagging on `cj_malloc_object` / `cj_malloc_array` |

---

## Detailed Bug Analyses & Counterexamples

### Bug 1 — `CJBarrierOpt`: Unsound Write-Barrier Elision Across Safepoint (`BarrierNeed::scanPathLoop`)
- **Severity**: HIGH (miscompilation — missing ZGC write barrier on post-safepoint store to previously allocated object)
- **Exact Anchor**: [`llvm_passes/lib/CJBarrierOpt.cpp:446-464`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/CJBarrierOpt.cpp#L446-L464) (defect at line 451; caller `scanSuccPath` at lines 393-410; callee `scanPreForSafepoint` at lines 479-494)
- **Root Cause**:
  `BarrierNeed::run()` computes whether any path from an allocation `Begin` to a reference store `End` crosses a GC safepoint using a LIFO `SetVector` worklist (`pop_back_val()`). When `scanSuccPath(BB)` encounters a successor inside a loop `CurLoop`, it invokes `scanPathLoop(CurLoop)`:
  ```cpp
  void scanPathLoop(Loop *CurLoop) {
    bool IsSafepointLoop = false;
    for (auto BB : CurLoop->getBlocks()) {
      IsSafepointLoop |= BBSafepointMaps[BB];
    }
    scanPreForSafepoint(CurLoop->getHeader(), IsSafepointLoop, CurLoop); // <-- BUG: return value ignored!
    for (auto BB : CurLoop->getBlocks()) {
      BBSafepointFlow[BB] = IsSafepointLoop;
      Worklist.insert(BB);
    }
    ...
  }
  ```
  `scanPreForSafepoint` returns `false` early as soon as it encounters ANY reachable outside predecessor of `CurLoop->getHeader()` that is not yet present in `BBSafepointFlow`. Unlike `calculateSafepoint` (lines 472-475), `scanPathLoop` **ignores the `false` return value** and unconditionally records `BBSafepointFlow[BB] = IsSafepointLoop` (`false`) for every block in `CurLoop`. Subsequent blocks and `End` read `BBSafepointFlow[Header] == false`, and `BarrierNeed::run()` returns `false` ("no safepoint between `Begin` and `End`"), causing `optFreshHeapRefBarrier` / `optFreshHeapRefStore` to attach `!cj.barrier.elided`.
- **Concrete LLVM IR Counterexample**:
  ```llvm
  define void @bug1_diamond_before_loop(i1 %cond, ptr addrspace(1) %val) gc "cangjie" {
  entry:
    %obj = call ptr addrspace(1) @CJ_MCC_NewObject(ptr @Foo.ti, i32 24)
    br i1 %cond, label %slow_path, label %fast_path
  slow_path:
    call void @gc_safepoint_callee()      ; GC safepoint (can flip phase / age %obj)
    br label %loop.header
  fast_path:
    br label %loop.header                 ; no safepoint
  loop.header:
    ; Worklist pushes [slow_path, fast_path], pops fast_path first ->
    ; scanPathLoop runs before slow_path is in BBSafepointFlow ->
    ; scanPreForSafepoint returns false -> line 451 commits false!
    %slot = getelementptr i8, ptr addrspace(1) %obj, i64 8
    call void @llvm.cj.gcwrite.ref(ptr addrspace(1) %val, ptr addrspace(1) %obj, ptr addrspace(1) %slot)
    %again = call i1 @leaf_cond()
    br i1 %again, label %loop.header, label %exit
  exit:
    ret void
  }
  ```
- **Z3 Formal Witness**: Verified SAT by `witness_bug1_barrier_opt_scan_path_loop` in `run.py` (`sp_slow=True, sp_fast=False, sp_loop=False, slow_visited_first=False`).
- **Fix**: Check `if (!scanPreForSafepoint(CurLoop->getHeader(), IsSafepointLoop, CurLoop)) return;` in `scanPathLoop` (and defer committing `BBSafepointFlow` / re-enqueue until all reachable outside predecessors of `CurLoop->getHeader()` have been processed, or replace the ad-hoc traversal with a monotone fixed-point BFS/worklist over `BBSafepointFlow` starting from `BeginBB`).

---

### Bug 2 — `CJBarrierOpt`: AS0 Non-Alloca Pointers Misclassified as Local Stack (`hasProvenNonHeapDestination` & `hasGlobalOrArgumentOrigin`)
- **Severity**: HIGH (miscompilation — strips ZGC read/write barriers on global static roots or AS0-aliased heap fields)
- **Exact Anchor**:
  - [`llvm_passes/lib/CJBarrierOpt.cpp:869-888`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/CJBarrierOpt.cpp#L869-L888) (`hasGlobalOrArgumentOrigin`, `hasProvenNonHeapDestination`)
  - [`llvm_passes/lib/CJBarrierOpt.cpp:715-723`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/CJBarrierOpt.cpp#L715-L723) (`optNativeStackAccess`)
  - [`llvm_passes/lib/CJBarrierOpt.cpp:895-930`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/CJBarrierOpt.cpp#L895-L930) (`optStructBarrier`)
  - Secondary bugs in same file:
    - [`llvm_passes/lib/CJBarrierOpt.cpp:732`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/CJBarrierOpt.cpp#L732): `argumentCheck` checks `CB->getFunctionType() != F->getFunctionType()` using outer `F` instead of recursive `Callee`.
    - [`llvm_passes/lib/CJBarrierOpt.cpp:1044-1089`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/CJBarrierOpt.cpp#L1044-L1089): `containsRefInStruct` / `containsRefInArray` omit `VectorType` handling (unlike `CJBarrierSplit.cpp:102`), so standalone `cj-barrier-opt` can strip struct barriers containing `<2 x ptr addrspace(1)>`.
- **Root Cause**:
  `hasProvenNonHeapDestination(Dst)` returns `true` for **any** pointer whose address space (or `findMemoryBasePointer` address space) is `0` — not solely `AllocaInst`. Meanwhile `hasGlobalOrArgumentOrigin(Ptr)` only walks `GlobalValue`, `Argument`, `GEP`, `GlobalAlias`, `PHI`, `Select`, and `IntToPtr` of direct `PtrToInt(Global/Arg)` arithmetic; it hits `default: return false;` for `CallInst`, `LoadInst`, and `IntToPtr(LoadInst)`.
  Consequently, any AS0 pointer obtained from a helper `CallInst` or `LoadInst` that addresses a global static root (or an AS0-cast managed field) satisfies `IsFieldNotGV == true` AND `IsFieldNonHeap == true`, causing `optNativeStackAccess` to tag `!cj.plain.slot` and `optStructBarrier` to lower `cj.gcread.ref` / `cj.gcwrite.ref` to barrier-free plain loads/stores!
- **Concrete LLVM IR Counterexample**:
  ```llvm
  declare ptr @get_static_root_slot() ; returns address of a global ref root in AS0

  define void @bug2_as0_call_drops_barrier(ptr addrspace(1) %new_val) gc "cangjie" {
    %raw = call ptr @get_static_root_slot()
    %slot = addrspacecast ptr %raw to ptr addrspace(1)
    ; hasProvenNonHeapDestination(%slot) == true (AS0 base %raw)
    ; hasGlobalOrArgumentOrigin(%slot) == false (CallInst hits default: false)
    ; -> optStructBarrier replaces this with a bare `store` with NO ZGC barrier!
    call void @llvm.cj.gcwrite.ref(ptr addrspace(1) %new_val, ptr addrspace(1) null, ptr addrspace(1) %slot)
    ret void
  }
  ```
- **Z3 Formal Witness**: Verified SAT by `witness_bug2_barrier_opt_as0_nonheap` in `run.py` (`origin=3 [CALL_AS0], points_to_gc_root_or_heap=True`).
- **Fix**: Replace the open-world negation (`AS0 && !hasGlobalOrArgumentOrigin`) with a closed-world positive proof (`isProvenLocalAlloca(Dst)` that returns `true` ONLY when every reaching underlying base across GEPs/casts/PHIs/selects is an `AllocaInst`!). Also compare `Callee->getFunctionType()` at line 732 and handle `VectorType` in `containsRefInStruct`/`containsRefInArray`.

---

### Bug 3 — `CJFunctionVarLifeTime` + `CJObjectReuseOpt`: Three Soundness Defects in Live-Interval Computation and Reuse
- **Severity**: HIGH (miscompilation — live stack/heap object storage overwritten while still live across loop iterations or write-only intervals)
- **Exact Anchors**:
  - **3A**: [`llvm_passes/lib/Analysis/CJFunctionVarLifeTime.cpp:55-84`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/Analysis/CJFunctionVarLifeTime.cpp#L55-L84)
  - **3B**: [`llvm_passes/lib/Analysis/CJFunctionVarLifeTime.cpp:71-81`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/Analysis/CJFunctionVarLifeTime.cpp#L71-L81) + [`llvm_passes/lib/Transforms/Scalar/CJObjectReuseOpt.cpp:364, 387-388`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/Transforms/Scalar/CJObjectReuseOpt.cpp#L364-L388)
  - **3C**: [`llvm_passes/lib/Transforms/Scalar/CJObjectReuseOpt.cpp:537-542`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/Transforms/Scalar/CJObjectReuseOpt.cpp#L537-L542) (line 540)
- **Root Causes**:
  - **3A (Missing Loop-Backedge Extension)**: `analysisLiveInterval` linearizes instructions in RPO order and sets `LiveEnd` to the highest `InstrsToIndex[Use]` of a `ModRefInfo::Ref` user, **never extending live intervals to the backedge of enclosing loops** when a variable defined outside (or earlier in) a loop is read inside the loop. If `%objA` is defined in `entry` (idx 2), read at the top of `loop` (idx 12), and `%objB` is initialized and used later in `loop` (idx 15..17) before the backedge (idx 20), `%objA`'s computed interval `[2, 12]` appears disjoint from `%objB`'s `[15, 17]`. `CJObjectReuseOpt` reuses `%objA`'s memory for `%objB`, so iteration 1 overwrites `%objA` and iteration 2 reads `%objB`'s bytes through `%objA`!
  - **3B (Inverted Empty Interval `{idx, 0}`)**: If a variable has no user with `ModRefInfo::Ref` (e.g., write-only or only modified via store/memset), `analysisLiveInterval` does not insert it into `SSAVarToLiveInterval`. In `CJObjectReuseOpt.cpp:364`, `operator[]` default-constructs `{0, 0}`, and line 387 unconditionally sets `CJVarLiveInterval.first = LifeTimeResult.InstrsToIndex[CJVar]`, storing an inverted interval `{idx, 0}` (`first > second`). The overlap test `A.first <= B.second && B.first <= A.second` evaluates `B.first <= 0` as `false` against every valid overlapping interval `B`, allowing `A`'s later writes to clobber `B`.
  - **3C (Wrong Index in `HaveBeenReplacedIndex`)**: Line 540 checks `if (HaveBeenReplacedIndex.count(ReplacerIndex))` instead of `BeReplacedIndex`, allowing a single `BeReplacedCB` to be rewritten multiple times if IR textual order differs from dominance order.
- **Z3 Formal Witness**: Both 3A and 3B verified SAT by `witness_bug3_lifetime_backedge_and_inverted_interval` in `run.py`.
- **Fix**:
  - Extend `LiveEnd` to `max(LiveEnd, InstrsToIndex[LatchTerminator])` for every loop whose header is dominated by `def` and contains any use of the variable (standard Poletto/Wimmer linear-scan loop-end extension).
  - Include `ModRefInfo::Mod` users in `LiveEnd` and refuse reuse if `CJVarLiveInterval.second < CJVarLiveInterval.first`.
  - Check `if (HaveBeenReplacedIndex.count(BeReplacedIndex))` at line 540 (as well as checking `ReplacerIndex` outside the inner loop).

---

### Bug 4 — `CJAliasAnalysis`: Four Soundness & Termination Defects (`NoAlias` Across Loop Iterations, Non-`"ea_val"` Alloca, Unbounded Recursion, `NoModRef` on Safepoint)
- **Severity**: HIGH (miscompilation — unsound `NoAlias` / `NoModRef` breaks MemorySSA, GVN, LICM, DSE, and LoopVectorize)
- **Exact Anchors**:
  - **4A**: [`llvm_passes/lib/CJAliasAnalysis.cpp:106-116`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/CJAliasAnalysis.cpp#L106-L116) (`checkHeapMallocAlias`)
  - **4B**: [`llvm_passes/lib/CJAliasAnalysis.cpp:130-136`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/CJAliasAnalysis.cpp#L130-L136) (`isPEADegradedAlloca` vs `CJRuntimeLowering.cpp:2130`)
  - **4C**: [`llvm_passes/lib/CJAliasAnalysis.cpp:86`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/CJAliasAnalysis.cpp#L86) (`isGCPointerOrGlobalBase(V, --MaxLookup)`)
  - **4D**: [`llvm_passes/lib/CJAliasAnalysis.cpp:206-215`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/CJAliasAnalysis.cpp#L206-L215) (`CJAAResult::getModRefInfo`)
- **Root Causes**:
  - **4A (Cross-Iteration Loop `NoAlias`)**: `checkHeapMallocAlias` returns `AliasResult::NoAlias` whenever `CB` has `"cj-heapmalloc"` and `DT->dominates(I, CB)`. In LLVM's AliasAnalysis contract, `alias(A, B)` must hold **across all dynamic loop iterations** (which is why upstream `BasicAA` explicitly restricts dominance-based no-alias to `isNoAliasCall` objects that cannot escape into a loop-carried PHI!). In:
    ```llvm
    loop:
      %prev = phi ptr addrspace(1) [ %init, %entry ], [ %cur, %loop ]
      %v = load i64, ptr addrspace(1) %prev
      %cur = call ptr addrspace(1) @CJ_MCC_NewObject(ptr @T.ti, i32 24) ; cj-heapmalloc
      store i64 42, ptr addrspace(1) %cur
      br i1 %cond, label %loop, label %exit
    ```
    `DT->dominates(%prev, %cur)` is `true`, so `CJAAResult::alias(%cur, %prev)` returns `NoAlias` — even though in iteration `k+1`, `%prev` is the exact object stored to via `%cur` in iteration `k`!
  - **4B (Missing Non-`"ea_val"` Stack-to-AS1 Alias Exemption)**: `isPEADegradedAlloca` only exempts allocas named `"ea_val"`, yet `CJRuntimeLowering::replaceWithAlloca` (`CJRuntimeLowering.cpp:2130`) and stack-struct `record_mut` receivers create plain `AllocaInst`s cast to `ptr addrspace(1)` without `"ea_val"`. Querying `alias(alloca, loaded_as1_ptr)` hits line 134 and returns `NoAlias` on identical memory!
  - **4C (Unsigned Underflow in `MaxLookup`)**: Line 86 recurses with `--MaxLookup` without checking `if (MaxLookup == 0) return false;` at function entry, wrapping `0` to `0xFFFFFFFF` on deep `cj_gcread_ref` chains or unreachable cycles.
  - **4D (`NoModRef` on GC Safepoint Allocation)**: `getModRefInfo` returns `ModRefInfo::NoModRef` for every `cj-heapmalloc` call against any `NoAlias` location, ignoring that heap allocation is a GC safepoint that reads `TypeInfo` globals and can clear weak references / execute finalizers.
- **Z3 Formal Witness**: 4A and 4B verified SAT by `witness_bug4_alias_analysis_loop_and_alloca` in `run.py`.
- **Fix**: Remove the dominance-only `NoAlias` shortcut in `checkHeapMallocAlias` (or verify `CB` is not in a loop / does not reach `I` along any CFG path); check whether the `AllocaInst` has any `AddrSpaceCastInst` user (not just `"ea_val"` name prefix); add `if (MaxLookup == 0) return false;` at entry to `isGCPointerOrGlobalBase`; do not return `NoModRef` for safepoint-capable `cj-heapmalloc` calls on arbitrary heap/global locations.

---

### Bug 5 — `CJGenericIntrinsicOpt`: `isStackToStackCopy` Drops ZGC Barriers on AS0 Global/Argument Generic Copies
- **Severity**: HIGH (miscompilation — replaces `cj.gcwrite.generic` / `cj.gcread.generic` / `cj.assign.generic` on AS0 globals or arguments with raw `llvm.memcpy`, dropping ZGC reference barriers)
- **Exact Anchor**: [`llvm_passes/lib/Transforms/Scalar/CJGenericIntrinsicOpt.cpp:184-191`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/Transforms/Scalar/CJGenericIntrinsicOpt.cpp#L184-L191) (`isStackToStackCopy`), invoked at line 315 (`processGenericBarrier`) and line 326 (`processAssignGeneric`).
- **Root Cause**:
  ```cpp
  static bool isStackToStackCopy(Value *Src, Value *Dst) {
    Type *DstBaseTy = findMemoryBasePointer(Dst)->getType();
    Type *SrcBaseTy = findMemoryBasePointer(Src)->getType();
    if (!isGCPointerType(SrcBaseTy) && !isGCPointerType(DstBaseTy))
      return true;
    return false;
  }
  ```
  In Cangjie IR, global variables (e.g., `@global_generic_struct`), function pointer arguments, and `LoadInst` results of AS0 pointers ALL have address space `0` (`!isGCPointerType(...) == true`). When `Dst` is `addrspacecast (ptr @global_struct to ptr addrspace(1))` and `Src` is a local `alloca`, both base types are AS0, so `isStackToStackCopy` returns `true` and `lowerToMemcpy` replaces `cj.gcwrite.generic` with bare `llvm.memcpy` — completely dropping ZGC write/read barriers on every reference field inside the generic struct!
- **Concrete LLVM IR Counterexample**:
  ```llvm
  @global_box = global { ptr addrspace(1), i64 } zeroinitializer

  define void @bug5_generic_write_to_global(ptr %local_src, ptr %ti, i32 %sz) gc "cangjie" {
    %dst_as1 = addrspacecast ptr @global_box to ptr addrspace(1)
    %src_as1 = addrspacecast ptr %local_src to ptr addrspace(1)
    ; Both findMemoryBasePointer bases (@global_box, %local_src) are AS0 ->
    ; isStackToStackCopy returns true -> lowered to raw llvm.memcpy (NO ZGC barrier!)
    call void @llvm.cj.gcwrite.generic(ptr addrspace(1) null, ptr addrspace(1) %dst_as1,
                                       ptr addrspace(1) %src_as1, i32 %sz)
    ret void
  }
  ```
- **Z3 Formal Witness**: Verified SAT by `witness_bug5_generic_intrinsic_stack_to_stack_global` in `run.py` (`src_kind=0 [Alloca], dst_kind=1 [GlobalVar], struct_has_ref_field=True`).
- **Fix**: Require `isa<AllocaInst>(findMemoryBasePointer(Src)) && isa<AllocaInst>(findMemoryBasePointer(Dst))` (proving both sides are strictly local stack allocations, never globals, arguments, calls, or loads).

---

### Bug 6 — `CJThreadSanitizer` (Flag-Gated `-cj-tsan`): Strips ZGC Barriers on Managed Atomic Reference Operations
- **Severity**: MEDIUM (flag-gated under `-cj-tsan`, miscompilation when enabled on ZGC managed code)
- **Exact Anchor**: [`llvm_passes/lib/Transforms/Instrumentation/CJThreadSanitizer.cpp:155-235`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/Transforms/Instrumentation/CJThreadSanitizer.cpp#L155-L235) (`rewriteAtomic`)
- **Root Cause**: `rewriteAtomic` rewrites `cj_atomic_load`, `cj_atomic_store`, `cj_atomic_swap`, and `cj_atomic_compare_swap` operating on `ptr addrspace(1)` values into raw `__tsan_atomic64_*` C runtime calls by casting the managed reference via `ptrtoint` / `inttoptr`. This completely bypasses ZGC read/write barriers on atomic reference slots and introduces managed `ptrtoint`/`inttoptr` roundtrips across non-leaf calls (violating `CJIRInvariantVerifier` Invariant C).
- **Fix**: For `ptr addrspace(1)` atomic operations, keep the managed ZGC atomic barrier intrinsic and emit side-channel TSan read/write hooks (`__tsan_read8`/`__tsan_write8`) or dedicated GC-aware TSan runtime helpers.

---

### Bug 7 — `PlaceSafepoints` (Flag-Gated `-cj-agg-safepoint`): Division by Zero on Zero `!prof` Weights
- **Severity**: MEDIUM (flag-gated under `-cj-agg-safepoint`, compiler SIGFPE abort + unsound safepoint omission)
- **Exact Anchor**: [`llvm_passes/lib/PlaceSafepoints.cpp:524-545`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/PlaceSafepoints.cpp#L524-L545) (lines 540 and 542)
- **Root Cause**:
  ```cpp
  if (L->contains(TrueBB)) {
    if ((TrueInt / FalseInt) < 1000)
        return true;
  } else if ((FalseInt / TrueInt) < 1000) {
    return true;
  }
  ```
  LLVM `!prof` `branch_weights` legitimately allow `0` weights (e.g., `!{!"branch_weights", i32 1000, i32 0}` from static heuristics or cold exits). Dividing by `FalseInt` or `TrueInt` without a non-zero check triggers `SIGFPE` (integer division by zero). Furthermore, eliding a loop backedge safepoint solely on non-binding profile metadata violates guaranteed bounded time-to-safepoint (TTSP) if runtime iteration counts exceed profile estimates.
- **Fix**: Guard denominator `!= 0` (use multiplication `uint64_t(TrueInt) < 1000ULL * uint64_t(FalseInt)`), and rely on provable SCEV trip-count bounds / strip-mining rather than profile heuristics for backedge safepoint elision.

---

### Bug 8 — `InsertCJTBAA`: Inverted Return Value in `getMallocType`
- **Severity**: LOW (missed optimization / dead-code logic error, no soundness violation)
- **Exact Anchor**: [`llvm_passes/lib/InsertCJTBAA.cpp:74-88`](file:///root/cj_build/wt_010_cjcj/llvm_passes/lib/InsertCJTBAA.cpp#L74-L88) (line 87)
- **Root Cause**:
  ```cpp
  TypeInfo TI(GV);
  TBAAUnit.SrcTy = TI.getLayoutType();
  return TBAAUnit.SrcTy == nullptr;   // <-- INVERTED: should be `!= nullptr`!
  ```
  When `TI.getLayoutType()` succeeds (`SrcTy != nullptr`), `getMallocType` returns `false`, causing `prepareCJTBAA` to treat `getSrcTyAndOffset` as failed and skip TBAA insertion; conversely when `SrcTy == nullptr`, it returns `true`.
- **Fix**: Change line 87 to `return TBAAUnit.SrcTy != nullptr;`.

---

## Verified Sound Pass Invariants (28 Z3 SMT UNSAT Theorems)

In addition to the defects above, our formal suite (`run.py`) proved **28 Z3 SMT soundness & IR-transformation refinement theorems** covering the core sound mechanisms across `llvm_passes/`:

1. **ZGC Barrier & Color Bitmasks (7 theorems)**:
   - 64-bit ZGC colored-pointer address extraction, fast-path XOR/mask check, healing idempotence, and load-good vs store-good phase separation (`CJBarrierOpt`, `CJRuntimeLowering`).
   - `CJBarrierSplit` exact complete & disjoint byte-interval partitioning of struct reference fields vs scalar `memcpy` gaps.
   - `CJBarrierOpt` static-ref SCCP lattice (`Unknown < Const < Overdefined`) commutativity, associativity, idempotence, monotonicity, and distinct-constant rejection.
   - `CJBarrierOpt` heap ref read CSE soundness (object identity + GC color epoch preservation without intervening safepoint/clobber).
   - `CJBarrierOpt::rangesDisjoint` overflow-safe 64-bit byte-interval disjointness.
   - `CJBarrierOpt::propagateManagedHeapSlotMetadata` GFP+LFP grounding soundness (pure self-cycles never marked `!cj.heap.slot`).
   - `CJFinalFieldCSE` scalar final-field value invariance across ZGC relocation safepoints.
2. **Safepoints, Statepoints, StackMaps, Liveness, Wasm Roots (10 theorems)**:
   - `PlaceSafepoints` strip-mining modular bisimulation over both `BitVec(32)` and `BitVec(64)` for `SLE` (no `INT_MAX` wrap, exact remaining distance conservation, bounded TTSP `<= C`) and `NE` with `2^k` step alignment.
   - `CJRewriteStatepoint::BDVState` lattice (`Unknown < Base(b) < Conflict`) algebraic laws & conflict detection.
   - Derived-pointer base relocation interior-offset preservation (`d' - base' == d - base`) over arbitrary 64-bit displacement `delta`.
   - `GCWrite::covers` complete alloca reference-slot initialization coverage.
   - `hasCompatibleSRetLayout` word-level GC-mask and size compatibility between caller slot and callee `sret`.
   - `CJGCLiveAnalysis` backward fixed-point liveness preservation across loop safepoints.
   - `CJWasmRoots::emitFiberStackChecks` 32-bit unsigned wraparound-safe JSPI fiber stack guard equivalence (`Diff >u UsableSpan <=> true underflow`).
3. **PEA, `@local!`, Devirtualization, Runtime Lowering, Scalar/Loop Opts (11 theorems)**:
   - `CJPartialEscapeAnalysis::EscapeInfo` 64-bit bit-packing lossless round-trip.
   - `CJPartialEscapeAnalysis` cold materialization field equivalence & `isFinalizableAllocation` non-promotion invariant.
   - `CJInsertRemoveLocalFinalizer` dead-out frontier **exactly-once** `RemoveLocalFinalizer` execution on every path.
   - `CJRuntimeLowering::replaceNewArray` 64-bit overflow-free aligned size computation & `@local!` arena isolation (`IsLocalArray => !fast_tlab`).
   - `CJSpecificOpt::inlineUpdateVMTFastPath` bitmask `(flag & 0x06) == 0x06` exactness.
   - `CJDevirtualOpt` Liskov substitution soundness for contravariant `CFunc` parameter / covariant return subtyping.
   - `CJSpecificOpt::inferGCLeaf` bottom-up DAG transitive instruction (`<= 256`) and stack frame (`<= 2048`) bounds.
   - `CJWideMulOpt` 64-bit schoolbook low-half identity over `BitVec(64)`.
   - `CJFrontendLoopOpt::foldCheckedSum` 128-bit affine overflow-check equivalence to step-by-step `i64 sadd.with.overflow`.
   - `CJSimpleRangeAnalysis::emitBoundsCheckGuard` overflow-checked `uadd_with_overflow` loop bounds-check versioning over `BitVec(64)`.
   - `CJLoopFloatOpt` exact IEEE-754 integer precision `< 2^53` & `CJAllocationSizeCheck` 64-bit multiplication overflow rejection.

## Negative-Control Mutant Verification (10/10 Caught)

All 10 negative-control mutants in `run.py` — dropping the safepoint guard in barrier CSE, using `C` instead of `C-1` in `SLE` strip-mining (BV32 & BV64), dropping `BDVState::Conflict`, dropping `isFinalizableAllocation` in PEA, dropping edge removal in `LocalFinalizer`, dropping `IsLocalArray` in `replaceNewArray`, flipping `CFunc` parameter variance to covariant in `CJDevirtualOpt`, dropping `uadd_with_overflow` in `emitBoundsCheckGuard`, and dropping the conservative frame bound in `emitFiberStackChecks` — are reliably caught with concrete Z3 SAT counterexamples.
