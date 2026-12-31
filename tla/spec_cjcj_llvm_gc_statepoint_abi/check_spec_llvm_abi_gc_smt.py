#!/usr/bin/env python3
"""Bidirectional QF_BV checks for the C ABI classifier and GC metadata.

Each property compares an implementation predicate (transcribed from the
sources named in anchors.json) with a specification predicate:
  soundness     assume /\\ impl /\\ ~spec   is unsat
  completeness  assume /\\ spec /\\ ~impl   is unsat
  witnesses     both truth values of spec are reachable (no vacuous proof)
  mutant        a faulty implementation is told apart from the spec (sat)
`unknown` is a failure.  These are proofs about the transcription.
"""
import sys
import time
sys.dont_write_bytecode = True
from z3 import (And, BitVec, BitVecVal, Bool, BoolVal, Concat, Extract, If, Implies,
                LShR, Not, Or, SignExt, Solver, Sum, UDiv, UGE, UGT, ULE, ULT, URem,
                ZeroExt, get_version_string, sat, unsat)

TIMEOUT_MS = 15000
W = 16


def bv(v, w=W):
    return BitVecVal(v, w)


def query(*cs):
    s = Solver()
    s.set("timeout", 15000)
    s.add(*cs)
    return s.check()


def b2i(b, w=W):
    return If(b, bv(1, w), bv(0, w))


def any_eq(x, vals):
    return Or([x == v for v in vals])


def align_up(x, a):
    return (x + a - 1) & ~(a - 1)


def sysv_memory():
    size = BitVec("size", W)
    offs = [BitVec(f"o{i}", W) for i in range(3)]
    lg = [BitVec(f"lg{i}", W) for i in range(3)]
    dom = [ULE(size, 64)] + [And(ULT(o, size), ULE(l, 3)) for o, l in zip(offs, lg)]
    impl = Or(UGT(size, 16), *[URem(o, bv(1) << l) != 0 for o, l in zip(offs, lg)])
    # psABI 3.2.3: larger than two eightbytes, or some field is unaligned.
    aligned = [And(Implies(l == 1, Extract(0, 0, o) == 0),
                   Implies(l == 2, Extract(1, 0, o) == 0),
                   Implies(l == 3, Extract(2, 0, o) == 0)) for o, l in zip(offs, lg)]
    spec = Not(And(ULE(size, 16), *aligned))
    return dom, impl, spec, UGT(size, 16)


INT, HALF, FLT, DBL = range(4)


