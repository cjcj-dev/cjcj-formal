#!/usr/bin/env python3
"""External Wave 34 source-to-semantics validation."""

import sys
import time

start = time.monotonic()
sys.dont_write_bytecode = True
import multiprocessing as mp
import os

import z3 as z

import core


def build():
    import chir
    import codegen
    import layouts
    import passes
    import wasm

    for module in (chir, codegen, wasm, layouts, passes):
        module.build()


def solve(index):
    c = core.cases[index]
    s = z.Solver()
    s.set(timeout=5000)
    s.add(*c.pre)
    queries = [(c.fixed, z.unsat, "fixed"), (c.neg, z.sat, "neg")]
    if c.guard is not None:
        queries.append((c.guard, z.sat, "guard_reachable"))
    for query, expected, phase in queries:
        s.push()
        s.add(z.simplify(query, som=True))
        status = s.check()
        if status != expected:
            info = (
                s.model()
                if status == z.sat
                else s.reason_unknown()
                if status == z.unknown
                else "mutant survived"
                if phase == "neg"
                else "unreachable guard"
            )
            return f"[FAIL] {c.anchor['model']}/{phase}: z3 {status} ({info})"
        s.pop()
    return None


def main():
    build()
    core.validate()
    failures = 0
    workers = min(6, os.cpu_count() or 1)
    # Workers inherit the read-only AST inventory, never send Z3 ASTs across a pipe.
    with mp.get_context("fork").Pool(workers) as pool:
        for c, failure in zip(core.cases, pool.imap(solve, range(len(core.cases)))):
            if failure:
                print(failure)
                failures += 1
                continue
            name = c.anchor["model"]
            print(f"[PASS] {name}/fixed: z3 UNSAT ({c.summary})")
            print(f"[PASS] {name}/neg: z3 SAT ({c.mutation})")
    if failures:
        return 1
    n = len(core.cases)
    print(
        f"PASS {core.SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic() - start:.3f}s)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
