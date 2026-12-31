#!/usr/bin/env python3
"""Finite refinements of cjcj sema. Run with Python 3 and z3-solver."""
import hashlib
import json
import os
import re
from collections import deque
from functools import lru_cache
from itertools import product, permutations
from pathlib import Path

os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
import z3 as z

HERE = Path(__file__).resolve().parent
REPO = Path(os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj"))
proofs, rejected, gaps = set(), set(), set()


def require(ok, why):
    if not ok:
        raise AssertionError(why)


def check_anchors(models):
    rows = json.loads((HERE / "anchors.json").read_text())["anchors"]
    files = set()
    for a in rows:
        f = a["file"]
        require(a["repo"] == "cjcj" and f.startswith("packages/sema/src/")
                and f.endswith(".cj") and "test" not in f.lower() and f not in files, f)
        files.add(f)
        raw = (REPO / f).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == a["sha256"], "source drift: " + f)
        lines = raw.decode().splitlines()
        require(len(a["lines"]) == len(a["symbols"]) > 0, f)
        for n, name in zip(a["lines"], a["symbols"]):
            require(re.search(r"\bfunc " + re.escape(name) + r"\(", lines[n-1]), (f, n, name))
    require({a["model"] for a in rows} == {m.__name__ for m in models}, "model list")
    new = sum(a["new"] for a in rows)
    require(new >= 35, "insufficient new files")
    print(f"Anchors verified: {len(files)} files ({new} new), {sum(len(a['lines']) for a in rows)} declarations")


def query(name, expected, *facts):
    solver = z.Solver()
    solver.set(timeout=15000)
    solver.add(*facts)
    result = solver.check()
    if result != expected:
        reason = solver.model() if result == z.sat else solver.reason_unknown()
        raise AssertionError(f"{name}: expected {expected}, got {result} {reason}")
    if expected == z.sat:
        return solver.model()


def prove(name, claim, *hyp):
    require(name not in proofs, name)
    query(name + " premises", z.sat, *hyp)
    query(name, z.unsat, *hyp, z.Not(claim))
    proofs.add(name)
    print("  UNSAT negation", name)


def mutation(name, contract, correct, mutant, *hyp):
    """The correct transition must satisfy the contract. The altered one must fail it."""
    prove(name, contract(correct), *hyp)
    m = query(name + " mutant", z.sat, *hyp, z.Not(contract(mutant)))
    # Replay the input and the forbidden output against the intact relation.
    # Binding only the inputs must be feasible. Binding the bad output too
    # must be impossible. This prevents a vacuous rejection via inconsistent input.
    terms = [correct, mutant, contract(mutant), *hyp]
    variables = {v for t in terms for v in z.z3util.get_vars(t)}
    inputs = [v == m.eval(v, model_completion=True) for v in variables]
    bad = m.eval(mutant, model_completion=True)
    query(name + " replay input", z.sat, *hyp, *inputs)
    query(name + " forbidden transition", z.unsat, *hyp, *inputs, correct == bad)
    rejected.add(name)
    print("  REJECT", name, str(m).replace("\n", " "))


def gap(name, *facts):
    m = query(name, z.sat, *facts)
    gaps.add(name)
    print("  SAT discrepancy", name, str(m).replace("\n", " "))


# Trees are tuples (constructor, child1, ...). A row is a tuple of trees.
# A signature associates each constructor with its child sorts.
SIG = {"B": {"F": (), "T": ()}, "U": {"unit": ()},
       "P": {"pair": ("B", "B")}, "Probe": {"pair": ("E", "B")}, "E": {"none": (), "some": ("B",)},
       "Open": {"none": (), "some": ("B",), "future": ()},
       "Nested": {"nil": (), "wrap": ("E", "B")}}
W, F, T = ("_",), ("F",), ("T",)


@lru_cache(None)
def trees(sort, patterns):
    out = [W] if patterns else []
    for c, args in SIG[sort].items():
        if patterns and c == "future":
            continue
        for xs in product(*(trees(t, patterns) for t in args)):
            out.append((c,) + xs)
    return tuple(out)


def matches(p, v):
    return p == W or (p[0] == v[0] and len(p) == len(v)
                      and all(matches(a, b) for a, b in zip(p[1:], v[1:])))


def specialize(row, c, arity):
    h = row[0]
    if h == W:
        return (W,) * arity + row[1:]
    if h[0] == c:
        return h[1:] + row[1:]
    return None


@lru_cache(None)
def witnesses(sorts, rows, q):
    if not sorts:
        return ((),) if not rows else ()
    if any(all(p == W for p in r) for r in rows):
        return ()
    result = []
    for c, args in SIG[sorts[0]].items():
        n = len(args)
        child = specialize(q, c, n)
        if child is None:
            continue
        sub = tuple(r for row in rows if (r := specialize(row, c, n)) is not None)
        for w in witnesses(args + sorts[1:], sub, child):
            result.append(((c,) + w[:n],) + w[n:])
    return tuple(result)


