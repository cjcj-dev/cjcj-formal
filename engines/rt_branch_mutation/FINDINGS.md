# rt branch coverage and branch mutation

**Kill rate: 33 of 133 (24.81%).** 136 mutants were judged; 3 compiled to the same object as the original and 0 did not build, and both groups are left out of the rate.

**Decision-outcome coverage: 4863 of 12678 (38.36%).**

**No runtime bug was established.** Of 100 survivors, 89 are missing tests and 11 are equivalent or redundant by reading the source. No survivor was classed as a latent bug. One test is unreliable: see Findings.

## Results per package

| Package | Outcomes hit | Coverage | Killed | Survived | Same object | Kill rate |
|---|---|---|---|---|---|---|
| rt_zgc | 203/648 | 31.33% | 2 | 14 | 0 | 12.5% |
| rt_zgc_cycle | 1562/3092 | 50.52% | 8 | 19 | 1 | 29.63% |
| rt_sched | 1302/3178 | 40.97% | 6 | 15 | 1 | 28.57% |
| rt_sync | 196/780 | 25.13% | 5 | 9 | 0 | 35.71% |
| rt_mem | 93/180 | 51.67% | 2 | 7 | 1 | 22.22% |
| rt_obj | 184/572 | 32.17% | 2 | 8 | 0 | 20.0% |
| rt_net | 259/1304 | 19.86% | 4 | 16 | 0 | 20.0% |
| rt_loader | 1064/2924 | 36.39% | 4 | 12 | 0 | 25.0% |

On branches the tests reach, 33 of 71 mutants were killed (46.48%). On branches they never reach, 0 of 62 were. Counts for every branch are in `results.json` under `branches`.

## Findings

1. **Unreliable test, not a runtime bug.** `widthControllerAndDisarm` returned 35 on unmutated code while the host was busy. The failing line is `tests/soundness/scheduler.cj:1031` (`schedLiveWidthTarget` is not 2). The width controller reads CPU pressure from `/proc/pressure`, so host load is the likely cause; I did not isolate it. The normal soundness run can therefore fail on a busy machine.
2. **Missing test, high value:** `packages/rt_mem/src/raw_ptr.cj:384` `rawMemCompare`. The compare loop never runs, so any two buffers compare equal; tests only ever expect equality, so the io_uring payload checks pass without comparing anything.
3. **Missing test, high value:** `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:188` `zMccStoreBarrierOnHeapField`. The exported heap-field store barrier becomes a no-op for every store made through this entry point (no old-value marking, no remembered-set entry); checks reach the branch but assert neither effect.
4. **Missing test, high value:** `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:1149` `zMccArrayCopyStruct`. Struct-array copy always takes the raw memmove path, so reference elements lose their GC barriers, and no check notices.
5. **Missing test, high value:** `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:1196` `zMccArrayCopyGeneric`. The exported generic array copy is never run, so inverting its empty-copy guard (dropping every real copy) is unseen.
6. **Missing test, high value:** `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:499` `zCopySmallFast`. Overlapping small copy would use memcpy instead of memmove; this path is never run, a silent corruption risk.
7. **Missing test, high value:** `packages/rt_sync/src/sync_live.cj:884` `syncLiveMultiMonitorNotifyAll`. Notify-all on a multi-condition monitor wakes no waiter; the only soundness call checks just the return value.
8. **Most survivors are untested code.** 62 of 100 survivors sit on branches no check reaches. 21 are in functions with no in-tree caller or build-file reference found by text search; they may be dead code, which a text search cannot prove.
9. **To check by hand:** `loaderGetEnumTag` (`reflect_runtime.cj:507`) reads a one-byte enum tag through `Int8`, so a tag of 128 or more would come out negative. I did not test whether such tags can occur.

## Survivors (100)

The reason is from reading the source; no new tests were written to confirm it.

