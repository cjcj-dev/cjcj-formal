"""Capture set induction and agreement between lifted function and call layouts."""

from core import Body, CL, bit, calc, grab, require, source, z


def captures(check):
    b = Body(CL, "CollectCaptures")
    require(
        b,
        "Groups(body, group, groups)",
        "for (child in groups)",
        "defined.add(param)",
        "defined.add(body.ReadExpr(expr).result)",
        "for (child in groups)",
        "for (expr in Expressions(body, child))",
        "0..body.FirstSuccessor(expr)",
        "body.Operand(expr, i)",
        "continue",
        "seen.add(value)",
        "captures.add(value)",
        "return captures.toArray()",
    )
    guard = grab(r"if \((ArenaValueTag\(value\).*?)\) \{ continue", b)
    for old, new in [
        ("ArenaValueTag(value)", "tag"),
        ("defined.contains(value)", "defined"),
        ("seen.contains(value)", "seen"),
    ]:
        guard = guard.replace(old, new)
    threshold = int(grab(r"ARENA_PARAMETER: UInt8 = (\d+)", source("ArenaIds")))
    shift = int(grab(r"id >> (\d+)", Body("ArenaIds", "ArenaValueTag")))

    def emit(v, defined, seen, g=guard):
        return z.Not(
            calc(
                g,
                value=v,
                self=me,
                tag=z.LShR(v, shift),
                ARENA_PARAMETER=threshold,
                defined=defined,
                seen=seen,
            )
        )

    me, query, param, local, v = z.BitVecs("self query param result value", 32)
    defined, seen = z.Bools("defined seen")

    # tag 0/1 = local/parameter, independent of source guard polarity.
    def free(x, own):
        return z.And(z.Extract(31, 30, x) == 0, x != me, z.Not(own))

    expected = z.And(free(v, defined), z.Not(seen))
    for name, old, repl in [
        ("parameter", "> ", ">= "),
        ("self", "value == self", "value != self"),
        ("definition", "defined", "!defined"),
        ("dedup", "seen", "!seen"),
    ]:
        check(
            b,
            "capture_filter_" + name,
            [],
            emit(v, defined, seen),
            expected,
            emit(v, defined, seen, guard.replace(old, repl)),
            "single scan step emits exactly unseen external local/parameter",
            "alter " + name + " exclusion",
        )
    # A symbolic member after any prefix. Prior set membership is an induction hypothesis.
    prior = z.Array("seen_set", z.BitVecSort(32), z.BoolSort())
    add = emit(v, defined, prior[v])
    after = z.If(add, z.Store(prior, v, True), prior)
    check(
        b,
        "capture_induction",
        [],
        after[query],
        z.Or(prior[query], z.And(query == v, free(v, defined))),
        prior[query],
        "seen membership equals prior union current free operand",
        "omit seen insertion",
    )
    group = Body(CL, "Groups")
    require(group, "all.add(group)", "body.OwnedGroups(expr)", "Groups(body, child, all)")
    vs = z.BitVecs("root0 root1 child0 child1", 32)

    def scan(child=True, exclude=True):
        flags = []
        for j, x in enumerate(vs):
            own = z.Or(x == param, z.And(exclude, x == local))
            past = z.Or(*[z.And(prev, x == vs[k]) for k, prev in enumerate(flags)])
            flags.append(z.And(j < 2 or child, emit(x, own, past)))
        return flags

    flags = scan()

    def has(fs):
        return z.Or(*[z.And(f, x == query) for f, x in zip(fs, vs)])

    member = z.And(z.Or(*[query == x for x in vs]), free(query, z.Or(query == param, query == local)))
    check(
        group,
        "capture_nested_complete",
        [],
        has(flags),
        member,
        has(scan(False)),
        "two root and two nested uses include every external data operand",
        "stop traversal at root",
    )
    check(
        b,
        "capture_two_pass",
        [],
        has(flags),
        member,
        has(scan(exclude=False)),
        "all nested definitions known before first operand scan",
        "omit result definitions",
    )
    rank = sum(bit(z.And(f, x == query)) for x, f in zip(vs, flags))
    check(
        b,
        "capture_unique",
        [],
        rank,
        bit(member),
        sum(bit(x == query) for x in vs),
        "repeated uses across groups yield one slot for each free ID",
        "append on every use",
    )
    # Pack the selected IDs into output slots, and independently derive the
    # ordinal of a queried free ID by counting distinct IDs appearing earlier.
    array = z.Array("slots", z.IntSort(), z.BitVecSort(32))
    out = array
    pos = z.IntVal(0)
    for flag, x in zip(flags, vs):
        out = z.If(flag, z.Store(out, pos, x), out)
        pos += bit(flag)
    ordinal = sum(
        bit(
            z.And(
                free(x, z.Or(x == param, x == local)),
                *[x != prev for prev in vs[:j]],
                *[query != prev for prev in vs[: j + 1]]
            )
        )
        for j, x in enumerate(vs)
    )
    check(
        b,
        "capture_first_use_order",
        [member],
        out[ordinal],
        query,
        out[pos - 1 - ordinal],
        "packed capture slot equals rank among distinct first uses",
        "reverse traversal",
    )
    expr = Body(CL, "Expressions")
    require(
        expr,
        "for (block in Blocks(body, group))",
        "firstExpr",
        "while (expr != ARENA_INVALID_ID)",
        "result.add(expr)",
        "expr = body.ReadLink(expr).next",
    )
    count, i = z.Ints("expr_count visited")
    check(
        expr,
        "capture_expression_rank",
        [i >= 0, i < count],
        count - (i + expr.count("result.add(expr)")),
        count - i - 1,
        count - i,
        "on acyclic block lists one live expression is recorded per advance",
        "omit current expression",
    )


