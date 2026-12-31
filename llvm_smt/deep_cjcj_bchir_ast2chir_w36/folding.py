"""Constant evaluator contracts. Values are machine bit patterns, including the
signed Int64 cell used for UInt64. Ranks/counts are mathematical integers."""

from core import Body, CE, EM, IV, MA, ST, UT, VM, bit, calc, choose, grab, re, require, source, z
from machine import dispatch


def fuel(check):
    run = Body(VM, "Run")
    steps, size, pc, depth = z.Ints("steps size pc depth")
    limits = {key: int(val) for key, val in re.findall(r"(MAX_\w+): Int64 = ([\d_]+)", source(VM))}
    limit = limits["MAX_STEPS"]
    require(
        run,
        "var steps = 0i64",
        "while (pc >= 0 && pc < code.Size())",
        "if (steps",
        "ReportConstEvalException",
        "limit: true",
        "return IException",
        "steps++",
        "OpCodeFromIndex",
    )
    test = grab(r"if \((steps .*?)\)", run)
    stop = calc(test, steps=steps, **limits)
    check(
        run,
        "fuel_dispatch",
        [steps >= 0, steps <= limit],
        z.If(stop, steps, steps + run.count("steps++")),
        z.If(steps + 1 > limit, limit, steps + 1),
        z.If(calc(test.replace(">=", ">"), steps=steps, **limits), steps, steps + 1),
        "remaining executable instruction count reaches zero at budget",
        "admit one instruction at exhaustion",
    )
    require(
        run,
        "if (size < 0)",
        "return IException",
        "if (size >",
        "ReportConstEvalException",
        "steps += size",
        "while (itemIdx < size)",
        "itemIdx++",
    )
    guard = grab(r"if \((size > MAX_STEPS.*?)\)", run)

    def charge(g):
        return z.If(calc(g, steps=steps + 1, size=size, **limits), -1, limit - steps - 1 - size)

    d = [steps >= 0, steps < limit, size >= 0, size < 2**63]
    check(
        run,
        "fuel_raw_array",
        d,
        charge(guard),
        z.If(steps + size < limit, limit - (size + steps + 1), -1),
        charge(guard.replace(">", ">=")),
        "charge instruction plus all allocated elements, exact fit allowed",
        "reject exact fit",
    )
    check(
        run,
        "fuel_backedge",
        d + [charge(guard) >= 0],
        charge(guard) < limit - steps,
        z.BoolVal(True),
        limit - steps - size < limit - steps,
        "strict global rank even for zero-length allocation or self jump",
        "omit dispatch increment",
    )
    call = Body(VM, "EnterCall")
    require(call, "ReportConstEvalException", "limit: true", "return false", "CtrlPush(")
    test = grab(r"if \((.*?)\) \{", call).replace("interpStack.CtrlSize()", "depth")

    def cap(g):
        return z.If(calc(g, depth=depth, **limits), depth, depth + call.count("CtrlPush("))

    m = limits["MAX_CALL_DEPTH"]
    check(
        call,
        "fuel_call_depth",
        [depth >= 0, depth <= m],
        cap(test),
        z.If(depth + 1 > m, m, depth + 1),
        cap(test.replace(">=", ">")),
        "recursion limit checked before saving continuation",
        "push one frame too many",
    )
    b = Body(VM, "ReportConstEvalException")
    require(
        b, "interpreterError = true", "const_eval_exception", "error.AddNote(exceptionName)", "error.Emit()"
    )
    guard = (
        grab(r"if \((limit .*?)\) \{", b)
        .replace("errorPosition == BasicDefaultPosition", "missing")
        .replace("errorPosition.IsZero()", "zero")
    )
    a, x, y = z.Bools("limit missing zero")
    check(
        b,
        "fuel_diagnostic",
        [],
        calc(guard, limit=a, missing=x, zero=y),
        z.Or(z.And(a, x), z.And(a, y)),
        calc(guard.replace("||", "&&"), limit=a, missing=x, zero=y),
        "locationless limit message survives note suppression",
        "require both missing location markers",
    )
    b = Body(CE, "EvaluateInitializers")
    require(
        b,
        "code.Set(code.Size() - 1, OpCodeIndex(OpCode.BOOL))",
        "code.PushCell(1)",
        "code.PushOp(OpCode.EXIT)",
    )
    g = grab(r"if \(\(let ISuccess.*?\) (&& .*?)\) \{ let rewritten", b)
    g = "success " + g.replace("value.kind == InterpreterValueKind.IBOOL", "boolean").replace(
        "value.GetBool()", "value"
    ).replace("diag.GetErrorCount() == errors", "clean").replace(
        "interpreter.RequiresRuntimeFinalizerRegistration()", "finalizer"
    )
    env = {s: z.Bool(s) for s in ["success", "boolean", "value", "clean", "finalizer"]}
    expected = z.Not(z.Or(*[z.Not(env[t]) for t in list(env)[:4]], env["finalizer"]))
    for key in env:
        # A separate gate theorem holds the other four observations at their
        # admitting values, leaving the gate under test unconstrained.
        pre = [v == (k != "finalizer") for k, v in env.items() if k != key]
        check(
            b,
            "commit_" + key,
            pre,
            calc(g, **env),
            expected,
            calc(g, **{**env, key: z.BoolVal(key != "finalizer")}),
            "initializer commit requires true sentinel, clean diagnostics and no finalizers",
            "ignore " + key + " gate",
        )


