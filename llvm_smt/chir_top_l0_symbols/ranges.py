"""Rank intervals for Evaluate, its arithmetic callees, merges and edge meets."""
from core import *
from itertools import product

def mn(x,y): return If(x<y,x,y)
def mx(x,y): return If(x>y,x,y)
def inside(x,a,b): return And(a<=x,x<=b)
def mag(x): return If(x<0,-x,x)
def between(v, corners):
    return And(Or([v>=c for c in corners]),Or([v<=c for c in corners]))


def arithmetic():
    l,x,h,a,y,b = Ints('xl x xh yl y yh')
    lower, upper, mode = Ints('minVal maxVal strategy')
    dom = And(inside(x,l,h),inside(y,a,b))
    # Width-independent extrema in mathematical order. Rank is translation
    # by -minVal. Only normally returning executions need a concrete result.
    for op, value, bounds in [
        ('add',x+y,[l+a,h+b]),('sub',x-y,[l-b,h-a]),
        ('mul',x*y,[u*v for u,v in product((l,h),(a,b))]),('neg',-x,[-h,-l])]:
        prove(op+' extrema',dom,between(value,bounds))
    reject('sub unreversed rhs',dom,inside(x-y,l-a,h-b),l,x,h,a,y,b)
    reject('mul diagonal corners',dom,between(x*y,[l*a,h*b]),l,x,h,a,y,b)
    prove('mul zero identity',Or(And(l==0,h==0,dom),And(a==0,b==0,dom)),x*y==0)
    # 0 NA, 1 checked, 2 wrapping, 3 throwing, 4 saturating.
    wrap, satmode = mode==2, mode==4
    point, refine = Bools('point refine')
    mode_dom = And(inside(mode,0,4),lower<=0,upper>=1)
    exact = inside(x,lower,upper)
    fit = And(l>=lower,h<=upper)
    keep = And(Or(point,refine),Or(fit,And(point,Or(wrap,satmode))))
    # Point helper contract: normalized bits vs signed Euclidean residue.
    for w,signed in product((8,16,32,64),(False,True)):
        n = 1<<w
        low = -n//2 if signed else 0
        high = low+n-1
        tag = ('i' if signed else 'u')+str(w)
        raw = x % n
        decoded = If(raw>high,raw-n,raw)
        saturated = If(x<low,low,If(x>high,high,x))
        result = If(satmode,saturated,decoded)
        truth = If(wrap,(x-low)%n+low,If(satmode,mn(high,mx(low,x)),x))
        base = And(mode_dom,lower==low,upper==high,inside(x,l,h),
                   point==(l==h),Or(exact,wrap,satmode))
        prove(tag+' point or endpoint',base,And(inside(truth,low,high),
              Implies(keep,If(point,result==truth,inside(truth,l,h)))))
        for op,v,flag in [
             ('add',x+y,Or(And(y>0,x>high-y),And(y<0,x<low-y))),
             ('sub',x-y,Or(And(y<0,x>high+y),And(y>0,x<low+y)))]:
            wrapped = (v-low)%n+low
            prove(tag+' '+op+' flag and saturation',And(inside(x,low,high),inside(y,low,high)),
                  And(flag==Not(inside(v,low,high)),Implies(flag,
                      If(wrapped>x,low,high)==mn(high,mx(low,v)))))
        # MIN / -1 is exceptional only for division. MOD can represent 0.
        if signed:
            prove(tag+' MIN div',And(x==low,y==-1),
                  And((-x-low)%n+low==low,-x>high,x%y==0))
    reject('wrap endpoints across sign',And(l==126,h==128,inside(x,l,h)),
           inside((x+128)%256-128,l,h),x)
    reject('throw overflow treated as normal',And(mode==3,x==128,lower==-128,upper==127),
           Or(exact,wrap,satmode),mode,x)
    # Increasing casts have no discontinuity iff the whole interval fits.
    for sw,ss,tw,ts in product((8,16,32,64),(0,1),(8,16,32,64),(0,1)):
        sl,tl = -(ss<<(sw-1)), -(ts<<(tw-1))
        sh,th = sl+(1<<sw)-1, tl+(1<<tw)-1
        prove(f'cast {ss}.{sw}->{ts}.{tw}',And(inside(x,l,h),sl<=l,h<=sh,tl<=l,h<=th),
              And(inside(x-tl,l-tl,h-tl),inside(x-tl,0,(1<<tw)-1)))
    reject('cast low bound only',And(l==0,h==256,inside(x,l,h)),inside(x%256,l%256,h%256),x)
    prove('zero divisor exclusion',And(dom,Or(a>0,b<0)),y!=0)
    prove('MIN -1 exclusion',And(dom,l>=lower,Or(l!=lower,a> -1,b< -1)),Or(x!=lower,y!= -1))
    # Truncation toward zero: a magnitude quotient q has q*d <= n < (q+1)*d.
    # Prove monotonicity once. Then lift it to all four signed corners.
    p,q,r,t = Ints('p q rem den')
    prove('quotient monotone',And(0<=x,x<=h,y>=b,b>0,p>=0,q>=0,p*y<=x,h<(q+1)*b),p<=q)
    prove('remainder contract',And(y!=0,q>=0,q*mag(y)<=mag(x),mag(x)<(q+1)*mag(y),
          r==If(x<0,-1,1)*(mag(x)-q*mag(y))),
          And(mag(r)<mag(y),mag(r)<=mag(x),r*x>=0,Implies(y==1,r==0)))
    rem = And(dom,y!=0,mag(r)<mag(y),mag(r)<=mag(x),r*x>=0)
    prove('unsigned mod bounds',And(rem,l>=0,a>0,x==q*y+r,q>=0),
          If(a>h,inside(r,l,h),inside(r,0,mn(h,b-1))))
    cap = mx(mag(a)-1,mag(b)-1)
    prove('signed mod bounds',And(rem,Or(a>0,b<0)),
          inside(r,If(l>=0,0,mx(l,-cap)),If(h<=0,0,mn(h,cap))))
    reject('unsigned rem drops max',And(rem,l>=0,a>0,x==q*y+r,q>=0),r<b-1,x,y,r)
    # For real ratios, ordering is unchanged by multiplying by y*v>0.
    # Truncation is monotone on the whole real line (including through 0).
    prove('div corners cross products',And(dom,Or(a>0,b<0)),
          between(IntVal(0),[x*v-u*y for u,v in product((l,h),(a,b))]))
    u,v = Reals('ratio1 ratio2')
    def trunc(z,k): return If(z>=0,And(k<=z,z<k+1),And(k-1<z,z<=k))
    prove('truncate monotone',And(u<=v,trunc(u,p),trunc(v,q)),p<=q)
    reject('floor instead of trunc',And(x==-1,y==2,trunc(ToReal(x)/ToReal(y),q)),q==x/y,x,y,q)
    # Algebraic step of Binpow. Track exponents of accumulator and base.
    e,k,total = Ints('exp baseExponent originalExponent')
    prove('binpow loop',And(e>1,k>0,total==p+k*e,p>=0),
          And(total==p+(e%2)*k+(2*k)*(e/2),e/2<e,e/2>=1))
    prove('binpow exit',And(e==1,total==p+k*e),total==p+k)
    prove('pow identities',And(e>=0,Or(e==0,x==1,And(x==0,e>0))),
          If(Or(e==0,x==1),1,0)==If(e==0,1,x))


