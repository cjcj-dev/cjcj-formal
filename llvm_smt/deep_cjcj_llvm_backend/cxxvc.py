"""Tiny C++ subset front end + path-enumerating symbolic executor over Z3 bitvectors.

Function bodies are sliced from the real cjcj-llvm sources (extract_symbols spans),
never re-typed.  C integer promotion / usual arithmetic conversions are modelled.
Sub-expressions the subset does not interpret (LLVM API calls, member reads) become
free 64-bit atoms keyed by their canonical source text, so equal text = equal atom.
"""
import os, re, sys
from paired_smt import check_z3
sys.dont_write_bytecode = True
FORMAL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(FORMAL, "engines/symbol_coverage_engine"))
import symbol_coverage as symcov
import z3

ROOT = os.environ.get("LLVM_ROOT", os.path.join(FORMAL, "cjcj-llvm"))
S32, U32, S64, U64 = (True, 32), (False, 32), (True, 64), (False, 64)
TY = {"int": S32, "int32_t": S32, "unsigned": U32, "uint32_t": U32, "int64_t": S64, "uint64_t": U64,
      "size_t": U64, "uint8_t": (False, 8), "int8_t": (True, 8), "char": (True, 8), "uint16_t": (False, 16),
      "int16_t": (True, 16), "bool": "bool", "auto": "auto",
      "s32": S32, "u32": U32, "s64": S64, "u64": U64, "s8": (True, 8), "u8": (False, 8)}
MACRO = {"INT8_MIN": (-128, S32), "INT8_MAX": (127, S32), "INT16_MIN": (-32768, S32), "INT16_MAX": (32767, S32),
         "UINT8_MAX": (255, S32), "UINT16_MAX": (65535, S32), "UINT32_MAX": (2**32-1, U32),
         "UINT64_MAX": (2**64-1, U64), "INT32_MAX": (2**31-1, S32),
         "std::numeric_limits<uint32_t>::max": (2**32-1, U32)}
TOK = re.compile(r'''\s*(?:(?P<num>0[xX][0-9a-fA-F]+[uUlL]*|\d+[uUlL]*)|(?P<str>"(?:\\.|[^"\\])*")|(?P<chr>'(?:\\.|[^'\\])')
 |(?P<id>[A-Za-z_]\w*(?:<[^<>()&|;=]*>(?=\(|::))?(?:::[A-Za-z_]\w*(?:<[^<>()&|;=]*>(?=\())?)*)
 |(?P<op><<=|>>=|\|\||&&|<<|>>|<=|>=|==|!=|\+=|-=|\*=|/=|%=|\|=|&=|\^=|\+\+|--|->|[-+*/%&|^~!<>=?:;,.(){}\[\]]))''', re.X)
PREC = {"||": 1, "&&": 2, "|": 3, "^": 4, "&": 5, "==": 6, "!=": 6, "<": 7, ">": 7, "<=": 7, ">=": 7,
        "<<": 8, ">>": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10}
ASG = {"=", "+=", "-=", "*=", "/=", "%=", "|=", "&=", "^=", "<<=", ">>="}

class Bad(Exception): pass

def strip(t):
    t = re.sub(r"/\*.*?\*/", " ", t, flags=re.S)
    t = re.sub(r"(?m)//.*$", "", t)
    t = re.sub(r"(?m)^\s*#.*$", "", t)
    return re.sub(r"\s+", " ", t).strip()

def lex(t):
    out, i, t = [], 0, t.rstrip()
    while i < len(t):
        m = TOK.match(t, i)
        if not m: raise Bad("lex: " + t[i:i+40])
        out.append((m.lastgroup, m.group(m.lastgroup))); i = m.end()
    return out

def canon(t): return " ".join(v for _, v in lex(t))

