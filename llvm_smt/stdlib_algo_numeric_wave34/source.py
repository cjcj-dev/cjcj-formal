"""Extract pinned declarations with the production coverage engine."""
import os, sys, json, re
from pathlib import Path
from functools import lru_cache
sys.dont_write_bytecode = True
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(FORMAL/'engines/symbol_coverage_engine'))
import symbol_coverage as sc
HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get('STDLIB_ROOT',Path(__file__).resolve().parents[3] / "cangjie-runtime"))
BASE = Path('stdlib/libs/std')
SUITE = 'stdlib_algo_numeric_wave34'
REPO = 'cangjie-runtime'

@lru_cache(None)
def read(file):
    text=(ROOT/BASE/file).read_text()
    return text.splitlines(),sc.extract_symbols(text,native=False)

if __name__=='__main__':
    for f in sys.argv[1:]:
        path,_,sel=f.partition(':')
        lines,rows=read(path+'.cj')
        print(path)
        if not sel:
            print(' '.join(f"{r['line']}{r['name']}" for r in rows if r['has_body']))
        for r in rows:
            if str(r['line']) in sel.split(','):
                print(r['line'],r['qualified'])
                for i in range(r['line']-1,r['end_line']):
                    s=lines[i].split('//')[0].strip()
                    if s: print(str(i+1),s)

def symbol(file,line):
    lines,rows=read(file+'.cj')
    hits=[r for r in rows if r['has_body'] and r['line']<=line<=r['end_line']]
    if not hits: raise ValueError((file,line))
    return min(hits,key=lambda r:r['end_line']-r['line'])

def anchor(name,file,line):
    rows=read(file+'.cj')[1]
    r=symbol(file,line)
    ref=r['qualified']
    if not sc.SIMPLE.fullmatch(ref):
        ref=r['signature']
    a=dict(model=name,repo=REPO,file=str(BASE/(file+'.cj')),line=r['line'],symbol=ref,
           pattern=read(file+'.cj')[0][r['line']-1].strip()[:74])
    match,status=sc.resolve(rows,*next(sc.references(a)))
    if status!='matched' or match!=[r]: raise ValueError((a,status))
    return a
