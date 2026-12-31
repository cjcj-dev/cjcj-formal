#!/usr/bin/env python3
"""Run from any directory. Requires Python 3.10+, z3-solver, cc and libz."""

import os
import sys

sys.dont_write_bytecode = True
os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())

import compression
import core
import formats
import protocols
import services


def main():
    tests = (
        protocols.websocket,
        protocols.flow,
        protocols.hpack,
        protocols.chunks,
        protocols.dispatch,
        formats.codecs,
        formats.json_stream,
        compression.zstream,
        compression.archive,
        services.actors,
        services.serialization,
        services.logging,
    )
    core.anchors([test.__name__ for test in tests])
    print("Z3", core.z.get_version_string())
    for test in tests:
        print(test.__name__)
        test()
    c = core.counts
    core.require(c["violations"] >= 6 and c["graphs"] >= 4 and c["proofs"] >= 30, c)
    print("PASS", " ".join(f"{k}={v}" for k, v in c.items()))


if __name__ == "__main__":
    main()
