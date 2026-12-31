#!/usr/bin/env python3
"""Two inclusions between Chapter 14 relations and executable reference models."""
from z3 import (And, Array, Bool, Bools, If, Implies, Int,
                Ints, IntSort, Not, Or, Select, Solver, Sum, get_version_string,
                sat, unsat)


def query(label, expected, *constraints):
    s = Solver()
    s.set(timeout=15000)
    s.add(*constraints)
    result = s.check()
    if result != expected:
        detail = s.model() if result == sat else s.reason_unknown()
        raise RuntimeError(f"{label} expected {expected}, got {result} {detail}")


def prove(label, domain, spec, machine, too_lax, too_strict):
    """Counterexample queries. Mutants must have a witness in the SAME domain."""
    for name, left, right in (("Soundness", machine, spec), ("Completeness", spec, machine)):
        query(f"{label} {name}", unsat, domain, left, Not(right))
    query(label + " legal witness", sat, domain, spec, machine)
    query(label + " rejection witness", sat, domain, Not(spec), Not(machine))
    query(label + " unsound mutant", sat, domain, too_lax, Not(spec))
    query(label + " incomplete mutant", sat, domain, spec, Not(too_strict))
    print(f"[Z3] {label}  Soundness UNSAT  Completeness UNSAT  witnesses + mutants SAT")


def member(x, values):
    return Or(*[x == v for v in values])


def interpolation():
    # §14.1:56-58, §14.1.1. E denotes a complete nonempty expression.
    # Test the introducer, grouping inside the hole and its exact closing boundary.
    pad, short, dollar, lp, rp, expr, junk = range(7)
    xs = [Int(f"h{i}") for i in range(8)]
    inside, converts = Bools("in_quote implements_ToTokens")
    domain = And(*[And(x >= 0, x <= junk) for x in xs])
    def word(seq):
        return And(*[x == v for x, v in zip(xs, seq + [pad]*(len(xs)-len(seq)))])
    grammar = Or(word([short]), *[word([dollar]+[lp]*n+[expr]+[rp]*n) for n in range(1, 4)])
    spec = And(inside, converts, grammar)

    # Operational scanner with a counter. Padding may only follow completion.
    start, opens, closes, done, error = range(5)
    phase, depth = start, 0
    for x in xs:
        push = And(phase == opens, x == lp)
        pop = And(phase == closes, x == rp)
        phase = If(phase == start, If(x == short, done, If(x == dollar, opens, error)),
                If(push, opens,
                If(And(phase == opens, x == expr, depth > 0), closes,
                If(pop, If(depth == 1, done, closes),
                If(And(phase == done, x == pad), done, error)))))
        depth = depth + If(push, 1, If(pop, -1, 0))
    syntax = And(phase == done, depth == 0, inside)
    machine = And(syntax, converts)
    prove("§14.1.1 interpolation delimiters and ToTokens", domain, spec, machine,
          syntax, And(machine, xs[0] != short))


def token_stream():
    # §14.1 and §14.2.2. Scan one delimited body, excluding its wrapper.
    # A hole has already passed the grammar above or is classified as bad.
    (text, lp, rp, lb, rb, at, dollar, slash, hole, bad, head, comment,
     nl, separator, terminator, eager) = range(16)
    mode = Int("mode")
    quote, attr = mode == 0, mode == 2  # mode 1 is parenthesized macro input
    xs = [Int(f"t{i}") for i in range(5)]
    domain = And(mode >= 0, mode <= 2, *[And(x >= text, x <= eager) for x in xs],
                 *[Implies(member(x, [hole, bad, eager]), quote) for x in xs])
    left, right = If(attr, lb, lp), If(attr, rb, rp)
    # Declarative prefix counts. A slash must introduce an allowed escape.
    kept, clauses, opens, closes = [], [], [], []
    for i, x in enumerate(xs):
        prev = xs[i-1] if i else text
        after = xs[i+1] if i+1 < len(xs) else text
        escaped = prev == slash
        clauses += [Implies(x == slash, Or(after == at, after == left, after == right,
                                            And(quote, after == dollar))),
                    Implies(Or(x == at, And(quote, x == dollar)), escaped),
                    x != bad, x != eager, Implies(attr, x != head)]
        kept.append(Not(member(x, [comment, nl, terminator, slash])))
        opens.append(If(And(Not(escaped), x == left), 1, 0))
        closes.append(If(And(Not(escaped), x == right), 1, 0))
        clauses.append(Sum(opens) >= Sum(closes))
    spec = And(*clauses, Or(*kept), Sum(opens) == Sum(closes))

    pending, seen, depth = False, False, 0
    guards = []
    for x in xs:
        opening = If(attr, x == lb, x == lp)
        closing = If(attr, x == rb, x == rp)
        guards.append(If(pending, Or(opening, closing, x == at, And(x == dollar, quote)),
                         And(x != at, Or(Not(quote), x != dollar), x != eager, x != bad,
                             Not(And(attr, x == head)))))
        depth = depth + If(pending, 0, If(opening, 1, If(closing, -1, 0)))
        guards.append(depth >= 0)
        pending = And(Not(pending), x == slash)
        seen = Or(seen, And(Not(pending), x != nl, x != terminator, x != comment))
    complete = And(*guards, Not(pending), depth == 0)
    machine = And(complete, seen)
    prove("§14.1/14.2.2 quote, input and attribute escapes", domain, spec, machine,
          complete, And(machine, Not(member(slash, xs))))