class P:
    def __init__(s, text): s.t = lex(text) + [("eof", "")]; s.i = 0
    def pk(s, k=0): return s.t[min(s.i+k, len(s.t)-1)][1]
    def nx(s): v = s.t[s.i]; s.i += 1; return v
    def ex(s, v):
        if s.nx()[1] != v: raise Bad(f"expected {v} near {' '.join(x for _, x in s.t[max(0,s.i-6):s.i+6])}")
    def tx(s, a): return " ".join(v for _, v in s.t[a:s.i])
    def expr(s): return s.assign()
    def assign(s):
        a = s.i; l = s.tern()
        if s.pk() in ASG:
            op = s.nx()[1]; r = s.assign(); return ("asg", s.tx(a), op, l, r)
        return l
    def tern(s):
        a = s.i; c = s.bin(1)
        if s.pk() == "?":
            s.nx(); x = s.assign(); s.ex(":"); y = s.assign(); return ("tern", s.tx(a), c, x, y)
        return c
    def bin(s, p):
        a = s.i; l = s.un()
        while s.t[s.i][0] == "op" and PREC.get(s.pk(), 0) >= p:
            op = s.nx()[1]; r = s.bin(PREC[op]+1); l = ("bin", s.tx(a), op, l, r)
        return l
    def un(s):
        a = s.i
        if s.t[s.i][0] == "op" and s.pk() in ("!", "-", "~", "*", "&", "++", "--", "+"):
            op = s.nx()[1]; e = s.un(); return ("un", s.tx(a), op, e)
        if s.pk() == "(" and s.pk(1) in TY and s.pk(1) != "auto" and s.pk(2) == ")":
            s.nx(); t = s.nx()[1]; s.nx(); e = s.un(); return ("cast", s.tx(a), t, e)
        return s.post()
    def args(s):
        r = []
        while s.pk() != ")":
            r.append(s.expr())
            if s.pk() == ",": s.nx()
        s.nx(); return r
    def bal(s, o, c):
        d = 0
        while True:
            v = s.nx()[1]
            if v == "": raise Bad("unbalanced")
            d += (v == o) - (v == c)
            if not d: return
    def post(s):
        a = s.i; k, v = s.nx()
        if k in ("num", "str", "chr"): e = (k, v)
        elif k == "id": e = ("id", v)
        elif v == "(": e = s.expr(); s.ex(")"); e = ("par", s.tx(a), e)
        elif v == "[":
            s.i -= 1; s.bal("[", "]")
            if s.pk() == "(": s.bal("(", ")")
            s.bal("{", "}"); return ("opq", s.tx(a))
        elif v == "{": s.i -= 1; s.bal("{", "}"); return ("opq", s.tx(a))
        else: raise Bad(f"primary {v!r}")
        while True:
            v = s.pk()
            if v == "(": s.nx(); r = s.args(); e = ("call", s.tx(a), e, r)
            elif v in (".", "->"): s.nx(); n = s.nx()[1]; e = ("mem", s.tx(a), e, n)
            elif v == "[": s.nx(); x = s.expr(); s.ex("]"); e = ("idx", s.tx(a), e, x)
            elif v in ("++", "--"): s.nx(); e = ("pinc", s.tx(a), v, e)
            else: return e
    # statements
    def stmts(s):
        r = []
        while s.pk() not in ("}", ""): r.append(s.stmt())
        return r
    def decl(s):
        j = s.i
        while s.pk() in ("const", "static", "constexpr"): s.nx()
        if s.t[s.i][0] == "id" and s.pk() in TY:
            t = s.nx()[1]
            if t == "unsigned" and s.pk() == "int": s.nx()
            ds = []
            while True:
                if s.pk() in ("*", "&"): s.nx()
                n = s.nx()[1]; e = None
                if s.pk() == "=": s.nx(); e = s.assign()
                ds.append((n, e))
                if s.pk() == ",": s.nx(); continue
                return ("decl", t, ds)
        if s.t[s.i][0] == "id" and (s.pk(1) in ("&", "*") and s.t[s.i+2][0] == "id" and s.pk(3) == "="):
            while s.pk() != ";": s.nx()
            return ("nop",)
        s.i = j; return None
    def stmt(s):
        v = s.pk()
        if v == "{": s.nx(); b = s.stmts(); s.ex("}"); return ("blk", b)
        if v == ";": s.nx(); return ("nop",)
        if v == "if":
            s.nx(); s.ex("("); c = s.expr(); s.ex(")"); a = s.stmt(); b = None
            if s.pk() == "else": s.nx(); b = s.stmt()
            return ("if", c, a, b)
        if v == "while": s.nx(); s.ex("("); c = s.expr(); s.ex(")"); return ("loop", None, c, None, s.stmt(), False)
        if v == "do":
            s.nx(); b = s.stmt(); s.ex("while"); s.ex("("); c = s.expr(); s.ex(")"); s.ex(";")
            return ("loop", None, c, None, b, True)
        if v == "for":
            s.nx(); s.ex("("); d = s.decl(); s.ex(";"); c = s.expr(); s.ex(";"); u = s.expr(); s.ex(")")
            return ("loop", d, c, u, s.stmt(), False)
        if v == "switch":
            s.nx(); s.ex("("); c = s.expr(); s.ex(")"); s.ex("{"); cs = []
            while s.pk() != "}":
                if s.nx()[1] == "case": k = s.expr()
                else: k = None
                s.ex(":"); cs.append((k, s.stmt()))
            s.nx(); return ("switch", c, cs)
        if v in ("break", "continue"): s.nx(); s.ex(";"); return (v,)
        if v == "return":
            s.nx(); e = None if s.pk() == ";" else s.expr(); s.ex(";"); return ("ret", e)
        d = s.decl()
        if d: s.ex(";"); return d
        e = s.expr(); s.ex(";"); return ("ex", e)

