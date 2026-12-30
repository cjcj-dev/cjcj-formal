#!/usr/bin/env python3
"""Direct-source CBMC and ASan+UBSan runner for the stdx crypto digest, keys and x509 native code.

For each harness: a sanitizer build must pass and its -DNEGATIVE_CONTROL build must fail for the expected reason;
with cbmc on $PATH both are repeated under CBMC. FIND_* builds reproduce known findings. They are reported but never
change the exit code, so fixing production code does not break this suite.

exit: 0 all checks passed, 1 a check failed, 2 bad setup (missing source, compiler or required cbmc)
"""
import argparse
import hashlib
import hmac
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
CBMC_BUDGET_S = 30
TIMEOUT_S = 180
NATIVE_FAILURE = r"AddressSanitizer: [\w-]+|runtime error: .*|VERIFY_ASSERT FAILED.*"


@dataclass(frozen=True)
class Find:
    define: str
    job: tuple  # CBMC job (case, length, unwind) that reproduces it
    text: str


@dataclass(frozen=True)
class Spec:
    name: str
    sources: tuple  # included as SC_SRC, SC_SRC2
    jobs: tuple  # CBMC jobs: (SC_CASE, SC_LEN, unwind)
    neg_job: tuple
    neg_native: str  # regexes the negative control must match
    neg_cbmc: str
    finds: tuple = ()

    @property
    def harness(self):
        return f"harness_{self.name}.c"


