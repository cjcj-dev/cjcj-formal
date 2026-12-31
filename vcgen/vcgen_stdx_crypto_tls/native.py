"""Symbolic execution of native bodies, safety obligations, and source-level mutants.

A body becomes one (return, heap) pair over BV64 terms. Calls and memory writes thread an uninterpreted heap,
so order, arguments and guards of every effect are observable. `goto`, `break`, `continue` and `switch` use one
jump register. A loop is cut at its head: written locals and the heap are havocked, then one iteration runs.
"""
import re
import time

import z3 as z

FREE = re.compile(r"^(free|delete|CRYPTO_free|DYN_\w+_free(_all)?|\w*[a-z]Free(Extern)?|Free\w+|DYN_OPENSSL_free)$")
ALLOC = re.compile(r"^(malloc|calloc|realloc|strdup|MallocDynMsg|DYN_\w+_new(_\w+)?|DYN_\w*(OPENSSL_malloc|OPENSSL_strdup|CRYPTO_malloc))$")
INT = {"uint8_t": (8, 0), "unsigned char": (8, 0), "uint16_t": (16, 0), "uint32_t": (32, 0), "unsigned int": (32, 0), "unsigned": (32, 0), "int": (32, 1),
       "int8_t": (8, 1), "int32_t": (32, 1), "int16_t": (16, 1)}


class Graph:
    """Hash-consed term DAG. JSON-serializable, so contracts store terms and not solver results."""

    def __init__(self):
        self.nodes, self.ids = [], {}

    def __call__(self, op, *a):
        if op == "ite":
            c, x, y = a
            if x == y or self.nodes[c] == ("num", 1):
                return x
            if self.nodes[c] == ("num", 0):
                return y
        key = (op,) + a
        if key not in self.ids:
            self.ids[key] = len(self.nodes)
            self.nodes.append(key)
        return self.ids[key]


def children(n):
    return [] if n[0] in ("num", "var") else list(n[2:] if n[0] == "uf" else n[1:])


