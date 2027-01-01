"""Statement/expression semantics. Every evaluator is a generator; it yields before each shared access."""
import re
from front import Parser, Fn, ParseError
from sem import *
LOCKS = {'futexMutexLock': 'L', 'futexMutexUnlock': 'U', 'futexMutexTryLock': 'T', 'spinLockAcquire': 'L', 'spinLockRelease': 'U', 'spinLockAddr': 'L',
         'spinUnlockAddr': 'U', 'streamLock': 'L', 'streamUnlock': 'U', 'spinLockTryAcquire': 'T'}
MEM = [(re.compile(p), k) for p, k in [
    (r'^(?:rawReadU|rawLoadU)(8|16|32|64)$', 'ld'), (r'^rawWriteU(8|16|32|64)$', 'st'),
    (r'^(?:atomicLoad|atomicLoadAcquire|memLd|memAtomicLoad)[UI](32|64)$', 'ld'), (r'^(?:atomicStore|atomicStoreRelease|memSt|memAtomicStore)[UI](32|64)$', 'st'),
    (r'^(?:atomicCasVal|memCas)U(32|64)$', 'casv'), (r'^atomicCasBool[UI](32|64)$', 'casb'), (r'^(?:atomicExchange|memXchg)U(32|64)$', 'xchg'),
    (r'^(?:atomicFetchAdd|memAdd)U(32|64)$', '+'), (r'^(?:atomicFetchSub|memSub)U(32|64)$', '-'), (r'^atomicFetchOrU(32|64)$', '|'), (r'^atomicFetchAndU(32|64)$', '&')]]
