"""Read-only extraction. A selector is module:qualified[#overload in source order]."""
import sys
sys.dont_write_bytecode = True
import os, json, re, hashlib
from pathlib import Path
from functools import lru_cache

HERE = Path(__file__).resolve().parent
FORMAL = HERE.parents[1]
sys.path[:0] = [str(FORMAL/'engines/symbol_coverage_engine'), str(FORMAL/'scripts')]
import symbol_coverage as sc
import check_source_anchors as check

SUITE = 'deep_zgc_sched_bmc'
RT = 'cjcj-runtime'
ROOT = {RT: Path(os.getenv('RT_ROOT', FORMAL/RT))}
FILES = {}
for repo,base,names in [
    (RT,'packages/rt_zgc/src','za=z_address zb=z_barrier zf=z_forwarding zp=z_page ms=z_mark_stack'),
    (RT,'packages/rt_zgc_cycle/src','re=z_relocate rs=z_remembered_set'),
    (RT,'packages/rt_sched','dq=work_deque sh=sched_live cj=cjthread tm=timer_live hs=handshake'),
    (RT,'packages/rt_sync/src','ld=sync_lockdep sy=sync_primitives'),
    (RT,'packages/rt_net/src','ur=iouring_ring us=iouring_shard uw=iouring_worker'),
    (RT,'packages/rt_wasm','wj=wasm_js_host')]:
    for item in names.split():
        k,f = item.split('=')
        FILES[k] = repo,base+'/'+f+'.cj'

@lru_cache(None)
def module(k):
    repo,f = FILES[k]
    src = (ROOT[repo]/f).read_text()
    return src, sc.extract_symbols(src,native=False)

@lru_cache(None)
def read(key):
    k,q = key.split(':')
    name,_,n = q.partition('#')
    src,rows = module(k)
    choices = [r for r in rows if r['qualified']==name and r['has_body']]
    if not choices or (not n and len(choices)!=1):
        raise ValueError((key,[r['signature'] for r in choices]))
    row = choices[int(n or 0)]
    lines = src.splitlines()[row['line']-1:row['end_line']]
    lines[0] = lines[0][row['column']-1:]
    code = ' '.join(re.sub(r'//[^\n]*|/\*.*?\*/','', '\n'.join(lines),flags=re.S).split())
    return row,code[code.index('{')+1:code.rindex('}')].strip()

def anchor(case):
    k = case.key.split(':')[0]
    row,_ = read(case.key)
    repo,file = FILES[k]
    line = row['line']
    return dict(model=case.name,repo=repo,file=file,line=line,symbol=row['qualified'],
                pattern=module(k)[0].splitlines()[line-1].strip()[:92])

def manifest(cases):
    return dict(suite=SUITE,repo=RT,anchors=[anchor(c) for c in cases])

def pins():
    return {f:hashlib.sha256(module(k)[0].encode()).hexdigest()
            for k,(_,f) in FILES.items()}

def verify(cases, external=False):
    doc = json.loads((HERE/'anchors.json').read_text())
    if doc != manifest(cases) or pins()!=json.loads((HERE/'sources.json').read_text()):
        raise ValueError('Source or anchor drift. Review model slices before updating pins.')
    if len(set(c.name for c in cases))!=len(cases) or len(cases)<120:
        raise ValueError('Expected at least 120 distinct models')
    resolved = set()
    for c,a in zip(cases,doc['anchors']):
        k=c.key.split(':')[0]
        rows=module(k)[1]
        (ref,lines),=sc.references(a)
        found,status=sc.resolve(rows,ref,lines)
        if status!='matched' or found!=[read(c.key)[0]]:
            raise ValueError((a,status))
        resolved.add((a['file'],ref,a['line']))
    if external:
        print(f"symbol_coverage.resolve matched {len(cases)}/{len(cases)} ({len(resolved)} declarations), 0 ambiguous, 0 line_mismatch")
        # The upstream CLI has no --manifest. Point discovery only at this folder.
        check.ROOT=HERE.parent
        check.SCAN_DIRS=(HERE.name,)
        sys.argv=['check_source_anchors.py','--require-all','--no-siblings']
        for r,path in ROOT.items():
            sys.argv += ['--'+check.canonical_repo(r),str(path)]
        raise SystemExit(check.main())

if __name__=='__main__':
    from models import cases
    if sys.argv[1:]==['--generate']:
        for file,data in [('anchors',manifest(cases)),('sources',pins())]:
            (HERE/(file+'.json')).write_text(json.dumps(data,indent=2)+'\n')
    verify(cases,True)
