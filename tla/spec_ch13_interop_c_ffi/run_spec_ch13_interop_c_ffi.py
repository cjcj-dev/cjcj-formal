#!/usr/bin/env python3
"""Verify the Chapter 13 reference model, then report cjcj differentials."""
import argparse
import hashlib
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
import check_spec_interop_c_smt
import interop_bfs
from interop_probes import ACCEPTED, REJECTED, BODY, PARSER, HEADER

HERE = Path(__file__).resolve().parent
DEFAULT = "repos/cjcj"
TLC = Path(os.getenv("TLC_HOME", ".tools/tla"))
CHAPTER = Path(os.getenv('CANGJIE_SPEC_DOCS', 'repos/cangjie-spec/docs')) / 'Chapter_13_Interop.md'
SPEC_HASH = "6a622db822ffb08c9b39d34def39a1c9d87db6ca65e0920124b2edb61e9f2869"
SOURCE_HASH = "ac0846636e459ee2da49bf0ea368082be94f294bfcb83d0307ec13c0dcee039f"
BATCHES = (ACCEPTED, REJECTED, BODY, PARSER)


def check_anchors(root):
    entries = json.loads((HERE / "anchors.json").read_text())["anchors"]
    digest = hashlib.sha256()
    files = {}
    count = 0
    for e in entries:
        if e["repo"] != "cjcj" or e["model"] != "SpecInteropC":
            raise ValueError(e)
        path = root / e["file"]
        raw = path.read_bytes()
        digest.update(raw)
        code = raw.decode()
        for name in e["symbols"]:
            if not re.search(r"(?m)^\s*(?:(?:public|internal|private|static|protected)\s+)*func\s+"
                             + re.escape(name) + r"\s*\(", code):
                raise ValueError(f"missing declaration {path}:{name}")
            count += 1
        files[path.stem] = e["file"], code.splitlines()
    same = digest.hexdigest() == SOURCE_HASH
    print(f"[anchors] {count} function declarations in {len(entries)} files at {root}")
    if not same:
        print("[drift] source contents differ from review, line numbers refer to reviewed revision")
    for batch in BATCHES:
        for p in batch:
            name, line = p.site.split(":")
            if same and not files[name][1][int(line)-1].strip():
                raise ValueError(f"blank witness site {p.site}")
    return files, same


def isolated(folder):
    return dict(os.environ, TMPDIR=str(folder), TMP=str(folder), TEMP=str(folder),
                HOME=str(folder), XDG_CACHE_HOME=str(folder))


