from core import *
import ast
D=file('basic/DiagnosticEngine')
J=file('basic/DiagnosticJsonFormatter')
C=lambda name:J('DiagnosticJsonFormatter.'+name)
E=lambda name,line=None:D('DiagnosticEngine.'+name,line)
H=lambda name:D('CompilerDiagnosticHandler.'+name)
W=file('basic/WarningOptionMgr')
T=file('basic/DiagnosticTableTypes')
sev=['ERROR','WARNING','NOTE','HINT']
cats='LEX PARSE PARSE_QUERY CONDITIONAL_COMPILATION IMPORT_PACKAGE MODULE MACRO_EXPAND SEMA CHIR OTHER'.split()

def table(t,keys,prefix,index,labels=False):
    rows=dict(re.findall(r'case \w+\.'+prefix+r'(\w+) => "?(\w+)',t))
    result=IntVal(-1)
    for j,k in enumerate(keys):
        val=keys.index(rows[k].upper()) if labels else int(rows[k])
        result=If(index==j,val,result)
    return result

def build():
    a,b,n,i,j,k,depth=Ints('category first size index j severity depth')
    valid=And(a>=0,a<10,b>=0,b<10)
    active,enabled,buffer,disabled,suppressed,unused,present,saved,default= Bools('active enabled buffer disabled suppressed unused present saved default')
    for row,name,keys,prefix,old,new in [(T('DiagSeverityIndex'),'severity',sev,'DS_','WARNING => 1','WARNING => 2'),
                                         (D('DiagCategoryIndex'),'category',cats,'','PARSE => 1','PARSE => 2')]:
        prove(row,name+'_order','index is a strict order embedding including adjacent ranks',old,new,
              lambda t:table(t,keys,prefix,a)<table(t,keys,prefix,b),a<b,And(a>=0,b>=0,a<len(keys),b<len(keys)))
    prove(H('ShouldSaveDiagnosticCategory'),'saved_categories','query diagnostics alone bypass the category set',
          'DiagCategory.PARSE |','DiagCategory.PARSE_QUERY |',
          lambda t:Or(*[a==cats.index(x) for x in re.findall(r'DiagCategory\.(\w+)',t)]),a!=2,valid)
    prove(H('CanBeEmitted'),'category_cutoff','categories up to and including first error survive','<=','<',
          lambda t:Or(Not(present),t.op(r'category\) (.*?) Diag',a,b)),Not(And(present,b<a)),valid)
    inc=E('IncreaseErrorCount',1171)
    def transition(t):
        new=If(Or(Not(present),t.op(r'category\) ([<>]) index',b,a)),a,b)
        return new,If(t.op(r'category\) ([!=]=) index',new,a),i+t.n(r'\[index\] \+ (\d+)'),j)
    for name,old,new in [('earliest','> index','< index'),('published','== index','!= index')]:
        prove(inc,'error_'+name,'earliest category publishes its own incremented count',old,new,transition,
              (If(present,vmin(a,b),a),If(And(present,b<a),j,i+1)),And(valid,i>=0,j>=0,Implies(a==b,i==j)))
    def warn_prefix(t):
        return Sum(*[If(t.op(r'idx (.*?) last\)',p,b),If(p==a,1,0),0) for p in range(10)])
    prove(E('GetWarningCount'),'warning_prefix','one contribution exactly within the visible category prefix','idx <=','idx <',
          warn_prefix,If(b>=a,1,0),valid)
    limit,printed=BitVecs('limit printed',64)
    def emit(t):
        stop=t.op(r'PrintCount\(\) ([><=]+) limit',printed,limit,True)
        allow=And(enabled,Not(And(present,stop)))
        error=t.op(r'diagSeverity (..) DiagSeverity',k,0)
        return (allow,If(And(allow,error),printed+1,printed),And(allow,Not(error)))
    cap=H('EmitDiagnose').need('IncreaseErrorPrintCount()', 'IncreaseWarningPrintCount()')
    prove(cap,'error_cap','bounded error emission preserves cap with equality and zero limit','>= limit','> limit',emit,
          lambda v:And(ULE(v[1],limit),v[0]==And(enabled,ULT(printed,limit))),And(present,ULE(printed,limit),k==0))
    prove(cap,'severity_counter','allowed warnings leave printed errors unchanged','== DiagSeverity','!= DiagSeverity',
          emit,(BoolVal(True),printed,BoolVal(True)),And(k==1,enabled,Or(Not(present),ULT(printed,limit))))
    prove(cap,'optional_limit','absent limit never suppresses enabled diagnostics','!diag.GetIsEmitter()','diag.GetIsEmitter()',
          lambda t:And(enabled if '!diag.GetIsEmitter()' in t else Not(enabled),Or(Not(present),ULT(printed,limit))),
          enabled,Not(present))
    # After the previous-key filter, category dedup runs only for non-default ranges.
    f,g,r,s,c,d,x,y=BitVecs('f g r s c d message oldMessage',64)
    keys={'oldPos.fileID == pos.fileID':f==g,'oldPos.line == pos.line':r==s,'oldPos.column == pos.column':c==d,'oldStr == str':x==y}
    for field in ['fileID','line','column','message']:
        atom=list(keys)[['fileID','line','column','message'].index(field)]
        prove(D('DiagnosticHandler.HasPrevDiag'),'previous_'+field,'full location plus message is the exact previous key',
              atom,'true',lambda t:t.pred(r'if \((.*?)\) \{ found',dict(keys,true=True)),Concat(f,r,c,x)==Concat(g,s,d,y))
    prove(D('Diagnostic.=='),'category_key','category set distinguishes severity on identical spans','&&','||',
          lambda t:t.op(r'range\) (..) diagSeverity',f==g,a==b),Not(Or(f!=g,a!=b)))
    prove(H('SaveCategoryDiagnostic'),'dedup_order','two equal insertions prepend at most one item','if (success)','if (!success)',
          lambda t:count(*[(u if 'if (success)' in t else Not(u)) for u in (Not(present),BoolVal(False))]),
          If(present,0,1))
    handler=H('HandleDiagnose')
    def accepted(t):
        t.need('if (HasPrevDiag','if (!CanBeEmitted','SetPrevDiag')
        return And(Not(present),Or(default,saved if 'if (!SaveDiagnostics' in t else Not(saved)),active)
    prove(handler,'dispatch_dedup','saved or default diagnostic survives both filters only on a new key',
          '!SaveDiagnostics','SaveDiagnostics',accepted,Not(Or(present,Not(active),And(Not(default),Not(saved)))))
    prove(handler,'defer_categories','lexer parser and CHIR defer rendering after counting',
          '== DiagCategory.CHIR','== DiagCategory.SEMA',
          lambda t:And(accepted(t),Not(Or(*[a==cats.index(c) for c in re.findall(r'== DiagCategory\.(\w+)',t)]))),
          And(accepted(handler),a!=0,a!=1,a!=8),valid)
    def sort_key(t):
        pairs=re.findall(r'(\w+)Range\.(\w+) < (\w+)Range\.\w+\) \{ Ordering.(\w+)',t)
        env={('left','begin'):i,('left','end'):a,('right','begin'):j,('right','end'):b}
        out=IntVal(0)
        for l,h,r,o in reversed(pairs):
            out=If(env[l,h]<env[r,h],-1 if o=='LT' else 1,out)
        return out
    prove(H('sortedDiagnostics').need('stable: true'),'stable_span_order','lexicographic begin then end with stable equal keys',
          'Ordering.LT','Ordering.GT',sort_key,If(i!=j,If(i<j,-1,1),If(a==b,0,If(a<b,-1,1))))
    def routing(t):
        warn=t.op(r'diagSeverity (..) DiagSeverity',k,1)
        veto=t.pred(r'if \((disableWarning.*?)\) \{ return',{'disableWarning':disabled,
            'isWarningSuppressed(diagnostic.warnGroup)':suppressed,'IsSupressedUnusedMain(diagnostic)':unused})
        return If(Not(enabled) if 'if (!enableDiagnose)' in t else enabled,0,
                  If(buffer,1 if 'buffer.add(diagnostic)' in t else 0,
                     If(And(warn,veto),0,If(active,2,If(present,3,0)))))
    diag=E('HandleDiagnostic')
    for name,old,new in [('body','buffer.add(diagnostic) return','return'),('disable','!enableDiagnose','enableDiagnose'),
                         ('warning','disableWarning ||','disableWarning &&'),('error','== DiagSeverity','!= DiagSeverity')]:
        prove(diag,'dispatch_'+name,'body buffering precedes warning policy, transaction and handler selection',old,new,routing,
              If(enabled,If(buffer,1,If(Or(k!=1,And(Not(disabled),Not(suppressed),Not(unused))),If(active,2,If(present,3,0)),0)),0),
              And(k>=0,k<=3))
    prove(E('IsSupressedUnusedMain'),'unused_main','both the group switch and matching kind are necessary','&&','||',
          lambda t:t.op(r'MAIN\) (..) diagnostic',suppressed,unused),Not(Or(Not(suppressed),Not(unused))))
    prove(E('isWarningSuppressed'),'negative_group','negative index never reaches unsigned lookup','< 0','<= 0',
          lambda t:If(t.op(r'index ([<=]+) 0',i,0),False,suppressed),And(i>=0,suppressed))
    for name in ['IsSuppressed','UpdateFlag']:
        prove(W('WarningOptionMgr.'+name),'flags_'+name,'only in-bounds flag indices reach the array','>=','>',
              lambda t:Not(t.op('index ([>=]+) UInt64',i,n)),i+1<=n,And(i>=0,n>=0))
    prove(E('DisableDiagnose'),'disable_nesting','a disable adds depth and turns off active reporting','disableDiagDeep++','disableDiagDeep--',
          lambda t:(depth+t.step('disableDiagDeep'),And(enabled,depth+t.step('disableDiagDeep')<=0)),(depth+1,BoolVal(False)),depth>=0)
    def enable(t):
        h=If(t.op(r'Deep ([>=]+) 0',depth,0),depth+t.step('disableDiagDeep'),depth)
        return h,And(t.op(r'Deep ([!=]=) 0',h,0),Not(enabled))
    prove(E('EnableDiagnose',1437),'enable_floor','enable saturates at zero and clears only at outermost level',
          'Deep >','Deep >=',enable,(vmax(depth-1,0),And(depth<=1,Not(enabled))),depth>=0)
    for row,field,tag in [(D('DiagnosticBuilder.Emit'),'emitted','emit'),(E('close'),'closed','close')]:
        prove(row,'once_'+tag,'two calls permit only a single first transition',field+' = true',field+' = false',
              lambda t:count(Not(active),Not(Or(active,t.flag(field+' = ')))),If(active,0,1))
    for row,var,tag in [(E('ConsumeStoredDiags'),'storedDiags','stored'),(E('TakeBodyEmissions'),'buffer','body')]:
        row.need(var+'.toArray()')
        prove(row,'drain_'+tag,'successive snapshots neither duplicate nor lose queued entries',var+'.clear()','',
              lambda t:n+If(t.has(var+'.clear()'),0,n),n,n>=0)
    for row in ('Commit','ClearTransaction'):
        prove(E(row),'transaction_'+row,'transaction teardown removes both maps for this thread alone',
              'transactionMap.remove(threadId)','transactionMap.remove(otherId)',
              lambda t:(i!=If(t.has('transactionMap.remove(threadId)'),a,b),i!=a if t.has('isInTransaction.remove(threadId)') else BoolVal(True)),
              (i!=a,i!=a),a!=b)
    prove(E('CheckRange'),'range_error_gate','nonzero spans bypass checks and early phases force zero checks',
          'LEX || cate','LEX && cate',
          lambda t:And(Or(active,enabled),Or(t.op(r'LEX (..) cate',a==0,a==1),And(i==0,j==0))),
          And(Or(active,enabled),Or(a<2,i+j==0)),And(valid,i>=0,j>=0))
    prove(E('CheckZeroRange'),'zero_range_status','in recoverable mode either zero endpoint sets the range error',
          '||','&&',lambda t:t.op(r'Zero\(\) (..) range',active,enabled),count(active,enabled)>0)
    prove(D('Diagnostic.InsertArguments'),'placeholder_index','valid zero-based argument references only','>= arguments','> arguments',
          lambda t:Not(Or(i<0,t.op(r'argumentIndex ([>=]+) arguments',i,n))),And(i+1>0,i+1<=n),n>=0)
    prove(D('Diagnostic.HandleBadOtherHints'),'hint_migration','each step decreases unprocessed hints by one and moves foreign hints',
          '== mainHint','!= mainHint',
          lambda t:(If(t.op('fileID (..) mainHint',f,g),n-i-t.step('idx'),n-i-1),Not(t.op('fileID (..) mainHint',f,g))), (n-i-1,f!=g),And(i>=0,n>i))
    formats()

