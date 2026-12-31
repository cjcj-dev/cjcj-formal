from core import *
from itertools import product

def qualified(text,offset):
    b=text.encode()
    def ident(x):
        return 65<=x<=90 or 97<=x<=122 or 48<=x<=57 or x==95 or x>=128
    def skip(i):
        while i and b[i-1] in (32,9): i-=1
        return i
    if not b: return ''
    probe=offset
    if probe>=len(b) or not ident(b[probe]):
        if probe and ident(b[probe-1]): probe-=1
        else: return ''
    start=end=probe
    while start and ident(b[start-1]): start-=1
    while end<len(b) and ident(b[end]): end+=1
    result=b[start:end]
    while start:
        i=skip(start)
        if not i: break
        if b[i-1]==46: sep=b'?.' if i>=2 and b[i-2]==63 else b'.'
        elif i>=2 and b[i-2:i]==b'::': sep=b'::'
        else: break
        i=skip(i-len(sep))
        suffix=b''
        if i and b[i-1]==41:
            stop=i
            depth=1
            i-=1
            while i and depth:
                i-=1
                depth+=(b[i]==41)-(b[i]==40)
            if depth:
                result=sep+result
                break
            suffix=b[i:stop]
            i=skip(i)
        if not i or not ident(b[i-1]):
            result=sep+suffix+result
            break
        start=i
        while start and ident(b[start-1]): start-=1
        result=b[start:i]+suffix+sep+result
    return result.decode()

@model
def qualified_token(c):
    for prefix,sep,suffix,ws in product(['a','a.b','_0','中'],['.','?.','::'],['','()','(f(1))'],['',' ','\t']):
        text=prefix+suffix+ws+sep+ws+'bar'
        for i in range(len(text.encode())-3,len(text.encode())+1):
            require(qualified(text,i)==prefix+suffix+sep+'bar',text)
    for text,want in [('', ''),(' ',''),('x\nbar','bar'),('::x','::x'),('().x','.()x'),('a).b','.b')]:
        require(qualified(text,len(text))==want,text)
    n,o,ws,start,depth,ch=Ints('size offset whitespace start depth byte')
    here,prev,dot,optional,double=Bools('here previous dot optional colonPair')
    probe=If(And(o<n,here),o,If(And(o>0,prev),o-1,-1))
    sep=choose((And(ws>0,dot),If(And(ws>=2,optional),2,1)),(And(ws>=2,double),2),0)
    pre=And(between(o,0,n),between(ws,0,start),start<=n,depth>0)
    c.proof('cursor fallback, separator and balanced scan progress',pre,
            And(Or(probe==-1,between(probe,0,n-1)),Implies(sep>0,between(ws-sep,0,start-1)),
                depth+If(ch==41,1,If(ch==40,-1,0))>=0),
            ('unconditional two-byte optional separator',Implies(And(dot,optional,ws>0),ws>=2)))
    # Scan backwards from the final close in f("x").bar. The payload byte is symbolic.
    payload=Int('quotedByte')
    d=IntVal(1)
    for byte in [34,payload,34,40,102]:
        d=If(d>0,d+If(byte==41,1,If(byte==40,-1,0)),d)
    f,g=Ints('calleeA calleeB')
    c.finding('different callees collapse to .bar',
              And(f==102,g==103,between(payload,32,126),payload!=34,d>0,If(d>0,0,f)==If(d>0,0,g)),
              first=f,second=g,quoted=payload,depth=d)
    for text in ('f(")").bar','g(")").bar'):
        require(qualified(text,8)=='.bar',text)

@model
def collect(c):
    expected=dict(RUNTIME_FN='RuntimeFn',NO_HEAP_ALLOC='NoHeapAlloc',NO_STACK_GROW='NoStackGrow',
                  FASTNATIVE='FastNative',JS='JS',JS_EXPORT='JSExport',C='C',WHEN='When')
    c.table(re.findall(r'case AstAnnotationKind\.(\w+) => tr\("@(\w+):',c.s),expected,8)
    k=Int('node')
    fn,main,decl,ann,ref,member,typ,qual,call,other=range(10)
    invalid,success,damaged,lowered,found,macro,target,ctor,outer,body,arg,named,equal=Bools(
        'invalid succeeded damaged lowered location macro target constructor outer body namedArg namedParam equal')
    live=Not(invalid)
    damage=And(live,Not(success),k==fn,damaged)
    remap=And(live,k==main,lowered)
    declaration=And(live,one(k,fn,main,decl))
    hover=And(live,k==ann,found)
    macro_hover=And(live,one(k,ref,member),macro)
    resolved=And(live,one(k,ref,member,typ,qual),target)
    identity=If(resolved,If(And(k==ref,ctor,outer),2,1),0)
    bind=And(live,k==call,target,body,arg,named,equal)
    c.cover('semantic actions',between(k,0,9),dict(skip=invalid,damaged=damage,main=remap,
            declaration=declaration,annotation=hover,macro=macro_hover,constructor=identity==2,
            member=And(k==member,resolved),referenceType=And(k==typ,resolved),
            qualifiedType=And(k==qual,resolved),argument=bind))
    c.proof('invalid nodes skip binding, damaged functions and lowered main identity',between(k,0,9),
            And(Implies(invalid,Not(Or(damage,remap,declaration,hover,macro_hover,resolved,bind))),
                Implies(damage,And(declaration,Not(success))),Implies(remap,declaration),
                Implies(identity==2,And(k==ref,ctor,outer)),
                Implies(And(live,k==member,target),identity==1)),
            ('redirect member references as constructors',Implies(And(resolved,ctor,outer),identity==2)))
    c.proof('nested named-parameter join',True,Implies(bind,And(arg,named,equal,body)),
            ('bind positional parameter',Implies(And(live,k==call,target,body,arg,equal),bind)))
    require('catch (_: Exception) {}' in c.s and c.s.count('return VisitAction.WALK_CHILDREN')==2,'completion failure isolation')

