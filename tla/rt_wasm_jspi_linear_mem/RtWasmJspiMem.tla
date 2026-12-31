--------------------------- MODULE RtWasmJspiMem ---------------------------
(*
 * Formal TLA+ specification of the pure-Cangjie Wasm32 runtime (`packages/rt_wasm/`):
 *   1. 64 KiB linear-memory page growth (`newChunk` / `cjw_selfhost_memory_grow` /
 *      `cjw_selfhost_memory_size`), OOM boundary, and `I-SLACK` allocation invariant
 *      (`wasm_heap.cj`, `wasm_atomics.cj`).
 *   2. Shadow-stack (`__cj_root_top` / `WORKER_ROOT`) & `__stack_pointer` discipline
 *      across normal execution, exception throw/catch unwinding, and JSPI fiber
 *      suspend / resume / async-rejection (`wasm_eh_reactor_jspi.cj`,
 *      `asm/wasm_eh_jspi.cj`, `wasm_roots.cj`).
 *   3. `wasm32-wasi` threads (`cjw_threads == "on"`): `.tbss.cjw_worker` TLS fiber
 *      isolation, STW world-stop safepoint barrier (`cjw_world_stop` /
 *      `cjw_park_activity` / `cjw_restore_activity`), and atomic wait/notify mutex
 *      (`CJ_MCC_MutexLock` / `CJ_MCC_MutexUnlock` / `MTX_SEQ_OFF` /
 *      `memory.atomic.wait32` / `memory.atomic.notify`, `wasm_threads.cj`,
 *      `asm/wasm_worker.cj`).
 *
 * Nine negative-control switches (`CTRL_*`) reproduce both synthetic regressions
 * and real source-audit findings (FIND-1..FIND-4) discovered in `packages/rt_wasm/`.
 *)
EXTENDS Naturals, FiniteSets

CONSTANTS
    LimitPages,                 \* Max linear memory pages (models 65536-page 4 GiB cap)
    MaxSeq,                     \* Max mutex unlock sequence number (bounds finite exploration)
    CTRL_WRAP_MEMSIZE,          \* FIND-1: sbrk(0)>>16 wraps LimitPages to 0 in cjw_selfhost_memory_size
    CTRL_SKIP_ISLACK,           \* Drop +1 I-SLACK in cjw_heap_alloc (cell <= reqSize)
    CTRL_STALE_HOST_SP,         \* FIND-2: cjw_fiber_resume_unwind restores stale savedHostSP on async reject
    CTRL_STEAL_EXC,             \* FIND-3: enterFiberEx(..., true) steals unrelated host inFlightException
    CTRL_LEAK_ROOT_ON_UNWIND,   \* Omit WORKER_ROOT reset/restore in destroyFiberEx unwind path
    CTRL_SHARED_ACTIVE_FIBER,   \* FIND-4: process-global g_activeFiber races across workers (threads=ON)
    CTRL_GC_NO_STW_WAIT,        \* cjw_world_stop enters GC without waiting for all workers to park
    CTRL_OMIT_SEQ_INC,          \* CJ_MCC_MutexUnlock omits MTX_SEQ_OFF fetch_add before notify
    CTRL_OMIT_NOTIFY            \* CJ_MCC_MutexUnlock omits cjw_notify_word after unlock

Workers == {1, 2}