def normalize(check):
    b = Body(IV, "NormalizeIntegerForKind")
    normal = Body(IV, "NormalizeSignedInteger")
    raw = z.BitVec("raw", 64)
    ptr = z.Bool("is32")
    for name, sign, bits in re.findall(
        r"case InterpreterValueKind.I(\w+) => (?:if \(is32BitPointer\) \{ )?Normalize(\w+)Integer\(value, (\d+)\)",
        b,
    ):
        w = int(bits)

        def norm(width):
            if sign == "Signed":
                env = dict(width=z.BitVecVal(width, 64), value=raw)
                for key, expr in re.findall(r"let (\w+) = (.*?)(?= let | return )", normal):
                    env[key] = calc(expr, **env)
                g, t, f = re.search(r"return if \((.*?)\) \{ (.*?) \} else \{ (.*?) \}", normal).groups()
                v = z.If(calc(g, **env), calc(t, **env), calc(f, **env))
            else:
                v = calc(
                    grab(r"return (.*) \}", Body(IV, "NormalizeUnsignedInteger")), value=raw, width=width
                )
            return z.If(ptr, v, raw) if name.endswith("NAT") else v

        width = 32 if name.endswith("NAT") else int(grab(r"(\d+)", name))
        spec = (z.ZeroExt if name.startswith("U") else z.SignExt)(64 - width, z.Extract(width - 1, 0, raw))
        if name.endswith("NAT"):
            spec = z.If(ptr, spec, raw)
        check(
            b,
            "normalize_" + name.lower(),
            [],
            norm(w),
            spec,
            norm(w - 1),
            "normalize " + name + " by target-width extraction and extension",
            "lose top payload bit",
        )
    scalar = Body(CE, "Scalar")
    table = dict(re.findall(r"case TypeKind.TYPE_(\w+) => InterpreterValueKind\.(\w+)", scalar))
    ids = {
        k: int(v)
        for k, v in re.findall(
            r"case InterpreterValueKind\.(\w+) => (\d+)", Body(IV, "InterpreterValueKindIndex")
        )
    }
    require(
        scalar,
        "val.kind != numericKind",
        "return None",
        "val.IsIntLike()",
        "LiteralKind.INT, UInt64(val.GetInt())",
        "LiteralKind.FLOAT, val.GetFloat().toBits()",
    )
    tag = z.Int("incoming_kind")
    for ty, kind in table.items():
        runtime = "I" + ty.replace("_NATIVE", "NAT")
        expected = ids[runtime]
        check(
            scalar,
            "scalar_" + ty.lower(),
            [tag >= 0, tag <= max(ids.values())],
            z.If(tag != ids[kind], -1, tag),
            z.If(tag == expected, expected, -1),
            z.If(tag != ids[kind] + 1, -1, tag),
            "imported " + ty + " literal accepted only with matching interpreter tag",
            "compare next kind instead",
        )
    b = Body(VM, "SizedIntegerKind")
    for name, w1, w2 in re.findall(
        r"TYPE_(\w+)_NATIVE => if \(is32BitPointer\) \{ TypeKind.TYPE_\w*?([0-9]+) \} else \{ TypeKind.TYPE_\w*?([0-9]+) \}",
        b,
    ):
        check(
            b,
            "native_width_" + name.lower(),
            [],
            z.If(ptr, int(w1), int(w2)),
            64 - bit(ptr) * 32,
            z.If(ptr, int(w2), int(w1)),
            "target pointer model fixes arithmetic width",
            "swap native targets",
        )


