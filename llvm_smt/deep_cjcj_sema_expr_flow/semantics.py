"""Relational checks over actual source operands, snapshots, calls and AST construction.
Each mutant is a local edit to a declaration in memory, re-parsed by the same translator.
"""

import re
from z3 import (
    And,
    Or,
    Not,
    If,
    Implies,
    Bool,
    Bools,
    BitVec,
    BitVecs,
    BitVecVal,
    BoolVal,
    ULE,
    ULT,
    Concat,
    Int2BV,
    ZeroExt,
)
from source import body

FLOW = "lInitializationChecker"
FOR = "aForInExpr"
PRE = "dDesugarBeforeTypeCheck"


def src(k, n):
    return " ".join(body(k, n).split())


def extract(s, pattern):
    m = re.search(pattern, s)
    if not m:
        raise ValueError(f"unsupported production: {pattern} in {s[:90]}")
    return m[1] if len(m.groups()) == 1 else m.groups()


def proof(k, n, name, summary, old, new, violation):
    s = src(k, n)
    if s.count(old) != 1:
        raise ValueError((name, old, s.count(old)))
    return (
        k,
        n,
        name,
        violation(s),
        violation(s.replace(old, new)),
        summary,
        old + " -> " + new,
        (),
    )


def op(sign, a, b):
    return {
        "&&": And,
        "||": Or,
        "<": lambda x, y: x < y,
        "<=": lambda x, y: x <= y,
        ">": lambda x, y: x > y,
        ">=": lambda x, y: x >= y,
        "==": lambda x, y: x == y,
        "!=": lambda x, y: x != y,
    }[sign](a, b)


