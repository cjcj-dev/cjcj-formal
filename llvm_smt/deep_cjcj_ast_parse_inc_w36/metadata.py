"""Wire layouts and discriminants verified across independent readers and writers."""
from engine import *
W="modules/CjoWireMapping"
R="modules/CjoReader"
Vrs="modules/CjoVersion"
Twr="modules/CjoTypeWriter"
EL="modules/CjoExprLoader"
TL="modules/CjoTypeLoader"
CV="flatbuffers/CjoVerifier"
FB="flatbuffers/FlatBufferRuntime"
SM="modules/CjoSignatureMaterializer"
abi=body(Vrs,"CheckCjoVersionCompat").need("cjoMajor != CJO_MAJOR_VERSION","cjoMinor > CJO_MINOR_VERSION",
    "return CjoVersionCompat.MAJOR_MISMATCH","return CjoVersionCompat.MINOR_TOO_NEW","return CjoVersionCompat.COMPATIBLE")
version={k:int(v) for k,v in re.findall(r'const (CJO_\w+_VERSION): UInt8 = (\d+)u8',source(Vrs))}
writer=body(W,"CjoVersionBytes")
fields=[version[k] for k in re.findall(r'out.add\((\w+)\)',writer)]
maj,minor,patch=fields
hdr=body(SM,"ReadCjoVersion","reader:").need("version < 0 || version > reader.data.size - 3")
loader=body(SM,"CheckCjoVersion").need("present && (let CjoVersionCompat.COMPATIBLE <- CheckCjoVersionCompat(version.major, version.minor))")
p,n,i,w=Ints("pos size index width")
ma,mi,rm,ri=BitVecs("major minor requiredMajor requiredMinor",8)
present=And(p>=0,p<=n-3)
accept=And(present,ma==maj,ULE(mi,minor))
for label,domain,mut in [("major",ma!=maj,And(present,ULE(mi,minor))),
                         ("minor",UGT(mi,minor),And(present,ma==maj)),
                         ("presence",Not(present),And(ma==maj,ULE(mi,minor)))]:
    vc(loader if label=="presence" else abi,"version_"+label,And(domain,n>=0),accept,mut,
       "reject incompatible or absent version on "+label+" path","bypass "+label+" check")
vc(abi,"version_compatible",And(present,ma==2,ULE(mi,3)),Not(accept),Not(And(accept,ULT(mi,minor))),
   "every supported 2.x header through 2.3 accepted","exclude current minor")
reads=[int(x or 0) for x in re.findall(r'reader.data\[version(?: \+ (\d+))?\]',hdr)]
vc(hdr,"version_bounds",And(n>=0,present),Or(*[p+j>=n for j in reads]),p+max(reads)+1>=n,
   "all three header bytes in bounds","read patch at next byte")
comp=body(Vrs,"CompareCjoVersion").need("lhsMajor != rhsMajor","lhsMinor < rhsMinor","lhsMinor > rhsMinor")
order=If(ma!=rm,3,If(ULT(mi,ri),1,If(UGT(mi,ri),2,0)))
for fn,predicate in [("VersionAtLeast",UGE(mi,ri)),("VersionAtMost",ULE(mi,ri)),("VersionExactly",mi==ri)]:
    b=body(Vrs,fn)
    admitted=[["EQUAL","OLDER","NEWER","DIFFERENT_MAJOR"].index(s) for s in re.findall(r'== CjoVersionOrder\.(\w+)',b)]
    spec=And(ma==rm,predicate)
    vc(b,"abi_"+fn,T,choice(order,admitted)!=spec,choice(order,admitted+[3])!=spec,
       "unsigned comparison scoped to same major","allow different major")

# Encode and independently decode all alternatives, with a symbolic wire value.
wire=B("wireTag",8)
op=body(W,"OperatorKindToFlat").need("throw IllegalArgumentException")
inverse=body(EL,"FlatOperatorKind").need("throw IllegalArgumentException")
encode={k:int(n) for k,n in re.findall(r'kind == TokenKind\.(\w+)\) \{ return (\d+)u8',op)}
decode={int(n):k for n,k in re.findall(r'kind == (\d+)u8\) \{ return TokenKind\.(\w+)',inverse)}
require(len(encode)==len(decode)==44,"operator set")
def cycle(enc,dec):
    return table(wire,[(k,enc.get(v,-1)) for k,v in dec.items()],-1)
