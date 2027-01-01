"""Type-state order, dispatch agreement and erasure eligibility."""

import re

import z3 as z

from core import DEVIRT, ROOT, SMALL, TYPE, body, check, cj, require


def invalid_id():
    text = (ROOT / "packages/chir/src/ArenaIds.cj").read_text()
    return int(re.search(r"let ARENA_INVALID_ID: UInt32 = (0x[\dA-F_]+)u32", text)[1], 16)


def types():
    # Disjoint tags above the UInt32 identifier range model the private sum type.
    invalid = invalid_id()
    bot, top = [z.BitVecVal(invalid + n, 33) for n in (1, 2)]
    x, y, w = z.BitVecs("x y w", 33)
    exact = lambda v: z.ULT(v, invalid)
    valid = z.And(*[z.Or(exact(v), v == bot, v == top) for v in (x, y, w)])
    le = lambda a, b: z.Or(a == bot, b == top, a == b)
    src = body(TYPE, "ArenaTypeFact.Join")
    first, second, test, same, diff, other = src.read(
        r"FactBottom, _\) => (\w+) case \(_, ArenaTypeFactRepr.FactBottom\) => (\w+) .*?"
        r"if \((a .*? b)\) \{ (\w+) \} else \{ ArenaTypeFact\(ArenaTypeFactRepr.(\w+)\) \} "
        r"case _ => ArenaTypeFact\(ArenaTypeFactRepr.(\w+)\)"
    )

    def join(a, b, edit=""):
        arms = {"this": a, "other": b, "FactTop": top, "FactBottom": bot}
        conflict = {"left": a, "right": b, "bottom": bot}.get(edit, arms[diff])
        compare = cj(test, {"a": a, "b": b})
        pair = z.If(compare, top if edit == "promote" else arms[same], conflict)
        return z.If(
            a == bot,
            bot if edit == "identity" else arms[first],
            z.If(
                b == bot,
                arms[second],
                z.If(z.And(exact(a), exact(b)), pair, a if edit == "absorb" else arms[other]),
            ),
        )

    laws = [
        ("commutative", lambda j: j(x, y) == j(y, x), "left"),
        ("associative", lambda j: j(j(x, y), w) == j(x, j(y, w)), "bottom"),
        ("idempotent", lambda j: j(x, x) == x, "promote"),
        ("bottom_identity", lambda j: z.And(j(x, bot) == x, j(bot, x) == x), "identity"),
        ("top_absorbing", lambda j: z.And(j(x, top) == top, j(top, x) == top), "absorb"),
        ("upper_bound", lambda j: z.And(le(x, j(x, y)), le(y, j(x, y))), "right"),
        ("least", lambda j: z.Implies(z.And(le(x, w), le(y, w)), le(j(x, y), w)), "promote"),
        ("monotone", lambda j: z.Implies(le(x, y), le(j(x, w), j(y, w))), "left"),
        ("conflict", lambda j: z.Implies(z.And(exact(x), exact(y), x != y), j(x, y) == top), "left"),
    ]
    for name, law, edit in laws:
        yield check(
            src,
            "type_join_" + name,
            "exact type join " + name,
            "change join arm to " + edit,
            valid,
            law(join),
            law(lambda a, b, edit=edit: join(a, b, edit)),
        )
    src = body(TYPE, "ArenaTypeFact.Of")
    guard = src.read(r"if \((id .*?)\) \{")
    src.need(
        "ArenaTypeFact(ArenaTypeFactRepr.FactTop)",
        "else { ArenaTypeFact(ArenaTypeFactRepr.FactExact(id)) }",
    )
    ident = z.BitVec("id", 32)
    wide = z.ZeroExt(1, ident)
    made = z.If(cj(guard, {"id": ident, "ARENA_INVALID_ID": invalid}), top, wide)
    yield check(
        src,
        "type_no_invalid_exact",
        "constructor excludes invalid payload",
        "always construct Exact",
        True,
        z.Or(exact(made), made == top),
        exact(wide),
    )
    proj = body(TYPE, "ArenaTypeFact.ExactType")
    proj.need("case ArenaTypeFactRepr.FactExact(id) => id", "case _ => ARENA_INVALID_ID")
    project = lambda t: z.If(exact(t), z.Extract(31, 0, t), z.BitVecVal(invalid, 32))
    actual = project(join(x, y))
    yield check(
        proj,
        "type_project_join",
        "exposed type is consistent with every nonbottom input",
        "project only left fact",
        valid,
        z.Implies(
            actual != invalid,
            z.And(z.Or(x == bot, project(x) == actual), z.Or(y == bot, project(y) == actual)),
        ),
        z.Implies(project(x) != invalid, z.Or(y == bot, project(y) == project(x))),
    )
    update = body(TYPE, "ArenaTypeAnalysis.Update")
    update.need(
        "let next = concrete[i].Join(fact)",
        "if (concrete[i] == next) { return false }",
        "concrete[i] = next return true",
    )
    height = lambda t: z.If(t == bot, 0, z.If(t == top, 2, 1))
    rising = lambda t: z.Implies(x != t, height(t) > height(x))
    yield check(
        update,
        "type_update_progress",
        "a change strictly increases lattice height",
        "overwrite with incoming fact",
        valid,
        rising(join(x, y)),
        rising(y),
    )
    cast = body(TYPE, "ArenaTypeAnalysis.Transfer")
    cast.need(
        "if (source == ARENA_INVALID_ID || dest == ARENA_INVALID_ID) { return ArenaTypeFact.Top }",
        "if (input.IsBottom()) { return ArenaTypeFact.Bottom }",
        "return ArenaTypeFact.Of(ty)",
    )
    pred = cast.read(r"if \((ty != ARENA_INVALID_ID .*?)\) \{ return ArenaTypeFact.Of\(ty\)")
    a, b = z.Bools("compatible_source compatible_destination")
    env = {
        "ty": project(x),
        "ARENA_INVALID_ID": invalid,
        "Subtype(ty, source)": a,
        "Subtype(ty, dest)": b,
    }
    for name, flag in (("source", a), ("dest", b)):
        changed = dict(env)
        changed[f"Subtype(ty, {name})"] = True
        yield check(
            cast,
            "type_cast_" + name,
            "exact forwarding requires " + name + " compatibility",
            "skip subtype check",
            z.And(valid, x != bot),
            z.Implies(cj(pred, env), flag),
            z.Implies(cj(pred, changed), flag),
        )


