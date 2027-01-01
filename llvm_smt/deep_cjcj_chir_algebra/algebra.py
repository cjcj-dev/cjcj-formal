"""Constant propagation, identity rewrites and overflow rules."""

import re

import z3 as z

from core import CONST, OVER, Case, body, check, cj, relation, require

CMP = {"EQUAL": "==", "NOTEQUAL": "!=", "LT": "<", "LE": "<=", "GT": ">", "GE": ">="}


def width_for(ty):
    width = body(CONST, "IntegerWidth")
    arms = re.findall(r"case ([^=]+?) => (\d+)u64", width.code)
    return next(
        int(bits) for keys, bits in arms if keys == "_" or "TypeKind.TYPE_" + ty in keys.split(" | ")
    )


def identities(tag, x, y, signed):
    src = body(CONST, "ArenaConstFacts.Identity")
    src.need(
        "ArenaKind(body, inner) == kind) { return body.Operand(inner, 0)",
        "if (kind == ExprKind.NOT || kind == ExprKind.BITNOT)",
        "tag != ArenaConstCell.Int && tag != ArenaConstCell.UInt",
    )
    arms = src.arms()
    semantics = {
        "ADD": x + y,
        "SUB": x - y,
        "MUL": x * y,
        "DIV": x / y if signed else z.UDiv(x, y),
        "LSHIFT": x << y,
        "RSHIFT": x >> y if signed else z.LShR(x, y),
    }
    for op, value in semantics.items():
        rules = re.findall(
            r"if \((lhs|rhs)\.IsConstant\(\) && \1\.value == (\d+)\) \{ row.op([01]) \}", arms[op]
        )
        require(len(rules) == (2 if op in ("ADD", "MUL") else 1), arms[op])
        for side, literal, index in rules:
            operand = x if side == "lhs" else y
            returned = (x, y)[int(index)]

            # Mutate the literal in the rewrite guard. The original operation is unchanged.
            def invalid(k, value=value, returned=returned, operand=operand):
                return z.substitute(value != returned, (operand, z.BitVecVal(k, x.size())))

            yield Case(
                src,
                f"{tag}_{op.lower()}_{side}_identity",
                f"{side}={literal} returns op{index}",
                f"match {side}=2",
                invalid(int(literal)),
                invalid(2),
            )
    for op, value in (("BITAND", x & y), ("BITOR", x | y)):
        guard, idx = re.fullmatch(
            r"if \((row.op0 == row.op1)\) \{ row.op([01]) \} else \{ ARENA_INVALID_ID \}", arms[op]
        ).groups()
        equal = cj(guard, {"row.op0": x, "row.op1": y})
        yield check(
            src,
            tag + "_" + op.lower() + "_alias",
            "equal SSA operands are idempotent",
            "allow distinct operands",
            True,
            z.Implies(equal, value == (x, y)[int(idx)]),
            value == (x, y)[int(idx)],
        )
    fold = body(CONST, "FoldInteger")
    expr = fold.read(r"BITNOT => bits = (.*?) case")
    invert = lambda v: cj(expr, {"x": v, "UInt64.Max": -1})
    yield check(
        src,
        tag + "_bitnot_pair",
        "double complement forwards the inner operand",
        "forward inner result",
        True,
        invert(invert(x)) == x,
        invert(invert(x)) == invert(x),
    )

    ev = body(CONST, "ArenaConstAnalysis.Evaluate")
    ev.need(
        "row.op0 == row.op1 && major == ExprMajorKind.BINARY_EXPR",
        "if (kind == ExprKind.SUB &&",
        "return ArenaConstCell(ScalarTag(dest))",
        "return ArenaConstCell(tag)",
    )
    zero = int(re.search(r"value!: UInt64 = (\d+)", body(CONST, "ArenaConstCell.init").pattern)[1])
    ev.need(
        "kind == ExprKind.MUL && ((lhs.IsConstant() && lhs.value == 0) || (rhs.IsConstant() && rhs.value == 0))",
        "kind == ExprKind.MOD && rhs.IsConstant() && rhs.value == 1",
    )
    rem = z.SRem(x, y) if signed else z.URem(x, y)
    for key, cond, value in (
        ("sub_alias", x == y, x - y),
        ("mul_zero", z.Or(x == 0, y == 0), x * y),
        ("mod_one", y == 1, rem),
    ):
        if key == "mod_one":
            value = z.substitute(value, (y, z.BitVecVal(1, x.size())))
        yield check(
            ev,
            tag + "_" + key,
            "zero result for " + key,
            "return lhs instead of zero",
            cond,
            value == zero,
            value == x,
        )


