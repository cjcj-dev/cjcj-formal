#!/usr/bin/env python3
"""Validate only this manifest using unmodified tools outside their repositories."""
import sys
sys.dont_write_bytecode=True
import shutil, subprocess, tempfile
from collections import Counter
from core import HERE,ROOT,SUITE,FORMAL,source,sc,json,os,Path

def main():
    path=HERE/'anchors.json'
    data=json.loads(path.read_text())
    rows=data['anchors']
    if data['suite']!=SUITE or data['repo']!='cjcj' or len(set(r['model'] for r in rows))!=len(rows):
        raise ValueError('invalid manifest or duplicate model')
    # The upstream script discovers its scan root relative to its own path.
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp)
        check=base/'scripts/check_source_anchors.py'
        target=base/'llvm_smt'/SUITE/'anchors.json'
        check.parent.mkdir()
        target.parent.mkdir(parents=True)
        shutil.copyfile(FORMAL/'scripts'/check.name,check)
        shutil.copyfile(path,target)
        subprocess.run([sys.executable,'-B',str(check),'--no-siblings','--require-all','--cjcj',str(ROOT)],check=True)
    counts=Counter()
    distinct=set()
    for r in rows:
        lines,syms=source(r['file'])
        [(ref,sites)]=sc.references(r)
        hit,status=sc.resolve(syms,ref,sites)
        if (status!='matched' or len(hit)!=1 or hit[0]['qualified']!=r['symbol'] or
            hit[0]['line']!=r['line'] or not hit[0]['has_body'] or r['repo']!='cjcj' or
            r['pattern'] not in lines[r['line']-1]):
            raise ValueError((status,r))
        counts[status]+=1
        distinct.add((r['file'],r['line'],ref))
    print(f"symbol_coverage.py: {counts['matched']}/{len(rows)} matched, {len(distinct)} distinct declarations, "
          f"{counts['ambiguous']} ambiguous, {counts['line_mismatch']} line_mismatch, {counts['unresolved']} unresolved")
if __name__=='__main__': main()
