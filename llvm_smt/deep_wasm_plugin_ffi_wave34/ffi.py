"""Contracts on descriptor constructors and on their consumers."""

from engine import *
from driver import ADAPTER, host_map

FF = "sema/src/NativeFFI/"
REC = FF + "WasmJS/WasmJsExportRecord"
SURF = FF + "WasmJS/InteropSurface"
ARK = FF + "ArkTS/Utils/TypeMapper"
ARGS = FF + "ArkTS/Utils/FunctionSource"
OB = FF + "ObjC/ObjCParamMapper"
JAVA = FF + "JavaAfterTypeCheckUtils"


def native():
    b = body(JAVA, "Utils.GetJavaTypeSignature", 123)
    primitives = dict(re.findall(r'case TypeKind.TYPE_(\w+) => jsig = "([A-Z])"', b))
    wanted = dict(zip("UNIT BOOLEAN INT8 UINT16 INT16 INT32 INT64 FLOAT32 FLOAT64".split(), "VZBCSIJFD"))
    table(
        b,
        "jni_primitive",
        "JNI primitive descriptors are injective with correct signed and char lanes",
        primitives,
        wanted,
        True,
    )
    b.need(
        'jsig = "("',
        "for (paramTy in funcTy.paramTys)",
        "jsig += GetParamJavaSignature(paramTy",
        'jsig += ")" + GetParamJavaSignature(funcTy.retTy',
    )
    # Base case and free-monoid step on primitive descriptor strings:
    # a single appended code cannot contain the closing delimiter.
    i, n = Ints("argument count")
    codes = [ord(primitives[k]) for k in list(wanted)[1:]]
    stop = ord(grab(b, r'jsig \+= "(.)" \+ GetParamJavaSignature'))
    prove(
        b,
        "jni_method_delimiters",
        "primitive parameter cannot close a method or denote void",
        "emit void for first primitive",
        lambda m: Or(
            lookup(i, [ord("V")] + codes[1:] if m else codes) == stop,
            lookup(i, [ord("V")] + codes[1:] if m else codes) == ord("V"),
        ),
        i >= 0,
        i < len(codes),
    )
    # Compare two variable length JNI descriptors directly. Padding byte
    # zero is outside the descriptor alphabet and distinguishes lengths.
    left, right = BitVecs("left right", 3)
    ls = [BitVec(f"l{j}", 3) for j in range(3)]
    rs = [BitVec(f"r{j}", 3) for j in range(3)]

    def wire(size, args):
        chars = [BitVecVal(ord("("), 8)]
        for j, arg in enumerate(args):
            encoded = lookup(arg, [BitVecVal(v, 8) for v in codes], BitVecVal(0, 8))
            chars.append(If(ULT(j, size), encoded, If(size == j, BitVecVal(stop, 8), 0)))
        chars.append(If(size == 3, BitVecVal(stop, 8), 0))
        return Concat(*chars)

    def clash(m):
        # Mutant erases the final emitted parameter of a three-argument method.
        def encode(size, args):
            return wire(If(size == 3, BitVecVal(2, 3), size) if m else size, args)

        distinct = Or(left != right, *[And(ULT(j, left), ls[j] != rs[j]) for j in range(3)])
        return And(distinct, encode(left, ls) == encode(right, rs))

    prove(
        b,
        "jni_parameter_injection",
        "distinct 0..3 primitive parameter vectors have distinct method prefixes",
        "skip third parameter",
        clash,
        ULE(left, 3),
        ULE(right, 3),
    )
    b = body(FF + "Java/JavaMemberSignature", "FromConstructor")
    loop, marker = grab(b, r"for \(paramTy in paramTys\) \{ (.*?) \} if \(withMarker\) \{ (.*?) \}")
    b.need('signature = signature + ")V"', '"<init>"')
    marked = Bool("marker")
    prove(
        b,
        "jni_constructor",
        "constructor appends exactly one optional object after ordinary parameters",
        "always append marker",
        lambda m: (
            n * loop.count("GetJavaTypeSignature(") + If(Or(marked, m), marker.count('"L"'), 0)
            != If(marked, n + 1, n)
        ),
        n >= 0,
    )
    b = body(FF + "Java/JavaClassSignature", "GetJniClassName")
    pkg, outer = grab(b, r'JoinVector\(packageParts, "(.)"\).*?JoinVector\(outerTypes, "(.)"\)')
    prove(
        b,
        "jni_class_boundaries",
        "package and nesting boundaries decode distinctly on delimiter-free components",
        "use package separator inside class",
        lambda m: If(If(marked, ord(pkg), ord(pkg if m else outer)) == ord("/"), 1, 0) != If(marked, 1, 0),
    )
    b = body(FF + "Utils", "GetParamTys")
    b.need("for (param in params.params)", "if (let Some(ty) <- param.GetTy())")
    additions = b.count("paramTys.add(ty)")
    prove(
        b,
        "jni_typed_arity",
        "fully typed parameter list preserves count including zero",
        "skip first typed parameter",
        lambda m: (If(n > 0, n - 1, 0) if m else n) * additions != n,
        n >= 0,
    )
    b = body(FF + "ObjC/TypeMapper", "Cj2ObjCForObjC")
    literals = dict(re.findall(r'let (\w+): String = "([^"]*)"', source(path(FF + "ObjC/TypeMapper"))))
    actual = {
        k: literals[t]
        for k, t in re.findall(
            r"case TypeKind.TYPE_(\w+)(?: \| TypeKind.TYPE_\w+)? => return MappedCType\((\w+)\)", b
        )
    }
    spec = {k.upper() + str(w): k + str(w) + "_t" for k in ["int", "uint"] for w in [8, 16, 32, 64]}
    spec.update(
        UNIT="void",
        INT_NATIVE="ssize_t",
        UINT_NATIVE="size_t",
        FLOAT32="float",
        FLOAT64="double",
        BOOLEAN="BOOL",
        CSTRING="char*",
    )
    table(
        b,
        "objc_scalar",
        "concrete ObjC scalar spellings preserve width and signedness without collisions",
        actual,
        spec,
        True,
    )
    b = body(FF + "ObjC/TypeMapper", "BuildFunctionalCType")
    pref1, pref2, s1, s2 = grab(
        b, r'if \(isBlock\) \{ "(\w+)" \} else \{ "(\w+)" \}.*?if \(isBlock\) \{ "(.)" \} else \{ "(.)" \}'
    )
    prove(
        b,
        "objc_typedef",
        "block prefix and callable designator agree for both calling conventions",
        "reverse designator arms",
        lambda m: (
            If(marked, pref1 == "Block", pref2 == "Block")
            != If(Not(marked) if m else marked, s1 == "^", s2 == "^")
        ),
    )
    for name, key, slots in [
        ("ConvertParamsListToArgsList", "registry", 2),
        ("ConvertParamsListToCallableParamsString", "self", 1),
    ]:
        b = body(OB, name)
        hidden, ordinary = b.split("if (!paramLists.isEmpty())")
        b.need("for (cur in paramLists[0].params)", "result.add(")
        prove(
            b,
            "objc_" + key + "_arity",
            "preserve user arity plus " + key + " prefix",
            "omit one hidden slot",
            lambda m: (
                If(marked, hidden.count("result.add(") - int(m), 0) + n * ordinary.count("result.add(")
                != If(marked, n + slots, n)
            ),
            n >= 0,
        )
    b = body(OB, "GenerateArgumentCast")
    mirror, impl, block = Bools("mirror impl block")
    guard(
        b,
        "objc_retain",
        "object mirrors, implementations and blocks require retained bridge",
        r"if \((IsObjCMirror.*?)\) \{ return CAST_TO_VOID_PTR_RETAINED",
        {"IsObjCMirror(actualTy)": mirror, "IsObjCImpl(actualTy)": impl, "IsObjCBlock(actualTy)": block},
        Or(mirror, impl, block),
        ("||", "&&"),
    )
    b = body(ARK, "ArkTSClassifyType")
    unsupported, opt, nested, allow, iface = Bools("bad option nested allow interface")
    guard(
        b,
        "arkts_container",
        "reject unsupported children, disabled nested option and interface array",
        r"if \((inner.kind .*?)\) \{ return ArkTSTypeDesc\(\)",
        {
            "inner.kind == ArkTSTypeKind.UNSUPPORTED": unsupported,
            "optional": opt,
            "inner.kind == ArkTSTypeKind.OPTIONAL": nested,
            "allowNestedOptional": allow,
            "ArkTSTypeDescContainsInterfaceReference(inner)": iface,
        },
        Or(unsupported, If(opt, And(nested, Not(allow)), iface)),
        ("!allowNestedOptional", "allowNestedOptional"),
    )
    b = body(ARK, "ArkTSTypeDescGeneratable")
    guard(
        b,
        "arkts_unary_arity",
        "generatable containers are unary and respect nesting flag",
        r"if \((desc.elements.size .*?)\) \{ return false",
        {
            "desc.elements.size != 1": n != 1,
            "kind == ArkTSTypeKind.OPTIONAL": opt,
            "allowNestedOptional": allow,
            "desc.elements[0].kind == ArkTSTypeKind.OPTIONAL": nested,
        },
        Not(And(n == 1, Or(Not(opt), allow, Not(nested)))),
        ("||", "&&"),
        n >= 0,
    )
    b = body(ARK, "ArkTSTypeDescName")
    branches = grab(b, r'let name = if .*?\{ "(\w+)" \} else \{ "(\w+)" \}')
    table(
        b,
        "arkts_descriptor",
        "one-child array and optional constructors have disjoint type prefixes",
        dict(zip(["OPTIONAL", "ARRAY"], branches)),
        {"OPTIONAL": "Option", "ARRAY": "Array"},
        True,
    )
    b = body(ARGS, "ArgRef")
    guard(
        b,
        "arkts_arg_index",
        "direct binding is selected exactly for valid parameter indices",
        r"if \((.*?)\) \{ let param",
        {
            "index >= 0": i >= 0,
            "index < bindings.params.size": i < n,
            "index <= bindings.params.size": i <= n,
        },
        And(i >= 0, i < n),
        (" < ", " <= "),
        n >= 0,
    )
    b = body(ARGS, "EmitRestCallArray")
    b.need(
        "for (i in 0..fixed.size)",
        "CreateRefExpr(fixed[i])",
        "arktsIntLit(fixed.size.toString()), TokenKind.SUB",
        "let totalLen",
        "TokenKind.ADD",
    )
    r = Int("rest")
    prove(
        b,
        "arkts_rest",
        "tail maps bijectively to rest indices after fixed prefix",
        "subtract one extra fixed argument",
        lambda m: Or(i - n - int(m) < 0, i - n - int(m) >= r, (i - n - int(m)) + n != i),
        n >= 0,
        r >= 0,
        i >= n,
        i < n + r,
    )
    b = body(ARGS, "EmitOptionalCallArray")
    start, step = numbers(
        b, r'optionalStart - (\d+).*?CreateRefExpr\(last\), arktsIntLit\("(\d+)"\), TokenKind.ADD'
    )
    b.need(
        "for (position in optionalStart..types.size)",
        '"isSome"',
        "position.toString()",
        "elseExpr: lastExpr",
    )
    present = Bools("a b c d")

    def length(m):
        last = n - start
        for j, test in enumerate(present):
            last = If(test, n + j, last)
        return last + step - int(m)

    prove(
        b,
        "arkts_optional_tail",
        "four optional positions trim exactly trailing absences, preserving interior holes",
        "forget inclusive final position",
        lambda m: (i < length(m)) != Or(i < n, *[And(test, i <= n + j) for j, test in enumerate(present)]),
        n >= 0,
        i >= 0,
        i < n + 4,
    )


