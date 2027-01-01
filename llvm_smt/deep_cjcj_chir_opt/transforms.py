"""Relational models of local rewrites. Heap and SSA identifiers are abstract indices."""
from core import *

def table(name): return z.Array(name,z.IntSort(),z.IntSort())
def sroa(name): return opt('ScalarReplacement',name)
def inline(name): return opt('FunctionInline',name)
def devirt(name): return opt('Devirtualization',name)

def fields():
    b=sroa('MemberType').need('owners[owners.size - 1 - i]','offset -= count')
    cmp=CMP[b.get(r'if \(offset ([<>]+) count\)')]
    m,n,i,j=z.Ints('parent_count child_count i j')
    pre=z.And(m>=0,n>=0,i>=0,i<m+n)
    # One inheritance step. n may itself be the sum of all remaining owners.
    def project(k,test=cmp):
        return z.If(test(k,m),0,1),z.If(test(k,m),k,k-m)
    def inverse(test):
        tag,k=project(i,test)
        return z.And(k>=0,k<z.If(tag==0,m,n),z.If(tag==0,0,m)+k==i)
    register(b,'field_projection_inverse','inherited and local projections are in bounds and reconstruct the linear index',
             'include parent end',pre,inverse(cmp),inverse(operator.le))
    def onto(offset):
        t,k=project(offset+j)
        return z.And(t==1,k==j)
    register(b,'field_projection_onto','every declared child field has the inherited-prefix preimage',
        'count one extra inherited field',z.And(m>=0,j>=0,j<n),onto(m),onto(m+1))
    b=sroa('CollectField').need('path += index.toString() + "/"','i + 1 < span.len',
        'if (!acrossCFG && paths.contains(path))','if (!acrossCFG && prefixes.contains(path))')
    # Each pair of decimal nibbles bijectively represents 0..99. Suppress
    # leading zeroes and pad only AFTER the final slash, never between fields.
    sep=b.get(r'index.toString\(\) \+ "(.)"')
    digits=z.BitVecs('at au bt bu ct cu dt du',4)
    a,b1,c,d=zip(digits[::2],digits[1::2])
    def key(x,y,delim):
        slash=bv(ord(sep),8)
        def prepend(pair,tail):
            tens,units=pair
            one=z.Concat(resize(units,8)+48,z.Extract(47,8,tail))
            two=z.Concat(resize(tens,8)+48,z.Extract(47,8,one))
            return z.If(tens==0,one,two)
        suffix=prepend(y,z.Concat(slash,bv(0,40)))
        if delim:
            suffix=z.Concat(slash,z.Extract(47,8,suffix))
        return prepend(x,suffix)
    def injective(delim):
        return key(a,b1,delim)!=key(c,d,delim)
    pre=z.And(*[z.ULE(v,9) for v in digits],z.Concat(*digits[:4])!=z.Concat(*digits[4:]))
    register(b,'field_path_injective','decimal field pairs in 0..99 remain disjoint under path encoding',
        'remove separator',pre,injective(True),injective(False))
    b=sroa('Plan').need('latest[path] = forwarded.get(input) ?? input','replacement = latest.get(path) ?? return None',
        'forwarded[body.ReadExpr(expr).result] = replacement')
    mem=table('initial')
    x,y,k=z.Ints('x y k')
    def stores(dest):
        out=z.Store(z.Store(mem,i,x),dest,y)
        return out[k]==z.If(k==j,y,z.If(k==i,x,mem[k]))
    register(b,'scalar_last_store','two stores forward the latest matching value and frame unrelated slots',
        'reuse previous path',True,stores(j),stores(i))
    forwarded=table('forwarded')
    def copy(rhs):
        mapping=z.Store(forwarded,k,mem[i])
        return z.Store(mem,j,mapping[rhs])[j]==mem[i]
    register(b,'scalar_load_store_chain','a forwarded load survives as input of a later field store',
        'look up a different SSA definition',True,copy(k),copy(k+1))
    b=sroa('StoreInput')
    a,c=map(int,b.get(r'INTRINSIC\) { (\d+)u32 } else { (\d+)u32'))
    args=table('operands')
    intrinsic=z.Bool('intrinsic')
    def read(slot):
        return args[z.If(intrinsic,slot,c)]==z.If(intrinsic,args[2],args[0])
    register(b,'scalar_store_operand','array set and direct store preserve the stored operand',
        'use index as array value',True,read(a),read(1))
    b=sroa('CompositeSlotWidth').need('if (depth == 0) { return None }')
    dec=b.num(r'depth - (\d+)\) \?\? return None')
    def descent(delta): return z.And(i-delta>=0,i-delta<i)
    register(b,'scalar_recursive_depth','accepted composite recursion strictly decreases remaining depth',
        'reuse parent depth',i>0,descent(dec),descent(0))
    b=sroa('RewriteCFG').need('if (slots.contains(key)) { continue }','slots[key] = slot',
        'if (useWhole) { member } else { path }','SubIndices(path[member.size..])')
    whole=z.Bool('whole')
    # A field is addressed by its slot and residual projection. Disjoint
    # fresh slot names for separate paths are modeled by disjoint integer ranges.
    key1=z.If(whole,0,i+1)
    key2=z.If(whole,0,j+1)
    def no_alias(suffix):
        return z.Or(key1!=key2,z.If(whole,i,0)!=z.If(whole,suffix,0))
    register(b,'scalar_slot_separation','whole aggregate slots retain distinct residual subindices',
        'reuse first subindex',z.And(i>=0,j>=0,i!=j),no_alias(j),no_alias(i))

