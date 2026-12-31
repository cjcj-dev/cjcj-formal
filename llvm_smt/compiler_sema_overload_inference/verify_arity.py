"""Argument to parameter matching: CheckArgsWithParamName and HasSamePositionalArgsSize."""
from itertools import combinations

from harness import prove, z3

And, Or, Not, If, Implies = z3.And, z3.Or, z3.Not, z3.If, z3.Implies
P = A = 4       # at most four parameters and four arguments

np_, na = z3.Ints("params args")
pname = [z3.Int(f"pname{i}") for i in range(P)]
named = [z3.Bool(f"named{i}") for i in range(P)]
init = [z3.Bool(f"init{i}") for i in range(P)]
aname = [z3.Int(f"aname{i}") for i in range(A)]        # -1: positional
ok = z3.Bool("ok")

SIZES = [np_ >= 0, np_ <= P, na >= 0, na <= A] + [n >= 0 for n in pname] + [n >= -1 for n in aname]
SHAPE = [Implies(And(named[i], i + 1 < np_), named[i + 1]) for i in range(P - 1)] + [Implies(init[i], named[i]) for i in range(P)]
DISTINCT = [Implies(j < np_, pname[i] != pname[j]) for i, j in combinations(range(P), 2)]
WELL_FORMED = SIZES + SHAPE + DISTINCT


def count(flags):
    return z3.Sum([If(f, 1, 0) for f in flags])


def positional(a):
    return aname[a] == -1


def target(a):
    """The parameter index chosen for argument a; -1 if CheckNameArgInParams finds no named parameter."""
    index = z3.IntVal(-1)
    for i in reversed(range(P)):
        index = If(And(i < np_, pname[i] == aname[a]), If(named[i], i, -1), index)
    return If(positional(a), count([positional(k) for k in range(a)]), index)


def checker(marks=True, size=True, defaults=True, order=True):
    """CheckArgsWithParamName (268-331) together with HasSamePositionalArgsSize (383-396)."""
    rules = []
    for a in range(A):
        here = [Not(And(positional(a), i < np_, target(a) == i, named[i])) for i in range(P)]
        here.append(Implies(Not(positional(a)), target(a) != -1))
        if order:
            here += [Implies(positional(a), positional(k)) for k in range(a)]
        if marks:
            here += [Implies(Not(positional(a)), target(a) != target(k)) for k in range(a)]
        rules.append(Implies(a < na, And(here)))
    for i in range(P):
        filled = Or([And(a < na, target(a) == i) for a in range(A)])
        rules.append(Implies(i < np_, Or(filled, init[i]) if defaults else filled))
    if size:
        rules.append(count([And(a < na, positional(a)) for a in range(A)]) == count([And(i < np_, Not(named[i])) for i in range(P)]))
    return And(rules)


def valid(m):
    """The language rule, stated without the algorithm: m[a] is the parameter that receives argument a."""
    rules = []
    for a in range(A):
        by_name = Or([And(m[a] == i, named[i], pname[i] == aname[a]) for i in range(P)])
        by_place = And(m[a] == a, *[Implies(m[a] == i, Not(named[i])) for i in range(P)], *[positional(k) for k in range(a)])
        rules.append(Implies(a < na, And(m[a] >= 0, m[a] < np_, If(positional(a), by_place, by_name))))
    rules += [Implies(b < na, m[a] != m[b]) for a, b in combinations(range(A), 2)]
    rules += [Implies(i < np_, Or(init[i], *[And(a < na, m[a] == i) for a in range(A)])) for i in range(P)]
    return And(rules)


def run():
    m = [z3.Int(f"m{a}") for a in range(A)]
    k = [z3.Int(f"k{a}") for a in range(A)]
    chosen = [m[a] == target(a) for a in range(A)]
    prove("an accepted call has a valid argument mapping", WELL_FORMED + chosen + [ok == checker(), ok], valid(m),
          {"no duplicate check (marks)": WELL_FORMED + chosen + [ok == checker(marks=False), ok],
           "no positional size check": WELL_FORMED + chosen + [ok == checker(size=False), ok],
           "positional argument after a named one": WELL_FORMED + chosen + [ok == checker(order=False), ok]})
    prove("every call with a valid mapping is accepted", WELL_FORMED + [valid(m), ok == checker()], ok,
          {"default values ignored": WELL_FORMED + [valid(m), ok == checker(defaults=False)]})
    prove("the valid mapping is unique", WELL_FORMED + [valid(m), valid(k)], And([Implies(a < na, m[a] == k[a]) for a in range(A)]),
          {"two parameters share a name": SIZES + SHAPE + [valid(m), valid(k)]})

    # Reordering: defaults are written first, explicit arguments afterwards. -1 - i is the default of parameter i.
    slot = [z3.Int(f"slot{i}") for i in range(P)]

    def fill(explicit_last):
        out = []
        for i in range(P):
            given = z3.IntVal(-100)
            for a in range(A):
                given = If(And(a < na, target(a) == i), a, given)
            first, last = (init[i], given != -100) if explicit_last else (given != -100, init[i])
            early, late = (-1 - i, given) if explicit_last else (given, -1 - i)
            out.append(slot[i] == If(last, late, If(first, early, -100)))
        return out

    accepted = WELL_FORMED + [valid(m), checker()]
    exact = And([Implies(i < np_, And(slot[i] != -100, *[Implies(And(a < na, m[a] == i), slot[i] == a) for a in range(A)]))
                 for i in range(P)])
    prove("each parameter gets its explicit argument, or else its default", accepted + fill(True), exact,
          {"defaults written last": accepted + fill(False)})
