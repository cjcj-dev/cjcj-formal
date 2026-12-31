#!/usr/bin/env python3
"""Run the Z3 models, then check citations and anchors against the cjcj source.

Source root: --cjcj-root, $CJCJ_ROOT, or /tmp/wt_cjcj_integrated. Without a
source tree the citation check is reported as not run; the proofs still decide.
Exit codes: 0 pass, 1 failure, 3 Z3 unavailable (nothing was proved).
"""
import argparse
import json
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import check_chir_bce_inline_smt as check  # noqa: E402  (exits 3 without Z3)


def source_errors(root):
    errors, cache = [], {}

    def text(path):
        if path not in cache:
            try:
                with open(os.path.join(root, path), encoding="utf-8") as source:
                    cache[path] = source.read()
            except OSError:
                cache[path] = ""
        return cache[path]

    lines = 0
    for case, cites in check.CITES.items():
        for path, number, symbol in cites:
            lines += 1
            rows = text(path).splitlines()
            if number > len(rows) or symbol not in rows[number - 1]:
                actual = [i for i, row in enumerate(rows, 1) if symbol in row]
                errors.append(f"{case}: {path}:{number} does not contain {symbol!r}; found at {actual}")
    with open(os.path.join(HERE, "anchors.json"), encoding="utf-8") as source:
        anchors = json.load(source)["anchors"]
    symbols = 0
    for anchor in anchors:
        for symbol in anchor["symbols"]:
            symbols += 1
            if symbol not in text(anchor["file"]):
                errors.append(f"{anchor['case']}: {anchor['file']} lacks {symbol!r}")
    missing = set(check.CITES) - {anchor["case"] for anchor in anchors}
    errors += [f"{case}: no anchor" for case in sorted(missing)]
    return errors, lines, symbols


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cjcj", "--cjcj-root", dest="cjcj_root", default=os.environ.get("CJCJ_ROOT", "/tmp/wt_cjcj_integrated"))
    root = parser.parse_args().cjcj_root
    status = check.main()
    if not os.path.isdir(os.path.join(root, "packages/chir/src")):
        print(f"citations: not checked, no cjcj source at {root}")
        return status
    errors, lines, symbols = source_errors(root)
    for error in errors:
        print(f"[FAIL] {error}")
    print(f"citations: {lines} file:line and {symbols} anchor symbols checked, {len(errors)} errors")
    return 1 if errors else status


if __name__ == "__main__":
    sys.exit(main())
