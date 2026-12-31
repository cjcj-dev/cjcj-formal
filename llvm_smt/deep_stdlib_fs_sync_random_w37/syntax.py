"""Token iteration, concatenation, range splitting and position serialization."""
from engine import *

T='ast/tokens'
P='ast/position'
K='ast/token'
W='ast/to_bytes'

def slices():
    n,l,r,i,a,b=Ints('size left right index start end')
    valid=And(bounds(l),bounds(r),n==l+r,n<=MAX)
    pos=And(bounds(n),bounds(i,-1,n))
    Body(T,28,'return Some(data[position])').test('iterator_peek_safe',
        'position >= data.size || position < 0','position >= data.size',pos,
        lambda none:Not(none)==bounds(i,0,n-1),position=i,data_size=n)
    step=Body(T,44,'return peek()')
    step.test('iterator_exhaustion','position < data.size','position <= data.size',pos,
              lambda more:bounds(If(more,i+1,i),0,n),position=i,data_size=n)
    step.test('iterator_progress','position + 1','position + 2',And(pos,i<n),
              lambda j:And(j>i,j<=n),position=i)
    for line,field in [(149,'tokens.size'),(589,'size')]:
        guard='index < 0 || index >= '+field
        Body(T,line,'throw IndexOutOfBoundsException').test('tokens_get_'+str(line),guard,guard.replace('>=','>'),
            And(bounds(n),bounds(i,-MAX-1)),lambda fail:Not(fail)==bounds(i,0,n-1),
            index=i,size=n,tokens_size=n)
    lookup=Body(T,589,'return leftChild[index]','return rightChild[index - leftChildSize]')
    lookup.test('concat_index_route','index < leftChildSize','index <= leftChildSize',
                And(valid,bounds(i,0,n-1)),lambda left:If(left,i<l,bounds(i-l,0,r-1)),index=i,leftChildSize=l)
    lookup.test('concat_right_rebase','index - leftChildSize','index + leftChildSize',
                And(valid,bounds(i,l,n-1)),lambda offset:bounds(offset,0,r-1),index=i,leftChildSize=l)
    sl=Body(T,605,'throw IllegalArgumentException','throw IndexOutOfBoundsException')
    sl.test('concat_unit_stride','range.step != 1','range.step > 1',True,
            lambda fail:Implies(Not(fail),i==1),range_step=i)
    sl.test('concat_closed_to_open','range.end + 1','range.end + 2',And(valid,bounds(a),bounds(i,a,n-1)),
            lambda stop:And(stop<=n,stop-a==i-a+1),range_end=i)
    guard='start < 0 || end < start || end > size'
    for label,part in [('lower','start < 0 || '),('order','end < start || '),('upper',' || end > size')]:
        sl.test('concat_slice_'+label,guard,guard.replace(part,''),valid,
                lambda bad:Implies(Not(bad),And(bounds(a,0,n),bounds(b,a,n))),start=a,end=b,size=n)
    legal=And(valid,bounds(a,0,n),bounds(b,a,n))
    sl.test('concat_left_slice','end <= leftChildSize','end >= leftChildSize',legal,
            lambda left:Implies(left,And(a<=l,b<=l)),end=b,leftChildSize=l)
    sl.test('concat_right_slice','start >= leftChildSize','start <= leftChildSize',And(legal,b>l),
            lambda right:Implies(right,bounds(a-l,0,b-l)),start=a,leftChildSize=l)
    def split(t):
        fst,last=capture(t,r'rightChild\[\((.*?)\)\.\.\((.*?)\)\]')
        cross=capture(t,r'rightChild\[0\.\.\((.*?)\)\]')
        def lower(expr):
            return scalar(expr,start=a,end=b,leftChildSize=l)
        p,q,h=map(lower,(fst,last,cross))
        return If(b<=l,b-a,If(a>=l,q-p,l-a+h))==b-a
    sl.pair('concat_slice_conservation','start - leftChildSize','start + leftChildSize',legal,split)
    sl.pair('concat_crossing_partition','end - leftChildSize','end - leftChildSize - 1',
            And(legal,a<l,l<b),split,occurrence=-1)
    Body(T,211,'return this[..index]').test('tokens_remove_partition','index + 1','index + 2',
            And(valid,bounds(i,0,n-1)),lambda start:And(i+n-start==n-1,start<=n),index=i)
    init=Body(T,569,'leftChild = lc','rightChild = rc')
    init.test('concat_initial_extent','leftChild.size + rightChild.size','leftChild.size - rightChild.size',
              valid,lambda size:And(size-l==r,size>=l),leftChild_size=l,rightChild_size=r)
    for line,inc in [(643,'tks.size'),(650,'1')]:
        append=Body(T,line,'rightChild = rightChild +')
        append.pair('concat_append_'+str(line),'cachedSize +=','cachedSize -=',
                    And(valid,bounds(i),n+i<=MAX,i==1 if line==650 else True),
                    lambda t:scalar('n '+capture(t,r'cachedSize ([+-])=')+' '+inc,n=n,tks_size=i)==l+(r+i))
    Body(T,201,'tokens.add(token)')
    Body(T,582,'return cachedSize')
    cached=scalar(capture(init.text,r'cachedSize = (.*?) }'),leftChild_size=l,rightChild_size=r)
    witness('concat_child_mutation',And(l==1,r==1,cached!=l+1+r),
            left=l,right=r,afterAppend=l+1,cached=cached,actual=l+1+r)
    nested=r+cached
    witness('concat_self_append',And(l==1,r==1,cached>0,r+2*cached!=nested),
            left=l,oldSize=cached,newCache=2*cached,nestedCache=nested,nestedChildSum=r+2*cached)
    Body(T,73,'for (tk in tokens)','tokens = newTokens')
    witness('concat_refresh',And(l==1,r==1,i==0,i<cached),logical=cached,backing=i,refreshed=i)
    witness('concat_closed_end',And(i==MAX,i+1>MAX,n==2),size=n,inclusive=i,exclusive=i+1)
    Body(T,89,'if (buf.size == 0)','buf[off..off + 4]')
    witness('tokens_short_header',And(n==1,n>0,n<4),buffer=n,needed=IntVal(4))
    bdy=Body(T,275,'spaceFlag.value.read(loop)','indent = indent - 1')
    bdy.test('tokens_render_previous','loop != 0','loop >= 0',And(bounds(n),bounds(i,0,n-1)),
             lambda read:Implies(read,bounds(i-1,0,n-1)),loop=i)
    bdy.test('tokens_indent_floor','indent > 0','indent >= 0',bounds(i),
             lambda close:If(close,i-1,i)>=0,indent=i)
    Body(T,367,'runes[start + 1]').test('tokens_escape_lookahead','start + 1 < runes.size','start + 1 <= runes.size',
         And(bounds(n),bounds(i,0,n-1)),lambda exists:Implies(exists,i+1<n),start=i,runes_size=n)
    Body(T,391).test('tokens_quote_run','runEnd < runes.size','runEnd <= runes.size',And(bounds(n),bounds(i,0,n)),
         lambda more:Implies(more,i+1<=n),runEnd=i,runes_size=n)

