"""Backend planning, link order, response encoding and job transitions."""

import re

from z3 import (
    UGE,
    UGT,
    ULE,
    ULT,
    And,
    BitVec,
    BitVecs,
    BitVecVal,
    Bool,
    BoolVal,
    Extract,
    If,
    Implies,
    Int,
    IntVal,
    LShR,
    Or,
    Sum,
    ZeroExt,
    substitute,
)

from engine import (
    B,
    Body,
    I,
    check,
    expr,
    field,
    finding,
    guard,
    lookup,
    member,
    mutate,
    need,
    one,
    source,
    split_top,
    tag,
)


def d(f, n, line=None):
    return Body("driver/" + f, n, line)


def tc(n):
    return d("ToolChain", n)


def gnu(n):
    return d("Gnu", n)


def wasm(n):
    return d("Wasm_CJNATIVE", n)


def back(n):
    return d("CJNATIVEBackend", n)


def job(n):
    return d("Job", n)


def rsp(n):
    return d("WindowsResponseFile", n)


def temp(n):
    return Body("option/TempFileManager", n)


def future(n, line=None):
    return d("ToolFuture", n, line)


# Fold search lists right to left to return the first executable.
b = tc("FindOptionalUserToolPath")
paths = re.findall(r"for \(path in ([\w.()]+)\)", b)
custom, user, sysroot, path = B("custom user sysroot path")
search = {
    "driverOptions.toolChainPaths": user,
    "ComputeBinPaths()": And(
        expr(b.guard("customizedSysroot"), {"driverOptions.customizedSysroot": custom}), sysroot
    ),
    "driverOptions.environment.paths": path,
}
find = Body("utils/FileUtil", "FindProgramByName")


def choose(seq):
    pick = IntVal(0)
    for k in reversed(seq):
        pick = If(search[k], paths.index(k) + 1, pick)
    return pick


check(
    b,
    "tool_user_search",
    choose(paths),
    choose(paths[::-1]),
    Sum(
        If(user, 1, 0),
        If(And(~user, custom, sysroot), 2, 0),
        If(And(~user, ~And(custom, sysroot), path), 3, 0),
    ),
    "explicit toolchain before customized sysroot before PATH",
    "reverse directory sequence",
)
exists, executable = B("exists executable")
guard(
    tc("FindToolPath"),
    "tool_executable_filter",
    find.guard("Access"),
    ~Or(~exists, ~executable),
    "basename lookup skips absent and non-executable files",
    {"FileExist(exePath)": exists, "Access(exePath, FileMode.FM_EXE)": executable},
)
b = gnu("PrepareDependencyPath")
bundled, other, lto, hw = B("bundled fallback lto hwAsan")
ar = one(b, r"if \((!userToolDirAr.*?)\) \{ arPath")
ar2 = one(b, r"else if \((!llvmArPath.*?)\) \{ arPath")
e = {"userToolDirAr.isEmpty()": ~user, "llvmArPath.isEmpty()": ~bundled}


def arplan(cond):
    return If(expr(cond, e), 1, If(expr(ar2, e), 2, If(other, 3, 0)))


check(
    b,
    "gnu_ar_preference",
    arplan(ar),
    arplan(mutate(ar)),
    If(user, 1, If(bundled, 2, If(other, 3, 0))),
    "explicit archiver overrides LLVM and general fallback",
    "invert user archiver hit",
)
force = b.guard("IsLTOEnabled")
e = {"driverOptions.IsLTOEnabled()": lto, "driverOptions.EnableHwAsan()": hw}
need(b, "ldPath = FindCangjieLLVMToolPath(ToolName(ToolID.LLD))", "if (ldPath.isEmpty()) { return false")


def linker(cond):
    return If(expr(cond, e), bundled, Or(user, bundled, other))


check(
    b,
    "gnu_special_linker",
    linker(force),
    linker(mutate(force)),
    Or(bundled, And(~lto, ~hw, Or(user, other))),
    "LTO and HWASan cannot fall through to external ld",
    "require both to force lld",
)
b = back("ResolveCompilerTools")
opt, llc, plugin = B("opt llc plugin")
miss = " || ".join(re.findall(r"if \(([^{}]+)\) \{ eprintln", b))
guard(
    b,
    "backend_required_tools",
    miss,
    ~And(opt, llc, plugin),
    "opt, llc and pass plugin form a single dependency barrier",
    {"optPath.isEmpty()": ~opt, "llcPath.isEmpty()": ~llc, "FileUtil.FileExist(passPluginPath)": plugin},
)
b = back("PrepareDependencyPath")
foreign, unstreamed, resolve = B("foreign unstreamed resolve")
need(
    b,
    "!driverOptions.bcInputFiles.isEmpty() || driverOptions.frontendOutputFiles.any({ file => !driver.streamObjects.contains(file.filePath) })",
)
s = one(b, r"let needsCompilerTools = (.*?) if \(")


