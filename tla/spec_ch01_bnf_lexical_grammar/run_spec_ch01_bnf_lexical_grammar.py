#!/usr/bin/env python3
"""Run the model checks and report cjcj differences without gating on conformance."""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

sys.dont_write_bytecode = True
from comparison import HERE, Audit
from grammar import CONTEXT, FLT_SUFFIX, HARD, INT_SUFFIX, LAYERS, ONCE
from model_bfs import bfs

DEFAULT = "repos/cjcj"
DOCS = Path(os.getenv('CANGJIE_SPEC_DOCS', 'repos/cangjie-spec/docs'))
PINS = {
    "Chapter_01_Lexical_Structure.md": "19828c17542d9520e7548321a3539b0b1bbf98ed135d605930cf33d912e3d3e7",
    "Chapter_Appendix_BNF.md": "e1da90956ebe86d3a12e4e5be819e749385ac4124c1f8e736c2fcc8acb39d914",
}


def check_transcription():
    if not DOCS.is_dir():
        print("[SPEC] offline, using frozen grammar.py and RULES.md")
        return
    chapter, appendix = [(DOCS / name).read_text().splitlines() for name in PINS]
    for name, digest in PINS.items():
        if sha256((DOCS / name).read_bytes()).hexdigest() != digest:
            print(f"[DRIFT] {name} changed, recheck citations against RULES.md")

    def words(rows):
        return set(" ".join(rows).replace("|", " ").split())

    if HARD != words(chapter[87:110]) or CONTEXT != words(chapter[121:125]):
        raise ValueError("Chapter 1 keyword tables differ from grammar.py")
    for rows, suffixes in ((chapter[260:263], INT_SUFFIX), (chapter[335:338], FLT_SUFFIX)):
        if set(re.findall(r"'(\w+)'", " ".join(rows))) != set(suffixes):
            raise ValueError("Chapter 1 suffix transcription mismatch")
    symbols = dict(re.findall(r"^(\w+):\s*'([^']+)'", "\n".join(appendix[29:184]), re.MULTILINE))
    rules = dict(re.findall(r"^(\w+)\s*:\s*([^;]+);", "\n".join(appendix[1134:1705]), re.MULTILINE))
    # Walk the actual chain of nonterminals, expanding operator alternatives.
    # assignmentExpression has three LHS alternatives and a bare flowExpression.
    current = "assignmentExpression"
    for rank, layer in enumerate(LAYERS):
        body = rules[current].strip()
        tighter = body.split("|")[-1].strip() if rank == 0 else body.split()[0]

        def expand(match):
            return rules[match[0]]

        expanded = re.sub(r"\b\w+Operator\b", expand, body).replace("QUEST QUEST", "COALESCING")
        symbols["COALESCING"] = symbols["QUEST"] * 2
        terminals = set(re.findall(r"\b[A-Z][A-Z_]+\b", expanded)) - {"NL", "COLON"}
        if {symbols[t] for t in terminals} != set(layer) or (body.endswith(")*") != (rank not in ONCE)):
            raise ValueError(f"BNF layer differs from grammar.py at {current}")
        current = tighter
    if current != "prefixUnaryExpression":
        raise ValueError("BNF infix ladder incomplete")
    print("[SPEC] Chapter 01 keywords and suffixes, BNF operator spellings, layers and repetition checked")


