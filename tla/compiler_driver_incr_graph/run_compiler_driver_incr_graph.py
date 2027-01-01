#!/usr/bin/env python3
"""Run all obligations using only the source tree, Python, Z3 and optional TLC."""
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
HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CJCJ_ROOT", "repos/cjcj")).resolve()


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def anchors():
    data = json.loads((HERE / "anchors.json").read_text())
    require(data["suite"] == "tla/" + HERE.name and data["repo"] == "cjcj", data)
    total = 0
    for entry in data["anchors"]:
        path = entry["file"]
        require(entry["repo"] == "cjcj" and entry["symbols"], path)
        text = (ROOT / path).read_text(encoding="utf8")
        for name in entry["symbols"]:
            require(re.search(r"\b(?:func|class|let|var|enum|struct|const)\s+" + re.escape(name) + r"\b", text),
                    f"missing {path} declaration {name}")
            total += 1
        for pattern in entry.get("patterns", []):
            require(re.search(pattern, text), f"changed {path} pattern {pattern}")
    print(f"[PASS] {total} declarations in {len(data['anchors'])} cjcj anchors")


def launcher():
    java = os.getenv("JAVA") or shutil.which("java")
    if not java and os.getenv("JAVA_HOME"):
        java = str(Path(os.environ["JAVA_HOME"]) / "bin/java")
    jar = os.getenv("TLA2TOOLS_JAR")
    jars = [HERE / "tla2tools.jar", HERE.parents[1] / "tla2tools.jar",
            Path("/usr/share/java/tla2tools.jar"), Path("/opt/tla2tools.jar"),
            Path("/usr/local/lib/tla2tools.jar")]
    cache = Path(os.getenv("TLC_HOME", ".tools/tla"))
    if (cache.is_dir() and not cache.is_symlink() and cache.stat().st_uid == os.getuid()
            and not cache.stat().st_mode & 0o022):
        jars.append(cache / "tla2tools.jar")
        if not java and os.access(cache / "jre/bin/java", os.X_OK):
            java = str(cache / "jre/bin/java")
    found = next((p.resolve() for p in ([Path(jar)] if jar else jars) if p.is_file()), None)
    if java and found:
        return [shutil.which(java) or java, "-XX:+UseParallelGC", "-Xmx512m", "-cp", str(found), "tlc2.TLC"]
    if jar:
        raise RuntimeError("TLA2TOOLS_JAR requires a readable jar and Java")
    tlc = shutil.which("tlc")
    return [tlc] if tlc else None


def check_tlc(cmd, model, fault, states, deadline):
    cfg = (HERE / (model + ".cfg")).read_text()
    require(cfg.count('"none"') == 1, cfg)
    with TemporaryDirectory(dir=HERE) as work:
        shutil.copy(HERE / (model + ".tla"), work)
        Path(work, model + ".cfg").write_text(cfg.replace('"none"', f'"{fault}"'))
        opts = f"-XX:-UsePerfData -Djava.io.tmpdir={work} -Duser.home={work}"
        proc = subprocess.run([*cmd, "-workers", "1", "-metadir", "meta", model],
                              env=dict(os.environ, JAVA_TOOL_OPTIONS=opts, HOME=work, TMPDIR=work),
                              cwd=work, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=deadline - monotonic())
    log = proc.stdout
    if fault != "none":
        require(proc.returncode and "Invariant Safety is violated" in log, log)
        print(f"[NEG] TLC {model} caught {fault}")
    else:
        # A slow run prints Progress lines with partial counts first; the last count is the final one.
        match = None
        for match in re.finditer(r"([\d,]+) distinct states found", log):
            pass
        require(proc.returncode == 0 and "No error has been found" in log and match, log)
        count = int(match[1].replace(",", ""))
        require(count == states, f"{model} TLC {count} vs BFS {states}")
        print(f"[PASS] TLC {model} agrees with BFS on {count} states")


