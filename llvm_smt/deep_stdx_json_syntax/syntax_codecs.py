from core import *

HEX='encoding/hex/hex_string.cj'
B64='encoding/base64/base64_string.cj'
URL='encoding/url/url_util.cj'

def alphabet(path):
    return rx(r'= "([^"]+)".toArray',source(path)[0]).encode()

def decode_table(path,name):
    fn=Fn(path,name,'Array<UInt8>(256, repeat:')
    result={}
    for lo,hi,base,delta in re.findall(r"for \(b in Int64\(b'(.)'\)\.\.=Int64\(b'(.)'\)\) \{\s*table\[b\] = UInt8\(b - Int64\(b'(.)'\)(?: \+ (\d+))?\)",fn):
        result.update((c,c-ord(base)+int(delta or 0)) for c in range(ord(lo),ord(hi)+1))
    for c,n in re.findall(r"table\[Int64\(b'(.)'\)\] = (\d+)u8",fn): result[ord(c)]=int(n)
    if path==HEX:
        for c in re.findall(r"table\[Int64\(b('.*?')\)\] = HEX_WHITESPACE",fn):
            result[char(c)]=const(HEX,'HEX_WHITESPACE')
    return fn,result

def build():
    x,y,z=BitVecs('byte second third',8)
    n,i,o,p=Ints('length index output padding')
    for path,model,name in [(B64,'b64','buildBase64DecodeTable'),(HEX,'hex','buildHexDecodeTable'),(URL,'url','buildUrlHexDecodeTable')]:
        fn,d=decode_table(path,name)
        alph=alphabet(path)
        limit=64 if path==B64 else 16
        # Constant-fold the composition at each table entry, retain a symbolic index.
        lookup=table(x,enumerate(d.get(c,255) for c in alph))
        fn.prove(model+'_alphabet_inverse',ULT(x,limit),lookup==x,
                 table(x,enumerate(d.get(c,255) for c in alph[1:]))==x,
                 'decode of every alphabet index recovers that index','advance alphabet by one slot')
        valid=Or(between(x,48,57),between(x,65,90 if limit==64 else 70),between(x,97,122 if limit==64 else 102),
                 either(x,[43,47]) if limit==64 else False)
        decoded=table(x,d.items())
        fn.prove(model+'_domain',True,ULT(decoded,limit)==valid,ULT(decoded,limit-1)==valid,
                 'table rejects exactly non-alphabet bytes','erase final digit code')
        if path==HEX:
            ws=const(HEX,'HEX_WHITESPACE')
            fn.prove('hex_space_partition',True,(decoded==ws)==either(x,[9,10,13,32]),
                     (decoded==255)==either(x,[9,10,13,32]),'whitespace never collides with invalid or digits','swap sentinel')
        if limit==16:
            enc=Fn(path,'encode' if path==HEX else 'encodeEscapedBytes', 'index += 2' if path==HEX else 'idx += 3')
            dec=Fn(path,'decodeHexBytes' if path==HEX else 'decode')
            hi,lo=re.findall(r'(?:digits|HEX_BYTE_ARR)\[Int64\((.+?)\)\]',enc)
            a,b=[bits(expr,{'byte':x,'b':x}) for expr in (hi,lo)]
            join=rx(r'(?:decodedByte|out\[outIdx\]) = (\(.+?\) \| \w+)',dec)
            def back(a,b):
                return bits(join,dict(d0=a,d1=b,h1=a,h2=b))
            # Apply the table inverse lemma above under its index bounds.
            enc.prove(model+'_octet',True,And(ULT(a,16),ULT(b,16),back(a,b)==x),
                      back(b,a)==x,'high and low nibble projections invert packing','exchange encoded nibbles')
            m=num(r'\& (0xF0)u8',dec)
            ok=And(ULT(x,16),ULT(y,16))
            dec.prove(model+'_pair_guard',True,(((x|y)&m)==0)==ok,(((x&y)&m)==0)==ok,
                      'both table results must be nibbles','replace bitwise union with intersection')
    h=Fn(HEX,'decodeHexBytes','haveHigh = true','haveHigh = false','if (haveHigh || outIdx == 0)','d != HEX_WHITESPACE')
    digits,high=Int('digits'),Bool('pending')
    pre=And(i<n,i>=0,digits>=0,digits<=i,digits==2*o+If(high,1,0),o>=0)
    step=If(high,o+1,o)
    h.prove('hex_pending_parity',pre,2*step+If(high,0,1)==digits+1,
            2*step+If(high,1,0)==digits+1,'pending nibble tracks parity through scalar step','retain pending bit')
    h.prove('hex_scalar_capacity',pre,step<=n/2,o+1<=n/2,'each completed pair fits allocated output','emit incomplete pair')
    done=And(digits>=0,o>=0,digits==2*o+If(high,1,0))
    spec=And(digits>0,digits%2==0)
    h.prove('hex_finish',done,And(Not(high),o!=0)==spec,Not(high)==spec,'nonempty scalar fallback accepts positive even digit count','accept all whitespace')
    block=re.findall(r'out\[outIdx(?: \+ (\d))?\] = (\(d\d << \d\) \| d\d)',h)[:4]
    ds=BitVecs('d0 d1 d2 d3 d4 d5 d6 d7',8)
    env={str(v):v for v in ds}
    packed=Concat(*[bits(e,env) for _,e in sorted(block)])
    ref=Concat(*[Extract(3,0,v) for v in ds])
    h.prove('hex_unroll_order',And(*[ULT(v,16) for v in ds]),packed==ref,RotateLeft(packed,8)==ref,
            'four unrolled pair stores equal scalar order','rotate store offsets')
    stride=num(r'i \+= (\d+)',h)
    out=num(r'outIdx \+= (\d+)',h)
    h.prove('hex_block_stride',And(i==o*2,o>=0,i+7<n),And(i+stride==2*(o+out),o+out<=n/2),
            i+stride-1==2*(o+out),'block consumes exactly twice the output stride','overlap next block')
    e=Fn(B64,'toBase64','rem = n - numberTriplets * 3','if (rem == 0)','numberTriplets + 1')
    f=Fn(B64,'fromBase64','padding = 2','padding = 1','if (padding < 2)','if (padding == 0)')
    den=num(r'numberTriplets = n / (\d+)',e)
    mult=num(r'groups \* (\d+)',e)
    rem=n%den
    groups=n/den+If(rem==0,0,1)
    pads=If(rem==0,0,If(rem==1,2,1))
    shift=num(r'\(n >> (\d+)\)',f)
    ratio=num(r'\(n >> \d+\) \* (\d+)',f)
    size=groups*mult
    e.prove('b64_minimal_blocks',n>0,And(3*groups>=n,3*(groups-1)<n),3*(n/den)>=n,'least number of covering triplets','floor instead of ceiling')
    f.prove('b64_length_inverse',n>=0,size/(1<<shift)*ratio-pads==n,size/(1<<shift)*ratio==n,
            'decode length after canonical padding equals input','omit padding subtraction')
    f.prove('b64_tail_bounds',And(n>0,n%4==0,p>=0,p<=2,o==(n/4-1)*3),
            o+1+If(p<2,1,0)+If(p==0,1,0)==n/4*ratio-p,
            o+1+If(p<=2,1,0)+If(p==0,1,0)==n/4*ratio-p,
            'conditional last stores exactly fill allocation','emit second byte for double pad')
    mask=num(r'n & (\d+)',f)
    length=BitVec('length64',64)
    f.prove('b64_alignment',True,((length&mask)==0)==(URem(length,4)==0),
            ((length&(mask-1))==0)==(URem(length,4)==0),'alignment guard matches divisibility by four','drop low mask bit')
    for label,pattern,valid in [('double',r't1 & (0x\w{2})u8',(x&15)==0),('single',r't2 & (0x\w{2})u8',And(ULT(x,64),(x&3)==0))]:
        m=num(pattern,f)
        f.prove('b64_pad_'+label,ULT(x,64) if label=='double' else True,((x&m)==0)==valid,
                ((x&(m-1))==0)==valid,'canonical zero tail bits and valid sextet','admit low-bit alias')
    sextets=re.findall(r'= alphabet\[(.*)\]',e)
    unpack=re.findall(r'output\[.*?\] = (.*)',f)
    for k,ss in [(1,sextets[4:6]),(2,sextets[6:]),(3,sextets[:4])]:
        u=[bits(a,dict(last=x,s1=x,s2=y,s3=z)) for a in ss]
        env={t+str(j):v for t in 'dt' for j,v in enumerate(u)}
        def restore(formulas):
            return And(*[bits(a,env)==b for a,b in zip(formulas,[x,y,z])])
        fs=unpack[3:3+k] if k<3 else unpack[:3]
        e.prove(f'b64_triplet_{k}',True,And(*[ULT(v,64) for v in u],restore(fs)),restore([fs[0].replace('<< 2','<< 1')]+fs[1:]),
                f'{k}-byte group round trip via bounded sextets','shift first sextet one bit short')
    for fn,label,src,dst in [(e,'encode','index','order'),(f,'decode','i','outIdx')]:
        a,b=[num(r'\b'+w+r' \+= (\d+)',fn) for w in (src,dst)]
        fn.prove('b64_'+label+'_stride',And(i>=0,o>=0,i*b==o*a,i+a<=n),
                 And((i+a)*b==(o+b)*a,o+b<=n/a*b),(i+a)*b==(o+b-1)*a,
                 'group cursor relation and target bounds preserved','short output increment')
    url(x,y,n,i,o)