def run_tlc(tmp, env, count):
    tools = Path(os.getenv("TLC_HOME", ".tools/tla"))
    jar_env = os.getenv("TLA2TOOLS_JAR")
    jar = next((Path(p) for p in (jar_env, tools / "tla2tools.jar", Path("/usr/local/lib/tla2tools.jar"), Path("/usr/share/java/tla2tools.jar")) if p and Path(p).is_file()), None)
    java = os.getenv("JAVA") or (str(tools / "jre/bin/java") if (tools / "jre/bin/java").is_file() else shutil.which("java"))
    if not java or not jar:
        print("[SKIP] TLC unavailable, BFS and SMT still required")
        return
    for fault, expected in enumerate(("", "Soundness", "Completeness")):
        wd = tmp / f"tlc{fault}"
        wd.mkdir()
        shutil.copyfile(HERE / "SpecLexBnf.tla", wd / "SpecLexBnf.tla")
        cfg = (HERE / "SpecLexBnf.cfg").read_text().replace("Fault = 0", f"Fault = {fault}")
        (wd / "SpecLexBnf.cfg").write_text(cfg)
        cmd = [
            java,
            "-XX:-UsePerfData",
            "-XX:+UseParallelGC",
            "-Xmx384m",
            f"-Djava.io.tmpdir={wd}",
            f"-Duser.home={wd}",
            "-cp",
            jar,
            "tlc2.TLC",
            "-workers",
            "1",
            "-metadir",
            wd / "states",
            "SpecLexBnf",
        ]
        result = subprocess.run(
            cmd,
            check=False,
            env=env,
            cwd=wd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=120,
        )
        output = result.stdout
        if fault:
            if result.returncode == 0 or f"Invariant {expected} is violated" not in output:
                raise RuntimeError(output)
            print(f"[CONTROL] TLC fault {fault} violated {expected}")
        else:
            if (
                result.returncode
                or "No error has been found" not in output
                or not re.search(rf"\b{count} distinct states found", output)
            ):
                raise RuntimeError(output)
            print(f"[PASS] TLC checked both directions, {count} distinct states agree with BFS")


def compiler_probe(root, tmp, env):
    libs = ("parse", "ast", "lex", "basic", "option", "utils", "flatbuffers")
    release = root / "target/release"
    sdk = Path(os.getenv("CANGJIE_HOME") or os.getenv("CANGJIE_HOME", "sdk"))
    if not sdk.is_dir():
        print(f"[SKIP] runtime comparison requires SDK at {sdk}, source audit remains active")
        return None
    compiler = release / "bin/cjc"
    if not compiler.is_file():
        compiler = sdk / "bin/cjc"
    shim = root / "runtime_shim/cjc_runtime_config.o"
    binary = tmp / "probe"
    cmd = [compiler, HERE / "Probe.cj"]
    paths = [compiler, shim]
    for lib in libs:
        name = lib + "@cjcj"
        folder = release / name
        paths.extend([folder / (name + ".cjo"), folder / ("lib" + name + ".a")])
        cmd.extend(["--import-path", folder, "-L", folder, "-l", name])
    cmd.extend(["--link-option", shim, "-o", binary])
    for p in paths:
        if not p.is_file():
            print(f"[SKIP] runtime comparison requires {p}, source audit remains active")
            return None
    libpath = [sdk / "runtime/lib/linux_x86_64_cjnative", sdk / "tools/lib"]
    child = dict(
        env,
        CANGJIE_HOME=str(sdk),
        LD_LIBRARY_PATH=":".join([*map(str, libpath), os.getenv("LD_LIBRARY_PATH", "")]),
    )
    result = subprocess.run(
        cmd,
        check=False,
        cwd=tmp,
        env=child,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=120,
    )
    if result.returncode:
        raise RuntimeError(f"Failed to link cjcj probe\n{result.stdout[-2000:]}")
    return binary, child


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cjcj",
        type=Path,
        default=os.environ.get("CJCJ_ROOT") or DEFAULT,
        help="cjcj checkout root (overrides CJCJ_ROOT)",
    )
    root = parser.parse_args().cjcj.expanduser().resolve()
    start = time.monotonic()
    check_transcription()
    audit = Audit(root)
    audit.tables()
    count = bfs()
    bfs(1)
    bfs(2)
    with tempfile.TemporaryDirectory(dir=HERE, prefix=".check-") as work:
        tmp = Path(work)
        env = dict(
            os.environ,
            HOME=work,
            TMPDIR=work,
            TEMP=work,
            TMP=work,
            XDG_CACHE_HOME=work,
            PYTHONDONTWRITEBYTECODE="1",
        )
        with ThreadPoolExecutor(max_workers=2) as pool:
            probe = pool.submit(compiler_probe, root, tmp, env)
            tlc = pool.submit(run_tlc, tmp, env, count)
            sys.stdout.flush()
            subprocess.run(
                [sys.executable, "-B", HERE / "check_spec_lex_bnf_smt.py"], cwd=HERE, env=env, check=True
            )
            tlc.result()
            link = probe.result()
            if link:
                audit.compare(*link)
    audit.report()
    print(f"[PASS] verification complete in {time.monotonic() - start:.2f}s")


if __name__ == "__main__":
    main()
