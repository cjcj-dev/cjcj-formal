"""Symbolic semantics of a function AST over 64-bit words.

State: local environment, one memory token, and a latched exit (kind, value, memory).
Every call and store advances the memory token through an uninterpreted BitVec function,
so order, arity, operands and the presence of effects are all observable. Integer
operators and comparisons with a numeric operand are interpreted. Loops, lambdas and
local functions become separate units: the parent keeps an uninterpreted summary of the
unit applied to its captures, and the unit body is compared from a havoc entry state.

Merge mode (choices=None) lowers branches to ite. Path mode follows an oracle and
records the path condition. Contracts are path tables, the live side is merged.
"""
from paired_smt import check_z3
import re

import z3

M64 = (1 << 64) - 1
WIDTH = {"UInt8": 8, "UInt16": 16, "UInt32": 32, "UTF32": 32, "BlockId": 32, "ExprId": 32, "ValId": 32, "FuncId": 32}
CMP = {"==", "!=", "<", "<=", ">", ">="}


# Assumption: these calls read state without changing it. Their value still depends on the
# memory token, so a query repeated after an effect may differ. Other calls are effects.
QUERY = set(
    "Seeing SeeingDecl SeeingMacroCallDecl SeeingExpr SeeingAny SeeingDeclInScope Kind Operand OperandCount isEmpty contains "
    "TestAttr HasError IsRef IsTuple IsStruct toUIntNative Hash32 IsTyCorrect IsInitialTy IsWasm isNull IsZero ResultType TypeArg".split()
)


class Unsupported(Exception):
    pass


class Stop(Exception):
    """Path mode leaves the unit as soon as its exit is latched."""


class Terms:
    def __init__(self):
        self.t, self.ix = [], {}

    def mk(self, op, *a):
        k = (op, *a)
        if k not in self.ix:
            self.ix[k] = len(self.t)
            self.t.append(k)
        return self.ix[k]

    # Booleans: T F not and or cmp nz(value). Everything else is a word.
    def sort(self, i):
        o = self.t[i][0]
        if o == "ite":
            return self.sort(self.t[i][2])
        return "b" if o in ("T", "F", "not", "and", "or", "eq", "slt", "sle", "ult", "ule", "nz") else "v"

    def b(self, i):
        if self.sort(i) == "b":
            return i
        o = self.t[i]
        if o[0] == "b2v":
            return o[1]
        if o[0] == "c":
            return self.mk("T" if o[1] else "F")
        return self.mk("nz", i)

    def v(self, i):
        if self.sort(i) == "v":
            return i
        o = self.t[i][0]
        return self.mk("c", int(o == "T")) if o in "TF" else self.mk("b2v", i)

    def neg(self, i):
        i = self.b(i)
        o = self.t[i]
        return self.mk({"T": "F", "F": "T"}[o[0]]) if o[0] in "TF" else o[1] if o[0] == "not" else self.mk("not", i)

    def ite(self, c, a, b):
        c = self.b(c)
        if a == b:
            return a
        o = self.t[c][0]
        if o in "TF":
            return a if o == "T" else b
        if self.sort(a) != self.sort(b):
            a, b = self.v(a), self.v(b)
        return self.mk("ite", c, a, b)


def walk(e):
    if isinstance(e, (tuple, list)):
        if isinstance(e, tuple) and e and isinstance(e[0], str):
            yield e
        for x in e:
            yield from walk(x)


def names(e):
    return sorted({x[2] for x in walk(e) if x[0] == "var" and isinstance(x[2], str)})


def binders(p):
    return [x[1] for x in walk(p) if x[0] == "bind" and len(x) == 2]


