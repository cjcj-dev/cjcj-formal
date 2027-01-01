#!/usr/bin/env python3
import sys, time

start = time.monotonic()
sys.dont_write_bytecode = True
from core import Checks, HERE, SUITE, json
import machine, folding, lowering, closure


def main():
    c = Checks()
    for module in [machine, folding, lowering, closure]:
        module.prove(c.check)
    path = HERE / "anchors.json"
    if sys.argv[1:] == ["--manifest"]:
        path.write_text(json.dumps(c.manifest(), indent=2) + "\n")
    elif json.loads(path.read_text()) != c.manifest():
        raise RuntimeError("model/anchor drift")
    n = len(c.rows)
    if n < 200:
        raise RuntimeError("insufficient paired VCs")
    print(f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic()-start:.3f}s)")


if __name__ == "__main__":
    main()
