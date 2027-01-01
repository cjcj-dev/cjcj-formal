"""QF_AUFBV VCs. The live CFG is evaluated forward. Frozen contracts are
unordered guarded outcomes, or read-after-write / result specifications.
The solver never rebuilds the reference contract during a replay.
"""

import re

import z3 as z

from properties_cj import independent
from syntax import Unsupported, neg, spelling, typ

CONTROL = {"if", "while", "for", "match", "coalesce", "predicate"}
SAFETY = {"bounds", "slice", "option"}
CMP = {"==": "!=", "!=": "==", ">": "<=", "<": ">=", ">=": "<", "<=": ">"}
OPS = {
    "+": "-",
    "-": "+",
    "*": "+",
    "/": "%",
    "%": "/",
    ">>": "<<",
    "<<": ">>",
    "&": "|",
    "|": "&",
    "^": "&",
}


def nnf(e, flip=False):
    op = e[0]
    if op == "!":
        return nnf(e[1], not flip)
    if op in ("&&", "||"):
        return [({"&&": "||", "||": "&&"}[op] if flip else op), nnf(e[1], flip), nnf(e[2], flip)]
    if op in CMP:
        return [CMP[op] if flip else op, *e[1:]]
    return neg(e) if flip else e


def paths(t, pre=()):
    if t[0] == "event":
        yield [list(pre), t[1]]
    else:
        yield from paths(t[2], pre + (nnf(t[1]),))
        yield from paths(t[3], pre + (nnf(t[1], True),))


def generic(k):
    return k in SAFETY or k in CONTROL or k in {"read", "forward", "stores", "word"}


def contract(c):
    k, line, args, x, *rest = c
    if k in CONTROL:
        return list(paths(x))
    if k in SAFETY or not generic(k):
        return None  # independent, language-defined safety rule
    if k == "stores":
        return dict(x)
    return x


def kind(name, native):
    if name == "UTF32":
        return "u32"
    if name == "Bool":
        return "bool"
    if m := typ.fullmatch(name):
        return ("u" if m[1] else "i") + (str(native) if m[2] == "Native" else m[2])
    return ""


def resize(v, t, signed=False):
    n = int(t[1:])
    if z.is_bool(v):
        return z.If(v, z.BitVecVal(1, n), z.BitVecVal(0, n))
    if v.size() == n:
        return v
    if v.size() > n:
        return z.Extract(n - 1, 0, v)
    return (z.SignExt if signed else z.ZeroExt)(n - v.size(), v)


