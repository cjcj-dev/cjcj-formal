#!/usr/bin/env python3
"""Algorithmic obligations over UInt words, exact integers and extracted ASM slots.

The trusted boundary is successful, disjoint, page-aligned OS mappings, valid
pointer arguments, stable C input buffers, quiescent destruction and exactly
one release per acquisition. A proof checks the negation and non-vacuity.
Findings and negative controls have separate satisfiable witness checks.
"""

import argparse
import json
import os
import re
from pathlib import Path

import z3 as z

HERE = Path(__file__).resolve().parent
DEFAULT = "/root/cj_build/wt_010_rt"
U64 = 2**64 - 1
U32 = 2**32 - 1
TIMEOUT = 15000
API = "packages/rt_api/src/rt_"
MEM = "packages/rt_mem/src/mmap_arena.cj"
ASM = "packages/rt_asm/src/asm/"
SCHED = "packages/rt_sched/sched_live.cj"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sources():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=os.environ.get("RUNTIME_ROOT", DEFAULT))
    root = parser.parse_args().runtime.resolve()
    meta = json.loads((HERE / "anchors.json").read_text())
    require(meta["suite"] == "tla/rt_api_mem_asm_deep", "wrong suite")
    src = {}
    for row in meta["anchors"]:
        name = row["file"]
        require(row["repo"] == "cjcj-runtime" and row["model"] == "RtApiMemAsm", name)
        src[name] = (root / name).read_text()
        code = re.sub(r"//.*", "", src[name])
        for sym in row["symbols"]:
            require(re.search(r"\b" + re.escape(sym) + r"\b", code), f"missing {name} {sym}")
    print(f"[PASS] {root} / {len(src)} source files anchored")
    return src


def solver():
    s = z.Solver()
    s.set(timeout=TIMEOUT)
    return s


def prove(label, assumptions, *claims):
    s = solver()
    s.add(*assumptions)
    status = s.check()
    require(status == z.sat, f"{label}: antecedent {status} {s.reason_unknown()}")
    s.add(z.Not(z.And(*claims)))
    status = s.check()
    if status != z.unsat:
        raise RuntimeError(f"{label}: {status} {s.model() if status == z.sat else s.reason_unknown()}")
    print("[UNSAT]", label)


def witness(label, *conds):
    s = solver()
    s.add(*conds)
    status = s.check()
    require(status == z.sat, f"missing witness {label} {status} {s.reason_unknown()}")
    print(label)


def finding(src, file, token, msg, *conds):
    lines = [n for n, line in enumerate(src[file].splitlines(), 1) if token in line.split("//")[0]]
    if not lines:
        print(f"[FIXED] {file} {msg}")
        return
    require(len(lines) == 1, f"ambiguous location {file} {token} {lines}")
    witness(f"[FIND] {file}:{lines[0]} {msg}", *conds)


def anchors(src, file, *fragments):
    code = re.sub(r"\s+", "", re.sub(r"//.*", "", src[file]))
    for frag in fragments:
        require(re.sub(r"\s+", "", frag) in code, f"{file} changed at {frag}")