def run_tlc(work, size):
    java = os.environ.get("JAVA") or (str(TLC / "jre/bin/java") if (TLC / "jre/bin/java").exists() else shutil.which("java"))
    jar_env = os.environ.get("TLA2TOOLS_JAR")
    jar = next((Path(p) for p in (jar_env, TLC / "tla2tools.jar", Path("/usr/local/lib/tla2tools.jar"), Path("/usr/share/java/tla2tools.jar")) if p and Path(p).is_file()), None)
    if not jar or not java:
        print("[TLC SKIP] local JRE or tla2tools.jar unavailable, BFS checked independently")
        return
    config = (HERE / "SpecInteropC.cfg").read_text()
    for mode, violation in (("none", None), ("allowCapture", "Soundness"), ("banZero", "Completeness")):
        folder = work / mode
        folder.mkdir()
        shutil.copyfile(HERE / "SpecInteropC.tla", folder / "SpecInteropC.tla")
        (folder / "SpecInteropC.cfg").write_text(config.replace('"none"', f'"{mode}"'))
        command = [str(java), "-XX:-UsePerfData", "-XX:+UseParallelGC",
                   "-Xmx384m", f"-Djava.io.tmpdir={folder}", f"-Duser.home={folder}",
                   "-cp", str(jar), "tlc2.TLC", "-workers", "1", "-metadir", str(folder / "states"),
                   "-config", "SpecInteropC.cfg", "SpecInteropC"]
        run = subprocess.run(command, cwd=folder, env=isolated(folder), text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        if violation:
            if run.returncode == 0 or f"Invariant {violation} is violated" not in run.stdout:
                raise AssertionError(run.stdout)
            print(f"[TLC control] {mode} violates {violation}")
        else:
            stats = re.search(r"(\d+) states generated, (\d+) distinct states found, 0 states left", run.stdout)
            if (run.returncode or "No error has been found" not in run.stdout or
                    not stats or int(stats[2]) != size):
                raise AssertionError(run.stdout)
            print(f"[TLC PASS] {stats[1]} generated, {stats[2]} distinct, matches BFS")


def compiler_batch(binary, sdk, folder, batch, deadline):
    folder.mkdir()
    source = HEADER + "\n".join(p.source for p in batch) + "\n"
    (folder / "probe.cj").write_text(source)
    env = isolated(folder)
    env["CANGJIE_HOME"] = str(sdk)
    env["LD_LIBRARY_PATH"] = os.pathsep.join(
        [str(sdk / part / "linux_x86_64_cjnative") for part in ("runtime/lib", "lib")]
        + [env.get("LD_LIBRARY_PATH", "")])
    command = [str(binary), "--emit-chir=raw", "--jobs", "1", "--error-count-limit", "all",
               "--diagnostic-format", "noColor", "probe.cj", "-o", "probe.chir"]
    run = subprocess.run(command, env=env, cwd=folder, text=True, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, timeout=max(0.1, deadline-monotonic()))
    if run.returncode == 0 and (folder / "probe.chir").is_file():
        return [None] * len(batch)
    # Require actual source diagnostics. A driver failure is never a rejection.
    messages = re.findall(r"(?m)^error: (.+)\n\s*==> ([^:\n]*):(\d+):\d+:", run.stdout)
    if run.returncode != 1 or not messages or len(messages) != run.stdout.count("error: "):
        raise RuntimeError(run.stdout[:1500])
    errors = {}
    for msg, name, row in messages:
        idx = int(row) - HEADER.count("\n") - 1
        if batch == BODY and "cannot capture generic parameter" in msg:
            idx = 0
        elif Path(name).name != "probe.cj" or not 0 <= idx < len(batch):
            raise RuntimeError(f"unattributed diagnostic: {msg} {name}:{row}")
        errors.setdefault(idx, msg)
    # A failed batch proves rejection only at the reported lines. Retry
    # surviving probes together so acceptance always means a clean compile.
    rest = [p for i, p in enumerate(batch) if i not in errors]
    if rest:
        clean = iter(compiler_batch(binary, sdk, folder / "remaining", rest, deadline))
        return [errors[i] if i in errors else next(clean) for i in range(len(batch))]
    return [errors[i] for i in range(len(batch))]


def compare(root, files, same, work, deadline):
    binary = root / "target/release/bin/cjc"
    sdk = Path(os.environ.get("CANGJIE_HOME") or os.getenv("CANGJIE_HOME", "sdk")).resolve()
    live = binary.is_file() and sdk.is_dir()
    if not live and not same:
        print("[cjcj SKIP] no local compiler binary/SDK and anchored source differs from recorded hash")
        return
    if live:
        print(f"[cjcj] live raw CHIR probes via {binary}")
    else:
        saved = json.loads((HERE / "compiler_observations.json").read_text())
        probes_hash = hashlib.sha256((HERE / "interop_probes.py").read_bytes()).hexdigest()
        if saved["probes_sha256"] != probes_hash or saved["source_sha256"] != SOURCE_HASH:
            raise RuntimeError("recorded comparison is stale")
        print("[cjcj] no binary/SDK, replaying recorded outcomes for matching anchored sources")
    findings = {"UNSOUND": 0, "FP": 0}
    for i, batch in enumerate(BATCHES):
        if live:
            results = compiler_batch(binary, sdk, work / f"batch{i}", batch, deadline)
        else:
            results = [saved["diagnostics"][p.description] for p in batch]
        for probe, diagnostic in zip(batch, results, strict=True):
            accepted = diagnostic is None
            if accepted == probe.legal:
                continue
            direction = "UNSOUND" if accepted else "FP"
            findings[direction] += 1
            name, row = probe.site.split(":")
            print(f"[FIND-{direction}] {probe.description} | "
                  f"cangjie_spec/docs/Chapter_13_Interop.md §{probe.citation} | "
                  f"cjcj/{files[name][0]}:{row}")
    print(f"[cjcj] {sum(map(len, BATCHES))} probes, {findings['UNSOUND']} unsound, "
          f"{findings['FP']} FP (non-blocking)")


def main():
    start = monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cjcj", type=Path, default=os.getenv("CJCJ_ROOT") or DEFAULT,
                        help="cjcj checkout (default CJCJ_ROOT or %(default)s)")
    root = parser.parse_args().cjcj.resolve()
    if CHAPTER.exists() and hashlib.sha256(CHAPTER.read_bytes()).hexdigest() != SPEC_HASH:
        raise ValueError("Chapter 13 has changed, review citations before relying on these checks")
    if not CHAPTER.exists():
        print("[spec] using the documented Chapter 13 extraction, chapter file unavailable")
    size = interop_bfs.main()
    check_spec_interop_c_smt.main()
    files, same = check_anchors(root)
    with tempfile.TemporaryDirectory(prefix=".verification-", dir=HERE) as folder:
        work = Path(folder)
        run_tlc(work, size)
        compare(root, files, same, work, start + 180)
    print(f"[PASS] Chapter 13 reference checks completed in {monotonic()-start:.2f}s")


if __name__ == "__main__":
    main()
