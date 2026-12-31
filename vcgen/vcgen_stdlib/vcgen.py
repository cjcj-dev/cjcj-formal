"""Operational SSA and a frozen, declarative observation spec for each slice.

Checks are local to a program point. Branch contracts partition the incoming
state. Data contracts map registers or fields to terms over the incoming state.
Opaque values are equality-only handles, calls are per-site response functions.
"""

import z3 as z
from frontend import Unsupported, REL, parse as parse

DUAL = {"==": "!=", "!=": "==", "<": ">=", ">=": "<", ">": "<=", "<=": ">"}


def normalize(x, negative=False):
    op, ty, *args = x
    if op == "not" and args[0][1] == "b":
        return normalize(args[0], not negative)
    if op in ("&&", "||"):
        if negative:
            op = "||" if op == "&&" else "&&"
        return [op, "b", *(normalize(a, negative) for a in args)]
    if op in REL:
        if negative:
            op = DUAL[op]
        if op in (">", "<="):
            args.reverse()
            op = "<" if op == ">" else ">="
        return [op, "b", *map(normalize, args)]
    t = [op, ty, *map(normalize, args)]
    return ["not", "b", t] if negative else t


def target(e):
    if e[0].startswith("v:"):
        return e[0][2:]
    if e[0].startswith("fn:field:") and e[2][0] == "v:this":
        return "this." + e[0].split(":", 2)[-1]


def substitute(e, scope):
    ref = target(e)
    if ref in scope:
        return scope[ref]
    return e[:2] + [substitute(x, scope) for x in e[2:]]


def freeze(model):
    """Only called by the explicit baseline builder, never by replay."""
    if "tests" in model:
        # Ordered disjoint path cubes, including the continuation.
        prefix = []
        routes = []
        for g in model["tests"]:
            routes.append(prefix + [normalize(g)])
            prefix = prefix + [normalize(g, True)]
        return dict(
            kind=model["kind"], site=model["site"], paths=routes + [prefix], effects=model["actions"]
        )
    post = {}
    for k, x in model["values"]:
        # Simultaneous final-state specification by forward substitution.
        post[k] = normalize(substitute(x, post))
    return dict(kind=model["kind"], site=model["site"], post=post)


def bits(t, n):
    if t in ("un", "in"):
        return n
    if t in ("v", "?"):
        return 64
    if t == "b":
        return 1
    return int(t[1:])


def truth(x):
    return x if z.is_bool(x) else x != 0


def resize(x, w, signed=False):
    if z.is_bool(x):
        return z.If(x, z.BitVecVal(1, w), z.BitVecVal(0, w))
    d = w - x.size()
    if d == 0:
        return x
    if d < 0:
        return z.Extract(w - 1, 0, x)
    return (z.SignExt if signed else z.ZeroExt)(d, x)


def mutate(e):
    op, ty, *args = e
    if op in REL:
        return [DUAL[op], ty, *args], op + " -> " + DUAL[op]
    if op in ("&&", "||"):
        return [("||" if op == "&&" else "&&"), ty, *args], "swap " + op
    if ty == "b":
        return ["not", "b", e], "invert predicate"
    if op in ("+", "-", "&", "|", "<<", ">>", "/", "%"):
        dual = {"+": "-", "-": "+", "&": "|", "|": "&", "<<": ">>", ">>": "<<", "/": "%", "%": "/"}[op]
        return [dual, ty, *args], op + " -> " + dual
    return ["~", ty, e], "complement value"


