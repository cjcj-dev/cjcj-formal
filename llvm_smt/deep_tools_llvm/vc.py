"""Source-expression -> Z3 translation used by run.py.

Expressions are cut out of the production function body (never retyped here) and
translated by a small precedence parser. Calls / member reads / index reads are
opaque atoms keyed by their source text, so guards mentioning the same source
term share one solver variable. Integers are 64-bit vectors.
"""
import re
import z3

W = 64
CASTS = {"Int64", "UInt32", "UInt8", "Int32", "UInt64"}
MAXU = {"UINT64_MAX": (1 << 64) - 1}


def strip_comments(s):
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if s.startswith("//", i):
            i = s.find("\n", i)
            if i < 0:
                break
            continue
        if s.startswith("/*", i):
            j = s.find("*/", i)
            i = len(s) if j < 0 else j + 2
            continue
        if c in "\"'":
            j = i + 1
            while j < len(s) and s[j] != c:
                j += 2 if s[j] == "\\" else 1
            out.append(s[i:j + 1])
            i = j + 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def body_norm(s):
    lines = (re.sub(r"\s+", " ", x.strip()) for x in strip_comments(s).split("\n"))
    return "\n".join(x for x in lines if x)


def skip_quote(s, i):
    q, j = s[i], i + 1
    while j < len(s) and s[j] != q:
        j += 2 if s[j] == "\\" else 1
    return j + 1


def match(s, i):
    o = s[i]
    c = {"(": ")", "[": "]", "{": "}"}[o]
    d = 0
    while i < len(s):
        if s[i] in "\"'":
            i = skip_quote(s, i)
            continue
        if s[i] == o:
            d += 1
        elif s[i] == c:
            d -= 1
            if d == 0:
                return i
        i += 1
    raise ValueError("unbalanced source")


def read_expr(s, i, braces):
    """Read from i to the end of the enclosing expression."""
    st = i
    while i < len(s):
        c = s[i]
        if c in "\"'":
            i = skip_quote(s, i)
            continue
        if c in "([" or (c == "{" and braces):
            i = match(s, i) + 1
            continue
        if c in ")]},;{":
            break
        if c == "." and s.startswith("..", i):
            break
        if c == "\n" and not re.search(r"(\|\||&&|\?|:|\+|=|\?\?)$", s[st:i].rstrip()) \
                and not re.match(r"\s*(else\b|\|\||&&|\?|:)", s[i + 1:]):
            break
        i += 1
    return s[st:i].strip()


class Ctx:
    def __init__(self, unsigned=False, bools=()):
        self.unsigned, self.bools = unsigned, {self.key(x) for x in bools}
        self.vars, self.consts = {}, {}

    @staticmethod
    def key(t):
        return re.sub(r"\s+", "", t)

    def v(self, t):
        return self.vars.setdefault((self.key(t), "i"), z3.BitVec(self.key(t), W))

    def b(self, t):
        return self.vars.setdefault((self.key(t), "b"), z3.Bool(self.key(t) + "?"))

    def c(self, t):
        """Distinct code for a string literal or enum constructor."""
        k = self.key(t)
        if k not in self.consts:
            self.consts[k] = 0x5000000 + len(self.consts)
        return z3.BitVecVal(self.consts[k], W)


class Atom(str):
    pass


OPS = [("??",), ("||",), ("&&",), ("==", "!="), ("<=", ">=", "<", ">"), ("|",), ("&",),
       ("<<", ">>"), ("+", "-"), ("*", "/", "%")]


