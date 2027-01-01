from engine import (
    A,
    B,
    I,
    K,
    N,
    O,
    V,
    absent,
    any_missing,
    binary,
    bind,
    bits,
    capture,
    dispatch,
    expr,
    flags,
    group,
    local,
    member,
    proof,
    re,
    z,
)

STAGES = "a/CompileStages"
CORE = "a/CompilerInstance"
STRAT = "a/CompileStrategy"
PM = "d/PackageManager"
DIAG = "b/DiagnosticEngine"
TOOL = "t/FrontendTool"
INC = "t/IncrementalCompilerInstance"
DEFAULT = "t/DefaultCompilerInstance"
stages = "LOAD_PLUGINS PARSE CONDITION_COMPILE IMPORT_PACKAGE MACRO_EXPAND AST_DIFF SEMA DESUGAR_AFTER_SEMA GENERIC_INSTANTIATION OVERFLOW_STRATEGY MANGLING SAVE_CJO CHIR CODEGEN SAVE_RESULTS".split()
methods = "PluginLoad Parse ConditionCompile ImportPackage MacroExpand IncrementalScopeAnalysis Sema DesugarAfterSema GenericInstantiation OverflowStrategy Mangling CjoSaving CHIRCompilation CodeGen ResultsSaving".split()
kinds = {"IncreKind." + k: i for i, k in enumerate("NO_CHANGE INCR ROLLBACK EMPTY_PKG INVALID".split())}