def bitwise(tag, x, y, signed, width):
    src = body(CONST, "FoldInteger")
    src.need(
        "IntegerBits(SignExtend64(bits, width))",
        "CutOffHighBits(bits, ty",
        "let width = IntegerWidth(ty",
        "let x = lhs.value let y = rhs.value",
    )
    extend = z.SignExt if signed else z.ZeroExt
    a, b = extend(64 - width, x), extend(64 - width, y)
    low = lambda v: z.Extract(width - 1, 0, v)
    for op, spec in (
        ("BITAND", ~(~x | ~y)),
        ("BITOR", ~(~x & ~y)),
        ("BITXOR", (x | y) & ~(x & y)),
        ("BITNOT", -x - 1),
    ):
        expr = src.arms()[op].removeprefix("bits = ")
        actual = low(cj(expr, {"x": a, "y": b, "UInt64.Max": -1}))
        yield check(
            src,
            tag + "_" + op.lower(),
            op + " low bits satisfy Boolean algebra",
            "return lhs unchanged",
            True,
            actual == spec,
            x == spec,
        )
    limit = src.read(r"if \((y [><=]+ width)\) \{ return unknown")
    left, arithmetic, logical = src.read(
        r"LSHIFT\) \{ (x .*? y) \} else if .*?IntegerBits\(SignExtend64\(x\) (>>|<<) y\) \} else \{ (x .*? y) \}"
    )
    count = z.BitVec("count", 64)
    rejects = cj(limit, {"y": count, "width": width})
    yield check(
        src,
        tag + "_shift_limit",
        "out-of-range counts do not fold",
        "allow count=width",
        True,
        rejects == z.UGE(count, x.size()),
        z.UGT(count, width) == z.UGE(count, x.size()),
    )
    for op, expr, spec in (
        ("shl", left, x << low(count)),
        (
            "shr",
            "x " + arithmetic + " y" if signed else logical,
            x >> low(count) if signed else z.LShR(x, low(count)),
        ),
    ):
        actual = low(cj(expr, {"x": a, "y": count}, signed))
        flipped = low(
            cj(
                expr.replace(">>", "<<") if ">>" in expr else expr.replace("<<", ">>"),
                {"x": a, "y": count},
                signed,
            )
        )
        yield check(
            src,
            tag + "_" + op,
            "64-bit cell shift agrees with typed " + op,
            "reverse shift direction",
            z.Not(rejects),
            actual == spec,
            flipped == spec,
        )


def comparisons(tag, x, y, signed):
    src = body(CONST, "CompareScalar")
    ev = body(CONST, "ArenaConstAnalysis.Evaluate")
    ev.need(
        "if (lhs.tag == ArenaConstCell.Int) { return CompareScalar(kind, SignExtend64(lhs.value), SignExtend64(rhs.value)) }",
        "return CompareScalar(kind, lhs.value, rhs.value)",
    )
    extend = z.SignExt if signed else z.ZeroExt
    env = {"lhs": extend(64 - x.size(), x), "rhs": extend(64 - y.size(), y)}
    for op, symbol in CMP.items():
        if tag == "Bool" and op not in ("EQUAL", "NOTEQUAL"):
            continue
        expr = re.fullmatch(r"MakeBool\((.*)\)", src.arms()[op])[1]
        actual = cj(expr, env, signed)
        # Independent unsigned ordering of sign-biased operands.
        bias = (1 << (x.size() - 1)) if signed else 0
        spec = relation(symbol, x ^ bias, y ^ bias)
        mutant = cj(
            expr.replace(
                symbol, {"==": "!=", "!=": "==", "<": "<=", "<=": "<", ">": ">=", ">=": ">"}[symbol]
            ),
            env,
            signed,
        )
        yield check(
            src,
            tag + "_cmp_" + op.lower(),
            "cell comparison agrees with rank ordering",
            "change equality boundary",
            True,
            actual == spec,
            mutant == spec,
        )


