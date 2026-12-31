#!/usr/bin/env python3
"""Offline codegen checks. Requires Python 3.10+ and z3-solver."""

import json
import os
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
from evidence import replay
from models import Suite, abi, debug, eh, layout, require, rtti

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj"))


def sources():
    doc = json.loads((HERE / "anchors.json").read_text())
    require(doc["repo"] == "cjcj", "wrong repo")
    files = {}
    new = patterns = symbols = 0
    for a in doc["anchors"]:
        path = Path(a["file"])
        require(
            path.parent == Path("packages/codegen/src")
            and path.suffix == ".cj"
            and path.stem not in files
            and a["repo"] == "cjcj",
            str(path),
        )
        source = files[path.stem] = (ROOT / path).read_text()
        require(
            a["model"] in {"layout", "abi", "rtti", "eh", "debug"} and a["symbols"] and a["patterns"],
            str(path),
        )
        for sym in a["symbols"]:
            require(
                re.search(r"\b(?:func|let|class|struct|prop) " + re.escape(sym) + r"\b", source),
                f"missing {path} {sym}",
            )
            symbols += 1
        lines = source.splitlines()
        for n, regex in zip(a["lines"], a["patterns"], strict=True):
            require(regex and re.fullmatch(regex, lines[n - 1].strip()), f"source drift {path}:{n}")
            patterns += 1
        new += not a["previously_anchored"]
    require(new >= 30, "insufficient new anchors")
    print(
        f"Source checks passed for {len(files)} files ({new} new), {symbols} declarations, {patterns} lines"
    )
    return files


def main():
    src = sources()
    suite = Suite()
    for group in (layout, abi, rtti, eh, debug):
        group(suite, src)
    replay(HERE / "probe", src, suite)
    require(suite.violations >= 6, "missing negative controls")
    print(
        f"PASS  {suite.proofs} UNSAT proofs, {suite.violations} expected SAT violations, all fixture checks"
    )


if __name__ == "__main__":
    main()
