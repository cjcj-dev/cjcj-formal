#!/usr/bin/env python3
"""Source-anchored, pure algorithm checks. Never builds or invokes the tools."""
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
from collections import deque

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
DEFAULT = "/tmp/neon_formal_wave15/_tools_src"


class Suite:
    def __init__(self, root):
        data = json.loads((HERE / "anchors.json").read_text())
        self.sources = {}
        self.controls = self.findings = self.states = 0
        if data["repo"] != "tools" or data["suite"] != "tla/tools_fmt_lint_cov_prof":
            raise ValueError("wrong anchors manifest")
        for entry in data["anchors"]:
            file = entry["file"]
            source = (root / file).read_text(encoding="utf-8")
            self.sources[file] = source
            for name in entry["symbols"]:
                if not re.search(r"\b" + re.escape(name) + r"\b", source):
                    raise ValueError(f"missing {name} in {file}")
            for pattern in entry.get("patterns", []):
                if not re.search(pattern, source):
                    raise ValueError(f"missing /{pattern}/ in {file}")
        print(f"[PASS] {len(self.sources)} anchored files under {root}")

    def find(self, file, fragment, witness):
        path = "packages/" + file
        source = self.sources[path]
        if source.count(fragment) != 1:
            raise ValueError(f"ambiguous or stale finding anchor {path} {fragment!r}")
        line = source.count("\n", 0, source.index(fragment)) + 1
        self.findings += 1
        print(f"[FIND] {path}:{line} {witness}")

    @staticmethod
    def require(condition, case):
        if not condition:
            raise AssertionError(case)

    def negative(self, name, expected, baseline, mutant):
        self.require(baseline == expected, (name, "invalid baseline", expected, baseline))
        self.require(mutant != expected, (name, "survived"))
        self.controls += 1
        print(f"[NEG] detected {name}")

    def bfs(self, name, seeds, successors, invariant):
        seen = set(seeds)
        queue = deque(seen)
        transitions = 0
        while queue:
            state = queue.popleft()
            self.require(invariant(state), (name, state))
            for nxt in successors(state):
                transitions += 1
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        self.require(transitions > 0, (name, "vacuous BFS"))
        self.states += len(seen)
        print(f"[BFS] {name} {len(seen)} states, {transitions} transitions")


def tlc():
    local = Path("/tmp/npt_tlc_dl")
    java = os.getenv("JAVA") or shutil.which("java")
    if not java and (local / "jre/bin/java").is_file():
        java = str(local / "jre/bin/java")
    jars = [os.getenv("TLA2TOOLS_JAR"), HERE / "tla2tools.jar",
            Path("/usr/share/java/tla2tools.jar"), local / "tla2tools.jar"]
    jar = next((Path(j).resolve() for j in jars if j and Path(j).is_file()), None)
    if not (java and jar):
        print("[SKIP] TLC requires java and tla2tools.jar")
        return
    for mutate in (False, True):
        run_tlc(java, jar, mutate)


def run_tlc(java, jar, mutate):
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        for ext in ("tla", "cfg"):
            shutil.copyfile(HERE / f"ToolsPipelineModel.{ext}", Path(temp) / f"ToolsPipelineModel.{ext}")
        if mutate:
            model = Path(temp) / "ToolsPipelineModel.tla"
            text = model.read_text()
            defect = "!.root = @+w"
            if text.count(defect) != 1:
                raise ValueError("missing TLC mutation site")
            model.write_text(text.replace(defect, "!.root = @+1"))
        cmd = [shutil.which(java) or str(Path(java).resolve()), "-XX:-UsePerfData", "-XX:+UseParallelGC",
               "-Xmx512m", "-Djava.io.tmpdir=" + temp, "-Duser.home=" + temp,
               "-cp", str(jar), "tlc2.TLC", "-workers", "1", "-metadir", "states",
               "-config", "ToolsPipelineModel.cfg", "ToolsPipelineModel.tla"]
        result = subprocess.run(cmd, cwd=temp, env=dict(os.environ, HOME=temp, TMPDIR=temp),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
        if mutate:
            if not result.returncode or "Invariant FlameOK is violated" not in result.stdout:
                raise RuntimeError("TLC mutation missed or unexpected failure\n" + result.stdout)
            print("[NEG] TLC FlameOK detected unweighted root")
            return
        if result.returncode or "No error has been found" not in result.stdout:
            raise RuntimeError(result.stdout)
        for line in result.stdout.splitlines():
            if "distinct states found" in line or "depth of the complete" in line:
                print("[TLC]", line)


def main():
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, default=os.getenv("TOOLS_ROOT") or DEFAULT,
                        help="cjcj-tools root containing packages/ (default TOOLS_ROOT or %(default)s)")
    suite = Suite(parser.parse_args().tools.resolve())
    import model_fmt_lint
    import model_cov_prof
    import check_tools_fmt_cov_smt
    model_fmt_lint.run(suite)
    model_cov_prof.run(suite)
    check_tools_fmt_cov_smt.main()
    tlc()
    print(f"[PASS] {suite.states} Python BFS states, {suite.controls} Python negative controls, "
          f"{suite.findings} non-blocking findings, elapsed {time.monotonic()-start:.2f}s")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, AssertionError, RuntimeError, subprocess.TimeoutExpired) as err:
        sys.exit(f"[FAIL] {err}")
