"""Operational SSA and a frozen, declarative observation spec for each slice.

Checks are local to a program point. Branch contracts partition the incoming
state. Data contracts map registers or fields to terms over the incoming state.
Opaque values are equality-only handles, calls are per-site response functions.
"""

import z3 as z
from laws import data_errors, branch_errors
from terms import Unsupported, REL, lit, leaf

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
        if op == "default":
            tag = self.apply(["fn:some", "b"], [x])
            payload = self.apply(["fn:unwrap", ty], [x])
            return z.If(tag, payload, a[1])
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
        if op in ("checkedLeft", "checkedRight"):
            return z.If(z.UGE(y, w), a[2], x << y if op == "checkedLeft" else z.LShR(x, y))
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
                raise RuntimeError(s.reason_unknown())
            return result
        finally:
            s.pop()

    def prove(self, m, c):
        widths = (32, 64) if m.get("abi") or "'un'" in str(m) or "'in'" in str(m) else (64,)
        choices = set()
        for width in widths:
            base, wrong, guard = compile_vc(m, c, width, False)
            if self.query(*base, wrong) != z.unsat:
                raise ValueError("postcondition violated")
            if self.query(*base) != z.sat:
                raise ValueError("empty domain")
            if guard is not None:
                for b in (True, False):
                    if self.query(*base, guard == b) == z.sat:
                        choices.add(b)
            alt, violation, _ = compile_vc(edit(m)[0], c, width, True)
            if self.query(*base, *alt, violation) != z.sat:
                raise ValueError("mutant survived")
        if "tests" in m and len(choices) != 2:
            raise ValueError("constant first edge")


def freeze(m):
    c = {k: v for k, v in m.items() if k not in ("tests", "values")}
    if "tests" in m:
        # Each row says when to reject this arm and try the next.
        c["reject"] = [normalize(g, True) for g in m["tests"]]
    else:
        post = {}
        for dst, x in m["values"]:
            post[dst] = normalize(substitute(x, post))
        c["post"] = post
    c["mutation"] = edit(m)[1]
    return c


def edit(m):
    """A single edit to the operational tree, leaving the frozen spec alone."""
    if "tests" in m:
        g, *tail = m["tests"]
        if g[0] in DUAL:
            changed = [DUAL[g[0]], *g[1:]]
            reason = g[0] + " to " + DUAL[g[0]]
        else:
            changed = ["not", "b", g]
            reason = "invert first " + m["kind"] + " guard"
        return dict(m, tests=[changed, *tail]), reason
    kind = m["kind"]
    vals = list(m["values"])
    if kind in ("unit", "fallthrough"):
        return (
            dict(m, kind="throw", event="Exception"),
            "replace implicit normal exit with throw Exception()",
        )
    if kind == "throw":
        return (
            dict(m, kind="fallthrough", values=[]),
            "replace throw " + m["event"] + " with normal exit",
        )
    if kind == "call" and not vals:
        return dict(m, kind="fallthrough"), "delete invocation of " + m["event"]
    if kind in ("fields", "write", "call", "interpolate") and (
        kind != "write" or vals[0][1][0] not in ("+", "-")
    ):
        if len(vals) > 1 and vals[0][1] != vals[1][1] and vals[0][1][1] == vals[1][1][1]:
            vals[:2] = [[vals[0][0], vals[1][1]], [vals[1][0], vals[0][1]]]
            return dict(m, values=vals), "swap " + vals[0][0] + " and " + vals[1][0]
        key, x = vals[0]
        vals[0] = [key, lit(int(x[0] == "#0"), x[1])]
        return dict(m, values=vals), "replace " + key + " operand with " + vals[0][1][0][1:]
    k, x = vals[0]
    ops = {
        **DUAL,
        "+": "-",
        "-": "+",
        "&": "|",
        "|": "&",
        "fn:operator+": "fn:operator-",
        "fn:operator-": "fn:operator+",
    }
    if kind == "mask":
        changed = ["checkedRight" if x[0] == "checkedLeft" else "checkedLeft", *x[1:]]
        reason = "exchange checked left/right shift"
    elif kind == "bytes":
        vals[0], vals[1] = [[vals[0][0], vals[1][1]], [vals[1][0], vals[0][1]]]
        return dict(m, values=vals), "swap byte destinations 0 and 1"
    elif kind == "hex":
        changed = x[:2] + [["|", *x[2][1:]]]
        reason = "high nibble AND to OR"
    elif x[0] in ops:
        changed = [ops[x[0]], *x[1:]]
        reason = x[0] + " to " + changed[0]
    elif x[0].startswith("#"):
        changed = lit(int(x[0][1:]) ^ 1, x[1])
        reason = "toggle literal bit 0"
    elif x[1] == "b":
        changed = ["not", "b", x]
        reason = "negate predicate"
    else:
        changed = lit(0, x[1])
        reason = "replace " + k + " operand with zero"
    vals[0] = [k, changed]
    return dict(m, values=vals), reason


def ordering(l, d, hits):
    """Independent mathematical relation on ranks LT=0, EQ=1, GT=2."""
    owner, op = d["order"].split(".")
    a, b = l.spec(leaf("this")), l.spec(leaf("other"))
    if owner == "Comparable":
        a = l.spec(["fn:.compare@1", "?", leaf("this"), leaf("other")])
        b = z.BitVecVal(1, 64)
    l.domain.extend([z.ULE(a, 2), z.ULE(b, 2)])
    if op == "compare":
        rank = {"LT": 0, "EQ": 1, "GT": 2}
        out = sum(z.If(h, rank[v], 0) for h, v in zip(hits, d["actions"]))
        return out != z.If(a < b, 0, z.If(a > b, 2, 1))
    out = z.Or(*[h for h, v in zip(hits, d["actions"]) if v == "true"])
    return out != {"==": a == b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]