def source_checks():
    src = ROOT / "packages"

    def read(path):
        return (src / path).read_text(encoding="utf8")

    pipeline = read("frontend/src/CompileStages.cj").split("let pipeline = [", 1)[1].split("]", 1)[0]
    stages = re.findall(r"CompileStage\.(\w+)", pipeline)
    require(stages == ("LOAD_PLUGINS PARSE CONDITION_COMPILE IMPORT_PACKAGE MACRO_EXPAND AST_DIFF SEMA "
                       "DESUGAR_AFTER_SEMA GENERIC_INSTANTIATION OVERFLOW_STRATEGY MANGLING SAVE_CJO "
                       "CHIR CODEGEN SAVE_RESULTS").split(), stages)
    runtime = read("plugin/src/plugin/Runtime.cj")
    bits = re.findall(r"if \(!([\w.]+)\.isEmpty\(\)\) \{ stages \+= (\d+) \}", runtime)
    require(bits == [("gen.hooks", "1"), ("checks.hooks", "2"), ("ir.pre", "4"), ("ir.post", "8")], bits)
    host = read("meta_transformation/src/CompilerPlugin.cj")
    names = ("PARSE", "SEMA", "CHIR_PRE_OPT", "CHIR_POST_OPT")
    for name, (_, bit) in zip(names, bits):
        require(f"PLUGIN_STAGE_{name}: UInt32 = {bit}u32" in host, (name, bit))
    print("[PASS] source pipeline and plugin descriptor stage bits")
    print("[INFO] apply-to glob is a standalone contract. CompilerPlugins.run filters by stage mask.")

    def finding(path, needle, message):
        text = read(path)
        at = text.find(needle)
        if at >= 0:
            line = text.count("\n", 0, at) + 1
            print(f"[FIND] packages/{path}:{line} {message}")

    action = "option/src/OptionAction.cj"
    parser = read(action)
    android = parser.split('else if (StartsWith(envStr, "android"))', 1)[1].split(
        'else if (envStr == "simulator")', 1)[0]
    if "return false" not in android and "Errorln(" in android:
        finding(action, "if (apiLevel < 23 || apiLevel > 10000)",
                "aarch64-linux-android22 prints a range error but ParseTargetTriple returns true.")
    if 'if (parts[2] == "darwin") {' in parser:
        finding(action, 'if (parts[2] == "darwin") {\n        opts.target.os = OSType.DARWIN\n'
                '        opts.target.env = EnvironmentType.NOT_AVAILABLE\n        return true',
                "aarch64-apple-darwin-bogus succeeds and silently drops the fourth token.")
    if 'sys != "wasip3" && sys != "js"' in parser:
        finding("option/src/Triple.cj", 'if (os == OSType.JS) { return "wasm32-unknown-unknown" }',
                "wasm32-js renders as wasm32-unknown-unknown, rejected at "
                f"packages/{action}:{parser[:parser.index('if (!vendorOk')].count(chr(10))+1}. "
                "This backend spelling cannot round-trip as a CLI target.")


def main():
    global ROOT
    ap = argparse.ArgumentParser()
    ap.add_argument("--cjcj", type=Path, default=None)
    args = ap.parse_args()
    if args.cjcj is not None:
        ROOT = args.cjcj.resolve()
    from graph_checks import MODELS, auxiliary, bfs

    start = monotonic()
    deadline = start + 180
    anchors()
    source_checks()
    counts = {}
    for model, (_, _, _, faults) in MODELS.items():
        counts[model] = bfs(model)
        for fault in faults:
            bfs(model, fault)
    auxiliary()
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", "check_incr_glob_smt.py"], cwd=HERE,
                   env=dict(os.environ, TMPDIR=str(HERE)), check=True, timeout=deadline - monotonic())
    cmd = launcher()
    if cmd:
        for model, (_, _, _, faults) in MODELS.items():
            for fault in ("none", *faults):
                check_tlc(cmd, model, fault, counts[model], deadline)
    else:
        print("[SKIP] TLC unavailable. Install tlc or set JAVA and TLA2TOOLS_JAR.")
    print(f"[PASS] compiler_driver_incr_graph in {monotonic() - start:.2f}s")


if __name__ == "__main__":
    main()