def dispatch():
    src = body(DEVIRT, "ArenaDispatchTables.IsLocallySealed")
    names = ["SEALED", "IMPORTED", "FOREIGN", "COMMON", "SPECIFIC"]
    attrs = {k: z.Bool(k) for k in names}
    rule = re.sub(r"ArenaOptAttr\(def.attrBits, def.attrHigh, Attribute.(\w+)\)", r"\1", src.code)
    sealed = cj(rule, attrs)
    for k in names:
        required = attrs[k] == (k == "SEALED")
        relaxed = cj(rule, dict(attrs, **{k: k == "SEALED"}))
        yield check(
            src,
            "devirt_sealed_" + k.lower(),
            "local sealed proof respects " + k,
            "remove attribute guard",
            True,
            z.Implies(sealed, required),
            z.Implies(relaxed, required),
        )
    closed = body(DEVIRT, "ArenaDispatchTables.IsClosed")
    p, q = z.BitVecs("package owner", 32)
    world, private = z.Bools("closedWorld private")
    expr = closed.code.replace("def", "owner").replace(
        "ArenaOptAttr(owner.attrBits, owner.attrHigh, Attribute.PRIVATE)", "private"
    )
    env = {
        "owner.packageName": p,
        "packageName": q,
        "closedWorld": world,
        "private": private,
        "IsLocallySealed(owner)": sealed,
    }
    yield check(
        closed,
        "devirt_closed_package",
        "hierarchy enumeration is local to the package",
        "drop package test",
        True,
        z.Implies(cj(expr, env), p == q),
        z.Implies(z.Or(world, private, sealed), p == q),
    )
    invalid = invalid_id()
    a, b, x, y = z.BitVecs("target found recv self", 32)
    exact = body(DEVIRT, "ArenaDispatchTables.ExactTarget")
    exact.need("if (found == ARENA_INVALID_ID) { continue }", "target = found")
    conflict = exact.read(
        r"if \((target != ARENA_INVALID_ID && target .*?)\) \{ return ARENA_INVALID_ID"
    )
    env = {"target": a, "found": b, "ARENA_INVALID_ID": invalid}
    reject = cj(conflict, env)
    yield check(
        exact,
        "devirt_exact_agreement",
        "two accepted vtable candidates agree",
        "overwrite on conflict",
        z.And(a != invalid, b != invalid),
        z.Implies(z.Not(reject), a == b),
        a == b,
    )
    guard = exact.read(r"if \((!ArenaDevirtImplOwnerApplies.*?)\) \{ return ARENA_INVALID_ID")
    eligible = z.Bool("implementation_owner_applies")
    abort = cj(guard, {"ArenaDevirtImplOwnerApplies(types, found, receiver)": eligible})
    yield check(
        exact,
        "devirt_owner",
        "implementation owner must apply even in a sibling table",
        "omit owner check",
        True,
        z.Implies(z.Not(abort), eligible),
        eligible,
    )
    resolve = body(DEVIRT, "ArenaDispatchTables.Resolve")
    rule = resolve.read(r"if \((self == ARENA_INVALID_ID .*?)\) \{ return \(ARENA_INVALID_ID")
    env.update({"method": b, "thisType": x, "self": y})
    for label, clause, test in (
        ("method", "method != target", a == b),
        ("receiver", "self != thisType", x == y),
        ("valid_self", "self == ARENA_INVALID_ID", y != invalid),
    ):
        yield check(
            resolve,
            "devirt_" + label,
            "closed-world agreement on " + label,
            "drop " + clause,
            z.And(a == invalid, x == invalid)
            if label == "valid_self"
            else z.And(a != invalid, x != invalid, b != invalid),
            z.Implies(z.Not(cj(rule, env)), test),
            z.Implies(z.Not(cj(rule.replace(clause, "false"), env)), test),
        )
    names = body("opt/ArenaConcreteClass", "ArenaConcreteClass.Names")
    count_test = names.read(r"if \((row.defId .*?)\) \{ return false")
    item_test = names.read(r"if \((args\[i\] .*?)\) \{ return false")
    env = {"row.defId": a, "id": b, "Int64(row.argLen)": x, "args.size": y}
    args = z.BitVecs("arg0 arg1 ty0 ty1", 32)

    def accepted(limit):
        return z.Not(
            z.Or(
                cj(count_test, env),
                *[
                    cj(
                        item_test,
                        {
                            "args[i]": args[i],
                            "ARENA_INVALID_ID": invalid,
                            "types.TypeArgument(ty, UInt32(i))": args[i + 2],
                        },
                    )
                    for i in range(limit)
                ],
            )
        )

    spec = z.And(a == b, args[0] == args[2], args[1] == args[3], args[0] != invalid, args[1] != invalid)
    yield check(
        names,
        "concrete_arguments",
        "two arguments must match and be bound",
        "skip final type argument",
        z.And(x == 2, y == 2),
        z.Implies(accepted(2), spec),
        z.Implies(accepted(1), spec),
    )


