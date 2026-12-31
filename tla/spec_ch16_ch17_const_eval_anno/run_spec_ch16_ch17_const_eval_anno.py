#!/usr/bin/env python3
"""Run the model proofs and read-only cjcj comparison."""

import argparse
import os
import sys
from pathlib import Path
from time import monotonic

sys.dont_write_bytecode = True
import check_spec_const_anno_smt as smt
import source_checks
import state_checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cjcj",
        type=Path,
        default=Path(os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj")),
        help="compiler checkout (default CJCJ_ROOT or /root/cj_build/wt_010_cjcj)",
    )
    root = parser.parse_args().cjcj.resolve()
    start = monotonic()
    print(f"[cjcj] {root}", flush=True)
    source_checks.audit(root)
    smt.main()
    state_checks.main()
    print(
        f"[PASS] model obligations and controls passed in {monotonic() - start:.2f}s. "
        "Source findings are non-blocking."
    )


if __name__ == "__main__":
    main()
