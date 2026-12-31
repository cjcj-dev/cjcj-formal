"""Overload specificity: CompareFuncCandidates, the ResolveOverload pair loop and numeric ranks."""
from itertools import combinations, product

from harness import find, prove, z3

And, Or, Not, If, Implies = z3.And, z3.Or, z3.Not, z3.If, z3.Implies
ARGS = 2
NOTHING, INT64, TYVAR = 0, 1, 9
NOT, HALF, FULL = 0, 1, 2

sub = z3.Function("sub", z3.IntSort(), z3.IntSort(), z3.BoolSort())
kind = z3.Function("kind", z3.IntSort(), z3.IntSort())     # 0 not numeric, 1 Int64, 2 other int, 3 Float64, 4 other float
copy = z3.Function("copy", z3.IntSort(), z3.BoolSort())


def order(types, antisymmetric=True, transitive=True):
    """Ground instances of the subtype partial order over the given types."""
    out = [sub(t, t) for t in types]
    if antisymmetric:
        out += [Implies(And(sub(a, b), sub(b, a)), a == b) for a, b in combinations(types, 2)]
    if transitive:
        out += [Implies(And(sub(a, b), sub(b, c)), sub(a, c)) for a, b, c in product(types, repeat=3)]
    return out


def numeric_facts(types):
    """Nothing is the bottom type, and only Nothing lies below a numeric type."""
    out = [kind(NOTHING) == 0] + [sub(NOTHING, t) for t in types]
    out += [And(kind(t) >= 0, kind(t) <= 4) for t in types]
    out += [Implies(sub(t, NOTHING), t == NOTHING) for t in types]
    out += [Implies(And(kind(b) > 0, sub(a, b)), Or(a == b, a == NOTHING)) for a, b in product(types, repeat=2)]
    return out


def compare_numeric(l, r, right_rule=True):
    """CheckTypeCompatible.cj:33 CompareIntAndFloat; -1 LT, 0 EQ, 1 GT."""
    left_int, right_int = l <= 2, r <= 2
    return If(l == r, 0,
           If(And(left_int, right_int), If(l == 1, -1, If(And(right_rule, r == 1), 1, 0)),
           If(left_int, -1, If(right_int, 1, If(l == 3, -1, If(r == 3, 1, 0))))))


def sub_mode(a, b):
    return Or(a == b, b == HALF)


class Candidate:
    def __init__(self, name):
        self.t = [z3.Int(f"{name}_t{i}") for i in range(ARGS)]
        self.pm = [z3.Int(f"{name}_pm{i}") for i in range(ARGS)]
        self.recv, self.size = z3.Ints(f"{name}_recv {name}_size")
        self.generic, self.ctor, self.instance, self.outer, self.iface, self.abstract, self.outer_copy = z3.Bools(
            " ".join(f"{name}_{f}" for f in ("generic", "ctor", "instance", "outer", "iface", "abstract", "ocopy")))

    def valid(self):
        return ([And(m >= NOT, m <= FULL) for m in self.pm + [self.recv]] + [self.size >= 0]
                + [Implies(self.iface, self.outer), Implies(self.ctor, self.instance)])


def identical(l, r):
    return And([a == b for a, b in zip(l.t, r.t)])


def worse_receiver(l, r, created):
    """1114-1128. created = -1 when the call states no local mode."""
    return And(l.recv != r.recv, l.instance, r.instance, Not(And(l.outer_copy, r.outer_copy)),
               If(And(l.ctor, r.ctor), And(created >= 0, r.recv == created), Not(sub_mode(l.recv, r.recv))))


def worse_parameter(l, r):
    return Or([And(Not(sub_mode(a, b)), Not(copy(t))) for a, b, t in zip(l.pm, r.pm, l.t)])


def more_specific_modes(l, r, created, strict=True):
    """1552-1572."""
    both = And(l.ctor, r.ctor)
    receiver_ok = Or(l.recv == r.recv, If(both, Not(worse_receiver(l, r, created)), sub_mode(l.recv, r.recv)))
    better = Or(And(l.recv != r.recv, If(both, worse_receiver(r, l, created), True)),
                *[a != b for a, b in zip(l.pm, r.pm)])
    return And(receiver_ok, *[sub_mode(a, b) for a, b in zip(l.pm, r.pm)], better if strict else True)


def compare_params(l, r, check_rank=True):
    """1059-1077."""
    return And([If(And(kind(a) > 0, kind(b) > 0),
                   compare_numeric(kind(a), kind(b)) != 1 if check_rank else True, sub(a, b))
                for a, b in zip(l.t, r.t)])


