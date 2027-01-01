"""Discover TLC and check a model in an isolated working directory."""
import os
import shutil
import subprocess
import tempfile
from enum import Enum
from pathlib import Path


class Status(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    SKIP = "SKIP"


def find_java_jar():
    """Resolve inputs before a runner changes to its isolated model directory."""
    java = shutil.which(os.environ.get("JAVA") or "java")
    jars = [os.getenv("TLC_JAR"), os.getenv("TLA2TOOLS_JAR")]
    if home := os.getenv("TLC_HOME"):
        java = java or shutil.which(str(Path(home) / "jre/bin/java"))
        if not any(jars):
            jars.append(Path(home) / "tla2tools.jar")
    for jar in jars:
        if java and jar and Path(jar).is_file():
            return str(Path(java).resolve()), Path(jar).resolve()
    return None, None


def find_tlc():
    if tlc := shutil.which("tlc"):
        return [str(Path(tlc).absolute())]
    java, jar = find_java_jar()
    if java:
        return [java, "-XX:+UseParallelGC", "-cp", str(jar), "tlc2.TLC"]
    return None


def check_tlc(model: Path, required: bool, timeout=600, workers="auto") -> Status:
    cfg = model.with_suffix(".cfg")
    if not model.is_file() or not cfg.is_file():
        print(f"[FAIL] TLC: missing model or configuration for {model}")
        return Status.FAIL
    command = find_tlc()
    if not command:
        status = Status.FAIL if required or os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") else Status.SKIP
        print(f"[{status.value}] TLC {model.name}: need tlc or java and TLC_JAR/TLA2TOOLS_JAR")
        return status
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for sibling in model.parent.glob("*.tla"):
                shutil.copy(sibling, tmp)
            shutil.copy(cfg, tmp)
            result = subprocess.run(
                [*command, "-workers", workers, "-metadir", "meta", "-config", cfg.name, model.stem],
                cwd=tmp, text=True, capture_output=True, timeout=timeout,
            )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"[FAIL] TLC {model.name}: {exc}")
        return Status.FAIL
    if result.returncode or "No error has been found" not in result.stdout:
        print(f"[FAIL] TLC {model.name}: exit={result.returncode}\n{result.stdout[-2000:]}{result.stderr}")
        return Status.FAIL
    print(f"[PASS] TLC {model.name}", flush=True)
    return Status.PASS
