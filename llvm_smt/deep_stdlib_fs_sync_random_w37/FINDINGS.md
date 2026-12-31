# Wave 37 stdlib findings

The 14 Z3 SAT witnesses in `witnesses.json` describe states permitted by the models. They are separate from the 439 UNSAT proofs and the 439 SAT mutation controls. A witness alone does not establish public reachability or a particular runtime exception.

Locations are relative to `STDLIB_ROOT` and use the source hashes in `sources.json`. Each entry gives the symbol's declaration, the exact model values, the relevant operations, and a proposed fix. No source changes were applied.

## Windows paths

### `windows_empty_root_449`

- `stdlib/libs/std/fs/utils.cj:449` — `getRootLen`

**Z3 SAT** `length=0, index=0`

With local mode enabled, an empty string skips the drive and prefix branches. The slash test at `fs/utils.cj:470` reads `raw[0]` from an empty array. This is a helper precondition. The local `Path.parent` and `Path.fileName` accessors reject empty paths at `fs/path.cj:103` and `fs/path.cj:123`, and `Path.normalize` handles them at `fs/path.cj:330`.

**Recommended fix** Return zero when `raw.size == 0` immediately after obtaining the bytes. Test the empty path with local mode enabled.

### `windows_empty_root_506`

- `stdlib/libs/std/fs/utils.cj:506` — `getRootLen`

**Z3 SAT** `length=0, index=0`

With local mode disabled, the same empty input reaches `isSlash(raw[0])` at `fs/utils.cj:527`. Checks in `Path.parent`, `Path.fileName` and `Path.normalize` at `fs/path.cj:95`, `fs/path.cj:115` and `fs/path.cj:330` keep this input out of those public call paths.

**Recommended fix** Add the same early zero return to this overload and test with local mode disabled.

## Timers and queues

### `timer_cancel_gap`

- `stdlib/libs/std/sync/timer.cj:230` — `Timer.cancel`
- `stdlib/libs/std/sync/timer.cj:526` — `TimerScheduler.schedule`
- `stdlib/libs/std/sync/timer.cj:574` — `TimerScheduler.addCancelCount`

**Z3 SAT** `initial=0, enabled=True, queued=True, accounted=False, between=-1, settled=0`

Cancellation disables the timer and publishes `cancelAccounted` at lines 231–232. Before line 233 increments the counter, the scheduler can remove the disabled timer, clear the flag and decrement the counter at lines 536–540. The delayed increment at line 575 restores zero. The cleanup decision at lines 511–514 can observe the transient negative count.

**Recommended fix** Reserve the increment before publishing the flag and roll it back if publication fails. Keep the membership recheck and let only the thread that clears a published flag subtract its reservation. Test removal on both sides of publication while preserving nonblocking cancellation.

### `ring_rollover`

- `stdlib/libs/std/collection/concurrent/array_blocking_queue.cj:490` — `ArrayBlockingQueue.getIndex`
- `stdlib/libs/std/collection/concurrent/array_blocking_queue.cj:485` — `ArrayBlockingQueue.getRound`
- `stdlib/libs/std/collection/concurrent/array_blocking_queue.cj:330` — `ArrayBlockingQueue.tryAdd`
- `stdlib/libs/std/collection/concurrent/array_blocking_queue.cj:389` — `ArrayBlockingQueue.tryClaimRemove`

**Z3 SAT** `ticket=18446744073709551615, lastSlot=0, nextSlot=0, expected=1`

At capacity three, the maximum UInt64 ticket selects slot zero. The wrapping increments at lines 339 and 406 restart the ticket at zero. The next index repeats slot zero while the unbounded successor selects slot one. The witness concerns slot arithmetic at rollover.

**Recommended fix** Choose a counter period containing an even number of complete rounds so slot order and round parity both repeat correctly. Use that period for increments, distance and fullness checks. Test capacity three with counters initialized just before wrap.

### `ring_mixed_snapshot`

- `stdlib/libs/std/collection/concurrent/array_blocking_queue.cj:97` — `ArrayBlockingQueue.size`

**Z3 SAT** `capacity=1, oldFront=0, newRear=2, reported=2`

Start with a full one-slot queue and read front zero at line 99. A consumer removes the item and a producer adds its replacement. Line 100 reads rear two, so line 101 reports two even though occupancy never exceeded one. Lines 91–94 explicitly allow inaccurate concurrent reads.

**Recommended fix** Document that the estimate can exceed capacity. If a consistent sample is needed, reread the front after loading the rear and retry on change, with rollover-aware distance checks. Keep admission decisions independent of this estimate.

## AST tokens

### `concat_child_mutation`

- `stdlib/libs/std/ast/tokens.cj:569` — `ConcatTokens.init`
- `stdlib/libs/std/ast/tokens.cj:201` — `Tokens.append`
- `stdlib/libs/std/ast/tokens.cj:582` — `ConcatTokens.size`

**Z3 SAT** `left=1, right=1, afterAppend=2, cached=2, actual=3`

The constructor retains both children and caches their total at lines 574–576. Appending through the original left reference at line 202 grows that child to two. Line 584 still returns two for the whole concatenation, so `ConcatTokens.get` rejects index two at line 590.

**Recommended fix** Snapshot mutable children when building a concatenation, or invalidate ancestor sizes on child changes. Test that iteration, indexing and size agree after mutating an original child.

### `concat_self_append`

- `stdlib/libs/std/ast/tokens.cj:643` — `ConcatTokens.append`
- `stdlib/libs/std/ast/tokens.cj:569` — `ConcatTokens.init`

