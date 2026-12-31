#!/usr/bin/env python3
"""Runs the wasm EH / JSPI / shadow-stack suite. Exit 0 iff proofs, controls, models and anchors hold."""
import argparse
import importlib
import json
import os
import pathlib
import sys
import time

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
FORMAL = HERE.parents[1]
sys.path.insert(0, str(HERE))
MODULES = ("verify_memory", "verify_eh", "verify_shadow_stack", "jspi_model")


def locate_z3():
    try:
        import z3  # noqa: F401
        return
    except ImportError:
        pass
    env = os.environ.get("Z3_PYTHONPATH")
    for path in ([pathlib.Path(env)] if env else []) + sorted(FORMAL.glob("*/*/.tools")):
        if (path / "z3").is_dir():
            sys.path.insert(0, str(path))
            return
    sys.exit("z3 not found; set Z3_PYTHONPATH")


def check_anchors(repos):
    spec = json.loads((HERE / "anchors.json").read_text())
    missing, count = [], 0
    for anchor in spec["anchors"]:
        path = repos[anchor["repo"]] / anchor["file"]
        text = path.read_text() if path.is_file() else ""
        for symbol in anchor["symbols"]:
            count += 1
            if symbol not in text:
                missing.append(f"{anchor['repo']}:{anchor['file']}: {symbol!r}")
    return count, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cjcj", type=pathlib.Path, default=pathlib.Path("/tmp/wt_cjcj_integrated"))
    ap.add_argument("--rt", type=pathlib.Path, default=pathlib.Path("/root/cj_build/wt_009_rt"))
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    began = time.monotonic()
    count, missing = check_anchors({"cjcj": args.cjcj, "rt": args.rt})
    print(f"anchors: {count - len(missing)}/{count} present")
    for m in missing:
        print(f"  [FAIL] missing anchor {m}")
    if missing:
        return 1
    locate_z3()
    from harness import Suite
    suite = Suite(args.verbose)
    for name in MODULES:
        t = time.monotonic()
        before = sum(suite.counts.values())
        importlib.import_module(name).run(suite, args.cjcj, args.rt)
        print(f"{name}: {sum(suite.counts.values()) - before} checks, {time.monotonic() - t:.2f}s")
    for note in suite.findings:
        print(f"[FIND] {note}")
    print(", ".join(f"{k}={v}" for k, v in suite.counts.items())
          + f", failures={len(suite.failures)}, {time.monotonic() - began:.2f}s")
    return 1 if suite.failures else 0


if __name__ == "__main__":
    sys.exit(main())
