#!/usr/bin/env python3
"""Run the official checkers against only this standalone suite, without staging in a repo."""

import sys

sys.dont_write_bytecode = True
import json
from source import HOME, ROOT, FORMAL, sc, anchor, fingerprints
from run import SUITE, policies, binding
from semantics import obligations


def expected():
    pins = {}
    records = []
    for key, n, start, name, _, _ in policies():
        pins[name] = binding(key, n, start)[1]
        records.append(anchor(key, n, name))
    for key, n, name, *_ in obligations():
        records.append(anchor(key, n, name))
    return pins, dict(suite=SUITE, repo="cjcj", anchors=records)


def main():
    pins, manifest = expected()
    for fn, obj in [
        ("bindings.json", pins),
        ("source_pins.json", fingerprints(manifest["anchors"])),
        ("anchors.json", manifest),
    ]:
        if sys.argv[1:] == ["--write"]:
            (HOME / fn).write_text(json.dumps(obj, indent=2) + "\n")
        elif json.loads((HOME / fn).read_text()) != obj:
            raise ValueError(fn + " drifted")
    sys.path.insert(0, str(FORMAL / "scripts"))
    import check_source_anchors as checker

    checker.ROOT = HOME.parent
    checker.SCAN_DIRS = (HOME.name,)
    sys.argv = ["check_source_anchors.py", "--cjcj", str(ROOT), "--require-all", "--no-siblings"]
    if checker.main():
        raise SystemExit(1)
    files = {}
    matched = set()
    symbols = set()
    for row in manifest["anchors"]:
        f = row["file"]
        if f not in files:
            files[f] = sc.extract_symbols((ROOT / f).read_text(), native=False)
        for ref, lines in sc.references(row):
            found, status = sc.resolve(files[f], ref, lines)
            if (
                status != "matched"
                or len(found) != 1
                or not found[0]["has_body"]
                or found[0]["qualified"] != ref
            ):
                raise ValueError((row, status))
            matched.add(row["model"])
            symbols.add((f, row["line"], ref))
    if len(matched) != len(manifest["anchors"]):
        raise ValueError("non-unique model")
    print(
        f"[PASS] symbol_coverage.py: {len(matched)} matched, {len(symbols)} declarations in {len(files)} files, 0 ambiguous, 0 line_mismatch, 0 unresolved"
    )


if __name__ == "__main__":
    main()
