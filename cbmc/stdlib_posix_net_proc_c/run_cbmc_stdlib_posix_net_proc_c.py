#!/usr/bin/env python3
"""Direct-source CBMC + ASan/UBSan suite for std.process and std.net native C.

Gating checks per harness: sanitizer run with every available compiler, sanitizer negative control(s), and, when cbmc
is available, one bounded proof per scenario (each limited to CBMC_TIMEOUT) plus the CBMC negative control(s).
Negative controls must fail for the intended reason. FIND_* builds lift the fence around a known production bug; they
are reported but never gate, so an upstream fix does not break CI.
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
CBMC_FALLBACK = "/tmp/cjcj_ext_tools/cbmc/usr/bin/cbmc"
CBMC_TIMEOUT = 120
# Allocation failure is injected explicitly by the harness heap, so CBMC's own malloc never fails.
CBMC_FLAGS = ["--no-malloc-may-fail", "--object-bits", "10", "--bounds-check", "--pointer-check", "--signed-overflow-check",
              "--unsigned-overflow-check", "--unwinding-assertions"]
# The harnesses drive spawn/kill/close paths: refuse to execute a binary that could reach the real OS.
FORBIDDEN = set("""fork vfork execve execvp execvpe posix_spawn _exit kill killpg waitpid pipe pipe2 dup dup2 dup3 fcntl
fcntl64 close close_range read write syscall sigprocmask pthread_sigmask chdir opendir readdir readdir64 closedir
getrlimit getrlimit64 setrlimit fopen fopen64 fclose fgetc getc fgets readlink getpwuid sendmsg sendto send
strerror strerror_r __xpg_strerror_r strdup environ system popen""".split())
PROCESS = "stdlib/libs/std/process/native/"


@dataclass(frozen=True)
class Harness:
    name: str
    source: str
    target: str
    macro: str
    proofs: tuple     # (case, unwind, shape)
    negatives: tuple  # (define, sanitizer regex, CBMC proof, CBMC failed-property regex)
    finds: tuple = ()  # (define, sanitizer regex, location, description)


def argument_shapes() -> list[int]:
    """Every NUL layout of blocks up to 4 bytes, each with no, first, second and third allocation failing."""
    return [n | nuls << 3 | fail << 8 for n in range(1, 5) for nuls in range(1 << n) for fail in range(4)
            if nuls >> (n - 1) & 1 or fail == 0]


def environment_shapes() -> list[int]:
    layouts = [(0, 0), (2, 0b10), (3, 0b100), (4, 0b1000), (4, 0b1010)]  # NUL-terminated, no empty entry
    return [n | nuls << 3 | fail << 8 for n, nuls in layouts for fail in range(8)]


def spawn_shape(modes: tuple, closed: int = 0, fault: int = 0, k: int = 1) -> int:
    return modes[0] | modes[1] << 2 | modes[2] << 4 | closed << 6 | fault << 9 | k << 12


def with_flags(shapes: list[int]) -> list[int]:
    """Rotate the four environment flags (EINTR, no pipe2, runtime hooks, explicit environment) over the shapes."""
    return [s | (i * 7 + 8) % 16 << 16 for i, s in enumerate(shapes)]


PIPE, INHERIT, FILE, OTHER = range(4)
ALL_PIPE, ALL_INHERIT, MIXED = (PIPE,) * 3, (INHERIT,) * 3, (PIPE, FILE, OTHER)
PARENT = [spawn_shape(m, c) for m in (ALL_PIPE, ALL_INHERIT, MIXED) for c in (0, 7)]
PARENT += [spawn_shape(ALL_PIPE, 0, 1, k) for k in range(1, 9)]                 # k-th allocation fails
PARENT += [spawn_shape(m, 0, 2, k) for m in (ALL_PIPE, MIXED) for k in (1, 2, 3, 4)]  # k-th pipe fails
PARENT += [spawn_shape(ALL_PIPE, 0, 4, k) for k in (1, 2, 3, 4)]                # k-th close fails
PARENT += [spawn_shape(m, 0, f) for m in (ALL_PIPE, MIXED) for f in (3, 5, 6, 7)]  # fcntl, fork, child, NULL arg
CHILD = [spawn_shape(m, c, 0, k) for m in (ALL_PIPE, MIXED, (FILE, OTHER, INHERIT), (INHERIT, PIPE, OTHER))
         for c in (0, 1, 5, 7) for k in (0, 1, 2, 4)]
CHILD += [spawn_shape(m, c, f, k) for m, c in ((ALL_PIPE, 0), (ALL_PIPE, 7), (MIXED, 6)) for f in (1, 2, 3, 4, 5)
          for k in (1, 2, 3)]

HARNESSES = (
    Harness(
        "process_ffi_unix", "harness_process_ffi_unix.c", PROCESS + "process_ffi_unix.c", "FFI_SRC",
        tuple((0, 16, s) for s in with_flags(PARENT)) + tuple((1, 16, s) for s in with_flags(CHILD)) + ((2, 16, 0), (2, 16, 1), (2, 16, 3))
        + tuple((3, 16, fail | flags << 16) for flags in range(16) for fail in range(5)),
        (("NEGATIVE_CONTROL", r"AddressSanitizer: heap-buffer-overflow", (3, 16, 15 << 16),
          r"(CopyTwoDimensionalArray|FreeTwoDimensionalArray)\.pointer_dereference.*FAILURE"),
         ("NEGATIVE_CONTROL_FD", r"descriptor balance in the parent|no inherited descriptor leaks", (0, 16, spawn_shape(ALL_PIPE, 0, 4, 1)),
          r"descriptor balance in the parent: FAILURE")),
        (("FIND_ENV_STRDUP_LEAK", r"environment copy is released completely", PROCESS + "process_ffi_unix.c:1091",
          "unchecked strdup leaves a NULL hole: the environment is silently truncated and later entries leak"),
         ("FIND_ERRNO_CLOBBER", r"errCode is the errno of the step that failed", "@ERRNO@",
          "errCode = errno is read after GetErrMessage: a failing strdup reports ENOMEM instead of the real cause"),
         ("FIND_KEEPFD_LISTED", r"error pipe is alive at exec", PROCESS + "process_ffi_unix.c:713",
          "without close_range the list sweep never skips keepFd: with closed stdio the relocated exec error pipe is "
          "closed, so a failed exec looks like a successful start"),
         ("FIND_WRITE_EINTR", r"a retryable interruption is not a write failure", PROCESS + "process_ffi_unix.c:176",
          "CJ_OS_FileWrite treats EINTR as a write failure although part of the data may already be written")),
    ),
    Harness(
        "process_impl_linux", "harness_process_impl_linux.c", PROCESS + "process_impl_linux.c", "IMPL_SRC",
        tuple((0, 8, n) for n in range(5)) + tuple((1, 8, s) for s in argument_shapes())
        + tuple((2, 8, n) for n in range(3)) + tuple((3, 8, s) for s in environment_shapes())
        + tuple((4, 8, n) for n in range(5)),
        (("NEGATIVE_CONTROL", r"AddressSanitizer: heap-buffer-overflow", (1, 8, 4 | 0b1010 << 3),
          r"(GetArguments|FreeTwoDimensionalArray|CJStdCopy|memcpy)\.\S+\] .*FAILURE"),),
        (("FIND_ENV_OOM_TRUNC", r"out of memory must not yield a truncated environment",
          PROCESS + "process_impl_linux.c:130",
          "ReadUntil's allocation failure is taken for end of file: a truncated environment is returned as complete"),
         ("FIND_EMPTY_ENTRY", r"no string is lost", PROCESS + "process_impl_linux.c:97",
          "an empty environment entry ends the listing: every later variable is dropped"),
         ("FIND_EMPTY_ARGV0", r"a readable command line is reported", PROCESS + "process_impl_linux.c:97",
          "an empty argv[0] makes the whole command line unavailable")),
    ),
    Harness(
        "net_utils", "harness_net_utils.c", "stdlib/libs/std/net/native/utils.c", "UTILS_SRC",
        tuple((c, 262, s) for c in (0, 1) for s in range(8)) + ((2, 6, 0), (2, 6, 1), (3, 6, 0)),
        (("NEGATIVE_CONTROL", r"AddressSanitizer: heap-buffer-overflow", (0, 262, 5),
          r"CJ_SOCKET_GetErrMessage\.pointer_dereference.*FAILURE"),),
    ),
)


def run(cmd: list[str], timeout: int) -> tuple[int, str, float]:
    env = dict(os.environ)
    env["UBSAN_OPTIONS"] = "halt_on_error=1:print_stacktrace=1"
    env["ASAN_OPTIONS"] = "abort_on_error=0:halt_on_error=1:detect_leaks=0"  # leaks are counted explicitly
    start = time.monotonic()
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                             timeout=timeout, env=env, cwd=SUITE)
        return res.returncode, res.stdout, time.monotonic() - start
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s", time.monotonic() - start


class Suite:
    def __init__(self, stdlib: Path, ccs: list[str], cbmc: str | None, tmp: Path, pool: ThreadPoolExecutor):
        self.stdlib, self.ccs, self.cbmc, self.tmp, self.pool = stdlib, ccs, cbmc, tmp, pool
        self.total = self.failed = 0

    def flags(self, h: Harness, define: str | None) -> list[str]:
        src = self.stdlib / h.target
        return [f"-I{src.parent}", f"-I{SUITE}", f"-I{COMMON}", f'-D{h.macro}="{src}"'] + \
            ([f"-D{define}"] if define else [])

    def report(self, label: str, ok: bool, detail: str) -> None:
        self.total += 1
        self.failed += not ok
        print(f"  [{label}] {'PASS' if ok else 'FAIL'} - {detail}")

    def sanitizer(self, h: Harness, cc: str, define: str | None) -> tuple[int, str]:
        base = self.tmp / f"{h.name}__{Path(cc).name}__{define or 'fixed'}"
        san = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
        rc, out, _ = run([cc, "-std=gnu11", "-O1", "-g", "-fno-omit-frame-pointer", "-U_FORTIFY_SOURCE", *san, "-Wall",
                          "-Wextra", "-Wno-unused-function", "-Wno-unused-parameter", *self.flags(h, define), "-c",
                          h.source, "-o", f"{base}.o"], 60)
        if rc != 0:
            return -1, "COMPILE FAILED\n" + out
        rc, out, _ = run(["nm", "-u", f"{base}.o"], 30)
        leaked = FORBIDDEN & {ln.split()[-1].split("@")[0] for ln in out.splitlines() if ln.split()}
        if rc != 0 or leaked:
            return -1, f"REFUSING TO RUN: un-interposed OS calls {sorted(leaked)}"
        rc, out, _ = run([cc, *san, f"{base}.o", "-o", str(base)], 60)
        if rc != 0:
            return -1, "LINK FAILED\n" + out
        return run([str(base)], 60)[:2]

    def prove(self, h: Harness, proof: tuple, define: str | None) -> tuple[int, str, float]:
        case, unwind, shape = proof
        return run([self.cbmc, *CBMC_FLAGS, "--unwind", str(unwind), *self.flags(h, define), f"-DCBMC_CASE={case}",
                    f"-DCBMC_SHAPE={shape}", h.source], CBMC_TIMEOUT)

    def submit(self, h: Harness) -> dict:
        jobs = {("san", cc, d): self.pool.submit(self.sanitizer, h, cc, d)
                for cc in self.ccs for d in (None, *(n[0] for n in h.negatives))}
        jobs |= {("find", f[0]): self.pool.submit(self.sanitizer, h, self.ccs[0], f[0]) for f in h.finds}
        if self.cbmc:
            jobs |= {("neg", n[0]): self.pool.submit(self.prove, h, n[2], n[0]) for n in h.negatives}
            jobs |= {("proof", p): self.pool.submit(self.prove, h, p, None) for p in h.proofs}
        return jobs

    def errno_sites(self) -> str:
        path = PROCESS + "process_ffi_unix.c"
        text = (self.stdlib / path).read_text(encoding="utf-8").splitlines()
        return path + ":" + ",".join(str(i + 1) for i, ln in enumerate(text)
                                     if "GetErrMessage(errno)" in ln and "errCode = errno" in "".join(text[i:i + 2]))

    def check(self, h: Harness, jobs: dict) -> None:
        print(f"=== [{h.name}] {h.source} -> {h.target} ===")
        for cc in self.ccs:
            tool = f"{Path(cc).name} ASan+UBSan"
            rc, out = jobs["san", cc, None].result()
            self.report(tool, rc == 0, out.strip()[-1500:])
            for define, regex, _, _ in h.negatives:
                rc, out = jobs["san", cc, define].result()
                hit = re.search(regex, out)
                self.report(f"{tool} {define}", rc not in (0, -1, 124) and hit is not None,
                            f"caught: {hit.group(0)}" if hit else f"rc={rc}, expected /{regex}/\n{out[-1500:]}")
        if self.cbmc:
            bad, slowest = [], 0.0
            for proof in h.proofs:
                rc, out, secs = jobs["proof", proof].result()
                slowest = max(slowest, secs)
                if rc != 0 or "VERIFICATION SUCCESSFUL" not in out or "no body for" in out:
                    lines = [ln for ln in out.splitlines()
                             if re.search(r": FAILURE$|no body for|rror:|timed out", ln)]
                    bad.append(f"case/unwind/shape={proof} rc={rc}: " + "; ".join(lines[:4]))
            self.report("CBMC", not bad, "\n    ".join(bad[:12]) if bad else
                        f"{len(h.proofs)} proofs SUCCESSFUL, slowest {slowest:.1f}s (limit {CBMC_TIMEOUT}s)")
            for define, _, _, regex in h.negatives:
                rc, out, _ = jobs["neg", define].result()
                hit = re.search(regex, out)
                self.report(f"CBMC {define}", rc == 10 and hit is not None,
                            f"caught: {hit.group(0)}" if hit else f"rc={rc}, expected /{regex}/\n{out[-600:]}")
        for define, regex, where, text in h.finds:
            rc, out = jobs["find", define].result()
            state = "reproduced" if rc not in (0, -1, 124) and re.search(regex, out) else \
                "NOT reproduced (fixed upstream? then drop the fence)"
            where = self.errno_sites() if where == "@ERRNO@" else where
            print(f"  [FIND {define}] {state} (non-gating) {where}: {text}")
        print()

    def check_anchors(self) -> None:
        data = json.loads((SUITE / "anchors.json").read_text(encoding="utf-8"))
        missing = []
        for a in data["anchors"]:
            text = (self.stdlib / a["file"]).read_text(encoding="utf-8")
            missing += [f"{a['file']}:{s}" for s in a["symbols"] if not re.search(rf"\b{re.escape(s)}\b", text)]
        self.report("anchors", not missing, f"missing {missing}" if missing else "every symbol exists in its file")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stdlib", type=Path, default=Path("/root/cj_build/wt_009_stdlib"))
    ap.add_argument("--require-cbmc", action="store_true", help="fail when cbmc is unavailable")
    ap.add_argument("--cc", default=None, help="only this C compiler (default: every one of gcc, clang)")
    ap.add_argument("--cbmc", default=os.environ.get("CBMC"), help=f"cbmc binary ($CBMC, {CBMC_FALLBACK}, PATH)")
    ap.add_argument("--jobs", type=int, default=max(1, min(24, os.cpu_count() or 1)))
    ap.add_argument("--only", choices=[h.name for h in HARNESSES])
    args = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    start = time.monotonic()

    ccs = [p for p in map(shutil.which, [args.cc] if args.cc else ["gcc", "clang"]) if p]
    if not ccs:
        print("ERROR: C compiler not found", file=sys.stderr)
        return 2
    cbmc = shutil.which(args.cbmc) if args.cbmc else shutil.which(CBMC_FALLBACK) or shutil.which("cbmc")
    if (args.require_cbmc or args.cbmc) and not cbmc:
        print("ERROR: cbmc is not available", file=sys.stderr)
        return 2
    stdlib = args.stdlib.resolve()
    for h in HARNESSES:
        if not (stdlib / h.target).is_file():
            print(f"ERROR: production source not found: {stdlib / h.target}", file=sys.stderr)
            return 2
    version = run([cbmc, "--version"], 10)[1].strip() if cbmc else "not found (sanitizers only)"
    print(f"cbmc/stdlib_posix_net_proc_c  cc={','.join(ccs)}  cbmc={cbmc or ''} {version}\n")
    with tempfile.TemporaryDirectory(prefix="cjcj_posix_net_proc_") as tmp, ThreadPoolExecutor(args.jobs) as pool:
        suite = Suite(stdlib, ccs, cbmc, Path(tmp), pool)
        suite.check_anchors()
        chosen = [(h, suite.submit(h)) for h in HARNESSES if args.only in (None, h.name)]
        for h, jobs in chosen:
            suite.check(h, jobs)
    print(f"SUMMARY: {suite.total - suite.failed}/{suite.total} gating checks PASSED in {time.monotonic() - start:.1f}s")
    return 1 if suite.failed else 0


if __name__ == "__main__":
    sys.exit(main())