VARIABLES
    scenario,           \* "mem_jspi" | "threads_sync"
    \* --- Linear memory & allocator state ---
    memPages,           \* Current Wasm linear memory pages in 1..LimitPages
    heapMax,            \* Highest page committed to a CjwChunk (0..LimitPages)
    gcMemEnd,           \* Page limit sampled by collectLocked (0..LimitPages)
    allocSlackOk,       \* TRUE iff every allocation satisfied cell > reqSize (I-SLACK)
    \* --- Host & JSPI fiber stack / shadow-root / EH state ---
    hostFrameDepth,     \* Live linear-stack frame depth on host (0 or 1)
    hostSP,             \* Live __stack_pointer on host (10 = base, 8 = deeper frame)
    hostCatch,          \* TRUE while host is inside an active catch handler
    hostExc,            \* Host context inFlightException (0 or 1)
    fiberState,         \* "none" | "running" | "suspended"
    fiberSavedHostSP,   \* fiber->hostSP saved at create/resume (0, 8, or 10)
    fiberRootDepth,     \* Shadow root frames pushed inside fiber (0 or 1)
    fiberExc,           \* Fiber context inFlightException (0 or 1)
    curRootTop,         \* Active WORKER_ROOT depth on Worker 1 (0..2)
    parkedRootTop,      \* Saved host parkedTop depth during fiber execution (0..1)
    \* --- Multi-worker threads (`threads=ON`), STW GC, & futex mutex state ---
    wPc,                \* [Workers -> pc string]
    wActive,            \* [Workers -> {0, 1}] (CjwExecContext.activeDepth)
    wWaitSeq,           \* [Workers -> 0..MaxSeq] (seq observed by CJ_MCC_MutexLock)
    wFiber,             \* [Workers -> {0, 1, 2}] (true logical fiber running on worker w)
    observedFiber,      \* [Workers -> {0, 1, 2}] (active fiber observed by checkFiberStack on w)
    mtxState,           \* 0 (unlocked) | 4 (locked)
    mtxOwner,           \* 0 | 1 | 2
    mtxSeq,             \* 0..MaxSeq (MTX_SEQ_OFF)
    stopping,           \* 0 | 1 (g_stopping)
    gcInProgress        \* BOOLEAN (g_inGc)

vars == <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
          hostFrameDepth, hostSP, hostCatch, hostExc,
          fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
          curRootTop, parkedRootTop,
          wPc, wActive, wWaitSeq, wFiber, observedFiber,
          mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

Init ==
    /\ scenario \in {"mem_jspi", "threads_sync"}
    /\ memPages = 1
    /\ heapMax = 1
    /\ gcMemEnd = 1
    /\ allocSlackOk = TRUE
    /\ hostFrameDepth = 0
    /\ hostSP = 10
    /\ hostCatch = FALSE
    /\ hostExc = 0
    /\ fiberState = "none"
    /\ fiberSavedHostSP = 0
    /\ fiberRootDepth = 0
    /\ fiberExc = 0
    /\ curRootTop = 0
    /\ parkedRootTop = 0
    /\ wPc = [w \in Workers |-> "idle"]
    /\ wActive = [w \in Workers |-> 1]
    /\ wWaitSeq = [w \in Workers |-> 0]
    /\ wFiber = [w \in Workers |-> 0]
    /\ observedFiber = [w \in Workers |-> 0]
    /\ mtxState = 0
    /\ mtxOwner = 0
    /\ mtxSeq = 0
    /\ stopping = 0
    /\ gcInProgress = FALSE

\* ============================================================================
\* Scenario 1: Linear Memory Growth, I-SLACK, JSPI Suspend/Resume/Reject & EH
\* ============================================================================

MemGrowChunk ==
    /\ scenario = "mem_jspi"
    /\ memPages < LimitPages
    /\ memPages' = memPages + 1
    /\ heapMax' = memPages + 1
    /\ gcMemEnd' = IF CTRL_WRAP_MEMSIZE /\ (memPages + 1 = LimitPages)
                   THEN 0 ELSE memPages + 1
    /\ UNCHANGED <<scenario, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wPc, wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

AllocObject ==
    /\ scenario = "mem_jspi"
    /\ allocSlackOk
    /\ allocSlackOk' = IF CTRL_SKIP_ISLACK THEN FALSE ELSE TRUE
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wPc, wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

HostPushFrame ==
    /\ scenario = "mem_jspi"
    /\ fiberState \in {"none", "suspended"}
    /\ hostFrameDepth = 0
    /\ hostFrameDepth' = 1
    /\ hostSP' = 8
    /\ curRootTop' = 1
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   parkedRootTop,
                   wPc, wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

HostPopFrame ==
    /\ scenario = "mem_jspi"
    /\ fiberState \in {"none", "suspended"}
    /\ hostFrameDepth = 1
    /\ hostFrameDepth' = 0
    /\ hostSP' = 10
    /\ curRootTop' = 0
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   parkedRootTop,
                   wPc, wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

HostEnterCatch ==
    /\ scenario = "mem_jspi"
    /\ fiberState \in {"none", "suspended"}
    /\ ~hostCatch
    /\ hostCatch' = TRUE
    /\ hostExc' = 1
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wPc, wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

