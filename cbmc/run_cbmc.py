#!/usr/bin/env python3
"""
Suite 2 Runner: Direct-Source CBMC 6.11 & ASan+UBSan Bounded Verification Harnesses.

Compiles and verifies all harnesses in `cbmc/harnesses/` directly against the real
production C source files from `--stdx` and `--stdlib` (zero transcription drift):
  1. Runtime exhaustive/bounded verification under GCC/Clang with `-fsanitize=address,undefined`
     (both fixed -> PASS and `-DNEGATIVE_CONTROL` -> expected FAIL caught).
  2. Formal Bounded Model Checking under `cbmc` whenever `cbmc` is on `$PATH`
     (or strictly required when `--require-cbmc` is passed).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional


CBMC_DIR = Path(__file__).resolve().parent
HARNESS_DIR = CBMC_DIR / "harnesses"
STUBS_DIR = CBMC_DIR / "stubs"
ANCHORS_PATH = CBMC_DIR / "anchors.json"


@dataclass(frozen=True)
class HarnessSpec:
    name: str
    source: str
    unwind: int
    needs_stdx: bool
    needs_stdlib: bool
    extra_defines: tuple[str, ...] = ()
    extra_includes_fn: Optional[str] = None
    extra_cflags: tuple[str, ...] = ()


HARNESSES: tuple[HarnessSpec, ...] = (
    HarnessSpec(
        name="tls_sessions",
        source="harness_tls_sessions.c",
        unwind=8,
        needs_stdx=True,
        needs_stdlib=False,
        extra_includes_fn="stdx_tls",
    ),
    HarnessSpec(
        name="json_escape",
        source="harness_json_escape.c",
        unwind=16,
        needs_stdx=True,
        needs_stdlib=False,
        extra_includes_fn="stdx_json",
    ),
    HarnessSpec(
        name="sockbuf_refcnt",
        source="harness_sockbuf_refcnt.c",
        unwind=8,
        needs_stdx=False,
        needs_stdlib=True,
        extra_includes_fn="stdlib_net",
        extra_cflags=("-Wno-pointer-arith",),
    ),
    HarnessSpec(
        name="tls_provider",
        source="harness_tls_provider.c",
        unwind=40,
        needs_stdx=True,
        needs_stdlib=False,
        extra_includes_fn="stdx_tls",
        extra_defines=("-DNEGATIVE_CONTROL_ALLOC",),
    ),
    HarnessSpec(
        name="eh_leb128",
        source="harness_eh_leb128.c",
        unwind=16,
        needs_stdx=False,
        needs_stdlib=False,
        extra_includes_fn="none",
    ),
)


def build_include_flags(spec: HarnessSpec, stdx: Optional[Path], stdlib: Optional[Path]) -> List[str]:
    flags: List[str] = [f"-I{HARNESS_DIR}"]
    if spec.extra_includes_fn == "stdx_tls":
        assert stdx is not None
        tls_dir = stdx / "src" / "stdx" / "net" / "tls" / "native"
        # Put minimal stubs BEFORE real headers so <openssl/*.h> and opensslSymbols.h
        # resolve cleanly without needing system OpenSSL headers or CBMC choking on them,
        # while real api.h / provider.h / sessions.c / provider.c / provider_helper.c are included directly.
        flags.extend([
            f"-I{STUBS_DIR}",
            f"-I{tls_dir}",
            f'-DSTDX_ROOT="{stdx}"',
        ])
    elif spec.extra_includes_fn == "stdx_json":
        assert stdx is not None
        json_dir = stdx / "src" / "stdx" / "encoding" / "json" / "native"
        flags.extend([
            f"-I{json_dir}",
            f'-DSTDX_ROOT="{stdx}"',
        ])
    elif spec.extra_includes_fn == "stdlib_net":
        assert stdlib is not None
        net_dir = stdlib / "stdlib" / "libs" / "std" / "net" / "native"
        flags.extend([
            f"-I{net_dir}",
            f'-DSTDLIB_ROOT="{stdlib}"',
        ])
    return flags


def verify_source_paths(stdx: Optional[Path], stdlib: Optional[Path]) -> None:
    if stdx is None or not stdx.is_dir():
        raise SystemExit(f"ERROR: --stdx directory not found: {stdx}")
    if stdlib is None or not stdlib.is_dir():
        raise SystemExit(f"ERROR: --stdlib directory not found: {stdlib}")

    required_files = [
        stdx / "src/stdx/net/tls/native/sessions.c",
        stdx / "src/stdx/net/tls/native/provider.c",
        stdx / "src/stdx/net/tls/native/provider_helper.c",
        stdx / "src/stdx/encoding/json/native/json_string_escape.c",
        stdlib / "stdlib/libs/std/net/native/socket_buffer.c",
    ]
    missing = [str(p) for p in required_files if not p.is_file()]
    if missing:
        raise SystemExit("ERROR: missing required production source files:\n  " + "\n  ".join(missing))


def pick_compiler(preferred: Optional[str]) -> str:
    if preferred:
        path = shutil.which(preferred)
        if not path:
            raise SystemExit(f"ERROR: requested C compiler not found: {preferred}")
        return path
    for cand in ("gcc", "clang", "cc"):
        path = shutil.which(cand)
        if path:
            return path
    raise SystemExit("ERROR: no C compiler (gcc/clang/cc) found on $PATH")


def run_cmd(cmd: List[str], timeout: int = 300) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    # Ensure ASan/UBSan halt immediately on any error and detect leaks cleanly
    env.setdefault("UBSAN_OPTIONS", "halt_on_error=1:print_stacktrace=1")
    env.setdefault("ASAN_OPTIONS", "detect_leaks=0:abort_on_error=1:halt_on_error=1")
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
        env=env,
    )


def run_sanitizer_check(
    cc: str,
    spec: HarnessSpec,
    inc_flags: List[str],
    tmpdir: Path,
    negative: bool,
    neg_flag: str = "-DNEGATIVE_CONTROL",
) -> tuple[bool, str]:
    suffix = "neg_" + neg_flag.lstrip("-D").lower() if negative else "fix"
    out_bin = tmpdir / f"{spec.name}_{suffix}"
    src_path = HARNESS_DIR / spec.source

    compile_cmd = [
        cc,
        "-std=gnu11",
        "-O1",
        "-g",
        "-fno-omit-frame-pointer",
        "-fsanitize=address,undefined",
        "-fno-sanitize-recover=all",
        "-Wall",
        "-Wextra",
        "-Wno-unused-function",
        *spec.extra_cflags,
        *inc_flags,
        *([neg_flag] if negative else []),
        str(src_path),
        "-o",
        str(out_bin),
    ]
    comp = run_cmd(compile_cmd)
    if comp.returncode != 0:
        return False, f"COMPILE FAILED ({suffix}):\n{comp.stderr.strip()}"

    exe = run_cmd([str(out_bin)], timeout=120)
    if not negative:
        if exe.returncode != 0:
            return False, f"FIXED RUN FAILED (rc={exe.returncode}):\nstdout: {exe.stdout.strip()}\nstderr: {exe.stderr.strip()}"
        return True, exe.stdout.strip() or "PASS"
    else:
        if exe.returncode == 0:
            return False, f"NEGATIVE CONTROL UNEXPECTEDLY PASSED (expected failure!):\nstdout: {exe.stdout.strip()}"
        reason = (exe.stderr.strip() or exe.stdout.strip()).splitlines()
        summary = reason[0] if reason else f"rc={exe.returncode}"
        return True, f"CAUGHT (rc={exe.returncode}): {summary}"


def run_cbmc_check(
    cbmc_bin: str,
    spec: HarnessSpec,
    inc_flags: List[str],
    negative: bool,
) -> tuple[bool, str]:
    src_path = HARNESS_DIR / spec.source
    cmd = [
        cbmc_bin,
        "--object-bits",
        "10",
        "--bounds-check",
        "--pointer-check",
        "--signed-overflow-check",
        "--unsigned-overflow-check",
        "--unwind",
        str(spec.unwind),
        "--unwinding-assertions",
        *inc_flags,
        # A single counterexample refutes the mutant. Check every property
        # of the fixed harness, including all unwinding assertions.
        *(["-DNEGATIVE_CONTROL", "--stop-on-fail"] if negative else []),
        str(src_path),
    ]
    res = run_cmd(cmd, timeout=420 if spec.name == "eh_leb128" else 180)
    combined = (res.stdout + "\n" + res.stderr).strip()
    tail = combined.splitlines()[-1] if combined else f"rc={res.returncode}"
    if not negative:
        if res.returncode != 0 or "VERIFICATION SUCCESSFUL" not in combined:
            fail_lines = [ln for ln in combined.splitlines() if "FAILURE" in ln or "ERROR" in ln]
            diag = "\n".join(fail_lines[:20]) if fail_lines else combined[-1500:]
            return False, f"CBMC FIXED FAILED (rc={res.returncode}): {tail}\n{diag}"
        return True, "VERIFICATION SUCCESSFUL"
    else:
        if res.returncode == 0 or "VERIFICATION FAILED" not in combined:
            return False, f"CBMC NEGATIVE CONTROL DID NOT FAIL AS EXPECTED (rc={res.returncode}): {tail}"
        return True, "VERIFICATION FAILED (expected negative control caught)"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run Suite 2 Direct-Source CBMC & ASan+UBSan verification harnesses."
    )
    parser.add_argument(
        "--stdx",
        type=Path,
        default=Path("/tmp/wt_stdx_enc_log"),
        help="Path to cangjie-stdx checkout containing real TLS & JSON native C sources.",
    )
    parser.add_argument(
        "--stdlib",
        type=Path,
        default=Path("/root/cj_build/wt_009_stdlib"),
        help="Path to cangjie-runtime/stdlib checkout containing real socket_buffer.c.",
    )
    parser.add_argument(
        "--require-cbmc",
        action="store_true",
        help="Fail with non-zero exit code if `cbmc` is not available on $PATH.",
    )
    parser.add_argument(
        "--cc",
        default=None,
        help="Override C compiler (default: auto-detect gcc/clang).",
    )
    parser.add_argument(
        "--only",
        default=None,
        help="Run only a single harness by name (e.g. tls_sessions).",
    )
    args = parser.parse_args()

    sys.stdout.reconfigure(line_buffering=True)
    verify_source_paths(args.stdx, args.stdlib)
    cc = pick_compiler(args.cc)
    cbmc_bin = shutil.which("cbmc")

    if args.require_cbmc and not cbmc_bin:
        print("ERROR: --require-cbmc specified but `cbmc` is not installed on $PATH.", file=sys.stderr)
        return 2

    if ANCHORS_PATH.is_file():
        anchors = json.loads(ANCHORS_PATH.read_text(encoding="utf-8"))
        if len(anchors.get("harnesses", [])) != len(HARNESSES):
            print("WARNING: anchors.json harness count does not match runner table.", file=sys.stderr)

    print(f"Suite 2 Direct-Source CBMC / Sanitizer Verification")
    print(f"  cc      : {cc}")
    print(f"  cbmc    : {cbmc_bin if cbmc_bin else 'not found on $PATH (running ASan+UBSan mode)'}")
    print(f"  stdx    : {args.stdx}")
    print(f"  stdlib  : {args.stdlib}")
    print()

    selected = [h for h in HARNESSES if args.only is None or h.name == args.only]
    if not selected:
        print(f"ERROR: unknown harness --only={args.only}", file=sys.stderr)
        return 2

    failures = 0
    total_checks = 0
    with tempfile.TemporaryDirectory(prefix="cjcj_cbmc_") as td:
        tmpdir = Path(td)
        for spec in selected:
            inc_flags = build_include_flags(spec, args.stdx, args.stdlib)
            print(f"=== [{spec.name}] ({spec.source}) ===")

            total_checks += 1
            ok_fix, msg_fix = run_sanitizer_check(cc, spec, inc_flags, tmpdir, negative=False)
            print(f"  [ASan+UBSan fixed]            : {'PASS' if ok_fix else 'FAIL'} — {msg_fix}")
            if not ok_fix:
                failures += 1

            neg_flags = ("-DNEGATIVE_CONTROL",) + spec.extra_defines
            for nf in neg_flags:
                total_checks += 1
                label = "negative_control" if nf == "-DNEGATIVE_CONTROL" else nf.lstrip("-D").lower()
                ok_neg, msg_neg = run_sanitizer_check(cc, spec, inc_flags, tmpdir, negative=True, neg_flag=nf)
                print(f"  [ASan+UBSan {label:16s}] : {'PASS' if ok_neg else 'FAIL'} — {msg_neg}")
                if not ok_neg:
                    failures += 1

            if cbmc_bin:
                total_checks += 2
                ok_cfix, msg_cfix = run_cbmc_check(cbmc_bin, spec, inc_flags, negative=False)
                print(f"  [CBMC fixed]                  : {'PASS' if ok_cfix else 'FAIL'} — {msg_cfix}")
                if not ok_cfix:
                    failures += 1

                ok_cneg, msg_cneg = run_cbmc_check(cbmc_bin, spec, inc_flags, negative=True)
                print(f"  [CBMC negative_control]       : {'PASS' if ok_cneg else 'FAIL'} — {msg_cneg}")
                if not ok_cneg:
                    failures += 1

            print()

    passed_checks = total_checks - failures
    print(f"SUMMARY: {passed_checks}/{total_checks} checks PASSED ({len(selected)} harnesses)")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
