"""Integer, scalar and IEEE-754 cast paths."""

import re

from core import (
    BC,
    IR,
    TC,
    WA,
    WIDTHS,
    B,
    eq,
    finding,
    fn,
    grab,
    kind,
    limits,
    need,
    number,
    op,
    require,
    resize,
    source,
    typename,
    z,
)


def integers(sg, n):
    src = fn(TC, "GenerateIntegerConversionExpr")
    ext = re.findall(r"builder.Create([SZ]ExtOrTrunc)\(", src[1])[int(not sg)]
    builder = fn(IR, "Create" + ext)
    need(builder[1], "valueWidth < destWidth", "return CreateTrunc(")
    sign = grab("return Create([SZ])Ext\\(", builder[1]) == "S"
    x = z.BitVec("source", n)
    for d in WIDTHS:
        if d == n:
            continue
        if d < n and not sg:
            continue  # same truncation op
        actual = resize(x, d, sign)
        if d > n:
            ref = z.Concat(z.If(z.And(sg, x < 0), B(-1, d - n), B(0, d - n)), x)
            mut = resize(x, d, not sign)
            desc = "swap extension signedness"
        else:
            ref = resize(z.URem(x, 1 << d), d)
            mut = z.Extract(n - 1, n - d, x)
            desc = "take upper bits"
        eq(
            "llvm_cast_" + typename(sg, n) + "_to_" + str(d),
            builder,
            "integer resize vs prefix fill or residue",
            desc,
            actual,
            ref,
            mut,
        )


def rune(sg, n):
    src = fn(TC, "GenerateUnicodeScalarValueCheck")
    need(
        src[1],
        "CreateCondBr(compareResult, throwBlock, endBlock)",
        "CreateAnd(cond2, cond3)",
        "CreateAnd(cond1, cond2)",
        "sourceTyKind == TypeKind.TYPE_UINT16",
    )
    need(
        fn(TC, "GenerateIntegerToRuneTypeCast")[1],
        "GenerateUnicodeScalarValueCheck",
        "CreateZExtOrTrunc",
    )
    b = [number(v) for v in re.findall(r"LLVMConstInt\(llvmType, (\w+), 0\)", src[1])]
    x = z.BitVec("code", n)
    u = resize(x, 64, sg)
    icmps = re.findall(r"LLVMIntPredicate\.(\w+), sourceValue, bound(\d)", src[1])

    def test(i):
        pred, j = icmps[i]
        return op(pred, x, b[int(j) - 1])

    if sg:
        reject = test(0) if n <= 16 else z.Or(test(0), z.And(test(1), test(2)), test(3))
    elif n == 8:
        need(src[1], "sourceTyKind == TypeKind.TYPE_UINT8")
        reject = z.BoolVal(False)
    else:
        reject = z.And(test(4), test(5))
        if n > 16:
            reject = z.Or(reject, test(6))
    interp = fn(BC, "CastOrRaiseExceptionForInt")
    top, start, end = map(
        number, grab(r"codePoint > (\w+) \|\| \(codePoint >= (\w+) && codePoint <= (\w+)", interp[1])
    )
    invalid = z.Or(z.UGT(u, top), z.And(z.UGE(u, start), z.ULE(u, end)))

    def outcome(trap, v):
        return trap, z.If(trap, B(0, 32), v)

    eq(
        "rune_" + typename(sg, n),
        src,
        "native rejection and scalar bits vs BCHIR",
        "sign-extend byte" if not sg and n == 8 else "remove rejection branch",
        outcome(reject, resize(x, 32)),
        outcome(invalid, resize(u, 32)),
        outcome(False, resize(x, 32, True)),
    )
    if n == 32 and not sg:
        wa = fn(WA, "emitNumericCast")[1]
        need(wa, "if (sBits > 0 && dBits > 0)", "if (sw == dw)", "dw == WASM_I32 && dBits > 0")
        widths = fn(WA, "intBitWidth")[1]
        require("TYPE_RUNE" not in widths and "TYPE_RUNE" not in wa, "new Rune lowering")
        need(widths, "case _ => 0")
        need(fn(WA, "wasmValType")[1], "case _ => WASM_I32")
        finding(
            "wasm_rune", z.And(x == start, reject, z.ULT(x, 1 << 31)), wasm_rune=x, native_reject=reject
        )