HostEndCatch ==
    /\ scenario = "mem_jspi"
    /\ fiberState \in {"none", "suspended"}
    /\ hostCatch
    /\ hostCatch' = FALSE
    /\ hostExc' = 0
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wPc, wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* cjw_jspi_entry + cjw_fiber_create(hostSP)
FiberEnter ==
    /\ scenario = "mem_jspi"
    /\ fiberState = "none"
    /\ fiberState' = "running"
    /\ fiberSavedHostSP' = hostSP
    /\ parkedRootTop' = curRootTop
    /\ curRootTop' = 0
    /\ fiberRootDepth' = 0
    /\ fiberExc' = 0
    /\ wFiber' = [wFiber EXCEPT ![1] = 1]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   wPc, wActive, wWaitSeq, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* Fiber pushes a shadow-stack CjwRootFrame
FiberPushRoot ==
    /\ scenario = "mem_jspi"
    /\ fiberState = "running"
    /\ fiberRootDepth = 0
    /\ fiberRootDepth' = 1
    /\ curRootTop' = 1
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberExc, parkedRootTop,
                   wPc, wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* Fiber pops its shadow-stack CjwRootFrame on normal return
FiberPopRoot ==
    /\ scenario = "mem_jspi"
    /\ fiberState = "running"
    /\ fiberRootDepth = 1
    /\ fiberExc = 0
    /\ fiberRootDepth' = 0
    /\ curRootTop' = 0
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberExc, parkedRootTop,
                   wPc, wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* CJ_MCC_ThrowException inside fiber
FiberThrow ==
    /\ scenario = "mem_jspi"
    /\ fiberState = "running"
    /\ fiberExc = 0
    /\ fiberExc' = 1
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth,
                   curRootTop, parkedRootTop,
                   wPc, wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* cjw_fiber_import + cjw_fiber_suspend
FiberSuspend ==
    /\ scenario = "mem_jspi"
    /\ fiberState = "running"
    /\ fiberState' = "suspended"
    /\ curRootTop' = parkedRootTop
    /\ wFiber' = [wFiber EXCEPT ![1] = 0]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberSavedHostSP, fiberRootDepth, fiberExc, parkedRootTop,
                   wPc, wActive, wWaitSeq, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* cjw_fiber_resume(fiber, curSP=hostSP) on resolved JSPI promise
FiberResumeOk ==
    /\ scenario = "mem_jspi"
    /\ fiberState = "suspended"
    /\ fiberState' = "running"
    /\ fiberSavedHostSP' = hostSP
    /\ parkedRootTop' = curRootTop
    /\ curRootTop' = fiberRootDepth
    /\ wFiber' = [wFiber EXCEPT ![1] = 1]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberRootDepth, fiberExc,
                   wPc, wActive, wWaitSeq, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* cjw_fiber_resume_unwind(fiber, curSP=hostSP, savedHostSP=fiberSavedHostSP)
\* on asynchronous JSPI promise rejection
FiberResumeReject ==
    /\ scenario = "mem_jspi"
    /\ fiberState = "suspended"
    /\ fiberState' = "running"
    /\ fiberSavedHostSP' =
           IF CTRL_STALE_HOST_SP /\ hostSP <= fiberSavedHostSP
           THEN fiberSavedHostSP
           ELSE hostSP
    /\ parkedRootTop' = curRootTop
    /\ curRootTop' = fiberRootDepth
    /\ hostExc' = IF CTRL_STEAL_EXC /\ hostExc = 1 THEN 0 ELSE hostExc
    /\ fiberExc' = IF CTRL_STEAL_EXC /\ hostExc = 1 THEN 1 ELSE 1
    /\ wFiber' = [wFiber EXCEPT ![1] = 1]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch,
                   fiberRootDepth,
                   wPc, wActive, wWaitSeq, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* cjw_fiber_destroy (normal fiber completion)
FiberExitNormal ==
    /\ scenario = "mem_jspi"
    /\ fiberState = "running"
    /\ fiberRootDepth = 0
    /\ fiberExc = 0
    /\ fiberState' = "none"
    /\ hostSP' = fiberSavedHostSP
    /\ curRootTop' = parkedRootTop
    /\ parkedRootTop' = 0
    /\ fiberSavedHostSP' = 0
    /\ wFiber' = [wFiber EXCEPT ![1] = 0]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostCatch, hostExc,
                   fiberRootDepth, fiberExc,
                   wPc, wActive, wWaitSeq, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* cjw_fiber_destroy_unwind (exception / rejected-JSPI unwind out of fiber)