def pipeline():
    dispatch(
        STAGES,
        "CompileStageIndex",
        "stage_index",
        r"case CompileStage\.(\w+) => (\d+)",
        stages + ["COMPILE_STAGE_NUMBER"],
        [str(i) for i in range(16)],
    )
    dispatch(
        STAGES,
        "PerformStage",
        "stage_implementation",
        r"case CompileStage\.(\w+) => stages.Perform(\w+)\(",
        stages,
        methods,
    )

    def trace(s, publication_only=False):
        # Each bit denotes a successful stage callback. Unroll only forward
        # transitions, including the lowering-specific combined step.
        pipeline = re.findall(r"CompileStage\.(\w+)", capture(r"let pipeline = \[(.*?)\]", s))
        pcs = [stages.index(k) for k in pipeline]
        stride = int(capture(r"idx \+= (\d+)", s))
        end = V("stop", 8)
        init, lower = flags(2)
        succeeds = flags(15)
        env = bind(
            "stage;CompileStage.COMPILE_STAGE_NUMBER;stages.InitCompilerInstance();core.plugins.lowering;CompileStage.SAVE_CJO",
            end,
            15,
            init,
            lower,
            11,
        )
        limit = I(expr(s.g(1), env), K(len(pcs) - 1, 8), end)
        reach = [z.BoolVal(False)] * 18
        reach[0] = N(expr(s.g(0), env))
        calls = [z.BoolVal(False)] * 15
        arms = capture(r"success = (stages.*?) if", s)
        s.need("if (!success) { break }", "continue", "success = false break", "idx++")
        for i, pc in enumerate(pcs):
            active = A(reach[i], expr(s.arg("while"), dict(idx=K(i, 8), endStageNum=limit)))
            pair = expr(s.g(2), {**env, "pipeline[idx]": K(pc, 8)})
            single = A(active, N(pair))
            calls[pc] = O(calls[pc], single)
            ok = N(expr(s.g(4), {"PerformStage(stages, pipeline[idx])": succeeds[pc]}))
            reach[i + 1] = O(reach[i + 1], A(single, ok))
            if pc == 11:
                both = A(active, pair)
                first, second = [methods.index(k) for k in re.findall(r"Perform(\w+)\(", arms)]
                calls[first] = O(calls[first], both)
                run_second = succeeds[first] if "&&" in arms else N(succeeds[first])
                calls[second] = O(calls[second], A(both, run_second))
                reach[i + stride] = O(
                    reach[i + stride], A(both, binary(arms, succeeds[first], succeeds[second]))
                )
        if publication_only:
            # At the interface cutoff, successful earlier stages must reach
            # lowering. Publication must then reflect the CHIR result.
            return A(
                lower,
                end == 11,
                init,
                *succeeds[:11],
                O(N(calls[12]), calls[11] != succeeds[12], calls[13], calls[14]),
            )
        errs = []
        for flag, order in [(lower, list(range(11)) + [12, 11, 13, 14]), (N(lower), list(range(15)))]:
            passed = init
            for pc in order:
                start = 11 if pc == 12 and order[11] == 12 else pc
                errs.append(A(flag, calls[pc] != A(passed, end >= start)))
                passed = A(passed, succeeds[pc])
        return A(z.ULE(end, 15), O(*errs))

    proof(
        STAGES,
        "RunPipeline",
        "stage_prefix",
        "all stage cutoffs, initialization and 15 independent failure flags",
        ("idx <=", "idx <"),
        trace,
    )
    proof(
        STAGES,
        "RunPipeline",
        "lowering_before_publication",
        "CHIR failure suppresses CJO even at the CJO cutoff",
        ("Compilation() &&", "Compilation() ||"),
        lambda s: trace(s, publication_only=True),
    )
    a, b, c, d, e, f, g, h, j = flags(9)
    x, y, w, q, r, t = bits(6)
    law = local(STAGES)
    law(
        "RunPipeline",
        "early_dump_boundary",
        5,
        bind(
            "core.invocation.globalOptions.NeedDumpASTToScreen();idx;CompileStageIndex(CompileStage.MANGLING)",
            a,
            x,
            10,
        ),
        A(a, x <= 9),
    )
    law = local(CORE)
    for name, terms in [
        ("PerformConditionCompile", "getCompileStrategy().ConditionCompile();SynthesizePluginEntry(this)"),
        ("PerformMacroExpand", "getCompileStrategy().MacroExpand();plugins.parse(this)"),
    ]:
        law(
            name,
            name.lower() + "_hook_gate",
            lambda s: capture("let ret = (.*?) if", s),
            bind(terms, a, b),
            absent(N(a), N(b)),
        )
    law(
        "PerformSema",
        "sema_checker_precedence",
        lambda s: capture("let realSemaOk = (.*?) if", s),
        bind("ret;RunRealSema();plugins.sema(this)", a, b, c),
        absent(N(a), N(b), N(c)),
    )
    law(
        "CalculateASTCache",
        "ast_walk_preconditions",
        (0, 1, 2),
        bind("srcPkgs.isEmpty();diag.GetErrorCount();srcPkgs[0].IsEmpty()", a, x, b),
        A(N(a), x == 0, N(b)),
        steps=("kind = IncreKind.ROLLBACK", "kind = IncreKind.EMPTY_PKG", "calculator.Walk()"),
    )
    law(
        "PerformCHIRCompilation",
        "post_sema_release",
        0,
        bind(
            "options.outputMode;OutputMode.CHIR;options.emitCHIRPhase;CandidateEmitCHIRPhase.RAW;isCJLint;options.enIncrementalCompilation;options.cjdbMode",
            x,
            1,
            y,
            2,
            a,
            b,
            c,
        ),
        absent(x == 1, y == 2, a, b, c),
    )
    law(
        "PerformCHIRCompilation",
        "multi_package_ast_release",
        4,
        bind(
            "ret;plugins.lowering;srcPkgs.size;invocation.globalOptions.outputMode;OutputMode.CHIR;isCJLint",
            a,
            b,
            x,
            y,
            1,
            c,
        ),
        absent(N(a), b, x <= 1, y == 1, c),
    )
    law(
        "RunRealSema",
        "clean_js_surface",
        3,
        bind("diag.GetErrorCount();let Some(surface) <- wasmJsSurface", x, a),
        absent(x != 0, N(a)),
    )
    law(
        "FreeCHIRData",
        "retain_incremental_maps",
        1,
        bind("invocation.globalOptions.enIncrementalCompilation;invocation.globalOptions.cjdbMode", a, b),
        absent(a, b),
    )
    law(
        "ShouldWriteCacheFile",
        "cache_publication_gate",
        (0, 2, 3, 4, 5, 6, 7),
        {
            **kinds,
            **bind(
                "invocation.globalOptions.enIncrementalCompilation;invocation.frontendOptions.dumpAction;DumpAction.NO_ACTION;invocation.globalOptions.IsEmitCHIREnable();invocation.globalOptions.compileCjd;srcPkgs.size;invocation.globalOptions.compilePackage;invocation.globalOptions.srcFiles.isEmpty();invocation.globalOptions.inputObjs.isEmpty();srcPkgs[0].IsEmpty();kind",
                a,
                x,
                0,
                b,
                c,
                y,
                d,
                e,
                f,
                g,
                w,
            ),
        },
        A(a, x == 0, N(b), N(c), y == 1, O(d, N(e), f), N(g), w != 0),
    )
    law(
        "IsNeedSaveIncrCompilationLogFile",
        "incremental_log_gate",
        (0, 1, 2, 3),
        bind(
            "globalOpts.enIncrementalCompilation;globalOpts.scanDepPkg;frontOpts.dumpAction;DumpAction.NO_ACTION;globalOpts.compileCjd",
            a,
            b,
            x,
            0,
            c,
        ),
        A(a, N(b), x == 0, N(c)),
    )
    law("PrepareManglerContexts", "serial_mangling", 0, bind("parallel;groups.size", a, x), N(A(a, x > 1)))
    law(
        "CollectManglingDecls",
        "skip_unused_import",
        0,
        bind("decl.TestAttr(Attribute.IMPORTED);decl.isUsedImports", a, b),
        N(z.Implies(a, b)),
    )

    def staged(s):
        s.need(
            "InvalidateCachedInfoOnDisk",
            "CreateCacheStagingFile",
            "?? return (false",
            "WriteCachedInfoToPath",
            "Remove",
            "return (false",
            "return (true, stagedPath, finalPath)",
        )
        env = bind(
            "ShouldWriteCacheFile();InvalidateCachedInfoOnDisk();WriteCachedInfoToPath(stagedPath)", a, b, d
        )
        return A(c, *[N(expr(s.g(i), env)) for i in range(3)]) != absent(N(a), N(b), N(c), N(d))

    proof(
        CORE,
        "StageCachedInfoToDisk",
        "staging_sequence",
        "stage is returned only after invalidation, allocation and write",
        ("!Invalidate", "Invalidate"),
        staged,
    )

    def halt(s):
        s.need(
            "CollectPackageMonoItems",
            "return false",
            "ValidateAndUnsetBoxStatus",
            "return false",
            "PerformDesugarAfterInstantiation",
        )
        failed = O(*[expr(s.g(i), {"diag.GetErrorCount()": v}) for i, v in [(4, x), (5, y)]])
        return failed != ((x | y) != 0)

    proof(
        CORE,
        "PerformGenericInstantiation",
        "instantiation_errors",
        "collector and validation errors block desugaring",
        ("GetErrorCount() !=", "GetErrorCount() =="),
        halt,
    )
    law = local(STRAT)
    for name, diag in [("ConditionCompile", "basicDiag"), ("MacroExpand", "ci.diag")]:
        law(
            name,
            name.lower() + "_error_delta",
            "r",
            {"beforeErrCnt": x, diag + ".GetErrorCount()": x + y},
            y == 0,
        )
    law(
        "Parse@183",
        "cached_parse_path",
        lambda s: capture("let incrParse = (.*?) if", s),
        bind("ci.loadSrcFilesFromCache;ci.srcPkgs.isEmpty();ci.HasTypeChecker()", a, b, c),
        absent(N(a), b, c),
    )
    law(
        "ParseModule",
        "module_file_selection",
        2,
        bind("includeFileSet.isEmpty();includeFileSet.contains(filename)", a, b),
        N(absent(a, b)),
    )
    law(
        "ParseAndMergeCjds",
        "serial_cjd_parse",
        1,
        bind("option.jobs.hasValue;option.jobs.value", a, x),
        absent(N(a), x != 1),
    )

    def refresh(s):
        env = {
            "state": x,
            "SrcCodeChangeState.UNCHANGED": 0,
            "SrcCodeChangeState.DELETED": 3,
            "SrcCodeChangeState.ADDED": 2,
        }
        skip, delete, replace = [expr(s.g(i), env) for i in range(3)]
        s.need(
            "DeleteFileInPackage", "deletedFiles.add", "continue", "DeleteFileInPackage", "fileInfoQueue.add"
        )
        return A(
            z.ULT(x, 4),
            O(absent(skip, delete) != member(x, [1, 2]), A(N(skip), O(delete, replace)) != member(x, [1, 3])),
        )

    proof(
        STRAT,
        "BuildFileInfoQueueFromCache",
        "source_change_transitions",
        "enqueue changes/additions and remove old versions or deletions",
        ("state !=", "state =="),
        refresh,
    )


