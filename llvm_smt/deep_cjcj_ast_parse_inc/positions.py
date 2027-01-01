"""Compose Position's wide fallback with AST identifier endpoints and literal folding."""
from engine import *
P="basic/Position"
A="ast/Identifier"
setter=body(P,"setCoordinates").need("wide = WideCoordinates(file, row, col)","wide = None")
getter=[body(P,"Position."+name) for name in ("fileID","line","column")]
limits=[int(setter.get(name+r' < (0x[0-9a-f]+)'),16) for name in ["file","row","col"]]
fshift,rshift=map(int,setter.get(r'file << (\d+)\) \| \(UInt64\(row\) << (\d+)'))
flagshift=int(setter.get(r'3u64 << (\d+)'))
file,row,col,flags=BitVecs("file row col priorBits",64)
coords=[file,row,col]
conds=[ULT(file,limits[0]),And(row>=0,row<limits[1]),And(col>=0,col<limits[2])]
packed=(flags & (3<<flagshift))|(file<<fshift)|(row<<rshift)|col
stored=If(And(conds),packed,flags)
roundtrip=[]
for j,key in enumerate(["file","row","col"]):
    getter[j].need("p."+key)
    shift=int(getter[j].get(r'bits >> (\d+)')) if j<2 else 0
    mask=int(getter[j].get(r'& (0x[0-9a-f]+)'),16)
    short=LShR(packed,shift)&mask
    decoded=If(And(conds),short,coords[j])
    roundtrip.append(decoded)
    vc(getter[j],"position_unpack_"+key,T,decoded!=coords[j],If(And(drop(conds,j)),short,coords[j])!=coords[j],
       "coordinate preserved through packed and exceptional positions","ignore "+key+" capacity")
vc(setter,"position_flags",T,LShR(stored,62)!=LShR(flags,62),
   LShR(If(And(conds),packed & (2**63-1),flags),62)!=LShR(flags,62),
   "resetting coordinates preserves both flags","clear top bit on packed write")
ident=body(A,"IdentifierPosition.Value").need("Position(fileID, line, column, currentFile)")
body(A,"IdentifierPosition.init").need("fileID = pos.fileID","line = pos.line","column = pos.column")
body(A,"Identifier.Begin").need("beginPos.Value()")
body(A,"Identifier.End").need("endPos.Value()")
begin=body(A,"GetRawPos")
end=body(A,"GetRawEndPos")
startAdj=int(begin.get(r'Begin\(\) - (\d+)'))
endAdj=int(end.get(r'End\(\) \+ (\d+)'))
length=body(A,"Length").need("endPos.column - beginPos.column")
body(P,"addColumns").need("column + width")
body(P,"subColumns").need("column - width")
last=B("last",64)
raw=Bool("backquoted")
inside=And(col>=1,last>=col,last<2**63-1)
lo=roundtrip[2]-If(raw,V(startAdj,64),V(0,64))
hi=last+If(raw,V(endAdj,64),V(0,64))
vc(length,"identifier_length",inside,hi-lo!=last-col+If(raw,V(2,64),V(0,64)),
   hi-roundtrip[2]!=last-col+If(raw,V(2,64),V(0,64)),
   "raw byte span adds both backquotes to identifier length","omit left backquote")
for j,key in enumerate(["file","row","col"]):
    vc(ident,"identifier_"+key,T,roundtrip[j]!=coords[j],Z(32,Extract(31,0,roundtrip[j]))!=coords[j],
       "identifier value survives full-width Position reconstruction","store "+key+" in UInt32")
# Signed 64-bit accumulator. For each real radix, fold one digit and prove
# the inductive bound for symbolic prefix length using exact powers.
parse=body("utils/StdUtils","parseBareDigits").need("digit >= Int64(base)","value = value * Int64(base) + digit")
for name in ("Stoll","Stoull"):
    body("utils/StdUtils",name).need("parseBareDigits(s, base)","stdUtilsErrno() == ERANGE_ERRNO")
maxlen,low,high=map(int,parse.get(r's.size > (\d+) \|\| base < (\d+) \|\| base > (\d+)'))
acc,d,j=Ints("acc digit prefixLength")
for base in [2,8,10,16]:
    limit=table(j,[(k,base**k) for k in range(maxlen)],0)
    nextlimit=table(j,[(k,base**(k+1)) for k in range(maxlen)],0)
    dom=And(j>=0,j<maxlen,base>=low,base<=high,acc>=0,acc<limit,d>=0,d<base)
    def bad(value): return Or(value<0,value>=nextlimit,value>2**63-1)
    vc(parse,"accumulate_"+str(base),dom,bad(acc*base+d),bad(acc*(base+1)+d),
       "every admitted digit preserves radix power and signed accumulator bounds","increase multiplication radix")
vc(parse,"fast_digit_cutoff",And(acc>=0,acc<high**(maxlen-1),d>=0,d<high),
   acc*high+d>2**63-1,(acc*high+d)*high+d>2**63-1,
   "largest fast-path radix leaves Int64 headroom","admit one more hex digit")