def flow():
    # Pointwise set semantics for one arbitrary declaration. Snapshots with
    # shorter arrays have no definite fact for the absent suffix.
    i, n, m = BitVecs("index left_size right_size", 64)
    l, r, x, y = Bools("left_live right_live left_def right_def")
    bounds = And(i >= 0, n >= 0, m >= 0)

    def safe(s):
        cmp, logic = extract(s, r"return index (\S+) definite.size (\S+) definite\[index\]")
        return And(bounds, op(logic, op(cmp, i, n), x) != And(i < n, x))

    yield proof(
        FLOW, 36, "snapshot_suffix", "missing suffix reads as unset", "index <", "index <=", safe
    )

    def merge(s, a, b):
        direct, other = extract(
            s,
            r"if \(!left.reachable\) \{ return (\w+) \} if \(!right.reachable \|\| refEq\(left, right\)\) \{ return (\w+)",
        )
        signs = extract(s, r"left.definite\[i\] (\S+) right.definite")
        lr = {"left": a, "right": b}
        # refEq is subsumed since both facts are identical in that case.
        return If(Not(l), lr[direct], If(Not(r), lr[other], op(signs, a, b)))

    def join(s):
        use_min = extract(s, r"Array<Bool>\((\w+)\(") == "min"
        length = If(n < m, n, m) if use_min else If(n < m, m, n)
        both = And(i < length, merge(s, x, y))
        observed = If(And(l, r), both, merge(s, And(x, i < n), And(y, i < m)))
        spec = And(Implies(l, And(i < n, x)), Implies(r, And(i < m, y)))
        return And(bounds, Or(l, r), observed != spec)

    yield proof(
        FLOW,
        521,
        "join_live_intersection",
        "all live predecessors must initialize a field",
        "[i] &&",
        "[i] ||",
        join,
    )
    yield proof(
        FLOW,
        519,
        "join_dead_identity",
        "dead predecessor cannot erase surviving facts",
        "return right",
        "return left",
        join,
    )

    def size(s):
        f = extract(s, r"Array<Bool>\((\w+)\(")
        length = If(n < m, n, m) if f == "min" else If(n < m, m, n)
        return And(bounds, (i < length) != And(i < n, i < m))

    yield proof(
        FLOW,
        521,
        "join_array_domain",
        "exact common prefix bounds both array reads",
        "min(",
        "max(",
        size,
    )

    def monotone_with_sign(s):
        u, v = Bools("stronger_left stronger_right")
        sense = extract(s, r"=> (!?)left.definite\[i\]")

        def f(p, q):
            return merge(s, Not(p) if sense else p, q)

        return And(l, r, Implies(x, u), Implies(y, v), f(x, y), Not(f(u, v)))

    yield proof(
        FLOW,
        522,
        "join_monotone",
        "strengthening incoming facts cannot weaken a join",
        "=> left.definite",
        "=> !left.definite",
        monotone_with_sign,
    )
    p, q, w, z = BitVecs("possibleL possibleR writesL writesR", 16)

    def joined_sets(s):
        env = {"left.possible": p, "right.possible": q, "left.writes": w, "right.writes": z}
        (a, b), (c, d) = re.findall(r"UnionAssignments\((\w+\.\w+), (\w+\.\w+)\)", s)
        return Or((env[a] | env[b]) != p | q, (env[c] | env[d]) != w | z)

    yield proof(
        FLOW,
        523,
        "join_assignment_domains",
        "live join preserves both may-write domains",
        "right.possible",
        "right.writes",
        joined_sets,
    )

    def union(s):
        seed, action = extract(s, r"let result = (\w+).clone\(\).*result\.(\w+)\(decl\)")
        initial = {"left": p, "right": q}[seed]
        nonempty = initial | q if action == "add" else initial & ~q
        return If(Or(p == q, q == 0), p, If(p == 0, q, nonempty)) != p | q

    yield proof(
        FLOW,
        531,
        "assignment_union",
        "clone and insertion conserve the may-set",
        "left.clone",
        "right.clone",
        union,
    )

    def finally_delta(s):
        a, b, c = extract(
            s, r"input.IsDefinite\(i\) (\S+) \(output.IsDefinite\(i\) (\S+) (!?)entry"
        )
        prior = Bool("entry")
        result = op(a, x, op(b, y, Not(prior) if c else prior))
        return And(Implies(prior, x), result != Or(x, y))

    yield proof(
        FLOW,
        2143,
        "finally_fact_delta",
        "replay common exit facts onto each incoming path",
        "output.IsDefinite(i) &&",
        "output.IsDefinite(i) ||",
        finally_delta,
    )

    def finally_reach(s):
        cmp = extract(s, r"input.reachable (\S+) output.reachable")
        return op(cmp, l, r) != And(l, r)

    yield proof(
        FLOW,
        2144,
        "finally_completion",
        "abrupt finally suppresses the pending continuation",
        "reachable &&",
        "reachable ||",
        finally_reach,
    )

    def sets(s):
        saved = extract(s, r"CopyFlowSet\(result.possible, input.(\w+)\)")
        source = extract(s, r"for \(decl in output.(\w+)\)")
        return ({"possible": p, "writes": w}[saved] | {"possible": q, "writes": z}[source]) != p | z

    yield proof(
        FLOW,
        2147,
        "finally_may_write",
        "only writes in finally cross incoming edges",
        "in output.writes",
        "in output.possible",
        sets,
    )

    def local_let(s):
        var, init, global_, enum, member, extend, ctor, common = Bools(
            "var init global enum member extend ctor common"
        )
        flag = extract(s, r"if \((!?)vd.isVar\)")
        names = extract(s, r"if \(vd.TestAnyAttr\(([^)]+)\)")
        attrs = {"GLOBAL": global_, "INITIALIZED": init, "ENUM_CONSTRUCTOR": enum}
        immutable = Or(*[attrs[t] for t in re.findall(r"Attribute\.(\w+)", names)])
        member_mode = extract(s, r"Attribute.IN_EXTEND\) && (!?)inInitFunction")
        block = And(Or(member, extend), Not(ctor) if member_mode else ctor)
        actual = If(
            Not(var) if flag else var, False, Or(immutable, block, And(member, ctor, common))
        )
        allowed = Or(
            var,
            And(
                Not(Or(init, global_, enum)),
                Implies(Or(member, extend), ctor),
                Not(And(member, common)),
            ),
        )
        return actual == allowed

    yield proof(
        FLOW,
        201,
        "let_first_write",
        "mutable or uninitialized eligible binding admits assignment",
        "Attribute.INITIALIZED, ",
        "",
        local_let,
    )

    def exit_step(s):
        kill = extract(s, r"if \((!?)terminates\) \{ flowReachable = (\w+)")
        return If(Not(r) if kill[0] else r, kill[1] == "true", l) != And(l, Not(r))

    yield proof(
        FLOW,
        540,
        "termination_bit",
        "only nonterminating operations preserve reachability",
        "if (terminates)",
        "if (!terminates)",
        exit_step,
    )
    defaults = dict(re.findall(r"(\w+)!: Bool = (true|false)", src(FLOW, 536)))
    for line, name, call, exc in [
        (1812, "return", "ret", False),
        (1938, "throw", "throwExpr", True),
        (1943, "jump", "expr", False),
    ]:
        old = extract(src(FLOW, line), r"(RecordFlowExit\(" + call + r"(?:, exceptional: true)?\))")

        def transfer(s):
            args = extract(s, r"RecordFlowExit\((" + call + r"[^)]*)\)")
            values = defaults | dict(re.findall(r"(\w+): (true|false)", args))
            exceptional = values["exceptional"] == "true"
            terminal = values["terminates"] == "true"
            inside = Bool("inside_try")
            return Or(
                And(l, Not(terminal)),
                And(l, Or(Not(exceptional), inside)) != And(l, Or(Not(exc), inside)),
            )

        yield proof(
            FLOW,
            line,
            name + "_exit_protocol",
            "terminates and records the correct exit class",
            old,
            old[:-1] + ", terminates: false)",
            transfer,
        )

    def capture(s):
        # Always consider the full initial flags on a named function boundary.
        selected = extract(s, r"RestoreFlow\((outerState|SaveFlow\(\))\) \}$")
        return {"outerState": p, "SaveFlow()": q}[selected] != p

    yield proof(
        FLOW,
        945,
        "function_scope_restore",
        "nested assignments stay in their own flow",
        "RestoreFlow(outerState)",
        "RestoreFlow(SaveFlow())",
        capture,
    )


