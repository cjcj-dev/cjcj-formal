"""Injectivity by finite codebooks, algebraic framing and symbolic octets."""

import re
from z3 import (
    And,
    BitVec,
    BitVecVal,
    BitVecs,
    Bools,
    Concat,
    If,
    Implies,
    Ints,
    Not,
    Or,
    UGE,
    ULE,
    ULT,
    ZeroExt,
)
from core import check, finding, one, path_for, pick, source, unit, within

u = unit("mangle", "MangleUtils")
base = unit("mangle", "BaseMangler")
ast = unit("mangle", "ASTMangler")
std = unit("mangle", "StdPkg")
defs = {
    k: v
    for f in ["MangleUtils", "ASTMangler"]
    for k, v in re.findall(r'let (MANGLE_\w+): String = "([^"]*)"', source(path_for("mangle", f)))
}


def code(s):
    return int.from_bytes(b"\x01" + s.encode(), "big")


def pairs(b):
    return dict(re.findall(r'case "([^"]+)" => "([^"]*)"', b))


def injective(body, key, goal, entries, mutant=None, change="alias first code to second"):
    x, y = Ints("index other")
    codes = list(entries)
    altered = mutant if mutant is not None else [codes[1], *codes[1:]]

    def output(t, m):
        return pick(t, dict(enumerate(map(code, altered if m else codes))))

    check(
        body,
        "mangle_" + key,
        goal,
        change,
        And(x >= 0, x < y, y < len(codes)),
        lambda m: output(x, m) != output(y, m),
    )


def codebooks():
    enc = std("StdPackageMangle", "pkgName.size < 5")
    dec = unit("mangle", "DemangleUtils")("MANGLE_STDPKG_MAP")
    forward = pairs(enc)
    reverse = pairs(dec)
    i, j = Ints("i j")
    wire = [code(v) for v in forward.values()]
    dictionary = {code(k): list(forward).index(v) for k, v in reverse.items()}
    check(
        enc,
        "mangle_std_roundtrip",
        "all standard package aliases decode to original names",
        "reverse short-code lookup",
        within(i, 0, len(wire) - 1),
        lambda m: pick(pick(i, dict(enumerate(wire[::-1] if m else wire))), dictionary) == i,
    )
    fast = std(
        "IsStdPackageMangleCodeBytes",
        "second < b'a' || second > b'y'",
        "second != b'p' && second != b'r'",
        "second <= b's'",
    )
    alphabet = lambda ch: ord(ch)

    def recognize(m):
        return And(
            within(j, 97, 121), Or(i == 97, And(i == 98, j != 112, Or(m, j != 114)), And(i == 99, j <= 115))
        )

    check(
        fast,
        "mangle_std_language",
        "byte recognizer equals standard package image on all byte pairs",
        "fill reserved br gap",
        And(within(i, 0, 255), within(j, 0, 255)),
        lambda m: recognize(m) == one(65536 + 256 * i + j, wire),
    )
    op = u("OperatorTypeMangle")
    injective(op, "operators", "operator spellings have distinct wire codes", pairs(op).values())
    fast = u("IsOperatorMangleCodeBytes")
    rules = [
        (ord(k), list(map(alphabet, re.findall(r"second == b'(.)'", v))))
        for k, v in re.findall(r"first == b'(.)'\) \{\s*return (.*)", fast)
    ]
    check(
        fast,
        "mangle_operator_language",
        "byte recognizer accepts exactly generated operator codes",
        "remove last dispatch arm",
        And(within(i, 0, 255), within(j, 0, 255)),
        lambda m: (
            Or(*[And(i == a, one(j, bs)) for a, bs in (rules[:-1] if m else rules)])
            == one(65536 + i * 256 + j, list(map(code, pairs(op).values())))
        ),
    )
    prim = u("PrimitiveTypeMangle")
    typed = dict(re.findall(r'case TypeKind.TYPE_(\w+) => "(\w+)"', prim))
    injective(prim, "primitives", "semantic primitive kinds have distinct codes", typed.values())
    builtin = ast("MangleBuiltinTypeImpl")
    canonical = {k.upper().replace("BOOL", "BOOLEAN"): v for k, v in pairs(builtin).items()}
    expected = [canonical[k.replace("_", "")] for k in typed]
    check(
        builtin,
        "mangle_ast_semantic_agreement",
        "AST and semantic primitive encodings commute",
        "swap rune and unit",
        within(i, 0, len(typed) - 1),
        lambda m: (
            pick(i, dict(enumerate(map(code, typed.values()))))
            == pick(
                i,
                dict(
                    enumerate(
                        map(code, [expected[0], expected[2], expected[1], *expected[3:]] if m else expected)
                    )
                ),
            )
        ),
    )
    kind = ast("MangleDeclAstKind")
    injective(
        kind,
        "declaration_tags",
        "ordinary declaration tags separate same-spelling declarations",
        re.findall(r'case ASTKind.\w+ => "(.)"', kind),
    )


