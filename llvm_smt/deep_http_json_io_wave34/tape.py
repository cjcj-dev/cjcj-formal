"""Flat tape induction steps and little-endian word scanning."""
from core import *

native='json/native/json_tape.c'
escape='json/native/json_string_escape.c'

def define(name):
    return uint(re.search(r'#define '+name+r' (\w+)',source(native))[1])

def models():
    swar()
    structure()
    numbers()
    traversal()

def first(flags):
    out=IntVal(len(flags))
    for i in reversed(range(len(flags))):
        out=If(flags[i],i,out)
    return out

def swar():
    b=Body(native,'StringStop')
    w=BitVec('word',64)
    flags=[Or(byte(w,i)==34,byte(w,i)==92,ULT(byte(w,i),32)) for i in range(8)]
    ones,highs=b.nums('const uint64_t ones = #; const uint64_t highs = #;')
    q,bs,hit=b.rx(r'uint64_t q = (.*?); uint64_t b = (.*?); uint64_t hit = (.*?);')
    def mask(m,q=q,bs=bs,hit=hit):
        return expr(hit,q=expr(q,w=w,ones=ones),b=expr(bs,w=w,ones=ones),w=w,ones=ones,highs=highs>>int(m))
    b.check('tape_stop_first_lane',True,lambda m:
        first([byte(mask(m),j)!=0 for j in range(8)])==first(flags),'shift lane marker to bit six')
    b.check('tape_stop_safe_skip',True,lambda m:
        (expr(hit,q=expr(q,w=w,ones=ones),b=expr(bs,w=w,ones=ones),w=w,ones=ones,highs=highs & ((1<<56)-1 if m else -1))==0)==Not(Or(flags)),'ignore final byte')
    b=Body(escape,'swar_json_str_stop')
    q,bs,ctrl,hit=b.rx(r'uint64_t q = (.*?); uint64_t b = (.*?); uint64_t ctrl = (.*?); return (.*?);')
    def other(m):
        return expr(hit,q=expr(q,w=w),b=expr(bs,w=w) if not m else expr(q,w=w),ctrl=expr(ctrl,w=w))
    b.check('json_mask_cross_implementation',True,lambda m:other(m)==mask(False),'replace backslash xor by quote xor')
    def earliest(m):
        h=expr(hit,q=expr(q,w=w),b=expr(bs,w=w),ctrl=bv(0) if m else expr(ctrl,w=w))
        exact=bv(0)
        for i,flag in enumerate(flags): exact=exact|If(flag,bv(128<<(8*i)),bv(0))
        return h & -h == exact & -exact
    b.check('json_lowest_marker',True,earliest,'omit controls')
    b=Body(escape,'CJ_JSON_ScanStringStop').need('if ((h0 | h1) != 0)','if (h0 != 0)','__builtin_ctzll(h0) >> 3')
    offset,shift=b.nums('return pos + # + (int64_t)(__builtin_ctzll(h1) >> #)')
    i,j=Ints('first_word_bit second_word_bit')
    b.check('json_two_word_priority',And(between(i,0,64),between(j,0,64),Or(i<64,j<64)),lambda m:
        If(i<64,i/8,offset-int(m)+j/(1<<shift))==If(i==64,(64+j)/8,i/8),'bias second word by seven')
    b=Body(native,'SkipSpace')
    blanks=b.num('w ^= #;')
    b.need('if (w != 0)','__builtin_ctzll(w) >> 3','pos += 8;')
    b.check('json_blank_run',True,lambda m:
        first([byte(w^(blanks+int(m)),i)!=0 for i in range(8)])==
        first([byte(w,i)!=32 for i in range(8)]),'perturb blank broadcast')
    b=Body(native,'ScanString').need('pos = StringStop','pos >= size || data[pos] < 0x20','return -1','return pos;','*flags = TAPE_ESCAPED;')
    step=b.num('pos += #;')
    n=Int('end')
    b.check('json_escape_skip',And(i>=0,i+1<n,n<2**31),lambda m:
        And(i+step-int(m)>i+1,i+step-int(m)<=n),'rescan escaped quote')
    b=Body(native,'ScanDigits')
    dec,add,msb=b.nums('uint64_t d = w ^ #; if (((d | (d + #)) & #) != 0)')
    digits=And(*[And(UGE(byte(w,i),48),ULE(byte(w,i),57)) for i in range(8)])
    d=w^dec
    b.check('json_eight_digits_exact',True,lambda m:
        (((d|(d+(add-int(m))))&msb)==0)==digits,'weaken decimal overflow bias')
    mult,stride=b.nums('d = d * # + (d >> #);')
    b.check('json_decimal_pair_lanes',digits,lambda m:And(*[
        byte(d*mult+LShR(d,stride+int(m)),2*i)==(byte(w,2*i)-48)*10+byte(w,2*i+1)-48 for i in range(4)]),'misalign next decimal digit')
    # Verify second-stage weighting independently for arbitrary pairs 00..99.
    # Each mask picks bytes 0 and 4 of the shifted word. Evaluate the
    # resulting two unsigned products modulo 2^64 with linear integer arithmetic.
    pairs=Ints('a b c d')
    mask1,x,skip,mask2,y,shift=b.nums('d = (((d & #) * #) + (((d >> #) & #) * #)) >> #;')
    if mask1!=mask2 or mask1!=0xff000000ff or skip!=16: raise ValueError("pair selection")
    left,right=pairs[0]+pairs[2]*2**32,pairs[1]+pairs[3]*2**32
    b.check('json_decimal_merge_weights',And(*[between(v,0,99) for v in pairs]),lambda m:
        ((left*x+right*y)%2**64)/(1<<(shift-int(m)))==
        sum(v*100**(3-i) for i,v in enumerate(pairs)),'shift merged products by 31')

