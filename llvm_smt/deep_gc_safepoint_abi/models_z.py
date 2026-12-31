"""ZGC colour-mask / barrier fast-path vs slow-path and store-barrier-buffer theorems."""
from engine import *
MODELS = []
def M(id, srcs, thm, mut, say): MODELS.append((id, srcs, thm, mut, say))
A, O, N, Im = z3.And, z3.Or, z3.Not, z3.Implies
class Cls:
    """Static-member view of a wrapper type: constructors build an Obj, other members run the real source."""
    def __init__(s, r, n, f): s.r, s.n, s.f = r, n, f
    def __call__(s, *a): return Obj(s.n, **{k: v for k, v in zip(s.f, a)})
    def make(s, v): return Obj(s.n, **{s.f[0]: v})
    def nullAddr(s): return s.make(val(0))
    def __getattr__(s, n): return lambda *a: s.r.call(s.n + "." + n, *a)
STF = "remappedYoungMask remappedOldMask remapped markedYoung markedOld finalizable remembered loadGoodMask loadBadMask markGoodMask markBadMask storeGoodMask storeBadMask heapRangeCount range0Start range0End offsetBits offsetMax offsetMask heapBaseShift heapBase".split()
def zhost(r):
    for n in ("ZPointer", "ZAddress", "ZOffset", "ZAddressUnsafe"): r.host[n] = Cls(r, n, ["raw"])
    r.host["CPointer"] = lambda t, *a: None
def cs(r, n): return r.const("Z_POINTER_" + n).z
def phase(r, st):
    """Reachable colour-state invariant: one-hot phases, paired old/finalizable epoch."""
    c = lambda n: cs(r, n)
    return A(O(st.remappedYoungMask.z == c("REMAPPED_10") | c("REMAPPED_00"), st.remappedYoungMask.z == c("REMAPPED_01") | c("REMAPPED_11")),
             O(st.remappedOldMask.z == c("REMAPPED_01") | c("REMAPPED_00"), st.remappedOldMask.z == c("REMAPPED_10") | c("REMAPPED_11")),
             O(st.markedYoung.z == c("MARKED_YOUNG_0"), st.markedYoung.z == c("MARKED_YOUNG_1")),
             O(A(st.markedOld.z == c("MARKED_OLD_0"), st.finalizable.z == c("FINALIZABLE_0")), A(st.markedOld.z == c("MARKED_OLD_1"), st.finalizable.z == c("FINALIZABLE_1"))),
             O(st.remembered.z == c("REMEMBERED_0"), st.remembered.z == c("REMEMBERED_1")))
def onehot(x): return A(x != 0, x & (x - 1) == 0)
def derived(r, st):
    lm, mm, sm = cs(r, "LOAD_METADATA_MASK"), cs(r, "MARK_METADATA_MASK"), cs(r, "STORE_METADATA_MASK")
    return A(onehot(st.remapped.z), st.loadGoodMask.z & ~lm == 0, st.loadBadMask.z == lm & ~st.loadGoodMask.z, st.loadGoodMask.z == z3.If(B(st.aarch64Complement), lm & ~st.remapped.z, st.remapped.z),
             st.markGoodMask.z == st.loadGoodMask.z | st.markedYoung.z | st.markedOld.z, st.markBadMask.z == mm & ~st.markGoodMask.z,
             st.storeGoodMask.z == st.markGoodMask.z | st.remembered.z, st.storeBadMask.z == sm & ~st.storeGoodMask.z)
def rawst(r):
    zhost(r); return Obj("ZColorState", aarch64Complement=z3.Bool("aarch64"), heapRangeStartPtr=None, heapRangeEndPtr=None, **{f: bv(f) for f in STF})
def state(r, x86=False):
    st = rawst(r); r.assume(phase(r, st))
    if x86: st.aarch64Complement = False
    sh = z3.BitVec("offBits", 64); r.assume(A(z3.UGE(sh, 42), z3.ULE(sh, 44)))
    st.offsetBits = st.heapBaseShift = I(sh); st.offsetMax = I(z3.BitVecVal(1, 64) << sh); st.offsetMask = I(st.offsetMax.z - 1); st.heapBase = I(st.offsetMax.z)
    r.call("ZColorState.setGoodMasks", self=st); return st
