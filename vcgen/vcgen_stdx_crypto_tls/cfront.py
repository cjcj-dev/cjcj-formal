"""C / C++ statement and expression parser for the native half. Unknown syntax raises; nothing is skipped silently."""
import re
from functools import lru_cache
from inventory import ROOT

TOK = re.compile(r'''\s+|//[^\n]*|/\*.*?\*/|(?P<s>(?:u8|L|u|U)?"(?:\\.|[^"\\])*")|(?P<c>'(?:\\.|[^'\\])+')|(?P<n>0[xX][\da-fA-F]+[uUlL]*|\d+(?:\.\d+)?[uUlLfF]*)|(?P<i>[A-Za-z_]\w*)|(?P<o>\.\.\.|<<=|>>=|->|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||[-+*/%&|^]=|::|[-+*/%&|^~!<>=?:;,.(){}\[\]#])''', re.S)
QUAL = set("static const volatile extern register inline constexpr mutable struct enum union typename".split())
PRIM = set("void char short int long unsigned signed float double bool auto".split())
PREC = {"||": 1, "&&": 2, "|": 3, "^": 4, "&": 5, "==": 6, "!=": 6, "<": 7, ">": 7, "<=": 7, ">=": 7, "<<": 8, ">>": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10}
ASG = {"=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="}


def tokens(text):
    out, i = [], 0
    while i < len(text):
        m = TOK.match(text, i)
        if not m:
            raise SyntaxError("lex " + text[i:i + 20])
        if m.lastgroup:
            out.append((m.lastgroup, m[m.lastgroup]))
        i = m.end()
    return out


def directives(text):
    out, keep = [], [True]
    for line in re.sub(r"\\\r?\n", " ", text).split("\n"):
        d = re.match(r"\s*#\s*(\w+)", line)
        if d:
            if d[1] in ("if", "ifdef", "ifndef"):
                keep.append(True)
            elif d[1] in ("else", "elif"):
                keep[-1] = False
            elif d[1] == "endif":
                keep.pop()
        elif all(keep):
            out.append(line)
    return "\n".join(out)


@lru_cache(None)
def macros(rel):
    """Function-like macros with control flow, from the file and its sibling headers. Definitions are the real ones."""
    path = ROOT / rel
    defs = {}
    for f in sorted(path.parent.glob("*.h")) + [path]:
        text = re.sub(r"\\\r?\n", " ", f.read_text(encoding="utf-8-sig"))
        for m in re.finditer(r"(?m)^[ \t]*#[ \t]*define[ \t]+(\w+)\(([^)]*)\)[ \t]+(.*)$", text):
            defs[m[1]] = ([p.strip() for p in m[2].split(",") if p.strip()], tokens(m[3]))
    flow = {k for k, (p, t) in defs.items() if any(w in ("return", "goto", "if") for _, w in t)}
    while True:
        more = {k for k, (p, t) in defs.items() if k not in flow and any(w in flow for _, w in t)}
        if not more:
            return {k: defs[k] for k in flow}
        flow |= more


def close(t, i):
    pair = {"(": ")", "[": "]", "{": "}"}
    stack = []
    for j in range(i, len(t)):
        if t[j][0] != "o":
            continue
        w = t[j][1]
        if w in pair:
            stack.append(pair[w])
        elif w in ")]}":
            if not stack or stack.pop() != w:
                raise SyntaxError("unbalanced")
            if not stack:
                return j
    raise SyntaxError("unclosed")


def split(t, empties=False):
    out, cur, d = [], [], 0
    for x in t:
        if x[0] == "o":
            d += (x[1] in "([{") - (x[1] in ")]}")
        if x == ("o", ",") and d == 0:
            out.append(cur)
            cur = []
        else:
            cur.append(x)
    return out + [cur] if cur or empties and out else out


def expand(t, defs, depth=0):
    if depth > 8:
        raise SyntaxError("macro recursion")
    out, i = [], 0
    while i < len(t):
        k, w = t[i]
        if k == "i" and w in defs and t[i + 1:i + 2] == [("o", "(")]:
            params, body = defs[w]
            j = close(t, i + 1)
            args = split(t[i + 2:j], True)
            if len(args) != len(params):
                raise SyntaxError("macro arity " + w)
            env, new, q = dict(zip(params, args)), [], 0
            while q < len(body):
                if body[q:q + 2] == [("o", "#")] * 2:  # Token paste.
                    right = env.get(body[q + 2][1], [body[q + 2]])
                    if right:
                        new[-1] = (new[-1][0], new[-1][1] + right[0][1])
                        new += right[1:]
                    q += 3
                    continue
                if body[q] == ("o", "#") and body[q + 1:] and body[q + 1][1] in env:
                    new.append(("s", '"' + " ".join(x[1] for x in env[body[q + 1][1]]) + '"'))
                    q += 2
                    continue
                new += env.get(body[q][1], [body[q]]) if body[q][0] == "i" else [body[q]]
                q += 1
            out += expand(new, defs, depth + 1)
            i = j + 1
        else:
            out.append(t[i])
            i += 1
    return out


