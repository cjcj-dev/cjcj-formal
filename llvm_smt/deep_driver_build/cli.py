"""CLI decoding, option normalization, target round trips and optimizer selection."""

import re

from z3 import (
    And,
    BitVec,
    BitVecVal,
    Bool,
    BoolVal,
    If,
    Implies,
    Int,
    IntVal,
    Not,
    Or,
)

from engine import (
    B,
    Body,
    I,
    check,
    expr,
    field,
    guard,
    lookup,
    member,
    mutate,
    need,
    one,
    tag,
)


def opt(n, line=None):
    return Body("option/Option", n, line)


def act(n):
    return Body("option/OptionAction", n)


def table(n):
    return Body("option/OptionTable", n)


def tri(n):
    return Body("option/Triple", n)


def cfg(n):
    return Body("option/BackendConfig", n)


def tool(n):
    return Body("driver/ToolOptions", n)


def ft(n):
    return Body("frontend_tool/FrontendTool", n)


def bridge(n):
    return Body("driver/FrontendBridge", n)


def case_map(body, pattern):
    return dict(re.findall(pattern, body))


# Argument consumption and precedence.
b = table("ParseArgumentName")
pos, n = I("equals length")
off = int(one(b, r"pos \+ (\d+)\.\."))
check(
    b,
    "cli_first_equals",
    n - (pos + off),
    n - pos,
    n - 1 - pos,
    "value retains the entire suffix after the first separator",
    "include the separator",
    And(pos >= 0, pos < n),
)
b = table("matchesName")
kind = field("kind")
v, j, empty, ap, np, eq, alias = B("value joined emptyAlias aliasPrefix namePrefix exact alias")
e = {
    "kind": kind,
    "hasValue": v,
    "alias.isEmpty()": empty,
    "StartsWith(arg, alias)": ap,
    "StartsWith(arg, name)": np,
    "arg == name": eq,
    "arg == alias": alias,
}
sep, cont, flag = [kind == tag("Kind." + k) for k in ["SEPARATED", "CONTINOUS", "FLAG_WITH_ARG"]]
first = one(b, r"return (.*?) \} return")
guard(
    b,
    "cli_attached_prefix",
    first,
    If(sep, And(~empty, ap), And(cont, np)),
    "joined option uses only a nonempty separated alias or continuous name",
    e,
)
guard(
    b,
    "cli_exact_value",
    b.ret(),
    If(v, And(Or(sep, flag), Or(eq, alias)), Or(eq, alias)),
    "equals syntax excludes valueless flags and continuous matches",
    e,
)
b = table("matchesInfo")
vis, visible, match, backend, glob, mode = B("visibleOnly visible matched backend global mode")
guard(
    b,
    "cli_backend_visibility",
    b.ret(),
    And(match, backend, Or(mode, glob), Implies(vis, visible)),
    "visibility, backend and frontend/driver scopes jointly constrain a match",
    {
        "CANGJIE_VISIBLE_OPTIONS_ONLY": vis,
        "info.BelongsGroup(Group.VISIBLE)": visible,
        "matchesName(arg, hasValue, joined, info.name, info.alias, info.kind)": match,
        "containsBackendValue(info.backends, Backend.CJNATIVE)": backend,
        "info.BelongsGroup(Group.GLOBAL)": glob,
        "info.BelongsGroup(mode)": mode,
    },
)
b = table("ParseOptionArg")
a, c = B("exactHit joinedHit")
need(b, "findOption(argName, maybeValue.isSome(), false)", "findOption(argStr, maybeValue.isSome(), true)")
fallback = expr(b.guard("found.isNone"), {"found.isNone()": ~a})
check(
    b,
    "cli_exact_beats_prefix",
    If(fallback, If(c, 2, 0), 1),
    If(c, 2, If(a, 1, 0)),
    If(a, 1, If(c, 2, 0)),
    "prefer exact name before attached fallback, including -O alias",
    "reverse lookup priority",
)
guard(
    b,
    "cli_partial_consumption",
    one(b, r"let partial = (.*?) arg.argType"),
    ~Or(v, j, ~sep),
    "consume a following token only for unfilled separated options",
    {"arg.hasJoinedValue": v, "arg.info.GetKind()": kind, "joinedWithoutSpace": j},
)
b = table("ParseArgs")
i, n = I("cursor argc")
need(b, "idx++ if (idx >= argsStrs.size)", "return false } if (!checkValue(argsStrs[idx]")
guard(
    b,
    "cli_missing_operand",
    b.guard("idx >="),
    i == n - 1,
    "a trailing separated option fails before reading past argv",
    {"idx": i + 1, "argsStrs.size": n},
    And(i >= 1, i < n),
)
start = int(one(b, r"var idx: Int64 = (\d+)"))
take = b.guard("idx < argsStrs.size", -1)
need(
    b,
    "argList.endOfOptions = argList.entries.size idx++ while",
    "argList.AddParsedInput(argsStrs[idx]) idx++ } break",
)
guard(
    b,
    "cli_literal_tail",
    take,
    And(i + 1 <= n - 1, i >= 1),
    "after -- every remaining token is an input even if it begins with a dash",
    {"idx": i + 1, "argsStrs.size": n},
    And(i >= start, i < n),
)
b = act("ParsePreAction")
skipIDs = re.findall(r"if \(id == ID\.(\w+)\) \{ [^{}]*?skipParsing: true", b)
arg = field("arg")
check(
    b,
    "cli_short_circuit_set",
    member(arg, " ".join(skipIDs)),
    member(arg, " ".join(skipIDs + ["VERBOSE"])),
    member(arg, "HELP VERSION"),
    "only help and version suppress delayed actions",
    "verbose skips compilation",
)
b = opt("ParseFromArgs", 761)
need(
    b,
    "if (!pre.success) { return false }",
    "if (skipParsing) { return true } for (opt in delayed)",
    "if (!ProcessInputs",
    "if (!PerformPostActions",
)
h1, h2, p1, p2, dok, inputs, postok = B("help1 help2 pre1 pre2 delayed inputs post")
acc = one(b, r"skipParsing = (skipParsing.*?) \} else")


