"""HTTP framing, request forms, HPACK, stream and connection state."""
from core import *

def models():
    chunks()
    targets()
    hpack()
    states()
    pools()
    protocol_links()

def chunks():
    b=Body('http/utils','fromHexByte')
    ranges=re.findall(r"case b'(.)' <= h && h <= b'(.)' => Int64\(h - b'(.)'(?: \+ (\d+))?\)",b.code)
    b.need('case _ => None')
    c=Int('ascii')
    def hexval(m,bias=0):
        v=-1
        for l,h,base,offset in ranges:
            v=If(between(c,ord(l),ord(h)-int(m)),c-ord(base)+int(offset or 0)+(bias if offset else 0),v)
        return v
    alphabet='0123456789abcdefABCDEF'
    b.check('chunk_ascii_alphabet',between(c,0,255),lambda m: (hexval(m)>=0)==member(c,*map(ord,alphabet)),'exclude upper endpoints')
    b.check('chunk_case_fold',member(c,*map(ord,alphabet)),lambda m:
        And(*[Implies(c==ord(a),hexval(False,int(m))==int(a,16)) for a in alphabet]),'add eleven for alphabetic digits')
    b=Body('http/str','splitFirst',246).need('if (beg >= size)','return None','var end = beg','while (end < size && raw[end] != b) { end++ }','Str(raw[beg..end])')
    n,i=Ints('length stop')
    semi=Bool('semicolon')
    b.check('chunk_extension_boundary',And(n>0,between(i,0,n),Or(i==n,semi)),lambda m:
        And(i+int(m)<=n,Implies(And(i<n,semi),i+int(m)<i+1)),'include separator in prefix')
    b=Body('http/utils','fromHexStr').need('hexRaw.isEmpty()', "while (start < hexRaw.size && hexRaw[start] == b'0') { start++ }",'let digits = hexRaw.size - start')
    lim,equal=b.nums('digits > # || (digits == # &&')
    head=b.num(')) > #))')
    shift=b.num('number <<= # number |= v')
    d,h=Ints('digits first')
    ok=lambda m:And(d<=lim,Or(d!=equal,h<=head+int(m)))
    b.check('chunk_significant_width',And(d>=0,between(h,0,15),Implies(d>0,h>0)),lambda m:
        ok(m)==Or(d<16,And(d==16,h<8)),'admit leading eight')
    start=Int('zeros')
    b.check('chunk_leading_zero_invariance',And(d>=0,start>=0,between(h,0,15)),lambda m:
        And(d+(start if m else 0)<=lim,Or(d+(start if m else 0)!=equal,h<=head))==ok(False),'count skipped zeros')
    digits=[BitVec('digit%d'%j,4) for j in range(16)]
    def fold(m):
        v=bv(0)
        for digit in digits: v=(v<<(shift-int(m)))|wide(digit)
        return And(v==Concat(*digits),v>=0)
    b.check('chunk_full_fold',ULE(digits[0],head),fold,'shift accumulator three bits')
    b=Body('http/http_body','getRemainSize').need('remainChunkSize == 0','chunkSize < 0 || this.contentLength > Int64.Max - chunkSize','this.contentLength += chunkSize','maxRequestBodySize != 0 && this.contentLength > maxRequestBodySize','if (chunkSize == 0)','readTrailer()','eof = true','providerConn.returnConn()','connReturned = true')
    old,k=BitVecs('total chunk',64)
    b.check('chunk_total_no_wrap',old>=0,lambda m:
        And(k>=0,old<=MAX-k if not m else old<=MAX)==And(k>=0,ULE(wide(old,65)+wide(k,65),MAX)),'omit subtraction in room test')
    a,k,cap,rem=Ints('old size cap rem')
    p=And(a>=0,k>=0,a+k<=MAX,cap>=0)
    b.check('chunk_limit_after_append',p,lambda m:
        Or(cap==0,(a if m else a+k)<=cap)==Or(cap==0,k<=cap-a),'check pre-append count')
    b.check('chunk_trailer_once',And(p,rem>=0),lambda m:
        And(rem==0,(a+k if m else k)==0)==(If(rem>0,rem,k)==0),'test aggregate for last chunk')