class Parser:
    def __init__(self, t):
        self.t, self.i = t, 0

    def w(self, k=0):
        return self.t[self.i + k][1] if self.i + k < len(self.t) and self.t[self.i + k][0] in "oi" else None

    def kind(self, k=0):
        return self.t[self.i + k][0] if self.i + k < len(self.t) else None

    def eat(self, x):
        if self.w() != x:
            raise SyntaxError(f"expected {x} at {[y[1] for y in self.t[self.i:self.i + 8]]}")
        self.i += 1

    def opt(self, x):
        if self.w() == x:
            self.i += 1
            return True
        return False

    # ---- types
    def template(self, paren=False):
        if self.w() != "<":
            return ""
        d, j = 0, self.i
        while j < len(self.t):
            k, w = self.t[j]
            if w == "<":
                d += 1
            elif w in (">", ">>"):
                d -= len(w)
            elif not (k in "in" or w in ("::", ",", "*", "&") or paren and w in "()"):
                return ""
            j += 1
            if d <= 0:
                text = "".join(x[1] for x in self.t[self.i:j])
                self.i = j
                return text
        return ""

    def qname(self):
        if self.kind() != "i":
            return None
        n = self.w()
        self.i += 1
        while True:
            save = self.i
            tpl = self.template(n.startswith("std::"))
            if tpl and self.w() not in ("::", "(", "{", ">", ",", ")", "*", "&") and self.kind() != "i":
                self.i, tpl = save, ""
            n += tpl
            if self.w() == "::" and self.kind(1) == "i":
                self.i += 1
                n += "::" + self.w()
                self.i += 1
            else:
                return n

    def type(self):
        words, core = [], False
        while self.kind() == "i":
            if self.w() in QUAL:
                words.append(self.w())
                self.i += 1
            elif self.w() in PRIM:
                words.append(self.w())
                self.i += 1
                core = True
            elif not core and self.w() == "_Atomic" and self.w(1) == "(":
                j = close(self.t, self.i + 1)
                words += ["_Atomic", *[x[1] for x in self.t[self.i + 2:j]]]
                self.i = j + 1
                core = True
            elif not core:
                words.append(self.qname())
                core = True
            else:
                break
        while self.w() in ("*", "&", "&&", "const"):
            words.append(self.w())
            self.i += 1
        return " ".join(words) if core else None

    def declaration(self):
        save = self.i
        ty = self.type()
        if ty:
            if self.w() == "(" and self.w(1) == "*" and self.kind(2) == "i" and self.w(3) == ")":
                name = self.w(2)
                self.i += 4
                self.i = close(self.t, self.i) + 1
                return self.declarator(ty + " fnptr", name)
            if self.kind() == "i" and self.w(1) in ("=", ";", "(", "{", "[", ",", ":"):
                name = self.w()
                self.i += 1
                return self.declarator(ty, name)
        self.i = save
        return None

    def declarator(self, ty, name):
        out = []
        while True:
            init, t = None, ty
            while self.w() == "[":
                self.i = close(self.t, self.i) + 1
                t += "[]"
            if self.opt("="):
                init = self.expr(2)
            elif self.w() in ("(", "{") :
                j = close(self.t, self.i)
                inner = split(self.t[self.i + 1:j])
                self.i = j + 1
                init = ("call", ("id", "ctor " + ty), [Parser(x).whole() for x in inner])
            out.append(("decl", name, t, init))
            if self.w() != ",":
                return out
            self.i += 1
            ty2 = ty.rstrip("*& ")
            while self.w() in ("*", "&"):
                ty2 += " " + self.w()
                self.i += 1
            ty, name = ty2, self.w()
            self.i += 1

    def whole(self):
        e = self.expr()
        if self.i != len(self.t):
            raise SyntaxError("trailing " + str(self.t[self.i:self.i + 5]))
        return e

    # ---- expressions
    def expr(self, floor=0):
        """floor 0 admits comma, 2 admits assignment."""
        e = self.assign()
        while floor == 0 and self.opt(","):
            e = ("comma", e, self.assign())
        return e

    def assign(self):
        l = self.binary(1)
        if self.w() == "?":
            self.i += 1
            a = self.expr()
            self.eat(":")
            return ("cond", l, a, self.assign())
        if self.w() in ASG:
            op = self.w()
            self.i += 1
            return ("asg", op, l, self.assign())
        return l

    def binary(self, p):
        l = self.unary()
        while self.w() in PREC and PREC[self.w()] >= p:
            op = self.w()
            self.i += 1
            l = ("bin", op, l, self.binary(PREC[op] + 1))
        return l

    def cast(self):
        j = close(self.t, self.i)
        q = Parser(self.t[self.i + 1:j])
        ty = q.type()
        if not ty or q.i != len(q.t):
            return None
        first = [x for x in ty.split() if x not in QUAL]
        nxt = self.t[j + 1] if j + 1 < len(self.t) else ("o", ";")
        sure = ty.endswith("*") or first[0] in PRIM or first[0].endswith("_t")
        if nxt[0] in "inscx" or nxt[1] == "(" and nxt[0] == "o" or sure and nxt[1] in ("&", "*", "~", "!", "-", "+", "{"):
            self.i = j + 1
            return ty
        return None

    def unary(self):
        w = self.w()
        if self.kind() == "o" and w in ("!", "~", "-", "+", "*", "&", "++", "--"):
            self.i += 1
            return ("un", w, self.unary())
        if w == "sizeof":
            self.i += 1
            if self.w() == "(":
                j = close(self.t, self.i)
                text = " ".join(x[1] for x in self.t[self.i + 1:j])
                self.i = j + 1
            else:
                a = self.i
                self.unary()
                text = " ".join(x[1] for x in self.t[a:self.i])
            return ("sizeof", text)
        if w == "new":
            self.i += 1
            ty = self.type() or "?"
            args = []
            if self.w() in ("(", "[", "{"):
                j = close(self.t, self.i)
                args = [Parser(x).whole() for x in split(self.t[self.i + 1:j])]
                self.i = j + 1
            return ("call", ("id", "new " + ty), args)
        if w == "delete":
            self.i += 1
            if self.w() == "[":
                self.i += 2
            return ("call", ("id", "delete"), [self.unary()])
        if self.kind() == "o" and w == "(":
            ty = self.cast()
            if ty:
                return ("cast", ty, self.unary())
        return self.postfix()

    def args(self):
        j = close(self.t, self.i)
        out = [Parser(x).whole() for x in split(self.t[self.i + 1:j])]
        self.i = j + 1
        return out

    def postfix(self):
        k = self.kind()
        w = self.t[self.i][1] if k else None
        if k == "n":
            self.i += 1
            m = re.match(r"0[xX][\da-fA-F]+|\d+", w)
            e = ("num", int(m[0], 0) if m[0].lower().startswith("0x") else int(m[0])) if "." not in w else ("str", w)
        elif k == "s":
            text = ""
            while self.kind() == "s" or self.kind() == "i" and self.kind(1) == "s" and self.t[self.i][1].isupper():
                text += self.t[self.i][1]
                self.i += 1
            e = ("str", text)
        elif k == "c":
            self.i += 1
            e = ("num", ord(eval(w)))
        elif w == "(" and k == "o":
            self.i += 1
            e = self.expr()
            self.eat(")")
        elif w == "{" and k == "o":
            e = ("call", ("id", "aggregate"), self.args())
        elif w == "." and k == "o" and self.kind(1) == "i" and self.w(2) == "=":
            n = self.w(1)
            self.i += 3
            e = ("call", ("id", "designated ." + n), [self.expr(2)])
        elif w == "[" and k == "o":
            a = self.i
            self.i = close(self.t, self.i) + 1
            if self.w() == "(":
                self.i = close(self.t, self.i) + 1
            while self.w() != "{":
                if self.w() in (None, ";"):
                    raise SyntaxError("lambda")
                self.i += 1
            self.i = close(self.t, self.i) + 1
            body = self.t[a:self.i]
            return ("lambda", " ".join(x[1] for x in body), sorted({x[1] for x in body if x[0] == "i"}))
        elif w == "::" and k == "o":
            self.i += 1
            e = ("id", "::" + self.qname())
        elif k == "i":
            e = ("id", self.qname())
        else:
            raise SyntaxError(f"primary {self.t[self.i:self.i + 6]}")
        while True:
            w = self.w() if self.kind() == "o" else None
            if w == "(":
                e = ("call", e, self.args())
            elif w == "{" and e[0] == "id":
                e = ("call", ("id", "ctor " + e[1]), self.args())
            elif w == "[":
                self.i += 1
                x = self.expr()
                self.eat("]")
                e = ("idx", e, x)
            elif w in (".", "->"):
                self.i += 1
                self.opt("~")
                e = ("mem", e, self.qname(), w)
            elif w in ("++", "--"):
                self.i += 1
                e = ("post", w, e)
            else:
                return e

    # ---- statements
    def block(self):
        self.eat("{")
        out = []
        while not self.opt("}"):
            out += self.statement()
        return ("block", out)

    def one(self):
        s = self.statement()
        return s[0] if len(s) == 1 else ("block", s)

    def statement(self):
        w = self.w()
        if w == "{":
            return [self.block()]
        if self.opt(";"):
            return []
        if w == "if":
            self.i += 1
            self.opt("constexpr")
            self.eat("(")
            pre = self.declaration()
            if pre:
                if self.opt(";"):
                    c = self.expr()
                else:
                    c = ("id", pre[-1][1])
            else:
                c = self.expr()
            self.eat(")")
            a = self.one()
            b = self.one() if self.opt("else") else ("block", [])
            s = ("if", c, a, b)
            return [("block", pre + [s])] if pre else [s]
        if w in ("while", "switch"):
            self.i += 1
            self.eat("(")
            c = self.expr()
            self.eat(")")
            return [(w, c, self.one())]
        if w == "do":
            self.i += 1
            b = self.one()
            self.eat("while")
            self.eat("(")
            c = self.expr()
            self.eat(")")
            self.opt(";")
            return [("do", b, c)]
        if w == "for":
            self.i += 1
            self.eat("(")
            init = [] if self.w() == ";" else self.declaration()
            if init and self.opt(":"):
                e = self.expr()
                self.eat(")")
                return [("range", init[0][1], e, self.one())]
            if init is None:
                init = [("expr", self.expr())]
            self.eat(";")
            c = ("num", 1) if self.w() == ";" else self.expr()
            self.eat(";")
            step = [] if self.w() == ")" else [("expr", self.expr())]
            self.eat(")")
            return [("block", init + [("for", c, step, self.one())])]
        if w == "case":
            self.i += 1
            e = self.assign()
            self.eat(":")
            return [("case", e)]
        if w == "default" and self.w(1) == ":":
            self.i += 2
            return [("default",)]
        if w in ("break", "continue"):
            self.i += 1
            self.eat(";")
            return [(w,)]
        if w == "goto":
            n = self.w(1)
            self.i += 2
            self.eat(";")
            return [("goto", n)]
        if w in ("return", "throw"):
            self.i += 1
            e = None if self.w() == ";" else self.expr()
            self.eat(";")
            return [(w, e)]
        if self.kind() == "i" and self.w(1) == ":":
            self.i += 2
            return [("label", w)]
        if w == "typedef":  # Type alias only: no run-time effect.
            while self.w() != ";":
                self.i += 1
            self.i += 1
            return []
        if w in ("try", "asm", "__asm__", "using"):
            raise SyntaxError("statement " + w)
        d = self.declaration()
        if d is None:
            d = [("expr", self.expr())]
        self.eat(";")
        return d


