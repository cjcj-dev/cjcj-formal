"""Tolerant Cangjie / C lexer and Pratt parser: source body -> statement/expression AST."""
import re

OPS = ['<<=','>>=','**=','&&=','||=','...','..=','=>','->','<-','==','!=','<=','>=','&&','||','??','**','+=','-=','*=','/=','%=',
       '&=','|=','^=','++','--','..','::','|>','~>','<:','<<']
RX = re.compile(r'(?P<ws>\s+)|(?P<lc>//[^\n]*)|(?P<num>0[xX][0-9a-fA-F_]+(?:[iu]\d+)?[uUlL]*|0b[01_]+(?:[iu]\d+)?|\d[\d_]*(?:\.\d+(?:[eE][-+]?\d+)?)?(?:[iuf]\d+)?[uUlL]*)'
                r"|(?P<rune>[rb]?'(?:\\u\{\w+\}|\\x[0-9a-fA-F]+|\\.|[^'\\\n])')|(?P<id>`[^`]+`|[^\W\d]\w*)|(?P<op>" + '|'.join(re.escape(o) for o in OPS) + r'|.)', re.S)
DIRECTIVE = re.compile(r'(?m)^[ \t]*#(?:[^\n]*\\\r?\n)*[^\n]*')


class ParseError(Exception):
    pass


def tokenize(src, native=False):
    if native:
        src = DIRECTIVE.sub(lambda m: re.sub(r'[^\n]', ' ', m[0]), src)
    out, i, n, nl = [], 0, len(src), False

    def string(i):
        if not native:
            m = re.compile(r'#+["\']').match(src, i)
            if m:
                e = src.find(m[0][-1] + '#' * (len(m[0]) - 1), m.end())
                if e < 0: raise ParseError('raw string')
                return e + len(m[0])
        q = src[i]
        if not native and src.startswith(q * 3, i): q = q * 3
        i += len(q)
        while i < n:
            if src[i] == '\\': i += 2; continue
            if src.startswith(q, i): return i + len(q)
            if not native and src.startswith('${', i):
                d, i = 1, i + 2
                while i < n and d:
                    c = src[i]
                    if c == '"': i = string(i); continue
                    d += (c == '{') - (c == '}')
                    i += 1
                continue
            i += 1
        raise ParseError('string')

    while i < n:
        if src.startswith('/*', i):
            d, j = 1, i + 2
            while d:
                m = re.compile(r'/\*|\*/').search(src, j)
                if not m: raise ParseError('comment')
                j = m.end()
                d = d - 1 if m[0] == '*/' else (d if native else d + 1)
            nl |= '\n' in src[i:j]; i = j; continue
        c = src[i]
        m = RX.match(src, i)
        k = m.lastgroup
        if k in ('ws', 'lc'):
            nl |= '\n' in m[0]; i = m.end(); continue
        if k == 'op' and (c == '"' or (c == "'" ) or (c == '#' and re.match(r'#+["\']', src[i:i + 8]))):
            j = string(i); out.append(('str', src[i:j], i, nl))
        else:
            j = m.end(); out.append((k, m[0], i, nl))
        i, nl = j, False
    if native:
        r, q = [], 0
        while q < len(out):
            if out[q][1] == 'STACK_OF' and q + 3 < len(out) and out[q + 3][1] == ')': r.append(('id', 'STACK_OF_t', out[q][2], out[q][3])); q += 4
            else: r.append(out[q]); q += 1
        out = r
    return out


BP = {'|>': 1, '~>': 1, '??': 2, '||': 3, '&&': 4, '|': 5, '^': 6, '&': 7, '==': 8, '!=': 8, '<': 9, '>': 9, '<=': 9, '>=': 9, 'is': 9, 'as': 9,
      '..': 10, '..=': 10, '<<': 11, '>>': 11, '+': 12, '-': 12, '*': 13, '/': 13, '%': 13, '**': 14}
ASSIGN = {'=', '+=', '-=', '*=', '/=', '%=', '&=', '|=', '^=', '<<=', '>>=', '**=', '&&=', '||='}
CT = set('void char int long short unsigned signed float double bool size_t ssize_t const struct uint8_t uint16_t uint32_t uint64_t int8_t int16_t int32_t int64_t uintptr_t intptr_t static enum'.split())
MODS = set('public private protected internal open sealed abstract override static mut operator unsafe const redef foreign'.split())


