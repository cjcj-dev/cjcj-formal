"""Load declarations with the same lexer and line spans as the coverage engine."""
import os
import sys
from pathlib import Path
from functools import lru_cache

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = Path(os.getenv("STDLIB_ROOT", Path(__file__).resolve().parents[3] / "cangjie-runtime"))
FORMAL = Path(__file__).resolve().parents[2]
STD = "stdlib/libs/std/"
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as coverage

@lru_cache(None)
def read(path):
    source = (ROOT / STD / path).read_text()
    return source.splitlines(), coverage.extract_symbols(source, native=not path.endswith(".cj"))
