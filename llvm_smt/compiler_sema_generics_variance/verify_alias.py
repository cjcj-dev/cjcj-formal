"""Type-alias cycles and expansion. The source has no depth or size cap, so none is modelled:
termination rests on IN_REFERENCE_CYCLE marks, and output size is not bounded (finding F4)."""
import itertools

from harness import concrete, concrete_control, find, prove, z3
from z3 import And, Bools, If, Implies, Ints, Not, Or


def marking():
    """An alias DFS gives each declaration an entry time d and an exit time f."""
    du, fu, dv, fv = Ints("du fu dv fv")
    mu, mv = Bools("mu mv")
    nested = [du < fu, dv < fv, Or(fu < dv, fv < du, And(dv < du, fu < fv), And(du < dv, fv < fu),
                                   And(du == dv, fu == fv))]
    walked = [dv < fu]                                      # the edge u -> v is taken before u exits
    back = And(dv <= du, fu <= fv)                          # v is VISITING: ConstructDiagInfoForCycle
    marks = [Implies(back, And(mu, mv))]
    dfs = nested + walked + marks
    prove("alias.unmarked-edge-lowers-rank", dfs + [Not(mu), Not(mv)], fv < fu,
          {"cycle-not-marked": nested + walked + [Not(mu), Not(mv)],
           "edge-from-marked-alias": dfs})

    # expandAlias: expand the arguments, instantiate the body, expand the result again.
    body, args, rank, inst = Ints("body args rank inst")    # highest unmarked rank inside each type
    step = [body >= 0, args >= 0, rank > 0, inst == If(body > args, body, args)]
    prove("alias.re-expansion-decreases", step + [body < rank, args == 0], And(inst < rank, inst >= 0),
          {"self-reference-not-marked": step + [body <= rank, args == 0],
           "arguments-not-expanded-first": step + [body < rank]})


def dfs_marks(n, edges):
    """TypeCheck.cj CheckTypeAliasCycleForOneDecl and ConstructDiagInfoForCycle."""
    state, marked, path = [0] * n, set(), []

    def visit(u):
        if state[u] == 2:
            return
        if state[u] == 1:
            marked.update(path[path.index(u):])
            return
        state[u] = 1
        path.append(u)
        for v in range(n):
            if edges >> (u * n + v) & 1:
                visit(v)
        path.pop()
        state[u] = 2

    for u in range(n):
        visit(u)
    return marked


def acyclic_without(n, edges, removed):
    left = set(range(n)) - removed
    while left:
        sink = next((u for u in left if not any(edges >> (u * n + v) & 1 for v in left)), None)
        if sink is None:
            return False
        left.remove(sink)
    return True


def marking_executed():
    graphs = [(n, e) for n in (1, 2, 3) for e in range(1 << n * n)] + [(4, e) for e in range(1 << 16)]
    bad = [g for g in graphs if not acyclic_without(*g, dfs_marks(*g))]
    concrete("alias.every-cycle-has-a-mark", not bad, f"{len(graphs)} alias graphs, {len(bad)} unmarked cycles")
    unmarked = sum(not acyclic_without(n, e, set()) for n, e in graphs)
    concrete_control("alias.every-cycle-has-a-mark / no-marking", unmarked > 0, f"{unmarked} graphs would not terminate")
    # Not a defect: A->B, A->C, B->A, C->B leaves C unmarked, although C is on a cycle.
    edges = sum(1 << (u * 3 + v) for u, v in ((0, 1), (0, 2), (1, 0), (2, 1)))
    concrete_control("alias.every-cycle-has-a-mark / every-member-is-marked", dfs_marks(3, edges) == {0, 1}, "C is unmarked")


def expand(term, aliases, memo, stats):
    """substituteAlias and expandAlias on hash-consed terms. ('T',) is the single parameter."""
    if memo is not None and term in memo:
        return memo[term]
    stats["calls"] += 1
    args = tuple(expand(a, aliases, memo, stats) for a in term[1:])
    if term[0] in aliases:
        result = instantiate(aliases[term[0]], args[0] if args else None)
        if any(name in aliases for name in names(result)):
            result = expand(result, aliases, memo, stats)
    else:
        result = (term[0],) + args
    if memo is not None:
        memo[term] = result
    return result


def instantiate(term, arg):
    return arg if term == ("T",) else (term[0],) + tuple(instantiate(a, arg) for a in term[1:])


def names(term):
    seen, todo = set(), [term]
    while todo:
        t = todo.pop()
        seen.add(t[0])
        todo += t[1:]
    return seen


def depth(term):
    return 1 + max(map(depth, term[1:]), default=0)


def growth():
    # type P_k = (P_{k-1}, P_{k-1}): the per-call memo makes work linear in the chain length.
    k, before, after = Ints("k before after")
    ih = [k >= 1, before >= 0, before <= 2 * k]
    prove("alias.shared-pair-work-is-linear", ih + [after == before + 2], after <= 2 * (k + 1),
          {"no-memo": ih + [after == 2 * before + 2]})
    pairs = {f"P{i}": ("Tuple", (f"P{i-1}",), (f"P{i-1}",)) for i in range(1, 13)}
    pairs["P0"] = ("Int64",)
    work = []
    for memo in ({}, None):
        stats = {"calls": 0}
        expand(("P12",), pairs, memo, stats)
        work.append(stats["calls"])
    concrete("alias.shared-pair-work-executed", work[0] <= 40, f"{work[0]} expansions for 12 aliases")
    concrete_control("alias.shared-pair-work-executed / no-memo", work[1] > 4096, f"{work[1]} expansions")

    # type A_k<T> = A_{k-1}<A_{k-1}<T>>: acyclic, yet the result itself is 2^(k-1) levels deep.
    d, dn, p = Ints("d dn p")
    prove("alias.nested-chain-depth-doubles", [p >= 1, d >= p, dn == d + d], dn >= 2 * p,
          {"argument-not-nested": [p >= 1, d >= p, dn == d + 1]})
    nested = {f"A{i}": (f"A{i-1}", (f"A{i-1}", ("T",))) for i in range(2, 10)}
    nested["A1"] = ("Array", ("T",))
    got = [depth(expand((f"A{i}", ("Int64",)), nested, {}, {"calls": 0})) - 1 for i in range(1, 10)]
    concrete("alias.nested-chain-executed", got == [2 ** i for i in range(9)], f"depths {got}")
    concrete_control("alias.nested-chain-executed / linear-growth-claim", got[-1] > 2 * len(got), f"{got[-1]} levels")
    levels = [z3.Int(f"l{i}") for i in range(1, 21)]
    find("F4.alias-expansion-size-is-unbounded",
         [levels[0] == 1] + [b == a + a for a, b in zip(levels, levels[1:])] + [levels[-1] > 500000],
         "TypeManager.cj:3854 instantiates without a depth or size cap; 20 acyclic aliases give over "
         "500000 levels (repro/gen_alias_chain.py)")


def run():
    marking()
    marking_executed()
    growth()
