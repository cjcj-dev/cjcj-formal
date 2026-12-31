"""Path-sensitive symbolic executor over the Cangjie AST.

Obligations come from operations in the body. They are discharged from path conditions, let-bindings and
constants that are themselves read from source:
  div       divisor != 0                     shift    shift amount < operand width
  sub       unsigned a - b does not wrap     add      loop/counter step does not wrap
  narrow    integer conversion keeps value   bounds   0 <= i < a.size
  nonnull   dereferenced base != 0           align    offset/stride part keeps natural alignment, given an
                                                      aligned base (stated precondition)
Unknown calls, memory reads and loop-carried values are unconstrained (over-approximation).
A mutant changes one AST node and re-runs the complete extraction.
"""
import re

import z3

INT = re.compile(r'(U?)Int(8|16|32|64|Native)$')
CMP = {'<', '<=', '>', '>=', '==', '!='}
FLIP = {'<': '<=', '<=': '<', '>': '>=', '>=': '>', '==': '!=', '!=': '=='}
RAW = re.compile(r'(?:raw|wasm)(?:Read|Write)[UI](8|16|32|64)$')
PTRM = re.compile(r'to[UI](8|16|32|64)Ptr$')


class V:
    __slots__ = ('z', 'ty', 'lit')

    def __init__(s, z=None, ty=None, lit=None):
        s.z, s.ty, s.lit = z, ty, lit


class Bad(Exception):
    pass