def lifting(check):
    b = Body(CL, "CanLiftDirectCaptures")
    n, i, m = z.Ints("captures position arguments")
    limit = int(grab(r"ccMaxLiftedCaptures = (\d+)", source(CL)))
    require(
        b,
        "!ccLiftDirectCaptures",
        "captures.isEmpty()",
        "opts.enableCompileDebug",
        "OptimizationLevel.O0",
        "defaults.contains(value) || payload[5] != UInt64(ARENA_INVALID_ID)",
        "HasModalType(sig)",
        "ty == ARENA_INVALID_ID || HasModalType(ty)",
        "return OnlyDirectCallUses",
    )
    guard = (
        grab(r"if \((!ccLift.*?)\) \{", b)
        .replace("captures.isEmpty()", "empty")
        .replace("captures.size", "n")
    )

    def eligible(test):
        return z.Not(
            calc(test, ccLiftDirectCaptures=z.BoolVal(True), empty=n == 0, n=n, ccMaxLiftedCaptures=limit)
        )

    check(
        b,
        "lift_capacity",
        [n >= 0],
        eligible(guard),
        z.And(n >= 1, n <= 6),
        eligible(guard.replace(">", ">=")),
        "direct capture quota admits one through six values",
        "exclude maximum legal size",
    )
    hook = Body(CL, "OnlyDirectCallUses")
    require(
        hook,
        "if (IsReturnSlot(body, value))",
        "!DirectCall(kind) || Word(body, user, 2) != 0",
        "body.FirstSuccessor(user) == 0 || body.Operand(user, 0) != value",
        "for (i in 1u32..body.FirstSuccessor(user))",
        "body.Operand(user, i) == value",
    )
    direct, sup, callee, alias, ret = z.Bools("direct super callee alias ret")
    ok = z.Not(z.Or(ret, z.Not(direct), sup, n == 0, z.Not(callee), alias))
    check(
        hook,
        "lift_direct_safety",
        [n >= 0],
        ok,
        z.And(n > 0, direct, callee, z.Not(sup), z.Not(alias), z.Not(ret)),
        z.Not(z.Or(ret, z.Not(direct), sup, n == 0, z.Not(callee))),
        "ordinary direct use excludes return slot, super call and argument alias",
        "skip scanning argument uses",
    )
    b = Body(CL, "IsDirectOperand")
    g = (
        grab(r"return (.*?) \}", b)
        .replace("DirectCall(kind)", "direct")
        .replace("Dispatch(kind)", "dispatch")
    )
    disp = z.Bool("dispatch")
    check(
        b,
        "lift_direct_operand",
        [i >= 0],
        calc(g, index=i, direct=direct, dispatch=disp),
        z.Or(z.And(direct, i == 0), z.And(disp, i == 0)),
        calc(g.replace("== 0", "== 1"), index=i, direct=direct, dispatch=disp),
        "only call or dispatch operand zero may be a nonescaping callee",
        "classify operand one as callee",
    )
    b = Body(CL, "LiftLambda")
    require(
        b,
        "CollectCaptures",
        "!cfunc || rawCaptures.size == 0",
        "liftCaptures = !cfunc && CanLiftDirectCaptures",
        "captures = rawCaptures.map",
        "hasEnv =",
        "requiresClass =",
        "oldArgs[0..oldArgs.size - 1]",
        "oldArgs[oldArgs.size - 1]",
        "AppendArrays([envRef], argTypes)",
        "AppendArrays(capTypes, argTypes)",
        "ARENA_PARAMETER, envRef, meta: 0",
        "GET_ELEMENT_REF, [env]",
        "payload: [UInt64(i)]",
        "capTypes[i], meta: UInt32(i)",
        "substitutions[captures[i]] = capParam",
        "SetGroupParameters(root, capParams)",
        "RewriteLambdaUses",
        "CloneGroupInto",
    )
    lift, cfunc, inner, escape = z.Bools("lift cfunc inner_escape escapes")
    g = (
        grab(r"let hasEnv = (.*?) let requiresClass", b)
        .replace("captures.size", "n")
        .replace("LambdaEscapes(source, value, scope: Some(inLambda))", "inner")
    )
    env = calc(g, n=n, liftCaptures=lift, cfunc=cfunc, inner=inner)
    d = [
        n >= 0,
        z.Implies(cfunc, n == 0),
        z.Implies(lift, z.And(n > 0, n <= limit, z.Not(escape))),
        z.Implies(inner, escape),
    ]
    check(
        b,
        "lift_environment",
        d,
        env,
        z.And(z.Not(cfunc), z.Or(inner, z.And(n > 0, z.Not(lift)))),
        calc(g.replace("!liftCaptures", "liftCaptures"), n=n, liftCaptures=lift, cfunc=cfunc, inner=inner),
        "environment needed for nonlifted captures or internal escape",
        "invert direct-lift flag",
    )
    cls = grab(r"let requiresClass = (.*?) let rawName", b).replace("LambdaEscapes(source, value)", "escape")
    check(
        b,
        "lift_class",
        d,
        calc(cls, cfunc=cfunc, hasEnv=env, escape=escape),
        z.And(z.Not(cfunc), z.Or(escape, z.And(n != 0, z.Not(lift)))),
        env,
        "escaping CJ lambda gets a class even without fields",
        "allocate classes only for environment users",
    )
    rewrite = Body(CL, "RewriteLambdaUses")
    require(
        rewrite,
        "if (body.IsDeleted(user))",
        "recursive = inside.contains",
        "DirectCall(kind) && body.Operand(user, 0) == value",
        "if (direct) { 1u32 } else { 0u32 }",
        "recursive && selfEnv != ARENA_INVALID_ID",
        "{ selfEnv }",
        "AllocateEnv(",
        "let target = if (liftCaptures)",
        "AppendArrays([fn], captures)",
        "else if (selfEnv == ARENA_INVALID_ID) { [fn] }",
        "else { [fn, env] }",
        "AppendArrays(target, Operands(body, user, start: 1))",
    )
    prefix = z.If(env, 1, z.If(lift, n, 0))
    start = int(grab(r"AppendArrays\(target, Operands\(body, user, start: (\d+)", rewrite))
    target = z.If(lift, n + 1, z.If(env, 2, 1))
    check(
        rewrite,
        "lift_call_arity",
        d + [m >= 0],
        target + m + 1 - start,
        1 + prefix + m,
        target + m + 1,
        "rewritten call has function plus exactly the lifted signature arity",
        "retain original callee in argument tail",
    )
    clone = Body("ChirArenaClone", "ReserveParameters")
    require(
        clone,
        "for (i in 0..prior.len) { params.add(dst.IdAt(prior, i)) }",
        "for (i in 0..source.len)",
        "meta: UInt32(params.size)",
        "params.add(param)",
    )
    check(
        b,
        "lift_original_argument_position",
        d + [i >= 0, i < m],
        target + i - start,
        prefix + i,
        i,
        "unsubstituted source parameter metadata agrees with caller after callee removal",
        "omit prior parameter prefix",
    )
    app = Body(CL, "AppendArrays")
    sel = grab(r"if \((.*?)\) \{ first\[i\]", app).replace("first.size", "prefix")
    sub = grab(r"second\[(.*?)\]", app).replace("first.size", "prefix")
    caps, args = [z.Array(name, z.IntSort(), z.IntSort()) for name in ("caps", "args")]

    def lookup(g):
        return z.If(calc(g, i=i, prefix=n), caps[i], args[calc(sub, i=i, prefix=n)])

    check(
        app,
        "lift_parameter_order",
        [n >= 0, m >= 0, i >= 0, i < n + m],
        lookup(sel),
        z.If(i - n >= 0, args[i - n], caps[i]),
        lookup(sel.replace("< ", "<= ")),
        "pointwise prefix and suffix identity for arbitrary capture and value arrays",
        "use inclusive prefix end",
    )
    pop = Body(CL, "PopulateEnv")
    require(pop, "for (i in 0..fields.size)", "STORE_ELEMENT_REF, [fields[i], env], payload: [UInt64(i)]")
    field = z.Array("field", z.IntSort(), z.IntSort())
    check(
        pop,
        "lift_environment_roundtrip",
        [i >= 0, i < n],
        z.Store(field, i, caps[i])[i],
        caps[i],
        z.Store(field, i + 1, caps[i])[i],
        "environment store and prologue field load agree at every index",
        "shift environment stores",
    )
    b = Body(CL, "AllocateEnv")
    g = (
        grab(r"if \((captures.size .*?)\) \{", b)
        .replace("captures.size", "n")
        .replace("args.size", "m")
        .replace("CanShareEnv(body, def)", "share")
    )
    mode = z.Int("mode")
    share = z.Bool("share")
    check(
        b,
        "lift_singleton",
        [n >= 0, m >= 0, mode >= 0],
        calc(g, n=n, m=m, mode=mode, share=share),
        z.And(n + m + mode == 0, share),
        calc(g, n=0, m=m, mode=mode, share=share),
        "singleton environment excludes captured, generic or modal values",
        "share populated environments",
    )
    b = Body(CL, "Rewrite")
    require(
        b,
        "if (groupRow.returnValue == old)",
        "returnValue: replacement",
        "body.ReplaceUses(old, replacement)",
        "body.RemoveExpr(expr)",
    )
    old, new, slot = z.Ints("old new slot")
    check(
        b,
        "lift_return_slot",
        [old != new, slot != new],
        z.If(slot == old, new, slot) == new,
        slot == old,
        slot == new,
        "fresh rewritten result follows return-slot substitution",
        "leave stale result as return slot",
    )


def prove(check):
    captures(check)
    lifting(check)