def missing(s):
    needs = expr(
        s,
        {
            "driverOptions.bcInputFiles.isEmpty()": ~foreign,
            "driverOptions.frontendOutputFiles.any({ file => !driver.streamObjects.contains(file.filePath) })": unstreamed,
        },
    )
    return expr(
        b.guard("needsCompilerTools"), {"needsCompilerTools": needs, "ResolveCompilerTools()": resolve}
    )


check(
    b,
    "backend_stream_bypass",
    missing(s),
    missing(mutate(s)),
    ~Or(resolve, And(~foreign, ~unstreamed)),
    "foreign or unstreamed bitcode requires successful external tool resolution",
    "require both input classes",
)
b = wasm("PrepareDependencyPath")
ld, ar, component, wasi, libc, ready = B("ld ar component wasi libc prepared")
mode = field("output")
e = {
    "ldPath.isEmpty()": ~ld,
    "llvmArPath.isEmpty()": ~ar,
    "driverOptions.target.IsWasiComponent()": component,
    "driverOptions.outputMode": mode,
    "driverOptions.target.os == OSType.WASI": wasi,
    'FileUtil.FileExist(FileUtil.JoinPath(WasiSysrootLibPath(), "libc.a"))': libc,
}
link = member(mode, "OutputMode.EXECUTABLE OutputMode.SHARED_LIB")
guard(
    b,
    "wasm_bundled_pair",
    b.guard("ldPath.isEmpty()"),
    ~And(ld, ar),
    "wasm-ld and llvm-ar mandatory even when objcopy is absent",
    e,
)
guard(
    b,
    "wasm_component_prepare",
    b.guard("IsWasiComponent"),
    If(component, link, False),
    "component preparation only on final links",
    e,
)
guard(
    b,
    "wasi_libc_probe",
    b.guard("OSType.WASI"),
    ~Implies(And(link, wasi), libc),
    "Preview 1 final links require pinned libc",
    e,
)
b = gnu("UsesBundledArchiver")
empty, cross, explicit, objs = B("empty cross explicit objs")
guard(
    b,
    "archiver_fastpath",
    b.guard("llvmArPath"),
    ~And(bundled, ~empty, ~cross, ~lto, ~explicit, ~objs),
    "direct bundled shortcut restricted to native generated inputs before foreign scan",
    {
        "llvmArPath.isEmpty()": ~bundled,
        "objFiles.isEmpty()": empty,
        "driverOptions.IsCrossCompiling()": cross,
        "driverOptions.IsLTOEnabled()": lto,
        "driverOptions.toolChainPaths.isEmpty()": ~explicit,
        "driverOptions.inputObjs.isEmpty()": ~objs,
    },
)
b = gnu("ProcessGeneration")
n = Int("partitions")
guard(
    b,
    "gnu_partial_link",
    b.guard("codegenOutputBCNum"),
    And(mode == tag("OutputMode.OBJ"), n >= 2),
    "only multi-partition object output invokes partial linking",
    {"codegenOutputBCNum": n, "driverOptions.outputMode": mode},
    n >= 0,
    change=b.guard("codegenOutputBCNum").replace("> 1", ">= 1"),
)
b = gnu("FinishGeneration")
cases = re.findall(r"if \(driverOptions.outputMode == OutputMode.(\w+)\) \{ (?:return )?(\w+)\(", b)
route = lookup(mode, {"OutputMode." + k: v for k, v in cases}, tag(one(b, r"return (\w+)\(objFiles\) \}$")))
check(
    b,
    "gnu_output_route",
    route,
    If(link, tag("GenerateArchiveTool"), route),
    If(
        link,
        tag("GenerateLinking"),
        If(mode == tag("OutputMode.OBJ"), tag("GenerateObjTool"), tag("GenerateArchiveTool")),
    ),
    "exe and dylib link, staticlib archives, obj copies",
    "archive linked outputs",
    Or(link, member(mode, "OutputMode.OBJ OutputMode.STATIC_LIB")),
)
b = tc("GetOutputFileInfo")
mapping = dict(re.findall(r"case (OutputMode.\w+) => TempFileKind.(\w+)", b))
macro = Bool("macro")
# Relate action spelling directly to driver file naming.
spelling = field("spelling")
parsed = dict(
    re.findall(
        r'value == "(\w+)"\) \{ opts.outputMode = (OutputMode.\w+)',
        Body("option/OptionAction", "parseOutputType"),
    )
)
modeByName = lookup(spelling, parsed)
kind = lookup(modeByName, mapping)
check(
    b,
    "artifact_kind_dispatch",
    If(
        expr(b.guard("compileMacroPackage"), {"driverOptions.compileMacroPackage": macro}),
        tag(one(b, r"compileMacroPackage\) \{ TempFileKind.(\w+)")),
        kind,
    ),
    kind,
    If(
        macro,
        tag("O_MACRO"),
        lookup(
            spelling,
            {
                "exe": "O_EXE",
                "dylib": "O_DYLIB",
                "staticlib": "O_STATICLIB",
                "chir": "O_CHIR",
                "cjo": "O_CJO",
                "obj": "O_OBJ",
            },
        ),
    ),
    "macro naming takes precedence over the ordinary output suffix table",
    "ignore macro override",
    member(spelling, "exe staticlib dylib chir cjo obj"),
)
b = back("ProcessGenerationOfNormalCompile")
nc = back("ProcessGenerationOfIncrementalNoChangeCompile")
emit, ios = B("emit ios")
e = {
    "driverOptions.outputMode": mode,
    "driverOptions.ShouldEmitStaticLibInLTO()": emit,
    "driverOptions.target.os == OSType.IOS": ios,
}
stop = b.guard("STATIC_LIB")
guard(
    b,
    "lto_static_stop",
    stop,
    If(And(emit, ios), False, mode == tag("OutputMode.STATIC_LIB")),
    "only native iOS archive emission bypasses static LTO early return",
    e,
)
freshStop = expr(stop, e)
replayStop = nc.guard("STATIC_LIB")
check(
    nc,
    "lto_replay_parity",
    And(lto, ~expr(replayStop, e)),
    And(lto, ~expr(mutate(replayStop), e)),
    And(lto, Or(mode != tag("OutputMode.STATIC_LIB"), And(ios, emit)), ~freshStop),
    "fresh and unchanged LTO requests agree on handoff to toolchain",
    "change replay guard to disjunction",
)
b = back("GeneratePreprocessTools")
guard(
    b,
    "lto_final_opt_bc",
    b.guard("STATIC_LIB"),
    And(lto, mode == tag("OutputMode.STATIC_LIB"), ~emit),
    "prelink bitcode is final only for a non-native LTO archive",
    dict(e, **{"driverOptions.IsLTOEnabled()": lto}),
)
b = back("ChainCompileAfterPreprocess")
save = Bool("assembly")
kids = re.findall(r"preprocessBatch\[idx\].successors.add\((\w+)\[idx\]\)", b)


