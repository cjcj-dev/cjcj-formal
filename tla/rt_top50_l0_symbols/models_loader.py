"""Loader, reflection and wasm TypeInfo models."""
from common import *


def enum_tag(mut):
    byte, word = B("byte", 8), B("word", 32)
    temp, optref, kind2, ref0 = Bools("isTempEnum optionLikeRef kind2 fieldRefNull")
    notemp = BoolVal(True) if mut == "temp_enum_guard_dropped" else Not(temp)
    un = [Bool("ctor%d_unassoc" % i) for i in range(2)]
    hit = [(u != ref0) if mut == "ctor_match_inverted" else (u == ref0) for u in un]
    r = If(And(notemp, optref), If(hit[0], V(0, 32), If(hit[1], V(1, 32), V(0, 32))),
           If(And(notemp, kind2), (SignExt if mut == "tag_sign_extended" else ZeroExt)(24, byte), word))
    want_opt = If(un[0] == ref0, V(0, 32), V(1, 32))
    spec = If(temp, word, If(optref, want_opt, If(kind2, ZeroExt(24, byte), word)))
    return [un[0] != un[1], r != spec]


def resolve(mut):
    start, ln, n, idx, g, j = B("start"), B("length"), B("arrayLen"), B("idx"), B("gCnt"), B("j")
    ok = ULE(start + ln, n) if mut == "view_sum_wraps" else And(ULE(start, n), ULE(ln, n - start))
    lim = BoolVal(True) if mut == "index_check_dropped" else ULT(idx, ln)
    one = Bool("inlineComponent")
    tl = g if mut == "inline_limit_dropped" else If(And(one, UGT(g, 1)), V(1), g)
    return [ULT(n, V(1 << 40)), ULT(idx, V(1 << 16)), ULE(g, 255),
            Or(And(ok, lim, UGE(start + idx, n)), And(one, ULT(j, tl), UGE(j, 1)))]


def parse_enum(mut):
    A, C, off, tgt, base = B("srcField"), B("dstField"), B("offset"), B("target"), B("base")
    inst, stat, ct = B("instM"), B("statM"), B("ctorNum")
    v2 = Bool("version2")
    moved = off if mut == "offset_not_rebased" else tgt - C
    need = base + (inst + stat) * 8 + If(v2, ct * 8, V(0))
    size = base + (inst + stat) * 8 if mut == "v2_table_not_sized" else need
    b32 = V(1 << 32)
    return [A + off == tgt, A != C, ULT(inst, b32), ULT(stat, b32), ULT(ct, b32), ULT(base, 256),
            Or(C + moved != tgt, ULT(size, need))]


def build_ti(mut):
    k, a = B("kind", 8), B("argSize", 32)
    tf, tt = B("ttFieldNum", 16), B("ttTypeArgs", 16)
    n16 = Extract(15, 0, a)
    grp = [k == 21, k == -125] + ([] if mut == "rawarray_omitted" else [k == -126])
    f = If(Or(k == 19, *grp) if mut == "cfunc_sets_fields" else And(k != 19, Or(grp)), n16, tf)
    t = If(Or(k == 19, *grp), n16, tt)
    spec_f = If(Or(k == 21, k == -125, k == -126), a, ZeroExt(16, tf))
    spec_t = If(Or(k == 19, k == 21, k == -125, k == -126), a, ZeroExt(16, tt))
    return [ULT(a, 256), ULT(tt, 256), Or(ZeroExt(16, f) != spec_f, ZeroExt(24, Extract(7, 0, t)) != spec_t)]


