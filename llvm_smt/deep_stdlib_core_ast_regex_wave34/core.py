"""UTF-8, search, replacement, array and range induction obligations."""
from engine import *

S='core/string'
C='core/string_common'
A='core/array'
R='core/range'
U=constants(C,r'const (\w+): UInt(?:8|32) = (0[xb][0-9a-fA-F]+|\d+)')
rune=BitVec('scalar',32)
scalar=And(ULE(rune,0x10ffff),Or(ULT(rune,0xd800),UGT(rune,0xdfff)))
enc=Body('core/char_extension',240)
sizes=Body('core/char_extension',146)
width=IntVal(-1)
for lim,k in reversed(re.findall(r'case ch <= (\w+) => (\d+)',sizes.text)):
    width=If(ULE(rune,U[lim]),int(k),width)
sizes.prove('utf_width','scalar width is the shortest UTF-8 length','raise two-byte ceiling',scalar,
    changed(width,substitute(width,(BitVecVal(2047,32),BitVecVal(2048,32))))==
    If(ULT(rune,128),1,If(ULT(rune,2048),2,If(ULT(rune,65536),3,4))))

def encode(w,cp,mut=False):
    block=enc.get(r'if \(ch <= UTF8_'+str(w)+r'_MAX\) \{ (.*?) \}')
    out=[]
    for loc,expr in re.findall(r'arraySetUnchecked\(arr, (index(?: \+ \d+)?), (UInt8\(.*?\))\)(?= array| \d)',block):
        if lift(loc,{'index':0})!=len(out): raise ValueError(loc)
        v=lift(expr,dict(U,ch=cp))
        if mut and len(out)==w-1:
            v=changed(v,lift(expr.replace('LOW_6_MASK','LOW_5_MASK'),dict(U,ch=cp)))
        out.append(v)
    if len(out)!=w: raise ValueError(block)
    return out

def decode(w,bs):
    d=Body(C,[0,0,59,103,183][w])
    expr=d.get(r'Rune\((.*)\) \}$' if w==2 else r'let code = (.*?) Rune\(code\)')
    return lift(expr,dict(U,**{'byte'+str(j+1):v for j,v in enumerate(bs)}))

def canonical(w,cp):
    return And(scalar if cp is rune else And(ULE(cp,0x10ffff),Or(ULT(cp,0xd800),UGT(cp,0xdfff))),
               UGT(cp,U[f'UTF8_{w-1}_MAX']),ULE(cp,U[f'UTF8_{w}_MAX']))

for w in (2,3,4):
    b=Body(C,{2:84,3:160,4:252}[w])
    bs=BitVecs(' '.join('byte'+str(j+1) for j in range(w)),8)
    env={str(x):x for x in bs}
    if w==4: env['invalid']=lift(b.get(r'let invalid = (.*?) if'),env)
    conds=re.findall(r'if \((.*?)\) \{',b.text)
    a,n=Ints('start end')
    bad=b.e(conds[0],('>', '>='),startIndex=a,endIndex=n)
    b.prove(f'utf{w}_read','validator consumes exactly one complete sequence when enough bytes remain',
            'reject exact fit',window(a,a,n),Not(bad)==(n-a>=w))
    lead=And(UGE(bs[0],U[f'HIGH_{w}_UInt8']),ULT(bs[0],U[f'HIGH_{w+1}_UInt8']))
    valid=Not(b.e(conds[1],('0xc0','0x80'),**env))
    if w>2: valid=And(valid,b.e(b.get(r'return (\(byte1.*?) \}'),**env))
    b.prove(f'utf{w}_canonical','validator iff shortest scalar encoding with continuation bytes',
            'ignore continuation bit six',lead,
            valid==And(canonical(w,decode(w,bs)),*[Extract(7,6,x)==2 for x in bs[1:]]))
    enc.prove(f'utf{w}_inverse','typed encoder followed by checked-width payload decoder recovers scalar',
              'drop last payload high bit',canonical(w,rune),decode(w,encode(w,rune,True))==rune)

