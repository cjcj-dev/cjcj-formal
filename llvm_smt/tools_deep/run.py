#!/usr/bin/env python3
import sys, time
sys.dont_write_bytecode=True
start=time.monotonic()
from core import *
import pm, lint, fmt, lsp, counters, hle

if __name__=='__main__':
    for module in (pm,lint,fmt,lsp,counters,hle):
        module.prove()
    finish(sys.argv[1:]==['--freeze'])
    n=len(anchors)
    if n<120: raise ValueError('insufficient checks')
    print(f'PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic()-start:.3f}s)')