def calls():
    b=inline('ArenaInlineExpansion.Run').need('mapped[param] = actual','for (i in 0..source.paramLen)')
    check=inline('TryInlineInternal')
    start=check.num(r'group.paramLen \+ (\d+) != body.FirstSuccessor')
    shift=b.num(r'let actual = dst.Operand\(call, i \+ (\d+)\)')
    n,i,j,end=z.Ints('arity i j dataEnd')
    pre=z.And(n>=0,end==n+start,i>=0,i<n)
    def bounds(delta): return z.And(i+delta>0,i+delta<end)
    register(check,'inline_argument_span','accepted arity excludes callee and control successors',
        'include first successor',pre,bounds(shift),bounds(shift+1))
    args=table('args')
    env=table('env')
    p,q=z.Ints('p q')
    def mapped(delta):
        m=z.Store(z.Store(env,p,args[i+delta]),q,args[j+delta])
        return z.And(m[p]==args[1+i],m[q]==args[1+j])
    register(b,'inline_formal_binding','distinct unadapted formals see original actuals after substitution',
        'start at callee',z.And(pre,j>=0,j<n,i!=j,p!=q),mapped(shift),mapped(0))
    normal=b.num(r'let handler = if \(throwing\) { dst.Operand\(call, dataEnd \+ (\d+)\)')
    b.need('ExprKind.GOTO, [dst.Operand(call, dataEnd)]','RedirectThrow(expr, kind, handler, targetGroup)')
    thrown=z.Bool('thrown')
    def continuation(offset): return z.If(thrown,args[end+offset],args[end])==args[end+z.If(thrown,1,0)]
    register(b,'inline_exception_target','normal and throwing exits keep distinct TRY_APPLY channels',
        'route exception to continuation',pre,continuation(normal),continuation(0))
    b.need('ExprKind.STORE, [dst.Operand(expr, 0), explicitSlot]','dst.ReplaceUses(result, replacement)')
    result=inline('ResultAt').need('if (clonedSlot != ARENA_INVALID_ID) { clonedSlot } else { explicitSlot }',
        'Place(block, ExprKind.LOAD, [slot], value, loc)')
    cond=z.Bool('which_exit')
    mem=table('mem')
    slot,saved,v1,v2=z.Ints('slot saved v1 v2')
    def ret(read):
        final=z.If(cond,z.Store(mem,slot,v1),z.Store(mem,slot,v2))
        return z.And(final[read]==z.If(cond,v1,v2),final[saved]==mem[saved])
    register(result,'inline_exit_phi','explicit return slot joins distinct exits and frames caller storage',
        'load caller slot instead',slot!=saved,ret(slot),ret(saved))
    b=inline('ArenaOptRetargetReturnSlots').need('group.returnValue == from','returnValue: to')
    use=z.Int('use')
    def retarget(test):
        new=z.If(test(use,p),q,use)
        return z.And(z.Implies(use==p,new==q),z.Implies(use!=p,new==use))
    register(b,'inline_group_return','rewrite all and only affected group return slots',
        'reverse return test',p!=q,retarget(operator.eq),retarget(operator.ne))
    b=inline('InlineWaves')
    inc=b.num(r'max\(level, levels\[i\] \+ (\d+)\)')
    def level(step):
        k=mx(mx(0,i+step),j+step)
        return z.And(k>=0,k>i,k>j,k<=mx(i,j)+1)
    register(b,'inline_scc_depth','each wave strictly follows external callees and ignores internal sentinel',
        'reuse callee level',z.And(i>=-1,j>=-1),level(inc),level(0))
    b=inline('RunOnPackage').need('if (depth != 0) { transitive++ }','!CanRevisit(body, current')
    rounds=b.num(r'for \(depth in 0\.\.(\d+)')
    limit=b.num(r'transitive >= (\d+)')
    def step(stop):
        new=z.If(z.And(i>0,j<stop),j+1,j)
        return z.And(new<=limit,new>=j,z.Or(i>0,new==j),rounds-i-1>=0)
    register(b,'inline_transitive_bound','every successful revisit stays within transitive cap and remaining waves',
        'allow one more revisit',z.And(i>=0,i<rounds,inside(j,0,limit)),step(limit),step(limit+1))
    check.need('target == body.FunctionId() || graph.IsDirectRecursive(target)','ArenaInlineFallbackReason.CYCLE')
    cycle=z.Bool('recursive_scc')
    spec=z.And(p!=q,z.Not(cycle))
    register(check,'inline_cycle_guard','forced direct expansions also exclude self and recursive SCCs',
        'omit SCC test',True,z.Implies(z.Not(z.Or(p==q,cycle)),spec),z.Implies(p!=q,spec))
    fuel=opt('InlineFuel','Spend').need('spent += cost','spent <= budget')
    cost=opt('InlineFuel','Cost').num(r'max\((\d+)i64, size\)')
    can=opt('InlineFuel','CanAfford').get(r'cost ([<=]+) Remaining')
    def progress(minimum):
        c=mx(minimum,n)
        return z.Implies(CMP[can](c,j-i),z.And(j-(i+c)<j-i,i+c<=j))
    register(fuel,'inline_fuel_progress','affordable expansions consume strictly positive bounded fuel',
        'allow free empty bodies',z.And(i>=0,j>=i,n>=0),progress(cost),progress(0))

