"""Composed change detection, dirty-set propagation, and reuse gates.
Hash results are uninterpreted inputs. No assumption that unequal ASTs hash differently.
"""
from engine import *
INC="incremental_compilation/"
D=INC+"ASTDiff"
P=INC+"PollutionAnalyzer"
R=INC+"RevisionTable"
G=INC+"CGUObjectCache"
Ifile=INC+"IncrementalScopeAnalysis"
F="frontend_tool/IncrementalCompilerInstance"
scope=body(Ifile,"IncrementalScopeAnalysis").need("loadingResult.isNone() || !FileUtil.FileExist(cjoPath)",
    "if (compilationArgsChange) { return TerminateAnalysisAndRollback",
    "if (PackageInputHash(args.srcPackage) != previousCache.specs) { return TerminateAnalysisAndRollback",
    "if (!imported[4]) { return TerminateAnalysisAndRollback","if (!diffResult.changedDecls.HasChange())",
    "result.kind = IncreKind.NO_CHANGE","result.kind = pollutionRes.kind")
body(Ifile,"TerminateAnalysisAndRollback").need("result.kind = IncreKind.ROLLBACK")
front=body(F,"PerformIncrementalScopeAnalysis").need("SaveCompilationResult(increRes)",
    "if (increRes.kind == IncreKind.NO_CHANGE)","!options.IsLTOEnabled() && !CheckCachedObjFile",
    "options.IsLTOEnabled() && !CheckCachedBitcodeInfoForLTO","!PublishedCjoMatchesCache","!CheckCachedSplitInfo")
body(F,"SaveCompilationResult").need("kind = result.kind")
codegen=body(F,"PerformCodeGen").need("if (kind == IncreKind.NO_CHANGE) { LoadCachedCodegenResult()",
    "if (!core.InvalidateCachedInfoOnDisk()) { return false }","CodegenAllPackages(kind == IncreKind.INCR")
NO,INCR,ROLL=0,1,2
# Symbolic difference at arbitrary position of the option sequence. An array
# cell stands for the identity of the entire serialized option string.
size,priorSize,k=Ints("argc priorArgc optionIndex")
old,new=[Array(x,IntSort(),IntSort()) for x in ("priorOptions","options")]
scope.need("serializedArgs.size != previousCache.compileArgs.size","while (idx < serializedArgs.size)",
           "serializedArgs[idx] != previousCache.compileArgs[idx]) { compilationArgsChange = true break } idx++")
opts=And(k>=0,k<size,k<priorSize,old[k]!=new[k])
validArgs=And(size>=0,priorSize>=0,k>=0)
miss,noCjo,noncanonical=Bools("cacheMiss cjoMiss noncanonical")
def changed(field):
    return B("old_"+field,64)!=B("new_"+field,64)
rollback={"missing_ast":miss,"missing_cjo":noCjo,"option_length":size!=priorSize,
          "option_value":opts,"specs":changed("specs"),"noncanonical":noncanonical}
imports=re.findall(r'hashes\.(\w+) != previousCache.importHashes\.(\w+)',scope)
require(len(imports)==2 and all(a==b for a,b in imports),imports)
for key,_ in imports: rollback["import_"+key]=changed(key)
lto,obj,bc,publish,equal,apc,split=Bools("lto obj bc publish equal apc split")
invalid={"missing_object":And(Not(lto),Not(obj)),"missing_bitcode":And(lto,Not(bc)),
         "changed_cjo":And(publish,Not(equal)),"split":And(apc,Not(split))}
for name in ("CheckCachedObjFile","CheckCachedBitcodeInfoForLTO"):
    body(F,name).need("for (fileName in cachedInfo.bitcodeFilesName)","!FileUtil.FileExist(objFile)","return false")
body(F,"PublishedCjoMatchesCache").need("if (!ok || bytes.isEmpty()) { return false }","return exists && bytes == output")
def load(dirty,omit=None):
    first=If(Or(*[v for key,v in rollback.items() if key!=omit]),ROLL,If(dirty,INCR,NO))
    final=If(And(first==NO,Or(*[v for key,v in invalid.items() if key!=omit])),ROLL,first)
    return final==NO
dirty=Bool("dirty")
for name,trigger in {**rollback,**invalid}.items():
    vc(scope if name in rollback else front,"invalidate_"+name,And(validArgs,trigger),
       load(dirty),load(dirty,name),"reject cached package codegen on "+name,"omit "+name+" rollback")
vc(scope,"option_loop",And(size==priorSize,k>=0,k<size),Or(size-(k+1)<0,size-(k+1)>=size-k),
   size-(k+0)>=size-k,"equal option prefix advances to next untested entry","freeze index")
