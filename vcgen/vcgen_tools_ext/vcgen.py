"""Relational VC generation over register transfers and frozen entry projections."""
import re
from dataclasses import dataclass
import z3 as z
from extract import LEAVES, tree, num, var

CMP={"==":"!=","!=":"==",">":"<=",">=":"<","<":">=","<=":">"}
FLIP={**CMP,"&&":"||","||":"&&","&":"|","|":"&","add":"-","-":"add"}
BV=z.BitVecSort(64)


def bv(v):
    return z.BitVecVal(v,64)


def bit(p):
    return z.If(p,bv(1),bv(0))


def truth(v):
    return v!=0


def projection(region):
    """Forward substitute definitions, eliminating every temporary and phi slot."""
    env=[]
    outputs=[]
    def expand(e):
        op=e[0]
        if op=="ref":
            return env[e[1]]
        if op in LEAVES:
            return e
        args=[expand(c) for c in e[1:]]
        if op=="choose":
            return ["unless",args[0],args[2],args[1]]
        if op in ("&&","||"):
            return [("all" if op=="&&" else "any"),*args]
        return [op,*args]
    for dst,rhs,_,visible in region.code:
        term=expand(rhs)
        env.append(term)
        if visible:
            outputs.append([dst,term])
    return dict(kind=region.kind,outputs=outputs)


class Model:
    """Per-VC abstract domain. No source or expression hash is interpreted as behavior."""
    def __init__(self):
        self.funcs={}
        self.literals={}

    def op(self,op,*args):
        key=(op,len(args))
        if key not in self.funcs:
            # A call/field observation may depend on arbitrary external state.
            result=z.BoolSort() if op=="present" else BV
            self.funcs[key]=z.Function("observe."+op,*([BV]*len(args)),result)
        return self.funcs[key](*args)

    def val(self,e,slots=(),spec=False):
        op=e[0]
        if op=="ref":
            return slots[e[1]]
        if op=="in":
            return z.BitVec("entry."+e[1],64)
        if op=="num":
            return bv(e[1])
        if op in ("quote","closure","text"):
            # Injective finite atom table shared by implementation, contract and edit.
            return bv(self.literals.setdefault(tuple(e),2**62+len(self.literals)))
        xs=[self.val(x,slots,spec) for x in e[1:]]
        if op=="choose":
            return z.If(truth(xs[0]),xs[1],xs[2])
        if op=="unless":
            return z.If(xs[0]==0,xs[1],xs[2])
        if op=="present":
            return bit(self.op("present",*xs))
        if op=="!":
            return bit(xs[0]==0)
        if op=="&&":
            return z.If(truth(xs[0]),bit(truth(xs[1])),bv(0))
        if op=="||":
            return z.If(truth(xs[0]),bv(1),bit(truth(xs[1])))
        if op=="all":
            return bit(z.Not(z.Or(*[v==0 for v in xs])))
        if op=="any":
            return bit(z.Not(z.And(*[v==0 for v in xs])))
        if op in CMP:
            a,b=xs
            def relation(c):
                return {"==":a==b,"!=":a!=b,">":a>b,"<":a<b,">=":a>=b,"<=":a<=b}[c]
            return bit(z.Not(relation(CMP[op])) if spec else relation(op))
        if op=="&":
            return ~(~xs[0]|~xs[1]) if spec else xs[0]&xs[1]
        if op=="|":
            return ~(~xs[0]&~xs[1]) if spec else xs[0]|xs[1]
        if op=="add":
            return xs[0]+xs[1]
        if op=="-":
            return xs[0]-xs[1]
        if len(xs)==1 and (m:=re.fullmatch(r"call:(U?)Int(8|16|32)",op)):
            width=int(m[2])
            extend=z.ZeroExt if m[1] else z.SignExt
            return extend(64-width,z.Extract(width-1,0,xs[0]))
        if len(xs)==1 and op in ("call:UInt64","call:Int64","call:UIntNative"):
            return xs[0]
        return self.op(op,*xs)

    def wrong(self,target,e):
        def read(x):
            return self.val(x,spec=True)
        if e[0]=="unless":
            p=truth(read(e[1]))
            return z.Or(z.And(p,target!=read(e[3])),z.And(z.Not(p),target!=read(e[2])))
        if e[0] in ("add","-"):
            b=read(e[2])
            return (target-b if e[0]=="add" else target+b)!=read(e[1])
        if e[0] in ("&","|"):
            a,b=map(read,e[1:])
            if e[0]=="&":
                return z.Or(target & ~b !=0,(target ^ a)&b !=0)
            return z.Or(target & b != b,(target ^ a)&~b !=0)
        return target!=read(e)