class Eval:
    def __init__(self, T, ordinal, choices=None):
        self.T, self.ord, self.choices, self.pc, self.known, self.pos = T, ordinal, choices, [], {}, 0
        self.unsigned, self.num, self.track = set(), set(), []

    # state = [env, mem, exited, kind, value, exit memory]
    def start(self, params, unit):
        T = self.T
        env = {}
        for n, ty in params:
            v = T.mk("k", "p_" + n)
            if ty in WIDTH:
                v = T.mk("and64", v, T.mk("c", (1 << WIDTH[ty]) - 1))
                self.unsigned.add(v)
                self.num.add(v)
            elif re.match(r"U?Int", ty):
                self.num.add(v)
                if ty[0] == "U":
                    self.unsigned.add(v)
            env[n] = v
        z = T.mk("c", 0)
        self.params = dict(env)
        self.s = [env, T.mk("k", "mem0"), T.mk("F"), z, z, z]

    def branch(self, c, f, g):
        T = self.T
        c = T.b(c)
        o = T.t[c][0]
        if o in "TF":
            return (f if o == "T" else g)()
        if self.choices is not None:
            pol = True
            while T.t[c][0] == "not":
                c, pol = T.t[c][1], not pol
            if c in self.known:
                val = self.known[c]
            else:
                val = self.choices[self.pos] if self.pos < len(self.choices) else True
                self.pos += 1
                self.known[c] = val
                self.pc.append((c, val))
            return (f if val == pol else g)()
        s0 = self.s
        self.s = [dict(s0[0]), *s0[1:]]
        a = f()
        s1, self.s = self.s, [dict(s0[0]), *s0[1:]]
        b = g()
        s2 = self.s
        env = {}
        for k in s1[0].keys() | s2[0].keys():
            x, y = s1[0].get(k), s2[0].get(k)
            env[k] = x if y is None else y if x is None else T.ite(c, x, y)
        self.s = [env, *(T.ite(c, x, y) for x, y in zip(s1[1:], s2[1:]))]
        for x, y in ((a, b),):
            r = T.ite(c, x, y)
            if x in self.unsigned and y in self.unsigned:
                self.unsigned.add(r)
            if x in self.num and y in self.num:
                self.num.add(r)
        return r

    def leave(self, kind, v):
        T, s = self.T, self.s
        x = s[2]
        s[3], s[4], s[5] = T.ite(x, s[3], T.mk("c", kind)), T.ite(x, s[4], T.v(v)), T.ite(x, s[5], s[1])
        for n in self.track:
            s[0]["#" + n] = T.ite(x, s[0].get("#" + n, s[0][n]), s[0][n])
        s[2] = T.mk("T")
        if self.choices is not None:
            raise Stop

    def uf(self, name, *a):
        T = self.T
        if name in ("isSome", "unwrap"):  # Option algebra, also through merged values
            o = T.t[a[0]]
            if o[0] == "ite":
                return T.ite(o[1], self.uf(name, o[2]), self.uf(name, o[3]))
            if o == ("k", "None") and name == "isSome":
                return T.mk("c", 0)
            if o[:2] == ("f", "Some"):
                return T.mk("c", 1) if name == "isSome" else o[2]
        return self.T.mk("f", name, *(self.T.v(x) for x in a))

    def effect(self, name, *a):
        m = self.s[1]
        if name.lstrip(".").split("(")[0].rstrip("?") in QUERY:
            return self.uf("V:" + name, m, *a)
        self.s[1] = self.uf("M:" + name, m, *a)
        return self.uf("V:" + name, m, *a)

    # -- names and places
    def read(self, n):
        T = self.T
        if n in self.s[0]:
            return self.s[0][n]
        if n in ("true", "false"):
            return T.mk("T" if n == "true" else "F")
        if n in ("None", "this", "super") or n[0].isupper():
            return T.mk("k", n)
        m = self.s[1]
        while T.t[m][0] == "f" and T.t[m][1].startswith("S:"):
            if T.t[m][1] == "S:" + n:
                return T.t[m][3]
            m = T.t[m][2]
        return self.uf("G:" + n, m)

    def write(self, place, v):
        k = place[0]
        if k == "var" or k == "mem" and place[2][0] == "var" and place[2][2] == "this":
            n = place[2] if k == "var" else place[3]
            if k == "var" and n in self.s[0]:
                self.s[0][n] = v
            else:
                self.s[1] = self.uf("S:" + n, self.s[1], v)
        elif k == "mem":
            self.effect("set." + place[3], self.ev(place[2]), v)
        elif k == "idx":
            self.effect("setidx", self.ev(place[2]), self.ev(place[3]), v)
        elif k == "tuple":
            for i, p in enumerate(place[2]):
                self.write(p, self.uf(f"P{i}", v))
        elif k == "call":
            self.effect("setcall", self.ev(place), v)
        else:
            raise Unsupported("place " + k)

    def bind(self, p, v):
        """Bind the names in a pattern and return its match condition."""
        T, k = self.T, p[0]
        t = T.mk("T")
        if k == "any":
            return t
        if k == "bind":
            self.s[0][p[1]] = v
            return t
        if k == "none":
            return T.neg(self.uf("isSome", v))
        if k == "some":
            c = T.b(self.uf("isSome", v))
            return self.conj(c, self.bind(p[1], self.uf("unwrap", v)))
        if k == "lit":
            return self.equal(v, self.ev(p[1]))
        if k == "alt":
            r = T.mk("F")
            for q in p[1]:
                r = self.disj(r, self.bind(q, v))
            return r
        if k == "type":
            return self.conj(T.b(self.uf("is:" + p[2], v)), self.bind(p[1], self.uf("as:" + p[2], v)))
        if k == "ctor" and not p[2]:
            return self.equal(v, T.mk("k", p[1]))
        r = t if k == "tup" else T.b(self.uf("isCtor:" + p[1], v))
        o = T.t[v]
        for i, q in enumerate(p[1] if k == "tup" else p[2]):
            part = o[2 + i] if o[:2] == ("f", "tuple") and k == "tup" else self.uf(f"P{i}" if k == "tup" else f"{p[1]}.{i}", v)
            r = self.conj(r, self.bind(q, part))
        return r

    def conj(self, a, b):
        T = self.T
        a, b = T.b(a), T.b(b)
        x, y = T.t[a][0], T.t[b][0]
        return b if x == "T" else a if y == "T" or x == "F" else b if y == "F" else T.mk("and", a, b)

    def disj(self, a, b):
        return self.T.neg(self.conj(self.T.neg(a), self.T.neg(b)))

    def equal(self, a, b):
        T = self.T
        if a == b:
            return T.mk("T")
        if T.t[a][0] == "c" and T.t[b][0] == "c":
            return T.mk("F")
        none = T.mk("k", "None")
        if b == none or a == none:
            return T.neg(self.uf("isSome", b if a == none else a))
        return T.mk("eq", T.v(a), T.v(b))

    # -- expressions
    def ev(self, e):
        T, k = self.T, e[0]
        if k == "num":
            r = T.mk("c", e[2] & M64)
            self.num.add(r)
            if e[3] and e[3][0] == "U":
                self.unsigned.add(r)
            return r
        if k == "string":
            return T.mk("k", "str:" + e[2]) if "${" not in e[2] else self.uf("fmt:" + e[2], *(self.read(n) for n in sorted(set(re.findall(r"\$\{(\w+)\}", e[2])))))
        if k == "unit":
            return T.mk("c", 0)
        if k == "param":
            return self.params[e[2]]
        if k == "var":
            return self.read(e[2])
        if k in ("unk", "havoc", "nested"):
            raise Unsupported(k)
        if k == "mem":
            if e[2][0] == "var" and e[2][2] == "this" and not e[4]:
                return self.read(e[3]) if e[3] not in self.s[0] else self.uf("G:" + e[3], self.s[1])
            if e[2][0] == "var" and e[2][2] not in self.s[0] and e[2][2][0].isupper():
                return T.mk("k", e[2][2] + "." + e[3])
            o = self.ev(e[2])
            return self.uf("R:" + e[3] + ("?" if e[4] else ""), self.s[1], o)
        if k == "gen":
            return self.ev(e[2])
        if k in ("tuple", "list"):
            return self.uf(k, *[self.ev(x) for x in e[2]])
        if k == "idx":
            o, i = self.ev(e[2]), self.ev(e[3])
            if T.t[o][:2] == ("f", "tuple") and T.t[i][0] == "c" and T.t[i][1] < len(T.t[o]) - 2:
                return T.t[o][2 + T.t[i][1]]
            return self.uf(f"P{T.t[i][1]}", o) if T.t[i][0] == "c" and T.t[i][1] < 4 else self.uf("idx", self.s[1], o, i)
        if k in ("named", "inout"):
            return self.ev(e[-1])
        if k in ("is", "as"):
            return self.uf(k + ":" + e[3], self.ev(e[2]))
        if k == "range":
            z = T.mk("c", 0)
            return self.uf("range" + e[2], *(self.ev(x) if x else z for x in e[3:5]))
        if k == "un":
            a = self.ev(e[3])
            if e[2] == "!":
                return T.neg(a)
            r = T.mk("sub", T.mk("c", 0), T.v(a))
            self.num.add(r)
            return r
        if k == "bin":
            return self.binary(e)
        if k == "bind":
            v = self.ev(e[3])
            return self.bind(e[2], v)
        if k == "if":
            c = self.ev(e[2])
            return self.branch(c, lambda: self.block(e[3]), lambda: self.block(e[4]) if e[4] else T.mk("c", 0))
        if k == "match":
            s = self.ev(e[2]) if e[2] else None

            def arm(i):
                if i == len(e[3]):
                    return T.mk("c", 0)
                p, g, b = e[3][i]
                c = self.ev(p[1]) if p[0] == "cond" else self.bind(p, s) if s is not None else T.mk("T")
                if g:
                    c = self.conj(c, self.ev(g))
                return self.branch(c, lambda: self.block(b), lambda: arm(i + 1))

            return arm(0)
        if k == "block":
            return self.block(e)
        if k == "try":
            return self.attempt(e)
        if k in ("while", "for"):
            return self.loop(e)
        if k == "lambda":
            u = self.ord[e[1]]
            own = {n for p in e[2] for n in binders(p)}
            cap = [self.s[0][n] for n in names(e[3]) if n in self.s[0] and n not in own]
            return self.uf(f"unit{u}", *cap)
        if k in ("ret", "jump"):
            v = self.ev(e[2]) if e[2] else T.mk("c", 0)
            self.leave({"ret": 1, "return": 1, "throw": 2, "break": 3, "continue": 4}[k if k == "ret" else e[3]], v)
            return T.mk("c", 0)
        if k == "call":
            return self.call(e)
        raise Unsupported(k)

    def call(self, e):
        T, f = self.T, e[2]
        while f[0] == "gen":
            f = ("var", f[1], f[2][2] + "<" + ",".join(f[3]) + ">") if f[2][0] == "var" else ("mem", f[1], f[2][2], f[2][3] + "<" + ",".join(f[3]) + ">", f[2][4])
        labels = ",".join(a[2] if a[0] == "named" else "_" for a in e[3])
        if f[0] == "var" and f[2] not in self.s[0]:
            xs = [self.ev(a) for a in e[3]]
            m = re.fullmatch(r"(U?)Int(8|16|32|64|Native)", f[2])
            if m and len(xs) == 1:
                r = T.v(xs[0])
                w = 64 if m[2] == "Native" else int(m[2])
                if w < 64:
                    r = T.mk("and64", r, T.mk("c", (1 << w) - 1)) if m[1] else T.mk(f"sext{w}", r)
                self.num.add(r)
                if m[1]:
                    self.unsigned.add(r)
                return r
            if f[2] == "Some" and len(xs) == 1:
                return self.uf("Some", xs[0])
            return self.effect(f"{f[2]}({labels})", *xs)
        if f[0] == "mem":
            o = self.ev(f[2])
            xs = [self.ev(a) for a in e[3]]
            if f[3] == "isSome" or f[3] == "isNone":
                c = self.uf("isSome", o)
                return T.b(c) if f[3] == "isSome" else T.neg(c)
            return self.effect(f".{f[3]}{'?' if f[4] else ''}({labels})", o, *xs)
        fn = self.ev(f)
        return self.effect(f"apply({labels})", fn, *[self.ev(a) for a in e[3]])

    def binary(self, e):
        T, op = self.T, e[2]
        if op in ("&&", "||"):
            a = T.b(self.ev(e[3]))
            f, g = (lambda: T.b(self.ev(e[4]))), (lambda: T.mk("F" if op == "&&" else "T"))
            return self.branch(a, f, g) if op == "&&" else self.branch(a, g, f)
        if op == "??":
            a = self.ev(e[3])
            return self.branch(self.uf("isSome", a), lambda: self.uf("unwrap", a), lambda: self.ev(e[4]))
        a, b = self.ev(e[3]), self.ev(e[4])
        uns = a in self.unsigned or b in self.unsigned
        if op in ("==", "!="):
            r = self.equal(a, b)
            return r if op == "==" else T.neg(r)
        a, b = T.v(a), T.v(b)
        if op in CMP:
            if op in (">", ">="):
                a, b = b, a
            return T.mk(("ult" if uns else "slt") if op in "<>" else ("ule" if uns else "sle"), a, b)
        num = a in self.num or b in self.num
        o = {"+": "add", "-": "sub", "*": "mul", "&": "and64", "|": "or64", "^": "xor64", "<<": "shl", ">>": "lshr" if uns else "ashr"}.get(op)
        r = T.mk(o, a, b) if o and (num or op in "&|^") else self.uf("op" + op, a, b)
        if num:
            self.num.add(r)
        if uns:
            self.unsigned.add(r)
        return r

    # -- control
    def attempt(self, e):
        T = self.T
        before = self.s[2:6]  # an exit taken before the try does not run its finalizers
        opened = []
        for n, r in e[2]:
            v = self.ev(r)
            if n == "lock":
                self.effect("lock", v)
            else:
                self.s[0][n] = v
            opened.append(("unlock" if n == "lock" else "close", v))
        entry = self.s[1]
        run = lambda: self.block(e[3])
        for i, (n, ty, b) in reversed(list(enumerate(e[4]))):

            def handler(n=n, b=b, i=i):
                self.s[0][n] = self.uf(f"caught{i}", entry)
                self.s[1] = self.uf("unwound", entry)
                return self.block(b)

            run = lambda run=run, h=handler, ty=ty: self.branch(self.uf("throws:" + ty, entry), h, run)
        stop = None
        try:
            r = run()
        except Stop as x:
            stop, r = x, T.mk("c", 0)
        if opened or e[5]:
            s = self.s
            x, kind, val = s[2], s[3], s[4]
            s[1], s[2] = T.ite(x, s[5], s[1]), T.mk("F")
            for n, v in reversed(opened):
                self.effect(n, v)
            if e[5]:
                self.block(e[5])
            s = self.s
            s[3], s[4], s[5] = T.ite(s[2], s[3], kind), T.ite(s[2], s[4], val), T.ite(s[2], s[5], s[1])
            s[3:6] = [T.ite(before[0], old, new) for old, new in zip(before[1:], s[3:6])]
            s[2] = self.disj(s[2], x)
        if stop:
            raise stop
        return r

    def loop(self, e):
        T, u = self.T, self.ord[e[1]]
        head = self.ev(e[3]) if e[0] == "for" else T.mk("c", 0)
        cap = [self.s[0][n] for n in names(e) if n in self.s[0]]
        m = self.s[1]
        for n in assigned(e):
            if n in self.s[0]:
                self.s[0][n] = self.uf(f"loop{u}.{n}", m, head, *cap)
        self.s[1] = self.uf(f"loop{u}.mem", m, head, *cap)
        if any(x[0] == "ret" or x[0] == "jump" and x[3] == "throw" for x in walk(e) if x[0] != "lambda"):
            self.branch(self.uf(f"loop{u}.exits", m, head, *cap), lambda: self.leave(1, self.uf(f"loop{u}.value", m, head, *cap)) or T.mk("c", 0), lambda: T.mk("c", 0))
        return T.mk("c", 0)

    def block(self, b):
        outer = set(self.s[0])
        saved = dict(self.s[0])
        r = self.T.mk("c", 0)
        local = set()
        for st in b[2]:
            r = self.stmt(st, local)
        for n in local:  # restore shadowed names
            if n in outer:
                self.s[0][n] = saved[n]
            else:
                self.s[0].pop(n, None)
        return r

    def stmt(self, st, local):
        k, T = st[0], self.T
        if k == "let":
            v = self.ev(st[4]) if st[4] else T.mk("c", 0)
            if st[2] == ("any",):
                pass
            else:
                local.update(binders(st[2]))
                self.bind(st[2], v)
            return T.mk("c", 0)
        if k == "assign":
            v = self.ev(st[4])
            if st[3] != "=":
                old = ("bin", 0, st[3][:-1], st[2], ("$", v))
                a = self.ev(st[2])
                v = self.arith(old[2], a, v)
            self.write(st[2], v)
            return T.mk("c", 0)
        if k == "ret":
            return self.ev(("ret", st[1], st[2]))
        if k == "expr":
            return self.ev(st[2])
        if k == "dowhile":
            return self.loop(("while", st[1], st[2], st[3]))
        raise Unsupported("stmt " + k)

    def arith(self, op, a, v):
        T = self.T
        if op in ("&&", "||"):
            return self.conj(a, v) if op == "&&" else self.disj(a, v)
        o = {"+": "add", "-": "sub", "*": "mul", "&": "and64", "|": "or64", "^": "xor64", "<<": "shl", ">>": "lshr"}.get(op)
        r = T.mk(o, T.v(a), T.v(v)) if o and v in self.num else self.uf("op" + op, a, v)
        if v in self.num:
            self.num.add(r)
        return r


