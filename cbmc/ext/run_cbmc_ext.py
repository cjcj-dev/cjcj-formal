#!/usr/bin/env python3
"""Extended direct-source CBMC and ASan+UBSan harness runner.

Each harness #includes an unmodified production C file. For each one this runs:
  1. an ASan+UBSan build, which must pass,
  2. the same build with -DNEGATIVE_CONTROL, which must fail for the expected reason,
  3. both variants again under CBMC when it is on $PATH.

exit: 0 all checks passed, 1 a check failed, 2 bad setup (missing source, compiler or
      required cbmc)
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMON = HERE.parent / "harnesses"
BUDGET_S = 30
TIMEOUT_S = 180

SOURCES = {
    "EXT_UTF8_FIX_C": ("stdx", "src/stdx/fuzz/native/utf8_fix.c"),
    "EXT_JSON_STREAM_UTILS_C": ("stdx", "src/stdx/encoding/json/stream/native/utils.c"),
    "EXT_ARRAY_BLOCKING_QUEUE_C": (
        "stdlib", "stdlib/libs/std/collection/concurrent/native/array_blocking_queue_ffi.c"),
    "EXT_NET_UTILS_C": ("stdlib", "stdlib/libs/std/net/native/utils.c"),
}


@dataclass(frozen=True)
class Spec:
    name: str
    harness: str
    source: str
    unwind: int
    neg_native: str  # regex the sanitizer or assertion output must match
    neg_cbmc: str  # regex a failed CBMC property line must match
    defines: tuple = ()
    cflags: tuple = ()
    lengths: tuple = ()  # CBMC proves the harness once per -DEXT_LEN value


OOB_NATIVE = r"AddressSanitizer: heap-buffer-overflow"
OOB_CBMC = r"pointer outside object bounds"
LOST_MSG = r"successful strerror_r yields a message"

SPECS = (
    Spec("utf8_fix", "harness_utf8_fix.c", "EXT_UTF8_FIX_C", 8, OOB_NATIVE, OOB_CBMC, lengths=(1, 2, 3, 4, 5, 6)),
    Spec("json_stream", "harness_json_stream.c", "EXT_JSON_STREAM_UTILS_C", 8, OOB_NATIVE, OOB_CBMC,
         defines=("-D_GNU_SOURCE",), lengths=(1, 2, 3, 4, 5)),
    Spec("json_float_print", "harness_json_stream.c", "EXT_JSON_STREAM_UTILS_C", 9, OOB_NATIVE,
         r"memcpy destination region writeable", defines=("-D_GNU_SOURCE", "-DEXT_FLOAT")),
    Spec("array_blocking_queue", "harness_array_blocking_queue.c", "EXT_ARRAY_BLOCKING_QUEUE_C", 6,
         OOB_NATIVE, OOB_CBMC, cflags=("-pthread",)),
    Spec("net_strerror_gnu", "harness_net_strerror.c", "EXT_NET_UTILS_C", 212, LOST_MSG, LOST_MSG,
         defines=("-D_GNU_SOURCE",)),
    Spec("net_strerror_xsi", "harness_net_strerror.c", "EXT_NET_UTILS_C", 212, LOST_MSG, LOST_MSG),
    Spec("net_writev_fallback", "harness_net_writev.c", "EXT_NET_UTILS_C", 7, OOB_NATIVE, OOB_CBMC),
    Spec("net_writev_rt_net", "harness_net_writev.c", "EXT_NET_UTILS_C", 7, OOB_NATIVE, OOB_CBMC,
         defines=("-DEXT_WITH_RT_NET",)),
)


def run(cmd):
    env = dict(os.environ, LC_ALL="C")
    start = time.monotonic()
    try:
        p = subprocess.run(cmd, text=True, errors="replace", capture_output=True, timeout=TIMEOUT_S, env=env)
        rc, out = p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        rc, out = None, f"timed out after {TIMEOUT_S}s"
    return rc, out, time.monotonic() - start


def tail(text, n=15):
    return "\n".join("      " + ln for ln in text.strip().splitlines()[-n:])


def native(cc, spec, flags, negative, tmp):
    exe = tmp / f"{spec.name}{'_neg' if negative else ''}"
    cmd = [cc, "-std=gnu11", "-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address,undefined",
           "-fno-sanitize-recover=all", "-Wall", "-Wextra", "-Wno-unused-function", *spec.cflags, *flags]
    if negative:
        cmd.append("-DNEGATIVE_CONTROL")
    rc, out, _ = run([*cmd, str(HERE / spec.harness), "-o", str(exe)])
    if rc != 0:
        return False, f"compile failed\n{tail(out)}", 0.0
    rc, out, secs = run([str(exe)])
    if rc is None:
        return False, out, secs
    if not negative:
        if rc != 0:
            return False, f"exit {rc}\n{tail(out)}", secs
        lines = [ln for ln in out.splitlines() if ln.strip() and not ln.startswith("==")]
        return True, lines[-1] if lines else "ok", secs
    hit = re.search(spec.neg_native, out)
    if rc == 0 or not hit:
        return False, f"negative control not caught as expected (exit {rc})\n{tail(out)}", secs
    return True, f"caught: {hit.group(0)}", secs


def cbmc_all(binary, spec, flags, negative):
    """Run every length; report the slowest run's time and the first failure."""
    if negative or not spec.lengths:
        return cbmc(binary, spec, flags, negative)
    worst = 0.0
    for n in spec.lengths:
        ok, msg, secs = cbmc(binary, spec, [*flags, f"-DEXT_LEN={n}"], negative)
        worst = max(worst, secs)
        if not ok:
            return False, f"length {n}: {msg}", secs
    return True, f"{msg}, each length {spec.lengths[0]}..{spec.lengths[-1]} (slowest shown)", worst