def parse(skip):
    return And(p1, p2, Or(skip, And(dok, inputs, postok)))


env = {"skipParsing": h1, "pre.skipParsing": h2}
check(
    b,
    "cli_delayed_rejection",
    parse(expr(acc, env)),
    parse(expr(mutate(acc), env)),
    And(p1, p2, Implies(~Or(h1, h2), And(dok, inputs, postok))),
    "skip is sticky across pre-actions but cannot hide pre-action failures",
    "require both pre-actions to skip",
)
b = opt("OccurrenceCheck")
single = Bool("single")
s = b.guard("IsSpecified")


def warnings(g):
    seen = warned = BoolVal(False)
    count = IntVal(0)
    for _ in range(3):
        w = expr(
            g,
            {
                "argList.IsSpecified(arg.info.GetID())": seen,
                "arg.info.GetOccurrenceType() == Occurrence.SINGLE_OCCURRENCE": single,
                "argList.IsWarned(arg.info.GetID())": warned,
            },
        )
        warned = Or(warned, w)
        count += If(w, 1, 0)
        seen = BoolVal(True)
    return count


need(b, "argList.MarkWarned(arg.info.GetID()) } argList.MarkSpecified(arg)")
check(
    b,
    "cli_single_warning",
    warnings(s),
    warnings(s.replace("!argList", "argList")),
    If(single, 1, 0),
    "three identical entries warn once for single occurrence",
    "invert already-warned check",
)
b = opt("GenerateFrontendOptions")
out, drv, present, multi = B("output driver hasFile multiple")
guard(
    b,
    "cli_forward_scope",
    b.guard("OUTPUT_FILE"),
    ~Or(out, drv),
    "frontend replay filters driver flags and original -o",
    {"opt.info.GetID() != ID.OUTPUT_FILE": ~out, "opt.info.BelongsGroup(Group.DRIVER)": drv},
)
guard(
    b,
    "cli_output_rewrite",
    b.guard("multiBC"),
    And(present, ~multi),
    "one synthesized -o only for a nonempty single-BC plan",
    {"frontendOutputFiles.isEmpty()": ~present, "multiBC": multi},
)
p, k = I("split tailIndex")
delta = int(one(b, r"filePath, at: outputIndex \+ (\d+)"))
check(
    b,
    "cli_output_before_sentinel",
    And(p + delta < p + 2, p + delta > p, k + 2 > p + delta),
    And(p + delta + 1 < p + 2, p + delta + 1 > p, k + 2 > p + delta + 1),
    BoolVal(True),
    "output path lies strictly between inserted -o and shifted delimiter",
    "shift insertion one past delimiter",
    And(p >= 0, k >= p),
)
# CLI output type assignments composed with driver output naming.
b = act("parseOutputType")
arms = re.findall(
    r'value == "(\w+)"\) \{ opts.outputMode = OutputMode.(\w+) opts.enableHotReload = (\w+)', b
)
modes = {k: v for k, v, _ in arms}
hot = {k: BoolVal(v == "true") for k, _, v in arms}
x, y = field("first"), field("last")
wanted = {
    "exe": "EXECUTABLE",
    "staticlib": "STATIC_LIB",
    "dylib": "SHARED_LIB",
    "hotreload": "SHARED_LIB",
    "obj": "OBJ",
    "cjo": "CJO",
    "chir": "CHIR",
}
valid = member(y, " ".join(wanted))
check(
    b,
    "cli_output_last_wins",
    lookup(y, modes, lookup(x, modes)),
    lookup(x, modes, lookup(y, modes)),
    lookup(y, wanted),
    "last handled action determines mode including internal hot reload",
    "retain first mode",
    valid,
)
check(
    b,
    "cli_hotreload_reset",
    lookup(y, hot, False),
    Or(lookup(x, hot, False), lookup(y, hot, False)),
    y == tag("hotreload"),
    "ordinary action clears internal hot reload state",
    "make hot reload sticky",
    valid,
)
b = act("parseCompileTarget")
ct = case_map(b, r'value == "(\w+)"\) \{ opts.compileTarget = CompileTarget.(\w+)')
check(
    b,
    "cli_object_abi_domain",
    lookup(x, ct),
    lookup(x, modes),
    If(member(x, "exe staticlib dylib"), lookup(x, modes), tag("invalid")),
    "object compile target admits only three ABI modes",
    "accept all output modes as ABIs",
)
b = act("parseJobsValue")
n, hw = I("requested hardware")
clamp = Bool("clamp")
e = {"parsedValue": n, "threadNum": hw}
g = b.guard("parsedValue <")
h = b.guard("parsedValue >")


def bound(g, h):
    return If(expr(g, e), int(one(b, r"return Some\((\d+)u64")), If(And(clamp, expr(h, e)), hw, n))


check(
    b,
    "jobs_clamp",
    bound(g, h),
    bound(g, h.replace(">", "<")),
    If(n == 0, 1, If(Or(~clamp, n <= hw), n, hw)),
    "positive hardware caps parsed jobs with zero promoted to one",
    "invert hardware cap",
    And(n >= 0, n < 10**9, hw >= 1),
)
length = Int("digits")
guard(
    b,
    "jobs_decimal_width",
    b.guard("maxLen"),
    length >= 10,
    "at most nine digits before UInt64 conversion",
    {"value.size": length, "maxLen": int(one(b, r"maxLen: Int64 = (\d+)"))},
    length > 0,
)
b = act("parseJobs")
guard(
    b,
    "jobs_bare_apc",
    b.guard("arg.value.isEmpty"),
    ~Or(~Bool("aggressive"), Bool("supplied")),
    "only bare aggressive requests bypass numeric validation",
    {"arg.value.isEmpty()": ~Bool("supplied"), "aggressive": Bool("aggressive")},
)
# Options requiring rejection. Each row specifies a legal region independently
# of the extracted reject guard. A nested row uses the enclosing path as a premise.
b = opt("PerformPostActions")