def dispatch(l, m, c):
    if m["actions"] != c["actions"] or len(m["tests"]) != len(c["reject"]):
        raise ValueError("successors changed")
    # Sequential SSA enables vs an independently lowered, right-folded
    # decision table. Observe which later expressions were evaluated as well.
    live = z.BoolVal(True)
    hits = []
    for t in m["tests"]:
        g = truth(l.run(t, live))
        hits.append(l.bind(z.And(live, g)))
        live = l.bind(z.And(live, z.Not(g)))
    hits.append(live)
    expected = z.BitVecVal(len(hits) - 1, 16)
    for i in reversed(range(len(c["reject"]))):
        expected = z.If(truth(l.spec(c["reject"][i])), expected, z.BitVecVal(i, 16))
    wrong = [h != (expected == i) for i, h in enumerate(hits)]
    if "order" in c:
        wrong.append(ordering(l, c, hits))
    if c.get("abi"):
        wrong.append(hits[0] != (l.n == 32))
    if c["kind"] == "coalesce":
        # A fallback must be evaluated exactly when every earlier tag was None.
        for i in range(1, len(hits)):
            wrong.append(z.Or(*hits[i:]) != z.And(*(truth(l.spec(e)) for e in c["reject"][:i])))
    wrong.extend(branch_errors(l, m, hits))
    return z.Or(*wrong), hits[0]


def transfer(l, m, c):
    # Entry into the selected block is normal. An exception leaves via the
    # exceptional continuation. Only calls append to the local call trace.
    k = m["kind"]
    counter = z.BitVec("priorCalls", 64)
    after = l.bind(counter + (1 if k == "call" else 0))
    exception = l.bind(z.BoolVal(k == "throw"))
    normal, abrupt = z.BitVecs("returnPC catchPC", 32)
    l.domain.append(normal != abrupt)
    successor = l.bind(z.If(exception, abrupt, normal))
    wrong = [
        successor != (abrupt if c["kind"] == "throw" else normal),
        after - counter != (1 if c["kind"] == "call" else 0),
    ]
    keys = list(c["post"])
    # An unexpected write during source differential testing belongs to the
    # frame, even if the old block had no declared destinations.
    slots = keys + sorted({dst for dst, _ in m["values"]} - set(keys))
    width = max([64] + [bits(e[1], l.n) for e in c["post"].values()])
    before = z.Array("entry", z.BitVecSort(16), z.BitVecSort(width))
    state = before
    outputs = {}
    for dst, x in m["values"]:
        v = l.run(x)
        state = l.bind(z.Store(state, slots.index(dst), resize(v, width)))
        outputs[dst] = v
        l.writes[dst] = v
    # Read each projected field/argument and an arbitrary untouched location.
    final = l.bind(state)
    for j, key in enumerate(keys):
        wrong.append(z.Select(final, j) != resize(l.spec(c["post"][key]), width))
    q = z.BitVec("probe", 16)
    wrong.append(z.And(z.UGE(q, len(keys)), z.Select(final, q) != z.Select(before, q)))
    if k == "hex":
        n = l.spec(leaf("n", "u32"))
        hi, lo = outputs["high"], outputs["low"]
        wrong.extend(
            [z.UGE(hi, 16), z.UGE(lo, 16), hi * 16 + lo != z.ZeroExt(56, z.Extract(7, 0, n))]
        )
    wrong.extend(data_errors(l, m, outputs))
    return z.Or(*wrong), None


def compile_vc(m, c, width, mutant):
    l = Lower(width)
    if mutant:
        l.prefix = "mut!"
    wrong, g = (dispatch if "tests" in m else transfer)(l, m, c)
    return l.eq + l.domain, wrong, g


def check(solver, m, c):
    for key in (
        "kind",
        "site",
        "event",
        "order",
        "template",
        "abi",
        "prefix",
        "resource",
        "handles",
        "orderBy",
        "sentinels",
    ):
        if m.get(key) != c.get(key):
            raise ValueError(("changed " + key, m.get(key), c.get(key)))
    if "values" in m and set(c["post"]) != {dst for dst, x in m["values"]}:
        raise ValueError("different destinations")
    if edit(m)[1] != c["mutation"]:
        raise ValueError("mutant changed")
    solver.prove(m, c)


def render(e):
    op, ty, *args = e
    if op.startswith("fn:"):
        return op[3:] + "(" + ", ".join(render(x) for x in args) + ")"
    if not args:
        return op.removeprefix("v:").removeprefix("#")
    if len(args) == 1:
        return (ty if op == "cast" else op) + "(" + render(args[0]) + ")"
    return "(" + (" " + op + " ").join(render(x) for x in args) + ")"


def summary(m):
    if "tests" in m:
        detail = render(m["tests"][0])[:90] + " -> " + m["actions"][0][:72]
    elif m["values"]:
        dst, val = m["values"][0]
        detail = m.get("event", "") + " " + dst + " <- " + render(val)[:110]
    else:
        detail = m.get("event", "normal exit, unchanged frame and call count")
    return " ".join(f"L{m['site']} {m['kind']} {detail}".split())
