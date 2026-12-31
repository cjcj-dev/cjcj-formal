"""Adapted from Wave 34 vcgen_runtime_ext/cjparse.py. Cangjie lexer and precedence parser. Produces a plain-tuple AST; every node carries a unique id and line."""

import re

LEX = re.compile(
    r'''(?P<ws>[ \t\r]+)|(?P<nl>\n)|(?P<lc>//[^\n]*)|(?P<bc>/\*)|(?P<raw>\#+["'])|(?P<tq>"""|\'\'\')|(?P<rune>[rb]?'(?:\\u\{[0-9a-fA-F]+\}|\\.|[^'\\\n])*')|(?P<q>[bJ]?")
|(?P<num>0[xX][0-9a-fA-F_]+?(?:[ui](?:8|16|32|64))?(?![0-9a-zA-Z_])|0[bB][01_]+(?:[ui](?:8|16|32|64))?|0[oO][0-7_]+(?:[ui](?:8|16|32|64))?|\d[\d_]*(?:\.\d[\d_]*(?:[eE][-+]?\d+)?(?:f\d+)?|[eE][-+]?\d+)?(?:[ui](?:8|16|32|64)|f(?:16|32|64))?)
|(?P<id>`[^`]+`|[^\W\d]\w*)|(?P<op>\.\.=|\.\.|&&=|\|\|=|\*\*=|<<=|<<|<=|<-|<:|=>|==|!=|&&|\|\||\?\?|->|\+\+|--|\+=|-=|\*=|/=|%=|&=|\|=|\^=|\*\*|::|.)''',
    re.X | re.S,
)


class PErr(Exception):
    pass


def lex(src, i):
    """Tokens (kind, text, pos, newline_before) until the outermost brace closes."""
    out, nl, depth, seen = [], False, 0, False
    n = len(src)
    while i < n:
        m = LEX.match(src, i)
        k, t = m.lastgroup, m[0]
        p, i = i, m.end()
        if k == "nl":
            nl = True
            continue
        if k in ("ws", "lc"):
            continue
        if k == "bc":
            d = 1
            while d:
                b = re.compile(r"/\*|\*/").search(src, i)
                if not b:
                    raise PErr("comment")
                d += 1 if b[0] == "/*" else -1
                i = b.end()
            continue
        if k in ("raw", "tq", "q"):
            if k == "raw":
                e = src.index(t[-1] + t[:-1], i) + len(t)
            else:
                q = t if k == "tq" else '"'
                e = i
                while not src.startswith(q, e):
                    if src[e] == "\\":
                        e += 2
                    elif src.startswith("${", e):
                        d, e = 1, e + 2
                        while d:
                            d += (src[e] == "{") - (src[e] == "}")
                            e += 1
                    else:
                        e += 1
                e += len(q)
            i = e
            out.append(("str", src[p:e], p, nl))
            nl = False
            continue
        out.append((k, t, p, nl))
        nl = False
        if t == "{":
            depth += 1
            seen = True
        elif t == "}":
            depth -= 1
            if seen and depth == 0:
                return out
    raise PErr("eof")


PREC = [
    ("??",),
    ("||",),
    ("&&",),
    ("..", "..="),
    ("==", "!="),
    ("<", "<=", ">", ">=", "is", "as"),
    ("|",),
    ("^",),
    ("&",),
    ("<<", ">>"),
    ("+", "-"),
    ("*", "/", "%"),
    ("**",),
]
ASSIGN = {"=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", "&&=", "||=", "**="}
NUM = re.compile(r"(0[xX][0-9a-fA-F_]+?|0[bB][01_]+|0[oO][0-7_]+|[\d_]+)([ui])?(8|16|32|64)?$")


