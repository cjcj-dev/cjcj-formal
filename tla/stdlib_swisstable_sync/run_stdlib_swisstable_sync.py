#!/usr/bin/env python3
"""Run the executable models and Z3, then cross-check BFS counts with real TLC."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

sys.dont_write_bytecode = True
import bfs_models

HERE = Path(__file__).resolve().parent
CONTROLS = {
    "SwissTableHashMap": {
        "ShiftOnErase": "ProbeReachable",
        "RebaseCurrent": "ResizeSafety",
        "HonorVisited": "EntryView",
    },
    "StdSyncPrimitives": {
        "RestoreDepth": "MonitorDepth",
        "WriterGuard": "RWExclusion",
        "ClampRelease": "PermitBounds",
    },
}


def tlc_tools():
    # Standard verify_all.py locations, plus the local unpacked JRE/jar pair.
    jar = os.environ.get("TLA2TOOLS_JAR")
    candidates = [Path(jar)] if jar else [
        HERE / "tla2tools.jar", HERE.parent / "existing/tla2tools.jar",
        HERE.parents[1] / "tla2tools.jar", Path("/usr/local/lib/tla2tools.jar"),
        Path("/usr/share/java/tla2tools.jar"), Path("/opt/tla2tools.jar"),
        Path(os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar"),
    ]
    path = next((p.resolve() for p in candidates if p.is_file()), None)
    if path is None:
        if jar:
            raise FileNotFoundError(jar)
        return None
    java = os.environ.get("JAVA") or shutil.which("java")
    if not java:
        java = next((str(p) for p in (
            Path(os.environ.get("JAVA_HOME", "/usr/lib/jvm/default-java")) / "bin/java",
            path.parent / "jre/bin/java", Path((os.getenv("JAVA") or shutil.which("java") or "java")),
        ) if os.access(p, os.X_OK)), None)
    if not java or not shutil.which(java):
        raise RuntimeError(f"Found {path} but no Java runtime. Set JAVA.")
    return str(Path(shutil.which(java)).resolve()), str(path)


def tlc(tools, module, count, mutant=None, expected=None):
    java, jar = tools
    cfg = (HERE / f"{module}.cfg").read_text()
    if mutant:
        cfg, changes = re.subn(rf"\b{mutant}\s*=\s*TRUE\b", f"{mutant} = FALSE", cfg)
        if changes != 1:
            raise RuntimeError(f"Missing control switch {mutant}")
    # Contain SANY's extracted standard modules, TLC traces and JVM preferences.
    with TemporaryDirectory(dir=HERE) as tmp:
        shutil.copyfile(HERE / f"{module}.tla", Path(tmp, f"{module}.tla"))
        Path(tmp, f"{module}.cfg").write_text(cfg)
        cmd = [java, "-XX:-UsePerfData", "-XX:+UseParallelGC", "-Xmx512m",
               f"-Djava.io.tmpdir={tmp}", f"-Duser.home={tmp}", "-cp", jar, "tlc2.TLC",
               "-workers", "1", "-metadir", "meta", module]
        p = subprocess.run(cmd, cwd=tmp, env=dict(os.environ, HOME=tmp, TMPDIR=tmp),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, timeout=120)
    if mutant:
        ok = p.returncode == 12 and f"Invariant {expected} is violated" in p.stdout
        label = f"control {mutant}=FALSE violates {expected}"
    else:
        totals = re.findall(r"([\d,]+) distinct states found", p.stdout)
        ok = (p.returncode == 0 and "No error has been found" in p.stdout
              and totals and int(totals[-1].replace(",", "")) == count)
        label = f"{count} distinct states (matches BFS)"
    if not ok:
        raise RuntimeError(f"TLC {module} expected {label}, exit {p.returncode}\n{p.stdout}")
    print(f"[PASS] TLC {module} {label}", flush=True)


def main():
    start = monotonic()
    counts = bfs_models.run()
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", str(HERE / "check_swisstable_smt.py")],
                   cwd=HERE, check=True)
    tools = tlc_tools()
    if tools:
        for module, count in counts.items():
            tlc(tools, module, count)
            for mutant, expected in CONTROLS[module].items():
                tlc(tools, module, count, mutant, expected)
    else:
        print("[SKIP] TLC unavailable. Set TLA2TOOLS_JAR to enable it.")
    print(f"[PASS] stdlib_swisstable_sync in {monotonic()-start:.2f}s")


if __name__ == "__main__":
    main()
