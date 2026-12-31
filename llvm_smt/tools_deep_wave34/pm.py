from core import *

def versions():
    path='cjpm/config/dep_version'
    b=Body(path,'SingleVersion.compare')
    order=re.findall(r'if \(this\.(\w+) != that\.\1\) \{ return if \(this\.\1 (.) that\.\1\) \{ Ordering\.(\w+) \} else \{ Ordering\.(\w+) \}',b.body)
    b.need('return Ordering.EQ')
    fields=['majorVersion','minorVersion','patchVersion']
    def compare(a,c,rules=order):
        out=IntVal(0)
        for key,op,left,right in reversed(rules):
            i=fields.index(key)
            gt={'GT':1,'LT':-1}
            out=If(a[i]!=c[i],If(OPS[op](a[i],c[i]),gt[left],gt[right]),out)
        return out
    x,y,z=[Ints(' '.join(k+str(i) for i in range(3))) for k in 'xyz']
    domain=nonneg(*x,*y,*z)
    eq=And(*[a==c for a,c in zip(x,y)])
    def less(a,c):
        return Or(a[0]<c[0],And(a[0]==c[0],Or(a[1]<c[1],And(a[1]==c[1],a[2]<c[2]))))
    xy=compare(x,y)
    b.check('version_order_matches_lexicographic',domain,xy,compare(x,y,order[::-1]),
            lambda v:(v<0)==less(x,y),'compare patch first')
    b.check('version_identity_all_components',domain,xy,compare(x,y,order[:-1]),
            lambda v:(v==0)==eq,'skip patch')
    b.check('version_antisymmetry',domain,xy,If(xy==0,1,xy),lambda v:v==-compare(y,x),'return GT on tie')
    # A faulty tie fallback on the first two equal components breaks strict transitivity.
    def chain(cmp):
        return Implies(And(cmp(x,y)<0,cmp(y,z)<0),cmp(x,z)<0)
    def bad(a,c):
        return If(a[0]!=c[0],compare(a,c),If(a[1]!=c[1],compare(a,c),If(a[2]==c[2],0,-1)))
    b.check('version_strict_transitivity',domain,chain(compare),chain(bad),lambda v:v,'always LT for unequal patches')

    def step(direction):
        f=Body(path,'SingleVersion.'+('upgrade' if direction==1 else 'downgrade'))
        branches=re.findall(r'if \(this\.(\w+) ([<>]) (Int64.Max|0)\) \{ ([^{}]+) \}',f.body)
        def run(a,mut=False):
            out=a[:]
            for key,op,limit,body in reversed(branches):
                i=fields.index(key)
                cond=OPS[op](a[i],MAX if limit=='Int64.Max' else 0)
                state=a[:]
                for target,assign,val in re.findall(r'this\.(\w+) ([+-]?=) (Int64.Max|\d+)',body):
                    j=fields.index(target)
                    n=MAX if val=='Int64.Max' else int(val)
                    new=n if assign=='=' else OPS[assign[0]](a[j],n+int(mut))
                    state[j]=new
                out=[If(cond,l,r) for l,r in zip(state,out)]
            return out
        return f,run
    up,U=step(1)
    down,D=step(-1)
    for f,fn,inv,sign,title in [(up,U,D,1,'successor'),(down,D,U,-1,'predecessor')]:
        edge=MAX if sign==1 else 0
        active=And(domain,Or(*[i!=edge for i in x]))
        f.check(title+'_strict_progress',active,fn(x),x,lambda v:compare(v,x)==sign,'drop update')
        f.check(title+'_no_intermediate_version',active,fn(x),fn(x,True),
                lambda v:Not(And(compare(y,x)==sign,compare(v,y)==sign)),'step by two')
        f.check(title+'_inverse_across_carries',active,fn(x),fn(x,True),
                lambda v:And(*[i==j for i,j in zip(inv(v),x)]),'double increment or decrement')
        f.check(title+'_component_bounds',domain,fn(x),fn(x,True),lambda v:nonneg(*v),'step past component limit')
    f=Body(path,'RequireRange.isMatchWith')
    lo,hi,a,c,t=Ints('lo hi a c t')
    def member(l,h,v,f=f):
        return f.expr(r'return (.+) \}$',{'this.floor':l,'this.ceil':h,'version':v})
    valid=And(nonneg(lo,hi,a,c,t),lo<=hi,a<=c)
    both=And(member(lo,hi,t),member(a,c,t))
    l,h=If(a>lo,a,lo),If(c<hi,c,hi)
    f.check('closed_intersection_membership',valid,both,Or(member(lo,hi,t),member(a,c,t)),
            lambda v:v==And(l<=t,t<=h),'union instead of intersection')
    f.check('intersection_witness_at_max_floor',valid,And(member(lo,hi,l),member(a,c,l)),
            And(member(lo,hi,lo),member(a,c,lo)),lambda v:v==And(lo<=c,a<=hi),'keep first floor')
    f.check('touching_ranges_singleton',And(valid,hi==a),both,And(both,t<hi),
            lambda v:v==(t==a),'open upper boundary')
    f=Body(path,'RequireVersion.init','versionStr')
    f.need('if (!floorStr.isEmpty() && (floorSign == "("))','if (floor == SingleVersion.maxVersion())',
           'valid = false','floor.upgrade()', 'if (!ceilStr.isEmpty() && (ceilSign == ")"))',
           'if (ceil == SingleVersion.minVersion())','valid = false','ceil.downgrade()')
    # Abstract ranks on a discrete order, justified by the successor/predecessor lemmas.
    p,q=Bools('openLeft openRight')
    top=(MAX+1)**3-1
    ok=Not(Or(And(p,lo==top),And(q,hi==0)))
    L,H=If(p,lo+1,lo),If(q,hi-1,hi)
    keep=f.expr(r'if \((valid && floor .+? ceil)\)',{'valid':ok,'floor':L,'ceil':H})
    pre=And(lo>=0,hi>=0,t>=0,lo<=top,hi<=top,t<=top)
    f.check('open_range_normalization',pre,And(keep,member(L,H,t)),And(keep,member(lo,H,t)),
            lambda v:v==And(If(p,t>lo,t>=lo),If(q,t<hi,t<=hi)),'skip lower upgrade')
    f.check('empty_range_elimination',pre,keep,And(ok,L<H),
            lambda v:v==(hi-lo>=If(p,1,0)+If(q,1,0)),'discard singleton')