def operations(check):
    binop = Body(VM, "BinRegOpInt")
    for name in ["EvaluateBoolBinary", "EvaluateRuneBinary", "BinRegOpInt"]:
        b = Body(VM, name)
        boolean = name == "EvaluateBoolBinary"
        x, y = z.Bools("x y") if boolean else z.BitVecs("x y", 64)
        # Use dual predicates and Boolean truth tables as the specification.
        spec = {"EQUAL": z.Not(x != y), "NOTEQ": z.Not(x == y)}
        if boolean:
            spec.update(BITAND=z.Not(z.Or(z.Not(x), z.Not(y))), BITOR=z.Not(z.And(z.Not(x), z.Not(y))))
        else:
            spec.update(LT=z.Not(y <= x), LE=z.Not(y < x), GT=z.Not(y >= x), GE=z.Not(y > x))
        for key, expected in spec.items():
            rhs = grab(r"case OpCode.BIN_" + key + r" => InterpreterValue.MakeBool\((.*?)\) case", b)
            if "unsigned" in rhs:
                sym = grab(r"FromCell\(lhs\) (\S+) BCHIR", rhs)
                uop = {"<": z.ULT, "<=": z.ULE, ">": z.UGT, ">=": z.UGE}[sym]
                biased = lambda a: a ^ (1 << 63)
                ref = calc(
                    "x " + dict(LT="<", LE="<=", GT=">", GE=">=")[key] + " y", x=biased(x), y=biased(y)
                )
                check(
                    b,
                    "unsigned_" + key.lower(),
                    [],
                    uop(x, y),
                    ref,
                    uop(y, x),
                    "unsigned comparison agrees with sign-biased cell order",
                    "reverse operands",
                )
                rhs = grab(r"else \{ (.*?) \}", rhs)
            actual = calc(rhs, left=x, right=y, lhs=x, rhs=y)
            check(
                b,
                "fold_" + name.lower() + "_" + key.lower(),
                [],
                actual,
                expected,
                z.Not(actual),
                "runtime " + key + " predicate on " + ("Bool" if boolean else "normalized cells"),
                "invert predicate",
            )
    for k, ref in [("BITAND", ~(~x | ~y)), ("BITOR", ~(~x & ~y)), ("BITXOR", (x | y) & ~(x & y))]:
        e = grab("case OpCode.BIN_" + k + r" => InterpreterValue.MakeInt\(left.kind, (.*?),", binop)
        check(
            binop,
            "integer_" + k.lower(),
            [],
            calc(e, lhs=x, rhs=y),
            ref,
            calc(e, lhs=x, rhs=~y),
            "bitwise " + k + " agrees on every payload bit",
            "complement right operand",
        )
    b = Body(VM, "BinShiftOpIntCase")
    require(b, "shiftValue < 0 && !IsUnsignedIntegerValueKind", "RaiseArithmeticExceptionMsg", "return false")
    sizes = Body(UT, "SizeOf")
    for width in (8, 16, 32, 64):
        w = int(grab("IINT" + str(width) + r" \| InterpreterValueKind.IUINT\d+ => (\d+)", sizes))
        g = grab(r"if \((shiftValue < 0 \|\| .*?)IValUtils.SizeOf", b) + "width"
        check(
            b,
            "overshift_" + str(width),
            [],
            calc(g, shiftValue=x, width=w),
            z.UGE(x, width),
            calc(g.replace(">=", ">"), shiftValue=x, width=w),
            "reject negative cells and shifts at or above " + str(width),
            "permit full-width shift",
        )
    b = Body(VM, "EvaluateUnary")
    expr = grab(r"MakeBool\((!operand.GetBool\(\))\)", b).replace("operand.GetBool()", "x")
    p = z.Bool("p")
    check(
        b,
        "fold_not",
        [],
        calc(expr, x=p),
        p == False,
        p,
        "Boolean negation complements truth value",
        "drop negation",
    )
    b = Body(VM, "BinOp")
    require(
        b,
        "left.kind == InterpreterValueKind.ISTRING",
        "right.kind == InterpreterValueKind.ISTRING",
        "left.GetText() == right.GetText()",
    )
    left, right = z.Strings("left right")
    eq = left == right
    cmp = grab(r"if \(opCode == OpCode.BIN_(\w+)\) \{ equal \} else \{ !equal \}", b)
    iseq = z.Bool("iseq")
    check(
        b,
        "fold_string_compare",
        [],
        z.If(iseq if cmp == "EQUAL" else z.Not(iseq), eq, z.Not(eq)),
        iseq == eq,
        eq,
        "direct ISTRING equality and inequality match content",
        "ignore inequality opcode",
    )


