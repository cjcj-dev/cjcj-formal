"""Preprocessor, lexer and parser for the C, C++ and Cangjie subset used by the target bodies."""
import re

TOK = re.compile(r"""(?P<ws>\s+)|(?P<com>//[^\n]*|/\*.*?\*/)|(?P<chr>[brL]?'(?:\\u\{[0-9A-Fa-f]+\}|\\.|[^'\\])')|(?P<str>"(?:\\.|[^"\\])*")
|(?P<num>(?:0[bB][01_]+|0[xX][0-9a-fA-F_]+|\d[\d_]*(?:\.\d+)?)(?:[ui](?:8|16|32|64)|[uUlL]+)?)|(?P<id>[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*)
|(?P<op>==>|->|\+\+|--|&&|\|\||[-+*/%&|^]=|<<|>>|<=|>=|==|!=|[-+*/%&|^!~<>=?:;,.(){}\[\]@$\#\\])""", re.S | re.X)
PREC = {"==>": 2, "||": 4, "&&": 5, "|": 6, "^": 7, "&": 8, "==": 9, "!=": 9, "<": 10, ">": 10, "<=": 10, ">=": 10,
        "<<": 11, ">>": 11, "+": 12, "-": 12, "*": 13, "/": 13, "%": 13}
TYPES = {"int": (32, 1), "unsigned": (32, 0), "unsigned int": (32, 0), "char": (8, 1), "bool": (1, 0), "size_t": (64, 0), "ssize_t": (64, 1),
         "intptr_t": (64, 1), "uintptr_t": (64, 0), "HANDLE": (64, 0), "DWORD": (32, 0), "BOOL": (32, 1), "mode_t": (32, 0), "pid_t": (32, 1), "void": (64, 0),
         "double": (64, 0), "float": (32, 0), "__uint128_t": (128, 0), "Int64": (64, 1), "Int32": (32, 1), "Int16": (16, 1), "Int8": (8, 1),
         "UInt64": (64, 0), "UInt32": (32, 0), "UInt16": (16, 0), "UInt8": (8, 0), "Byte": (8, 0), "Rune": (32, 0), "Bool": (1, 0), "CJErrorCode": (32, 1), "Dl_info": (64, 0), "NativeClock": (64, 1)}
for _w in (8, 16, 32, 64):
    TYPES[f"int{_w}_t"], TYPES[f"uint{_w}_t"] = (_w, 1), (_w, 0)


class Drift(Exception):
    """The live source left the supported subset or no longer matches a contract."""


def lex(src):
    out, i, nl = [], 0, False
    while i < len(src):
        m = TOK.match(src, i)
        if not m:
            raise Drift(f"lex {src[i:i + 30]!r}")
        i, k = m.end(), m.lastgroup
        if k in ("ws", "com"):
            nl |= "\n" in m[0]
            continue
        out.append((k, m[0], nl))
        nl = False
    return out + [("eof", "", True)]


def num(text):
    if text[-1:] == "'":
        body = text[text.index("'") + 1:-1]
        if body.startswith("\\u"):
            return int(body[3:-1], 16), None
        return ({"\\0": 0, "\\n": 10, "\\r": 13, "\\t": 9, "\\\\": 92, "\\'": 39}[body] if body[0] == "\\" else ord(body)), None
    m = re.fullmatch(r"(0[bB][01_]+|0[xX][0-9a-fA-F_]+|[\d_]+(?:\.\d+)?)([ui](?:8|16|32|64)|[uUlL]+)?", text)
    raw, suf = m[1].replace("_", ""), m[2]
    if "." in raw:
        return float(raw), None
    ty = (int(suf[1:]), int(suf[0] == "i")) if suf and suf[1:].isdigit() else None
    if suf and not ty:
        ty = (64 if "l" in suf.lower() else 32, int("u" not in suf.lower()))
    return int(raw, 0) if raw[:2].lower() in ("0x", "0b") else int(raw), ty


