"""Optional integration checks for the compiler and SDK installed in this workspace."""
import os
import re
import subprocess
import tempfile
from pathlib import Path

repo = Path(os.getenv("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj"))
sdk = Path(os.getenv("SEMA_SDK", "/root/cj_build/v010_work/v5_build/stage1_sdk/cangjie"))
here = Path(__file__).resolve().parent
compiler = repo / "target/release/bin/cjc"
env = dict(os.environ, TMPDIR="/root/cj_build/.tmp_work", CANGJIE_HOME=str(sdk),
           PATH=f"{sdk}/bin:{os.environ['PATH']}",
           LD_LIBRARY_PATH=f"{sdk}/runtime/lib/linux_x86_64_cjnative:{sdk}/tools/lib")
# These expectations record the observed behavior of the pinned build, including gaps.
tests = {
    "matrix": (0, ""), "partial": (1, "(One(true), true) is not covered"),
    "unreachable": (0, "unreachable pattern"), "guard": (1, "variable 'x' is used before initialization"),
    "guardwild": (0, ""), "ctor": (1, "uninitialized member variable"),
    "super": (1, "constructor"), "positive": (0, ""),
    "../double": (1, "initialized 'let'"), "files": (1, "file circular dependency"),
    "constwrite": (0, ""), "constinc": (0, ""), "constread": (1, "expected 'const' expression"),
    "bound": (1, "bound.cj:3:15:"), "distinct": (1, "distinct.cj:3:21:"),
    "variance": (0, ""), "invariant": (1, "mismatched types"),
    "aliascycle": (1, "type cycle detected"), "aliasshare": (0, ""),
}
failed = []
for name, (rc, needle) in tests.items():
    with tempfile.TemporaryDirectory(dir=env["TMPDIR"]) as tmp:
        sources = ["-p", here / name] if name == "files" else [(here / (name + ".cj")).resolve()]
        p = subprocess.run([compiler, "--output-type=staticlib", *sources], cwd=tmp, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=90)
        out = re.sub(r"\x1b\[[0-9;]*m", "", p.stdout)
        if p.returncode != rc or needle not in out:
            failed.append(name)
            print("FAIL", name, p.returncode, out)
        else:
            print("PASS", name, p.returncode, needle, flush=True)
if failed:
    raise SystemExit("unexpected compiler results: " + str(failed))
print("All", len(tests), "compiler probes matched")