def compare():
    l,x,h,a,y,b = Ints('l x h a y b')
    same,truth = Bools('same truth')
    dom = And(inside(x,l,h),inside(y,a,b),Implies(same,x==y))
    eq = Or(same,And(l==h,a==b,l==a))
    disjoint = Or(h<a,b<l)
    for kind,cond,yes,no,mask in [
        ('LT',x<y,h<a,Or(same,l>=b),1),('LE',x<=y,Or(same,h<=a),l>b,3),
        ('GT',x>y,l>b,Or(same,h<=a),4),('GE',x>=y,Or(same,l>=b),h<a,6),
        ('EQ',x==y,eq,disjoint,2),('NE',x!=y,disjoint,eq,5)]:
        prove(kind+' bounds',dom,And(Implies(yes,cond),Implies(no,Not(cond))))
        order = BitVec('order',3)
        actual = If(x<y,BitVecVal(1,3),If(x==y,BitVecVal(2,3),BitVecVal(4,3)))
        prove(kind+' symbolic',order&actual!=0,
              And(Implies(order&mask==0,Not(cond)),Implies(order&mask==order,cond)))
        edge = And(dom,cond==truth)
        if kind in ('EQ','NE'):
            prove(kind+' meet',And(edge,truth==(kind=='EQ')),
                  And(inside(x,mx(l,a),mn(h,b)),x==y))
        else:
            less = truth==(kind in ('LT','LE'))
            d = If(truth==(kind in ('LT','GT')),1,0)
            prove(kind+' both edge refinements',edge,If(less,
                  And(x<=mn(h,b-d),y>=mx(a,l+d)),And(y<=mn(b,h-d),x>=mx(l,a+d))))
    reject('strict LE edge',And(dom,x<=y),x<=b-1,x,y,b)
    offset, off2, gap = Ints('offset off2 gap')
    prove('throwing affine gap',And(y-x>=gap,gap>0,gap+off2-offset>=0),
          And(x+offset<=y+off2,Implies(gap+off2-offset>=1,x+offset<y+off2)))
    prove('step less',And(x<gap,gap<y),x+1<y)
    prove('narrow snapshot and step',And(dom,x==y,x+offset<=b,offset>0),
          And(inside(x,mx(l,a),mn(h,b)),x<=b-offset))
    vals = And(dom,l>=0,h<=1,a>=0,b<=1)
    prove('Boolean NOT AND OR',vals,And(inside(1-x,1-h,1-l),
          inside(mn(x,y),mn(l,a),mn(h,b)),inside(mx(x,y),mx(l,a),mx(h,b))))
    visits = Int('visits')
    back,narrow = Bools('back narrow')
    widen = And(Not(narrow),visits>=4,back)
    lo,hi = If(And(widen,a<l),0,mn(l,a)),If(And(widen,b>h),255,mx(h,b))
    prove('phi and backedge widening',And(dom,l>=0,h<=255,a>=0,b<=255),
          And(inside(x,lo,hi),inside(y,lo,hi),Implies(narrow,And(lo==mn(l,a),hi==mx(h,b)))))
    reject('phi intersection',dom,inside(y,mx(l,a),mn(h,b)),l,h,y)


