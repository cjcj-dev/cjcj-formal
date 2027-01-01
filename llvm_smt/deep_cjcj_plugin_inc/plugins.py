from engine import (
    A,
    I,
    K,
    N,
    O,
    V,
    absent,
    any_missing,
    bind,
    bits,
    capture,
    dispatch,
    expr,
    flags,
    fold_guard,
    group,
    local,
    member,
    predicates,
    proof,
    re,
    z,
)

RUNTIME = "p/Runtime"
HOST = "a/CompilerPlugins"
WIRE = "p/Wire"
IR = "a/PluginIr"
WASM = "a/WasmPluginHost"
HOOKS = "p/Hooks"
SDK = "p/Ir"
SYM = "a/PluginSymbols"


def runtime():
    a, b, c, d, e, f, g, h = flags(8)
    x, y, w, q, r, t = bits(6)
    check, law = group(RUNTIME), local(RUNTIME)

    def mask(s):
        s.need(
            "plugin.registerGenerators(gen)",
            "plugin.registerCheckers(checks)",
            "plugin.registerLowering(ir)",
            "return descriptor(plugin.meta, stages)",
        )
        terms = [k + ".isEmpty()" for k in ["gen.hooks", "checks.hooks", "ir.pre", "ir.post"]]
        env = dict(zip(terms, [N(k) for k in (a, b, c, d)]))
        increments = re.findall(r"stages \+= (\d+)", s)
        m = sum(I(expr(s.g(i), env), K(int(n), 64), K(0, 64)) for i, n in enumerate(increments, 1))
        return O(*[((m & (1 << i)) != 0) != v for i, v in enumerate([a, b, c, d])])

    check(
        "dispatch",
        "stage_mask_composition",
        "bit-test recovers each independent nonempty registry",
        ("stages += 4", "stages += 2"),
        mask,
    )

    def order(s):
        calls = re.findall(r"plugin.register(\w+)\(", s)
        actual = K(0, 3)
        for name in calls:
            actual = actual | I(
                dict(Generators=a, Checkers=b, Lowering=c)[name], K(1 << calls.index(name), 3), K(0, 3)
            )
        return actual != z.Concat(*[I(v, K(1, 1), K(0, 1)) for v in (c, b, a)])

    check(
        "dispatch",
        "registry_sequence",
        "generator, checker and lowering registration slots",
        ("registerGenerators", "registerCheckers"),
        order,
    )

    def hook(s):
        choices = ["gen.hooks", "checks.hooks", "ir.pre", "ir.post"]
        stages = ["on-parse", "on-sema", "on-chir-pre-opt", "on-chir-post-opt"]
        loops = re.findall(r"for \(hook in (\S+?)\)", s)
        kinds = re.findall(r'"(on-[\w-]+)"', s.split("match (stage)")[1])[:4]
        cond, left, right = re.search(r"let hooks = if \((.*?)\) \{ (.*?) \} else \{ (.*?) \}", s).groups()
        zpre = expr(cond, {"stage": x, **{'"' + k + '"': i for i, k in enumerate(stages)}})
        chosen = I(
            x == stages.index(kinds[0]),
            choices.index(loops[0]),
            I(
                x == stages.index(kinds[1]),
                choices.index(loops[1]),
                I(zpre, choices.index(left), choices.index(right)),
            ),
        )
        return A(x >= 0, x < 4, z.Int2BV(chosen, 64) != x)

    check(
        "dispatch",
        "hook_routing",
        "each wire stage selects its own hook sequence",
        ("ir.pre } else", "ir.post } else"),
        hook,
    )

    def decode(s):
        n = int(capture(r"i in 0\.\.(\d+)", s))
        shift = int(capture(r"i \* (\d+)", s))
        bs = bits(n, 8)
        return sum(z.ZeroExt(56, Bt) << (i * shift) for i, Bt in enumerate(bs)) != z.ZeroExt(
            32, z.Concat(*reversed(bs))
        )

    check(
        "decodeFieldLength",
        "little_endian_frame",
        "arbitrary four header bytes decode as UInt32",
        ("i * 8", "i * 7"),
        decode,
    )
    law(
        "decodeFieldLength",
        "reject_oversized_frame",
        (0, 1),
        bind("header.size;n;maxSize", x, y, w),
        absent(x != 4, y < 0, y > w),
    )
    law(
        "readField",
        "full_payload_required",
        (0, 1),
        bind("readExactly(header);n;readExactly(field)", x, y, w),
        A(x == 4, O(y <= 0, w == y)),
    )
    law("readExactly", "retry_only_interrupted", 0, bind("n;isReadInterrupted()", x, a), N(O(x >= 0, N(a))))

    def encode(s):
        count = int(capture(r"Array<UInt8>\((\d+)", s))
        shift = int(capture(r"i \* (\d+)", s))
        return z.Concat(
            *[z.Extract(7, 0, z.LShR(x, i * shift)) for i in reversed(range(count))]
        ) != z.Extract(31, 0, x)

    check(
        "writeField",
        "length_prefix",
        "emit low four length octets least significant first",
        ("i * 8", "i * 9"),
        encode,
    )

    def release(s):
        s.need("LibC.free(ptr)")
        return expr(s.g(), {"ptr.isNull()": x == 0}) != (x != 0)

    check("freeNative", "owned_response_release", "non-null responses released", ("!ptr", "ptr"), release)
    dispatch(
        WIRE,
        "encodeDiagnostic",
        "severity_spelling",
        r'case Severity\.(\w+) => "(\w+)"',
        "ERROR WARNING NOTE",
        "error warning note",
    )
    dispatch(
        WIRE,
        "descriptor",
        "options_wire_kind",
        r'case OptionType\.(\w+) => "(\w+)"',
        "BOOL INT STRING",
        "BOOL INT STRING",
    )
    dispatch(
        WIRE,
        "descriptor",
        "incremental_opt_in",
        r"case IncrementalMode\.(\w+) => (\w+)",
        "INPUT_HASHED FULL_REBUILD",
        "true false",
    )

    def annotation(s):
        s.need("positional.add", "else", "args[name]")
        pos = sum(I(expr(s.g(), {"name.isEmpty()": key == 0}), 1, 0) for key in (x, y, w))
        return pos + sum(I(key != 0, 1, 0) for key in (x, y, w)) != 3

    proof(
        WIRE,
        "annotation",
        "argument_partition",
        "positional and named arguments partition three input slots",
        ("if (name", "if (!name"),
        annotation,
    )

    def wrap(s):
        entries = re.findall(r"if \(let Some\(expr\) <- (\w+)\) \{ insert(\w+)\(expr\)", s)
        dest = {"Before": 1, "After": 2}
        trace = K(0, 4)
        for guard, op in entries:
            trace = I({"before": a, "after": b}[guard], (trace << 2) | dest[op], trace)
        return trace != I(a, I(b, K(6, 4), K(1, 4)), I(b, K(2, 4), K(0, 4)))

    proof(
        SDK,
        "wrapBody",
        "body_wrap_sequence",
        "optional edits emit before then after",
        ("insertBefore", "insertAfter"),
        wrap,
    )

    def unique(s):
        s.need("throw IllegalArgumentException", "params[name] = handle", 'plan.add("param"')
        return expr(s.g(), {"params.contains(name)": member(x, [y, w])}) != N(A(x != y, x != w))

    proof(
        SDK,
        "appendHiddenParam",
        "unique_hidden_name",
        "reject duplicate before handle or edit publication",
        ("if (params", "if (!params"),
        unique,
    )
    for fn in ("DeclarationGeneratorRegistry.onAnnotated", "SemaCheckerRegistry.onAnnotated"):

        def filtered(s):
            pred = capture(r"((?:!)?d\.hasAnnotation\(name\))", s)
            events = [expr(pred, {"d.hasAnnotation(name)": k}) for k in (a, b, c)]
            return O(*[p != k for p, k in zip(events, [a, b, c])])

        proof(
            HOOKS,
            fn,
            fn.split(".")[0].lower() + "_selection",
            "three declaration annotation filter preserves matching slots",
            ("d.hasAnnotation", "!d.hasAnnotation"),
            filtered,
        )
    for fn, stage, other in [("onPreOpt", "pre", "post"), ("onPostOpt", "post", "pre")]:

        def routing(s):
            dest = capture(r"(\w+)\.add\(f\)", s)
            calls = {k: I(x == (4 if k == "pre" else 8), w + 1, w) for k in ("pre", "post")}
            return (calls[dest] != w) != (x == (4 if stage == "pre" else 8))

        proof(
            HOOKS,
            fn,
            stage + "_registration",
            "registered hook contributes to its stage only",
            (stage + ".add", other + ".add"),
            routing,
        )

    def first(s):
        pred = capture(r"where (.*?)\) \{", s)
        hit = [expr(pred, {"a.name": v, "name": x}) for v in (w, q, r)]
        idx = I(hit[0], 0, I(hit[1], 1, I(hit[2], 2, -1)))
        return O(
            (idx < 0) != absent(x == w, x == q, x == r), A(x == w, idx != 0), A(x != w, x == q, idx != 1)
        )

    proof(
        "p/Model",
        "getAnnotation",
        "annotation_first_match",
        "first matching annotation wins including duplicates",
        ("==", "!="),
        first,
    )