def graph():
    path='cjpm/implement/topological_sorting'
    b=Body(path,'packageReruiresSort')
    b.need('sort(queue, by: cmpStr, stable: true)','let cur = queue[0]','queue.remove(at: 0)',
           'pkgSort.add(cur)','if (!v.requires.contains(cur)) { continue }')
    dec=b.num(r'edges\[k\] -= (\d+)')
    # Symbolically execute Kahn on every directed 3-vertex simple relation including loops.
    nodes=range(3)
    e=[[Bool(f'e{i}{j}') for j in nodes] for i in nodes]
    src=Body(path,'getPackageRequireDependency')
    src.need('edges[p] = pkgMap[p].requires.size','edges[p] = 0')
    degree=[Sum([If(t,1,0) for t in row]) for row in e]
    def kahn(delta,init='==',unlock='==',reverse=False):
        d=degree[:]
        ready=[OPS[init](v,b.num(r'cnt == (\d+)')) for v in d]
        ranks=[IntVal(3)]*3
        for k in nodes:
            chosen=[And(ready[i],Not(Or(ready[i+1:] if reverse else ready[:i]))) for i in nodes]
            for i in nodes:
                hit=Or([And(e[i][j],chosen[j]) for j in nodes])
                ranks[i]=If(chosen[i],k,ranks[i])
                d[i]=If(hit,d[i]-delta,d[i])
                ready[i]=Or(And(ready[i],Not(chosen[i])),
                            And(hit,OPS[unlock](d[i],b.num(r'edges\[k\] == (\d+)'))))
        return ranks
    rank=kahn(dec)
    reach=e
    for k in nodes:
        reach=[[Or(reach[i][j],And(reach[i][k],reach[k][j])) for j in nodes] for i in nodes]
    cycle=Or([reach[i][i] for i in nodes])
    full=lambda r:And([v<3 for v in r])
    b.check('kahn_complete_iff_acyclic',[],rank,kahn(0),lambda r:full(r)==Not(cycle),'omit edge decrement')
    b.check('kahn_dependencies_precede_consumers',[],rank,kahn(dec,init='>='),
            lambda r:And([Implies(And(e[i][j],r[i]<3),r[j]<r[i]) for i in nodes for j in nodes]),'queue all vertices')
    b.check('kahn_residue_reaches_cycle',[],rank,kahn(dec,unlock='<'),
            lambda r:And([(r[i]==3)==Or([And(reach[i][j],reach[j][j]) for j in nodes]) for i in nodes]),'miss zero transition')
    b.check('kahn_lexicographic_ready_priority',[],rank,kahn(dec,reverse=True),
            lambda r:And([Implies(And(r[i]<3,r[i]<r[j]),Or([And(e[j][k],r[k]>=r[i]) for k in nodes]))
                          for i in nodes for j in range(i)]),'take greatest ready name')
    f=Body('cjpm/implement/map','findTarjanCycles')
    u,w,parent,idx,n=Ints('u w parent idx n')
    active,loop=Bools('active loop')
    f.need('else if (onStack[w])','low[u] = index[w]','low[parent] = low[u]',
           'if (low[u] == index[u])','if (members.size == 1)','if (w == u) { selfLoop = true; break }')
    lower=f.expr(r'if \((index\[w\] [<>] low\[u\])\)',{'index[w]':w,'low[u]':u})
    new=If(And(active,lower),w,u)
    f.check('tarjan_backedge_minimum',nonneg(u,w),new,If(active,w,u),
            lambda v:And(v<=u,Implies(active,v<=w)),'overwrite lowlink unconditionally on active edge')
    f.check('tarjan_completed_component_isolation',And(nonneg(u,w),Not(active)),new,If(lower,w,u),
            lambda v:v==u,'ignore stack membership')
    child=f.expr(r'if \((low\[u\] [<>] low\[parent\])\)',{'low[u]':u,'low[parent]':parent})
    f.check('tarjan_child_ancestor_propagation',And(nonneg(u,parent,idx),parent<=idx),If(child,u,parent),parent,
            lambda v:(v==idx)==And(parent==idx,u>=idx),'omit child merge')
    emit=f.expr(r'if \((members.size [^)]* selfLoop)\)',{'members.size':n,'selfLoop':loop})
    f.check('tarjan_nontrivial_or_reflexive_scc',n>=1,emit,n>=2,lambda v:Not(v)==And(n==1,Not(loop)),'ignore self-loop')
    f=Body('cjpm/util/graph','filterVertices')
    f.need('adj[i].add(j)','where !removed.contains(j)','where !removed.contains(i)')
    a,b,c,d,g,h=Bools('a b c d g h')
    def bypass(old,x,y):
        return Or(old,f.expr(r'if \((adj\[i\].+?contains\(j\))\)',{'adj[i].contains(k)':x,'adj[k].contains(j)':y}))
    # edges 01,12,23,02,13,03 with 1 and 2 eliminated
    via1=bypass(bypass(h,a,g),bypass(d,a,b),c)
    via2=bypass(bypass(h,d,c),a,bypass(g,b,c))
    f.check('vertex_elimination_order_independent',[],via1,bypass(bypass(h,a,g),d,c),
            lambda v:v==via2,'use stale adjacency')
    f.check('bypass_exact_path_summary',[],via1,bypass(False,bypass(d,a,b),c),
            lambda v:v==Or(h,And(a,g),And(d,c),And(a,b,c)),'erase prior paths')