**Z3 SAT** `left=1, oldSize=2, newCache=4, nestedCache=3, nestedChildSum=5`

For `x.append(x)`, line 644 creates a right subtree containing the old one-token right child and a reference to `x`. The subtree caches three. Line 645 doubles the outer cache to four, so the nested node now sees child sizes one and four. Its cached three disagrees with their sum of five, and the reference back to `x` forms a cycle.

**Recommended fix** Snapshot the argument before changing the right child when it contains the receiver, or reject cyclic appends explicitly. Test direct self-append and indirect aliases.

### `concat_refresh`

- `stdlib/libs/std/ast/tokens.cj:73` — `Tokens.refreshPosition`
- `stdlib/libs/std/ast/tokens.cj:55` — `refreshTokensPosition`

**Z3 SAT** `logical=2, backing=0, refreshed=0`

The top-level helper calls the inherited method. Lines 75–78 iterate and replace the backing list, which is always empty for `ConcatTokens` by the invariant at line 558. Both logical tokens remain in the children and neither position gets refreshed.

**Recommended fix** Dispatch refresh through a method that handles concatenations. Rebuild both subtrees with refreshed positions or materialize the logical sequence and return the refreshed result. Test positions in both children.

### `concat_closed_end`

- `stdlib/libs/std/ast/tokens.cj:605` — `ConcatTokens.[]`

**Z3 SAT** `size=2, inclusive=9223372036854775807, exclusive=9223372036854775808`

Line 618 adds one to a closed range's inclusive endpoint before the bounds check at line 626. The mathematical result exceeds `Int64.Max`, so the conversion itself can overflow before the documented range error is raised.

**Recommended fix** Reject a closed endpoint at or above `size` before adding one. Preserve the existing start, order and stride checks. Test both `size - 1` and `Int64.Max`.

### `tokens_short_header`

- `stdlib/libs/std/ast/tokens.cj:89` — `Tokens.init`

**Z3 SAT** `buffer=1, needed=4`

One byte passes the empty-buffer check at line 90. The count slice at line 94 requests four bytes. Nonempty buffers of two or three bytes have the same problem.

**Recommended fix** Preserve the empty encoding. Reject truncated nonempty headers before slicing and check remaining bytes before each subsequent field or variable-length payload.

### `token_wire_width`

- `stdlib/libs/std/ast/tokens.cj:309` — `Tokens.toBytes`
- `stdlib/libs/std/ast/tokens.cj:328` — `Tokens.toBytes`

**Z3 SAT** `count=4294967296, wireMaximum=4294967295`

The first count above `UInt32.Max` fits the in-memory Int64 size but cannot be encoded in the four-byte header. Lines 319 and 338 narrow the count after sizing and allocation. The model checks representability without assuming an allocation of this size succeeds.

**Recommended fix** Check the count against `UInt32.Max` in both overloads before computing the buffer size or allocating. Return a clear serialization error for oversized sequences. Test the boundary with a count-only helper.

## SQL resource pools

### `pool_double_rollback`

- `stdlib/libs/std/database/sql/resource_pool.cj:242` — `ResourcePool.createEntry`
- `stdlib/libs/std/database/sql/resource_pool.cj:216` — `ResourcePool.acquire`
- `stdlib/libs/std/database/sql/resource_pool.cj:167` — `ResourcePool.getIdleEntry`

**Z3 SAT** `reserved=2, afterFinally=1, afterCatch=0`

Assume one existing entry and one new reservation. The pool closes during construction and the destructor at line 259 throws. The callee's `finally` decrements at line 263, then the caller's `catch` decrements again at line 233. The replacement path has the same cleanup at line 209. Both positive-count guards pass, so the existing entry loses its count.

**Recommended fix** Give one scope ownership of each reservation. Have `createEntry` release it exactly once on every unsuccessful exit, including constructor and destructor exceptions, and remove both caller decrements. Test closure during construction with a throwing destructor and another live entry.

### `pool_close_in_use`

- `stdlib/libs/std/database/sql/resource_pool.cj:357` — `ResourcePool.close`
- `stdlib/libs/std/database/sql/pooled_datasource.cj:191` — `PooledDatasource.close`

**Z3 SAT** `live=1, idle=0, outstanding=1`

The drain at `resource_pool.cj:364` finds nothing while one connection is checked out. The wrapper then calls `datasource.close()` at `pooled_datasource.cj:196`. Its contract at line 187 promises to block until all connections are returned and closed. The pool provides no such wait, so completion depends on the underlying datasource.

**Recommended fix** Stop new acquisitions, drain idle entries and wait on a condition until outstanding reservations and destruction work finish. Signal after the final decrement, release the mutex while waiting and close the underlying datasource only after the drain completes.

### `pool_idle_deferred`

- `stdlib/libs/std/database/sql/resource_pool.cj:283` — `ResourcePool.release`
- `stdlib/libs/std/database/sql/resource_pool.cj:382` — `ResourcePool.appendLegalIdleEntry`

**Z3 SAT** `live=2, idle=1, maxSize=2, maxIdle=1, afterRelease=2`

A valid return passes the total-capacity checks at line 304 and joins the idle queue at line 306. The idle count reaches two despite a configured limit of one. The maintenance sweep applies the smaller limit at lines 384–387. This shows deferred enforcement. The witness does not establish that the excess persists after a sweep.

**Recommended fix** Apply `min(maxIdleSize, maxSize)` under the mutex before requeueing, then discard excess entries outside the mutex. If deferred enforcement is intended, document when the idle count can exceed the setting.
