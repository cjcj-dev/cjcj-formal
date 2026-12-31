"""Source-driven VC engine: parses real Cangjie / C++ function bodies and path-enumerates them into Z3.

No function semantics are restated here.  Unsupported syntax or an unresolved name raises, it is never
havocked.  Integers carry (bit-vector, signedness); unsuffixed literals adapt to the other operand.
"""
import os, re, sys
import z3
from pathlib import Path
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as sc
ROOTS = {"cjcj-runtime": os.environ.get("RT_ROOT", "/root/cj_build/wt_010_int_rt"),
         "cjcj": os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_int_cjcj"),
         "cjcj-llvm": os.environ.get("LLVM_ROOT", "/root/cj_build/wt_010_fix_w25_llvm")}
class Unsupported(Exception): pass
class Ret(Exception):
    def __init__(s, v): s.v = v
class Brk(Exception): pass
class I:
    __slots__ = ("z", "s")
    def __init__(s, z_, signed=False): s.z, s.s = z_, signed
TY = {}
for w in (8, 16, 32, 64): TY[f"UInt{w}"] = TY[f"uint{w}_t"] = (w, False); TY[f"Int{w}"] = TY[f"int{w}_t"] = (w, True)
TY.update({"UIntNative": (64, False), "IntNative": (64, True), "unsigned": (32, False), "int": (32, True)})
def bv(name, w=64, s=False): return I(z3.BitVec(name, w), s)
def val(v, w=64, s=False): return I(z3.BitVecVal(v, w), s)
def B(x):
    if isinstance(x, bool): return z3.BoolVal(x)
    if isinstance(x, z3.BoolRef): return x
    if isinstance(x, I): return x.z != 0
    if isinstance(x, int): return z3.BoolVal(x != 0)
    return z3.BoolVal(x is not None)
def cast(x, w, s=False):
    if isinstance(x, bool): x = int(x)
    if isinstance(x, z3.BoolRef): return I(z3.If(x, z3.BitVecVal(1, w), z3.BitVecVal(0, w)), s)
    if isinstance(x, int): return I(z3.BitVecVal(x, w), s)
    if not isinstance(x, I): raise Unsupported(f"cast of {type(x)}")
    n = x.z.size()
    return I(x.z if n == w else z3.Extract(w - 1, 0, x.z) if n > w else (z3.SignExt if x.s else z3.ZeroExt)(w - n, x.z), s)
def coerce(x, t):
    t = (t or "").strip()
    return cast(x, *TY[t]) if t in TY and isinstance(x, (int, I, z3.BoolRef)) else x
def pair(a, b):
    if isinstance(a, z3.BoolRef): a = cast(a, 32, True)
    if isinstance(b, z3.BoolRef): b = cast(b, 32, True)
    if isinstance(a, I) and not isinstance(b, I): return a, cast(b, a.z.size(), a.s)
    if isinstance(b, I) and not isinstance(a, I): return cast(a, b.z.size(), b.s), b
    if a.z.size() == b.z.size(): return a, b
    w = max(a.z.size(), b.z.size()); s = a.s if a.z.size() == w else b.s
    return cast(a, w, s), cast(b, w, s)
CMP = ("==", "!=", "<", "<=", ">", ">=")
def binop(op, a, b):
    if op == "+" and hasattr(a, "ptradd"): return a.ptradd(b)
    num = lambda v: isinstance(v, (int, I, z3.BoolRef))
    if op in ("==", "!="):
        if isinstance(a, z3.BoolRef) and isinstance(b, (bool, z3.BoolRef)): r = a == B(b)
        elif isinstance(b, z3.BoolRef) and isinstance(a, bool): r = B(a) == b
        elif isinstance(a, z3.ExprRef) or isinstance(b, z3.ExprRef): r = a == b
        elif not (num(a) and num(b)) or not (isinstance(a, I) or isinstance(b, I)): r = a == b
        else: a, b = pair(a, b); r = a.z == b.z
        return r if op == "==" else (not r if isinstance(r, bool) else z3.Not(r))
    if not num(a) or not num(b): raise Unsupported(f"{op} on {type(a)}/{type(b)}")
    if not isinstance(a, (I, z3.BoolRef)) and not isinstance(b, (I, z3.BoolRef)):
        return {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a // b, "%": lambda: a % b, "&": lambda: a & b, "|": lambda: a | b,
                "^": lambda: a ^ b, "<<": lambda: a << b, ">>": lambda: a >> b, "<": lambda: a < b, "<=": lambda: a <= b, ">": lambda: a > b, ">=": lambda: a >= b}[op]()
    if op in ("<<", ">>") and isinstance(a, I):
        b = cast(b, a.z.size(), a.s); s = a.s
    else: a, b = pair(a, b); s = a.s and b.s
    x, y = a.z, b.z
    if op == "/": return I(x / y if s else z3.UDiv(x, y), s)
    if op == "%": return I(z3.SRem(x, y) if s else z3.URem(x, y), s)
    if op == ">>": return I(x >> y if s else z3.LShR(x, y), s)
    if op in ("+", "-", "*", "&", "|", "^", "<<"): return I({"+": x.__add__, "-": x.__sub__, "*": x.__mul__, "&": x.__and__, "|": x.__or__, "^": x.__xor__, "<<": x.__lshift__}[op](y), s)
    if s: return {"<": x < y, "<=": x <= y, ">": x > y, ">=": x >= y}[op]
    return {"<": z3.ULT, "<=": z3.ULE, ">": z3.UGT, ">=": z3.UGE}[op](x, y)

