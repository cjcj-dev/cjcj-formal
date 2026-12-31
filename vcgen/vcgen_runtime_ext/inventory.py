from bisect import bisect_left
from collections import defaultdict
import json
import re

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import cjparse
from symbol_coverage import delimiters, extract_symbols, lex, production, resolve

ROOT = Path(os.environ.get("RT_ROOT", Path(__file__).resolve().parents[3] / "cjcj-runtime"))


def files():
    for path in sorted((ROOT / "packages").glob("rt_*/**/*")):
        rel = path.relative_to(ROOT)
        if production(rel) and path.is_file():
            yield str(rel)


def read(rel):
    source = (ROOT / rel).read_bytes().decode("utf-8-sig")
    return source, extract_symbols(source, native=not rel.endswith(".cj"))


HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "vcgen_runtime" / "anchors.json"
REPO = "cjcj-runtime"
SUITE = "vcgen_runtime_ext"


def index(manifest):
    data = json.loads(manifest.read_text())
    if data["repo"] != REPO:
        raise ValueError("invalid manifest repository")
    by_file = defaultdict(list)
    for a in data["anchors"]:
        if a["repo"] != REPO:
            raise ValueError("invalid anchor repository")
        by_file[a["file"]].append(a)
    return by_file


def locate(rows, anchor):
    chosen, status = resolve(rows, anchor["symbol"], {anchor["line"]})
    if status != "matched" or len(chosen) != 1 or not chosen[0]["has_body"]:
        raise ValueError((status, anchor))
    return chosen[0]


def remaining(rows, prior):
    seen = {id(locate(rows, a)) for a in prior}
    if len(seen) != len(prior):
        raise ValueError("duplicate base symbol")
    return [r for r in rows if r["has_body"] and id(r) not in seen]


def parse(source, rows):
    """Require the AST parser and coverage lexer to agree on both ends."""
    words, positions = lex(source)
    mates = delimiters(words)
    nl = [m.start() for m in re.finditer("\n", source)]

    def line(pos):
        return bisect_left(nl, pos) + 1

    for r in rows:
        start = (nl[r["line"] - 2] + 1 if r["line"] > 1 else 0) + r["column"] - 1
        first = bisect_left(positions, start)
        brace = words.index("{", first)
        end = positions[mates[brace]]
        if (
            positions[first] != start
            or line(end) != r["end_line"]
            or (" ".join(source[start : positions[brace]].split()) != r["signature"])
        ):
            raise ValueError(r)
        try:
            toks = cjparse.lex(source, start)
            p = cjparse.P(toks, line)
            fn = p.func()
            if p.i != len(toks) or toks[-1][2] != end:
                raise ValueError(r)
            yield r, fn, p.text
        except cjparse.PErr:
            yield r, None, {}


def anchor(rel, row, lines):
    stem = re.sub(r"\W", "_", rel[9:-3])
    slug = re.sub(r"\W", "_", row["qualified"])
    return dict(
        model=f"rtx_{stem}_{slug}_L{row['line']}",
        repo=REPO,
        file=rel,
        line=row["line"],
        symbol=row["name"],
        pattern=lines[row["line"] - 1].strip()[:96],
    )