def elimination():
    src = body(SMALL, "ArenaSmallOpts.IsDead")
    arms = src.arms()
    deleted, term, protected = z.Bools("deleted terminator protected")
    uses, result = z.BitVecs("users result", 32)
    early = src.read(r"if \((body.IsDeleted.*?)\) \{ return false")
    used = src.read(r"if \((row.result != ARENA_INVALID_ID.*?)\) \{ return false")
    invalid = invalid_id()
    env = {
        "body.IsDeleted(expr)": deleted,
        "body.IsTerminator(expr)": term,
        "row.result": result,
        "ARENA_INVALID_ID": invalid,
        "body.ReadValue(row.result).userLen": uses,
        "protectedValues.contains(row.result)": protected,
    }

    def candidate(context):
        return z.Not(z.Or(cj(early, context), cj(used, context)))

    erase = candidate(env)
    has_result = result != invalid
    require(
        all(
            arms[op] == "true"
            for op in ["CONSTANT", "BITAND", "BITOR", "BITXOR", "NOT", "BITNOT", "AND", "OR"]
        ),
        "pure op list drift",
    )
    for name, field, unsafe, neutral in (
        ("user", "body.ReadValue(row.result).userLen", uses != 0, 0),
        ("root", "protectedValues.contains(row.result)", protected, False),
        ("terminator", "body.IsTerminator(expr)", term, False),
    ):
        changed = dict(env)
        changed[field] = neutral
        yield check(
            src,
            "dce_keep_" + name,
            "retain observable " + name,
            "ignore " + name,
            has_result,
            z.Not(z.And(erase, unsafe)),
            z.Not(z.And(candidate(changed), unsafe)),
        )
    # A removable pure definition changes only the SSA slot it defines.
    value, old, live = z.BitVecs("new_value previous live_value", 64)
    obs = lambda remove: z.If(z.Or(uses != 0, protected), z.If(remove, old, value), live)
    yield check(
        src,
        "dce_unused_pure",
        "unread pure result leaves live projection unchanged",
        "erase a used result",
        z.And(has_result, z.Not(term), z.Not(deleted)),
        obs(erase) == obs(False),
        obs(True) == obs(False),
    )
    strategy = z.BitVec("strategy", 3)
    never = z.BitVec("never", 64)
    env.update(
        {
            "strategy": strategy,
            "OverflowStrategy.WRAPPING": 2,
            "OverflowStrategy.SATURATING": 4,
            "ArenaAnnotationBits(body, body.ExprAnnotations(expr), CHIRFB_ANNOTATION_NEVER_OVERFLOW_INFO)": never,
        }
    )
    guard = arms["ADD"].split("expr) ")[1]
    maytrap = z.And(strategy != 2, strategy != 4, never == 0)
    yield check(
        src,
        "dce_checked_arith",
        "unproven checked operations survive",
        "allow throwing arithmetic",
        z.And(has_result, erase, z.ULE(strategy, 4)),
        z.Not(z.And(cj(guard, env), maytrap)),
        z.Not(z.And(z.Or(cj(guard, env), strategy == 3), maytrap)),
    )
    rune = z.Bool("rune")
    cast = arms["NUMERIC_CAST"].split("expr) ")[1]
    key = "ArenaOptKind(types, body.ReadValue(row.result).typeId, TypeKind.TYPE_RUNE)"
    env[key] = rune
    yield check(
        src,
        "dce_rune",
        "rune validation remains observable",
        "ignore Rune destination",
        z.And(erase, has_result),
        z.Not(z.And(cj(cast, env), rune)),
        z.Not(z.And(cj(cast, dict(env, **{key: False})), rune)),
    )
    producer = z.BitVec("producer", 3)
    expr = arms["LOAD"].split("kind) ")[-1]
    local = cj(expr, {"producer": producer, "ExprKind.ALLOCATE": 1, "ExprKind.TRY_ALLOCATE": 2})
    yield check(
        src,
        "dce_external_load",
        "possible volatile reads survive",
        "accept any address producer",
        z.And(has_result, erase),
        z.Implies(local, z.Or(producer == 1, producer == 2)),
        z.Or(producer == 1, producer == 2),
    )
    # Dispatch over symbolic kinds, including a removable pure operation.
    kinds = ("BITAND", "DIV", "MOD", "LSHIFT", "RSHIFT")
    kind = z.BitVec("kind", 3)
    arg = z.BitVec("arg", 64)
    trap = z.Or(
        z.And(z.Or(kind == 1, kind == 2), arg == 0), z.And(z.Or(kind == 3, kind == 4), z.UGE(arg, 64))
    )

    def removable(mutant):
        return z.Or(
            *[z.And(kind == i, cj(arms[k], {})) for i, k in enumerate(kinds) if not mutant or i == 0],
            z.And(mutant, z.UGE(kind, 1)),
        )

    yield check(
        src,
        "dce_trapping_ops",
        "div, mod and shift traps remain observable",
        "admit trapping operations alongside bitand",
        z.And(erase, has_result, z.ULT(kind, len(kinds))),
        z.Not(z.And(removable(False), trap)),
        z.Not(z.And(removable(True), trap)),
    )
    live = body(SMALL, "ArenaDeadRegion.LiveDefinition")
    live.need("if (value == ARENA_INVALID_ID) { return true }")
    pred = live.read(r"return (def == .*?)$")
    kept = z.Bool("definition_kept")
    ok = cj(
        pred.replace("def", "definition"),
        {"definition": result, "ARENA_INVALID_ID": invalid, "exprs[Int64(definition)]": kept},
    )
    caller = body(SMALL, "ArenaDeadRegion.CanErase")
    caller.need(
        "if (!LiveDefinition(value, exprs)) { return false }",
        "if (!LiveDefinition(row.returnValue, exprs)) { return false }",
    )
    yield check(
        live,
        "dce_live_definition",
        "retained operands with definitions require live producers",
        "accept any valid def",
        has_result,
        z.Implies(ok, kept),
        kept,
    )


def cases():
    yield from types()
    yield from dispatch()
    yield from elimination()
