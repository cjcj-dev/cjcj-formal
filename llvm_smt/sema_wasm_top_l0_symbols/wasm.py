"""Wasm32 numeric and external-call semantics at the WasmFuncBuilder boundary."""

import ast
from itertools import product

from core import (
    bfs,
    body,
    one,
    pairs,
    prove,
    re,
    read,
    reject,
    require,
    source,
    witness,
    z,
)

NA, CHECK, WRAP, THROW, SAT = range(5)
INTS = {
    prefix + suffix: (width, prefix == "INT")
    for prefix in ("INT", "UINT")
    for suffix, width in [("8", 8), ("16", 16), ("32", 32), ("_NATIVE", 32), ("64", 64)]
}
FPS = {"FLOAT16": 32, "FLOAT32": 32, "FLOAT64": 64}


def extend(x, w, signed):
    return (z.SignExt if signed else z.ZeroExt)(w - x.size(), x)


def bounds(w, s):
    return (-(1 << (w - 1)), (1 << (w - 1)) - 1) if s else (0, (1 << w) - 1)


def narrow(v, w, s):
    if w == 64:
        return v
    x = z.Extract(31, 0, v)
    if w == 32:
        return x
    return ((x << (32 - w)) >> (32 - w)) if s else x & ((1 << w) - 1)


def intcast(src, dst):
    sw, ss = INTS[src]
    dw, ds = INTS[dst]
    low, high = bounds(dw, ds)
    x = z.BitVec("x", sw)
    strategy = z.Int("strategy")
    never = z.Bool("neverOverflow")
    st = z.If(never, WRAP, strategy)
    check = one(st, [THROW, CHECK, SAT])
    reg = extend(x, max(32, sw), ss)
    v = extend(reg, 64, ss)
    # Execute signed lower then signed/unsigned upper test on the updated local.
    lower = v < low if ss and (not ds or dw < 64) else False
    below = z.And(check, lower)
    v1 = z.If(z.And(below, st == SAT), z.BitVecVal(low, 64), v)
    upper = (v1 > high if ss and ds else z.UGT(v1, high)) if dw < 64 or (ds and not ss) else False
    above = z.And(check, upper)
    panic = z.And(st != SAT, z.Or(below, above))
    out = narrow(z.If(z.And(above, st == SAT), z.BitVecVal(high, 64), v1), dw, ds)
    # Reference uses one signed *65-bit* domain, including the full UInt64 range.
    ref = extend(x, 65, ss)
    over = z.Or(ref < low, ref > high)
    trap = z.And(z.Not(never), one(strategy, [CHECK, THROW]), over)
    saturate = z.And(z.Not(never), strategy == SAT)
    bounded = z.If(
        z.And(saturate, ref < low),
        z.BitVecVal(low, 65),
        z.If(z.And(saturate, ref > high), z.BitVecVal(high, 65), ref),
    )
    want = extend(z.Extract(dw - 1, 0, bounded), max(32, dw), ds)
    prove(
        src + " -> " + dst, z.And(panic == trap, z.Or(trap, out == want)), strategy >= 0, strategy <= 4
    )
    if src == "UINT64" and dst == "INT64":
        reject("signed upper test on UInt64", z.And(st == CHECK, panic, z.Not(v > high)), bits=x)
    if src == "INT8" and dst == "UINT64":
        reject("zero extend negative", z.And(st == WRAP, x == -1, z.ZeroExt(56, x) != out), bits=x)
    if src == "INT64" and dst == "INT8":
        reject(
            "wrap instead of clamp",
            z.And(x == 128, st == SAT, narrow(v, dw, ds) != out),
            input=x,
            result=out,
        )