def arithmetic(check):
    b = Body(VM, "BinRegOpInt")
    require(
        b,
        "let lhs = left.GetInt()",
        "let rhs = right.GetInt()",
        "rhs == 0",
        "!TryDispatchBuiltinException",
        "RaiseArithmeticException(opIndex)",
        "return false",
        "OverflowChecker.IsUIntOverflow",
        "OverflowChecker.IsIntOverflow",
    )
    zero = grab(r"if \(\((opCode == OpCode.BIN_DIV .*?)\) && rhs == 0", b)
    protected = re.findall(r"OpCode\.(\w+)", zero)
    y = z.BitVec("divisor", 64)
    handler = z.Bool("handler")
    for op in ["BIN_DIV", "BIN_MOD", "BIN_DIV_EXC", "BIN_MOD_EXC"]:
        guard = z.And(op in protected, y == 0)
        check(
            b,
            "zero_" + op.lower(),
            [],
            [z.And(guard, handler), z.And(guard, z.Not(handler)), z.Not(guard)],
            [z.If(handler, y == 0, False), z.If(handler, False, y == 0), y != 0],
            [z.And(guard, handler), z.BoolVal(False), z.Not(guard)],
            "zero divisor dispatches or reports before arithmetic",
            "drop unhandled arithmetic diagnostic",
        )
    for signed in [True, False]:
        prefix = "Signed" if signed else "Unsigned"
        fn = Body("OverflowChecking", "IsIntOverflow" if signed else "IsUIntOverflow")
        for op in ["Add", "Sub"]:
            key = op.upper()
            require(b, "opCode == OpCode.BIN_" + key, "ExprKind." + key)
            require(fn, "case ExprKind." + key + " => Is" + prefix + op + "Overflow(lhs, rhs")
            impl = Body("OverflowChecking", "Is" + prefix + op + "Overflow")
            g = grab(r"let overflow = (.*?) if", impl)
            mask = grab(r"let saturated = if \(wrapped (\S+) x\)", impl)
            for width in (8, 16, 32, 64):
                x, y = z.BitVecs("x y", width)
                low = -(1 << (width - 1)) if signed else 0
                high = (1 << (width - int(signed))) - 1
                extended = z.SignExt if signed else z.ZeroExt
                a, d = extended(1, x), extended(1, y)
                total = a + d if op == "Add" else a - d
                wrapped = x + y if "WrappingAddUInt64" in impl else x - y
                if signed:

                    def pred(test):
                        return calc(test, x=x, y=y, minValue=low, maxValue=high)

                    overflow = pred(g)
                    bad = pred(g.replace("x >", "x >="))
                    clamp = calc("w " + mask + " x", w=wrapped, x=x)
                    too_big = total > high
                else:
                    unsigned = lambda v: z.ZeroExt(1, v)

                    def pred(test):
                        return calc(test, x=unsigned(x), y=unsigned(y), maxValue=high)

                    overflow = pred(g)
                    bad = pred(g.replace(">", ">=").replace("<", "<="))
                    clamp = calc("w " + mask + " x", w=unsigned(wrapped), x=unsigned(x))
                    too_big = z.UGT(total, high) if op == "Add" else z.BoolVal(False)
                ref_over = extended(1, z.Extract(width - 1, 0, total)) != total
                top, bottom = z.BitVecVal(high, width), z.BitVecVal(low, width)

                def result(flag):
                    return [flag, z.If(flag, z.If(clamp, bottom, top), wrapped)]

                ref = [ref_over, z.If(ref_over, z.If(too_big, top, bottom), z.Extract(width - 1, 0, total))]
                check(
                    b,
                    "arith_" + prefix.lower() + str(width) + "_" + op.lower(),
                    [],
                    result(overflow),
                    ref,
                    result(bad),
                    "overflow and saturation agree with widened " + prefix + " " + op,
                    "make overflow boundary inclusive",
                )
        for op in ["Div", "Mod"]:
            impl = Body("OverflowChecking", "Is" + prefix + op + "Overflow")
            require(impl, "if (y == 0", "throw", "x " + ("/" if op == "Div" else "%") + " y")
            x, y = z.BitVecs("small_x small_y", 8)
            ext = z.SignExt if signed else z.ZeroExt
            div, mod = (lambda a, b: a / b, z.SRem) if signed else (z.UDiv, z.URem)
            action = div if "x / y" in impl else mod
            v = action(x, y)
            special = z.And(x == -128, y == -1) if signed else z.BoolVal(False)
            if signed:
                require(impl, "x == minValue && y == -1")
                v = z.If(special, z.BitVecVal(-128 if "WRAPPING" in impl else 0, 8), v)
            spec = (div if op == "Div" else mod)(ext(1, x), ext(1, y))
            check(
                b,
                "arith_" + prefix.lower() + "8_" + op.lower(),
                [y != 0],
                v,
                z.Extract(7, 0, spec),
                (mod if action == div else div)(x, y),
                "8-bit nonzero divisor agrees with widened truncating operation including MIN",
                "exchange quotient and remainder",
            )
    b = Body(VM, "PushIfNotOverflow")
    g = grab(r"if \((overflow .*?)\)", b).replace("strategy == OverflowStrategy.THROWING", "throws")
    ov, t, c = z.Bools("overflow throwing checked")
    fail = calc(g, overflow=ov, throws=t)
    require(
        b,
        "DispatchOrRaiseOverflow",
        "return false",
        "OverflowStrategy.CHECKED",
        "fields.add(InterpreterValue.MakeBool(overflow))",
        "if (!overflow)",
        "fields.add(value)",
        "MakeTuple(fields)",
    )
    check(
        b,
        "throw_overflow",
        [],
        fail,
        z.Not(z.Or(z.Not(t), z.Not(ov))),
        calc(g.replace("&&", "||"), overflow=ov, throws=t),
        "only throwing overflow skips value push",
        "dispatch on strategy alone or overflow",
    )
    check(
        b,
        "checked_shape",
        [z.Not(z.And(t, c))],
        z.If(c, 1 + bit(z.Not(ov)), 0),
        z.If(c, 2 - bit(ov), 0),
        z.If(c, 2, 0),
        "checked overflow omits invalid payload",
        "always append payload",
    )
    b = Body(VM, "DispatchOrRaiseOverflow")
    require(b, "if (!TryDispatchBuiltinException", "OverflowExceptionE", "RaiseOverflowException(opIndex)")
    check(
        b,
        "overflow_report",
        [],
        bit(z.Not(handler)) * b.count("RaiseOverflowException("),
        z.If(handler, 0, 1),
        bit(handler),
        "exactly one diagnostic when no handler accepts overflow",
        "report only caught overflow",
    )


