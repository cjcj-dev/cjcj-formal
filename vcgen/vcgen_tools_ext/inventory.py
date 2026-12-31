import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
from symbol_coverage import delimiters, extract_symbols, lex, production, resolve

__all__ = [
    "production",
    "extract_symbols",
    "lex",
    "delimiters",
    "resolve",
    "files",
    "read",
    "FORMAL",
    "ROOT",
]
ROOT = Path(os.environ.get("TOOLS_ROOT", Path(__file__).resolve().parents[3] / "cjcj-tools"))


def files():
    for path in sorted((ROOT / "packages").rglob("*")):
        rel = path.relative_to(ROOT)
        if production(rel) and path.is_file():
            yield str(rel)


def read(rel):
    source = (ROOT / rel).read_bytes().decode("utf-8-sig")
    return source, extract_symbols(source, native=not rel.endswith(".cj"))

import hashlib
import json
import re
from collections import defaultdict

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "vcgen_tools"
SUITE = HERE.name
REPO = "cjcj-tools"


def selector(rows, row):
    for ref in (row["name"], "func " + row["name"] + "("):
        found, why = resolve(rows, ref, {row["line"]})
        if why == "matched" and found == [row]:
            return ref


def candidates():
    """Enumerate the full complement, excluding baseline by resolved identity."""
    from syntax import bodies
    old = defaultdict(list)
    for a in json.loads((BASE / "anchors.json").read_text())["anchors"]:
        old[a["file"]].append(a)
    for rel in files():
        src, rows = read(rel)
        excluded = set()
        for a in old.pop(rel, []):
            found, why = resolve(rows, a["symbol"], {a["line"]})
            if why != "matched" or len(found) != 1 or not found[0]["has_body"]:
                raise ValueError((a, why))
            excluded.add(id(found[0]))
        if not rel.endswith(".cj"):
            continue
        lines = src.split("\n")
        for row, body in bodies(src, [s for s in rows if id(s) not in excluded]):
            line = row["line"]
            short = re.sub(r"\W+", "_", row["qualified"]).strip("_")
            prefix = hashlib.sha256(rel.encode()).hexdigest()[:10]
            a = dict(model=f"ext_{prefix}_{line}_{short}",repo=REPO,file=rel,line=line,
                     symbol=selector(rows,row),pattern=lines[line-1].strip()[:120])
            yield a,row,body
    if old:
        raise ValueError(f"missing baseline files {list(old)}")
