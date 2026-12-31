"""Read-only adapter to the pinned symbol inventory."""

import bisect
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as sc
from symbol_coverage import extract_symbols, lex, delimiters, resolve as resolve

ROOT = Path(os.getenv("STDLIB_ROOT", Path(__file__).resolve().parents[3] / "cangjie-runtime")).resolve()
PREFIX = Path(sc.REPOS["stdlib"][2])
REPO = "cangjie-runtime"
SUITE = "vcgen_stdlib"
HERE = Path(__file__).resolve().parent


def paths():
    return sorted(
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / PREFIX).rglob("*")
        if p.is_file() and sc.production(p.relative_to(ROOT))
    )


def scan(rel):
    src = (ROOT / rel).read_text(encoding="utf-8-sig")
    native = not rel.endswith(".cj")
    rows = extract_symbols(src, native=native)
    tokens, pos = lex(src, native=native)
    pairs = delimiters(tokens)
    lines = src.split("\n")
    starts = [0]
    for l in lines:
        starts.append(starts[-1] + len(l) + 1)
    for row in rows:
        if not row["has_body"]:
            continue
        start = starts[row["line"] - 1] + row["column"] - 1
        i = bisect.bisect_left(pos, start)
        # Cross-check declaration span against the engine (including inline defaults).
        while i < len(tokens) and pos[i] < starts[row["end_line"]]:
            if (
                tokens[i] == "{"
                and i in pairs
                and starts[row["end_line"] - 1] <= pos[pairs[i]] < starts[row["end_line"]]
                and " ".join(src[start : pos[i]].split()) == row["signature"]
            ):
                row["span"] = (pos[i] + 1, pos[pairs[i]])
                break
            i += 1
    return src, rows, sc.package("stdlib", rel, src)[0]
