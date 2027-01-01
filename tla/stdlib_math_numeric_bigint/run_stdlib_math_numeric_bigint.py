#!/usr/bin/env python3
"""Run the finite models, boundary probes, SMT proofs and optional TLC.

Requires Python 3 and z3-solver. TLC uses TLA2TOOLS_JAR and Java or a tlc
launcher. Set STDLIB_ROOT to check anchors against a different checkout.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

sys.dont_write_bytecode = True
import bfs_stdlib_math_numeric_bigint as bfs
import numeric_boundaries

HERE = Path(__file__).resolve().parent
MODEL = "BigIntDecimalOps"


def anchors(stdlib_arg=None):
    root = Path(stdlib_arg or os.environ.get("STDLIB_ROOT", HERE.parents[2] / "cjcj-std"))
    if not root.is_dir() and not stdlib_arg and "STDLIB_ROOT" not in os.environ:
        print("[SKIP] No sibling stdlib checkout for source anchors")
        return
    manifest = json.loads((HERE / "anchors.json").read_text())
    if manifest["repo"] != "stdlib" or not manifest["anchors"]:
        raise ValueError("Invalid stdlib manifest")
    for entry in manifest["anchors"]:
        path = root / entry["file"]
        text = path.read_text()
        patterns = [rf"\b{re.escape(s)}\b" for s in entry["symbols"]]
        for pattern in patterns + entry.get("patterns", []):
            if not re.search(pattern, text):
                raise AssertionError(f"{path} missing {pattern}")
        if path.name == "float_pow5_table.cj":
            for name, size in (("POW5_HI", 651), ("POW5_LO", 651), ("POW10_EXACT", 23)):
                array = text.split(f"FLOAT_{name}:", 1)[1].split("[", 1)[1].split("]", 1)[0]
                if len([v for v in array.split(",") if v.strip()]) != size:
                    raise AssertionError(f"{name} length changed")
    print(f"[ANCHOR] {len(manifest['anchors'])} stdlib files checked")


def tlc_command():
    jar = os.environ.get("TLA2TOOLS_JAR")
    java = os.environ.get("JAVA") or shutil.which("java")
    if not java and os.environ.get("JAVA_HOME"):
        java = str(Path(os.environ["JAVA_HOME"]) / "bin/java")
    # Read-only fallback for local checkouts with unpacked TLC and JRE.
    cache = Path(os.getenv("TLC_HOME", ".tools/tla"))
    local = cache.is_dir() and not cache.is_symlink() and cache.stat().st_uid == os.getuid()
    if not java and local and os.access(cache / "jre/bin/java", os.X_OK):
        java = str(cache / "jre/bin/java")
    jars = [Path(jar)] if jar else [
        HERE / "tla2tools.jar", HERE.parent / "existing/tla2tools.jar",
        HERE.parents[1] / "tla2tools.jar", Path("/usr/local/lib/tla2tools.jar"),
        Path("/usr/share/java/tla2tools.jar"), Path("/opt/tla2tools.jar")]
    if local and not jar:
        jars.append(cache / "tla2tools.jar")
    path = next((p.resolve() for p in jars if p.is_file()), None)
    if jar and not path:
        raise FileNotFoundError(jar)
    if java and path:
        return [java, "-XX:+UseParallelGC", "-Xmx512m", "-cp", str(path), "tlc2.TLC"]
    launcher = shutil.which("tlc")
    return [launcher] if launcher else None


def check_tlc(cmd, states, mutant, timeout):
    config = (HERE / f"{MODEL}.cfg").read_text()
    if mutant:
        config = config.replace('"none"', '"skipCorrection"')
    with TemporaryDirectory(dir=HERE) as tmp:
        shutil.copyfile(HERE / f"{MODEL}.tla", Path(tmp, f"{MODEL}.tla"))
        Path(tmp, f"{MODEL}.cfg").write_text(config)
        opts = f"-XX:-UsePerfData -Djava.io.tmpdir={tmp} -Duser.home={tmp}"
        env = dict(os.environ, HOME=tmp, TMPDIR=tmp, JAVA_TOOL_OPTIONS=opts)
        result = subprocess.run([*cmd, "-workers", "1", "-metadir", "meta", MODEL],
                                cwd=tmp, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, timeout=timeout)
    log = result.stdout
    if mutant:
        if result.returncode == 0 or "Invariant Safety is violated" not in log:
            raise AssertionError(f"TLC missed skipCorrection or failed unexpectedly\n{log}")
        print("[NEG] TLC detected skipCorrection")
    else:
        count = re.search(r"(\d+) distinct states found", log)
        if (result.returncode or "No error has been found" not in log or
                not count or int(count[1]) != states):
            raise AssertionError(f"TLC failure or BFS disagreement, expected {states}\n{log}")
        print(f"[TLC] Safety holds in {states} distinct states, matching BFS")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stdlib", type=Path, default=None)
    args = ap.parse_args()
    start = monotonic()
    anchors(args.stdlib)
    total = bfs.main()
    numeric_boundaries.main()
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", "check_math_numeric_smt.py"], cwd=HERE,
                   timeout=120, check=True)
    cmd = tlc_command()
    if cmd:
        for mutant in (False, True):
            check_tlc(cmd, total, mutant, timeout=max(30, 180-(monotonic()-start)))
    else:
        print("[SKIP] TLC unavailable")
    print(f"[PASS] stdlib_math_numeric_bigint in {monotonic()-start:.2f}s")


if __name__ == "__main__":
    main()