class P:
    def __init__(self, text, ctx):
        self.s, self.i, self.x = text, 0, ctx

    def ws(self):
        while self.i < len(self.s) and self.s[self.i].isspace():
            self.i += 1

    def i_(self, a):
        if isinstance(a, Atom):
            return self.x.v(a)
        if z3.is_bool(a):
            raise ValueError(f"bool used as integer in {self.s!r}")
        return a

    def b_(self, a):
        if isinstance(a, Atom):
            return self.x.b(a)
        if not z3.is_bool(a):
            raise ValueError(f"integer used as bool in {self.s!r}")
        return a

    def op(self, lv):
        self.ws()
        for o in OPS[lv]:
            if self.s.startswith(o, self.i):
                n = self.s[self.i + len(o):self.i + len(o) + 1]
                if o in "<>|&" and n in (o, "=") or o == "<" and n == "-":
                    continue
                return o
        return None

    def expr(self):
        e = self.lvl(0)
        self.ws()
        if self.s.startswith("?", self.i):
            self.i += 1
            a = self.expr()
            self.ws()
            assert self.s[self.i] == ":", self.s
            self.i += 1
            b = self.expr()
            return self.ite(self.b_(e), a, b)
        return e

    def ite(self, c, a, b):
        if any(not isinstance(q, Atom) and z3.is_bool(q) for q in (a, b)):
            return z3.If(c, self.b_(a), self.b_(b))
        return z3.If(c, self.i_(a), self.i_(b))

    def lvl(self, lv):
        if lv == len(OPS):
            return self.unary()
        a = self.lvl(lv + 1)
        while (o := self.op(lv)):
            self.i += len(o)
            b = self.lvl(lv + 1)
            a = self.bin(o, a, b)
        return a

    def bin(self, o, a, b):
        x = self.x
        if o == "??":
            return self.ite(x.b(f"{a}#some"), a, b)
        if o in ("&&", "||"):
            return (z3.And if o == "&&" else z3.Or)(self.b_(a), self.b_(b))
        if o in ("==", "!="):
            isb = any((isinstance(q, Atom) and x.key(q) in x.bools) or
                      (not isinstance(q, Atom) and z3.is_bool(q)) for q in (a, b))
            f = self.b_ if isb else self.i_
            return f(a) == f(b) if o == "==" else f(a) != f(b)
        a, b, u = self.i_(a), self.i_(b), x.unsigned
        return {"<": lambda: z3.ULT(a, b) if u else a < b, "<=": lambda: z3.ULE(a, b) if u else a <= b,
                ">": lambda: z3.UGT(a, b) if u else a > b, ">=": lambda: z3.UGE(a, b) if u else a >= b,
                "|": lambda: a | b, "&": lambda: a & b, "<<": lambda: a << b,
                ">>": lambda: z3.LShR(a, b) if u else a >> b, "+": lambda: a + b, "-": lambda: a - b,
                "*": lambda: a * b, "/": lambda: z3.UDiv(a, b) if u else a / b,
                "%": lambda: z3.URem(a, b) if u else z3.SRem(a, b)}[o]()

    def unary(self):
        self.ws()
        s, i = self.s, self.i
        if i == len(s):
            raise ValueError(f"missing operand in {s!r}")
        if s.startswith("++", i):
            self.i += 2
            return self.i_(self.unary()) + 1
        if s[i] == "!":
            self.i += 1
            return z3.Not(self.b_(self.unary()))
        if s[i] == "-":
            self.i += 1
            return -self.i_(self.unary())
        return self.primary()

    def block(self):
        self.ws()
        assert self.s[self.i] == "{", self.s
        j = match(self.s, self.i)
        r = P(self.s[self.i + 1:j], self.x).all()
        self.i = j + 1
        return r

    def primary(self):
        s, x = self.s, self.x
        st = self.i
        if m := re.compile(r"let ").match(s, st):
            j = st
            while j < len(s) and s[j:j + 2] not in ("&&", "||"):
                j = match(s, j) + 1 if s[j] in "([" else j + 1
            self.i = j
            return Atom(s[st:j].strip())
        if m := re.compile(r"if ?\(").match(s, st):
            j = match(s, m.end() - 1)
            c = P(s[m.end():j], x).all()
            self.i = j + 1
            a = self.block()
            self.ws()
            assert s.startswith("else", self.i), s
            self.i += 4
            self.ws()
            b = self.primary() if s.startswith("if", self.i) else self.block()
            return self.ite(self.b_(c), a, b)
        if m := re.compile(r"0x[0-9a-fA-F]+|\d+").match(s, st):
            self.i = m.end()
            return z3.BitVecVal(int(m[0], 0), W)
        if m := re.compile(r"[rb]'(\\.|[^\\])'").match(s, st):
            self.i = m.end()
            t = m[1]
            t = {"n": "\n", "t": "\t", "r": "\r"}.get(t[1], t[1]) if t[0] == "\\" else t
            return z3.BitVecVal(ord(t), W)
        if s[st] in "\"'":
            self.i = skip_quote(s, st)
            return x.c(s[st:self.i])
        if m := re.compile(r"static_cast<[^>]*>").match(s, st):
            self.i = m.end()
            return self.primary()
        if s[st] == "(":
            j = match(s, st)
            nxt = s[j + 1:j + 2]
            if nxt and nxt in ".[" or s.startswith("->", j + 1):
                self.i = j + 1
            else:
                inner = s[st + 1:j]
                if re.fullmatch(r"\w+", inner) and re.match(r"[\w(]", nxt or " "):
                    self.i = j + 1
                    return self.unary()
                r = P(inner, x).all()
                self.i = j + 1
                return r
        else:
            # An LLVM type test is a single opaque call. Only consume angle
            # brackets on the known template form, preserving comparisons.
            m = re.compile(r"isa<\w+>(?=\()|&?[A-Za-z_][\w]*(?:::\w+)*").match(s, st)
            if not m:
                raise ValueError(f"cannot parse {s[st:st + 40]!r}")
            self.i = m.end()
            w = m[0]
            if w in ("true", "false"):
                return z3.BoolVal(w == "true")
            if w in MAXU:
                return z3.BitVecVal(MAXU[w], W)
            if w in CASTS and s[self.i:self.i + 1] == "(":
                j = match(s, self.i)
                r = P(s[self.i + 1:j], x).all()
                self.i = j + 1
                return r
        while self.i < len(s):
            c = s[self.i]
            if c in "([":
                self.i = match(s, self.i) + 1
            elif c == "." and re.match(r"\.\w", s[self.i:]):
                self.i = re.compile(r"\.\w+").match(s, self.i).end()
            elif s.startswith("->", self.i):
                self.i = re.compile(r"->\w+").match(s, self.i).end()
            elif re.match(r" \{ \w+ =>", s[self.i:]):  # trailing closure
                self.i = match(s, self.i + 1) + 1
            else:
                break
        t = s[st:self.i]
        if re.fullmatch(r"(ID|TokenKind|ASTKind|DiagCategory)\.\w+|(Intrinsic|Instruction|StatepointFlags)::\w+", t):
            return x.c(t)
        return Atom(t)

    def all(self):
        r = self.expr()
        self.ws()
        if self.i != len(self.s):
            raise ValueError(f"trailing source {self.s[self.i:][:40]!r} in {self.s!r}")
        return r