class Parser:
    def __init__(self, src, cj=False):
        self.t, self.i, self.cj, self.depth = lex(src), 0, cj, 0

    def v(self, k=0):
        return self.t[min(self.i + k, len(self.t) - 1)][1]

    def eat(self, x=None):
        v = self.v()
        if x is not None and v != x:
            raise Drift(f"expected {x!r}, got {v!r} near {' '.join(t[1] for t in self.t[max(0, self.i - 8):self.i + 4])}")
        self.i += 1
        return v

    def stop(self):
        return self.cj and self.depth == 0 and self.t[self.i][2]

    def expr(self, lo=0):
        a = self.unary()
        while True:
            op = self.v()
            if op == "?" and lo <= 3:
                self.eat()
                x = self.expr()
                self.eat(":")
                a = ("ite", a, x, self.expr(3))
            elif op in PREC and PREC[op] >= lo and not (self.stop() and op in "-+*&"):
                self.eat()
                a = ("bin", op, a, self.expr(PREC[op] + (op != "==>")))
            else:
                return a

    def group(self, close):
        self.depth += 1
        out = []
        while self.v() != close:
            out.append(self.expr())
            if self.v() == ",":
                self.eat()
        self.depth -= 1
        self.eat(close)
        return out

    def cast(self):
        if self.cj or self.v() != "(":
            return None
        j, ids, stars = self.i + 1, [], 0
        while self.t[j][0] == "id" or self.t[j][1] == "*":
            if self.t[j][1] == "*":
                stars += 1
            elif self.t[j][1] not in ("const", "struct", "enum"):
                ids.append(self.t[j][1])
            j += 1
        if self.t[j][1] != ")" or not ids or not (stars or " ".join(ids) in TYPES):
            return None
        self.i = j + 1
        return " ".join(ids) + "*" * stars

    def unary(self):
        v = self.v()
        if v in ("!", "~", "-", "*", "&"):
            self.eat()
            return ("un", v, self.unary())
        ty = self.cast()
        if ty and self.v() == "{":
            self.eat()
            return ("zero", self.group("}"))
        return ("cast", ty, self.unary()) if ty else self.postfix()

    def postfix(self):
        k, v, _ = self.t[self.i]
        self.i += 1
        if k in ("num", "chr"):
            a = ("num", *num(v))
        elif k == "str":
            a = ("str", v)
        elif v == "(":
            self.depth += 1
            a = self.expr()
            self.depth -= 1
            self.eat(")")
        elif v == "sizeof":
            self.eat("(")
            start, d = self.i, 1
            while d:
                d += {"(": 1, ")": -1}.get(self.eat(), 0)
            a = ("sizeof", "".join(t[1] for t in self.t[start:self.i - 1]))
        elif v == "if" and self.cj:
            self.eat("(")
            c = self.group(")")[0]
            x = self.valblock()
            self.eat("else")
            a = ("ite", c, x, self.postfix() if self.v() == "if" else self.valblock())
        elif v == "reinterpret_cast":
            while self.eat() != ">":
                pass
            self.eat("(")
            a = self.group(")")[0]
        elif k == "id":
            a = ("id", v)
        else:
            raise Drift(f"primary {v!r}")
        while True:
            v = self.v()
            if v in (".", "->"):
                self.eat()
                a = ("mem", a, v, self.eat())
            elif v == "(" and not self.stop():
                self.eat()
                a = ("call", a, self.group(")"))
            elif v == "[" and not self.stop():
                self.eat()
                a = ("idx", a, self.group("]")[0])
            else:
                return a

    def valblock(self):
        self.eat("{")
        d, self.depth = self.depth, 0
        a = self.expr()
        self.depth = d
        self.eat("}")
        return a

    def block(self):
        self.eat("{")
        out = []
        while self.v() != "}":
            out += self.stmt()
        self.eat("}")
        return out

    def decl(self):
        j, ty = self.i, []
        while self.t[j][0] == "id" or self.t[j][1] == "*":
            ty.append(self.t[j][1])
            j += 1
        if len(ty) < 2 or ty[-1] == "*" or ty[0] in ("return", "case") or self.t[j][1] not in ("=", ";", "{", "["):
            return None
        self.i, out = j, []
        name = ty.pop()
        static = "static" in ty and "const" not in ty
        tn = " ".join(x for x in ty if x not in ("static", "const", "struct", "enum", "*")) + "*" * ty.count("*")
        if self.v() == "[":
            self.eat()
            self.group("]")
            self.eat(";")
            return [("decl", "array", name, None, False)]
        while True:
            init = None
            if self.v() == "=":
                self.eat()
            elif self.v() != "{":
                out.append(("decl", tn, name, None, static))
                name = None
            if name:
                if self.v() == "{":
                    self.eat()
                    init = ("zero", self.group("}"))
                else:
                    init = self.expr()
                out.append(("decl", tn, name, init, static))
            if self.v() != ",":
                break
            self.eat()
            name = self.eat()
        self.eat(";")
        return out

    def stmt(self):
        v = self.v()
        if v == "{":
            return self.block()
        if v == ";":
            self.eat()
            return []
        if v in ("while", "for", "do", "goto", "match", "try"):
            raise Drift(f"unsupported statement {v}")
        if v == "if":
            self.eat()
            self.eat("(")
            c = self.group(")")[0]
            x, y = self.stmt(), []
            if self.v() == "else":
                self.eat()
                y = self.stmt()
            return [("if", c, x, y)]
        if v == "switch":
            self.eat()
            self.eat("(")
            c, arms = self.group(")")[0], []
            self.eat("{")
            while self.v() != "}":
                labels, body = [], []
                while self.v() in ("case", "default"):
                    labels.append(self.expr(4) if self.eat() == "case" else None)
                    self.eat(":")
                while self.v() not in ("case", "default", "}"):
                    body += self.stmt()
                arms.append((labels, body))
            self.eat("}")
            return [("switch", c, arms)]
        if v in ("break", "return"):
            self.eat()
            e = None if v == "break" or self.v() == ";" else self.expr()
            self.eat(";")
            return [(v, e)]
        d = None if self.cj else self.decl()
        if d:
            return d
        a = self.expr()
        if self.v() in ("=", "+=", "-=", "|=", "&="):
            op = self.eat()
            b = self.expr()
            a = ("set", a, b if op == "=" else ("bin", op[:-1], a, b))
        if not self.cj:
            self.eat(";")
        return [("expr", a)]


