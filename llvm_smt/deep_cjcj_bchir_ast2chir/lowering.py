"""Extract successor order and control contexts. Block IDs are uninterpreted
integers. Branch predicates abstract already evaluated frontend expressions."""

from core import Body, CO, EM, EX, LK, LO, MA, VM, bit, calc, choose, grab, re, require, z


def edge(b, rx, cond, targets, swap=False):
    t, f = re.search(rx, b).groups()
    if swap:
        t, f = f, t
    return z.If(cond, targets[t], targets[f])


def short(check):
    l, r, aborts = z.Bools("left right rhs_throws")
    effects = z.Int("effects")
    route = Body("translate/TranslatorExpr", "EmitBinary")
    require(
        route,
        "lhs = TranslateExprArg(leftExpr)",
        "ExprKind.AND",
        "return TransShortCircuitAnd(lhs, rightExpr",
        "ExprKind.OR",
        "return TransShortCircuitOr(lhs, rightExpr",
        "rhs = TranslateExprArg(rightExpr)",
    )
    lazy = z.Bool("lazy")
    eager = route[: route.index("return TransShortCircuitOr")].count("TranslateExprArg(rightExpr)")
    check(
        route,
        "short_eager_count",
        [],
        z.If(lazy, eager, route.count("TranslateExprArg(rightExpr)")),
        bit(z.Not(lazy)),
        z.If(lazy, eager + 1, 1),
        "lazy dispatcher evaluates only LHS before branching",
        "hoist RHS into preheader",
    )
    for op in ["And", "Or"]:
        b = Body(CO, "TransShortCircuit" + op)
        blocks = dict(re.findall(r"currentBlock = (\w+Block) (.*?)(?= currentBlock = |$)", b))
        require(
            b,
            "CreateWrappedBranch",
            "currentBlock = thenBlock",
            "currentBlock = elseBlock",
            "currentBlock = endBlock",
            "Load(boolTy, resultLoc",
        )
        for block in ("thenBlock", "elseBlock"):
            require(blocks[block], "CreateGoTo(endBlock, CurrentBlock())")
        rhs = {k: "TranslateSubExprToLoc(rightExpr, Some(resultLoc)" in v for k, v in blocks.items()}
        value = {
            k: r if rhs[k] else z.BoolVal("CreateBoolConstant(boolTy, true," in v) for k, v in blocks.items()
        }
        rx = r"leftValue, (\w+), (\w+), CurrentBlock"
        takes = edge(b, rx, l, rhs)
        wanted = l if op == "And" else z.Not(l)
        ref = z.And(l, r) if op == "And" else z.Or(l, r)
        check(
            b,
            "short_" + op.lower() + "_trace",
            [],
            [effects + bit(takes), z.And(takes, aborts)],
            [z.If(wanted, effects + 1, effects), z.And(wanted, aborts)],
            [effects + 1, aborts],
            "RHS side effect and exception occur exactly on required edge",
            "evaluate right unconditionally",
        )
        check(
            b,
            "short_" + op.lower() + "_join",
            [z.Not(z.And(takes, aborts))],
            edge(b, rx, l, value),
            ref,
            edge(b, rx, l, value, True),
            "both normal predecessors initialize the joined Boolean",
            "swap then and else targets",
        )
        g = Body(MA, "TranslateMatchGuardCondition")
        pat = r"match guard " + ("&&" if op == "And" else r"\|\|") + r' lhs"\), (\w+), (\w+),'
        require(g, "currentBlock = rightBlock", '"match guard rhs"), trueBlock, falseBlock')
        target = {"rightBlock": bit(r), "trueBlock": 1, "falseBlock": 0}
        check(
            g,
            "guard_" + op.lower(),
            [],
            edge(g, pat, l, target),
            bit(ref),
            edge(g, pat, l, target, True),
            "match guard recursion preserves lazy result edge",
            "exchange left guard successors",
        )
    b = Body(CO, "TranslateBinary")
    require(
        b,
        "let left = TranslateCondition",
        "let right = TranslateCondition",
        "AstTokenKind.AND",
        "CreateGoto(branchBlock, left.tb",
        "right.fb = MergeBlocks(left.fb",
        "CreateGoto(branchBlock, leftFalseBlock)",
        "right.tb = MergeBlocks(left.tb",
    )
    isand = z.Bool("is_and")
    check(
        b,
        "condition_dangling_edges",
        [],
        z.If(isand, z.If(l, r, False), z.If(l, True, r)),
        z.If(isand, z.And(l, r), z.Or(l, r)),
        z.If(l, r, False),
        "condition-mode dangling edges preserve short circuit",
        "always take AND merge",
    )