def prove(check):
    fuel(check)
    normalize(check)
    operations(check)
    arithmetic(check)
    aggregates(check)
    cross_stage(check)
    tuple_pipeline(check)
    multiply(check)


def aggregates(check):
    n, i, m = z.Ints("length index expected")
    b = Body(CE, "StringValue")
    require(
        b,
        "val.kind != InterpreterValueKind.ITUPLE",
        "fields.size <",
        "fields[1].kind != InterpreterValueKind.IUINT32",
        "fields[2].kind != InterpreterValueKind.IUINT32",
        "fields[1].GetInt() != 0",
        "interpreter.DereferenceValue(fields[0])",
        "array.kind != InterpreterValueKind.IARRAY",
        "fields[2].GetInt()",
        "data[i + 1].kind != InterpreterValueKind.IUINT8",
        "String.fromUtf8Unchecked(bytes)",
    )
    width = int(grab(r"fields.size < (\d+)", b))
    offset = z.BitVec("offset", 32)
    check(
        b,
        "string_layout",
        [m >= 0],
        z.And(m >= width, offset == 0),
        z.Not(z.Or(m <= 2, offset != 0)),
        m >= width,
        "only a zero-offset three-field or wider string can enter reconstruction",
        "ignore substring offset",
    )
    emit = Body(UT, "StringToArray")
    require(emit, "IINT64, text.size", "while (idx < text.size)", "IUINT8, Int64(text[idx])", "idx++")
    header = emit.split("while")[0].count("items.add(")
    delta = int(grab(r"bytes\[i\] = UInt8\(data\[i \+ (\d+)", b))
    buf = z.Array("utf8", z.IntSort(), z.BitVecSort(8))
    d = [i >= 0, i < n, n < 2**32]
    check(
        b,
        "string_byte_roundtrip",
        d,
        [i + delta < n + header, buf[i + delta - header]],
        [True, buf[i]],
        [i < n + header, buf[i - header]],
        "every byte reconstructed at original offset after size prefix",
        "read header as payload",
    )
    b = Body(VM, "InterpretString")
    require(
        b,
        "StringToArray(text)",
        "fields.add(pointer)",
        "IUINT32, 0",
        "IUINT32, text.size",
        "MakeTuple(fields)",
    )
    raw = z.BitVec("byte_count", 64)
    check(
        b,
        "string_size_field",
        [z.ULT(raw, 1 << 32)],
        z.ZeroExt(32, z.Extract(31, 0, raw)),
        raw,
        z.SignExt(32, z.Extract(31, 0, raw)),
        "representable byte lengths survive UInt32 size field",
        "sign extend byte count",
    )
    b = Body(CE, "Sequence")
    require(
        b,
        "tuple && val.kind != InterpreterValueKind.ITUPLE",
        "!tuple && val.kind != InterpreterValueKind.IARRAY",
        "if (tuple && content.size ",
        "for (i in 0..content.size)",
        "elements.add(Convert(itemType, content[i]) ?? return None)",
        "Emit(ty, kind, elements.toArray())",
    )
    typ, ist, isa = z.Bools("tuple is_tuple is_array")
    g = (
        grab(r"if \((\(tuple .*?)\) \{ return None", b)
        .replace("val.kind != InterpreterValueKind.ITUPLE", "!ist")
        .replace("val.kind != InterpreterValueKind.IARRAY", "!isa")
    )
    ok = z.Not(calc(g, tuple=typ, ist=ist, isa=isa))
    check(
        b,
        "sequence_kind",
        [z.Not(z.And(ist, isa))],
        ok,
        z.If(typ, ist, isa),
        z.Or(ist, isa),
        "tuple and fixed array conversions keep distinct kinds",
        "allow either aggregate kind",
    )
    guard = (
        grab(r"if \((tuple && content.size .*?)\) \{", b)
        .replace("content.size", "n")
        .replace("Int64(types.ReadType(ty).argLen)", "m")
    )
    check(
        b,
        "tuple_arity",
        [m >= 0, n >= 0],
        z.Not(calc(guard, tuple=typ, m=m, n=n)),
        z.Or(z.Not(typ), n == m),
        z.Not(calc(guard.replace("!=", "<"), tuple=typ, m=m, n=n)),
        "tuple arity exact while arrays share one element type",
        "allow trailing tuple items",
    )
    slot = int(grab(r"UInt32\(i\) \} else \{ (\d+)u32", b))
    check(
        b,
        "tuple_type_slot",
        d,
        z.If(typ, i, slot),
        bit(typ) * i,
        z.If(typ, slot, i),
        "tuple type arguments advance in lockstep with values",
        "exchange array and tuple indexing",
    )
    b = Body(UT, "Equals")
    require(
        b,
        "leftItems.size != rightItems.size",
        "return false",
        "while (idx < leftItems.size)",
        "!Equals(leftItems[idx], rightItems[idx])",
        "return false",
        "idx++",
        "left.GetClassId() == right.GetClassId()",
    )
    # Fold a short-circuit scan of up to four fields. Each comparison is
    # abstracted by a Boolean for recursive structural equality.
    fields = z.Bools("eq0 eq1 eq2 eq3")
    stride = b.count("idx++")

    def scan(step):
        index = z.IntVal(0)
        for j in range(4):
            equal = choose(index, fields, z.BoolVal(False))
            index = z.If(z.And(index < n, equal), index + step, index)
        return z.And(n == m, index >= n)

    spec = z.And(n == m, *[z.Implies(j < n, f) for j, f in enumerate(fields)])
    check(
        b,
        "tuple_equality_step",
        [n >= 0, m >= 0, n <= 4, m <= 4],
        scan(stride),
        spec,
        scan(stride + 1),
        "structural tuple equality checks all fields and lengths up to four",
        "advance two fields at a time",
    )
    b = Body(CE, "Aggregate")
    require(
        b,
        "fields.size != content.size",
        "for (i in 0..fields.size)",
        "Convert(fields[i], content[i]) ?? return None",
        "STORE_ELEMENT_REF, [member, storage], payload: [UInt64(i)]",
    )
    memory = z.Array("members", z.IntSort(), z.IntSort())
    value = z.Int("value")
    check(
        b,
        "aggregate_slot_store",
        [*d, m >= 0, m < n],
        z.Store(memory, i, value)[m],
        z.If(i == m, value, memory[m]),
        z.Store(memory, i + 1, value)[m],
        "converted field replaces only its own aggregate slot",
        "increment field number",
    )


