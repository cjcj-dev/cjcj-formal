"""Integer kernels, IEEE special paths and arbitrary precision primitives."""
from core import *
M='math/math_funcs'
B='math/numeric/big_int'
D='math/numeric/decimal'

def byte_lookup(index, values):
    if len(values)==1: return BitVecVal(values[0],8)
    half=len(values)//2
    return If(index & half == 0,byte_lookup(index,values[:half]),byte_lookup(index,values[half:]))

def bitlen(x):
    result=BitVecVal(0,8)
    for i in range(x.size()):
        result=If(Extract(i,i,x)==1,i+1,result)
    return result

def pop(x):
    return Sum([ZeroExt(7,Extract(i,i,x)) for i in range(x.size())])

def bits(w):
    x,d=BitVec('x',w),BitVec('d',8)
    t='UInt'+str(w)
    b=Body(M,'rotate','num: '+t+',')
    width,masksub=nums(b.need('if (rotateMid == 0) { return num }','return num << rotateMid | num >> (numberWidth - rotateMid)'),
                       r'numberWidth: Int\d+ = (\d+) .*?& \(numberWidth - (\d+)\)')
    dist=SignExt(w-8,d)
    def rotate_bad(mut):
        n=dist & (width-masksub-int(mut))
        r=If(n==0,x,(x<<n)|LShR(x,width-n))
        return RotateRight(r,dist)!=x
    b.pair('math_rotate_'+t,'inverse rotation for every signed distance','clear low count bit',rotate_bad)
    b=Body(M,'leadingZeros','x: '+t+')')
    width,=nums(b.need('uint8len[Int64('),r'return (\d+) -')
    stages=re.findall(r'if \(xx > UInt\d+\(UInt(\d+).Max\)\) \{ ([^}]+)',b.code)
    def clz_bad(mut):
        a=x
        n=BitVecVal(0,8)
        for cutoff,step in stages:
            s,=nums(step,r'xx >> UInt\d+\((\d+)\)')
            inc,=nums(step,r'n = n \+ (\d+)')
            above=UGT(a,(1<<int(cutoff))-1)
            a=If(above,LShR(a,s),a)
            n=If(above,n+inc,n)
        # Compositional proof: byte case verifies the full extracted table.
        size=byte_lookup(a,table(M,'uint8len')) if w==8 else bitlen(Extract(7,0,a))
        return Or(UGT(a,255),width-int(mut)-n-size!=w-bitlen(x))
    b.pair('math_clz_'+t,'byte index fits and CLZ plus bit length equals width','decrement return width',clz_bad)
    b=Body(M,'countOnes','x: '+t+')')
    if w==8:
        b.need('return poptab[Int64(x)]')
        b.pair('math_pop_'+t,'all poptab entries equal bit sum','drop index bit 7',
               lambda m:byte_lookup(x & (127 if m else 255),table(M,'poptab'))!=pop(x))
    else:
        split,mask=nums(b.code,r"x >> ([0-9]+).*? [+] .*x & (0x[0-9A-F]+)")
        def pop_bad(mut):
            hi=LShR(x,split)
            lo=x & (mask>>int(mut))
            return pop(hi)+pop(lo)!=pop(x)
        b.pair('math_pop_'+t,'recursive high and low counts conserve Hamming weight','omit top low-half bit',pop_bad)
    for checked in (True,False):
        name='checkedAbs' if checked else 'abs'
        b=Body(M if checked else M+'_cjnative',name,f'x: Int{w})')
        bound,=nums(b.need('None' if checked else 'throw OverflowException'),r'x == Int(\d+).Min')
        result=If(x<0,-x,x)
        b.pair(f'math_{name}_Int{w}','failure iff magnitude cannot fit signed width','reject successor of minimum',
               lambda m:(x==-(1<<(bound-1))+int(m))!=(result<0))
    b=Body(M,'gcd','x: '+t+',')
    b.need('left = left ^ right right = left ^ right left = left ^ right',
           'left & 1) == 1','right & 1) == 1','left -= right','commonPower++','left << commonPower')
    k,=nums(b.code,r'right = \(left - right\) >> (\d+)')
    y=BitVec('y',w)
    high,low=Ints('high low')
    def gcd_bad(mut):
        a=If(ULT(x,y),x^y,x)
        v=If(ULT(x,y),a^y,y)
        u=If(ULT(x,y),a^v,a)
        # Prove swap separately from the arithmetic transition. Unsigned
        # differences after the swap cannot wrap, so use integers here.
        r=(high-low)/(1<<(k+int(mut)))
        l=high-r
        return Or(u!=If(ULT(x,y),y,x),v!=If(ULT(x,y),x,y),
                  l+r!=high,l-r!=low,l>=high,r>=high,r==0,l<r)
    b.pair('math_gcd_odd_'+t,'Stein odd step invertible with strict descent','halve the difference twice',
           gcd_bad,between(high,1,(1<<w)-1),low>0,high>low,high%2==1,low%2==1)
    for signed in (False,True):
        typ=('' if signed else 'U')+'Int'+str(w)
        b=Body(M,'lcm','x: '+typ+',')
        b.need('x == 0 || y == 0','x / gcd(x, y)','yAbs > ' if signed else 'y > c',
               'xDivGcdAbs * yAbs' if signed else 'gcd(x, y) * y')
        if signed: b.need(f'xDivGcd == {typ}.Min || y == {typ}.Min')
        width,=nums(b.code,r'Int(\d+).Max /')
        maximum=(1<<(width-int(signed)))-1
        a,v=Ints('reduced_magnitude factor')
        limit=(1<<(w-int(signed)))-1
        def lcm_bad(mut):
            reject=Or(a>maximum,v>maximum,v>=maximum/a if mut else v>maximum/a)
            return reject!=(a*v>limit)
        b.pair('math_lcm_'+typ,'quotient guard iff reduced product overflows','reject equality at quotient',
               lcm_bad,between(a,1,limit+int(signed)),between(v,1,limit+int(signed)))

