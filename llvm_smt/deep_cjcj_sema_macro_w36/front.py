"""Cangjie front end for the Wave 36 VC generator.

Extends the Wave 34 `cjparse.P` precedence parser with the constructs it discards:
patterns, try/catch/finally with resources, lambda bodies, spawn, open ranges, `|>`,
property accessors and class field initialisers. Unknown syntax raises PErr.
"""
import bisect
import re

from cjparse import P, PErr, lex

DECLS = ("func", "public", "private")


class Parser(P):
    # -- patterns: ("any",) ("bind",name) ("none",) ("some",p) ("tup",[p]) ("ctor",name,[p]) ("lit",e) ("alt",[p]) ("type",p,T)
    def pat(self):
        xs = [self.pat1()]
        while self.pk() == "|":
            self.eat()
            xs.append(self.pat1())
        return xs[0] if len(xs) == 1 else ("alt", xs)

    def pats(self):
        self.eat("(")
        xs = []
        while self.pk() != ")":
            xs.append(self.pat())
            if self.pk() == ",":
                self.eat()
        self.eat(")")
        return xs

    def pat1(self):
        k, t = self.t[self.i][:2]
        if t == "(":
            return ("tup", self.pats())
        if k in ("num", "rune", "str") or t == "-":
            return ("lit", self.unary())
        if k != "id":
            raise PErr("pattern " + t)
        self.eat()
        if t in ("true", "false"):
            return ("lit", ("var", self.nid(), t))
        name = t
        while self.pk() in (".", "::"):
            self.eat()
            name += "." + self.eat()
        if self.pk() == "<":
            s = self.i
            try:
                self.eat()
                self.type()
                while self.pk() == ",":
                    self.eat()
                    self.type()
                self.eat(">")
            except PErr:
                self.i = s
        if self.pk() == "(":
            xs = self.pats()
            return ("some", xs[0]) if name.endswith("Some") else ("ctor", name, xs)
        if self.pk() == ":":
            self.eat()
            return ("type", ("any",) if name == "_" else ("bind", name), self.type())
        if name == "_":
            return ("any",)
        if name == "None":
            return ("none",)
        return ("ctor", name, []) if "." in name or name[0].isupper() else ("bind", name)

    def pattern(self):
        return self.pat()

    # -- bodies
    def lam(self):
        d = self.nid()
        self.eat("{")
        ps, i, depth, arrow = [], self.i, 0, None
        while True:
            t = self.t[i]
            if t[0] == "eof":
                raise PErr("lambda")
            if t[1] in ("{", "}") and t[0] == "op":
                break
            if t[1] == "=>":
                arrow = i
                break
            i += 1
        if arrow is not None:
            while self.i < arrow:
                p = self.pat()
                ps.append(p)
                if self.pk() == ",":
                    self.eat()
            self.eat("=>")
        body = []
        while self.pk() != "}":
            if self.pk() == ";":
                self.eat()
            else:
                body.append(self.stmt())
        self.eat("}")
        return ("lambda", d, ps, ("block", self.nid(), body))

    region = lam

    def type(self):
        if self.pk() == "CFunc":
            self.eat()
            if self.pk() == "<":
                self.eat()
                t = self.type()
                self.eat(">")
                return "CFunc<" + t + ">"
            return "CFunc"
        t = super().type()
        return t

    def statement(self):
        d, w = self.nid(), self.pk()
        if w in ("func",) or w in ("private", "public", "unsafe") and self.pk(1) == "func":
            while self.pk() != "func":
                self.eat()
            self.eat()
            name = self.eat()
            if self.pk() == "<":
                while self.pk() != "(":
                    self.eat()
            self.eat("(")
            ps = []
            while self.pk() != ")":
                n = self.eat()
                if self.pk() == "!":
                    self.eat()
                self.eat(":")
                self.type()
                if self.pk() == "=":
                    self.eat()
                    self.expr()
                ps.append(("bind", n))
                if self.pk() == ",":
                    self.eat()
            self.eat(")")
            while self.pk() != "{":
                self.eat()
            return ("let", d, ("bind", name), None, ("lambda", d, ps, self.block()))
        return super().statement()

    def binop(self):
        if self.pk() == "|>" or (self.pk() == "|" and self.pk(1) == ">" and self.t[self.i + 1][2] == self.t[self.i][2] + 1):
            return None, 0
        return super().binop()

    def expr(self, lv=0):
        if lv == 0:
            e = super().expr(0)
            while self.pk() == "|" and self.pk(1) == ">" or self.pk() == "|>":
                self.i += 1 if self.pk() == "|>" else 2
                d = self.nid()
                e = ("call", d, super().expr(1), [e])
            return e
        return super().expr(lv)

    def unary(self):
        if self.pk() in ("]", ")", ",") and self.pk(-1) in ("..", "..="):
            return ("unit", self.nid())
        if self.pk() in ("..", "..=") and self.t[self.i][0] == "op":
            d, op = self.nid(), self.eat()
            return ("range", d, op, None, None if self.pk() in ("]", ")") else self.expr(4), False)
        return super().unary()

    def prim(self):
        d, (k, t) = self.nid(), self.t[self.i][:2]
        if k == "id" and t == "let":
            self.eat()
            p = self.pat()
            self.eat("<-")
            return ("bind", d, p, self.expr(3))
        if t == "None" and self.pk(1) == "<":
            self.eat()
            s = self.i
            try:
                self.eat()
                self.type()
                self.eat(">")
            except PErr:
                self.i = s
            return ("var", d, "None")
        if t == "(" and self.pk(1) == ")":
            self.i += 2
            return ("unit", d)
        if t == "match":
            return self.match()
        if t == "synchronized":
            self.eat()
            self.eat("(")
            e = self.expr()
            self.eat(")")
            return ("try", d, [("lock", e)], self.block(), [], None)
        if t == "spawn":
            self.eat()
            if self.pk() == "(":
                self.skip()
            return ("call", d, ("var", d, "spawn"), [self.lam()])
        if t == "quote":
            self.eat()
            a = self.i
            self.skip()
            return ("string", d, "quote" + " ".join(x[1] for x in self.t[a : self.i]))
        if t == "try":
            self.eat()
            res = []
            if self.pk() == "(":
                self.eat()
                while self.pk() != ")":
                    n = self.eat()
                    if self.pk() == ":":
                        self.eat()
                        self.type()
                    self.eat("=")
                    res.append((n, self.expr()))
                    if self.pk() == ",":
                        self.eat()
                self.eat(")")
            body, cs, fin = self.block(), [], None
            while self.pk() == "catch":
                self.eat()
                self.eat("(")
                n = self.eat()
                ty = "Exception"
                if self.pk() == ":":
                    self.eat()
                    ty = self.type()
                    while self.pk() == "|":
                        self.eat()
                        ty += "|" + self.type()
                self.eat(")")
                cs.append((n, ty, self.block()))
            if self.pk() == "finally":
                self.eat()
                fin = self.block()
            return ("try", d, res, body, cs, fin)
        if k == "num" and re.search(r"[.eE]", t) and not t.lower().startswith("0x") or k == "num" and re.search(r"f\d\d$", t):
            self.eat()
            return ("string", d, "float" + t)
        return super().prim()

    def match(self):
        d = self.nid()
        self.eat("match")
        s = None
        if self.pk() == "(":
            self.eat()
            s = self.expr()
            self.eat(")")
        self.eat("{")
        cs = []
        while self.pk() == "case":
            self.eat()
            p = self.pat() if s is not None else (("any",) if self.pk() == "_" and self.eat() else ("cond", self.expr()))
            g = None
            if self.pk() == "where":
                self.eat()
                g = self.expr()
            self.eat("=>")
            b = []
            while self.pk() not in ("case", "}"):
                if self.pk() == ";":
                    self.eat()
                else:
                    b.append(self.stmt())
            cs.append((p, g, ("block", self.nid(), b)))
        self.eat("}")
        return ("match", d, s, cs)

    def accessors(self):
        """`prop name: T { get() {..} set(v) {..} }` after the property header."""
        while self.pk() != "{":
            self.eat()
        self.eat("{")
        out = []
        while self.pk() != "}":
            kind = self.eat()
            self.eat("(")
            ps = []
            while self.pk() != ")":
                ps.append((self.eat(), "?"))
            self.eat(")")
            out.append((kind, ps, "?" if kind == "get" else "Unit", self.block()))
        return out