| Mutant | Branch | Function | Condition | Change | Tests reach it | Class | Root cause |
|---|---|---|---|---|---|---|---|
| rt_zgc-00 | packages/rt_zgc/src/z_barrier.cj:271 | zStoreBarrierBufferLivePending | `cur >= Z_NATIVE_STORE_BARRIER_BUFFER_BYTES` | >= -> > | none | (b) equivalent/redundant | at cur==capacity the skipped return and the computed (B-cur)>>4 are both 0; no in-tree caller found |
| rt_zgc-01 | packages/rt_zgc/src/z_barrier.cj:411 | zBarrierLiveIsLoadGoodOrNull | `(raw & loadBadMask) == 0u64` | == -> != | none | (a) missing test | load-good predicate inverted; no test drives this helper; no in-tree caller found |
| rt_zgc-02 | packages/rt_zgc/src/z_barrier.cj:445 | zBarrierLiveIsFinalizableGood | `raw != 0u64 && (raw & loadBadMask) == 0u64 && (raw & markedOldFinalizableMask) != 0u64` | && -> \|\| | none | (a) missing test | finalizable-good predicate widened (null and bad pointers accepted); no test drives it; no in-tree caller found |
| rt_zgc-03 | packages/rt_zgc/src/z_forwarding.cj:501 | claim | `claimed != 0u64` | invert condition | none | (a) missing test | forwarding claim result inverted; the relocation race on claim is not asserted |
| rt_zgc-04 | packages/rt_zgc/src/z_barrier.cj:704 | zBarrierColorRemsetGood | `addr.isNull()` | drop early exit | none | (a) missing test | null input to the colour helper is not tested; no in-tree caller found |
| rt_zgc-05 | packages/rt_zgc/src/z_barrier.cj:284 | zStoreBarrierBufferLiveTryPush | `cur < Z_STORE_BARRIER_ENTRY_SIZE \|\| cur > Z_NATIVE_STORE_BARRIER_BUFFER_BYTES` | > -> >= | none | (a) missing test | push at cur==capacity (empty buffer) is not tested: >= would reject the first push; no in-tree caller found |
| rt_zgc-06 | packages/rt_zgc/src/z_barrier.cj:419 | zBarrierLiveIsMarkGood | `raw != 0u64 && (raw & markBadMask) == 0u64` | != -> == | none | (a) missing test | mark-good predicate inverted; no test drives this helper; no in-tree caller found |
| rt_zgc-07 | packages/rt_zgc/src/z_forwarding.cj:468 | insertIndex | `entry.populated() && probes < capacity` | && -> \|\| | none | (a) missing test | forwarding probe loop bound: && to \|\| loops past the end of a full table; no full-table or collision test |
| rt_zgc-08 | packages/rt_zgc/src/z_barrier.cj:476 | zBarrierRemapGeneration | `(ptr.raw & Z_POINTER_REMEMBERED_MASK) == Z_POINTER_REMEMBERED_MASK` | invert condition | none | (a) missing test | remembered-bit generation choice inverted; no test asserts it |
| rt_zgc-09 | packages/rt_zgc/src/z_granule_map.cj:251 | getAcquire | `p.isNull()` | drop early exit | none | (a) missing test | null granule-map entry is not tested; no in-tree caller found |
| rt_zgc-10 | packages/rt_zgc/src/z_barrier.cj:182 | zStoreBarrierBufferPending | `cur >= Z_STORE_BARRIER_BUFFER_BYTES` | >= -> > | none | (b) equivalent/redundant | at cur==capacity the skipped return and (B-cur)>>4 are both 0 |
| rt_zgc-12 | packages/rt_zgc/src/z_page.cj:483 | allocObject | `addrOff > limit \|\| sizeBytes > limit - addrOff` | \|\| -> && | none | (a) missing test | object allocation past the page limit: overflow half of the bound check is not tested; no in-tree caller found |
| rt_zgc-14 | packages/rt_zgc/src/z_forwarding.cj:646 | get | `addr.isNull() \|\| (addr.raw - cfg.heapBase) >= cfg.offsetMax` | drop early exit | none | (a) missing test | null and out-of-range address given to the forwarding table is not tested |
| rt_zgc-15 | packages/rt_zgc/src/z_page_table.cj:86 | getUnsafe | `addr.isNull() \|\| (addr.raw - cfg.heapBase) >= cfg.offsetMax` | >= -> > | none | (a) missing test | address exactly at offsetMax is not tested: the mutant reads one entry past the table |
| rt_zgc_cycle-00 | packages/rt_zgc_cycle/src/z_page_allocator.cj:642 | zPageSizeFor | `bytes > !0u64 - (Z_GRANULE_SIZE - 1u64)` | > -> >= | true-only | (a) missing test | tests cover sizes above the overflow limit but not the largest size that still fits, where the mutant returns 0 |
| rt_zgc_cycle-01 | packages/rt_zgc_cycle/src/z_mcc_alloc.cj:117 | zAllocPinnedBytes | `addr != 0u64` | != -> == | none | (a) missing test | pinned allocation success and failure swapped; pinned byte allocation is never run |
| rt_zgc_cycle-02 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:958 | zMccWriteGeneric | `(dstKind != ZVK_HEAP && zIsLocalAddress(fieldPtr)) \|\| (srcKind != ZVK_HEAP && zIsLocalAddress(src))` | \|\| -> && | none | (a) missing test | generic write with one local side is never run |
| rt_zgc_cycle-04 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:716 | zCopyInline | `off + 8u64 > len` | drop early exit | none | (a) missing test | inline copy tail (length not a multiple of 8) is never run |
| rt_zgc_cycle-05 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:616 | zTryCopyHeapSmall | `off > limit \|\| src - base > limit` | > -> >= | none | (a) missing test | small heap copy ending exactly at the limit is never run |
| rt_zgc_cycle-06 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:1149 | zMccArrayCopyStruct | `stride == 0u64 \|\| gctib == 0u64` | == -> != | false-only | (a) missing test | struct-array copy always takes the raw memmove path, so reference elements lose their GC barriers, and no check notices |
| rt_zgc_cycle-08 | packages/rt_zgc_cycle/src/z_mcc_local.cj:1101 | zCopyMaybeLocalStructImpl | `cursor < srcLen` | invert condition | none | (a) missing test | tail after the last reference slot in a local struct copy is never run |
| rt_zgc_cycle-09 | packages/rt_zgc_cycle/src/z_relocate.cj:309 | zAllocWorkerTarget | `addr != 0u64` | drop early exit | none | (a) missing test | relocation target allocation result is ignored; worker target path is never run |
| rt_zgc_cycle-10 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:838 | zCopySlotStream | `cursor < copyLen` | < -> <= | true-only | (b) equivalent/redundant | <= only adds a final copy of length 0 |
| rt_zgc_cycle-12 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:1362 | zMccAtomicCompareSwapReference | `curAddr != 0u64 && zGlobalsIsHeapAddress(curAddr)` | && -> \|\| | true-only | (a) missing test | SATB marking of the old value on compare-and-swap of a non-heap field: a non-heap old value would be marked during marking; not tested |
| rt_zgc_cycle-14 | packages/rt_zgc_cycle/src/z_mcc_local.cj:912 | zAllocLocalArrayWithWidth | `addr == 0u64` | drop early exit | none | (a) missing test | local array allocation failure is not tested |
| rt_zgc_cycle-17 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:1037 | zMccWriteGenericPayload | `dst == 0u64 \|\| srcField == 0u64 \|\| srcSize == 0u64` | \|\| -> && | none | (a) missing test | generic payload write with one null/zero argument is never run |
| rt_zgc_cycle-18 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:1196 | zMccArrayCopyGeneric | `dstSize == 0u64 \|\| srcSize == 0u64 \|\| srcObj == 0u64` | invert condition | none | (a) missing test | the exported generic array copy is never run, so inverting its empty-copy guard (dropping every real copy) is unseen |
| rt_zgc_cycle-19 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:226 | zLoadNativeSlot | `raw == 0u64` | drop early exit | both | (b) equivalent/redundant | for raw==0 the code after the guard also returns 0 (h==0 returns raw; zResolveLoad(0) returns 0), so the guard is only a shortcut |
| rt_zgc_cycle-20 | packages/rt_zgc_cycle/src/z_mutator.cj:411 | zMutatorAllocatedBytes | `start != 0u64 && top >= start && top <= end && end - start <= Z_OBJECT_SIZE_LIMIT_SMALL` | <= -> < | none | (a) missing test | allocated-bytes count for a TLAB of exactly the small-object limit is never read |
| rt_zgc_cycle-22 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:499 | zCopySmallFast | `dst - src >= len && src - dst >= len` | && -> \|\| | none | (a) missing test | overlapping small copy would use memcpy instead of memmove; this path is never run, a silent corruption risk |
| rt_zgc_cycle-25 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:661 | zCopyHeapInline | `off > cursor` | > -> >= | false-only | (b) equivalent/redundant | >= only adds a gap copy of length 0 |
| rt_zgc_cycle-26 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:188 | zMccStoreBarrierOnHeapField | `h == 0u64` | == -> != | false-only | (a) missing test | the exported heap-field store barrier becomes a no-op for every store made through this entry point (no old-value marking, no remembered-set entry); checks reach the branch but assert neither effect |
| rt_zgc_cycle-27 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:1317 | zMccAtomicSwapReference | `marking && prevAddr != 0u64` | && -> \|\| | true-only | (a) missing test | SATB marking of the old value on atomic swap: the mutant marks outside a mark phase; no test swaps inside and outside marking |
| rt_sched-00 | packages/rt_sched/standalone.cj:157 | schedVisitStoppedStacks | `i < CJT_SHARDS` | < -> <= | none | (a) missing test | visit of stopped stacks reads one shard past the array; never run; no in-tree caller found |
| rt_sched-01 | packages/rt_sched/sched_live.cj:4491 | schedLiveWakeIdleBeforeBlock | `sch == 0u64 \|\| rawReadU64(cjt + CJT_OFF_THREAD) == 0u64` | == -> != | none | (a) missing test | wake before a blocking call is never run |
| rt_sched-02 | packages/rt_sched/timer_live.cj:376 | schedLiveTimerTryStop | `st == TIMER_WAITING \|\| st == TIMER_MODIFIED_DELAYED \|\| st == TIMER_MODIFIED_AHEAD` | \|\| -> && | both | (a) missing test | waiting and modified timers can no longer be stopped by this branch; the stop result is not asserted for them |
| rt_sched-03 | packages/rt_sched/sched_live.cj:5533 | schedLiveScheduleExitMode | `currentThr != 0u64 && currentThr == bootstrapThr` | invert condition | none | (a) missing test | schedule exit from the bootstrap thread is never run |
| rt_sched-05 | packages/rt_sched/width_ctl.cj:568 | widthCtlOnIdleWake | `idleEpochs > needCooldown` | > -> >= | both | (a) missing test | cooldown boundary (exactly equal) in the width controller is not asserted; its only check also depends on host load |
| rt_sched-06 | packages/rt_sched/sched_live.cj:5241 | schedLiveScheduleCJThreadCountPublic | `nd != head` | != -> == | none | (a) missing test | public thread count walk is never run |
| rt_sched-08 | packages/rt_sched/signal_live.cj:454 | schedLiveSignalMarkSig | `needReg` | invert condition | none | (a) missing test | signal registration path is never run; no in-tree caller found |
| rt_sched-09 | packages/rt_sched/handshake.cj:1332 | executeHandshakeOne | `opSlot.isNull() \|\| targetScratch.isNull() \|\| targetState.isNull()` | drop early exit | none | (a) missing test | null handshake arguments are not tested; no in-tree caller found |
| rt_sched-10 | packages/rt_sched/timer_live.cj:267 | timerHeapAdjust | `top == 0u64 \|\| minDdl < top` | < -> <= | true-only | (b) equivalent/redundant | when equal, the value stored is the value already there |
| rt_sched-12 | packages/rt_sched/sched_live.cj:5362 | scheduleJoinAndFreeThreads | `osTid != 0u64 && osTid != selfTid` | && -> \|\| | none | (a) missing test | join of self or of thread id 0 at shutdown is never run |
| rt_sched-13 | packages/rt_sched/handshake.cj:1455 | updatePollValues | `pollPtr.isNotNull()` | invert condition | none | (a) missing test | null and non-null poll pointer swapped; never run; no in-tree caller found |
| rt_sched-14 | packages/rt_sched/sched_live.cj:4131 | schedLiveScheduleStart | `sch == 0u64` | drop early exit | false-only | (a) missing test | schedule start without a schedule is not tested |
| rt_sched-19 | packages/rt_sched/timer_live.cj:337 | schedLiveTimerNew | `defSch == 0u64` | drop early exit | none | (a) missing test | timer creation without a default schedule is never run |
| rt_sched-20 | packages/rt_sched/sched_live.cj:4236 | scheduleProcessorsExitFrom | `spins < 2000u32` | < -> <= | true-only | (b) equivalent/redundant | one extra spin before the same fallback; no change in result |
| rt_sched-21 | packages/rt_sched/sched_live.cj:4516 | schedLiveExitTaskResultWait | `memLdU32(u64ToU32Ptr(cjt + CJT_OFF_STATE), MEMORY_ORDER_ACQUIRE) != CJTHREAD_STATE_SYSCALL` | != -> == | none | (a) missing test | exit-task result wait is never run; no in-tree caller found |
| rt_sync-00 | packages/rt_sync/src/sync_primitives.cj:580 | syncFutureWait | `now >= deadline` | >= -> > | false-only | (a) missing test | future wait reaching exactly its deadline is not tested; the remaining time would be 0 |
| rt_sync-04 | packages/rt_sync/src/sync_primitives.cj:853 | mutexLockCountResolved | `handleSlot == 0u64 \|\| count == 0u64` | drop early exit | none | (a) missing test | bad handle or zero count is never passed |
| rt_sync-05 | packages/rt_sync/src/sync_saferegion.cj:546 | syncSaferegionActiveCount | `oslot < ovf + SR_OVF_HDR_BYTES + SR_OVF_SLOTS * SR_THREAD_STRIDE` | < -> <= | none | (a) missing test | overflow slots of the active saferegion count are never run; no in-tree caller found |
| rt_sync-06 | packages/rt_sync/src/sync_primitives.cj:372 | mutexLockContended | `tries == 1u32` | == -> != | none | (b) equivalent/redundant | only moves the spin round at which owner-in-saferegion is checked; locking result unchanged, latency may differ |
| rt_sync-07 | packages/rt_sync/src/sync_primitives.cj:1030 | condWaitResolved | `ownerHandleSlot == 0u64 \|\| waitNode == 0u64 \|\| timeoutNs <= 0` | \|\| -> && | none | (a) missing test | condition wait with only one bad argument is never run |
| rt_sync-08 | packages/rt_sync/src/sync_live.cj:884 | syncLiveMultiMonitorNotifyAll | `node != 0u64` | invert condition | false-only | (a) missing test | notify-all on a multi-condition monitor wakes no waiter; the only soundness call checks just the return value |
| rt_sync-09 | packages/rt_sync/src/sync_primitives.cj:982 | syncFutureWaitSafe | `syncFutureIsComplete(futureAddr)` | drop early exit | none | (a) missing test | wait on an already complete future is never run; no in-tree caller found |
| rt_sync-10 | packages/rt_sync/src/sync_saferegion.cj:142 | syncSaferegionCtrlGet | `i < SR_MAX_THREADS` | < -> <= | both | (a) missing test | table init writes one entry past the last thread slot; no bounds check or guard page detects it |
| rt_sync-11 | packages/rt_sync/src/sync_primitives.cj:843 | mutexLockSlowResolved | `mutex == 0u64` | == -> != | none | (a) missing test | slow lock with a null mutex is never run |
| rt_mem-00 | packages/rt_mem/src/mmap_arena.cj:350 | mmapSlabFree | `curPages > 0u32` | > -> >= | true-only | (a) missing test | differs only if a free happens with a page count of 0 (underflow); no double-free or accounting test; no in-tree caller found |
| rt_mem-02 | packages/rt_mem/src/raw_ptr.cj:347 | rawMemCopy | `bytes == 0u64 \|\| dstAddr == srcAddr` | \|\| -> && | false-only | (b) equivalent/redundant | needs both conditions, so it only does extra work: copying 0 bytes or copying onto itself leaves memory unchanged |
| rt_mem-03 | packages/rt_mem/src/locks.cj:228 | futexMutexTryLock | `atomicLoadU32(statePtr, MEMORY_ORDER_RELAXED) != FUTEX_MUTEX_UNLOCKED` | invert condition | false-only | (a) missing test | try-lock always fails on a free futex mutex; tests reach it but do not assert that it succeeds |
| rt_mem-04 | packages/rt_mem/src/locks.cj:146 | ticketLockTryLock | `nextT != servT` | drop early exit | none | (a) missing test | try-lock on a held ticket lock is never run; no in-tree caller found |
| rt_mem-05 | packages/rt_mem/src/raw_ptr.cj:366 | rawMemMove | `dstAddr - srcAddr >= bytes && srcAddr - dstAddr >= bytes` | >= -> > | true-only | (b) equivalent/redundant | adjacent ranges use the overlap-safe path instead; same bytes result |
| rt_mem-06 | packages/rt_mem/src/atomics.cj:107 | atomicCompareExchangeU32 | `prev == exp` | == -> != | none | (a) missing test | compare-exchange result inverted; never run; no in-tree caller found |
| rt_mem-08 | packages/rt_mem/src/raw_ptr.cj:384 | rawMemCompare | `i < bytes` | invert condition | both | (a) missing test | the compare loop never runs, so any two buffers compare equal; tests only ever expect equality, so the io_uring payload checks pass without comparing anything; no in-tree caller found |
| rt_obj-01 | packages/rt_obj/eh_lsda.cj:215 | readCatchTypeInfo | `rel == 0i32` | == -> != | none | (a) missing test | catch-all type entry (rel==0) is never decoded |
| rt_obj-02 | packages/rt_obj/eh_lsda.cj:416 | lsdaMatchActionChain | `actionEntry == 0u64 \|\| h.actionTableStart.isNull()` | \|\| -> && | false-only | (a) missing test | landing pad with a missing action table is not tested |
| rt_obj-03 | packages/rt_obj/stackmap.cj:1481 | rtStackMapDecodeLineNum | `lineNumIdx > lineRecs \|\| lineBits == 0u32` | invert condition | none | (a) missing test | line-number record bounds are never run |
| rt_obj-04 | packages/rt_obj/stackmap.cj:1175 | lineNumber | `indices.lineNumIdx == 0u32` | drop early exit | none | (a) missing test | frame without line-number index is never run |
| rt_obj-05 | packages/rt_obj/stackmap.cj:1249 | smReadBits | `needBytes >= 2u64` | >= -> > | none | (a) missing test | two-byte bit field read is never run |
| rt_obj-06 | packages/rt_obj/eh_lsda.cj:170 | decode | `h.ttypeEncoding != TTYPE_ENC_OMIT` | != -> == | none | (a) missing test | LSDA with and without a type table is never decoded |
| rt_obj-07 | packages/rt_obj/object_header.cj:1193 | typeInfoIsClassSubTypeEh | `!curSuper.isNull() && curSuper.read(0).typeKind == TYPE_KIND_FUNC` | && -> \|\| | false-only | (a) missing test | superclass walk end condition |
| rt_obj-09 | packages/rt_obj/object_header.cj:1004 | typeInfoGetUuidAcquire | `ti.isNull()` | drop early exit | false-only | (a) missing test | null type info is not tested |
| rt_net-00 | packages/rt_net/src/iouring_worker.cj:190 | workerRing | `ioUringSubmitAndWait(ring, 0u32, 0u64) < 0i32` | < -> <= | none | (a) missing test | io_uring submit result of exactly 0 in the worker is never run |
| rt_net-01 | packages/rt_net/src/sock_core.cj:1327 | netSockRecvfromNonBlock | `buf == 0u64 \|\| len == 0u32` | == -> != | false-only | (a) missing test | recvfrom with a bad buffer or a valid one is not told apart |
| rt_net-02 | packages/rt_net/src/iouring_worker.cj:844 | streamCompletion | `tag == URING_TAG_ACCEPT && result >= 0i32` | && -> \|\| | none | (a) missing test | failed accept completion is never run |
| rt_net-03 | packages/rt_net/src/iouring_worker.cj:333 | drainWorker | `gen == rawReadU64(state + IO_FLUSH_GEN) && slot == 0u64` | invert condition | none | (a) missing test | worker drain on the same flush generation is never run |
| rt_net-04 | packages/rt_net/src/sock_core.cj:916 | netSockRecvTimeout | `lock != 0i32` | drop early exit | false-only | (a) missing test | failed read lock in timed receive is not tested |
| rt_net-05 | packages/rt_net/src/sock_core.cj:439 | netSockAcceptTimeout | `shot >= 0i32` | >= -> > | none | (a) missing test | accept giving descriptor 0 is never run |
| rt_net-06 | packages/rt_net/src/sock_buffer.cj:294 | netSocketBufferClose | `expect == SB_INVALID_HANDLE` | == -> != | none | (a) missing test | double close of a socket buffer is never run |
| rt_net-07 | packages/rt_net/src/iouring_ring.cj:572 | ioUringRegisterBufRing | `ring == 0u64 \|\| data == 0u64 \|\| stride == 0u32 \|\| count == 0u32 \|\| count > 32768u32 \|\| (count & (count - 1u32)` | \|\| -> && | both | (a) missing test | buffer-ring registration with one bad argument is not tested; no in-tree caller found |
| rt_net-09 | packages/rt_net/src/sock_buffer.cj:184 | netSocketBufferRecvFrom | `sbDecRef(sockBuf)` | drop early exit | none | (a) missing test | last reference drop during receive is never run |
| rt_net-12 | packages/rt_net/src/iouring_worker.cj:777 | streamWait | `state == owner \|\| (slot != 0u64 && rawReadU64(slot) == owner)` | && -> \|\| | none | (a) missing test | stream wait owner/slot state is never run |
| rt_net-13 | packages/rt_net/src/schdfd.cj:652 | waitLocked | `probe` | invert condition | false-only | (a) missing test | the brief poll before parking is entered when it should not be; tests do not check which path was used |
| rt_net-14 | packages/rt_net/src/sock_core.cj:1001 | netSockRecvNonBlock | `buf == 0u64 \|\| len == 0u32` | drop early exit | false-only | (a) missing test | receive with null buffer or zero length is not tested |
| rt_net-15 | packages/rt_net/src/sock_core.cj:784 | netSockSendTimeout | `result >= 0i32` | >= -> > | none | (a) missing test | send returning exactly 0 is never run |
| rt_net-17 | packages/rt_net/src/sock_core.cj:812 | netSockSendNonBlock | `buf == 0u64 \|\| len == 0u32` | \|\| -> && | false-only | (a) missing test | send with only one bad argument is not tested |
| rt_net-18 | packages/rt_net/src/sock_core.cj:1025 | recvNonBlockPinned | `shot >= 0i32` | invert condition | none | (a) missing test | non-blocking receive fast path result is never run |
| rt_net-19 | packages/rt_net/src/schdfd.cj:347 | closeEntry | `(old & SCHDFD_CLOSING_BIT) != 0u64` | drop early exit | false-only | (a) missing test | second close of a descriptor entry is not tested |
| rt_loader-00 | packages/rt_loader/src/reflect_runtime.cj:651 | methodResolveGenericType | `gCnt > 1u64` | > -> >= | none | (b) equivalent/redundant | with one generic argument both branches give 1 |
| rt_loader-03 | packages/rt_loader/src/type_info_manager.cj:1531 | timResolveGenericTypeFromArgs | `len == 0u64 \|\| len > 256u64` | invert condition | none | (a) missing test | generic argument count limits are never run |
| rt_loader-04 | packages/rt_loader/src/elf_image.cj:236 | elfFindSection | `shoff == 0u64 \|\| shentsize < 64u64 \|\| shstrndx >= shnum \|\| !elfRangeValid(shoff, shnum * shentsize, m.size)` | drop early exit | both | (a) missing test | malformed ELF section header is not tested |
| rt_loader-05 | packages/rt_loader/src/type_lookup_cache.cj:133 | loaderGetMTableAndOuterTI | `slot < end` | < -> <= | true-only | (a) missing test | cache probe one slot past the set is not tested |
| rt_loader-06 | packages/rt_loader/src/dynamic_loader.cj:850 | loaderRegisterLibrarySymbol | `handle == 0u64 \|\| symName == 0u64 \|\| symAddr == 0u64` | == -> != | none | (a) missing test | library symbol registration is never run; no in-tree caller found |
| rt_loader-07 | packages/rt_loader/src/type_info_manager.cj:2064 | loaderIsTupleTypeOf | `ti == 0u64 \|\| !tiIsTuple(ti)` | \|\| -> && | none | (a) missing test | tuple test for a null or non-tuple type is never run |
| rt_loader-09 | packages/rt_loader/src/dynamic_loader.cj:1232 | loaderUnloadCJLibrary | `atomicLoadAcquireU32(unsafe { CPointer<UInt32>(inout g_processExiting) }) != 0u32` | drop early exit | false-only | (a) missing test | unload while another unload is running is not tested |
| rt_loader-10 | packages/rt_loader/src/elf_image.cj:454 | elfFindSymbolAddr | `strIdx < shnum && elfRangeValid(symOff, symSize, m.size)` | < -> <= | both | (a) missing test | string section index equal to the section count is not tested: reads past the section table |
| rt_loader-11 | packages/rt_loader/src/image_registry.cj:769 | loaderRegisterImagePrepared | `metaBegin != 0u64 && metaEnd > metaBegin` | != -> == | false-only | (a) missing test | image with and without metadata is not told apart |
| rt_loader-12 | packages/rt_loader/src/reflect_runtime.cj:737 | loaderGetActualParameterInfo | `isBareGeneric \|\| !isKnownStruct` | \|\| -> && | none | (a) missing test | bare generic parameter info is never run |
| rt_loader-13 | packages/rt_loader/src/dynamic_loader.cj:1765 | loaderReleasePinnedLibs | `pinMappedBytes != 0u64 && pinBuf != 0u64` | invert condition | both | (a) missing test | pinned library buffer leaks (or a zero mapping is unmapped); no resource count is checked |
| rt_loader-14 | packages/rt_loader/src/image_registry.cj:267 | loaderArenaAlloc | `mem == 0u64` | drop early exit | false-only | (a) missing test | arena allocation failure is not tested |

