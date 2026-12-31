"""Bit-vector lowering, positive checks and source-AST mutants."""
import copy
import hashlib
import z3

OPS=('==','!=','<','<=','>','>=')
FLIP={'==':'!=','!=':'==','<':'<=','<=':'<','>':'>=','>=':'>','&&':'||','||':'&&','+':'-','-':'+','*':'+','/':'*','%':'/','<<':'>>','>>':'<<','&':'|','|':'&','^':'|'}


class Unsupported(Exception):
    pass


def digest(s):
    return int.from_bytes(hashlib.sha256(s.encode()).digest()[:8],'big')


class Lower:
    """wide unifies the integer sorts, as required to relate safety facts."""
    def __init__(self,wide=False):
        self.wide=wide
        self.sizes=[]

    def bits(self,t):
        if t=='b':
            return 1
        return 64 if self.wide or t=='ref' else int(t[1:])

    def bv(self,node,bits):
        e=self(node)
        if z3.is_bool(e):
            e=z3.If(e,z3.BitVecVal(1,8),z3.BitVecVal(0,8))
        n=e.size()
        if n<bits:
            return z3.SignExt(bits-n,e) if node[1][0]=='i' else z3.ZeroExt(bits-n,e)
        return e if n==bits else z3.Extract(bits-1,0,e)

    def boolean(self,node):
        e=self(node)
        return e if z3.is_bool(e) else e!=0

    def __call__(self,n):
        op,t=n[:2]
        if op=='input':
            name=n[2]
            if self.wide:
                name=name.replace('.size()','.size').replace('->size()','.size')
                if t=='b':
                    for tail in ('.isEmpty()','.empty()'):
                        if name.endswith(tail):
                            return self(['input','i64',name[:-len(tail)]+'.size'])==0
                    if '(' not in name and '.' not in name:
                        return z3.BitVec(name,64)!=0
                e=z3.Bool(name) if t=='b' else z3.BitVec(name,64)
                if name.endswith('.size'):
                    self.sizes.append(e>=0)
                return e
            return z3.Bool(name) if t=='b' else z3.BitVec(name+':'+t,self.bits(t))
        if op=='const':
            return z3.BoolVal(n[2]) if t=='b' else z3.BitVecVal(n[2],self.bits(t))
        if op=='literal':
            return z3.BitVecVal(digest(n[2]),64)
        if op=='!':
            return z3.Not(self.boolean(n[2]))
        if op in ('&&','||'):
            return (z3.And if op=='&&' else z3.Or)(self.boolean(n[2]),self.boolean(n[3]))
        if op in ('neg','~'):
            e=self.bv(n[2],self.bits(t))
            return -e if op=='neg' else ~e
        if op=='cast':
            return self.bv(n[2],self.bits(t))
        x,y=n[2:]
        if op in OPS:
            if x[1]=='b' and y[1]=='b':
                a,b=self.boolean(x),self.boolean(y)
                if op not in ('==','!='):
                    raise Unsupported()
                return a==b if op=='==' else a!=b
            bits=max(self.bits(x[1]),self.bits(y[1]),8)
            a,b=self.bv(x,bits),self.bv(y,bits)
            if op in ('==','!='):
                return a==b if op=='==' else a!=b
            if 'u' in (x[1][0],y[1][0]):
                return {'<':z3.ULT,'<=':z3.ULE,'>':z3.UGT,'>=':z3.UGE}[op](a,b)
            return {'<':a<b,'<=':a<=b,'>':a>b,'>=':a>=b}[op]
        if t[0] not in 'iu' :
            raise Unsupported()
        bits=self.bits(t)
        a,b=self.bv(x,bits),self.bv(y,bits)
        u=t[0]=='u'
        if op=='/': return z3.UDiv(a,b) if u else a/b
        if op=='%': return z3.URem(a,b) if u else z3.SRem(a,b)
        if op=='>>': return z3.LShR(a,b) if u else a>>b
        return {'+':lambda:a+b,'-':lambda:a-b,'*':lambda:a*b,'<<':lambda:a<<b,'&':lambda:a&b,'|':lambda:a|b,'^':lambda:a^b}[op]()


def show(n):
    if n[0] in ('input','const','literal'):
        return str(n[2]) + ('' if n[0]!='input' or n[1]=='ref' else ':'+n[1])
    if len(n)==3:
        return (n[1] if n[0]=='cast' else n[0])+'['+show(n[2])+']'
    return '['+show(n[2])+' '+n[0]+' '+show(n[3])+']'


