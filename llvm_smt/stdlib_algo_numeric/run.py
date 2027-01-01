#!/usr/bin/env python3
import time, sys
start=time.monotonic()
sys.dont_write_bytecode=True
import multiprocessing as mp
from vc import *
import tables, sorting, numeric, encoding
GROUPS=[tables.swiss,tables.sequences,tables.trees,tables.links,sorting.ordering,numeric.limbs,numeric.decimals,numeric.floats,encoding.utf8,encoding.endian,encoding.radix]

def solve(index):
    a,(line,old,new),pre,fixed,mut=cases[index]
    name=a['model']
    solver=z.Solver()
    solver.set(timeout=5000)
    solver.add(pre)
    for claim,expected,label in [(fixed,z.unsat,'fixed'),(mut,z.sat,'neg')]:
        solver.push()
        solver.add(Not(claim))
        result=solver.check()
        if result!=expected:
            detail=solver.model() if result==z.sat else solver.reason_unknown() if result==z.unknown else 'mutant survived'
            return False,f'[FAIL] {name}/{label}: z3 {result} {detail}'
        solver.pop()
    return True,(f"[PASS] {name}/fixed: z3 UNSAT ({a['symbol']} {name.replace('_',' ')})\n"
                 f"[PASS] {name}/neg: z3 SAT (line {line} replace {old!r} with {new!r})")

def build():
    for fn in GROUPS: fn()
    anchors=[c[0] for c in cases]
    if len({a['model'] for a in anchors})!=len(anchors): raise ValueError('duplicate model')
    return dict(suite=SUITE,repo=REPO,anchors=anchors)

def main():
    manifest=build()
    if manifest!=json.loads((HERE/'anchors.json').read_text()): raise ValueError('anchor drift')
    with mp.get_context('fork').Pool(10) as pool:
        results=pool.map(solve,range(len(cases)),chunksize=1)
    for _,msg in results: print(msg)
    n=len(cases)
    if not all(ok for ok,_ in results) or n<120: return 1
    print(f'PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic()-start:.3f}s)')
    return 0

if __name__=='__main__': sys.exit(main())
