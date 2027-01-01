"""Specialize Cangjie emission branches, then symbolically execute the emitted stack code."""

import re

from core import (
    BC,
    OV,
    WA,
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
    need,
    number,
    op,
    require,
    resize,
    typename,
    z,
)


def bounds(label):
    return tuple(map(number, grab(r"\(([^,]+), ([^)]+)\)", arm(fn(WA, "intBoundsI64")[1], label))))


def block(s, i):
    require(s[i] == "{", s[i : i + 60])
    depth = 0
    for j in range(i, len(s)):
        depth += (s[j] == "{") - (s[j] == "}")
        if not depth:
            return s[i + 1 : j], j + 1
    raise ValueError("unterminated emission block")


def specialize(s, env):
    """Select only compiler-time ifs. f.ifOp() belongs to the target program."""

    def cond(c):
        if " || " in c:
            return any(map(cond, c.split(" || ")))
        if " && " in c:
            return all(map(cond, c.split(" && ")))
        if c.startswith("!"):
            return not cond(c[1:])
        if " == " in c:
            a, b = c.split(" == ")
            return env[a] == env.get(b, b.split(".")[-1])
        if " < " in c:
            a, b = c.split(" < ")
            return env[a] < int(b)
        if " > " in c:
            a, b = c.split(" > ")
            return env[a] > int(b)
        return env[c]

    out = ""
    while m := re.search(r"\bif \(([^()]+)\)\s*\{", s):
        out += s[: m.start()]
        chosen = None
        while True:
            body, end = block(s, m.end() - 1)
            if chosen is None and cond(m[1]):
                chosen = body
            s = s[end:].lstrip()
            if not s.startswith("else"):
                break
            s = s[4:].lstrip()
            if s.startswith("{"):
                body, end = block(s, 0)
                if chosen is None:
                    chosen = body
                s = s[end:]
                break
            m = re.match(r"if \(([^()]+)\)\s*\{", s)
            require(m, s[:70])
        out += specialize(chosen or "", env).strip() + " "
    return out + s


def narrow_text(label):
    if label.endswith(("8", "16")):
        return arm(fn(WA, "emitNarrowInt32")[1], label)
    need(fn(WA, "emitNarrowInt32")[1], "case _ => ()")
    return ""


def tokens(text, label, env):
    s = specialize(text, env)
    s = re.sub(r"emitNarrowInt32\(f, \w+\)", lambda _: narrow_text(label), s)
    s = re.sub(r"(?:Int32|Int64|i32Bits)\((\w+)\)", r"\1", s)
    s = re.sub(r"let \w+ = f.addLocal\(\w+\)", "", s)
    pattern = r"(emitVal|f\.\w+)\(([^()]*)\)"
    rest = re.sub(pattern, "", s)
    require(not rest.strip(" ;\n\t}"), rest)
    return [(k.split(".")[-1], v.strip()) for k, v in re.findall(pattern, s)]


BIN = {}
for first, names in [
    (0x46, "EQ NE SLT ULT SGT UGT SLE ULE SGE UGE"),
    (0x51, "EQ NE SLT ULT SGT UGT SLE ULE SGE UGE"),
    (0x6A, "ADD SUB MUL SDIV UDIV SREM UREM AND OR XOR SHL ASHR LSHR"),
    (0x7C, "ADD SUB MUL SDIV UDIV SREM UREM AND OR XOR SHL ASHR LSHR"),
]:
    BIN.update(enumerate(names.split(), first))