class P:
    def __init__(s, toks, native):
        s.t, s.i, s.c = toks, 0, native
        s.t = list(toks) + [('eof', '', toks[-1][2] + 1 if toks else 0, True)] * 3

    def w(s, k=0): return s.t[min(s.i + k, len(s.t) - 1)][1]
    def k(s, k=0): return s.t[min(s.i + k, len(s.t) - 1)][0]
    def nl(s): return s.t[s.i][3]
    def pos(s): return s.t[s.i][2]
    def isop(s, x): return s.w() == x and s.k() in ('op', 'id')

    def eat(s, x):
        if s.w() != x or s.k() == 'str': raise ParseError(f'want {x} got {s.w()!r} @{s.pos()}')
        s.i += 1

    def opt(s, x):
        if s.isop(x): s.i += 1; return True
        return False

    def skip(s):
        """Skip a balanced group at the cursor."""
        o = s.w(); c = {'(': ')', '[': ']', '{': '}'}[o]; d = 0
        while s.k() != 'eof':
            if s.k() == 'op': d += (s.w() == o) - (s.w() == c)
            s.i += 1
            if not d: return
        raise ParseError('unbalanced')

    def generic(s):
        """cursor at '<': index just past matching '>' when this is a type-argument list, else None."""
        j, d = s.i, 0
        while j < len(s.t):
            k, w = s.t[j][:2]
            if w == '<': d += 1
            elif w == '>':
                d -= 1
                if not d:
                    nx = s.t[j + 1]
                    return j + 1 if nx[1] in ('(', '.', '{', ')', ',') and not nx[3] or nx[3] else None
            elif not (k == 'id' or w in ('.', ',', '?', '(', ')', '->', '*', '::')): return None
            j += 1

    def type_(s):
        a = s.i
        while s.k() != 'eof':
            w = s.w()
            if w in ('(', '['): s.skip();
            elif w == '<':
                d = 0
                while True:
                    d += (s.w() == '<') - (s.w() == '>')
                    s.i += 1
                    if not d or s.k() == 'eof': break
            elif s.k() == 'id' or w == '?': s.i += 1
            elif w == '@': s.i += 1; continue
            elif w == '!' and s.t[s.i - 1][1].lower() == 'local': s.i += 1; break
            else: break
            if s.w() in ('.', '->'): s.i += 1; continue
            if s.t[s.i - 1][1] == '?': continue
            if s.w() in ('@', '<') or s.w() == '!' and s.t[s.i - 1][1].lower() == 'local': continue
            break
        return ''.join(x[1] for x in s.t[a:s.i])

    def block(s):
        s.eat('{'); out = []
        while not s.isop('}'):
            if s.k() == 'eof': raise ParseError('eof')
            if s.opt(';') or s.opt(','): continue
            out.append(s.stmt())
        s.i += 1
        return ('block', out)

    def body(s):
        if s.isop('{'): return s.block()
        x = s.stmt(); s.opt(';'); return ('block', [x])

    def cond(s):
        s.eat('('); c = s.expr0(); s.eat(')'); return c

    def expr0(s):
        """condition: may contain `let Pattern <- expr` conjuncts."""
        e = s.expr(0)
        return e

    def pattern(s, stops):
        a, d = s.i, 0
        names = []
        while s.k() != 'eof':
            w = s.w()
            if d == 0 and s.k() == 'op' and w in stops: break
            if d == 0 and w == 'where': break
            if s.k() == 'op': d += (w in '([{') - (w in ')]}')
            s.i += 1
        toks = s.t[a:s.i]
        for q, x in enumerate(toks):
            if x[0] == 'id' and re.match(r'`?[a-z_]', x[1]) and x[1] not in ('_', 'true', 'false', 'let', 'is') and not (q and toks[q - 1][1] == '.') \
               and not (q + 1 < len(toks) and toks[q + 1][1] in ('.', '(')): names.append(x[1])
        return (' '.join(x[1] for x in toks), names)

    def ifx(s):
        p = s.pos(); s.i += 1
        if s.c and s.w() == 'constexpr': s.i += 1
        c = s.cond(); a = s.body(); b = None
        if s.opt('else'):
            b = ('block', [s.ifx()]) if s.isop('if') else s.body()
        return ('if', c, a, b, p)

    def cdecl(s):
        """C declaration at the cursor? returns list of ('var') or None (cursor untouched on None)."""
        a = s.i; seen = 0
        while s.k() == 'id' and s.w(1) == '::' and not s.isop('return'): s.i += 2
        while s.k() == 'id' and s.w() not in ('return', 'sizeof', 'NULL', 'goto') and (s.k(1) == 'id' or s.w(1) in ('*', '&') or s.w() in CT):
            s.i += 1; seen += 1
        ptr = 0
        while s.isop('*') or s.isop('&') or s.isop('const'): ptr += s.w() == '*'; s.i += 1
        if not seen or s.k() != 'id' or s.w(1) not in ('=', ';', ',', '['):
            s.i = a; return None
        base = ' '.join(x[1] for x in s.t[a:s.i] if x[1] != '*')
        out = []
        while True:
            q = s.pos(); n = s.w(); s.i += 1; arr = False
            while s.isop('['): s.skip(); arr = True
            init = None
            if s.opt('='):
                if s.isop('{'): s.skip(); init = ('opaque', 'init')
                else: init = s.expr(1)
            out.append(('var', n, base + '*' * ptr + ('[]' if arr else ''), init, q))
            if not s.opt(','): break
            ptr = 0
            while s.isop('*'): ptr += 1; s.i += 1
        s.opt(';')
        return out

    def stmt(s):
        w, p = s.w(), s.pos()
        if s.k() == 'op':
            if w == '{' and s.c: return s.block()
            if w == '@':
                s.i += 2
                if s.isop('['): s.skip()
                if s.isop('('): s.skip()
                if s.isop('{'): return s.block()
                return s.stmt() if s.k() == 'id' else ('opaque', 'macro')
        if s.k() == 'id':
            if w in ('case', 'default') and s.c:
                while not s.isop(':'): s.i += 1
                s.i += 1; return ('label',)
            if s.c and s.k(0) == 'id' and s.w(1) == ':' : s.i += 2; return ('label',)
            if w == 'goto': s.i += 2; s.opt(';'); return ('goto',)
            if w == 'if': return s.ifx()
            if w == 'switch':
                s.i += 1; c = s.cond(); return ('switch', c, s.block())
            if w == 'while': s.i += 1; c = s.cond(); return ('while', c, s.body(), None, p)
            if w == 'do':
                s.i += 1; b = s.body(); s.eat('while'); c = s.cond(); s.opt(';'); return ('do', b, c)
            if w == 'for':
                s.i += 1; s.eat('(')
                if s.c:
                    ini = []
                    if not s.opt(';'):
                        ini = s.cdecl()
                        if ini is None:
                            ini = [s.expr(0)]
                            while s.opt(','): ini.append(s.expr(0))
                            s.eat(';')
                    c = ('id', 'true', p) if s.isop(';') else s.expr(0); s.eat(';')
                    st = []
                    while not s.isop(')'): st.append(s.expr(0)); s.opt(',')
                    s.eat(')'); return ('block', list(ini) + [('while', c, s.body(), st, p)])
                pat = s.pattern(('in',)) if False else None
                a = s.i; d = 0
                while not (s.isop('in') and d == 0):
                    d += (s.w() in ('(',)) - (s.w() in (')',)); s.i += 1
                    if s.k() == 'eof': raise ParseError('for')
                names = [x[1] for x in s.t[a:s.i] if x[0] == 'id']
                s.i += 1; it = s.expr(0); g = s.expr(0) if s.opt('where') else None
                s.eat(')'); return ('for', names, it, g, s.body(), p)
            if w in ('let', 'var') and not s.c or w == 'const' and not s.c:
                s.i += 1; q = s.i
                nm = s.pattern(('=', ':')); one = len(s.t[q:s.i]) == 1
                ty = s.type_() if s.opt(':') else ''
                e = s.expr(1) if s.opt('=') else None
                return ('var', nm[0], ty, e, p) if one else ('destruct', nm[1], e)
            if w in ('func',) or w in MODS and s.w(1) in MODS | {'func'}:
                while not s.isop('('): s.i += 1
                s.skip()
                while not s.isop('{'): s.i += 1
                s.skip(); return ('nested',)
            if s.c:
                d = s.cdecl()
                if d: return d[0] if len(d) == 1 else ('decls', d)
        e = s.expr(0); s.opt(';')
        return e

    def args(s, close):
        out = []
        while not s.isop(close):
            if s.k() == 'eof': raise ParseError('args')
            lab = None
            if not s.c and s.k() == 'id' and s.w(1) == ':' : lab = s.w(); s.i += 2
            if s.isop('inout') : s.i += 1
            if not s.c and s.isop('..') : s.i += 1; out.append((lab, ('opaque', 'range')));  s.opt(','); continue
            out.append((lab, s.expr(0)))
            if not s.isop(close): s.eat(',')
        s.i += 1
        return out

    def lam(s):
        a = s.i; s.skip(); e = s.i; toks = s.t[a + 1:e - 1]; d = 0; st = None
        for q, x in enumerate(toks):
            if x[0] == 'op':
                if x[1] == '=>' and d == 0: st = q; break
                if x[1] in '([{': d += 1
                if x[1] in ')]}': d -= 1
        asg = [toks[q][1] for q in range(len(toks) - 1) if toks[q][0] == 'id' and (toks[q + 1][1] in ASSIGN or toks[q + 1][1] in ('++', '--')) and not (q and toks[q - 1][1] in ('let', 'var', '.'))]
        return ('lam', a, asg)

    def prim(s):
        k, w, p, _ = s.t[s.i]
        if k == 'num': s.i += 1; return ('num', w, p)
        if k == 'rune': s.i += 1; return ('rune', w, p)
        if k == 'str':
            s.i += 1
            while s.c and s.k() == 'str': s.i += 1
            return ('str', w, p)
        if k == 'id':
            if w == 'if' and not s.c: return s.ifx()
            if w == 'match':
                s.i += 1; sub = s.cond() if s.isop('(') else None; s.eat('{'); cs = []
                while not s.isop('}'):
                    s.eat('case')
                    if sub is None:
                        c = s.expr(0) if not s.isop('_') else (setattr(s, 'i', s.i + 1) or ('id', 'true', p)); pat, g = ('_', []), c
                    else:
                        pat = s.pattern(('=>',)); g = s.expr(0) if s.opt('where') else None
                    s.eat('=>'); b = []
                    while not (s.isop('case') or s.isop('}')):
                        if s.opt(';'): continue
                        b.append(s.stmt())
                    cs.append((pat, g, ('block', b)))
                s.i += 1; return ('match', sub, cs, p)
            if w in ('unsafe', 'spawn', 'synchronized', 'exclave', 'quote') and not s.c and s.w(1) in ('(', '{'):
                s.i += 1
                if w == 'quote': s.skip(); return ('opaque', w)
                g = None
                if s.isop('('):
                    if w == 'spawn': s.skip()
                    else: g = s.cond()
                if w == 'spawn': s.skip(); return ('opaque', w)
                return ('sync' if w == 'synchronized' else 'do1', g, s.block())
            if w == 'try':
                s.i += 1; res = None
                if s.isop('('): s.skip(); res = True
                b = s.block(); cs = []; fin = None
                while s.isop('catch') or s.isop('handle'):
                    s.i += 1
                    if s.isop('('): s.skip()
                    cs.append(s.block())
                if s.opt('finally'): fin = s.block()
                return ('try', b, cs, fin, res)
            if w == 'return':
                s.i += 1
                e = None if s.isop('}') or s.isop(';') or s.k() == 'eof' or s.isop('case') or (s.nl() and not s.c) else s.expr(0)
                return ('ret', e, p)
            if w == 'throw': s.i += 1; return ('throw', s.expr(0))
            if w in ('break', 'continue'): s.i += 1; return (w,)
            if w == 'let' and not s.c:
                s.i += 1; pat = s.pattern(('<-', '=')); s.i += 1; return ('letp', pat, s.expr(5), p)
            if w == 'sizeof':
                s.i += 1
                if s.isop('('): s.skip()
                else: s.expr(20)
                return ('opaque', 'sizeof')
            if w in ('while', 'for', 'do', 'var', 'case', 'else', 'catch'): raise ParseError(f'unexpected {w} @{p}')
            s.i += 1; return ('id', w.strip('`'), p)
        if w == '(':
            if s.c:
                j = s.i + 1; ty = []
                while s.t[j][0] == 'id' or s.t[j][1] in ('*', '::'): ty.append(s.t[j][1]); j += 1
                nx = s.t[j + 1] if j + 1 < len(s.t) else ('eof', '')
                if ty and s.t[j][1] == ')' and (ty[-1] == '*' or any(x in CT or x.endswith('_t') for x in ty)) or \
                   ty and s.t[j][1] == ')' and len(ty) == 1 and nx[0] in ('id', 'num') :
                    s.i = j + 1; return ('cast', ' '.join(ty), s.expr(15), p)
            s.i += 1; xs = [x[1] for x in s.args(')')]
            return xs[0] if len(xs) == 1 else ('tup', xs)
        if w == '[': s.i += 1; return ('arr', s.args(']'))
        if w == '{':
            if s.c: s.skip(); return ('opaque', 'init')
            return s.lam()
        if w in ('-', '!', '~', '&', '*', '+', '++', '--'): s.i += 1; return ('un', w, s.expr(15), p)
        if w == '?': s.i += 1; return s.prim()
        if w == '@':
            s.i += 2
            if s.isop('['): s.skip()
            if s.isop('('): s.skip()
            return ('opaque', 'macro')
        if w == '.' and s.k(1) == 'id': s.i += 2; return ('opaque', 'enumdot')
        raise ParseError(f'prim {w!r} @{p}')

    def expr(s, bp):
        l = s.prim()
        while True:
            k, w, p, nl = s.t[s.i]
            if k not in ('op', 'id'): break
            if not s.c and nl and w in ('(', '[', '{', '-', '*', '&', '<', '!'): break
            if w == '.' or s.c and w == '-' and s.w(1) == '>' or w == '->' and s.c or w == '::' and s.c:
                s.i += 1
                if s.c and w == '->': l = ('mem', l, s.w(), p, '->')
                else: l = ('mem', l, s.w().strip('`'), p, '.')
                s.i += 1; continue
            if w == '@' and not s.c and s.w(1).lower() == 'local': s.i += 3 if s.w(2) == '!' else 2; continue
            if w == '?' and not s.c and s.w(1) in ('.', '(', '[', '{'):
                s.i += 1
                if s.w() == '.': s.i += 1; s.i += 1
                l = ('optchain', l); continue
            if w == '?' and s.c:
                if bp > 1: break
                s.i += 1; a = s.expr(0); s.eat(':'); b = s.expr(1)
                l = ('if', l, ('block', [a]), ('block', [b]), p); continue
            if w == '(': s.i += 1; l = ('call', l, s.args(')'), p); continue
            if w == '[': s.i += 1; l = ('idx', l, [x[1] for x in s.args(']')], p); continue
            if w == '{' and not s.c and l[0] in ('id', 'mem', 'call') and not nl:
                lm = s.lam(); l = ('call', l[1], l[2] + [(None, lm)], p) if l[0] == 'call' else ('call', l, [(None, lm)], p); continue
            if w == '<' and l[0] in ('id', 'mem'):
                g = s.generic()
                if g and (s.t[g][1] in ('(', '.', '{') and not s.t[g][3]): s.i = g; continue
            if w in ('++', '--') and not (nl and not s.c): s.i += 1; l = ('assign', w[0] + '=', l, ('num', '1', p), p); continue
            if w in ASSIGN and k == 'op':
                if bp > 1 : break
                s.i += 1; l = ('assign', w, l, s.expr(0), p); continue
            op, ln = w, 1
            if w == '>' and s.w(1) == '>' and s.t[s.i + 1][2] == p + 1:
                op, ln = '>>', 2
                if s.w(2) == '=' and s.t[s.i + 2][2] == p + 2:
                    s.i += 3; l = ('assign', '>>=', l, s.expr(0), p); continue
            if w in ('is', 'as') and s.c: break
            b = BP.get(op)
            if b is None or b <= bp: break
            s.i += ln
            if op in ('is', 'as'): l = ('is', op, l, s.type_(), p); continue
            if op in ('..', '..='):
                if s.isop(']'): l = ('range', l, None, False, p); continue
                r = s.expr(b);
                step = s.expr(b) if s.opt(':') else None
                l = ('range', l, r, op == '..=', p, step); continue
            r = s.expr(b - 1 if op in ('??', '**') else b)
            l = ('bin', op, l, r, p)
        return l
