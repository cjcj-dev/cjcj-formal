"""ZGC barrier and allocator models."""
from common import *

KIND = dict(CLASS=-128, INTERFACE=-127, RAWARRAY=-126, FUNC=-125, TEMP_ENUM=-124, WEAKREF_CLASS=-123,
            FOREIGN_PROXY=-122, EXPORTED_REF=-121, FINALREF_CLASS=-120, NOTHING=0, UNIT=1, BOOL=2, RUNE=3,
            UINT8=4, UINT16=5, UINT32=6, UINT64=7, UINT_NATIVE=8, INT8=9, INT16=10, INT32=11, INT64=12,
            INT_NATIVE=13, FLOAT16=14, FLOAT32=15, FLOAT64=16, CSTRING=17, CPOINTER=18, CFUNC=19, VARRAY=20,
            TUPLE=21, STRUCT=22, ENUM=23)
CODE = {"zMccNewObjArray": 1, "zMccNewArray8": 2, "zMccNewArray16": 3, "zMccNewArray32": 4, "zMccNewArray64": 5,
        "zMccNewArray": 6}
WIDTH = {2: "BOOL UINT8 INT8", 3: "UINT16 INT16 FLOAT16", 4: "RUNE UINT32 INT32 FLOAT32",
         5: "UINT64 INT64 UINT_NATIVE INT_NATIVE FLOAT64 CSTRING CPOINTER CFUNC",
         6: "NOTHING UNIT VARRAY TUPLE STRUCT ENUM"}


def new_array(mut):
    chain = [(re.findall(r"kind == TYPE_KIND_(\w+)", c), f) for c, f in
             re.findall(r"if \((kind == TYPE_KIND_.*?)\) \{\s*return (\w+)\(", BODY["A30_NewArrayGeneric"], re.S)]
    k, e = B("kind", 8), V(0, 8)
    for names, f in reversed(chain):
        c, names = CODE[f], list(names)
        if mut == "weakref_omitted":
            names = [n for n in names if n != "WEAKREF_CLASS"]
        if mut == "float16_as_32" and c == 3:
            names.remove("FLOAT16")
        if mut == "float16_as_32" and c == 4:
            names.append("FLOAT16")
        e = If(Or([k == KIND[n] for n in names]), V(c, 8), e)
    spec = If(And(k < 0, k <= -120), V(1, 8), V(0, 8))
    for c, ns in WIDTH.items():
        spec = If(Or([k == KIND[n] for n in ns.split()]), V(c, 8), spec)
    return [e != spec]


def copy_struct(mut):
    d, n = Ints("d n")
    m0 = Array("mem", IntSort(), IntSort())
    s, mf, mb = 10, m0, m0
    nb = n + 1 if mut == "last_element_overrun" else n
    for i in range(5):
        mf = If(i < n, Store(mf, s + d + i, mf[s + i]), mf)
    for i in reversed(range(5)):
        mb = If(i < nb, Store(mb, s + d + i, mb[s + i]), mb)
    back = And(d > 0, d < n) if mut != "always_forward" else BoolVal(False)
    res = If(back, mb, mf)
    hasref, stride0, tib0, comp0, lay0 = Bools("hasRefs stride0 gctib0 comp0 layout0")
    raw = Or(lay0, comp0, hasref if mut == "raw_for_ref_component" else Not(hasref), stride0, tib0)
    bad_copy = Or([And(i < n, res[s + d + i] != m0[s + i]) for i in range(4)] + [res[s + d + n] != m0[s + d + n]])
    bad_bar = And(raw, hasref, Not(Or(lay0, comp0, stride0, tib0)))
    return [n >= 1, n <= 4, d >= -4, d <= 4, d != 0, Or(And(bad_copy, Not(raw)), bad_bar)]


def copy_generic(mut):
    ds, ss = B("dstSize"), B("srcSize")
    comp0, isref, refs = Bools("comp0 isRef hasRefs")
    mn = If(ULT(ss, ds), ss, ds)
    rawlen = ss if mut == "raw_unclamped" else mn
    n = If(Or(ds == 0, ss == 0), V(0),
           If(comp0, rawlen, If(isref, mn, If(refs, If(UGT(ss, ds), V(0), ss), rawlen))))
    barrier = And(Not(comp0), isref if mut == "struct_refs_raw" else Or(isref, refs))
    return [Or(UGT(n, ds), UGT(n, ss), And(ULE(ss, ds), ds != 0, n != ss),
               And(Not(comp0), Or(isref, refs), n != 0, Not(barrier)))]


