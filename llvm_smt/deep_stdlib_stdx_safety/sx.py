"""Path-merging symbolic executor over front.py trees. Every branch of the body contributes to one Z3 formula.

Loops are either unrolled (bounded proofs) or cut with havoc plus the counters' monotone bounds (unbounded proofs).
Obligations are collected per law class: leak, df (double free), uaf, null, index, heap, overflow, shift, div, lock.
"""
import itertools, re
from z3 import *
import src
from front import Unsupported, parse


class V:
    def __init__(self, e, s=True, lit=False):
        self.e, self.s, self.lit = e, s, lit


class Arr:
    def __init__(self, a, off, n, ew=8, es=False):
        self.a, self.off, self.n, self.ew, self.es = a, off, n, ew, es

    def at(self, i):
        return V(Select(self.a, self.off + i), self.es)


class Opt:
    def __init__(self, some, v):
        self.some, self.v = some, v


class Tup:
    def __init__(self, v):
        self.v = v


class Unk:
    def __init__(self, why=''):
        self.why, self.n, self.b = why, None, None


UNIT = Unk('unit')
T, F = BoolVal(True), BoolVal(False)
B = lambda n, w=64: BitVecVal(n, w)
CT = {'char': (8, True), 'int': (32, True), 'unsigned': (32, False), 'unsigned int': (32, False), 'long': (64, True), 'size_t': (64, False), 'unsigned char': (8, False),
      'unsigned long': (64, False), 'int64_t': (64, True), 'int32_t': (32, True), 'uint64_t': (64, False), 'uint32_t': (32, False), 'uint8_t': (8, False), 'uint16_t': (16, False),
      'int8_t': (8, True), 'int16_t': (16, True), 'long long': (64, True), 'unsigned long long': (64, False), 'ssize_t': (64, True), 'bool': (8, False), 'short': (16, True)}
JT = {'Int64': (64, True), 'UInt64': (64, False), 'Int32': (32, True), 'UInt32': (32, False), 'Int16': (16, True), 'UInt16': (16, False), 'Int8': (8, True), 'UInt8': (8, False),
      'Byte': (8, False), 'IntNative': (64, True), 'UIntNative': (64, False), 'Rune': (32, False)}
ALLOC = re.compile(r'^(?!__atomic)\w*(_new|_new_ex|_new_null|_new_mem|_new_mem_buf|_new_from_name|_new_from_pkey|_new_id|_dup|_fetch|_malloc|_zalloc|^malloc|^calloc|^strdup|X509V3_EXT_conf_nid|^d2i_\w+|_get1_\w+|PEM_read_bio_\w+|BN_bn2hex|InitBioWithPem)$|^(malloc|calloc|strdup|d2i_\w+)$')
FREE = re.compile(r'(_free|_vfree|_free_all|_clear_free|_pop_free|_secure_free|_secure_clear_free|^free|_chain_free)$')
MOVE = re.compile(r'(_set0_\w+|_add0_\w+|_sk_push|_sk_\w+_push|_set_bio|_assign\w*|_set0|_push|_set_ex_data|_set_data|_set_app_data)$')
PURE = re.compile(r'^(isEmpty|isNull|size|strlen|length|isSome|isNone|min|max|toString|startsWith|endsWith|contains|isAscii\w*|get\w*|memcmp|checkBounds)$')
STD = {'NULL': 0, 'false': 0, 'true': 1, 'INT_MAX': 2**31 - 1, 'INT32_MAX': 2**31 - 1, 'UINT32_MAX': 2**32 - 1, 'SIZE_MAX': 2**64 - 1, 'INT64_MAX': 2**63 - 1, 'LONG_MAX': 2**63 - 1, 'EVP_MAX_MD_SIZE': 64}


class St:
    def __init__(self, pc=T):
        self.pc, self.env, self.live, self.freed, self.lock, self.ep = pc, {}, {}, {}, {}, 0

    def copy(self, c=None):
        s = St(self.pc if c is None else And(self.pc, c))
        s.env, s.live, s.freed, s.lock, s.ep = dict(self.env), dict(self.live), dict(self.freed), dict(self.lock), self.ep
        return s


