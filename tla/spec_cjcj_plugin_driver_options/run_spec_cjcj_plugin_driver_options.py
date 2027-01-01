#!/usr/bin/env python3
"""Run bounded refinement, controls and non-blocking source findings."""

import argparse
from functools import lru_cache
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
import check_bfs  # noqa: E402
import source_probe  # noqa: E402

HERE = Path(__file__).resolve().parent
DEFAULT = "repos/cjcj"
TLC = Path(os.getenv("TLC_HOME", ".tools/tla"))
MODEL = "SpecPluginDriver"


def require(condition, msg):
    if not condition:
        raise AssertionError(msg)


def tlc(tmp, mutant):
    work = Path(tmp) / f"tlc-{mutant}"
    work.mkdir()
    shutil.copyfile(HERE / (MODEL + ".tla"), work / (MODEL + ".tla"))
    cfg = (HERE / (MODEL + ".cfg")).read_text().replace("Mutant = 0", f"Mutant = {mutant}")
    (work / (MODEL + ".cfg")).write_text(cfg)
    java = os.environ.get("JAVA") or (str(TLC / "jre/bin/java") if (TLC / "jre/bin/java").is_file() else shutil.which("java"))
    jar = next((p for p in (os.environ.get("TLA2TOOLS_JAR"), str(TLC / "tla2tools.jar"), "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), None)
    require(bool(java) and bool(jar), "TLC requires java and tla2tools.jar")
    cmd = [
        str(java),
        "-XX:-UsePerfData",
        "-XX:+UseParallelGC",
        "-Xmx512m",
        "-Djava.io.tmpdir=" + str(work),
        "-Duser.home=" + str(work),
        "-cp",
        str(jar),
        "tlc2.TLC",
        "-workers",
        "1",
        "-seed",
        "12345",
        "-config",
        MODEL + ".cfg",
    ]
    if not mutant:
        cmd += ["-dump", "graph"]
    p = subprocess.run(
        cmd + [MODEL],
        cwd=work,
        capture_output=True,
        text=True,
        timeout=120,
        env=dict(os.environ, TMPDIR=str(work), HOME=str(work)),
    )
    log = p.stdout + p.stderr
    if mutant:
        name = "Soundness" if mutant in (1, 3) else "Completeness"
        require(
            p.returncode != 0 and f"Invariant {name} is violated" in log and "State 2:" in log,
            f"unexpected response for TLC control {mutant}\n{log[-1800:]}",
        )
        print(f"[TLC] control {mutant} violated {name} as expected")
        return
    counts = re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found, 0 states left", log)
    require(not p.returncode and "No error has been found" in log and counts, log[-1800:])
    generated, distinct = (int(i.replace(",", "")) for i in counts.groups())
    print(f"[TLC] Soundness + Completeness passed, {distinct} distinct states")
    dump = (work / "graph.dump").read_text()
    require(dump.count("State ") == distinct, "incomplete TLC state dump")
    check_bfs.verify(dump, generated)


def anchors(read):
    manifest = json.loads((HERE / "anchors.json").read_text())
    require(
        manifest["repo"] == "cjcj" and manifest["suite"] == "tla/spec_cjcj_plugin_driver_options",
        "incorrect anchor header",
    )
    for row in manifest["anchors"]:
        path = row["file"]
        require(row["model"] == MODEL and row["repo"] == "cjcj" and path.startswith("packages/"), path)
        code = read(path[len("packages/") :])
        for sym in row["symbols"]:
            require(
                re.search(
                    r"\b(?:class|func|enum|const|let|var|prop|interface|struct)\s+"
                    + re.escape(sym)
                    + r"\b",
                    code,
                ),
                f"{path} missing declaration {sym}",
            )
        for pattern in row["patterns"]:
            require(re.search(pattern, code), f"{path} missing pattern {pattern}")
    print(f"[SOURCE] {len(manifest['anchors'])} anchored files with exact declarations and patterns")


def cross_checks(read):
    # Cross-check production tables against the abstract event vocabulary.
    sdk = read("plugin/src/plugin/Runtime.cj")
    host = read("meta_transformation/src/CompilerPlugin.cj")
    masks = [int(v) for v in re.findall(r"PLUGIN_STAGE_\w+: UInt32 = (\d+)u32", host)]
    require(
        masks == [1, 2, 4, 8] == [int(v) for v in re.findall(r"stages \+= (\d+)", sdk)],
        "SDK stage bit drift",
    )
    require(
        read("frontend/src/PluginJson.cj").split("enum PluginJson {", 1)[1]
        == read("plugin/src/plugin/PluginJson.cj").split("enum PluginJson {", 1)[1],
        "plugin JSON codec drift",
    )
    worker = read("frontend/src/WasmPluginHost.cj")
    for a, b, n in [("MAX_JSON", "MAX_JSON_FRAME", 1 << 24), ("MAX_CHIR", "MAX_BINARY_FRAME", 1 << 28)]:
        require(f"{a} = {n}" in worker and f"{b}: Int64 = {n}" in sdk, "frame length cap drift")
    src = read("frontend/src/CompileStages.cj")
    order = re.findall(r"CompileStage\.(\w+)", src.split("let pipeline = [")[1].split("]")[0])
    index = {int(i): s for s, i in re.findall(r"case CompileStage\.(\w+) => (\d+)", src)}
    require(
        order == [index[i] for i in range(15)]
        and [order[i] for i in (0, 4, 6, 11, 12, 13, 14)]
        == ["LOAD_PLUGINS", "MACRO_EXPAND", "SEMA", "SAVE_CJO", "CHIR", "CODEGEN", "SAVE_RESULTS"],
        "stage dispatch order drift",
    )
    table = read("option/src/Options.cj")
    actions = read("option/src/OptionAction.cj")
    section = table.split("case OptionValueKind.OutputTypeList => [")[1].split("\n        ]")[0]
    modes = re.findall(r'value\("(\w+)"', section)
    assign = dict(re.findall(r'value == "(\w+)"\) \{\s*opts.outputMode = OutputMode\.(\w+)', actions))
    require(
        tuple(modes) == check_bfs.MODES[:-1]
        and [assign[k] for k in modes]
        == ["EXECUTABLE", "STATIC_LIB", "SHARED_LIB", "CJO", "CHIR", "OBJ"],
        "output table/action mismatch",
    )
    print("[SOURCE] SDK masks, frame limits, codecs, 15 stage indices and six public output modes agree")
    if "hotreload" in assign and "hotreload" not in modes:
        print(
            "[INFO] hotreload has an action but is absent from OutputTypeList, excluded from public modes"
        )


def findings(read, lines):
    results = []

    def report(kind, file, needle, message):
        src = read(file)
        if needle not in src:
            print(f"[FIXED] packages/{file} {message}")
            return
        line = src.count("\n", 0, src.index(needle)) + 1
        results.append(f"[FIND-{kind}] packages/{file}:{line} {message}")

    plugin = "frontend/src/CompilerPlugins.cj"
    flags = "option/src/Options.cj"
    action = "option/src/OptionAction.cj"
    option = "option/src/Option.cj"
    writer = "modules/src/CjoDeclWriter.cj"
    scanner = "driver/src/GCCPathScanner.cj"
    registration = "\n".join(
        read(f)
        for f in (
            plugin,
            flags,
            action,
            option,
            "plugin/src/plugin/Model.cj",
            "plugin/src/plugin/Wire.cj",
            "meta_transformation/src/CompilerPlugin.cj",
            "frontend/src/WasmPluginHost.cj",
        )
    )
    if not re.search(r"apply[-_]?to\b|pluginApplyTo|packageGlob", registration, re.I):
        require(not check_bfs.glob("a.*", "ab"), "glob boundary")
        report(
            "UNSOUND",
            plugin,
            "for (item in ordered where",
            "requested apply-to contract gap: stage-only dispatch has no package filter "
            "(a.* must exclude ab). No apply-to field or CLI switch in this revision.",
        )
    if lines is not None:
        desc, *replies = map(json.loads, lines[:5])
        require(
            (desc["abiVersion"], desc["protocol"], desc["stages"]) == (1, 2, 15)
            and [x["diagnostics"][0]["message"] for x in replies] == ["parse", "sema", "pre", "post"],
            "SDK dispatch probe",
        )
        accepted = []
        for x in check_bfs.initial():
            if x[0] == 5:
                while x[4] != 4:
                    x = next(check_bfs.successors(x, 0))
                accepted.append(str(1 - x[6]))
        require(lines[5] == "".join(accepted), "source vs BFS argv mismatch")
        modes = [f"mode {mode} {idx}" for mode, idx in zip(check_bfs.MODES, (0, 1, 2, 5, 3, 4))]
        require(lines[6:12] == modes, "source vs public modes mismatch")
        roots = set()
        for row in lines[12:24]:
            _, target, root, ok, chosen = row.split(" ")
            _, system = check_bfs.resolve(target)
            expected = "/custom" if root == "/custom" else "/sdk" if system == 3 else "/"
            valid = not (root == "/missing" and system in (6, 7))
            require((ok, chosen) == (str(valid).lower(), expected), "source vs sysroot mismatch " + row)
            roots.add((system, root))
        require(len(roots) == 12, "sysroot coverage")
        trace = lines[24].split("|")
        path = json.loads(lines[25])["file"]
        targets = {}
        for line in lines[26:]:
            tag, name, ok, full, effective, matched = line.split()
            require(tag == "target", "unexpected target record")
            targets[name] = (ok == "true", full, effective, matched == "true")
        for name, effective in [
            ("wasm32-wasip1", "wasm32-unknown-wasi"),
            ("wasm32-unknown-wasip3", "wasm32-unknown-wasip2"),
            ("wasm32-js", "wasm32-unknown-unknown"),
            ("arm-linux-android23", "armv7a-linux-androideabi23"),
            ("aarch64-linux-ohos", "aarch64-linux-gnu"),
        ]:
            require(targets[name][0] and targets[name][2] == effective, "target drift " + name)
        require(
            not targets["arm-linux-android22"][0] and not targets["wasm32-bad-wasi"][0],
            "target rejection drift",
        )
        require("p:opt=x=y" in trace, "plugin argument lost")
        print(
            f"[SOURCE] compiled SDK dispatch, CJO metadata round trip, 216 argv scans, 6 modes, 12 sysroots, {len(targets)} triples"
        )
    else:
        print("[SKIP] Cangjie replay unavailable. Remaining findings use static source conditions")
        targets = {}
        trace = None
        path = None
    if (
        path is not None
        and path != "pkg/a\tb.cj"
        or path is None
        and "case other => out.add(other)" in read(writer)
        and "case b'u'"
        not in read(writer)
        .split("private func decodeJsonStringSlice")[1]
        .split("private func normalize")[0]
    ):
        report(
            "UNSOUND",
            writer,
            "case other => out.add(other)",
            r"CJO span path corruption: PluginQuote encodes TAB as \u0009, the decoder keeps "
            r"u0009 instead of TAB (a<TAB>b.cj becomes au0009b.cj).",
        )
    forwarding = read(option).split("public func GenerateFrontendOptions")[1].split("let multiBC")[0]
    if (
        "Kind.FLAG_WITH_ARG" not in forwarding
        if trace is None
        else "--emit-chir" in trace and "raw" not in trace
    ):
        report(
            "UNSOUND",
            option,
            "if (opt.info.GetKind() == Kind.SEPARATED)",
            "verbose frontend command loses joined values --emit-chir=raw and --time-trace=t.json. "
            "Execution uses the in-process options.",
        )
    drops_stop = (
        '"--"' not in forwarding if trace is None else "-input.cj" in trace and "--" not in trace
    )
    if drops_stop:
        report(
            "UNSOUND",
            option,
            "out.add(argList.inputArgs[entry.index].value)",
            "verbose command drops the -- boundary before -input.cj, re-parsing treats the input as a flag.",
        )
    for name, consumer in [("aarch64-apple-darwin", "MachO"), ("x86_64-w64-mingw32", "MinGW_CJNATIVE")]:
        if targets:
            ok, _, _, match = targets[name]
            missed = ok and not match
        else:
            missed = "parts[parts.size - 2] != info.OSToString()" in read(scanner)
        if missed:
            report(
                "FP",
                scanner,
                "parts[parts.size - 2] != info.OSToString()",
                f"{consumer}.AddCRuntimeLibraryPaths skips {name} directory even though "
                "the CLI accepts that triple. This path uses only IsPossibleMatchingTripleName.",
            )
    # Cross-family spellings: a MinGW environment implies Windows, and
    # Android implies Linux. Report the parse-stage behavior only.
    for name, needle, problem in [
        (
            "x86_64-linux-mingw32",
            'envStr == "gnu" || envStr == "mingw32"',
            "MinGW spelling silently resolves to Linux GNU",
        ),
        (
            "x86_64-darwin-android23",
            "parsedEnv = EnvironmentType.ANDROID\n            parsedApi = apiStr",
            "Android environment paired with Darwin, whose backend selector ignores the environment",
        ),
    ]:
        accepted = targets[name][0] if targets else needle in read(action)
        if accepted:
            report("UNSOUND", action, needle, f"ParseTargetTriple accepts {name}, {problem}.")
    for msg in results:
        print(msg)
    print(f"[SOURCE] {len(results)} non-blocking findings including requested-contract gaps")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cjcj", type=Path, default=Path(os.environ.get("CJCJ_ROOT", DEFAULT)))
    root = ap.parse_args().cjcj.resolve()
    started = monotonic()

    @lru_cache(None)
    def read(file):
        return (root / "packages" / file).read_text(encoding="utf-8")

    if (root / ".git").exists():
        rev = subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True).strip()
        print(f"[SOURCE] {root} HEAD {rev}")
        if not rev.startswith("b95b8ae0"):
            print("[WARN] different HEAD, checking actual files against pinned contracts")
    anchors(read)
    cross_checks(read)
    with TemporaryDirectory(dir=HERE, prefix=".verification-") as tmp:
        env = dict(os.environ, HOME=tmp, TMPDIR=tmp, PYTHONDONTWRITEBYTECODE="1")
        subprocess.run(
            [sys.executable, "-B", HERE / "check_spec_plugin_driver_smt.py"],
            cwd=tmp,
            check=True,
            env=env,
            timeout=120,
        )
        for mutant in range(5):
            tlc(tmp, mutant)
        source_probe.node_worker(read, tmp)
        findings(read, source_probe.execute(read, tmp))
    print(f"[PASS] bounded suite in {monotonic() - started:.2f}s")


if __name__ == "__main__":
    main()
