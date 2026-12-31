"""Independent specifications and access obligations, additional to replay."""
import re
import z3 as z
from decisions import TAGS
from extract import var, LEAVES, tree
from vcgen import bv, truth, bit


def guarded_indices(e,eval_,path):
    """Reachability of each load under left-to-right Boolean evaluation."""
    if e[0] in LEAVES:
        return
    if e[0]=="index" and e[2][0]!="slice":
        yield path,eval_(e[1]),eval_(e[2])
    for i,child in enumerate(e[1:]):
        when=path
        if i==1 and e[0] in ("&&","||"):
            left=truth(eval_(e[1]))
            when=z.And(path,left if e[0]=="&&" else z.Not(left))
        yield from guarded_indices(child,eval_,when)


def properties(key,m,region,regs,post):
    domain,wrong,live=[],[],[]
    desc=""
    def arg(s):
        return m.val(var(s))
    def field(x,s):
        return m.op("get:"+s,x)
    def size(x):
        return field(x,"size")
    out=regs[-1]
    slots={row[0]:v for row,v in zip(region.code,regs)}
    if region.kind=="catalog":
        keys=[v for v,row in zip(regs,region.code) if row[0]=="key"]
        wrong.append(z.Not(z.Distinct(*keys)))
        desc=f"{len(keys)} distinct rule keys, no subsequent insertion overwrites a rule"
    elif key in TAGS:
        a,b=arg("this"),arg("b" if key=="TaskResult.+" else "other")
        domain.extend(z.ULT(v,len(TAGS[key])) for v in (a,b))
        if key=="TaskResult.+":
            wrong.append(out!=z.If(z.UGT(a,b),a,b))
            desc="join = max under Cached < Rebuild < Fatal"
        else:
            wrong.append(out!=bit(a==b))
            desc="equality iff identical enum tags"
        live.extend([a==b,a!=b])
    elif key=="MethodType.==":
        i=arg("i")
        a,b=size(arg("parameters")),size(field(arg("that"),"parameters"))
        reject,enter=map(truth,regs[:2])
        domain.extend([a>=0,b>=0])
        wrong.extend([z.And(enter,z.Or(i<0,i>=a,i>=b)),
                      z.And(z.Not(reject),i>=0,i<b,z.Not(enter))])
        live.extend([reject,enter,z.And(z.Not(reject),i==a,z.Not(enter))])
        desc="early reject or half-open step, both parameter reads in bounds"
    elif key=="snapshotBytes":
        x=arg("value")
        wrong.append(out!=z.ZeroExt(32,z.Extract(31,0,x)))
        desc="low 32 bits preserved and upper 32 zero"
    elif key=="singleLink":
        info=field(slots["local info"],"value")
        windows=any(node[0]=="send:malloc<UInt32>" for node in tree(region.code[1][1]))
        links=m.op("send:read",info,bv(10 if windows else 3))
        if windows:
            attr=m.op("send:read",info)
            forbidden=z.Or(z.Extract(4,4,attr)==1,z.Extract(10,10,attr)==1)
        else:
            attr=m.op("send:read",info,bv(2))
            forbidden=z.Extract(15,12,attr)!=8
        wrong.append(z.And(truth(out),z.Or(forbidden,links!=1,truth(m.op("send:isNull",info)))))
        live.extend([truth(out),out==0])
        desc="accepted handle has non-null info, permitted type bits and one link"
    elif key=="TaskContext.freshId":
        old=arg("idCounter")
        inc=slots["write idCounter"]
        domain.append(old!=bv(-1))
        wrong.extend([z.ULE(inc,old),out!=m.op("send:Generated",arg("TaskId"),inc-1)])
        desc="below UInt64.Max, strictly increasing counter and previous ID returned"
    elif key=="CompileTask.copy":
        tags=[]
        for name,value in slots.items():
            k=name.split()[1]
            x=arg(k)
            tag=m.op("present",x)
            tags.append(tag)
            wrong.extend([z.And(tag,value!=m.op("payload",x)),
                          z.And(z.Not(tag),value!=field(arg("this"),k))])
        live.extend([z.And(*tags),z.And(*map(z.Not,tags))])
        desc=f"{len(tags)} named overrides, missing fields inherit the corresponding original"
    elif key=="Renderer.breakLine":
        wrong.extend([slots["write column"]!=0, slots["write pendingIndent"]!=arg("indent"),
                      slots["write lineStart"]!=1])
        desc="newline resets column and preserves requested pending indent"
    elif key in ("AnalysisWorker.cancelled","AnalysisWorker.requestCancelled"):
        allowed=[arg("stopping")==0,arg("generation")==arg("ticket")]
        if key.endswith("requestCancelled"):
            allowed.append(m.op("present",arg("activeRequest")))
        wrong.append(truth(out)==z.And(*allowed))
        live.extend([truth(out),out==0])
        desc="accept only current generation while running"+(" with live request" if len(allowed)>2 else "")
    elif key=="CompletionSpan.init":
        for dst,e,_,_ in region.code:
            if dst.startswith("write inAssembly"):
                for path,base,i in guarded_indices(e,lambda t:m.val(t,regs),z.BoolVal(True)):
                    n=size(base)
                    domain.append(n>=0)
                    wrong.append(z.And(path,z.Or(i<0,i>=n)))
                    live.append(path)
        if len(live)!=3:
            raise ValueError("expected three call-stack loads")
        desc="short-circuit paths protect all three call-stack indices"
    elif key.endswith("Command.init") and key!="Command.init" and "cmdName" in region.code[0][0]:
        first,second=[x[1] for x in region.code[:2]]
        n=size(arg("args"))
        domain.append(n>0)
        head=m.val(first[2])
        tail=m.val(second[2][1])
        wrong.extend([head<0,head>=n,tail<0,tail>n,tail!=head+1])
        live.append(n==1)
        desc="nonempty argv, head in range and remaining slice starts immediately after it"
    elif key in ("ArtifactIndex.addOneTargetDeps","verifyModuleConfigPost","BoundedFileLogger.printLogs"):
        tests=[]
        for _,e,_,_ in region.code:
            if e[0]=="&&":
                tests.append(truth(m.val(e[1],regs)))
            elif e[0]=="call:addOneTypeDeps":
                tests.append(truth(m.val(e,regs)))
        wrong.append(truth(out)!=z.And(*tests))
        live.extend([out==0,truth(out)])
        desc=f"return success iff all {len(tests)} component checks succeeded"
    if key.endswith(".serialize"):
        desc=record_lookup(m,slots,dict(post),domain,wrong,live) or desc
    if region.kind not in ("match","copy"):
        guards=[t[1] for _,e,_,_ in region.code for t in tree(e) if t[0]=="choose"]
        for g in guards:
            p=truth(m.val(g,regs))
            live.extend([p,z.Not(p)])
    return domain,wrong,live,desc


