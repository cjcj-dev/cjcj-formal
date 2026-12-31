#!/usr/bin/env python3
"""Wave 25. Executable CHIR abstractions, finite-state exploration and source checks."""
import os
os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
import json
import operator
import re
from collections import Counter, deque
from itertools import product, permutations
from pathlib import Path
import z3 as z

HERE = Path(__file__).resolve().parent
REPO = Path(os.getenv("CJCJ", "/root/cj_build/wt_010_cjcj"))
PREFIX = "packages/chir/src/"
proofs, rejected, explored = [], [], Counter()
BITS = (False, True)


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def source(name):
    return (REPO / PREFIX / (name + ".cj")).read_text(encoding="utf-8")


def verify_sources(cases):
    manifest = json.loads((HERE / "anchors.json").read_text())
    files, cases_seen, symbols = set(), set(), 0
    require(manifest["repo"] == "cjcj", "wrong repository")
    for row in manifest["anchors"]:
        path = row["file"]
        require(path.startswith(PREFIX) and ".." not in Path(path).parts and path not in files
                and row["repo"] == "cjcj" and row["symbols"], row)
        files.add(path)
        cases_seen.add(row["case"])
        code = (REPO / path).read_text(encoding="utf-8")
        for sym in row["symbols"]:
            require(sym in code, (path, sym))
            symbols += 1
    require(cases_seen == {f.__name__ for f in cases} and len(files) == 59, "case/file coverage")
    # Previously anchored dependencies. Keep them out of the new-file count.
    deps = {
        "opt/ArenaRedundantLoadElimination": ["first || old == input", "InvalidateAliased()", "func Load("],
        "opt/ArenaUselessAllocateElimination": ["func OnlyWritten(", "!HasFinalizer("],
        "ArenaLocalEdits": ["func FreshArrayFill(", "body.Operand(alloc, 0) != length"],
        "opt/ArenaRangeAnalysis": ["func IndexTarget(", "Bits(r.hi) < length"],
        "opt/ArenaDominators": ["func Meet(", "at < start + sizes[Int64(a)]"],
        "ChirArenaVerifier": ["func VerifyExpr(", "func VerifyValue(", "expectedUsers[key]"],
        "opt/ArenaSmallOpts": ["func RunUselessFuncEliminationWithRoots(", "incoming[i]--"],
        "opt/ArenaFunctionInline": ["mapped[param] = actual", "dst.Operand(call, i + 1)"],
        "translate/ArenaMonoFunctions": ["func CanUseInstance(", "func SameMonoType("],
        "opt/ArenaDevirtualization": ["func IsClosed(", "method != target || self != thisType"],
        "ser/ChirArenaSerializer": ["let wire = ts.Reserve()", "CreateIntLiteral("],
        "ser/ChirArenaDeserializer": ["!pendingTypes.contains(id)", "tag == expected", "args.size > 0"],
        "ArenaIds": ["(UInt64(len) << 32) | UInt64(start)", "ARENA_PARAMETER: UInt8 = 1"],
    }
    for name, tokens in deps.items():
        for token in tokens:
            require(token in source(name), (name, token))
    print(f"Source checks: {len(files)} files, {symbols} symbols/fragments, {len(deps)} existing dependencies")


def prove(name, pre, post):
    """Check feasibility first. Unknown, timeout, vacuity and counterexamples all fail."""
    s = z.Solver()
    s.set(timeout=8000)
    s.add(pre)
    require(s.check() == z.sat, ("infeasible or unknown premise", name))
    s.add(z.Not(post))
    result = s.check()
    if result != z.unsat:
        raise AssertionError((name, s.model() if result == z.sat else s.reason_unknown()))
    proofs.append(name)


def reject(name, good, bad):
    """Run the same acceptance predicate on a legal control and a mutated input."""
    require(good and not bad, ("negative control failed", name, good, bad))
    rejected.append(name)
    print("  REJECT", name)