F = z.Float64()


def fp(v):
    return z.FPVal(float(v), F)


def trunc(x, n, sg):
    return (z.fpToSBV if sg else z.fpToUBV)(z.RTZ(), x, z.BitVecSort(n))


def floats(sg, n):
    from wasm import bounds

    src = fn(WA, "emitNumericCast")
    b = src[1].split("if (isFloat(srcTy) && dBits > 0)")[1].split("return")[0]
    need(
        b,
        "f.op(0x62u8)",
        "emitDefaultConst(f, dw)",
        "f.op(0x9Du8)",
        "f.op(0x63u8)",
        "f.op(0x66u8)",
        "Float64(dMax) + 1.0",
        "f.i64Const(dMin)",
        "f.i64Const(dMax)",
        "f.i32Const(i32Bits(dMax))",
    )
    lo, hi = limits(n, sg)
    a, c = bounds(kind(sg, n))
    if n == 64:
        vals = re.findall(r"(-?\d{15,})\.0", b)
        a = int(vals[0]) if sg else a
        end = int(vals[1 if sg else 2])
    else:
        end = c + 1
    code = re.findall(r"if \(dSigned\) \{ (\w+) \} else \{ (\w+) \}", b)[int(n != 64)][int(not sg)]
    sign = number(code) in (0xAA, 0xB0)
    require(number(code) in (0xAA, 0xAB, 0xB0, 0xB1), code)
    x = z.FP("binary64", F)
    rounded = z.fpRoundToIntegral(z.RTZ(), x)
    nan = z.fpIsNaN(x)
    under = z.fpLT(rounded, fp(a))
    over = z.fpGEQ(rounded, fp(end))
    cast = resize(trunc(rounded, max(n, 32), sign), n)

    def emitted(upper):
        return z.If(z.Not(z.fpEQ(x, x)), B(0, n), z.If(under, B(a, n), z.If(upper, B(c, n), cast)))

    # LLVM fpto[su]i.sat clamps before conversion. Use original x directly.
    ll = fn("codegen/IRBuilderIntrinsic", "CallIntrinsicFloatToIntegerSat")
    intrinsics = re.findall(r'"llvm\.fpto([su])i.sat"', ll[1])
    signed = intrinsics[int(not sg)] == "s"
    ref = z.If(
        nan,
        B(0, n),
        z.If(z.fpLEQ(x, fp(lo)), B(lo, n), z.If(z.fpGEQ(x, fp(hi + 1)), B(hi, n), trunc(x, n, signed))),
    )
    eq(
        "fp64_sat_" + typename(sg, n),
        src,
        "Wasm RTZ then bound checks vs LLVM saturating intrinsic",
        "lower exclusive upper bound to zero",
        emitted(over),
        ref,
        emitted(z.fpGEQ(rounded, fp(0))),
    )
    # Native throwing table encodes an open interval. For Int64 the
    # predecessor of MIN is the first unrepresentable lower integer.
    table = fn(TC, "GetFloat2IntBound")
    need(table[1], "G_FLOAT2INT_BOUND_MAP.get(key)")
    lines, _ = source(table[0]["file"])
    lower, upper = grab(
        r'bounds\["Float64' + typename(sg, n) + r'"\] = \((\w+), (\w+)\)', "\n".join(lines)
    )

    def asfp(t):
        return z.fpBVToFP(B(number(t), 64), F)

    need(fn(TC, "GenerateFloatCondCheckLowerBound")[1], "CreateFCmpOLT(lowerBoundValue, sourceValue")
    need(fn(TC, "GenerateFloatCondCheckUpperBound")[1], "CreateFCmpOLT(sourceValue, upperBoundValue")
    ok = z.And(z.fpLT(asfp(lower), x), z.fpLT(x, asfp(upper)))
    eq(
        "fp64_bounds_" + typename(sg, n),
        table,
        "ordered open interval vs Wasm post-truncation range",
        "include exclusive upper endpoint",
        ok,
        z.Not(z.Or(nan, under, over)),
        z.And(z.fpLT(asfp(lower), x), z.fpLEQ(x, asfp(upper))),
    )
    # Float64 overflow under WRAPPING differs from saturation at max+1.
    need(
        fn(TC, "GenerateFloatToIntegerConvExpr")[1],
        "strategy == OverflowStrategy.THROWING",
        "return irBuilder.CallIntrinsicFloatToIntegerSat",
    )
    need(
        fn(BC, "CastOrRaiseExceptionForFloat")[1],
        "trunc(value.GetFloat())",
        "FloatCastWrappingInt(raw, sizedKind)",
    )
    need(
        fn(BC, "FloatCastWrappingInt")[1],
        "OverflowStrategy.WRAPPING",
        "UInt64(raw)",
        "Float64Mod2Pow64(raw)",
    )
    if n == 8 and sg:
        wrapped = resize(trunc(x, 64, True), 8)
        finding(
            "float_wrapping",
            z.And(z.fpEQ(x, fp(128)), over, wrapped != ref, wrapped != emitted(over)),
            bchir=wrapped,
            llvm=ref,
            wasm=emitted(over),
        )


