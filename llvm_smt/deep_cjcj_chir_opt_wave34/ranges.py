"""Inclusive ranks, interval hulls and order-sensitive transfers."""
from core import *
from functools import reduce

def ra(name): return opt('RangeAnalysis',name)
def subset(p,q): return z.And(p[0]>=q[0],p[1]<=q[1])
def valid(p): return p[0]<=p[1]

def lattice():
    join=ra('ArenaJoinFact').need('widen && rhs.lo < old.lo','widen && rhs.hi > old.hi',
        'if (widened) { UInt64.Max } else { possibleBits }')
    meet=ra('RefineEdge')
    lower,upper=join.get(r'else { (\w+)\(old.lo, rhs.lo\) } .*?else { (\w+)\(old.hi, rhs.hi\) }')
    a,b=meet.get(r'let common = ArenaInterval\((\w+)\(x.lo, y.lo\), (\w+)\(x.hi, y.hi\)')
    f={'min':mn,'max':mx}
    x,y,u,v,p,q=z.Ints('xl xh yl yh pl ph')
    X,Y,P=(x,y),(u,v),(p,q)
    pre=z.And(valid(X),valid(Y),valid(P))
    for label,fun,g,body in [('join',lower,upper,join),('meet',a,b,meet)]:
        def combine(A,B,mut=False):
            return (f[fun](A[0],B[0]),(mn if g=='max' else mx)(A[1],B[1]) if mut else f[g](A[1],B[1]))
        def universal(mut):
            r=combine(X,Y,mut)
            if label=='join':
                return z.And(subset(X,r),subset(Y,r),z.Implies(z.And(subset(X,P),subset(Y,P)),subset(r,P)))
            return z.And(subset(r,X),subset(r,Y),z.Implies(z.And(subset(P,X),subset(P,Y)),subset(P,r)))
        register(body,label+'_universal','least upper bound' if label=='join' else 'greatest lower bound on overlapping ranks',
                 'reverse upper extremum',z.And(pre,x<=v,u<=y),universal(False),universal(True))
        def monotone(mut):
            # X contained in P. A reversed extremum would still be monotone,
            # so mutate the access to use the opposite endpoint.
            r=combine(X,Y)
            s=combine((q,p) if mut else P,Y)
            return subset(r,s)
        register(body,label+'_monotone','input inclusion implies output inclusion',
            'read opposite endpoints',z.And(pre,subset(X,P),x<=v,u<=y),monotone(False),monotone(True))
    ceiling=z.Int('mask')
    floor=join.num(r'widen && rhs.lo < old.lo\) { (\d+)u64')
    def widen(A,B,mut=False):
        return (z.If(B[0]<A[0],A[0] if mut else floor,mn(A[0],B[0])),
                z.If(B[1]>A[1],ceiling,mx(A[1],B[1])))
    bounds=z.And(pre,x>=0,u>=0,p>=0,y<=ceiling,v<=ceiling,q<=ceiling)
    def cover(mut):
        out=widen(X,Y,mut)
        return z.And(subset(X,out),subset(Y,out),subset(out,(0,ceiling)))
    register(join,'widen_extensive','backedge widening contains both operands and stays in type',
             'retain old low on downward escape',bounds,cover(False),cover(True))
    def rhs_mono(mut):
        # Widening is monotone only in the incoming argument for fixed old.
        out=widen(X,(q,p) if mut else P)
        return subset(widen(X,Y),out)
    register(join,'widen_incoming_monotone','fixed old interval and larger incoming set cannot narrow result',
             'exchange incoming endpoints',z.And(bounds,subset(Y,P)),rhs_mono(False),rhs_mono(True))
    r=widen(X,Y)
    s=widen(r,P)
    register(join,'widen_two_steps','two strict ascending changes exhaust both finite endpoints',
        'stop at incoming high',z.And(bounds,z.Not(subset(r,X)),z.Not(subset(s,r))),
        z.And(s[0]==0,s[1]==ceiling),z.And(s[0]==0,mx(r[1],q)==ceiling))
    t=ra('Merge').need('!narrowing && visits[b]', 'work.IsBackedge(ascendingBlock, block)')
    threshold=t.num(r'visits\[b\] >= (\d+)')
    narrowing,back=z.Bools('narrowing back')
    exact=(mn(x,u),mx(y,v))
    def phase(c):
        return z.Implies(z.Or(narrowing,z.Not(back),p<4),z.If(z.And(z.Not(narrowing),back,p>=c),r[0],exact[0])==exact[0])
    register(t,'widen_phase','early visits, forward edges and narrowing keep exact hull',
        'widen a visit early',bounds,phase(threshold),phase(threshold-1))
    old,new,d=z.BitVecs('old new d',64)
    for body,token,label in [(join,join.get(r'oldBits (.) num.PossibleBits'), 'union'),
                            (meet,meet.get(r'x.possibleBits (.) y.possibleBits'),'intersection')]:
        def included(m): return d & ~m == 0
        antecedent=(z.Or if label=='union' else z.And)(included(old),included(new))
        register(body,'mask_'+label,'bitset reduction retains admitted values',
                 'toggle overlapping bits',antecedent,included(OP[token](old,new)),included(old^new))

