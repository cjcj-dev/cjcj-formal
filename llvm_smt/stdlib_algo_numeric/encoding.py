from vc import *

def utf8():
    common='core/string_common'
    char='core/char_extension'
    uni='unicode/unicode_extension'
    k=constants(common)
    cp=BitVec('scalar',32)
    scalar=And(ULE(cp,0x10ffff),Not(ub(cp,0xd800,0xdfff)))
    p=group(uni,dict(cp=cp),True)
    q=group(common,{},True)
    core=Body(char,k,True)
    def encode(e,start,n):
        return [e(start+j,r', (UInt8\(.*\))\)',cp=cp,ch=cp) for j in range(n)]
    def decode(e,bs):
        n=len(bs)
        env={'byte'+str(i+1):b for i,b in enumerate(bs)}
        guards={2:[65],3:[111,116,121],4:[192,197,202,207]}[n]
        value=e({2:68,3:range(125,128),4:range(210,214)}[n],**env)
        return And(*[Not(e(i,**env)) for i in guards]),value
    for n,start,write,lo,hi,shift,guard in [(2,3295,245,128,2047,6,65),(3,3303,249,2048,65535,12,116),(4,3312,254,65536,0x10ffff,18,207)]:
        pre=And(scalar,ub(cp,lo,hi))
        def inverse(e):
            bs=encode(e,start,n)
            ok,value=decode(Body(common,{},True),bs)
            return And(ok,value==cp,*[x==y for x,y in zip(bs,encode(core,write,n))])
        p(f'utf8_{n}_scalar_roundtrip',(start,f'>> {shift}',f'>> {shift-1}'),pre,inverse)
        bs=[BitVec(f'b{i}',8) for i in range(n)]
        lead=0xff & (0xff<<(8-n))
        prefix=bs[0]&(lead|(1<<(7-n)))==lead
        def canonical(e):
            ok,value=decode(e,bs)
            payload=Concat(Extract(6-n,0,bs[0]),*[Extract(5,0,b) for b in bs[1:]])
            expected=cut(payload,32)
            legal=And(*[(b&192)==128 for b in bs[1:]],ub(expected,lo,hi),Not(ub(expected,0xd800,0xdfff)))
            enc=[core(write+j,r', (UInt8\(.*\))\)',ch=value) for j in range(n)]
            return And(ok==legal,Implies(ok,And(*[x==y for x,y in zip(bs,enc)])))
        q(f'utf8_{n}_canonical_language',(guard,'==','!='),prefix,canonical)
        line={2:60,3:104,4:184}[n]
        i,end=Ints('start end')
        q(f'utf8_{n}_read_extent',(line,'>','>='),And(i>=0,i<end,end<=MAX-4),
          lambda e:Not(e(line,startIndex=i,endIndex=end))==(i+n-1<end))
    p=group(char,k,True)
    b=BitVec('lead',8)
    def dispatch(e):
        size=0
        for line,n in reversed(list(enumerate([1,0,2,3,4],181))):
            size=If(e(line,r'case (.*) =>',byte0=b),n,size)
        return size==If(ULT(b,128),1,If(ub(b,192,223),2,If(ub(b,224,239),3,If(ub(b,240,247),4,0))))
    p('utf8_lead_dispatch',(184,'<','<='),True,dispatch)
    s,i,n=Ints('size index width')
    p('utf8_reservation_subtraction',(312,'Bytes >','Bytes >='),And(s>=0,i>=0,between(n,1,4)),
      lambda e:Not(e(312,index=i,arrSize=s,lengthOfCharBytes=n))==(i+n<=s))
    p=group(uni,{'srcData[i]':b},True)
    p('utf8_backward_continuations',(3672,'< UInt8','<= UInt8'),i>=0,
      lambda e:e(3672,i=i)==(Extract(7,6,b)==2))
    p('unicode_case_offset_fallback',(3083,'result >','result >='),And(between(i,0,0x10ffff),between(n,-2**31,2**31-1)),
      lambda e:If(e(3083,result=e(3082,codePosition=i,offset=n)),i,i+n)==If(between(i+n,0,0x10ffff),i+n,i))