def graph():
    # A three-vertex graph with six independent edges. Vertices receive
    # discovery indices on entry. Popping through u removes exactly the active
    # vertices with index >= index[u]. Compare the result to transitive closure.
    def tarjan(s):
        s.need(
            "ctx.nextIndex++",
            "stack.add(u)",
            "TarjanForSCC(ctx, stack, w)",
            "stack.remove",
            "ctx.onStack.remove",
            "infos.add(v)",
            "if (v.fullPackageName == u.fullPackageName)",
            "break",
            "orderedPackageInfos.add(infos)",
        )
        vs = range(3)
        edges = {(i, j): B(f"e{i}{j}") if i != j else z.BoolVal(False) for i in vs for j in vs}
        zero = K(0, 5)
        idx = [zero] * 3
        low = [zero] * 3
        rank = [zero] * 3
        on = [z.BoolVal(False)] * 3
        serial = epoch = zero

        def visit(u, active, path):
            nonlocal serial, epoch
            serial = I(active, serial + 1, serial)
            idx[u] = I(active, serial, idx[u])
            low[u] = I(active, serial, low[u])
            on[u] = O(on[u], active)
            for v in vs:
                if v == u:
                    continue
                has = A(active, edges[u, v])
                fresh = expr(s.g(0), {"ctx.indices.contains(w.fullPackageName)": idx[v] != 0})
                back = expr(s.g(2), {"ctx.onStack.contains(w.fullPackageName)": on[v]})
                if v not in path:
                    visit(v, A(has, fresh), path + [v])
                lhs = low[u]
                child = I(expr(s.g(1), dict(currentLow=lhs, childLow=low[v])), lhs, low[v])
                prev = I(expr(s.g(3), dict(currentLow=lhs, childIndex=idx[v])), lhs, idx[v])
                low[u] = I(has, I(fresh, child, I(back, prev, lhs)), lhs)
            root = A(active, binary(s.g(4), low[u], idx[u]))
            epoch = I(root, epoch + 1, epoch)
            for v in vs:
                pop = A(root, on[v], idx[v] >= idx[u])
                rank[v] = I(pop, epoch, rank[v])
                on[v] = A(on[v], N(pop))

        for u in vs:
            visit(u, idx[u] == 0, [u])

        def reaches(i, j):
            k = 3 - i - j
            return O(edges[i, j], A(edges[i, k], edges[k, j]))

        bad = [rank[i] == 0 for i in vs]
        for i in vs:
            for j in vs:
                if i != j:
                    bad.append(A(reaches(i, j), I(reaches(j, i), rank[j] != rank[i], rank[j] >= rank[i])))
        return O(*bad)

    proof(
        PM,
        "TarjanForSCC",
        "three_package_topology",
        "all 64 directed graphs, SCC equality and transitive dependency-first order",
        ("currentLow < childIndex", "currentLow > childIndex"),
        tarjan,
    )

    def resolve(s):
        s.need(
            "CollectDeps(pkgs)",
            "TarjanForSCC",
            "for (component in orderedPackageInfos)",
            "pkgs[pkgIndex] = pkg",
            "pkgIndex++",
        )
        pred = capture(r"ret = (ret .*?) for", s)
        state = z.BoolVal(True)
        sizes = bits(3, 8)
        for n in sizes:
            state = expr(pred, {"ret": state, "component.size": n})
        return state != (z.Concat(*sizes) == 0x010101)

    proof(
        PM,
        "ResolveDependence",
        "multi_component_acceptance",
        "all three component sizes must be one",
        ("ret &&", "ret ||"),
        resolve,
    )

    def dedup(s):
        s.need("return", "values.add(value)")
        x, y, w = bits(3)
        return O(*[binary(s.g(), v, x) for v in [y, w]]) != N(A(x != y, x != w))

    proof(
        PM,
        "AddUniqueInfo",
        "edge_deduplication",
        "two prior imports with symbolic package names",
        ("==", "!="),
        dedup,
    )