def floatcast(dst):
    w, s = INTS[dst]
    lo, hi = bounds(w, s)
    fp = z.Float64()
    x = z.FP("f", fp)
    trunc = z.fpRoundToIntegral(z.RTZ(), x)
    nan = z.fpIsNaN(x)
    below = z.fpLT(trunc, z.FPVal(lo, fp))
    above = z.fpGEQ(trunc, z.FPVal(hi + 1, fp))
    inrange = z.Not(z.Or(nan, below, above))
    # Native trunc op is partial. Both the logical type and physical carrier
    # must be in range, also for +/- infinity, signed zeros and NaNs.
    nativeMin, nativeMax = bounds(max(w, 32), s)
    safe = z.And(
        z.Not(z.fpIsInf(trunc)),
        z.Not(z.fpIsNaN(trunc)),
        z.fpGEQ(trunc, z.FPVal(nativeMin, fp)),
        z.fpLT(trunc, z.FPVal(nativeMax + 1, fp)),
    )
    prove(dst + " legal native conversion", z.Implies(inrange, safe))
    prove(
        dst + " exact trunc domain",
        inrange == z.And(z.fpGEQ(trunc, z.FPVal(lo, fp)), z.fpLT(trunc, z.FPVal(hi + 1, fp))),
    )
    # Integer quotient for any finite RTZ result. Infinity classes compare
    # below/above all integers. -2 denotes NaN, -1 and 1 denote infinities.
    cls, q, st = z.Ints("class truncated strategy")
    throw = one(st, [CHECK, THROW])
    small = z.Or(cls == -1, z.And(cls == 0, q < lo))
    large = z.Or(cls == 1, z.And(cls == 0, q >= hi + 1))
    trap = z.And(throw, z.Or(cls == -2, small, large))
    value = z.If(cls == -2, 0, z.If(small, lo, z.If(large, hi, q)))
    good = z.And(cls == 0, q >= lo, q <= hi)
    dom = [one(cls, [-2, -1, 0, 1]), st >= 0, st <= 4]
    prove(
        dst + " panic and clamp",
        z.And(
            trap == z.And(throw, z.Not(good)),
            value >= lo,
            value <= hi,
            z.Implies(good, value == q),
            z.Implies(cls == -2, value == 0),
            z.Implies(small, value == lo),
            z.Implies(large, value == hi),
        ),
        *dom,
    )
    # Independent of the range proof, check the native result carrier and
    # small-integer canonicalization for every representable result.
    raw = z.BitVec("integer_result", w)
    native = extend(raw, max(w, 32), s)
    prove(dst + " post-trunc canonical", narrow(extend(native, 64, s), w, s) == native)
    if dst == "INT8":
        # Real representable binary64 witnesses, linked to the quotient.
        wrap = z.If(q % 256 >= 128, q % 256 - 256, q % 256)
        witness(
            "WRAPPING f64 -> i8",
            z.And(
                st == WRAP,
                cls == 0,
                x == z.FPVal(128, fp),
                above,
                q == z.fpToReal(trunc),
                value != wrap,
            ),
            {"input": x, "wasm": value, "bchir": wrap},
        )
        witness(
            "THROWING fractional upper edge",
            z.And(
                x == z.FPVal(127.5, fp),
                inrange,
                z.fpGT(x, z.FPVal(127, fp)),
                st == THROW,
                cls == 0,
                q == z.fpToReal(trunc),
                z.Not(trap),
            ),
            {"input": x, "wasm": value, "panic": trap},
        )
        reject("NaN bypass", z.And(nan, z.Not(below), z.Not(above), z.Not(inrange)), input=x)
    if dst == "UINT64":
        reject(
            "upper bound inclusive",
            z.And(x == z.FPVal(2**64, fp), above, z.Not(z.fpGT(trunc, z.FPVal(2**64, fp)))),
            input=x,
        )
        witness(
            "WRAPPING +infinity -> u64",
            z.And(st == WRAP, cls == 1, x == z.fpPlusInfinity(fp), above, value != 0),
            {"input": x, "wasm": value},
        )


def carrier(t):
    return ("f" + str(FPS[t])) if t in FPS else "i" + str(max(INTS.get(t, (32, False))[0], 32))