def execute(program, inputs, constants):
    stack = []
    loc = {}
    panic = z.BoolVal(False)
    frames = []
    for ins, arg in program:
        if ins == "emitVal":
            stack.append(inputs[arg])
        elif ins == "localGet":
            stack.append(loc[arg])
        elif ins == "localSet":
            v = stack.pop()
            loc[arg] = v != 0 if arg == "lOv" and z.is_bv(v) else v
        elif ins in ("i32Const", "i64Const"):
            v = constants[arg] if arg in constants else number(arg)
            stack.append(B(v, int(ins[1:3])))
        elif ins == "op":
            code = number(arg)
            b = stack.pop()
            if code in (0xAC, 0xAD, 0xA7):
                stack.append(resize(b, 32 if code == 0xA7 else 64, code == 0xAC))
            elif code in (0x45, 0x50):
                stack.append(b == 0)
            else:
                a = stack.pop()
                inst = BIN[code]
                if z.is_bool(a) and inst in ("AND", "OR"):
                    stack.append((z.And if inst == "AND" else z.Or)(a, b))
                else:
                    if inst in ("SHL", "ASHR", "LSHR"):
                        b = b & (a.size() - 1)
                    stack.append(op(inst, a, b))
        elif ins == "ifOp":
            test = stack.pop()
            frames.append((test, stack.copy(), loc.copy(), panic, None))
        elif ins == "elseOp":
            t, st, ls, p, _ = frames.pop()
            frames.append((t, st, ls, p, (stack, loc, panic)))
            stack, loc, panic = st.copy(), ls.copy(), p
        elif ins == "end":
            t, st, ls, p, yes = frames.pop()
            if yes is None:
                yes = (stack, loc, panic)
                stack, loc, panic = st, ls, p
            a, b, c = yes
            require(len(a) == len(stack) and b.keys() == loc.keys(), "branch shape")
            stack = [z.If(t, x, y) for x, y in zip(a, stack)]
            loc = {i: z.If(t, b[i], v) for i, v in loc.items()}
            panic = z.If(t, c, panic)
        elif ins == "call":
            require(arg in ("rt.fnPanicOverflow", "rt.fnPanicDivByZero"), arg)
            panic = z.BoolVal(True)
        else:
            raise ValueError(ins)
    require(len(stack) == 1 and not frames, program)
    return panic, stack[0]


def wire(n):
    return "WASM_I64" if n == 64 else "WASM_I32"


def arith(sg, n, label, mode, k):
    src = fn(WA, "emitBinaryOp")
    body = src[1]
    require((("TypeKind." + label) in fn(WA, "isSignedInt")[1]) == sg, label)
    env = {
        "signed": sg,
        "strat": mode,
        "checkOverflow": mode != "WRAPPING",
        "isSubUnsigned": not sg and k == "SUB",
    }
    if n < 64:
        small = body.split("let isSmallOrI32Int =")[1].split("if (isSmallOrI32Int) {")[1]
        head, matches = small.split("match (kind) {", 1)
        head = head[head.index("emitVal(a)") :]
        mid = arm(matches.split("}")[0], k if k != "MUL" else "_")
        need(small, "f.localSet(lWide)", "signed, !signed && kind == ExprKind.SUB)")
        finish = fn(WA, "emitFinishSmallInt")
        text = head + mid + "; f.localSet(lWide); " + finish[1].split("): Unit {")[1]
        if mode != "WRAPPING":
            src = finish
    else:
        text = arm(body.split("let checkOverflow =")[1].split("let isSmallOrI32Int")[0], k)
    program = tokens(text, label, env)
    lo, hi = bounds(label)
    const = {"minV": lo, "maxV": hi}
    x, y = z.BitVecs("a b", n)
    factor = None
    if n == 64 and k == "MUL" and mode != "WRAPPING":
        # Avoid a nonlinear 64-bit divide proof. These are constant-strength reductions.
        factor = 2
        x = B(factor, n)
    w = max(n, 32)
    args = {"a": resize(x, w, sg), "b": resize(y, w, sg)}
    flag, res = execute(program, args, const)
    mathwidth = max(64, 2 * n)
    exact = op(k, resize(x, mathwidth, sg), resize(y, mathwidth, sg))
    full = resize(exact, mathwidth + 1, sg or k == "SUB")
    low, high = limits(n, sg)
    ov = z.Or(full < low, full > high)
    expected = clamp(full, n, sg) if mode == "SATURATING" else resize(exact, n)
    ref = (ov if mode == "CHECKED" else False, resize(expected, w, sg))
    # Change the emitted instruction itself before rerunning the stack.
    bad = list(program)
    idx = next(i for i, (ins, arg) in enumerate(bad) if ins == "op" and BIN.get(number(arg)) == k)
    bad[idx] = ("op", "0x85u8")
    mut = execute(bad, args, const)
    key = "wasm_" + typename(sg, n) + "_" + k.lower() + "_" + mode.lower() + ("_by2" if factor else "")
    eq(
        key,
        src,
        "Wasm "
        + mode
        + " flag and canonical register vs full precision "
        + k
        + (" by two" if factor else ""),
        "emit i64.xor instead of i64." + k.lower(),
        (flag, res),
        ref,
        mut,
        witness=z.And(x == 2, y == 3) if k == "MUL" else None,
    )