def mutants(n):
    """One source AST edit at a time: operator, constant, cast width, polarity."""
    op=n[0]
    if op=='const':
        m=n[:]
        m[2]=not n[2] if n[1]=='b' else n[2]+1
        yield m,'const %s -> %s'%(n[2],m[2])
        return
    if op=='literal':
        yield ['literal',n[1],n[2]+'~'],'literal '+n[2]+' changed'
        return
    if op=='input':
        if n[1]=='b':
            yield ['!','b',n],'invert '+show(n)
        return
    if op=='!':
        yield n[2],'drop negation of '+show(n[2])
    if op in FLIP:
        yield [FLIP[op]]+n[1:],op+' -> '+FLIP[op]
    if op in ('&&','||'):
        yield n[3],'drop operand '+show(n[2])
    if op=='cast' and n[1][1:]!='8':
        yield ['cast',n[1],['cast','u8',n[2]]],n[1]+' cast narrowed to 8 bits'
    if op in ('neg','~'):
        yield n[2],'drop unary '+op
    for k in range(2,len(n)):
        for m,d in mutants(n[k]):
            yield n[:k]+[m]+n[k+1:],d


class Prover:
    def __init__(self):
        self.s=z3.Solver()
        self.s.set(timeout=5000)

    def check(self,*xs):
        self.s.push()
        self.s.add(*xs)
        r=str(self.s.check())
        self.model=self.s.model() if r=='sat' else None
        self.s.pop()
        return r

    def safety(self,obligation,facts):
        """unsat with a satisfiable context, and sat after deleting a used guard."""
        low=Lower(True)
        fs=[low.boolean(f) for f in facts]
        goal=z3.Not(low.boolean(obligation))
        if self.check(*fs,*low.sizes)!='sat':
            return 'context',None
        r=self.check(*fs,*low.sizes,goal)
        if r!='unsat':
            return r,str(self.model)[:200].replace('\n',' ')
        for k,f in enumerate(facts):
            if self.check(*(fs[:k]+fs[k+1:]),*low.sizes,goal)=='sat':
                return 'proved',(show(f),'drop guard '+show(f)+' cex '+str(self.model)[:100])
        if self.check(*low.sizes,goal)=='sat':
            return 'proved',(' and '.join(map(show,facts)),'drop all dominating guards, cex '+str(self.model)[:100])
        return 'trivial',None

    def outcome(self,arms,tail,ids):
        low=Lower()
        out=z3.BitVecVal(ids[tail],16)
        for g,e in reversed(arms):
            out=z3.If(low.boolean(g),z3.BitVecVal(ids[e],16),out)
        return out

    def decision(self,now,contract):
        """First-match CFG result against each frozen path postcondition."""
        ids={}
        for arms,tail in (now,contract):
            for e in [e for g,e in arms]+[tail]:
                ids.setdefault(e,len(ids))
        low=Lower()
        misses=[]
        post=[]
        for g,e in contract[0]:
            c=low.boolean(g)
            post.append((z3.And(*misses,c),ids[e]))
            misses.append(z3.Not(c))
        post.append((z3.And(*misses),ids[contract[1]]))
        def wrong(out):
            return z3.Or(*[z3.And(p,out!=k) for p,k in post])
        dead=[k for k,(p,_) in enumerate(post[:-1]) if self.check(p)=='unsat']
        r=self.check(wrong(self.outcome(*now,ids)))
        if r!='unsat':
            return r,None,dead
        arms,tail=now
        for k,(g,e) in enumerate(arms):
            for m,d in mutants(g):
                try:
                    if self.check(wrong(self.outcome(arms[:k]+[[m,e]]+arms[k+1:],tail,ids)))=='sat':
                        return 'proved',(d+' cex '+str(self.model)[:80]),dead
                except (Unsupported,z3.Z3Exception):
                    pass
        # An atomic guard with no smaller edit: invert the branch itself.
        for k,(g,e) in enumerate(arms):
            if self.check(wrong(self.outcome(arms[:k]+[[['!','b',g],e]]+arms[k+1:],tail,ids)))=='sat':
                return 'proved','invert branch '+show(g),dead
        return 'survived',None,dead

    def slots(self,now,contract):
        """Every named destination receives its frozen value."""
        if [n for n,_ in now]!=[n for n,_ in contract]:
            return 'shape',None
        def differ(slots):
            low=Lower()
            xs=[]
            for (n,x),(_,y) in zip(slots,contract):
                if (x[1]=='b')!=(y[1]=='b'):
                    raise Unsupported()
                if y[1]=='b':
                    xs.append(low.boolean(x)!=low.boolean(y))
                else:
                    b=max(low.bits(x[1]),low.bits(y[1]))
                    xs.append(low.bv(x,b)!=low.bv(y,b))
            return z3.Or(*xs)
        r=self.check(differ(now))
        if r!='unsat':
            return r,None
        for k,(n,x) in enumerate(now):
            for m,d in mutants(x):
                if x[0]=='input':
                    continue
                try:
                    if self.check(differ(now[:k]+[[n,m]]+now[k+1:]))=='sat':
                        return 'proved','slot '+n+': '+d
                except (Unsupported,z3.Z3Exception):
                    pass
        for k in range(1,len(now)):
            a,b=now[k-1],now[k]
            if (a[1][1]=='b')==(b[1][1]=='b') and self.check(differ(now[:k-1]+[[a[0],b[1]],[b[0],a[1]]]+now[k+1:]))=='sat':
                return 'proved','swap values of '+a[0]+' and '+b[0]
        return 'survived',None
