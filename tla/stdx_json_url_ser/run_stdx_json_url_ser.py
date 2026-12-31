#!/usr/bin/env python3
"""Run from any directory. No source checkout, compiler, or network required."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from data_model_contracts import check_models
from json_contracts import check_json
from url_contracts import check_url

HERE = Path(__file__).resolve().parent


def bound(model, name):
    config = (HERE / f"{model}.cfg").read_text()
    return int(re.search(rf"\b{name}\s*=\s*(\d+)", config)[1])


def tlc_command():
    tools = HERE / ".tools"
    local = tools / "jdk4py/java-runtime/bin/java"
    java = os.getenv("JAVA") or (str(local) if local.exists() else shutil.which("java"))
    if os.getenv("TLA2TOOLS_JAR"):
        jar = Path(os.environ["TLA2TOOLS_JAR"]).resolve()
        if not java or not jar.is_file():
            raise RuntimeError("TLA2TOOLS_JAR requires a readable jar and Java")
    else:
        locations = (tools, HERE, HERE.parent / "existing", HERE.parents[1],
                     Path("/usr/local/lib"), Path("/usr/share/java"), Path("/opt"), Path("/tmp"))
        jar = next((p / "tla2tools.jar" for p in locations if (p / "tla2tools.jar").is_file()), None)
    if java and jar:
        return [java, "-Xmx512m", "-XX:+UseParallelGC", "-cp", str(jar), "tlc2.TLC"]
    if exe := shutil.which("tlc"):
        return [exe]
    return None


def tlc_run(cmd, model, work, env, start):
    return subprocess.run(cmd + ["-workers", "1", "-config", model + ".cfg", model],
                          cwd=work, env=env, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=max(30, 180 - (time.monotonic()-start)))


def tlc(counts, start):
    cmd = tlc_command()
    if not cmd:
        print("[SKIP] TLC unavailable. Supply tlc or Java and TLA2TOOLS_JAR.")
        return
    for model, expected in counts.items():
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as work:
            for ext in (".tla", ".cfg"):
                shutil.copyfile(HERE / (model + ext), Path(work) / (model + ext))
            flags = (f"-XX:-UsePerfData -Djava.io.tmpdir={work} -Duser.home={work} "
                     "-Duser.language=en -Duser.country=US")
            env = dict(os.environ, TMPDIR=work, HOME=work,
                       JAVA_TOOL_OPTIONS=os.environ.get("JAVA_TOOL_OPTIONS", "") + " " + flags)
            result = tlc_run(cmd, model, work, env, start)
            found = re.search(r"([\d,]+) distinct states found", result.stdout)
            if result.returncode or not found or "No error has been found" not in result.stdout:
                raise RuntimeError(f"TLC {model} failed\n{result.stdout}")
            actual = int(found[1].replace(",", ""))
            if actual != expected:
                raise AssertionError(f"{model} TLC {actual} vs BFS {expected}")
            print(f"[PASS] TLC {model} agrees with BFS on {actual} states")

            # Enable one fault only in the disposable copy. A parser error,
            # timeout or unrelated invariant failure cannot pass this check.
            switch, invariant = {"JsonStreamState": ("AllowUnnamed", "PeekOK"),
                                 "UrlNormalizeModel": ("LeakParent", "Normal")}[model]
            cfg = Path(work) / (model + ".cfg")
            cfg.write_text(cfg.read_text().replace(f"{switch} = FALSE", f"{switch} = TRUE"))
            negative = tlc_run(cmd, model, work, env, start)
            if not negative.returncode or f"Invariant {invariant} is violated" not in negative.stdout:
                raise RuntimeError(f"TLC missed {switch} or failed unexpectedly\n{negative.stdout}")
            print(f"[NEG] TLC {switch} violates {invariant}")


def main():
    start = time.monotonic()
    counts = {"JsonStreamState": check_json(bound("JsonStreamState", "Limit")),
              "UrlNormalizeModel": check_url(bound("UrlNormalizeModel", "Bound"))}
    check_models()
    print("[RUN] Z3 counterexample checks", flush=True)
    subprocess.run([sys.executable, "-B", str(HERE / "check_json_url_smt.py")],
                   cwd=HERE, check=True, timeout=120)
    tlc(counts, start)
    print(f"[PASS] stdx_json_url_ser in {time.monotonic()-start:.2f}s")


if __name__ == "__main__":
    main()