def build():
    b=Body('cjpm/implement/build_parallel','processAskedTasks')
    b.need('graph.toposort where !dirtyTasks.contains(id)','var isClean = config.incremental',
           'dependencies |> all { it => !dirtyTasks.contains(it) }','continue','if (!isClean) { dirtyTasks.add(id)')
    terms=re.findall(r'isClean &&= (.+?) (?=let hashDeps|isClean|if \(!isClean)',b.body)
    inc,derived,hashok,valid,a,c,old=Bools('inc derived hashok valid a c old')
    def dirty(x,y,drop='',der=derived,was=old):
        clean=And(Not(x),Not(y))
        fast=b.expr(r'if \((areDepsClean .+? id.isDerived)\)',{'areDepsClean':clean,'id.isDerived':der})
        checks={'areDepsClean':clean,'cache.computeDependenciesHash(hashDeps) == cache.readInputHash(id)':hashok,
                'taskContext.taskStorage[id].readValidCachedValue()':valid}
        return Or(was,Not(Or(fast,And(inc,*[checks[t] for t in terms if t!=drop]))))
    out=dirty(a,c)
    b.check('dirty_diamond_join',Or(a,c),out,dirty(a,c,terms[0]),lambda v:v,'omit dependency conjunction')
    b.check('transitive_invalidation',a,dirty(dirty(a,c),c),dirty(c,c),
            lambda v:v,'skip upstream predecessor')
    b.check('derived_clean_inputs_recompute',And(derived,Not(Or(a,c,old))),out,dirty(a,c,der=False),
            lambda v:Not(v),'disable derived fast path')
    b.check('cache_hit_requires_input_hash',Not(derived),out,dirty(a,c,terms[1]),
            lambda v:Implies(Not(v),hashok),'ignore input hash mismatch')
    b.check('cache_hit_requires_valid_output',Not(derived),out,dirty(a,c,terms[2]),
            lambda v:Implies(Not(v),valid),'ignore invalid cached artifact')
    b.check('dirty_set_inflationary',[],out,dirty(a,c,was=False),lambda v:Implies(old,v),'recheck previously dirty node')
    b.check('incremental_exact_reuse',And(Not(derived),Not(old)),out,Or(out,inc),
            lambda v:Not(v)==And(inc,Not(a),Not(c),valid,hashok),'invert incremental policy')
    path='cjpm/config/lock'
    f=Body(path,'outputVersion')
    missing1,missing2,missing3,missing4,legacy=Bools('mv ms sv ss legacy')
    def missing(v,s):
        return f.expr(r'if \((dep.version.isNone\(\).*?dep.source.isNone\(\))\)',
                      {'dep.version.isNone()':v,'dep.source.isNone()':s})
    f.need('if (version == 0)','for (deps in [requires, scripts])','return 0','return MODULE_LOCK_VERSION')
    r,s=missing(missing1,missing2),missing(missing3,missing4)
    keep=And(legacy,Or(r,s))
    f.check('lock_migration_requires_both_sections',legacy,keep,r,
            lambda v:Not(v)==Not(Or(missing1,missing2,missing3,missing4)),'skip scripts')
    f.check('lock_no_downgrade',Not(legacy),keep,Or(r,s),lambda v:Not(v),'drop v0 guard')
    # Sort contract on distinct arbitrary key ranks. Values travel with their keys.
    a,c,d,va,vc,vd=Ints('keyA keyC keyD valA valC valD')
    keys=[a,c,d]
    def ordered(seq):
        arr=list(seq)
        for i,j in ((0,1),(1,2),(0,1)):
            x,y=arr[i],arr[j]
            arr[i],arr[j]=If(x<y,x,y),If(x<y,y,x)
        return arr
    f=Body(path,'writeLockSection')
    f.need('let names = deps.keys().toArray()','sort(names)','for (name in names)','TomlString(name)','serializeLockDep(deps[name])')
    perm=Ints('p0 p1 p2')
    pre=And(Distinct(*keys),Distinct(*perm),*[Or([k==v for k in keys]) for v in perm])
    f.check('lock_section_permutation_invariance',pre,ordered(perm),perm,
            lambda v:And([x==y for x,y in zip(v,ordered(keys))]),'omit sort')
    f=Body(path,'serializeLockDeps')
    f.need('sort(names)','for (name in names)','Field(name','serializeLockDep(deps[name])')
    def lookup(k):return If(k==a,va,If(k==c,vc,vd))
    names=ordered(keys)
    f.check('lock_key_value_association',Distinct(*keys),list(map(lookup,names)),[va,vc,vd],
            lambda vals:And([Or([And(k==x,v==y) for k,v in zip(names,vals)]) for x,y in zip(keys,[va,vc,vd])]),
            'serialize in old value order')
    f=Body(path,'serializeLockDep')
    f.need('HashSet<String>(dep.dependencies).toArray()', 'sort(names)','field("dependencies", names)')
    unique=1+If(a==c,0,1)+If(Or(d==a,d==c),0,1)
    f.check('lock_dependency_deduplication',[],unique,IntVal(3),
            lambda v:(v==3)==Distinct(*keys),'remove HashSet conversion')
    f=Body(path,'encodeLockRef')
    g=Body(path,'decodeLockRef')
    byte,i,n=Ints('byte i n')
    hi=f.num(r'value / (\d+)')
    lo=f.num(r'value % (\d+)')
    radix=g.num(r'hi \* (\d+)')
    f.need('"0123456789ABCDEF"','hex[Int64(value /','hex[Int64(value %')
    g.need('"0123456789abcdef"','toAsciiLower()', 'toAsciiLower()')
    f.check('lock_percent_escape_roundtrip',And(byte>=0,byte<=255),byte/hi*radix+byte%lo,
            byte%lo*radix+byte/hi,lambda v:v==byte,'swap nibbles')
    reject=g.expr(r'if \((i \+ \d+ >= bytes.size)\)',{'i':i,'bytes.size':n})
    advance=g.num(r'i \+= (\d+)')
    g.check('lock_escape_last_triplet',And(nonneg(i,n),i<n),reject,i+2>n,
            lambda v:Not(v)==(i+advance<=n),'allow missing last digit')