def targets():
    b=Body('http/utils','canonicalPath').need("raw[i] == b'/'","raw[i] == b'.'","end = i + 1","end < raw.size && raw[end] == b'.'","end++","end == raw.size || raw[end] == b'/'")
    n,w,l,r=Ints('n write left right')
    first,second,third=Ints('first second third')
    def slow(m):
        end=If(And(n>1,second==46),2,1)
        boundary=Or(end==n,If(end==2,third,second)==47)
        return Or(first==47,And(first==46,Or(boundary,m)))
    b.check('canonical_fast_path_classifier',n>0,lambda m:slow(m)==Or(first==47,
        And(first==46,Or(n==1,second==47,And(second==46,Or(n==2,third==47))))),'treat dot-prefixed names as dot')
    b.need('raw.size + 1','var writeIdx = 1','case "" | "." => ()','case ".." => writeIdx = findPrevSlash(newPath, writeIdx) + 1','writeIdx += partRight - partLeft','if (partRight < raw.size)','writeIdx++','partLeft = partRight + 1')
    p=And(l>=0,l<r,r<=n,between(w,1,l+1))
    b.check('canonical_copy_frontier',p,lambda m:And(w+r-l<=n+1,w+r-l+If(r<n+int(m),1,0)<=n+1),'append separator at end')
    prev=Int('prevSlash')
    def step(kind,idx,mut):
        return If(kind<=1,idx,If(kind==2,prev+int(not mut),idx+(r-l)+1))
    kind=Int('kind')
    b.check('canonical_segment_induction',And(p,between(kind,0,3),prev>=0,prev<w,r<n),lambda m:
        between(step(kind,w,m),1,r+2),'drop root slash on parent')
    b.check('canonical_append_parent_cancellation',And(p,r<n,prev==w-1),lambda m:
        step(2,step(3,w,False),m)==w,'resume at slash rather than after it')
    b=Body('http/utils','findPrevSlash').need('curIdx == 1','return 0','var prev = curIdx - 2','while (prev >= 0)','path[prev] == b\'/\'','break','prev--')
    slash=Bools('root a b c d e f terminal')
    def scan(m):
        ans=0
        for j in range(7+int(m)): ans=If(slash[j],j,ans)
        return And(ans<7,Or(*[And(ans==j,slash[j],Not(Or(*slash[j+1:7]))) for j in range(7)]))
    b.check('canonical_nearest_separator_8',And(slash[0],slash[-1]),scan,'scan from terminal slash')
    b=Body('http/http_client1_1','requestTarget').need('request.method == "CONNECT"','!request.headers.get("Host").isEmpty()','request.url.port.isEmpty()','request.url.scheme == "https"')
    tls,plain=b.nums('requestTarget.append(":#") } else if (request.url.scheme == "http") { requestTarget.append(":#")')
    b.need('request.method == "OPTIONS"','request.url.path.isEmpty()','append(ASTERISK)','append(canonicalPath(request.url.rawPath))','else if (isToProxy)','append(request.url.toString())','append(canonicalPath(request.url.rawPath))','!rawQuery.isEmpty()','_ = request.url.query','append("?")','append(rawQuery)')
    method,port=Ints('method port')
    https,empty,proxy,host,q=Bools('https empty proxy host query')
    b.check('connect_authority_port',And(Not(host),between(port,0,65535)),lambda m:
        If(Or(port==0,m),If(https,tls,plain),port)==If(port!=0,port,If(https,443,80)),'override explicit port')
    b.check('request_form_dispatch',between(method,0,2),lambda m:
        If(method==0,0,If(And(method==1,Not(m)),If(empty,1,2),If(proxy,3,2)))==
        If(method==2,If(proxy,3,2),If(method==0,0,If(empty,1,2))),'drop OPTIONS arm')
    b.check('origin_query_delimiter',And(method==2,Not(proxy),n>0,r>=0),lambda m:
        n+If(And(q,r>0),r+int(not m),0)==If(Or(Not(q),r==0),n,n+1+r),'omit question mark')