def ptr(n="p"): return Obj("ZPointer", raw=bv(n))
S = lambda r, st, m, *a: r.call("ZColorState." + m, *a, self=st)
def addr(r, st):
    a = z3.BitVec("off", 64); r.assume(A(z3.ULT(a, st.offsetMax.z), a & 7 == 0)); return S(r, st, "offsetToAddress", Obj("ZOffset", raw=I(a)))
def Z(id, thm, fn, old, new, say): M("zgc_" + id, ("Z",), thm, ("Z", fn if fn.startswith(("Z_", "z", "ZPointer")) else "ZColorState." + fn, old, new), say)

def t_init(r):
    st = rawst(r); S(r, st, "initialize", bv("bits"), z3.Bool("mode")); b = z3.BitVec("bits", 64)
    return A(phase(r, st), derived(r, st), st.offsetMask.z == st.offsetMax.z - 1, onehot(st.heapBase.z), Im(z3.ULT(b, 64), st.heapBase.z == z3.BitVecVal(1, 64) << b))
Z("initialize_establishes_phase", t_init, "initialize", "Z_POINTER_REMAPPED_01 | Z_POINTER_REMAPPED_00", "Z_POINTER_REMAPPED_01", "initial colour state satisfies one-hot phase + derived masks")
FL = {"flipYoungMarkStart": ("Z_POINTER_REMEMBERED_MASK", "Z_POINTER_REMEMBERED_0"), "flipYoungRelocateStart": ("Z_POINTER_REMAPPED_MASK", "Z_POINTER_REMAPPED_00"),
      "flipOldMarkStart": ("Z_POINTER_FINALIZABLE_MASK", "Z_POINTER_FINALIZABLE_0"), "flipOldRelocateStart": ("Z_POINTER_REMAPPED_MASK", "Z_POINTER_REMAPPED_01")}
for f, (o, n) in FL.items():
    def t1(r, f=f): st = state(r); S(r, st, f); return A(phase(r, st), derived(r, st))
    def t2(r, f=f):
        st = state(r); k = STF[:13]; b = [getattr(st, x).z for x in k]; S(r, st, f); S(r, st, f); return A(*[getattr(st, x).z == y for x, y in zip(k, b)])
    Z(f + "_preserves_phase", t1, f, o, n, f + " preserves phase and derived masks")
    Z(f + "_involutive", t2, f, "^ " + o, "| " + o, f + " twice restores every mask")
def flipbad(f, still):
    def t(r):
        st = state(r); p = ptr(); r.assume(onehot(p.raw.z & cs(r, "MARKED_YOUNG_MASK"))); r.assume(onehot(p.raw.z & cs(r, "MARKED_OLD_MASK"))); r.assume(p.raw.z & cs(r, "REMAPPED_MASK") == st.loadGoodMask.z); r.assume(S(r, st, "isStoreGood", p)); S(r, st, f)
        return A(B(S(r, st, "isStoreBad", p)), B(S(r, st, "isLoadGood", p)) == still)
    return t
for f, still, say in (("flipYoungMarkStart", True, "after young mark start old colours take the store slow path but stay load-good"), ("flipOldMarkStart", True, "after old mark start old colours take the store slow path but stay load-good"),
                      ("flipYoungRelocateStart", False, "after young relocate start stale colours take the load slow path"), ("flipOldRelocateStart", False, "after old relocate start stale colours take the load slow path")):
    Z(f + "_routes_stale_to_slow", flipbad(f, still), f, "setGoodMasks()", "", say)
def live(slow, fn, *masks):
    def t(r): st = state(r); p = ptr(); return (r.call(fn, p.raw, *[getattr(st, m) for m in masks]).z == 1) == B(slow(r, st, p))
    return t
