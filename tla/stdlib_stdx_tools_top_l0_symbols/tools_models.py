from core import *

@model
def task_copy(c):
    fields=re.findall(r'public let (\w+)!:',SRC[c.name].split('public struct CompileTask {')[1].split(') { }')[0])
    params=re.findall(r'(\w+)!: (\?+)',c.s)
    paths=re.findall(r'(\w+): (\w+) \?\? this\.(\w+)',c.s)
    require(len(paths)==len(fields)==46 and fields==[k for k,_ in params]==[k for k,_,_ in paths],'copy coverage')
    nested=[k for k,t in params if t=='??']
    require(nested==['optLevel','compileTargetOutput','prevStageObj'],'optional fields')
    old,new={},{}
    for k in fields:
        old[k],new[k]=Ints('old_'+k+' new_'+k)
    has={k:Bool('override_'+k) for k in fields}
    out={k:If(has[a],new[a],old[b]) for k,a,b in paths}
    c.proof('all 46 fields have independent overrides',True,
            And(*[And(Implies(has[k],out[k]==new[k]),Implies(Not(has[k]),out[k]==old[k])) for k in fields]),
            ('reuse target path for package',Implies(Not(has['packagePath']),old['targetPath']==old['packagePath'])))
    for k in nested:
        c.proof('Some(None) clears '+k,And(old[k]>=0,has[k],new[k]==-1),out[k]==-1,
                ('collapse nested option',If(new[k]<0,old[k],out[k])==-1))

@model
def source_set(c):
    product,test,wasm,host,plugin,workspace,multi,lto,pipe,macro=Bools(
        'product test wasm host pluginRoot workspace multiplatform lto pipeline macro')
    out,wo,abi,exe_count=Ints('output wasmOutput pluginAbi exeCount')
    exe,static,dynamic,chir,obj=range(5)
    coerced=And(product,out==exe,test)
    target=choose((Not(product),chir),(coerced,static),(wasm,wo),out)
    split=And(Not(multi),Not(lto),product,pipe,Not(macro),one(target,dynamic,exe))
    typeonly=And(Not(lto),Or(target==static,split,target==chir))
    plugin_out=And(plugin,product,Not(test),Or(And(abi==1,wasm),And(abi==2,host)))
    filename=If(plugin_out,0,If(And(target==exe,exe_count<=1,Not(workspace)),1,0))
    directory=choose((plugin_out,0),(target==exe,1),2)
    compile_type=If(split,obj,target)
    link_type=If(split,target,-1)
    producer=If(product,If(split,2,1),0)
    pre=And(between(out,0,3),between(wo,0,3),exe_count>=0)
    c.proof('coercion before split, last task is producer, output placement',pre,
            And(Implies(coerced,And(target==static,Not(split))),Implies(Not(product),And(target==chir,producer==0)),
                (producer==2)==(compile_type==obj),Implies(split,And(typeonly,link_type==target)),
                Implies(plugin_out,And(filename==0,directory==0)),Implies(filename==1,directory==1)),
            ('publish compile instead of link',Implies(product,producer==1)))
    combine,root,supercfg,sub,req,registered,dm,dt,selected,selfdep,hp,tp,suffix=Bools(
        'combine root supercfg sub requires registered macroDep testDep selected self hostProducer targetProducer suffix')
    visit=If(And(combine,root),registered,Or(req,And(supercfg,sub)))
    exists=If(dm,hp,tp)
    fail=And(visit,Not(exists),selected,Not(selfdep))
    use=And(visit,exists)
    monitor=And(use,typeonly,pipe,Not(dm))
    direct=And(use,Not(monitor))
    link_dep=And(use,split,Not(dm),Not(dt))
    suffix_used=If(monitor,If(suffix,1,0),-1)
    c.cover('producer selection',And(pre,registered==tp),dict(skip=Not(visit),missing=fail,
            skippedSelf=And(visit,selfdep,Not(exists),Not(fail)),monitor=monitor,producer=direct,
            link=link_dep,macro=And(dm,direct),test=And(dt,split,use,Not(link_dep))))
    c.proof('host lookup, required producers, monitor suffix, link dependencies',And(pre,registered==tp),
            And(Implies(And(visit,selected,Not(selfdep)),Xor(use,fail)),Xor(monitor,direct)==use,
                Implies(And(visit,dm,hp),And(direct,Not(link_dep))),Implies(link_dep,monitor),
                Implies(And(monitor,Not(suffix)),suffix_used==0)),
            ('monitor macro dependencies',Implies(And(typeonly,pipe,use),monitor)))
    native,cross,guest,same,js=Bools('nativeForCross cross guest sameCross jsTarget')
    flags=If(Or(native,macro,And(host,cross)),0,If(And(guest,Or(Not(cross),Not(same))),2,1))
    prev=Int('incomingStages')
    stage_inputs=prev+1
    artifacts=2*prev
    tasks=If(split,2,1)
    assets=And(js,product)
    c.proof('guest flags, JS assets and previous stages',And(pre,prev>=0),
            And(Implies(flags==2,And(guest,Not(macro),Not(native),Not(And(same,cross)))),
                Implies(assets,producer==tasks),artifacts==2*(stage_inputs-1)),
            ('drop source read',stage_inputs==prev))

