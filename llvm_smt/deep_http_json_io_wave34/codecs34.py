"""Byte classifiers, bit packing and loop invariants for four input grammars."""
from core import *

base='base64/base64_string'
hexfile='hex/hex_string'
url='url/url_util'

def table(file,name):
    b=Body(file,name)
    b.need('Array<UInt8>(256','return table')
    rows=re.findall(r"for \(b in Int64\(b'(.)'\)\.\.=Int64\(b'(.)'\)\) \{ table\[b\] = UInt8\(b - Int64\(b'(.)'\)(?: \+ (\d+))?\)",b.code)
    if len(rows)!=3: raise ValueError(b.key)
    specials=re.findall(r"table\[Int64\(b'(.*?)'\)\] = (\w+)",b.code)
    default,=b.rx(r'repeat: (\w+)\)')
    def val(token):
        if token.startswith('HEX'): token=re.search(token+r': UInt8 = (\w+)',source(file))[1]
        return uint(token)
    def decode(c,m=False):
        v=bv(val(default),8)
        for start,end,zero,offset in rows:
            v=If(And(UGE(c,ord(start)),ULE(c,ord(end)-int(m))),c-ord(zero)+int(offset or 0),v)
        for k,x in specials: v=If(c==ord(ast.literal_eval("'"+k+"'")),bv(val(x),8),v)
        return v
    return b,decode

def models():
    base64()
    hexcodec()
    query()