class P:
    def __init__(self, toks, line):
        self.text = {}
        self.t, self.i, self.n, self.lineof = toks + [("eof", "", 1 << 60, True)] * 4, 0, 0, line

    def nid(self):
        self.n += 1
        return (self.n, self.lineof(self.t[min(self.i, len(self.t) - 5)][2]))

    def pk(self, k=0):
        return self.t[self.i + k][1] if self.t[self.i + k][0] != "str" else '"'

    def eat(self, x=None):
        t = self.t[self.i]
        if x is not None and self.pk() != x or t[0] == "eof":
            raise PErr(f"want {x} got {t[1]!r} line {self.lineof(t[2]) if t[2] < 1 << 59 else 0}")
        self.i += 1
        return t[1]

    def nl(self):
        return self.t[self.i][3]

    # -- types
    def type(self):
        if self.pk() == "?":
            self.eat()
            return "?" + self.type()
        if self.pk() == "(":
            self.eat()
            xs = []
            while self.pk() != ")":
                if self.t[self.i][0] == "id" and self.pk(1) == ":":
                    self.i += 2
                xs.append(self.type())
                if self.pk() == ",":
                    self.eat()
            self.eat(")")
            if self.pk() == "->":
                self.eat()
                return "FN" + self.type()
            return "(" + ",".join(xs) + ")"
        if self.pk() == "$":
            self.eat()
        elif self.t[self.i][0] == "num":
            return self.eat()
        elif self.t[self.i][0] != "id":
            raise PErr("type")
        s = self.eat()
        while self.pk() == "." and self.t[self.i + 1][0] == "id":
            self.eat()
            s = self.eat()
        if self.pk() == "<":
            self.eat()
            xs = [self.type()]
            while self.pk() == ",":
                self.eat()
                xs.append(self.type())
            self.eat(">")
            s += "<" + ",".join(xs) + ">"
        return s

    # -- function
    def func(self):
        while self.pk() != "func" and self.pk(1) != "(":
            self.eat()
        self.eat()
        if self.pk() == "(" and self.pk(1) == ")" and self.pk(2) == "(":
            self.i += 2
        while self.pk() != "(" and self.pk(-1) != "init":
            self.eat()
        if self.pk(-1) == "init" and self.pk() != "(":
            raise PErr("init")
        self.eat("(")
        ps = []
        while self.pk() != ")":
            while self.pk() == "@" or self.pk() in ("let", "var", "public", "private", "const"):
                self.eat()
            nm = self.eat()
            if self.pk() == "!":
                self.eat()
            self.eat(":")
            ty = self.type()
            if self.pk() == "=":
                self.eat()
                self.expr()
            ps.append((nm, ty))
            if self.pk() == ",":
                self.eat()
        self.eat(")")
        rt = ""
        if self.pk() == ":":
            self.eat()
            rt = self.type()
        while self.pk() != "{":
            self.eat()
        return ps, rt, self.block()

    def block(self):
        d = self.nid()
        self.eat("{")
        out = []
        while self.pk() != "}":
            if self.pk() == ";":
                self.eat()
                continue
            out.append(self.stmt())
        self.eat("}")
        return ("block", d, out)

    def stmt(self):
        i = self.i
        st = self.statement()
        self.text[st[1]] = " ".join(t[1] for t in self.t[i : self.i])
        return st

    def statement(self):
        d, w = self.nid(), self.pk()
        while w == "@":
            self.eat()
            self.eat()
            while self.pk() == ".":
                self.eat()
                self.eat()
            if self.pk() in ("[", "("):
                self.skip()
            w = self.pk()
        if w == "const" or w in ("let", "var"):
            self.eat()
            if self.pk() in ("var", "let"):
                self.eat()
            pat = self.pattern()
            ty = None
            if self.pk() == ":":
                self.eat()
                ty = self.type()
            init = None
            if self.pk() == "=":
                self.eat()
                init = self.expr()
            return ("let", d, pat, ty, init)
        if w == "func" or w in ("public", "private") or w == "unsafe" and self.pk(1) == "func":
            while self.pk() != "{":
                self.eat()
            self.skip()
            return ("nested", d)
        if w == "return":
            self.eat()
            if self.nl() or self.pk() in ("}", ";"):
                return ("ret", d, None)
            return ("ret", d, self.expr())
        if w == "do":
            self.eat()
            b = self.block()
            self.eat("while")
            self.eat("(")
            c = self.cond()
            self.eat(")")
            return ("dowhile", d, c, b)
        e = self.expr()
        op = self.pk()
        if op in ASSIGN and not self.nl():
            self.eat()
            return ("assign", d, e, op, self.expr())
        if self.binop()[0] == ">>=":
            self.i += self.binop()[1]
            return ("assign", d, e, ">>=", self.expr())
        if op in ("++", "--") and not self.nl():
            self.eat()
            return ("assign", d, e, op[0] + "=", ("num", self.nid(), 1, None))
        return ("expr", d, e)

    def pattern(self):
        if self.pk() == "(":
            self.eat()
            xs = []
            while self.pk() != ")":
                xs.append(self.pattern())
                if self.pk() == ",":
                    self.eat()
            self.eat(")")
            return xs
        nm = self.eat()
        if self.pk() == "(":
            self.skip()
            return []
        return nm

    def skip(self):
        a = self.pk()
        b = {"(": ")", "[": "]", "{": "}"}[a]
        d = 0
        while True:
            t = self.pk()
            self.i += 1
            if self.t[self.i - 1][0] == "eof":
                raise PErr("skip")
            d += (t == a) - (t == b)
            if not d:
                return

    def region(self):
        # Keep closure decisions as local CFG regions. Do not execute a
        # closure body when evaluating a function-valued argument.
        d, a = self.nid(), self.i
        self.skip()
        end = self.i
        self.text[d] = " ".join(t[1] for t in self.t[a:end])
        for i in range(a + 1, end - 1):
            if self.t[i][1] in ("{", "}"):
                break
            if self.t[i][1] == "=>":
                self.i = i + 1
                body = []
                try:
                    while self.i < end - 1:
                        if self.pk() == ";":
                            self.eat()
                        else:
                            body.append(self.stmt())
                    if self.i == end - 1:
                        return ("lambda", d, ("block", self.nid(), body))
                except PErr:
                    pass
                finally:
                    self.i = end
                break
        return ("havoc", d)

    def cond(self):
        i = self.i
        test = self.expr()
        self.text[test[1]] = " ".join(t[1] for t in self.t[i : self.i])
        return test

    # -- expressions
    def binop(self):
        """Peek an operator, joining adjacent > characters (generics keep them apart)."""
        t = self.pk()
        if self.t[self.i][0] not in ("op", "id"):
            return None, 0
        if t == ">":
            p = self.t[self.i][2]
            if self.pk(1) == ">=" and self.t[self.i + 1][2] == p + 1:
                return ">>=", 2
            if self.pk(1) == ">" and self.t[self.i + 1][2] == p + 1:
                if self.pk(2) == "=" and self.t[self.i + 2][2] == p + 2:
                    return ">>=", 3
                return ">>", 2
            if self.pk(1) == "=" and self.t[self.i + 1][2] == p + 1:
                return ">=", 2
        return t, 1

    def expr(self, lv=0):
        if lv == len(PREC):
            return self.unary()
        a = self.expr(lv + 1)
        while True:
            op, k = self.binop()
            if op not in PREC[lv] or self.nl() and op in ("-", "*", "<", "&") and op != "&&":
                return a
            d = self.nid()
            self.i += k
            if op in ("is", "as"):
                a = (op, d, a, self.type())
                continue
            b = self.expr(lv + 1)
            if op in ("..", "..="):
                if self.pk() == ":":
                    self.eat()
                    self.expr(lv + 1)
                    a = ("range", d, op, a, b, True)
                else:
                    a = ("range", d, op, a, b, False)
            else:
                a = ("bin", d, op, a, b)

    def unary(self):
        t = self.pk()
        if t in ("!", "-") and self.t[self.i][0] == "op":
            d = self.nid()
            self.eat()
            return ("un", d, t, self.unary())
        return self.post(self.prim())

    def post(self, e):
        while True:
            t = self.pk()
            if t == "." or t == "?" and self.pk(1) == ".":
                q = t == "?"
                self.i += 1 + q
                d = self.nid()
                e = ("mem", d, e, self.eat(), q)
            elif t == "<" and not self.nl() and e[0] in ("var", "mem"):
                s = self.i
                try:
                    self.eat()
                    xs = [self.type()]
                    while self.pk() == ",":
                        self.eat()
                        xs.append(self.type())
                    self.eat(">")
                    if self.pk() not in ("(", ".", "{"):
                        raise PErr("g")
                    e = ("gen", self.nid(), e, xs)
                except PErr:
                    self.i = s
                    return e
            elif t == "(" and not self.nl():
                d = self.nid()
                self.eat()
                a = []
                while self.pk() != ")":
                    label = None
                    if self.t[self.i][0] == "id" and self.pk(1) == ":":
                        label = self.eat()
                        self.eat(":")
                    if self.pk() == "inout":
                        self.eat()
                        a.append(("inout", self.nid(), self.expr()))
                    else:
                        a.append(self.expr())
                    if label:
                        a[-1] = ("named", self.nid(), label, a[-1])
                    if self.pk() == ",":
                        self.eat()
                self.eat(")")
                e = ("call", d, e, a)
                if self.pk() == "{" and not self.nl():
                    e = ("call", d, e[2], a + [self.region()])
            elif t == "[" and not self.nl():
                d = self.nid()
                self.eat()
                x = self.expr()
                self.eat("]")
                e = ("idx", d, e, x)
            elif t == "?" and not self.nl():
                raise PErr("optional chaining")
            elif t == "{" and not self.nl() and e[0] in ("mem", "var", "gen"):
                e = ("call", self.nid(), e, [self.region()])
            else:
                return e

    def prim(self):
        d = self.nid()
        k, t = self.t[self.i][:2]
        if k == "num":
            self.eat()
            m = NUM.match(t)
            if not m or "f" in t and not t.startswith(("0x", "0X")):
                return ("unk", d)
            return (
                "num",
                d,
                int(
                    (
                        m[1].replace("_", "").replace("0o", "0o")
                        if m[1][:1] == "0" and m[1][1:2] in "xXbBoO" and len(m[1]) > 1
                        else str(int(m[1].replace("_", "")))
                    ),
                    0,
                ),
                (("UInt" if m[2] == "u" else "Int") + m[3]) if m[2] else None,
            )
        if k == "rune" and t[0] in ("b", "r"):
            import ast

            self.eat()
            try:
                return (
                    "num",
                    d,
                    ord(ast.literal_eval(t[1:])),
                    "UInt8" if t[0] == "b" else "UInt32",
                )
            except (ValueError, SyntaxError, TypeError):
                return ("unk", d)
        if k in ("str", "rune"):
            self.eat()
            return ("string", d, t)
        if t == "(":
            self.eat()
            if self.pk() == ")":
                self.eat()
                return ("unk", d)
            e = self.expr()
            if self.pk() == ",":
                xs = [e]
                while self.pk() == ",":
                    self.eat()
                    if self.pk() != ")":
                        xs.append(self.expr())
                self.eat(")")
                return ("tuple", d, xs)
            self.eat(")")
            return e
        if t == "[":
            self.eat()
            xs = []
            while self.pk() != "]":
                xs.append(self.expr())
                if self.pk() == ",":
                    self.eat()
            self.eat("]")
            return ("list", d, xs)
        if t == "{":
            return self.region()
        if t == "if":
            self.eat()
            self.eat("(")
            c = self.cond()
            self.eat(")")
            a = self.block()
            b = None
            if self.pk() == "else":
                self.eat()
                b = (
                    ("block", self.nid(), [("expr", self.nid(), self.prim())])
                    if self.pk() == "if"
                    else self.block()
                )
            return ("if", d, c, a, b)
        if t == "let":
            self.eat()
            pat = self.eat()
            if self.pk() == "(":
                self.skip()
            self.eat("<-")
            return ("bind", d, pat, self.expr(3))
        if t == "while":
            self.eat()
            self.eat("(")
            c = self.cond()
            self.eat(")")
            return ("while", d, c, self.block())
        if t == "for":
            self.eat()
            self.eat("(")
            p = self.pattern()
            self.eat("in")
            it = self.expr()
            g = None
            if self.pk() == "where":
                self.eat()
                g = self.expr()
            self.eat(")")
            return ("for", d, p, it, g, self.block())
        if t == "match":
            self.eat()
            s = None
            if self.pk() == "(":
                self.eat()
                s = self.expr()
                self.eat(")")
            self.eat("{")
            cs = []
            while self.pk() == "case":
                self.eat()
                pats, simple = [], True
                while self.pk() not in ("=>", "where"):
                    if (
                        s is not None
                        and self.t[self.i][0] in ("num", "rune")
                        and self.pk(1) in ("=>", "|", "where")
                    ):
                        pats.append(self.prim())
                    elif (
                        s is not None
                        and self.t[self.i][0] == "id"
                        and self.pk(1) == "."
                        and self.pk(3) in ("=>", "|")
                    ):
                        pats.append(("enum", self.nid(), self.eat() + self.eat() + self.eat()))
                    elif self.pk() == "_" and self.pk(1) == "=>":
                        self.eat()
                        pats = "any"
                        break
                    elif self.pk() == "|":
                        self.eat()
                    else:
                        simple = False
                        if self.pk() in ("(", "["):
                            self.skip()
                        else:
                            self.eat()
                if self.pk() == "where":
                    simple = False
                    self.eat()
                    self.expr()
                self.eat("=>")
                b = []
                while self.pk() not in ("case", "}"):
                    if self.pk() == ";":
                        self.eat()
                    else:
                        b.append(self.stmt())
                cs.append((pats if simple else None, ("block", d, b)))
            self.eat("}")
            return ("match", d, s, cs)
        if t in ("unsafe",) and self.pk(1) == "{":
            self.eat()
            return self.block()
        if t == "synchronized":
            self.eat()
            self.skip()
            return ("locked", d, self.block())
        if t in ("spawn", "try", "quote"):
            a = self.i
            self.eat()
            if self.pk() == "(":
                self.skip()
            self.skip()
            while self.pk() in ("catch", "finally"):
                self.eat()
                if self.pk() == "(":
                    self.skip()
                self.skip()
            return ("havoc", d, {x[1] for x in self.t[a : self.i] if x[0] == "id"})
        if t in ("return", "throw", "break", "continue"):
            self.eat()
            e = (
                None
                if self.nl() or self.pk() in ("}", ";", ")") or t in ("break", "continue")
                else self.expr()
            )
            return ("ret" if t == "return" else "jump", d, e, t)
        if k == "id":
            self.eat()
            return ("var", d, t)
        raise PErr(f"prim {t!r} line {self.lineof(self.t[self.i][2])}")