def framing():
    a, b, c, d, e, f = flags(6)
    x, y, w, q, r = bits(5)
    law = local("p/PluginJson")
    law(
        "value",
        "node_budget",
        "check",
        bind("pos;data.size;depth;nodes", x, y, w, q),
        absent(x >= y, w >= 33, q >= 500001),
    )
    law(
        "value",
        "unique_object_key",
        "check:1",
        bind("fields.contains(key);take(b':')", a, b),
        absent(a, N(b)),
    )
    law(
        "take", "consume_matching_byte", 0, bind("pos;data.size;data[pos];c", x, y, w, q), N(A(x < y, w == q))
    )
    law(
        "spaces",
        "json_whitespace",
        "while",
        bind("pos;data.size;data[pos]", x, y, w),
        A(x < y, O(A(w >= 9, w <= 10), w == 13, w == 32)),
    )
    law(
        "readString",
        "plain_string_byte",
        "while:1",
        bind("pos;data.size;data[pos]", x, y, w),
        absent(x >= y, w < 32, w == 34, w == 92),
    )
    law("readString", "high_surrogate", 1, {"n": x}, z.LShR(x, 10) == 54, u=True)
    law("readString", "low_surrogate", "check:3", {"low": x}, z.LShR(x, 10) == 55, u=True)
    law("PluginQuote", "escape_delimiters", 1, {"code": x}, N(A(x != 34, x != 92)))

    def hex4(s):
        val = V("ch", 8)
        res = K(255, 8)
        for i in (2, 1, 0):
            sub = int(capture(r"UInt32\(ch - (\d+)", s, i))
            res = I(expr(s.g(i), {"ch": val}, True), val - sub, res)
        return O(*[A(val == ord(ch), res != int(ch, 16)) for ch in "0123456789ABCDEFabcdef"])

    proof(
        "p/PluginJson",
        "hex4",
        "unicode_hex_nibble",
        "case-independent escape decoding",
        ("ch - 55", "ch - 54"),
        hex4,
    )
    law = local(WASM)
    law(
        "LengthAt",
        "host_length_check",
        1,
        bind("length;limit;bytes.size;start", x, y, w, q),
        N(A(x <= y, x <= w - q - 4)),
    )
    law("ReadPluginFrame", "two_frames_exact_end", 0, bind("end;size;bytes.size", x, y, w), w - x != 4 + y)
    law(
        "validate",
        "reject_bad_option_name",
        0,
        bind("IsPluginName(key);keys.contains(key)", a, b),
        N(A(a, N(b))),
    )
    law(
        "validate",
        "missing_mandatory_option",
        1,
        bind('options.contains(key);spec.required("required").boolValue()', a, b),
        N(O(a, N(b))),
    )
    law(
        "ProtocolPlugin.invoke",
        "request_limits",
        1,
        bind("json.size;MAX_JSON;binary.size;MAX_CHIR", x, 1 << 24, y, 1 << 28),
        N(A(x <= 1 << 24, y <= 1 << 28)),
    )
    law(
        "ProtocolPlugin.invoke",
        "forbid_spurious_binary",
        2,
        bind("binary.isEmpty();bytes.isEmpty()", a, b),
        N(z.Implies(a, b)),
    )
    law(
        "ProtocolPlugin.invoke",
        "generator_only_source",
        3,
        bind('stage;"on-parse";result.list("sources").isEmpty()', x, 1, a),
        absent(x == 1, a),
    )
    law(
        "describe",
        "host_descriptor_domain",
        1,
        bind(
            "abi;Int64(PLUGIN_ABI_VERSION);stages;Int64(PLUGIN_ALL_STAGES);priority;Int64(Int32.Min);Int64(Int32.Max)",
            x,
            1,
            y,
            15,
            w,
            -(2**31),
            2**31 - 1,
        ),
        N(A(x == 1, z.ULT(y - 1, 15), z.SignExt(32, z.Extract(31, 0, w)) == w)),
    )

    def free(s):
        s.need(
            "throw IllegalStateException",
            "response.toString()",
            "finally",
            "freeFn(response)",
            "FreeCrtBytes(",
        )
        null = expr(s.g(), {"response.isNull()": x == 0})
        custom = expr(s.g(1), {"let Some(freeFn) <- release": a})
        return I(null, 0, I(custom, 1, 2)) != I(x != 0, I(a, 1, 2), 0)

    proof(
        WASM,
        "CallNative",
        "native_deallocator",
        "null, custom and CRT release routes",
        ("if (response", "if (!response"),
        free,
    )