def compare(l, r, created, infer, **rules):
    """1130-1192. infer: LocalTypeArgumentSynthesis solves r's type parameters from l's types."""
    same_modes = And(l.recv == r.recv, *[a == b for a, b in zip(l.pm, r.pm)])
    rank_ok = And([Not(And(kind(a) > 0, kind(b) > 0, compare_numeric(kind(a), kind(b)) == 1)) for a, b in zip(l.t, r.t)])
    return If(And(Not(same_modes), identical(l, r)), more_specific_modes(l, r, created),
           If(r.generic, And(infer, Not(worse_parameter(l, r)), rank_ok, Not(worse_receiver(l, r, created))),
           If(And(l.outer, r.outer, l.size == r.size, identical(l, r)),
              And(Or(r.iface, r.abstract), Not(l.iface), Not(l.abstract)),
              And(compare_params(l, r, **rules), Not(worse_parameter(l, r)), Not(worse_receiver(l, r, created))))))


def pair_loop(strict, iface, fixed=False):
    """1713-1748. strict[i][j]: leftToRight && !rightToLeft. fixed: line 1742 as an else branch."""
    n = len(strict)
    mark = [z3.BoolVal(True)] * n
    for i in range(n):
        alive = mark[i]
        for j in range(i + 1, n):
            active = And(alive, mark[j])
            left, right = And(active, strict[i][j]), And(active, strict[j][i])
            merged = And(active, Not(right), iface[i][j], Not(left) if fixed else True)
            mark[j] = And(mark[j], Not(left))
            alive = And(alive, Not(Or(right, merged)))
        mark[i] = alive
    return mark


