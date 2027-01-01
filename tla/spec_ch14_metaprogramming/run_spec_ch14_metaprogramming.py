#!/usr/bin/env python3
"""Run the reference proofs, mutation tests and read-only compiler audit."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
import audit_cjcj
import check_spec_metaprogramming_smt as smt
from model_bfs import FAULTS, verify

HERE = Path(__file__).resolve().parent
TLC = Path(os.getenv("TLC_HOME", ".tools/tla"))
MODULE = "SpecMetaprogramming"


def check_tlc(expected_states):
    jar_env = os.environ.get("TLA2TOOLS_JAR")
    jar = next((Path(p) for p in (jar_env, TLC / "tla2tools.jar", Path("/usr/local/lib/tla2tools.jar"), Path("/usr/share/java/tla2tools.jar")) if p and Path(p).is_file()), None)
    local_java = TLC / "jre/bin/java"
    java = os.environ.get("JAVA") or (str(local_java) if local_java.is_file() else shutil.which("java"))
    if not java or not jar:
        print(f"[SKIP] TLC needs Java and tla2tools.jar. Python BFS still ran.")
        return
    config = (HERE / f"{MODULE}.cfg").read_text()
    for fault in [0, *FAULTS]:
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as directory:
            work = Path(directory)
            shutil.copyfile(HERE / f"{MODULE}.tla", work / f"{MODULE}.tla")
            (work / f"{MODULE}.cfg").write_text(config.replace("Fault = 0", f"Fault = {fault}"))
            cmd = [java, "-XX:-UsePerfData", "-XX:+UseParallelGC", "-Xmx384m",
                   "-XX:ActiveProcessorCount=2", "-XX:TieredStopAtLevel=1",
                   f"-Djava.io.tmpdir={work}", f"-Duser.home={work}", "-cp", jar, "tlc2.TLC",
                   "-noGenerateSpecTE", "-workers", "1", "-metadir", "states",
                   "-config", f"{MODULE}.cfg", f"{MODULE}.tla"]
            proc = subprocess.run(cmd, cwd=work, text=True, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=120)
            out = proc.stdout
            if fault:
                want = FAULTS[fault]
                if proc.returncode == 0 or f"Invariant {want} is violated" not in out:
                    raise RuntimeError(f"TLC mutant {fault} expected {want}\n{out}")
                print(f"[TLC] negative control {fault} detected by {want}")
            else:
                count = re.search(r"([\d,]+) distinct states found, 0 states left", out)
                if proc.returncode or "No error has been found" not in out or not count:
                    raise RuntimeError(f"TLC failed\n{out}")
                states = int(count[1].replace(",", ""))
                if states != expected_states:
                    raise RuntimeError(f"TLC found {states} states vs BFS {expected_states}")
                print(f"[TLC] {states} distinct states agree with BFS. No invariant violations.")


def main():
    started = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cjcj", type=Path, metavar="DIR",
                        default=os.environ.get("CJCJ_ROOT", "repos/cjcj"),
                        help="source checkout (overrides CJCJ_ROOT)")
    args = parser.parse_args()
    root = args.cjcj.expanduser().resolve()
    if not root.is_dir():
        parser.error(f"no such cjcj directory {root}")
    states = verify()
    smt.main()
    check_tlc(states)
    audit_cjcj.audit(root)
    print(f"[PASS] Chapter 14 reference checks in {time.monotonic()-started:.2f}s. "
          "Source findings are advisory.")


if __name__ == "__main__":
    main()