opResult=cycle(encode,decode)
for label,lo,hi in [("postfix",0,3),("arithmetic",4,11),("comparison",12,17),("bitwise",18,22),
                    ("logic",23,29),("assign",30,37),("compound",38,43)]:
    flipped={name:(lo if tag==hi else tag) for name,tag in encode.items()}
    vc(op,"operator_"+label,And(UGE(wire,lo),ULE(wire,hi)),opResult!=BV2Int(wire),
       cycle(flipped,decode)!=BV2Int(wire),"operator decoder and encoder invert for tags "+str(lo)+" through "+str(hi),
       "alias last wire tag onto first")
vc(inverse,"operator_unknown",UGT(wire,43),opResult!=-1,If(opResult==-1,0,opResult)!=-1,
   "unsupported operator reaches throwing default","return ILLEGAL for unknown tag")
for name,upper in [("LitConstKind",7),("StringKind",3)]:
    wr=body(W,name+"ToFlat")
    rd=body(EL,"FlatTo"+name)
    enc={k:int(n) for k,n in re.findall(r'case \w+\.(\w+) => (\d+)u8',wr)}
    dec={int(n):k for n,k in re.findall(r'case (\d+)u8 => \w+\.(\w+)',rd)}
    fallback=rd.get(r'case _ => \w+\.(\w+)')
    if 0 not in dec: dec[0]=fallback
    vc(wr,"roundtrip_"+name,ULE(wire,upper),cycle(enc,dec)!=BV2Int(wire),
       cycle({**enc,dec[upper]:0},dec)!=BV2Int(wire),
       "all defined "+name+" values survive wire round trip","map last tag to zero")
typewr=body(W,"TypeKindToFlat").need("case _ => 0u16")
typerd=body(TL,"GetASTTypeKind").need("return TypeKind.TYPE_INVALID")
schema={k:int(v) for k,v in re.findall(r'const (MF_TYPE_KIND_\w+): UInt16 = (\d+)u16',source("modules/ModuleFormatSchema"))}
types={k:int(v) for k,v in re.findall(r'case TypeKind\.(\w+) => (\d+)u16',typewr)}
prim={schema[k]:v for k,v in re.findall(r'kind == (MF_TYPE_KIND_\w+)\) \{ return TypeKind\.(\w+)',typerd)}
for groupname,lo,hi in [("unit_signed",1,6),("unsigned",7,11),("floating",12,14),("other",15,17)]:
    vc(typerd,"primitive_"+groupname,And(UGE(wire,lo),ULE(wire,hi)),cycle(types,prim)!=BV2Int(wire),
       cycle(types,{**prim,hi:prim[lo]})!=BV2Int(wire),"primitive schema and loader agree with writer","redirect final primitive dispatch")
load=body(TL,"LoadType").need("if (tyIndex == 0u32)","CheckCjoTypeIndex(tyIndex, typeCache.size)","tyIndex - 1u32")
composite=[schema[x] for x in re.findall(r'kind == (MF_TYPE_KIND_\w+)',load)]
accepted=list(set(composite+list(prim)))
vc(load,"type_dispatch",And(UGE(wire,1),ULE(wire,29)),Not(choice(wire,accepted)),Not(choice(wire,[x for x in accepted if x!=20])),
   "all nonzero schema type tags have dispatch","omit function type")
const=body(CV,"verifyConstant").need("case _ => true")
scalars={}
for tags,bits in re.findall(r'case ([\d |]+) => verifier.Verify<UInt(\d+)>',const):
    for tag in tags.split("|"): scalars[int(tag)]=int(bits)//8
const.need("case 11 => verifyTable(pos, arrayValue)","case 12 => verifyString(pos)")
for width,ids in [(1,[1,2]),(2,[3,4]),(4,[5,6,9,13]),(8,[7,8,10])]:
    need=table(wire,scalars.items(),0)
    vc(const,"constant_width"+str(width),And(choice(wire,ids),n>=0,p>=0,p+width>n),p+need<=n,
       p+need-1<=n,"constant scalar verification covers complete payload","understate payload width")
observe("opaque_constant",And(wire==14,Not(choice(wire,list(scalars)+[11,12]))),tag=wire,accepted=BoolVal("case _ => true" in const))
mode=body("modules/ModuleFormatReadBindings","VerifyModes").need("if (!ok) { return false }","return modes.size() == arity")
a,b=BitVecs("modeCount arity",32)
ok=Bool("wireOk")
vc(mode,"mode_arity",And(ok,a!=b),And(ok,a==b),And(ok,ULE(a,b)),
   "present function modes must match parameter count","allow short mode vector")