class Exec:
    def __init__(self, params):
        self.g = Graph()
        self.env = {n: self.g("var", n) for n, _ in params}
        self.types = dict(params)
        self.heap = self.g("var", "heap0")
        self.live = self.g("num", 1)
        self.jump = self.g("num", 0)
        self.ret = self.g("var", "no_return")
        self.sites, self.labels, self.own, self.nloop = [], {}, {}, 0
        self.tested = set()
        self.stack = []

    # ---- helpers
    def num(self, n):
        return self.g("num", n & (1 << 64) - 1)

    def truth(self, x):
        n = self.g.nodes[x]
        if n[0] in ("eq", "ne", "slt", "sle", "and", "or", "not"):
            return x
        return self.num(int(n[1] != 0)) if n[0] == "num" else self.g("ne", x, self.num(0))

    def neg(self, x):
        n = self.g.nodes[x]
        return self.num(1 - n[1]) if n[0] == "num" else n[1] if n[0] == "not" else self.g("not", x)

    def conj(self, a, b):
        for x, y in ((a, b), (b, a)):
            if self.g.nodes[x][0] == "num":
                return y if self.g.nodes[x][1] else x
        return a if a == b else self.g("and", a, b)

    def active(self):
        j = self.g.nodes[self.jump]
        idle = self.num(int(j[1] == 0)) if j[0] == "num" else self.g("eq", self.jump, self.num(0))
        return self.conj(self.live, idle)

    def label(self, n):
        return self.num(self.labels.setdefault(n, len(self.labels) + 1))

    def leave(self, target):
        self.jump = self.g("ite", self.active(), self.label(target), self.jump)

    def land(self, target):
        hit = self.g("eq", self.jump, self.label(target))
        self.jump = self.g("ite", hit, self.num(0), self.jump)

    def effect(self, name, *args):
        old = self.heap
        self.heap = self.g("ite", self.active(), self.g("uf", name, *args, old), old)

    def save(self):
        return dict(self.env), self.heap, self.live, self.jump, self.ret, dict(self.own)

    def load(self, s):
        self.env, self.heap, self.live, self.jump, self.ret, self.own = dict(s[0]), *s[1:5], dict(s[5])

    def merge(self, c, a, b):
        ite = lambda x, y: self.g("ite", c, x, y)
        env = {}
        for k in {**a[0], **b[0]}:
            x, y = a[0].get(k), b[0].get(k)
            env[k] = ite(x, y) if x is not None and y is not None else x if y is None else y
        zero = self.num(0)
        own = {k: ite(a[5].get(k, zero), b[5].get(k, zero)) for k in {**a[5], **b[5]}}
        self.load((env, ite(a[1], b[1]), ite(a[2], b[2]), ite(a[3], b[3]), ite(a[4], b[4]), own))

    def fork(self, c, yes, no):
        start = self.save()
        x = yes()
        a = self.save()
        self.load(start)
        y = no()
        self.merge(c, a, self.save())
        return self.g("ite", c, x, y) if x is not None and y is not None else None

    # ---- memory
    def read(self, field, base, heap, depth=0):
        n = self.g.nodes[heap]
        if depth < 12:
            if n[0] == "ite":
                return self.g("ite", n[1], self.read(field, base, n[2], depth + 1), self.read(field, base, n[3], depth + 1))
            if n[0] == "uf" and n[1].startswith("store ."):
                if n[1] == "store " + field and n[2] == base:
                    return n[3]
                if field[0] == "." and n[1] != "store " + field:
                    return self.read(field, base, n[4], depth + 1)
        return self.g("uf", "load " + field, base, heap)

    def deref(self, e, p):
        if e[0] in ("id", "mem", "call", "cast", "asg") and e != ("id", "this"):
            self.sites.append((self.name(e), self.active(), p))

    def name(self, e):
        return e[1] if e[0] == "id" else self.name(e[1]) + e[3] + e[2] if e[0] == "mem" else self.name(e[-1]) if e[0] == "cast" else \
            self.name(e[1]) + "()" if e[0] == "call" else e[0]

    def assign(self, l, v):
        if l[0] == "id":
            if l[1] in self.env:
                self.env[l[1]] = self.g("ite", self.active(), v, self.env[l[1]])
            else:
                self.escape(v)
                self.effect("store ." + l[1], self.num(0), v)
        elif l[0] == "mem":
            if l[3] == "." and l[1][0] == "id" and l[1][1] in self.env:
                self.assign(l[1], self.g("uf", "update ." + l[2], self.env[l[1][1]], v))
            else:
                b = self.eval(l[1])
                if l[3] == "->":
                    self.deref(l[1], b)
                self.escape(v)
                self.effect("store ." + l[2], b, v)
        elif l[0] in ("un", "idx"):
            b = self.eval(l[2] if l[0] == "un" else l[1])
            if l[0] == "un" and l[1] != "*":
                raise SyntaxError("lvalue " + l[1])
            self.deref(l[2] if l[0] == "un" else l[1], b)
            i = self.eval(l[2]) if l[0] == "idx" else self.num(0)
            self.escape(v)
            self.effect("store []", b, i, v)
        elif l[0] == "cast":
            self.assign(l[2], v)
        else:
            raise SyntaxError("lvalue " + l[0])

    def escape(self, v):
        for k in self.own:
            if self.env.get(k) == v:
                self.own[k] = self.conj(self.own[k], self.neg(self.active()))

    # ---- expressions
    def arith(self, op, a, b):
        g = self.g
        if op == "==":
            return g("eq", a, b)
        if op == "!=":
            return g("ne", a, b)
        if op == "<":
            return g("slt", a, b)
        if op == ">":
            return g("slt", b, a)
        if op == "<=":
            return g("sle", a, b)
        if op == ">=":
            return g("sle", b, a)
        if op in ("/", "%"):
            if g.nodes[b][0] != "num":
                self.sites.append(("divisor", self.active(), b))
        return g({"+": "add", "-": "sub", "*": "mul", "/": "div", "%": "rem", "&": "band", "|": "bor", "^": "bxor", "<<": "shl", ">>": "shr"}[op], a, b)

    def cast(self, ty, v):
        w = " ".join(x for x in ty.split() if x not in ("const", "volatile"))
        return self.g("trunc", self.num(INT[w][0]), self.num(INT[w][1]), v) if w in INT else v

    def eval(self, e):
        g, k = self.g, e[0]
        if k == "num":
            return self.num(e[1])
        if k == "str":
            return g("var", "str " + e[1])
        if k == "sizeof":
            return g("var", "sizeof " + e[1])
        if k == "id":
            n = e[1]
            if n in ("NULL", "nullptr", "false"):
                return self.num(0)
            if n == "true":
                return self.num(1)
            if n in self.env:
                return self.env[n]
            if n == "this" or n.isupper() or "::" in n or re.match(r"(DYN_)?[A-Z]", n):
                return g("var", n)
            return self.read("." + n, self.num(0), self.heap)
        if k == "comma":
            self.eval(e[1])
            return self.eval(e[2])
        if k == "cast":
            return self.cast(e[1], self.eval(e[2]))
        if k == "lambda":
            return g("uf", "closure " + e[1], *[self.env[n] for n in e[2] if n in self.env], self.heap)
        if k == "un":
            op, x = e[1], e[2]
            if op == "!":
                return self.neg(self.truth(self.eval(x)))
            if op == "&":
                if x[0] == "id":
                    return g("var", "&" + x[1])
                if x[0] == "idx":
                    return g("uf", "address []", self.eval(x[1]), self.eval(x[2]))
                if x[0] == "mem":
                    base = g("var", "&" + x[1][1]) if x[3] == "." and x[1][0] == "id" else self.eval(x[1])
                    return g("uf", "address ." + x[2], base)
                return g("uf", "address", self.eval(x))
            if op == "*":
                b = self.eval(x)
                self.deref(x, b)
                return g("uf", "load []", b, self.num(0), self.heap)
            if op in ("++", "--"):
                v = self.arith(op[0], self.eval(x), self.num(1))
                self.assign(x, v)
                return v
            v = self.eval(x)
            return v if op == "+" else self.arith("-", self.num(0), v) if op == "-" else self.arith("^", v, self.num(-1))
        if k == "post":
            old = self.eval(e[2])
            self.assign(e[2], self.arith(e[1][0], old, self.num(1)))
            return old
        if k == "bin":
            if e[1] in ("&&", "||"):
                a = self.truth(self.eval(e[2]))
                rhs = lambda: self.truth(self.eval(e[3]))
                return self.fork(a, rhs, lambda: self.num(0)) if e[1] == "&&" else self.fork(a, lambda: self.num(1), rhs)
            a = self.eval(e[2])
            return self.arith(e[1], a, self.eval(e[3]))
        if k == "cond":
            return self.fork(self.truth(self.eval(e[1])), lambda: self.eval(e[2]), lambda: self.eval(e[3]))
        if k == "asg":
            v = self.eval(e[3])
            if e[1] != "=":
                v = self.arith(e[1][:-1], self.eval(e[2]), v)
            if e[2][0] == "id" and e[2][1] in self.env:
                v = self.cast(self.types.get(e[2][1], ""), v)
            self.assign(e[2], v)
            if e[2][0] == "id":
                self.owns(e[2][1], e[3], v)
            return v
        if k == "idx":
            b, i = self.eval(e[1]), self.eval(e[2])
            self.deref(e[1], b)
            return g("uf", "load []", b, i, self.heap)
        if k == "mem":
            b = self.eval(e[1])
            if e[3] == ".":
                return g("uf", "member ." + e[2], b, self.heap)
            self.deref(e[1], b)
            return self.read("." + e[2], b, self.heap)
        if k == "call":
            return self.call(e)
        raise SyntaxError("expression " + k)

    def call(self, e):
        f, args, base = e[1], [], None
        if f[0] == "id" and f[1] not in self.env:
            name = f[1]
        elif f[0] == "mem":
            name = f[3] + f[2]
            b = self.eval(f[1])
            args.append(b)
            if f[3] == "->":
                self.deref(f[1], b)
            elif f[1][0] == "id" and f[1][1] in self.env:
                base = f[1][1]
        else:
            name = "indirect"
            p = self.eval(f)
            self.deref(f, p)
            args.append(p)
        args += [self.eval(a) for a in e[2]]
        if name in ("aggregate",) or name.startswith("designated"):
            return self.g("uf", name, *args)
        v = self.g("uf", "result " + name, *args, self.heap)
        self.effect("call " + name, *args)
        for a in e[2]:
            while a[0] == "cast":
                a = a[2]
            if a[0] == "un" and a[1] == "&" and a[2][0] == "id" and a[2][1] in self.env:
                self.assign(a[2], self.g("uf", "out " + a[2][1], self.heap))
        if base:
            self.assign(("id", base), self.g("uf", "object", self.env[base], self.heap))
        if FREE.match(name):
            for a in args:
                self.escape(a)
        return v

    def owns(self, name, e, v):
        while e[0] == "cast":
            e = e[2]
        if e[0] == "call" and e[1][0] == "id" and ALLOC.match(e[1][1]) and name in self.env:
            self.own[name] = self.g("ite", self.active(), self.g("ne", v, self.num(0)), self.own.get(name, self.num(0)))

    # ---- statements
    def written(self, s, out):
        if isinstance(s, (tuple, list)):
            if s and s[0] in ("asg", "post") or s and s[0] == "un" and s[1] in ("++", "--", "&"):
                x = s[2]
                while isinstance(x, tuple) and x[0] in ("mem", "idx", "cast"):
                    x = x[2] if x[0] == "cast" else x[1]
                if isinstance(x, tuple) and x[0] == "id":
                    out.add(x[1])
            if s and s[0] == "mem" and s[1][0] == "id" and s[3] == ".":
                out.add(s[1][1])
            for x in s:
                self.written(x, out)
        return out

    def loop(self, cond, body, step, first=False):
        self.nloop += 1
        k = f"loop{self.nloop}"
        entry = self.heap
        self.heap = self.g("ite", self.active(), self.g("uf", k + " head", entry), entry)
        for v in sorted(self.written((cond, body, step), set())):
            if v in self.env:
                self.env[v] = self.g("ite", self.active(), self.g("uf", k + " " + v, self.env[v], entry), self.env[v])
        start = self.save()
        c = self.num(1) if first else self.truth(self.eval(cond))
        self.live, keep = self.conj(self.live, c), self.live
        if self.g.nodes[self.live] == ("num", 0) and self.g.nodes[keep] != ("num", 0):
            self.live = keep
            return
        self.stack += [("break", k + "b"), ("continue", k + "c")]
        self.run(body)
        self.stack = self.stack[:-2]
        self.land(k + "c")
        for s in step:
            self.run(s)
        if first:
            self.effect(k + " test", self.truth(self.eval(cond)))
        else:
            self.effect(k + " again", c)
        self.land(k + "b")
        after = self.live
        entered = self.conj(keep, c)
        # Paths that never enter stay live. Paths that returned inside the body do not.
        self.live = self.g("ite", entered, after, keep)
        done = self.save()
        self.merge(entered, done, (start[0], start[1], keep, start[3], start[4], start[5]))
        self.live = self.g("ite", entered, after, keep)

    def run(self, s):
        k = s[0]
        if k == "block":
            for x in s[1]:
                self.run(x)
        elif k == "decl":
            _, n, ty, init = s
            self.types[n] = ty
            self.env[n] = self.g("var", "uninitialized " + n)
            if "static" in ty.split() and "const" not in ty.split():  # Persists between calls; the initializer ran long ago.
                self.env[n] = self.read(".static " + n, self.num(0), self.heap)
            elif init is not None:
                v = self.cast(ty, self.eval(init))
                if ty.endswith("]"):
                    v = self.g("uf", "array", v)
                self.env[n] = v
                self.owns(n, init, v)
        elif k == "expr":
            self.eval(s[1])
        elif k == "if":
            self.fork(self.truth(self.eval(s[1])), lambda: self.run(s[2]), lambda: self.run(s[3]))
        elif k in ("return", "throw"):
            v = self.eval(s[1]) if s[1] else self.num(0)
            if k == "throw":
                self.effect("throw", v)
            self.escape(v)
            on = self.active()
            self.ret = self.g("ite", on, v, self.ret)
            self.live = self.conj(self.live, self.neg(on))
        elif k == "goto":
            self.leave("goto " + s[1])
        elif k == "label":
            self.land("goto " + s[1])
        elif k in ("break", "continue"):
            target = next((t for n, t in reversed(self.stack) if n == k), None)
            if target is None:
                raise SyntaxError(k)
            self.leave(target)
        elif k == "while":
            self.loop(s[1], s[2], [])
        elif k == "for":
            self.loop(s[1], s[3], s[2])
        elif k == "do":
            if s[2] == ("num", 0):
                self.nloop += 1
                t = f"once{self.nloop}"
                self.stack += [("break", t), ("continue", t)]
                self.run(s[1])
                self.stack = self.stack[:-2]
                self.land(t)
            else:
                self.loop(s[2], s[1], [], True)
        elif k == "range":
            seq = self.eval(s[2])
            self.nloop += 1
            i = self.g("var", f"index{self.nloop}")
            self.env[s[1]] = self.g("uf", "element", seq, i, self.heap)
            self.types[s[1]] = "auto"
            self.loop(("bin", "<", ("id", f"INDEX{self.nloop}"), ("id", f"SIZE{self.nloop}")), s[3], [])
        elif k == "switch":
            v = self.eval(s[1])
            self.nloop += 1
            t = f"switch{self.nloop}"
            body = s[2][1] if s[2][0] == "block" else [s[2]]
            cases = [self.g("eq", v, self.eval(x[1])) for x in body if x[0] == "case"]
            self.leave(t + " find")
            self.stack.append(("break", t))
            q = 0
            for x in body:
                if x[0] in ("case", "default"):
                    find = self.g("eq", self.jump, self.label(t + " find"))
                    if x[0] == "case":
                        hit = cases[q]
                        q += 1
                    else:
                        hit = self.num(1)
                        for c in cases:
                            hit = self.conj(hit, self.neg(c))
                    self.jump = self.g("ite", self.conj(find, hit), self.num(0), self.jump)
                else:
                    self.run(x)
            self.stack.pop()
            self.land(t + " find")
            self.land(t)
        else:
            raise SyntaxError("statement " + k)


