"""Sema control models. Helpers return symbolic results; no assumption of a successful type check."""

from itertools import product

from core import (
    arms,
    bfs,
    body,
    dispatch,
    enum,
    one,
    pairs,
    prove,
    re,
    read,
    reject,
    require,
    solve,
    witness,
    z,
)
from trees import kinds, normalized


def synthesis():
    ks = kinds()
    a = arms("synthesis")
    early = ["INC_OR_DEC_EXPR", "SYNCHRONIZED_EXPR", "TRAIL_CLOSURE_EXPR"]
    direct = ["BLOCK", "IF_EXPR", "MATCH_EXPR", "EXCLAVE_EXPR", "THROW_EXPR", "TRY_EXPR", "SPAWN_EXPR"]
    expected = {
        k
        for k in ks
        if k.endswith("_EXPR")
        and k
        not in [
            "WILDCARD_EXPR",
            "INTERPOLATION_EXPR",
            "STR_INTERPOLATION_EXPR",
            "MACRO_EXPAND_EXPR",
            "INVALID_EXPR",
        ]
    }
    expected.update(["BLOCK", "MEMBER_ACCESS", "TUPLE_LIT", "ARRAY_LIT"])
    require(list(a)[:3] == early and set(a) == expected and len(a) == 41, "synthesis domain")
    specials = {
        "INC_OR_DEC_EXPR": "SynIncOrDecExpr",
        "SYNCHRONIZED_EXPR": "SynSyncExpr",
        "TRAIL_CLOSURE_EXPR": "SynTrailingClosure",
        "PRIMITIVE_TYPE_EXPR": "GetPrimitiveTy",
        "JUMP_EXPR": "SynLoopControlExpr",
        "LAMBDA_EXPR": "SynLamExpr",
        "REF_EXPR": "InferRefExpr",
        "MEMBER_ACCESS": "SynthesizeNameReference",
    }
    plan = {}
    for k, code in a.items():
        if k == "OPTIONAL_EXPR":
            require("return FinishSynthesize(ctx, expr, TypeManager.GetInvalidTy())" in code, k)
            plan[ks.index(k)] = 1
            continue
        ty = re.search(r"expr as (\w+)", code)[1]
        require(ty.upper() == ("NAMEREFERENCEEXPR" if k == "MEMBER_ACCESS" else normalized(k)), k)
        prefix = (
            "Synthesize"
            if k in ["RETURN_EXPR", "EXCLAVE_EXPR", "INLINE_ASM_EXPR", "THROW_EXPR", "SPAWN_EXPR"]
            else "Syn"
        )
        handler = specials.get(k, prefix + ty)
        require(handler + "(" in code, (k, handler))
        plan[ks.index(k)] = int("FinishSynthesize(" in code) + 2 * int(
            body["synthesis"].index("case ASTKind." + k + " =>")
            < body["synthesis"].index("if (let Some(desugar)")
        )
    x, y = dispatch(
        plan,
        {
            i: (-1 if k not in expected else int(k not in direct) + 2 * int(k in early))
            for i, k in enumerate(ks)
        },
        "synthesis routes",
    )
    broken, unsolved, skip, cast, sugar, name, valid, have = z.Bools(
        "broken unsolved skip cast sugar name lambdaOK haveTy"
    )
    cache = z.And(z.Not(unsolved), skip)
    work = z.Not(z.Or(broken, cache))
    optional = x == ks.index("OPTIONAL_EXPR")
    handler = z.And(y >= 0, z.Or(cast, optional))
    visit = z.And(work, sugar, z.Not(z.And(y >= 2, cast)))
    lam = x == ks.index("LAMBDA_EXPR")
    finish = z.And(work, z.If(handler, z.And(y % 2 == 1, z.Or(z.Not(lam), valid)), name))
    abort = z.And(work, z.Not(handler), z.Not(name))
    # The cached branch can return invalid when there is no stored type.
    exitcode = z.If(broken, 0, z.If(cache, z.If(have, 1, 0), z.If(abort, 2, z.If(finish, 3, 4))))
    prove("broken dominates cache", exitcode == 0, broken)
    prove("unsolved never reuses result", exitcode != 1, unsolved)
    prove("no desugar prepass", z.Not(visit), cast, one(x, [ks.index(k) for k in early]))
    prove("rejected lambda is terminal", exitcode == 4, work, cast, lam, z.Not(valid))
    prove("open name fallback", exitcode == 3, work, z.Not(cast), name)
    prove("no postprocess on abort", z.Not(finish), abort)
    reject(
        "skip with unsolved variables",
        z.And(skip, unsolved, z.Not(broken), have, exitcode != 1),
        unsolved=unsolved,
    )
    reject("refresh invalid lambda", z.And(lam, work, cast, z.Not(valid), z.Not(finish)), tag=x)
    # Auxiliary decisions in the selected arm. Bit mask of actions, one per side effect.
    mgr, lock, cmd, sel, hasleft, leftok, tyok, varr, strty, tostr, arr, childok = z.Bools(
        "manager lock command selector left leftOK typeOK valueArray string toString array childOK"
    )
    match = a["MATCH_EXPR"]
    require(match.count("ctx.SkipSynForCorrectTy(") == match.count("SynMatchExpr(") == 2, "match skip")
    guards = [
        ("SYNCHRONIZED_EXPR", z.And(mgr, lock)),
        ("PERFORM_EXPR", cmd),
        ("MATCH_EXPR", sel),
        ("MATCH_EXPR", z.Not(sel)),
        ("IS_EXPR", hasleft),
        ("IS_EXPR", z.And(hasleft, leftok)),
        ("IS_EXPR", z.And(hasleft, leftok, tyok)),
        ("AS_EXPR", hasleft),
        ("ARRAY_EXPR", varr),
        ("ARRAY_EXPR", z.Not(varr)),
        ("LIT_CONST_EXPR", z.And(mgr, strty)),
        ("LIT_CONST_EXPR", z.And(mgr, tostr)),
        ("ARRAY_LIT", z.And(mgr, arr)),
        ("TUPLE_LIT", z.Not(childok)),
        ("BLOCK", True),
        ("ASSIGN_EXPR", True),
        ("PRIMITIVE_TYPE_EXPR", True),
    ]
    actions = [z.And(work, handler, x == ks.index(k), g) for k, g in guards]
    for j, g in enumerate(actions):
        require(solve(g) is not None, "unreachable effect " + str(j))
    prove("is before replace", z.Implies(actions[6], z.And(actions[4], actions[5])))
    prove("one match result", z.Xor(*actions[2:4]), work, handler, x == ks.index("MATCH_EXPR"))
    prove("one array path", z.Xor(*actions[8:10]), work, handler, x == ks.index("ARRAY_EXPR"))
    prove("inactive effects", z.Not(z.Or(*actions)), z.Not(work))
    debug = z.Bool("debug")
    require("func CJC_ABORT(): Unit {}" in read("utils/src/CheckUtils.cj"), "release abort")
    post = z.If(abort, z.If(debug, 0, z.If(have, 1, 2)), 3)
    prove("release fallthrough finishes a stored type", post == 1, abort, z.Not(debug), have)
    prove("isolated OptionalExpr finishes with invalid type", z.And(finish, z.Not(abort)),
          work, optional)
    reject("isolated OptionalExpr falls through", z.And(work, optional, z.Not(name), finish), tag=x)


