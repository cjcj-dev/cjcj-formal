#!/usr/bin/env python3
"""Verify the pinned suite, fail closed on any unresolved obligation."""

import sys

sys.dont_write_bytecode = True
from time import perf_counter

start = perf_counter()
import json
from engine import HERE, NAME, anchors, check_manifest, digests, manifest, witnesses, require
import binary, browser, driver, ffi, findings, lowering, plugin


def main():
    binary.binary()
    lowering.runtime()
    lowering.chir()
    driver.driver()
    browser.browser()
    plugin.plugin()
    ffi.native()
    ffi.js()
    findings.replay()
    require(len(anchors) == len(witnesses) >= 120, "missing evidence")
    if sys.argv[1:] == ["--record"]:
        for name, data in [("anchors", manifest()), ("sources", digests)]:
            (HERE / (name + ".json")).write_text(json.dumps(data, indent=2) + "\n")
    elif sys.argv[1:]:
        raise ValueError("expected no arguments")
    check_manifest()
    elapsed = perf_counter() - start
    print(
        f"PASS {NAME}: {len(anchors)} proofs UNSAT, {len(witnesses)} negative controls caught ({elapsed:.3f}s)"
    )


if __name__ == "__main__":
    main()
