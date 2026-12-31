"""SMT obligations. Integers model widened arithmetic, bit vectors model wrapping operations."""
import re
import z3 as z
from z3 import And, Or, Not, If, Implies, Ints, BitVecs, ULT, ULE, UGE, UGT
from checks import ROOT, sources, require, number, prove, witness

U32, U64 = 2**32 - 1, 2**64 - 1


def read(path):
    return (ROOT / "packages" / path).read_text()


def atomic_ir():
    ir = sources["atomics_and_hooks"]
    bodies = dict(re.findall(r"^define [^@]+@(\w+)\([^\n]*\{\n(.*?)^\}", ir, re.M | re.S))
    def match(fn, pattern):
        m = re.search(pattern, bodies[fn])
        require(m, f"unexpected LLVM instruction in {fn}: {pattern}")
        return m.groups()

    # Permissions form a bit lattice, A=1, R=2, SC=4. Acquire and release
    # are incomparable. seq_cst also supplies the direction of the operation.
    perm = dict(monotonic=0, acquire=1, release=2, acq_rel=3, seq_cst=7)
    order = z.BitVec("order", 32)
    for w in (16, 32, 64):
        def fn(op):
            return "__atomic_" + op + "_2" if w == 16 else f"cj_atomic_{op}_u{w}"
        ld, align = match(fn("load"), rf"load atomic i{w}, ptr %p (\w+), align (\d+)\s+ret i{w} %v")
        require(int(align) * 8 == w, "load alignment")
        stores = re.findall(rf"store atomic i{w} %v, ptr %p (\w+), align (\d+)", bodies[fn("store")])
        require(len(stores) == (1 if w == 16 else 2) and all(int(a)*8 == w for _, a in stores),
                "store width or alignment")
        tag = 5
        if w != 16:
            tag = int(match(fn("store"), r"icmp eq i32 %order, (\d+)\s+br i1 %sc, label %strong, label %release")[0])
            for op in ("load", "store"):
                require(re.search(rf"@__atomic_{op}_{w//8} = alias .*@{fn(op)}$", ir, re.M), "wrong ABI alias")
        st = If(order == tag, perm[stores[0][0]], perm[stores[-1][0]])
        def ordered(write):
            return And(perm[ld] & 1 != 0, Or(write == 2, write == 7),
                       Implies(order == 5, And(perm[ld] == 7, write == 7)))
        prove(f"order{w}", [], ordered(st), ordered(If(order == 5, 2, st)))
        x, y, expected = BitVecs("old new expected", w)
        if w != 16:
            success, failure, a, field = match(fn("cas"),
                rf"cmpxchg ptr %p, i{w} %expected, i{w} %desired (\w+) (\w+), align (\d+)\s+"
                rf"%old = extractvalue .* %pair, (\d+)\s+ret i{w} %old")
            require((success, failure, int(a)*8, field) == ("seq_cst", "seq_cst", w, "0"), "CAS ABI")
            # LLVM strong cmpxchg returns the pre-state; bool wrappers compare that with expected.
            memory = z.Array("mem", z.IntSort(), x.sort())
            i, j = Ints("i j")
            observed = z.Select(memory, i)
            post = If(observed == expected, z.Store(memory, i, y), memory)
            def cas(ret):
                return And(ret == x, z.Select(post, i) == If(x == expected, y, x),
                           Implies(j != i, z.Select(post, j) == z.Select(memory, j)))
            prove(f"strong CAS{w}", [observed == x], cas(observed), cas(z.Select(post, i)))
        for op in (["fetch_or", "fetch_and"] if w == 16 else ["fetch_or","fetch_and","fetch_add","xchg"]):
            inst, strength, a = match(fn(op),
                rf"atomicrmw (\w+) ptr %p, i{w} %v (\w+), align (\d+)\s+ret i{w} %old")
            require(strength == "seq_cst" and int(a)*8 == w, "RMW ABI")
            after = {"or": x | y, "and": x & y, "add": x + y, "xchg": y}[inst]
            spec = {"fetch_or": And(after & y == y, after & ~y == x & ~y),
                    "fetch_and": And(after & ~y == 0, after & y == x & y),
                    "fetch_add": after - y == x, "xchg": after == y}
            prove(f"{op}{w}", [], spec[op])
    for suffix, required in (("acq", "acquire"), ("rel", "release"), ("seqcst", "seq_cst")):
        require(match("cj_atomic_fence_" + suffix, r"fence (\w+)")[0] == required, "wrong fence")

    mask, slots = map(int, match("cj_rt_root_slot", r"and i64 %index, (\d+)\s+%p = getelementptr \[(\d+) x i64\]"))
    require(f"[{slots} x i64] zeroinitializer, align 64" in ir, "root allocation")
    idx = z.BitVec("index", 64)
    def inside(m):
        k = idx & m
        return And(ULT(k, slots), k == z.URem(idx, 8), ULE(k*8 + 8, 64))
    prove("root slot mask", [], inside(mask), inside(15))
    acq = match("lookup_hook", r"load atomic i64, ptr %hooks (\w+), align 8")[0]
    require("icmp eq i64 %addr, 0" in bodies["lookup_hook"] and "ret ptr null" in bodies["lookup_hook"]
            and "getelementptr ptr, ptr %table, i64 %index" in bodies["lookup_hook"], "hook GEP/null")
    for arity in (3, 4):
        match(f"call{arity}", r"icmp eq ptr %fn, null.*")
        match(f"call{arity}", r"missing:\s+ret i64 0\s+invoke:\s+%r = notail call")
    for family, path, prefix, capacity in [
        ("sched", "rt_sched/sched_live.cj", "SCHED_HOOK_", 30),
        ("sync", "rt_sync/src/sync_live.cj", "HOOK_", 23),
        ("api", "rt_api/src/rt_live_api.cj", "API_HOOK_", 35)]:
        codes = [int(v) for v in re.findall(r"const " + prefix + r"\w+: UInt64 = (\d+)u64", read(path))]
        require(max(codes)+1 == capacity, "hook table extent")
        if family == "sched":
            require(f"g_stackHooks = VArray<UInt64, ${capacity}>" in read("rt_zgc_cycle/src/z_roots_live.cj"), "sched table")
        rel = match(f"cj_{family}_set_hooks", rf"store atomic i64 %table, ptr @g_cj_{family}_hooks (\w+), align 8")[0]
        require(f"@g_cj_{family}_hooks" in bodies[f"cj_{family}_hook_call"], "wrong hook table")
        # Reads-from the release, fully initialized and immutable until reader quiescence.
        # Ranks encode a linear extension of required happens-before edges.
        init, publish, obtain, use = Ints("init publish obtain use")
        synchronized = bool(perm[rel] & 2 and perm[acq] & 1)
        def visible(sync):
            return Implies(Implies(sync, publish < obtain), init < use)
        prove(f"{family} publication", [init < publish, obtain < use], visible(synchronized), visible(False))
        valid = Or(*[idx == i for i in codes])
        prove(f"{family} slot bounds", [valid], ULE(idx*8+8, capacity*8), ULE(idx*8+8, (capacity-1)*8))
    # Distinct declared roots may not alias even though arbitrary indices wrap.
    roots = [int(v) for v in re.findall(r"const RT_ROOT_SLOT_\w+: UInt64 = (\d+)u64", read("rt_asm/src/rt_asm.cj"))]
    require(len(roots) == len(set(roots)) >= 7, "root id declarations")
    other = z.BitVec("other", 64)
    prove("declared roots injective", [Or(*[idx == k for k in roots]), Or(*[other == k for k in roots]),
          idx != other], (idx & mask) != (other & mask))
    match("cj_darwin_set_syscall_handler", r"store atomic i64 %addr, ptr @g_cj_darwin_syscall_handler release, align 8")
    match("cj_sys_syscall6", r"load atomic i64, ptr @g_cj_darwin_syscall_handler acquire, align 8")
    fallback, handler = BitVecs("fallback handler", 64)
    match("cj_sys_syscall6", r"icmp eq i64 %addr, 0\s+%fn = select i1 %empty, ptr @cjDarwinSyscall6, ptr %handler")
    chosen = If(handler == 0, fallback, handler)
    prove("Darwin fallback", [fallback != 0], And(chosen != 0, Implies(handler != 0, chosen == handler)),
          handler != 0)
    witness("HookCallerBound", [idx == 30, UGT(idx*8+8, 30*8)])


