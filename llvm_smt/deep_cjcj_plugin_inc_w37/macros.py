from engine import (
    A,
    I,
    K,
    N,
    O,
    ROOT,
    absent,
    any_missing,
    bind,
    bits,
    body,
    capture,
    dispatch,
    expr,
    file,
    flags,
    group,
    local,
    member,
    proof,
    re,
    z,
)

CACHE = "m/MacroExpansionCache"
EVAL = "m/MacroEvaluation"
CALL = "m/MacroCall"
WORK = "m/MacroWorkerProtocol"
CLIENT = "m/MacroEvaluationClient"
SER = "m/MacroEvalMsgSerializer"
RES = "m/MacroCallResolve"
EXP = "m/MacroExpansion"
COMMON = "m/MacroCommon"
statuses = "INIT READY EVAL SUCCESS FAIL REEVAL FINISH ANNOTATION REEVALFAILED".split()
status = {"MacroEvalStatus." + v: i for i, v in enumerate(statuses)}


def cache():
    a, b, c, d, e, f, g, h, j = flags(9)
    x, y, w, q, r, t = bits(6)
    check, law = group(CACHE), local(CACHE)
    law(
        "independentExpansion",
        "context_free_only",
        "r",
        bind(
            "call.usedContext;call.parentMacroCall.isNone();call.children.isEmpty();call.parentNames.isEmpty();call.childMessages.isEmpty();call.items.isEmpty();call.assertParents.isEmpty();call.pendingReports.isEmpty();call.isForInterpolation",
            a,
            b,
            c,
            d,
            e,
            f,
            g,
            h,
            j,
        ),
        absent(a, N(b), N(c), N(d), N(e), N(f), N(g), N(h), j),
    )
    law(
        "Lookup",
        "pure_library_hit_eligibility",
        (0, 1),
        bind(
            'pure.isEmpty();call.libPath.isEmpty();call.methodName.isEmpty();call.packageName.isEmpty();independentExpansion(call);call.status;MacroEvalStatus.FAIL;pure.contains(call.packageName + "." + call.GetIdentifier());version.isEmpty();version;call.libraryVersion',
            a,
            b,
            c,
            d,
            e,
            w,
            4,
            f,
            x == 0,
            x,
            y,
        ),
        A(absent(a, b, c, d), e, w != 4, f, x != 0, x == y),
    )
    law(
        "Store",
        "eligible_result_commit",
        (0, 1, 2),
        bind(
            "key.isEmpty();call.isDataReady;call.status;MacroEvalStatus.FAIL;independentExpansion(call);call.libraryVersion;macroLibraryVersion(call.libPath);MacroExpandFailed(tokens);generation;call.cacheGeneration;entries.contains(key)",
            a,
            b,
            x,
            4,
            c,
            y,
            w,
            d,
            q,
            r,
            e,
        ),
        A(N(a), b, x != 4, c, y == w, N(d), q == r, N(e)),
    )

    def fifo(s):
        n = int(capture(r"MacroExpansionCache\((\d+)\)", (ROOT / file(CACHE)).read_text()))
        pos = expr(capture("next = (.*?) entries", s), {"next": x, "slots.size": n})
        return A(x >= 0, x < n, pos != I(x == n - 1, 0, x + 1))

    check("Store", "fifo_wrap", "production ring wraps at the last index", ("next + 1", "next + 2"), fifo)

    def invalidate(s):
        s.need("entries.clear()", "next = 0", "hits = 0", "misses = 0")
        gen = x + (1 if "generation++" in s else 0)
        guard = body(CACHE, "Store").g(2)
        return N(
            expr(
                guard, bind("generation;call.cacheGeneration;entries.contains(key)", gen, x, z.BoolVal(False))
            )
        )

    check(
        "Clear",
        "inflight_generation",
        "clear prevents a pre-clear miss from publishing",
        ("generation++", "generation += 0"),
        invalidate,
    )

    def mode(s):
        pairs = re.findall(r'if \((\w+(?:\.\w+)?)\) \{ "(\w+)" \} else \{ "(\w+)"', s)

        def code(remote, attr):
            env = {"remote": remote, "inv.hasAttr": attr}
            return z.Concat(
                *[
                    I(
                        env[p],
                        K(int.from_bytes(yes.encode(), "big"), 48),
                        K(int.from_bytes(no.encode(), "big"), 48),
                    )
                    for p, yes, no in pairs
                ]
            )

        return A(O(a != c, b != d), code(a, b) == code(c, d))

    check(
        "expansionKey",
        "mode_partition",
        "native, worker, attribute and plain suffixes separate all four modes",
        ('"worker"', '"native"'),
        mode,
    )
    law(
        "macroLibraryVersion@16",
        "library_stat_preconditions",
        (0, 1, 2),
        bind("path.isEmpty();name.value.isNull();buf.value.isNull();rc", a, b, c, x),
        absent(a, b, c, x != 0),
    )

    def hit(s):
        s.need("call.status = MacroEvalStatus.SUCCESS", "return true", "call.cacheKey = key", "return false")
        ready = expr(capture(r"call.isDataReady = (\w+)", s), {})
        return I(a, ready, b) != O(a, b)

    check(
        "Lookup",
        "cache_hit_ready",
        "hit installs ready data, miss leaves prior readiness",
        ("isDataReady = true", "isDataReady = false"),
        hit,
    )