def childset(kids):
    return Sum(
        [If(save if k == "assemblyBatch" else True, 2 if k == "assemblyBatch" else 1, 0) for k in kids]
    )


check(
    b,
    "backend_successor_fanout",
    childset(kids),
    childset(kids[:-1]),
    If(save, 3, 1),
    "every opt partition feeds matching compile and optional assembly consumers",
    "lose assembly successor",
)
b = d("Backend", "Generate")
directory, cjo = B("directory cjoSuffix")
guard(
    b,
    "backend_cjo_collision",
    b.guard("GetFileExtension"),
    ~Implies(cjo, directory),
    "a cjo suffix is permitted on directories only",
    {
        "FileUtil.IsDir(driverOptions.output)": directory,
        'FileUtil.GetFileExtension(driverOptions.output) == "cjo"': cjo,
    },
)
b = d("DriverOptions", "PerformPostActions")
rel, linux, strip, bb, iswasm = B("rel linux strip bb wasm")
e = {
    "emitRelocs": rel,
    "target.os != OSType.LINUX": ~linux,
    "stripSymbolTable": strip,
    "outputMode": mode,
    "enableBasicBlockAddressMap": bb,
    "target.IsWasm()": iswasm,
}
guard(
    b,
    "relocs_elf_domain",
    b.guard("emitRelocs"),
    ~Implies(rel, And(linux, ~strip, link)),
    "relocation records require unstripped ELF final output",
    e,
)
guard(
    b,
    "bbmap_target",
    b.guard("enableBasicBlock"),
    ~Implies(bb, And(linux, ~iswasm)),
    "basic block maps require native Linux",
    e,
)
b = d("DriverOptions", "CheckSanitizerRPath")
sr, san, rr = B("sanRpath sanitizer runtimeRpath")
gs = re.findall(r"if \(([^{}]+?)\) \{", b)
e = {"sanitizerEnableRpath": sr, "EnableSanitizer()": san, "useRuntimeRpath": rr}
guard(
    b,
    "sanitizer_rpath_conflict",
    gs[0] + " || !(" + gs[1] + " || " + gs[2] + ")",
    Implies(sr, And(san, ~rr)),
    "sanitizer rpath implies sanitizing without runtime rpath",
    e,
)
# Stable sort on unsigned CLI ordinals including repeated --link-options.
b = tc("CompareInputOrderTuples")
left, right = BitVecs("left right", 64)
less = {"<": ULT, ">": UGT, "<=": ULE, ">=": UGE}
arms = re.findall(r"left\[1\] ([<>]+) right\[1\]\) \{ return Ordering.(\w+)", b)