def reject(name, selector, legal, env, desc, owner=b, idx=0):
    s = owner.guard(selector, idx)
    need(owner, "if (" + s + ") {")
    guard(owner, name, s, Not(legal), desc, env)


threads, p3, p2, js, asset, wasm = B("threads p3 p2 js assets wasm")
reject(
    "wasip2_no_threads",
    "WASIP2 &&",
    Implies(p2, ~threads),
    {"target.os == OSType.WASIP2": p2, "wasmThreads": threads},
    "P2 components reject threaded runtime",
)
world, wit, component, exe, dyn = B("world wit component exe dylib")
reject(
    "wit_world_dependency",
    "!wasmWorld.isEmpty() &&",
    Implies(world, wit),
    {"wasmWorld.isEmpty()": ~world, "wasmWit.isEmpty()": ~wit},
    "named world requires WIT input",
)
reject(
    "wit_output_domain",
    "!target.IsWasiComponent()",
    And(component, Or(exe, dyn)),
    {
        "target.IsWasiComponent()": component,
        "outputMode != OutputMode.EXECUTABLE": ~exe,
        "outputMode != OutputMode.SHARED_LIB": ~dyn,
    },
    "component options require executable or shared component",
)
reject(
    "js_assets_target",
    "wasmJsAssets",
    Implies(asset, js),
    {"wasmJsAssets.isEmpty()": ~asset, "target.os != OSType.JS": ~js},
    "asset embedding requires JS",
)
macro, explicit, dirout, hasout, config = B("macro explicit dirout hasout config")
reject(
    "macro_output_type",
    "compileMacroPackage && enableOutputType",
    Implies(macro, ~explicit),
    {"compileMacroPackage": macro, "enableOutputType": explicit},
    "macro and explicit output type conflict",
)
reject(
    "macro_filename",
    "compileMacroPackage && !output",
    Implies(And(macro, hasout), dirout),
    {"compileMacroPackage": macro, "output.isEmpty()": ~hasout, "IsDir(output)": dirout},
    "macro output must be a directory when supplied",
)
reject(
    "runtime_config_exe",
    "runtimeConfigs",
    Implies(config, exe),
    {"runtimeConfigs.isEmpty()": ~config, "outputMode != OutputMode.EXECUTABLE": ~exe},
    "runtime configuration confined to executables",
)
native, incr, obj, cjd, emit, cjo, ccjo, cchir, local, interp = B(
    "native incr objs cjd emit cjo commonCjo commonChir local interpreter"
)
env = {
    "backend != BackendType.CJNATIVE": ~native,
    "enIncrementalCompilation": incr,
    "inputObjs.isEmpty()": ~obj,
    "compileMacroPackage": macro,
    "compileCjd": cjd,
    "IsEmitCHIREnable()": emit,
    "outputMode == OutputMode.CJO": cjo,
    "commonPartCjos.isEmpty()": ~ccjo,
    "commonPartChirs.isEmpty()": ~cchir,
    "output.isEmpty()": ~hasout,
    "IsDir(output)": dirout,
    "enableLocalMode": local,
    "interpreter": interp,
}
reject(
    "interface_only_inputs",
    "outputMode == OutputMode.CJO",
    Implies(cjo, And(native, ~Or(incr, obj, macro, cjd, emit, ccjo, cchir), Implies(hasout, dirout))),
    env,
    "CJO output admits only native source and directory-compatible plans",
)
reject(
    "local_mode_lowering",
    "enableLocalMode && (backend",
    Implies(local, And(native, ~Or(interp, incr, cjd, cchir, emit))),
    env,
    "local lowering excludes incompatible frontend paths",
)
apc, bare, split = B("apc bare split")
reject(
    "apc_split_conflict",
    "aggressiveParallelCompileSplitNum.hasValue",
    Implies(split, ~Or(apc, bare)),
    {
        "aggressiveParallelCompileSplitNum.hasValue": split,
        "aggressiveParallelCompile.hasValue": apc,
        "aggressiveParallelCompileWithoutArg": bare,
    },
    "explicit split excludes both APC forms",
)
gen, use, line, debug = B("generate use lines debug")
en = {
    "enablePgoInstrGen": gen,
    "enablePgoInstrUse": use,
    "target.IsWasm()": wasm,
    "displayLineInfo": line,
    "enableCompileDebug": debug,
}
reject(
    "pgo_instrument_modes",
    "enablePgoInstrGen && enablePgoInstrUse",
    Implies(gen, ~use),
    en,
    "generation and consumption are exclusive",
)
reject(
    "pgo_sample_exclusion",
    "enablePgoInstrGen || enablePgoInstrUse",
    And(~gen, ~use),
    en,
    "within sample-use block neither instrumentation mode is legal",
)
reject(
    "pgo_sample_location",
    "!displayLineInfo",
    And(~wasm, Or(line, debug)),
    en,
    "sample attribution needs native line metadata",
)
reject(
    "pgo_wasm_runtime",
    "enablePgoInstrGen && target.IsWasm",
    Implies(wasm, ~gen),
    en,
    "no wasm generation without profile runtime",
)
thin, wpd, exp, ios, obf, experimental, stat, bc, extract = B(
    "thin wpd experimentalWpd ios obfuscate experimental static bc emitArchive"
)
env = {
    "enableExperimentalWpd": exp,
    "enableWpd": wpd,
    "ltoMod != LTOMode.THIN_LTO": ~thin,
    "target.os == OSType.IOS": ios,
    "IsObfuscationEnabled()": obf,
    "experimentalMode": experimental,
    "outputMode == OutputMode.STATIC_LIB": stat,
    "bcInputFiles.isEmpty()": ~bc,
    "ShouldEmitStaticLibInLTO()": extract,
}
s1 = b.guard("enableExperimentalWpd &&")
s2 = b.guard("enableWpd &&")
guard(
    b,
    "wpd_both_spellings",
    "(" + s1 + ") || (" + s2 + ")",
    ~Implies(Or(exp, wpd), thin),
    "both devirtualization switches imply ThinLTO",
    env,
)
reject(
    "lto_ios_experimental",
    "!experimentalMode && target.os",
    Implies(ios, experimental),
    env,
    "iOS LTO requires explicit experimental mode",
)
reject(
    "lto_ios_obfuscation",
    "IOS && IsObfuscationEnabled",
    Implies(ios, ~obf),
    env,
    "iOS LTO excludes obfuscation",
)
reject(
    "lto_foreign_archive",
    "STATIC_LIB && !bcInputFiles",
    Implies(And(stat, bc), extract),
    env,
    "LTO bitcode archive rejects foreign inputs unless emitting native archive",
)
level = field("level")
levels = "O0 O1 O2 O3 Os Oz"
levs = levels.split()
env = {"optimizationLevel": level}
for name in levs:
    env["OptimizationLevel." + name] = tag(name)
