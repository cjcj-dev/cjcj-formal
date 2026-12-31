#!/usr/bin/env python3
"""Run source probes, TLC, independent BFS, and bidirectional Z3 obligations."""

import argparse
import sys
import time

sys.dont_write_bytecode = True

import check_spec_stdx_actors_syntax_log_smt as smt
import source_checks
from state_check import check_graph
from stdx_source import options, read_sources


def main():
    start = time.monotonic()
    root = options(argparse.ArgumentParser(description=__doc__)).stdx.resolve()
    if (root / "actors/mailbox.cj").is_file():
        root = root.parent.parent
    src = read_sources(root)
    issues = source_checks.findings(src, root)
    source_checks.bindings(src)
    source_checks.syntax(src)
    source_checks.logging(src)
    source_checks.codecs(src)
    check_graph()
    smt.run(src)
    print(
        f"[PASS] Model checks and controls passed in {time.monotonic() - start:.2f}s. "
        f"{issues} source findings (grouped by cause and file) are non-blocking."
    )


if __name__ == "__main__":
    main()