def structure():
    b=Body(native,'CJ_JSON_TapeScan')
    maxd=define('TAPE_MAX_DEPTH')
    depth,opens,closes,cap,n=Ints('depth opened closed capacity length')
    obj,end,comma,done,first_item=Bools('object closing_object comma after first')
    b.need('if (tape->length + 2 > tape->capacity)','capacity = tape->capacity * 2','tape->capacity = capacity;','if (tape->length >= sliceEnd)','tape->pos = pos; tape->state = state; return 0;','state == AFTER_VALUE && tape->depth == 0')
    b.check('tape_reserve_key_value',And(cap>=16,between(n,0,cap)),lambda m:
        n+2<=If(n+2-int(m)>cap,2*cap,cap),'reserve one node only')
    slice_size=define('TAPE_SLICE_NODES')
    start=Int('slice_start')
    b.check('tape_slice_overshoot',And(start>=0,n>=start),lambda m:
        Implies(n<start+slice_size+int(m),n+If(obj,2,1)<=start+65537),'check slice strictly after limit')
    balanced=And(opens>=closes,closes>=0,depth==opens-closes,depth<=maxd)
    b.check('tape_eof_balance',balanced,lambda m:
        And(done,depth<=int(m))==And(done,opens==closes),'allow one pending container')
    b.need("if (tape->depth == 0) { return -1; }","if (c == ',')","state = frame->isObject ? EXPECT_KEY : EXPECT_VALUE; continue;", "if (c != (frame->isObject ? '}' : ']')) { return -1; }",'close:','tape->depth--; state = AFTER_VALUE; continue;')
    b.check('tape_after_value_pop',And(balanced,done),lambda m:
        Implies(And(depth>=int(not m),Not(comma),obj==end),And(depth-1>=0,depth-1==opens-(closes+1))),'pop root frame')
    b.need("if (state == EXPECT_FIRST_KEY || state == EXPECT_KEY)","if (c == '}' && state == EXPECT_FIRST_KEY) { goto close; }",'tape->length++;',"data[pos] != ':'","state == EXPECT_FIRST_VALUE && c == ']'",'goto close;')
    # Abstract reachable parser modes. A comma changes first-key/value into required-key/value.
    state=Int('mode')
    value,first_value,first_key,key,after=range(5)
    reachable=And(depth>0,Or(state==after,If(obj,member(state,first_key,key),member(state,first_value,value))))
    def accepts(mode,m=False):
        return Or(And(mode==after,obj==end),And(end,Or(mode==first_key,And(m,mode==key))),And(Not(end),mode==first_value))
    b.check('tape_delimiter_matching',reachable,lambda m:
        accepts(state,m)==And(obj==end,member(state,after,first_key,first_value)),'permit direct close after required key')
    b.check('tape_no_trailing_comma',And(depth>0,state==after),lambda m:
        Not(accepts(If(obj,key,first_value if m else value))),'comma reenters first-value state')
    b.need('if (tape->depth > 0) { frame->count++; }','state = AFTER_VALUE;','if (tape->depth >= TAPE_MAX_DEPTH)','return -1;','frame = &tape->frames[++tape->depth];','frame->count = 0;','state = isObject ? EXPECT_FIRST_KEY : EXPECT_FIRST_VALUE;','tape->length++;')
    b.check('tape_push_induction',balanced,lambda m:
        Implies(depth<maxd+int(m),And(depth+1==opens+1-closes,between(depth+1,1,100))),'allow push at limit')
    count,subnodes=Ints('count descendants')
    b.check('tape_member_cardinality',And(depth>0,count>=0,subnodes==count*2,n>=subnodes),lambda m:
        (count+1+If(And(obj,m),1,0))*2==subnodes+2,'count key as a second member')
    shift=b.num('frame->count << #) | (uint64_t)tape->length')
    cnt,last=BitVecs('count next',32)
    def payload(m):
        packed=(wide(cnt)<<(shift-int(m)))|wide(last)
        return And(low(packed,32)==last,Extract(63,32,packed)==cnt)
    b.check('tape_container_payload',And(ULE(cnt,last),ULT(last,2**31)),payload,'overlap endpoint with count')
    b=Body(native,'CloseObject').need('frame->count > 0 && frame->protoId != 0 && frame->protoLeft == 0','shape = frame->protoId','frame->count <= TAPE_MAX_SHAPE_KEYS && !frame->escapedKey','tape->shapes < TAPE_MAX_SHAPES && !HasDuplicateKeys','shape = ++tape->shapes','shape << TAPE_SHAPE_SHIFT')
    shapes=Int('shape_count')
    shape_max=define('TAPE_MAX_SHAPES')
    b.check('tape_shape_namespace',between(shapes,0,shape_max),lambda m:
        Implies(shapes<shape_max+int(m),between(shapes+1,1,2**24-1)),'allocate past last shape')
    matched,remaining=Ints('matched remaining')
    b.check('tape_shape_arity',And(matched>0,remaining>=0),lambda m:
        (remaining<=int(m))==(matched+remaining==matched),'reuse layout missing last key')
    b=Body('json/json_tape','tapeKind')
    off,mask=b.nums('(head >> #) & #')
    tag=BitVec('tag',4)
    shape=BitVec('shape',24)
    escaped=Bool('escaped')
    head=wide(last)|(wide(tag)<<define('TAPE_KIND_SHIFT'))|(wide(shape)<<define('TAPE_SHAPE_SHIFT'))|If(escaped,bv(1<<36),bv(0))
    b.check('tape_kind_metadata_isolation',ULE(tag,7),lambda m:
        (LShR(head,off)&(mask|(16 if m else 0)))==wide(tag),'include escape bit')
    b=Body(native,'NextSibling').need('head >> TAPE_KIND_SHIFT) & 0xF','kind >= TAPE_ARRAY ? (uint32_t)nodes[index].payload : index + 1')
    cj=Body('json/json_tape','after').need('tapeKind(head(at)) >= TAPE_ARRAY','payload(at) & TAPE_LOW_HALF','at + 1')
    kind,index,limit=Ints('kind index limit')
    p=And(between(kind,0,7),index>=0,limit>index,limit<2**31)
    threshold=int(re.search('TAPE_ARRAY: UInt64 = (\\d+)',source(cj.short))[1])
    b.check('tape_sibling_subtree_skip',p,lambda m:
        If(kind>=threshold+int(m),limit,index+1)==If(member(kind,6,7),limit,index+1),'treat array as scalar')
    cj.check('tape_container_cursor_agreement',And(UGE(tag,6),ULE(tag,7),ULT(last,2**31)),lambda m:
        (((wide(cnt)<<shift)|wide(last))&((1<<(32+int(m)))-1))==wide(last),'include count parity in next offset')

