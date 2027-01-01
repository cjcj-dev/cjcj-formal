#!/usr/bin/env python3
"""Check source bindings, formal models, mutation controls and counterexamples."""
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

import check_frontend_lltext_smt as smt
from model import CONTROLS, bfs, require

HERE = Path(__file__).resolve().parent
NAME = "FrontendLltext"
CACHE = Path(os.getenv("TLC_HOME", ".tools/tla"))


def sources(root):
    doc = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    require(doc["repo"] == "cjcj" and doc["suite"] == "tla/compiler_frontend_lltext", "suite identity")
    total = 0
    files = {}
    for entry in doc["anchors"]:
        path = Path(entry["file"])
        require(entry["repo"] == "cjcj" and entry["model"] == NAME and entry["symbols"], path)
        code = (root / path).read_text(encoding="utf-8")
        for sym in entry["symbols"]:
            decl = rf"^\s*(?:(?:public|private|protected|open|override|static)\s+)*(?:func|class|enum|interface|let|const)\s+{re.escape(sym)}\b"
            require(re.search(decl, code, re.M), f"{path}: missing declaration {sym}")
            total += 1
        for pat in entry.get("patterns", []):
            require(re.search(pat, code), f"{path}: source drift at {pat}")
        require(path.stem not in files, path)
        files[path.stem] = (path, code)
    print(f"[PASS] {total} declarations across {len(files)} files in {root}")
    return files


def tlc_tools():
    java = os.getenv("JAVA") or str(CACHE / "jre/bin/java")
    if not shutil.which(java):
        java = shutil.which("java") or shutil.which(str(Path(os.getenv("JAVA_HOME", "/")) / "bin/java"))
    jar = os.getenv("TLA2TOOLS_JAR")
    paths = [Path(jar)] if jar else [CACHE / "tla2tools.jar", HERE / "tla2tools.jar",
                                      Path("/usr/local/lib/tla2tools.jar"),
                                      Path("/usr/share/java/tla2tools.jar")]
    tools = next((p.resolve() for p in paths if p.is_file()), None)
    if java and tools:
        return [str(Path(shutil.which(java)).resolve()), "-Xmx384m", "-XX:+UseParallelGC",
                "-cp", str(tools), "tlc2.TLC"]
    if jar:
        raise RuntimeError("TLA2TOOLS_JAR requested but no usable Java and jar pair")
    if shutil.which("tlc"):
        return [shutil.which("tlc")]


def check_tlc(count, deadline):
    cmd = tlc_tools()
    if not cmd:
        print("[SKIP] TLC unavailable, BFS and SMT remain mandatory")
        return
    config = (HERE / f"{NAME}.cfg").read_text()
    require(config.count('"none"') == 1, "missing fault parameter")
    for fault in ["none", *CONTROLS]:
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as tmp:
            shutil.copyfile(HERE / f"{NAME}.tla", Path(tmp, f"{NAME}.tla"))
            Path(tmp, f"{NAME}.cfg").write_text(config.replace('"none"', f'"{fault}"'))
            opts = f'-XX:-UsePerfData -Djava.io.tmpdir="{tmp}" -Duser.home="{tmp}"'
            env = dict(os.environ, HOME=tmp, TMPDIR=tmp, JAVA_TOOL_OPTIONS=opts)
            proc = subprocess.run([*cmd, "-workers", "1", "-metadir", "states", NAME],
                                  cwd=tmp, env=env, text=True, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=deadline-time.monotonic())
        log = proc.stdout
        if fault == "none":
            states = re.search(r"([\d,]+) distinct states found, 0 states left", log)
            require(proc.returncode == 0 and "No error has been found" in log and states
                    and int(states[1].replace(",", "")) == count, log)
            print(f"[PASS] TLC agrees with BFS on {count} distinct states")
        else:
            inv = CONTROLS[fault]
            require(proc.returncode != 0 and f"Invariant {inv} is violated" in log, log)
            print(f"[NEG] TLC {fault} violates {inv}")


def main():
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cjcj", type=Path,
                        default=os.environ.get("CJCJ_ROOT", "repos/cjcj"),
                        help="read-only compiler root (overrides CJCJ_ROOT)")
    args = parser.parse_args()
    files = sources(args.cjcj.resolve())
    from source_checks import pipeline, printer, findings
    stages = pipeline(files)
    count = bfs(stages)
    for fault in CONTROLS:
        bfs(stages, fault)
    smt.main()
    printer(files)
    issues = findings(files)
    check_tlc(count, start + 180)
    print(f"[PASS] FrontendLltext in {time.monotonic()-start:.2f}s, {issues} non-blocking findings")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"[FAIL] {exc}")