@model
def immutable(c):
    generic,written,changed,asm,derived,imp,pub,inst,gs,setter,called,dollar,suffix=Bools(
        'generic recorded changed asm derived imported public instantiated genericSetter setter called dollar endsSet')
    count,base,i,name_len=Ints('writes inherited index nameLength')
    writes=If(written,count,0)
    local=And(Not(generic),writes<=1,Not(changed),Not(asm),Not(derived))
    allowed=Not(Or(imp,pub,inst))
    prop=And(allowed,Not(gs),setter,Not(called))
    stripped=If(dollar,name_len-1-If(suffix,3,0),name_len)
    invalid,empty,ro=Bools('invalid emptyPath readonly')
    member=And(allowed,Not(Or(invalid,empty,ro)),writes<=1,Not(asm),Not(derived))
    c.proof('locals, setters, normalized names and inherited field slots',
            And(count>=0,name_len>=0,Implies(dollar,name_len>=1),Implies(And(dollar,suffix),name_len>=4),base>=0,i>=0),
            And(Implies(local,Not(Or(changed,asm,derived,generic,writes>1))),
                Implies(prop,Not(Or(gs,called,pub,imp,inst))),between(stripped,0,name_len),
                Implies(member,And(base+i>=base,Not(Or(ro,invalid,empty,asm,derived,writes>1))))),
            ('allow reassigned locals',Implies(And(Not(generic),writes<=2,Not(Or(changed,asm,derived))),writes<=1)))
    owner,decl,same,initialized,source_import,parent_pub,parent_inst=Bools(
        'owner genericDecl matchingKey initialized sourceImport parentPublic parentInstantiated')
    other=Int('otherWrites')
    generic_change=And(decl,other>0,same)
    global_emit=And(Not(source_import),initialized,Not(Or(imp,ro,pub,changed,writes>0)),
                    Or(Not(owner),Not(Or(parent_pub,parent_inst,generic_change))),Not(asm))
    c.cover('recommendations',And(count>=0,other>=0),dict(local=local,member=member,setter=prop,
            globalVariable=global_emit,changedGeneric=And(owner,generic_change,Not(global_emit))))
    c.proof('two-pass generic global suppression',And(count>=0,other>=0),
            And(Implies(And(owner,decl,same,other>0),Not(global_emit)),
                Implies(global_emit,And(initialized,writes==0,Not(Or(source_import,ro,pub,changed,imp,asm))))),
            ('forget generic write set',Implies(And(owner,decl,same,other>0,initialized,Not(Or(source_import,ro,imp,pub,changed,asm,parent_pub,parent_inst)),writes==0),global_emit)))


@model
def external_flow(c):
    valid,source,prop,dest,old,alias,arg1,arg2,global_arg,known=Bools(
        'callee source propagation destination marked alias first second globalArg knownGlobal')
    src=And(valid,source)
    via=And(valid,Not(src),prop)
    mark=Or(arg1,And(global_arg,known))
    any_arg=Or(mark,arg2)
    kind=Int('kind')
    store,element,load,field,tuple_,cast,other=range(7)
    add=And(dest,Or(src,And(via,any_arg)))
    transfer=choose((Or(src,via),Or(old,add)),(kind==store,mark),(kind==element,Or(old,mark)),
                    (one(kind,load,field,tuple_,cast),Or(old,And(dest,any_arg))),old)
    loaded=Or(alias,add)
    regular=Not(Or(src,via))
    c.cover('flow states',True,dict(source=src,propagate=And(via,add),invalid=And(src,Not(dest)),
            clear=And(regular,kind==store,old,Not(transfer)),retain=And(regular,kind==element,old,Not(mark),transfer),
            loaded=And(regular,kind==load,Not(old),transfer)))
    c.proof('source precedence, propagation, strong store and weak element update',between(kind,0,6),
            And(Implies(And(src,dest),And(transfer,loaded,Not(via))),
                Implies(And(via,dest,any_arg),And(transfer,loaded)),
                Implies(And(regular,kind==store),transfer==mark),
                Implies(And(regular,kind!=store,old),transfer),
                Implies(And(regular,between(kind,load,cast),dest,any_arg),transfer)),
            ('clear whole aggregate on clean element',Implies(And(regular,kind==element,old),mark)))
    init,global_dst,slot,zero,term,tzero,seen=Bools('initialize globalTarget returnSlot zero term termZero seen')
    add_global=And(kind==store,mark,init,global_dst)
    report=And(kind==store,mark,Not(init),slot,Not(seen))
    loc=If(zero,If(And(term,Not(tzero)),1,2),0)
    c.proof('initialization and deduplicated return diagnostics',True,
            And(Not(And(add_global,report)),Implies(report,Not(seen)),
                (loc==2)==And(zero,Or(Not(term),tzero))),
            ('emit duplicate return',Implies(And(kind==store,mark,Not(init),slot),Not(seen))))
    defined,static,owner,lambda_,cached,blocked,computed=Bools('defined static owner lambda cached guarded computed')
    member=And(defined,Not(static),Or(owner,lambda_))
    guard=If(cached,blocked,computed)
    i=Int('argIndex')
    emit=And(Not(init),valid,regular,If(i==0,mark,arg2),Not(guard))
    position=If(member,i,i+1)
    c.proof('member receiver offset and guarded callback filter',i>=0,
            And(Implies(emit,Not(Or(src,via,guard,init))),between(position,i,i+1),
                Implies(Not(member),position>0)),('number receiver as free function',position==i+1))
    correct=If(between(position%100,11,13),4,lookup(position%10,[(1,1),(2,2),(3,3)],4))
    ordinal = SRC[c.name].split('func argumentOrdinal(')[1].split('\n}')[0]
    require('argumentOrdinal(position)' in c.s and '${position}st' in ordinal and
            'lastTwo >= 11 && lastTwo <= 13' in ordinal, 'ordinal')
    two=position%100
    emitted=If(And(two>=11,two<=13),4,If(two%10==1,1,If(two%10==2,2,If(two%10==3,3,4))))
    c.proof('ordinal suffix',And(emit,i>=0),emitted==correct,('always st',correct==1))