def memory(src):
    anchors(src, "packages/rt_sys/src/vmem.cj", "SYS_DEFAULT_PAGE_SIZE: UInt64 = 4096u64")
    anchors(src, "packages/rt_mem/src/raw_ptr.cj", "(raw + mask) & (!mask)", "raw & (!mask)")
    anchors(
        src,
        MEM,
        "capacityBytes > (0xFFFF_FFFF_FFFF_FFFFu64 - (SYS_DEFAULT_PAGE_SIZE - 1u64))",
        "alignBytes < 8u64",
        "(align & (align - 1u64)) != 0u64",
        "base > (0xFFFF_FFFF_FFFF_FFFFu64 - cur)",
        "rawPos > (0xFFFF_FFFF_FFFF_FFFFu64 - mask)",
        "(rawPos + mask) & (!mask)",
        "sizeBytes > (cap - usedAfterAlign)",
        "atomicCasBoolU64(cursorPtr, cur, nextCursor)",
        "UInt64(slotSize) > (SYS_DEFAULT_PAGE_SIZE - 32u64)",
        "RawAddr.make(UInt64(slotSize)).alignUp(8u64)",
        "headerBytes: UInt64 = 32u64",
        "remBytes = remBytes - stride",
        "total = total + 1u16",
        "UInt64(idx) * stride",
        "UInt32(totalSlots) << 16u32",
        "alignDown(SYS_DEFAULT_PAGE_SIZE)",
        "rawWriteU64(slotAddr, oldHead)",
        "newFreeCount == totalSlots",
        "curPages - 1u32",
    )
    # No unbounded integer idealization of the actual masking operations.
    x, a = z.BitVecs("x requestedAlignment", 64)
    align = z.If(z.ULT(a, 8), z.BitVecVal(8, 64), a)
    mask = align - 1
    rounded = (x + mask) & ~mask
    power = (align & mask) == 0
    prove(
        "RawAddr.alignUp normalized power of two",
        [power, z.ULE(x, ~mask)],
        z.UGE(align, 8),
        z.UGE(rounded, x),
        z.ULE(rounded - x, mask),
        rounded & mask == 0,
        (rounded & ~mask) == rounded,
    )
    cap = (x + 4095) & ~4095
    prove(
        "mmapBumpArenaInit page ceiling and no carry",
        [x != 0, z.ULE(x, U64 - 4095)],
        z.UGE(cap, x),
        z.ULE(cap - x, 4095),
        cap & 4095 == 0,
        z.ZeroExt(1, x) + 4095 == z.ZeroExt(1, x + 4095),
    )
    base, cur, c, n, pad = z.Ints("base cursor capacity request padding")
    # Compose the rounding lemma with the cursor guards. Padding may be
    # nonzero even at cursor zero when alignment exceeds a page.
    raw = base + cur
    pos = raw + pad
    used = pos - base
    new = used + n
    ok = [
        base > 0,
        c > 0,
        base + c <= U64,
        cur >= 0,
        cur <= c,
        n > 0,
        n <= c,
        base <= U64 - cur,
        pad >= 0,
        raw <= U64 - pad,
        used <= c,
        n <= c - used,
    ]
    prove(
        "bump CAS progress, size and physical extent",
        ok,
        raw <= U64,
        pos >= raw,
        pos <= U64,
        used >= cur,
        new > cur,
        new <= c,
        pos + n == base + new,
        pos + n <= U64,
    )
    prior, end = z.Ints("olderStart olderEnd")
    prove(
        "successive CAS allocations disjoint",
        ok + [base <= prior, prior < end, end <= base + cur],
        end <= pos,
    )
    witness("[NEG] missing page overflow guard wraps to zero", x == U64, cap == 0)
    witness("[NEG] unchecked addition can pass capacity test", x == U64 - 7, z.ULE(x + 16, 4096))

    size = z.BitVec("slotSize", 32)
    stride = (z.ZeroExt(32, size) + 7) & ~7
    bucket = z.LShR(stride, 3) - 1
    valid = [size != 0, z.ULE(size, 4064)]
    prove(
        "slab 8-byte stride and disjoint size classes 0..507",
        valid,
        z.UGE(stride, 8),
        z.ULE(stride, 4064),
        stride & 7 == 0,
        z.ULE(bucket, 507),
        z.ULT(bucket * 8, z.ZeroExt(32, size)),
        z.ULE(z.ZeroExt(32, size), bucket * 8 + 8),
        stride == bucket * 8 + 8,
        z.ZeroExt(32, z.Extract(31, 0, stride)) == stride,
    )
    # Induction on the actual repeated-subtraction loop. The invariant
    # 4064 = total * stride + rem also bounds every intermediate product.
    d, t, r, i, j = z.Ints("stride total rem i j")
    inv = [d >= 8, d <= 4064, d % 8 == 0, t >= 0, r >= 0, t * d + r == 4064]
    prove(
        "slab count loop preserves division invariant",
        inv + [r >= d],
        r - d >= 0,
        r - d < r,
        (t + 1) * d + (r - d) == 4064,
        t + 1 <= 508,
    )
    done = inv + [r < d]
    prove(
        "slab final count fits UInt16 and covers maximal slots",
        done,
        t >= 1,
        t <= 508,
        (t + 1) * d > 4064,
        t * d <= 4064,
    )
    off = 32 + i * d
    prove(
        "all slab slots include a link and fit the page",
        done + [0 <= i, i < t],
        off >= 32,
        off % 8 == 0,
        off + 8 <= off + d,
        off + d <= 4096,
        i + 1 <= 65535,
    )
    prove("distinct slots do not alias", done + [0 <= i, i < j, j < t], off + d <= 32 + j * d)
    page, offset = z.BitVecs("page offset", 64)
    prove(
        "mmapSlabFree recovers page from aligned slot",
        [page != 0, page & 4095 == 0, z.UGE(offset, 32), z.ULE(offset, 4088), offset & 7 == 0],
        (page + offset) & ~4095 == page,
        z.UGE(page + offset + 7, page),
        (page + offset) & 7 == 0,
    )
    f, total = z.BitVecs("free total16", 16)
    packed = z.ZeroExt(16, f) | (z.ZeroExt(16, total) << 16)
    prove(
        "packed counts and valid pop/push",
        [z.ULE(f, total), z.UGT(total, 0), z.ULE(total, 508)],
        z.Extract(15, 0, packed) == f,
        z.Extract(31, 16, packed) == total,
        z.Implies(f != 0, z.ULT(f - 1, total)),
        z.Implies(z.ULT(f, total), z.ULE(f + 1, total)),
    )
    # Class i covers requests in (8*i, 8*(i+1)].
    ia, ib = z.Ints("classA classB")
    prove(
        "distinct slab buckets partition accepted sizes",
        [0 <= ia, ia < ib, ib < 508, ia * 8 < n, n <= (ia + 1) * 8],
        n <= ib * 8,
        (ia + 1) * 8 < (ib + 1) * 8,
    )
    # Ghost set of free addresses. Head is a member and caller only
    # returns an allocated address. The sequence structure is checked by TLC.
    pool = z.Const("pool", z.SetSort(z.IntSort()))
    vacant = z.Const("vacant", pool.sort())
    head = z.Int("head")
    live = z.SetDifference(pool, vacant)
    popped = z.SetDel(vacant, head)
    prove(
        "slab ownership transfer and LIFO inverse",
        [z.IsSubset(vacant, pool), z.IsMember(head, vacant)],
        z.SetDifference(pool, popped) == z.SetAdd(live, head),
        z.SetAdd(popped, head) == vacant,
        z.Not(z.IsMember(head, popped)),
    )
    pages = z.BitVec("mappedPages", 32)
    prove(
        "mapped page count within representable domain",
        [pages != 0, pages != U32],
        z.UGT(pages + 1, pages),
        z.ULT(pages - 1, pages),
    )
    finding(
        src,
        MEM,
        "curPages + 1u32",
        "UInt32 mappedPages wraps on page 2^32 (16 TiB at 4 KiB/page, conditional on successful mappings)",
        pages == U32,
        pages + 1 == 0,
        2**32 * 4096 <= U64,
    )
    finding(
        src,
        MEM,
        "curPages - 1u32",
        "after that wrap, releasing a page underflows the counter to UINT32_MAX",
        pages == 0,
        pages - 1 == U32,
    )
    # The release result is explicitly discarded. Model the failure branch
    # separately from the successful OS operations assumed above.
    released = z.Bool("releaseSucceeded")
    count = z.Int("physicalMappings")
    for token in ("vmemRelease(base, cap)", "vmemRelease(pageAddr, SYS_DEFAULT_PAGE_SIZE)"):
        for line, text in enumerate(src[MEM].splitlines(), 1):
            if "let _ = " + token in text:
                witness(
                    f"[FIND] {MEM}:{line} failed vmemRelease loses tracking of the mapping",
                    count == 1,
                    z.Not(released),
                    count - z.If(released, 1, 0) != count - 1,
                )


def lists(src):
    """Local list splice proof, including aliasing before == after at a sentinel."""
    anchors(
        src,
        "packages/rt_mem/src/intrusive_list.cj",
        "beforeNode.next = nodeAddr",
        "afterNode.prev = nodeAddr",
        "prevNode.next = node.next",
        "nextNode.prev = node.prev",
        "n.next == selfAddr && n.prev == selfAddr",
    )
    anchors(
        src,
        "packages/rt_mem/src/atomics.cj",
        "asmAtomicCasU64(ptr, expected, desired) == expected",
        "asmAtomicFetchAddU32(ptr, 0u32 - delta)",
    )
    anchors(
        src,
        "packages/rt_mem/src/locks.cj",
        "atomicCasValU32(statePtr, FUTEX_MUTEX_UNLOCKED, FUTEX_MUTEX_LOCKED)",
        "atomicExchangeU32(statePtr, FUTEX_MUTEX_CONTENDED)",
        "atomicExchangeU32(statePtr, FUTEX_MUTEX_UNLOCKED)",
    )
    # Each successful acquisition (CAS or exchange) linearizes on a zero
    # predecessor. An unsuccessful slow path can upgrade 1 -> 2 only.
    state = z.Int("lockWord")
    slow, other = z.Bools("slow otherSlow")

    def acquire(old, contended):
        return z.If(contended, 2, z.If(old == 0, 1, old))

    once = acquire(state, slow)
    twice = acquire(once, other)
    prove(
        "slab mutex excludes a second winner until release",
        [0 <= state, state <= 2],
        z.Not(z.And(state == 0, once == 0)),
        once > 0,
        twice >= once,
        twice <= 2,
    )
    nxt = z.Array("next", z.IntSort(), z.IntSort())
    prv = z.Array("prev", z.IntSort(), z.IntSort())
    before, node, after = z.Ints("before node after")
    valid = [
        before > 0,
        node > 0,
        after > 0,
        before != node,
        after != node,
        nxt[before] == after,
        prv[after] == before,
        nxt[node] == node,
        prv[node] == node,
    ]
    # Writes to one field preserve the other (the source rereads afterPtr).
    ns = z.Store(z.Store(nxt, node, after), before, node)
    ps = z.Store(z.Store(prv, node, before), after, node)
    rn = z.Store(z.Store(ns, ps[node], ns[node]), node, node)
    rp = z.Store(z.Store(ps, ns[node], ps[node]), node, node)
    for same in (True, False):
        prove(
            "intrusive insert/remove inverse " + ("empty sentinel" if same else "distinct neighbours"),
            valid + [(before == after) == same],
            ns[before] == node,
            ps[after] == node,
            ns[ps[node]] == node,
            ps[ns[node]] == node,
            rn == nxt,
            rp == prv,
        )
    # Slab field writes must not cover the mutex or adjacent list.
    eq = {
        k: int(v)
        for k, v in re.findall(r"const ((?:SLAB_OFF|PAGE_HDR_OFF)_\w+): UInt64 = (\d+)u64", src[MEM])
    }
    addr = z.Int("alignedBase")
    lock = addr + eq["SLAB_OFF_LOCK"]
    stride = addr + eq["SLAB_OFF_STRIDE"]
    pages = addr + eq["SLAB_OFF_MAPPED_PAGES"]
    full = addr + eq["SLAB_OFF_FULL_PAGES"]
    head = addr + eq["PAGE_HDR_OFF_FREE_HEAD"]
    counts = addr + eq["PAGE_HDR_OFF_COUNTS_PACKED"]
    prove(
        "slab list, lock, stride, page counter and page header separation",
        [addr > 0, addr % 8 == 0, addr <= U64 - 80],
        addr + 32 <= lock,
        lock + 4 <= stride,
        stride + 4 <= pages,
        pages + 4 <= full,
        full + 32 <= addr + 80,
        addr + 16 <= head,
        head + 8 <= counts,
        counts + 4 <= addr + 32,
    )