def url(x,y,n,i,o):
    data=source(URL)[0]
    safe=set(rx(r'UNRESERVED = .*?strToCharSet\("([^"]+)"',data).encode())
    for a,b in re.findall(r"AsciiToBitSet\(r'(.)', r'(.)'\)",data):
        safe.update(range(ord(a),ord(b)+1))
    u=Fn(URL,'isByteInSet','if (c == 0)','if (c < 64)','if (c <= 127)','1 << (c - 64)')
    masks=[bv(sum(1<<(q%64) for q in safe if q//64==j),64) for j in (0,1)]
    def member(c,base):
        m=If(ULT(c,64),masks[0],masks[1])
        return And(c!=0,ULE(c,127),(m & (bv(1,64)<<ZeroExt(56,If(ULT(c,64),c,c-base))))!=0)
    spec=Or(between(x,48,57),between(x,65,90),between(x,97,122),either(x,b'-._~'))
    u.prove('url_rfc3986',True,member(x,64)==spec,member(x,63)==spec,'two-word UNRESERVED mask equals RFC 3986 set','shift upper bank origin')
    for j,name in enumerate(['lowAsciiToBitSet','highAsciiToBitSet']):
        fn=Fn(URL,name,'mask |=','1 <<',which=0)
        k=num(r'- (\d+)',fn) if j else 0
        same=And(between(x,64*j,64*j+63),between(y,64*j,64*j+63),x!=y)
        bit=lambda c:bv(1,64)<<ZeroExt(56,c-k)
        fn.prove('url_'+name,same,bit(x)&bit(y)==0,bit((x&31)+k)&bit((y&31)+k)==0,'distinct ASCII positions have disjoint mask bits','truncate shift count to five bits')
    a,b,c=BitVecs('set1 set2 set3',64)
    fn=Fn(URL,'mergeCharSet','t[0] | i[0], t[1] | i[1]')
    fn.prove('url_mask_union',True,(((a|b)&c)!=0)==Or((a&c)!=0,(b&c)!=0),(((a^b)&c)!=0)==Or((a&c)!=0,(b&c)!=0),
             'membership distributes through mask merge','cancel common bits')
    q=Bool('query')
    enc=Fn(URL,'encodeEscapedBytes',"byte == b' ' && isQuery","buf[idx] = b'+'","buf[idx] = b'%'","idx += 3")
    dec=Fn(URL,'decode',"isQuery && b == b'+'","out[outIdx] = b' '",'idx + 2 >= n','idx += 3')
    space=And(q,x==32)
    pct=And(Not(space),Not(member(x,64)))
    prefix=If(space,bv(43),If(pct,bv(37),x))
    # Apply octet lemma for percent tails. The form mask excludes literal plus.
    def undo(query):
        return If(prefix==37,((LShR(x,4)<<4)|(x&15)),If(And(query,prefix==43),bv(32),prefix))
    enc.prove('url_form_roundtrip',True,undo(q)==x,undo(False)==x,'form space and percent branches preserve every octet','disable plus decoding')
    start=Fn(URL,'firstUrlEscapeIndex',"byte == b'%' || byte > 128 || !isByteInSet")
    escape=Or(space,x==37,UGT(x,128),Not(member(x,64)))
    start.prove('url_first_special',True,escape==Not(spec),Or(space,x==37,UGT(x,128))==Not(spec),
                'first rewritten byte precisely ends unreserved prefix','skip mask lookup')
    t=num(r'raw.size \* (\d+)',enc)
    enc.prove('url_capacity',And(i>=0,i<n,o>=i,o<=3*i),o+If(pct,3,1)<=t*n,
              o+If(pct,3,1)<=(t-1)*n,'worst-case expansion fits on every iteration','allocate two bytes per input')
    dec.prove('url_escape_bounds',And(i>=0,i<n),(i+2<n)==(n-i>=3),(i+2<=n)==(n-i>=3),
              'escape guard guarantees both suffix bytes','allow end index')
    step=num(r'idx \+= (\d+)',dec)
    dec.prove('url_decode_progress',And(o>=0,o<=i,i+2<n),And(o+1<=i+step,n-(i+step)>=0,n-i>n-(i+step)),
              n-i-step-1>=0,'percent decode decreases remaining input without overshoot','skip four bytes')