def hpack():
    f='http/hpack_decoder'
    b=Body(f,'decodeIntAt').need('let maskN = (1 << n) - 1','var value = Int64(b) & maskN','if (value < maskN)','return (value, startPos)','pos >= end','pos += 1')
    mask=b.num('let part = t & #')
    cut=b.num('if (shift >= # || part > ((Int64.Max - value) >> shift))')
    high,stride=b.nums('if ((t & #) == 0) { break } shift += #')
    c,t,u=BitVecs('initial continuation next',8)
    b.check('hpack_prefix_sentinel',True,lambda m:And(*[
        ((c&((1<<n)-1)) < (1<<n)-1 if not m else (c&((1<<n)-1)) <= (1<<n)-1)==
        (Extract(n-1,0,c)!=bv(-1,n)) for n in range(4,8)]),'return saturated prefix early')
    b.check('hpack_extension_radix',And(UGE(t,128),ULT(u,128)),lambda m:
        (wide(t&mask,14)+(wide(u&mask,14)<<(stride+int(m))))==Concat(low(u,7),low(t,7)),'advance eight bits')
    b.check('hpack_termination_payload',True,lambda m:
        And(((t&(high>>int(m)))==0)==ULT(t,128),ULT(t&mask,128)),'use payload bit as stop flag')
    v=BitVec('acc',64)
    def room(m):
        return And(*[And(s<cut,ULE(wide(t&mask),LShR(bv(MAX)-(0 if m else v),s)))==
            And(s<63,ULE(wide(v,72)+(wide(t&mask,72)<<s),MAX)) for s in range(0,64,stride)])
    b.check('hpack_group_overflow',v>=0,room,'ignore accumulated prefix in room check')
    b=Body(f,'decodeStringAt').need('decodeIntAt(b, 7','remaining = end - pos','if (len > remaining)','let nextPos = pos + len','decodeHuffmanRange(block, pos, nextPos','maxHeaderListSize != -1 && len > maxHeaderListSize')
    p,n,e,cap=Ints('position length end cap')
    b.check('hpack_string_span',And(between(p,0,e),e<=MAX,between(n,0,MAX)),lambda m:
        (n<=(e if m else e-p))==between(p+n,p,e),'compare to absolute end')
    b=Body(f,'decodeHuffmanRange')
    shift,div,bias=b.nums('let rawMaxOut = ((len << #) / #) + #')
    b.need('maxDecodedLen >= 0 && rawMaxOut > maxDecodedLen','bufferLen + 8 > 64','bufferLen -= bitsLen','56 - bufferLen','bufferLen += 8','bufferLen > 7','bitsLen > bufferLen','outLen >= maxDecodedLen','out[outLen]','bufferLen -= bitsLen')
    def fits(m):
        raw=n*(1<<shift)/(div+int(m))+bias
        return p<If(And(cap>=0,raw>cap),cap,raw)
    b.check('huffman_output_capacity',And(between(n,0,MAX//8),p>=0,5*(p+1)<=8*n,Or(cap==-1,p<cap)),fits,'assume six-bit minimum')
    b.check('huffman_refill_invariant',And(between(n,0,64),between(p,5,30)),lambda m:
        If(n+8>64+int(m),between(n-p,0,n-1),And(n+8<=64,56-n>=0)),'refill with 57 bits pending')
    b.check('huffman_tail_progress',And(between(n,1,64),between(p,5,30)),lambda m:
        Implies(p<=n+int(m),between(n-p,0,n-1)),'allow one missing suffix bit')
    b=Body(f,'isHuffmanPadding')
    width,full,a,z=b.nums('if (bitsLen == #) { return buffer == # } return (buffer | (# >> UInt64(bitsLen))) == #')
    word=BitVec('buffer',64)
    b.check('huffman_eos_prefix',True,lambda m:And(*[
        ((word==full) if j==width else (word|LShR(bv(a),j-int(m)))==z)==(Extract(63,64-j,word)==bv(-1,j)) for j in range(1,65)]),'mask one extra padding bit')
    quick='http/hpack_quick_huffman'
    b=Body(quick,'buildTrie').need('addEOS(root, 256, EOS_LSB, EOS_LEN)')
    table=[(int(i),uint(c),int(k)) for i,c,k in re.findall(r'addChar\(root, (\d+), (0x[\da-f]+|\d+), (\d+)\)',b.code)]
    eos=uint(re.search(r'EOS_LSB: UInt64 = (\w+)',source(quick))[1])
    table.append((256,eos,int(re.search(r'EOS_LEN: UInt64 = (\d+)',source(quick))[1])))
    if sorted(i for i,_,_ in table)!=list(range(257)): raise ValueError('incomplete codebook')
    # Sort the cylinder intervals. Every extension of each prefix must lie strictly
    # below the next prefix, including the EOS sentinel.
    intervals=sorted((c<<(32-k),k,i) for i,c,k in table)
    suffix=BitVec('suffix',32)
    def disjoint(m):
        return And(*[ULT(bv(a,32)|(suffix&((1<<(32-k+int(m)))-1)),nxt)
                     for (a,k,_),(nxt,_,_) in zip(intervals,intervals[1:])])
    b.check('huffman_codebook_prefix_free',True,disjoint,'shorten each prefix by one bit')
    symbol=Int('symbol')
    b.check('huffman_minimum_and_eos',between(symbol,0,255),lambda m:
        And(*[Implies(symbol==i,And(k-int(m)>=5,k<=30,c<(1<<k)-1)) for i,c,k in table[:-1]]),'decrement declared lengths')
    b=Body(quick,'addLeaf')
    off=b.num('let startIdx = (codeMSB >> #)')
    w=b.num('let endIdx = startIdx | ((1 << (# - bitsLen)) - 1)')
    b.need('for (i in startIdx..=endIdx)','child.bitsLen = 8','codeMSB << 8, bitsLen - 8')
    def leaf(m):
        start=low(LShR(word,off),8)
        return And(*[Implies((start&((1<<(8-k))-1))==0,
            And(UGE(c,start),ULE(c,start|((1<<(w-k+int(m)))-1)))==
            (Extract(7,8-k,c)==Extract(7,8-k,start))) for k in range(1,9)])
    b.check('huffman_leaf_expansion',True,leaf,'expand leaf into adjacent prefix')
    b.check('huffman_recursive_descent',between(n,9,30),lambda m:
        And(n-8>0,Concat(byte(word,7),Extract(63,8,word<<(8-int(m))))==word),'shift child by seven bits')
    b=Body(quick,'decode',163).need('node.isLeaf()','node.isEOS()','throw HpackException','node.child(Int64(buffer >> 56))','decode(buffer << 8, child)','bitsLen + Int64(node.bitsLen)')
    b.check('huffman_decode_consumption',And(between(p,1,3),between(n,1,8),p*8+n<=30),lambda m:
        (p*(8-int(m))+n-1)/8==p,'undercount internal trie edge')


def states():
    f='http/stream_client'
    names=re.findall(r'\| InitialHeaders(\w+)',source(f).split('enum ClientRequest')[0])
    pending,writing,sent,rejected,late,peer,failed,aborted,started=map(names.index,
        'Pending Writing Sent Rejected RejectedAfterClaim PeerReset Failed LocallyAborted BodyStarted'.split())
    s=Int('state')
    live=between(s,0,len(names)-1)
    def transition(name):
        b=Body(f,name).need('remoteWindowMonitor.lock()','match (initialHeadersState)','case _ => ()','remoteWindowMonitor.unlock()')
        src,dst=b.rx(r'case InitialHeaders(\w+) => initialHeadersState = InitialHeaders(\w+)')
        return b,lambda a,m=False:If(Or(a==names.index(src),m),names.index(dst),a)
    b,claim=transition('claimInitialHeaders')
    b.check('headers_claim_monotone',live,lambda m:And(claim(s,m)!=pending,Implies(s!=pending,claim(s,m)==s)),'claim terminal states')
    b,complete=transition('completeInitialHeaders')
    b.check('headers_claim_commit',live,lambda m:
        complete(claim(s),m)==If(member(s,pending,writing),sent,s),'commit without writing state')
    b=Body(f,'rejectInitialHeadersOnGoaway').need('case InitialHeadersPending => initialHeadersState = InitialHeadersRejected','initialHeadersState = InitialHeadersRejectedAfterClaim closeStream = true','case _ => ()')
    group,=b.rx(r'case (InitialHeadersWriting .*?) => initialHeadersState = InitialHeadersRejectedAfterClaim')
    claimed=[names.index(k) for k in re.findall('InitialHeaders(\\w+)',group)]
    def reject(a,m=False):
        return If(a==pending,rejected,If(member(a,*claimed),rejected if m else late,a))
    b.check('goaway_classifies_claimed',live,lambda m:
        (reject(s,m)==late)==member(s,writing,sent,started,peer,late),'lose post-claim rejection')
    b.check('goaway_commit_race',live,lambda m:
        complete(reject(s),m)==reject(complete(s)),'allow late commit to revive rejected state')
    b=Body(f,'markRequestBodyStarted').need('case InitialHeadersSent => initialHeadersState = InitialHeadersBodyStarted ClientRequestBodyWrite','case InitialHeadersPeerReset => ClientRequestBodySkip','case InitialHeadersRejected | InitialHeadersRejectedAfterClaim => ClientRequestBodyRetry','case _ => ClientRequestBodyFail')
    b.check('body_write_at_most_once',live,lambda m:
        Not(And(s==sent,If(And(s==sent,Not(m)),started,s)==sent)),'skip body-started store')
    b.check('body_retry_after_goaway',live,lambda m:
        member(reject(s),rejected,rejected if m else late)==member(s,pending,writing,sent,rejected,late,peer,started),'omit rejected-after-claim retry')
    f='http/stream_server2_0'
    b=Body(f,'onFieldsRead').need('case Idle','if (frame.streamEnd)','HalfClosedRemote','Open','processHeaders(frame)','case Open','if (!frame.streamEnd)','throw HttpStreamException','processTrailers(frame)','status = HalfClosedRemote','case HalfClosedLocal','if (!frame.streamEnd)','throw HttpStreamException','status = Closed','case _ => throw')
    # Bit 0 = remote ended, bit 1 = local ended. Idle is encoded separately.
    st=BitVec('halves',2)
    end,idle=Bools('end idle')
    allowed=lambda m:Or(idle,And(member(st,0,2),Or(end,m)))
    b.check('h2_trailer_phase',True,lambda m:allowed(m)==Or(idle,And(end,low(st,1)==0)),'accept trailers without END_STREAM')
    b=Body(f,'onDataRead').need('localWindow.load() < frame.payloadLen','receivedBodySize += frame.size','reqContentLength >= 0 && receivedBodySize > reqContentLength','case Open => if (frame.streamEnd)','status = HalfClosedRemote','case HalfClosedLocal => if (frame.streamEnd)','status = Closed','case _ => throw','if (frame.streamEnd) { dataEnd() }','localWindow.fetchSub(frame.payloadLen)')
    b.check('h2_remote_half_close',member(st,0,2),lambda m:
        If(end,If(st==0,bv(1,2),bv(1 if m else 3,2)),st)==(st|If(end,bv(1,2),bv(0,2))),'reopen local half')
    win,payload,size,decl,total,credit=Ints('win payload size declared total credit')
    b.check('h2_padded_data_credit',And(between(size,0,payload),payload<=win,win<=2**31-1),lambda m:
        win-(size if m else payload)+payload==win,'omit padding from window debit')
    b=Body(f,'dataEnd').need('bodyEnded = true','reqContentLength >= 0 && receivedBodySize < reqContentLength')
    b.check('h2_body_exact_on_end',And(total>=0,size>=0,total+size<=MAX,decl>=-1),lambda m:
        And(Or(decl<0,total+size<=decl),Or(decl<0,total+size+int(m)>=decl))==Or(decl==-1,total+size==decl),'accept short final body')
    b=Body(f,'onWindowUpdateRead').need('case Idle => throw','remoteWindow.load() + Int64(frame.increment) > Int64(MAX_WINDOW)','remoteWindow.fetchAdd(Int64(frame.increment))')
    limit=2**int(re.search(r'MAX_WINDOW: UInt32 = UInt32\(2 \*\* (\d+) - 1',source('http/constants'))[1])-1
    b.check('h2_window_growth',And(between(win,-limit,limit),between(credit,1,limit)),lambda m:
        (win+credit<=limit+int(m))==between(win+credit,win+1,2**31-1),'permit sign-bit transition')
    b=Body(f,'sendWindowUpdateOnStream').need('server.flowThreshold < remain','!localWindow.compareAndSwap(remain, initial)','return','initial - remain')
    actual,threshold=Ints('actual threshold')
    b.check('h2_refill_cas_accounting',And(between(win,0,threshold),threshold<credit,between(actual,0,credit)),lambda m:
        If(actual==win,credit,actual)-actual==If(Or(actual==win,m),credit-win,0),'emit credit after failed CAS')
    b=Body(f,'onHeadersFieldsWrite').need('case ReservedLocal => if (frame.streamEnd) { status = Closed','purgeStream()','else { status = HalfClosedRemote')
    b.check('h2_push_response_halves',True,lambda m:
        If(end,bv(3,2),bv(2 if m else 1,2))==Concat(If(end,bv(1,1),bv(0,1)),bv(1,1)),'reverse reserved push half')
    b=Body(f,'Stream.close').need('let id = streamId','let server = this.server','purgeStream()','spawn','RstStreamFrame(id, h2Error.code)','server.responseQueue.send')
    old,new,server,reused=Ints('old new server reused')
    capture=b.code.index('let id = streamId')
    purge=b.code.index('purgeStream()')
    spawn=b.code.index('spawn {')
    def deferred(m):
        rebind=Int('reuse_time')
        sent_id=If((spawn if m else capture)<rebind,old,new)
        target=If(b.code.index('let server = this.server')<rebind,server,reused)
        return Implies(rebind>purge,And(sent_id==old,target==server))
    b.check('h2_deferred_reset_identity',And(old>0,new>0),deferred,'capture stream id inside spawn')

def pools():
    f='http/buffered_conn'
    b=Body(f,'take').need('slots[i].swap(None)','buf.acquireFromPool()')
    mask=b.num('Thread.currentThread.id & #')
    thread=BitVec('thread',64)
    width,j=Ints('width j')
    b.check('pool_shard_bounds',And(member(width,1,4),between(j,0,width-1)),lambda m:
        between(BV2Int(thread&(mask+int(m)))*width+j,0,64*width-1),'include bit six in shard mask')
    state=Int('owner')
    ids={k:int(v) for k,v in re.findall(r'const (LIVE|POOLED|FREED) = (\d+)',source(f))}
    def cas(name):
        b=Body(f,name)
        a,z=b.rx(r'state.compareAndSwap\((\w+), (\w+)\)')
        return b,lambda s,m=False:If(s==ids[a],ids[a if m else z],s)
    b,put=cas('returnToPool')
    b.check('pool_publication_unique',between(state,0,2),lambda m:
        And(put(state,m)!=ids['LIVE'],Implies(state==2,put(state,m)==2)),'leave published buffer live')
    b,get=cas('acquireFromPool')
    b.check('pool_acquire_roundtrip',between(state,0,2),lambda m:
        get(put(state),m)==If(state==2,2,0),'leave acquired buffer pooled')
    b=Body(f,'freeOnce').need('state.compareAndSwap(owner, FREED)','memory = CPointer<Byte>()','LibC.free(p)','liveBytes.fetchSub(size)')
    owner,size=Ints('expected size')
    b.check('pool_eviction_single_debit',And(between(state,0,2),between(owner,0,1),size>0),lambda m:
        If(state==owner,size,0)+If(If(state==owner,owner if m else ids['FREED'],state)==owner,size,0)<=size,'retain old state after free')
    b=Body(f,'BufferedReader.reset')
    probe,rd,wr=b.nums('probedOffset = # curRead = # curWrite = #')
    i,k,n=Ints('read written size')
    b.check('keepalive_reader_empty',And(between(i,0,k),k<=n),lambda m:
        And((k if m else IntVal(wr))-rd==0,probe<0,rd==0),'retain previous write position')
    b=Body(f,'releaseWindow').need('preserve && remainingData > 0','Array<Byte>(remainingData','w.copyTo(curRead, buf)','curWrite = buf.size','probedOffset = -1 curRead = 0','reset()','window = None spans = None w.release()')
    keep=Bool('preserve')
    b.check('upgrade_readahead_conservation',And(i>=0,i<=k),lambda m:
        If(And(keep,k>i),k-i-(i if m else 0),wr-rd)==If(keep,k-i,0),'retain pre-copy offset')
    b=Body('http/http_header','reset').need('pending = None','while (present != 0)','store(trailingZeros(present), None)','present &= present - 1','headerMask = 0u64','overflow = None')
    bitmap=BitVec('present',64)
    b.check('keepalive_header_slot_elimination',bitmap!=0,lambda m:
        (bitmap & (bitmap-(2 if m else 1)))==(bitmap^(bitmap & -bitmap)),'subtract two before clearing')
    b=Body('http/http_server1_1','reset',294).need('releaseExtra() size = 0','if (data.size > COALESCE_SCRATCH_MAX)','data = Str.empty.raw')
    a,c=map(int,re.search(r'COALESCE_SCRATCH_MAX = (\d+) \* (\d+)',source(b.short)).groups())
    b.check('keepalive_scratch_retention',n>=0,lambda m:
        And(If(n>a*c+int(m),0,n)<=16384,Implies(n<=16384,If(n>a*c,0,n)==n)),'retain one byte beyond cap')
    b=Body('http/http_server2_0','tryReturnStreamToPoolLocked').need('stream.purged && !stream.pooled && !stream.handlerActive.load() && !stream.writerActive.load() && stream.pinCount == 0','stream.pooled = true','streamPool?.put(stream)')
    purged,pooled,handler,writer=Bools('purged pooled handler writer')
    eligible=lambda flag,m:And(purged,Not(flag),Not(handler),Or(Not(writer),m),n==0)
    b.check('stream_pool_quiescence',n>=0,lambda m:
        eligible(pooled,m)==And(purged,Not(pooled),n+If(handler,1,0)+If(writer,1,0)==0),'omit active writer veto')
    b.check('stream_pool_no_second_put',n>=0,lambda m:
        Not(And(eligible(pooled,False),eligible(Or(pooled,Not(m)),False))),'omit pooled flag store')
    b=Body('http/stream_server2_0','Stream.reset').need('this.status = Idle','this.purged = false this.pooled = false this.pinCount = 0','this.reqContentLength = -1 this.receivedBodySize = 0 this.bodyEnded = false','this.handlerActive.store(false) this.writerActive.store(false)')
    inc=b.num('this.generation.fetchAdd(#)')
    generation=BitVec('generation',64)
    b.check('stream_reuse_generation',True,lambda m:
        And(generation+inc-int(m)!=generation,
            (generation+inc-int(m)==0)==(generation==bv(-1))),'skip generation increment')


def protocol_links():
    # Compose fast parsing, framing and reuse with callers' contracts.
    b=Body('http/http_body','readChunkSize').need('match (line.splitFirst(SEMICOLON))','case Some(s) => s','case None =>','if (isReq)','throw HttpStatusException','throw HttpException','return Int64.fromHexStr(chunkSize)','catch (e: Exception)','if (isReq)','throw HttpStatusException','throw HttpException')
    prefix,digits,req=Bools('prefix valid_hex req')
    def parse(m):
        return If(prefix,If(digits,0,If(And(req,Not(m)),1,2)),If(req,1,2))
    b.check('chunk_parse_error_partition',True,lambda m:
        And((parse(m)==0)==And(prefix,digits),Implies(parse(m)!=0,(parse(m)==1)==req)),'convert malformed request size to response error')
    b=Body('http/utils','checkClAndTe').need('isChunked = false','headers.slot(HDR_TRANSFER_ENCODING)','checkTe(teHv, isReq: isReq) isChunked = true','headers.slot(HDR_CONTENT_LENGTH)','if (isChunked) { throw','checkCl(clHv, headers)','return (contentLength, isChunked)')
    te,cl,valid_te,valid_cl,trailers=Bools('transfer length valid_te valid_cl trailers')
    valid=And(Implies(te,valid_te),Implies(cl,valid_cl))
    b.check('http_framing_exclusive',True,lambda m:
        And(valid,Not(And(te,cl,Not(m))))==Or(And(Not(te),Not(cl)),And(te,valid_te,Not(cl)),And(cl,valid_cl,Not(te))),'ignore concurrent length and transfer coding')
    b=Body('http/http_client1_1','applyTrailersForSend').need('case None => return chunked','if (tr.isEmpty()) { return chunked }','if (!chunked)','Some(cl) <- request.contentLength','throw HttpException','request.headers.add("transfer-encoding", "chunked") return true')
    b.check('http_trailer_forces_chunking',Not(And(te,cl)),lambda m:
        Implies(Not(And(trailers,cl)),If(And(trailers,Not(te)),Not(m),te)==Or(te,trailers)),'fail to switch trailer request to chunked')
    b=Body('http/http_header','FieldSpan.of')
    limit=b.num('if (end - start > #)')
    b.need('UInt16(colon - start), UInt16(beg - start), UInt16(last - start), UInt16(end - start)')
    start,mid,end=BitVecs('start field end',64)
    b.check('http_window_offsets_lossless',And(start>=0,mid>=start,end>=mid),lambda m:
        Implies(end-start<=limit+int(m),start+wide(low(mid-start,16))==mid),'allow span of 65536')
    f='http/buffered_conn'
    lim=expr(re.search(r'BODY_WINDOW = (.*)',source(f))[1])
    b=Body(f,'ensureStageArr').need('stageArr.size >= required','min(BODY_WINDOW, max(4096i64, max(stageArr.size * 2, required)))','stageArr.copyTo(grown, 0, 0, stagedLen)')
    old,need,n,staged=Ints('old need n staged')
    def growth(m):
        doubled=old*2
        new=If(Or(doubled>=need,m),doubled,need)
        return If(new<4096,4096,If(new>lim,lim,new))
    b.check('keepalive_stage_capacity',And(between(old,0,lim),between(need,old+1,lim)),lambda m:
        between(growth(m),need,lim),'ignore required bytes when doubling')
    b=Body(f,'sendResponse').need('let total = len + body.size','deferFlush && total <= BODY_WINDOW','stagedLen + total > BODY_WINDOW','flushStaged()','sw.copyFromNative(stagedLen, head, 0, len)','sw.copyFrom(stagedLen + len, body)','stagedLen += total')
    b.check('keepalive_coalescing_order',And(between(n,1,lim),between(staged,0,lim)),lambda m:
        between(If(staged+n>lim+int(m),0,staged)+n,n,lim),'flush one byte late')
    b=Body('http/http_server2_0','closeStreamForTimeout').need('refEq(cur, stream) && stream.generation.load() == expectedGen && !stream.purged && !stream.pooled','stream.pinCount += 1','if (!pinned) { return }','stream.close','finally','stream.pinCount -= 1','tryReturnStreamToPoolLocked')
    same,retired,pooled=Bools('same retired pooled')
    gen,expected=BitVecs('generation expected',64)
    b.check('timeout_pin_identity',True,lambda m:
        Implies(And(same,Or(gen==expected,m),Not(retired),Not(pooled)),Not(Or(gen!=expected,retired,pooled))),'ignore generation on timeout')
    b=Body('http/hpack_encoder','writeInt')
    cutoff,high,mask,bits=b.nums('while (v >= #) { buf[bufPos] = # | UInt8(v & #) bufPos += 1 v >>= #')
    v=BitVec('value',64)
    b.check('hpack_integer_step_inverse',v>=cutoff,lambda m:
        And((LShR(v,bits+int(m))<<7)+((high|(v&mask))&127)==v,ULT(LShR(v,bits),v)),'consume eight bits per group')
    b=Body('http/hpack_encoder','writeString')
    bias,shift=b.nums('let huffLen = (totalBits + #) >> #')
    b.need('if (accBits > 0)','let pad = 8 - accBits','(1u64 << UInt64(pad)) - 1u64')
    b.check('huffman_octet_padding',between(n,1,MAX-7),lambda m:
        between(8*((n+bias-int(m))/(1<<shift))-n,0,7),'round with bias six')
    b=Body('http/hpack_decoder','decode')
    size_mask,code=b.nums('if ((b & #) == #)')
    classes=[(uint(u),uint(x)) for u,x in re.findall(r'case \(b & (\w+)\) == (\w+) =>',b.code)]
    c=BitVec('wire',8)
    def classify(m):
        result=IntVal(0)
        for k,(mask,value) in reversed(list(enumerate(classes))):
            result=If(c&mask==value,[4,3,1][k],result)
        return If(c&(size_mask-int(m))==code,2,result)
    b.check('hpack_representation_partition',True,lambda m:
        classify(m)==If(UGE(c,128),4,If(UGE(c,64),3,If(UGE(c,32),2,If(UGE(c,16),1,0)))),'alter dynamic update prefix mask')
    b=Body('http/hpack_decoder','ackHeaderTableSizeLimit').need('Some(limit) <- pendingHeaderTableSizeLimit','pendingHeaderTableSizeLimit = None','this.headerTableSizeLimit = limit','if (limit < headerTable.headerTableSize) { needDynamicTableSizeUpdate = true')
    prior,pending=Bools('prior pending')
    b.check('hpack_ack_shrink_obligation',And(old>=0,need>=0),lambda m:
        Or(prior,And(pending,need<old+int(m)))==Or(prior,old>If(pending,need,old)),'require update at unchanged size')
    f='http/hpack_header_table'
    static=len(re.findall(r'\("[^"]*", "[^"]*"\)',source(f).split('let STATIC_TABLE = [')[1].split(']')[0]))
    b=Body(f,'get').need('index > 0 && index < STATIC_TABLE.size','dynamicCount = insertedCnt - evictedCnt','dynamicIndex = index - STATIC_TABLE.size','0 <= dynamicIndex && dynamicIndex < dynamicCount','order = insertedCnt - 1 - dynamicIndex','ring[order & ringMask]')
    ins,ev,idx,cur=Ints('insertions evictions index order')
    p=And(between(ev,0,ins),ins<MAX-62)
    b.check('hpack_dynamic_index_range',p,lambda m:
        And(idx>=static,idx-static<ins-ev+int(m))==between(ins-1-(idx-62),ev,ins-1),'include first evicted order')
    b=Body(f,'indexOf').need('while (cur >= evictedCnt)','let slot = cur & ringMask','EntryIndex(STATIC_TABLE.size + (insertedCnt - 1 - cur))','cur = prevSameName[slot]')
    b.check('hpack_lookup_roundtrip',And(p,between(cur,ev,ins-1)),lambda m:
        And(between(static+ins-1-cur+int(m),62,61+ins-ev),ins-1-(static+ins-1-cur+int(m)-62)==cur),'skip newest index')
    b=Body(f,'insert').need('if (incrSize > maxSize) { reduceSizeTo(0) return }','reduceSizeTo(maxSize - incrSize)','if (dynamicCount == ring.size) { growRing() }','insertedCnt = order + 1 size += incrSize')
    b.check('hpack_insertion_budget',And(old>=0,n>=32,between(staged,0,old)),lambda m:
        Implies(Or(n>old,staged<=old-(0 if m else n)),If(n>old,0,staged+n)<=old),'fail to reserve new entry bytes')
    b=Body(f,'growRing')
    step=b.num('let newCap = ring.size << #')
    b.need('let newMask = newCap - 1','oldSlot = ord & oldMask','newSlot = ord & newMask','newRing[newSlot] = ring[oldSlot]','newPrev[newSlot] = prevSameName[oldSlot]')
    a,d=BitVecs('order distance',64)
    b.check('hpack_ring_grow_no_alias',And(UGT(d,0),ULE(d,16)),lambda m:
        (a&((16<<(step-int(m)))-1))!=((a+d)&((16<<(step-int(m)))-1)),'reuse old mask on first growth')
    b=Body(f,'reduceSizeTo').need('while (size > limit && evictedCnt < insertedCnt)','evictedOrder = evictedCnt','size -= decSize evictedSize += decSize evictedCnt = evictedOrder + 1')
    b.check('hpack_eviction_progress',And(p,ev<ins,between(n,32,old),old>need,need>=0,staged>=0,old+staged<=MAX),lambda m:
        And(old-n>=0,old-n+staged+n==old+staged,between(ins-(ev+int(not m)),0,ins-ev-1)),'retain evicted order')