def compare(arms):
    v = IntVal(0)
    for op, kind in reversed(arms):
        v = If(less[op](left, right), -1 if kind == "LT" else 1, v)
    return v


check(
    b,
    "link_unsigned_order",
    compare(arms),
    compare([(">", arms[0][1]), arms[1]]),
    If(left == right, 0, If(UGT(right, left), -1, 1)),
    "three-way order on UInt64 input indices",
    "reverse first comparator",
)
b = tc("SortInputlibraryFileAndAppend")
stable = expr(one(b, r"stable: (\w+)"))
swap = Or(compare(arms) > 0, And(compare(arms) == 0, ~stable))
check(
    b,
    "link_stable_ties",
    swap,
    compare(arms) >= 0,
    UGT(left, right),
    "equal-position argument fragments retain original order",
    "unstable tie reversal",
)
b = tc("AppendLinkOptionsFromInput")
idx = one(b, r"add\(\(part, (.*?)\)\)")
need(b, "if (!part.isEmpty())")
count = BitVec("nonemptyParts", 64)
check(
    b,
    "link_fragment_ordinal",
    ULT({"item.index": left}[idx], right),
    ULT(left + count, right),
    BoolVal(True),
    "split fragments inherit original ordinal without consuming adjacent indices",
    "advance index for each fragment",
    And(UGT(count, 0), ULT(count, 8), ULT(left, right)),
)
b = wasm("GenerateLinking")
need(b, '"libcangjie-runtime.a"', 'tool.AppendArg("-lc")')
js, free, threads, debug, strip = B("js free threads debug strip")
e = {
    "js": js,
    "driverOptions.freestanding": free,
    "driverOptions.wasmThreads": threads,
    "driverOptions.enableCompileDebug": debug,
    "driverOptions.stripSymbolTable": strip,
    "driverOptions.outputMode": mode,
}
early, late = re.findall(r"tool.AppendArgIf\(([^,]+), runtimeLib\)", b)
# Offsets in the extracted append sequence; user inputs contribute arbitrary
# width, including explicit libc. Standard archive closure may also be empty.
events = re.findall(
    r'tool.AppendArgIf\([^,]+, runtimeLib\)|SortInputlibraryFileAndAppend|AppendSortedLinkOrderedSet|tool.AppendArg\("-lc"\)',
    b,
)
users, std, lc = I("users std libcIndex")


def positions(seq):
    at = IntVal(0)
    pos = {}
    for op in seq:
        pos[op] = at
        if op.startswith("Sort"):
            at += users
        elif op.startswith("AppendSorted"):
            at += If(free, 0, std)
        elif "runtimeLib" in op:
            cond = one(op, r"If\((.*?),")
            at += If(And(~free, expr(cond, e)), 1, 0)
    return pos