def token_output():
    # §14.1.2. Determine the observable length and token at ANY in-range
    # index. Token ids stand for (kind, spelling). Each expansion can have
    # arbitrary size, including zero. A call head is an ordinary token here.
    literal, escaped, call, sep, hole, comment, nl, end = range(8)
    k, spelling, payload_len, n, pos, token = Ints("kind spelling payload_len n pos token")
    payload = Array("payload", IntSort(), IntSort())
    domain = And(k >= 0, k <= end, payload_len >= 0, pos >= 0)
    spec = Or(And(member(k, [literal, escaped, call, sep]), n == 1,
                  Implies(pos == 0, token == spelling)),
              And(k == hole, n == payload_len, Implies(pos < n, token == payload[pos])),
              And(member(k, [comment, nl, end]), n == 0))
    size = If(k > hole, 0, If(k == hole, payload_len, 1))
    value = If(k == hole, Select(payload, pos), spelling)
    machine = And(n == size, Or(pos >= size, token == value))
    prove("§14.1.2 token preservation and deferred calls", domain, spec, machine,
          Or(machine, And(k == sep, n == 0)), And(machine, k != call))

    # Declarative contiguous slices versus an append fold, with no bound on
    # the number of tokens contributed by each of three adjacent parts.
    a, b, c = Ints("a b c")
    chunks = [Array(x, IntSort(), IntSort()) for x in ("A", "B", "C")]
    domain = And(a >= 0, b >= 0, c >= 0, pos >= 0)
    spec = And(n == a+b+c,
               Implies(pos < a, token == chunks[0][pos]),
               Implies(And(a <= pos, pos < a+b), token == chunks[1][pos-a]),
               Implies(And(a+b <= pos, pos < n), token == chunks[2][pos-a-b]))
    def fold(order):
        length, current = 0, 0
        for i in order:
            current = If(pos < length, current, chunks[i][pos-length])
            length = length + [a, b, c][i]
        return And(n == length, Implies(pos < length, token == current))
    prove("§14.1.2 ordered concatenation", domain, spec, fold([0, 1, 2]),
          fold([0, 2, 1]), fold([0, 2]))


def expansion():
    # §14.2.2:697-713. No total order. Input and generated edges are
    # independently symbolic. Time slots allow unrelated calls to overlap.
    nodes = range(4)
    start = [Int(f"begin{i}") for i in nodes]
    finish = [Int(f"end{i}") for i in nodes]
    arg = {(i,j): Bool(f"arg{i}_{j}") for i in nodes for j in nodes if i != j}
    gen = {(i,j): Bool(f"gen{i}_{j}") for i, j in arg}
    domain = And(*[And(0 <= start[i], start[i] <= finish[i], finish[i] <= 6) for i in nodes])
    spec = And(*[And(Implies(arg[i,j], finish[j] < start[i]),
                     Implies(gen[i,j], finish[i] < start[j])) for i,j in arg])
    # Sweep the clock. Check each frontier against previously completed calls.
    def schedule(ignore_generated=False):
        done = [False]*4
        guards = []
        for tick in range(7):
            for i in nodes:
                blocked = [And(Not(done[j]), Or(arg[i,j], False if ignore_generated else gen[j,i]))
                           for j in nodes if j != i]
                guards.append(Implies(start[i] == tick, Not(Or(*blocked))))
            done = [Or(done[j], finish[j] == tick) for j in nodes]
        return And(*guards)
    machine = schedule()
    prove("§14.2.2/14.2.5 nested and generated expansion", domain, spec, machine,
          schedule(True), And(machine, finish[0] < start[1]))
    query("two parallel children, parent and generated call", sat, domain, machine,
          arg[2,0], arg[2,1], gen[2,3], start[0] == start[1], finish[0] > start[1])