def branches():
    # Bit sets represent distinct initialized variables. At a reachable join
    # each output bit must hold in every incoming set.
    t, f, u, v = BitVecs("leftTrue leftFalse rightTrue rightFalse", 8)

    def rhs(s):
        test, a, b = extract(
            s,
            r"RestoreFlow\(if \(binary.op == TokenKind.(\w+)\) \{ left.(\w+) \} else \{ left.(\w+)",
        )
        is_and = Bool("is_and")
        table = {"onTrue": t, "onFalse": f}
        return If(is_and == (test == "AND"), table[a], table[b]) != If(is_and, t, f)

    yield proof(
        FLOW,
        2332,
        "short_circuit_input",
        "RHS starts from the only edge that evaluates it",
        "RestoreFlow(if (binary.op == TokenKind.AND",
        "RestoreFlow(if (binary.op == TokenKind.OR",
        rhs,
    )
    for line, side, old, new in [
        (2335, "AND", "left.onFalse, right.onFalse", "left.onTrue, right.onFalse"),
        (2338, "OR", "left.onTrue, right.onTrue", "left.onFalse, right.onTrue"),
    ]:

        def condition(s):
            a, b = re.findall(r"MergeFlow\(left.(on\w+), right.(on\w+)\)", s)[side == "OR"]
            actual = {"onTrue": t, "onFalse": f}[a] & {"onTrue": u, "onFalse": v}[b]
            return actual != (f & v if side == "AND" else t & u)

        yield proof(
            FLOW,
            line,
            side.lower() + "_shortcut_facts",
            "shortcut and RHS outcomes meet on the same truth edge",
            old,
            new,
            condition,
        )

    def let_pattern(s):
        seq = re.findall(
            r"let onFalse = SaveFlow|CheckInitInPattern\(pattern\)|return InitConditionFlow\(SaveFlow\(\), (?:onFalse|SaveFlow\(\))",
            s,
        )
        state = t
        saved = None
        for event in seq:
            if event.startswith("let"):
                saved = state
            if event.startswith("Check"):
                state = state | u
            if event.startswith("return"):
                fail = saved if event.endswith("onFalse") else state
                return Or(fail != t, state != (t | u))
        raise ValueError(seq)

    yield proof(
        FLOW,
        2346,
        "pattern_scope_split",
        "initializer facts reach both edges, bindings only the true edge",
        "SaveFlow(), onFalse, valid",
        "SaveFlow(), SaveFlow(), valid",
        let_pattern,
    )

    def branch(s):
        a, b = re.findall(r"RestoreFlow\(condition.(on\w+)\)", s)
        table = {"onTrue": t | u, "onFalse": t}
        return Or(
            table[a] != t | u,
            table[b] != t,
            ((table[a] | f) & (table[b] | v)) != ((t | u | f) & (t | v)),
        )

    yield proof(
        FLOW,
        2436,
        "if_let_match_equivalence",
        "two live branches match binding and wildcard case scopes",
        "RestoreFlow(condition.onFalse)",
        "RestoreFlow(condition.onTrue)",
        branch,
    )

    def loop(s):
        start, skip = extract(
            s, r"RestoreFlow\(condition.(on\w+)\).*start, condition.(on\w+), SaveFlow"
        )
        table = {"onTrue": t | u, "onFalse": t}
        # No breaks, both paths live. Body contributes additional facts f.
        return Or(table[start] != t | u, (table[skip] & (table[start] | f)) != t)

    yield proof(
        FLOW,
        2081,
        "while_let_match_equivalence",
        "match success binds the loop body, zero trips export no binding",
        "start, condition.onFalse",
        "start, condition.onTrue",
        loop,
    )

    def coalesce(s):
        first = extract(s, r"MergeFlow\((left|SaveFlow\(\)), SaveFlow\(\)\)")
        rhs = t | u
        return ((t if first == "left" else rhs) & rhs) != t

    yield proof(
        FLOW,
        2376,
        "coalesce_lazy_effects",
        "RHS-only writes cannot initialize the Some edge",
        "MergeFlow(left, SaveFlow())",
        "MergeFlow(SaveFlow(), SaveFlow())",
        coalesce,
    )

    def catch(s):
        irrefutable = Bool("irrefutable")
        a, b = extract(s, r"nextCase = if \((!?)irrefutable\) \{ guard.(on\w+)")
        cond = Not(irrefutable) if a else irrefutable
        return If(cond, {"onFalse": t | f, "onTrue": t | u}[b], t & (t | f)) != t | If(
            irrefutable, f, 0
        )

    yield proof(
        FLOW,
        2405,
        "guard_mismatch_edge",
        "only irrefutable patterns force guard evaluation",
        "if (irrefutable)",
        "if (!irrefutable)",
        catch,
    )

    def loop_control(s):
        ok = Bool("resolved")
        k1, k2 = re.findall(r"TypeManager.Get(\w+)Ty\(\)", s)
        return Or(
            If(ok, k1 == "Nothing", k2 == "Nothing") != ok,
            If(ok, k1 == "Invalid", k2 == "Invalid") == ok,
        )

    yield proof(
        "tJumpExpr",
        17,
        "jump_type_protocol",
        "only a resolved jump has bottom type",
        "GetNothingTy",
        "GetInvalidTy",
        loop_control,
    )