def sysv_eightbyte(exclude):
    """Low eightbyte class after Classify's coercion; `exclude` drops the finding."""
    n = 4
    size = BitVec("size", W)
    off = [BitVec(f"o{i}", W) for i in range(n)]
    sz = [BitVec(f"s{i}", W) for i in range(n)]
    kind = [BitVec(f"k{i}", W) for i in range(n)]
    on = [Bool(f"on{i}") for i in range(n)]
    dom = [on[0], off[0] == 0, UGT(size, 8), ULE(size, 16)]
    for i in range(n):
        dom += [ULE(kind[i], 3), any_eq(sz[i], [1, 2, 4, 8]), ULT(off[i], 16),
                URem(off[i], sz[i]) == 0, ULE(off[i] + sz[i], size),
                Implies(kind[i] == HALF, sz[i] == 2), Implies(kind[i] == FLT, sz[i] == 4),
                Implies(kind[i] == DBL, sz[i] == 8)]
        if i:
            dom += [Implies(on[i], on[i - 1]), UGE(off[i], off[i - 1] + sz[i - 1])]
    lo = [And(on[i], ULT(off[i], 8)) for i in range(n)]
    hi = [And(on[i], UGE(off[i], 8)) for i in range(n)]
    dom.append(Or(hi))
    n_lo, n_hi = Sum([b2i(x) for x in lo]), Sum([b2i(x) for x in hi])
    end = bv(0)
    for i in range(n):
        end = If(lo[i], off[i] + sz[i], end)
    has_int = Or([And(lo[i], kind[i] == INT) for i in range(n)])
    has_half = Or([And(lo[i], kind[i] == HALF) for i in range(n)])
    lone = n_lo == 1
    half_vec2 = And(Not(has_int), has_half, Not(lone), ULE(end, 4))
    low_size = If(has_int, If(lone, sz[0], bv(8)),
                  If(has_half, If(lone, bv(2), If(ULE(end, 4), bv(4), bv(8))),
                     If(ULE(end, 4), bv(4), bv(8))))
    hi_int = Or([And(hi[i], kind[i] == INT) for i in range(n)])
    lone_hi_size = bv(0)
    hi_end = bv(0)
    for i in range(n):
        lone_hi_size = If(hi[i], sz[i], lone_hi_size)
        hi_end = If(hi[i], off[i] + sz[i] - 8, hi_end)
    extent = If(hi_int, size - 8, hi_end)
    hi_align = If(n_hi == 1, lone_hi_size,
                  If(ULE(extent, 1), bv(1), If(ULE(extent, 2), bv(2),
                     If(ULE(extent, 4), bv(4), bv(8)))))
    widen = align_up(low_size, hi_align) != 8
    scalar_fp = And(Not(has_int), Or(lone, Not(has_half)))
    # widened scalar FP becomes double; every other widened type becomes i64
    impl_integer = If(widen, Not(scalar_fp), has_int)
    finding = And(half_vec2, widen)
    # psABI merge: INTEGER wins, otherwise the eightbyte is SSE.
    spec_integer = Not(And([Implies(lo[i], kind[i] != INT) for i in range(n)]))
    if exclude:
        return dom + [Not(finding)], impl_integer, spec_integer, If(widen, BoolVal(True), has_int)
    return dom, impl_integer != spec_integer, finding, BoolVal(False)


def register_exhaustion():
    n = 4
    g = [BitVec(f"g{i}", W) for i in range(n)]
    f = [BitVec(f"f{i}", W) for i in range(n)]
    sret = Bool("sret")
    dom = [And(ULE(g[i], 2), ULE(f[i], 2), UGE(g[i] + f[i], 1), ULE(g[i] + f[i], 2)) for i in range(n)]

    def run(leak):
        ir, fr = If(sret, bv(5), bv(6)), bv(8)
        ok = None
        for i in range(n):
            ok = Not(Or(UGT(g[i], ir), UGT(f[i], fr)))
            eat_g = If(ULE(g[i], ir), g[i], ir) if leak else bv(0)
            ir, fr = If(ok, ir - g[i], ir - eat_g), If(ok, fr - f[i], fr)
        return ok
    placed = []
    for i in range(n):
        ug = b2i(sret) + Sum([bv(0)] + [If(p, g[j], bv(0)) for j, p in enumerate(placed)])
        uf = Sum([bv(0)] + [If(p, f[j], bv(0)) for j, p in enumerate(placed)])
        placed.append(And(ULE(ug + g[i], 6), ULE(uf + f[i], 8)))
    return dom, run(False), placed[-1], run(True)


def win64_direct():
    s = BitVec("size", 32)
    return ([s != 0], any_eq(s, [1, 2, 4, 8]), And(ULE(s, 8), s & (s - 1) == 0), ULE(s, 8))


def aapcs64_registers():
    size, al, ngrn, x = (BitVec(v, W) for v in ("size", "align", "ngrn", "x"))
    darwin = Bool("darwin")
    dom = [UGE(size, 1), ULE(size, 16), any_eq(al, [1, 2, 4, 8, 16]), URem(size, al) == 0,
           ULE(ngrn, 8), ULT(x, 16)]
    pair = And(UGT(size, 8), ULT(al, 16))                      # [2 x i64]
    bits = align_up(size, bv(8)) * 8                           # i64 / i128
    count = If(pair, bv(2), UDiv(bits, bv(64)))

    def member(even):
        start = If(And(even, Not(darwin)), align_up(ngrn, bv(2)), ngrn)
        return And(ULE(start + count, 8), UGE(x, start), ULT(x, start + count))
    impl = member(And(Not(pair), bits == 128))
    # AAPCS64 C.10-C.12 (Darwin has no even-register rule)
    need = If(UGT(size, 8), bv(2), bv(1))
    first = ngrn + If(And(al == 16, Not(darwin), Extract(0, 0, ngrn) == 1), bv(1), bv(0))
    spec = And(ULE(first + need, 8), Or(x == first, And(need == 2, x == first + 1)))
    return dom, impl, spec, member(BoolVal(False))