def matches(check):
    n, i = z.Ints("arms i")
    b = Body(MA, "TranslateMatchWithSelector")
    require(
        b,
        "while (caseIdx < caseNum)",
        "TranslatePatternGuard(current, falseBlock, matchedBlock",
        "CreateGoTo(currentBody, trueBlock)",
        "caseIdx == caseNum - ",
        "Attribute.UNREACHABLE",
        "currentBlock = falseBlock",
        "caseIdx++",
    )
    offset = int(grab(r"caseIdx == caseNum - (\d+)", b))
    check(
        b,
        "match_decision_chain",
        [i >= 0, i < n],
        z.If(i == n - offset, -1, i + b.count("caseIdx++")),
        z.If(i + 1 < n, i + 1, -1),
        z.If(i == n - offset, -1, i + 2),
        "failed arm advances once or reaches exhaustive fallback",
        "skip next arm",
    )
    b = Body(MA, "TranslatePatternGuard")
    require(
        b,
        "patternGuard.isNone()",
        "return trueBlock",
        "currentBlock = trueBlock",
        '"match pattern guard"), newTrueBlock, falseBlock',
        "return newTrueBlock",
    )
    hits = z.Bools("p0 p1 p2 p3")
    guards = z.Bools("g0 g1 g2 g3")
    present = z.Bools("has0 has1 has2 has3")
    selected = corrupt = z.IntVal(-1)
    ok = [z.And(p, z.Implies(h, g)) for p, h, g in zip(hits, present, guards)]
    for j in reversed(range(4)):
        selected = z.If(hits[j], z.If(present[j], z.If(guards[j], j, selected), j), selected)
        corrupt = z.If(hits[j], j, corrupt)
    ref = sum((j + 1) * bit(z.And(ok[j], z.Not(z.Or(*ok[:j])))) for j in range(4)) - 1
    check(
        b,
        "match_first_guarded",
        [],
        selected,
        ref,
        corrupt,
        "four ordered guarded arms select first successful match",
        "bypass pattern guard",
    )
    b = Body(MA, "TranslateMatchCaseBody")
    require(
        b,
        "TerminatorOf(CurrentBlock()).isSome()) { return currentBody",
        "emit.HasPendingForInSuccessors() || emit.IsBlockReachable",
        "CreateGoTo(endBlock",
        "CreateExit(None",
    )
    term, pending, live = z.Bools("term pending live")
    check(
        b,
        "match_delayed_reachability",
        [],
        z.If(term, 0, z.If(z.Or(pending, live), 1, 2)),
        z.If(term, 0, z.If(z.And(z.Not(live), z.Not(pending)), 2, 1)),
        z.If(term, 0, z.If(live, 1, 2)),
        "preserve unsealed for-in exits and existing terminators",
        "drop pending edges",
    )
    b = Body(MA, "TranslateTrivialMatchAsTable")
    require(
        b,
        "if (!isStillReachable)",
        "continue",
        "WILDCARD_PATTERN",
        "defaultBlock = currentBody",
        "isStillReachable = false",
        "indexToBodies.contains(patternVal)",
        "continue",
        "indexToBodies[patternVal] = currentBody",
        "indexes.add(key)",
        "blocks.add(indexToBodies.get(key)",
        "CreateMultiBranch(castedVal, defaultBlock, indexes.toArray(), blocks.toArray()",
    )
    keys = z.BitVecs("k0 k1 k2 k3", 64)
    query = z.BitVec("selector", 64)
    stars = z.Bools("star0 star1 star2 star3")

    # Project the map to an arbitrary key. This covers duplicates, an early
    # wildcard and a miss with no default (unreachable sentinel).
    def table(overwrite=False, after=False):
        active = z.BoolVal(True)
        entry = default = z.IntVal(-1)
        for j, (k, w) in enumerate(zip(keys, stars)):
            default = z.If(z.And(active, w), j, default)
            put = z.And(active, z.Not(w), k == query, z.Or(entry == -1, overwrite))
            entry = z.If(put, j, entry)
            if not after:
                active = z.And(active, z.Not(w))
        return z.If(entry == -1, default, entry)

    ref = z.IntVal(-1)
    for j in reversed(range(4)):
        ref = z.If(z.Or(stars[j], keys[j] == query), j, ref)
    check(
        b,
        "match_table_first",
        [],
        table(),
        ref,
        table(True),
        "four-arm map preserves earliest duplicate and wildcard order",
        "overwrite duplicate key",
    )
    check(
        b,
        "match_table_default",
        [z.Or(*stars)],
        table(),
        ref,
        table(after=True),
        "wildcard cuts off all later constants",
        "keep scanning after wildcard",
    )
    b = Body(MA, "TranslateSecondLevelTable")
    require(
        b,
        "if (idx + 1 == infos.size) { endBlock }",
        "var patternIdx = start",
        "path.add(UInt64(1 + patternIdx))",
        "nextBlock, falseBlock",
        "currentBlock = falseBlock",
    )
    wild, constant = z.Bools("wild_group current_constant")
    a, c = map(int, re.search(r"!= ASTKind.WILDCARD_PATTERN\) \{ (\d+) \} else \{ (\d+) \}", b).groups())
    start = z.If(z.And(wild, constant), a, c)
    check(
        b,
        "match_second_retest",
        [n >= 1],
        n - start,
        n - 1 + bit(z.And(wild, constant)),
        n - 1,
        "constant in wildcard fallback retests payload zero",
        "always skip first payload",
    )
    delta = int(grab(r"path.add\(UInt64\((\d+) \+ patternIdx", b))
    check(
        b,
        "match_payload_path",
        [i >= 0, i < n],
        [i + delta > 0, i + delta <= n, i + delta - 1],
        [True, True, i],
        [i > 0, i <= n, i - 1],
        "payload path excludes discriminant and indexes constructor fields",
        "include tag as first field",
    )
    b = Body(MA, "TranslateEnumPatternMatchAsTable")
    require(
        b,
        "wildcardIdx = idx",
        "indexes.add(key)",
        "blocks.add(matchInfo.firstSwitchBlocks.get(key)",
        "caseIdx >= wildcardIdx",
        "continue",
        "emit.CreateGoTo(bodyBlock, block)",
    )
    wildcard = z.Int("wildcard")
    check(
        b,
        "match_enum_cutoff",
        [i >= 0, i < n, wildcard >= 0, wildcard <= n],
        z.Not(i >= wildcard),
        i + 1 <= wildcard,
        z.Not(i > wildcard),
        "second-level branch bodies precede first wildcard",
        "emit wildcard twice",
    )


