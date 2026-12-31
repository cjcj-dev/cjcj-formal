# Wave 33: cjcj-runtime next Top-50 L0 symbols

## Status at v0.0.10

Checked against cjcj-runtime `c9732ffd10`: 50 theorems, 99 rejected mutants, 8 fixed findings, 0 open.

F1-F8 are all fixed. Each is now a regression pair: `fixed` proves the repaired branch (UNSAT) and `neg:before_fix` shows the old branch still violates
the property (SAT). Source anchors bind the repaired code. These are models of selected branches; the
runtime was not executed.

## Original audit (before the fixes)

Line numbers and results below refer to the revision audited at the time.

Source: `/root/cj_build/wt_010_int_rt` at `d401435`, read-only. The checkout moved from `80631ff` to
`d401435` while this suite was being written. Among the targets, only `__truncsfhf2` moved (line 1657 to
1673), and its body is unchanged.

Targets are the 50 cjcj-runtime entries in `SYMBOL_COVERAGE_REPORT.md` (11 and 10 decision points), with
two substitutions. Existing `anchors.json` files already cover these two entries:

| Report rank | Skipped | Already covered in | Replacement (10 decision points) |
|---:|---|---|---|
| 13 | `flushWithSend` | `rt_net_all_backends`, `io_uring_net` | `ioUringAllocFixedBufferPool` |
| 26 | `zPinRoot` | `spec_rt_zgc_barriers_stackmap` | `zMccArrayCopyRef` |

`noteReadMiss` is anchored to the Linux implementation (line 674), not the empty stub (line 670).

### Result

| Theorems (UNSAT) | Rejected mutants (SAT) | Finding witnesses (SAT) | Wall time |
|---:|---:|---:|---:|
| 50 | 91 | 8 | about 3.6 s |

### Findings

All eight come from reading the source. The Z3 witness gives concrete values or an event order for the
condition described. None was reproduced by running the runtime.