def lifecycle(src):
    state = API + "runtime_state.cj"
    entry = API + "entrypoints.cj"
    live = API + "live_api.cj"
    anchors(
        src,
        state,
        "RT_TRANSITION = 0xffff_ffffu32",
        "n == 0u32 || n >= RT_TRANSITION - 1u32",
        "atomicCasValU32(users,n,n + 1u32)",
        "atomicCasValU32(users,0u32,RT_TRANSITION)",
        "if (ok) { 1u32 } else { 0u32 }",
        "rtCarrierTls() } != g_rtBootstrapTlsAddr",
        "atomicCasValU32(users,2u32,RT_TRANSITION)",
        "atomicStoreReleaseU32(users,0u32)",
    )
    anchors(
        src,
        entry,
        "count > RT_API_CMD_ARGS_MAX",
        "entriesPtr + i * 16u64",
        "kb > (1u64 << 31u64)",
        "rtInitStateWithHeap(kb << 10u64)",
        "if (!rtRetainRuntime()) { return RT_E_FAILED }",
        "rtStartMn(executePtr)",
    )
    u = z.BitVec("users", 32)
    boot, build, valid = z.Bools("bootstrap buildOK validConfig")

    def retain(v):
        return z.And(v != 0, z.ULT(v, U32 - 1))

    def init(v):
        return z.If(z.And(valid, v == 0, build), 1, v)

    def fini(v):
        tmp = v + 1
        return z.If(retain(v), z.If(z.And(boot, tmp == 2), 0, tmp - 1), v)

    prove(
        "C ABI init/fini lifecycle-word idempotence for fixed inputs",
        [],
        init(init(u)) == init(u),
        fini(fini(u)) == fini(u),
        (init(u) != u) == z.And(valid, u == 0, build),
        (fini(u) != u) == z.And(boot, u == 1),
        z.Implies(z.And(valid, build, boot, u == 0), fini(init(u)) == u),
    )
    prove(
        "retain/release excludes transition and blocks fini",
        [retain(u)],
        z.UGT(u + 1, u),
        z.ULT(u + 1, U32),
        fini(u + 1) == u + 1,
        init(u + 1) == u + 1,
        (u + 1) - 1 == u,
    )
    witness("[NEG] unchecked retain aliases RT_TRANSITION", u == U32 - 1, u + 1 == U32)
    anchors(
        src,
        live,
        "atomicExchangeU32(finPtr, 1u32) == 0u32",
        "if (isLiveInited(slab))",
        "if (isLiveFinished(slab))",
    )
    started, finished = z.Bools("started finished")
    start = lambda a, b: z.Or(a, z.And(z.Not(b), valid))
    stop = lambda a, b: z.Or(a, b)
    prove(
        "live flags sequential idempotence and exchange at most once",
        [z.Implies(finished, started)],
        start(start(started, finished), finished) == start(started, finished),
        stop(started, stop(started, finished)) == stop(started, finished),
        z.Not(z.And(started, z.Not(finished), z.Not(stop(started, finished)))),
    )
    # Both callers can finish their checks before either store or ready
    # notification. These helpers are distinct from the CAS entrypoints.
    a, b, c, d = z.Ints("readA readB publishA publishB")
    schedule = [a < c, b < d, z.Distinct(a, b, c, d)]

    # Under sequential consistency, a prior publication is visible. Both
    # calls take the success branch exactly when neither sees one.
    def both_win(initial):
        seen_a = z.Or(initial, d < a)
        seen_b = z.Or(initial, c < b)
        return z.And(z.Not(seen_a), z.Not(seen_b))

    for token, desc in [
        (
            "atomicStoreReleaseU32(liveU32Ptr(slab + LOFF_FINISHED)",
            "concurrent fini flag setters can both return RT_E_OK",
        ),
        (
            "let startRc = Int32(apiHook(API_HOOK_INIT_START",
            "concurrent live initializers can both invoke INIT_START before ready",
        ),
    ]:
        is_fini = "FINISHED" in token
        finding(
            src,
            live,
            token,
            desc,
            *schedule,
            started == is_fini,
            z.Not(finished),
            valid,
            both_win(finished if is_fini else started),
        )
    matches = [
        k
        for k, line in enumerate(src[live].splitlines(), 1)
        if "atomicStoreReleaseU32(liveU32Ptr(slab + LOFF_INITED)" in line
    ]
    if not matches:
        print(f"[FIXED] {live} concurrent init flag setters")
    else:
        witness(
            f"[FIND] {live}:{matches[0]} concurrent init flag setters can both return RT_E_OK",
            *schedule,
            z.Not(finished),
            both_win(started),
        )