P = lambda m: (lambda r, st, p: B(S(r, st, m, p)))
Z("live_load_fast_eq_slow", live(P("isLoadGoodOrNull"), "zBarrierLiveIsLoadGoodOrNull", "loadBadMask"), "zBarrierLiveIsLoadGoodOrNull", "== 0u64", "!= 0u64", "compiled load fast-path test == isLoadGoodOrNull")
Z("live_mark_fast_eq_slow", live(P("isMarkGood"), "zBarrierLiveIsMarkGood", "markBadMask"), "zBarrierLiveIsMarkGood", "raw != 0u64 && ", "", "live mark fast-path test == isMarkGood")
Z("live_store_fast_eq_slow", live(P("isStoreGood"), "zBarrierLiveIsStoreGood", "storeBadMask"), "zBarrierLiveIsStoreGood", "raw != 0u64 && ", "", "live store fast-path test == isStoreGood")
Z("live_mark_young_eq_state", live(lambda r, st, p: A(P("isLoadGood")(r, st, p), P("isMarkedYoung")(r, st, p)), "zBarrierLiveIsMarkYoungGood", "loadBadMask", "markedYoung"), "zBarrierLiveIsMarkYoungGood", "(raw & loadBadMask) == 0u64 && ", "", "live mark-young test == load-good and marked-young")
def t_fin(r):
    st = state(r); p = ptr(); return (r.call("zBarrierLiveIsFinalizableGood", p.raw, st.loadBadMask, I(st.markedOld.z | st.finalizable.z)).z == 1) == A(P("isLoadGood")(r, st, p), P("isMarkedAnyOld")(r, st, p))
Z("live_finalizable_eq_state", t_fin, "zBarrierLiveIsFinalizableGood", "(raw & loadBadMask) == 0u64 && ", "", "live finalizable test == load-good and marked-any-old")
for fp, m, o, lf, mk in (("zBarrierIsLoadGoodOrNullFastPath", "isLoadGoodOrNull", "isLoadGood", "zBarrierLiveIsLoadGoodOrNull", "loadBadMask"), ("zBarrierIsMarkGoodFastPath", "isMarkGood", "isMarkGoodOrNull", "zBarrierLiveIsMarkGood", "markBadMask")):
    def t(r, fp=fp, lf=lf, mk=mk): st = state(r); p = ptr(); return B(r.call(fp, p, st)) == (r.call(lf, p.raw, getattr(st, mk)).z == 1)
    Z(fp[8:] + "_matches_live", t, fp, "cfg." + m + "(", "cfg." + o + "(", "structural and live fast-path decisions agree")
def prop(f): return lambda r: (lambda st: f(r, st, ptr()))(state(r))
for a, b, o, n in (("isStoreGood", "isMarkGood", "!isStoreBad(ptr)", "isStoreBad(ptr)"), ("isMarkGood", "isLoadGood", "!isMarkBad(ptr)", "isMarkBad(ptr)"), ("isStoreGoodOrNull", "isMarkGoodOrNull", "!isStoreBad", "isStoreBad"), ("isMarkGoodOrNull", "isLoadGoodOrNull", "!isMarkBad", "isMarkBad")):
    Z(f"{a}_implies_{b}", prop(lambda r, st, p, a=a, b=b: Im(P(a)(r, st, p), P(b)(r, st, p))), a, o, n, f"{a} is at least as strong as {b}")
for k in ("Load", "Mark", "Store"):
    Z(f"{k.lower()}_good_bad_partition", prop(lambda r, st, p, k=k: A(P(f"is{k}Good")(r, st, p) == A(N(P(f"is{k}Bad")(r, st, p)), p.raw.z != 0), P(f"is{k}GoodOrNull")(r, st, p) == N(P(f"is{k}Bad")(r, st, p)))), f"is{k}Good", "&&", "||", f"{k}-good/bad/null partition every word")
Z("store_good_has_all_epochs", prop(lambda r, st, p: Im(A(P("isStoreGood")(r, st, p), p.raw.z & cs(r, "MARKED_YOUNG_MASK") != 0, p.raw.z & cs(r, "MARKED_OLD_MASK") != 0),
    A(P("isMarkedYoung")(r, st, p), P("isMarkedOld")(r, st, p), P("isLoadGood")(r, st, p)))), "isMarkedYoung", "!= 0u64", "== 0u64", "a coloured store-good word carries current young and old marks")
