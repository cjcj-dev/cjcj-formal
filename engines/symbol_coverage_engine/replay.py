#!/usr/bin/env python3
"""Optional evidence refresh for the local wave29 checkout. Runs trusted suites read-only."""

import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from symbol_coverage import BUILD, FORMAL, HERE, REPOS, digest, fingerprint, sources

TMP = BUILD / ".tmp_work"
ROOTS = {k: BUILD / wt for k, (_, wt, _) in REPOS.items()}
ROOTS["llvm"] = Path(os.environ.get("LLVM_ROOT", BUILD / "wt_010_fix_w25_llvm"))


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
        if label.startswith(("tla/", "llvm_smt", "cbmc")):
            copy = Path(td) / "copy"
            shutil.copytree(script.parent, copy, symlinks=True)
            cmd[cmd.index("--chdir") : cmd.index("--chdir")] = ["--bind", str(copy), str(script.parent)]
        env.update(
            JAVA="/tmp/npt_tlc_dl/jre/bin/java",
            TLA2TOOLS_JAR="/tmp/npt_tlc_dl/tla2tools.jar",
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
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900 if label.startswith("cbmc") else 155, env=env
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
            record["commands"] = [json.loads(f.read_text()) for f in Path(td).glob("gcc-*.json")]
        target.write_text(json.dumps(record, ensure_ascii=False))
        print(label, rc, flush=True)


def jobs():
    for rel in re.findall(
        r'ROOT / "((?:tla|cbmc|llvm_smt)/[^"]+\.py)"', (FORMAL / "scripts/verify_all.py").read_text()
    ):
        file = FORMAL / rel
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


if __name__ == "__main__":
    (HERE / "runs").mkdir(exist_ok=True)
    index = HERE / "runs" / "sources.json"
    before = {k + "/" + rel: digest(p) for k, rel, p in sources()}
    if sys.argv[1:] and (not index.exists() or json.loads(index.read_text()) != before):
        sys.exit("The source snapshot changed. Refresh all runs together.")
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        list(pool.map(execute, jobs()))
    if before != {k + "/" + rel: digest(p) for k, rel, p in sources()}:
        sys.exit("Sources changed during replay. Discard these results.")
    index.write_text(json.dumps(before, sort_keys=True))