def small_fast(mut):
    dst, src, n = B("dst"), B("src"), B("len")
    m = Array("mem", BitVecSort(64), BitVecSort(64))
    al8 = (dst | src) & 7 == 0
    sel = Or(And(al8, Or(n == 8, n == 16)), And(n == 4, (dst | src) & 3 == 0), n == 1)
    a, b = UGE(dst - src, n), UGE(src - dst, n)
    raw = And(Not(sel), Or(a, b) if mut == "or_instead_of_and" else And(a, b))
    overlap = And(ULT(dst, src + n), ULT(src, dst + n))
    if mut == "store_before_second_load":
        t = Store(m, dst, m[src])
        r = Store(t, dst + 8, t[src + 8])
    else:
        r = Store(Store(m, dst, m[src]), dst + 8, m[src + 8])
    bad16 = And(al8, n == 16, Or(r[dst] != m[src], r[dst + 8] != m[src + 8]))
    lim = V(1 << 47)
    return [ULT(dst, lim), ULT(src, lim), ULT(n, lim), n != 0, Or(And(raw, overlap), bad16)]


def local_struct(x, mut):
    w, bits, d = x
    mem = {i: i for i in range(-12, 24)}
    old, barr = dict(mem), []

    def raw(o, n):
        t = [mem[o + i] for i in range(n)]
        for i in range(n):
            mem[d + o + i] = t[i]
            if bits >> (o + i) & 1:
                barr.append(-1)

    def ref(o):
        mem[d + o] = mem[o]
        barr.append(o)
    slots = [i for i in range(w) if bits >> i & 1]
    if 0 < d < w and mut != "always_forward":
        cur = w
        for o in reversed(slots):
            if o + 1 < cur:
                raw(o + 1, cur - o - 1)
            ref(o)
            cur = o
        if cur > 0:
            raw(0, cur)
    else:
        cur = 0
        for o in slots:
            if o > cur:
                raw(cur, o - cur)
            ref(o)
            cur = o if mut == "cursor_not_advanced" else o + 1
        if cur < w and mut != "tail_dropped":
            raw(cur, w - cur)
    if any(mem[d + i] != old[i] for i in range(w)):
        return "words differ from memmove"
    if sorted(barr) != slots:
        return "reference words not each written once through the barrier"


def cas(ch, mut):
    slot, color, marked, wrote = ["X", 0], 0, set(), False

    def env():
        nonlocal wrote
        c = ch(3)
        if c == 1:
            slot[1] = 1 - slot[1]
        if c == 2 and not wrote:
            wrote = True
            marked.add(slot[0])
            slot[:] = ["Y", color]
    for _ in range(3):
        cfg = color
        cur = tuple(slot)
        if cur[0] != "X":
            return None
        env()
        if ch(2):
            color ^= 1
        if mut != "no_prestore_mark":
            marked.add(slot[0])
        fresh = cfg if mut == "stale_color" else color
        env()
        if tuple(slot) == cur:
            if cur[0] not in marked:
                return "overwritten value not marked"
            return "stored color is stale" if fresh != color else None
        if mut == "no_retry":
            return "failure reported while slot still holds the expected object" if slot[0] == "X" else None
    raise Cut


def swap(ch, mut, flip=False):
    slot, color, marked = ["X", 0], 0, {"X"}
    cfg = color
    if flip and ch(2):
        color ^= 1

    def env():
        if ch(2):
            slot[:] = ["Y", color]
    env()
    prev = tuple(slot)
    if mut == "load_then_store":
        env()
    over = tuple(slot)
    slot[:] = ["N", cfg]
    if mut != "no_post_mark":
        marked.add(prev[0])
    if over != prev:
        return "returned %s but overwrote %s" % (prev[0], over[0])
    if prev[0] not in marked:
        return "exchanged-out value %s not marked" % prev[0]
    if cfg != color:
        return "stored color is stale"


def mark(ch, mut):
    phase, alloc, refs = ch(2), ch(2), ch(2)
    bit = live = push = 0
    pc = [0, 0]
    while min(pc) < 9:
        alive = [i for i in (0, 1) if pc[i] < 9]
        t = alive[ch(len(alive))]
        if pc[t] == 0:
            pc[t] = 1 if (phase or mut == "no_phase_guard") and not alloc else 9
        elif pc[t] == 1:
            pc[t] = 9 if bit else 2
        elif pc[t] == 2:
            won, bit = not bit, 1
            pc[t] = 3 if won or mut == "ignore_set_result" else 9
        else:
            live += 1
            push += 1 if refs or mut == "push_leaf" else 0
            pc[t] = 9
    want = 1 if phase and not alloc else 0
    if live != want:
        return "live count %d, expected %d" % (live, want)
    if push != (want and refs):
        return "stack entries %d, expected %d" % (push, want and refs)


def roots(mut):
    head, tail = B("head", 8), B("tail", 8)
    idx, cnt = head, V(0, 8)
    mask = 8 if mut == "mask_is_capacity" else 7
    for _ in range(8):
        go = ULT(idx, tail) if mut == "idx_less_than_tail" else idx != tail
        cnt = If(go, cnt + 1, cnt)
        idx = If(go, (idx + 1) & mask, idx)
    return [ULT(head, 8), ULT(tail, 8), Or(cnt != ((tail - head) & 7), idx != tail)]