_files, _ids = {}, {}
def source(f):
    if f not in _files:
        t = open(os.path.join(ROOT, f), encoding="utf-8-sig").read()
        _files[f] = (t.split("\n"), symcov.extract_symbols(t, native=True), strip(t))
    return _files[f]
def symbol(f, name, line=None):
    rows = [r for r in source(f)[1] if r["has_body"] and (r["qualified"] == name or r["qualified"].endswith("." + name))
            and (line is None or r["line"] == line)]
    if len(rows) != 1: raise Bad(f"symbol {name}: {[(r['qualified'], r['line']) for r in rows]}")
    return rows[0]
def enumid(t): return _ids.setdefault(t, 0x5000 + len(_ids))

def bv(v, t): return (z3.BitVecVal(v, t[1]), t)
def conv(v, t):
    e, f = v
    if t == "bool": return (tobool(v), "bool")
    if f == "bool": return (z3.If(e, z3.BitVecVal(1, t[1]), z3.BitVecVal(0, t[1])), t)
    if t[1] < f[1]: e = z3.Extract(t[1]-1, 0, e)
    elif t[1] > f[1]: e = (z3.SignExt if f[0] else z3.ZeroExt)(t[1]-f[1], e)
    return (e, t)
def tobool(v): return v[0] if v[1] == "bool" else v[0] != 0
def prom(v): return conv(v, S32) if v[1] == "bool" or v[1][1] < 32 else v
def usual(a, b):
    a, b = prom(a), prom(b); (s1, w1), (s2, w2) = a[1], b[1]
    t = (s1 and s2, w1) if w1 == w2 else (a[1] if w1 > w2 else b[1])
    return conv(a, t), conv(b, t), t

class St:
    __slots__ = ("L", "G", "pc", "ob", "fx")
    def __init__(s, L=None, G=None, pc=(), ob=(), fx=()): s.L, s.G, s.pc, s.ob, s.fx = L or {}, G or {}, tuple(pc), tuple(ob), tuple(fx)
    def cp(s): return St({k: list(v) if isinstance(v, list) else v for k, v in s.L.items()},
                         {k: list(v) if isinstance(v, list) else v for k, v in s.G.items()}, s.pc, s.ob, s.fx)
    def look(s, k): return s.L if k in s.L else s.G if k in s.G else None
    def __getitem__(s, k): k = canon(k); d = s.look(k); return d[k] if isinstance(d[k], list) else d[k][0]