def conversions():
    # Extract all fallback opcode families, including raw carriers (Rune / Bool).
    code = body["casts"].split("if (sw == dw)")[1]
    ops = {}
    for a, b, part in re.findall(
        r"sw == WASM_(\w+) && dw == WASM_(\w+)\) \{(.*?)(?=else if|\Z)", code, re.S
    ):
        ops[a.lower(), b.lower()] = re.findall(r"0x(..)u8", part)
    want = {
        ("i32", "i64"): ["AC", "AD"],
        ("i64", "i32"): ["A7"],
        ("i32", "f32"): ["B2", "B3"],
        ("i64", "f32"): ["B4", "B5"],
        ("f64", "f32"): ["B6"],
        ("i32", "f64"): ["B7", "B8"],
        ("i64", "f64"): ["B9", "BA"],
        ("f32", "f64"): ["BB"],
        ("f32", "i32"): ["A8", "A9"],
        ("f64", "i32"): ["AA", "AB"],
        ("f32", "i64"): ["AE", "AF"],
        ("f64", "i64"): ["B0", "B1"],
    }
    require(ops == want, "fallback opcodes")

    # Integer-to-float and float-width conversions are IEEE RNE. Compare the
    # decoded opcode to the signedness and destination of the requested cast.
    def convert(x, sg, d):
        if z.is_fp(x):
            return z.fpToFP(z.RNE(), x, d) if x.sort() != d else x
        return (z.fpSignedToFP if sg else z.fpUnsignedToFP)(z.RNE(), x, d)

    for src, dst in product([*INTS, *FPS], FPS):
        a, b = carrier(src), carrier(dst)
        fmt = z.Float32() if b == "f32" else z.Float64()
        if src in INTS:
            width, sg = INTS[src]
            v = extend(z.BitVec("src", width), max(width, 32), sg)
            opcode = ops[a, b][0 if sg else 1]
            actual = convert(v, opcode in ("B2", "B4", "B7", "B9"), fmt)
        else:
            v = z.FP("src_fp", z.Float32() if a == "f32" else z.Float64())
            sg = False
            actual = (
                v if a == b else convert(v, False, z.Float32() if ops[a, b] == ["B6"] else z.Float64())
            )
        prove(src + " to " + dst + " carrier", actual == convert(v, sg, fmt))
    v = z.FP("src32", z.Float32())
    rounded = convert(convert(v, False, z.Float16()), False, z.Float32())
    witness(
        "binary16 rounding absent",
        z.And(v == z.FPVal(2049, z.Float32()), rounded != v),
        {"wasm": v, "binary16": rounded},
    )
    reject(
        "signed conversion for u32",
        z.And(
            z.BitVec("u32", 32) == -1,
            convert(z.BitVec("u32", 32), True, z.Float64())
            != convert(z.BitVec("u32", 32), False, z.Float64()),
        ),
        bits=z.BitVec("u32", 32),
    )


def casts():
    numeric_bindings()
    require(
        re.findall(r"0x(..)u8", body["casts"])[:21]
        == [
            "AC",
            "AD",
            "A7",
            "AC",
            "AD",
            "53",
            "55",
            "53",
            "56",
            "56",
            "56",
            "A7",
            "BB",
            "62",
            "9D",
            "63",
            "66",
            "B0",
            "B1",
            "AA",
            "AB",
        ],
        "integer / fp opcodes",
    )
    require(
        "f.unreachable()"
        in read("wasmemit/src/WasmRuntimeHelpers.cj").split("func emitPanicWithMsg")[1],
        "panic must not return",
    )
    for s, d in product(INTS, repeat=2):
        intcast(s, d)
    for dst in INTS:
        floatcast(dst)
    conversions()
    types = [*INTS, *FPS, "RUNE", "BOOLEAN"]

    def step(st):
        phase, s, d, strat = st
        if phase == "start":
            return [("read", i, j, k) for i, j, k in product(types, types, range(5))]
        if phase == "read":
            if s in INTS and d in INTS:
                route = "check" if strat in (CHECK, SAT, THROW) else "wrap"
            elif s in FPS and d in INTS:
                route = "fpcheck"
            else:
                route = "identity" if carrier(s) == carrier(d) else carrier(s) + ">" + carrier(d)
            return [(route, s, d, strat)]
        if phase in ("check", "fpcheck"):
            outcomes = ["emit"]
            # With integer widening there may be no input that overflows.
            if phase == "fpcheck":
                outcomes += ["nan", "low", "high"]
            else:
                low, high = bounds(*INTS[s])
                dlow, dhigh = bounds(*INTS[d])
                if low < dlow:
                    outcomes.append("low")
                if high > dhigh:
                    outcomes.append("high")
            return [(r, s, d, strat) for r in outcomes]
        if phase in ("low", "high", "nan"):
            return [("panic" if strat in (CHECK, THROW) else "clamp", s, d, strat)]
        if phase not in ("done", "panic"):
            return [("done", s, d, strat)]
        return []

    states = bfs(("start", "", "", 0), step, lambda s: s[0] != "panic" or s[3] in (CHECK, THROW))
    require(sum(q == "done" for q, *_ in states) == len(types) ** 2 * 5, "cast paths")
    print("169 numeric pairs plus Rune/Bool carriers, five overflow strategies")


