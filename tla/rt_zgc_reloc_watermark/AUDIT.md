# ZGC relocation, stack watermark, shared TLAB and handshake

Source: `cjcj-runtime` 4c46e5a. Findings come from reading the source. Neither
was reproduced by running the runtime, and both are non-blocking.

## How the runtime does it

- There is no lazy per-frame watermark. Relocate Start uses two pauses
  (`packages/rt_zgc_cycle/src/z_driver.cj:965-1022`). The first starts an epoch
  and scans carriers. Parked stacks are then scanned concurrently. The second
  rescans running carriers, drops the forwarding of every pinned page and flips
  the colors.
- A raw stack pointer is therefore never remapped. It pins its page instead.
- `zRootsLiveWatermark*` (`z_roots_live.cj:185` on) is a separate helper API and
  is not modelled.
- A heap of 512 MiB or less uses 64 KiB granules (`z_mcc_runtime.cj:262`). At
  256 MiB, `z_mutator.cj:548` picks shared slices only above 1024 mutators.
  Below that, sharing is the fallback when no page can be allocated
  (`z_mutator.cj:565`).

## What is checked

| Requirement | Property | Control that must fail |
|---|---|---|
| Every stack scanned before the page is freed or compacted | `ScannedBeforeMove`, `RunningIsScanned`, `NoStaleStackPointer` | `noSweep`, `noCommitVisit`, `noSwitchRepin` |
| One winning copy | `UniqueWinner` | `noCas` |
| Page not freed during a copy | `NoCopyFromFreedPage` | `noDrain` |
| Slices never overlap, shared top never decreases | `NoOverlap`, `TopInBounds`, `SharedTopMonotonic` | `noLock`, `keepEden` |
| Pause excludes mutators | `PauseExcludesMutators` | `noRecheck` |
| Handshake and cycle finish, no lost waiter | `CycleCompletes`, `WaitersReturn`, `CarriersResume` | `noPoll` |

The TLAB rows are checked by `ZgcRelocWatermark_tlab.cfg`, the others by
`ZgcRelocWatermark.cfg`.

TLC and the Python BFS are separate implementations and agree on the number of
reachable states: 5508 (`reloc`) and 7074 (`tlab`).

`check_zgc_reloc_smt.py` proves the forwarding entry layout, probing, pin count,
colors, and slice and page bounds: 24 lemmas and 6 controls.

## Limits

- Bounds: 2 carriers, 2 tasks, 1 object on 1 page, 1 cycle; for TLABs, 2 pages
  of 2 slices and 3 refills per carrier. Larger configurations were not run.
- Steps are sequentially consistent. Memory ordering was reviewed by hand only.
- The BFS checks that the goal stays reachable from every state. Only TLC checks
  liveness under fairness, which assumes strong fairness for safepoint polls: a
  carrier that never polls blocks the pause (`noPoll`).
- Stack scanning is modelled as exact. Stack-map decoding is not covered.
- Only shared pages have a monotonic top. `zRetireTLAB` lowers a private page's
  top on purpose (`z_mutator.cj:450`).
- The runner skips TLC without java and `tla2tools.jar`, and SMT without z3. It
  prints `[SKIP]` and still exits 0. B has neither installed; both were run once
  here with temporary copies, since removed.

## Findings

**[FIND] FIND-1 low, latent: binding a heap during its own pause unbalances the registry lock.**
`packages/rt_zgc_cycle/src/z_driver.cj:755` and `:818` each re-evaluate
`h == zRuntimeBoundHeap()` to decide whether to lock and unlock. The binding can
change in between:

- `h` is unbound at `:755`, so no lock is taken. `zRuntimeHeapBind`
  (`z_mcc_runtime.cj:212-238`) binds `h` during the pause. `:818` then unlocks a
  mutex it does not own; `futexMutexUnlock` (`packages/rt_mem/src/locks.cj:278`)
  has no owner check, so another holder loses exclusion.
- `h` is bound at `:755` but the lock is held by a `zRuntimeHeapBind` of another
  heap. The driver gets the lock afterwards and `:818` skips the unlock. The next
  attach or detach blocks forever.

The only caller of `zRuntimeHeapBind` today is a test
(`packages/rt_zgc_cycle/tests/rt_zgc_cycle_test.cj:2229`). Fix: remember whether
`zStopMutators` took the lock and use that in `zResumeMutators`.

**[FIND] FIND-2 low, latent: an unmatched array release can underflow the pin count.**
`packages/rt_zgc_cycle/src/z_mcc_alloc.cj:514-517` checks `>= 2` and then
subtracts in a separate step. Two concurrent releases with one borrow left both
pass the check, the count wraps, and the page is never relocated or freed again.
Matched calls are safe, and the direct callers in `rt_apply.cj` that were read
are matched. Fix: use a CAS loop.

## Suspected and ruled out

- Lost wake in `z_relocate.cj:98-100` and `:1085-1092`, where the waiter count is
  read before any fence. The primitives are `stlr`/`ldar` on AArch64 and a locked
  CAS on x86, which keep the needed order. An `ldapr` load would break it.
- Double claim in `zFwdClaimPage` (`z_relocate.cj:113`). A second claim would flip
  the count back to positive, but page indexes are claimed once, finished pages
  are skipped (`:1057`), and local remap runs inside the pause.
- Unlocked bump of a shared page through `ZM_EDEN` (`z_mutator.cj:692`). Retire
  clears `ZM_EDEN` for shared pages (`:446`).
- Pointers stale in both generations always use the old table
  (`z_relocate.cj:169`). This relies on old Relocate Start remapping every field
  that can hold a young reference. That was not proved here.
- Deadlock on the registry lock during a pause. Attach and detach park before
  taking it (`z_mcc_runtime.cj:343`, `:443`).
