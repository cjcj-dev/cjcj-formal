"""Lower Cangjie expressions, read from extracted production bodies, to Z3 bit-vectors."""
import ast, re
import z3 as z
from bmc import Machine, group, bit, pick, bv, If, And, Or, Not, Implies
from source import module

class SInt(int): pass
CLOSE={'(':')','{':'}','[':']'}

def balanced(s,i):
    depth=0
    for j in range(i,len(s)):
        if s[j] in '({[': depth+=1
        elif s[j] in ')}]':
            depth-=1
            if depth==0: return j+1
    raise ValueError(s[i:])

def expr_at(s,i):
    """Longest expression starting at i; bodies have newlines collapsed to spaces."""
    start=i
    while True:
        while s[i] in '!-~ ': i+=1
        if s.startswith('if (',i):
            i=balanced(s,i+3); i=balanced(s,s.index('{',i))
            assert s.startswith(' else ',i),s[i:]
            i=balanced(s,s.index('{',i))
        elif s.startswith('unsafe {',i): i=balanced(s,i+7)
        elif s[i]=='(': i=balanced(s,i)
        else:
            m=re.compile(r'[\w.]+').match(s,i)
            if not m: raise ValueError(s[start:start+80])
            i=m.end()
            while i<len(s) and s[i]=='(':
                i=balanced(s,i)
                m=re.compile(r'\.[\w.]+').match(s,i)
                if m: i=m.end()
        m=re.compile(r' (==|!=|>=|<=|<<|>>|&&|\|\||[-+*/%&|^<>]) ').match(s,i)
        if not m: return s[start:i]
        i=m.end()

def to_py(s):
    while True:
        j=s.find('unsafe {')
        if j<0: break
        e=balanced(s,j+7); s=s[:j]+'('+s[j+8:e-1].strip()+')'+s[e:]
    while True:
        m=re.search(r'\bif \(',s)
        if not m: break
        j=m.start(); a=balanced(s,j+3); b=balanced(s,s.index('{',a))
        e=s.index('{',b); f=balanced(s,e)
        s=f"{s[:j]}(({s[s.index('{',a)+1:b-1].strip()}) IF ({s[j+4:a-1]}) ELSE ({s[e+1:f-1].strip()})){s[f:]}"
    s=s.replace(' IF ',' if ').replace(' ELSE ',' else ')
    def lit(m):
        n=str(int(m[1].replace('_',''),0))
        return f'SINT({n})' if m[2]=='i' else n
    s=re.sub(r'\b(0x[0-9A-Fa-f_]+?|\d[\d_]*?)_?([iu])(?:8|16|32|64)\b',lit,s)
    s=s.replace('&&',' and ').replace('||',' or ')
    return re.sub(r'!(?!=)','~',s).strip()

def resize(x,w):
    if isinstance(x,bool): return bv(int(x),w)
    if isinstance(x,int): return bv(x,w)
    if z.is_bool(x): return If(x,bv(1,w),bv(0,w))
    return x if x.size()==w else z.ZeroExt(w-x.size(),x) if x.size()<w else z.Extract(w-1,0,x)

def same(a,b):
    if isinstance(a,int) and isinstance(b,int): return bv(a,64),bv(b,64)
    if isinstance(a,int): return resize(a,b.size()),b
    if isinstance(b,int): return a,resize(b,a.size())
    w=max(a.size(),b.size()); return resize(a,w),resize(b,w)