# Stack characters i,l,f,d = Wasm i32, i64, f32, f64. g is a generic element.
# A '-' result denotes a Unit/void operation (conditional dummy i32).
def contracts():
    rows = []

    def add(idx, suffix, params, ret, helper=""):
        rows.append((idx, "_CNat" + suffix if suffix[0] != "_" else suffix, params, ret, helper))

    for prefix in ("_CGP", "_CGV"):
        add(0, prefix + "sample", "", "-")
    for name in ("6Object6<init>Hv", "9Exception6<init>Hv", "5Error6<init>Hv"):
        add(1, name, "i", "i")
    add(1, "6Object6<init>Hv", "", "i")
    for i, name, helper in [
        (2, "7println", "fnStrPrintln"),
        (3, "5print", "fnStrPrint"),
        (4, "8eprintln", "fnStrPrint impPrint"),
    ]:
        add(i, name + "HRNat6StringE", "i", "-", helper)
    add(5, "7printlnHv", "", "-", "impPrint")
    sb = "13StringBuilder"
    add(10, sb + "6<init>Hl", "il", "i", "fnSbInit")
    add(11, sb + "6<init>Hv", "i", "i", "fnSbInit")
    add(12, sb + "6appendHRNat6StringE", "ii", "-", "fnSbAppendStr")
    mangles = read("mangle/src/MangleUtils.cj").split("func PrimitiveTypeMangle(")[1].split("case _")[0]
    primitive = pairs(r'case TypeKind.TYPE_(\w+) => "(\w+)"', mangles)
    types = {
        primitive[t]: {"i32": "i", "i64": "l", "f32": "f", "f64": "d"}[carrier(t)]
        for t in [*INTS, *FPS, "RUNE", "BOOLEAN"]
    }
    for code, ty in types.items():
        family = (
            "I64"
            if code in "lqisa"
            else "U64"
            if code in "mrjth"
            else "F64"
            if code in ["d", "f", "Dh"]
            else "Bool"
            if code == "b"
            else "Rune"
        )
        if code in "lqisadfb":
            n = 6 if code in "lq" else 7 if code in "isa" else 8 if code in "df" else 9
            add(n, "7printlnH" + code, ty, "-", "fnPrintln" + family)
        n = (
            13
            if code in "lq"
            else 14
            if code in "isa"
            else 15
            if code in "mr"
            else 16
            if code in "jth"
            else 17
            if family == "F64"
            else 18
            if code == "b"
            else 19
        )
        add(n, sb + "6appendH" + code, "i" + ty, "-", "fnSbAppend" + family)
        if code in "lqisarmdfbc":
            n = (
                28
                if code == "l"
                else 29
                if code in "qisa"
                else 30
                if code == "r"
                else 31
                if code == "m"
                else 32
                if code in "df"
                else 33
                if code == "b"
                else 34
            )
            add(n, "X" + code + "8toStringHv", ty, "i", "fn" + family + "ToStr")
    add(20, sb + "8toStringHv", "i", "i", "fnSbToStr")
    for n, op in enumerate(("pl", "eq", "ne"), 21):
        for arg in ["Y0_", "6String"]:
            add(
                n,
                "6String" + op + "HRNat" + arg + "E",
                "ii",
                "i",
                "fnStrConcat" if n == 21 else "fnStrEq",
            )
    for n, op, ret in [(24, "4sizepg", "l"), (25, "7isEmpty", "i"), (26, "8toString", "i")]:
        add(n, "6String" + op + "Hv", "i", ret)
    add(27, "6StringixHl", "il", "i", "fnPanicOob")
    arr = "5ArrayIG_E"
    add(35, arr + "6<init>HA0_G_ll", "iill", "-")
    add(36, arr + "6<init>HlG_", "ilg", "-", "fnRawArrayNew")
    for prefix in ["XRNat", ""]:
        add(37, prefix + arr + "4sizepgHv", "i", "l")
    add(38, "XRNat" + arr + "7isEmptyHv", "i", "i")
    for n, op in enumerate(["ixHl", "12getUncheckedHl", "ixHlG_", "12setUncheckedHlG_"], 39):
        add(
            n,
            arr + op,
            "il" if n < 41 else "ilg",
            "g" if n < 41 else "-",
            "fnPanicOob" if n % 2 == 1 else "",
        )
    return rows