def switches(check):
    b = Body(VM, "InterpretSwitchWithType")
    n, i, pc, l, r = z.Ints("count index pc left right")
    require(
        b,
        "caseCount < 0",
        "caseStart = switchPc +",
        "defaultTargetIndex = caseStart + caseCount *",
        "targetStart = defaultTargetIndex +",
        "caseValue < realValue",
        "left = mid +",
        "right = mid",
        "left < caseCount",
        "== realValue",
        "Get(targetStart + left)",
        "Get(defaultTargetIndex)",
    )
    start = pc + int(grab(r"caseStart = switchPc \+ (\d+)", b))
    stride = int(grab(r"caseStart \+ caseCount \* (\d+)", b))
    default = start + n * stride
    target = default + int(grab(r"targetStart = defaultTargetIndex \+ (\d+)", b))
    linker = Body(LK, "GetLinkedInstructionSize")
    length = calc(grab(r"caseCount = .*? return (.*?) \}", linker), caseCount=n)
    d = [pc >= 0, n >= 0, pc + length < 2**63]
    check(
        b,
        "switch_default_bounds",
        d,
        [default >= pc + 3, target + n],
        [True, pc + length],
        [default >= pc + 3, default + n],
        "default and targets fill linker-declared instruction size",
        "overlap default and first target",
    )
    check(
        b,
        "switch_operand_bounds",
        d + [i >= 0, i < n],
        [start + stride * i + 1 < default, target + i < pc + length],
        [True, True],
        [start + stride * i + 2 < default, target + i < pc + length],
        "each two-cell key and corresponding target are disjoint and in bounds",
        "consume third key cell",
    )
    divisor = int(grab(r"\(right - left\) / (\d+)", b))
    step = int(grab(r"left = mid \+ (\d+)", b))
    mid = l + (r - l) / divisor
    less = z.Bool("less")
    rem = z.If(less, r - mid - step, mid - l)
    check(
        b,
        "switch_search_rank",
        [l >= 0, l < r, r <= n],
        [mid >= l, mid < r, rem >= 0, rem < r - l],
        [True] * 4,
        [mid >= l, mid < r, rem >= 0, z.If(less, r - mid, mid - l) < r - l],
        "binary search stays in range and shrinks on both outcomes",
        "reuse mid on less-than path",
    )
    # Independent linear lookup versus lower_bound over four sorted keys.
    keys = z.Ints("key0 key1 key2 key3")
    q = z.Int("needle")

    def find(wrong):
        lo, hi = z.IntVal(0), z.IntVal(4)
        for _ in range(3):
            m = lo + (hi - lo) / divisor
            test = choose(m, keys) <= q if wrong else choose(m, keys) < q
            lo, hi = z.If(z.And(lo < hi, test), m + step, lo), z.If(z.And(lo < hi, z.Not(test)), m, hi)
        return z.If(z.And(lo < 4, choose(lo, keys) == q), lo, -1)

    ref = sum((j + 1) * bit(key == q) for j, key in enumerate(keys)) - 1
    check(
        b,
        "switch_lookup",
        [keys[j] < keys[j + 1] for j in range(3)],
        find(False),
        ref,
        find(True),
        "four sorted keys match linear search including both extreme misses",
        "use upper bound",
    )
    emit = Body(EM, "Switch")
    require(
        emit,
        "while (j > 0 && cases[j - 1][0] > key)",
        "j--",
        "cases[j - 1][0] == key) { continue }",
        "cases.add((key, i), at: j)",
        "Target(id, 0)",
        "Target(id, target)",
    )
    a, x = z.Ints("prior incoming")
    check(
        emit,
        "switch_insert_duplicate",
        [],
        z.If(a > x, 1, z.If(a == x, 0, 1)),
        bit(a != x),
        z.If(a >= x, 1, 0),
        "insertion suppresses an existing normalized key",
        "move equal keys past duplicate check",
    )
    link = Body(LK, "LinkSwitch")
    require(
        link,
        "Push8Bytes(definition.Get8Bytes(caseStart + caseIndex * 2))",
        "Get(defaultTargetIndex) + offset",
        "Get(defaultTargetIndex + 1 + targetIndex) + offset",
    )
    off = z.Int("offset")
    check(
        link,
        "switch_relocation",
        d + [i >= 0, i < n, off > 0],
        target + i + off,
        pc + off + length - n + i,
        target + i,
        "relocated target vector is at same relative offset",
        "omit link base",
    )