def base64():
    b,decode=table(base,'buildBase64DecodeTable')
    alphabet=re.search('BASE64_ENCODE_CHARS = "(.*?)"',source(base))[1][:-1]
    ch=BitVec('char',8)
    def inverse(m):
        v=decode(ch,m)
        return And((v!=255)==member(ch,*map(ord,alphabet)),*[Implies(ch==ord(c),v==i) for i,c in enumerate(alphabet)])
    b.check('base64_alphabet_inverse',True,inverse,'lose upper endpoints')
    enc=Body(base,'toBase64')
    div=enc.num('let numberTriplets = n / #')
    mult=enc.num('let rem = n - numberTriplets * #')
    extra,width=enc.nums('numberTriplets + # } let toBase64Text = Array<Byte>(groups * #,')
    step,outstep=enc.nums('index += # order += #')
    n,i,j,r=Ints('size triplet offset rem')
    groups=n/div+If(n-n/div*mult==0,0,extra)
    enc.check('base64_minimal_output',between(n,1,MAX//4*3),lambda m:
        And((groups-int(m))*3>=n,(groups-1)*3<n,groups*width<=MAX),'omit last group')
    enc.check('base64_triplet_frontier',And(i>=0,n>0,i<n/div),lambda m:
        And(i*step+step<=n,i*outstep+outstep<=groups*width,(i*step+step)*4==(i*outstep+outstep-int(m))*3),'advance output by three')
    blocks=enc.code.split('if (rem == 1) {')
    one,two=blocks[1].split('} else if (rem == 2) {')
    enc.check('base64_tail_padding_count',between(r,0,2),lambda m:
        If(r==1,one.count("= b'='")-int(m),If(r==2,two.count("= b'='"),0))==(3-r)%3,'drop final equals sign')
    x,y,z=BitVecs('first second third',8)
    def sextets(block):
        return [expr(s,s1=x,s2=y,s3=z,last=x) for s in re.findall(r'= alphabet\[(.*?)\]',block)]
    digits=sextets(blocks[0])
    def triplet(m):
        values=digits.copy()
        if m: values[2]=values[2]&60
        return And(*[ULT(v,64) for v in values],Concat(*[low(v,6) for v in values])==Concat(x,y,z))
    enc.check('base64_triplet_bit_order',True,triplet,'erase third-byte contribution')
    a1,a2=sextets(one),sextets(two)
    enc.check('base64_tail_canonical_bits',True,lambda m:And(
        Concat(low(a1[0],6),low(a1[1],6))==Concat(x,bv(0,4)),
        Concat(low(a2[0],6),low(a2[1],6),low(a2[2]>>int(m),6))==Concat(x,y,bv(0,2)),
        *[ULT(v,64) for v in a1+a2]),'shift final sextet once more')
    b=Body(base,'fromBase64')
    align=b.num('if ((n & #) != 0)')
    last=b.num('let lastBlock = n - #')
    first=b.num('((t0 | t1) & #)')
    double=b.num('((t1 & #) != 0)')
    single=b.num('((t2 & #) != 0)')
    full=b.num('((t2 | t3) & #)')
    shift,scale=b.nums('Array<UInt8>((n >> #) * # - padding')
    stride,writes=b.nums('i += # outIdx += #')
    nb=BitVec('encoded_size',64)
    b.check('base64_quartet_alignment',nb>0,lambda m:
        ((nb&(align-int(m)))==0)==And(nb>=last,URem(nb,4)==0),'ignore low alignment bit')
    d=BitVecs('d0 d1 d2 d3',8)
    t0,t1,t2,t3=d
    mask=b.num('((d0 | d1 | d2 | d3) & #)')
    b.check('base64_interior_sextets',True,lambda m:
        (((t0|t1|t2|(0 if m else t3))&mask)==0)==And(*[ULT(x,64) for x in d]),'skip fourth sextet validation')
    b.need("if (c3 == b'=')","if (c2 == b'=')",'padding = 2','padding = 1')
    c2,c3=BitVecs('c2 c3',8)
    def accepts(m):
        a,b2=decode(c2),decode(c3)
        implemented=And(((t0|t1)&first)==0,If(c3==61,If(c2==61,(t1&double)==0,
            (a&(single-int(m)))==0),((a|b2)&full)==0))
        canonical=And(ULT(t0,64),ULT(t1,64),Or(And(c2==61,c3==61,low(t1,4)==0),
            And(ULT(a,64),c3==61,low(a,2)==0),And(ULT(a,64),ULT(b2,64))))
        return implemented==canonical
    b.check('base64_padding_grammar',True,accepts,'accept one dirty pad bit')
    loops= re.findall(r'output\[outIdx.*?\] = ([^{}]*?)(?= output| i \+=| if \(| \})',b.code)
    if len(loops)!=6: raise ValueError(loops)
    def unpack(v,tail=False):
        env=dict(zip(('t0','t1','t2','t3') if tail else ('d0','d1','d2','d3'),v))
        return [expr(s,**env) for s in (loops[3:] if tail else loops[:3])]
    b.check('base64_quartet_roundtrip',True,lambda m:
        Concat(*unpack([digits[0],digits[1],digits[2],digits[3]>>int(m)]))==Concat(x,y,z),'discard low payload bit')
    b.check('base64_partial_roundtrip',True,lambda m:And(
        unpack(a1+[bv(0,8)]*2,True)[0]==x,
        Concat(unpack(a2+[bv(0,8)],True)[0],bv(0,8) if m else unpack(a2+[bv(0,8)],True)[1])==Concat(x,y)),
        'omit second decoded tail byte')
    pad=Int('padding')
    capacity=(n/(1<<shift))*scale-pad
    b.check('base64_quartet_loop_bound',And(n>=4,n%4==0,between(pad,0,2),i>=0,i*stride<n-last),lambda m:
        And(i*stride+4<=n-last,i*writes+writes+int(m)<capacity),'advance extra byte before tail')
    b.need('if (padding < 2)','output[outIdx + 1]','if (padding == 0)','output[outIdx + 2]')
    b.check('base64_decode_exact_fill',And(n>=4,n%4==0,between(pad,0,2)),lambda m:
        (n-last)/stride*writes+1+If(pad<2+int(m),1,0)+If(pad==0,1,0)==capacity,'write two bytes with double padding')

def hexcodec():
    b,decode=table(hexfile,'buildHexDecodeTable')
    c=BitVec('char',8)
    white=[9,10,13,32]
    b.check('hex_whitespace_partition',True,lambda m:
        And((decode(c,m)==254)==member(c,*white),(decode(c,m)==255)==
            Not(member(c,*white,*map(ord,'0123456789abcdefABCDEF')))),'truncate valid ranges')
    enc=Body(hexfile,'encode')
    factor=enc.num('Array<UInt8>(chrLen * #,')
    shift,mask,step=enc.nums('digits[Int64(b >> #)] chs[index + 1] = digits[Int64(b & #)] index += #')
    i,n,o,k=Ints('i n output digits')
    enc.check('hex_output_exact_cover',And(n>0,n<=MAX//2,between(i,0,n-1)),lambda m:
        And(i*step+1<n*factor,(i*step+2==(i+1)*(step+int(m))),n*factor<=MAX),'increment by three')
    b=Body(hexfile,'decodeHexBytes')
    sh=b.num('Array<UInt8>(n >> #,')
    g=b.num('while (i + # < n)')
    delta,stride=b.nums('outIdx += # i += #')
    b.check('hex_unrolled_frontier',And(i==o*2,o>=0,i+g<n),lambda m:
        And(o+delta<=n/(1<<sh),2*(o+delta)==i+stride-int(m)),'consume seven for four bytes')
    ds=BitVecs('d0 d1 d2 d3 d4 d5 d6 d7',8)
    cond,limit=b.rx(r'if \(\((d0 .*?)\) >= (\d+)u8\)')
    b.check('hex_batch_classification',True,lambda m:
        ULT(expr(cond,**dict(zip(cond.split(' | '),ds[:-1]+[bv(0,8) if m else ds[-1]]))),int(limit))==
        And(*[ULT(d,16) for d in ds]),'omit last lane')
    b.need('while (i + 1 < n)','(d0 | d1) & 0xF0u8','outIdx++ i += 2','if (i == n)','Some(out)')
    b.check('hex_fast_exit_no_slack',And(i>=0,i==o*2,i+1<n),lambda m:
        And(o+1<=n/(1<<sh),Implies(i+2==n,o+1+int(m)==n/(1<<sh))),'increment output twice')
    h=Bool('pending')
    b.need('if (d < 16u8)','if (!haveHigh)','high = d haveHigh = true','out[outIdx] = (high << 4) | d outIdx++ haveHigh = false','else if (d != HEX_WHITESPACE)','if (haveHigh || outIdx == 0)')
    p=And(between(i,0,n-1),o>=0,k==2*o+If(h,1,0),k<=i)
    def digit(m):
        valid=ULT(c,16)
        out=o+If(And(h,Or(valid,m)),1,0)
        pending=If(valid,Not(h),h)
        return And(2*out+If(pending,1,0)==k+If(valid,1,0),out<=n/(1<<sh))
    b.check('hex_scalar_pending_parity',And(p,Or(c==254,ULT(c,16))),digit,'emit high nibble on whitespace')
    b.check('hex_finish_even_nonempty',And(k==2*o+If(h,1,0),o>=0),lambda m:
        Not(Or(And(h,Not(m)),o==0))==And(k>0,k%2==0),'ignore pending nibble')
    join=b.num('out[outIdx] = (high << #) | d')
    enc.check('hex_nibble_roundtrip',True,lambda m:
        ((LShR(c,shift)<<join)|(c&(mask-int(m))))==c,'truncate low nibble')

def query():
    b,decode=table(url,'buildUrlHexDecodeTable')
    ch=BitVec('ch',8)
    alpha='0123456789ABCDEFabcdef'
    b.check('percent_case_equivalence',True,lambda m:And(
        (decode(ch,m)!=255)==member(ch,*map(ord,alpha)),
        *[Implies(ch==ord(x),decode(ch,m)==int(x,16)) for x in alpha]),'exclude last digit')
    b=Body(url,'decode')
    i,o,n,k,w=Ints('source target length offset width')
    q=Bool('query')
    p=And(between(o,0,i),i<n,n<=MAX-2)
    b.need("if (b == b'%' || (isQuery && b == b'+'))","if (b == b'%')")
    guard=b.num('if (idx + # >= n)')
    mask=b.num('((h1 | h2) & #)')
    shift=b.num('let decodedByte = (h1 << #) | h2')
    advance=b.num('out[outIdx] = decodedByte outIdx++ idx += #')
    b.check('percent_complete_triplet',p,lambda m:
        (i+guard-int(m)<n)==(n-i>=3),'allow two-byte escape')
    b.check('percent_cursor_contraction',And(p,i+guard<n),lambda m:
        And(o+1<=n,i+advance<=n,(i+advance-int(m))-(o+1)==i-o+2),'advance only two')
    a,c=BitVecs('hex1 hex2',8)
    b.check('percent_pair_acceptance',True,lambda m:
        (((decode(a)|(0 if m else decode(c)))&mask)==0)==And(member(a,*map(ord,alpha)),member(c,*map(ord,alpha))),'omit low hex validation')
    b.need("else if (isQuery && b == b'+')","out[outIdx] = b' '","else if (b < 0x80u8)","out[outIdx] = b",'Rune.fromUtf8(raw, idx)','while (k < width)','out[outIdx + k] = raw[idx + k]','outIdx += width idx += width')
    b.check('query_plus_conversion',And(ULT(ch,128),ch!=37),lambda m:
        (If(And(Or(q,m),ch==43),bv(32,8),ch)!=ch)==And(q,ch==43),'convert plus outside queries')
    b.check('url_rune_copy_invariant',And(p,between(w,2,4),i+w<=n,between(k,0,w-1)),lambda m:
        And(o+k<n,o+w+int(m)<=i+w,i+w-(o+w+int(m))==i-o),'advance output one extra')
    enc=Body(url,'encodeEscapedBytes')
    cap=enc.num('Array<Byte>(raw.size * #,')
    off,lo,step=enc.nums('HEX_BYTE_ARR[Int64(byte >> #)] buf[idx + 2] = HEX_BYTE_ARR[Int64(byte & #)] idx += #')
    enc.check('url_escape_capacity',And(i>=0,i<n,between(o,i,3*i),n<=MAX//3),lambda m:
        And(o+step+int(m)<=cap*n,o+step<=3*(i+1)),'allocate fourth escape byte')
    enc.check('url_escape_reassembly',True,lambda m:
        ((LShR(ch,off)<<shift)|(ch&(lo-int(m))))==ch,'lose low bit')
    b=Body('url/form','Form.init',56).need("b == b'=' && eqPos < 0","eqPos = segEnd","if (eqPos < 0) { segEnd } else { eqPos }","raw[pos..keyEnd]","raw[eqPos + 1..segEnd]","pos = segEnd + 1")
    b.check('query_key_value_partition',And(i>=0,between(k,i,n-1)),lambda m:
        And(k-i+(n-(k+1-int(m)))+1==n-i,k+1<=n),'include equals in value')
    b=Body('url/form','toEncodeString')
    delim=b.num('var capacity = count * #')
    b.need('key.size * values.size * 3','values[i].size * 3',"if (pos != 0) { buf[pos] = b'&' pos++ }","buf[pos] = b'='","writeFormPart(buf, pos + 1")
    b.check('query_serialization_budget',And(k>=1,n>=0,between(o,n,3*n),2*k+3*n<=MAX),lambda m:
        o+k+(k-1)<=k*(delim-int(m))+3*n,'reserve one delimiter per item')
