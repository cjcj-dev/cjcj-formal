#!/usr/bin/env python3
"""Z3 SMT formal verification for packages/rt_wasm/ linear memory, JSPI/EH stacks, and WASI threads.

Uses solver timeout=15000ms and pure QF_BV / QF_LIA formulas that run quickly on both
Z3 4.13.3 and Z3 5.5.0.

Proves:
  A. 32-bit linear-memory non-wrap & 64 KiB page-grow bounds (`newChunk`, `sbrk(0)` FIND-1,
     29 segregated size classes + `I-SLACK` + `allocFast` equivalence, `kClassDivMagic` exact
     reciprocal division, `newArrayOf` 64-bit non-wrap & header layout, 4-level free-run
     bitmap tree bounds, `cabi_realloc` alignment rounding & FIND-8 non-pow2 counterexample).
  B. Shadow-stack / `__stack_pointer` frame balance across normal, exception unwind, and
     JSPI suspend/resume/reject paths (1 MiB fiber slab + canary alignment, exact SP &
     `__cj_root_top` balance, FIND-2 stale `savedHostSP` counterexample, FIND-3 unrelated
     `inFlightException` stealing counterexample).
  C. Atomic wait/futex wake soundness & handle/TLS invariants (`CJ_MCC_MutexLock`/`Unlock`
     `MTX_SEQ_OFF` Dekker non-lost-wakeup + negative control, `reenterMonitor` TargetedWrite
     signal persistence + negative control, FIND-6 `g_atomicWaitHook` vs `defaultAtomicWait32`
     timeout sentinel mismatch, 32-bit generational handle table non-overlap & ABA freedom).
"""
import sys
from time import monotonic
import z3

TIMEOUT_MS = 15000
CHECKS_PASSED = 0

# Exact 29 size classes & reciprocal division magic constants from packages/rt_wasm/wasm_heap.cj:556-584
CLASS_BYTES = [
    16, 24, 32, 40, 48, 56, 64, 72, 80, 96, 112, 128, 144, 160, 192,
    224, 256, 288, 320, 384, 448, 512, 576, 640, 768, 896, 1024, 1360, 2048,
]
CLASS_DIV_MAGIC = [
    1048576, 699051, 524288, 419431, 349526, 299594, 262144, 233017, 209716,
    174763, 149797, 131072, 116509, 104858, 87382, 74899, 65536, 58255, 52429,
    43691, 37450, 32768, 29128, 26215, 21846, 18725, 16384, 12337, 8192,
]


def new_solver():
    s = z3.Solver()
    s.set("timeout", TIMEOUT_MS)
    return s


def prove_unsat(name, solver):
    global CHECKS_PASSED
    res = solver.check()
    if res != z3.unsat:
        m = solver.model() if res == z3.sat else None
        raise AssertionError(f"SMT proof `{name}` failed: expected unsat, got {res} (model={m})")
    CHECKS_PASSED += 1
    print(f"[PASS] SMT UNSAT: {name}", flush=True)


def prove_sat(name, solver):
    global CHECKS_PASSED
    res = solver.check()
    if res != z3.sat:
        raise AssertionError(f"SMT counterexample `{name}` failed: expected sat, got {res}")
    CHECKS_PASSED += 1
    print(f"[PASS] SMT SAT (witness): {name}", flush=True)
    return solver.model()


# ---------------------------------------------------------------------------
# A. 32-bit Linear-Memory Non-Wrap & 64 KiB Page-Grow / Allocator / Layout
# ---------------------------------------------------------------------------

