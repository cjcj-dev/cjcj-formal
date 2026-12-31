"""LLVM instruction semantics, CHIR overflow flags, and the power expansion."""

import operator
import re

from core import (
    AO,
    BC,
    IR,
    OD,
    OV,
    WIDTHS,
    B,
    arm,
    clamp,
    eq,
    finding,
    fn,
    grab,
    kind,
    limits,
    llvm_width,
    need,
    number,
    op,
    require,
    resize,
    typename,
    z,
)


def instruction(k, sg):
    a = arm(fn(IR, "CreateBinaryTyped")[1].split("} else {\n                result = match")[-1], k)
    ops = re.findall(r"LLVMBuild(\w+)\(", a)
    if len(ops) == 2:
        need(a, "if (IsUnsignedOperand(compareType))")
        return ops[int(sg)]
    return ops[0]


def intrinsic(src, k, sg):
    a, b = grab(r'IsSignedOverflowType\(ty\)\) \{ "llvm\.(.)" \} else \{ "llvm\.(.)" \}', src[1])
    return grab(r"kind == ExprKind\." + k + r'\) \{\s*return prefix \+ "(\w+)\.', src[1]), (
        a if sg else b
    ) == "s"


def option(overflow, v):
    body = fn(OD, "EmitIntegerOption")[1]
    need(
        body,
        "CreateStore(none, ir.CreateStructGEP(option.GetLLVMType(), slot, 0u32))",
        "CreateSelect(none, zero, value)",
        "slot, 1u32)",
    )
    zero = int(grab(r"LLVMTypeOf\(value\), (\d+)u64", body))
    return overflow, z.If(overflow, B(zero, v.size()), v)


def arith(sg, n, k):
    name = typename(sg, n) + "_" + k.lower()
    x, y = z.BitVecs("x y", n)
    lo, hi = limits(n, sg)
    # One extra sign bit above the full product, also for unsigned subtraction.
    w = 2 * n if k == "MUL" else n + 1
    t = op(k, resize(x, w, sg), resize(y, w, sg))
    wide = resize(t, w + 1, sg or k == "SUB")
    overflow = z.Or(wide < lo, wide > hi)
    ref = resize(t, n)
    raw = op(instruction(k, sg), x, y)
    # Compare modular LLVM result re-extended to the mathematical residue.
    eq(
        name + "_wrap",
        fn(IR, "CreateBinaryTyped"),
        "low bits of full precision " + k,
        "replace " + k + " by xor",
        resize(raw, w),
        t & ((1 << n) - 1),
        resize(x ^ y, w),
        witness=z.And(x == 2, y == 3) if k == "MUL" else None,
    )
    src = fn(OD, "OverflowIntrinsicName")
    intrinsic_op, signed = intrinsic(src, k, sg)
    p = op(intrinsic_op, resize(x, w, signed), resize(y, w, signed))
    if k == "MUL" and n >= 32:
        # Verify the intrinsic consumers for ANY full product. Low-word
        # multiplication itself is proved by the wrapping VC above.
        require(intrinsic_op == "mul" and signed == sg, src[0])
        p = z.BitVec("full_product", w)
        wide = resize(p, w + 1, sg)
        overflow = z.Or(wide < lo, wide > hi)
        ref = resize(p, n)
    r = resize(p, n)
    flag = resize(r, w, signed) != p
    need(
        fn(OD, "GenerateCheckedOverflowBinary")[1],
        "CreateExtractValue(overflowPair, 1u32)",
        "CreateExtractValue(overflowPair, 0u32)",
    )
    need(
        fn(OD, "EmitOverflowCheck")[1],
        "EmitIntegerOption(irBuilder, option, overflowFlag, loadValue())",
        "CreateSelect(overflowFlag, limit, loadValue())",
    )
    witness = z.And(x == hi, y == 2, p == hi * 2) if k == "MUL" else None
    eq(
        name + "_checked",
        src,
        "overflow pair and canonical Option payload vs widened range",
        "lose overflow tag",
        option(flag, r),
        (overflow, z.If(overflow, B(0, n), ref)),
        option(z.BoolVal(False), r),
        witness=witness,
    )
    if k == "MUL":
        src = fn(OD, "SaturationLimit")
        need(src[1], "ExprKind.BITXOR, left, right", "signBit - 1u64", "{ UInt64.Max }")
        pred = grab(r"LLVMIntPredicate\.(\w+), signs, zero", src[1])
        positive = op(pred, x ^ y, 0) if sg else z.BoolVal(True)
        limit = z.If(positive, B(hi, n), B(lo, n))
        # Direction of a nonzero mathematical product is determined by its operands.
        neg = z.Xor(x < 0, y < 0) if sg else z.BoolVal(False)
        expect = z.If(overflow, z.If(neg, B(lo, n), B(hi, n)), ref)
        actual = z.If(flag, limit, r)
        mutant = z.If(flag, B(0, n), r)
    else:
        src = fn(OD, "SaturatingIntrinsicName")
        inst, signed = intrinsic(src, k, sg)
        u = op(inst, resize(x, w, signed), resize(y, w, signed))
        actual = clamp(resize(u, w + 1, signed or inst == "sub"), n, signed)
        mutant = raw
        # Independently translate the threshold comparisons used by CHIR.
        chir = fn(OV, "Is" + ("Signed" if sg else "Unsigned") + k.title() + "Overflow")
        body = chir[1]
        expr = grab(r"let overflow = ([^\n]+)", body)
        if sg:
            tests = re.findall(r"y ([<>]) 0 && x ([<>]) (\w+) ([+-]) y", expr)
            require(len(tests) == 2, expr)
            cmp = {"<": operator.lt, ">": operator.gt}
            ov = z.Or(
                *[
                    z.And(
                        cmp[c](y, 0),
                        cmp[d](
                            x,
                            op(
                                "ADD" if e == "+" else "SUB",
                                B({"minValue": lo, "maxValue": hi}[bnd], n),
                                y,
                            ),
                        ),
                    )
                    for c, d, bnd, e in tests
                ]
            )
        else:
            ov = {"x > maxValue - y": z.UGT(x, B(hi, n) - y), "x < y": z.ULT(x, y)}[expr]
        branches = grab(r"if \(wrapped > x\) \{ (\w+) \} else \{ (\w+) \}", body)
        low, high = [B({"minValue": lo, "maxValue": hi, "0u64": 0}[v], n) for v in branches]
        expect = z.If(ov, z.If(op("SGT" if sg else "UGT", raw, x), low, high), raw)
        eq(
            name + "_chir_flag",
            chir,
            "CHIR threshold check vs widened overflow",
            "replace strict overflow by endpoint-inclusive check",
            ov,
            overflow,
            z.Or(ov, wide == hi),
        )
    eq(
        name + "_sat",
        src,
        "saturating "
        + k
        + " vs "
        + ("product direction and bounds" if k == "MUL" else "CHIR wrap and clamp"),
        "zero overflow limit" if k == "MUL" else "drop saturation",
        actual,
        expect,
        mutant,
        witness=witness,
    )


