# Formal Verification & Bug-Hunting Audit: `packages/rt_sched/` M:N Work-Stealing Scheduler & Timer Heap

This suite verifies the pure-Cangjie M:N work-stealing scheduler (`sched_live.cj`, `work_deque.cj`, `standalone.cj`, `cjthread.cj`, `netpoll_live.cj`) and 4-ary min-heap timer engine (`timer_live.cj`) using:

1. **TLA+ (`MnWorkStealTimer.tla` + 10 `.cfg` files)** and an independent **Python BFS model checker (`bfs_mn_worksteal_timer.py`)** covering:
   - Lock-free local runqueue (`runnext` + Chase-Lev/FIFO ring `runqGrab`/`runqPutBatch`/`pushBottom`) + global runqueue batching + idle-P parking/unparking (`SCH_OFF_THR_SEARCH_NUM`, `SCH_NEED_SPINNING`, `SCH_RETRY`, lost-wakeup freedom, work conservation, no double execution).
   - 4-ary timer heap insert / cancel / fire / periodic re-arm / `TimerRelease` heap-lock serialization / concurrent wakeup / shutdown drain (`scheduleTimerExitProc`).
   - `CJT_FLAG_AWAITING_FIRST`, standalone preemption redirection (`dispatchSlot`/`returnFromTask`), OS-thread-bound `SyscallExit`, and `SCHD_TYPE_FOREIGN`/`SCHD_TYPE_EXCLUSIVE` `ParkInForeign`.
2. **Z3 SMT (`check_rt_sched_smt.py`)** proving 32-bit/64-bit circular ring wraparound, 4-ary heap index & bottom-up heapify arithmetic, slab slot non-overlap on POSIX & Windows, and `procNum` bitmask tail sizing + inventory shard bounds (all with negative `[CTRL]` controls).

---

## Real Defects Discovered (`[FIND]`)

[FIND] [FIND-1] Bound-OS-thread `SyscallExit` pushes bound carrier onto unbound idle-thread list, causing permanent deadlock, idle-list corruption, and processor leak (`packages/rt_sched/sched_live.cj:4238-4251`, `sched_live.cj:3501-3547`, `sched_live.cj:5342-5354`).
- **Root cause**: When a CJThread bound to an OS thread via `schedLiveBindOSThread()` (`cjt.CJT_OFF_BOUND_THR = thr`, `thr.THR_OFF_BOUND_CJT = cjt`) enters a blocking syscall (`schedLiveSyscallEnter`), `schmonCheckProcPreempt` retakes its `P`, and `schedLiveSyscallExit` falls back to `schedTrampSyscallExit0`. When `procAlloc(sch, 0)` returns `0` (`sched_live.cj:4239`), `schedTrampSyscallExit0` enqueues `cjt` onto the global queue and calls `threadStop(sch)` (`sched_live.cj:4244`), pushing the bound carrier `thr` onto `SCH_OFF_THR_HEAD_PREV` (`SCH_OFF_THR_FREE_NUM++`).
- **Counterexample trace**:
  1. `cjt` calls `schedLiveBindOSThread()` -> `cjt.BOUND_THR = thrA`, `thrA.BOUND_CJT = cjt`.
  2. `cjt` calls `schedLiveSyscallEnter()` -> `P0` enters `PROC_STATE_SYSCALL`; `schmon` retakes `P0`.
  3. `cjt` calls `schedLiveSyscallExit()` -> `schedTrampSyscallExit0` -> `procAlloc` returns `0` -> pushes `cjt` to `globq`, calls `threadStop(sch)` -> links `thrA` into `SCH_OFF_THR_HEAD_PREV` and sleeps in `threadSleepLoop(thrA)`.
  4. Worker `thrB` dequeues `cjt` (`sched_live.cj:3519`), sees `nextCjt.BOUND_THR == thrA` (`sched_live.cj:3530`), writes `thrA.NEXT_PROC = useP`, and calls `futexSemPost(thrA.SEM)` without removing `thrA` from `SCH_OFF_THR_HEAD_PREV`.
  5. `thrA` wakes from `threadStop(sch)` and calls `processorScheduleLoop()` (`sched_live.cj:4251`), which immediately enters `if (boundCjt != 0u64)` (`sched_live.cj:3502`), detaches and donates `useP` away, and sleeps again in `threadSleepLoop(thrA)`. `cjt` was already removed from `globq` and is **permanently stranded**.
  6. Concurrently, because `thrA` remains on `SCH_OFF_THR_HEAD_PREV`, `threadAlloc()` can pop `thrA` and overwrite `thrA.NEXT_PROC = P2`, leaking `useP` permanently in `PROC_STATE_RUNNING` with `PROC_OFF_THREAD == 0`.
