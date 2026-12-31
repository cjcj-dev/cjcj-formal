#!/usr/bin/env python3
"""Backend VC suite. --generate rebaselines the frozen contracts and anchors.

guard kinds   safety obligation proved from the guards that dominate the site
other kinds   current source checked against its reviewed-by-diff frozen contract
              (a characterization: detects drift, does not claim intent)
"""
import sys
sys.dont_write_bytecode=True
import argparse
import hashlib
import json
import os
import re
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path
import inventory
from inventory import files, read, resolve
from regions import regions
from safety import Safety
from slices import Skip
from solve import Prover, Unsupported, show
from syntax import Body

HERE=Path(__file__).resolve().parent
SUITE='vcgen_cjcj_backend'
DECIDE=('loop','branch','dispatch','coalesce')


def init():
    global prover
    prover=Prover()


def anchor(rel,r,rows,lines):
    for symbol in (r["signature"],) if r["kind"] == "operator func" else (r['name'],r['qualified'],r['signature']):
        hits,status=resolve(rows,symbol,{r['line']})
        if status=='matched' and hits==[r] and (symbol!=r['signature'] or symbol in lines[r['line']-1]):
            break
    else:
        return None
    ident=hashlib.sha256(f"{rel}:{r['line']}:{r['column']}:{r['qualified']}".encode()).hexdigest()[:12]
    model=rel.split('/')[1]+'_'+re.sub(r'\W','_',r['name'],flags=re.A)[:44]+'_'+ident
    return dict(model=model,repo='cjcj',file=rel,line=r['line'],symbol=symbol,pattern=lines[r['line']-1].strip()[:84])


def clean(x):
    return ' '.join(x.split())[:200].replace('(','[').replace(')',']')


def attempt(body,safe,frozen):
    """First region that has a proof and a killed mutant, or the frozen one."""
    notes=[]
    n=0
    for kind,k,ob,facts in safe.obligations():
        n+=1
        if frozen and frozen[0]!=n:
            continue
        line=body.base+body.code[:body.off[k]].count('\n')
        try:
            r,info=prover.safety(ob,facts)
        except Unsupported:
            r,info='unsupported',None
        if r=='proved':
            return [n,'guard-'+kind,line,None],show(ob)+' from '+info[0],info[1],notes
        if not frozen:
            notes.append([kind,line,r,show(ob),info,[show(f) for f in facts]])
    for kind,k,now in regions(body):
        n+=1
        if frozen and frozen[0]!=n:
            continue
        line=body.base+body.code[:body.off[k]].count('\n')
        want=frozen[3] if frozen else now
        try:
            if kind in DECIDE:
                r,info,dead=prover.decision(now,want)
                if dead and not frozen:
                    notes.append(['dead arm',line,'unsat',[show(now[0][i][0]) for i in dead],None,[show(g) for g,e in now[0]]])
                text=' ; '.join(show(g) for g,e in now[0])
            else:
                r,info=prover.slots(now,want)
                text=', '.join(a+'='+show(v) for a,v in now)
        except Unsupported:
            r='unsupported'
        if r=='proved':
            return [n,kind,line,want],text,info,notes
        if frozen:
            return r
    return notes if not frozen else 'region missing'


def process(job):
    rel,expected=job
    src,rows=read(rel)
    lines=src.split('\n')
    out,notes,fails=[],[],[]
    tally=Counter()
    for r in rows:
        if not r['has_body']:
            continue
        tally['bodied']+=1
        a=anchor(rel,r,rows,lines)
        if a is None:
            tally['no unique anchor']+=1
            continue
        frozen=None
        if expected is not None:
            if a['model'] not in expected:
                continue
            frozen=expected.pop(a['model'])
        try:
            body=Body(rel,r,src)
            safe=Safety(body)
            body.up=safe.up
            res=attempt(body,safe,frozen)
        except Skip:
            res=[]
        if isinstance(res,tuple):
            spec,good,bad,ns=res
            if frozen and frozen[1:3]!=spec[1:3]:
                fails.append((a['model'],'region moved'))
                continue
            out.append((a,spec,clean(good),clean(bad)))
        else:
            ns=res if isinstance(res,list) else []
            tally['no qualifying VC']+=1
            if frozen:
                fails.append((a['model'],str(res)))
        notes+=[[rel,r['qualified']]+x for x in ns]
    fails+=[(m,'symbol missing or moved') for m in expected or ()]
    return out,notes,fails,tally


def main():
    start=time.monotonic()
    ap=argparse.ArgumentParser()
    ap.add_argument('--generate',action='store_true')
    ap.add_argument('--notes',help='write undischarged obligations here (with --generate)')
    ap.add_argument('--jobs',type=int,default=min(16,os.cpu_count() or 1))
    opt=ap.parse_args()
    jobs={f:None for f in files()}
    if not opt.generate:
        data=json.loads((HERE/'anchors.json').read_text())
        specs=json.loads((HERE/'contracts.json').read_text())
        jobs={f:{} for f in jobs}
        for a in data['anchors']:
            jobs.setdefault(a['file'],{})[a['model']]=specs[a['model']]
    anchors,frozen,notes,fails=[],{},[],[]
    tally,kinds,packages=Counter(),Counter(),Counter()
    with Pool(opt.jobs,initializer=init) as pool:
        for out,ns,bad,t in pool.imap(process,jobs.items(),chunksize=2):
            tally+=t
            notes+=ns
            fails+=bad
            for a,spec,good,neg in out:
                if a['model'] in frozen:
                    raise ValueError('duplicate model '+a['model'])
                frozen[a['model']]=spec
                anchors.append(a)
                kinds[spec[1]]+=1
                packages[a['file'].split('/')[1]]+=1
                print(f"[PASS] {a['model']}/fixed: z3 UNSAT ({spec[1]} L{spec[2]}: {good})")
                print(f"[PASS] {a['model']}/neg: z3 SAT ({neg})")
    if opt.generate:
        (HERE/'anchors.json').write_text(json.dumps(dict(suite=SUITE,repo='cjcj',anchors=anchors),indent=1)+'\n')
        (HERE/'contracts.json').write_text('{\n'+',\n'.join(json.dumps(k)+': '+json.dumps(v,separators=(',',':')) for k,v in frozen.items())+'\n}\n')
        if opt.notes:
            Path(opt.notes).write_text(json.dumps(notes,indent=0))
    elif anchors!=data['anchors']:
        fails.append(('anchors.json','differs from current source'))
    for m,why in fails:
        print(f'[FAIL] {m}: {why}')
    n=len(anchors)
    print('kinds',dict(kinds.most_common()))
    print('packages',dict(packages.most_common()))
    print('inventory',dict(tally),f"coverage {100*n/max(1,tally['bodied']):.2f}%")
    print(f"{'FAIL' if fails else 'PASS'} {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic()-start:.2f}s)")
    return bool(fails)


if __name__=='__main__':
    sys.exit(main())
