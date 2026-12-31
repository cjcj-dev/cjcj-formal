from core import *
from itertools import product

@model
def func_layout(c):
    k=Int('kind')
    ctor,final,foreign,normal,operator,primary=range(6)
    ann,mods,op,gen,cons,matching,ret,params,body,identifier=Bools(
        'annotation modifiers operator generics constraints matching returnType parameters body identifier')
    generic_ok=Or(Not(cons),And(gen,matching))
    valid=And(generic_ok,Implies(one(k,foreign,normal,primary),identifier),
              choose((k==ctor,Not(Or(op,gen,ret,cons))),(k==foreign,Not(op)),(k==normal,Not(op)),
                     (k==operator,And(op,Not(Or(gen,cons)))),(k==primary,Not(Or(op,gen,ret,cons))),
                     (k==final,Not(Or(ann,mods,cons,gen,ret,params))),False))
    permitted=And(between(k,0,5),generic_ok,op==(k==operator),
                  Implies(one(k,ctor,primary,final),Not(Or(gen,ret))),
                  Implies(k==operator,Not(gen)),Implies(k==final,Not(Or(mods,ann,params))),
                  Or(identifier,one(k,final,ctor,operator)))
    c.cover('layout',Implies(op,mods),{**{kind:And(k==i,valid) for i,kind in enumerate(
            ['constructor','finalizer','foreign','normal','operator','primary'])},
            'bad name':And(k==normal,Not(identifier),Not(valid)),
            'invalid constraint':And(gen,cons,Not(matching),Not(valid)),
            'unsupported':And(k==6,Not(valid))})
    c.proof('six function kinds and unsupported fallback',Implies(op,mods),valid==permitted,
            ('accept generics on operator',Implies(And(k==operator,op,gen,Not(cons)),permitted)))
    comments=Int('commentNodes')
    # Prefix, keyword/name, optional generics, parameter node, optional suffixes.
    mods_out=Or(k==foreign,mods)
    head=comments+If(ann,2,0)+If(mods_out,2,0)
    width=choose((k==final,2),(one(k,ctor,primary),1),3)
    param_pos=head+width+If(gen,1,0)
    length=param_pos+1+If(ret,3,0)+If(cons,2,0)+If(body,2,0)
    c.proof('layout sizes and required terminals',And(valid,Implies(op,mods),comments>=0),
            And(param_pos>=comments+1,length>param_pos,Implies(k==foreign,head>=comments+2),
                Implies(k==final,param_pos==comments+2),Implies(body,length>=param_pos+3)),
            ('omit foreign modifier on empty list',Implies(k==foreign,mods)))

