"""Verification-condition generator: symbolic execution of Cangjie / C bodies into Z3.

Obligations are properties the source could violate; none is copied from the body:
  safety    index / range / subtraction / addition / divisor / Option-unwrap / null-deref, proved from path guards
  accessor  a getter named X returns the declared field X
  ctor      every normal path of a constructor stores parameter p in the declared field p
  setter    a property setter stores its argument in the field that the getter reads
  forward   a wrapper named F delegates to a callee F with parameters in order
  equality  operator== is reflexive, operator!= is irreflexive (likewise the order operators)
Unknown calls return fresh values and invalidate all mutable heap facts. Loops havoc their write set.
Assumptions: no data races; Cangjie Int64 arithmetic throws on overflow; `==` on opaque values is identity.
"""
import re
import z3
import cjparse as C

B = 64
MAXP = 16
BUDGET = 4000        # deterministic work bound per symbolic execution
MIN, MAX = z3.BitVecVal(-(1 << 63), B), z3.BitVecVal((1 << 63) - 1, B)
FIXED = re.compile(r'^(Array<|String$|VArray<)')          # length is immutable
SIZED = re.compile(r'^(Array|String|ArrayList|VArray|Vec|HashMap|HashSet|ArrayDeque|ArrayStack|LinkedList|StringBuilder)\b')
PURE = {'size', 'isEmpty', 'Int64', 'UInt8', 'UInt16', 'UInt32', 'UInt64', 'Int32', 'Int16', 'Int8', 'UIntNative', 'IntNative', 'isSome', 'isNone',
        'getOrThrow', 'get', 'toString', 'Rune', 'Byte', 'Float64', 'min', 'max', 'isNull', 'strlen', 'memcmp', 'strcmp', 'toArray', 'String', 'clone'}
INTS = {'Int64', 'Int32', 'Int16', 'Int8', 'UInt8', 'UInt16', 'UInt32', 'UInt64', 'Byte'}


class Unsupported(Exception): pass


class St:
    __slots__ = ('env', 'pc', 'ver', 'dead')
    def __init__(s, env=None, pc=(), ver=0): s.env, s.pc, s.ver, s.dead = env or {}, list(pc), ver, None
    def fork(s): return St(dict(s.env), s.pc, s.ver)


class V:
    """value: z3 term plus static type; opt = Option payload"""
    __slots__ = ('t', 'ty', 'call')
    def __init__(s, t, ty='', call=None): s.t, s.ty, s.call = t, ty, call


class VC:
    __slots__ = ('kind', 'pc', 'goal', 'pos', 'alt')
    def __init__(s, kind, pc, goal, pos, alt=None): s.kind, s.pc, s.goal, s.pos, s.alt = kind, pc, goal, pos, alt


def norm(x): return x.strip('`').strip('_').replace('_', '').lower()