Z("remapped_iff_both_generations", prop(lambda r, st, p: Im(onehot(S(r, st, "remapBits", p.raw).z), P("isRemapped")(r, st, p) == A(P("isYoungLoadGood")(r, st, p), P("isOldLoadGood")(r, st, p)))), "isRemapped", "& remapped)", "& remappedYoungMask)", "isRemapped iff young- and old-load-good for one-hot remap colours")
def colored(r, st): a = addr(r, st); return a, S(r, st, "storeGood", a)
def t_sg(r): st = state(r); a, p = colored(r, st); return A(P("isStoreGood")(r, st, p), S(r, st, "uncolor", p).raw.z == a.raw.z)
Z("store_good_colour_roundtrip", t_sg, "storeGood", "storeGoodMask", "storeBadMask", "storeGood(addr) is store-good and uncolours to addr (slow path heals to fast path)")
def t_vp(r): st = state(r); a, p = colored(r, st); return P("isValidPointer")(r, st, p)
Z("store_good_is_valid_pointer", t_vp, "color", "| colorBits", "| (colorBits << 1u64)", "healed pointers satisfy isValidPointer on both remap encodings")
def t_ep(r): st = state(r); a, p = colored(r, st); return A(P("isRememberedExact")(r, st, p), P("isMarkedOld")(r, st, p), P("isMarkedYoung")(r, st, p), N(P("isMarkedFinalizable")(r, st, p)))
Z("store_good_epoch_bits", t_ep, "isRememberedExact", "== remembered", "!= remembered", "storeGood carries exactly the current remembered/old/young epochs, no finalizable")
def t_off(r): st = state(r); a = addr(r, st); return A(S(r, st, "addressToOffset", a).raw.z == z3.BitVec("off", 64), P("isValidAddress")(r, st, a))
Z("offset_address_roundtrip", t_off, "addressToOffset", "& offsetMask", "| offsetMask", "offset->address->offset identity and address validity")
def t_offu(r):
    st = state(r); a = addr(r, st); o = Obj("ZOffset", raw=bv("off")); u = S(r, st, "offsetToAddressUnsafe", o)
    return A(u.raw.z == a.raw.z, S(r, st, "addressUnsafeToOffset", u).raw.z == o.raw.z, S(r, st, "uncolorUnsafe", S(r, st, "colorUnsafe", u, st.storeGoodMask)).raw.z == a.raw.z)
Z("unsafe_address_view_agrees", t_offu, "uncolorUnsafe", "Z_POINTER_FIXED_ADDRESS_SHIFT", "Z_POINTER_REMAPPED_SHIFT", "safe and unsafe address views agree")
def t_va(r):
    st = state(r); a = Obj("ZAddress", raw=bv("a")); h = st.heapBase.z
    return P("isValidAddress")(r, st, a) == O(a.raw.z == 0, A(a.raw.z & 7 == 0, z3.UGE(a.raw.z, h), z3.ULT(a.raw.z, h + st.offsetMax.z)))
Z("valid_address_is_heap_window", t_va, "isValidAddress", "value >= (heapBase + offsetMax)", "false", "isValidAddress == null or 8-aligned inside [heapBase, heapBase+offsetMax)")
Z("uncolor_strips_low16", lambda r: (lambda st, p: S(r, st, "uncolorStoreGood", p).raw.z == z3.LShR(p.raw.z, 16))(state(r), ptr()), "Z_POINTER_FIXED_ADDRESS_SHIFT", "16u64", "15u64", "uncolour is a logical shift by exactly the 16 metadata bits")
def heal(fn, *ms):
    def t(r):
        st = state(r); a = addr(r, st); q = S(r, st, fn, a, ptr("prev"))
        return Im(z3.LShR(z3.BitVec("prev", 64), 16) != 0, A(S(r, st, "uncolor", q).raw.z == a.raw.z, *[P(m)(r, st, q) for m in ms]))
    return t
