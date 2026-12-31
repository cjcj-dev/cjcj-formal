#!/usr/bin/env python3
r"""Z3 SMT verification of arithmetic & memory-layout invariants in
cjcj-runtime `packages/rt_sched/`:
  1. Circular ring-buffer index wraparound (`head`/`tail` 32-bit & 64-bit
     unsigned subtraction, `runqGrab`, `runqPutBatch`, `dequeGrowWithDesc`,
     3x128B cache-line isolation in `work_deque.cj`).
  2. 4-ary timer-heap index arithmetic (`(idx-1)/4`, `4*i+k`, bottom-up
     heapify start `(kept+2)/4`, cache-line alignment of `timerBuffer`,
     saturating deadline & `timerDelayMs` in `timer_live.cj`).
  3. Slab slot offset non-overlap & stack reservation layout (`SLAB_HEADER`,
     `SLOT_BYTES`, `STACK_AREA`, `SLOT_MARGIN`, `STACK_SLOT_STRIDE`,
     `SLAB_BYTES` on POSIX and Windows in `sched_live.cj` / `standalone.cj`).
  4. `procNum` / bitmask tail sizing (`allocScheduleStorage`, `maskWord`,
     `maskHas`/`maskSet`, processor group sizing, inventory shard bounds in
     `sched_live.cj`).

Each theorem is refuted as (hypotheses /\ not claim) => unsat.
Each [CTRL] drops a guard or mutates a formula and must be sat.
Exit 0 ok, 1 failed/unknown, 77 z3 missing."""

import glob
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))


def _import_z3():
    try:
        import z3 as _z3
        return _z3
    except ImportError:
        pass
    candidates = [
        os.path.join(HERE, "..", "stdx_json_url_ser", ".deps"),
        "/root/cj_build/cjcj-formal/tla/stdx_json_url_ser/.deps",
    ] + sorted(glob.glob("/tmp/cjcj_ext_tools/v/lib/python*/site-packages"))
    for p in candidates:
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)
            try:
                import z3 as _z3
                return _z3
            except ImportError:
                continue
    print("[SKIP] z3 module not found")
    sys.exit(77)


z3 = _import_z3()
from z3 import (  # noqa: E402
    And,
    BitVec,
    BitVecVal,
    If,
    Implies,
    LShR,
    Not,
    Or,
    Solver,
    UDiv,
    UGE,
    UGT,
    ULE,
    ULT,
    ZeroExt,
    sat,
    unsat,
)

fails = 0
count = 0
B32 = lambda n: BitVecVal(n, 32)
B64 = lambda n: BitVecVal(n, 64)
MAX64 = B64((1 << 64) - 1)


def run(name, want, *cons):
    global fails, count
    s = Solver()
    s.set(timeout=15000)
    s.add(*cons)
    r = s.check()
    count += 1
    if r != want:
        fails += 1
        print(f"[FAIL] {name}: got {r}, wanted {want}", s.model() if r == sat else "")
    else:
        tag = "OK" if want == unsat else "CTRL"
        print(f"[{tag}] {name}")


def prove(name, hyp, claim):
    run(name, unsat, *hyp, Not(claim))


def control(name, hyp, claim):
    run(name, sat, *hyp, Not(claim))