TOK = re.compile(r'(?P<ws>\s+|//[^\n]*|/\*.*?\*/)|(?P<num>0[xX][0-9a-fA-F_]+(?:[ui]\d+)?|\d[\d_]*(?:[ui]\d+|[uUlL]+)?)|(?P<str>"(?:\\.|[^"\\])*")'
                 r"|(?P<id>[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*)|(?P<op>\?\?|<<|&&|\|\||==|!=|<=|>=|->|<-|=>|\+=|-=|\|=|&=|\^=|\.\.|[-+*/%&|^~!<>=?:;,.(){}\[\]@$])", re.S)
def lex(src):
    out, i, nl = [], 0, True
    while i < len(src):
        m = TOK.match(src, i)
        if not m: raise Unsupported(f"lex {src[i:i+20]!r}")
        k = m.lastgroup
        if k == "ws": nl = nl or "\n" in m.group()
        else: out.append((k, m.group(), nl, i)); nl = False
        i = m.end()
    return out + [("eof", "", True, len(src))]
PREC = {"??": 1, "||": 2, "&&": 3, "|": 4, "^": 5, "&": 6, "==": 7, "!=": 7, "<": 8, "<=": 8, ">": 8, ">=": 8, "<<": 9, ">>": 9, "+": 10, "-": 10, "*": 11, "/": 11, "%": 11}
CJPREC = dict(PREC, **{"&": 8, "^": 7, "|": 6, "==": 4, "!=": 4, "<": 5, "<=": 5, ">": 5, ">=": 5})
class Parser:
    def __init__(s, src, cj): s.src, s.t, s.i, s.cj, s.prec = src, lex(src), 0, cj, (CJPREC if cj else PREC)
    def pk(s, n=0): return s.t[min(s.i + n, len(s.t) - 1)][1]
    def nl(s, n=0): return s.t[min(s.i + n, len(s.t) - 1)][2]
    def kind(s, n=0): return s.t[min(s.i + n, len(s.t) - 1)][0]
    def nx(s): s.i += 1; return s.t[s.i - 1][1]
    def acc(s, v):
        if s.pk() == v and s.kind() != "str": s.i += 1; return True
        return False
    def ex(s, v):
        if not s.acc(v): raise Unsupported(f"expected {v!r}, got {s.pk()!r} near {s.src[s.t[s.i][3]:][:50]!r}")
    def balanced(s, j):
        d = 0
        while True:
            v = s.t[j][1]
            if v == "<": d += 1
            elif v == ">": d -= 1
            elif v == ">>": d -= 2
            elif s.t[j][0] not in ("id", "num") and v not in (",", "*", "&", "$"): return None
            j += 1
            if d <= 0: return j
    def type_(s, stop):
        out, d = [], 0
        while not (d == 0 and s.pk() in stop) and not (d == 0 and s.cj and out and s.nl()):
            v = s.nx(); d += (v in "<([") - (v in ">)]"); out.append(v)
        return "".join(out)
    def block(s):
        s.ex("{"); out = []
        while not s.acc("}"): out.append(s.stmt())
        return ("block", out)
    def body(s): return s.block() if s.pk() == "{" else ("block", [s.stmt()])
    def decl(s):
        j = s.i
        while s.t[j][1] in ("const", "static", "constexpr"): j += 1
        if s.t[j][0] != "id" or s.t[j][1] in ("return", "else", "break", "delete", "new"): return None
        ty = s.t[j][1]; j += 1
        if s.t[j][1] == "<":
            j = s.balanced(j)
            if j is None: return None
        while s.t[j][1] in ("*", "&", "const"): j += 1
        if s.t[j][0] != "id" or s.t[j + 1][1] not in ("=", ";", "(", ":"): return None
        name = s.t[j][1]; s.i = j + 1; return ty, name
    def ifcond(s):
        s.ex("(")
        if s.cj and s.acc("let"):
            s.ex("Some"); s.ex("("); n = s.nx(); s.ex(")"); s.ex("<-"); c = ("iflet", n, s.expr())
        else:
            d = None if s.cj else s.decl()
            if d: s.ex("="); c = ("ifdecl", d[1], s.expr())
            else: c = s.expr()
        s.ex(")"); return c
    def if_(s):
        c = s.ifcond(); a = s.body(); b = None
        if s.acc("else"): b = ("block", [s.stmt()]) if s.pk() == "if" else s.body()
        return ("if", c, a, b)
    def stmt(s):
        if s.acc(";"): return ("block", [])
        p = s.pk()
        if p == "{": return s.block()
        if s.acc("return"):
            if s.pk() in (";", "}") or (s.cj and s.nl()): s.acc(";"); return ("ret", None)
            e = s.expr(); s.acc(";"); return ("ret", e)
        if s.acc("break"): s.acc(";"); return ("brk",)
        if not s.cj and p == "using":
            while not s.acc(";"): s.i += 1
            return ("block", [])
        if not s.cj and s.acc("if"): return s.if_()
        if not s.cj and s.acc("for"):
            s.ex("("); d = s.decl(); s.ex(":"); e = s.expr(); s.ex(")"); return ("for", d[1], e, s.body())
        if s.cj and p in ("let", "var"):
            s.nx()
            if s.acc("("):
                ns = [s.nx()]
                while s.acc(","): ns.append(s.nx())
                s.ex(")"); s.ex("="); return ("lets", ns, s.expr())
            n = s.nx(); t = s.type_(("=",)) if s.acc(":") else None; s.ex("="); return ("let", n, t, s.expr())
        d = None if s.cj else s.decl()
        if d:
            ty, n = d
            if s.acc("="): e = s.expr()
            elif s.acc("("): e = ("call", ("id", ty), s.args(")"))
            else: e = ("k", None)
            s.ex(";"); return ("let", n, ty, e)
        e = s.expr()
        if s.pk() in ("=", "|=", "+=", "-=", "&=", "^="):
            op = s.nx(); r = s.expr(); s.acc(";"); return ("set", e, op[:-1], r)
        s.acc(";"); return ("ex", e)
    def args(s, end):
        out = []
        while not s.acc(end):
            if s.cj and s.kind() == "id" and s.pk(1) == ":": s.i += 2
            out.append(s.expr()); s.acc(",")
        return out
    def expr(s, p=0):
        l = s.unary()
        while True:
            op = s.pk()
            if s.kind() != "op": break
            if op == ">" and s.pk(1) == ">" and s.t[s.i + 1][3] == s.t[s.i][3] + 1: op = ">>"
            if op not in s.prec or s.prec[op] < p or (s.cj and s.nl()): break
            s.i += 2 if op == ">>" else 1
            r = ("retx", s.stmt()) if op == "??" and s.pk() == "return" else s.expr(s.prec[op] + 1)
            l = ("bin", op, l, r)
        if not s.cj and p == 0 and s.acc("?"): a = s.expr(); s.ex(":"); l = ("if", l, ("block", [("ex", a)]), ("block", [("ex", s.expr())]))
        return l
    def unary(s):
        if s.pk() in ("!", "-", "~") or (not s.cj and s.pk() in ("*", "&")): op = s.nx(); return ("un", op, s.unary())
        if s.cj and s.acc("unsafe"): e = ("blk", s.block())
        elif s.cj and s.acc("if"): return s.if_()
        elif s.acc("("):
            if s.acc(")"): e = ("k", None)
            else:
                e = s.expr(); xs = [e]
                while s.acc(","): xs.append(s.expr())
                s.ex(")"); e = xs[0] if len(xs) == 1 else ("list", xs)
        elif s.acc("{"): e = ("list", s.args("}"))
        elif s.kind() == "num":
            v = s.nx().replace("_", ""); m = re.fullmatch(r"(0[xX][0-9a-fA-F]+|\d+)(?:([ui])(\d+)|[uUlL]+)?", v)
            e = ("num", int(m[1], 0), int(m[3]) if m[3] else None, m[2] == "i")
        elif s.kind() == "str": e = ("k", s.nx()[1:-1])
        elif s.kind() == "id":
            n = s.nx()
            if n in ("true", "false"): e = ("k", n == "true")
            elif n == "nullptr": e = ("k", None)
            else:
                e = ("id", n)
                if s.pk() == "<":
                    j = s.balanced(s.i)
                    if j is not None and s.t[j][1] == "(":
                        targ = "".join(t[1] for t in s.t[s.i + 1:j - 1]); s.i = j + 1; e = ("tcall", n, targ, s.args(")"))
                    elif j is not None and s.t[j][1] == ":" and s.t[j + 1][1] == ":":
                        e = ("id", n + "::" + s.t[j + 2][1]); s.i = j + 3
        else: raise Unsupported(f"expr at {s.pk()!r} near {s.src[s.t[s.i][3]:][:50]!r}")
        while True:
            if s.pk() in (".", "->") : s.i += 1; e = ("dot", e, s.nx())
            elif s.pk() == "(" and not (s.cj and s.nl()): s.i += 1; e = ("call", e, s.args(")"))
            elif s.pk() == "[" and not (s.cj and s.nl()): s.i += 1; a = s.args("]"); e = ("idx", e, a[0])
            elif not s.cj and s.pk() == "{" and e[0] == "id": s.i += 1; e = ("call", e, s.args("}"))
            else: return e