def execute(params, body):
    x = Exec(params)
    x.run(body)
    return x


# ---- contracts and solver
def pack(g, roots):
    """Keep only reachable terms, renumbered in dependency order."""
    order, seen, todo = [], {}, [(r, False) for r in reversed(roots)]
    while todo:
        n, done = todo.pop()
        if n in seen:
            continue
        if done:
            seen[n] = len(order)
            order.append(n)
        else:
            todo.append((n, True))
            todo += [(c, False) for c in children(g.nodes[n]) if c not in seen]
    out = []
    for n in order:
        x = g.nodes[n]
        out.append(list(x) if x[0] in ("num", "var") else [x[0], x[1], *[seen[c] for c in x[2:]]] if x[0] == "uf" else [x[0], *[seen[c] for c in x[1:]]])
    return out, [seen[r] for r in roots]


def lower(nodes, ssa=None):
    """Terms to Z3. With `ssa`, each source instruction gets its own state variable and defining equation."""
    out, eqs = [], []
    one, zero = z.BitVecVal(1, 64), z.BitVecVal(0, 64)
    b = lambda c: z.If(c, one, zero)
    for i, n in enumerate(nodes):
        k = n[0]
        a = [out[c] for c in children(n)]
        if k == "num":
            v = z.BitVecVal(n[1], 64)
        elif k == "var":
            v = z.BitVec(n[1], 64)
        elif k == "uf":
            v = z.Function(f"{n[1]}/{len(a)}", *[z.BitVecSort(64)] * (len(a) + 1))(*a) if a else z.BitVec(n[1], 64)
        elif k == "ite":
            v = z.If(a[0] != 0, a[1], a[2])
        elif k == "not":
            v = b(a[0] == 0)
        elif k in ("and", "or"):
            v = b(z.And(a[0] != 0, a[1] != 0) if k == "and" else z.Or(a[0] != 0, a[1] != 0))
        elif k in ("eq", "ne", "slt", "sle"):
            v = b({"eq": a[0] == a[1], "ne": a[0] != a[1], "slt": a[0] < a[1], "sle": a[0] <= a[1]}[k])
        elif k == "trunc":
            w, sg = nodes[n[1]][1], nodes[n[2]][1]
            v = (z.SignExt if sg else z.ZeroExt)(64 - w, z.Extract(w - 1, 0, a[2]))
        elif k in ("mul", "div", "rem"):  # Nonlinear operations stay uninterpreted; operands remain observable.
            v = z.Function(k, *[z.BitVecSort(64)] * 3)(*a)
        else:
            x, y = a
            v = {"add": lambda: x + y, "sub": lambda: x - y, "band": lambda: x & y, "bor": lambda: x | y, "bxor": lambda: x ^ y,
                 "shl": lambda: x << y, "shr": lambda: z.LShR(x, y)}[k]()
        if ssa and k not in ("num", "var"):
            s = z.BitVec(f"{ssa}{i}", 64)
            eqs.append(s == v)
            v = s
        out.append(v)
    return out, eqs