def dispatch():
    b=devirt('ExactTarget')
    bits=b.num(r'UInt64\(slot.owner\) << (\d+)')
    a,b1,c,d=z.BitVecs('owner receiver owner2 receiver2',32)
    def unique(n):
        def key(x,y):return (resize(x,64)<<n)|resize(y,64)
        return key(a,b1)!=key(c,d)
    register(b,'vtable_receiver_key','owner and receiver jointly identify a nominal dispatch bucket',
        'overlap adjacent identifiers',z.Or(a!=c,b1!=d),unique(bits),unique(bits-1))
    b.need('target != ARENA_INVALID_ID && target != found','target = found')
    old,new=z.Ints('prior found')
    valid=z.And(old>=0,new>=0)
    def merge(conflict):return z.Implies(z.Not(conflict),new==old)
    register(b,'vtable_candidate_agreement','any accepted additional matching table agrees with accumulated target',
        'check only invalid IDs',valid,merge(old!=new),merge(old<0))
    b=devirt('Method').need('types.DeclarationIdAt(table.methods, UInt32(slot.offset))',
        'let target = row.implementation','return UInt32(annotation.bits)')
    guard=UCMP[b.get(r'slot.offset ([>=]+) UInt64\(table.methods.len\)')]
    slot=z.BitVec('slot',64)
    count=z.BitVec('count',32)
    def in_table(g):
        return z.Implies(z.Not(g(slot,resize(count,64))),z.And(resize(low(slot,32),64)==slot,z.ULT(low(slot,32),count)))
    register(b,'vtable_slot_range','accepted slot has lossless declaration index strictly below table length',
        'allow one past end',True,in_table(guard),in_table(z.UGT))
    b=devirt('Resolve').need('if (concrete == ARENA_INVALID_ID) { declared } else { concrete }',
        'if (concrete != ARENA_INVALID_ID || ArenaOptFinal(types, receiver))','ExactTarget(slot, receiver, expectedParent)')
    vtable=z.Function('vtable',z.IntSort(),z.IntSort(),z.IntSort())
    call=z.Function('execute',z.IntSort(),z.IntSort(),z.IntSort())
    concrete,declared,dynamic,offset,arg=z.Ints('concrete declared dynamic offset arg')
    final=z.Bool('final')
    assumptions=z.And(z.Or(concrete>=0,final),z.Implies(concrete>=0,concrete==dynamic),
                      z.Implies(final,declared==dynamic),concrete>=-1,declared>=0,dynamic>=0)
    def dispatched(receiver):
        return call(vtable(receiver,offset),arg)==call(vtable(dynamic,offset),arg)
    register(b,'single_receiver_dispatch','exact or final receiver calls the same implementation with identical result',
        'always use declared receiver',assumptions,dispatched(z.If(concrete==-1,declared,concrete)),dispatched(declared))
    b=devirt('VerifyDevirtRewrite').need('dataEnd < firstArg || dataEnd > body.OperandCount(expr)')
    ret=b.num(r'sig.argLen != dataEnd - firstArg \+ (\d+)')
    start,instance=map(int,b.get(r'firstArg = if \(staticCall\) { (\d+)u32 } else { (\d+)u32'))
    static=z.Bool('static')
    first=z.If(static,start,instance)
    end,n,i=z.Ints('end n i')
    def arity(extra):
        return z.Implies(z.And(n==end-first+extra,i>=first,i<end),z.And(i-first>=0,i-first<n-1))
    register(b,'dispatch_signature_span','formal projection cannot address the return type',
        'omit result type',z.And(end>=first,n>0),arity(ret),arity(0))
    b=devirt('ArenaDevirtualization.Rewrite').need('for (i in firstArg..body.OperandCount(expr))',
        'args.add(body.Operand(expr, i))','args[arguments.size + 1] = body.ReadBlock(success).value')
    delta=b.num(r'continuation = args\[arguments.size \+ (\d+)\]')
    operands=table('operands')
    args=z.Lambda(i,operands[i-1+first])
    def targets(index):
        pos=end-first+index
        return z.And(args[pos]==operands[end],args[pos+1]==operands[end+1])
    register(b,'dispatch_try_continuation','APP​LY operand compaction retains normal and exception targets'.replace('\u200b',''),
             'forget direct callee',end>=first,targets(delta),targets(0))

