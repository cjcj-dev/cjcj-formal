#!/usr/bin/env python3
"""Direct-source CBMC and ASan+UBSan runner for the stdx SM4/random, UTF-8 repair, TLS cipher list and JSON scanner native code.

For each harness: the sanitizer build must pass under every available compiler, and each -DNEGATIVE_CONTROL build must fail for the
expected reason, natively and under CBMC. FIND_* builds reproduce known findings. They are reported but never change the exit code.

cbmc is taken from --cbmc, $CBMC, $PATH, or an unpacked package matching /tmp/*/root/usr/bin/cbmc, in that order.

exit: 0 all checks passed, 1 a check failed, 2 bad setup (missing source, compiler or required cbmc)
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMON = HERE.parent / "harnesses"
CBMC_BUDGET_S = 120
TIMEOUT_S = 120


@dataclass(frozen=True)
class Control:
    job: tuple   # CBMC job (case, length, unwind); the native build gets the same case
    native: str  # regexes the failure must match
    cbmc: str
    define: str = "NEGATIVE_CONTROL"
    text: str = ""


@dataclass(frozen=True)
class Spec:
    name: str
    sources: tuple  # included as SC_SRC, SC_SRC2, SC_SRC3
    jobs: tuple     # CBMC jobs: (SC_CASE, SC_LEN, unwind)
    negatives: tuple
    finds: tuple = ()

    @property
    def harness(self):
        return f"harness_{self.name}.c"


SPECS = (
    Spec("crypto_wasm", ("src/stdx/crypto/crypto/native/crypto_wasm.c",),
         jobs=((0, 0, 20), *((1, n, 5) for n in (0, 1, 256, 257, 600)), *((2, n, 130) for n in range(4)),
               *((3, n, 130) for n in (1, 16, 17)), *((4, n, 130) for n in range(8)),
               *((5, n, 130) for n in (1, 17)), *((6, n, 130) for n in (1, 12, 16, 17, 128)),
               *((7, n, 700) for n in (1, 12, 16, 128)), *((8, m, 5) for m in range(6))),
         negatives=(Control((4, 3, 130), r"AddressSanitizer: heap-buffer-overflow", r"memcpy destination region writeable"),)),
    Spec("utf8_fix", ("src/stdx/fuzz/native/utf8_fix.c",),
         jobs=tuple((0, n, n + 1) for n in range(1, 7)),
         negatives=(Control((0, 3, 5), r"AddressSanitizer: heap-buffer-overflow", r"CJ_fix_to_utf8.*pointer outside object bounds"),)),
    Spec("tls_ciphers_json", ("src/stdx/net/tls/native/ciphers.c", "src/stdx/net/tls/native/versions.c",
                              "src/stdx/encoding/json/stream/native/utils.c"),
         jobs=(*((0, n, n + 3) for n in (-1, 0, 1, 2, 3)), (1, 0, 4), (2, 0, 4), *((3, n, n + 1) for n in range(1, 7)),
               *((4, n, 34) for n in (1, 8, 32))),
         negatives=(Control((0, 1, 5), r"VERIFY_ASSERT FAILED.*every suite and name released.*", r"every suite and name released"),
                    Control((3, 2, 5), r"AddressSanitizer: heap-buffer-overflow", r"CJ_ReadString.*pointer outside object bounds")),
         finds=(Control((0, 1, 5), r"VERIFY_ASSERT FAILED.*SSL_CTX released.*", r"SSL_CTX released", "FIND_CTX_LEAK",
                        "ciphers.c:74-76: CJ_TLS_DYN_GetAllCipherSuites returns without SSL_CTX_free when SSL_CTX_get_ciphers gives NULL"),)),
)


def run(cmd):
    start = time.monotonic()
    try:
        p = subprocess.run(cmd, text=True, errors="replace", capture_output=True, timeout=TIMEOUT_S, env=dict(os.environ, LC_ALL="C"))
        rc, out = p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        rc, out = None, f"timed out after {TIMEOUT_S}s"
    return rc, out, time.monotonic() - start


def tail(text, n=15):
    return "\n".join("      " + ln for ln in text.strip().splitlines()[-n:])


def flags_for(spec, stdx):
    out = ["-D_GNU_SOURCE", f"-I{COMMON}", f"-I{HERE}", f"-I{HERE / 'stubs'}", f"-I{stdx / 'src/stdx'}"]
    return out + [f'-DSC_SRC{i or ""}="{stdx / src}"' for i, src in zip((0, 2, 3), spec.sources)]


def native(cc, spec, flags, tmp, control=None):
    """Without a control the program must exit 0. With one it must fail with matching output."""
    exe = Path(tempfile.mkdtemp(dir=tmp)) / spec.name
    extra = [] if control is None else [f"-D{control.define}", f"-DSC_CASE={control.job[0]}"]
    rc, out, _ = run([cc, "-std=gnu11", "-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address,undefined",
                      "-fno-sanitize-recover=all", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter", *flags, *extra,
                      str(HERE / spec.harness), "-o", str(exe)])
    if rc != 0:
        return False, f"compile failed\n{tail(out)}", 0.0
    rc, out, secs = run([str(exe)])
    if control is None:
        return rc == 0, out.strip() if rc == 0 else f"exit {rc}\n{tail(out, 40)}", secs
    hit = re.search(control.native, out)
    if rc not in (0, None) and hit:
        return True, f"caught: {hit.group(0)}", secs
    return False, f"not caught as expected (exit {rc})\n{tail(out)}", secs


def cbmc(binary, spec, flags, job, control=None):
    case, length, unwind = job
    extra = [] if control is None else [f"-D{control.define}"]
    rc, out, secs = run([binary, "--object-bits", "10", "--bounds-check", "--pointer-check", "--signed-overflow-check",
                         "--unsigned-overflow-check", "--slice-formula", "--unwind", str(unwind), "--unwinding-assertions",
                         f"-DSC_CASE={case}", f"-DSC_LEN={length}", *flags, *extra, str(HERE / spec.harness)])
    failed = [ln.strip() for ln in out.splitlines() if ln.rstrip().endswith(": FAILURE")]
    if control is None:
        if rc == 0 and "VERIFICATION SUCCESSFUL" in out:
            m = re.search(r"\*\* 0 of (\d+) failed", out)
            msg = f"{m.group(1) if m else '?'} properties"
            return (True, msg, secs) if secs < CBMC_BUDGET_S else (False, f"over the {CBMC_BUDGET_S}s budget", secs)
        return False, f"cbmc exit {rc}\n{tail(chr(10).join(failed) if failed else out)}", secs
    hits = [ln for ln in failed if re.search(control.cbmc, ln)]
    if rc == 10 and hits:
        return True, f"caught: {hits[0]}", secs
    return False, f"not caught as expected (exit {rc})\n{tail(chr(10).join(failed) or out)}", secs


def check_anchors(stdx):
    bad, count, seen = [], 0, set()
    for a in json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))["anchors"]:
        seen.add(a["harness"])
        path = stdx / a["file"]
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
    ap = argparse.ArgumentParser(description="Run the stdx_fuzz_net_c CBMC and sanitizer harnesses.")
    ap.add_argument("--stdx", type=Path, default=Path("/tmp/wt_stdx_enc_log"), help="cangjie-stdx checkout")
    ap.add_argument("--cbmc", help="cbmc binary")
    ap.add_argument("--require-cbmc", action="store_true", help="fail when cbmc is not found")
    ap.add_argument("--cc", action="append", help="C compiler; repeatable (default: gcc and clang, whichever exist)")
    ap.add_argument("--only", choices=[s.name for s in SPECS], help="run a single harness")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="parallel processes")
    ap.add_argument("-v", "--verbose", action="store_true", help="print the time of every CBMC job")
    args = ap.parse_args()
    begin = time.monotonic()
    sys.stdout.reconfigure(line_buffering=True)

    stdx = args.stdx.resolve()
    ccs = [p for p in map(shutil.which, args.cc or ("gcc", "clang")) if p]
    if not ccs or (args.cc and len(ccs) != len(args.cc)):
        print("ERROR: C compiler not found", file=sys.stderr)
        return 2
    wanted = args.cbmc or os.environ.get("CBMC")
    binary = shutil.which(wanted or "cbmc")
    if not binary and not wanted:
        binary = next((p for p in sorted(glob.glob("/tmp/*/root/usr/bin/cbmc")) if os.access(p, os.X_OK)), None)
    if not binary and (args.require_cbmc or wanted):
        print(f"ERROR: cbmc not found: {wanted or 'cbmc'}", file=sys.stderr)
        return 2
    count, bad = check_anchors(stdx)
    if bad:
        print("ERROR: source anchors do not match:\n  " + "\n  ".join(bad), file=sys.stderr)
        return 2
    version = run([binary, "--version"])[1].split()[0] if binary else ""
    print(f"anchors: {count} symbols ok; cc={', '.join(ccs)}; cbmc={f'{binary} {version}' if binary else 'NOT FOUND, CBMC checks SKIPPED'}")

    failures = 0

    def report(kind, name, result):
        nonlocal failures
        ok, msg, secs = result
        failures += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] {name:<17} {kind:<20} {secs:6.2f}s  {msg}")

    specs = [s for s in SPECS if args.only in (None, s.name)]
    with tempfile.TemporaryDirectory(prefix="stdx_fuzz_net_c_") as t, ThreadPoolExecutor(max(1, args.jobs)) as pool:
        work = []
        for spec in specs:
            fl = flags_for(spec, stdx)
            work.append((spec, {
                "native": [(cc, pool.submit(native, cc, spec, fl, t)) for cc in ccs],
                "native_neg": [(cc, pool.submit(native, cc, spec, fl, t, c)) for c in spec.negatives for cc in ccs],
                "cbmc": [(j, pool.submit(cbmc, binary, spec, fl, j)) for j in spec.jobs] if binary else [],
                "cbmc_neg": [pool.submit(cbmc, binary, spec, fl, c.job, c) for c in spec.negatives] if binary else [],
                "finds": [(f, pool.submit(native, ccs[0], spec, fl, t, f), pool.submit(cbmc, binary, spec, fl, f.job, f) if binary else None)
                          for f in spec.finds],
            }))
        for spec, w in work:
            for cc, r in w["native"]:
                report(f"{Path(cc).name} asan+ubsan", spec.name, r.result())
            for cc, r in w["native_neg"]:
                report(f"{Path(cc).name} negative", spec.name, r.result())
            if w["cbmc"]:
                results = [(j, *r.result()) for j, r in w["cbmc"]]
                if args.verbose:
                    for j, ok, msg, secs in results:
                        print(f"       case {j[0]} len {j[1]:<4} {secs:6.2f}s  {msg.splitlines()[0]}")
                broken = [f"case {j[0]} len {j[1]}: {msg}" for j, ok, msg, _ in results if not ok]
                slowest = max(secs for *_, secs in results)
                report("cbmc", spec.name, (not broken, "\n".join(broken) or f"{len(results)} runs VERIFICATION SUCCESSFUL (time: slowest run)", slowest))
            for r in w["cbmc_neg"]:
                report("cbmc negative", spec.name, r.result())
            for f, nat, sym in w["finds"]:
                got = [("asan", nat.result())] + ([("cbmc", sym.result())] if sym else [])
                state = ", ".join(f"{k} {'reproduced' if ok else 'NOT reproduced'}" for k, (ok, _, _) in got)
                print(f"[FIND] {spec.name:<17} {f.define}: {state}\n         {f.text}")
                for k, (_, m, _) in got:
                    print(f"         {k}: {m.splitlines()[0]}")
    print(f"RESULT: {f'FAIL, {failures} check(s) failed' if failures else 'PASS'} in {time.monotonic() - begin:.1f}s"
          f"{'' if binary else ' (sanitizers only, cbmc not run)'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
