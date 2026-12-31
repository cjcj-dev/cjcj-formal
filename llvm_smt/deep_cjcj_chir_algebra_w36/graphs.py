"""Small-model CFG verification. All edges, including self edges, are symbolic."""

from itertools import product

import z3 as z

from core import CONST, DOM, SMALL, body, check, cj, relation

N = 4
nodes = range(N)


def edges(key):
    return [[z.Bool(f"{key}_{i}_{j}") for j in nodes] for i in nodes]


def paths(e, root=0, avoid=-1):
    # Floyd-Warshall with the avoided vertex and all its incident edges removed.
    reach = [[z.And(i != avoid, j != avoid, z.Or(i == j, e[i][j])) for j in nodes] for i in nodes]
    for k in nodes:
        reach = [[z.Or(reach[i][j], z.And(reach[i][k], reach[k][j])) for j in nodes] for i in nodes]
    return reach[root]


def pick(xs, i):
    result = xs[0]
    for j in range(1, len(xs)):
        result = z.If(i == j, xs[j], result)
    return result


def meet_laws():
    src = body(DOM, "ArenaDominators.Meet")
    src.need("while (a != b)", "a = parents[Int64(a)]", "b = parents[Int64(b)]", "return a")
    op1, op2 = src.read(r"while \(a ([<>]+) b\).*?while \(b ([<>]+) a\)")
    # Two possible upward steps per round. Interleaving the two descents leaves the LCA unchanged.
    size = 6
    parent = [z.BitVecVal(0, 4)] + [z.BitVec("parent" + str(i), 4) for i in range(1, size)]
    x, y = z.BitVecs("left right", 4)
    valid = z.And(z.ULT(x, size), z.ULT(y, size), *[z.ULT(parent[i], i) for i in range(1, size)])
    a, b = x, y
    for _ in range(2 * size):
        a = z.If(relation(op1, a, b), pick(parent, a), a)
        b = z.If(relation(op2, b, a), pick(parent, b), b)

    def ancestors(node):
        seen = [node]
        for _ in range(size - 1):
            seen.append(pick(parent, seen[-1]))
        return [z.Or(*[v == i for v in seen]) for i in range(size)]

    left, right = ancestors(x), ancestors(y)
    common = [z.And(l, r) for l, r in zip(left, right)]

    def correct(v):
        return z.And(pick(common, v), *[z.Implies(flag, z.UGE(v, i)) for i, flag in enumerate(common)])

    yield check(
        src,
        "dom_meet_lca",
        "parent walks find deepest common rank",
        "return original left",
        valid,
        z.And(a == b, correct(a)),
        correct(x),
    )
    yield check(
        src,
        "dom_meet_self",
        "equal inputs retain rank",
        "return parent",
        z.And(valid, x == y),
        a == x,
        pick(parent, a) == x,
    )


def solve(e, first_only=False):
    # Represent a current parent by its ancestor set. A meet is the intersection
    # of those sets. The separate Meet proof checks the parent-climbing primitive.
    src = body(DOM, "ArenaDominators.Solve")
    src.need(
        "if (IsEntry(order.BlockAt(r))) { parents[r] = UInt32(r) }",
        "if (IsEntry(block)) { continue }",
        "if (pred == ARENA_INVALID_ID || parents[Int64(pred)] == ARENA_INVALID_ID) { continue }",
        "next = if (next == ARENA_INVALID_ID) { pred } else { Meet(next, pred) }",
        "parents[r] = next changed = true",
    )
    sets = [z.BitVecVal(1, N)] + [z.BitVecVal(0, N)] * (N - 1)
    for _ in range(N):
        for r in range(1, N):
            acc = z.BitVecVal(0, N)
            for pred in nodes:
                candidate = sets[pred]
                meet = acc if first_only else acc & candidate
                acc = z.If(z.And(e[pred][r], candidate != 0), z.If(acc == 0, candidate, meet), acc)
            sets[r] = z.simplify(acc | (1 << r))
    # Parent is the largest strictly earlier rank in this chain.
    parent = [z.BitVecVal(0, 4)]
    for r in range(1, N):
        p = parent[0]
        for i in range(1, r):
            p = z.If((sets[r] & (1 << i)) != 0, z.BitVecVal(i, 4), p)
        parent.append(p)
    return sets, parent