- **Formal witness**: `Find_BoundSyscallExit.cfg` violates `BoundThreadNeverIdleListed`.
- **Fix**: In `schedTrampSyscallExit0`, if `rawReadU64(cjt + CJT_OFF_BOUND_THR) != 0u64`, never call `threadStop(sch)` (never link a bound carrier onto `SCH_OFF_THR_HEAD_PREV`); either sleep directly in `threadSleepLoop(thr)` and then execute `cjt` via `CJThreadExecute` (matching `processorScheduleLoop:3508-3515`), or when `proc != 0` dispatch `cjt` directly on `(thr, proc)` without re-enqueuing and re-donating.

[FIND] [FIND-2] Standalone M:N cooperative & shutdown preemption is dead code because `dispatchSlot` and `returnFromTask` read `cjt + CJT_OFF_THREAD` when `CjRebind` guarantees it is `0` (`packages/rt_sched/standalone.cj:76-100`, `packages/rt_asm/src/asm/x86_64.cj:69-74,126,143,157`, `packages/rt_sched/sched_live.cj:3555,3726-3744,4040-4075`).
- **Root cause**: `CJThreadMcall` / `CJThreadMcallNosave` execute `CjRebind(cur=cjt, dst=cjt0, thr, gslot)` which zeroes `cjt->thread` (`movq $0, LCJT_OFF_THREAD(\cur)`) and sets `cjt0->thread = thr` before entering scheduler trampolines (`schedTrampMpark`, `schedTrampMresched`, `schedTrampMexit`, `schedTrampMraw`, `schedTrampSyscallExit0`). Newly created tasks also have `cjt->thread = 0` (`sched_live.cj:1967`). Yet:
  - `dispatchSlot(tls, cjt)` (`standalone.cj:79`) runs **before** `CJThreadExecute` rebinds `cjt->thread = thr`, so `rawReadU64(cjt + CJT_OFF_THREAD)` is **always `0`**.
  - `returnFromTask(cjt)` (`standalone.cj:91`) runs **after** `CJThreadMcall` cleared `cjt->thread = 0`, so `rawReadU64(cjt + CJT_OFF_THREAD)` is also **always `0`**.
- **Counterexample trace**:
  1. Worker `thr` runs on `cjt0` (`thr.PREEMPT_FLAG = &workerTls.preemptFlag`, `thr.PREEMPT_REQ = &workerTls.pollingWord`).
  2. `processorScheduleLoop` calls `dispatchSlot(tls, nextCjt)` (`sched_live.cj:3555`). `nextCjt->thread` is `0`, so the `if (thr != 0u64)` block at `standalone.cj:80-83` is skipped.
  3. `CJThreadExecute` switches to `nextCjt` using `task = nextCjt + CJT_TLS` as its TLD; `thr.PREEMPT_FLAG` still points to `workerTls`, not `task`.
  4. `schmonCheckProcPreempt` (`sched_live.cj:3726-3744`) or `scheduleProcessorsExitFrom` (`sched_live.cj:4040-4075`) writes `PREEMPT_DO_FLAG` / `1` to `workerTls`, never to `task`. CPU-bound tasks never yield on preemption and `ScheduleExitMode` stalls for 2000ms before hanging in `pthread_join`.
- **Formal witness**: `Find_DispatchSlotPreempt.cfg` violates `PreemptTargetsRunningTask`.
- **Fix**: Read `thr` from `cjt0` (`let cjt0 = rawReadU64(tls + UInt64(TLD_CJTHREAD_OFFSET)); let thr = if (cjt0 != 0u64) { rawReadU64(cjt0 + CJT_OFF_THREAD) } else { 0u64 }`) in `dispatchSlot`, and use `curThread()` (which reads `cjt0->thread`) in `returnFromTask`.