# Use ASCII byte values for single-byte output, reserving disjoint tags for
# short escapes and four-nibble Unicode escapes. No Unicode decoder assumptions.
def escaped(t,x):
    cutoff=t.n(r'value < (0x\w+?)u8')
    digits=t.n(r'len: (\d+)')
    out=If(x<cutoff,256*digits+x,x)
    for k,v in reversed(re.findall(r"""case (b'.*?') => Some\(("(?:\\.|[^"])*")\)""",t)):
        val=ast.literal_eval(v)
        if len(val)!=2 or val[0]!='\\': raise ValueError(v)
        out=If(x==ast.literal_eval(k)[0],256+ord(val[1]),out)
    return out

def formats():
    i,j,n,s,k,col,start,end,lo,hi=Ints('i j n severity category column start end lo hi')
    zero,cross,manager,exists,validL,validH,cr,first,second=Bools('zero cross manager exists validL validH cr first second')
    for name,labels,prefix,key,old,new in [('jsonSeverity',sev,'DS_',s,'"warning"','"note"'),('jsonCategory',cats,'',k,'"macro_expand"','"other"')]:
        prove(J(name),name+'_decode','JSON label uniquely decodes to the input enum',old,new,
              lambda t:table(t,labels,prefix,key,True),key,And(key>=0,key<len(labels)))
    prove(J('jsonWarnGroup'),'json_group','ordinary group lookup is confined to the descriptor table','< warnGroup','<= warnGroup',
          lambda t:And(i>=0,t.op('index ([<=]+) warn',i,n)),And(i+1>0,i+1<=n),n>=0)
    def offset(t):
        invalid=t.pred(r'if \((.*?)\) \{ return None',{'pos.line < 1':i<1,'pos.line > source.lineOffsets.size':i>n,
            'pos.line >= source.lineOffsets.size':i>=n,'pos.column < 1':col<1})
        tail=If(And(i<n,end>start,cr),end+t.step('end'),end)
        return If(Or(invalid,t.op('column - 1 ([>=]+) end',col-1,tail-start)),-1,start+col-t.n(r'start \+ \(pos.column - (\d+)'))
    for tag,old,new in [('bounds','line >','line >='),('crlf','end--','end++'),('exclusive','1 > end','1 >= end'),('origin','start + (pos.column - 1','start + (pos.column - 0')]:
        last=end-If(And(cr,i<n,start<end),1,0)
        prove(C('byteOffset'),'span_'+tag,'one-based UTF-8 byte column maps through CRLF up to exclusive line end',
              old,new,offset,If(And(i>0,i<=n,col>0,start+col<=last+1),start+col-1,-1),And(n>=1,start>=0,start<=end))
    def span(t):
        bad=t.pred(r'if \((.*?)\) \{ return "null"',{'range.HasZero()':zero,'id != range.end.fileID':cross,
            'diag.HasSourceManager()':manager,'diag.GetSourceManager().IsSourceFileExist(id)':exists})
        return Not(Or(bad,Not(validL),Not(validH),t.op(r'hi ([<=]+) lo',hi,lo)))
    for tag,old,new in [('foreign','id != range.end.fileID || ',''),('empty','hi <','hi <='),('source','!diag.HasSourceManager() || ','')]:
        prove(C('spanJson'),'span_null_'+tag,'nullable span accepts ordered same-file offsets including insertions',old,new,
              span,And(Not(zero),Not(cross),manager,exists,validL,validH,hi-lo>=0),And(lo>=0,hi>=0))
    prove(C('fileJson'),'file_lookup','path emission requires manager and successful existence predicate','&&','||',
          lambda t:t.op(r'Manager\(\) (..) diag',manager,exists),count(manager,exists)==2)
    prove(C('fixJson'),'first_edit_set','first nonempty of two help alternatives wins even for deletion',
          'if (help.substitutions','if (!help.substitutions',
          lambda t:If(first if 'if (help.' in t else Not(first),1,If(second if 'if (help.' in t else Not(second),2,0)),
          If(And(Not(first),Not(second)),0,If(first,1,2)))
    row=C('FormatDiagnosticsToJson').need('HashSet<Range>()','callers[target].add(site)','blocked = sites.size')
    def links(t):
        def add(site):
            return And(Not(t.op('diagSeverity (..) DiagSeverity',s,0)),site!=0,
                       t.op(r'HasZero\(\) (..) target',lo!=0,lo!=site))
        return If(k==0,count(add(i),And(add(j),j!=i)),0)
    prove(row,'blocked_callers','two linked sites count once per distinct nonzero external caller and only for errors',
          '&& target','|| target',links,
          If(And(s==0,k==0,lo!=0),count(And(i!=lo,i!=0),And(j!=lo,j!=0,i!=j)),0))
    hdr=C('AssembleDiagnosticJsonString')
    prove(hdr,'schema_envelope','empty batch has no envelope and nonempty batch uses version two',r'\": 2',r'\": 1',
          lambda t:If(And(n==0,t.has('return ""')),0,t.n(r'schema_version\\": (\d+)')),If(n>0,2,0),n>=0)
    prove(C('structuredFields'),'schema_consistency','entries and envelope agree on schema for every nonempty batch',r'\": 2',r'\": 3',
          lambda t:If(n>0,t.n(r'schema_version\\": (\d+)'),0),If(n==0,0,hdr.n(r'schema_version\\": (\d+)')),n>=0)
    for row in ['FormatHintsJson','FormatDiagnosticDiagHelpJson','FormatDiagnosticNotesJson','FormatDiagnosticHelpsJson']:
        prove(C(row),'separator_'+row,'separator iff an additional array element follows','size - 1','size - 0',
              lambda t:Not(i==n-t.n(r'size - (\d+)')),i+1<n,And(i>=0,i<n))
    prove(C('AssembleDiagnosticsJsonString'),'entry_separator','each entry except the first receives a leading comma','idx ==','idx !=',
          lambda t:Not(t.op('idx (..) 0',i,0)),i>0,And(i>=0,i<n))
    esc=fn('basic/StringConvertor','escapeForJson')
    raw=Int('raw')
    def spec(x):
        code=If(x<32,1024+x,x)
        for byte in [8,9,10,12,13,34,92]:
            code=If(x==byte,256+ord(json.dumps(chr(byte))[2]),code)
        return code
    for name,old,new in [('controls','0x20','0x1f'),('slash',r"""b'\\'""",r"""b'/'"""),('unicode','len: 4','len: 3')]:
        prove(esc,'escape_'+name,'JSON control, slash and quote encoding agrees with independent byte specification',
              old,new,lambda t:escaped(t,raw),spec(raw),And(raw>=0,raw<256))
    prove(J('jsonEscape'),'escape_residual','second pass preserves printable bytes and encodes remaining controls',
          'byte >=','byte >',lambda t:If(t.op('byte ([>=]+) 32',raw,32),raw,1024+raw),If(raw<32,1024+raw,raw),And(raw>=0,raw<=255))
    prove(J('jsonEscape'),'escape_nibbles','hex slice indices are in range and reconstruct each residual control',
          'byte % 16','byte % 15',lambda t:(raw/t.n('byte / (\\d+)'),raw%t.n('byte % (\\d+)')),
          lambda v:And(v[0]>=0,v[0]<16,v[1]>=0,v[1]<16,16*v[0]+v[1]==raw),And(raw>=0,raw<32))
    # Compose individual field call sites with the extracted encoder. Includes
    # both structured replacement text and legacy display fields.
    J('jsonQuote').need('jsonEscape(value)')
    for row,call in [('FormatPostionJson','jsonEscape(fileStr)'),('FormatHintJson','jsonEscape(hint.str)'),
                     ('FormatSubstitutionJson','jsonEscape(substitution.str)'),('FormatDiagnosticMainContentJson','jsonEscape(diagnostic.errorMessage)'),
                     ('FormatDiagnosticSubDiagJson','jsonEscape(subDiag.subDiagMessage)'),('appendField','jsonEscape(value)'),
                     ('fixJson','jsonQuote(edit.str)'),('structuredFields','jsonQuote(arg)')]:
        prove(C(row),'quoted_'+row,'embedded ASCII bytes use JSON escapes and non-special bytes survive',
              call,call.split('(')[1][:-1],lambda t:If(t.has(call),escaped(esc,raw),raw),spec(raw),And(raw>=0,raw<128))