def after(body, prefix, braces=False):
    """The unique expression that follows `prefix` in the normalized body."""
    i = body.find(prefix)
    if i < 0:
        raise ValueError(f"source drift: {prefix!r} not found")
    return read_expr(body, i + len(prefix), braces)


def at(body, prefix, start, braces=False):
    """Like after(), but the expression begins with `start`, the tail of `prefix`."""
    assert prefix.endswith(start)
    i = body.find(prefix)
    if i < 0:
        raise ValueError(f"source drift: {prefix!r} not found")
    return read_expr(body, i + len(prefix) - len(start), braces)


def arms(body, subj, then=None):
    """`match` arms (optionally only those whose action starts with `then`) as subj==P || ..."""
    pats = []
    for m in re.finditer(r"case ([^\n]+?) =>\s*", body):
        if m[1] == "_" or then is not None and not body.startswith(then, m.end()):
            continue
        pats += [p.strip() for p in m[1].split(" | ")]
    if not pats:
        raise ValueError(f"source drift: no match arm for {then!r}")
    return " || ".join(f"{subj} == {p}" for p in pats)


def cases(body, subj, then):
    """C++ switch labels that fall into `then`."""
    m = re.search(r"((?:case [\w:]+:\s*)+)" + re.escape(then), body)
    if not m:
        raise ValueError(f"source drift: no case group for {then!r}")
    return " || ".join(f"{subj} == {p}" for p in re.findall(r"case ([\w:]+):", m[1]))