@model
def serialize_base(c):
    annotations=re.findall(r'case a: (\w+) =>(.*?)(?=case a:|case _ =>)',c.s,re.S)
    names=[k for k,_ in annotations]
    arms=[]
    for name,block in annotations:
        tag=re.findall(r'Annotation_(\w+)',block)
        payload=re.findall(r'annos.add\((?:CHIRFormat_(\w+)\.create\w+|serialize(DebugLocation))\(',block)
        require(len(tag)==len(payload)==1,name)
        arms.append((name,(tag[0],''.join(payload[0]))))
    spec={}
    for name in names:
        canonical='GeneratedFromForIn' if name=='GenerateFromForIn' else name
        spec[name]=(canonical.upper(),'DebugLocation' if name.startswith('Debug') else canonical)
    c.table(arms,spec,15)
    for family,wire,expected in [
        ('LinkType','Linkage','External Internal WeakOdr LinkonceOdr ExternalWeak'),
        ('SkipKind','SkipKind','NoSkip SkipDceWarning SkipForinExit SkipVic')]:
        mapping=re.findall(r'case '+family+r'\.(\w+) => CHIRFormat_\w+\.'+wire+r'_(\w+)',c.s)
        c.table(mapping,{k:re.sub(r'(?<!^)([A-Z])',r'_\1',k).upper() for k in expected.split()},len(expected.split()))
    k,t,v,ident=Ints('annotation tags values id')
    valid,present,body,loc=Bools('valid present body location')
    debug,wrapped,override,match_id=[names.index(s) for s in
        ('DebugLocationInfoForWarning','WrappedRawMethod','OverrideSrcFuncType','MatchCaseId')]
    emit=choose((k==debug,valid),(k==wrapped,Not(And(present,Not(body)))),(k==match_id,present),
                between(k,0,14))
    add_value=And(between(k,0,14),Or(k!=debug,valid),Or(k!=wrapped,Not(present),body),
                  Or(k!=match_id,present))
    c.proof('paired vectors remain aligned after one annotation',And(t==v,t>=0),
            t+If(emit,1,0)==v+If(add_value,1,0),
            ('drop only invalid debug payload',t+If(between(k,0,14),1,0)==v+If(add_value,1,0)))
    code=If(present,ident,0)
    c.proof('sentinels and nonzero offsets',between(ident,1,2**32-1),
            And((If(loc,ident,0)>0)==loc,(If(present,ident,-1)==-1)==Not(present),
                Implies(And(emit,present,one(k,wrapped,override)),code>0)))
    reader=(ROOT/REPOS['stdx']/'src/stdx/chir/deserialize.cj').read_text()
    require(all(t in reader for t in ['Some(getValueAs<Function>(', 'Some(getTypeAs<FuncType>(',
            'Value identifier 0 is not found.', 'Type identifier 0 is not found.']), 'reader changed')
    # Absent references should be omitted if reader requires nonzero IDs.
    patched=And(emit,Or(Not(one(k,wrapped,override)),present))
    c.proof('omitting absent reference annotations prevents zero ID reads',
            And(one(k,wrapped,override),between(ident,1,2**32-1)),Implies(patched,code!=0))
    for i in (wrapped,override):
        c.finding(names[i]+' zero ID rejected by reader',And(k==i,emit,Not(present),code==0),
                  tag=k,present=present,emitted=emit,id=code)

def cursor_fsm(c):
    # -1 is uninteresting, 0..2 notable actor IDs. Compare merge against a direct pair scan.
    runs=0
    for n in range(1,6):
        for actors in product(range(-1,3),repeat=n):
            by_actor=[[i for i,a in enumerate(actors) if a==k] for k in range(max(actors)+1)]
            order=[]
            for q in reversed(range(n)):
                if actors[q]<0: continue
                cursors=[0]*len(by_actor)
                while True:
                    best=-1
                    for actor,ls in enumerate(by_actor):
                        if actor==actors[q] or cursors[actor]==len(ls): continue
                        p=ls[cursors[actor]]
                        if p<q and (best<0 or p<best_pos):
                            best,best_pos=actor,p
                    if best<0: break
                    order.append((best_pos,q))
                    cursors[best]+=1
            require(order==[(p,q) for q in reversed(range(n)) for p in range(q)
                            if min(actors[p],actors[q])>=0 and actors[p]!=actors[q]],actors)
            runs+=1
    print(' ',runs,'actor merge traces')