LOADS=re.compile(r'(raw|wasm)Read|atomicLoad|memLd|ringLoad|^zLd|ringPtr|make$')
class F:
    """One declaration body plus an environment; undefined locals resolve through their let."""
    def __init__(self,c,key,maxw=64,signed=False,**env):
        self.c,self.key,self.mod,self.body=c,key,key.split(':')[0],c[key]
        self.env,self.maxw,self.signed=env,maxw,signed

    def name(self,n):
        if n in self.env: return self.env[n]
        if n in ('true','false'): return n=='true'
        if re.search(r'\b(let|var) '+n+r'\b',self.body): return self.let(n)
        if n.isupper() or n.startswith('Z_'):
            m=re.search(r'\bconst '+n+r'\b[^=\n]*= *([^/\n]+)',module(self.mod)[0])
            if m: return self.text(m[1].strip())
        raise KeyError((self.key,n))

    def ev(self,n):
        if isinstance(n,ast.Constant): return n.value
        if isinstance(n,ast.Name): return self.name(n.id)
        if isinstance(n,ast.Attribute): return self.name(n.attr) if n.attr!='raw' else self.ev(n.value)
        if isinstance(n,ast.IfExp):
            t=self.ev(n.test); a,b=self.ev(n.body),self.ev(n.orelse)
            if isinstance(t,bool): return a if t else b
            a,b=same(a,b); return If(t,a,b)
        if isinstance(n,ast.BoolOp):
            return (And if isinstance(n.op,ast.And) else Or)(*[self.ev(x) for x in n.values])
        if isinstance(n,ast.UnaryOp):
            x=self.ev(n.operand)
            if isinstance(n.op,ast.USub): return SInt(-x) if isinstance(x,int) else -x
            if isinstance(x,bool) or z.is_bool(x): return Not(x)
            return ~x if not isinstance(x,int) else x^(2**64-1)
        if isinstance(n,ast.Compare):
            x,y=self.ev(n.left),self.ev(n.comparators[0]); op=type(n.ops[0])
            sg=self.signed or isinstance(x,SInt) or isinstance(y,SInt)
            x,y=same(x,y)
            return {ast.Eq:lambda:x==y,ast.NotEq:lambda:x!=y,
                ast.Lt:lambda:x<y if sg else z.ULT(x,y),ast.LtE:lambda:x<=y if sg else z.ULE(x,y),
                ast.Gt:lambda:x>y if sg else z.UGT(x,y),ast.GtE:lambda:x>=y if sg else z.UGE(x,y)}[op]()
        if isinstance(n,ast.BinOp):
            x,y=self.ev(n.left),self.ev(n.right); op=type(n.op); ints=isinstance(x,int) and isinstance(y,int)
            x,y=same(x,y)
            r={ast.Add:lambda:x+y,ast.Sub:lambda:x-y,ast.Mult:lambda:x*y,ast.Div:lambda:z.UDiv(x,y),
               ast.Mod:lambda:z.URem(x,y),ast.BitAnd:lambda:x&y,ast.BitOr:lambda:x|y,ast.BitXor:lambda:x^y,
               ast.LShift:lambda:x<<y,ast.RShift:lambda:z.LShR(x,y)}[op]()
            return z.simplify(r).as_long() if ints else r
        if isinstance(n,ast.Call):
            f=n.func.id if isinstance(n.func,ast.Name) else n.func.attr
            if f=='SINT': return SInt(n.args[0].value)
            if f in self.env: return self.env[f](*[self.ev(a) for a in n.args])
            m=re.fullmatch(r'U?Int(8|16|32|64)',f)
            if m:
                x=self.ev(n.args[0]); w=min(int(m[1]),self.maxw)
                return x if isinstance(x,int) else resize(x,w)
            if LOADS.search(f):
                for q in ast.walk(n):
                    if isinstance(q,ast.Name) and q.id in self.env and q.id.isupper(): return self.env[q.id]
                return self.ev(n.args[0])
        raise ValueError((self.key,ast.dump(n)))

    def text(self,s): return self.ev(ast.parse(to_py(s),mode='eval').body)
    def after(self,mark,nth=0):
        i=-1
        for _ in range(nth+1): i=self.body.index(mark,i+1)
        return self.text(expr_at(self.body,i+len(mark)))
    def let(self,n):
        m=re.search(r'\b(?:let|var) '+n+r'(?:: \w+)? = ',self.body)
        return self.text(expr_at(self.body,m.end()))
    def set(self,n):
        m=re.search(r'(?<!let )(?<!var )(?<![\w.])'+re.escape(n)+r' ([-+]?)= ',self.body)
        x=self.text(expr_at(self.body,m.end()))
        if not m[1]: return x
        a,b=same(self.name(n.split('.')[-1]),x); return a+b if m[1]=='+' else a-b
    def when(self,mark):
        i=self.body.index(mark); j=max(self.body.rfind('if (',0,i+4),self.body.rfind('while (',0,i+7))
        j=self.body.index('(',j); return self.text(self.body[j+1:balanced(self.body,j)-1])
    def ret(self,nth=0): return self.after('return ',nth)
    def has(self,s): return s in self.body

class M(Machine):
    """Machine whose assignments are resized to the declared state width."""
    def step(self,t,pc,label,/,guard=True,go=None,**changes):
        changes={a:resize(x,self.v[a].size()) for a,x in changes.items()}
        if z.is_bv(go): go=resize(go,8)
        super().step(t,pc,label,guard,go,**changes)

def sym(n,w): return z.BitVec(n+'_in',w)
def b64(x): return bv(x,64)
def b32(x): return bv(x,32)