run, libs = [x for x in events if "runtimeLib" in x]
inputs, archives, end = [x for x in events if "runtimeLib" not in x]
p = positions(events)
bad = positions([inputs, run, archives, libs, end])
check(
    b,
    "js_runtime_before_user_libc",
    p[run] < p[inputs] + lc,
    bad[run] < bad[inputs] + lc,
    BoolVal(True),
    "hosted JS runtime precedes even an explicit -lc among arbitrary inputs",
    "move runtime after user arguments",
    And(js, ~free, lc >= 0, lc < users, std >= 0),
)
bad = positions([end, run, inputs, archives, libs])
check(
    b,
    "js_runtime_before_default_libc",
    p[run] < p[end],
    bad[run] < bad[end],
    BoolVal(True),
    "unthreaded hosted JS runtime precedes implicit libc for any closure size",
    "emit implicit libc first",
    And(js, ~threads, ~free, users >= 0, std >= 0),
)
check(
    b,
    "wasm_runtime_multiplicity",
    If(expr(early, e), 1, 0) + If(And(~free, expr(late, e)), 1, 0),
    If(expr(early, e), 1, 0) + If(~free, 1, 0),
    If(free, 0, 1),
    "hosted JS and WASI select exactly one runtime slot, freestanding selects none",
    "make second runtime unconditional in hosted block",
)
lib = b.guard("js && driverOptions.wasmThreads")
guard(
    b,
    "wasm_thread_libc",
    lib,
    ~Or(~js, ~threads),
    "outside component links only threaded JS gets the runtime-local libc",
    e,
)
guard(
    b,
    "wasm_no_entry",
    b.guard("js || driverOptions.outputMode"),
    ~And(~js, mode == tag("OutputMode.EXECUTABLE")),
    "crt1-command is confined to non-JS commands",
    e,
    link,
)
for name, flag, policy in [
    ("strip", "--strip-all", ~And(debug, ~strip)),
    ("compress", "--compress-relocations", ~Or(debug, threads)),
]:
    guard(
        b,
        "wasm_" + name,
        one(b, r'AppendArgIf\(([^,]+), "' + flag + '"'),
        policy,
        "Wasm " + flag + " respects debug and runtime policy",
        e,
    )


# Windows CRT run-length transducer. Lengths are mathematical integers
# restricted to representable output runs. Quote parity controls tokenization.
b = rsp("WindowsLinkerNeedsResponseFile")
threshold = int(one(source(b.anchor["file"])[0], r"WINDOWS_LINKER_RSP_THRESHOLD: Int64 = (\d+)"))
name = field("basename")
n = Int("directBytes")
tools = "ld.lld llvm-ar wasm-ld ld64.lld"
allowed = member(name, tools + " " + " ".join(t + ".exe" for t in tools.split()))
guard(
    b,
    "rsp_tool_threshold",
    b.ret(),
    And(n >= 32000, allowed),
    "normalized supported tool names switch at 32000 bytes inclusive",
    {"name": name, "commandLength": n, "WINDOWS_LINKER_RSP_THRESHOLD": threshold},
    n >= 0,
    change=b.ret().replace(">=", ">"),
)
b = rsp("AppendWindowsQuotedArgument")
m, k, tail = map(
    int, re.search(r"\{ (\d+) \* backslashes \+ (\d+) \} else .*?0\.\.\((\d+) \* backslashes", b).groups()
)
r = Int("slashes")
bounded = And(r >= 0, r < 2**62)


def decode(count):
    return And(count / 2 == r, count % 2 == 1)