def hfa():
    n = 5
    off = [BitVec(f"o{i}", W) for i in range(n)]
    kind = [BitVec(f"k{i}", W) for i in range(n)]
    cnt, size = BitVec("cnt", W), BitVec("size", W)

    def width(k):
        return If(k == HALF, bv(2), If(k == FLT, bv(4), bv(8)))
    dom = [UGE(cnt, 1), ULE(cnt, n), ULE(size, 64), off[0] == 0]
    for i in range(n):
        act = UGT(cnt, i)
        dom += [ULE(kind[i], 3), ULE(off[i], 64), Implies(act, ULE(off[i] + width(kind[i]), size))]
        if i:
            dom.append(Implies(act, UGE(off[i], off[i - 1] + width(kind[i - 1]))))
    same = And(kind[0] != INT, *[Implies(UGT(cnt, i), kind[i] == kind[0]) for i in range(1, n)])
    impl = And(ULE(cnt, 4), same, size == cnt * width(kind[0]))
    e = width(kind[0])
    packed = And([Implies(UGT(cnt, i), off[i] == bv(i) * e) for i in range(n)])
    tail = And([Implies(cnt == i + 1, size == off[i] + e) for i in range(n)])
    spec = And(Not(UGT(cnt, 4)), same, packed, tail)
    return dom, impl, spec, And(ULE(cnt, 4), same)


def wasm_singleton():
    cnt, size, al, s = (BitVec(v, W) for v in ("cnt", "size", "align", "scalar"))
    dom = [UGE(cnt, 1), ULE(cnt, 8), any_eq(s, [1, 2, 4, 8]), any_eq(al, [1, 2, 4, 8, 16, 32]),
           ULE(size, 256), URem(size, al) == 0, UGE(size, s)]
    # BasicCABI: one scalar leaf and no padding.  The align clause must be redundant.
    return dom, And(cnt == 1, size == s, ULE(al, s)), And(cnt == 1, size == s), cnt == 1


def bool_extension():
    b, r = BitVec("b", 1), BitVec("r", 32)
    return ([], r == ZeroExt(24, ZeroExt(7, b)), r == If(b == 1, bv(1, 32), bv(0, 32)),
            r == SignExt(24, SignExt(7, b)))


def eightbyte_packing():
    a, b = BitVec("a", 32), BitVec("b", 32)
    lo, hi = BitVec("lo", 64), BitVec("hi", 64)
    v = BitVec("v", 128)
    impl = And(lo == (ZeroExt(32, a) | (ZeroExt(32, b) << 32)),
               lo == Extract(63, 0, v), hi == Extract(127, 64, v))
    spec = And(Extract(31, 0, lo) == a, Extract(63, 32, lo) == b, Concat(hi, lo) == v)
    bad = And(lo == (SignExt(32, a) | (ZeroExt(32, b) << 32)),
              lo == Extract(63, 0, v), hi == Extract(127, 64, v))
    return [], impl, spec, bad


def field_offset():
    o, lg, x = (BitVec(v, W) for v in ("o", "lg", "x"))
    packed = Bool("packed")
    a = If(packed, bv(1), bv(1) << lg)
    dom = [ULE(o, 4096), ULE(lg, 5), ULE(x, 8192)]
    return (dom, x == align_up(o, a), And(UGE(x, o), ULT(x, o + a), URem(x, a) == 0),
            x == align_up(o, bv(1) << lg))


