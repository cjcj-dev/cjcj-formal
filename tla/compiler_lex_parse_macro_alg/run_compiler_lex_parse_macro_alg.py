#!/usr/bin/env python3
"""Run from any directory. All temporary model-checking files stay in this suite."""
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
import check_lex_parse_macro_smt as smt
import frontend_checks as checks
import recovery

HERE = Path(__file__).resolve().parent
MODEL = "LexParseRecovery"


def anchors():
    data = json.loads((HERE / "anchors.json").read_text())
    checks.check(data["suite"] == "tla/compiler_lex_parse_macro_alg" and data["anchors"], data)
    total = 0
    for entry in data["anchors"]:
        path = entry["file"]
        checks.check(entry["repo"] == "cjcj" and entry["symbols"], path)
        text = (smt.ROOT / path).read_text(encoding="utf-8")
        for name in entry["symbols"]:
            decl = rf"\b(?:func|let|class)\s+{re.escape(name)}\b"
            checks.check(re.search(decl, text), f"{path} missing declaration {name}")
            total += 1
        for pattern in entry.get("patterns", []):
            checks.check(re.search(pattern, text), f"{path} changed {pattern}")
    print(f"[PASS] {total} cjcj declarations across {len(data['anchors'])} anchors")


def tlc_command():
    java = os.getenv("JAVA") or shutil.which("java")
    if not java and os.getenv("JAVA_HOME"):
        java = str(Path(os.environ["JAVA_HOME"]) / "bin/java")
    jar = os.getenv("TLA2TOOLS_JAR")
    jars = [Path(jar)] if jar else [
        HERE / "tla2tools.jar", HERE.parents[1] / "tla2tools.jar",
        Path("/usr/share/java/tla2tools.jar"), Path("/usr/local/lib/tla2tools.jar"),
        Path("/opt/tla2tools.jar")]
    # Shared read-only tool cache also used by neighboring algorithm suites.
    cache = Path(os.getenv("TLC_HOME", ".tools/tla"))
    if (cache.is_dir() and not cache.is_symlink() and cache.stat().st_uid == os.getuid()
            and not cache.stat().st_mode & 0o022):
        if not java and os.access(cache / "jre/bin/java", os.X_OK):
            java = str(cache / "jre/bin/java")
        if not jar:
            jars.append(cache / "tla2tools.jar")
    found = next((p.resolve() for p in jars if p.is_file()), None)
    if java and found:
        return [shutil.which(java) or java, "-XX:+UseParallelGC", "-Xmx512m",
                "-cp", str(found), "tlc2.TLC"]
    if jar:
        raise RuntimeError("TLA2TOOLS_JAR requires a readable jar and Java")
    launcher = shutil.which("tlc")
    return [launcher] if launcher else None


def tlc(cmd, cfg, states, fault, deadline):
    with TemporaryDirectory(dir=HERE) as tmp:
        shutil.copyfile(HERE / f"{MODEL}.tla", Path(tmp, f"{MODEL}.tla"))
        Path(tmp, f"{MODEL}.cfg").write_text(cfg.replace('"none"', f'"{fault}"'))
        opts = f"-XX:-UsePerfData -Djava.io.tmpdir={tmp} -Duser.home={tmp}"
        env = dict(os.environ, HOME=tmp, TMPDIR=tmp, JAVA_TOOL_OPTIONS=opts)
        run = subprocess.run([*cmd, "-workers", "1", "-metadir", "meta", MODEL],
                             cwd=tmp, env=env, timeout=deadline - monotonic(),
                             text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = run.stdout
    if fault != "none":
        checks.check(run.returncode and "Invariant Safety is violated" in log,
                     f"missing TLC counterexample for {fault}\n{log}")
        print(f"[NEG] TLC caught {fault}")
        return
    count = re.search(r"([\d,]+) distinct states found, 0 states left", log)
    checks.check(run.returncode == 0 and "No error has been found" in log and count
                 and int(count[1].replace(",", "")) == states, log)
    print(f"[PASS] TLC agrees with BFS on {states} distinct states")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cjcj", type=Path, default=None)
    args = ap.parse_args()
    if args.cjcj is not None:
        smt.ROOT = args.cjcj.resolve()
    start = monotonic()
    deadline = start + 180
    anchors()
    cfg = (HERE / f"{MODEL}.cfg").read_text()
    limit = int(re.search(r"Limit\s*=\s*(\d+)", cfg)[1])
    states = recovery.bfs(limit)
    for fault in recovery.FAULTS:
        recovery.bfs(limit, fault)
    checks.lexical_checks()
    checks.comment_checks()
    checks.parser_checks()
    checks.quote_checks()
    checks.formatter_checks()
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", "check_lex_parse_macro_smt.py"], cwd=HERE,
                   env=dict(os.environ, CJCJ_ROOT=str(smt.ROOT.resolve()), TMPDIR=str(HERE)),
                   timeout=deadline - monotonic(), check=True)
    cmd = tlc_command()
    if cmd:
        for fault in ("none", *recovery.FAULTS):
            tlc(cmd, cfg, states, fault, deadline)
    else:
        print("[SKIP] TLC unavailable. Use tlc or set JAVA and TLA2TOOLS_JAR.")
    print(f"[PASS] compiler_lex_parse_macro_alg in {monotonic() - start:.2f}s")


if __name__ == "__main__":
    main()