def positions():
    f,x,y,g,a,b=BitVecs('file line column otherFile otherLine otherColumn',32)
    Body(P,36).test('position_empty','line == 0 && column == 0','line == 0 || column == 0',True,
                    lambda empty:empty==(Concat(x,y)==0),line=x,column=y)
    eq='this.fileID == r.fileID && this.line == r.line && this.column == r.column'
    Body(P,41).test('position_identity',eq,eq.split(' && this.column')[0],True,
                    lambda same:same==(Concat(f,x,y)==Concat(g,a,b)),
                    this_fileID=f,r_fileID=g,this_line=x,r_line=a,this_column=y,r_column=b)
    for line in (90,96,100):
        body=Body(K,line)
        prefix='' if line==90 else 'position.'
        body.pair('position_preserve_coordinates_'+str(line),prefix+'line, '+prefix+'column',prefix+'column, '+prefix+'line',
            True,lambda t:Concat(f,*[{'line':x,'column':y}[v] for v in re.findall(r'\b(line|column)\b',t.split('{',1)[1])])==Concat(f,x,y))
    Body(K,196).pair('position_macro_override','pos[1]','pos[2]',True,
        lambda t:Concat(*[[f,x,y][int(j)] for j in re.findall(r'pos\[(\d+)\]',t)])==Concat(f,x,y))
    for line,width in [(16,32),(37,32),(52,16)]:
        body=Body(W,line,'UInt8(n)')
        v=BitVec('input',width)
        def reconstruct(t):
            shift=int(capture(t,r'n >> (\d+)'))
            length=int(capture(t,r'\.\.(?:start \+ )?(\d+)'))
            lanes=[Extract(7,0,LShR(v,j*shift)) for j in range(length)]
            return Concat(*reversed(lanes))==v
        body.pair('little_endian_roundtrip_'+str(line),'n >> 8','n >> 7',True,reconstruct)
    off,n=Ints('offset length')
    bdy=Body(P,63)
    bdy.pair('position_write_extent','castInt32ToBytes','castUInt16ToBytes',bounds(off,0,MAX-12),
        lambda t:off+sum(int(w)//8 for w in re.findall(r'castU?Int(\d+)ToBytes',t))==off+12)
    Body(P,71).pair('position_declared_size','size_line = 4','size_line = 2',bounds(off,0,MAX-12),
        lambda t:off+sum(map(int,re.findall(r'let size_\w+ = (\d+)',t)))==off+12)
    raw=Bool('multiline_raw')
    def token_length(t):
        sizes={k:int(v) for k,v in re.findall(r'let size_(\w+) = (\d+)',t)}
        length=sizes['kind']+sizes['len']+n+12+sizes['is_single']+If(raw,sizes['delimiterNum'],0)
        return length==n+20+If(raw,2,0)
    Body(K,179,'this.pos.getSize()').pair('token_conditional_wire_size','size_delimiterNum = 2',
        'size_delimiterNum = 1',bounds(n,0,2**32-1),token_length)
    Body(T,328,'startFrom..this.size').test('token_suffix_size','this.size - startFrom','this.size + startFrom',
        And(bounds(n),bounds(off,0,n)),lambda count:And(count>=0,count+off==n),this_size=n,startFrom=off)
    Body(T,309,'UInt32(numberOfTokens)')
    witness('token_wire_width',And(n==2**32,n>2**32-1),count=n,wireMaximum=IntVal(2**32-1))

def verify():
    slices()
    positions()
