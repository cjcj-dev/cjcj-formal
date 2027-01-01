"""Compile selected Cangjie bodies in an isolated fixture, with no project writes."""

import shutil
from pathlib import Path
import os
import re
import subprocess

SDK = Path(os.getenv("CANGJIE_HOME", "sdk"))


def pipeline_fixture():
    """Use the production scheduler with logging stage implementations."""
    callbacks = """PluginLoad Parse ConditionCompile ImportPackage MacroExpand IncrementalScopeAnalysis Sema
        DesugarAfterSema GenericInstantiation OverflowStrategy Mangling CjoSaving CHIRCompilation
        CodeGen ResultsSaving""".split()
    stages = """LOAD_PLUGINS PARSE CONDITION_COMPILE IMPORT_PACKAGE MACRO_EXPAND AST_DIFF SEMA
        DESUGAR_AFTER_SEMA GENERIC_INSTANTIATION OVERFLOW_STRATEGY MANGLING SAVE_CJO CHIR CODEGEN
        SAVE_RESULTS COMPILE_STAGE_NUMBER""".split()
    return (
        """
public class CompilerInstance <: CompilerStages {
    let log = ArrayList<String>()
    var lowering = false
    var failure = -2
    prop plugins: CompilerInstance { get() { this } }
    prop invocation: CompilerInstance { get() { this } }
    prop globalOptions: CompilerInstance { get() { this } }
    prop diag: CompilerInstance { get() { this } }
    func close(): Unit { log.add("close") }
    func ReportErrorAndWarningCount(): Unit {}
    func NeedDumpASTToScreen(): Bool { false }
    func GetSourcePackages(): Int64 { 0 }
    func record(stage: Int64): Bool {
        log.add(stage.toString())
        return stage != failure
    }
    public func InitCompilerInstance(): Bool { record(-1) }
"""
        + "\n".join(
            f"    public func Perform{name}(): Bool {{ record({j}) }}"
            for j, name in enumerate(callbacks)
        )
        + """
}
func DumpASTToScreen(_: Int64): Unit {}
func checkStages(): Unit {
    let stops = ["""
        + ",".join("CompileStage." + s for s in stages)
        + """]
    for (end in stops) {
        for (lower in [false,true]) {
            for (i in 0..17) {
                let core = CompilerInstance()
                core.lowering = lower
                core.failure = i - 2
                let ok = RunCompileStages(core,core,end)
                println("run " + ok.toString() + " " + String.join(core.log.toArray(), delimiter: ","))
            }
        }
    }
}
"""
    )


def check_schedules(lines):
    for stop in range(16):
        for lower in (False, True):
            plan = [-1] + list(range(min(stop, 14) + 1))
            if lower and stop >= 11:
                plan = plan[:12] + [12, 11] + [k for k in plan if k > 12]
            for fail in range(-2, 15):
                successful = fail not in plan
                calls = plan if successful else plan[: plan.index(fail) + 1]
                want = f"run {str(successful).lower()} " + ",".join(map(str, calls)) + ",close"
                row = next(lines)
                if row != want:
                    raise AssertionError(
                        f"stop={stop} lower={lower} fail={fail} got {row}, expected {want}"
                    )
    print("[SOURCE] 544 stage traces agree, including failure cutoffs, lowering order and cleanup")