def lengths():
    name = u("MangleName", 'return "${str.size}${str}"')
    f = unit("mangle", "Compression")(
        "ForwardName",
        "idx + numberLen < mangled.size",
        "IsDigit(mangled[idx + numberLen])",
        "return idx + numberLen + number",
    )
    i, n, k, total = Ints("offset bytes digits total")
    check(
        f,
        "mangle_forward_bounds",
        "complete positive decimal frame ends within remaining buffer",
        "advance past payload by one",
        And(i >= 0, within(n, 1, 2**31 - 1), within(k, 1, 10), total <= 2**63 - 1, i + k + n <= total),
        lambda m: within(i + k + n + int(m), i + 1, total),
    )
    finding(
        "forward_name",
        And(i == 0, k == 1, n == 9, total == 2, i + k + n > total),
        length=total,
        cursor=i + k + n,
    )
    # Across the 9/10 transition, a non-digit first payload byte disambiguates digit count.
    x, y = Ints("length1 length2")
    a, b = Ints("initial1 initial2")

    def prefix(l, h, m):
        return (
            If(l < 10, (48 + l) * 256 + h, (48 + l / 10) * 256 + 48 + l % 10)
            if not m
            else (48 + l % 10) * 256 + h
        )

    check(
        name,
        "mangle_decimal_boundary",
        "one- and two-digit lengths separate names with nondigit initials",
        "truncate length to units",
        And(1 <= x, x < y, y <= 99, within(a, 65, 122), within(b, 65, 122)),
        lambda m: prefix(x, a, m) != prefix(y, b, m),
    )
    d = u(
        "DecimalToManglingNumber",
        "var num = parsed - 1",
        "num % base62Chars.size",
        "num /= base62Chars.size",
        "base62 +=",
        "return base62 + MANGLE_WILDCARD_PREFIX",
    )
    radix = re.search('base62Chars = "(.*?)"', d)[1]
    dem = unit("mangle", "Demangler")(
        "DemangleManglingNumber", "value += i * power", "return value + 1", "power *= BASE62_CHARS_SIZE"
    )
    digits = re.search('BASE62_CHARS: String = "(.*?)"', source(path_for("mangle", "Demangler")))[1]
    R = len(radix)
    check(
        d,
        "mangle_radix_alphabet",
        "every generated digit is inverted by demangler lookup",
        "transpose uppercase and lowercase blocks",
        within(i, 0, R - 1),
        lambda m: (
            pick(i, {idx: digits.index(c) for idx, c in enumerate(radix.swapcase() if m else radix)}) == i
        ),
    )
    check(
        d,
        "mangle_radix_induction",
        "least-significant-first division step reconstructs positive input and decreases",
        "divide by 61",
        within(n, 1, 2**63 - 1),
        lambda m: And((n - 1) / (R - int(m)) < n, 1 + (n - 1) % R + R * ((n - 1) / (R - int(m))) == n),
    )
    dem.require("i > (Int64.Max - 1 - value) / power")
    # Specialize the inductive guard at every reachable power, avoiding nonlinear arithmetic.
    M = 2**63 - 1
    powers = [R**j for j in range(12) if R**j <= M]
    check(
        dem,
        "mangle_demangle_overflow",
        "all reachable place-value guards leave room for final bias",
        "forget final plus one",
        And(within(i, 0, R - 1), within(n, 0, M - 1), within(k, 0, len(powers) - 1)),
        lambda m: And(
            *[
                Implies(And(k == j, i <= (M - 1 + int(m) - n) / v), n + i * v + 1 <= M)
                for j, v in enumerate(powers)
            ]
        ),
    )
    g = base(
        "MangleGenericType",
        "reverseIndex: Int64 = genericsTypeStack.size - 1",
        "index = reverseIndex",
        "reverseIndex--",
        'DecimalToManglingNumber("${index}")',
        line=773,
    )
    hits = Bools("outer middle inner")
    check(
        g,
        "mangle_shadow",
        "generic reference uses nearest of three matching binders",
        "search from outer scope",
        Or(*hits),
        lambda m: (
            pick(If(m, 0, 1), {0: If(hits[0], 0, If(hits[1], 1, 2)), 1: If(hits[2], 2, If(hits[1], 1, 0))})
            == If(Not(Or(hits[1], hits[2])), 0, If(hits[2], 2, 1))
        ),
    )


