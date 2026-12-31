"""Discover actual stdx declarations, subtract both manifests by declaration identity."""

import sys

sys.dont_write_bytecode = True

import json
import os
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUITE = HERE.name
ROOT = Path(os.environ.get("STDX_ROOT", Path(__file__).resolve().parents[3] / "cangjie-stdx"))
FORMAL = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(FORMAL / "engines/symbol_coverage_engine"), str(FORMAL / "scripts")]
from check_source_anchors import symbol_present
from symbol_coverage import (
    delimiters,
    entries,
    extract_symbols,
    lex,
    references,
    resolve,
)

BASE = ("vcgen_stdx_cj", "vcgen_stdx")


def files():
    for base, dirs, names in os.walk(ROOT / "src/stdx"):
        rel = Path(base).relative_to(ROOT)
        dirs[:] = sorted(
            d for d in dirs if str(rel / d) not in {"src/stdx/crypto", "src/stdx/net/tls"}
        )
        for name in sorted(names):
            if name.endswith(".cj") and (ROOT / rel / name).is_file():
                yield str(rel / name)


def baselines():
    by_file = defaultdict(list)
    scope = set(files())
    for suite in BASE:
        path = HERE.parent / suite / "anchors.json"
        for repo, rel, _, a in entries(json.loads(path.read_text())):
            if repo != "stdx":
                raise ValueError(a)
            if rel in scope:
                (ref,) = references(a)
                by_file[rel].append((suite, ref))
    return by_file


def read(rel, prior):
    source = (ROOT / rel).read_bytes().decode("utf-8-sig")
    rows = extract_symbols(source, native=False)
    used = defaultdict(set)
    stats = Counter(files=1, declarations=len(rows), bodies=sum(r["has_body"] for r in rows))
    for suite, (selector, lines) in prior:
        hits, status = resolve(rows, selector, lines)
        if status != "matched":
            raise ValueError((suite, rel, selector, status))
        if len(hits) != 1 or not hits[0]["has_body"] or hits[0]["line"] not in lines:
            raise ValueError((suite, rel, selector, lines, hits))
        used[suite].add((hits[0]["line"], hits[0]["column"]))
    for suite in BASE:
        stats[suite] = len(used[suite])
    covered = used[BASE[0]] | used[BASE[1]]
    stats["covered"] = len(covered)
    remaining = [r for r in rows if r["has_body"] and (r["line"], r["column"]) not in covered]
    stats["remaining"] = len(remaining)
    if remaining:
        words, offsets = lex(source)
        pairs = delimiters(words)
        starts = [0] + [m.end() for m in re.finditer("\n", source)]
        for r in remaining:
            start = starts[r["line"] - 1] + r["column"] - 1
            i = bisect_left(offsets, start)
            while i < len(words) and bisect_right(starts, offsets[i]) <= r["end_line"]:
                if (
                    words[i] == "{"
                    and i in pairs
                    and bisect_right(starts, offsets[pairs[i]]) == r["end_line"]
                    and " ".join(source[start : offsets[i]].split()) == r["signature"]
                ):
                    r["span"] = start, offsets[i], offsets[pairs[i]]
                    break
                i += 1
            else:
                raise ValueError((rel, r))
    return source, rows, remaining, stats


def anchor(rel, row, rows, source):
    line = row["line"]
    pattern = source.split("\n")[line - 1].strip()
    for sym in (row["qualified"], row["name"], row["signature"]):
        hits, status = resolve(rows, sym, {line})
        if status == "matched" and hits == [row]:
            entry = {
                "model": model_id(rel, row),
                "repo": "cangjie-stdx",
                "file": rel,
                "line": line,
                "symbol": sym,
                "pattern": pattern,
            }

            if row["kind"] == "primary init":
                # The source spells the constructor as Owner(...), while
                # the symbol index records the declaration as Owner.init.
                owner = row["signature"].split("(", 1)[0].strip()
                if owner not in pattern or row["qualified"].split(".")[-2] != owner:
                    raise ValueError(entry)
                entry["targets"] = [dict(file=rel, line=line, symbol=owner, pattern=pattern)]
            elif not symbol_present(source, sym):
                continue
            return entry
    raise ValueError((rel, row))


def model_id(rel, row):
    slug = re.sub(r"\W", "_", rel[9:-3] + "_" + row["qualified"], flags=re.ASCII)
    return f"stdx_ext_{slug}_L{row['line']}"