class State:
    def __init__(self, args, native=64, source=None):
        self.source = source
        self.args = args
        self.native = native
        self.variables = {}
        self.facts = []
        self.events = {}
        self.consts = source.consts if source else {}
        self.env = {}

    def hint(self, e):
        op = e[0]
        if op == "var":
            s = e[1]
            if s.endswith(".size") or s.startswith("count("):
                return "i64"
            return kind(self.args.get(s, ""), self.native)
        if op == "num":
            return e[2]
        if op == "cast":
            return kind(e[1], self.native)
        if op in CMP or op in ("present", "test", "bool", "!", "&&", "||"):
            return "bool"
        if op in OPS:
            return self.hint(e[1]) or self.hint(e[2])
        return ""

    def read(self, s, t):
        key = (s, t)
        if key not in self.variables:
            if self.source:
                # Couple only observations required by the specification.
                actual = self.source.read(s, t)
                expected = z.Const("ref" + str(len(self.variables)), actual.sort())
                self.variables[key] = expected
                self.source.facts.append(actual == expected)
                return expected
            name = "v" + str(len(self.variables))
            x = z.Bool(name) if t == "bool" else z.BitVec(name, int(t[1:]))
            self.variables[key] = x
            if t == "i64" and (
                s.endswith(".size") or s.startswith("count(") or s.startswith("$cursor")
            ):
                self.facts.append(x >= 0)
        return self.variables[key]

    def value(self, e, want="i64"):
        op = e[0]
        t = self.hint(e) or want
        if t == "bool":
            return self.pred(e)
        if op == "num":
            return z.BitVecVal(e[1], int(t[1:]))
        if op == "var":
            name = e[1]
            if name in self.env:
                return self.env[name]
            if name.startswith(('"', "'")) or re.fullmatch(r"[\w.]+\.[A-Z][A-Z_0-9]*", name):
                k = self.consts.setdefault(name, len(self.consts) + 1)
                return z.BitVecVal(k, int(t[1:]))
            return self.read(name, t)
        if op == "cast":
            return resize(self.value(e[2]), t, self.hint(e[2]).startswith("i"))
        if op == "minus":
            return -resize(self.value(e[1], t), t)
        if op == "call":
            args = [self.value(a) for a in e[2:]]
            return z.Function("call:" + e[1], *[a.sort() for a in args], z.BitVecSort(int(t[1:])))(
                *args
            )
        if op not in OPS:
            return self.read(spelling(e), t)
        a = resize(self.value(e[1], t), t, self.hint(e[1]).startswith("i"))
        b = resize(self.value(e[2], t), t, self.hint(e[2]).startswith("i"))
        unsigned = t.startswith("u")
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op == "/":
            return z.UDiv(a, b) if unsigned else a / b
        if op == "%":
            return z.URem(a, b) if unsigned else z.SRem(a, b)
        if op == "<<":
            return a << b
        if op == ">>":
            return z.LShR(a, b) if unsigned else a >> b
        if op == "&":
            return a & b
        if op == "|":
            return a | b
        return a ^ b

    def pred(self, e, short=True):
        op = e[0]
        if op == "bool":
            return z.BoolVal(e[1])
        if op == "!":
            return z.Not(self.pred(e[1], short))
        if op in ("&&", "||"):
            a, b = self.pred(e[1], short), self.pred(e[2], short)
            if op == "&&":
                return z.If(a, b, False) if short else z.And(a, b)
            return z.If(a, True, b) if short else z.Or(a, b)
        if op in CMP:
            t = self.hint(e[1]) or self.hint(e[2]) or "i64"
            if t == "bool":
                if op not in ("==", "!="):
                    raise Unsupported("Bool ordering")
                a, b = self.pred(e[1]), self.pred(e[2])
            else:
                a, b = (
                    resize(self.value(child, t), t, self.hint(child).startswith("i"))
                    for child in e[1:]
                )
            if op == "==":
                return a == b
            if op == "!=":
                return a != b
            if t.startswith("u"):
                return {"<": z.ULT, ">": z.UGT, "<=": z.ULE, ">=": z.UGE}[op](a, b)
            if op == ">":
                return a > b
            if op == "<":
                return a < b
            if op == ">=":
                return a >= b
            return a <= b
        return self.read(spelling(e), "bool")

    def label(self, s):
        return z.BitVecVal(self.events.setdefault(s, len(self.events)), 16)

    def dispatch(self, t):
        if t[0] == "event":
            return self.label(t[1])
        return z.If(self.pred(t[1]), self.dispatch(t[2]), self.dispatch(t[3]))


def conjunction(xs):
    return xs[0] if len(xs) == 1 else z.And(*xs)


def flip(e):
    if e[0] in CMP:
        return [CMP[e[0]], *e[1:]]
    if e[0] in ("&&", "||"):
        return [e[0], flip(e[1]), e[2]]
    if e[0] == "!":
        return e[1]
    return neg(e)


def safety_vc(s, c, mode):
    k, line, args, guards, x, *rest = c
    pc = [s.pred(g) for g in guards]
    if k == "option":
        # Reverse the guard that established the receiver's tag.
        j = next(i for i, g in enumerate(guards) if str(x) in str(g))
        pc2 = pc.copy()
        pc2[j] = z.Not(pc[j])
        bad = z.Not(s.pred(x))
        return (
            pc,
            [*pc, bad],
            [*pc2, bad],
            "flip " + spelling(guards[j]),
            "Some before " + x[1] + ".getOrThrow()",
        )
    size = s.read(x + ".size", "i64")
    a = resize(s.value(rest[0]), "i64", True)
    if k == "bounds":
        problem = z.Or(a < 0, a >= size)
        b = a + mode
        mutated = z.Or(b < 0, b >= size)
        check = "0 <= " + spelling(rest[0]) + " < " + x + ".size"
    else:
        hi = resize(s.value(rest[1]), "i64", True)
        problem = z.Or(a < 0, a > hi, hi > size)
        mutated = z.Or(a < 0, a > hi + mode, hi + mode > size)
        check = "ordered slice " + x + "[" + spelling(rest[0]) + ".." + spelling(rest[1]) + "]"
    return (
        pc,
        [*pc, problem],
        [*pc, mutated],
        ("index" if k == "bounds" else "upper") + f"{mode:+}",
        check,
    )


def altered(v):
    return z.Not(v) if z.is_bool(v) else v ^ 1