SPECS = (
    Spec("digest_wasm", ("src/stdx/crypto/digest/native/digest_wasm.c",),
         jobs=(*((0, n, 66) for n in (1, 9, 65)),
               *((alg, n, 230) for alg in (1, 2, 3, 4, 7) for n in (55, 56)),
               *((alg, n, 230) for alg in (5, 6) for n in (111, 112)),
               *((8, n, 700) for n in (3, 129)),
               *((9, alg, 90) for alg in (1, 2, 4, 5, 7))),
         neg_job=(0, 1, 66),
         neg_native=r"AddressSanitizer: heap-buffer-overflow",
         neg_cbmc=r"StoreBig32.*pointer outside object bounds"),
    Spec("crypto_keys", ("src/stdx/crypto/keys/native/keys.c",),
         jobs=((0, 0, 15), (1, 0, 18), (2, 3, 15), (2, 5, 15), (2, 6, 15), (3, 3, 15), (3, 0, 15), (4, 0, 15)),
         neg_job=(2, 3, 15),
         neg_native=r"VERIFY_ASSERT FAILED.*no object leaked or freed twice.*",
         neg_cbmc=r"no object leaked or freed twice",
         finds=(
             Find("FIND_LONG_PASSWORD", (2, 6, 15),
                  "DYN_CjPemPasswordCb returns 0 for a password of 1024 bytes or more, so OpenSSL tries the empty one: "
                  "such a key cannot be decrypted, and any such password opens a key with an empty password"),
             Find("FIND_OK_NULL_BODY", (2, 3, 15),
                  "CJX509DecryptPrivateKey: memdup failure returns CJ_OK with a NULL body and a nonzero size"),
             Find("FIND_NO_CLEANSE", (1, 0, 18),
                  "hygiene: DecryptKey leaves the derived key on the stack when secure_malloc fails"),
             Find("FIND_UNWIPED_KEY", (2, 3, 15),
                  "hygiene: CJX509DecryptPrivateKey frees the key without WipePrivateKeyData when BIO_new fails"),
             Find("FIND_LENGTH_WRAP", (1, 0, 18),
                  "latent: DecryptKeyImpl keyLength + blockSize wraps for keyLength > SIZE_MAX - blockSize"),
         )),
    Spec("x509_certs", ("src/stdx/crypto/x509/native/x509_keys_certs.c",),
         jobs=((0, 0, 2),),
         neg_job=(0, 0, 2),
         # clang's UBSan object-size check reports the short object before ASan does
         neg_native=r"AddressSanitizer: heap-buffer-overflow|insufficient space for an object of type 'EVP_PKEY'",
         neg_cbmc=r"pointer outside object bounds in key->type"),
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


def write_vectors(path):
    """Reference digests from Python, so the native run compares against an independent implementation."""
    names = ("md5", "sha1", "sha224", "sha256", "sha384", "sha512", "sm3")
    rows = []

    def msg(n):
        return bytes((i * 7 + 3) & 0xFF for i in range(n))

    for alg, name in enumerate(names):
        try:
            hashlib.new(name)
        except ValueError:
            continue  # e.g. SM3 needs an OpenSSL that provides it
        for n in (0, 3, 55, 56, 63, 64, 65, 111, 112, 119, 120, 127, 128, 129, 1000):
            rows.append((alg, -1, n, hashlib.new(name, msg(n)).hexdigest()))
        for k in (1, 63, 64, 65, 127, 128, 129, 200):
            rows.append((alg, k, 77, hmac.new(msg(k), msg(77), name).hexdigest()))
    path.write_text("".join(f'{{{a}, {k}, {n}, "{h}"}},\n' for a, k, n, h in rows))


def flags_for(spec, stdx):
    out = [f"-I{COMMON}", f"-I{HERE}", f"-I{HERE / 'stubs'}", f"-I{stdx / 'src/stdx'}"]
    return out + [f'-DSC_SRC{i or ""}="{stdx / src}"' for i, src in zip((0, 2), spec.sources)]


def native(cc, spec, flags, tmp, tag, expect=None):
    """expect=None: must exit 0. Otherwise must fail with output matching expect."""
    exe = tmp / f"{spec.name}_{tag}"
    rc, out, _ = run([cc, "-std=gnu11", "-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address,undefined",
                      "-fno-sanitize-recover=all", "-Wall", "-Wextra", "-Wno-unused-parameter", *flags,
                      f'-DSC_VECTORS="{tmp / "vectors.inc"}"', str(HERE / spec.harness), "-o", str(exe)])
    if rc != 0:
        return False, f"compile failed\n{tail(out)}", 0.0
    rc, out, secs = run([str(exe)])
    if expect is None:
        lines = out.strip().splitlines()
        return (True, lines[-1] if lines else "ok", secs) if rc == 0 else (False, f"exit {rc}\n{tail(out, 40)}", secs)
    hit = re.search(expect, out)
    if rc != 0 and hit:
        return True, f"caught: {hit.group(0)}", secs
    return False, f"not caught as expected (exit {rc})\n{tail(out)}", secs


def cbmc(binary, spec, flags, job, expect=None):
    case, length, unwind = job
    rc, out, secs = run([binary, "--object-bits", "10", "--bounds-check", "--pointer-check", "--signed-overflow-check",
                         "--unsigned-overflow-check", "--unwind", str(unwind), "--unwinding-assertions",
                         f"-DSC_CASE={case}", f"-DSC_LEN={length}", *flags, str(HERE / spec.harness)])
    failed = [ln.strip() for ln in out.splitlines() if ln.rstrip().endswith(": FAILURE")]
    if expect is None:
        if rc == 0 and "VERIFICATION SUCCESSFUL" in out:
            if secs > CBMC_BUDGET_S:
                return False, f"over the {CBMC_BUDGET_S}s budget", secs
            m = re.search(r"\*\* 0 of (\d+) failed", out)
            return True, m.group(1) if m else "?", secs
        return False, f"cbmc exit {rc}\n{tail(chr(10).join(failed)) if failed else tail(out)}", secs
    hits = [ln for ln in failed if re.search(expect, ln)]
    if rc == 10 and hits:
        return True, f"caught: {hits[0]}", secs
    return False, f"not caught as expected (exit {rc})\n{tail(chr(10).join(failed) or out)}", secs


def cbmc_all(binary, spec, flags, workers):
    start = time.monotonic()
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(lambda job: cbmc(binary, spec, flags, job), spec.jobs))
    wall = time.monotonic() - start
    bad = [f"case {j[0]} len {j[1]}: {msg}" for j, (ok, msg, _) in zip(spec.jobs, results) if not ok]
    if bad:
        return False, "\n".join(bad), wall
    slowest = max(secs for _, _, secs in results)
    return True, f"{len(results)} runs VERIFICATION SUCCESSFUL, slowest {slowest:.1f}s", wall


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
    ap = argparse.ArgumentParser(description="Run the stdx crypto CBMC and sanitizer harnesses.")
    ap.add_argument("--stdx", type=Path, default=Path("/tmp/wt_stdx_enc_log"), help="cangjie-stdx checkout")
    ap.add_argument("--require-cbmc", action="store_true", help="fail when cbmc is not on $PATH")
    ap.add_argument("--cc", help="C compiler (default: first of gcc, clang, cc)")
    ap.add_argument("--only", choices=[s.name for s in SPECS], help="run a single harness")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="parallel cbmc processes")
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
    count, bad = check_anchors({"cangjie-stdx": stdx})
    if bad:
        print("ERROR: source anchors do not match:\n  " + "\n  ".join(bad), file=sys.stderr)
        return 2
    print(f"anchors: {count} symbols ok; cc={cc}; cbmc={binary or 'not found, CBMC checks SKIPPED'}")

    failures = 0

    def report(kind, name, result):
        nonlocal failures
        ok, msg, secs = result
        failures += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] {name:<12} {kind:<13} {secs:6.2f}s  {msg}")

    with tempfile.TemporaryDirectory(prefix="stdx_crypto_") as t:
        tmp = Path(t)
        write_vectors(tmp / "vectors.inc")
        for spec in (s for s in SPECS if args.only in (None, s.name)):
            flags = flags_for(spec, stdx)
            neg = [*flags, "-DNEGATIVE_CONTROL"]
            report("asan+ubsan", spec.name, native(cc, spec, flags, tmp, "pos"))
            report("asan negative", spec.name, native(cc, spec, neg, tmp, "neg", spec.neg_native))
            if binary:
                report("cbmc", spec.name, cbmc_all(binary, spec, flags, max(1, args.jobs)))
                report("cbmc negative", spec.name, cbmc(binary, spec, neg, spec.neg_job, spec.neg_cbmc))
            for f in spec.finds:
                fl = [*flags, f"-D{f.define}"]
                got = [("asan", native(cc, spec, fl, tmp, f.define, NATIVE_FAILURE)[:2])]
                if binary:
                    got.append(("cbmc", cbmc(binary, spec, fl, f.job, r".")[:2]))
                state = ", ".join(f"{k} {'reproduced' if ok else 'NOT reproduced'}" for k, (ok, _) in got)
                print(f"[FIND] {spec.name:<12} {f.define}: {state}\n         {f.text}")
                for k, (_, m) in got:
                    print(f"         {k}: {m.splitlines()[0]}")
    print(f"RESULT: {'FAIL, ' + str(failures) + ' check(s) failed' if failures else 'PASS'}"
          f"{'' if binary else ' (sanitizers only, cbmc not run)'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
