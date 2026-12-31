#!/usr/bin/env python3
"""Separate SAT replay of production edge cases. No source mutations."""
import sys
sys.dont_write_bytecode=True
from core import *
from locations import P,D,S,U
from diagnostics import E,H,C
import macros as m
import structures as ds

reports=[]
def site(t,needle):
    lines,rows=source(t.path)
    end=next(r['end_line'] for r in rows if r['line']==t.line and r['qualified']==t.symbol)
    line=next(i for i in range(t.line,end+1) if needle in lines[i-1])
    return f'{t.path}:{line} ({t.symbol})'

def issue(title,sites,reason,fix,violation,**terms):
    model=check(violation,sat,title)
    def render(x):
        return str(model.eval(x,model_completion=True)) if is_expr(x) else str(x)
    example=', '.join(f'{k}={render(v)}' for k,v in terms.items())
    places='\n'.join(f'- `{site(*s)}`' for s in sites)
    reports.append(f'## {len(reports)+1}. {title}\n\n{places}\n\n{reason}\n\nZ3 SAT counterexample `{example}`.\n\nRecommended fix — {fix}\n')

def locations():
    x,y,z=BitVecs('x y z',64)
    h=P('Position.Hash32')
    def hash32(r,c): return (low(r,32)<<h.n(r'<< (\d+)'))^low(c,32)
    key=hash32(x,y)
    issue('Wide coordinates alias in macro maps',[(h,'return'),(P('Position.RestorePosFromHash'),'return'),
          (m.M('MacroCallDiagInfo.MapPos'),'let key ='),(m.M('DescPositionMap.put'),'entries[key] ='),
          (fn('macro/MacroProcess','RefreshTokensPosMap'),'pos.Hash32()')],
          'The current-file path uses a 32-bit hash as an identity and floor key. Two different tokens in the same file overwrite one entry. The inverse also loses row bits.',
          'Key the ordered map by full row and column. Include file identity where the map spans files.',
          And(x==1,y==1,z==65537,x!=z,key==hash32(z,y)),row1=x,row2=z,column=y,sharedKey=key)
    h=P('Position.Hash64')
    def hash64(f,r,c): return (f<<h.n(r'fileID << (\d+)'))^(r<<h.n(r'line\) << (\d+)'))^c
    issue('File and line overlap in macro interval keys',[(h,'return'),(E('RegisterMacroCallDiagInfo'),'let beginKey'),(E('FindMacroCallInfo'),'entryKey <= key')],
          'The interval search uses a lossy XOR hash for ordering and identity. Even two inline positions from distinct files can compare as the same key.',
          'Use file-partitioned ordered triples with CompareFileLineCol and explicit end bounds.',
          And(x==1,y==3,z==131073,hash64(x,bv(1),bv(1))==hash64(y,z,bv(1))),file1=x,row1=1,file2=y,row2=z,column=1,key=hash64(y,z,bv(1)))
    a,b=Ints('a b')
    plus=P('Position.addColumns')
    issue('Wide arithmetic can exceed Int64 before packing',[(plus,'column +'),(P('Position.subColumns'),'column -'),(D('MakeRange',97),'fixedEnd = begin +')],
          'Coordinate storage handles the full signed domain, but a foreign range end requests one extra column. Subtraction at Min has the same arithmetic hazard.',
          'Check the addition or subtraction before construction and return a range error. Compute relative deltas first when rebasing.',
          And(a==2**63-1,b==1,plus.op('column (.) width',a,b)>2**63-1,-a-1-b<-(2**63)),
          beginFile=1,endFile=2,column=a,width=b,requested=a+b,minimumMinusOne=-a-1-b)
    sub=P('Position.-',165)
    issue('Position subtraction admits negative file differences',[(sub,'fileID -'),(P('Position.SubAssign'),'fileID -='),(P('Position.+',149),'fileID +'),(P('Position.AddAssign'),'fileID +=')],
          'Component arithmetic does not check unsigned file bounds. The subtraction constructor also defaults the current-file flag while SubAssign preserves it.',
          'Define file arithmetic explicitly, check representability and make the flag behavior consistent for both subtraction forms.',
          And(a==1,b==2,sub.op('fileID (.) rhs',a,b)<0),left=a,right=b,fileDifference=a-b)
    row=D('Range.Hash',73)
    def hash_range(end):
        # Extract each shifted operand including its actual endpoint.
        out=x
        for endpoint,field,shift in re.findall(r'(begin|end)\.(fileID|line|column)\)? << (\d+)',row):
            operand=end if endpoint=='end' and field=='column' else x
            out=out^(operand<<int(shift))
        return out
    issue('Non-ARM range hash ignores the entire end',[(row,'return begin.fileID')],
          'This is a collision concentration risk. Equality still compares both endpoints. All six terms in this branch use the begin position.',
          'Use both endpoints in the hash combiner.',
          And(x==1,y==2,z==3,y!=z,hash_range(y)==hash_range(z)),beginColumn=x,endColumn1=y,endColumn2=z,sharedBegin='file 1 row 1',sharedHash=hash_range(y))
    arm=D('Range.Hash',65)
    # begin at file 1, row 1, column 1. A wide positive end column
    # places ones in the top 44 bits of HashForPosition.
    hashed=D('HashForPosition')
    def armword(c): return 1^(1<<hashed.n(r'line\) << (\d+)'))^(c<<hashed.n(r'column\) << (\d+)'))
    first=armword(bv(1))
    total=BV2Int(armword(x))+arm.n(r'= (0x\w+?)u64')+BV2Int(first<<6)+BV2Int(LShR(first,2))
    issue('ARM range hash addition exceeds UInt64',[(hashed,'pos.column'),(arm,'endHash +')],
          'The local sum can exceed the machine width. This hash helper lacks an explicit wrapping annotation. The overflow mode determines whether the invocation traps.',
          'Use explicit wrapping arithmetic within the hash helper.',And(x==2**44-1,total>=2**64),file=1,row=1,beginColumn=1,endColumn=x,sum=total)
    exist=S('SourceManager.IsSourceFileExist')
    fallback=S('SourceManager.GetSource')
    def offset(col):
        t=C('byteOffset')
        return If(t.op('column - 1 ([>=]+) end',col-1,0),-1,col-1)
    issue('Unknown source ID acquires a synthetic JSON span',[(exist,'return true'),(fallback,'sources.get(0)'),(C('spanJson'),'let source'),(C('fileJson'),'return jsonQuote')],
          'A missing ID returns true and GetSource falls back to the empty sentinel. At line 1 column 1 both byte offsets are valid on this empty buffer, so a synthetic location can render as an empty path and a real-looking zero-width span.',
          'Require membership and a real source before rendering a non-null path or byte span.',
          And(a==7,b==1,a>=b,exist.has('return true'),fallback.has('sources.get(0)'),offset(b)==0),id=a,sourceCount=b,row=1,column=1,lo=offset(b),hi=offset(b))
    row=S('SourceManager.IsInMacroCallSourceFile')
    h=U('GetHash')
    word=bv(h.n('fnvOffsetBasis = (\\d+)'))
    for c in b'a.macrocall': word=(word^c)*h.n('fnvPrime = (\\d+)')
    folded=zext(low(word,32)^Extract(63,32,word))
    issue('Sparse CJMP IDs fail the dense macro-file test',[(S('SourceManager.GetFileId'),'hash64 >>'),(row,'sources.size')],
          'Adding a.macrocall with isCjmpFile set in a fresh manager registers a sparse file ID. The number of entries is not an upper bound on keys.',
          'Keep the membership and suffix checks and remove the dense-ID test.',
          And(x==folded,row.op('fileID ([>=]+) UInt64',x,bv(2),True)),path='a.macrocall',id=x,registered=True,size=2)
    get=S('SourceManager.GetFileId')
    issue('An occupied file ID can be replaced by another path',[(get,'UInt64(sources.size)'),(get,'putSource(fileID'),(S('SourceManager.putSource'),'sources.remove')],
          'A manager with sentinel 0 and sparse key 2 chooses 2 for the next ordinary file. The old path can still point to that ID. This is a map-state witness, not a claim about a particular CJMP path producing 2. The public GetSources also exposes the mutable map.',
          'Allocate an unused nonzero key and check path ownership before replacing a folded ID.',
          And(a==2,b==2,a==b,get.has('UInt64(sources.size)'),S('SourceManager.putSource').has('sources.remove(fileID)')),occupied=a,size=b,allocated=b)
    row=S('SourceManager.GetContentBetween',330)
    issue('Cross-file content request slices the first file',[(S('SourceManager.GetContentBetween',326),'begin.fileID'),(row,'end < begin'),(row,'PosToOffset(end)')],
          'The inferred-file overload passes the first file ID. Ordering ignores file IDs. With both rows equal to 1, columns 1 and 2 select the first byte of buffer "a" even when the end belongs to another file.',
          'Check endpoint file identity in the inferred-file overload and define any intentional remapping in the explicit overload.',
          And(a==1,b==2,a!=b,Not(b<a),not row.has('begin.fileID'),b-1>a-1),beginFile=a,endFile=b,startOffset=a-1,endOffset=b-1)