def config(src):
    base = API + "base_os.cj"
    live = API + "live_api.cj"
    mn = API + "mn.cj"
    anchors(
        src,
        base,
        "(0xffff_ffff_ffff_ffffu64 - digit) / 10u64",
        "val < (1u64 << 54u64)",
        "val < (1u64 << 44u64)",
        "if (count == 0u32) {count = 1u32}",
    )
    anchors(
        src,
        mn,
        "n > 256u64",
        "rtApiParsePosNumFromEnv(sizeVal)",
        "rtApiParseSizeFromEnv(cjStackVal)",
        "kb == 0u64 || kb > 1048576u64",
        "if (imgStackGrow) { 16u64 } else { 8192u64 }",
        "if (protect && kb < 128u64)",
        "schedLiveStackReversedSet(64u64 * 1024u64)",
        "schedLiveScheduleAttrInitWithParams(ap, 1024u64, kb, UInt32(n), protect, imgStackGrow)",
    )
    anchors(
        src,
        SCHED,
        "coStackKB * 1024u64",
        "if (coStk < 8192u64) { coStk = 8192u64 }",
        "alignUpU64(coStk, g_pageSize)",
        "stackSizeAlign <= SLOT_LIMIT",
    )
    anchors(
        src,
        live,
        "MIN_CO_STACK_KB: UInt64 = 64u64",
        "MAX_CO_STACK_KB: UInt64 = 1024u64 * 1024u64",
        "RT_API_CMD_ARGS_MAX: UInt64 = 65536u64",
        "RT_API_CMD_TOTAL_MAX_BYTES: UInt64 = 16u64 * 1024u64 * 1024u64",
    )
    v, d = z.Ints("decimal digit")
    prove(
        "decimal precheck and MB/GB conversion cutoffs",
        [0 <= v, v <= U64, 0 <= d, d <= 9],
        (v <= (U64 - d) / 10) == (v * 10 + d <= U64),
        (v < 2**54) == (v * 1024 <= U64),
        (v < 2**44) == (v * 2**20 <= U64),
    )
    a, b, grow, protect = z.Bools("hasRaw hasSize grow protect")
    raw, size, proc, osn, page = z.Ints("rawKB sizeKB proc osn pageSize")
    k = z.If(a, raw, z.If(b, size, 0))
    fallback = z.If(grow, 16, 8192)

    def clamp(x):
        y = z.If(z.Or(x == 0, x > 1048576), fallback, x)
        return z.If(z.And(protect, y < 128), 128, y)

    kb = clamp(k)
    np = z.If(proc == 0, osn, proc)
    workers = z.If(np > 256, 256, np)
    stack = z.If(kb < 8, 8192, kb * 1024)
    rounded = ((stack + page - 1) / page) * page
    inputs = [0 <= raw, raw <= U64, 0 <= size, size <= U64, 0 <= proc, proc <= U64, 1 <= osn, osn <= 1024]
    prove(
        "rtStartMn precedence, defaults, guard margin and worker cap",
        inputs,
        clamp(kb) == kb,
        kb >= 1,
        kb <= 1048576,
        kb * 1024 <= 2**30,
        z.Implies(protect, kb * 1024 - 65536 >= 65536),
        workers >= 1,
        workers <= 256,
        z.Implies(z.And(a, raw == 0, z.Not(protect)), kb == fallback),
        z.Implies(z.And(k > 0, k <= 1048576, z.Not(protect)), kb == k),
    )
    for p in (4096, 16384, 65536):
        # Substitute the concrete page size before solving for the environment.
        result = z.substitute(rounded, (page, z.IntVal(p)))
        prove(
            f"scheduler page ceiling {p}",
            inputs,
            result >= stack,
            result <= 2**30,
            result % 16 == 0,
            result % p == 0,
            result - stack < p,
        )
    prove(
        "live coStack validation and normalization",
        [z.Or(v == 0, z.And(v >= 64, v <= 1048576))],
        z.If(v == 0, 128, v) * 1024 >= 65536,
        z.If(v == 0, 128, v) * 1024 <= 2**30,
    )
    # InitCJRuntime checks coStackSize, but rtInitConfigured receives only
    # heap KB. With no env keys the M:N path therefore sees k == 0.
    anchors(
        src,
        API + "entrypoints.cj",
        "!rtApiCheckInitConfig(paramPtr)",
        "let kb = rawReadU64(paramPtr + RP_OFF_HEAP_SIZE)",
    )
    finding(
        src,
        API + "entrypoints.cj",
        "return rtInitConfigured(0u64, 0u64, kb)",
        "InitCJRuntime validates coStackSize but forwards only heap KB. With growth and no env overrides, a 256 KiB request still selects 16 KiB",
        *inputs,
        z.Not(a),
        z.Not(b),
        grow,
        z.Not(protect),
        v == 256,
        v >= 64,
        v <= 1048576,
        kb == 16,
        kb != v,
    )
    # Source comment requires a full slot for images without grow stubs.
    finding(
        src,
        mn,
        "schedLiveScheduleAttrInitWithParams(ap,",
        "image without grow stubs with CJCJ_COSTACK_KB=1 gets 8 KiB on 4 KiB pages, below documented 8 MiB; stackGrow passed true",
        *inputs,
        a,
        raw == 1,
        z.Not(grow),
        z.Not(protect),
        stack == 8192,
        stack < 8192 * 1024,
    )
    n, i, heap, strings = z.Ints("n i heapKB strings")
    table = (n + 1) * 8
    total = table + strings
    alloc = ((total + 4095) / 4096) * 4096
    prove(
        "CJ_MRT config pairs, heap shift and stable argv copy",
        [0 <= i, i < n, n <= 65536, 0 <= heap, heap <= 2**31, strings >= n, total <= 16 * 2**20],
        i * 16 + 16 <= n * 16,
        n * 16 <= U64,
        heap * 1024 <= 2**41,
        i * 8 + 8 <= table - 8,
        table < total,
        total <= alloc,
        alloc % 4096 == 0,
        alloc <= 16 * 2**20,
    )
    anchors(
        src,
        API + "trace.cj",
        "VArray<UInt64, $45>",
        "ehMccFillInStackTraceRaw(data, 15)",
        "frames[3 * i + 2]",
        "UInt64(cap) + 1u64",
    )
    prove(
        "CJ_MCC_InitCJthreadStackInfo triple indices and calloc width",
        [1 <= n, n <= 15, 0 <= i, i < n, 1 <= v, v <= U32],
        3 * i + 2 < 45,
        v + 1 <= U64,
        i * 8 + 8 <= 120,
    )
    anchors(src, API + "carrier.cj", "current + 8u64", "current + 24u64", "previous == registrar")
    prev, reg = z.Ints("previous registrar")
    install = lambda p: z.If(z.And(p == 0, reg != 0, a), reg, p)
    prove(
        "CJ_MRT cleaner registrar stable per-thread binding",
        [prev >= 0, reg >= 0],
        install(install(prev)) == install(prev),
        z.Implies(prev != 0, install(prev) == prev),
    )
    prove(
        "CJ_MCC_GetJSLambdaAddr layout for valid wrapped object",
        [v > 0, v % 8 == 0, v + 32 <= U64],
        v + 8 + 8 <= v + 24,
        (v + 24) % 8 == 0,
        v + 24 + 7 <= U64,
    )
    for file, token, mul in [
        (base, "res = parseUnsignedDec(buf, len - 1u64) *", 10**9),
        (base, "res = val * 1000u64", 1000),
        (base, "res = val * 1000000u64", 10**6),
        (live, "inBackupSec * ONE_SECOND_NS", 10**9),
    ]:
        first = U64 // mul + 1
        finding(
            src,
            file,
            token,
            f"nanosecond conversion wraps for {first} * {mul} to {(first * mul) & U64}",
            v == first,
            v <= U64,
            v * mul > U64,
            (v * mul) % (2**64) < mul,
        )
    anchors(src, API + "transition.cj", "target > 8u64 * 1024u64 * 1024u64", "sp - cpStackSize - 16u64")
    anchors(
        src, SCHED, "size > CJTHREAD_MAX_STACK_SIZE / 2u64", "depth > 0xFFFF_FFFF_FFFF_FFFFu64 - reserved"
    )
    current, minimum = z.Ints("current minimum")
    target = z.If(current > 2**29, 2**30, current * 2)
    prove(
        "stable stack growth loop progresses and saturates at 1 GiB",
        [0 < current, current <= 2**30, 0 < minimum, minimum <= 2**30],
        current <= target,
        target <= 2**30,
        z.Implies(target < minimum, target > current),
        z.Implies(target <= 8 * 2**20, current <= 8 * 2**20),
    )
    cp, sp = z.BitVecs("cpStackSize sp", 64)
    prove(
        "C2N low address for representable stack copy and margin",
        [z.ULE(cp, U64 - 16), z.UGT(sp, cp + 16)],
        z.ULT(sp - cp - 16, sp),
        sp - cp - 16 != 0,
    )
    finding(
        src,
        API + "transition.cj",
        "sp <= cpStackSize + 16u64",
        "UInt64 guard addition wraps for cpStackSize=2^64-16, admitting low == sp",
        cp == 2**64 - 16,
        sp == 65536,
        z.UGT(sp, cp + 16),
        sp - cp - 16 == sp,
    )


