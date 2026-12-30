#!/usr/bin/env python3
"""Direct-source CBMC + ASan/UBSan suite for the fs, tar and x509 native FFI wrappers.

Gating checks per harness: sanitizer run, sanitizer negative control(s), and, when cbmc is
available, one bounded proof per scenario plus the CBMC negative control(s). Negative
controls must fail for the intended reason. FIND_* builds lift the fence around a known
production bug; they are reported but never gate, so an upstream fix does not break CI.
"""
from __future__ import annotations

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

SUITE = Path(__file__).resolve().parent
COMMON = SUITE.parent / "harnesses"
CBMC_TIMEOUT = 120
CBMC_FLAGS = ["--object-bits", "10", "--bounds-check", "--pointer-check", "--signed-overflow-check",
              "--unsigned-overflow-check", "--unwinding-assertions"]
# The harnesses run with random paths: refuse to execute one that could reach the real OS.
FORBIDDEN = set("""stat lstat fstat fstatat open open64 openat openat64 creat read write unlink unlinkat
rename renameat remove rmdir mkdir mkdirat chmod fchmod chown lchown fchown link symlink readlink realpath
truncate ftruncate ftruncate64 utime utimes utimensat mkstemp mkstemp64 mkdtemp opendir fdopendir readdir
readdir64 closedir getpwuid getpwnam getgrgid getgrnam system execve fork""".split())


@dataclass(frozen=True)
class Harness:
    name: str
    source: str
    repo: str  # "stdlib" or "stdx"
    target: str
    macro: str
    proofs: tuple  # (case, unwind, shape); case None = whole harness
    negatives: tuple  # (define, sanitizer regex, CBMC proof, CBMC failed-property regex)
    finds: tuple = ()  # (define, sanitizer regex, description)
    includes: tuple = ()


HARNESSES = (
    Harness(
        "fs_unix", "harness_fs_unix.c", "stdlib", "stdlib/libs/std/fs/native/file_system_unix.c", "FS_SRC",
        tuple((0, 7, s) for s in range(5)) + ((1, 20, 0), (2, 14, 0), (3, 14, 0), (4, 20, 0), (5, 6, 0),
         (5, 6, 1), (6, 7, 0), (7, 20, 0), (8, 20, 0), (9, 20, 0), (10, 7, 0), (11, 20, 0), (12, 20, 0)),
        (("NEGATIVE_CONTROL", r"AddressSanitizer: heap-buffer-overflow", (2, 14, 0),
          r"(ReadLink|s_readlink)\.pointer_dereference.*FAILURE"),),
        (("FIND_ERRMSG_LEAK", r"heap balance", "GetErrnoResult leaks errMsg when malloc(FsError) fails"),
         ("FIND_SELF_COPY", r"never truncates its own source",
          "CopyFileWithSourceMode truncates the source when dst is the same inode"),
         ("FIND_DIRSIZE_OVERFLOW", r"signed integer overflow", "GetDirectorySize: signed overflow of totalSize")),
    ),
    Harness(
        "tar_unix", "harness_tar_unix.c", "stdx", "src/stdx/compress/tar/native/tar_native_unix.c", "TAR_SRC",
        ((None, 10, 0),),
        (("NEGATIVE_CONTROL", r"AddressSanitizer: (dynamic-)?stack-buffer-overflow", (None, 10, 0),
          r"strlen\.pointer_dereference.*FAILURE"),),
        (("FIND_ID_SENTINEL", r"GetUid is not an error value|leave the uid unchanged",
          "uid/gid >= 2^31 collide with the in-band -1 error / lchown no-op value"),),
    ),
    Harness(
        "x509_der", "harness_x509_der.c", "stdx", "src/stdx/crypto/x509/native/der_cert.c", "X509_SRC",
        tuple((c, 5 if s == 2 else 4, s) for c in (0, 1) for s in range(5)) + ((2, 17, 0), (3, 17, 0), (4, 17, 0), (5, 7, 0),
         (6, 17, 0), (7, 17, 0)),
        (("NEGATIVE_CONTROL", r"OpenSSL object balance", (4, 17, 0), r"OpenSSL object balance.*FAILURE"),
         ("NEGATIVE_CONTROL_DOUBLE_FREE", r"heap-use-after-free|release of a live reference", (5, 7, 0),
          r"(release of a live reference|deallocated dynamic object).*FAILURE")),
        (("FIND_SERIAL_LEAK", r"OpenSSL object balance", "DYN_CJCreateCert leaks serial when BN_to_ASN1_INTEGER fails"),
         ("FIND_UNKNOWN_EKU", r"reported as AnyKey", "StoreExtKeyUsageResult reports an unknown EKU OID as AnyKey")),
        ("stubs",),
    ),
)