LIMIT, STRICT, BUDGET = 5000, True, None


def solve(*cs, proof=False):
    """Both engines are complete for these quantifier-free formulas; the choice affects time only."""
    if BUDGET and time.monotonic() > BUDGET:
        raise TimeoutError("generation budget")
    s = z.SolverFor("QF_AUFBV") if proof else z.SimpleSolver()
    s.set(timeout=LIMIT)
    s.add(*cs)
    r = s.check()
    if r == z.unknown and STRICT:
        raise RuntimeError(s.reason_unknown())
    return r, s


def obligations(x, contract=None):
    """Return packed program roots: ret, heap, then (active, value) per dereference and one word per owned pointer."""
    roots = [x.ret, x.heap]
    for _, a, p in x.sites:
        roots += [a, p]
    own = sorted(x.own)
    roots += [x.own[k] for k in own]
    return pack(x.g, roots) + ([n for n, _, _ in x.sites], own)


def violation(x, contract):
    nodes, roots, sites, own = obligations(x)
    terms, eqs = lower(nodes, "s")
    spec, _ = lower(contract["terms"])
    r, h = contract["post"]
    bad = [terms[roots[0]] != spec[r], terms[roots[1]] != spec[h]]
    counts = {}
    for i, name in enumerate(sites):
        q = counts[name] = counts.get(name, -1) + 1
        if [name, q] in contract["safe"]:
            bad.append(z.And(terms[roots[2 + 2 * i]] != 0, terms[roots[3 + 2 * i]] == 0))
    for i, name in enumerate(own):
        if name in contract["released"]:
            bad.append(terms[roots[2 + 2 * len(sites) + i]] != 0)
    return eqs + [z.Or(*bad)], [z.And(*eqs, b) for b in bad]