def paths():
    b=Body('cjpm/config/workspace','verifyMembers')
    check,equal,parent,nested,test,build=Bools('check equal parent nested test build')
    b.need('let currentPath = getCanonicalPath(rootPath)','let realPath = getPath(rootPath, mem)',
           'let absoluteMemberPath = getCanonicalPath(realPath)','COMMON_INFO.members.add(absoluteMemberPath)',
           'if (k == v) { continue }','if (checkParentDir(COMMON_INFO.members[k], COMMON_INFO.members[v]))')
    reject=b.expr(r'if \((checkWorkspaceDir && .+?)\) \{',{'checkWorkspaceDir':check,
           'absoluteMemberPath == currentPath':equal,'checkParentDir(currentPath, absoluteMemberPath)':parent})
    b.check('canonical_member_strict_descendant',check,reject,Not(parent),
            lambda v:Not(v)==And(parent,Not(equal)),'allow workspace itself')
    b.check('canonical_sibling_rejected',And(check,Not(equal)),reject,equal,
            lambda v:Implies(Not(v),parent),'drop parent test')
    b.need('for (mem in COMMON_INFO.testMembers)','if (!COMMON_INFO.buildMembers.contains(mem))')
    admit=And(Not(reject),Not(nested),Not(And(test,Not(build))))
    b.check('workspace_test_subset',[],admit,Not(reject),lambda v:Implies(And(v,test),build),'omit subset pass')
    b.check('workspace_member_antichain',[],admit,And(Not(reject),Not(test)),
            lambda v:Implies(v,Not(nested)),'skip pair scan')
    path='cjpm/implement/map'
    b=Body(path,'discoverModuleRoots')
    b.need('let canon = getCanonicalPath(modDir)','if (visited.contains(canon)) { return }','visited.add(canon)','queue.add(canon)')
    x,y,z=Ints('canonicalX canonicalY canonicalZ')
    count=1+If(y!=x,1,0)+If(And(z!=x,z!=y),1,0)
    b.check('module_alias_queue_idempotence',x==z,count,2+If(y!=x,1,0),
            lambda v:v==If(x==y,1,2),'do not mark canonical path visited')
    b=Body(path,'normalizeUnixPath')
    b.need('while (clean.contains("//"))','clean.replace("//", "/")')
    n=Int('size')
    trim=b.expr(r'while \((clean.endsWith.+?)\) \{',{'clean.endsWith("/")':True,'clean.size':n})
    cut=b.num(r'clean.size - (\d+)')
    b.check('slash_trim_progress_preserves_root',n>=1,If(trim,n-cut,n),n-cut,
            lambda v:And(v>=1,Or(n==1,v<n)),'strip root slash')
    b=Body(path,'collectCjFilesUnder')
    link,regular,cj,tests,skip,excluded=Bools('link regular cj tests skip excluded')
    b.need('if (entry.isSymbolicLink()) { continue }','name == "target"','name == ".git"',
           'name == "build-script-cache"','name == "node_modules"','entry.isRegular() && name.endsWith(".cj")')
    guard=b.expr(r'if \((noTests && .*?)\) \{',{'noTests':skip,'name.endsWith("_test.cj")':tests})
    accept=And(Not(link),Not(excluded),regular,cj,Not(guard))
    b.check('map_test_exclusion',And(tests,skip),accept,And(regular,cj),lambda v:Not(v),'ignore noTests')
    b.check('map_regular_sources_retained',And(regular,cj,Not(link),Not(excluded)),accept,And(accept,Not(skip)),
            lambda v:v==Or(Not(skip),Not(tests)),'drop all sources under noTests')
    b.check('map_no_symlink_traversal',link,accept,And(regular,cj,Not(guard)),lambda v:Not(v),'follow symlink')
    path='cjpm/implement/show'
    b=Body(path,'definition')
    simple,bare,local,full=Bools('simple bare local full')
    guard=b.expr(r'if \((name != simpleName .*?)\) \{',{'name != simpleName':Not(bare),'name != local':Not(local),
                   'name != memberName(symbol.pkg, local)':Not(full)})
    b.need('if (symbol.name != simpleName) { return }','definitions.add(')
    show=And(simple,Not(guard))
    b.check('show_qualified_resolution',simple,show,Or(bare,local),
            lambda v:v==Or(bare,local,full),'omit package qualification')
    b.check('show_basename_collision',And(simple,Not(Or(bare,local,full))),show,simple,
            lambda v:Not(v),'skip owner check')
    b=Body(path,'calls')
    i,start,end,nexti=Ints('i start end nexti')
    prev,include,paren=Bools('prev include paren')
    b.need('if (!includeCallers) { return }','for (i in start..end)','skipBalanced(tokens, next','callers.add(')
    reject=b.expr(r'if \((tokens\[i\].*?)\) \{',{'tokens[i].text != simpleName':Not(simple),'i':i,
           'start':start,'tokens[i - 1].text == "func"':prev})
    call=b.expr(r'if \((next < end && tokens\[next\].text == "\(")\)',{'next':nexti,'end':end,'tokens[next].text == "("':paren})
    pre=And(start<=i,i<end,nexti>i)
    hit=And(include,Not(reject),call)
    b.check('show_declaration_not_caller',And(pre,i>start,prev),hit,And(include,simple,call),
            lambda v:Not(v),'ignore func predecessor')
    b.check('show_balanced_call_range',pre,hit,And(include,Not(reject),paren,nexti<=end),
            lambda v:Implies(v,nexti<end),'accept exclusive end')
    b.check('show_first_token_no_lookbehind',And(pre,i==start,include,simple,call),hit,And(hit,Not(prev)),
            lambda v:v,'read previous token outside slice')