def diagnostics():
    a,b,n,x,y=Ints('a b n x y')
    row=H('EmitDiagnose')
    reset=E('Reset')
    def admit(p,cap): return Not(row.op(r'PrintCount\(\) ([>=]+) limit',p,cap))
    after=If(reset.has('errorPrintCount = 0'),0,n)
    issue('Reset leaves the output cap exhausted',[(reset,'errorCount = 0'),(row,'GetErrorPrintCount()'),(C('FormatDiagnosticCountToJsonString'),'PrintedErrors')],
          'Reset clears category counts and diagnostic buffers but retains both printed counters. Reusing the engine after hitting the cap suppresses the first new error and can leave printed counts above totals.',
          'Reset both printed counters with the category state, or expose separate session-wide counters.',
          And(n==1,a==1,admit(0,a),Not(admit(after,a))),limit=a,oldPrinted=n,newErrors=0,newPrinted=after)
    handler=H('HandleDiagnose')
    issue('Standalone notes increase printed warnings',[(handler,'DS_WARNING'),(row,'IncreaseWarningPrintCount()')],
          'A directly submitted nondeferred note reaches the non-error branch even though only warnings increment the total warning count. This concerns standalone notes or hints, not nested notes.',
          'Check DS_WARNING explicitly before incrementing the printed warning counter.',
          And(a==2,b==0,admit(b,8),a!=1,a!=0,row.has('else { diag.IncreaseWarningPrintCount()')),
          severity='DS_NOTE',category='SEMA',warnings=count(a==1),printedWarnings=count(a!=0))
    previous=D('DiagnosticHandler.HasPrevDiag')
    previous_hit=And(a!=b,x==y,not previous.has('diagSeverity'))
    issue('Previous-message dedup can suppress a higher severity',[(previous,'oldPos.fileID'),(handler,'HasPrevDiag')],
          'Two messages at the same file, row and column with identical text have the same previous key even if a warning precedes an error. The second call returns before error counting.',
          'Include severity and diagnostic identity in the key or let an incoming error supersede a warning.',
          And(a==1,b==0,x==7,y==7,previous_hit,count(And(b==0,Not(previous_hit)))==0),position='(1,1,1)',firstSeverity=a,secondSeverity=b,messageId=x,errorsCounted=0)
    eq=D('Diagnostic.==')
    issue('Category dedup conflates distinct diagnostics',[(eq,'EqualForHash'),(H('SaveCategoryDiagnostic'),'add(diagnostic)'),(handler,'!SaveDiagnostics')],
          'A new message passes the previous-key filter, but equal non-default ranges and severity in one saved category collapse distinct kinds or messages into a single set entry. This matters when the policy is to retain distinct errors.',
          'Include kind and message arguments in category equality and update the hash accordingly.',
          And(a==4,b==5,a!=b,eq.op(r'range\) (..) diagSeverity',BoolVal(True),BoolVal(True)),not eq.has('errorMessage')),
          range='file 1 row 1 columns 1..2',category='SEMA',severity='error',message1=a,message2=b,retained=1)
    status=E('SetDiagnoseStatus')
    enable=E('EnableDiagnose',1437)
    issue('Nested enable can undo a hard disable',[(status,'hardDisable ='),(E('DisableDiagnose'),'disableDiagDeep++'),(enable,'enableDiagnose = true')],
          'SetDiagnoseStatus(false) followed by a balanced disable and enable leaves hardDisable true while enableDiagnose becomes true. HandleDiagnostic gates on the latter.',
          'Restore the previous enable state and keep the hard-disable gate authoritative at depth zero.',
          And(n==0,n+E('DisableDiagnose').step('disableDiagDeep')+enable.step('disableDiagDeep')==0,
              status.has('hardDisable = !enable'),enable.flag('enableDiagnose = '),not enable.has('hardDisable')),
          initialDepth=n,hardDisable=True,enabled=True)
    issue('The error cap is a check followed by a separate increment',[(row,'GetErrorPrintCount()'),(row,'IncreaseErrorPrintCount()'),(E('IncreaseErrorPrintCount'),'errorPrintCount++')],
          'Conditional on two concurrent calls sharing an emitter, both can pass before either increments. The body-worker buffering path avoids this schedule when replay is serialized.',
          'Serialize emission or reserve a print slot under one lock before output.',
          And(a==1,n==0,admit(n,a),admit(n,a),n+2>a,not row.has('synchronized(')),limit=a,read1=n,read2=n,emitted=n+2)
    issue('Warning reads and writes use different locks',[(E('IncreaseWarningCount'),'synchronized(mux)'),(E('GetWarningCount'),'synchronized(firstErrorCategoryMtx)')],
          'Conditional on concurrent use, a prefix sum can combine different generations. With first error PARSE, read LEX at zero, add LEX then PARSE, then read PARSE at one. The observed vector never existed, even though its sum alone is possible.',
          'Read and write warning counts under the same mutex with a consistent lock order.',
          And(a==0,b==1,a<b,E('IncreaseWarningCount').has('synchronized(mux)'),not E('GetWarningCount').has('synchronized(mux)')),
          observedLex=a,observedParse=b,states='(0,0) -> (1,0) -> (1,1)')
    fmt=D('Diagnostic.InsertArguments')
    value=a*fmt.n(r'position \* (\d+)')+b
    issue('Explicit placeholder can overflow before the bounds check',[(fmt,'position * 10'),(fmt,'argumentIndex < 0')],
          'An explicit decimal placeholder accumulates in Int64 before validating the argument index. This requires a malformed format template.',
          'Bound the accumulator by the argument count or check multiplication and addition before each digit.',
          And(a==922337203685477580,b==8,value>=2**63),template='%9223372036854775808$s',prefix=a,digit=b,requested=value)