FILES, CACHE = {}, {}
def rows(repo, file):
    if (repo, file) not in FILES:
        src = open(os.path.join(ROOTS[repo], file), encoding="utf-8").read()
        FILES[repo, file] = (src, sc.extract_symbols(src, native=not file.endswith(".cj")))
    return FILES[repo, file]
class Fn:
    def __init__(s, repo, file, row, text):
        s.repo, s.file, s.row, s.text, s.cj = repo, file, row, text, file.endswith(".cj")
        p = Parser(text, s.cj); short = row["name"].split("::")[-1].split(".")[-1]
        while not (p.pk().split("::")[-1] == short and p.pk(1) == "("): p.i += 1
        p.i += 2; s.params = []
        while not p.acc(")"):
            if s.cj: n = p.nx(); p.acc("!"); p.ex(":"); t = p.type_((",", ")")); s.params.append((n, t))
            else:
                toks, d = [], 0
                while not (d == 0 and p.pk() in (",", ")")): v = p.nx(); d += (v in "<({") - (v in ">)}"); toks.append(v)
                if "=" in toks: toks = toks[:toks.index("=")]
                s.params.append((toks[-1], toks[-2] if len(toks) > 1 else ""))
            p.acc(",")
        s.p, s.at, s._b = p, p.i, None
    @property
    def body(s):
        if s._b is None:
            s.p.i = s.at
            while s.p.pk() != "{": s.p.i += 1
            s._b = s.p.block()
        return s._b
