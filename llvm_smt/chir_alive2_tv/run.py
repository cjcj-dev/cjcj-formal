#!/usr/bin/env python3
"""Build obligations from source, then replay the SMT-LIB in independent Z3 workers."""

import sys
from paired_smt import check_z3
import time

start = time.monotonic()
sys.dont_write_bytecode = True
import argparse
import json
import multiprocessing
import os

from core import (
    HERE,
    NAME,
    findings,
    models,
    native_widths,
    require,
    spans,
    z,
)


def serialize(expr):
    s = z.Solver()
    s.set(timeout=5000)
    s.add(expr)
    return s.sexpr()


def solve(job):
    key, mode, query = job
    s = z.Solver()
    s.set(timeout=5000)
    s.from_string(query)
    result = check_z3(s)
    expected = z.unsat if mode == "fixed" else z.sat
    detail = ""
    if result == z.unknown:
        detail = s.reason_unknown()
    if result == z.sat and (mode == "finding" or result != expected):
        detail = str(s.model())
    return key, mode, result == expected, str(result), detail


def build():
    import analysis
    import casts
    import layout
    import native
    import wasm

    native_widths()
    for module in (native, wasm, casts, analysis, layout):
        module.build()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--emit", action="store_true", help="regenerate manifests and SMT-LIB after source review"
    )
    args = parser.parse_args()
    build()
    manifest = {"suite": NAME, "repo": "cjcj", "anchors": [v[0] for v in models.values()]}
    jobs = []
    for k, (_, _, _, a, b) in models.items():
        jobs.extend([(k, "fixed", serialize(a)), (k, "neg", serialize(b))])
    jobs.extend((k, "finding", serialize(f)) for k, f in findings.items())
    require(len({q for _, m, q in jobs if m == "fixed"}) == len(models), "duplicate positive query")

    def script(finding):
        return "".join(
            f"; {k}/{m}\n(reset)\n(set-option :timeout 5000)\n{q}(check-sat)\n"
            + ("(get-model)\n" if m == "finding" else "")
            for k, m, q in jobs
            if (m == "finding") == finding
        )

    for name, data in [
        ("anchors.json", json.dumps(manifest, indent=2) + "\n"),
        ("sources.json", json.dumps(spans, indent=2, sort_keys=True) + "\n"),
        ("translation.smt2", script(False)),
        ("findings.smt2", script(True)),
    ]:
        path = HERE / name
        if args.emit:
            path.write_text(data)
        else:
            require(data == path.read_text(), f"{name} drift, review source and extraction")
    counts = {"fixed": 0, "neg": 0, "finding": 0}
    with multiprocessing.get_context("fork").Pool(min(12, os.cpu_count() or 1)) as pool:
        for k, m, ok, res, detail in pool.imap(solve, jobs, chunksize=2):
            if not ok:
                print(f"[FAIL] {k}/{m}: z3 {res} {detail}", file=sys.stderr)
                continue
            counts[m] += 1
            if m == "finding":
                continue
            print(f"[PASS] {k}/{m}: z3 {res.upper()} ({models[k][1 if m == 'fixed' else 2]})")
    n = len(models)
    if n < 250 or counts != {"fixed": n, "neg": n, "finding": len(findings)}:
        print("FAIL", counts, file=sys.stderr)
        return 1
    print(
        f"PASS {NAME}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic() - start:.3f}s)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