def vmt(ch, mut):
    locked = updated = False
    table, builds, spins, pc = "old", 0, 0, [0, 0]
    while min(pc) < 9:
        alive = [i for i in (0, 1) if pc[i] < 9]
        t = alive[ch(len(alive))]
        if pc[t] == 0:
            if updated:
                if table != "new":
                    return "UPDATED visible with the old table"
                pc[t] = 9
            elif locked:
                if not any(p in (2, 3) for p in pc):
                    return "waiter spins on a lock that no thread owns"
                spins += 1
                if spins > 3:
                    raise Cut
            else:
                pc[t] = 1
        elif pc[t] == 1:
            if (locked or updated) and mut != "store_instead_of_cas":
                pc[t] = 0
            else:
                locked, pc[t] = True, 2
        elif pc[t] == 2:
            if ch(2):                    # arena allocation failed
                pc[t] = 9
                if mut != "oom_keeps_lock":
                    locked = False
                continue
            builds += 1
            if mut == "publish_before_table":
                updated = True
            else:
                table = "new"
            pc[t] = 3
        else:
            table, updated, locked, pc[t] = "new", True, False, 9
        if min(pc) == 9 and locked:
            return "lock bit left set"
    if locked:
        return "lock bit left set after allocation failure"
    return "table built %d times" % builds if builds > 1 else None


def collect(x, mut):
    libs, closing, cap, oom = x
    pins, cnt, outp, pincap = [], {}, [], 0
    i = 0
    while i < len(libs) and (len(outp) < cap or mut == "capacity_off_by_one" and len(outp) <= cap):
        l, me, i = libs[i], i, i + 1
        if l and l in closing and mut != "closing_ignored":
            continue
        ok = True
        if l and (l not in pins or mut == "duplicate_pin"):
            if len(pins) >= pincap:
                if oom:
                    ok = False
                else:
                    pincap = pincap * 2 if pincap else 1
            if ok:
                cnt[l] = cnt.get(l, 0) + 1
                pins.append(l)
        if ok:
            outp.append(me)
    if len(outp) > cap:
        return "wrote %d results into capacity %d" % (len(outp), cap)
    used = {libs[c] for c in outp if libs[c]}
    if used & set(closing):
        return "closing library returned"
    if set(pins) != used or any(v != 1 for v in cnt.values()):
        return "pins %s for libraries %s" % (pins, sorted(used))


def ranges(mut):
    b, e, i, rel, ent = B("begin"), B("end"), B("i"), B("startRel", 32), B("entryAddr")
    ok = And(b != 0, UGT(e, b), b & 7 == 0, BoolVal(True) if mut == "span_check_dropped" else (e - b) & 15 == 0)
    n = LShR(e - b, 3 if mut == "legacy_count_shift_3" else 4)
    pc = ent + (ZeroExt(32, rel) if mut == "relative_zero_extended" else SignExt(32, rel))
    ok_rel = If(rel < 0, pc == ent - ZeroExt(32, -rel), pc == ent + ZeroExt(32, rel))
    lim = V(1 << 47)
    return [ULT(ent, lim), UGT(ent, V(1 << 33)), ULT(e, lim), ULT(i, lim),
            Or(And(ok, ULT(i, n), UGT(b + i * 16 + 16, e)), And(ok, n * 16 != e - b), Not(ok_rel))]


EXT = {"O": {"o", "a", "b"}, "A": {"a", "b"}, "B": {"b"}, "N": set()}
SUP = {"O": None, "A": "O", "B": "A", "N": None}


def sub(t, s, mut):
    if t == s or t == "N":
        return True
    if isinstance(s, tuple) != isinstance(t, tuple):
        return False
    if isinstance(s, tuple):
        if s[0] != t[0]:
            return False
        if s[0] == "T":
            return (len(s) == len(t) or mut == "tuple_arity_ignored") and all(sub(a, b, mut) for a, b in zip(t[1:], s[1:]))
        return sub(t[1], s[1], mut) and (sub(t[2], s[2], mut) if mut == "parameter_covariant" else sub(s[2], t[2], mut))
    c = SUP[t]
    while c:
        if c == s:
            return True
        c = None if mut == "one_super_only" else SUP[c]
    return False


def sem(t, s):
    if t == "N":
        return True
    if isinstance(t, tuple) != isinstance(s, tuple):
        return False
    if not isinstance(t, tuple):
        return EXT[t] <= EXT[s]
    if t[0] != s[0]:
        return False
    if t[0] == "T":
        return len(t) == len(s) and all(EXT[a] <= EXT[b] for a, b in zip(t[1:], s[1:]))
    return EXT[t[1]] <= EXT[s[1]] and EXT[s[2]] <= EXT[t[2]]


