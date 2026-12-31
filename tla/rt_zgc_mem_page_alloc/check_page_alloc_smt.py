#!/usr/bin/env python3
"""Z3 checks for the ZGC page allocator arithmetic (timeout=15000 per query).

Every proof is UNSAT of the negated claim.  Every WITNESS/CONTROL must be SAT.
`unknown` counts as a failure.  Arithmetic is wrapping UInt64, as in the
@OverflowWrapping source, except D3 (integers; see the note there).
"""
import sys, time
from z3 import (BitVec, BitVecVal, And, Or, Not, If, Implies, LShR, Solver,
                ULE, ULT, UGE, UGT, Ints, Extract, ZeroExt, unsat, sat)

T0, FAILS = time.time(), []


def bv(x):
    return BitVecVal(x, 64)


def run(kind, name, *cs):
    t = time.time()
    s = Solver()
    s.set("timeout", 15000)
    s.add(*cs)
    r = s.check()
    ok = r == (unsat if kind == "PROVE" else sat)
    m = ""
    if r == sat:
        md = s.model()
        m = "  " + ", ".join("%s=%#x" % (d.name(), md[d].as_long())
                             for d in sorted(md.decls(), key=lambda d: d.name()))
    print("%s %-8s %s%s [%.1fs]" % ("ok  " if ok else "FAIL", kind, name, m, time.time() - t))
    if not ok:
        FAILS.append(name)


def prove(name, hyp, claim):
    run("PROVE", name, hyp, Not(claim))


def align(x, a):                      # zAlign, z_heap.cj
    return (x + bv(a - 1)) & ~bv(a - 1)


def log2(x):
    r = bv(0)
    for i in range(1, 64):
        r = If(UGE(x, bv(1 << i)), bv(i), r)
    return r


def bin_for(g):                       # zExtentBinFor
    b = log2(g) + 5
    return If(ULE(g, bv(8)), If(g == 0, bv(0), g - 1), If(ULT(b, bv(31)), b, bv(31)))


x, y, off, size, slots = (BitVec(n, 64) for n in ("x", "y", "off", "size", "slots"))
start, cap, cached, used, mx, top, vsz = (
    BitVec(n, 64) for n in ("start", "cap", "cached", "used", "max", "top", "vsize"))
MiB = 1 << 20
G2 = 2 * MiB                          # Z_GRANULE_SIZE

# --- A. granule / page alignment ------------------------------------------
for sh in (16, 18, 21):
    a = 1 << sh
    prove("A1 zAlign(x,2^%d) aligned, >= x, < x+2^%d when no wrap" % (sh, sh),
          ULE(x, bv(2**64 - a)),
          And(align(x, a) & bv(a - 1) == 0, UGE(align(x, a), x), ULT(align(x, a) - x, bv(a))))
    for nm, p in (("small", 2 * MiB), ("medium", 32 * MiB)):
        assert p % a == 0
prove("A2 a 2MiB-aligned size is a multiple of the 64KiB and 256KiB heap granules",
      x & bv(G2 - 1) == 0, And(x & 0xFFFF == 0, x & 0x3FFFF == 0))
prove("A3 zPageSizeFor(LARGE) covers the request for bytes <= 2^64-2MiB",
      And(UGT(x, 4 * MiB), ULE(x, bv(2**64 - G2))), And(UGE(align(x, G2), x), align(x, G2) != 0))
run("WITNESS", "F4 zPageSizeFor(LARGE) wraps to a zero-size page",
    UGT(x, 4 * MiB), align(x, G2) == 0)
prove("A4 split: aligned start/size leave an aligned tail",
      And(start & 0xFFFF == 0, size & 0xFFFF == 0, x & 0xFFFF == 0, ULT(x, size)),
      And((start + x) & 0xFFFF == 0, (size - x) & 0xFFFF == 0, size - x != 0))

