#!/usr/bin/env python3
"""Run from any directory. Requires Z3. Uses TLC when installed."""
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
import algebra
import bfs_stream

HERE = Path(__file__).resolve().parent
MODEL = "BufferedStreamSeek"


def anchors(stdlib_arg=None):
    root = Path(stdlib_arg or os.getenv("STDLIB_ROOT", HERE.parents[2] / "cjcj-std"))
    if not root.is_dir() and not stdlib_arg and "STDLIB_ROOT" not in os.environ:
        print("[SKIP] stdlib checkout unavailable for anchor checks")
        return
    manifest = json.loads((HERE / "anchors.json").read_text())
    if manifest["repo"] != "stdlib" or not manifest["anchors"]:
        raise ValueError("expected stdlib anchors")
    for item in manifest["anchors"]:
        path = root / item["file"]
        source = path.read_text(encoding="utf-8")
        patterns = [rf"\b{re.escape(name)}\b" for name in item["symbols"]]
        for pattern in patterns + item.get("patterns", []):
            if not re.search(pattern, source):
                raise AssertionError(f"{path} missing {pattern}")
        if path.name == "constants.cj":
            for name, values in (("DAYS_BEFORE", algebra.BEFORE), ("DAYS_OF_MONTH", algebra.MONTH)):
                if f"{name}: Array<Int64> = {list(values)}" not in source:
                    raise AssertionError(f"{path} changed {name}")
    print(f"[PASS] {len(manifest['anchors'])} stdlib source anchors")


def tlc_command():
    java = os.getenv("JAVA") or shutil.which("java")
    if not java and os.getenv("JAVA_HOME"):
        java = str(Path(os.environ["JAVA_HOME"]) / "bin/java")
    # Same read-only tool cache as stdlib_math_numeric_bigint on this host.
    cache = Path(os.getenv("TLC_HOME", ".tools/tla"))
    cached = (cache.is_dir() and not cache.is_symlink()
              and cache.stat().st_uid == os.getuid() and not cache.stat().st_mode & 0o022)
    if not java and cached and os.access(cache / "jre/bin/java", os.X_OK):
        java = str(cache / "jre/bin/java")
    jar = os.getenv("TLA2TOOLS_JAR")
    jars = [Path(jar)] if jar else [
        HERE / "tla2tools.jar",
        HERE.parent / "existing/tla2tools.jar", HERE.parents[1] / "tla2tools.jar",
        Path("/usr/local/lib/tla2tools.jar"), Path("/usr/share/java/tla2tools.jar"),
        Path("/opt/tla2tools.jar")]
    if cached and not jar:
        jars.append(cache / "tla2tools.jar")
    path = next((p.resolve() for p in jars if p.is_file()), None)
    if java and path:
        return [shutil.which(java) or java, "-XX:+UseParallelGC", "-Xmx512m",
                "-cp", str(path), "tlc2.TLC"]
    if jar:
        raise RuntimeError("TLA2TOOLS_JAR requires a readable jar and Java")
    launcher = shutil.which("tlc")
    return [launcher] if launcher else None


def tlc(cmd, states, deadline, fault="none"):
    # TLC metadata, trace modules, preferences and JVM temporaries stay here.
    with TemporaryDirectory(dir=HERE) as tmp:
        shutil.copyfile(HERE / f"{MODEL}.tla", Path(tmp, f"{MODEL}.tla"))
        cfg = (HERE / f"{MODEL}.cfg").read_text()
        Path(tmp, f"{MODEL}.cfg").write_text(cfg.replace('"none"', f'"{fault}"'))
        opts = f"-XX:-UsePerfData -Djava.io.tmpdir={tmp} -Duser.home={tmp}"
        env = dict(os.environ, TMPDIR=tmp, HOME=tmp, JAVA_TOOL_OPTIONS=opts)
        proc = subprocess.run([*cmd, "-workers", "1", "-metadir", "meta", MODEL],
                              cwd=tmp, env=env, timeout=deadline - monotonic(),
                              text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = proc.stdout
    if fault != "none":
        if not proc.returncode or "Invariant Safety is violated" not in log:
            raise AssertionError(f"expected TLC counterexample for {fault}\n{log}")
        print(f"[NEG] TLC caught {fault}")
        return
    count = re.search(r"([\d,]+) distinct states found", log)
    if (proc.returncode or "No error has been found" not in log or
            not count or int(count[1].replace(",", "")) != states):
        raise AssertionError(f"TLC failed or disagrees with BFS ({states} states)\n{log}")
    print(f"[PASS] TLC and Python BFS agree on {states} distinct states")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stdlib", type=Path, default=None)
    args = ap.parse_args()
    start = monotonic()
    deadline = start + 180
    anchors(args.stdlib)
    states = bfs_stream.main()
    algebra.calendar()
    algebra.paths()
    algebra.windows_paths()
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", "check_time_path_smt.py"], cwd=HERE,
                   timeout=deadline - monotonic(), check=True)
    cmd = tlc_command()
    if cmd:
        for fault in ("none", "omitUnread", "stale", "skipFlush", "moveEnd", "skipPart"):
            tlc(cmd, states, deadline, fault)
    else:
        print("[SKIP] TLC unavailable. Use tlc or set JAVA and TLA2TOOLS_JAR.")
    print(f"[PASS] stdlib_time_io_fs_alg in {monotonic() - start:.2f}s")


if __name__ == "__main__":
    main()