def math_models():
    for w in (8,16,32,64): bits(w)
    for w,fmt,e in ((16,Float16(),5),(32,Float32(),8),(64,Float64(),11)):
        x,lo,hi=FPs('value lo hi',fmt)
        b=Body(M,'isEqual',f'a: Float{w},')
        b.need('a.isInf() || b.isInf() || a.isNaN() || b.isNaN()', 'return a == b')
        raw=BitVec('raw',w)
        f=fpBVToFP(raw,fmt)
        exp=Extract(w-2,w-1-e,raw)
        b.pair(f'math_ieee_special_{w}','special path exactly all-ones exponent','omit NaN dispatch',
               lambda m:Or(fpIsInf(f),False if m else fpIsNaN(f))!=(exp==(1<<e)-1))
        b=Body(M,'clamp',f'v: Float{w},')
        b.need('!isEqual(min, min) || !isEqual(max, max) || min > max',
               'if (v < min) { return min } if (v > max) { return max } return v')
        def clamp_bad(mut):
            reject=Or(Not(fpEQ(lo,lo)),Not(fpEQ(hi,hi)),fpGT(lo,hi))
            result=If(fpLT(x,lo),lo,If(fpGT(x,hi),x if mut else hi,x))
            return Or(reject==fpLEQ(lo,hi),And(Not(reject),Or(fpLT(result,lo),fpGT(result,hi),
                      fpIsNaN(x)!=fpIsNaN(result),And(fpLEQ(lo,x),fpLEQ(x,hi),result!=x))))
        b.pair(f'math_clamp_{w}','ordered bounds, containment, identity and NaN propagation','skip upper clamp',clamp_bad)
    b=Body(M,'fmod','x: Float16,')
    mx,my,nx,ny,inf=nums(b.code,r'ax = .*?& (0x\w+?)u16 .*?ay = .*?& (0x\w+?)u16 if \(ax > (0x\w+) \|\| ay > (0x\w+)\).*?if \(ax == (0x\w+) \|\| ay == 0')
    a,c=BitVecs('a c',16)
    fa,fc=[fpBVToFP(v,Float16()) for v in (a,c)]
    def fmod_bad(mut):
        ax,ay=a&mx,c&my
        nan=Or(UGT(ax,nx-int(mut)),UGT(ay,ny))
        return Or(nan!=Or(fpIsNaN(fa),fpIsNaN(fc)),And(Not(nan),Or(ax==inf,ay==0)!=Or(fpIsInf(fa),fpIsZero(fc))))
    b.pair('math_fmod_half','NaN priority, infinities and signed zero','misclassify infinity as NaN',fmod_bad)