def parse_guard(g, name):
    # Allow only the equality, prefix, substring and Boolean nodes used here.
    def parse(node):
        if isinstance(node, ast.BoolOp):
            return (z.Or if isinstance(node.op, ast.Or) else z.And)(*[parse(e) for e in node.values])
        if isinstance(node, ast.Compare):
            require(node.left.id == "fname" and isinstance(node.ops[0], ast.Eq), g)
            return name == node.comparators[0].value
        require(isinstance(node, ast.Call) and node.func.value.id == "fname", g)
        arg = z.StringVal(node.args[0].value)
        return {"startsWith": z.PrefixOf(arg, name), "contains": z.Contains(name, arg)}[node.func.attr]

    return parse(
        ast.parse(" ".join(g.replace("||", " or ").replace("&&", " and ").split()), mode="eval").body
    )


def runtime_abis():
    src = read("wasmemit/src/WasmRuntimeHelpers.cj")
    sig = {}

    def types(s):
        codes = {"WASM_I32": "i", "WASM_I64": "l", "WASM_F32": "f", "WASM_F64": "d", "valTy": "v"}
        return "".join(codes[t] for t in re.findall(r"\w+", s))

    for fn, params, res in re.findall(
        r"(?s)private func (emit\w+)\([^{}]+\{\s*let \(idx, f\) = mod.addFunc\(\[([^\]]*)\], \[([^\]]*)\]",
        src,
    ):
        sig[fn] = types(params), types(res)
    abis = {}
    for prop, fn, args in re.findall(
        r"(?s)public prop (fn\w+): UInt32 \{ get\(\) \{[^\n]*\n[^\n]+\n(?:\s*let len:[^\n]+\n)?\s*let v = (emit\w+)\(([^)]*)\)",
        src,
    ):
        if fn not in sig:
            continue
        params, res = sig[fn]
        if "v" in params:
            params = params.replace("v", types(args.split(",")[-1]))
        abis[prop] = params, res
    require(
        'Some(mod.addImportFunc("cj", "print", [WASM_I32, WASM_I32, WASM_I32], []))' in src,
        "print",
    )
    abis["impPrint"] = "iii", ""
    return abis