def matrix():
    # Quotient history by its exact covered set. Every state has a representative
    # matrix of concrete witnesses, as in AddWitnesses after full splitting.
    count = 0
    for sort in SIG:
        vs, ps = trees(sort, False), trees(sort, True)
        den = {p: frozenset(v for v in vs if matches(p, v)) for p in ps}
        for mask in range(1 << len(vs)):
            cov = frozenset(v for i, v in enumerate(vs) if mask >> i & 1)
            rows = tuple((v,) for v in vs if v in cov)
            for p in ps:
                ws = witnesses((sort,), rows, (p,))
                require({w[0] for w in ws} == den[p] - cov and len(ws) == len(den[p] - cov),
                        ("residual", sort, cov, p))
                # Two ordered alternatives use a temporary matrix even if guarded.
                for alt in ps:
                    tail = witnesses((sort,), rows + ws, (alt,))
                    require({w[0] for w in tail} == den[alt] - cov - den[p], "OR overlap")
                    total = {w[0] for w in ws + tail}
                    for guarded in (False, True):
                        nxt = rows if guarded else rows + ws + tail
                        missing = witnesses((sort,), nxt, (W,))
                        expect = set(vs) - cov - (set() if guarded else total)
                        require({w[0] for w in missing} == expect, "wildcard residual")
                        count += 1
        # Exercise unexpanded, overlapping rows as well as the quotient.
        for p, q, r in product(ps, repeat=3):
            got = witnesses((sort,), ((p,), (q,)), (r,))
            require({w[0] for w in got} == den[r] - den[p] - den[q], (sort, p, q, r))
    # Concrete nested match in probes/partial.cj. Only the first two arms
    # are unconditional. The payload-aware residual must name the last point.
    rows = tuple((("pair", h, W),) for h in (("none",), ("some", F)))
    rows += ((("pair", ("some", T), F),),)
    require(witnesses(("Probe",), rows, (W,)) == ((("pair", ("some", T), T),),),
            "partial.cj missing witness")
    print("  Matrix guarded/unguarded OR transitions", count)
    cov, p, q = z.BitVecs("covered p q", 8)
    guard = z.Bool("guard")
    first = p & ~cov
    second = q & ~(cov | first)
    mutation("matrix.ordered_or", lambda s: z.And(first & s == 0, first | s == (p | q) & ~cov),
             second, q & ~cov)
    mutation("matrix.guard_fallthrough", lambda n: (~n) == (~cov & z.If(guard, ~cov, ~(p | q))),
             z.If(guard, cov, cov | first | second), cov | first | second)
    # Boolean literal checking can accept a boxable target while preserving
    # Bool. Selectorless case conditions always use the primitive Bool target.
    boolean, boxable, any_ty, ctype = z.Bools("boolean boxable anyTy ctype")
    assigned = z.If(boolean, 1, z.If(z.Or(boxable, any_ty, ctype), 2, 0))
    prove("matrix.bool_literal", z.And((assigned != 0) == z.Or(boolean, boxable, any_ty, ctype),
                                      z.Implies(boolean, assigned == 1)))
    # Selectorless match requires a default even for a constant true condition.
    for cases in product(("true", "false", "_", "badType"), repeat=4):
        seen, dead, ok = False, [], True
        for i, case in enumerate(cases):
            if seen:
                dead.append(i)
            seen |= case == "_"
            ok &= case != "badType"
        require((seen and ok) == ("_" in cases and "badType" not in cases)
                and dead == [i for i in range(4) if "_" in cases[:i]], "selectorless")


def lowering():
    static, need, dyn, test, guard = z.Bools("static need dynamic pattern guardOK")
    runtime = z.And(z.Not(static), need)
    hit = z.Or(static, z.And(runtime, dyn))
    payload, fallback = z.Ints("payload fallback")
    # For disjoint types both static and runtime tests are false.
    some = z.If(hit, 1, 0)
    prove("lowering.is_as_coalesce",
          z.And(z.Not(z.And(static, runtime)), (some == 1) == dyn,
                z.If(some == 1, payload, fallback) == z.If(dyn, payload, fallback)),
          z.Implies(static, dyn), z.Implies(z.And(z.Not(static), z.Not(need)), z.Not(dyn)))
    present = z.Bool("some")
    arm = z.If(present, z.If(z.And(test, guard), 1, 2), 0)  # break, body, continue
    prove("lowering.for_in",
          z.And((arm == 0) == z.Not(present), (arm == 1) == z.And(present, test, guard),
                (arm == 2) == z.And(present, z.Or(z.Not(test), z.Not(guard)))))
    for nested, owned in product((False, True), repeat=2):
        src = "old" if owned else "outer"
        dst = "new" if not nested and src == "old" else src
        require((dst != src) == (owned and not nested), "jump escaped function")
    for decls in permutations(("None", "Some", "Other")):
        some_index = next(i for i, name in enumerate(decls) if name == "Some")
        require(decls[some_index] == "Some", "Option constructor by name")