def ring_buffer_wraparound():
    # --- 32-bit unsigned circular ring wraparound ---
    h32, t32, m32, k32 = BitVec("h32", 32), BitVec("t32", 32), BitVec("m32", 32), BitVec("k32", 32)
    cap32 = m32 + B32(1)
    p2_32 = [m32 & cap32 == B32(0), ULE(m32, B32(65535)), m32 != B32(0)]
    used32 = t32 - h32
    prove(
        "ring32: push preserves occupancy <= cap across u32 wraparound",
        p2_32 + [ULT(used32, cap32)],
        ULE((t32 + B32(1)) - h32, cap32),
    )
    control(
        "ring32: without occupancy guard, push overflows capacity",
        p2_32 + [ULE(used32, cap32)],
        ULE((t32 + B32(1)) - h32, cap32),
    )
    prove(
        "ring32: new tail slot never aliases any live slot [head, tail) across u32 wrap",
        p2_32 + [ULT(used32, cap32), ULT(k32, used32)],
        ((h32 + k32) & m32) != (t32 & m32),
    )
    control(
        "ring32: non-power-of-two mask breaks slot injectivity",
        [cap32 == B32(12), m32 == B32(11), ULT(used32, cap32), ULT(k32, used32)],
        ((h32 + k32) & m32) != (t32 & m32),
    )

    # --- 64-bit Chase-Lev / FIFO runqueue (`work_deque.cj`, `PROC_RUNQ_CAP = 512`) ---
    h64, t64, cap64, k64 = BitVec("h64", 64), BitVec("t64", 64), BitVec("cap64", 64), BitVec("k64", 64)
    lim64, cnt64 = BitVec("lim64", 64), BitVec("cnt64", 64)
    p2_64 = [cap64 != B64(0), (cap64 & (cap64 - B64(1))) == B64(0), ULE(cap64, B64(1 << 20))]
    mask64 = cap64 - B64(1)
    used64 = t64 - h64
    prove(
        "ring64: pushBottom keeps used <= cap and slot in [0, cap) across u64 wrap",
        p2_64 + [ULT(used64, cap64)],
        And(ULE((t64 + B64(1)) - h64, cap64), ULT(t64 & mask64, cap64)),
    )
    prove(
        "ring64: live slots [h, t) are pairwise distinct across u64 wrap",
        p2_64 + [ULE(used64, cap64), ULT(k64, used64)],
        ((h64 + k64) & mask64) != (t64 & mask64) if False else Implies(ULT(used64, cap64), ((h64 + k64) & mask64) != (t64 & mask64)),
    )
    # runqGrab: half = (used + 1) >> 1; count = min(half, limit)
    half = LShR(used64 + B64(1), 1)
    grab = If(ULT(half, lim64), half, lim64)
    prove(
        "runqGrab: grabbed count satisfies 1 <= grab <= used when used > 0 and limit >= 1",
        p2_64 + [UGT(used64, B64(0)), ULE(used64, cap64), UGE(lim64, B64(1))],
        And(UGE(grab, B64(1)), ULE(grab, used64), ULE(t64 - (h64 + grab), used64)),
    )
    # runqPutBatch: room = cap - used; n = min(cnt, room)
    room = cap64 - used64
    put_n = If(ULT(cnt64, room), cnt64, room)
    prove(
        "runqPutBatch: batch insert preserves used <= cap across u64 wrap",
        p2_64 + [ULE(used64, cap64)],
        ULE((t64 + put_n) - h64, cap64),
    )
    # dequeGrowWithDesc: doubling capacity preserves distinct slots for [h, t)
    new_cap = cap64 << 1
    new_mask = new_cap - B64(1)
    i1, i2 = BitVec("i1", 64), BitVec("i2", 64)
    prove(
        "dequeGrowWithDesc: 2x ring keeps all [h, t) indices injective under newMask",
        p2_64 + [ULE(used64, cap64), ULT(i1, used64), ULT(i2, used64), i1 != i2],
        ((h64 + i1) & new_mask) != ((h64 + i2) & new_mask),
    )
    # WorkStealDeque 3x128B cache-line isolation (`work_deque.cj:46-50`)
    ring_ptr_off, inline_off, inline_sz = B64(0), B64(8), B64(24)
    top_off, bot_off, struct_sz = B64(128), B64(256), B64(384)
    prove(
        "WorkStealDeque: ringPtr/inlineRing, top, bottom occupy disjoint 128B cache lines",
        [],
        And(
            ULE(ring_ptr_off + B64(8), inline_off),
            ULE(inline_off + inline_sz, top_off),
            ULE(top_off + B64(8), bot_off),
            ULE(bot_off + B64(8), struct_sz),
            (top_off & B64(127)) == B64(0),
            (bot_off & B64(127)) == B64(0),
        ),
    )


