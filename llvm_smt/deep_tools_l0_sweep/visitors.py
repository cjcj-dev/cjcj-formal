from z3 import And, Bools, If, Implies, Ints, Not, Or

from vc import src

short = src("cjlint/src/ShortCircuitRules")
comp = src("cjlint/src/ComparisonRules")
lock = src("cjlint/src/LockRules")
func = src("cjlint/src/FunctionRules")


def visitors():
    a, b, c, d, k = Ints("a b c d kind")
    x, y, u, v, w = Bools("x y u v w")
    s = short("ShortCircuitCheck.functionEffect")
    s.need(
        "if (effects.contains(function)) { return true }",
        "if (active.contains(function)) { return false }",
        "active.add(function)",
        "active.remove(function)",
        "if (effect) { effects.add(function) }",
    )
    cached = s.guard("effects.contains(function)", {"effects.contains(function)": x})
    active = s.guard("active.contains(function)", {"active.contains(function)": y})
    s.check(
        "lint_recursion",
        True,
        If(cached, 1, If(active, 0, 2)),
        If(cached, 1, 2),
        lambda action: And(Implies(y, action != 2), Implies(x, action == 1)),
        "cached effects win and active recursion does not reenter",
        "omit active guard",
    )
    ext = s.guard(
        "!reference.isBaseFunc && (target.TestAttr(Attribute.GLOBAL) || (member && (target.TestAttr(Attribute.IN_CLASSLIKE) || target.TestAttr(Attribute.IN_STRUCT))))",
        {
            "reference.isBaseFunc": x,
            "target.TestAttr(Attribute.GLOBAL)": y,
            "member": u,
            "target.TestAttr(Attribute.IN_CLASSLIKE)": v,
            "target.TestAttr(Attribute.IN_STRUCT)": w,
        },
    )
    s.branch(
        "lint_external",
        ext,
        True,
        lambda classified: If(
            x, Not(classified), If(Or(y, Not(u)), classified == y, classified == Or(v, w))
        ),
        "member context required for nonglobal external state",
        And(Not(x), Or(y, v, w)),
        "ignore member context",
    )
    effect = s.expr(
        'state.contains("call") || (state.contains("external") && state.contains("operation"))',
        {'state.contains("call")': x, 'state.contains("external")': y, 'state.contains("operation")': u},
    )
    s.branch(
        "lint_effect_summary",
        effect,
        True,
        lambda effect: If(x, effect, If(y, effect == u, Not(effect))),
        "propagate calls but pair external access with a write",
        Or(x, y, u),
        "report reads alone",
    )
    s = short("ShortCircuitCheck.run").need(
        "functionEffect(function", "if (let Some(right) <- binary.rightExpr) { operand(right) }"
    )
    op = s.guard(
        "binary.op == TokenKind.AND || binary.op == TokenKind.OR || binary.op == TokenKind.COALESCING",
        {"binary.op": k, "TokenKind.AND": 1, "TokenKind.OR": 2, "TokenKind.COALESCING": 3},
    )
    s.branch(
        "lint_rhs",
        And(op, x),
        True,
        lambda visit: visit == And(x, k >= 1, k <= 3),
        "second pass visits existing conditional RHS only",
        And(op, y),
        "use left operand presence",
    )
    s = short("ShortCircuitCheck.operand").need(
        "if (let Some(call) <- (desugared as CallExpr))",
        "if (effects.contains(function)) { emit(assignment, operandName(assignment)) }",
        "return VisitAction.SKIP_CHILDREN",
        "emit(assignment, operandName(assignment)); return VisitAction.SKIP_CHILDREN",
    )
    report = s.guard("effects.contains(function)", {"effects.contains(function)": u})
    s.check(
        "lint_assignment_once",
        True,
        If(x, If(And(y, report), 1, 0), 1),
        If(And(x, y, report), 2, 1),
        lambda n: And(n <= 1, Implies(And(x, Not(y)), n == 0), Implies(Not(x), n == 1)),
        "resolved effect path cannot fall through into ordinary assignment diagnostic",
        "remove early skip",
    )
    s.need(
        "if (increment.desugarExpr.isSome()) { return VisitAction.WALK_CHILDREN }",
        "emit(increment",
        "return VisitAction.SKIP_CHILDREN",
    )
    walk = s.guard("increment.desugarExpr.isSome()", {"increment.desugarExpr.isSome()": x})
    s.branch(
        "lint_increment_walk",
        And(Not(walk), y),
        True,
        lambda emit: Implies(emit, And(Not(x), y)),
        "desugared increment delegates reporting to children",
        y,
        "emit on wrapper too",
    )
    s = comp("checkConstantComparisonOperand")
    g = s.guard(
        "(variable.isConst && !right.isConst) || (!variable.isVar && right.isVar)",
        {"variable.isConst": x, "right.isConst": y, "variable.isVar": u, "right.isVar": v},
    )
    s.branch(
        "lint_constant_direction",
        g,
        And(Not(And(x, u)), Not(And(y, v))),
        lambda emit: emit == (If(x, 2, If(u, 0, 1)) > If(y, 2, If(v, 0, 1))),
        "report when left is more constant than right",
        And(x, Not(y)),
        "ignore immutable versus mutable",
    )
    s = comp("comparisonInterval")
    s.need(
        "if (expression.op != TokenKind.AND) { return false }",
        "comparisonVariable(left.rightExpr)",
        "comparisonVariable(right.leftExpr)",
    )
    expr = s.find(r"return (a == b .*?) \}")[1]
    g = s.expr(
        expr,
        {
            "a": a,
            "b": b,
            "left.op": c,
            "right.op": d,
            "TokenKind.LT": 1,
            "TokenKind.LE": 2,
            "TokenKind.GT": 3,
            "TokenKind.GE": 4,
        },
    )
    s.branch(
        "lint_interval",
        g,
        True,
        lambda interval: interval == And(a == b, c >= 1, c <= 4, d >= 1, d <= 4, (c <= 2) == (d <= 2)),
        "shared middle declaration and monotone comparison directions required",
        And(a == b, c <= 2, d <= 2),
        "omit descending comparisons",
    )
    s = comp("checkConstantComparisons")
    skip = s.guard(
        "binary.desugarExpr.isNone() && comparisonInterval(binary)",
        {"binary.desugarExpr.isNone()": Not(x), "comparisonInterval(binary)": y},
    )
    s.branch(
        "lint_desugared",
        skip,
        True,
        lambda prune: Implies(x, Not(prune)),
        "interval pruning cannot suppress desugared call analysis",
        y,
        "ignore desugaring",
    )
    g = s.guard("call.args.size == 1", {"call.args.size": a})
    s.need("call.args[0].expr", "(argument as RefExpr).isSome()")
    s.branch(
        "lint_receiver_arity",
        g,
        a >= 0,
        lambda access: Implies(access, And(a > 0, a < 2)),
        "member comparison has exactly one explicit argument",
        a <= 1,
        "accept empty call",
    )
    g = s.guard(
        "left.GetTy().isSome() && right.GetTy().isSome()",
        {"left.GetTy().isSome()": x, "right.GetTy().isSome()": y},
    )
    s.branch(
        "lint_typed_pair",
        g,
        True,
        lambda check: Implies(Or(Not(x), Not(y)), Not(check)),
        "unresolved side blocks direct comparison check",
        Or(x, y),
        "allow partial typing",
    )
    s = lock("checkTryLocks")
    s.need(
        'let key = "${attempt.begin.fileID}:${attempt.begin.line}"',
        "if (checked.contains(key)) { return VisitAction.SKIP_CHILDREN }",
    )
    s.witness(
        "lint_same_line",
        a == 1,
        b == 7,
        c == 3,
        d == 40,
        c != d,
        file=a,
        line=b,
        firstColumn=c,
        secondColumn=d,
    )
    g = s.guard(
        "variables.contains(variable) && !acquired.contains(identity)",
        {"variables.contains(variable)": x, "acquired.contains(identity)": y},
    )
    s.branch(
        "lint_acquire_unique",
        g,
        True,
        lambda add: Implies(add, And(x, Not(y))),
        "only first acquisition of a known mutex is recorded",
        x,
        "overwrite first lock record",
    )
    s.need(
        'if (member.field == "unlock")',
        "acquired.get(identity)",
        "record.released = true",
        "if (record.released) { continue }",
    )
    release = s.guard('member.field == "unlock"', {'member.field == "unlock"': x})
    s.branch(
        "lint_finally_identity",
        Not(And(release, a == b)),
        True,
        lambda report: If(a != b, report, report == Not(x)),
        "a single finally unlock cancels only matching acquisition",
        Not(release),
        "ignore receiver identity",
    )
    s = lock("ThreadSafetyCheck.assignmentSafe")
    g = s.expr(
        "!target.TestAttr(Attribute.STATIC) && !target.TestAttr(Attribute.GLOBAL)",
        {"target.TestAttr(Attribute.STATIC)": x, "target.TestAttr(Attribute.GLOBAL)": y},
    )
    s.branch(
        "lint_shared_store",
        g,
        True,
        lambda safe: Not(safe) == Or(x, y),
        "static and global reference stores need protection",
        Not(y),
        "forget static storage",
    )
    s = lock("ThreadSafetyCheck.blockSafe")
    g = s.guard("!locked && !assignmentSafe(assignment)", {"locked": x, "assignmentSafe(assignment)": y})
    s.branch(
        "lint_store_gate",
        g,
        True,
        lambda reject: Not(reject) == Or(x, y),
        "unsafe assignment requires held lock",
    )
    enter = s.guard("state == 1", {"state": k})
    leave = s.guard("state == -1", {"state": k})
    s.branch(
        "lint_mutex_transfer",
        If(enter, True, If(leave, False, x)),
        And(k >= -1, k <= 1),
        lambda held: If(k == 0, held == x, held == (k > 0)),
        "lock and unlock update held flag while other calls preserve it",
        Or(enter, x),
        "omit unlock",
    )
    s.need(
        "if (safe.contains(call) || checked.contains(call)) { continue }",
        "checked.add(call)",
        "if (!callSafe(call) && !locked) { return false }",
        "safe.add(call)",
    )
    # Re-evaluation of the same unsafe node returns true after failure.
    fail = s.guard("!callSafe(call) && !locked", {"locked": x, "callSafe(call)": y})
    previous = s.guard(
        "safe.contains(call) || checked.contains(call)",
        {"safe.contains(call)": Not(fail), "checked.contains(call)": u},
    )
    s.witness(
        "lint_checked_retry",
        fail,
        u,
        previous,
        locked=x,
        calleeSafe=y,
        firstFails=fail,
        retrySkips=previous,
    )
    s = func("responsibilityControl")
    kinds = ["IfExpr", "WhileExpr", "DoWhileExpr", "ForInExpr", "MatchExpr"]
    control = s.expr(
        s.body.removeprefix("return "),
        {"(node as " + kind + ").isSome()": k == j for j, kind in enumerate(kinds)},
    )
    s.branch(
        "lint_direct_control",
        control,
        True,
        lambda descend: descend == And(k >= 0, k < 5),
        "only five direct control kinds contribute and nested functions are opaque",
        Or(control, k == 5),
        "include nested functions",
    )
    s = func("responsibilityBlockDepth").need("depth = responsibilityMax(depth, responsibilityDepth(node))")
    g = s.guard("responsibilityControl(node)", {"responsibilityControl(node)": x})
    s.check(
        "lint_block_depth",
        And(a >= 0, b >= 0),
        If(And(g, b > a), b, a),
        If(g, b, a),
        lambda depth: And(depth >= a, If(x, And(depth >= b, Or(depth == a, depth == b)), depth == a)),
        "maximum depth is monotonic and ignores non-control siblings",
        "replace maximum with last depth",
    )
    s = func("responsibilityDepth").need(
        "expr.thenBody", "expr.elseBody", "depth += responsibilityBlockDepth(block)", "return 1 + depth"
    )
    result = s.expr("1 + depth", {"depth": a + b})
    s.check(
        "lint_branch_metric",
        And(a >= 0, b >= 0),
        result,
        1 + If(a > b, a, b),
        lambda total: And(total - a > b, total - b > a),
        "if metric includes contributions from both block arms",
        "take maximum instead of sum",
    )