def budget():
    a, b, c = flags(3)
    x, y, w = bits(3)

    def limit(s):
        env = bind(
            "diag.GetIsEmitter();let Some(limit) <- diag.GetMaxNumOfDiags();diag.GetErrorPrintCount();limit",
            a,
            b,
            x,
            y,
        )
        enabled = N(expr(s.g(), env))
        blocked = A(expr(s.g(1), env), expr(s.g(2), env, True))
        return A(enabled, N(blocked)) != A(a, O(N(b), z.ULT(x, y)))

    proof(
        DIAG,
        "EmitDiagnose",
        "diagnostic_budget",
        "optional UInt64 limit halts output at equality for all severities",
        (">=", ">"),
        limit,
    )

    def cap(s):
        count = x
        for error in (a, b, c):
            stop = binary(s.g(2), count, y, True)
            count = I(A(N(stop), error), count + 1, count)
        return A(z.ULE(x, y), O(z.UGT(count, y), z.ULT(count, x)))

    proof(
        DIAG,
        "EmitDiagnose",
        "budget_induction",
        "three mixed severities never cross a configured error cap",
        (">=", ">"),
        cap,
    )
    local(DIAG)(
        "CanBeEmitted",
        "category_precedence",
        lambda s: capture(r"(DiagCategoryIndex\(category\).*?) \}", s),
        bind("DiagCategoryIndex(category);DiagCategoryIndex(first)", x, y),
        N(x > y),
    )
    local(DIAG)(
        "HandleDiagnose@565",
        "deferred_categories",
        7,
        bind("diagnostic.diagCategory;DiagCategory.LEX;DiagCategory.PARSE;DiagCategory.CHIR", x, 0, 1, 2),
        z.ULT(x, 3),
    )


