#!/usr/bin/env python3
"""Run both unmodified external validators with discovery scoped to this directory."""
import sys
sys.dont_write_bytecode = True
import json
from collections import Counter
from engine import HERE, ROOT, REPO, FORMAL, SUITE, coverage, source

sys.path.insert(0, str(FORMAL / 'scripts'))
import check_source_anchors as checker

def main():
    # Its CLI has no manifest argument. Redirect only the two discovery
    # constants in this process instead of installing anything in a checkout.
    checker.ROOT=HERE
    checker.SCAN_DIRS=('.',)
    sys.argv=[str(checker.__file__),'--no-siblings','--require-all','--stdlib',str(ROOT)]
    if checker.main():
        raise SystemExit(1)
    manifest=json.loads((HERE/'anchors.json').read_text())
    if manifest['repo']!=REPO or manifest['suite']!=SUITE:
        raise ValueError('bad metadata')
    results=Counter()
    identifiers=set()
    targets=set()
    for entry in manifest['anchors']:
        file=entry['file']
        rel,lines,rows=source(file.removeprefix('stdlib/libs/std/').removesuffix('.cj'))
        (name,decls),=coverage.references(entry)
        chosen,reason=coverage.resolve(rows,name,decls)
        results[reason]+=1
        line=entry['line']
        if (rel!=file or entry['repo']!=REPO or entry['model'] in identifiers or
            reason!='matched' or len(chosen)!=1 or chosen[0]['qualified']!=name or
            not chosen[0]['has_body'] or chosen[0]['line']!=line or
            entry['pattern'] not in lines[line-1]):
            raise ValueError((entry,reason))
        targets.add((file,line,name))
        identifiers.add(entry['model'])
    print(f"[PASS] symbol_coverage.py: {results['matched']} matched, {len(targets)} distinct declarations, "
          f"{results['ambiguous']} ambiguous, {results['line_mismatch']} line_mismatch, {results['unresolved']} unresolved")

if __name__=='__main__':
    main()