@model
def record_window(c):
    cursor_fsm(c)
    n,L,d,raw,m,check,anchor=Ints('segments guide decisions abandonedAt firstMismatch checkFrom excludedAt')
    abandoned=Bool('abandoned')
    clamp=If(raw<0,0,If(raw>L,L,raw))
    # m is the first mismatch, or L if none. Applied entries must have been logged.
    domain=And(n>=0,L>=0,d>=0,between(m,0,L),between(check,0,L),between(anchor,-1,L-1),
               Implies(abandoned,clamp<=n))
    accept=And(d>=n,If(abandoned,m>=clamp,n>=L))
    salvaged=Or(abandoned,m<L)
    eff=If(abandoned,clamp,If(m<L,m,L))
    ex=If(And(salvaged,eff<=anchor),-1,anchor)
    start=If(salvaged,If(eff>n-1,n-1,eff),If(eff>0,eff-1,0))
    bound=If(check>eff,eff,check)
    c.cover('guide states',domain,dict(shortLog=d<n,abandonMismatch=And(abandoned,m<clamp,d>=n),
            shortWindow=And(Not(abandoned),d>=n,n<L),empty=And(accept,n==0),
            faithful=And(accept,Not(salvaged),n>0),abandon=And(accept,abandoned,n>0),
            mismatch=And(accept,Not(abandoned),m<L)))
    # Matched prefix uses Keep on switch, Strand on non-switch and Grant on a chosen strand.
    entry,chosen,grant=Ints('guideKind chosen grant')
    switch=Bool('switch')
    match=choose((entry==0,And(chosen<0,switch)),(entry==1,And(chosen<0,Not(switch))),chosen==grant)
    c.proof('guide kind disambiguation',And(between(entry,0,2),grant>=0),
            match==If(chosen<0,entry==If(switch,0,1),And(entry==2,chosen==grant)),
            ('ignore boundary kind',Implies(And(entry==0,chosen<0),match)))
    c.proof('matched prefix, exclusion lifetime, empty and nonempty starts',And(domain,accept),
            And(eff<=d,eff<=m,eff<=n,ex<eff,bound<=eff,
                Implies(n>0,between(start,0,n-1)),Implies(And(salvaged,eff<n),start==eff)),
            ('keep excluded anchor at divergence',anchor<eff))
    c.proof('no partial log, faithful truncation or abandoned mismatch accepted',domain,
            Implies(Or(d<n,And(Not(abandoned),n<L),And(abandoned,m<clamp)),Not(accept)))
    # Symbolic window of four positions. Uninterpreted event predicates summarize HB and sleep helpers.
    sleep=Bool('sleepChar')
    res=[Bool('sleep%d'%i) for i in range(4)]
    need=[Bool('need%d'%i) for i in range(4)]
    block=IntVal(-1)
    snaps=[sleep]
    state=BitVecVal(0,4)
    for i in range(4):
        keep,inject=BitVecs('keep%d inject%d'%(i,i),4)
        live=And(sleep,block<0)
        new=(state & keep) | inject
        c.proof('update precedes injection %d'%i,live,(new & inject)==inject,
                ('discard after injection',(((state | inject)&keep)&inject)==inject) if i==0 else None)
        state=If(live,new,state)
        block=If(And(live,res[i],i>=bound),i,block)
        if i<3: snaps.append(And(sleep,block<0,need[i+1]))
    p,q=Ints('p q')
    hb,adj,dep,pars=Bools('hb adjacent dependence parsimonious')
    race=And(q>=start,hb,adj,dep,pars)
    child=And(race,Not(And(block>=0,block<=q)))
    pre=And(domain,accept,n==4,between(p,0,2),between(q,p+1,3),Implies(race,lookup(p,list(enumerate(need)),False)))
    blocked=Or(*[And(sleep,res[i],i>=bound,i<=q) for i in range(4)])
    c.proof('first sleep blocks inclusive tail, snapshots exist, spawn alone never races',pre,
            And(child==And(race,Not(blocked)),Implies(And(child,sleep),lookup(p,list(enumerate(snaps)),False)),
                Implies(Not(dep),Not(child)),(block>=0)==Or(*[And(sleep,res[i],i>=bound) for i in range(4)])),
            ('allow race ending at block',And(race,Or(block<0,block>=q))==child))
    peers1,peers2=Ints('peers1 peers2')
    pushes=If(block>=0,1,0)+peers1+peers2
    c.proof('one sibling on block plus every rescue peer',And(peers1>=0,peers2>=0),
            (pushes>peers1+peers2)==(block>=0),
            ('suppress rescue on sleep',Implies(block>=0,pushes==1)))