def function(source, row, rel):
    """Return (params, body AST) for one extracted native declaration."""
    lines = source.split("\n")
    text = directives("\n".join(lines[row["line"] - 1:row["end_line"]]))
    t = tokens(text)
    short = re.split(r"::|\.", row["name"])[-1]
    at = next(i for i in range(len(t) - 1) if t[i][1].lstrip("~") == short.lstrip("~") and t[i + 1] == ("o", "("))
    j = close(t, at + 1)
    params = []
    for p in split(t[at + 2:j]):
        q = Parser(p)
        ty = q.type()
        name = next((x[1] for x in reversed(p) if x[0] == "i"), None)
        if len(p) > 1 and name and name not in PRIM:
            params.append((name, ty or ""))
    i = j + 1
    inits = []
    if i < len(t) and t[i] == ("o", ":"):
        i += 1
        while True:
            n = t[i][1]
            e = close(t, i + 1)
            inits.append(("expr", ("asg", "=", ("mem", ("id", "this"), n, "->"), ("call", ("id", "init " + n), [Parser(x).whole() for x in split(t[i + 2:e])]))))
            i = e + 1
            if t[i] != ("o", ","):
                break
            i += 1
    while t[i] != ("o", "{"):
        i += 1
    p = Parser(expand(t[i:close(t, i) + 1], macros(rel)))
    body = p.block()
    if p.i != len(p.t):
        raise SyntaxError("body tail")
    return params, ("block", inits + body[1])