@model
def rename_packages(c):
    # Directed dependencies on three packages. Exhaust every graph, including self-imports.
    total=cycles=0
    for graph in range(512):
        deps=[{j for j in range(3) if j!=i and graph&(1<<(3*i+j))} for i in range(3)]
        done=set()
        while len(done)<3:
            size=len(done)
            for i in range(3):
                if i not in done and deps[i]<=done: done.add(i)
            if size==len(done): break
        cyclic=any(i in deps[j] or any(i in deps[k] for k in deps[j]) for i in range(3) for j in deps[i])
        require((len(done)<3)==cyclic,graph)
        cycles+=cyclic
        total+=1
    print(' ',total,'package graphs,',cycles,'cyclic')
    completed,selfdep,local,dep_done,pre_cancel,post_cancel,success,project,listed,parent=Bools(
        'completed self local done cancelBefore cancelAfter succeeded project listed sameParent')
    ready=Not(And(Not(selfdep),local,Not(dep_done)))
    peer=If(project,listed,parent)
    create=And(Not(completed),ready,Not(pre_cancel))
    publish=And(create,Not(post_cancel),success)
    destroyed=If(create,1,0)
    c.proof('readiness, project peer selection, cancellation and finally cleanup',True,
            And(Implies(publish,Not(Or(pre_cancel,post_cancel,Not(success)))),
                Implies(And(local,Not(selfdep),publish),dep_done),Implies(And(project,peer),listed),
                Implies(And(create,Or(post_cancel,Not(success))),destroyed==1)),
            ('cleanup only published packages',Implies(create,publish)))
    export,decl,source,in_map,loc,has_decl,decl_local,duplicate=Bools(
        'exportKey declaration inSources inExports locInSources hasDecl declLocal duplicate')
    exported=And(decl,export)
    resolved=And(export,in_map)
    identity=If(And(has_decl,decl_local),If(resolved,2,1),0)
    previous=Int('previousIdentity')
    conflict=And(loc,duplicate,previous!=identity)
    c.proof('local vs external identities and duplicate conflict',True,
            And(Implies(exported,export),Implies(identity==2,And(in_map,export,decl_local)),
                Implies(And(loc,duplicate,Not(conflict)),previous==identity)),
            ('last writer wins',Implies(And(loc,duplicate),previous==identity)))
    # Offsets in both roles use the end of an edit, including the exact boundary.
    at,lo,hi,length,decl_at=Ints('offset first last replacement declarationOffset')
    same_path=Bool('samePath')
    def mapped(x):
        return If(And(same_path,hi<=x),x+length-(hi-lo),x)
    c.proof('mapped starts remain ordered across an earlier edit',
            And(lo>=0,hi>lo,length>0,at>=0,at<decl_at,Or(at<=lo,at>=hi),Or(decl_at<=lo,decl_at>=hi)),
            And(mapped(at)<mapped(decl_at),Implies(And(at==hi,same_path),mapped(at)==lo+length)),
            ('skip edit ending at reference',Implies(And(at==hi,same_path),mapped(at)==at)))
    # Local candidate declarations keep mapped identities, external ones use the export key.
    # Project argv inserts the candidate root immediately after the program name.
    argc,index=Ints('argc position')
    shifted=If(index==0,0,index+1)
    c.proof('project candidate import root precedes existing arguments',
            And(project,argc>=1,between(index,0,argc-1)),
            And(shifted!=1,between(shifted,0,argc),Implies(index>0,shifted>1)),
            ('append candidate root',Implies(index>0,index>argc)))
    # A key includes mapped path, offset and declaration bit. Counts are distinct keys.
    old,new=[Bools(prefix+'0 '+prefix+'1 '+prefix+'2 '+prefix+'3') for prefix in ('old','new')]
    same=Bools('id0 id1 id2 id3')
    subset=And(*[Implies(a,And(b,e)) for a,b,e in zip(old,new,same)])
    size=lambda xs: Sum([If(x,1,0) for x in xs])
    exact=And(*[And(a==b,Implies(b,e)) for a,b,e in zip(old,new,same)])
    c.proof('two-way graph equality including unrelated references',True,
            And(subset,size(old)==size(new))==exact,('skip cardinality',subset==exact))

