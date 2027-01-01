"""UTF-8 emission, scalar validation, case mapping and radix accumulation."""
from core import *

U='unicode/unicode_extension'
B='convert/base'
P='convert/parsable'

def utf8():
    b=Body(B,'unicodeToChar')
    check=match(b.need('charsToInteger(data[4..(data.size - 2)], 16)','Some(Rune(UInt32(n)))'),
                r'if \((n > .*?)\) \{ None').group(1)
    n=Int('escape')
    b.pair('convert_unicode_scalar','escape accepts exactly Unicode scalar values','allow first surrogate',
           lambda m:expr(check.replace('>=','>') if m else check,n=n)==Or(n<=0xd7ff,between(n,0xe000,0x10ffff)),
           between(n,0,(1<<64)-1))
    b=Body(U,3286)
    cp=BitVec('cp',32)
    maxima=[int(t,0) for t in re.findall(r'cp <= (0x\w+?)u32',b.code)]
    valid=And(ULE(cp,0x10ffff),Or(ULT(cp,0xd800),UGT(cp,0xdfff)))
    branches=b.code.split('reserveExtra(')[1:]
    for i,block in enumerate(branches):
        size=i+1
        limit=([0]+[x+1 for x in maxima])[i]
        top=(maxima+[0x10ffff])[i]
        stores=re.findall(r'setUnchecked\(([^,]+), UInt8\((.*?)\)\)',block)
        reserve,advance=nums(block,r'^(\d+)\).*?this.len (?:\+=|= p \+) (\d+)')
        if len(stores)!=size: raise ValueError(stores)
        def emit_bad(mut):
            payload=BitVecVal(0,32)
            errors=[BoolVal(reserve!=advance)]
            for lane,(pos,rhs) in enumerate(stores):
                offset=0 if pos in ('this.len','p') else int(pos.split()[-1])
                errors.append(BoolVal(offset!=lane or offset>=reserve))
                # Valid inputs have sign bit zero, so >> is logical here.
                octet=expr(rhs.replace('u32',''),cp=cp)&255
                if mut and lane==size-1: octet=octet&254
                prefix=[0,0xc0,0xe0,0xf0][i] if not lane else 0x80
                mask=[127,31,15,7][i] if not lane else 63
                errors.append(octet&(~mask&255)!=prefix)
                payload=(payload<<6)|(octet&mask)
            starts=[0,128,2048,65536]
            return Or(*errors,payload!=cp,ULT(cp,starts[i]),UGE(cp,(starts+[0x110000])[i+1]))
        b.pair(f'unicode_utf8_{size}','canonical prefixes, capacity, length and inverse payload','erase final payload bit',
               emit_bad,valid,UGE(cp,limit),ULE(cp,top))
    b=Body(U,'safeAddCodepoint')
    bound,=nums(source(U),r'MAX_UNICODE_CODEPOINT: UInt32 = (0x\w+)')
    b.need('Int64(codePosition) + Int64(offset)','result < 0 || result > Int64(MAX_UNICODE_CODEPOINT)',
           'return UInt32(codePosition)','return UInt32(result)')
    x,d=Ints('point offset')
    b.pair('unicode_offset','widened offset preserves numeric code point range','accept one above maximum',
           lambda m:Not(between(If(between(x+d,0,bound+int(m)),x+d,x),0,0x10ffff)),
           between(x,0,0x10ffff),between(d,-2**31,2**31-1))
    ranges=[(int(a,16),int(z,16),vals.split(', ')) for a,z,vals in
            re.findall(r'\bCaseRange\((0x\w+), (0x\w+), (.+?)\)',source(U))]
    b=Body(U,'findCaseRange')
    b.need('rightInterval: Int64 = CASE_RANGES.size','(leftInterval + rightInterval) / 2',
           'codePosition < start','codePosition > end','leftInterval = intervalMid + 1')
    # Select any adjacent pair in the extracted binary search table.
    def invalid_order(mut):
        return Or(*[And(x==i, IntVal(end)+(1 if mut else 0)>=ranges[i+1][0])
                    for i,(_,end,_) in enumerate(ranges[:-1])])
    b.pair('unicode_case_intervals','binary search ranges strictly disjoint','extend inclusive range by one',invalid_order)
    b=Body(U,'findRune')
    b.need('safeAddCodepoint(codePosition, caseRange.lower)','safeAddCodepoint(codePosition, caseRange.upper)',
           'start + ((codePosition - start) & !1)','start + ((codePosition - start) | 1)')
    for name,first,last in [('ascii',65,90),('latin1',192,214),('greek',0x3a3,0x3ab),('cyrillic',0x410,0x42f)]:
        row,=[row for row in ranges if row[0]<=first and row[1]>=last]
        low=int(row[2][1])
        back,=[int(vals[0]) for a,z,vals in ranges if a<=first+low and z>=last+low]
        b.pair('unicode_case_'+name,'simple lower and upper compose to identity on paired capitals','increase lowercase delta',
               lambda m:Or(x+low+int(m)+back!=x,x+low+int(m)!=x+32),between(x,first,last))
    start,point=BitVecs('start point',32)
    b.pair('unicode_case_alternation','upper and lower differ by one and preserve pair index','set the second bit',
           lambda m:((point-start)|(2 if m else 1))!=((point-start)&~1)+1,
           ULE(start,point),ULE(point,0x10ffff))