def intervals(parent, offset=None):
    src = body(DOM, "ArenaDominators.Number")
    init = body(DOM, "ArenaDominators.init")
    initial = int(init.read(r"sizes = Array<Int64>\(count, repeat: (\d+)\)"))
    step = int(src.read(r"next\[r\] = enter\[r\] \+ (\d+)"))
    src.need(
        "let r = count - 1 - i",
        "if (parent != r) { sizes[parent] += sizes[r] }",
        "enter[r] = next[parent] next[parent] += sizes[r]",
    )
    # Four ranks fit without modular wrap in four bits, also for one-past ends.
    sizes = [z.BitVecVal(initial, 4)] * N
    for r in reversed(range(1, N)):
        for j in range(r):
            sizes[j] = z.If(parent[r] == j, sizes[j] + sizes[r], sizes[j])
    start = [z.BitVecVal(0, 4)]
    nxt = []
    for r in nodes:
        if r:
            start.append(pick(nxt, parent[r]))
            nxt = [z.If(parent[r] == j, v + sizes[r], v) for j, v in enumerate(nxt)]
        nxt.append(start[r] + (step if offset is None else offset))
    return start, sizes


def dominance(bounds, change=None):
    src = body(DOM, "ArenaDominators.Dominates")
    expr = src.read(r"return (start .*?)$").replace("sizes[Int64(a)]", "size")
    if change:
        expr = expr.replace(*change)
    start, sizes = bounds
    return [
        [cj(expr, {"start": start[i], "at": start[j], "size": sizes[i]}) for j in nodes] for i in nodes
    ]


def edge_rule(count, other_bad, entry, flags, change=False):
    src = body(DOM, "ArenaDominators.EdgeDominates")
    src.need(
        "if (IsEntry(to) || body.ReadBlock(to).flags != 0) { return false }",
        "if (pred == from) { edges++ } else if (!Dominates(to, pred)) { return false }",
    )
    expr = src.read(r"return (edges .*?)$")
    return z.And(
        z.Not(entry),
        flags == 0,
        z.Not(other_bad),
        cj(expr.replace("==", ">=") if change else expr, {"edges": count}),
    )


