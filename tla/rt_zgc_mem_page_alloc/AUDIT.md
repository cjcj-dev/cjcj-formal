# ZGC page allocator / virtual-memory mapper: audit notes

Source: `/root/cj_build/wt_009_rt` at 450f72d (read-only). Paths are under `packages/`.
Run: `python3 run_rt_zgc_mem_page_alloc.py [--rt DIR]`.

## Findings (non-blocking)

| Id | Location | Status |
|----|----------|--------|
| F1 | `rt_zgc_cycle/src/z_mcc_alloc.cj:143` `zTryPinnedPage` | reachable from the exported ABI; modelled |
| F2 | `rt_zgc_cycle/src/z_mcc_alloc.cj:246` `zMccNewPinnedObject` | exported path; source reading only |
| F8 | `rt_zgc_cycle/src/z_page_allocator.cj:401` `zReserveNewLocked` | allocator-level trace in the model |
| F3 | `rt_zgc_cycle/src/z_page_allocator.cj:359` `zUncommitLocked` | latent, no production caller found |
| F4 | `rt_zgc_cycle/src/z_page_allocator.cj:612` `zPageSizeFor` | latent, no production caller found |
| F5 | `rt_zgc_cycle/src/z_mutator.cj:773` `zMutatorAlloc` | latent, only test callers found |
| F6 | `rt_zgc_cycle/src/z_heap.cj:870` `zTlabLiveExtendedEnd` | latent, only test callers found |

None was reproduced by running the real runtime. All seven are in `rt_zgc_cycle`, which holds the
allocator itself. No confirmed bug was found in `rt_mem` or `rt_zgc`; see the observations below.

**F1.** Pinned medium pages are sized with `zPageSizeFor` (always 32 MiB); ordinary medium pages use
`zCyclePageSize` (1 MiB for a 256 MiB heap). Only SMALL pages are kept in `ZH_PINNED_PAGE`, so each pinned
object over 256 KiB and up to 4 MiB takes a whole 32 MiB page.
Counterexamples: a 300 KiB pinned object on an empty 16 MiB heap gets OOM (the minimum heap is 6 MiB);
a 256 MiB heap holds 8 of them, 2.4 MiB of data. Entry: `MCC_NewPinnedObject`.
Suggested fix: size the page with `zCyclePageSize`, and consider sharing medium pinned pages.

**F2.** `zMccNewObjectSlow` returns 0 when `h == 0 || m == 0`; `zMccNewPinnedObject` does not check.
If heap creation fails (for example `mmap` refused), `zAllocPinnedBytes` (line 101) loads from
`0 + ZH_HEAP_BASE`. Suggested fix: add the same guard.

**F8.** `zReserveNewLocked` tries one VMEM extent, then the untouched tail, never the two together, and
`VIRTUAL_TOP` never goes down. Trace (unit 2 MiB, 14 MiB heap, 28 MiB virtual):
alloc 3 at 0, 1 at 3, 1 at 4, 1 at 5; free 0; alloc 4 at 6; free 4; free 6; alloc 5 fails.
Only 2 of 7 units are used, and `[6,14)` is 8 contiguous free units: VMEM `[6,10)` plus tail `[10,14)`.
The trace has only alloc and free, no injected failure. A collection that moves or frees pages may hide it.
Suggested fix: if the VMEM extent ending at `VIRTUAL_TOP` plus the tail is large enough, take it and bump top.

**F3.** `bytes = 2^64-1`: `zAlign` wraps, so `want = take = 0`; Linux accepts zero-length `madvise` and
`mprotect` (checked by the BFS script); the loop never ends, with ALLOC_LOCK held.
Callers: `zUncommit`, `ZPageCache.evict`.

**F4.** `bytes > 2^64-2MiB`, type LARGE: size wraps to 0. `zCalcArrayBytes` protects the managed path.

**F5.** `count = 2^61, unit = 8`: `16 + count*unit` wraps to 16 bytes.

**F6.** `sizeBytes > hardEnd - top`: `spare` underflows and the returned end is past `hardEnd`.

## Observations, not reported as findings

- Fragmentation: virtual space is 2 x max (`z_mcc_runtime.cj:330`), so well-placed small pages can block a
  large request even without F8. This is a design limit.
- `rt_zgc/src/z_mark_stack.cj:734` can loop forever if `workerId >= workerCount` (contract violation).
- `ZPageTableIterator` (`rt_zgc/src/z_page_table.cj:185`) could skip a page if a freed descriptor is reused mid-iteration.
- `mmapSlabFree` (`rt_mem/src/mmap_arena.cj:313`) has no double-free check and ignores `vmemRelease` failure.
- `zPartitionLiveIncreaseCapacity` (`z_page_allocator.cj:725`) underflows if capacity > max.

## What is checked

- TLC: no overlap, exact tiling of `[0,top)`, `CAPACITY <= MAX`, counters equal the extents, extents always
  coalesced, commit-failure and no-descriptor rollback. VIRT=8, MAX=4, sizes 1-3. Five negative controls.
- Python BFS: the same properties on a copy of the real bins, bitmask, bin links, LRU links and boundary map
  (V=6, MAX=3), plus a 6000-step random run on a 4096-granule space. Two negative controls.
- Z3: alignment, page-table index bounds, bins, OOM threshold and headroom. Witnesses for F1, F3-F6.

## Limits

- The TLC and BFS results are exhaustive only for the small sizes given above.
- Models were written by hand from the source. Allocation under ALLOC_LOCK is treated as atomic.
- The page table is a flat one-level array, so "radix index" means `offset >> shift`.
- Read: all non-test sources in `rt_mem/src` and `rt_zgc/src`, and the allocator parts of `rt_zgc_cycle`.
  Tests were not audited. Not read in `rt_zgc_cycle`: `z_remembered_set`, `z_relocate`, `z_mcc_barriers`,
  `z_mcc_local`, `z_roots_live`, `z_object`; `z_driver` only in part.
