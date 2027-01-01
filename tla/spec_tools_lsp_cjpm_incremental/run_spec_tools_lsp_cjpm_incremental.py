#!/usr/bin/env python3
"""Run the source audit, independent BFS, Z3, TLC and negative controls."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from time import monotonic

sys.dont_write_bytecode = True
import bfs
import check_spec_tools_lsp_cjpm_smt as smt

HERE = Path(__file__).resolve().parent
MODEL = "SpecToolsLspCjpm"
DEFAULT = "repos/cjcj-tools"
TLC = Path(os.getenv("TLC_HOME", ".tools/tla"))
BUILD = "packages/cjpm/src/implement/build_parallel.cj"
MAP = "packages/cjpm/src/implement/map.cj"
WORKER = "packages/lsp/server/src/Worker.cj"
UTIL = "packages/cjpm/src/util/util.cj"


def sources(root):
    meta = json.loads((HERE / "anchors.json").read_text())
    pin = meta["pinned_commit"]
    if not root.is_dir() or not (root / "packages").is_dir():
        raise ValueError(f"missing tools checkout at {root}")

    def git(*args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "-C", str(root), *args],
            env=dict(os.environ, GIT_NO_LAZY_FETCH="1"), text=True, timeout=5)

    def has_commit(rev):
        return subprocess.run(
            ["git", "--no-optional-locks", "-C", str(root), "cat-file", "-e", rev + "^{commit}"],
            env=dict(os.environ, GIT_NO_LAZY_FETCH="1"),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
        ).returncode == 0

    head = git("rev-parse", "HEAD").strip() if (root / ".git").exists() else ""
    # The supplied worktree can be at the parent of the requested change.
    # Never combine files from two revisions or switch the user's checkout.
    pinned = bool(head and head != pin and
                  ((root == Path(DEFAULT).resolve() and has_commit(pin)) or not (root / MAP).exists()))
    print(f"[TOOLS] {root} HEAD={head[:8] or 'unversioned'} "
          f"source={'git:' + pin if pinned else 'working tree'}")
    if head != pin and not pinned:
        print(f"[TOOLS] checking alternate sources against {pin[:8]} anchors")
    files = {}
    symbols = patterns = 0
    for entry in meta["anchors"]:
        path = entry["file"]
        if entry["repo"] != "tools" or entry["model"] != MODEL + ".tla":
            raise ValueError(f"invalid anchor {path}")
        source = git("show", pin + ":" + path) if pinned else (root / path).read_text()
        files[path] = source
        for name in entry["symbols"]:
            if not re.search(r"(?m)^\s*(?:(?:public|private|protected|static|override|abstract|open)\s+)*"
                             r"(?:class|struct|enum|func)\s+" + re.escape(name) + r"\b", source):
                raise ValueError(f"missing declaration {path} {name}")
            symbols += 1
        for pattern in entry["patterns"]:
            if not re.search(pattern, source):
                raise ValueError(f"source drift {path} {pattern}")
            patterns += 1
    print(f"[ANCHORS] {len(files)} files, {symbols} declarations, {patterns} patterns")
    return files


def source_checks(files):
    """Concrete source projections, conditional on the checked implementation.

    These checks are separate from the ideal contracts. A changed projection
    must not silently transfer a finding to a different implementation.
    """
    worker = files[WORKER]
    if not re.search(r"for \(message in next.notifications\)\s*\{\s*"
                     r"synchronized\(mutex\)\s*\{\s*"
                     r"if \(stopping \|\| ticket != generation\) \{ break \}\s*"
                     r"send\(message\)", worker):
        raise ValueError("cannot establish the notification lock and recheck in Worker.cj")

    def finding(kind, path, where, message):
        line = files[path].count("\n", 0, where.start()) + 1
        print(f"[FIND-{kind}] {path}:{line} {message}")

    build = files[BUILD]
    sorted_hashes = re.search(r"func unorderedHashHelper[^{]+\{\s*sort\(hashes\)", files[UTIL])
    # Sorting before hashing means the exact same sequence is fed to the
    # hasher after a swap. Changed bytes do not require a digest collision.
    hashes = (17, 29)
    swapped = hashes[::-1]
    indistinguishable = sorted(hashes) == sorted(swapped) and hashes != swapped
    group = re.search(r"let hashes = ArrayList<Hash>\(\[ph, ch\]\)\s*"
                      r"for \(artifact in additional\).*?\n\s*hashes \|> unorderedHash", build, re.S)
    if (sorted_hashes and group and indistinguishable and
            "ArtifactGroup(artifact(name, CheckContents), cjo())" in build and
            "case CheckContents => hashArtifactFile(Path(path))" in build):
        finding("UNSOUND", BUILD, group, "ArtifactGroup accepts swapped primary and .cjo "
                "bytes at unchanged paths. Both hash lists sort to [17, 29].")
    dep = re.search(r"let cachedDeps = dependencies \|> filterMap \{ it => readOutputHash\(it\) \}"
                    r" \|> collectArray\s*if \(dependencies.size != cachedDeps.size\) "
                    r"\{\s*return None\s*\}\s*Some\(cachedDeps.iterator\(\) \|> unorderedHash\)", build)
    if (sorted_hashes and dep and indistinguishable and
            "dependencies |> filterMap { it => readOutputHash(it) } |> unorderedHash" in build):
        finding("UNSOUND", BUILD, dep, "Dependency fingerprint drops task IDs. "
                "A=17,B=29 and A=29,B=17 give the same input key.")

    # resolveImportedPackage falls back to an unqualified local name even
    # when the imported organization is external. Tarjan is correct on the
    # resulting edges, but that graph can contain a spurious workspace SCC.
    source = files[MAP]
    strip_org = re.search(r'if \(let Some\(sep\) <- candidate.indexOf\("::"\)\) \{\s*'
                          r'var stripped = candidate\[sep \+ 2\.\.\]\s*'
                          r'while \(!stripped.isEmpty\(\)\) \{\s*'
                          r'if \(knownPackages.contains\(stripped\)\) \{ return Some\(stripped\) \}', source)
    if strip_org and "resolveImportedPackage(imp, knownPackages)" in source:
        packages = ("a", "b")
        imports = ("b.*", "vendor::a.*")
        def edges(fallback):
            rows = []
            for name, raw in zip(packages, imports):
                target = raw.removesuffix(".*")
                if fallback and target not in packages:
                    target = target.split("::")[-1]
                rows.append(1 << packages.index(target) if target in packages and target != name else 0)
            return rows
        if bfs.tarjan(edges(True)) == [(0, 1)] and not bfs.tarjan(edges(False)):
            finding("FP", MAP, strip_org, "For local a -> b and b -> external vendor::a.*, "
                    "stripping vendor:: invents the workspace cycle a <-> b.")


def check_tlc(config, count):
    # Only a specific invariant violation with a trace counts as a killed
    # mutant. Parse failures, timeouts and missing tools always fail the run.
    controls = [
        ("publish", "LInit", "Soundness"),
        ("cap", "QInit", "Soundness"),
        ("omit", "CacheProbe", "Soundness"),
        ("miss", "CacheProbe", "Completeness"),
        ("retain", "CacheProbe", "Soundness"),
        ("sidecar", "PluginInit", "Soundness"),
        ("cycle", "MapProbe", "Completeness"),
        ("rank", "MapProbe", "Completeness"),
    ]
    java = os.environ.get("JAVA") or (str(TLC / "jre/bin/java") if (TLC / "jre/bin/java").is_file() else shutil.which("java"))
    jar = next((p for p in (os.environ.get("TLA2TOOLS_JAR"), str(TLC / "tla2tools.jar"), "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), None)
    if not java or not jar:
        raise ValueError("TLC requires java and tla2tools.jar")

    def check_case(case):
        fault, init, expected = case
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as temp:
            cwd = Path(temp)
            shutil.copyfile(HERE / (MODEL + ".tla"), cwd / (MODEL + ".tla"))
            cfg = config
            if init:
                cfg = cfg.replace('Fault = "none"', f'Fault = "{fault}"')
                cfg = cfg.replace("SPECIFICATION Spec", f"INIT {init}\nNEXT Next")
                cfg = re.sub(r"(?m)^PROPERTIES.*$", "", cfg)
            (cwd / (MODEL + ".cfg")).write_text(cfg)
            result = subprocess.run(
                [str(java), "-XX:-UsePerfData", "-XX:+UseParallelGC",
                 *(["-XX:TieredStopAtLevel=1"] if init else []),
                 "-XX:ActiveProcessorCount=2", "-Xmx512m", "-Djava.io.tmpdir=" + temp,
                 "-Duser.home=" + temp, "-cp", str(jar), "tlc2.TLC", "-workers", "1",
                 "-metadir", "states", "-noGenerateSpecTE", MODEL],
                cwd=cwd, env=dict(os.environ, TMPDIR=temp, HOME=temp),
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
            out = result.stdout
            if expected:
                if (result.returncode != 12 or f"Invariant {expected} is violated" not in out
                        or "State 2:" not in out):
                    raise AssertionError(f"TLC control {fault} failed\n{out[-3500:]}")
                return f"[TLC-NEG] {fault} violated {expected}"
            else:
                match = re.search(r"([\d,]+) distinct states found, 0 states left", out)
                if result.returncode or not match or "No error has been found" not in out:
                    raise AssertionError("TLC failed\n" + out[-3500:])
                checked = int(match[1].replace(",", ""))
                if checked != count:
                    raise AssertionError(f"TLC {checked} states vs independent BFS {count}")
                return f"[TLC] {checked} states match BFS, invariants and temporal properties passed"

    with ThreadPoolExecutor(max_workers=4) as pool:
        for message in pool.map(check_case, [("none", None, None), *controls]):
            print(message)


def main():
    start = monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, default=os.environ.get("TOOLS_ROOT") or DEFAULT,
                        help="tools source root (default TOOLS_ROOT or %(default)s)")
    root = parser.parse_args().tools.resolve()
    files = sources(root)
    source_checks(files)
    config = (HERE / (MODEL + ".cfg")).read_text()
    bounds = [int(re.search(rf"\b{key}\s*=\s*(\d+)", config)[1]) for key in ("MaxGen", "Jobs")]
    count = bfs.run(*bounds)
    smt.main()
    check_tlc(config, count)
    print(f"[PASS] Formal contracts and controls passed in {monotonic()-start:.2f}s. "
          "Source findings are non-blocking.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, AssertionError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"[FAIL] {error}")