class Lower:
    def __init__(self, n):
        self.n = n
        self.eq = []
        self.domain = []
        self.prefix = "ssa!"
        self.writes = {}
        self.env = {}

    def bind(self, x):
        y = z.Const(self.prefix + str(len(self.eq)), x.sort())
        self.eq.append(y == x)
        return y

    def apply(self, e, a):
        op, ty, *args = e
        w = bits(ty, self.n)
        sort = z.BoolSort() if ty == "b" else z.BitVecSort(w)
        if op.startswith("v:"):
            if op[2:] in self.env:
                return self.env[op[2:]]
            return z.Const(op + ":" + ty, sort)
        if op.startswith("#"):
            return z.BoolVal(int(op[1:]) != 0) if ty == "b" else z.BitVecVal(int(op[1:]), w)
        if op in ("Max", "Min"):
            u = ty[0] == "u"
            value = (1 << (w - int(not u))) - 1 if op == "Max" else (0 if u else -(1 << (w - 1)))
            return z.BitVecVal(value, w)
        if op.startswith("fn:"):
            if not a:
                return z.Const(op, sort)
            return z.Function(op, *(x.sort() for x in a), sort)(*a)
        x = a[0]
        if op == "not":
            return z.Not(truth(x))
        if op == "~":
            return ~x
        if op == "neg":
            return -x
        if op in ("cast", "bits"):
            return resize(x, w, args[0][1].startswith("i"))
        y = a[1]
        u = args[0][1].startswith("u")
        if op == "&&":
            return z.And(truth(x), truth(y))
        if op == "||":
            return z.Or(truth(x), truth(y))
        if op == "==":
            return x == y
        if op == "!=":
            return x != y
        if op == "<":
            return z.ULT(x, y) if u else x < y
        if op == "<=":
            return z.ULE(x, y) if u else x <= y
        if op == ">":
            return z.UGT(x, y) if u else x > y
        if op == ">=":
            return z.UGE(x, y) if u else x >= y
        if op == "+":
            return x + y
        if op == "-":
            return x - y
        if op == "*":
            return x * y
        if op == "/":
            return z.UDiv(x, y) if u else x / y
        if op == "%":
            return z.URem(x, y) if u else z.SRem(x, y)
        if op == "&":
            return x & y
        if op == "|":
            return x | y
        if op == "^":
            return x ^ y
        if op == "<<":
            return x << resize(y, x.size())
        if op == ">>":
            y = resize(y, x.size())
            return z.LShR(x, y) if u else x >> y
        raise Unsupported(op)

    def spec(self, e):
        # Map signed two's complement to unsigned rank by rotating
        # the sign half. Both comparisons now use unsigned lexicographic order.
        op = e[0]
        args = [self.spec(x) for x in e[2:]]
        if op in ("<", ">=", "<=", ">") and z.is_bv(args[0]):
            a, b = args
            if e[2][1][0] != "u":
                sign = 1 << (a.size() - 1)
                a, b = a ^ sign, b ^ sign
            return {"<": z.ULT, ">": z.UGT, "<=": z.ULE, ">=": z.UGE}[op](a, b)
        if op in ("+", "-"):
            a, b = (z.ZeroExt(1, t) for t in args)
            return z.Extract(args[0].size() - 1, 0, a + b if op == "+" else a - b)
        return self.apply(e, args)

    def run(self, e, pc=True):
        """Build circuit equations; only evaluated operands incur definedness obligations."""
        op = e[0]
        if target(e) in self.writes:
            return self.writes[target(e)]
        if op in ("&&", "||"):
            a = truth(self.run(e[2], pc))
            right = z.And(pc, a if op == "&&" else z.Not(a))
            b = truth(self.run(e[3], right))
            return self.bind(z.If(a, b, False) if op == "&&" else z.If(a, True, b))
        a = [self.run(x, pc) for x in e[2:]]
        if op in ("/", "%"):
            x, y = a
            self.domain.append(z.Implies(pc, y != 0))
            if e[1][0] == "i":
                self.domain.append(z.Implies(pc, z.Or(x != 1 << (x.size() - 1), y != -1)))
        if op in ("<<", ">>"):
            self.domain.append(z.Implies(pc, z.ULT(a[1], a[0].size())))
        return self.bind(self.apply(e, a))


def immediate(m):
    return m["tests"][0] if "tests" in m else m["values"][0][1]


