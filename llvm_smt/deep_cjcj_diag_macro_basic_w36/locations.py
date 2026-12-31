from core import *
P=file('basic/Position')
D=file('basic/DiagnosticEngine')
S=file('basic/SourceManager')
U=file('basic/Utils')

def compact(b,f,r,c):
    return And(ULT(f,b.n(r'file < (\w+)')),r>=b.n(r'row >= (\d+)'),r<b.n(r'row < (\w+)'),
               c>=b.n(r'col >= (\d+)'),c<b.n(r'col < (\w+)'))
def pack(b,f,r,c,prev):
    b.need('wide = None } else { wide = WideCoordinates(file, row, col)')
    return (prev & bv(b.n(r'bits & \((\d+)u64')<<b.n(r'u64 << (\d+)'))) | (
        f<<b.n(r'file << (\d+)')) | (r<<b.n(r'row\) << (\d+)')) | c
def decode(b,x,wide,t):
    field=b.g(r'\{ p\.(\w+) \}')
    shift=b.n(r'bits >> (\d+)') if 'bits >>' in b else 0
    return If(wide,t[['file','row','col'].index(field)],LShR(x,shift)&b.n(r'& (0x\w+)'))
def lex(a,b):
    return Or(a[0]<b[0],And(a[0]==b[0],a[1]<b[1]))
