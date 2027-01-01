#!/usr/bin/env python3
"""Run checked anchors, TLC, an independent BFS, Z3 and native differential tests."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
import model_bfs
import native_checks
import check_spec_stdlib_math_conv_regex_smt as smt

HERE = Path(__file__).resolve().parent
DEFAULT = "repos/cjcj-std"
PIN = "46d54b403971e542b4b195b7a75364a9ee703507"
TLC = Path(os.getenv("TLC_HOME", ".tools/tla"))
NAME = "SpecStdlibMathConvRegex"
STD = "stdlib/libs/std/"


def check_anchors(root):
    data = json.loads((HERE / "anchors.json").read_text())
    if data["repo"] != "stdlib" or not data["anchors"]:
        raise ValueError("Invalid anchors manifest")
    sources = {}
    total = 0
    for row in data["anchors"]:
        path = row["file"]
        body = (root/path).read_text()
        sources[path] = body
        for symbol in row["symbols"]:
            if not re.search(r"\b"+re.escape(symbol)+r"\b", body):
                raise ValueError(f"missing symbol {path} {symbol}")
            total += 1
        for regex in row.get("patterns", []):
            if not re.search(regex, body, re.MULTILINE):
                raise ValueError(f"unrecognized source guard {path} {regex}")

    # Compare the concrete constants and each specialized method against
    # the width-parameterized SMT obligations, avoiding cross-method matches.
    base = sources[STD+"convert/base.cj"]
    decimal = sources[STD+"math/numeric/decimal.cj"]
    for width in (8,16,32,64):
        for unsigned in ("","U"):
            name = f"MAXVAL_{unsigned}I{width}"
            literal = re.search(rf"const {name}: UInt64 = (0x[\dA-F_]+)",base)
            expected = 2**(width-int(not unsigned))-1
            if not literal or int(literal[1],16) != expected:
                raise ValueError(f"unrecognized {name}")
            method = f"to{unsigned}Int{width}"
            code = decimal.split("public func "+method+"(",1)[1].split("\n    }",1)[0]
            tests = ["this.sign == 0 || Int64(this.scale) >= this.precision",
                     f"this.scale <= -{width}", f"handleScaleOverflow<{unsigned}Int{width}>",
                     f"this.toBigInt().{method}("]
            positions = [code.index(t) for t in tests]
            if positions != sorted(positions):
                raise ValueError(f"{method} branch order changed")
    parse = sources[STD+"convert/parsable.cj"]
    core = parse.split("func parseFloat64Core(",1)[1].split("\n}",1)[0]
    if core.index("if (digits > 19)") > core.index("if (mantissa == 0u64)"):
        raise ValueError("float fallback must precede wrapped zero test")
    table = sources[STD+"convert/float_pow5_table.cj"]
    words = []
    for half in ("HI","LO"):
        part = table.split("let FLOAT_POW5_"+half+":",1)[1].split("]",1)[0]
        values = [int(x,16) for x in re.findall(r"(0x[0-9a-fA-F]+)u64",part)]
        if len(values) != 651:
            raise ValueError("pow5 exponent table length changed")
        words.append(values)
    for q, (hi,lo) in enumerate(zip(*words), -342):
        # 128-bit truncated significand of 5^q, using integer arithmetic.
        num, den = 5**max(q,0), 5**max(-q,0)
        shift = 128-num.bit_length() if q >= 0 else 127+den.bit_length()
        exact = (num << max(shift,0)) // (den << max(-shift,0))
        if (hi << 64)+lo != exact or (217706*q >> 16) != q+127-shift:
            raise ValueError(f"incorrect pow5 table or exponent approximation for {q}")
    for unsigned in ("","U"):
        name = f"to{unsigned}IntNative"
        fn = decimal.split("public func "+name+"(",1)[1].split("\n    }",1)[0]
        if not all(t in fn for t in ("nativeLen = 64", "nativeLen = 32",
                                    "Int64(this.scale) <= -nativeLen")):
            raise ValueError(f"{name} cutoff changed")
    print(f"[PASS] anchors {len(sources)} files, {total} symbols, widths, guards and 651 powers of five")
    return sources


def findings(sources):
    # Only attribute a witness if the problematic expression is still present.
    power, scale = smt.source_witnesses()
    big = STD+"math/numeric/big_int.cj"
    dec = STD+"math/numeric/decimal.cj"

    def report(kind, file, at, message):
        line = sources[file].count("\n", 0, at)+1
        print(f"[FIND-{kind}] {file}:{line} {message}")

    code = sources[big]
    branch = re.search(r"if \(!isNoLessThan\(m_\.int, m_\.intArr, int, intArr\)\)", code)
    ge = re.search(r"func isNoLessThan\b[^}]+return thisInt >= thatInt", code)
    if branch and ge and "return (int, intArr)" in code[branch.end():].split("\n}",1)[0]:
        report("UNSOUND", big, branch.start(),
               f"modOption skips equality. 2^2 mod 4 gives {power}, expected 0")
    code = sources[dec]
    for needle, message in [
        ("Int64(-this._scale)", f"toString needs {-scale} trailing zeros for coefficient 1"),
        ("Int64(-formattedScale / 2)", f"sqrtWithPrecision(1) on coefficient 1 needs scale {scale//2}")]:
        hits = [m.start() for m in re.finditer(re.escape(needle), code)]
        if not hits:
            continue
        if "formattedScale" in needle:
            # Select the concrete precision=1 branch, not the expectedPre=0 branch.
            hits = [at for at in hits if ".roundWithPrecision(" in code[at:at+150]]
            if not hits:
                continue
            hits.sort(key=lambda at: ".roundWithPrecision(precision," not in code[at:at+150])
        extra = [code.count("\n",0,p)+1 for p in hits[1:]]
        suffix = f" (also lines {', '.join(map(str,extra))})" if extra else ""
        report("FP", dec, hits[0], f"{message}. Negating {scale} overflows Int32 before widening"+suffix)


def tlc(tmp, env, fault, expected=None):
    run_dir = tmp / f"tlc-{fault}"
    run_dir.mkdir()
    shutil.copyfile(HERE/(NAME+".tla"), run_dir/(NAME+".tla"))
    cfg = (HERE/(NAME+".cfg")).read_text()
    if cfg.count("Fault = 0") != 1:
        raise ValueError("expected a single baseline Fault assignment")
    (run_dir/(NAME+".cfg")).write_text(cfg.replace("Fault = 0", f"Fault = {fault}"))
    java = os.environ.get("JAVA") or (str(TLC / "jre/bin/java") if (TLC / "jre/bin/java").is_file() else shutil.which("java"))
    jar = next((p for p in (os.environ.get("TLA2TOOLS_JAR"), str(TLC / "tla2tools.jar"), "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), None)
    if not java or not jar:
        raise RuntimeError("TLC requires java and tla2tools.jar")
    cmd = [str(java), "-XX:-UsePerfData", "-XX:+UseParallelGC", "-Xmx512m",
           f"-Djava.io.tmpdir={run_dir}", f"-Duser.home={run_dir}",
           "-cp", str(jar), "tlc2.TLC", "-workers", "1",
           "-metadir", run_dir/"states", "-noGenerateSpecTE", NAME]
    run = subprocess.run(cmd, cwd=run_dir, env=env, text=True, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, timeout=120)
    out = run.stdout
    if fault:
        direction, state = expected
        if (not run.returncode or f"Invariant {direction} is violated" not in out
                or f'<<"{state[0]}",' not in out):
            raise RuntimeError(f"TLC fault {fault} expected {direction}\n{out}")
        if fault == 3 and '<<"pow", 2, 2, 4, 0, 4, 0>>' not in out:
            raise RuntimeError("unexpected power trace\n"+out)
        label = ("", "ignored cache options", "excluded upper bound", "strict modOption")[fault]
        print(f"[PASS] TLC + BFS detected {label} ({direction})")
        return
    stats = re.search(r"(\d+) states generated, (\d+) distinct states found, 0 states left",out)
    depth = re.search(r"depth of the complete state graph search is (\d+)",out)
    if run.returncode or "No error has been found" not in out or not stats or not depth:
        raise RuntimeError("TLC did not finish successfully\n"+out)
    return int(stats[1]), int(stats[2]), int(depth[1])


def main():
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdlib", type=Path, default=os.environ.get("STDLIB_ROOT") or DEFAULT,
                        help="stdlib checkout root (overrides STDLIB_ROOT)")
    root = parser.parse_args().stdlib.expanduser().resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix=".verify-", dir=HERE) as directory:
        tmp = Path(directory)
        env = dict(os.environ, TMPDIR=directory, TEMP=directory, TMP=directory, HOME=directory,
                   XDG_CACHE_HOME=directory, GIT_OPTIONAL_LOCKS="0", PYTHONDONTWRITEBYTECODE="1")
        rev = subprocess.run(["git","-C",root,"rev-parse","HEAD"], text=True, capture_output=True,
                             env=env, cwd=tmp, timeout=3).stdout.strip()
        print(f"[SOURCE] {root} HEAD {rev or 'unversioned'}")
        if rev != PIN:
            print(f"[WARN] modeled revision {PIN[:8]}, checking selected tree by anchors")
        sources = check_anchors(root)
        findings(sources)
        observed = model_bfs.bfs()
        checked = tlc(tmp,env,0)
        if observed != checked:
            raise AssertionError(f"BFS {observed} disagrees with TLC {checked}")
        print(f"[PASS] TLC + BFS Soundness, Completeness, power residue and cache ownership. "
              f"{checked[0]} generated, {checked[1]} distinct, depth {checked[2]}")
        for fault, direction in ((1,"Soundness"),(2,"Completeness"),(3,"Soundness")):
            failure = model_bfs.bfs(fault)
            if failure[0] != direction:
                raise AssertionError(f"wrong BFS violation {failure}")
            tlc(tmp,env,fault,failure)
        smt.main()
        native_checks.run(root,tmp,env)
    print(f"[PASS] suite completed in {time.monotonic()-start:.2f}s. Source findings are non-blocking.")


if __name__ == "__main__":
    main()