check(
    b,
    "rsp_literal_quote",
    decode(m * r + k),
    decode(m * r),
    BoolVal(True),
    "CRT recovers all slashes and an escaped literal quote",
    "lose odd escape",
    bounded,
)
check(
    b,
    "rsp_closing_quote",
    And(tail * r / 2 == r, (tail * r) % 2 == 0),
    And(r / 2 == r, r % 2 == 0),
    BoolVal(True),
    "trailing slashes round trip without escaping the closing quote",
    "leave final run undoubled",
    bounded,
)
byte = BitVec("byte", 8)
raw = source(b.anchor["file"])[0]
q = int(one(raw, r"WINDOWS_QUOTE: UInt8 = (0x\w+)u8"), 16)
slash = int(one(raw, r"WINDOWS_BACKSLASH: UInt8 = (0x\w+)u8"), 16)
need(b, "backslashes++ continue", "else { backslashes }", "out.add(byte) backslashes = 0")
check(
    b,
    "rsp_pending_run",
    If(byte == slash, r + 1, 0),
    If(byte == slash, r + 1, r),
    If(byte != 92, 0, 1 + r),
    "ordinary bytes flush and reset the run, backslash alone extends it",
    "retain flushed slash count",
    bounded,
)
b = rsp("SerializeWindowsResponseFile")
start = int(one(b, r"for \(i in (\d+)\.\."))
argc = Int("argc")
noargs = expr(b.guard("arguments.size"), {"arguments.size": argc})
check(
    b,
    "rsp_payload_cardinality",
    If(noargs, 0, argc - start),
    If(noargs, 0, argc - start + 1),
    If(argc > 0, argc - 1, 0),
    "exclude program from payload with empty and singleton argv handled",
    "start at argv zero",
    argc >= 0,
)
b = rsp("BuildWindowsCommandLine")
idx = Int("index")
guard(
    b,
    "rsp_direct_separator",
    b.guard("i !="),
    idx > 0,
    "one separator before each noninitial quoted argument",
    {"i": idx},
    And(idx >= 0, idx < argc),
)
b = rsp("PrepareWindowsToolCommandLine")
created = Bool("created")
use = expr(
    b.guard("arguments.isEmpty"),
    {
        "arguments.isEmpty()": argc == 0,
        "WindowsLinkerNeedsResponseFile(arguments[0], direct.size)": And(n >= threshold, allowed),
    },
)
nonempty = expr(b.guard("body.isEmpty"), {"body.isEmpty()": noargs})
need(
    b,
    "if (let Some(path) <- TempFileManager.Instance().CreateResponseFile(body))",
    '[arguments[0], "@" + path]',
    "return direct",
)
check(
    b,
    "rsp_launch_fallback",
    And(use, nonempty, created),
    And(use, nonempty),
    And(allowed, n >= 32000, argc >= 2, created),
    "replace argv by program and @path only after a successful nonempty write",
    "ignore response creation failure",
    argc >= 0,
)
b = temp("CreateResponseFile")
deleted, hasDir, saveTemps, written = B("deleted tempdir saveTemps written")
ok = ~expr(b.guard("tempDir"), {"tempDir.isEmpty()": ~hasDir, "IsDeleted()": deleted})
record = expr(b.guard("saveTemps"), {"opts.saveTemps": saveTemps})
registrations = re.findall(r"deletedFiles.add\(unsafe \{ LibC.mallocCString\((\w+)\)", b)
check(
    b,
    "rsp_tracking_pair",
    If(And(ok, written, record), len(registrations), 0),
    If(And(ok, written), len(registrations), 0),
    If(And(hasDir, ~deleted, written, ~saveTemps), 2, 0),
    "track both file and parent only for successful temporary outputs",
    "register preserved files too",
)
guard(
    b,
    "rsp_write_failure_cleanup",
    b.guard("directory.isEmpty"),
    hasDir,
    "catch removes the new directory if creation had completed",
    {"directory.isEmpty()": ~hasDir},
)
b = temp("DeleteTempFiles")
n = Int("trackingSize")
start = int(one(b, r"idx = deletedFiles.size - (\d+)"))
stop = int(one(b, r"if \(idx == (\d+)\)"))
need(b, "idx--", "deletedFiles.clear() deleteState.store(DELETED)")
check(
    b,
    "cleanup_reverse_index",
    And(n - start >= 0, n - start < n, n - start == n - 1),
    And(n - start + 1 >= 0, n - start + 1 < n, n - start + 1 == n - 1),
    BoolVal(True),
    "top of deletion stack always addresses last tracked entry",
    "initialize one past end",
    n > 0,
)
check(
    b,
    "cleanup_rsp_child_first",
    If(n - start > stop, tag(registrations[-1]), tag(registrations[0])),
    If(n - start > stop, tag(registrations[0]), tag(registrations[-1])),
    tag("path"),
    "LIFO removes response file before its directory",
    "reverse registration order",
    n == 2,
)
b = temp("DeleteTempFilesSignalSafe")
i = Int("remaining")
delta = int(one(b, r"deletedFiles\[i - (\d+)\]"))
test = expr(b.guard("i >"), {"i": i})
check(
    b,
    "cleanup_signal_bounds",
    Implies(test, And(i - delta >= 0, i - delta < n)),
    Implies(i >= 0, And(i - delta >= 0, i - delta < n)),
    BoolVal(True),
    "signal cleanup has an in-range predecessor on every iteration",
    "allow an empty list step",
    And(i >= 0, i <= n),
)
# Atomic exchange overwrites DELETED even when the losing caller returns.
state = {
    k: int(v)
    for k, v in re.findall(
        r"let (NOT_DELETED|DELETING|DELETED): UInt8 = (\d+)u8", source(b.anchor["file"])[0]
    )
}
old = BitVec("old", 8)


def second_delete(b):
    after = BitVecVal(state[one(b, r"deleteState.swap\((\w+)\)")], 8)
    need(temp("IsDeleted"), "if (deleteState.load() == DELETING)", "count--", "return true }")
    skip = expr(
        b.guard("deleteState.swap"),
        {
            "deleteState.swap(DELETING)": old,
            "NOT_DELETED": state["NOT_DELETED"],
            "IsDeleted()": after != state["NOT_DELETED"],
        },
    )
    return If(skip, after, BitVecVal(state["DELETED"], 8))


for fn in ("DeleteTempFiles", "DeleteTempFilesSignalSafe"):
    after = second_delete(temp(fn))
    finding(fn, [old == state["DELETED"], after != old], prior=old, after=after)
b = d("Main", "RunDriverMain")
original, first, second, third = B("original tempFailure runtimeFailure diagnosticFailure")
need(b, "finally { var cleanupFailure", "DeleteTempFiles()", "CloseRuntime()", "diag.close()")
guardThrow = expr(b.guard("!failed"), {"failed": original})


