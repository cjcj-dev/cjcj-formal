"""Prefix codes, bounded byte concatenations and ordinal division."""
from engine import *
A="mangle/ASTMangler"
M="mangle/MangleUtils"
G="mangle/BaseMangler"
defs=dict(re.findall(r'let (MANGLE_\w+): String = "([^"]*)"',source(A)+source(M)))
builtin=body(A,"MangleBuiltinTypeImpl")
codes=dict(re.findall(r'case "(\w+)" => "(\w+)"',builtin))
body(A,"ManglePrimitiveType").need("MangleBuiltinTypeImpl(primitive.str)")
sem=body(M,"PrimitiveTypeMangle")
prims=dict(re.findall(r'case TypeKind.TYPE_(\w+) => "(\w+)"',sem))
params=body(A,"MangleFuncParameters").need("for (param in params)","mangled.append(MangleAstType(ty))")
others=body(A,"MangleOthers").need("MangleFuncParameters(body.paramLists[0].params)","mangled.append(MANGLE_DIDOLLAR_PREFIX)")
# Distinct initial atoms remain different with arbitrary suffixes.
def number(s): return int.from_bytes(s.encode(),"big")
def prefix(s,tail,width):
    gap=8*(width-len(s))
    return V(number(s)<<gap,width*8)|(tail & ((1<<gap)-1))
names=list(codes)
width=max(map(len,codes.values()))
u,v=BitVecs("suffix1 suffix2",8*width)
peer=B("peer",8)
rhs=table(peer,[(i,prefix(c,v,width)) for i,c in enumerate(codes.values())],V(0,8*width))
for i,(name,code) in enumerate(codes.items()):
    alt=codes[names[(i+1)%len(names)]]
    vc(builtin,"prefix_"+name,And(ULT(peer,len(names)),peer!=i),
       prefix(code,u,width)==rhs,prefix(alt,u,width)==rhs,
       name+" distinct from all other builtin codes under arbitrary suffixes","substitute "+alt+" for "+code)

def word(*chunks):
    return Concat(*[V(number(x),8*len(x)) if isinstance(x,str) else x for x in chunks])
def tagged(a,b,n,stop):
    # zero padding cannot appear in the modeled ASCII codewords
    return If(n==0,word(stop,V(0,16)),If(n==1,word(a,stop,V(0,8)),word(a,b,stop)))
a,b,c,d=BitVecs("a b c d",8)
r,s=Ints("arity1 arity2")
def alphabet(x,values):
    return choice(x,[number(y) for y in values if len(y)==1])
domain=And(*[alphabet(x,codes.values()) for x in (a,b,c,d)],r>=0,r<=2,s>=0,s<=2)
different=Or(r!=s,And(r>=1,a!=c),And(r==2,b!=d))
for fn,stop,key in [(params,defs["MANGLE_DIDOLLAR_PREFIX"],"overload"),
                    (body(A,"MangleRefTypeAnnotation").need("append(MANGLE_LT_PREFIX)","MangleAstType(arg)","append(MANGLE_GT_PREFIX)"),defs["MANGLE_GT_PREFIX"],"generic"),
                    (body(A,"MangleQualifiedTypeAnnotation").need("MangleName(typeAnnotation.field.Val())","MangleAstType(arg)","append(MANGLE_GT_PREFIX)"),defs["MANGLE_GT_PREFIX"],"qualified")]:
    valid=And(domain,different,Or(key=="overload",And(r>=1,s>=1)))
    lhs=tagged(a,b,r,stop)
    for label,mut in [("arity",tagged(c,d,If(s==2,1,s),stop)),("order",tagged(d,c,s,stop))]:
        vc(fn,key+"_"+label,And(valid,r!=s if label=="arity" else And(r==s,s==2)),
           lhs==tagged(c,d,s,stop),lhs==mut,"distinct "+key+" primitive lists have distinct byte strings",
           "omit second argument" if label=="arity" else "exchange argument slots on right path")
sf=body(G,"MangleFuncParams").need("params.isEmpty()) { return MANGLE_VOID_TY_SUFFIX","mangled += MangleSemaType(ty")
vc(sf,"semantic_void",alphabet(a,prims.values()),a==number(defs["MANGLE_VOID_TY_SUFFIX"]),
   a==number(prims["UNIT"]),"empty list distinct from one primitive parameter","emit Unit for empty list")

# Decimal byte count + bytes. Exercise segment splits 1+2 versus 2+1.
nm=body(M,"MangleName").need('return "$'+'{str.size}$'+'{str}"')
full=body(A,"MangleFullPackageName").need("MangleName(fullPackageName)")
nested=body(A,"MangleNestedDecl").need("MangleName(outer.identifier.Val())","MangleDeclAstKind(outer.astKind)")
generic=body(A,"MangleGenericArguments").need("for (arg in args) { mangled.append(MangleName(arg)) }")
common=body(A,"MangleDeclCommon").need("MangleFullPackageName(decl)","MangleNestedDecl(decl)","MangleName(if (useInternalIdent)")
letters=BitVecs("l0 l1 l2 l3 l4 l5",8)
letters_ok=And(*[And(UGE(x,97),ULE(x,122)) for x in letters])
def pathword(xs,k,dot=False,omit=False):
    if dot: return word("4",*xs[:k],".",*xs[k:]) if not omit else word("3",*xs)
    if omit: return word(*xs)
    return word(str(k),*xs[:k],str(3-k),*xs[k:])