# Assembly decoding is deliberately limited to the named macros and straight
# line prologues/normal epilogues. Reject incomplete register sets. No assembler,
# executable runtime, platform libraries or native stack are needed.
def block(text, name, macro=False):
    if not macro:
        inline = re.search(r"^\s*(?:FnOpU|LeafOp)\s+" + name + r"\s*,\s*([^\n]+)", text, re.MULTILINE)
        if inline:
            return re.sub(r"//[^\n]*", "", inline[1])
    start = (
        r"^\s*\.macro\s+" + name + r"\b[^\n]*\n"
        if macro
        else r"^(?:(?:\.?L|_)?|\s*(?:Func|Leaf|Label|A64Func|A64Leaf|FnU)\s+)" + name + r"(?::|\s*,[^\n]*)?[ \t]*\n"
    )
    match = re.search(start, text, re.MULTILINE)
    require(match, f"missing block {name}")
    body = text[match.end() :]
    if macro:
        body = body.split(".endm", 1)[0]
    else:
        body = re.split(
            r"^\s*(?:retq?\b|ud2\b|brk\b|jmpq?\s+\*|\.cfi_endproc|\.seh_endproc|\.def\s|EndFunc\b|EndLeaf\b|A64End\b|A64LeafEnd\b)",
            body,
            maxsplit=1,
            flags=re.MULTILINE,
        )[0]
    return re.sub(r"//[^\n]*", "", body)


def numbers(src):
    eq = {k: int(v, 0) for k, v in re.findall(r"\.equ\s+(L\w+),\s*(0x\w+)", src[ASM + "00_context.cj"])}
    for value, name in re.findall(r"= (?:CJT_OFF_CONTEXT \+ )?(\w+)u64\s*// asm: (\w+)", src[SCHED]):
        eq["L" + name] = int(value, 0)
    return eq


def value(expr, eq):
    return eq[expr] if expr in eq else int(expr, 0)


def width(reg):
    if reg.startswith(("q", "xmm")):
        return 16
    return {"fpucw": 2, "mxcsr": 4}.get(reg, 8)


def record(fields, reg, offset):
    require(reg not in fields, f"duplicate {reg} at {offset}")
    fields[reg] = offset


def xslots(body, eq, base, mode, delta=0):
    """Decode AT&T loads and stores (and unified 00_x86_64.cj macros). Offsets are relative to frame bottom."""
    stores, loads = {}, {}
    for line in body.splitlines():
        tokens = line.strip().split(None, 1)
        if len(tokens) != 2:
            continue
        op, args = tokens
        if op in ("SpillAt", "ReloadAt", "Spill", "Reload", "SaveCallee", "RestoreCallee", "SpillSeh"):
            parts = [v.strip() for v in args.split(",")]
            is_save = op in ("SpillAt", "Spill", "SaveCallee", "SpillSeh")
            if op == "SpillSeh":
                off0, step, breg = value(parts[1], eq), value(parts[2], eq), "%" + parts[3]
                rlist = parts[4:]
            elif op in ("SpillAt", "ReloadAt"):
                off0, step, breg = value(parts[0], eq), value(parts[1], eq), "%" + parts[2]
                rlist = parts[3:]
            elif op in ("Spill", "Reload"):
                off0, step, breg = value(parts[0], eq), -8, "%rbp"
                rlist = parts[1:]
            else:
                off0, step, breg = value(parts[0], eq), -8, "%rbp"
                rlist = ["r15", "r14", "r13", "r12", "rbx"]
            if breg != base:
                continue
            for idx, r in enumerate(rlist):
                off = delta + off0 + idx * step
                if mode == "callee" and off >= delta:
                    continue
                reg = r.lstrip("%")
                if mode == "ctx" and reg in ("r11", "r10", "rax"):
                    reg = "rsp" if (is_save and off == 0) else "rip"
                record(stores if is_save else loads, reg, off)
            continue
        if op in ("SpillXMM", "ReloadXMM", "SpillXmmSeh"):
            parts = [v.strip() for v in args.split(",")]
            is_save = op in ("SpillXMM", "SpillXmmSeh")
            if op == "SpillXmmSeh":
                first, last, off0 = value(parts[0], eq), value(parts[1], eq), value(parts[3], eq)
                step = value(parts[4], eq)
                breg = "%" + parts[5]
            else:
                first, last, off0 = value(parts[0], eq), value(parts[1], eq), value(parts[2], eq)
                step = value(parts[3], eq) if len(parts) > 3 else -16
                breg = "%" + (parts[4] if len(parts) > 4 else "rbp")
            if breg != base:
                continue
            for n in range(first, last + 1):
                off = delta + off0 + step * (n - first)
                record(stores if is_save else loads, f"xmm{n}", off)
            continue
        if op not in ("movq", "movdqu", "stmxcsr", "ldmxcsr", "fnstcw", "fldcw"):
            continue
        parts = [v.strip() for v in args.split(",")]
        mem = next((v for v in parts if v.endswith("(" + base + ")")), None)
        if not mem:
            continue
        disp = mem.split("(")[0] or "0"
        off = delta + value(disp, eq)
        if len(parts) == 1:
            save = op in ("stmxcsr", "fnstcw")
            reg = "mxcsr" if op.endswith("mxcsr") else "fpucw"
        else:
            save = parts[1] == mem
            reg = parts[0 if save else 1].lstrip("%")
            require((op == "movdqu") == reg.startswith("xmm"), line)
        if mode == "ctx" and reg in ("r11", "r10", "rax"):
            # RSP is synthesized as caller SP. RIP travels via a scratch GPR.
            if save and off == 0:
                reg = "rsp"
            elif "GS_STACK_" in disp:
                reg = disp.split("GS_STACK_")[1]
            else:
                reg = "rip"
        if mode == "poll" and reg == "rax" and off == 120:
            reg = "rflags"
        if mode == "callee" and save and reg == "rax" and delta == 112 and off == 32:
            reg = "arg5"
        if mode == "callee" and off >= delta:
            continue  # incoming Win64 argument, above this frame
        record(stores if save else loads, reg, off)
    return stores, loads


