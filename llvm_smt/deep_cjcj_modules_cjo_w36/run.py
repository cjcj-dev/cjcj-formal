#!/usr/bin/env python3
import time, sys

start = time.monotonic()
import json

sys.dont_write_bytecode = True
from core import HERE, SUITE, anchors, manifest
import flat, bindings, imports, generic, arena


def main():
    for module in (flat, bindings, imports, generic, arena):
        module.run()
    n = len(anchors)
    if n < 200:
        raise RuntimeError("incomplete suite")
    path = HERE / "anchors.json"
    if sys.argv[1:] == ["--emit-anchors"]:
        path.write_text(json.dumps(manifest(), indent=2) + "\n")
    elif json.loads(path.read_text()) != manifest():
        raise RuntimeError("model or declaration drift in anchors.json")
    print(f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic() - start:.3f}s)")


if __name__ == "__main__":
    main()
