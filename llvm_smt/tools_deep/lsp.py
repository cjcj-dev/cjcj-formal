from core import *

def prove():
    path='lsp/Documents'
    b=Body(path,'ProtocolOffset')
    g=Body(path,'ProtocolPositionAt')
    b.need('if (line < position.line) { return bytes.size }',
           'if (units == position.character) { return offset }','units += width','offset += decoded[1]')
    g.need('offset += decoded[1]','units += if','return ProtocolPosition(line, units)')
    def width(body,x):
        op,cut,hi,lo=body.match(r'UInt32\(decoded\[0\]\) ([<>]=?) (0x\w+)u32\) \{ (\d+) \} else \{ (\d+) \}').groups()
        return If(OPS[op](x,int(cut,16)),int(hi),int(lo))
    def scalar(x):
        return And(x>=0,x<=0x10ffff,Or(x<0xd800,x>0xdfff),x!=10,x!=13)
    def utf8(x):
        return If(x<128,1,If(x<2048,2,If(x<65536,3,4)))
    x,y,off,units,target,n=Ints('scalar nextScalar offset units target size')
    valid=And(scalar(x),scalar(y),nonneg(off,units,target,n),units<=off,off+utf8(x)+utf8(y)<=n)
    def split(pos,goal,step):
        return b.expr(r'if \((units \+ width .+? position.character)\)',
                      {'units':pos,'width':step,'position.character':goal})
    def partial(pos,goal,step):
        return g.expr(r'if \((offset \+ decoded\[1\] .+? byteOffset)\)',
                      {'offset':pos,'decoded[1]':step,'byteOffset':goal})
    wx,wy=width(b,x),width(b,y)
    ux,uy=width(g,x),width(g,y)
    b.check('utf16_surrogate_interior_rejected',And(valid,target>units),split(units,target,wx),
            split(units,target,1),lambda v:v==And(x>=65536,target==units+1),'assume one code unit')
    g.check('utf8_partial_decode_rejected',And(valid,target>off),partial(off,target,utf8(x)),
            off+utf8(x)>=target,lambda v:v==(target-off<utf8(x)),'reject boundary equality')
    g.check('utf16_units_bounded_by_byte_progress',valid,units+ux,units+2,
            lambda v:And(v>units,v<=off+utf8(x)),'two units for ASCII')
    b.check('utf16_prefix_monotonic',valid,units+wx+wy,units+wy,
            lambda v:v>units+wx,'reset prefix at next rune')
    g.check('utf8_four_byte_iff_surrogate_pair',valid,ux,If(x>=65535,2,1),
            lambda v:(v==2)==(utf8(x)==4),'include U+FFFF in supplementary plane')
    # Enumerate the possible boundaries within a two-scalar suffix of any valid prefix.
    def tobyte(t,s1,s2):
        return If(t==units,off,If(split(units,t,s1),-1,
                  If(t==units+s1,off+utf8(x),If(split(units+s1,t,s2),-1,off+utf8(x)+utf8(y)))))
    def tocol(t,d1,d2):
        return If(t==off,units,If(partial(off,t,d1),-1,
                  If(t==off+d1,units+ux,If(partial(off+d1,t,d2),-1,units+ux+uy))))
    chars=Or(target==units,target==units+wx,target==units+wx+wy)
    byteset=Or(target==off,target==off+utf8(x),target==off+utf8(x)+utf8(y))
    g.check('byte_position_byte_roundtrip',And(valid,byteset),tocol(target,utf8(x),utf8(y)),tocol(target,1,utf8(y)),
            lambda v:And(v>=units,tobyte(v,wx,wy)==target),'advance one byte on first rune')
    b.check('position_byte_position_roundtrip',And(valid,chars),tobyte(target,wx,wy),tobyte(target,1,wy),
            lambda v:And(v>=off,tocol(v,utf8(x),utf8(y))==target),'count first scalar as BMP')
    b.check('column_beyond_line_clamps',And(valid,target>units+wx+wy),
            tobyte(target,wx,wy),off+target-units,lambda v:v==off+utf8(x)+utf8(y),'extrapolate after EOL')
    reject=g.expr(r'if \((byteOffset .+? bytes.size)\)',{'byteOffset':target,'bytes.size':n})
    g.check('offset_closed_document_domain',nonneg(n),reject,Or(target<0,target>=n),
            lambda v:Not(v)==And(target>=0,target<=n),'reject EOF')
    # First CR was consumed. Peek only within the underlying byte array.
    byte=BitVec('following',8)
    def cr(body):
        return body.expr(r'if \((offset < bytes.size && bytes\[offset\] == \d+)\)',{'offset':off+1,'bytes.size':n,'bytes[offset]':BV2Int(byte)})
    g.need('if (offset == byteOffset) { throw','offset++','line++; units = 0')
    b.need('bytes[offset] == 13','offset++','bytes[offset] == 10) { offset++ }','line++')
    join=cr(g)
    pre=And(nonneg(off,n),off<n)
    g.check('crlf_interior_only_rejected',And(pre,target>off,target<=n),And(join,off+1==target),
            off+1==target,lambda v:v==And(byte==10,target==off+1,target<n),'reject lone CR boundary')
    b.check('crlf_line_start_roundtrip',pre,off+If(cr(b),2,1),off+1,
            lambda v:And(v<=n,v==off+If(join,2,1)),'forget LF consumption')
    b.check('cr_final_byte_no_lookahead',pre,cr(b),And(off+1<=n,byte==10),
            lambda v:Implies(v,off+1<n),'permit EOF dereference')
    f=Body(path,'ProtocolPosition.init')
    bad=f.expr(r'if \((line .+? character .+?)\)',{'line':off,'character':units})
    f.check('position_nonnegative_coordinates',[],bad,And(off<0,units<0),
            lambda v:Not(v)==And(off>=0,units>=0),'reject only two negatives')

    f=Body(path,'DocumentStore.Change')
    f.need('let previous = Get(uri)','var text = previous.text','for (change in changes)',
           'ProtocolOffset(text, range[0])','ProtocolOffset(text, range[1])',
           'text = text[0..begin] + change.text + text[end..text.size]',
           'else { text = change.text }','return Open(uri, version, text)')
    old,v,v2,a,c,m,i,j,k=Ints('old version version2 begin end inserted i j k')
    def stale(o,t):
        return f.expr(r'if \((version .+? previous.version)\)',{'version':t,'previous.version':o})
    def invalid(l,r):
        return f.expr(r'if \((begin .+? end)\)',{'begin':l,'end':r})
    advance=If(stale(old,v),old,v)
    f.check('change_version_strict_admission',[],Not(stale(old,v)),v>=old,lambda r:r==(v-old>=1),'allow replay')
    f.check('change_versions_high_water_mark',[],If(stale(advance,v2),advance,v2),If(stale(old,v2),advance,v2),
            lambda r:And(r>=old,r>=v,r>=v2,Or(r==old,r==v,r==v2)),'validate against stale snapshot')
    ok=And(Not(stale(old,v)),Not(invalid(a,c)),Not(invalid(j,k)))
    f.check('batch_rollback_reversed_second_edit',And(j>k,v>old),If(ok,v,old),If(a<=c,v,old),
            lambda r:r==old,'publish before validating second edit')
    domain=And(nonneg(a,c,n,m),a<=n,c<=n,n+m<=MAX)
    length=a+m+n-c
    f.check('splice_length_conservation',And(domain,Not(invalid(a,c))),length,a+m+n-c-1,
            lambda r:And(r>=m,r+(c-a)==n+m),'consume inclusive end')
    f.check('empty_range_inserts',And(domain,a==c),If(invalid(a,c),n,length),If(a>=c,n,length),
            lambda r:r==n+m,'reject zero-length ranges')
    # Project a source byte through half-open splices, using -1 for a deleted byte.
    def move(pos,l,r,added):
        return If(pos<l,pos,If(pos<r,-1,l+added+pos-r))
    index=move(i,a,c,m)
    point=And(domain,a<=c,i>=0,i<n)
    f.check('splice_survivor_partition',point,index,If(i==c,-1,index),
            lambda r:And((r<0)==And(i>=a,i<c),r<length,Or(r<a,r>=a+m)),'delete first suffix byte')
    f.check('splice_survivor_order',And(point,i<j,j<n,index>=0,move(j,a,c,m)>=0),
            move(j,a,c,m),move(j,a,c,0),lambda r:index<r,'omit insertion displacement')
    # Second range is interpreted on the updated document.
    f.check('ordered_changes_use_updated_size',And(point,0<=j,j<=k,k<=length),
            j+n+m-(c-a)-k,j+n-k,lambda r:And(r>=0,r+k-j==length),'use original size in second deletion')
