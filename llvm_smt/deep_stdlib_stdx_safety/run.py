#!/usr/bin/env python3
"""Replay every proof and its negative control against the checked-out sources. Exit 0 only when all pass."""
import sys, time, multiprocessing as mp
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import z3
import anchors, front, mutate, specs, src, sx

LAW = dict(leak='every owned native object is released or handed over on every exit', df='no native object is released twice',
           null='no fallible allocation is dereferenced before its null check', heap='no write past the allocated size',
           lock='lock and unlock balance on every exit', res='pinned arrays and native memory are released on every exit',
           index='every index and slice is in range for any argument', div='no division by zero for any argument', shift='every shift amount is below the operand width')
M = list(anchors.models())


def settle(x, mutant):
    """One retry with another seed when a busy machine pushes a check past its 30 s limit. A second unknown fails."""
    k = specs.verify(x, mutant)[0]
    if k == 'unknown':
        z3.set_param('smt.random_seed', 7)
        z3.set_param('sat.random_seed', 7)
        k = specs.verify(x, mutant)[0]
    return k


def one(i):
    id, repo, rel, row, kind, x = M[i]
    try:
        if kind == 'dom':
            law, why = x['law'], f'{x["mut"][0]!r} -> {x["mut"][1]!r}'
            a, b = settle(x, False), settle(x, True)
        else:
            law, why = LAW[x['law']], x['why']
            if row is None:
                raise KeyError('declaration moved: ' + x['qualified'])
            tree = front.parse(src.text(repo, rel, row)[1], not rel.endswith('.cj'))
            f = sx.law(sx.auto(repo, rel, row, tree), x['law'])
            g = sx.law(sx.auto(repo, rel, row, mutate.apply(tree, x['at'], x['op'])), x['law'])
            a, b = (sx.check(f)[0] if f else 'missing'), (sx.check(g)[0] if g else 'missing')
    except Exception as e:
        return id, 'error', 'error', f'{type(e).__name__}: {e}', ''
    return id, a, b, law, why


def main():
    t = time.time()
    with mp.Pool(min(30, mp.cpu_count())) as p:
        R = p.map(one, range(len(M)), chunksize=4)
    ok = neg = 0
    for id, a, b, law, why in R:
        law, why = ' '.join(law.split()), ' '.join(why.split())
        ok += a == 'unsat'
        neg += b == 'sat'
        print(f'[{"PASS" if a == "unsat" else "FAIL"}] {id}/fixed: z3 {a.upper()} ({law})')
        print(f'[{"PASS" if b == "sat" else "FAIL"}] {id}/neg: z3 {b.upper()} ({why})')
    good = ok == neg == len(M)
    print(f'{"PASS" if good else "FAIL"} deep_stdlib_stdx_safety: {ok} proofs UNSAT, {neg} negative controls caught ({time.time() - t:.1f}s)')
    return 0 if good else 1


if __name__ == '__main__':
    sys.exit(main())