def prove(check):
    short(check)
    matches(check)
    switches(check)
    loops(check)
    exceptions(check)


def loops(check):
    br, cond = z.Bools("break cond")
    end, head, body, depth, target, n = z.Ints("end head body depth target_depth crossed")
    d = [depth >= target, target >= 0, n >= 0, n < 2**60]
    jump = Body(LO, "Visit", "AstJumpExpr")
    require(
        jump,
        "refLoop = expr.refLoop.getOrThrow()",
        "loopTargets.Get(refLoop)",
        "depth = loop.finallyDepth",
        "if (current == targetGroup) { break }",
        "emit.IsForIn(owner)",
        "level +=",
        "RouteControlExit(source, resume, depth)",
        "UpdateDelayExitSignal(level)",
        "CreateExit(None",
        "let target = if (expr.isBreak)",
        "RouteControlExit(source, resume, depth)",
        "CreateGoTo(target",
    )
    action = re.search(
        r"let target = if \(expr.isBreak\) \{ loop.(\w+) \} else \{ loop.(\w+) \}", jump
    ).groups()
    for name, sig, kind in [
        ("TranslateTrueBlock", "ArenaTranslateWhileExpr", "while"),
        ("Visit", "AstDoWhileExpr", "do_while"),
    ]:
        b = Body(CO, name, sig)
        a, c = re.search(r"ArenaLoopTarget\((.*?), (.*?), finallyContext.size", b).groups()
        block = {
            "impl.conditionBlock.getOrThrow()": head,
            "impl.endBlock.getOrThrow()": end,
            "conditionBlock": head,
            "endBlock": end,
        }
        targets = {"onContinue": block[a], "onBreak": block[c]}
        actual = z.If(br, targets[action[0]], targets[action[1]])
        check(
            b,
            kind + "_resolved_jump",
            [end != head],
            actual,
            z.If(z.Not(br), head, end),
            z.If(br, targets[action[1]], targets[action[0]]),
            "resolve referenced loop break to exit and continue to test",
            "swap registered loop targets",
        )
        if kind == "do_while":
            require(b, "CreateGoTo(conditionBlock, CurrentBlock())", "CreateGoTo(trueBlock, backupBlock)")
            rx = r"CreateBranch\(condition, (\w+), (\w+), newConditionBlock"
            nodes = {"trueBlock": body, "endBlock": end}
            check(
                b,
                "do_while_repeat",
                [],
                edge(b, rx, cond, nodes),
                z.If(z.Not(cond), end, body),
                edge(b, rx, cond, nodes, True),
                "post-test branch repeats only on truth",
                "invert post-test",
            )
    b = Body(CO, "Translate", "AstWhileExpr")
    tgt = dict((k, v) for v, k in re.findall(r"CreateGoto\(impl.(\w+).getOrThrow\(\), (\w+)\)", b))
    blocks = {"bodyBlock": body, "endBlock": end}
    yes, no = [blocks[tgt[k]] for k in ("topTrueBlock", "topFalseBlock")]
    check(
        b,
        "while_dangling_targets",
        [],
        z.If(cond, yes, no),
        z.If(z.Not(cond), end, body),
        z.If(cond, no, yes),
        "dangling condition exits enter body or loop end",
        "swap pending exits",
    )
    a, c, delta = map(
        int,
        re.search(
            r"var level = if \(expr.isBreak\) \{ (\d+)i64 \} else \{ (\d+)i64 \}.*?level \+= (\d+)", jump
        ).groups(),
    )
    signal = n * delta + z.If(br, a, c)
    check(
        jump,
        "forin_signal_parity",
        d,
        [signal / 2, signal % 2],
        [n, bit(br)],
        [(signal - n) / 2, (signal - n) % 2],
        "two levels per crossed for-in and one extra for break",
        "count one phase per enclosing loop",
    )
    dec = Body(LO, "DecreaseDelayExitSignal")
    require(dec, "ExprKind.SUB", "signalValue, one", "CreateStore(decreased, signal")
    decrement = int(grab(r"Int64Ty\(\), (\d+),", dec))
    gt = Body(LO, "DelayExitSignalGreaterThanZero")
    require(gt, "ExprKind.GT", "signalValue, zero")
    zero = int(grab(r"Int64Ty\(\), (\d+),", gt))
    condflow = Body(LO, "TranslateForInCondControlFlow")
    finish = Body(LO, "UpdateDelayExitSignalInForInEnd")
    for phase in [condflow, finish]:
        require(
            phase,
            "DelayExitSignalGreaterThanZero(), trueBlock, falseBlock",
            "currentBlock = trueBlock",
            "DecreaseDelayExitSignal()",
            "CreateExit(None",
            "currentBlock = falseBlock",
        )

    def consume(s):
        return z.If(s > zero, s - decrement, s)

    check(
        dec,
        "forin_unwind_step",
        d + [n > 0],
        consume(consume(signal)),
        (n - 1) * 2 + bit(br),
        consume(signal),
        "condition plus continuation consume one enclosing level",
        "skip end decrement",
    )
    require(condflow, "CreateBoolConstant(pool.GetBoolTy(), false", "CreateStore(constantFalse, condVar")
    check(
        condflow,
        "forin_break_continue",
        d + [n == 0],
        [signal > zero, consume(signal) > zero],
        [br, False],
        [signal >= zero, consume(signal) > zero],
        "break forces false condition, continue reaches ordinary condition",
        "treat zero as pending break",
    )
    b = Body(LO, "CalculateDelayExitLevelForReturn")
    require(
        b,
        "owner == ARENA_INVALID_ID || ArenaKind(emit.body, owner) == ExprKind.LAMBDA) { break }",
        "emit.IsForIn(owner)",
    )
    unit = int(grab(r"level \+= (\d+)", b))
    check(
        b,
        "forin_return_signal",
        d + [n > 0],
        consume(consume(n * unit)),
        2 * (n - 1),
        consume(n * unit),
        "return drains two phases per loop up to lambda boundary",
        "leave one phase pending",
    )
    for k, stmt in [
        ("Range", "TranslateASTNode(updateNode"),
        ("String", "CreateStore(plusOne"),
        ("Iter", "CreateStore(selector"),
        ("ClosedRange", "CreateStore(newValue"),
    ]:
        b = Body(LO, "TranslateForIn" + k + "Latch")
        require(b, "currentBlock = trueBlock", "CreateExit(None", "currentBlock = falseBlock", stmt)
        pred = signal > zero
        allowed = cond if k == "ClosedRange" else z.BoolVal(True)
        if k == "ClosedRange":
            require(b, "CreateBranch(condValue, updateBlock, exitBlock", "currentBlock = updateBlock", stmt)
        rx = r"DelayExitSignalGreaterThanZero\(\), (\w+), (\w+),"
        nodes = {"trueBlock": False, "falseBlock": allowed}
        check(
            b,
            "forin_latch_" + k.lower(),
            d,
            edge(b, rx, pred, nodes),
            z.And(n == 0, z.Not(br), allowed),
            edge(b, rx, pred, nodes, True),
            "skip " + k + " update on any delayed exit",
            "flip delay successors",
        )
    b = Body(LO, "TranslateForInBodyBlockGroup")
    require(b, "currentBlock = continueBlock", "CreateExit(None", "currentBlock = bodyBlock")
    nodes = {"bodyBlock": body, "continueBlock": head}
    rx = r"CreateBranch\(guardValue, (\w+), (\w+),"
    check(
        b,
        "forin_guard",
        [],
        edge(b, rx, cond, nodes),
        z.If(z.Not(cond), head, body),
        edge(b, rx, cond, nodes, True),
        "failed pattern guard exits body group",
        "send failed guard into body",
    )
    b = Body(LO, "PreparePrimitiveRange")
    require(
        b,
        "ExprKind.LE, boolTy, earlier, later",
        "ExprKind.NOTEQUAL, boolTy, earlier, later",
        "ExprKind.BITOR, boolTy, closed, distinct",
        "ExprKind.BITAND, boolTy, ordered, included",
        "CreateBranch(nonempty, run, done",
    )
    x, y = z.BitVecs("start stop", 64)
    closed, up = z.Bools("inclusive ascending")
    first, last = z.If(up, x, y), z.If(up, y, x)
    check(
        b,
        "range_nonempty",
        [],
        z.And(first <= last, z.Or(closed, first != last)),
        z.If(up, z.If(closed, x <= y, x < y), z.If(closed, x >= y, x > y)),
        first <= last,
        "direction and inclusive flag determine entry including singleton ranges",
        "ignore exclusive endpoint",
    )
    b = Body(LO, "RouteControlExit")
    require(
        b,
        "finallyContext.size > depth",
        "finallyContext[finallyContext.size - 1].exits.add((source, target, depth))",
        "CreateGoTo(target, source)",
    )
    guard = grab(r"if \((.*?)\)", b).replace("finallyContext.size", "current")
    check(
        b,
        "finally_route_depth",
        d,
        z.If(calc(guard, current=depth, depth=target), depth - 1, -1),
        z.If(depth == target, -1, depth - 1),
        z.If(calc(guard.replace(">", ">="), current=depth, depth=target), depth - 1, -1),
        "queue exactly at innermost crossed finally or go directly",
        "run a finally still in scope",
    )
    ret = Body("translate/TranslatorExpr", "Visit", "AstReturnExpr")
    require(
        ret,
        "StoreReturnExprValueIfNeeded",
        "RouteControlExit(CurrentBlock(), resume, 0)",
        "currentBlock = resume",
        "UpdateDelayExitSignalForReturnIfNeeded()",
        "CreateExit(None",
    )
    resumes = z.Bool("resumes")
    check(
        ret,
        "return_finally_signal",
        d,
        z.If(resumes, n * unit, 0),
        2 * n * bit(resumes),
        n * unit,
        "only resumed return installs its for-in signal",
        "set signal before finally",
    )