def bitmap(P):
    n, N = 3, 32
    k = BitVec("k", N)
    off = [BitVec(f"o{i}", N) for i in range(n)]
    ref = [Bool(f"r{i}") for i in range(n)]
    dom = [ULT(k, 32)] + [And(ULT(o, 32 * P), URem(o, bv(P, N)) == 0) for o in off]

    def build(p):
        m = bv(0, N)
        for o, r in zip(off, ref):
            m = m | If(r, bv(1, N) << UDiv(o, bv(p, N)), bv(0, N))
        return Extract(0, 0, LShR(m, k)) == 1
    spec = Or([And(r, o == k * P) for o, r in zip(off, ref)])
    return dom, build(P), spec, build(12 - P)


def slot_count(P):
    size, k = BitVec("size", 32), BitVec("k", 32)
    dom = [ULE(size, 1 << 20), ULE(k, 1 << 20)]
    return (dom, ULT(k, UDiv(size + P - 1, bv(P, 32))), ULT(k * P, size),
            ULT(k, UDiv(size, bv(P, 32))))


def inline_tag():
    length, bits = BitVec("len", 64), BitVec("bits", 64)
    is32 = Bool("is32")
    tag = bv(1 << 63, 64)
    dom = [UGE(length, 1), ULE(length, 64)]
    mask = If(length == 64, bv(2 ** 64 - 1, 64), (bv(1, 64) << length) - 1)
    # Inline form is usable iff the tag fits the pointer and no slot bit aliases it.
    spec = And(Not(is32), mask & tag == 0)
    return dom + [bits & ~mask == 0], And(ULT(length, 64), Not(is32)), spec, Not(is32)


def gv_body():
    n, x = BitVec("n", 32), BitVec("x", 32)
    dom = [ULE(n, 1 << 24), ULE(x, 1 << 24)]
    pad = n + URem(8 - URem(n, bv(8, 32)), bv(8, 32))
    return dom, x == UDiv(pad, bv(8, 32)), And(UGE(x * 8, n), ULT(x * 8, n + 8)), x == UDiv(n, bv(8, 32))


def stack_slot(S, C):
    m, a, b = (BitVec(v, 32) for v in ("max", "a", "b"))
    dom = [ULE(m, 1 << 14), ULE(a, m), ULE(b, m)] + [URem(m - o, bv(S, 32)) == 0 for o in (a, b)]

    def pos(o, s):
        i = UDiv(m - o, bv(s, 32))
        return UDiv(i, bv(C, 32)), URem(i, bv(C, 32))

    def same(s):
        (c1, b1), (c2, b2) = pos(a, s), pos(b, s)
        return And(c1 == c2, b1 == b2)
    return dom, same(S), a == b, same(2 * S)


def statepoint_pairs(pre):
    """RefPairs built by pushing only recordable operands, then pairing neighbours."""
    ops = [BitVec(f"p{i}", 8) for i in range(4)]
    rec = [Bool(f"rec{i}") for i in range(4)]
    qb, qd = BitVec("qb", 8), BitVec("qd", 8)
    dom = [ops[i] != ops[j] for i in range(4) for j in range(i)] + [Or(rec)]
    paired = And(rec[0] == rec[1], rec[2] == rec[3])
    if pre:
        dom.append(paired)
    pos = [Sum([bv(0, 8)] + [b2i(rec[j], 8) for j in range(i)]) for i in range(4)]
    total = Sum([b2i(r, 8) for r in rec])

    def at(p):
        v = bv(0, 8)
        for i in range(4):
            v = If(And(rec[i], pos[i] == p), ops[i], v)
        return v
    impl = Or([And(UGE(total, 2 * s + 2), qb == at(2 * s), qd == at(2 * s + 1)) for s in range(2)])
    spec = Or([And(rec[2 * s], rec[2 * s + 1], qb == ops[2 * s], qd == ops[2 * s + 1])
               for s in range(2)])
    swapped = Or([And(UGE(total, 2 * s + 2), qb == at(2 * s + 1), qd == at(2 * s)) for s in range(2)])
    return dom, impl, spec, swapped


