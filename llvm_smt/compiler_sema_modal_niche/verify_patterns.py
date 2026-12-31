#!/usr/bin/env python3
"""Pattern usefulness: exhaustiveness and reachability.

`Useful` is a hand transcription, in simplified form, of the matrix algorithm in
PatternUsefulness.cj (Specialize, SplitWildcard, ExpandOr, guarded rows). Z3 supplies the
meaning: a symbolic value and the formula "row i matches it". The two are compared on a fixed
seeded corpus, so this part is a bounded check and not a proof for every matrix.

PatternUsefulness.cj has no range constructor. The range section proves an interval-splitting
rule against Z3 as a model of its own; it does not transcribe compiler code.

Types:    ("enum", ((ctor, (argtypes...)), ...), non_exhaustive) | ("tuple", types) | ("int",)
Patterns: ("_",) | ("c", index, args) | ("t", args) | ("lit", n) | ("or", alternatives)
"""
import random
import sys

from z3 import And, BoolVal, FreshInt, Int, Not, Or, Solver, sat, unsat

from harness import TIMEOUT_MS, Suite

BOOL = ("enum", (("false", ()), ("true", ())), False)
INT = ("int",)
COLOR = ("enum", (("A", ()), ("B", (BOOL,)), ("C", ())), False)
OPEN = ("enum", (("X", ()), ("Y", ())), True)
OPT = lambda t: ("enum", (("Some", (t,)), ("None", ())), False)
TUPLE = lambda *t: ("tuple", t)
WILD = ("_",)
TYPES = [COLOR, OPEN, OPT(OPT(BOOL)), TUPLE(BOOL, BOOL), TUPLE(COLOR, BOOL), TUPLE(OPT(BOOL), OPEN), OPT(INT),
         TUPLE(INT, BOOL)]


class Useful:
    """mutation: None | guard | open | missing | tuple | or"""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def expand(self, row):                                        # ExpandOr
        if row and row[0][0] == "or":
            alternatives = row[0][1]
            if self.mutation == "or":                             # an alternative vanishes: treated as covered
                alternatives = (*alternatives, WILD)
            return [r for alt in alternatives for r in self.expand((alt, *row[1:]))]
        return [row]

    def split(self, ty, rows):                                    # SplitWildcard
        if ty[0] == "tuple":
            return [("t", ty[1])]
        if ty[0] == "enum":
            ctors = [(("c", i), args) for i, (_, args) in enumerate(ty[1])]
            if ty[2] and self.mutation != "open":
                ctors.append((("open",), ()))                     # NonExhaustiveEnum
            return ctors
        literals = sorted({r[0][1] for r in rows if r[0][0] == "lit"})
        ctors = [(("lit", n), ()) for n in literals]
        if self.mutation != "missing" or not literals:
            ctors.append((("missing",), ()))                      # PatternCtor.Missing()
        return ctors

    def specialize(self, row, ctor, arity):
        head, rest = row[0], row[1:]
        if head[0] == "_":
            return (WILD,) * arity + rest
        if head[0] == "t":
            args = head[1]
            if self.mutation == "tuple":                          # the last column is not looked at
                args = (*args[:-1], WILD)
            return args + rest
        if head[0] == "c":
            return head[2] + rest if ctor == ("c", head[1]) else None
        return rest if ctor == head else None

    def __call__(self, rows, query, types):
        if not query:
            return not rows
        rows = [r for row in rows for r in self.expand(row)]
        if query[0][0] == "or":
            return any(self(rows, (alt, *query[1:]), types) for alt in query[0][1])
        ty = types[0]
        ctors = self.split(ty, [*rows, query])
        for ctor, args in ctors:
            q = self.specialize(query, ctor, len(args))
            if q is None:
                continue
            inner = [s for s in (self.specialize(r, ctor, len(args)) for r in rows) if s is not None]
            if self(inner, q, (*args, *types[1:])):
                return True
        return False


class Value:
    """A symbolic value of a type: a tag (or integer) plus every possible argument."""

    def __init__(self, ty):
        self.ty, self.facts = ty, []
        if ty[0] == "tuple":
            self.args = [Value(t) for t in ty[1]]
        else:
            self.tag = FreshInt("v")
        if ty[0] == "enum":
            self.args = [[Value(t) for t in args] for _, args in ty[1]]
            self.facts = [self.tag >= 0, self.tag < len(ty[1]) + (1 if ty[2] else 0)]   # +1: a future ctor
        nested = self.args if ty[0] == "tuple" else [v for g in getattr(self, "args", []) for v in g]
        self.facts += [f for v in nested for f in v.facts]

    def matches(self, pat):
        if pat[0] == "_":
            return BoolVal(True)
        if pat[0] == "or":
            return Or(*[self.matches(p) for p in pat[1]])
        if pat[0] == "t":
            return And(*[v.matches(p) for v, p in zip(self.args, pat[1])])
        if pat[0] == "c":
            return And(self.tag == pat[1], *[v.matches(p) for v, p in zip(self.args[pat[1]], pat[2])])
        return self.tag == pat[1]


