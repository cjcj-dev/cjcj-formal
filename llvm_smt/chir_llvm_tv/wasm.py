"""Decode selected straight-line Wasm builder sequences into Z3 terms."""

import operator
import re

import z3 as z

from core import (
    CAST,
    WASM,
    body,
    bounds,
    bv,
    capture,
    check,
    extend,
    low,
    need,
    outcome,
    require,
    source,
)

BINARY = {
    0x71: operator.and_,
    0x72: operator.or_,
    0x73: operator.xor,
    0x74: operator.lshift,
    0x75: operator.rshift,
    0x76: z.LShR,
    0x7C: operator.add,
    0x7D: operator.sub,
    0x7E: operator.mul,
    0x83: operator.and_,
    0x85: operator.xor,
    0x86: operator.lshift,
    0x87: operator.rshift,
    0x88: z.LShR,
    0x51: operator.eq,
    0x53: operator.lt,
    0x54: z.ULT,
    0x55: operator.gt,
    0x56: z.UGT,
    0x4F: z.UGE,
    0x5A: z.UGE,
}


def execute(fragment, env, initial=()):
    stack = list(initial)
    for token in fragment.strip(" ;").replace(";", " ").split():
        op, arg = capture(token, r"^f\.(localGet|i32Const|i64Const|op)\(([^)]+)\)$")
        if op == "localGet":
            stack.append(env[arg])
        elif op == "op":
            b, a = stack.pop(), stack.pop()
            stack.append(BINARY[int(arg.removesuffix("u8"), 0)](a, b))
        else:
            stack.append(bv(int(arg, 0), int(op[1:3])))
    require(len(stack) == 1, fragment)
    return stack[0]


def arm(src, key):
    return src.split("case " + key + " => ", 1)[1].split(" case ", 1)[0]


def narrow():
    site = body(WASM, "emitNarrowInt32")
    load, store = body(WASM, "emitLoadScalar"), body(WASM, "emitStoreScalar")
    x = z.BitVec("raw", 32)
    for w in (8, 16):
        for sign in (True, False):
            tag = ("INT" if sign else "UINT") + str(w)
            clause = arm(site.code, "TypeKind.TYPE_" + tag)
            actual = execute(clause, {}, [x])
            bad = execute(
                clause.replace("0x75", "0x76") if sign else clause.replace("0x71", "0x72"), {}, [x]
            )
            check(
                site,
                "wasm_narrow_" + tag.lower(),
                extend(low(x, w), 32, sign),
                actual,
                bad,
                "canonical small integer in i32 stack slot",
                "logical right shift or OR mask",
            )
            sw = int(capture(store.code, rf"TYPE_{tag}[^=]*=> f.i32Store(\d+)"))
            lw, kind = capture(load.code, rf"TYPE_{tag}[^=]*=> f.i32Load(\d+)([SU])")
            require(sw == int(lw), "load/store width disagreement")
            check(
                load,
                "wasm_reload_" + tag.lower(),
                actual,
                extend(low(x, sw), 32, kind == "S"),
                extend(low(x, sw), 32, kind != "S"),
                "narrowing commutes with typed store and load",
                "reverse extension signedness",
            )