def assigned(e):
    out = set()
    for x in walk(e):
        if x[0] == "assign":
            p = x[2]
            if p[0] == "var":
                out.add(p[2])
            elif p[0] == "tuple":
                out |= {q[2] for q in p[2] if q[0] == "var"}
    return sorted(out)


def units(fn):
    """[(unit name, params, body, result?, loop?)], with ordinals in source order."""
    out, ids = [], {}
    for name, ps, rt, b in fn:
        out.append((name, ps, b, rt not in ("", "Unit"), None))
        for x in walk(b):
            if x[0] in ("lambda", "while", "for", "dowhile") and len(x) > 3 or x[0] == "lambda":
                if x[1] not in ids:
                    ids[x[1]] = len(ids)
                    n = f"{x[0]}{ids[x[1]]}"
                    if x[0] == "lambda":
                        out.append((n, [(q, "?") for p in x[2] for q in binders(p)], x[3], True, None))
                    else:
                        out.append((n, [], x, False, x))
    return out, ids


def outcome(T, unit, ids, choices=None):
    name, ps, body, value, loop = unit
    ev = Eval(T, ids, choices)
    ev.start(ps, name)
    z = T.mk("c", 0)
    try:
        r = execute(T, ev, body, loop)
    except Stop:
        r = z
    s = ev.s
    out = [s[3], T.ite(s[2], s[4], T.v(r) if value else z), T.ite(s[2], s[5], s[1])]
    for n in ev.track:
        out.append(T.v(T.ite(s[2], s[0].get("#" + n, s[0][n]), s[0][n])))
    return ev, out