FIELD = re.compile(
    r"^[ \t]*(?:(?:public|private|protected|internal|open|override|mut|static|const)\s+)*(let|var)\s+(`?\w+`?)\s*(?::[^=\n]*?)?(=)(?!=)", re.M
)
TYPE = re.compile(r"\b(class|struct|enum|extend|interface)\b")


def blank(src):
    """Blank comments and strings, preserving offsets, so braces can be matched."""
    out = list(src)
    rx = re.compile(r'//[^\n]*|/\*.*?\*/|"""(?:\\.|[^\\])*?"""|"(?:\\.|[^"\\\n])*"|[rb]?\'(?:\\u\{\w+\}|\\.|[^\'\\\n])\'', re.S)
    for m in rx.finditer(src):
        for i in range(m.start(), m.end()):
            if out[i] != "\n":
                out[i] = " "
    return "".join(out)


class File:
    def __init__(self, src):
        self.src, self.nl = src, [m.start() for m in re.finditer("\n", src)]
        self.b = blank(src)

    def line(self, i):
        return bisect.bisect_left(self.nl, i) + 1

    def offset(self, line, col=1):
        return (0 if line == 1 else self.nl[line - 2] + 1) + col - 1

    def owner(self, pos):
        """Innermost enclosing type body (start, end) of a declaration."""
        d = 0
        i = pos - 1
        while i >= 0:
            c = self.b[i]
            if c == "}":
                d += 1
            elif c == "{":
                if d == 0:
                    e, k = i, 0
                    while True:
                        k += (self.b[e] == "{") - (self.b[e] == "}")
                        if not k:
                            return i, e
                        e += 1
                d -= 1
            i -= 1
        return None

    def fields(self, pos):
        """Instance field initialisers in source order as assignments to this."""
        o = self.owner(pos)
        if not o:
            return []
        out = []
        for m in FIELD.finditer(self.src, o[0], o[1]):
            seg = self.b[o[0] + 1 : m.start(1)]
            if seg.count("{") != seg.count("}") or seg.count("(") != seg.count(")") or "static" in m[0].split(m[1])[0]:
                continue
            if self.b[m.start(1)] == " ":
                continue
            p = Parser(self.toks(m.end(), o[1]), self.line)
            e = p.expr()
            out.append(("assign", p.nid(), ("mem", p.nid(), ("var", p.nid(), "this"), m[2], False), "=", e))
        return out

    def toks(self, a, b):
        return [(k, t, p - 1 + a, n) for k, t, p, n in lex("{" + self.src[a:b] + "\n}", 0)][1:]

    def function(self, row, text=None):
        """AST of one extractor row: [(unit, params, return type, block)]."""
        a = self.offset(row["line"], row["column"])
        src = self.src if text is None else self.src[:a] + text
        end = self.offset(row["end_line"] + 1) if text is None and row["end_line"] <= len(self.nl) else len(src)
        p = Parser([(k, t, q - 1 + a, n) for k, t, q, n in lex("{" + src[a:end] + "\n}", 0)][1:], self.line)
        if row["kind"] == "prop":
            return p.accessors()
        if row["kind"] == "operator func":
            while p.pk() != "func":
                p.eat()
        if row["kind"] in ("init", "primary init", "~init"):
            while p.pk() != "(":
                p.eat()
            p.i -= 1
        else:
            while p.pk() != "func":
                p.eat()
            while p.pk(1) != "(" or p.pk() == "func":
                p.eat()
                if p.pk() == "<":  # generic parameters
                    while p.pk() != "(":
                        p.eat()
                    p.i -= 1
                    break
        p.eat()
        p.eat("(")
        ps, members = [], []
        while p.pk() != ")":
            mem = False
            while p.pk() in ("let", "var", "public", "private", "internal", "protected", "const", "override", "mut"):
                mem |= p.eat() in ("let", "var")
            n = p.eat()
            if p.pk() == "!":
                p.eat()
            p.eat(":")
            ty = p.type()
            if p.pk() == "=":
                p.eat()
                p.expr()
            ps.append((n, ty))
            if mem:
                members.append(("assign", p.nid(), ("mem", p.nid(), ("var", p.nid(), "this"), n, False), "=", ("param", p.nid(), n)))
            if p.pk() == ",":
                p.eat()
        p.eat(")")
        rt = "Unit"
        if p.pk() == ":":
            p.eat()
            rt = p.type()
        while p.pk() != "{":
            p.eat()
        b = p.block()
        if "init" in row["kind"] and row["kind"] != "~init":
            first = b[2][0] if b[2] else None
            if not (first and first[0] == "expr" and first[2][0] == "call" and first[2][2][2:3] == ("this",)):
                b = ("block", b[1], members + self.fields(a) + b[2])
        return [("body", ps, rt, b)]
