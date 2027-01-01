"""Views of a lowered unit used by the handcrafted invariants."""
import re

import z3

W = z3.BitVecSort(64)
And, Or, Not, Implies, If, ULE, ULT, BV = z3.And, z3.Or, z3.Not, z3.Implies, z3.If, z3.ULE, z3.ULT, z3.BitVecVal


def T(x):
    return x if z3.is_bool(x) else x != 0


def const(n):
    return z3.BitVec(n, 64)


def push(x, f, memo=None):
    """Apply f below the ite structure of a term."""
    memo = {} if memo is None else memo
    k = x.get_id()
    if k not in memo:
        memo[k] = If(x.arg(0), push(x.arg(1), f, memo), push(x.arg(2), f, memo)) if z3.is_app_of(x, z3.Z3_OP_ITE) else f(x)
    return memo[k]


def tag(x):
    """Name of an application without its V:/M: prefix, receiver dot and argument labels."""
    return re.sub(r"^[VM]:\.?", "", x.decl().name()).split("(")[0]


class Unit:
    def __init__(self, terms, out):
        self.kind, self.ret, self.mem, *self.state = [terms[i] for i in out]

    # -- effects along the memory token
    def fold(self, base, step, x=None):
        memo = {}

        def go(m):
            k = m.get_id()
            if k not in memo:
                if z3.is_app_of(m, z3.Z3_OP_ITE):
                    memo[k] = If(m.arg(0), go(m.arg(1)), go(m.arg(2)))
                elif m.num_args() == 0:
                    memo[k] = base
                else:
                    memo[k] = step(tag(m), m, go(m.arg(0)))
            return memo[k]

        return go(self.mem if x is None else x)

    def did(self, pat, *args):
        ok = lambda m: And([m.arg(i) == v for i, v in enumerate(args, 1) if v is not None]) if args else z3.BoolVal(True)
        return self.fold(z3.BoolVal(False), lambda n, m, r: Or(ok(m), r) if n == pat else r)

    def count(self, pat):
        return self.fold(BV(0, 64), lambda n, m, r: r + 1 if n == pat else r)

    def before(self, a, b):
        """Every effect b happens after some effect a."""
        return self.fold(z3.BoolVal(True), lambda n, m, r: And(r, self.fold(z3.BoolVal(False), lambda k, _, q: z3.BoolVal(True) if k == a else q, m.arg(0))) if n == b else r)

    def entry(self, field):
        return z3.Function("G:" + field, W, W)(const("mem0"))

    def final(self, field):
        """Last value stored in a field of this, or its entry value."""
        return self.fold(self.entry(field), lambda n, m, r: m.arg(1) if n == "S:" + field else r)

    # -- atoms
    def apps(self, pat, *args):
        """Applications in evaluation order, shallowest memory first."""
        seen, out, todo = set(), [], [self.kind, self.ret, self.mem, *self.state]
        while todo:
            x = todo.pop()
            if x.get_id() in seen:
                continue
            seen.add(x.get_id())
            todo += x.children()
            if z3.is_app(x) and x.num_args() and not x.decl().name().startswith("M:") and tag(x) == pat:
                if all(a is None or i < x.num_args() and x.arg(i).eq(const(a) if isinstance(a, str) else a) for i, a in enumerate(args, 1)):
                    out.append((depth(x.arg(0)), x.sexpr(), x))
        return [x for _, _, x in sorted(out, key=lambda t: t[:2])]

    def val(self, pat, *args, nth=0):
        xs = self.apps(pat, *args)
        if len(xs) <= nth:
            raise LookupError(f"no source term {pat} {args}")
        return xs[nth]

    def some(self):
        return push(self.ret, lambda x: z3.BoolVal(True) if x.decl().name() == "Some" else z3.BoolVal(False) if x.decl().name() == "None" else z3.Function("isSome", W, W)(x) != 0)

    def payload(self):
        return push(self.ret, lambda x: x.arg(0) if x.decl().name() == "Some" else const("noPayload"))

    def item(self, i):
        return push(self.ret, lambda x: x.arg(i) if x.decl().name() == "tuple" else const(f"noItem{i}"))


def depth(m, memo={}):
    n = 0
    while z3.is_app(m) and m.num_args() and n < 5000:
        m = m.arg(1 if z3.is_app_of(m, z3.Z3_OP_ITE) else 0)
        n += 1
    return n


def isSome(x):
    return z3.Function("isSome", W, W)(x) != 0


def unwrap(x):
    return z3.Function("unwrap", W, W)(x)


def part(x, i):
    return z3.Function(f"P{i}", W, W)(x)
