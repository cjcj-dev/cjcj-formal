#!/usr/bin/env python3
import sys, time
sys.dont_write_bytecode=True
start=time.monotonic()
import multiprocessing as mp
import os, json
from source import verify, HERE, SUITE
from models import cases
from bmc import Slice, solve

def run(i):
    c=cases[i]
    results=[]
    for neg in (False,True):
        src=Slice(c,neg)
        m=c.build(src,*c.args)
        if c.key not in src.used: raise ValueError(c.key)
        result,trace=solve(m,neg,'--traces' in sys.argv)
        results.append(result)
        if result!=('sat' if neg else 'unsat'):
            raise ValueError((c.name,neg,result,trace))
    return (c.name,m.k,trace,sorted(src.used))

def main():
    verify(cases)
    traces={}
    jobs=min(int(os.getenv('BMC_JOBS','6')),len(os.sched_getaffinity(0)))
    with mp.get_context('fork').Pool(jobs) as pool:
        for c,(name,k,trace,used) in zip(cases,pool.imap(run,range(len(cases)))):
            print(f'[PASS] {name}/fixed: z3 UNSAT (k={k}, {c.claim})')
            print(f"[PASS] {name}/neg: z3 SAT ({c.old} -> {c.new or 'delete'})")
            if trace: traces[name]=dict(symbols=used,trace=trace)
    if traces: (HERE/'mutants.json').write_text(json.dumps(traces,indent=2)+'\n')
    print(f'PASS {SUITE}: {len(cases)} proofs UNSAT, {len(cases)} negative controls caught ({time.monotonic()-start:.2f}s)')

if __name__=='__main__': main()
