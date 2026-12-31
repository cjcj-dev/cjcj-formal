"""Source slicing and a small C / Cangjie expression -> Z3 translator."""
import json, os, re, sys
from pathlib import Path
import z3

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
FORMAL = HERE.parents[1]
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
from symbol_coverage import extract_symbols  # noqa: E402

ROOTS = {
    "cangjie-runtime": Path(os.environ.get("STDLIB_ROOT", FORMAL / "cangjie-runtime")),
    "cangjie-stdx": Path(os.environ.get("STDX_ROOT", FORMAL / "cangjie-stdx")),
}
ANCHORS = {a["model"]: a for a in json.loads((HERE / "anchors.json").read_text())["anchors"]}
LIT = re.compile(r"b?'(?:\\.|[^'\\\n])+'|\"(?:\\.|[^\"\\\n])*\"|//[^\n]*|/\*.*?\*/", re.S)


def normalize(text):
    text = LIT.sub(lambda m: " " if m[0][:2] in ("//", "/*") else m[0], text)
    return " ".join(text.split())


def source(repo, rel):
    return (ROOTS[repo] / rel).read_text()


def body(model):
    a = ANCHORS[model]
    src = source(a["repo"], a["file"])
    rows = [s for s in extract_symbols(src, native=a["file"].endswith(".c"))
            if s["qualified"].replace("::", ".") == a["symbol"] and s["line"] == a["line"] and s["has_body"]]
    if len(rows) != 1:
        raise LookupError(f"{model}: {a['symbol']}@{a['line']} resolves to {len(rows)} declarations")
    return normalize("\n".join(src.splitlines()[rows[0]["line"] - 1 : rows[0]["end_line"]]))


def whole(model):
    a = ANCHORS[model]
    return normalize(source(a["repo"], a["file"]))


def grab(text, rx, group=1):
    m = re.search(rx, text)
    if not m:
        raise LookupError("pattern not in source: " + rx)
    return m[group]


TOK = re.compile(
    r"\s*(?:(?P<num>0[xX][\da-fA-F_]+|0b[01_]+|\d[\d_]*)(?:[uUiI]\d+|[uUlL]+)?|(?P<chr>b?'(?:\\.|[^'\\])+')"
    r"|(?P<name>[A-Za-z_]\w*)|(?P<op>->|&&|\|\||==|!=|<=|>=|<<|>>|[-+*/%<>!~&|^?:()\[\]{},.]))")
CAST = re.compile(r"\((?:size_t|u?int(?:8|16|32|64)_t|DWORD|int|unsigned(?: int)?|long)\)")
CONV = {"Int64", "UInt64", "Int32", "UInt32", "UInt8", "sizeof"}
ESC = {"n": 10, "r": 13, "t": 9, "b": 8, "f": 12, "\\": 92, "'": 39, '"': 34, "0": 0}
PREC = {"||": 1, "&&": 2, "|": 3, "^": 4, "&": 5, "==": 6, "!=": 6, "<": 7, "<=": 7, ">": 7, ">=": 7,
        "<<": 8, ">>": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10}


def isbv(x):
    return z3.is_bv(x)


def boolean(x):
    if isinstance(x, bool):
        return z3.BoolVal(x)
    return x if z3.is_bool(x) else x != 0