def shifts(sg, n, label, k):
    src = fn(WA, "emitBinaryOp")
    body = src[1]
    text = body.split("let lB = f.addLocal(bWty)")[1].split("return")[0]
    text = (
        text.split("} else {\n                emitVal(a)")[0]
        + text[text.index("if (wty == WASM_I64 &&") :]
    )
    w = max(n, 32)
    cw = 64 if w == 32 else 32
    env = {"signed": sg, "kind": k, "wty": wire(w), "bWty": wire(cw)}
    program = tokens(text, label, env)
    x = z.BitVec("operand", n)
    c = z.BitVec("count", cw)
    args = {"a": resize(x, w, sg), "b": c}

    def result(bits):
        panic, v = execute(program, args, {"effBits": bits})
        return panic, z.If(panic, B(0, w), v)

    invalid = z.Or(c < 0, c >= n)
    raw = op("SHL" if k == "LSHIFT" else "ASHR" if sg else "LSHR", x, resize(c, n))
    ref = (invalid, z.If(invalid, B(0, w), resize(raw, w, sg)))
    eq(
        "wasm_" + typename(sg, n) + "_" + k.lower(),
        src,
        "Wasm mixed-width shift and original-count guard",
        "increase effective width by one",
        result(n),
        ref,
        result(n + 1),
    )


def numeric_cast(sg, n, dsg, d, mode):
    src = fn(WA, "emitNumericCast")
    label = kind(dsg, d)
    body = src[1].split("if (!checkOverflow) {")[1]
    fast = body.split("return")[0]
    slow = body.split("let lSrc64 = f.addLocal(WASM_I64)")[1].split("return")[0]
    env = {"sSigned": sg, "dSigned": dsg, "dBits": d, "sw": wire(n), "dw": wire(d), "strat": mode}
    program = tokens(fast if mode == "WRAPPING" else slow, label, env)
    x = z.BitVec("from", n)
    inputs = {"srcId": resize(x, max(n, 32), sg)}
    lo, hi = bounds(label)
    const = {"dMin": lo, "dMax": hi}
    actual = execute(program, inputs, const)
    math = resize(x, 65, sg)
    a, b = limits(d, dsg)
    flag = z.Or(math < a, math > b)
    value = clamp(math, d, dsg) if mode == "SATURATING" else resize(math, d)
    ref = (flag if mode == "CHECKED" else False, resize(value, max(d, 32), dsg))
    key = "wasm_cast_" + typename(sg, n) + "_to_" + typename(dsg, d) + "_" + mode.lower()
    if mode == "WRAPPING":
        bad = list(program)
        if n < 64 and d == 64:
            if not sg and n < 32:
                bad[1:1] = [
                    ("i32Const", str(32 - n)),
                    ("op", "0x74u8"),
                    ("i32Const", str(32 - n)),
                    ("op", "0x75u8"),
                ]
                bad[-1] = ("op", "0xACu8")
            else:
                bad[1] = ("op", "0xADu8" if sg else "0xACu8")
            desc = "swap source extension signedness"
        elif d < 32:
            bad = bad[:-4] if dsg else bad[:-2]
            desc = "omit canonical narrowing"
        else:
            # Replace low-word extraction with high-word extraction.
            bad[1:1] = [("i64Const", "32"), ("op", "0x88u8")]
            desc = "take high word"
        mut = execute(bad, inputs, const)
    else:
        # Shift a reachable bound inward, including signed -> unsigned lower bound.
        bad = list(program)
        if (1 << (n - int(sg))) - 1 > b:
            mut = execute(bad, inputs, dict(const, dMax=hi - 1))
            desc = "lower inclusive maximum"
        else:
            idx = bad.index(("i64Const", "0"))
            bad[idx] = ("i64Const", "2")
            mut = execute(bad, inputs, const)
            desc = "raise lower threshold"
    eq(
        key,
        src,
        "Wasm cast register and overflow guard vs signed 65-bit specification",
        desc,
        actual,
        ref,
        mut,
    )