[FIND] [FIND-3] Deterministic self-deadlock on `schedLiveTimerSleep` and `schedSocketPollWait` from `SCHD_TYPE_FOREIGN` / `SCHD_TYPE_EXCLUSIVE` threads (`packages/rt_sched/sched_live.cj:2421-2447,3093-3103`, `packages/rt_sched/timer_live.cj:358,661-686`, `packages/rt_sched/netpoll_live.cj:499-509,729-747`).
- **Root cause**: `schedLiveCJThreadParkInForeign` sets `thr0.THR_OFF_STATE = THR_STATE_PRE_SLEEP` (`sched_live.cj:2430`) **before** invoking `cbFn` (`sched_live.cj:2433`). Both `schedTrampSleepPark` (via `schedLiveTimerNew` -> `wakeTimerPoller`) and `schedTrampPollWaitPark` (via `firstPollWaiter`) call `wakeProcessors(sch, 0, 1)` on the same foreign/exclusive schedule while executing inside `cbFn` on `thr0`. Because `schType != SCHD_TYPE_DEFAULT`, `wakeProcessors` (`sched_live.cj:3096-3098`) spins in `while (memLdU32(thr0 + THR_OFF_STATE, ACQUIRE) == THR_STATE_PRE_SLEEP) { asmCpuPause() }` waiting for `thr0` itself to transition to `THR_STATE_SLEEP`.
- **Counterexample trace**:
  1. Foreign/exclusive thread `thr0` calls `schedLiveTimerSleep(1000)` (or `schedSocketPollWait` as first poll waiter).
  2. `schedLiveCJThreadPark` dispatches to `schedLiveCJThreadParkInForeign(cjt, schedTrampSleepPark, &dur)`.
  3. Line 2430 writes `thr0.THR_OFF_STATE = THR_STATE_PRE_SLEEP`.
  4. Line 2433 calls `schedTrampSleepPark` -> `schedLiveTimerNew` -> `wakeTimerPoller(foreignSch, ddl)` -> `wakeProcessors(foreignSch, 0, 1)`.
  5. Line 3096 spins forever reading `thr0.THR_OFF_STATE == THR_STATE_PRE_SLEEP` on `thr0` itself.
- **Formal witness**: `Find_ForeignTimerParkDeadlock.cfg` violates `NoForeignSelfDeadlock`.
- **Fix**: In `wakeProcessors` (`sched_live.cj:3095`), return immediately if `thr0 == curThread()`, or do not call `wakeProcessors` from `wakeTimerPoller`/`firstPollWaiter` for `SCHD_TYPE_FOREIGN`/`SCHD_TYPE_EXCLUSIVE` (only `wakeSchmon` is needed for foreign timers, and the foreign thread is already awake inside `cbFn`).