def tools():
    a, b, c, d, e, f, g, h, j = flags(9)
    x, y, w, q, r, t = bits(6)
    check, law = group(TOOL), local(TOOL)
    law(
        "ConfigureIncrementalCompilation",
        "disable_incompatible_cache",
        0,
        bind("opts.freestanding;opts.target.os;OSType.JS", a, x, 1),
        N(A(N(a), x != 1)),
        steps=("opts.enIncrementalCompilation = false",),
    )
    law(
        "NeedCreateIncrementalCompilerInstance",
        "incremental_selection",
        "r",
        bind(
            "opts.enIncrementalCompilation;opts.mock;MockMode.ON;opts.enableCoverage;opts.outputMode;OutputMode.CHIR;opts.commonPartCjos.isEmpty()",
            a,
            x,
            1,
            b,
            y,
            1,
            c,
        ),
        absent(N(a), x == 1, b, y == 1, N(c)),
    )

    def select(s):
        s.need(
            "return IncrementalCompilerInstance",
            "return CjdCompilerInstance",
            "return DefaultCompilerInstance",
        )
        env = bind(
            "NeedCreateIncrementalCompilerInstance(invocation.globalOptions);invocation.globalOptions.compileCjd",
            a,
            b,
        )
        return I(expr(s.g(), env), 2, I(expr(s.g(1), env), 1, 0)) != I(A(b, N(a)), 1, I(a, 2, 0))

    check(
        "CreateCompilerInstance",
        "strategy_precedence",
        "incremental, CJD and default instance selection",
        ("if (Need", "if (!Need"),
        select,
    )

    def driver(s):
        s.need(
            "instance.close()",
            "StageCachedInfoToDisk()",
            "return false",
            "pendingCachedAstStagePath",
            "pendingCachedAstFinalPath",
            "return true",
        )
        return A(expr(s.g(), {"ExecuteCompile(instance)": a}), N(expr(s.g(2), dict(ok=b)))) != absent(
            N(a), N(b)
        )

    check(
        "ExecuteFrontendByDriver",
        "driver_handoff",
        "publish pending paths only on successful compile and staging",
        ("!ok", "ok"),
        driver,
    )

    def direct(s):
        env = bind(
            "InitializeCompilerInvocation(invocation, args);globalOptions.showUsage;globalOptions.enableVerbose;globalOptions.printVersionOnly;TempFileManager.Instance().Init(globalOptions, true);ExecuteCompile(instance);instance.UpdateAndWriteCachedInfoToDisk()",
            a,
            b,
            c,
            d,
            e,
            f,
            g,
        )
        test = lambda i: expr(s.g(i), env)
        ok = A(N(test(0)), O(test(3), A(test(4), test(5)), A(N(test(6)), test(7), N(test(9)))))
        return ok != A(a, O(b, d, A(e, f, g)))

    check(
        "ExecuteFrontendWithResult",
        "direct_exit_status",
        "usage and version bypass or complete publication",
        ("!instance.Update", "instance.Update"),
        direct,
    )
    law(
        "CompileInputs",
        "object_only_branch",
        3,
        bind(
            "globalOptions.compilePackage;globalOptions.srcFiles.isEmpty();globalOptions.inputObjs.isEmpty()",
            a,
            b,
            c,
        ),
        absent(a, N(b), c),
    )
    law(
        "CompileInputs",
        "interface_exclusions",
        2,
        bind("opts.dumpAction;DumpAction.NO_ACTION;globalOptions.inputObjs.isEmpty()", x, 0, a),
        N(A(x == 0, a)),
    )

    def emit(s):
        env = bind(
            "instance.Compile(stage: CompileStage.CHIR);isEmitCHIR;globalOptions.outputMode;OutputMode.CHIR",
            a,
            b,
            x,
            1,
        )
        code = A(N(expr(s.g(5), env)), expr(s.g(6), env))
        save = A(a, expr(s.g(7), {**env, "res": I(code, c, True)}))
        return O(code != A(a, N(b), x != 1), save != A(a, N(b), O(x == 1, c)))

    check(
        "CompileInputs",
        "codegen_before_save",
        "ordinary mode skips save after failed codegen and emit-only skips both",
        ("!isEmitCHIR && res", "!isEmitCHIR || res"),
        emit,
    )
    law(
        "PerformDumpAction",
        "dump_success",
        "r",
        bind("ret;instance.diag.GetErrorCount()", a, x),
        absent(N(a), x != 0),
    )

    def empty(s):
        env = bind(
            "globalOptions.scanDepPkg;globalOptions.compilePackage;globalOptions.inputCjoFile.isEmpty();globalOptions.srcFiles.isEmpty();globalOptions.commonPartChirs.isEmpty();globalOptions.inputObjs.isEmpty()",
            a,
            b,
            c,
            d,
            e,
            f,
        )
        return I(expr(s.g(), env), expr(capture(r"return (.*?) \}", s), env), expr(s.ret(), env)) != A(
            N(b), O(A(a, c), A(N(a), d, e, f))
        )

    check(
        "IsEmptyInputFile",
        "input_mode_partition",
        "dependency scan and normal input domains",
        ("if (globalOptions", "if (!globalOptions"),
        empty,
    )
    law(
        "HandleEmptyInputFileSituation",
        "missing_source_diagnosis",
        0,
        bind(
            "globalOptions.scanDepPkg;globalOptions.srcFiles.isEmpty();globalOptions.commonPartChirs.isEmpty();globalOptions.inputObjs.isEmpty()",
            a,
            b,
            c,
            d,
        ),
        absent(a, N(b), N(c), N(d)),
    )
    dispatch(
        TOOL,
        "ConfigureFrontendDiagnostics",
        "diagnostic_format",
        r"case OptionDiagFormat\.(\w+) => BasicDiagFormat\.(\w+)",
        "JSON NO_COLOR DEFAULT",
        "JSON NO_COLOR DEFAULT",
    )
    law(
        "ConvertBuiltinLibraryBaseToCjo",
        "canonical_builtin_roundtrip",
        4,
        bind("converted.isEmpty();converted;normalizedName", x == 0, x, y),
        absent(x == 0, x != y),
    )
    law = local(DEFAULT)
    law(
        "CompileCjoInterface",
        "interface_requires_clean_diagnostics",
        0,
        bind("Compile(stage: CompileStage.SAVE_CJO);diag.GetErrorCount()", a, x),
        N(A(a, x == 0)),
    )
    law(
        "ShouldSaveCjoForOutputMode",
        "cjo_output_modes",
        "r",
        bind(
            "invocation.globalOptions.outputMode;OutputMode.STATIC_LIB;OutputMode.SHARED_LIB;OutputMode.OBJ",
            x,
            1,
            2,
            3,
        ),
        A(x >= 1, x <= 3),
    )
    law(
        "CodegenAllPackages",
        "multi_package_loop",
        "while",
        bind("remaining;core.chirData.isSome()", x, a),
        absent(x <= 0, N(a)),
    )

    def paths(s):
        cond = expr(s.g(1), {"STANDARD_LIBS.contains(pkg.fullPackageName)": a})
        arms = re.search(r"let saveFileWithAbsPath = if .*?\{ (.*?) \} else \{ (.*?) \}", s)
        env = bind(
            "invocation.globalOptions.enableCompileDebug;invocation.globalOptions.enableCoverage", b, c
        )
        return I(cond, expr(arms[1], env), expr(arms[2], env)) != O(c, A(b, N(a)))

    proof(
        DEFAULT,
        "SaveCjo",
        "source_path_policy",
        "coverage always preserves paths, debug only outside standard libraries",
        ("||", "&&"),
        paths,
    )

    def fold(s):
        test = capture(r"ret = (ret .*?) \}", s)
        state = z.BoolVal(True)
        for success in (a, b, c):
            state = expr(test, {"ret": state, "SaveCjo(pkg)": success})
        return state != absent(N(a), N(b), N(c))

    proof(
        DEFAULT,
        "SaveCjos",
        "multi_interface_failure",
        "any failed package write fails the entire save",
        ("&&", "||"),
        fold,
    )
    proof(
        "t/CjdCompilerInstance",
        "PerformResultsSaving",
        "cjd_save_failure",
        "CHIR output path combines all three CJD save results",
        ("&&", "||"),
        fold,
    )


