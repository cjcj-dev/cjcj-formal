from vc import *

def limbs():
    x,y,c=BitVecs('x y carry',64)
    a,b=BitVecs('a b',32)
    z64=lambda x:ZeroExt(32,x)
    p=group('math/numeric/big_int',dict(thisInt=x,thatInt=y,index=x,v=a,int=x,vInt=x),True)
    def plus(e):
        low=e(3136)
        return Concat(cut(z.Int2BV(e.branch(3137,resultInt=low),1),1),low)==ZeroExt(1,x)+ZeroExt(1,y)
    p('bigint_u64_carry',(3137,'<','<='),True,plus)
    def adc(e):
        s=e(3151,c=c,**{'summand.getUnchecked(i)':a,'addend.getUnchecked(i)':b})
        low=e(3152,r'i, (.*)\)',sum=s)
        high=e(3153,sum=s)
        return And(ULE(high,1),Concat(high,low)==ZeroExt(64,a)+ZeroExt(64,b)+ZeroExt(32,c))
    p('bigint_limb_adc',(3153,'32','31'),ULE(c,1),adc)
    def sbb(e):
        m=e(3259,**{'minuend.getUnchecked(i + offset)':a})
        s=e(3260,borrow=c,**{'subtrahend.getUnchecked(i)':b})
        diff=e(3261,mVal=m,sVal=s)
        low=e(3262,r'offset, (.*)\)',diff=diff)
        high=e(3263,diff=diff)
        return And(high==If(ULT(z64(a),z64(b)+c),BitVecVal(1,64),BitVecVal(0,64)),
                   z64(low)+z64(b)+c==z64(a)+(high<<32))
    p('bigint_unsigned_borrow',(3263,'63','31'),ULE(c,1),sbb)
    def chain(e):
        d=e(3289,subtrahend=b,**{'minuend[index]':a})
        fill=BitVecVal(e(3285),32)
        return Concat(cut(c,32)-1,fill,d)==Concat(cut(c,32),BitVecVal(0,32),a)-ZeroExt(64,b)
    p('bigint_zero_limb_borrow_chain',(3285,'FFFF_FFFF','FFFF_FFFE'),And(ULT(a,b),cut(c,32)!=0),chain)
    p('bigint_half_cross_word',(3426,'31','30'),True,
      lambda e:Concat(e(3425,r'i, (.*)\)',carry=0),e(3430,carry=e(3426)))==LShR(Concat(a,x),1))
    p('bigint_split_low_limbs',(3764,'>> 32','>> 31'),True,
      lambda e:Concat(e(3764,r'1, (.*)\)'),e(3761,r'0, (.*)\)'))==x)
    p('bigint_join_low_limbs',(3786,'32','33'),True,
      lambda e:e(3786,lo=e(3784,**{'limbs.getUnchecked(0)':a}),hi=z64(b))==Concat(b,a))
    p('bigint_bit_address',(2552,'0x1F','0xF'),ub(x,64,MAX),
      lambda e:And(e(2552)[0]*32+64+e(2552)[1]==x,ULT(e(2552)[1],32)))
    p('bigint_shift_decomposition',(2556,'>> 5','>> 4'),ULE(x,MAX),
      lambda e:And(e(2556)[0]*32+e(2556)[1]==x,ULT(e(2556)[1],32)))
    p('bigint_negative_wrapping',(1501,'- 1','+ 1'),True,
      lambda e:e(1502,u=e(1501,**{'this.int':x}))==Extract(7,0,-x))
    def mul(e):
        prod=e(3569,multiplicator=z64(b),carry=c,**{'multiplicand.getUnchecked(i)':a})
        return And(ULE(e(3571,product=prod),0xffffffff),
                   Concat(e(3571,product=prod),e(3570,r'i, (.*)\)',product=prod))==ZeroExt(32,prod))
    p('bigint_product_limb_split',(3571,'32','33'),ULE(c,0xffffffff),mul)
    p('bigint_dividend_assembly',(3442,'<< 32','<< 31'),ULT(c,z64(b)),
      lambda e:And(e(3442,rem=c,**{'dividend.getUnchecked(i)':a})==Concat(cut(c,32),a),
                   ULT(e(3442,rem=c,**{'dividend.getUnchecked(i)':a}),z64(b)<<32)))
    p('bigint_final_carry_extent',(4017,'+ 1','+ 2'),And(ULE(c,1),ULT(x,MAX)),
      lambda e:If(e(4015,carry=c),e(4017,aLen=x),e(4020,aLen=x))==x+c)
    # Signed Int64 path taken by the limb accumulator. Inputs fit 32 bits.
    a,b,c=Ints('minuend subtrahend borrow')
    base=1<<32
    def signed(e):
        d=e(4032,borrow=c,**{'acc.getUnchecked(accOff + i)':a,'sub.getUnchecked(subOff + i)':b})
        under=e(4033,diff=d)
        low=If(under,e(4034,r'\+ i, (.*)\)',diff=d),e(4037,r'\+ i, (.*)\)',diff=d))
        return And(between(low,0,base-1),low-base*If(under,e(4035),e(4038))==a-b-c)
    p('bigint_signed_borrow',(4033,'<','<='),And(between(a,0,base-1),between(b,0,base-1),between(c,0,1)),signed)