def divrem(sg, n, k):
    src = fn(OD, "GenerateOverflowDivOrMod")
    ck = fn(OD, "EmitCheckedDivOrMod")
    zero = fn(OD, "GenerateDivOrModThrowingOnZero")
    body = src[1]
    need(
        body,
        "1u64 << UInt64(bitWidth - 1u32)",
        "(1u64 << UInt64(bitWidth)) - 1u64",
        "if (kind == ExprKind.MOD)",
        "LLVMConstInt(elemLLVMType, 0u64, 0)",
        "LLVMConstInt(elemLLVMType, maxBits, 1)",
        "resultType, overflowFlag)",
    )
    pred = grab(r"LLVMIntPredicate\.(\w+), rhsValue, zeroValue", zero[1])
    p, q = re.findall(r"LLVMIntPredicate\.(\w+), (?:lhsValue|rhsValue),", body)
    nmin = number(grab(r"minBits = .*?\{ (\w+) \}", body)) if n == 64 else (1 << (n - 1))
    x, y = z.BitVecs("dividend divisor", n)
    lo, hi = limits(n, sg)
    edge = z.And(op(p, x, nmin), op(q, y, -1)) if sg else z.BoolVal(False)
    trap = op(pred, y, 0)
    refedge = z.And(x < 0, -x == x, y + 1 == 0) if sg else z.BoolVal(False)
    f = instruction(k, sg)
    refop = ("S" if sg else "U") + ("DIV" if k == "DIV" else "REM")
    normal = op(refop, x, y)
    name = typename(sg, n) + "_" + k.lower()
    # In normal paths both machines have the same primitive semantics.
    # Verify the reachability of poison too, independently of the result.
    special = 0 if k == "MOD" else lo
    value = z.If(edge, B(special, n), op(f, x, y))
    ref = z.If(refedge, B(special, n), normal)
    unsafe = z.And(z.Not(trap), z.Not(edge), z.Or(z.ULT(y, 1), refedge))
    eq(
        name + "_guarded",
        src,
        "zero exception, safe LLVM domain and wrapping result",
        "omit divisor-zero branch",
        (trap, unsafe, value),
        (z.ULT(y, 1), False, ref),
        (z.BoolVal(False), unsafe, value),
    )
    if sg and k == "DIV":
        eq(
            name + "_sat",
            src,
            "saturating quotient on nonzero divisor",
            "return MIN on overflow",
            z.If(edge, B(hi, n), op(f, x, y)),
            z.If(refedge, B(hi, n), normal),
            value,
            y != 0,
        )
    safe = int(grab(r"CreateSelect\(overflow, .*?\), (\d+)u64", ck[1]))
    d = z.If(edge, B(safe, n), y)
    tag = option(edge, op(f, x, d))[0]
    # Check against the checked intrinsic's own MIN/-1 tag policy.
    # Avoid expensive reasoning about two unrelated divisions by checking
    # exact operands on every path with a visible quotient/remainder.
    if sg:
        if k == "DIV":
            eq(
                name + "_checked",
                ck,
                "checked intrinsic tag and safe divisor for " + k,
                "select zero divisor on overflow",
                (tag, op(pred, d, 0), z.If(tag, B(0, n), d)),
                (refedge, y == 0, z.If(refedge, B(0, n), y)),
                (tag, z.If(edge, True, op(pred, d, 0)), z.If(tag, B(0, n), d)),
            )
        if k == "MOD":
            need(
                fn(BC, "BinRegOpInt")[1],
                "ExprKind.MOD",
                "OverflowChecker.IsIntOverflow(sizedKind, exprKind",
                "PushIfNotOverflow",
            )
            m = fn(OV, "IsSignedModOverflow")[1]
            need(m, "x == minValue && y == -1", "return IntOverflowResult(false, 0)")
            finding(
                name + "_tag",
                z.And(x == lo, y == -1, tag),
                native_none=tag,
                chir_overflow=z.BoolVal(False),
            )
    else:
        # No MIN/-1 exceptional edge. Test the checked Option against
        # a widened, zero-extended divisor with a separate zero exit.
        eq(
            name + "_checked",
            ck,
            "unsigned checked result and zero exit",
            "use sign test for zero",
            (op(pred, d, 0), option(edge, op(f, x, d))),
            (resize(y, n + 1) == 0, (False, normal)),
            (d < 0, option(edge, op(f, x, d))),
        )


