#!/usr/bin/env python3
"""Run all source checks, graph searches, TLC mutations and SMT obligations."""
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
HERE = Path(__file__).resolve().parent
DEFAULT = Path("/root/cj_build/wt_010_stdlib")
PREFIX = "stdlib/libs/std/"
os.environ["TMPDIR"] = str(HERE)

import bfs_convert_reflect_rt as bfs
from bfs_convert_reflect_rt import check
import check_convert_reflect_rt_smt as smt


def sources(root):
    entries = json.loads((HERE/"anchors.json").read_text())["anchors"]
    files = {}
    total = 0
    for entry in entries:
        path = entry["file"]
        check(entry["repo"] == "cangjie-runtime" and path.startswith(PREFIX), path)
        source = (root/path).read_text(encoding="utf-8")
        files[path[len(PREFIX):]] = source
        for symbol in entry["symbols"]:
            check(re.search(r"\b"+re.escape(symbol)+r"\b", source), f"{path}: missing {symbol}")
            total += 1
        for pattern in entry.get("patterns", []):
            check(re.search(pattern, source), f"{path}: source drift at {pattern}")
    print(f"[PASS] {len(files)} source files, {total} symbols under {root}")
    return files


def tlc(expected):
    bundle = Path("/tmp/npt_tlc_dl")
    java = bundle/"jre/bin/java"
    if not java.is_file():
        java = shutil.which("java")
    jar = bundle/"tla2tools.jar"
    if not java or not jar.is_file():
        print("[SKIP] TLC needs Java and /tmp/npt_tlc_dl/tla2tools.jar")
        return
    name = "ConvertReflectRt"
    cfg = (HERE/f"{name}.cfg").read_text()
    check(cfg.count("Fault = 0") == 1, "missing Fault switch")
    for fault in range(9):
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as temp:
            work = Path(temp)
            shutil.copyfile(HERE/f"{name}.tla", work/f"{name}.tla")
            (work/f"{name}.cfg").write_text(cfg.replace("Fault = 0", f"Fault = {fault}"))
            cmd = [str(java), "-XX:-UsePerfData", "-XX:+UseParallelGC", "-Xmx384m",
                   f"-Djava.io.tmpdir={work}", f"-Duser.home={work}", "-cp", str(jar),
                   "tlc2.TLC", "-workers", "1", "-cleanup", "-fp", "0", name]
            result = subprocess.run(cmd, cwd=work, env=dict(os.environ, HOME=temp, TMPDIR=temp),
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    timeout=120, text=True)
            out = result.stdout
            if fault:
                check(result.returncode != 0 and "Invariant Safety is violated" in out, out)
                print(f"[NEG] TLC fault {fault} violated Safety")
            else:
                check(result.returncode == 0 and "No error has been found" in out, out)
                counts = re.search(r"(\d+) states generated, (\d+) distinct states found, 0 states left", out)
                check(counts and tuple(map(int, counts.groups()[::-1])) == expected, out)
                print(f"[PASS] TLC matches BFS: {expected[0]} distinct, {expected[1]} generated")


def main():
    from source_checks import run
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdlib", type=Path, default=os.getenv("STDLIB_ROOT") or DEFAULT,
                        help="cangjie-runtime checkout (default STDLIB_ROOT or %(default)s)")
    root = parser.parse_args().stdlib.expanduser().resolve()
    if (root/"libs/std").is_dir() and root.name == "stdlib":
        root = root.parent
    files = sources(root)
    findings = run(files)
    expected = bfs.run()
    smt.main()
    tlc(expected)
    print(f"[PASS] suite complete in {time.monotonic()-start:.2f}s, {findings} non-blocking findings")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, subprocess.TimeoutExpired) as error:
        sys.exit(f"[FAIL] {error}")
