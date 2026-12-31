"""Expression and statement semantics for the executor in sx.py."""
import re
from sx import Core, St, V, Arr, Opt, Tup, Unk, UNIT, T, F, B, CT, JT, ALLOC, FREE, MOVE, PURE
from z3 import *
import src
from front import Unsupported, parse

RES = dict(acquireArrayRawData=('#pin', 1), releaseArrayRawData=('#pin', -1), mallocCString=('#mem', 1), malloc=('#mem', 1), free=('#mem', -1))
VOID = re.compile(r'BIO_set_data$|_set_bio$')


class Ex(Core):
    def ev(self, e, st):
        if st is None:
            return None, UNIT
        f = getattr(self, 'e_' + e[0], None)
        if not f:
            raise Unsupported('node ' + str(e[0]))
        return f(e, st)

    def seq(self, es, st):
        out = []
        for e in es:
            st, v = self.ev(e[2] if e[0] == 'named' else e, st)
            out.append(v)
        return st, out

    def e_num(self, e, st):
        t = e[1].replace('_', '')
        m = re.match(r'(0x[0-9a-fA-F]+|0b[01]+|\d+)(?:([ui])(\d+)|([uUlL]+))?$', t)
        if not m:
            return st, Unk('float')
        n = int(m[1], 0) if m[1][:2] in ('0x', '0b') else int(m[1])
        if m[2]:
            return st, V(B(n, int(m[3])), m[2] == 'i')
        if m[4]:
            return st, V(B(n, 64 if 'l' in m[4].lower() else 32), 'u' not in m[4].lower())
        return st, V(B(n, 64 if not self.native or n >= 2**31 else 32), True, True)

    def e_chr(self, e, st):
        t = e[1]
        b = t[1:-1] if t[0] == "'" else t[2:-1]
        esc = {'\\n': 10, '\\r': 13, '\\t': 9, '\\0': 0, "\\'": 39, '\\"': 34, '\\\\': 92, '\\b': 8, '\\f': 12, '\\v': 11}
        n = esc.get(b)
        if n is None:
            n = int(b.strip('\\ux{}'), 16) if b[:2] in ('\\u', '\\x') else ord(b[-1])
        return st, V(B(n, 8 if t[0] == 'b' else 32), self.native, not self.native and t[0] == "'")

    def e_str(self, e, st):
        if self.native:
            return st, V(B(4096 + sum(map(ord, e[1])), 64))
        s = e[1].strip('"')
        if '\\' in s or '$' in s or len(s) > 20:
            return st, Unk('str')
        a = K(BitVecSort(64), B(0, 8))
        for i, c in enumerate(s.encode()):
            a = Store(a, B(i), B(c, 8))
        return st, Arr(a, B(0), B(len(s.encode())))

    def e_id(self, e, st):
        k = e[1]
        if k in st.env:
            return st, st.env[k]
        if k in ('true', 'false') and not self.native:
            return st, V(BoolVal(k == 'true'))
        if k == 'None':
            return st, Opt(F, None)
        return st, self.root(k, st)

    def e_unit(self, e, st):
        return st, UNIT

    e_type = e_label = e_unit

    def e_opaque(self, e, st):
        return st, Unk(e[1])

    def e_range(self, e, st):
        return st, Unk('range')

    def e_tuple(self, e, st):
        st, v = self.seq(e[1], st)
        return st, Tup(v)

    def e_list(self, e, st):
        st, v = self.seq(e[1], st)
        return st, Unk('list') if v else Arr(K(BitVecSort(64), B(0, 8)), B(0), B(0))

    def e_mem(self, e, st):
        p = self.path(e)
        if p and p in st.env:
            return st, st.env[p]
        if e[1][0] == 'id' and e[1][1] in JT and e[2] in ('Max', 'Min'):
            w, s = JT[e[1][1]]
            return st, V(B((2**(w - 1) - 1 if s else 2**w - 1) if e[2] == 'Max' else (-2**(w - 1) if s else 0), w), s)
        st, b = self.ev(e[1], st)
        if st is not None and isinstance(b, Arr) and e[2] in ('size', 'length'):
            return st, V(b.n)
        return st, (self.root(p, st) if st is not None and p else Unk('fld'))

    def e_optmem(self, e, st):
        st, _ = self.ev(e[1], st)
        return st, Unk('opt')

    def e_arrow(self, e, st):
        st, b = self.ev(e[1], st)
        if st is None:
            return st, UNIT
        p = self.path(e)
        self.deref(b, st, str(p))
        return st, (st.env[p] if p in st.env else self.root(p, st)) if p else Unk('fld')

    def e_idx(self, e, st):
        st, a = self.ev(e[1], st)
        if st is None:
            return st, UNIT
        if e[2][0] == 'range':
            _, lo, hi, op = e[2]
            st, l = self.ev(lo, st) if lo else (st, V(B(0)))
            st, h = self.ev(hi, st) if hi else (st, None)
            if st is None or not isinstance(a, Arr):
                return st, Unk('slice')
            l = self.conv(l, 64, True).e
            h = a.n if h is None else self.conv(h, 64, True).e + (1 if op == '..=' else 0)
            self.obl('index', st, Not(And(l >= 0, l <= h, h <= a.n)), 'slice')
            return st, Arr(a.a, a.off + l, h - l, a.ew, a.es)
        st, i = self.ev(e[2], st)
        if st is None:
            return st, UNIT
        i = self.conv(i, 64, True).e
        if isinstance(a, Arr):
            self.obl('index', st, Not(And(i >= 0, i < a.n)), 'index')
            return st, a.at(i)
        if self.native:
            self.deref(a, st, 'index')
            self.heap(a, i + 1, st, 'index')
        return st, Unk('elem')

    def e_cast(self, e, st):
        st, v = self.ev(e[2], st)
        t = ' '.join(w for w in e[1].split() if w not in ('const', 'volatile', 'struct'))
        return st, (self.conv(v, *CT[t]) if st is not None and t in CT else v)

    def e_un(self, e, st):
        if e[1] == '&':
            if e[2][0] == 'idx':
                st, _ = self.ev(e[2][1], st)
            return st, Unk('addr')
        st, v = self.ev(e[2], st)
        if st is None:
            return st, UNIT
        if e[1] == '!' and not self.native and isinstance(v, V) and not is_bool(v.e):
            return st, V(~v.e, v.s)
        if e[1] == '!':
            return st, V(Not(self.bool(v)))
        if e[1] == '*':
            self.deref(v, st, 'deref')
            return st, Unk('load')
        v = self.num(v)
        if e[1] == '-':
            if not v.lit and not self.native:
                self.obl('overflow', st, v.e == B(1 << (v.e.size() - 1), v.e.size()), 'neg')
            return st, V(simplify(-v.e) if v.lit else -v.e, v.s, v.lit)
        return st, V(~v.e, v.s) if e[1] == '~' else v

    def e_inc(self, e, st):
        old = self.ev(e[2], st)[1]
        st, new = self.e_assign(('assign', '+=' if e[1] == '++' else '-=', e[2], ('num', '1')), st)
        return st, new if e[3] else old

    def e_bin(self, e, st):
        op = e[1]
        st, a = self.ev(e[2], st)
        if st is None:
            return st, UNIT
        if op in ('&&', '||'):
            c = self.bool(a)
            go = c if op == '&&' else Not(c)
            r, b = self.ev(e[3], st.copy(go))
            if r is None:
                return st.copy(Not(go)), V(BoolVal(op == '||'))
            s, _ = self.join(go, r, st.copy(Not(go)))
            return s, V(And(c, self.bool(b)) if op == '&&' else Or(c, self.bool(b)))
        if op == '??':
            some, v = (a.some, a.v) if isinstance(a, Opt) else (self.fb('some'), Unk('optval'))
            r, b = self.ev(e[3], st.copy(Not(some)))
            if r is None:
                return st.copy(some), v if v is not None else UNIT
            return self.join(some, st.copy(some), r, v if v is not None else b, b)
        if op in ('is', 'as', '|>', '~>'):
            return st, V(self.fb('is')) if op == 'is' else Unk(op)
        st, b = self.ev(e[3], st)
        return (st, self.arith(op, a, b, st)) if st is not None else (st, UNIT)

    def e_decl(self, e, st):
        _, n, ty, i = e
        self.locals.add(n)
        self.kinds[n] = ty
        if i and i[0] == 'arr':
            st.env[n] = Unk('buf')
            return st, UNIT
        st, v = self.ev(i, st) if i else (st, Unk(n))
        if st is None:
            return st, UNIT
        if i and not ty and isinstance(v, V) and v.lit and not is_bool(v.e):
            v = self.conv(v, 64, True)
        st.env[n] = self.typed(v, ty) if ty else v
        return st, UNIT

    def e_decltup(self, e, st):
        st, v = self.ev(e[2], st)
        for i, n in enumerate(e[1]):
            self.locals.add(n)
            if st is not None:
                st.env[n] = v.v[i] if isinstance(v, Tup) and i < len(v.v) else Unk(n)
        return st, UNIT

    def e_assign(self, e, st):
        _, op, l, r = e
        st, v = self.ev(r, st)
        if st is None:
            return st, UNIT
        if op != '=':
            st, o = self.ev(l, st)
            v = V((And if op == '&&=' else Or)(self.bool(o), self.bool(v))) if op in ('&&=', '||=') else self.arith(op[:-1], o, v, st)
        p = self.path(l)
        if l[0] == 'arrow':
            st, b = self.ev(l[1], st)
            self.deref(b, st, 'store')
        if p:
            o = st.env.get(p)
            if isinstance(o, V) and isinstance(v, (V, Unk)) and not is_bool(o.e):
                v = self.conv(v, o.e.size(), o.s)
            elif self.kinds.get(p):
                v = self.typed(v, self.kinds[p])
            st.env[p] = v
            if p not in self.locals or l[0] != 'id':
                self.escape(v, st)
            return st, v
        if l[0] == 'idx':
            st, a = self.ev(l[1], st)
            if l[2][0] != 'range':
                st, i = self.ev(l[2], st)
                j = self.conv(i, 64, True).e
                if isinstance(a, Arr):
                    self.obl('index', st, Not(And(j >= 0, j < a.n)), 'store')
                    q = self.path(l[1])
                    if q:
                        st.env[q] = Arr(Store(a.a, a.off + j, self.conv(v, a.ew, a.es).e), a.off, a.n, a.ew, a.es)
                elif self.native:
                    self.deref(a, st, 'store')
                    self.heap(a, j + 1, st, 'store')
        else:
            st, _ = self.ev(l, st)
        self.escape(v, st)
        return st, v

    def e_call(self, e, st):
        f = e[1]
        name = f[1] if f[0] == 'id' else f[2] if f[0] in ('mem', 'arrow', 'optmem') else ''
        if name in self.calls:
            recv = None
            if f[0] == 'mem':
                st, recv = self.ev(f[1], st)
            st, a = self.seq(e[2], st)
            return (None, UNIT) if st is None else self.calls[name](self, st, a, recv)
        if not self.native and f[0] == 'id' and name in JT and len(e[2]) == 1:
            st, v = self.ev(e[2][0], st)
            v = self.num(v)
            w, s = JT[name]
            r = self.conv(v, w, s)
            if st is not None and not v.lit and not self.wrap and (v.e.size() > w or v.s != s):
                x = lambda q: SignExt(80 - q.e.size(), q.e) if q.s else ZeroExt(80 - q.e.size(), q.e)
                self.obl('overflow', st, x(v) != x(r), 'conv ' + name)
            return st, r
        if name in self.inline and (f[0] == 'id' or f[0] == 'mem' and f[1] == ('id', 'this')):
            return self.call_inline(name, e, st)
        if not self.native and name == 'Some' and len(e[2]) == 1:
            st, v = self.ev(e[2][0], st)
            return st, Opt(T, v)
        if f[0] == 'mem':
            st, recv = self.ev(f[1], st)
            if name == 'isEmpty' and isinstance(recv, Arr):
                return st, V(recv.n == 0)
            if name in ('isSome', 'isNone') and isinstance(recv, Opt):
                return st, V(recv.some if name == 'isSome' else Not(recv.some))
            if name == 'rawData' and isinstance(recv, Arr):
                return st, recv
            if name == 'isAsciiNumberOrLetter' and isinstance(recv, V):
                x = recv.e
                return st, V(Or(And(UGE(x, 48), ULE(x, 57)), And(UGE(x, 65), ULE(x, 90)), And(UGE(x, 97), ULE(x, 122))))
        elif f[0] != 'id':
            st, _ = self.ev(f, st)
        st, a = self.seq(e[2], st)
        if st is None:
            return st, UNIT
        if name in ('lock', 'unlock') and f[0] == 'mem' and not a:
            k = self.path(f[1]) or '?'
            d = st.lock.get(k, B(0, 8))
            if name == 'unlock':
                self.obl('lock', st, d == 0, 'unlock ' + k)
            else:
                st.ep = next(self.n)
            st.lock[k] = d + (1 if name == 'lock' else -1)
            return st, UNIT
        if not self.native and name in RES:
            k, d = RES[name]
            c = st.lock.get(k, B(0, 8))
            if d < 0:
                self.obl('res', st, c == 0, name)
            st.lock[k] = c + d
            return st, Unk(name)
        n = re.sub(r'^DYN_', '', name) if self.native else name
        r = Unk(n)
        if self.native:
            xs = [self.num(v).e if isinstance(v, (V, Unk)) else None for v in a]
            hit = lambda x: [k for k in self.sites if x is not None and x.size() == 64 and self.mentions(x, k)]
            if FREE.search(n) and a:
                for k in hit(xs[0]):
                    g = xs[0] == B(k)
                    self.obl('df', st, And(g, st.freed.get(k, F)), n)
                    st.live[k] = And(st.live.get(k, F), Not(g))
                    st.freed[k] = Or(st.freed.get(k, F), g)
                return st, UNIT
            for x in xs:
                for k in hit(x):
                    self.obl('uaf', st, And(x == B(k), st.freed.get(k, F)), n)
            if n in ('memcpy', 'memset', 'memmove') and len(a) == 3:
                for v in a[:1 if n == 'memset' else 2]:
                    self.deref(v, st, n)
                    self.heap(v, self.conv(a[2], 64, False).e, st, n)
                return st, a[0]
            if ALLOC.search(n):
                size = self.conv(a[0], 64, False).e if re.search('malloc|zalloc', n) and a else None
                return st, self.alloc(n, st, size)
            if MOVE.search(n):
                r = V(self.fresh(n, 32))
                for v in a[1:]:
                    self.escape(v, st, T if VOID.search(n) else r.e > 0)
            for v in e[2]:
                if v[0] == 'un' and v[1] == '&' and v[2][0] == 'id' and v[2][1] in st.env:
                    q = v[2][1]
                    if isinstance(st.env[q], V) and hit(st.env[q].e):
                        continue
                    st.env[q] = self.typed(Unk(q), self.kinds.get(q, ''))
        if not PURE.search(n):
            st.ep = next(self.n)
            st.env = {k: v for k, v in st.env.items() if k in self.locals}
        return st, r

    def call_inline(self, name, e, st):
        if self.depth > 6:
            raise Unsupported('inline depth')
        h, b = src.text(self.repo, self.rel, src.find(self.repo, self.rel, name))
        st, a = self.seq(e[2], st)
        if st is None:
            return st, UNIT
        ps = src.params(h, self.native)
        keep, saved, loops = self.exits, dict(st.env), self.loops
        self.exits, self.loops = [], []
        for (p, ty), v in zip(ps, a):
            self.locals.add(p)
            st.env[p] = self.typed(v, ty)
        self.depth += 1
        s, v = self.ev(parse(b, self.native), st)
        self.depth -= 1
        mine, self.exits, self.loops = self.exits, keep, loops
        rs = [(s, v)] if s is not None else []
        rs += [(q, x) for k, q, x in mine if k == 'return']
        self.exits += [x for x in mine if x[0] != 'return']
        out, val = None, UNIT
        for q, x in rs:
            out, val = (q, x) if out is None else self.join(q.pc, q, out, x, val)
        if out is not None:
            for p, _ in ps:
                out.env.pop(p, None)
                if p in saved:
                    out.env[p] = saved[p]
        return out, val

    def e_expr(self, e, st):
        return self.ev(e[1], st)

    def e_block(self, e, st):
        v = UNIT
        for i, x in enumerate(e[1]):
            if x[0] == 'label':
                k = ('goto', x[1])
                for z in [z for z in self.exits if z[0] == k]:
                    st = z[1] if st is None else self.join(z[1].pc, z[1], st)[0]
                self.exits = [z for z in self.exits if z[0] != k]
            elif st is not None:
                st, v = self.ev(x, st)
        return st, v

    e_scope = e_block

    def e_goto(self, e, st):
        self.exits.append((('goto', e[1]), st, UNIT))
        return None, UNIT

    def e_if(self, e, st):
        st, c, bind = self.cond(e[1], st)
        if st is None:
            return st, UNIT
        t = st.copy(c)
        t.env.update(bind)
        a, va = self.ev(e[2], t)
        b, vb = self.ev(e[3], st.copy(Not(c))) if e[3] else (st.copy(Not(c)), UNIT)
        return self.join(c, a, b, va, vb)

    def cond(self, e, st):
        if e[0] == 'letpat':
            st, v = self.ev(e[2], st)
            if st is None:
                return st, F, {}
            c, b = self.pat(e[1], v, st)
            self.locals |= set(b)
            return st, c, b
        if e[0] == 'bin' and e[1] == '&&' and 'letpat' in (e[2][0], e[3][0]):
            st, c, b = self.cond(e[2], st)
            if st is None:
                return st, c, b
            t = st.copy(c)
            t.env.update(b)
            _, c2, b2 = self.cond(e[3], t)
            return st, And(c, c2), {**b, **b2}
        st, v = self.ev(e, st)
        return st, (self.bool(v) if st is not None else F), {}

    def pat(self, p, v, st):
        k = p[0]
        if k == 'any':
            return T, {}
        if k == 'alt':
            return Or([self.pat(q, v, st)[0] for q in p[1]]), {}
        if k == 'lit':
            return self.arith('==', v, self.ev(p[1], st)[1], st).e, {}
        if k == 'ctor' and p[1] == 'Some' and isinstance(v, Opt):
            c, b = self.pat(p[2][0], v.v if v.v is not None else Unk('x'), st)
            return And(v.some, c), b
        if k in ('ctor', 'tup'):
            b, cs = {}, [self.fb('pat')] if k == 'ctor' else []
            for i, q in enumerate(p[-1]):
                c, d = self.pat(q, v.v[i] if k == 'tup' and isinstance(v, Tup) and i < len(v.v) else Unk('pat'), st)
                cs.append(c)
                b.update(d)
            return And(cs), b
        if k == 'ptype':
            return self.fb('ty'), {p[1]: v} if p[1] else {}
        if p[1] == 'None':
            return (Not(v.some) if isinstance(v, Opt) else self.fb('none')), {}
        if '.' in p[1] or p[1][0].isupper():
            c = self.constant(p[1])
            return (self.arith('==', v, c, st).e if c is not None else self.fb('enum')), {}
        return T, {p[1]: v}

    def e_match(self, e, st):
        v = None
        if e[1] is not None:
            st, v = self.ev(e[1], st)
            if st is None:
                return st, UNIT
        out, val, rest = None, UNIT, st
        for p, g, b in e[2]:
            t = rest.copy()
            if v is None:
                c, bind = T, {}
                if p != ('any',):
                    t, x = self.ev(p, t)
                    c = self.bool(x)
            else:
                c, bind = self.pat(p, v, t)
            self.locals |= set(bind)
            t.env.update(bind)
            if g:
                c = And(c, self.bool(self.ev(g, t.copy(c))[1]))
            a, va = self.ev(b, t.copy(c))
            rest = rest.copy(Not(c))
            if a is not None:
                out, val = (a, va) if out is None else self.join(a.pc, a, out, va, val)
        return out, val

    def e_switch(self, e, st):
        st, v = self.ev(e[1], st)
        self.loops.append(([], None))
        cs = [Or([self.arith('==', v, self.ev(p, st)[1], st).e for p in ps if p is not None] or [F]) for ps, _ in e[2]]
        cur, rest = None, Not(Or(cs))
        for (ps, b), c in zip(e[2], cs):
            if None in ps:
                c, rest = Or(c, rest), F
            s = st.copy(c)
            cur = s if cur is None else self.join(s.pc, s, cur)[0]
            cur, _ = self.ev(b, cur)
        for q in self.loops.pop()[0] + [st.copy(rest)]:
            cur = q if cur is None else self.join(q.pc, q, cur)[0]
        return cur, UNIT

    def e_return(self, e, st):
        st, v = self.ev(e[1], st) if e[1] is not None else (st, UNIT)
        if st is not None:
            self.escape(v, st)
            self.exits.append(('return', st, v))
        return None, UNIT

    def e_throw(self, e, st):
        self.exits.append(('throw', st, UNIT))
        return None, UNIT

    def e_break(self, e, st):
        if not self.loops:
            raise Unsupported('break')
        self.loops[-1][0].append(st)
        return None, UNIT

    def e_continue(self, e, st):
        for l in reversed(self.loops):
            if l[1] is not None:
                l[1].append(st)
                break
        return None, UNIT

    def e_sync(self, e, st):
        return self.ev(e[2], st)

    def e_try(self, e, st):
        _, b, cs, f = e
        keep, self.exits = self.exits, []
        pre = st.copy()
        marks = [(l, len(l[0]), len(l[1] or [])) for l in self.loops]
        s, v = self.ev(b, st)
        mine, self.exits = self.exits, []
        if cs:
            mine = [x for x in mine if x[0] != 'throw']
            h = pre.copy(self.fb('exc'))
            mod = self.assigned(b)
            h.env = {k: (Unk(k) if k in mod else x) for k, x in pre.env.items() if k in self.locals}
            h.ep = next(self.n)
            for nm, cb in cs:
                h2 = h.copy(self.fb('catch'))
                self.locals.add(nm)
                h2.env[nm] = Unk('exn')
                c, w = self.ev(cb, h2)
                if c is not None:
                    s, v = self.join(c.pc, c, s, w, v) if s is not None else (c, w)
            mine += self.exits
            self.exits = []
        if f:
            s = self.ev(f, s)[0] if s is not None else None
            mine = [(k, q2, x) for k, q, x in mine for q2 in [self.ev(f, q)[0]] if q2 is not None]
            for l, i, j in marks:
                for lst, n0 in ((l[0], i), (l[1] or [], j)):
                    for z in range(n0, len(lst)):
                        lst[z] = self.ev(f, lst[z])[0] or lst[z]
        self.exits = keep + mine + self.exits
        return s, v

    def assigned(self, tree):
        """Names assigned in tree -> 1 when only incremented, -1 when only decremented, else 0."""
        out = {}

        def walk(t):
            if isinstance(t, tuple) and t:
                p = None
                if t[0] == 'assign' and not (self.native and t[2][0] == 'idx'):
                    p, up = self.path(t[2][1] if t[2][0] == 'idx' else t[2]), {'+=': 1, '-=': -1}.get(t[1], 0) * (t[3][0] == 'num')
                elif t[0] == 'inc':
                    p, up = self.path(t[2]), 1 if t[1] == '++' else -1
                elif t[0] == 'un' and t[1] == '&':
                    p, up = self.path(t[2][1] if t[2][0] == 'idx' else t[2]), 0
                if p:
                    out[p] = up if out.get(p, up) == up else 0
            if isinstance(t, (tuple, list)):
                for x in t:
                    walk(x)
        walk(tree)
        return out

    def turn(self, s, body):
        self.loops.append(([], []))
        s, _ = self.ev(body, s)
        b, k = self.loops.pop()
        for q in k:
            s = q if s is None else self.join(q.pc, q, s)[0]
        return s, b

    def iterate(self, st, test, body, step, tree):
        out = None
        if self.unroll is not None:
            for _ in range(self.unroll + 1):
                st, c, bind = test(st)
                if st is None:
                    return out, UNIT
                q = st.copy(Not(c))
                out = q if out is None else self.join(q.pc, q, out)[0]
                st = st.copy(c)
                st.env.update(bind)
                if is_false(simplify(st.pc)):
                    return out, UNIT
                st, b = self.turn(st, body)
                for q in b:
                    out = self.join(q.pc, q, out)[0]
                if st is not None and step:
                    st = step(st)
                if st is None:
                    return out, UNIT
            self.assume.append(Not(st.pc))
            return out, UNIT
        st = st.copy()
        for k, up in self.assigned(tree).items():
            o = st.env.get(k)
            if isinstance(o, V):
                n = V(self.fb(k)) if is_bool(o.e) else V(self.fresh(k, o.e.size()), o.s)
                st.env[k] = n
                if up and not is_bool(o.e):
                    st.pc = And(st.pc, self.arith('>=' if up > 0 else '<=', n, V(o.e, o.s), st).e)
            elif isinstance(o, Arr):
                st.env[k] = Arr(Array(f'a!{next(self.n)}', BitVecSort(64), BitVecSort(o.ew)), o.off, o.n, o.ew, o.es)
            elif o is not None:
                st.env[k] = Unk(k)
        st.env = {k: v for k, v in st.env.items() if k in self.locals}
        st.ep = next(self.n)
        base = set(st.live)
        st, c, bind = test(st)
        if st is None:
            return None, UNIT
        out = st.copy(Not(c))
        t = st.copy(c)
        t.env.update(bind)
        s, b = self.turn(t, body)
        if s is not None:
            for x in s.live:
                if x not in base:
                    self.obl('leak', s, s.live[x], 'next iteration ' + self.sites[x]['name'])
                elif s.live[x] is not st.live[x]:
                    out.live[x] = And(self.fb('lv'), out.live[x])
            for x in s.lock:
                self.obl('res' if x[0] == '#' else 'lock', s, s.lock[x] != st.lock.get(x, B(0, 8)), 'loop ' + x)
        for q in b:
            out = self.join(q.pc, q, out)[0]
        return out, UNIT

    def e_while(self, e, st):
        step = (lambda s: self.ev(e[3], s)[0]) if e[3] else None
        return self.iterate(st, lambda s: self.cond(e[1], s), e[2], step, [e[1], e[2], e[3] or ()])

    def e_do(self, e, st):
        if e[1] in (('num', '0'), ('id', 'false')):
            st, b = self.turn(st, e[2])
            for q in b:
                st = q if st is None else self.join(q.pc, q, st)[0]
            return st, UNIT
        return self.e_while(('while', ('bin', '||', ('opaque', 'first'), e[1]), e[2], None), st)

    def e_for(self, e, st):
        _, n, r, sp, w, body = e
        i = '#' + n
        self.locals |= {n, i}
        if w:
            body = ('if', w, body, None)
        st = st.copy()
        if r[0] == 'range' and r[2] is not None and sp in (None, ('un', '-', ('num', '1'))):
            st, lo = self.ev(r[1], st)
            st, hi = self.ev(r[2], st)
            if st is None:
                return st, UNIT
            lo, hi = self.pair(lo, hi)
            down, op = sp is not None, r[3]
            rel = ('>=' if op == '..=' else '>') if down else ('<=' if op == '..=' else '<')
            st.env[i] = V(lo.e, lo.s)
            if self.unroll is None:
                st.env[i] = q = V(self.fresh(n, lo.e.size()), lo.s)
                st.pc = And(st.pc, self.arith('<=' if down else '>=', q, V(lo.e, lo.s), st).e)
            d = -1 if down else 1
            test = lambda s: (s, self.arith(rel, s.env[i], V(hi.e, hi.s), s).e, {n: s.env[i]})
        else:
            st, a = self.ev(r, st)
            if st is None:
                return st, UNIT
            if not isinstance(a, Arr) or self.unroll is None:
                return self.iterate(st, lambda s: (s, self.fb('more'), {n: Unk(n)}), body, None, [body])
            st.env[i], d = V(B(0)), 1
            test = lambda s: (s, s.env[i].e < a.n, {n: a.at(s.env[i].e)})

        def step(s):
            s.env[i] = V(s.env[i].e + d, s.env[i].s)
            return s
        return self.iterate(st, test, body, step, [body])

    def run(self, tree, env):
        st = St()
        st.env = dict(env)
        self.locals |= set(env)
        s, v = self.ev(tree, st)
        if any(isinstance(k, tuple) for k, _, _ in self.exits):
            raise Unsupported('unresolved goto')
        if s is not None:
            self.escape(v, s)
            self.exits.append(('return', s, v))
        for k, q, x in self.exits:
            for i, l in q.live.items():
                self.ob.append(('leak', And(q.pc, l), f'{self.sites[i]["name"]} at {k}'))
            for i, l in q.lock.items():
                self.ob.append(('res' if i[0] == '#' else 'lock', And(q.pc, l != 0), f'{i} at {k}'))
        return self