FiberExitUnwind ==
    /\ scenario = "mem_jspi"
    /\ fiberState = "running"
    /\ fiberExc = 1
    /\ fiberState' = "none"
    /\ hostSP' = fiberSavedHostSP
    /\ curRootTop' = IF CTRL_LEAK_ROOT_ON_UNWIND THEN curRootTop + 1 ELSE parkedRootTop
    /\ parkedRootTop' = 0
    /\ fiberSavedHostSP' = 0
    /\ fiberRootDepth' = 0
    /\ fiberExc' = 0
    /\ wFiber' = [wFiber EXCEPT ![1] = 0]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostCatch, hostExc,
                   wPc, wActive, wWaitSeq, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* ============================================================================
\* Scenario 2: wasm32-wasi Threads (threads=ON) - Mutex Wait/Notify, STW & TLS
\* ============================================================================

\* CJ_MCC_MutexTryLock succeeds (bounded so every lock can unlock within MaxSeq)
MtxTryLockOk(w) ==
    /\ scenario = "threads_sync"
    /\ wPc[w] = "idle"
    /\ wActive[w] = 1
    /\ mtxState = 0
    /\ mtxSeq + (IF wPc[1] = "mtx_notifying" THEN 1 ELSE 0)
              + (IF wPc[2] = "mtx_notifying" THEN 1 ELSE 0) < MaxSeq
    /\ mtxState' = 4
    /\ mtxOwner' = w
    /\ wPc' = [wPc EXCEPT ![w] = "mtx_held"]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wActive, wWaitSeq, wFiber, observedFiber,
                   mtxSeq, stopping, gcInProgress>>

\* CJ_MCC_MutexTryLock fails -> load seq = wasmAtomicLoadU32(MTX_SEQ_OFF)
MtxReadSeq(w) ==
    /\ scenario = "threads_sync"
    /\ wPc[w] = "idle"
    /\ wActive[w] = 1
    /\ mtxState = 4
    /\ wWaitSeq' = [wWaitSeq EXCEPT ![w] = mtxSeq]
    /\ wPc' = [wPc EXCEPT ![w] = "mtx_check"]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wActive, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* Check if (wasmAtomicLoadU64(MTX_STATE_OFF) != 0)
MtxCheckState(w) ==
    /\ scenario = "threads_sync"
    /\ wPc[w] = "mtx_check"
    /\ wActive[w] = 1
    /\ wPc' = [wPc EXCEPT ![w] = IF mtxState # 0 THEN "mtx_wait" ELSE "idle"]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* cjw_wait_word: cjw_park_activity() + memory.atomic.wait32(&seq, expected)
MtxWait(w) ==
    /\ scenario = "threads_sync"
    /\ wPc[w] = "mtx_wait"
    /\ wActive[w] = 1
    /\ wActive' = [wActive EXCEPT ![w] = 0]
    /\ wPc' = [wPc EXCEPT ![w] = IF mtxSeq = wWaitSeq[w] THEN "wait_sleep" ELSE "wait_wake"]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* cjw_restore_activity() after wait32 returns (blocked while stopping == 1)
MtxWakeRestore(w) ==
    /\ scenario = "threads_sync"
    /\ wPc[w] = "wait_wake"
    /\ stopping = 0
    /\ wActive' = [wActive EXCEPT ![w] = 1]
    /\ wPc' = [wPc EXCEPT ![w] = "idle"]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* CJ_MCC_MutexUnlock step 1: clear owner = 0, state = 0
MtxUnlockClear(w) ==
    /\ scenario = "threads_sync"
    /\ wPc[w] = "mtx_held"
    /\ wActive[w] = 1
    /\ mtxOwner = w
    /\ mtxOwner' = 0
    /\ mtxState' = 0
    /\ wPc' = [wPc EXCEPT ![w] = "mtx_notifying"]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wActive, wWaitSeq, wFiber, observedFiber,
                   mtxSeq, stopping, gcInProgress>>

\* CJ_MCC_MutexUnlock step 2: fetch_add(MTX_SEQ_OFF, 1) + cjw_notify_word(&seq, 1)
MtxUnlockNotify(w) ==
    /\ scenario = "threads_sync"
    /\ wPc[w] = "mtx_notifying"
    /\ wActive[w] = 1
    /\ mtxSeq' = IF CTRL_OMIT_SEQ_INC THEN mtxSeq ELSE mtxSeq + 1
    /\ wPc' =
           LET other == IF w = 1 THEN 2 ELSE 1
           IN IF ~CTRL_OMIT_NOTIFY /\ wPc[other] = "wait_sleep"
              THEN [wPc EXCEPT ![w] = "idle", ![other] = "wait_wake"]
              ELSE [wPc EXCEPT ![w] = "idle"]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, stopping, gcInProgress>>