def addsub():
    site = body(WASM, "emitBinaryOp")
    code = site.code.split("else if (wty == WASM_I64) { let checkOverflow")[1]
    a, b = z.BitVecs("a b", 64)
    for name, fn in [("ADD", operator.add), ("SUB", operator.sub)]:
        arm64 = arm(code, "ExprKind." + name)
        env = {"lA": a, "lB": b}
        r = execute(capture(arm64, r"localSet\(lB\) (.*?)\s*f.localSet\(lR\)"), env)
        env["lR"] = r
        signed, unsigned = capture(
            arm64, r"if \(signed\) { (.*?) f.ifOp\(\).*?f.end\(\) } else { (.*?) f.ifOp\(\)"
        )
        need(
            arm64,
            "f.call(rt.fnPanicOverflow)",
            "f.i64Const(Int64.Min) f.elseOp() f.i64Const(Int64.Max)",
        )
        for s, fragment in [(True, signed), (False, unsigned)]:
            ov = execute(fragment, env)
            tag = ("i" if s else "u") + "64_" + name.lower()
            lo, hi = bounds(64, s)
            wide = fn(extend(a, 66, s), extend(b, 66, s))
            ref = z.Or(wide < lo, wide > hi)
            check(
                site,
                "wasm_throw_" + tag,
                outcome(ref, low(wide, 64)),
                outcome(ov, r),
                outcome(z.BoolVal(False), r),
                "Wasm stack overflow test and returned low bits",
                "omit panic",
            )
            if s:
                direction = execute(capture(arm64, r"SATURATING\) { (.*?) f.ifOp\(bt:"), env)
                limit = z.If(direction, bv(lo, 64), bv(hi, 64))
            else:
                limit = bv(
                    int(
                        capture(
                            arm64,
                            r"if \(strat == OverflowStrategy.SATURATING\) { f.i64Const\((-?\d+)\)",
                        )
                    ),
                    64,
                )
            saturated = z.If(wide < lo, bv(lo, 64), z.If(wide > hi, bv(hi, 64), low(wide, 64)))
            check(
                site,
                "wasm_sat_" + tag,
                saturated,
                z.If(ov, limit, r),
                z.If(ov, ~limit, r),
                "Wasm saturation limit and low bits",
                "complement overflow limit",
            )
    finish = body(WASM, "emitFinishSmallInt")
    need(site.code, "!signed && kind == ExprKind.SUB", "case ExprKind.SUB => f.op(0x7Du8)")
    need(
        finish.code,
        "else if (isSubUnsigned)",
        "f.i32Const(0) f.elseOp() f.localGet(lWide); f.op(0xA7u8)",
    )
    code = finish.code.split("else if (isSubUnsigned) { ")[1]
    test = int(capture(code, r"maxV\); f.op\((\w+)u8\)"), 0)
    for w in (8, 16, 32):
        x, y = z.BitVecs("x y", w)
        delta = extend(x, 64) - extend(y, 64)
        hi = (1 << w) - 1
        result = z.If(BINARY[test](delta, hi), bv(0, 32), low(delta, 32))
        check(
            finish,
            f"wasm_usub_sat_{w}",
            extend(z.If(z.ULT(x, y), bv(0, w), x - y), 32),
            result,
            z.If(delta > hi, bv(0, 32), low(delta, 32)),
            "unsigned wide subtraction clamps underflow to zero",
            "use signed greater-than",
        )


def shift():
    site = body(WASM, "emitBinaryOp")
    guard64, guard32 = [
        int(v, 0)
        for v in capture(
            site.code,
            r"i64Const\(Int64\(effBits\)\); f.op\((\w+)u8\).*?i32Const\(effBits\); f.op\((\w+)u8\)",
        )
    ]
    need(
        site.code,
        "f.call(rt.fnPanicOverflow)",
        "wty == WASM_I64 && bWty == WASM_I32) { f.op(0xADu8)",
        "wty == WASM_I32 && bWty == WASM_I64) { f.op(0xA7u8)",
    )
    right = re.findall(r"else { f.op\(if \(signed\) { (0x\w+)u8 } else { (0x\w+)u8 }\) }", site.code)
    for w in (8, 16, 32, 64):
        cw = 32 if w == 64 else 64
        stackw = max(w, 32)
        x = z.BitVec("value", w)
        y = z.BitVec("count", cw)
        guard = BINARY[guard32 if cw == 32 else guard64](y, w)
        count = extend(y, 64) if cw == 32 else low(y, 32)
        for s in (True, False):
            op = int(right[0 if w == 64 else 1][0 if s else 1], 0)
            widened = extend(x, stackw, s)
            result = BINARY[op](widened, count & (stackw - 1))
            ref_count = low(y, w) if w <= 32 else extend(y, w)
            ref = x >> ref_count if s else z.LShR(x, ref_count)
            check(
                site,
                f"wasm_shr_{'i' if s else 'u'}{w}",
                outcome(z.Or(y < 0, y >= w), extend(ref, stackw, s)),
                outcome(guard, result),
                outcome(z.UGT(y, w), result),
                "mixed-width shift checks full count before conversion",
                "permit shift by width",
            )


