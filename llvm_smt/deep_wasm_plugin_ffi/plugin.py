"""Cross-check plugin library against compiler host and descriptor constants."""

from engine import *

PL = "plugin/src/plugin/"
HOST = "frontend/src/WasmPluginHost"
FRONT = "frontend/src/CompilerPlugins"
API = "meta_transformation/src/CompilerPlugin"


def plugin():
    def rt(k):
        return body(PL + "Runtime", k)

    def wire(k):
        return body(PL + "Wire", k)

    def ir(k):
        return body(PL + "Ir", k)

    api = {k: int(v) for k, v in re.findall(r"const PLUGIN_(\w+): UInt32 = (\d+)u32", source(path(API)))}
    (sdk,) = numbers(source(path(PL + "Model")), r"PLUGIN_ABI_V1: UInt32 = (\d+)u32")
    b = rt("decodeFieldLength")
    count, k = numbers(b, r"0\.\.(\d+).*?i \* (\d+)")
    v = BitVec("length", 32)

    def length(m):
        return sum(ZeroExt(56, Extract(i * 8 + 7, i * 8, v)) << (i * (k - int(m))) for i in range(count))

    prove(
        b,
        "plugin_length",
        "four-byte frame decode is zero extended little endian",
        "overlap adjacent bytes",
        lambda m: length(m) != ZeroExt(32, v),
    )
    mx = BitVec("limit", 64)
    guard(
        b,
        "plugin_before_alloc",
        "frame fits configured bound before allocation",
        r"if \((n < 0.*?)\) \{ throw",
        {
            "n < 0": length(False) < 0,
            "n > maxSize": length(False) > mx,
            "n >= maxSize": length(False) >= mx,
        },
        UGT(ZeroExt(32, v), mx),
        (">", ">="),
        mx >= 0,
    )
    b = rt("writeField")
    n, w, mask = numbers(b, r"Array<UInt8>\((\d+).*?i \* (\d+)\)\) & (\d+)")
    host = body(HOST, "LengthAt")
    last, shift = numbers(host, r"0\.\.(\d+).*?i \* (\d+)")

    def cross(m):
        data = [Extract(7, 0, LShR(v, w * i) & (mask >> int(m))) for i in range(n)]
        return sum(ZeroExt(24, data[i]) << (shift * i) for i in range(last))

    prove(
        b,
        "plugin_writer",
        "host reconstructs all representable outbound lengths",
        "lose high bit of each byte",
        lambda m: cross(m) != v,
    )
    b = rt("readField")
    header, need = numbers(b, r"Array<UInt8>\((\d+).*?readExactly\(header\) != (\d+)")
    b.need("decodeFieldLength(header, maxSize)", "Array<UInt8>(n", "n > 0 && readExactly(field) != n")
    h, got, size = Ints("header got size")
    prove(
        b,
        "plugin_partial_frame",
        "both header and nonempty body must be complete",
        "drop body length check",
        lambda m: And(h == need, Or(m, size == 0, got == size)) != And(h == 4, got == size),
        h >= 0,
        h <= header,
        got >= 0,
        got <= size,
    )
    b = rt("readExactly").need(
        "bytes[pos..]",
        "bytes.size - pos",
        "finally { unsafe { releaseArrayRawData(handle)",
        "if (n < 0 && isReadInterrupted()) { continue }",
        "if (n <= 0) { break }",
    )
    pos, read = Ints("position read")
    update = grab(b, r"pos ([+-])= Int64\(n\)")
    prove(
        b,
        "plugin_read_progress",
        "positive short reads advance without exceeding remaining buffer",
        "subtract read count",
        lambda m: Or(
            *[Or(q <= pos, q > size) for q in [pos + read if (update == "+") != m else pos - read]]
        ),
        pos >= 0,
        pos < size,
        read > 0,
        read <= size - pos,
    )
    b = rt("PluginRuntime.run")
    fields = re.findall(r"readField\((\w+)\)", b)
    caps = {
        k: int(v) for k, v in re.findall(r"const (MAX_\w+): Int64 = (\d+)", source(path(PL + "Runtime")))
    }
    expected = list(map(int, re.findall(r"const MAX_(?:JSON|CHIR) = (\d+)", source(path(HOST)))))
    prove(
        b,
        "plugin_frame_order",
        "JSON and binary limits align with host in wire order",
        "swap frame limits",
        lambda m: (
            (size <= lookup(h, [caps[k] for k in (fields[::-1] if m else fields)]))
            != (size <= lookup(h, expected))
        ),
        h >= 0,
        h < 2,
        size >= 0,
    )
    b = rt("PluginRuntime.dispatch")
    masks = dict((n, int(k)) for n, k in re.findall(r"if \(!([\w.]+).isEmpty\(\)\) \{ stages \+= (\d+)", b))
    keys = ["gen.hooks", "checks.hooks", "ir.pre", "ir.post"]
    flags = Bools("gen sema pre post")
    expected = [api["STAGE_" + n] for n in ["PARSE", "SEMA", "CHIR_PRE_OPT", "CHIR_POST_OPT"]]

    def stages(m):
        return sum(
            If(flag, BitVecVal(masks[keys[i - 1 if m and i == 3 else i]], 32), 0)
            for i, flag in enumerate(flags)
        )

    prove(
        b,
        "plugin_stage_advertisement",
        "every host stage bit iff its registry is populated",
        "reuse pre bit for post",
        lambda m: Or(*[(stages(m) & k != 0) != f for k, f in zip(expected, flags)]),
    )
    order = re.findall(r"plugin.register(\w+)\(", b.split('if (stage == "describe")')[0])
    i, j = Ints("stage1 stage2")
    ranks = [order.index(k) for k in ["Generators", "Checkers", "Lowering"]]
    prove(
        b,
        "plugin_registration_order",
        "generators precede checkers and lowering on every dispatch",
        "reverse registration order",
        lambda m: lookup(i, ranks[::-1] if m else ranks) >= lookup(j, ranks[::-1] if m else ranks),
        i >= 0,
        i < j,
        j < 3,
    )
    stage, first, second = grab(
        b, r'let hooks = if \(stage == "([^"]+)"\) \{ ir.(\w+) \} else \{ ir.(\w+) \}'
    )
    k = ["on-chir-pre-opt", "on-chir-post-opt"].index(stage)
    prove(
        b,
        "plugin_ir_dispatch",
        "pre and post dispatch select advertised hook list",
        "invert IR stage test",
        lambda m: (
            If(i == (k ^ int(m)), masks["ir." + first], masks["ir." + second])
            != If(i == 0, expected[2], expected[3])
        ),
        i >= 0,
        i < 2,
    )
    b = wire("descriptor").need(
        '("abiVersion", meta.abiVersion.toString())', '("stages", stages.toString())'
    )
    (proto,) = numbers(b, r'\("protocol", "(\d+)"\)')
    desc = body(HOST, "ProtocolPlugin.describe")
    (version,) = numbers(desc, r"numberValue\(\) == Some\((\d+)i64")
    body(PL + "Model", "PluginMeta.init").need("abiVersion!: UInt32 = PLUGIN_ABI_V1")
    prove(
        b,
        "plugin_negotiation",
        "default advertised protocol and ABI select v2 with matching stage range",
        "advertise previous protocol",
        lambda m: And(
            Or(*flags),
            Or(
                stages(False) == 0,
                UGT(stages(False), api["ALL_STAGES"]),
                IntVal(proto - int(m)) != version,
                IntVal(sdk) != api["ABI_VERSION"],
            ),
        ),
    )
    abi, priority = Ints("abi priority")
    guard(
        desc,
        "plugin_priority_range",
        "descriptor accepted exactly on ABI v1, nonzero stage mask and signed i32 priority",
        r"if \((abi .*?)\) \{ throw",
        {
            "abi != Int64(PLUGIN_ABI_VERSION)": abi != api["ABI_VERSION"],
            "stages <= 0": size <= 0,
            "stages > Int64(PLUGIN_ALL_STAGES)": size > api["ALL_STAGES"],
            "priority < Int64(Int32.Min)": priority < -(2**31),
            "priority > Int64(Int32.Max)": priority > 2**31 - 1,
        },
        Not(And(abi == 1, size >= 1, size < 16, priority >= -(2**31), priority < 2**31)),
        ("||", "&&"),
    )
    b = body(FRONT, "CompilerPlugins.add")
    cmp = grab(b, r"ordered\[pos - 1\].descriptor.priority ([><=]+) item.descriptor.priority")
    b.need("pos--", "ordered.add(item, at: pos)")
    # Symbolic sorted triple, one insertion. Quantify over every adjacent
    # pair and every old ID tied with the inserted priority.
    old = Ints("p0 p1 p2")

    def violated(m):
        index = IntVal(3)
        for a in reversed(old):
            index = If(a >= priority if m or cmp == ">=" else a > priority, index - 1, index)

        def at(i):
            return If(i == index, priority, lookup(If(i < index, i, i - 1), old))

        return Or(
            *[at(i) > at(i + 1) for i in range(3)],
            *[And(a == priority, index <= i) for i, a in enumerate(old)],
        )

    prove(
        b,
        "plugin_stable_order",
        "priority insertion preserves sorted order and all equal-priority predecessors",
        "move across ties",
        violated,
        old[0] <= old[1],
        old[1] <= old[2],
    )
    b = body(FRONT, "CompilerPlugins.run").need(
        "item.descriptor.stages & stage",
        "invoke(item.plugin",
        "catch",
        "return false",
        "ci.diag.GetErrorCount() != 0",
        "return false",
    )
    threw, failed = Bools("threw failed")
    second = BitVec("second_mask", 32)
    prove(
        b,
        "plugin_fail_stop",
        "second enabled hook cannot run after first hook throws or emits error",
        "ignore emitted errors",
        lambda m: And(
            stages(False) & 1 != 0, second & 1 != 0, Not(threw), Or(m, Not(failed)), Or(failed, threw)
        ),
        ULE(second, 15),
    )
    b = rt("PluginRuntime.freeNative")
    guard(
        b,
        "plugin_free_null",
        "native release acts only on non-null allocations",
        r"if \((.*?)\) \{ unsafe",
        {"ptr.isNull()": failed},
        Not(failed),
        ("!", ""),
    )
    b = body(PL + "PluginJson", "PluginJsonReader.value")
    depth, limit = numbers(b, r"depth <= (\d+) && nodes <= (\d+)")
    prove(
        b,
        "plugin_snapshot_limit",
        "snapshot requires both depth and node budgets",
        "allow either budget alone",
        lambda m: (Or if m else And)(i <= depth, j <= limit) != And(i < 33, j < 500001),
        i >= 0,
        j >= 1,
    )
    b = wire("encodeDiagnostic")
    mapping = dict(re.findall(r'case Severity.(\w+) => "(\w+)"', b))
    report = body(HOST, "ProtocolPlugin.report")
    decoder = dict(re.findall(r'case "(\w+)" => PluginDiagSeverity.(\w+)', report))
    table(
        b,
        "plugin_severity",
        "diagnostic severity round trips without aliases",
        {k: decoder[v] for k, v in mapping.items()},
        {k: k for k in ["ERROR", "WARNING", "NOTE"]},
        True,
    )
    b = wire("encodeType")
    fields = dict(re.findall(r'\("(\w+)", (?:PluginQuote\(|arrayJson\()?t\.(\w+)', b))
    keys = re.findall(r'(?:str\(j, |j.field\(|j.list\()"(\w+)"', wire("readType"))
    table(
        b,
        "plugin_typeref",
        "recursive TypeRef preserves four field identities",
        {k: fields[k] for k in keys},
        {k: k for k in ["name", "mangledName", "typeArgs", "isGeneric"]},
        True,
    )
    b = ir("IrFuncHandle.appendHiddenParam").need(
        "params.contains(name)) { throw", "params[name] = handle", "typeRef: Some(paramType)"
    )
    count = b.count('plan.add("param"')
    duplicate = Bool("duplicate")
    prove(
        b,
        "plugin_hidden_param",
        "duplicate fails before plan mutation and fresh name adds one edit",
        "allow duplicate",
        lambda m: If(And(duplicate, not m), size, size + count) != If(duplicate, size, size + 1),
        size >= 0,
    )
    b = ir("IrCall")
    prefix = grab(b, r"\[([^]]+)\].concat\(args\)").split(",")
    prove(
        b,
        "plugin_receiver",
        "method expression carries receiver then all user arguments",
        "drop receiver",
        lambda m: size + len(prefix) - int(m) - 1 != size,
        size >= 0,
    )