def types():
    # Finite subtype lattice: sets of 4 abstract inhabitants. Every 4-bit
    # pattern denotes a type; bottom is empty and union is the visible LUB.
    a, b, c, upper = BitVecs("then else third upper", 4)

    def sub(x, y):
        return x & y == x

    def lub_bad(result, xs):
        return Or(
            *[Not(sub(x, result)) for x in xs],
            And(*[sub(x, upper) for x in xs], Not(sub(result, upper))),
        )

    def branch_join(s):
        left, right = re.findall(r"ErrOrTy.TY\((\w+Ty)\)", s)
        items = re.findall(r"tys.Add\((\w+)\)", s)
        env = {"thenTy": a, "elseTy": b}
        res = If(a == 0, env[left], If(b == 0, env[right], env[items[0]] | env[items[1]]))
        return lub_bad(res, [a, b])

    yield proof(
        "tIfExpr",
        215,
        "if_visible_lub",
        "bottom shortcuts and two-value join are least upper bounds",
        "tys.Add(elseTy)",
        "tys.Add(thenTy)",
        branch_join,
    )

    def match_join(s):
        var = extract(s, r"tySet.Add\(([^)]+)\)")
        vals = [a, b, c]
        result = BitVecVal(0, 4)
        for x in vals:
            result = result | {"ty": x, "tys[0]": a}[var]
        return lub_bad(result, vals)

    yield proof(
        "sTypeCheckMatchExpr",
        62,
        "match_visible_lub",
        "three case values including duplicates and bottom",
        "tySet.Add(ty)",
        "tySet.Add(tys[0])",
        match_join,
    )

    def direct(s):
        pairs = re.findall(r"LessThan\(tm, (\w+), (\w+), order\)", s)
        order = extract(src("sJoinAndMeet", 333), r"FindSmallestTy\(tm, realTys, TyOrder.(\w+)")
        lhs, rhs = extract(
            src("sJoinAndMeet", 104), r"case TyOrder." + order + r" => tm.IsSubtype\((\w+), (\w+)\)"
        )

        def less(p, q):
            env = {"lhs": p, "rhs": q}
            return sub(env[lhs], env[rhs])

        current = a
        has = BoolVal(False)
        vals = [a, b, c]
        for ty in vals:
            d = {"current": current, "ty": ty}
            keep, replace = [less(d[i], d[j]) for i, j in pairs]
            current = If(And(has, keep), current, ty)
            has = Or(Not(has), keep, replace)
        valid = And(has, *[less(current, x) for x in vals])
        return Or(
            And(valid, lub_bad(current, vals)),
            And(Not(valid), Or(*[And(*[sub(y, x) for y in vals]) for x in vals])),
        )

    yield proof(
        "sJoinAndMeet",
        125,
        "direct_supertype_candidate",
        "three candidates yield a direct join iff one dominates",
        "LessThan(tm, ty, current",
        "LessThan(tm, current, ty",
        direct,
    )

    def subtype(s):
        args = extract(s, r"IsSubtype\((\w+), (\w+)\)")
        env = {"actualTy": a, "targetTy": b}
        return sub(*[env[x] for x in args]) != sub(a, b)

    yield proof(
        "tReturnExpr",
        42,
        "return_covariance",
        "a returned value must fit the declared type",
        "IsSubtype(actualTy, targetTy)",
        "IsSubtype(targetTy, actualTy)",
        subtype,
    )
    # Tags are arbitrary injective encodings, with spare values for unsupported kinds.
    tags = {}

    def tag(t):
        return tags.setdefault(t, len(tags) + 1)

    def member(var, labels):
        return Or(*[var == tag(k) for k in labels])

    x = BitVec("kind", 8)
    for line, name, labels, drop in [
        (16, "arithmetic", "ADD SUB MUL DIV EXP MOD BITAND BITOR BITXOR", "EXP"),
        (22, "relational", "EQUAL NOTEQ GT LT GE LE", "NOTEQ"),
        (27, "logical", "AND OR", "OR"),
        (31, "shift", "LSHIFT RSHIFT", "LSHIFT"),
        (
            432,
            "integer",
            "INT8 INT16 INT32 INT64 INT_NATIVE UINT8 UINT16 UINT32 UINT64 UINT_NATIVE IDEAL_INT",
            "UINT64",
        ),
    ]:

        def groups(s):
            choices = re.findall(r"== (?:TokenKind\.|TypeKind\.TYPE_)(\w+)", s)
            return member(x, choices) != member(x, labels.split())

        suffix = "TYPE_" if name == "integer" else ""
        yield proof(
            "tBinaryExpr",
            line,
            name + "_class",
            "exact " + name + " domain including unsupported tags",
            "." + suffix + drop,
            "." + suffix + next(k for k in labels.split() if k != drop),
            groups,
        )
    for line, kind, default in [(25, "INT", "INT64"), (29, "FLOAT", "FLOAT64")]:

        def default_type(s):
            ideal, base = extract(s, r"== TypeKind.TYPE_(\w+)\) \{ TypeKind.TYPE_(\w+)")
            return If(x == tag(ideal), BitVecVal(tag(base), 8), x) != If(
                x == tag("IDEAL_" + kind), BitVecVal(tag(default), 8), x
            )

        yield proof(
            "tLitConstExpr",
            line,
            "default_" + kind.lower() + "_width",
            "preserve explicit suffix and default unsuffixed literals to 64 bits",
            "TYPE_" + default,
            "TYPE_" + kind + "32",
            default_type,
        )

    def casts(s):
        arg = extract(s, r"typeArgs: \[([\w.()]+)\]")
        return {"asTy": a, "TypeManager.GetInvalidTy()": BitVecVal(15, 4)}[arg] != a

    yield proof(
        "tIsAsExprs",
        104,
        "as_payload_type",
        "successful cast boxes the requested type",
        "[asTy]",
        "[TypeManager.GetInvalidTy()]",
        casts,
    )


