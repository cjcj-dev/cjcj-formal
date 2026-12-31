#!/usr/bin/env python3
"""CHIR -> LLVM / Wasm refinement suite: anchors, BFS, TLC, Z3, source findings.

usage: run_spec_chir_llvm_wasm_refinement.py [--cjcj DIR] [--tlc DIR]
Exit 0 when every check passes. [FIND-*] lines describe the source, are
re-confirmed against it on each run, and never change the exit code.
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
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import bfs_spec_chir_refinement as bfs  # noqa: E402

SPEC = "SpecChirRefinement"
RANGE = "packages/chir/src/opt/ArenaRangeAnalysis.cj"
PROP = "packages/chir/src/opt/ArenaRangePropagation.cj"


def check_anchors(root):
    bad, count = [], 0
    for a in json.loads((HERE / "anchors.json").read_text())["anchors"]:
        path = root / a["file"]
        if not path.is_file():
            bad.append(f"missing file {a['file']}")
            continue
        text = path.read_text(encoding="utf-8")
        for s in a["symbols"]:
            count += 1
            if not re.search(rf"\b{re.escape(s)}\b", text):
                bad.append(f"{a['file']}: symbol {s}")
        for p in a["patterns"]:
            count += 1
            if re.search(p, text) is None:
                bad.append(f"{a['file']}: pattern {p!r}")
    return count, bad


def locate_tlc(tlc):
    java = os.environ.get("JAVA") or (str(tlc / "jre/bin/java") if (tlc / "jre/bin/java").is_file() else shutil.which("java"))
    jar = next((p for p in (os.environ.get("TLA2TOOLS_JAR"), str(tlc / "tla2tools.jar"), "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), None)
    return java, jar


def run_tlc(java, jar, meta, cfg):
    cmd = [str(java), "-XX:+UseParallelGC", "-Xmx512m", "-cp", str(jar), "tlc2.TLC",
           "-workers", "2", "-noGenerateSpecTE", "-metadir", str(Path(meta) / cfg), "-config", f"{cfg}.cfg", f"{SPEC}.tla"]
    proc = subprocess.run(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=180)
    return proc.returncode, proc.stdout


def line_of(root, rel, needle):
    for n, line in enumerate((root / rel).read_text(encoding="utf-8").splitlines(), 1):
        if needle in line:
            return n
    return None


def findings(root):
    """Report a precision gap only while the source line behind it is present."""
    out = []

    def add(rel, needle, text):
        n = line_of(root, rel, needle)
        if n:
            out.append(f"[FIND-FP] {rel}:{n} {text}")

    # Nobody assigns a non-default tier to a TempFileInfo on the external path.
    writes = []
    for f in (root / "packages").glob("*/src/**/*.cj"):
        if f.name.endswith("_test.cj"):
            continue
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if re.search(r"cguOptTier\s*(=|:)(?!=)", line):
                writes.append(line.strip())
    benign = ("public var cguOptTier: CGUOptTier", "cguOptTier!: CGUOptTier = CGUOptTier.Hot",
              "this.cguOptTier = cguOptTier", "optBcFileInfo.cguOptTier = bitCodeFile.cguOptTier")
    if writes and all(any(b in w for b in benign) for w in writes):
        add("packages/option/src/Option.cj", "cguOptTier!: CGUOptTier = CGUOptTier.Hot",
            "external opt/llc path: the tier is only ever defaulted to Hot and copied, never set from the CGU "
            "classification, so ResolveTieredPassPipeline/ResolveTieredLlcOptFlag never lower a cold CGU")
    add(RANGE, "else { lhsRange.lo >= num.sign && rhsRange.lo > num.sign }",
        "`h % arr.size` with h>=0 records result<size only if size>0 is already proven; for a size known >=0 the "
        "normal successor already implies size>0 (size=0 throws), so the bounds check stays without a guard")
    add(RANGE, "let rlo = if (x.lo >= num.sign) { num.sign }",
        "signed MOD drops x's lower bound when 0<=x and x.hi<y.lo: [5,6]%[10,20] gives [0,6]; "
        "the unsigned branch returns [5,6]")
    add(PROP, "return num.sign == 0 || x.lo != 0 || y.lo > num.sign - 1",
        "MOD keeps its check when MIN%-1 is in range although the result is 0; documented as deliberate for "
        "LLVM srem, but unneeded for wasm, whose rem_s returns 0")
    add("packages/codegen/src/BinaryExprDispatcher.cj", "if (kind == ExprKind.DIV || ty.IsUnsignedInteger()) {",
        "LLVM path ignores NEVER_OVERFLOW_INFO on signed MOD, so a remainder proven free of 0 and MIN/-1 is still "
        "emitted through the checked path; the comment keeps this for older CHIR")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cjcj", default=os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_perf_cjcj"))
    ap.add_argument("--tlc", default=os.environ.get("TLC_HOME", "/tmp/npt_tlc_dl"))
    args = ap.parse_args()
    root, tlc, t0, fails = Path(args.cjcj), Path(args.tlc), time.time(), []

    def report(ok, text):
        print(f"[{'PASS' if ok else 'FAIL'}] {text}")
        if not ok:
            fails.append(text)

    if not root.is_dir():
        print(f"[FAIL] cjcj checkout not found: {root}")
        return 1
    n_anchor, bad = check_anchors(root)
    report(not bad, f"anchors: {n_anchor - len(bad)}/{n_anchor} symbols and source patterns present")
    for b in bad:
        print(f"       {b}")

    smt = subprocess.Popen([sys.executable, "-B", str(HERE / "check_spec_chir_refinement_smt.py")],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    meta = tempfile.mkdtemp(prefix=".tlc_", dir=HERE)
    try:
        from concurrent.futures import ThreadPoolExecutor
        java, jar = locate_tlc(tlc)
        have_tlc = bool(java) and bool(jar)
        with ThreadPoolExecutor(3) as pool:
            futs = {n: pool.submit(run_tlc, java, jar, meta, SPEC + (f"_neg_{n}" if n else "")) for n in ("", *bfs.NEGATIVES)} if have_tlc else {}

            distinct, depth, viol, st = bfs.Model().run()
            report(viol is None, f"BFS main: distinct={distinct} depth={depth} violation={viol} {st or ''}")
            for name, (over, want) in bfs.NEGATIVES.items():
                got = bfs.Model(**over).run(complete=False)[2]
                report(got == want, f"BFS negative {name}: {want} violated" if got == want else f"BFS negative {name}: got {got}")

            report(have_tlc, f"TLC available ({java} / {jar})")
            tlc_states = None
            for name, fut in futs.items():
                rc, out = fut.result()
                if not name:
                    m = re.search(r"(\d+) states generated, (\d+) distinct states found, 0 states left", out)
                    d = re.search(r"complete state graph search is (\d+)", out)
                    gen, tlc_states = (int(m[1]), int(m[2])) if m else (None, None)
                    ok = rc == 0 and "No error has been found" in out and tlc_states == distinct \
                        and d is not None and int(d[1]) == depth
                    report(ok, f"TLC main: generated={gen} distinct={tlc_states} depth={d and d[1]} (BFS agrees: {tlc_states == distinct})")
                else:
                    want = bfs.NEGATIVES[name][1]
                    ok = rc == 12 and f"Invariant {want} is violated" in out
                    report(ok, f"TLC negative {name}: {want} violated (exit {rc})")
                if not ok:
                    print(out[-1500:])
    finally:
        shutil.rmtree(meta, ignore_errors=True)
    out = smt.communicate(timeout=120)[0].strip()
    smt_line = out.splitlines()[-1] if out else "SMT produced no output"
    report(smt.returncode == 0, smt_line)
    if smt.returncode:
        print(out)

    found = findings(root)
    print("\n".join(found))
    unsound = sum("FIND-UNSOUND" in f for f in found)
    print(f"SUMMARY {'PASS' if not fails else 'FAIL'} tlc_distinct={tlc_states} bfs_distinct={distinct} depth={depth} "
          f"negatives={len(bfs.NEGATIVES)} anchors={n_anchor} | {smt_line} | find_unsound={unsound} "
          f"find_fp={len(found) - unsound} runtime={time.time() - t0:.1f}s")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