for fn,key,dot in [(full,"module",True),(generic,"generic_names",False)]:
    def collision(omit):
        return pathword(letters[:3],1,dot,omit)==pathword(letters[3:],2,dot,omit)
    vc(fn,"nested_"+key,letters_ok,collision(False),collision(True),
       "distinct segment boundaries survive concatenation","strip package dot" if dot else "erase length prefixes")
types=body(A,"MangleDeclAstKind")
classes=dict(re.findall(r'case ASTKind\.(\w+) => "(.)"',types))
for fn,label,options in [(nested,"parent",["CLASS_DECL","INTERFACE_DECL","STRUCT_DECL","ENUM_DECL"]),
                         (common,"leaf",["FUNC_DECL","MACRO_DECL","PROP_DECL","VAR_DECL","TYPE_ALIAS_DECL"])]:
    x,y=BitVecs("kind1 kind2",8)
    def emit(z):
        return table(z,[(j,V(number(classes[k]),8)) for j,k in enumerate(options)],V(0,8))
    vc(fn,"kind_"+label,And(letters_ok,x!=y,ULT(x,len(options)),ULT(y,len(options))),
       word("1",letters[0],emit(x))==word("1",letters[1],emit(y)),
       word("1",letters[0])==word("1",letters[1]),"same-spelling "+label+" declarations separated by kind","omit kind byte")

# Little endian base-62 induction step plus zero/first digit edge.
decimal=body(M,"DecimalToManglingNumber").need("num % base62Chars.size","num /= base62Chars.size",
    'if (num > 0) { "" } else { "0" }',"base62 + MANGLE_WILDCARD_PREFIX")
digits=decimal.get(r'base62Chars = "(\w+)"')
radix=len(digits)
offset=int(decimal.get(r'num = parsed - (\d+)'))
x,y=Ints("ordinal otherOrdinal")
positive=And(x>=offset,x<=2**63-1,y>=offset,y<=2**63-1,x!=y)
xx,yy=x-offset,y-offset
vc(decimal,"ordinal_step",positive,And(xx/radix==yy/radix,xx%radix==yy%radix),
   And(xx/radix==yy/radix,xx%(radix-1)==yy%(radix-1)),
   "first digit plus quotient uniquely determines positive ordinal","decrease remainder modulus")
vc(decimal,"ordinal_rank",xx>0,Or(xx/radix<0,xx/radix>=xx),xx/1>=xx,
   "base conversion strictly reduces positive quotient","divide by one")
def digit(i):
    return table(i,[(j,ord(ch)) for j,ch in enumerate(digits)],-1)
vc(decimal,"ordinal_alphabet",And(x>=0,x<radix,y>=0,y<radix,x!=y),digit(x)==digit(y),
   digit(x%(radix-1))==digit(y%(radix-1)),"remainder alphabet is injective","fold last digit onto first")
def ordcode(n):
    return V(number(("" if n==0 else digits[n-offset])+defs["MANGLE_WILDCARD_PREFIX"]),16)
extend=body(G,"MangleExtendEntity").need("MangleSemaType(extTy","MANGLE_FILE_ID_PREFIX + fileIdFor(targetFile)",
    "MANGLE_COUNT_PREFIX + DecimalToManglingNumber")
stack=body(G,"MangleGenericType","genericsTypeStack:").need("reverseIndex--","index = reverseIndex",
    "MANGLE_GENERIC_TYPE_PREFIX + DecimalToManglingNumber")
def ordinal(z): return table(z,[(i,ordcode(i)) for i in range(radix+1)],V(0,16))
orddom=And(x>=0,x<=radix,y>=0,y<=radix)
for fn,label in [(extend,"extend"),(stack,"binder")]:
    vc(fn,label+"_ordinal",And(orddom,x!=y),ordinal(x)==ordinal(y),ordinal(x)==ordinal(If(y==1,0,y)),
       "indices zero through radix have distinct terminated spellings","alias ordinal one to zero")
file1,file2=BitVecs("fileId1 fileId2",104)
for key,diff in [("target",a!=c),("file",file1!=file2)]:
    vc(extend,"extend_"+key,And(domain,orddom,diff),word(a,file1,ordinal(x))==word(c,file2,ordinal(y)),
       word(c if key=="target" else a,file2 if key=="file" else file1,ordinal(x))==word(c,file2,ordinal(y)),
       "fixed-width file IDs and single-byte targets separate extend entities","omit "+key+" discriminator")
# Distinct trees with same return and flattened parameter bytes.
func=body(A,"MangleFuncTypeAnnotation").need("MANGLE_AST_FUNC_PREFIX","mangledName.append(MangleAstType(ret))",
                                            "for (param in typeAnnotation.paramTypes)","mangledName.append(MangleAstType(param))")
require(func.count("mangledName.append(")==2,func)
def ftype(*xs): return word(defs["MANGLE_AST_FUNC_PREFIX"],codes["Unit"],*xs)
def signature(*xs): return word(classes["FUNC_DECL"],*xs,defs["MANGLE_DIDOLLAR_PREFIX"],codes["Unit"])
left=signature(ftype(a,b))
right=signature(ftype(a),b)
observe("function_boundary",And(a==number(codes["Int32"]),b==number(codes["Bool"]),left==right),
        arity_left=IntVal(1),arity_right=IntVal(2),bytes_left=left,bytes_right=right)
