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
ROOT = Path(os.environ.get("STDX_ROOT", Path(__file__).resolve().parents[3] / "cangjie-stdx"))


def files():
    for path in sorted((ROOT / "src/stdx").rglob("*.cj")):
        rel = path.relative_to(ROOT)
        if rel.parts[2] == "crypto" or rel.parts[2:4] == ("net", "tls"):
            continue
        if production(rel) and path.is_file():
            yield str(rel)


def read(rel):
    source = (ROOT / rel).read_bytes().decode("utf-8-sig")
    return source, extract_symbols(source, native=not rel.endswith(".cj"))
