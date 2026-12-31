"""Cangjie subset front end: source index (functions, types, constants) + parser to an AST."""
import os, re, functools
from paired_smt import source_root

RT = source_root('rt')
TOK = re.compile(r'''(?P<ws>[ \t\r]+|//[^\n]*|/\*.*?\*/)|(?P<nl>\n)|(?P<str>"(?:\\.|[^"\\])*")|(?P<num>0x[0-9a-fA-F_]+|\d[\d_]*)(?P<suf>[iu](?:8|16|32|64))?|(?P<id>r\#[A-Za-z_]\w*|[A-Za-z_]\w*)|(?P<op><<=|>>=|<<|<=|>=|==|!=|&&|\|\||\+=|-=|\*=|/=|\|=|&=|\^=|->|=>|<:|\.\.|[-+*/%&|^!~<>=(){}\[\].,:;?@$\#])''', re.S | re.X)

class ParseError(Exception): pass

def lex(s):
    out, i, nl = [], 0, False
    while i < len(s):
        m = TOK.match(s, i)
        if not m: raise ParseError('lex %r' % s[i:i+20])
        i = m.end()
        if m.group('ws'): continue
        if m.group('nl'): nl = True; continue
        if m.group('str'): t = ('str', m.group('str')[1:-1].replace('\\n', '\n'))
        elif m.group('num'): t = ('num', int(m.group('num').replace('_', ''), 0), m.group('suf'))
        elif m.group('id'): t = ('id', m.group('id'))
        else: t = ('op', m.group('op'))
        out.append((t, nl)); nl = False
    out.append((('eof', ''), True))
    return out

PREC = [['||'], ['&&'], ['==', '!='], ['<', '>', '<=', '>='], ['|'], ['^'], ['&'], ['<<', '>>'], ['+', '-'], ['*', '/', '%']]
GEN = {'CPointer', 'VArray', 'CFunc', 'RawPtr', 'sizeOf', 'ptrAtomicLoad'}