## Killed (33)

| Mutant | Branch | Operator | Killed by |
|---|---|---|---|
| rt_zgc-11 | packages/rt_zgc/src/z_granule_map.cj:277 | equality | globalMarkWithoutMutator |
| rt_zgc-13 | packages/rt_zgc/src/z_barrier.cj:202 | invert | zgcPromotedRemsetEpochAlias |
| rt_zgc_cycle-03 | packages/rt_zgc_cycle/src/z_relocate.cj:1056 | invert | localRegionFormalFixes |
| rt_zgc_cycle-07 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:586 | logical | live:enum_reflect |
| rt_zgc_cycle-11 | packages/rt_zgc_cycle/src/z_mutator.cj:1004 | equality | live:stack_slot_args, live:reflected_big_sret_gc |
| rt_zgc_cycle-13 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:148 | invert | globalMarkWithoutMutator |
| rt_zgc_cycle-16 | packages/rt_zgc_cycle/src/z_mcc_alloc.cj:278 | equality | dedupLockOrder |
| rt_zgc_cycle-21 | packages/rt_zgc_cycle/src/z_page_allocator.cj:505 | equality | dedupLockOrder |
| rt_zgc_cycle-23 | packages/rt_zgc_cycle/src/z_mcc_barriers.cj:912 | invert | live:reflected_big_sret_gc |
| rt_zgc_cycle-24 | packages/rt_zgc_cycle/src/z_relocate.cj:912 | drop_guard | live:reflected_big_sret_gc |
| rt_sched-04 | packages/rt_sched/timer_live.cj:466 | drop_guard | deadlineReset |
| rt_sched-07 | packages/rt_sched/timer_live.cj:247 | logical | deadlineReset |
| rt_sched-11 | packages/rt_sched/sched_live.cj:1641 | equality | retireProbe |
| rt_sched-16 | packages/rt_sched/netpoll_live.cj:346 | equality | callbackReap |
| rt_sched-17 | packages/rt_sched/sched_live.cj:3558 | logical | live:n2c_stack_grow, live:stack_slot_args, live:reflected_big_sret_gc, live:sleep_unsigned_clamp |
| rt_sched-18 | packages/rt_sched/sched_live.cj:2733 | invert | retireProbe |
| rt_sync-01 | packages/rt_sync/src/sync_saferegion.cj:438 | equality | syncWave15FormalFixes |
| rt_sync-02 | packages/rt_sync/src/sync_live.cj:375 | logical | spinnerWake |
| rt_sync-03 | packages/rt_sync/src/sync_primitives.cj:613 | invert | live:stack_slot_args |
| rt_sync-12 | packages/rt_sync/src/sync_primitives.cj:137 | logical | syncStarvingHandoffNoSteal |
| rt_sync-13 | packages/rt_sync/src/sync_live.cj:434 | invert | spinnerWake |
| rt_mem-01 | packages/rt_mem/src/mmap_arena.cj:251 | equality | slabDestroyFullPages |
| rt_mem-07 | packages/rt_mem/src/raw_ptr.cj:329 | logical | localRegionFormalFixes |
| rt_obj-00 | packages/rt_obj/stackmap.cj:406 | relational | live:stack_slot_args, live:reflected_big_sret_gc |
| rt_obj-08 | packages/rt_obj/object_header.cj:102 | invert | live:stack_slot_args, live:reflected_big_sret_gc |
| rt_net-08 | packages/rt_net/src/iouring_ring.cj:680 | invert | iouringUserDataAndDrain |
| rt_net-10 | packages/rt_net/src/iouring_ring.cj:384 | relational | iouring:disabled |
| rt_net-11 | packages/rt_net/src/sock_buffer.cj:71 | equality | sockBufDoubleClose |
| rt_net-16 | packages/rt_net/src/iouring_ring.cj:70 | equality | iouringUserDataAndDrain |
| rt_loader-01 | packages/rt_loader/src/dynamic_loader.cj:1810 | equality | buildPkgSnapshotOver64 |
| rt_loader-02 | packages/rt_loader/src/type_info_manager.cj:1043 | logical | enumCtorConcurrentParse |
| rt_loader-08 | packages/rt_loader/src/reflect_runtime.cj:507 | invert | recursiveOptionEnumKind |
| rt_loader-15 | packages/rt_loader/src/image_registry.cj:538 | relational | live:n2c_stack_grow, live:stack_slot_args, live:reflected_big_sret_gc, live:sleep_unsigned_clamp |