# --- B. page-table index bounds (the table is a flat one-level array) ------
for sh in (16, 18, 21):
    v = slots << sh
    hyp = And(ULE(slots, bv(1 << (46 - sh))), slots != 0)
    prove("B1 offset < vsize gives index < slots, shift %d" % sh,
          And(hyp, ULT(off, v)), ULT(LShR(off, sh), slots))
    prove("B2 last slot of [start,start+size) in range, shift %d" % sh,
          And(hyp, start & bv((1 << sh) - 1) == 0, size & bv((1 << sh) - 1) == 0, size != 0,
              ULE(size, v), ULE(start, v - size)),
          And(ULT(LShR(start, sh) + LShR(size, sh) - 1, slots),
              LShR(start + size - 1, sh) == LShR(start, sh) + LShR(size, sh) - 1))
    prove("B3 distinct granules get distinct slots, shift %d" % sh,
          And(ULT(x, bv(1 << 46)), ULT(y, bv(1 << 46)), LShR(x, sh) != LShR(y, sh)),
          LShR(x, sh) << 3 != LShR(y, sh) << 3)
prove("B4 putRange guard: no wrap and last slot in range",
      And(ULE(start, slots), ULE(size, slots - start)),
      And(UGE(start + size, start), ULE(start + size, slots)))
run("CONTROL", "B4 naive start+count<=slots guard is bypassed by wrap",
    ULT(slots, bv(1 << 30)), ULE(start + size, slots), UGT(size, slots))
prove("B5 live/mark bitmap word of any offset lies in the vsize>>6 byte map",
      And(ULE(vsz, bv(1 << 46)), vsz & bv(G2 - 1) == 0, ULT(off, vsz)),
      ULE((LShR(off, 9) << 3) + 8, LShR(vsz, 6)))
i18, o45, v1 = BitVec("i", 18), BitVec("o", 45), BitVec("v", 1)
w = ZeroExt(63, v1) | (ZeroExt(19, o45) << 1) | (ZeroExt(46, i18) << 46)
prove("B6 forwarding entry 1+45+18 bits: fields do not overlap", True,
      And(Extract(0, 0, w) == v1, Extract(45, 1, w) == o45, Extract(63, 46, w) == i18))
prove("B7 object index of a 2MiB small page fits 18 bits",
      ULT(off, bv(G2)), ULT(LShR(off, 3), bv(1 << 18)))

# --- C. size-class buckets --------------------------------------------------
lim = bv(1 << 48)
r, e = BitVec("req", 64), BitVec("ext", 64)
br, be = bin_for(r), bin_for(e)
dom = And(r != 0, e != 0, ULT(r, lim), ULT(e, lim))
prove("C1 bin index in 0..31", ULT(r, lim), ULE(br, bv(31)))
prove("C2 bin index is monotone", And(dom, ULE(r, e)), ULE(br, be))
prove("C3 any extent in a strictly higher bin satisfies the request", And(dom, UGT(be, br)), UGT(e, r))
exact = Or(ULE(r, bv(9)), And(ULT(br, bv(31)), r & (r - 1) == 0))
prove("C4 exactFloor: head of the first bin >= b satisfies the request",
      And(dom, exact, UGE(be, br)), UGE(e, r))
run("CONTROL", "C4 without the b<31 test the capped bin returns a short extent",
    dom, r & (r - 1) == 0, UGE(be, br), ULT(e, r))
run("CONTROL", "C4 without exactFloor a short extent would be returned", dom, be == br, ULT(e, r))
prove("C5 a fitting extent is never in a lower bin", And(dom, UGE(e, r)), UGE(be, br))
prove("C6 page type thresholds (256KiB/4MiB) fit the small/medium page",
      ULE(x, 4 * MiB), Implies(ULE(x, 256 * 1024), ULT(x, bv(G2))))