def file_access():
    size, i, pe, image = Ints("bytes index pe image")
    count = size / 8
    prove("init array whole slots", [size >= 0, size <= U32, i >= 0, i < count],
          And(i*8+8 <= size, size-count*8 < 8), i*8+16 <= size)
    prove("PE signature guard", [image >= 64, image <= U64, pe >= 0, pe <= U32, pe+4 <= image],
          And(60+4 <= image, pe+4 <= U64, pe < image))
    current, undef, off, flag = Ints("current undef off flag")
    wanted = If(flag == 0, off, off+1)
    conflict = And(current != undef, current != wanted)
    prove("merge consistency", [undef != off, undef != off+1],
          Implies(Not(conflict), Or(current == undef, (current-off == 1) == (flag != 0))))


def extensions():
    rec, end, n = Ints("record end size")
    hdr = number(sources["extension_meta"], "XM_TYPE_EXT_BYTES")
    # Size guard makes size+15 exact. The address addition itself may wrap.
    raw = (rec + ((n+15)/16)*16) % (U64+1)
    nxt = If(Or(raw <= rec, raw > end), end, raw)
    def progress(p):
        return And(p > rec, p <= end, n <= p-rec, p-rec-n < 16,
                   Or(p == end, (p-rec) % 16 == 0))
    prove("TypeExt padded progress", [0 < rec, rec < end, end <= U64, n >= hdr,
          n <= 0xfffffff0, n <= end-rec], progress(nxt), progress(raw))
    major, minor, patch = Ints("major minor patch")
    unstable = And(major <= 1, minor <= 2, Or(minor != 2, patch < 3))
    lexical = Or(major < 1, And(major == 1, Or(minor < 2, And(minor == 2, patch < 3))))
    prove("equal major comparison", [major == 1], unstable == lexical)
    witness("LowerMajor", [major == 0, minor == 3, patch == 0, unstable != lexical])


