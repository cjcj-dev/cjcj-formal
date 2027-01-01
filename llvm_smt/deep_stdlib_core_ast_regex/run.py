#!/usr/bin/env python3
import sys
sys.dont_write_bytecode=True
import json
import time
from pathlib import Path
start=time.monotonic()
from engine import *
from source import HERE

def build():
    import core, algebra, regex_cases, syntax, reflection, cli, sampling, platform_cases

def verify():
    build()
    if manifest()!=json.loads((HERE/'anchors.json').read_text()) or pins!=json.loads((HERE/'pins.json').read_text()):
        raise RuntimeError('Source or manifest drift. Review the affected models.')
    if len(cases)<120: raise RuntimeError('Incomplete suite')
    solver=Solver()
    solver.set(timeout=5000)
    for key,(spec,mutation,vc) in cases.items():
        for flag,mode,want,label in [(False,'fixed',unsat,spec),(True,'neg',sat,mutation)]:
            solver.push()
            solver.add(substitute(vc,(M,BoolVal(flag))))
            result=solver.check()
            if result!=want:
                print('[FAIL]',key,mode,result,solver.model() if result==sat else solver.reason_unknown())
                return 1
            print(f'[PASS] {key}/{mode}: z3 {str(result).upper()} ({label})')
            solver.pop()
    seconds=time.monotonic()-start
    print(f'PASS {SUITE}: {len(cases)} proofs UNSAT, {len(cases)} negative controls caught ({seconds:.3f}s)')
    return 0

if __name__=='__main__':
    sys.exit(verify())