def lowering():
    # The observables here are argument identities, call order, result tags
    # and side-effect multiplicity. Values need not be distinct.
    a, b, c = BitVecs("payload fallback third", 16)
    have, guard, assign = Bools("present guard assignment")

    def coalesce(s):
        values = {"someVar": a, "right": b}
        first, second = re.findall(r"(?:caseBody|wildBody).body.add\((\w+)\)", s)
        some, none = extract(s, r"ConstructOptionMatch\(left, (\w+), (\w+),")
        env = {"caseBody": first, "wildBody": second}
        take, skip = env[some], env[none]
        return Or(
            If(have, values[take], values[skip]) != If(have, a, b),
            If(have, take == "right", skip == "right") == have,
        )

    yield proof(
        "aCoalescing",
        114,
        "coalesce_single_evaluation",
        "Some reads the payload and None alone evaluates RHS",
        "left, caseBody, wildBody",
        "left, wildBody, caseBody",
        coalesce,
    )

    def opt(s):
        value, other = extract(s, r"noneCaseExpr = if \(isAssign\) \{ (\w+)\(.*?\} else \{ (\w+)\(")
        cases = re.findall(r"matchCases.add\(CreateMatchCase\((\w+), (\w+)\)", s)

        def take(pair):
            pat, expr = pair
            return have if pat == "somePattern" else Not(have)

        def result(pair):
            return (
                a
                if pair[1] == "caseExpr"
                else If(
                    assign,
                    BitVecVal(int(value == "CreateUnitExpr"), 16),
                    BitVecVal(int(other == "CreateUnitExpr"), 16),
                )
            )

        return Or(
            take(cases[0]) == take(cases[1]),
            If(take(cases[0]), result(cases[0]), result(cases[1]))
            != If(have, a, If(assign, BitVecVal(1, 16), BitVecVal(0, 16))),
        )

    yield proof(
        PRE,
        376,
        "optional_assignment_vs_read",
        "absent receiver yields Unit for a store and None for a read",
        "if (isAssign) { CreateUnitExpr()",
        "if (isAssign) { CreateRefExprInCore(OPTION_NONE_CTOR)",
        opt,
    )

    def index_step(s):
        initial = int(extract(s, r"indexOfRightExpr: Int64 = (\d+)"))
        inc = extract(s, r"indexOfRightExpr(\+\+|--)")
        k, size = BitVecs("slot tupleSize", 64)
        nxt = k + (1 if inc == "++" else -1)
        return Or(
            BitVecVal(initial, 64) != 0,
            And(k >= 0, k < size, Or(nxt <= k, nxt > size, nxt != k + 1)),
        )

    yield proof(
        PRE,
        485,
        "tuple_slot_induction",
        "projection advances once per slot without crossing the tuple bound",
        "indexOfRightExpr++",
        "indexOfRightExpr--",
        index_step,
    )

    def tuple_swap(s):
        base = extract(s, r"rightExpr.baseExpr = (\w+)")
        # Project slot zero into slot one, then slot one into slot zero.
        slot1 = a
        slot0 = {"tempRefExpr": b, "source": slot1}[base]
        return slot0 != b

    yield proof(
        PRE,
        436,
        "tuple_alias_snapshot",
        "second projection reads the saved RHS across a swap",
        "= tempRefExpr",
        "= source",
        tuple_swap,
    )

    def endpoints(s):
        labels = re.findall(r"TokenKind.(LE|GE|LT|GT)\b", s)
        relation = {"LE": a <= b, "LT": a < b, "GE": a >= b, "GT": a > b}
        closed, up = Bools("closed increasing")
        le, ge, lt, gt = [relation[k] for k in labels]
        return If(closed, If(up, le, ge), If(up, lt, gt)) != Or(
            And(a == b, closed), If(up, a < b, a > b)
        )

    yield proof(
        FOR,
        560,
        "range_orientation",
        "open and closed bounds follow the sign of the step",
        "TokenKind.GE",
        "TokenKind.GT",
        endpoints,
    )

    def steps(s):
        left, sign, right = extract(s, r"return stepValue == (-?\d+) (\S+) stepValue == (-?\d+)")
        value = BitVec("step", 64)
        return op(sign, value == int(left), value == int(right)) != Or(value == -1, value == 1)

    yield proof(
        FOR,
        351,
        "unit_stride",
        "only forward and backward unit constants use scalar rearrangement",
        "== -1",
        "== -2",
        steps,
    )

    def progress(s):
        delta = int(extract(s, r'INTEGER, "(\d+)"'))
        change = extract(s, r"update.op = TokenKind.(\w+)")
        i, end = BitVecs("position end", 64)
        updated = i + delta if change == "ADD_ASSIGN" else i - delta
        return And(i >= 0, i < end, Or(updated <= i, updated > end, updated != i + 1))

    yield proof(
        FOR,
        296,
        "string_loop_progress",
        "live index progresses without signed overflow or skipping bytes",
        "ADD_ASSIGN",
        "SUB_ASSIGN",
        progress,
    )

    def string_cond(s):
        cmp = extract(s, r"TokenKind.(\w+)")
        i, end = BitVecs("position end", 64)
        return And(i >= 0, end >= 0, {"LT": i < end, "LE": i <= end}[cmp] != (i < end))

    yield proof(
        FOR,
        306,
        "string_loop_bound",
        "no element access at end position",
        "TokenKind.LT",
        "TokenKind.LE",
        string_cond,
    )

    def jump_case(s):
        stop = extract(s, r"CreateLoopJump\(refLoop, (true|false)\)") == "true"
        return If(have, False, stop) != Not(have)

    yield proof(
        FOR,
        748,
        "iterator_none_break",
        "exhaustion leaves the loop immediately",
        "refLoop, true",
        "refLoop, false",
        jump_case,
    )

    def jump_fallback(s):
        stop = extract(s, r"CreateLoopJump\(refLoop, (true|false)\)") == "true"
        return And(have, Not(guard), If(stop, False, True) != have)

    yield proof(
        FOR,
        764,
        "iterator_guard_continue",
        "pattern failure requests the next element",
        "refLoop, false",
        "refLoop, true",
        jump_fallback,
    )

    def inner(s):
        cases = re.findall(r"innerCases.add\((\w+)", s)
        run = And(have, guard, cases[0] == "casePat")
        return Or(run != And(have, guard), And(have, Not(guard), cases[-1] != "wildcardCase"))

    yield proof(
        FOR,
        822,
        "iterator_case_priority",
        "the wildcard cannot consume a valid guarded item",
        "innerCases.add(casePat)",
        "innerCases.add(CreateWildcardContinueCase(patternTy, refLoop))",
        inner,
    )

    def iter_order(s):
        events = re.findall(r"nodes.add\((\w+)\)", s)
        # One iterator creation before the first next(), even on empty input.
        return Concat(*[{"iterator": a, "whileExpr": b}[event] for event in events]) != Concat(a, b)

    yield proof(
        FOR,
        850,
        "iterator_creation_order",
        "iterator construction precedes the loop",
        "nodes.add(iterator) nodes.add(whileExpr)",
        "nodes.add(whileExpr) nodes.add(iterator)",
        iter_order,
    )

    def sequence(s):
        calls = re.findall(r"block.body.add\((\w+)\)", s)
        # Pack up to six disjoint, nonzero event tags in 18 bits.
        middle = calls[1:-1]
        if (
            calls[0] != "sbItem"
            or calls[-1] != "toStringCall"
            or any(x != "appendCall" for x in middle)
        ):
            raise ValueError(calls)
        result = BitVecVal(1, 18)
        for active, tag in [(have, 2), (guard, 3)]:
            for _ in middle:
                result = If(active, (result << 3) | tag, result)
        result = (result << 3) | 4
        # Octal digits display the event sequence directly.
        expected = If(have, If(guard, 0o1234, 0o124), If(guard, 0o134, 0o14))
        return result != Int2BV(expected, 18)

    yield proof(
        "aStrInterpolationExpr",
        348,
        "interpolation_order",
        "builder, two optional appends in order, final conversion",
        "block.body.add(appendCall)",
        "block.body.add(appendCall) block.body.add(appendCall)",
        sequence,
    )

    def compound(s):
        supported = "ADD SUB MUL EXP DIV MOD AND OR BITAND BITOR BITXOR LSHIFT RSHIFT".split()
        codes = {name: i + 1 for i, name in enumerate(supported)}
        tag = BitVec("property_operator", 8)
        result = BitVecVal(0, 8)
        for lhs, rhs in re.findall(r"case TokenKind.(\w+)_ASSIGN => Some\(TokenKind.(\w+)\)", s):
            result = If(tag == codes[lhs], codes[rhs], result)
        return result != If(ULE(tag, len(codes)), tag, 0)

    yield proof(
        "aUtils",
        55,
        "property_compound_operator",
        "all compound assignments preserve their underlying operator",
        "Some(TokenKind.SUB)",
        "Some(TokenKind.ADD)",
        compound,
    )

    def incdec(s):
        inc, dec = extract(s, r"== TokenKind.INCR\) \{ TokenKind.(\w+) \} else \{ TokenKind.(\w+)")
        unit = int(extract(s, r'INTEGER, "(\d+)"'))
        values = {"ADD": a + unit, "SUB": a - unit}
        return If(guard, values[inc], values[dec]) != If(guard, a + 1, a - 1)

    yield proof(
        "aUtils",
        112,
        "property_incdec_value",
        "setter receives the getter value plus or minus one",
        "TokenKind.SUB",
        "TokenKind.ADD",
        incdec,
    )

    def dispatch(s):
        yes, no = extract(
            s,
            r"lastCall.callKind = if \(isMemberAccessSuperCall\) \{ CallKind.(\w+) \} else \{ CallKind.(\w+)",
        )
        return If(guard, yes == "CALL_SUPER_FUNCTION", no == "CALL_SUPER_FUNCTION") != guard

    for line, label in [(185, "getter"), (265, "setter")]:
        yield proof(
            "aUtils",
            line,
            label + "_super_dispatch",
            "super access bypasses virtual dispatch",
            "lastCall.callKind = if (isMemberAccessSuperCall) { CallKind.CALL_SUPER_FUNCTION",
            "lastCall.callKind = if (isMemberAccessSuperCall) { CallKind.CALL_DECLARED_FUNCTION",
            dispatch,
        )

    def ctor(s):
        order = re.findall(r"DesugarPrimaryCtorHandle(Super|Param)\(|(CloneNodeAsSource)\(", s)
        result = BitVecVal(0, 48)
        for x, y in order:
            if x == "Super":
                result = If(have, (result << 16) | ZeroExt(32, a), result)
            elif x == "Param":
                result = (result << 16) | ZeroExt(32, b)
            elif y:
                result = (result << 16) | ZeroExt(32, c)
        return result != Concat(If(have, a, BitVecVal(0, 16)), b, c)

    yield proof(
        "dDesugarInTypeCheck",
        761,
        "primary_constructor_order",
        "optional super precedes member stores and residual body",
        "var bodyStartIndex = DesugarPrimaryCtorHandleSuper(decl, sourceBody, targetBody) DesugarPrimaryCtorHandleParam(decl, ctor, targetBody, targetParamList)",
        "DesugarPrimaryCtorHandleParam(decl, ctor, targetBody, targetParamList) var bodyStartIndex = DesugarPrimaryCtorHandleSuper(decl, sourceBody, targetBody)",
        ctor,
    )

    def leading(s):
        index = int(extract(s, r"add\(superCall, at: (\d+)"))
        return And(a != b, If(index == 0, a, b) != a)

    yield proof(
        "tDefaultMembers",
        299,
        "insert_super_first",
        "generated super dominates every preexisting statement",
        "at: 0",
        "at: 1",
        leading,
    )

    def defaults(s):
        cond = extract(s, r"if \((!?)param.TestAttr\(Attribute.HAS_INITIAL\)")
        filled = Not(have) if cond else have
        # SortCallArgumentByParamOrder overlays an explicit argument on a default.
        return Or(
            Or(filled, guard) != Or(have, guard),
            If(guard, b, If(filled, a, c)) != If(guard, b, If(have, a, c)),
        )

    yield proof(
        "sTypeCheckCall",
        1903,
        "default_slot_priority",
        "an explicit argument overrides the prefilled default",
        "if (param.TestAttr",
        "if (!param.TestAttr",
        defaults,
    )

    def named(s):
        slot = extract(s, r"out\[(\w+)\] = Some\(arg\) break")
        pos = BitVecVal(0, 8)
        param = BitVec("parameter", 8)
        where = {"pos": pos, "paramIdx": param}[slot]
        return And(
            ULT(param, 2),
            Or(
                If(where == 0, c, a) != If(param == 0, c, a),
                If(where == 1, c, b) != If(param == 1, c, b),
            ),
        )

    yield proof(
        "sTypeCheckCall",
        1858,
        "named_override_by_index",
        "two named slots retain the unmatched default",
        "out[paramIdx]",
        "out[pos]",
        named,
    )

    def helper(s):
        rhs = extract(s, r"return (!?)SameDecl\(ownerFunc, outer\)")
        same = Bool("same_body")
        return And(have, Not(same), If(rhs == "!", Not(guard), guard) != Not(guard))

    yield proof(
        "sTypeCheckUtil",
        341,
        "default_receiver_exemption",
        "mutable owner helper is distinct from a capturing closure",
        "!SameDecl(ownerFunc",
        "SameDecl(ownerFunc",
        helper,
    )