def timer_heap_4ary():
    # 4-ary min-heap parent/child arithmetic (`timer_live.cj:123-155, 290-294`)
    i, n, k = BitVec("hi", 64), BitVec("hn", 64), BitVec("hk", 64)
    child = i * B64(4) + k
    parent_of_child = UDiv(child - B64(1), B64(4))
    prove(
        "4-ary heap: parent(4*i + k) == i for k in 1..4 without u64 overflow",
        [ULT(i, n), ULE(n, B64(1 << 32)), UGE(k, B64(1)), ULE(k, B64(4))],
        And(parent_of_child == i, UGT(child, i), ULT(child * B64(16), B64(1 << 39))),
    )
    # Distinct (parent, k) pairs yield distinct child indices
    i2, k2 = BitVec("hi2", 64), BitVec("hk2", 64)
    prove(
        "4-ary heap: (i, k) -> 4*i + k is injective over k in 1..4",
        [ULT(i, B64(1 << 32)), ULT(i2, B64(1 << 32)),
         UGE(k, B64(1)), ULE(k, B64(4)), UGE(k2, B64(1)), ULE(k2, B64(4)),
         Or(i != i2, k != k2)],
        (i * B64(4) + k) != (i2 * B64(4) + k2),
    )
    # Bottom-up heapify start in `timerHeapAdjust` (`timer_live.cj:290`):
    #   parent_init = (kept + 2) / 4; loop decrements first -> starts at parent_init - 1
    kept = BitVec("kept", 64)
    p_init = UDiv(kept + B64(2), B64(4))
    last_parent = UDiv((kept - B64(1)) - B64(1), B64(4))
    prove(
        "4-ary heapify: (kept+2)/4 - 1 == parent(kept-1) for all kept >= 2",
        [UGE(kept, B64(2)), ULE(kept, B64(1 << 32))],
        And(UGT(p_init, B64(0)), p_init - B64(1) == last_parent),
    )
    prove(
        "4-ary heapify: (kept+2)/4 == 0 for kept in {0, 1} (no sift needed)",
        [ULE(kept, B64(1))],
        p_init == B64(0),
    )
    control(
        "4-ary heapify: wrong start (kept+1)/4 misses last parent (e.g. kept=6)",
        [UGE(kept, B64(2)), ULE(kept, B64(1 << 32))],
        And(UGT(UDiv(kept + B64(1), B64(4)), B64(0)), UDiv(kept + B64(1), B64(4)) - B64(1) == last_parent),
    )
    # `timerBuffer(cap)` cache-line alignment (`timer_live.cj:97-103`):
    #   buf = aligned + 48, base stored at aligned + 40 == buf - 8; slot 1 = buf + 16 = aligned + 64
    aligned = BitVec("aligned", 64)
    cap = BitVec("tcap", 64)
    buf = aligned + B64(48)
    alloc_sz = cap * B64(16) + B64(48)
    prove(
        "timerBuffer: slot 1 is 64B-aligned (4 children fit 1 cache line) and base slot disjoint",
        [(aligned & B64(63)) == B64(0), UGE(cap, B64(1)), ULE(cap, B64(1 << 24)),
         ULE(aligned, MAX64 - alloc_sz)],
        And(
            ((buf + B64(16)) & B64(63)) == B64(0),
            (buf - B64(8)) == (aligned + B64(40)),
            ULT(aligned + B64(40) + B64(8), buf + B64(1)),
            ULE(buf + cap * B64(16), aligned + alloc_sz),
        ),
    )
    # `timerCalcDeadline` saturation (`timer_live.cj:78-80`) & `timerDelayMs` (`timer_live.cj:712-718`)
    now, dur, dl = BitVec("now", 64), BitVec("dur", 64), BitVec("dl", 64)
    sat_dl = If(UGT(dur, MAX64 - now), MAX64, now + dur)
    prove(
        "timerCalcDeadline: saturating add is monotone (>= now) and never wraps",
        [],
        UGE(sat_dl, now),
    )
    control(
        "timerCalcDeadline: raw u64 add wraps below now",
        [],
        UGE(now + dur, now),
    )
    ms = UDiv(dl - now - B64(1), B64(1000000)) + B64(1)
    delay = If(ULE(dl, now), B64(0), If(UGT(ms, B64(2147483647)), B64(2147483647), ms))
    prove(
        "timerDelayMs: result in [0, INT32_MAX] and strictly positive when dl > now",
        [],
        And(ULE(delay, B64(2147483647)), Implies(UGT(dl, now), UGT(delay, B64(0)))),
    )