guard(
    b,
    "lto_size_modes",
    b.guard("OptimizationLevel.Os"),
    ~member(level, "O0 O1 O2 O3"),
    "size optimization excluded in LTO",
    env,
    member(level, levels),
)
san, lto, eh = B("sanitize lto discardEH")
block = one(b, r"if \(EnableSanitizer\(\)\) \{ (.*?)if \(EnableAsan")
tests = re.findall(r"if \((.*?)\) \{ [^{}]*?return false \}", block)
guard(
    b,
    "sanitizer_compatibility",
    " || ".join(tests),
    ~And(Bool("runtime"), ~lto, ~eh, ~macro),
    "sanitizer requires runtime and excludes LTO, EH discard and macros",
    {
        "FileExist(runtimePath)": Bool("runtime"),
        "IsLTOEnabled()": lto,
        "discardEhFrame": eh,
        "compileMacroPackage": macro,
    },
)
b = opt("CheckLTOStaticLibFormatOptions")
guards = re.findall(r"if \((.*?)\) \{ [^{}]*?return false \}", b.split("return true }", 1)[1])
guard(
    b,
    "lto_static_format",
    " || ".join(guards),
    ~And(lto, stat, ios),
    "explicit LTO archive format requires static iOS LTO",
    {"IsLTOEnabled()": lto, "outputMode != OutputMode.STATIC_LIB": ~stat, "target.os != OSType.IOS": ~ios},
)


# Target grammar over interned strings. Unlisted spellings fall through.
b = act("ParseWasmTargetTriple")
sysname = field("sysname")
parts = Int("parts")
vendor = field("vendor")
validSys = member(sysname, "js wasi wasip1 wasip2 wasip3")
vendorOk = expr(one(b, r"let vendorOk = (.*?) if "), {"parts.size": parts, "parts[1]": vendor})
guard(
    b,
    "wasm_vendor_and_profile",
    b.guard("!vendorOk"),
    ~And(validSys, Or(parts == 2, And(parts == 3, vendor == tag("unknown")))),
    "optional unknown vendor with exactly one supported host profile",
    {"vendorOk": vendorOk, "sys": sysname},
    parts >= 2,
)
decoded = case_map(b, r'case "(\w+)" => OSType.(\w+)')
osType = lookup(sysname, decoded, tag(one(b, r"case _ => OSType.(\w+)")))
osText = case_map(tri("OSToString"), r'case OSType.(\w+) => "(\w+)"')
profile = lookup(osType, osText)
check(
    b,
    "wasm_profile_canonical",
    profile,
    lookup(osType, dict(osText, JS="wasi")),
    If(sysname == tag("wasip1"), tag("wasi"), sysname),
    "parse and serialize normalizes Preview 1 and preserves JS/P2/P3",
    "mislabel JS as WASI",
    validSys,
)
b = tri("IsWasiComponent")
arch = field("arch")
guard(
    b,
    "wasm_component_width",
    b.ret(),
    And(arch == tag("ArchType.WASM32"), member(sysname, "wasip2 wasip3")),
    "component predicate after OS normalization still requires wasm32",
    {
        "IsWasm()": expr(tri("IsWasm").ret(), {"arch": arch}),
        "os": osType,
        "OSType.WASIP2": tag("WASIP2"),
        "OSType.WASIP3": tag("WASIP3"),
    },
    validSys,
)
b = tri("ToTripleString")
jsTriple = one(b, r'OSType.JS\) \{ return "(.*?)"')
middle = one(b, r'ArchToString\(\) \+ "(.*?)" \+ OSToString')
archNames = case_map(tri("ArchToString"), r'case ArchType.(\w+) => "(\w+)"')
wasmArch = archNames[one(act("ParseWasmTargetTriple"), r"arch = ArchType.(\w+)")]
wasiMap = {k: wasmArch + middle + k for k in osText.values()}
render = If(osType == tag("JS"), tag(jsTriple), lookup(profile, wasiMap))
canonical = {
    "js": "wasm32-unknown-unknown",
    "wasi": "wasm32-unknown-wasi",
    "wasip1": "wasm32-unknown-wasi",
    "wasip2": "wasm32-unknown-wasip2",
    "wasip3": "wasm32-unknown-wasip3",
}
check(
    b,
    "wasm_backend_triple",
    render,
    lookup(profile, wasiMap),
    lookup(sysname, canonical),
    "JS selects LLVM unknown host and WASI retains normalized profile",
    "omit JS special case",
    validSys,
)
b = tri("GetEffectiveTripleString")
rewrite = case_map(b, r'triple == "([^"]+)"\) \{ return "([^"]+)"')
effective = lookup(render, rewrite, render)
check(
    b,
    "p3_codegen_downgrade",
    effective,
    render,
    lookup(sysname, dict(canonical, wasip3=canonical["wasip2"])),
    "P3 alone uses P2 for LLVM codegen",
    "drop P3 compatibility rewrite",
    validSys,
)
b = act("ParseTargetTriple")
archIn = field("archSpelling")