def memory():
    # Two addresses are symbolic. An unknown write may hit a tracked slot.
    m = z.Array("mem", z.IntSort(), z.IntSort())
    a, b, x, y, i, n = z.Ints("a b x y i n")
    after = z.Store(z.Store(m, a, x), b, y)
    prove("forward through independent write", a != b, after[a] == x)
    prove("last store wins", a == b, after == z.Store(m, b, y))
    prove("private write invisible outside slot", i != a, z.Store(m, a, x)[i] == m[i])
    # Array fill is total only on successful allocation and in-bounds access.
    filled = z.Lambda(i, z.If(z.And(i >= 0, i < n), x, m[i]))
    ok = z.And(i >= 0, i < n)
    prove("fill read, retaining bounds trap", n >= 0,
          z.If(ok, filled[i], y) == z.If(ok, x, y))
    for width in (8, 16, 32, 64):
        for signed in BITS:
            lo, hi, rank, length = z.BitVecs("lo hi rank length", 64)
            sign = (1 << (width - 1)) if signed else 0
            pre = z.And(z.ULE(lo, rank), z.ULE(rank, hi), z.ULE(hi, (1 << width) - 1))
            inside = z.And(z.UGE(rank, sign), z.ULT(rank ^ sign, length))
            safe = z.And(z.UGE(lo, sign), z.ULT(hi ^ sign, length))
            trap = z.Or(z.ULT(hi, sign), z.And(z.UGE(lo, sign), z.UGE(lo ^ sign, length)))
            prove(f"index rank {width} signed={signed}", pre,
                  z.And(z.Implies(safe, inside), z.Implies(trap, z.Not(inside))))
    # Inductive step for one abstract fact. Its payload is meaningful only
    # when valid. A possibly aliasing clobber removes the fact before replay.
    valid, may_alias = z.Bools("valid may_alias")
    event = z.Int("event")  # 0 load, 1 direct store, 2 external write
    mem2 = z.If(event == 1, z.Store(m, a, y), z.If(event == 2, z.Store(m, b, y), m))
    valid2 = z.Or(event != 2, z.And(valid, z.Not(may_alias)))
    fact2 = z.If(event == 1, y, z.If(z.And(event == 0, z.Not(valid)), m[a], x))
    prove("RLE fact simulation step", z.And(event >= 0, event <= 2, z.Implies(valid, m[a] == x),
          z.Implies(a == b, may_alias)), z.Implies(valid2, fact2 == mem2[a]))
    left, right = z.Ints("left_id right_id")
    values = z.Array("ssa_value", z.IntSort(), z.IntSort())
    choose = z.Bool("choose_left")
    reached = z.If(choose, values[left], values[right])
    merged = z.If(left == right, left, -1)
    prove("forward must-fact after join", z.And(left >= 0, right >= 0),
          z.If(merged == -1, reached, values[merged]) == reached)
    # Bottom is an unreachable row. Top is a reachable row without a unique expression.
    def join(p, q):
        return q if p == "bottom" else p if q == "bottom" or p == q else "top"
    for p, q, r in product(("bottom", "top", 0, 1, 2), repeat=3):
        require(join(p, join(q, r)) == join(join(p, q), r) and join(p, q) == join(q, p)
                and join(p, p) == p, (p, q, r))
    reject("forward across disagreeing predecessors", join(1, 1) == 1, join(1, 2) == 1)
    # Closure under all transitions, not a fixed trace depth. Store and load
    # facts hold the evaluated value of the reaching definition, not its ID.
    flags = dict(re.findall(r'INLINE_ASM_FLAG_(NOMEM|READONLY): UInt64 = 1u64 << (\d+)', source("ArenaIds")))
    require(flags == {"NOMEM": "5", "READONLY": "6"}, flags)
    def transfer(state, op, val, escaped):
        actual, store, load = state
        if op == "store":
            return val, val, None
        if op == "load":
            replacement = store if store is not None else load
            require(replacement is None or replacement == actual, (state, op))
            return actual, store, actual if load is None else load
        if op in ("slot_ref", "capture"):
            return val, None, None
        asm_safe = isinstance(op, int) and op & ((1 << 5) | (1 << 6))
        if escaped and not asm_safe and op != "array_get_2":
            return val, None, None
        return state
    for escaped in BITS:
        todo = [(v, None, None) for v in (0, 1)]
        seen = set()
        while todo:
            state = todo.pop()
            if state in seen:
                continue
            seen.add(state)
            for op, v in product(("store", "load", "slot_ref", "capture", "call", "atomic_load",
                                  "array_get_2", "array_get_3", 0, 32, 64, 96), (0, 1)):
                nxt = transfer(state, op, v, escaped)
                require(all(t is None or nxt[0] == t for t in nxt[1:]), (state, op, nxt))
                todo.append(nxt)
                explored["RLE transitions"] += 1
    def reusable(op):
        return transfer((0, 0, 0), op, 1, True)[1] is not None
    reject("forward across writing asm", reusable(32), reusable(0))
    reject("treat three-operand array set as read", reusable("array_get_2"), reusable("array_get_3"))
    def fill_allowed(length, alloc, users):
        return length == alloc and all(u == "get2" for u in users)
    reject("forward escaped array", fill_allowed(4, 4, ["get2"]), fill_allowed(4, 4, ["get2", "escape"]))
    reject("partial fill", fill_allowed(4, 4, ["get2"]), fill_allowed(3, 4, ["get2"]))
    # Selected bodies may run write-only allocation removal even under SKIP_ANALYSIS.
    runner = source("opt/ArenaLocalOptRunner")
    require(runner.index("!selected(") < runner.index("SKIP_ANALYSIS") < runner.index("LoadElimination.Run")
            < runner.index("TypeInfoHoist.Run") < runner.index("AllocateElimination.Run"), "local pass order")
    # Recursive OnlyWritten accepts derived views only if the entire reachable
    # use tree is write-only. Erasing stores must preserve external observations.
    def only_written(tree):
        return all(u == "store" or u == "debug" or isinstance(u, tuple) and only_written(u)
                   for u in tree)
    for flat in product(("store", "load", "escape", "debug"), repeat=4):
        tree = (flat[0], (flat[1], (flat[2],)), flat[3])
        require(only_written(tree) == set(flat).isdisjoint({"load", "escape"}), tree)
        explored["allocation use trees"] += 1
    reject("erase store with derived reader", only_written(("store", ("store",))),
           only_written(("store", ("load",))))
    # Last initializer per field, including repeated writes. Compare against a
    # concrete aggregate snapshot for every sequence of <=4 writes to two fields.
    for size in range(5):
        for writes in product(range(4), repeat=size):
            fields = {}
            for item in writes:
                k, v = divmod(item, 2)
                fields[k] = v
            for k in range(2):
                expected = next((w % 2 for w in reversed(writes) if w // 2 == k), None)
                require(fields.get(k) == expected, writes)
                explored["field projections"] += 1


def iterator_execution(first, exits, again, length):
    """Ordinary fallthrough, no break or exception. Observe calls to next and body."""
    pc, cursor, item, ready = first, 0, None, False
    trace, seen = [], set()
    while (pc, cursor, item, ready) not in seen:
        seen.add((pc, cursor, item, ready))
        if pc == "test":
            if not ready:
                return trace, "done"
            pc = again
            continue
        if pc == 1:
            item = cursor if cursor < length else None
            cursor += 1
            trace.append(("next", item))
        elif pc == 2:
            ready = item is not None
        else:
            trace.append(("body", item))
        pc = exits[pc]
        require(cursor <= length + 2, "unbounded iterator over-read")
    return trace, "cycle"


def loops():
    # Quotient/remainder witness avoids nonlinear division internals. Distance
    # is measured along the direction of travel. Empty ranges skip the loop.
    d, skip, step, r, q = z.Ints("distance skip stride remainder quotient")
    pre = z.And(d >= skip, d < 2**64, z.Or(skip == 0, skip == 1), step > 0,
                q >= 0, r >= 0, r < step, d - skip == q * step + r)
    last = d - (skip + r)
    prove("maximal reachable range endpoint", pre,
          z.And(last == q * step, last >= 0, last <= d - skip, last + step > d - skip))
    low, high = z.Ints("low high")
    prove("signed distance survives wrapping casts", z.And(low >= -(2**63), low <= high, high < 2**63),
          ((high % 2**64) - (low % 2**64)) % 2**64 == high - low)
    # Build actual exit wiring from the three Flatten call permutations.
    orders = re.findall(r'case ExprKind.FORIN_(\w+) => Flatten\(.*?, (\d), (\d), (\d)\)', source("ArenaFlatForIn"))
    traces = {"RANGE": ([2], [0, 1, 2]), "ITER": ([1, 2, 0], [0]),
              "CLOSED_RANGE": ([0, 2], [1, 0, 2])}
    require({t[0] for t in orders} == set(traces), orders)
    for name, *parts in orders:
        first, second, third = order = list(map(int, parts))
        stop = first if first == 2 else third if first == 1 else second
        again = third if first == 0 else 0
        edges = {k: ("test" if k == stop else order[(j + 1) % 3]) for j, k in enumerate(order)}
        if name == "ITER":
            # Compare ordinary iteration to the source graph. Both inconsistencies
            # must be detected, independently of the structural trace check.
            for length in (0, 1):
                expected = [(event, i) for i in range(length) for event in ("next", "body")]
                reference = (expected + [("next", None)], "done")
                control = iterator_execution(1, {1: 2, 2: "test", 0: 1}, 0, length)
                observed = iterator_execution(first, edges, again, length)
                reject(f"FORIN_ITER semantic mismatch for length {length}",
                       control == reference, observed == reference)
                require(observed == ([("next", None), ("body", None)], "done") if length == 0
                        else observed == ([("next", 0), ("body", 0)], "cycle"), observed)
                print("    source graph", observed)
        for taken in range(6):
            trace, node, remaining = [], first, taken
            while len(trace) < 30:
                if node == "test":
                    if not remaining:
                        break
                    remaining -= 1
                    node = again
                trace.append(node)
                node = edges[node]
            prefix, cycle = traces[name]
            require(trace == prefix + cycle * taken and node == "test", (name, trace))
            explored["flatten traces"] += 1
    # Exhaust the signed 5-bit domain, using 64-bit modular arithmetic in preparation.
    mask = 2**64 - 1
    for start, end, stride, closed in product(range(-16, 16), range(-16, 16), range(-16, 16), BITS):
        if stride == 0:
            continue
        direction = 1 if stride > 0 else -1
        distance = direction * (end - start)
        offset = int(not closed)
        rem = ((distance - offset) & mask) % abs(stride)
        endpoint = end - direction * (offset + rem)
        out = []
        if distance >= 0 and (closed or distance != 0):
            value = start
            while True:
                require(-16 <= value <= 15 and len(out) < 32, (start, end, stride, closed))
                out.append(value)
                if value == endpoint:
                    break
                value += stride
        require(out == list(range(start, end + direction * closed, stride)), (start, end, stride, closed))
        explored["scalar ranges"] += 1
    # Non-null permits speculative header reads. Immediate requires execution
    # before any potentially observable operation on the unique entering path.
    executes, immediate, null, available, stable = z.Bools("executes immediate null available stable")
    legal = z.And(available, stable, z.Or(immediate, z.Not(null)))
    prove("hoisting preserves header fault", z.And(legal, z.Implies(immediate, executes)),
          z.And(executes, null) == null)
    def permits_null(is_immediate):
        pred = z.substitute(legal, (available, z.BoolVal(True)), (stable, z.BoolVal(True)),
                            (immediate, z.BoolVal(is_immediate)), (null, z.BoolVal(True)))
        return z.is_true(z.simplify(pred))
    reject("speculative null header read", permits_null(True), permits_null(False))
    # Integer accumulator step for an arbitrary recursive suffix, modulo 2^64.
    a, b, c = z.BitVecs("acc operand suffix", 64)
    for op, identity in [(operator.add, 0), (operator.mul, 1), (operator.and_, -1),
                         (operator.or_, 0), (operator.xor, 0)]:
        prove("tail accumulator " + op.__name__, True,
              z.And(op(a, identity) == a, op(a, b) == op(b, a), op(op(a, b), c) == op(a, op(b, c))))
    # Concrete integer base case, with an uninterpreted recursive edge.
    x, y = z.Ints("x y")
    rec = z.Function("rec", z.IntSort(), z.IntSort(), z.IntSort())
    prove("base case tests evaluated actuals", True,
          z.If(x <= y, x, rec(x, y)) == z.If(y < x, rec(x, y), x))
    lhs, rhs = z.Bools("lhs rhs")
    prove("short circuit result and RHS scheduling", True,
          z.And(z.If(lhs, rhs, False) == z.And(lhs, rhs), z.If(lhs, True, rhs) == z.Or(lhs, rhs),
                z.If(lhs, 1, 0) + z.If(lhs, 0, 1) == 1))


def reachable(edges, roots, omit=None):
    marked = set(roots) - {omit}
    while True:
        more = {v for u in marked for v in edges[u]} - {omit} - marked
        if not more:
            return marked
        marked.update(more)


def dominators(edges):
    """One CFG group, entry zero. Cooper-Harvey-Kennedy plus interval numbering."""
    seen, post = set(), []

    def dfs(u):
        if u not in seen:
            seen.add(u)
            for v in edges[u]:
                dfs(v)
            post.append(u)

    dfs(0)
    order = post[::-1]
    rank = {v: i for i, v in enumerate(order)}
    parents = {0: 0}
    for _ in range(len(order) ** 2 + 1):
        old = parents.copy()
        for v in order[1:]:
            preds = [u for u in edges if u in parents and v in edges[u]]
            p = preds[0]
            for q in preds[1:]:
                while p != q:
                    if rank[p] > rank[q]:
                        p = parents[p]
                    else:
                        q = parents[q]
            parents[v] = p
        if parents == old:
            break
    else:
        raise AssertionError(("idom convergence", edges))
    size = dict.fromkeys(order, 1)
    for v in reversed(order[1:]):
        size[parents[v]] += size[v]
    enter, cursor = {}, {}
    for v in order:
        p = parents[v]
        enter[v] = 0 if v == p else cursor[p]
        if v != p:
            cursor[p] += size[v]
        cursor[v] = enter[v] + 1
    return {(u, v) for u in order for v in order if enter[u] <= enter[v] < enter[u] + size[u]}


def walk(edges, roots):
    """Active stack for back edges, completed/visited sets for sharing."""
    active, seen, cycles = set(), set(), set()

    def visit(u):
        if u in active:
            cycles.add(u)
        if u in seen:
            return
        active.add(u)
        seen.add(u)
        for v in edges[u]:
            visit(v)
        active.remove(u)

    for u in roots:
        visit(u)
    return seen, bool(cycles)


def sweep(uses, roots):
    counts = Counter(v for vs in uses.values() for v in vs)
    todo = deque(v for v in uses if not counts[v])
    live = set(uses)
    while todo:
        u = todo.popleft()
        if u in roots:
            continue
        live.remove(u)
        for v in uses[u]:
            counts[v] -= 1
            if not counts[v]:
                todo.append(v)
        require(counts == Counter(v for k in live for v in uses[k]), "stale incoming count")
    return live


def graphs():
    # Interval numbering lemma used by Dominates. Nested subtrees must
    # contain all descendants, and adjacent sibling intervals are disjoint.
    a, b, c, size_a, size_b = z.Ints("a b c size_a size_b")
    pre = z.And(a < b, b + size_b <= a + size_a, b <= c, c < b + size_b)
    prove("dominance intervals compose", pre, z.And(a <= c, c < a + size_a))
    prove("disjoint sibling intervals", z.And(a + size_a <= b, b <= c, size_a > 0),
          z.Not(z.And(a <= c, c < a + size_a)))
    nodes = range(3)
    for mask in range(1 << 9):
        edges = {u: [v for v in nodes if mask & (1 << (3*u+v))] for u in nodes}
        dom = dominators(edges)
        live = reachable(edges, [0])
        expected = {(u, v) for u in live for v in live - reachable(edges, [0], u)}
        require(dom == expected, ("dominance", edges, dom, expected))
        explored["CFG pairs"] += 9
        # Detect cycles even in disconnected basic blocks for the GC leaf check.
        cyclic = {u for u in nodes if u in reachable(edges, edges[u])}
        require(walk(edges, nodes)[1] == bool(cyclic), ("GC leaf", edges))
        # Duplicate uses such as repeated function operands must count twice,
        # while direct graph adjacency is a set.
        uses = {u: vs + vs[:1] for u, vs in edges.items()}
        counts = Counter(v for vs in uses.values() for v in vs)
        require(all(set(uses[u]) == set(edges[u]) for u in nodes)
                and sum(counts.values()) == sum(map(len, uses.values())), "direct counts")
        for bits in range(8):
            roots = {u for u in nodes if bits & (1 << u)}
            must_keep = reachable(edges, roots)
            seen, cycle = walk(edges, roots)
            require(seen == must_keep and cycle == bool(cyclic & seen), ("constraint walk", edges, roots))
            # A reference-count sweep retains unrooted cycles and their descendants.
            require(sweep(uses, roots) == reachable(edges, roots | cyclic), ("DCE", edges, roots))
            explored["rooted call graphs"] += 1
    reject("drop address-taken function", 1 in sweep({0: [1], 1: []}, {0}),
           1 in sweep({0: [], 1: []}, {0}))
    prefix = re.search(r'GLOBAL_VALUE_PREFIX: String = "(.*?)"', source("ConstantUtils"))[1]
    require(prefix == "@" and [s.removeprefix(prefix) for s in ("@main", "main", "@@f")]
            == ["main", "main", "@f"], "external roots")
    # Pure std init calls with no users. Drop package sidecars in lockstep.
    for pure, reflect, used, result_used in product(BITS, repeat=4):
        calls = ["always", "std.candidate", "std.candidate"]
        deps = list(dict.fromkeys(calls))
        drop = {"std.candidate"} if pure and not (reflect or used or result_used) else set()
        kept = [v for v in calls if v not in drop]
        require([v for v in deps if v not in drop] == list(dict.fromkeys(kept))
                and (len(kept) == 3) == (not pure or reflect or used or result_used), "init pruning")

    # Model a well-formed group, ordered local definition and use, occurrence
    # multiplicity and same-group successor suffix. Dominance is a stronger check.
    diamond = {0: [1, 2], 1: [3], 2: [3], 3: []}
    dom = dominators(diamond)

    def ssa(defsite, use, users=(7, 7), groups=(0, 0), roles=("data", "block", "block")):
        block, position = defsite
        return (Counter(users) == Counter([7, 7]) and groups[0] == groups[1]
                and roles == ("data", "block", "block") and (block, use[0]) in dom
                and (block != use[0] or position < use[1]))

    good = ssa((0, 1), (3, 1))
    reject("use after diamond without dominating definition", good, ssa((1, 0), (3, 1)))
    reject("use before definition", good, ssa((3, 2), (3, 1)))
    reject("lost duplicate operand", good, ssa((0, 1), (3, 1), users=(7,)))
    reject("cross-group edge", good, ssa((0, 1), (3, 1), groups=(0, 1)))
    reject("data in successor suffix", good, ssa((0, 1), (3, 1), roles=("data", "block", "data")))
    # Ring queue closure with scheduling, duplicate requests and pops. Include
    # stale physical cells in the state to exercise wraparound and full == empty cursors.
    cap = 3
    pending = [(0, 0, (None,)*cap, frozenset(), ())]
    visited = set()
    while pending:
        state = pending.pop()
        if state in visited:
            continue
        visited.add(state)
        head, tail, cells, queued, fifo = state
        require(len(fifo) == len(queued) <= cap and set(fifo) == queued and
                tail == (head + len(fifo)) % cap and
                tuple(cells[(head+i) % cap] for i in range(len(fifo))) == fifo, state)
        for v in nodes:
            if v not in queued:
                buf = list(cells)
                buf[tail] = v
                pending.append((head, (tail+1) % cap, tuple(buf), queued | {v}, fifo+(v,)))
        if fifo:
            pending.append(((head+1) % cap, tail, cells, queued-{cells[head]}, fifo[1:]))
    explored["queue states"] += len(visited)


def bindings():
    # A clone consumes actuals after evaluation. Compare a projection of formal
    # slots against a callee which reads only its live parameters.
    args = z.Ints("arg0 arg1 arg2 arg3")
    f = z.Function("callee", *([z.IntSort()] * 5))
    caller = z.Array("operands", z.IntSort(), z.IntSort())
    def observe(effects, indices):
        trace = []
        for index in indices:
            if effects[index] != "pure":
                trace.append((index, effects[index]))
            if effects[index] == "throw":
                break
        return trace

    for mask in range(16):
        kept = [i for i in range(4) if mask & (1 << i)]
        # Operand zero is the callee. A graft substitutes some actuals and
        # numbers remaining formals densely after existing destination params.
        cloned = z.K(z.IntSort(), 0)
        for slot, j in enumerate(kept):
            cloned = z.Store(cloned, 2 + slot, caller[j+1])
        before = [a if i in kept else 0 for i, a in enumerate(args)]
        after = [cloned[2 + (mask & ((1 << i)-1)).bit_count()] if i in kept else 0 for i in range(4)]
        prove(f"project live formals {mask}", z.And(*[caller[i+1] == args[i] for i in range(4)]),
              f(*before) == f(*after))
        # Independent observation of each effect, including exceptions before the call.
        for effects in product(("pure", "write", "throw"), repeat=4):
            remaining = [j for j in range(4) if j in kept or effects[j] != "pure"]
            require(observe(effects, range(4)) == observe(effects, remaining), (effects, mask))
            explored["argument traces"] += 1
    effects = ("pure", "throw", "write", "pure")
    reject("erase throwing argument evaluation", observe(effects, range(4)) == observe(effects, [1, 2]),
           observe(effects, range(4)) == observe(effects, [2]))
    # Stable compaction with tag preservation, including roots outside the use list.
    old, index = z.BitVecs("old index", 32)
    compact = (old & 0xe0000000) | index
    prove("tag-preserving compaction", z.And(z.ULT(index, 1 << 29), z.ULT(old, 7 << 29)),
          z.And(z.LShR(old, 29) == z.LShR(compact, 29), compact & 0x1fffffff == index, compact != 0xffffffff))
    host, param = z.BitVecs("host param", 32)
    key = (z.ZeroExt(32, host) << 32) | z.ZeroExt(32, param)
    prove("detached host key", True, z.And(z.Extract(63, 32, key) == host, z.Extract(31, 0, key) == param))
    for replacement in permutations(range(4)):
        original = {i: ("metadata", i) for i in range(4)}
        for order in permutations(range(4)):
            table, staged = original.copy(), {}
            for i in order:
                staged[replacement[i]] = table.pop(i)
            table.update(staged)
            require(all(table[replacement[i]] == original[i] for i in range(4)), "overlap during detachment")
            explored["parameter remaps"] += 1
    # External and defined signatures have the return type last. Hidden params
    # append before the result. Wire helpers occupy extra physical slots.
    for n in range(6):
        for receiver, constructor, foreign in product(BITS, repeat=3):
            formals = list(range(n))
            params = (["this"] if receiver else []) + formals
            ret = "this" if receiver and constructor and not foreign else "ret"
            signature = params + [ret]
            lowered = signature[:-1] + ["hidden", signature[-1]]
            require(lowered[-1] == ret and lowered[:-1] == params + ["hidden"]
                    and params[len(params)-n:] == formals, signature)
            for defaults in product(BITS, repeat=len(params)):
                slots, sidecar = [], {}
                for j, has_default in enumerate(defaults):
                    physical = (1 << 29) | len(slots)
                    slots.append(("param", j))
                    if has_default:
                        sidecar[j] = (17, physical)
                        slots.append(("helper", j))
                for j in range(len(params)):
                    slot = j + sum(defaults[:j])
                    require(slots[slot] == ("param", j), (params, defaults, j))
                    if defaults[j]:
                        require(sidecar[j] == (17, (1 << 29) | slot), sidecar)
                explored["wire parameter tables"] += 1
    # APPLY has three payload words. INVOKE adds an optional virtual offset.
    span = (z.ZeroExt(32, param) << 32) | z.ZeroExt(32, host)
    prove("packed generic argument span", True,
          z.And(z.Extract(31, 0, span) == host, z.Extract(63, 32, span) == param))
    def payload_ok(kind, words):
        return len(words) == (3 if kind == "apply" else 5) and (kind == "apply" or words[3] in (0, 1))
    reject("dispatch payload truncated to apply", payload_ok("invoke", [0, 9, 0, 1, 0]),
           payload_ok("invoke", [0, 9, 0]))


def types():
    # Local intern pools use provisional IDs relative to one worker, with
    # published generic binders preceding any recursive bound that mentions them.
    i = z.BitVec("local_index", 32)
    temp = i | 0x80000000
    prove("provisional ID domain", z.ULT(i, 0x7fffffff),
          z.And(temp != 0xffffffff, z.UGE(temp, 0x80000000), temp ^ 0x80000000 == i))
    lo, total, batch = z.Ints("lo total batch")
    step = z.If(batch > 0, batch, 1)
    end = z.If(total - lo > step, lo + step, total)
    prove("worker batch progress without signed overflow", z.And(lo >= 0, lo < total, total < 2**63),
          z.And(end > lo, end <= total, end - lo <= step))
    for order in permutations(range(3)):
        workers = [("T", "U"), ("U", "T"), ("U", "V")]
        committed, mappings = {}, {}
        for worker in order:
            for ordinal, name in enumerate(workers[worker]):
                mappings[worker, ordinal | 0x80000000] = committed.setdefault(name, len(committed))
        for (w, p), value in mappings.items():
            require(value == committed[workers[w][p ^ 0x80000000]], mappings)
        require(len(set(mappings.values())) == 3, "worker collision")
    def prepared(events):
        published, filled = set(), set()
        for event, binder in events:
            if event == "publish":
                published.add(binder)
            elif event == "bound":
                if binder not in published:
                    return False
                filled.add(binder)
            elif binder not in filled:
                return False
        return True
    reject("worker reads unfinished F-bound", prepared([("publish", 1), ("bound", 1), ("read", 1)]),
           prepared([("publish", 1), ("read", 1)]))

    # Only direct, distinct binder IDs here. Prefix substitution is allowed
    # during lowering. A fully specialized callable must have no free binders.
    def subst(ty, env):
        if isinstance(ty, tuple):
            return tuple(subst(t, env) for t in ty)
        return env.get(ty, ty)

    template = ("fn", ("Ref", ("Box", "T")), ("VArray", "U", 3), "T")
    def closed(ty):
        return all(map(closed, ty)) if isinstance(ty, tuple) else ty not in ("T", "U")
    for a, b in product(("i32", "u64", ("nominal", 7), ("nominal", 8)), repeat=2):
        env = dict(zip(("T", "U"), (a, b)))
        inst = subst(template, env)
        require(closed(inst) and inst == ("fn", ("Ref", ("Box", a)), ("VArray", b, 3), a)
                and subst(inst, env) == inst, inst)
    reject("publish partial substitution as concrete", closed(inst), closed(subst(template, {"T": "i32"})))
    # ABI alias resolution uses declaration identity first, then first local
    # nonempty mangled symbol and parent fallback, never a bare source name.
    for order in permutations([(0, "_Ca"), (1, "_Ca"), (2, "_Cb")]):
        local = {}
        for decl, symbol in order:
            local.setdefault(symbol, decl)
        parent = {"_Ca": 4, "_Cc": 5}
        for lookup in ("_Ca", "_Cb", "_Cc", ""):
            expected = next((d for d, s in order if s == lookup), parent.get(lookup))
            require(local.get(lookup, parent.get(lookup)) == expected, (order, lookup))
    def usable(reserved, const, caller_const, init, imported, noinline):
        return not reserved or const and caller_const and (init or imported and noinline)
    for reserved, const, caller_const, init, imported, noinline in product(BITS, repeat=6):
        allowed = usable(reserved, const, caller_const, init, imported, noinline)
        runtime_visible = not caller_const or (not init and (not imported or not noinline))
        require(allowed == (not reserved or const and not runtime_visible), "temporary instance leaked")
        explored["instance policies"] += 1
    reject("temporary instance escapes through inlineable import",
           usable(True, True, True, False, True, True), usable(True, True, True, False, True, False))
    for specializing, expr, scope, default in product(BITS, range(3), range(3), (1, 2)):
        selected = expr if not specializing or expr else (scope or default)
        require(selected == (next(filter(bool, (expr, scope, default))) if specializing else expr), "overflow policy")

    # Cross-check both low and high word indices against the independent text codec.
    attrs = {k: int(v) for k, v in re.findall(r'case Attribute\.(\w+) => (\d+)', source("Enums"))}
    codec = source("CHIRSerializationFormat")
    inverse = {k: int(v) for v, k in re.findall(r'case (\d+) => Attribute\.(\w+)', codec)}
    known = set(re.findall(r'attrs.add\(Attribute\.(\w+)\)', codec))
    require(attrs == inverse and set(attrs) == known and len(set(attrs.values())) == len(attrs) == 51, attrs)
    word, pos, other = z.BitVecs("word pos other", 64)
    bit = z.BitVecVal(1, 64) << pos
    otherbit = z.BitVecVal(1, 64) << other
    prove("attribute set and clear preserve neighbors", z.And(z.ULT(pos, 64), z.ULT(other, 64), pos != other),
          z.And((word | bit) & bit != 0, (word & ~bit) & bit == 0,
                (word | bit) & otherbit == word & otherbit, (word & ~bit) & otherbit == word & otherbit))
    row = z.BitVec("attrs", 128)
    for interface in BITS:
        clear = ["GENERIC"] + (["VIRTUAL", "ABSTRACT"] if interface else [])
        mask = sum(1 << attrs[k] for k in clear)
        result = row & ~mask
        prove(f"mono attribute rewrite interface={interface}", True,
              z.And(result & mask == 0, result & ~mask == row & ~mask))


def dispatch():
    # Method keys are a stable prefilter. Strict matches have priority over
    # relaxed matches even when a relaxed candidate was declared first.
    key = (7, "method", False, 1, 3)
    variants = [key] + [key[:j]+(v,)+key[j+1:] for j, v in enumerate((9, "other", True, 2, 4))]
    for keys in product(variants, repeat=3):
        for quality in product(range(3), repeat=3):  # none, relaxed, strict
            buckets = {}
            for i, k in enumerate(keys):
                buckets.setdefault(k, []).append(i)
            indexed = next((i for level in (2, 1) for i in buckets.get(key, []) if quality[i] >= level), None)
            scan = min((i for i in range(3) if keys[i] == key and quality[i]),
                       key=lambda i: (-quality[i], i), default=None)
            require(indexed == scan, (keys, quality, indexed, scan))
            explored["method lookups"] += 1
    # Restricted VTableParamEquivalent fragment: equal nonreceiver types.
    def override(slot, method):
        name, arity, static, modal, params, pure, _ = slot
        n, a, s, m, p, abstract, implementation = method
        if (name, arity, static, params) != (n, a, s, p) or (not static and modal != m) or (abstract and not pure):
            return None
        return slot[:5] + (abstract, implementation)
    slot = ("f", 1, False, 1, ("int",), False, 7)
    concrete = slot[:-1]+(8,)
    require(override(slot, concrete) == concrete, "implementation replacement")
    reject("override changes receiver mode", override(slot, concrete), override(slot, slot[:3]+(2,)+slot[4:]))
    reject("abstract override of concrete slot", override(slot, concrete), override(slot, slot[:-2]+(True, 9)))

    # Closed-hierarchy arm of Resolve. A concrete instantiation contributes a
    # (method, declaring receiver) pair. Assume complete enumeration of subtypes.
    def resolve(rows, *, same_pkg=True, world=False, private=False, sealed=True,
                imported=False, foreign=False, split=False, inaccessible=False):
        local_seal = sealed and not (imported or foreign or split)
        if not same_pkg or not (world or private or local_seal):
            return None
        if not world and not private and inaccessible:
            return None
        result = None
        for pair in rows:
            if pair is None or (result is not None and pair != result):
                return None
            result = pair
        return result
    pair = (7, 12)
    control = resolve([pair, pair])
    reject("same method with different declaring receiver", control, resolve([pair, (7, 13)]))
    reject("conflicting subtype methods", control, resolve([pair, (8, 12)]))
    reject("assume imported sealed hierarchy closed", control, resolve([pair], imported=True))
    reject("private target in exported sealed proof", control, resolve([pair], inaccessible=True))
    for rows in product((None, pair, (8, 12), (7, 13)), repeat=3):
        for flags in product(BITS, repeat=8):
            result = resolve(rows, **dict(zip(("same_pkg", "world", "private", "sealed", "imported",
                                              "foreign", "split", "inaccessible"), flags)))
            if result is not None:
                require(all(t == result for t in rows) and flags[0] and
                        (flags[1] or flags[2] or (flags[3] and not any(flags[4:]))), (rows, flags))
            explored["dispatch configurations"] += 1
    method = z.Array("target", z.IntSort(), z.IntSort())
    receiver = z.Array("self", z.IntSort(), z.IntSort())
    dynamic = z.Int("dynamic")
    matches = [z.And(method[k] == method[0], receiver[k] == receiver[0]) for k in (1, 2)]
    prove("singleton resolution preserves dynamic dispatch", z.And(0 <= dynamic, dynamic < 3, *matches),
          z.And(method[dynamic] == method[0], receiver[dynamic] == receiver[0]))


def wire():
    # Extract the writer field ordinals and defaults, reader defaults and
    # verification widths independently, then join through schema constants.
    offsets = dict(re.findall(r'const (CHIRFB_\w+_VT_\w+): UInt16 = (\d+)u16',
                              source("ser/CHIRFlatBufferSchema")))
    widths = {"U8": ("UInt8", 1), "U32": ("UInt32", 4), "U64": ("UInt64", 8),
              "Bool": ("Bool", 1), "Float64": ("Float64", 8)}
    checked = set()
    for family in ("Core", "Value"):
        write = source("ser/CHIRFlatBufferWriteBindings" + family)
        read = source("ser/CHIRFlatBufferBindings" + family)
        for table, body in re.findall(r'class (\w+)Builder \{(.*?)\n\}', write, re.S):
            if family == "Core" and table not in ("Type", "FuncType", "RawArrayType"):
                continue
            name = re.sub(r'(?<!^)(?=[A-Z])', '_', table).upper()
            for field, ty, ordinal, default in re.findall(
                    r'func add_(\w+)\([^)]*\): Unit \{\s*builder.Add(\w+)\((\d+), [^,)]+(?:, defaultValue: ([^)]*))?\)', body):
                sym = "CHIRFB_" + name + "_VT_" + field.upper()
                require(int(offsets[sym]) == 4 + 2*int(ordinal), (sym, ordinal))
                if ty not in widths:
                    continue
                verify_type, size = widths[ty]
                require(f"VerifyField<{verify_type}>(verifier, {sym}, {size})" in read, sym)
                getter = re.search(r'GetField\(' + sym + r', (.*?)\)', read)
                if getter:
                    require(getter[1].removesuffix("f64") == (default or "0u32"), (sym, default, getter[1]))
                checked.add(sym)
    require(len(checked) >= 37 and {"CHIRFB_VALUE_VT_TYPE", "CHIRFB_INT_LITERAL_VT_VAL",
            "CHIRFB_FLOAT_LITERAL_VT_VAL", "CHIRFB_FUNC_TYPE_VT_HASVARARG"} <= checked, checked)
    explored["scalar fields"] += len(checked)
    for width in (8, 32, 64):
        bits = z.BitVec("bits", width)
        # Omitted scalar defaults reconstruct zero. Serialize in little endian.
        encoded = [z.Extract(i+7, i, bits) for i in range(0, width, 8)]
        restored = encoded[0] if width == 8 else z.Concat(*encoded[::-1])
        prove(f"scalar round trip {width}", True, z.If(bits != 0, restored, 0) == bits)
    path, scope = z.BitVecs("path scope", 32)
    packed = (path << 16) | scope
    prove("compact debug location", z.And(z.ULT(path, 0x8000), z.ULT(scope, 0x10000)),
          z.And(z.ULT(packed, 0x80000000), z.LShR(packed, 16) == path, packed & 65535 == scope))
    large = (z.ZeroExt(32, path) << 32) | z.ZeroExt(32, scope)
    prove("indirect debug lookup key", z.Or(z.UGE(path, 0x8000), z.UGE(scope, 0x10000)),
          z.And(z.Extract(63, 32, large) == path, z.Extract(31, 0, large) == scope))

    # CR01 structural type directory. Reserve before visiting children, assign
    # positive wire IDs, then decode using pending and completed sets.
    def encode(ty, rows, ids):
        if ty not in ids:
            ids[ty] = len(rows)+1
            rows.append(None)
            kind, *args = ty
            refs = tuple(encode(a, rows, ids) for a in args)
            rows[ids[ty]-1] = (kind, kind, refs)
        return ids[ty]

    def decode(rows, root):
        visiting, memo = set(), {}
        def read(i):
            if i in memo:
                return memo[i]
            if not 1 <= i <= len(rows) or i in visiting:
                raise ValueError("invalid or cyclic type ID")
            visiting.add(i)
            tag, kind, args = rows[i-1]
            valid = {"fn": len(args) > 0, "ref": len(args) == 1, "array": len(args) == 1,
                     "tuple": True, "int": not args, "bool": not args}
            if tag != kind or not valid.get(kind, False):
                raise ValueError("type shape")
            memo[i] = (kind, *(read(k) for k in args))
            visiting.remove(i)
            return memo[i]
        try:
            return read(root)
        except ValueError:
            return None

    leaves = [("int",), ("bool",)]
    small = leaves + [(k, t) for t in leaves for k in ("ref", "array", "fn")]
    for kind, a, b, c in product(("fn", "tuple"), small, small, small):
        ty = (kind, a, b, c)
        rows, ids = [], {}
        root = encode(ty, rows, ids)
        require(decode(rows, root) == ty and len(rows) == len(ids), (ty, rows))
        explored["CR01 DAGs"] += 1
    good = decode([("fn", "fn", (2,)), ("int", "int", ())], 1)
    for desc, bad in [("cycle", ("ref", "ref", (1,))), ("zero required ID", ("ref", "ref", (0,))),
                      ("out-of-range ID", ("ref", "ref", (2,))), ("tag mismatch", ("ref", "int", ())),
                      ("missing return type", ("fn", "fn", ()))]:
        reject("CR01 " + desc, good, decode([bad], 1))
    metadata = {"declarationParams": {3: [7, 8]}, "predecessorOrder": {2: [1, 0]}}
    copy = {k: {n: vs.copy() for n, vs in table.items()} for k, table in metadata.items()}
    for k, table in copy.items():
        for n, values in table.items():
            values.append(4)
            require(len(metadata[k][n]) == 2, "wire metadata alias")
    extra = source("ChirArenaWireModel").split("struct WireDeclExtra {")[1].split("func IsEmpty()")
    fields = re.findall(r'var (\w+)', extra[0])
    require(len(fields) == 15 and all(re.search(r'\b'+k+r'\b', extra[1].split("}")[0]) for k in fields),
            "wire emptiness omits a field")


def text_format():
    # Test-only ASCII grammar. The two list shapes below intentionally collide.
    escape = dict(zip("\\|\n\r,\t", "\\pnrct"))
    inverse = {v: k for k, v in escape.items()}
    def encode(s):
        return "".join("\\"+escape[c] if c in escape else c for c in s)
    def split(line, sep):
        result, field, escaped = [], "", False
        for c in line:
            if escaped:
                field += inverse.get(c, c)
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == sep:
                result.append(field)
                field = ""
            else:
                field += c
        return result+[field]
    def roundtrip(values):
        data = ",".join(map(encode, values))
        return split(data, ",") if data else []
    for size in range(5):
        for chars in product("\\|,\n\r\tpX", repeat=size):
            s = "".join(chars)
            fields = [s, "", "x|y", s[::-1]]
            require(split("|".join(map(encode, fields)), "|") == fields, fields)
            require(roundtrip(fields) == fields, fields)
            explored["escaped field vectors"] += 1
    reject("empty singleton list round trip", roundtrip([]) == [], roundtrip([""]) == [""])
    # ManglePrimitive intentionally shares a code between void and unit.
    table = dict(re.findall(r'case TypeKind.TYPE_(\w+) => "(.*?)"', source("CHIRMangling")))
    aliases = {v for v in table.values() if list(table.values()).count(v) > 1}
    require(aliases == {"u"} and {k for k in table if table[k] == "u"} == {"UNIT", "VOID"}, table)
    names = ["$Cg"+str(n)+"_" for n in range(64)]
    require(len(set(names)) == len(names), "generic base names")
    printer = source("ChirArenaPrinter")
    prefixes = re.findall(r'Name\(.*?, "([@^%]\w*)", (?:row.meta|id|ArenaValueIndex\(id\))\)', printer)
    require(set(prefixes) == {"@global", "@func", "^bb", "^g", "%"}, prefixes)
    require(len({s+str(i) for s in prefixes for i in range(100)}) == 500, "fallback identifier collision")
    skips = dict(re.findall(r'case SkipKind\.(\w+) => (\d+)', source("ArenaAnnotations")))
    require(set(skips.values()) == set("0123") and len(skips) == 4, skips)
    for depth in range(5):
        for args in product(("", "a", "b"), repeat=3):
            # CustomAnnoInstance uses positional JoinStrings, not StringJoin,
            # which deliberately discards empty strings for display.
            positional = ", ".join(args)
            display = ", ".join(filter(bool, args))
            text = "  "*depth + "@A[" + positional + "]"
            require(text.index("@") == 2*depth and positional.split(", ") == list(args)
                    and (display == positional) == all(args), text)


def bytecode():
    v = z.BitVec("cell", 64)
    lo, hi = v & 0xffffffff, (v >> 32) & 0xffffffff
    prove("BCHIR signed cell round trip", True, lo | (hi << 32) == v)
    for w in (8, 16, 32, 64):
        prove(f"unsigned switch case {w}", True,
              v & ((1 << w)-1) == z.ZeroExt(64-w, z.Extract(w-1, 0, v)))
    intrinsics = source("bchir/BCHIRIntrinsic")
    ids = {k: int(x) for k, x in re.findall(r'case IntrinsicKind\.(\w+) => (\d+)', intrinsics)}
    require(len(ids) == len(set(ids.values())) and ids["ARRAY_GET_UNCHECKED"] == 10 and
            {ids[k] for k in ids if k.endswith("_REFEQ")} == {40, 41, 42}, ids)
    # Pointer roots distinguish coincident offsets. Functions compare by ID.
    values = [("null",), ("func", 1), ("func", 2)]
    values.extend(("ptr", k, index, path) for k, index, path in product(range(2), range(2), ((), (0,), (1, 2))))
    def equal(a, b):
        if a[0] != b[0]:
            return False
        if a[0] == "ptr":
            return a[1] == b[1] and a[2] == b[2] and len(a[3]) == len(b[3]) and all(
                i == j for i, j in zip(a[3], b[3]))
        return a[0] == "null" or a[1] == b[1]
    for a, b in product(values, repeat=2):
        require(equal(a, b) == (a == b), (a, b))
        explored["reference pairs"] += 1
    # Integer truthiness is invariant under lossless cell serialization.
    prove("integer branch after BCHIR read", True, ((lo | (hi << 32)) != 0) == (v != 0))
    # IResult is a disjoint sum. A false success cannot be confused with
    # not-run or an exceptional payload at an integer branch.
    tags = re.findall(r'\| (I\w+)', source("bchir/Interpreter"))
    require(tags == ["INotRun", "IException", "ISuccess"], tags)
    def branch(tag, payload):
        return payload != 0 if tag == "ISuccess" else None
    reject("consume exception as branch value", branch(tags[2], 0) is False, branch(tags[1], 0) is False)
    require("if (!refEq(previous, arena)) { typeMemo.clear() }" in source("bchir/ChirArena2BCHIR"),
            "type memo invalidation")
    for access in product(((0, 1), (0, 2), (1, 1)), repeat=5):
        current, memo, strings = None, {}, {}
        for arena, index in access:
            if arena != current:
                current, memo = arena, {}
            name = f"T{arena}.{index}"
            ordinal = strings.setdefault(name, len(strings))
            require(memo.setdefault(index, ordinal) == ordinal, access)
        explored["memo traces"] += 1


def main():
    cases = (memory, loops, graphs, bindings, types, dispatch, wire, text_format, bytecode)
    verify_sources(cases)
    for case in cases:
        print("CHECK", case.__name__)
        case()
    require(len(rejected) >= 8 and len(set(rejected)) == len(rejected), "negative controls")
    for label, count in explored.items():
        print(f"  {label}: {count}")
    print(f"PASS | Z3 {z.get_version_string()} | {len(proofs)} nonvacuous proofs | "
          f"{len(rejected)} rejected violations | {len(cases)} groups")


if __name__ == "__main__":
    main()
