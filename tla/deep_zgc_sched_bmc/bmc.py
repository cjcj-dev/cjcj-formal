"""Small guarded-command BMC. Every edge reads the pre-state, writes simultaneously."""
from dataclasses import dataclass
import operator, re
import z3 as z
from z3 import And, Or, Not, If, Implies, BitVecVal as bv
from source import read, module

@dataclass
class Case:
    name: str
    key: str
    old: str
    new: str
    claim: str
    build: object
    args: tuple

cases=[]
def group(builder,*args):
    def add(name,key,old,new,claim):
        cases.append(Case(name,key,old,new,claim,builder,args))
    return add

class Body(str):
    def has(self,fragment):
        return fragment in self

    def before(self,x,y):
        return self.index(x)<self.index(y)

    def number(self,pattern):
        m=re.search(pattern,self)
        if not m: raise ValueError(pattern)
        return int(m[1].replace('_',''),0)

    def cmp(self,expr,x,y):
        lhs,op,rhs=re.split(r' (==|!=|>=|<=|>|<) ',expr)
        if rhs.isdecimal():
            pattern = re.escape(lhs)+' ('+re.escape(op)+r') (\d+)'
        else:
            pattern = re.escape(lhs)+r' (==|!=|>=|<=|>|<) '+re.escape(rhs)
        match=re.search(pattern+r'(?!\w)',self)
        if not match: raise ValueError(expr)
        if rhs.isdecimal(): y=int(match[2])
        return {'==':operator.eq,'!=':operator.ne,'>=':operator.ge,'<=':operator.le,
                '>':operator.gt,'<':operator.lt}[match[1]](x,y)

class Slice:
    """Apply one textual mutant in memory before lowering the selected CFG."""
    def __init__(self,case=None,negative=False):
        self.case,self.negative=case,negative
        self.used=set()

    def __getitem__(self,key):
        body=read(key)[1]
        self.used.add(key)
        if self.case and self.case.key==key:
            old,new=self.case.old,self.case.new
            if old not in body: raise ValueError((key,old,body))
            if self.negative: body=body.replace(old,new,1)
        return Body(body)

    def const(self,k,name):
        return Body(module(k)[0]).number(r'\b'+name+r'(?:\s*:\s*\w+)?\s*=\s*(0x[\d_a-fA-F]+|[\d_]+)')

def bit(cond):
    return If(cond,bv(1,8),bv(0,8))

def val(x):
    return bv(x,8) if isinstance(x,int) else x

class Machine:
    def __init__(self,k,n=2,**init):
        assert 4<=k<=8 and 2<=n<=3
        self.k,self.n=k,n
        self.init={**{'p'+str(t):0 for t in range(n)},**init}
        self.init={a:val(x) for a,x in self.init.items()}
        self.v={a:z.BitVec(a,x.size()) for a,x in self.init.items()}
        self.edges=[]
        self.safety=[]
        self.cover=[]

    def __getattr__(self,k):
        return self.v[k]

    def step(self,t,pc,label,/,guard=True,go=None,**changes):
        key='p'+str(t)
        changes[key]=pc+1 if go is None else go
        edge=And(self.v[key]==pc,guard)
        self.edges.append((t,label,edge,{a:self.v[a].sort().cast(x) for a,x in changes.items()}))

    def prove(self,src,**claims):
        self.check(claims[src.case.name])

    def check(self,*props):
        self.safety.extend(props)

    def enabled(self):
        return Or(*[g for _,_,g,_ in self.edges])

    def unfold(self):
        # A disabled choice stutters. Check every prefix, even if deadlocked.
        tid=z.BitVec('actor',2)
        nxt=self.v.copy()
        guards=[]
        for t,label,g,updates in self.edges:
            take=And(tid==t,g)
            guards.append(take)
            for a,x in updates.items():
                nxt[a]=If(take,x,nxt[a])
        bad=Not(And(*self.safety))
        states=[self.init]
        choices=[]
        violations=[]
        covers=[]
        moves=[[] for t in range(self.n)]
        for i in range(self.k+1):
            sub=[(x,states[-1][a]) for a,x in self.v.items()]
            violations.append(z.substitute(bad,*sub))
            if self.cover: covers.append(z.substitute(And(*self.cover),*sub))
            if i==self.k: break
            who=z.BitVec('schedule%d'%i,2)
            choices.append(who)
            sub.append((tid,who))
            for (t,_,_,_),g in zip(self.edges,guards):
                moves[t].append(z.substitute(g,*sub))
            states.append({a:z.substitute(x,*sub) for a,x in nxt.items()})
        moved=And(*[Or(*steps) for steps in moves])
        return states,choices,violations,And(moved,Or(*covers) if covers else True)

    def trace(self,model,states,choices,violations):
        def ev(x): return model.eval(x,model_completion=True)
        rows=[]
        for i,s in enumerate(states):
            rec={a:ev(x).as_long() for a,x in s.items()}
            if i:
                t=ev(choices[i-1]).as_long()
                sub=[(v,states[i-1][a]) for a,v in self.v.items()]
                labels=[label for u,label,g,_ in self.edges if u==t and z.is_true(ev(z.substitute(g,*sub)))]
                if len(labels)>1: raise ValueError(labels)
                rec['event']=f"T{t} "+(labels[0] if labels else 'stutter')
            if z.is_true(ev(violations[i])): rec['violation']=True
            rows.append(rec)
        return rows

def solve(m,mutation=False,save=False,probe=False):
    assert m.safety
    states,choices,bads,cover=m.unfold()
    solver=z.SolverFor('QF_BV')
    solver.set(timeout=30000)
    solver.add(*[z.ULT(t,m.n) for t in choices])
    if not mutation and not probe:
        solver.push()
        solver.add(cover)
        res=solver.check()
        if res!=z.sat: raise ValueError('fixed coverage '+str(res))
        solver.pop()
    solver.push()
    solver.add(Or(*bads))
    if mutation: solver.add(cover)
    result=solver.check()
    trace=None
    if result==z.sat and (save or not mutation):
        trace=m.trace(solver.model(),states,choices,bads)
    solver.pop()
    return str(result),trace

def pick(test,x,y):
    return If(test,val(x),val(y))
