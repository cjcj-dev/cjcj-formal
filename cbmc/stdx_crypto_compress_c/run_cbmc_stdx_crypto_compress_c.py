#!/usr/bin/env python3
"""Direct-source CBMC and ASan+UBSan runner for stdx native code: zlib, tar metadata and X.509.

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
CBMC_PREFERRED = "/tmp/cjcj_ext_tools/cbmc/usr/bin/cbmc"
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
    sources: tuple  # relative to the checkout, included as TK_SRC, TK_SRC2
    jobs: tuple  # CBMC jobs: (TK_CASE, TK_LEN, unwind)
    neg_job: tuple
    neg_expect: str
    stubs: str | None  # include directory of the stub headers
    real: str | None   # directory of the real headers in the checkout, "" for installed ones, None if there are no stubs
    finds: tuple = ()
    cbmc_args: tuple = ()

    @property
    def harness(self):
        return f"harness_{self.name}.c"


SPECS = (
    Spec("zlib", ("src/stdx/compress/zlib/native/zlib.c",), stubs="stubs/zlib", real="",
         jobs=((0, 0, 18), (0, 1, 18), (0, 4, 18), (0, 8, 18), (1, 0, 18), (1, 1, 18), (1, 4, 18), (1, 8, 18), (2, 0, 18)),
         neg_job=(0, 1, 18), neg_expect=RELEASED,
         finds=(
             Find("FIND_STALE_BUFFERS", (0, 4, 18), "heap-use-after-free|callee may (read|write) the range",
                  "latent, only the Step functions are called from Cangjie: EncodeStep (zlib.c:66-69) and DecodeStep (zlib.c:100-103) leave next_in and next_out "
                  "pointing at arrays that deflate.cj and inflate.cj release right after, so CJ_ZlibStreamEncode or CJ_ZlibStreamDecode (zlib.c:57, :91) would use them"),
             Find("FIND_OUTPARAM_NULL", (2, 0, 18), "null pointer|pointer NULL in",
                  "latent, the Cangjie callers always pass both: the Step functions write outAvailIn and outAvailOut unchecked (zlib.c:71-72, :105-106)"),
             Find("FIND_SETTERS_NULL", (2, 0, 18), "null pointer|pointer NULL in",
                  "latent, declared but never called from Cangjie: CJ_SetInput and CJ_SetOutput lack the NULL stream check that the Step functions have (zlib.c:33, :39)"),
         )),
    Spec("tar", ("src/stdx/compress/tar/native/tar_native_unix.c",), stubs=None, real=None,
         jobs=((0, 0, 12), (1, 0, 12), (2, 0, 12), (3, 0, 12)),
         neg_job=(1, 0, 12), neg_expect="an owner change touches only the requested id",
         finds=(
             Find("FIND_CHMOD_FOLLOWS_LINK", (2, 0, 12), "the mode lands on the archive entry itself",
                  "chmod, stat and utime follow symbolic links (tar_native_unix.c:246, :319-326, :331-338) while the owner setters use lstat and lchown. tar.cj:166 skips "
                  "Symlink entries only, so a HardLink entry to a symbolic link seems to get here: link(2) gives a second link whose relative target can leave the "
                  "extraction root, and CJ_TAR_SetMode then changes the outside file (checked with the real function and kernel, not through tar.cj)"),
             Find("FIND_TIME_TRUNCATED", (2, 0, 12), "the other timestamp keeps its nanoseconds",
                  "utime has whole seconds, so setting one timestamp drops the nanoseconds of the one it means to keep (tar_native_unix.c:323-326, :335-338)"),
             Find("FIND_TIME_NULL_PATH", (3, 0, 12), "the kernel gets the caller's path",
                  "latent, the Cangjie callers pass a CString: SetModificationTime and SetAccessTime lack the NULL path check of their siblings (tar_native_unix.c:319, :331)"),
             Find("FIND_STATIC_NAME", (0, 0, 12), "a returned name survives the next lookup",
                  "getpwuid and getgrgid return static storage that is handed to the caller, so the next lookup of the same kind overwrites it (tar_native_unix.c:198-202, :213-217). native.cj:53 copies it at once, but "
                  "two threads that build tar entries race on it"),
             Find("FIND_DEVICE_SIGN", (0, 0, 12), "a device number is not negative",
                  "latent, Linux has 12-bit majors and 20-bit minors: the device numbers lack the INT32_MAX check that uid and gid have (tar_native_unix.c:228, :239)"),
         )),
    Spec("der_cert", ("src/stdx/crypto/x509/native/der_cert.c",), stubs="stubs/ossl", real="src/stdx/dynamicLoader",
         jobs=((0, 0, 20), *((c, m, 20) for c in (1, 2) for m in (0, 2, 5, 7, 15, 23)), *((3, m, 20) for m in (0, 2, 5, 7)), *((4, n, 20) for n in range(4)),
               *((5, n, 20) for n in (0, 1, 4, 5, 10, 15)), (6, 0, 20), (7, 0, 20)),
         neg_job=(4, 2, 20), neg_expect=RELEASED,
         finds=(
             Find("FIND_SAN_OOM_SILENT", (1, 7, 20), "a failed allocation is not reported as fewer names",
                  "needs memory exhaustion: a failed malloc returns the same empty result as a certificate without names (der_cert.c:237-240, :269-272), and one failed "
                  "copy becomes an empty name (der_cert.c:250-253, :282-285); the functions return void, so Cangjie cannot tell"),
             Find("FIND_EKU_UNKNOWN_DROPPED", (3, 0, 20), "a purpose list with only unknown OIDs differs from no list",
                  "a certificate restricted to purposes that Cangjie does not know reads as having no extended key usage, which means unrestricted (der_cert.c:435-441)"),
             Find("FIND_EKU_RESULT_NULL", (3, 7, 20), "null pointer|pointer NULL in",
                  "latent: DYN_CJGetX509ExtKeyUsage writes result without the NULL check of the SAN getters (der_cert.c:460, compare :309)"),
             Find("FIND_CONTENT_ADVANCED", (5, 0, 20), "the caller's certificate pointers are left alone",
                  "latent, certificate.cj builds the array for one call: d2i_X509 moves the caller's content pointers past the data and size stays "
                  "(der_cert.c:496, :509, :523), so verifying the same array again would read past the buffers"),
             Find("FIND_EXT_STRING_NULL", (0, 0, 20), "null pointer|pointer NULL in|SEGV|strlen",
                  "latent unless LibC.mallocCString can return NULL, which certificate.cj:61-64 does not check: AddExt passes the string to strlen (der_cert.c:61)"),
         )),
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


def flags_for(spec, stdx, headers=None):
    out = [f"-I{COMMON}", *([f"-I{headers}"] if headers else []), f"-I{HERE}"]
    return out + [f'-DTK_SRC{i or ""}="{stdx / src}"' for i, src in zip((0, 2), spec.sources)]


def conformance(spec, stdx):
    """The stub declarations must agree with the production loader header and the installed library."""
    if spec.real is None:
        return True, "no stub headers, the harness uses the system ones", 0.0
    header = Path("/usr/include/openssl/core_names.h" if spec.real else "/usr/include/zlib.h")
    if not header.is_file():
        return True, f"SKIPPED, {header} not installed", 0.0
    rc, out, secs = run(["gcc", "-std=gnu11", "-fsyntax-only", "-Wno-deprecated-declarations",
                         *flags_for(spec, stdx, stdx / spec.real if spec.real else None), str(HERE / spec.harness)], 30)
    return rc == 0, "harness compiles against the real headers" if rc == 0 else "\n" + tail(out), secs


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
    ap = argparse.ArgumentParser(description="Run the stdx zlib, tar and X.509 native CBMC and sanitizer harnesses.")
    ap.add_argument("--stdx", type=Path, default=Path("/tmp/wt_stdx_enc_log"), help="cangjie-stdx checkout")
    ap.add_argument("--cbmc", default=os.environ.get("CBMC") or shutil.which(CBMC_PREFERRED) or "cbmc", help=f"cbmc binary ($CBMC, {CBMC_PREFERRED}, then $PATH)")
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
    with tempfile.TemporaryDirectory(prefix="stdx_crypto_compress_") as t, ThreadPoolExecutor(max(1, args.jobs)) as pool:
        tmp, checks = Path(t), []
        for spec in (s for s in SPECS if args.only in (None, s.name)):
            flags = flags_for(spec, stdx, HERE / spec.stubs if spec.stubs else None)
            neg = [*flags, "-DNEGATIVE_CONTROL"]

            def add(kind, fn, *a, spec=spec):
                checks.append((spec.name, kind, pool.submit(fn, *a)))

            if "gcc" in ccs:
                add("stub conformance", conformance, spec, stdx)
            for cc in ccs:
                add(f"{cc} asan+ubsan", native, cc, spec, flags, tmp, "pos")
                add(f"{cc} negative", native, cc, spec, neg, tmp, "neg", spec.neg_expect)
            for job in spec.jobs:
                add(f"cbmc case {job[0]}/{job[1]}", cbmc, binary, spec, flags, job)
                add(f"cbmc reach {job[0]}/{job[1]}", cbmc, binary, spec, [*flags, "-DREACHABILITY"], job, "end of scenario")
            add("cbmc negative", cbmc, binary, spec, neg, spec.neg_job, spec.neg_expect)
            for f in spec.finds:
                fl = [*flags, f"-D{f.define}"]
                finds.append((spec, f, pool.submit(native, ccs[0], spec, fl, tmp, f.define, f.expect),
                              pool.submit(cbmc, binary, spec, fl, f.job, f.expect)))
        for name, kind, future in checks:
            ok, msg, secs = future.result()
            failures += not ok
            if kind.startswith("cbmc"):
                slowest = max(slowest, secs)
            print(f"[{'PASS' if ok else 'FAIL'}] {name:<9} {kind:<17} {secs:6.2f}s  {msg}")
        for spec, f, *futures in finds:
            state = ", ".join(f"{k} {'reproduced' if r.result()[0] else 'NOT reproduced'}" for k, r in zip(("asan", "cbmc"), futures))
            print(f"[FIND] {spec.name:<9} {f.define}: {state}\n         {f.text}")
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