def composed():
    # Resolve binary candidate predicates all the way down to type-kind tags.
    key = "tBinaryExpr"
    opid, ty = BitVecs("operator typeKind", 8)
    mapping = {}

    def code(t):
        return mapping.setdefault(t, len(mapping) + 1)

    def accepts(tag, choices):
        return Or(*[tag == code(k) for k in choices])

    def domain(tag, labels):
        return accepts(tag, labels.split())

    isint = domain(
        ty, "INT8 INT16 INT32 INT64 INT_NATIVE UINT8 UINT16 UINT32 UINT64 UINT_NATIVE IDEAL_INT"
    )
    floating = domain(ty, "FLOAT16 FLOAT32 FLOAT64 IDEAL_FLOAT")
    numeric = Or(isint, floating)
    ordered = Or(numeric, domain(ty, "RUNE"))
    spec = Or(
        And(domain(opid, "ADD SUB MUL DIV"), numeric),
        And(domain(opid, "MOD BITAND BITOR BITXOR LSHIFT RSHIFT"), isint),
        And(domain(opid, "GT LT GE LE"), ordered),
        And(domain(opid, "EQUAL NOTEQ"), Or(ordered, domain(ty, "BOOLEAN UNIT"))),
    )

    def categories(s):
        def primitives(text):
            return accepts(ty, re.findall(r"TypeKind.TYPE_(\w+)", text))

        predicates = {}

        def translate(expr):
            return Or(
                primitives(expr), *[predicates[f] for f in re.findall(r"(Is\w+Kind)\(kind\)", expr)]
            )

        for n in [432, 439, 444]:
            name, expr = extract(src(key, n), r"func (\w+)\(.*?return (.*) \}")
            predicates[name] = translate(expr)
        actual = BoolVal(False)
        for cond, ret in reversed(re.findall(r"if \((.*?)\) \{ return (.*?) \}", s)):
            actual = If(accepts(opid, re.findall(r"TokenKind.(\w+)", cond)), translate(ret), actual)
        return actual != spec

    yield proof(
        key,
        449,
        "operator_type_matrix",
        "builtin operand admissibility across numeric, rune, boolean and unit kinds",
        "return IsArithmeticIntegerKind(kind)",
        "return IsArithmeticNumericKind(kind)",
        categories,
    )

    def overload(s):
        equal = domain(opid, "EQUAL NOTEQ")
        supported, left_tuple, right_tuple = Bools("overloadable tupleL tupleR")
        sign = extract(s, r"&& (!?)HasTupleEqualityOperands")
        cmp = extract(src(key, 264), r"return leftTy.IsTuple\(\) (\S+) rightTy.IsTuple")
        tuple_op = And(equal, op(cmp, left_tuple, right_tuple))
        actual = And(supported, Not(tuple_op) if sign else tuple_op)
        return actual != And(supported, Or(Not(equal), Not(left_tuple), Not(right_tuple)))

    yield proof(
        key,
        273,
        "exclude_tuple_overload",
        "typed tuple equality stays on the structural path",
        "!HasTupleEqualityOperands",
        "HasTupleEqualityOperands",
        overload,
    )

    def nested(s):
        # Unroll three Option layers, stopping at the first malformed arity.
        arity = BitVecs("outerArity midArity leafArity", 4)
        x, y, z = Bools("hit1 hit2 hit3")
        sign, size = extract(s, r"currentTarget.typeArgs.size (\S+) (\d+)")
        res = BoolVal(False)
        for length, hit in reversed(list(zip(arity, [x, y, z]))):
            res = And(Not(op(sign, length, int(size))), Or(hit, res))
        i, j, k = arity
        return res != Or(And(i == 1, x), And(i == 1, j == 1, y), And(i == 1, j == 1, k == 1, z))

    yield proof(
        "tIsAsExprs",
        58,
        "cast_nested_boxing",
        "three nested options reject malformed wrappers before equality",
        "size != 1",
        "size > 1",
        nested,
    )

    def typed(s):
        t, f, u = BitVecs("thenFacts elseFacts initialFacts", 8)
        both = extract(src(FLOW, 522), r"left.definite\[i\] (\S+) right.definite")

        def merge(a, b):
            return a & b if both == "&&" else a | b

        before, after = extract(s, r"MergeFlow\((thenExit|SaveFlow\(\)), (thenExit|SaveFlow\(\))\)")
        live1, live2 = Bools("then_live else_live")
        env = {"thenExit": (live1, t | u), "SaveFlow()": (live2, f | u)}
        l, a = env[before]
        r, b = env[after]
        result = If(l, If(r, merge(a, b), a), b)
        masks = If(live1, t, BitVecVal(255, 8)) & If(live2, f, BitVecVal(255, 8))
        return And(Or(live1, live2), result != (masks | u))

    yield proof(
        FLOW,
        2441,
        "if_transfer_aware_join",
        "one abrupt arm cannot mask the surviving initialization set",
        "MergeFlow(thenExit, SaveFlow())",
        "MergeFlow(SaveFlow(), SaveFlow())",
        typed,
    )

    def read(s):
        n, step = extract(
            s, r"var count = args\?.size \?\? call.args.size.*count(\+\+|--) .*?argument\((\w+)\)"
        )
        total = BitVec("argument_count", 64)
        pivot = total + (-1 if n == "--" else 1)
        index = BitVec("argument_index", 64)
        rhs = If(index == {"count": pivot}[step], 1, 0)
        ordinary = If(And(index >= 0, index < pivot), 1, 0)
        return And(
            total > 0, Or(pivot != total - 1, And(index >= 0, index < total, rhs + ordinary != 1))
        )

    yield proof(
        FLOW,
        1792,
        "assignment_argument_partition",
        "positive arity partitions the last argument from the remaining prefix",
        "count--",
        "count++",
        read,
    )


def obligations():
    yield from flow()
    yield from branches()
    yield from types()
    yield from lowering()
    yield from composed()