def cross_stage(check):
    # Match the initializer graph pruning decisions against actual VM predicates.
    run = Body(VM, "Run")
    b = Body(CE, "InitSuccessors")
    arms = dispatch(run)
    cond = z.BitVec("bool_cell", 64)
    first = z.Int("first")
    g = grab(r"let edge = if \((.*?)\)", b).replace("condition.bits", "cell")
    idx = int(grab(r"else \{ first \+ (\d+)", b))
    truth = grab(r"MakeBool\(code.Get\(pc \+ 1\) (.*?)\)", arms["BOOL"])
    require(Body(UT, "IsTruthy"), "InterpreterValueKind.IBOOL", "return value.GetBool()")
    a, c = map(int, re.findall(r"code.Get\(pc \+ (\d+)\)", arms["BRANCH"]))
    vm = z.If(calc("cell " + truth, cell=cond), first + a - 1, first + c - 1)
    check(
        b,
        "init_branch_agreement",
        [first >= 1],
        z.If(calc(g, cell=cond), first, first + idx),
        vm,
        z.If(calc(g, cell=cond), first + idx, first),
        "constant branch pruning agrees with BOOL and BRANCH for any cell",
        "exchange folded successors",
    )
    scalar = Body(CE, "Scalar")
    v = z.Bool("value")
    t, f = map(int, re.search(r"if \(val.GetBool\(\)\) \{ (\d+) \} else \{ (\d+) \}", scalar).groups())
    check(
        scalar,
        "bool_roundtrip",
        [],
        calc("cell " + truth, cell=z.If(v, t, f)),
        v,
        calc("cell " + truth, cell=z.If(v, f, t)),
        "materialized Boolean loads back unchanged",
        "reverse canonical true and false",
    )
    case = Body("bchir/CHIR2BCHIRAtomic", "BCHIRSwitchCaseValue")
    require(
        b,
        "BCHIRSwitchCaseValue(condition.bits",
        "key == BCHIRSwitchCaseValue(body.WordAt(cases, i)",
        "first + i",
    )
    require(Body(EM, "Switch"), "BCHIRSwitchCaseValue(body.WordAt(span, i)")
    require(Body(VM, "InterpretSwitch"), "BCHIRSwitchCaseValue(BCHIRUInt64FromCell(selector.GetInt())")
    expr = grab(r"else \{ (value & .*?) \}", case)
    raw, key = z.BitVecs("raw key", 64)
    for w in [8, 16, 32]:
        size = int(grab("TYPE_INT" + str(w) + r" .*? => (\d+)", case))

        def converted(x, width):
            return calc(expr, value=x, width=width)

        narrow = z.Extract(w - 1, 0, raw)
        signed = z.SignExt(64 - w, narrow)
        check(
            case,
            "switch_signed_" + str(w),
            [],
            converted(signed, size) == converted(key, size),
            narrow == z.Extract(w - 1, 0, key),
            converted(signed, size - 1) == converted(key, size - 1),
            "signed " + str(w) + " switch compares only declared payload bits",
            "drop discriminating sign bit",
        )
    mask = Body(MA, "GetConstPatternVal")
    high = int(grab(r"\+ (0x[\da-fA-F]+)u64", mask), 16)
    require(mask, "if (signed < 0)", "UInt64(signed - Int64.Min)")
    check(
        mask,
        "match_signed_key",
        [],
        z.If(raw < 0, raw - (-(1 << 63)) + high, raw),
        raw,
        z.If(raw < 0, raw - (-(1 << 63)), raw),
        "negative Int64 keys preserve the two’s-complement bit pattern",
        "lose sign offset",
    )
    b = Body(CE, "UnavailableProducer")
    before, at = z.Ints("before at")
    excluded, known = z.Bools("excluded known")
    require(b, "if (excluded.contains(producer)) { return true }", "positions.get(producer) ?? return true")
    op = grab(r"return before (\S+) \(", b)
    check(
        b,
        "init_producer_order",
        [at >= 0, before >= 0],
        z.Or(excluded, z.Not(known), calc("p " + op + " c", p=before, c=at)),
        z.Not(z.And(z.Not(excluded), known, before < at)),
        z.Or(excluded, z.Not(known), before > at),
        "known producer must strictly precede consumer",
        "allow self-dependency",
    )
    b = Body(CE, "EnumValue")
    require(
        b,
        "if (items.isEmpty())",
        "let tag = items[0]",
        "if (index < 0 || index >= Int64(def.constructors.len))",
        "items.size != payload.size + 1",
        "items[i + 1]",
    )
    i, m, n = z.Ints("i fields length")
    delta = int(grab(r"items\[i \+ (\d+)\]", b))
    check(
        b,
        "enum_payload_bounds",
        [i >= 0, i < m, n == m + 1],
        z.And(i + delta > 0, i + delta < n),
        z.BoolVal(True),
        z.And(i > 0, i < n),
        "constructor payload excludes tag and stays inside tuple",
        "read tag as field zero",
    )
    b = Body(CE, "RewriteInitializers")
    require(
        b,
        "var success = true",
        "if (varId < 0)",
        "success = false",
        "converter.Scalar",
        "converter.Convert",
        "success = false",
        "if (!success) { continue }",
        "types.SetGlobal",
        "pkg.SetBody",
    )
    lookup, folded, converted = z.Bools("resolved scalar converted")
    check(
        b,
        "init_failure_atomicity",
        [],
        z.If(lookup, z.If(folded, True, converted), False),
        z.Or(z.And(lookup, folded), z.And(lookup, converted)),
        z.Or(folded, converted),
        "single store must resolve and materialize before commit",
        "ignore failed global lookup",
    )