def aliases(s, kind):
    return {
        k: v
        for test, v in re.findall(r"if \(([^{}]+)\) \{ " + kind + r"\.(\w+) \}", s)
        for k in re.findall('"([^"]+)"', test)
    }


amap = aliases(b, "ArchType")
omap = aliases(b, "OSType")
nativeArch = lookup(archIn, amap)
renderArch = lookup(nativeArch, archNames)
nativeDomain = member(archIn, "x86_64 aarch64 arm64 arm unknown")
check(
    b,
    "arch_roundtrip",
    renderArch,
    lookup(lookup(archIn, dict(amap, arm64="ARM64")), archNames),
    If(archIn == tag("arm64"), tag("aarch64"), archIn),
    "architecture serialization coalesces arm64 and aarch64",
    "preserve arm64 enum instead",
    nativeDomain,
)
osIn, envIn = field("osSpelling"), field("envSpelling")
o = lookup(osIn, omap)
mingw = envIn == tag("mingw32")
android = Bool("androidPrefix")
guard(
    b,
    "target_environment_compatibility",
    b.guard("mingw32"),
    ~And(Implies(mingw, member(osIn, "windows w64")), Implies(android, osIn == tag("linux"))),
    "MinGW and Android require their corresponding OS families",
    {
        "envStr": envIn,
        "parsedOs": o,
        "OSType.WINDOWS": tag("WINDOWS"),
        "OSType.LINUX": tag("LINUX"),
        'StartsWith(envStr, "android")': android,
    },
    ~And(android, mingw),
)
api = Int("api")
guard(
    b,
    "android_version_range",
    b.guard("apiLevel <"),
    ~And(api >= 23, api <= 10000),
    "Android API accepts both inclusive boundaries",
    {"apiLevel": api},
    api >= 0,
    change=b.guard("apiLevel <").replace("< 23", "<= 23"),
)
b = tri("GetEffectiveTripleString")
gnu = one(act("ParseTargetTriple"), r'envStr == "mingw32"\) \{ parsedEnv = EnvironmentType.(\w+)')
gname = case_map(tri("EnvironmentToSimpleString"), r'case EnvironmentType.(\w+) => "(\w*)"')[gnu]
windows = lookup(lookup(o, osText), {k: "x86_64-" + k + "-" + gname for k in osText.values()})
check(
    b,
    "windows_gnu_effective",
    lookup(windows, rewrite, windows),
    windows,
    tag("x86_64-w64-mingw32"),
    "x86_64 windows and w64 GNU aliases reach MinGW linker prefix",
    "omit windows rewrite",
    member(osIn, "windows w64"),
)
ohos = lookup(renderArch, {a: a + "-linux-ohos" for a in archNames.values()})
check(
    b,
    "ohos_linker_prefix",
    lookup(ohos, rewrite, ohos),
    ohos,
    If(archIn == tag("arm"), tag("armv7a-linux-gnu"), tag("aarch64-linux-gnu")),
    "OHOS ARM targets select GNU cross tools with ARMv7 spelling",
    "use literal OHOS target",
    member(archIn, "arm arm64 aarch64"),
)
b = act("parseAppleTargetTriple")
apple = vendor == tag("apple")
appleform = And(
    ~expr(b.guard("parts.size <"), {"parts.size": parts, "parts[1]": vendor}),
    ~expr(b.guard("parts.size !="), {"parts.size": parts}),
)
check(
    b,
    "darwin_apple_arity",
    appleform,
    Or(appleform, And(apple, parts == 4)),
    And(apple, parts == 3),
    "Darwin Apple branch rejects a fourth environment field",
    "permit a simulator suffix",
    parts >= 2,
)
b = tri("IsMacOS")
guard(
    b,
    "apple_vendor_gate",
    b.ret(),
    And(apple, member(osIn, "darwin ios")),
    "OS alone cannot select the Apple family",
    {
        "vendor": vendor,
        "Vendor.APPLE": tag("apple"),
        "os": o,
        "OSType.DARWIN": tag("DARWIN"),
        "OSType.IOS": tag("IOS"),
    },
)
b = opt("SupportsNativeRuntimeABI")
s = (
    "("
    + one(b, r"let isSupportedArch = (.*?) let isNativeOS")
    + ") && ("
    + one(b, r"let isNativeOS = (.*?) return")
    + ")"
)
guard(
    b,
    "native_runtime_matrix",
    s,
    And(member(archIn, "arm64 aarch64 x86_64"), member(osIn, "linux darwin ios windows w64")),
    "parsed runtime ABI support is a product of supported architectures and hosts",
    {
        "target.arch": nativeArch,
        "target.os": o,
        **{"ArchType." + k: tag(k) for k in archNames},
        **{"OSType." + k: tag(k) for k in osText},
    },
    nativeDomain,
)
# Optimization level and policy propagation.
defs = Body("option/Options", "CreateOptionDefinitions")
flags = case_map(defs, r'OptionDefinition\("(-O\w)", ID.(OPTIMIZATION_\w+),')
b = act("ParseAction")
actions = case_map(
    b,
    r"id == ID.(OPTIMIZATION_\w+)\) \{ return handled\(success: opts.SetOptimizationLevel\(OptimizationLevel.(\w+)\)",
)
flag = field("flag")
decode = lookup(lookup(flag, flags), actions)
domain = member(flag, "-O0 -O1 -O2 -O3 -Os -Oz")
check(
    b,
    "opt_cli_dispatch",
    decode,
    lookup(lookup(flag, flags), dict(actions, OPTIMIZATION_Z="Os")),
    lookup(flag, {"-" + k: k for k in levs}),
    "six explicit -O spellings survive definition and action dispatch",
    "alias Oz to Os",
    domain,
)
ranks = {
    k: int(v)
    for k, v in re.findall(
        r"case OptimizationLevel.(\w+) => (\d+)", Body("option/OptionEnums", "enumIndex", 391)
    )
}


