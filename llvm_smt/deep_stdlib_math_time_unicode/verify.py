#!/usr/bin/env python3
"""Run the two read-only upstream checkers scoped to this directory."""
import sys
sys.dont_write_bytecode=True
from core import *
checker_dir=next(d for d in (FORMAL/'tools',FORMAL/'scripts')
                 if (d/'check_source_anchors.py').is_file())
sys.path.insert(0,str(checker_dir))
import check_source_anchors as checker
print(f"Checking {MANIFEST} with {checker.__file__}")
checker.ROOT = HERE
checker.SCAN_DIRS = ('.',)
sys.argv = ['check_source_anchors.py','--stdlib',str(ROOT),'--no-siblings','--require-all']
if checker.main():
    raise SystemExit(1)
data = json.loads(MANIFEST.read_text())
rows=data['anchors']
if data['suite']!=SUITE or data['repo']!=REPO or not rows:
    raise SystemExit("incorrect suite, repository or empty manifest")
for a in rows:
    file=Path(a['file']).relative_to(BASE).with_suffix('').as_posix()
    (ref,lines),=sc.references(a)
    result,status=sc.resolve(symbols(file),ref,lines)
    if (status!='matched' or len(result)!=1 or not result[0]['has_body']
            or result[0]['line']!=a['line'] or result[0]['qualified']!=a['symbol']
            or a['repo']!=REPO or not a['pattern']
            or a['pattern'] not in source(file).splitlines()[a['line']-1]):
        raise SystemExit((status,a))
if len({a['model'] for a in rows})!=len(rows):
    raise SystemExit("duplicate models")
print(f"symbol_coverage.py: {len(rows)}/{len(rows)} exact matches, {len(set((a['file'],a['line']) for a in rows))} declarations, 0 ambiguous, 0 line_mismatch")