def fields():
    a, n, length = BitVecs("start count length", 64)
    valid = And(ULE(a, length), ULE(n, length-a))
    exact = ULE(z.ZeroExt(1, a) + z.ZeroExt(1, n), z.ZeroExt(1, length))
    prove("array view nonwrapping", [], valid == exact, ULE(a+n, length) == exact)
    mask = number(sources["field_info"], "FI_RECORD_ALIGN_MASK")
    out = If(UGT(n, U64-mask), z.BitVecVal(U64, 64), (n+mask) & ~mask)
    prove("record footprint", [], And(UGE(out, n), ULE(out-n, 15), Or(out == U64, out & 15 == 0)))
    i, count = Ints("index fields")
    prove("field metadata offsets", [i >= 0, i < count, count < 65536],
          And(i*4+4 <= count*4, i*8+8 <= count*8, i*8 < U32))


def reflection():
    nf, sf, nm, sm, i = Ints("nf sf nm sm i")
    hdr = number(sources["reflect_meta"], "RI_OFF_BASE")
    for kind, counts in [("ordinary", [nf, sf, nm, sm]), ("enum methods", [nm, sm])]:
        prefix = 0
        for k, count in enumerate(counts):
            start = hdr if len(counts) == 4 else 0  # enum offsets relative to EI_OFF_BASE
            pos = start + (prefix + i)*8
            prove(f"reflection {kind} {k}", [nf >= 0, nf < 65536, sf >= 0, sf < 65536,
                  nm >= 0, nm <= U32, sm >= 0, sm <= U32, i >= 0, i < count],
                  And(pos >= start + prefix*8, pos+8 <= start+(prefix+count)*8,
                      pos+8 <= start+sum(counts)*8, pos+8 <= U64))
            prefix += count
    own, generic, tt, reflected = z.Bools("own generic template reflected")
    allowed = If(own, If(generic, And(tt, reflected), True), False)
    prove("generic reflection gate", [], allowed == And(own, Or(Not(generic), And(tt, reflected))),
          own == allowed)