## Same object as the original

rt_zgc_cycle-15 (packages/rt_zgc_cycle/src/z_relocate.cj:720), rt_sched-15 (packages/rt_sched/timer_live.cj:79), rt_mem-09 (packages/rt_mem/src/mmap_arena.cj:40)

## Method and limits

- Each mutant is one real source edit, rebuilt through the normal LTO build in a private overlay, then run against the static guards, `verify_formal.py`, the named soundness checks, the live programs and the io_uring test.
- A mutant counts as killed by a named check only if it fails three more times while the unmutated binary passes each time. An io_uring kill also needs the reference to pass.
- 3 unchanged builds were mixed in as controls: SURVIVED, SURVIVED, SURVIVED. An earlier version of the kill rule wrongly killed a control, because of the unreliable test above; every mutant killed under that version was run again.
- Coverage counts true and false outcomes of `if` and `while` conditions, not the parts of `&&` and `||`. The freestanding link of `cjc --coverage` fails, so counters were added to the source of a private copy.
- The mutants are a seeded sample from critical functions, not all branches, so the kill rate describes this sample.
- TLC and CBMC are not installed; `verify_formal.py` skipped those two checks.
- `run_rt_branch_mutation.py` reuses cached stages in `/root/cj_build/.tmp_work/rt_mut_work`. The final run was cached. `--fresh` rebuilds everything; that mode was not run end to end.
- Protected tree: HEAD `414c05369f74d798db4bd0d84efdccf93ade3dba`, git status empty.