def signatures():
    # Byte strings with explicit empty suffix. All actual bytes are nonzero.
    pkg = base(
        "MangleFullPackageName",
        "orgName = packageName[0..pos + 1]",
        "newPkgName = packageName[pos + 2..]",
        "return MangleName(orgName + newPkgName)",
        line=496,
    )
    inputs = [(org, name) for org in ["a", "b", "ab"] for name in ["a", "b", "ba"]]
    injective(
        pkg,
        "org_package",
        "organization separator disambiguates two component boundaries",
        [a + ":" + b for a, b in inputs],
        [a + b for a, b in inputs],
        "drop organization separator",
    )
    modes = base("MangleTypeMode")
    receiver = base("MangleReceiverMode")
    slot = re.findall(r'case ASTMode.\w+ => "(.*?)"', modes)
    recv = re.findall(r'case ASTMode.\w+ => "(.*?)"', receiver)
    injective(
        receiver,
        "mode_product",
        "receiver and slot modes remain independently recoverable",
        [a + b for a in recv for b in slot],
        [a + b for a in slot for b in slot],
        "use slot tags for receiver",
    )
    fn = base(
        "MangleFuncType",
        "funcTy.IsCFunc()",
        "mangled.append(retTy)",
        "funcTy.paramTys.size",
        "mangled.append(MANGLE_SUFFIX)",
    )
    prefixes = [defs[k] for k in re.findall(r"\{ (MANGLE_\w+_PREFIX) \}", fn)]
    primitive = list(pairs(ast("MangleBuiltinTypeImpl")).values())[:4]

    # Symbolic signatures: one of two ABIs, one primitive return and 0..2 one-byte parameters.
    def signature(id):
        return [BitVec(id + k, 8) for k in ["abi", "ret", "a", "b"]]

    left, right = signature("l"), signature("r")

    def domain(s):
        abi, ret, a, b = s
        letters = list(map(ord, primitive))
        return And(
            one(abi, list(map(lambda p: ord(p[-1]), prefixes))),
            one(ret, letters),
            one(a, [0] + letters),
            one(b, [0] + letters),
            Implies(a == 0, b == 0),
        )

    def stream(s, drop):
        abi, ret, a, b = s
        end = ord(defs["MANGLE_SUFFIX"])
        if drop == "abi":
            abi = BitVecVal(0, 8)
        if drop == "ret":
            ret = BitVecVal(0, 8)
        if drop == "arity":
            b = BitVecVal(0, 8)
        if drop == "order":
            a, b = If(ULT(a, b), a, b), If(ULT(a, b), b, a)
        return Concat(
            abi,
            ret,
            If(a == 0, end, a),
            If(a == 0, BitVecVal(0, 8), If(b == 0, end, b)),
            If(b == 0, BitVecVal(0, 8), BitVecVal(end, 8)),
        )

    for index, key, goal in [
        (0, "abi", "calling conventions"),
        (1, "ret", "return types"),
        (3, "arity", "one versus two parameters"),
        (2, "order", "ordered parameter types"),
    ]:
        check(
            fn,
            "mangle_signature_" + key,
            "primitive signatures distinguish " + goal,
            "erase " + key + " information",
            And(
                domain(left),
                domain(right),
                left[index] != right[index],
                *([left[3] != 0, right[3] != 0] if key == "order" else []),
            ),
            lambda m: stream(left, key if m else "") != stream(right, key if m else ""),
        )
    common = ast(
        "MangleDeclCommon",
        "mangled.append(MangleFullPackageName(decl))",
        "mangled.append(MangleName(if (useInternalIdent)",
        "MangleGenericArguments(decl)",
        "mangled.append(MangleDeclAstKind(decl.astKind))",
    )
    ast("MangleFullPackageName", "MangleName(fullPackageName)")
    gen = ast(
        "MangleGenericArguments",
        "for (arg in args) { mangled.append(MangleName(arg)) }",
        "mangled.append(MANGLE_GT_PREFIX)",
    )

    def frame(x):
        return str(len(x)) + x

    combos = [(p, n, g) for p in ("a", "ab") for n in ("bc", "c") for g in ("", "T", "U")]

    def encode(p, n, g, mutation):
        arg = (
            defs["MANGLE_LT_PREFIX"] + frame(g) + defs["MANGLE_GT_PREFIX"]
            if g and mutation != "generic"
            else ""
        )
        return (p + n if mutation == "frame" else frame(p) + frame(n)) + arg + "F"

    for body, key in [(common, "frame"), (gen, "generic")]:
        injective(
            body,
            "decl_" + key,
            "package, name boundary and optional type parameter distinguish 12 declarations",
            [encode(*v, None) for v in combos],
            [encode(*v, key) for v in combos],
            "erase " + key + " field",
        )
    # Joint injectivity, with variable field lengths, variable generic and parameter
    # arity, and arbitrary lowercase initials. Framing uses actual AST punctuation.
    others = ast(
        "MangleOthers",
        "MangleFuncParameters(body.paramLists[0].params)",
        "mangled.append(MANGLE_DIDOLLAR_PREFIX)",
        "mangled.append(MangleAstType(ty))",
    )
    tag = pairs(ast("MangleBuiltinTypeImpl"))

    def args(id):
        return [BitVec(id + k, 8) for k in ("p", "ps", "n", "ns", "g", "a", "b", "r")]

    def allowed(v):
        p, ps, n, ns, g, a, b, r = v
        ordinary = lambda c: And(UGE(c, 97), ULE(c, 122))
        atomic = lambda c: one(c, [ord(tag[k]) for k in ("Bool", "Rune", "Int32", "Unit")])
        return And(
            ordinary(p),
            ordinary(n),
            *[Or(x == 0, ordinary(x)) for x in (ps, ns, g)],
            Or(a == 0, atomic(a)),
            Or(b == 0, atomic(b)),
            Implies(a == 0, b == 0),
            atomic(r),
        )

    def joint(v, m):
        p, ps, n, ns, g, a, b, r = v
        zero = BitVecVal(0, 8)

        def character(c):
            return BitVecVal(ord(c), 8)

        def pair(initial, tail):
            return If(tail == 0, character("1"), character("2")), initial, tail

        def literal(name):
            return [character(c) for c in defs[name]]

        gen = [*literal("MANGLE_LT_PREFIX"), character("1"), g, *literal("MANGLE_GT_PREFIX")]
        values = [
            *pair(p, ps),
            *pair(n, ns),
            *[If(g == 0, zero, k) for k in gen],
            character("F"),
            a,
            b,
            *literal("MANGLE_DIDOLLAR_PREFIX"),
            r,
        ]
        # Compact absent bytes to model concatenation, right-pad only for fixed BV width.
        acc = BitVecVal(0, 8 * len(values))
        for idx, value in enumerate(values):
            if m and idx in (0, 3):
                continue
            acc = If(value == 0, acc, (acc << 8) | ZeroExt(acc.size() - 8, value))
        return acc

    first, second = args("l"), args("r")
    check(
        others,
        "mangle_joint_signature",
        "variable package and name, optional generic, ordered primitive params and result form an injective AST signature",
        "drop package and name length fields",
        And(allowed(first), allowed(second), Or(*[x != y for x, y in zip(first, second)])),
        lambda m: joint(first, m) != joint(second, m),
    )
    nested = ast(
        "MangleFuncTypeAnnotation",
        "mangledName.append(MangleAstType(ret))",
        "for (param in typeAnnotation.paramTypes)",
        "mangledName.append(MangleAstType(param))",
    )
    ast("MangleFuncParameters", "mangled.append(MangleAstType(ty))")
    if "paramTypes.size" in nested or "MANGLE_SUFFIX" in nested:
        raise ValueError("review function framing")
    rt, pa, pb = BitVecs("result first second", 8)
    prefix = BitVecVal(ord(defs["MANGLE_AST_FUNC_PREFIX"]), 8)

    def function(ret, *params):
        return Concat(prefix, ret, *params)

    firstArg, extraArg = BitVecs("inner outer", 8)
    oneParam = function(rt, firstArg)
    twoParams = function(rt, pa, pb)
    finding(
        "nested_function_arity",
        And(
            rt == ord(tag["Unit"]),
            pa == ord(tag["Int32"]),
            pb == ord(tag["Bool"]),
            Concat(oneParam, extraArg) == twoParams,
        ),
        returnCode=rt,
        first=firstArg,
        second=extraArg,
        word=twoParams,
    )


def prove():
    codebooks()
    lengths()
    signatures()