def operands():
    # Well-formed primitive types, direct tuple/VArray targets, constant Int64 indices.
    n, i, m = z.Ints("arity index children")
    lit, a, b, ub, step = z.Bools("literal elem0 elem1 rangeBound int64Step")
    unsigned = z.If(i < 0, i + 2**64, i)
    mutation("operands.tuple_projection", lambda r: r == z.And(lit, i >= 0, i < n),
             z.And(lit, unsigned < n), z.And(lit, unsigned <= n),
             n >= 2, n < 2**63, i >= -(2**63), i < 2**63)
    checked = z.And(n == m, a, b)
    prove("operands.tuple_varray", z.Implies(checked, z.And(m == 2, z.If(i == 0, a, b))),
          n == 2, i >= 0, i < n)
    mutation("operands.range_instantiation",
             lambda ok: z.Implies(ok, z.And(ub, a, b, step)),
             z.And(a, b, ub, step), z.And(a, b, step))
    numeric = {"Int", "UInt32", "Float"}
    for src, dst in product((*numeric, "Rune", "Nothing", "Bool"), repeat=2):
        legal = ((src == "Nothing" and dst in numeric | {"Rune"}) or
                 (src == "Rune" and dst == "UInt32") or
                 (dst == "Rune" and src in {"Int", "UInt32"}) or
                 (src in numeric and dst in numeric))
        expect = {"Int": numeric | {"Rune"}, "UInt32": numeric | {"Rune"},
                  "Float": numeric, "Rune": {"UInt32"}, "Nothing": numeric | {"Rune"}, "Bool": set()}
        require(legal == (dst in expect[src]), "numeric conversion")
    for depth, actual, desugared in product(range(6), range(6), (False, True)):
        # Same base type, option nesting only. No unboxing of the source.
        d = depth
        while d > 0 and actual != d:
            d -= 1
        require((desugared and d == actual) == (desugared and actual <= depth), "option box")
    for ops in product(("paren", "unary", "lowered"), repeat=5):
        stack = list(ops)
        while stack and stack[0] != "lowered":
            stack.pop(0)
        require(len(stack) == (5-ops.index("lowered") if "lowered" in ops else 0), "unary boundary")
    # Parentheses materialize the ideal type once and copy the constant.
    ideal, val = z.Ints("ideal value")
    resolve = lambda t: z.If(t == -1, 64, t)
    prove("operands.parens", z.And(resolve(resolve(ideal)) == resolve(ideal),
                                  z.If(resolve(ideal) == 64, val, 0) == val), ideal == -1)


# Normal continuation = None (unreachable) or (must-initialized, may-written).
# In this fragment all initializations are tracked writes.
def join(x, y):
    if x is None or y is None:
        return y if x is None else x
    return x[0] & y[0], x[1] | y[1]


def abstract(paths):
    if not paths:
        return None
    must, may = 3, 0
    for state in paths:
        must &= state
        may |= state
    return must, may