def macro():
    a,b,n,v,i=Ints('a b n value i')
    writer=m.T('TokenSerialization.GetTokensBytes')
    reader=m.T('TokenSerialization.GetTokensFromBytes')
    native=m.T('TokenSerialization.GetTokensFromNativeBuffer')
    d=BitVec('delimiter',32)
    width=writer.n(r'UInt(\d+)\(token.delimiterNum')
    issue('Raw-string delimiter exceeds the native field width',[(writer,'UInt16(token.delimiterNum)'),(reader,'delimiterNum = UInt32'),(native,'delimiterNum = UInt32')],
          'The UInt32 delimiter has no 16-bit representability guard. Checked narrowing can reject this value and wrapping loses the high bit. The worker format has a 32-bit field.',
          'Reject oversized delimiters explicitly before encoding or version the native record to carry UInt32.',
          And(d==65536,zext(low(d,width),32)!=d),delimiter=d,lowBits=low(d,width),wireWidth=width)
    issue('Token count and value length narrow before the frame size check',[(writer,'UInt32(tokens.size)'),(writer,'UInt32(valueBytes.size)'),(m.T('TokenSerialization.GetTokensBytesWithHead'),'bufferSize >')],
          'Either collection size may exceed the UInt32 header width. The outer frame check occurs after encoding. This is a capacity boundary, not a claim that such allocations are common.',
          'Validate counts and the total encoded length before allocating or writing the payload.',
          And(a==2**32,a>=2**writer.n(r'UInt(\d+)\(valueBytes.size')),valueBytes=a,largestField=2**32-1)
    step=m.T('readUInt32').n(r'value \+= (\d+)')
    issue('Truncated token streams lack a remaining-length check',[(reader,'let count ='),(m.T('readUInt32'),'let b3'),(native,'let count ='),(m.T('readNativeByte'),'ptr + cursor.value')],
          'A nonempty short count header reaches a four-byte read. Array indexing may throw. The native pointer reader receives no length. Declared record counts and string lengths are trusted as well. No invalid memory access was executed.',
          'Pass a bounded slice or length to each decoder and validate the complete next field before advancing.',
          And(n==1,i==0,n>0,i+step>n),available=n,offset=i,needed=step)
    string=m.T('readString')
    issue('Embedded NUL does not round-trip literally',[(string,'byte == 0u8'),(m.T('readNativeString'),'byte == 0u8'),(writer,'out.add(byte)')],
          'Both readers expand a raw zero into backslash and digit zero, which also changes the derived end column. This may be intended normalization for token spelling.',
          'Specify the normalization at the ABI boundary or preserve the length-delimited bytes verbatim.',
          And(v==0,If(v==string.n(r'byte == (\d+)u8'),2,1)!=1),inputByte=v,inputLength=1,outputBytes='5c 30',outputLength=2)
    issue('The compact token record omits the end position',[(writer,'appendPosition(out'),(reader,'begin + GetTokenLenth'),(native,'begin + GetTokenLenth')],
          'Only the begin triple is serialized. The reconstructed end uses the begin file and row. Multiline and independent endpoints cannot round-trip in this format. The worker format carries both endpoints.',
          'Restrict the compact ABI to tokens whose ends are derivable or version it to carry both positions.',
          And(a==1,b==2,a!=b,writer.count('appendPosition(')==1,reader.has('begin + GetTokenLenth')),
          beginRow=a,originalEndRow=b,decodedEndRow=a)
    esc=m.V('isEscapedAt')
    issue('Escape lookup ignores the source file',[(esc,'escapePos == pos'),(P('Position.=='),'POSITION_LINE_COL_MASK')],
          'If the input stream combines files, an escaped at-sign can inhibit expansion at the same coordinates in another file.',
          'Compare file identity as well as line and column.',
          And(a==1,b==2,a!=b,esc.has('escapePos == pos'),not esc.has('fileID'),not P('Position.==').has('fileID')),
          escapedFile=a,otherFile=b,row=1,column=1,matched=True)
    quote=m.V('MacroEvaluation.ProcessTokensInQuoteExpr')
    issue('An unterminated quote can fall through at EOF',[(quote,'while (curIndex.value'),(quote,'balance++'),(m.V('MacroEvaluation.CreateMacroCallTree'),'ProcessTokensInQuoteExpr')],
          'The scanner returns Unit with a positive balance when input ends after an opener. The caller continues scanning without a local unmatched-delimiter result. An earlier or later parser may still diagnose the syntax.',
          'Return a termination status or document and enforce the balanced-input precondition.',
          And(i==1,n==2,i+quote.step('curIndex.value')==n,a==quote.step('balance'),a>0),tokens='QUOTE LPAREN',cursor=n,balance=a)
    shifted=fn('macro/MacroProcess','shiftedPosition')
    issue('Rebasing can overflow a representable final line',[(shifted,'pos.line + start.line')],
          'The intermediate sum exceeds Int64 even when the token offset is zero and the final line is representable.',
          'Compute the relative line and column deltas first with checked arithmetic.',
          And(a==2**63-1,b==1,a+b>=2**63,a+b-a==b),tokenLine=a,positionLine=a,startLine=b,intermediate=a+b,final=b)