def fixture(read):
    def block(file, start, end=None):
        s = read(file)
        i = s.index(start)
        return s[i : s.index(end, i) if end else None] + "\n"

    sdk = "\n".join(
        re.sub(r"^(package|import) .*$", "", read("plugin/src/plugin/" + name + ".cj"), flags=re.M)
        for name in ("Model", "Hooks", "Ir", "PluginJson", "Runtime", "Wire")
    )
    enums = "option/src/OptionEnums.cj"
    action = "option/src/OptionAction.cj"
    table = "option/src/OptionTable.cj"
    cli = (
        block(enums, "public enum Kind", "public enum BackendType")
        + block(enums, "public func KindIndex", "public func enumIndex")
        + block("option/src/Options.cj", "private let EMPTY_VALUES")
        + block(table, "private func containsBackendValue", "    private func PrintInfo")
        + "}\n"
        + block(table, "private func containsGroup(")
    ).replace("OptionType", "CliOptionType")
    driver = "driver/src/DriverOptions.cj"
    support = "option/src/OptionSupport.cj"
    reader = "modules/src/CjoReader.cj"
    builder = (
        block("flatbuffers/src/NativeBuffer.cj", "foreign {", "// CHIR/Serializer/")
        + block("flatbuffers/src/FlatBufferBuilder.cj", "public type FlatBufferOffset")
        + block(reader, "extend Array<UInt8>", "    public func VerifyPackageBuffer")
        + block(reader, "    public func Indirect", "struct CjoFlatDecl")
        + block("modules/src/ModuleFormatSchema.cj", "const MF_DECL_VT_PLUGINMETA", "\n")
    )
    return (
        """import std.collection.*
import std.convert.*
import std.env.getStdOut
import std.core.Option as CoreOption
import std.sync.Mutex
import std.runtime.blackBox
import std.sort.sort
let CANGJIE_VISIBLE_OPTIONS_ONLY = false
func Warningln(_: String): Unit {}
func tr(s: String, _: String): String { s }
func applyLocaleOption(_: String): Unit {}
"""
        + sdk
        + block("frontend/src/CompileStages.cj", "public enum CompileStage")
        + pipeline_fixture()
        + cli
        + builder
        + block(support, "public let MIN_ANDROID_API", "public let FILE_PATH_MAX_LENGTH")
        + block(support, "public class MaybeString", "public class MaybeUInt64")
        + block(enums, "public enum OutputMode", "public enum LTOMode")
        + block(enums, "public func OutputModeIndex", "extend RuntimeABI")
        + block(action, "public class ActionResult", "private func emitDiag")
        + block(action, "private func parseOutputType", "private func parseDiagFormat")
        + block(enums, "public enum BackendType", "public enum OutputMode")
        + block(enums, "public func BackendTypeIndex", "public func OutputModeIndex")
        + block("option/src/Triple.cj", "@When", "public func IsPossibleMatchingTripleName")
        + block("driver/src/GCCPathScanner.cj", "public func IsPossibleMatchingTripleName")
        + block("basic/src/Utils.cj", "public func SplitString(", "\n}")
        + "}\n"
        + block(action, "private func ParseWasmTargetTriple")
        + block("option/src/OptionSupport.cj", "public func StartsWith", "public func NormalizePath")
        + r"""
class Environment {
    let macOSSDKRoot = MaybeString("/sdk")
}
public class GlobalOptions {
    public let target = TripleInfo()
    var outputMode = OutputMode.EXECUTABLE
    var enableHotReload = false
    var linkStaticStd: Option<Bool> = None
    var enableOutputType = false
    var compileTarget = CompileTarget.DEFAULT
    let environment = Environment()
    let pluginOptions = HashMap<String, HashMap<String,String>>()
    func CheckDirectoryPath(s: String): MaybeString {
        if (s == "/custom") { MaybeString(s) } else { MaybeString() }
    }
"""
        + block(driver, '    @When[os == "Windows"]', "    public var useRuntimeRpath")
        + block(driver, "    private func SetupSysroot", "    private func CheckRuntimeRPath")
        + r"""
    func sys(arg: OptionArgInstance): Option<Bool> {
        let id = arg.info.GetID()
"""
        + block(driver, "        if (id == ID.SYSROOT)", "        if (id == ID.LINK_OPTION)")
        + r"""
        return None
    }
    func finish(): Bool { SetupSysroot() }
}
func parsePlugin(opts: GlobalOptions, arg: OptionArgInstance): ActionResult {
    let id = arg.info.GetID()
"""
        + block(action, "    if (id == ID.PLUGIN_OPTION)", "    if (id == ID.PLUGIN_PATH)")
        + r"""
    return missing()
}
func checkCLI(): Unit {
    let table = CreateOptionTable()
    let args = ["a.cj","--","--target","--plugin-arg=p:k=v","--wasm-threads","--bad"]
    let accepted = StringBuilder()
    for (a in args) { for (b in args) { for (c in args) {
        accepted.append(if (table.ParseArgs(["cjc",a,b,c],ArgList())) { "1" } else { "0" })
    }}}
    println(accepted.toString())
    for (name in ["exe","staticlib","dylib","cjo","chir","obj","bad"]) {
        let opts = GlobalOptions()
        let arg = table.ParseOptionArg("--output-type=" + name)
        if (arg.isSome()) {
            if (!parseOutputType(opts,name).success) { throw IllegalStateException("mode") }
            println("mode " + name + " " + OutputModeIndex(opts.outputMode).toString())
        }
    }
    let opt = GlobalOptions()
    for (raw in ["--plugin-option=p:k=old","--plugin-arg=p:k=x=y"]) {
        let arg = table.ParseOptionArg(raw).getOrThrow()
        if (!parsePlugin(opt,arg).success) { throw IllegalStateException("plugin flags") }
    }
    if (opt.pluginOptions["p"]["k"] != "x=y") { throw IllegalStateException("alias") }
    for (target in ["wasm32-wasip2","wasm32-wasip3","aarch64-apple-darwin","x86_64-linux-gnu"]) {
        for (root in ["","/custom","/missing"]) {
            let opts = GlobalOptions()
            if (!root.isEmpty()) {
                let _ = opts.sys(table.ParseOptionArg("--sysroot=" + root).getOrThrow())
            }
            if (!ParseTargetTriple(opts,target)) { throw IllegalStateException("target") }
            let ok = opts.finish()
            println("root " + target + " " + root + " " + ok.toString() + " " + opts.sysroot)
        }
    }
}
func UtilsStoi(s: String): Option<Int64> { Int64.tryParse(s) }
func Errorln(_: String): Unit {}
func Infoln(_: String): Unit {}
class Trace {
    let argList = ArgList()
    func trace(): Unit {
        let ok = CreateOptionTable().ParseArgs(["cjc", "--time-trace=t.json", "--emit-chir=raw",
            "--plugin-arg", "p:opt=x=y", "--", "-input.cj"], argList)
        if (!ok) { throw IllegalArgumentException("bad argv") }
        println(String.join(GenerateFrontendOptions(), delimiter: "|"))
    }
"""
        + block("option/src/Option.cj", "    public func GenerateFrontendOptions", "        let multiBC")
        + r"""
        return out.toArray()
    }
}
class Decl {
    var pluginMeta: Option<HashMap<String,String>> = None
    let fullPackageName = "pkg"
}
class Record {
    Record(let table: Int64) {}
}
class SpanWriter {
    let currentPackageName = "pkg"
    let saveFileWithAbsPath = false
    let serializingCommon = false
    let builder = FlatBufferBuilder()
"""
        + block(
            "modules/src/CjoDeclWriter.cj",
            "    private func jsonQuotePath",
            "    private func SaveDeclBody",
        )
        + r"""
    func probe(path: String): String {
        let json = objectJson([("file", PluginQuote(path))])
        let src = Decl()
        let input = HashMap<String,String>()
        input["z"] = "非 ASCII"
        input["a"] = ""
        input["cjcj.span"] = json
        src.pluginMeta = Some(input)
        let pluginMeta = SavePluginMeta(src)
"""
        + block(
            "modules/src/ModuleFormatWriteBindings.cj",
            "    builder.StartTable(22)",
            "    builder.AddBool(20",
        )
        + r"""
        builder.Finish(builder.EndTable(), "CJOF")
        let reader = CjoFlatBuffer(builder.GetBufferArray())
        let record = Record(reader.RootTable())
        let decl = Decl()
"""
        + block(
            "modules/src/CjoDeclLoader.cj",
            "        let entries = reader.VectorField(record.table, Int64(MF_DECL_VT_PLUGINMETA))",
            "        decl.resolvedMode",
        )
        + r"""
        let restored = decl.pluginMeta.getOrThrow()
        if (restored.size != 3 || restored["a"] != "" || restored["z"] != input["z"]) {
            throw IllegalStateException("CJO key/value roundtrip failed")
        }
        builder.close()
        return restored["cjcj.span"]
    }
}
// Fixture only supplies Unix basename and concatenation for one simple path.
class FileUtil {
    static func GetFileName(s: String): String { let a = SplitString(s, "/"); a[a.size-1] }
    static func JoinPath(a: String, b: String): String { a + "/" + b }
}
class Probe <: CompilerPlugin {
    public override prop meta: PluginMeta { get() { PluginMeta("probe","1") } }
    public override func registerGenerators(r: DeclarationGeneratorRegistry): Unit {
        r.onPackage({ c => c.reportNote("parse") })
    }
    public override func registerCheckers(r: SemaCheckerRegistry): Unit {
        r.onPackage({ c => c.reportNote("sema") })
    }
    public override func registerLowering(r: IrLoweringRegistry): Unit {
        r.onPreOpt({ c, _ => c.reportNote("pre") })
        r.onPostOpt({ c, _ => c.reportNote("post") })
    }
}
main() {
    checkStages()
    for (stage in ["describe","on-parse","on-sema","on-chir-pre-opt","on-chir-post-opt"]) {
        let req = objectJson([("stage",PluginQuote(stage)),("packageName","\"a\""),
            ("targetTriple","\"x86_64-linux-gnu\""),("options","{}")])
        println(PluginRuntime.dispatch(Probe(), req.toArray()))
    }
    checkCLI()
    Trace().trace()
    println(SpanWriter().probe("/dir/a\tb.cj"))
    for (name in ["x86_64-linux-gnu","aarch64-apple-darwin","arm64-apple-ios17.5-simulator",
        "x86_64-w64-mingw32","wasm32-wasip1","wasm32-unknown-wasip3","wasm32-js",
        "wasm32-bad-wasi","arm-linux-android22","arm-linux-android23","x86_64-linux-mingw32",
        "x86_64-darwin-android23","aarch64-linux-ohos","aarch64-apple-ios11"]) {
        let opts = GlobalOptions()
        let ok = ParseTargetTriple(opts, name)
        let t = opts.target
        println("target ${name} ${ok} ${t.ToFullTripleString()} ${t.GetEffectiveTripleString()} ${IsPossibleMatchingTripleName(t, name)}")
    }
}
"""
    )


