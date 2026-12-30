#!/usr/bin/env python3
"""Direct-source CBMC + ASan/UBSan suite for std time/convert/core native C helpers.

Gating per harness: sanitizer run and negative control with every available compiler (gcc, clang), and,
when cbmc is available, one bounded proof per scenario plus the CBMC negative control. A negative control
must fail for the intended reason. FIND_* builds lift the fence around a known production defect; they are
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
COMMON = SUITE.parent / "harnesses"
NATIVE = "stdlib/libs/std"
CBMC_TIMEOUT = 120
# No --unsigned-overflow-check: the Rabin-Karp uint32_t hash wraps by design.
CBMC_FLAGS = ["--object-bits", "10", "--bounds-check", "--pointer-check", "--signed-overflow-check",
              "--undefined-shift-check", "--unwinding-assertions"]
SAN = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]


@dataclass(frozen=True)
class Find:
    define: str
    regex: str          # sanitizer signature, "" when sanitizers cannot observe it
    text: str
    proof: tuple = ()   # (case, unwind, shape); empty when CBMC cannot observe it
    cbmc_regex: str = ""
    cbmc_flags: tuple = ()


@dataclass(frozen=True)
class Harness:
    name: str
    source: str
    targets: tuple      # (macro, production file)
    proofs: tuple       # (case, unwind, shape)
    negative: tuple     # (sanitizer regex, proof, cbmc failed-property regex)
    finds: tuple = ()


HARNESSES = (
    Harness(
        "timezone", "harness_timezone.c", (("TZ_SRC", f"{NATIVE}/time/native/timezone.c"),),
        tuple((0, 94, n) for n in (0, 1, 2, 3, 48, 91, 92)) + tuple((1, 66, n) for n in (0, 1, 32, 62, 63)),
        (r"stack-buffer-overflow", (1, 67, 0), r"h_strdup\.pointer_dereference.*FAILURE"),
    ),
    Harness(
        "floatparse", "harness_floatparse.c", (("FP_SRC", f"{NATIVE}/convert/native/floatparse.c"),),
        tuple((c, 7, n) for c in (0, 1) for n in (1, 2, 5)) +
        tuple((c, 4, n) for c in (0, 1) for n in (511, 512, 513)) + ((2, 6, 4), (3, 3, 0)),
        (r"heap-buffer-overflow", (0, 7, 5), r"memcpy.*FAILURE"),
        (Find("FIND_STRTOD_EMPTY", r"empty string is not a number", "CJ_STRTOD(\"\") returns a heap 0.0, not NULL",
              (2, 6, 4), r"empty string is not a number: FAILURE"),),
    ),
    Harness(
        "string_utf8_strstr", "harness_string_utf8_strstr.c",
        (("UTF8_SRC", f"{NATIVE}/core/native/string_utf8.c"), ("STRSTR_SRC", f"{NATIVE}/core/native/string_strstr.c")),
        ((0, 5, 0),) + tuple((c, 9, n * 8 + m) for c in (1, 2)
                             for n, m in ((0, 0), (0, 1), (2, 0), (1, 1), (2, 1), (2, 2), (3, 2), (4, 2), (5, 3), (3, 3), (2, 3))) +
        tuple((3, 8, n) for n in (0, 1, 2, 3)) + ((4, 3, 0), (5, 66, 0), (6, 5, 3 * 8 + 1), (6, 5, 3 * 8 + 2)),
        (r"heap-buffer-overflow", (0, 5, 0), r"CJ_CORE_FromCharToUtf8\.pointer_dereference.*FAILURE"),
        (Find("FIND_SURROGATE", r"no surrogates", "FromCharToUtf8 encodes U+D800..U+DFFF as ill-formed UTF-8",
              (0, 5, 0), r"no surrogates\): FAILURE"),
         Find("FIND_LASTINDEX_NULL", r"runtime error: .*(offset|pointer)|AddressSanitizer: SEGV",
              "LastIndexOfByte(NULL, 0) computes NULL - 1 and dereferences it",
              (9, 3, 0), r"CJ_CORE_LastIndexOfByte.*FAILURE"),
         Find("FIND_LASTINDEX_MISS", "", "LastIndexOfByte steps to orgStr - 1 on every miss (pointer UB)",
              (9, 3, 0), r"CJ_CORE_LastIndexOfByte\.pointer_arithmetic.*FAILURE", ("--pointer-overflow-check",)),
         Find("FIND_EMPTY_NEEDLE_NULL", r"runtime error: null pointer passed as argument",
              "RabinKarp/RabinKarpR pass NULL to memcmp for an empty NULL needle"),
         Find("FIND_COUNTINDEX_OVERFLOW", r"signed integer overflow", "CountAndIndexOfByte: orgSize + 1 overflows",
              (9, 3, 0), r"CJ_CORE_CountAndIndexOfByte\.overflow.*FAILURE"),
         Find("FIND_HASHREV_OVERFLOW", r"signed integer overflow", "HashStrRev: strSize - 1 overflows",
              (9, 66, 0), r"CJ_CORE_HashStrRev\.overflow.*FAILURE")),
    ),
)


def run(cmd: list[str], timeout: int) -> tuple[int, str]:
    env = dict(os.environ, UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1",
               ASAN_OPTIONS="abort_on_error=0:halt_on_error=1:detect_leaks=0")  # leaks are counted explicitly
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                             timeout=timeout, env=env, cwd=SUITE)
        return res.returncode, res.stdout
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"


class Suite:
    def __init__(self, root: Path, ccs: list[str], cbmc: str | None, tmp: Path, pool: ThreadPoolExecutor):
        self.root, self.ccs, self.cbmc, self.tmp, self.pool = root, ccs, cbmc, tmp, pool
        self.total = self.failed = 0

    def flags(self, h: Harness, define: str | None) -> list[str]:
        out = [f"-I{SUITE}", f"-I{SUITE / 'stubs'}", f"-I{COMMON}"]
        out += [f'-D{macro}="{self.root / path}"' for macro, path in h.targets]
        return out + ([f"-D{define}"] if define else [])

    def report(self, label: str, ok: bool, detail: str) -> None:
        self.total += 1
        self.failed += not ok
        print(f"  [{label}] {'PASS' if ok else 'FAIL'} - {detail}")

    def sanitize(self, h: Harness, cc: str, define: str | None) -> tuple[int, str]:
        exe = self.tmp / f"{h.name}_{Path(cc).name}_{define or 'base'}"
        rc, out = run([cc, "-std=gnu11", "-O1", "-g", "-fno-omit-frame-pointer", *SAN, "-Wall", "-Wextra",
                       "-Wno-unused-function", *self.flags(h, define), h.source, "-o", str(exe), "-lm"], 60)
        return (-1, "COMPILE FAILED\n" + out) if rc != 0 else run([str(exe)], 60)

    def prove(self, h: Harness, proof: tuple, define: str | None, extra: tuple = ()) -> tuple[int, str, float]:
        case, unwind, shape = proof
        start = time.monotonic()
        rc, out = run([self.cbmc, *CBMC_FLAGS, *extra, "--unwind", str(unwind), *self.flags(h, define),
                       f"-DCBMC_CASE={case}", f"-DCBMC_SHAPE={shape}", h.source], CBMC_TIMEOUT)
        return rc, out, time.monotonic() - start

    def check(self, h: Harness) -> None:
        print(f"=== [{h.name}] {h.source} -> {', '.join(path for _, path in h.targets)} ===")
        san_re, neg_proof, neg_re = h.negative
        base = [(cc, self.pool.submit(self.sanitize, h, cc, None)) for cc in self.ccs]
        neg = [(cc, self.pool.submit(self.sanitize, h, cc, "NEGATIVE_CONTROL")) for cc in self.ccs]
        finds = [(f, [(cc, self.pool.submit(self.sanitize, h, cc, f.define)) for cc in self.ccs if f.regex],
                  self.pool.submit(self.prove, h, f.proof, f.define, f.cbmc_flags) if self.cbmc and f.proof else None)
                 for f in h.finds]
        proofs = [(p, self.pool.submit(self.prove, h, p, None)) for p in h.proofs] if self.cbmc else []
        for cc, fut in base:
            rc, out = fut.result()
            self.report(f"{Path(cc).name} ASan+UBSan", rc == 0, out.strip()[-1500:])
        for cc, fut in neg:
            rc, out = fut.result()
            hit = re.search(san_re, out)
            self.report(f"{Path(cc).name} ASan+UBSan NEGATIVE_CONTROL", rc not in (0, -1, 124) and hit is not None,
                        f"caught: {hit.group(0)}" if hit else f"rc={rc}, expected /{san_re}/\n{out[-1500:]}")
        if self.cbmc:
            bad, slowest = [], 0.0
            for proof, fut in proofs:
                rc, out, sec = fut.result()
                slowest = max(slowest, sec)
                if rc != 0 or "VERIFICATION SUCCESSFUL" not in out or "no body for" in out:
                    lines = [ln for ln in out.splitlines() if re.search(r": FAILURE$|no body for|rror|timed out", ln)]
                    bad.append(f"case/unwind/shape={proof} rc={rc}: " + "; ".join(lines[:4]))
            self.report("CBMC", not bad, "\n    ".join(bad) if bad else
                        f"{len(proofs)} proof(s) SUCCESSFUL, slowest {slowest:.1f}s (limit {CBMC_TIMEOUT}s)")
            rc, out, _ = self.prove(h, neg_proof, "NEGATIVE_CONTROL")
            hit = re.search(neg_re, out)
            self.report("CBMC NEGATIVE_CONTROL", rc == 10 and hit is not None,
                        f"caught: {hit.group(0)}" if hit else f"rc={rc}, expected /{neg_re}/")
        for f, runs, proof_fut in finds:
            seen = []
            for cc, fut in runs:
                rc, out = fut.result()
                if rc not in (0, -1, 124) and re.search(f.regex, out):
                    seen.append(Path(cc).name)
            if proof_fut:
                rc, out, _ = proof_fut.result()
                if rc == 10 and re.search(f.cbmc_regex, out):
                    seen.append("cbmc")
            state = f"reproduced by {'+'.join(seen)}" if seen else "needs cbmc" if not runs and not self.cbmc else \
                "NOT reproduced (fixed upstream? then drop the fence)"
            print(f"  [FIND {f.define}] {state} (non-gating): {f.text}")
        print()

    def check_anchors(self) -> None:
        missing = []
        for a in json.loads((SUITE / "anchors.json").read_text(encoding="utf-8"))["anchors"]:
            text = (self.root / a["file"]).read_text(encoding="utf-8")
            missing += [f"{a['file']}:{s}" for s in a["symbols"] if not re.search(rf"\b{re.escape(s)}\b", text)]
        self.report("anchors", not missing, f"missing {missing}" if missing else "every symbol exists in its file")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stdlib", type=Path, default=Path("/root/cj_build/wt_009_stdlib"))
    ap.add_argument("--require-cbmc", action="store_true", help="fail when cbmc is unavailable")
    ap.add_argument("--cbmc", default=os.environ.get("CBMC", "cbmc"), help="cbmc binary (or $CBMC)")
    ap.add_argument("--only", choices=[h.name for h in HARNESSES])
    args = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)

    ccs = [cc for cc in map(shutil.which, ("gcc", "clang")) if cc]
    cbmc = shutil.which(args.cbmc)
    if not ccs or (args.require_cbmc and not cbmc):
        print(f"ERROR: {'cbmc' if ccs else 'C compiler'} not found", file=sys.stderr)
        return 2
    root = args.stdlib.resolve()
    absent = [path for h in HARNESSES for _, path in h.targets if not (root / path).is_file()]
    if absent:
        print(f"ERROR: production source not found under {root}: {absent}", file=sys.stderr)
        return 2
    print(f"cbmc/stdlib_native_c  cc={ccs}  cbmc={cbmc or 'not found (sanitizers only, NO proofs run)'}\n")
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="cjcj_native_c_") as tmp, \
            ThreadPoolExecutor(max(2, min(8, os.cpu_count() or 2))) as pool:
        suite = Suite(root, ccs, cbmc, Path(tmp), pool)
        suite.check_anchors()
        for h in HARNESSES:
            if args.only in (None, h.name):
                suite.check(h)
    print(f"SUMMARY: {suite.total - suite.failed}/{suite.total} gating checks PASSED "
          f"in {time.monotonic() - start:.1f}s")
    return 1 if suite.failed else 0


if __name__ == "__main__":
    sys.exit(main())