def fp():
    site = body(WASM, "emitBinaryOp")
    # LE and GE via unordered exclusion and the opposite strict relation.
    for w, sort, first in [(32, z.Float32(), 0x5B), (64, z.Float64(), 0x61)]:
        x, y = z.FPs("x y", sort)
        src = site.code.split(f"if (wty == WASM_F{w}) {{ emitVal(a); emitVal(b)")[1]
        ordered = z.Not(z.Or(z.fpIsNaN(x), z.fpIsNaN(y)))
        ops = [z.fpEQ, lambda a, b: z.Not(z.fpEQ(a, b)), z.fpLT, z.fpGT, z.fpLEQ, z.fpGEQ]
        specs = {
            "EQUAL": z.And(z.fpLEQ(x, y), z.fpGEQ(x, y)),
            "NOTEQUAL": z.Or(z.Not(ordered), z.fpLT(x, y), z.fpGT(x, y)),
            "LT": z.And(ordered, z.Not(z.fpGEQ(x, y))),
            "GT": z.And(ordered, z.Not(z.fpLEQ(x, y))),
            "LE": z.And(ordered, z.Not(z.fpGT(x, y))),
            "GE": z.And(ordered, z.Not(z.fpLT(x, y))),
        }
        for name, ref in specs.items():
            op = int(capture(src, rf"case ExprKind\.{name} => f.op\((0x\w+)u8\)"), 0) - first
            require(0 <= op < 6, name)
            check(
                site,
                f"wasm_f{w}_{name.lower()}",
                ref,
                ops[op](x, y),
                ops[op ^ 1](x, y),
                "IEEE relation including NaNs and signed zero",
                "exchange adjacent comparison opcodes",
            )


def build():
    narrow()
    addsub()
    shift()
    fp()
    cast_guards()


def cast_guards():
    """Cross-check two independent lowerings of a throwing Float64 cast."""
    site = body(WASM, "emitNumericCast")
    src = site.code.split("if (isFloat(srcTy) && dBits > 0)")[1]
    need(
        src,
        "strat == OverflowStrategy.THROWING",
        "f.localGet(lF); f.localGet(lF); f.op(0x62u8)",
        "f.op(0x9Du8); f.localSet(lF)",
        "f.f64Const(minF); f.op(0x63u8)",
        "f.f64Const(upperExclF); f.op(0x66u8)",
        "Float64(dMax) + 1.0",
    )
    min64, imax, umax = map(
        int,
        capture(src, r"let minF = .*?{ (-?\d+)\.0 }.*?let upperExclF = .*?{ (\d+)\.0 }.*?{ (\d+)\.0 }"),
    )
    table = body(WASM, "intBoundsI64").code
    x = z.FP("srcDouble", z.Float64())
    t = z.fpRoundToIntegral(z.RTZ(), x)
    for w in (8, 16, 32, 64):
        for s in (True, False):
            key = f"{'' if s else 'U'}Int{w}"
            if w == 64:
                minimum, exclusive = (min64, imax) if s else (0, umax)
            else:
                minimum, maximum = map(
                    int, capture(table, rf"TYPE_{key.upper()}[^=]*=> \((-?\d+), (\d+)\)")
                )
                exclusive = maximum + 1
            a, b = [
                z.fpBVToFP(bv(int(v, 0), 64), z.Float64())
                for v in capture(source(CAST), rf'bounds\["Float64{key}"\] = \((\w+)u64, (\w+)u64\)')
            ]
            llvm = z.Not(z.And(z.fpLT(a, x), z.fpLT(x, b)))
            nan = z.Not(z.fpEQ(x, x))
            below = z.fpLT(t, z.FPVal(minimum, z.Float64()))
            above = z.fpGEQ(t, z.FPVal(exclusive, z.Float64()))
            check(
                site,
                "wasm_llvm_throw_f64_" + key.lower(),
                llvm,
                z.Or(nan, below, above),
                z.Or(below, above),
                "LLVM open bounds versus direct Wasm truncation and comparisons",
                "omit NaN branch",
            )