def build(m, c, n, variant):
    """Return transition relation, bad post-state and optional branch probe."""
    if (m["kind"], m["site"]) != (c["kind"], c["site"]):
        raise Unsupported("changed observation")
    l = Lower(n)
    if variant:
        l.prefix = "mut!"
    bad = []
    probe = None
    e = immediate(m)
    change = "original"
    if variant == 1:
        e, change = mutate(e)
    elif variant == 2:
        e, change = (
            (["not", "b", e], "negate guard") if "tests" in m else (["~", e[1], e], "complement result")
        )
    if "tests" in m:
        if m["actions"] != c["effects"]:
            raise Unsupported("changed branch destination")
        live = z.BoolVal(True)
        hits = []
        for i, test in enumerate(m["tests"]):
            choice = truth(l.run(test if i else e, live))
            if not i:
                probe = choice
            hits.append(l.bind(z.And(live, choice)))
            live = l.bind(z.And(live, z.Not(choice)))
        hits.append(live)
        if len(hits) != len(c["paths"]):
            raise Unsupported("changed control flow")
        for hit, req in zip(hits, c["paths"]):
            region = z.And(*(truth(l.spec(x)) for x in req))
            bad.append(hit != region)
    else:
        keys = list(c["post"])
        if set(keys) != {d for d, x in m["values"]}:
            raise Unsupported("changed effect")
        # The observed projection is a finite register file. Check each bound
        # slot plus an arbitrary untouched slot (frame rule).
        old = z.Array("before", z.BitVecSort(16), z.BitVecSort(64))
        mem = old
        for i, (dst, x) in enumerate(m["values"]):
            value = l.run(x if i else e)
            mem = l.bind(z.Store(mem, keys.index(dst), resize(value, 64)))
            if m["kind"] in ("init", "write", "roundtrip"):
                read = z.Select(mem, keys.index(dst))
                l.writes[dst] = truth(read) if z.is_bool(value) else resize(read, value.size())
        for j, k in enumerate(keys):
            bad.append(z.Select(mem, j) != resize(l.spec(c["post"][k]), 64))
        q = z.BitVec("other_slot", 16)
        bad.append(z.And(z.UGE(q, len(keys)), z.Select(mem, q) != z.Select(old, q)))
        if m["kind"] == "roundtrip":
            bad.append(l.run(m["read"]) != l.spec(next(iter(c["post"].values()))))
    return l.eq + l.domain, z.Or(*bad), probe, change


class Checker:
    def __init__(self):
        self.solver = z.Then("simplify", "solve-eqs", "simplify", "smt").solver()
        self.solver.set(timeout=5000)

    def query(self, *constraints):
        s = self.solver
        s.push()
        try:
            s.add(*constraints)
            result = s.check()
            if result == z.unknown:
                retry = z.Then("simplify", "solve-eqs", "simplify", "smt").solver()
                retry.set(timeout=15000)
                retry.add(*constraints)
                result = retry.check()
                if result == z.unknown:
                    raise RuntimeError(retry.reason_unknown())
            return result
        finally:
            s.pop()

    def verify(self, m, c, widths):
        mutations = []
        for n in widths:
            transition, bad, probe, _ = build(m, c, n, 0)
            if self.query(*transition, bad) != z.unsat:
                raise Unsupported("SAT postcondition")
            # Fixed-domain feasibility is checked separately from the mutant.
            if probe is not None:
                for choice in (probe, z.Not(probe)):
                    if self.query(*transition, choice) != z.sat:
                        raise Unsupported("constant branch")
            elif self.query(*transition) != z.sat:
                raise Unsupported("empty domain")
            fixed = transition
            for variant in (1, 2):
                transition, bad, _, name = build(m, c, n, variant)
                if self.query(*fixed, *transition, bad) == z.sat:
                    mutations.append(name)
                    break
            else:
                raise Unsupported("surviving mutant")
        return ",".join(dict.fromkeys(mutations))