def prove():
    versions()
    graph()
    build()
    paths()
    resolver()

def resolver():
    path='cjpm/implement/dep_engine'
    f=Body(path,'combineRecords')
    f.need('this.requires.add(all: other.requires)','for (version in this.available)',
           'for (version in other.available)','this.available.clear()','SingleVersion(l) > SingleVersion(r)')
    guards=re.findall(r'if \((!req.isMatchWith\(version\))\) \{ conflictFlag = true break \} \} if \(!conflictFlag\) \{ combinedAvailable.add\(version\)',f.body)
    left,right,r1,r2=Bools('left right requirementA requirementB')
    def eligible(candidate,guard):
        return And(candidate,Not(Or([translate(guard,{'req.isMatchWith(version)':p}) for p in (r1,r2)])))
    selected=Or(eligible(left,guards[0]),eligible(right,guards[1]))
    f.check('resolver_intersection_soundness',[],selected,Or(And(left,r1),And(right,r2)),
            lambda v:Implies(v,And(r1,r2)),'check only originating requirement')
    f.check('resolver_intersection_completeness',And(r1,r2),selected,eligible(left,guards[0]),
            lambda v:v==Or(left,right),'skip incoming candidates')
    f=Body(path,'getNextAvailable')
    locked,pinned,available,banned,b1,b2=Bools('locked pinned available banned bannedFirst bannedSecond')
    usable=f.expr(r'if \((this.available.contains.+?)\) \{',{'this.available.contains(lockedVersion)':available,
                  'this.banned.contains(lockedVersion)':banned})
    f.need('return lockedVersion','if (locked.source.isSome()) { return "" }',
           'for (version in this.available)','if (!this.banned.contains(version)) { return version }')
    fallback=If(Not(b1),2,If(Not(b2),1,0))
    choice=If(locked,If(usable,3,If(pinned,0,fallback)),fallback)
    f.check('resolver_pin_fail_closed',And(locked,pinned,Not(usable)),choice,fallback,
            lambda v:v==0,'treat explicit pin like v0')
    f.check('resolver_locked_preference',And(locked,available,Not(banned)),choice,fallback,
            lambda v:v==3,'select newest before lock')
    f.check('resolver_legacy_best_unbanned',And(locked,Not(pinned),Not(usable)),choice,If(b2,0,1),
            lambda v:And((v==2)==Not(b1),(v==1)==And(b1,Not(b2)),(v==0)==And(b1,b2)),'skip highest version')