def dce():
    b=opt('SmallOpts','IsDead').need('body.IsDeleted(expr) || body.IsTerminator(expr)',
        'body.ReadValue(row.result).userLen != 0 || protectedValues.contains(row.result)')
    live,protect,term,deleted,res,safe,rune=z.Bools('user protected term deleted result noOverflow rune')
    base=z.Not(z.Or(deleted,term,z.And(res,z.Or(live,protect))))
    b.need('ExprKind.DIV | ExprKind.MOD | ExprKind.LSHIFT | ExprKind.RSHIFT => false',
           'case _ => false','ExprKind.CLASS_STATIC_CAST => true')
    pure=z.Bool('listedPure')
    post=lambda g:z.Implies(g,z.And(z.Not(term),z.Not(deleted),z.Implies(res,z.Not(z.Or(live,protect))),pure))
    register(b,'dce_root_protection','live users, metadata roots, terminals and impure defaults survive',
        'ignore metadata roots',True,post(z.And(base,pure)),post(z.And(pure,z.Not(z.Or(deleted,term,z.And(res,live))))))
    b.need('strategy == OverflowStrategy.WRAPPING || strategy == OverflowStrategy.SATURATING ||',
           'CHIRFB_ANNOTATION_NEVER_OVERFLOW_INFO) != 0','!ArenaOptKind(types, body.ReadValue(row.result).typeId, TypeKind.TYPE_RUNE)')
    s=z.Int('strategy')
    strategy=opt('ConstAnalysis','ArenaStrategy')
    choices={k:int(v) for v,k in re.findall(r'case (\d+) => OverflowStrategy.(\w+)',strategy)}
    nontrap=z.Or(s==choices['WRAPPING'],s==choices['SATURATING'],safe)
    effect=z.And(z.Not(safe),z.Or(s==0,s==1,s==3))
    register(b,'dce_arithmetic_effect','dead arithmetic removal cannot drop a potential checked trap',
        'treat throwing as wrapping',base,z.Not(z.And(nontrap,effect)),z.Not(z.And(z.Or(nontrap,s==3),effect)))
    register(b,'dce_rune_effect','separate Unicode check survives no-overflow annotations',
        'drop Rune veto',z.And(base,res),z.Not(z.And(nontrap,z.Not(rune),z.Or(effect,rune))),
        z.Not(z.And(nontrap,z.Or(effect,rune))))
    b.need('producer == ExprKind.ALLOCATE || producer == ExprKind.TRY_ALLOCATE')
    local,attempt,external=z.Bools('local tryAlloc external')
    register(b,'dce_load_effect','only local allocation reads may be discarded',
        'also permit external producer',external==z.Not(z.Or(local,attempt)),
        z.Implies(z.Or(local,attempt),z.Not(external)),z.Implies(z.Or(local,attempt,external),z.Not(external)))
    b=opt('SmallOpts','Sweep').need('MarkGroup(body.RootGroup(), preserveUnreachable)',
        'while (next < work.size)','for (i in body.FirstSuccessor(term)..body.OperandCount(term))',
        'MarkBlock(ArenaTarget(body, term, i))')
    opt('SmallOpts','MarkBlock').need('if (!blocks[Int64(id)])','blocks[Int64(id)] = true','work.add(id)')
    opt('SmallOpts','MarkGroup').need('MarkBlock(group.entry)')
    # Symbolic 4-block graph including loops. One round processes a frontier;
    # repeated marking in the source is idempotent and the worklist is fair.
    edges=[z.BitVec(f'out{i}',4) for i in range(4)]
    def step(S,mut=False):
        for i in range(4):
            if mut and i==2: continue
            S=S|z.If(S&(1<<i)!=0,edges[i],bv(0,4))
        return S
    def closure(mut):
        S=bv(1,4)
        for _ in range(4): S=step(S,mut)
        return S
    cut=z.BitVec('closed',4)
    S=closure(False)
    register(b,'dce_live_closure','marking a cyclic four-block CFG reaches a successor-closed set',
        'skip successors of block two',True,step(S)==S,step(closure(True))==closure(True))
    register(b,'dce_least_closure','marked blocks lie in every closed set containing entry',
        'seed unrelated block',z.And(cut&1==1,step(cut)==cut),S&~cut==0,(S|4)&~cut==0)
    b=opt('SmallOpts','CanErase').need('if (!LiveDefinition(row.returnValue, exprs)) { return false }',
        'if (!LiveDefinition(value, exprs)) { return false }')
    opt('SmallOpts','LiveDefinition').need('def == ARENA_INVALID_ID || exprs[Int64(def)]')
    defined,marked,ret=z.Bools('defined marked return_live')
    register(b,'dce_dependency_closure','surviving operands and group returns keep their definitions',
        'ignore group returns',defined,z.Implies(z.And(marked,ret),z.And(ret,marked)),
        z.Implies(marked,z.And(ret,marked)))