class Parser:
    def __init__(self, text, env, unsigned):
        text = re.sub(r"unsafe \{ ([^{}]*) \}", r"\1", text)
        self.text, self.env, self.u, self.t, i = CAST.sub("", text), env, unsigned, [], 0
        while self.text[i:].strip():
            m = TOK.match(self.text, i)
            if not m:
                raise SyntaxError(self.text[i:])
            self.t.append((m.lastgroup, m[m.lastgroup]))
            i = m.end()
        self.i = 0

    def peek(self):
        return self.t[self.i][1] if self.i < len(self.t) and self.t[self.i][0] != "chr" else None

    def take(self, want=None):
        k, v = self.t[self.i]
        if want and v != want:
            raise SyntaxError(f"expected {want}, got {v} in {self.text}")
        self.i += 1
        return k, v

    def ternary(self):
        c = self.binary(1)
        if self.peek() != "?":
            return c
        self.take()
        a = self.ternary()
        self.take(":")
        return self.ite(c, a, self.ternary())

    def ite(self, c, a, b):
        c = boolean(c)
        if isinstance(a, int) and isinstance(b, int):
            w = next((v.sort() for v in self.env.values() if z3.is_bv(v) or z3.is_int(v)), z3.IntSort())
            mk = (lambda n: z3.BitVecVal(n, w.size())) if w.kind() == z3.Z3_BV_SORT else z3.IntVal
            a, b = mk(a), mk(b)
        a, b = self.unify(a, b)
        return z3.If(c, a, b)

    def unify(self, a, b):
        if isbv(a) and isbv(b) and a.size() != b.size():
            w = max(a.size(), b.size())
            ext = z3.ZeroExt if self.u else z3.SignExt
            a = ext(w - a.size(), a) if a.size() < w else a
            b = ext(w - b.size(), b) if b.size() < w else b
        return a, b

    def binary(self, level):
        a = self.unary()
        while (op := self.peek()) in PREC and PREC[op] >= level:
            self.take()
            a = self.apply(op, a, self.binary(PREC[op] + 1))
        return a

    def apply(self, op, a, b):
        if op in ("&&", "||"):
            return (z3.And if op == "&&" else z3.Or)(boolean(a), boolean(b))
        if isinstance(a, bool) or z3.is_bool(a) or z3.is_bool(b):
            return a == b if op == "==" else a != b
        a, b = self.unify(a, b)
        bv = isbv(a) or isbv(b)
        if bv and not isbv(a):
            a = z3.BitVecVal(a, b.size())
        if self.u and bv:
            f = {"<": z3.ULT, "<=": z3.ULE, ">": z3.UGT, ">=": z3.UGE, "/": z3.UDiv, "%": z3.URem}.get(op)
            if f:
                return f(a, b)
        if op == ">>" and bv:
            return z3.LShR(a, b)
        return {"<": lambda: a < b, "<=": lambda: a <= b, ">": lambda: a > b, ">=": lambda: a >= b,
                "==": lambda: a == b, "!=": lambda: a != b, "+": lambda: a + b, "-": lambda: a - b,
                "*": lambda: a * b, "/": lambda: a // b if isinstance(a, int) and isinstance(b, int) else a / b,
                "%": lambda: a % b, "<<": lambda: a << b, ">>": lambda: a >> b,
                "&": lambda: a & b, "|": lambda: a | b, "^": lambda: a ^ b}[op]()

    def unary(self):
        op = self.peek()
        if op == "!":
            self.take()
            x = self.unary()
            # Cangjie overloads ! as bitwise complement on integers.
            return ~x if isbv(x) and not self.env.get("__c__") else z3.Not(boolean(x))
        if op == "~":
            self.take()
            return ~self.unary()
        if op == "-":
            self.take()
            return -self.unary()
        return self.atom()

    def atom(self):
        k, v = self.take()
        if v == "(" and k == "op":
            x = self.ternary()
            self.take(")")
            return x
        if k == "num":
            v = v.replace("_", "")
            return int(v, 0) if v[:2].lower() in ("0x", "0b") else int(v)
        if k == "chr":
            s = v.lstrip("b")[1:-1]
            return ESC[s[1]] if s[0] == "\\" else ord(s)
        if k != "name":
            raise SyntaxError(f"{v} in {self.text}")
        if v == "if":
            self.take("(")
            c = self.ternary()
            self.take(")"), self.take("{")
            a = self.ternary()
            self.take("}"), self.take("else")
            if self.peek() == "if":
                return self.ite(c, a, self.atom())
            self.take("{")
            b = self.ternary()
            self.take("}")
            return self.ite(c, a, b)
        raw, args = v, None
        while True:
            p = self.peek()
            if p in (".", "->"):
                self.take()
                raw, args = raw + p + self.take()[1], None
            elif p in ("(", "["):
                close, start, depth = {"(": ")", "[": "]"}[p], self.i, 0
                j = self.i
                while True:
                    s = self.t[j][1] if self.t[j][0] == "op" else ""
                    depth += (s == p) - (s == close)
                    j += 1
                    if not depth:
                        break
                key = raw + "".join(x[1] for x in self.t[start:j])
                if key in self.env or raw not in self.env and raw not in CONV:
                    raw, self.i = key, j
                    continue
                self.take()
                vals = []
                while self.peek() != close:
                    vals.append(self.ternary())
                    if self.peek() == ",":
                        self.take()
                self.take(close)
                return vals[0] if raw in CONV and raw not in self.env else self.env[raw](*vals)
            else:
                break
        if raw not in self.env:
            raise LookupError(f"unbound source term {raw!r} in {self.text}")
        return self.env[raw]


def E(text, env, unsigned=False):
    p = Parser(text, env, unsigned)
    x = p.ternary()
    if p.i != len(p.t):
        raise SyntaxError("trailing tokens: " + text)
    return x


def table(pairs, x, default=-1):
    """Finite source dispatch table as a Z3 term."""
    r = z3.IntVal(default)
    for k, v in reversed(pairs):
        r = z3.If(x == k, z3.IntVal(v), r)
    return r