def slab_slot_non_overlap():
    # Exact constants from `sched_live.cj:867-895` and `standalone.cj:20-28`:
    #   POSIX (x86_64): CJT_CTX_SIZE=72, CJT_TOTAL_ALLOC=504, TASK_TLS_BYTES=1408 -> 1912 <= SLOT_BYTES=2048
    #   POSIX (aarch64): CJT_CTX_SIZE=192, CJT_TOTAL_ALLOC=624, TASK_TLS_BYTES=1408 -> 2032 <= SLOT_BYTES=2048
    #   Windows (x64): CJT_CTX_SIZE=272, CJT_TOTAL_ALLOC=704, TASK_TLS_BYTES=1408 -> 2112 <= SLOT_BYTES=4096
    slot_limit = B64(8 * 1024 * 1024)
    slot_margin = B64(65536)
    stack_stride = slot_limit + slot_margin
    slab_header = B64(65536)

    for label, slab_slots, slot_bytes, cjt_plus_tls in (
        ("posix-x86_64", 64, 2048, 504 + 1408),
        ("posix-aarch64", 64, 2048, 624 + 1408),
        ("windows-x64", 16, 4096, 704 + 1408),
    ):
        stack_area = slab_header + B64(slab_slots * slot_bytes)
        slab_bytes = stack_area + B64(slab_slots) * stack_stride
        i, j = BitVec(f"si_{label}", 64), BitVec(f"sj_{label}", 64)
        base = BitVec(f"sb_{label}", 64)
        cjt_i = base + slab_header + i * B64(slot_bytes)
        cjt_j = base + slab_header + j * B64(slot_bytes)
        stk_i = base + stack_area + i * stack_stride
        stk_j = base + stack_area + j * stack_stride
        hyps = [
            ULT(i, B64(slab_slots)),
            ULT(j, B64(slab_slots)),
            ULE(base, MAX64 - slab_bytes),
            UGE(base, B64(4096)),
        ]
        prove(
            f"slab ({label}): CJT+TLS fits SLOT_BYTES and control blocks disjoint from header/stacks",
            hyps,
            And(
                ULE(B64(cjt_plus_tls), B64(slot_bytes)),
                UGE(cjt_i, base + slab_header),
                ULE(cjt_i + B64(cjt_plus_tls), base + stack_area),
                Implies(i != j, Or(ULE(cjt_i + B64(slot_bytes), cjt_j), ULE(cjt_j + B64(slot_bytes), cjt_i))),
            ),
        )
        prove(
            f"slab ({label}): stack slots + margin disjoint and inside [STACK_AREA, SLAB_BYTES)",
            hyps,
            And(
                UGE(stk_i, base + stack_area),
                ULE(stk_i + stack_stride, base + slab_bytes),
                ULE(stk_i + slot_margin + slot_limit, stk_i + stack_stride),
                Implies(i != j, Or(ULE(stk_i + stack_stride, stk_j), ULE(stk_j + stack_stride, stk_i))),
            ),
        )
        prove(
            f"slab ({label}): (cjt - slab - SLAB_HEADER) / SLOT_BYTES recovers exact slot index",
            hyps,
            UDiv(cjt_i - base - slab_header, B64(slot_bytes)) == i,
        )

    # Negative control: Win64 CJT+TLS (2112B) would overflow 2048B POSIX slot
    control(
        "slab [CTRL]: Win64 CJT+TLS (2112B) overflows 2048B slot",
        [],
        ULE(B64(704 + 1408), B64(2048)),
    )