class Parser:
    def __init__(self, s): self.t = lex(s); self.i = 0; self.paren = 0
    def pk(self, k=0): return self.t[min(self.i + k, len(self.t) - 1)][0]
    def isop(self, o, k=0): t = self.pk(k); return t[0] == 'op' and t[1] == o
    def iskw(self, o): return self.pk() == ('id', o)
    def nl(self): return self.t[self.i][1] and not self.paren
    def nx(self): t = self.pk(); self.i += 1; return t
    def ex(self, o):
        t = self.nx()
        if t[1] != o or t[0] not in ('op', 'id'): raise ParseError('expected %s got %s' % (o, t))
    def shr(self):
        return self.isop('>') and self.isop('>', 1) and not self.t[self.i + 1][1]
    def type(self):
        if self.isop('('):
            self.nx(); a = []
            while not self.isop(')'):
                a.append(self.type())
                if self.isop(','): self.nx()
            self.nx()
            if self.isop('->'): self.nx(); return 'CFunc'
            return '(' + ','.join(a) + ')'
        if self.isop('$'): self.nx(); return '$%d' % self.nx()[1]
        if self.isop('?'): self.nx(); return self.type()
        n = self.nx()[1]
        while self.isop('.'): self.nx(); n += '.' + self.nx()[1]
        if self.isop('<'):
            self.nx(); a = []
            while not self.isop('>'):
                a.append(self.type())
                if self.isop(','): self.nx()
            self.nx(); n += '<' + ','.join(a) + '>'
        if self.isop('->'): self.nx(); self.type(); return 'CFunc'
        return n
    def block(self):
        self.ex('{'); sv, self.paren = self.paren, 0; b = []
        while not self.isop('}'):
            if self.isop(';'): self.nx(); continue
            b.append(self.stmt())
        self.nx(); self.paren = sv
        return ('block', b)
    def cond(self):
        self.ex('('); self.paren += 1; c = self.expr(); self.paren -= 1; self.ex(')'); return c
    def stmt(self):
        t = self.pk()
        if t in (('id', 'let'), ('id', 'var')):
            self.nx()
            if self.isop('('):
                self.nx(); ns = []
                while not self.isop(')'):
                    ns.append(self.nx()[1])
                    if self.isop(','): self.nx()
                self.nx(); pat = tuple(ns)
            else: pat = self.nx()[1]
            ty = None
            if self.isop(':'): self.nx(); ty = self.type()
            e = None
            if self.isop('='): self.nx(); e = self.expr()
            return ('let', pat, ty, e)
        if t == ('id', 'while'):
            self.nx(); c = self.cond(); return ('while', c, self.block())
        if t == ('id', 'return'):
            self.nx()
            return ('ret', None if (self.nl() or self.isop('}')) else self.expr())
        if t == ('id', 'break'): self.nx(); return ('break',)
        if t == ('id', 'continue'): self.nx(); return ('continue',)
        e = self.expr()
        k = self.pk()
        if k[0] == 'op' and k[1] in ('=', '+=', '-=', '*=', '/=', '|=', '&=', '^=', '<<=', '>>=') and not self.nl():
            self.nx(); r = self.expr()
            if k[1] != '=': r = ('bin', k[1][:-1], e, r)
            return ('set', e, r)
        return ('expr', e)
    def expr(self, lv=0):
        if lv == len(PREC): return self.unary()
        a = self.expr(lv + 1)
        while True:
            t = self.pk(); op = t[1] if t[0] == 'op' else None
            if op == '>' and self.shr(): op = '>>'
            if op not in PREC[lv]: return a
            if self.nl() and op in ('-', '*', '&', '<'): return a
            self.nx()
            if op == '>>': self.nx()
            a = ('bin', op, a, self.expr(lv + 1))
    def unary(self):
        if self.isop('!'): self.nx(); return ('un', '!', self.unary())
        if self.isop('-'): self.nx(); return ('un', '-', self.unary())
        return self.post(self.prim())
    def args(self):
        self.ex('('); self.paren += 1; a = []
        while not self.isop(')'):
            if self.iskw('inout'): self.nx(); a.append(('inout', self.unary()))
            else:
                if self.pk()[0] == 'id' and self.isop(':', 1): self.nx(); self.nx()
                a.append(self.expr())
            if self.isop(','): self.nx()
        self.paren -= 1; self.nx()
        return a
    def asm(self):
        self.ex('('); self.paren += 1; tpl = self.nx()[1]; ops = []
        while self.isop(','):
            self.nx(); n = self.nx()[1]
            if n in ('options', 'clobber_abi'):
                o = self.args(); ops.append((n, None, o)); continue
            self.ex('='); d = self.nx()[1]; self.ex('('); r = self.nx()[1]; self.ex(')'); ops.append((n, d + ':' + r, self.expr()))
        self.paren -= 1; self.ex(')')
        return ('asm', tpl, ops)
    def prim(self):
        t = self.pk()
        if t[0] == 'num': self.nx(); return ('int', t[1], t[2])
        if t[0] == 'str': self.nx(); return ('str', t[1])
        if t == ('op', '('):
            self.nx(); self.paren += 1; a = []
            while not self.isop(')'):
                a.append(self.expr())
                if self.isop(','): self.nx()
            self.paren -= 1; self.nx()
            return a[0] if len(a) == 1 else ('tuple', a)
        if t == ('op', '['):
            self.nx(); self.paren += 1; a = []
            while not self.isop(']'):
                a.append(self.expr())
                if self.isop(','): self.nx()
            self.paren -= 1; self.nx()
            return ('arr', a)
        if t[0] != 'id': raise ParseError('prim %s' % (t,))
        n = t[1]; self.nx()
        if n == 'unsafe': return self.block()
        if n == 'if':
            c = self.cond(); a = self.block(); b = None
            if self.iskw('else'):
                self.nx(); b = self.prim() if self.iskw('if') else self.block()
            return ('if', c, a, b)
        if n in ('true', 'false'): return ('bool', n == 'true')
        if n == 'asm': return self.asm()
        ta = None
        if n in GEN and self.isop('<'):
            self.i -= 1; ty = self.type(); return ('ty', ty)
        return ('id', n)
    def post(self, e):
        while True:
            if self.isop('(') and not self.nl(): e = ('call', e, self.args())
            elif self.isop('[') and not self.nl():
                self.nx(); self.paren += 1; i = self.expr(); self.paren -= 1; self.ex(']'); e = ('idx', e, i)
            elif self.isop('.'): self.nx(); e = ('mem', e, self.nx()[1])
            else: return e

FN = re.compile(r'^[ \t]*(?:(?:public|private|protected|internal|static|mut|unsafe|foreign|open|override|operator)\s+)*(?:func\s+(\w+)|(init))\s*(?:<[^(\n]*>)?\s*\(', re.M)
TY = re.compile(r'^[ \t]*(?:(?:public|private|internal|open|abstract|sealed)\s+)*(?:struct|class|extend)\s+(\w+)[^\n{]*\{', re.M)
CO = re.compile(r'^[ \t]*(?:(?:public|private|internal|static|protected)\s+)*(?:const|let)\s+([A-Z][A-Z0-9_]*)\s*(?::\s*([\w<>]+))?\s*=\s*', re.M)

def mask(s):
    """Blank comments and strings, keep offsets."""
    return re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"', lambda m: re.sub(r'[^\n]', ' ', m.group(0)), s, flags=re.S)

def close(m, i, a='{', b='}'):
    d = 0
    for k in range(i, len(m)):
        if m[k] == a: d += 1
        elif m[k] == b:
            d -= 1
            if d == 0: return k
    raise ParseError('unbalanced')