def numbers():
    b=Body(native,'ScanNumber').need("data[pos] == '0'",'pos < size && IsDigit(data[pos])','return -1','pos == fraction','return -1','pos == expStart','return -1')
    frac,exp,more=Bools('fraction exponent leading_zero_followed_by_digit')
    nf,ne=Ints('fraction_digits exponent_digits')
    b.check('json_number_required_runs',And(nf>=0,ne>=0),lambda m:
        And(Not(more),Not(And(frac,nf==0)),Not(And(exp,ne==0,Not(m))))==
        And(Not(more),nf>=If(frac,1,0),ne>=If(exp,1,0)),'omit empty exponent rejection')
    b.need('INT64_MAX + (negative ? 1 : 0)','digits > 19 || mantissa > limit','negative ? 0 - mantissa : mantissa')
    negative=Bool('negative')
    mag=BitVec('magnitude',64)
    b.check('json_signed_magnitude',True,lambda m:
        ULE(mag,bv(MAX)+If(And(negative,Not(m)),bv(1),bv(0)))==
        (SignExt(1,If(negative,-mag,mag))==If(negative,-wide(mag,65),wide(mag,65))),'reject minimum signed magnitude')
    limit,radix=b.nums('if (e < #) { e = e * # +')
    e,d=Ints('exponent digit')
    b.check('json_exponent_accumulator',And(between(e,0,999999),between(d,0,9)),lambda m:
        between(If(e<limit+int(m),e*radix+d,e),e,999999),'accumulate at saturation threshold')


