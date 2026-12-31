"""Z3 proofs: transcribed cjcj C ABI and stack-grow rules against separately written ABI specs.

Transcriptions follow the sources listed in anchors.json. A proof covers the transcribed rule
over the stated bounds, not the compiled binary. LEMMA lines state rules that LLVM enforces;
no cjcj source line implements them.
"""
from z3 import (And, BitVec, Bool, BoolVal, Concat, Extract, If, Implies, Int, IntVal, Not, Or, SignExt,
                Solver, Sum, ULE, ZeroExt, sat, unsat)

TIMEOUT_MS = 15000


def solve(*facts):
    s = Solver()
    s.set(timeout=TIMEOUT_MS)
    s.add(*facts)
    return s.check(), s


def run(rep):
    def prove(name, assume, goal):
        live, _ = solve(assume)
        res, s = solve(assume, Not(goal))
        ok = live == sat and res == unsat
        rep.check("SMT " + name, ok, "" if ok else "vacuity=%s result=%s %s" % (live, res, s.model() if res == sat else ""))

    def control(name, assume, goal):
        res, s = solve(assume, Not(goal))
        rep.control("SMT " + name, res == sat, str(s.model()).replace("\n", "") if res == sat else str(res))

    # ---------------------------------------------------------------- AArch64 (AAPCS64 and DarwinPCS)
    size, na, da, n, base = (Int(v) for v in ("size", "natural_align", "declared_align", "fp_members", "fp_size"))
    param, apple = Bool("param"), Bool("apple")
    pow2 = (1, 2, 4, 8, 16)
    shape = And(size >= 1, size <= 64, Or([na == k for k in pow2]), Or([da == k for k in pow2]), da >= na,
                And([Implies(da == k, size % k == 0) for k in pow2]), n >= 0, n <= 16, Or(base == 2, base == 4, base == 8),
                And([Implies(And(n > 0, base == k), And(size == n * k, na == k, da == k)) for k in (2, 4, 8)]))

    def classify(max_hfa=4, limit=16, always_declared=False):
        """ArenaCGCFunctionType.Classify, AArch64 tail -> (simd regs, gpr regs, in memory, i128)."""
        hfa = And(n >= 1, n <= max_hfa)
        align = da if always_declared else If(Or(apple, Not(param)), da, na)
        small_ret = And(apple, Not(param), size < 8)
        ind = And(Not(hfa), Not(small_ret), size > limit)
        pair = And(Not(hfa), Not(small_ret), Not(ind), size > 8, align < 16)
        width = If(small_ret, size, ((size + 7) / 8) * 8)
        gpr = If(hfa, 0, If(ind, If(param, 1, 0), If(pair, 2, (width + 7) / 8)))
        return If(hfa, n, 0), gpr, ind, And(Not(hfa), Not(ind), Not(pair), width == 16)

    def spec():
        """AAPCS64 6.8.2: HFA to v0-v7, >16 bytes by reference, otherwise whole X registers."""
        hfa = Or([n == k for k in (1, 2, 3, 4)])
        return (If(hfa, n, 0), If(hfa, 0, If(size > 16, If(param, 1, 0), If(size > 8, 2, 1))),
                And(Not(hfa), size >= 17), And(Not(hfa), size == 16, na == 16))

    def same(c, s=None):
        s = s or spec()
        return And(c[0] == s[0], c[1] == s[1], c[2] == s[2])

    prove("AArch64 HFA/composite/indirect class, AAPCS64+Darwin, param+return", shape, same(classify()))
    prove("AAPCS64 16-byte-aligned parameter uses an even X pair (i128)", And(shape, param, Not(apple)),
          classify()[3] == spec()[3])
    control("5-float HFA accepted on AArch64", And(shape, n == 5, base == 4), same(classify(max_hfa=5)))
    control(">16B composite returned directly", And(shape, Not(param), n == 0), same(classify(limit=32)))
    control("AAPCS64 parameter classified by declared alignment", And(shape, param, Not(apple)),
            classify(always_declared=True)[3] == spec()[3])

    # Homogeneous(): the member loop, unrolled over 6 members of kind half/float/double/integer.
    cnt, kinds, zero = Int("members"), [Int("k%d" % i) for i in range(6)], [Bool("zero%d" % i) for i in range(6)]
    dom = And(cnt >= 1, cnt <= 6, *[And(k >= 0, k <= 3) for k in kinds])

    def homogeneous(limit=4):
        b, c, bad = IntVal(-1), IntVal(0), BoolVal(False)
        for i, k in enumerate(kinds):
            use = And(i < cnt, Not(zero[i]))
            bad = Or(bad, And(use, Or(k == 3, And(b != -1, b != k), c + 1 > limit)))
            b, c = If(use, k, b), If(use, c + 1, c)
        return And(Not(bad), c != 0)

    used = [And(i < cnt, Not(zero[i])) for i in range(6)]
    total = Sum([If(u, 1, 0) for u in used])
    is_hfa = And(total >= 1, total <= 4, Or([And([Implies(u, k == f) for u, k in zip(used, kinds)]) for f in (0, 1, 2)]))
    no_zero = And([Not(z) for z in zero])
    prove("Homogeneous() == same FP type and 1..4 members", And(dom, no_zero), homogeneous() == is_hfa)
    control("Homogeneous() with a limit of 5", And(dom, no_zero), homogeneous(5) == is_hfa)
    c_hfa = And(is_hfa, *[Not(And(i < cnt, zero[i])) for i in range(6)])
    res, _ = solve(dom, Not(homogeneous() == c_hfa))
    rep.fact("zero_member_hfa", res == sat)

    # ---------------------------------------------------------------- Win64 x64
    z = BitVec("bytes", 16)
    direct = Or(z == 1, z == 2, z == 4, z == 8)
    power = And(z != 0, z & (z - 1) == 0, ULE(z, 8))
    prove("Win64 aggregate direct iff power of two <= 8", ULE(z, 4096), direct == power)
    prove("Win64 sizes 3,5,6,7,>8 are indirect", And(ULE(z, 4096), Or(z == 3, z == 5, z == 6, z == 7, And(Not(ULE(z, 8))))),
          Not(direct))
    control("12-byte struct by value on Win64", z == 12, ULE(z, 16) == power)
    control("3-byte struct by value on Win64", z == 3, ULE(z, 8) == power)

    i, j = Int("i"), Int("j")
    slot = lambda a: 8 * a
    prove("LEMMA Win64 home area is 32 bytes; stack arguments start above it", And(i >= 0, j >= 4, i < 4),
          And(slot(i) + 8 <= 32, slot(j) >= 32, slot(i) + 8 <= slot(j)))
    control("Win64 stack arguments without the home area", And(i >= 0, i < 4, j == 4), slot(i) + 8 <= slot(j) - 32)
    r = Int("xmm")
    saved, arg = And(r >= 6, r <= 15), And(r >= 0, r <= 3)
    prove("LEMMA Win64 argument XMM0-3 never overlap callee-saved XMM6-15", And(r >= 0, r <= 15), Not(And(saved, arg)))
    control("SysV rule (no callee-saved XMM) applied to Win64", And(r >= 0, r <= 15), saved == BoolVal(False))

    # ---------------------------------------------------------------- narrow scalars and variadics
    tgt, bits, signed, boolean = Int("target"), Int("bits"), Bool("signed"), Bool("bool")
    SYSV, WIN, A64, APPLE = range(4)
    scalar = And(tgt >= 0, tgt <= 3, Or([bits == b for b in (8, 16, 32, 64)]), Implies(boolean, And(bits == 8, Not(signed))))
    narrow = bits < 32
    ext = lambda on: If(on, If(signed, 1, 2), 0)  # 0 none, 1 signext, 2 zeroext
    cj_ext = If(tgt == APPLE, ext(narrow), If(Or(tgt == SYSV, tgt == WIN), ext(boolean), 0))
    cc_ext = If(Or(tgt == APPLE, tgt == SYSV), ext(narrow), If(tgt == WIN, ext(boolean), 0))
    prove("narrow scalar extension matches Clang on Apple arm64, AAPCS64, Win64", And(scalar, tgt != SYSV), cj_ext == cc_ext)
    control("AAPCS64 no-extension rule applied to Apple arm64", And(scalar, tgt == APPLE), cc_ext == 0)
    res, _ = solve(scalar, tgt == SYSV, cj_ext != cc_ext)
    rep.fact("sysv_narrow_ext", res == sat)

    b = BitVec("b", 8)
    prove("variadic Int8/UInt8 promotion keeps the value", BoolVal(True),
          And(SignExt(24, b) == (ZeroExt(24, b) ^ 0x80) - 0x80, ULE(ZeroExt(24, b), 255)))
    off, a1, a2 = Int("off"), Int("a1"), Int("a2")
    up = lambda x, a: ((x + a - 1) / a) * a
    for w1 in (1, 2, 4, 8):
        for w2 in (1, 2, 4, 8):
            first = up(off, w1)
            second = up(first + w1, w2)
            if (w1, w2) in ((1, 1), (1, 4), (2, 8), (4, 2)):
                prove("LEMMA Darwin packs fixed stack args %d,%d without overlap" % (w1, w2), And(off >= 0, off <= 64),
                      And(second % w2 == 0, second >= first + w1, second + w2 <= up(off, 8) + 16))
    prove("LEMMA Darwin variadic args take one 8-byte slot each", And(i >= 0, i < j, j < 64), 8 * i + 8 <= 8 * j)
    control("fixed-argument packing used for Darwin variadics", And(i == 0, j == 1), i * 4 + 4 == 8 * j)

    # ---------------------------------------------------------------- stack growth
    os_, env = Int("os"), Int("env")
    LINUX, WINDOWS, DARWIN, IOS = range(4)
    GNU, OHOS, ANDROID, SIM, NONE = range(5)
    plat = And(os_ >= 0, os_ <= 3, env >= 0, env <= 4)
    off_flag = Or(os_ == DARWIN, os_ == IOS, env == OHOS, env == ANDROID)
    emitted = If(off_flag, 0, 1)  # CJMetadata: cj-stack-grow defaults to true
    runtime = If(And(os_ != DARWIN, os_ != IOS, env != OHOS, env != ANDROID), 1, 0)
    prove("stackGrowConfig equals RT_DEFAULT_STACK_GROW for every native os/env", plat, emitted == runtime)
    control("one driver path omits --cj-stack-grow=false", plat, IntVal(1) == runtime)
    control("Android/OHOS keyed on os instead of env", plat, If(Or(os_ == DARWIN, os_ == IOS), 0, 1) == runtime)
    y = [BitVec("y%d" % k, 8) for k in range(4)]
    word = Concat(y[3], y[2], y[1], y[0])
    prove("loader reads stackGrowConfig from bits 24..31 = byte 3", BoolVal(True), Extract(7, 0, word >> 24) == y[3])
    control("stackGrowConfig read from byte 2", BoolVal(True), Extract(7, 0, word >> 16) == y[3])
    comdat, macho = Or(os_ == LINUX, os_ == WINDOWS), Or(os_ == DARWIN, os_ == IOS)
    prove("COMDAT is attached exactly on ELF/COFF, never on Mach-O", plat, comdat == Not(macho))
    control("COMDAT attached on every target", plat, BoolVal(True) == Not(macho))