def multiply(check):
    b = Body(VM, "BinRegOpInt")
    require(
        b, "OpCode.BIN_MUL || opCode == OpCode.BIN_MUL_EXC) { ExprKind.MUL", "IsUIntOverflow", "IsIntOverflow"
    )
    mul = Body("OverflowChecking", "WrappingMulUInt64")
    require(
        mul,
        "while (multiplier != 0u64)",
        "(multiplier & 1u64) == 1u64",
        "WrappingAddUInt64(result, multiplicand",
        "multiplier >>=",
        "WrappingAddUInt64(multiplicand, multiplicand",
    )
    delta = int(grab(r"multiplier >>= (\d+)", mul))
    x, y = z.BitVecs("factor multiplier", 8)

    def simulate(shift):
        res = z.BitVecVal(0, 8)
        a, d = x, y
        for _ in range(8):
            res = z.If((d & 1) == 1, res + a, res)
            d = z.LShR(d, shift)
            a = a + a
        return res

    check(
        b,
        "mul_wrapped_byte",
        [],
        simulate(delta),
        x * y,
        simulate(delta + 1),
        "eight shift-add steps give low product byte for either signedness",
        "discard two multiplier bits",
    )
    unsigned = Body("OverflowChecking", "IsUnsignedMulOverflow")
    require(unsigned, "y != 0u64 && x > maxValue / y", "return UIntOverflowResult(true, maxValue)")
    prod = z.ZeroExt(8, x) * z.ZeroExt(8, y)
    top = z.BitVecVal(255, 8)
    check(
        b,
        "mul_unsigned_byte",
        [],
        z.And(y != 0, z.UGT(x, z.UDiv(top, y))),
        z.UGT(prod, 255),
        z.And(y != 0, z.UGE(x, z.UDiv(top, y))),
        "unsigned quotient threshold agrees with full 16-bit product",
        "flag equality at quotient boundary",
    )
    signed = Body("OverflowChecking", "SignedMulOverflows")
    require(
        signed,
        "x == 0 || y == 0",
        "x == minValue && y == -1",
        "y == minValue && x == -1",
        "if (x > 0)",
        "if (y > 0)",
        "x > maxValue / y",
        "y < minValue / x",
        "x < minValue / y",
        "y < maxValue / x",
    )
    low, high = z.BitVecVal(-128, 8), z.BitVecVal(127, 8)
    full = z.SignExt(8, x) * z.SignExt(8, y)

    def over(inclusive):
        pos = z.If(y > 0, x >= high / y if inclusive else x > high / y, y < low / x)
        neg = z.If(y > 0, x < low / y, y < high / x)
        return z.And(
            x != 0, y != 0, z.Or(z.And(x == low, y == -1), z.And(y == low, x == -1), z.If(x > 0, pos, neg))
        )

    check(
        b,
        "mul_signed_byte",
        [],
        over(False),
        z.Or(full > 127, full < -128),
        over(True),
        "signed product overflow agrees with widened arithmetic in all quadrants",
        "make positive quadrant inclusive",
    )
    exp = Body("OverflowChecking", "Binpow")
    require(b, "OverflowChecker.IsExpOverflow")
    require(Body("OverflowChecking", "IsExpOverflow"), "Binpow(x, y)")
    step = int(grab(r"exponent >>= (\d+)", exp))
    y = z.BitVec("exponent", 64)
    check(
        b,
        "power_termination",
        [z.UGT(y, 1)],
        z.ULT(z.LShR(y, step), y),
        z.BoolVal(True),
        z.ULT(z.LShR(y, step - 1), y),
        "binary exponentiation strictly decreases the unsigned exponent",
        "remove exponent shift",
    )


