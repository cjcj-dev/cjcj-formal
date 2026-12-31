#!/usr/bin/env python3
"""cangjie-stdx VCGen suite.  run.py: re-extract from source and re-prove every anchor.  run.py --emit: rebuild anchors.json."""
import bisect, collections, json, os, re, signal, sys, time
from multiprocessing import Pool
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get('SC_DIR', str(Path(__file__).resolve().parents[2] / "engines/symbol_coverage_engine"))]
sys.setrecursionlimit(6000)
import symbol_coverage as sc
import z3
import cjparse as C
import vcgen as G

ROOT = Path(os.environ.get('STDX_ROOT', Path(__file__).resolve().parents[3] / "cangjie-stdx"))
SUITE = 'vcgen_stdx'


def files():
    return [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / 'src/stdx').rglob('*')) if p.is_file() and sc.production(p.relative_to(ROOT))]


def on_alarm(*_):
    raise G.Unsupported('wall budget')


signal.signal(signal.SIGALRM, on_alarm)


def check(fs):
    s = z3.Solver(); s.set('timeout', 5000); s.add(*fs); return s.check(), s


def params(toks, native):
    """parameter name -> type, from the declaration's parameter list tokens"""
    out, i, d, cur = {}, 0, 0, []
    groups = []
    for x in toks:
        w = x[1]
        if x[0] == 'op': d += (w in '([{<') - (w in ')]}>')
        if w == ',' and d == 0: groups.append(cur); cur = []
        else: cur.append(x)
    if cur: groups.append(cur)
    for g in groups:
        ws = [x[1] for x in g]
        if native:
            ids = [x[1] for x in g if x[0] == 'id']
            if len(ids) >= 2 and '(' not in ws: out[ids[-1]] = ' '.join(ids[:-1]) + '*' * (ws.count('*') + ws.count('['))
        elif ':' in ws:
            k = ws.index(':'); nm = [x[1] for x in g[:k] if x[0] == 'id'][-1]
            t = ws[k + 1:];
            if '=' in t: t = t[:t.index('=')]
            if '@' in t: t = t[:t.index('@')]
            out[nm.strip('`')] = ''.join(t)
    return out


def subst(e, f):
    r = f(e)
    if r is not None: return r
    if isinstance(e, tuple): return tuple(subst(x, f) if isinstance(x, (tuple, list)) else x for x in e)
    if isinstance(e, list): return [subst(x, f) for x in e]
    return e


def owners(t, pairs):
    """(open, close, name, {field: type}) for each type declaration"""
    out = []
    for i, x in enumerate(t):
        if x[0] == 'id' and x[1] in ('class', 'struct', 'extend', 'interface', 'enum') and i + 1 < len(t):
            j = i + 1
            while j < len(t) and t[j][1] not in ('{', ';', '}'): j += 1
            if j not in pairs or t[j][1] != '{': continue
            k = j + 1; F = {}
            nm = next((y[1] for y in t[i + 1:j] if y[0] == 'id'), '')
            while k < pairs[j]:
                w = t[k][1]
                if w in '([{' and k in pairs and t[k][0] == 'op':
                    if w == '(' and t[k - 1][1] == nm:
                        for q in range(k, pairs[k]):
                            if t[q][1] in ('let', 'var') and t[q + 2][1] in (':', '!'):
                                z = q + 3 + (t[q + 2][1] == '!'); p = C.P(t[z:pairs[k] + 1], False); F[t[q + 1][1]] = '%primary%' + p.type_()
                    k = pairs[k] + 1; continue
                if w in ('let', 'var') and t[k][0] == 'id' and t[k + 1][0] == 'id':
                    ty = ''
                    if t[k + 2][1] == ':':
                        p = C.P(t[k + 3:pairs[j] + 1], False); ty = p.type_()
                    elif t[k + 2][1] == '=': ty = {'num': 'Int64' if re.fullmatch(r'[\d_]+|0x[\da-fA-F_]+', t[k + 3][1]) else '', 'str': 'String'}.get(t[k + 3][0], 'Bool' if t[k + 3][1] in ('true', 'false') else '')
                    F[t[k + 1][1].strip('`')] = ty
                k += 1
            out.append((j, pairs[j], nm, F))
    return out