def decimals():
    q,r,d,s,a,b=Ints('magnitude residue divisor sign scale target')
    even=q%2==0
    pre=And(q>=0,d>0,between(r,1,d-1),Or(s==1,s==-1))
    env={'halfFlag':If(2*r>d,1,If(2*r==d,0,-1)),'isOdd':Not(even),'sign':s,
         'this._scale':a,'d.scale':b,'newScale':b,'oldScale':a,'this.scale':a,'n':b}
    p=group('math/numeric/decimal',env)
    for mode,i,old,new in [('ceiling',2185,'sign >','sign <'),('floor',2186,'<','>'),('half_up',2187,'>=','>'),('half_even',2188,'isOdd','!isOdd')]:
        def rounding(e):
            inc=e(i)
            err=If(inc,d-r,-r)
            if mode=='ceiling': return between(If(s>0,err,-err),0,d-1)
            if mode=='floor': return between(If(s>0,err,-err),1-d,0)
            tie=inc if mode=='half_up' else (q+If(inc,1,0))%2==0
            return And(between(2*err,-d,d),Implies(2*r==d,tie))
        p('decimal_'+mode+'_error',(i,old,new),pre,rounding)
    valid=And(between(a,-2**31,2**31-1),between(b,-2**31,2**31-1))
    p('decimal_product_scale',(690,' + ',' - '),valid,
      lambda e:And(e(690,checkScaleOverFlow=lambda x:x)-a==b,between(e(690,checkScaleOverFlow=lambda x:x),MIN,MAX)))
    def align(e):
        delta=e(620)
        return And(If(e(623,diffScale=delta),e(613),e(628))==If(a>b,a,b),
                   If(e(623,diffScale=delta),delta,-delta)==z.Abs(a-b))
    p('decimal_alignment_distance',(620,' - ',' + '),valid,align)
    p('decimal_raise_drop_duality',(1311,' - ',' + '),And(valid,a!=b),
      lambda e:If(e(1306),e(1307,checkScaleOverFlow=lambda x:x),e(1311,checkScaleOverFlow=lambda x:x))==z.Abs(a-b))
    p('decimal_round_adjusted_exponent',(885,' - ',' + '),And(valid,q>r,r>0,q<10**9),
      lambda e:q-a==r-e(885,reScale=a,roundPrecision=e(881,precision=r,**{'this.precision':q}),checkScaleOverFlow=lambda x:x))
    p('decimal_precision_stop',(876,'>=','>'),And(q>=0,r>0),
      lambda e:Not(e(876,precision=q,**{'this.precision':r}))==And(q>0,e(881,precision=q,**{'this.precision':r})>0))
    p('decimal_point_zero_canonical',(854,'<=','<'),And(valid,b!=0),
      lambda e:e(854,reScale=e(853,checkScaleOverFlow=lambda x:x),**{'this.sign':0})==(a<=-b))
    p('decimal_increment_sign',(1874,'!=','=='),And(Or(a==1,a==-1),Or(b==1,b==-1)),
      lambda e:e(1881,resSign=If(e(1874,**{'dividend.sign':a,'divisor.sign':b}),e(1875),e(1877)))==(a*b<0))
    for width,i,f,ex,bias in [(32,2194,23,8,127),(64,2219,52,11,1023)]:
        x=BitVec('bits',width)
        E=ZeroExt(width-ex,Extract(f+ex-1,f,x))
        frac=x&((1<<f)-1)
        def unpack(e):
            env={'f%dBits'%width:x}
            field=e(i+5,**env)
            denorm=e(i+7,E=field)
            significand=If(denorm,e(i+11,**env),e(i+15,**env))
            return And(e(i,**env)==(x>=0),e(i+18,E=field)==E-bias-f,
                       significand==If(E==0,frac*2,frac+(1<<f)))
        p(f'decimal_binary{width}_decomposition',(i+11,'<< 1','<< 2'),E!=(1<<ex)-1,unpack)

