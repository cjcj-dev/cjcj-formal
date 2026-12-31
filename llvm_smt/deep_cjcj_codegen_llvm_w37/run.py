#!/usr/bin/env python3
"""Wave 37: codegen / ABI / LLVM passes / runtime-shim proofs over the real sources."""
import os, re, sys, time, multiprocessing as mp
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from paired_smt import FORMAL, check_z3, source_root

ROOTS = {'c': source_root('cjcj'), 'l': source_root('llvm')}
REPO = {'c': 'cjcj', 'l': 'cjcj-llvm'}
sys.path.insert(0, str(FORMAL / 'engines/symbol_coverage_engine'))
import z3, engine as E, symbol_coverage as SC
SUITE, TIMEOUT = 'deep_cjcj_codegen_llvm_w37', 5000
_src, _fn = {}, {}

def source(repo, rel):
    if (repo, rel) not in _src:
        raw = open(f'{ROOTS[repo]}/{rel}', encoding='utf-8').read()
        _src[repo, rel] = raw, E.strip(raw), SC.extract_symbols(raw, native=not rel.endswith('.cj'))
    return _src[repo, rel]
def function(repo, rel, sel):
    if (repo, rel, sel) not in _fn:
        name, _, nth = sel.partition('@'); raw, clean, rows = source(repo, rel)
        c = [r for r in rows if r['name'] == name and r['has_body']]
        if not c or (len(c) > 1 and not nth): raise LookupError(f'{rel}:{sel}: {len(c)} definitions')
        row = c[int(nth) - 1 if nth else 0]; _fn[repo, rel, sel] = E.Fn(clean, row, rel.endswith('.cj')), row
    return _fn[repo, rel, sel]

def load():
    out, where = [], None
    for ln, line in enumerate(open(HERE + '/models.txt'), 1):
        line = line.rstrip('\n')
        if not line.strip() or line.startswith('//'): continue
        if line.startswith('@'): area, repo, rel, sel = line[1:].split(); where = (area, repo, rel, sel); continue
        suf, eff, spec = [x.strip() for x in line.split(';;')]
        kind, _, pat = eff.partition(':'); pat, _, nth = pat.partition('~')
        out.append(dict(id=f"{where[0]}_{where[3].replace('@', '')}_{suf}", repo=where[1], file=where[2], fn=where[3], kind=kind, pat=pat, nth=int(nth or 0), spec=spec, src=ln))
    return out

def query(w, m):
    """[(path condition, spec holds there)] for every site the theorem ranges over"""
    out = []
    for s in w.sites:
        k = m['kind']
        if k in ('true', 'false'):
            if s.kind != 'ret' or s.val is None: continue
            v = E.truth(s.val); pc = z3.And(s.pc, v if k == 'true' else z3.Not(v))
        elif k == 'at':
            if s.kind not in ('simple', 'ret', 'throw', 'hdr') or not re.search(m['pat'], s.text): continue
            pc = s.pc
        elif s.kind == k and re.search(m['pat'], s.text): pc = s.pc
        else: continue
        out.append((pc, E.truth(s.env.ev(E.tokenize(m['spec']))), s.line))
    return out[m['nth'] - 1:m['nth']] if m['nth'] else out
def solve(w, goal):
    s = z3.Solver(); s.set('timeout', TIMEOUT); s.add(goal, *E.axioms(w.atoms)); return check_z3(s, initial_timeout=TIMEOUT), s

def check(m):
    try:
        if m['kind'] == 'num':
            import numeric; return numeric.check(m, function, source, TIMEOUT)
        fn, row = function(m['repo'], m['file'], m['fn']); w = E.Walk(fn)
        before = set(w.atoms); q = query(w, m)
        if not q: return m['id'], False, 'no site matches', '', None
        new = [a for a in w.atoms - before if not re.fullmatch(r'(?:\w+(?:::|\.))+\w+', a)]
        if solve(w, z3.Or([p for p, _, _ in q]))[0] != z3.sat: return m['id'], False, 'vacuous: site unreachable', '', None
        r, s = solve(w, z3.Or([z3.And(p, z3.Not(o)) for p, o, _ in q]))
        if r != z3.unsat: return m['id'], False, f'{r}; atoms only in spec {new}; ' + (str(s.model())[:700] if r == z3.sat else ''), '', None
        lines = sorted({l for _, _, l in q})
        for n, (why, line, toks) in enumerate(E.mutants(w)):
            if n > 400: break
            try: mw = E.Walk(fn, toks); mq = query(mw, m)
            except Exception: continue
            if mq and solve(mw, z3.Or([z3.And(p, z3.Not(o)) for p, o, _ in mq]))[0] == z3.sat:
                return m['id'], True, f"{fn.name}@{','.join(map(str, lines[:4]))}: {m['kind']} {m['pat']} => {m['spec']}", f'line {line}: {why}', row
        return m['id'], False, 'no mutant killed', '', None
    except Exception as e: return m['id'], False, f'{type(e).__name__}: {e}', '', None

def main():
    t = time.time(); models = load(); only = [a for a in sys.argv[1:] if a[0] != '-']
    ids = [m['id'] for m in models]; dup = {i for i in ids if ids.count(i) > 1}
    if dup: print('duplicate ids', dup); return 1
    if only: models = [m for m in models if any(o in m['id'] for o in only)]
    with mp.get_context('fork').Pool(min(len(models), os.cpu_count() or 4)) as p: res = p.map(check, models, chunksize=1)
    good = 0
    for i, ok, fixed, neg, _ in res:
        if ok:
            good += 1
            if '-q' not in sys.argv: print(f'[PASS] {i}/fixed: z3 UNSAT ({fixed})\n[PASS] {i}/neg: z3 SAT ({neg})')
        else: print(f'[FAIL] {i}: {fixed}')
    if '--anchors' in sys.argv:
        import json; a = []
        for m, r in zip(models, res):
            row = r[4]; raw = source(m['repo'], m['file'])[0].split('\n')
            a.append(dict(model=m['id'], repo=REPO[m['repo']], file=m['file'], line=row['line'], symbol=row['qualified'], pattern=raw[row['line'] - 1].strip()))
        json.dump(dict(suite=SUITE, repo='cjcj', anchors=a), open(HERE + '/anchors.json', 'w'), indent=1)
    n = len(models); print(f"{'PASS' if good == n else 'FAIL'} {SUITE}: {good} proofs UNSAT, {good} negative controls caught ({time.time() - t:.1f}s)")
    return 0 if good == n else 1
if __name__ == '__main__': sys.exit(main())