invalidated,success=Bools("invalidated success")
vc(codegen,"backend_transaction",And(dirty,Not(invalidated)),
   And(Not(load(dirty)),invalidated),Not(load(dirty)),
   "failed cache invalidation blocks dirty backend writes","ignore invalidation failure")

# Compose comparison -> change structure -> nonempty diff -> pollution -> codegen gate.
body(D,"ASTDiff").need("CompareCurPkgASTCache(","CompareImportedASTCache(")
body(D,"CompareImportedASTCache").need("CompareCommonDecls(cached, cur)")
top=body(D,"CompareTopLevelDecl").need("ret.commons[decl] = change","ret.types[inheritable] = change",
    "cachedDecl.sigHash != curDecl.sigHash","ret.aliases.add")
mod=body(D,"ModifiedDecls.HasChange")
buckets=re.findall(r'!(\w+)\.isEmpty\(\)',mod)
poll=body(P,"Get","PollutionAnalyseArgs").need("analyzer.PollutionForChangedNonTypeDecl(change)",
    "analyzer.PollutionForChangedTypeDecl(","result.declsToRecompile.add(decl)",
    "result.declsToRecompile.isEmpty() && result.deleted.isEmpty()","result.kind = IncreKind.NO_CHANGE")
body(P,"AddToPollutedDecls").need("pollutedDecls.add(decl)")
body(P,"PollutionForChangedNonTypeDecl").need("AddToPollutedDecls(change.decl)")
tp=body(P,"PollutionForChangedTypeDecl")
mark=re.findall(r'if \(change\.(\w+)\) \{ AddToPollutedDecls\(decl\)',tp)
for category,method,bucket in [("Common","CommonCompare","commons"),("Type","CompareTypeDecl","types"),("Member","CompareMemberDecl","types")]:
    fn=body(D,method)
    flags=body(D,("Common" if category=="Member" else category)+"Change.HasChange")
    keys=re.findall(r'(?:left|cached)\.(\w+) != (?:right|cur)\.\1',fn)
    if category=="Type":
        names=re.findall(r'change\.(\w+) = cached\.',fn)
    else:
        names=["sig","srcUse","body"]
    require(len(names)==len(keys),fn)
    if category=="Member":
        fn.need("if (change.HasChange()) { typeChange.changed.add(change) }")
        body(D,"TypeChange.HasChange").need("!changed.isEmpty()")
        tp.need("for (member in change.changed)","PollutionForChangedNonTypeDecl(member)")
    data={x:changed(k) for x,k in zip(names,keys)}
    def reaches(omit):
        detected=Or(*[x for key,x in data.items() if key!=omit and re.search(r'\b'+key+r'\b',flags)])
        marked=Or(*[v for key,v in data.items() if key in mark]) if category=="Type" else T
        return And(detected,bucket in buckets,marked)
    for name,key in zip(names,keys):
        vc(fn,"ast_"+category+"_"+key,And(validArgs,data[name]),load(reaches(None)),load(reaches(name)),
           category+" "+key+" mismatch prevents unchanged package path","remove field comparison")
for key in buckets:
    sizes={name:I(name+"_count") for name in buckets}
    vc(mod,"diff_"+key,And(*[v>=0 for v in sizes.values()],sizes[key]>0),
       Not(Or(*[v!=0 for v in sizes.values()])),Not(Or(*[v!=0 for name,v in sizes.items() if name!=key])),
       "nonempty "+key+" bucket forces diff analysis","omit dirty bucket")

# Populated dependency map, first visit or already visited and marked.
uses=body(P,"PollutePreciseUsages","mangled:")
for kind,fn in re.findall(r'directUses\.(\w+)\.get\(mangled\)\) \{ for \(usage in \w+\) \{ (\w+)\(usage\)',uses):
    walk=body(P,fn).need("AddToPollutedDecls(decl)","contains(decl)) { return }")
    visited,marked,edge,upstream=Bools("visited marked edge upstream")
    enabled=And(edge,upstream,Not(visited))
    vc(walk,"dependent_"+kind,And(Implies(visited,marked),edge,upstream),
       load(Or(marked,enabled)),load(marked),"recorded "+kind+" dependent queued even under visited cutoff","skip dirty-set insertion")

# Immutable inputs during revision, previous memo stamp strictly older.
update=body(R,"SetInput").need("if (old.value != value) { old.value = value old.changedAt = revision")
reuse=body(R,"CanReuse").need("if (memo.verifiedAt == revision) { return true }","memo.verifiedAt == 0u64",
    "Evaluate(dependency)","ChangedAt(dependency) > memo.verifiedAt")