FLIP = {'==': '!=', '!=': '==', '<': '>=', '>': '<=', '<=': '>', '>=': '<', '&&': '||', '||': '&&'}


class Sym:
    def __init__(s, native, y, pars, F, pre=()): s.c, s.y, s.p, s.F = native, y, pars, F

    def run(s, body, pars=None, stores=False, seed=()):
        ex = G.Exec(s.c, pars if pars is not None else s.p, {k: v.replace('%primary%', '') for k, v in s.F.items()})
        st = G.St()
        if stores: ex.stores = True
        init = {f: ex.load(st, f) for f in seed}
        outs = ex.stmt(body, st)
        rets = [(a, v) for a, v in ex.rets + outs]
        return ex, rets, init


def all_paths(rets, goal):
    """negated contract over all normal paths: some path reaches exit with the contract broken"""
    return [z3.Or([z3.And([f for f, _ in a.pc] + [z3.Not(goal(a, v))]) for a, v in rets])] if rets else None


def pair(S, body, seed, goal, muts, **kw):
    """prove goal on body, then on the first AST mutant that Z3 refutes"""
    ex, rets, init = S.run(body, seed=seed, **kw)
    if not rets: return None
    try: q = all_paths(rets, lambda a, v: goal(ex, init, a, v))
    except (z3.Z3Exception, KeyError, AttributeError, IndexError): return None
    if check(q)[0] != z3.unsat: return None
    if check([z3.Or([z3.And([f for f, _ in a.pc] or [z3.BoolVal(True)]) for a, _ in rets])])[0] != z3.sat: return None
    for name, m in muts:
        try:
            ex, rets, init = S.run(m, seed=seed, **kw)
            if rets and check(all_paths(rets, lambda a, v: goal(ex, init, a, v)))[0] == z3.sat: return name
        except (z3.Z3Exception, KeyError, AttributeError, IndexError, G.Unsupported): pass
    return None


def same(a, b): return a.t == b.t if a is not None and a.t.sort() == b.t.sort() else z3.BoolVal(False)


def swaps(body, target, others):
    """mutants replacing one read of `target` by a sibling"""
    out = []
    for o in others[:3]:
        def f(e, o=o):
            if isinstance(e, tuple) and e and e[0] == 'id' and e[1] == target: return ('id', o) + e[2:]
            if isinstance(e, tuple) and e and e[0] == 'mem' and e[2] == target: return e[:2] + (o,) + e[3:]
        out.append((f'read of {target} replaced by {o}', subst(body, f)))
    return out