def js():
    def record(k):
        return body(REC, k)

    b = record("WasmJsExportRecord.init")
    (limit,) = numbers(b, r"maximumPages <= (\d+)")
    p, q = Ints("min_pages max_pages")
    prove(
        b,
        "manifest_memory",
        "legal shared memory range fits wasm32 byte address space",
        "allow one more page",
        lambda m: And(p >= 0, p <= q, q <= limit + int(m), q * 65536 > 2**32),
    )
    b = body(REC, "JsOperation.init", 135)
    header, stride, base, mod = numbers(
        b, r"count == \(width - (\d+)\) / (\d+) && \(width - (\d+)\) % (\d+) == 0"
    )
    width, n, i = Ints("width arity index")
    legal = And(width >= 7, n >= 0, n == (width - header) / stride, (width - base) % mod == 0)
    prove(
        b,
        "manifest_exact_width",
        "after binding suffix removal exactly two fields per argument",
        "drop parity check",
        lambda m: (
            And(n == (width - header) / stride, Or(m, (width - base) % mod == 0)) != (width == 7 + 2 * n)
        ),
        width >= 7,
        n >= 0,
    )
    lab, ls, ty, ts = numbers(
        b, r"labels = .*?row\[(\d+) \+ (\d+)\*i\].*?params = .*?row\[(\d+) \+ (\d+)\*i\]"
    )
    prove(
        b,
        "manifest_parameter_pairs",
        "label and type occupy adjacent in-range nonoverlapping slots",
        "use label position for type",
        lambda m: Or(
            lab + ls * i != 7 + 2 * i,
            ty + ts * i - int(m) != lab + ls * i + 1,
            ty + ts * i - int(m) >= width,
        ),
        legal,
        i >= 0,
        i < n,
    )
    b = body(SURF, "appendParameters").need(
        "for (i in 0..params.size)", "fields.add(param.identifier.Val())", "fields.add(params[i])"
    )
    prove(
        b,
        "manifest_producer",
        "serialized pairs satisfy parser width equation",
        "drop type field",
        lambda m: (7 + n * (b.count("fields.add(") - int(m)) - header) / stride != n,
        n >= 0,
    )
    b = record("WasmJsExportRecord.validate")
    hasAsync, hasFuture, unit = Bools("async future unit")
    guard(
        b,
        "manifest_parameter_domain",
        "parameter rejects async, guest future and Unit",
        r'jsRequire\((!param.contains.*?)\, "unsupported parameter',
        {
            'param.contains("Async<")': hasAsync,
            'param.contains("Future<")': hasFuture,
            'param != "Unit"': Not(unit),
        },
        Not(Or(hasAsync, hasFuture, unit)),
        ("&&", "||"),
    )
    guard(
        b,
        "manifest_setter",
        "setter signature has one value and no result",
        r'jsRequire\((f.params.size .*?), "invalid setter"',
        {"f.params.size == 1": n == 1, 'f.result == "Unit"': unit},
        And(unit, n == 1),
        ("&&", "||"),
        n >= 0,
    )
    b.need(
        "var disjoint = p.params.size != f.params.size",
        "if (!overlaps(p.params[i], f.params[i])) { disjoint = true; break }",
        "jsRequire(disjoint",
    )
    overlap = Bools("slot0 slot1 slot2")
    prove(
        b,
        "overload_separation",
        "equal arity three overloads require a separating observable slot",
        "accept if any slot overlaps",
        lambda m: Or(*[v if m else Not(v) for v in overlap]) != Not(And(*overlap)),
    )
    b = record("WasmJsExportRecord.resolveType")
    (depth,) = numbers(b, r"jsRequire\(depth < (\d+)")
    (k,) = numbers(b, r"resolveType\(arg, depth: depth\+(\d+)")
    prove(
        b,
        "manifest_recursion",
        "accepted recursive step strictly decreases remaining depth budget",
        "do not increment depth",
        lambda m: depth - (n + k - int(m)) >= depth - n,
        n >= 0,
        n < depth,
    )
    b = body(ADAPTER, "jsCoreSuspends")
    threads, jspi, ss, fn, method, cls = Bools("threads jspi switching function method class")
    guard(
        b,
        "adapter_suspend",
        "ordinary functions and class methods suspend only with threads plus async support",
        r"return (api.features.*) \}",
        {
            'api.features.contains("threads")': threads,
            'api.features.contains("jspi")': jspi,
            'api.features.contains("stack-switching")': ss,
            'f.op == "func"': fn,
            '["method", "static-method"].contains(f.op)': method,
            'api.types.get(f.owner).map({ r => r[0] }) == Some("export-class")': cls,
        },
        And(threads, Or(ss, jspi), Or(fn, And(cls, method))),
        ("||", "&&"),
        Not(And(fn, method)),
    )
    b = body(ADAPTER, "jsAdapterResult")
    guard(
        b,
        "adapter_one_promise",
        "suspension adds a wrapper precisely for non-promise transport",
        r'if \((.*?)\) \{ return "Async',
        {"jsCoreSuspends(api, f)": ss, '["Future", "JSPromise"].contains(jsOuter(result))': hasFuture},
        And(ss, Not(hasFuture)),
        ("!", ""),
    )
    b = body(ADAPTER, "jsHex")
    radix, mod = numbers(b, r"b / (\d+).*?b % (\d+)")
    digits = grab(b, r'digits = "([^"]+)"')
    x = BitVec("byte", 8)
    prove(
        b,
        "adapter_hex",
        "percent encoding recovers all octets with uppercase digits",
        "reduce low-nibble modulus",
        lambda m: UDiv(x, radix) * len(digits) + URem(x, mod - int(m)) != x,
    )
    adapter()