def precedence(throw):
    cleanup = IntVal(0)
    for j, f in enumerate((first, second, third), 1):
        cleanup = If(And(f, cleanup == 0), j, cleanup)
    return If(And(throw, cleanup != 0), cleanup, If(original, 4, 0))


check(
    b,
    "cleanup_failure_precedence",
    precedence(guardThrow),
    precedence(True),
    If(original, 4, If(first, 1, If(second, 2, If(third, 3, 0)))),
    "original exception dominates the first cleanup failure",
    "rethrow cleanup error unconditionally",
)
# Admission and completion. A terminal poll removes a task, not a command
# string. Observations of a completed future are sticky.
b = job("RecordFinishedTool")
st = field("state")
running, failed, success = [tag("ToolFutureState." + k) for k in ("RUNNING", "FAILED", "SUCCESS")]
terminal = st != running
states = Or(st == running, st == failed, st == success)
budget = Bool("budget")
branches = re.findall(
    r"if \(state == ToolFutureState.(\w+)\) \{ (.*?)finishedCommands.add\(command\)(.*?) \}", b
)


def event(cond):
    return Or(*[st == tag("ToolFutureState." + k) for k, x, y in branches if cond(x + y)])


done = event(lambda t: True)
succeeded = event(lambda t: "succeeded.add" in t)
error = event(lambda t: "return false" in t)
check(
    b,
    "job_terminal_partition",
    done,
    succeeded,
    terminal,
    "only terminal states retire command ids",
    "forget failed ids",
    states,
)
check(
    b,
    "job_successor_release",
    succeeded,
    done,
    And(terminal, ~error),
    "only successful terminal tasks unlock successors",
    "schedule after failure too",
    states,
)
released = And(
    event(lambda s: "Semaphore.Get().Release()" in s),
    expr(b.guard("IsEnabled"), {"ConcurrencyBudget.Get().IsEnabled()": budget}),
)
check(
    b,
    "job_legacy_tokens",
    released,
    done,
    And(~budget, terminal),
    "legacy semaphore returned on success and failure only without leases",
    "release legacy token in budget mode",
    states,
)
b = future("SyncFromInner")
s = b.guard("released")
need(b, "released = true lease.Release()")


def poll(g):
    seen = BoolVal(False)
    count = IntVal(0)
    for val in (running, st, st):
        emit = expr(g, {"state": val, "released": seen})
        count += If(emit, 1, 0)
        seen = Or(seen, emit)
    return count


check(
    b,
    "job_lease_exactly_once",
    poll(s),
    poll(s.split(" &&")[0]),
    If(terminal, 1, 0),
    "RUNNING then two identical observations release at most one lease",
    "drop released latch",
    states,
)
b = job("CheckExecuteResult")
live, finished = I("live finished")
early = Bool("returnEarly")
pre = And(live >= 1, finished >= 0, finished <= live)
guard(
    b,
    "job_wait_any_progress",
    b.guard("returnIfAny"),
    And(early, finished > 0),
    "wait-any returns only on strict checklist shrink",
    {"returnIfAnyToolFinished": early, "totalTasks": live, "checklist.size": live - finished},
    pre,
)
guard(
    b,
    "job_idle_wait",
    b.guard("finishedCommands.isEmpty"),
    finished == 0,
    "block on a wakeup only if this positive-size iteration made no progress",
    {"checklist.isEmpty()": live == finished, "finishedCommands.isEmpty()": finished == 0},
    pre,
    change=b.guard("finishedCommands.isEmpty").replace("&&", "||"),
)
b = job("ExecuteBatch")
hasLease, ok = B("lease success")
tokens, pending, nextId, new = I("tokens pending cursor newSuccessors")
blocked = b.guard("budget.IsEnabled() &&")
e = {"budget.IsEnabled()": budget, "lease.isNone()": ~hasLease, "Semaphore.Get().GetCount()": tokens}
guard(
    b,
    "job_admission_mux",
    blocked,
    ~If(budget, hasLease, tokens > 0),
    "choose exactly one admission authority",
    e,
    tokens >= 0,
)
stop = b.guard("!success ||")
need(b, "pending.add(successor, at: next)", "succeeded.clear() if (!success")


def end(count):
    return expr(
        stop, {"success": ok, "next": nextId, "pending.size": count, "childWorkers.isEmpty()": live == 0}
    )


