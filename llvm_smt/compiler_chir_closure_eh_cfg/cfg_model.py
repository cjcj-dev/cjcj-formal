"""Exception CFGs over symbolic edge matrices. Reachability is unrolled to the block count, so it is exact."""
from harness import prove, z3


class Graph:
    def __init__(self, name, size, edge=None):
        self.n = size
        self.edge = edge or [[z3.Bool(f"{name}_{i}_{j}") for j in range(size)] for i in range(size)]

    def reach(self, entry, skip_edge=None, skip_node=None):
        """Bool per block: reachable from the symbolic entry without one edge or one block."""
        def ok(i):
            return z3.BoolVal(True) if skip_node is None else skip_node != i
        now = [z3.And(entry == i, ok(i)) for i in range(self.n)]
        for _ in range(self.n - 1):
            now = [z3.Or(now[j], z3.And(ok(j), z3.Or([
                z3.And(now[i], self.edge[i][j]) for i in range(self.n) if (i, j) != skip_edge])))
                for j in range(self.n)]
        return now

    def dom(self, entry, a, b):
        """True dominance between reachable blocks; the CHK tree answers false for unreachable ones."""
        return z3.And(self.reach(entry)[a], self.reach(entry)[b],
                      z3.BoolVal(True) if a == b else z3.Not(self.reach(entry, skip_node=a)[b]))


T, S, E, U, N = 0, 1, 2, 3, 5                    # throwing block, normal and exception successor, a use, block count
entry = z3.Int("entry")


def throwing_cfg():
    g = Graph("e", N)
    return g, [entry >= 0, entry < N] + [g.edge[T][j] == (j in (S, E)) for j in range(N)]


def live_outside_exception_edge():
    g, hyp = throwing_cfg()
    def rule(edge, target):
        # "the result is unavailable": some path reaches target without completing the instruction
        return g.reach(entry, skip_edge=edge)[target]
    bad = z3.Bool("undefined_at_pad")
    base = hyp + [g.reach(entry)[T]]
    prove("eh.result_not_live_on_exception_edge", base + [bad == rule((T, S), E)], bad, {
        "successors swapped": base + [bad == rule((T, E), E)],
        "pad reached only through the normal edge": hyp + [g.reach(entry)[T], bad == rule((T, S), S)]})


def edge_dominates(g, to, dup, entry_clause=True, flags=True, preds=True, single=True):
    """ArenaDominatorTree.EdgeDominates(T, to). dup: both successor slots of T name S."""
    rule = [g.edge[T][to]]
    if entry_clause:
        rule.append(entry != to)
    if flags:
        rule.append(z3.BoolVal(to != E))         # E carries ARENA_LANDING_PAD
    if preds:
        rule += [z3.Or(z3.Not(g.edge[p][to]), g.dom(entry, to, p)) for p in range(N) if p != T]
    if single:
        rule.append(z3.Not(dup) if to == S else z3.BoolVal(True))
    return z3.And(rule)


def edge_dominance():
    g, dup = Graph("d", N), z3.Bool("dup")
    base = [entry >= 0, entry < N, g.reach(entry)[T]]
    base += [g.edge[T][j] == {S: z3.BoolVal(True), E: z3.Not(dup)}.get(j, z3.BoolVal(False)) for j in range(N)]
    # With both slots on S the exception path enters S as well, so nothing is defined there.
    unavailable = z3.Or(g.reach(entry, skip_edge=(T, S))[U], z3.And(dup, g.reach(entry)[U]))

    def used(**weak):
        return base + [z3.Or([z3.And(edge_dominates(g, to, dup, **weak), g.dom(entry, to, U)) for to in (S, E)])]
    block_rule = base + [g.dom(entry, T, U)]
    prove("eh.edge_dominance_implies_defined", used(), z3.Not(unavailable), {
        "block dominance used instead": block_rule, "entry clause dropped": used(entry_clause=False),
        "landing-pad clause dropped": used(flags=False), "predecessor clause dropped": used(preds=False),
        "double edge accepted": used(single=False)})


def block_split():
    """InlineGroup turns a throwing op of block B into a TRY_* terminator and moves the suffix to block SUC."""
    B, H, SUC = 0, 1, 4
    old = Graph("o", 5)
    absent = [z3.Not(old.edge[i][SUC]) for i in range(5)] + [z3.Not(old.edge[SUC][j]) for j in range(5)]
    def split(suffix_moves=True):
        rows = [[old.edge[i][j] for j in range(5)] for i in range(5)]
        no, yes = z3.BoolVal(False), z3.BoolVal(True)
        rows[SUC] = [old.edge[B][j] if suffix_moves else no for j in range(5)]
        rows[B] = [no if suffix_moves else old.edge[B][j] for j in range(5)]
        rows[B][H], rows[B][SUC] = yes, yes
        return Graph("s", 5, rows)
    base = [entry >= 0, entry < SUC, old.dom(entry, B, 3)] + absent
    outside = old.reach(entry, skip_node=B)[H]   # the call block already had the handler edge
    ok = z3.Bool("split_defined")
    def case(graph, extra):
        return base + extra + [ok == z3.Not(graph.reach(entry, skip_edge=(B, SUC))[3])]
    prove("eh.block_split_preserves_dominance", case(split(), [outside]), ok, {
        "handler was private to the block": case(split(), []),
        "suffix terminator left behind": case(split(suffix_moves=False), [outside])})


def retarget():
    """A folded TRY_* becomes GOTO success: deleting an edge keeps dominance, adding one does not."""
    g = Graph("r", N)
    base = [entry >= 0, entry < N, g.edge[T][S], g.edge[T][E], g.dom(entry, 4, U)]
    def rewritten(target):
        rows = [list(r) for r in g.edge]
        rows[T] = [z3.BoolVal(j == target) for j in range(N)]
        return Graph("w", N, rows)
    ok = z3.Bool("still_dominated")
    def case(target):
        h = rewritten(target)
        return base + [ok == z3.Or(z3.Not(h.reach(entry)[U]), h.dom(entry, 4, U))]
    prove("eh.folded_terminator_keeps_dominance", case(S), ok, {"GOTO to a new target": case(U)})


def slot_facts():
    """TRY_APPLY of an initialiser: the slot fact holds on the normal edge only."""
    built, seen = z3.BitVecs("built seen", 8)
    normal = z3.Bool("normal")
    concrete = [z3.Implies(normal, seen == built)]   # a throwing constructor leaves arbitrary contents
    known, ok = z3.Bool("fact_known"), z3.Bool("fact_sound")
    claim = [ok == z3.Implies(known, seen == built)]
    prove("eh.initialized_slot_edge_facts", concrete + claim + [known == normal], ok,
          {"fact on both edges": concrete + claim + [known]})


def run():
    live_outside_exception_edge()
    edge_dominance()
    block_split()
    retarget()
    slot_facts()