evaluate=body(R,"Evaluate").need("depChangedAt > memo.verifiedAt","stale = true break","memo.compute(reader)")
publishfn=body(R,"Publish").need("memo.verifiedAt == 0u64 || memo.value != value","memo.changedAt = revision")
walk=body(INC+"ASTCacheCalculator","Walk").need("fileQueries.BeginRevision()","fileQueries.SetInput(inputKey, fingerprint)",
    "fileQueries.CanReuse(queryKey) && memoizedFiles.contains(path)","fileQueries.Publish(miss[1], miss[2]")
rev,verified,stamp,parent=BitVecs("revision verified changedAt parentStamp",64)
oldV,newV=BitVecs("oldValue newValue",64)
history=And(UGT(rev,verified),UGT(verified,0),ULE(stamp,verified))
hit=Bool("entryPresent")
def allowed(ch): return Or(verified==rev,And(verified!=0,ULE(ch,verified)))
stamp2=If(oldV!=newV,rev,stamp)
vc(walk,"file_revision",And(history,oldV!=newV),And(hit,allowed(stamp2)),And(hit,allowed(stamp)),
   "changed file fingerprint forbids parallel memo hit","keep stale input stamp")
vc(reuse,"revision_cold",And(rev!=0,verified==0,stamp==0),allowed(stamp),ULE(stamp,verified),
   "unverified dependency-free memo cannot be reused","remove zero-stamp guard")
vc(evaluate,"revision_stale",And(history,oldV!=newV),Not(UGT(stamp2,verified)),Not(UGT(stamp2,rev)),
   "serial evaluator reruns changed dependency","compare stamp against current revision")
vc(publishfn,"revision_parent",And(history,oldV!=newV,ULT(parent,rev),parent!=0,ULE(stamp,parent)),
   ULE(stamp2,parent),ULE(stamp,parent),"changed published output invalidates older dependent","skip publication stamp")
vc(update,"revision_cutoff",And(history,oldV==newV),Not(allowed(stamp2)),Not(allowed(rev)),
   "unchanged input preserves reusable memo","always rewrite changedAt")

# Incremental CGU session uses both halves of previous hash, then probes artifact.
lookup=body("codegen/IncrementalGen","LookupCachedObject").need("sharedDir.isEmpty() && PreviousHash(cguIdx) != Some(hash)",
    "!FileUtil.FileExist(cachedPath)","FileInfo(cachedPath).size <= 0","return Some(cachedPath)")
eq=body(G,"CGUContentHash.==").need("hi == rhs.hi && lo == rhs.lo")
attempt=body("codegen/IncrementalGen","TryReuseCachedObject").need("LookupCachedObject(cguIdx, hash) ?? return false",
    "if (!CopyCachedObjectToOutput(cachedPath, destObjPath)) { return false }","reusedFlags[cguIdx] = true")
length=I("objectBytes")
oldHash,newHash=BitVecs("previousHash contentHash",128)
checks=[Bool("manifestEntry"),Extract(127,64,oldHash)==Extract(127,64,newHash),
        Extract(63,0,oldHash)==Extract(63,0,newHash),Bool("objectExists"),length>0,Bool("copyOK")]
for i,name in enumerate(("entry","high","low","exists","nonempty","copy")):
    violation=oldHash!=newHash if i in (1,2) else Not(checks[i])
    vc(attempt if i==5 else lookup,"object_"+name,And(length>=0,violation),
       And(checks),And(drop(checks,i)),"CGU reuse requires "+name+" check","omit "+name+" gate")
policy=body(G,"ShouldUseCGUObjectCache")
terms=re.findall(r'(!?)options\.(?:target\.)?(\w+)',policy)
gates=[Not(Bool(k)) if neg else Bool(k) for neg,k in terms]
for i,(_,name) in enumerate(terms):
    vc(policy,"policy_"+name,Not(gates[i]),And(gates),And(drop(gates,i)),
       "incremental object cache honors "+name,"remove eligibility gate")
decode=body(G,"CGUObjectManifest.Decode").need("if (idxU64 >= splits) { return None }",
    "if (cursor.value != bytes.size) { return None }")
width=int(decode.get(r'count > \(bytes.size - cursor.value\) / (\d+)'))
stride=sum(map(int,re.findall(r'= read\((\d+)\)',decode.split("for (_ in 0..count)")[1])))
n,remaining=Ints("entries remaining")
vc(decode,"manifest_stride",And(n>=0,n<2**32,remaining>=0),
   And(n<=remaining/width,n*stride>remaining),And(n<=remaining/(width-1),n*stride>remaining),
   "all index and hash records fit before allocation","understate record width")