b=Body(S,4548)
word=BitVec('word',64)
lanes=lambda x:[Extract(i+7,i,x) for i in range(0,64,8)]
flags=b.e(b.get(r'acc \+= (.*?) words\+\+'),('<< 1','<< 2'),w=word)
b.prove('utf_swar','word counter marks exactly 10xxxxxx lanes','shift by two',BoolVal(True),
        And(*[f==If(Extract(7,6,x)==2,BitVecVal(1,8),0) for f,x in zip(lanes(flags),lanes(word))]))
nwords=b.num(r'words == (\d+)')
# Integer lift of the unsigned product modulo 2^64. Each diagonal
# coefficient is at most 8*28, hence there is no base-256 carry.
ones,shift=b.get(r'contTotal \+= Int64\(\(acc \* (0x[\d_]+)u64\) >> (\d+)')
counts=Ints('c0 c1 c2 c3 c4 c5 c6 c7')
packed=sum(c*256**u for u,c in enumerate(counts))
product=(packed*int(ones,0))%(2**64)
power=2**int(shift)
reduced=changed(product/power,product/(power//2))
b.prove('utf_horizontal_sum','flush interval makes horizontal count exact without carry','shift sum one bit short',
        And(*[And(c>=0,c<=nwords) for c in counts]),reduced==sum(counts))

i,j,n,s,k,p,q,h,t,d=Ints('i j n s k p q h t d')
x,y=BitVecs('x y',8)
b=Body(S,3161)
invalid=b.e('start < 0 || end < start || end > size',('end >','end >='),start=i,end=j,size=n)
b.prove('slice_extent','accepted slices include empty suffix and exactly ordered endpoints','reject physical end',
        n>=0,Not(invalid)==window(i,j,n))
for name,byte,idx in [('start',x,i),('end',y,j)]:
    shift,prefix=b.get(name+r' < size && .*?>> (\d+)\) == (0b\d+)')
    cont=LShR(byte,int(shift))
    rejected=And(idx<n,changed(cont,LShR(byte,int(shift)-1))==int(prefix,2))
    b.prove('slice_'+name,'slice '+name+' admits EOF or a non-continuation only','read three prefix bits',
            window(i,j,n),Not(rejected)==Or(idx==n,ULT(byte,128),UGE(byte,192)))
closed,present=Bools('closed has_end')
b.need('if (isClosed) { end += 1 }','if (!range.hasEnd) { end = size }')
end=If(present,j+If(closed,changed(1,0),0),n)
b.prove('slice_closed','closed endpoint belongs to the normalized half-open interval','omit inclusive increment',
        And(span(j,n),i>=0,i<=j,present), (j<end)==closed)
b=Body(S,924).need('Some(0)','Some(fromIndex)')
hit=If(b.e('fromIndex < 0',fromIndex=i),0,If(b.e('fromIndex > size',('>','>='),fromIndex=i,size=n),-1,i))
b.prove('index_empty','empty needle clamps negative offsets and matches through EOF','exclude EOF',
        n>=0,And((hit<0)==(i>n),Implies(i<=n,hit==If(i<=0,0,i))))
b=Body(S,898)
rel=b.e('hit - base',('-','+'),hit=h,base=s)
b.prove('index_relative','absolute scan hit maps into searched suffix','add backing offset',
        And(s>=0,span(i,n),h>=s+i,h<s+n),And(rel>=i,rel<n,rel+s==h))
b=Body(S,3386)
guard=b.e(b.get(r'if \((.*?)\) \{'),('startIndex >','startIndex >='),strSize=k,startIndex=i,**{'this.size':n})
b.prove('index_window','nonempty search iff first candidate fits','exclude final candidate',And(k>=0,n>=0),
        Not(guard)==And(k>0,i>=0,i+k<=n))
b=Body(S,3790)
for off in [0,32,64,96]:
    r='r'+str(off//32)
    b.need('vectorIndexByte32(arr, pos'+(f' + {off}' if off else '')+', target)')
returns=re.findall(r'return (pos .*?r[0-3]) \}',b.text)
hits=[b.e(e,('96','64') if u==3 else None,pos=p,**{'r'+str(u):h}) for u,e in enumerate(returns)]
b.prove('scan_vectors','SIMD group preserves the first matching lane in every block','reuse third offset in fourth block',
        And(span(q,4),span(h,32),p>=0,p+128<=n),
        And(*[Implies(q==u,z==p+q*32+h) for u,z in enumerate(hits)]))
v=constants(S,r'const (VECTOR_OFFSET_32): Int64 = (\d+)')['VECTOR_OFFSET_32']
tail=b.e('end - VECTOR_OFFSET_32',('end','end + 1'),end=n,VECTOR_OFFSET_32=v)
b.prove('scan_tail','overlap tail stays in range and covers every remaining byte','advance tail one byte',
        And(s>=0,p>=s+v,p<n,p+v>n),And(s<=tail,tail<=p,tail+v==n))
b=Body(S,3404)
limit=If(b.e('maxSplits > 0',maxSplits=k),b.e('maxSplits - 1',('1','0'),maxSplits=k),n)
b.prove('split_cap','one more delimiter leaves room for final segment','use full limit for delimiters',
        And(k>1,i>=0,i<limit),b.e('count + 1',count=i+1)<=k)
after=b.e('pos + strLen',('+','-'),pos=p,strLen=k)
b.prove('split_partition','segment plus consumed delimiter plus suffix conserve bytes','retreat at separator',
        And(k>=2,window(i,p,n),p+k<=n),And(after>i,after<=n,(p-i)+k+n-after==n-i))
tr=b.e('maxSplits > 0 && segCount > maxSplits',('&&','||'),maxSplits=k,segCount=i)
size=If(tr,k,i)
b.prove('split_filter','nonempty result length is capped only for positive limits','truncate unconditionally on positive limit',
        And(i>0,k!=0),And(size>0,size<=i,Or(k<0,size<=k),Or(size==i,size==k)))
b=Body(S,3686)
z=If(b.e('index == resLen - 1',('1','0'),index=i,resLen=s),n-p,If(k<n-p,k,n-p))
b.prove('split_rune','last slot absorbs all remaining bytes','delay tail branch',
        And(span(p,n),span(i,s),k>=1,k<=4),And(z>0,p+z<=n,Implies(i+1==s,p+z==n)))
b=Body(S,1447)
after=b.e('pos + oldSize',('oldSize','1'),pos=p,oldSize=k)
b.prove('replace_nonoverlap','next search cannot overlap consumed bytes','advance one byte for long pattern',
        And(k>1,window(i,p,n),p+k<=n),And(after>=p+k,after<=n))
cap=b.e('diff > maxSize / total',('>','>='),diff=d,maxSize=U32-n,total=t)
b.prove('replace_growth','growth guard equivalent to exact UInt32 allocation bound','reject exact fit',
        And(n>=0,n<=U32,t>0,t<=n,d>0,d<=U32),Not(cap)==(n+d*t<=U32))
out=b.e('size + diff * total',('+','-'),size=n,diff=j-k,total=t)
b.prove('replace_shrink','shorter replacements preserve unmodified bytes and nonnegative length','reverse delta',
        And(j>=0,j<k,t>0,t*k<=n),And(out==n-k*t+j*t,out>=0,out<=n))
spill=b.e('total - 32',('32','31'),total=i)
b.prove('replace_spill','spill index continues stack cache without gap','shift spill origin',
        And(i>=b.num(r'VArray<Int64, \$(\d+)>'),t>i),span(spill,t-32))
b=Body(S,4402)
mask=b.num(r'm7f: UInt64 = (0x[\da-fA-F_]+)')
zero=b.e(b.get('return (.*) }'),('>> 7','>> 6'),x=word,m7f=mask)
b.prove('zero_lanes','all eight equality flags are independent','shift flags to bit one',BoolVal(True),
        And(*[f==If(a==0,BitVecVal(1,8),0) for f,a in zip(lanes(zero),lanes(word))]))
b=Body(S,1447)
delta=b.e('target ^ replacement',('^','|'),target=x,replacement=y)
b.prove('replace_lane','matching ASCII lane becomes replacement and other lanes survive','OR instead of XOR',
        And(ULT(x,128),ULT(y,128)),(bs[0]^If(bs[0]==x,delta,0))==If(bs[0]==x,y,bs[0]))

b=Body(A,338)
bad=b.e(b.get(r'if \((.*?)\) \{'),('len >','len >='),start=i,len=k,**{'this.len':n})
b.prove('array_slice','subtractive guard equivalent to mathematical end bound','discard exact fit',
        And(n>=0,n<=I64),Not(bad)==And(i>=0,k>=0,i+k<=n))
b=Body(A,859)
guards=re.findall(r'if \((.*?)\) \{',b.text)
for side,field,idx,sz in [('source','this.len',i,n),('destination','dst.size',j,s)]:
    env={'srcStart':i,'dstStart':j,'copyLen':k,'this.len':n,'dst.size':s}
    stops=[b.e(g,('> '+field,'> '+field+' + 1') if u==5 else None,**env) for u,g in enumerate(guards[:6])]
    b.prove('copy_'+side,'every copied '+side+' lane is addressable','allow one extra '+side+' lane',
            And(n>=0,s>=0,span(p,k),Not(Or(stops))),span(idx+p,sz))
b=Body(A,20)
half=b.e('count / 2',('2','1'),count=n)
tail=b.e('count - half',count=n,half=half)
b.prove('copy_parallel','disjoint positive chunks shrink and cover full copy','give all work to left child',
        n>=2,And(half>0,tail>0,half<n,tail<n,half+tail==n))
b=Body(A,1026)
bad=Or(*[b.e(g,('<=','<') if u==1 else None,index1=i,index2=j,len=n) for u,g in enumerate(re.findall(r'if \((.*?)\) \{',b.text)[:2])])
b.prove('swap_bounds','both cells validated before the equal-index shortcut','allow second past end',n>=0,Not(bad)==And(span(i,n),span(j,n)))
arr=Array('cells',IntSort(),IntSort())
def swap(a,fault=False):
    b.need('let tmp = arrayGetUnchecked(this.rawptr, start + index1)','start + index1, arrayGetUnchecked(this.rawptr, start + index2)','start + index2, tmp')
    tmp=changed(a[i],a[j]) if fault else a[i]
    return If(i==j,a,Store(Store(a,i,a[j]),j,tmp))
b.prove('swap_involution','two swaps restore every array cell','save second value as temporary',
        And(span(i,n),span(j,n)),swap(swap(arr,True))[p]==arr[p])
b=Body(A,1059)
right=b.e('this.len - mid',('-','+'),mid=i,**{'this.len':n})
b.prove('split_views','left and right views form an exact partition','add midpoint to right length',
        Not(b.e('mid < 0 || this.len < mid',mid=i,**{'this.len':n})),And(right>=0,i+right==n))
b=Body(A,53)
b.need('UInt64(-(step + 1)) + 1','if (step < 0)')
mag=If(i<0,-(i+1)+changed(1,0),i)
b.prove('clone_stride','magnitude handles Int64 minimum without signed negation overflow','lose final unsigned increment',
        And(i>=-2**63,i<=I64,i!=0),And(mag>0,mag<=2**63,Implies(i<0,And(-(i+1)<=I64,mag+i==0))))
b=Body(A,1156)
length=b.e('(len - 1) / count + 1',('len - 1','len'),len=n,count=k)
last=b.e('(newSize - 1) * count',newSize=length,count=k)
b.prove('step_ceiling','last sampled index fits and next would cross end','divide unadjusted length',
        And(n>0,k>0),And(span(last,n),last+k>=n))

b=Body(R,42)
ret=re.findall(r'return (start [<>]=? end)',b.text)
tests=[b.e(e,('>=','>') if u==2 else None,start=i,end=j) for u,e in enumerate(ret)]
empty=If(closed,If(k>0,*tests[:2]),If(k>0,*tests[2:]))
b.prove('range_direction','emptiness follows signed orientation and endpoint policy','include equal open endpoints',
        k!=0,Not(empty)==Or(And(i==j,closed),And(i<j,k>0),And(i>j,k<0)))
b=Body(R,62).need('if (rem != 0)','end.next(-rem)','end.next(rem)','end.next(-step)')
dist=If(k>0,j-i,i-j)
stride=If(k>0,k,-k)
rem=dist%stride
last=If(rem!=0,j+If(k>0,changed(-rem,rem),rem),If(closed,j,j-k))
gap=If(k>0,j-last,last-j)
b.prove('range_remainder','nondivisible endpoint rounds inward by less than one stride','invert ascending correction',
        And(k!=0,dist>0,rem!=0),And(gap>0,gap<stride,gap<=dist))
endpt=If(closed,j,j+changed(-k,k))
b.prove('range_exact','aligned open ranges drop precisely one step','step outward on open end',
        And(k!=0,dist>=stride),If(closed,endpt==j,endpt+k==j))
b=Body(R,106).need('if (hasNext) { cur = cur.next(_step) }','return Some<T>(res)')
more=b.e('res != _last',('!=','=='),res=i,_last=j)
b.prove('range_stop','last item is emitted exactly once and never advanced past','invert continuation',
        And(k!=0,q>=0,j==i+q*k),more==(q>0))
nxt=i+b.branch('cur.next(_step)',k,-k)
b.prove('range_rank','reachable next step is monotone and drops remaining step count by one','reverse iterator stride',
        And(k!=0,q>0,j==i+q*k),And(j==nxt+(q-1)*k,If(k>0,And(i<nxt,nxt<=j),And(i>nxt,nxt>=j))))

# Independent completeness and machine-width obligations for the hot paths.
b=Body(S,4102)
exact=constants(S,r'const (SWAR_EXACT_LEN): Int64 = (\d+)')['SWAR_EXACT_LEN']
offsets=[0,b.e('patLen / 3',patLen=k),b.e('(patLen * 2) / 3',('2','1'),patLen=k),b.e('patLen - 1',patLen=k)]
b.prove('index_probe_complete','four equality probes cover every byte of a short needle',
        'duplicate first interior probe',And(k>=2,k<=exact,span(i,k)),Or(*[i==offset for offset in offsets]))
b=Body('core/char_extension',295)
need=IntVal(-1)
for limit,width0 in reversed(re.findall(r'if \(ch <= (\w+)\) \{ (\d+) \}',b.text)):
    need=If(ULE(rune,U[limit]),int(width0),need)
over=b.e('index > arrSize || lengthOfCharBytes > arrSize - index',('arrSize -','arrSize +'),
         index=i,arrSize=n,lengthOfCharBytes=need)
b.prove('encode_capacity','capacity guard covers every write by a valid scalar encoder','add offset to remaining space',
        And(scalar,n>=0,i>=0,Not(over),span(j,width)),span(i+j,n))
b=Body(A,558)
lo=b.e('i + 1',('1','2'),i=i)
hi=b.e('j - 1',j=j)
b.prove('reverse_step','inward swaps retain reflection axis and decrease unswapped length','skip left element',
        And(i>=s,j<n+s,i<j,i+j==2*s+n-1),And(lo+hi==2*s+n-1,hi-lo<j-i,hi>=lo-1))
b=Body(A,666)
change=b.e('range.isClosed && range.hasEnd',('&&','||'),**{'range.isClosed':closed,'range.hasEnd':present})
delta=If(k>0,1,-1)
end=If(present,j,n)+If(change,delta,0)
b.prove('normalize','endpoint adjustment follows stride direction only for explicit closed endpoints',
        'adjust omitted or open end',And(n>=0,k!=0,j>=0,j<=n,n<I64),
        If(present,If(closed,end-delta==j,end==j),end==n))
b=Body(A,653)
legal=b.e('0 <= start_ && start_ <= end_ && end_ <= this.len',('start_ <=','start_ <'),
          start_=i,end_=j,**{'this.len':n})
b.prove('empty_view','legal empty views exist exactly at all insertion points','require positive-length slice',
        And(n>=0,i==j),legal==And(i>=0,i<=n))
b=Body(R,24)
stride64=BitVec('stride64',64)
# The unsigned magnitude of Int64.Min survives wrapping negation.
nonzero=Not(b.e('step == 0',('== 0','== 1'),step=stride64))
b.prove('range_divisor','constructor excludes zero unsigned stride even after wrapping absolute value',
        'reject unit stride instead of zero',nonzero,If(stride64<0,-stride64,stride64)!=0)