def flow():
    sets = [frozenset(i for i in range(4) if mask >> i & 1) for mask in range(16)]
    for p, q in product(sets, repeat=2):
        s = join(abstract(p), abstract(q))
        require(s == abstract(p | q), ("path join", p, q))
        for k in (1, 2):
            require((s is None or bool(s[0] & k)) == all(x & k for x in p | q), "read")
            require((s is None or not s[1] & k) == all(not x & k for x in p | q), "let")
            write = None if s is None else (s[0] | k, s[1] | k)
            require(write == abstract({x | k for x in p | q}), "store")
    # Independently partition the concrete continuations by truth value.
    # Operand result determines which writes occur. Mask 0 denotes no writes.
    for op, lt, lf, rt, rf in product(("and", "or"), *([range(4)] * 4)):
        concrete = {True: set(), False: set()}
        for lhs, rhs in product((False, True), repeat=2):
            take = lhs if op == "and" else not lhs
            bits = lt if lhs else lf
            concrete[rhs if take else lhs].add(bits | ((rt if rhs else rf) if take else 0))
        seed = lt if op == "and" else lf
        yes, no = (seed | rt,)*2, (seed | rf,)*2
        pair = (yes, join((lf, lf), no)) if op == "and" else (join((lt, lt), yes), no)
        require(pair == (abstract(concrete[True]), abstract(concrete[False])), "short circuit")
    # Loop boundaries have a zero-iteration edge. "back" includes continue.
    # Worklist closure vs least fixed point, over all two-bit initial states.
    for init, body, kind in product(range(4), range(4), ("back", "break", "return", "throw")):
        todo, seen = [init], set()
        exits = {k: set() for k in ("normal", "return", "throw")}
        while todo:
            x = todo.pop()
            if x in seen:
                continue
            seen.add(x)
            exits["normal"].add(x)
            if kind == "back":
                todo.append(x | body)
            else:
                exits["normal" if kind == "break" else kind].add(x | body)
        entry = head = (init, init)
        for _ in range(6):
            after = (head[0] | body, head[1] | body)
            updated = join(entry, after if kind == "back" else None)
            if head == updated:
                break
            head = updated
        else:
            raise AssertionError("loop did not stabilize")
        out = (join(head, after if kind == "break" else None),
               after if kind == "return" else None, after if kind == "throw" else None)
        require(out == tuple(map(abstract, exits.values())), "loop exits")
    d, e, w, v, gen = z.BitVecs("d e may1 may2 gen", 8)
    mutation("flow.must_intersection", lambda x: z.And(x & ~d == 0, x & ~e == 0),
             d & e, d | e)
    mutation("flow.let_reassignment", lambda x: (x & 1 == 0) == z.And(w & 1 == 0, v & 1 == 0),
             w | v, w & v)
    # ApplyFinallyState: normal output adds the must bits generated by finally.
    entry = d & e
    output = entry | gen
    replay = lambda x: x | (output & ~entry)
    prove("flow.finally", z.And(replay(d) == d | gen, replay(e) == e | gen,
                                replay(d) & replay(e) == output))
    ret, stop = z.Bools("return finallyThrows")
    mutation("flow.return_no_fallthrough", lambda x: x == z.Not(z.Or(ret, stop)),
             z.And(z.Not(ret), z.Not(stop)), z.Not(stop))
    # Unit insertion is pure. On a pipeline argument transfer, evaluate before
    # the call, substitute a fresh temporary, and discard that bit on exit.
    old, arg, call = z.BitVecs("old argWrites callWrites", 8)
    tmp = z.Concat(z.BitVecVal(1, 1), old | arg)
    seen = z.Extract(7, 0, tmp)
    lowered = z.Extract(7, 0, tmp | z.ZeroExt(1, call))
    prove("flow.pipeline_temp", z.And(seen == old | arg, lowered == old | arg | call,
                                     z.Extract(8, 8, tmp) == 1))
    for term, tail, ctor, unit, cond in product((False, True), ("decl", "return", "unit", "expr"),
                                                (False, True), (False, True), (False, True)):
        insert = tail == "decl" or ctor or (unit and tail not in ("return", "unit"))
        # A normal tail becomes return(value) or is followed by return(Unit).
        # Previously taken returns bypass the newly appended instruction.
        original = ("early", 0) if term else (
            "explicit" if tail == "return" else "unit" if insert or tail == "unit" else "expr", int(cond))
        ops = (["ret:early"] if term else []) + (["write", "unit"] if cond else ["unit"])
        if tail == "return":
            ops.append("ret:explicit")
        elif not insert:
            ops.append("ret:" + tail)
        else:
            ops.append(tail)
        if insert:
            ops.append("ret:unit")
        state = 0
        for op in ops:
            if op.startswith("ret:"):
                require((op[4:], state) == original, "implicit return changed result")
                break
            if op == "write":
                state |= 1
        else:
            raise AssertionError("normal path fell through")
    # A conditional RHS store cannot make a let definitely initialized on
    # the skipped branch. A second store after either path is unsafe.
    before_rhs, rhs_writes = z.BitVecs("prior rhsWrites", 8)
    after_rhs = before_rhs | rhs_writes
    mutation("flow.short_circuit", lambda d: d == before_rhs,
             before_rhs & after_rhs, after_rhs)
    mutation("flow.recheck_after_rhs", lambda allowed: z.Implies(allowed, after_rhs & 1 == 0),
             after_rhs & 1 == 0, before_rhs & 1 == 0)
    # A wildcard tuple always matches. Only a guard-false continuation exists.
    pair = ("pair", W, W)
    mismatch = bool(witnesses(("P",), ((pair,),), (W,)))
    before, guard_false = (0, 0), (1, 1)
    spec = join(before if mismatch else None, guard_false)
    impl = join(None if pair == W else before, guard_false)
    b = z.Bool("guard_result")
    x_before, x_after = z.Bools("before guardFalse")
    sem = z.If(mismatch, z.And(x_before, x_after), x_after)
    approx = z.And(x_before, x_after)
    gap("G1.tuple_guard", z.Not(b), x_before == bool(before[0]), x_after == bool(guard_false[0]),
        sem, z.Not(approx), sem == bool(spec[0]), approx == bool(impl[0]), impl[1] == 1)