def tree(reverse):
    prefix = "postdom" if reverse else "dom"
    original = edges(prefix)
    # Ranks 0..3 in the traversal direction. Rank zero is original exit 3 for the dual.
    e = [[original[N - 1 - j][N - 1 - i] for j in nodes] for i in nodes] if reverse else original
    valid = z.And(*[z.Or(*[e[i][j] for i in range(j)]) for j in range(1, N)])
    if reverse:
        valid = z.And(valid, *[z.Not(v) for v in original[-1]])
    sets, parent = solve(e)
    alt, _ = solve(e, True)
    oracle = [[z.Not(v) for v in paths(e, avoid=i)] for i in nodes]

    def matches(m):
        return z.And(*[m[i][j] == oracle[i][j] for i, j in product(nodes, repeat=2)])

    def to_matrix(bits):
        return [[(bits[j] & (1 << i)) != 0 for j in nodes] for i in nodes]

    yield check(
        body(DOM, "ArenaDominators.Solve"),
        prefix + "_paths",
        "all pairs agree with vertex deletion",
        "ignore additional predecessors",
        valid,
        matches(to_matrix(sets)),
        matches(to_matrix(alt)),
    )
    bounds = intervals(parent)
    d = dominance(bounds)
    overlap = dominance(intervals(parent, 0))
    yield check(
        body(DOM, "ArenaDominators.Number"),
        prefix + "_preorder",
        "numbering agrees with every path",
        "start first child at parent",
        valid,
        matches(d),
        matches(overlap),
    )
    src = body(DOM, "ArenaDominators.Dominates")
    strict = dominance(bounds, ("<=", "<"))
    over = dominance(bounds, ("at <", "at <="))

    def reflexive(m):
        return z.And(*[m[i][i] for i in nodes])

    def antisym(m):
        return z.And(*[z.Not(z.And(m[i][j], m[j][i])) for i in nodes for j in range(i)])

    def transitive(m):
        return z.And(
            *[z.Implies(z.And(m[i][j], m[j][k]), m[i][k]) for i, j, k in product(nodes, repeat=3)]
        )

    def root(m):
        return z.And(*m[0][1:])

    for key, law, bad, edit in (
        ("reflexive", reflexive, strict, "strict lower bound"),
        ("antisymmetric", antisym, overlap, "omit child preorder offset"),
        ("transitive", transitive, over, "inclusive upper bound"),
        (
            "exit" if reverse else "entry",
            root,
            dominance(bounds, ("start + size", "start + 1")),
            "force size one",
        ),
    ):
        yield check(src, prefix + "_" + key, key + " on reachable ranks", edit, valid, law(d), law(bad))
    loop = z.And(valid, e[1][2], e[2][1], z.Not(e[0][2]), z.Not(e[3][2]))
    yield check(
        src,
        prefix + "_loop",
        "single-entry cycle header dominates latch in traversal direction",
        "exclude last descendant",
        loop,
        d[1][2],
        dominance(bounds, ("start + size", "start + size - 1"))[1][2],
    )
    if not reverse:
        count = z.BitVec("copies", 3)
        flags = z.BitVec("flags", 8)
        bad = z.Or(*[z.And(e[i][2], z.Not(d[2][i])) for i in (0, 2, 3)])
        allowed = edge_rule(count, bad, False, flags)
        spec = z.And(count == 1, flags == 0, z.Not(e[0][2]), z.Implies(e[3][2], oracle[2][3]))
        yield check(
            body(DOM, "ArenaDominators.EdgeDominates"),
            "dom_unique_edge",
            "only one forward edge and dominated alternatives",
            "accept parallel edges",
            z.And(valid, e[1][2] == (count != 0)),
            z.Implies(allowed, spec),
            z.Implies(edge_rule(count, bad, False, flags, True), spec),
        )


def sweep():
    src = body(SMALL, "ArenaDeadRegion.Sweep")
    src.need(
        "MarkGroup(body.RootGroup(), preserveUnreachable)",
        "while (next < work.size)",
        "for (i in body.FirstSuccessor(term)..body.OperandCount(term)) { MarkBlock(ArenaTarget(body, term, i)) }",
        "if (!blocks[Int64(id)] && body.ReadBlock(id).group != ARENA_INVALID_ID) { body.RemoveBlock(id)",
    )
    body(SMALL, "ArenaDeadRegion.MarkGroup").need("MarkBlock(group.entry)")
    mark = body(SMALL, "ArenaDeadRegion.MarkBlock")
    mark.need("if (!blocks[Int64(id)]) { blocks[Int64(id)] = true work.add(id) }")
    e = edges("cfg")
    oracle = paths(e)

    def close(skip):
        # Synchronous frontier expansion is equivalent to the duplicate-free work queue.
        marked = [z.BoolVal(i == 0) for i in nodes]
        for _ in range(N - 1):
            marked = [
                z.Or(marked[j], *[z.And(marked[i], e[i][j]) for i in nodes if i != skip]) for j in nodes
            ]
        return marked

    good, bad = close(-1), close(1)

    def stable(m):
        return z.And(*[z.Implies(z.And(m[i], e[i][j]), m[j]) for i, j in product(nodes, repeat=2)])

    def preserved(m):
        after = paths([[z.And(e[i][j], m[i], m[j]) for j in nodes] for i in nodes])
        return z.And(*[a == b for a, b in zip(oracle, after)])

    for key, law in (
        ("closure", stable),
        ("preservation", preserved),
        ("exact", lambda m: z.And(*[a == b for a, b in zip(m, oracle)])),
    ):
        yield check(
            src,
            "dead_block_" + key,
            key + " for single-group sweep",
            "skip successor scan of block 1",
            True,
            law(good),
            law(bad),
        )
    cycle = z.And(e[2][3], e[3][2], *[z.Not(e[i][j]) for i in (0, 1) for j in (2, 3)])
    yield check(
        src,
        "dead_block_cycle",
        "disconnected SCC erased when CanErase succeeds",
        "retain every node with a predecessor",
        cycle,
        z.Not(z.Or(good[2], good[3])),
        z.Not(e[2][3]),
    )
    cond = z.Bool("cond")
    yes, no = z.BitVecs("yes no", 32)
    branch = body(CONST, "ArenaConstAnalysis.BranchOperand")
    guard, t, f = branch.read(r"return if \((condition.value .*?)\) \{ (\d+)u32 \} else \{ (\d+)u32")
    pred = cj(guard, {"condition.value": z.If(cond, 1, 0)})
    val = {1: yes, 2: no}
    target = z.If(cond, yes, no)
    yield check(
        branch,
        "dead_branch_choice",
        "selected edge preserves destination",
        "exchange edges",
        True,
        z.If(pred, val[int(t)], val[int(f)]) == target,
        z.If(pred, val[int(f)], val[int(t)]) == target,
    )
    uniform = body(SMALL, "ArenaSmallOpts.ConstantSuccessor")
    uniform.need(
        "if (body.Operand(expr, i) != first) { uniform = false; break }", "if (uniform) { return first }"
    )
    yield check(
        uniform,
        "dead_branch_uniform",
        "equal successors permit unconditional transfer",
        "omit equality test",
        True,
        z.Implies(no == yes, target == yes),
        target == yes,
    )


