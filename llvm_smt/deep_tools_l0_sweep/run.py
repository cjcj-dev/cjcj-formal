#!/usr/bin/env python3
import sys
import time

sys.dont_write_bytecode = True
start = time.monotonic()
import json

from inventory import HERE
from vc import SUITE, anchors, hashes, results, witnesses


def main(build=False):
    from cjpm import cjpm
    from hle import hle
    from layout import layout
    from protocol import protocol
    from refine import refine
    from sweep import sweep
    from visitors import visitors

    sweep()
    n = len(results)
    for group in [hle, cjpm, layout, visitors, protocol, refine]:
        group()
    assert len(results) - n >= 120
    assert len(set(r[0] for r in results)) == len(results)
    for path, data in [
        ("anchors.json", dict(suite=SUITE, repo="cjcj-tools", anchors=anchors)),
        ("source_hashes.json", hashes),
        ("counterexamples.json", witnesses),
    ]:
        if build:
            (HERE / path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        elif json.loads((HERE / path).read_text()) != data:
            raise ValueError("drift in " + path)
    for id, summary, mutation in results:
        print(f"[PASS] {id}/fixed: z3 UNSAT ({summary})")
        print(f"[PASS] {id}/neg: z3 SAT ({mutation})")
    print(
        f"PASS {SUITE}: {len(results)} proofs UNSAT, {len(results)} negative controls caught ({time.monotonic() - start:.3f}s)"
    )


if __name__ == "__main__":
    main()
