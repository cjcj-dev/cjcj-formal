"""Type argument synthesis: substitutions, termination, bounds and choice of the best solution."""
from itertools import product

from harness import find, prove, z3
from verify_overload import And, If, Implies, Not, Or, order, sub

N = 4


def at(values, index, default):
    out = default
    for i, v in enumerate(values):
        out = If(index == i, v, out)
    return out


def smallest(types, final_check=True, flipped=False):
    """JoinAndMeet.cj FindSmallestTy: one scan, None (-1) on incomparable types, then a check against all."""
    cur = z3.IntVal(-1)
    for t in types:
        down, up = sub(t, cur), sub(cur, t)
        if flipped:
            down, up = up, down
        cur = If(cur == -1, t, If(down, t, If(up, cur, -1)))
    return If(And([sub(cur, t) for t in types]), cur, -1) if final_check else cur


def compare_candidates(types, flipped=False):
    """LocalTypeArgumentSynthesis.cj:1281-1309 for one non-numeric type variable."""
    n = len(types)
    mark = [z3.BoolVal(True)] * n
    for i in range(n):
        for j in range(i + 1, n):
            active = And(mark[i], mark[j])
            worse, better = Not(sub(types[i], types[j])), And(sub(types[i], types[j]), Not(sub(types[j], types[i])))
            if flipped:
                worse, better = z3.BoolVal(False), Or(worse, better)
            mark[i], mark[j] = And(mark[i], Not(And(active, worse))), And(mark[j], Not(And(active, better)))
    return mark


