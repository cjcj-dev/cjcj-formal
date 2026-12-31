#!/usr/bin/env python3
"""Run the Local Mode / Option niche / pattern exhaustiveness suite.

    python3 run_compiler_sema_modal_niche.py [--cjcj DIR]

Exit 0 when every proof is unsat, every negative control is sat and every anchor in
anchors.json is present. Known defects print [FIND] and do not fail the run.
The rules are hand transcriptions of the Cangjie sources; this never runs the compiler.
Z3 is required: an installed module, Z3_PYTHONPATH, or a sibling suite's .tools directory.
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True      # z3 may come from another suite's directory

HERE = Path(__file__).resolve().parent
FORMAL = HERE.parents[1]


def locate_z3():
    try:
        import z3
        return z3
    except ImportError:
        pass
    places = [os.environ.get("Z3_PYTHONPATH", ""), *map(str, sorted(FORMAL.glob("*/*/.tools")))]
    for place in places:
        if place and (Path(place) / "z3").is_dir():
            sys.path.append(place)
            import z3
            return z3
    sys.exit("z3 is not installed: run `pip install z3-solver` or set Z3_PYTHONPATH")


def check_anchors(tree):
    missing, count = [], 0
    for anchor in json.loads((HERE / "anchors.json").read_text())["anchors"]:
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


def check_findings(tree):
    """Say so when the defective code changes, since a fence would then describe old code."""
    sema = tree / "packages/sema/src"
    for path, function, fix, fence in (
            ("TypeCheckExpr/LocalModeAnalysis.cj", "CheckStore", "allowOptionBox", "box.store-into-option-interface-slot"),
            ("Desugar/AutoBoxing.cj", "BoxExprIfNeeded", "mode", "box.option-box-allocation-drops-mode")):
        text = (sema / path).read_text(errors="replace")
        body = re.search(r"^( *)private func " + function + r"\(.*?^\1}$", text, re.S | re.M)
        if body is None or fix in body.group():
            print(f"[FENCE-STALE] {function} changed: re-check {fence}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cjcj", type=Path, default=Path("/tmp/wt_cjcj_integrated"), help="cjcj compiler checkout")
    args = parser.parse_args()
    start = time.monotonic()
    z3 = locate_z3()
    sys.path.insert(0, str(HERE))
    import harness
    import verify_modal
    import verify_niche
    import verify_patterns

    print(f"z3 {z3.get_version_string()}")
    suite = harness.Suite()
    for module in (verify_modal, verify_niche, verify_patterns):
        print(f"== {module.__name__}")
        module.run(suite)
    failed = bool(suite.failures)
    if args.cjcj.is_dir():
        failed |= bool(check_anchors(args.cjcj))
        check_findings(args.cjcj)
    else:
        print(f"[SKIP] anchors: no checkout at {args.cjcj}")
    counts = ", ".join(f"{n} {kind}" for kind, n in suite.counts.items())
    print(f"{'FAILED ' + ', '.join(suite.failures) if suite.failures else 'OK'}: {counts} "
          f"in {time.monotonic() - start:.1f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