def mutate(node, kind, at):
    """Mutate the at-th eligible AST node. Returns (tree, eligible count)."""
    n = [0]

    def go(s):
        if isinstance(s, list):
            out = []
            for x in s:
                if kind == "drop effect" and isinstance(x, tuple) and x and x[0] == "expr" and x[1][0] in ("call", "asg", "cast", "post", "un"):
                    n[0] += 1
                    if n[0] - 1 == at:
                        continue
                out.append(go(x))
            return out
        if not isinstance(s, tuple) or not s:
            return s
        hit = False
        if kind in ("disable guard", "invert guard") and s[0] == "if" or kind == "change return" and s[0] == "return" and s[1] or \
                kind == "swap arguments" and s[0] == "call" and len(s[2]) > 1 and s[2][0] != s[2][1] or \
                kind == "drop initializer" and s[0] == "decl" and s[3] is not None or kind == "skip loop" and s[0] in ("while", "for", "range") or \
                kind == "drop case" and s[0] == "case":
            n[0] += 1
            hit = n[0] - 1 == at
        t = tuple(go(x) for x in s)
        if not hit:
            return t
        return {"disable guard": lambda: ("if", ("bin", "&&", t[1], ("num", 0)), *t[2:]),
                "invert guard": lambda: ("if", ("un", "!", t[1]), *t[2:]),
                "change return": lambda: ("return", ("bin", "^", ("cast", "word", t[1]), ("num", 1))),
                "swap arguments": lambda: ("call", t[1], [t[2][1], t[2][0], *t[2][2:]]),
                "drop initializer": lambda: (*t[:3], None),
                "skip loop": lambda: ("block", []),
                "drop case": lambda: ("case", ("id", "UNREACHABLE_CASE"))}[kind]()

    return go(node), n[0]