class Source:
    """Function/constant lookup over a file list, with an optional textual mutation (key, old, new)."""
    def __init__(s, repo, files, mut=None):
        s.repo, s.files, s.mut, s.fns, s.cs, s.hit = repo, files, mut, {}, {}, False
        s.used = []
    def swap(s, key, text):
        if s.mut and s.mut[0] == key:
            if s.mut[1] not in text: raise Unsupported(f"mutation anchor {s.mut[1]!r} missing in {key}")
            s.hit = True; return text.replace(s.mut[1], s.mut[2], 1)
        return text
    def fn(s, q, line=0):
        if q not in s.fns:
            s.fns[q] = None
            for f in s.files:
                src, rs = rows(s.repo, f)
                hit = [r for r in rs if r["has_body"] and (r["qualified"] == q or r["qualified"].endswith("::" + q))]
                if hit:
                    r = hit[0]; lines = src.split("\n")[r["line"] - 1:r["end_line"]]
                    t = s.swap(q, "\n".join(lines)); ck = (f, q, t)
                    if ck not in CACHE: CACHE[ck] = Fn(s.repo, f, r, t)
                    s.fns[q] = CACHE[ck]; break
        if s.fns[q] and s.fns[q] not in s.used: s.used.append(s.fns[q])
        return s.fns[q]
    def const(s, n):
        if n not in s.cs:
            s.cs[n] = None
            for f in s.files:
                m = re.search(rf"^[^\n/]*\b(?:const|constexpr|static let)\b(?P<t>[^=\n]*?)\b{re.escape(n)}(?:\s*:\s*(?P<ty>\w+))?\s*=\s*(?P<e>[^\n;]+)", rows(s.repo, f)[0], re.M)
                if m: s.cs[n] = (m["ty"] or (m["t"].split() or [""])[-1], Parser(s.swap(n, m["e"]), f.endswith(".cj")).expr()); break
        return s.cs[n]