def masks(w,signed):
    tag = ('i' if signed else 'u')+str(w)+' '
    sign = (1<<(w-1)) if signed else 0
    l,h,a,b,x,y,m,n,k = BitVecs('l h a b x y m n shift',w)
    X,Y = x^sign,y^sign
    def interval(z,lo,hi): return And(ULE(lo,z),ULE(z,hi))
    def possible(lo,hi,mask):
        v = lo^hi
        for r in (1,2,4,8,16,32):
            v |= LShR(v,r)
        return ((lo^sign)|v)&mask
    def admits(z,bits): return (z&~bits)==0
    def frombits(z,bits):
        return And(admits(z,bits),Implies(bits&sign==0,interval(z^sign,sign,bits^sign)))
    px,py = possible(l,h,m), possible(a,b,n)
    dx = And(interval(x,l,h),admits(X,m))
    prove(tag+'prefix',dx,admits(X,px))
    prove(tag+'rank order',True,ULT(x,y)==(X<Y if signed else ULT(X,Y)))
    prove(tag+'not',dx,interval((~X)^sign,~h,~l))
    # Apply prefix lemma compositionally to independent masks.
    base = And(admits(X,m),admits(Y,n))
    prove(tag+'and',base,frombits(X&Y,m&n))
    prove(tag+'xor',base,frombits(X^Y,m|n))
    prove(tag+'or',base,And(frombits(X|Y,m|n),Implies(And(UGE(x,sign),UGE(y,sign)),
          And(UGE((X|Y)^sign,x),UGE((X|Y)^sign,y)))))
    prove(tag+'lshift',And(ULT(k,w),admits(X,m)),frombits(X<<k,m<<k))
    def sr(z): return ((z^sign)>>k if signed else LShR(z,k))^sign
    prove(tag+'rshift',And(ULT(k,w),ULE(l,x)),ULE(sr(l),sr(x)))
    prove(tag+'join masks',Or(admits(X,m),admits(X,n)),admits(X,m|n))
    prove(tag+'equal masks',And(base,X==Y),admits(X,m&n))
    prove(tag+'normalize',dx,admits(X,If(Or(l==h,m==-1,possible(l,h,-1)&m==possible(l,h,-1)),-1,m)))
    if w==8 and signed:
        reject('logical signed shift',And(ULT(k,w),X<0),sr(x)==(LShR(X,k)^sign),X,k)
        reject('xor intersection',base,admits(X^Y,m&n),X,Y,m,n)
        reject('and monotone endpoints',And(interval(x,l,h),l!=h),
               interval((X&Y)^sign,((l^sign)&Y)^sign,((h^sign)&Y)^sign),l,x,h,y)


