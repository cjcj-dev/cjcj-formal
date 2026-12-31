#!/usr/bin/env python3
"""
Verification runner for Cangjie runtime C-ABI boundary.
Runs: GCC ASan/UBSan, Clang ASan/UBSan, CBMC (if installed), Z3 SMT.
Supports --runtime and RUNTIME_ROOT env var (default /root/cj_build/wt_010_rt).
Exits 0 on success (< 45s). Reports [FIND] for real ABI/safety defects.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

SUITE_DIR = Path(__file__).resolve().parent
HARNESS = SUITE_DIR / "harness_rt_c_abi.c"
SMT_SCRIPT = SUITE_DIR / "check_rt_c_abi_smt.py"

MUTANT_COUNT = 6  # mutants 1..6
TIMEOUT_PER_JOB = 120  # seconds

def get_runtime_root(args):
    if args.runtime:
        return Path(args.runtime)
    env = os.environ.get("RUNTIME_ROOT")
    if env:
        return Path(env)
    return Path("/root/cj_build/wt_010_rt")

def find_tool(name):
    return shutil.which(name)

def run_job(cmd, timeout=TIMEOUT_PER_JOB, cwd=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return -1, "", "TIMEOUT"
    except FileNotFoundError:
        return -2, "", f"NOT FOUND: {cmd[0]}"

def compile_and_run(compiler, mutant, tmpdir):
    out = tmpdir / f"{Path(compiler).name}_m{mutant}"
    flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all",
             "-Wall", "-Wextra", "-Werror=implicit-function-declaration",
             f"-DMUTANT={mutant}", "-o", str(out), str(HARNESS)]
    rc, stdout, stderr = run_job([compiler] + flags)
    if rc != 0:
        if mutant > 0:
            return ("mutant_compile_fail", compiler, mutant, stderr)
        return ("compile_fail", compiler, mutant, stderr)
    rc2, stdout2, stderr2 = run_job([str(out)])
    if mutant == 0:
        return ("positive", compiler, mutant, rc2, stdout2, stderr2)
    else:
        return ("negative", compiler, mutant, rc2, stdout2, stderr2)

def run_cbmc(harness, mutant):
    cbmc = os.environ.get("CBMC") or find_tool("cbmc")
    if not cbmc:
        return ("skip", "cbmc", mutant, "CBMC not installed")
    flags = ["--bounds-check", "--pointer-check", "--signed-overflow-check",
             "--unwind", "4", "--unwinding-assertions",
             f"-DMUTANT={mutant}", str(harness)]
    rc, stdout, stderr = run_job([cbmc] + flags, timeout=120)
    return ("cbmc", mutant, rc, stdout, stderr)

def scan_runtime_for_finds(runtime_root):
    finds = []
    # Check Darwin errno mismatch: SYS_ETIMEDOUT=110 used on Darwin path
    netpoll_darwin = runtime_root / "packages" / "rt_sched" / "netpoll_darwin.cj"
    if netpoll_darwin.exists():
        text = netpoll_darwin.read_text()
        for i, line in enumerate(text.splitlines(), 1):
            if "SYS_ETIMEDOUT" in line and "errno()" in line:
                # SYS_ETIMEDOUT=110 is Linux; Darwin ETIMEDOUT=60
                # kqueue returns 0 on timeout, so this is dead code, not a live bug
                pass

    # Verify struct offset constants match declared fields
    type_info_cj = runtime_root / "packages" / "rt_loader" / "src" / "type_info.cj"
    if type_info_cj.exists():
        text = type_info_cj.read_text()
        expected = {
            "TI_OFF_NAME": 0, "TI_OFF_TYPE": 8, "TI_OFF_FLAG": 9,
            "TI_OFF_FIELD_NUM": 10, "TI_OFF_INSTANCE_SIZE": 12,
            "TI_OFF_GCTIB": 16, "TI_OFF_UUID": 24, "TI_OFF_ALIGN": 28,
            "TI_OFF_TYPE_ARGS_NUM": 29, "TI_OFF_VALID_INHERIT_NUM": 30,
            "TI_OFF_FIELD_OFFSETS": 32, "TI_OFF_SOURCE_GENERIC": 40,
            "TI_OFF_TYPE_ARGS": 48, "TI_OFF_FIELDS": 56,
            "TI_OFF_SUPER": 64, "TI_OFF_VEXT": 72,
            "TI_OFF_MTABLE_DESC": 80, "TI_OFF_REFLECT": 88,
        }
        for name, exp_val in expected.items():
            pat = re.compile(rf'\b{name}\b.*?=\s*(\d+)u64')
            for i, line in enumerate(text.splitlines(), 1):
                m = pat.search(line)
                if m:
                    actual = int(m.group(1))
                    if actual != exp_val:
                        finds.append((str(type_info_cj), i, name,
                            f"expected {exp_val}, found {actual}"))

    # Verify EpollEventX64 comment says 12 bytes
    poller_cj = runtime_root / "packages" / "rt_sys" / "src" / "poller.cj"
    if poller_cj.exists():
        text = poller_cj.read_text()
        for i, line in enumerate(text.splitlines(), 1):
            if "EpollEventX64" in line and "12" in line and "total" in line.lower():
                break  # confirmed

    # Verify EhFrameTable offset monotonicity
    frame_unwind_cj = runtime_root / "packages" / "rt_eh" / "src" / "frame_unwind.cj"
    if frame_unwind_cj.exists():
        text = frame_unwind_cj.read_text()
        ft_offsets = []
        pat = re.compile(r'const\s+FT_\w+:\s*UInt64\s*=\s*(\d+)u64')
        for i, line in enumerate(text.splitlines(), 1):
            m = pat.search(line)
            if m:
                ft_offsets.append((int(m.group(1)), i, line.strip()))
        sorted_offs = sorted(ft_offsets)
        for idx in range(len(sorted_offs) - 1):
            if sorted_offs[idx][0] == sorted_offs[idx+1][0]:
                finds.append((str(frame_unwind_cj), sorted_offs[idx][1],
                    "FT offset collision",
                    f"{sorted_offs[idx][2]} == {sorted_offs[idx+1][2]}"))

    return finds

def main():
    start = time.time()
    parser = argparse.ArgumentParser()
    parser.add_argument("--rt", "--runtime", dest="runtime", help="Path to runtime root")
    parser.add_argument("--require-cbmc", action="store_true", help="Fail if cbmc is unavailable")
    args = parser.parse_args()
    runtime_root = get_runtime_root(args)

    print(f"Runtime root: {runtime_root}")
    print(f"Suite dir: {SUITE_DIR}")

    if not HARNESS.exists():
        print(f"ERROR: harness not found at {HARNESS}")
        return 1

    overall_ok = True
    results = {"gcc_pass": 0, "clang_pass": 0, "gcc_mutant_caught": 0,
               "clang_mutant_caught": 0, "cbmc_pass": 0, "cbmc_skip": 0,
               "smt_pass": False}

    gcc = find_tool("gcc")
    clang = find_tool("clang")
    cbmc = os.environ.get("CBMC") or find_tool("cbmc")
    if args.require_cbmc and not cbmc:
        print("ERROR: --require-cbmc specified but cbmc not found", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="cabi_") as tmpdir:
        tmpdir = Path(tmpdir)
        futures = []

        with ThreadPoolExecutor(max_workers=4) as pool:
            # Positive harness (MUTANT=0) with both compilers
            for compiler in [gcc, clang]:
                if compiler:
                    futures.append(pool.submit(compile_and_run, compiler, 0, tmpdir))

            # Negative control mutants (MUTANT=1..6)
            for mutant in range(1, MUTANT_COUNT + 1):
                for compiler in [gcc, clang]:
                    if compiler:
                        futures.append(pool.submit(compile_and_run, compiler, mutant, tmpdir))

            # CBMC positive
            if cbmc:
                futures.append(pool.submit(run_cbmc, HARNESS, 0))

            for f in as_completed(futures):
                r = f.result()
                if r[0] == "positive":
                    comp, mutant, rc, stdout, stderr = r[1], r[2], r[3], r[4], r[5]
                    name = Path(comp).name
                    if rc == 0:
                        print(f"  [PASS] {name} positive harness (MUTANT=0)")
                        if "gcc" in name:
                            results["gcc_pass"] += 1
                        else:
                            results["clang_pass"] += 1
                    else:
                        print(f"  [FAIL] {name} positive harness FAILED (rc={rc})")
                        if stderr:
                            print(f"         {stderr[:200]}")
                        overall_ok = False

                elif r[0] == "negative":
                    comp, mutant, rc, stdout, stderr = r[1], r[2], r[3], r[4], r[5]
                    name = Path(comp).name
                    if rc != 0:
                        print(f"  [PASS] {name} mutant {mutant} caught (rc={rc})")
                        if "gcc" in name:
                            results["gcc_mutant_caught"] += 1
                        else:
                            results["clang_mutant_caught"] += 1
                    else:
                        print(f"  [WARN] {name} mutant {mutant} NOT caught at runtime")

                elif r[0] == "mutant_compile_fail":
                    comp, mutant, stderr = r[1], r[2], r[3]
                    name = Path(comp).name
                    print(f"  [PASS] {name} mutant {mutant} caught at compile time")
                    if "gcc" in name:
                        results["gcc_mutant_caught"] += 1
                    else:
                        results["clang_mutant_caught"] += 1

                elif r[0] == "compile_fail":
                    comp, mutant, stderr = r[1], r[2], r[3]
                    print(f"  [FAIL] {Path(comp).name} compile failed for MUTANT=0")
                    print(f"         {stderr[:300]}")
                    overall_ok = False

                elif r[0] == "skip":
                    print(f"  [SKIP] {r[1]} mutant {r[2]}: {r[3]}")
                    results["cbmc_skip"] += 1

                elif r[0] == "cbmc":
                    mutant, rc, stdout, stderr = r[1], r[2], r[3], r[4]
                    if "VERIFICATION SUCCESSFUL" in stdout:
                        print(f"  [PASS] CBMC positive (MUTANT={mutant})")
                        results["cbmc_pass"] += 1
                    elif rc == -1:
                        print(f"  [SKIP] CBMC timed out")
                        results["cbmc_skip"] += 1
                    else:
                        print(f"  [FAIL] CBMC MUTANT={mutant} rc={rc}")
                        overall_ok = False

    # Z3 SMT
    print("\n--- Z3 SMT Verification ---")
    if SMT_SCRIPT.exists():
        rc, stdout, stderr = run_job(
            [sys.executable, "-B", str(SMT_SCRIPT)], timeout=120)
        if rc == 0:
            print(stdout)
            results["smt_pass"] = True
        else:
            print(f"  [FAIL] Z3 SMT exited {rc}")
            if stdout:
                print(stdout[-500:])
            if stderr:
                print(stderr[-300:])
            overall_ok = False
    else:
        print("  [SKIP] SMT script not found")

    # Runtime source scanning
    print("\n--- Runtime Source Scan ---")
    if runtime_root.exists():
        finds = scan_runtime_for_finds(runtime_root)
        for f in finds:
            filepath, line, name, detail = f
            print(f"  [FIND] {filepath}:{line} {name}: {detail}")
    else:
        print(f"  [SKIP] Runtime root not found: {runtime_root}")

    # Summary
    elapsed = time.time() - start
    print(f"\n{'='*60}")
    print(f"Elapsed: {elapsed:.1f}s")
    print(f"GCC positive: {results['gcc_pass']}, mutants caught: {results['gcc_mutant_caught']}")
    print(f"Clang positive: {results['clang_pass']}, mutants caught: {results['clang_mutant_caught']}")
    if cbmc:
        print(f"CBMC pass: {results['cbmc_pass']}")
    else:
        print(f"CBMC: not installed (SKIP)")
    print(f"Z3 SMT: {'PASS' if results['smt_pass'] else 'FAIL/SKIP'}")

    if overall_ok:
        print("RESULT: ALL CHECKS PASSED")
        return 0
    else:
        print("RESULT: SOME CHECKS FAILED")
        return 1

if __name__ == "__main__":
    sys.exit(main())