def execute(T, ev, body, loop):
    z = T.mk("c", 0)
    if loop:
        ev.track = assigned(loop)
        for n in ev.track:
            ev.s[0][n] = T.mk("k", "in_" + n)
        go = T.mk("T")
        if loop[0] == "for":
            go = ev.bind(loop[2], T.mk("k", "item"))
            if loop[4]:
                go = ev.conj(go, ev.ev(loop[4]))
            r = ev.branch(go, lambda: ev.block(loop[5]), lambda: z)
        elif loop[0] == "while":
            r = ev.branch(ev.ev(loop[2]), lambda: ev.block(loop[3]), lambda: ev.leave(3, z) or z)
        else:
            r = ev.block(loop[3])
            ev.branch(ev.ev(loop[2]), lambda: z, lambda: ev.leave(3, z) or z)
    else:
        r = ev.block(body)
    return r


def paths(T, unit, ids, limit=600):
    todo, out = [[]], []
    while todo:
        ch = todo.pop()
        ev, o = outcome(T, unit, ids, ch)
        for i in range(len(ch), len(ev.pc)):
            todo.append([p for _, p in ev.pc[:i]] + [not ev.pc[i][1]])
        out.append(([(c, int(p)) for c, p in ev.pc], o))
        if len(out) > limit:
            raise Unsupported("path limit")
    return out