\* Safepoint park on Worker 2 when g_stopping == 1
WorkerSafepointPark(w) ==
    /\ scenario = "threads_sync"
    /\ w = 2
    /\ stopping = 1
    /\ wActive[w] = 1
    /\ wPc[w] \in {"idle", "mtx_check", "mtx_wait", "mtx_held", "mtx_notifying"}
    /\ wActive' = [wActive EXCEPT ![w] = 0]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wPc, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* Safepoint restore on Worker 2 once g_stopping == 0
WorkerSafepointResume(w) ==
    /\ scenario = "threads_sync"
    /\ w = 2
    /\ stopping = 0
    /\ wActive[w] = 0
    /\ wPc[w] \in {"idle", "mtx_check", "mtx_wait", "mtx_held", "mtx_notifying"}
    /\ wActive' = [wActive EXCEPT ![w] = 1]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wPc, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

\* Worker 1 initiates cjw_world_stop()
StwBegin ==
    /\ scenario = "threads_sync"
    /\ wPc[1] = "idle"
    /\ stopping = 0
    /\ ~gcInProgress
    /\ stopping' = 1
    /\ wPc' = [wPc EXCEPT ![1] = "stw_wait"]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, gcInProgress>>

\* Worker 1 enters STW GC once all other workers have activeDepth == 0
StwEnterGc ==
    /\ scenario = "threads_sync"
    /\ wPc[1] = "stw_wait"
    /\ (CTRL_GC_NO_STW_WAIT \/ wActive[2] = 0)
    /\ gcInProgress' = TRUE
    /\ wPc' = [wPc EXCEPT ![1] = "stw_gc"]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq, stopping>>

\* Worker 1 finishes GC and calls cjw_world_resume()
StwResume ==
    /\ scenario = "threads_sync"
    /\ wPc[1] = "stw_gc"
    /\ gcInProgress' = FALSE
    /\ stopping' = 0
    /\ wPc' = [wPc EXCEPT ![1] = "idle"]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wActive, wWaitSeq, wFiber, observedFiber,
                   mtxState, mtxOwner, mtxSeq>>

\* Concurrent workers entering/leaving fibers under threads=ON
\* Tests per-worker TLS vs shared global g_activeFiber (FIND-4)
WorkerFiberEnter(w) ==
    /\ scenario = "threads_sync"
    /\ wPc[w] = "idle"
    /\ wActive[w] = 1
    /\ wFiber[w] = 0
    /\ wFiber' = [wFiber EXCEPT ![w] = w]
    /\ observedFiber' =
           IF CTRL_SHARED_ACTIVE_FIBER
           THEN [u \in Workers |-> w]
           ELSE [observedFiber EXCEPT ![w] = w]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wPc, wActive, wWaitSeq,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

WorkerFiberExit(w) ==
    /\ scenario = "threads_sync"
    /\ wPc[w] = "idle"
    /\ wActive[w] = 1
    /\ wFiber[w] = w
    /\ wFiber' = [wFiber EXCEPT ![w] = 0]
    /\ observedFiber' =
           IF CTRL_SHARED_ACTIVE_FIBER
           THEN [u \in Workers |-> 0]
           ELSE [observedFiber EXCEPT ![w] = 0]
    /\ UNCHANGED <<scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
                   hostFrameDepth, hostSP, hostCatch, hostExc,
                   fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
                   curRootTop, parkedRootTop,
                   wPc, wActive, wWaitSeq,
                   mtxState, mtxOwner, mtxSeq, stopping, gcInProgress>>

