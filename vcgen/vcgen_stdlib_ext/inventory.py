"""Read-only adapter to the pinned symbol inventory."""

from collections import defaultdict
import json
import re
import bisect
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as sc
from symbol_coverage import extract_symbols, lex, delimiters, resolve

ROOT = Path(os.getenv("STDLIB_ROOT", Path(__file__).resolve().parents[3] / "cangjie-runtime")).resolve()
PREFIX = Path(sc.REPOS["stdlib"][2])
REPO = "cangjie-runtime"
SUITE = "vcgen_stdlib_ext"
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
    if not native and "quote" in tokens:
        # Same template exclusion as extract_symbols. A quoted brace
        # need not have a partner in this declaration (ast/types.cj).
        keep = []
        skip = 0
        for i, w in enumerate(tokens):
            if i < skip:
                continue
            if w == "quote" and tokens[i + 1 : i + 2] == ["("] and i + 1 in pairs:
                skip = pairs[i + 1] + 1
            else:
                keep.append(i)
        tokens, pos = [tokens[i] for i in keep], [pos[i] for i in keep]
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


BASE = HERE.parent / "vcgen_stdlib" / "anchors.json"


def index(path=BASE):
    by_file = defaultdict(list)
    for a in json.loads(path.read_text())["anchors"]:
        if a["repo"] != REPO:
            raise ValueError(a)
        by_file[a["file"]].append(a)
    return by_file


def locate(rows, a):
    match, status = resolve(rows, a["symbol"], {a["line"]})
    if status != "matched" or len(match) != 1 or not match[0]["has_body"]:
        raise ValueError((status, a))
    return match[0]


def remaining(rows, prior):
    used = {id(locate(rows, a)) for a in prior}
    if len(used) != len(prior):
        raise ValueError("duplicate")
    return [r for r in rows if r["has_body"] and id(r) not in used]


def anchor(rel, r, rows, lines):
    name = r["name"]
    if r["kind"] == "operator func":
        name = r["signature"].split("func", 1)[1].split("(", 1)[0].strip()
        if r["name"] == "()":
            name = "()"
        name = "func " + name
    elif r["kind"] == "~init":
        name = "~init("
    line = r["line"]
    if resolve(rows, name, {line}) != ([r], "matched"):
        return None
    tag = re.sub("[^a-zA-Z0-9_]", "_", rel[len(str(PREFIX)) + 1 : -3] + "_" + r["qualified"])
    pattern = lines[line - 1].strip()[:100]
    a = dict(
        model=f"stdext_{tag}_L{line}", repo=REPO, file=rel, line=line, symbol=name, pattern=pattern
    )
    if r["kind"] == "primary init":
        # One source target and one engine reference. The primary constructor
        # is spelled Owner(...) in Cangjie and indexed under Owner.init.
        ctor = r["signature"].split("(", 1)[0].strip()
        if r["qualified"].split(".")[-2] != ctor or ctor not in lines[line - 1]:
            raise ValueError(a)
        a["targets"] = [dict(file=rel, line=line, symbol=ctor, pattern=pattern)]
    if locate(rows, a) is not r:
        raise ValueError(a)
    return a
