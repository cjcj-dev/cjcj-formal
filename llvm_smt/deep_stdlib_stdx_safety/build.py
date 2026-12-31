"""Search the scoped packages for provable memory-safety laws with a killing mutant. Writes auto.json and unproven.json."""
import json, multiprocessing as mp
import src, sx, front, mutate, triage

CLS = {'c': ('leak', 'df', 'uaf', 'null', 'heap'), 'cj': ('index', 'lock', 'res', 'div', 'shift')}


def one(a):
    repo, rel, i = a
    row = src.load(repo, rel)[1][i]
    k = 'cj' if rel.endswith('.cj') else 'c'
    res, bad = [], []
    try:
        ex = sx.auto(repo, rel, row)
        tree = front.parse(src.text(repo, rel, row)[1], k == 'c')
    except Exception as e:
        return [], [(rel, row['line'], row['qualified'], 'model', str(e)[:80])]
    todo = {}
    for c in CLS[k]:
        f = sx.law(ex, c)
        if f:
            r, _ = sx.check(f, 1500)
            if r == 'unsat':
                todo[c] = 1
            else:
                bad.append((rel, row['line'], row['qualified'], c, r))
    muts = list(mutate.sites(tree))
    order = {'drop': 0, 'twice': 1, 'false': 2, 'true': 3, 'flip': 4}
    muts.sort(key=lambda m: order[m[1]])
    for at, op, why in muts[:60]:
        if not todo:
            break
        try:
            m = sx.auto(repo, rel, row, mutate.apply(tree, at, op))
        except Exception:
            continue
        for c in list(todo):
            f = sx.law(m, c)
            if f and sx.check(f, 800)[0] == 'sat':
                res.append(dict(repo=repo, file=rel, qualified=row['qualified'], line=row['line'], law=c, at=at, op=op, why=why))
                del todo[c]
    for c in todo:
        bad.append((rel, row['line'], row['qualified'], c, 'no killing mutant'))
    return res, bad


if __name__ == '__main__':
    J = list(triage.jobs(triage.SETS['c'])) + list(triage.jobs(triage.SETS['cj']))
    with mp.Pool(30) as p:
        R = p.map(one, J, chunksize=8)
    ok = [x for r in R for x in r[0]]
    bad = [x for r in R for x in r[1]]
    json.dump(ok, open('auto.json', 'w'))
    json.dump(bad, open('unproven.json', 'w'), indent=0)
    import collections
    print(len(ok), len({(x['file'], x['line']) for x in ok}), collections.Counter((x['file'][-2:], x['law'], ) for x in ok))
    print(collections.Counter((x[0][-2:], x[3], x[4]) for x in bad if x[3] != 'model'))
    for x in bad:
        if x[0].endswith('.c') and x[4] == 'sat': print(x)
