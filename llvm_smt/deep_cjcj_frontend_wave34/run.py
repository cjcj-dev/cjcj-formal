#!/usr/bin/env python3
import sys
import time

start = time.monotonic()
sys.dont_write_bytecode = True
import json
from core import HERE, SUITE, manifest, pins, ids, witnesses, source
import lexer
import parser_models
import mangling
import modules
import incremental


def main():
    if sys.argv[1:] != ["--record"]:
        expected = json.loads((HERE / "sources.json").read_text())
        for path, digest in expected.items():
            source(path)
            if pins[path] != digest:
                raise RuntimeError(f"source drift in {path}")
    for part in (lexer, parser_models, mangling, modules, incremental):
        part.prove()
    if len(ids) < 100:
        raise RuntimeError("missing models")
    for filename, data in [("anchors.json", manifest), ("sources.json", pins), ("witnesses.json", witnesses)]:
        path = HERE / filename
        if sys.argv[1:] == ["--record"]:
            path.write_text(json.dumps(data, indent=2) + "\n")
        elif json.loads(path.read_text()) != data:
            raise RuntimeError(f"{filename} drifted, review extraction")
    print(
        f"PASS {SUITE}: {len(ids)} proofs UNSAT, {len(ids)} negative controls caught ({time.monotonic() - start:.3f}s)"
    )


if __name__ == "__main__":
    main()