class Ex:
    """One symbolic execution of one function. mut = {node id: kind}."""

    def __init__(s, G, pkg, file, fn, mut=None):
        s.G, s.pkg, s.file, s.fn, s.mut = G, pkg, file, fn, mut or {}
        s.pw = 32 if 'wasm' in file else 64
        s.k, s.obs, s.pc, s.depth, s.steps, s.quiet, s.inl = 0, [], [], 0, 0, 0, 0
        s.params, s.touched, s.contract = {}, set(), {}
        s.variants, s.vfacts = {}, []

    # -- values
    def w(s, ty):
        """(bit width, signed) for integers and raw pointers."""
        if not ty:
            return None
        m = INT.match(ty)
        if m:
            return (s.pw if m[2] == 'Native' else int(m[2])), not m[1]
        if ty.startswith(('CPointer', 'CFunc')):
            return s.pw, False
        return None

    def elem(s, ty):
        m = re.match(r'CPointer<(.*)>$', ty or '')
        w = m and s.w(m[1])
        return w[0] // 8 if w else 1 if m and m[1] in ('Unit', 'Bool') else None

    def fresh(s, ty, tag='v'):
        s.k += 1
        n = f'{tag}!{s.k}'
        w = s.w(ty)
        if w:
            return V(z3.BitVec(n, w[0]), ty)
        return V(z3.Bool(n) if ty == 'Bool' else None, ty)

    def to(s, v, ty):
        """Give an untyped literal or a lazily typed value the type ty."""
        if v.z is not None:
            return v
        w = s.w(ty)
        if v.lit is not None:
            if not w:
                raise Bad
            return V(z3.BitVecVal(v.lit, w[0]), ty)
        f = s.fresh(ty)
        if f.z is None:
            raise Bad
        v.z, v.ty = f.z, ty
        return v

    def bool(s, v):
        return s.to(v, 'Bool').z if v.ty in (None, 'Bool') and v.lit is None else s.fresh('Bool').z

    def pair(s, a, b):
        ty = a.ty if s.w(a.ty) else b.ty if s.w(b.ty) else 'Int64'
        a, b = s.to(a, ty), s.to(b, ty)
        if a.z.sort() != b.z.sort():
            raise Bad
        return a, b, ty

    # -- obligations
    def ob(s, kind, node, goal, txt, hyp=None):
        if not s.quiet:
            s.obs.append((kind, node[1][0], node[1][1], s.vfacts + s.pc, goal, txt, hyp))

    def leaf(s, z):
        """Leftmost non-numeral addend: the base of an address expression."""
        while z3.is_app(z) and z.decl().kind() == z3.Z3_OP_BADD:
            a, b = z.arg(0), z.arg(1)
            z = b if z3.is_bv_value(z3.simplify(a)) else a
        return z

    def access(s, z, wid, node, what, deref=True):
        """A naturally aligned access of wid bytes at address z."""
        b = s.leaf(z)
        if z3.is_bv_value(z3.simplify(b)):
            return
        n = b.sexpr() if z3.is_const(b) else ''
        if deref:
            s.ob('nonnull', node, b != 0, f'{what}: base != null')
        if wid and wid > 1 and not z.eq(b):
            W = z3.BitVecVal(wid, z.size())
            s.ob('align', node, z3.URem(z, W) == 0, f'{what}: offset keeps {wid}-byte alignment', z3.URem(b, W) == 0)
        if n in s.params and not s.inl:
            i = s.params[n]
            o = s.contract.get(i, (1, False))
            off = z3.simplify(z - b)
            ok = z3.is_bv_value(off) and off.as_long() % (wid or 1) == 0
            s.contract[i] = (max(o[0], wid or 1) if ok else o[0], o[1] or deref and n not in s.touched)

    # -- environment
    def const(s, name):
        c = s.G['consts'].get((s.pkg, name)) or s.G['consts'].get(name)
        if not c or s.depth > 8:
            return None
        here = [x for x in c if x[0] == s.file] or c
        texts = {}
        for x in here:
            texts.setdefault(x[3], x)
        if len(texts) > 1:
            return s.variant(name, list(texts.values()))
        return s.cval(here[0])

    def variant(s, name, defs):
        """A constant with several platform definitions: one symbol constrained to the set of source values."""
        if name not in s.variants:
            s.variants[name] = None
            vs = [s.cval(x) for x in defs]
            if all(v and v.z is not None and z3.is_bv(v.z) for v in vs) and len({v.ty for v in vs}) == 1:
                v = V(vs[0].z, vs[0].ty)
                if any(x.z.as_long() != v.z.as_long() for x in vs):
                    v = s.fresh(vs[0].ty, name)
                    s.vfacts.append(z3.Or([v.z == x.z for x in vs]))
                s.variants[name] = v
        return s.variants[name]

    def cval(s, d):
        s.depth += 1
        s.quiet += 1
        mut, s.mut = s.mut, {}
        try:
            v = s.ev(d[2], {})
            ty = d[1]
            v = s.to(v, ty) if ty and v.z is None else v
            if v.z is not None and z3.is_bv(v.z):
                x = z3.simplify(v.z)
                return V(x, v.ty) if z3.is_bv_value(x) else None
            return v if v.lit is not None else None
        except (Bad, z3.Z3Exception):
            return None
        finally:
            s.depth -= 1
            s.quiet -= 1
            s.mut = mut

    def key(s, e):
        if e[0] == 'var':
            return e[2]
        if e[0] == 'mem' and not e[4]:
            k = s.key(e[2])
            return k and k + '.' + e[3]
        return None

    def havoc(s, env):
        for k in [k for k in env if '.' in k or k.startswith('$g')]:
            del env[k]

    # -- expressions
    def ev(s, e, env):
        s.steps += 1
        if s.steps > 9000:
            raise RecursionError
        n = len(s.pc)
        try:
            return getattr(s, 'e_' + e[0], s.e_unk)(e, env) or V()
        except (Bad, z3.Z3Exception):
            del s.pc[n:]
            return V()

    def e_unk(s, e, env):
        return V()

    def e_havoc(s, e, env):
        """A skipped try/spawn/lambda region: forget every local it mentions."""
        s.havoc(env)
        for k in e[2] & env.keys():
            env[k] = s.fresh(env[k].ty or ('Int64' if env[k].lit is not None else None), k)
        return V()

    def e_num(s, e, env):
        n = e[2] + (1 if s.mut.get(e[1][0]) == 'inc' else 0)
        return V(z3.BitVecVal(n, s.w(e[3])[0]), e[3]) if e[3] else V(lit=n)

    def e_var(s, e, env):
        n = e[2]
        if n in env:
            return env[n]
        if n in ('true', 'false'):
            return V(z3.BoolVal(n == 'true'), 'Bool')
        c = s.const(n)
        if c:
            if s.mut.get(e[1][0]) == 'inc':
                return V(c.z + 1, c.ty) if c.z is not None else V(lit=c.lit + 1)
            return c
        g = '$g' + n
        if g not in env:
            env[g] = s.fresh(s.G['globals'].get((s.pkg, n)), n)
        return env[g]

    def e_mem(s, e, env):
        k = s.key(e)
        if k and k in env:
            return env[k]
        if e[3] in ('Max', 'Min') and e[2][0] == 'var' and s.w(e[2][2]):
            w, sg = s.w(e[2][2])
            x = ((1 << w - 1) - 1 if sg else (1 << w) - 1) if e[3] == 'Max' else (-(1 << w - 1) if sg else 0)
            return V(z3.BitVecVal(x, w), e[2][2])
        o = s.ev(e[2], env)
        if e[3] == 'raw' and o.ty == 'RawAddr' and o.z is not None:
            return V(o.z, 'UInt64')
        v = s.fresh('Int64' if e[3] == 'size' else s.G['fields'].get(e[3]), re.sub(r'\W', '_', k or e[3]))
        if e[3] == 'size':
            s.pc.append(v.z >= 0)
        if k:
            env[k] = v
        return v

    def e_un(s, e, env):
        v = s.ev(e[3], env)
        if e[2] == '!':
            return V(~v.z, v.ty) if s.w(v.ty) else V(z3.Not(s.bool(v)), 'Bool')
        if v.lit is not None:
            return V(lit=-v.lit)
        v = s.to(v, v.ty or 'Int64')
        return V(-v.z, v.ty)

    def e_bin(s, e, env):
        op, m = e[2], s.mut.get(e[1][0])
        if op in ('&&', '||'):
            a = s.bool(s.ev(e[3], env))
            n = len(s.pc)
            s.pc.append(a if op == '&&' else z3.Not(a))
            b = s.bool(s.ev(e[4], env))
            del s.pc[n:]
            if m == 'swap':
                op = '||' if op == '&&' else '&&'
            return V((z3.And if op == '&&' else z3.Or)(a, b), 'Bool')
        a, b = s.ev(e[3], env), s.ev(e[4], env)
        if op == '??':
            return V(None, b.ty)
        if a.lit is not None and b.lit is not None:
            x, y = a.lit, b.lit
            f = {'+': lambda: x + y, '-': lambda: x - y, '*': lambda: x * y, '<<': lambda: x << min(y, 256), '>>': lambda: x >> y, '|': lambda: x | y, '&': lambda: x & y, '/': lambda: x // y, '%': lambda: x % y}.get(op)
            if f and y >= 0 and (y or op not in '/%'):
                return V(lit=f())
        if op in ('<<', '>>'):
            a = s.to(a, a.ty or 'Int64')
            b = s.to(b, b.ty or 'Int64')
            w, sg = s.w(a.ty)
            s.ob('shift', e, z3.ULT(b.z, w), f'shift amount < {w}')
            bw = b.z.size()
            by = z3.ZeroExt(w - bw, b.z) if bw < w else z3.Extract(w - 1, 0, b.z)
            if m == 'swap':
                op = '>>' if op == '<<' else '<<'
            return V(a.z << by if op == '<<' else a.z >> by if sg else z3.LShR(a.z, by), a.ty)
        if op in CMP:
            if a.ty == 'Bool' or b.ty == 'Bool':
                r = s.bool(a) == s.bool(b)
                return V(r if (op == '==') != (m == 'swap') else z3.Not(r), 'Bool')
            if a.z is None and a.lit is None and b.z is None and b.lit is None:
                return s.fresh('Bool')
            a, b, ty = s.pair(a, b)
            for q in (a, b):
                q = s.leaf(q.z)
                if z3.is_const(q):
                    s.touched.add(q.sexpr())
            if m == 'swap':
                op = FLIP[op]
            sg = s.w(ty)[1]
            x, y = a.z, b.z
            r = {'==': lambda: x == y, '!=': lambda: x != y, '<': lambda: x < y if sg else z3.ULT(x, y), '<=': lambda: x <= y if sg else z3.ULE(x, y), '>': lambda: x > y if sg else z3.UGT(x, y), '>=': lambda: x >= y if sg else z3.UGE(x, y)}[op]()
            return V(r, 'Bool')
        if op in '+-' and a.ty and a.ty.startswith('CPointer'):
            el = s.elem(a.ty)
            b = s.to(b, 'Int64')
            i = z3.Extract(s.pw - 1, 0, b.z) if b.z.size() > s.pw else z3.SignExt(s.pw - b.z.size(), b.z)
            if el is None:
                return s.fresh(a.ty)
            i = i * el if el > 1 else i
            if m == 'swap':
                op = '-' if op == '+' else '+'
            return V(a.z + i if op == '+' else a.z - i, a.ty)
        a, b, ty = s.pair(a, b)
        w, sg = s.w(ty)
        x, y = a.z, b.z
        if m == 'swap':
            op = {'+': '-', '-': '+', '&': '|', '|': '&', '/': '*', '%': '/', '*': '+'}.get(op, op)
        ground = z3.is_bv_value(z3.simplify(y))
        if op in ('/', '%'):
            s.ob('div', e, y != 0, 'divisor != 0')
            if op == '/':
                return V(x / y if sg else z3.UDiv(x, y), ty)
            return V(z3.SRem(x, y) if sg else z3.URem(x, y), ty)
        if op == '-':
            if not sg:
                s.ob('sub', e, z3.UGE(x, y), 'unsigned subtraction does not wrap')
            return V(x - y, ty)
        if op == '+':
            if ground and z3.simplify(y).as_long():
                s.ob('add', e, z3.And(z3.BVAddNoOverflow(x, y, True), z3.BVAddNoUnderflow(x, y)) if sg else z3.BVAddNoOverflow(x, y, False), 'addition does not wrap')
            return V(x + y, ty)
        if op == '*':
            if ground and w < 64:
                s.ob('mul', e, z3.BVMulNoOverflow(x, y, sg), 'multiplication does not wrap')
            return V(x * y, ty)
        if op in ('&', '|', '^'):
            return V({'&': x & y, '|': x | y, '^': x ^ y}[op], ty)
        return s.fresh(ty)

    def e_tuple(s, e, env):
        for x in e[2]:
            s.ev(x, env)
        return V()

    e_list = e_tuple

    def forget(s, k, env):
        for q in (k, '$g' + k):
            if q in env:
                old = env[q]
                env[q] = s.fresh(old.ty or ('Int64' if old.lit is not None else None), re.sub(r'\W', '_', k))
        for q in [q for q in env if q.startswith(k + '.')]:
            del env[q]

    def e_inout(s, e, env):
        k = s.key(e[2])
        if k:
            s.forget(k, env)
        return V()

    def e_is(s, e, env):
        s.ev(e[2], env)
        return s.fresh('Bool')

    def e_as(s, e, env):
        s.ev(e[2], env)
        return V()

    def e_idx(s, e, env):
        o, i = s.ev(e[2], env), s.ev(e[3], env)
        k = s.key(e[2])
        if k and k + '.size' in env and e[3][0] not in ('range', 'num') and (i.z is not None or i.lit is None):
            i = s.to(i, 'Int64')
            if i.z.size() == 64:
                s.ob('bounds', e, z3.And(i.z >= 0, i.z < env[k + '.size'].z), f'0 <= index < {k}.size')
        m = re.match(r'V?Array<(.*?)(?:,\d+)?>$', o.ty or '')
        return s.fresh(m[1] if m else None)

    def e_block(s, e, env):
        return s.run(e[2], env)[0]

    def e_if(s, e, env):
        return s.branch(e, env)[0]

    e_match = e_if

    def conv(s, v, ty, node):
        """Integer constructor call T(x)."""
        w, sg = s.w(ty)
        if v.lit is not None:
            return s.to(v, ty)
        if v.z is None and v.ty is None:
            return s.fresh(ty)
        if v.z is None or not z3.is_bv(v.z):
            raise Bad
        w0, s0 = s.w(v.ty)
        x = v.z
        r = z3.Extract(w - 1, 0, x) if w < w0 else x if w == w0 else (z3.SignExt if s0 else z3.ZeroExt)(w - w0, x)
        if w < w0 or s0 != sg:
            W = max(w, w0) + 1
            a = (z3.SignExt if s0 else z3.ZeroExt)(W - w0, x)
            b = (z3.SignExt if sg else z3.ZeroExt)(W - w, r)
            s.ob('narrow', node, a == b, f'{v.ty} -> {ty} keeps the value')
        return V(r, ty)

    def e_call(s, e, env):
        f, targs = e[2], None
        if f[0] == 'gen':
            f, targs = f[2], f[3]
        if f[0] == 'mem':
            m = f[3]
            if f[2][0] == 'var' and f[2][2] == 'RawAddr' and m == 'make' and len(e[3]) == 1:
                return V(s.to(s.ev(e[3][0], env), 'UInt64').z, 'RawAddr')
            o = s.ev(f[2], env)
            args = [s.ev(a, env) for a in e[3]]
            if o.ty == 'RawAddr' and o.z is not None:
                p = PTRM.match(m)
                ty = f'CPointer<UInt{p[1]}>' if p else 'CPointer<UInt8>' if m == 'toBytePtr' else None
                if ty:
                    z = o.z if s.pw == 64 else z3.Extract(31, 0, o.z)
                    s.access(z, s.elem(ty), e, m, False)
                    return V(z, ty)
            if o.ty and o.ty.startswith('CPointer') and o.z is not None:
                if m == 'isNull':
                    if z3.is_const(s.leaf(o.z)):
                        s.touched.add(s.leaf(o.z).sexpr())
                    return V(o.z == 0, 'Bool')
                if m == 'toUIntNative':
                    return V(o.z, 'UIntNative')
                if m in ('read', 'write'):
                    el = s.elem(o.ty)
                    z = o.z
                    if len(args) > (m == 'write') and el:
                        i = s.to(args[0], 'Int64').z
                        z = z + (i if s.pw == 64 else z3.Extract(31, 0, i)) * el
                    s.access(z, el, e, f'{o.ty}.{m}')
                    if m == 'write':
                        s.havoc(env)
                    return s.fresh(o.ty[9:-1], m)
            if m not in ('toString', 'isNull', 'isErr', 'isOk'):
                s.havoc(env)
            return s.fresh(s.G['mrets'].get(m), re.sub(r'\W', '_', m))
        if f[0] != 'var':
            s.ev(f, env)
            s.havoc(env)
            return V()
        n = f[2]
        args = [s.ev(a, env) for a in e[3]]
        if s.w(n) and len(args) == 1:
            return s.conv(args[0], n, e)
        if n == 'CPointer' and targs:
            ty = f'CPointer<{targs[0]}>'
            if not args:
                return V(z3.BitVecVal(0, s.pw), ty)
            a = args[0]
            if a.z is None or not z3.is_bv(a.z) or a.z.size() != s.pw:
                return s.fresh(ty, 'ptr')
            el = s.elem(ty)
            if el and el > (s.elem(a.ty) or 1):
                s.access(a.z, el, e, f'form {ty}', False)
            return V(a.z, ty)
        if n in ('sizeOf', 'alignOf') and targs:
            x = s.w(targs[0])
            return V(z3.BitVecVal(x[0] // 8, s.pw), 'UIntNative') if x else s.fresh('UIntNative')
        fi = s.G['funcs'].get((s.pkg, n)) or s.G['funcs'].get(n)
        fi = fi if fi and len(fi) == 1 else None
        r = RAW.match(n)
        con = {0: (int(r[1]) // 8, True)} if r else s.G['contracts'].get((fi[0][0], n), {}) if fi else {}
        for i, (al, nn) in con.items():
            if i < len(args) and args[i].z is not None and z3.is_bv(args[i].z):
                s.access(args[i].z, al, e, f'arg {i} of {n}', nn)
        if not fi:
            if not r:
                s.havoc(env)
            return s.fresh(s.G['rets'].get(n), re.sub(r'\W', '_', n))
        pkg, file, ps, rt, body = fi[0]
        for i, (_, t) in enumerate(ps):
            if i < len(args) and args[i].z is None:
                try:
                    args[i] = s.to(args[i], t)
                except Bad:
                    pass
        st = body[2]
        if len(st) <= 6 and s.depth < 4 and not r and len(ps) == len(args) and all(x[0] in ('let', 'ret', 'expr') for x in st):
            sv = s.pkg, s.file, s.mut, len(s.pc), s.pw
            s.pkg, s.file, s.mut, s.pw = pkg, file, {}, 32 if 'wasm' in file else 64
            s.depth += 1
            s.quiet += 1
            s.inl += 1
            try:
                v = s.value(body, {p: a for (p, _), a in zip(ps, args)})
            finally:
                s.pkg, s.file, s.mut, _, s.pw = sv
                del s.pc[sv[3]:]
                s.depth -= 1
                s.quiet -= 1
                s.inl -= 1
            w = s.w(rt)
            if v is not None and (v.lit is not None or v.z is not None) and (w or rt in ('Bool', 'RawAddr')):
                if v.z is None:
                    v = s.to(v, rt)
                if not w or z3.is_bv(v.z) and v.z.size() == w[0]:
                    s.havoc(env)
                    return V(v.z, rt)
        s.havoc(env)
        return s.fresh(rt, re.sub(r'\W', '_', n))

    def value(s, body, env):
        """Return value of a loop-free body as nested ITEs, or None when it uses anything else."""
        for i, x in enumerate(body[2]):
            last = i == len(body[2]) - 1
            if x[0] == 'let' and isinstance(x[2], str) and x[4]:
                s.bind(x[2], s.ev(x[4], env), x[3], env)
            elif x[0] == 'ret':
                return s.ev(x[2], env) if x[2] else None
            elif x[0] == 'expr':
                y = x[2]
                if y[0] == 'if' and (last and y[4] or not last and not y[4] and y[3][2] and s.isret(y[3][2][-1])):
                    c = s.bool(s.ev(y[2], env))
                    p = s.value(y[3], dict(env))
                    q = s.value(y[4] or ('block', y[1], body[2][i + 1:]), dict(env))
                    if p is None or q is None:
                        return None
                    v = s.ite(c, p, q)
                    return v if v.z is not None else None
                if not last:
                    return None
                if y[0] == 'block':
                    return s.value(y, env)
                if y[0] == 'ret':
                    return s.ev(y[2], env) if y[2] else None
                return s.ev(y, env) if y[0] not in ('if', 'match', 'while', 'for', 'jump', 'havoc') else None
            else:
                return None
        return None

    def isret(s, x):
        return x[0] == 'ret' or x[0] == 'expr' and x[2][0] == 'ret'

    # -- statements: run returns (value of last expression, terminated)
    def assigned(s, n, out):
        if isinstance(n, (tuple, list)):
            if n and n[0] in ('assign', 'inout'):
                k = s.key(n[2])
                if k:
                    out.add(k)
            if n and n[0] == 'havoc':
                out |= n[2]
            for x in n:
                if isinstance(x, (tuple, list)):
                    s.assigned(x, out)
        return out

    def has(s, n, kind):
        if isinstance(n, (tuple, list)):
            return bool(n) and n[0] == kind or any(s.has(x, kind) for x in n if isinstance(x, (tuple, list)))
        return False

    def bind(s, name, a, ty, env):
        if a.z is None and (ty or a.lit is not None):
            try:
                a = s.to(a, ty or 'Int64')
            except Bad:
                a = s.fresh(ty, name.strip('$'))
        for q in [q for q in env if q.startswith(name + '.')]:
            del env[q]
        env[name] = a

    def run(s, sts, env):
        v = None
        for x in sts:
            v = None
            k = x[0]
            if k == 'let':
                a = s.ev(x[4], env) if x[4] else V()
                if isinstance(x[2], str):
                    s.bind(x[2], a, x[3], env)
                else:
                    st = list(x[2])
                    while st:
                        q = st.pop()
                        if isinstance(q, str):
                            s.bind(q, V(), None, env)
                        else:
                            st += q
            elif k == 'assign':
                if x[3] == '=':
                    a = s.ev(x[4], env)
                elif x[3] in ('&&=', '||='):
                    a = s.fresh('Bool')
                else:
                    a = s.ev(('bin', x[1], x[3][:-1], x[2], x[4]), env)
                if x[2][0] == 'idx':
                    s.ev(x[2], env)
                key = s.key(x[2])
                if key:
                    if key not in env and '.' not in key:
                        key = '$g' + key
                    old = env.get(key)
                    s.bind(key, a, old.ty if old else s.G['fields'].get(key.rsplit('.', 1)[-1]), env)
            elif k == 'ret':
                if x[2]:
                    s.ev(x[2], env)
                return None, True
            elif k == 'dowhile':
                s.loop(x, None, x[3], env)
            elif k == 'expr':
                y = x[2]
                if y[0] in ('ret', 'jump'):
                    if y[2]:
                        s.ev(y[2], env)
                    return None, True
                if y[0] in ('if', 'match'):
                    v, t = s.branch(y, env)
                elif y[0] == 'block':
                    v, t = s.run(y[2], env)
                elif y[0] == 'while':
                    s.loop(y, y[2], y[3], env)
                    t = y[2][0] == 'var' and y[2][2] == 'true' and not s.has(y[3], 'jump')
                elif y[0] == 'for':
                    s.forloop(y, env)
                    t = False
                else:
                    v, t = s.ev(y, env), False
                if t:
                    return None, True
        return v, False

    def scoped(s, sts, env, facts):
        n = len(s.pc)
        s.pc += facts
        v, t = s.run(sts, env)
        new = s.pc[n + len(facts):]
        del s.pc[n:]
        return v, t, new

    def ite(s, c, x, y):
        try:
            if x.z is None and y.z is None:
                if x.lit is None and y.lit is None:
                    return V()
                x, y = s.to(x, 'Int64'), s.to(y, 'Int64')
            elif x.z is None:
                x = s.to(x, y.ty)
            elif y.z is None:
                y = s.to(y, x.ty)
            return V(z3.If(c, x.z, y.z), x.ty)
        except (Bad, z3.Z3Exception):
            return V()

    def branch(s, e, env):
        if e[0] == 'match':
            return s.match(e, env)
        c = s.bool(s.ev(e[2], env))
        m = s.mut.get(e[1][0])
        g = z3.Not(c) if m == 'invert' else z3.BoolVal(True) if m == 'drop' else c
        ng = z3.BoolVal(True) if m == 'drop' else z3.Not(g)
        a, b = dict(env), dict(env)
        va, ta, fa = s.scoped(e[3][2], a, [g])
        vb, tb, fb = s.scoped(e[4][2], b, [ng]) if e[4] else (None, False, [])
        if ta and tb:
            return None, True
        if ta or tb:
            env.clear()
            env.update(b if ta else a)
            s.pc += [ng] + fb if ta else [g] + fa
            return (vb if ta else va), False
        out = {k: a[k] if a[k] is b[k] else s.ite(c, a[k], b[k]) for k in a.keys() & b.keys()}
        env.clear()
        env.update(out)
        s.pc += [z3.Implies(g, f) for f in fa] + [z3.Implies(ng, f) for f in fb]
        return (s.ite(c, va, vb) if va and vb else None), False

    def match(s, e, env):
        v = s.ev(e[2], env) if e[2] else V()
        neg, outs = [], []
        for pats, body in e[3]:
            c = z3.BoolVal(True) if pats == 'any' else None
            if pats and pats != 'any' and v.z is not None:
                try:
                    c = z3.Or([v.z == s.to(s.ev(p, env), v.ty).z for p in pats])
                except (Bad, z3.Z3Exception):
                    pass
            c = s.fresh('Bool').z if c is None else c
            en = dict(env)
            outs.append((en, s.scoped(body[2], en, neg + [c])[1]))
            neg.append(z3.Not(c))
        live = [en for en, t in outs if not t]
        if outs and not live:
            return None, True
        if live:
            keys = set.intersection(*(set(x) for x in live))
            new = {k: live[0][k] if all(x[k] is live[0][k] for x in live) else s.fresh(live[0][k].ty) for k in keys}
            env.clear()
            env.update(new)
        return None, False

    def enter(s, body, env):
        for k in sorted(s.assigned(body, set())):
            s.forget(k, env)
        s.havoc(env)

    def writes(s, n, name, out):
        if isinstance(n, (tuple, list)):
            if n and n[0] in ('assign', 'inout') and s.key(n[2]) == name:
                out.append(n)
            if n and n[0] == 'havoc' and name in n[2]:
                out.append(n)
            for x in n:
                if isinstance(x, (tuple, list)):
                    s.writes(x, name, out)
        return out

    def countdown(s, cond, body, env):
        if not (cond and cond[0] == 'bin' and cond[2] in ('>=', '>') and cond[3][0] == 'var' and cond[4][0] == 'num'):
            return None
        n = cond[3][2]
        v = env.get(n)
        ws = s.writes(body, n, [])
        if v is None or v.z is None or not (s.w(v.ty) or (0, 0))[1] or len(ws) != 1:
            return None
        w = ws[0]
        dec = w[0] == 'assign' and (w[3] == '-=' and w[4][0] == 'num' and w[4][2] == 1 or w[3] == '=' and w[4][0] == 'bin' and w[4][2] == '-' and s.key(w[4][3]) == n and w[4][4][0] == 'num' and w[4][4][2] == 1)
        return (n, v.z) if dec else None

    def loop(s, e, cond, body, env):
        down = s.countdown(cond, body, env)
        s.enter((cond, body), env)
        if down:
            s.pc.append(env[down[0]].z <= down[1])
        m = s.mut.get(e[1][0])
        inner = dict(env)
        if not cond:
            s.scoped(body[2], inner, [])
            return
        n = len(s.pc)
        c = s.bool(s.ev(cond, inner))
        size_facts = s.pc[n:]
        env.update({k: v for k, v in inner.items() if k not in env})
        s.scoped(body[2], inner, [z3.BoolVal(True) if m == 'drop' else z3.Not(c) if m == 'invert' else c])
        # The exit test sees one arbitrary state; only break-free loops export its negation.
        if not s.has(body, 'jump'):
            s.pc.append(z3.BoolVal(True) if m == 'drop' else z3.Not(c))

    def forloop(s, e, env):
        it = e[3]
        s.enter(e[5], env)
        inner, facts = dict(env), []
        s.bind(e[2], V(), None, inner) if isinstance(e[2], str) else None
        if it[0] == 'range' and isinstance(e[2], str):
            a, b = s.ev(it[3], env), s.ev(it[4], env)
            try:
                a, b, ty = s.pair(a, b)
                i = inner[e[2]] = s.fresh(ty, e[2])
                if not it[5]:
                    sg = s.w(ty)[1]
                    strict = (it[2] == '..') != (s.mut.get(it[1][0]) == 'swap')
                    facts = [a.z <= i.z if sg else z3.ULE(a.z, i.z), (i.z < b.z if sg else z3.ULT(i.z, b.z)) if strict else (i.z <= b.z if sg else z3.ULE(i.z, b.z))]
            except Bad:
                pass
        else:
            s.ev(it, env)
        s.scoped(e[5][2], inner, facts)

    def go(s):
        ps, rt, body = s.fn
        env = {}
        for i, (n, t) in enumerate(ps):
            env[n] = v = s.fresh(t, n)
            if s.w(t):
                s.params[v.z.sexpr()] = i
        s.run(body[2], env)
        return s


def nodes(n, out):
    """Mutation sites: (node id, mutation, line, description)."""
    if isinstance(n, (tuple, list)):
        if n and isinstance(n[0], str) and len(n) > 1 and isinstance(n[1], tuple) and len(n[1]) == 2 and isinstance(n[1][0], int):
            (i, ln), k = n[1], n[0]
            if k in ('if', 'while'):
                out += [(i, 'drop', ln, 'drop guard'), (i, 'invert', ln, 'invert guard')]
            elif k == 'bin' and (n[2] in CMP or n[2] in ('&&', '||', '<<', '>>', '+', '-', '&', '|', '/', '%', '*')):
                out.append((i, 'swap', ln, f'change operator {n[2]}'))
            elif k == 'range':
                out.append((i, 'swap', ln, 'off-by-one range'))
            elif k == 'num':
                out.append((i, 'inc', ln, f'constant {n[2]} -> {n[2] + 1}'))
            elif k == 'var' and n[2][:1].isupper():
                out.append((i, 'inc', ln, f'constant {n[2]} + 1'))
        for x in n:
            if isinstance(x, (tuple, list)):
                nodes(x, out)
    return out


ORDER = {'div': 0, 'shift': 1, 'bounds': 2, 'sub': 3, 'narrow': 4, 'nonnull': 5, 'add': 6, 'mul': 7, 'align': 8}


def hasvar(z):
    st, seen = [z], set()
    while st:
        x = st.pop()
        if x.get_id() in seen:
            continue
        seen.add(x.get_id())
        if z3.is_const(x) and x.decl().kind() == z3.Z3_OP_UNINTERPRETED:
            return True
        st += x.children()
    return False


def verify(G, pkg, file, fn, solver):
    """First dischargeable obligation with a killing AST mutant, plus every undischarged obligation."""
    seen, obs = {}, []
    for o in Ex(G, pkg, file, fn).go().obs:
        n = seen[o[:2]] = seen.get(o[:2], -1) + 1
        if hasvar(o[4]):
            obs.append((o, n))
    obs.sort(key=lambda x: ORDER[x[0][0]])

    def check(o, neg=True):
        solver.push()
        try:
            solver.add(*o[3])
            if o[6] is not None:
                solver.add(o[6])
            if neg:
                solver.add(z3.Not(o[4]))
            r = str(solver.check())
            return r, (str(solver.model()).replace('\n', ' ')[:300] if r == 'sat' and neg else '')
        finally:
            solver.pop()

    fails, proved, best, muts, tries = [], 0, None, None, 0
    for o, occ in obs[:60]:
        if best and ORDER[o[0]] > 4:
            break
        r, model = check(o)
        if r != 'unsat':
            fails.append((o[0], o[2], r, o[5], model, len(o[3])))
            continue
        if check(o, False)[0] != 'sat':
            continue
        proved += 1
        if best or tries > 60:
            continue
        muts = nodes(fn[2], []) if muts is None else muts
        # Sites closest above the obligation are the likely killers.
        arith = o[0] == 'nonnull'
        for m in sorted((m for m in muts if m[2] <= o[2] and not (arith and m[3].startswith('change operator') and m[3][16:] in ('<<', '>>', '+', '-', '*', '/', '%', '&', '|'))), key=lambda m: (o[2] - m[2], -m[0]))[:40]:
            tries += 1
            try:
                c = [q for q in Ex(G, pkg, file, fn, {m[0]: m[1]}).go().obs if q[:2] == o[:2]]
            except (RecursionError, z3.Z3Exception):
                continue
            if occ < len(c):
                r, model = check(c[occ])
                if r == 'sat':
                    best = dict(kind=o[0], line=o[2], text=o[5], npc=len(o[3]), mline=m[2], mtext=m[3], model=model)
                    break
    return dict(best=best, proved=proved, fails=fails, nobs=len(obs))