def scalars():
    # Evaluate's early arms: length facts, shifts, EXP identities and float conversions.
    fact, size, value, top = Ints('fact length scalar topMax')
    flagged = Bool('lengthFlag')
    held = And(size >= 0, size <= top, value >= 0, value <= top, fact == If(flagged, size, value))
    prove('SizeField reads only length facts', And(held, flagged), fact == size)
    prove('constant with length flag widens', held, And(If(flagged, 0, fact) <= value, value <= If(flagged, top, fact)))
    reject('length fact returned as scalar', held, fact == value, fact, size, value, flagged)
    reject('SizeField without length flag', held, fact == size, fact, size, value, flagged)

    w, amount = Ints('width amount')
    prove('shift amount below width', And(w >= 8, w <= 64, amount >= 0, Not(amount >= w)), amount < 64)
    reject('shift by width allowed', And(w >= 8, w <= 64, amount >= 0, Not(amount > w)), amount < 64, w, amount)

    # Float to integer: the guard is on the real value before truncation.
    v, k = Real('floatValue'), Int('truncated')
    trunc = If(v >= 0, And(k <= v, v < k + 1), And(k - 1 < v, v <= k))
    for bits in (8, 16, 32, 64):
        for signed in (False, True):
            low, end = (-2**(bits-1), 2**(bits-1)) if signed else (0, 2**bits)
            prove(f'float to int {bits} {signed}', And(trunc, v >= low, v < end), And(k >= low, k <= end-1))
    reject('inclusive float upper bound', And(trunc, v >= -128, v <= 128), k <= 127, v, k)

    # Integer to float: integers below 2^p are exact in a p-bit significand. The
    # code uses p=53. Z3 checks the same rule on the p=11 format, and the
    # p=53 witness shows why the guard is needed.
    b = BitVec('intValue', 16)
    f = fpSignedToFP(RNE(), b, Float16())
    prove('int to float exact below 2^p, p=11', And(b > -2**11, b < 2**11), fpToSBV(RTZ(), f, BitVecSort(16)) == b)
    b = BitVec('intValue64', 64)
    f = fpSignedToFP(RNE(), b, Float64())
    reject('narrowing without 2^53 guard', b == 2**53 + 1, fpToSBV(RTZ(), f, BitVecSort(64)) == b, b)

    # The same-operand shortcut excludes floats because NaN is unordered.
    x = FP('x', Float64())
    prove('same operand EQUAL without NaN', Not(fpIsNaN(x)), And(fpEQ(x, x), fpLEQ(x, x), Not(fpLT(x, x))))
    reject('same operand EQUAL for floats', True, fpEQ(x, x), x)
    y = FP('y', Float64())
    prove('ordered float compare', And(Not(fpIsNaN(x)), Not(fpIsNaN(y))), fpLT(x, y) == Not(fpGEQ(x, y)))


def run():
    arithmetic()
    compare()
    for w in (8, 16, 32, 64):
        for signed in (True, False):
            masks(w, signed)
    scalars()
