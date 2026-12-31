"""Stage dispatch, CHIR, interface publication, cache and rollback semantics."""

import re

from z3 import (
    UGE,
    UGT,
    And,
    BitVecs,
    Bool,
    Bools,
    BoolVal,
    If,
    Implies,
    Int,
    IntVal,
    Or,
    Sum,
    substitute,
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


def f(file, n, line=None):
    return Body("frontend/" + file, n, line)


def stage(n):
    return f("CompileStages", n)


def ci(n):
    return f("CompilerInstance", n)


def strategy(n, line=None):
    return f("CompileStrategy", n, line)


def cg(n):
    return f("CodeGenBridge", n)


def plugins(n):
    return f("CompilerPlugins", n)


def ft(n):
    return Body("frontend_tool/FrontendTool", n)


def default(n):
    return Body("frontend_tool/DefaultCompilerInstance", n)


def inc(n):
    return Body("frontend_tool/IncrementalCompilerInstance", n)


def bridge(n):
    return Body("driver/FrontendBridge", n)


def drv(n):
    return Body("driver/Driver", n)


# Unroll the acyclic pipeline. Reconstruct PC edges including the two-stage
# lowering branch. Each stage has an independent result. Time slots 2*i,+1
# distinguish short-circuited calls within the same transition.
b = stage("RunPipeline")
indexer = stage("CompileStageIndex")
dispatch = stage("PerformStage")
order = re.findall(r"CompileStage.(\w+)", one(b, r"let pipeline = \[(.*?)\]"))
ranks = {k: int(v) for k, v in re.findall(r"case CompileStage.(\w+) => (\d+)", indexer)}
handlers = dict(re.findall(r"case CompileStage.(\w+) => stages.Perform(\w+)\(\)", dispatch))
contract = [
    "PluginLoad",
    "Parse",
    "ConditionCompile",
    "ImportPackage",
    "MacroExpand",
    "IncrementalScopeAnalysis",
    "Sema",
    "DesugarAfterSema",
    "GenericInstantiation",
    "OverflowStrategy",
    "Mangling",
    "CjoSaving",
    "CHIRCompilation",
    "CodeGen",
    "ResultsSaving",
]
limit = Int("requestedStage")
lower, init = B("lowering initialized")
ok = {k: Bool("ok_" + k) for k in contract}
size = len(order)
domain = And(limit >= 0, limit <= size)
target = field("requested")
expectedRanks = {k: i for i, k in enumerate(order + ["COMPILE_STAGE_NUMBER"])}
check(
    indexer,
    "stage_index_bijection",
    lookup(target, ranks, IntVal(-1)),
    lookup(target, dict(ranks, CHIR=ranks["SAVE_CJO"]), IntVal(-1)),
    Sum([If(target == tag(k), i + 1, 0) for k, i in expectedRanks.items()]) - 1,
    "every pipeline slot has a unique index and sentinel is one past end",
    "alias CHIR to interface save",
)
handlerAtRank = tag("invalid")
for position, method in enumerate(contract):
    handlerAtRank = If(lookup(target, ranks, IntVal(-1)) == position, tag(method), handlerAtRank)
check(
    dispatch,
    "stage_dispatch_alignment",
    lookup(target, handlers),
    lookup(target, dict(handlers, SEMA="Parse")),
    handlerAtRank,
    "all actual stage labels select the appropriate implementation",
    "route semantic analysis back to parser",
)
jump = int(one(b, r"idx \+= (\d+)"))
special = one(b, r"pipeline\[idx\] == CompileStage.(\w+)")
pair = re.findall(r"stages.Perform(\w+)\(\)", one(b, r"success = (stages.Perform.*?) if \(!success"))
need(
    b,
    "if (!success) { break }",
    "if (!PerformStage(stages, pipeline[idx])) { success = false break }",
    "idx++",
    "if (!stages.InitCompilerInstance())",
)


class Trace:
    def __init__(self, step=jump, reorder=False, skipFail=False, exclusive=False, forceOrdinary=False):
        self.calls = {k: [] for k in contract}
        end = If(
            limit == ranks["COMPILE_STAGE_NUMBER"], size - int(one(b, r"pipeline.size - (\d+)")), limit
        )
        edges = [[] for _ in range(size + 3)]
        edges[0] = [init]
        failures = [~init]
        for i, label in enumerate(order):
            entered = And(
                Or(*edges[i]),
                expr(
                    b.guard("idx <=") if not exclusive else "idx < endStageNum",
                    {"idx": IntVal(i), "endStageNum": end},
                ),
            )

            def call(k, active, t):
                self.calls[k].append((active, t))
                failures.append(And(active, ~ok[k]))
                return active if skipFail else And(active, ok[k])

            if label == special and not forceOrdinary:
                first, last = pair[::-1] if reorder else pair
                second = call(first, And(entered, lower), i * 2)
                edges[i + step].append(call(last, second, i * 2 + 1))
                entered = And(entered, ~lower)
            edges[i + 1].append(call(handlers[label], entered, i * 2))
        self.success = ~Or(*failures)

    def hit(self, k):
        return Or(*[x for x, _ in self.calls[k]])

    def count(self, k):
        return Sum([If(x, 1, 0) for x, _ in self.calls[k]])

    def before(self, a, b):
        return And(*[Implies(y, Or(*[x for x, t in self.calls[a] if t < u])) for y, u in self.calls[b]])


trace = Trace()
ignore = Trace(skipFail=True)
ordinary = Trace(forceOrdinary=True)
reversedPair = Trace(reorder=True)
twice = Trace(step=1)
exclusive = Trace(exclusive=True)
allok = And(init, *ok.values())
pre = And(domain, allok)
save, chir = "CjoSaving", "CHIRCompilation"
check(
    b,
    "stage_inclusive_cutoff",
    trace.hit("ResultsSaving"),
    exclusive.hit("ResultsSaving"),
    limit >= 14,
    "explicit last stage and sentinel both reach result saving",
    "exclusive loop bound",
    pre,
)
check(
    b,
    "stage_v2_export",
    trace.hit(chir),
    ordinary.hit(chir),
    Or(limit >= 12, And(limit == 11, lower)),
    "lowering makes CHIR mandatory even at the CJO cutoff",
    "suppress lowering edge",
    pre,
)
check(
    b,
    "stage_lower_once",
    trace.count(chir),
    twice.count(chir),
    If(Or(limit >= 12, And(limit == 11, lower)), 1, 0),
    "special lowering consumes two slots without executing CHIR twice",
    "advance one slot on fused branch",
    pre,
)
check(
    b,
    "stage_v2_publish_order",
    trace.before(chir, save),
    reversedPair.before(chir, save),
    BoolVal(True),
    "v2 interface cannot precede lowered metadata",
    "reverse fused calls",
    And(domain, lower),
)
check(
    b,
    "stage_cjo_short_circuit",
    trace.hit(save),
    ignore.hit(save),
    BoolVal(False),
    "failed plugin lowering never publishes CJO",
    "ignore failed CHIR return",
    And(domain, lower, ~ok[chir]),
)
check(
    b,
    "stage_sema_halt",
    trace.hit(chir),
    ignore.hit(chir),
    BoolVal(False),
    "failed Sema blocks both routes to CHIR",
    "continue after unsuccessful stage",
    And(domain, ~ok["Sema"]),
)
check(
    b,
    "stage_codegen_dependencies",
    trace.hit("CodeGen"),
    ignore.hit("CodeGen"),
    And(init, limit >= 13, *[ok[k] for k in contract[:13]]),
    "codegen iff all thirteen prior stages passed and within cutoff",
    "bypass predecessor failures",
    domain,
)
check(
    b,
    "stage_first_failure",
    trace.success,
    exclusive.success,
    And(
        init,
        *[Implies(Or(limit >= i, And(lower, i == 12, limit == 11)), ok[k]) for i, k in enumerate(contract)],
    ),
    "return status coincides with successful requested prefix including fused CHIR",
    "skip final requested stage",
    domain,
)
b = stage("RunCompileStages")
need(b, "try { return RunPipeline(core, stages, stage) } finally { core.plugins.close() }")
thrown = Bool("pipelineThrows")
# A successful close passes through the result. Model an open plugin set at entry.
need(plugins("close"), "ordered.clear()")
pluginCount = Int("pluginsAtEntry")
inFinally = b.index("finally") < b.index("core.plugins.close()")


def returned(finallyRuns):
    ran = Or(finallyRuns, ~thrown)
    return If(ran, 0, pluginCount)


check(
    b,
    "stage_plugin_cleanup",
    returned(inFinally),
    returned(False),
    IntVal(0),
    "plugin cleanup executes on return and exception paths",
    "move close out of finally",
    pluginCount >= 0,
)
# Parser constructs a lexer before ParseTopLevel and lazily consumes token
# views. It is not a standalone lex-all pipeline stage.
b = strategy("ParseFilesWithTaskQueue")
need(
    b,
    "let parser = CreateParser(curFile) parser.SetCompileOptions(options) let file = parser.ParseTopLevel()",
    "taskQueue.RunAndWaitForAllTasksCompleted() return taskResults",
)
need(strategy("CreateParser"), "return RealParser(curFile[1], curFile[0]")
need(Body("parse/Parser", "init", 72), "this.lexer = Lexer(fileID, input, diag, sm")
peek = Body("parse/Parser", "PeekView")
need(peek, "case _ => return lookView", "lookView = lexer.NextView()")
empty = field("lookahead")
sentinel = one(peek, r"case TokenKind.(\w+) =>")
calls = If(trace.hit("Parse"), If(empty == tag(sentinel), 1, 0), 0)
check(
    b,
    "lex_lazy_parse",
    calls,
    If(trace.hit("Parse"), 1, 0),
    If(And(init, ok["PluginLoad"], limit >= 1, empty == tag("SENTINEL")), 1, 0),
    "first peek of a scheduled nonempty parse refills only an empty lookahead",
    "always consume a fresh token",
    domain,
)
disable = Bool("serial")
jobs = Int("jobs")
threads = If(
    expr(b.guard("disableParseConcurrency"), {"options.disableParseConcurrency": disable}),
    int(one(b, r"disableParseConcurrency\) \{ (\d+)")),
    jobs,
)
check(
    b,
    "parse_worker_budget",
    threads,
    If(disable, jobs, 1),
    If(And(~disable, jobs > 1), jobs, 1),
    "serial parse clamps worker count without changing task membership",
    "reverse worker selection",
    jobs > 0,
)
b = strategy("Parse", 183)
load, typed, packages = B("load typed hasPackages")
guard(
    b,
    "parse_incremental_eligibility",
    one(b, r"let incrParse = (.*?) if"),
    ~Or(~load, ~packages, typed),
    "cached parse needs an existing untyped package",
    {"ci.loadSrcFilesFromCache": load, "ci.srcPkgs.isEmpty()": ~packages, "ci.HasTypeChecker()": typed},
)
b = strategy("ParseOnePackage", 253)
read, dup = B("read duplicate")
need(b, "success = false continue", "s.fileIds.add(fileID) fileInfoQueue.add((readResult[1], fileID))")
skip = Or(
    expr(b.guard("!readResult"), {"readResult[0]": read}),
    expr(b.guard("fileIds.contains", -1), {"s.fileIds.contains(fileID)": dup}),
)
check(
    b,
    "parse_queue_uniqueness",
    ~skip,
    read,
    And(read, ~dup),
    "disk input enters queue only after successful read and unique file id",
    "omit duplicate detection",
)
errors, prior = BitVecs("errors prior", 64)
for n in ("ConditionCompile", "MacroExpand"):
    b = strategy(n)
    need(b, "let beforeErrCnt =")
    guard(
        b,
        "diagnostic_delta_" + n,
        b.ret(),
        ~UGT(errors, prior),
        "new errors alone fail " + n,
        {"beforeErrCnt": prior, "basicDiag.GetErrorCount()": errors, "ci.diag.GetErrorCount()": errors},
        UGE(errors, prior),
    )
b = ci("RunRealSema")
guard(
    b,
    "sema_absolute_error_stop",
    b.ret(),
    ~UGT(errors, 0),
    "nonempty semantic analysis cannot succeed with prior or new errors",
    {"diag.GetErrorCount()": errors},
)
b = ci("PerformSema")
strategyOK, pluginOK = B("strategyOK pluginOK")
real = expr(
    one(b, r"let realSemaOk = (.*?) if "),
    {"ret": strategyOK, "RunRealSema()": errors == 0, "plugins.sema(this)": pluginOK},
)
guard(
    b,
    "sema_combined_outcome",
    b.ret(),
    ~Or(~strategyOK, errors != 0, ~pluginOK),
    "strategy, checker and plugin success are all required",
    {"ret": strategyOK, "realSemaOk": real},
)
b = ci("PerformMacroExpand")
guard(
    b,
    "macro_before_plugin",
    one(b, r"let ret = (.*?) if "),
    If(strategyOK, pluginOK, False),
    "plugin parse follows successful macro expansion before reindexing",
    {"getCompileStrategy().MacroExpand()": strategyOK, "plugins.parse(this)": pluginOK},
)
b = plugins("run")
guard(
    b,
    "plugin_diagnostic_halt",
    b.guard("GetErrorCount"),
    UGT(errors, 0),
    "post-hook errors prevent invocation of the next plugin",
    {"ci.diag.GetErrorCount()": errors},
)
b = plugins("add")
p0, p1 = I("priorPriority arrivingPriority")
pos = Int("position")
guard(
    b,
    "plugin_stable_priority",
    b.guard("pos >"),
    And(pos >= 1, p0 > p1),
    "priority insertion crosses larger priorities but never equal ones",
    {"pos": pos, "ordered[pos - 1].descriptor.priority": p0, "item.descriptor.priority": p1},
    pos >= 0,
    change=b.guard("pos >").replace("priority >", "priority >="),
)
support = Bools("plugin1 plugin2 plugin3")
s = one(b, r"incremental = (.*?) var pos")


def fold(s):
    value = BoolVal(True)
    for v in support:
        value = expr(s, {"incremental": value, "item.descriptor.incremental": v})
    return value


check(
    b,
    "plugin_rollback_sticky",
    fold(s),
    fold(mutate(s)),
    ~Or(*[~x for x in support]),
    "one nonincremental plugin vetoes reuse across later registrations",
    "replace conjunction by disjunction",
)
b = plugins("chir")
same, valid = B("samePackage validInit")
guard(
    b,
    "plugin_chir_integrity",
    b.guard("result.name"),
    ~And(same, valid),
    "reject renamed packages and missing literal initializer",
    {"result.name != arena.name": ~same, "result.literalInit == ARENA_INVALID_ID": ~valid},
)
b = cg("LowerPackage")
failed = Bool("translationFailed")
guard(
    b,
    "lowering_exception_class",
    b.guard("translator.HasFailed"),
    ~And(~failed, errors == 0),
    "suppress only already-diagnosed or failed translations",
    {"translator.HasFailed()": failed, "instance.diag.GetErrorCount()": errors},
)
b = cg("RunLoweredArenaPipeline")
isChir, raw, hasPlugin, preOK, optOK, postOK = B("chirOnly raw plugins preOK optOK postOK")
e = {
    "options.outputMode == OutputMode.CHIR": isChir,
    "options.emitCHIRPhase == CandidateEmitCHIRPhase.RAW": raw,
    "options.pluginPaths.isEmpty()": ~hasPlugin,
}
early = expr(b.guard("outputMode"), e)
earlyRaw = expr(b.guard("CandidateEmitCHIRPhase.RAW"), e)
plugin = expr(b.guard("pluginPaths"), e)
need(
    b,
    "PerformPlugin(lowered) ?? return None",
    "passes.Run(",
    "}) ?? return None",
    "PLUGIN_STAGE_CHIR_POST_OPT) ?? return None",
)
passed = Or(~plugin, preOK)
optRun = And(passed, ~early, ~earlyRaw)
check(
    b,
    "chir_opt_phase_gate",
    optRun,
    And(passed, ~early),
    ~Or(And(hasPlugin, ~preOK), isChir, raw),
    "raw emission exits after canonicalization and common CHIR exits before it",
    "ignore raw cutoff",
)
frozen = And(optRun, optOK, postOK)
check(
    b,
    "chir_postopt_freeze",
    frozen,
    And(optRun, optOK),
    And(Implies(hasPlugin, preOK), ~Or(raw, isChir), optOK, postOK),
    "freeze only after successful optimization and post-opt hook",
    "freeze on rejected post-opt arena",
)
dump, emitOpt, temps = B("dump emitOpt temps")
guard(
    b,
    "chir_wire_materialization",
    b.guard("NeedDumpCHIRToScreen"),
    ~And(~dump, ~emitOpt, ~temps),
    "optimized wire exists for screen, OPT emission or retained temporaries",
    {
        "options.NeedDumpCHIRToScreen()": dump,
        "options.emitCHIRPhase == CandidateEmitCHIRPhase.OPT": emitOpt,
        "options.saveTemps": temps,
    },
)
b = cg("RunArenaOptimization")
incOn, devirt, high, debug = B("incremental devirt optimized debug")
guard(
    b,
    "chir_hierarchy_safety",
    one(b, r"let devirtualize = (.*?) let inline"),
    If(incOn, False, devirt),
    "incremental effect maps exclude hierarchy-based devirtualization",
    {
        "options.enIncrementalCompilation": incOn,
        "options.IsOptimizationExisted(OptimizationFlag.DEVIRTUALIZATION)": devirt,
    },
)
guard(
    b,
    "chir_lambda_inline",
    b.guard("!options.enableCompileDebug"),
    ~Or(debug, incOn, ~high),
    "early closure inline needs an optimized non-debug full compile",
    {"optimize": high, "options.enableCompileDebug": debug, "options.enIncrementalCompilation": incOn},
)
loads, get, dumpFile = B("loads get dumpFile")
split = expr(
    one(b, r"let splitLoads = (.*?) let hierarchy"),
    {"loads": loads, "getOrThrow": get, "options.NeedDumpCHIRToFile()": dumpFile},
)
first = expr(one(b, r"getOrThrow: (.*?), allocates"), {"getOrThrow": get, "splitLoads": split})
check(
    b,
    "chir_split_pass_once",
    If(first, 1, 0) + If(split, 1, 0),
    If(get, 1, 0) + If(split, 1, 0),
    If(get, 1, 0),
    "split debug dump never duplicates get-or-throw optimization",
    "leave combined pass active when split",
)
stop = expr(b.guard("diag.GetErrorCount"), {"diag.GetErrorCount()": errors})
check(
    b,
    "chir_range_diagnostic_stop",
    And(high, ~stop),
    high,
    And(high, errors == 0),
    "post-range cleanup cannot run with pending errors",
    "skip range diagnostic check",
)


# Normal nonempty input routes. Empty input and dump actions have their own
# early exits. The driver requests CHIR and then calls codegen separately.
b = ft("CompileInputs")
mode = field("output")
isCjo = mode == tag("OutputMode.CJO")
common = mode == tag("OutputMode.CHIR")
dump, objs, package, files, emit, co, generated = B("dump objects package files emit compiled generated")
e = {
    "globalOptions.outputMode": mode,
    "opts.dumpAction != DumpAction.NO_ACTION": dump,
    "globalOptions.inputObjs.isEmpty()": ~objs,
    "globalOptions.compilePackage": package,
    "globalOptions.srcFiles.isEmpty()": ~files,
    "isEmitCHIR": emit,
}
blocked = expr(b.guard("opts.dumpAction != DumpAction.NO_ACTION"), e)
interface = expr(b.guard("OutputMode.CJO"), e)
onlyObjects = expr(b.guard("!globalOptions.compilePackage"), e)
need(
    b,
    "return instance.CompileCjoInterface()",
    "if (!instance.Compile(stage: CompileStage.CHIR)) { return false }",
)
check(
    b,
    "interface_dispatch",
    And(interface, ~blocked),
    interface,
    ~Or(~isCjo, dump, objs),
    "CJO cannot bypass dump or object-input exclusions",
    "drop CJO blockers",
)
guard(
    b,
    "object_only_route",
    b.guard("!globalOptions.compilePackage"),
    ~Or(package, files, ~objs),
    "object-only shortcut excludes package and source builds",
    e,
)
codegen = expr(b.guard("!isEmitCHIR && globalOptions"), e)
compileOK = And(~interface, ~onlyObjects, ~dump, co)
normal = And(~isCjo, ~dump, Or(files, package, ~objs), co)
check(
    b,
    "frontend_codegen_cut",
    And(compileOK, codegen),
    And(compileOK, ~emit),
    And(normal, ~emit, ~common),
    "ordinary codegen follows successful CHIR except emission-only and common modes",
    "ignore common-output exclusion",
)
res = Or(~codegen, generated)
saveResults = expr(b.guard("!isEmitCHIR && res"), dict(e, res=res))
check(
    b,
    "frontend_result_barrier",
    And(compileOK, saveResults),
    And(compileOK, ~emit),
    And(normal, ~emit, Or(common, generated)),
    "save results only after required codegen succeeds",
    "save after failed emission",
)
b = default("CompileCjoInterface")
cutoff = ranks[one(b, r"Compile\(stage: CompileStage.(\w+)")]


def at(formula, cut):
    return substitute(formula, (limit, IntVal(cut)))


def cjoSuccess(cut):
    return ~expr(
        b.guard("Compile(stage"),
        {"Compile(stage: CompileStage.SAVE_CJO)": at(trace.success, cut), "diag.GetErrorCount()": errors},
    )


check(
    b,
    "interface_prefix_consistency",
    cjoSuccess(cutoff),
    cjoSuccess(10),
    And(errors == 0, init, *[ok[k] for k in contract[:12]], Implies(lower, ok[chir])),
    "interface uses the same successful frontend prefix and requires zero errors",
    "stop before interface write",
)
check(
    b,
    "interface_no_codegen",
    at(trace.hit("CodeGen"), cutoff),
    at(trace.hit("CodeGen"), 13),
    BoolVal(False),
    "interface-only request can never dispatch codegen even under plugin lowering",
    "extend cutoff to codegen",
)
b = default("PerformCjoSaving")
late = default("PerformResultsSaving")
e = {"invocation.globalOptions.outputMode": mode}
early = ~expr(b.guard("outputMode"), e)
deferred = ~expr(late.guard("outputMode"), e)
check(
    b,
    "cjo_write_once",
    If(early, 1, 0) + If(deferred, 1, 0),
    If(early, 1, 0) + 1,
    IntVal(1),
    "complete default pipeline partitions CJO writes between early and deferred hooks",
    "repeat unconditional results save",
)
check(
    late,
    "cjo_common_deferred",
    deferred,
    ~deferred,
    common,
    "common CHIR writes its interface during result saving",
    "invert deferred result gate",
)
b = default("SaveCjo")
std, cov, write, empty = B("std coverage write empty")
sel = re.findall(
    r"invocation.globalOptions.enable(?:CompileDebug|Coverage)(?: \|\| invocation.globalOptions.enableCoverage)?",
    one(b, r"let saveFileWithAbsPath = (.*?) let data"),
)


def absPath(arms):
    bind = {
        "invocation.globalOptions.enableCompileDebug": debug,
        "invocation.globalOptions.enableCoverage": cov,
    }
    return If(std, expr(arms[0], bind), expr(arms[1], bind))


check(
    b,
    "interface_debug_path",
    absPath(sel),
    absPath(sel[::-1]),
    Or(cov, And(debug, ~std)),
    "stdlib absolute source paths require coverage, project paths also allow debug",
    "swap project and stdlib policy",
)
skip = expr(b.guard("pkg.IsEmpty"), {"pkg.IsEmpty()": empty})
fail = expr(b.guard("FileUtil.WriteBuffer"), {"FileUtil.WriteBufferToASTFile(cjoPath, data)": write})
check(
    b,
    "cjo_write_failure",
    Or(skip, ~fail),
    Or(skip, fail),
    Implies(~empty, write),
    "nonempty interface write failure is fatal despite warning severity",
    "reverse write status",
)
b = default("SaveCjos")
ok1, ok2 = B("firstSaved secondSaved")
s = one(b, r"ret = (ret .*?) \} return")


def both(s):
    ret = BoolVal(True)
    for x in (ok1, ok2):
        ret = expr(s, {"ret": ret, "SaveCjo(pkg)": x})
    return ret


check(
    b,
    "cjo_package_batch",
    both(s),
    both(mutate(s)),
    ~Or(~ok1, ~ok2),
    "multi-package writes cannot mask a prior failure",
    "replace short-circuit conjunction with disjunction",
)
b = default("ShouldSaveCjoForOutputMode")
publish = expr(b.ret(), e)
guard(
    b,
    "incremental_interface_domain",
    b.ret(),
    member(mode, "OutputMode.STATIC_LIB OutputMode.SHARED_LIB OutputMode.OBJ"),
    "only object and library builds register cached interfaces",
    e,
)
b = ft("PerformDumpAction")
guard(
    b,
    "dump_error_barrier",
    b.ret(),
    ~Or(~co, errors != 0),
    "successful dump action cannot hide accumulated errors",
    {"ret": co, "instance.diag.GetErrorCount()": errors},
)
b = ft("ConfigureIncrementalCompilation")
js, free, requested, mock, coverage, comPart = B("js free requested mock coverage commonInputs")
disable = expr(b.guard("freestanding"), {"opts.freestanding": free, "opts.target.os == OSType.JS": js})
off = expr(one(b, r"enIncrementalCompilation = (\w+)"))
enabled = If(disable, off, requested)
need(
    bridge("ExecuteFrontendPhase"),
    "ConfigureIncrementalCompilation(driver.driverOptions) let frontendGlobalOptions = DriverFrontendOptions(driver)",
)
check(
    b,
    "cache_disable_before_clone",
    enabled,
    If(disable, requested, off),
    And(requested, ~js, ~free),
    "driver disables incremental option before copying frontend state",
    "invert normalization branch",
)
b = ft("NeedCreateIncrementalCompilerInstance")
e = {
    "opts.enIncrementalCompilation": enabled,
    "opts.mock != MockMode.ON": ~mock,
    "opts.enableCoverage": coverage,
    "opts.outputMode": mode,
    "opts.commonPartCjos.isEmpty()": ~comPart,
}
eligible = expr(b.ret(), e)
guard(
    b,
    "cache_instance_eligibility",
    b.ret(),
    And(requested, ~Or(js, free, mock, coverage, common, comPart)),
    "combined normalization and instance selection excludes incompatible input modes",
    e,
)
b = inc("PublishedCjoMatchesCache")
read, nonempty, exists, equal = B("read nonempty exists equal")
e = {"ok": read, "bytes.isEmpty()": ~nonempty, "exists": exists, "bytes == output": equal}
match = And(~expr(b.guard("bytes.isEmpty"), e), expr(b.ret(), e))
check(
    b,
    "cache_public_identity",
    match,
    And(read, nonempty, exists),
    ~Or(~read, ~nonempty, ~exists, ~equal),
    "no-change interface needs readable nonempty cache identical to public bytes",
    "trust file existence",
)
b = inc("CheckCachedSplitInfo")
present, valid, apc, record = B("present valid requestedAPC cachedAPC")
split, requestedCount, cached = BitVecs("split request cached", 64)
e = {
    "FileUtil.FileExist(cgCachePath)": present,
    "splitNum.isNone()": ~valid,
    "splitNum.getOrThrow()": split,
    "options.aggressiveParallelCompileSplitNum.hasValue": apc,
    "cachedAPCSplitNum.isNone()": ~record,
    "cachedAPCSplitNum.getOrThrow()": cached,
    "options.aggressiveParallelCompileSplitNum.value": requestedCount,
}
s0, s1, s2 = [
    b.guard(k) for k in ("cgCachePath", "splitNum.isNone", "aggressiveParallelCompileSplitNum.hasValue")
]
splitOK = ~Or(*[expr(s, e) for s in (s0, s1, s2)])
check(
    b,
    "cache_split_and_apc",
    splitOK,
    ~Or(expr(s0, e), expr(s1, e)),
    And(present, valid, UGT(split, 0), Implies(apc, And(record, cached == requestedCount))),
    "valid nonzero split plus exact explicit APC metadata",
    "omit cached APC consistency",
)
# Compose rollback checks with the frontend-to-driver transfer. Start at a
# successful AST calculation with one nonempty package.
b = inc("PerformIncrementalScopeAnalysis")
kind = field("kind")
nochange, incremental, rollback, emptyPkg = [
    tag("IncreKind." + x) for x in ("NO_CHANGE", "INCR", "ROLLBACK", "EMPTY_PKG")
]
pluginOK, duplicates, lto, objectOK, bcOK = B("supportsIncremental duplicates lto hasObjects hasBitcode")
e = {
    "core.pluginsSupportIncremental": pluginOK,
    "core.declsWithDuplicatedRawMangleName.isEmpty()": ~duplicates,
    "increRes.kind": kind,
    "CheckCachedSplitInfo(packageValue.fullPackageName, options)": splitOK,
    "ShouldSaveCjoForOutputMode()": publish,
    "PublishedCjoMatchesCache(options, packageValue.fullPackageName)": match,
    "options.aggressiveParallelCompileSplitNum.hasValue": apc,
    "options.IsLTOEnabled()": lto,
    "CheckCachedObjFile(options, increRes.cacheInfo)": objectOK,
    "CheckCachedBitcodeInfoForLTO(options, increRes.cacheInfo)": bcOK,
}
veto = Or(*[expr(b.guard(k), e) for k in ("pluginsSupportIncremental", "declsWithDuplicatedRaw")])
guards = [
    b.guard(k)
    for k in ("ShouldSaveCjo", "SplitNum.hasValue", "!CheckCachedObjFile", "!CheckCachedBitcodeInfo")
]
need(b, "SaveCompilationResult(increRes)")
need(inc("SaveCompilationResult"), "kind = result.kind")


def analyze(drop=-1):
    result = kind
    for i, s in enumerate(guards):
        if i != drop:
            result = If(expr(s, dict(e, **{"increRes.kind": result})), rollback, result)
    changed = If(
        And(expr(b.guard("IncreKind.INCR"), e), expr(b.guard("!CheckCachedSplitInfo"), e)), rollback, kind
    )
    return If(veto, rollback, If(expr(b.guard("== IncreKind.NO_CHANGE"), e), result, changed))


outcome = analyze()
unchanged = And(
    kind == nochange,
    pluginOK,
    ~duplicates,
    Implies(publish, match),
    Implies(apc, splitOK),
    If(lto, bcOK, objectOK),
)
check(
    b,
    "cache_nochange_certificate",
    outcome == nochange,
    analyze(0) == nochange,
    unchanged,
    "no-change requires compatible plugins, public CJO, APC and target artifacts",
    "skip published CJO validation",
)
check(
    b,
    "cache_incremental_fallback",
    outcome == incremental,
    And(~veto, kind == incremental),
    And(kind == incremental, pluginOK, ~duplicates, splitOK),
    "changed packages require split metadata even without explicit APC",
    "allow changed builds without split validation",
)
for idx, label in ((2, "object"), (3, "bitcode")):
    check(
        b,
        "cache_missing_" + label,
        outcome,
        analyze(idx),
        rollback,
        "missing " + label + " invalidates no-change before backend dispatch",
        "omit " + label + " artifact scan",
        And(kind == nochange, lto == (idx == 3), ~(bcOK if idx == 3 else objectOK)),
    )
b = ft("ExecuteFrontendByDriver")
need(ft("CopyFromOptions"), "incrementalCompileNoChange = incrementalNoChange")
need(
    bridge("ApplyFrontendOutputs"),
    "opts.incrementalCompileNoChange = frontendOpts.incrementalCompileNoChange",
)
forward = expr(one(b, r"\{ (incr.kind == [\w.]+) \}"), {"incr.kind": outcome})
backend = Body("driver/CJNATIVEBackend", "ProcessGeneration")
dispatch = expr(
    backend.guard("incrementalCompileNoChange"),
    {"driverOptions.incrementalCompileNoChange": And(eligible, forward)},
)
check(
    b,
    "rollback_backend_barrier",
    dispatch,
    eligible,
    And(eligible, unchanged),
    "full rollback or default frontend never chooses unchanged backend replay",
    "forward requested reuse instead of certified reuse",
)
b = inc("PerformCodeGen")
reuse = expr(b.guard("== IncreKind.NO_CHANGE"), {"kind": outcome})
incrCall = expr(one(b, r"CodegenAllPackages\((.*?), cachedMangleMap"), {"kind": outcome})
invalidated = Bool("invalidated")
stop = expr(b.guard("InvalidateCachedInfoOnDisk"), {"core.InvalidateCachedInfoOnDisk()": invalidated})
check(
    b,
    "rollback_full_codegen",
    Or(reuse, incrCall),
    Or(reuse, kind == incremental),
    BoolVal(False),
    "rollback neither loads cached results nor requests incremental package codegen",
    "use original kind before validation",
    outcome == rollback,
)
check(
    b,
    "codegen_invalidation_barrier",
    And(~reuse, ~stop),
    ~reuse,
    And(~unchanged, invalidated),
    "recompilation cannot overwrite artifacts before successful invalidation",
    "ignore stale AST deletion error",
)
b = inc("LoadCachedCodegenResult")
count = Int("count")
guard(
    b,
    "cache_partition_flag",
    one(b, r"let isPartitionSet = (.*?) for"),
    And(mode != tag("OutputMode.OBJ"), count >= 2),
    "single outputs and merged object mode exclude partition-set flags",
    {"invocation.globalOptions.outputMode": mode, "files.size": count},
    count >= 0,
)
b = inc("PerformCHIRCompilation")
skip = expr(b.guard("EMPTY_PKG"), {"kind": kind})
tmp = expr(b.guard("savedKind"), {"savedKind": kind})
need(b, "core.kind = IncreKind.ROLLBACK", "finally { core.kind = savedKind }")
check(
    b,
    "incremental_full_chir",
    If(skip, kind, If(tmp, rollback, kind)),
    kind,
    If(kind == incremental, rollback, kind),
    "changed CHIR executes against full bodies before restoring incremental kind",
    "keep incremental kind during CHIR",
)
b = ci("CalculateASTCache")
err = expr(b.guard("diag.GetErrorCount"), {"diag.GetErrorCount()": errors})
check(
    b,
    "cache_diagnostic_priority",
    If(err, rollback, If(empty, emptyPkg, kind)),
    If(empty, emptyPkg, If(err, rollback, kind)),
    rollback,
    "frontend errors take precedence over empty-package skipping",
    "skip empty packages before error test",
    errors != 0,
)
b = ci("ShouldWriteCacheFile")
cjd = Bool("cjd")
e = {
    "invocation.globalOptions.enIncrementalCompilation": enabled,
    "invocation.frontendOptions.dumpAction != DumpAction.NO_ACTION": dump,
    "invocation.globalOptions.IsEmitCHIREnable()": emit,
    "invocation.globalOptions.compileCjd": cjd,
    "srcPkgs.size": count,
    "invocation.globalOptions.compilePackage": package,
    "invocation.globalOptions.srcFiles.isEmpty()": ~files,
    "invocation.globalOptions.inputObjs.isEmpty()": ~objs,
    "srcPkgs[0].IsEmpty()": empty,
    "kind": kind,
}
tests = re.findall(r"if \(([^{}]+)\) \{ return false \}", b)
writeable = ~Or(*[expr(s, e) for s in tests])
check(
    b,
    "cache_write_domain",
    writeable,
    ~Or(*[expr(s, e) for s in tests[:-1]]),
    And(enabled, ~dump, ~emit, ~cjd, count == 1, ~empty, kind != nochange, Or(package, files, ~objs)),
    "write cache only for one nonempty changed package outside dump, CJD and object-only paths",
    "drop empty and unchanged checks",
)


# Staged cache transaction. Model calls as potentially failing events.
# Each entry gate is derived from its production early-return branch.
b = ci("InvalidateCachedInfoOnDisk")
oldFile, removed, stageCreated, serialized = B("oldFile removed stageCreated serialized")
e = {"ShouldWriteCacheFile()": writeable, "FileUtil.FileExist(path)": oldFile}
invalidateOK = Or(expr(b.guard("ShouldWriteCacheFile"), e), ~expr(b.guard("FileExist"), e), removed)
check(
    b,
    "cache_unlink_domain",
    invalidateOK,
    Or(~oldFile, removed),
    Implies(And(writeable, oldFile), removed),
    "only a required existing cache can propagate unlink failure",
    "invalidate even in a read-only invocation",
)
b = ci("StageCachedInfoToDisk")
need(
    b,
    "updateCachedInfo()",
    'CreateCacheStagingFile(finalPath) ?? return (false, "", "")',
    'FileUtil.Remove(stagedPath) return (false, "", "")',
    "return (true, stagedPath, finalPath)",
)
e = {
    "ShouldWriteCacheFile()": writeable,
    "InvalidateCachedInfoOnDisk()": invalidateOK,
    "WriteCachedInfoToPath(stagedPath)": serialized,
}
skipped = expr(b.guard("ShouldWriteCacheFile"), e)
valid = ~expr(b.guard("InvalidateCachedInfo"), e)
saved = ~expr(b.guard("WriteCachedInfoToPath"), e)
staged = And(~skipped, valid, stageCreated, saved)
check(
    b,
    "cache_stage_transaction",
    Or(skipped, staged),
    Or(skipped, And(valid, stageCreated)),
    Implies(writeable, And(Implies(oldFile, removed), stageCreated, serialized)),
    "pending paths escape only after successful invalidation, staging and serialization",
    "publish failed staging write",
)
b = bridge("PublishFrontendCjoOutputs")
sourceInput, queued, identical, copied = B("sourceInput queued identical copied")
e = {
    "HasFrontendSourceInput(opts)": sourceInput,
    "opts.IsEmitCHIREnable()": emit,
    "opts.outputMode": mode,
    "opts.cjoOutputFiles.isEmpty()": ~queued,
    "info.filePath != target": ~identical,
    "CopyFile(info.filePath, target)": copied,
}
bypass = expr(b.guard("HasFrontendSourceInput"), e)
badCopy = expr(b.guard("CopyFile"), e)
check(
    b,
    "interface_copy_transaction",
    Or(bypass, ~badCopy),
    Or(bypass, copied),
    Implies(And(sourceInput, queued, Or(~emit, common), ~identical), copied),
    "one queued CJO with identical path needs no copy and a failed distinct copy propagates",
    "copy file onto itself",
)
b = drv("ExecuteCompilation")
frontend, tools, hasOutput, commit = B("frontend tools hasOutput commit")
e = {
    "driverOptions.outputMode": mode,
    "driverOptions.frontendOutputFiles.isEmpty()": ~hasOutput,
    "driverOptions.inputObjs.isEmpty()": ~objs,
    "driverOptions.IsEmitCHIREnable()": emit,
    "ExecuteFrontendPhase(this)": frontend,
}
bypasses = [expr(b.guard(key), e) for key in ("OutputMode.CJO", "frontendOutputFiles", "IsEmitCHIREnable")]
need(
    b,
    "return CommitPendingCachedAst() } finally { DiscardPendingCachedAst() }",
    "if (!ExecuteFrontendPhase(this)) { DiscardPendingCachedAst() return false }",
)
launched = And(~expr(b.guard("ExecuteFrontendPhase"), e), ~Or(*bypasses))
check(
    b,
    "driver_backend_dispatch",
    launched,
    And(frontend, ~Or(*bypasses[1:])),
    And(frontend, ~isCjo, ~common, ~emit, Or(hasOutput, objs)),
    "interface, CHIR and empty work all bypass tool invocation",
    "remove interface guard",
)
need(
    b,
    'if (!TimeTrace.Scope<Bool>("llvm-opt+link", "compile toolchain", { => InvokeCompileToolchain() })) { return false }',
)
commits = And(frontend, Or(~launched, tools))
check(
    b,
    "driver_commit_order",
    And(commits, staged),
    And(frontend, staged),
    And(staged, frontend, Implies(launched, tools)),
    "a staged AST is offered for publication only after any required toolchain succeeds",
    "commit before executing tools",
    Implies(frontend, Or(skipped, staged)),
)
b = drv("CommitPendingCachedAst")
hasStage, hasTarget, atomicOK = B("hasStage hasTarget atomicOK")
skipCommit = expr(
    b.guard("pendingCachedAstStagePath"),
    {"pendingCachedAstStagePath.isEmpty()": ~hasStage, "pendingCachedAstFinalPath.isEmpty()": ~hasTarget},
)
need(
    b,
    'pendingCachedAstStagePath = "" pendingCachedAstFinalPath = "" let ok = AtomicCopyFileToCache(staged, target) let _ = FileUtil.Remove(staged) return ok',
)
check(
    b,
    "driver_atomic_copy_failure",
    Or(skipCommit, atomicOK),
    Or(~hasStage, atomicOK),
    Implies(And(hasStage, hasTarget), atomicOK),
    "only a complete pending pair attempts atomic copy and propagates its status",
    "omit destination validation",
)
b = drv("DiscardPendingCachedAst")
discard = expr(b.guard("pendingCachedAstStagePath"), {"pendingCachedAstStagePath.isEmpty()": ~hasStage})
need(b, 'FileUtil.Remove(pendingCachedAstStagePath) pendingCachedAstStagePath = ""')
check(
    b,
    "driver_discard_idempotence",
    If(discard, 1, 0) + If(And(~discard, hasStage), 1, 0),
    If(discard, 2, 0),
    If(hasStage, 1, 0),
    "two discard calls issue one removal attempt for a pending stage",
    "forget to clear pending path",
)
b = drv("InvokeCompileToolchain")
assembled, executed = B("assembled executed")
gate = expr(b.guard("job.Assemble"), {"job.Assemble(driverOptions, this)": assembled})
need(b, "return job.Execute()")
check(
    b,
    "driver_toolchain_barrier",
    If(gate, False, executed),
    executed,
    And(assembled, executed),
    "tool execution success cannot override assembly failure",
    "execute after failed assembly",
)
b = f("FrontendOptions", "PlanFinalizedBitcode")
bad, config, ready = B("failed config ready")
guard(
    b,
    "stream_planning_gate",
    b.guard("finalizedStreamFailed"),
    ~And(~bad, config, ready),
    "stream planning requires a healthy backend and a consumer",
    {
        "finalizedStreamFailed": bad,
        "inProcessBackendConfig.isNone()": ~config,
        "objectReady.isNone()": ~ready,
    },
)
b = f("FrontendOptions", "PublishFinalizedBitcode")
saved0, accepted0, saved1 = B("saved0 accepted0 saved1")
need(b, "if (finalizedStreamFailed) { return }", "if (!ready(file)) { finalizedStreamFailed = true }")


def publishStep(failed, saved, accept):
    latched = Or(failed, expr(b.guard("!saved"), {"saved": saved}))
    notify = ~expr(b.guard("finalizedStreamFailed"), {"finalizedStreamFailed": latched})
    return Or(latched, And(notify, expr(b.guard("!ready"), {"ready(file)": accept}))), notify


first, _ = publishStep(bad, saved0, accepted0)
_, notify = publishStep(first, saved1, BoolVal(True))
check(
    b,
    "stream_failure_latch",
    notify,
    publishStep(bad, saved1, BoolVal(True))[1],
    And(~bad, saved0, accepted0, saved1),
    "a failed write or callback suppresses subsequent notifications",
    "reset failure between partitions",
)
b = default("CodegenAllPackages")
remaining = Int("remaining")
data = Bool("hasCHIR")
guard(
    b,
    "codegen_work_bound",
    b.guard("remaining >"),
    ~Or(remaining <= 0, ~data),
    "multi-package emission consumes only remaining live CHIR",
    {"remaining": remaining, "core.chirData.isSome()": data},
    remaining >= 0,
    change=b.guard("remaining >").replace(">", ">="),
)
