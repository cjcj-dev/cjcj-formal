#!/usr/bin/env python3
import sys, time

start = time.perf_counter()
sys.dont_write_bytecode = True
from engine import HERE, models, verify
import keys, substitution, cycles, layouts, dispatch

if __name__ == "__main__":
    verify()
    n = len(models)
    print(
        f"PASS {HERE.name}: {n} proofs UNSAT, {n} negative controls caught ({time.perf_counter()-start:.3f}s)"
    )