def exceptions(check):
    depth, outer, k = z.Ints("depth outer index")
    has, fin, above, term = z.Bools("handler finally outer_handler terminated")
    b = Body(EX, "CurrentTryCatchBlock")
    require(b, "if (tryCatchContext.isEmpty())", "return None")
    delta = int(grab(r"Context.size - (\d+)", b))
    check(
        b,
        "exception_nearest",
        [depth >= 0],
        z.If(depth == 0, -1, depth - delta),
        depth - 1,
        z.If(depth == 0, -1, depth - delta - 1),
        "top handler or absence without underflow",
        "skip innermost catch",
    )
    b = Body(EX, "Visit", "AstThrowExpr")
    require(
        b,
        "CurrentTryCatchBlock()",
        "CreateRaiseException(thrownValue, exceptionBlock, CurrentBlock())",
        "else",
        "CreateRaiseException(thrownValue, CurrentBlock())",
        "currentBlock = emit.CreateBlock",
    )
    arities = [len(x.split(",")) for x in re.findall(r"CreateRaiseException\((.*?)CurrentBlock\(\)\)", b)]
    check(
        b,
        "throw_successors",
        [],
        z.If(has, *arities),
        2 + bit(has),
        z.If(has, *arities[::-1]),
        "explicit raise encodes a local handler only when present",
        "swap raise forms",
    )
    b = Body(EX, "Visit", "AstTryExpr")
    require(
        b,
        "tryCatchContext.add(exceptionBlock)",
        "TranslateExprArg(tryAstBlock)",
        "CreateGoTo(endBlock, CurrentBlock())",
        "tryCatchContext.remove",
        "TranslateCatchBlocks(expr, resultLoc, endBlock)",
        "if (hasFinally)",
        "TranslateFinally(",
        "endBlock = continuation",
    )
    check(
        b,
        "try_protected_interval",
        [depth >= 0],
        [
            depth + b.count("tryCatchContext.add(") - delta,
            depth + b.count("tryCatchContext.add(") - b.count("tryCatchContext.remove("),
        ],
        [depth, depth],
        [depth, depth + 1],
        "install handler only during protected body",
        "keep same catch active for handlers",
    )
    b = Body(EX, "TranslateExceptionPattern")
    require(
        b,
        "for (typeNode in exceptPattern.types)",
        "CreateInstanceOf",
        "CreateBranch(cond, trueBlock, falseBlock",
        "currentBlock = falseBlock",
        "return (CurrentBlock(), trueBlock)",
    )
    x, y, w = z.Bools("type0 type1 type2")
    check(
        b,
        "catch_type_union",
        [],
        z.If(x, True, z.If(y, True, w)),
        z.Or(x, y, w),
        z.If(x, True, w),
        "three alternative types share success block, failure tries next",
        "skip second type",
    )
    b = Body(EX, "TranslateCatchBlocks")
    require(
        b,
        "rethrowBlock: Option<BlockId> = if (hasFinally)",
        "tryCatchContext.add(block)",
        "catchBlocks.size != expr.catchPatterns.size",
        "let (falseBlock, trueBlock)",
        "currentBlock = trueBlock",
        "TranslateMatchCaseBody",
        "currentBlock = falseBlock",
        "idx++",
        "rethrowBlock)",
        "CreateRaiseException(beginCatch, block2",
        "CurrentTryCatchBlock()",
        "CreateRaiseException(beginCatch, outerBlock",
        "CreateRaiseException(beginCatch, CurrentBlock())",
        "tryCatchContext.remove",
    )
    check(
        b,
        "catch_first_match",
        [],
        z.If(x, 0, z.If(y, 1, z.If(w, 2, -1))),
        bit(x) + 2 * bit(z.And(z.Not(x), y)) + 3 * bit(z.And(z.Not(z.Or(x, y)), w)) - 1,
        z.If(w, 2, z.If(y, 1, z.If(x, 0, -1))),
        "first applicable handler wins even for overlapping types",
        "reverse catch order",
    )
    check(
        b,
        "catch_rethrow",
        [],
        z.If(fin, 2, z.If(above, 1, 0)),
        z.If(fin, 2, bit(above)),
        z.If(above, 1, 0),
        "miss goes through finally then outer handler or propagates",
        "bypass local rethrow block",
    )
    check(
        b,
        "catch_context_balance",
        [depth >= 0],
        depth + bit(fin) * (b.count("tryCatchContext.add(") - b.count("tryCatchContext.remove(")),
        depth,
        depth + bit(fin),
        "temporary catch rethrow context popped on completion",
        "retain rethrow context",
    )
    b = Body(EX, "TranslateFinally")
    require(
        b,
        "finallyContext.remove",
        "CreateGetException",
        "BEGIN_CATCH",
        "finallyContext.add(rethrowContext)",
        "EmitFinallyBody(finallyBlock, exceptionBlock)",
        "finallyContext.remove",
        "TerminatorOf(exceptionalEnd).isNone()",
        "CreateGoTo(rethrow, exceptionalEnd)",
        "CreateRaiseException(caught, handler, rethrow)",
        "CreateRaiseException(caught, rethrow)",
        "for ((source, target, depth) in exits)",
        "EmitFinallyBody(finallyBlock, source)",
        "RouteControlExit(end, target, depth)",
        "CreateGoTo(continuation, EmitFinallyBody(finallyBlock, normalBlock))",
    )
    d = [depth > outer, outer >= 0]
    after = depth + b.count("finallyContext.add(") - b.count("finallyContext.remove(")
    check(
        b,
        "finally_exit_rank",
        d,
        [after - outer, after > outer],
        [depth - outer - 1, depth - outer > 1],
        [depth - outer, depth > outer],
        "one fewer pending finally on each queued abrupt exit",
        "route before popping current finally",
    )
    copies = re.findall(r"EmitFinallyBody\(finallyBlock, (\w+)\)", b)
    check(
        b,
        "finally_copy_count",
        [k >= 0],
        copies.count("normalBlock") + copies.count("exceptionBlock") + k * copies.count("source"),
        k + 2,
        k + 1,
        "one copy per abrupt exit plus normal and exceptional ingress",
        "omit normal copy",
    )
    check(
        b,
        "finally_exception_resume",
        [],
        z.If(term, -1, z.If(above, 1, 0)),
        z.If(term, -1, bit(above)),
        z.If(above, 1, 0),
        "only unterminated exceptional end adds fallthrough to rethrow",
        "append unconditional rethrow",
    )
    b = Body(EX, "EmitFinallyBody")
    require(
        b,
        "let before = emit.body.ReadGroup(group).blockLen",
        "for (i in before..blocks.len)",
        "CreateGoTo(fork.GetBlockByAST(finallyBlock), source)",
        "return fork.CurrentBlock()",
    )
    check(
        b,
        "finally_fork_bounds",
        [depth >= 0, k >= 0, outer >= depth, k < outer],
        z.And(k >= depth, k < outer),
        k - depth >= 0,
        k > depth,
        "mark only blocks introduced by the fork",
        "miss first fork block",
    )