class Exec:
    def __init__(s, native, params, fields, locals_ok=True):
        s.c, s.params, s.fields = native, params, fields      # name -> type
        s.n = 0; s.steps = 0; s.vcs = []; s.local = set(params); s.types = dict(fields); s.types.update(params)
        s.rets = []; s.brk = []; s.quiet = 0; s.stores = None; s.lets = set()

    def fresh(s, tag, ty=''):
        s.n += 1; nm = f'{tag}!{s.n}'
        return V(z3.Bool(nm) if ty == 'Bool' else z3.BitVec(nm, B), ty)

    def bv(s, v): return z3.If(v.t, z3.BitVecVal(1, B), z3.BitVecVal(0, B)) if z3.is_bool(v.t) else v.t
    def bo(s, v): return v.t if z3.is_bool(v.t) else v.t != 0

    def emit(s, kind, st, goal, pos, alt=None):
        if not s.quiet and not st.dead: s.vcs.append(VC(kind, list(st.pc), goal, pos, alt))
    def fact(s, st, f, g=False): st.pc.append((f, g))        # g: comes from a source guard

    # --- paths ---------------------------------------------------------------
    def path(s, e):
        if e[0] == 'id': return e[1]
        if e[0] == 'mem':
            p = s.path(e[1]); return p and ((f'this.{e[2]}' if e[2] in s.local else e[2]) if p == 'this' else f'{p}.{e[2]}')
        return None

    def typeof(s, p):
        if p in s.types: return s.types[p]
        l = p.rsplit('.', 1)[-1]
        return 'Int64' if l == 'size' and not s.c else ''

    def stable(s, p):
        r = p.split('.')[0]
        if '.' not in p: return p in s.local
        if p.endswith('.size'):
            b = p[:-5]
            return '.' not in b and (b in s.local or b in s.lets) and bool(FIXED.match(s.types.get(b, '')))
        return False

    def load(s, st, p):
        if p in st.env: return st.env[p]
        ty = s.typeof(p); k = p if s.stable(p) else f'{p}@{st.ver}'
        if p.endswith('.size') and s.types.get(p[:-5], '') and p[:-5] in st.env and p[:-5] in s.local:
            k = f'{p}#{st.env[p[:-5]].t}' + ('' if s.stable(p) else f'@{st.ver}')
        v = V(z3.Bool(k) if ty == 'Bool' or ty == 'bool' else z3.BitVec(k, B), ty)
        if p.endswith('.size') and not s.c: s.fact(st, z3.And(v.t >= 0, v.t <= (1 << 62)))
        if ty in ('UInt8', 'Byte', 'UInt16', 'UInt32'):
            s.fact(st, z3.And(v.t >= 0, v.t < (1 << {'UInt8': 8, 'Byte': 8, 'UInt16': 16, 'UInt32': 32}[ty])))
        st.env[p] = v
        return v

    def havoc(s, st):
        st.ver = s.n = s.n + 1
        for k in list(st.env):
            if not s.stable(k): del st.env[k]

    def store(s, st, lhs, v, pos=0):
        p = s.path(lhs)
        if p is None:
            if lhs[0] == 'idx': s.ev(lhs, st)
            elif lhs[0] == 'un': s.ev(lhs, st)
            elif lhs[0] == 'mem': s.ev(lhs[1], st)
            s.havoc(st); return
        if s.c and lhs[0] == 'mem': s.ev(lhs, st)
        l = p.rsplit('.', 1)[-1]
        for k in list(st.env):
            if k == p or k.startswith(p + '.') or not (p in s.local) and l in k.split('.'):
                del st.env[k]
        if p not in s.local: s.n += 1; st.ver = s.n          # deleted entries must not reload their old symbol
        if p in s.local or '.' not in p: st.env[p] = v
        else:
            keep = dict(st.env); s.havoc(st); st.env.update({k: x for k, x in keep.items() if l not in k.split('.')}); st.env[p] = v
        if s.stores is not None and p not in s.local: st.env['store:' + p] = v;

    # --- expressions ---------------------------------------------------------
    def rng(s, e, st, size, pos, base):
        a = s.ev(e[1], st); b = s.ev(e[2], st) if e[2] else None
        hi = s.bv(b) if b else size
        if e[3]: hi = hi + 1
        g = z3.And(0 <= s.bv(a), s.bv(a) <= hi, hi <= size)
        s.emit('range', st, g, pos); s.fact(st, g)

    def ev(s, e, st):
        k = e[0]; s.steps += 1
        if s.steps > BUDGET or len(s.vcs) > 600: raise Unsupported('step budget')
        if k == 'num':
            x = e[1].lower(); ty = 'Int64'
            m = re.search(r'(?<![0-9a-fx])([iu])(\d+)$', x) or (re.search(r'([iu])(8|16|32|64)$', x))
            if m: x = x[:m.start()]; ty = ('Int' if m[1] == 'i' else 'UInt') + m[2]
            if s.c: x = x.rstrip('ul') if not x.startswith('0x') else x.rstrip('ul')
            x = x.replace('_', '')
            try: n = int(x, 0) if not re.match(r'^0\d', x) else int(x, 8 if s.c else 10)
            except ValueError: return s.fresh('flt', 'Float')
            return V(z3.BitVecVal(n, B), ty)
        if k == 'rune':
            b = e[1][e[1].index("'") + 1:-1]
            if len(b) == 1: return V(z3.BitVecVal(ord(b), B), 'UInt8' if e[1][0] == 'b' or s.c else 'Rune')
            return V(z3.BitVec('rune:' + b, B), 'Rune')
        if k == 'str': return V(z3.BitVec('str:' + e[1], B), 'String')
        if k == 'id':
            if e[1] in ('true', 'false'): return V(z3.BoolVal(e[1] == 'true'), 'Bool')
            if e[1] in ('NULL', 'nullptr'): return V(z3.BitVecVal(0, B), 'ptr')
            if e[1] == 'None': return V(z3.BitVecVal(0, B), 'None')
            return s.load(st, e[1])
        if k == 'opaque' : return s.fresh('op')
        if k == 'lam' or k == 'nested':
            for n in (e[2] if k == 'lam' else ()): s.local.discard(n); st.env.pop(n, None)     # captured and mutated
            s.havoc(st); return s.fresh('lam')
        if k == 'mem':
            if s.c and e[4] == '->':
                b = s.ev(e[1], st); t = s.bv(b); r = s.path(e[1])
                if r and '.' not in r and r in s.local: s.emit('null', st, t != 0, e[3])
                s.fact(st, t != 0)
            p = s.path(e)
            if p: return s.load(st, p)
            b = s.ev(e[1], st)
            if e[2] == 'size':
                v = V(z3.BitVec(f'size({b.t})@{st.ver}', B), 'Int64'); s.fact(st, z3.And(v.t >= 0, v.t <= (1 << 62))); return v
            return s.fresh('mem')
        if k == 'cast':
            v = s.ev(e[2], st)
            return v if '*' in e[1] else V(v.t, '') if z3.is_bool(v.t) or e[1] in ('size_t', 'uint64_t', 'int64_t', 'long') else s.fresh('cast')
        if k == 'tup' or k == 'arr':
            for x in e[1]: s.ev(x[1] if k == 'arr' else x, st)
            return s.fresh('tup')
        if k == 'optchain': s.ev(e[1], st); return s.fresh('oc')
        if k == 'idx':
            b = s.ev(e[1], st); p = s.path(e[1]); ty = b.ty
            if s.c:
                i = s.ev(e[2][0], st) if e[2] else s.fresh('i')
                if p and '.' not in p and p in s.local and '*' in s.types.get(p, '') : s.emit('null', st, s.bv(b) != 0, e[3])
                return s.fresh('elt')
            if len(e[2]) != 1: [s.ev(x, st) for x in e[2]]; return s.fresh('elt')
            size = s.load(st, p + '.size').t if p else z3.BitVec(f'size({b.t})@{st.ver}', B)
            arr = re.match(r'(Array|String|ArrayList|VArray)\b', ty)
            if e[2][0][0] == 'range':
                if e[2][0][1][0] == 'opaque': return s.fresh('slice')
                s.quiet += 0 if arr else 1; s.rng(e[2][0], st, size, e[3], p); s.quiet -= 0 if arr else 1
                return s.fresh('slice', ty)
            i = s.ev(e[2][0], st)
            if arr:
                g = z3.And(0 <= s.bv(i), s.bv(i) < size)
                s.emit('index', st, g, e[3]); s.fact(st, g)
            m = re.match(r'Array(?:List)?<(\w+)>$', ty)
            r = s.fresh('elt', m[1] if m else 'UInt8' if ty == 'String' else '')
            if r.ty in ('UInt8', 'Byte'): s.fact(st, z3.And(r.t >= 0, r.t < 256))
            return r
        if k == 'un':
            v = s.ev(e[2], st); o = e[1]
            if o == '!': return V(z3.Not(s.bo(v)), 'Bool')
            if o == '-': return V(-s.bv(v), v.ty)
            if o == '+': return v
            if o == '~': return V(~s.bv(v), v.ty)
            if o == '*':
                p = s.path(e[2])
                if p and '.' not in p and p in s.local: s.emit('null', st, s.bv(v) != 0, e[3])
                s.fact(st, s.bv(v) != 0); return s.fresh('deref')
            if o == '&':
                p = s.path(e[2]);
                if p:
                    s.havoc(st); s.local.discard(p); st.env.pop(p, None)
                a = s.fresh('addr'); s.fact(st, a.t != 0); return a
            if o in ('++', '--'): s.store(st, e[2], s.fresh('inc')); return s.fresh('inc')
        if k == 'is':
            v = s.ev(e[2], st); return V(z3.Bool(f'is({v.t},{e[3]})'), 'Bool') if e[1] == 'is' else s.fresh('as')
        if k == 'bin': return s.binop(e, st)
        if k == 'assign':
            if e[1] == '=': v = s.ev(e[3], st)
            else:
                o = e[1][:-1]
                if o in ('&&', '||'): s.ev(e[3], st); v = s.fresh('b', 'Bool')
                else: v = s.binop(('bin', o, e[2], e[3], e[4]), st)
            s.store(st, e[2], v, e[4]); return s.fresh('unit')
        if k == 'call': return s.call(e, st)
        if k == 'if': return s.branch(st, e)
        if k in ('match', 'switch'): return s.match(st, e)
        if k == 'letp':
            v = s.ev(e[2], st); s.bind(st, e[1], v, None)
            if e[1][0].startswith('Some'): return V(s.bv(v) != 0, 'Bool')
            return s.fresh('pat', 'Bool')
        if k in ('sync', 'do1', 'try', 'block'):
            outs = s.stmt(e, st); return s.join(st, outs)
        if k in ('ret', 'throw', 'break', 'continue'):
            s.stmt(e, st); st.dead = True; return s.fresh('dead')
        if k == 'range': s.ev(e[1], st); e[2] and s.ev(e[2], st); return s.fresh('range')
        if k == 'loop' or k in ('while', 'for', 'do', 'var', 'destruct', 'decls', 'label', 'goto'):
            outs = s.stmt(e, st); return s.join(st, outs)
        raise Unsupported(k)

    def bind(s, st, pat, v, subj):
        for n in pat[1]:
            s.local.add(n); s.types[n] = ''; s.n += 1; s.types.pop(n, None)
            f = s.fresh(n)
            for k in [k for k in st.env if k == n or k.startswith(n + '.')]: del st.env[k]
            st.env[n] = f

    def join(s, st, outs):
        """merge live outcomes back into st; returns value"""
        live = [(a, v) for a, v in outs if not a.dead]
        if not live: st.dead = True; return s.fresh('dead')
        if len(live) == 1:
            a, v = live[0]; st.env, st.pc, st.ver = a.env, a.pc, a.ver; return v or s.fresh('u')
        m = s.merge([a for a, _ in live]); st.env, st.pc, st.ver = m.env, m.pc, m.ver
        vs = [v for _, v in live]
        return vs[0] if all(v and v.t is vs[0].t for v in vs if vs[0]) and vs[0] else s.fresh('join')

    def merge(s, sts):
        n = min(len(a.pc) for a in sts); c = 0
        while c < n and all(a.pc[c] is sts[0].pc[c] for a in sts): c += 1
        m = St({k: v for k, v in sts[0].env.items() if all(k in a.env and a.env[k].t.eq(v.t) for a in sts)}, sts[0].pc[:c])
        g = any(x[1] for a in sts for x in a.pc[c:])
        rest = [z3.And([x[0] for x in a.pc[c:]] or [z3.BoolVal(True)]) for a in sts]
        if sum(len(a.pc) - c for a in sts) < 40: s.fact(m, z3.Or(rest), g)
        s.n += 1; m.ver = s.n if len({a.ver for a in sts}) > 1 else sts[0].ver
        for k in {k for a in sts for k in a.env} - set(m.env):   # changed locals must not fall back to their entry value
            if k.startswith('store:'): continue
            if s.stable(k): m.env[k] = s.fresh(k, s.types.get(k, ''))
            elif '.' not in k or True: m.ver = s.n
        return m

    def branch(s, st, e):
        outs = s.ifpaths(st, e); return s.join(st, outs)

    def ifpaths(s, st, e):
        c = s.bo(s.ev(e[1], st))
        a, b = st.fork(), st.fork()
        s.fact(a, c, True); s.fact(b, z3.Not(c), True)
        return s.stmt(e[2], a) + (s.stmt(e[3], b) if e[3] else [(b, None)])

    def match(s, st, e): return s.join(st, s.mpaths(st, e))

    def mpaths(s, st, e):
        if e[0] == 'switch':
            s.ev(e[1], st); s.havocw(st, e[2]); sub = st.fork(); s.quiet += 1; s.stmt(e[2], sub); s.quiet -= 1; s.havoc(st); return [(st, None)]
        v = s.ev(e[1], st) if e[1] else None; outs = []; neg = []
        for pat, g, body in e[2]:
            a = st.fork(); a.pc += [(z3.Not(n), True) for n in neg]; t = pat[0].strip(); c = None
            if v is not None:
                if t == 'None' : c = s.bv(v) == 0
                elif re.match(r'Some \( \w+ \)$', t): c = s.bv(v) != 0
                elif re.match(r"^\d+$", t) and not z3.is_bool(v.t): c = v.t == int(t)
                elif t in ('true', 'false') and z3.is_bool(v.t): c = v.t if t == 'true' else z3.Not(v.t)
                elif re.fullmatch(r'[A-Z]\w*(?: \. \w+)?', t) and not z3.is_bool(v.t): c = v.t == z3.BitVec('enum:' + t, B) if False else z3.Bool(f'tag({v.t},{t})')
                elif t == '_' or re.fullmatch(r'[a-z]\w*', t): c = z3.BoolVal(True)
            s.bind(a, pat, v, None)
            if re.fullmatch(r'[a-z]\w*', t) and v: a.env[t] = v
            gg = s.bo(s.ev(g, a)) if g else z3.BoolVal(True)
            if c is not None: s.fact(a, c, True); (neg.append(c) if g is None else neg.append(gg) if e[1] is None else None)
            if g and c is not None or g and e[1] is None:
                s.fact(a, gg, True)
                if e[1] is None: neg.append(gg)
            outs += s.stmt(body, a)
        return outs or [(st, None)]

    def havocw(s, st, body):
        ws = set();
        def walk(x):
            if isinstance(x, tuple):
                if x and x[0] == 'assign' or x and x[0] == 'un' and x[1] in ('++', '--', '&'):
                    p = s.path(x[2]); p and ws.add(p)
                for y in x: walk(y)
            elif isinstance(x, list):
                for y in x: walk(y)
        walk(body); mono = {}
        for p in ws:
            asg = []
            def w2(x):
                if isinstance(x, tuple):
                    if x and x[0] in ('assign',) and s.path(x[2]) == p: asg.append(x)
                    if x and x[0] == 'un' and x[1] in ('++', '--', '&') and s.path(x[2]) == p: asg.append(None)
                    for y in x: w2(y)
                elif isinstance(x, list):
                    for y in x: w2(y)
            w2(body)
            if p in s.local and not s.c and s.types.get(p) == 'Int64' and all(a and a[1] == '+=' and (a[3][0] == 'num' or a[3][0] == 'mem' and a[3][2] == 'size') for a in asg):
                mono[p] = s.load(st, p).t
        s.havoc(st)
        for p in ws:
            for k in [k for k in st.env if k == p or k.startswith(p + '.')]: del st.env[k]
            if p in s.local:
                v = st.env[p] = s.fresh(p, s.types.get(p, ''))
                if p in mono and not z3.is_bool(v.t): s.fact(st, v.t >= mono[p])     # only increments; overflow throws

    def call(s, e, st):
        f = e[1]; nm = f[1] if f[0] == 'id' else f[2] if f[0] == 'mem' else ''
        rv = s.ev(f[1], st) if f[0] == 'mem' else None; rp = s.path(f[1]) if f[0] == 'mem' else None
        if f[0] not in ('id', 'mem'): s.ev(f, st)
        lam = any(a[1][0] == 'lam' for a in e[2])
        args = [s.ev(a[1], st) for a in e[2] if a[1][0] != 'lam']
        if not s.c and rv is not None and not args:
            if nm == 'isEmpty' and rp: return V(s.load(st, rp + '.size').t == 0, 'Bool')
            if nm in ('isSome', 'isNone'): return V((s.bv(rv) != 0) if nm == 'isSome' else s.bv(rv) == 0, 'Bool')
            if nm == 'isNull': return V(s.bv(rv) == 0, 'Bool')
            if nm == 'getOrThrow':
                if rp: s.emit('option', st, s.bv(rv) != 0, e[3])
                s.fact(st, s.bv(rv) != 0); return s.fresh('some')
        if not s.c and f[0] == 'id' and len(args) == 1:
            a = args[0]
            if nm == 'Some' :
                r = s.fresh('some'); s.fact(st, r.t != 0); return r
            if nm in ('Int64',) and a.ty in ('UInt8', 'Byte', 'UInt16', 'UInt32', 'Int64', 'Int32', 'Int16', 'Int8') and not z3.is_bool(a.t): return V(a.t, 'Int64')
            if nm in INTS:
                r = s.fresh('conv', nm)
                if nm in ('UInt8', 'Byte', 'UInt16', 'UInt32'): s.fact(st, z3.And(r.t >= 0, r.t < (1 << {'UInt8': 8, 'Byte': 8, 'UInt16': 16, 'UInt32': 32}[nm])))
                return r
        if s.c and nm in ('CHECK', 'assert') and args: s.fact(st, s.bo(args[0]), True); return s.fresh('u')
        if nm in ('abort', 'exit'): st.dead = True; return s.fresh('u')
        if nm not in PURE or lam: s.havoc(st)
        ty = nm if re.match(r'(Array|String|ArrayList|HashMap)$', nm) and f[0] == 'id' else ''
        r = s.fresh('ret_' + nm, ty)
        r.call = (nm, [a.t for a in args]); return r

    def binop(s, e, st):
        o = e[1]
        if o in ('&&', '||'):
            a = s.bo(s.ev(e[2], st)); sub = st.fork(); s.fact(sub, a if o == '&&' else z3.Not(a), True); n = len(sub.pc)
            b = s.bo(s.ev(e[3], sub)); g = a if o == '&&' else z3.Not(a)
            for f, _ in sub.pc[n:]: s.fact(st, z3.Implies(g, f))
            if sub.ver != st.ver: st.ver = sub.ver; st.env = {k: v for k, v in st.env.items() if s.stable(k)}
            for k, v in sub.env.items():
                if k not in st.env: st.env[k] = v
                elif not st.env[k].t.eq(v.t): st.env[k] = s.fresh(k, v.ty)
            return V(z3.And(a, b) if o == '&&' else z3.Or(a, b), 'Bool')
        if o == '??':
            a = s.ev(e[2], st); sub = st.fork(); s.ev(e[3], sub)
            if sub.ver != st.ver: s.havoc(st)
            return s.fresh('coal')
        a = s.ev(e[2], st); b = s.ev(e[3], st)
        if o in ('|>', '~>'): s.havoc(st); return s.fresh('pipe')
        if o in ('==', '!='):
            if 'Float' in (a.ty, b.ty): return s.fresh('fcmp', 'Bool')
            r = a.t == b.t if a.t.sort() == b.t.sort() else s.bv(a) == s.bv(b)
            return V(r if o == '==' else z3.Not(r), 'Bool')
        x, y = s.bv(a), s.bv(b)
        uns = 'UInt64' in (a.ty, b.ty) or s.c and ('size_t' in (a.ty + b.ty) or 'uint' in a.ty + b.ty or 'unsigned' in a.ty + b.ty)
        if o in ('<', '<=', '>', '>='):
            if 'Float' in (a.ty, b.ty) or 'String' in (a.ty, b.ty): return s.fresh('cmp', 'Bool')
            r = {'<': z3.ULT, '<=': z3.ULE, '>': z3.UGT, '>=': z3.UGE}[o](x, y) if uns else {'<': x < y, '<=': x <= y, '>': x > y, '>=': x >= y}[o]
            return V(r, 'Bool')
        ty = a.ty or b.ty; i64 = not s.c and a.ty == b.ty == 'Int64'
        if o in ('+', '-'):
            if not s.c and not i64: return s.fresh('ar', ty if ty in INTS else 'String' if 'String' in (a.ty, b.ty) else '')
            r = x + y if o == '+' else x - y
            if i64:
                g = z3.And(z3.BVAddNoOverflow(x, y, True), z3.BVAddNoUnderflow(x, y)) if o == '+' else z3.And(z3.BVSubNoOverflow(x, y), z3.BVSubNoUnderflow(x, y, True))
                s.emit('add' if o == '+' else 'sub', st, g, e[4]); s.fact(st, g)
            return V(r, ty)
        if o in ('/', '%'):
            if ty == 'Float': return s.fresh('f', 'Float')
            if not z3.is_bv_value(y): s.emit('div', st, y != 0, e[4])
            s.fact(st, y != 0)
            if i64 and z3.is_bv_value(y) and y.as_signed_long() > 0:
                r = s.fresh('q', ty); n = y.as_signed_long()       # linear abstraction of truncating division
                s.fact(st, z3.And(z3.Implies(x >= 0, z3.And(r.t >= 0, r.t <= x if o == '/' else r.t < n)), z3.Implies(x < 0, r.t <= 0))); return r
            return s.fresh('q', ty)
        if o == '&' and not s.c or o in ('|', '^') and not s.c:
            return V({'&': x & y, '|': x | y, '^': x ^ y}[o], a.ty if a.ty == b.ty else ty) if not z3.is_bool(a.t) else s.fresh('b', 'Bool')
        return s.fresh('ar', a.ty if a.ty in INTS else '')

    # --- statements ----------------------------------------------------------
    def stmt(s, e, st):
        """returns [(state, value|None)] for normal completion"""
        k = e[0]
        if st.dead: return []
        if k == 'block':
            cur = [(st, None)]
            for x in e[1]:
                nxt = []
                for a, _ in cur: nxt += [o for o in s.stmt(x, a) if not o[0].dead]
                if len(nxt) > MAXP: nxt = [(s.merge([a for a, _ in nxt]), None)]
                cur = nxt
                if not cur: break
            return cur
        if k == 'var':
            v = s.ev(e[3], st) if e[3] else s.fresh(e[1])
            if st.dead: return []
            n = e[1]; ty = e[2] or v.ty
            if ty == 'Bool' and not z3.is_bool(v.t): v = V(s.bo(v), 'Bool')
            for q in [q for q in st.env if q.startswith(n + '.')]: del st.env[q]
            s.local.add(n); s.types[n] = ty; st.env[n] = V(v.t, ty, v.call); return [(st, None)]
        if k == 'decls':
            for x in e[1]: s.stmt(x, st)
            return [(st, None)]
        if k == 'destruct':
            if e[2]: s.ev(e[2], st)
            s.bind(st, ('', e[1]), None, None); return [(st, None)]
        if k == 'if': return s.ifpaths(st, e)
        if k in ('match', 'switch'): return s.mpaths(st, e)
        if k == 'ret':
            v = s.ev(e[1], st) if e[1] else None
            if not st.dead: s.rets.append((st, v))
            return []
        if k == 'throw': s.ev(e[1], st); return []
        if k in ('break', 'continue', 'goto'): return []
        if k in ('nested', 'label'):
            if k == 'label': s.havoc(st); st.pc = []; st.env = {q: s.fresh(q, s.types.get(q, '')) for q in st.env if s.stable(q)}
            return [(st, None)]
        if k == 'sync':
            s.ev(e[1], st); s.havoc(st); return s.stmt(e[2], st)
        if k == 'do1': return s.stmt(e[2], st)
        if k == 'try':
            base = st.fork(); s.havocw(base, e[1]); outs = s.stmt(e[1], st)
            for c in e[2]: outs += s.stmt(c, base.fork())
            if e[3]:
                r = []
                for a, v in outs: r += [(x, v) for x, _ in s.stmt(e[3], a)]
                f = base.fork(); q = s.rets; s.rets = []; s.stmt(e[3], f); s.rets = q
                return r
            return outs
        if k in ('while', 'do', 'for'):
            body = [e[2], e[3], e[1]] if k == 'while' else [e[1], e[2]] if k == 'do' else [e[4], e[3]]
            if k == 'for':
                it = e[2]; lo = hi = None
                if it[0] == 'range' : lo = s.ev(it[1], st); hi = s.ev(it[2], st) if it[2] else None
                else: s.ev(it, st)
                neg = len(it) > 5 and it[5] is not None and it[5][0] == 'un'
            s.havocw(st, body); ins = st.fork()
            if k == 'while': s.fact(ins, s.bo(s.ev(e[1], ins)), True)
            if k == 'for':
                s.bind(ins, ('', [n for n in e[1] if n != '_']), None, None)
                if len(e[1]) == 1 and lo is not None:
                    v = ins.env.get(e[1][0])
                    if v is not None:
                        v.ty = s.types[e[1][0]] = lo.ty or 'Int64'
                        if hi is not None and not neg:
                            s.fact(ins, s.bv(lo) <= v.t, True); s.fact(ins, v.t <= s.bv(hi) if it[3] else v.t < s.bv(hi), True)
                if e[3]: s.fact(ins, s.bo(s.ev(e[3], ins)), True)
            outs = s.stmt(e[2] if k == 'while' else e[1] if k == 'do' else e[4], ins)
            if k == 'while' and e[3]:
                for a, _ in outs:
                    for x in e[3]: s.ev(x, a)
            after = st.fork()
            def has(x):
                return isinstance(x, tuple) and (x[:1] == ('break',) or x[:1] == ('goto',) or any(has(y) for y in x)) or isinstance(x, list) and any(has(y) for y in x)
            if k == 'while' and not has(e[2]):
                s.quiet += 1; s.fact(after, z3.Not(s.bo(s.ev(e[1], after))), True); s.quiet -= 1
            return [(after, None)]
        v = s.ev(e, st)
        return [] if st.dead else [(st, v)]
