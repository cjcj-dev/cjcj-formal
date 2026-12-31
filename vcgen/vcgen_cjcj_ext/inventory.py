"""Pin each body to the coverage engine's source coordinates and signature."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
import json
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
from symbol_coverage import delimiters, extract_symbols, lex, production, resolve

ROOT = Path(os.environ.get("CJCJ_ROOT", Path(__file__).resolve().parents[3] / "cjcj"))
HERE = Path(__file__).resolve().parent
SUITE = "vcgen_cjcj_ext"
BASE = [HERE.parent / ("vcgen_cjcj_" + s) / "anchors.json" for s in ("frontend", "backend")]


def files():
    for path in sorted((ROOT / "packages").rglob("*.cj")):
        rel = path.relative_to(ROOT)
        if "llvm_passes" not in rel.parts and production(rel) and path.is_file():
            yield str(rel)


def index(paths):
    result = defaultdict(list)
    for path in paths:
        manifest = json.loads(path.read_text())
        for a in manifest["anchors"]:
            if a["repo"] != "cjcj":
                raise ValueError(a)
            if a["file"].startswith("packages/") and a["file"].endswith(".cj"):
                result[a["file"]].append(a)
    return result


def locate(rows, a):
    chosen, status = resolve(rows, a["symbol"], {a["line"]})
    if status != "matched" or len(chosen) != 1 or not chosen[0]["has_body"]:
        raise ValueError((status, a))
    return chosen[0]


def read(rel, prior):
    source = (ROOT / rel).read_text(encoding="utf-8-sig")
    rows = extract_symbols(source, native=False)
    used = {id(locate(rows, a)) for a in prior}
    if len(used) != len(prior):
        raise ValueError("duplicate baseline in " + rel)
    remaining = [r for r in rows if r["has_body"] and id(r) not in used]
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
                    r["span"] = (start, offsets[i], offsets[pairs[i]])
                    break
                i += 1
            else:
                raise ValueError((rel, r))
    return source, rows, remaining


# A proven local branch contract must not hide a separately confirmed failure.
# These sites stay in the denominator. See FINDINGS.md for the corresponding checks.
FINDING_SITES = {
    "packages/macro/src/TokenSerialization.cj": {"readUInt16"},
    "packages/utils/src/Unicode.cj": {"IsASCIIIdStart", "IsASCIIIdContinue", "IsCangjieIdentifier"},
    "packages/basic/src/Position.cj": {
        "Position.Hash32",
        "Position.Hash64",
        "Position.RestorePosFromHash",
    },
    "packages/basic/src/MacroCallDiagInfo.cj": {"MacroCallDiagInfo.MapPos"},
    "packages/parse/src/ParseMacro.cj": {"Parser.PopulateMacroOriginPositions"},
    "packages/macro/src/MacroProcess.cj": {"RefreshNewTokensPos"},
    "packages/ast/src/Node.cj": {"Node.GetMacroCallNewPos"},
    "packages/sema/src/TypeCheckExpr/BinaryExpr.cj": {
        "SynBinaryOperand",
        "ChkBinaryOperand",
        "SynLogicalExpr",
        "SynBinaryExpr",
        "SynFlowExpr",
        "CheckBinaryExprCaseBuiltIn",
    },
}


def anchor(rel, row, rows, lines):
    if row["kind"] == "primary init":
        return
    for sym in (row["signature"],) if row["kind"] == "operator func" else (row["name"], row["qualified"], row["signature"]):
        chosen, status = resolve(rows, sym, {row["line"]})
        if status == "matched" and chosen == [row]:
            if sym == row["signature"] and sym not in lines[row["line"] - 1]:
                continue
            break
    else:
        return
    stem = re.sub(r"\W", "_", rel[9:-3], flags=re.ASCII)
    slug = re.sub(r"\W", "_", row["qualified"], flags=re.ASCII)
    return dict(
        model=f"ext_{stem}_{slug}_L{row['line']}",
        repo="cjcj",
        file=rel,
        line=row["line"],
        symbol=sym,
        pattern=lines[row["line"] - 1].strip()[:96],
    )


def parse(source, row, nl=None):
    import cjparse

    if nl is None:
        nl = [m.start() for m in re.finditer("\n", source)]
    start, brace, end = row["span"]
    toks = cjparse.lex(source, start)
    if not any(token[1] == "{" and token[2] == brace for token in toks):
        raise cjparse.PErr("missing body brace")
    p = cjparse.P(toks, lambda pos: bisect_left(nl, pos) + 1)
    if row["kind"] == "prop":
        p.eat("prop")
        p.eat()
        p.eat(":")
        rt = p.type()
        p.eat("{")
        p.eat("get")
        p.eat("(")
        p.eat(")")
        fn = [], rt, p.block()
        p.eat("}")
    else:
        fn = p.func()
    if p.i != len(toks) or toks[-1][2] != end:
        raise cjparse.PErr("body span mismatch")
    return fn, p.text