def symbolic(name, ty, native, small=2**40):
    """A fully symbolic argument of the declared type, with its well-formedness assumption."""
    t = ' '.join(w for w in ty.split() if w not in ('const', 'static', 'struct', 'volatile'))
    if native:
        return (V(BitVec(name, CT[t][0]), CT[t][1]) if t in CT else Unk(name)), []
    if t in JT:
        return V(BitVec(name, JT[t][0]), JT[t][1]), []
    if t == 'Bool':
        return V(Bool(name)), []
    m = re.match(r'^Array<(\w+)>$', t)
    if t == 'String' or m and m[1] in JT:
        w, s = JT[m[1]] if m else (8, False)
        n = BitVec(name + '_size', 64)
        return Arr(Array(name, BitVecSort(64), BitVecSort(w)), B(0), n, w, s), [n >= 0, n <= small]
    return Unk(name), []


def auto(repo, rel, row, tree=None):
    h, b = src.text(repo, rel, row)
    native = not rel.endswith('.cj')
    ex = Ex(repo, rel, wrap='OverflowWrapping' in h)
    env = {}
    for n, t in src.params(h, native):
        env[n], p = symbolic(n, t, native)
        ex.kinds[n] = t
        ex.pre += p
    return ex.run(tree if tree is not None else parse(b, native), env)


def check(fs, ms=30000):
    s = Solver()
    s.set('timeout', ms)
    s.add(fs)
    r = s.check()
    return str(r), (s.model() if r == sat else None)


def law(ex, cls):
    bad = [f for c, f, _ in ex.ob if c == cls]
    return [*ex.pre, *ex.assume, Or(bad)] if bad else None