def ranks():
    rb=ra('Rank').need('(bits & mask) ^ sign')
    bb=ra('Bits').need('rank ^ sign','raw | (UInt64.Max ^ mask)')
    pb=ra('PossibleBits').need('range.lo ^ range.hi','((range.lo ^ sign) | varying) & range.possibleBits')
    steps=list(map(int,re.findall(r'varying \|= varying >> (\d+)',pb)))
    init=ra('ArenaNumber.init')
    bias=init.num(r'sign = .*?1u64 << \(width - (\d+)\)')
    for w in [32,64]:
        x,y=z.BitVecs('x y',w)
        sign=1<<(w-bias)
        index=ra('IndexTarget')
        register(rb,f'rank_order_{w}','signed order embeds into unsigned rank order',
            'flip next bit instead',True,z.ULT(x^sign,y^sign)==(x<y),
            z.ULT(x^(sign>>1),y^(sign>>1))==(x<y))
        m=(1<<w)-1
        raw=resize(x^sign,64)
        def decode(toggle):
            return z.If(raw&sign!=0,raw|bv(-1^m,64),raw)^toggle
        register(bb,f'rank_decode_{w}','biased rank decodes to sign-extended value',
            'invert sign after decoding',True,decode(0)==resize(x-bv(sign,w),64,True),
            decode(sign)==resize(x-bv(sign,w),64,True))
        a,b,t,allowed=z.BitVecs('lo hi rank allowed',64)
        def possible(shifts):
            mask=a^b
            for k in shifts: mask=mask|z.LShR(mask,k)
            return ((a^sign)|mask)&allowed
        pre=z.And(z.ULE(a,t),z.ULE(t,b),z.ULE(b,m),(t^sign)&~allowed==0)
        register(pb,f'possible_prefix_{w}','propagating the highest differing bit covers all feasible patterns',
            'skip spreading by one',pre,(t^sign)&~possible(steps)==0,(t^sign)&~possible(steps[1:])==0,
            z.And(a==0,b==2,t==1))
        reject,accept=index.get(r'Bits\(r.lo\) ([>=]+) length.*?Bits\(r.hi\) ([<]+) length')
        length=z.BitVec('length',64)
        def post(c):
            yes=z.And(z.UGE(a,sign),UCMP[c](b^sign,length))
            no=z.Or(z.ULT(b,sign),z.And(z.UGE(a,sign),UCMP[reject](a^sign,length)))
            ok=z.And(z.UGE(t,sign),z.ULT(t^sign,length))
            return z.And(z.Implies(yes,ok),z.Implies(no,z.Not(ok)))
        register(index,f'index_target_{w}','selected success or exception agrees with every signed array index',
                 'permit length as index',pre,post(accept),post('<='))
    sr=ra('ShiftRight').need('if (sign == 0) { bits >> amount }','BCHIRCellFromUInt64(bits) >> amount')
    for signed in (True,False):
        x,y,n=z.BitVecs('x y n',64)
        le=z.ULE if not signed else operator.le
        shift=operator.rshift if signed else z.LShR
        register(sr,'range_rshift_'+('signed' if signed else 'unsigned'),'right-shift endpoint ordering for a constant count',
                 'substitute left shift',z.And(le(x,y),z.ULT(n,64)),le(shift(x,n),shift(y,n)),le(x<<n,y<<n))