def build():
    f,r,c,g,s,d,x,y,w=BitVecs('file row col otherFile otherRow otherCol bits otherBits width',64)
    a=(f,r,c); z=(g,s,d)
    b=P('Position.setCoordinates')
    fits=And(LShR(f,20)==0,LShR(r,22)==0,LShR(c,20)==0)
    for k,old,new in [('file','file < 0x100000','file < 0x100001'),('line','0x400000','0x400001'),
                      ('column','col < 0x100000','col < 0x100001'),('negative_row','row >= 0','row >= 1'),
                      ('negative_col','col >= 0','col >= 1')]:
        prove(b,'compact_'+k,'inline selection iff all three words fit unsigned fields',old,new,
              lambda t:compact(t,*a),fits)
    bits=pack(b,*a,x)
    wide=Not(compact(b,*a))
    prove(b,'packed_partition','concatenation preserves both flags and all coordinates','<< 42','<< 41',
          lambda t:pack(t,*a,x),Concat(Extract(63,62,x),low(f,20),low(r,22),low(c,20)),fits)
    prove(b,'packed_reuse','repacking replaces the entire previous payload','3u64','1u64',
          lambda t:pack(t,*a,x)==pack(t,*a,y),Extract(63,62,x)==Extract(63,62,y),fits)
    for i,(field,key,mask) in enumerate(zip(['fileID','line','column'],['file','row','col'],['0xfffff','0x3fffff','0xfffff'])):
        getter=P('Position.'+field)
        prove(getter,'decode_'+field,'packed and exceptional reads recover the original full-width field',mask,mask[:-1]+'e',
              lambda t:decode(t,bits,wide,a),a[i])
        prove(getter,'wide_'+field,'wide tuple overrides arbitrary stale inline bits','p.'+key,'p.'+['row','col','file'][i],
              lambda t:decode(t,x,wide,a),a[i],wide)
        def update(t):
            row=tuple(dict(fileID=f,line=r,column=c,value=w)[v] for v in t.g(r'setCoordinates\((.*?)\)').split(', '))
            new=pack(b,*row,x)
            return tuple(decode(P('Position.'+k),new,Not(compact(b,*row)),row) for k in ['fileID','line','column'])
        prove(getter,'replace_'+field,'field replacement preserves the other coordinates through representation changes',
              'value, ' if i==0 else ', value', 'fileID, ' if i==0 else ', '+field,update,a[:i]+(w,)+a[i+1:])
    cur=Bool('cur')
    prove(P('Position.isCurFile'),'current_flag','setting current-file is independent of status and payload','flag = 1u64 << 62','flag = 1u64 << 63',
          lambda t:If(cur,x|bv(1<<t.n(r'flag = 1u64 << (\d+)')),x&~bv(1<<t.n(r'flag = 1u64 << (\d+)'))),
          Concat(Extract(63,63,x),If(cur,bv(1,1),bv(0,1)),low(x,62)))
    for ignore in [True,False]:
        prove(P('Position.Mark'),'status_'+('ignore' if ignore else 'keep'),'change only bit 63',
              '<< 63' if ignore else '>> 1','<< 62' if ignore else '>> 2',
              lambda t:x|bv(1<<t.n(r'<< (\d+)')) if ignore else x&LShR(bv(-1),t.n(r'>> (\d+)')),
              Concat(bv(int(ignore),1),low(x,63)))
    prove(P('Position.GetStatus'),'read_status','current-file flag cannot mark an ignored location','>> 63','>> 62',
          lambda t:LShR(x,t.n(r'>> (\d+)'))!=0,x<0)
    both=And(fits,compact(b,*z))
    other=pack(b,*z,y)
    eq=And(r==s,c==d); lt=lex(a[1:],z[1:])
    for op,goal in [('==',eq),('<',lt)]:
        row=P('Position.'+op)
        def compare(t):
            mask=t.const(t.g(r'bits & (\w+)'))
            inline=t.op(r'MASK\) (==|<) \(',bits&mask,other&mask,True)
            fallback=t.op(r'column (==|<|>) rhs',c,d)
            return If(both,inline,And(r==s,fallback) if op=='==' else Or(r<s,And(r==s,fallback)))
        prove(row,'position_'+('equal' if op=='==' else 'before'),'line and column ordering ignores files and flags',
              'POSITION_LINE_COL_MASK','POSITION_FILE_LINE_COL_MASK',compare,goal)
    def widecmp(t):
        ret=IntVal(0)
        for code,u,v in [('c',c,d),('l',r,s),('f',f,g)]:
            lt1=t.op('l'+code+r' ([<>]) r'+code,u,v,code=='f')
            ret=If(u!=v,If(lt1,-1,1),ret)
        return ret
    goal=If(ULT(f,g),-1,If(f!=g,1,If(lt,-1,If(eq,0,1))))
    prove(P('Position.compareFileLineColWide'),'wide_order','unsigned file then signed line and column','ll < rl','ll > rl',widecmp,goal,Not(both))
    def filecmp(t):
        m=t.const(t.g(r'let l = bits & (\w+)'))
        return If(ULT(bits&m,other&m),-1,If(UGT(bits&m,other&m),1,0))
    prove(P('Position.CompareFileLineCol'),'packed_order','unsigned sort agrees with lexicographic triples','POSITION_FILE_LINE_COL_MASK','POSITION_LINE_COL_MASK',
          filecmp,goal,both)
    for op,key,sub,new,expected in [('<=','le','||','&&',Not(lex(z[1:],a[1:]))),('>','gt','<=','<',lex(z[1:],a[1:])),('>=','ge','<','<=',Or(eq,lex(z[1:],a[1:]))),('!=','ne','==','<=',Or(r!=s,c!=d))]:
        def rel(t):
            if op=='<=': return t.op(r'rhs (..)',lt,eq)
            return Not({'<':lt,'<=':Or(eq,lt),'==':eq}[t.g(r'this (\S+) rhs')])
        prove(P('Position.'+op),'position_'+key,'order duality on arbitrary signed locations',sub,new,rel,expected)
    for field,sign in [('addColumns','+'),('subColumns','-')]:
        prove(P('Position.'+field),field+'_inverse','defined width adjustment is reversible and preserves file and row',
              'column '+sign,'column '+('-' if sign=='+' else '+'),
              lambda t:(f,r,t.op(r'column (.) width',c,w)+(-w if sign=='+' else w)),a,
              And(c>=0,c<2**50,w>=0,w<2**50))
    prove(P('Position.IsZero'),'zero_sentinel','zero sentinel ignores file even for wide locations','&&','||',
          lambda t:t.op(r'0 (..) column',r==0,c==0),Concat(r,c)==0)
    prove(P('positionSignedInt64Bits'),'signed_bits','negative coordinate rebasing preserves all 64 bits',' + UInt64',' - UInt64',
          lambda t:If(x>=0,x,t.op(r'SIGN_BIT (.) UInt64',bv(t.const('POSITION_INT64_SIGN_BIT')),x-bv(1<<63))),x)
    def signed32(t):
        m=t.const(t.g(r'value % (\w+)'))
        rem=SRem(x,bv(m))
        return low(If(rem<0,rem+m,rem)&t.const(t.g(r'& (\w+)')),32)
    prove(P('positionSignedInt32Bits'),'signed_residue','normalization agrees with low bits including negatives','value % POSITION_UINT32_MODULUS','value % POSITION_UINT32_MASK',
          signed32,low(x,32))
    def hash32(t): return (low(r,32)<<t.n(r'<< (\d+)'))^low(c,32)
    for row,old,new,key in [(P('Position.Hash32'),'<< 16','<< 15','encode'),(P('Position.RestorePosFromHash'),'0xffff','0x7fff','restore')]:
        def rt(t):
            h=hash32(t if key=='encode' else P('Position.Hash32'))
            u=t if key=='restore' else P('Position.RestorePosFromHash')
            return zext(LShR(h,u.n(r'>> (\d+)'))),zext(h&u.n(r'& (0x\w+?)u32'))
        prove(row,'hash16_'+key,'restricted inverse on 16-bit line and column',old,new,rt,(r,c),And(ULT(r,65536),ULT(c,65536)))
    prove(P('Position.Hash64'),'hash64_fields','non-overlapping 32/16/16 projection','<< 32','<< 31',
          lambda t:(f<<t.n(r'fileID << (\d+)'))^(r<<t.n(r'line\) << (\d+)'))^c,Concat(low(f,32),low(r,16),low(c,16)),
          And(ULT(f,2**32),ULT(r,65536),ULT(c,65536)))
    ranges()
    sources()