def edits(e):
    """Generate single-site edits in the implementation tree only."""
    op=e[0]
    if op in FLIP:
        yield 0,[FLIP[op],*e[1:]],op+" -> "+FLIP[op]
    if op=="choose":
        yield 0,[op,e[1],e[3],e[2]],"swap branch successors"
    if op=="!":
        yield 0,e[1],"remove negation"
    if op=="num":
        yield 1,num(e[1]^1),f"constant {e[1]} -> {e[1]^1}"
    if op in ("text","quote"):
        s=e[1]
        q=re.match(r"""(?:[rb]|#+)?(?:"{3}|'{3}|"|')""",s)
        i=q.end() if q and op=="text" else 0
        yield 2,[op,s[:i]+"!"+s[i:]],"insert ! in "+op+" literal"
    if op in LEAVES:
        return
    if op=="concat":
        yield 1,e[1],"drop concatenation suffix"
    if op=="index" and len(e)==3 and e[2][0]!="slice":
        yield 1,["index",e[1],["add",e[2],num(1)]],"index + 1"
    if op=="store":
        yield 2,e[1],"suppress indexed write"
    if op.startswith(("send:","call:","get:","optional:")) or op in ("array","tuple","invoke","|>","template"):
        first=2 if len(e)>1 and e[1][0]=="in" and e[1][1].startswith("@state.") else 1
        if len(e)>first+1 and op.startswith("call:"):
            yield 3,[*e[:first],e[first+1],e[first],*e[first+2:]],"swap first two "+op+" arguments"
        if len(e)>first:
            yield 4,e[first],"bypass "+op+" with operand 0"
        else:
            yield 5,num(0),"replace "+op+" result by default word"
    for i,c in enumerate(e[1:],1):
        for rank,mut,desc in edits(c):
            yield rank,[*e[:i],mut,*e[i+1:]],desc


def mutations(code):
    live=set()
    candidates=[]
    for i in reversed(range(len(code))):
        dst,rhs,line,visible=code[i]
        if not visible and i not in live:
            continue
        live.update(t[1] for t in tree(rhs) if t[0]=="ref")
        for rank,m,desc in edits(rhs):
            candidates.append((rank,i,m,desc))
        if dst.startswith("write "):
            candidates.append((5,i,var(dst[6:]),"retain previous field"))
    for _,i,m,desc in sorted(candidates,key=lambda c:(c[0],c[1])):
        dst,_,line,_=code[i]
        yield i,m,f"L{line} {dst} {desc}"


def pretty(e):
    if e[0] in LEAVES:
        return str(e[1])
    return e[0]+"("+", ".join(pretty(x) for x in e[1:])+")"


def brief(s):
    return " ".join(s.split())[:130]


@dataclass
class VC:
    base: object
    fixed: object
    wrong: object
    summary: str
    edits: object
    live: list


def generate(reg,contract,key):
    from laws import properties
    m=Model()
    code=reg.code
    regs=[]
    equations=[]
    observed=[]
    for i,(dst,e,line,out) in enumerate(code):
        v=z.BitVec("r."+str(i),64)
        equations.append(v==m.val(e,regs))
        regs.append(v)
        if out:
            observed.append((dst,v))
    post=contract["outputs"]
    if not post or contract["kind"]!=reg.kind or [d for d,_ in observed]!=[d for d,_ in post]:
        raise ValueError("region or observable destinations changed")
    wrong=[m.wrong(v,e) for (_,v),(_,e) in zip(observed,post)]
    assumptions,extra,live,desc=properties(key,m,reg,regs,post)
    wrong=z.Or(*wrong,*extra)
    base=z.And(*assumptions,*equations)
    fixed=z.And(base,wrong)

    def changed():
        for i,new,reason in mutations(code):
            eq=equations.copy()
            eq[i]=regs[i]==m.val(new,regs)
            yield z.And(*assumptions,*eq,wrong),brief(reason)
    dst,e=max(post,key=lambda p:(not p[0].startswith("call "),sum(1 for _ in tree(p[1]))))
    msg=desc or f"{len(post)} output{'s' if len(post)!=1 else ''}, {dst} <- {pretty(e)}"
    return VC(base,fixed,wrong,brief(f"L{code[0][2]} {reg.kind} {msg}"),changed(),live)


class Checks:
    def __init__(self):
        self.s=z.Then("simplify","solve-eqs","simplify","smt").solver()
        self.s.set(timeout=5000)
    def check(self,formula):
        self.s.push()
        try:
            self.s.add(formula)
            result=self.s.check()
            if result==z.unknown:
                raise RuntimeError(self.s.reason_unknown())
            return result
        finally:
            self.s.pop()
    def prove(self,vc):
        if self.check(vc.fixed)!=z.unsat:
            raise ValueError("counterexample to "+vc.summary)
        if self.check(vc.base)!=z.sat or any(self.check(z.And(vc.base,p))!=z.sat for p in vc.live):
            raise ValueError("infeasible path "+vc.summary)
        for mutant,desc in vc.edits:
            if self.check(mutant)==z.sat:
                return desc,mutant
        raise ValueError("no killed mutant for "+vc.summary)