# Mode codes follow ASTMode.WireValue. -1 means None, -2 is the empty fold.
U, N, F, H = -1, 0, 1, 2


def join(a, b):
    return z.If(z.Or(a == U, b == U), U, z.If(a == b, a, H))


def folds():
    l, r, m = z.Ints("left right mode")
    modes = [U, N, F, H]
    sub = lambda a, b: z.Or(a == b, b == H)
    j = join(l, r)
    dom = [one(l, [N, F, H]), one(r, [N, F, H])]
    prove(
        "least common permitted slot",
        z.And(sub(l, j), sub(r, j), z.Implies(z.And(sub(l, m), sub(r, m)), sub(j, m))),
        *dom,
    )
    prove("unknown absorbing", j == U, z.Or(l == U, r == U))
    prove("associative", join(j, m) == join(l, join(r, m)), one(l, modes), one(r, modes), one(m, modes))

    # Independent finite reference stores the set of contributors. The branch fold
    # is strict; tuple/array/enum maintain two accumulators and prefer non-copy.
    def put(a, b):
        return b if a == -2 else U if U in (a, b) else H if a != b else a

    def reduce_set(s):
        return U if U in s else -2 if not s else next(iter(s)) if len(s) == 1 else H

    def step(state):
        a, b, strict, non, copy, allm = state
        for v, c in product(modes, [0, 1]):
            w = N if c and v == U else v
            yield (
                a if c else put(a, w),
                put(b, w) if c else b,
                put(strict, v),
                non if c else non | {w},
                copy | {w} if c else copy,
                allm | {v},
            )
        yield state  # Nothing / omitted argument

    bfs((-2, -2, -2, *([frozenset()] * 3)), step, lambda s: s[:3] == tuple(map(reduce_set, s[3:])))
    copy, known, nothing = z.Bools("copy known nothing")
    contribution = z.If(z.Not(known), U, z.If(nothing, -2, z.If(z.And(copy, m == U), N, m)))
    prove("missing type poisons known join", contribution == U, z.Not(known))
    prove("Nothing skipped", contribution == -2, known, nothing)
    # A non-Copyable FULL branch and Copyable NOT branch; external flag false.
    later = z.If(copy, l, j)
    witness(
        "branch join differs from local walk",
        z.And(copy, l == F, r == N, j != later, sub(later, F), z.Not(sub(j, F))),
        {"noncopy": l, "copy": r, "query": j, "lifetime": later},
    )
    reject("collapse conflict to NOT", z.And(l == N, r == F, j != N), left=l, right=r)
    reject("unknown is ordinary", z.And(l == U, r == N, j != N), left=l, right=r)