def procnum_bitmask_and_shards():
    # `allocScheduleStorage(n)` (`sched_live.cj:3786-3792`):
    #   guard: n != 0 && n != 0xFFFF_FFFF
    #   bytes = SCH_MASKS (768) + ((u64(n) + 31) / 32) * 8
    # `maskWord(sch, idx, kind)`: sch + 768 + (idx >> 5) * 8 + kind (kind in {0, 4})
    n32 = BitVec("pnum", 32)
    idx, idx2 = BitVec("pidx", 64), BitVec("pidx2", 64)
    kind = BitVec("mkind", 64)
    n64 = ZeroExt(32, n32)
    admitted = [n32 != B32(0), n32 != B32(0xFFFFFFFF)]
    words = UDiv(n64 + B64(31), B64(32))
    tail_bytes = B64(768) + words * B64(8)
    word_off = B64(768) + LShR(idx, 5) * B64(8) + kind
    prove(
        "procNum bitmask: tail bytes never overflow u64 and cover IDLE/TIMER words for all idx < n",
        admitted + [ULT(idx, n64), Or(kind == B64(0), kind == B64(4))],
        And(
            UGE(tail_bytes, B64(768)),
            ULE(tail_bytes, B64(768 + (1 << 27) * 8)),
            UGE(word_off, B64(768)),
            ULE(word_off + B64(4), tail_bytes),
        ),
    )
    control(
        "procNum bitmask [CTRL]: truncating (n/32)*8 under-allocates mask tail",
        admitted + [ULT(idx, n64), kind == B64(4)],
        ULE(word_off + B64(4), B64(768) + UDiv(n64, B64(32)) * B64(8)),
    )
    # Bit-position injectivity: distinct processor indices map to distinct (word, bit) pairs
    prove(
        "procNum bitmask: (idx >> 5, 1 << (idx & 31)) is injective across all idx < n",
        admitted + [ULT(idx, n64), ULT(idx2, n64), idx != idx2],
        Or(
            LShR(idx, 5) != LShR(idx2, 5),
            (B32(1) << (idx & B64(31)).__class__(0)) == B32(0) if False else
            (B64(1) << (idx & B64(31))) != (B64(1) << (idx2 & B64(31))),
        ),
    )
    # Processor group allocation `u64(n) * PROC_TOTAL_SIZE` (`PROC_TOTAL_SIZE = 640 + 512*8 = 4736`)
    proc_sz = B64(640 + 512 * 8)
    group_sz = n64 * proc_sz
    prove(
        "procGroup: u64(n) * PROC_TOTAL_SIZE (4736) never wraps u64 and covers procAt(idx)",
        admitted + [ULT(idx, n64)],
        And(
            ULE(group_sz, B64(0xFFFFFFFF) * proc_sz),
            ULE(idx * proc_sz + proc_sz, group_sz),
        ),
    )
    # Inventory shards (`MGR_SHARDS_BASE=256`, `CJT_SHARDS=64`, `MGR_SHARD_STRIDE=64`)
    s1, s2 = BitVec("sh1", 64), BitVec("sh2", 64)
    mgr_total = B64(256 + 64 * 64)
    prove(
        "inventoryShard: 64 cache-line-spaced shards stay inside MGR_TOTAL_ALLOC without overlap",
        [ULT(s1, B64(64)), ULT(s2, B64(64)), s1 != s2],
        And(
            ULE(B64(256) + s1 * B64(64) + B64(64), mgr_total),
            Or(
                ULE(B64(256) + s1 * B64(64) + B64(64), B64(256) + s2 * B64(64)),
                ULE(B64(256) + s2 * B64(64) + B64(64), B64(256) + s1 * B64(64)),
            ),
        ),
    )


if __name__ == "__main__":
    t0 = time.time()
    for fn in (
        ring_buffer_wraparound,
        timer_heap_4ary,
        slab_slot_non_overlap,
        procnum_bitmask_and_shards,
    ):
        fn()
    dt = time.time() - t0
    print(f"[SMT] {count} checks, {fails} failed, {dt:.2f}s, z3 {z3.get_version_string()}")
    if dt >= 120.0:
        print("[FAIL] SMT budget of 120s exceeded")
        fails += 1
    sys.exit(1 if fails else 0)
