#!/usr/bin/env python3
"""Direct-source CBMC and ASan+UBSan runner for the stdx TLS native code (keys/certs, DH parameters, errors, provider helper).

Every harness must pass under gcc and clang sanitizers and under CBMC, its -DNEGATIVE_CONTROL build must fail for the
expected reason, and every CBMC scenario must reach its end (-DREACHABILITY). FIND_* builds reproduce known findings. They
are reported but never change the exit code, so fixing production code does not break this suite.

exit: 0 all checks passed, 1 a check failed, 2 bad setup (missing source, compiler or cbmc)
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
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMON = HERE.parent / "harnesses"
NATIVE = "src/stdx/net/tls/native/"
CBMC_FALLBACK = "/tmp/cjcj_ext_tools/cbmc/usr/bin/cbmc"
CBMC_BUDGET_S = 120
TOTAL_BUDGET_S = 300
RELEASED = "every object released exactly once"


@dataclass(frozen=True)
class Find:
    define: str
    job: tuple  # CBMC job (case, len, unwind) that reproduces it
    expect: str  # regex over native output and failed CBMC properties
    text: str


@dataclass(frozen=True)
class Spec:
    name: str
    sources: tuple  # included as TK_SRC, TK_SRC2
    jobs: tuple  # CBMC jobs: (TK_CASE, TK_LEN, unwind)
    neg_job: tuple
    finds: tuple = ()
    cbmc_args: tuple = ()

    @property
    def harness(self):
        return f"harness_{self.name}.c"


SPECS = (
    Spec("tls_keys_certs", ("tls_keys_certs.c",),
         jobs=((0, 0, 12), (0, 1, 12), (0, 2, 12), (1, 0, 12), (2, 0, 12), (2, 1, 12), (2, 2, 12), (3, 0, 12), (4, 0, 12),
               (5, 0, 12), (6, 3, 12), (7, 0, 12)),
         neg_job=(0, 1, 12),
         finds=(
             Find("FIND_EMPTY_KEYLESS_ID", (2, 0, 12), "the keyless key gets a non-empty id",
                  "tls_keys_certs.c:441 ignores a failed CertIssuerSerialSha256Hex: the keyless key is installed with an empty "
                  "KEYLESS_ID and 1 is returned"),
             Find("FIND_TRUST_ALL_REF_LEAK", (5, 0, 12), "peer certificate references are balanced",
                  "tls_keys_certs.c:530 takes a certificate reference even when sk_insert failed: the reference leaks"),
             Find("FIND_STALE_KEY_ERROR", (1, 0, 12), "success leaves no error",
                  "tls_keys_certs.c:151 a failed PKCS#8 probe records an error, decoding continues, and 1 is returned with the "
                  "error still set"),
             Find("FIND_PASSWORD_NUL", (6, 3, 12), "password length excludes the terminator",
                  "latent, no caller passes a password: CjPemPasswordCb (tls_keys_certs.c:37-39) counts the terminating NUL"),
             Find("FIND_CUSTOM_VERIFY_NULL_CTX", (7, 0, 12), "SSL_CTX_set_cert_verify_callback gets a context",
                  "latent: CJ_TLS_DYN_SetCustomVerifyMode (tls_keys_certs.c:739) lacks the NULL context check of its siblings"),
         )),
    Spec("dhparam_errors", ("dhparam.c", "errors.c"),
         jobs=((0, 0, 12), (0, 2, 12), (1, 0, 12), (1, 1, 12), (1, 2, 12), (2, 1, 12), (3, 1, 12)),
         neg_job=(0, 0, 12),
         cbmc_args=("--unwindset", "HandleErrorPutFromStack.0:4"),
         finds=(
             Find("FIND_LOST_ERROR", (3, 1, 12), "the error is recorded",
                  "errors.c:103 when copying the text fails (or errors.c:144, no BIO for an alert), the null, predicate and "
                  "alert reporters leave the exception empty "
                  "(HandleError has a fallback)"),
             Find("FIND_DH_NULL_DYNMSG", (0, 0, 12), r"null pointer of type '(?:struct )?DynMsg'|pointer NULL in dynMsg->found",
                  "latent, all callers pass one: dhparam.c:25 and :45 read dynMsg->found without the NULL check InitBioWithPem has"),
         )),
    Spec("provider_rootca", ("provider_helper.c",),
         jobs=((0, 0, 66), (1, 0, 66), (2, 0, 66), (3, 0, 18)),
         neg_job=(0, 0, 66)),
)


def run(cmd, timeout):
    start = time.monotonic()
    try:
        p = subprocess.run(cmd, text=True, errors="replace", capture_output=True, timeout=timeout, env=dict(os.environ, LC_ALL="C"))
        rc, out = p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        rc, out = None, f"timed out after {timeout}s"
    return rc, out, time.monotonic() - start


def tail(text, n=15):
    return "\n".join("      " + ln for ln in text.strip().splitlines()[-n:])


def flags_for(spec, stdx, openssl="stubs"):
    out = [f"-I{COMMON}", f"-I{HERE / openssl}", f"-I{stdx / 'src/stdx'}", f"-I{HERE}"]
    return out + [f'-DTK_SRC{i or ""}="{stdx / NATIVE / src}"' for i, src in zip((0, 2), spec.sources)]


def conformance(spec, stdx):
    """The stub declarations must agree with the production loader header and the installed OpenSSL."""
    if not Path("/usr/include/openssl/core_names.h").is_file():
        return True, "SKIPPED, OpenSSL headers not installed", 0.0
    rc, out, secs = run(["gcc", "-std=gnu11", "-fsyntax-only", "-Wno-deprecated-declarations",
                         *flags_for(spec, stdx, stdx / "src/stdx/dynamicLoader"), str(HERE / spec.harness)], 30)
    return rc == 0, "harness compiles against the real opensslSymbols.h" if rc == 0 else "\n" + tail(out), secs


def native(cc, spec, flags, tmp, tag, expect=None):
    """expect=None: must exit 0. Otherwise must fail with output matching expect."""
    exe = tmp / f"{spec.name}_{cc}_{tag}"
    rc, out, secs = run([cc, "-std=gnu11", "-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address,undefined",
                         "-fno-sanitize-recover=all", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter", *flags,
                         str(HERE / spec.harness), "-o", str(exe)], 30)
    if rc != 0:
        return False, f"compile failed\n{tail(out)}", secs
    rc, out, ran = run([str(exe)], 30)
    if expect is None:
        return rc == 0, out.strip().splitlines()[-1] if rc == 0 else f"exit {rc}\n{tail(out, 40)}", secs + ran
    hit = re.search(expect, out)
    if rc != 0 and hit:
        return True, f"caught: {hit.group(0)}", secs + ran
    return False, f"not caught as expected (exit {rc})\n{tail(out)}", secs + ran


def cbmc(binary, spec, flags, job, expect=None):
    case, length, unwind = job
    rc, out, secs = run([binary, "--object-bits", "10", "--bounds-check", "--pointer-check", "--signed-overflow-check", "--unsigned-overflow-check",
                         "--unwind", str(unwind), "--unwinding-assertions", *spec.cbmc_args, f"-DTK_CASE={case}",
                         f"-DTK_LEN={length}", *flags, str(HERE / spec.harness)], 2 * CBMC_BUDGET_S)
    failed = [ln.strip() for ln in out.splitlines() if ln.rstrip().endswith(": FAILURE")]
    if secs > CBMC_BUDGET_S:
        return False, f"over the {CBMC_BUDGET_S}s budget", secs
    if "no body for function" in out:
        return False, "unmodelled function\n" + tail("\n".join(ln for ln in out.splitlines() if "no body for" in ln)), secs
    if expect is None:
        m = re.search(r"\*\* 0 of (\d+) failed", out)
        if rc == 0 and m and "VERIFICATION SUCCESSFUL" in out:
            return True, f"{m.group(1)} properties", secs
        return False, f"cbmc exit {rc}\n{tail(chr(10).join(failed) or out)}", secs
    hits = [ln for ln in failed if re.search(expect, ln)]
    if rc == 10 and hits:
        return True, f"caught: {hits[0]}", secs
    return False, f"not caught as expected (exit {rc})\n{tail(chr(10).join(failed) or out)}", secs


def check_anchors(stdx):
    bad, count, seen = [], 0, set()
    for a in json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))["anchors"]:
        seen.add(a["harness"])
        path = stdx / a["file"]
        if a["repo"] != "stdx" or not path.is_file():
            bad.append(f"missing file {a['repo']}/{a['file']}")
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        count += len(a["symbols"])
        bad += [f"{path}: symbol not found: {s}" for s in a["symbols"] if not re.search(rf"\b{re.escape(s)}\b", text)]
    bad += [f"runner and anchors.json disagree on {h}" for h in {s.harness for s in SPECS} ^ seen]
    return count, bad


def main():
    ap = argparse.ArgumentParser(description="Run the stdx TLS native CBMC and sanitizer harnesses.")
    ap.add_argument("--stdx", type=Path, default=Path("/tmp/wt_stdx_enc_log"), help="cangjie-stdx checkout")
    ap.add_argument("--cbmc", default=shutil.which("cbmc") or CBMC_FALLBACK, help="cbmc binary (default: $PATH, then %(default)s)")
    ap.add_argument("--require-cbmc", action="store_true", help="accepted for parity with the other suites; cbmc is always required")
    ap.add_argument("--only", choices=[s.name for s in SPECS], help="run a single harness")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="parallel processes")
    args = ap.parse_args()
    start = time.monotonic()

    stdx = args.stdx.resolve()
    ccs = [cc for cc in ("gcc", "clang") if shutil.which(cc)]
    binary = shutil.which(args.cbmc)
    if not ccs or not binary:
        print(f"ERROR: {'cbmc not found: ' + args.cbmc if ccs else 'neither gcc nor clang found'}", file=sys.stderr)
        return 2
    count, bad = check_anchors(stdx)
    if bad:
        print("ERROR: source anchors do not match:\n  " + "\n  ".join(bad), file=sys.stderr)
        return 2
    print(f"anchors: {count} symbols ok; cc={'+'.join(ccs)}; cbmc={binary}")

    failures, slowest, finds = 0, 0.0, []
    with tempfile.TemporaryDirectory(prefix="stdx_tls_impl_") as t, ThreadPoolExecutor(max(1, args.jobs)) as pool:
        tmp, checks = Path(t), []
        for spec in (s for s in SPECS if args.only in (None, s.name)):
            flags = flags_for(spec, stdx)
            neg = [*flags, "-DNEGATIVE_CONTROL"]

            def add(kind, fn, *a, spec=spec):
                checks.append((spec.name, kind, pool.submit(fn, *a)))

            if "gcc" in ccs:
                add("stub conformance", conformance, spec, stdx)
            for cc in ccs:
                add(f"{cc} asan+ubsan", native, cc, spec, flags, tmp, "pos")
                add(f"{cc} negative", native, cc, spec, neg, tmp, "neg", RELEASED)
            for job in spec.jobs:
                add(f"cbmc case {job[0]}/{job[1]}", cbmc, binary, spec, flags, job)
                add(f"cbmc reach {job[0]}/{job[1]}", cbmc, binary, spec, [*flags, "-DREACHABILITY"], job, "end of scenario")
            add("cbmc negative", cbmc, binary, spec, neg, spec.neg_job, RELEASED)
            for f in spec.finds:
                fl = [*flags, f"-D{f.define}"]
                finds.append((spec, f, pool.submit(native, ccs[0], spec, fl, tmp, f.define, f.expect),
                              pool.submit(cbmc, binary, spec, fl, f.job, f.expect)))
        for name, kind, future in checks:
            ok, msg, secs = future.result()
            failures += not ok
            if kind.startswith("cbmc"):
                slowest = max(slowest, secs)
            print(f"[{'PASS' if ok else 'FAIL'}] {name:<15} {kind:<17} {secs:6.2f}s  {msg}")
        for spec, f, *futures in finds:
            state = ", ".join(f"{k} {'reproduced' if r.result()[0] else 'NOT reproduced'}" for k, r in zip(("asan", "cbmc"), futures))
            print(f"[FIND] {spec.name:<15} {f.define}: {state}\n         {f.text}")
            for r in futures:
                if not r.result()[0]:
                    print("         " + r.result()[1])
    total = time.monotonic() - start
    if total > TOTAL_BUDGET_S:
        failures += 1
        print(f"[FAIL] total run time over the {TOTAL_BUDGET_S}s budget")
    print(f"RESULT: {f'FAIL, {failures} check(s) failed' if failures else 'PASS'} in {total:.1f}s, slowest proof {slowest:.1f}s")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