def traversal():
    # Producer/consumer invariants on the flat array and per-object shape cache.
    f='json/json_tape'
    b=Body(f,'JsonTape.parse').need('if (scanTape(tape, bytes))','CJ_JSON_TapeLength(tape) } * 2','CJ_JSON_TapeCopy(tape, handle.pointer)','document.hasValidEscapes()','return document','finally','CJ_JSON_TapeDestroy(tape)')
    Body(native,'CJ_JSON_TapeCopy').need('memcpy(target, tape->nodes, (size_t)tape->length * sizeof(TapeNode))')
    stride=Body(f,'JsonTapeValue.head').num('tape.nodes[at * #]')
    step,extra=Body(f,'JsonTapeValue.payload').nums('tape.nodes[at * # + #]')
    n,i,length,at,remaining=Ints('nodes index length cursor remaining')
    b.check('tape_copy_layout',And(between(i,0,n-1),n<2**31),lambda m:
        And(stride*i<step*i+extra,step*i+extra<(2-int(m))*n,step*i+extra+1==stride*(i+1)),'allocate one word per copied node')
    b=Body(f,'JsonTape.hasValidEscapes').need('for (i in 0..nodes.size : 2)','if (tapeKind(head) != TAPE_STRING || (head & TAPE_ESCAPED) == 0) { continue }','decodeTapeString(decoder, tapeOffset(head))','return false')
    kind=BitVec('kind',4)
    flag=Bool('escaped')
    offset=BitVec('offset',32)
    bit=int(re.search(r'TAPE_ESCAPED: UInt64 = 1 << (\d+)',source(f))[1])
    head=wide(offset)|(wide(kind)<<32)|If(flag,bv(1<<36),bv(0))
    b.check('tape_escape_revalidation',ULE(kind,7),lambda m:
        Not(Or((LShR(head,32)&15)!=5,head&(1<<(bit+int(m)))==0))==And(kind==5,flag),'inspect adjacent reserved flag')
    b=Body(f,'JsonTapeValue.get').need('if (shaped && payload(at) != UInt64(key.size))','if (text(at) == key) { found = at + 1 if (shaped) { break }','at = after(at + 1)','if (found < 0) { None }')
    shaped=Bool('shaped')
    hits=Bools('first second third fourth')
    def lookup(m):
        pos=IntVal(-1)
        for j,hit in enumerate(hits):
            pos=If(And(hit,Or(pos<0,Not(Or(shaped,m)))),j,pos)
        return And((pos<0)==Not(Or(hits)),*[Implies(hit,pos>=j) for j,hit in enumerate(hits)])
    b.check('tape_lookup_last_wins_four',Implies(shaped,AtMost(*hits,1)),lookup,'break on first unshaped match')
    b=Body(native,'ScanKey').need('frame->protoLeft != 0','end = pos + length','end < size','memcmp(data + pos','frame->protoLeft--;','frame->proto = NextSibling(tape->nodes, frame->proto + 1);','goto done;','frame->protoId = 0;')
    b.check('tape_prediction_key_boundary',And(at>=0,length>=0,n>=at,n<2**31,length<2**31),lambda m:
        Implies(at+length<n+int(m),between(at+length+1,at+1,n)),'accept predicted key without closing byte')
    b=Body(native,'OpenObjectPrediction').need('firstKey = tape->lastObject[tape->depth]','if (firstKey == 0)','frame->protoLeft = 0;','return;','tape->nodes[firstKey - 1]','object->head >> TAPE_SHAPE_SHIFT','object->payload >> 32')
    b.check('tape_prediction_object_index',And(between(i,0,n-2),at==i+1),lambda m:
        And(at!=0,between(at-int(not m),0,n-1),at-int(not m)==i),'look up shape on first key')
    b=Body(f,'TapeMembers.next').need('if (left == 0) { return None } left--','JsonTapeValue(tape, cursor).rawText()','JsonTapeValue(tape, cursor + 1)','cursor = value.following()')
    # Each remaining member requires at least a key and a value. Here length
    # is the current value subtree size, counted from its head.
    b.check('tape_member_iterator_budget',And(at>=0,length>=1,remaining>0,n-at>=1+length+2*(remaining-1)),lambda m:
        And(at+1<n,n-(at+1+length+int(m))>=2*(remaining-1)),'skip an extra node after value')
    b=Body(native,'HasDuplicateKeys').need('keys[TAPE_MAX_SHAPE_KEYS]','for (uint32_t i = 0; i < count; i++)','keys[i] = at;','for (uint32_t j = 0; j < i; j++)','keys[j]','at = NextSibling(nodes, at + 1)')
    j=Int('earlier')
    limit=define('TAPE_MAX_SHAPE_KEYS')
    b.check('tape_duplicate_scan_initialized',And(between(n,1,limit),between(i,0,n-1),j>=0),lambda m:
        Implies(j<i+int(m),And(j<i,j<limit,i<limit)),'compare key against itself')
    b=Body(f,'scanTape').need('var status = 0 while (status == 0)','acquireArrayRawData','status = CJ_JSON_TapeScan','releaseArrayRawData(handle)','return status > 0')
    statuses=Ints('s0 s1 s2')
    def scan(m):
        status=IntVal(0)
        for s in statuses: status=If(status==0,s,status)
        return (status>(-2 if m else 0))==Or(statuses[0]==1,And(statuses[0]==0,statuses[1]==1),And(statuses[0]==0,statuses[1]==0,statuses[2]==1))
    b.check('tape_slice_first_terminal',And(statuses[-1]!=0,*[between(s,-1,1) for s in statuses]),scan,'treat negative scan status as success')