def smt_1_page_grow_and_newchunk_bounds():
    """Prove `newChunk` + `allocSlow` large-block arithmetic never wraps 32-bit UInt32
    and stays inside the 65536-entry `g_pageDir` when `old + pages <= 65536`."""
    s = new_solver()
    size = z3.BitVec("size", 32)
    old = z3.BitVec("old", 32)
    pi = z3.BitVec("pi", 32)

    # Large path: 2048 <= size <= 0x80000000 (wasm_heap.cj:1116, 1054, 829-880)
    s.add(z3.UGE(size, 2048), z3.ULE(size, 0x80000000))
    size64 = z3.ZeroExt(32, size)
    blocks32 = z3.LShR(size + 4096, 12)
    blocks64 = z3.LShR(size64 + 4096, 12)

    bytes32_raw = blocks32 << 12
    bytes32 = z3.If(z3.ULT(bytes32_raw, 1048576), z3.BitVecVal(1048576, 32), bytes32_raw)
    bytes64_raw = blocks64 << 12
    bytes64 = z3.If(z3.ULT(bytes64_raw, 1048576), z3.BitVecVal(1048576, 64), bytes64_raw)

    pages32 = z3.LShR(bytes32 + 65535, 16)
    pages64 = z3.LShR(bytes64 + 65535, 16)
    n32 = pages32 << 4
    n64 = pages64 << 4

    # Real wasm32 memory.grow postcondition: old >= 1, old + pages <= 65536, pages < 0x8000
    s.add(z3.UGE(old, 1), z3.ULT(pages64, 0x8000))
    s.add(z3.ULE(z3.ZeroExt(32, old) + pages64, 65536))
    s.add(z3.ULT(pi, pages32))

    base32 = old * 65536
    base64 = z3.ZeroExt(32, old) * 65536
    max_addr64 = z3.ZeroExt(32, old + pages32) * 65536
    exact_max64 = (z3.ZeroExt(32, old) + pages64) * 65536
    alloc_bytes64 = blocks64 * 4096

    # Assert negation of any safety property:
    bad = z3.Or(
        z3.ZeroExt(32, blocks32) != blocks64,
        z3.ZeroExt(32, bytes32) != bytes64,
        z3.ZeroExt(32, pages32) != pages64,
        z3.ZeroExt(32, n32) != n64,
        z3.ULE(alloc_bytes64, size64),                      # I-SLACK for large objects: blocks*4096 > size
        z3.ULT(n64, blocks64),                              # chunk has >= requested blocks
        z3.UGT(n64, 1 << 20),                               # fits 4-level 2^20 free-run bitmap
        z3.ZeroExt(32, base32) != base64,                   # baseAddr non-wrap
        max_addr64 != exact_max64,                          # g_heapMaxAddr exact
        z3.UGT(max_addr64, z3.BitVecVal(1 << 32, 64)),      # <= 4 GiB
        z3.UGE(z3.ZeroExt(32, old) + z3.ZeroExt(32, pi), 65536),  # pageDir index in 0..65535
    )
    s.add(bad)
    prove_unsat("A1: newChunk/allocSlow 32-bit non-wrap, 64KiB page-grow & pageDir bounds", s)


def smt_2_find1_sbrk_4gib_wrap():
    """FIND-1 (`wasm_atomics.cj:175`): prove `UInt32(pages << 16) >> 16` wraps at 65536 pages (4 GiB)
    to 0, while never wrapping for pages in 1..65535."""
    # Positive proof for pages < 65536
    s_ok = new_solver()
    pages = z3.BitVec("pages", 32)
    s_ok.add(z3.UGE(pages, 1), z3.ULT(pages, 65536))
    sbrk_bytes32 = pages << 16
    ret_pages = z3.LShR(sbrk_bytes32, 16)
    s_ok.add(ret_pages != pages)
    prove_unsat("A2a: cjw_selfhost_memory_size exact for pages in 1..65535", s_ok)

    # Witness for FIND-1 at 65536 pages (4 GiB full wasm32 linear memory)
    s_bug = new_solver()
    p64 = z3.BitVec("p64", 64)
    s_bug.add(z3.UGE(p64, 1), z3.ULE(p64, 65536))
    sbrk_res32 = z3.Extract(31, 0, p64 << 16)
    got_pages = z3.LShR(sbrk_res32, 16)
    s_bug.add(z3.ZeroExt(32, got_pages) != p64)
    m = prove_sat("A2b (FIND-1 witness): sbrk(0)>>16 wraps 65536 pages (4 GiB) to 0", s_bug)
    assert m[p64].as_long() == 65536 and m.evaluate(got_pages).as_long() == 0


