"""Translate codegen guards, constants, LLVM operations and overflow outcomes."""

import operator
import re

import z3 as z

from core import (
    ARITH,
    CAST,
    CG,
    OV,
    body,
    bounds,
    bv,
    capture,
    check,
    cmp,
    extend,
    low,
    need,
    outcome,
    refinement,
    require,
    source,
)

OPS = {"add": operator.add, "sub": operator.sub, "mul": operator.mul}


def powers():
    gate = body(ARITH, "SmallPowerExponent")
    cap = int(capture(gate.code, r"IsConstantNonNegativeBelow\(value, (\d+)u64"))
    need(body(OV, "IsConstantNonNegativeBelow").code, "(bits & signBit) == 0u64 && bits < limit")
    need(
        body(ARITH, "CreateFastPowerCallForInt64PowerUInt64").code,
        "SmallPowerExponent(rightVal.GetRawValue())",
        "leftVal.GetRawValue(), exponent, None)",
    )
    x, e = z.BitVecs("base exponent", 64)
    check(
        gate,
        "small_power_domain",
        z.ULE(e, 8),
        z.And(e >= 0, z.ULT(e, cap)),
        z.And(e >= 0, z.ULE(e, cap)),
        "constant expansion covers exponents 0 through 8",
        "inclusive threshold",
    )
    site = body(OV, "EmitSmallIntegerPower")
    need(
        site.code,
        "exponent == 0",
        "exponent == 1) { return (base,",
        "half, half, earlierOverflow)",
        "return (square, overflow)",
        "square, base, overflow)",
    )
    one, divisor, mod = map(
        int,
        capture(site.code, r"LLVMTypeOf\(base\), (\d+)u64.*exponent / (\d+).*exponent % (\d+) == 0"),
    )
    product = body(OV, "EmitPowerProduct").code
    op = OPS[capture(product, r"CreateBinary\(ExprKind\.(\w+), a, b").lower()]

    def expand(n, bad=False):
        if n < 2:
            return x if n else bv(one, 64)
        h = expand(n // divisor)
        square = op(h, h)
        return (
            (op(square, x) if n % mod == 0 else square)
            if bad
            else (square if n % mod == 0 else op(square, x))
        )

    # Handle the two terminal cases with a symbolic one-bit exponent.
    result = z.If(e == 0, expand(0), expand(1))
    check(
        site,
        "pow_base_cases",
        bv(1, 64) + e * (x - 1),
        result,
        z.If(e == 0, x, expand(0)),
        "power identity and exponent-one result",
        "exchange terminal cases",
        z.ULE(e, 1),
    )
    for n in range(2, cap):
        # Compare to a left fold in the residue ring, with a wider first multiply.
        reference = low(extend(x, 128) * extend(x, 128), 64)
        for _ in range(n - 2):
            reference *= x
        check(
            site,
            f"pow_i64_{n}",
            reference,
            expand(n),
            expand(n, True),
            f"squaring preserves low 64 bits of x^{n}",
            "invert final parity branch",
        )


def shifts():
    guard = body(ARITH, "EmitShiftCountGuard")
    out, neg = capture(guard.code, r"Predicate\.(\w+), count, width.*Predicate\.(\w+), count, zero")
    need(
        guard.code,
        "CreateCondBr(outOfRange, blocks[0], ok)",
        "CreateCondBr(isNegative, blocks[1], tooLarge)",
    )
    masked = body(OV, "IsProvenInBoundsShiftCount")
    need(masked.code, "ExprKind.BITAND", "IsConstantNonNegativeBelow(c, leftBitWidth)")
    for w, cw in [(8, 64), (16, 32), (32, 64), (64, 32)]:
        x, m = z.BitVecs("count mask", cw)

        def path(pred, x=x, w=w):
            return z.If(cmp(pred, x, w), z.If(cmp(neg, x, 0), 1, 2), 0)

        check(
            guard,
            f"shift_i{w}_count_i{cw}",
            z.If(x < 0, 1, z.If(x >= w, 2, 0)),
            path(out),
            path("UGT"),
            "signed shift exception class before count conversion",
            "allow count equal to width",
        )
        refinement(
            masked,
            f"shift_mask_i{w}",
            z.And((x & m) >= 0, (x & m) < w),
            z.And(m >= 0, z.ULT(m, w)),
            z.And(m >= 0, z.ULE(m, w)),
            "elided guard on a masked count",
            "accept mask equal to width",
        )


def arithmetic():
    throw = body(OV, "OverflowIntrinsicName")
    sat = body(OV, "SaturatingIntrinsicName")
    direct = body(CG + "IRBuilderArithmetic.cj", "CreateBinaryTyped")
    need(
        body(ARITH, "GenerateArithmeticOperation").code,
        "CreateBinaryTyped(kind, leftValue.GetRawValue(), rightValue.GetRawValue()",
    )
    need(
        body(OV, "GenerateOverflowBinary").code,
        "GenerateSaturatingBinaryIntOp(",
        "GenerateThrowingBinaryIntOp(",
    )
    need(
        body(OV, "EmitOverflowCheck").code,
        "CreateCondBr(expectedFlag, blocks[1], blocks[0])",
        "SetInsertPoint(blocks[1])",
        "CreateOverflowOrArithmeticException(",
    )
    need(
        body(OV, "GenerateCheckedOverflowBinary").code,
        "CreateExtractValue(overflowPair, 1u32)",
        "CreateExtractValue(overflowPair, 0u32)",
    )
    for w in (32, 64):
        a = z.BitVec("a", w)
        high, bottom = z.BitVec("high", w - 16), z.BitVec("bottom", 16)
        b = extend(bottom, w) + extend(high, w) * 65536
        for kind in ("add", "sub", "mul"):
            actual = capture(
                direct.code, rf"case ExprKind\.{kind.upper()} => unsafe {{ LLVMBuild(Add|Sub|Mul)\("
            ).lower()
            value = OPS[actual](a, b)
            # Algebraic CHIR reference, independent of LLVMBuild* selection.
            ref = {
                "add": a - (-b),
                "sub": a + (~b) + 1,
                "mul": a * extend(bottom, w) + a * extend(high, w) * 65536,
            }[kind]
            check(
                direct,
                f"wrap_{kind}_{w}",
                ref,
                value,
                a + b if actual != "add" else a - b,
                "modular CHIR expression equals selected LLVM operation",
                "replace opcode with add or sub",
            )
        for signed in (True, False):
            ty = ("i" if signed else "u") + str(w)
            lo, hi = bounds(w, signed)
            for kind in ("add", "sub"):
                wide = OPS[kind](extend(a, w + 2, signed), extend(b, w + 2, signed))
                bad = z.Or(wide < lo, wide > hi)
                for site in (throw, sat):
                    prefixes = capture(
                        site.code, r'IsSignedOverflowType\(ty\)\) { "llvm\.(.)" } else { "llvm\.(.)"'
                    )
                    s = prefixes[0 if signed else 1] == "s"
                    op, mode = capture(
                        site.code,
                        rf'kind == ExprKind\.{kind.upper()}\) {{ return prefix \+ "(\w+)\.(.*?)"',
                    )
                    r = OPS[op](a, b)
                    if s:
                        v = (a ^ r) & ((b ^ r) if op == "add" else (a ^ b))
                        ov = v < 0
                        limit = z.If(a < 0, bv(lo, w), bv(hi, w))
                    else:
                        ov = z.ULT(r, a) if op == "add" else z.ULT(a, b)
                        limit = bv(hi if op == "add" else lo, w)
                    if mode == "with.overflow":
                        check(
                            site,
                            f"throw_{kind}_{ty}",
                            outcome(bad, low(wide, w)),
                            outcome(ov, r),
                            outcome(z.BoolVal(False), r),
                            "exception and normal bits versus widened result",
                            "drop intrinsic overflow flag",
                        )
                    else:
                        require(mode == "sat", mode)
                        expected = z.If(wide < lo, bv(lo, w), z.If(wide > hi, bv(hi, w), low(wide, w)))
                        check(
                            site,
                            f"sat_{kind}_{ty}",
                            expected,
                            z.If(ov, limit, r),
                            r,
                            "saturating intrinsic versus widened clamp",
                            "emit wrapping operation",
                        )


def narrow():
    site = body(CAST, "GenerateIntegerConversionExpr")
    need(
        site.code,
        "CreateSExtOrTrunc(",
        "CreateZExtOrTrunc(",
        "GenerateOverflowSaturatingBasicBlock(",
        "GenerateOverflowThrowingBasicBlock(",
    )
    lower = body(CAST, "GenerateCondCheckLowerBound").code
    upper = body(CAST, "GenerateCondCheckUpperBound").code
    need(
        lower,
        "IsUInt2Int(sourceTy, targetTy)) { return irBuilder.GetTrue()",
        "0u64, 0)",
        "GetIntMaxOrMin(irBuilder, targetTy, false)",
    )
    need(
        body(CAST, "GenerateOverflowSaturatingBasicBlock").code,
        "[typecastValue, retMin, retMax]",
        "[upperBoundOK, lowerBoundOverflow, upperBoundOverflow]",
    )
    need(
        body(CAST, "GenerateOverflowThrowingBasicBlock").code,
        "checkLowerBound(), lowerBoundOK, lowerBoundOverflow",
        "checkUpperBound(), upperBoundOK, upperBoundOverflow",
    )
    predicates = {
        name: pred
        for pred, name in re.findall(r'LLVMIntPredicate\.(\w+), [^()]*?name: "([\w.]+)"', lower + upper)
    }
    for w in (16, 32, 64):
        x = z.BitVec("src", w)
        for d in (8, 16, 32):
            if d >= w:
                continue
            for src in ("i", "ui"):
                for dst in ("i", "ui"):
                    if src != dst:
                        helper = (
                            "NeedsIntToUIntConversion" if src == "i" else "NeedsUIntToIntConversion"
                        )
                        clause = body(CAST, helper).code
                        if src == "ui" and w == 64:
                            need(clause, "case _ => false")
                            require("TYPE_UINT64 =>" not in clause, "unexpected UInt64 promotion")
                        else:
                            op, threshold = capture(
                                clause,
                                rf"TYPE_{src.upper()}NT{w} => TypeKindIndex\(targetTyKind\) (>=?) TypeKindIndex\(TypeKind.TYPE_{dst.upper()}NT(\d+)",
                            )
                            require(
                                not (d >= int(threshold) if op == ">=" else d > int(threshold)),
                                "expected comparison at source width",
                            )
                    key = src + "2" + dst
                    name = f"narrow_{src}{w}_{dst}{d}"
                    signed = dst == "i"
                    table = body(CG + "CGUtils.cj", "GetIntMaxOrMin" if signed else "GetUIntMax").code
                    bits = int(
                        capture(table, rf"TYPE_{dst.upper()}NT{d} => [^,]*?Int(\d+)\.(?:Min|Max)")
                    )
                    lo, hi = bounds(bits, signed)
                    lower_ok = (
                        cmp(predicates[key + ".lower"], bv(lo, w), x) if src == "i" else z.BoolVal(True)
                    )
                    u = cmp(predicates[key + ".upper"], x, bv(hi, w))

                    # Both observables: exception flag and saturation PHI, including on overflow.
                    def emit(upper_ok, lower_ok=lower_ok, x=x, d=d, lo=lo, hi=hi):
                        result = z.If(lower_ok, z.If(upper_ok, low(x, d), bv(hi, d)), bv(lo, d))
                        return z.Concat(z.If(z.And(lower_ok, upper_ok), bv(0, 1), bv(1, 1)), result)

                    v = extend(x, w + 1, src == "i")
                    mn, mx = bounds(d, signed)
                    sat = z.If(v < mn, bv(mn, d), z.If(v > mx, bv(mx, d), low(v, d)))
                    fits = extend(low(v, d), w + 1, signed) == v
                    ref = z.Concat(z.If(fits, bv(0, 1), bv(1, 1)), sat)
                    check(
                        site,
                        name,
                        ref,
                        emit(u),
                        emit(z.BoolVal(True)),
                        "throwing and saturating narrowing versus round trip and clamp",
                        "omit upper check",
                    )


def floats():
    finite = body(CAST, "GenerateCondCheckInfiniteOrNaN")
    need(
        finite.code,
        "CreateAnd(integerValue, exponentValue)",
        "LLVMIntPredicate.NE, andValue, exponentValue",
    )
    need(body(CAST, "GetFloat2IntBound").code, "G_FLOAT2INT_BOUND_MAP.get(key)")
    for side, i, operands in [
        ("Lower", 0, "lowerBoundValue, sourceValue"),
        ("Upper", 1, "sourceValue, upperBoundValue"),
    ]:
        need(
            body(CAST, "GenerateFloatCondCheck" + side + "Bound").code,
            f"targetTy)[{i}]",
            "Bound == 0u64) { return irBuilder.GetTrue()",
            "CreateFCmpOLT(" + operands,
        )
    site = body(CAST, "GenerateFloatToIntegerConvExpr")
    need(
        site.code,
        "Some(checkInfOrNaN), checkLowerBound, checkUpperBound",
        "CreateFPToSI(",
        "CreateFPToUI(",
    )
    for w, sort in [(16, z.Float16()), (32, z.Float32()), (64, z.Float64())]:
        bits = z.BitVec("ieee", w)
        x = z.fpBVToFP(bits, sort)
        mask = int(capture(finite.code, rf"TYPE_FLOAT{w}\] = \({w}u32, (0x\w+?)u64"), 16)
        ok = bits & mask != mask
        valid = z.Not(z.Or(z.fpIsNaN(x), z.fpIsInf(x)))
        check(
            finite,
            f"finite_f{w}",
            valid,
            ok,
            (bits & (mask >> 1)) != (mask >> 1),
            "exponent test versus IEEE finite class",
            "move exponent mask one bit",
        )
        for d in (8, 16, 32, 64):
            for signed in (True, False):
                key = f"Float{w}{'' if signed else 'U'}Int{d}"
                a, b = [
                    int(t, 0)
                    for t in capture(source(CAST), rf'bounds\["{key}"\] = \((\w+)u64, (\w+)u64\)')
                ]

                def bound(raw, sort=sort):
                    return z.fpToFP(z.RNE(), z.fpBVToFP(bv(raw, 64), z.Float64()), sort)

                lower_ok = z.fpLT(bound(a), x) if a else z.BoolVal(True)
                u = z.fpLT(x, bound(b)) if b else z.BoolVal(True)
                # Independent oracle: round first, compare in binary64 (exact extension).
                truncated = z.fpToFP(z.RNE(), z.fpRoundToIntegral(z.RTZ(), x), z.Float64())
                lo, hi = bounds(d, signed)
                ref = z.And(
                    valid,
                    z.fpGEQ(truncated, z.FPVal(lo, z.Float64())),
                    z.fpLT(truncated, z.FPVal(hi + 1, z.Float64())),
                )
                # Float16 can have no finite upper overflow. Mutate the
                # exponent test for that specialization instead.
                finite_upper = b and not (w == 16 and d == 16 and not signed)
                mutant = z.And(ok, lower_ok) if finite_upper else z.And(bits & mask != 0, lower_ok, u)
                check(
                    site,
                    "cast_" + key,
                    ref,
                    z.And(ok, lower_ok, u),
                    mutant,
                    "throwing FP guard versus representability after RTZ",
                    "remove upper test"
                    if finite_upper
                    else "compare exponent with zero instead of all ones",
                )


def rune():
    site = body(CAST, "GenerateUnicodeScalarValueCheck")
    c = site.code
    values = [int(v, 0) for v in re.findall(r"LLVMConstInt\(llvmType, (\w+)u64", c)]
    need(
        c,
        "CreateAnd(cond2, cond3)",
        "CreateOr(combo2, cond4)",
        "CreateOr(combo1, cond3)",
        "CreateCondBr(compareResult, throwBlock, endBlock)",
    )
    for w in (32, 64):
        x = z.BitVec("codepoint", w)
        for s in (True, False):
            predicates = re.findall(r"LLVMIntPredicate\.(\w+), sourceValue, bound(\d)", c)
            p = [cmp(op, x, values[int(i) - 1]) for op, i in (predicates[:4] if s else predicates[4:])]
            other = z.Or(p[0], p[-1]) if s else p[-1]
            invalid = z.Or(other, z.And(p[-3], p[-2]))
            ref = z.Or(z.UGE(x, 0x110000), z.LShR(x, 11) == 27)
            check(
                site,
                f"rune_{'i' if s else 'u'}{w}",
                ref,
                invalid,
                other,
                "reject invalid scalar values before truncation",
                "drop surrogate interval",
            )


def build():
    powers()
    shifts()
    arithmetic()
    narrow()
    floats()
    rune()