def memo():
    # Two declarations, DFS stack of (declaration, saw cycle). Marking every
    # active frame on a back edge is the finite quotient of the cycle epoch.
    def step(state):
        stack, cache = state
        if stack:
            k, dirty = stack[-1]
            yield stack[:-1], cache if dirty else cache | {k}
        for k in (0, 1):
            if k in dict(stack):
                yield tuple((v, True) for v, _ in stack), cache
            elif k in cache:
                yield state
            else:
                yield stack + ((k, False),), cache

    bfs(
        ((), frozenset()),
        step,
        lambda s: len(dict(s[0])) == len(s[0]) and set(dict(s[0])).isdisjoint(s[1]),
    )
    before, after = z.Ints("epoch nextEpoch")
    cache = before == after
    prove("cache iff cycle free", cache == (after - before == 0), after >= before, before >= 0)
    reject("memoize cyclic result", z.And(before == 0, after == before + 1, z.Not(cache)), cycles=after)


def modes():
    folds()
    memo()
    # Rows are prioritized guards. Values from recursive subqueries are independent
    # symbolic modes, so returning None differs from falling through to another row.
    B = z.Bool
    I = z.Int
    And, Or, Not, If = z.And, z.Or, z.Not, z.If
    typed, copy, lower, inner, expected = z.Bools("typed copy lower inner expected")
    target, fun, fty, prop, var, member, demode = z.Bools(
        "target func funcTy property var instance demode"
    )
    receiver, base, op, ret, lo, res, exp, joined = z.Ints(
        "receiver base operand return lowered resolved expectedMode joined"
    )
    domain = [one(v, [N, F, H]) for v in (receiver, ret, res, exp)]
    domain.extend(one(v, [U, N, F, H]) for v in (base, op, lo, joined))
    low = (lower, lo)
    tail = [(res != N, res), low, (And(typed, copy), N), (True, U)]
    inst = And(var, member, Not(demode))
    prop_cases = [(Not(target), U), (prop, I("propertyMode"))]
    typeNode, modal, seen, cached = z.Bools("typeNode written seen cached")
    left, right = z.Ints("left right")
    domain.extend([one(left, [U, N, F, H]), one(right, [U, N, F, H])])
    coal = If(
        Or(Not(B("rightPresent")), And(B("rightTyped"), B("rightNothing"))), left, join(left, right)
    )
    rules = {
        "ArrayLit": [(expected, exp), (True, joined)],
        "TupleLit": [(True, joined)],
        "ParenExpr": [(inner, op)],
        "Block": [(And(B("last"), B("lastExpr")), op)],
        "SubscriptExpr": [
            (And(Or(B("tuple"), B("varray")), inner), base),
            low,
            (And(target, fun, typed, fty), ret),
        ],
        "CallExpr": [
            (B("callModal"), I("local")),
            (And(fun, B("enumCtor")), If(expected, exp, joined)),
            (And(fun, B("ctor")), I("ctorMode")),
            (And(fun, typed, fty), ret),
            (And(Not(fun), B("callee"), B("calleeTyped"), B("calleeFuncTy")), I("calleeRet")),
            low,
            (True, U),
        ],
        "MemberAccess": prop_cases + [(inst, If(inner, base, U)), (True, I("declMode"))],
        "RefExpr": [(Or(B("this"), B("super")), receiver)]
        + prop_cases
        + [
            (inst, receiver),
            (
                And(var, B("param"), B("setter"), I("declMode") != N, Not(And(typeNode, modal))),
                I("declMode"),
            ),
            (And(var, Or(B("global"), B("static"))), N),
            (And(var, typeNode, modal), I("local")),
            (And(var, typeNode), I("typeMode")),
            (And(var, B("init"), seen), U),
            (And(var, B("init"), cached), I("cachedMode")),
            (And(var, B("init")), I("initMode")),
            (True, I("declMode")),
        ],
        "BinaryExpr": [(And(B("coalesce"), Not(B("leftPresent"))), U), (B("coalesce"), coal)],
        "TypeConvExpr": [low, (And(typed, copy), N), (inner, op), (True, res)],
        "IsExpr": [low, (True, N)],
        "SpawnExpr": [(True, N)],
        "SynchronizedExpr": [low, (inner, op), (True, N)],
        "ArrayExpr": [(True, res)],
        "AsExpr": [(inner, op)],
        "LitConstExpr": [(expected, exp), (True, res)],
        "IfExpr": [(Not(B("then")), U), (Not(B("else")), N), (True, joined)],
        "MatchExpr": [
            (Or(B("missingCase"), B("missingOther")), U),
            (Or(B("cases"), B("others")), joined),
        ],
        "TryExpr": [(Not(B("tryBlock")), U), (True, joined)],
    }
    for k in ("RangeExpr", "LambdaExpr"):
        rules[k] = [low, (True, res)]
    for k in ("UnaryExpr", "IncOrDecExpr"):
        rules[k] = [low, (inner, op), (True, res)]
    require(set(rules) == set(re.findall(r"expr (?:as|is) (\w+)", body["modes"])), "mode dispatch")
    for name in [
        "propertyMode",
        "local",
        "ctorMode",
        "calleeRet",
        "declMode",
        "typeMode",
        "cachedMode",
        "initMode",
    ]:
        domain.append(one(I(name), [U, N, F, H] if name in ("cachedMode", "initMode") else [N, F, H]))
    rules["Other"] = tail
    results = {}
    edges = 0
    for kind, group in rules.items():
        seq = group if group[-1][0] is True else group + tail
        out = U
        for guard, val in reversed(seq):
            out = If(guard, val, out)
        results[kind] = out
        pending = z.BoolVal(True)
        for guard, val in seq:
            active = And(pending, guard)
            if solve(*domain, active) is not None:
                prove(kind + " precedence", out == val, *domain, active)
                edges += 1
            else:
                # A lowered subscript has already returned before the generic tail.
                require(kind == "SubscriptExpr" and guard is lower, "unreachable " + kind)
            pending = And(pending, Not(guard))
        prove(kind + " total", one(out, [U, N, F, H]), *domain)
    external = B("external")
    later = If(And(op == F, Not(copy), external), H, op)
    witness(
        "external AsExpr widened only later",
        And(*domain, inner, external, Not(copy), op == F, results["AsExpr"] != later),
        {"operand": op, "query": results["AsExpr"], "lifetime": later},
    )
    # A handler with no block and a missing call argument are skipped. A
    # missing case body poisons the entire query before the join begins.
    valuePresent, handlerPresent, nonreturn = z.Bools("valuePresent handlerPresent nonreturn")
    prior = z.Int("prior")
    combine = If(prior == -2, op, join(prior, op))
    for role, enabled in [("enumArgument", valuePresent), ("handler", handlerPresent), ("catch", True)]:
        step = If(And(enabled, Not(nonreturn)), combine, prior)
        prove(role + " Nothing ignored", step == prior, nonreturn)
        prove(role + " contributes", step == combine, enabled, Not(nonreturn))
    prove("missing match body", results["MatchExpr"] == U, Or(B("missingCase"), B("missingOther")))
    print("mode kinds", len(rules) - 1, "feasible priority edges", edges)
    reject(
        "ignore explicit call mode",
        And(*domain, B("callModal"), fun, B("ctor"), results["CallExpr"] != I("ctorMode")),
        written=I("local"),
        ctor=I("ctorMode"),
    )
    reject(
        "join nonreturning RHS",
        And(
            *domain,
            B("coalesce"),
            B("leftPresent"),
            B("rightPresent"),
            B("rightTyped"),
            B("rightNothing"),
            left == F,
            right == N,
            results["BinaryExpr"] != join(left, right),
        ),
        left=left,
        right=right,
    )