def overflow(tag, x, y, signed):
    w = x.size()
    stem = "Signed" if signed else "Unsigned"
    dispatch = body(OVER, "OverflowChecker.Is" + ("Int" if signed else "UInt") + "Overflow")
    widths = body(OVER, stem + "Width")
    widths.need("case TypeKind.TYPE_" + tag.upper() + " => " + str(w))
    fold = body(CONST, "FoldInteger")
    fold.need(
        "OverflowChecker.IsIntOverflow(ty, kind, SignExtend64(x), SignExtend64(y), strategy",
        "OverflowChecker.IsUIntOverflow(ty, kind, x, y, strategy",
        "if (checked && result.isOverflow) { return unknown }",
    )
    lo = -(1 << (w - 1)) if signed else 0
    hi = (1 << (w - int(signed))) - 1
    for op in ("Add", "Sub"):
        name = "Is" + stem + op + "Overflow"
        dispatch.need(f"case ExprKind.{op.upper()} => {name}(lhs, rhs, width, strategy)")
        src = body(OVER, name)
        src.need(
            "Wrapping" + op + "UInt64(",
            "if (overflow && strategy == OverflowStrategy.SATURATING)",
            "return " + ("Int" if signed else "UInt") + "OverflowResult(true, saturated)",
        )
        wrapped = x + y if op == "Add" else x - y
        env = {"x": x, "y": y, "minValue": lo, "maxValue": hi, "wrapped": wrapped}
        ov = cj(src.read(r"let overflow = (.*?) if \(overflow"), env, signed)
        pred, t, f = src.read(r"let saturated = if \((.*?)\) \{ (\w+) \} else \{ (\w+) \}")
        cond = cj(pred, env, signed)
        sat = z.If(ov, z.If(cond, z.BitVecVal(cj(t, env), w), z.BitVecVal(cj(f, env), w)), wrapped)
        ext = z.SignExt if signed else z.ZeroExt
        a, b = ext(2, x), ext(2, y)
        wide = a + b if op == "Add" else a - b
        outside = z.Or(wide < lo, wide > hi)
        clamped = z.Extract(w - 1, 0, z.If(wide < lo, lo, z.If(wide > hi, hi, wide)))
        yield check(
            src,
            tag + "_" + op.lower() + "_overflow",
            "overflow iff widened result is out of bounds",
            "suppress overflow flag",
            True,
            ov == outside,
            z.Not(outside),
        )
        yield check(
            src,
            tag + "_" + op.lower() + "_saturate",
            "saturation clamps exact result",
            "return wrapped bits on overflow",
            True,
            sat == clamped,
            wrapped == clamped,
        )
    guard = fold.read(
        r"if \(\(kind == ExprKind.DIV \|\| kind == ExprKind.MOD\) && (y .*?)\) \{ return unknown"
    )
    rejects = cj(guard, {"y": y})
    yield check(
        fold,
        tag + "_divrem_guard",
        "reject zero divisor before dispatch",
        "reject one instead of zero",
        True,
        rejects == (y == 0),
        (y == 1) == (y == 0),
    )
    for op in ("Div", "Mod"):
        name = "Is" + stem + op + "Overflow"
        dispatch.need(f"case ExprKind.{op.upper()} => {name}(lhs, rhs, width")
        src = body(OVER, name)
        expr = src.read(r"false, (?:NormalizeUnsigned\()?(x [/%] y)")
        val = cj(expr, {"x": x, "y": y}, signed)
        # Specialize the divisor before bit-blasting. Signed division rounds
        # toward zero, so adjust negative dividends before the arithmetic shift.
        two = z.BitVecVal(2, w)
        quotient = (x + z.LShR(x, w - 1)) >> 1 if signed else z.LShR(x, 1)
        expected = quotient if op == "Div" else x - (quotient << 1)
        mutant = cj("x % y" if op == "Div" else "x / y", {"x": x, "y": two}, signed)
        yield check(
            src,
            tag + "_" + op.lower() + "_by_two",
            "division pair agrees with shift and residual",
            "exchange quotient and remainder",
            z.Not(z.substitute(rejects, (y, two))),
            z.substitute(val, (y, two)) == expected,
            mutant == expected,
        )
        if signed:
            special = src.read(r"if \((x == minValue && y == -1)\)")
            if op == "Mod":
                v = int(src.read(r"return IntOverflowResult\(false, (\d+)\)"))
            else:
                src.need(
                    "strategy == OverflowStrategy.WRAPPING) { return IntOverflowResult(true, minValue) }"
                )
                v = lo
            yield check(
                src,
                tag + "_" + op.lower() + "_min",
                "MIN and -1 wrapping result",
                "use saturated upper limit",
                cj(special, {"x": x, "y": y, "minValue": lo}, True),
                val == v,
                val == hi,
            )