def float_mod():
    src = fn(BC, "Float64Mod2Pow64")
    offset, mask, bias, frac = grab(r"bits >> (\d+)\) & (\w+)\) - (\d+).*?shift = exp - (\d+)", src[1])
    cutoff = int(grab(r"if \(shift >= (\d+)\)", src[1]))
    bit, mm = grab(r"1u64 << (\d+)\) \| \(bits & (\w+)\)", src[1])
    need(src[1], "mag = mantissa << UInt64(shift)", "0u64 - mag", "bits >> 63")
    bits = z.BitVec("ieee", 64)
    exp = z.Extract(62, 52, bits)
    shift = (z.LShR(bits, int(offset)) & number(mask)) - int(bias) - int(frac)
    mantissa = (1 << int(bit)) | (bits & number(mm))
    mag = z.If(shift >= cutoff, B(0, 64), mantissa << shift)
    actual = z.If(bits < 0, -mag, mag)
    # Exact significand scaled in 128 bits, then modular projection.
    sig = z.Concat(B(1, 1), z.Extract(51, 0, bits))
    full = resize(sig, 128) << resize(exp - 1075, 128)
    ref = resize(z.If(z.Extract(63, 63, bits) == 1, -full, full), 64)
    eq(
        "fp64_wrap_vanish",
        src,
        "integral powers with at least 64 trailing zeros",
        "return significand instead of zero",
        actual,
        B(0, 64),
        mantissa,
        z.And(z.UGE(exp, 1139), z.ULT(exp, 2047)),
    )
    wrap = fn(BC, "FloatCastWrappingInt")
    need(wrap[1], "raw.isNaN() || raw.isInf()", "return 0")
    for n in WIDTHS:
        # On the in-range paths signed/unsigned Int64 conversions are exact.
        # For integral inputs with exponent < 52, use the corresponding
        # right shift of the significand, including zero/subnormal handling.
        raw = z.fpBVToFP(bits, F)
        small = trunc(raw, 64, True)
        smallmag = z.LShR(resize(sig, 64), 1075 - resize(exp, 64))
        projected = z.If(bits < 0, -smallmag, smallmag)
        expected = resize(z.If(exp == 2047, B(0, 64), z.If(z.ULT(exp, 1075), projected, ref)), n)
        val = z.If(z.Or(z.fpIsNaN(raw), z.fpIsInf(raw)), B(0, 64), z.If(z.ULT(exp, 1075), small, actual))
        eq(
            "fp64_wrap_low_" + str(n),
            wrap,
            "BCHIR truncation and wrapping vs IEEE significand residue",
            "use zero for large magnitudes",
            resize(val, n),
            expected,
            resize(z.If(z.ULT(exp, 1075), small, B(0, 64)), n),
        )


def build():
    for sg in (True, False):
        for n in WIDTHS:
            integers(sg, n)
            rune(sg, n)
            floats(sg, n)
    float_mod()
