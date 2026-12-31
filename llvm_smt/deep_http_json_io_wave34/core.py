"""Read-only declaration extraction, restricted expression lowering and proof registry."""
import ast, hashlib, json, os, re, sys, operator
from pathlib import Path
from functools import lru_cache
from z3 import *

HERE = Path(__file__).resolve().parent
SUITE = "deep_http_json_io_wave34"
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL/"engines/symbol_coverage_engine"))
import symbol_coverage as coverage

X, R = "cangjie-stdx", "cangjie-runtime"
roots = {X: Path(os.getenv("STDX_ROOT",Path(__file__).resolve().parents[3] / "cangjie-stdx")),
         R: Path(os.getenv("STDLIB_ROOT",Path(__file__).resolve().parents[3] / "cangjie-runtime"))}
MAX = 2**63-1
def between(x,lo,hi):
    return And(x>=lo,x<=hi)
def member(x,*vals):
    return Or(*[x==v for v in vals])
def bv(x,n=64):
    return BitVecVal(x,n)
def wide(x,n=64):
    return ZeroExt(n-x.size(), x)
def low(x,n):
    return Extract(n-1,0,x)
def byte(x,i):
    return Extract(i*8+7,i*8,x)
def uint(s):
    return int(re.sub(r'(ULL|u\d+|u)$','',s.replace('_','')),0)
def path(short):
    repo = R if short.split('/')[0] in ('io','fs','net','sync') else X
    if short.startswith('http/'): short = 'net/'+short
    if short.split('/')[0] in ('json','url','base64','hex'): short = 'encoding/'+short
    rel = ('src/stdx/' if repo==X else 'stdlib/libs/std/')+short
    if not rel.endswith('.c'): rel+='.cj'
    return repo,rel
@lru_cache(None)
def source(short):
    repo,rel = path(short)
    return (roots[repo]/rel).read_text()
@lru_cache(None)
def symbols(short):
    return coverage.extract_symbols(source(short), native=short.endswith('.c'))

def compact(s):
    s=re.sub(r'''(?s)("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|//[^\n]*|/\*.*?\*/''',
             lambda m:m[1] or ' ',s)
    return ' '.join(s.split())

# No eval of source. Only unsigned, side-effect-free arithmetic on supplied operands.
def expr(s,**env):
    s=re.sub(r'(?<=[0-9a-fA-F])(ULL|u8|u64)\b','',s)
    ops={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,
         ast.BitOr:operator.or_,ast.BitAnd:operator.and_,ast.BitXor:operator.xor,
         ast.LShift:operator.lshift,ast.RShift:LShR}
    def lower(t):
        if isinstance(t,ast.Name): return env[t.id]
        if isinstance(t,ast.Constant):
            return ord(t.value) if isinstance(t.value,str) else t.value
        if isinstance(t,ast.UnaryOp) and isinstance(t.op,ast.Invert): return ~lower(t.operand)
        if isinstance(t,ast.BinOp): return ops[type(t.op)](lower(t.left),lower(t.right))
        raise ValueError(s)
    return lower(ast.parse(s.strip(),mode='eval').body)

jobs={}
pins={}
class Body:
    def __init__(self,short,name,line=None):
        self.short=short
        rows=symbols(short)
        matches,status=coverage.resolve(rows,name,{line} if line else set())
        if status!='matched' or len(matches)!=1 or not matches[0]['has_body']:
            raise ValueError((short,name,line,status,[(r['line'],r['qualified']) for r in rows if r['name']==name.split('.')[-1]]))
        self.row=r=matches[0]
        lines=source(short).splitlines()[r['line']-1:r['end_line']]
        self.pattern=lines[0].strip()[:85]
        self.code=compact('\n'.join(lines))
        self.key=f"{short}:{r['line']}:{r['qualified']}"
        pins[self.key]=hashlib.sha256('\n'.join(lines).encode()).hexdigest()
        self.used=False
    def rx(self,pattern):
        match=re.search(pattern,self.code)
        if not match: raise ValueError((self.key,pattern,self.code[:300]))
        self.used=True
        return match.groups()
    def need(self,*parts):
        # Match ordered basic blocks, excluding comments.
        self.rx('.*?'.join(re.escape(p) for p in parts))
        return self
    def nums(self,fmt):
        return tuple(map(uint,self.rx(re.escape(fmt).replace(r'\#',r'(-?(?:0x[\da-fA-F_]+|\d+)(?:u\d+|ULL)?)'))))
    def num(self,fmt):
        x,=self.nums(fmt)
        return x
    def check(self,name,pre,post,mutation):
        if name in jobs or not self.used: raise ValueError((self.key,name))
        fixed,mutant=post(False),post(True)
        if not all(is_bool(p) for p in (fixed,mutant)) or fixed.eq(mutant):
            raise ValueError(('invalid VC',name))
        repo,rel=path(self.short)
        anchor=dict(model=name,repo=repo,file=rel,line=self.row['line'],symbol=self.row['qualified'],pattern=self.pattern)
        jobs[name]=(anchor,pre,fixed,mutant,mutation)

def build():
    import http_models, tape, codecs34, streams, runtime
    for module in (http_models,tape,codecs34,streams,runtime):
        module.models()
    return dict(suite=SUITE,repo=X,anchors=[v[0] for v in jobs.values()])

def validate(manifest):
    if manifest!=json.loads((HERE/'anchors.json').read_text()): raise ValueError('manifest drift')
    locked=json.loads((HERE/'bodies.json').read_text())
    if pins!=locked: raise ValueError(('source drift',[k for k in pins if pins[k]!=locked.get(k)]))
    if len(jobs)<120: raise ValueError('too few models')