ORDER = ("disable guard", "invert guard", "drop effect", "drop case", "swap arguments", "change return", "drop initializer", "skip loop")


def generate(params, body):
    """Freeze a contract. The tight limit keeps only conditions that replay far below the 5000 ms limit."""
    global LIMIT, STRICT, BUDGET
    LIMIT, STRICT, BUDGET = 700, False, time.monotonic() + 25
    try:
        c, why, open_sites, leaks = search(params, body)
        if c:
            LIMIT, STRICT = 1500, True
            verify(params, body, c)
        return c, why, open_sites, leaks
    finally:
        LIMIT, STRICT, BUDGET = 5000, True, None


def search(params, body):
    x = execute(params, body)
    nodes, roots, sites, own = obligations(x)
    terms, _ = lower(nodes)
    c = dict(kind="native", safe=[], released=[])
    open_sites, counts = [], {}
    for i, name in enumerate(sites):
        q = counts[name] = counts.get(name, -1) + 1
        a, p = terms[roots[2 + 2 * i]], terms[roots[3 + 2 * i]]
        r, s = solve(a != 0, p == 0)
        if r == z.unsat and solve(a != 0)[0] == z.sat:
            c["safe"].append([name, q])
        elif r == z.sat:
            open_sites.append(name)
    leaks = []
    for i, name in enumerate(own):
        if solve(terms[roots[2 + 2 * len(sites) + i]] != 0)[0] == z.unsat:
            c["released"].append(name)
        else:
            leaks.append(name)
    c["terms"], c["post"] = pack(x.g, [x.ret, x.heap])
    if x.g.nodes[x.ret] == ("var", "no_return") and x.g.nodes[x.heap] == ("var", "heap0"):
        return None, "no observable effect", open_sites, leaks
    for safety in (True, False):  # Prefer a mutant that breaks a safety clause, not only the refinement.
        for kind in ORDER:
            for at in range(min(mutate(body, kind, -1)[1], 24)):
                y = execute(params, mutate(body, kind, at)[0])
                cs, parts = violation(y, c)
                if safety:
                    if len(parts) == 2 or all(solve(p)[0] != z.sat for p in parts[2:]):
                        continue
                elif solve(*cs)[0] != z.sat:
                    continue
                c["mutant"] = [kind, at]
                return c, "ok", open_sites, leaks
        if not c["safe"] and not c["released"]:
            continue
    return None, "no killed mutant", open_sites, leaks


def summary(c):
    s = f"return and ordered heap effects refine the {len(c['terms'])}-term contract"
    if c["safe"]:
        s += f"; {len(c['safe'])} dereferences non-null: " + ", ".join(sorted({n for n, _ in c["safe"]}))[:70]
    if c["released"]:
        s += "; no exit leaks " + ", ".join(c["released"])
    return s


def verify(params, body, c):
    cs, _ = violation(execute(params, body), c)
    if solve(*cs, proof=True)[0] != z.unsat:
        raise RuntimeError("positive SAT")
    tree, n = mutate(body, *c["mutant"])
    if c["mutant"][1] >= n or solve(*violation(execute(params, tree), c)[0])[0] != z.sat:
        raise RuntimeError("surviving mutant")
