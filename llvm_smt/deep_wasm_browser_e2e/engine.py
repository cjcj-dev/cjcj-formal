"""Source extraction, a small expression evaluator, and paired Z3 queries.

build(text) parses production text into a violation formula. The fixed query uses the
unmodified text; the negative control re-runs the same build on textually mutated source.
"""
import sys
sys.dont_write_bytecode = True
import os, re, json
from functools import lru_cache
from pathlib import Path
from z3 import *
HERE = Path(__file__).resolve().parent
NAME = HERE.name
ROOTS = {"cjcj-runtime": Path(os.environ.get("RT_ROOT", "/root/cj_build/wt_010_int_rt")),
         "cjcj": Path(os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_int_cjcj")),
         "cangjie-runtime": Path(os.environ.get("STDLIB_ROOT", "/root/cj_build/wt_010_int_stdlib"))}
FORMAL = HERE.parents[1]
sys.path[:0] = [str(FORMAL / "engines/symbol_coverage_engine"), str(FORMAL / "scripts")]
import symbol_coverage as sc
RT, CJ, ST = "cjcj-runtime", "cjcj", "cangjie-runtime"
anchors, witnesses, failures = [], {}, []
counts = {"fixed": 0, "neg": 0}

def need(ok, why):
    if not ok: raise ValueError(why)

@lru_cache(None)
def raw(repo, file): return (ROOTS[repo] / file).read_text(encoding="utf-8-sig")
@lru_cache(None)
def syms(repo, file): return sc.extract_symbols(raw(repo, file), native=not file.endswith(".cj"))
def clean(s):
    return "\n".join(l.strip() for l in re.sub(r"(?m)(^|\s)//.*$", "", s).split("\n") if l.strip())
def text(repo, file): return clean(raw(repo, file))

class Sym:
    def __init__(s, repo, file, name, line=None):
        rows = [r for r in syms(repo, file) if r["has_body"] and (r["qualified"] == name or r["qualified"].endswith("." + name))]
        why = "by name"
        if line: rows = [r for r in rows if r["line"] == line]
        need(len(rows) == 1, (file, name, why, [r["line"] for r in rows]))
        r = rows[0]
        ls = raw(repo, file).split("\n")
        s.t = clean("\n".join(ls[r["line"] - 1:r["end_line"]]))
        s.a = dict(repo=repo, file=file, line=r["line"], symbol=r["qualified"], pattern=ls[r["line"] - 1].strip()[:80])

def rt(f, n, line=None): return Sym(RT, "packages/rt_wasm/" + f + ".cj", n, line)
def cj(f, n, line=None): return Sym(CJ, "packages/" + f + ".cj", n, line)
def js(n, line=None): return Sym(CJ, "sdk/browser-wasm/js/cjc-browser-sdk.mjs", n, line)

# ---------- text extraction ----------
def bal(t, i, o="(", c=")"):
    d = 0
    for k in range(i, len(t)):
        d += (t[k] == o) - (t[k] == c)
        if d == 0: return k
    raise ValueError("unbalanced " + t[i:i + 60])
def rhs(t, name, n=0):
    ms = list(re.finditer(r"(?:let|var|const) " + name + r"(?:: \w+)? = ", t))
    need(len(ms) > n, "no binding " + name)
    return upto(t, ms[n].end())
def upto(t, i):
    d, k = 0, i
    while k < len(t) and not (t[k] == "\n" and d == 0):
        d += (t[k] in "({[") - (t[k] in ")}]")
        if d < 0: break
        k += 1
    return t[i:k].strip().rstrip(";")
def conds(t):
    return [t[m.end() - 1:bal(t, m.end() - 1) + 1] for m in re.finditer(r"\b(?:if|while) \(", t)]
def cond(t, mark, n=0):
    c = [x for x in conds(t) if mark in x]
    need(len(c) > n, "no condition with " + mark)
    return c[n]
def after(t, rx, n=0):
    ms = list(re.finditer(rx, t)); need(len(ms) > n, "missing " + rx)
    return upto(t, ms[n].end())
def split(s):
    out, d, b = [], 0, ""
    for ch in s:
        d += (ch in "({[") - (ch in ")}]")
        if ch == "," and d == 0: out.append(b.strip()); b = ""
        else: b += ch
    return out + [b.strip()] if b.strip() or out else []
def args(t, fn, n=0):
    ms = list(re.finditer(r"(?<![\w.])" + re.escape(fn) + r"\(", t)); need(len(ms) > n, "no call " + fn)
    i = ms[n].end() - 1
    return split(t[i + 1:bal(t, i)])
def guards(t, needle, n=0):
    """Conditions of the if/else blocks lexically enclosing the n-th needle."""
    pos = -1
    for _ in range(n + 1):
        pos = t.find(needle, pos + 1); need(pos >= 0, "missing " + needle)
    out = []
    for m in re.finditer(r"\bif \(", t):
        e = bal(t, m.end() - 1); c = t[m.end() - 1:e + 1]
        b = t.find("{", e)
        if b < 0 or t[e + 1:b].strip(): continue
        z = bal(t, b, "{", "}")
        if b < pos < z: out.append((c, True)); continue
        # an else / else-if chain hanging off this if
        k = z + 1
        r = re.match(r"\s*else\s*", t[k:])
        if r:
            k += r.end()
            if t.startswith("if (", k):
                k2 = bal(t, k + 3); b2 = t.find("{", k2); z2 = bal(t, b2, "{", "}")
                if k < pos and (b2 < pos < z2): out.append((c, False))
            elif t[k] == "{" and k < pos < bal(t, k, "{", "}"): out.append((c, False))
    return out

# ---------- evaluator: Cangjie/JS subset with C precedence ----------
TOK = re.compile(r"\s*(0x[0-9A-Fa-f]+(?:[ui]\d+|n)?|\d+(?:[ui]\d+|n)?|b'(?:\\.|[^'])'|\"[^\"]*\"|[A-Za-z_#]\w*(?:\??\.#?\w+)*|\|\||&&|<<|>>>|>>|[<>=!]=|[-+*/%&|^!~<>(){}?:,])")
PREC = [["||"], ["&&"], ["|"], ["^"], ["&"], ["==", "!="], ["<", "<=", ">", ">="], ["<<", ">>", ">>>"], ["+", "-"], ["*", "/", "%"]]
class V:
    def __init__(s, b, signed=False): s.b, s.s = b, signed
def U32(n): return V(BitVec(n, 32))
def I32(n): return V(BitVec(n, 32), True)
def U64(n): return V(BitVec(n, 64))
def I64(n): return V(BitVec(n, 64), True)
CASTS = {"UInt8": (8, 0), "UInt16": (16, 0), "UInt32": (32, 0), "UInt64": (64, 0), "Int8": (8, 1), "Int32": (32, 1), "Int64": (64, 1), "UIntNative": (32, 0), "IntNative": (32, 1)}
def cast(v, w, sg):
    if isinstance(v, int): return V(BitVecVal(v, w), bool(sg))
    if isinstance(v, ArithRef): return v
    k = v.b.size()
    b = v.b if k == w else Extract(w - 1, 0, v.b) if k > w else (SignExt if v.s else ZeroExt)(w - k, v.b)
    return V(b, bool(sg))
class P:
    def __init__(s, src, env):
        src = src.replace("===", "==").replace("!==", "!=")
        s.k, i = [], 0
        src = src.strip()
        while i < len(src):
            m = TOK.match(src, i); need(m, "token " + src[i:i + 40]); s.k.append(m[1]); i = m.end()
            while i < len(src) and src[i].isspace(): i += 1
        s.i, s.env = 0, env
    def pk(s): return s.k[s.i] if s.i < len(s.k) else None
    def eat(s, x=None):
        t = s.pk(); need(x is None or t == x, f"expected {x} got {t} in {s.k}"); s.i += 1; return t
    def ex(s, p=0):
        if p == len(PREC): return s.un()
        a = s.ex(p + 1)
        while s.pk() in PREC[p]:
            o = s.eat(); a = binop(o, a, s.ex(p + 1))
        if p == 0 and s.pk() == "?":
            s.eat(); x = s.ex(); s.eat(":"); y = s.ex(); a = ite(a, x, y)
        return a
    def un(s):
        t = s.eat()
        if t == "(": r = s.ex(); s.eat(")"); return r
        if t in ("!", "~"):
            v = s.un()
            return V(~v.b, v.s) if isinstance(v, V) else Not(v)
        if t == "-":
            v = s.un(); return -v if isinstance(v, (int, ArithRef)) else V(-v.b, v.s)
        if t == "unsafe": s.eat("{"); r = s.ex(); s.eat("}"); return r
        if t == "if":
            s.eat("("); c = s.ex(); s.eat(")"); s.eat("{"); a = s.ex(); s.eat("}"); s.eat("else")
            if s.pk() == "if": return ite(c, a, s.un())
            s.eat("{"); b = s.ex(); s.eat("}"); return ite(c, a, b)
        if t.startswith("b'"): return V(BitVecVal(ord({"\\n": "\n", "\\r": "\r", "\\t": "\t", "\\\\": "\\", "\\'": "'"}.get(t[2:-1], t[2:-1])), 8))
        if t[0].isdigit():
            m = re.fullmatch(r"(0x[0-9A-Fa-f]+?|\d+)([ui]\d+|n)?", t)
            if t.startswith("0x"): m = re.fullmatch(r"(0x[0-9A-Fa-f]+)([ui]\d+|n)?", t)
            n = int(m[1], 0)
            return V(BitVecVal(n, int(m[2][1:])), m[2][0] == "i") if m[2] and m[2] != "n" and not s.env.get("$int") else n
        if t in ("true", "false"): return BoolVal(t == "true")
        if s.pk() == "(":
            s.eat(); a = []
            while s.pk() != ")":
                a.append(s.ex())
                if s.pk() == ",": s.eat()
            s.eat(")")
            if t in s.env: return s.env[t](*a)
            need(t in CASTS, "unknown call " + t)
            return cast(a[0], *CASTS[t])
        if t in s.env: return s.env[t]
        if t in CONST: return CONST[t]
        raise ValueError("unbound " + t)
def ite(c, a, b):
    if isinstance(a, int) and isinstance(b, int): a = V(BitVecVal(a, 64), True)
    if isinstance(a, V) or isinstance(b, V): a, b = pair(a, b); return V(If(c, a.b, b.b), a.s)
    return If(c, a, b)
def pair(a, b):
    if isinstance(a, int): a = V(BitVecVal(a, b.b.size()), b.s)
    if isinstance(b, int): b = V(BitVecVal(b, a.b.size()), a.s)
    if a.b.size() != b.b.size():  # only shift counts may differ in Cangjie
        b = cast(b, a.b.size(), a.s)
    return a, b
def binop(o, a, b):
    if o == "&&": return And(a, b)
    if o == "||": return Or(a, b)
    if isinstance(a, int) and isinstance(b, int):
        return {"+": a + b, "-": a - b, "*": a * b, "/": a // b if b else 0, "%": a % b if b else 0, "<<": a << b if 0 <= b < 99 else 0, ">>": a >> b if b >= 0 else 0, "&": a & b, "|": a | b, "^": a ^ b, "==": a == b, "!=": a != b, "<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, ">>>": a >> b if b >= 0 else 0}[o]
    if not (isinstance(a, V) or isinstance(b, V)):
        return {"==": lambda: a == b, "!=": lambda: a != b, "+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a / b, "%": lambda: a % b, "<": lambda: a < b, "<=": lambda: a <= b, ">": lambda: a > b, ">=": lambda: a >= b}[o]()
    a, b = pair(a, b); x, y, s = a.b, b.b, a.s
    if o == "==": return x == y
    if o == "!=": return x != y
    if o in ("<", "<=", ">", ">="):
        if s: return {"<": x < y, "<=": x <= y, ">": x > y, ">=": x >= y}[o]
        return {"<": ULT(x, y), "<=": ULE(x, y), ">": UGT(x, y), ">=": UGE(x, y)}[o]
    if o == "/": return V(x / y if s else UDiv(x, y), s)
    if o == "%": return V(SRem(x, y) if s else URem(x, y), s)
    if o == ">>": return V(x >> y if s else LShR(x, y), s)
    if o == ">>>": return V(LShR(x, y), False)
    return V({"+": x + y, "-": x - y, "*": x * y, "<<": x << y, "&": x & y, "|": x | y, "^": x ^ y}[o], s)
CONST = {}
def ev(src, env=None):
    p = P(src, env or {}); r = p.ex(); need(p.i == len(p.k), f"trailing {p.k[p.i:]} in {src[:80]}"); return r
def bv(x, w=32): return x.b if isinstance(x, V) else BitVecVal(x, w)
def load_consts(repo, file, t=None):
    out = dict()
    rows = re.findall(r"(?m)^(?:public |internal |private )?(?:const|let) (\w+): (?:U?Int\d+) = ([^\n]+)$", t or text(repo, file))
    for _ in range(3):
        for n, e in rows:
            if n not in out:
                try: out[n] = ev(re.sub(r"\s//.*", "", e), {**CONST, **out})
                except ValueError: pass
    return out
def look(i, xs, d=-1):
    r = IntVal(d)
    for k, v in reversed(list(enumerate(xs))): r = If(i == k, v, r)
    return r

# ---------- paired queries ----------
def verify(a):
    (ref, lines), = sc.references(a)
    rows, why = sc.resolve(syms(a["repo"], a["file"]), ref, lines)
    need(why == "matched" and len(rows) == 1 and rows[0]["line"] == a["line"] and rows[0]["has_body"], (why, a))
    need(a["pattern"] in raw(a["repo"], a["file"]).split("\n")[a["line"] - 1], a)
def prove(sym, key, claim, build, mut, dom=(), src=None, nth=0):
    """UNSAT on the extracted source, SAT once `mut` rewrites that source."""
    try:
        need(key not in witnesses and re.fullmatch(r"[a-z0-9_]+", key), "bad key")
        src = sym.t if src is None else src
        old, new = mut; pos = -1
        for _ in range(nth + 1):
            pos = src.find(old, pos + 1); need(pos >= 0, "mutation site missing: " + old)
        bad = src[:pos] + new + src[pos + len(old):]
        verify({"model": key, **sym.a})
        lines = []
        for lab, s_, want in (("fixed", src, unsat), ("neg", bad, sat)):
            s = Solver(); s.set("timeout", 5000); s.add(*dom); s.add(build(s_))
            r = s.check()
            need(r == want, f"{lab}: {r} {s.model() if r == sat else s.reason_unknown() if r == unknown else ''}"[:400])
            lines.append(f"[PASS] {key}/{lab}: z3 {str(r).upper()} ({claim if lab == 'fixed' else 'mutant: ' + (old + ' -> ' + new).replace(chr(10), ' ; ')})")
            if r == sat: witnesses[key] = re.sub(r"\s+", " ", str(s.model()))[:300]
        for l in lines: print(l)
        counts["fixed"] += 1; counts["neg"] += 1
        anchors.append({"model": key, **sym.a})
    except Exception as e:
        failures.append(key); print(f"[FAIL] {key}: {type(e).__name__}: {str(e)[:420]}")
