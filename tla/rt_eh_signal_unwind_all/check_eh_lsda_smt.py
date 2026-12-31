#!/usr/bin/env python3
"""Z3 lemmas for rt_obj/eh_lsda.cj, rt_obj/stackmap.cj and rt_eh/src/eh_api.cj.

Each lemma: pre & ~goal is unsat, pre is sat, and dropping the key hypothesis
makes ~goal sat (so the hypothesis is needed). Exit 0 proved, 1 failed, 77 no z3.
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
        print("z3-solver is not installed")
        sys.exit(77)
from z3 import (And, BitVec, BitVecVal, BoolVal, Concat, Extract, If, Implies, LShR, Not, Or,
                SignExt, UGE, UGT, ULE, ULT, ZeroExt)

z3.set_param("timeout", 15000)
OK = True


def solve(*fs):
    s = z3.Solver()
    s.set(timeout=15000)
    s.add(*fs)
    return str(s.check())


def lemma(name, pre, goal, weak_pre, weak_goal=None):
    global OK
    r = (solve(*pre, Not(goal)), solve(*pre),
         solve(*weak_pre, Not(goal if weak_goal is None else weak_goal)))
    good = r == ("unsat", "sat", "sat")
    OK &= good
    print("[%s] %s: neg=%s pre=%s weakened=%s" % (("PASS" if good else "FAIL", name) + r))


def bv(v, w=64):
    return BitVecVal(v, w)


B = [BitVec("b%d" % i, 8) for i in range(10)]
AVAIL = BitVec("avail", 8)  # limit - start
LOW = [Extract(6, 0, b) for b in B]
MORE = [Extract(7, 7, b) == 1 for b in B]


def term_at(i):
    return And(*MORE[:i], Not(MORE[i]))


TERMINATED = Or(*[term_at(i) for i in range(10)])


def uleb(check_top=True, check_limit=True):
    """readUleb128 unrolled: (valid, value, consumed)."""
    valid, value, used = BoolVal(False), bv(0), bv(0, 8)
    acc, live = bv(0), BoolVal(True)
    for i in range(10):
        ok = live
        if check_limit:
            ok = And(ok, ULT(bv(i, 8), AVAIL))
        if check_top and i == 9:
            ok = And(ok, ULE(LOW[9], 1))
        acc = acc | (ZeroExt(57, LOW[i]) << (7 * i))
        fin = And(ok, Not(MORE[i]))
        valid, value, used = Or(valid, fin), If(fin, acc, value), If(fin, bv(i + 1, 8), used)
        live = And(ok, MORE[i])
    return valid, value, used


def groups(i):  # exact 7*(i+1)-bit payload
    return Concat(*reversed(LOW[:i + 1])) if i else LOW[0]


def math_uleb(w=72):
    r = bv(0, w)
    for i in range(10):
        r = If(term_at(i), ZeroExt(w - 7 * (i + 1), groups(i)), r)
    return r


def math_sleb(w=72):
    r = bv(0, w)
    for i in range(10):
        r = If(term_at(i), SignExt(w - 7 * (i + 1), groups(i)), r)
    return r


def sleb():
    """readSleb128 unrolled: value for a terminated input."""
    acc, value = bv(0), bv(0)
    for i in range(10):
        acc = acc | (ZeroExt(57, LOW[i]) << (7 * i))
        shift = 7 * (i + 1)
        ext = acc
        if shift < 64:
            ext = If(Extract(6, 6, LOW[i]) == 1, acc | bv((~0 << shift) & (2**64 - 1)), acc)
        value = If(term_at(i), ext, value)
    return value


def leb_lemmas():
    v, val, used = uleb()
    v0, val0, _ = uleb(check_top=False)
    exact = lambda a, b: Implies(a, ZeroExt(8, b) == math_uleb())
    lemma("ULEB128 accepted value is exact (no 64-bit truncation)", [v], exact(v, val),
          [v0], exact(v0, val0))
    vn, _, un = uleb(check_limit=False)
    lemma("ULEB128 consumes 1..10 bytes and never passes limit", [v],
          And(ULE(1, used), ULE(used, 10), ULE(used, AVAIL)), [vn], ULE(un, AVAIL))
    fits = Implies(term_at(9), ULE(LOW[9], 1))
    lemma("ULEB128 accepts every terminated encoding that fits u64",
          [TERMINATED, fits, UGE(AVAIL, 10)], v, [TERMINATED, UGE(AVAIL, 10)])
    x = BitVec("x", 64)
    enc = []
    for i in range(10):
        rest = LShR(x, 7 * i)
        enc.append(LOW[i] == Extract(6, 0, rest))
        enc.append(MORE[i] == (LShR(rest, 7) != 0))
    lemma("ULEB128 decode(encode(x)) = x", enc + [UGE(AVAIL, 10)], And(v, val == x), enc)
    canon = Implies(term_at(9), Or(LOW[9] == 0, LOW[9] == 0x7F))
    good = SignExt(8, sleb()) == math_sleb()
    # Weakened form is the [FIND] witness: the code has no 10th-byte check.
    lemma("SLEB128 value is exact when a 10th byte is 0x00/0x7f", [TERMINATED, canon], good,
          [TERMINATED])


def call_site_lemmas():
    n = 4
    s = [BitVec("s%d" % i, 32) for i in range(n)]
    ln = [BitVec("l%d" % i, 32) for i in range(n)]
    ip = BitVec("ip", 32)
    end = [s[i] + ln[i] for i in range(n)]
    hit = [And(ULE(s[i], ip), ULT(ip, end[i])) for i in range(n)]
    linear = bv(n, 8)
    for i in reversed(range(n)):
        linear = If(hit[i], bv(i, 8), linear)

    def search(lo, hi):
        if lo == hi:
            return bv(n, 8)
        m = (lo + hi) // 2
        return If(ULT(ip, s[m]), search(lo, m), If(UGE(ip, end[m]), search(m + 1, hi), bv(m, 8)))

    binary = search(0, n)
    nowrap = [ULE(s[i], end[i]) for i in range(n)]
    sorted_ = [ULE(end[i], s[i + 1]) for i in range(n - 1)]
    lemma("call-site linear scan == binary search on sorted disjoint table",
          nowrap + sorted_, linear == binary, nowrap)
    pairs = And(*[Not(And(hit[i], hit[j])) for i in range(n) for j in range(i)])
    lemma("call-site match is unique on sorted disjoint table", nowrap + sorted_, pairs, nowrap)
    call, size, start = (BitVec(k, 64) for k in ("call", "size", "fstart"))
    ret = call + size
    ctx = [ULE(start, call), ULT(call, bv(2**47)), ULE(size, 16)]
    inside = And(UGE(ret - 1 - start, call - start), ULT(ret - 1 - start, call - start + size))
    lemma("returnPC-1 stays inside the call instruction", ctx + [UGE(size, 1)], inside, ctx)


def frame_lemmas():
    fp = BitVec("fp", 64)
    o1, o2 = BitVec("o1", 32), BitVec("o2", 32)
    env = [UGT(fp, 2**16), ULT(fp, 2**47), fp & 15 == 0]
    rng = [o1 >= 1, o1 <= 4096, o2 >= 1, o2 <= 4096]

    def slot(factor, off):
        return fp + bv(factor) * SignExt(32, off)

    a, b = slot(-8, o1), slot(-8, o2)
    lemma("EH_SLOT_FACTOR=-8: slot = fp-8*off, below fp, 8-aligned", env + rng,
          And(a == fp - (ZeroExt(32, o1) << 3), ULT(a, fp), a & 7 == 0), env)
    lemma("EH_SLOT_FACTOR=-8: distinct offsets give disjoint 8-byte slots",
          env + rng + [o1 != o2], Or(ULE(a + 8, b), ULE(b + 8, a)), env + rng)
    up = slot(8, o1)
    lemma("EH_SLOT_FACTOR=+8: off>1 never overlaps the saved FP/LR pair",
          env + rng + [o1 > 1], UGE(up, fp + 16), env + rng)
    neg32 = bv(-8, 32) * o1
    lemma("-8 factor product must be sign-extended, not zero-extended", env + rng,
          fp + SignExt(32, neg32) == a, env + rng, fp + ZeroExt(32, neg32) == a)
    above = BitVec("above", 64)
    sp = fp + 16 + (((above + 1) & ~bv(1)) << 3)
    lemma("aarch64 caller SP is 16-aligned and covers saved slots", env + [ULE(above, 20)],
          And(sp & 15 == 0, UGE(sp, fp + 16 + (above << 3)), ULT(sp - fp, 200)),
          env + [ULE(above, 20)], fp + 16 + (above << 3) & 15 == 0)


def pointer_lemmas():
    slot, target = BitVec("slot", 64), BitVec("target", 64)
    enc4 = Extract(31, 0, target - slot)
    reach = SignExt(32, enc4) == target - slot
    lemma("0x1B pcrel|sdata4 decodes to target within +-2GiB", [reach],
          slot + SignExt(32, enc4) == target, [reach], slot + ZeroExt(32, enc4) == target)
    lemma("0x1B needs the +-2GiB reach hypothesis", [reach, slot != target],
          And(slot + SignExt(32, enc4) == target, enc4 != 0), [slot != target])
    enc8 = target - slot
    lemma("0x1C pcrel|sdata8 decodes every 64-bit target", [slot != target],
          And(slot + enc8 == target, enc8 != 0), [BoolVal(True)])
    mem = z3.Array("mem", z3.BitVecSort(64), z3.BitVecSort(64))
    got = slot + SignExt(32, enc4)
    lemma("0x9B indirect loads the TypeInfo once through the GOT cell",
          [reach, mem[target] != target], And(mem[got] == mem[target], mem[got] != got), [reach])
    v = BitVec("v", 32)
    lemma("udata4 call-site field is zero-extended", [v < 0], ZeroExt(32, v) == Concat(bv(0, 32), v),
          [v < 0], SignExt(32, v) == ZeroExt(32, v))
    base, i, j = BitVec("base", 64), BitVec("i", 64), BitVec("j", 64)
    for size in (4, 8):
        ti = lambda k: base - k * size
        dom = [UGT(base, 2**20), ULT(base, 2**47), UGE(i, 1), ULE(i, 4096), UGE(j, 1), ULE(j, 4096)]
        lemma("ttype slot base-idx*%d: below base, disjoint" % size, dom + [i != j],
              And(ULE(ti(i) + size, base), Or(ULE(ti(i) + size, ti(j)), ULE(ti(j) + size, ti(i)))),
              dom)


leb_lemmas()
call_site_lemmas()
frame_lemmas()
pointer_lemmas()
print("SMT: " + ("all lemmas proved" if OK else "FAILED"))
sys.exit(0 if OK else 1)
