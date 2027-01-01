"""Path and induction obligations for the frontend's byte and literal machines."""
from engine import *
L="lex/Lexer"
C={k:int(v,0) for k,v in re.findall(r'let (\w+): U?Int\d+ = (0x[\da-f]+|\d+)',source(L))}
dec=body(L,"DecodeUTF8At").need("index < 0 || index >= bytes.size","first < BYTE_X_FLAG",
    "first < BYTE_2_FLAG","first >= BYTE_5_FLAG","first >= BYTE_4_FLAG","first >= BYTE_3_FLAG")
read=body(L,"ReadUTF8CharFromMultiBytes")
invalid=body(L,"CheckIllegalUTF8InStringLiteral").need("byte >= UInt32(BYTE_2_FLAG) || byte < UInt32(BYTE_X_FLAG)")
p,end=Ints("cursor end")
inbuf=And(p>=0,p<end,end<=2**63-4)
bs=[B("byte%d"%j,32) for j in range(4)]
byte_domain=And(*[ULE(x,255) for x in bs])
def combine(expr,broken=-1):
    terms=re.findall(r'byte(\d) & (\w+)\)(?: << (\d+))?',expr)
    return reduce_or([(bs[int(i)-1] & C[mask]) << (int(shift or 0)+(j==broken))
                      for j,(i,mask,shift) in enumerate(terms)])
def reduce_or(xs):
    a,*rest=xs
    for x in rest: a=a|x
    return a
for n in (2,3,4):
    expr,step,base=dec.get(r'let ch = ([^{}]+?) (?:let legalScalar = [^{}]+? )?return \(Int64\(ch\), index \+ (\d), ch >= (BYTE_'+str(n)+'_BASE)')
    ch=combine(expr)
    readexpr,advance=read.get(r'let ch = ([^{}]+?) pNext \+= (\d) if \(ch < BYTE_'+str(n)+'_BASE')
    lead=And(UGE(bs[0],C[f"BYTE_{n}_FLAG"]),ULT(bs[0],C[f"BYTE_{n+1}_FLAG"]))
    cont=[]
    for j in range(1,n):
        dec.need(f"byte{j+1} >= UInt32(BYTE_2_FLAG) || byte{j+1} < UInt32(BYTE_X_FLAG)")
        cont.append(And(ULT(bs[j],C["BYTE_2_FLAG"]),UGE(bs[j],C["BYTE_X_FLAG"])))
    bounds=[UGE(ch,C[base])]
    if n==3:
        l,h=dec.get(r'legalScalar = ch <= (0x\w+)u32 \|\| \(ch >= (0x\w+)u32')
        bounds.append(Or(ULE(ch,int(l,0)),UGE(ch,int(h,0))))
    if n==4:
        dec.need("ch <= UTF8_4_MAX")
        bounds.append(ULE(ch,C["UTF8_4_MAX"]))
    legal=And(*cont,*bounds)
    # Independent RFC scalar payload, reconstructed by concatenation.
    ref=Z(32-(7-n+6*(n-1)),Concat(Extract(6-n,0,bs[0]),*[Extract(5,0,x) for x in bs[1:n]]))
    domain=And(byte_domain,lead)
    valid=And(domain,legal)
    for j in range(n):
        vc(dec,f"utf{n}_payload{j}",valid,ch!=ref,combine(expr,j)!=ref,
           f"{n}-byte payload equals concatenated scalar bits",f"shift byte {j} one extra bit")
    for j in range(n-1):
        bad=Or(ULT(bs[j+1],128),UGE(bs[j+1],192))
        vc(dec,f"utf{n}_continuation{j+1}",domain,And(legal,bad),And(*drop(cont,j),*bounds,bad),
           f"continuation {j+1} must have prefix 10","omit continuation check")
    low=[0,0,128,2048,65536][n]
    vc(dec,f"utf{n}_shortest",domain,And(legal,ULT(ref,low)),And(*cont,*bounds[1:],ULT(ref,low)),
       "reject overlong scalar","drop minimum scalar")
    if n>2:
        bad=And(UGE(ref,0xd800),ULE(ref,0xdfff)) if n==3 else UGT(ref,0x10ffff)
        vc(dec,f"utf{n}_unicode",domain,And(legal,bad),And(*cont,bounds[0],bad),
           "exclude non-scalar values","remove Unicode exclusion")
    last=int(dec.get(r'index \+ ('+str(n-1)+r') >= bytes.size'))
    fits=And(inbuf,p+last<end)
    vc(dec,f"utf{n}_bounds",And(domain,inbuf),And(p+last<end,p+n>end),And(p+last<=end,p+n>end),
       "all continuation reads in range","accept final index at EOF")
    def err(delta,value):
        return Or(p+delta<=p,p+delta>end,p+delta!=p+int(step),value!=ch)
    vc(read,f"utf{n}_advance",And(valid,fits),err(int(advance),combine(readexpr)),err(int(advance)+1,combine(readexpr)),
       "stream and peek agree on scalar and strictly increasing boundary","overconsume one byte")