def reflect_runtime():
    start, n, cap, i, payload = Ints("start n cap i payload")
    prove("actual argument access", [0 <= start, start <= cap, n <= cap-start,
          cap <= U64, n < 65536, i >= 0, i < n], And(start+i < cap, start+i < U64))
    box = ((payload+8+7)/8)*8
    prove("annotation sret", [payload > 0, payload <= 24],
          And(payload <= 3*8, payload+8 <= box, box <= 32), payload <= 2*8)
    array = z.BitVec("array", 64)
    off = number(sources["reflect_runtime"], "MARRAY_CONTENT_OFF")
    raw = If(array == 0, 0, array+off)
    prove("raw pointer null and range", [ULE(array, U64-off)], And((raw == 0) == (array == 0), UGE(raw, array)))


def layout():
    off, sz = BitVecs("offset size", 32)
    for a in [1, 2, 4, 8, 16, 32, 64, 128]:
        aligned = (off+a-1) & ~(a-1)
        room = z.ZeroExt(1, aligned) + z.ZeroExt(1, sz)
        prove(f"layout append alignment {a}", [ULE(off, U32-(a-1)), ULE(room, U32)],
              And(UGE(aligned, off), ULT(aligned-off, a), aligned & (a-1) == 0, UGE(aligned+sz, aligned)))
    slots, k = Ints("slots k")
    prove("GcTib bitmap index", [k >= 0, k < slots, slots <= U32],
          And(k/8 < (slots+7)/8, 8*(k/8) + k%8 == k), k/8 < slots/8)
    # Project the actual byte writes onto an arbitrary byte of the UUID.
    ti = read("rt_loader/src/type_info.cj")
    copy = sources["type_layout"].split("func tiCopyLayoutExceptUuid(")[1].split("\n}")[0]
    writes = re.findall(r"rawWriteU(\d+)\(dst \+ (TI_OFF_\w+)( \+ 1u64)?", copy)
    require(len(writes) == 9, "layout copy changed")
    uuid = number(ti, "TI_OFF_UUID")
    for_index = z.Int("byte")
    intervals = [(number(ti, field)+bool(extra), int(w)//8) for w, field, extra in writes]
    prove("UUID preserved", [uuid <= for_index, for_index < uuid+4],
          And(*[Or(for_index < p, for_index >= p+w) for p, w in intervals]))
    witness("LayoutWrap", [off == 0xfffffff8, sz == 8, ULT(off+sz, off)])


def coordinator():
    def val(key):
        return number(sources["package_init"], "PI_" + key)
    i, j = Ints("index successor")
    start = val("HDR_BYTES")
    for kind in ("UNIT", "WAITER", "TOKEN"):
        n, stride = val("MAX_" + kind + "S"), val(kind + "_BYTES")
        limit = start+n*stride
        prove(kind + " slab separation", [0 <= i, i < j, j < n],
              And(start+(i+1)*stride <= start+j*stride, start+(j+1)*stride <= limit, limit <= U64))
        start = limit
    t = z.BitVec("next_token", 64)
    prove("owner token monotonic", [t != 0, t != U64], And(t+1 != 0, UGT(t+1, t)))
    p = val("U_FUTEX")
    # The two rawMemZero ranges are half open.
    def survives(first_end):
        return Not(Or(And(i >= 0, i < first_end), And(i >= val("U_IMAGE_HDR"), i < val("UNIT_BYTES"))))
    prove("purge preserves sequence", [i >= p, i < p+4], survives(p), survives(val("UNIT_BYTES")))


def callbacks():
    src = sources["rt_callbacks"]
    fields = re.findall(r"const ZCB_OFFSET_(\w+): Int64 = (\d+)", src)
    require(len(fields) == 7, "callback fields")
    ptrs = [z.BitVec(name, 64) for name, _ in fields[:5]]
    flags = If(Or(*[p == 0 for p in ptrs]), 0, 15)  # initially reset
    prove("registration rejects partial set", [], (flags == 15) == And(*[p != 0 for p in ptrs]))
    i = z.Int("byte")
    offsets = [int(p) for _, p in fields]
    prove("callback offsets", [i >= 0, i < 56],
          z.Sum([If(And(i >= o, i < o+8), 1, 0) for o in offsets]) == 1)


def loader_hooks():
    hooks = sources["rt_loader_hooks"]
    registry = read("rt_loader/src/image_registry.cj")
    installed = [number(registry, c) for c in re.findall(r"rtLoaderHook\((LOADER_HOOK_\w+),", hooks)]
    n = number(registry, "LOADER_HOOK_COUNT")
    i = z.Int("hook")
    require(len(set(installed)) == len(installed), "duplicate loader hook")
    prove("loader hook partition", [0 <= i, i < n],
          Or(*[i == k for k in installed]) == (i != number(registry, "LOADER_HOOK_UNREGISTER_ROOTS")))
    prove("loader uninstall covers installed", [Or(*[i == k for k in installed])], And(0 <= i, i < n))
    tls, thread, tid = BitVecs("tls thread tid", 64)
    logical = If(And(tls != 0, thread != 0), thread, tid)
    prove("thread identity fallback", [tid != 0], And(logical != 0, Implies(tls == 0, logical == tid)))


def signal():
    f, q, old = BitVecs("flags requests pending", 32)
    preempt = z.Bool("preempt")
    action = If(f & 2 != 0, 1, If(preempt, 2, If(f & 4 != 0, 3, 0)))
    prove("mutator priority", [], And((action == 1) == (f & 2 != 0),
          (action == 2) == And(f & 2 == 0, preempt),
          (action == 3) == And(f & 6 == 4, Not(preempt))))
    prove("mutator bit isolation", [], And((f | q) & ~q == f & ~q, (f & ~q) & q == 0))
    eligible = And(old != 0, ULT(old, 2**31))
    prove("pending CAS decrement", [eligible], And(ULT(old-1, old), ULT(old-1, 2**31)))
    witness("HighBitPending", [old == 2**31-1, UGE(old+1, 2**31), old+1 != 0])


def snapshots():
    i, n, count, k = Ints("read written count field")
    keep = z.Bool("hasDescriptor")
    prove("stable PC compaction step", [0 <= n, n <= i, i < count, count <= U64//8],
          And(n+If(keep,1,0) <= i+1, n*8+8 <= count*8, n*8+8 <= (i+1)*8))
    for key in ["SNAPSHOT_SIZE", "TRACE_DATA_SIZE"]:
        stride = number(sources["rt_snapshot"], key)
        prove(key + " fields", [0 <= i, i < count, k >= 0, k < 4],
              i*stride+k*8+8 <= count*stride, i*stride+k*8+8 <= count*(stride-8))
    require(number(sources["rt_snapshot"], "SNAPSHOTS_ROOT") != number(sources["rt_snapshot"], "TRACE_ROOT"),
            "snapshot root alias")


def scheduler():
    s, y, limit, budget = BitVecs("spins yields spinLimit yieldLimit", 32)
    spin = ULT(s, limit)
    give = And(Not(spin), ULT(y, budget))
    s1, y1 = If(spin, s+1, s), If(give, y+1, y)
    prove("spin yield budget", [ULE(s, limit), ULE(y, budget)],
          And(ULE(s1, limit), ULE(y1, budget), UGE(s1, s), UGE(y1, y),
              Implies(And(s == s1, y == y1), And(s == limit, y == budget))))
    order = z.Int("order")
    bits = If(Or(order == 1, order == 2), 1, If(order == 3, 2, If(order >= 4, 7, 0)))
    prove("fence strength", [0 <= order, order <= 5],
          And(Implies(Or(order == 1, order == 2, order >= 4), bits % 2 == 1),
              Implies(order >= 3, (bits/2) % 2 == 1), Implies(order == 5, bits == 7)))


def demangler():
    v, digit, i, length, n = Ints("value digit cursor length nameBytes")
    limit = 2**63-1
    step = If(v > limit//10, limit, v*10+digit)
    capped = If(step > limit, limit, step)
    prove("decimal saturation", [v >= 0, v <= limit, digit >= 0, digit < 10],
          And(step <= U64, capped == If(v*10+digit > limit, limit, v*10+digit)))
    prove("nonempty name advance", [0 <= i, i <= length, length <= 0x3fffffff, n > 0, n <= length-i],
          And(i+n > i, i+n <= length, i+n <= U32), i+n+1 <= length)
    witness("LengthNarrowing", [v == 4294967297, v % (U32+1) == 1, v > 1])


def stack():
    i, n, base, end, cursor = Ints("index count base end cursor")
    for stride in (72, 8):
        slot = base + stride*i
        prove(f"recorded frame stride {stride}", [0 < base, 0 <= i, i <= n, end == base+n*stride, end <= U64],
              And((slot == end) == (i == n), Implies(slot != end, slot+stride <= end)))
    for name in ("LITE_BYTES", "STE_BYTES"):
        stride = number(sources["stack_stream"], name)
        prove(name + " iteration", [0 < base, base <= cursor, cursor <= end, end <= U64,
              (cursor-base) % stride == 0, end-cursor >= stride],
              And(cursor+stride <= end, (cursor+stride-base) % stride == 0, end-cursor-stride < end-cursor))
    addr, delta = BitVecs("addr delta", 64)
    recorded, done = z.Bools("recorded done")
    new = If(And(Not(done), recorded, addr != 0), addr+delta, addr)
    prove("recorded map rebase", [], And(Implies(Or(done, Not(recorded), addr == 0), new == addr),
          Implies(And(Not(done), recorded, addr != 0), new-delta == addr)))


def selection():
    mask, worker = BitVecs("mask worker", 64)
    prove("stripe fast path", [], ULE(worker & mask, mask))
    i, m, spill, w = Ints("stripe mask spill worker")
    prove("stripe loop step", [i >= 0, i < m, m <= U64], And(i+1 <= m, m-i-1 < m-i))
    # On spillover workers, scaled/remaining is the loop's exit index.
    prove("stripe spill distribution", [spill > 0, spill <= m, w >= 0, w < spill, m < 2**32],
          And(w*(m+1) < spill*(m+1), w*(m+1) <= U64))
    a, live, used, dest, rows = Ints("age live usable to rows")
    src = sources["z_cycle_live"]
    first, second = [number(src, "ZSEL_CTX_" + k) for k in ("RELOCATE", "SELECTED")]
    prove("age counters disjoint", [0 <= a, a <= number(read("rt_zgc/src/z_page.cj"), "Z_PAGE_AGE_OLD")], first+8*a+8 <= second, first+8*a+16 <= second)
    prove("destination page rounding", [used > 0, live >= 0, dest >= 0, dest*used >= live,
          Or(dest == 0, (dest-1)*used < live)], And(dest*used-live >= 0, dest*used-live < used))


def objects():
    base, n, stride, i, k = Ints("object count stride index slot")
    size = ((16+n*stride+7)/8)*8
    addr = base+16+i*stride+k
    prove("array interior slots", [base > 0, stride >= 8, n >= 1, base+size <= U64,
          0 <= i, i < n, k >= 0, k+8 <= stride],
          And(addr >= base+16, addr+8 <= base+size, addr+8 <= base+16+(i+1)*stride))
    unit = z.Int("unit")
    ordinary = ((8+unit+7)/8)*8
    prove("object size rounding", [unit >= 0, unit <= U32],
          And(ordinary >= 8+unit, ordinary < 16+unit, ordinary%8 == 0, ordinary <= U64))


def dynamic_library():
    rc = z.BitVec("rc", 32)
    ok = z.Bool("windowsSuccess")
    windows = If(ok, z.BitVecVal(0,32), z.BitVecVal(-1,32))
    bridge = z.SignExt(32, rc)
    prove("close result preserved", [], And(z.Extract(31,0,bridge) == rc, (bridge == 0) == (rc == 0)))
    prove("Windows close normalization", [rc == windows], And((bridge == 0) == ok, Implies(Not(ok), bridge == U64)))


def constants(src):
    return {k: int(v) for k, v in re.findall(r"const (\w+): UInt(?:32|64) = (\d+)u(?:32|64)", src)}


def sharding():
    src = sources["iouring_shard"]
    c = constants(src)
    header, stride, limit = (c[k] for k in ("GRP_HEADER_BYTES", "URING_SHARD_STRIDE", "URING_SHARD_MAX"))
    require("if (shardIdx >= count) { return 0u64 }" in src and "UInt64(shardIdx) * URING_SHARD_STRIDE" in src,
            "shard pointer")
    require(max(v for k, v in c.items() if k.startswith("SHD_OFF_")) + 8 <= stride, "shard record size")
    proc, count, i, j = Ints("processor count i j")
    at = lambda k: header + k * stride
    prove("processor maps to a live shard", [count > 0, count <= limit, proc >= 0, proc <= U32],
          And(proc % count >= 0, at(proc % count) + stride <= at(count)))
    prove("shard records are disjoint", [i >= 0, i < j, j < count, count <= limit], at(i) + stride <= at(j))


def lockdep():
    c = constants(sources["sync_lockdep"])
    locks = c["LD_MAX_LOCKS"]
    # name, element bytes, element count, in memory order
    fields = [("NODES", 8, locks), ("ADJ", c["LD_ROW_BYTES"], locks), ("THREADS", c["LD_THR_STRIDE"], c["LD_MAX_THREADS"]),
              ("VISITED", c["LD_ROW_BYTES"], 1), ("HELD_MASK", c["LD_ROW_BYTES"], 1), ("QUEUE", 4, locks)]
    ends = [c["LD_OFF_" + k] + size * n for k, size, n in fields]
    starts = [c["LD_OFF_" + k] for k, _, _ in fields[1:]] + [c["LD_STATE_BYTES"]]
    require(all(e <= s for e, s in zip(ends, starts)), "lockdep state overlap")
    bit = z.BitVec("lock_id", 64)
    prove("adjacency bit round trip", [ULT(bit, locks)],
          And(ULT(z.LShR(bit, 6), c["LD_ROW_WORDS"]), z.LShR(bit, 6) * 64 + (bit & 63) == bit))


def iouring():
    src = sources["iouring_linux"]
    layouts = {}
    for name, body in re.findall(r"public struct (\w+) \{(.*?)\n\}", src, re.S):
        off, offsets = 0, {}
        for field, ty, nested in re.findall(r"public var (\w+)(?:: (U?Int\d+)| = (\w+)\(\))", body):
            width = int(ty.split("Int")[1])//8 if ty else layouts[nested][0]
            align = min(width, 8)
            off = (off+align-1)//align*align
            offsets[field] = off
            off += width
        layouts[name] = ((off+7)//8*8, offsets)
    expected = {"IoSqringOffsets":40, "IoCqringOffsets":40, "IoUringParams":120, "IoUringSqe":64,
                "IoUringCqe":16, "IoUringBufReg":40, "IoUringGeteventsArg":24, "IoUringIovec":16}
    require({k:v[0] for k,v in layouts.items()} == expected, "io_uring C layout")
    require(layouts["IoUringParams"][1]["sqOff"] == 40 and layouts["IoUringParams"][1]["cqOff"] == 80
            and layouts["IoUringSqe"][1]["bufGroup"] == 40 and layouts["IoUringCqe"][1]["flags"] == 12, "ring offsets")
    bid, flags = BitVecs("id flags", 32)
    shift = number(src, "IORING_CQE_BUFFER_SHIFT")
    packed = (bid << shift) | flags
    prove("CQE id flag separation", [ULT(bid,65536), ULT(flags,65536)],
          And(z.LShR(packed,16) == bid, packed & 65535 == flags), z.LShR(packed,15) == bid)
    submit = z.BitVec("submit", 32)
    prove("enter argument unsigned widening", [], z.ZeroExt(32, submit) >= 0, z.SignExt(32, submit) >= 0)


def wasm_start():
    src = sources["wasm_start"]
    consumer = read("rt_wasm/wasm_eh_reactor_jspi.cj")
    words = [int(w,0) for w in re.findall(r"^\s*\.int32 (0x[\da-fA-F]+|\d+)$", src, re.M)]
    tables = re.findall(r"^\s*bounds (\w+)$", src, re.M)
    require(words == [number(consumer,"CJW_CFILE_MAGIC"),number(consumer,"CJW_CFILE_VERSION"),0,
                      number(consumer,"CJW_CFILE_HDR_BYTES"),0] and len(tables) == number(consumer,"CJW_CFILE_MAX")
            and f".size __CJMetadataStart, {words[3]}" in src, "Wasm header mismatch")
    for key, table in zip(("GLOBAL_INIT","GCROOTS","INNER_EXT","OUTER_EXT","STATIC_GI"),
                          ("globalinitfunc","gcroots","innerty_eds","outerty_eds","static_generic_ti")):
        require(tables[number(consumer,"CJW_TBL_"+key)] == table, "metadata index " + key)
    i, hdr, limit = Ints("table hdr limit")
    slot = hdr+4*len(words)+8*i
    prove("linked metadata pairs", [0 <= i, i < len(tables), hdr > 0, hdr%4 == 0, hdr+words[3] <= limit,
          limit <= U32+1], And(slot%4 == 0, slot+8 <= hdr+words[3], slot+7 <= U32), slot+12 <= hdr+words[3])


def wasm_runtime():
    old, desired, expected = BitVecs("old desired expected",32)
    success = old == expected
    post = If(success,desired,old)
    prove("Wasm reference CAS", [], And(Implies(Not(success),post == old),
          Implies(post != old, And(old == expected, post == desired))))
    count, width, size, dst, src, kb = Ints("count width size dstLen srcLen kb")
    # count <= floor((MAX-header)/width) iff product <= MAX-header for positive width.
    payload = 8+count*width
    prove("raw array payload copy", [0 <= count, count < 2**63, 0 <= width, width <= U32,
          count*width <= U32-16, 0 < size, size <= payload],
          And(8+size <= 16+count*width, 8+size <= U32))
    copied = If(src < dst, src, dst)
    prove("minimum copy", [src >= 0, dst >= 0], And(copied <= src, copied <= dst, Or(copied == dst, copied == src)),
          And(src <= dst, src >= 0))
    saturated = If(kb > U32//1024, U32, kb*1024)
    prove("GC threshold saturates", [kb > 0, kb <= U64],
          And(saturated > 0, saturated <= U32, (saturated == U32) == (kb*1024 > U32)))
    a = z.BitVec("array", 32)
    witness("WasmNullRaw", [a == 0, If(UGT(a, U32-16), 0, a+16) == 16])


def wasm_types():
    n = number(sources["wasm_typeinfo"], "CJW_INST_BUCKETS")
    h = z.BitVec("hash",32)
    prove("Wasm bucket mask", [], And(ULT(h & (n-1), n), h & (n-1) == z.URem(h,n)))
    old, count, cap = Ints("head count capacity")
    prove("Wasm insert 1-based chain", [old >= 0, old <= count, count < cap, cap <= U32],
          And(old < count+1, count+1 <= cap, Implies(old != 0, old-1 < count)), old < count)
    a, f = BitVecs("argc fieldCount",32)
    prove("Wasm arity narrowing", [ULE(a,255), ULE(f,65535)],
          And(z.ZeroExt(24,z.Extract(7,0,a)) == a, z.ZeroExt(16,z.Extract(15,0,f)) == f))
