#!/usr/bin/env python3
"""Run the generic variance, override, multiple-bound and alias-expansion suite.

    python3 run_compiler_sema_generics_variance.py [--cjcj DIR]

Exit 0 when every proof is unsat, every negative control is sat and every anchor is present.
[FIND] lines are known compiler defects. They do not fail the run.
The rules are hand transcriptions of the Cangjie sources; this never runs the compiler.
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True      # z3 may come from another suite's directory

import harness
import verify_alias
import verify_override
import verify_subtyping


def check_anchors(tree):
    missing, count = [], 0
    for anchor in json.loads((harness.HERE / "anchors.json").read_text())["anchors"]:
        path = tree / anchor["file"]
        text = path.read_text(errors="replace") if path.is_file() else ""
        for symbol in anchor["symbols"]:
            count += 1
            if symbol not in text:
                missing.append(f"{anchor['case']}: {anchor['file']}: {symbol}")
    print(f"[{'FAIL' if missing else 'PASS'}] anchors {count - len(missing)}/{count} present in {tree}")
    for item in missing:
        print(f"       missing {item}")
    return missing


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cjcj", type=Path, default=Path("/tmp/wt_cjcj_integrated"), help="cjcj compiler checkout")
    args = parser.parse_args()
    start = time.time()
    missing = check_anchors(args.cjcj)
    for module in (verify_subtyping, verify_override, verify_alias):
        module.run()
    failed = len(harness.failures) + len(missing)
    c = harness.counts
    print(f"{'FAIL' if failed else 'OK'}: {c['PROOF']} proofs, {c['CONTROL']} negative controls, "
          f"{c['FIND']} findings, {failed} failures, {time.time() - start:.1f}s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