def build():
    discrepancies()
    for signed in (True, False):
        full_multiply(signed)
    for sg in (True, False):
        for n in WIDTHS:
            label = kind(sg, n)
            require(int(arm(fn(WA, "intBitWidth")[1], label)) == n, label)
            for k in ("LSHIFT", "RSHIFT"):
                if sg or k == "RSHIFT" or n < 32:
                    shifts(sg, n, label, k)
            for k in ("DIV", "MOD"):
                modes = ("WRAPPING", "CHECKED", "SATURATING") if sg and k == "DIV" else ("WRAPPING",)
                for mode in modes:
                    divrem(sg, n, label, k, mode)
            for k in ("ADD", "SUB", "MUL"):
                for mode in ("WRAPPING", "CHECKED", "SATURATING"):
                    arith(sg, n, label, mode, k)
            for dsg in (True, False):
                for d in WIDTHS:
                    if n == d and sg == dsg:
                        continue
                    if d < n and (d < 32 or dsg) or n < 64 and d == 64 and dsg:
                        numeric_cast(sg, n, dsg, d, "WRAPPING")
                    a, b = limits(n, sg)
                    lo, hi = limits(d, dsg)
                    if a < lo or b > hi:
                        for mode in ("CHECKED", "SATURATING"):
                            numeric_cast(sg, n, dsg, d, mode)


def divrem(sg, n, label, k, mode):
    src = fn(WA, "emitBinaryOp")
    body = src[1].split("let checkOverflow =")[1].split("let isSmallOrI32Int =")
    text = arm(body[int(n != 64)], k)
    text = text.replace("let (minV, maxV) = intBoundsI64(ty)", "").replace(
        "let (minV, _) = intBoundsI64(ty)", ""
    )
    # The unreachable arm contributes no value. A dummy of the correct
    # width is harmless because post-panic register contents are masked.
    w = max(32, n)
    text = text.replace("f.unreachable()", f"f.i{w}Const(0)")
    env = {"signed": sg, "strat": mode, "neverOverflow": False, "isSmallOrI32Int": n <= 32}
    program = tokens(text, label, env)
    lo, hi = bounds(label)
    x, y = z.BitVecs("x y", n)
    a, b = resize(x, w, sg), resize(y, w, sg)

    def outcome(panic, value):
        return panic, z.If(panic, B(0, w), value)

    def run(prog):
        return outcome(*execute(prog, {"a": a, "b": b}, {"minV": lo, "maxV": hi}))

    low, high = limits(n, sg)
    edge = z.And(sg, x == low, y == -1)
    trap = z.Or(y == 0, z.And(k == "DIV", mode == "CHECKED", edge))
    special = 0 if k == "MOD" else high if mode == "SATURATING" else low
    normal = op(("S" if sg else "U") + ("DIV" if k == "DIV" else "REM"), a, b)
    ref = outcome(trap, z.If(edge, B(special, w), normal))
    bad = program.copy()
    panic = bad.index(("call", "rt.fnPanicDivByZero"))
    # Omit the entire Wasm if/then/end block with its test.
    require(bad[panic - 3] == ("localGet", "lB") and bad[panic + 1][0] == "end", bad)
    del bad[panic - 3 : panic + 2]
    eq(
        "wasm_" + typename(sg, n) + "_" + k.lower() + "_" + mode.lower(),
        src,
        "Wasm panic and register on zero, MIN/-1 and ordinary " + k,
        "omit zero panic",
        run(program),
        ref,
        run(bad),
    )


