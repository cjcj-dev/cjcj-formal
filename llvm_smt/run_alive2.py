#!/usr/bin/env python3
"""Runner for Suite 3: LLVM IR Alive2 & bitvector SMT equivalence checks.

Always runs `check_z3_bitvec.py` (z3 when installed, otherwise zero-dependency
exact Python bitvector solver). Additionally runs `alive-tv` on every
`cases/*.ll` file when `alive-tv` is installed on PATH (or via `ALIVE_TV`).

usage: run_alive2.py [-v] [--require-alive2] [--no-z3]
exit:  0 on pass, 1 on failure or missing required `alive-tv`
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES_DIR = HERE / "cases"


def find_alive_tv() -> str | None:
    env_bin = os.environ.get("ALIVE_TV")
    if env_bin and os.path.isfile(env_bin) and os.access(env_bin, os.X_OK):
        return env_bin
    return shutil.which("alive-tv")


def run_alive2_cases(alive_tv: str | None, require: bool, verbose: bool) -> int:
    cases = sorted(CASES_DIR.glob("*.ll"))
    if not cases:
        print(f"[FAIL] alive2: no .ll cases found under {CASES_DIR}", flush=True)
        return 1
    if not alive_tv:
        status = "FAIL" if require else "SKIP"
        print(
            f"[{status}] alive-tv: not installed (install Alive2 or set ALIVE_TV; "
            f"{len(cases)} IR cases ready under {CASES_DIR})",
            flush=True,
        )
        return 1 if require else 0

    failures = 0
    for ll in cases:
        p = subprocess.run(
            [alive_tv, "--smt-to=10000", str(ll)],
            text=True,
            capture_output=True,
            timeout=120,
        )
        out = p.stdout + p.stderr
        ok = p.returncode == 0 and "Transformation seems to be correct!" in out
        if ok:
            print(f"[PASS] alive-tv {ll.name}: Transformation seems to be correct!", flush=True)
        else:
            failures += 1
            print(f"[FAIL] alive-tv {ll.name}: exit={p.returncode}", flush=True)
            for line in out.splitlines()[-20:]:
                print("  " + line, flush=True)
        if verbose and ok:
            for line in out.splitlines():
                if line.strip():
                    print("  " + line, flush=True)
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Suite 3 (bitvector SMT + Alive2 IR equivalence).")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--require-alive2", action="store_true", help="fail if alive-tv is not installed")
    parser.add_argument("--no-z3", action="store_true", help="force pure-Python bitvector backend")
    args = parser.parse_args()

    start = time.time()
    cmd = [sys.executable, str(HERE / "check_z3_bitvec.py")]
    if args.verbose:
        cmd.append("-v")
    if args.no_z3:
        cmd.append("--no-z3")
    smt_rc = subprocess.run(cmd).returncode

    print("== Alive2 translation validation (alive-tv)", flush=True)
    alive_rc = run_alive2_cases(find_alive_tv(), args.require_alive2, args.verbose)

    rc = 1 if (smt_rc != 0 or alive_rc != 0) else 0
    print(f"== Suite 3 {'PASS' if rc == 0 else 'FAIL'} in {time.time() - start:.2f}s", flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