def contracts(S, y, body, get, sett):
    """[(kind, detail, mutant)] for the applicable, proved, body-independent contracts"""
    out = []; n = y['name']; F = {k: v for k, v in S.F.items()}; nf = collections.defaultdict(list)
    for f in F: nf[G.norm(f)].append(f)
    stem = {G.norm(n)} | ({G.norm(re.sub(r'^(get|is|has)', '', n))} if re.match(r'(get|is|has)[A-Z]', n) else set())
    g = get or (body if y['kind'] == 'func' and not S.p else None)
    if g and not S.c:
        for f in [f for k in stem for f in nf.get(k, ())]:
            sib = [x for x in F if x != f and F[x] == F[f]] or [x for x in F if x != f] or ['__other']
            m = pair(S, g, [f], lambda ex, i, a, v: same(v, i[f]), swaps(g, f, sib))
            if m: out.append(('accessor', f'returns field {f}', m)); break
        else:
            for k in ([n[3].lower() + n[4:]] if re.match(r'get[A-Z]', n) else []) + [n]:
                pth = f'posInfos.{k}'
                def goal(ex, i, a, v): return z3.And(z3.BoolVal(v.call[0] in ('CodePositionRange', 'createOptionalTokenRange')), v.call[1][0] == i[pth].t)
                m = pair(S, g, [pth], goal, swaps(g, k, ['otherPos']))
                if m: out.append(('accessor', f'range starts at {pth}', m)); break
    if sett and get:
        nm, sb = sett
        ex, rets, _ = S.run(get); f = None
        for x in F:
            if rets and all(v is not None and str(v.t) == f'{x}@0' for _, v in rets): f = x
        if f:
            def drop(e):
                if isinstance(e, tuple) and e and e[0] == 'assign' and e[2][-0 or 0] in ('id', 'mem') and (e[2][1] == f or e[2][0] == 'mem' and e[2][2] == f): return ('opaque', 'dropped')
            m = pair(S, sb, [nm], lambda ex, i, a, v: same(a.env.get('store:' + f), i[nm]), [(f'store to {f} dropped', subst(sb, drop))], pars={nm: F[f].replace('%primary%', '')}, stores=True)
            if m is None:
                pass
            else: out.append(('setter', f'set then get through {f}', m))
    if y['kind'] in ('init', 'primary init') and S.p:
        ok = []; mm = None
        for p in S.p:
            for f in nf.get(G.norm(p), ()):
                if F[f].startswith('%primary%'): continue
                def drop(e):
                    if isinstance(e, tuple) and e and e[0] == 'assign' and (e[2][0] == 'id' and e[2][1] == f or e[2][0] == 'mem' and e[2][2] == f): return ('opaque', 'dropped')
                def goal(ex, i, a, v):
                    w = next((a.env[k] for k in ('store:this.' + f, 'store:' + f) if k in a.env), None)
                    return same(w, i[p]) if w else z3.BoolVal(False)
                m = pair(S, body, [p], goal, [(f'store to {f} dropped', subst(body, drop))], stores=True)
                if m: ok.append(f); mm = mm or m
        if ok: out.append(('ctor', f'{len(ok)} parameter field stores', mm))
    if y['kind'] in ('func', 'native', 'operator func') and S.p and len(body[1]) == 1:
        e = body[1][0]; e = e[1] if e[0] == 'ret' else e
        while e and e[0] in ('do1', 'cast'):
            e = e[2][1][0] if e[0] == 'do1' and len(e[2][1]) == 1 else e[2] if e[0] == 'cast' else None
            if e and e[0] == 'ret': e = e[1]
        if e and e[0] == 'call' and e[1][0] in ('id', 'mem'):
            cal = e[1][1] if e[1][0] == 'id' else e[1][2]; a, b = G.norm(cal), G.norm(n); ps = list(S.p)
            b2 = re.sub(r'^(cj|dyn|cjtls)+', '', b); a2 = re.sub(r'^(cj|dyn|cjtls)+', '', a)
            self_call = e[1][0] == 'id' and cal == n and not S.c
            if (a == b or len(a2) > 3 and a2 == b2) and not self_call and len(e[2]) >= len(ps):
                def goal(ex, i, st, v): return z3.And([v.call[1][q] == i[p].t if v.call[1][q].sort() == i[p].t.sort() else z3.BoolVal(False) for q, p in enumerate(ps)])
                def mut(x):
                    if x is e:
                        r = list(e[2])
                        if len(ps) > 1: r[0], r[1] = r[1], r[0]
                        else: r[0] = (None, ('opaque', 'wrong'))
                        return e[:2] + (r,) + e[3:]
                ret = ('block', [('ret', e, 0)])
                m = pair(S, ret, ps, goal, [('arguments reordered' if len(ps) > 1 else 'argument replaced', subst(ret, mut))])
                if m: out.append(('forward', f'delegates to {re.sub(chr(92)+"W","",cal)} with {len(ps)} ordered parameters', m))
    if y['kind'] == 'operator func' and len(S.p) == 1 and n in ('==', '!=', '<', '>', '<=', '>='):
        p = next(iter(S.p)); want = n in ('==', '<=', '>=')
        b = subst(body, lambda e: ('id', 'this') + e[2:] if isinstance(e, tuple) and e and e[0] == 'id' and e[1] == p else None)
        ops = []
        def seen(e):
            if isinstance(e, tuple) and e and e[0] == 'bin' and e[1] in FLIP: ops.append(e)
        subst(b, seen)
        ms = [(f'comparison flipped', subst(b, lambda e, o=o: ('bin', FLIP[o[1]]) + o[2:] if e is o else None)) for o in ops]
        m = pair(S, b, [], lambda ex, i, a, v: ex.bo(v) == z3.BoolVal(want), ms, pars={})
        if m: out.append(('equality', 'reflexive on equal operands' if want else 'irreflexive on equal operands', m))
    return out