def fallback(s, kind, p, dups, split, save, cjo, apc, lto, obj, bc):
    env = {
        **kinds,
        **bind(
            "core.pluginsSupportIncremental;core.declsWithDuplicatedRawMangleName.isEmpty();CheckCachedSplitInfo(packageValue.fullPackageName, options);ShouldSaveCjoForOutputMode();PublishedCjoMatchesCache(options, packageValue.fullPackageName);options.aggressiveParallelCompileSplitNum.hasValue;options.IsLTOEnabled();CheckCachedObjFile(options, increRes.cacheInfo);CheckCachedBitcodeInfoForLTO(options, increRes.cacheInfo)",
            p,
            N(dups),
            split,
            save,
            cjo,
            apc,
            lto,
            obj,
            bc,
        ),
    }

    def test(i):
        return expr(s.g(i), {**env, "increRes.kind": kind})

    s.need(
        "kind = IncreKind.ROLLBACK",
        "kind = IncreKind.ROLLBACK",
        "IncrementalScopeAnalysis(",
        "SaveCompilationResult(increRes)",
    )
    forced = O(test(1), test(2))
    kind = I(A(test(3), test(4)), 2, kind)
    unchanged = test(5)
    for i in range(6, 10):
        kind = I(A(unchanged, test(i)), 2, kind)
    return I(forced, 2, kind)