def execute(idx, code, params, result, helper, element, used, abis):
    """Interpret source builder events as a typed stack machine. br/if edges
    target empty stacks here. A back edge rejoins with the same local types."""
    code = re.sub("//.*", "", code)

    def select(m):
        return m[3] if params[int(m[1]) - 1] == {"I32": "i", "F32": "f"}[m[2]] else ""

    code = re.sub(
        r"if \(wasmValType\(body.ReadValue\(body.Operand\(eid, (\d)u32\)\).typeId\) == WASM_(\w+)\) \{ (.*?) \}",
        select,
        code,
    )
    code = re.sub(
        r"if \(argCount >= 1\) \{ (.*?) \} else \{ (.*?) \}", lambda m: m[1] if params else m[2], code
    )
    code = re.sub(
        r"if \(resId != ARENA_INVALID_ID && !isVoidType\(resTy\)\) \{ (.*?) \}",
        lambda m: m[1] if used else "",
        code,
    )
    if idx == 1:
        code = re.sub(r"if \(!isVoidType\(resTy\)\) \{([^{}]*)\}",
                      lambda m: m[1] if used else "", code)
        if not used:
            params = ""
    require("if (" not in code, "unknown guard")
    alias = {k: int(i) for k, i in re.findall(r"let (\w+) = body.Operand\(eid, (\d)u32", code)}
    local = {
        k: "i" if t == "I32" else "l"
        for k, t in re.findall(r"let (\w+) = f.addLocal\(WASM_(\w+)\)", code)
    }
    stack = ""
    calls = []
    events = []
    reads = []
    assigned = set()
    written = depth = 0
    ops = {
        "AC": ("i", "l"),
        "AD": ("i", "l"),
        "BB": ("f", "d"),
        "45": ("i", "i"),
        "50": ("l", "i"),
        "5A": ("ll", "i"),
        "4F": ("ii", "i"),
        "6A": ("ii", "i"),
        "6C": ("ii", "i"),
        "7C": ("ll", "l"),
        "A7": ("l", "i"),
    }
    history = [(0, stack, depth)]
    for raw in re.split(r"[;\n]", code):
        line = raw.strip()
        if not line or line.startswith(("let ", "return", "}")):
            continue
        event = re.fullmatch(r"(?:f\.)?(\w+)\((.*)\)", line)
        require(event is not None, line)
        op, arg = event.groups()
        pop = push = ""
        if op == "emitVal":
            pos = (
                int(re.fullmatch(r"body.Operand\(eid, (\d+)u32\)", arg)[1])
                if arg.startswith("body.")
                else alias[arg]
            )
            reads.append(pos)
            push = params[pos - 1]
        elif op == "setRes":
            written += 1
            if used:
                pop = result
        elif op in ("localSet", "localGet"):
            if op == "localSet":
                pop = local[arg]
                assigned.add(arg)
            else:
                require(arg in assigned, arg)
                push = local[arg]
        elif op == "call":
            calls.append(arg[3:])
            pop, push = abis[arg[3:]]
        elif op == "op":
            pop, push = ops[arg[2:4]]
        elif op.endswith("Const"):
            push = "i" if op == "i32Const" else "l"
        elif op == "emitStoreScalar":
            pop = "i" + element
        elif op == "emitLoadScalar":
            pop, push = "i", element
        elif op in ("i32Load8U", "i32Load", "i64Load"):
            pop, push = "i", "l" if op == "i64Load" else "i"
        elif op in ("i32Store", "i64Store"):
            pop = "il" if op == "i64Store" else "ii"
        elif op in ("block", "loop", "ifOp"):
            depth += 1
            if op == "ifOp":
                pop = "i"
        elif op == "end":
            depth -= 1
        elif op in ("brIf", "br"):
            require(int(arg[0]) < depth, "bad branch depth")
            if op == "brIf":
                pop = "i"
        else:
            raise ValueError(line)
        require(stack.endswith(pop), (idx, stack, line, pop))
        stack = stack[: len(stack) - len(pop)] + push
        if op in ("block", "loop", "br", "brIf", "ifOp", "end"):
            require(not stack, line)
        events.append(line)
        history.append((len(events), stack, depth))
    require(
        " ".join(calls) == helper and set(reads) == set(range(1, len(params) + 1)),
        (idx, calls, helper, reads, params),
    )
    # Operand order matters when types coincide, e.g. string concatenation.
    order = {35: [1, 2, 1, 3, 1, 4], 36: [2, 2, 3, 1, 1, 1, 2], 40: [1, 1, 2], 42: [1, 1, 2, 3]}
    require(reads == order.get(idx, list(range(1, len(params) + 1))), (idx, reads))
    require(written == int(used) and not stack and depth == 0, (idx, stack, written))
    if idx in (3, 4, 5):
        fd = "f.i32Const(2)" if idx == 4 else "f.i32Const(1)"
        require(
            all(events[i - 1] == fd for i, e in enumerate(events) if e.startswith("f.call")), events
        )
    if idx in (6, 7, 13, 14, 15, 16, 29, 30) and params[-1] == "i":
        require(("f.op(0xADu8)" if idx in (15, 16, 30) else "f.op(0xACu8)") in events, idx)
    if idx in (4, 5):
        newline = events.index("f.i32Const(Int32(rt.dataNewline))")
        require(events[newline + 1] == "f.i32Const(1)", "newline length")
    if idx in (27, 39, 41):
        require(
            "f.op(0x5Au8)" in events
            and events.index("f.op(0x5Au8)") < events.index("f.call(rt.fnPanicOob)"),
            idx,
        )
    if idx == 11:
        require("f.i64Const(32)" in events, idx)
    if idx == 23:
        require("f.op(0x45u8)" in events, idx)
    bfs(history[0], lambda s: history[s[0] + 1 : s[0] + 2], lambda s: s[2] >= 0)
    return events


