#!/usr/bin/env python3
"""Read-only source checks, explicit-state differential test, and Z3 proofs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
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
from bfs_roundtrip import CONTROLS, explore

HERE = Path(__file__).resolve().parent
MODEL = "SpecChirCjoRoundtrip"
DEFAULT = "repos/cjcj"
TLC = Path(os.getenv("TLC_HOME", ".tools/tla"))
REV = "1f4868f626de75f5fd4a7fce0c2055cd6af5b94e"


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def sources(root):
    require(root.is_dir(), f"missing cjcj directory {root}")
    if (root / ".git").exists():
        revision = subprocess.check_output(
            ["git", "--no-optional-locks", "-C", str(root), "rev-parse", "HEAD"],
            text=True, timeout=3).strip()
        print(f"cjcj {root} HEAD {revision}")
        if revision != REV:
            print(f"[WARN] model reviewed at {REV}, checking supplied sources for drift")
    else:
        print(f"cjcj source snapshot {root} (no revision information)")
    catalog = json.loads((HERE / "anchors.json").read_text())
    require(catalog["repo"] == "cjcj" and catalog["suite"] == "tla/spec_cjcj_chir_cjo_roundtrip",
            "unexpected anchor suite")
    files = {}
    total = 0
    for anchor in catalog["anchors"]:
        name = anchor["file"]
        require(anchor["model"] == MODEL and anchor["repo"] == "cjcj" and
                name.startswith("packages/") and ".." not in Path(name).parts and
                name.endswith(".cj") and anchor["symbols"], f"bad anchor {name}")
        code = (root / name).read_text(encoding="utf8")
        code = re.sub(r"//[^\n]*", "", code)
        code = re.sub(r"/\*.*?\*/", lambda m: "\n" * m[0].count("\n"), code, flags=re.S)
        for symbol in anchor["symbols"]:
            decl = r"\b(?:class|struct|enum|let|const|func|var)\s+" + re.escape(symbol) + r"\b"
            require(re.search(decl, code), f"missing declaration {name} {symbol}")
            total += 1
        for pattern in anchor.get("patterns", []):
            require(re.search(pattern, code), f"source drift {name} /{pattern}/")
        stem = Path(name).stem
        require(stem not in files, f"duplicate source key {stem}")
        files[stem] = (name, code)
    print(f"[PASS] {len(files)} source files, {total} declared symbols and anchor patterns")
    return files


def tables(files):
    """Rebuild the decoder dictionary using actual schema and arena ordinals."""
    code = {k: v[1] for k, v in files.items()}
    numbers = {k: int(v) for k, v in re.findall(
        r"const (CHIRFB_\w+): UInt8 = (\d+)u8", code["CHIRFlatBufferSchema"])}
    rows = re.findall(r"case (ExprKind\.\w+(?: \| ExprKind\.\w+)*) => "
                      r"\((CHIRFB_CHIR_EXPR_KIND_\w+), (CHIRFB_EXPRESSION_ELEM_\w+)\)",
                      code["ChirArenaSerializer"])
    forward = {}
    for kinds, op, tag in rows:
        for kind in re.findall(r"ExprKind\.(\w+)", kinds):
            require(kind not in forward, f"duplicate opcode case {kind}")
            forward[kind] = numbers[op], numbers[tag]
    array = code["ChirFuncArena"].split("let arenaExprKinds:", 1)[1].split("]", 1)[0]
    arena = re.findall(r"ExprKind\.(\w+)", array)
    index = {k: int(v) for k, v in re.findall(r"case ExprKind\.(\w+) => (\d+)\b",
             code["Enums"].split("func ExprKindIndex(", 1)[1].split("func ExprKindName(", 1)[0])}
    require(len(arena) == len(index) and all(index[k] == i for i, k in enumerate(arena)),
            "arena kind ordinal mismatch")
    builder = code["ChirArenaDeserializer"].split("func BuildReadWireOpcodes()", 1)[1]
    skipped = set(re.findall(r"kind == ExprKind\.(\w+)", builder.split("continue", 1)[0]))
    aliases = {"INVOKESTATIC": "INVOKE", "TRY_INVOKESTATIC": "TRY_INVOKE"}
    require(skipped == set(aliases) | {"FORIN_RANGE", "FORIN_ITER", "FORIN_CLOSED_RANGE"},
            "decoder exclusions changed")
    canonical = set(arena[1:arena.index("INLINE_ASM")+1]) - skipped
    require(set(forward) == canonical | set(aliases), "missing or extra CHIR writer case")
    reverse = {forward[k][0]: (k, forward[k][1]) for k in canonical}
    require(len(reverse) == len(canonical), "non-unique canonical CHIR opcode")
    for kind, (op, tag) in forward.items():
        require(reverse[op] == (aliases.get(kind, kind), tag), f"wrong inverse for {kind}")
    for k, pair in dict(ADD=(25, 4), BRANCH=(2, 5), INVOKE=(74, 15), TRY_INVOKE=(6, 15)).items():
        require(forward[k] == pair, f"modeled opcode drift {k}")
    # FlatBuffers vtable offsets are 4 + 2 * builder field number.
    for table, prefix, count in (("Package", "CHIR_PACKAGE", 16), ("Expression", "EXPRESSION", 7)):
        builder = code["CHIRFlatBufferWriteBindings" + table].split("func Finish()", 1)[0]
        fields = re.findall(r"builder\.Add\w+\((\d+), (\w+)[,)]", builder)
        require(sorted(int(i) for i, _ in fields) == list(range(count)), f"bad {table} slots")
        for i, field in fields:
            symbol = f"CHIRFB_{prefix}_VT_{field.upper()}"
            offset = 4 + 2 * int(i)
            require(f"{symbol}: UInt16 = {offset}u16" in code["CHIRFlatBufferSchema"] and
                    re.search(r"\b" + symbol + r"\b", code["CHIRFlatBufferBindings" + table]),
                    f"schema mismatch for {field}")
    require(numbers["CHIRFB_VALUE_ELEM_LOCAL_VAR"] == 9, "unexpected local-var tag")
    print("[PASS] CHIR writer/schema/reader alignment for 16 package and 7 expression fields")
    modes = code["ASTModalInfo"]
    for mode, number in (("NOT", 0), ("FULL", 1), ("HALF", 2)):
        require(f"case {mode} => {number}u8" in modes and f"case {number}u8 => {mode}" in modes,
                f"local mode drift {mode}")
    print(f"[PASS] {len(reverse)} canonical CR01 opcodes, 2 static aliases and 3 CJO modes")


def findings(files):
    """Report only matched source paths. These do not change the proof verdict."""
    code = {k: v[1] for k, v in files.items()}

    def location(key, fragment):
        name, source = files[key]
        return f"{name}:{source.count(chr(10), 0, source.index(fragment))+1}"

    def report(sites, message):
        print("[FIND-UNSOUND]", " ".join(location(*s) for s in sites), message)

    # A writer-produced buffer has no table fields in bytes 4..7. Changing only
    # the identifier leaves structural and version checks unchanged.
    bindings = code["ModuleFormatReadBindings"].split("func VerifyPackageBuffer(", 1)[1].split("\n}", 1)[0]
    runtime = code["FlatBufferRuntime"].split("func VerifyBufferFromStart(", 1)[1].split("\n    }", 1)[0]
    if ('!VerifyForData("ast")' in code["ASTSerialization"] and
            "!VerifyPackageBuffer(data, verifier)" in code["ASTSerialization"] and
            "verifier.VerifyBuffer(" in bindings and "VerifyOffset(start)" in runtime and
            not re.search("Identifier|CJOF|VerifyCjoPackage|HasIdentifier|data\\[4\\]",
                          bindings + runtime + code["ASTSerialization"], re.I)):
        report([("ASTSerialization", "!VerifyPackageBuffer(data, verifier)"),
                ("ModuleFormatReadBindings", "return verifier.VerifyBuffer("),
                ("FlatBufferRuntime", "func VerifyBufferFromStart(")],
               "public ASTLoader.LoadPackageDepInfo accepts a structurally valid 2.3 header "
               "with CJOF replaced by XXXX. The main materializer checks CJOF.")

    if ('let stagedPath = finalPath + ".pending"' in code["CompilerInstance"] and
            "AtomicCopyFileToCache(staged, target)" in code["Driver"] and
            "FileUtil.ReadBinaryFileToBuffer(sourcePath)" in code["CGUObjectCache"]):
        report([("CompilerInstance", 'let stagedPath = finalPath + ".pending"'),
                ("Driver", "AtomicCopyFileToCache(staged, target)")],
               "overlapping writers to one cache path can publish a foreign generation. "
               "A stages, B replaces .pending, A commits B before B's backend succeeds.")

    if ("!instance.UpdateAndWriteCachedInfoToDisk()" in code["FrontendTool"] and
            "return WriteCachedInfoToPath(path)" in code["CompilerInstance"] and
            "File.writeTo(JoinPath(normalizedDir, fileName), buffer)" in code["FileUtil"]):
        report([("FrontendTool", "!instance.UpdateAndWriteCachedInfoToDisk()"),
                ("CompilerInstance", "return WriteCachedInfoToPath(path)"),
                ("FileUtil", "File.writeTo(JoinPath(normalizedDir, fileName), buffer)")],
               "standalone incremental frontend writes the final .cachedast directly. "
               "An interrupted write lacks the driver's atomic replacement guarantee.")

    if ("result += values[bestIndex]" in code["Option"] and
            "fileName = joinSortedStrings(sortedSrcFiles)" in code["Option"]):
        a, b = ["a.cj", "b.cjc.cj"], ["a.cjb.cj", "c.cj"]
        require(a != b and "".join(sorted(a)) == "".join(sorted(b)), "invalid path witness")
        report([("Option", "result += values[bestIndex]"),
                ("Option", "fileName = joinSortedStrings(sortedSrcFiles)")],
               f"non-package cache naming aliases {a} and {b} before hashing. "
               "This demonstrates a path alias only, not a proven stale reuse.")
    print("[SCOPE]", location("IncrementalScopeAnalysis", "PackageInputHash(args.srcPackage)"),
          "the actual specs gate uses UInt64 equality. A semantic collision is modeled, "
          "not an observed digest collision.")


def tlc(work, mutant, cfg, bfs):
    java = os.environ.get("JAVA") or (str(TLC / "jre/bin/java") if (TLC / "jre/bin/java").is_file() else shutil.which("java"))
    jar = next((p for p in (os.environ.get("TLA2TOOLS_JAR"), str(TLC / "tla2tools.jar"), "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), None)
    require(bool(java) and bool(jar), "need java and tla2tools.jar")
    (work / f"{MODEL}.cfg").write_text(cfg.replace('"none"', f'"{mutant}"'))
    cmd = [str(java), "-XX:-UsePerfData", "-XX:+UseParallelGC", "-XX:ActiveProcessorCount=2",
           "-XX:TieredStopAtLevel=1", "-Xmx384m", "-Djava.io.tmpdir=" + str(work),
           "-Duser.home=" + str(work), "-cp", str(jar), "tlc2.TLC", "-workers", "1",
           "-seed", "21", "-fp", "0", "-cleanup", "-noGenerateSpecTE", "-metadir",
           str(work / "meta"), "-config", MODEL + ".cfg", MODEL + ".tla"]
    result = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=120,
                            env=dict(os.environ, TMPDIR=str(work), HOME=str(work)))
    log = result.stdout + result.stderr
    if mutant != "none":
        require(result.returncode != 0 and
                f"Invariant {CONTROLS[mutant]} is violated" in log and
                "behavior up to this point" in log, f"unexpected TLC control {mutant}\n{log}")
        return f"[NEG] TLC + BFS {mutant} detected by {bfs}"
    counts = re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found, 0 states left", log)
    depth = re.search(r"depth of the complete state graph search is (\d+)", log)
    require(result.returncode == 0 and "No error has been found" in log and counts and depth, log)
    actual = tuple(int(n.replace(",", "")) for n in (*counts.groups(), depth[1]))
    require(actual == bfs, f"state counts differ TLC {actual}, BFS {bfs}")
    return f"[PASS] TLC = BFS {actual[0]} generated, {actual[1]} distinct, depth {actual[2]}"


def main():
    start = monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cjcj", type=Path, default=os.environ.get("CJCJ_ROOT") or DEFAULT,
                        help="read-only cjcj source root (overrides CJCJ_ROOT)")
    root = parser.parse_args().cjcj.expanduser().resolve()
    files = sources(root)
    tables(files)
    findings(files)
    cfg = (HERE / f"{MODEL}.cfg").read_text()
    require(cfg.count('Mutant = "none"') == 1, "baseline must disable mutations")
    def verify(name):
        with TemporaryDirectory(dir=HERE, prefix=".tlc-") as tmp:
            work = Path(tmp)
            shutil.copyfile(HERE / f"{MODEL}.tla", work / f"{MODEL}.tla")
            return tlc(work, name, cfg, explore(name))

    print(verify("none"))
    with ThreadPoolExecutor(max_workers=3) as pool:
        for message in pool.map(verify, CONTROLS):
            print(message)
    from check_spec_chir_cjo_roundtrip_smt import main as proofs
    proofs()
    print(f"[PASS] {MODEL} in {monotonic()-start:.2f}s")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, ValueError, KeyError, ImportError, subprocess.SubprocessError) as e:
        sys.exit(f"[FAIL] {e}")
