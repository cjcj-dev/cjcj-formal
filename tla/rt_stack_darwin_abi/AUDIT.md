# M:N coroutine stack audit (Darwin/OHOS/Android/Windows/Linux)

Source: `cjcj-runtime` 4c46e5a. Every finding comes from reading the source;
**none was reproduced by running the runtime**. FIND-1 is also reproduced at
model level. All findings are non-blocking.

## What is checked

| Requirement | Where | Result |
|---|---|---|
| (a) `stackGrowConfig=0`, no smaller override: usable >= 8 MiB - reserved, at birth and after reuse | `FullStackWhenGrowthDisabled` | holds |
| (b) guard in `(top, top+size]`, clean before reuse | `GuardInBounds`, `GuardCleanWhenRunning`, `ResetNeverRejects` | holds |
| (c) unwind headroom, pooled and `CJCJ_STACK_GUARD=1` stacks | `UnwindHeadroom` | holds |
| (c) unwind headroom, private unprotected stacks | `UnpooledUnwindHeadroom` (`_find1.cfg`) | **violated**, FIND-1 |
| (d) no endless double overflow, frames <= 64 KiB | `NoDoubleOverflowLoop` | holds |
| default mutated to 16 KiB | `_neg16k.cfg` | (a) violated, as required |
| same catch re-entered on every nested SOE | `_negloop.cfg` | (d) violated, as required |

## Model assumptions

- The SOE constructor plus unwinder use at most 64 KiB below the faulting SP.
  This was not measured. For a pooled 8 MiB stack the budget is
  reserved + `SLOT_MARGIN` = 68 KiB.
- An exception thrown in a catch body is never caught by the same `try`.
  (d) depends on this; `_negloop.cfg` shows what happens without it.
- One coroutine, sizes in KiB, frames of 16 or 64 KiB, two reuses. Migration,
  preemption and concurrent slab allocation are not modelled.
- Both the live disarm path (TLS+40 := 0) and `schedLiveStackGuardExpand` are
  modelled, although only the first has a caller today (FIND-2).
- The SMT script restates the source constants; `anchors.json` detects drift.

## Findings

**[FIND] FIND-1 medium: private unprotected stacks have only 4 KiB for the SOE path.**
A size above 8 MiB (`CJCJ_COSTACK_KB` or `cjStackSize`, without
`CJCJ_STACK_GUARD=1`) is not pooled (`packages/rt_sched/sched_live.cj:1926-1929`).
Everything below `top` is then PROT_NONE (`sched_live.cj:1009-1018`), and growth
stops at 8 MiB (`packages/rt_api/src/rt_transition.cj:90`). After the guard is
disarmed (`rt_transition.cj:126-128`) the handler has only `reserved` = 4096
bytes, so SIGSEGV in place of `StackOverflowError` is likely.
Fix: raise `reserved` to 64 KiB for every non-pooled stack.

**[FIND] FIND-2 medium: a disarmed guard has no hard floor.** The live path sets
TLS+40 to 0 (`rt_transition.cj:126-128`, `packages/rt_eh/src/eh_api.cj:501-503`).
`schedLiveStackGuardExpand`/`Recover` (`sched_live.cj:1243`, `:1296`) have no
caller in the repository, although `packages/rt_obj/EH_DESIGN.md:165-166`
documents expansion with a hard floor. A slab is one RW mapping
(`sched_live.cj:897`), so an SOE path deeper than 68 KiB silently writes into
the neighbouring slot, or into the control blocks for slot 0.
Fix: set TLS+40 to `top - SLOT_MARGIN`, or map a PROT_NONE page there.

**[FIND] FIND-3 low: reused 8 MiB stacks are never trimmed.** The retain target is
max(initial size, 256 KiB) (`packages/rt_sched/cjthread.cj:315-319`), which is
8 MiB when growth is off. `resetCachedStack` then always returns early
(`sched_live.cj:1120-1127`) without `madvise`, so pages dirtied by one deep
recursion stay resident while the coroutine is cached.
Fix: discard pages below `highBase - 256 KiB` without changing the logical size.

**[FIND] FIND-4 low, reachability unverified: early re-arm.** `ehReArmStackGuard`
skips re-arming while `EH_SLOT_OFF_INIT_RETURN` is set (`eh_api.cj:141-144`).
`ehPrepareTransfer` (`eh_api.cj:752-757`) lacks that check, so an exception
caught inside SOE construction could re-arm the guard early if the landing SP
is above the saved guard.

**[FIND] FIND-5 low, reachability unverified: C2N stubs see the armed guard.** When
TLS+40 is 0 the Linux stub falls back to `CJ_CJThreadStackGuardGet`
(`packages/rt_asm/src/asm/rt_stubs_x86_64.cj:172-177`); the Darwin and Windows
stubs also call it (`aarch64_darwin.cj:864`, `x86_64_darwin.cj:970`,
`x86_64_win.cj:1053`). It returns the still-armed CJT guard
(`sched_live.cj:1301-1311`), so a foreign call below the guard during SOE
handling would raise a second SOE.

**[FIND] FIND-6 low: an invalid `CJCJ_COSTACK_KB` hides a valid `cjStackSize`.**
`CJCJ_COSTACK_KB=8MB` parses to 0 and the second variable is never read
(`packages/rt_api/src/rt_mn.cj:198-207`).

**[FIND] FIND-7 low: no size > reserved check.** With `CJCJ_STACK_GUARD=1` reserved
is 64 KiB (`rt_mn.cj:210`), but an attribute stack size is only floored at 8 KiB
(`sched_live.cj:2314-2317`) and `allocCJThreadStack` sets guard = top + reserved
unchecked (`sched_live.cj:1033`); `stableStackInit` does reject this case
(`cjthread.cj:345`). `schedLiveLuaCreate` (`sched_live.cj:5493-5506`) forwards a
caller-chosen size and also truncates it to 32 bits, but has no in-repo caller.

**[FIND] FIND-8 note, unverified: only the entry image selects the default.**
`imgStackGrow` comes from the entry image header (`rt_mn.cj:185-190`). A
growth-enabled executable loading growth-disabled libraries would start
coroutines at 16 KiB.

**[FIND] FIND-9 note, reachability unverified: a second spawn path ignores
`stackGrowConfig`.** `sched_live.cj:6200` requests `g_rtCoStackKB` KiB, which
defaults to 1024 (`sched_live.cj:5736`) and accepts overrides of 64..1048576
(`:6063`). Invariant (a) covers only the `rt_mn.cj:198-214` path; if this one is
used with growth disabled, coroutines get 1 MiB rather than 8 MiB.

## Checked, no defect found

- `parseUnsignedDec` and the mb/gb bounds cannot wrap
  (`packages/rt_api/src/rt_base_os.cj:818-835`, `:934`).
- `cjtEffectiveGuard` keeps the guard disarmed across a park during SOE
  handling (`packages/rt_sched/standalone.cj:52-65`).
- Windows slab geometry (16 slots, 4 KiB control blocks) is disjoint too.

## Running

```
python3 run_rt_stack_darwin_abi.py
```

TLC needs `tlc` on PATH, or `JAVA` and `TLA2TOOLS_JAR`; SMT needs `z3-solver`.
A missing tool prints `[SKIP]` and the exit code stays 0; the BFS always runs.
`scripts/verify_all.py` finds `MnStackLifecycle.cfg` by itself, but this runner
is not in its `BFS_SCRIPTS` list.