def registration():
    a, b, c, d, e, f, g, h = flags(8)
    x, y, w, q, r, t = bits(6)
    check, law = group(HOST), local(HOST)

    def stable(s):
        s.need("var pos = ordered.size", "pos--", "ordered.add(item, at: pos)")
        # Insert into any sorted prefix of three. Stable rank is the number
        # of old priorities no larger than the incoming one.
        prior = bits(3, 32)
        item = V("item", 32)
        rank = z.IntVal(3)
        for i, p in reversed(list(enumerate(prior))):
            move = expr(
                s.arg("while"),
                bind("pos;ordered[pos - 1].descriptor.priority;item.descriptor.priority", rank, p, item),
            )
            rank = I(A(rank == i + 1, move), rank - 1, rank)
        return A(prior[0] <= prior[1], prior[1] <= prior[2], rank != sum(I(v <= item, 1, 0) for v in prior))

    check(
        "add",
        "stable_priority",
        "arbitrary signed priorities preserve command order on ties",
        ("priority >", "priority >="),
        stable,
    )
    law(
        "add",
        "lowering_v2_only",
        0,
        bind(
            "let Some(p) <- (plugin as ProtocolPlugin);p.v2;item.descriptor.stages;PLUGIN_STAGE_CHIR_PRE_OPT;PLUGIN_STAGE_CHIR_POST_OPT",
            a,
            b,
            x,
            4,
            8,
        ),
        A(a, b, z.Extract(3, 2, x) != 0),
    )

    def all_inc(s):
        inc = z.BoolVal(True)
        guard = capture("incremental = (.*?) var pos", s)
        for flag in (a, b, c):
            inc = expr(guard, {"incremental": inc, "item.descriptor.incremental": flag})
        return inc != absent(N(a), N(b), N(c))

    check(
        "add",
        "incremental_veto",
        "any of three plugins can require full rebuilding",
        ("incremental &&", "incremental ||"),
        all_inc,
    )

    def sequence(s):
        pred = capture(r"where (.*?)\) \{", s)
        s.need("invoke(item.plugin", "catch", "return false", "GetErrorCount()", "return false")
        live = z.BoolVal(True)
        calls = []
        for mask, err in zip((x, y, w), (a, b, c)):
            enabled = expr(pred, {"item.descriptor.stages": mask, "stage": q})
            calls.append(A(live, enabled))
            stop = expr(s.g(), {"ci.diag.GetErrorCount()": I(err, 1, 0)})
            live = A(live, N(A(enabled, stop)))
        selected = [(m & q) == q for m in (x, y, w)]
        return A(
            member(q, [1, 2, 4, 8]),
            O(
                *[
                    call != A(selected[i], *[N(A(selected[j], [a, b, c][j])) for j in range(i)])
                    for i, call in enumerate(calls)
                ],
                live != absent(*[A(sel, err) for sel, err in zip(selected, [a, b, c])]),
            ),
        )

    check(
        "run",
        "first_error_prefix",
        "stage-filtered three-hook trace stops on first selected error",
        ("GetErrorCount() !=", "GetErrorCount() =="),
        sequence,
    )
    law(
        "LoadedPlugin.init",
        "descriptor_admission",
        (0,),
        bind(
            "IsPluginName(descriptor.id);descriptor.version.isEmpty();descriptor.stages;PLUGIN_ALL_STAGES;descriptor.abiVersion;PLUGIN_ABI_VERSION",
            a,
            b,
            x,
            15,
            y,
            1,
        ),
        A(a, N(b), z.ULT(x - 1, 15), y == 1),
        u=True,
    )
    law(
        "chir",
        "verify_result_identity",
        3,
        bind("result.name;arena.name;result.literalInit;ARENA_INVALID_ID", x, y, w, -1),
        N(A(x == y, w != -1)),
    )
    law(
        "AddPluginSource",
        "source_admission",
        (0, 1, 2),
        bind(
            'IsPluginName(file);file.endsWith(".cj");sm.TryGetFileID(path).isSome();let Some(spec) <- ast.packageSpec;spec.GetPackageName();pkg.fullPackageName',
            a,
            b,
            c,
            d,
            x,
            y,
        ),
        A(a, b, N(c), z.Implies(d, x == y)),
    )

    def invalidation(s):
        s.need(
            "cache.snapshot = Some(view)",
            "return",
            "cache.summary = Some(payload)",
            "return",
            "cache.invalidate()",
        )
        env = bind(
            "let Some(p) <- (plugin as ProtocolPlugin);p.v2;RunAstHook(ci, pkg, p, ctx, id, parse, view);sources.isEmpty()",
            a,
            b,
            c,
            d,
        )
        hit = lambda k: expr(s.g(k), env)
        return N(A(hit(1), I(hit(2), hit(3), hit(5)))) != O(N(a), A(b, c), A(N(b), N(d)))

    check(
        "runAst",
        "invalidate_after_structural_edit",
        "native, v2 structural and v1 source changes evict the snapshot",
        ("!RunAstHook", "RunAstHook"),
        invalidation,
    )

    def native(s):
        env = bind(
            'dispatch.isNull();entry.isNull();GetMethodPointer(handle, "executeCHIRPlugins").isNull()',
            a,
            b,
            c,
        )
        hit = lambda k: expr(s.g(k), env)
        s.need("return ProtocolPlugin", "return LegacyPlugin", "return PluginHostRegistry.load")
        return I(hit(2), 2, I(hit(4), I(hit(5), -1, 0), 1)) != I(a, I(b, I(c, -1, 0), 1), 2)

    check(
        "LoadNativePlugin",
        "abi_precedence",
        "v2 then registry then legacy after successful initialization",
        ("!dispatch", "dispatch"),
        native,
    )
    rule = predicates("a/PluginAuthoring")
    rule(
        "SynthesizePluginEntry",
        "single_public_class",
        0,
        "entry.isEmpty();decl is ClassDecl;decl.TestAttr(Attribute.PUBLIC)",
        any_missing,
    )
    law = local("a/ExecutePlugin")
    law(
        "Execute@58",
        "native_entry_preconditions",
        (0, 1),
        bind("handle.opened;functionPointer.isNull()", a, b),
        absent(N(a), b),
    )
    law(
        "isClosed",
        "closed_resources",
        "r",
        bind("handle.opened;serializedData.isClosed()", a, b),
        absent(a, N(b)),
    )
    law(
        "FreeCachedData",
        "borrowed_input_identity",
        lambda s: capture(r"return (.*?) \}", s),
        bind("pluginResult.data.toUIntNative();serializedData.GetBufferPointer().toUIntNative()", x, y),
        N(x != y),
    )


