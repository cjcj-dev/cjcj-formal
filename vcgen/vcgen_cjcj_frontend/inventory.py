"""Production source enumeration with the pinned coverage engine."""

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
from symbol_coverage import delimiters, extract_symbols, lex, production
from symbol_coverage import resolve as resolve

ROOT = Path(os.environ.get("CJCJ_ROOT", Path(__file__).resolve().parents[3] / "cjcj")).resolve()
HERE = Path(__file__).resolve().parent
PACKAGES = """ast basic conditional_compilation flatbuffers frontend frontend_tool
incremental_compilation lex macro_pkg mangle meta_transformation modules option parse sema utils""".split()


def files():
    for name in PACKAGES:
        path = ROOT / "packages" / name
        if name == "macro_pkg" and not path.exists():
            path = path.with_name("macro")
        if not path.is_dir():
            raise FileNotFoundError(path)
        for f in sorted(path.rglob("*")):
            rel = f.relative_to(ROOT)
            if production(rel) and f.is_file():
                yield rel.as_posix()


def declarations(f):
    """Recover the exclusive body span using the engine's declaration start/end."""
    import bisect
    import re

    src = (ROOT / f).read_text()
    native = not f.endswith(".cj")
    rows = extract_symbols(src, native=native)
    t, pos = lex(src, native=native)
    pairs = delimiters(t)
    starts = [0] + [m.end() for m in re.finditer("\n", src)]
    for r in rows:
        if not r["has_body"]:
            continue
        off = starts[r["line"] - 1] + r["column"] - 1
        i = bisect.bisect_left(pos, off)
        limit = starts[r["end_line"]] if r["end_line"] < len(starts) else len(src)
        while i < len(t) and pos[i] < limit:
            if t[i] == "{" and i in pairs and pos[pairs[i]] < limit:
                if " ".join(src[off : pos[i]].split()) == r["signature"]:
                    r["span"] = (pos[i] + 1, pos[pairs[i]])
                    r["body_line"] = bisect.bisect_right(starts, pos[i])
                    break
            i += 1
        if "span" not in r:
            raise ValueError((f, r))
    return src, rows


# A proven local branch contract must not hide a separately confirmed failure.
# These sites stay in the denominator. The red queries live in findings.py.
FINDING_SITES = {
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
