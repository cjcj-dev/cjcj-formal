#!/usr/bin/env python3
"""Z3 proofs of the ZGC forwarding, color and TLAB arithmetic.

Each lemma asserts pre /\\ ~goal and must be unsat; pre alone must be sat.
Each control weakens a precondition and must be sat. `unknown` is a failure.
Exit 0 = all proved, 1 = failure, 77 = z3 not installed.
"""
import glob
import os
import sys
import time

try:
    from z3 import (And, BitVec, BitVecVal, If, Implies, LShR, Not, Or,
                    Solver, UGE, UGT, ULE, ULT, ZeroExt, sat, unsat)
except ImportError:
    for _p in [os.environ.get("Z3_PYTHONPATH"), os.environ.get("Z3_SITE_PACKAGES")] + sorted(
        glob.glob("/tmp/cjcj_ext_tools/v/lib/python3*/site-packages")
    ):
        if _p and os.path.isdir(_p) and _p not in sys.path:
            sys.path.append(_p)
    try:
        from z3 import (And, BitVec, BitVecVal, If, Implies, LShR, Not, Or,
                        Solver, UGE, UGT, ULE, ULT, ZeroExt, sat, unsat)
    except ImportError:
        print("[SKIP] z3 python module not available")
        sys.exit(77)

T0 = time.time()
FAILED = []
KIB, MIB = 1 << 10, 1 << 20


def V(x):
    return BitVecVal(x, 64)


def query(*fs):
    s = Solver()
    s.set(timeout=15000)
    s.add(*fs)
    return s.check()


def report(tag, name, ok, res):
    print(f"[{'PASS' if ok else 'FAIL'}] {tag} {name}" + ("" if ok else f" ({res})"))
    if not ok:
        FAILED.append(name)


def lemma(name, pre, goal):
    p, r = query(*pre), query(*pre, Not(goal))
    report("lemma  ", name, p == sat and r == unsat, f"pre={p} neg={r}")


def control(name, pre, goal):
    r = query(*pre, Not(goal))
    report("control", name, r == sat, r)


def bvs(names):
    return [BitVec(n, 64) for n in names.split()]


# --- forwarding entry: 1 populated | 45 to-offset | 18 from-index -------------
TO_MASK, IDX_MASK = (1 << 45) - 1, (1 << 18) - 1


def entry(i, to):
    return V(1) | ((to & TO_MASK) << 1) | ((i & IDX_MASK) << 46)


i, j, to, to2 = bvs("i j to to2")
fits = [ULE(i, IDX_MASK), ULE(to, TO_MASK)]
lemma("entry round-trips index and offset and is never 0", fits,
      And(entry(i, to) & 1 == 1, LShR(entry(i, to), 46) == i,
          LShR(entry(i, to), 1) & TO_MASK == to))
lemma("raw >> 46 == j matches only the object with index j",
      fits + [ULE(j, IDX_MASK)], (LShR(entry(i, to), 46) == j) == (i == j))
control("index of 19 bits aliases another object", [ULE(i, (1 << 19) - 1), ULE(to, TO_MASK)],
        LShR(entry(i, to), 46) == i)

start, a, b, size, sh = bvs("start a b size sh")
page = [ULE(start, TO_MASK), UGE(a, start), UGE(b, start),
        ULT(a - start, size), ULT(b - start, size)]
aligned8 = [(a - start) & 7 == 0, (b - start) & 7 == 0]
lemma("small page (<= 2 MiB, 8 B): index fits 18 bits and is injective",
      page + aligned8 + [ULE(size, 2 * MIB)],
      And(ULE(LShR(a - start, 3), IDX_MASK),
          Implies(LShR(a - start, 3) == LShR(b - start, 3), a == b)))
control("small page of 4 MiB overflows the index", page + aligned8 + [ULE(size, 4 * MIB)],
        ULE(LShR(a - start, 3), IDX_MASK))
lemma("medium page (<= 32 MiB, 4 KiB): index fits 18 bits",
      page + [(a - start) & 4095 == 0, ULE(size, 32 * MIB)],
      ULE(LShR(a - start, 12), IDX_MASK))

# --- hash and probe ------------------------------------------------------------
k = BitVec("k", 32)
h = ~k + (k << 15)
h = h ^ LShR(h, 12)
h = h + (h << 2)
h = h ^ LShR(h, 4)
h = h * 2057
h = h ^ LShR(h, 16)
cap, p, q, n = bvs("cap p q n")
pow2 = [UGE(cap, 2), cap & (cap - 1) == 0]
lemma("hash & (cap-1) is a valid slot", pow2, ULT(ZeroExt(32, h) & (cap - 1), cap))
lemma("probe step stays in the table", pow2 + [ULT(p, cap)], ULT((p + 1) & (cap - 1), cap))
lemma("cap probes visit cap distinct slots",
      pow2 + [ULT(p, cap), ULT(i, cap), ULT(j, cap), i != j],
      (p + i) & (cap - 1) != (p + j) & (cap - 1))
control("probe can repeat when cap is not a power of two",
        [UGE(cap, 2), ULT(p, cap), ULT(i, cap), ULT(j, cap), i != j],
        (p + i) & (cap - 1) != (p + j) & (cap - 1))
