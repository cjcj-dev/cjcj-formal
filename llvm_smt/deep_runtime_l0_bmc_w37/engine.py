"""Path-exploring executor. A harness is re-executed once per decision prefix (branch or scheduler choice).
Every shared-memory operation is one atomic step (sequential consistency)."""
import re, zlib
import z3
from paired_smt import check_z3
from front import Parser, Fn, ParseError
from sem import *
class Abort(Exception): pass
class Unwound(Exception): pass
class Ret(Exception):
    def __init__(s, v): s.v = v
class Brk(Exception): pass
class Cont(Exception): pass
class Engine:
    def __init__(E, muts=None, consts=None, ext=None, mode='heap', unwind=14, max_paths=6000):
        E.muts = muts or {}; E.kc0 = consts or {}; E.ext0 = ext or {}; E.mode = mode; E.unwind = unwind; E.maxp = max_paths; E.hit = False
    def explore(E, harness, stop):
        stack = [[]]; vcs = []; n = checks = unk = 0; s1 = z3.Solver(); s1.set('timeout', 5000)
        while stack:
            E.dec = stack.pop(); E.pos = 0; E.stack = stack; E.pc = []; E.cells = {}; E.locks = {}; E.trace = []; E.cur = 0; E.fresh = 0
            E.globs = {}; E.brk = 0x5000_0000; E.ps = z3.Solver(); E.ps.set('timeout', 5000); E.ext = dict(E.ext0); E.kc = dict(E.kc0); E.props = []
            try: harness(E)
            except Abort: pass
            except Unwound: E.props.append(False)
            n += 1; checks += len(E.props)
            if n > E.maxp: raise Unsupported('path budget')
            for p in E.props:
                p = simp(zb(p))
                if p is True: continue
                vc = z3.And(*E.pc, z3.Not(zb(p)))
                if not stop: vcs.append(vc); continue
                s1.push(); s1.add(vc); r = check_z3(s1)
                if r == z3.sat: return 'sat', n, s1.model(), checks
                unk += r != z3.unsat; s1.pop()
        if not checks: raise Unsupported('vacuous harness: no property reached')
        if stop: return ('unknown' if unk else 'unsat'), n, None, checks
        s = z3.Solver(); s.set('timeout', 5000); res = 'unsat'
        for vc in vcs or [z3.BoolVal(False)]:
            s.push(); s.add(vc); r = check_z3(s)
            if r == z3.sat: return 'sat', n, s.model(), checks
            if r != z3.unsat: res = 'unknown'
            s.pop()
        return res, n, None, checks
    def assume(E, c):
        c = simp(zb(c))
        if c is True: return
        if c is False: raise Abort()
        E.pc.append(c); E.ps.add(c)
        if check_z3(E.ps) == z3.unsat: raise Abort()
    def check(E, c): E.props.append(c)
    def choose(E, k):
        if k == 1: return 0
        if E.pos < len(E.dec): d = E.dec[E.pos]
        else:
            for j in range(k - 1, 0, -1): E.stack.append(E.dec + [j])
            E.dec = E.dec + [0]; d = 0
        E.pos += 1; return d
    def branch(E, c):
        if isinstance(c, bool): return c
        c = simp(c)
        if isinstance(c, bool): return c
        r = []
        for x in (c, z3.Not(c)):
            E.ps.push(); E.ps.add(x); q = check_z3(E.ps); E.ps.pop()
            if q == z3.unknown: raise Unsupported('branch unknown')
            r.append(q == z3.sat)
        if not all(r):
            if not any(r): raise Abort()
            return r[0]
        d = E.choose(2); k = c if d == 0 else z3.Not(c); E.pc.append(k); E.ps.add(k); return d == 0
    def new(E, w=64, s=False, n='x'): E.fresh += 1; return bv('%s!%d' % (n, E.fresh), w, s)
    def conc(E, a, limit=80):
        """Concretise an address by exhaustive case split over its feasible values."""
        v = conv(a, 64).v
        while not isinstance(v, int):
            if E.pos < len(E.dec): d = E.dec[E.pos]
            else:
                if check_z3(E.ps) != z3.sat: raise Unsupported('address')
                d = E.ps.model().eval(v, model_completion=True).as_long(); limit -= 1
                if limit < 0: raise Unsupported('address fan-out')
                E.ps.push(); E.ps.add(v != d); more = check_z3(E.ps) == z3.sat; E.ps.pop()
                if more: E.stack.append(E.dec + [('not', d)])
                E.dec = E.dec + [d]
            E.pos += 1
            c = v != d[1] if isinstance(d, tuple) else v == d
            E.pc.append(c); E.ps.add(c)
            if not isinstance(d, tuple): return d
        return v
    # memory: byte granular, little endian
    def rd(E, a, w, s=False):
        n = w // 8; c = E.cells
        if all(a + i not in c for i in range(n)): E.wr(a, z3.BitVec('m_%x_%d' % (a, w), w), w)
        x = c.get(a)
        if x and x[1] == w and all(a + i in c and c[a + i][0] is x[0] and c[a + i][1:] == (w, i) for i in range(n)): return I(x[0], w, s)
        bs = []
        for i in range(n):
            if a + i not in c: E.wr(a + i, z3.BitVec('m_%x_8' % (a + i), 8), 8)
            v, vw, k = c[a + i]; bs.append(z3.Extract(8 * k + 7, 8 * k, v if not isinstance(v, int) else z3.BitVecVal(v, vw)))
        return I(simp(z3.Concat(*reversed(bs)) if n > 1 else bs[0]), w, s)
    def wr(E, a, v, w):
        for i in range(w // 8): E.cells[a + i] = (v, w, i)
    def ld(E, a, w=64): return E.rd(E.conc(a), w)
    def st(E, a, v, w=64): E.wr(E.conc(a), conv(v, w).v, w)
    def memop(E, k, a, w, s, args):
        a = conv(a, 64)
        if E.mode == 'trace':
            args = [conv(x, w, s) for x in args]; r = E.new(w, s, 'ld')
            E.trace.append((k + str(w), [a] + (args[:2] if k in ('casv', 'casb') else args[:1] if k != 'ld' else []), r)); return r
        a = E.conc(a)
        if k == 'ld': return E.rd(a, w, s)
        x = conv(args[0], w, s)
        if k == 'st': E.wr(a, x.v, w); return None
        old = E.rd(a, w, s)
        if k == 'xchg': E.wr(a, x.v, w); return old
        if k in ('casv', 'casb'):
            ok = E.branch(binop('==', old, x))
            if ok: E.wr(a, conv(args[1], w, s).v, w)
            return ok if k == 'casb' else old
        E.wr(a, binop(k, old, x).v, w); return old
    # calls and threads
    def drive(E, g):
        try:
            while True:
                r = next(g)
                if r[0] == 'lock' and r[1] in E.locks or r[0] == 'wait' and not r[1](): E.check(False); raise Abort()
        except StopIteration as x: return x.value
    def call(E, name, *args, near='', this=None): return E.drive(E.g(name, *args, near=near, this=this))
    def g(E, name, *args, near='', this=None):
        r = yield from E.invoke(E.lookup(name, near), [I(a, None) if isinstance(a, int) and not isinstance(a, bool) else a for a in args], this); return r
    def lookup(E, name, near):
        if isinstance(name, Fn): return name
        if ':' in name:
            rel, x = name.rsplit(':', 1)
            if x.isdigit(): return src().at(rel, int(x))
            cls, _, m = x.rpartition('.'); f = src().find(m, rel, cls or None)
        else: f = src().find(name, near)
        if not f: raise Unsupported('no function ' + name)
        return f
    def run(E, gens, preempt=2, deadlock_ok=False):
        """Interleave threads at every shared access; per-thread results, or None on deadlock."""
        n = len(gens); res = [None] * n; pend = [None] * n; done = [False] * n
        def step(i):
            E.cur = i
            try: pend[i] = next(gens[i])
            except StopIteration as x: res[i] = x.value; done[i] = True
        def en(i): return not done[i] and not (pend[i][0] == 'lock' and pend[i][1] in E.locks or pend[i][0] == 'wait' and not pend[i][1]())
        for i in range(n): step(i)
        cur = 0
        while not all(done):
            e = [i for i in range(n) if en(i)]
            if not e:
                if not deadlock_ok: E.check(False); raise Abort()
                return None
            others = [i for i in e if i != cur]
            if cur in e and pend[cur][0] == 'pause' and others: i = others[E.choose(len(others))]   # a spinning thread yields for free
            elif cur in e and preempt <= 0: i = cur
            else:
                order = ([cur] if cur in e else []) + [i for i in e if i != cur]; i = order[E.choose(len(order))]
                if cur in e and i != cur: preempt -= 1
            cur = i; step(i)
        return res
    def invoke(E, f, args, this):
        body = f.ast
        for old, new in E.muts.get(f.key(), ()):
            E.hit = True; t = f.text(); assert old in t, 'mutation text missing in %s: %r' % (f.key(), old)
            c = '_m%x' % zlib.crc32((old + '\0' + new).encode())
            if not hasattr(f, c): setattr(f, c, Parser(t.replace(old, new, 1)).block())
            body = getattr(f, c)
        env = {n: cp(E.typed(a, t)) for (n, t), a in zip(f.params, args)}
        try: r = yield from Frame(E, f, [env], this).block(body)
        except Ret as x: r = x.v
        return E.typed(r, f.ret)
    def typed(E, a, t): return conv(a, *IT[t]) if t in IT and t != 'Bool' and isinstance(a, I) else a
    def alloc(E, n): a = E.brk = (E.brk + 15) // 16 * 16; E.brk += n; return a
    def glob(E, n, near):
        if n not in E.globs:
            for rel in sorted(src().files, key=lambda r: src().rank(r, near)):
                m = re.search(r'^[^\n/]*\b(?:var|let)\s+%s\b\s*(?::\s*([\w<>, $]+?))?\s*=\s*(\S+)' % re.escape(n), src().files[rel], re.M)
                if m: break
            else: raise Unsupported('unknown name ' + n)
            t = re.sub(r'VArray<(\w+),.*', r'\1', fty((m.group(1) or '').replace(' ', ''), m.group(2)))
            E.globs[n] = (0x4000_0000 + 0x400 * len(E.globs), t)
        return E.globs[n]
    def gld(E, n, a, t):
        w, s = IT.get(t, (64, 0))
        if E.mode == 'trace': r = bv('glob_' + n, w, s); E.trace.append(('gld:' + n, [], r)); return r
        return E.rd(a, w, s)
    def gst(E, n, a, t, v):
        w = IT.get(t, (64, 0))[0]
        if E.mode == 'trace': E.trace.append(('gst:' + n, [conv(v, w)], None))
        else: E.wr(a, conv(v, w).v, w)
    def event(E, n, args, near):
        f = src().find(n.lstrip('.'), near); t = f.ret if f else 'UInt64'; w, s = IT.get(t, (64, 0)); r = E.new(w, s, 'ret_' + n)
        if t == 'Bool': r = z3.Bool('retb_%s_%d' % (n, E.fresh))
        E.trace.append((n, [a.a if isinstance(a, P) else a for a in args], r)); return r
    def bits(E, mn, x):
        x = conv(x, 64).z()
        if mn == 'rbit': return I(simp(z3.Concat(*[z3.Extract(i, i, x) for i in range(64)])))
        r = z3.BitVec('undef_dest', 64) if mn != 'clz' else z3.BitVecVal(64, 64)
        for i in (range(63, -1, -1) if 'bsf' in mn else range(64)):
            r = z3.If(z3.Extract(i, i, x) == 1, z3.BitVecVal(63 - i if mn == 'clz' else i, 64), r)
        return I(simp(r))
from frame import Frame
