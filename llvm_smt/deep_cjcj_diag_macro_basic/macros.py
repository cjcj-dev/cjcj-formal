from core import *
T=file('macro/TokenSerialization')
V=file('macro/MacroEvaluation')
W=file('macro/MacroWorkerProtocol')
K=file('macro/MacroCommon')
M=file('basic/MacroCallDiagInfo')
A=file('macro/MacroExpansionCache')
B=file('macro/MacroMsgFormatStructs')
def write(t,x):
    shifts=re.findall(r'out.add\(UInt8\(\(?UInt64\(value\)(?: >> (\d+)\))? & (0x\w+)\)\)',t)
    if len(shifts)*8!=x.size(): raise ValueError(shifts)
    return [low(LShR(x,int(s or 0))&int(m,0),8) for s,m in shifts]
def read(t,buf):
    shifts=[0]+list(map(int,re.findall(r'<< (\d+)',t)))
    if len(shifts)!=len(buf): raise ValueError(t)
    result=bv(0,8*len(buf))
    for x,s in zip(buf,shifts):
        result=result|(zext(x,result.size())<<s)
    return result
def wire_guard(t,f,r,c):
    lim=2**31
    return Not(Or(t.op(r'file ([>=]+) UInt64',f,bv(2**32-1),True),
                  t.op(r'line ([<=]+) Int64',r,-lim),t.op(r'line ([>=]+) Int64',r,lim-1),
                  t.op(r'column ([<=]+) Int64',c,-lim),t.op(r'column ([>=]+) Int64',c,lim-1)))
