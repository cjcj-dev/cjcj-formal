#!/usr/bin/env python3
"""Wave 37: cjcj-runtime L0/L1 bodied symbols + hand-written multi-step theorems. See FINDINGS.md."""
import json, multiprocessing as mp, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.dont_write_bytecode = True
SUITE = 'deep_runtime_l0_bmc_w37'
def solve(job):
    kind, i, neg = job
    try:
        import symbols, thm_b, thm_a, thm_c, probes
        from engine import Engine
        if kind == 'S':
            t = symbols.TARGETS[i]; m = symbols.model(t); name = 'sym_%s_%d' % (t['name'], t['line']); mode = 'trace'; kw = {}
            if m is None: return name, 'no contract', '', 0
            h, key, old, new, txt = m
        else:
            t = (thm_a.T + thm_b.T + thm_c.T if kind == 'T' else probes.P_)[i]; name = ('thm_' if kind == 'T' else 'probe_') + t['id']; h, old, new, txt, kw, mode = t['h'], t.get('old'), t.get('new'), t['txt'], t['kw'], 'heap'; key = Engine().lookup(t['fn'], '').key()
        _t = time.time(); E = Engine(muts={key: [(old, new)]} if neg else {}, mode=mode, **kw); r, paths, model, checks = E.explore(h, neg or kind == 'P')
        if os.environ.get("W37_TIMES"): print("T %.1f %s neg=%d paths=%d" % (time.time() - _t, name, neg, paths), file=sys.stderr, flush=True)
        if neg and not E.hit: r = 'mutant not executed'
        if neg: txt = '%s -> %s' % (' '.join(old.split())[:60], ' '.join(new.split())[:60] or '<removed>')
        if kind == 'P': txt += '; ' + ', '.join('%s=%s' % (d, model[d]) for d in sorted(model.decls(), key=str))[:300] if model else ''
        return name, r, '%s; %d paths' % (txt, paths), paths
    except Exception as e: return '%s%d' % (kind, i), 'error %s: %s' % (type(e).__name__, str(e)[:160]), '', 0
def main():
    t0 = time.time(); import symbols, thm_a, thm_b, thm_c, probes
    symbols.src(); n = len(symbols.TARGETS); m = len(thm_a.T) + len(thm_b.T) + len(thm_c.T)
    for f in set(t['file'].replace('packages/', '', 1) for t in symbols.TARGETS): symbols.src().file(f)
    jobs = [(k, i, g) for k, c in (('T', m), ('S', n)) for i in range(c) for g in (False, True)] + [('P', i, False) for i in range(len(probes.P_))]
    with mp.get_context('fork').Pool(min(32, os.cpu_count() or 4)) as p: res = p.map(solve, jobs, chunksize=2)
    good = bad = fail = 0
    for (k, i, g), (name, r, txt, _) in zip(jobs, res):
        if k == 'P': print('[INFO] %s: z3 %s (%s)' % (name, r.upper(), txt)); fail += r != 'sat'; continue
        if r == ('sat' if g else 'unsat'):
            print('[PASS] %s/%s: z3 %s (%s)' % (name, 'neg' if g else 'fixed', r.upper(), txt)); good += not g; bad += g
        else: print('[FAIL] %s/%s: %s (%s)' % (name, 'neg' if g else 'fixed', r, txt)); fail += 1
    dt = time.time() - t0
    if fail: print('FAIL %s: %d failures (%.1fs)' % (SUITE, fail, dt)); return 1
    print('PASS %s: %d proofs UNSAT, %d negative controls caught (%.1fs)' % (SUITE, good, bad, dt)); return 0
if __name__ == '__main__': sys.exit(main())