FENCE = re.compile(r'^(atomicFence\w*|asmCpuPause|cpuPause|spinHint)$')
def at(rel): return Fn(src().file(rel), '', None, 0, (0, 0), None, '')
class Frame:
    def __init__(F, E, fn, env, this): F.E, F.fn, F.env, F.this, F.near = E, fn, env, this, fn.f.rel
    def look(F, n):
        for e in reversed(F.env):
            if n in e: return e
        if F.this is not None and n in F.this.f: return F.this.f
    def block(F, b):
        F.env.append({}); r = None
        for s in b[1]: r = yield from F.stmt(s)
        F.env.pop(); return r
    def stmt(F, s):
        from engine import Ret, Brk, Cont, Unwound
        k = s[0]; E = F.E
        if k == 'expr': r = yield from F.ev(s[1]); return r
        if k == 'let':
            v = None
            if s[3]: v = yield from (F.arr(s[3], s[2]) if s[3][0] == 'arr' else F.ev(s[3]))
            if isinstance(s[1], tuple):
                for n, x in zip(s[1], v): F.env[-1][n] = cp(x)
            elif s[1] != '_':
                if s[2]: v = E.typed(v, s[2])
                elif isinstance(v, I) and v.w is None: v = I(v.v, 64, True)
                F.env[-1][s[1]] = cp(v)
        elif k == 'set': v = yield from F.ev(s[2]); yield from F.assign(s[1], cp(v))
        elif k == 'while':
            n = 0; depth = len(F.env)
            while True:
                c = yield from F.ev(s[1])
                if not E.branch(c): break
                n += 1
                if n > E.unwind: raise Unwound()
                try: yield from F.block(s[2])
                except Brk: del F.env[depth:]; break
                except Cont: del F.env[depth:]
        elif k == 'ret':
            v = None
            if s[1]: v = yield from F.ev(s[1])
            raise Ret(v)
        elif k == 'break': raise Brk()
        elif k == 'continue': raise Cont()
        else: raise Unsupported(k)
    def arr(F, e, ty):
        m = re.match(r'VArray<(\w+),\$(\d+)>', ty or ''); t = m.group(1); w = size(t); a = F.E.alloc(int(m.group(2)) * w)
        if len(e[1]) != int(m.group(2)): raise Unsupported('array length')
        for i, x in enumerate(e[1]): v = yield from F.ev(x); F.E.wr(a + i * w, conv(v, *IT[t]).v, w * 8)
        return Cell(a, t, len(e[1]))
    def assign(F, l, v):
        E = F.E
        if l[0] == 'id':
            e = F.look(l[1])
            if e is None: a, t = E.glob(l[1], F.near); yield ('sync',); E.gst(l[1], a, t, v); return
            o = e[l[1]]
            if isinstance(o, Cell): yield ('sync',); E.wr(o.a, conv(v, *IT[o.ty]).v, IT[o.ty][0]); return
            e[l[1]] = conv(v, o.w, o.s) if isinstance(o, I) and isinstance(v, I) and o.w else v; return
        if l[0] == 'mem':
            o = yield from F.ev(l[1])
            if isinstance(o, O):
                old = o.f.get(l[2]); o.f[l[2]] = conv(v, old.w, old.s) if isinstance(old, I) and isinstance(v, I) and old.w else v; return
        raise Unsupported('assign %s' % (l,))
    def ev(F, e):
        E = F.E; k = e[0]
        if k == 'int': return I(e[1], int(e[2][1:]), e[2][0] == 'i') if e[2] else I(e[1], None)
        if k in ('bool', 'str'): return e[1]
        if k == 'id':
            n = e[1]; d = F.look(n)
            if d is not None:
                v = d[n]
                if isinstance(v, Cell) and v.n is None: yield ('sync',); return E.rd(v.a, *IT[v.ty])
                return v
            if n == 'this': return F.this
            if n in E.kc: return I(E.kc[n], None)
            c = src().const(n, F.near)
            if c: v = yield from Frame(E, at(c[2]), [{}], None).ev(c[1]); return E.typed(v, c[0]) if c[0] else v
            a, t = E.glob(n, F.near); yield ('sync',); return E.gld(n, a, t)
        if k == 'bin':
            a = yield from F.ev(e[2])
            if e[1] in ('&&', '||'):
                c = E.branch(a)
                if c != (e[1] == '&&'): return c
                b = yield from F.ev(e[3]); return b
            b = yield from F.ev(e[3]); return binop(e[1], a, b)
        if k == 'un':
            a = yield from F.ev(e[2])
            if e[1] == '-': return binop('-', I(0, a.w, a.s), a) if a.w else I(-a.v, None)
            if isinstance(a, I): return I(~a.v if isinstance(a.v, int) else simp(~a.v), a.w, a.s)
            return NOT(a)
        if k == 'if':
            c = yield from F.ev(e[1])
            if E.branch(c): r = yield from F.block(e[2]); return r
            if e[3]: r = yield from (F.block(e[3]) if e[3][0] == 'block' else F.ev(e[3])); return r
            return None
        if k == 'block': r = yield from F.block(e); return r
        if k == 'tuple':
            r = []
            for x in e[1]: v = yield from F.ev(x); r.append(v)
            return tuple(r)
        if k == 'asm': yield from F.asm(e); return None
        if k == 'inout': return F.addr(e[1])
        if k == 'mem':
            b = yield from F.ev(e[1])
            if isinstance(b, tuple): return b[int(e[2])]
            if isinstance(b, O) and e[2] in b.f: return b.f[e[2]]
            raise Unsupported('member ' + e[2])
        if k == 'call': r = yield from F.call(e); return r
        raise Unsupported(k)
    def addr(F, t):
        E = F.E
        if t[0] != 'id': raise Unsupported('inout')
        d = F.look(t[1])
        if d is None: a, ty = E.glob(t[1], F.near); return P(I(a), ty)
        v = d[t[1]]
        if isinstance(v, I):
            ty = next(n for n in ('UInt64', 'UInt32', 'Int64', 'Int32', 'UInt8', 'UInt16') if IT[n] == (v.w or 64, int(v.s)))
            a = E.alloc(16); E.wr(a, v.v, IT[ty][0]); v = d[t[1]] = Cell(a, ty)
        elif isinstance(v, O): v = Cell(E.alloc(256), v.ty)
        return P(I(v.a), v.ty)
    def call(F, e):
        E = F.E; h = e[1]; args = []
        for a in e[2]: v = yield from F.ev(a); args.append(v)
        if h[0] == 'ty':
            t = h[1]; m = re.match(r'CPointer<(.*)>$', t)
            if m: return P(conv(args[0], 64), m.group(1)) if args else P(I(0), m.group(1))
            if t.startswith('sizeOf<'): return I(size(t[7:-1]))
            if t.startswith('RawPtr<'): return O('RawPtr', {'ptr': P(I(0), 'T')}, F.near)
            if t.startswith('ptrAtomicLoad<'): yield ('sync',); return E.memop('ld', args[0], *IT[t[14:-1]], [])
            raise Unsupported('generic ' + t)
        if h[0] == 'mem':
            if h[1][0] == 'id' and F.look(h[1][1]) is None and h[1][1] in src().structs:
                f = src().find(h[2], F.near, h[1][1])
                if f: r = yield from E.invoke(f, args, None); return r
            o = yield from F.ev(h[1]); r = yield from F.method(o, h[2], args); return r
        n = h[1]
        if n in IT and n != 'Bool': return conv(args[0], *IT[n])
        r = yield from F.named(n, args); return r
    def named(F, n, args):
        E = F.E
        if n in E.ext:
            yield ('sync',); r = E.ext[n](*args)
            if hasattr(r, 'send'): r = yield from r
            return r
        if E.mode == 'heap':
            if n in LOCKS:
                k = LOCKS[n]; a = E.conc(args[0])
                if k == 'L': yield ('lock', a); E.locks[a] = E.cur; return None
                yield ('sync',)
                if k == 'U':
                    if E.locks.get(a) != E.cur: E.check(False)
                    E.locks.pop(a, None); return None
                if a in E.locks: return False
                E.locks[a] = E.cur; return True
            if FENCE.match(n):
                if 'ause' in n or n == 'spinHint': yield ('pause',)
                return None
            if n == 'rawMemZero':
                a = E.conc(args[0]); yield ('sync',)
                for i in range(0, E.conc(args[1]), 8): E.wr(a + i, 0, 64)
                return None
            if n == 'rawMemCopy':
                a, b = E.conc(args[0]), E.conc(args[1]); yield ('sync',)
                for i in range(0, E.conc(args[2]), 8): E.wr(a + i, E.rd(b + i, 64).v, 64)
                return None
        for rx, k in MEM:
            m = rx.match(n)
            if m:
                yield ('sync',); s = n[-3] == 'I'
                if k in ('ld', 'st') and k == 'ld': args = args[:1]
                return E.memop(k, args[0], int(m.group(1)), s, args[1:3] if 'cas' in k else args[1:2])
        fl = src().fields(n, F.near) if n in src().structs and not args else None
        if fl:
            f = {}
            for (fn, t, i) in fl[0]:
                t = fty(t, i); v = (False if t == 'Bool' else I(0, *IT[t])) if t in IT else P(I(0), t[9:-1]) if t.startswith('CPointer') else None
                if i:
                    try: v = yield from Frame(E, at(fl[1]), [{}], None).ev(Parser(i).expr()); v = E.typed(v, t)
                    except (Unsupported, ParseError): pass
                f[fn] = v
            return O(n, f, fl[1])
        if E.mode == 'trace': return E.event(n, args, F.near)
        f = src().find(n, F.near, F.fn.cls) if F.fn.cls else None
        if f: r = yield from E.invoke(f, args, F.this); return r
        f = src().find(n, F.near)
        if not f: raise Unsupported('extern ' + n)
        r = yield from E.invoke(f, args, None); return r
    def method(F, o, m, args):
        E = F.E
        if '.' + m in E.ext: return E.ext['.' + m](o, *args)
        if isinstance(o, P):
            if m == 'isNull': return binop('==', o.a, I(0))
            if m == 'toUIntNative': return conv(o.a, 64)
            if m in ('read', 'write'):
                yield ('sync',); fl = None if o.ty in IT or o.ty.startswith('CPointer') else src().fields(o.ty, F.near)
                idx = args[0] if len(args) == (1 if m == 'read' else 2) else I(0)
                if fl and fl[0]:
                    lay, sz = layout(o.ty, F.near); a = E.conc(o.a) + E.conc(idx) * sz
                    if m == 'read': return O(o.ty, {n: (P(E.rd(a + k, 64), t[9:-1]) if t.startswith('CPointer') else E.rd(a + k, size(t) * 8, IT.get(t, (0, 0))[1])) for n, t, k in lay}, F.near)
                    for n, t, k in lay: x = args[-1].f[n]; E.wr(a + k, 0 if x is None else conv(x, size(t) * 8).v, size(t) * 8)
                    return None
                w, s = IT.get(o.ty, (64, 0)); a = binop('+', o.a, binop('*', conv(idx, 64), I(w // 8)))
                return E.memop('ld' if m == 'read' else 'st', a, w, s, args[-1:] if m == 'write' else [])
        if E.mode == 'trace': return E.event('.' + m, args, F.near)
        if isinstance(o, O):
            f = src().find(m, F.near, o.ty)
            if f: r = yield from E.invoke(f, args, o); return r
        raise Unsupported('method ' + m)
    def asm(F, e):
        E = F.E; reg = {}; outs = {}
        for n, d, x in e[2]:
            if d is None: continue
            if d.startswith('out:'): reg[n] = None
            else: v = yield from F.ev(x); reg[n] = conv(v, 64)
            if 'out' in d: outs[n] = (d, x)
        def get(o):
            m = re.match(r'\{(\w+)(?::(\w))?\}$', o); return (reg[m.group(1)], 32 if m.group(2) in ('e', 'w') else 64) if m else (bv('reg_' + o), 64)
        def adr(o): m = re.match(r'\[\{(\w+)\}(?:\s*[+,]\s*#?(\d+))?\]$', o); return binop('+', reg[m.group(1)], I(int(m.group(2) or 0)))
        def put(o, v): reg[re.match(r'\{(\w+)', o).group(1)] = conv(v, 64)
        for ln in e[1].split('\n'):
            mn, _, rest = ln.strip().partition(' ')
            if mn in ('lock', 'rep'): p, _, rest = rest.partition(' '); mn += ' ' + p
            ops = [x.strip() for x in re.split(r',(?![^\[]*\])', rest)] if rest else []
            yield ('sync',)
            if mn in ('ud2', 'brk', 'hlt', 'int3', 'nop'): E.trace.append((mn, [], None))
            elif mn == 'mov' and ops[1][0] == '[': put(ops[0], E.memop('ld', adr(ops[1]), get(ops[0])[1], 0, []))
            elif mn == 'mov' and ops[0][0] == '[': v, w = get(ops[1]); E.memop('st', adr(ops[0]), w, 0, [v])
            elif mn == 'lock cmpxchg':
                acc = next(n for n, d in outs.items() if 'rax' in d[0]); v, w = get(ops[1]); reg[acc] = conv(E.memop('casv', adr(ops[0]), w, 0, [reg[acc], v]), 64)
            elif mn == 'xchg': v, w = get(ops[1]); put(ops[1], E.memop('xchg', adr(ops[0]), w, 0, [v]))
            elif mn in ('lock add', 'lock sub'): v, w = get(ops[1]); E.memop('+' if 'add' in mn else '-', adr(ops[0]), w, 0, [v])
            elif mn in ('lock or', 'lock and'): v, w = get(ops[1]); E.memop('|' if 'or' in mn else '&', adr(ops[0]), w, 0, [v])
            elif mn in ('bsr', 'bsf', 'rep bsf', 'clz', 'rbit'): put(ops[0], E.bits(mn, get(ops[1])[0]))
            elif mn == 'stp': a = adr(ops[2]); E.memop('st', a, 64, 0, [get(ops[0])[0]]); E.memop('st', binop('+', a, I(8)), 64, 0, [get(ops[1])[0]])
            elif mn.startswith(('prefetch', 'prfm')): E.trace.append(('prefetch', [adr(ops[-1])], None))
            else: raise Unsupported('asm ' + ln)
        for n, (d, x) in outs.items():
            q = F.look(x[1]); q[x[1]] = conv(reg[n], q[x[1]].w or 64, q[x[1]].s)
