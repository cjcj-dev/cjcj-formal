#!/usr/bin/env python3
import sys

sys.dont_write_bytecode = True
from core import FORMAL, HERE, Path, ROOT, SUITE, json, sc, source, symbols
import tempfile, subprocess, shutil

manifest = json.loads((HERE / "anchors.json").read_text())
rows = manifest["anchors"]
if len({r["model"] for r in rows}) != len(rows):
    raise RuntimeError("duplicate model")
entries = list(sc.entries(manifest))
if len(entries) != len(rows):
    raise RuntimeError("coverage manifest count mismatch")
for repo, path, scope, r in entries:
    if repo != "cjcj" or not sc.production(Path(path)) or scope != r["model"]:
        raise RuntimeError((repo, path, scope))
    file = r["file"].removeprefix("packages/chir/src/").removesuffix(".cj")
    ((name, lines),) = sc.references(r)
    found, status = sc.resolve(symbols(file), name, lines)
    if (
        status != "matched"
        or len(found) != 1
        or found[0]["qualified"] != name
        or found[0]["line"] != r["line"]
    ):
        raise RuntimeError((r, status))
    if r["pattern"] not in source(file).splitlines()[r["line"] - 1]:
        raise RuntimeError(r)
print(
    f"symbol_coverage.py: {len(rows)}/{len(rows)} exact, {len(set((r['file'],r['line']) for r in rows))} declarations, 0 ambiguous, 0 line_mismatch",
    flush=True,
)
# The checker discovers manifests only relative to its own __file__.
with tempfile.TemporaryDirectory(dir=HERE) as tmp:
    stage = Path(tmp)
    (stage / "scripts").mkdir()
    (stage / "llvm_smt" / SUITE).mkdir(parents=True)
    checker = stage / "scripts/check_source_anchors.py"
    shutil.copyfile(FORMAL / "scripts" / checker.name, checker)
    shutil.copyfile(HERE / "anchors.json", stage / "llvm_smt" / SUITE / "anchors.json")
    subprocess.run(
        [sys.executable, "-B", checker, "--no-siblings", "--require-all", "--cjcj", ROOT], check=True
    )
