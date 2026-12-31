"""Small source-slice and differential verification harness. No writes on replay."""
from paired_smt import FORMAL, source_root, check_z3
import sys
sys.dont_write_bytecode = True
import os, json, re, time, hashlib
from functools import lru_cache
from pathlib import Path
from z3 import *

HERE = Path(__file__).resolve().parent
ROOT = source_root("cjcj")
sys.path.insert(0,str(FORMAL/"engines/symbol_coverage_engine"))
import symbol_coverage as sc
manifest = dict(suite="deep_cjcj_ast_parse_inc_w36",repo="cjcj",anchors=[])
pins, cases, observations = {}, {}, {}
solver = Solver()
solver.set(timeout=5000)

def require(ok, info):
    if not ok:
        raise ValueError(info)

def group(regex, s):
    m = re.search(regex, s)
    require(m, (regex, s[:120]))
    return m[1] if len(m.groups()) == 1 else m.groups()

def path(key):
    pkg, name = key.split("/")
    return f"packages/{pkg}/src/{name}.cj"

@lru_cache(None)
def source(key):
    f = path(key)
    data = (ROOT/f).read_bytes()
    pins[f] = hashlib.sha256(data).hexdigest()
    return data.decode()

@lru_cache(None)
def rows(key):
    return sc.extract_symbols(source(key),native=False)

class Body(str):
    def need(self,*fragments):
        for f in fragments:
            require(f in self, (self.symbol, f))
        return self

    def get(self,rx):
        return group(rx,self)

@lru_cache(None)
def body(key,name,filter_by=""):
    matches = [r for r in rows(key) if name in (r["qualified"],r["name"]) and
               filter_by in r["signature"] and r["has_body"]]
    require(len(matches)==1,(key,name,filter_by,[r["line"] for r in matches]))
    r, = matches
    lines = source(key).splitlines()[r['line']-1:r['end_line']]
    code = re.sub(r'//[^\n]*','', '\n'.join(lines))
    b = Body(" ".join(code.split()))
    b.symbol = r["qualified"]
    b.anchor = dict(repo="cjcj",file=path(key),line=r["line"],symbol=b.symbol,pattern=lines[0].strip()[:85])
    return b

def vc(b,name,domain,bad,mutated_bad,contract,mutation):
    """Both queries use the SAME domain. A killed mutant also witnesses reachability."""
    require(name not in cases and re.fullmatch(r'\w+',name),name)
    manifest["anchors"].append(dict(model=name,**b.anchor))
    cases[name]=(domain,bad,mutated_bad,contract,mutation)

def observe(name, constraints, **values):
    observations[name] = constraints,values

def replay_findings():
    for name,(constraints,values) in observations.items():
        solver.push()
        solver.add(constraints)
        require(check_z3(solver)==sat,name)
        m=solver.model()
        yield name, {k:str(m.eval(v,model_completion=True)) for k,v in values.items()}
        solver.pop()

def replay():
    for name,(domain,bad,negative,summary,mutant) in cases.items():
        solver.push()
        solver.add(domain)
        for which,q,expected,msg in [('fixed',bad,unsat,summary),('neg',negative,sat,mutant)]:
            solver.push()
            solver.add(q)
            result=check_z3(solver)
            if result!=expected:
                raise RuntimeError((name,which,result,solver.model() if result==sat else solver.reason_unknown()))
            print(f"[PASS] {name}/{which}: z3 {str(result).upper()} ({msg})")
            solver.pop()
        solver.pop()

def table(key,pairs,default):
    out=default
    for k,v in reversed(list(pairs)):
        out=If(key==k,v,out)
    return out

def choice(x,opts):
    return Or(*[x==k for k in opts])

def drop(xs,i):
    return xs[:i]+xs[i+1:]

B=BitVec
V=BitVecVal
T=BoolVal(True)
Z=ZeroExt
I=Int