def safety(S, bodies):
    ok, bad = [], []; proved_plain = 0; total = 0
    for body, extra in bodies:
        ex, _, _ = S.run(body, pars={**S.p, **extra}); sites = collections.defaultdict(list)
        for v in ex.vcs: sites[v.pos, v.kind].append(v)
        total += len(sites)
        for (pos, kind), vs in sites.items():
            res = None; mut = None; live = False
            for v in vs[:40]:
                sv = z3.Solver(); sv.set('timeout', 5000)
                sel = [z3.Bool(f'guard?{q}') for q in range(len(v.pc))]; gi = [q for q, (_, g) in enumerate(v.pc) if g]; hard = set(gi)
                sv.add([z3.Implies(sel[q], f) if q in hard else f for q, (f, _) in enumerate(v.pc)])
                sv.push(); sv.add(z3.Not(v.goal)); rr = sv.check(*[sel[q] for q in gi])
                if rr != z3.unsat: res = (rr, sv, v); break
                if mut is None and gi:
                    core = {str(c) for c in sv.unsat_core()}
                    for q in [q for q in reversed(gi) if str(sel[q]) in core][:4]:
                        if sv.check(*[sel[z] for z in gi if z != q]) == z3.sat: mut = 'one path guard dropped'; break
                    else:
                        if core and sv.check() == z3.sat: mut = f'{len(gi)} path guards dropped'
                sv.pop()
                if not live and sv.check(*[sel[q] for q in gi]) == z3.sat: live = True
            if res is None and len(vs) <= 40 and live and mut: ok.append((kind, pos, mut))
            elif res is None: proved_plain += 1
            elif res[0] == z3.sat:
                m = res[1].model(); bad.append((kind, pos, sum(g for _, g in res[2].pc), ', '.join(f'{d}={m[d]}' for d in [d for d in sorted(m.decls(), key=str) if not str(d).startswith('guard?')][:8])))
    return ok, bad, proved_plain, total


def analyse(job):
    rel, part, parts = job
    src = (ROOT / rel).read_text(errors='replace'); nat = not rel.endswith('.cj'); rows = sc.extract_symbols(src, nat)
    out = []; nl = [0] + [m.end() for m in re.finditer('\n', src)]
    ln = lambda p: bisect.bisect_right(nl, p)
    t = C.tokenize(src, nat); off = [x[2] for x in t]
    stk, pairs = [], {}
    for i, x in enumerate(t):
        if x[0] == 'op' and x[1] in '([{': stk.append(i)
        elif x[0] == 'op' and x[1] in ')]}' and stk: j = stk.pop(); pairs[j] = i; pairs[i] = j
    own = [] if nat else owners(t, pairs)
    for num, y in enumerate(rows):
        if num % parts != part: continue
        t1 = time.time()
        r = dict(file=rel, line=y['line'], symbol=y['qualified'], kind=y['kind'], status='abstract', vcs=[], bad=[])
        out.append(r)
        if not y['has_body']: continue
        # Discovery can skip expensive candidates. Replay must discharge
        # all frozen obligations, even on a shared CI runner.
        signal.setitimer(signal.ITIMER_REAL, 12 if '--emit' in sys.argv else 120)
        try:
            i = bisect.bisect_left(off, nl[y['line'] - 1] + y['column'] - 1); j = i; pr = None
            while t[j][1] != '{' or t[j][0] != 'op':
                if t[j][1] in ('(', '[') and t[j][0] == 'op':
                    if t[j][1] == '(' and pr is None and not (y['kind'] == 'operator func' and t[j + 1][1] == ')' and t[j + 2][1] == '('): pr = t[j + 1:pairs[j]]
                    j = pairs[j]
                j += 1
            F = {}
            hit = [o for o in own if o[0] < i < o[1]]
            if hit:
                o = max(hit); F = dict(o[3])
                for q in own:
                    if q[2] == o[2] and q is not o: F = {**q[3], **F}
            S = Sym(nat, y, params(pr or [], nat) if y['kind'] != 'prop' else {}, F); get = sett = body = None
            if y['kind'] == 'prop':
                k = j + 1; bodies = []
                while k < pairs[j]:
                    if t[k][1] in ('get', 'set') and t[k + 1][1] == '(':
                        c = pairs[k + 1]; arg = [x[1] for x in t[k + 2:c] if x[0] == 'id'][:1]; b = c + 1
                        while t[b][1] != '{': b += 1
                        q = C.P(t[b:pairs[b] + 1], False).block()
                        if t[k][1] == 'get': get = q; bodies.append((q, {}))
                        elif arg: sett = (arg[0], q); bodies.append((q, {arg[0]: ''}))
                        k = pairs[b]
                    k += 1
            else: body = C.P(t[j:pairs[j] + 1], nat).block(); bodies = [(body, {})]
            r['status'] = 'analysed'
            cs = contracts(S, y, body, get, sett) if get or body else []
            ok, bad, plain, total = safety(S, bodies)
            r.update(vcs=cs + [(f'safety:{k}', f'line {ln(p)}', m) for k, p, m in ok], bad=[(k, ln(p), g, m) for k, p, g, m in bad], plain=plain, total=total)
        except (C.ParseError, G.Unsupported, RecursionError, KeyError, IndexError, z3.Z3Exception, AttributeError, TypeError, ValueError) as x:
            r['status'] = f'{type(x).__name__}: {str(x)[:60]}'
        finally: signal.setitimer(signal.ITIMER_REAL, 0)
        r['sec'] = round(time.time() - t1, 2)
    return out