def incremental():
    a, b, c, d, e, f, g, h, j = flags(9)
    x, y, w, q, r, t = bits(6)
    check, law = group(INC), local(INC)

    def roll(s):
        out = fallback(s, x, a, b, c, d, e, f, g, h, j)
        good = A(a, N(b), I(x == 1, c, I(x == 0, A(z.Implies(d, e), z.Implies(f, c), I(g, j, h)), True)))
        return A(z.ULT(x, 4), out != I(good, x, 2))

    check(
        "PerformIncrementalScopeAnalysis",
        "rollback_matrix",
        "plugin veto, duplicate, CJO, split, object and LTO validation",
        ("!options.IsLTOEnabled", "options.IsLTOEnabled"),
        roll,
    )
    law(
        "SaveCompilationResult",
        "imported_inline_capture",
        3,
        bind("changed.TestAttr(Attribute.IMPORTED);changed.IsFunc();IsGlobalOrStaticVar(changed)", a, b, c),
        O(A(a, b), A(a, c)),
    )
    law(
        "CheckCachedSplitInfo",
        "split_and_apc",
        (0, 1, 2),
        bind(
            "FileUtil.FileExist(cgCachePath);splitNum.isNone();splitNum.getOrThrow();options.aggressiveParallelCompileSplitNum.hasValue;cachedAPCSplitNum.isNone();cachedAPCSplitNum.getOrThrow();options.aggressiveParallelCompileSplitNum.value",
            a,
            b,
            x,
            c,
            d,
            y,
            w,
        ),
        A(a, N(b), x != 0, z.Implies(c, A(N(d), y == w))),
    )
    for fn, label in [("CheckCachedObjFile", "object"), ("CheckCachedBitcodeInfoForLTO", "bitcode")]:

        def files(s):
            s.need("for (fileName in cachedInfo.bitcodeFilesName)", "return false", "return true")
            return O(*[expr(s.g(), {"FileUtil.FileExist(objFile)": k}) for k in (a, b, c)]) != any_missing(
                a, b, c
            )

        check(
            fn,
            label + "_presence",
            "one missing artifact prevents reuse of three partitions",
            ("!FileUtil", "FileUtil"),
            files,
        )

    def match(s):
        env = bind("ok;bytes.isEmpty();exists;bytes;output", a, b, c, x, y)
        return A(N(expr(s.g(), env)), expr(s.ret(), env)) != absent(N(a), b, N(c), x != y)

    check(
        "PublishedCjoMatchesCache",
        "cjo_identity",
        "both reads, nonempty cache and identical output",
        ("bytes ==", "bytes !="),
        match,
    )

    def codegen(s):
        s.need(
            "LoadCachedCodegenResult",
            "return true",
            "InvalidateCachedInfoOnDisk",
            "return false",
            "CodegenAllPackages",
            "RegisterCjoOutputs",
        )
        env = {
            **kinds,
            **bind("kind;core.InvalidateCachedInfoOnDisk();ret;ShouldSaveCjoForOutputMode()", x, a, b, c),
        }
        calls = absent(*[expr(s.g(i), env) for i in (0, 1)])
        return O(calls != A(x != 0, a), A(calls, expr(s.g(2), env)) != A(a, b, c, x != 0))

    check(
        "PerformCodeGen",
        "invalidate_before_codegen",
        "stale metadata invalidated before overwriting artifacts",
        ("!core.Invalidate", "core.Invalidate"),
        codegen,
    )
    law(
        "PerformGenericInstantiation",
        "external_mangle_collection",
        3,
        bind("decl.IsExportedDecl();decl.linkage;Linkage.EXTERNAL;decl.mangledName.isEmpty()", a, x, 1, b),
        absent(a, x != 1, b),
    )
    law("PerformResultsSaving", "signature_write_gate", 2, bind("ret;pkg.IsEmpty()", a, b), absent(N(a), b))
    law(
        "LoadCachedCodegenResult",
        "partitioned_output",
        lambda s: capture(r"let isPartitionSet = (.*?) for", s),
        bind("invocation.globalOptions.outputMode;OutputMode.OBJ;files.size", x, 1, y),
        absent(x == 1, y <= 1),
    )
    for fn, idx in [
        ("PerformSema", 3),
        ("PerformOverflowStrategy", 0),
        ("PerformDesugarAfterSema", 0),
        ("PerformGenericInstantiation", 0),
        ("PerformMangling", 0),
        ("PerformCHIRCompilation", 0),
        ("PerformCjoSaving", 4),
    ]:

        def skip(s):
            s.need("return true", "super." + fn + "(")
            guard = expr(s.g(idx), {**kinds, "kind": x})
            return A(z.ULT(x, 4), I(guard, True, a) != O(a, absent(x == 1, x == 2)))

        check(
            fn,
            fn.lower() + "_skip",
            "no change and empty succeed without delegating, otherwise propagate stage result",
            ("NO_CHANGE ||", "NO_CHANGE &&"),
            skip,
        )