# Byte-layout proof for signed positions and the actual unchecked reader.
poswriter=body(Twr,"PositionBytes")
posreader=body("modules/CjoDeclLoader","LoadFlatPosition")
put=body(Twr,"AppendU32")
get=body(R,"ReadCjoU32Unchecked")
shifts=[int(x or 0) for x in re.findall(r'UInt8\(\(?value(?: >> (\d+)\))? & 0xffu32',put)]
lanes=[(0,0)]+[(int(j),int(s)) for j,s in re.findall(r'this\[pos \+ (\d+)\]\) << (\d+)',get)]
require(len(shifts)==len(lanes)==4,(shifts,lanes))
value=B("word",32)
def unpack(mutate=-1):
    output=V(0,32)
    for j,s in lanes:
        output=output|((LShR(value,shifts[j]+int(j==mutate))&255)<<s)
    return output
for j in range(4):
    vc(put,"u32_lane"+str(j),T,unpack()!=value,unpack(j)!=value,
       "little-endian writer and reader invert over UInt32","shift byte "+str(j)+" one bit too far")
narrow=body(Twr,"AppendI32").need("UInt32(Int32(value))")
body(R,"ReadI32").need("Int64(Int32(ReadU32(pos)))")
coord=B("coordinate",64)
def roundtrip(x): return SignExt(32,Extract(31,0,x))
for key in ["line","column"]:
    off=4*re.findall(r'Append[UI]32\(out, (\w+)\)',poswriter).index(key)
    actual=int(posreader.get(r'let '+key+r' = reader.I32At\(posTable \+ (\d+)\)'))
    other=B("adjacent",64)
    vc(poswriter,"position_"+key,And(coord>=-2**31,coord<2**31),
       roundtrip(coord if off==actual else other)!=coord,roundtrip(other)!=coord,
       "signed coordinate preserved at offset "+str(off),"read neighboring field")
observe("position_width",And(coord==2**31,roundtrip(coord)!=coord),input=BV2Int(coord),decoded=BV2Int(roundtrip(coord),is_signed=True))


bounds=body(R,"IsInBounds").need("pos >= 0 && width >= 0 && pos <= data.size - width")
valid=And(p>=0,w>=0,p<=n-w)
vc(bounds,"slice_bounds",n>=0,And(valid,Or(p<0,p+w>n)),And(p>=0,w>=0,p<=n,p+w>n),
   "subtractive bounds imply full slice fits","compare only start")
hdrCheck=body(CV,"verifyCjoBuffer").need("data.size >= options.maxSize","root >= 8 && reader.verifyTable")
magic=re.findall(r"data\[(\d+)\] != b'(.)'",hdrCheck)
size=int(hdrCheck.get(r'data.size < (\d+)'))
vc(hdrCheck,"magic_bounds",And(n>=0,i>=4,i<=max(int(x) for x,_ in magic)),And(n>=size,i>=n),
   And(n>=7,i>=n),"header guard covers all magic bytes","accept seven-byte header")
magicBytes=BitVecs("m0 m1 m2 m3",8)
tests=[magicBytes[int(x)-4]==ord(c) for x,c in magic]
vc(hdrCheck,"magic_identity",Concat(*magicBytes)!=0x434a4f46,And(tests),And(tests[:-1]),
   "only CJOF passes four-byte magic","omit final byte comparison")
verify=body(FB,"Verify","elemLen:").need("elem >= 0 && elemLen >= 0 && elemLen < size_ && elem <= size_ - elemLen")
vf=body(CV,"verifyField").need("width <= available","if (available < 4) { return false }","if (offset == 0) { return false }")
vt=body(CV,"verifyTable").need("slot < vtSize","offset < 4","size - offset","vtSize < 4")
start=body(FB,"VerifierTemplate.VerifyTableStart").need("vtableSize & 1u16) == 0u16","Verify(vtable, Int64(vtableSize))")
s,delta,offset=Ints("tableSize displacement fieldOffset")
slotbase,slotwidth=map(int,vt.get(r'let slot = (\d+) \+ i \* (\d+)'))
slot=slotbase+slotwidth*i
vc(vt,"vtable_slot",And(n>=4,n<65536,n%2==0,i>=0),And(slot<n,slot+2>n),
   And(slot<=n,slot+2>n),"two-byte slot fits in even-sized vtable","include slot at end")
