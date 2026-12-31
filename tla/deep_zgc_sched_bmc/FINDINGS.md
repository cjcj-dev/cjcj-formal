# deep_zgc_sched_bmc findings

Source: cjcj-runtime `c9732ffd10`. Four defects and two latent hazards.
`python3 witness.py` reproduces every trace below with Z3 on **unmodified** source text and writes `witnesses.json`.
The `[PASS] .../neg` lines of `run.py` are different: they are deliberate mutants, not defects.
None of these was reproduced by running the compiled runtime.

## Defects

- **D1: lockdep keeps lock-order edges after a mutex dies, so address reuse reports a false deadlock.**
  - Where: `packages/rt_sync/src/sync_lockdep.cj:208` `lockdepGetOrAllocNode` (nodes are keyed by raw address); no function retires a node.
  - SAT trace: T0 locks A@0x10, then B@0x20 (edge A->B), and unlocks both. A dies and new mutex C is allocated at 0x10. T1 holds B and locks C. C inherits A's node, B is reachable, `trap=1`. The real order (A->B, B->C) has no cycle.
  - Impact: a false warning with `CJCJ_RT_LOCKDEP=1`, a process trap with `=strict`. No effect when lockdep is off (the default). The 1024-entry node table also fills permanently.
  - Fix: clear the node's row, column and address when a mutex is destroyed or its memory is reclaimed, or key nodes by a unique mutex id.

- **D2: lockdep loses the release of a mutex that moved while held.**
  - Where: `packages/rt_sync/src/sync_lockdep.cj:462` `syncLockdepOnRelease`, called with the current address by `syncMutexUnlockCount` in `sync_primitives.cj:493`.
  - SAT trace: acquire at 0x10 (`depth=1`), GC moves the held mutex to 0x20, release looks up 0x20 and finds no node, `depth` stays 1 with nothing held.
  - Impact: a phantom held lock adds wrong edges to later acquisitions, which can lead to the same false report or strict trap as D1.
  - Condition: the collector must relocate a held mutex. `resolveMutexTarget` re-resolves the object through its handle, which implies this can happen, but no actual move was observed.
  - Fix: key by a stable mutex id, or have relocation update the node address.

- **D3: an accept error permanently stops a shard from accepting.**
  - Where: `packages/rt_net/src/iouring_shard.cj:363` `ioUringShardOnAcceptCqe`; the re-arm is guarded by `!ioUringShardShouldStop(shard) && res >= 0i32`.
  - SAT trace: init arms multishot accept (`armed=1`); the kernel posts a final CQE without `F_MORE`, `res=-24` (EMFILE); the handler sets `armed=0` and does not re-arm. The shard is running, its listener is open, and nothing is in flight.
  - Reach: the only callers of `ioUringShardArmAccept` are shard init and this handler. The handler also discards a failed re-arm (full SQ), with the same result.
  - Impact: connections the kernel hashes to that `SO_REUSEPORT` listener wait in its backlog. One burst of descriptor exhaustion is enough.
  - Fix: re-arm after transient errors with a short backoff, and keep a "needs arm" flag that the shard loop retries.

- **D4: `poll_oneoff` can return success with zero events.**
  - Where: `packages/rt_wasm/wasm_js_host.cj:304` `__wasi_poll_oneoff` and `:286` `jsPollDelay`. The clock is read once to compute the delay and again to choose ready events.
  - SAT trace: absolute wall-clock deadline 100. Pass 1 reads 90, `delay=10`. The wall clock steps back to 80. Pass 2 computes 20, and `20 <= 10` is false, so `ready=0`.
  - Impact: the caller sleeps, then sees no event for its only subscription. Needs an absolute wall-clock subscription and a clock step between passes. Monotonic and relative timers are unaffected.
  - Fix: read each clock once per call, or store each subscription's delay from pass 1.

## Latent hazards (no production caller found)

- **L1: a drain slot can be recycled twice.** `packages/rt_net/src/iouring_ring.cj:131` `ioUringDrainBeginClose` does not check `live`. SAT trace: recycle (`recycled=1`, `live=0`), close again, recycle returns true (`recycled=2`). Fix: return early when the slot is not live.
- **L2: `popBottom` and `runqGrab` must not share a deque.** `packages/rt_sched/work_deque.cj:335` and `:508`. SAT trace with 3 tasks: the thief loads top=0, bottom=3; the owner pops tasks 2 and 1 on the no-CAS path; the thief's CAS 0->2 succeeds and takes tasks 0 and 1. Task 1 runs twice. The live scheduler is safe because its owner also takes work with `runqGrab`, and the `popBottom` queue is only robbed by single-item `stealTop`. Fix: document or enforce the pairing.

## Areas with no defect found within the bounds

ZGC colors, store-barrier buffer, self-healing, forwarding insert and page claim; the live scheduler queue, next slot, stack latch, global queue and timers; SQ/CQ indexing, batching, fixed-buffer pool and user-data generations; wasm slices, args/environ copying, random fill and stdio-only descriptors.

## Limits

- Bounds: 2-3 threads, 4-8 steps. Some arithmetic theorems need only two or three real steps.
- `lower.py` evaluates conditions and expressions from the extracted bodies. Thread steps and their atomicity are written by hand in the `*35.py` files.
- Interleavings are sequentially consistent. Weak memory ordering is not proven.
- Narrowed widths for solver time: SQ/CQ cursors 8 bits (wrap included), args/environ lengths 16 bits, fixed-buffer bounds 12 bits, sleep and poll arithmetic 24 bits, global queue 8 bits.
- `SINGLE_ISSUER`/`DEFER_TASKRUN` is an assumption: one thread submits per ring. The setup-flag fallback and thread affinity are not modelled. UTF-8 is covered as byte lengths and NUL placement, not as encoding validity.
- Not modelled: idle-processor wakeup, concurrent marking and the mark stack, remembered-set scanning.
- The 189 theorems reduce to 166 distinct Z3 formulas (`audit.py`). The rest share a formula and differ only in the source mutation they must catch.
