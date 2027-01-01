from engine import *
from binary import EXP, P3
from lowering import RT

LINK = "driver/src/Wasm_CJNATIVE"
ADAPTER = "sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator"


def host_map():
    b = body(EXP, "VerifyWasmJsHostImports")
    b.need("CoreSurface.Parse(bytes).imports", "case _ => throw", "if (signature != expected) { throw")
    return {
        n: sig
        for keys, sig in re.findall(r'case ([^=]+?) => "([il>]+)"', b)
        for n in re.findall(r'"(\w+)"', keys)
    }


def imports():
    b = body(P3, "CoreSurface.ReadImports")
    return [int(k) for k, arm in re.findall(r"case (\d+) => (.*?)(?= case )", b) if "imports.add(" in arm]


def driver():
    b = body(EXP, "VerifyWasmJsHostImports")
    ban, cj = grab(
        b, r'if \(moduleName == "([^"]+)"\) \{ throw .*?if \(moduleName != "([^"]+)"\) \{ continue'
    )
    mods = ["cj", "wasi_snapshot_preview1", "env"]
    mod, sig, idx = Ints("module signature name")
    known = host_map()
    expected = {
        "write": "iii>i",
        "read": "iii>i",
        "print": "iii>",
        "clock_wall_ns": ">l",
        "clock_mono_ns": ">l",
        "random_fill": "ii>i",
        "args_read": "ii>i",
        "env_read": "ii>i",
        "sleep_ms": "l>i",
        "exit": "i>",
        "panic": "ii>",
        "args_count": ">i",
        "env_count": ">i",
        "args_len": "i>i",
        "env_len": "i>i",
    }
    table(
        b,
        "host_signature",
        "native cj import name selects exact parameter and result vector",
        known,
        expected,
    )
    names = list(known)
    ids = list(dict.fromkeys(known.values()))
    matched = And(idx >= 0, idx < len(names), sig == lookup(idx, [ids.index(v) for v in known.values()]))

    def accepts(m):
        return And(Or(m, mod != mods.index(ban)), Or(mod != mods.index(cj), matched))

    prove(
        b,
        "host_preview1",
        "no accepted function import belongs to preview1",
        "remove module rejection",
        lambda m: And(accepts(m), mod == 1),
    )
    prove(
        b,
        "host_closed_world",
        "cj functions reject unknown names and mismatched signatures",
        "allow unknown names",
        lambda m: And(mod == 0, Or(accepts(False), And(m, idx >= len(names))), Not(matched)),
    )
    b = body(P3, "CoreSurface.ReadImports")
    kinds = imports()
    prove(
        b,
        "import_function_projection",
        "only functions advance the function index namespace",
        "include tables",
        lambda m: Or(*[idx == j for j in kinds + ([1] if m else [])]) != (idx == 0),
        idx >= 0,
        idx < 5,
    )
    b = body(P3, "CoreValueCode")
    encode = {v: int(c, 16) for v, c in re.findall(r"case r'(\w)' => (0x\w+)", b)}
    decode = {int(c, 16): v for c, v in re.findall(r'case (0x\w+) => "(\w)"', body(P3, "CoreValueType"))}
    table(
        b,
        "core_numeric_inverse",
        "scalar signature writer and reader are inverses",
        {k: decode[v] for k, v in encode.items()},
        {k: k for k in "ilfd"},
        True,
    )
    b = body(P3, "CoreSurface.ExportSignature")
    size = Int("functions")
    guard(
        b,
        "core_export_index",
        "only in-range function exports index type table",
        r"if \((.*?)\) \{ return None",
        {"kind != 0": sig != 0, "index >= functions.size": idx >= size},
        Not(And(sig == 0, idx < size)),
        ("||", "&&"),
        idx >= 0,
        size >= 0,
    )
    b = body(RT, "WasmRuntime.init")
    rt = {
        k: "i" * a.count("WASM_I32") + ">" + "i" * r.count("WASM_I32")
        for k, a, r in re.findall(r'addImportFunc\("cj", "(\w+)", \[([^]]*)\], \[([^]]*)\]', b)
    }
    table(
        b,
        "standalone_host_abi",
        "print and panic helper contracts match driver",
        rt,
        {k: known[k] for k in ["print", "panic"]},
    )
    b = body(EXP, "ParseWasmExports")
    start, n, end = Ints("start length end")
    common = [start >= 0, n >= 0, n < 2**32, start <= end, end < 2**63 - 2**32]
    for label, base, length, bound in [
        ("section", "bodyStart", "secSize", "bytes.size"),
        ("name", "nameStart", "nameLen", "secEnd"),
    ]:
        expr = grab(b, r"if \((" + length + r" < 0 .*?)\) \{ throw")
        if label == "section":
            b.need("let secEnd = bodyStart + secSize")
            expr = expr.replace("secEnd", "bodyStart + secSize")
        s = base + " + " + length + " > " + bound
        atoms = {length + " < 0": n < 0, s: start + n > end, s.replace(" > ", " >= "): start + n >= end}
        prove(
            b,
            "export_" + label + "_bounds",
            label + " slice accepts exact fit and rejects overrun",
            "reject exact fit",
            lambda m: logic(expr.replace(" > ", " >= ") if m else expr, atoms) != (n > end - start),
            *common,
        )
    b.need("if (p >= secEnd) { throw", "let kind = bytes[p]", "if (kind > WASM_EXPORT_KIND_TAG) { throw")
    guard(
        b,
        "export_kind_cursor",
        "kind byte is read only strictly before section end",
        r"if \((p >= secEnd)\)",
        {"p >= secEnd": start >= end, "p > secEnd": start > end},
        Not(start < end),
        (">=", ">"),
        *common,
    )
    (tag,) = numbers(source(path(EXP)), r"WASM_EXPORT_KIND_TAG: UInt8 = (0x\w{2})u8")
    prove(
        b,
        "export_kind_range",
        "exact five legal export discriminants",
        "accept an unknown tag",
        lambda m: ULE(BitVec("kind", 8), tag + int(m)) != Or(*[BitVec("kind", 8) == i for i in range(5)]),
    )
    b = body(EXP, "VerifyWasmFunctionExports").need(
        "kinds.get(symbol)", "kind != WASM_EXPORT_KIND_FUNC", "failures.add", "else { failures.add(symbol)"
    )
    has = Bool("found")
    (func,) = numbers(source(path(EXP)), r"WASM_EXPORT_KIND_FUNC: UInt8 = (0x\w{2})u8")
    prove(
        b,
        "export_check",
        "missing and nonfunction exports both fail",
        "discard missing-name failure",
        lambda m: If(has, sig != func, BoolVal(not m)) == And(has, sig == 0),
    )
    b = body(EXP, "CollectExpectedWasmJsFunctionExports")
    imp, env, handle, empty, threads, feature = Bools("import env handle empty threads feature")
    guard(
        b,
        "binding_filter",
        "only nonempty outbound binding symbols become required exports",
        r"if \((binding.kind.*?)\) \{ continue",
        {
            'binding.kind == "import"': imp,
            'binding.kind == "env-import"': env,
            'binding.kind.startsWith("handle-")': handle,
            "binding.symbol.isEmpty()": empty,
        },
        Not(And(Not(imp), Not(env), Not(handle), Not(empty))),
        ("||", "&&"),
        AtMost(imp, env, handle, 1),
    )
    guard(
        b,
        "thread_entry",
        "thread entry required for either source of thread demand",
        r'if \((threads .*?)\) \{ expected.add\("wasi_thread_start"',
        {"threads": threads, 'record.features.contains("threads")': feature},
        Or(feature, threads),
        ("||", "&&"),
    )
    b = body(EXP, "VerifyWasmJsExports")
    order = [
        b.index(x)
        for x in (
            "File.readFrom",
            "VerifyWasmJsHostImports",
            "VerifyWasmFunctionExports",
            "!missing.isEmpty()",
        )
    ]
    hostOK, expOK = Bools("host_ok export_ok")

    def publish(m):
        # event 2 computes the missing list, event 3 checks it
        valid = BoolVal(True)
        missing = BoolVal(False)
        for _, event in sorted(zip(order, range(4))):
            if event == 1 and not m:
                valid = And(valid, hostOK)
            if event == 2:
                missing = Not(expOK)
            if event == 3:
                valid = And(valid, Not(missing))
        return valid

    prove(
        b,
        "bundle_validation",
        "successful verification requires accepted imports and complete exports",
        "skip host verification",
        lambda m: publish(m) != And(hostOK, expOK),
    )
    linking()