def adapter():
    b = body(ADAPTER, "WasmJsAdapterGenerator.Generate")
    b.need(
        "Array<String>(f.params.size, { i => api.resolveType(f.params[i]) })",
        "jsStrings(args)",
        "jsAdapterRuntime + jsAdapterImports + jsAdapterLoader",
    )
    js = source(path(ADAPTER))

    def fn(name):
        return flat(grab(js, r"\nfunction " + name + r"\(.*?\{(.*?)\n\}"))

    # These JS functions are inside the literal spliced by Generate.
    hold, slot, drop = fn("hold"), fn("slot"), fn("drop")
    limit, shift, add = numbers(hold, r"index < (0x\w+).*?generation << (\d+).*?index \+ (\d+)")
    mask, sub, extract = numbers(slot, r"token & (0x\w+)\) - (\d+).*?token >>> (\d+)")
    (highest,) = numbers(drop, r"generation < (\d+)")
    idx, gen = BitVecs("slot generation", 32)

    def token(m):
        return (gen << (shift - int(m))) | (idx + add)

    prove(
        b,
        "adapter_handle_inverse",
        "live token is nonzero with exact slot and generation inverse",
        "overlap generation and slot",
        lambda m: Or(token(m) == 0, (token(m) & mask) - sub != idx, LShR(token(m), extract) != gen),
        ULT(idx, limit),
        UGE(gen, 1),
        ULE(gen, highest),
    )
    prove(
        b,
        "adapter_generation",
        "recycling never wraps to generation zero",
        "recycle at maximum generation",
        lambda m: And(ULT(gen, highest + int(m)), LShR(((gen + 1) << shift) | 1, extract) == 0),
        UGE(gen, 1),
    )
    lift = fn("lift")
    lower = fn("lower")
    require(
        "return checkedNumber(t,v)" in lower and "Number.isInteger(value)" in fn("checkedNumber"),
        "numeric lower",
    )
    val = BitVec("lane", 32)
    for w in (8, 16):
        left, right = numbers(lift, "case 'Int" + str(w) + r"': return \(v << (\d+)\) >> (\d+)")
        (mask,) = numbers(lift, "case 'UInt" + str(w) + r"': (?:case 'Byte': )?return v & (\d+)")
        sign = Bool("signed")
        orig = Extract(w - 1, 0, val)
        prove(
            b,
            "adapter_int" + str(w),
            "signed and unsigned narrow lift invert the guest low-bit lane",
            "logical instead of arithmetic shift",
            lambda m: (
                If(sign, LShR(val << left, right) if m else (val << left) >> right, val & mask)
                != If(sign, SignExt(32 - w, orig), ZeroExt(32 - w, orig))
            ),
        )
    sign = Bool("signed")
    v = BitVec("bigint", 65)
    signed, sw, unsigned, uw = grab(
        lift,
        r"case 'UInt64': return BigInt.as(\w+)N\((\d+),v\); case 'Int64': return BigInt.as(\w+)N\((\d+),v\)",
    )
    (bits,) = numbers(lower, r"bits\((\d+),v\) === v")

    def convert(v, k, method):
        return (SignExt if method == "Int" else ZeroExt)(65 - k, Extract(k - 1, 0, v))

    def big(m):
        low = Extract(bits - 1, 0, v)
        return If(sign, convert(low, int(uw), "Uint" if m else unsigned), convert(low, int(sw), signed))

    prove(
        b,
        "adapter_bigint",
        "accepted signed and unsigned BigInt inputs survive i64 transport",
        "lift signed i64 as unsigned",
        lambda m: big(m) != v,
        If(sign, And(v >= -(2**63), v < 2**63), v >= 0),
    )
    (hi,) = numbers(lift, r"check\(present <= (\d+)")
    tag = BitVec("tag", 8)
    prove(
        b,
        "adapter_option_tag",
        "only two presence tags decode",
        "accept third tag",
        lambda m: ULE(tag, hi + int(m)) != Or(tag == 0, tag == 1),
    )
    raw, start, n, size = Ints("raw start len total")
    write = fn("writeBytes")
    read = fn("readBytes")
    (header,) = numbers(write, r"alloc\((\d+) \+ bytes.length")
    (offset,) = numbers(read, r"raw \+ (\d+) \+ start")
    require("start + len <= total" in read, "slice")
    prove(
        b,
        "adapter_byte_slice",
        "guest slice is inside complete validated raw allocation",
        "shift slice start forward",
        lambda m: raw + offset + int(m) + start + n > raw + header + size,
        raw > 0,
        start >= 0,
        n >= 0,
        start + n <= size,
        raw + header + size <= 2**32,
    )
    string = Bool("string")
    stores = [int(x) for x in re.findall(r"h.set(?:Big)?Uint(?:32|64)\((\d+),", write)]
    loads = [int(x) for x in re.findall(r"h.get(?:Big)?Uint(?:32|64)\((\d+),", read)]

    # write order raw, zero, string length, array start, array length.
    def length(m):
        mem = K(IntSort(), IntVal(-1))
        for off, vv in zip(stores[:2], [raw, 0]):
            mem = Store(mem, off, vv)
        mem = If(string, Store(mem, stores[2], n), Store(Store(mem, stores[3], 0), stores[4], n))
        return Select(mem, If(string, loads[3], loads[2 if m else 4]))

    prove(
        b,
        "adapter_descriptor",
        "String and Array length slots survive descriptor writes and reads",
        "read array start as length",
        lambda m: length(m) != n,
        n >= 0,
        n < 2**32,
    )
    invoke = fn("invoke")
    require(
        "args.length === f.args.length" in invoke and "args.map((v,i) => lower(f.args[i]" in invoke,
        "invoke",
    )
    spreads = re.findall(r"\((\.\.\.prefix,\.\.\.values)\)", invoke)
    async_ = Bool("suspends")
    prove(
        b,
        "adapter_invocation",
        "both call paths preserve prefix and marshaled argument count",
        "omit prefix on suspended call",
        lambda m: (
            If(
                async_,
                n + (0 if m else start) * spreads[0].count("prefix"),
                n + start * spreads[1].count("prefix"),
            )
            != n + start
        ),
        n >= 0,
        start >= 0,
    )
    host = fn("makeCjHost")
    arities = {k: len(s.split(",")) if s else 0 for k, s in re.findall(r"\b(\w+)\(([^()]*)\) \{", host)}
    table(
        b,
        "adapter_native_host",
        "native host JS formal counts agree with driver signature table",
        arities,
        {k: len(v.split(">")[0]) for k, v in host_map().items()},
    )