def constructors():
    # Derived class, two initially uninitialized let fields. This() targets a
    # separately validated, terminating initializer. Throws need no normal result.
    start = ("entry", 0, 0)  # pc, initialized fields, number of constructor calls
    queue, seen = deque([start]), {start}
    blocked = set()
    while queue:
        pc, bits, calls = queue.popleft()
        require(calls == int(pc != "entry") and (pc != "done" or bits == 3), "ctor invariant")
        for action in ("super", "this", "x", "y", "readBase", "escape", "return", "throw"):
            nxt = None
            if pc == "entry" and action in ("super", "this"):
                nxt = ("body", 3 if action == "this" else 0, calls+1)
            elif pc == "body":
                if action in ("x", "y"):
                    bit = 1 if action == "x" else 2
                    if not bits & bit:
                        nxt = ("body", bits | bit, calls)
                if action == "throw" or (action == "return" and bits == 3):
                    nxt = ("failed" if action == "throw" else "done", bits, calls)
                if action == "readBase" or (action == "escape" and bits == 3):
                    nxt = (pc, bits, calls)
            if nxt is None:
                blocked.add((pc, bits, action))
            elif nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    require(("done", 3, 1) in seen and ("failed", 0, 1) in seen and
            {("body", 1, "x"), ("body", 1, "return"), ("body", 3, "super"),
             ("entry", 0, "readBase"), ("body", 0, "escape")} <= blocked, "ctor guards")
    print("  Constructor closure", len(seen), "states,", len(blocked), "blocked actions")
    explicit, delegating, available, root = z.Bools("super this defaultAvailable root")
    insert = z.Not(z.Or(explicit, delegating, root))
    calls = lambda auto: z.Sum([z.If(c, 1, 0) for c in (explicit, delegating, auto)])
    mutation("constructors.only_one_call", lambda n: n == 1, calls(insert), calls(z.Not(explicit)),
             z.Not(root), z.Not(z.And(explicit, delegating)), z.Implies(insert, available))
    fields, required = z.BitVecs("fields required", 8)
    mutation("constructors.complete", lambda ok: z.Implies(ok, required & ~fields == 0),
             fields & required == required, fields & required != 0)
    ctor = z.Bool("constructor")
    target, actual = z.Ints("target actual")
    # Resolved Unit vs unrelated ordinary return types (no bottom operand).
    effective = z.If(ctor, 0, target)
    mutation("constructors.return_unit", lambda ok: z.Implies(z.And(ctor, ok), actual == 0),
             actual == effective, actual == target)
    # Explicit no-arg super resolution occurs before this legality check.
    missing = z.And(insert, z.Not(available))
    mutation("constructors.missing_default", lambda ok: z.Implies(ok, z.Not(missing)),
             z.Not(missing), z.BoolVal(True), z.Not(root))


def constants():
    init, field, this, rhs, inc, integer, ref = z.Bools("init member this rhsConst inc integer refRoot")
    fn, bare_this, tup, size = z.Bools("function bareThis tupleElement varraySize")
    writable = z.Not(z.Or(fn, bare_this, tup, size))
    typed = z.And(writable, z.Implies(inc, z.And(ref, integer)))
    impl = z.And(typed, init, field, z.Or(inc, rhs))
    # Receiver universe for this test is {this, mutable global of same struct}.
    spec = z.And(impl, this)
    for tag, op in (("write", z.Not(inc)), ("increment", inc)):
        gap("C1." + tag, op, impl, z.Not(spec), ref, rhs, integer)
    mutation("constants.receiver", lambda ok: z.Implies(ok, this), spec, impl)
    prove("constants.lvalue", z.Implies(impl, z.And(z.Not(tup), z.Not(bare_this),
          z.Implies(inc, z.And(integer, ref)), z.Implies(z.Not(inc), rhs))))


def visit(edges):
    """Explicit DFS machine. Each step consumes a root, an edge or a frame."""
    n = len(edges)
    color, stack, order = [0]*n, [], []
    roots = list(range(n))
    budget = 2*n + sum(map(len, edges))
    while roots or stack:
        budget -= 1
        require(budget >= 0, "DFS rank exhausted")
        if stack:
            u, i = stack[-1]
            if i == len(edges[u]):
                color[u] = 2
                order.append(u)
                stack.pop()
                continue
            v = edges[u][i]
            stack[-1] = (u, i+1)
        else:
            v = roots.pop()
        if color[v] == 1:
            return None
        if color[v] == 0:
            color[v] = 1
            stack.append((v, 0))
        require({u for u, i in stack} == {i for i, c in enumerate(color) if c == 1}, "gray path")
    return order