def intrinsic(e,line,x):
    op,typ=re.search(r'intrinsic(\w+)(?:<Float(\d+)>)?\(x\)',e.raw(line)).groups()
    if typ and int(typ)!=x.sort().ebits()+x.sort().sbits(): raise ValueError(typ)
    return {'Floor':lambda t:z.fpRoundToIntegral(z.RTN(),t),
            'Ceil':lambda t:z.fpRoundToIntegral(z.RTP(),t),'Fabs':z.fpAbs,'Neg':z.fpNeg}[op](x)

def floats():
    for width,sort,absline,floorline,clamp,roundline in [
        (16,z.Float16(),68,540,2092,2256),(32,z.Float32(),50,525,2122,2217),(64,z.Float64(),32,510,2151,2178)]:
        x,lo,hi=[z.FP(k,sort) for k in ('x','min','max')]
        tag=f'fp{width}_'
        p=group('math/math_funcs_cjnative')
        def magnitude(e):
            y=intrinsic(e,absline+1,x)
            return And(z.fpIsNaN(x)==z.fpIsNaN(y),
                       Implies(Not(z.fpIsNaN(x)),And(Not(z.fpIsNegative(y)),Or(y==x,y==-x))))
        p(tag+'abs_sign_and_magnitude',(absline+1,'Fabs','Neg'),True,magnitude)
        for mode,line,other in [('Floor',floorline+1,'Ceil'),('Ceil',floorline+46,'Floor')]:
            def directed(e):
                y=intrinsic(e,line,x)
                return And(Implies(z.fpIsNaN(x),z.fpIsNaN(y)),
                        Implies(Or(z.fpIsInf(x),z.fpIsZero(x)),y==x),
                        Implies(z.fpAbs(x)>=2**(sort.sbits()-1),y==x),
                        Implies(And(z.fpAbs(x)<1,Not(z.fpIsZero(x))),
                                y==(If(x<0,z.FPVal(-1,sort),z.fpPlusZero(sort)) if mode=='Floor'
                                    else If(x<0,z.fpMinusZero(sort),z.FPVal(1,sort)))))
            p(tag+mode.lower()+'_directed_edges',(line,mode,other),True,directed)
        # isEqual(t,t) reduces to IEEE equality on the diagonal, including infinities.
        p=group('math/math_funcs',{'min':lo,'max':hi,'v':x,'isEqual':z.fpEQ})
        p(tag+'clamp_invalid_bounds',(clamp+1,'min > max','min >= max'),True,
          lambda e:e(clamp+1)==Or(z.fpIsNaN(lo),z.fpIsNaN(hi),lo>hi))
        def clipped(e):
            y=If(e(clamp+4),e(clamp+5),If(e(clamp+7),e(clamp+8),e(clamp+10)))
            return And(Implies(Not(z.fpIsNaN(x)),And(y>=lo,y<=hi)),
                       Implies(And(Not(x<lo),Not(x>hi)),y==x))
        p(tag+'clamp_projection_signed_zero',(clamp+4,' < ',' <= '),lo<=hi,clipped)
        # After floor(abs(x)), the residual is exact (Sterbenz or subtract zero).
        # Express it as a rational fraction of a unit. Beyond the cutoff we
        # separately check integrality using the IEEE format itself.
        i=roundline
        integer=Int('whole')
        fraction=z.Real('residual')
        def nearest(e):
            var=e.raw(i+11).split()[1].rstrip(':')
            whole=e.raw(i+10).split()[1].rstrip(':')
            env={var:fraction,whole:integer,'Int64':lambda t:t}
            y=e(i+16,**env)
            for j in (15,14,13):
                y=If(e(i+j,r'case (.*) =>',**env),e(i+j,**env),y)
            err=y-integer-fraction
            return And(2*err>=-1,2*err<=1,Implies(fraction==0.5,z.ToInt(y)%2==0))
        p(tag+'round_nearest_even_residual',(i+15,'==','!='),And(between(integer,0,int(float(Body('math/math_funcs').raw(i+6).split('>= ')[1].split(')')[0]))-1),
          fraction>=0,fraction<1),nearest)
        def bypass(e):
            var=e.raw(i+4).split()[1].rstrip(':')
            return Implies(e(i+6,**{var:z.fpAbs(x)}),x==z.fpRoundToIntegral(z.RNE(),x))
        p(tag+'round_large_integral',(i+6,re.search(r'1e\d+',Body('math/math_funcs').raw(i+6))[0],'1e0'),True,bypass)