def run():
    a, b, c = Candidate("a"), Candidate("b"), Candidate("c")
    created = z3.Int("created")
    ab, ba, bc, cb, ca, ac = z3.Bools("ab ba bc cb ca ac")
    i_ab, i_ba, i_aa = z3.Bools("infer_ab infer_ba infer_aa")
    base = a.valid() + b.valid() + [created >= -1, created <= FULL]
    pair_types = [z3.IntVal(NOTHING)] + a.t + b.t
    facts = order(pair_types) + numeric_facts(pair_types)

    # Numeric order
    x, y, z, r1, r2, r3 = z3.Ints("x y z r1 r2 r3")
    rank = lambda k: If(k == 1, 0, If(k == 2, 1, If(k == 3, 2, 3)))
    dom = [And(k >= 1, k <= 4) for k in (x, y, z)]
    prove("CompareIntAndFloat is exactly the rank order Int64 < ints < Float64 < floats",
          dom + [r1 == compare_numeric(x, y)],
          And((r1 == 1) == (rank(x) > rank(y)), (r1 == -1) == (rank(x) < rank(y))),
          {"no rule for Int64 on the right": dom + [r1 == compare_numeric(x, y, right_rule=False)]})
    prove("an integer literal picks Int64 over every other numeric overload",
          dom + [x == 1, y != 1, r1 == compare_numeric(x, y), r2 == compare_numeric(y, x)], And(r1 == -1, r2 == 1),
          {"no Int64 overload (Int32 and UInt8 tie)": dom + [r1 == compare_numeric(x, y), r2 == compare_numeric(y, x)]})

    # Strict preference
    prove("specificity is irreflexive", base + facts + [ab == And(compare(a, a, created, i_aa), Not(compare(a, a, created, i_aa)))],
          Not(ab), {"raw relation, no reverse test": base + facts + [ab == compare(a, a, created, i_aa)]})
    lr, rl = compare(a, b, created, i_ab), compare(b, a, created, i_ba)
    prove("specificity is asymmetric over all four branches", base + facts + [ab == And(lr, Not(rl)), ba == And(rl, Not(lr))],
          Not(And(ab, ba)), {"raw relation, no reverse test": base + facts + [ab == lr, ba == rl]})
    plain = [Not(a.generic), Not(b.generic)]
    equivalent = And([Or(s == t, And(kind(s) > 0, compare_numeric(kind(s), kind(t)) == 0, kind(t) > 0)) for s, t in zip(a.t, b.t)])
    prove("non-generic candidates preferred both ways have equivalent parameter types",
          base + facts + plain + [ab == lr, ba == rl, ab, ba], equivalent,
          {"subtyping not antisymmetric": base + order(pair_types, antisymmetric=False) + plain + [ab == lr, ba == rl, ab, ba],
           "numeric rank not compared": base + facts + plain + [ab == compare(a, b, created, i_ab, check_rank=False),
                                                                ba == compare(b, a, created, i_ba, check_rank=False), ab, ba]})
    prove("the mode tie-break never prefers both candidates",
          base + [ab == more_specific_modes(a, b, created), ba == more_specific_modes(b, a, created)], Not(And(ab, ba)),
          {"without the `better` requirement": base + [ab == more_specific_modes(a, b, created, strict=False),
                                                       ba == more_specific_modes(b, a, created, strict=False)]})

    # Longer cycles, on parameter types
    triple = [z3.IntVal(NOTHING)] + a.t + b.t + c.t
    rel = [ab == compare_params(a, b), ba == compare_params(b, a), bc == compare_params(b, c),
           cb == compare_params(c, b), ca == compare_params(c, a), ac == compare_params(a, c)]
    cycle = And(ab, Not(ba), bc, Not(cb), ca, Not(ac))
    prove("no strict 3-cycle through parameter types", order(triple) + numeric_facts(triple) + rel, Not(cycle),
          {"subtyping not transitive": order(triple, transitive=False) + numeric_facts(triple) + rel})
    uniform = [Implies(And(kind(s) > 0, kind(t) > 0, kind(u) == 0), sub(s, u) == sub(t, u)) for s, t, u in product(triple, repeat=3)]
    prove("parameter preference is transitive when numeric types share their supertypes",
          order(triple) + numeric_facts(triple) + uniform + rel, Implies(And(ab, bc), ac),
          {"an interface extended by some integer types only": order(triple) + numeric_facts(triple) + rel})

    # Pair loop
    n = 4
    s = [[z3.Bool(f"s{i}{j}") if i != j else z3.BoolVal(False) for j in range(n)] for i in range(n)]
    f = [[z3.Bool(f"f{min(i, j)}{max(i, j)}") if i != j else z3.BoolVal(False) for j in range(n)] for i in range(n)]
    m = [z3.Bool(f"m{i}") for i in range(n)]
    asym = [Not(And(s[i][j], s[j][i])) for i, j in combinations(range(n), 2)]
    none = [Not(f[i][j]) for i, j in combinations(range(n), 2)]
    coded = [p == q for p, q in zip(m, pair_loop(s, f))]
    fixed = [p == q for p, q in zip(m, pair_loop(s, f, fixed=True))]
    prove("the pair loop keeps a survivor when the interface rule does not fire", asym + none + coded, Or(m),
          {"interface rule as coded": asym + coded})
    only = And([Implies(And([s[k][j] for j in range(n) if j != k]), And(m[k], *[Not(m[j]) for j in range(n) if j != k]))
                for k in range(n)])
    prove("a candidate better than all others is the only survivor", asym + none + coded, only,
          {"interface rule as coded": asym + coded})
    prove("testing the interface rule only for ties repairs the loop", asym + fixed, And(only, Or(m)),
          {"interface rule as coded": asym + coded})

    # F1: interface P { f(x: Int64) }, interface G { f<T>(x: T) }, P declared first
    p, g = a, b
    decls = [q.outer for q in (p, g)] + [q.iface for q in (p, g)] + [q.abstract for q in (p, g)] + [
        q.recv == NOT for q in (p, g)] + [q.pm[i] == NOT for q in (p, g) for i in range(ARGS)]
    decls += [Not(p.generic), g.generic, i_ab, p.size == g.size, kind(INT64) == 1, kind(TYVAR) == 0]
    decls += [p.t[0] == INT64, g.t[0] == TYVAR, p.t[1] == INT64, g.t[1] == TYVAR]
    two = pair_loop([[False, And(lr, Not(rl))], [And(rl, Not(lr)), False]], [[False, True], [True, False]])
    find("F1 packages/sema/src/TypeCheckCall.cj:1742", base + facts + decls + [And(lr, Not(rl)), Not(Or(two))],
         "the interface-signature rule also runs after line 1737 dropped the other candidate, so both go and a valid "
         "call reports no matching function; depends on declaration order")

    # 407-429 IsFuncDeclPossibleVariadic. op: an operator other than () and []
    op, last_array, variadic = z3.Bools("op last_array variadic")
    prove("operators other than () and [] are matched with their exact arity", [variadic == And(Not(op), last_array), op], Not(variadic),
          {"operator exclusion dropped": [variadic == last_array, op]})