class Core:
    def __init__(self, repo=None, rel=None, unroll=None, inline=(), calls=None, const=None, wrap=False):
        self.repo, self.rel, self.unroll, self.inline, self.calls, self.const = repo, rel, unroll, set(inline), calls or {}, dict(const or {})
        self.native = bool(rel) and not rel.endswith('.cj')
        self.ob, self.exits, self.loops, self.sites, self.glob, self.wrap, self.assume, self.pre = [], [], [], {}, {}, wrap, [], []
        self.locals, self.kinds, self.depth, self.n, self.memo = set(), {}, 0, itertools.count(), {}

    def fresh(self, t='u', w=64):
        return BitVec(f'{t}!{next(self.n)}', w)

    def fb(self, t='b'):
        return Bool(f'{t}!{next(self.n)}')

    def obl(self, cls, st, bad, note=''):
        self.ob.append((cls, And(st.pc, bad), note))

    def num(self, v):
        if isinstance(v, V):
            return V(If(v.e, B(1, 32), B(0, 32))) if is_bool(v.e) else v
        if isinstance(v, Unk):
            if v.n is None:
                v.n = V(self.fresh(re.sub(r'\W+', '_', v.why)[:20] or 'u'))
            return v.n
        return V(self.fresh('v'))

    def bool(self, v):
        if isinstance(v, V):
            return v.e if is_bool(v.e) else v.e != 0
        if isinstance(v, Unk):
            if self.native:
                return self.num(v).e != 0
            if v.b is None:
                v.b = self.fb('c')
            return v.b
        return self.fb('c')

    def conv(self, v, w, s):
        v = self.num(v)
        k = v.e.size()
        if isinstance(v.e, BitVecNumRef) and v.lit:
            return V(B(v.e.as_signed_long() if v.s else v.e.as_long(), w), s)
        return V(v.e if k == w else Extract(w - 1, 0, v.e) if k > w else SignExt(w - k, v.e) if v.s else ZeroExt(w - k, v.e), s)

    def pair(self, a, b):
        a, b = self.num(a), self.num(b)
        if a.lit and not b.lit and (not self.native or b.e.size() >= 32):
            return self.conv(a, b.e.size(), b.s), b
        if b.lit and not a.lit and (not self.native or a.e.size() >= 32):
            return a, self.conv(b, a.e.size(), a.s)
        w = max(a.e.size(), b.e.size(), 32 if self.native else 8)
        s = not any(not x.s and x.e.size() == w for x in (a, b))
        return self.conv(a, w, s), self.conv(b, w, s)

    def merge(self, c, a, b):
        if a is b:
            return a
        if isinstance(a, V) and isinstance(b, V):
            if is_bool(a.e) and is_bool(b.e):
                return V(If(c, a.e, b.e))
            a, b = self.pair(a, b)
            return V(If(c, a.e, b.e), a.s)
        if isinstance(a, Arr) and isinstance(b, Arr) and a.a.sort() == b.a.sort():
            return Arr(a.a if a.a is b.a else If(c, a.a, b.a), If(c, a.off, b.off), If(c, a.n, b.n), a.ew, a.es)
        if isinstance(a, Opt) and isinstance(b, Opt):
            return Opt(If(c, a.some, b.some), a.v if b.v is None else b.v if a.v is None else self.merge(c, a.v, b.v))
        if isinstance(a, Tup) and isinstance(b, Tup) and len(a.v) == len(b.v):
            return Tup([self.merge(c, x, y) for x, y in zip(a.v, b.v)])
        if isinstance(a, Opt) != isinstance(b, Opt) and not isinstance(a, Unk) and not isinstance(b, Unk):
            wrap = lambda x: x if isinstance(x, Opt) else Opt(T, x)
            return self.merge(c, wrap(a), wrap(b))
        if isinstance(a, (V, Unk)) and isinstance(b, (V, Unk)) and self.native:
            return self.merge(c, self.num(a), self.num(b))
        return Unk('phi')

    def join(self, c, a, b, va=UNIT, vb=UNIT):
        if a is None:
            return b, vb
        if b is None:
            return a, va
        s = St(Or(a.pc, b.pc))
        for k in a.env.keys() | b.env.keys():
            if k in a.env and k in b.env:
                s.env[k] = self.merge(c, a.env[k], b.env[k])
            elif k in self.locals:
                s.env[k] = a.env.get(k, b.env.get(k))
            elif a.ep == b.ep:
                s.env[k] = self.merge(c, a.env[k] if k in a.env else self.root(k, a), b.env[k] if k in b.env else self.root(k, b))
        s.ep = a.ep if a.ep == b.ep else next(self.n)
        for f in ('live', 'freed'):
            x, y = getattr(a, f), getattr(b, f)
            setattr(s, f, {k: x[k] if x.get(k) is y.get(k) else If(c, x.get(k, F), y.get(k, F)) for k in x.keys() | y.keys()})
        s.lock = {k: If(c, a.lock.get(k, B(0, 8)), b.lock.get(k, B(0, 8))) for k in a.lock.keys() | b.lock.keys()}
        return s, (va if va is vb else self.merge(c, va, vb))

    def constant(self, k):
        if k in self.const:
            return self.const[k]
        r = None
        if self.rel and re.match(r'^[A-Z_]\w+$', k):
            t, _ = src.load(self.repo, self.rel)
            m = re.search(r'#\s*define\s+%s\s+\(?(-?(?:0x[0-9a-fA-F]+|\d+))[uUlL]*\)?\s*(?:/|$)' % re.escape(k), t, re.M) if self.native else None
            j = None if self.native else re.search(r'(?:const|let)\s+%s\s*(?::\s*(\w+))?\s*=\s*(-?(?:0x[0-9a-fA-F_]+|0b[01_]+|\d[\d_]*))(?:([ui])(\d+))?\s*(?:/|$)' % re.escape(k), t, re.M)
            if m:
                r = V(B(int(m[1], 0), 32), True, True)
            elif j:
                w, s = JT.get(j[1], (int(j[4]) if j[4] else 64, j[3] != 'u'))
                r = V(B(int(j[2].replace('_', ''), 0), w), s, not j[1] and not j[4])
        if r is None and self.rel and not self.native and re.match(r'^[A-Z][A-Z0-9]*_\w+$', k):
            r = src.package_const(self.repo, self.rel, k)
            r = r and V(B(r[0], r[1]), r[2])
        if r is None and self.native and k in STD:
            r = V(B(STD[k], 64), k != 'SIZE_MAX', k != 'SIZE_MAX')
        self.const[k] = r
        return r

    def root(self, k, st):
        c = self.constant(k)
        if c is not None:
            return c
        return self.glob.setdefault((k, st.ep), Unk(k))

    def path(self, e):
        if e[0] == 'id':
            return e[1]
        if e[0] in ('mem', 'arrow'):
            p = self.path(e[1])
            return p and (e[2] if p == 'this' else p + '.' + e[2])

    def mentions(self, e, k):
        i = e.get_id(), k
        if i not in self.memo:
            seen, todo, r = set(), [e], False
            while todo:
                x = todo.pop()
                if x.get_id() in seen:
                    continue
                seen.add(x.get_id())
                if isinstance(x, BitVecNumRef):
                    r = r or x.size() == 64 and x.as_long() == k
                elif is_app(x) and x.decl().kind() == Z3_OP_ITE:
                    todo += [x.arg(1), x.arg(2)]
            self.memo[i] = r, e
        return self.memo[i][0]

    def deref(self, b, st, note):
        if not self.native or not isinstance(b, (V, Unk)):
            return
        v = self.num(b).e
        for k, s in self.sites.items():
            if v.size() == 64 and self.mentions(v, k):
                self.obl('null', st, And(v == 0, s['pc'], Not(s['ok'])), note)
                self.obl('uaf', st, And(v == B(k), st.freed.get(k, F)), note)

    def heap(self, p, n, st, note):
        """n bytes are touched starting at p."""
        if not isinstance(p, (V, Unk)):
            return
        v = self.num(p).e
        for k, s in self.sites.items():
            if s['size'] is not None and v.size() == 64 and self.mentions(v, k):
                self.obl('heap', st, And(v == B(k), UGT(n, s['size'])), note)

    def escape(self, v, st, cond=T):
        """Ownership of the object v leaves this function (stored, returned or transferred)."""
        if not isinstance(v, (V, Unk)) or not self.sites:
            return
        x = self.num(v).e
        for k in list(st.live):
            if x.size() == 64 and self.mentions(x, k):
                st.live[k] = And(st.live[k], Not(And(x == B(k), cond)))

    def alloc(self, name, st, size=None):
        k = 0x100000 + 0x1000 * len(self.sites)
        ok = Bool(f'ok_{name}_{next(self.n)}')
        self.sites[k] = dict(ok=ok, pc=st.pc, size=size, name=name)
        st.live[k] = And(st.pc, ok)
        return V(If(ok, B(k), B(0)))

    def typed(self, v, ty):
        ty = ty.strip()
        tb = (CT if self.native else JT).get(' '.join(w for w in ty.split() if w not in ('const', 'static', 'volatile')))
        if tb and isinstance(v, (V, Unk)) and not (isinstance(v, V) and is_bool(v.e) and not self.native):
            return self.conv(v, *tb)
        if ty == 'Bool' and isinstance(v, Unk):
            return V(self.bool(v))
        return v

    def arith(self, op, a, b, st):
        if op in ('==', '!='):
            neg = lambda r: V(r if op == '==' else Not(r))
            if isinstance(a, Arr) and isinstance(b, Arr):
                n = simplify(b.n)
                if isinstance(n, BitVecNumRef):
                    return neg(And(a.n == b.n, *[a.at(B(i)).e == b.at(B(i)).e for i in range(n.as_long())]))
                return V(self.fb('eq'))
            if isinstance(a, V) and isinstance(b, V) and is_bool(a.e) and is_bool(b.e):
                return neg(a.e == b.e)
            if isinstance(a, (Opt, Tup, Arr)) or isinstance(b, (Opt, Tup, Arr)):
                return V(self.fb('eq'))
        x, y = self.pair(a, b)
        s, w = x.s, x.e.size()
        cmp = {'==': lambda p, q: p == q, '!=': lambda p, q: p != q, '<': (lambda p, q: p < q) if s else ULT, '<=': (lambda p, q: p <= q) if s else ULE,
               '>': (lambda p, q: p > q) if s else UGT, '>=': (lambda p, q: p >= q) if s else UGE}
        if op in cmp:
            return V(cmp[op](x.e, y.e))
        if op in ('<<', '>>'):
            x, y = self.num(a), self.num(b)
            if x.lit and not self.native:
                x = self.conv(x, 64, True)
            if self.native and x.e.size() < 32:
                x = self.conv(x, 32, True)
            q = self.conv(y, x.e.size(), False).e
            self.obl('shift', st, UGE(q, x.e.size()), op)
            return V(x.e << q if op == '<<' else x.e >> q if x.s else LShR(x.e, q), x.s)
        lit = x.lit and y.lit
        cst = isinstance(simplify(x.e), BitVecNumRef) or isinstance(simplify(y.e), BitVecNumRef)
        if op in ('+', '-', '*') and not self.native and not self.wrap and not lit and (op != '*' or cst):
            ext = (lambda v, k: SignExt(k, v)) if s else (lambda v, k: ZeroExt(k, v))
            k = 2 if op != '*' else w
            f = {'+': lambda p, q: p + q, '-': lambda p, q: p - q, '*': lambda p, q: p * q}[op]
            self.obl('overflow', st, f(ext(x.e, k), ext(y.e, k)) != ext(f(x.e, y.e), k), op)
        if op in ('/', '%'):
            self.obl('div', st, y.e == 0, op)
            return V((x.e / y.e if s else UDiv(x.e, y.e)) if op == '/' else (SRem(x.e, y.e) if s else URem(x.e, y.e)), s)
        if op == '*' and not cst:
            return V(self.fresh('mul', w), s)
        f = {'+': lambda p, q: p + q, '-': lambda p, q: p - q, '*': lambda p, q: p * q, '&': lambda p, q: p & q, '|': lambda p, q: p | q, '^': lambda p, q: p ^ q}.get(op)
        if not f:
            return V(self.fresh('pow', w), s)
        return V(simplify(f(x.e, y.e)) if lit else f(x.e, y.e), s, lit)


from ev import Ex, symbolic, auto, check, law  # noqa: E402