def enum_tuple(mut):
    start, ln, count, i = B("start"), B("len"), B("count"), B("i")
    fn, inst = B("fieldNum"), B("instSize", 32)
    rej = UGT(start + ln, count) if mut == "sum_check_wraps" else Or(UGT(start, count), UGT(ln, count - start))
    total = (ZeroExt(32, inst) + 15) & ~V(7)
    big = BoolVal(False) if mut == "no_total_size_check" else UGT(total, V(0xFFFFFFFF))
    limit = ln if mut == "limit_ignores_fieldnum" else If(ULT(fn, ln), fn, ln)
    return [ULT(count, V(1 << 40)), ULE(fn, V(0xFFFF)), Not(rej), Not(big),
            Or(And(ULT(i, limit), Or(UGE(start + i, count), UGE(i, fn))),
               ULT(ZeroExt(32, Extract(31, 0, total)), ZeroExt(32, inst) + 8))]


def try_fixed(x, mut):
    w, tib, d = x
    if tib >> w or (0 <= d < w and mut != "no_forward_overlap_guard"):
        return None                      # bitmap outside the value, or the fast path declines
    mem = {i: i for i in range(-9, 14)}
    if tib == 2 and w >= 2:
        v = mem[1]
        mem[d] = mem[0]
        mem[d + 1] = v
        barr = {1}
    elif tib == 1:
        mem[d] = mem[0]
        barr = {0}
        if w >= 2:
            mem[d + 1] = mem[1]
    elif tib == 3 and w == 2:
        mem[d], mem[d + 1] = mem[0], mem[1]
        barr = {0, 1}
    elif mut == "unknown_bitmap_raw":
        for i in range(w):
            mem[d + i] = mem[i]
        barr = set()
    else:
        return None
    if w == 3 and mut != "third_word_dropped":
        mem[d + 2] = mem[2]
    if any(mem[d + i] != i for i in range(w)):
        return "words differ from memmove"
    if barr != {i for i in range(w) if tib >> i & 1}:
        return "reference word copied without barrier"


def run():
    z3case("A30_NewArrayGeneric", new_array, ["weakref_omitted", "float16_as_32"],
           "source-parsed dispatch equals the independent element-width table for all 256 kinds")
    z3case("A30_ArrayCopyStruct", copy_struct, ["always_forward", "last_element_overrun", "raw_for_ref_component"],
           "element loops equal memmove for 1..4 whole elements at every overlap; elements with a bitmap never go raw")
    z3case("A30_ArrayCopyGeneric", copy_generic, ["raw_unclamped", "struct_refs_raw"],
           "copied length stays in both views, is complete when srcSize<=dstSize, reference components use barriers")
    z3case("A30_CopySmallFast", small_fast, ["or_instead_of_and", "store_before_second_load"],
           "memcpy is chosen only for disjoint ranges; the 16-byte path equals memmove for every overlap")
    enumcase("A30_CopyMaybeLocalStruct",
             each(lambda: ((w, b, d) for w in range(1, 7) for b in range(1 << w) for d in range(-7, 8) if d), local_struct),
             ["always_forward", "cursor_not_advanced", "tail_dropped"],
             "all 1..6-word layouts, bitmaps and word overlaps equal memmove with one barrier per reference word")
    enumcase("A30_AtomicCompareSwap", runs(cas), ["no_retry", "stale_color", "no_prestore_mark"],
             "recoloring races retry, success marks the overwritten value and stores the current color (3 iterations)")
    enumcase("A30_AtomicSwap", runs(swap), ["load_then_store", "no_post_mark"],
             "exchange returns the overwritten value and marks it (assumes no color flip between 1292 and 1306)")
    enumcase("A30_MarkObject", runs(mark), ["ignore_set_result", "no_phase_guard", "push_leaf"],
             "two racing markers account the object once and push it only when it has references")
    z3case("A30_VisitRuntimeRoots", roots, ["idx_less_than_tail", "mask_is_capacity"],
           "pending ring (capacity 8) visits exactly tail-head entries for every head and tail")
    z3case("A30_NewAndInitEnumTuple", enum_tuple, ["sum_check_wraps", "no_total_size_check", "limit_ignores_fieldnum"],
           "argument slots and field tables stay in range and the 32-bit allocation size is not truncated")
    enumcase("A30_TryCopyFixed", each(lambda: itertools.product((1, 2, 3), range(1, 8), range(-4, 5)), try_fixed),
             ["no_forward_overlap_guard", "unknown_bitmap_raw", "third_word_dropped"],
             "every accepted 8/16/24-byte shape equals memmove with barriers on all reference words")
    v, _ = runs(lambda ch, m: swap(ch, m, flip=True))(None)
    out(v is not None, "F9 reproduction: %s (needs a color flip inside the slow path)" % v)
