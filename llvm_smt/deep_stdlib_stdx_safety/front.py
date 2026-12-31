"""Small parser for the C and Cangjie function bodies used by this suite. Unsupported syntax raises Unsupported."""
import re


class Unsupported(Exception):
    pass


TOK = re.compile(
    r'(?P<ws>[ \t\r]+)|(?P<nl>\n)|(?P<com>//[^\n]*|/\*.*?\*/)|(?P<pp>(?m:^)[ \t]*\#[^\n]*)'
    r'|(?P<str>[Lu]?"""(?:.|\n)*?"""|#+"(?:.|\n)*?"#+|"(?:\\.|\$\{[^}]*\}|[^"\\\n])*")'
    r"|(?P<chr>[bruL]?'(?:\\u\{[0-9a-fA-F]+\}|\\x[0-9a-fA-F]+|\\.|[^'\\\n])+')"
    r'|(?P<num>0[xX][0-9a-fA-F_]+(?:[ui]\d+|[uUlL]+)?|0b[01_]+(?:[ui]\d+)?|\d[\d_]*(?:\.\d+)?(?:[ui]\d+|[uUlLfF]+)?)'
    r'|(?P<id>[A-Za-z_]\w*|`\w+`)'
    r'|(?P<op><<=|>>=|\.\.=|&&=|\|\|=|\*\*=|\.\.\.|->|=>|<-|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||\?\?|\?\.|\+=|-=|\*=|/=|%=|&=|\|=|\^=|\.\.|\*\*|\|>|~>|[-+*/%&|^~!<>=?:;,.(){}\[\]@$#])', re.S)


def lex(text):
    out, i, nl = [], 0, False
    while i < len(text):
        m = TOK.match(text, i)
        if not m:
            raise Unsupported('lex ' + repr(text[i:i + 12]))
        i = m.end()
        k = m.lastgroup
        if k == 'nl':
            nl = True
        elif k == 'pp':
            raise Unsupported('preprocessor inside body')
        elif k in ('ws', 'com'):
            nl |= '\n' in m.group()
        else:
            out.append((k, m.group(), nl))
            nl = False
    return out


PREC = {'||': 1, '&&': 2, '|': 3, '^': 4, '&': 5, '==': 6, '!=': 6, '<': 7, '>': 7, '<=': 7, '>=': 7,
        '<<': 8, '>>': 8, '+': 9, '-': 9, '*': 10, '/': 10, '%': 10}
CJPREC = {**PREC, '??': 0.5, '..': 0.7, '..=': 0.7, 'is': 7, 'as': 7, '**': 11, '|>': 0.3, '~>': 0.3}
ASSIGN = {'=', '+=', '-=', '*=', '/=', '%=', '&=', '|=', '^=', '<<=', '>>=', '&&=', '||=', '**='}
CTYPES = set('void char int short long unsigned signed size_t ssize_t bool float double const struct FILE BIO SSL X509 BIGNUM DynMsg'.split())