def ranges():
    f,g,h,j=BitVecs('bf ef bf2 ef2',64)
    p,q,u,v=BitVecs('p q u v',128)
    atoms={'begin.fileID == right.begin.fileID':f==h,'end.fileID == right.end.fileID':g==j,'begin == right.begin':p==u,'end == right.end':q==v}
    for field in ['begin','end']:
        prove(D('Range.=='),'range_identity_'+field,'range equality includes both file IDs and endpoint coordinates',
              field+'.fileID == right.'+field+'.fileID && ','',lambda t:t.pred('return (.*) }',atoms),
              Concat(f,p,g,q)==Concat(h,u,j,v))
    for key,expr,sent,rx in [('IsDefault','&&',-1,'POSITION (..) end'),('HasZero','||',0,r'Zero\(\) (..) end')]:
        prove(D('Range.'+key),'range_'+key,'endpoint sentinel classification',expr,'||' if expr=='&&' else '&&',
              lambda t:t.op(rx,p==sent,q==sent),Concat(p,q)==-1 if sent else Not(And(p!=0,q!=0)))
    prove(D('MakeRange',97),'range_cross_file','foreign endpoint becomes a single-column local span','!=','==',
          lambda t:If(t.op(r'fileID (..) end',f,g),Concat(f,p+t.n(r'begin \+ (\d+)')),Concat(g,q)),
          Concat(f,If(f==g,q,p+1)),Extract(63,0,p)!=bv(2**63-1))
    prove(D('MakeRange',105),'identifier_half_open','identifier width equals exclusive end minus start',' + ',' - ',
          lambda t:t.op('identifierPos (.) identifier',p,q)-p,q,And(p>=0,p<2**50,q>=0,q<2**30))