def rank(l):
    return lookup(l, ranks, IntVal(-1))


b = opt("SetOptimizationLevel")


def ge(l):
    return expr(
        b.guard("enumIndex"), {"enumIndex(level)": rank(l), "enumIndex(OptimizationLevel.O2)": ranks["O2"]}
    )


mask = "CONST_PROPAGATION LETC_FOLDING REF_FOLDING REF_TO_LETC REDUNDANT_RETURNS REDUNDANT_FUTURE FUNC_INLINING DEVIRTUALIZATION ARRAY_LAMBDA_OPT SROA_OPT SWITCH_OPT VALUE_RANGE_ANALYSIS REDUNDANT_LOAD"
names = re.findall(r"addOptimizationFlag\(selectedCHIROpts, OptimizationFlag.(\w+)\)", b)
need(b, "else { selectedCHIROpts.clear()")
prev = BitVec("selected", 16)
bits = sum(1 << mask.split().index(k) for k in set(names))


def update(l, m):
    return If(ge(l), m | bits, BitVecVal(0, 16))


high = member(decode, "O2 O3 Os Oz")
check(
    b,
    "opt_chir_selection",
    update(decode, prev),
    If(ge(decode), prev | bits, prev),
    If(high, prev | 8191, BitVecVal(0, 16)),
    "O2+ including size levels sets all 13 flags while O0/O1 clear previous selections",
    "omit the low-level clear",
    domain,
)
cov = Bool("coverage")
bp = opt("PerformPostActions")
need(bp, "if (enableCoverage) { if (optimizationLevel != OptimizationLevel.O0)")
reset = tag(one(bp, r"SetOptimizationLevel\(OptimizationLevel.(\w+)\)"))
check(
    bp,
    "opt_coverage_override",
    If(And(cov, decode != tag("O0")), update(reset, update(decode, prev)), update(decode, prev)),
    update(decode, prev),
    If(And(high, ~cov), prev | 8191, BitVecVal(0, 16)),
    "coverage normalization cancels high-level CHIR selection",
    "skip coverage override",
    domain,
)
b = opt("IsCHIROptimizationLevelOverO2")
disable = Bool("disable")
guard(
    b,
    "opt_chir_disable",
    b.ret(),
    And(~disable, high),
    "global CHIR disable dominates CLI rank",
    {
        "disableChirOpt": disable,
        "enumIndex(optimizationLevel)": rank(decode),
        "enumIndex(OptimizationLevel.O2)": ranks["O2"],
    },
    domain,
)
b = tool("GetEffectiveOptimizationLevel")
eff = If(
    expr(b.guard("disableBackendOpt"), {"driverOptions.disableBackendOpt": disable}),
    tag(one(b, r"\{ OptimizationLevel.(\w+) \}")),
    decode,
)
check(
    b,
    "opt_backend_disable",
    eff,
    decode,
    If(disable, tag("O0"), lookup(flag, {"-" + k: k for k in levs})),
    "backend opt override leaves frontend choice independent",
    "ignore backend override",
    domain,
)
b = tool("OPTSetOptimizationLevelOptions")
pairs = re.findall(r'case ([\w.| ]+) => "([^"]+)"', b)


def passes(prefix):
    return {
        k: v
        for keys, v in pairs
        if v.startswith(prefix)
        for k in re.findall(r"OptimizationLevel.(\w+)", keys)
    }


check(
    b,
    "opt_hosted_pipeline",
    lookup(eff, passes("cangjie")),
    lookup(eff, dict(passes("cangjie"), O1="cangjie-o1")),
    If(
        Or(disable, member(flag, "-O0 -O1")),
        tag("cangjie-o0"),
        lookup(flag, {"-" + k: "cangjie-" + k.lower() for k in levs[2:]}),
    ),
    "hosted O1 uses the O0 pass pipeline, size pipelines stay distinct",
    "use a separate O1 pass",
    domain,
)
prefix = one(b, r'"([^"]+)" \+ base')


def freeplan(w):
    return If(
        w, lookup(eff, {k: prefix + v for k, v in passes("module").items()}), lookup(eff, passes("module"))
    )


