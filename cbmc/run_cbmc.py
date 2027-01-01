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
import re
import shutil
import signal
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
class Control:
    property_id: str
    message: str
    flag: str = "-DNEGATIVE_CONTROL"
    companion: Optional[str] = None


@dataclass(frozen=True)
class HarnessSpec:
    name: str
    source: str
    unwind: int
    needs_stdx: bool
    needs_stdlib: bool
    controls: tuple[Control, ...]
    extra_includes_fn: Optional[str] = None
    extra_cflags: tuple[str, ...] = ()


HARNESSES: tuple[HarnessSpec, ...] = (
    HarnessSpec(
        name="tls_sessions",
        controls=(Control("CJ_TLS_DYN_SetSession_Buggy.assertion.1",
                          "unbounded recursion in pre-fix CJ_TLS_DYN_SetSession"),),
        source="harness_tls_sessions.c",
        unwind=8,
        needs_stdx=True,
        needs_stdlib=False,
        extra_includes_fn="stdx_tls",
    ),
    HarnessSpec(
        name="json_escape",
        controls=(Control("verify_accumulator_width.assertion.1",
                          "32-bit unsigned wrap in pre-fix JSON escape counter",
                          companion="verify_accumulator_width.overflow.1"),),
        source="harness_json_escape.c",
        unwind=16,
        needs_stdx=True,
        needs_stdlib=False,
        extra_includes_fn="stdx_json",
    ),
    HarnessSpec(
        name="sockbuf_refcnt",
        controls=(Control("run_scenario.assertion.5",
                          "SocketBuffer leaked: closed && refcount == 0 must free all allocations"),),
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
        controls=(
            Control("assert_provider_ctx_cleared_before_destroy.assertion.1",
                    "PROVIDER_CTX must be atomically cleared to NULL BEFORE pthread_rwlock_destroy"),
            Control("track_free_libc.assertion.2",
                    "allocator mismatch: libc free() called on OpenSSL secure/heap buffer",
                    "-DNEGATIVE_CONTROL_ALLOC"),
        ),
    ),
    HarnessSpec(
        name="eh_leb128",
        controls=(Control("readUleb128_BuggyCpp.assertion.1",
                          "32-bit signed left-shift UB in pre-fix C++ ReadULEB128"),),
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
    control: Optional[Control] = None,
) -> tuple[bool, str]:
    suffix = control.flag[2:].lower() if control else "fix"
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
        *([control.flag] if control else []),
        str(src_path),
        "-o",
        str(out_bin),
    ]
    comp = run_cmd(compile_cmd)
    if comp.returncode != 0:
        return False, f"COMPILE FAILED ({suffix}):\n{comp.stderr.strip()}"

    exe = run_cmd([str(out_bin)], timeout=120)
    if not control:
        if exe.returncode != 0:
            return False, f"FIXED RUN FAILED (rc={exe.returncode}):\nstdout: {exe.stdout.strip()}\nstderr: {exe.stderr.strip()}"
        return True, exe.stdout.strip() or "PASS"
    assertion = rf"VERIFY_ASSERT FAILED at {re.escape(str(src_path))}:\d+: {re.escape(control.message)} \(.+\)"
    if exe.returncode != -signal.SIGABRT or not re.fullmatch(assertion, exe.stderr.strip()):
        return False, f"Expected {control.property_id}, got rc={exe.returncode}: {exe.stderr.strip()}"
    return True, f"CAUGHT {control.property_id}: {control.message}"


def check_results(res, control: Optional[Control]) -> tuple[bool, str]:
    try:
        events = json.loads(res.stdout)
        properties, = [event["result"] for event in events if "result" in event]
        verdict, = [event["cProverStatus"] for event in events if "cProverStatus" in event]
        if any(event.get("messageType") == "ERROR" for event in events):
            return False, "CBMC reported a tool error"
        if not properties or any(p["status"] not in ("SUCCESS", "FAILURE") for p in properties):
            return False, "Missing or incomplete CBMC results"
        failed = [p for p in properties if p["status"] == "FAILURE"]
        ids = [p["property"] for p in failed]
        if not control and res.returncode == 0 and verdict == "success" and not failed:
            return True, "VERIFICATION SUCCESSFUL"
        if control and res.returncode == 10 and verdict == "failure":
            expected = [control.property_id]
            if control.companion:
                expected.append(control.companion)
            if sorted(ids) == sorted(expected):
                for prop in failed:
                    witness = prop["trace"][-1]
                    if witness["stepType"] != "failure" or witness["property"] != prop["property"]:
                        return False, f"Mismatched CBMC witness for {prop['property']}"
                    if prop["property"] == control.property_id and prop["description"] != control.message:
                        return False, "Wrong CBMC assertion description"
                return True, f"CAUGHT {control.property_id}: {control.message}"
        return False, f"Unexpected CBMC result: rc={res.returncode}, {verdict}, failures={ids} {res.stderr}"
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        return False, f"Invalid CBMC output (rc={res.returncode}): {exc} {res.stderr[-1000:]}"


def run_cbmc_check(
    cbmc_bin: str,
    spec: HarnessSpec,
    inc_flags: List[str],
    control: Optional[Control] = None,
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
        "--json-ui",
        *([control.flag, "--trace"] if control else []),
        str(src_path),
    ]
    res = run_cmd(cmd, timeout=420 if spec.name == "eh_leb128" else 180)
    return check_results(res, control)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run Suite 2 Direct-Source CBMC & ASan+UBSan verification harnesses."
    )
    parser.add_argument(
        "--stdx",
        type=Path,
        default=os.getenv("STDX_ROOT"),
        help="Path to cangjie-stdx checkout containing real TLS & JSON native C sources.",
    )
    parser.add_argument(
        "--stdlib",
        type=Path,
        default=os.getenv("STDLIB_ROOT"),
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
            ok_fix, msg_fix = run_sanitizer_check(cc, spec, inc_flags, tmpdir)
            print(f"  [ASan+UBSan fixed]            : {'PASS' if ok_fix else 'FAIL'} — {msg_fix}")
            if not ok_fix:
                failures += 1

            for control in spec.controls:
                total_checks += 1
                label = control.flag[2:].lower()
                ok_neg, msg_neg = run_sanitizer_check(cc, spec, inc_flags, tmpdir, control)
                print(f"  [ASan+UBSan {label:16s}] : {'PASS' if ok_neg else 'FAIL'} — {msg_neg}")
                if not ok_neg:
                    failures += 1

            if cbmc_bin:
                total_checks += 1
                ok_cfix, msg_cfix = run_cbmc_check(cbmc_bin, spec, inc_flags)
                print(f"  [CBMC fixed]                  : {'PASS' if ok_cfix else 'FAIL'} — {msg_cfix}")
                if not ok_cfix:
                    failures += 1

                for control in spec.controls:
                    total_checks += 1
                    ok_cneg, msg_cneg = run_cbmc_check(cbmc_bin, spec, inc_flags, control)
                    print(f"  [CBMC {control.flag[2:].lower()}] : {'PASS' if ok_cneg else 'FAIL'} — {msg_cneg}")
                    if not ok_cneg:
                        failures += 1

            print()

    passed_checks = total_checks - failures
    print(f"SUMMARY: {passed_checks}/{total_checks} checks PASSED ({len(selected)} harnesses)")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