def tuple_pipeline(check):
    emit = Body(EM, "Block")
    require(
        emit,
        "for (i in start..body.FirstSuccessor(id)) { Value(body.Operand(id, i)) }",
        "Instruction(id, kind)",
    )
    instruction = Body(EM, "Instruction")
    require(instruction, "case ExprKind.TUPLE => code.PushOp(OpCode.TUPLE); code.PushCell(count)")
    require(dispatch(Body(VM, "Run"))["TUPLE"], "MakeTuple(interpStack.ArgsPop(code.Get(pc + 1)))")
    require(Body(ST, "ArgsPop"), "out.add(ArgsPopIVal())", "remaining--", "ReverseValues(out)")
    reverse = Body(ST, "ReverseValues")
    offset = int(grab(r"right: Int64 = values.size - (\d+)", reverse))
    require(Body(IV, "MakeTuple"), "ITUPLE, elements: items")
    require(Body(IV, "init"), "for (item in items)", "this.elements.add(item.Clone())")
    require(
        Body(CE, "Sequence"),
        "for (i in 0..content.size)",
        "elements.add(Convert(itemType, content[i]) ?? return None)",
    )
    # Abstract clone and successful element conversion by a semantic value ID.
    h, n, i = z.Ints("base arity tuple_slot")
    values = z.Array("data_operands", z.IntSort(), z.BitVecSort(64))

    def from_stack(index):
        return values[(h + n - 1 - index) - h]

    d = [h >= 0, n >= 1, i >= 0, i < n, h + n < 2**63]
    check(
        instruction,
        "tuple_lower_execute_materialize",
        d,
        from_stack(n - offset - i),
        values[i],
        from_stack(i),
        "arbitrary tuple slot survives lowering, LIFO collection, reversal and conversion",
        "drop reversal before materialization",
    )