def packages():
    # §14.2.1 and §14.2.4. The result type includes the implicit Tokens default.
    mp, macro, public, top, attr, typed, returns, duplicate, other_attr = Bools(
        "mp macro public top attr typed returns duplicate other_attr")
    count = Int("arity")
    spec = And(Implies(macro, And(top, public, mp, typed, returns,
                                  count == If(attr, 2, 1),
                                  Implies(duplicate, attr != other_attr))),
               Implies(And(mp, public), macro))
    sig = And(count >= 1, count <= 2, (count == 2) == attr, typed, returns,
              Not(And(duplicate, attr == other_attr)))
    machine = If(macro, And(mp, public, top, sig), Not(And(public, mp)))
    prove("§14.2.1/14.2.4 visibility, signatures and overloads", count >= 0, spec, machine,
          If(macro, machine, True), And(machine, Not(And(macro, duplicate))))

    target, export, accessible = Bools("targetMP reexport accessible")
    spec = And(accessible, Implies(And(export, target), mp),
               Implies(And(export, mp), target))
    machine = If(accessible, If(export, mp == target, True), False)
    prove("§14.2.4 imports and re-exports", True, spec, machine,
          And(accessible, Implies(And(export, target), mp)), And(machine, Not(export)))

    same, imported, cycle, recursive, quoted, prior, call_attr = Bools(
        "same imported cycle recursive quoted prior call_attr")
    spec = And(attr == call_attr, Not(cycle),
               Or(And(recursive, same, quoted), And(Not(recursive), Not(same), imported, prior)))
    machine = And(Not(cycle), If(same, And(quoted, recursive),
                                And(imported, prior, Not(recursive))),
                  If(call_attr, attr, Not(attr)))
    prove("§14.2.4–6 invocation visibility and recursion", True, spec, machine,
          Or(machine, And(same, Not(recursive), imported)), And(machine, Not(recursive)))


def context():
    # §14.2.5. Observer queries about a call with up to three ancestors.
    # The call itself is excluded even when an ancestor has the same name.
    names = Ints("current parent grandparent ancestor")
    depth, requested = Ints("depth requested")
    must_match, inside, thrown = Bools("asserting inside thrown")
    domain = And(depth >= 0, depth <= 3)
    found = Or(*[And(depth >= i, requested == names[i]) for i in range(1, 4)])
    spec = And(inside == found, thrown == And(must_match, Not(found)))
    def walk(first, last):
        hit = False
        for i in range(last, first-1, -1):
            hit = If(And(i <= depth, names[i] == requested), True, hit)
        return And(inside == hit, thrown == If(hit, False, must_match))
    prove("§14.2.5 InsideParentContext and AssertParentContext", domain,
          spec, walk(1, 3), walk(0, 3), walk(1, 1))

    # One independent message per sending child, observable by membership
    # and either key. Siblings may have equal names and different values.
    children = range(3)
    sender = [Int(f"sender{i}") for i in children]
    sent = [Bool(f"sent{i}") for i in children]
    items = [[Int(f"item{i}_{j}") for j in (0, 1)] for i in children]
    visible = [Bool(f"visible{i}") for i in children]
    child, key, value = Ints("child key value")
    domain = And(0 <= child, child < 3, 0 <= key, key <= 1)
    spec = And(*[And(visible[i] == And(sent[i], sender[i] == requested),
                     *[Implies(And(visible[i], child == i, key == j), value == items[i][j])
                       for j in (0, 1)]) for i in children])
    def receive(unfiltered=False, drop_last=False):
        result = []
        for i in children:
            include = And(sent[i], Or(unfiltered, sender[i] == requested),
                          not (drop_last and i == 2))
            lookup = If(key == 0, items[i][0], items[i][1])
            result.append(If(include, And(visible[i], Or(child != i, lookup == value)),
                             Not(visible[i])))
        return And(*result)
    prove("§14.2.5 SetItem and GetChildMessages", domain, spec, receive(),
          receive(unfiltered=True), receive(drop_last=True))


def import_graph():
    # §14.2.6. Three packages, including self-edges and indirect imports.
    nodes = range(3)
    edges = {(i,j): Bool(f"imports{i}_{j}") for i in nodes for j in nodes}
    # Acyclic iff the transitive closure has an empty diagonal.
    reach = edges.copy()
    for k in nodes:
        reach = {(i,j): Or(reach[i,j], And(reach[i,k], reach[k,j])) for i,j in edges}
    spec = And(*[Not(reach[i,i]) for i in nodes])
    # Successive build frontiers. A package needs all dependencies built.
    built = [False]*3
    for _ in nodes:
        built = [And(*[Implies(edges[i,j], built[j]) for j in nodes]) for i in nodes]
    machine = And(*built)
    pairwise = And(*[Not(And(edges[i,j], edges[j,i])) for i,j in edges])
    prove("§14.2.6 acyclic macro imports", True, spec, machine,
          pairwise, And(machine, Not(edges[0,1])))


def main():
    print(f"[Z3] {get_version_string()} timeout=15000 ms per query")
    interpolation()
    token_stream()
    token_output()
    expansion()
    packages()
    import_graph()
    context()


if __name__ == "__main__":
    main()