def preprocess(text, defs):
    """Select conditional arms, keeping line numbers. Unknown macros are undefined, as in C."""
    out, stack = [], []

    def test(s):
        s = re.sub(r"defined\s*\(?\s*(\w+)\s*\)?", lambda m: str(int(m[1] in defs)), s)
        s = re.sub(r"\b[A-Za-z_]\w*\b", lambda m: str(int(defs.get(m[0], 0) or 0)), s)
        s = re.sub(r"!(?!=)", " not ", s.replace("&&", " and ").replace("||", " or "))
        return bool(eval(s, {"__builtins__": {}}))
    text = re.sub(r"\\\n", "\x01", text)
    for line in text.split("\n"):
        m = re.match(r"\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b(.*)", line)
        live = all(x[0] for x in stack)
        if m:
            k, c = m[1], re.split(r"//|/\*", m[2])[0].replace("\x01", " ").strip()
            if k in ("if", "ifdef", "ifndef"):
                on = live and (test(c) if k == "if" else (c in defs) == (k == "ifdef"))
                stack.append([on, on, live])
            elif k == "elif":
                x = stack[-1]
                x[0] = x[2] and not x[1] and test(c)
                x[1] |= x[0]
            elif k == "else":
                stack[-1][0] = stack[-1][2] and not stack[-1][1]
            else:
                stack.pop()
            line = "\x01" * line.count("\x01")
        out.append(line if live or m else "\x01" * line.count("\x01"))
    return "\n".join(out).replace("\x01", "\\\n")