def worker():
    a, b, c, d, e, f, g, h, j = flags(9)
    x, y, w, q, r, t = bits(6)
    dispatch(
        CALL,
        "MacroEvalStatusIndex",
        "status_wire_numbers",
        r"case MacroEvalStatus\.(\w+) => (\d+)",
        statuses,
        list("012345678"),
    )
    dispatch(
        CALL,
        "ItemKindIndex",
        "item_wire_numbers",
        r"case ItemKind\.(\w+) => (\d+)",
        "STRING INT BOOL TKS",
        "1 2 3 4",
    )
    dispatch(
        SER,
        "statusFromIndex",
        "worker_status_decode",
        r"case (\d+) => MacroEvalStatus\.(\w+)",
        list("01234567"),
        statuses[:-1],
    )
    dispatch(
        SER,
        "GetMacroMsgContenType",
        "message_discriminator",
        r'if \(value == "(\w+)"\) \{ return MacroMsgContent\.(\w+)',
        "DEF CALLS RESULT EXIT",
        "DEF_LIB MULTI_CALLS MACRO_RESULT EXIT_TASK",
    )
    law = local(WORK)
    bs = bits(5, 8)
    law(
        "isTextFrame",
        "legacy_frame_discriminator",
        "r",
        {"msg.size": x, **{"msg[" + str(i) + "]": v for i, v in enumerate(bs)}},
        A(x > 4, z.Concat(*bs) == int.from_bytes(b"TYPE|", "big")),
    )
    law("installSdkResult", "sdk_status_allowlist", 0, {"result.status()": x}, N(member(x, [0, 2, 3, 4])))
    law(
        "installSdkResult",
        "first_matching_unready",
        (1, 2),
        bind("IsResultForMacCall(name, pos, inv);call.isDataReady", a, b),
        absent(N(a), b),
    )

    def context(s):
        s.need("call.isDataReady = true", "return true")
        used = expr(capture(r"call.usedContext = (\w+)", s), {})
        free = body(CACHE, "independentExpansion").ret().split(" && ")[0]
        return A(a, expr(free, {"call.usedContext": used}))

    proof(
        WORK,
        "installSdkResult",
        "sdk_uncacheable",
        "SDK replies force context use even with no reports",
        ("usedContext = true", "usedContext = false"),
        context,
    )
    law = local(CLIENT)
    law(
        "IsResultForMacCall",
        "worker_correlation",
        (0, 1, 2),
        bind(
            "id;mi.macroCallDiagInfo.identifier;pos;mi.macroCallDiagInfo.identifierPos;pos.fileID;mi.macroCallDiagInfo.identifierPos.fileID",
            x,
            y,
            w,
            q,
            r,
            t,
        ),
        z.Concat(x, w, r) == z.Concat(y, q, t),
    )
    law(
        "DeserializeMacroCallsResultFromServer",
        "text_status_allowlist",
        5,
        {**status, "call.status": x},
        N(member(x, [0, 2, 3, 4])),
    )
    law(
        "DeserializeMacroCallsResultFromServer",
        "text_context_exclusion",
        6,
        bind("call.cacheKey.isEmpty();MacroEvalMsgSerializer.IsContextFreeResult(msg)", a, b),
        absent(a, b),
    )
    law(
        "LoadWorkerLibraries",
        "library_exchange_failure",
        0,
        bind("SendMacroDefTaskToServer(files);msger.ReadMsgFromSrv(msg)", a, b),
        any_missing(a, b),
    )

    def send(s):
        s.need("needSendCalls.add(call)", "call.hasSend = true", "SendMsgToSrv")
        one = expr(s.g(), {"call.hasSend": a})
        two = expr(s.g(), {"call.hasSend": O(a, one)})
        return I(one, 1, 0) + I(two, 1, 0) != I(a, 0, 1)

    proof(
        CLIENT,
        "SendMacroCallsTaskToServer",
        "send_at_most_once",
        "same call appears twice in submission list",
        ("!call.hasSend", "call.hasSend"),
        send,
    )

    def wait(s):
        pending = O(*[expr(s.g(), {"call.isDataReady": v}) for v in [a, b]])
        bypass = expr(s.g(1), {"foundEvalmc": pending})
        failure = expr(s.g(2), {"MacroProcMsger.GetInstance().ReadAllMsgFromSrv(msgList)": c})
        ok = expr(s.g(3), {"DeserializeMacroCallsResultFromServer(calls, msgList)": d})
        return O(bypass, A(N(failure), ok)) != O(A(a, b), A(c, d))

    proof(
        CLIENT,
        "WaitMacroCallsEvalResultFromServer",
        "pending_batch_progress",
        "already ready or successful read and decode",
        ("!foundEvalmc", "foundEvalmc"),
        wait,
    )
    law = local(CALL)
    law("CheckParentContext", "failed_assertion_reporting", 2, dict(success=a, report=b), absent(a, N(b)))

    def deferred(s):
        env = bind(
            "level;DiagSeverityIndex(DiagSeverity.DS_ERROR);DiagSeverityIndex(DiagSeverity.DS_WARNING)",
            x,
            y,
            w,
        )
        return N(expr(s.g(1), env)) != O(expr(s.g(2), env), expr(s.g(3), env))

    proof(
        CALL,
        "DiagReport",
        "deferred_severity_parity",
        "queued and immediate diagnostic domains coincide",
        ("&&", "||"),
        deferred,
    )

    def flush(s):
        s.need("DiagReport(level", "pendingReports.clear()", "pendingParentReports.clear()")
        again = expr(
            body(CALL, "DiagReport").g(), {"deferReports": expr(capture("deferReports = (\\w+)", s), {})}
        )
        return A(x > 0, I(again, 0, x) != x)

    proof(
        CALL,
        "FlushReports",
        "drain_pending_reports",
        "valid queued reports emitted without requeue",
        ("= false", "= true"),
        flush,
    )


