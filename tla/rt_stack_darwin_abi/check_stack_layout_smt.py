#!/usr/bin/env python3
"""Z3 proofs of the coroutine stack layout arithmetic (sched_live.cj,
cjthread.cj, rt_base_os.cj).

Each lemma asserts pre /\\ ~goal and must be unsat. Each also has a
non-vacuity check: the precondition alone must be sat, and dropping (or
weakening) the key precondition must make ~goal sat. `unknown` is a failure.
Exit 0 = all proved, 1 = failure, 77 = z3 not installed.
"""
import glob
import os
import sys

try:
    import z3
except ImportError:
    for _p in [os.environ.get("Z3_PYTHONPATH"), os.environ.get("Z3_SITE_PACKAGES")] + sorted(
        glob.glob("/tmp/cjcj_ext_tools/v/lib/python3*/site-packages")
    ):
        if _p and os.path.isdir(_p) and _p not in sys.path:
            sys.path.append(_p)
    try:
        import z3
    except ImportError:
        print("[SKIP] z3 python module not available")
        sys.exit(77)

U64 = (1 << 64) - 1
KIB = 1024
MIB = 1024 * KIB
SLOT_LIMIT = 8 * MIB
SLOT_MARGIN = 65536
STRIDE = SLOT_LIMIT + SLOT_MARGIN
SLAB_HEADER = 65536
MAX_STACK = 1073741824
RETAIN_LIMIT = 256 * KIB
FAILED = []


def query(*constraints):
    s = z3.Solver()
    s.set(timeout=15000)
    s.add(*constraints)
    return s.check()


def lemma(name, pre, goal, weakened):
    """weakened: the hypotheses left once the key precondition is dropped."""
    proved = query(*pre, z3.Not(goal))
    live = query(*pre)
    needed = query(*weakened, z3.Not(goal))
    ok = proved == z3.unsat and live == z3.sat and needed == z3.sat
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: negated-goal={proved} "
          f"pre={live} dropped-pre={needed}")
    if not ok:
        FAILED.append(name)


def bv(v):
    return z3.BitVecVal(v, 64)


def align_up(x, page):
    return (x + (page - bv(1))) & ~(page - bv(1))


def align_down(x, page):
    return x & ~(page - bv(1))


def align_lemmas():
    x = z3.BitVec("coStk", 64)
    for page in (4096, 16384):
        p = bv(page)
        r = align_up(x, p)
        goal = z3.And(z3.UGE(r, x), z3.ULT(r - x, p), r & (p - 1) == 0)
        lemma(f"alignUpU64 page={page} is the least aligned upper bound",
              [z3.ULE(x, bv(U64 - page + 1))], goal, [])
        kb = z3.BitVec("kb", 64)
        r = align_up(kb * bv(KIB), p)
        lemma(f"accepted kb page={page}: size nonzero, <= 1 GiB, fits UInt32",
              [z3.UGE(kb, 1), z3.ULE(kb, 1048576)],
              z3.And(r != 0, z3.ULE(r, bv(MAX_STACK)), z3.ULE(r, bv(0xffffffff))),
              [z3.UGE(kb, 1)])


def slab_lemmas(tag, slots, slot_bytes):
    area = SLAB_HEADER + slots * slot_bytes
    slab_bytes = area + slots * STRIDE
    i, j, a, b, base = z3.Ints("i j a b base")
    lo = lambda k: base + area + k * STRIDE + SLOT_MARGIN
    ix = [i >= 0, i < slots, base >= 0]
    lemma(f"{tag}: slot stack+margin stays inside the slab", ix,
          z3.And(lo(i) - SLOT_MARGIN >= base + area,
                 lo(i) + SLOT_LIMIT <= base + slab_bytes),
          [i >= 0, base >= 0])
    in_i = [a >= lo(i) - SLOT_MARGIN, a < lo(i) + SLOT_LIMIT]
    in_j = [b >= lo(j) - SLOT_MARGIN, b < lo(j) + SLOT_LIMIT]
    lemma(f"{tag}: distinct slots (margins included) are disjoint",
          ix + [j >= 0, j < slots, i != j] + in_i + in_j, a != b,
          ix + [j >= 0, j < slots] + in_i + in_j)
    lemma(f"{tag}: overrun of at most SLOT_MARGIN below top misses control blocks",
          ix + [a >= lo(i) - SLOT_MARGIN], a >= base + area,
          ix + [a >= lo(i) - SLOT_MARGIN - 1])
    sb, k = z3.BitVecs("slab idx", 64)
    top = sb + bv(area) + k * bv(STRIDE) + bv(SLOT_MARGIN)
    lemma(f"{tag}: slot mapping is 16 KiB aligned",
          [sb & 16383 == 0, z3.ULT(k, slots)], top & 16383 == 0,
          [sb & 4095 == 0, z3.ULT(k, slots)])


def retain_lemmas():
    init = z3.BitVec("initSz", 64)
    for page in (4096, 16384):
        lim = align_down(bv(RETAIN_LIMIT), bv(page))
        m = z3.If(z3.UGT(init, lim), init, lim)
        r = z3.If(z3.UGT(m, bv(MAX_STACK)), bv(MAX_STACK), m)
        lemma(f"stableStackRetainTarget page={page}: initSz <= retain <= 1 GiB",
              [z3.ULE(init, bv(MAX_STACK))],
              z3.And(z3.UGE(r, init), z3.ULE(r, bv(MAX_STACK))), [])


def env_lemmas():
    acc, d = z3.Ints("acc digit")
    rng = [acc >= 0, acc <= U64, d >= 0, d <= 9]
    lemma("parseUnsignedDec: guarded step never wraps",
          rng + [acc <= (U64 - d) / 10], acc * 10 + d <= U64, rng)
    v = z3.BitVec("val", 64)
    wide = z3.ZeroExt(64, v)
    for unit, shift, bound in (("mb", 10, 54), ("gb", 20, 44)):
        wrapped = z3.ZeroExt(64, v * bv(1 << shift))
        lemma(f"rtApiParseSizeFromEnv {unit}: val < 2^{bound} scales without wrapping",
              [z3.ULT(v, bv(1 << bound))],
              wrapped == wide * z3.BitVecVal(1 << shift, 128), [])
    kb = z3.BitVec("kb", 64)
    for grow, default in ((0, 8192), (1, 16)):
        rejected = z3.Or(kb == 0, z3.UGT(kb, 1048576))
        eff = z3.If(rejected, bv(default), kb)
        lemma(f"stackGrowConfig={grow}: a rejected env value yields {default} KiB",
              [rejected], eff == default, [])


align_lemmas()
slab_lemmas("slab(64 slots)", 64, 2048)
slab_lemmas("slab(Windows, 16 slots)", 16, 4096)
retain_lemmas()
env_lemmas()
print(f"SMT: {'FAILED ' + str(FAILED) if FAILED else 'all lemmas proved'}")
sys.exit(1 if FAILED else 0)