def aslots(body, eq, mode):
    stores, loads = {}, {}
    expanded = re.sub(
        r"^\s*A64QRegs\s+(stp|ldp)\s*$",
        lambda m: "\n".join(
            f"    {m[1]} q{i}, q{i + 1}, [sp, #0x{0x110 + 16 * i:x}]" for i in range(0, 32, 2)
        ),
        body,
        flags=re.MULTILINE,
    )
    expanded = re.sub(
        r"^\s*A64(Stp|Ldp)\s+([xdq]\d+),\s*([xdq]\d+),\s*([.\w-]+)\s*$",
        lambda m: f"    {m[1].lower()} {m[2]}, {m[3]}, [sp, #{m[4]}]",
        expanded,
        flags=re.MULTILINE,
    )
    def expand_pairs(match):
        op, base, start, step, *registers = (x.strip() for x in match[1].split(","))
        require(op in ("stp", "ldp") and len(registers) % 2 == 0, match[0])
        return "\n".join(
            f"{op} {a}, {b}, [{base}, #{value(start, eq) + i * value(step, eq)}]"
            for i, (a, b) in enumerate(zip(registers[::2], registers[1::2]))
        )

    expanded = re.sub(r"^[ \t]*A64Regs\s+(.+)$", expand_pairs, expanded, flags=re.MULTILINE)
    for m in re.finditer(
        r"^\s*(stp|ldp|str|ldr)\s+([xdq]\d+),\s*(?:([xdq]\d+),\s*)?"
        r"\[(sp|\\c)(?:,\s*#([.\w-]+))?\](!?)",
        expanded,
        re.MULTILINE,
    ):
        op, r1, r2, base, disp, pre = m.groups()
        require(base == ("\\c" if mode == "ctx" else "sp"), m[0])
        require((op.endswith("p")) == bool(r2), m[0])
        off = 0 if pre else value(disp or "0", eq)
        for idx, reg in enumerate(filter(None, (r1, r2))):
            if mode == "ctx":
                if idx and r1 == "x30":
                    require(reg == ("x30" if op == "stp" else "x3"), m[0])
                    reg = "pc"
                if reg == "x17":
                    reg = {"LA64_CTX_SP": "sp", "LA64_CTX_FPCR": "fpcr"}[disp]
            elif mode == "poll":
                if reg == "x29" and idx:
                    reg = "frameCopy"
                if reg == "x30" and not idx:
                    reg = "nzcv"
            record(stores if op.startswith("st") else loads, reg, off)
            off += width(reg)
    return stores, loads


def frame(label, size, saved, loaded, required, skip=(), shadow=0):
    """Prove interval separation at every base, then equality of the
    corresponding byte addresses for each lane of each restored register.
    Adjacent intervals suffice by transitivity in increasing address order.
    """
    require(set(saved) == required, f"{label} save set differs {set(saved) ^ required}")
    require(
        set(loaded) == required - set(skip),
        f"{label} restore set differs {set(loaded) ^ (required - set(skip))}",
    )
    base, lane = z.Ints("frameBase byteLane")
    prev = base + shadow
    claims = []
    for reg, off in sorted(saved.items(), key=lambda r: r[1]):
        lo = base + off
        end = lo + width(reg)
        claims.extend((prev <= lo, end <= base + size, lo % min(8, width(reg)) == 0))
        prev = end
        if reg in loaded:
            addr = base + loaded[reg] + lane
            claims.append(z.Implies(lane < width(reg), z.And(addr == lo + lane, addr >= lo, addr < end)))
    prove(
        f"{label} {size} B, {len(saved)} slots",
        [base > 0, base % 8 == 0, base <= U64 - size, lane >= 0, lane < 16],
        *claims,
    )


def regs(prefix, lo, hi):
    return {prefix + str(i) for i in range(lo, hi + 1)}


def immediate(text, regex):
    m = re.search(regex, text)
    require(m, f"missing immediate {regex}")
    return int(m[1], 0)


def context(src, file, eq, arm, darwin, win):
    text = src[file]
    prefix = "Win" if win else ""
    macro = prefix + "CjCtx"
    save = block(text, macro + "Save", True)
    resume = block(text, macro + "Resume", True)
    swap = block(text, "cj_ctx_swap")
    label = Path(file).stem
    for func, op in [
        ("CJThreadContextGet", "Save"),
        ("CJThreadContextSet", "Resume"),
        ("CJThreadMcall", "Save"),
        ("CJThreadExecute", "Resume"),
    ]:
        require(macro + op in block(text, func), label + " " + func)
    if not win:
        require(macro + "Save" in swap and macro + "Resume" in swap, label + " swap")
    if arm:
        required = regs("x", 18, 30) | regs("d", 8, 15) | {"pc", "sp", "fpcr"}
        for variant in ["linux", "android/ohos", "darwin"]:

            def select_skip(m, variant=variant):
                return m[1] if variant == "android/ohos" else m[2]

            def select_linux(m, variant=variant):
                return m[1] if variant == "linux" else m[2]

            body = re.sub(
                r"\.ifdef \.Lskip_x18(.*?)\.else(.*?)\.endif", select_skip, save + resume, flags=re.DOTALL
            )
            body = re.sub(
                r"\.ifdef \.Llinux(.*?)\.else(.*?)\.endif", select_linux, body, flags=re.DOTALL
            )
            a, b = aslots(body, eq, "ctx")
            frame(
                label + " context " + variant,
                eq["LA64_CTX_SIZE"],
                a,
                b,
                required - ({"x18"} if variant == "android/ohos" else set()),
                {"x18"} if variant == "darwin" else set(),
            )
            for name, offset in a.items():
                field = {"x29": "X29_FP", "x30": "X30_LR"}.get(name, name.upper())
                require(offset == eq["LA64_CTX_" + field], label + " " + name)
            require(re.search(r"mov\s+sp,\s*x17", resume) and re.search(r"br\s+x3", resume), label)
    else:
        required = {"rsp", "rbp", "rbx", "rip", "mxcsr", "fpucw"} | regs("r", 12, 15)
        if win:
            required |= {"rdi", "rsi"} | regs("xmm", 6, 15)
        bounds = {"LOW", "HIGH", "DEALLOC"} if win else set()
        a, b = xslots(save + resume, eq, r"%\c", "ctx")
        frame(
            label + " scheduler", eq["LWIN64_CTX_SIZE" if win else "LX64_CTX_SIZE"], a, b, required | bounds
        )
        for name, offset in a.items():
            field = "GS_STACK_" + name if name in bounds else "FPU_CW" if name == "fpucw" else name.upper()
            require(offset == eq["LX64_CTX_" + field], label + " " + name)
        if win:
            for name, addr in zip(("LOW", "HIGH", "DEALLOC"), ("0x10", "0x08", "0x1478")):
                off = "LX64_CTX_GS_STACK_" + name
                require(re.search(r"%gs:" + addr + r",\s*%r11\s+movq\s+%r11,\s*" + off, save), off)
                require(re.search(off + r".*%r10\s+movq\s+%r10,\s*%gs:" + addr, resume), off)
            cs, _ = xslots(swap, eq, "%rcx", "ctx")
            _, cl = xslots(swap, eq, "%rdx", "ctx")
            frame(label + " cooperative swap", 256, cs, cl, required)
            require(cs["r12"] == 40 and cs["r13"] == 48 and cs["rip"] == 72, label)
    return cs if win else a


