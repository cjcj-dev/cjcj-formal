#!/usr/bin/env python3
"""Run all model checks and report concrete conformance deviations separately."""

import sys

sys.dont_write_bytecode = True
import time
import bfs_tlc
import check_spec_stdx_http2_ws_smt as smt
from source_checks import options, sources, check_bindings, findings


def main():
    started = time.monotonic()
    files = sources(options())
    check_bindings(files)
    count = findings(files)
    bfs_tlc.verify()
    smt.verify(files)
    print(
        f"[PASS] model checks and negative controls passed,"
        f" {count} non-blocking source findings in {time.monotonic() - started:.2f}s"
    )


if __name__ == "__main__":
    main()