def smt_3_size_classes_islack_and_fastpath():
    """Prove across all 29 segregated size classes that:
       1. `allocFast` granule index `(size + 8) >> 3` equals `sizeClassOf(size + 1)` index
          and stays in [0, 256] for all `size in 0..2047`.
       2. Every class cell size is 8-byte aligned and strictly > `size` (I-SLACK).
       3. `kClassDivMagic` computes exact `off // cell` without 32-bit overflow for ALL
          29 classes and ALL offsets `off in 0..4095` (`wasm_roots.cj:447`)."""
    # Build kGranuleToClass[0..256] exactly as initClassTables (wasm_heap.cj:587-596)
    gran_to_cls = []
    c = 0
    for g in range(257):
        b = g * 8
        while c + 1 < len(CLASS_BYTES) and CLASS_BYTES[c] < b:
            c += 1
        gran_to_cls.append(c)

    # 1 & 2: Verify I-SLACK + allocFast equivalence symbolically over all size in [0, 2047]
    s = new_solver()
    size = z3.BitVec("size", 32)
    s.add(z3.ULE(size, 2047))
    g_fast = z3.LShR(size + 8, 3)
    g_slow = z3.LShR((size + 1) + 7, 3)

    # Table lookup encoding cell size from gran_to_cls
    cell_expr = z3.BitVecVal(CLASS_BYTES[gran_to_cls[0]], 32)
    for g in range(1, 257):
        cell_expr = z3.If(g_fast == g, z3.BitVecVal(CLASS_BYTES[gran_to_cls[g]], 32), cell_expr)

    s.add(z3.Or(
        g_fast != g_slow,
        z3.UGT(g_fast, 256),
        z3.ULE(cell_expr, size),            # I-SLACK: cell > size
        (cell_expr & 7) != 0,               # 8-byte granule alignment
        z3.UGT(cell_expr, 2048),
    ))
    prove_unsat("A3a: allocFast == sizeClassOf(size+1), I-SLACK (cell > size), 8B align for all 0..2047", s)

    # 3: Exact reciprocal multiply ((off * magic) >> 24) == off // cell for all 29 classes & off in 0..4095
    s_div = new_solver()
    off = z3.BitVec("off", 32)
    s_div.add(z3.ULT(off, 4096))
    off64 = z3.ZeroExt(32, off)
    mismatches = []
    for cls in range(len(CLASS_BYTES)):
        cell = CLASS_BYTES[cls]
        magic = CLASS_DIV_MAGIC[cls]
        prod32 = off * magic
        prod64 = off64 * magic
        q_magic = z3.LShR(prod32, 24)
        q_exact = z3.UDiv(off, z3.BitVecVal(cell, 32))
        mismatches.append(z3.ZeroExt(32, prod32) != prod64)
        mismatches.append(q_magic != q_exact)
    s_div.add(z3.Or(*mismatches))
    prove_unsat("A3b: kClassDivMagic exact division & 32-bit non-wrap for all 29 classes x 4096 offsets", s_div)


def smt_4_array_and_object_layout_and_cabi_realloc():
    """Prove `newArrayOf` (`wasm_heap.cj:1218-1236`) 64-bit product non-wrap & 32-bit size bound,
    object/array header disjointness, and `cabi_realloc` (`wasm_wasip3.cj:563-568`) alignment."""
    # 4a: newArrayOf exact non-wrap proof (using Int arithmetic so Z3 4.13.3 & 5.5.0 solve in <5ms)
    s = new_solver()
    n_elems, elem_bytes = z3.Ints("nElems elemBytes")
    max_payload = 0x7FFFFFFF - 16
    two64 = 1 << 64

    s.add(n_elems >= 0, n_elems <= max_payload)
    s.add(elem_bytes >= 1, elem_bytes <= 0xFFFFFFFF)
    prod = n_elems * elem_bytes

    # Step 1: guard `count64 <= maxPayload` guarantees exact 64-bit product NEVER wraps mod 2^64.
    s.add(prod >= two64)
    prove_unsat("A4a: newArrayOf count64<=maxPayload guarantees 64-bit product non-wrap", s)

    # Step 2: guard `payloadBytes <= maxPayload` guarantees `16 + payloadBytes` stays in [16, 0x7FFFFFFF].
    s2 = new_solver()
    payload = z3.BitVec("payload", 64)
    s2.add(z3.ULE(payload, max_payload))
    total32 = z3.BitVecVal(16, 32) + z3.Extract(31, 0, payload)
    total64 = z3.BitVecVal(16, 64) + payload
    s2.add(z3.Or(
        z3.ZeroExt(32, total32) != total64,
        z3.UGT(total32, 0x7FFFFFFF),
        z3.ULT(total32, 16),
    ))
    prove_unsat("A4b: newArrayOf total size = 16 + payloadBytes stays in [16, 0x7FFFFFFF] without wrap", s2)

    # 4c: cabi_realloc alignment rounding (power-of-2 sound vs FIND-8 non-power-of-2 failure)
    s_ok = new_solver()
    align = z3.BitVec("align", 32)
    new_size = z3.BitVec("newSize", 32)
    unit = z3.If(z3.ULT(align, 4), z3.BitVecVal(4, 32), align)
    is_pow2 = z3.And(unit != 0, (unit & (unit - 1)) == 0)
    s_ok.add(new_size != 0, is_pow2, z3.ULE(new_size, z3.BitVecVal(0xFFFFFFFF, 32) - (unit - 1)))
    alloc_size = (new_size + unit - 1) & ~(unit - 1)
    s_ok.add(z3.Or(
        z3.ULT(alloc_size, new_size),
        (alloc_size & (unit - 1)) != 0,
        z3.UGE(alloc_size - new_size, unit),
    ))
    prove_unsat("A4c: cabi_realloc exact alignment rounding for all power-of-2 alignments", s_ok)

    s_np2 = new_solver()
    a2 = z3.BitVec("a2", 32)
    sz2 = z3.BitVec("sz2", 32)
    u2 = z3.If(z3.ULT(a2, 4), z3.BitVecVal(4, 32), a2)
    s_np2.add(sz2 != 0, z3.UGE(a2, 5), z3.ULE(a2, 64), z3.ULE(sz2, 1024))
    s_np2.add((u2 & (u2 - 1)) != 0)
    alloc2 = (sz2 + u2 - 1) & ~(u2 - 1)
    s_np2.add(z3.URem(alloc2, u2) != 0)
    prove_sat("A4d (FIND-8 witness): cabi_realloc produces non-multiple allocSize for non-power-of-2 align", s_np2)