def relocation():
    b, d, nb, size = (BitVec(v, 20) for v in ("b", "d", "nb", "size"))
    lim = 1 << 16
    dom = [ULE(v, lim) for v in (b, d, nb, size)] + [UGE(b, 64), UGE(nb, 64)]
    nd = nb + (d - b)
    inside = And(UGE(d, b), ULT(d, b + size))
    return dom, And(nd - nb == d - b, UGE(nd, nb), ULT(nd, nb + size), ULE(nd, 2 * lim)), inside, \
        And(UGE(d, nb), ULT(d, nb + size))


def frame_size_mov():
    v, r = BitVec("v", 32), BitVec("r", 32)
    lo = ZeroExt(16, Extract(15, 0, v))
    full = If(UGE(v, 1 << 16), Concat(Extract(31, 16, v), Extract(15, 0, lo)), lo)
    return [], r == full, r == v, r == lo


PROPS = [
    ("sysv.memory_class", sysv_memory()),
    ("sysv.low_eightbyte_class_except_finding", sysv_eightbyte(True)),
    ("sysv.mismatch_iff_half_pair_finding", sysv_eightbyte(False)),
    ("sysv.all_or_nothing_registers_with_sret", register_exhaustion()),
    ("win64.direct_iff_power_of_two_le_8", win64_direct()),
    ("aapcs64_darwin.gpr_assignment_align16", aapcs64_registers()),
    ("aapcs64.hfa", hfa()),
    ("wasm32.singleton_scalar", wasm_singleton()),
    ("abi.bool_zero_extension", bool_extension()),
    ("abi.i32x2_and_i128_packing", eightbyte_packing()),
    ("layout.natural_and_packed_offset", field_offset()),
    ("gctib.bitmap_wasm32_P4", bitmap(4)),
    ("gctib.bitmap_native_P8", bitmap(8)),
    ("gctib.slot_count_P4", slot_count(4)),
    ("gctib.slot_count_P8", slot_count(8)),
    ("gctib.inline_tag_bit63", inline_tag()),
    ("gctib.gv_body_size", gv_body()),
    ("stackmap.slot_injective_S8_C64", stack_slot(8, 64)),
    ("stackmap.slot_injective_S8_C31", stack_slot(8, 31)),
    ("stackmap.slot_injective_S4_C31", stack_slot(4, 31)),
    ("statepoint.base_derived_pairs", statepoint_pairs(True)),
    ("statepoint.derived_relocation", relocation()),
    ("aarch64.frame_size_movz_movk", frame_size_mov()),
]


def main():
    t0 = time.time()
    bad = proofs = witnesses = controls = 0
    for name, (dom, impl, spec, mutant) in PROPS:
        t = time.time()
        got = [query(*dom, impl, Not(spec)), query(*dom, spec, Not(impl)),
               query(*dom, spec), query(*dom, Not(spec)), query(*dom, mutant != spec)]
        ok = got == [unsat, unsat, sat, sat, sat]
        proofs += (got[0] == unsat) + (got[1] == unsat)
        witnesses += (got[2] == sat) + (got[3] == sat)
        controls += got[4] == sat
        bad += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] smt {name}: sound={got[0]} complete={got[1]} "
              f"witness={got[2]}/{got[3]} mutant={got[4]} ({time.time() - t:.2f}s)")
    # The pairing proof needs "base and derived are recordable together".
    dom, impl, spec, _ = statepoint_pairs(False)
    r = query(*dom, impl != spec)
    ok = r == sat
    controls += ok
    bad += not ok
    print(f"[{'PASS' if ok else 'FAIL'}] smt statepoint.pairing_precondition_is_necessary: {r}")
    print(f"SMT proofs={proofs} witnesses={witnesses} negative_controls={controls} "
          f"failures={bad} z3={get_version_string()} time={time.time() - t0:.2f}s")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
