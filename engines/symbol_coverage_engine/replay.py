#!/usr/bin/env python3
"""Refresh model evidence from registered suites. Runs trusted suites read-only."""

import concurrent.futures
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
from itertools import chain
from pathlib import Path

from symbol_coverage import FORMAL, HERE, REPOS, checkout, digest, fingerprint, sources

sys.path.insert(0, str(FORMAL / "scripts"))
from stdlib_layout import witness_root

TMP = HERE / "runs"
ROOTS = {k: checkout(k) for k in REPOS}
ROOTS["llvm"] = Path(os.environ.get("LLVM_ROOT", FORMAL / "repos/cjcj-llvm")).resolve()


def execute(task):
    label, script, args = task
    target = HERE / "runs" / label.replace("/", "__")
    if sys.argv[1:] and not re.search(sys.argv[1], label):
        return
    with tempfile.TemporaryDirectory() as td:
        env = dict(
            os.environ,
            TMPDIR=str(TMP),
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONUNBUFFERED="1",
            JAVA_TOOL_OPTIONS="-XX:ActiveProcessorCount=2 -Xmx768m -Djava.io.tmpdir=" + str(TMP),
        )
        if label.startswith("cbmc"):
            env["PATH"] = str(HERE / "instrument") + ":" + env["PATH"]
        cmd = [
            "bwrap",
            "--die-with-parent",
            "--unshare-net",
            "--ro-bind",
            "/",
            "/",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--bind",
            td,
            str(TMP),
            "--chdir",
            str(TMP),
            sys.executable,
            "-B",
            str(script),
            *args,
        ]
        if label.startswith(("tla/", "llvm_smt", "vcgen/", "cbmc")):
            copy = Path(td) / "copy"
            shutil.copytree(script.parent, copy, symlinks=True)
            cmd[cmd.index("--chdir") : cmd.index("--chdir")] = ["--bind", str(copy), str(script.parent)]
        env.update(
            FORMAL_ROOT=str(FORMAL),
            CJCJ_ROOT=str(ROOTS["cjcj"]),
            CJCJ=str(ROOTS["cjcj"]),
            RT_ROOT=str(ROOTS["rt"]),
            RUNTIME_ROOT=str(ROOTS["rt"]),
            CJCJ_RUNTIME=str(ROOTS["rt"]),
            STDLIB_ROOT=str(ROOTS["stdlib"]),
            STDX_ROOT=str(ROOTS["stdx"]),
            TOOLS_ROOT=str(ROOTS["tools"]),
            CJCJ_TOOLS_ROOT=str(ROOTS["tools"]),
            LLVM_ROOT=str(ROOTS["llvm"]),
            CJ_LLVM_SRC=str(ROOTS["llvm"]),
        )
        try:
            p = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=900 if label.startswith(("cbmc", "vcgen/")) else 155,
                env=env,
            )
            rc = p.returncode
            log = p.stdout
        except subprocess.TimeoutExpired as e:
            rc = 124
            log = e.stdout or b""
        record = dict(
            script=str(script),
            args=args,
            exit_code=rc,
            suite_hash=fingerprint(script.parent),
            stdout=log.decode(errors="replace"),
        )
        if label.startswith("cbmc"):
            # native_profiles replays these compiler arguments after the view expires.
            record["stdlib_root"] = str(ROOTS["stdlib"])
            record["commands"] = [json.loads(f.read_text()) for f in Path(td).glob("gcc-*.json")]
        target.write_text(json.dumps(record, ensure_ascii=False))
        print(label, rc, flush=True)


def jobs():
    registry = runpy.run_path(str(FORMAL / "scripts/verify_all.py"))
    groups = ("BFS_SCRIPTS", "CBMC_SCRIPTS", "SMT_SCRIPTS", "VCGEN_SCRIPTS")
    # Several steps can share one script.
    for file in dict.fromkeys(file for _, file in chain.from_iterable(registry[group] for group in groups)):
        rel = file.relative_to(FORMAL).as_posix()
        if not (file.parent / "anchors.json").is_file() and "existing" not in rel:
            continue
        flags = set(re.findall(r"""['"](--[\w-]+)['"]""", file.read_text()))
        args = ["--cc", "gcc"] if rel.startswith("cbmc/") and "--cc" in flags else []
        for key, root in ROOTS.items():
            opt = "--" + key
            if key == "rt" and "--runtime" in flags and opt not in flags:
                opt = "--runtime"
            if opt in flags:
                args.extend([opt, str(root)])
        yield str(file.parent.relative_to(FORMAL)), file, args


def main():
    (HERE / "runs").mkdir(exist_ok=True)
    index = HERE / "runs" / "sources.json"
    before = {k + "/" + rel: digest(p) for k, rel, p in sources()}
    if sys.argv[1:] and (not index.exists() or json.loads(index.read_text()) != before):
        sys.exit("The source snapshot changed. Refresh all runs together.")
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        # VCGen already fans out to a pool of solver processes per runner.
        tasks = list(jobs())
        list(pool.map(execute, (t for t in tasks if not t[0].startswith("vcgen/"))))
    for task in tasks:
        if task[0].startswith("vcgen/"):
            execute(task)
    if before != {k + "/" + rel: digest(p) for k, rel, p in sources()}:
        sys.exit("Sources changed during replay. Discard these results.")
    index.write_text(json.dumps(before, sort_keys=True))


if __name__ == "__main__":
    with witness_root(ROOTS["stdlib"]) as stdlib:
        ROOTS["stdlib"] = stdlib
        main()