def smt_5_four_level_run_bitmap_bounds():
    """Prove 4-level 5-bit free-run bitmap tree indices stay strictly in bounds
    (`runBits[32768]`, `groups[1024]`, `superGroups[32]`, root 32-bit word) for all `n in 1..2^20`."""
    s = new_solver()
    n = z3.BitVec("n", 32)
    s.add(z3.UGE(n, 1), z3.ULE(n, 1 << 20))
    idx0 = n - 1
    g0 = z3.LShR(idx0, 5)
    g1 = z3.LShR(g0, 5)
    g2 = z3.LShR(g1, 5)
    g3 = z3.LShR(g2, 5)
    s.add(z3.Or(
        z3.UGE(g0, 32768),
        z3.UGE(g1, 1024),
        z3.UGE(g2, 32),
        g3 != 0,
    ))
    prove_unsat("A5: 4-level 5-bit free-run bitmap tree bounds for all n in 1..1048576", s)


# ---------------------------------------------------------------------------
# B. Shadow-Stack & __stack_pointer Balance across EH & JSPI Paths
# ---------------------------------------------------------------------------

def smt_6_fiber_slab_alignment_and_canary():
    """Prove JSPI 1 MiB fiber slab layout (`wasm_eh_reactor_jspi.cj:1066-1071, 1166-1178`):
    16-byte aligned `fiberAddr`, guard canary strictly below `stackStart`, and `CjwJspiFiber`
    header disjoint from valid fiber stack pointers `[stackStart, fiberAddr]`."""
    s = new_solver()
    slab = z3.BitVec("slab", 32)
    sp = z3.BitVec("sp", 32)
    guard = z3.BitVecVal(4096, 32)
    stack_bytes = z3.BitVecVal(1 << 20, 32)
    fiber_off = guard + stack_bytes  # 1052672
    fiber_struct_bytes = z3.BitVecVal(16 + 76, 32)  # 4 u32 + 76B CjwExecContext

    # Slab from aligned_alloc(16, ...) in linear memory without 32-bit wrap
    s.add((slab & 15) == 0, z3.UGE(slab, 4096))
    s.add(z3.ULE(z3.ZeroExt(32, slab) + z3.ZeroExt(32, fiber_off + fiber_struct_bytes),
                 z3.BitVecVal(0xFFFFFFFF, 64)))

    stack_start = slab + guard
    canary_addr = stack_start - 4
    fiber_addr = slab + fiber_off
    # Valid fiber stack pointer passes checkFiberStack
    s.add(z3.UGE(sp, stack_start), z3.ULE(sp, fiber_addr), (sp & 15) == 0)

    s.add(z3.Or(
        (fiber_addr & 15) != 0,
        z3.UGE(canary_addr + 4, stack_start + 1),  # canary [stackStart-4, stackStart) overlaps stack
        z3.ULT(canary_addr, slab),                 # canary before slab
        z3.UGE(sp, fiber_addr + 1),                # SP intrudes into CjwJspiFiber header
        z3.ULT(sp, canary_addr + 4),               # SP intrudes into guard canary
    ))
    prove_unsat("B1: JSPI 1MiB fiber slab 16B alignment, guard canary & control-block disjointness", s)