def run():
    # Substitution. val[v][w]: the solution of v mentions w. used[v]: the type being rewritten mentions v.
    val = [[z3.Bool(f"val{v}{w}") for w in range(N)] for v in range(N)]
    solved = [z3.Bool(f"solved{v}") for v in range(N)]
    used = [z3.Bool(f"used{v}") for v in range(N)]
    once = [z3.Bool(f"once{v}") for v in range(N)]
    image = lambda src, w: Or([And(src[v], If(solved[v], val[v][w], z3.BoolVal(v == w))) for v in range(N)])
    apply_ = [once[w] == image(used, w) for w in range(N)]
    gate = [And(solved[v], *[Not(val[u][v]) for u in range(N)]) for v in range(N)]      # !HasUnsolvedTyVars
    self_only = [And(solved[v], Not(val[v][v])) for v in range(N)]
    changed = Or([And(once[w], solved[w]) for w in range(N)])
    prove("an accepted substitution is idempotent", apply_ + gate, Not(changed),
          {"occurs check dropped": apply_ + solved,
           "occurs check looks at the own variable only (T := [U], U := [T])": apply_ + self_only})

    # Variable chains: T := U, U := V ... nxt = N ends the walk
    nxt = [z3.Int(f"next{v}") for v in range(N)]
    rank = [z3.Int(f"rank{v}") for v in range(N)]
    walk = [z3.Int(f"walk{i}") for i in range(N + 1)]
    dom = [And(k >= 0, k <= N) for k in nxt] + [walk[0] >= 0, walk[0] < N]
    plain = [walk[i + 1] == at(nxt, walk[i], z3.IntVal(N)) for i in range(N)]
    guarded = [walk[i + 1] == If(Or([at(nxt, walk[i], z3.IntVal(N)) == walk[k] for k in range(i + 1)]), N,
                                 at(nxt, walk[i], z3.IntVal(N))) for i in range(N)]
    ranked = [Implies(nxt[v] < N, at(rank, nxt[v], z3.IntVal(0)) < rank[v]) for v in range(N)]
    prove("a chain of bound variables without a cycle ends within N steps", dom + plain + ranked, walk[N] == N,
          {"cyclic bounds": dom + plain})
    prove("the visited set ends a walk over a cyclic mapping", dom + guarded, walk[N] == N, {"no visited set": dom + plain})

    # Recursion of UnifyOne: (unseen memo pairs, size of the parameter, bound chain, size of the argument)
    old, new = z3.Ints("rem psize chain asize"), z3.Ints("rem2 psize2 chain2 asize2")
    nonneg = [k >= 0 for k in old + new]
    descend = And(new[0] == old[0], new[1] < old[1])
    climb = And(new[0] == old[0], new[1] == old[1], new[2] < old[2])
    split = And(new[0] == old[0], new[1] == old[1], new[2] == old[2], new[3] < old[3])
    smaller = Or([And(*[new[k] == old[k] for k in range(i)], new[i] < old[i]) for i in range(4)])
    prove("every recursive unification step lowers a well-founded measure",
          nonneg + [Or(descend, climb, split, new[0] == old[0] - 1)], smaller,
          {"placeholder step without memo.Add": nonneg + [Or(descend, climb, split, new[0] == old[0])],
           "cyclic upper bounds": nonneg + [Or(descend, split, And(new[0] == old[0], new[1] == old[1]))]})

    # TopoOnce: dep[v][w]: the constraint of v mentions w
    dep = [[z3.Bool(f"dep{v}{w}") for w in range(N)] for v in range(N)]
    acyclic = [Implies(dep[v][w], rank[w] < rank[v]) for v, w in product(range(N), repeat=2)]
    ready = Or([And(Not(solved[v]), *[Or(solved[w], Not(dep[v][w])) for w in range(N)]) for v in range(N)])
    prove("an acyclic constraint graph always has a variable ready to solve", acyclic + [Not(And(solved))], ready,
          {"cyclic graph": [Not(And(solved))]})

    # Bounds
    l0, l1, u0, u1, j, m = z3.Ints("l0 l1 u0 u1 join meet")
    types = [l0, l1, u0, u1, j, m]
    closure = [sub(l, u) for l, u in product((l0, l1), (u0, u1))]
    join = [sub(l0, j), sub(l1, j)] + [Implies(And(sub(l0, u), sub(l1, u)), sub(j, u)) for u in (u0, u1)]
    meet = [sub(m, u0), sub(m, u1)] + [Implies(And(sub(l, u0), sub(l, u1)), sub(l, m)) for l in (l0, l1)]
    prove("the join of the lower bounds respects every upper bound", order(types) + join + closure, And(sub(j, u0), sub(j, u1)),
          {"one lower/upper pair not unified": order(types) + join + closure[1:]})
    prove("the meet of the upper bounds respects every lower bound", order(types) + meet + closure, And(sub(l0, m), sub(l1, m)),
          {"one lower/upper pair not unified": order(types) + meet + closure[1:]})
    both = join + meet + [Implies(And(sub(l0, m), sub(l1, m)), sub(j, m))]
    prove("consistent bounds leave a non-empty interval", order(types) + both + closure, sub(j, m),
          {"one lower/upper pair not unified": order(types) + both + closure[1:]})

    # FindSmallestTy
    ts = [z3.Int(f"t{i}") for i in range(N)]
    res = z3.Int("res")
    world = order(ts) + [t >= 0 for t in ts]
    least = [And([sub(s, t) for t in ts]) for s in ts]
    prove("FindSmallestTy only returns a lower bound of all types", world + [res == smallest(ts)],
          Implies(res != -1, And([sub(res, t) for t in ts])), {"no final check": world + [res == smallest(ts, final_check=False)]})
    prove("FindSmallestTy returns the least type whenever there is one", world + [res == smallest(ts)],
          And([Implies(p, res == t) for p, t in zip(least, ts)]),
          {"scan keeps the larger type": world + [res == smallest(ts, flipped=True)]})

    # GetBestSolution
    keep = [z3.Bool(f"keep{i}") for i in range(N)]
    distinct = [z3.Distinct(ts)]
    scan = [p == q for p, q in zip(keep, compare_candidates(ts))]
    flipped = [p == q for p, q in zip(keep, compare_candidates(ts, flipped=True))]
    only = And([Implies(least[k], And(keep[k], *[Not(keep[i]) for i in range(N) if i != k])) for k in range(N)])
    prove("CompareCandidates selects the least solution whenever there is one", world + distinct + scan, only,
          {"incomparable types drop the later solution": world + distinct + flipped})
    a, b = ts[:2]
    first, second = compare_candidates([a, b]), compare_candidates([b, a])
    find("F2 packages/sema/src/LocalTypeArgumentSynthesis.cj:1299",
         world + distinct + [Not(sub(a, b)), Not(sub(b, a)), And(Not(first[0]), first[1]), And(Not(second[0]), second[1])],
         "of two incomparable solutions the later one wins without an ambiguity error, so the inferred type follows "
         "the order of the interface list")

    # Tuples. n1, n2: branches produced by the two elements; the guard at 651 needs exactly one on entry.
    n1, n2, state = z3.Ints("n1 n2 state")
    ok = z3.Bool("ok")
    some = [n1 >= 1, n2 >= 1, ok == (state == 1)]
    prove("trimming after each element makes tuple unification accept every branching element", some + [state == 1], ok,
          {"no trim (UnifyTupleTy as coded)": some + [state == n1]})
    find("F3 packages/sema/src/LocalTypeArgumentSynthesis.cj:1015", some + [state == n1, n1 == 2, n2 == 1, Not(ok)],
         "a tuple element with two solutions makes the next UnifyOne fail at the guard on line 651; UnifyFuncTy uses "
         "UnifyAndTrim, and swapping the tuple elements makes the same call compile")