def cases():
    guard = body(DOM, "ArenaDominators.Dominates")
    expr = guard.read(r"if \((a == ARENA_INVALID_ID .*?)\) \{ return false")
    a, b = z.BitVecs("above below", 32)
    env = {"a": a, "b": b, "ARENA_INVALID_ID": 0xFFFFFFFF}
    early = cj(expr, env)
    wrong = cj(expr.replace("||", "&&"), env)
    yield check(
        guard,
        "dom_dead_rank",
        "reject either absent rank before interval indexing",
        "require both ranks absent",
        z.Or(a == -1, b == -1),
        early,
        wrong,
    )
    yield from meet_laws()
    yield from tree(False)
    yield from tree(True)
    yield from sweep()
    yield from bypass()


def bypass():
    """VisitInitPaths considers infinite bypasses as well as paths to a real exit."""
    src = body("opt/ArenaConstEval", "ArenaConstEval.VisitInitPaths")
    src.need(
        "if (block == avoid) { continue }",
        "finished[block] = false pending.add((block, true))",
        "if (leaving) { finished[block] = true",
        "for (succ in successors) { pending.add((succ, false)) }",
    )
    cycle_rule = src.read(r"if \((!done .*?)\) \{ return true")
    exit_rule = src.read(r"if \((successors.isEmpty\(\) .*?)\) \{ return true")
    e = edges("bypass")
    avoid = 2

    def walk(i, active, skip):
        if i == avoid:
            return z.BoolVal(False)
        ctx = {
            "avoid": avoid,
            "ARENA_INVALID_ID": -1,
            "done": False,
            "successors.isEmpty()": z.Not(z.Or(*e[i])),
        }
        if i in active:
            return z.And(skip != "cycle", cj(cycle_rule, ctx))
        # Re-exploring a finished subtree cannot change existential path results.
        return z.Or(
            z.And(skip != "exit", cj(exit_rule, ctx)),
            *[z.And(e[i][j], walk(j, active | {i}, skip)) for j in nodes],
        )

    reach = [paths(e, root=i, avoid=avoid) for i in nodes]
    exit_path = z.Or(*[z.And(reach[0][i], z.Not(z.Or(*e[i]))) for i in nodes])
    cycle = z.Or(*[z.And(reach[0][i], e[i][j], reach[j][i]) for i, j in product(nodes, repeat=2)])
    answer = walk(0, set(), None)
    for key, expected, other in (("exit", exit_path, cycle), ("cycle", cycle, exit_path)):
        yield check(
            src,
            "postdom_bypass_" + key,
            "avoidance DFS recognizes " + key + " bypass",
            "ignore " + key + " return",
            z.Not(other),
            answer == expected,
            walk(0, set(), key) == expected,
        )