def sources():
    n,i,c,k,h,e=Ints('n i c k h e')
    ok=And(n>=0,i>=0,i<n)
    for name in ['Begin','End']:
        a,z=BitVecs('begin end',192)
        prove(S('Token.'+name),'token_'+name,'endpoint projection preserves file and wide signed coordinates',
              name.lower()+'Pos','endPos' if name=='Begin' else 'beginPos',
              lambda t:{'beginPos':a,'endPos':z}[t.g(r'return (\w+)')],a if name=='Begin' else z)
    term=U('GetLineTerminatorLength')
    x,y=Ints('byte nextByte')
    def width(t):
        return If(Or(i<0,i>=n),0,If(x==10,t.const('LINUX_LINE_TERMINATOR_LENGTH'),
                  If(And(x==13,t.op(r'index \+ 1 (.*?) bytes',i+1,n),y==10),t.const('WINDOWS_LINE_TERMINATOR_LENGTH'),0)))
    prove(term,'crlf_lookahead','recognized terminator fits remaining input','1 < bytes','1 <= bytes',width,lambda v:And(v>=0,i+v<=n),ok)
    prove(S('Source.buildLineOffsets'),'line_progress','append strictly increasing offsets bounded by EOF','ptr +=','ptr -=',
          lambda t:t.op('ptr ([-+])=',i,width(term)),lambda v:And(v>i,v<=n),And(ok,width(term)>0))
    row=S('Source.PosToOffset')
    prove(row,'offset_index','line dispatch makes one-based indexing safe','line >','line >=',
          lambda t:Not(Or(t.op(r'line (.*?) lineOffsets',i,n),i<1,c<1)),And(i-1>=0,i-1<n,c>0),n>=1)
    prove(row,'offset_loop','column scan takes one safe byte step before requested offset','< pos.column','<= pos.column',
          lambda t:If(And(k+h<n,t.op('columnOffset (<[=]?) pos',h,c-1)),h+t.step('columnOffset'),h),
          vmin(h+1,vmin(n-k,c-1)),And(k>=0,h>=0,k+h<=n,c>h))
    prove(S('Source.GetEndPos'),'end_column','last line byte count maps to one-past-end','size +','size -',
          lambda t:t.op(r'size (.) 1',n,1)-1,n,n>=0)
    prove(S('SourceManager.HasSource'),'sentinel_file','nonempty user set excludes built-in file zero','!=','==',lambda t:t.op(r'\(\) (..) 1',n,1),n>1,n>=1)
    prove(S('SourceManager.GetLineEnd'),'line_lookup','valid file with one-based in-range line indexes a split line','line <=','line <',
          lambda t:Not(Or(t.op(r'line (.*?) 0',i,0),i>n)),And(i-1>=0,i-1<n),n>=0)
    ss=S('SourceManager.GetContentBetween',330)
    prove(ss,'slice_order','only strictly positive byte spans are sliced','endOffset <=','endOffset <',
          lambda t:Not(t.op('endOffset (<[=]?) startOffset',e,i)),e-i>0,And(ok,e>=0,e<=n))
    prove(ss,'slice_fallback','import buffer used only for empty local source and nonempty import','&&','||',
          lambda t:t.op(r'Empty\(\) (..) !import',n==0,k!=0),And(n<=0,k>0),And(n>=0,k>=0))
    for key,line,append in [('AddSource',281,False),('AppendSource',292,True)]:
        prove(S('SourceManager.'+key,line),'source_'+key,'existing path uses correct buffer update policy',
              ', '+str(append).lower()+')',', '+str(not append).lower()+')',
              lambda t:If(t.g(r'isCjmpFile, (\w+)\)')=='true',n+k,k),
              n+k if append else k,And(n>=0,k>=0))
    hit=Bool('hit')
    prove(S('SourceManager.GetFileID'),'unknown_path','missing path sentinel disjoint from assigned IDs','return -1','return 1',
          lambda t:If(hit,i,t.n(r'return (-?\d+)')),lambda v:And((v>=0)==hit,Implies(hit,v==i)),i>=0)
    f=BitVec('hash',64)
    prove(S('SourceManager.GetFileId'),'cjmp_id','folded identifier uses both halves with zero extension','>> 32','>> 31',
          lambda t:zext(low(LShR(f,t.n(r'>> (\d+)')),32)^low(f,32)),Concat(bv(0,32),Extract(63,32,f)^low(f,32)))