def endian():
    file='binary/binary'
    p=group(file,{},True)
    for bits,first,last in [(16,274,274),(32,206,209),(64,134,141)]:
        x=BitVec('payload',bits)
        size=bits//8
        def swap(e):
            rev=e(range(first,last+1),this=x)
            return And(rev==Concat(*[Extract(i+7,i,x) for i in range(0,bits,8)]),
                       e(range(first,last+1),this=rev)==x)
        p(f'byteswap_{bits}_involution',(first,'>>','<<'),True,swap)
        for little in [False,True]:
            order='le' if little else 'be'
            def write(e):
                out=[]
                for i in range(size):
                    off=z.simplify(e.branch(99,little=little,i=i,width=size)).as_long()
                    out.append(e(100,value=cut(x,64),byteIndex=off))
                return out
            def read_word(e,bs):
                value=BitVecVal(e(77),64)
                for i,b in enumerate(bs):
                    off=z.simplify(e.branch(80,little=little,i=i,width=size)).as_long()
                    value=e(81,value=value,byteIndex=off,**{'buffer[i]':b})
                return value
            def roundtrip(e):
                bs=write(e)
                return And(Concat(*(bs[::-1] if little else bs))==x,read_word(Body(file,{},True),bs)==cut(x,64))
            p(f'pack_{order}_{bits}_roundtrip',(100,'* 8','* 7'),True,roundtrip)
            bs=[BitVec(f'b{i}',8) for i in range(size)]
            p(f'unpack_{order}_{bits}_exact',(81,'* 8','* 9'),True,
              lambda e:read_word(e,bs)==cut(Concat(*(bs[::-1] if little else bs)),64))
    w,n=Ints('width size')
    p('endian_read_guard',(71,'<','<='),And(n>=0,Or(*[w==i for i in [1,2,4,8]])),
      lambda e:Not(e(71,width=w,**{'buffer.size':n}))==(w-1<n))

def radix():
    base='convert/base'
    parse='convert/parsable'
    b=BitVec('ascii',8)
    d=BitVec('digit',64)
    p=group(base,{},True)
    def decode(e,b):
        a=e(56,b=b)
        low=e(60,b=b)
        return If(e(57,d=a),e(58,d=a),If(e(61,low=low),e(62,low=low),BitVecVal(e(64),64)))
    def encode(e):
        v=e(70,d=d)
        out=If(e(71,v=v),e(72,v=v),e(74,v=v))
        return And(decode(Body(base,{},True),out)==d,Or(ub(out,48,57),ub(out,97,122)))
    p('radix_ascii_inverse',(71,'<','<='),ULT(d,36),encode)
    p('radix_digit_alphabet',(61,'<=','<'),True,
      lambda e:ULT(decode(e,b),36)==Or(ub(b,48,57),ub(b,65,90),ub(b,97,122)))
    def case_fold(e):
        # Equality alone also holds when both calls return the invalid sentinel.
        expected=ZeroExt(56,b)-ord('A')+10
        return And(decode(e,b)==expected,decode(e,b+32)==expected)
    p('radix_case_fold',(60,'|','&'),ub(b,65,90),case_fold)
    p=group(parse,{**constants(base),'UInt64.Max':2**64-1},True)
    word=BitVec('word',64)
    def decimal(e):
        digits=e(216,word=word)
        valid=And(*[ub(Extract(i+7,i,word),48,57) for i in range(0,64,8)])
        return Not(e(217,digits=digits,word=word))==valid
    p('decimal_eight_digit_swar_validation',(217,'46464646','45454545'),True,decimal)
    p('decimal_u64_last_digit',(357,'acc * 10u64 >','acc * 10u64 >='),ULE(b,9),
      lambda e:Not(e(357,acc=word,digit=b))==ULE(ZeroExt(4,word)*10+ZeroExt(60,b),2**64-1))
    n,k,r,limit=Ints('acc digit radix maximum')
    def guard(e):
        prod=e(97,num=n,formatBaseNum=r)
        return And(Not(e(94,num=n,multmin=limit/r)),Not(e(98,num=prod,maxAbsVal=limit,digit=k)))==(n*r+k<=limit)
    # Prove dispatch and multiply-then-add bounds on every base with one symbolic limit.
    p('parse_radix_overflow_cut',(98,'<','<='),And(n>=0,between(r,2,36),between(k,0,r-1),limit>=0),
      lambda e:
      And(*[Implies(r==j,z.substitute(guard(e),(r,z.IntVal(j)))) for j in range(2,37)]))
    p('radix_digit_admission',(91,'>=','>'),And(between(r,2,36),k>=0,between(n,0,limit-1)),
      lambda e:Not(e(91,digit=k,formatBaseNum=r,lineLength=n,sliceLen=limit))==(k<=r-1))
    p('power_radix_digit_budget',(1338,'- 1','- 0'),And(between(n,1,64),between(r,1,5)),
      lambda e:And(*[Implies(r==j,And(e(1338,bits=n,shift=j)*j>=n,(e(1338,bits=n,shift=j)-1)*j<n)) for j in range(1,6)]))
    group(parse)('radix_sign_magnitude_min',(1096,'-this','this'),True,
      lambda e:ZeroExt(1,e.branch(1096,isNegative=e(1095,this=word),this=word))==If(word<0,-z.SignExt(1,word),z.SignExt(1,word)))
    def digit_step(e):
        # A single non-power radix iteration, specialized at all dispatchable bases.
        def step(j):
            q=e(1364,v=n,r=j)
            rem=e(1366,r'DigitByte\((.*)\)\)',v=n,q=q,r=j)
            return And(between(rem,0,j-1),q*j+rem==n,q<n)
        return And(*[Implies(r==j,step(j)) for j in range(3,37) if j not in (4,8,10,16,32)])
    p('radix_quotient_progress',(1366,'v -','v +'),And(between(r,3,36),between(n,r,2**64-1)),digit_step)