# Option differences as a loop invariant. If a mismatch witness k is still
# outstanding, advancing over equal entries must never pass it.
cursor=Int("cursor")
inc=scope.split("while (idx < serializedArgs.size)")[1].split("if (compilationArgsChange)")[0].count("idx++")
vc(scope,"option_mismatch_rank",And(validArgs,size==priorSize,opts,cursor>=0,cursor<=k,old[cursor]==new[cursor]),
   Or(cursor+inc>k,cursor+inc<=cursor),Or(cursor+inc+1>k,cursor+inc+1<=cursor),
   "equal-entry advance cannot jump over first changed option","double increment")
# Check the actual pre-hash byte stream, independently of downstream digest equality.
cg=body("codegen/IncrementalGen","ComputeCGUContentHash").need("hasher.UpdateInt64(serialized.size)",
    "for (arg in serialized) { hasher.UpdateString(arg) }","hasher.UpdateString(inputFile)",
    "hasher.UpdateLengthPrefixedBytes(fileBytes)","hasher.UpdateLengthPrefixedBytes(pgoBytes)")
flagwriter=body(G,"UpdateBool")
one,zero=map(int,flagwriter.get(r'if \(value\) \{ (\d+)u8 \} else \{ (\d+)u8'))
fields=re.findall(r'hasher.UpdateBool\(options\.(\w+)\)',cg.split("hasher.UpdateString(options.target")[0])
require(len(fields)==5,fields)
def flagBytes(prefix,missing=""):
    return Concat(*[If(Bool(prefix+key),V(one,8),V(zero,8)) for key in fields if key!=missing])
for f in fields:
    vc(cg,"backend_stream_"+f,Bool("a"+f)!=Bool("b"+f),flagBytes("a")==flagBytes("b"),
       flagBytes("a",f)==flagBytes("b",f),"option "+f+" changes bytes passed to CGU hasher","skip flag update")
for name in ("UpdateString","UpdateLengthPrefixedBytes"):
    feed=body(G,name).need("UpdateUInt64(UInt64(bytes.size)) UpdateRawBytes(bytes)")
    x,y,z=BitVecs("x y z",8)
    # Three bytes split 1+2 vs 2+1; changing boundaries cannot alias even
    # when the concatenated payloads are identical.
    def pack(prefix):
        return Concat(V(prefix,64),x,*( [V(2,64),y,z] if prefix==1 else [y,V(1,64),z] ))
    x1,y1,z1=BitVecs("x1 y1 z1",8)
    vc(feed,"framing_"+name,T,pack(1)==substitute(pack(2),(x,x1),(y,y1),(z,z1)),
       Concat(x,y,z)==Concat(x1,y1,z1),"length framing separates adjacent inputs","drop both length writes")
# Check manifest writer and reader as a single serialization path.
encode=body(G,"CGUObjectManifest.Encode").need("idx >= 0 && idx < splitNum")
pairs=re.findall(r'Put\(out, hash\.(\w+), (\d+)\)',encode)
readPairs=re.findall(r'let (hi|lo) = read\((\d+)\)',decode)
require(pairs==readPairs and len(pairs)==2,pairs)
put=body(G,"CGUObjectManifest.Put").need("width == 4 && n > UInt64(UInt32.Max)")
encodeShift=int(put.get(r'UInt64\(i \* (\d+)\)'))
decodeShift=int(decode.get(r'UInt64\((\d+) \* i\)'))
def rebuild(val,bytes,missing=-1):
    result=V(0,64)
    for j in range(bytes):
        if j!=missing:
            result=result|((LShR(val,j*encodeShift)&255)<<(j*decodeShift))
    return result
parts=[Extract(127,64,oldHash),Extract(63,0,oldHash)]
def restored(mut=-1):
    return Concat(*[rebuild(v,int(pairs[j][1]),7 if j==mut else -1) for j,v in enumerate(parts)])
for j,(half,_) in enumerate(pairs):
    vc(encode,"manifest_"+half,oldHash!=newHash,restored()==newHash,restored(j)==newHash,
       "manifest serialization cannot hide a changed object digest","omit highest "+half+" byte")
# The documented immutability precondition is material to validity.
observe("revision_contract",And(rev==1,verified==rev,stamp==rev,oldV==11,newV==12,allowed(stamp2)),
        revision=rev,before=oldV,after=newV,can_reuse=allowed(stamp2))
