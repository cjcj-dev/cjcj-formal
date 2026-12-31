#!/usr/bin/env python3
import sys
import time

start = time.perf_counter()
sys.dont_write_bytecode = True
import json
from engine import HERE, SUITE, manifest, models, verify
import semantic  # noqa: F401  Registers compositional models.
import contracts  # noqa: F401  Registers guard contracts.

if __name__ == "__main__":
    refresh = sys.argv[1:] == ["--refresh"]
    if refresh:
        (HERE / "anchors.json").write_text(json.dumps(manifest(), indent=2) + "\n")
    results, hashes = verify()
    lock = HERE / "bodies.json"
    if refresh:
        lock.write_text(json.dumps(hashes, sort_keys=True, indent=2) + "\n")
    if hashes != json.loads(lock.read_text()):
        sys.exit("[FAIL] Production bodies changed. Review the extraction before refreshing.")
    print("\n".join(results))
    count = len(models)
    print(
        f"PASS {SUITE}: {count} proofs UNSAT, {count} negative controls caught ({time.perf_counter() - start:.3f}s)"
    )