def assembly():
    src = read("ast/src/InlineAsmNodes.cj")
    ops = enum(src, "AsmOperandKind")
    require(ops == ["IN", "OUT", "LATEOUT", "INOUT", "INLATEOUT", "CONST", "SYM"], "operand kinds")

    def role(name):
        return {
            ops.index(k)
            for k in re.findall(
                r"AsmOperandKind\.(\w+)", src.split("func " + name + "(")[1].split("=> true")[0]
            )
        }

    ins, outs = role("HasInput"), role("HasOutput")
    require(ins == {0, 3, 4, 6} and outs == {1, 2, 3, 4}, "ties")
    bits = {
        k: 1 << int(i) for k, i in pairs(r"const ASM_OPT_(\w+): UInt32\s*= 1u32 << (\d+)", src).items()
    }
    opts = pairs(r'case "(\w+)" => optMask \|= ASM_OPT_(\w+)', body["assembly"])
    require(len(bits) == len(opts) == 7 and all(k.upper() == v for k, v in opts.items()), "options")
    require(set(bits.values()) == {1 << i for i in range(7)}, "bit assignments")
    # Arbitrarily many repeats and unknown names. Invalidity is sticky.
    states = bfs(
        (0, True),
        lambda s: [(s[0] | b, s[1]) for b in bits.values()] + [(s[0], False)],
        lambda s: 0 <= s[0] < 128,
    )
    require(len(states) == 256, "mask states")
    And, Or, Not, If = z.And, z.Or, z.Not, z.If
    mask = z.BitVec("mask", 7)
    pure, nomem, ro, flags, _nostack, nr, att = [
        mask & bits[k] != 0
        for k in ["PURE", "NOMEM", "READONLY", "PRESERVES_FLAGS", "NOSTACK", "NORETURN", "ATT_SYNTAX"]
    ]
    arch, abi, k = z.Ints("arch abi operand")  # x86, aarch64, arm64, arm32, wasm32, other
    arm = one(arch, [1, 2])
    win, abiPresent = z.Bools("windows abiPresent")
    # 0 C, 1 aapcs, 2 win64, 3 sysv64, 4 unknown
    family = If(
        arm,
        If(one(abi, [0, 1]), 1, -1),
        If(arch != 0, -1, If(Or(abi == 2, And(abi == 0, win)), 2, If(Or(abi == 3, And(abi == 0, Not(win))), 3, -1))),
    )
    ptr = If(one(arch, [3, 4]), 32, 64)
    dialect = And(arch == 0, Not(att))
    clobberFlags = If(flags, 0, If(arm, 1, If(arch == 0, 3, 0)))
    memory = Not(Or(nomem, ro))

    def gates(names):
        return z.Bools(names)

    unsafe, broken, known, templ, diag = gates("unsafe broken known templateOK diagnostic")
    incoming, outgoing, split, wild, explicit = gates("inExpr outExpr split wildcard explicit")
    it, ot, ival, oval, ic, oc, im, om = gates(
        "inTyped outTyped inSafe outSafe inCompatible outCompatible inMutable outMutable"
    )
    reg, aliasOK, same, evaluated = gates("validReg resolvedInOK equalTypes constEval")
    fn, var, glob, static, foreign, c, hasMangle = gates(
        "function variable global static foreign c mangled"
    )
    symOK = Or(fn, And(var, Or(glob, static)))
    mangled = And(symOK, hasMangle, Not(And(fn, Or(foreign, c))))
    out = one(k, outs)
    inp = one(k, ins)
    tied = And(out, inp)
    checkOut = And(outgoing, Or(split, Not(incoming)))
    inOK = Or(Not(incoming), And(it, ival, ic, Or(Not(tied), split, im)))
    outOK = Or(
        Not(checkOut),
        And(ot, oval, oc, om, Or(Not(split), explicit, Not(incoming), Not(aliasOK), same)),
    )
    supported = Or(arm, arch == 0)
    prior_in, prior_out, lanes = z.BitVecs("prior_in prior_out lanes", 2)
    conflict = And(explicit, Or(And(Or(inp, k == 1), prior_in & lanes != 0),
                                And(out, prior_out & lanes != 0)))
    operand = If(
        k == 5,
        Or(Not(incoming), And(it, evaluated)),
        If(k == 6, Or(Not(incoming), symOK), And(supported, reg, Not(conflict), inOK, outOK)),
    )
    options = And(known, Not(And(pure, memory)), Not(And(pure, nr)))
    errors = [
        broken,
        Not(unsafe),
        Not(options),
        And(nr, out),
        Not(operand),
        And(abiPresent, family < 0),
        Not(templ),
    ]
    valid = z.BoolVal(True)
    for err in errors:
        valid = If(err, False, valid)
    result = If(valid, If(nr, 2, 1), 0)  # invalid Unit Nothing
    dom = [k >= 0, k < 7, arch >= 0, arch <= 5, abi >= 0, abi <= 4, lanes != 0]
    prove("sticky rejection", valid == Not(Or(*errors)), *dom)
    prove("diagnostics cannot repair validity", result == 0, *dom, Not(diag), Or(*errors))
    prove("nothing has no outputs", Not(out), *dom, result == 2)
    prove("pure reads at most", Not(memory), *dom, valid, pure)
    prove("no managed register input", ival, *dom, k < 5, valid, incoming)
    prove(
        "split class agreement",
        same,
        *dom,
        valid,
        tied,
        checkOut,
        incoming,
        aliasOK,
        split,
        Not(explicit),
    )
    prove("non-split lvalue", im, *dom, tied, valid, incoming, Not(split))
    prove("output lvalue", om, *dom, k < 5, valid, checkOut)
    prove("foreign identifier", Not(mangled), fn, Or(foreign, c))
    prove("unknown abi", result == 0, *dom, abiPresent, abi == 4)
    prove("target effects", And(ptr == 32, Not(dialect), clobberFlags == 0), one(arch, [3, 4]))
    prove("att disables intel", Not(dialect), att)
    prove("flags preserved", clobberFlags == 0, flags)
    prove("constant must fold", evaluated, *dom, valid, k == 5, incoming)
    prove("sym target", symOK, *dom, valid, k == 6, incoming)
    prove(
        "unused nostack in validation",
        result == z.substitute(result, (mask, mask ^ bits["NOSTACK"])),
        *dom,
    )
    # Two-pass LLVM numbering. Number before current op in each partition is
    # arbitrary. A tied input consumes a slot but references its output.
    no, ni, po, pi = z.Ints("outputs inputs precedingOut precedingIn")
    ranks = [po >= 0, pi >= 0, po + If(out, 1, 0) <= no, pi + If(inp, 1, 0) <= ni]
    idx = If(out, po, If(inp, no + pi, -1))
    late = one(k, [2, 4])
    prefix = If(out, If(late, 1, 2), 0)  # = or =&
    prove("all real slots in range", And(idx >= 0, idx < no + ni), *dom, *ranks, k != 5)
    prove("CONST consumes no slot", idx == -1, *ranks, k == 5)
    prove("tie before input", And(idx == po, idx < no + pi), *dom, *ranks, tied)
    prove("early clobber", prefix == 2, one(k, [1, 3]))
    prove("late prefix", prefix == 1, one(k, [2, 4]))
    bound, added = z.Bools("bound added")
    emit = And(Not(bound), Not(added))
    prove("clobber dedup", Not(And(Not(bound), Not(Or(added, emit)))))

    def step(s):
        phase, n, m, i = s
        if phase == 0:
            for op in range(7):
                yield 1, int(op in outs), int(op in ins), op
        elif phase == 1:
            yield 2, n, n + m, i
        elif phase == 2:
            yield 3, n, m, i

    bfs(
        (0, 0, 0, -1),
        step,
        lambda s: s[0] < 2 or s[2] == (2 if s[3] in (3, 4) else 0 if s[3] == 5 else 1),
    )
    reject(
        "number tied operand as input",
        And(*ranks, tied, idx != no + pi),
        op=k,
        correct=idx,
        mutant=no + pi,
    )
    reject(
        "allow pure without memory promise", And(pure, memory, Not(options), known, Not(nr)), mask=mask
    )
    reject("ignore GC gate", And(*dom, k == 0, incoming, it, Not(ival), ic, reg, Not(operand)), op=k)

    # Enumerate three-operand constraint sequences. Output order and input
    # order are separately stable; the visible index of a tie is its output.
    def pass_step(state):
        items, phase, pos, locations, events = state
        if phase == 0:
            if len(items) < 3:
                for op in range(7):
                    yield items + (op,), 0, 0, (), ()
            yield items, 1, 0, (-1,) * len(items), ()
        elif phase <= 2:
            if pos == len(items):
                yield items, phase + 1, 0, locations, events
            else:
                op = items[pos]
                if op in (outs if phase == 1 else ins):
                    if phase == 1 or op not in outs:
                        locations = locations[:pos] + (len(events),) + locations[pos + 1 :]
                    events = events + ((phase, pos),)
                yield items, phase, pos + 1, locations, events

    def rank_invariant(state):
        items, phase, _, locations, events = state
        if phase != 3:
            return True
        expected = tuple(
            (p, i) for p, g in [(1, outs), (2, ins)] for i, k in enumerate(items) if k in g
        )
        positions = tuple(
            next((j for j, (_, who) in enumerate(expected) if who == i), -1) for i in range(len(items))
        )
        return events == expected and positions == locations

    bfs(((), 0, 0, (), ()), pass_step, rank_invariant)

    # Result of an arbitrary operand stream equals conjunction of validity
    # gates. Register sets are quotiented by one arbitrary canonical group.
    def accumulate(state):
        validSoFar, failed, boundHere, clobbered, phase = state
        if phase == 0:
            yield validSoFar, failed, boundHere, False, 1
            for passes, binds in product((True, False), repeat=2):
                yield validSoFar and passes, failed or not passes, boundHere or binds, False, 0
        elif phase == 1:
            yield validSoFar, failed, boundHere, clobbered or not boundHere, 1
            yield False, True, boundHere, clobbered, 1

    bfs((True, False, False, False, 0), accumulate, lambda s: s[0] != s[1] and not (s[2] and s[3]))
    # The tied explicit case consults the stored types, which may be absent
    # even where the raw synthesis result supplied a fallback for validation.
    inStored, outStored = z.Bools("inStored outStored")
    explicitBind = And(
        tied, explicit, split, Not(wild), incoming, outgoing, inStored, outStored, Not(same)
    )
    prove("wildcards use tie", Not(explicitBind), wild)
    prove(
        "split explicit differing types",
        explicitBind,
        tied,
        explicit,
        split,
        Not(wild),
        incoming,
        outgoing,
        inStored,
        outStored,
        Not(same),
    )
    asm = read("sema/src/TypeCheckExpr/InlineAsmExpr.cj")
    require(all(fragment in asm for fragment in (
        "if (arch == ArchType.X86_64) { return ResolveX86RegSpec(spec) }",
        "if (arch != ArchType.X86_64) { return None }",
        "used[group] = prior | mask", "return (prior & mask) == 0u8",
        "(op.HasInput() || op.kind == AsmOperandKind.OUT)",
        "!ReserveAsmRegister(inputRegs, group, op.regSpec)",
        "op.HasOutput() && !ReserveAsmRegister(outputRegs, group, op.regSpec)",
    )), "register resolution and alias checks")
    prove("duplicate input rejected", result == 0, *dom, explicit, k == 0, prior_in == lanes)
    prove("disjoint byte registers", Not(conflict), explicit, k == 0, lanes == 1, prior_in == 2)
    prove("unsupported register architecture", result == 0, *dom, arch >= 3, k < 5)
    otherwise_ok = And(*dom, k == 0, explicit, reg, incoming, inOK, unsafe,
                       Not(broken), options, Not(abiPresent), templ)
    reject("ignore duplicate input", And(otherwise_ok, arch == 0, prior_in == 3,
                                        lanes == 3, Not(valid)), op=k, prior=prior_in)
    reject("route WASM32 to x86", And(otherwise_ok, arch == 4, Not(conflict), Not(valid)),
           arch=arch, ptr=ptr)