Z("mark_old_good_heals", heal("markOldGood", "isLoadGood", "isMarkedOld"), "markOldGood", "| markedOld", "", "markOldGood is load-good, old-marked, address preserving")
Z("mark_young_good_heals", heal("markYoungGood", "isLoadGood", "isMarkedYoung"), "markYoungGood", "| markedYoung", "", "markYoungGood is load-good, young-marked, address preserving")
def keep(fn, m):
    def t(r): st = state(r); a = addr(r, st); pv = ptr("prev"); r.assume(z3.LShR(pv.raw.z, 16) != 0); q = S(r, st, fn, a, pv); return pv.raw.z & cs(r, m) & ~q.raw.z == 0
    return t
Z("mark_old_keeps_young_bits", keep("markOldGood", "MARKED_YOUNG_MASK"), "markOldGood", "| youngMarked", "", "markOldGood never drops observed young mark bits")
Z("mark_young_keeps_old_bits", keep("markYoungGood", "MARKED_OLD_MASK"), "markYoungGood", "| oldMarked", "", "markYoungGood never drops observed old mark bits")
def t_cn(r): st = state(r); q = S(r, st, "colorNull"); return A(S(r, st, "uncolor", q).raw.z == 0, P("isMarkGood")(r, st, q), q.raw.z & cs(r, "REMEMBERED_MASK") == cs(r, "REMEMBERED_MASK"), P("isStoreBad")(r, st, q))
Z("color_null_mark_good_store_slow", t_cn, "colorNull", "| Z_POINTER_REMEMBERED_MASK", "", "colorNull is mark-good, null-addressed, and routes stores to the slow path")
Z("any_old_is_strong_or_finalizable", prop(lambda r, st, p: P("isMarkedAnyOld")(r, st, p) == O(P("isMarkedOld")(r, st, p), P("isMarkedFinalizable")(r, st, p))), "isMarkedAnyOld", "markedOld | finalizable", "markedOld", "any-old == strong-old or finalizable")
Z("remap_bits_involution", lambda r: (lambda st, v: A(S(r, st, "remapBits", S(r, st, "remapBits", v)).z == v.z & cs(r, "REMAPPED_MASK"), S(r, st, "remapBits", st.loadGoodMask).z == st.remapped.z))(state(r), bv("v")), "remapBits", "(value ^ Z_POINTER_REMAPPED_MASK)", "(value | Z_POINTER_REMAPPED_MASK)", "remap encoding (incl. AArch64 complement) is an involution")
Z("null_any_is_zero_address", lambda r: (lambda st, p: Im(p.raw.z & cs(r, "RESERVED_MASK") == 0, B(r.call("ZPointer.isNullAny", self=p)) == (S(r, st, "uncolor", p).raw.z == 0)))(state(r), ptr()), "ZPointer.isNullAny", "== 0u64", "!= 0u64", "isNullAny == uncoloured address is zero (reserved bits clear)")

class Ptr:
    def __init__(s, r, a, sz): s.r, s.a, s.sz = r, a, sz
    def isNull(s): return s.a == 0
    def ptradd(s, o): return Ptr(s.r, s.a + cast(o, 64).z, s.sz)
    def at(s, i): return s.a + cast(i, 64).z * s.sz
    def read(s, i=0): return I(s.r.mem[s.at(i)])
    def write(s, i, v): s.r.mem = z3.Store(s.r.mem, s.at(i), cast(v, 64).z)
def buf(r):
    zhost(r); r.mem = r.m0 = z3.Array("mem", z3.BitVecSort(64), z3.BitVecSort(64))
    r.host["CPointer"] = lambda t, p: Ptr(r, p.a, {"UInt8": 1, "UInt64": 8}[t])
    p = Ptr(r, z3.BitVec("buf", 64), 1); r.assume(A(p.a & 7 == 0, z3.ULT(p.a, 1 << 47))); return p, p.a + r.const("Z_NATIVE_STORE_BARRIER_CURRENT_OFFSET").z
