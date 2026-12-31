#!/usr/bin/env python3
"""Run the suite and check its local L2 delta using the unmodified Wave 29 engine."""
import sys, os, subprocess, json
from pathlib import Path
from types import SimpleNamespace
sys.dont_write_bytecode=True
os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
from core import HERE, ROOT, REPOS, ROWS, require
engine=HERE.parent/'symbol_coverage_engine'
sys.path.insert(0,str(engine))
import symbol_coverage as sc
from build_evidence import paired

def verify():
    label='wave25/'+HERE.name  # the existing engine has only two external manifest slots
    evidence=HERE/'verification_evidence.txt'  # ignored by fingerprint()
    args=SimpleNamespace(formal=HERE/'empty',wave24=HERE/'empty',wave25=HERE.parent,evidence=evidence)
    before=sc.fingerprint(HERE)
    proc=subprocess.run([sys.executable,str(HERE/'run.py')],capture_output=True,text=True)
    (HERE/'replay.log').write_text(proc.stdout+proc.stderr)
    require(proc.returncode==0,proc.stderr)
    require(sc.fingerprint(HERE)==before,'suite changed during replay')
    scopes={r['model'] for r in ROWS}
    receipt=paired(label,scopes,proc.stdout)
    require(set(receipt)==scopes,scopes-set(receipt))
    require(all(r["negative"].startswith("REJECT ") and r["positive"].startswith("UNSAT ") for r in receipt.values()),"non-local evidence")
    files={}
    selected=[]
    report=(engine/'SYMBOL_COVERAGE_REPORT.md').read_text()
    for r in ROWS:
        key,rel=r['repo'],r['file']
        path=ROOT/REPOS[key]/rel
        if (key,rel) not in files:
            syms=sc.extract_symbols(path.read_text(encoding='utf-8-sig'),path.suffix!='.cj')
            for s in syms: s['level']='L0'
            files[key,rel]=dict(symbols=syms,sha256=sc.digest(path))
        record=files[key,rel]
        require(record['sha256']==r['sha256'],'source drift')
        matches,reason=sc.resolve(record['symbols'],r['symbols'][0],{r['line']})
        require(len(matches)==1,(r,reason))
        s=matches[0]
        require(s['branches']==r['decisions'] and s['end_line']==r['end'],s)
        site=f"{rel}:{s['line']}:{s['column']}"
        require(f"| {s['branches']} | "+chr(96)+s['qualified']+chr(96)+' | '+chr(96)+site+chr(96)+' |' in report,site)
        selected.append((key,site,s,r['model']))
    run=dict(script=str(HERE/'run.py'),args=[],exit_code=proc.returncode,suite_hash=before,models=receipt)
    book=dict(runs={label:run},sources={k+'/'+p:v['sha256'] for (k,p),v in files.items()})
    # Negative integration check on a separate inventory, using the engine's own gates.
    from copy import deepcopy
    stripped='\n'.join(line for line in proc.stdout.splitlines()[:-1] if not line.startswith('REJECT '))
    require(not paired(label,scopes,stripped),'negative-free transcript accepted')
    weak=deepcopy(files)
    no_evidence=SimpleNamespace(**{**vars(args),'evidence':HERE/'no_receipt'})
    sc.score(weak,no_evidence)
    for r in ROWS:
        record=weak[r['repo'],r['file']]
        match=sc.resolve(record['symbols'],r['symbols'][0],{r['line']})[0][0]
        require(match['level']=='L1' and dict(level='L1',suite=label,scope=r['model']) in match['evidence'],match)
    print('Without replay evidence all 29 anchors scored L1. Without controls zero receipts paired.')
    evidence.write_text(json.dumps(book,indent=2)+'\n')
    audit=sc.score(files,args)
    counts=audit['suites'][label]['counts']
    require(counts['matched']==len(selected) and not counts['stale_receipt'],counts)
    lines=[proc.stdout.splitlines()[-1],f'engine suite key {label}',f'fingerprint {before}']
    for k,site,s,m in selected:
        require(s['level']=='L2' and dict(level='L2',suite=label,scope=m) in s['evidence'],s)
        lines.append(f"{k} {site} {s['qualified']} {s['branches']} L0 -> L2 [{m}]")
    require(len(set((k,site) for k,site,_,_ in selected))==len(ROWS),'duplicate declarations')
    lines.append(f'{len(selected)} report L0 declarations matched and scored L2')
    (HERE/'coverage.txt').write_text('\n'.join(lines)+'\n')
    print(lines[0])
    print(lines[-1])

if __name__=='__main__':
    verify()

