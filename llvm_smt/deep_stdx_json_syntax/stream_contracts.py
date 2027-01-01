from core import *
from json_contracts import R,S,J,N,W,B
D=J+'stream/json_deserializable.cj'
K=J+'stream/json_token.cj'
A=J+'stream/json_writer.cj'
V=J+'stream/json_serializable.cj'

def numbers():
    fn=Fn(R,'readFloatToken','leadingZero = !hasDigit && c == b\'0\'','if (leadingZero)',
          "canSign && (c == b'-' || (exponent && c == b'+'))",
          "c == b'.' && hasDigit && !fraction && !exponent",
          "(c == b'e' || c == b'E') && hasDigit && !exponent",
          'fraction = true hasDigit = false','exponent = true canSign = true hasDigit = false','if (!hasDigit)')
    x=BitVec('input',8)
    st=Int('dfa')
    # Start, sign, zero, integer, point, fraction, exponent, exponent sign, exponent digits.
    rows=['10000','00000','01100','01000','00010','01010','10001','00001','01001']
    sign,digit,zero,frac,exp=[either(st,[i for i,row in enumerate(rows) if row[j]=='1']) for j in range(5)]
    allowed=And(st>=0,st<len(rows))
    dig=between(x,48,57)
    def next_impl(edit):
        plus=Or(x==45,And(Or(exp,edit=='plus'),x==43))
        add=If(exp,8,If(frac,5,If(And(zero,edit!='zero'),-1,If(And(Not(digit),x==48),2,3))))
        return If(dig,add,If(And(sign,plus),If(exp,7,1),
                  If(And(x==46,digit,Or(Not(frac),edit=='dot'),Not(exp)),4,
                  If(And(either(x,[69,101]),digit,Or(Not(exp),edit=='exp')),6,-1))))
    # Independent transition relation of -?(0|[1-9][0-9]*)(.[0-9]+)?([eE][+-]?[0-9]+)?
    edges=[([0],x==45,1),([0,1],x==48,2),([0,1],between(x,49,57),3),([3],dig,3),
           ([2,3],x==46,4),([4,5],dig,5),([2,3,5],(x|32)==101,6),
           ([6],either(x,[43,45]),7),([6,7,8],dig,8)]
    target=IntVal(-1)
    for states,test,result in edges: target=If(And(either(st,states),test),result,target)
    for edit,domain,summary in [('plus',sign,'permit leading plus'),('zero',dig,'ignore leading zero'),('dot',x==46,'allow another decimal point'),('exp',either(x,[69,101]),'allow repeated exponent')]:
        fn.prove('stream_dfa_'+edit,And(allowed,domain),next_impl('')==target,next_impl(edit)==target,
                 'number continuation agrees with grammar DFA on '+edit+' transitions',summary)
    fn.prove('stream_dfa_final',allowed,digit==either(st,[2,3,5,8]),Or(digit,frac)==either(st,[2,3,5,8]),
             'finish only on accepting grammar states','allow bare point')
    v,t=Ints('magnitude digit')
    neg=Bool('neg')
    limit=const(D,'MAXVAL_I64')+If(neg,1,0)
    base=num(r'expMag > \(expLimit - digit\) / (\d+)',fn)
    fn.prove('stream_exp_limit',And(v>=0,t>=0,t<10),(v<=(limit-t)/base)==(10*v+t<=limit),
             (v<=limit/base)==(10*v+t<=limit),'exponent precheck equivalent to widened bound','ignore last digit')
    fn=Fn(R,'readInt','result > MAXABSVAL_I64','result > MAXVAL_I64','Int64(-result)')
    signed=If(neg,-v,v)
    fn.prove('stream_int_sign',v>=0,(v<=limit)==And(signed>=-2**63,signed<2**63),
             (v<=limit-If(neg,1,0))==And(signed>=-2**63,signed<2**63),'signed magnitude fits exactly','reject minimum')
    top=const(D,'MAXVAL_UI64')
    for name,base in [('DECIMAL',10),('BINARY',2),('OCTAL',8),('HEXADECIMAL',16)]:
        fn=Fn(R,'readUIntDecimal' if base==10 else 'readUIntRadix',
              'res > DECIMAL_OVERFLOW_LIMIT_UI64' if base==10 else 'result > multmin',
              'MAXVAL_UI64 - res < digit' if base==10 else 'MAXVAL_UI64 - result < digit')
        divisor=num(r'\b'+name+r'_OVERFLOW_LIMIT_UI64 = MAXVAL_UI64 / (\d+)',source(D)[0])
        product=v*base
        exact=product+t<2**64
        fn.prove('stream_accumulate_'+name.lower(),And(v>=0,v<=top,t>=0,t<base),
                 And(v<=top//divisor,t<=top-product)==exact,And(v<top//divisor,t<=top-product)==exact,
                 'two-stage unsigned overflow test matches mathematical accumulation','exclude last legal prefix')
    fn=Fn(R,'readUInt',"case b'd' | b'D'","return readUIntDecimal()","if (isDecimalDigit(prefix))")
    for name,method in [('hex','readUIntRadix'),('decimal','readUIntDecimal')]:
        f=Fn(R,method,'if (availLen <= 0) { break }')
        init=num(r'(?:result: UInt64 = |result!: UInt64 = )(\d+)',f)
        need(f,'return (result, false)' if name=='hex' else 'return (res, false)')
        prefix=ord('x' if name=='hex' else 'd')
        issue('bare_'+name,x==prefix,t==0,t<1,v==init,second=x,following_digits=t,value=v)
    fn=Fn(D,'isDecimalDigit')
    low,high=[char(c) for c in re.findall(B,fn)]
    fn.prove('stream_digit_class',True,between(x,low,high)==ULE(x-48,9),between(x,low,high-1)==ULE(x-48,9),
             'unsigned byte distance recognizes ASCII digits','drop nine')
    for u in ('','U'):
        for width in (8,16,32):
            ty=u+'Int'+str(width)
            fn=Fn(D,ty+'.fromJson','overflow || res >','return '+ty+'(res)')
            upper=const(D,rx(r'(MAXVAL_\w+)',fn))
            lower=0 if u else -num(rx(r'(MINVAL_\w+)',fn)+r': Int\d+ = -(0x\w+)',source(D)[0])
            res=BitVec('result',64)
            ok=Bool('noOverflow')
            extend=ZeroExt if u else SignExt
            spec=And(ok,extend(64-width,Extract(width-1,0,res))==res)
            check=lambda maximum:And(ok,ULE(res,maximum) if u else And(res>=lower,res<=maximum))
            fn.prove('stream_fit_'+ty,True,check(upper)==spec,check(upper+1)==spec,
                     'successful narrowing iff extension restores source and no overflow','permit one beyond maximum')

def reader():
    x,y=BitVecs('char following',8)
    i,n,m,d,cap=Ints('index remaining request depth capacity')
    fn=Fn(R,'fillInBuf','buffer[i] = buffer[index + i]','index = 0','availLen += n',which=1)
    fn.prove('stream_refill_copy',And(i>=0,n>=0,n<m,m<=cap,i+n<=cap,d>=0,d<n),
             And(i+d<cap,d<i+d+1),i+d+1<cap,'forward compaction stays in bounds without clobbering unread data','advance source one slot')
    fn=Fn(R,'readNext','fillInBuf(1)','availLen--','index++')
    fn.prove('stream_next_window',And(i>=0,n>0,i+n<=cap),And(i+1+n-1<=cap,n-1>=0),i+1+n<=cap,'consumption conserves end of window','forget length decrement')
    for word in ['true','false','null']:
        fn=Fn(R,'read'+word.title())
        size=num(r'fillInBuf\((\d+)\)',fn)
        cursor=num(r'index \+= (\d+)',fn)
        consumed=num(r'availLen -= (\d+)',fn)
        tests=[(int(a),ord(b)) for a,b in re.findall(r"buffer\[index \+ (\d+)\] ==\s*b'(.)'",fn)]
        data=[BitVec('b'+str(k),8) for k in range(size)]
        spec=Concat(*data)==int.from_bytes(word.encode(),'big')
        def valid(seq):return And(*[data[k]==v for k,v in seq])
        fn.prove('stream_'+word,And(data[0]==ord(word[0]),n>=size,i>=0),
                 And(valid(tests)==spec,n-consumed>=0,i+cursor+n-consumed==i+n),valid(tests[1:])==spec,
                 'after starter dispatch, full literal and window conservation','omit final byte test')
    peek=Fn(R,'peek','peeked != PEEK_STATE_NONE && peeked != PEEK_STATE_NAME && peeked != PEEK_STATE_VALUE')
    states=[const(K,'PEEK_STATE_'+k) for k in ('NAME','VALUE','NONE')]
    arr=rx(r'PEEKSTATE2TOKEN: .*?= \[(.*?)\]',source(K)[0]).split(',')
    peek.prove('stream_peek_cache',And(i>=0,i<=max(states)),Implies(Not(either(i,states)),i<len(arr)),
               Implies(Not(either(i,states[:-1])),i<len(arr)),'cached peek indexes only materialized states','treat NONE as cached token')
    fn=Fn(R,'tagStackState')
    tags=[char(c) for c in re.findall('stackTag == b'+B,fn)]
    label=lambda b:If(either(b,tags[:2]),1,If(either(b,tags[2:]),2,0))
    pair=Or(And(x==123,y==125),And(x==91,y==93))
    pre=And(either(x,[123,91]),either(y,[125,93]))
    fn.prove('stream_delimiter_tags',pre,(label(x)==label(y))==pair,(label(x)!=label(y))==pair,
             'stack tags distinguish matched and crossed delimiters','swap closing tags')
    fn=Fn(R,'consumeSegment','stacks.top != tagStackState(nextByte)','stacks.pop()','if (stacks.depth == depth)','if (nextByte != end)')
    fn.prove('stream_close_segment',And(pre,n>d,d>=1,Or(n>d+1,pair)),
             And(label(x)==label(y),n-1==d)==And(pair,n==d+1),And(label(x)==label(y),n==d)==And(pair,n==d+1),
             'outer return occurs only on matching pop to entry depth','check depth before pop')
    fn=Fn(R,'isJsonWhiteSpace')
    chars=[char(c) for c in re.findall('b == b'+B,fn)]
    fn.prove('stream_whitespace',True,either(x,chars)==either(x,[9,10,13,32]),either(x,chars[1:])==either(x,[9,10,13,32]),
             'stream whitespace equals DOM whitespace','lose first whitespace')
    fn=Fn(R,'checkJsonStringCharacter','throw IllegalStateException')
    cutoff=num(r'b < (0x\w+)',fn)
    fn.prove('stream_string_control',True,ULT(x,cutoff)==(Extract(7,5,x)==0),ULE(x,cutoff)==(Extract(7,5,x)==0),
             'forbidden raw characters exactly C0 controls','reject space')
    limit=const(K,'MAX_JSON_STREAM_DEPTH')
    fn=Fn(K,'put','stacksize >= MAX_JSON_STREAM_DEPTH','stacksize >= stack.size','stacksize++')
    scale=num(r'stack.size \* (\d+)',fn)
    fn.prove('stream_stack_resize',And(d>=1,d<limit,d<=cap),d<If(d>=cap,cap*scale,cap),
             d<If(d>cap,cap*scale,cap),'push always has a free slot after resize','resize too late')
    root=num(r'var stacksize = (\d+)',source(K)[0])
    Fn(A,'put','stack.size >= MAX_JSON_STREAM_DEPTH','stack.add(scope)')
    issue('depth',d>=0,d+root>=limit,d+1<=const(N,'MAX_JSON_PARSE_DEPTH'),open_before=d,requested=d+1,stack=d+root)
    limit=functools.reduce(int.__mul__,map(int,rx(r'MAX_JSON_STREAM_STRING_BUFFER_SIZE: Int64 = ([\d *]+)',source(R)[0]).split('*')))
    fn=Fn(R,'StringBuffer.appendAll','cSize > MAX_JSON_STREAM_STRING_BUFFER_SIZE - size','grow(size + cSize)')
    fn.prove('stream_bulk_limit',And(i>=0,i<=limit,n>=0),(n<=limit-i)==(i+n<=limit),(n<limit-i)==(i+n<=limit),
             'pre-subtracted guard accepts exact remaining budget','exclude exact fit')
    fn=Fn(R,'StringBuffer.append','size >= MAX_JSON_STREAM_STRING_BUFFER_SIZE','grow(size + 1)','size++')
    fn.prove('stream_scalar_limit',And(i>=0,i<=limit),(i<limit)==(i+1<=limit),(i<=limit)==(i+1<=limit),
             'append and unit bulk guard coincide','admit byte after limit')
    fn=Fn(R,'StringBuffer.grow','if (newCapacity < minCapacity)','newCapacity = minCapacity')
    factor=1<<num(r'oldCapacity << (\d+)',fn)
    fn.prove('stream_string_grow',And(i>=0,i<=cap,n>cap,n<=limit),If(cap*factor<n,n,cap*factor)>=n,
             cap*factor>=n,'growth covers both live prefix and requested size','force doubling for large bulk write')

def writer(path,tag):
    st=Int('writerState')
    named=Bool('haveName')
    enum=rx(r'enum \w+WriterState \{(.*?)\}',source(path)[0])
    names=re.findall(r'\| (\w+)',enum)
    ea,aa,eo,ao,et,at=range(6)
    domain=And(st>=0,st<len(names),Implies(named,st==ao))
    fn=Fn(path,'beforeValue','if (!haveName)','haveName = false')
    branches=dict(re.findall(r'case (\w+) =>(.*?)(?=case |\Z)',fn,re.S))
    rejects=[names.index(k) for k,v in branches.items() if 'throw ' in v and 'if (!haveName)' not in v]
    updates={names.index(k):names.index(rx(r'stack\[stack.size - 1\] = (\w+)',v)) for k,v in branches.items() if 'stack[' in v}
    valid=And(Not(either(st,rejects)),Or(st!=ao,named))
    target=Or(either(st,[ea,aa,et]),named)
    fn.prove(tag+'_value_enabled',domain,valid==target,Not(either(st,rejects))==target,
             'only array, empty text or named object accepts value','bypass pending name check')
    updated=If(st==ea,updates[ea],If(st==et,updates[et],st))
    fn.prove(tag+'_value_step',And(domain,valid),updated==If(st==et,at,If(st==ao,ao,aa)),
             If(st==et,et,updated)==If(st==et,at,If(st==ao,ao,aa)),
             'successful value marks array or top-level text nonempty','forget top-level consumption')
    fn=Fn(path,'beforeName','if (haveName)','case _ => throw','stack[stack.size - 1] = NoEmptyObject')
    allowed=[names.index(k) for k in re.findall(r'case (\w+) =>',fn) if k!='_']
    fn.prove(tag+'_name_enabled',domain,And(either(st,allowed),Not(named))==And(st/2==1,Not(named)),
             either(st,allowed)==And(st/2==1,Not(named)),'name exactly in object with no pending key','permit repeated name')
    for typ,mark,close in [('Array',91,93),('Object',123,125)]:
        begin=Fn(path,'start'+typ,'beforeValue()')
        end=Fn(path,'end'+typ,'pop()','case _ => throw')
        initial=names.index(rx(r'put\((\w+)\)',begin))
        states=[names.index(k) for k in rx(r'case (\w+ \| \w+) =>',end).split(' | ')]
        pending=Not(named) if 'if (haveName)' in end else BoolVal(True)
        matching=And(either(st,states),pending)
        spec=And(st/2==initial//2,Not(named))
        end.prove(tag+'_end_'+typ.lower(),domain,matching==spec,And(st==initial,pending)==spec,
                  'matching empty or populated scope may close with no pending name','reject populated scope')
        filled=Bool('filled')
        top=If(filled,initial+1,initial)
        opening=char(rx('b'+B,begin))
        closing=char(rx('b'+B,end))
        begin.prove(tag+'_start_'+typ.lower(),True,And(either(top,states),bv(opening)==mark,bv(closing)==close),
                    either(top+2,states),'push tag is closable before or after first member with matching delimiters','push another scope')

def build():
    numbers()
    reader()
    writer(A,'json_writer')
    cap=const(A,'DEFAULT_CAPACITY')
    threshold=const(A,'FLUSH_THRESHOLD')
    i,n=Ints('curPos count')
    fn=Fn(A,'jsonValue','value.size > JsonWriter.FLUSH_THRESHOLD','curPos + value.size > JsonWriter.DEFAULT_CAPACITY - 1')
    fn.prove('json_raw_fit',And(i>=0,i<=cap,n>=0,n<=threshold),If(i+n>cap-1,0,i)+n<cap,
             If(i+n>cap,0,i)+n<cap,'buffered raw value leaves one spare slot','remove spare byte')
    fn=Fn(S,'writeEscapeAscii','w.curPos + ESCAPE_SIZE_2 > JsonWriter.DEFAULT_CAPACITY','w.curPos + ESCAPE_SIZE_6 > JsonWriter.DEFAULT_CAPACITY')
    for size in [2,6]:
        k=const(S,'ESCAPE_SIZE_'+str(size))
        fn.prove('stream_escape_fit_'+str(size),And(i>=0,i<=cap),If(i+k>cap,0,i)+size<=cap,
                 If(i+k-1>cap,0,i)+size<=cap,'escaped ASCII block fits after optional flush','reserve one byte too few')
    fn=Fn(A,'newlineWithIndent','buffer[curPos] = b curPos++ if (curPos >= buffer.size)')
    fn.prove('json_indent_wrap',And(i>=0,i<cap),If(i+1>=cap,0,i+1)==(i+1)%cap,
             If(i+1>cap,0,i+1)==(i+1)%cap,'indent loop preserves writable cursor','flush only past end')
    for ty,values in [('Bool',[4,5]),('Null',[4])]:
        f=Fn(V,'Bool.toJson','w.beforeValue()') if ty=='Bool' else Fn(A,'writeNullValue','beforeValue()')
        widths=list(map(int,re.findall(r'curPos \+= (\d+)',f)))
        for length in values:
            issue('indent_'+ty+str(length),i==1,n==cap-3,i+1+n<cap,i+1+n+widths[values.index(length)]>cap,
                  indent=n,start=i+1+n,end=i+1+n+length)
    fn=Fn(A,'put','stack.size >= MAX_JSON_STREAM_DEPTH')
    Fn(A,'startArray','curPos++ put(EmptyArray)')
    issue('late_push',i==const(K,'MAX_JSON_STREAM_DEPTH'),n==1,n+1>n,stack=i,before=n,after=n+1)
