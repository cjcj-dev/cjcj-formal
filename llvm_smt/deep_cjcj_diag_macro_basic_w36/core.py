"""Symbol extraction and source-slice verification. No compiler checkout writes."""
from paired_smt import FORMAL, source_root, check_z3
import sys, re, os, json, time, hashlib
from functools import lru_cache
from pathlib import Path
import operator
from z3 import *
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SUITE = 'deep_cjcj_diag_macro_basic_w36'
ROOT = source_root("cjcj")
sys.path.insert(0,str(FORMAL/'engines/symbol_coverage_engine'))
import symbol_coverage as sc

# Pin the enclosing code too, including guards outside each modeled slice.
source_ids={}
@lru_cache(None)
def source(path):
    raw=(ROOT/path).read_bytes()
    source_ids[path]=hashlib.sha256(raw).hexdigest()
    text = raw.decode('utf-8')
    return text.splitlines(), sc.extract_symbols(text,native=False)

class Body(str):
    def g(self,rx,idx=1):
        m = re.search(rx,self)
        if not m: raise ValueError((rx,self[:400]))
        return m.group(idx)
    def n(self,rx):
        return int(self.g(rx),0)
    def has(self,*parts):
        return all(p in self for p in parts)
    def need(self,*parts):
        for p in parts:
            if p not in self: raise ValueError((p,self[:500]))
        return self
    def op(self,rx,a,b,unsigned=False):
        op=self.g(rx)
        if unsigned and op in ('<','>','<=','>='):
            return {'<':ULT,'>':UGT,'<=':ULE,'>=':UGE}[op](a,b)
        return {'<':operator.lt,'>':operator.gt,'<=':operator.le,'>=':operator.ge,
                '==':operator.eq,'!=':operator.ne,'+':operator.add,'-':operator.sub,
                '*':operator.mul,'|':operator.or_,'&':operator.and_,'^':operator.xor,
                '&&':And,'||':Or}[op](a,b)
    def step(self,field):
        return {'++':1,'--':-1}[self.g(re.escape(field)+r'(\+\+|--)')]
    def flag(self,field):
        return self.g(re.escape(field)+'(true|false)')=='true'
    def const(self,name):
        return Body('\n'.join(source(self.path)[0])).n(r'\b'+name+r': \w+ = (0x[\da-fA-F]+|\d+)')
    def pred(self,rx,atoms):
        """Lower disjunctions of conjunctions. Atomic predicates bind typed IR terms."""
        s=self.g(rx)
        def atom(k):
            if k.startswith('!') and k not in atoms: return Not(atom(k[1:]))
            return atoms[k]
        return Or(*[And(*[atom(a) for a in c.split(' && ')]) for c in s.split(' || ')])
    def alter(self,old,new):
        self.need(old)
        out=Body(self.replace(old,new,1))
        out.__dict__.update(self.__dict__)
        return out

@lru_cache(None)
def fn(file,name,line=None):
    pkg,stem=file.split('/')
    path=f'packages/{pkg}/src/{stem}.cj'
    lines,rows=source(path)
    if line is None and sum(r['qualified']==name for r in rows)==1:
        line=next(r['line'] for r in rows if r['qualified']==name)
    found,why=sc.resolve(rows,name,{line} if line else set())
    if why!='matched' or len(found)!=1: raise ValueError((file,name,why,[r['line'] for r in rows if r['qualified']==name]))
    row=found[0]
    if not row['has_body']: raise ValueError(row)
    start=row['line']
    text='\n'.join(lines[start-1:row['end_line']])
    b=Body(' '.join(re.sub(r'//[^\n]*','',text).split()))
    b.path,b.symbol,b.line,b.pattern=path,row['qualified'],start,lines[start-1].strip()[:100]
    return b

def file(key):
    return lambda name,line=None:fn(key,name,line)

def low(x,w): return Extract(w-1,0,x)
def zext(x,w=64): return ZeroExt(w-x.size(),x)
def sext(x,w=64): return SignExt(w-x.size(),x)
def bv(x,w=64): return BitVecVal(x,w)
def vmax(x,y): return If(x>y,x,y)
def vmin(x,y): return If(x<y,x,y)
def count(*terms): return Sum(*[If(t,1,0) for t in terms])
def same(a,b):
    if isinstance(b,(tuple,list)):
        if len(a)!=len(b): raise ValueError('arity')
        return And(*[same(x,y) for x,y in zip(a,b)])
    return a==b

anchors=[]
solver=Solver()
solver.set(timeout=5000)
def check(formula,expect,label):
    solver.push()
    try:
        solver.add(formula)
        result=check_z3(solver)
        if result!=expect:
            raise RuntimeError((label,result,solver.model() if result==sat else solver.reason_unknown(),str(formula)[:650]))
        if result==sat: return solver.model()
    finally:
        solver.pop()

def prove(b,name,summary,old,new,translate,expected,pre=True):
    """Check the same postcondition on source and on one local source rewrite."""
    mutant=b.alter(old,new)
    def bad(src):
        value=translate(src)
        post=expected(value) if callable(expected) else same(value,expected)
        if not is_bool(post): raise TypeError((name,post))
        return And(pre,Not(post))
    if any(a['model']==name for a in anchors): raise ValueError(name)
    check(bad(b),unsat,name+'/fixed')
    check(bad(mutant),sat,name+'/neg')
    anchors.append(dict(model=name,repo='cjcj',file=b.path,line=b.line,symbol=b.symbol,pattern=b.pattern))
    print(f'[PASS] {name}/fixed: z3 UNSAT ({summary})')
    print(f"[PASS] {name}/neg: z3 SAT ({old.strip()} -> {new.strip() or 'deleted'})")

def manifest():
    return dict(suite=SUITE,repo='cjcj',anchors=anchors)