def cbmc(binary, spec, flags, negative):
    cmd = [binary, "--object-bits", "10", "--bounds-check", "--pointer-check", "--signed-overflow-check",
           "--unsigned-overflow-check", "--unwind", str(spec.unwind), "--unwinding-assertions", *flags]
    if negative:
        cmd.append("-DNEGATIVE_CONTROL")
    rc, out, secs = run([*cmd, str(HERE / spec.harness)])
    failed = [ln.strip() for ln in out.splitlines() if ln.rstrip().endswith(": FAILURE")]
    if not negative:
        if rc == 0 and "VERIFICATION SUCCESSFUL" in out:
            m = re.search(r"\*\* 0 of (\d+) failed", out)
            return True, f"VERIFICATION SUCCESSFUL ({m.group(1) if m else '?'} properties)", secs
        return False, f"cbmc exit {rc}\n" + (tail("\n".join(failed)) if failed else tail(out)), secs
    hits = [ln for ln in failed if re.search(spec.neg_cbmc, ln)]
    if rc == 10 and hits:
        return True, f"caught: {hits[0]}", secs
    return False, f"negative control not caught as expected (exit {rc})\n{tail(out)}", secs


def check_anchors(roots):
    bad = []
    count = 0
    anchored = set()
    for a in json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))["anchors"]:
        anchored.update(a["harnesses"])
        path = roots[a["repo"]] / a["file"]
        text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
        if text is None:
            bad.append(f"missing file {path}")
            continue
        for sym in a["symbols"]:
            count += 1
            if sym not in text:
                bad.append(f"{path}: symbol not found: {sym}")
    for name in {s.name for s in SPECS} ^ anchored:
        bad.append(f"harness table and anchors.json disagree on: {name}")
    return count, bad


def main():
    ap = argparse.ArgumentParser(description="Run the extended direct-source CBMC / sanitizer harnesses.")
    ap.add_argument("--stdx", type=Path, default=Path("/tmp/wt_stdx_enc_log"), help="cangjie-stdx checkout")
    ap.add_argument("--stdlib", type=Path, default=Path("/root/cj_build/wt_009_stdlib"),
                    help="checkout containing stdlib/libs/std")
    ap.add_argument("--require-cbmc", action="store_true", help="fail when cbmc is not on $PATH")
    ap.add_argument("--cc", help="C compiler (default: first of gcc, clang, cc)")
    ap.add_argument("--only", choices=[s.name for s in SPECS], help="run a single harness")
    args = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)

    roots = {"stdx": args.stdx.resolve(), "stdlib": args.stdlib.resolve()}
    cc = shutil.which(args.cc) if args.cc else next(filter(None, map(shutil.which, ("gcc", "clang", "cc"))), None)
    if not cc:
        print(f"ERROR: C compiler not found: {args.cc or 'gcc/clang/cc'}", file=sys.stderr)
        return 2
    cbmc_bin = shutil.which("cbmc")
    if args.require_cbmc and not cbmc_bin:
        print("ERROR: --require-cbmc given but cbmc is not on $PATH", file=sys.stderr)
        return 2
    count, bad = check_anchors(roots)
    if bad:
        print("ERROR: source anchors do not match:\n  " + "\n  ".join(bad), file=sys.stderr)
        return 2

    print("Extended direct-source CBMC / sanitizer harnesses")
    print(f"  cc     : {cc}")
    print(f"  cbmc   : {cbmc_bin or 'not installed, CBMC checks SKIPPED (sanitizers only)'}")
    print(f"  anchors: {count} symbols present")

    total = failures = skipped = 0
    with tempfile.TemporaryDirectory(prefix="cjcj_cbmc_ext_") as td:
        for spec in SPECS:
            if args.only and spec.name != args.only:
                continue
            repo, rel = SOURCES[spec.source]
            flags = [f"-I{COMMON}", f"-I{HERE}", f'-D{spec.source}="{roots[repo] / rel}"', *spec.defines]
            print(f"=== {spec.name} ({rel})")
            checks = [("sanitizers", lambda n: native(cc, spec, flags, n, Path(td)))]
            if cbmc_bin:
                checks.append(("cbmc", lambda n: cbmc_all(cbmc_bin, spec, flags, n)))
            else:
                skipped += 2
            for label, fn in checks:
                for negative in (False, True):
                    ok, msg, secs = fn(negative)
                    total += 1
                    failures += not ok
                    kind = "negative" if negative else "real"
                    slow = f"  [WARN over {BUDGET_S}s budget]" if secs > BUDGET_S else ""
                    print(f"  [{'PASS' if ok else 'FAIL'}] {label:10} {kind:8} {secs:6.2f}s  {msg}{slow}")
    note = f", {skipped} CBMC checks skipped" if skipped else ""
    print(f"== {'PASS' if not failures else 'FAIL'}: {total - failures}/{total} checks passed{note}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
