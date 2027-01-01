#!/usr/bin/env python3
import sys, time
from paired_smt import check_z3
sys.dont_write_bytecode = True
start = time.perf_counter()
from core import *

def build():
    import constants, ranges, transforms, lowering
    for module in (constants, ranges, transforms, lowering):
        module.build()

def verify(name, case):
    _, summary, mutation, pre, bad, mutant = case
    solver = z.Solver()
    solver.set(timeout=5000)
    solver.add(pre)
    for tag, expr, expected, explanation in [('fixed',bad,z.unsat,summary),('neg',mutant,z.sat,mutation)]:
        solver.push()
        solver.add(expr)
        result = check_z3(solver)
        if result != expected:
            reason = solver.reason_unknown() if result == z.unknown else (solver.model() if result == z.sat else '')
            raise RuntimeError(f'{name}/{tag}: {result} {reason}')
        print(f'[PASS] {name}/{tag}: z3 {str(result).upper()} ({explanation})', flush=True)
        solver.pop()

if __name__ == '__main__':
    build()
    check_inputs()
    if sum(case[0]['file'].startswith(CG) for case in cases.values()) < 30:
        raise RuntimeError('insufficient codegen coverage')
    for name, case in cases.items():
        verify(name, case)
    n = len(cases)
    if n < 120:
        raise RuntimeError('insufficient coverage')
    print(f'PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.perf_counter()-start:.3f}s)')