check(
    b,
    "opt_freestanding_wasm",
    freeplan(wasm),
    freeplan(~wasm),
    lookup(
        If(disable, tag("-O0"), flag),
        {
            "-" + k: If(
                wasm, tag(f"cj-wasm-lower-addrspace,module(default<{k}>)"), tag(f"module(default<{k}>)")
            )
            for k in levs
        },
    ),
    "freestanding Wasm prepends address-space lowering to default LLVM passes",
    "invert Wasm prefix gate",
    domain,
)
b = tool("LLCSetOptimizationLevelOptions")
size = expr(b.guard("OptimizationLevel.Os"), dict(env, level=eff))
check(
    b,
    "opt_llc_size",
    If(size, tag(one(b, r"level = OptimizationLevel.(\w+)")), eff),
    eff,
    If(disable, tag("O0"), If(member(flag, "-Os -Oz"), tag("O2"), decode)),
    "size pipelines share O2 machine code selection",
    "forward size levels to llc",
    domain,
)
b = cfg("ShouldOptimizeFrontendLoops")
guard(
    b,
    "opt_frontend_loop_width",
    b.ret(),
    And(~disable, member(level, "O2 O3"), ~member(arch, "ArchType.ARM32 ArchType.WASM32")),
    "frontend loop optimization needs speed modes and 64-bit pointers",
    dict(
        env,
        **{
            "options.optimizationLevel": level,
            "options.disableBackendOpt": disable,
            "options.target.IsWasm()": arch == tag("ArchType.WASM32"),
            "options.target.Is32BitPointer()": expr(tri("Is32BitPointer").ret(), {"arch": arch}),
        },
    ),
    member(level, levels),
)
b = cfg("CanUseTieredCGUOpt")
off = b.guard("opts.disableBackendOpt")
blockers = [
    "opts.disableBackendOpt",
    "opts.enableCoverage",
    "opts.EnableAsan()",
    "opts.EnableTsan()",
    "opts.EnableHwAsan()",
    "opts.enablePgoInstrGen",
    "opts.enablePgoInstrUse",
    "opts.IsLTOEnabled()",
]
pgo = BitVec("pgo", 8)
tierEnv = dict(
    env,
    **{
        k: Bool(k) for k in blockers + ["opts.optPassOptions.isEmpty()", "opts.sampleProfileFile.isEmpty()"]
    },
    **{"opts.optimizationLevel": level, "pgoAction": pgo},
)
tierSpec = And(
    member(level, "O2 O3"),
    *[~Bool(k) for k in blockers],
    Bool("opts.optPassOptions.isEmpty()"),
    Bool("opts.sampleProfileFile.isEmpty()"),
    pgo == 0,
)
guard(
    b,
    "opt_tier_exclusions",
    "!(" + off + ") && (" + b.ret() + ")",
    tierSpec,
    "tiering restricted to plain speed builds without profiling or instrumentation",
    tierEnv,
    member(level, levels),
)
tier = field("tier")
for n, desc in [("ResolveTieredPassPipeline", "pass pipeline"), ("ResolveTieredLlcOptFlag", "llc flag")]:
    b = cfg(n)
    guard(
        b,
        "tier_" + n,
        b.guard("CGUOptTier.Hot"),
        ~And(tier != tag("CGUOptTier.Hot"), tierSpec),
        "retain base " + desc + " on hot or excluded units",
        {
            "tier": tier,
            "CanUseTieredCGUOpt(opts)": And(
                ~expr(off, tierEnv), expr(cfg("CanUseTieredCGUOpt").ret(), tierEnv)
            ),
        },
        member(level, levels),
    )


# Diagnostics and remarks are separate routing decisions. Cross package
# callees in basic supply the schema version and serialization policy.
fmt = field("format")
vals = Body("option/Options", "optionValues")


def accepted(k):
    items = one(vals, r"case OptionValueKind." + k + r" => (.*?) case ")
    return member(fmt, " ".join(re.findall('value\\("([^"]+)"', items)))


b = act("parseDiagFormat")
parsed = lookup(fmt, case_map(b, r'value == "(\w+)"\) \{ opts.diagFormat = DiagFormat.(\w+)'))
check(
    b,
    "diag_grammar",
    And(accepted("DiagnosticValue"), parsed != tag("invalid")),
    parsed == tag("JSON"),
    member(fmt, "json default noColor"),
    "option table and parser agree on explicit diagnostic modes",
    "reject both text modes",
)
handler = Body("basic/DiagnosticEngine", "RegisterHandler", 1159)
routes = {
    k: ("jsonFormat: true" in v, "noColor: true" in v)
    for k, v in re.findall(
        r"case DiagFormat.(\w+) => RegisterHandler\(CompilerDiagnosticHandler\(this(.*?)\)\)", handler
    )
}
versions = [
    int(one(Body("basic/DiagnosticJsonFormatter", f), r'schema_version\\": (\d+)'))
    for f in ("structuredFields", "AssembleDiagnosticJsonString")
]
for entry, route in [
    ("driver", bridge("ExecuteFrontendPhase")),
    ("standalone", ft("ConfigureFrontendDiagnostics")),
]:
    mapping = case_map(route, r"case OptionDiagFormat.(\w+) => BasicDiagFormat.(\w+)")

    def emit(mapping, entry=entry):
        dest = lookup(parsed, mapping)
        if entry == "driver":
            return lookup(
                dest,
                {k: (versions[0] * 10 + versions[1] if j else 0) for k, (j, c) in routes.items()},
                IntVal(-1),
            )
        return lookup(dest, {k: int(j) * 2 + int(c) for k, (j, c) in routes.items()}, IntVal(-1))

    check(
        route,
        "diag_" + entry,
        emit(mapping),
        emit(dict(mapping, JSON="NO_COLOR")),
        If(
            fmt == tag("json"),
            22 if entry == "driver" else 3,
            If(And(fmt == tag("noColor"), entry == "standalone"), 1, 0),
        ),
        "envelope and entry both select v2 only in JSON"
        if entry == "driver"
        else "JSON implies colorless output, plain noColor does not enable JSON",
        "route JSON to noColor",
        accepted("DiagnosticValue"),
    )