class Obj:
    def __init__(s, cls, **f): s.cls = cls; s.__dict__.update(f)
class Run:
    """One symbolic path.  Decisions are replayed by paths()."""
    def __init__(s, srcs, trail): s.srcs, s.trail, s.pos, s.pc, s.host, s.depth = srcs, trail, 0, [], {}, 0
    def assume(s, c): s.pc.append(B(c))
    def branch(s, c):
        if not isinstance(c, (z3.BoolRef, I)): return bool(c) if isinstance(c, (bool, int)) else c is not None
        c = z3.simplify(B(c))
        if z3.is_true(c): return True
        if z3.is_false(c): return False
        if s.pos == len(s.trail): s.trail.append(True)
        d = s.trail[s.pos]; s.pos += 1; s.pc.append(c if d else z3.Not(c)); return d
    def fn(s, q):
        for x in s.srcs:
            f = x.fn(q)
            if f: return f
    def call(s, q, *a, self=None, **env):
        f = s.fn(q)
        if not f: raise Unsupported(f"no function {q}")
        return s.invoke(f, a, self, env)
    def invoke(s, f, a, self=None, env=()):
        e = {n: coerce(v, t) for (n, t), v in zip(f.params, a)}; e.update(env); s.depth += 1
        if s.depth > 40: raise Unsupported("recursion")
        cls = f.row["qualified"].rsplit(".", 1)[0] if f.cj and "." in f.row["qualified"] else None
        try: r = s.ev(f.body, [e], self, f, cls)
        except Ret as x: r = x.v
        s.depth -= 1
        m = re.search(r"\)\s*:\s*(\w+)\s*\{", f.text) if f.cj else re.match(r"\s*(?:static\s+)?(\w+)\s", f.text)
        return coerce(r, m[1]) if m else r
    def text(s, q, rx, **env):
        """Evaluate the real sub-expression that starts right after regex rx inside function q."""
        f = s.fn(q); m = re.search(rx, f.text)
        if not m: raise Unsupported(f"no {rx!r} in {q}")
        return s.ev(Parser(f.text[m.end():].split(";")[0] if not f.cj else f.text[m.end():], f.cj).expr(), [dict(env)], None, f, None)
    def const(s, n):
        for x in s.srcs:
            c = x.const(n.split("::")[-1])
            if c: return coerce(s.ev(c[1], [{}], None, None, None), c[0])
        raise Unsupported(f"unresolved name {n}")
    def name(s, n, env, self, cls):
        for e in reversed(env):
            if n in e: return e[n]
        if n == "this": return self
        if self is not None and hasattr(self, n): return getattr(self, n)
        if n in s.host: return s.host[n]
        if n in TY: return lambda x: cast(x, *TY[n])
        m = re.fullmatch(r"(?:CmpInst|ICmpInst)::ICMP_(\w+)", n)
        if m: return m[1]
        for q in ([cls + "." + n] if cls else []) + [n]:
            f = s.fn(q)
            if f: return lambda *a, f=f: s.invoke(f, a, self if cls else None)
        return s.const(n)
    def member(s, o, n):
        if isinstance(o, Obj) and not hasattr(o, n):
            f = s.fn(o.cls + "." + n) or s.fn(o.cls + "::" + n)
            if not f: raise Unsupported(f"no {o.cls}.{n}")
            return lambda *a: s.invoke(f, a, o)
        if o is None: raise Unsupported(f"null deref .{n}")
        return getattr(o, n)
    def ev(s, e, env, self, f, cls):
        go = lambda x, en=env: s.ev(x, en, self, f, cls); k = e[0]
        if k == "k": return e[1]
        if k == "num": return e[1] if e[2] is None else val(e[1], e[2], e[3])
        if k == "id": return s.name(e[1], env, self, cls)
        if k == "blk": return go(e[1])
        if k == "retx": return go(e[1])
        if k == "block":
            en, r = env + [{}], None
            for x in e[1]: r = s.ev(x, en, self, f, cls)
            return r
        if k == "ex": return go(e[1])
        if k == "ret": raise Ret(None if e[1] is None else go(e[1]))
        if k == "brk": raise Brk()
        if k == "list": return [go(x) for x in e[1]]
        if k == "let": env[-1][e[1]] = coerce(go(e[3]), e[2]); return None
        if k == "lets": env[-1].update(zip(e[1], go(e[2]))); return None
        if k == "for":
            for x in go(e[2]):
                try: go(e[3], env + [{e[1]: x}])
                except Brk: break
            return None
        if k == "if":
            c, en = e[1], env
            if c[0] in ("iflet", "ifdecl"): v = go(c[2]); en = env + [{c[1]: v}]; t = s.branch(v)
            else: t = s.branch(go(c))
            return go(e[2], en) if t else go(e[3]) if e[3] else None
        if k == "set":
            r = go(e[3]); r = binop(e[2], go(e[1]), r) if e[2] else r
            if e[1][0] == "dot": setattr(go(e[1][1]), e[1][2], r); return None
            if e[1][0] == "idx": go(e[1][1])[go(e[1][2])] = r; return None
            n = e[1][1]
            for en in reversed(env):
                if n in en:
                    old = en[n]; en[n] = cast(r, old.z.size(), old.s) if isinstance(old, I) and isinstance(r, (int, I)) else r; return None
            if self is None or not hasattr(self, n): raise Unsupported(f"assign {n}")
            setattr(self, n, r); return None
        if k == "un":
            v = go(e[2])
            if e[1] in ("*", "&"): return v
            if e[1] == "!" and not isinstance(v, I) and not (type(v) is int): return z3.Not(v) if isinstance(v, z3.BoolRef) else not (v if isinstance(v, bool) else v is not None)
            if e[1] == "!" and not (f and f.cj): return z3.Not(B(v))
            if isinstance(v, I): return I(-v.z if e[1] == "-" else ~v.z, v.s)
            return -v if e[1] == "-" else ~v
        if k == "bin":
            if e[1] in ("&&", "||", "??"):
                a = go(e[2])
                if e[1] == "??": return go(e[3]) if a is None else a
                if not isinstance(a, (z3.BoolRef, I)):
                    a = bool(a) if isinstance(a, (bool, int)) else a is not None
                    return a if a == (e[1] == "||") else go(e[3])
                return (z3.And if e[1] == "&&" else z3.Or)(B(a), B(go(e[3])))
            return binop(e[1], go(e[2]), go(e[3]))
        if k == "dot": return s.member(go(e[1]), e[2])
        if k == "idx": return go(e[1])[go(e[2])]
        if k == "tcall":
            h = s.host.get(e[1])
            if e[1] == "static_cast": return cast(go(e[3][0]), *TY[e[2]])
            if h is None: raise Unsupported(f"template {e[1]}")
            return h(e[2], *[go(x) for x in e[3]])
        if k == "call": return go(e[1])(*[go(x) for x in e[2]])
        raise Unsupported(k)
def paths(srcs, thm, limit=4000):
    trail, out = [], []
    while True:
        r = Run(srcs, trail); prop = thm(r); out.append((r.pc, prop))
        del trail[r.pos:]
        while trail and not trail[-1]: trail.pop()
        if not trail: return out
        trail[-1] = False
        if len(out) > limit: raise Unsupported("path limit")
def refute(srcs, thm):
    ps = paths(srcs, thm); vc = z3.Or([z3.And(*pc, z3.Not(B(p))) for pc, p in ps])
    if getattr(thm, "som", False): vc = z3.simplify(vc, som=True)  # sum-of-monomials cancels the loop re-parameterisation
    for seed in (0, 7, 23):  # another seed is tried only on `unknown`; a final `unknown` is a failure
        sol = z3.Solver(); sol.set("timeout", 30000); sol.set("random_seed", seed); sol.add(vc); st = sol.check()
        if st != z3.unknown: break
    return str(st), len(ps), sol
