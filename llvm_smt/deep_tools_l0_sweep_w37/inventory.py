"""Recompute the checkout inventory, using the engine's normal receipt and manifest defaults."""

from paired_smt import FORMAL, source_root
import json
import sys
from argparse import Namespace
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as sc

ROOT = source_root("tools")
HERE = Path(__file__).resolve().parent


def inventory(formal=FORMAL, evidence=sc.HERE / "verification_evidence.json"):
    original = sc.REPOS
    try:
        sc.REPOS = {"tools": original["tools"]}
        return sc.analyze(Namespace(tools=ROOT, formal=formal, evidence=evidence, wave24=None, wave25=None))
    finally:
        sc.REPOS = original


if __name__ == "__main__":
    repo = inventory()["repos"]["cjcj-tools"]
    print(repo["implementations_by_level"])
    for p, stats in repo["packages"].items():
        print(p, stats["implementations_by_level"])
    remaining = [
        dict(file=path, **s)
        for path, f in repo["by_file"].items()
        for s in f["symbols"]
        if s["has_body"] and s["level"] in ("L0", "L1")
    ]
    print(json.dumps(remaining, indent=1))
