#!/usr/bin/env python3
"""Wave 34 deep_stdlib_stdx: extract guards from production bodies, prove, then mutate the source text and re-prove."""
import multiprocessing as mp
import sys
import time
import traceback

sys.dont_write_bytecode = True
import z3

import findings
import models_stdlib
import models_stdx
from vc import ANCHORS, body, whole

MODELS = {**models_stdlib.MODELS, **models_stdx.MODELS}
TIMEOUT_MS = 5000


def solve(constraints):
    s = z3.Solver()
    s.set("timeout", TIMEOUT_MS)
    s.add(*constraints)
    r = s.check()
    return r, s.model() if r == z3.sat else None


def check(mid):
    m = MODELS[mid]
    try:
        b, f = body(mid), whole(mid)
        if m["old"] not in b:
            raise LookupError("mutation site not in source: " + m["old"])
        good, _ = solve(m["fn"](b, f))
        # The violation must stay satisfiable once the production guard is mutated.
        bad, cex = solve(m["fn"](b.replace(m["old"], m["new"]), f))
        return mid, str(good), str(bad), str(cex).replace("\n", "")
    except Exception:
        return mid, "error", "error", traceback.format_exc(limit=3)


def witness(name):
    try:
        cs, why = findings.FINDINGS[name]()
        r, m = solve(cs)
        return name, str(r), f"{why}; {str(m)}".replace("\n", "")
    except Exception:
        return name, "error", traceback.format_exc(limit=3)


def main():
    t0 = time.time()
    if set(MODELS) != set(ANCHORS):
        print("[FAIL] anchors.json and models differ:", sorted(set(MODELS) ^ set(ANCHORS)))
        return 1
    with mp.Pool(min(16, mp.cpu_count())) as pool:
        rows = pool.map(check, MODELS, chunksize=1)
        wit = pool.map(witness, findings.FINDINGS, chunksize=1)
    proved = killed = 0
    for mid, good, bad, note in rows:
        m = MODELS[mid]
        ok, ko = good == "unsat", bad == "sat"
        proved, killed = proved + ok, killed + ko
        print(f"[PASS] {mid}/fixed: z3 UNSAT ({m['vc']})" if ok else f"[FAIL] {mid}/fixed: z3 {good} {note}")
        print(f"[PASS] {mid}/neg: z3 SAT ({m['mutant']})" if ko else f"[FAIL] {mid}/neg: z3 {bad} {note}")
    for name, r, note in wit:
        print(f"[{'FINDING' if r == 'sat' else 'FAIL'}] {name}: {r}; {note}")
    ok = proved == killed == len(MODELS) and all(r == "sat" for _, r, _ in wit)
    print(f"{'PASS' if ok else 'FAIL'} deep_stdlib_stdx: {proved} proofs UNSAT, {killed} negative controls caught ({time.time() - t0:.2f}s)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