def structures():
    a,b,n,i=Ints('a b n i')
    scope=ds.Q('ScopeArena.Append')
    issue('Scope IDs have no exhaustion guard',[(scope,'nextIndex++'),(scope,'ScopeId(UInt32(index))')],
          'The monotone Int64 index advances before narrowing. At this theoretical capacity boundary a checked conversion can fail after consuming an index, or wrapping can alias INVALID.',
          'Check capacity before incrementing, as SymbolId.Allocate does.',
          And(i==2**32,i>=2**scope.n(r'ScopeId\(UInt(\d+)'),i+scope.step('nextIndex')>i),index=i,nextIndex=i+1,low32=i%2**32)
    entry=ds.Q('ScopeArena.Entry')
    block=entry.const('SCOPE_BLOCK_SIZE')
    issue('An unissued ScopeId can index a missing block',[(entry,'dir.blocks'),(ds.Q('ScopeArena.Parent'),'Entry(id)')],
          'ScopeId is publicly constructible. An invalid raw ID in a new arena reaches a block access without a size check. Smaller unissued IDs may instead hit an empty option.',
          'Validate block bounds and publication before returning an entry or limit construction to arena-issued IDs.',
          And(i==128,n==1,i/block>=n),raw=i,blocks=n,requestedBlock=i/block)
    apply=ds.P('PSet.apply')
    slot=i-apply.n(r'version - (\d+)')
    issue('A negative version passes the upper-bound assertion',[(apply,'versionRaw ='),(apply,'currentStashes.size >'),(apply,'currentStashes[versionRaw]')],
          'VersionID is signed. The zero sentinel bypasses indexing, but negative versions reach a negative subscript even if assertions are enabled.',
          'Reject negative versions and check both bounds before indexing in every build.',
          And(i==-1,n==0,i!=0,n>slot,slot<0),version=i,stashCount=n,index=slot)
    merge=ds.P('PSet.merge',120)
    issue('Self-merge erases the persistent set',[(merge,'src.clear()')],
          'The snapshot iteration is alias-safe but the unconditional clear also clears the destination when source and destination are identical.',
          'Return early for self-merge or enforce distinct operands.',
          And(a==1,b==a,n==1,If(And(a==b,merge.has('src.clear()')),0,n)!=n),source=a,destination=b,before=n,after=0)
    replay=ds.P('PSet.applyOne')
    issue('Applied stash changes bypass the undo log',[(apply,'applyOne(entry)'),(replay,'data.add'),(ds.P('PSet.reset'),'last.size - 1')],
          'From an empty set insert a key, stash it, apply version 1 and reset. The replay mutates data directly so reset sees an empty log. This differs from an undoable replay contract.',
          'Log replay changes through insert and erase, or explicitly define apply as committing a new baseline.',
          And(a==0,b==1,n==0,If(replay.has('data.add(entry.data)'),b,a)!=a,not replay.has('checkIn(')),
          version=1,initialMembership=a,logAfterReplay=n,membershipAfterReset=b)
    result=ds.W('TaskResult.get')
    issue('Completed task result is single-consumer',[(result,'value.getOrThrow()'),(result,'value = None'),(ds.W('TaskResult.isCompleted'),'return completed')],
          'After a successful get the completed flag remains true while the stored value is empty. A second get cannot return the same value. This is a contract boundary if results are intentionally move-only.',
          'Document single consumption and track a consumed state or retain a shareable result.',
          And(a==1,b==If(result.has('value = None'),0,a),b==0,not result.has('completed = false')),
          calls=2,completed=a,valuePresent=b)

def render():
    locations()
    diagnostics()
    macro()
    structures()
    return """# Wave 36 source findings

The following SAT witnesses concern the original checkout. Run `python3 findings.py` to replay them separately from the negative controls. Each witness checks the indicated local transition or width under concrete inputs. A caller-contract boundary, a conditional race or a capacity limit does not establish a reachable compiler failure. Checked arithmetic may throw instead of silently truncating. The proofs in `run.py` cover the narrower properties stated in each pair.

Diagnostics and the source manager are in basic. There is no separate diag package in this checkout. The interner, arenas and bitsets are in ast. No additional discrepancy was found in the modeled codegen union-find transitions or the lex token-kind table. File-blind Position equality is intentional for line and column ordering. Findings identify places where that relation or a lossy hash can affect an identity-sensitive caller.

"""+'\n'.join(reports)
if __name__=='__main__':
    text=render()
    path=HERE/'FINDINGS.md'
    if sys.argv[1:]==['--write']: path.write_text(text)
    elif path.read_text()!=text: raise RuntimeError('findings drift')
    print(f'{len(reports)} source SAT witnesses replayed')
