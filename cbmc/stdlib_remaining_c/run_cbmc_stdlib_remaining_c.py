#!/usr/bin/env python3
"""Direct-source CBMC + ASan/UBSan suite for std.regex, std.net and std.time native C not covered by other suites.

Gating checks per harness: sanitizer run with every available compiler, sanitizer negative controls, and, when cbmc is
available, one bounded proof per scenario (each limited to CBMC_TIMEOUT) plus the CBMC negative controls. Negative
controls must fail for the intended reason. FIND_* builds lift the fence around a known production bug; they are
reported but never gate, so an upstream fix does not break CI.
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
CBMC_FALLBACK = "/tmp/cjcj_ext_tools/cbmc/usr/bin/cbmc"
CBMC_TIMEOUT = 120
# Allocation failure is injected explicitly by the harness heap, so CBMC's own malloc never fails.
CBMC_FLAGS = ["--no-malloc-may-fail", "--object-bits", "10", "--bounds-check", "--pointer-check",
              "--signed-overflow-check", "--undefined-shift-check", "--unwinding-assertions"]
# Refuse to execute a binary in which one of these OS calls was not interposed.
FORBIDDEN = set("""open open64 read lseek lseek64 close stat stat64 lstat __xstat fopen fopen64 fread fclose time
localtime_r realpath socket send sendto sendmsg recv recvfrom pthread_mutex_lock pthread_mutex_unlock pthread_cond_wait
pthread_once pthread_key_create pthread_setspecific""".split())
STD = "stdlib/libs/std/"
PCRE2_HEADER = "stdlib/third_party/pcre2/pcre2/src/pcre2.h.generic"


@dataclass(frozen=True)
class Harness:
    name: str
    source: str
    target: str
    macro: str
    proofs: tuple     # (case, unwind, shape)
    negatives: tuple  # (define, sanitizer regex, CBMC proof, CBMC failed-property regex)
    finds: tuple      # (define, sanitizer regex, source line text, description)


def nib(*values: int) -> int:
    """CBMC_SHAPE from its hexadecimal digits, lowest first."""
    return sum(v << (4 * i) for i, v in enumerate(values))


SOCKET_PROOFS = (
    [(0, 10, nib(r, w)) for r in range(5) for w in range(5)] + [(1, 10, 0)]
    + [(2, 10, nib(op, event, r, w)) for op in range(4) for event in range(4) for r, w in ((0, 1), (2, 2), (1, 0))]
    + [(3, 10, nib(out, n, r, w)) for out in range(2) for n in range(5) for r, w in ((0, 2), (2, 1), (1, 0))]
    + [(4, 10, 0), (4, 10, 1)])
TIME_PROOFS = (
    [(0, 50, nib(n, i, 0, 0, 0, pad)) for n in range(4) for i in range(4) for pad in (0, 2)]          # no fault
    + [(0, 50, nib(n, n - 1, k, kind)) for n in (1, 3) for k in range(1, n + 3) for kind in (0, 1)]    # k-th read bad
    + [(0, 50, nib(2, 1, 0, 0, 1)), (0, 50, nib(2, 1, 0, 0, 0, 0, 7))]                                 # malloc, open
    + [(1, 50, s) for s in range(3)] + [(2, 50, 0)])
# api (count, batch, span, groups), subject length, captures, JIT state, k-th allocation, limits, caller's data, TLS fault
REGEX_PROOFS = (
    [(0, 9, n) for n in range(7)] + [(2, 9, 0)]
    + [(1, max(4, n + 2), nib(api, n, 1, state)) for api in range(4) for n in range(4) for state in range(4)]
    + [(1, 4, nib(api, 2, 2, state, 0, 1, own)) for api in range(4) for state in (0, 1, 3) for own in (0, 1)]
    + [(1, 4, nib(api, 1, 1, 1, fail, 0, own)) for api in range(4) for fail in range(1, 7) for own in (0, 1)]
    + [(1, 4, nib(api, 1, 1, 0, 0, 0, 0, fault)) for api in range(4) for fault in (1, 2)])

HARNESSES = (
    Harness(
        "regex_match", "harness_regex_match.c", STD + "regex/native/regex_match.c", "REGEX_SRC", tuple(REGEX_PROOFS),
        (("NEGATIVE_CONTROL", r"AddressSanitizer: heap-buffer-overflow", (2, 9, 0),
          r"CJ_REGEX_GetNameTableInfo\.pointer_dereference.*FAILURE"),
         ("NEGATIVE_CONTROL_LEAK", r"everything is released", (1, 9, nib(2, 1, 1, 3)),
          r"everything is released: FAILURE")),
        (("FIND_HEAPLIMIT", r"an exhausted heap limit is an error",
          "if (rc == PCRE2_ERROR_MATCHLIMIT || rc == PCRE2_ERROR_RECURSIONLIMIT || rc == PCRE2_ERROR_NOMEMORY)",
          "PCRE2_ERROR_HEAPLIMIT is taken for 'no more matches' in MatchBatch (and in CJ_REGEX_Count): results are "
          "silently truncated"),
         ("FIND_ERRORMSG_UNINIT", r"the message is initialised text", "pcre2_get_error_message(errorCode, msg",
          "result ignored: for an unknown code the malloc'ed buffer is returned uninitialised and read as a C string "
          "(latent: PCRE2 itself only produces known codes)")),
    ),
    Harness(
        "socket_buffer", "harness_socket_buffer.c", STD + "net/native/socket_buffer.c", "SOCKBUF_SRC",
        tuple(SOCKET_PROOFS),
        (("NEGATIVE_CONTROL", r"AddressSanitizer: heap-buffer-overflow", (2, 10, nib(0, 0, 2, 2)),
          r"io\.pointer_dereference.*outside object bounds.*FAILURE"),
         ("NEGATIVE_CONTROL_REF", r"AddressSanitizer: heap-use-after-free", (2, 10, nib(0, 1, 2, 2)),
          r"pointer_dereference.*deallocated dynamic object.*FAILURE")),
        (("FIND_RCOPY_LARGE_ARRAY", r"a copy that fits both buffers succeeds",
          "CJStdCopy((void*)arrBuf, (size_t)bufLen, sockBuf->rBuf",
          "the whole array length is passed as capacity, which CJStdCopy rejects above INT32_MAX: reading into an array "
          "larger than 2 GiB fails after the bytes were already taken from the socket"),),
    ),
    Harness(
        "time_common", "harness_time_common.c", STD + "time/native/time_common.c", "TIME_SRC", tuple(TIME_PROOFS),
        (("NEGATIVE_CONTROL", r"AddressSanitizer: heap-buffer-overflow", (1, 50, 1),
          r"CJ_TIME_GetCPath\.pointer_dereference.*FAILURE"),
         ("NEGATIVE_CONTROL_FD", r"descriptor balance", (0, 50, nib(1, 0)), r"descriptor balance: FAILURE")),
        (("FIND_LAST_ZONE", r"a listed zone is found", "if (curPos >= dataStartIdx)",
          "[__ohos__] end-of-index test precedes the comparison: the last index entry is never found when the data "
          "follows the index directly"),
         ("FIND_NAME_UNTERMINATED", r"stack-buffer-overflow|insufficient space for an object",
          "strcmp((const char *)buf, id)",
          "[__ohos__] a 48-byte record without NUL is over-read on the stack (malformed tzdata and an id of 48+ bytes)"),
         ("FIND_READINT_SHIFT", r"left shift of \d+ by 24 places", "(src[0] << 24)",
          "[__ohos__] a big-endian byte >= 0x80 is shifted into the sign bit (undefined, malformed tzdata)"),
         ("FIND_OFFSET_OVERFLOW", r"signed integer overflow", "int realOffset = offset + dataStartIdx",
          "[__ohos__] unchecked sum of two file-controlled integers (undefined, malformed tzdata)"),
         ("FIND_FREAD_ERROR", r"a read error is not reported as a short file", "(int64_t)fread(",
          "ferror is never consulted: an I/O error looks like a shorter (or empty) file, unlike the Windows branch")),
    ),
)


def run(cmd: list[str], timeout: float) -> tuple[int, str, float]:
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
        return [f"-I{SUITE}", f"-I{src.parent}", f'-D{h.macro}="{src}"'] + ([f"-D{define}"] if define else [])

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

    def locate(self, h: Harness, text: str) -> str:
        lines = (self.stdlib / h.target).read_text(encoding="utf-8").splitlines()
        hits = [str(i) for i, ln in enumerate(lines, 1) if text in ln]
        return f"{h.target}:{','.join(hits) or '?'}"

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
                    lines = [ln for ln in out.splitlines() if re.search(r": FAILURE$|no body for|^.*(?:PARSING|CONVERSION) ERROR|^[^\[]*error:|timed out", ln)]
                    bad.append(f"case/unwind/shape=({proof[0]}, {proof[1]}, {proof[2]:#x}) rc={rc}: " + "; ".join(lines[:4]))
            self.report("CBMC", not bad, "\n    ".join(bad[:12]) if bad else
                        f"{len(h.proofs)} proofs SUCCESSFUL, slowest {slowest:.1f}s (limit {CBMC_TIMEOUT}s)")
            for define, _, _, regex in h.negatives:
                rc, out, _ = jobs["neg", define].result()
                hit = re.search(regex, out)
                self.report(f"CBMC {define}", rc == 10 and hit is not None,
                            f"caught: {hit.group(0)}" if hit else f"rc={rc}, expected /{regex}/\n{out[-600:]}")
        for define, regex, text, why in h.finds:
            rc, out = jobs["find", define].result()
            state = "reproduced" if rc not in (0, -1, 124) and re.search(regex, out) else \
                "NOT reproduced (fixed upstream? then drop the fence)"
            print(f"  [FIND {define}] {state} (non-gating) {self.locate(h, text)}: {why}")
        print()

    def check_anchors(self) -> None:
        data = json.loads((SUITE / "anchors.json").read_text(encoding="utf-8"))
        missing = []
        for a in data["anchors"]:
            text = (self.stdlib / a["file"]).read_text(encoding="utf-8")
            missing += [f"{a['file']}:{s}" for s in a["symbols"] if not re.search(rf"\b{re.escape(s)}\b", text)]
        self.report("anchors", not missing, f"missing {missing}" if missing else "every symbol exists in its file")

    def check_pcre2_model(self) -> None:
        """The model header must agree with the vendored PCRE2 on every numeric constant it defines."""
        header = self.stdlib / PCRE2_HEADER
        if not header.is_file():
            print(f"  [pcre2.h model] SKIPPED - {PCRE2_HEADER} is not checked out")
            return
        pattern = re.compile(r"^#define\s+(PCRE2_\w+)\s+\(?(-?(?:0x[0-9a-fA-F]+|\d+))u?\)?", re.M)
        real = {k: int(v, 0) for k, v in pattern.findall(header.read_text(encoding="utf-8", errors="replace"))}
        model = {k: int(v, 0) for k, v in pattern.findall((SUITE / "pcre2.h").read_text(encoding="utf-8"))}
        wrong = [f"{k}={v} (real {real.get(k)})" for k, v in model.items() if real.get(k) != v]
        self.report("pcre2.h model", not wrong, f"differs: {wrong}" if wrong else
                    f"{len(model)} constants equal the vendored PCRE2 {real.get('PCRE2_MAJOR')}.{real.get('PCRE2_MINOR')}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stdlib", type=Path, default=Path(os.environ.get("STDLIB_ROOT") or "/root/cj_build/wt_009_stdlib"),
                    help="stdlib checkout (default: $STDLIB_ROOT, then /root/cj_build/wt_009_stdlib)")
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
    print(f"cbmc/stdlib_remaining_c  stdlib={stdlib}  cc={','.join(ccs)}  cbmc={cbmc or ''} {version}\n")
    with tempfile.TemporaryDirectory(prefix=".tmp_", dir=SUITE) as tmp, ThreadPoolExecutor(args.jobs) as pool:
        suite = Suite(stdlib, ccs, cbmc, Path(tmp), pool)
        suite.check_anchors()
        suite.check_pcre2_model()
        chosen = [(h, suite.submit(h)) for h in HARNESSES if args.only in (None, h.name)]
        for h, jobs in chosen:
            suite.check(h, jobs)
    print(f"SUMMARY: {suite.total - suite.failed}/{suite.total} gating checks PASSED in {time.monotonic() - start:.1f}s")
    return 1 if suite.failed else 0


if __name__ == "__main__":
    sys.exit(main())