# -- Z3 lowering
W = z3.BitVecSort(64)
BIN = {
    "add": lambda a, b: a + b, "sub": lambda a, b: a - b, "mul": lambda a, b: a * b,
    "and64": lambda a, b: a & b, "or64": lambda a, b: a | b, "xor64": lambda a, b: a ^ b,
    "shl": lambda a, b: a << b, "ashr": lambda a, b: a >> b, "lshr": z3.LShR,
    "eq": lambda a, b: a == b, "slt": lambda a, b: a < b, "sle": lambda a, b: a <= b, "ult": z3.ULT, "ule": z3.ULE,
    "and": z3.And, "or": z3.Or,
}  # fmt: skip


def lower(table):
    out, consts = [], {}
    for t in table:
        o, a = t[0], t[1:]
        if o == "c":
            r = z3.BitVecVal(a[0], 64)
        elif o == "k":
            r = z3.BitVec(a[0], 64)
        elif o == "T" or o == "F":
            r = z3.BoolVal(o == "T")
        elif o == "f":
            xs = [out[i] for i in a[1:]]
            if a[0] == "isSome" and z3.is_app(xs[0]) and xs[0].decl().name() == "Some":
                r = z3.BitVecVal(1, 64)
            elif a[0] == "isSome" and z3.is_const(xs[0]) and xs[0].decl().name() == "None":
                r = z3.BitVecVal(0, 64)
            elif a[0] == "unwrap" and z3.is_app(xs[0]) and xs[0].decl().name() == "Some":
                r = xs[0].arg(0)
            else:
                r = z3.Function(a[0], *[W] * (len(xs) + 1))(*xs) if xs else z3.BitVec(a[0], 64)
        elif o == "not":
            r = z3.Not(out[a[0]])
        elif o == "nz":
            r = out[a[0]] != 0
        elif o == "b2v":
            r = z3.If(out[a[0]], z3.BitVecVal(1, 64), z3.BitVecVal(0, 64))
        elif o == "ite":
            r = z3.If(out[a[0]], out[a[1]], out[a[2]])
        elif o.startswith("sext"):
            w = int(o[4:])
            r = z3.SignExt(64 - w, z3.Extract(w - 1, 0, out[a[0]]))
        else:
            r = BIN[o](out[a[0]], out[a[1]])
        out.append(r)
    return out