Next ==
    \/ MemGrowChunk
    \/ AllocObject
    \/ HostPushFrame
    \/ HostPopFrame
    \/ HostEnterCatch
    \/ HostEndCatch
    \/ FiberEnter
    \/ FiberPushRoot
    \/ FiberPopRoot
    \/ FiberThrow
    \/ FiberSuspend
    \/ FiberResumeOk
    \/ FiberResumeReject
    \/ FiberExitNormal
    \/ FiberExitUnwind
    \/ \E w \in Workers :
        \/ MtxTryLockOk(w)
        \/ MtxReadSeq(w)
        \/ MtxCheckState(w)
        \/ MtxWait(w)
        \/ MtxWakeRestore(w)
        \/ MtxUnlockClear(w)
        \/ MtxUnlockNotify(w)
        \/ WorkerSafepointPark(w)
        \/ WorkerSafepointResume(w)
        \/ WorkerFiberEnter(w)
        \/ WorkerFiberExit(w)
    \/ StwBegin
    \/ StwEnterGc
    \/ StwResume

Spec == Init /\ [][Next]_vars

\* ============================================================================
\* Safety Invariants
\* ============================================================================

TypeOK ==
    /\ scenario \in {"mem_jspi", "threads_sync"}
    /\ memPages \in 1..LimitPages
    /\ heapMax \in 0..LimitPages
    /\ gcMemEnd \in 0..LimitPages
    /\ allocSlackOk \in BOOLEAN
    /\ hostFrameDepth \in 0..1
    /\ hostSP \in {8, 10}
    /\ hostCatch \in BOOLEAN
    /\ hostExc \in {0, 1}
    /\ fiberState \in {"none", "running", "suspended"}
    /\ fiberSavedHostSP \in {0, 8, 10}
    /\ fiberRootDepth \in 0..1
    /\ fiberExc \in {0, 1}
    /\ curRootTop \in 0..2
    /\ parkedRootTop \in 0..1
    /\ mtxState \in {0, 4}
    /\ mtxOwner \in {0, 1, 2}
    /\ mtxSeq \in 0..MaxSeq
    /\ stopping \in {0, 1}
    /\ gcInProgress \in BOOLEAN

\* 1. Linear memory page-grow non-wrap & GC upper bound (violated by CTRL_WRAP_MEMSIZE = FIND-1)
InvMemBounds ==
    /\ memPages <= LimitPages
    /\ gcMemEnd = memPages
    /\ heapMax <= gcMemEnd

\* 2. I-SLACK invariant: cell > reqSize (violated by CTRL_SKIP_ISLACK)
InvAllocSlack ==
    allocSlackOk = TRUE

\* 3. __stack_pointer matches live host frame depth whenever host is active
\*    (violated by CTRL_STALE_HOST_SP = FIND-2)
InvStackPointerBalance ==
    (scenario = "mem_jspi" /\ fiberState = "none") =>
        ((hostFrameDepth = 0 => hostSP = 10) /\ (hostFrameDepth = 1 => hostSP = 8))

\* 4. An active host catch handler's inFlightException is never stolen by async JSPI reject
\*    (violated by CTRL_STEAL_EXC = FIND-3)
InvExceptionIsolation ==
    (scenario = "mem_jspi" /\ hostCatch) => hostExc = 1

\* 5. Shadow-stack (__cj_root_top) frame balance across normal, throw, and JSPI reject
\*    (violated by CTRL_LEAK_ROOT_ON_UNWIND)
InvShadowStackBalance ==
    (scenario = "mem_jspi" /\ fiberState = "none") => curRootTop = hostFrameDepth

\* 6. Per-worker TLS active-fiber isolation under threads=ON
\*    (violated by CTRL_SHARED_ACTIVE_FIBER = FIND-4)
InvTlsFiberIsolation ==
    scenario = "threads_sync" =>
        \A w \in Workers : (wFiber[w] = w) => (observedFiber[w] = w)

\* 7. STW GC mutual exclusion: no non-GC worker is active during gcInProgress
\*    (violated by CTRL_GC_NO_STW_WAIT)
InvStwMutualExclusion ==
    gcInProgress => wActive[2] = 0

\* 8. Atomic mutex mutual exclusion & no lost wakeup in wait32/notify protocol
\*    (violated by CTRL_OMIT_SEQ_INC and CTRL_OMIT_NOTIFY)
InvMutexNoLostWakeup ==
    /\ (mtxState = 4 <=> mtxOwner # 0)
    /\ ~(wPc[1] = "mtx_held" /\ wPc[2] = "mtx_held")
    /\ (mtxState = 0 /\ wPc[1] # "mtx_notifying" /\ wPc[2] # "mtx_notifying") =>
           ~(wPc[1] = "wait_sleep" \/ wPc[2] = "wait_sleep")

=============================================================================
