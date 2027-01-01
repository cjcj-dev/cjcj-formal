#!/usr/bin/env python3
"""Run source-derived verification conditions. Use --generate only after reviewing a source change."""
import sys
import time
import hashlib
sys.dont_write_bytecode=True
start=time.perf_counter()
from core import *

def check_manifest(generate):
    files={p:hashlib.sha256(s.encode()).hexdigest() for p,s in sorted(sources.items())}
    assert len(set(a['model'] for a in anchors))==len(cases)
    for a in anchors:
        rows=source(a['file'][9:])[1]
        hits,status=sc.resolve(rows,a['symbol'],{a['line']})
        assert status=='matched' and len(hits)==1,(a,status)
    if generate:
        for file,data in [('anchors.json',manifest),('source-lock.json',files),('witnesses.json',issues)]:
            (HERE/file).write_text(json.dumps(data,indent=2)+'\n')
    else:
        for file,data in [('anchors.json',manifest),('source-lock.json',files),('witnesses.json',issues)]:
            if json.loads((HERE/file).read_text())!=data:
                raise ValueError('Source or evidence changed. Review '+file)
        if len(cases)<200: raise ValueError('incomplete suite')

def main():
    for module in ('syntax_codecs','json_contracts','stream_contracts','data_contracts','log_contracts','syntax36'):
        if (HERE/(module+'.py')).exists():
            __import__(module).build()
    check_manifest(sys.argv[1:]==['--generate'])
    passed=[0,0]
    for model,pre,ok,mut,claim,edit in cases:
        s=Solver()
        s.set(timeout=5000)
        s.add(pre)
        for i,(label,expect,post,description) in enumerate([('fixed',unsat,ok,claim),('neg',sat,mut,edit)]):
            s.push()
            s.add(Not(post))
            actual=s.check()
            valid=actual==expect
            if valid: passed[i]+=1
            print(f"[{'PASS' if valid else 'FAIL'}] {model}/{label}: z3 {str(actual).upper()} ({description})")
            if not valid:
                print(model,label,s.model() if actual==sat else s.reason_unknown(),file=sys.stderr)
            s.pop()
    if passed!=[len(cases)]*2: return 1
    print(f'PASS {SUITE}: {passed[0]} proofs UNSAT, {passed[1]} negative controls caught ({time.perf_counter()-start:.3f}s)')
    return 0

if __name__=='__main__': sys.exit(main())