class File:
    def __init__(self, rel):
        self.rel = rel; self.src = open(os.path.join(RT, 'packages', rel)).read(); self.m = mask(self.src)
        self.types = [(x.group(1), x.end() - 1, close(self.m, x.end() - 1)) for x in TY.finditer(self.m)]
        self.fns = []
        for x in FN.finditer(self.m):
            nm = x.group(1) or 'init'; p = close(self.m, x.end() - 1, '(', ')')
            cls = next((t for t, a, b in reversed(self.types) if a < x.start() < b), None)
            line = self.src.count('\n', 0, self.m.index('func' if x.group(1) else 'init', x.start())) + 1
            q = p + 1
            while q < len(self.m) and self.m[q] not in '{\n': q += 1
            if q < len(self.m) and self.m[q] == '\n':
                r = re.compile(r'\s*\{').match(self.m, q)
                q = r.end() - 1 if r else q
            body = None
            if q < len(self.m) and self.m[q] == '{': body = (q, close(self.m, q) + 1)
            self.fns.append(Fn(self, nm, cls, line, (x.end() - 1, p + 1), body, self.src[p + 1:q].strip().lstrip(':').strip()))

class Fn:
    def __init__(self, f, name, cls, line, ps, body, ret):
        self.f, self.name, self.cls, self.line, self.ps, self.body, self.ret = f, name, cls, line, ps, body, ret.split(' where ')[0]
    def text(self): return self.f.src[self.body[0]:self.body[1]]
    @functools.cached_property
    def params(self):
        p = Parser(self.f.src[self.ps[0]:self.ps[1]]); p.nx(); out = []
        while not p.isop(')'):
            n = p.nx()[1]
            if p.isop('!'): p.nx()
            p.ex(':'); out.append((n, p.type()))
            if p.isop('='): p.nx(); p.expr()
            if p.isop(','): p.nx()
        return out
    @functools.cached_property
    def ast(self): return Parser(self.text()).block()
    def key(self): return '%s:%d' % (self.f.rel, self.line)

class Src:
    def __init__(self):
        self.files = {}; self.names = {}; self.consts = {}; self.structs = {}
        base = os.path.join(RT, 'packages')
        for d, _, fs in os.walk(base):
            if '/tests' in d or '/bench' in d: continue
            for f in fs:
                if not f.endswith('.cj') or f.endswith('_test.cj'): continue
                rel = os.path.relpath(os.path.join(d, f), base); s = open(os.path.join(d, f)).read()
                self.files[rel] = s
        for rel, s in self.files.items():
            for x in FN.finditer(s): self.names.setdefault(x.group(1) or 'init', set()).add(rel)
            for x in CO.finditer(s): self.consts.setdefault(x.group(1), []).append((rel, x.group(2), x.end()))
            for x in TY.finditer(s): self.structs.setdefault(x.group(1), []).append(rel)
    @functools.lru_cache(None)
    def file(self, rel): return File(rel)
    def rank(self, rel, near): return (rel != near, rel.split('/')[0] != near.split('/')[0], rel)
    @functools.lru_cache(None)
    def find(self, name, near, cls=None):
        for rel in sorted(self.names.get(name, ()), key=lambda r: self.rank(r, near)):
            for f in self.file(rel).fns:
                if f.name == name and f.cls == cls and f.body: return f
    def at(self, rel, line):
        return next(f for f in self.file(rel).fns if f.line == line)
    @functools.lru_cache(None)
    def const(self, name, near):
        c = self.consts.get(name)
        if not c: return None
        rel, ty, off = min(c, key=lambda c: self.rank(c[0], near))
        return ty, Parser(self.files[rel][off:off + 400].split('\n\n')[0].split('\nconst')[0]).expr() if False else _cexpr(self.files[rel][off:off + 600]), rel
    @functools.lru_cache(None)
    def fields(self, name, near):
        rels = self.structs.get(name)
        if not rels: return None
        for rel in sorted(rels, key=lambda r: self.rank(r, near)):
            f = self.file(rel); out = []
            for t, a, b in f.types:
                if t != name: continue
                d = 0; i = a + 1; body = f.m[a + 1:b]; flat = ''
                for ch in body:
                    if ch in '{(': d += 1
                    flat += ch if d == 0 or ch == '\n' else ' '
                    if ch in '})': d -= 1
                for m in re.finditer(r'^[ \t]*(?:public |private |internal )*(?:var|let)\s+(\w+)\s*(?::\s*([\w<>,$ ]+?))?\s*(?:=\s*([^\n]+))?$', flat, re.M):
                    out.append((m.group(1), (m.group(2) or '').strip(), m.group(3)))
            if out: return out, rel
        return [], rels[0]

def _cexpr(s):
    try: return Parser(s).expr()
    except ParseError: return Parser(s.split('\n')[0]).expr()
