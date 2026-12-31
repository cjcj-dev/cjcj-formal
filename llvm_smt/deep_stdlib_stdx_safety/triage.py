import os, tempfile
import sys, collections, json, multiprocessing as mp
import src, sx, front
from z3 import is_true
NEED = {'c': ('leak', 'df', 'uaf', 'null', 'heap'), 'cj': ('index', 'lock', 'shift', 'div')}
def one(a):
    repo, rel, i = a
    row = src.load(repo, rel)[1][i]
    try:
        ex = sx.auto(repo, rel, row)
    except front.Unsupported as e: return (a, 'unsup ' + str(e)[:40], [])
    except Exception as e: return (a, 'ERR %s %s' % (type(e).__name__, str(e)[:70]), [])
    out = []
    for c in NEED['cj' if rel.endswith('.cj') else 'c']:
        f = sx.law(ex, c)
        if f is None: continue
        r, m = sx.check(f, 1500)
        note = ''
        if r == 'sat': note = '; '.join(sorted({n for k, g, n in ex.ob if k == c and is_true(m.eval(g, True))}))[:90]
        out.append((c, r, note))
    return (a, row['qualified'], out)
def jobs(pats):
    for repo, ps in pats:
        for p in ps:
            for f in sorted(src.ROOT[repo].glob(p)):
                rel = str(f.relative_to(src.ROOT[repo]))
                if 'test' in rel.lower(): continue
                for i, row in enumerate(src.load(repo, rel)[1]):
                    if row['has_body'] and row['kind'] not in ('class', 'struct', 'enum', 'interface', 'extend'): yield repo, rel, i
SETS = {'c': [('cangjie-stdx', ['src/stdx/net/tls/**/*.c', 'src/stdx/crypto/**/*.c', 'src/stdx/encoding/json/**/*.c'])],
 'cj': [('cangjie-stdx', ['src/stdx/crypto/**/*.cj', 'src/stdx/net/**/*.cj', 'src/stdx/encoding/json/**/*.cj']), ('cangjie-runtime', ['stdlib/libs/std/%s/**/*.cj' % x for x in 'core collection fs net sync'.split()])]}
if __name__ == '__main__':
    k = sys.argv[1]
    J = list(jobs(SETS[k]))
    with mp.Pool(28) as p: R = p.map(one, J, chunksize=4)
    json.dump(R, open(os.path.join(tempfile.gettempdir(), f'tri_{k}.json'), 'w'))
    err = collections.Counter(x[1] for x in R if x[1][:3] in ('ERR', 'uns'))
    print(len(R), 'errors', sum(err.values())); [print(' ', n, e) for e, n in err.most_common(9)]
    c = collections.Counter((o[0], o[1]) for x in R for o in x[2]); print(sorted(c.items()))
    for a, q, o in R:
        for z in o:
            if z[1] != 'unsat': print(a[1].split('stdx/')[-1].split('std/')[-1], src.load(a[0], a[1])[1][a[2]]['line'], q, *z)
