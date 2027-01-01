#!/usr/bin/env python3
"""contract suite: the 50 highest-decision-point L0 symbols of cjcj-runtime.

Read-only against RT_ROOT (default sibling checkout ../cjcj-runtime, or --rt).
Each symbol has one UNSAT theorem over a hand-written abstraction of its source
and one or more SAT mutants of that abstraction. Callee behaviour enters as an
explicit assumption. Models are bound to source by the patterns in anchors.json;
they are not extracted from it. F1..F5 are SAT witnesses for defects.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
from z3 import (
    UDiv, And, BitVec, BitVecVal, Bool, BoolVal, Distinct, Extract, If, Implies, Int, LShR, Not, Or,
    Solver, Sum, UGE, UGT, ULE, ULT, ZeroExt, sat, unsat,
)

HERE = Path(__file__).resolve().parent
DEFAULT_RT = Path(__file__).resolve().parents[3] / "cjcj-runtime"
SOLVER_TIMEOUT_MS = 5000
STAT = {"pos": 0, "neg": 0, "fixed": 0}
FAILS = []
MODELS = []


def B(name, w=64):
    return BitVec(name, w)


def V(val, w=64):
    return BitVecVal(val, w)


def out(ok, text):
    print(("[PASS] " if ok else "[FAIL] ") + text)
    if not ok:
        FAILS.append(text)


def solve(cons):
    s = Solver()
    s.set("timeout", SOLVER_TIMEOUT_MS)
    s.add(*cons)
    r = s.check()
    return r, (s.model() if r == sat else None)


def show(m):
    if m is None:
        return ""
    return ", ".join(sorted(f"{d.name()}={m[d]}" for d in m.decls() if d.arity() == 0))[:220]


def model(name, mutants, desc):
    def deco(build):
        MODELS.append((name, build, mutants, desc))
        return build
    return deco


def run_model(name, build, mutants, desc):
    r, m = solve(build(None))
    ok = r == unsat
    STAT["pos"] += ok
    out(ok, f"{name}/fixed: z3 {str(r).upper()} - {desc if ok else show(m)}")
    for mu in mutants:
        r, m = solve(build(mu))
        STAT["neg"] += r == sat
        out(r == sat, f"{name}/neg:{mu}: z3 {str(r).upper()} - {show(m)}")


def regression(fid, build, text):
    r, m = solve(build(True))
    STAT["pos"] += r == unsat
    STAT["fixed"] += r == unsat
    out(r == unsat, f"{fid}/fixed: z3 {str(r).upper()} - {text if r == unsat else show(m)}")
    r, m = solve(build(False))
    STAT["neg"] += r == sat
    out(r == sat, f"{fid}/neg:before_fix: z3 {str(r).upper()} - {show(m)}")


def bind_sources(root):
    spec = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    cache, shas = {}, {}

    def load(rel):
        if rel not in cache:
            p = root / rel
            if not p.is_file():
                out(False, f"source missing: {p}")
                cache[rel] = None
            else:
                raw = p.read_bytes()
                shas[rel] = hashlib.sha256(raw).hexdigest()
                cache[rel] = raw.decode("utf-8", errors="replace").splitlines()
        return cache[rel]

    for a in spec["anchors"]:
        lines = load(a["file"])
        if lines is None:
            continue
        for s in a["symbols"]:
            sym, ln = s["name"].split(".")[-1], s["line"]
            if ln > len(lines) or not re.search(r"\bfunc\s+" + re.escape(sym) + r"\s*\(", lines[ln - 1]):
                out(False, f"source drift: {s['name']} not declared at {a['file']}:{ln}")
                continue
            start = ln - 1
            close = " " * (len(lines[start]) - len(lines[start].lstrip())) + "}"
            end = next((i for i in range(start + 1, len(lines)) if lines[i] == close), len(lines) - 1)
            body = "\n".join(lines[start:end + 1])
            for pat in a["patterns"]:
                if pat not in body:
                    out(False, f"source drift: {a['model']} lacks {pat!r}")
    for f in spec["finding_lines"]:
        lines = load(f["file"])
        if lines is None or f["line"] > len(lines) or f["text"] not in lines[f["line"] - 1]:
            out(False, f"finding drift: {f['id']} {f['file']}:{f['line']}")
    names = [a["model"] for a in spec["anchors"]]
    if names != [m[0] for m in MODELS]:
        out(False, "anchors.json models do not match run.py models")
    print(f"source: {len(names)} symbols, {len(spec['finding_lines'])} finding anchors, {len(shas)} files")
    for rel, h in sorted(shas.items()):
        print(f"  {h[:16]} {rel}")


@model("Types_01_dcParsePath", ["keep_failed_number"], "accepted entity strictly advances within the name; a failed number is never consumed")
def _(mu):
    idx, ln, num, change = B("idx"), B("len"), B("num"), B("change")
    failed = num == idx + 1
    nxt = If(UGT(change, 0) if mu else Or(failed, UGT(change, 0)), idx, num)
    return [ULT(idx, ln), ULE(ln, V(1 << 32)), Or(failed, And(UGT(num, idx + 1), ULE(num, ln))),
            Not(Implies(nxt != idx, And(UGT(nxt, idx), ULE(nxt, ln), Not(failed))))]


@model("Types_02_dmDemangle", ["no_dmsub_clamp"], "_CV slice stays inside the name, including when '$' is absent (NPOS)")
def _(mu):
    ln, end = B("len"), B("end")
    want = end - 3
    got = want if mu else If(UGT(want, ln - 3), V(0), want)
    return [UGE(ln, 3), ULE(ln, V(1 << 32)), Or(end == V(2**64 - 1), And(UGE(end, 3), ULT(end, ln))),
            Not(And(ULE(got, ln), ULE(3 + got, ln)))]


@model("Types_03_omTypeIsOptionLikeUnassociatedCtor", ["ignore_prefixed_sibling"], "fold over ctors equals: self is prefixed, or self is bare None with no prefixed sibling")
def _(mu):
    n = 4
    same, ndo, none = ([Bool(f"{p}{i}") for i in range(n)] for p in ("same", "ndo", "none"))
    done, bare, pre = BoolVal(False), BoolVal(False), BoolVal(False)
    for i in range(n):
        live = Not(done)
        done = Or(done, And(live, same[i], ndo[i]))
        bare = If(And(live, same[i], Not(ndo[i])), none[i], bare)
        pre = Or(pre, And(live, Not(same[i]), ndo[i]))
    res = Or(done, bare if mu else And(bare, Not(pre)))
    self_ndo = Or(*[And(same[i], ndo[i]) for i in range(n)])
    self_none = Or(*[And(same[i], none[i]) for i in range(n)])
    sib = Or(*[And(Not(same[i]), ndo[i]) for i in range(n)])
    return [Sum([If(s, 1, 0) for s in same]) == 1, *[Not(And(ndo[i], none[i])) for i in range(n)],
            res != Or(self_ndo, And(self_none, Not(sib)))]


@model("Types_04_loaderGetAssociatedValues", ["no_tag_bound", "loop_le"], "ctor tag and boxed-slot index both stay in bounds")
def _(mu):
    tag, cnt, idx, fn = B("tag", 32), B("ctorCnt", 32), B("idx"), B("fieldNum")
    use = tag >= 0 if mu == "no_tag_bound" else And(tag >= 0, ULT(tag, cnt))
    loop = ULE(idx, fn) if mu == "loop_le" else ULT(idx, fn)
    return [ULE(fn, V(1 << 32)), Not(And(Implies(use, ULT(tag, cnt)), Implies(loop, ULE(16 + idx * 8 + 8, 16 + fn * 8))))]


@model("Types_05_timEnumInterfacesImpl", ["count_non_interfaces"], "generic branch returns exactly the wantIdx-th interface constraint")
def _(mu):
    n, want = 5, B("want", 32)
    isI = [Bool(f"isItf{i}") for i in range(n)]
    found, bad = V(0, 32), []
    for i in range(n):
        rank = Sum([If(isI[j], V(1, 32), V(0, 32)) for j in range(i)]) if i else V(0, 32)
        bad.append(And(isI[i], (found == want) != (rank == want)))
        found = found + 1 if mu else If(isI[i], found + 1, found)
    return [want != V(0xFFFFFFFF, 32), Or(*bad)]


@model("Types_06_widthMulDiv", ["strict_double_compare", "strict_add_compare"], "each long-multiplication step keeps the remainder < c, conserves value and never wraps UInt64")
def _(mu):
    # Integer model: the no-wrap obligations justify reading UInt64 operations as exact.
    R, c, r = Int("accR"), Int("c"), Int("r")
    car = R > c - R if mu == "strict_double_compare" else R >= c - R
    R1 = If(car, R - (c - R), 2 * R)
    car2 = R1 > c - r if mu == "strict_add_compare" else R1 >= c - r
    R2 = If(car2, R1 - (c - r), R1 + r)
    fits = And(*[And(e >= 0, e < 2**64) for e in (c - R, R1, c - r, R2)])
    return [0 <= R, R < c, 0 < r, r < c, c < 2**64,
            Not(And(fits, R1 < c, 2 * R == R1 + If(car, c, 0), R2 < c, R1 + r == R2 + If(car2, c, 0)))]


@model("Types_07_rtApiInitRunTypeMap", ["no_idx_zero_guard"], "every stored type index is < numTypes and every slot is < maxTypes")
def _(mu):
    idx, num, mx, i = (B(k, 32) for k in ("idx", "numTypes", "maxTypes", "i"))
    cur, nxt = B("curSize", 32), B("nextSize", 32)
    smaller = UGT(cur, nxt)
    reject = cur != nxt if mu else Or(cur != nxt, idx == 0)
    stored = If(smaller, idx, idx - 1)
    writes = If(smaller, ULT(idx, num), Not(reject))
    return [num != 0, ULE(num, mx), ULE(idx, num), ULT(i, mx),
            Not(Implies(writes, And(ULT(stored, num), ULT(i, mx))))]


def fmt_pos(pos, cap, width, guard_prefix):
    p = If(And(guard_prefix, ULT(pos + width, cap)), pos + width, pos)
    return p, If(ULT(p + 1, cap), p + 1, p)


@model("Types_08_rtApiFormatPrettyOrderInfo", ["prefix_without_cap_check"], "prefix, unit step and NUL terminator stay inside outCap")
def _(mu):
    pos, cap, scaled = B("pos"), B("cap"), Bool("scaled")
    p, q = fmt_pos(pos, cap, 2, scaled)
    if mu:
        p = If(scaled, pos + 2, pos)
        q = p
    return [UGE(cap, 4), ULE(cap, V(1 << 40)), ULT(pos, cap), Not(And(ULT(p, cap), ULT(q, cap)))]


@model("Types_09_dmDecompress", ["unchecked_dmat"], "a matched N / PI marker proves the retained prefix lies inside the name")
def _(mu):
    ln, v = B("len"), Bool("isCV")
    a, b = B("a", 8), B("b", 8)
    pid = If(v, V(3), V(2))
    facts = [] if mu else [Implies(UGE(pid, ln), a == 0), Implies(UGE(pid + 1, ln), b == 0)]
    isPI = And(a == ord("P"), b == ord("I"))
    keep = If(isPI, pid + 2, pid + 1)
    return [ULE(ln, V(1 << 32)), *facts, Or(isPI, a == ord("N")), Not(ULE(keep, ln))]


ANY = b"std.core:Any"


def any_name(mu):
    bs = [B(f"b{i}", 8) for i in range(13)]
    z = B("nul")
    lits = list(ANY) + [0]
    pre, reads = BoolVal(True), []
    for i in range(13):
        reads.append(Implies(BoolVal(True) if mu == "eager_reads" else pre, ULE(V(i), z)))
        if not (mu == "no_terminator" and i == 12):
            pre = And(pre, bs[i] == lits[i])
    string = [And(Implies(V(i) == z, bs[i] == 0), Implies(ULT(V(i), z), bs[i] != 0)) for i in range(13)]
    return string, And(*reads), Implies(pre, z == 12)


@model("Types_10_tiIsAny", ["eager_reads", "no_terminator"], "no byte past the NUL is read, and only the exact name matches")
def _(mu):
    s, safe, exact = any_name(mu)
    return [*s, Not(And(safe, exact))]


@model("Types_11_timParseStaticEnumCtor", ["no_parsed_check", "leave_parsing"], "ctor callbacks run only from an unparsed state; publish sets PARSED, clears PARSING, keeps other bits")
def _(mu):
    mod = B("mod", 32)
    CTOR, PARSED, PARSING = V(0x200000, 32), V(0x800000, 32), V(0x1000000, 32)
    skip = (mod & (CTOR if mu == "no_parsed_check" else CTOR | PARSED)) != 0
    runs = And(Not(skip), (mod & PARSING) == 0)
    held = mod | PARSING
    fin = (held if mu == "leave_parsing" else mod & ~PARSING) | PARSED
    good = And((mod & PARSED) == 0, (fin & PARSED) != 0, (fin & PARSING) == 0, (fin & ~PARSED) == mod)
    return [runs, Not(good)]


@model("Types_12_timMarkDependents", ["skip_field_scan"], "mark equals: live, and super / argument / field (or template) refers to the removed type")
def _(mu):
    st, tmpl, tt, sup, fnull = B("status", 32), Bool("template"), Bool("ttHit"), Bool("superHit"), Bool("fieldsNull")
    args, flds = [Bool(f"arg{i}") for i in range(3)], [Bool(f"fld{i}") for i in range(3)]
    n, size = B("n", 8), B("size", 8)

    def scan(hits, lim):
        k = lim
        for i in reversed(range(3)):
            k = If(And(ULT(V(i, 8), lim), hits[i]), V(i, 8), k)
        return k
    k, f = scan(args, n), scan(flds, size)
    nofield = Or(fnull, f == size)
    dep = If(tmpl, tt, Or(sup, k != n, BoolVal(False) if mu else Not(nofield)))
    spec = If(tmpl, tt, Or(sup, *[And(ULT(V(i, 8), n), args[i]) for i in range(3)],
                           *[And(Not(fnull), ULT(V(i, 8), size), flds[i]) for i in range(3)]))
    return [ULE(n, 3), ULE(size, 3), And(st == 2, dep) != And(st == 2, spec)]


@model("Types_13_netDarwinSockOptFromLinux", ["type_aliases_error"], "the nine translated SOL_SOCKET options map to distinct Darwin options")
def _(mu):
    table = {2: 0x4, 3: 0x1007 if mu else 0x1008, 4: 0x1007, 6: 0x20, 7: 0x1001, 8: 0x1002, 9: 0x8, 13: 0x1080, 15: 0x200}

    def f(o):
        e = o
        for k, v in table.items():
            e = If(o == k, V(v, 32), e)
        return e
    a, b = B("optA", 32), B("optB", 32)
    dom = lambda o: Or(*[o == k for k in table])
    return [dom(a), dom(b), a != b, f(a) == f(b)]


@model("Types_14_cjthreadFree", ["drop_poll_owner_check", "drop_slab_check"], "a recycled thread is idle, unpinned and has no processor-less slab stack")
def _(mu):
    reuse, sizeEq, thread0, poll, idle, running = (Bool(k) for k in ("reuse", "sizeEq", "thread0", "pollOwned", "idle", "schRunning"))
    sch, p, slab = B("sch"), B("p"), B("slab")
    ok = And(reuse, sch != 0, sizeEq, Not(thread0), idle, running, BoolVal(True) if mu == "drop_poll_owner_check" else Not(poll))
    rec = And(ok, BoolVal(True) if mu == "drop_slab_check" else Or(p != 0, slab == 0))
    return [rec, Not(And(sch != 0, idle, Not(poll), Not(thread0), Implies(p == 0, slab == 0)))]


@model("Types_15_schedLiveMccGetAllThreadSnapshot", ["inner_loop_unbounded"], "each 48-byte record lies inside outBuf and count never exceeds maxSnaps")
def _(mu):
    c, m = B("count"), B("maxSnaps")
    enter = BoolVal(True) if mu else ULT(c, m)
    return [ULE(m, V(1 << 40)), ULE(c, m), enter, Not(And(ULE(c * 48 + 48, m * 48), ULE(c + 1, m)))]


@model("Types_16_parseStatField", ["no_newline_skip"], "line cursor makes progress on every iteration and stays <= len")
def _(mu):
    at, ln, end = B("at"), B("len"), B("end")
    nxt = end if mu else If(ULT(end, ln), end + 1, end)
    return [ULT(at, ln), ULE(at, end), ULE(end, ln), Not(And(UGT(nxt, at), ULE(nxt, ln)))]


@model("Types_17_zCopyRefs", ["no_length_mask"], "every inline GCTIB bit kept after masking names a slot wholly inside len")
def _(mu):
    tib, ln, k = B("gctib"), B("len"), B("k")
    words = LShR(ln, 3)
    bits = tib & ~V(1 << 63)
    if not mu:
        bits = If(ULT(words, 63), bits & ((V(1) << (words & 63)) - 1), bits)
    return [ULT(k, 64), ULE(ln, V(1 << 40)), (LShR(bits, k) & 1) == 1, Not(ULE(k * 8 + 8, ln))]


@model("Types_18_rtApiHasCommandInjection", ["drop_backslash", "scan_past_nul"], "true exactly when a listed metacharacter precedes the NUL")
def _(mu):
    bs = [B(f"b{i}", 8) for i in range(5)]
    meta = [124, 59, 38, 36, 62, 60, 96, 92, 33, 10]
    code = [m for m in meta if not (mu == "drop_backslash" and m == 92)]
    done, res = BoolVal(False), BoolVal(False)
    for b in bs:
        if mu != "scan_past_nul":
            done = Or(done, b == 0)
        res = Or(res, And(Not(done), Or(*[b == m for m in code])))
    spec = Or(*[And(*[bs[j] != 0 for j in range(i)], Or(*[bs[i] == m for m in meta])) for i in range(5)])
    return [bs[4] == 0, res != spec]


@model("Types_19_dcSpanFunc", ["no_start_guard"], "both pushed spans start in the name and end at or before its length")
def _(mu):
    start, ln, idx = B("start"), B("len"), B("idx")
    guard = BoolVal(True) if mu else ULT(start, ln)
    return [ULE(ln, V(1 << 32)), ULE(start, V(1 << 33)), guard, ULE(start, idx), Implies(ULT(start, ln), ULE(idx, ln)),
            Not(And(ULE(ln - start, ln), ULE(idx - start, ln - start)))]


@model("Types_20_ehDumpTrace", ["no_length_guards"], "every dumped 80-byte frame lies inside [begin, end)")
def _(mu):
    e, end, ln = B("element"), B("end"), B("len")
    cond = ULE(e, end - 80) if mu else And(UGE(end, 80), UGE(ln, 80), ULE(e, end - 80))
    return [e != 0, ULE(e, end), ln == end - e, cond, Not(And(UGE(e + 80, e), ULE(e + 80, end)))]


@model("Types_21_dynIndexImagePackages", ["no_record_upper_bound", "no_full_guard"], "record cursor never passes the table end and catalog writes stay below 8192")
def _(mu):
    rem, rec, cnt, hole, has = B("rem"), B("recSize"), B("cnt"), B("hole"), Bool("hasHole")
    ok = UGE(rec, 72) if mu == "no_record_upper_bound" else And(UGE(rec, 72), ULE(rec, rem))
    idx = If(has, hole, cnt if mu == "no_full_guard" else If(ULT(cnt, 8192), cnt, V(8192)))
    write = BoolVal(True) if mu == "no_full_guard" else ULT(idx, 8192)
    return [UGE(rem, 72), ULE(cnt, 8192), Implies(has, ULT(hole, cnt)), ok,
            Not(And(ULT(rem - rec, rem), Implies(write, ULT(idx, 8192))))]


@model("Types_22_loaderGetSubPackages", ["no_second_pass_clamp", "always_stack_buffer"], "copy length fits the 128-slot stack buffer or the mapped buffer even if the catalog grows between passes")
def _(mu):
    sub, wr = B("subCnt"), B("written")
    big = BoolVal(False) if mu == "always_stack_buffer" else UGT(sub, 128)
    cap = If(big, sub, V(128))
    cp = If(big, wr if mu == "no_second_pass_clamp" else If(ULT(wr, sub), wr, sub), sub)
    return [ULE(sub, V(0x1FFFFFFF)), ULE(wr, V(0x1FFFFFFF)), Not(ULE(cp * 8, cap * 8))]


@model("Types_23_findExtensionDataInHierarchy", ["ignore_generic_instance"], "a parent's data is returned only when no unresolved level precedes it")
def _(mu):
    n = 4
    hit, gen, unk = ([Bool(f"{p}{i}") for i in range(n)] for p in ("hit", "genInst", "unknown"))
    live, res = BoolVal(True), V(n, 8)
    for i in range(n):
        res = If(And(live, hit[i]), V(i, 8), res)
        stop = unk[i] if mu else Or(gen[i], unk[i])
        live = And(live, Not(hit[i]), Not(stop))
    bad = [And(res == i, Or(*[Or(hit[j], gen[j], unk[j]) for j in range(i)])) for i in range(1, n)]
    return [Or(*bad)]


@model("Types_24_loaderTypeInfoGetMethodOuterTI", ["index_le_size"], "outer-TI read lands in the second half of the 2*size function table")
def _(mu):
    lo, hi, idx = B("lo", 8), B("hi", 8), B("index")
    size = ZeroExt(56, lo) | (ZeroExt(56, hi) << 8)
    ok = ULE(idx, size) if mu else ULT(idx, size)
    off = size * 8 + idx * 8
    return [ok, Not(And(UGE(off, size * 8), ULE(off + 8, size * 16)))]


@model("Types_25_timCopyReflectInfo", ["omit_static_methods"], "every copied member slot lies inside the arena allocation; the size cannot wrap")
def _(mu):
    iF, sF = ZeroExt(48, B("instF", 16)), ZeroExt(48, B("statF", 16))
    iM, sM, k = ZeroExt(32, B("instM", 32)), ZeroExt(32, B("statM", 32)), B("slot")
    size = 40 + (iF + sF + iM + (V(0) if mu else sM)) * 8
    return [ULT(k, iF + sF + iM + sM), Not(And(UGE(size, 40), ULE(40 + k * 8 + 8, size)))]


@model("Types_26_timSatisfiesConstraint", ["accept_early_break"], "true only if every collected bound was scanned, reflectable and free of static methods")
def _(mu):
    n, failed = B("count", 8), Bool("failed")
    bad = [Bool(f"bad{i}") for i in range(4)]
    i = n
    for j in reversed(range(4)):
        i = If(And(ULT(V(j, 8), n), bad[j]), V(j, 8), i)
    res = Not(failed) if mu else And(Not(failed), i == n)
    return [ULE(n, 4), res, Not(And(Not(failed), *[Implies(ULT(V(j, 8), n), Not(bad[j])) for j in range(4)]))]


@model("Types_27_netSockCreate", ["net_type_shift_31", "no_close_on_register_error"], "handle fields round-trip and a failed registration never leaks the fd")
def _(mu):
    fd, nt, ht, reg = B("rawFd", 32), B("netType", 32), B("handleType", 32), B("regErr", 32)
    sh = 31 if mu == "net_type_shift_31" else 32
    h = (ZeroExt(32, ht) << 38) | ((ZeroExt(32, nt) & 0x3F) << sh) | ZeroExt(32, fd)
    trip = And(Extract(31, 0, h) == fd, (LShR(h, 32) & 0x3F) == ZeroExt(32, nt), LShR(h, 38) == ZeroExt(32, ht), h >= 0)
    closed = BoolVal(False) if mu == "no_close_on_register_error" else reg != 0
    return [ULT(nt, 4), ULT(ht, 3), Not(And(trip, Implies(reg != 0, closed)))]


@model("Types_28_stableStackCommitGrow", ["ignore_protect_page"], "the grown stack and its protect page stay inside the reservation")
def _(mu):
    # Integer model; assumes stackBase = reservation + size and that this sum fits UInt64.
    resv, rs, new, page, prot = Int("resv"), Int("resvSize"), Int("newSize"), Int("page"), Bool("protect")
    pg = If(prot, page, 0)
    need = new if mu else new + pg
    base = resv + rs
    top = base - new
    return [resv > 0, rs >= 0, base < 2**64, 0 < new, new <= 2**30, 0 < page, page <= 2**63, need <= rs,
            Not(And(new + pg < 2**64, top - pg >= resv, top <= base))]


@model("Types_29_isStdCoreAnyName", ["eager_reads", "no_null_guard"], "address 0 is rejected before any load; reads stop at the NUL")
def _(mu):
    s, safe, exact = any_name(mu)
    addr = B("nameAddr", 32)
    loads = BoolVal(True) if mu == "no_null_guard" else addr != 0
    return [*s, Not(And(safe, exact, Implies(loads, addr != 0)))]


@model("Types_30_zMccAssignGeneric", ["drop_source_local_check"], "zCopyRefs is reached only when neither non-heap side is thread-local")
def _(mu):
    dh, sh, dl, sl = (Bool(k) for k in ("dstHeap", "srcHeap", "dstLocal", "srcLocal"))
    local = Or(And(Not(dh), dl), BoolVal(False) if mu else And(Not(sh), sl))
    return [Not(local), Not(And(Implies(Not(dh), Not(dl)), Implies(Not(sh), Not(sl))))]


@model("Types_31_zRuntimeHeapShutdown", ["state_not_cleared"], "two sequential shutdowns release state once and destroy the heap at most once, only if owned")
def _(mu):
    s, heap, owned = B("state"), B("heap"), Bool("owned")
    cur, rel, des = s, V(0, 8), V(0, 8)
    for _i in range(2):
        live = cur != 0
        rel = If(live, rel + 1, rel)
        des = If(And(live, heap != 0, owned), des + 1, des)
        cur = cur if mu else If(live, V(0), cur)
    return [Not(And(ULE(rel, 1), ULE(des, 1), Implies(Not(owned), des == 0)))]


@model("Types_32_rtSnapshot", ["eight_byte_pairs"], "payload and every 16-byte root pair lie inside the committed block")
def _(mu):
    size, width, n = ZeroExt(32, B("size", 32)), ZeroExt(32, B("width", 32)), B("n")
    cap = If(UGT(size, width), size, width)
    off = (32 + cap + 7) & ~V(7)
    slots = LShR(size, 3)
    total = off + slots * (8 if mu else 16)
    return [cap != 0, ULT(n, slots), Not(And(ULE(32 + size, off), ULE(off + n * 16 + 16, total)))]


@model("Types_33_rtApiParseLogLevel", ["skip_count_check"], "a level is returned only for exactly one non-space character from vdiwefs")
def _(mu):
    bs, ln = [B(f"b{i}", 8) for i in range(4)], B("rawLen", 8)
    cnt, ch = V(0, 8), V(0, 8)
    for i, b in enumerate(bs):
        use = And(ULT(V(i, 8), ln), b != 32)
        cnt, ch = If(use, cnt + 1, cnt), If(use, b, ch)
    known = Or(*[ch == ord(c) for c in "vdiwefs"])
    level = known if mu else And(cnt == 1, known)
    one = Or(*[And(ULT(V(i, 8), ln), bs[i] == ch, *[Implies(ULT(V(j, 8), ln), bs[j] == 32) for j in range(4) if j != i]) for i in range(4)])
    return [ULE(ln, 4), ln != 0, level, Not(And(known, one))]


@model("Types_34_timNormalizeQualifiedName", ["copy_until_cap"], "terminator and look-ahead read stay inside dst[cap]")
def _(mu):
    n, cap, p2 = B("n"), B("cap"), B("p2")
    step = ULT(n, cap) if mu else ULT(n + 1, cap)
    after = If(step, n + 1, n)
    return [cap != 0, ULE(cap, V(1 << 40)), ULT(n, cap), Not(And(ULT(after, cap), Implies(ULT(p2, after), ULT(p2 + 1, cap))))]


@model("Types_35_timFindTypeInfoByExactName", ["no_retired_slot_check"], "retired (zero) catalog slots are never dereferenced or returned")
def _(mu):
    ti, eq = [B(f"ti{i}") for i in range(4)], [Bool(f"eq{i}") for i in range(4)]
    found, live, safe = V(0), BoolVal(True), []
    for i in range(4):
        deref = live if mu else And(live, ti[i] != 0)
        safe.append(Implies(deref, ti[i] != 0))
        hit = And(deref, eq[i])
        found, live = If(hit, ti[i], found), And(live, Not(hit))
    return [Not(And(*safe, Implies(Not(live), found != 0)))]


@model("Types_36_timFindTypeTemplateByExactName", ["unconditional_reader_exit"], "the reader count is balanced with and without a manager")
def _(mu):
    mgr, r = B("mgr"), B("readers")
    a = If(mgr != 0, r + 1, r)
    return [(a - 1 if mu else If(mgr != 0, a - 1, a)) != r]


@model("Types_37_streamRead", ["ignore_start_failure"], "takeStream runs only on an owned stream; the slot lock is released on every path")
def _(mu):
    owner, state = B("owner"), B("state")
    isRead, skip, armed = Bool("isRead"), Bool("skip"), Bool("armed")
    started = And(state != 0, armed)
    bail = And(owner == 0, Or(isRead, BoolVal(False) if mu else Or(skip, Not(started))))
    owner2 = If(And(owner == 0, started), state, owner)
    return [Not(bail), owner2 == 0]


@model("Types_38_LsdaHeaderView.readCatchTypeInfo", ["no_zero_index_guard"], "each 4- or 8-byte type slot ends at or below the type-table base")
def _(mu):
    base, i, wide = B("base"), B("typeIndex"), Bool("wide")
    slot = base - If(wide, i * 8, i * 4)
    w = If(wide, V(8), V(4))
    return [ULE(i, V(1 << 32)), UGE(base, V(1 << 36)), ULE(base, V(1 << 47)), BoolVal(True) if mu else i != 0, Not(ULE(slot + w, base))]


@model("Types_39_stableStackInit", ["drop_reserved_check", "drop_reservation_check"], "top, protect page and guard stay inside the reservation, guard strictly below the base")
def _(mu):
    # Integer model; a UInt64 power-of-two page is <= 2^63, and base + length must fit UInt64.
    rb, rl, ini, page, res, prot = Int("resvBase"), Int("resvLen"), Int("init"), Int("page"), Int("reserved"), Bool("protect")
    pg = If(prot, page, 0)
    high = rb + rl
    top = high - ini
    c = [rb > 0, rl >= 0, high < 2**64, 0 < page, page <= 2**63, 0 < ini, ini <= 2**30, 0 <= res, res < 2**64]
    if mu != "drop_reservation_check":
        c.append(rl >= ini + pg)
    if mu != "drop_reserved_check":
        c.append(ini > res)
    return c + [Not(And(ini + pg < 2**64, top >= rb, top - pg >= rb, top + res < high))]


@model("Types_40_schedApplyConfigV1", ["no_processor_upper_bound", "no_entry_limit"], "stored processor count is lossless in 1..1024 and at most 256 entries are read")
def _(mu):
    n, cnt, i = B("n"), B("count"), B("i")
    acc = UGT(n, 0) if mu == "no_processor_upper_bound" else And(UGT(n, 0), ULE(n, 1024))
    lim = cnt if mu == "no_entry_limit" else If(UGT(cnt, 256), V(256), cnt)
    st = Extract(31, 0, n)
    return [Not(And(Implies(acc, And(ZeroExt(32, st) == n, ULE(st, 1024))), Implies(ULT(i, lim), ULT(i, 256))))]


@model("Types_41_schedLiveInitCJRuntime", ["no_zero_default", "no_costack_range"], "success publishes procNum >= 1 and a coroutine stack within 64..1048576 KB")
def _(mu):
    g, pn, co, gco, has = B("gProc", 32), B("pn", 32), B("co"), B("gCo"), Bool("hasParam")
    p = If(And(has, pn != 0), pn, g)
    if mu != "no_zero_default":
        p = If(p == 0, V(1, 32), p)
    rej = BoolVal(False) if mu == "no_costack_range" else And(has, co != 0, Or(ULT(co, 64), UGT(co, 1048576)))
    c = If(And(has, co != 0), co, gco)
    return [UGE(gco, 64), ULE(gco, 1048576), Not(rej), Not(And(p != 0, UGE(c, 64), ULE(c, 1048576)))]


@model("Types_42_schedLiveCaptureThreadSnapshot", ["no_maxpcs_guard", "any_state"], "for another thread, a saved PC is written only with capacity and only when it is switched out")
def _(mu):
    mx, buf, st, pc, fp = B("maxPcs"), B("pcsBuf"), B("state", 32), B("savedPc"), B("savedFp")
    PENDING, READY = B("PENDING", 32), B("READY", 32)
    cap = buf != 0 if mu == "no_maxpcs_guard" else And(buf != 0, mx > 0)
    parked = BoolVal(True) if mu == "any_state" else Or(st == PENDING, st == READY)
    w = And(cap, parked, pc != 0, fp != 0)
    return [w, Not(And(buf != 0, mx >= 1, Or(st == PENDING, st == READY), pc != 0))]


@model("Types_43_zClearWeakReferences", ["kept_off_by_one"], "compaction writes never pass the start of an unread stripe; final count <= original")
def _(mu):
    # Inductive step for each of the 8 stripes; survivors <= stripe length is a worker contract.
    count, kept, size = Int("count"), Int("kept"), Int("size")
    bad = []
    for s in range(8):
        b, e = (count * s) / 8, (count * (s + 1)) / 8
        k2 = kept + size + (1 if mu else 0)
        bad.append(And(kept <= b, size <= e - b, Not(And(k2 <= e, k2 <= count))))
    return [0 <= count, count <= 2**32, kept >= 0, size >= 0, Or(*bad)]


@model("Types_44_zStressTriggerRefill", ["no_headroom_guard"], "a stress cycle is requested only with the relocation reserve still free")
def _(mu):
    mx, gran, used, n, cyc = B("max"), B("granule"), B("used"), B("n"), B("cycles")
    lo, pct = gran << 1, LShR(mx, 2)
    res = If(UGT(lo, pct), lo, pct)
    blocked = BoolVal(False) if mu else Or(used == 0, ULE(mx, res), UGE(used + res, mx))
    fire = And(Not(blocked), Or(And((n & 31) == 0, ULT(cyc, 16)), (n & 255) == 0, (n & 3) == 0))
    return [ULE(mx, V(1 << 47)), ULE(gran, V(1 << 30)), ULE(used, mx), fire, Not(And(ULT(used + res, mx), ULT(res, mx), used != 0))]


@model("Types_45_zVerifiedRoot", ["no_checkpoint_floor"], "the walk starts in [start, off] and strictly advances for a non-empty object")
def _(mu):
    start, off, cp, size, k = B("start"), B("off"), B("checkpoint"), B("size"), B("k")
    ok = And(cp != 0, ULE(cp, off)) if mu else And(UGE(cp, start), cp != 0, ULE(cp, off))
    pos = If(ok, cp, start)
    al = V(1) << k
    nxt = pos + ((size + al - 1) & ~(al - 1))
    return [ULE(start, off), ULE(off, V(1 << 46)), size != 0, ULE(size, V(1 << 40)), UGE(k, 3), ULE(k, 21),
            Not(And(UGE(pos, start), ULE(pos, off), UGT(nxt, pos)))]


@model("Types_46_rtApiOsPathBaseName", ["cap_without_nul"], "copied basename and its NUL fit outCap; the source range is inside the path")
def _(mu):
    ln, end, start, cap = B("len"), B("end"), B("start"), B("cap")
    n = end - start
    rej = UGT(n, cap) if mu else UGT(n + 1, cap)
    return [ULE(ln, V(1 << 47)), end != 0, ULE(end, ln), ULE(start, end), UGE(cap, 2), Not(rej), Not(And(ULT(n, cap), ULE(start + n, ln)))]


@model("Types_47_rtApiCStrFindSubstr", ["limit_is_hay_length"], "every haystack read index is below hayLen")
def _(mu):
    hay, nl, beg, i, j = B("hayLen"), B("nLen"), B("begin"), B("i"), B("j")
    lim = hay if mu else hay - nl
    return [ULE(hay, V(1 << 47)), nl != 0, ULE(nl, hay), ULE(beg, hay - nl), UGE(i, beg), ULE(i, lim), ULT(j, nl), Not(ULT(i + j, hay))]


@model("Types_48_rtApiParseFlagFromEnv", ["ignore_last_byte"], "accepts exactly 1, true and TRUE")
def _(mu):
    bs, ln = [B(f"b{i}", 8) for i in range(4)], B("len")
    eq = lambda w, n: And(*[bs[i] == ord(w[i]) for i in range(n)])
    n = 3 if mu else 4
    res = Or(And(ln == 1, eq("1", 1)), And(ln == 4, Or(eq("true", n), eq("TRUE", n))))
    return [res != Or(And(ln == 1, eq("1", 1)), And(ln == 4, eq("true", 4)), And(ln == 4, eq("TRUE", 4)))]


@model("Types_49_rtApiFormatPrettyOrderMathNano", ["prefix_for_seconds", "prefix_without_cap_check"], "n/u/m is emitted only below seconds; all writes stay inside outCap")
def _(mu):
    order, pos, cap = B("order", 32), B("pos"), B("cap")
    g = BoolVal(True) if mu == "prefix_for_seconds" else ULT(order, 3)
    p, q = fmt_pos(pos, cap, 1, g)
    if mu == "prefix_without_cap_check":
        p = q = If(g, pos + 1, pos)
    wrote = p != pos
    return [ULE(order, 3), UGE(cap, 4), ULE(cap, V(1 << 40)), ULT(pos, cap), Not(And(ULT(p, cap), ULT(q, cap), Implies(wrote, order != 3)))]


@model("Types_50_dcNamePath", ["file_number_before_flag"], "without a K<num>_ suffix, both pushed span lengths are non-negative (F5 covers the suffix case)")
def _(mu):
    idx, name, fn, ln = B("idx"), B("nameIdx"), B("fileNext"), B("len")
    flag = name
    lo = name - 1 if mu else name + 1
    return [ULE(ln, V(1 << 32)), ULE(idx, name), UGT(name, 1), ULT(flag, ln), UGE(fn, lo), ULE(fn, ln),
            Not(And(ULE(name - idx, ln), ULE(fn - flag, ln)))]


def run_regressions():
    """F1-F5 are fixed at cjcj-runtime c9732ffd10: the new branch is UNSAT, the old one stays SAT."""
    key = [B(f"k{i}", 8) for i in range(15)]

    def f1(fixed):
        out_ = []
        for name in (b"cjProcessorNum\0", b"cjStackSize\0"):
            used = len(name) if fixed else 5
            hit = And(*[key[i] == name[i] for i in range(used)])
            out_.append(And(hit, Or(*[key[i] != c for i, c in enumerate(name)])))
        return [Or(*out_)]

    regression("F1", f1, "a key matches only when all its bytes and the NUL match")
    w = 68
    v, dg = B("v", w), B("digit", w)

    def f2(fixed):
        accept = ULE(v, UDiv(V(2**64 - 1, w) - dg, V(10, w))) if fixed else BoolVal(True)
        return [ULT(v, V(2**64, w)), ULE(dg, V(9, w)), accept, UGE(v * 10 + dg, V(2**64, w))]

    regression("F2", f2, "an accepted decimal step never wraps UInt64")
    order, pos, cap = B("order", 32), B("pos"), B("outCap")

    def f3(fixed):
        fits = Or(order == 0, ULT(pos + 2, cap))
        prefix = And(UGT(order, 0), fits)
        unit = fits if fixed else BoolVal(True)
        return [ULT(pos, V(1 << 40)), UGT(order, 0), unit, Not(prefix)]

    regression("F3", f3, "a scaled number never keeps its unit after losing its prefix")
    opt = B("optname", 32)

    def f4(fixed):
        translated = opt == 6 if fixed else BoolVal(False)
        return [opt == 6, If(translated, V(0x20, 32), opt) != 0x20]

    regression("F4", f4, "Linux SO_BROADCAST 6 becomes Darwin 0x20")
    flag, nxt, ln = B("flag"), B("next"), B("len")

    def f5(fixed):
        pushed = UGT(nxt, flag + 1) if fixed else nxt != flag + 1
        return [ULT(flag, ln), ULT(ln, V(1 << 40)), ULE(nxt, ln), pushed, UGT(nxt - flag, ln)]

    regression("F5", f5, "the pushed file-number span never wraps or passes the end")


def main():
    ap = argparse.ArgumentParser(description="contract suite for top-50 L0 cjcj-runtime symbols.")
    ap.add_argument("--rt", type=Path, default=Path(os.environ.get("RT_ROOT", DEFAULT_RT)), help="read-only cjcj-runtime checkout")
    args = ap.parse_args()
    t0 = time.monotonic()
    bind_sources(args.rt)
    if not FAILS:
        for m in MODELS:
            run_model(*m)
        run_regressions()
        out(STAT["pos"] >= 50 and STAT["neg"] >= 50, f"coverage floor: {STAT['pos']} theorems, {STAT['neg']} mutants")
    print(f"SUMMARY theorems={STAT['pos']} rejected_mutants={STAT['neg']} fixed_findings={STAT['fixed']} open=0 "
          f"symbols={len(MODELS)} failures={len(FAILS)} elapsed={time.monotonic() - t0:.3f}s")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
