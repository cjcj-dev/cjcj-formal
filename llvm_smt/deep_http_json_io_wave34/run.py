#!/usr/bin/env python3
import sys, time, multiprocessing
sys.dont_write_bytecode=True
start=time.monotonic()
from core import *

def prove(name):
    anchor,pre,positive,negative,change=jobs[name]
    solver=Solver()
    solver.set(timeout=5000)
    solver.add(pre)
    for label,post,want in [('fixed',positive,unsat),('neg',negative,sat)]:
        solver.push()
        solver.add(Not(post))
        result=solver.check()
        if result!=want:
            detail=solver.model() if result==sat else solver.reason_unknown() if result==unknown else 'mutant survived'
            raise RuntimeError(f'{name}/{label} {result} {detail}')
        solver.pop()
    return (f"[PASS] {name}/fixed: z3 UNSAT ({anchor['symbol']} {name.replace('_',' ')})\n"
            f"[PASS] {name}/neg: z3 SAT ({change})")

if __name__=='__main__':
    validate(build())
    with multiprocessing.get_context("fork").Pool(min(4,os.cpu_count() or 1)) as pool:
        for pair in pool.imap(prove,jobs,chunksize=1): print(pair)
    elapsed=time.monotonic()-start
    print(f"PASS {SUITE}: {len(jobs)} proofs UNSAT, {len(jobs)} negative controls caught ({elapsed:.3f}s)")