def run(cmd: list[str], timeout: int) -> tuple[int, str]:
    env = dict(os.environ)
    env["UBSAN_OPTIONS"] = "halt_on_error=1:print_stacktrace=1"
    env["ASAN_OPTIONS"] = "abort_on_error=0:halt_on_error=1:detect_leaks=0"  # leaks are counted explicitly
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                             timeout=timeout, env=env, cwd=SUITE)
        return res.returncode, res.stdout
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"


class Suite:
    def __init__(self, args: argparse.Namespace, cc: str, cbmc: str | None, tmp: Path):
        self.roots = {"stdx": args.stdx.resolve(), "stdlib": args.stdlib.resolve()}
        self.cc, self.cbmc, self.tmp = cc, cbmc, tmp
        self.total = self.failed = 0

    def flags(self, h: Harness, define: str | None) -> list[str]:
        src = self.roots[h.repo] / h.target
        out = [f"-I{SUITE / i}" for i in h.includes]
        out += [f"-I{src.parent}", f"-I{SUITE}", f"-I{COMMON}", f'-D{h.macro}="{src}"']
        return out + ([f"-D{define}"] if define else [])

    def report(self, label: str, ok: bool, detail: str) -> None:
        self.total += 1
        self.failed += not ok
        print(f"  [{label}] {'PASS' if ok else 'FAIL'} - {detail}")

    def sanitizer(self, h: Harness, define: str | None) -> tuple[int, str]:
        base = self.tmp / f"{h.name}_{define or 'fixed'}"
        san = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
        rc, out = run([self.cc, "-std=gnu11", "-O1", "-g", "-fno-omit-frame-pointer", "-U_FORTIFY_SOURCE", *san,
                       "-Wall", "-Wextra", "-Wno-unused-function", "-Wno-unused-parameter",
                       *self.flags(h, define), "-c", h.source, "-o", f"{base}.o"], 120)
        if rc != 0:
            return -1, "COMPILE FAILED\n" + out
        rc, out = run(["nm", "-u", f"{base}.o"], 30)
        leaked = FORBIDDEN & {line.split()[-1].split("@")[0] for line in out.splitlines() if line.split()}
        if rc != 0 or leaked:
            return -1, f"REFUSING TO RUN: un-interposed OS calls {sorted(leaked)}"
        rc, out = run([self.cc, *san, f"{base}.o", "-o", str(base)], 120)
        if rc != 0:
            return -1, "LINK FAILED\n" + out
        return run([str(base)], 120)

    def prove(self, h: Harness, proof: tuple, define: str | None) -> tuple[int, str, float]:
        case, unwind, shape = proof
        sel = [] if case is None else [f"-DCBMC_CASE={case}", f"-DCBMC_SHAPE={shape}"]
        start = time.monotonic()
        rc, out = run([self.cbmc, *CBMC_FLAGS, "--unwind", str(unwind), *self.flags(h, define), *sel, h.source],
                      CBMC_TIMEOUT)
        return rc, out, time.monotonic() - start

    def check(self, h: Harness) -> None:
        print(f"=== [{h.name}] {h.source} -> {h.target} ===")
        rc, out = self.sanitizer(h, None)
        self.report("ASan+UBSan", rc == 0, out.strip()[-2000:])
        for define, regex, _, _ in h.negatives:
            rc, out = self.sanitizer(h, define)
            hit = re.search(regex, out)
            self.report(f"ASan+UBSan {define}", rc > 0 and hit is not None or rc < -1 and hit is not None,
                        f"caught: {hit.group(0)}" if hit else f"rc={rc}, expected /{regex}/\n{out[-1500:]}")
        if self.cbmc:
            with ThreadPoolExecutor(max(1, min(8, os.cpu_count() or 1))) as pool:
                results = list(pool.map(lambda p: self.prove(h, p, None), h.proofs))
            bad = []
            for proof, (rc, out, _) in zip(h.proofs, results):
                if rc != 0 or "VERIFICATION SUCCESSFUL" not in out or "no body for" in out:
                    lines = [ln for ln in out.splitlines() if re.search(r": FAILURE$|no body for|error|timed out", ln)]
                    bad.append(f"case/unwind/shape={proof} rc={rc}: " + "; ".join(lines[:4]))
            slowest = max(r[2] for r in results)
            self.report("CBMC", not bad, "\n    ".join(bad) if bad else
                        f"{len(h.proofs)} proof(s) SUCCESSFUL, slowest {slowest:.1f}s")
            for define, _, proof, regex in h.negatives:
                rc, out, _ = self.prove(h, proof, define)
                hit = re.search(regex, out)
                self.report(f"CBMC {define}", rc == 10 and hit is not None,
                            f"caught: {hit.group(0)}" if hit else f"rc={rc}, expected /{regex}/")
        for define, regex, text in h.finds:
            rc, out = self.sanitizer(h, define)
            state = "reproduced" if rc not in (0, -1) and re.search(regex, out) else \
                "NOT reproduced (fixed upstream? then drop the fence)"
            print(f"  [FIND {define}] {state} (non-gating): {text}")
        print()

    def check_anchors(self) -> None:
        data = json.loads((SUITE / "anchors.json").read_text(encoding="utf-8"))
        repo = {"cangjie-runtime": self.roots["stdlib"], "cangjie-stdx": self.roots["stdx"]}
        missing = []
        for a in data["anchors"]:
            text = (repo[a["repo"]] / a["file"]).read_text(encoding="utf-8")
            missing += [f"{a['file']}:{s}" for s in a["symbols"] if not re.search(rf"\b{re.escape(s)}\b", text)]
        self.report("anchors", not missing, f"missing {missing}" if missing else "every symbol exists in its file")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stdx", type=Path, default=Path("/tmp/wt_stdx_enc_log"))
    ap.add_argument("--stdlib", type=Path, default=Path("/root/cj_build/wt_009_stdlib"))
    ap.add_argument("--require-cbmc", action="store_true", help="fail when cbmc is unavailable")
    ap.add_argument("--cc", default=None, help="C compiler (default: gcc, then clang)")
    ap.add_argument("--cbmc", default=os.environ.get("CBMC", "cbmc"), help="cbmc binary (or $CBMC)")
    ap.add_argument("--only", choices=[h.name for h in HARNESSES])
    args = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)

    cc = shutil.which(args.cc) if args.cc else shutil.which("gcc") or shutil.which("clang")
    if not cc:
        print("ERROR: C compiler not found", file=sys.stderr)
        return 2
    cbmc = shutil.which(args.cbmc)
    if args.require_cbmc and not cbmc:
        print("ERROR: --require-cbmc given but cbmc is not available", file=sys.stderr)
        return 2
    for h in HARNESSES:
        src = (args.stdx if h.repo == "stdx" else args.stdlib) / h.target
        if not src.is_file():
            print(f"ERROR: production source not found: {src}", file=sys.stderr)
            return 2
    print(f"cbmc/stdlib_io_fs  cc={cc}  cbmc={cbmc or 'not found (sanitizers only)'}\n")
    with tempfile.TemporaryDirectory(prefix="cjcj_io_fs_") as tmp:
        suite = Suite(args, cc, cbmc, Path(tmp))
        suite.check_anchors()
        for h in HARNESSES:
            if args.only in (None, h.name):
                suite.check(h)
    print(f"SUMMARY: {suite.total - suite.failed}/{suite.total} gating checks PASSED")
    return 1 if suite.failed else 0


if __name__ == "__main__":
    sys.exit(main())
