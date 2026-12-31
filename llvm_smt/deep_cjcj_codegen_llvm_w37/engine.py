"""Source -> CFG path conditions -> Z3, for the C++ and Cangjie subsets used by the backend.

A function body is tokenised, parsed into statements, and walked.  Every simple statement and
return is a *site* carrying the path condition under which it executes.  Unparsed control flow only
ever weakens a path condition, so a proof can fail spuriously but not pass spuriously.
Opaque calls/fields are uninterpreted integers named by their source text; a local that is
reassigned gets a new version, so a guard on a stale value never discharges an obligation.
Modelling assumption: textually equal calls on unversioned operands are pure within one function.
"""
import re, z3

TOK = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[A-Za-z_`][\w`]*|\d[\w.]*|<-|=>|->|::|\?\?|\+\+|--|&&|\|\||[=!<>]=|[-+*/|&^%]=|\.\.=?|<<|\S''')

def strip(src):
    def blank(m):
        t = m.group(0)
        return t if t[0] in '"\'' else re.sub(r'[^\n]', ' ', t)
    return re.sub(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])\'|//[^\n]*|/\*.*?\*/|^[ \t]*#[^\n]*', blank, src, flags=re.S | re.M)

class T(str):
    __slots__ = ('line', 'nl')
def tokenize(src, first=1):
    out, line, pos = [], first, 0
    for m in TOK.finditer(src):
        gap = src.count('\n', pos, m.start()); line += gap
        t = T(m.group(0)); t.line = line; t.nl = gap > 0
        out.append(t); pos = m.start()
    return out
def mk(s, like):
    t = T(s); t.line = like.line; t.nl = False
    return t

OPEN, CLOSE = {'(': ')', '[': ']', '{': '}'}, {')', ']', '}'}
def match(ts, i):
    d = 0
    for j in range(i, len(ts)):
        if ts[j] in OPEN: d += 1
        elif ts[j] in CLOSE:
            d -= 1
            if d == 0: return j
    raise ValueError(f'unbalanced at line {ts[i].line}')

# ---------- statements: tuples (kind, lo, hi, ...) over token indexes ----------
CONT = {'=', '+', '-', '*', '/', '&&', '||', ',', '.', '(', '[', '?', ':', '==', '!=', '<', '>', '<=', '>=', '|', '&', '??', '<-', '+=', '-=', '->', '::', '<<'}
class Parser:
    def __init__(s, ts, cj): s.t, s.cj = ts, cj
    def block(s, i, end):
        out = []
        while i < end:
            st, i = s.stmt(i, end)
            if st: out.append(st)
        return out
    def stmt(s, i, end):
        t = s.t; w = t[i]
        if w == ';': return None, i + 1
        if w == '{': j = match(t, i); return ('block', i, j, s.block(i + 1, j)), j + 1
        if w == 'if' or (w == 'else' and i + 1 < end and t[i + 1] == 'if'):
            k = i + 1
            if t[k] == 'constexpr': k += 1
            if t[k] == '(':
                c = match(t, k); a, n = s.stmt(c + 1, end); b = None
                if n < end and t[n] == 'else': b, n = s.stmt(n + 1, end)
                return ('if', k + 1, c, a, b), n
        if w in ('while', 'for') and t[i + 1] == '(':
            c = match(t, i + 1); b, n = s.stmt(c + 1, end)
            return (str(w), i + 2, c, b), n
        if w == 'do' and t[i + 1] == '{':
            b, n = s.stmt(i + 1, end)
            if n < end and t[n] == 'while': n = match(t, n + 1) + 1
            return ('for', i, i, b), n
        if w in ('switch', 'match'):
            c = i
            if t[i + 1] == '(': c = match(t, i + 1)
            j = match(t, c + 1)
            return ('switch' if w == 'switch' else 'match', i + 2, c, s.arms(c + 2, j, w == 'match')), j + 1
        j = s.end(i, end)
        k = 'ret' if w == 'return' else str(w) if w in ('break', 'continue', 'throw', 'goto') else 'simple'
        return (k, i + (k == 'ret'), j), j + (j < end and t[j] == ';')
    def end(s, i, end):
        t = s.t; j = i
        while j < end:
            if t[j] in OPEN: j = match(t, j) + 1;
            elif t[j] == ';': return j
            else: j += 1
            if s.cj and j < end and t[j].nl and t[j - 1] not in CONT and t[j] not in ('.', '&&', '||', '??', 'else', '+', '|'): return j
        return min(j, end)
    def arms(s, i, end, is_match):
        t, out = s.t, []
        while i < end:
            if t[i] not in ('case', 'default'): i += 1; continue
            labels = [];
            while i < end and t[i] in ('case', 'default'):
                sep = '=>' if is_match else ':'
                j = i + 1
                while t[j] != sep: j = match(t, j) + 1 if t[j] in OPEN else j + 1
                labels.append(None if t[i] == 'default' or (is_match and t[i + 1] == '_' and j == i + 2) else (i + 1, j)); i = j + 1
                if is_match: break
            k = i
            while k < end and t[k] not in ('case', 'default'): k = match(t, k) + 1 if t[k] in OPEN else k + 1
            out.append((labels, s.block(i, k))); i = k
        return out

# ---------- expressions ----------
class Bad(Exception): pass
B2I = lambda b: z3.If(b, z3.IntVal(1), z3.IntVal(0))
def truth(v): return v if z3.is_bool(v) else v != 0
def num(v): return B2I(v) if z3.is_bool(v) else v
class Expr:
    """Pratt parser from tokens to a Z3 term.  Anything it cannot interpret becomes opaque."""
    def __init__(s, ts, env): s.t, s.i, s.env = ts, 0, env
    def pk(s): return s.t[s.i] if s.i < len(s.t) else None
    def eat(s): s.i += 1; return s.t[s.i - 1]
    def key(s, lo, hi):
        out, prev = [], ''
        for w in s.t[lo:hi]:
            v = s.env.ver.get(w, 0) if prev not in ('.', '->', '::') else 0
            out.append(f'{w}#{v}' if v else str(w)); prev = w
        k = ''.join(o + (' ' if re.match(r'\w', o[-1]) and False else '') for o in out)
        s.env.atoms.add(k); return z3.Int(k)
    def tern(s):
        c = s.oror()
        if s.pk() == '?':
            s.eat(); a = s.tern()
            if s.pk() != ':': raise Bad()
            s.eat(); b = s.tern()
            return z3.If(truth(c), a, b) if z3.is_bool(a) and z3.is_bool(b) else z3.If(truth(c), num(a), num(b))
        return c
    def oror(s):
        v = s.andand()
        while s.pk() == '||': s.eat(); v = z3.Or(truth(v), truth(s.andand()))
        return v
    def andand(s):
        v = s.cmp()
        while s.pk() == '&&': s.eat(); v = z3.And(truth(v), truth(s.cmp()))
        return v
    def cmp(s):
        lo = s.i; a = s.add()
        while s.pk() in ('==', '!=', '<', '>', '<=', '>=', '&', '|', '<<', 'is', '..', '^', '??'):
            op = s.eat(); b = s.add()
            if op in ('==', '!='):
                r = a == b if z3.is_bool(a) and z3.is_bool(b) else num(a) == num(b)
                a = r if op == '==' else z3.Not(r)
            elif op == '<': a = num(a) < num(b)
            elif op == '>': a = num(a) > num(b)
            elif op == '<=': a = num(a) <= num(b)
            elif op == '>=': a = num(a) >= num(b)
            else: a = s.key(lo, s.i)
        return a
    def add(s):
        v = s.mul()
        while s.pk() in ('+', '-'):
            v = num(v) + num(s.mul()) if s.eat() == '+' else num(v) - num(s.mul())
        return v
    def mul(s):
        lo = s.i; v = s.unary()
        while s.pk() in ('*', '/', '%'):
            op = s.eat(); w = s.unary()
            v = num(v) * num(w) if op == '*' and (z3.is_int_value(num(v)) or z3.is_int_value(num(w))) else num(v) % w if op == '%' and z3.is_int_value(num(w)) else s.key(lo, s.i)
        return v
    def unary(s):
        lo = s.i; w = s.pk()
        if w is None: raise Bad()
        if w == '!': s.eat(); return z3.Not(truth(s.unary()))
        if w == '-': s.eat(); return -num(s.unary())
        if w in ('*', '&', '~'): s.eat(); s.unary(); return s.key(lo, s.i)
        return s.post()
    def post(s):
        lo = s.i; w = s.eat(); simple = False
        if w == '(':
            j = match(s.t, lo);
            sub = Expr(s.t[lo + 1:j], s.env); v = sub.tern()
            if sub.i != len(sub.t): v = None
            s.i = j + 1
            if s.pk() not in ('.', '->', '[', '('):
                return v if v is not None else s.key(lo, s.i)
        elif w == 'unsafe' and s.pk() == '{':
            j = match(s.t, s.i); v = Expr(s.t[s.i + 1:j], s.env).whole(); s.i = j + 1
            if s.pk() == '.' and s.t[s.i + 1] == 'isNull': s.i += 4; return z3.Not(truth(v))
            if s.pk() not in ('.', '->', '['): return v
        elif w[0].isdigit():
            m = re.match(r'(0x[0-9a-fA-F]+|\d+)', w.replace('_', ''));
            if '.' in w: return s.key(lo, s.i)
            return z3.IntVal(int(m.group(1), 0))
        elif w == 'if' and s.pk() == '(':
            j = match(s.t, s.i); c = Expr(s.t[s.i + 1:j], s.env).whole(); s.i = j + 1
            if s.pk() != '{': raise Bad()
            j = match(s.t, s.i); a = Expr(s.t[s.i + 1:j], s.env).whole(); s.i = j + 1
            if s.pk() != 'else': raise Bad()
            s.eat()
            if s.pk() == 'if': b = s.post()
            else: j = match(s.t, s.i); b = Expr(s.t[s.i + 1:j], s.env).whole(); s.i = j + 1
            return z3.If(truth(c), a, b) if z3.is_bool(a) and z3.is_bool(b) else z3.If(truth(c), num(a), num(b))
        elif w in ('true', 'false'): return z3.BoolVal(w == 'true')
        elif w in ('nullptr', 'null', 'None'): return z3.IntVal(0)
        elif w in ('static_cast', 'cast', 'cast_or_null') and s.pk() == '<' and w == 'static_cast':
            s.tmpl(); j = match(s.t, s.i); v = Expr(s.t[s.i + 1:j], s.env).whole(); s.i = j + 1; return v
        elif w[0] in '"\'': pass
        elif w == '[' or w == '{': s.i = match(s.t, lo) + 1
        elif not re.match(r'[\w`]', w): raise Bad()
        else: simple = True
        while s.pk() is not None:
            p = s.pk()
            if p in ('.', '->', '::'):
                nxt = s.t[s.i + 1] if s.i + 1 < len(s.t) else ''
                if nxt in ('isNone', 'isNull', 'isSome') and s.i + 3 < len(s.t) and s.t[s.i + 2] == '(' and s.t[s.i + 3] == ')':
                    base = Expr(s.t[lo:s.i], s.env).whole(); s.i += 4
                    return truth(base) if nxt == 'isSome' else z3.Not(truth(base))
                s.i += 2; simple = False
            elif p in ('(', '['): s.i = match(s.t, s.i) + 1; simple = False
            elif p == '{' and re.match(r'[A-Z]', w) and s.i + 1 < len(s.t) and s.t[s.i + 1] == '}': s.i += 2; simple = False
            elif p == '<' and s.istmpl(): s.tmpl(); simple = False
            elif p in ('++', '--'): s.eat(); simple = False
            else: break
        if simple and w in s.env.bind: return s.env.bind[w]
        return s.key(lo, s.i)
    def istmpl(s):
        d = 0
        for j in range(s.i, min(s.i + 40, len(s.t))):
            w = s.t[j]
            if w == '<': d += 1
            elif w == '>':
                d -= 1
                if d == 0: return j + 1 < len(s.t) and s.t[j + 1] in ('(', '::', '{')
            elif not (re.match(r'\w', w) or w in ('::', ',', '*', '&')): return False
        return False
    def tmpl(s):
        d = 0
        while True:
            w = s.eat(); d += (w == '<') - (w == '>')
            if d == 0: return
    def whole(s):
        v = s.tern()
        if s.i != len(s.t): raise Bad()
        return v

class Env:
    def __init__(s, ver=None, bind=None, atoms=None, ctr=None):
        s.ver, s.bind = dict(ver or {}), dict(bind or {})
        s.atoms = atoms if atoms is not None else set(); s.ctr = ctr if ctr is not None else [0]
    def copy(s): return Env(s.ver, s.bind, s.atoms, s.ctr)
    def bump(s, x): s.ctr[0] += 1; s.ver[x] = s.ctr[0]; s.bind.pop(x, None)
    def ev(s, ts):
        try: return Expr(ts, s).whole()
        except (Bad, ValueError, IndexError, AttributeError, z3.Z3Exception):
            e = Expr(ts, s); return e.key(0, len(ts)) if ts else z3.BoolVal(True)

class Site:
    def __init__(s, kind, text, line, pc, env, val): s.kind, s.text, s.line, s.pc, s.env, s.val = kind, text, line, pc, env, val

def assigned(ts):
    out = set()
    for i, w in enumerate(ts):
        if not re.match(r'[A-Za-z_`]', w): continue
        prev, nxt = ts[i - 1] if i else '', ts[i + 1] if i + 1 < len(ts) else ''
        if prev in ('.', '->', '::') or w == 'Some': continue
        if nxt in ('=', '+=', '-=', '|=', '&=', '++', '--', '<-') or prev in ('++', '--', 'let', 'var') or (prev == '&' and i > 1 and ts[i - 2] in ('(', ',')): out.add(str(w))
    return out

class Walk:
    def __init__(s, fn, ts=None):
        s.fn, s.t, s.sites, s.conds = fn, ts if ts is not None else fn.toks, [], []
        tree = Parser(s.t, fn.cj).block(0, len(s.t))
        env = Env(); s.atoms = env.atoms
        # a Cangjie body whose last statement is an expression returns it
        if fn.cj and tree and tree[-1][0] == 'simple' and fn.returns: tree[-1] = ('ret',) + tree[-1][1:]
        s.brk = []; s.cont = []; s.dels = []; s.labs = []; s.run(tree, z3.BoolVal(True), env)
    def cond(s, lo, hi, env):
        ts = s.t[lo:hi]; s.conds.append((lo, hi))
        depth, semi = 0, None
        for j, w in enumerate(ts):
            depth += (w in OPEN) - (w in CLOSE)
            if w == ';' and depth == 0: semi = j
        if semi is not None: s.simple(lo, lo + semi, z3.BoolVal(True), env, False); lo += semi + 1; ts = s.t[lo:hi]
        # Cangjie `let P <- E && rest`
        if ts and ts[0] == 'let' and '<-' in ts:
            k = ts.index('<-'); d = 0; e = len(ts)
            for j in range(k + 1, len(ts)):
                d += (ts[j] in OPEN) - (ts[j] in CLOSE)
                if d == 0 and ts[j] in ('&&', '||'): e = j; break
            c = truth(env.ev(ts[k + 1:e]))
            if ts[1] != 'Some': c = z3.Bool('pat:' + ''.join(ts[1:e]))
            for x in ts[1:k]:
                if re.match(r'[a-z_]\w*$', x): env.bump(str(x))
            if e < len(ts) and ts[e] == '&&': c = z3.And(c, truth(env.ev(ts[e + 1:])))
            return c
        # C++ `auto *X = E`
        for j, w in enumerate(ts):
            if w == '=' and not s.fn.cj and j and j <= 8 and all(re.match(r'[\w:*&<>,]+$', x) for x in ts[:j]):
                v = env.ev(ts[j + 1:]); x = str(ts[j - 1]); env.bump(x); env.bind[x] = v; return truth(v)
        v = truth(env.ev(ts))
        for x in assigned(ts): env.bump(x)
        return v
    def simple(s, lo, hi, pc, env, record=True, kind='simple'):
        ts = s.t[lo:hi]
        if not ts:
            if record: s.sites.append(Site(kind, '', s.t[max(lo - 1, 0)].line, pc, env.copy(), None))
            return pc
        # `E ?? return/continue/break X`
        i = 0
        while i + 1 < len(ts):
            if ts[i] == '??' and ts[i + 1] in ('return', 'continue', 'break', 'throw'):
                d, b = 0, i - 1
                while b >= 0:
                    d += (ts[b] in CLOSE) - (ts[b] in OPEN)
                    if d < 0 or (d == 0 and ts[b] in ('=', ',', 'return', 'in')): break
                    b -= 1
                s.conds.append((lo + b + 1, lo + i)); c = truth(env.ev(ts[b + 1:i]))
                d, e = 0, i + 2
                while e < len(ts) and not (d == 0 and ts[e] in CLOSE) and not (e > i + 2 and d == 0 and ts[e] == ','): d += (ts[e] in OPEN) - (ts[e] in CLOSE); e += 1
                if ts[i + 1] == 'return' and record:
                    s.sites.append(Site('ret', ' '.join(ts[i + 2:e]), ts[i].line, z3.And(pc, z3.Not(c)), env.copy(), env.ev(ts[i + 2:e]) if e > i + 2 else None))
                s.dels.append((lo + i, lo + e)); pc = z3.And(pc, c)
            i += 1
        val = env.ev(ts) if kind == 'ret' else None
        if record: s.sites.append(Site(kind, ' '.join(ts), ts[0].line, pc, env.copy(), val))
        # lambda bodies execute later: walk them with no inherited facts
        for j, w in enumerate(ts):
            if w == '{' and j and (ts[j - 1] in (')', '=>') or ts[j - 1] == 'mutable') and '[' in ts[:j] and not s.fn.cj:
                k = match(ts, j); sv = s.brk; s.brk = []; e2 = env.copy();
                for x in list(e2.bind): e2.bind.pop(x)
                sc = s.cont; s.cont = []; s.nested(lo + j + 1, lo + k, e2); s.brk = sv; s.cont = sc; break
        if kind == 'simple':
            eq = None; d = 0
            for j, w in enumerate(ts):
                d += (w in OPEN) - (w in CLOSE)
                if d == 0 and w == '=': eq = j; break
            if eq and re.match(r'[A-Za-z_]\w*$', ts[eq - 1]) and (eq == 1 or ts[eq - 2] not in ('.', '->', '::')) or (eq and s.fn.cj and ts[0] in ('let', 'var')):
                x = str(ts[1] if s.fn.cj and ts[0] in ('let', 'var') else ts[eq - 1]); rhs = ts[eq + 1:]
                if any(o in rhs for o in ('&&', '||', '==', '!=', '<', '>')) and '{' not in rhs: s.conds.append((lo + eq + 1, hi))
                if '??' in rhs: v = None
                else: v = env.ev(rhs)
                for y in assigned(ts): env.bump(y)
                env.bump(x)
                if v is not None and not (ts[1] == '(' if len(ts) > 1 else False): env.bind[x] = v
            else:
                for y in assigned(ts): env.bump(y)
        return pc
    def nested(s, lo, hi, env):
        s.run(Parser(s.t, s.fn.cj).block(lo, hi), z3.BoolVal(True), env)
    def merge(s, env, outs):
        for x in set().union(*[set(e.ver) | set(e.bind) for e in outs]):
            if any(e.ver.get(x, 0) != env.ver.get(x, 0) or e.bind.get(x) is not env.bind.get(x) for e in outs): env.bump(x)
    def run(s, body, pc, env):
        for st in body:
            if pc is None: pc = z3.BoolVal(False)
            pc = s.one(st, pc, env)
        return pc
    def one(s, st, pc, env):
        k = st[0]
        if k == 'block': return s.run(st[3], pc, env)
        if k == 'simple': return s.simple(st[1], st[2], pc, env)
        if k == 'ret': s.conds.append((st[1], st[2])); s.dels.append((st[1] - 1, st[2])) if s.t[st[1] - 1] == 'return' else None; s.simple(st[1], st[2], pc, env, True, 'ret'); return None
        if k == 'continue':
            s.dels.append((st[1], st[2]))
            if s.cont: s.cont[-1].append(pc)
        if k in ('throw', 'goto', 'continue'): s.sites.append(Site(k, ' '.join(s.t[st[1]:st[2]]), s.t[st[1]].line, pc, env.copy(), None)); return None
        if k == 'break':
            s.dels.append((st[1], st[2]))
            if s.brk: s.brk[-1].append(pc)
            return None
        if k == 'if':
            c = s.cond(st[1], st[2], env); a, b = env.copy(), env.copy()
            p = s.one(st[3], z3.And(pc, c), a) if st[3] else z3.And(pc, c)
            q = s.one(st[4], z3.And(pc, z3.Not(c)), b) if st[4] else z3.And(pc, z3.Not(c))
            live = [e for e, r in ((a, p), (b, q)) if r is not None]
            if len(live) == 1: env.ver, env.bind = live[0].ver, live[0].bind
            elif live: s.merge(env, live)
            r = [x for x in (p, q) if x is not None]
            return z3.Or(r) if r else None
        if k in ('while', 'for'):
            rng = s.t[st[1]:st[2]]; bodyt = s.t[st[2]:s.last(st)]
            if k == 'for':  # initialiser and loop variable are fresh each iteration
                for x in assigned(rng) | {str(x) for x in rng if re.match(r'[A-Za-z_]\w*$', x) and x not in ('auto', 'const')} & set(): env.bump(x)
            if '??' in rng: pc = s.simple(st[1], st[2], pc, env, True, 'hdr')
            for x in assigned(bodyt): env.bump(x)
            if k == 'for' and 'in' in rng[:8]: [env.bump(str(x)) for x in rng[:rng.index('in')] if re.match(r'[a-z_]\w*$', x)]
            e = env.copy(); c = z3.BoolVal(True)
            if k == 'while': c = s.cond(st[1], st[2], e)
            elif rng.count(';') == 2:
                i1 = rng.index(';'); i2 = i1 + 1 + rng[i1 + 1:].index(';')
                if i2 > i1 + 1: s.conds.append((st[1] + i1 + 1, st[1] + i2)); c = truth(e.ev(rng[i1 + 1:i2]))
            elif 'where' in rng:
                w = rng.index('where'); s.conds.append((st[1] + w + 1, st[2])); c = truth(e.ev(rng[w + 1:]))
            s.brk.append([]); s.cont.append([])
            out = s.one(st[3], z3.And(pc, c), e) if st[3] else None
            s.brk.pop(); done = s.cont.pop() + ([out] if out is not None else [])
            s.sites.append(Site('iter', ' '.join(rng), s.t[st[1]].line, z3.Or(done) if done else z3.BoolVal(False), e, None))
            for x in assigned(bodyt): env.bump(x)
            return pc
        if k in ('switch', 'match'):
            sub = env.ev(s.t[st[1]:st[2]]) if st[2] > st[1] - 1 and s.t[st[1] - 1] == '(' else None
            def lab(r):
                ts = s.t[r[0]:r[1]]; alts, cur, d = [], [], 0
                for w in ts:
                    d += (w in OPEN) - (w in CLOSE)
                    if w == '|' and d == 0: alts.append(cur); cur = []
                    else: cur.append(w)
                alts.append(cur); out = []
                for a in alts:
                    if sub is None: out.append(truth(env.ev(a)))
                    elif a[0] == 'Some': out.append(truth(sub) if 'where' not in a else z3.And(truth(sub), z3.Bool('w:' + ''.join(a))))
                    elif a[0] in ('let',) or 'where' in a or '_' in a: out.append(z3.Bool('arm:' + ''.join(a)))
                    else: out.append(num(sub) == num(env.ev(a)))
                return z3.Or(out)
            s.labs.append([x for ls, _ in st[3] for x in ls if x])
            every = z3.Or([lab(r) for ls, _ in st[3] for r in ls if r] or [z3.BoolVal(False)])
            s.brk.append([]) if k == 'switch' else None
            fall, outs, prev, envs, dflt = None, [], z3.BoolVal(False), [], False
            for ls, body in st[3]:
                c = z3.Or([lab(r) for r in ls if r] or [z3.BoolVal(False)])
                if None in ls: dflt = True; c = z3.Or(c, z3.Not(every))
                p = z3.And(pc, c, z3.Not(prev)) if k == 'match' else z3.And(pc, c)
                prev = z3.Or(prev, c)
                if fall is not None and k == 'switch': p = z3.Or(p, fall)
                e = env.copy(); r = s.run(body, p, e); envs.append(e)
                if k == 'match':
                    if r is not None: outs.append(r)
                else: fall = r
            if k == 'switch':
                outs = s.brk.pop() + ([fall] if fall is not None else [])
            if not dflt: outs.append(z3.And(pc, z3.Not(every)) if k == 'switch' else z3.And(pc, z3.Not(every), z3.BoolVal(False)))
            s.merge(env, envs or [env])
            return z3.Or(outs) if outs else None
        return pc
    def last(s, st):
        """token index just past a statement, for collecting its assignments"""
        if st[0] == 'block': return st[2]
        body = [x for x in st[3:] if isinstance(x, tuple)]
        return max([st[2]] + [s.last(x) for x in body])

class Fn:
    def __init__(s, src, row, cj):
        s.name, s.qual, s.line, s.cj = row['name'], row['qualified'], row['line'], cj
        seg = '\n'.join(src.split('\n')[row['line'] - 1:row['end_line']])
        ts = tokenize(seg, row['line'])
        # locate the body brace: after the parameter list
        i = 0
        while i < len(ts) and ts[i] != '(': i += 1
        i = match(ts, i) + 1
        hdr = i
        while ts[i] != '{': i += 1
        s.returns = cj and ts[hdr] == ':' and ts[hdr + 1] != 'Unit'
        j = match(ts, i); s.toks = ts[i + 1:j]; s.header = seg.split('\n')[0].strip()

def split_ops(ts, op):
    d, out, cur = 0, [], 0
    for j, w in enumerate(ts):
        d += (w in OPEN) - (w in CLOSE)
        if d == 0 and w == op: out.append((cur, j)); cur = j + 1
    out.append((cur, len(ts))); return out

def mutants(w):
    """Single-point source mutants of every guard/return expression: (description, line, tokens)."""
    t = w.t; seen = set()
    FLIP = {'<': '<=', '<=': '<', '>': '>=', '>=': '>', '==': '!=', '!=': '==', '&&': '||', '||': '&&'}
    for lo, hi in sorted(set(w.dels)):
        L = t[lo]; yield f"exit `{' '.join(t[lo:hi])[:60]}` removed", L.line, t[:lo] + ([] if L == '??' else [mk('(', L), mk(')', L)]) + t[hi:]
    for ls in w.labs:
        for (a, b), (c, d) in zip(ls, ls[1:]):
            if t[a:b] != t[c:d]: yield f"case labels `{' '.join(t[a:b])}` / `{' '.join(t[c:d])}` swapped", t[a].line, t[:a] + t[c:d] + t[b:c] + t[a:b] + t[d:]
    for lo, hi in w.conds:
        if (lo, hi) in seen or hi <= lo: continue
        seen.add((lo, hi)); ts = t[lo:hi]; ln = ts[0].line
        def put(a, b, new, why): return why, t[min(lo + a, len(t) - 1)].line, t[:lo + a] + new + t[lo + b:]
        def ops(a, b):
            seg = ts[a:b]
            while seg and seg[0] == '(' and match(seg, 0) == len(seg) - 1: a += 1; b -= 1; seg = ts[a:b]
            for op in ('||', '&&'):
                parts = split_ops(seg, op)
                if len(parts) > 1:
                    for n, (x, y) in enumerate(parts):
                        lo2, hi2 = (x, y + 1) if n == 0 else (x - 1, y)
                        yield put(a + lo2, a + hi2, [], f"drop `{' '.join(seg[x:y])[:70]}`")
                        yield from ops(a + x, a + y)
                    return
            if seg and seg[0] == '!' and len(seg) > 1 and seg[1] == '(' and match(seg, 1) == len(seg) - 1: yield from ops(a + 2, b - 1)
        if 'let' not in ts and not (ts[0] == 'auto' or '=' in ts): yield from ops(0, len(ts))
        for j, x in enumerate(ts):
            if x in FLIP and not (x in '<>' and not (j + 1 < len(ts) and re.match(r'[\w(]', ts[j + 1]) and '>' not in ts[j:j + 6])):
                yield put(j, j + 1, [mk(FLIP[x], x)], f"`{x}` -> `{FLIP[x]}`")
            elif re.match(r'\d+(u|U|i\d+|u\d+)?$', x) and x not in ('0',): yield put(j, j + 1, [mk(str(int(re.match(r'\d+', x).group()) + 1), x)], f"`{x}` -> +1")
            elif x in ('true', 'false'): yield put(j, j + 1, [mk('false' if x == 'true' else 'true', x)], f"`{x}` flipped")
        if '<-' in ts or (ts[0] == 'auto' and '=' in ts): yield put(0, len(ts), [mk('true', ts[0])], 'binding guard -> true')
        if 'let' not in ts and '=' not in ts:
            L = ts[0]; yield put(0, len(ts), [mk('!', L), mk('(', L)] + ts + [mk(')', L)], 'guard negated')
            yield put(0, len(ts), [mk('true', L)], 'guard -> true'); yield put(0, len(ts), [mk('false', L)], 'guard -> false')

ENUMS = 'ExprKind TypeKind OSType ArchType IntrinsicKind CGEnumTypeKind Intrinsic Instruction OptimizationLevel ICmpInst ProcessKind AtomicOrdering'.split()
def axioms(atoms):
    """Facts of the source languages: enumerators of one enum differ; Some(x) is not None."""
    fam, out = {}, []
    for a in atoms:
        m = re.fullmatch(r'(?:\w+::)*(\w+)(?:\.|::)\w+', a)
        if m and m.group(1) in ENUMS: fam.setdefault(m.group(1), []).append(z3.Int(a))
        if re.fullmatch(r'Some\(.*\)', a): out.append(z3.Int(a) != 0)
    return out + [z3.Distinct(v) for v in fam.values() if len(v) > 1]