for j in (1,2,3):
    delta=int(read.get(r'pNext \+ ('+str(j)+r') >= bytes.size'))
    skip=int(read.get(r'CheckIllegalUTF8InStringLiteral\(byte'+str(j+1)+r'\)\) \{ pNext \+= (\d)'))
    vc(read,f"utf_resync{j}",And(inbuf,p+delta<end),Or(p+skip<=p,p+skip!=p+j),p+skip+1!=p+j,
       "preserve first invalid continuation for next scan","swallow following starter")
    advances=re.findall(r'pNext \+ '+str(j)+r' >= bytes.size\) \{ .*?pNext \+= (\d) return ERROR_UTF8',read)
    require(advances,j)
    vc(read,f"utf_eof{j}",And(inbuf,p+j-1<end,p+delta>=end),
       Or(*[p+int(k)!=end for k in advances]),p+int(advances[0])+1>end,
       "truncated prefix stops exactly at EOF","advance beyond truncated prefix")

raw=body(L,"ScanMultiLineRawString").need("delimiterNum++","var count = delimiterNum",
    "ConsumeNChar(delimiterNum)","pStart + Int64(delimiterNum) + 1..pCurrent - Int64(delimiterNum)")
width=int(raw.get(r'delimiterNum: UInt(\d+)'))
limit=(1<<width)-1
d,k,h,tmp=Ints("open matched hashes tmp")
raw.need("tmp < bytes.size && bytes[tmp] == b'#' && count > 0u32","count-- tmp++")
loop=And(d>0,d<=limit,k>=0,k<d,tmp==p+k,tmp<end,p>=0)
vc(raw,"raw_scan_invariant",loop,(d-k-1)+(tmp+1-p)!=d,(d-k-1)+(tmp-p)!=d,
   "remaining plus consumed equals opening hash count","omit temporary cursor increment")
vc(raw,"raw_decrement",And(d>0,d<=limit,k>=0,k<=d,tmp==p+k,tmp<end,p>=0),
   And(d-k>0,d-k-1<0),And(d-k>=0,d-k-1<0),"no UInt32 countdown underflow","allow zero in loop")
close=int(raw.get(r'if \(count == (\d+)u32\)'))
remaining=d-If(h<d,h,d)
vc(raw,"raw_close",And(d>0,d<=limit,h>=1),(remaining==close)!=(h>=d),(remaining<=close+1)!=(h>=d),
   "close iff matching quote has sufficient hashes","permit one missing hash")
consume=body(L,"ConsumeNChar").need("while (count < n) { ReadUTF8Char() count++")
vc(consume,"raw_consume",And(h>=d,d>=1,d<=limit,k>=0,k<=d),
   And(k<d,k+1>h),And(k<=d,k+1>h),"consume exactly the delimiter prefix","inclusive loop test")
# pCurrent is the final hash, not the byte after it.
vc(raw,"raw_slice",And(p>=0,d>=1,d<=limit,h>=0,tmp==p+2*d+h+1),
   tmp-d-(p+d+1)!=h,tmp-d+1-(p+d+1)!=h,"raw body length excludes both delimiters","include closing quote")
observe("raw_counter",And(d==limit+1,d<2**63,d>limit),hashes=d,maximum=IntVal(limit))
hole=body(L,"ScanInterpolationStringLiteralHoleBalancedText").need("currentChar == Int64(b'{')",
    "currentChar == Int64(endingChar)) { return true")
outer=body(L,"ScanInterpolationString").need("interpolations.add(pCurrent)","return balanced && currentChar == Int64(b'}')")
# Fold a grammar event into the current hole. Subscanners are summarized by
# their return status. Their delimiters are opaque to the enclosing scan.
ok,balancedRest=Bools("ok balancedRest")
cur,nxt=Ints("currentChar nextChar")
quote=body(L,"isQuote")
quote.need("value == Int64(b'\\'')", """value == Int64(b'"')""")
def isquote(c): return Or(c==34,c==39)
openChar=ord(hole.get(r"currentChar == Int64\(b'(.)'\)\) \{ if \(!ScanInterpolationStringLiteralHoleBalancedText\("))
closeChar=ord(outer.get(r"balanced && currentChar == Int64\(b'(.)'\)"))
hole.need("isQuote(Int64(getNextChar(0)))","currentChar == Int64(b'#')","currentChar == Int64(b'/')")
guards=[And(cur==74,isquote(nxt)),isquote(cur),And(cur==35,Or(nxt==35,isquote(nxt))),
        cur==openChar,Or(cur==-1,cur==10,cur==13),cur==47]