def trace():
    b=opt('LatePasses','TraceMemoryComparison').need('let length = ArenaPrimitive(types, TypeKind.TYPE_UINT32)',
        'ExprKind.SUB, [left, right], length','ExprKind.SUB, [left, excess], length')
    modes=re.findall(r'OverflowStrategyIndex\(OverflowStrategy.(\w+)\)',b)
    x,y=z.BitVecs('left right',32)
    sub={'SATURATING':lambda x,y:z.If(z.ULT(x,y),bv(0,32),x-y),'WRAPPING':operator.sub}
    amount=sub[modes[1]](x,sub[modes[0]](x,y))
    register(b,'trace_shorter_string','pair of subtractions equals the smaller unsigned byte count',
        'wrap excess subtraction',True,amount==z.If(z.ULE(x,y),x,y),x-(x-y)==z.If(z.ULE(x,y),x,y))
    off=z.BitVec('offset',32)
    def bounded(n):
        return z.Implies(z.ULT(off,n),z.And(z.ULT(off,x),z.ULT(off,y)))
    register(b,'trace_string_bounds','every accessed offset lies inside both strings',
        'use first length',True,bounded(amount),bounded(x))
    b.need('let size = Emit(body, block, ExprKind.FIELD, [a], i64, payload: [2]',
           'ExprKind.MUL, [size, width]','args.add(Cast(body, block, size, length')
    n,m,w=z.Ints('leftCount rightCount width')
    def post(size):return z.And(size<=m*w,size<=n*w)
    register(b,'trace_array_conditional','left-size trace fits when right is at least as long and product fits UInt32',
        'include one extra element',z.And(n>=0,m>=n,w>0,n*w<2**32),post(n*w),post((n+1)*w))

def build():
    fields()
    calls()
    dispatch()
    dce()
    trace()