@model
def shadow(c):
    file,context,body,has_fn,static,variable,block=Bools('file staticContext body hasFunction static variable block')
    tracked=Bool('previouslyTracked')
    function_block=Or(And(Not(file),tracked),And(body,block))
    c.proof('file reset clears remembered blocks and body entry registers a block',
            AtMost(file,body,variable,1),And(Implies(file,Not(function_block)),
            Implies(And(body,block),function_block)),
            ('skip registering body',Implies(And(body,block),tracked)))
    prior=If(file,False,context)
    save=Or(body,And(variable,static))
    active=If(body,Or(prior,And(has_fn,static)),If(And(variable,static),True,prior))
    c.proof('file reset and scoped static context',AtMost(file,body,variable,1),
            And(Implies(file,Not(active)),Implies(active!=prior,save),
                Implies(And(body,prior),active),Implies(And(variable,static),active)),
            ('overwrite enclosing static',Implies(And(prior,body),static)))
    lines=Ints('l0 l1 l2 now')
    cols=Ints('c0 c1 c2 column')
    def before(i,j):
        return Or(lines[i]<lines[j],And(lines[i]==lines[j],cols[i]<=cols[j]))
    size=Int('size')
    top=size
    for i in (2,1,0):
        top=If(And(top==i+1,Not(before(i,3))),i,top)
    pre=And(between(size,0,3),before(0,1),before(1,2))
    pre=And(pre,*[v>=0 for v in lines+cols])
    # Pending is prepended on pop, then appended after this scope leaves.
    pending=[]
    for j in (2,1,0):
        pending.insert(0,If(And(j>=top,j<size),j,-1))
    c.proof('deferred declarations retain increasing order',pre,
            And(*[Implies(And(a>=0,b>=0),a<b) for a,b in pairs(pending)]),
            ('append popped entries instead',And(*[Implies(And(a>=0,b>=0),a>b) for a,b in pairs(pending)])))
    c.proof('defer strictly later positions',pre,
            And(*[(i<top)==And(i<size,before(i,3)) for i in range(3)]),
            ('pop same position',Implies(And(size==1,lines[0]==lines[3],cols[0]==cols[3]),top==0)))
    isvar,isfn,actual,has_key,match_name,nonempty,instance,typebody,member_static,seen,same=Bools(
        'varMember fnMember exactKind key nameMatch nonempty previousInstance typeBody memberStatic reported self')
    visible=Not(And(instance,Or(active,And(isfn,member_static))))
    var_report=And(isvar,Or(And(nonempty,match_name),top>0))
    fn_report=And(isfn,Or(And(nonempty,has_key),size>0))
    emit=And(actual,Or(var_report,fn_report),visible,Not(Or(seen,same)))
    register=And(actual,typebody,Not(member_static),Or(isvar,And(isfn,has_key)))
    c.proof('per-stack visibility and instance registration',And(pre,Not(And(isvar,isfn))),
            And(Implies(And(instance,active),Not(emit)),Implies(emit,Not(Or(seen,same,Not(actual)))),
                Implies(And(isfn,register),has_key)),('ignore instance visibility',Implies(And(actual,isvar,top>0,Not(seen),Not(same)),emit)))