class M:
    """One model instance.  mut=(symbol, old, new) rewrites the extracted text of that symbol only."""
    HOME = {n: "llvm/include/llvm/CodeGen/StackMapEncode.h" for n in
            "getMinBytesForInt getMinBytesForUInt getVarIntBitNumsForInt getVarIntBitNumsForUInt getValidBitNums writeBits writeBitVec writeVarInt writeVarUint writeBitsToPadding readBits readBitsAsInt readVarInt readVarUint".split()}
    CONSTFILES = ("llvm/include/llvm/CodeGen/CangjieRuntimeLayout.h", "llvm/include/llvm/CodeGen/CangjieTLABLayout.h",
                  "llvm/include/llvm/CodeGen/CangjieStackSizeCheck.h", "llvm/include/llvm/CodeGen/StackMapEncode.h")
    def __init__(m, f, sym, mut=None, line=None):
        m.f, m.sym, m.line = f, sym, line; m.mut = mut; m.hit = False
        m.types, m.atoms, m.pre, m.st = {}, {}, [], St(); m.s0 = m.st
    # --- extraction
    def body(m, name=None, f=None):
        name = name or m.sym; f = f or (m.f if name == m.sym else M.HOME.get(name, m.f))
        r = symbol(f, name, m.line if name == m.sym else None)
        t = strip("\n".join(source(f)[0][r["line"]-1:r["end_line"]]))
        return t
    def edit(m, name, t):
        if m.mut and m.mut[0] == name and m.mut[1] in t:
            m.hit = True; t = t.replace(m.mut[1], m.mut[2], 1)
        return t
    def grab(m, start, name=None, nth=0):
        """'if (X' -> balanced condition; 'lhs =' / 'return' -> to ';'; otherwise the exact expression."""
        name = name or m.sym; b = m.body(name); i = -1
        for _ in range(nth+1):
            i = b.find(start, i+1)
            if i < 0: raise Bad(f"{name}: snippet not found: {start}")
        if re.match(r"(if|while) \(", start):
            j = b.index("(", i); d = 0
            for k in range(j, len(b)):
                d += (b[k] == "(") - (b[k] == ")")
                if not d: break
            t = b[j+1:k]
        elif start.startswith("return"): t = b[i+6:b.index(";", i)]
        elif start.endswith("="): t = b[i+len(start):b.index(";", i)]
        else: t = start
        return m.edit(name, t.strip())
    def region(m, a, z, name=None):
        name = name or m.sym; b = m.body(name); i = b.index(a); j = b.index(z, i) + len(z); return m.edit(name, b[i:j])
    # --- naming
    def var(m, n, t="s64"):
        n = canon(n); t = TY[t]
        if n not in m.st.G:
            m.st.G[n] = (z3.Bool(n) if t == "bool" else z3.BitVec(n, t[1]), t)
        return m.st.G[n][0]
    def set(m, n, v, t="s64"):
        t = TY[t]; m.st.G[canon(n)] = (z3.BitVecVal(v, t[1]) if isinstance(v, int) else v, t)
    def a(m, n): return m.atom(canon(n))[0]                      # raw atom value
    def b(m, n): return m.atom(canon(n))[0] != 0                 # atom as a condition
    def lit(m, n): return z3.BitVecVal(enumid(n), 64)
    def atom(m, k):
        if k in m.st.G: return m.st.G[k]
        if k not in m.atoms: m.atoms[k] = (z3.BitVec(k, 64), S64)
        return m.atoms[k]
    def const(m, n):
        base = n.split("::")[-1]
        for f in (m.f,) + M.CONSTFILES:
            x = re.search(r"\bconst(?:expr)? (?:static )?(\w+) " + base + r" = ([^;{]+);", source(f)[2]) or \
                re.search(r"\bstatic (\w+) " + base + r" = ([^;{]+);", source(f)[2])
            if x and x.group(1) in TY: return conv(m.ev(P(x.group(2)).expr(), St()), TY[x.group(1)])
    # --- evaluation
    def ex(m, text): return m.ev(P(text).expr(), m.st)
    def cond(m, *a, **k): return tobool(m.ex(m.grab(*a, **k)))
    def val(m, *a, **k): return m.ex(m.grab(*a, **k))[0]
    def ob(m, st, c): st.ob += ((z3.Implies(z3.And(*st.pc), c) if st.pc else c),)
    def arith(m, op, x, y, st):
        if op in ("<<", ">>"):
            x, y = prom(x), prom(y); w = x[1][1]; yy = conv(y, (y[1][0], max(w, y[1][1])))[0]
            m.ob(st, z3.And(z3.ULT(yy, w)))
            n = conv(y, (y[1][0], w))[0]
            return (x[0] << n if op == "<<" else x[0] >> n if x[1][0] else z3.LShR(x[0], n), x[1])
        x, y, t = usual(x, y); a, b = x[0], y[0]; s = t[0]
        if op in ("/", "%"): m.ob(st, b != 0)
        r = {"+": lambda: a+b, "-": lambda: a-b, "*": lambda: a*b, "&": lambda: a & b, "|": lambda: a | b, "^": lambda: a ^ b,
             "/": lambda: a/b if s else z3.UDiv(a, b), "%": lambda: z3.SRem(a, b) if s else z3.URem(a, b),
             "==": lambda: a == b, "!=": lambda: a != b,
             "<": lambda: a < b if s else z3.ULT(a, b), "<=": lambda: a <= b if s else z3.ULE(a, b),
             ">": lambda: a > b if s else z3.UGT(a, b), ">=": lambda: a >= b if s else z3.UGE(a, b)}[op]()
        return (r, "bool" if z3.is_bool(r) else t)
    def ev(m, n, st):
        k = n[0]
        if k == "num":
            u = "u" in n[1].lower().replace("0x", ""); l = "l" in n[1].lower(); v = int(n[1].rstrip("uUlL"), 0)
            hx = n[1][:2].lower() == "0x"
            t = U64 if l and u else S64 if l else U32 if u else S32 if v < 2**31 else U32 if hx and v < 2**32 else S64 if v < 2**63 else U64
            return bv(v, t)
        if k == "chr": return bv(ord(n[1][1:-1]), S32)
        if k == "str": return bv(enumid(n[1]), S64)
        t = n[1]; d = st.look(t)
        if d is not None and not isinstance(d[t], list): return d[t]
        if k == "id":
            if t in MACRO: return bv(*MACRO[t])
            if t in ("true", "false"): return (z3.BoolVal(t == "true"), "bool")
            if t in ("nullptr", "std::nullopt"): return bv(0, S64)
            c = m.const(t)
            if c: return c
            return bv(enumid(t), S64) if "::" in t else m.atom(t)
        if k == "par": return m.ev(n[2], st)
        if k == "opq": return m.atom(t)
        if k == "cast": return conv(m.ev(n[3], st), TY[n[2]])
        if k == "un":
            op = n[2]
            if op == "*":
                c = n[3]
                while c[0] == "par": c = c[2]
                if c[0] == "call" and c[2][1].startswith("reinterpret_cast<"):
                    x = m.ev(c[3][0][3], st); return conv(x, TY[c[2][1][17:].split()[0].rstrip("*>")])
                return m.atom(t)
            if op == "&": return m.atom(t)
            if op in ("++", "--"): return m.store(n[3], m.arith(op[0], m.ev(n[3], st), bv(1, S32), st), st)
            v = m.ev(n[3], st)
            if op == "!": return (z3.Not(tobool(v)), "bool")
            v = prom(v); return (-v[0] if op == "-" else ~v[0] if op == "~" else v[0], v[1])
        if k == "pinc":
            v = m.ev(n[3], st); m.store(n[3], m.arith(n[2][0], v, bv(1, S32), st), st); return v
        if k == "asg":
            r = m.ev(n[4], st)
            if n[2] != "=": r = m.arith(n[2][:-1], m.ev(n[3], st), r, st)
            return m.store(n[3], r, st)
        if k == "bin":
            op = n[2]; x = m.ev(n[3], st)
            if op in ("&&", "||"):
                s2 = st.cp(); s2.ob = (); xb = tobool(x); s2.pc += (xb if op == "&&" else z3.Not(xb),)
                yb = tobool(m.ev(n[4], s2)); st.ob += s2.ob
                return ((z3.And if op == "&&" else z3.Or)(xb, yb), "bool")
            return m.arith(op, x, m.ev(n[4], st), st)
        if k == "tern":
            c = tobool(m.ev(n[2], st)); x, y = m.ev(n[3], st), m.ev(n[4], st)
            if x[1] == y[1] == "bool": return (z3.If(c, x[0], y[0]), "bool")
            x, y, ty = usual(x, y); return (z3.If(c, x[0], y[0]), ty)
        if k == "idx":
            d = st.look(n[2][1])
            if d is not None and isinstance(d[n[2][1]], list): return m.sel(d[n[2][1]], m.ev(n[3], st), st)
            return m.atom(t)
        if k == "call": return m.call(n, st)
        return m.atom(t)
    def sel(m, l, i, st):
        i = conv(i, U64)[0]; m.ob(st, z3.ULT(i, len(l))); r = z3.BitVecVal(0, 64)
        for j in reversed(range(len(l))): r = z3.If(i == j, l[j], r)
        return (r, U64)
    def store(m, l, v, st):
        while l[0] == "par": l = l[2]
        k = l[1]
        if l[0] == "call" and l[2][0] == "mem" and l[2][3] == "back":
            b = st.look(l[2][2][1])[l[2][2][1]]; b[-1] = conv(v, U64)[0]; return (b[-1], U64)
        d = st.look(k)
        if d is None: d = st.G; t = S64 if v[1] == "bool" else v[1]
        else: t = d[k][1]
        d[k] = conv(v, t); return d[k]
    def call(m, n, st):
        f, args, t = n[2], n[3], n[1]
        if f[0] == "mem":
            o, meth = f[2], f[3]; d = st.look(o[1])
            if d is not None and isinstance(d[o[1]], list):
                l = d[o[1]]
                if meth in ("push_back", "emplace_back"): l.append(conv(m.ev(args[0], st), U64)[0]); return bv(0, S32)
                if meth == "size": return bv(len(l), U64)
                if meth == "empty": return (z3.BoolVal(not l), "bool")
                if meth == "back": return (l[-1], U64)
                if meth == "at": return m.sel(l, m.ev(args[0], st), st)
            if meth in ("ugt", "ult", "uge", "ule"):
                a, b = conv(m.ev(o, st), U64)[0], conv(m.ev(args[0], st), U64)[0]
                return ({"ugt": z3.UGT, "ult": z3.ULT, "uge": z3.UGE, "ule": z3.ULE}[meth](a, b), "bool")
            if meth in ("isNegative", "getValue", "getZExtValue", "getSExtValue"):
                k = o[1] if d is not None else o[1] + ".$value"
                e = conv(d[k] if d is not None else m.atom(k), U64)[0]
                return (e < 0, "bool") if meth == "isNegative" else (e, S64 if meth == "getSExtValue" else U64)
            return m.atom(t)
        name = f[1]
        if name in MACRO: return bv(*MACRO[name])
        if name.startswith("static_cast<"): return conv(m.ev(args[0], st), TY[name[12:-1]])
        if name in ("std::max", "std::min"):
            x, y, ty = usual(m.ev(args[0], st), m.ev(args[1], st)); lt = x[0] < y[0] if ty[0] else z3.ULT(x[0], y[0])
            return (z3.If(lt, y[0], x[0]) if name[-3:] == "max" else z3.If(lt, x[0], y[0]), ty)
        if name in ("alignTo", "alignDown", "divideCeil"):
            x, y = conv(m.ev(args[0], st), U64)[0], conv(m.ev(args[1], st), U64)[0]; m.ob(st, y != 0)
            q = z3.UDiv(x if name == "alignDown" else x + y - 1, y); return (q if name == "divideCeil" else q * y, U64)
        if name == "Align": return m.ev(args[0], st)
        q = re.fullmatch(r"is(U?)Int<(\d+)>", name)
        if q:
            e = conv(m.ev(args[0], st), S64)[0]; w = int(q.group(2)); x = z3.Extract(w-1, 0, e)
            return ((z3.ZeroExt if q.group(1) else z3.SignExt)(64-w, x) == e, "bool")
        if name in M.HOME: return m.pure(name, args, st)
        return m.atom(t)
    # --- calls into other extracted functions
    def sig(m, name):
        t = m.body(name); h = t[:t.index("{")]; j = h.index(name + "(") + len(name); ps = []
        for p in filter(None, (x.strip() for x in h[j+1:h.rindex(")")].split(","))):
            df = None
            if "=" in p: p, df = (x.strip() for x in p.split("="))
            w = re.sub(r"\bconst\b|&", " ", p).split(); ps.append((w[-1], w[0], df))
        r = next((w for w in h[:j].split() if w in TY), None)
        return ps, r, m.edit(name, t[t.index("{")+1:t.rindex("}")])
    def enter(m, name, args, st):
        ps, r, b = m.sig(name); L = {}
        for i, (n, t, df) in enumerate(ps):
            e = args[i] if i < len(args) else P(df).expr()
            if t not in TY:
                d = st.look(e[1]); L[n] = list(d[e[1]]); continue
            L[n] = conv(m.ev(e, st), TY[t]) if isinstance(e, tuple) and isinstance(e[0], str) else conv(e, TY[t])
        s2 = st.cp(); s2.L = L; s2.fx = st.fx
        return r, m.run(P(b).stmts(), s2)
    def pure(m, name, args, st):
        base = len(st.pc); r, paths = m.enter(name, args, st); out = None; G = None
        for s, sg in reversed(paths):
            c = z3.And(*s.pc[base:]) if s.pc[base:] else z3.BoolVal(True)
            v = conv(sg[1], TY[r]) if sg and sg[0] == "ret" and r else bv(0, S32)
            if out is None: out, G = v, s.G
            else:
                out = (z3.If(c, v[0], out[0]), v[1])
                G = {k: ((z3.If(c, x[0], G[k][0]), x[1]) if not isinstance(x, list) else x) for k, x in s.G.items() if k in G}
        ob = tuple(o for s, _ in paths for o in s.ob if o not in st.ob); st.G = G; st.ob += ob
        return out
    def do(m, name, *args, st=None):
        """run function as a statement from state -> list of (state, signal)"""
        st = st or m.st; L = st.L; r = m.enter(name, args, st)[1]
        for s, _ in r: s.L = L
        return r
    # --- statements
    def feas(m, pc):
        s = z3.Solver(); s.set("timeout", 5000); s.add(*m.pre, *pc); return check_z3(s) != z3.unsat
    def run(m, body, st):
        live, done = [st], []
        for x in body:
            nl = []
            for s in live:
                for s2, sg in m.step(x, s): (nl if sg is None else done).append(s2 if sg is None else (s2, sg))
            live = nl
        return done + [(s, None) for s in live]
    def fork(m, c, st):
        c = z3.simplify(c); r = []
        for v, e in ((True, c), (False, z3.simplify(z3.Not(c)))):
            if z3.is_false(e): continue
            s = st.cp(); s.pc += () if z3.is_true(e) else (e,)
            if z3.is_true(e) or m.feas(s.pc): r.append((v, s))
        return r
    def step(m, x, st):
        k = x[0]
        if k == "nop": return [(st, None)]
        if k == "blk": return m.run(x[1], st)
        if k == "decl":
            for n, e in x[2]:
                v = m.ev(e, st) if e else bv(0, S64); st.L[n] = v if x[1] == "auto" else conv(v, TY[x[1]])
            return [(st, None)]
        if k == "if":
            c = tobool(m.ev(x[1], st)); r = []
            for v, s in m.fork(c, st):
                b = x[2] if v else x[3]; r += m.step(b, s) if b else [(s, None)]
            return r
        if k in ("break", "continue"): return [(st, (k,))]
        if k == "ret":
            if x[1] is None: return [(st, ("ret", None))]
            return [(st, ("ret", m.ev(x[1], st)))]
        if k == "switch":
            c = m.ev(x[1], st); r = []; live = st
            for kase, b in x[2]:
                if live is None: break
                cc = z3.BoolVal(True) if kase is None else m.arith("==", c, m.ev(kase, live), live)[0]; nxt = None
                for v, s in m.fork(cc, live):
                    if v: r += m.step(b, s)
                    else: nxt = s
                live = nxt
            return r + ([(live, None)] if live else [])
        if k == "loop":
            _, d, c, u, b, post = x; live, out = [st], []
            if d: live = [s for s, _ in m.step(d, st)]
            for it in range(80):
                nl = []
                for s in live:
                    if post and it == 0: go = [s]
                    else:
                        go = []
                        for v, s2 in m.fork(tobool(m.ev(c, s)), s): (go if v else out).append(s2 if v else (s2, None))
                    for g in go:
                        for s3, sg in m.step(b, g):
                            if sg and sg[0] == "ret": out.append((s3, sg))
                            elif sg and sg[0] == "break": out.append((s3, None))
                            else:
                                if u: m.ev(u, s3)
                                nl.append(s3)
                live = nl
                if not live: return out
            raise Bad("loop bound")
        if k == "ex":
            e = x[1]
            if e[0] == "call":
                f = e[2]
                if f[1] == "assert": return [(st, None)]
                if f[1] == "report_fatal_error": st.fx += ("fatal",); return [(st, ("ret", None))]
                if f[1] in M.HOME: 
                    L = st.L; r = m.enter(f[1], e[3], st)[1]
                    for s, _ in r: s.L = {k2: (list(v) if isinstance(v, list) else v) for k2, v in L.items()}
                    return [(s, None) for s, _ in r]
                if f[1].endswith("emitIntValue"): st.fx += ((m.ev(e[3][0], st), m.ev(e[3][1], st)),); return [(st, None)]
            m.ev(e, st); return [(st, None)]
        raise Bad(k)
    def exec(m, text=None):
        if text is None: 
            t = m.body(); text = m.edit(m.sym, t[t.index("{", t.index(")"))+1:t.rindex("}")])
        return m.run(P(text).stmts(), m.st.cp())
