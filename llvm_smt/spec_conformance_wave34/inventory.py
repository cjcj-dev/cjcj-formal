"""Shared read-only compiler and prior-manifest inventory."""

import sys, os, re, json
from pathlib import Path

sys.dont_write_bytecode = True
F = Path(__file__).resolve().parents[2]
R = Path(os.getenv("CJCJ_ROOT", Path(__file__).resolve().parents[3] / "cjcj"))
D = Path(__file__).resolve().parent
sys.path[:0] = [str(F / "engines/symbol_coverage_engine"), str(F / "scripts")]
import symbol_coverage as sc
from collections import defaultdict
from functools import lru_cache


@lru_cache(None)
def source(path):
    return (R / path).read_text()


@lru_cache(None)
def symbols(path):
    return sc.extract_symbols(source(path), native=False)


def history():
    used = defaultdict(set)
    for root in ["tla", "cbmc", "llvm_smt", "abi_matrix"]:
        for f in (F / root).rglob("anchors.json"):
            for key, path, _, row in sc.entries(json.loads(f.read_text())):
                if key != "cjcj":
                    continue
                for ref, _ in sc.references(row):
                    m = re.search(r"(?:func|prop|macro)\s+(\w+)", ref)
                    used[path].add(m[1] if m else ref.split("(")[0].split(".")[-1])
    return used