def radix():
    C=constants(B)
    b=Body(B,'decodeDigit')
    n,fold,letters,bias,invalid=nums(b.need("b - b'0'","- b'a'"),r'd <= (\d+)u8.*?b \| (0x\w+?)u8.*?low <= (\d+)u8.*?\+ (\d+)u64.*?return (\d+)u64')
    x=BitVec('byte',8)
    def digit(x,mut=False):
        low=(x|(0 if mut else fold))-97
        return If(ULE(x-48,n),x-48,If(ULE(low,letters),low+bias,invalid))
    b.pair('convert_digit_ascii','all bytes classify as decimal, case-insensitive letters or sentinel','remove case fold',
           lambda m:digit(x,m)!=If(And(UGE(x,48),ULE(x,57)),x-48,If(And(UGE(x,65),ULE(x,90)),x-55,
                         If(And(UGE(x,97),ULE(x,122)),x-87,100))))
    b=Body(B,'radixDigitByte')
    cut,shift=nums(b.need("return b'0' + v","return b'a' +"),r'v < (\d+)u8.*?v - (\d+)u8')
    b.pair('convert_digit_roundtrip','render and decode every base-36 digit','shift alphabetic base',
           lambda m:digit(If(ULT(x,cut),x+48,x+97-shift+int(m)))!=x,ULT(x,36))
    base,num,d=Ints('radix prefix digit')
    b=Body(P,'isValidParseRadix')
    b.pair('convert_radix_domain','radix matches alphabet size','allow radix 37',
           lambda m:expr(b.code.replace('36','37') if m else b.code,radix=base)!=between(base,2,36))
    b=Body(P,'eightDigits')
    zero,high,mask=nums(b.code,r'digits = word - (0x\w+?)u64.*?word \+ (0x\w+?)u64.*?& (0x\w+?)u64')
    word=BitVec('word',64)
    b.pair('convert_eight_digits','packed guard iff all eight bytes are decimal ASCII','lower high-bound bias',
           lambda m:(((word-zero)|(word+high-int(m)))&mask==0)!=
                    And(*[ULE(Extract(i+7,i,word)-48,9) for i in range(0,64,8)]))
    b=Body(P,'fastParseUnsignedCore')
    mult,=nums(b.need('n == 20) { 19 }','digit > 9u8 || acc > DECIMAL_OVERFLOW_LIMIT_UI64',
                     'UInt64.Max - UInt64(digit)'),r'acc \* (\d+)u64 > UInt64.Max')
    b.pair('convert_twentieth_digit','checked twentieth decimal digit prevents UInt64 wrap','remove last addition check',
           lambda m:Or(num>C['DECIMAL_OVERFLOW_LIMIT_UI64'],False if m else num*mult>C['MAXVAL_UI64']-d)!=(num*10+d>=1<<64),
           between(d,0,9),between(num,10**18,10**19-1))
    Body(B,'getBaseInfosWithRadix').need('getMaxAbsVal(typeBase, isNegative)','maxAbsVa / radixUint64')
    limits=Body(B,'getMaxAbsVal').code
    for method in ('parse','tryParse'):
        kernel=Body(P,112 if method=='parse' else 159)
        kernel.need('digit >= formatBaseNum','num > multmin','num *= formatBaseNum','maxAbsVal - num < digit','num += digit')
        for prefix in ('Int','UInt'):
            signed=prefix=='Int'
            for w in [8,16,32,64]:
                typ=prefix+str(w)
                b=Body(P,typ+'.'+method,'radix!: Int64')
                tag=match(b.need(('parseCompInt' if method=='parse' else 'tryParseCompInt')+'(bytes','isMark: false'),
                          r'getBaseInfosWithRadix\(TypeBase\.(\w+), [a-zA-Z0-9_]*, radix\)').group(1)
                def getlimit(flag):
                    pat=r'case _' if tag=='UI64' else rf'case \({tag}, {flag}\)'
                    return C[match(limits,pat+r' => (\w+)').group(1)]
                neg=Bool('negative')
                if signed:
                    b.need('if (isNegative == 0)',typ+'(-')
                    bound=If(neg,getlimit(0),getlimit(1))
                    expected=If(neg,2**(w-1),2**(w-1)-1)
                else:
                    bound=IntVal(getlimit('_'))
                    expected=2**w-1
                # Expand the small radix domain, keeping prefix and digit symbolic.
                def bad(mut):
                    errors=[]
                    for r in range(2,37):
                        value=num*r+d
                        fail=Or(d>=r,num>bound/r,bound-num*r<d+int(mut))
                        errors.append(And(base==r,Or(fail!=Or(d>=r,value>expected),
                                           And(num<=bound/r,num*r>=1<<64))))
                    return Or(*errors)
                b.pair(f'convert_{typ}_{method}','all radices 2 through 36 accept exactly in-range digit extensions',
                       'reject equality at magnitude limit',bad,num>=0,num<1<<64,between(d,0,100))
def text_models():
    utf8()
    radix()