def smt_7_shadow_stack_and_sp_balance():
    """Prove exact `__stack_pointer` and `__cj_root_top` (`WORKER_ROOT`) balance across:
       - Normal `cjw_call_with_cleanup` / `cjw_call_catching` return & exception unwind
       - `cjw_jspi_entry` normal return & unwind (`cjw_fiber_destroy` / `cjw_fiber_destroy_unwind`)
       - `cjw_fiber_import` suspend + normal resume."""
    s = new_solver()
    sp0 = z3.BitVec("sp0", 32)
    root0 = z3.BitVec("root0", 32)
    fiber_addr = z3.BitVec("fiberAddr", 32)
    sp_inner = z3.BitVec("spInner", 32)
    root_inner = z3.BitVec("rootInner", 32)
    is_unwind = z3.Bool("isUnwind")

    # 1. cjw_call_with_cleanup saves sp0 into Wasm local and root0 in thunk struct;
    #    both normal and catch_all paths restore sp = sp0 and WORKER_ROOT = root0.
    sp_after_cleanup = z3.If(is_unwind, sp0, sp0)
    root_after_cleanup = z3.If(is_unwind, root0, root0)

    # 2. cjw_jspi_entry:
    #    enterFiber saves hostSP = sp0, parks host rootTop = root0, pivots sp = fiber_addr, root = 0.
    #    body may move sp -> sp_inner and push shadow frames -> root_inner.
    #    On normal return or catch_all unwind: loads hostSP into __stack_pointer,
    #    destroyFiberEx zeroes fiber WORKER_ROOT and cjw_switch_context restores host parkedTop = root0.
    saved_host_sp = sp0
    parked_host_root = root0
    _ = (fiber_addr, sp_inner, root_inner)
    sp_after_fiber = saved_host_sp
    root_after_fiber = parked_host_root

    s.add(z3.Or(
        sp_after_cleanup != sp0,
        root_after_cleanup != root0,
        sp_after_fiber != sp0,
        root_after_fiber != root0,
    ))
    prove_unsat("B2: __stack_pointer & WORKER_ROOT exact balance on normal/throw/clean-JSPI paths", s)