def execute(read, directory):
    home = Path(os.getenv("PROBE_SDK", SDK))
    compiler = home / "bin/cjc"
    if not compiler.is_file():
        return None
    path = Path(directory)
    (path / "probe.cj").write_text(fixture(read))
    env = dict(
        os.environ,
        CANGJIE_HOME=str(home),
        TMPDIR=str(path),
        HOME=str(path),
        PATH=str(home / "bin") + ":" + os.environ["PATH"],
        LD_LIBRARY_PATH=str(home / "runtime/lib/linux_x86_64_cjnative") + ":" + str(home / "tools/lib"),
    )
    for cmd in ([str(compiler), "probe.cj", "-o", "probe"], ["./probe"]):
        p = subprocess.run(cmd, cwd=path, env=env, text=True, capture_output=True, timeout=12)
        if p.returncode:
            raise RuntimeError(p.stderr[:2600] + p.stdout[:1000])
    lines = iter(p.stdout.splitlines())
    check_schedules(lines)
    return list(lines)


def node_worker(read, directory):
    """Run the host's actual JS worker with a guest that poisons its globals."""
    import json
    import shutil
    import struct

    if not shutil.which("node") or not shutil.which("wat2wasm"):
        print("[SKIP] worker replay needs node and wat2wasm")
        return
    path = Path(directory)
    script = read("frontend/src/WasmPluginHost.cj").split('NODE_RUNNER = """', 1)[1].split('"""', 1)[0]
    # Unescape the doubled backslash of the Cangjie multiline literal.
    script = script.replace(r"\\", "\\")
    # The probe closes guest stdin. A reused guest instance traps on call two.
    wat = r"""(module
      (import "wasi_snapshot_preview1" "fd_read" (func $read (param i32 i32 i32 i32) (result i32)))
      (import "wasi_snapshot_preview1" "fd_write" (func $write (param i32 i32 i32 i32) (result i32)))
      (import "wasi_snapshot_preview1" "fd_close" (func $close (param i32) (result i32)))
      (memory (export "memory") 1)
      (global $used (mut i32) (i32.const 0))
      (func (export "_start")
        (if (global.get $used) (then unreachable))
        (global.set $used (i32.const 1))
        (i32.store (i32.const 0) (i32.const 16))
        (i32.store (i32.const 4) (i32.const 4000))
        (drop (call $read (i32.const 0) (i32.const 0) (i32.const 1) (i32.const 4)))
        (drop (call $close (i32.const 0)))
        (drop (call $write (i32.const 1) (i32.const 0) (i32.const 1) (i32.const 8)))))"""
    (path / "guest.wat").write_text(wat)
    env = dict(PATH=os.environ["PATH"], HOME=directory, TMPDIR=directory)
    subprocess.run(
        ["wat2wasm", "guest.wat", "-o", "guest.wasm"], cwd=path, env=env, check=True, timeout=3
    )

    def field(data):
        return struct.pack("<I", len(data)) + data

    frames = []
    for i, stage in enumerate(
        ["describe", "on-parse", "on-sema", "on-chir-pre-opt", "on-chir-post-opt"], 1
    ):
        payload = field(json.dumps(dict(stage=stage)).encode()) + field(bytes(range(i)))
        frames.append(
            (json.dumps(dict(id=i, size=len(payload)), separators=(",", ":")) + "\n").encode() + payload
        )
    stream = b"".join(frames)
    result = subprocess.run(
        ["node", "--no-warnings", "-e", script, "--", "guest.wasm", str(path)],
        input=stream,
        cwd=path,
        env=env,
        capture_output=True,
        timeout=4,
    )
    if result.returncode or result.stdout != stream:
        raise RuntimeError(f"worker replay failed {result.stderr[:500]!r} {result.stdout!r} {stream!r}")
    print("[SOURCE] Node worker echoed 5 correlated frames in one process with fresh guest state")
