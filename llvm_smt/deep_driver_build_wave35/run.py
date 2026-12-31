#!/usr/bin/env python3
"""Run all source-extracted Wave 35 VCs and replay production witnesses."""

import importlib
import sys
import time

sys.dont_write_bytecode = True


def main():
    start = time.monotonic()
    from engine import finish, ids, suite

    if sys.argv[1:] not in ([], ["--generate"]):
        raise SystemExit("usage: run.py [--generate]")
    for name in ("cli", "driver", "pipeline", "findings"):
        importlib.import_module(name)
    finish(sys.argv[1:] == ["--generate"])
    print(
        f"PASS {suite}: {len(ids)} proofs UNSAT, {len(ids)} negative controls caught ({time.monotonic() - start:.3f}s)"
    )


if __name__ == "__main__":
    main()