PU, PO, LP, LC, CL = ["zStoreBarrierBufferLive" + x for x in ("TryPush", "Pop", "Pending", "Current", "Clear")]
push = lambda r, p: r.call(PU, p, bv("slot"), bv("prev")).z == 1
def outs(r, p):
    a, b = z3.BitVec("so", 64), z3.BitVec("po", 64); r.assume(A(a != 0, b != 0, a & 7 == 0, b & 7 == 0, a != b, *[O(z3.ULE(x + 8, p.a), z3.UGE(x, p.a + 4096)) for x in (a, b)], z3.ULT(a, 1 << 47), z3.ULT(b, 1 << 47))); return Ptr(r, a, 8), Ptr(r, b, 8)
def t_push(r):
    p, c = buf(r); cur = r.m0[c]; ok = push(r, p)
    return A(ok == A(p.a != 0, z3.UGE(cur, 16), z3.ULE(cur, 512)), Im(ok, A(r.mem[c] == cur - 16, r.mem[p.a + cur - 16] == z3.BitVec("slot", 64), r.mem[p.a + cur - 8] == z3.BitVec("prev", 64))), Im(N(ok), r.mem == r.m0))
Z("buffer_push_contract", t_push, PU, "entry.write(1, prev)", "entry.write(0, prev)", "LiveTryPush accepts exactly 16<=current<=512 and writes one (slot,prev) entry")
def t_bounds(r): p, c = buf(r); q = z3.BitVec("q", 64); r.assume(q & 7 == 0); push(r, p); return Im(A(q != c, O(z3.ULT(q, p.a), z3.UGE(q, p.a + 512)), r.m0[c] & 7 == 0), r.mem[q] == r.m0[q])
Z("buffer_push_in_bounds", t_bounds, PU, " || cur > Z_NATIVE_STORE_BARRIER_BUFFER_BYTES", "", "push never writes outside the 512-byte entry area or the current word")
def t_rt(r):
    p, c = buf(r); a, b = outs(r, p); r.assume(r.m0[c] & 7 == 0); ok = push(r, p); ok2 = r.call(PO, p, a, b).z == 1
    return Im(ok, A(ok2, r.mem[a.a] == z3.BitVec("slot", 64), r.mem[b.a] == z3.BitVec("prev", 64), r.mem[c] == r.m0[c]))
Z("buffer_push_pop_roundtrip", t_rt, PO, "entry.read(1)", "entry.read(0)", "pop after push returns the same (slot,prev) and restores current")
def t_pop(r): p, c = buf(r); a, b = outs(r, p); cur = r.m0[c]; ok = r.call(PO, p, a, b).z == 1; return A(ok == A(p.a != 0, z3.ULT(cur, 512)), Im(ok, r.mem[c] == cur + 16), Im(N(ok), r.mem == r.m0))
Z("buffer_pop_contract", t_pop, PO, "cur >= Z_NATIVE", "cur > Z_NATIVE", "pop fails exactly when null or empty")
def t_pend(r): p, c = buf(r); r.assume(A(p.a != 0, r.m0[c] & 15 == 0)); n0 = r.call(LP, p).z; ok = push(r, p); return A(z3.ULE(n0, 32), Im(ok, r.call(LP, p).z == n0 + 1))
Z("buffer_push_increments_pending", t_pend, LP, ">> 4u64", ">> 3u64", "pending count is <=32 and grows by one per push")
def t_clr(r): p, c = buf(r); ok = r.call(CL, p).z == 1; return A(ok == (p.a != 0), r.call(LP, p).z == 0)
Z("buffer_clear_empties", t_clr, CL, "return 1u64", "return 0u64", "clear leaves zero pending entries")
def t_full(r): p, c = buf(r); r.assume(A(p.a != 0, z3.ULE(r.m0[c], 512), r.m0[c] & 15 == 0)); n = r.call(LP, p).z; return N(push(r, p)) == (n == 32)
Z("buffer_full_iff_32_pending", t_full, "Z_STORE_BARRIER_ENTRY_SIZE", "16u64", "32u64", "push is refused exactly when 32 entries are pending")
def t_cur(r): p, c = buf(r); return r.call(LC, p).z == z3.If(p.a == 0, z3.BitVecVal(512, 64), r.m0[c])
Z("buffer_null_is_empty", t_cur, "Z_NATIVE_STORE_BARRIER_BUFFER_BYTES", "512u64", "528u64", "a null buffer reads as empty")