def cases():
    for w in (8, 16, 32, 64):
        yield from wrapping(w)
    for signed in (True, False):
        for w in (8, 16, 32, 64):
            name = ("Int" if signed else "UInt") + str(w)
            width = width_for(name.upper())
            require(width == w, "width drift for " + name)
            x, y = z.BitVecs("x y", w)
            yield from identities(name, x, y, signed)
            yield from bitwise(name, x, y, signed, width)
            yield from comparisons(name, x, y, signed)
            yield from overflow(name, x, y, signed)
    src = body(CONST, "ArenaConstAnalysis.Evaluate")
    a, b = z.Bools("p q")
    one, zero = map(int, body(CONST, "MakeBool").read(r"if \(value\) \{ (\d+)u64 \} else \{ (\d+)u64"))
    env = {"lhs.value": z.If(a, one, zero), "rhs.value": z.If(b, one, zero)}
    for op, spec in (("NOT", z.Not(a)), ("AND", z.And(a, b)), ("OR", z.Or(a, b))):
        expr = src.read(r"case ExprKind\." + op + r" => return MakeBool\((.*?)\)")
        value = cj(expr, env)
        yield check(
            src,
            "Bool_" + op.lower(),
            "truth table on canonical cells",
            "return lhs",
            True,
            value == spec,
            a == spec,
        )
    for op in ("AND", "OR"):
        d1, d0 = map(
            int, src.read(r"let decisive = if \(kind == ExprKind.OR\) \{ (\d+)u64 \} else \{ (\d+)u64")
        )
        decisive = (d1 if op == "OR" else d0) == 1
        src.need("lhs.value == decisive", "rhs.value == decisive", "return MakeBool(decisive == 1)")
        truth = (z.Or if op == "OR" else z.And)(a, b)
        yield check(
            src,
            "Bool_" + op.lower() + "_decisive",
            "one known absorbing operand suffices",
            "return opposite constant",
            z.Or(a == decisive, b == decisive),
            truth == decisive,
            truth != decisive,
        )
    yield from comparisons("Bool", z.BitVec("a", 1), z.BitVec("b", 1), False)


def wrapping(w):
    """Check the modular primitives used by both signed and unsigned folds."""
    add = body(OVER, "WrappingAddUInt64")
    sub = body(OVER, "WrappingSubUInt64")
    mul = body(OVER, "WrappingMulUInt64")
    maskfn = body(OVER, "BitMaskForWidth")
    maskfn.need("if (width == 64) { return UInt64.Max }", "return Pow2UInt(width) - 1u64")
    mask = (1 << w) - 1
    x, y = z.BitVecs("lhs rhs", 64)
    for src, op in ((add, "add"), (sub, "sub")):
        left, right = src.read(r"let lhs = (.*?) let rhs = (.*?) if")
        env = {
            "x": x,
            "y": y,
            "mask": mask,
            "UInt64.Max": z.BitVecVal(-1, 64),
            "Pow2UInt(width)": 1 << w,
        }
        env.update(lhs=cj(left, env), rhs=cj(right, env))
        narrow = cj(src.read(r"if \((width .*?)\)"), {"width": w})
        if op == "add":
            small, remain, pred, carry, plain = src.read(
                r"\{ return (.*?) \} let remaining = (.*?) if \((.*?)\) \{ return (.*?) \} return (.*?)$"
            )
            env["remaining"] = cj(remain, env)
            actual = cj(small, env) if narrow else z.If(cj(pred, env), cj(carry, env), cj(plain, env))
            spec = x + y
        else:
            pred, plain, diff, small, large = src.read(
                r"if \((lhs .*?)\) \{ return (.*?) \} let difference = (.*?) if .*?\{ return (.*?) \} return (.*?)$"
            )
            env["difference"] = cj(diff, env)
            actual = z.If(cj(pred, env), cj(plain, env), cj(small if narrow else large, env))
            spec = x - y
        expected = z.ZeroExt(64 - w, z.Extract(w - 1, 0, spec))
        yield check(
            src,
            f"wrap{w}_{op}",
            "all 64-bit inputs give zero-extended modular " + op,
            "return masked lhs",
            True,
            actual == expected,
            env["lhs"] == expected,
        )
    # Unroll the source loop on multiplier 3, exercising both accumulating and doubling.
    mul.need(
        "var multiplicand = x & mask var multiplier = y & mask",
        "while (multiplier != 0u64)",
        "result = WrappingAddUInt64(result, multiplicand, width)",
        "if (multiplier != 0u64) { multiplicand = WrappingAddUInt64(multiplicand, multiplicand, width) }",
        "return result & mask",
    )
    initial, odd, shift = mul.read(
        r"var result = (\d+)u64 .*?if \((.*?)\) \{ result = .*?multiplier >>= (\d+)u64"
    )

    def loop(double):
        result = z.BitVecVal(int(initial), w)
        a = z.Extract(w - 1, 0, x)
        b = z.BitVecVal(3, w)
        for _ in range(2):
            result = z.If(cj(odd, {"multiplier": b}), result + a, result)
            b = z.LShR(b, int(shift))
            if double:
                a = z.If(b != 0, a + a, a)
        return z.And(b == 0, result == z.Extract(w - 1, 0, 3 * x))

    yield check(
        mul,
        f"wrap{w}_mul_three",
        "two rounds compute the low bits of 3x",
        "skip doubling",
        True,
        loop(True),
        loop(False),
    )
