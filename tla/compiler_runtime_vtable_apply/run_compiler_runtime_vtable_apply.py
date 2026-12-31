#!/usr/bin/env python3
"""Runs the compiler/runtime vtable dispatch and rt_apply ABI proofs.

Checks anchors.json against the source trees, then runs the Z3 proofs and their
negative controls. [FIND] lines report source bugs and do not fail the run; a
missing anchor, a changed source pattern, a failed proof or an unknown does.
"""
import argparse
import glob
import json
import os
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
VENV = "/tmp/cjcj_ext_tools/v"


def locate_z3():
    try:
        import z3  # noqa: F401
        return
    except ImportError:
        pass
    candidates = [os.environ.get("Z3_PYTHONPATH", "")]
    for base in (*HERE.parents[:3], Path("/root/cj_build/cjcj-formal")):
        candidates += glob.glob(str(base / ".tools" / "**" / "site-packages"), recursive=True)
    candidates += glob.glob(f"{VENV}/lib/python3*/site-packages")
    for path in filter(None, candidates):
        sys.path.insert(0, path)
        try:
            import z3  # noqa: F401,F811
            return
        except ImportError:
            sys.path.remove(path)
            sys.modules.pop("z3", None)
    python = f"{VENV}/bin/python"
    if os.access(python, os.X_OK) and not os.environ.get("VTABLE_APPLY_REEXEC"):
        os.environ["VTABLE_APPLY_REEXEC"] = "1"
        os.execv(python, [python, str(Path(__file__).resolve()), *sys.argv[1:]])
    sys.exit("z3 python module not found; set Z3_PYTHONPATH")


def check_anchors(roots):
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    total = present = 0
    for anchor in data["anchors"]:
        path = Path(roots[anchor["repo"]]) / anchor["file"]
        text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        for symbol in anchor["symbols"]:
            total += 1
            if symbol in text:
                present += 1
            else:
                print(f"MISSING ANCHOR [{anchor['case']}] {anchor['repo']}:{anchor['file']}: {symbol}")
    print(f"anchors: {present}/{total} present")
    return total > 0 and present == total


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rt", default=os.environ.get("RT_ROOT") or "/root/cj_build/wt_009_rt")
    parser.add_argument("--cjcj", default=os.environ.get("CJCJ_ROOT") or "/tmp/wt_cjcj_integrated")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    start = time.time()
    if not check_anchors({"rt": args.rt, "cjcj": args.cjcj}):
        return 1
    locate_z3()
    import source_model
    import vtable_apply_smt
    try:
        suite = vtable_apply_smt.run(source_model.load(args.rt, args.cjcj), args.verbose)
    except source_model.SourceDrift as drift:
        print(f"FAIL source changed: {drift}")
        return 1
    for text in suite.findings:
        print(f"[FIND] {text}")
    for text in suite.notes:
        print(f"[NOTE] {text}")
    for text in suite.failures:
        print(f"FAIL {text}")
    print(f"proofs: {suite.proofs}  negative controls: {suite.controls}  findings: {len(suite.findings)}  "
          f"failures: {len(suite.failures)}  time: {time.time() - start:.2f}s")
    return 1 if suite.failures or suite.proofs != suite.controls or not suite.proofs else 0


if __name__ == "__main__":
    sys.exit(main())