def discrepancies():
    expr = fn(WA, "emitExpr")[1]
    need(fn(WA, "Run")[1], "if (!errors.isEmpty())", "WasmEmitResult(false, Array<UInt8>()")
    need(
        fn(BC, "PushIfNotOverflow")[1],
        "strategy == OverflowStrategy.CHECKED",
        "MakeBool(overflow)",
        "fields.add(value)",
    )
    # Compare the CHECKED payload contract across the interpreter and the
    # direct emitter for the same binary operation (not intrinsic dispatch).
    left, right = z.BitVecs("checked_left checked_right", 8)
    code = fn(WA, "emitFinishSmallInt")[1].split("): Unit {")[1]
    env = {"strat": "CHECKED", "signed": True, "isSubUnsigned": False}
    seq = tokens("emitVal(wide); f.localSet(lWide); " + code, "TYPE_INT8", env)
    panic, _ = execute(
        seq, {"wide": resize(left, 64, True) + resize(right, 64, True)}, {"minV": -128, "maxV": 127}
    )
    overflow = resize(left, 9, True) + resize(right, 9, True) > 127
    finding(
        "wasm_checked_payload",
        z.And(left == 127, right == 1, panic, overflow),
        wasm_panic=panic,
        bchir_none=overflow,
    )
    # Unsupported operations emit a diagnostic AND placeholder. This does
    # not imply a successful compilation with an incorrect executable.
    need(fn(WA, "nonTryEquivalent")[1], "TRY_EXP => ExprKind.EXP")
    need(expr, 'errors.add("unsupported CHIR expression: "', "emitDefaultConst(f, wasmValType(resTy))")
    require("ExprKind.EXP" not in expr, "revisit direct Wasm power")
    default = int(grab(r"WASM_I64\) \{ f.i64Const\((\d+)\)", fn(WA, "emitDefaultConst")[1]))
    x = z.BitVec("power_base", 64)
    finding(
        "wasm_exp_unsupported",
        z.And(x == 2, x * x * x != default),
        cube=x * x * x,
        diagnostic_placeholder=B(default, 64),
    )
    neg = arm(expr, "NEG")
    need(
        neg,
        "isSignedInt(ty) && strat == OverflowStrategy.SATURATING",
        "isSignedInt(ty) && (strat == OverflowStrategy.THROWING",
        "maxV, isSignedInt(ty), false)",
    )
    need(fn(OV, "IsUIntOverflow")[1], "NEG => IsUnsignedSubOverflow(0u64, rhs")
    need(fn(OV, "IsUnsignedSubOverflow")[1], "overflow = x < y", "wrapped > x) { 0u64 }")
    need(fn(BC, "EvaluateUnary")[1], "OverflowChecker.IsUIntOverflow(sizedKind, ExprKind.NEG")
    for n in (8, 16, 32, 64):
        lab = kind(False, n)
        a = z.BitVec("unsigned_input", n)
        arg = resize(a, max(32, n))
        lo, hi = bounds(lab)
        if n == 64:
            # The unsigned path bypasses both signed checks.
            raw = neg.split("else if (wty == WASM_I64) {")[1].split("let (minV, maxV)")[0]
            text = raw.split("} else {")[-2].split("}")[0]
            args = {"lA": arg}
            text = text.replace("f.localGet(lA)", "emitVal(lA)")
        else:
            text = neg.split("let lWide = f.addLocal(WASM_I64)")[1].split("emitFinishSmallInt(")[0]
            text = (
                text.replace("isSignedInt(ty)", "signed")
                + fn(WA, "emitFinishSmallInt")[1].split("): Unit {")[1]
            )
            args = {"op0": arg}
        env = {"signed": False, "strat": "SATURATING", "isSubUnsigned": False}
        panic, result = execute(tokens(text, lab, env), args, {"minV": lo, "maxV": hi})
        wrapped = -a
        bchir = z.If(z.And(z.UGT(a, 0), z.UGT(wrapped, 0)), B(0, n), wrapped)
        finding(
            "wasm_neg_sat_" + str(n),
            z.And(a == 1, z.Not(panic), resize(result, n) != bchir),
            wasm_result=result,
            chir_result=bchir,
        )
        if n == 64:
            finding(
                "wasm_neg_throw",
                z.And(a == 1, z.Not(panic), z.UGT(a, 0)),
                wasm_result=result,
                wasm_panic=panic,
                chir_overflow=z.UGT(a, 0),
            )


