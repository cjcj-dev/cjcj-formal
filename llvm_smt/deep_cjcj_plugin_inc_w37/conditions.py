from engine import (
    A,
    I,
    K,
    N,
    O,
    ROOT,
    V,
    binary,
    bind,
    bits,
    body,
    capture,
    clean,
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


def verify():
    composition()
    tag = "c/ConditionalCompilation"
    check, law = group(tag), local(tag)
    a, b, c, d, e, f, g, h, j = flags(9)
    x, y, w, q = bits(4)
    tables = "c/ConditionalCompilationTables"
    ops = "AND OR EQUAL NOTEQ LT GT LE GE".split()
    op = V("op", 8)
    for fn, allowed in [("Logic", [0, 1]), ("Judge", [2, 3]), ("Range", [4, 5, 6, 7])]:

        def wrong(s):
            actual = member(op, [ops.index(v) for v in re.findall(r"TokenKind\.(\w+)", s)])
            return I(actual, "=> true" in s, "case _ => true" in s) != member(op, allowed)

        proof(
            tables,
            "Is" + fn + "BinaryExpr",
            fn.lower() + "_operator_partition",
            "token class including unsupported operators",
            ("TokenKind." + ops[allowed[0]], "TokenKind." + ops[7 if fn != "Range" else 0]),
            wrong,
        )
    names = "BACKEND ARCH OS CJC_VERSION DEBUG TEST ENV WASM STACK_SWITCHING WASI WASIP2 WASIP3 JS".split()
    key = V("key", 8)
    t = clean((ROOT / file(tables)).read_text())

    def allowed(s):
        s.need(
            "for ((condition, ops) in CONDITION_OP)",
            "return ops.contains(op)",
            "return IsJudgeBinaryExpr(op)",
        )
        actual = member(op, [2, 3])
        for name, vals in re.findall(r"\((\w+)_STR, \[([^\]]*)\]\)", t.split("let CONDITION_VALUES")[0])[
            ::-1
        ]:
            actual = I(
                binary(s.g(), K(names.index(name), 8), key),
                member(op, [ops.index(v) for v in re.findall(r"TokenKind\.(\w+)", vals)]),
                actual,
            )
        return actual != O(
            A(member(op, [2, 3]), O(member(key, [0, 1, 2, 3, 6]), z.UGE(key, len(names)))),
            A(key == 3, member(op, [4, 5, 6, 7])),
        )

    proof(
        tables,
        "ConditionSupportsOp",
        "comparison_domain",
        "version ranges, feature bans and user key equality",
        ("==", "!="),
        allowed,
    )
    legal = "cjcj cjnative x86_64 aarch64 arm wasm32 Windows Linux macOS iOS Android OHOS WASI JS _ gnu ohos simulator android".split()
    val = V("value", 8)

    def permitted(s):
        actual = z.BoolVal(True)
        for k, vs in re.findall(r"\((\w+)_STR, \[([^\]]*)\]\)", t.split("let CONDITION_VALUES")[1])[::-1]:
            actual = I(
                binary(s.g(), K(names.index(k), 8), key),
                member(val, [legal.index(v or "_") for v in re.findall(r'"([^"]*)"', vs)]),
                actual,
            )
        return O(
            *[
                A(key == k, actual != member(val, range(l, r)))
                for k, l, r in [(0, 0, 2), (1, 2, 6), (2, 6, 14), (6, 14, 19)]
            ]
        )

    proof(
        tables,
        "ConditionValues",
        "target_value_domains",
        "exact architecture, environment, backend and OS sets",
        ("==", "!="),
        permitted,
    )
    local(tables)(
        "NormalizeConditionValue",
        "native_alias_only",
        0,
        {"conditionStr": key, "BACKEND_STR": 0, "value": val, '"cjcj"': 0},
        N(O(key != 0, val != 0)),
        steps=('return "cjnative"', "return value"),
    )
    law(
        "ResolveJudgeCondition",
        "mobile_env_redirect",
        0,
        {"conditionStr": key, "OS_STR": 2, "rightValue": val, '"Android"': 10, '"OHOS"': 11},
        A(key == 2, z.UGE(val, 10), z.ULE(val, 11)),
        steps=(
            "ENV_STR, rightValue.toAsciiLower()",
            "GetRelatedInfo(ENV_STR)",
            "GetRelatedInfo(conditionStr)",
        ),
    )
    oses = "DARWIN IOS WINDOWS LINUX WASI WASIP2 WASIP3 JS UNKNOWN".split()

    def os_map(s):
        tags = "macOS iOS Windows Linux WASI JS".split()
        out = x
        for ks, v in re.findall(r'case ([\w. |]+) => return "(\w+)"', s):
            out = I(member(y, [oses.index(k) for k in re.findall(r"OSType\.(\w+)", ks)]), tags.index(v), out)
        return A(y >= 0, y <= 8, out != I(y < 4, y, I(y < 7, 4, I(y == 7, 5, x))))

    check("GetOSType", "os_canonicalization", "all OS tags including fallback", ('"JS"', '"WASI"'), os_map)

    def features(s):
        s.need("ARCH_STR, triple.ArchToString()", "OS_STR, GetOSType(triple)")
        env = {
            "triple.os": y,
            **{"OSType." + k: i for i, k in enumerate(oses)},
            "config.debug": a,
            "config.test": b,
            "config.wasmStackSwitching": c,
            "triple.IsWasm()": d,
        }
        for p in ("p2", "p3"):
            env[p] = expr(capture("let " + p + " = (.*?) (?:let|builtin)", s), env)
        rows = re.findall(r'add\((\w+)_STR, if \((.*?)\) \{ "(\d)" \} else \{ "(\d)"', s)
        actual = {k: I(expr(v, env), int(yes), int(no)) for k, v, yes, no in rows}
        return O(
            *[
                actual[k] != I(pred, 1, 0)
                for k, pred in dict(
                    WASI=A(y >= 4, y <= 6),
                    WASIP2=y == 5,
                    WASIP3=y == 6,
                    JS=y == 7,
                    DEBUG=a,
                    TEST=b,
                    WASM=d,
                    STACK_SWITCHING=c,
                ).items()
            ]
        )

    check(
        "InitBuiltinConditionCache",
        "feature_snapshot",
        "WASI profiles and independent debug/test/stack/JS flags",
        ("|| p3", "|| p2"),
        features,
    )

    def lookup(s):
        hit = expr(s.g(), {"let Some(value) <- builtinConditionCache.get(target)": a})
        values = {"value": x, "passedCondition.get(target)": y}
        first = values[capture(r"return (.*?) \}", s)]
        result = I(hit, first, values[s.ret()])
        return O(A(a, result != x), A(N(a), result != y))

    check(
        "GetRelatedInfo",
        "builtin_shadowing",
        "command line cannot override known targets",
        ("return value", "return passedCondition.get(target)"),
        lookup,
    )
    for fn in ("Check", "Eval"):
        dispatch(
            tag,
            fn + "ConditionExpr",
            fn.lower() + "_ast_dispatch",
            r"case ASTKind\.(\w+) => return (\w+)\(",
            "BINARY_EXPR UNARY_EXPR REF_EXPR PAREN_EXPR",
            [fn + j + "Expr" for j in ("Binary", "Unary", "Ref", "Paren")],
        )

    def logic(s):
        returns = re.findall(r"return (EvalConditionExpr.*?\)\) (?:&&|\|\|) EvalConditionExpr.*?\)\))", s)
        l, r = [binary(v, a, b) for v in returns]
        return I(binary(s.g(), op, 0), l, r)

    check(
        "EvalLogicBinaryExpr",
        "conjunction_disjunction",
        "truth sets on both tokens",
        ("&&", "||"),
        lambda s: A(z.ULE(op, 1), logic(s) != I(op == 0, N(O(N(a), N(b))), N(A(N(a), N(b))))),
    )
    for fn, neg in [("EvalUnaryExpr", True), ("EvalRefExpr", False)]:
        check(
            fn,
            "negated_feature" if neg else "bare_feature",
            "missing value is false and present value has correct polarity",
            ("!=", "==") if neg else ("==", "!="),
            lambda s: (
                I(a, binary(capture(r"return (.*?) \}", s), x, 1), expr(s.ret(), {}))
                != A(a, x != 1 if neg else x == 1)
            ),
        )
    law(
        "GetBooleanCondition",
        "reject_non_boolean_builtin",
        0,
        bind("IsTargetCondition(name);ConditionSupportsOp(name, TokenKind.EQUAL)", a, b),
        N(A(a, N(b))),
    )
    law(
        "CheckAndGetUnaryCondition",
        "unary_operand_validity",
        (0, 1, 2),
        bind(
            "ue.expr.isNone();ue.expr.getOrThrow().astKind;ASTKind.REF_EXPR;relatedInfo.isNone();ue.op;TokenKind.NOT",
            a,
            x,
            2,
            b,
            y,
            7,
        ),
        A(N(O(a, b)), x == 2, y == 7),
    )
    law(
        "CheckJudgeBinaryExpr",
        "literal_shape",
        (0, 1, 2, 3),
        bind(
            "be.leftExpr.isNone();be.rightExpr.isNone();leftExpr.astKind;ASTKind.REF_EXPR;rightExpr.astKind;ASTKind.LIT_CONST_EXPR;right.kind;LitConstKind.STRING;right.siExpr.isSome()",
            a,
            b,
            x,
            1,
            y,
            2,
            w,
            3,
            c,
        ),
        A(N(O(a, b, c)), x == 1, y == 2, w == 3),
    )
    law(
        "CheckJudgeConditionExpr",
        "judge_short_circuit",
        "r",
        bind(
            "ConditionCheck(info.conditionStr, be.begin, info.rightValue);info.relatedInfo.isSome();CheckConditionOp(be, info.conditionStr)",
            a,
            b,
            c,
        ),
        N(O(N(a), N(b), N(c))),
    )
    law(
        "ConditionCheck",
        "configured_version_literal",
        (0, 1, 2),
        bind(
            "isBuiltin;isUserDefined;ConditionSupportsValue(conditionStr, right);conditionStr;CJC_VERSION_STR;IsCJCVersionLiteral(right)",
            a,
            A(N(a), b),
            c,
            x,
            3,
            d,
        ),
        A(O(a, b), c, z.Implies(x == 3, d)),
    )
    law(
        "CheckUnexpectedCfgName",
        "warning_suppression",
        0,
        bind(
            "IsTargetCondition(name);passedCondition.contains(name);expectedConditionNames.contains(name)",
            a,
            b,
            c,
        ),
        N(A(N(a), N(b), N(c))),
    )
    law(
        "CheckBinaryExpr",
        "both_operands_required",
        0,
        bind("be.leftExpr.isNone();be.rightExpr.isNone()", N(a), N(b)),
        N(A(a, b)),
        steps=("return false", "let leftValid", "let rightValid", "return leftValid && rightValid"),
    )
    law(
        "EvalBinaryExpr",
        "comparison_dispatch",
        1,
        bind(
            "IsJudgeBinaryExpr(be.op);IsRangeBinaryExpr(be.op)", member(op, [2, 3]), member(op, [4, 5, 6, 7])
        ),
        A(z.UGE(op, 2), z.ULE(op, 7)),
    )

    def cache(s):
        env = bind(
            "let Some(key) <- cacheKey;let Some(cached) <- conditionExprCache.get(key);CheckConditionExpr(condition);beforeErrCnt;diag.GetErrorCount()",
            a,
            b,
            c,
            x,
            y,
        )
        s.need(
            "return cached",
            "return false",
            "EvalConditionExpr(condition)",
            "conditionExprCache.add(key, result)",
        )
        tests = [expr(s.g(i), env) for i in range(5)]
        return A(N(A(*tests[:2])), N(tests[2]), *tests[3:]) != A(a, N(b), c, x == y)

    check(
        "EvalCachedConditionExpr",
        "memoize_clean_miss",
        "write precisely on keyable, valid, error-free misses",
        ("beforeErrCnt ==", "beforeErrCnt !="),
        cache,
    )

    def version(s):
        pairs = bits(6, 32)
        l, r = pairs[:3], pairs[3:]
        fields = "major minor patch".split()
        env = {
            prefix + "." + k: v
            for prefix, values in [("left", l), ("right", r)]
            for k, v in zip(fields, values)
        }
        actual = K(int(s.ret()), 8)
        for i in (4, 2, 0):
            actual = I(expr(s.g(i), env, True), I(expr(s.g(i + 1), env, True), K(-1, 8), K(1, 8)), actual)
        lo, hi = z.Concat(*l), z.Concat(*r)
        return actual != I(lo == hi, K(0, 8), I(z.ULT(lo, hi), K(-1, 8), K(1, 8)))

    check(
        "CompareVersion",
        "lexicographic_version",
        "unsigned triple order equals packed 96-bit order",
        ("minor <", "minor >"),
        version,
    )
    for fn, allowed in [("Eval", 4), ("EvalVersion", 8)]:

        def comparison(s):
            result = expr(s.rsplit("=> return ", 1)[1].split(" }")[0], {})
            for k, v in re.findall(r"case TokenKind\.(\w+) => return (.*?) (?=case)", s):
                result = I(op == ops.index(k), expr(v, dict(left=x, right=y, cmp=x)), result)
            rhs = 0 if allowed == 8 else y
            return result != O(
                *[
                    A(op == idx, pred)
                    for idx, pred in enumerate([x == rhs, x != rhs, x < rhs, x > rhs, x <= rhs, x >= rhs], 2)
                    if idx < allowed
                ]
            )

        check(
            fn,
            fn.lower() + "_predicate",
            "token dispatch and invalid token fallback",
            ("==", "!="),
            comparison,
        )
    law(
        "IsCJCVersionLiteral",
        "decimal_component",
        (0, 1, 2),
        bind("parts.size;part.isEmpty();part.size;part[idx]", x, y == 0, y, V("byte", 8)),
        A(x == 3, member(y, [1, 2]), z.ULE(V("byte", 8) - 48, 9)),
        u=True,
    )
    law("ParseVersionNumber", "component_limit", 1, {"value": V("acc", 32)}, z.UGE(V("acc", 32), 100), u=True)
    local("c/ConditionalCompilationCache")(
        "MakeConditionExprCacheKey",
        "cacheable_ast_domain",
        (0, 1),
        bind(
            "condition.astKind;ASTKind.BINARY_EXPR;ASTKind.UNARY_EXPR;ASTKind.REF_EXPR;ASTKind.PAREN_EXPR;AppendConditionExprCacheKey(condition, key)",
            x,
            0,
            1,
            2,
            3,
            a,
        ),
        A(z.ULT(x, 4), a),
    )
    env = bind("options.packagePaths.isEmpty();FileUtil.FileExist(filePath)", x == 0, a)
    local("c/ConditionalCompilationConfig")(
        "LoadLSPExpectedCfgNamesForKeyValueMode",
        "fallback_config_available",
        (1, 2),
        env,
        A(x != 0, a),
        ("if (options.packagePaths", "if (!options.packagePaths"),
    )


def composition():
    tag = "c/ConditionalCompilation"

    # @When only accepts ! on a Boolean reference. Construct both sides of
    # each law from the actual operator and feature-return expressions.
    def complement(s):
        p, q = flags(2)
        ref = body(tag, "EvalRefExpr")
        unary = body(tag, "EvalUnaryExpr")

        def leaf(src, v):
            return binary(capture("return (.*?) }", src), I(v, 1, 0), 1)

        def logic(left, right, op):
            arms = re.findall(r"return (EvalConditionExpr.*?\)\) (?:&&|\|\|) EvalConditionExpr.*?\)\))", s)
            return I(binary(s.g(), K(op, 8), 0), *[binary(t, left, right) for t in arms])

        return O(
            *[
                N(logic(leaf(ref, p), leaf(ref, q), i)) != logic(leaf(unary, p), leaf(unary, q), 1 - i)
                for i in (0, 1)
            ]
        )

    proof(
        tag,
        "EvalLogicBinaryExpr",
        "feature_de_morgan",
        "both De Morgan laws over valid builtin references",
        ("||", "&&"),
        complement,
    )

    def snapshot(s):
        keys = "arch vendor os env apiLevel".split()
        env = dict(zip(keys, bits(5, 16)))
        writes = dict(re.findall(r"out\.(\w+) = src\.(\w+)", s))
        return z.Concat(*[env[writes[k]] for k in keys]) != z.Concat(*env.values())

    proof(
        "c/ConditionalCompilationConfig",
        "CopyTripleInfo",
        "target_snapshot",
        "architecture, vendor, OS, environment and API level survive copying",
        ("src.arch", "src.os"),
        snapshot,
    )

    def lookup(s):
        # Distinct observations of architecture and environment.
        s.need("let triple = config.target")
        rows = dict(re.findall(r"builtinConditionCache.add\((\w+), (\w+\.\w+\(\))\)", s))
        x, y = bits(2)
        fields = {"triple.ArchToString()": x, "triple.EnvironmentToSimpleString()": y}
        return fields[rows["ARCH_STR"]] != x

    proof(
        tag,
        "InitBuiltinConditionCache",
        "target_arch_source",
        "arch comes from the selected triple even if environment differs",
        ("triple.ArchToString()", "triple.EnvironmentToSimpleString()"),
        lookup,
    )