| ID | Severity | Status | Location | Problem |
|---|---|---|---|---|
| F1 | Medium | Needs loader arena exhaustion; only a test calls it in this repo | `packages/rt_loader/src/dynamic_loader.cj:886` | Symbol registered with a NULL name, success returned |
| F2 | Low | Latent: runtime callers seen pass short waits | `packages/rt_net/src/net_pal_darwin.cj:542`, `:578` | Darwin poll expires early above 2^31 ms |
| F3 | Low | Needs 128 busy scratch slots; only a test calls it | `packages/rt_api/src/rt_base_os.cj:1289` | Any number is formatted as `0` |
| F4 | Medium | Needs two concurrent starters | `packages/rt_sched/sched_live.cj:4149`, `:4159` | Monitor thread created before the state CAS |
| F5 | Medium | Needs an unload during pending-init drain | `packages/rt_loader/src/dynamic_loader.cj:488`, `:494` | Initializers run from a stale image header |
| F6 | Low | Reachable; current parsers still return 0 | `packages/rt_api/src/rt_base_os.cj:767` | `+0` and `00` count as positive |
| F7 | Low | Latent: only tests call it; clamp is intentional | `packages/rt_net/src/net_pal_darwin.cj:199` | Long AF_UNIX path silently shortened |
| F8 | Low | Latent: needs a value of 4 GiB or more | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:959` | Local copy length cut to 32 bits |

### F1: `loaderRegisterLibrarySymbol` publishes a NULL name

`dynDupCStr` returns 0 when `loaderArenaAlloc` fails (`dynamic_loader.cj:231`). Line 886 stores that value
unchecked, and line 889 returns 1. The entry already has a non-zero handle, so later scans at lines 868 and
1145 call `omCStrEquals(0, name)`, which reads address 0.

- Witness: `dupName=0, entryLive=True, ret=1`.
- Impact: the failure is hidden, and the next registration or lookup on that handle crashes.
- Fix: duplicate the name before changing the table, and return 0 if that fails.

### F2: `netPalPoll` can report a timeout too early

`darwinTimeoutNsToPollMs` clamps to 2147483647 ms (about 24.9 days). When `poll` returns 0 after a clamped
wait, line 578 returns 0 without checking the time left.

- Witness: `timeoutMs=2592000000` (30 days) is reported as expired about 5.1 days early.
- Impact: affects direct users of the public `netPalWaitFdReady` with very long finite timeouts.
- Fix: when `rc == 0` and the timeout is finite, recompute the remaining time and poll again.

### F3: `rtApiFormatPrettyU64` prints `0` when no scratch slot is free

If `apiScratchAcquire` returns 0, lines 1289-1291 write `"0"` and return length 1, the same result as for a real zero.

- Witness: both masks `0xFFFFFFFFFFFFFFFF`, `number=12345678`, `shown=0`.
- Impact: a plausible but wrong number. The only caller found is a test.
- Fix: use a 20-byte stack buffer, or return 0 as the invalid-argument path does.

### F4: `schedLiveScheduleStart` creates the monitor thread before winning the CAS

The INIT check at line 4144 and the CAS at line 4159 are separate steps, with `PTHREAD_CREATE` between them.
The losing starter returns `ERRNO_SCHD_IS_RUNNING` (line 4161) without joining its thread.

- Witness: `aCheck=0, aCreate=1, bCheck=2, aCas=3, bCreate=4, bCas=5`.
- Impact: two `schedTrampSchmonEntry` threads run on one scheduler. `g_schmonThreadId` keeps only the last
  id, so `scheduleStopMode` joins one and leaves the other running. Theorem W33_42 shows that only one
  starter enters the scheduler loop.
- Fix: do the CAS first and create the thread only in the winner, restoring INIT if creation fails.

### F5: `loaderRunPendingInitializers` can use a header after unload

The pending headers are copied to the stack under the registry lock, which is released at line 488. The
headers are used at line 494. `loaderLibraryUnLoad` clears only the shared queue (line 667), not that copy,
and the drain does not take `g_imageLifecycleLock`.

- Witness: `copyQueue=0, unlock=1, unloadPurge=2, runInit=3`.
- Impact: global initializers are read from an image that has been unregistered and may be unmapped.
  Images marked `SLOT_FLAG_RETAINED` are not affected.
- Fix: hold the lifecycle lock while draining, or look the slot up again before each run.

### F6: `rtApiIsPosNumber` accepts zero

Only the one-character strings `0` and `+` are rejected (line 767). `+0`, `00` and `000` reach `return true`.

- Witness: `c0=43, c1=48, len=2`, that is `+0`.
- Impact: small today. `rtApiParsePosNumFromEnv` returns 0 for both rejected input and a parsed zero.
- Fix: require at least one non-zero digit.

### F7: `netDarwinSockAddrFromLinux` shortens long AF_UNIX paths

Linux allows 108 bytes of `sun_path`, Darwin 104. Line 199 clamps the copy to 106 bytes in total and returns
success. `packages/rt_net/tests/rt_net_test.cj:433` expects this clamp, so it is a design choice, but it is
only safe when the dropped bytes are padding.

- Witness: `pathLen=107` keeps 104 path bytes.
- Impact: a caller could bind or connect to a different path, without a terminating NUL in the address.
- Fix: return 0 if any dropped byte is non-zero.

### F8: `zMccWriteGeneric` cuts the local-copy length to 32 bits

Line 959 masks `size` with `0xFFFFFFFF`. The heap path (line 964) and `zMccReadGeneric` (line 990) use the full size.

- Witness: `size=4294967312` copies 16 bytes. A size of exactly 4 GiB copies none.
- Impact: only for local values of 4 GiB or more, which is not realistic for a stack value.
- Fix: pass `size`, or trap if it exceeds 32 bits.

### Limits

- The models are hand-written abstractions, not extracted from the source. `anchors.json` patterns detect
  changes to the modelled lines, but they do not prove that a model matches the code.
- Callee behaviour is assumed. Loops are proved for one step or a small bound: 2 ranges in `tiRangesBuild`,
  3 slots in `zMccArrayCopyRef`, 3 arguments in `buildInstName`, 4 characters in `rtApiIsPosNumber`,
  4 units in `dmParamTypes`, 4 entries in `findExtData` and 17 bytes in `ringEnvMode`.
- Each theorem covers the property printed by `run.py`, not the whole function. Memory ordering is not modelled.
- `__truncsfhf2` is checked against Z3's IEEE model for every non-NaN input. NaN payloads are not checked.

### Run

```sh
RT_ROOT=/path/to/cjcj-runtime TMPDIR=/root/cj_build/.tmp_work python3 run.py
```

Each solver has a 5000 ms timeout, and a timeout counts as a failure. The exit code is 0 only when every
theorem is UNSAT, every mutant and witness is SAT, and all source anchors match.