def graphs():
    # Every directed graph on three distinct declarations, including self loops.
    nodes = range(3)
    for mask in range(512):
        adj = [tuple(j for j in nodes if mask >> (3*i+j) & 1) for i in nodes]
        order = visit(adj)
        reach = [set(e) for e in adj]
        for k in nodes:
            for i in nodes:
                if k in reach[i]:
                    reach[i] |= reach[k]
        require((order is None) == any(i in reach[i] for i in nodes), ("cycle", adj))
        if order is not None:
            require(sorted(order) == list(nodes) and
                    all(order.index(j) < order.index(i) for i in nodes for j in adj[i]), "dependency order")
        # Initializers 0,1 belong to one file, 2 to another. The caller checks
        # same-file order before adding declaration order edges to the graph.
        early = any((i < 2) == (j < 2) and j >= i for i in nodes for j in adj[i])
        with_order = [adj[0], adj[1]+(0,), adj[2]]
        issue = "before" if early else "cycle" if visit(with_order) is None else "ok"
        schedules = [p for p in permutations(nodes) if p.index(0) < p.index(1) and
                     all(p.index(j) < p.index(i) for i in nodes for j in adj[i])]
        require((issue == "ok") == bool(schedules), "global initialization diagnostic")
    # Alias chains, including generic A<T> -> B<(T,T)> -> A<(T,T)>.
    # Resolve imported syntax names to declaration identities before tracking visits.
    for chain in product(range(4), repeat=3):
        names = {"X": 0, "Y": 1, "Z": 2, "alsoX": 0}
        # The import alias index groups names by the immediate target,
        # independently of traversal through the rest of a chain.
        index = {}
        for name, decl in names.items():
            index.setdefault(chain[decl], set()).add(name)
        for target in range(4):
            require(index.get(target, set()) == {k for k in names if chain[names[k]] == target},
                    "imported alias registration")
        for root in names.values():
            cur, visited, width = root, set(), 1
            while cur != 3 and cur not in visited:
                visited.add(cur)
                cur, width = chain[cur], 2*width
            require(width <= 8, "alias argument growth")
            cursor = root
            for _ in nodes:
                if cursor != 3:
                    cursor = chain[cursor]
            require(cur == 3 if cursor == 3 else cur in visited, "alias chain")
    print("  DFS vs transitive closure: 512 graphs, alias lookups: 256")
    n, seen, pending, frames = z.Ints("n seen pending frames")
    rank = 2*(n-seen) + pending + frames
    mutation("graphs.alias_progress", lambda r: z.And(r >= 0, r < rank),
             2*(n-seen-1) + pending + frames+1,
             2*(n-seen) + pending + frames+1,
             n > seen, seen >= 0, pending >= 0, frames >= 0)
    prove("graphs.consume", z.And(rank-1 >= 0, rank-1 < rank),
          n >= seen, seen >= 0, pending >= 0, frames >= 0, pending+frames > 0)


def sub(a, b):
    # Structural model of a nominal hierarchy embedded into finite sets:
    # a type denotes the set of its possible inhabitant tags.
    return a & ~b == 0


def variance():
    a, b, c, x, y, r = z.BitVecs("argA argB argC retA retB retC", 5)
    fn = lambda p, q, u, v: z.And(sub(u, p), sub(q, v))
    valid = fn(a, x, b, y)
    mutation("variance.function_domain", lambda ok: z.Implies(ok, sub(b, a)),
             valid, z.And(sub(a, b), sub(x, y)))
    mutation("variance.function_range", lambda ok: z.Implies(ok, sub(x, y)),
             valid, z.And(sub(b, a), sub(y, x)))
    prove("variance.transitive", fn(a, x, c, r), valid, fn(b, y, c, r))
    prove("variance.tuple", z.And(sub(a, c), sub(x, r)),
          sub(a, b), sub(b, c), sub(x, y), sub(y, r))
    # Canonical types of the same nominal generic, with equal ABI and modes.
    mutation("variance.nominal", lambda ok: ok == (a == b),
             z.And(sub(a, b), sub(b, a)), sub(a, b))
    # A non-class implementation edge requires boxing, disabled inside tuples.
    ordinary, boxing = z.Bools("ordinary needsBox")
    relation = lambda allow: z.Or(ordinary, z.And(boxing, allow))
    mutation("variance.no_implicit_box", lambda ok: z.Implies(ok, ordinary),
             relation(False), relation(True))