def compare(contract, live):
    """Prove the live merged outcome equal to every contract path, and the paths exhaustive.

    contract = (z3 terms, {unit: [(pc, outcome)]}); live = (z3 terms, {unit: outcome}).
    Returns (z3 result, witness model or None, description). SAT is a behavioural difference.
    """
    ct, cu = contract
    lt, lu = live
    if set(cu) != set(lu):
        s = z3.Solver()
        s.set("timeout", 5000)
        s.add(z3.BitVec("units_contract", 64) == len(cu), z3.BitVec("units_live", 64) == len(lu), z3.BitVec("units_contract", 64) != z3.BitVec("units_live", 64))
        return check_z3(s) if len(cu) != len(lu) else z3.unknown, s, "different unit structure"
    worst = z3.unsat
    for u, table in cu.items():
        s = z3.Solver()
        s.set("timeout", 5000)
        conds = []
        for pc, out in table:
            lits = [ct[i] if p else z3.Not(ct[i]) for i, p in pc]
            conds.append(z3.And(lits))
            if len(out) != len(lu[u]):
                return z3.unknown, None, "different loop state"
            under = [(ct[i], z3.BoolVal(bool(p))) for i, p in pc]
            diff = [ct[x] != (z3.simplify(z3.substitute(lt[y], *under)) if under else lt[y]) for x, y in zip(out, lu[u])]
            s.push()
            s.add(*lits, z3.Or(diff))
            k = check_z3(s)
            if k == z3.sat:
                return k, s, u
            if k != z3.unsat:
                worst = k
            s.pop()
        s.add(z3.Not(z3.Or(conds)))
        k = check_z3(s)
        if k == z3.sat:
            return k, s, u + " (uncovered path)"
        if k != z3.unsat:
            worst = k
    return worst, None, ""


def merged(fn):
    us, ids = units(fn)
    T = Terms()
    res = {u[0]: outcome(T, u, ids)[1] for u in us}
    return lower(T.t), res


def contract(fn):
    us, ids = units(fn)
    T = Terms()
    return T, {u[0]: paths(T, u, ids) for u in us}


def check(f):
    s = z3.Solver()
    s.set("timeout", 5000)
    s.add(f)
    return check_z3(s), s
