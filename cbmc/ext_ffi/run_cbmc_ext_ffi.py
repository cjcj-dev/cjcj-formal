#!/usr/bin/env python3
"""Direct-source CBMC and ASan+UBSan runner for the TLS and zlib C FFI wrappers.

For each harness: a sanitizer build must pass and its -DNEGATIVE_CONTROL build must fail for the expected
reason; with cbmc on $PATH both are repeated under CBMC. FIND_* builds reproduce known findings. They are
reported but never change the exit code, so fixing production code does not break this suite.

exit: 0 all checks passed, 1 a check failed, 2 bad setup (missing source, compiler or required cbmc)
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
CBMC_BUDGET_S = 30
TIMEOUT_S = 180
OOB = r"AddressSanitizer: heap-buffer-overflow"


@dataclass(frozen=True)
class Spec:
    name: str
    source: str
    unwind: int
    neg_cbmc: str  # regex a failed CBMC property line must match
    stubs: str = "stubs"
    lengths: tuple = (1, 2, 3, 4)  # CBMC proves the harness once per -DEXT_LEN value
    finds: tuple = ()  # (define, description)

    @property
    def harness(self):
        return f"harness_{self.name}.c"


SPECS = (
    Spec("tls_alpn", "src/stdx/net/tls/native/alpn.c", 7, r"memcpy source region readable", finds=(
        ("FIND_CLEAR_DANGLING", "latent: AlpnClear frees before set_ex_data(NULL); if that fails, double free"),)),
    Spec("tls_hostname", "src/stdx/net/tls/native/hostname.c", 8, r"pointer outside object bounds",
         lengths=(0, 1, 2, 3, 4, 5, 6), finds=(
        ("FIND_ABI", "native.cj:112 declares 4 arguments, hostname.c:41 takes 3: loader error lost"),
        ("FIND_EMPTY_VERIFY", "latent: SetHostNameForVerify(\"\") returns 1 with no name bound"))),
    Spec("tls_bio", "src/stdx/net/tls/native/tls_bio.c", 7, r"memcpy destination region writeable", finds=(
        ("FIND_UNMAP_TRUNC", "latent: CJ_TLS_BIO_Unmap narrows position to int; Cangjie maps only 33 KiB buffers"),)),
    Spec("zlib_wrapper", "src/stdx/compress/zlib/native/zlib.c", 7, r"pointer outside object bounds",
         stubs="stubs_zlib", finds=(
        ("FIND_UNINIT_STATE", "latent: CJ_CreateZlibStream leaves state unset; failed Init then Fini reads it"),)),
)


def run(cmd):
    start = time.monotonic()
    try:
        p = subprocess.run(cmd, text=True, errors="replace", capture_output=True, timeout=TIMEOUT_S,
                           env=dict(os.environ, LC_ALL="C"))
        rc, out = p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        rc, out = None, f"timed out after {TIMEOUT_S}s"
    return rc, out, time.monotonic() - start


def tail(text, n=15):
    return "\n".join("      " + ln for ln in text.strip().splitlines()[-n:])


def flags_for(spec, stdx, stubs=True):
    out = [f"-I{COMMON}", f"-I{HERE}", f'-DEXT_FFI_SRC="{stdx / spec.source}"']
    return out + ([f"-I{HERE / spec.stubs}"] if stubs else [])


def build(cc, spec, flags, tmp, tag, libs=()):
    exe = tmp / f"{spec.name}_{tag}"
    rc, out, _ = run([cc, "-std=gnu11", "-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address,undefined",
                      "-fno-sanitize-recover=all", "-Wall", "-Wextra", "-Wno-unused-function", "-Wno-unused-parameter",
                      "-pthread", *flags, str(HERE / spec.harness), "-o", str(exe), *libs])
    return (exe, out) if rc == 0 else (None, out)


def native(cc, spec, flags, tmp, tag, expect=None, libs=()):
    """expect=None: must exit 0. Otherwise must fail with output matching expect."""
    exe, out = build(cc, spec, flags, tmp, tag, libs)
    if exe is None:
        return False, f"compile failed\n{tail(out)}", 0.0
    rc, out, secs = run([str(exe)])
    if expect is None:
        lines = out.strip().splitlines()
        return (True, lines[-1] if lines else "ok", secs) if rc == 0 else (False, f"exit {rc}\n{tail(out, 40)}", secs)
    hit = re.search(expect, out)
    if rc != 0 and hit:
        return True, f"caught: {hit.group(0)}", secs
    return False, f"not caught as expected (exit {rc})\n{tail(out)}", secs


def cbmc(binary, spec, flags, expect=None):
    rc, out, secs = run([binary, "--object-bits", "10", "--bounds-check", "--pointer-check", "--signed-overflow-check",
                         "--unsigned-overflow-check", "--unwind", str(spec.unwind), "--unwinding-assertions",
                         *flags, str(HERE / spec.harness)])
    failed = [ln.strip() for ln in out.splitlines() if ln.rstrip().endswith(": FAILURE")]
    if expect is None:
        if rc == 0 and "VERIFICATION SUCCESSFUL" in out:
            m = re.search(r"\*\* 0 of (\d+) failed", out)
            return True, f"VERIFICATION SUCCESSFUL ({m.group(1) if m else '?'} properties)", secs
        return False, f"cbmc exit {rc}\n{tail(chr(10).join(failed)) if failed else tail(out)}", secs
    hits = [ln for ln in failed if re.search(expect, ln)]
    if rc == 10 and hits:
        return True, f"caught: {hits[0]}", secs
    return False, f"not caught as expected (exit {rc})\n{tail(chr(10).join(failed) or out)}", secs


def cbmc_lengths(binary, spec, flags):
    worst = 0.0
    msg = ""
    for n in spec.lengths:
        ok, msg, secs = cbmc(binary, spec, [*flags, f"-DEXT_LEN={n}"])
        worst = max(worst, secs)
        if ok and secs > CBMC_BUDGET_S:
            ok, msg = False, f"over the {CBMC_BUDGET_S}s budget"
        if not ok:
            return False, f"EXT_LEN={n}: {msg}", secs
    return True, f"{msg}, EXT_LEN {spec.lengths[0]}..{spec.lengths[-1]} (slowest shown)", worst


def check_anchors(roots):
    bad, count, seen = [], 0, set()
    for a in json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))["anchors"]:
        seen.add(a["harness"])
        path = roots[a["repo"]] / a["file"]
        if not path.is_file():
            bad.append(f"missing file {path}")
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for sym in a["symbols"]:
            count += 1
            if not re.search(rf"\b{re.escape(sym)}\b", text):
                bad.append(f"{path}: symbol not found: {sym}")
    bad += [f"runner and anchors.json disagree on {h}" for h in {s.harness for s in SPECS} ^ seen]
    return count, bad


def main():
    ap = argparse.ArgumentParser(description="Run the TLS/zlib FFI CBMC and sanitizer harnesses.")
    ap.add_argument("--stdx", type=Path, default=Path("/tmp/wt_stdx_enc_log"), help="cangjie-stdx checkout")
    ap.add_argument("--stdlib", type=Path, default=Path("/root/cj_build/wt_009_stdlib"),
                    help="stdlib checkout; accepted for a uniform CLI, no anchor uses it yet")
    ap.add_argument("--require-cbmc", action="store_true", help="fail when cbmc is not on $PATH")
    ap.add_argument("--cc", help="C compiler (default: first of gcc, clang, cc)")
    ap.add_argument("--only", choices=[s.name for s in SPECS], help="run a single harness")
    args = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)

    stdx = args.stdx.resolve()
    cc = shutil.which(args.cc) if args.cc else next(filter(None, map(shutil.which, ("gcc", "clang", "cc"))), None)
    if not cc:
        print(f"ERROR: C compiler not found: {args.cc or 'gcc/clang/cc'}", file=sys.stderr)
        return 2
    binary = shutil.which("cbmc")
    if args.require_cbmc and not binary:
        print("ERROR: --require-cbmc given but cbmc is not on $PATH", file=sys.stderr)
        return 2
    count, bad = check_anchors({"cangjie-stdx": stdx, "cangjie-stdlib": args.stdlib.resolve()})
    if bad:
        print("ERROR: source anchors do not match:\n  " + "\n  ".join(bad), file=sys.stderr)
        return 2
    print(f"anchors: {count} symbols ok; cc={cc}; cbmc={binary or 'not found, CBMC checks SKIPPED'}")

    failures = 0

    def report(kind, name, result):
        nonlocal failures
        ok, msg, secs = result
        failures += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] {name:<13} {kind:<13} {secs:6.2f}s  {msg}")

    with tempfile.TemporaryDirectory(prefix="ext_ffi_") as t:
        tmp = Path(t)
        for spec in (s for s in SPECS if args.only in (None, s.name)):
            flags = flags_for(spec, stdx)
            neg = [*flags, "-DNEGATIVE_CONTROL"]
            report("asan+ubsan", spec.name, native(cc, spec, flags, tmp, "pos"))
            report("asan negative", spec.name, native(cc, spec, neg, tmp, "neg", OOB))
            if binary:
                report("cbmc", spec.name, cbmc_lengths(binary, spec, flags))
                report("cbmc negative", spec.name, cbmc(binary, spec, neg, spec.neg_cbmc))
            if spec.name == "zlib_wrapper":
                real = [*flags_for(spec, stdx, stubs=False), "-DEXT_FFI_REAL_ZLIB"]
                probe = tmp / "probe.c"
                probe.write_text("#include <zlib.h>\nint main(void){return zlibVersion()==0;}\n")
                if run([cc, str(probe), "-o", str(tmp / "probe"), "-lz"])[0] == 0:
                    report("system zlib", spec.name, native(cc, spec, real, tmp, "real", libs=("-lz",)))
                else:
                    print(f"[SKIP] {spec.name:<13} system zlib   zlib headers or library not installed")
            for define, text in spec.finds:
                fl = [*flags, f"-D{define}"]
                got = [("asan", native(cc, spec, fl, tmp, define, r"AddressSanitizer: [\w-]+|runtime error: .*|VERIFY_ASSERT FAILED.*")[:2])]
                if binary:
                    got.append(("cbmc", cbmc(binary, spec, fl, r".")[:2]))
                state = ", ".join(f"{k} {'reproduced' if ok else 'NOT reproduced'}" for k, (ok, _) in got)
                print(f"[FIND] {spec.name:<13} {define}: {state}\n         {text}")
                for k, (_, m) in got:
                    print(f"         {k}: {m.splitlines()[0]}")
    print(f"RESULT: {'FAIL, ' + str(failures) + ' check(s) failed' if failures else 'PASS'}"
          f"{'' if binary else ' (sanitizers only, cbmc not run)'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