tableDomain=And(n>=0,p>=0,p+s<=n,s>=4,s<65536,offset>=4,offset<65536,w>0)
vc(vf,"inline_bounds",tableDomain,And(w<=s-offset,p+offset+w>n),And(w<=s,p+offset+w>n),
   "embedded field within verified table","use total size instead of available")
vc(vf,"reference_bounds",tableDomain,And(s-offset>=4,p+offset+4>n),And(s-offset>=3,p+offset+4>n),
   "relative pointer has four available bytes","permit three-byte slot")
verifyoff=body(FB,"VerifierTemplate.VerifyOffset","start: Int64").need("offset != 0u32","Int32(offset) >= 0","Verify(start + Int64(offset), 1)")
target=p+offset
dom=And(p>=0,p+4<=n,n<2**31,offset>=0,offset<2**31)
vc(verifyoff,"edge_forward",dom,And(offset!=0,target<n,target<=p),And(target<n,target<=p),
   "non-null verified offsets advance in buffer","allow zero displacement")
vc(verifyoff,"edge_bound",dom,And(offset!=0,target<=n-1,target>=n),And(offset!=0,target<=n,target>=n),
   "target has a readable byte","accept one-past target")
vec=body(FB,"VerifyVectorOrString").need("Int64(vectorSize) < maxElems","Verify(vec, byteSize)")
prefix=int(vec.get(r'byteSize = (\d+) \+ elemSize \* Int64\(vectorSize\)'))
count=I("count")
for name,width in [("VectorBool",1),("VectorU32",4),("VectorU64",8),("VectorOffsetElement",4)]:
    reader=body(R,name)
    hd,scale=reader.get(r'vector \+ (\d+) \+ index(?: \* (\d+))?')
    addr=p+int(hd)+i*int(scale or 1)
    span=prefix+width*count
    vc(reader,"vector_"+name,And(p>=0,p+span<=n,n<2**31,count<2**32,i>=0,i<count),
       Or(addr<p+4,addr+width>n),addr+width*2>n,
       "verified vector covers each element read","index next element")
st=body(FB,"VerifyString").need("Verify(end.value, 1)","data[end.value] == 0u8")
end=p+prefix+count
vc(st,"string_terminator",And(p>=0,count>=0,end<=n),And(end<=n-1,p+4+count>=n),p+4+count>=n,
   "NUL byte is inside buffer","drop trailing-byte verification")
elements=body(CV,"verifyElements").need("ReadScalar(data, tags, 0u32) != count","data[tags + 4 + i]")
tagCount=I("tags")
vc(elements,"paired_tags",And(count>=0,tagCount>=0,tagCount+4<=n,i>=0,i<count),
   And(tagCount==count,4+i>=n),And(tagCount<=count,4+i>=n),
   "constant tag vector covers every payload","allow short tag vector")
expr=body(EL,"LoadFlatExprRaw").need("exprIndex == 0u32","idx < 0 || idx >= count")
idx=i-int(expr.get(r'idx = Int64\(exprIndex\) - (\d+)'))
vc(expr,"expression_index",And(i>0,i<2**32,count>=0),And(idx>=0,idx<count,i>count),
   And(idx>=0,idx<=count,i>count),"one-based expression reference within vector","allow extra element")
typeguard=body("modules/CjoPackageIndex","CheckCjoTypeIndex").need("Int64(typeIndex) > typeCount")
vc(typeguard,"type_index",And(i>0,i<2**32,count>=0),And(i<=count,i-1>=count),And(i<=count+1,i-1>=count),
   "nonzero accepted type reference safe after decrement","accept one past final type")
save=body(Twr,"SaveType").need("allTypes.add(0u32)","allTypes[Int64(index) - 1]")
bits,inc=map(int,save.get(r'index = UInt(\d+)\(allTypes.size \+ (\d+)\)'))
num=B("typeCount",64)
def narrowId(width): return Z(64-width,Extract(width-1,0,num+inc))
vc(save,"type_allocate",ULT(num,2**32-1),Or(narrowId(bits)==0,narrowId(bits)-1!=num),
   Or(narrowId(bits-1)==0,narrowId(bits-1)-1!=num),"new type ID is nonzero and decodes to appended slot","lose high index bit")
observe("type_capacity",And(num==2**bits-1,narrowId(bits)==0),size=num,stored=narrowId(bits))