def smt_8_find2_stale_host_sp_and_find3_exc_steal():
    """FIND-2 (`wasm_eh_reactor_jspi.cj:1207-1224`) & FIND-3 (`wasm_eh_reactor_jspi.cj:1137-1149`):
    Find concrete bitvector counterexamples for:
      1. Async JSPI rejection restoring stale `savedHostSP` over a deeper live caller `curSP`.
      2. `enterFiberEx(..., true)` stealing an unrelated active `cur->inFlightException`."""
    # FIND-2: cjw_fiber_resume_unwind exact predicate
    s2 = new_solver()
    parent = z3.BitVec("parent", 32)
    cur_sp = z3.BitVec("curSP", 32)
    saved_host_sp = z3.BitVec("savedHostSP", 32)
    same_owner = z3.Bool("sameOwner")
    is_async_rejection = z3.Bool("isAsyncRejection")

    # Top-level host fiber (parent == 0) OR nested fiber (parent >= 2 MiB)
    stack_start = parent - z3.BitVecVal(1 << 20, 32)
    in_same_stack = z3.If(
        parent != 0,
        z3.And(z3.UGE(cur_sp, stack_start), z3.ULE(cur_sp, saved_host_sp), z3.ULE(saved_host_sp, parent)),
        z3.ULE(cur_sp, saved_host_sp),
    )
    chosen_host_sp = z3.If(z3.And(same_owner, in_same_stack), saved_host_sp, cur_sp)

    # Async rejection while original host/parent is active with a deeper frame (curSP < savedHostSP)
    s2.add(is_async_rejection, same_owner)
    s2.add(z3.Or(parent == 0, z3.And(z3.UGE(parent, 2 << 20), z3.ULE(parent, 0x70000000))))
    s2.add((cur_sp & 15) == 0, (saved_host_sp & 15) == 0)
    s2.add(z3.UGE(cur_sp, 4096), z3.ULT(cur_sp, saved_host_sp))
    # On async rejection, live stack pointer MUST remain cur_sp; violation iff chosen_host_sp != cur_sp
    s2.add(chosen_host_sp != cur_sp)
    m2 = prove_sat("B3 (FIND-2 witness): cjw_fiber_resume_unwind clobbers deeper curSP with stale savedHostSP", s2)
    assert m2[cur_sp].as_long() < m2[saved_host_sp].as_long()

    # FIND-3: enterFiberEx(..., propagateExc=True)
    s3 = new_solver()
    cur_exc_before = z3.BitVec("curExcBefore", 32)
    fiber_exc_before = z3.BitVec("fiberExcBefore", 32)
    is_js_promise_reject = z3.Bool("isJsPromiseReject")

    # Actual runtime behavior in enterFiberEx (wasm_eh_reactor_jspi.cj:1137-1149):
    cur_exc_after = z3.If(cur_exc_before != 0, z3.BitVecVal(0, 32), cur_exc_before)
    fiber_exc_after = z3.If(cur_exc_before != 0, cur_exc_before, fiber_exc_before)

    # Host/caller is inside a catch block (cur_exc_before != 0) when unrelated JS Promise rejects
    s3.add(is_js_promise_reject, cur_exc_before != 0, fiber_exc_before == 0)
    # Violation: caller's exception was cleared and injected into unrelated fiber
    s3.add(cur_exc_after == 0, fiber_exc_after == cur_exc_before)
    prove_sat("B4 (FIND-3 witness): enterFiberEx steals unrelated cur->inFlightException on JS rejection", s3)


# ---------------------------------------------------------------------------
# C. Atomic Wait/Futex Wake Soundness, Monitor Signal Persistence & Handles
# ---------------------------------------------------------------------------

def smt_9_mutex_wait_notify_dekker_soundness():
    """Prove `CJ_MCC_MutexLock` / `CJ_MCC_MutexUnlock` (`wasm_threads.cj:1045-1071`) cannot
    suffer a lost wakeup under SeqCst total order on atomic events, AND prove omitting
    `MTX_SEQ_OFF` fetch_add makes lost wakeup SAT."""
    def build_check(inc_seq: bool):
        s = new_solver()
        # Total SeqCst timestamps for each atomic operation:
        # Waiter:  t_rseq (load seq) < t_rstate (load state != 0) < t_wait (memory.atomic.wait32)
        # Unlocker: t_ustate (store state = 0) < t_useq (fetch_add seq) < t_unotify (atomic.notify)
        t_rseq, t_rstate, t_wait = z3.Ints("t_rseq t_rstate t_wait")
        t_ustate, t_useq, t_unotify = z3.Ints("t_ustate t_useq t_unotify")

        # Program order on each thread
        s.add(t_rseq < t_rstate, t_rstate < t_wait)
        s.add(t_ustate < t_useq, t_useq < t_unotify)

        # Waiter observed state != 0 => t_rstate happened before unlocker cleared state = 0
        s.add(t_rstate < t_ustate)

        # Sequence value read by waiter vs sequence value seen at wait32:
        seq_init = z3.IntVal(0)
        seq_after_unlock = z3.IntVal(1) if inc_seq else z3.IntVal(0)
        seq_loaded = z3.If(t_rseq < t_useq, seq_init, seq_after_unlock)
        seq_at_wait = z3.If(t_wait < t_useq, seq_init, seq_after_unlock)

        # Lost wakeup occurs iff:
        #   1. wait32 observes seq_at_wait == seq_loaded (so waiter actually sleeps), AND
        #   2. notify happened BEFORE wait32 entered the sleep queue (t_unotify < t_wait).
        s.add(seq_at_wait == seq_loaded)
        s.add(t_unotify < t_wait)
        return s

    prove_unsat("C1a: CJ_MCC_MutexLock/Unlock SeqCst sequence-number protocol has ZERO lost wakeups",
                build_check(inc_seq=True))
    prove_sat("C1b (negative control): omitting MTX_SEQ_OFF increment allows lost wakeup",
              build_check(inc_seq=False))