def build():
    for width in [16,32]:
        x=BitVec('word',width)
        writer=T('appendUInt'+str(width))
        prove(writer,'little_endian_'+str(width),'byte serialization equals little-endian word decomposition',
              '>> 8','>> 7',lambda t:Concat(*reversed(write(t,x))),x)
        for prefix in ['read','readNative']:
            reader=T(prefix+'UInt'+str(width))
            prove(reader,prefix+str(width)+'_inverse','decode the actual encoder at every input bit pattern',
                  '<< 8','<< 9',lambda t:read(t,write(writer,x)),x)
            if prefix=='read':
                i,n=Ints('cursor length')
                prove(reader,'cursor_'+str(width),'read advances to first unread byte within a complete record',
                      '+= '+str(width//8),'+= 1',lambda t:n-(i+t.n(r'value \+= (\d+)')),n-i-width//8,And(i>=0,n>=i+width//8))
    x=BitVec('wire',32)
    for prefix in ['read','readNative']:
        prove(T(prefix+'Int32'),prefix+'_sign','signed extension preserves negative coordinates',
              'Int64(Int32','Int64(UInt32',lambda t:sext(x) if 'Int64(Int32' in t else zext(x),
              If(Extract(31,31,x)==1,zext(x)-2**32,zext(x)))
    f,r,c=BitVecs('file line column',64)
    position=T('appendPosition').need('throw IllegalArgumentException')
    fits=And(zext(low(f,32))==f,sext(low(r,32))==r,sext(low(c,32))==c)
    for sgn,tr in [('file','>'),('line','<'),('column','>')]:
        prove(position,'wire_'+sgn,'wire guard admits precisely the losslessly representable triples',
              sgn+' '+tr,sgn+' '+tr+'=',lambda t:wire_guard(t,f,r,c),fits)
    def fields(t):
        env={'file':f,'line':r,'column':c}
        return [low(env[k],32) for k in re.findall(r'appendUInt32\(out, UInt32\((\w+)\)',t)]
    prove(position,'position_roundtrip','unsigned file and signed line and column survive a full position record',
          'UInt32(column)','UInt32(line)',lambda t:tuple((zext if i==0 else sext)(v) for i,v in enumerate(fields(t))),
          (f,r,c),wire_guard(position,f,r,c))
    for idx,field in enumerate(['file_id','line','column']):
        def access(t):
            off=t.n(r'pos \+ (\d+)') if 'pos +' in t else 0
            return (zext if t.has('): UInt32') else sext)(fields(position)[off//4])
        prove(B('MacroMsgFormat_Position.'+field),'worker_'+field,'worker accessor recovers field at the native wire offset',
              ['pos, 0u32','pos + 4','pos + 8'][idx],['pos + 4, 0u32','pos + 8','pos + 4'][idx],access,(f,r,c)[idx],fits)
    index=BitVec('kind',16)
    indices=dict((name,int(i)) for name,i in re.findall(r'case TokenKind\.(\w+) => (\d+)',fn('lex/Tokens','TokenKindIndex')))
    text='\n'.join(source('packages/lex/src/Tokens.cj')[0]).split('let ALL_TOKEN_KINDS')[-1].split('public func TokenKindFromIndex')[0]
    order=re.findall(r'TokenKind\.(\w+)',text.split('= [')[-1])
    if [indices[k] for k in order]!=list(range(len(indices))): raise ValueError(len(order))
    fn('lex/Tokens','TokenKindFromIndex').need('ALL_TOKEN_KINDS[Int64(index)]')
    prove(W('workerTokens'),'worker_kind','all production token kind indices fit worker representation',
          'UInt8(TokenKindIndex(token.kind))','UInt8(TokenKindIndex(token.kind) & 127)',lambda t:zext(low(index,t.n(r'UInt(\d+)\(TokenKindIndex')),16) & (t.n(r'& (\d+)') if '&' in t else 65535),
          index,ULT(index,len(indices)))
    begin,end=BitVecs('begin end',96)
    def endpoints(t):
        values={'Begin':begin,'End':end}
        return tuple(values[key] for key in re.findall(r'positionBytes\(token\.(\w+)\(',t))
    prove(W('workerTokens'),'worker_cross_file','worker sends two independent complete endpoint triples',
          'token.End()','token.Begin()',endpoints,(begin,end),low(begin,32)!=low(end,32))
    prove(W('readWorkerTokens'),'worker_read_span','ordered worker endpoints survive token reconstruction',
          'entry.end()','entry.begin()',lambda t:tuple({'begin':begin,'end':end}[k] for k in re.findall(r'workerPosition\(entry\.(\w+)',t)),(begin,end))
    create=fn('macro/MacroMsgFormatWriteBindings','CreateToken')
    for name,method,slot,old,new in [('begin','AddStruct',2,'8u16','10u16'),('end','AddStruct',3,'10u16','8u16'),('delimiterNum','AddU32',4,'12u16','8u16')]:
        field=fn('macro/MacroMsgFormatReadBindings','MacroMsgFormat_Token.'+name)
        offset=4+2*create.n(method+r'\((\d+), '+name)
        vals=Array('slot',IntSort(),BitVecSort(96))
        prove(field,'worker_table_'+name,'table slot address agrees between writer and reader',old,new,
              lambda t:Select(vals,t.n(r'Get\w+\((\d+)u16')),Select(vals,offset))
    delimiter=BitVec('delimiter',32)
    readDelim=fn('macro/MacroMsgFormatReadBindings','MacroMsgFormat_Token.delimiterNum')
    prove(create,'worker_default','omitted delimiter agrees with reader default','1u32','0u32',
          lambda t:If(delimiter==t.n(r'delimiterNum, defaultValue: (\d+)'),bv(readDelim.n(r', (\d+)u32'),32),delimiter),delimiter)
    stream(indices)
    compose(indices)
    quotes()
    mapping()
    cache()

def stream(kinds):
    get=T('TokenSerialization.GetTokensBytes')
    i,n,j,len1,len2,kind,delim,finish=Ints('i n j len1 len2 kind delimiter finish')
    single,escaped,raw,raw2=Bools('single escaped raw raw2')
    prove(get,'escape_column','escape adjustment requires the additional byte in the token extent',
          'size ==','size !=',lambda t:If(And(escaped,i<=2**31-1,t.op('size (..) token.End',i+1+n,finish)),i+t.step('column'),i),
          If(And(escaped,finish-i-n==1),i+1,i),And(i>=0,i<2**31-1,n>=0,n<2**32))
    tok=K('GetTokenLenth')
    def lengths(t):
        sizes=[(kinds['NL'],1),(kinds['STRING_LITERAL'],n+t.n('doubleQuotesSize: Int64 = (\\d+)')),
               (kinds['RUNE_LITERAL'],n+t.n('doubleQuotesSize: Int64 = (\\d+)')+1),
               (kinds['JSTRING_LITERAL'],n+t.n('doubleQuotesSize: Int64 = (\\d+)')+1),
               (kinds['MULTILINE_STRING'],n+t.n('multiQuotesSize: Int64 = (\\d+)')),
               (kinds['MULTILINE_RAW_STRING'],n+(delim+1)*t.n(r'\* (\d+)'))]
        out=n
        for key,size in sizes: out=If(kind==key,size,out)
        return out
    for tag,old,new,key,extra in [('quoted',' = 2',' = 1','STRING_LITERAL',2),('multiline',' = 6',' = 5','MULTILINE_STRING',6),
                                  ('raw','* 2','* 1','MULTILINE_RAW_STRING',2*delim+2)]:
        prove(tok,'token_length_'+tag,'reconstructed width accounts for symmetric delimiters',old,new,lengths,n+extra,
              And(kind==kinds[key],delim>=0,delim<=65535,n>=0,n<2**32))
    # Fold parsed field operations into a cursor transformer. Position uses
    # the three UInt32 writes already checked above. Assume complete records.
    def encoded(t,l,israw):
        body=t.split('for (token in tokens)')[1]
        base,opt=body.split('if (token.kind ==')
        def size(s):
            return sum(int(w)//8 for w in re.findall(r'appendUInt(\d+)\(',s))+12*s.count('appendPosition(')
        return size(base)+l+If(israw,size(opt),0)
    def decoded(t,l,israw):
        body=t.split('while (idx < count)')[1]
        base,opt=body.split('if (kind ==')
        def size(s):
            return sum(int(w)//8 for w in re.findall(r'read(?:Native)?U?Int(\d+)\(',s))
        return size(base)+l+If(israw,size(opt),0)
    for label in ['Bytes','NativeBuffer']:
        reader=T('TokenSerialization.GetTokensFrom'+label)
        prove(reader,'stream_alignment_'+label,'two arbitrary adjacent records including optional delimiter stay aligned',
              'UInt16(','UInt32(',lambda t:decoded(t,len1,raw)+decoded(t,len2,raw2),
              encoded(get,len1,raw)+encoded(get,len2,raw2),And(len1>=0,len1<2**32,len2>=0,len2<2**32))
        prove(reader,'single_quote_'+label,'one-bit quote metadata survives integer field conversion','== 1u16','== 0u16',
              lambda t:If(single,get.n(r'isSingleQuote\) \{ (\d+)'),get.n(r'else \{ (\d+)u16'))==t.n('== (\\d+)u16'),single)
    for row in ['readString','readNativeString']:
        prove(T(row),'nonnull_'+row,'each non-NUL encoded byte contributes exactly one decoded byte',
              '== 0u8','== 1u8',lambda t:If(i==t.n(r'== (\d+)u8'),2,1)+j,j+1,And(i>0,i<256,j>=0))
    head=T('TokenSerialization.GetTokensBytesWithHead')
    prove(head,'frame_ceiling','total frame length fits the 32-bit prefix including the header','> 4294967295','>= 4294967295',
          lambda t:Not(t.op('bufferSize ([>=]+) 429',n+t.n(r'size \+ (\d+)'),t.n(r'bufferSize >=? (\d+)'))),
          n<=2**32-5,And(n>0,n<2**63-4))
    prove(head,'frame_copy','copy maps payload exactly after header without overrun','4 + idx','3 + idx',
          lambda t:t.n(r'rawPtr \+ (\d+) \+ idx')+i,lambda v:And(v>=4,v<n+4,v-4==i),And(i>=0,i<n))
    prove(W('isTextFrame'),'frame_prefix','TYPE marker only read for frames with at least five bytes','>= 5','> 5',
          lambda t:t.op('size ([>=]+) 5',n,5),n>max(map(int,re.findall(r'msg\[(\d+)\]',W('isTextFrame')))),n>=0)
    prove(W('installSdkResult'),'worker_status','only defined status codes can reach installation','!= 4','!= 5',
          lambda t:Or(*[i==int(k) for k in re.findall(r'status\(\) != (\d+)',t)]),And(i>=0,i<=4,i!=1))

def quotes():
    i,n,d,h,k,start,finish=Ints('cursor n depth interpolation kind start finish')
    escaped,other,at,modal,ident,pair,interp,hasParent=Bools('escaped other at modal ident pair interp hasParent')
    valid=And(i>=0,i<n)
    prove(V('tokenListFromRange'),'range_stream','sliced stream iteration respects both upper bounds','&&','||',
          lambda t:t.op('finish (..) idx',i<finish,i<n),i<vmin(finish,n),And(i>=start,start>=0,n>=0))
    prove(V('replaceTokenSpan'),'replace_progress','nonempty in-bounds replacement consumes exactly the removed span',
          'idx += count','idx -= count',lambda t:t.op('idx ([-+])=',start,d),lambda v:And(v>start,v<=n,n-v==n-start-d),
          And(start>=0,d>0,start+d<=n))
    prove(V('preprocessTokens'),'escape_peek','escape lookahead exists exactly before the final token','== inputTokens','!= inputTokens',
          lambda t:Not(t.op('idx (..) inputTokens',i,n-1)),i+1<n,valid)
    prove(V('hasMacroCallToEval'),'call_lookahead','at-sign dispatch requires a following identifier and excludes modal syntax',
          '>= inputTokens','> inputTokens',
          lambda t:And(Not(t.op('curIndex ([>=]+) input',i,n-1)),at,Not(escaped),Not(modal),ident),
          And(at,Not(Or(escaped,modal)),ident,n-i>=2),valid)
    bracket=V('skipBracketedTokens')
    def step(t):
        op=t.step('depth')
        close=Body(t.split('closeKind) {')[-1]).step('depth')
        return If(k==0,d+op,If(k==1,d+close,d))
    prove(bracket,'bracket_balance','open close and neutral tokens maintain unmatched opener count',
          'depth--','depth++',step,d+count(k==0)-count(k==1),d>0)
    prove(bracket,'bracket_stop','stop at first balance zero or end of stream','depth >','depth >=',
          lambda t:And(i<n,t.op(r'depth ([>=]+) 0',d,0)),And(n-i>=1,d>=1),And(i>=0,i<=n,d>=0))
    prove(V('skipAnnotationTokens'),'qualified_pair','qualified name dot consumes exactly one following identifier',
          'idx + 1 <','idx + 1 <=',lambda t:If(And(t.op(r'idx \+ 1 ([<=]+) tokens',i+1,n),ident),i+t.n(r'idx \+= (\d+)'),i),
          If(And(ident,n-i>=2),i+2,i),valid)
    t=V('MacroEvaluation.ProcessTokensInQuoteExpr')
    # One ordinary quote step. k encodes left, right, dollar, at or other.
    def quote(b):
        openBody=Body(b.split('tok.kind == TokenKind.LPAREN')[1].split('else if')[0])
        closeBody=Body(b.split('tok.kind == TokenKind.RPAREN')[1])
        op=And(k==0,Not(escaped) if '!= tok.End()' in openBody else escaped)
        cl=And(k==1,Not(escaped) if '!= tok.End()' in closeBody else escaped)
        after=d+If(op,openBody.step('balance'),If(cl,closeBody.step('balance'),0))
        leave=And(cl,h>0,b.op('balance ([<=]+) interpBalance',after,h))
        return after,If(leave,0,h),And(cl,b.op(r'if \(balance (..) 0',after,0))
    for tag,old,new in [('left','balance++','balance--'),('right','balance--','balance++'),
                        ('scope','balance < interp','balance <= interp'),('stop','if (balance ==','if (balance !=')]:
        cl=And(k==1,Not(escaped))
        prove(t,'quote_'+tag,'one quote step preserves nested interpolation and returns at the outer close',
              old,new,quote,(d+count(And(k==0,Not(escaped)))-count(cl),If(And(cl,h==d),0,h),And(cl,d==1)),
              And(d>0,h>=0,h<=d,Or(k==0,k==1)))
    prove(t,'unquote_marker','unescaped dollar and open parenthesis enter exactly the next depth',
          'interpBalance = balance + 1','interpBalance = balance + 0',
          lambda b:If(And(h==0,k==2,Not(escaped),i+1<n,pair,Not(other)),d+b.n(r'interpBalance = balance \+ (\d+)'),h),
          If(And(h==0,k==2,n-i>=2,pair,Not(Or(escaped,other))),d+1,h),And(valid,d>=1,h>=0,h<=d))
    prove(t,'unquote_child','child macro entry requires active interpolation and at-sign','interpBalance >','interpBalance >=',
          lambda b:And(b.op(r'interpBalance ([>=]+) 0',h,0),k==3),And(h!=0,k==3),h>=0)
    prove(t,'unquote_progress','child parser stutter advances cursor without skipping consumed tokens','== before','!= before',
          lambda b:If(b.op(r'value (..) before',finish,i),finish+b.step('curIndex.value'),finish),
          vmax(i+1,finish),And(valid,i<=finish,finish<=n))
    prove(K('hasEvenTrailingBackslashes'),'backslash_parity','a pair of trailing slashes leaves parity invariant',
          '% 2','% 3',lambda b:(i+2)%b.n(r'% (\d+)')==0,i%2==0,i>=0)
    prove(K('ProcessQuotaMarksForSingle'),'interpolation_braces','active closing brace leaves interpolation only at depth one',
          'leftCurlCount--','leftCurlCount++',lambda b:(h+Body(b.split('leftCurlCount > 0')[1]).step('leftCurlCount')==0),h==1,h>0)
    prove(K('getMultiRawStringValue'),'raw_delimiter_progress','each delimiter conflict reduces remaining possible longer conflicts',
          'count++','count--',lambda b:n-(d+b.step('count')),lambda v:And(v>=0,v<n-d),And(d>0,d<n))
    prove(V('macroContextParent'),'logical_parent','interpolation is transparent to logical parent depth',
          '(call.isForInterpolation)','(!call.isForInterpolation)',
          lambda b:If(interp if '(call.isForInterpolation)' in b else Not(interp),d,d+1),d+count(Not(interp)),d>=0)
    parent=fn('macro/MacroCallResolve','collectParentMacroName')
    prove(parent,'parent_stack','fresh child receives every ancestor and exactly one direct parent when present',
          'macCall.parentNames.add(parent.GetFullName())','',
          lambda b:If(hasParent,d*b.count('parentNames.add(name)')+b.count('parentNames.add(parent.'),0),If(hasParent,d+1,0),d>=0)
    prove(fn('macro/MacroCall','MacroCall.CheckParentContext'),'parent_report','only failed requests with reporting enabled generate an assertion',
          '!success &&','!success ||',lambda b:b.op('success (..) report',Not(pair),at),And(at,Not(pair)))

def mapping():
    p,q,u,v=BitVecs('p q u v',64)
    a,b,n,i=Ints('low high n i')
    call=fn('macro/MacroEvaluationClient','IsResultForMacCall')
    ident,coords,custom,current,match=Bools('ident coords custom current match')
    prove(call,'result_identity','matching name and coordinates still require matching file ID',
          'fileID !=','fileID ==',lambda t:And(ident,coords,Not(t.op('fileID (..) mi',p,q))),
          And(ident,coords,p==q))
    row=M('MacroCallDiagInfo.MapPos')
    prove(row,'map_foreign','custom, foreign and non-call lines in repacked mode bypass maps',
          'fileID !=','fileID ==',lambda t:Or(custom,t.op('fileID (..) pos',p,q),And(Not(current),u!=v)),
          Not(And(Not(custom),p==q,Or(current,u==v))))
    for name,cmp in [('FloorIndex','<='),('afterExactOrLowerBound','<')]:
        row=M('DescPositionMap.'+name)
        def bisect(t):
            mid=a+(b-a)/t.n(r'high - low\) / (\d+)')
            right=t.op(r'keys\[mid\] ([<=]+) key',p,q,True)
            return If(right,mid+1,a),If(right,b,mid)
        prove(row,'bisect_'+name,'half-open search shrinks and keeps the true partition point','] '+cmp+' key','] '+('<' if cmp=='<=' else '<=')+' key',
              bisect,lambda out:And(out[0]<=i,i<=out[1],out[1]-out[0]<b-a),
              And(a>=0,a<b,a<=i,i<=b,(a+(b-a)/2<i)==(ULE(p,q) if cmp=='<=' else ULT(p,q))))
    prove(M('DescPositionMap.lowerBound'),'map_floor','floor sentinel is rejected but element zero is admitted','index <','index <=',
          lambda t:Not(t.op('index ([<=]+) 0',i,0)),And(i>=0,i<n),And(i>=-1,i<n))
    prove(M('getMacroCallEndPos'),'mapped_delta','non-current-file mapping adds a saturating column distance','key >','key <',
          lambda t:If(t.op('key ([<>]) first',a,b),a-b,0),vmax(0,a-b),And(a>=0,b>=0,a<2**32,b<2**32))
    prove(M('getMacroCallEndPosForLsp'),'mapped_row','line crossing preserves row displacement relative to origin','end.line +=','end.line -=',
          lambda t:t.op('end.line (.)=',i,a-b),lambda z:z-i==a-b,And(a>b,b>=0,a<65536,i>=0,i<2**40))
    prove(fn('basic/DiagnosticEngine','DiagnosticEngine.FindMacroCallInfo'),'macro_floor','eligible key replaces the floor iff it improves the previous candidate',
          'entryKey <=','entryKey <',lambda t:If(And(t.op(r'entryKey ([<=]+) key',p,q,True),UGT(p,u)),p,u),
          If(UGT(p,q),u,If(ULT(u,p),p,u)),ULE(u,q))

def cache():
    n,i,j=Ints('slots cursor generation')
    c=A('independentExpansion')
    keys=['call.usedContext','call.parentMacroCall.isNone()','call.children.isEmpty()','call.parentNames.isEmpty()',
          'call.childMessages.isEmpty()','call.items.isEmpty()','call.assertParents.isEmpty()','call.pendingReports.isEmpty()','call.isForInterpolation']
    bits=Bools('context noParent leaf noNames noMessages noItems noAssertions noReports interpolation')
    prove(c,'independent_expansion','cacheable shape excludes contextual dependencies and pending effects',
          'call.parentMacroCall.isNone() && ','',lambda t:t.pred(r'return (.*) }',dict(zip(keys,bits))),
          count(Not(bits[0]),*bits[1:-1],Not(bits[-1]))==len(bits))
    prove(A('MacroExpansionCache.Lookup'),'version_guard','only a nonempty matching library version reaches lookup',
          '|| version','&& version',lambda t:Not(t.op(r'Empty\(\) (..) version',i==0,i!=j)),And(j!=0,i==j))
    store=A('MacroExpansionCache.Store')
    prove(store,'cache_epoch','a stale generation or duplicate key prevents publication','|| entries','&& entries',
          lambda t:Not(t.op(r'cacheGeneration (..) entries',i!=j,bits[0])),And(i==j,Not(bits[0])))
    capacity=Body('\n'.join(source(store.path)[0])).n(r'let expansionCache = MacroExpansionCache\((\d+)')
    prove(store,'cache_fifo','FIFO replacement wraps exactly at capacity','next + 1','next + 2',
          lambda t:(i+t.n(r'next \+ (\d+)'))%capacity,If(i==capacity-1,0,i+1),And(i>=0,i<capacity))
    prove(A('MacroExpansionCache.Clear'),'cache_invalidation','clear invalidates every in-flight key at the old generation',
          'generation++','generation += 0',lambda t:i+(t.step('generation') if 'generation++' in t else 0),
          lambda v:v>j,And(i==j,i>=0,i<2**63-1))

def compose(kinds):
    # Concrete record shape, symbolic payloads. Stitch together primitive
    # encoders and decoders instead of assuming that matching widths suffice.
    inputs=[]
    for num in range(2):
        f,r,c=BitVecs(f'f{num} r{num} c{num}',32)
        inputs.append((bv(kinds['MULTILINE_RAW_STRING' if num else 'STRING_LITERAL'],16),
                       BitVec(f'byte{num}',8),f,r,c,Bool(f'quote{num}'),BitVec(f'marks{num}',16) if num else bv(1,16)))
    pre=And(inputs[0][2]!=inputs[1][2],*[And(UGE(v,32),ULT(v,127),r>0,c>0,UGT(d,0)) for _,v,f,r,c,q,d in inputs])
    get=T('TokenSerialization.GetTokensBytes').need('for (byte in valueBytes) { out.add(byte) }','UInt32(tokens.size)','UInt32(valueBytes.size)')
    def encode(t):
        data=[]
        def put(word):
            data.extend(write(T('appendUInt'+str(word.size())),word))
        put(bv(len(inputs),32))
        for k,v,f,r,c,q,d in inputs:
            put(k)
            put(bv(1,32))
            data.append(v)
            fields={'begin.fileID':f,'begin.line':r,'column':c}
            for arg in t.g(r'appendPosition\(out, (.*?)\)').split(', '):
                put(fields[arg])
            put(If(q,bv(t.n(r'isSingleQuote\) \{ (\d+)'),16),bv(t.n(r'else \{ (\d+)u16'),16)))
            if k.as_long()==kinds[t.g(r'if \(token.kind == TokenKind.(\w+)')]: put(d)
        return data
    def decode(t,native=False):
        buf=encode(t)
        cursor=0
        def take(width):
            nonlocal cursor
            xs=buf[cursor:cursor+width//8]
            cursor+=len(xs)
            return read(T(('readNative' if native else 'read')+'UInt'+str(width)),xs)
        result=[take(32)]
        reader=T('TokenSerialization.GetTokensFrom'+('NativeBuffer' if native else 'Bytes'))
        kind_code=kinds[reader.g(r'if \(kind == TokenKind.(\w+)')]
        for _ in inputs:
            k=take(16)
            length=take(32)
            v=buf[cursor]
            cursor+=1
            f,r,c=take(32),take(32),take(32)
            q=take(16)==reader.n(r'== (\d+)u16')
            d=take(16) if simplify(k).as_long()==kind_code else bv(reader.n(r'delimiterNum: UInt32 = (\d+)'),16)
            result.extend([k,length,v,zext(f),sext(r),sext(c),q,d])
        return result+[IntVal(cursor-len(buf))]
    expected=[bv(2,32)]
    for k,v,f,r,c,q,d in inputs: expected.extend([k,bv(1,32),v,zext(f),sext(r),sext(c),q,d])
    for native in (False,True):
        prove(get,'two_records_'+('native' if native else 'array'),
              'complete two-record frame preserves payloads, different files, begins, quote bits and raw delimiter',
              'begin.line, column' if native else 'begin.fileID, begin.line',
              'begin.line, begin.line' if native else 'begin.fileID, column',
              lambda t:decode(t,native),expected+[IntVal(0)],pre)
    row=fn('macro/MacroProcess','shiftedPosition')
    a,b,c,x,y,z,f,g=Ints('line startRow tokenRow col startCol tokenCol file destFile')
    def shift(t):
        return (g if t.has('Position(start.fileID') else f,a+b-c,If(t.op('pos.line (..) tokenBegin',a,c),x+y-z,x))
    for name,old,new in [('file','Position(start.fileID','Position(pos.fileID'),('layout','pos.line ==','pos.line !=')]:
        prove(row,'rebase_'+name,'rebasing changes file and preserves relative line and first-line column displacement',
              old,new,shift,lambda out:And(out[0]==g,out[1]-b==a-c,If(a==c,out[2]-y==x-z,out[2]==x)),
              And(f!=g,a>=c,Implies(a==c,x>=z),*[And(i>0,i<2**32) for i in (a,b,c,x,y,z)]))