def verify():
    chir_order()
    pipeline()
    graph()
    budget()
    tools()
    incremental()


def chir_order():
    def consume(s):
        # Build-order entries are singleton SCCs on this path. Three package
        # identities and any input permutation, plus any first failure.
        s.need(
            "GetBuildOrders()",
            "for (group in pkgsOrderedCHIR)",
            "group[0].fullPackageName",
            "remove(at: index)",
            "GenerateCHIRForPkg(pkg)",
            "break",
            "remove(at: 0)",
        )
        pending = bits(3, 8)
        outcomes = flags(3)
        ret = z.BoolVal(True)
        live = [z.BoolVal(True)] * 3
        bad = []
        for order in range(3):
            prior = A(*outcomes[:order]) if order else z.BoolVal(True)
            for i, name in enumerate(pending):
                actual = expr(s.g(3), {"sourcePackagesCHIR[index].fullPackageName": name, "wanted": order})
                found = A(live[i], actual)
                invocation = A(ret, found)
                bad.append(invocation != A(prior, name == order))
                result = expr(
                    capture(r"ret = (ret .*?) break", s),
                    {"ret": ret, "GenerateCHIRForPkg(pkg)": outcomes[order]},
                )
                ret = I(found, result, ret)
                live[i] = A(live[i], N(found))
        return A(z.Distinct(*pending), *[z.ULT(x, 3) for x in pending], O(*bad, *live))

    proof(
        CORE,
        "PerformCHIRCompilation",
        "consume_scc_order",
        "any input permutation, singleton components and short-circuit after first failure",
        ("== wanted", "!= wanted"),
        consume,
    )