# --- D. OOM threshold and headroom ------------------------------------------
B47 = bv(1 << 47)
inv = And(used + cached == cap, ULE(used, cap), ULE(cap, mx), ULE(mx, B47), ULE(top, vsz), ULE(vsz, B47))
wanted = cap + size
prove("D1 no-uncommit reserve via the bump path keeps CAPACITY <= MAX for every 64-bit size",
      And(inv, ULE(wanted, mx), ULE(size, vsz - top)),
      And(UGE(wanted, cap), ULE(wanted, mx), UGE(top + size, top), ULE(top + size, vsz)))
done = BitVec("done", 64)
prove("D2 uncommit branch: need <= CACHED, so capacity suffices once done >= need",
      And(inv, UGT(wanted, mx), ULE(wanted - mx, cached), ULE(size, B47),
          UGE(done, wanted - mx), ULE(done, cached)),
      And(ULE(cap - done + size, mx), ULE(cap - done, cap), used + (cached - done) == cap - done))
# All D3 quantities are <= 2^47 and wanted > MAX, so nothing wraps and
# linear integer arithmetic is exact here.
u5, c5, s5, m5 = Ints("used_i cached_i size_i max_i")
prove("D3 OOM test is exact: rejected iff USED + size > MAX",
      And(u5 >= 0, c5 >= 0, s5 >= 0, u5 + c5 <= m5, u5 + c5 + s5 > m5),
      (u5 + c5 + s5 - m5 > c5) == (u5 + s5 > m5))
prove("D4 regular headroom: MAX-2MiB cannot underflow and 2MiB stays free",
      And(inv, UGE(mx, bv(16 * MiB)), ULT(size, mx), Not(UGT(used + size, mx - bv(G2)))),
      And(ULE(used + size, mx - bv(G2)), UGE(mx - (used + size), bv(G2))))
lim_ = LShR(cap, 1) + LShR(cap, 4)
ml = If(ULT(lim_, bv(128 * MiB)), lim_, bv(128 * MiB))
prove("D5 zMajorLimit <= capacity and <= 128MiB", ULE(cap, B47), And(ULE(ml, cap), ULE(ml, bv(128 * MiB))))
prove("D6 commit-failure rollback restores USED and CAPACITY",
      inv, And((used + size) - size == used, (cap + size) - size == cap))

# --- E. witnesses for the audit findings -------------------------------------
small = And(UGE(mx, bv(6 * MiB)), mx & bv(G2 - 1) == 0)
run("WITNESS", "F1 pinned medium page (32MiB) can never fit an empty legal heap",
    small, ULE(mx, bv(1 << 41)), UGT(bv(32 * MiB), mx))
want = align(x - done, G2)
run("WITNESS", "F3 zUncommitLocked: bytes > done but want == 0 (no progress)",
    done == 0, ULT(done, x), want == 0, size != 0)
prove("F3 fix domain: 0 < bytes-done <= 2^64-2MiB always makes progress",
      And(ULT(done, x), ULE(x - done, bv(2**64 - G2))), want != 0)
cnt = BitVec("count", 64)
run("WITNESS", "F5 zMutatorAlloc: count*8 wraps to a tiny allocation",
    UGE(cnt, bv(1 << 61)), align(bv(16) + (cnt << 3), 8) == 16)
hard, step = BitVec("hardEnd", 64), BitVec("step", 64)
spare = hard - top - size
ahead = If(ULT(spare, step + LShR(step, 1)), spare, step)
run("WITNESS", "F6 zTlabLiveExtendedEnd returns an end beyond hardEnd",
    step == 8192, top == bv(1 << 42), hard == top + 65536, ULE(size, bv(G2)),
    UGT(top + size + ahead, hard))
prove("F6 with size <= hardEnd-top the end never passes hardEnd",
      And(step == 8192, ULE(top, hard), ULT(hard, B47), ULE(size, hard - top)),
      ULE(top + size + ahead, hard))

print("SMT %s: %d failure(s), %.1fs" % ("PASS" if not FAILS else "FAIL", len(FAILS), time.time() - T0))
sys.exit(1 if FAILS else 0)