def linking():
    def get(name):
        return body(LINK, "Wasm_CJNATIVE." + name)

    osid = Int("target")
    js, wasi, p2, p3 = [osid == i for i in range(4)]
    valid = And(osid >= 0, osid < 4)
    t = body("option/src/Triple", "IsWasiComponent")
    pred = grab(t, r"return (.*?) \}")
    comp = logic(pred, {"IsWasm()": BoolVal(True), "os == OSType.WASIP2": p2, "os == OSType.WASIP3": p3})
    b = get("GenerateLinking").need(
        "component = driverOptions.target.IsWasiComponent()",
        "let js = driverOptions.target.os == OSType.JS",
    )
    is3 = ["JS", "WASI", "WASIP2", "WASIP3"].index(grab(get("IsP3"), r"OSType\.(\w+)"))
    shared, free, threads = Bools("shared free threads")
    guard(
        b,
        "link_crt",
        "command CRT only for non-JS executables",
        r'if \((js \|\| .*?)\) \{ tool.AppendArg\("--no-entry"',
        {"js": js, "driverOptions.outputMode == OutputMode.SHARED_LIB": shared},
        Not(And(Not(js), Not(shared))),
        ("||", "&&"),
        valid,
    )
    b.need("if (component) { let networks", "if (!IsP3()) { AppendComponent", "else if (!AppendP3Component")
    prove(
        b,
        "component_isolation",
        "exact P2 and P3 encoders exclude both JS and WASI preview1",
        "swap component handlers",
        lambda m: If(comp, If(osid == is3, 2 if m else 3, 3 if m else 2), 0) != If(osid < 2, 0, osid),
        valid,
    )
    rt = grab(b, r"AppendArgIf\((js && !driverOptions.freestanding), runtimeLib")
    early = logic(rt, {"js": js, "driverOptions.freestanding": free})
    late = And(Not(free), logic(grab(b, r"AppendArgIf\((!js), runtimeLib"), {"js": js}))
    b.need(
        "if (!driverOptions.freestanding) { let missing",
        "AppendArgIf(!js, runtimeLib)",
        'if (!js) { tool.AppendArg("-L" + WasiSysrootLibPath())',
    )
    positions = [b.index("AppendArgIf(js &&"), b.index("AppendArgIf(!js, runtimeLib)")]
    inputs = b.index("SortInputlibraryFileAndAppend(tool, objFiles)")
    user_lc = Int("explicit_libc_offset")
    prove(
        b,
        "js_explicit_libc",
        "hosted JS runtime precedes even a user-supplied libc among sorted inputs",
        "defer runtime until after user inputs",
        lambda m: If(early, positions[1 if m else 0], len(b)) >= inputs + user_lc,
        js,
        Not(free),
        user_lc >= 0,
        user_lc < positions[1] - inputs,
    )
    libc = [
        b.index(x)
        for x in ['WasiSysrootLibPath(), "libc.a"', 'GetDirPath(runtimeLib), "libc.a"', 'AppendArg("-lc")']
    ]
    pos = If(comp, libc[0], If(And(js, threads), libc[1], libc[2]))
    prove(
        b,
        "link_runtime_order",
        "nonfreestanding runtime precedes selected libc argument on all four targets",
        "move JS runtime past libc",
        lambda m: If(early, len(b) if m else positions[0], If(late, positions[1], len(b))) >= pos,
        valid,
        Not(free),
    )
    prove(
        b,
        "link_runtime_once",
        "one runtime for hosted builds and none for freestanding",
        "remove late JS exclusion",
        lambda m: If(early, 1, 0) + If(Not(free) if m else late, 1, 0) != If(free, 0, 1),
        valid,
    )
    b = get("PrepareComponent")
    guard(
        b,
        "adapter_kind",
        "only preview2 commands select command adapter",
        r'kind = if \((.*?)\) \{ "command"',
        {"command": Not(shared), "IsP3()": osid == is3},
        And(p2, Not(shared)),
        ("!", ""),
        comp,
    )
    b = get("WasiSysrootLibPath").need(
        "IsWasiComponent()", '"wasm32-wasip3"', "return p3", '"wasm32-wasip2"'
    )
    exists = Bool("libc_exists")
    guard(
        b,
        "sysroot_fallback",
        "P3 directory requires both target match and installed libc",
        r"if \((IsP3.*?)\) \{ return p3",
        {"IsP3()": osid == is3, 'FileUtil.FileExist(FileUtil.JoinPath(p3, "libc.a"))': exists},
        And(p3, exists),
        ("&&", "||"),
        comp,
    )
    b = get("AppendComponent")
    run = Bool("run")
    guard(
        b,
        "preview2_publish",
        "only commands require a run export",
        r"if \((command .*?)\) \{ eprintln",
        {"command": Not(shared), "ExportsWasiRun(wit)": run},
        Not(Or(shared, run)),
        ("&&", "||"),
    )
    b = body(LINK, "WasmJsNeedsHostAllocatorExports").need(
        "if (driverOptions.freestanding) { return false", "OutputMode.SHARED_LIB) { return true"
    )
    atoms = {
        "record." + k + ".isEmpty()": Bool(k)
        for k in ["operations", "types", "futureResults", "copiedTransports"]
    }
    expr = grab(b, r"return (!record.*?) \}")
    prove(
        b,
        "host_malloc",
        "freestanding suppresses malloc while dylib or transport demand retains it",
        "bypass freestanding exclusion",
        lambda m: (
            And(Or(m, Not(free)), Or(shared, logic(expr, atoms)))
            != And(Not(free), Or(shared, Not(And(*atoms.values()))))
        ),
    )
