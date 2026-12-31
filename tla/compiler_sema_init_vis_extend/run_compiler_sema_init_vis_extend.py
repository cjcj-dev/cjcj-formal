#!/usr/bin/env python3
"""Run Z3 SMT verification for cjcj definite init, visibility/sealed, extend coherence, and const eval.

    python3 run_compiler_sema_init_vis_extend.py [--cjcj DIR]
    CJCJ_ROOT=/path/to/cjcj python3 run_compiler_sema_init_vis_extend.py

Exit 0 when every proof is unsat (with sat hypotheses), every negative control is sat,
and every anchor is present. [FIND] lines report real compiler defects (non-blocking).
Exit 3 if Z3 is unavailable.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import harness  # noqa: E402
import verify_const_eval  # noqa: E402
import verify_extend  # noqa: E402
import verify_init  # noqa: E402
import verify_vis_sealed  # noqa: E402


def check_anchors(tree: Path):
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    missing = []
    symbol_count = 0
    anchor_count = len(data["anchors"])
    for anchor in data["anchors"]:
        path = tree / anchor["file"]
        text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        for symbol in anchor["symbols"]:
            symbol_count += 1
            if symbol not in text:
                missing.append(f"{anchor['case']}: {anchor['file']}: {symbol}")
    status = "FAIL" if missing else "PASS"
    print(f"[{status}] anchors {anchor_count} entries, {symbol_count - len(missing)}/{symbol_count} symbols present in {tree}")
    for item in missing:
        print(f"       missing {item}")
    return missing


def main():
    default_root = os.environ.get("CJCJ_ROOT", "/tmp/wt_cjcj_integrated")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cjcj", "--cjcj-root", dest="cjcj_root", type=Path, default=Path(default_root),
                        help="cjcj compiler checkout (default: $CJCJ_ROOT or /tmp/wt_cjcj_integrated)")
    args = parser.parse_args()
    start = time.time()

    missing = check_anchors(args.cjcj_root)
    for mod in (verify_init, verify_vis_sealed, verify_extend, verify_const_eval):
        mod.run()

    failed = len(harness.failures) + len(missing)
    c = harness.counts
    elapsed = time.time() - start
    print(f"{'FAIL' if failed else 'OK'}: {c['PROOF']} proofs, {c['CONTROL']} negative controls, "
          f"{c['FIND']} findings, {failed} failures, {elapsed:.2f}s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
