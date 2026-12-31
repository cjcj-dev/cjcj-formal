#!/usr/bin/env python3
"""Wave 36. Run from any directory. Use --anchors only to regenerate the manifest."""
import sys
sys.dont_write_bytecode = True
import time
START = time.monotonic()
from core import *
from overflow import overflow
from algebra import math_models, numeric
from calendar_vcs import calendar
from text_vcs import text_models
from containers import containers

def main():
    for section in (overflow, math_models, numeric, calendar, text_models, containers):
        section()
    manifest = dict(suite=SUITE, repo=REPO, anchors=anchors)
    if sys.argv[1:] == ['--anchors']:
        MANIFEST.write_text(json.dumps(manifest, indent=2) + '\n')
    elif sys.argv[1:]:
        raise SystemExit("usage: run.py [--anchors]")
    elif json.loads(MANIFEST.read_text()) != manifest:
        raise SystemExit("anchor drift")
    n = len(anchors)
    if n < 220:
        raise SystemExit("insufficient pairs")
    print(f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic()-START:.3f}s)")

if __name__ == '__main__':
    main()