def bounds():
    # Inherited bound R<A> in B's signature. A nominal R argument cannot
    # be widened. 'implements' encodes the actual R arguments supported by B.
    a, arg, b, u, v = z.BitVecs("actualA implementedRArg actualB ub1 ub2", 4)
    arity = z.Int("supplied")
    eligible = z.And(arity == 2, sub(b, u), sub(b, v), arg == a)
    mutation("bounds.all_upper", lambda ok: z.Implies(ok, sub(b, u & v)),
             eligible, z.And(arity == 2, z.Or(sub(b, u), sub(b, v)), a == arg))
    mutation("bounds.substitute", lambda ok: z.Implies(ok, arg == a),
             eligible, z.And(arity == 2, sub(b, u), sub(b, v)))
    prove("bounds.intersection", eligible == z.And(arity == 2, sub(b, u & v), arg == a))
    # Ch. 9 upper-bound declarations can induce further obligations:
    # B <: R<A>, R<T> where T <: I. Substitute the actual A in I's check.
    iface = z.BitVec("I", 4)
    mutation("bounds.induced", lambda ok: z.Implies(ok, sub(a, iface)),
             z.And(eligible, sub(a, iface)), eligible)
    # The diagnostic overload uses SameTy on syntax nodes, losing position.
    first, second, interface = z.BitVecs("actual0 actual1 I_bound", 3)
    chosen = z.If(first == second, 0, 1)
    gap("D1.argument_span", first == second, second == 1, interface == 2, z.Not(sub(second, interface)), chosen != 1)
    # Clone each upper-bound set before simultaneous substitution. Group
    # same-kind targets by declaration without losing supporting upper bounds.
    for args in product(range(3), repeat=2):
        original = [{("I", 0), ("I", 1)}, {("J", 0)}]
        clone = [s.copy() for s in original]
        for s in clone:
            mapped = {(k, args[i]) for k, i in s}
            s.clear()
            s.update(mapped)
        require(clone == [{("I", x) for x in args}, {("J", args[0])}]
                and original[0] == {("I", 0), ("I", 1)}, "inherited signature mutation")
        sources = [(bound, "method" if bound[0] == "I" else "property", 7)
                   for group in clone for bound in group]
        by_decl = {}
        for ub, kind, target in sources:
            if kind == "method":
                by_decl.setdefault(target, []).append(ub)
        require(set(by_decl[7]) == clone[0], "upper bound lookup")
    for targets in product((0, 1, 2), repeat=3):
        unique = list(dict.fromkeys(targets))
        variables = [t for t in unique if t != 2]  # two variable ctors and one function
        for argc, satisfies in product((1, 2, 3), (False, True)):
            accepted = len(variables) <= 1 and argc == 2 and satisfies
            require(accepted == (not {0, 1} <= set(targets) and argc == 2 and satisfies),
                    "enum sugar ambiguity or instantiation")


def schedule(deps):
    """Process the acyclic part of the constraint graph in zero-indegree batches."""
    rest = set(range(len(deps)))
    order = []
    while rest:
        batch = sorted(x for x in rest if not (deps[x] & rest))
        if not batch:
            break
        rest.difference_update(batch)
        order.extend(batch)
    return order, rest


def solve():
    # X and Y range over the four nodes of a diamond. Check a concrete
    # lower bound, an upper bound, and X <: Y. A back edge adds Y <: X.
    # Enumerate residual cyclic blocks jointly as a specification oracle.
    domain = range(4)
    total = 0
    for lo, hi, cycle in product(domain, domain, (False, True)):
        order, rest = schedule([{1} if cycle else set(), {0}])
        require((not rest and order == [0, 1]) or (cycle and rest == {0, 1}), "topology")
        states = [{}]
        for group in [[i] for i in order] + ([sorted(rest)] if rest else []):
            new = []
            for env in states:
                for values in product(domain, repeat=len(group)):
                    ext = env.copy()
                    ext.update(zip(group, values))
                    if 0 in ext and not sub(lo, ext[0]):
                        continue
                    if 1 in ext and not sub(ext[1], hi):
                        continue
                    if len(ext) == 2 and (not sub(ext[0], ext[1]) or
                                          (cycle and not sub(ext[1], ext[0]))):
                        continue
                    new.append(ext)
            states = new
        got = {(s[0], s[1]) for s in states}
        # Independent order table, without the subtype bit operation.
        supers = ({0, 1, 2, 3}, {1, 3}, {2, 3}, {3})
        expected = {(x, y) for x, y in product(domain, repeat=2)
                    if x in supers[lo] and y in supers[x] and hi in supers[y]
                    and (not cycle or x == y)}
        require(got == expected, ("solver", lo, hi, cycle, got))
        total += len(got)
    print("  Constraint systems: 32, satisfying substitutions:", total)
    lo, hi, x, y = z.BitVecs("lower upper X Y", 6)
    constraints = z.And(sub(lo, x), sub(x, y), sub(y, hi))
    prove("solve.interval_sound", sub(lo, hi), constraints)
    prove("solve.interval_complete", z.substitute(constraints, (x, lo), (y, hi)), sub(lo, hi))
    # Candidate trials are isolated. Restore all four constraint components
    # after each trial and replay only a unique winner in the enclosing scope.
    initial = z.BitVec("committed", 16)
    a, b, c = z.BitVecs("trial0 trial1 trial2", 16)
    ok = z.Bools("ok0 ok1 ok2")
    count = z.Sum([z.If(p, 1, 0) for p in ok])
    saved = z.Concat(*(z.Extract(i+3, i, initial) for i in (12, 8, 4, 0)))
    last = saved
    for success, delta in zip(ok, (a, b, c)):
        last = z.If(success, saved | delta, last)
    final = z.If(count == 1, last, saved)
    mutation("solve.ambiguous_rollback", lambda result: z.Implies(count != 1, result == initial),
             final, last)
    prove("solve.unique_commit", z.And(*[z.Implies(p, final == initial | delta)
                                         for p, delta in zip(ok, (a, b, c))]), count == 1)
    # Scope creation allocates fresh variables per formal, even if two
    # actuals are equal. Closing the inner frame restores outer bindings.
    for actuals in product(domain, repeat=2):
        frames = [{0: 9}]
        ref = {i: i+1 for i in range(2)}
        frames.append({ref[i]: t for i, t in enumerate(actuals)})
        require(len(frames[-1]) == 2 and tuple(frames[-1][ref[i]] for i in range(2)) == actuals,
                "fresh substitution")
        frames.pop()
        require(frames == [{0: 9}], "scope leaked")
    # Read the production query and check the exact finite candidate universe.
    search = (REPO / "packages/sema/src/Search.cj").read_text()
    body = search.split("func GetGenericCandidates(", 1)[1].split("}", 1)[0]
    kinds = re.findall(r"ast_kind : (\w+)_decl", body)
    require(set(kinds) == {"class", "interface", "struct", "enum", "func", "extend", "builtin"}
            and "SearchOrder.POS_ASC" in body, "candidate enumeration")