def relation(s, c, post, mode):
    k, line, args, x, *rest = c
    if not generic(k):
        return independent(s, c)
    if k in SAFETY:
        return safety_vc(s, c, mode)
    ref = State(args, s.native, source=s)
    if k in CONTROL:
        actual = s.dispatch(x)
        mutant = ["if", flip(x[1]) if mode == 1 else neg(x[1]), *x[2:]]
        changed = s.dispatch(mutant)
        # Verify all postconditions together, including fall-through and
        # ordered rejection of earlier cases. This is a bad trace query.
        cases = [(conjunction([ref.pred(e, False) for e in pre]), s.label(y)) for pre, y in post]
        missing = z.Not(z.Or(*[guard for guard, _ in cases]))
        root = s.pred(x[1])
        progress = None
        if k == "for" and x[1][0] == "<" and x[1][1][1].startswith("$cursor"):
            # Abstract finite iterator: each successful next consumes one
            # element. Check its cursor can advance without wrap and that
            # the remaining count decreases, including at Int64.Max.
            i, n = s.value(x[1][1]), s.value(x[1][2])
            progress = z.Or(i + 1 <= i, i + 1 > n)

        def bad(out, guard):
            errors = [missing] + [z.And(pc, out != v) for pc, v in cases]
            if progress is not None:
                errors.append(z.And(guard, progress))
            return [z.Or(*errors)]

        desc = spelling(x[1])[:85] + " / " + str(len(post)) + " paths incl. " + post[0][1][:50]
        if progress is not None:
            desc = "iterator progress, " + desc
        return (
            [root],
            bad(actual, root),
            bad(changed, s.pred(mutant[1])),
            "guard to " + spelling(mutant[1])[:100],
            desc,
        )
    if k == "stores":
        # SSA store chain indexed by field. The post includes a frame condition
        # for an arbitrary untouched location, as well as final field values.
        heap = z.Array("before", z.BitVecSort(16), z.BitVecSort(64))
        loc = z.BitVec("field", 16)
        fields = {}

        def slot(f):
            return fields.setdefault(f, len(fields))

        def word(state, e):
            return resize(state.value(e), "i64", state.hint(e).startswith("i"))

        cur = heap
        for name, rhs in x:
            val = word(s, rhs)
            mut = z.Store(cur, slot(name), altered(val))
            cur = z.Store(cur, slot(name), val)
        want = z.Select(heap, loc)
        for name, e in post.items():
            want = z.If(loc == slot(name), word(ref, e), want)
        return (
            [],
            [z.Select(cur, loc) != want],
            [z.Select(mut, loc) != want],
            "flip low bit of " + name,
            "field updates and frame " + ",".join(post),
        )
    # Relational specification. Compare the live result to the frozen
    # observation in another state agreeing on the specified inputs only.
    t = kind(rest[0], s.native) if rest else "i64"
    v = s.value(x, t)
    if k == "forward":
        actuals = [s.value(e) for e in x[2:]]
        actuals[0] = altered(actuals[0])
        mv = v.decl()(*actuals)
        mutation = "change first argument of " + x[1]
    elif x[0] in OPS:
        mv = s.value([OPS[x[0]], *x[1:]], t)
        mutation = x[0] + " to " + OPS[x[0]]
    else:
        mv = altered(v)
        mutation = "invert result bit 0"
    want = ref.value(post, t)
    return [], [v != want], [mv != want], mutation, "result " + spelling(post)


def ask(solver, facts, condition):
    solver.push()
    try:
        constraints = facts + condition
        solver.add(*constraints)
        outcome = solver.check()
        if outcome == z.unknown:
            retry = z.Then("simplify", "solve-eqs", "simplify", "smt").solver()
            retry.set(timeout=15000)
            retry.add(*constraints)
            outcome = retry.check()
            if outcome == z.unknown:
                raise RuntimeError(retry.reason_unknown())
        return outcome
    finally:
        solver.pop()


def verify(solver, c, post, mode):
    if c[0] in ("bounds", "option", "slice") and not c[3]:
        raise Unsupported("no pc")
    s = State(c[2])
    try:
        live, fixed, mut, change, summary = relation(s, c, post, mode)
    except StopIteration:
        raise Unsupported("nonmatching tag")
    if ask(solver, s.facts, fixed) != z.unsat:
        return "counterexample"
    if ask(solver, s.facts, live) != z.sat:
        return "dead"
    if c[0] in CONTROL and ask(solver, s.facts, [z.Not(live[0])]) != z.sat:
        return "constant"
    if ask(solver, s.facts, mut) != z.sat:
        return "survived"
    return (summary, change)