def host_ir():
    a, b, c, d, e, f = flags(6)
    x, y, w, q, r, t = bits(6)
    law = local(IR)
    law(
        "DirectCall",
        "live_direct_apply",
        (0, 1, 2),
        bind(
            "body.IsDeleted(e);kind;ExprKind.APPLY;ExprKind.TRY_APPLY;ArenaValueTag(v);ARENA_FUNCTION",
            a,
            x,
            1,
            2,
            y,
            3,
        ),
        A(N(a), x >= 1, x <= 2, y == 3),
    )
    law(
        "rewrite",
        "rewrite_signature",
        2,
        bind(
            "accepts(target, values);result;ARENA_INVALID_ID;returnType(target);body.ReadValue(result).typeId",
            a,
            x,
            -1,
            y,
            w,
        ),
        N(A(a, O(x == -1, y == w))),
    )
    law(
        "accepts",
        "argument_and_result_slots",
        (0, 1),
        bind(
            "Int64(types.ReadType(sig).argLen);args.size;types.TypeArgument(sig, UInt32(i));body.ReadValue(args[i]).typeId",
            x,
            y,
            w,
            q,
        ),
        A(x - y == 1, w == q),
    )
    law(
        "appendParam",
        "concrete_unique_param",
        (0, 1),
        bind('isVirtualOrOverride(id);p.text("name");name', a, x, y),
        absent(a, x == y),
    )
    law("apply", "call_patch_class", 0, bind('op;"append";"rewrite";"replace"', x, 1, 2, 3), A(x > 0, x < 4))
    law(
        "apply",
        "hidden_param_once",
        (5, 6),
        bind("applied.contains(paramName);isHiddenParamOwnedByCurrentHook(p, hasCallEdit)", a, b),
        absent(a, N(b)),
        ("if (applied.contains", "if (!applied.contains"),
    )
    law(
        "isNormalFunctionExitGroup",
        "exclave_owner_gate",
        1,
        bind("owner;ARENA_INVALID_ID;ArenaExprKind(body.ReadExpr(owner).kind);ExprKind.EXCLAVE", x, -1, y, 2),
        N(A(x != -1, y == 2)),
    )
    law(
        "resolveTypeRef",
        "simple_name_resolution",
        0,
        bind("mangled.isEmpty();typeArgs.isEmpty()", x == 0, y == 0),
        (x | y) == 0,
    )
    law(
        "resolveDefinitionId",
        "qualified_name_ambiguity",
        2,
        bind("qualifiedFound;ARENA_INVALID_ID;i", x, -1, y),
        N(O(x == -1, x == y)),
    )

    def owner(s):
        env = bind(
            "ownerPlugin.isEmpty();ownerPlugin;pluginId;ownerStage.isEmpty();ownerStage;stageName;hasCallEditForCallee",
            x == 0,
            x,
            y,
            w == 0,
            w,
            q,
            a,
        )
        first = capture("return (.*?) \\}", s)
        return I(expr(s.g(), env), expr(first, env), expr(s.ret(), env)) != O(
            A(x == 0, a), A(x != 0, x == y, O(w == 0, w == q))
        )

    proof(
        IR,
        "isHiddenParamOwnedByCurrentHook",
        "hook_ownership",
        "legacy call-edit fallback or matching owner and stage",
        ("&&", "||"),
        owner,
    )

    def editing(s):
        s.need("ReportPluginReply", "view.apply(reply)")
        env = {"ci.diag.GetErrorCount()": x | y}
        return expr(s.g(2), env) != A(x == 0, y == 0)

    proof(
        IR,
        "RunIrHook",
        "diagnose_before_commit",
        "no existing or newly reported error at patch application",
        ("GetErrorCount() ==", "GetErrorCount() !="),
        editing,
    )
    law = local(SYM)
    law(
        "RunAstHook",
        "body_parse_reject",
        7,
        bind("ci.diag.GetErrorCount();beforeErrors;ast.decls.isEmpty()", x, y, a),
        N(A(x == y, N(a))),
    )
    law(
        "RunAstHook",
        "generator_type_parameters",
        3,
        bind("let Some(gen) <- target.GetGeneric();gen.typeParameters.isEmpty()", a, b),
        absent(N(a), b),
    )
    law(
        "add",
        "local_annotation_capture",
        1,
        bind("d.TestAttr(Attribute.IMPORTED);d.GetAnnotationsOrNone().isSome()", a, b),
        absent(a, N(b)),
    )
    law(
        "SafePluginTypeName",
        "type_argument_descent",
        (0, 1, 2),
        bind("t.HasTypeChildren();depth;maxDepth;t.TypeArgCount()", a, x, y, w),
        A(a, x < y, w != 0),
    )
    law(
        "EncodePluginType",
        "truncate_type_graph",
        0,
        bind("depth;maxDepth;t.HasTypeChildren()", x, y, a),
        N(A(a, x < y)),
    )
    law("visit", "cycle_check_depth", 2, {"depth": x}, x > 63)
    local("a/PluginDiagnostics")(
        "coordinate",
        "coordinate_width",
        0,
        bind("n;Int64(Int32.Max)", x, 2**31 - 1),
        z.Extract(63, 31, x) != 0,
    )
    dispatch(
        "a/PluginDiagnostics",
        "ReportPluginReply",
        "record_severity",
        r'case "(\w+)" => PluginDiagSeverity\.(\w+)',
        "error warning note",
        "ERROR WARNING NOTE",
    )
    dispatch(
        "a/DiagnosticEngine",
        "EmitPluginDiagnostic",
        "emitted_severity",
        r"case PluginDiagSeverity\.(\w+) => DiagSeverity\.(\w+)",
        "ERROR WARNING NOTE",
        "DS_ERROR DS_WARNING DS_NOTE",
    )

    def locate(s):
        env = bind(
            "let Some(file) <- sm.TryGetFileID(item.filePath);item.line;item.column;candidate.line;candidate.column;sm.GetSource(file).lineOffsets.size;sm.GetLineEnd(candidate)",
            a,
            x,
            y,
            x,
            y,
            w,
            q,
        )
        return fold_guard(s, env, [0, 1]) != absent(N(a), x <= 0, y <= 0, x > w, y > q + 1)

    proof(
        "a/DiagnosticEngine",
        "EmitPluginDiagnostic",
        "span_validation",
        "known file, positive one-based coordinates, allow one-past column",
        ("column <=", "column <"),
        locate,
    )

    def record(s):
        s.need("diag.pluginRecords.add", "diag.EmitPluginDiagnostic")
        prefix = expr(s.g(1), {"code.isEmpty()": x == 0})
        hint = expr(s.g(2), {"help.isEmpty()": absent(a, b, c)})
        return O(N(prefix) != (x != 0), N(hint) != O(a, b, c))

    proof(
        "a/PluginDiagnostics",
        "ReportPluginReply",
        "diagnostic_help",
        "emit code and combined hints, related spans and fixes",
        ("if (help", "if (!help"),
        record,
    )


def verify():
    runtime()
    framing()
    registration()
    host_ir()