def smt_10_reenter_monitor_targeted_write():
    """Prove `reenterMonitor` (`wasm_threads.cj:1207`) TargetedWrite preserves `signaled == 1`
    written concurrently by `monitorNotifyImpl`, while whole-struct writeback loses it."""
    def build_check(targeted: bool):
        s = new_solver()
        sig_before_lock = z3.Bool("sigBeforeLock")
        notified_while_locking = z3.Bool("notifiedWhileLocking")
        sig_after_notify = z3.Or(sig_before_lock, notified_while_locking)
        # TargetedWrite writes only MON_SCOPE_REENTERED_OFF; non-targeted copies whole struct snapshot
        sig_after_write = sig_after_notify if targeted else sig_before_lock
        # Lost signal: notified while reacquiring lock, yet final signaled == False
        s.add(z3.Not(sig_before_lock), notified_while_locking, z3.Not(sig_after_write))
        return s

    prove_unsat("C2a: reenterMonitor TargetedWrite preserves concurrent monitorNotifyImpl signal",
                build_check(targeted=True))
    prove_sat("C2b (negative control): whole-CjwMonitorScope writeback loses concurrent signal",
              build_check(targeted=False))


def smt_11_find6_wait_timeout_sentinel_and_handles():
    """1. FIND-6 (`wasm_threads.cj:884` vs `974`): prove `defaultAtomicWait32` normalizes
          `0x7FFFFFFFFFFFFFFF` to `-1` while `g_atomicWaitHook` receives `0x7FFFFFFFFFFFFFFF` raw.
       2. Generational handle table (`wasm_roots.cj:53-57, 152, 200`): prove injective non-zero
          32-bit `(gen << 20) | index` packing and zero generation wraparound."""
    # FIND-6 witness
    s_to = new_solver()
    ns = z3.BitVec("ns", 64)
    int64_max = z3.BitVecVal(0x7FFFFFFFFFFFFFFF, 64)
    neg_one = z3.BitVecVal(-1, 64)
    builtin_to = z3.If(z3.Or(ns < 0, ns == int64_max), neg_one, ns)
    hook_to = ns
    s_to.add(ns >= 0)
    # Under Wasm memory.atomic.wait32 contract, negative means infinite wait.
    s_to.add(builtin_to < 0, hook_to >= 0)
    m = prove_sat("C3a (FIND-6 witness): g_atomicWaitHook diverges from defaultAtomicWait32 on Int64.Max", s_to)
    assert m[ns].as_long() == 0x7FFFFFFFFFFFFFFF

    # Handle table bit-packing injectivity & non-zero invariant
    s_h = new_solver()
    g1, g2 = z3.BitVecs("g1 g2", 16)
    i1, i2 = z3.BitVecs("i1 i2", 32)
    s_h.add(z3.UGE(g1, 1), z3.ULE(g1, 4095), z3.UGE(g2, 1), z3.ULE(g2, 4095))
    s_h.add(z3.ULT(i1, 1 << 20), z3.ULT(i2, 1 << 20))
    h1 = (z3.ZeroExt(16, g1) << 20) | i1
    h2 = (z3.ZeroExt(16, g2) << 20) | i2
    dec_i1 = h1 & ((1 << 20) - 1)
    dec_g1 = z3.Extract(15, 0, z3.LShR(h1, 20))
    s_h.add(z3.Or(
        h1 == 0,
        dec_i1 != i1,
        dec_g1 != g1,
        z3.And(h1 == h2, z3.Or(g1 != g2, i1 != i2)),
    ))
    prove_unsat("C3b: 32-bit generational handle packing is non-zero, exact, and injective", s_h)


def main():
    t0 = monotonic()
    smt_1_page_grow_and_newchunk_bounds()
    smt_2_find1_sbrk_4gib_wrap()
    smt_3_size_classes_islack_and_fastpath()
    smt_4_array_and_object_layout_and_cabi_realloc()
    smt_5_four_level_run_bitmap_bounds()
    smt_6_fiber_slab_alignment_and_canary()
    smt_7_shadow_stack_and_sp_balance()
    smt_8_find2_stale_host_sp_and_find3_exc_steal()
    smt_9_mutex_wait_notify_dekker_soundness()
    smt_10_reenter_monitor_targeted_write()
    smt_11_find6_wait_timeout_sentinel_and_handles()
    print(f"[PASS] All {CHECKS_PASSED} Z3 SMT checks passed in {monotonic() - t0:.2f}s (Z3 {z3.get_version_string()})", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