calls=["ScanStringOrJString","ScanInterpolationStringLiteralHoleBalancedTextString",
       "ScanMultiLineRawString","ScanInterpolationStringLiteralHoleBalancedText",
       "ProcessInterpolationStringLiteralLineBreak","ScanInterpolationStringLiteralHoleComment"]
fails=[hole.get(r'if \(!'+call+r'\(.*?\)(?:\[1\])?\) \{ return (false|true)')=="true" for call in calls]
def scanResult(mut=-1):
    result=If(cur==closeChar,True,balancedRest)
    for j in reversed(range(len(guards))):
        result=If(guards[j],If(ok,balancedRest,BoolVal(fails[j]^(j==mut))),result)
    return result
for j,call in enumerate(calls):
    vc(hole,"hole_"+call,And(guards[j],nxt>=0,nxt<=255,cur>=-1,cur<=255),
       scanResult()!=And(ok,balancedRest),scanResult(j)!=And(ok,balancedRest),
       "both nested scan and remaining hole must succeed","invert nested failure result")
pop=int(outer.get(r'remove\(at: interpolations.size - (\d+)'))
frames=Array("frames",IntSort(),IntSort())
pushed=Store(frames,d,p)
def corrupt(index):
    # Removing an interior element shifts the successor over it.
    return If(k<index,pushed[k],pushed[k+1])!=frames[k]
vc(outer,"hole_stack",And(d>=1,k>=0,k<d),corrupt(d+1-pop),corrupt(d-pop),
   "all outer interpolation frames restored on return","pop parent instead of child")
vc(outer,"hole_end",And(cur>=-1,cur<=0x10ffff),And(ok,cur==closeChar,cur!=125),And(ok,cur!=125),
   "successful interpolation has closing brace","ignore final brace")
part=body(L,"ProcessStringInterpolation")
step=int(part.get(r'begin = pCurrent \+ (\d+)'))
vc(part,"hole_resume",And(inbuf,ok),Or(p+step<=p,p+step>end),Or(p+step-1<=p,p+step-1>end),
   "resume strictly beyond closing brace within input","resume on brace")


# Compact and extended source positions. All four coordinates vary independently.
S="lex/TokenStream"
fits=body(S,"SpanPoint.fits").need("file == fileID && !current && !ignored","line >= 0","column >= 0")
comp=body(S,"SpanPoint.compact")
app=body(S,"append","ScannedToken").need("begin.fits(fileID) && end.fits(fileID)","EXTENDED_SPAN")
pos=body(S,"TokenStream.position").need("span.begin.position()","span.end.position()")
cols=BitVecs("firstLine firstCol lastLine lastCol",64)
cap=[int(fits.get(x+r' <= (0x\w+)'),0) for x in ("line","column")]*2
checks=[And(x>=0,x<=y) for x,y in zip(cols,cap)]
shift=int(comp.get(r'line\) << (\d+)'))
point=int(app.get(r'begin.compact\(\) << (\d+)'))
packed=(((cols[0]<<shift)|cols[1])<<point)|(cols[2]<<shift)|cols[3]
pShift,lShift,mask=pos.get(r'packedSpan >> (\d+).*?point >> (\d+)\) & (0x\w+)')
flags=Bools("fileMismatch current ignored")
for i,key in enumerate(["begin_line","begin_column","end_line","end_column"]):
    x=cols[i]
    amount=(int(pShift) if i<2 else 0)+(int(lShift) if i%2==0 else 0)
    bits=LShR(packed,amount)&int(mask,0)
    narrow=And(*checks,Not(Or(flags)))
    vc(pos,"span_"+key,T,If(narrow,bits,x)!=x,If(narrow,bits&32767,x)!=x,
       "compact or external coordinate round trip","drop high bit of unpacked lane")
    vc(fits,"wide_"+key,Not(Or(flags)),If(And(checks),bits,x)!=x,If(And(drop(checks,i)),bits,x)!=x,
       "out-of-range coordinates force external span","remove coordinate fit check")