def transfers():
    a,b,c,d,x,y=z.Ints('a b c d x y')
    pre=z.And(inside(x,a,b),inside(y,c,d))
    t=ra('Evaluate').need('low.isOverflow || high.isOverflow','return num.Top()')
    l,h=t.get(r'let low = ArenaArithmeticPoint.*?SUB\) { y.(\w+) }.*?let high = ArenaArithmeticPoint.*?SUB\) { y.(\w+) }')
    for op in ('add','sub'):
        f=operator.add if op=='add' else operator.sub
        lower,upper=(c,d) if op=='add' else ({'lo':c,'hi':d}[l],{'lo':c,'hi':d}[h])
        lo,hi=f(a,lower),f(b,upper)
        minval,maxval=z.Ints('minval maxval')
        def post(end):
            safe=z.And(inside(lo,minval,maxval),inside(end,minval,maxval))
            return z.Implies(safe,z.And(inside(f(x,y),lo,end),inside(f(x,y),minval,maxval)))
        register(t,'transfer_'+op,'nonoverflowing endpoint tests certify the entire result interval',
                 'use lower corner for high',pre,post(hi),post(f(b,lower)))
    t=ra('ProductBounds').need('if (a == 0) { x.lo } else { x.hi }','if (b == 0) { y.lo } else { y.hi }',
        'ExprKind.MUL, lhs, rhs','if (product.isOverflow) { return num.Top() }')
    def corners(ps):
        return inside(x*y,reduce(mn,ps),reduce(mx,ps))
    products=[a*c,a*d,b*c,b*d]
    register(t,'transfer_product','four extrema bound mixed-sign interior products before rank encoding',
        'omit mixed high-low corner',pre,corners(products),corners(products[:2]+products[3:]))
    t=ra('DivRemBounds')
    lowEnd,highEnd=t.get(r'ArenaInterval\(x.lo / y.(\w+), x.hi / y.(\w+)\)')
    vals={'hi':d,'lo':c}
    def div(hi): return inside(x/y,a/vals[lowEnd],b/hi)
    register(t,'transfer_udiv','quotient interval handles both numerator and divisor variation',
        'largest denominator for maximum',z.And(pre,a>=0,c>0),div(vals[highEnd]),div(d))
    delta=t.num(r'min\(x.hi, y.hi - (\d+)u64')
    def rem(cap):
        return inside(x%y,z.If(c>b,a,0),z.If(c>b,b,mn(b,cap)))
    register(t,'transfer_urem','small dividend shortcut and strict divisor cap bound unsigned remainder',
        'cap by minimum divisor',z.And(pre,a>=0,c>0),rem(d-delta),rem(c-delta))
    t.need('max(absMinusOne(y.lo), absMinusOne(y.hi))','max(x.lo, num.sign - cap)','min(x.hi, num.sign + cap)')
    absval=lambda k: mx(k,-k)
    cap=mx(absval(c)-1,absval(d)-1)
    # Truncating remainder has dividend sign even for a negative divisor.
    magnitude=absval(x)%absval(y)
    value=z.If(x<0,-magnitude,magnitude)
    def signed_rem(limit):
        return inside(value,z.If(a>=0,0,mx(a,-limit)),z.If(b<=0,0,mn(b,limit)))
    register(t,'transfer_srem','signed remainder retains dividend sign and magnitude cap',
        'use smaller magnitude endpoint',z.And(pre,z.Or(c>0,d<0)),signed_rem(cap),signed_rem(mn(absval(c),absval(d))-1))

def branches():
    a,b,c,d,x,y=z.Ints('a b c d x y')
    pre=z.And(inside(x,a,b),inside(y,c,d))
    cmp=ra('CompareBounds')
    edge=ra('RefineEdge').need('state[b].hi - delta','let floor = state[a].lo + delta',
                            'max(state[b].lo, floor)')
    less,strict=edge.get(r'let less = \(k == ExprKind.LT \|\| k == ExprKind.(\w+)\) == truth let strict = \(k == ExprKind.LT \|\| k == ExprKind.(\w+)\) == truth')
    offset=edge.num(r'if \(strict\) { (\d+)u64')
    same=z.Bool('same')
    for code,token in zip(['LT','LE','GT','GE'],['<','<=','>','>=']):
        arm=cmp.case(code)
        matches=re.findall(r'x\.(hi|lo) ([<>=]+) y\.(hi|lo)',arm)
        def test(triple):
            l,op,r=triple
            return CMP[op]({'hi':b,'lo':a}[l],{'hi':d,'lo':c}[r])
        yes,no=map(test,matches)
        if arm.startswith('(same'): yes=z.Or(same,yes)
        else: no=z.Or(same,no)
        truth=CMP[token](x,y)
        def prediction(t,f):
            return z.And(z.Implies(t,truth),z.Implies(f,z.Not(truth)))
        register(cmp,'compare_'+code.lower(),'definite comparisons hold for every pair including identical SSA values',
            'exchange yes and no',z.And(pre,z.Implies(same,x==y)),prediction(yes,no),prediction(no,yes))
        for take in (True,False):
            ltr=(code in ('LT',less))==take
            is_strict=(code in ('LT',strict))==take
            L,H,R,S,X,Y=(a,b,c,d,x,y) if ltr else (c,d,a,b,y,x)
            def refine(delta):
                h=mn(H,S-delta)
                r=mx(R,L+delta)
                return z.And(inside(X,L,h),inside(Y,r,S),h<=H,r>=R,S>=delta,L+delta<2**64)
            delta=offset if is_strict else 0
            register(edge,'refine_'+code.lower()+('_then' if take else '_else'),
                'feasible edge preserves witnesses, narrows both ranks and avoids offset overflow',
                'tighten by one extra rank',z.And(pre,truth==take,a>=0,c>=0,b<2**64,d<2**64),
                refine(delta),refine(delta+1))

def build():
    lattice()
    ranks()
    transfers()
    branches()