def evaluation():
    a, b, c, d, e, f, g, h, j = flags(9)
    x, y, w, q, r, t = bits(6)
    law, check = local(EVAL), group(EVAL)

    def ready(s):
        env = {**status, "macCall.status": x}
        refresh = expr(s.g(1), env)
        children = [y, w, q]
        ok = [expr(s.g(2), {**env, "child.status": v}) for v in children]
        count = sum(I(k, K(1, 64), K(0, 64)) for k in ok)
        done = expr(s.g(4), {"successCount": count, "macCall.children.size": K(3, 64)})
        return A(refresh, done) != A(member(x, [0, 5, 7]), *[k == 3 for k in children])

    check(
        "IsMacroCallReadyForEval",
        "child_completion",
        "refresh requires all three successes and waiting parent status",
        ("successCount ==", "successCount !="),
        ready,
    )
    law(
        "CheckMacroCallArgs",
        "nested_validation_path",
        (0, 1),
        {
            **status,
            "macCall.status": x,
            "macCall.isOuterMost": a,
            "invocation.hasParenthesis": b,
            "invocation.nodes.isEmpty()": c,
        },
        absent(x != 1, a, b, c),
    )
    law(
        "isMacroDefUndeclared",
        "call_requires_definition",
        "r",
        bind("invocation.hasParenthesis;invocation.IsIfAvailable()", a, b),
        absent(N(a), b),
    )
    law(
        "SetMacroCallEvalResult",
        "failed_result_marker",
        1,
        {**status, "macCall.status": x, "MacroExpandFailed(invocation.newTokens)": a},
        N(A(N(a), x != 4)),
    )
    law(
        "EvalMacroCallsOnMultiThread",
        "batch_key_conflict",
        4,
        bind("batch.isEmpty();batchKeys.contains(key)", a, b),
        absent(a, N(b)),
    )

    def batch(s):
        guard = capture("completed = (\\(call.*?) \\}", s)
        state = z.BoolVal(True)
        for data, k in [(a, x), (b, y), (c, w)]:
            state = expr(guard, {**status, "completed": state, "call.isDataReady": data, "call.status": k})
        return state != absent(A(N(a), x != 4), A(N(b), y != 4), A(N(c), w != 4))

    check(
        "EvalMacroCallsOnMultiThread",
        "batch_completion",
        "each remote call is ready or failed",
        ("&& completed", "|| completed"),
        batch,
    )

    def failures(s):
        s.need("firstFailure = Some(e)", "FlushReports()", "throw e")
        first = K(-1, 8)
        for i, failed in enumerate([a, b, c]):
            first = I(A(failed, expr(s.g(), {"firstFailure.isNone()": first == -1})), i, first)
        return first != I(a, K(0, 8), I(b, K(1, 8), I(c, K(2, 8), K(-1, 8))))

    check(
        "EvaluateReadyNativeCalls",
        "first_failure_order",
        "join three tasks and preserve earliest exception",
        ("if (firstFailure", "if (!firstFailure"),
        failures,
    )

    def native(s):
        s.need("markNativeMacroFailed", "invokeAttrNativeMacro", "invokeCommonNativeMacro")
        hit = lambda k, null: expr(
            s.g(k),
            bind("macCall.invokeFunc.isNull();macCall.FindMacroDefMethod();invocation.hasAttr", null, b, d),
        )
        dispatchable = absent(hit(0, a), hit(1, c))
        return I(dispatchable, I(hit(2, c), 2, 1), 0) != I(O(c, A(a, N(b))), 0, I(d, 2, 1))

    check(
        "evaluateNativeMacro",
        "native_macro_dispatch",
        "method resolution, pointer recheck and attribute ABI",
        ("if (invocation.hasAttr", "if (!invocation.hasAttr"),
        native,
    )
    law(
        "invokeAttrNativeMacro",
        "attribute_buffer_pair",
        (0, 1),
        bind("attrPtr.value.isNull();inputPtr.value.isNull()", x == 0, y == 0),
        A(x != 0, y != 0),
    )
    law(
        "hasMacroCallToEval",
        "at_token_preflight",
        (0, 1, 2),
        bind(
            'curIndex;inputTokens.size;inputTokens[curIndex].Value();"@";isEscapedAt(inputTokens[curIndex].Begin(), escapePosVec);ParseIsBuiltinAnnotation(moduleName, inputTokens[curIndex + 1].Value(), arktsEnabled, wasmJsEnabled: wasmJsEnabled)',
            x,
            y,
            w,
            1,
            a,
            b,
        ),
        A(x < y - 1, w == 1, absent(a, b)),
    )
    law(
        "skipBracketedTokens",
        "open_delimiter_check",
        0,
        bind("idx;tokens.size;tokens[idx].kind;openKind", x, y, w, q),
        N(A(x < y, w == q)),
    )
    law(
        "skipAnnotationTokens",
        "annotation_name_guard",
        1,
        bind("idx;tokens.size;IsIdentifierOrContextualKeyword(tokens[idx].kind)", x, y, a),
        absent(x >= y, N(a)),
    )
    law(
        "CreateMacroCallsTree",
        "reevaluate_successes",
        0,
        {**status, "reEval": a, "macCall.status": x},
        N(z.Implies(a, x == 3)),
    )
    law(
        "ReEvalAfterEvalMacroCalls",
        "terminal_reevaluation",
        0,
        {**status, "macCall.status": x},
        member(x, [6, 8]),
    )
    law(
        "RefreshBuildInMacroPostionInfo",
        "nested_builtin_refresh",
        0,
        bind("macCall.parentMacroCall.isSome();IsBuiltInMacro(macCall.GetFullName())", a, b),
        absent(N(a), N(b)),
    )

    def cached(s):
        s.need("return", "EvaluateWithRuntime", "expansionCache.Store")
        stop = expr(s.g(), {"TryCachedExpansion(macCall)": A(a, b)})
        return N(stop) != O(N(a), N(b))

    check(
        "EvalOneMacroCall",
        "cache_bypasses_runtime",
        "eligible hit skips evaluation and insertion",
        ("if (Try", "if (!Try"),
        cached,
    )

    def tree(s):
        s.need(
            "return true",
            "return NeedCreateMacroCallTreeForReEval",
            "return NeedCreateMacroCallTreeForFirstEval",
        )
        env = {"macCall.isForInterpolation": a, "reEval": b}
        return O(expr(s.g(), env), I(expr(s.g(1), env), c, d)) != O(a, A(b, c), A(N(b), d))

    check(
        "NeedCreateMacroCallTree",
        "tree_selection",
        "interpolation override and re-evaluation routing",
        ("if (reEval", "if (!reEval"),
        tree,
    )
    law = local(COMMON)
    law(
        "MacroExpandFailed",
        "singleton_illegal",
        "r",
        bind("retTokens.size;retTokens[0].kind;TokenKind.ILLEGAL", x, y, 0),
        absent(x != 1, y != 0),
    )
    law(
        "isModalAfterAt",
        "adjacent_pair",
        "r",
        bind("requireAdjacent;tokens[pair].End();tokens[pair + 1].Begin()", a, x, y),
        z.Implies(a, x == y),
    )
    law("IsCurFile", "file_id_mismatch", 1, bind("fileID;token.Begin().fileID", x, y), absent(x == 0, x == y))
    law(
        "isMacroModalTrivia",
        "modal_trivia",
        "r",
        bind("kind;TokenKind.NL;TokenKind.COMMENT", x, 1, 2),
        A(x > 0, x < 3),
    )
    law = local(RES)
    law(
        "GetValidFuncDecl",
        "macro_package_only",
        2,
        bind(
            "let None <- decl.curFile;let None <- decl.curFile.getOrThrow().curPackage;decl.curFile.getOrThrow().curPackage.getOrThrow().isMacroPackage",
            N(a),
            N(b),
            c,
        ),
        any_missing(a, b, c),
    )

    def overload(s):
        env = bind("macCall.HasAttribute();argsSize1;MACRO_ATTR_ARGS;MACRO_COMMON_ARGS", a, x, 2, 1)
        left = I(expr(s.g(13), env), expr(s.g(14), env), expr(s.g(15), env))
        return A(member(x, [1, 2]), member(y, [1, 2]), x != y, I(left, x, y) != I(a, K(2, 64), K(1, 64)))

    proof(
        RES,
        "GetValidFuncDecl",
        "attribute_overload",
        "one common and one attribute overload in either order",
        ("argsSize1 == MACRO_ATTR", "argsSize1 != MACRO_ATTR"),
        overload,
    )
    law(
        "bindInvokeFunc",
        "remote_or_lsp_binding",
        2,
        bind("remote;instance.GetGlobalOptions().enableMacroInLSP", a, b),
        N(absent(a, b)),
    )
    law(
        "ResolveMacroCall",
        "definition_and_method",
        (7, 8),
        bind("BindDefinition(this, macCallFullName);bindInvokeFunc(this, remote)", a, b),
        absent(N(a), N(b)),
    )
    law = local(EXP)
    law(
        "Execute@389",
        "package_expansion_gate",
        (0,),
        bind(
            "hasNoMacros(macroCollector);macroCollector.macCalls.isEmpty();hasDefAndCallInSamePkg(macroCollector, ci.GetDiag());ci.GetDiag().GetErrorCount()",
            A(a, b),
            a,
            c,
            x,
        ),
        A(N(a), N(c), x == 0),
        u=True,
    )
    law(
        "Execute@401",
        "test_entry_required",
        1,
        bind("ci.GetGlobalOptions().enableCompileTest;ci.GetGlobalOptions().CompileExecutable()", a, b),
        absent(N(a), N(b)),
    )
    law(
        "ExpandDecl",
        "declaration_expansion",
        (0, 1),
        bind("decl.IsMemberDecl();localCollector.macCalls.isEmpty()", a, b),
        absent(a, b),
    )

    def ordering(s):
        s.need("stable: true")
        env = bind("leftPos.fileID;rightPos.fileID;leftPos;rightPos", x, y, w, q)
        lt, gt, earlier, later = [expr(s.g(i), env, True) for i in range(4)]
        p, zq = z.Concat(x, w), z.Concat(y, q)
        return O(O(lt, A(N(gt), earlier)) != z.ULT(p, zq), absent(lt, gt, earlier, later) != (p == zq))

    proof(
        EXP,
        "sortMacroCalls",
        "source_order",
        "file precedes position and equal positions tie",
        ("fileID <", "fileID <="),
        ordering,
    )


def verify():
    cache()
    worker()
    evaluation()