def random_pattern(rng, ty, depth=0):
    roll = rng.random()
    if roll < 0.22 + 0.1 * depth:
        return WILD
    if roll < 0.42 and depth < 2:
        return ("or", tuple(random_pattern(rng, ty, depth + 1) for _ in range(2)))
    if ty[0] == "tuple":
        return ("t", tuple(random_pattern(rng, t, depth + 1) for t in ty[1]))
    if ty[0] == "enum":
        i = rng.randrange(len(ty[1]))
        return ("c", i, tuple(random_pattern(rng, t, depth + 1) for t in ty[1][i][1]))
    return ("lit", rng.randrange(3))


def analyse(useful, ty, cases):
    """Verdict per case (reachable?) followed by (non-exhaustive?), as the match check does."""
    rows, verdicts = [], []
    for pat, guarded in cases:
        verdicts.append(useful(rows, (pat,), (ty,)))
        if not guarded or useful.mutation == "guard":             # guarded rows never enter the matrix
            rows.append((pat,))
    return [*verdicts, useful(rows, (WILD,), (ty,))]


def meaning(ty, cases):
    value, solver, verdicts = Value(ty), Solver(), []
    solver.set("timeout", TIMEOUT_MS)
    solver.add(*value.facts)
    for pat, guarded in [*cases, (WILD, False)]:
        formula = value.matches(pat)
        solver.push()
        solver.add(formula)
        result = solver.check()
        solver.pop()
        if result not in (sat, unsat):
            raise RuntimeError("the Z3 oracle returned unknown")
        verdicts.append(result == sat)
        if not guarded:
            solver.add(Not(formula))
    return verdicts


def ranges(suite):
    """Closed intervals over Int64: split at the endpoints, then test one point per piece."""
    lo64, hi64 = -(1 << 63), (1 << 63) - 1

    def exhaustive(items, broken=False):
        cuts = {lo64, *[lo for lo, _ in items], *[hi + (0 if broken else 1) for _, hi in items]}
        points = [c for c in cuts if lo64 <= c <= hi64]
        return all(any(lo <= p <= hi for lo, hi in items) for p in points)

    rng, wrong, broken, covered = random.Random(7), 0, 0, 0
    for _ in range(150):
        cuts = sorted(rng.sample(range(-6, 7), 3))
        gap = [rng.choice((0, 0, 0, 1)) for _ in cuts]            # 1 leaves a one-value hole
        items = [(lo64, cuts[0]), (cuts[0] + 1 + gap[0], cuts[1]), (cuts[1] + 1 + gap[1], cuts[2]),
                 (cuts[2] + 1 + gap[2], hi64)]
        items = [(lo, hi) for lo, hi in items if lo <= hi]
        rng.shuffle(items)
        x, solver = Int("x"), Solver()
        solver.set("timeout", TIMEOUT_MS)
        solver.add(x >= lo64, x <= hi64, *[Not(And(x >= lo, x <= hi)) for lo, hi in items])
        result = solver.check()
        truth = True if result == unsat else False if result == sat else None
        covered += truth is True
        wrong += truth is None or exhaustive(items) != truth
        broken += exhaustive(items, broken=True) and truth is False
    suite.check("bounded", "ranges.interval-splitting", wrong == 0 and 0 < covered < 150,
                f"150 range sets ({covered} exhaustive), {wrong} disagreements with Z3 [model only]")
    suite.check("control", "ranges.split-at-wrong-endpoint", broken > 0, f"{broken} holes missed")


def run(suite, count=400):
    rng = random.Random(20261231)
    corpus = []
    for i in range(count):
        ty = TYPES[i % len(TYPES)]
        cases = [(random_pattern(rng, ty), rng.random() < 0.2) for _ in range(rng.randint(1, 5))]
        corpus.append((ty, cases, meaning(ty, cases)))
    exhaustive = sum(not truth[-1] for *_, truth in corpus)
    dead = sum(not v for *_, truth in corpus for v in truth[:-1])
    wrong = sum(analyse(Useful(), ty, cases) != truth for ty, cases, truth in corpus)
    suite.check("bounded", "usefulness.agrees-with-semantics", wrong == 0 and 0 < exhaustive < count and dead > 0,
                f"{count} matches ({exhaustive} exhaustive, {dead} unreachable cases), {wrong} disagreements")
    for mutation, what in (("guard", "guarded row enters the matrix"), ("open", "future ctor of an open enum ignored"),
                           ("missing", "no constructor for unlisted integers"), ("tuple", "last tuple column ignored"),
                           ("or", "or-pattern covers too much")):
        unsound = sum(not analyse(Useful(mutation), ty, cases)[-1] and truth[-1] for ty, cases, truth in corpus)
        suite.check("control", f"usefulness.{mutation}", unsound > 0,
                    f"{what}: {unsound} matches wrongly called exhaustive")
    ranges(suite)


if __name__ == "__main__":
    s = Suite()
    run(s)
    sys.exit(1 if s.failures else 0)
