"""Restricted Cangjie expression translator. Control-flow paths are composed in the models."""
import ast, operator
from source import *
import z3 as z
from z3 import And, Or, Not, If, Implies, Int, Ints, Bool, Bools, BitVec, BitVecs, BitVecVal, Extract, ZeroExt, Concat, LShR, ULT, ULE, UGE, UGT

MAX=2**63-1
MIN=-2**63
def between(v,lo,hi): return And(v>=lo,v<=hi)
def ub(v,lo,hi): return And(UGE(v,lo),ULE(v,hi))
def cut(v,n):
    if isinstance(v,int): return v%(1<<n)
    if not z.is_bv(v): return v  # in-range cast on mathematical paths
    return Extract(n-1,0,v) if v.size()>=n else ZeroExt(n-v.size(),v)

def trunc(x,y):
    # Mathematical paths use positive divisors. Cangjie truncates toward zero.
    if isinstance(x,int) and isinstance(y,int):
        return x//y if x>=0 else -((-x)//y)
    if isinstance(x,int): x=z.IntVal(x)
    return If(x<0,-((-x)/y),x/y)

OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.BitAnd:operator.and_,
     ast.BitOr:operator.or_,ast.BitXor:operator.xor,ast.LShift:operator.lshift,ast.Pow:operator.pow,
     ast.Eq:operator.eq,ast.NotEq:operator.ne,ast.Lt:operator.lt,ast.LtE:operator.le,ast.Gt:operator.gt,ast.GtE:operator.ge}
UOPS={ast.Lt:ULT,ast.LtE:ULE,ast.Gt:UGT,ast.GtE:UGE}
def binary(op,x,y,unsigned):
    bv=z.is_bv(x) or z.is_bv(y)
    if bv and unsigned and op in UOPS: return UOPS[op](x,y)
    if op is ast.RShift:
        if z.is_bv(x): return LShR(x,y) if unsigned else x>>y
        if isinstance(x,int): return x>>y
        return x/(2**y)
    if op is ast.LShift and z.is_int(x): return x*(2**y)
    if op in (ast.Div,ast.Mod):
        if bv:
            if op is ast.Mod: return (z.URem if unsigned else z.SRem)(x,y)
            return z.UDiv(x,y) if unsigned else x/y
        q=trunc(x,y)
        return q if op is ast.Div else x-q*y
    if op in (ast.Eq,ast.NotEq) and (z.is_fp(x) or z.is_fp(y)):
        return z.fpEQ(x,y) if op is ast.Eq else Not(z.fpEQ(x,y))
    return OPS[op](x,y)

@lru_cache(None)
def parse(s): return ast.parse(s,mode='eval').body

def expr(s,env,u=False):
    s=re.sub(r"\b[br]'(.)'",lambda m:str(ord(m[1])),s)
    s=re.sub(r'(?<=[0-9a-fA-F])[ui](8|16|32|64)\b','',s)
    s=re.sub('!(?!=)','~',s.replace('&&',' and ').replace('||',' or ')).strip()
    # Dotted names, array reads, unsafe blocks and library calls can be bound by path.
    env=dict(env)
    for i,k in enumerate(sorted(env,key=len,reverse=True)):
        if not k.isidentifier() or k in ('from','in','is'):
            if k in s:
                s=s.replace(k,'_arg'+str(i))
                env['_arg'+str(i)]=env[k]
    def visit(n):
        if isinstance(n,ast.Name): return env[n.id]
        if isinstance(n,ast.Constant): return env["None"] if n.value is None else n.value
        if isinstance(n,ast.Tuple): return tuple(map(visit,n.elts))
        if isinstance(n,ast.BoolOp): return (And if isinstance(n.op,ast.And) else Or)(*map(visit,n.values))
        if isinstance(n,ast.UnaryOp):
            v=visit(n.operand)
            if isinstance(n.op,ast.USub): return -v
            if isinstance(n.op,ast.Invert): return Not(v) if z.is_bool(v) or isinstance(v,bool) else ~v
        if isinstance(n,ast.BinOp): return binary(type(n.op),visit(n.left),visit(n.right),u)
        if isinstance(n,ast.Compare) and len(n.ops)==1:
            return binary(type(n.ops[0]),visit(n.left),visit(n.comparators[0]),u)
        if isinstance(n,ast.Call):
            f=n.func.id
            args=list(map(visit,n.args))
            if f in env: return env[f](*args)
            if re.fullmatch('U?Int(8|16|32|64)',f): return cut(args[0],int(f.split('Int')[1]))
            if f=='Rune': return args[0]
        raise ValueError(ast.dump(n))
    try: return visit(parse(s))
    except Exception as err: raise ValueError(s) from err

@lru_cache(None)
def constants(file):
    env={}
    src='\n'.join(read(file+'.cj')[0]).replace('+\n','+ ')
    for k,s in re.findall(r'^const (\w+)(?:: [\w<>]+)? = (.+)$',src,re.M):
        try:
            val=expr(s.split('//')[0],env)
            if isinstance(val,int): env[k]=val
        except (ValueError,SyntaxError): pass
    return env

class Body:
    def __init__(self,file,env=None,u=False,mutation=None):
        self.file=file
        self.env={'true':True,'false':False,'Int64.Max':MAX,'Int64.Min':MIN,**constants(file),**(env or {})}
        self.u=u
        self.mutation=mutation
    def raw(self,line):
        s=read(self.file+'.cj')[0][line-1].split('//')[0].strip()
        if self.mutation and self.mutation[0]==line:
            _,old,new=self.mutation
            if old not in s: raise ValueError((line,s,old))
            s=s.replace(old,new,1)
        return " ".join(s.split())
    def calc(self,text,**env): return expr(text,{**self.env,**env},self.u)
    def __call__(self,line,rx=None,**env):
        s=self.raw(line) if isinstance(line,int) else ' '.join(self.raw(i) for i in line)
        if rx:
            m=re.search(rx,s)
            if not m: raise ValueError((line,s,rx))
            s=m[1]
        else:
            s=re.sub(r'^.*?\b(?:if|while) \((.*)\) \{.*$',r'\1',s)
            s=re.sub(r'^case .*? => |^return |^.*? = ', '',s)
            m=re.fullmatch(r'(\w+) ([-+*/%|&]|>>|<<)= (.+)',s)
            if m: s=f'{m[1]} {m[2]} ({m[3]})'
            if s.endswith(('++','--')): s=s[:-2]+s[-1]+'1'
        return self.calc(s,**env)
    def branch(self,line,**env):
        c,x,y=re.search(r'if \((.*?)\) \{ (.*?) \} else \{ (.*?) \}',self.raw(line)).groups()
        return If(*(self.calc(s,**env) for s in (c,x,y)))

cases=[]
def group(file,env=None,u=False):
    def register(name,mut,pre,post):
        a=anchor(name,file,mut[0])
        if not a['line']<=mut[0]<=symbol(file,mut[0])['end_line']: raise ValueError(name)
        fixed=post(Body(file,env,u))
        bad=post(Body(file,env,u,mut))
        if z.eq(z.BoolVal(fixed) if isinstance(fixed,bool) else fixed,z.BoolVal(bad) if isinstance(bad,bool) else bad):
            raise ValueError('unused mutation '+name)
        cases.append((a,mut,pre,fixed,bad))
    return register