b = ft("ExecuteCompile")
a = act("ParseAction")
enabled, path, explicit = B("remarks nonempty explicitFormat")
need(
    a,
    "opts.enableOptRemarks = true opts.optRemarksPath = arg.value",
    "ID.OPT_REMARKS_FORMAT) { opts.optRemarksFormat = arg.value return handled()",
)
need(
    b,
    "OptRemarks.Enable(opts.optRemarksPath, format: opts.optRemarksFormat)",
    "finally { OptRemarks.Flush() OptRemarks.Reset()",
)
active = ~expr(b.guard("!opts.enableOptRemarks"), {"opts.enableOptRemarks": enabled})
jsonmode = expr(
    one(Body("basic/OptRemarks", "Enable"), r"json = (.*?) enabled.store"),
    {"format": If(explicit, fmt, tag("")), "format.isEmpty()": ~explicit, "path.isEmpty()": ~path},
)
check(
    b,
    "remarks_format_precedence",
    And(active, jsonmode),
    And(active, Or(jsonmode, path)),
    And(enabled, If(explicit, fmt == tag("json"), path)),
    "explicit text overrides path default, format alone never enables remarks",
    "force JSON for any file",
    accepted("OptRemarksFormat"),
)
b = vals
check(
    b,
    "remarks_grammar",
    accepted("OptRemarksFormat"),
    accepted("DiagnosticValue"),
    Or(fmt == tag("text"), And(accepted("DiagnosticValue"), ~member(fmt, "noColor default"))),
    "remarks permit text/json independently of diagnostic vocabulary",
    "reuse diagnostic vocabulary",
)
b = ft("ExecuteCompile")
ops = re.findall(r"OptRemarks.(Enable|Flush|Reset)\(", b)
failure = Bool("compileThrows")


def lifecycle(actions, finallyBlock=True):
    live, flushed = BoolVal(False), BoolVal(False)
    for op in actions:
        if op == "Enable":
            live = active
        elif op == "Flush":
            flushed = And(live, Or(finallyBlock, ~failure))
        else:
            live = And(live, ~BoolVal(finallyBlock), failure)
    return If(live, 2, If(flushed, 1, 0))


check(
    b,
    "remarks_finally",
    lifecycle(ops),
    lifecycle(ops, False),
    If(enabled, 1, 0),
    "enabled invocations flush before reset including compile exceptions",
    "move cleanup to normal exit only",
)


# Darwin uses the vendor-bearing rendering, without a trailing environment.
b = tri("ToTripleString")
appleBody = one(b, r"if \(vendor == Vendor.APPLE\) \{ (.*?) return triple")
need(appleBody, 'ArchToString() + "-" + VendorToString() + "-" + OSToString()')
vendorText = case_map(tri("VendorToString"), r'case Vendor.(\w+) => "(\w+)"')
darwin = one(act("parseAppleTargetTriple"), r'parts\[2\] == "darwin"\) \{ (.*?) return true')
vendorName = vendorText[one(darwin, r"Vendor.(\w+)")]
osName = osText[one(darwin, r"OSType.(\w+)")]
suffix = expr(
    b.guard("env != EnvironmentType"),
    {"env": tag("EnvironmentType." + one(darwin, r"EnvironmentType.(\w+)"))},
)


def appleTriple(extra):
    return lookup(
        renderArch,
        {
            a: If(extra, tag(f"{a}-{vendorName}-{osName}-"), tag(f"{a}-{vendorName}-{osName}"))
            for a in archNames.values()
        },
    )


check(
    b,
    "darwin_canonical",
    appleTriple(suffix),
    appleTriple(~suffix),
    If(archIn == tag("x86_64"), tag("x86_64-apple-darwin"), tag("aarch64-apple-darwin")),
    "accepted Apple Darwin triples preserve vendor and omit unavailable environment",
    "append empty environment",
    member(archIn, "x86_64 aarch64 arm64"),
)
b = opt("PerformPostActions")
asyncRequested = Bool("asyncRequested")
p3body = one(b, r"if \(target.os == OSType.WASIP3\) \{ (.*?) \} else if \(wasmAsync")
auto = expr(one(p3body, r"wasmAsync = (\w+)"))
p3os = expr(b.guard("target.os == OSType.WASIP3"), {"target.os": osType, "OSType.WASIP3": tag("WASIP3")})
threadTest = expr(b.guard("wasmThreads"), {"wasmThreads": threads})
gate = If(p3os, ~threadTest, ~asyncRequested)
check(
    b,
    "p3_async_transition",
    And(gate, If(p3os, auto, asyncRequested)),
    And(gate, asyncRequested),
    And(sysname == tag("wasip3"), ~threads),
    "post-action supplies async on P3 and rejects threads or non-P3 async",
    "omit implicit async",
    validSys,
)
# Last assignment plus platform auto-enable. Include both explicit on/off
# spellings, unspecified state, and a default that may already be true.
first, second = field("firstSection"), field("secondSection")
base, platform = B("base suitablePlatform")
pairs = case_map(act("ParseAction"), r"if \(id == ID.(\w+)\) \{ opts.enableFuncSections = (\w+);")


def setting(x, old):
    return lookup(x, {k: BoolVal(v == "true") for k, v in pairs.items()}, old)


def seen(k):
    return Or(first == tag(k), second == tag(k))


explicit = setting(second, setting(first, base))


def automatic(s):
    return If(
        And(
            platform,
            expr(
                s,
                {
                    "argList.IsSpecified(ID.FUNC_SECTIONS)": seen("FUNC_SECTIONS"),
                    "argList.IsSpecified(ID.NO_FUNC_SECTIONS)": seen("NO_FUNC_SECTIONS"),
                },
            ),
        ),
        True,
        explicit,
    )


s = b.guard("IsSpecified(ID.FUNC_SECTIONS)")
check(
    b,
    "cli_function_sections_precedence",
    automatic(s),
    automatic(mutate(s)),
    If(
        member(second, "FUNC_SECTIONS NO_FUNC_SECTIONS"),
        second == tag("FUNC_SECTIONS"),
        If(
            member(first, "FUNC_SECTIONS NO_FUNC_SECTIONS"),
            first == tag("FUNC_SECTIONS"),
            Or(base, platform),
        ),
    ),
    "explicit section policy survives platform defaults, latest spelling wins",
    "let defaults override an explicit negative",
)