def numeric():
    b=Body(B,'addUInt64')
    b.need('resultInt = thisInt + thatInt','if (resultInt < thisInt) { 1 } else { 0 }','return (resultInt, carry)')
    x,y=BitVecs('x y',64)
    b.pair('bigint_add64','carry and low word reconstruct exact 65-bit sum','carry on equality',
           lambda m:Concat(If((ULE if m else ULT)(x+y,x),BitVecVal(1,1),BitVecVal(0,1)),x+y)!=ZeroExt(1,x)+ZeroExt(1,y))
    b=Body(B,'deltaSizeAndU32Shift')
    k,mask=nums(b.code,r'index >> (\d+), index & (0x\w+)')
    b.pair('bigint_shift_index','limb and bit offsets reconstruct index','discard high offset bit',
           lambda m:Or((x>>k)*32+(x&(mask>>int(m)))!=x,UGT(x&mask,31)),x>=0)
    base=1<<32
    a,d,carry=Ints('limb other carry')
    dom=(between(a,0,base-1),between(d,0,base-1))
    b=Body(B,'addInSitu')
    k,=nums(b.need('UInt64(summand.getUnchecked(i)) + UInt64(addend.getUnchecked(i)) + c',
                  'summand.setUnchecked(i, UInt32(sum))'),r'c = sum >> (\d+)')
    total=a+d+carry
    b.pair('bigint_add_limb','carry remains binary and limb decomposition is exact','shift carry one bit too far',
           lambda m:Or(total/(1<<(k+int(m)))>1,total%base+base*(total/(1<<(k+int(m))))!=total),*dom,between(carry,0,1))
    b=Body(B,'subInSitu')
    k,=nums(b.need('UInt64(subtrahend.getUnchecked(i)) + borrow','diff = mVal - sVal','UInt32(diff)'),r'borrow = diff >> (\d+)')
    diff=(a-d-carry)%(1<<64)
    b.pair('bigint_sub_limb','borrow reconstructs signed limb difference','take two high bits for borrow',
           lambda m:diff%base-base*(diff/(1<<(k-int(m))))!=a-d-carry,*dom,between(carry,0,1))
    b=Body(B,3563)
    k,=nums(b.need('UInt64(multiplicand.getUnchecked(i)) * multiplicator + carry','UInt32(product)'),r'carry = product >> (\d+)')
    product=a*d+carry
    b.pair('bigint_multiply_limb','multiply-accumulate fits UInt64 and propagates bounded carry','narrow shift by one',
           lambda m:Or(product>=1<<64,product/(1<<(k-int(m)))>=base),*dom,between(carry,0,base-1))
    b=Body(B,'divByUInt32InSitu')
    k,=nums(b.need('q = dividendN / divisor','UInt32(q)','rem = dividendN - q * divisor'),r'rem << (\d+)')
    def div_bad(mut):
        num=a+carry*(1<<(k+int(mut)))
        q=num/d
        return Or(num>=1<<64,q>=base,num-q*d<0,num-q*d>=d)
    b.pair('bigint_div_limb','remainder invariant guarantees a 32-bit quotient','over-shift remainder',
           div_bad,*dom,carry>=0,carry<d)
    b=Body(D,'checkAndRtnScale')
    w,=nums(b.need('Int64(scale) - adjustScale','!= newScale'),r'Int64\(Int(\d+)\(newScale\)\)')
    s,t=BitVec('scale',32),BitVec('adjust',64)
    result=SignExt(32,s)-t
    wide=SignExt(33,s)-SignExt(1,t)
    b.pair('decimal_scale_fit','narrow and widen test detects mathematical scale overflow','narrow to 31 bits',
           lambda m:(SignExt(64-w+int(m),Extract(w-1-int(m),0,result))!=result)!=
                    Or(wide<-(1<<31),wide>=(1<<31)))
    b=Body(D,689)
    b.need('checkScaleOverFlow(Int64(this._scale) + Int64(d.scale))','this._value * d.value','Decimal(resValue, resScale, resPrecision)')
    p,q=Ints('p q')
    b.pair('decimal_mul_scale','product scale representable iff both headroom inequalities hold','subtract second scale',
           lambda m:between(p-q if m else p+q,-2**31,2**31-1)!=between(q,-2**31-p,2**31-1-p),
           between(p,-2**31,2**31-1),between(q,-2**31,2**31-1))
    b=Body(D,'Decimal.add')
    b.need('diffScale = Int64(this._scale) - Int64(d.scale)','if (diffScale > 0)',
           'this._value + ailgnBigValue(d.value, diffScale)','d.value + ailgnBigValue(this._value, -diffScale) valScale = d.scale')
    Body(D,'ailgnBigValue').need('return val * tenPowerN(diffScale)')
    f=Int('ten_to_abs_gap')
    b.pair('decimal_add_alignment','sum in finer units recovers coarser coefficient exactly','scale wrong summand',
           lambda m:If(p>q,(a*f+d if m else a+d*f)-a!=d*f,(d+a*f)-d!=a*f),f>=1,between(p-q,-2**31,2**31-1))
    b=Body(D,'Decimal.reScale')
    b.need('Int64(newScale) - Int64(oldScale)','ailgnBigValue(this.value, Int64(raise))','Int64(oldScale) - Int64(newScale)',
           'divideAndRound(this.value, tenPowerN(Int64(drop)), newScale, roundingMode, newScale, false)')
    # An exact integer comparison certifies the logarithmic bound for every
    # positive drop. Raising 2^(bits+1) to 693 preserves strict order.
    coeff,radix,offset=nums(b.code,r'bitLen\) \* (\d+) < Int64\(drop\) \* (\d+) - (\d+)')
    if 2**radix>=10**coeff: raise ValueError('invalid logarithm upper bound')
    b.pair('decimal_rescale_shortcut','small-value shortcut implies strictly below half','omit bit-length margin',
           lambda m:And(p*coeff<q*radix-(0 if m else offset),(p+1)*coeff>=q*radix),p>=1,q>0)
    b=Body(D,'needCarry')
    Body(D,'Decimal.needIncrement').need('divisor.compareDouble(re)','needCarry(rdm, qsign, cmpDouble, qu.isOdd())')
    Body(B,'BigInt.compareDouble').need('that << 1','-compareMagnitude(double)')
    sign,r=Ints('sign remainder')
    half=If(2*r<d,-1,If(2*r>d,1,0))
    for mode in ('Up','Down','Ceiling','Floor','HalfUp','HalfEven'):
        clause=match(b.code,rf'case {mode} => (.*?)(?: case | \}})').group(1)
        def round_bad(mut):
            inc={'true':True,'false':False}.get(clause)
            if inc is None: inc=expr(clause,sign=sign,halfFlag=half,isOdd=q%2==1)
            rounded=sign*(q+If(Not(inc) if mut else inc,1,0))
            # Compare distances using the discarded magnitude only.
            changed=rounded!=sign*q
            error=If(changed,d-r,r)
            return {'Up':Not(changed),'Down':changed,'Ceiling':rounded<sign*q+If(sign>0,1,0),
                    'Floor':rounded>sign*q-If(sign<0,1,0),
                    'HalfUp':Or(error*2>d,And(error*2==d,Not(changed))),
                    'HalfEven':Or(error*2>d,And(error*2==d,rounded%2!=0))}[mode]
        b.pair('decimal_round_'+mode,'nonzero remainder satisfies '+mode+' rounding rule','invert increment decision',
               round_bad,Or(sign==1,sign==-1),q>=0,r>0,r<d)