def poll(src, file, eq, arm, darwin, win):
    body = block(src[file], "cj_safepoint_poll_trampoline")
    label = Path(file).stem + " safepoint"
    if arm:
        size = immediate(body, r"sub\s+sp,\s*sp,\s*#(\w+)")
        require(size == immediate(body, r"add\s+sp,\s*sp,\s*#(\w+)"), label)
        saved, loaded = aslots(body, eq, "poll")
        required = regs("x", 0, 30) | regs("q", 0, 31) | {"frameCopy", "nzcv"}
        frame(label, size, saved, loaded, required, {"frameCopy", "x18"})
        require(re.search(r"mov\s+x0,\s*sp", body) and "blr" in body, label)
    else:
        size = immediate(body, r"(?:subq\s+\$|leaq\s+-)(\d+)")
        shadow = 32 if win else 0
        saved, loaded = xslots(body, eq, "%rsp", "poll", -shadow)
        required = (
            {"rax", "rbx", "rcx", "rdx", "rdi", "rsi", "rbp", "rflags"}
            | regs("r", 8, 15)
            | regs("xmm", 0, 15)
        )
        _, schema = struct_layout(src, "CjSafepointFrameX64")
        for reg, off in saved.items():
            expected = schema["xmmWords"] + 16 * int(reg[3:]) if reg.startswith("xmm") else schema[reg]
            require(off == expected, f"{label} {reg} disagrees with CjSafepointFrameX64")
        require(
            size - shadow == 384
            and re.search(r"pushq\s+%rbp|\bEnter\b|\bPush\s+rbp\b", body)
            and re.search(r"popq\s+%rbp|\bLeave\b|\bReturn\b", body),
            label,
        )
        require(re.search(r"leaq\s+32\(%rsp\),\s*%rcx" if win else r"movq\s+%rsp,\s*%rdi", body), label)
        # RBP in the payload is the stub FP. Caller RBP is pushed separately.
        frame(
            label,
            size,
            {r: o + shadow for r, o in saved.items()},
            {r: o + shadow for r, o in loaded.items()},
            required,
            {"rbp"},
            shadow,
        )
        if "subq" in body:
            require(body.index("subq") < body.index("pushfq") < body.index("popfq"), label)
            # SUB writes arithmetic flags. A nonzero post-SUB SP forces ZF=0,
            # regardless of incoming ZF. This is a snapshot issue, not an ABI
            # requirement that arbitrary C functions preserve caller flags.
            sp = z.BitVec("alignedSp", 64)
            before = z.Bool("entryZF")
            finding(
                src,
                file,
                "pushfq",
                "safepoint RFLAGS captures SUB flags instead of entry flags (ZF=1 becomes 0)",
                sp == 0x10000,
                before,
                before != (sp - size == 0),
            )
            if win:
                require(body.index("popfq") < body.index("addq"), label)
                finding(
                    src,
                    file,
                    "addq    $416, %rsp",
                    "Win64 epilogue ADD clobbers restored arithmetic flags",
                    sp == 0x10000,
                    before,
                    before != (sp - size + 416 == 0),
                )
        else:
            require(body.index("leaq") < body.index("pushfq") < body.index("popfq"), label)
            print(f"[FIXED] {file} safepoint uses LEA for SP adjustment, preserving entry/restored RFLAGS")
    return size


def callee(src, file, arm, darwin, win, extra=False):
    macro = (
        "CalleeSavedStub" + ("A64" if arm else "X64")
        if darwin
        else ("C2RStub" if arm else "CalleeSavedRegistersStub" + ("WithMoreArgs" if extra else ""))
    )
    text = src[file]
    body = block(text, macro, True)
    if win and "CalleeSavedStub " in body:
        m_del = re.search(r"CalleeSavedStub\s+[^,]+,\s*[^,]+,\s*[^,]+,\s*([^,\s]+),\s*(\d+)", body)
        require(m_del, f"unexpected Win64 CalleeSavedStub delegation in {macro}")
        body = block(text, "CalleeSavedStub", True).replace(r"\frame", m_del[1])
        if m_del[2] == "0":
            body = re.sub(r"\.if \\more.*?\.endif", "", body, flags=re.DOTALL)
        def expand_frame(match):
            frame_size, offset, registers = match.groups()
            return (block(text, "CalleeFrame", True).replace(r"\frame", frame_size)
                    .replace(r"\off", offset).replace(r"\regs", registers))

        body = re.sub(r"CalleeFrame\s+([^,]+),\s*([^,]+),\s*(.+)", expand_frame, body)
    # Normal return, Linux arm/x64 select the direct TLS path.
    body = re.sub(r"\.ifdef \.Llinux(.*?)\.else.*?\.endif", r"\1", body, flags=re.DOTALL)
    if not darwin:
        body = re.sub(r"\.ifdef \.Ldarwin\b.*?(?:\.if\b.*?\.endif\s*)*\.endif", "", body, flags=re.DOTALL)
    body = (
        re.split(r"^\s*(?:retq|\bReturn\b)", body, maxsplit=1, flags=re.MULTILINE)[0]
        if win
        else re.split(
            r"^\s*(?:retq|\.ifdef .Ldirect_throw|\.if \\allocation)", body, maxsplit=1, flags=re.MULTILINE
        )[0]
    )
    label = Path(file).stem + " " + macro
    eq = {k: int(a) * int(b) for k, a, b in re.findall(r"\.equ\s+(\.L\w+),\s*\((\d+) \* (\d+)\)", text)}
    if arm:
        for op in ("A64Enter", "A64Leave"):
            definition = block(text, op, True)
            body = re.sub(r"^\s*" + op + r"\s+([^,\s]+).*?$",
                          lambda m: definition.replace(r"\size", m[1]), body, flags=re.MULTILINE)
        if "A64CalleeRegs A64Stp" in body:
            pairs = block(text, "A64CalleeRegs", True)
            require(r"A64Each \op, \off, 16," in pairs, label)
            body = body.replace("A64CalleeRegs A64Stp", pairs.replace(
                r"A64Each \op, \off,", "A64Regs stp, sp, .LSTUB_CALLEE_BASE,"))
            eq[".LSTUB_CALLEE_BASE"] = immediate(text, r"\.equ .LSTUB_CALLEE_BASE, (\w+)")
        size = value(re.search(r"\[sp, #-(\S+)\]!", body)[1], eq)
        require(value(re.search(r"\[sp\], #(\S+)", body)[1], eq) == size, label)
        if not darwin:
            first = immediate(text, r"\.equ .LSTUB_CALLEE_BASE, (\w+)")
            require(r".LSTUB_CALLEE_BASE + 8 * (\n - 19)" in text, label)
            eq.update({f".Lmrt_a64_callee_x{i}": first + 8 * (i - 19) for i in range(19, 29)})
        a, b = aslots(body, eq, "callee")
        required = regs("x", 19, 30)
        tls, out = "x28", "x0"
    else:
        m_size = re.search(r"subq\s+\$([^,]+),\s*%rsp|\b(?:Enter|Alloc)\s+([^\s,]+)", body)
        size = value(m_size[1] or m_size[2], eq)
        require(
            re.search(r"pushq\s+%rbp|\bEnter\b|\bPush\s+rbp\b", body)
            and (win or re.search(r"popq\s+%rbp|\bLeave\b", body)),
            label,
        )
        a, b = xslots(body, eq, "%rbp", "callee", size)
        required = regs("r", 12, 15) | {"rbx"}
        if win:
            required |= {"rdi", "rsi", "rax"}
            if extra:
                require(a["arg5"] == 32, label)
                required.add("arg5")
        tls, out = "r15", "rax"
    # Darwin reuses the dead TLS spill for the return value across TLS reload.
    # Win64 has distinct shadow/return slots. Only the other GPRs round trip.
    if darwin:
        require(a.pop(out) == a[tls] and b.pop(out) == a[tls], label)
    skip = {tls} | ({"arg5"} if extra else set())
    frame(label, size, a, b, required, skip, 32 if win else 0)
    return size