for i,key in enumerate(["file","current","ignored"]):
    vc(app,"span_"+key,And(checks),And(flags[i],Not(Or(flags))),And(flags[i],Not(Or(drop(flags,i)))),
       "non-default metadata requires external span","omit "+key+" from fit test")
line=body(L,"lineIndexForOffset").need("lo + (hi - lo) / 2","lo = mid + 1","hi = mid")
lo,hi,hint,size=Ints("lo hi hint size")
mid=lo+(hi-lo)/int(line.get(r'lo \+ \(hi - lo\) / (\d+)'))
dom=And(lo>=1,lo<hi,hi<=size,size<=2**63-1)
vc(line,"line_mid",dom,Or(mid<lo,mid>=hi),Or(mid+1<lo,mid+1>=hi),"binary search midpoint stays in interval","round midpoint upward")
for left in (True,False):
    rank=mid-lo if left else hi-(mid+1)
    vc(line,"line_rank_"+("hi" if left else "lo"),dom,Or(rank<0,rank>=hi-lo),rank+1>=hi-lo,
       "binary search strictly shrinks live interval","retain pivot on back edge")
for j in (1,2):
    cap=int(line.get(r'hint '+('<' if j==1 else '>=')+r' size - (\d+)'))
    vc(line,"line_hint"+str(j),And(size>=1,hint>=0,size<=2**63-1),
       And(hint<size-cap,hint+j>=size),And(hint<=size-cap,hint+j>=size),
       "guarded hint probe stays in array","admit last invalid hint")
gp=body(L,"GetPos").need("columnBase + offset - lineOffsetsFromBase[loc]","posBase.line + loc","current - 2 >= 0")
back=int(gp.get(r'current - (\d+) >= 0'))
vc(gp,"line_crlf",And(p>0,p==end),And(p-back>=0,Or(p-2<0,p-2>=end)),
   And(p-back+1>=0,Or(p-2<0,p-2>=end)),"EOF lookbehind stays inside byte array","weaken CRLF lookbehind")
line0=Bool("firstLine")
columnBase=If(line0,h,1)
col=columnBase+p-k
vc(gp,"column_delta",And(k>=0,h>=1,p>=k,p+h<2**63,Implies(line0,k==0)),
   Or(col<1,col>=2**63,col-columnBase!=p-k),columnBase+p+k-columnBase!=p-k,
   "positive base and byte displacement preserve column range","add line offset")
# The actual addition precedes subtraction. A custom base may already be near Max.
observe("position_add",And(p==1,k==0,h==2**63-1,line0,col>2**63-1),offset=p,base=h,mathematical_column=col)
off=B("offset",64)
bits=int(app.get(r'beginOff = UInt(\d+)\(t.sourceOffset\)'))
app.need("row.endOffOrStrId = UInt32(t.sourceOffset + t.text.size)")
body(S,"textOf").need("slice(Int64(row.beginOff), Int64(row.endOffOrStrId))")
observe("token_end",And(off==2**bits-1,Z(64-bits,Extract(bits-1,0,off+1))!=off+1),
        begin=off,exclusive_end=off+1,stored=Z(64-bits,Extract(bits-1,0,off+1)))

A="ast/IntLiteral"
scan=body(L,"ScanNumberIntegerPart")
base=body(A,"GetBaseAndPureStringValue").need('stringValue[0..baseLen].toAsciiLower()')
digit=body(L,"ProcessDigits").need("base <= DEC_BASE && currentChar >= Int64(b'0') + base && success")
radices=re.findall(r"currentChar == Int64\(b'(.)'\) \|\| currentChar == Int64\(b'(.)'\)\) \{ reasonPoint = pCurrent ReadUTF8Char\(\) base = (\w+)",scan)
require(len(radices)==3,radices)
c=B("prefix",8)
a=I("ascii")
for lc,uc,constant in radices:
    name=base.get(r'prefix == "0'+lc+r'"\) \{ .*?base = (\w+)')
    radix=int(base.get(name+r': Int32 = (\d+)'))
    lexer=C[constant]
    accepted=Or(c==ord(lc),c==ord(uc))
    astbase=If((c|32)==ord(lc),radix,10)
    vc(scan,"radix_"+lc,accepted,astbase!=lexer,astbase!=C["DEC_BASE"],
       "upper and lower prefix agree with AST conversion","route prefixed integer to decimal")
    if lexer<=10:
        diag=And(lexer<=C["DEC_BASE"],a>=48+lexer)
        vc(digit,"digit_"+lc,And(a>=48,a<=57),diag!=(a-48>=radix),(a>48+lexer)!=(a-48>=radix),
           "diagnose precisely out-of-base decimal digits","allow first invalid digit")
