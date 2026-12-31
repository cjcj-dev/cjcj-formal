# Wave 37: remaining L0/L1 bodied symbols of cjcj-runtime

Source: `cjcj-runtime` commit c9732ff, `RT_ROOT` (read only). Paths below are relative to `packages/`.

## Result

- **No new confirmed source defect.** Every fixed proof is UNSAT on the unmodified source.
- One latent robustness hazard and three lock preconditions have a Z3 SAT counterexample. None is shown to be reachable; see below.
- 121 of 121 bodied L0/L1 symbols have a contract proof, plus 132 hand-written theorems: 253 proofs, 253 negative controls.
- The proofs were not reproduced in the compiled runtime, and no hazard was triggered in a running program.

## Latent hazard: `tiFastMapNormalizeCapacity` can loop forever

- Where: `rt_loader/src/type_info_fast_map.cj:65`, symbol `tiFastMapNormalizeCapacity`.
- Counterexample: `capacity = 9223372036854775809` (2^63 + 1), z3 SAT (`probe_fastmap_normalize_capacity_never_returns`).
- Trace: `normalized` goes 8, 16, ..., 2^63; the next `<< 1u64` gives 0; `0 < capacity` stays true and 0 << 1 is 0 again.
- Reachability: no caller outside `tests/` was found by text search in `packages/`. The function is public.
- Recommended fix: return 0 (or fail) when `capacity > (1u64 << 63u64)`, as `zForwardingNEntries` already does for its bound.

## Lock preconditions with a SAT counterexample

These functions are correct only if the caller serialises them. The `[INFO] probe_...` lines of `run.py` print the witnesses.

| Function | Counterexample without a lock | Caller check |
|---|---|---|
| `zPartitionLiveIncreaseCapacity`, `rt_zgc_cycle/src/z_page_allocator.cj:757` | capacity 32, max 64: both threads load the same room, both add, capacity exceeds max | no caller outside `tests/` found; the lock could not be checked |
| `zPartitionLiveChargeUsed`, `rt_zgc_cycle/src/z_page_allocator.cj:801` | plain load/store: both threads load the same `used`, one charge is lost | same |
| `tiFastMapInsertIntoTable`, `rt_loader/src/type_info_fast_map.cj:142` | hashes 0 and 0: both threads see slot 0 empty, the second store overwrites the first entry | only caller chain is `timGenericInsert` (`:298`) from `type_info_manager.cj:1497`, followed by `futexMutexUnlock(lock)`: the manager lock is held |

Recommended: state the partition lock requirement in the comments of the two partition functions, or use a CAS loop.

## Candidates checked and rejected

| Candidate | Why it is not a defect |
|---|---|
| `timerRemoved` / `schedLiveTimerRelease` leak or double free (`rt_sched/timer_live.cj:242`, `:526`) | release sets AUTO_REL under the heap lock. With removal under the same lock, exactly one free is proved (`timer_release_vs_removal_frees_once`). The lock was not checked at all five `timerRemoved` call sites |
| `CJ_MCC_GetCurrentThreadSnapshot` does not root `charArray` (`rt_wasm/wasm_threads.cj:746`) | the callee passes it to `CJ_MCC_NewArray8` as the array type info, not as a heap array |
| `zxCtz(0)` undefined (`rt_zgc_cycle/src/z_remembered_set.cj:130`, `:142`) | `zRememberedSetLiveNext` and `zBitNext` test for zero first. The remaining callers of `zxCtz` and `zxLog2Floor` were not reviewed; the contracts assume a nonzero input |
| empty `signalWake` (`rt_sched/signal_live.cj:240`) | iOS only; the dispatcher uses a 1 ms timed wait there |

## Reported earlier, same commit

Wave 35 [runtime findings](../../tla/deep_zgc_sched_bmc/FINDINGS.md) lists its own defects for this source (lockdep, shard accept re-arm, `poll_oneoff`, drain slots). They were not re-proved here and are not counted as new.

## How the proofs work

`front.py` parses the real function bodies, `frame.py`/`engine.py` execute them symbolically, `symbols.py` holds the contracts, `thm_a.py`, `thm_b.py` and `thm_c.py` the theorems, `probes.py` the hazards. A negative control edits the real body text, parses it again and must give SAT. A missing mutation text, a mutant that is never executed, `unknown`, an unsupported construct or a harness that reaches no property is a failure. Each solver query starts with a 5000 ms timeout. An unknown result triggers one retry at 15000 ms.

## Not covered

- `rt_ffi`: this checkout has no such package.
- Fiber park/unpark in `rt_sched/sched_live.cj`, kqueue, and accept re-arm in `iouring_shard.cj` have no new theorem. Lost wakeups are proved for the semaphore, condition variable, package-init futex and fd close; re-arm only for `popStream`. Lockdep has only the `lockdepEmitWarning` contract.
- The 281 declaration-only L0/L1 symbols have no body to prove.

## Limits

- **Many L0 symbols are trivial.** Of the 121, 31 are pointer casts, 18 have an empty body and 32 forward to one callee. Their contracts are correspondingly weak: exact address, no effect, or exactly one call with the right arguments. The callee itself is not proved. For empty bodies the mutant injects an effect, since there is no operator to change.
- Contracts and theorem harnesses are written by hand. Waiters, futex sleep/wake, the closing thread and other peer threads are models, not runtime code. Scheduler, `mmap`, lockdep and hook calls are stubs.
- Concurrency is bounded: 2 or 3 threads, at most 1 to 4 preemptions, sequential consistency, one step per memory access. Memory-order bugs on aarch64 are out of scope. Three deque theorems (stalled thief, three thieves, resize) use one preemption to stay in the time budget.
- Tables are shrunk: 3 waiters and tokens, 2 or 3 io_uring slots, 3-node slabs, 5 or 6 timers, 4-slot deque and fast map. Loops are cut at 14 iterations (6 in one theorem); reaching the bound fails the proof.
- Integer arithmetic wraps. Cangjie overflow exceptions in functions without `@OverflowWrapping` are not modelled.
- In `symbol_coverage.py` the anchors give level L1. Matching paired replay receipts from `build_evidence.py` raise the corresponding declarations to L2.