check(
    b,
    "job_last_successor",
    end(pending + new),
    end(pending),
    Or(~ok, And(live == 0, nextId == pending, new == 0)),
    "publish successors before deciding the running set is exhausted",
    "check empty before publishing",
    And(new >= 0, nextId >= 0, pending >= nextId, live >= 0),
)
task = BitVec("taskId", 64)
need(b, "childWorkers[taskId] = future runningTools[taskId] = command taskId++")
inc = b.count("taskId++")
check(
    b,
    "job_duplicate_commands",
    UGT(task + inc, task),
    UGT(task + inc - 1, task),
    BoolVal(True),
    "two successful admissions have distinct increasing ids even for equal commands",
    "omit id advance",
    ULT(task, 2**63 - 1),
)
drain = Bool("drainOK")
join = one(b, r"finally \{ success = (.*?) \}")
guard(
    b,
    "job_failure_drain",
    join,
    ~Or(~drain, ~ok),
    "final draining cannot revive a failed spawn or hide a child failure",
    {"success": ok, "CheckExecuteResult(childWorkers, runningTools, this)": drain},
)
# Short-circuit evaluation order matters even though conjunction commutes.
need(
    job("CheckExecuteResult"),
    "returnIfAnyToolFinished!: Bool = false",
    "while (!checklist.isEmpty())",
    "checklist.remove(command)",
)


def outstanding(expression):
    first = split_top(expression, ("&&",))[0]
    didJoin = BoolVal(first.startswith("CheckExecuteResult(")) | ok
    return If(didJoin, 0, live)


check(
    b,
    "job_join_before_cleanup",
    outstanding(join),
    outstanding("success && CheckExecuteResult(childWorkers, runningTools, this)"),
    IntVal(0),
    "on normal return from the final wait no earlier failure can short-circuit child draining",
    "test success before compulsory join",
    live >= 0,
)
# A pair of completions observed by one poll releases one legacy permit
# per retired id, regardless of which (if either) is a failure.
st2 = field("secondState")


def retire2(condition):
    return If(condition, 1, 0) + If(substitute(condition, (st, st2)), 1, 0)


outstandingCount = 2 - retire2(done)
check(
    job("CheckExecuteResult"),
    "job_poll_conservation",
    outstandingCount + retire2(released),
    outstandingCount + retire2(succeeded),
    IntVal(2),
    "two-task unbudgeted poll conserves live ids plus returned permits",
    "credit only successful completions",
    And(~budget, states, substitute(states, (st, st2))),
)
b = d("Tool", "RunImpl", 467)
rc = BitVec("spawnStatus", 32)
need(b, "FreeCStringList(allocatedStrings) if (spawnStatus != 0) { ReleaseFailedAdmission(lease)")
guard(
    b,
    "job_spawn_refund",
    b.guard("spawnStatus"),
    Or(rc < 0, rc > 0),
    "all nonzero native launch statuses refund admission",
    {"spawnStatus": rc},
    change="spawnStatus < 0",
)
b = future("FinalizeWait")
status = BitVec("status", 32)
sigmask = int(one(b, r"signalBits = status & (\w+)"), 16)
shift = int(one(b, r"status >> (\d+)"))
mask = int(one(b, r">> \d+\) & (\w+)"), 16)
normal = (status & sigmask) == 0
check(
    b,
    "posix_exit_status",
    LShR(status, shift) & mask,
    LShR(status, shift - 1) & mask,
    ZeroExt(24, Extract(15, 8, status)),
    "normal wait returns exactly the eight exit bits",
    "shift by seven",
    normal,
)
bias = int(one(b, r"Int64\((\d+) \+ signalBits"))
check(
    b,
    "posix_signal_status",
    (status & sigmask) + bias,
    (status & 255) + bias,
    ZeroExt(25, Extract(6, 0, status)) + 128,
    "signalled exit ignores the core dump bit",
    "include core flag in signal number",
    And(~normal, (status & 127) != 127),
)
b = future("Wait", 452)
eintr = Bool("eintr")
guard(
    b,
    "posix_retry_eintr",
    b.guard("waitResult >="),
    ~And(rc < 0, eintr),
    "blocking wait retries only interrupted negative returns",
    {"waitResult": rc, "WaitErrorNumber() != EINTR": ~eintr},
)
b = future("WaitWithTimeout")
state = field("wait")
guard(
    b,
    "windows_wait_error",
    b.guard("WAIT_FAILED"),
    ~And(state != tag("FAILED"), state != tag("ABANDONED")),
    "abandoned and failed waits close handles and fail before querying exit code",
    {"state": state, "WAIT_FAILED": tag("FAILED"), "WAIT_ABANDONED": tag("ABANDONED")},
)
