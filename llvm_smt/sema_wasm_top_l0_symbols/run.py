#!/usr/bin/env python3
"""Read-only Wave 30 replay. Requires Python 3 and z3-solver."""

import os
import sys

sys.dont_write_bytecode = True
os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
import sema
import tables30
import trees
import wasm
from core import bind, counts, require, rows, run_model


def main():
    bind()
    models = [
        tables30.encode,
        tables30.decode,
        tables30.ids,
        tables30.runtime,
        tables30.reflect,
        trees.make,
        trees.copying,
        trees.hashing,
        trees.walk,
        sema.synthesis,
        sema.modes,
        sema.assembly,
        wasm.casts,
        wasm.externals,
    ]
    require(set(rows) == {f.__name__ for f in models}, "model roster")
    for f in models:
        run_model(f.__name__, f)
    require(counts["controls"] >= 12, "insufficient controls")
    print(
        "{proofs} Z3 proofs, {states} reachable states, {controls} rejected negative controls, "
        "{findings} reproduced findings".format(**counts)
    )


if __name__ == "__main__":
    main()