def report(r, m):
    ks = collections.Counter(k for k, _, _ in r['vcs']); d = ', '.join(f'{k} x{c}' for k, c in sorted(ks.items()))
    k0, _, mu = r['vcs'][0]
    return [f"[PASS] {m}/fixed: z3 UNSAT ({d}; safety sites discharged {sum(c for k, c in ks.items() if k.startswith('safety'))} of {r['total']})", f'[PASS] {m}/neg: z3 SAT ({k0}: {mu})']


def main():
    t0 = time.time(); fl = files()
    fl.sort(key=lambda f: -(ROOT / f).stat().st_size)
    jobs = [(f, k, n) for f in fl for n in [1 + (ROOT / f).stat().st_size // 12000] for k in range(n)]
    with Pool(min(32, os.cpu_count())) as pool: res = [r for rs in pool.imap_unordered(analyse, jobs, 1) for r in rs]
    res.sort(key=lambda r: (r['file'], r['line'], r['symbol']))
    by = {(r['file'], r['line'], r['symbol']): r for r in res}
    if '--emit' in sys.argv:
        A = []; lines = {}
        for i, r in enumerate(res):
            if not r['vcs']: continue
            if r['file'] not in lines: lines[r['file']] = (ROOT / r['file']).read_text(errors='replace').split('\n')
            A.append(dict(model=f"stdx_{i:05d}_{re.sub(chr(92) + 'W', '', r['symbol'].split('.')[-1]) or 'op'}", repo='cangjie-stdx', file=r['file'], line=r['line'], symbol=r['symbol'],
                          pattern=lines[r['file']][r['line'] - 1].strip()[:100], obligations=sorted({k for k, _, _ in r['vcs']})))
        (HERE / 'anchors.json').write_text(json.dumps(dict(suite=SUITE, repo='cangjie-stdx', anchors=A), indent=1) + '\n')
        (HERE / 'analysis.json').write_text(json.dumps(res, indent=0) + '\n')
    anchors = json.loads((HERE / 'anchors.json').read_text())['anchors']; good = fail = 0; buf = []
    for a in anchors:
        r = by.get((a['file'], a['line'], a['symbol']))
        if not r or not r['vcs'] or not set(a['obligations']).issubset(k for k, _, _ in r['vcs']): buf.append(f"[FAIL] {a['model']}: obligation no longer proved ({r['status'] if r else 'missing declaration'})"); fail += 1; continue
        buf += report(r, a['model']); good += 1
    print('\n'.join(buf))
    st = collections.Counter(r['status'].split(':')[0] for r in res); ks = collections.Counter(k for r in res for k in {k for k, _, _ in r['vcs']})
    print(f'inventory: {len(res)}; coverage {100 * good / len(res):.2f}%; status {dict(st)}; by obligation {dict(ks)}')
    print(f"{'FAIL' if fail else 'PASS'} {SUITE}: {good} proofs UNSAT, {good} negative controls caught ({time.time() - t0:.1f}s)")
    return 1 if fail or not good else 0


if __name__ == '__main__': sys.exit(main())