def cache():
    correct, ideal, quest, placeholder = z.Bools("correct ideal quest placeholder")
    cachable = z.And(correct, z.Not(placeholder), z.Not(quest))
    unresolved = z.Or(ideal, quest)
    mutation("cache.signature", lambda hit: z.Implies(hit, z.Not(quest)),
             cachable, z.And(correct, z.Not(placeholder)))
    prove("cache.final_type", z.Not(z.Or(ideal, quest, placeholder)), cachable, z.Not(unresolved))
    # Read the two predicates independently to detect drift between passes.
    for path, name in (("TypeCheckExpr/PostTypeCheckInvariants", "hasUnresolvedInvariantTypeVars"),
                       ("GenericInstantiation/ValidateBoxStatus", "hasUnresolvedValidatorTypeVars")):
        body = (REPO / ("packages/sema/src/" + path + ".cj")).read_text().split("func " + name, 1)[1]
        require(re.search(r"return (\w+)\.HasIdealTy\(\) \|\| \1\.HasQuestTy\(\)", body.split("}", 1)[0]),
                "unexpected unresolved predicate " + path)
    # Ensure both key constructors supply the same four components.
    text = (REPO / "packages/sema/src/TypeCheckExpr/TypeCheckCache.cj").read_text()
    for method, arg in (("Syn", "target"), ("Chk", "Some(target)")):
        body = text.split("func GetCacheKeyFor" + method + "(", 1)[1].split("}", 1)[0]
        require(f"CacheKey({arg}, IsNodeDesugared(node), GetDiagCacheKey())" in body and
                "key.expectedMode = ExpectedCacheMode(node)" in body, "cache key fields")
    # For a fixed node, expected target, desugaring, diagnostic context and mode
    # all affect the cache key. Equality is structural, independent of hash.
    # Omit each key component in turn. All four omissions lead to a
    # collision between distinct checking contexts.
    keys = list(product((None, "A", "B"), (0, 1), (0, 1), (None, "local", "shared")))
    for i in range(4):
        projected = {k[:i] + k[i+1:] for k in keys}
        require(len(projected) < len(set(keys)), ("redundant key component", i))
    mode0, mode1, t0, t1 = z.Ints("mode0 mode1 target0 target1")
    mutation("cache.expected_mode", lambda hit: z.Implies(hit, mode0 == mode1),
             z.And(t0 == t1, mode0 == mode1), t0 == t1)


def main():
    models = (matrix, lowering, operands, flow, constructors, constants, graphs, variance, bounds, solve, cache)
    check_anchors(models)
    for model in models:
        print("MODEL", model.__name__)
        model()
    require(len(rejected) >= 6 and rejected <= proofs, "mutation controls")
    require(all(any(p.startswith(m.__name__ + ".") for p in proofs) for m in models),
            "missing model proof")
    require(gaps == {"C1.write", "C1.increment", "G1.tuple_guard", "D1.argument_span"}, "discrepancies")
    print(f"PASS: {len(proofs)} nonvacuous SMT proofs, {len(rejected)} rejected mutants, "
          f"{len(gaps)} discrepancy witnesses, {len(models)} model groups")


if __name__ == "__main__":
    main()