UNI = list("OABN") + [("F", r, p) for r in "OABN" for p in "OABN"] + [("T", a) for a in "OAB"] + \
    [("T", a, b) for a in "OAB" for b in "OAB"]


def ext_data(mut):
    ft, itf, src = B("ftSize", 32), B("itfFtSize", 32), B("sourceSize", 32)
    outer = Bool("outerFast")
    slots = itf if mut == "outer_half_not_allocated" else If(outer, itf * 2, itf)
    chk = BoolVal(True) if mut == "short_source_accepted" else Not(ULT(src, itf))
    guard = BoolVal(True) if mut == "ftsize_guard_dropped" else ULT(ft, itf)
    writes = Or(UGT(ft, slots), And(outer, UGT(ft, 0), UGT(itf + ft, slots)), UGT(itf - ft, itf))
    return [ULE(ft, 0xFFFF), ULE(itf, 0xFFFF), ULE(src, 0xFFFF), guard, chk, Or(writes, UGT(itf, src))]


def gctib(mut):
    size, off, i, j = B("size", 32), B("off", 32), B("i", 32), B("j", 32)
    slot = LShR(off, 2) + i * 8 + j
    nb = LShR(LShR(size, 2) + (0 if mut == "bitmap_rounds_down" else 7), 3)
    bound = ZeroExt(32, slot if mut == "slot_bound_off_by_one" else slot + 1) * 4
    return [ULT(size, 1 << 30), ULT(i, 8192), ULT(j, 8), ULT(slot, 65536), ULE(bound, ZeroExt(32, size)),
            Or(UGE(LShR(slot, 3), nb), UGT(slot * 4 + 4, size))]


def run():
    z3case("A30_GetEnumTag", enum_tag, ["temp_enum_guard_dropped", "ctor_match_inverted", "tag_sign_extended"],
           "tag decoding equals the layout table for every KIND2 tag byte")
    z3case("A30_MethodResolveGeneric", resolve, ["view_sum_wraps", "index_check_dropped", "inline_limit_dropped"],
           "generic-argument reads stay inside the array view and the single inline component slot")
    z3case("A30_ParseEnumInfo", parse_enum, ["offset_not_rebased", "v2_table_not_sized"],
           "self-relative constructor names resolve to the same address after relocation (allocation-success path)")
    z3case("A30_BuildNewTypeInfo", build_ti, ["rawarray_omitted", "cfunc_sets_fields"],
           "stored field and type-argument counts equal the request for up to 255 arguments (the caller rejects more)")
    enumcase("A30_UpdateVMT", runs(vmt), ["store_instead_of_cas", "publish_before_table", "oom_keeps_lock"],
             "two updaters build one table, publish it before UPDATED and release the lock on allocation failure")
    enumcase("A30_CollectSubPackages",
             each(lambda: itertools.product(itertools.product(range(4), repeat=4), [(), (1,), (1, 2)], range(1, 5), (0, 1)),
                  collect), ["duplicate_pin", "closing_ignored", "capacity_off_by_one"],
             "each returned live library is pinned once, closing libraries are skipped, output stays within capacity")
    z3case("A30_BuildFunctionRanges", ranges, ["legacy_count_shift_3", "span_check_dropped", "relative_zero_extended"],
           "record reads stay inside the function map and compact offsets are signed")
    enumcase("A30_IsSubType", each(lambda: itertools.product(UNI, UNI), lambda x, m:
                                  None if sub(x[0], x[1], m) == sem(*x) else "disagrees with value-set inclusion"),
             ["parameter_covariant", "tuple_arity_ignored", "one_super_only"],
             "class, tuple and function branches equal value-set inclusion on a small universe")
    z3case("A30_TryUpdateExtData", ext_data, ["outer_half_not_allocated", "short_source_accepted", "ftsize_guard_dropped"],
           "all three table copies stay inside the calloc block and the source table")
    z3case("A30_EnsureGCTib", gctib, ["bitmap_rounds_down", "slot_bound_off_by_one"],
           "every accepted slot has a bitmap byte and lies inside the instance")