def shifts(sg, n):
    src = fn(AO, "EmitShiftCountGuard")
    p, q = re.findall(r"LLVMIntPredicate\.(\w+), count,", src[1])
    x = z.BitVec("operand", n)
    count = z.BitVec("count", 64)
    trap = op(p, count, n)
    negative = op(q, count, 0)
    for k in ("LSHIFT", "RSHIFT"):
        if k == "LSHIFT" and not sg and n == 64:
            continue
        raw = op(instruction(k, sg), x, resize(count, n))
        v = resize(x, 64, sg)
        ref = resize(op("SHL" if k == "LSHIFT" else "ASHR" if sg else "LSHR", v, count), n)

        def outcome(t, neg, r):
            return z.If(t, z.If(neg, 1, 2), 0), z.If(t, B(0, n), r)

        eq(
            typename(sg, n) + "_" + k.lower(),
            src,
            "signed count classification before narrowing and shifted low bits",
            "accept count equal to width",
            outcome(trap, negative, raw),
            outcome(z.Or(count < 0, count >= n), count < 0, ref),
            outcome(z.UGT(count, n), negative, raw),
        )


def powers():
    src = fn(OD, "EmitSmallIntegerPower")
    limit = int(grab(r"Below\(value, (\d+)u64", fn(AO, "SmallPowerExponent")[1]))
    half, mod = map(int, grab(r"exponent / (\d+).*?exponent % (\d+)", src[1]))
    one = int(grab(r"LLVMTypeOf\(base\), (\d+)u64", src[1]))
    need(src[1], "half, half, earlierOverflow", "square, base, overflow", "return (base, ir.GetFalse())")
    need(fn(OD, "EmitPowerProduct")[1], "ir.CreateOr(earlierOverflow", "ExprKind.MUL, a, b")
    base = z.BitVec("base", 64)

    def rec(e, mut):
        if e == 0:
            return B(0 if mut else one, 64)
        if e == 1:
            return base
        h = rec(e // half, mut)
        sq = h * h
        return sq if (e % mod == 0) != (mut and e == exponent) else sq * base

    small = z.BitVec("zero_or_one", 64)
    first = z.If(small == 0, B(one, 64), base)
    eq(
        "Int64_pow_base_cases",
        src,
        "exponents zero and one vs affine interpolation",
        "return zero for exponent zero",
        first,
        1 + small * (base - 1),
        z.If(small == 0, B(0, 64), base),
        z.ULE(small, 1),
    )
    ref = B(1, 64)
    for exponent in range(limit):
        # Compare recursive grouping with the linear multiplication chain.
        actual = rec(exponent, False)
        if exponent >= 2:
            eq(
                f"Int64_pow_{exponent}",
                src,
                "square-and-multiply vs linear modular power",
                "swap final parity branch",
                actual,
                ref,
                rec(exponent, True),
                witness=base == 2,
            )
        ref = ref * base
    # Composition of checked products for all possible preceding flags and
    # all mathematical products. This is a local lemma, independent of the tree.
    prod = z.BitVec("exact_signed_product", 128)
    earlier = z.Bool("earlier")
    low = resize(prod, 64)
    ov = resize(low, 128, True) != prod
    lo, hi = limits(64, True)
    eq(
        "power_checked_accumulate",
        fn(OD, "EmitPowerProduct"),
        "sticky overflow and low product",
        "forget prior overflow",
        (z.Or(earlier, ov), low),
        (z.Or(earlier, prod < lo, prod > hi), resize(prod, 64)),
        (ov, low),
    )
    lim = fn(OD, "SaturationLimit")
    mask = int(grab(r"parity = .*?expTy, (\d+)u64", lim[1]))
    exp = z.BitVec("exponent", 64)
    eq(
        "power_sat_direction",
        lim,
        "overflow limit from base sign and exponent parity",
        "ignore parity",
        z.Or(base > 0, (exp & mask) == 0),
        z.Not(z.And(base < 0, z.URem(exp, 2) == 1)),
        base > 0,
        z.And(z.Or(base > 1, base < -1), z.UGE(exp, 2)),
    )


def build():
    for sg in (True, False):
        for n in WIDTHS:
            require(llvm_width(sg, n) == n, kind(sg, n))
            for k in ("ADD", "SUB", "MUL"):
                arith(sg, n, k)
            for k in ("DIV", "MOD"):
                divrem(sg, n, k)
            shifts(sg, n)
    powers()
    checked_powers()


def checked_powers():
    """Lift the sticky flag through each tree over exact products.

    Once a product has overflowed the wrapped payload is unobservable on
    checked/saturating paths, so we can continue tracking the exact product.
    A real-domain superset permits a fast polynomial proof for integer bases.
    """
    src = fn(OD, "EmitSmallIntegerPower")
    divisor, mod = map(int, grab(r"exponent / (\d+).*?exponent % (\d+)", src[1]))
    limit = int(grab(r"Below\(value, (\d+)u64", fn(AO, "SmallPowerExponent")[1]))
    need(
        fn(OD, "GenerateOverflowCheckPow")[1],
        "exponent, Some(lhs)",
        "EmitOverflowCheck(irBuilder, overflow",
    )
    need(fn(OD, "SaturationLimit")[1], "LLVMIntPredicate.SGT, left, zero", "LLVMIntPredicate.EQ, parity")
    x = z.Real("exact_base")
    lo, hi = limits(64, True)

    def rec(e):
        if e == 1:
            return x, z.BoolVal(False)
        h, f = rec(e // divisor)
        p = h * h
        f = z.Or(f, p < lo, p > hi)
        if e % mod:
            p = p * x
            f = z.Or(f, p < lo, p > hi)
        return p, f

    linear = x
    for e in range(2, limit):
        linear = linear * x
        p, flag = rec(e)
        positive = z.Or(x > 0, e % 2 == 0)
        saturation = z.If(positive, z.RealVal(hi), z.RealVal(lo))
        expected = (z.Or(linear < lo, linear > hi), z.If(linear > hi, hi, z.If(linear < lo, lo, linear)))
        eq(
            "Int64_checked_sat_pow_" + str(e),
            src,
            "sticky overflow and saturation vs exact power",
            "clear overflow flag at root",
            (flag, z.If(flag, saturation, p)),
            expected,
            (z.BoolVal(False), p),
            z.And(x >= lo, x <= hi),
        )
