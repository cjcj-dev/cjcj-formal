#!/usr/bin/env python3
"""Run source checks, finite BFS, Z3, and (when installed) TLC from any cwd."""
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
import bfs_stdlib_regex_pool_random as models

HERE = Path(__file__).resolve().parent
STDLIB = Path(os.getenv("STDLIB_ROOT", HERE.parents[2] / "cjcj-std"))


def anchors():
    manifest = json.loads((HERE / "anchors.json").read_text())
    if manifest["repo"] != "stdlib" or not manifest["anchors"]:
        raise ValueError("expected stdlib anchors")
    sources = {}
    for entry in manifest["anchors"]:
        path = entry["file"]
        source = (STDLIB / path).read_text(encoding="utf-8")
        sources[path] = source
        patterns = [rf"\b{re.escape(s)}\b" for s in entry["symbols"]]
        for pattern in patterns + entry.get("patterns", []):
            if not re.search(pattern, source):
                raise AssertionError(f"missing in {path}: {pattern}")
    # Tie the parametric theorem to every overload, including its rejection predicate.
    random = sources["stdlib/libs/std/random/random.cj"]
    for sign in ("", "U"):
        for width in (8, 16, 32, 64):
            kind = f"{sign}Int{width}"
            body = random.split(f"func next{kind}(upper: {kind})", 1)[1].split("\n    }", 1)[0]
            maximum = kind + ".Max"
            threshold = f"{maximum} - ({maximum} % upper + 1) % upper"
            test = "r > threshold" if sign else "next < 0 || next > threshold"
            result = "r" if sign else "next"
            for line in (f"let threshold = {threshold}", f"while ({test})",
                         f"return {result} % upper"):
                if line not in body:
                    raise AssertionError(f"{kind} changed: {line}")
    print(f"[PASS] {len(sources)} stdlib files and all 8 range overloads")
    return sources


def findings(sources):
    # Literal 'a' gives the same first span for BytePattern and native search.
    # Use the checked source locations, so line numbers follow whitespace edits.
    def at(name, line):
        path = "stdlib/libs/std/regex/" + name
        lines = sources[path].splitlines()
        hit = next((i for i, s in enumerate(lines, 1) if s.strip() == line), None)
        return f"{path}:{hit}" if hit is not None else None

    text, begin, end = "ba", 0, 1
    start = text.index("a", begin)
    finish = start + 1
    found = begin <= start and finish <= end
    cursor = begin
    count = 0
    while cursor <= end:
        match = text.find("a", cursor)
        if match < 0:
            break
        count += 1
        cursor = match+1
    if count and not found:
        byte = at("regex.cj", "while (cursor <= end) {")
        native = at("native/regex_match.c", "while (startOffset != PCRE2_UNSET && startOffset <= end &&")
        if byte and native:
            print(f"[FIND] {byte}, {native} — Matcher.allCount checks the cursor only. "
                  f"Pattern 'a' on 'ba' in [0,1) counts {count}, while find rejects [1,2).")
    new_begin = min(finish, len(text))
    if new_begin > end:
        search = at("matcher.cj", "let md = regex.findFrom(input, begin, group: false) ?? return replaced")
        update = at("matcher.cj", "begin = if (replacedAtEnd) { input.size } else { next }")
        if search and update:
            print(f"[FIND] {search}, {update} — With the same region, replace('X') returns "
                  f"'{text[:start]}X{text[finish:]}' and leaves region [{new_begin},{end}).")


def tlc_command():
    java = os.getenv("JAVA") or shutil.which("java")
    if not java and os.getenv("JAVA_HOME"):
        java = shutil.which(str(Path(os.environ["JAVA_HOME"]) / "bin/java"))
    paths = [HERE, HERE.parent / "existing", HERE.parents[1],
             Path("/usr/local/lib"), Path("/usr/share/java"), Path("/opt")]
    cache = Path(os.getenv("TLC_HOME", ".tools/tla"))
    if (cache.is_dir() and not cache.is_symlink() and cache.stat().st_uid == os.getuid()
            and not cache.stat().st_mode & 0o022):
        paths.append(cache)
        java = java or shutil.which(str(cache / "jre/bin/java"))
    configured = os.getenv("TLA2TOOLS_JAR")
    jars = [Path(configured)] if configured else [p / "tla2tools.jar" for p in paths]
    jar = next((p.resolve() for p in jars if p.is_file()), None)
    if java and jar:
        return [shutil.which(java) or java, "-Xmx512m", "-XX:+UseParallelGC",
                "-cp", str(jar), "tlc2.TLC"]
    if configured:
        raise RuntimeError("TLA2TOOLS_JAR requires a readable jar and Java")
    launcher = shutil.which("tlc")
    return [launcher] if launcher else None


def tlc(cmd, model, states, deadline, fault="none", invariant=None):
    # Isolate JVM temp files, preferences, TLC metadata and failure traces.
    with TemporaryDirectory(dir=HERE) as tmp:
        shutil.copyfile(HERE / f"{model}.tla", Path(tmp, f"{model}.tla"))
        cfg = (HERE / f"{model}.cfg").read_text()
        Path(tmp, f"{model}.cfg").write_text(cfg.replace('"none"', f'"{fault}"'))
        opts = f'-XX:-UsePerfData -Djava.io.tmpdir="{tmp}" -Duser.home="{tmp}"'
        env = dict(os.environ, TMPDIR=tmp, HOME=tmp, JAVA_TOOL_OPTIONS=opts)
        proc = subprocess.run([*cmd, "-workers", "1", "-metadir", "meta", model],
                              env=env, cwd=tmp, timeout=deadline-monotonic(),
                              text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = proc.stdout
    if invariant:
        if not proc.returncode or f"Invariant {invariant} is violated" not in log:
            raise AssertionError(f"expected {fault} to violate {invariant}\n{log}")
        print(f"[NEG] TLC {model} caught {fault} via {invariant}")
        return
    counts = re.findall(r"([\d,]+) distinct states found", log)
    if (proc.returncode or "No error has been found" not in log or
            not counts or int(counts[-1].replace(",", "")) != states):
        raise AssertionError(f"{model} failed or disagrees with BFS ({states} states)\n{log}")
    print(f"[PASS] TLC {model} agrees with BFS on {states} states")


def main():
    global STDLIB
    ap = argparse.ArgumentParser()
    ap.add_argument("--stdlib", type=Path, default=None)
    args = ap.parse_args()
    if args.stdlib is not None:
        STDLIB = args.stdlib
    start = monotonic()
    deadline = start + 180
    sources = anchors()
    p, r = models.main()
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", "check_regex_random_smt.py"], cwd=HERE,
                   timeout=deadline-monotonic(), check=True)
    cmd = tlc_command()
    if cmd:
        tlc(cmd, "ObjectPoolHandoff", p, deadline)
        tlc(cmd, "RegexMatcherProgress", r, deadline)
        for function, fault, invariant in models.CONTROLS:
            if function == models.pool:
                tlc(cmd, "ObjectPoolHandoff", p, deadline, fault, invariant)
            elif function in (models.scan, models.groups, models.cache):
                tlc(cmd, "RegexMatcherProgress", r, deadline, fault, invariant)
    else:
        print("[SKIP] TLC unavailable. Set JAVA and TLA2TOOLS_JAR or install tlc.")
    findings(sources)
    print(f"[PASS] stdlib_regex_pool_random in {monotonic()-start:.2f}s")


if __name__ == "__main__":
    main()
