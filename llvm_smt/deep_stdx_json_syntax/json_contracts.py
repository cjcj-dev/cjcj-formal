from core import *
J='encoding/json/'
N=J+'native.cj'
W=J+'write_buffer.cj'
C=J+'native/json_string_escape.c'
T=J+'native/json_tape.c'
P=J+'json_tape.cj'
R=J+'stream/json_reader.cj'
S=J+'stream/string_serialize.cj'
B=r"('(?:\\.|[^'\\])')"

def escapes():
    x=BitVec('octet',8)
    html=Bool('html')
    short=Fn(S,'newEscapeTable','repeat: 0')
    pairs=[(char(a),char(b)) for a,b in re.findall(r"escapeTable\[Int64\(b"+B+r"\)\] = b"+B,short)]
    code=table(x,pairs,0)
    esc=Fn(S,'buildEscapeCodes','escapeTable[i] == 0','if (htmlSafe)','table[127]',"table[Int64(b'\"')]")
    extras=rx(r'for \(b in "(.+?)"',esc).encode()
    ctrl=num(r'0\.\.(\d+)',esc)
    stream=If(Or(x==127,And(html,either(x,extras)),And(ULT(x,ctrl),code==0)),bv(117),code)
    native=Fn(C,'CJ_JSON_ReplaceEscapeChar',"htmlSafe && b == '&'","hex[b >> 4]","hex[b & 15]","*out++ = code;")
    arr=rx(r'ESCAPE_CODES\[256\] = \{(.*?)\};',source(C)[0])
    entries=list(enumerate(map(char,re.findall(B,arr.split('[')[0]))))
    entries.extend((char(k) if k.startswith("'") else int(k),char(v)) for k,v in re.findall(r"\[("+B[1:-1]+r"|\d+)\] = "+B,arr))
    raw=If(And(html,x==38),bv(117),table(x,entries,0))
    y=BitVec('other',8)
    short.prove('json_short_injective',And(code!=0,x!=y),code!=table(y,pairs,0),
                If(x==10,bv(114),code)!=table(y,pairs,0),'short escapes have unique codes','alias newline to carriage return')
    spec=Or(ULT(x,32),either(x,[34,92,127]),And(html,either(x,b"<>&='")))
    esc.prove('json_stream_escape_domain',True,(stream!=0)==spec,(code!=0)==spec,
              'all controls and configured HTML characters escaped','use only short table')
    issue('html_modes',html,x==60,stream!=raw,byte=x,native=raw,stream=stream)
    budget=Fn(W,'escapeLengths','lengths[i] = 5','lengths[127] = 5',"lengths[Int64(b'&')] = 5",'lengths[Int64(b)] = 1')
    chars=[char(c) for c in re.findall(B,rx(r'for \(b in \[(.*?)\]',budget))]
    extra=If(either(x,chars),1,If(Or(ULT(x,32),x==127,And(html,x==38)),5,0))
    emitted=If(raw==0,1,If(raw==117,6,2))
    budget.prove('json_escape_budget',True,extra+1==emitted,extra+1==If(raw==117,5,emitted),
                 'precomputed extra bytes equal native output growth','drop one unicode digit')
    run=Int('run')
    inline=num(r'INLINE_BYTES = (\d+)',native)
    need(native,'i - start < INLINE_BYTES','i - start > INLINE_BYTES','i - start - INLINE_BYTES')
    native.prove('json_escape_runs',run>=0,If(run<inline,run,inline)+If(run>inline,run-inline,0)==run,
                 If(run<inline,run,inline)+If(run>inline,run-inline+1,0)==run,
                 'inline prefix and bulk copy partition clean run','overlap bulk copy')
    count=Fn(C,'CJ_JSON_StringEscapeCharNumGet','if (escapeCharacters > INT64_MAX - add)','return -1;')
    v=Int('extra')
    limit=2**63-1
    count.prove('json_escape_overflow',And(v>=0,v<=limit), (v<=limit-extra)==(v+extra<2**63),
                (v<limit-extra)==(v+extra<2**63),'count rejects precisely overflowing sums','reject exact fit')
    Fn(W,'appendQuoted','htmlSafe!: Bool = true','countJsonEscapeBytes(raw, htmlSafe)',
       'CJ_JSON_ReplaceEscapeChar(input.pointer, raw.size, output.pointer + _size, htmlSafe)')
    for fn,key in [('jsonWriteWithoutFormat','strKey'),('jsonWriteObject','key')]:
        heap='appendQuoted(' if fn=='jsonWriteWithoutFormat' else 'appendEscape('
        normal=Fn(W,fn,heap+key+')','htmlSafe: htmlSafe',which=-1)
        local=Fn(W,fn,'appendEscape('+key+', htmlSafe: htmlSafe)',which=1 if fn=='jsonWriteWithoutFormat' else 0)
        Fn(W,'appendEscape','htmlSafe!: Bool = true',which=0)
        normal_key=substitute(raw,(html,BoolVal(True)))
        issue('html_key_'+fn,Not(html),x==38,normal_key!=raw,byte=x,key_code=normal_key,value=raw)
    hi,lo=BitVecs('hi lo',32)
    for path,tag in [(N,'dom'),(R,'stream')]:
        for label,var,base in [('High',hi,0xd800),('Low',lo,0xdc00)]:
            fn=Fn(path,'is'+label+'Surrogate','num >=','&& num <=')
            l,h=[int(c,16) for c in re.findall(r'0x(\w{4})u32',fn)]
            fn.prove(tag+'_'+label.lower()+'_surrogate',True,between(var,l,h)==(LShR(var,10)==base>>10),
                     between(var,l,h+1)==(LShR(var,10)==base>>10),'surrogate range equals ten-bit payload prefix','extend upper limit')
    for path,idx,label,encoder in [(N,0,'dom',raw),(N,1,'local',raw),(R,0,'stream',stream)]:
        fn=Fn(path,'handleEscape','!isHighSurrogate(rawNum1) || !isLowSurrogate(rawNum2)',which=idx)
        inv=[(char(a),char(b)) for a,b in re.findall(r'case b?'+B+r' => .*?\(b'+B+r'\)',fn)]
        def decode(c,mask):
            return If(c==0,x,If(c==117,(LShR(x,4)<<4)|(x&mask),table(c,inv)))
        fn.prove(label+'_escape_inverse',True,decode(encoder,15)==x,decode(encoder,7)==x,
                 'byte transducer left inverse with UTF-8 clean runs copied','truncate unicode low nibble')
        pair=And(between(hi,0xd800,0xdbff),between(lo,0xdc00,0xdfff))
        masks=[int(t,0) for t in re.findall(r'rawNum[12] & (0[xb][0-9A-F]+)',fn)]
        shift=num(r'<< (\d+)\) \|',fn)
        base=num(r'\+ (0x\w{5})',fn)
        def cp(s):
            return (((hi&masks[0])<<s)|(lo&masks[1]))+base
        scalar=(hi-0xd800)*1024+(lo-0xdc00)+65536
        fn.prove(label+'_pair_scalar',pair,And(cp(shift)==scalar,between(cp(shift),65536,0x10ffff)),cp(shift-1)==scalar,
                 'surrogate decode is radix 1024 in supplementary range','overlap payload bits')
    fn=Fn(N,'readHexU16','getNextHexNum(parser)')
    digits=BitVecs('a b c d',32)
    shifts=list(map(int,re.findall(r'<< (\d+)',fn)))+[0]
    assembled=functools.reduce(lambda a,b:a|b,[d<<s for d,s in zip(digits,shifts)])
    target=Concat(*[Extract(3,0,d) for d in digits])
    fn.prove('json_u16_pack',And(*[ULT(d,16) for d in digits]),assembled==ZeroExt(16,target),
             (assembled|digits[3]<<4)==ZeroExt(16,target),'hex unit preserves four nibble order','duplicate final nibble into previous slot')
    point=BitVec('scalar',32)
    for path,name,tag in [(N,'appendUtf8CodePoint','dom'),(R,'charToByteArr','stream')]:
        fn=Fn(path,name)
        env={k:int(v,0) for k,v in re.findall(r'const (\w+): UInt32 = (\w+)',source(S)[0])}
        env.update(cp=point,ch=point)
        pieces=re.findall(r'(?:add|append)\(UInt8\((.*)\)\)',fn)
        limits=[env[t] if t in env else int(t,0) for t in re.findall(r'(?:cp|ch) <= (\w+?)(?:u32)?\)',fn)]
        for k in [2,3,4]:
            seq=pieces[k*(k-1)//2:k*(k+1)//2]
            octets=[Extract(7,0,bits(e,env)) for e in seq]
            pre=And(UGT(point,limits[k-2]),ULE(point,(limits+[0x10ffff])[k-1]),Not(between(point,0xd800,0xdfff)))
            joined=Concat(Extract(6-k,0,octets[0]),*[Extract(5,0,v) for v in octets[1:]])
            head=[0,0,0xc0,0xe0,0xf0][k]
            valid=And((octets[0]&(256-(1<<(7-k))))==head,*[(v&192)==128 for v in octets[1:]])
            fn.prove(f'{tag}_utf8_{k}',pre,And(valid,ZeroExt(32-joined.size(),joined)==point),
                     ZeroExt(32-joined.size(),joined&~32)==point,'UTF-8 prefixes and payload reconstruct scalar','drop continuation payload bit 5')

def grammar():
    x,y=BitVecs('current next',8)
    n,i,j,d=Ints('size cursor after depth')
    digit=between(x,48,57)
    for w,tag in enumerate(['dom','local']):
        def get(name,*checks):return Fn(N,name,*checks,which=w)
        fn=get('requireCurrentByte','parser.offset >= parser.size','throw JsonException','parser.data[parser.offset]')
        fn.prove(tag+'_read_guard',And(i>=0,n>=0), (i<n)==(n-i>=1),(i<=n)==(n-i>=1),'current byte exists precisely with positive remainder','permit EOF read')
        fn=get('skipWhiteSpace','tmp ==','++')
        ws=[char(c) for c in re.findall('tmp == b'+B,fn)]
        fn.prove(tag+'_whitespace',And(i>=0,i<n),If(either(x,ws),i+1,i)==i+If(either(x,[32,9,10,13]),1,0),
                 If(ULE(x,32),i+1,i)==i+If(either(x,[32,9,10,13]),1,0),'skip exactly JSON whitespace and preserve other controls','skip all controls')
        fn=get('parseString','skipWhiteSpace(parser)','throw JsonException')
        delta=num(r'skipWhiteSpace\(parser\).*?parser.size - (\d+)',fn)
        fn.prove(tag+'_trailing',And(n>0,i>0,i<=j,j<=n),(j>n-delta)==(j==n),(j>=n-delta)==(j==n),
                 'post-whitespace acceptance iff entire input consumed','allow one trailing byte')
        fn=get('parseJson','start >= b\'0\'','case _ => throw')
        cases=[char(c) for c in re.findall('start == b'+B,fn)]
        heads=Or(digit,either(x,b'[{ntf"-'))
        fn.prove(tag+'_dispatch',True,Or(digit,either(x,cases))==heads,Or(digit,either(x,cases[:-1]))==heads,
                 'exhaustive JSON value starter dispatch','drop minus branch')
        fn=get('parseNestedJsonKind','parser.depth++','parser.depth > MAX_JSON_PARSE_DEPTH','finally { parser.depth--')
        lim=const(N,'MAX_JSON_PARSE_DEPTH')
        fn.prove(tag+'_nest_rank',And(d>=0,d<=lim),And((d+1<=lim)==(d<100),Implies(d+1<=lim,lim-d-1<lim-d)),
                 (d+1<lim)==(d<100),'push decreases nonnegative depth budget up to 100','reject last permitted level')
        fn.prove(tag+'_nested_finally',And(d>=0,d<lim,j==d+1),j-1==d,j==d,
                 'normal or exceptional child unwind restores parent depth','remove finally decrement')
        for kind,close in [('Array',93),('Object',125)]:
            fn=get('parseJson'+kind,'if (first) { first = false } else if', 'parseJson(parser)')
            stop,sep=[char(c) for c in re.findall(r'requireCurrentByte\(parser\) [!=]= b'+B,fn)[:2]]
            first=Bool('first')
            # Close, parse member, or require separator before next member.
            trans=If(x==stop,0,If(first,1,If(x==sep,2,-1)))
            expect=If(x==close,0,If(first,1,If(x==44,2,-1)))
            fn.prove(tag+'_'+kind.lower()+'_separator',True,trans==expect,If(x==stop,0,If(first,1,2))==expect,
                     'entry state selects close, first item, comma or error','skip comma validation')
        for word in ['null','true','false']:
            fn=get('parseJson'+word.title(),'throw JsonException')
            slow=[char(c) for c in re.findall(r'requireCurrentByte\(parser\) != b'+B,fn)]
            bs=[BitVec('lit'+str(t),8) for t in range(len(word))]
            fast=[(int(k or 0),ord(v)) for k,v in re.findall(r"data\[off(?: \+ (\d))?\] == b'(.)'",fn)]
            consumed=fn.count('parser.offset++')
            valid=And(n>=len(word),Concat(*bs)==int.from_bytes(word.encode(),'big'))
            def accept(seq):
                return And(n>=consumed,*[bs[k]==v for k,v in seq])
            checks=[accept(list(enumerate(slow)))==valid]
            if fast:checks.append(accept(fast)==valid)
            fn.prove(tag+'_literal_'+word,n>=0,And(*checks),accept(list(enumerate(slow[:-1])))==valid,
                     'literal recognition rejects every truncation and substitution','omit last check')
        fn=get('parseSign','parser.offset < parser.size','parser.offset++')
        sign=char(rx('== b'+B,fn))
        fn.prove(tag+'_minus',And(i>=0,i<=n),If(And(i<n,x==sign),i+1,i)==i+If(And(n-i>0,x==45),1,0),
                 If(x==sign,i+1,i)<=n,'optional minus consumes exactly one available byte','consume at EOF')
        fn=get('parseInteger',"nextByte == b'0'","while (isNumber(nextByte))","if (!hasNumber)")
        fn.prove(tag+'_integer_zero',And(digit,between(y,48,57)),If(x==48,1,2)==If(ULT(x,49),1,2),
                 IntVal(2)==If(ULT(x,49),1,2),'decimal integer zero terminates before next digit','allow multi-digit zero prefix')
        fn=get('parseDigit','hasNumber = true','if (!hasNumber)')
        low,high=[char(c) for c in re.findall(r'nextByte [<>]= b'+B,fn)]
        fn.prove(tag+'_digit_run',True,between(x,low,high)==ULE(x-48,9),between(x,low,high+1)==ULE(x-48,9),
                 'mandatory first digit equivalent to unsigned decimal distance','accept colon')
        fn=get('parseDecimal','case Decimal =>','parseDigit(parser)')
        dot=char(rx('!= b'+B,fn))
        decimal=Bool('decimal')
        target=And(x==46,decimal,between(y,48,57))
        fn.prove(tag+'_fraction',True,And(x==dot,decimal,ULE(y-48,9))==target,And(x==dot,decimal)==target,
                 'fraction transition requires decimal mode and digit','allow empty fraction')
        fn=get('parseExponent','parseDigit(parser)','requireCurrentByte(parser)')
        exp=[char(c) for c in re.findall('nextByte != b'+B,fn)]
        signs=[char(c) for c in re.findall('nextByte == b'+B,fn)]
        want=If((x|32)==101,If(Or(y==43,y==45),2,1),0)
        fn.prove(tag+'_exponent',True,If(either(x,exp),1+If(either(y,signs),1,0),0)==want,
                 If(either(x,exp),1+If(y==signs[0],1,0),0)==want,'exponent consumes marker and optional sign before digits','drop second exponent sign')
        fn=get('tryParseJsonIntFast',"<= b'9'",'throw JsonException')
        start=rx(r"if \((\w+) == (?:0u8|b'0') &&",fn)
        zero=(x-48==0) if start=='d0' else x==48
        reject=And(zero,i+1<n,between(y,48,57))
        fn.prove(tag+'_leading_zero',And(i>=0,i<n),reject==And(n-i>=2,x==48,ULE(y-48,9)),
                 And(zero,i+2<n,between(y,48,57))==reject,'second decimal digit after zero is rejected','require third byte before rejecting')
    fn=Fn(N,'checkNumberSystem','case Binary','case Hex')
    ranges=[(char(a),char(b)) for a,b in re.findall('byte >= b'+B+r' &&\s*byte <= b'+B,fn)]
    for k,base in enumerate([2,8,10,16]):
        rs=ranges[k:] if base==16 else ranges[k:k+1]
        valid=Or(ULT(x-48,min(10,base)),And(base==16,ULT((x|32)-97,6)))
        fn.prove('json_radix_'+str(base),True,Or(*[between(x,a,b) for a,b in rs])==valid,
                 Or(*[between(x,a,b-1) for a,b in rs])==valid,'radix predicate equals case-folded digit domain','exclude highest digit')
    fn=Fn(N,'tryParseJsonIntFast','result > MAXABSVAL_I64 / 10u64','negative && result == MAXABSVAL_I64',which=0)
    maxv=const(N,'MAXVAL_I64')
    neg=Bool('negative')
    fn.prove('json_signed_minimum',And(n>=0,n<2**64),Or(n<=maxv,And(neg,n==maxv+1))==(And(If(neg,-n,n)>=-2**63,If(neg,-n,n)<2**63)),
             (n<=maxv)==(n<2**63+If(neg,1,0)),'signed minimum uniquely allowed on negative branch','lose minimum exception')

def tape():
    fn=Fn(T,'ScanDigits','d | (d +','!= 0','pos += 8')
    key,add,mask=[int(c,16) for c in re.findall(r'(0x\w{16})ULL',fn)[:3]]
    w=BitVec('word',64)
    u=w^key
    spec=And(*[between(Extract(i+7,i,w),48,57) for i in range(0,64,8)])
    fn.prove('tape_swar_digits',True,(((u|(u+add))&mask)==0)==spec,
             (((u|(u+add))&(mask>>8))==0)==spec,'eight-byte decimal test including cross-lane carries','ignore final lane')
    fn=Fn(T,'ScanNumber','if (pos == fraction)','if (pos == expStart)','if (e <','e = e * 10')
    n,i,d,e=Ints('length index depth exponent')
    cut=num(r'e < (\d+)',fn)
    fn.prove('tape_exponent_cap',And(e>=0,e<10*cut,d>=0,d<=9),If(e<cut,e*10+d,e)<10*cut,
             If(e<=cut,e*10+d,e)<10*cut,'clamped exponent remains bounded after any digit','update saturated exponent')
    fn=Fn(T,'CJ_JSON_TapeScan','state == AFTER_VALUE && tape->depth == 0','if (tape->depth == 0) { return -1;', '++tape->depth','tape->depth >= TAPE_MAX_DEPTH')
    limit=num(r'#define TAPE_MAX_DEPTH (\d+)',source(T)[0])
    after=Bool('after')
    fn.prove('tape_no_suffix',And(i>=0,i<=n,d>=0),And(i>=n,after,d==0)==And(i==n,after,d==0),
             And(i>=n,after)==And(i==n,after,d==0),'success only at EOF with closed root','accept unfinished containers')
    fn.prove('tape_frame_bound',And(d>=0,d<=limit),(d<limit)==(d+1<=100),(d<=limit)==(d+1<=100),
             'frame push bounded by max depth plus root slot','permit extra frame')
    shape=BitVec('shape',24)
    kind=BitVec('kind',4)
    off=BitVec('offset',32)
    flag=BitVec('escaped',1)
    head=Concat(shape,bv(0,3),flag,kind,off)
    fn=Fn(P,'tapeKind')
    expr=rx(r'\n\s*(\(head.*)',fn)
    expr=expr.splitlines()[0]
    decoded=bits(expr,{'head':head})
    fn.prove('tape_kind_projection',True,decoded==ZeroExt(60,kind),
             bits(expr.replace('32','33'),{'head':head})==ZeroExt(60,kind),'kind independent of offset, escape and shape','shift into flags')
    fn=Fn(P,'tapeOffset','head & TAPE_LOW_HALF')
    m=const(P,'TAPE_LOW_HALF')
    fn.prove('tape_byte_offset',True,(head&m)==ZeroExt(32,off),(head&(m>>1))==ZeroExt(32,off),
             'low half projects offset independently','narrow offset mask')
    fn=Fn(P,'after','>= TAPE_ARRAY','payload(at) & TAPE_LOW_HALF','at + 1')
    split=const(P,'TAPE_ARRAY')
    end=BitVec('subtree_end',32)
    at=BitVec('at',32)
    payload=Concat(off,end)
    want=If(either(kind,[6,7]),end,at+1)
    fn.prove('tape_subtree_skip',ULE(kind,7),If(UGE(kind,split),Extract(31,0,payload),at+1)==want,
             If(UGT(kind,split),end,at+1)==want,'skip full containers but one scalar','treat array as scalar')
    for name,delta in [('TapeElements',0),('TapeMembers',1)]:
        fn=Fn(P,name+'.next','left == 0','left--','cursor = value.following()')
        jump=int(rx(r'let value = JsonTapeValue\(tape, cursor(.*?)\)',fn).replace('+','').strip() or 0)
        fn.prove(name+'_rank',And(i>=0,n>0,d>=1),And(i+jump+d>i,n-1>=0,i+jump+d-i==d+delta),
                 i+jump+1+d-i==d+delta,'iterator consumes entire entry and decreases remaining count','skip extra tape node')

def build():
    escapes()
    grammar()
    tape()
