#!/usr/bin/env python3
"""Run the official checker and coverage engine against this suite in isolation."""

import sys

sys.dont_write_bytecode = True
import json
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import subprocess
import time
from engine import FORMAL, ROOT, SUITE, HERE, coverage

sys.path.insert(0, str(FORMAL / "scripts"))
import check_source_anchors as checker
import build_evidence


def audit():
    doc = json.loads((HERE / "anchors.json").read_text())
    names = {a["model"] for a in doc["anchors"]}
    count = len(names)
    if count != len(doc["anchors"]) or count < 200:
        raise ValueError("model ids must be unique and number at least 200")
    start = time.perf_counter()
    run = subprocess.run(
        [sys.executable, str(HERE / "run.py")], text=True, stdout=subprocess.PIPE, timeout=155, check=True
    )
    wall = time.perf_counter() - start
    print(run.stdout.splitlines()[-1])
    suite = "llvm_smt/" + SUITE
    receipts = build_evidence.paired(suite, names, run.stdout)
    if set(receipts) != names or len(run.stdout.splitlines()) != 2 * count + 1:
        raise ValueError("incomplete paired transcript")
    print(
        f"build_evidence.paired accepted {count} pairs, process wall {wall:.3f}s, exit {run.returncode}"
    )
    with TemporaryDirectory(dir=HERE.parent) as folder:
        root = Path(folder)
        active = root / suite
        active.mkdir(parents=True)
        for file in HERE.iterdir():
            if file.suffix in (".py", ".json"):
                (active / file.name).symlink_to(file)
        # The upstream checker has a fixed discovery root and no --formal
        # option. Scope its discovery to the temporary llvm_smt tree in memory.
        checker.ROOT = root
        sys.argv = ["check_source_anchors.py", "--no-siblings", "--require-all", "--cjcj", str(ROOT)]
        if checker.main():
            raise ValueError("source anchor validation failed")
        files = {}
        for a in doc["anchors"]:
            rel = a["file"]
            file = ROOT / rel
            if not coverage.production(Path(rel)) or not rel.startswith(
                ("packages/sema/src/", "packages/macro/src/")
            ):
                raise ValueError(rel)
            if ("cjcj", rel) not in files:
                text = file.read_text(encoding="utf-8-sig")
                syms = coverage.extract_symbols(text, native=False)
                for sym in syms:
                    sym["level"] = "L0"
                files["cjcj", rel] = dict(
                    symbols=syms, sha256=coverage.digest(file), lines=text.splitlines()
                )
            entry = files["cjcj", rel]
            found, reason = coverage.resolve(entry["symbols"], a["symbol"], {a["line"]})
            if (
                reason != "matched"
                or len(found) != 1
                or not found[0]["has_body"]
                or found[0]["qualified"] != a["symbol"]
                or found[0]["line"] != a["line"]
                or a["pattern"] not in entry["lines"][a["line"] - 1]
            ):
                raise ValueError((a, reason))
        evidence = root / "receipts.json"
        evidence.write_text(
            json.dumps(
                dict(
                    runs={
                        suite: dict(
                            models=receipts,
                            exit_code=run.returncode,
                            suite_hash=coverage.fingerprint(HERE),
                        )
                    },
                    sources={k + "/" + rel: row["sha256"] for (k, rel), row in files.items()},
                )
            )
        )
        result = coverage.score(
            files, SimpleNamespace(formal=root, wave24=None, wave25=None, evidence=evidence)
        )
        item = result["suites"][suite]
        counts = item["counts"]
        if (
            not item["suite_hash_matches"]
            or result["ambiguous_or_stale"]
            or counts != {"entries": count, "in_inventory": count, "matched": count}
        ):
            raise ValueError(counts)
        credited = [s for row in files.values() for s in row["symbols"] if s["level"] == "L2"]
        if {hit["scope"] for s in credited for hit in s["evidence"]} != names:
            raise ValueError("model resolution or replay evidence missing")
        print(
            f"symbol_coverage.py matched {count}/{count}, 0 ambiguous, 0 line_mismatch, "
            f"0 unresolved, {len(credited)} distinct L2 symbols in {len(files)} files"
        )


if __name__ == "__main__":
    audit()