req = If(n == 0, V(2), n * 2)
lemma("zForwardingNEntries: no overflow, load factor <= 1/2, a slot stays free",
      pow2 + [ULE(n, 1 << 61), UGE(cap, req), Or(cap == 2, ULT(LShR(cap, 1), req))],
      And(ULE(cap, 1 << 62), UGE(LShR(cap, 1), n), UGT(cap, n)))

# --- page pin count ------------------------------------------------------------
rc = BitVec("rc", 64)
lemma("claim of n pins leaves -n; a release moves it toward -1", [rc > 1],
      And(-rc < -1, -rc + 1 <= -1, -(-rc) == rc))
lemma("retain is refused once claimed", [rc > 0], Not(-rc > 0))
control("a second claim would re-open the page", [rc < 0], Not(-rc > 0))

# --- colors --------------------------------------------------------------------
R00, R01, R10, R11 = (1 << (12 + x) for x in range(4))
M = R00 | R01 | R10 | R11
y, o, raw = bvs("y o raw")
Y0, O0 = R10 | R00, R01 | R00
reach = [Or(y == Y0, y == Y0 ^ M), Or(o == O0, o == O0 ^ M)]


def one_bit(x):
    return And(x != 0, x & (x - 1) == 0)


def good(yy, oo):
    return yy & oo


def bad(yy, oo):
    return good(yy, oo) ^ M


lemma("exactly one remapped bit is load-good", reach,
      And(one_bit(good(y, o)), good(y, o) & bad(y, o) == 0, good(y, o) | bad(y, o) == M))
lemma("young flip and old flip each make every good pointer bad", reach,
      And(good(y, o) & bad(y ^ M, o) != 0, good(y, o) & bad(y, o ^ M) != 0))
lemma("two flips of one generation restore the color", reach, good(y ^ M ^ M, o) == good(y, o))
lemma("pointer stale in one generation selects that generation's table",
      reach + [raw == good(y, o)],
      And(raw & o != 0,                  # after a young flip: old mask still matches
          raw & (o ^ M) == 0))           # after an old flip: it does not
for nm, base in (("finalizable", 6), ("marked-young", 8), ("marked-old", 10), ("remembered", 4)):
    m = V(3 << base)
    x = BitVec("x", 64)
    lemma(f"{nm} flip alternates two exclusive bits outside the remapped field",
          [Or(x == 1 << base, x == 2 << base)],
          And(one_bit(x ^ m), (x ^ m) & x == 0, m & M == 0, m & 0xF == 0, ULT(m, 1 << 16)))

# --- pages and TLABs -------------------------------------------------------------
SLICE = 16 * KIB
g, st, top, t2 = bvs("g st top t2")
small = [Or(g == 1 << 16, g == 1 << 18, g == 1 << 21), st & (g - 1) == 0, ULT(st, 1 << 44)]
within = [UGE(top, st), ULE(top, st + g)]
sl = [top & (SLICE - 1) == 0]
lemma("shared refill: top != end leaves a whole slice, aligned and in bounds",
      small + within + sl + [top != st + g],
      And(ULE(top + SLICE, st + g), (top + SLICE) & (SLICE - 1) == 0, UGT(top + SLICE, top)))
control("the == end test is unsafe for an unaligned top", small + within + [top != st + g],
        ULE(top + SLICE, st + g))
lemma("two reserved slices never overlap", small + within + sl +
      [t2 & (SLICE - 1) == 0, ULT(t2, 1 << 45), top != t2],
      Or(ULE(top + SLICE, t2), ULE(t2 + SLICE, top)))


def end_word(x):
    return LShR(x & ~V(SLICE - 1), 6) + 8


lemma("slice end words are distinct and inside their own bitmap span",
      sl + [ULT(top, 1 << 45)],
      And(ULE(end_word(top) + 8, LShR(top, 6) + SLICE // 64),
          UGE(end_word(top), LShR(top, 6)), end_word(top) & 7 == 0))
al, asz, lim = bvs("al asz lim")
rounded = (asz + al - 1) & ~(al - 1)
lemma("atomic bump: guards reject overflow, new top is aligned and in bounds",
      [Or(al == 8, al == 4096), ULT(lim, 1 << 46), ULE(top, lim), top & (al - 1) == 0,
       UGE(rounded, asz), ULE(rounded, lim - top)],
      And(ULE(top + rounded, lim), UGE(top + rounded, top + asz), (top + rounded) & (al - 1) == 0))
control("dropping `aligned < sizeBytes` lets a huge size through",
        [al == 8, ULT(lim, 1 << 46), ULE(top, lim), ULE(rounded, lim - top)],
        UGE(rounded, asz))
cnt = BitVec("cnt", 64)
HEAP = 256 * MIB
lemma("256 MiB heap: private edens are used only while they fit in 1/4 of the heap",
      small + [ULE(cnt, 1 << 16), ULE(cnt * 4 * g, HEAP)], ULE(cnt * g, HEAP // 4))
lemma("256 MiB heap: grown 256 KiB edens stay within 1/16 of the heap",
      [UGE(cnt, 16), ULE(cnt, 1 << 16), ULE(cnt * (256 * KIB), HEAP >> 4)], ULE(cnt, 64))

dt = time.time() - T0
if dt >= 15:
    FAILED.append("time budget")
print(f"{'FAILED: ' + ', '.join(FAILED) if FAILED else 'all proved'} in {dt:.2f}s")
sys.exit(1 if FAILED else 0)