def memory_checks(parts):
    for k in [27, 35, 36, 37, 38, 39, 40, 41, 42]:
        offsets = list(map(int, re.findall(r"offset: (\d+)u32", parts[k])))
        require(
            offsets
            == {
                27: [8, 0, 4],
                35: [0, 8, 16],
                36: [0, 8, 16],
                37: [16],
                38: [16],
                39: [16, 0, 8],
                40: [0, 8],
                41: [16, 0, 8],
                42: [0, 8],
            }[k],
            (k, offsets),
        )
    i, n = z.BitVecs("index length", 64)
    valid = z.And(i >= 0, i < n)
    prove("unsigned bounds reject negative and end", z.UGE(i, n) == z.Not(valid), n >= 0)
    reject("signed bounds test", z.And(i == -1, n == 1, i < n, z.UGE(i, n)), index=i)
    raw, start, j, size, length = z.Ints("raw start idx stride len")
    for stride in (1, 2, 4, 8):
        addr = raw + 8 + ((start + j) % (2**32)) * stride
        prove(
            "view address width " + str(stride),
            z.And(addr == raw + 8 + (start + j) * stride, addr + stride <= 2**32),
            raw >= 0,
            start >= 0,
            j >= 0,
            j < length,
            raw + 8 + (start + length) * stride <= 2**32,
        )
    require("f.op(0x4Fu8)" in parts[36] and "f.op(0xADu8)" in parts[24], "unsigned lengths")
    length32 = z.BitVec("len32", 32)
    count = z.ZeroExt(32, length32)
    base = z.BitVecVal(65536, 64)
    fits = z.ULE(base + count + 8, 2**32 - 1)
    binary = read("wasmemit/src/WasmBinary.cj")
    pages = int(re.search(r"maxPages: UInt32 = (\d+)u32", binary)[1])
    require("memSec.u32(maxPages)" in binary and ".maxPages =" not in source["externals"], "memory cap")
    prove(
        "default memory excludes sign bit",
        z.And(length32 >= 0, count == z.SignExt(32, length32)),
        z.ULE(count + 8, pages * 65536),
    )
    prove("unsigned fill stop", z.UGE(z.Extract(31, 0, i), length32) == z.UGE(i, count),
          z.ULE(i, count))
    prove("String.size is unsigned", count >= 0)
    bad = z.And(length32 == 2**31, fits, z.UGT(length32, 0), length32 <= 0)
    reject("signed byte array fill exits at i=0", bad, length=count, heapEnd=base + count + 8)
    reject("String.size sign extension", z.And(bad, z.SignExt(32, length32) != count),
           length=count, reported=z.BV2Int(z.SignExt(32, length32), is_signed=True))
    prove(
        "strided fill loop advances",
        z.And(j + 1 <= length, 8 + (j + 1) * size <= 8 + length * size),
        j >= 0,
        j < length,
        one(size, [1, 2, 4, 8]),
    )
    reject(
        "remove raw header",
        z.And(raw == 16, start == 0, j == 1, raw + start + j != raw + 8 + start + j),
        base=raw,
    )


def externals():
    pre, fallback = body["externals"].split('errors.add("unsupported external call: " + fname)')
    specs = contracts()
    parts = []
    guards = []
    name = z.String("name")
    for part in re.split(r"(?m)^        if \((?=[(]*fname)", pre)[1:]:
        g, code = part.split(") {", 1)
        guards.append(parse_guard(g, name))
        parts.append(code)
    require(len(parts) == 43 and {r[0] for r in specs} == set(range(43)), "all external arms")
    require(
        set(re.findall(r'fname == "([^"]+)"', pre)) <= {s[1] for s in specs}, "unmodeled exact name"
    )
    abis = runtime_abis()
    route = z.IntVal(-1)
    for i in reversed(range(len(parts))):
        route = z.If(guards[i], i, route)
    require(
        set(re.findall(r'fname.startsWith\("([^"]+)"', pre))
        == {"_CGP", "_CGV", "_CNat"} | {"_CNatX" + c for c in "lisaqmrdfbc"},
        "prefix coverage",
    )
    paths = 0
    for idx, n, params, ret, helper in specs:
        got = z.simplify(z.substitute(route, (name, z.StringVal(n))))
        prove(n, got == idx)
        for elem in "ilfd" if "g" in params + ret else "i":
            for used in [True, False] if ret == "-" or idx == 1 else [True]:
                execute(
                    idx,
                    parts[idx],
                    params.replace("g", elem),
                    ret.replace("-", "i").replace("g", elem),
                    helper,
                    elem,
                    used,
                    abis,
                )
                paths += 1
    require("emitDefaultConst(f, wasmValType(resTy)); setRes()" in fallback, "typed default")
    defaults = source["externals"].split("private func emitDefaultConst(")[1].split("\n    }")[0]
    require(
        re.findall(r"f\.(\w+)Const", defaults) == ["i64", "f32", "f64", "i32"], "fallback result type"
    )
    # Prove first-match priority even on overlapping patterns. Prefix and
    # contains atoms may be arbitrarily correlated; this is a stronger domain.
    flags = [z.Bool(f"guard_{i}") for i in range(len(parts))]
    pc = z.IntVal(-1)
    for i, hit in enumerate(flags):
        pc = z.If(z.And(pc == -1, hit), i, pc)
    expected = z.IntVal(-1)
    for i in reversed(range(len(parts))):
        expected = z.If(flags[i], i, expected)
    prove("external first hit", pc == expected)
    prove("unsupported external", route == -1, name == "unknown")
    isid, void, local = z.Bools("validID void local")
    need = z.And(isid, z.Not(void))
    stored = z.And(need, local)
    dropped = z.And(need, z.Not(local))
    consumed = z.If(stored, 1, 0) + z.If(dropped, 1, 0)
    prove("unsupported dummy consumed", z.If(need, 1, 0) == consumed)
    prove("valid result consumed once", consumed == 1, need)
    prove("void constructor leaves no result", consumed == 0, route == 1, void)
    prove("unrelated error name falls through", route == -1, name == "_CNat10ErrorMeter6<init>Hv")
    reject("unconditional constructor push", z.And(route == 1, void, consumed != 1), name=name)
    reject(
        "omit unsupported fallback",
        z.And(name == "unmatched", route == -1, need, consumed > 0),
        name=name,
    )
    reject(
        "route stderr to stdout",
        z.And(name == "_CNat8eprintlnHRNat6StringE", route == 4, z.If(route == 4, 2, 1) != 1),
        name=name,
    )
    memory_checks(parts)
    print(
        len(parts),
        "ordered external guards,",
        len(specs),
        "name/arity contracts,",
        paths,
        "typed traces",
    )