def record_lookup(m,slots,post,domain,wrong,live):
    """Last-write-wins record against an unordered field contract at any key."""
    probe=z.BitVec("lookup.key",64)
    found=z.BoolVal(False)
    value=bv(0)
    required=[]
    keys=[]
    for label,expr in post.items():
        match=re.fullmatch(r"(call [0-9]+ )(call:[fF]ield(?:<.*>)?|send:addFieldIfSome) ([01])",label)
        if not match:
            continue
        optional=match[2]=="send:addFieldIfSome"
        if int(match[3])!=int(optional):
            continue
        second=label[:-1]+str(int(optional)+1)
        if second not in post:
            continue
        k,v=slots[label],slots[second]
        expected_k,expected_v=m.val(expr,spec=True),m.val(post[second],spec=True)
        keys.append(expected_k)
        hit=probe==k
        wanted=probe==expected_k
        if optional:
            hit=z.And(hit,m.op("present",v))
            wanted=z.And(wanted,m.op("present",expected_v))
            v=m.op("payload",v)
            expected_v=m.op("payload",expected_v)
        value=z.If(hit,v,value)
        found=z.Or(found,hit)
        wrong.append(z.And(wanted,z.Not(hit)))
        # Check the final value below, after all subsequent field emissions.
        required.append((wanted,expected_v))
    if not keys:
        return ""
    if len(keys)>1:
        if all(z.is_bv_value(k) for k in keys):
            wrong.append(z.Not(z.Distinct(*keys)))
        else:
            domain.append(z.Distinct(*keys))
    wrong.append(found!=z.Or(*[w for w,_ in required]))
    wrong.extend(z.And(w,value!=v) for w,v in required)
    live.extend([found,z.Not(found)])
    return f"{len(keys)} field arguments, arbitrary-key lookup preserves presence and value"
