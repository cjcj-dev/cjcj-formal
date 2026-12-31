#!/usr/bin/env python3
"""Z3 proofs (Soundness + Completeness + negative controls) for the 5ef09e7d
SwissTable HashMap SWAR arithmetic and the overlapping-word String.== path.

prove(...)   : the negated claim must be UNSAT.
control(...) : a deliberately broken variant must be SAT (the check has teeth).
Every query runs with timeout=15000 ms; `unknown` is a failure.

Trusted (not proved here): the vectorCompare32 intrinsic is axiomatised as
"returns 32 iff the two 32-byte windows are equal, reading exactly those bytes";
little-endian readU32LE/readU64LE follow their source (byte i at bit 8*i).
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import z3
from z3 import (And, BitVec, BitVecs, BitVecVal, BoolVal, Concat, Exists, Extract, ForAll, If,
                Implies, Int, Ints, LShR, Not, Or, UGE, UGT, ULE, ULT, ZeroExt)

sys.dont_write_bytecode = True
TIMEOUT_MS = 15000
if z3.get_version()[:3] < (4, 13, 3):
    raise SystemExit(f"Z3 >= 4.13.3 required, found {z3.get_version_string()}")

STATS = {"soundness": 0, "completeness": 0, "control": 0, "exhaustive": 0}
VERBOSE = False


def _check(*cs):
    s = z3.Solver()
    s.set("timeout", TIMEOUT_MS)
    s.add(*cs)
    return s.check(), s


def prove(cat, name, claim, *hyps):
    if hyps:                                    # reject vacuous proofs
        r, _ = _check(*hyps)
        if r != z3.sat:
            raise AssertionError(f"[{cat}] {name}: hypotheses are not satisfiable ({r})")
    r, s = _check(*hyps, Not(claim))
    if r != z3.unsat:
        raise AssertionError(f"[{cat}] {name}: expected unsat, got {r}"
                             + (f"\n  counterexample: {s.model()}" if r == z3.sat else ""))
    STATS[cat] += 1
    if VERBOSE:
        print(f"    proved [{cat}] {name}")


def control(name, claim, *hyps):
    r, s = _check(*hyps, Not(claim))
    if r != z3.sat:
        raise AssertionError(f"[control] {name}: broken variant not refuted ({r})")
    STATS["control"] += 1
    if VERBOSE:
        print(f"    refuted [control] {name}")


def concrete(cat, name, ok):
    """Finite exhaustive evaluation in Python (not a solver query); counted separately."""
    if not ok:
        raise AssertionError(f"[{cat}] {name}: exhaustive evaluation failed")
    STATS["exhaustive"] += 1


# ----------------------------------------------------------- source constants
def load_constants(root: Path) -> dict:
    src = (root / "stdlib/libs/std/collection/hash_map.cj").read_text(encoding="utf-8")
    out = {}
    for n in ("CTRL_EMPTY", "CTRL_DELETED", "SWAR_ONES", "SWAR_HIGH", "SWAR_LANE_MUL",
              "HASHMAP_MIN_CAPACITY", "HASHMAP_MAX_CAPACITY", "HASHMAP_MAX_LOAD_LIMIT"):
        m = re.search(rf"const {n}: U?Int64 = (0x[0-9A-Fa-f_]+|\d+)", src)
        if not m:
            raise AssertionError(f"constant {n} not found in hash_map.cj")
        out[n] = int(m.group(1).replace("_", ""), 0)
    return out


def bv(x, w=64):
    return BitVecVal(x, w)


def lane(w, i):
    return Extract(8 * i + 7, 8 * i, w)


# ------------------------------------------------------------ 1. SWAR lemmas
def check_swar(C):
    ONES, HIGH, MUL = bv(C["SWAR_ONES"]), bv(C["SWAR_HIGH"]), C["SWAR_LANE_MUL"]
    EM, DE = bv(C["CTRL_EMPTY"], 8), bv(C["CTRL_DELETED"], 8)
    word, h, mask = BitVecs("word h mask", 64)
    tag64 = LShR(h, 1) & 0x7F
    tag = Extract(7, 0, tag64)
    splat = tag64 * ONES

    def match_h2(w, sp):
        x = w ^ sp
        return (x - ONES) & ~x & HIGH

    def match_empty(w):
        return w & ~(w << 1) & HIGH

    def has_empty2(a, b):
        return ((a & ~(a << 1)) | (b & ~(b << 1))) & HIGH != 0

    dom = [Or(ULE(lane(word, i), 0x7F), lane(word, i) == EM, lane(word, i) == DE) for i in range(8)]
    x8 = BitVec("raw", 64)
    mixed = ((x8 ^ LShR(x8, 32)) * bv(0x9E3779B97F4A7C15)) | 1

    prove("soundness", "h2Tag is 7-bit, disjoint from EMPTY/DELETED", And(ULE(tag64, 0x7F), tag != EM, tag != DE))
    prove("soundness", "mixHash sets the live bit, so hash 0 (erased) never matches", And(mixed & 1 == 1, mixed != 0))
    for i in range(8):
        prove("soundness", f"splat lane {i} == h2Tag", lane(splat, i) == tag)
        m = match_h2(word, splat)
        hit = lane(m, i) == 0x80
        prove("completeness", f"matchH2 no false negative, lane {i}", Implies(lane(word, i) == tag, hit))
        prove("soundness", f"matchH2 never flags EMPTY/DELETED, lane {i}",
              Implies(lane(word, i) & 0x80 != 0, lane(m, i) == 0))
        below = BoolVal(True) if i == 0 else Extract(8 * i - 1, 0, m) == 0
        prove("soundness", f"matchH2 lowest flagged lane {i} is a true match",
              Implies(And(hit, below), lane(word, i) == tag))
        if i:
            prove("soundness", f"matchH2 false positive in lane {i} only as 0x01 above a flagged lane",
                  Implies(And(hit, lane(word, i) != tag),
                          And(lane(word, i) ^ tag == 1, lane(m, i - 1) == 0x80)))
        prove("soundness", f"matchEmpty exact, lane {i} (<=)",
              Implies(lane(match_empty(word), i) != 0, lane(word, i) == EM), *dom)
        prove("completeness", f"matchEmpty exact, lane {i} (=>)",
              Implies(lane(word, i) == EM, lane(match_empty(word), i) == 0x80), *dom)
        prove("soundness", f"matchEmptyOrDeleted exact, lane {i}",
              (lane(word & HIGH, i) == 0x80) == Or(lane(word, i) == EM, lane(word, i) == DE), *dom)
        # swarFirstLane: isolate step symbolic, multiply step evaluated for the 8 isolated values
        lo = BoolVal(True) if i == 0 else Extract(8 * i - 1, 0, mask) == 0
        hy = [mask & ~HIGH == 0, lane(mask, i) == 0x80, lo]
        prove("soundness", f"firstLane isolates lane {i}", LShR(mask & (0 - mask), 7) == bv(1 << (8 * i)), *hy)
        concrete("completeness", f"firstLane De Bruijn lane {i}",
                 (((1 << (8 * i)) * MUL) & (2 ** 64 - 1)) >> 56 == i)
        prove("completeness", f"m &= m-1 clears exactly lane {i}",
              mask & (mask - 1) == mask & ~bv(0x80 << (8 * i)), *hy)
    for nm, mk in (("matchH2", match_h2(word, splat)), ("matchEmpty", match_empty(word)), ("emptyOrDeleted", word & HIGH)):
        prove("soundness", f"{nm} mask is within SWAR_HIGH", mk & ~HIGH == 0)
    w1 = BitVec("w1", 64)
    dom1 = [Or(ULE(lane(w1, i), 0x7F), lane(w1, i) == EM, lane(w1, i) == DE) for i in range(8)]
    anyE = Or(*[lane(v, i) == EM for v in (word, w1) for i in range(8)])
    prove("soundness", "hasEmpty2 => some EMPTY byte", Implies(has_empty2(word, w1), anyE), *dom, *dom1)
    prove("completeness", "some EMPTY byte => hasEmpty2", Implies(anyE, has_empty2(word, w1)), *dom, *dom1)
    # cap == 8: word 1 is the constant all-EMPTY sentinel
    prove("soundness", "cap==8 sentinel word never matches H2", match_h2(HIGH, splat) == 0)
    prove("completeness", "cap==8 sentinel makes every group-0 probe terminate", has_empty2(word, HIGH), *dom)
    idx, t = BitVecs("idx t", 64)
    prove("soundness", "cap==8 slot writes stay in ctrl word 0", idx >> 3 == 0, ULT(idx, 8))
    occ = sum([If(ULE(lane(word, i), 0x7F), 1, 0) for i in range(8)])
    prove("completeness", "cap==8 count<6 => a free lane exists (firstLane guarded)", word & HIGH != 0, *dom, occ < 6)
    for i in range(8):
        sh = bv(8 * i)
        nw = (word & ~(bv(0xFF) << sh)) | (t << sh)
        prove("soundness", f"writeCtrlByte lane {i} writes tag and frames the rest",
              And(lane(nw, i) == Extract(7, 0, t), *[lane(nw, j) == lane(word, j) for j in range(8) if j != i]),
              ULE(t, 0xFF))
    # controls
    m = match_h2(word, splat)
    control("matchH2 claimed exact (documented borrow false positive)",
            And(*[Implies(lane(m, i) == 0x80, lane(word, i) == tag) for i in range(8)]), *dom)
    control("matchEmpty exact without the ctrl-byte domain",
            And(*[Implies(lane(match_empty(word), i) != 0, lane(word, i) == EM) for i in range(8)]))
    control("matchEmpty without ~(w<<1) confuses DELETED",
            And(*[Implies(lane(word & HIGH, i) != 0, lane(word, i) == EM) for i in range(8)]), *dom)
    control("8-bit h2Tag collides with EMPTY", Extract(7, 0, LShR(h, 1) & 0xFF) != EM)
    control("isolate with mask & (mask-1) instead of -mask",
            LShR(mask & (mask - 1), 7) == 1, mask & ~HIGH == 0, lane(mask, 0) == 0x80)


# ---------------------------------------------- 2. index bounds and probing
def shift_for_cap(cap):
    s, c = 64, cap
    for b in (32, 16, 8, 4, 2):
        if c >= 1 << b:
            s -= b
            c >>= b
    return s - 1 if c >= 2 else s


def check_probing(C):
    h, g, i = BitVecs("h g i", 64)
    lane_v = BitVec("lane", 64)
    for k in range(3, 62):                      # every constructible capacity 2^3 .. 2^61
        cap = 1 << k
        nw = 2 if cap == 8 else cap >> 3
        shift = 63 if cap == 8 else shift_for_cap(cap) + 3
        msk = 0 if cap == 8 else nw - 2
        concrete("soundness", f"shiftForCap(2^{k})", shift_for_cap(cap) == 64 - k and shift <= 63)
        g2 = LShR(h, shift & 63) & msk
        prove("soundness", f"home word pair in bounds, cap 2^{k}", And(g2 & 1 == 0, ULT(g2 + 1, nw)))
        if cap >= 16:
            prove("soundness", f"slot index < cap, cap 2^{k}",
                  And(ULT((g2 << 3) | lane_v, cap), ULT(((g2 << 3) + 8) | lane_v, cap)), ULT(lane_v, 8))
            # step2 += 2; g2 = (g2 + step2) & mask  refines  g' = (g + i + 1) mod numGroups
            ng = cap >> 4
            prove("completeness", f"probe step refines the triangular step, cap 2^{k}",
                  ((2 * g) + (2 * i + 2)) & msk == 2 * ((g + i + 1) & (ng - 1)), ULT(g, ng), ULT(i, ng))
    # T(a) == T(b) mod p  =>  a == b.  2*(T(b)-T(a)) = (b-a)(a+b+1); exactly one factor is odd.
    a, b, y, t, q = Ints("a b y t q")
    prove("completeness", "triangular: exactly one of (b-a),(a+b+1) is odd", ((b - a) % 2 == 1) != ((a + b + 1) % 2 == 1))
    prove("completeness", "triangular: x odd (x=2a+1, q=a*y) and 2 | x*y => 2 | y", y % 2 == 0, 2 * q + y == 2 * t)
    p = Int("p")
    prove("completeness", "triangular: both factors lie strictly inside (0, 2p)",
          And(b - a > 0, b - a < 2 * p, a + b + 1 > 0, a + b + 1 < 2 * p), 0 <= a, a < b, b < p)
    for k in range(1, 7):
        n = 1 << k
        A, B = BitVecs("A B", 2 * k + 2)
        tri = lambda v: LShR(v * (v + 1), 1) & (n - 1)
        prove("completeness", f"triangular probe injective mod 2^{k}", A == B, ULT(A, n), ULT(B, n), tri(A) == tri(B))
    concrete("completeness", "triangular probe visits every group exhaustively, 2^0..2^16",
             all(len({(j * (j + 1) // 2) & ((1 << k) - 1) for j in range(1 << k)}) == 1 << k for k in range(17)))
    A, B = BitVecs("A B", 16)
    control("triangular probe modulo 6 groups", A == B, ULT(A, 6), ULT(B, 6),
            z3.URem(LShR(A * (A + 1), 1), 6) == z3.URem(LShR(B * (B + 1), 1), 6))
    control("constant stride of 2 groups", A == B, ULT(A, 8), ULT(B, 8), (2 * A) & 7 == (2 * B) & 7)
    control("home index without g2Mask on cap 16", ULT(LShR(h, 60) + 1, 2))


# --------------------------------------------- 3. capacity / load accounting
def check_accounting(C):
    n = BitVec("n", 64)
    r = Int("r")
    for k in range(3, 62):
        v = n
        for s in (1, 2, 4, 8, 16, 32):
            v = v | (v >> s)
        prove("soundness", f"bit smear rounds to 2^{k + 1}", v + 1 == bv(1 << (k + 1)), UGE(n, 1 << k), ULT(n, 1 << (k + 1)))
        res = 1 << (k + 1)
        pre = r + (r + 2) / 3 - 1
        hy = [r >= 7, r < C["HASHMAP_MAX_LOAD_LIMIT"], pre >= 1 << k, pre < res]
        prove("soundness", f"tableSizeForCapacity -> 2^{k + 1} holds required", res - res // 4 >= r, *hy)
        prove("completeness", f"tableSizeForCapacity -> 2^{k + 1} is minimal", Or(res // 2 - res // 8 < r, res == 16), *hy)
    concrete("soundness", "required 1..6 -> cap 8 (maxLoad 6)", all(8 - 2 >= x for x in range(1, 7)))
    concrete("soundness", "MAX_LOAD_LIMIT == maxLoad(MAX_CAPACITY)",
             C["HASHMAP_MAX_LOAD_LIMIT"] == C["HASHMAP_MAX_CAPACITY"] - (C["HASHMAP_MAX_CAPACITY"] >> 2))
    # u = cap/16, E/F/D = EMPTY/full/DELETED slots
    u, E, F, D, gl, E2, F2, D2, g2 = Ints("u E F D gl E2 F2 D2 g2")

    def inv(e, f, d, l, c, thr):
        return And(e >= 0, f >= 0, d >= 0, e + f + d == c, l == thr - (f + d), l >= 0, f <= thr)
    cap, thr = 16 * u, 12 * u
    I = inv(E, F, D, gl, cap, thr)
    base = [u >= 1, I]
    prove("completeness", "invariant => EMPTY >= cap/4 >= 4 (every probe terminates)", And(E >= 4 * u, E >= 4), *base)
    prove("soundness", "fresh/clear table satisfies the invariant", inv(cap, 0, 0, thr, cap, thr), u >= 1)
    prove("soundness", "insert into EMPTY (growthLeft>0) preserves", inv(E - 1, F + 1, D, gl - 1, cap, thr), *base, gl > 0)
    prove("soundness", "insert into DELETED (count<threshold) preserves", inv(E, F + 1, D - 1, gl, cap, thr), *base, D > 0, F < thr)
    prove("soundness", "erase -> EMPTY with refund preserves", inv(E + 1, F - 1, D, gl + 1, cap, thr), *base, F > 0)
    prove("soundness", "erase -> DELETED without refund preserves", inv(E, F - 1, D + 1, gl, cap, thr), *base, F > 0)
    same = [*base, gl <= 0, F < thr, F <= thr - 2 * u]
    prove("soundness", "same-cap rehash re-establishes", inv(cap - F, F, 0, thr - F, cap, thr), *same)
    prove("completeness", "same-cap rehash leaves growthLeft >= cap/8 >= 2 (no rehash livelock)", And(thr - F >= 2 * u, thr - F >= 2), *same)
    prove("completeness", "same-cap rehash reclaims >= cap/8 tombstones (amortised O(1))", D >= 2 * u, *same)
    dbl = inv(2 * cap - F, F, 0, 2 * thr - F, 2 * cap, 2 * thr)
    prove("soundness", "doubling re-establishes with >= threshold headroom", And(dbl, 2 * thr - F >= thr), *base)
    prove("completeness", "below threshold with no EMPTY budget => a tombstone exists to reclaim", D > 0, *base, F < thr, gl <= 0)
    prove("soundness", "cap==8: count<6 <=> growthLeft>0", (F < 6) == (gl > 0), F >= 0, F <= 6, gl == 6 - F)
    control("erase -> DELETED but refunding growthLeft", inv(E, F - 1, D + 1, gl + 1, cap, thr), *base, F > 0)
    control("erase -> EMPTY without refund", inv(E + 1, F - 1, D, gl, cap, thr), *base, F > 0)
    control("insert into EMPTY ignoring growthLeft<=0", inv(E - 1, F + 1, D, gl - 1, cap, thr), *base, F < thr, E > 0)
    control("tableSizeForCapacity without ceil(r/3)", 16 - 4 >= r, r >= 7, r - 1 >= 8, r - 1 < 16)

    # Erase rule over one 16-slot group: ne = non-EMPTY bitmap, ov = "some probe overflowed past it"
    ne, one, sl = BitVecs("ne one sl", 16)
    ov = z3.Bool("ov")
    FULL = bv(0xFFFF, 16)
    J = Implies(ov, ne == FULL)
    slot = [one == bv(1, 16) << sl, ULT(sl, 16)]
    prove("soundness", "group invariant (overflowed => no EMPTY) preserved by insert + overflow",
          Implies(Or(ov, (ne | one) == FULL), (ne | one) == FULL), J, *slot)
    erased = If(ne != FULL, ne & ~one, ne)       # swarHasEmpty2 ? CTRL_EMPTY : CTRL_DELETED
    prove("soundness", "group invariant preserved by erase()", Implies(ov, erased == FULL), J, ne & one != 0, *slot)
    prove("completeness", "erase() restores EMPTY whenever the group kept an EMPTY", erased & one == 0, ne != FULL, ne & one != 0, *slot)
    control("erase() always writing EMPTY breaks the overflow invariant", Implies(ov, ne & ~one == FULL), J, ne & one != 0, *slot)


# ------------------------------------------------------------ 4. String.==
def plan(n):
    """Read plan (offset, width) of equalBytes/equalBlocks for concrete n in 0..64."""
    if n == 0:
        return []
    if n < 17:
        if n >= 8:
            return [(0, 8), (n - 8, 8)]
        if n >= 4:
            return [(0, 4), (n - 4, 4)]
        return [(0, 1), (n >> 1, 1), (n - 1, 1)]
    if n < 32:
        return [(0, 8), (8, 8), (n - 16, 8), (n - 8, 8)]
    return [(0, 32), (n - 32, 32)]


def check_string():
    n, x, L, j, i = Ints("n x L j i")
    slice_ok = [x >= 0, n >= 1, x + n <= L]
    branches = {
        "1..3": (And(n >= 1, n < 4), [(0, 1), (n / 2, 1), (n - 1, 1)]),
        "4..7": (And(n >= 4, n < 8), [(0, 4), (n - 4, 4)]),
        "8..16": (And(n >= 8, n < 17), [(0, 8), (n - 8, 8)]),
        "17..31": (And(n >= 17, n < 32), [(0, 8), (8, 8), (n - 16, 8), (n - 8, 8)]),
        "32..64 SIMD": (And(n >= 32, n <= 64), [(0, 32), (n - 32, 32)]),
    }

    def oob_ok(rs):
        return And(*[And(x + o >= x, x + o + w <= x + n, x + o + w <= L) for o, w in rs])

    def cover(rs):
        return Implies(And(j >= 0, j < n), Or(*[And(j >= o, j < o + w) for o, w in rs]))
    for nm, (g, rs) in branches.items():
        prove("soundness", f"String.== n in {nm}: zero out-of-bounds reads", oob_ok(rs), *slice_ok, g)
        prove("completeness", f"String.== n in {nm}: 100% byte coverage", cover(rs), *slice_ok, g)
    prove("completeness", "String.== branch dispatch is total for n>=1", Or(n > 64, *[g for g, _ in branches.values()]), n >= 1)
    # n > 64: firstUnequalVector.  Main loop i += 128 while i+128<=n, tail i += 32 with clamped window
    k = Int("k")
    for o in (0, 32, 64, 96):
        prove("soundness", f"firstUnequalVector main block +{o} in bounds", And(i + o >= 0, i + o + 32 <= n), i >= 0, i + 128 <= n)
    prove("completeness", "firstUnequalVector main block covers [i, i+128)",
          Or(*[And(j >= i + o, j < i + o + 32) for o in (0, 32, 64, 96)]), i <= j, j < i + 128)
    pos = If(i > n - 32, n - 32, i)
    tail = [n >= 32, i >= 0, i < n]
    prove("soundness", "firstUnequalVector tail window in bounds", And(pos >= 0, pos + 32 <= n), *tail)
    prove("completeness", "firstUnequalVector tail window covers [i, min(i+32, n))",
          Implies(And(j >= i, j < i + 32, j < n), And(j >= pos, j < pos + 32)), *tail)
    prove("soundness", "scalar >=32 B loop word in bounds", i + 8 <= n, n >= 32, i >= 0, i < n - 8)
    prove("completeness", "scalar >=32 B exit: [0,i) plus final word cover [0,n)",
          Or(j < i, And(j >= n - 8, j < n)), n >= 32, i >= n - 8, 0 <= j, j < n)
    control("8..16 branch entered at n=7 (OOB)", oob_ok([(0, 8), (n - 8, 8)]), *slice_ok, n >= 7, n < 17)
    control("n<18 dispatch leaves a gap at n=17", cover([(0, 8), (n - 8, 8)]), n >= 8, n < 18)
    control("17..31 without the x+8 load", cover([(0, 8), (n - 16, 8), (n - 8, 8)]), n >= 17, n < 32)
    control("tail load at n-7 (OOB)", oob_ok([(0, 8), (n - 7, 8)]), *slice_ok, n >= 8, n < 17)
    control("1..3 without the mid byte", cover([(0, 1), (n - 1, 1)]), n >= 1, n < 4)
    control("32..64 path extended to n=65", cover([(0, 32), (n - 32, 32)]), n >= 32, n <= 65)

    # exact equivalence with the naive byte loop, word level, for every n
    for m in range(0, 65):
        a = [BitVec(f"a{q}", 8) for q in range(m)]
        b = [BitVec(f"b{q}", 8) for q in range(m)]

        def le(v, o, w):
            return v[o] if w == 1 else Concat(*[v[o + q] for q in reversed(range(w))])
        rs = plan(m)
        if not rs:
            fast = BoolVal(True)
        elif rs[0][1] == 32:
            fast = And(*[le(a, o, w) == le(b, o, w) for o, w in rs])
        else:
            acc = None
            for o, w in rs:
                d = le(a, o, w) ^ le(b, o, w)
                acc = d if acc is None else acc | d
            fast = acc == 0
        naive = And(*[a[q] == b[q] for q in range(m)]) if m else BoolVal(True)
        prove("soundness", f"n={m}: fast==true => bytes equal", Implies(fast, naive))
        prove("completeness", f"n={m}: bytes equal => fast==true", Implies(naive, fast))

    # Spec Ch.02: equal iff the code point sequences are identical.  Strict UTF-8 is a
    # prefix-free injection, so byte equality is code point sequence equality.
    c, d = BitVecs("c d", 32)

    def scalar(v):
        return And(ULE(v, 0x10FFFF), Not(And(UGE(v, 0xD800), ULE(v, 0xDFFF))))

    def ln(v):
        return If(ULT(v, 0x80), 1, If(ULT(v, 0x800), 2, If(ULT(v, 0x10000), 3, 4)))

    def by(v, q, drop=0):
        e = lambda s, mm, o: Extract(7, 0, (LShR(v, s) & mm) | o)
        t1 = [e(0, 0x7F, 0)] + [bv(0, 8)] * 3
        t2 = [e(6, 0x1F, 0xC0), e(0, 0x3F, 0x80)] + [bv(0, 8)] * 2
        t3 = [e(12, 0x0F, 0xE0), e(6, 0x3F, 0x80), e(0, 0x3F if not drop else 0x1F, 0x80), bv(0, 8)]
        t4 = [e(18, 0x07, 0xF0), e(12, 0x3F, 0x80), e(6, 0x3F, 0x80), e(0, 0x3F, 0x80)]
        return If(ln(v) == 1, t1[q], If(ln(v) == 2, t2[q], If(ln(v) == 3, t3[q], t4[q])))

    def prefix(drop=0):
        return And(ln(c) <= ln(d), *[Implies(q < ln(c), by(c, q, drop) == by(d, q, drop)) for q in range(4)])
    prove("soundness", "UTF-8 prefix-free and injective: equal bytes => equal code points", c == d, scalar(c), scalar(d), prefix())
    prove("completeness", "equal code points => equal bytes", And(ln(c) == ln(d), *[by(c, q) == by(d, q) for q in range(4)]), c == d)
    control("UTF-8 encoder dropping a payload bit", c == d, scalar(c), scalar(d), prefix(1))


# ------------------------------------------------------- 5. reentrancy / CME
def check_modcount():
    A = z3.ArraySort(z3.IntSort(), z3.IntSort())
    s0, s1 = z3.Consts("s0 s1", A)               # abstract slot contents
    m0, m1, sl = Ints("m0 m1 sl")
    frame = Implies(m0 == m1, s0 == s1)          # every structural mutation bumps modCount
    prove("soundness", "modCount unchanged after K.== => captured slot still holds the key", s1[sl] == s0[sl], frame, m0 == m1)
    prove("completeness", "structural change is always observable (restart / CME taken)", m0 != m1, frame, s0[sl] != s1[sl])
    control("commit to the slot without the modCount check", s1[sl] == s0[sl], frame)
    control("a structural mutation that skips modCount++", s1[sl] == s0[sl], m0 == m1)


def run(root: Path, verbose=False):
    global VERBOSE
    VERBOSE = verbose
    for key in STATS:
        STATS[key] = 0
    C = load_constants(root)
    sections = [("SWAR control bytes", lambda: check_swar(C)), ("index bounds + probing", lambda: check_probing(C)),
                ("capacity / growthLeft accounting", lambda: check_accounting(C)), ("String.==", check_string),
                ("modCount / reentrancy", check_modcount)]
    for nm, fn in sections:
        b, t0 = dict(STATS), time.time()
        fn()
        print(f"  [PASS] {nm}: soundness={STATS['soundness'] - b['soundness']} "
              f"completeness={STATS['completeness'] - b['completeness']} "
              f"controls={STATS['control'] - b['control']} exhaustive={STATS['exhaustive'] - b['exhaustive']} ({time.time() - t0:.2f}s)")
    return dict(STATS)


if __name__ == "__main__":
    import argparse
    import os
    ap = argparse.ArgumentParser()
    ap.add_argument("--stdlib", default=os.environ.get("STDLIB_ROOT", "/root/cj_build/wt_010_perf_stdlib"))
    ap.add_argument("-v", action="store_true")
    ns = ap.parse_args()
    print(run(Path(ns.stdlib), ns.v))
