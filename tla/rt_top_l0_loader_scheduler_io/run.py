#!/usr/bin/env python3
"""contract suite: the next 50 highest-decision-point L0 symbols of cjcj-runtime.

Read-only against RT_ROOT (default repos/cjcj-runtime, or --rt).
Each symbol has one UNSAT theorem over a hand-written abstraction of its source
and one or more SAT mutants of that abstraction. Callee behaviour enters as an
explicit assumption. Models are bound to source by the patterns in anchors.json;
they are not extracted from it. F1..F8 are SAT witnesses for defects; each one
encodes the source condition by hand and is not an execution of the runtime.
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
    And, Array, BitVec, BitVecSort, BitVecVal, Bool, BoolVal, Distinct, Extract, Float16, Float32, If, Implies, Int, IntVal,
    LShR, Not, Or, RNE, Solver, Store, Sum, UGE, UGT, ULE, ULT, URem, Xor, ZeroExt, fpBVToFP, fpToFP, sat, unsat,
)

HERE = Path(__file__).resolve().parent
DEFAULT_RT = "repos/cjcj-runtime"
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


@model("Runtime_01_dmIsQualified", ["no_more_guard", "digit_accepted"], "accepts only with input left, and never a digit (primitive codes are letters, assumed)")
def _(mu):
    ch, more, prim = B("ch", 8), Bool("more"), Bool("prim")
    digit = And(UGE(ch, 48), ULE(ch, 57))
    hit = Or(prim, *[ch == ord(c) for c in "CRFNTPAkVG"])
    if mu == "digit_accepted":
        hit = Or(hit, ch == 48)
    got = hit if mu == "no_more_guard" else And(more, hit)
    return [Implies(prim, Not(digit)), got, Not(And(more, Not(digit)))]


@model("Runtime_02_ehStubFrameType", ["interpreter_before_runtime"], "interpreter kinds need no stub match; UNKNOWN means nothing matched")
def _(mu):
    codes = (14, 5, 6, 3, 8, 9, 4)
    st = [Bool(f"stub{i}") for i in range(7)]
    interp, c2i, i2i, i2n = (Bool(x) for x in ("interp", "c2i", "i2i", "i2n"))
    ik = If(c2i, V(11, 32), If(i2i, V(12, 32), If(i2n, V(13, 32), V(10, 32))))
    r = If(interp, ik, V(0, 32))
    for i in reversed(range(7)):
        r = If(st[i], V(codes[i], 32), r)
        if mu and i == 6:
            r = If(interp, ik, r)
    none = Not(Or(*st))
    return [Not(And((And(UGE(r, 10), ULE(r, 13))) == And(none, interp), (r == 0) == And(none, Not(interp))))]


@model("Runtime_03_loaderRunPendingInitializers", ["no_clamp"], "every drained queue index stays inside the 256-entry stack copy")
def _(mu):
    cnt, c = B("pendingCount"), B("c")
    n = cnt if mu else If(UGT(cnt, 256), V(256), cnt)
    return [ULT(c, n), Not(ULT(c, 256))]


@model("Runtime_04_loaderRegisterLibrarySymbol", ["no_full_check", "count_not_bumped"], "the slot written is below 4096 and is covered by the published count")
def _(mu):
    cnt, free = B("cnt"), B("freeIdx")
    append = free == 4096
    ok = BoolVal(True) if mu == "no_full_check" else Or(Not(append), ULT(cnt, 4096))
    idx = If(append, cnt, free)
    new = cnt if mu == "count_not_bumped" else If(append, cnt + 1, cnt)
    return [ULE(cnt, 4096), Or(append, ULT(free, cnt)), ok, Not(And(ULT(idx, 4096), ULT(idx, new), ULE(new, 4096)))]


@model("Runtime_05_loaderBoxFieldValue", ["unpin_only_on_success"], "pin and unpin balance on every path, including a failed box allocation")
def _(mu):
    obj, size, heap, box = B("obj"), B("fieldSize"), Bool("isHeap"), B("box")
    pin = And(obj != 0, size != 0, heap)
    unpin = And(pin, box != 0) if mu else pin
    copies = And(box != 0, size != 0)
    return [Not(And(pin == unpin, Implies(And(copies, heap, obj != 0), pin)))]


@model("Runtime_06_tiRangesBuild", ["no_wrap_filter", "keep_first_end", "skip_sort"], "merged output has the same members as the input and does not overlap")
def _(mu):
    top = 2**64
    b, z, x = [Int("b0"), Int("b1")], [Int("s0"), Int("s1")], Int("x")
    e = [If(b[i] + z[i] >= top, b[i] + z[i] - top, b[i] + z[i]) for i in range(2)]
    cons = [x >= 0, x < top]
    for i in range(2):
        cons += [b[i] >= 0, b[i] < top, z[i] > 0, z[i] < top]
        if mu != "no_wrap_filter":
            cons.append(b[i] <= top - 1 - z[i])
    if mu != "skip_sort":
        cons.append(Or(b[0] < b[1], And(b[0] == b[1], e[0] <= e[1])))
    m = b[1] < e[0]
    e0 = e[0] if mu == "keep_first_end" else If(And(m, e[1] > e[0]), e[1], e[0])
    ins = Or(*[And(x >= b[i], x < b[i] + z[i]) for i in range(2)])
    outs = Or(And(x >= b[0], x < e0), And(Not(m), x >= b[1], x < e[1]))
    return cons + [Not(And(outs == ins, Or(m, b[1] >= e0)))]


@model("Runtime_07_timResolveGenericTypeFromArgs", ["inclusive_arg_scan", "no_length_cap"], "argument reads stay below argLen; the 256-word scratch array is never overrun")
def _(mu):
    i, alen, j, raw = B("i"), B("argLen"), B("j"), B("rawLen", 16)
    n = ZeroExt(48, raw)
    hit = ULE(i, alen) if mu == "inclusive_arg_scan" else ULT(i, alen)
    cap = BoolVal(True) if mu == "no_length_cap" else ULE(n, 256)
    return [ULE(alen, 65536), hit, n != 0, cap, ULT(j, n), Not(And(ULT(i, alen), ULE(j * 8 + 8, V(2048))))]


@model("Runtime_08_TimBoundList_add", ["no_growth", "same_size_growth"], "the appended word lies inside the mapping and count*8 <= bytes is preserved")
def _(mu):
    cnt, by = B("count"), B("bytes")
    grow = cnt * 8 == by
    size = If(by == 0, V(4096), by if mu == "same_size_growth" else by * 2)
    nb = by if mu == "no_growth" else If(grow, size, by)
    return [ULE(by, V(1 << 40)), by & 4095 == 0, ULE(cnt, V(1 << 37)), ULE(cnt * 8, by), Not(ULE(cnt * 8 + 8, nb))]


def small_words(n, mu, k_bad):
    return [(k, UGT(n, 8 * k + 8) if (mu and k == k_bad) else (n == 64 if k == 7 else UGE(n, 8 * k + 8))) for k in range(8)]


@model("Runtime_09_rawMemZero", ["strict_40_threshold", "no_alignment_gate"], "the unrolled path writes exactly [dst, dst+bytes)")
def _(mu):
    n, x = B("bytes"), B("x")
    ws = small_words(n, mu == "strict_40_threshold", 4)
    wrote = Or(*[And(c, UGE(x, 8 * k), ULT(x, 8 * k + 8)) for k, c in ws if k], ULT(x, 8))
    gate = BoolVal(True) if mu == "no_alignment_gate" else n & 7 == 0
    return [n != 0, ULE(n, 64), gate, Not(wrote == ULT(x, n))]


@model("Runtime_10_rawMemCopy", ["overlapping_regions", "wrong_word_24"], "for disjoint regions no earlier store hits a later load, and word k is loaded from offset k")
def _(mu):
    d, s, n, i, j = (Int(x) for x in ("dstWord", "srcWord", "words", "i", "j"))
    off = If(j == 3, 2, j) if mu == "wrong_word_24" else j
    dis = [] if mu == "overlapping_regions" else [Or(d + n <= s, s + n <= d)]
    return [d >= 0, s >= 0, d != s, n >= 1, n <= 8, i >= 0, i < j, j < n, *dis, Not(And(d + i != s + off, off == j))]


@model("Runtime_11_ioUringRegisterBufRing", ["no_flag_bytes", "non_power_of_two"], "descriptor slots and per-buffer flags fit in count*17 bytes, and fills hit distinct slots")
def _(mu):
    c, t, a = B("count"), B("tail"), B("a")
    by = c * (16 if mu == "no_flag_bytes" else 17)
    p2 = BoolVal(True) if mu == "non_power_of_two" else c & (c - 1) == 0
    slot, other = (t & (c - 1)) * 16, (a & (c - 1)) * 16
    return [c != 0, ULE(c, 32768), p2, ULT(t, c), ULT(a, c), a != t, Not(And(ULE(slot + 16, c * 16), ULT(c * 16 + t, by), slot != other))]


@model("Runtime_12_workerRing", ["leak_on_state_oom", "leak_on_submit_error"], "a created ring is either installed or destroyed")
def _(mu):
    made, sub, st = Bool("created"), Bool("submitOk"), Bool("stateOk")
    d1 = BoolVal(False) if mu == "leak_on_submit_error" else And(made, Not(sub))
    d2 = BoolVal(False) if mu == "leak_on_state_oom" else And(made, sub, Not(st))
    inst = And(made, sub, st)
    return [made, Not(Xor(inst, Or(d1, d2)))]


@model("Runtime_13_ioUringAllocFixedBufferPool", ["u32_total", "slab_leak"], "pool size is exact and at most 1 GiB; a failed registration releases the slab")
def _(mu):
    c, s, reg, slab = B("count", 32), B("stride", 32), Bool("registered"), Bool("slabOk")
    exact = ZeroExt(32, c) * ZeroExt(32, s)
    tot = ZeroExt(32, c * s) if mu == "u32_total" else exact
    rel = BoolVal(False) if mu == "slab_leak" else And(slab, Not(reg))
    return [c != 0, ULE(c, 1024), s != 0, tot != 0, ULE(tot, V(0x40000000)), slab,
            Not(And(tot == exact, Xor(reg, rel)))]


@model("Runtime_14_netSockRecvfromNonBlock", ["return_without_drop", "length_from_null"], "the fd reference is dropped once and the length pointer is always valid")
def _(mu):
    frm, sa, dummy, ok, e = B("from"), B("saSlot"), B("dummyAddr"), Bool("ok"), B("errno", 32)
    sp = If(And(frm != 0, sa != 0), sa, V(0))
    lp = frm + 8 if mu == "length_from_null" else If(sp != 0, frm + 8, dummy)
    leave = Or(ok, e != 4)
    drops = If(And(Not(ok), e == 11), 0, 1) if mu == "return_without_drop" else If(leave, 1, 0)
    return [dummy != 0, leave, Not(And(drops == 1, Or(lp == dummy, And(frm != 0, lp == frm + 8))))]


@model("Runtime_15_schedPlatformHook", ["native_without_hook", "error_as_zero"], "native calls run only with a hook installed; signal failures return all ones")
def _(mu):
    hook, sig, ok = B("workerHook"), Bool("isSignalOp"), Bool("sysOk")
    native = sig if mu == "native_without_hook" else And(hook != 0, sig)
    r = V(0) if mu == "error_as_zero" else If(ok, V(0), V(2**64 - 1))
    return [native, Not(And(hook != 0, (r == 0) == ok))]


@model("Runtime_16_inject", ["drop_overflow", "no_half_clamp"], "global prefix, local batch and overflow add up to n; the local batch is at most 256")
def _(mu):
    n, idle, cop, own, dflt = B("n"), B("idle"), B("copied"), Bool("owned"), Bool("default")
    h0 = If(dflt, LShR(n + 1, 1), V(0))
    half = h0 if mu == "no_half_clamp" else If(UGT(h0, 256), V(256), h0)
    pre = If(own, If(ULT(n - half, idle), n - half, idle), n)
    c = If(ULT(pre, n), cop, V(0))
    rest = V(0) if mu == "drop_overflow" else If(ULT(pre + c, n), n - pre - c, V(0))
    fits = Implies(And(own, UGE(idle, n)), ULE(n - pre, 256))
    return [n != 0, ULE(n, V(1 << 32)), ULE(idle, 4096), ULE(cop, n - pre), Not(And(pre + c + rest == n, fits))]


@model("Runtime_17_schedCaptureStackPcs", ["no_room_for_pair", "allow_self_link"], "both frame words lie below high and the walk moves strictly up")
def _(mu):
    fp, hi, nx = B("fp"), B("high"), B("nextFp")
    stop = UGE(fp, hi) if mu == "no_room_for_pair" else Or(UGE(fp, hi), ULT(hi - fp, 16))
    end = Or(ULT(nx, fp) if mu == "allow_self_link" else ULE(nx, fp), UGT(nx - fp, V(0x400000)))
    return [fp != 0, hi != 0, ULE(hi, V(1 << 48)), Not(stop), Not(end), Not(And(ULE(fp + 16, hi), UGT(nx, fp)))]


@model("Runtime_18_schedCollectStoppedSnapshots", ["count_above_capacity", "short_pc_pool"], "name and pc regions of every record stay inside the single allocation")
def _(mu):
    cap, cnt, i = Int("capacity"), Int("count"), Int("i")
    total = cap * (48 + 32 + (32 if mu == "short_pc_pool" else 64) * 8)
    lim = BoolVal(True) if mu == "count_above_capacity" else cnt <= cap
    return [cap > 0, lim, i >= 0, i < cnt,
            Not(And(cnt * 48 + i * 32 + 32 <= cnt * 80, cnt * 80 + i * 512 + 512 <= total))]


@model("Runtime_19___truncsfhf2", ["ties_round_up", "late_infinity"], "matches IEEE round-to-nearest-even binary32 to binary16 for every non-NaN input")
def _(mu):
    x = B("x", 32)
    sign, a = LShR(x, 16) & 0x8000, x & 0x7FFFFFFF
    sh = V(126, 32) - LShR(a, 23)
    m = (a & 0x7FFFFF) | 0x800000
    odd = lambda v: BoolVal(True) if mu == "ties_round_up" else v & 1 != 0
    h1, r1, mid = LShR(m, sh), m & ((V(1, 32) << sh) - 1), V(1, 32) << (sh - 1)
    sub = h1 + If(Or(UGT(r1, mid), And(r1 == mid, odd(h1))), V(1, 32), V(0, 32))
    h2, r2 = LShR(a, 13) - (112 << 10), a & 0x1FFF
    nor = h2 + If(Or(UGT(r2, 0x1000), And(r2 == 0x1000, odd(h2))), V(1, 32), V(0, 32))
    top = 0x48000000 if mu == "late_infinity" else 0x477FF000
    r = sign | If(UGE(a, 0x7F800000), V(0x7C00, 32), If(UGE(a, top), V(0x7C00, 32),
                  If(ULT(a, 0x38800000), If(ULT(a, 0x33000000), V(0, 32), sub), nor)))
    want = fpToFP(RNE(), fpBVToFP(x, Float32()), Float16())
    return [ULE(a, 0x7F800000), Not(fpBVToFP(Extract(15, 0, r), Float16()) == want)]


@model("Runtime_20_findExtData", ["tail_without_target_check"], "an entry past the class chain is returned only when it targets the type")
def _(mu):
    n = 4
    chain = B("chain", 32)
    nul, tgt, prov = ([Bool(f"{p}{i}") for i in range(n)] for p in ("null", "targets", "provides"))
    live, bad = BoolVal(True), BoolVal(False)
    for i in range(n):
        past = UGE(V(i, 32), chain)
        go = And(live, Not(nul[i]))
        if not mu:
            go = And(go, Not(And(past, Not(tgt[i]))))
        bad = Or(bad, And(go, prov[i], past, Not(tgt[i])))
        live = And(go, Not(prov[i]))
    return [bad]


@model("Runtime_21_p3WaitWordThunk", ["wrapping_deadline", "sleep_past_deadline"], "the deadline never precedes the start and every sleep is positive")
def _(mu):
    now0, d, now = B("now0"), B("delta"), B("now")
    mx = V(2**64 - 1)
    dl = now0 + d if mu == "wrapping_deadline" else If(UGT(d, mx - now0), mx, now0 + d)
    reach = BoolVal(True) if mu == "sleep_past_deadline" else ULT(now, dl)
    return [ULE(d, V(2**63 - 2)), UGE(now, now0), Not(And(UGE(dl, now0), Implies(reach, And(UGT(dl, now), ULE(dl - now, d)))))]


@model("Runtime_22_zRunJob", ["carriers_fall_through", "mark_base_off_by_one"], "each of the 13 jobs reaches its own worker with generation 0 or 1")
def _(mu):
    j = B("job", 32)
    isin = lambda *k: Or(*[j == v for v in k])
    car = BoolVal(False) if mu == "carriers_fall_through" else j == 7
    w = If(j == 1, 1, If(isin(2, 3), 2, If(j == 13, 3, If(isin(11, 12), 4, If(j == 6, 5, If(j == 10, 6, If(car, 7, If(isin(8, 9), 8, 9))))))))
    gen = If(isin(2, 3), j - (3 if mu == "mark_base_off_by_one" else 2), If(isin(8, 9), j - 8, V(0, 32)))
    return [UGE(j, 1), ULE(j, 13), Not(And((w == 9) == isin(4, 5), ULE(gen, 1)))]


@model("Runtime_23_zFollowArray", ["no_small_array_guard", "unclamped_last_chunk"], "head and chunks tile [start,end); each chunk length fits the 28-bit field")
def _(mu):
    s, e, pos = B("start"), B("end"), B("pos")
    ch = V(8192)
    first = (s + 1 + ch - 1) & ~(ch - 1)
    nxt = pos + ch if mu == "unclamped_last_chunk" else If(ULT(e - pos, ch), e, pos + ch)
    g = UGT(e, s) if mu == "no_small_array_guard" else And(UGT(e, s), UGT(e - s, ch))
    return [ULE(e, V(1 << 45)), g, UGE(pos, first), Or(ULT(pos, e), pos == first), pos & 8191 == 0,
            Not(And(ULT(first, e), UGT(nxt, pos), ULE(nxt, e), ULT(LShR(nxt - pos, 3), V(1 << 28))))]


@model("Runtime_24_zMccWriteGeneric", ["mask_to_32_bits"], "the local-copy length equals size for every 64-bit size")
def _(mu):
    size = B("size")
    return [size != 0, (size & 0xFFFFFFFF if mu else size) != size]


@model("Runtime_25_zMccReadGeneric", ["require_both_local", "tag_kept_for_native"], "the direct copy never sees a non-heap local side or a tagged native source")
def _(mu):
    dh, sk, dl, sl, tag = Bool("dstHeap"), B("srcKind"), Bool("dstLocal"), Bool("srcLocal"), Bool("tagged")
    a, b = And(Not(dh), dl), And(sk != 1, sl)
    local = And(a, b) if mu == "require_both_local" else Or(a, b)
    still = tag if mu == "tag_kept_for_native" else And(tag, sk != 2)
    return [ULE(sk, 2), Implies(tag, sk == 2), Not(local), Not(And(Not(a), Not(b), Not(still)))]


@model("Runtime_26_zMccArrayCopyRef", ["always_forward", "larger_size"], "overlapping copy behaves like memmove and stays inside both arrays (3 slots, aligned)")
def _(mu):
    mem = Array("mem", BitVecSort(8), BitVecSort(64))
    d, s, ds, ss, j = B("dst", 8), B("src", 8), B("dstWords", 8), B("srcWords", 8), B("j", 8)
    n = If(ULT(ss, ds), ds, ss) if mu == "larger_size" else If(ULT(ss, ds), ss, ds)
    back = BoolVal(False) if mu == "always_forward" else And(UGT(d, s), ULT(d - s, n))
    cur = mem
    for i in range(3):
        ix = If(back, n - 1 - i, V(i, 8))
        cur = If(UGT(n, i), Store(cur, d + ix, cur[s + ix]), cur)
    return [ULT(d, 100), ULT(s, 100), d != s, ULE(ds, 3), ULE(ss, 3), n != 0, ULT(j, n),
            Not(And(cur[d + j] == mem[s + j], ULT(j, ds), ULT(j, ss)))]


@model("Runtime_27_apiScratchAcquire", ["second_mask_reuses_low_slots", "claims_busy_bit"], "a claimed slot was free, lies in the 128-slot area, and is unique per mask bit")
def _(mu):
    m0, b0, b1 = B("mask0"), B("bit0"), B("bit1")
    free = BoolVal(True) if mu == "claims_busy_bit" else m0 & (V(1) << b0) == 0
    o0 = 4096 + b0 * 128
    o1 = 4096 + (b1 if mu == "second_mask_reuses_low_slots" else 64 + b1) * 128
    return [ULT(b0, 64), ULT(b1, 64), free,
            Not(And(m0 | (V(1) << b0) != m0, o0 != o1, ULE(o0 + 128, 4096 + 16384), ULE(o1 + 128, 4096 + 16384)))]


@model("Runtime_28_rtApiIsPosNumber", ["bare_plus", "colon_is_digit"], "accepted text is an optional '+' followed by at least one digit, digits only")
def _(mu):
    n = 4
    ln, c = B("len", 8), [B(f"c{i}", 8) for i in range(n)]
    plus = c[0] == 43
    top = 58 if mu == "colon_is_digit" else 57
    st = If(plus, V(1, 8), V(0, 8))
    ok = And(*[Implies(And(UGE(V(i, 8), st), ULT(V(i, 8), ln)), And(UGE(c[i], 48), ULE(c[i], top))) for i in range(n)])
    if mu != "bare_plus":
        ok = And(ok, Or(*[And(UGE(V(i, 8), st), ULT(V(i, 8), ln), c[i] != 48) for i in range(n)]))
    isd = [And(UGE(x, 48), ULE(x, 57)) for x in c]
    want = Or(*[And(ULT(V(i, 8), ln), isd[i]) for i in range(n)])
    only = And(*[Implies(ULT(V(i, 8), ln), Or(isd[i], And(plus, i == 0))) for i in range(n)])
    return [ln != 0, ULE(ln, n), ok, Not(And(want, only))]


@model("Runtime_29_rtApiFormatPrettyU64", ["unchecked_comma", "unchecked_digit"], "each digit/comma step leaves room for the terminating NUL")
def _(mu):
    i, cap, rem = B("outIdx"), B("outCap"), B("remDigits")
    g = BoolVal(True) if mu == "unchecked_digit" else ULT(i + 1, cap)
    a, r = i + 1, rem - 1
    com = And(r != 0, URem(r, V(3)) == 0, BoolVal(True) if mu == "unchecked_comma" else ULT(a + 1, cap))
    return [UGE(cap, 2), ULE(cap, V(1 << 32)), ULT(i, cap), rem != 0, ULE(rem, 20), g, Not(ULT(If(com, a + 1, a), cap))]


@model("Runtime_30_dmPackageName", ["npos_not_excluded"], "the ':' split slices stay inside the package name")
def _(mu):
    ln, pos = B("len"), B("pos")
    npos = V(2**64 - 1)
    g = UGT(ln - pos, 1) if mu else And(pos != npos, UGT(ln - pos, 1))
    return [ULE(ln, V(1 << 32)), Or(pos == npos, ULT(pos, ln)), g, Not(And(ULE(pos, ln), ULE(ln - pos, ln)))]


@model("Runtime_31_dmParamTypes", ["leading_comma", "comma_after_failure"], "n printed parameters carry exactly n-1 separators, also after a decoding failure")
def _(mu):
    more, ok = [Bool(f"more{i}") for i in range(4)], [Bool(f"ok{i}") for i in range(4)]
    live, n, c = BoolVal(True), IntVal(0), IntVal(0)
    for i in range(4):
        go = And(live, more[i], ok[i])
        sep = And(live, more[i]) if mu == "comma_after_failure" else go
        c = If(And(sep, BoolVal(True) if mu == "leading_comma" else n > 0), c + 1, c)
        n = If(go, n + 1, n)
        live = go
    return [Not(c == If(n > 0, n - 1, 0))]


@model("Runtime_32_ehDescribeLiteFrames", ["partial_record_read"], "each 24-byte lite record read ends at or before limit and len never underflows")
def _(mu):
    # Linear integers: 64-bit 24 * k stalls Z3 4.13. The goal also proves that no UInt64 operation wraps,
    # so the integer and UInt64 readings agree.
    b, k, lim = Int("begin"), Int("k"), Int("limit")
    fr, ln = b + 24 * k, lim - b - 24 * k
    go = ln != 0 if mu else And(ln >= 24, fr <= lim - 24)
    no_wrap = [And(x >= 0, x < 1 << 64) for x in (24 * k, fr, lim - b, ln, lim - 24, fr + 24, ln - 24)]
    return [b > 0, b <= lim, lim <= 1 << 48, lim >= 24, k >= 0, k <= 1 << 40, 24 * k <= lim - b, go,
            Not(And(fr + 24 <= lim, *no_wrap))]


@model("Runtime_33_edTargetMatchesTi", ["zero_uuid_matches", "null_target_generic"], "a match needs pointer identity or an equal non-zero uuid")
def _(mu):
    argn, src, tgt, ti, us, ut = B("argNum", 32), B("sourceGeneric"), B("target"), B("ti"), B("uuidSelf", 32), B("uuidTarget", 32)
    nz = BoolVal(True) if mu == "zero_uuid_matches" else us != 0
    u = And(nz, us == ut)
    plain = Or(tgt == ti, u)
    nn = BoolVal(True) if mu == "null_target_generic" else And(src != 0, tgt != 0)
    hit = If(argn == 0, plain, And(nn, Or(src == tgt, u)))
    key = If(argn == 0, ti, src)
    return [ti != 0, Implies(tgt == 0, ut == 0), hit, Not(And(key != 0, tgt != 0, Or(key == tgt, And(us != 0, us == ut))))]


@model("Runtime_34_ringEnvMode", ["mismatch_not_sticky", "longer_value_accepted"], "a mode is returned only for the exact entry CJCJ_IO_URING=<one byte>")
def _(mu):
    key = b"CJCJ_IO_URING="
    s = [B(f"b{i}", 8) for i in range(17)]
    pos, mode, done, bad = V(0, 8), V(0, 8), BoolVal(False), BoolVal(False)
    for i, b in enumerate(s):
        accept = UGE(pos, 15) if mu == "longer_value_accepted" else pos == 15
        spec = And(i == 15, *[s[k] == key[k] for k in range(14)], mode == s[14])
        bad = Or(bad, And(Not(done), b == 0, accept, Not(spec)))
        done = Or(done, b == 0)
        miss = And(ULT(pos, 14), Not(Or(*[And(pos == k, b == key[k]) for k in range(14)])))
        mode = If(And(Not(miss), pos == 14), b, mode)
        pos = If(miss, pos + 1 if mu == "mismatch_not_sticky" else V(16, 8), pos + 1)
    return [bad]


@model("Runtime_35_ioUringDrainCqes", ["unchecked_buffer_id", "ignore_max_out"], "outputs stay below maxOut and only in-range buffer ids set an ownership flag")
def _(mu):
    h, t, mx, i, bid, c = (B(x, 32) for x in ("head", "tail", "maxOut", "i", "bufferId", "count"))
    rdy = t - h
    n = rdy if mu == "ignore_max_out" else If(ULT(rdy, mx), rdy, mx)
    g = BoolVal(True) if mu == "unchecked_buffer_id" else ULT(bid, c)
    off = ZeroExt(32, c) * 16 + ZeroExt(32, bid)
    return [ULE(c, 32768), c != 0, ULE(rdy, 4096), ULT(i, n), g,
            Not(And(ULT(i, mx), ULE(n, rdy), ULT(off, ZeroExt(32, c) * 17)))]


@model("Runtime_36_takeStream", ["ignore_user_length", "offset_not_advanced"], "a partial read stays in the user buffer and its pool entry, and keeps pos+left")
def _(mu):
    ln, left, pos, i = B("len"), B("left"), B("pos"), B("id")
    n = left if mu == "ignore_user_length" else If(ULT(ln, left), ln, left)
    np = pos if mu == "offset_not_advanced" else pos + n
    back = LShR((V(0x80000) + i * 16) - 0x80000, 4)
    return [ULT(i, 256), ULE(left, 2048), ULE(pos + left, 2048), ULE(pos, 2048), ln != 0, ULE(ln, V(1 << 32)),
            Not(And(ULE(n, ln), back == i, ULE(back * 2048 + pos + n, 0x80000), np + (left - n) == pos + left))]


@model("Runtime_37_noteReadMiss", ["overwrite_owned_stream", "arm_without_nodrop"], "stream flags change only for an unowned stream on a forced, NODROP-capable ring")
def _(mu):
    tab, forced, sup, nodrop, ens, st, own = (Bool(x) for x in ("hasTable", "forced", "supported", "nodrop", "ensured", "slot", "owned"))
    nd = BoolVal(True) if mu == "arm_without_nodrop" else nodrop
    w = And(Or(tab, And(forced, sup, nd, ens)), st, BoolVal(True) if mu == "overwrite_owned_stream" else Not(own))
    return [w, Not(And(Not(own), Or(tab, And(forced, sup, nodrop))))]


@model("Runtime_38_netDarwinSockAddrFromLinux", ["no_unix_clamp", "wrapping_length_byte"], "bytes written fit dstCap and sockaddr_un; sa_len saturates at 255")
def _(mu):
    sl, cap, fam = B("srcLen", 32), B("dstCap", 32), B("family", 16)
    un = Extract(7, 0, fam) == 1
    n = sl if mu == "no_unix_clamp" else If(And(un, UGT(sl, 106)), V(106, 32), sl)
    b = Extract(7, 0, n) if mu == "wrapping_length_byte" else If(UGT(n, 255), V(255, 8), Extract(7, 0, n))
    return [fam != 10, UGE(sl, 2), UGE(cap, sl), Not(And(ULE(n, cap), Implies(un, ULE(n, 106)), ZeroExt(24, b) == If(UGT(n, 255), V(255, 32), n)))]


@model("Runtime_39_netPalPoll", ["floor_to_ms", "retry_with_full_timeout"], "below 2^31 ms the poll never ends early and rounds up by under 1 ms (F2 covers the rest)")
def _(mu):
    q, r, el = Int("q"), Int("r"), Int("elapsed")
    t = q * 1000000 + r
    ms = q if mu == "floor_to_ms" else If(r != 0, q + 1, q)
    left = t if mu == "retry_with_full_timeout" else t - el
    return [q >= 0, r >= 0, r < 1000000, t > 0, ms <= 0x7FFFFFFF, el >= 0, el < t,
            Not(And(ms * 1000000 >= t, ms * 1000000 - t < 1000000, left > 0, el + left == t))]


@model("Runtime_40_sendNonBlockPinned", ["fallback_as_errno"], "ring results become a byte count or -1 with a real errno; FALLBACK is never surfaced")
def _(mu):
    rc = B("rc", 32)
    fb = V(-2147483647, 32)
    use = BoolVal(True) if mu else rc != fb
    ret, err = If(rc >= 0, rc, V(-1, 32)), If(rc >= 0, V(0, 32), -rc)
    return [Or(rc >= -4095, rc == fb), use, Not(And(ret >= -1, err >= 0, err <= 4095))]


@model("Runtime_41_ownedProcessor", ["skip_state_check", "skip_thread_backlink"], "a returned processor is RUNNING, on this schedule, and bound to this thread")
def _(mu):
    proc, ps, sch, pt, thr, st = (B(x) for x in ("proc", "procSchedule", "sch", "procThread", "thr", "state"))
    c = [proc != 0, thr != 0, ps == sch]
    if mu != "skip_thread_backlink":
        c.append(pt == thr)
    if mu != "skip_state_check":
        c.append(st == 1)
    return [*c, Not(And(ps == sch, pt == thr, st == 1))]


@model("Runtime_42_schedLiveScheduleStart", ["load_then_store"], "of two concurrent starters at most one enters the scheduler loop")
def _(mu):
    s0, a_first = B("state0", 32), Bool("aFirst")
    after = If(s0 == 0, V(1, 32), s0)
    oa = s0 if mu else If(a_first, s0, after)
    ob = s0 if mu else If(a_first, after, s0)
    return [And(oa == 0, ob == 0)]


@model("Runtime_43_scheduleStopMode", ["join_self", "stale_thread_id"], "thread0 is joined only if it is another thread, and its id is then cleared")
def _(mu):
    t0, me = B("osTid"), B("selfTid")
    join = t0 != 0 if mu == "join_self" else And(t0 != 0, t0 != me)
    after = t0 if mu == "stale_thread_id" else If(join, V(0), t0)
    return [Not(And(Implies(join, t0 != me), Implies(join, after == 0)))]


@model("Runtime_44_schedLiveVerifyThreadLocalDataLayout", ["field_omitted"], "a passing check pins all eleven field offsets")
def _(mu):
    want = [0, 8, 16, 24, 32, 40, 48, 56, 64, 72, 96]
    off = [B(f"off{i}") for i in range(11)]
    got = [off[i] == w for i, w in enumerate(want) if not (mu and i == 6)]
    return [*got, Or(*[off[i] != w for i, w in enumerate(want)])]


@model("Runtime_45_darwinEpollPwaitCompat", ["cap_ignores_max", "nsec_from_total_ms"], "events fit the caller array and the 32-entry stack buffer; the timespec is normalized and exact")
def _(mu):
    mx, n, sec, rem = Int("maxEvents"), Int("n"), Int("sec"), Int("rem")
    cap = IntVal(32) if mu == "cap_ignores_max" else If(mx > 32, 32, mx)
    ms = sec * 1000 + rem
    ns = (ms if mu == "nsec_from_total_ms" else rem) * 1000000
    return [mx > 0, n >= 0, n <= cap, sec >= 0, rem >= 0, rem < 1000,
            Not(And(n <= mx, n <= 32, ns < 1000000000, sec * 1000000000 + ns == ms * 1000000))]


@model("Runtime_46_checkHeaderAndIsLeaf", ["varray_component_is_leaf", "weakref_is_leaf"], "a healthy object called a leaf holds no references")
def _(mu):
    arr, weak, cref, cvar, cflag, flag = (Bool(x) for x in ("isRawArray", "isWeakRef", "compIsRef", "compIsVArray", "compHasRef", "hasRef"))
    v = BoolVal(True) if mu == "varray_component_is_leaf" else Not(cvar)
    leaf = If(arr, And(Not(cref), v, Not(cflag)), And(Not(flag), BoolVal(True) if mu == "weakref_is_leaf" else Not(weak)))
    may = If(arr, Or(cref, cvar, cflag), Or(weak, flag))
    return [Not(And(arr, weak)), leaf, may]


@model("Runtime_47_buildInstName", ["one_byte_short", "separator_not_counted"], "the computed size covers name, brackets, commas and NUL for up to three arguments")
def _(mu):
    tt, argc, ls = Int("ttLen"), Int("argc"), [Int(f"len{i}") for i in range(3)]
    named = [Bool(f"named{i}") for i in range(3)]
    n = tt + (2 if mu == "one_byte_short" else 3)
    pos = tt + 1
    for i in range(3):
        n = n + If(argc > i, If(named[i], ls[i] + (0 if mu == "separator_not_counted" else 1), 2), 0)
        pos = pos + If(argc > i, (1 if i else 0) + If(named[i], ls[i], 0), 0)
    return [tt >= 0, argc >= 0, argc <= 3, *[x >= 0 for x in ls], Not(pos + 2 <= n)]


@model("Runtime_48_cjw_init_static_generic_tis", ["overwrite_existing", "null_source_generic"], "an existing extension table is preserved and a null source generic is never read")
def _(mu):
    old, sg, new, gen = B("oldExt", 32), B("sourceGeneric", 32), B("ttExt", 32), Bool("isGeneric")
    w = And(BoolVal(True) if mu == "overwrite_existing" else old == 0, gen, BoolVal(True) if mu == "null_source_generic" else sg != 0)
    return [Not(And(Implies(old != 0, If(w, new, old) == old), Implies(w, sg != 0)))]


@model("Runtime_49_ZColorState_isValidPointer", ["alignment_ignored", "two_remap_bits"], "valid means one remap bit, one young bit, one old/finalizable bit, clean reserved bits, aligned address")
def _(mu):
    v, hb = B("value"), B("heapBase")
    p2 = lambda x: And(x != 0, x & (x - 1) == 0)
    load = v & 0xF000
    ym, om, rm = v & 0x300, v & 0xCC0, v & 0x30
    body = [p2(v & (hb << 16))] + ([] if mu == "alignment_ignored" else [LShR(v, 16) & 7 == 0])
    ok = And(v != 0, Implies(v & ~V(0xFFF0) != 0, And(*body)), load != 0 if mu == "two_remap_bits" else p2(load), p2(ym), p2(om),
             rm != 0, ym | om | rm == v & 0xFF0, v & 0xF == 0)
    bits = lambda x, ks: Sum(*[If(Extract(k, k, x) == 1, 1, 0) for k in ks])
    return [p2(hb), ULT(hb, V(1 << 47)), ok,
            Not(And(bits(v, range(12, 16)) == 1, bits(v, (8, 9)) == 1, bits(v, (6, 7, 10, 11)) == 1, v & 0xF == 0, LShR(v, 16) & 7 == 0))]


@model("Runtime_50_zTryCopyRef", ["skip_store_bad_check", "keep_color_for_plain"], "heap slots receive a store-good or null word; plain slots receive an uncolored address")
def _(mu):
    raw, good, bad, lbad, null = B("raw"), B("storeGood"), B("storeBad"), B("loadBad"), B("colorNull")
    dh, sp = Bool("dstHeap"), Bool("srcPlain")
    az = LShR(raw, 16) == 0
    fail_h = BoolVal(False) if mu == "skip_store_bad_check" else And(Not(sp), Not(az), raw & bad != 0)
    vh = If(sp, If(raw == 0, null, (raw << 16) | good), If(az, null, raw))
    vp = raw if mu == "keep_color_for_plain" else LShR(raw, 16)
    val = If(dh, vh, vp)
    return [ULT(good, 65536), ULT(bad, 65536), ULT(null, 65536), good & bad == 0, null & bad == 0, Implies(Not(dh), Not(sp)),
            Implies(sp, ULT(raw, V(1 << 47))), If(dh, Not(fail_h), raw & lbad == 0),
            Not(If(dh, val & bad == 0, ULT(val, V(1 << 48))))]


def regression(fid, build, text):
    """A repaired defect: the landed code admits no violation, the code before the fix does."""
    r, m = solve(build(False))
    STAT["fixed"] += r == unsat
    out(r == unsat, f"{fid}/fixed: z3 {str(r).upper()} - {text if r == unsat else show(m)}")
    r, m = solve(build(True))
    STAT["neg"] += r == sat
    out(r == sat, f"{fid}/neg:before_fix: z3 {str(r).upper()} - {show(m)}")


def run_regressions():
    """F1-F8, repaired in cjcj-runtime c9732ffd10. finding_lines pins the repaired source."""
    def f1(old):
        oom, dup, ret, live = Bool("arenaFull"), B("dupName"), B("ret"), Bool("entryLive")
        done = BoolVal(True) if old else dup != 0
        return [Implies(oom, dup == 0), ret == If(done, V(1), V(0)), live == done, live, Not(And(ret == 1, dup != 0))]
    regression("F1", f1, "an entry is published only with a non-null name; a full arena returns 0")

    def f2(old):
        limit, start, end = Int("timeoutMs"), Int("elapsedBefore"), Int("elapsedAfter")
        rest = limit - start
        ms = If(rest > 0x7FFFFFFF, 0x7FFFFFFF, rest)
        # poll expired: at least ms passed. The clamped wait polls again unless the deadline has passed.
        expired = BoolVal(True) if old else Or(ms != 0x7FFFFFFF, end >= limit)
        return [start >= 0, start < limit, limit < 2**63, end >= start + ms, expired, end < limit]
    regression("F2", f2, "expiry is reported only once the whole timeout has passed, for every clamped wait")

    def f3(old):
        m0, m1, num, shown = B("mask0"), B("mask1"), B("number"), B("shown")
        full = V(2**64 - 1)
        busy = And(m0 == full, m1 == full) if old else BoolVal(False)
        k = B("digitIndex")
        size = V(24)  # VArray<UInt64, $3> on the stack
        return [shown == If(busy, V(0), num), ULT(k, 20), Not(And(shown == num, ULT(k, size)))]
    regression("F3", f3, "output never depends on shared scratch slots, and 20 digits fit the 24-byte stack buffer")

    def f4(old):
        s0, a_first = B("state", 32), Bool("aFirst")
        after = If(s0 == 0, V(1, 32), s0)
        first, second = s0 == 0, after == 0
        a = If(a_first, first, second)
        b = If(a_first, second, first)
        # Before the fix the monitor was created after a plain INIT load, ahead of the CAS.
        create_a, create_b = (s0 == 0, s0 == 0) if old else (a, b)
        return [And(create_a, create_b)]
    regression("F4", f4, "only the starter that wins INIT -> RUNNING creates the monitor thread")

    def f5(old):
        claim, step, finish, purge = Int("claim"), Int("initStep"), Int("finish"), Int("unloadPurge")
        waits = BoolVal(True) if old else Not(And(claim < purge, purge < finish))
        kept = BoolVal(True) if old else claim < purge
        return [claim >= 0, claim < step, step < finish, purge >= 0, Distinct(claim, step, finish, purge),
                waits, kept, purge < step]
    regression("F5", f5, "an unload by another thread cannot purge an image between its claim and its last initializer")

    def f6(old):
        c, ln = [B(f"c{i}", 8) for i in range(4)], B("len", 8)
        used = [And(ULT(V(i, 8), ln), Not(And(i == 0, c[0] == 43))) for i in range(4)]
        digits = And(*[Implies(u, And(UGE(x, 48), ULE(x, 57))) for u, x in zip(used, c)])
        seen = BoolVal(False)
        for u, x in zip(used, c):
            seen = Or(seen, And(u, x != 48))
        value = V(0)
        for u, x in zip(used, c):
            value = If(u, value * 10 + ZeroExt(56, x - 48), value)
        accepted = And(digits, Or(*used), Not(And(ln == 1, c[0] == 48)) if old else seen)
        return [UGE(ln, 1), ULE(ln, 4), accepted, value == 0]
    regression("F6", f6, "accepted text of up to four characters has a value above zero; +0 and 00 are rejected")

    def f7(old):
        src, first_nul = B("srcLen", 32), B("firstNul", 32)
        keep = If(UGT(src, 106), V(106, 32), src)
        # No NUL in the kept bytes and a non-zero byte after them: the path itself is longer than sun_path.
        cut = And(ULT(keep, src), UGT(first_nul, keep))
        sent = BoolVal(True) if old else Not(cut)
        return [UGT(src, 2), ULE(src, 110), UGE(first_nul, 3), ULE(first_nul, src), sent, UGT(first_nul, keep)]
    regression("F7", f7, "an AF_UNIX path longer than sun_path is refused, never shortened")

    def f8(old):
        size = B("size")
        return [(size & 0xFFFFFFFF if old else size) != size]
    regression("F8", f8, "a local copy receives the full 64-bit size")


def main():
    ap = argparse.ArgumentParser(description="contract suite for next top-50 L0 cjcj-runtime symbols.")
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