[FIND] [FIND-4] Periodic timer head-of-line starvation/deadlock and `TIMER_MODIFYING` abort in `timerTriggerProc` (`packages/rt_sched/timer_live.cj:558-595`).
- **Root cause**: A firing periodic timer `T1` (`period > 0`) stays in the 4-ary heap with its next deadline `next = ddl + period` and status `TIMER_RUNNING` while `TH_OFF_LOCK` is released for its callback (`timer_live.cj:579-586`). If `next <= now`, `T1` remains at root `buf[0]`. Any concurrent `timerTriggerProc` (from `schmon` or a stealing P) inspects `buf[0] = T1`, sees `st == TIMER_RUNNING` (`timer_live.cj:566-571`), and hits `break` (`timer_live.cj:571`) instead of advancing past `T1`, starving every due `TIMER_WAITING` timer `T2` below it in the same heap (and permanently deadlocking if `T1`'s callback waits on an event produced by `T2`, while `timerAnyReadyInSchedule` remains permanently `true`). Similarly, a transient `TIMER_MODIFYING` at `buf[0]` causes `break` instead of spinning/retrying.
- **Counterexample trace**:
  1. Insert periodic timer `TM1` and one-shot timer `TM2` into P0's heap.
  2. Both expire (`due(TM1) = TRUE`, `due(TM2) = TRUE`).
  3. P0 starts `TM1` callback (`TM1.status = TIMER_RUNNING`, `next <= now` remains at heap root, lock released).
  4. P1 (or `schmon`) runs `timerTriggerProc(P0)` to fire `TM2`, observes `buf[0] = TM1` in `TIMER_RUNNING`, and executes `break` at `timer_live.cj:571` — `TM2` cannot fire while `TM1` runs.
- **Formal witness**: `Find_PeriodicTimerHoL.cfg` violates `NoTimerHeadOfLineDeadlock`.
- **Fix**: Pop a periodic timer from the heap before unlocking for its callback (matching one-shot pop) and re-insert it with `next` under `TH_OFF_LOCK` when the callback returns (if not `TIMER_RUNNING_STOPPED`); for transient `TIMER_MODIFYING`/`TIMER_MOVING`, call `asmCpuPause(); continue` rather than `break`.

[FIND] [FIND-5] `schedTrampMraw` (`schedLiveCJThreadResumeAndWait`) and `schedLiveExclusiveExecutor` violate `CJT_FLAG_AWAITING_FIRST`, `CJTHREAD_STATE_RUNNING`, and OS-thread binding invariants (`packages/rt_sched/sched_live.cj:2123-2148`, `sched_live.cj:5407-5435`).
- **Root cause**:
  1. `schedTrampMraw` (`sched_live.cj:2123-2148`) switches directly from `parkCjt` to `nextCjt` without clearing `CJT_FLAG_AWAITING_FIRST` on `nextCjt` (unlike `processorScheduleLoop` at `sched_live.cj:3527`) and without checking `nextCjt.CJT_OFF_BOUND_THR` or `thr.THR_OFF_BOUND_CJT`. Thus `schedLiveCJThreadAwaitingFirst(nextCjt)` remains `true` after dispatch, and OS-thread-bound coroutines can execute on the wrong OS thread.
  2. `schedLiveExclusiveExecutor` (`sched_live.cj:5407-5435`) executes `newCjt` without clearing `CJT_FLAG_AWAITING_FIRST` or updating `newCjt.CJT_OFF_STATE` from `CJTHREAD_STATE_READY` to `CJTHREAD_STATE_RUNNING` (causing `schedLiveEnterTaskResultWait` at `sched_live.cj:4293` to reject the exclusive task).
- **Counterexample trace**:
  1. Task `T1` runs on `P0`; task `T2` is freshly allocated (`awaitingFirst[T2] = TRUE`).
  2. `T1` invokes `schedLiveCJThreadResumeAndWait(T2)` -> `schedTrampMraw` transitions `T2` to `RUNNING` without clearing `CJT_FLAG_AWAITING_FIRST`.
  3. `T2` runs with `taskState[T2] = RUNNING /\ awaitingFirst[T2] = TRUE`.
- **Formal witness**: `Find_MrawAwaitingFirst.cfg` violates `AwaitingFirstClearedOnRun`.
- **Fix**: Clear `CJT_FLAG_AWAITING_FIRST` in both `schedTrampMraw` and `schedLiveExclusiveExecutor`; set `CJTHREAD_STATE_RUNNING` in `schedLiveExclusiveExecutor`; and fall back to normal park+ready handoff in `schedTrampMraw` if either `parkCjt` or `nextCjt` is OS-thread-bound.

---

## Verified Clean Properties

- **Chase-Lev / FIFO `WorkStealDeque` (`work_deque.cj`)**: 32-bit/64-bit circular wraparound, `runqGrab`/`runqPutBatch`/`dequeGrowWithDesc` slot injectivity, and 3x128B cache-line isolation verified by Z3 SMT.
- **Idle-P / `SCH_NEED_SPINNING` / `SCH_RETRY` handoff (`sched_live.cj`)**: Work-conservation (`NoLostWakeup`), `NeedImpliesNoSearchOrFree`, `IdleProcHasNoLocalWork`, `SearchCountExact`, and `NoDoubleExec` hold across all 165,216 distinct states in TLC (and cross-verified in Python BFS), with all 4 negative controls failing on their exact target invariants.
- **4-ary timer heap arithmetic & release serialization (`timer_live.cj`)**: Parent/child bijection, `(kept + 2) / 4` bottom-up heapify bound, 64B cache-line alignment of `timerBuffer`, saturating deadlines, and `TH_OFF_LOCK` serialization of `schedLiveTimerRelease` vs `timerRemoved` verified by Z3 SMT + TLA+/BFS.
- **Slab & bitmask layout (`sched_live.cj`)**: POSIX x86_64/AArch64 and Windows x64 slab control-block + stack-slot non-overlap, index recovery, `allocScheduleStorage` `procNum` bitmask tail bounds, and 64-shard inventory bounds verified by Z3 SMT.