def full_multiply(sg):
    """General i64 multiply/divide-back proof with an exact modular product."""
    src = fn(WA, "emitBinaryOp")
    text = arm(src[1].split("let checkOverflow =")[1], "MUL")
    program = tokens(text, kind(sg, 64), {"signed": sg, "checkOverflow": True, "strat": "SATURATING"})

    def sequence(*items):
        require(any(program[i : i + len(items)] == list(items) for i in range(len(program))), items)

    get = lambda v: ("localGet", v)
    const = lambda v: ("i64Const", v)
    opcode = lambda v: ("op", v + "u8")
    sequence(get("lA"), get("lB"), opcode("0x7E"), ("localSet", "lR"))
    sequence(get("lA"), const("0"), opcode("0x52"), ("ifOp", ""))
    sequence(
        get("lR"),
        get("lA"),
        opcode("0x7F" if sg else "0x80"),
        get("lB"),
        opcode("0x52"),
        ("localSet", "lOv"),
    )
    sequence(get("lOv"), ("ifOp", ""))
    if sg:
        sequence(
            get("lA"),
            const("-1"),
            opcode("0x51"),
            ("ifOp", ""),
            get("lB"),
            const("Int64.Min"),
            opcode("0x51"),
        )
        sequence(get("lA"), get("lB"), opcode("0x85"), const("0"), opcode("0x53"))
        sequence(const("Int64.Min"), ("elseOp", ""), const("Int64.Max"))
    else:
        sequence(const("-1"), ("localSet", "lR"))
    lo, hi = limits(64, sg)
    a, b, r, k = z.Ints("a b wrapped high_multiple")
    p = a * b
    # The equation uniquely specifies the signed or unsigned i64 residue.
    domain = z.And(p == r + k * (1 << 64), *[z.And(v >= lo, v <= hi) for v in (a, b, r)])
    # trunc(r/a) == b iff r-a*b has the dividend's sign (or is zero)
    # and its magnitude is strictly less than the divisor magnitude.
    rem = r - p
    equal = z.And(z.Abs(rem) < z.Abs(a), z.Or(rem == 0, z.And(r < 0, rem < 0), z.And(r > 0, rem > 0)))
    test = z.And(a != 0, z.Not(equal))
    minus = z.And(sg, a == -1)
    flag = z.If(minus, b == lo, test)
    sign = z.Xor(a < 0, b < 0)
    actual = z.If(flag, z.If(sign, lo, hi), r)
    ref = z.If(p < lo, lo, z.If(p > hi, hi, p))
    # Changing the zero bypass into a one bypass would attempt divide by zero.
    poison = z.And(z.Not(minus), a != 0, z.Or(a == 0, z.And(sg, r == lo, a == -1)))
    bad = z.And(z.Not(minus), a != 1, z.Or(a == 0, z.And(sg, r == lo, a == -1)))
    eq(
        "wasm_" + typename(sg, 64) + "_mul_general",
        src,
        "all i64 products, divide safety, checked flag and saturation",
        "bypass one rather than zero",
        (poison, flag, actual),
        (False, z.Or(p < lo, p > hi), ref),
        (bad, flag, actual),
        domain,
        witness=z.And(a == 0, b == 1),
    )