check=body(A,"CheckOverflow").need("if (sign >= 0)","uint64Val > maxForKind","int64Val < minForKind")
mx=body(A,"maxForKind")
mn=body(A,"minForKind").need("case _ => 0")
sh=body(A,"GreaterThanOrEqualBitLen").need("uint64Val >= value")
guard=body(A,"hasIntegerLimit")
val=B("literal",64)
for unsigned in (False,True):
    for w in (8,16,32,64):
        kind=("U" if unsigned else "")+"INT"+str(w)
        guard.need("TYPE_"+kind+" => true")
        signbit,nb=mx.get(r'TYPE_'+kind+r' => (?:UInt64\()?(U?)Int(\d+)\.Max')
        maximum=2**(int(nb)-(not signbit))-1
        minimum=0 if unsigned else -2**(int(mn.get(r'TYPE_'+kind+r' => (?:Int64\()?Int(\d+)\.Min'))-1)
        # Compare mathematical representability via sign/zero extension, independent of limit tables.
        ext=ZeroExt if unsigned else SignExt
        fit=ext(64-w,Extract(w-1,0,val))==val
        positive=And(fit,BoolVal(unsigned) if unsigned else val>=0)
        vc(check,"max_"+kind,T,UGT(val,maximum)==positive,UGE(val,maximum)==positive,
           "positive literal fits iff extension is lossless and sign valid","reject inclusive maximum")
        negfit=And(fit,val==0) if unsigned else fit
        vc(mn,"min_"+kind,val<=0,(val<minimum)==negfit,(val<=minimum)==negfit,
           "signed lower edge or unsigned zero agrees with extension","reject inclusive minimum")
        width=int(sh.get(r'TYPE_'+kind+r' => Some\((\d+)u64\)'))
        vc(sh,"shift_"+kind,T,UGE(val,width)!=(LShR(val,w.bit_length()-1)!=0),
           UGT(val,width)!=(LShR(val,w.bit_length()-1)!=0),"reject shift counts outside bit width","accept shift by width")
        if w<64:
            cast=body(A,"CalcWrappingValue","value: "+("U" if unsigned else "")+"Int64")
            bits=int(cast.get(r'TYPE_'+kind+r'\) \{ return U?Int64\(U?Int(\d+)\(value\)'))
            wrapped=ext(64-bits,Extract(bits-1,0,val))
            badcast=ext(65-bits,Extract(bits-2,0,val))
            def wrong(x):
                return Or((x & (2**w-1))!=(val & (2**w-1)),x<minimum,x>maximum)
            vc(cast,"wrap_"+kind,T,wrong(wrapped),wrong(badcast),"wrapping preserves low bits and target range","narrow by one extra bit")
init=body(A,"InitIntLiteral").need("if (sign == -1) { outOfIntRange } else { outOfUintRange }","Stoull(","Stoll(")
neg,si,ui=Bools("negative signedFailed unsignedFailed")
vc(init,"literal_failure",T,If(neg,si,ui)!=Or(And(neg,si),And(Not(neg),ui)),If(neg,ui,si)!=If(neg,si,ui),
   "propagate failure of selected conversion","exchange signed and unsigned results")


# Copy operation preserves deferred overflow results only on the full copy path.
assign=body(A,"IntLiteral.Assign")
copy=body(A,"CopyBodyStateFrom").need("Assign(other)")
calc=body(A,"CalcWrappingAndSaturatingVal").need("wuint64Val = CalcWrappingValue(uint64Val, literalType)",
     "suint64Val = if (outOfMax) { maxValue } else { 0u64 }")
body(A,"SetWrappingValue").need("SetUint64(wuint64Val)")
body(A,"SetSaturatingValue").need("SetUint64(suint64Val)")
keys=lambda b: set(re.findall(r'(\w+) = other\.\1',b))
oldstate,src=BitVecs("oldResult sourceValue",64)
deferred={}
for field,result in [("wuint64Val",Z(56,Extract(7,0,src))),("suint64Val",V(255,64))]:
    def copied(fields):
        return result if field in fields else oldstate
    deferred[field]=copied(keys(assign))
    vc(copy,"literal_copy_"+field,UGT(src,255),copied(keys(assign)|keys(copy))!=result,deferred[field]!=result,
       "full body copy preserves deferred UInt8 overflow result","omit deferred result assignment")
observe("partial_assign",And(src==257,oldstate==0,deferred["wuint64Val"]!=Z(56,Extract(7,0,src))),
        value=src,wrapped_after_assign=deferred["wuint64Val"],saturated_after_assign=deferred["suint64Val"])
