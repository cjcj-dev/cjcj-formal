#!/usr/bin/env python3
"""Replay paired proofs against the checkout selected by CJCJ_ROOT."""

from paired_smt import check_z3
import sys
import time

sys.dont_write_bytecode = True
start = time.perf_counter()
import argparse
import importlib
import json
import multiprocessing

import z3 as z

from core import HERE, SUITE, require, solver


def replay(name):
    # Construct every AST and solver within its own process, returning only plain data.
    cases = list(importlib.import_module(name).cases())
    output = []
    failures = 0
    for i, case in enumerate(cases):
        if i % 16 == 0:
            s = solver()
        for part, formula, expected, text in (
            ("fixed", case.fixed_bad, z.unsat, case.claim),
            ("neg", case.mutant_bad, z.sat, case.mutation),
        ):
            s.push()
            s.add(z.simplify(formula))
            result = check_z3(s)
            ok = result == expected
            output.append(
                f"[{'PASS' if ok else 'FAIL'}] {case.name}/{part}: z3 {str(result).upper()} ({text})"
            )
            if not ok:
                failures += 1
                if result == z.sat:
                    print(s.model(), file=sys.stderr)
                if result == z.unknown:
                    print(s.reason_unknown(), file=sys.stderr)
            s.pop()
    return [c.src.anchor(c.name) for c in cases], output, failures


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--write-anchors", action="store_true", help="regenerate after reviewed source changes"
    )
    args = parser.parse_args()
    groups = ("algebra", "ranges", "graphs", "types_dce")
    with multiprocessing.get_context("fork").Pool(len(groups)) as pool:
        reports = pool.map(replay, groups)
    anchors = [a for rows, _, _ in reports for a in rows]
    n = len(anchors)
    require(n >= 220 and len({a["model"] for a in anchors}) == n, "insufficient or duplicate models")
    manifest = {"suite": SUITE, "repo": "cjcj", "anchors": anchors}
    path = HERE / "anchors.json"
    if not args.write_anchors:
        require(json.loads(path.read_text()) == manifest, "anchor drift")
    failures = sum(count for _, _, count in reports)
    for _, output, _ in reports:
        print("\n".join(output))
    if failures:
        sys.exit(f"FAIL {SUITE}: {failures} unexpected results")
    if args.write_anchors:
        path.write_text(json.dumps(manifest, indent=2) + "\n")
    elapsed = time.perf_counter() - start
    print(f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({elapsed:.3f}s)")


if __name__ == "__main__":
    main()