def stack(src, file, eq, arm, win, sizes):
    text = src[file]
    init = block(text, "cj_ctx_init")
    tramp = block(text, "cj_ctx_trampoline")
    pivot = block(text, "cj_stack_pivot_call")
    entry = block(text, "CJThreadContextInit")
    label = Path(file).stem
    shadow = 32 if win else 0
    if arm:
        require("and x1, x1, #-16" in init and "and x0, x0, #-16" in pivot, label)
        require(re.search(r"str\s+x2,\s*\[x0, #LA64_CTX_SP\]", entry), label)
        require("mov sp, x0" in pivot and "mov sp, x19" in pivot, label)
        require("blr x19" in tramp and "blr x4" in pivot, label)
        saved, loaded = aslots(pivot, eq, "pivot")
        depth = immediate(pivot, r"\[sp, #-(\d+)\]!")
        require(depth == immediate(pivot, r"\[sp\], #(\d+)") and depth % 16 == 0, label)
        frame(label + " pivot", depth, saved, loaded, {"x19", "x29", "x30"})
        fresh = reserve = pre = switch = push = ret = 0
    else:
        for body in (init, pivot):
            require(re.search(r"andq\s+\$-16,", body), label)
        require(re.search(r"movq\s+%rbp,\s*%rsp", pivot) and re.search(r"popq\s+%rbp|\bLeave\b", pivot), label)
        require(re.search(r"callq\s+\*%r12", tramp) and re.search(r"callq\s+\*%rax", pivot), label)

        def sub(body):
            return sum(int(n, 0) for n in re.findall(r"subq\s+\$(\w+),", body))

        fresh, reserve, pre, switch = map(sub, (init, tramp, pivot, entry))
        ret = push = 8
        save = block(text, ("Win" if win else "") + "CjCtxSave", True)
        require(re.search(r"leaq\s+8\(%rsp\),\s*%r11", save), label)
        if win:
            require(re.search(r"leaq\s+8\(%rsp\),\s*%rax", block(text, "cj_ctx_swap")), label)
    # top is arbitrary, caller is aligned just before call, ret accounts for
    # the x64 hardware push. CJThreadContextInit jumps to a function directly.
    top, caller = z.Ints("stackTop callerSP")
    aligned = (top / 16) * 16
    incoming = caller - ret
    direct = aligned - switch
    sites = [aligned - fresh - reserve, aligned - pre] + [incoming - push - n for n in sizes]
    prove(
        label + " SP alignment at calls, direct entry and resume",
        [top >= 4096, top <= U64, caller >= 4096, caller <= U64, caller % 16 == 0],
        aligned <= top,
        top - aligned < 16,
        (incoming + ret) % 16 == 0,
        (direct + ret) % 16 == 0,
        direct + ret + shadow <= aligned,
        shadow <= reserve,
        shadow <= pre,
        *[z.And(site > 0, site % 16 == 0, (site - ret) % 16 == ret) for site in sites],
    )


def struct_layout(src, name):
    body = src["packages/rt_asm/src/rt_asm.cj"].split("public struct " + name + " {")[1].split("}")[0]
    size = 0
    fields = {}
    for key, words, bits in re.findall(r"public var (\w+): (?:VArray<UInt64, \$(\d+)>|UInt(\d+))", body):
        fields[key] = size
        size += int(words) * 8 if words else int(bits) // 8
    return size, fields


def assembly(src):
    eq = numbers(src)
    surface = "packages/rt_asm/src/rt_asm.cj"
    anchors(
        src,
        surface,
        "public func asmCtxInit(ctx: CPointer<CjContext>",
        "public func asmCtxSwap(fromCtx: CPointer<CjContext>,toCtx: CPointer<CjContext>",
        "public func asmSetSafepointHandler(handler: CFunc<(CPointer<CjSafepointFrame>",
    )
    anchors(src, "packages/rt_sched/cjthread.cj", "CJTHREAD_STACK_ALIGN: UInt64 = 16")
    small, xfields = struct_layout(src, "CjContextX64")
    large, afields = struct_layout(src, "CjContextA64")
    payload, pfields = struct_layout(src, "CjSafepointFrameX64")
    require((small, large, payload) == (80, 192, 384), "typed layout changed")
    byte = z.Int("byteOffset")
    for name in ("x86_64", "aarch64", "x86_64_win"):
        file = ASM + name + ".cj"
        arm = name.startswith("aarch64")
        darwin = False
        win = name.endswith("_win")
        fields = context(src, file, eq, arm, darwin, win)
        pollsize = poll(src, file, eq, arm, darwin, win)
        stub = file if darwin or win else ASM + "rt_stubs_" + name + ".cj"
        sizes = [pollsize, callee(src, stub, arm, darwin, win)]
        if win:
            sizes.append(callee(src, stub, arm, darwin, win, True))
        stack(src, file, eq, arm, win, sizes)
        if not win:
            layout = afields if arm else xfields
            for reg, off in fields.items():
                require(layout[{"x29": "x29Fp", "x30": "x30Lr"}.get(reg, reg)] == off, name + " " + reg)
        init = block(src[file], "cj_ctx_init")
        if arm:
            require(re.search(r"str\s+x4,\s*\[x0, #LA64_CTX_FPCR\]", init), name)
            high = eq["LA64_CTX_FPCR"] + 8
            token = "x4, [x0, #LA64_CTX_FPCR]" if not darwin else "x4,       [x0, #LA64_CTX_FPCR]"
        elif win:
            high = immediate(init, r"movq\s+\$0, (0xf8)\(%rcx\)") + 8
            token = "$0, 0xf8(%rcx)"
        else:
            require("LX64_CTX_SIZE(%rdi)" in init, name)
            high = eq["LX64_CTX_SIZE"] + 8
        extent = max(o + width(r) for r, o in fields.items())
        if high > small:
            finding(
                src,
                file,
                token,
                f"{name} cooperative init writes through byte {high - 1}, swap uses {extent} B, public asmCtxInit/Swap type is {small} B",
                byte == high - 1,
                byte >= small,
            )
        else:
            prove(
                name + " cooperative context fits CjContextX64",
                [0 <= byte, byte < max(high, extent)],
                byte < small,
            )
        if arm:
            saved, _ = aslots(block(src[file], "cj_safepoint_poll_trampoline"), eq, "poll")
            finding(
                src,
                file,
                "stp x29, x30, [sp, #0x00]",
                "asmSetSafepointHandler exposes x64 payload on AArch64 (offset 0 holds x29, x0 is at +16)",
                byte == pfields["rax"],
                byte == saved["x29"],
                byte != saved["x0"],
            )
    # Use the actual overlap and alignment predicates on deliberately bad layouts.
    first = eq["LX64_CTX_XMM6"]
    shifted = eq["LX64_CTX_XMM7"] - 8
    witness(
        "[NEG] half-width XMM stride overlaps",
        first <= byte,
        byte < first + 16,
        shifted <= byte,
        byte < shifted + 16,
    )
    witness(
        "[NEG] missing x64 FP push misaligns call", byte > 4096, byte % 16 == 0, (byte - 8 - 384) % 16 != 0
    )


def run(src):
    print(f"Z3 {z.get_version_string()} timeout={TIMEOUT} ms per query")
    memory(src)
    lists(src)
    lifecycle(src)
    config(src)
    assembly(src)


if __name__ == "__main__":
    run(sources())