def numeric_bindings():
    """Read the carrier/bounds helpers instead of trusting the Python type list alone."""
    src = source["casts"]

    def section(fn):
        return src.split("private func " + fn + "(")[1].split("\n    }")[0]

    def cases(fn):
        block = section(fn)
        return {
            t: val.strip()
            for pats, val in re.findall(
                r"case ((?:TypeKind\.TYPE_\w+\s*(?:\|\s*)?)+)=> ([^\n]+)", block
            )
            for t in re.findall(r"TypeKind.TYPE_(\w+)", pats)
        }

    widths = cases("intBitWidth")
    bounds_cases = cases("intBoundsI64")
    signed = cases("isSignedInt")
    floats = cases("isFloat")
    carriers = cases("wasmValType")
    require(
        set(widths) == set(INTS) == set(bounds_cases) and set(floats) == set(FPS), "type partitions"
    )
    for t in [*INTS, *FPS, "BOOLEAN", "RUNE"]:
        require(carriers.get(t, "WASM_I32") == "WASM_" + carrier(t).upper(), t)
        if t in INTS:
            w, sg = INTS[t]
            require(int(widths[t]) == w and (signed.get(t) == "true") == sg, t)
            pair = (
                bounds_cases[t]
                .split("//")[0]
                .strip()
                .replace("Int64.Min", str(-(2**63)))
                .replace("Int64.Max", str(2**63 - 1))
            )
            low, high = ast.literal_eval(pair)
            require((low, high % (2**64)) == bounds(w, sg), t)
    require(
        pairs(r"case (\d) => OverflowStrategy\.(\w+)", section("overflowStrategyOf"))
        == {"1": "CHECKED", "2": "WRAPPING", "3": "THROWING", "4": "SATURATING"},
        "strategy numbers",
    )
    require(
        re.findall(r"0x(\w+)u8", section("emitNarrowInt32")) == ["74", "75", "71", "74", "75", "71"],
        "narrowing opcodes",
    )
    # Compare raw Wasm trunc's partial domain against the guard on the rounded
    # value. For binary64 the nearest value *below* -2^63 is already out of range.
    fp = z.Float64()
    v = z.FP("raw", fp)
    q = z.fpRoundToIntegral(z.RTZ(), v)
    for w, sg in product((8, 16, 32, 64), (True, False)):
        low, high = bounds(w, sg)
        outside = z.Or(z.fpIsNaN(v), z.fpLT(q, z.FPVal(low, fp)), z.fpGEQ(q, z.FPVal(high + 1, fp)))
        raw_low = z.fpGEQ(v, z.FPVal(low, fp)) if w == 64 and sg else z.fpGT(v, z.FPVal(low - 1, fp))
        raw_safe = z.And(raw_low, z.fpLT(v, z.FPVal(high + 1, fp)))
        prove("raw open interval " + str((w, sg)), z.Not(outside) == raw_safe)
    # No-overflow metadata is a trust boundary. If true in the mathematical
    # sense it cannot affect the in-range result.
    n, low, high = z.Ints("n lo hi")
    prove(
        "clamp identity in range", z.If(n < low, low, z.If(n > high, high, n)) == n, n >= low, n <= high
    )
