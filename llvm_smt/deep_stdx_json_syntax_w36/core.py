"""Checked source slices, SMT obligations and failure witnesses."""
import ast
import functools
import json
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
from z3 import *

HERE = Path(__file__).resolve().parent
SUITE = 'deep_stdx_json_syntax_w36'
ROOT = Path(os.getenv('STDX_ROOT','/root/cj_build/wt_010_perf_stdx_v2'))
FORMAL = HERE.parents[1]
sys.path.insert(0,str(FORMAL/'engines/symbol_coverage_engine'))
import symbol_coverage as sc

REPO = 'cangjie-stdx'
anchors = []
manifest = dict(suite=SUITE,repo=REPO,anchors=anchors)
cases = []
issues = {}
sources = {}
@functools.lru_cache(None)
def source(path):
    assert path.split('/')[0] in {'syntax','log','logger','serialization','encoding','aspectCJ'}
    rel = 'src/stdx/'+path
    s = (ROOT/rel).read_text()
    sources[rel] = s
    return s, sc.extract_symbols(s,native=path.endswith('.c'))

def need(body,*fragments):
    flat = ' '.join(body.split())
    for f in fragments:
        if f not in flat:
            raise ValueError(f'missing {f!r} in {flat[:140]}')
    return body

def rx(p,s):
    m = re.search(p,s,re.S)
    if not m:
        raise ValueError(f'missing {p} in {s[:130]}')
    return m[1]

def num(p,s):
    return int(rx(p,s),0)

def const(path,key):
    return num(r'\b'+key+r'\b[^=\n]*=\s*(0[xb][\da-fA-F_]+|[\d_]+)',source(path)[0])

class Fn(str):
    def __new__(cls,path,symbol,*checks,which=None):
        s,rows = source(path)
        rows = [r for r in rows if r['has_body'] and symbol in (r['qualified'],r['name'])]
        if which is None and len(rows)!=1:
            raise ValueError((symbol,[(r['line'],r['qualified']) for r in rows]))
        r = rows[which or 0]
        lines = s.splitlines()[r['line']-1:r['end_line']]
        b = str.__new__(cls,'\n'.join(lines))
        b.ref = dict(repo=REPO,file='src/stdx/'+path,line=r['line'],symbol=r['qualified'],pattern=lines[0].strip()[:100])
        need(b,*checks)
        return b

    def prove(self,model,pre,correct,mutated,claim,mutation):
        assert is_bool(correct) and is_bool(mutated) and not correct.eq(mutated), model
        anchors.append(dict(model=model,**self.ref))
        cases.append((model,pre,correct,mutated,claim,mutation))

def issue(key,*conditions,**witness):
    s = Solver()
    s.set(timeout=5000)
    s.add(*conditions)
    if s.check()!=sat:
        raise ValueError(key)
    issues[key]={k:str(s.model().eval(v,model_completion=True)) for k,v in witness.items()}

def either(x,values):
    return Or(*[x==v for v in values])

def between(x,l,h):
    return And(UGE(x,l),ULE(x,h))

def bv(n,w=8):
    return BitVecVal(n,w)

def char(literal):
    return ord(ast.literal_eval(literal))

def table(x,items,default=255):
    y = bv(default)
    for i,v in items:
        y = If(x==i,bv(v),y)
    return y

def bits(expr,values):
    """Translate the unsigned, fixed-width arithmetic subset used by the codecs."""
    def lower(n):
        if isinstance(n,ast.Name): return values[n.id]
        if isinstance(n,ast.Constant): return n.value
        if isinstance(n,ast.BinOp):
            a,b = lower(n.left),lower(n.right)
            op = {ast.LShift:lambda:a<<b,ast.RShift:lambda:LShR(a,b),ast.BitOr:lambda:a|b,
                  ast.BitAnd:lambda:a&b,ast.Add:lambda:a+b,ast.Sub:lambda:a-b}
            return op[type(n.op)]()
        raise ValueError(expr)
    return lower(ast.parse(re.sub(r'(?<=\w)u(?:8|32|64)\b','',expr.strip()),mode='eval').body)