class P:
    def __init__(self, text, native):
        self.t = lex(text)
        self.i = 0
        self.c = native
        self.prec = PREC if native else CJPREC

    def pk(self, k=0):
        return self.t[self.i + k][1] if self.i + k < len(self.t) else ''

    def kind(self, k=0):
        return self.t[self.i + k][0] if self.i + k < len(self.t) else ''

    def nl(self):
        return self.i < len(self.t) and self.t[self.i][2]

    def nx(self):
        v = self.pk()
        if self.i >= len(self.t):
            raise Unsupported('eof')
        self.i += 1
        return v

    def eat(self, v):
        if self.pk() == v:
            self.i += 1
            return True
        return False

    def need(self, v):
        if not self.eat(v):
            raise Unsupported(f'want {v!r} got {self.pk()!r}')

    # blocks and statements
    def block(self):
        self.need('{')
        out = []
        while self.pk() != '}':
            if self.eat(';'):
                continue
            out.append(self.stmt())
        self.need('}')
        return ('block', out)

    def body(self):
        return self.block() if self.pk() == '{' else ('block', [self.stmt()])

    def stmt(self):
        s = self.i
        x = self.cstmt() if self.c else self.cjstmt()
        return x

    def ctype(self, k=0):
        """Index just past a type at offset k, or None."""
        j, seen, base = self.i + k, 0, False
        g = lambda j: self.t[j] if j < len(self.t) else ('', '', False)
        while True:
            a, v, _ = g(j)
            if a == 'id' and (v in CTYPES or (not base and v not in ('return', 'sizeof', 'NULL', 'goto', 'case', 'else'))):
                base = base or v not in ('const', 'struct', 'static')
                j += 1
            elif v == '*' and base:
                j += 1
            else:
                break
        return j if base else None

    def cstmt(self):
        v = self.pk()
        if v == '{':
            return self.block()
        if v == 'if':
            self.nx(); self.need('('); c = self.expr(); self.need(')')
            a = self.body()
            b = self.body() if self.eat('else') else None
            return ('if', c, a, b)
        if v == 'while':
            self.nx(); self.need('('); c = self.expr(); self.need(')')
            return ('while', c, self.body(), None)
        if v == 'do':
            self.nx(); b = self.body(); self.need('while'); self.need('('); c = self.expr(); self.need(')'); self.need(';')
            return ('do', c, b)
        if v == 'for':
            self.nx(); self.need('(')
            a = ('block', []) if self.eat(';') else self.cstmt()
            c = ('id', 'true') if self.pk() == ';' else self.expr()
            self.need(';')
            st = None if self.pk() == ')' else self.expr()
            self.need(')')
            return ('scope', [a, ('while', c, self.body(), st)])
        if v == 'switch':
            self.nx(); self.need('('); c = self.expr(); self.need(')'); self.need('{')
            arms = []
            while not self.eat('}'):
                pats = []
                while self.pk() in ('case', 'default'):
                    if self.nx() == 'default':
                        pats.append(None)
                    else:
                        pats.append(self.expr())
                    self.need(':')
                if not pats:
                    raise Unsupported('switch arm')
                b = []
                while self.pk() not in ('case', 'default', '}'):
                    b.append(self.cstmt())
                arms.append((pats, ('block', b)))
            return ('switch', c, arms)
        if v == 'return':
            self.nx()
            e = None if self.pk() == ';' else self.expr()
            self.need(';')
            return ('return', e)
        if v in ('break', 'continue'):
            self.nx(); self.need(';')
            return (v,)
        if v == 'goto':
            self.nx(); n = self.nx(); self.need(';')
            return ('goto', n)
        if self.kind() == 'id' and self.pk(1) == ':' and self.pk(2) != ':':
            self.nx(); self.nx()
            return ('label', v)
        if v == ';':
            self.nx()
            return ('block', [])
        j = self.ctype()
        if self.kind() == 'id' and j and j < len(self.t):
            star = self.t[j - 1][1] == '*'
            # "T name" or "T* name": the last identifier belongs to the declarator
            nm = j if self.t[j][0] == 'id' else None
            if nm is not None and j + 1 < len(self.t) and self.t[j + 1][1] in ('=', ';', '[', ','):
                ty = ' '.join(x[1] for x in self.t[self.i:j])
                self.i = j
                out = []
                while True:
                    st = ''
                    while self.eat('*'):
                        st += '*'
                    n = self.nx()
                    if self.eat('['):
                        d = None if self.pk() == ']' else self.expr()
                        self.need(']')
                        while self.eat('['):
                            self.expr(); self.need(']')
                        if self.eat('='):
                            self.init()
                        out.append(('decl', n, ty, ('arr', d)))
                    else:
                        out.append(('decl', n, ty + st, self.init() if self.eat('=') else None))
                    if not self.eat(','):
                        break
                self.need(';')
                return ('scope', out)
        e = self.expr()
        self.need(';')
        return ('expr', e)

    def init(self):
        if self.pk() == '{':
            d = 0
            while True:
                v = self.nx()
                d += (v == '{') - (v == '}')
                if d == 0:
                    return ('opaque', 'init')
        return self.expr()

    def cjtype(self):
        out = ''
        while self.pk() in ('?',):
            out += self.nx()
        if self.pk() == '(':
            d = 0
            while True:
                v = self.nx(); out += v
                d += (v == '(') - (v == ')')
                if d == 0:
                    break
        else:
            out += self.nx()
            while self.eat('.'):
                out += '.' + self.nx()
            if self.pk() == '<':
                d = 0
                while True:
                    v = self.nx(); out += v
                    d += v.count('<') - (v.count('>') if v != '->' else 0)
                    if d <= 0:
                        break
        if self.pk() == '->':
            out += self.nx() + self.cjtype()
        return out

    def cjstmt(self):
        v = self.pk()
        if v == '@':
            self.nx(); self.nx()
            if self.pk() == '[':
                raise Unsupported('macro')
            return self.cjstmt()
        if v in ('let', 'var', 'const'):
            self.nx()
            if self.pk() == '(':
                self.nx(); ns = []
                while not self.eat(')'):
                    ns.append(self.nx()); self.eat(',')
                self.need('=')
                return ('decltup', ns, self.expr())
            n = self.nx()
            ty = self.cjtype() if self.eat(':') else ''
            return ('decl', n, ty, self.expr() if self.eat('=') else None)
        if v == 'func':
            raise Unsupported('nested func')
        if v == 'while':
            self.nx(); self.need('('); c = self.cond(); self.need(')')
            return ('while', c, self.block(), None)
        if v == 'do':
            self.nx(); b = self.block(); self.need('while'); self.need('('); c = self.expr(); self.need(')')
            return ('do', c, b)
        if v == 'for':
            self.nx(); self.need('(')
            if self.pk() == '(':
                raise Unsupported('tuple for')
            n = self.nx(); self.need('in'); r = self.expr(); st = self.expr() if self.eat(':') else None
            w = self.expr() if self.eat('where') else None
            self.need(')')
            return ('for', n, r, st, w, self.block())
        if v in ('break', 'continue'):
            self.nx()
            return (v,)
        return ('expr', self.expr())

    def cond(self):
        if self.pk() == 'let':
            self.nx(); p = self.pattern(); self.need('<-')
            e = self.expr(3)
            c = ('letpat', p, e)
            while self.eat('&&'):
                c = ('bin', '&&', c, self.cond())
            return c
        return self.expr()

    def pattern(self):
        alts = []
        while True:
            v = self.pk()
            if self.kind() == 'id' and self.pk(1) == '(' :
                n = self.nx(); self.nx(); sub = []
                while not self.eat(')'):
                    sub.append(self.pattern()); self.eat(',')
                alts.append(('ctor', n, sub))
            elif v == '(':
                self.nx(); sub = []
                while not self.eat(')'):
                    sub.append(self.pattern()); self.eat(',')
                alts.append(('tup', sub))
            elif v == '_':
                self.nx()
                if self.eat(':'):
                    alts.append(('ptype', None, self.cjtype()))
                else:
                    alts.append(('any',))
            elif self.kind() == 'id' and v not in ('true', 'false'):
                self.nx()
                while self.eat('.'):
                    v += '.' + self.nx()
                if self.eat(':'):
                    alts.append(('ptype', v, self.cjtype()))
                else:
                    alts.append(('name', v))
            else:
                alts.append(('lit', self.expr(9)))
            if not self.eat('|'):
                return alts[0] if len(alts) == 1 else ('alt', alts)

    # expressions
    def expr(self, m=0):
        a = self.unary()
        while True:
            op = self.pk()
            if not self.c and self.nl() and op in ('-', '+', '*', '&', '<') and False:
                break
            if op in ASSIGN and m == 0:
                self.nx()
                a = ('assign', op, a, self.expr())
                continue
            if self.c and op == '?' and m == 0:
                self.nx(); b = self.expr(); self.need(':')
                a = ('if', a, ('block', [('expr', b)]), ('block', [('expr', self.expr())]))
                continue
            p = self.prec.get(op)
            if p is None or p < m:
                return a
            if not self.c and self.nl() and op in ('-', '+', '*', '&'):
                return a
            self.nx()
            if op in ('is', 'as'):
                a = ('bin', op, a, ('type', self.cjtype()))
                continue
            if op in ('..', '..=') and self.pk() in (']', ')', ':'):
                a = ('range', a, None, op)
                continue
            b = self.expr(p if op == '??' else p + 0.01)
            a = ('range', a, b, op) if op in ('..', '..=') else ('bin', op, a, b)

    def unary(self):
        v = self.pk()
        if v in ('-', '!', '~', '+') or (self.c and v in ('*', '&')):
            self.nx()
            return ('un', v, self.unary())
        if self.c and v in ('++', '--'):
            self.nx()
            return ('inc', v, self.unary(), True)
        if self.c and v == '(':
            j = self.ctype(1)
            if j and self.t[j][1] == ')':
                names = [x[1] for x in self.t[self.i + 1:j]]
                nxt = self.t[j + 1] if j + 1 < len(self.t) else ('', '', 0)
                known = names[-1] == '*' or any(n in CTYPES or n.endswith('_t') for n in names)
                if known and (nxt[0] in ('id', 'num', 'str', 'chr') or nxt[1] in ('(', '*', '&', '-', '~', '!')):
                    self.i = j + 1
                    return ('cast', ' '.join(names), self.unary())
        if self.c and v == 'sizeof':
            self.nx(); d = 0; s = ''
            self.need('('); d = 1
            while d:
                w = self.nx(); d += (w == '(') - (w == ')'); s += w
            return ('opaque', 'sizeof ' + s[:-1])
        return self.postfix(self.atom())

    def args(self, end=')'):
        out = []
        while not self.eat(end):
            if not self.c and self.kind() == 'id' and self.pk(1) == ':' :
                n = self.nx(); self.nx()
                out.append(('named', n, self.expr()))
            else:
                self.eat('inout')
                out.append(self.expr())
            if not self.eat(','):
                self.need(end)
                break
        return out

    def generic(self):
        """Skip <T, U> after a name when it is followed by a call or a member access."""
        j, d = self.i, 0
        while j < len(self.t) and j < self.i + 40:
            k, v, _ = self.t[j]
            if v in ('<', '>', '>>'):
                d += {'<': 1, '>': -1, '>>': -2}[v]
            elif not (k == 'id' or v in (',', '.', '?', '(', ')', '->')):
                return
            j += 1
            if d <= 0:
                if j < len(self.t) and self.t[j][1] in ('(', '.', '{') and not self.t[j][2]:
                    self.i = j
                return

    def postfix(self, a):
        while True:
            v = self.pk()
            if not self.c and v == '<' and a[0] in ('id', 'mem'):
                k = self.i
                self.generic()
                if self.i != k:
                    continue
            if v == '(' and not (not self.c and self.nl()):
                self.nx()
                a = ('call', a, self.args())
            elif v == '[' and not (not self.c and self.nl()):
                self.nx()
                if self.eat('..'):
                    e = ('range', None, None if self.pk() == ']' else self.expr(), '..')
                elif self.eat('..='):
                    e = ('range', None, self.expr(), '..=')
                else:
                    e = self.expr()
                self.need(']')
                a = ('idx', a, e)
            elif v == '.' or v == '->' and self.c:
                self.nx()
                a = ('mem' if v == '.' else 'arrow', a, self.nx())
            elif v == '?.':
                self.nx()
                a = ('optmem', a, self.nx())
            elif v == '?' and not self.c and self.pk(1) in ('.', '('):
                self.nx()
            elif v in ('++', '--') and not self.nl():
                self.nx()
                a = ('inc', v, a, False)
            elif v == '{' and not self.c and a[0] in ('call', 'mem') and not self.nl() and self.lam():
                a = ('call', a, [self.atom()])
            else:
                return a

    def lam(self):
        d, j = 0, self.i
        while j < len(self.t):
            v = self.t[j][1]
            d += (v in '({[' and v != '') - (v in ')}]' and v != '')
            if v == '=>' and d == 1:
                return True
            if d == 0 or v in ('let', 'if', 'return', 'match', 'while', 'case'):
                return False
            j += 1
        return False

    def atom(self):
        k, v = self.kind(), self.pk()
        if k == 'num':
            self.nx()
            return ('num', v)
        if k == 'chr':
            self.nx()
            return ('chr', v)
        if k == 'str':
            self.nx()
            while self.c and self.kind() in ('str', 'id') and self.kind() == 'str':
                v = v[:-1] + self.nx()[1:]
            return ('str', v)
        if v == '(':
            self.nx()
            if self.eat(')'):
                return ('unit',)
            e = self.expr()
            if self.pk() == ',':
                es = [e]
                while self.eat(','):
                    es.append(self.expr())
                e = ('tuple', es)
            self.need(')')
            return e
        if self.c:
            if k == 'id':
                self.nx()
                return ('id', v)
            raise Unsupported('atom ' + v)
        if v == 'if':
            self.nx(); self.need('('); c = self.cond(); self.need(')')
            a = self.block()
            b = None
            if self.eat('else'):
                b = ('block', [('expr', self.atom())]) if self.pk() == 'if' else self.block()
            return ('if', c, a, b)
        if v == 'match':
            self.nx()
            s = None
            if self.eat('('):
                s = self.expr()
                if self.eat(','):
                    raise Unsupported('tuple match')
                self.need(')')
            self.need('{')
            arms = []
            while not self.eat('}'):
                self.need('case')
                p = self.expr() if s is None and self.pk() != '_' else self.pattern()
                g = self.expr() if self.eat('where') else None
                self.need('=>')
                b = []
                while self.pk() not in ('case', '}'):
                    if self.eat(';'):
                        continue
                    b.append(self.stmt())
                arms.append((p, g, ('block', b)))
            return ('match', s, arms)
        if v == 'try':
            self.nx()
            if self.pk() == '(':
                raise Unsupported('try-with-resources')
            b = self.block(); cs = []; f = None
            while self.eat('catch'):
                self.need('('); d = 1; nm = self.pk()
                while d:
                    w = self.nx(); d += (w == '(') - (w == ')')
                cs.append((nm, self.block()))
            if self.eat('finally'):
                f = self.block()
            return ('try', b, cs, f)
        if v in ('unsafe',):
            self.nx()
            return self.block()
        if v == 'synchronized':
            self.nx(); self.need('('); e = self.expr(); self.need(')')
            return ('sync', e, self.block())
        if v == 'spawn':
            self.nx()
            if self.pk() != '{':
                raise Unsupported('spawn args')
            self.skip()
            return ('opaque', 'spawn')
        if v == 'return':
            self.nx()
            e = None if self.nl() or self.pk() in ('}', ';', ')', 'case') else self.expr()
            return ('return', e)
        if v == 'throw':
            self.nx()
            return ('throw', self.expr())
        if v in ('break', 'continue'):
            self.nx()
            return (v,)
        if v == '{':
            if self.lam():
                self.skip()
                return ('opaque', 'lambda')
            self.skip()
            return ('opaque', 'lambda')
        if v == '[':
            self.nx()
            return ('list', self.args(']'))
        if v == '@':
            raise Unsupported('macro')
        if v == '?':
            self.nx()
            return self.atom()
        if k == 'id':
            self.nx()
            return ('id', v.strip('`'))
        raise Unsupported('atom ' + v)

    def skip(self):
        d = 0
        while True:
            v = self.nx()
            d += (v == '{') - (v == '}')
            if d == 0:
                return


def parse(text, native):
    p = P(text, native)
    b = p.block()
    if p.i != len(p.t):
        raise Unsupported('trailing ' + p.pk())
    return b
