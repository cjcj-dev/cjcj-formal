from core import *
I=file('ast/StringInterner')
S=file('ast/SymbolArena')
Q=file('ast/ScopeArena')
T=file('ast/TyArena')
A=file('ast/AttributePack')
P=file('utils/PartiallyPersistent')
U=file('codegen/CHIRSplitter')
W=file('utils/TaskQueue')
C=file('utils/ConcurrencyBudget')

def build():
    interner()
    arenas()
    bits()
    sets()
    union_find()
    worklists()
    queries()

def interner():
    local,h,other=BitVecs('local hash other',64)
    q,n,i,j,l,used,cap=Ints('published n i j len used cap')
    cache=I('StringShard.Intern')
    idrow=I('StringInterner.InternHashed')
    mask=idrow.const('LOCAL_MASK')
    block=idrow.const('BLOCK_SIZE')
    invalid=Bool('invalidHash')
    ok=And(UGT(local,0),ULE(local,mask),l>=0)
    shard=If(Or(invalid,l==0),bv(0),h&63)
    def encode(t):
        sh=If(t.op('invalidHash (..) len',invalid,l==0),bv(0),h&t.n(r'hash & (\d+)'))
        return low((sh<<t.n(r'shard << (\d+)'))|local,32)
    prove(idrow,'strid_split','shard and local number occupy disjoint fields','<< 26','<< 25',encode,
          Concat(low(shard,6),low(local,26)),ok)
    prove(idrow,'strid_reserved','empty strings and invalid identifiers select shard zero','||','&&',encode,low(local,32),
          And(ok,Or(invalid,l==0)))
    raw=encode(idrow)
    prove(I('StringInterner.Block'),'strid_block','lookup recovers original shard and local ID','>> 26','>> 27',
          lambda t:(zext(LShR(raw,t.n(r'>> (\d+)'))),zext(raw&t.const('LOCAL_MASK'))),(shard,local),ok)
    prove(I('StringShard.Block'),'published_bounds','only published positive IDs are addressable','> published','>= published',
          lambda t:Not(Or(i==0,t.op('local ([>=]+) published',i,q))),And(i>0,i<=q),And(i>=0,q>=0,q<=mask))
    prove(cache,'interner_cache_slot','cache slot uses six hash bits independent of shard','>> 6','>> 5',
          lambda t:LShR(h,t.n(r'hash >> (\d+)'))&t.n(r'\) & (\d+)'),zext(Extract(11,6,h)))
    prove(cache,'interner_capacity','next local and length are representable before publishing','> LOCAL_MASK','>= LOCAL_MASK',
          lambda t:Not(Or(t.op('local ([>=]+) LOCAL',q+t.n(r'published.load\(\) \+ (\d+)'),mask),l>2**32-1)),
          And(q<mask,l<2**32),And(l>=0,q>=0,q<=mask))
    prove(cache,'chunk_capacity','allocate before append iff free space is insufficient','used <','used <=',
          lambda t:t.op('used ([<=]+) len',cap-used,l),used+l>cap,And(cap>=used,used>=0,l>=0))
    prove(cache,'chunk_fit','append fits the chosen chunk after possible rotation','max(4096','min(4096',
          lambda t:If(cap-used<l,(vmax if t.has('max(4096') else vmin)(4096,l),cap-used),lambda x:x>=l,
          And(used>=0,used<=cap,l>=0,l<2**32))
    prove(I('StringInterner.InternBytes'),'intern_slice','byte window validation avoids adding unchecked offsets','len > bytes','len >= bytes',
          lambda t:Not(Or(i<0,l<0,i>n,t.op('len ([>=]+) bytes',l,n-i))),And(i>=0,i<=i+l,i+l<=n),n>=0)
    prove(I('StringShard.Matches'),'interner_collision','equal hash and length still require equal byte at every examined index',
          'stored[i] !=','stored[i] ==',lambda t:Not(Or(h!=other,l!=n,t.op(r'stored\[i\] (..) bytes',i,j))),
          And(h==other,n==l,i==j),And(l>0,n>0,i>=0,i<256,j>=0,j<256))
    prove(I('StringInterner.Materialize'),'strid_row','materialization uses the local row irrespective of shard',
          '% BLOCK_SIZE','% 64',lambda t:URem(raw,bv(block if '% BLOCK_SIZE' in t else t.n(r'% (\d+)'),32)),
          low(URem(local,bv(block)),32),ok)
    prove(I('StringDirectory.init',40),'directory_growth','old block identities retained and first fresh block available','i <','i <=',
          lambda t:(t.op('i ([<=]+) old',i,n),i<n*t.n(r'old.size \* (\d+)')),(i<n,BoolVal(True)),And(i>=0,i<=n,n>0))

def arenas():
    a,b,n,i,j,k,r,l,h=Ints('args modes slots i j builtin raw len depth')
    limit=2**32-1
    append=T('TyArena.Append')
    def admit(t):
        return Not(Or(t.op('raw ([>=]+) maxCount',r,limit),l<0,t.op('argLen ([>=]+) maxCount',l,limit-a),
                      j<0,t.op('modeLen ([>=]+) maxCount',j,limit-b)))
    for field,old,new in [('slot','raw >=','raw >'),('args','argLen >','argLen >='),('modes','modeLen >','modeLen >=')]:
        prove(append,'ty_capacity_'+field,'valid ID and both concatenated pools fit UInt32',old,new,admit,
              And(r<limit,l>=0,a+l<=limit,j>=0,b+j<=limit),And(r>=0,a>=0,b>=0,a<=limit,b<=limit))
    prove(T('TyArena.Get'),'ty_get','builtin and dynamic IDs partition the live interval','>= slotCount','> slotCount',
          lambda t:Or(r<k,Not(t.op(r'index ([>=]+) slotCount',r-k,n))),r<k+n,And(r>=0,k>0,n>=0))
    prove(T('TyArena.PoolIndex'),'pool_offset','slice maps into a half-open prefix without escaping either end','>= Int64','> Int64',
          lambda t:If(Or(i<0,t.op('index ([>=]+) Int64',i,n)),-1,t.op(r'start\) (.) index',a,i)),
          If(And(i+a>=a,i+a<a+n),a+i,-1),And(n>=0,a>=0,n+a<=limit))
    prove(T('TyArena.Grow'),'pool_growth','capacity contains requested append and never exceeds ID space',
          'max(required','min(required',lambda t:If(r<=n,n,vmin(limit,(vmax if t.has('max(required') else vmin)(r,vmax(16,n+n/2)))),
          lambda z:And(z>=r,z>=n,z<=limit),And(n>=0,n<=limit,r>=0,r<=limit))
    prove(Q('ScopeArena.EnsureBlock'),'scope_address','directory and row coordinates are a bijective decomposition',
          'index %','index /',lambda t:(i/t.const('SCOPE_BLOCK_SIZE'),(i%128 if 'index %' in t else i/128)),
          lambda z:And(z[0]*128+z[1]==i,z[1]>=0,z[1]<128),And(i>=0,i<=limit))
    prove(Q('ScopeArena.PopChild'),'scope_lifo','only nonreserved top child can be popped','raw <=','raw <',
          lambda t:Not(Or(t.op('raw ([<=]+) ScopeId',i,2),n==0,j!=i)),And(i>=3,n>0,j==i),And(i>=0,n>=0))
    prove(Q('ScopeArena.LookupOrIntern'),'scope_prefix','missing segments replay in reverse index order with parent first',
          '1 - i','1 + i',lambda t:t.op('1 (.) i',n-1,i),lambda z:And(z>=0,z<n,z+i+1==n),And(i>=0,i<n))
    prove(Q('ScopeArena.AppendChild'),'scope_depth','fresh entry is exactly one deeper than its parent','depth +','depth -',
          lambda t:t.op('depth (.) 1',h,1),lambda z:And(z>h,z-h==1,z<=limit),And(h>=0,h<limit))
    prove(S('SymbolId.Allocate'),'symbol_exhaustion','CAS success never issues the reserved zero or overflows',
          'old !=','old ==',lambda t:If(t.op('old (..) UInt32',i,limit),i+t.n(r'SymbolId\(old \+ (\d+)'),0),
          lambda z:And((z==0)==(i==limit),z<=limit,Implies(z!=0,z>i)),And(i>=0,i<=limit))
    prove(S('SymbolArena.Append'),'edge_limit','one-based edge handles never alias zero before exhaustion','size ==','size !=',
          lambda t:Not(t.op('size (..) Int64',n,limit)),And(1<=n+1,n+1<=limit),And(n>=0,n<=limit))
    prove(S('SymbolArena.Read'),'edge_read','link and descending destination cursor are both in bounds',
          'index--','index++',lambda t:(i-t.n(r'link\) - (\d+)'),j+t.step('index')),
          lambda z:And(z[0]>=0,z[0]<n,z[1]>=0,z[1]<j),And(i>0,i<=n,j>0,j<=n))
    for field in ('child','posting'):
        name='AddChild' if field=='child' else 'AddPosting'
        prove(S('SymbolArena.'+name),'link_'+field,'append preserves the previous head and extends logical chain length',
              field+'Count++',field+'Count--',lambda t:(i if t.has(', slot.'+field+'Head)') else -1,j+t.step(field+'Count')),
              (i,j+1),And(i>=0,i<=n,j>=0,j<=n,n<limit))
    exists,deleted=Bools('exists deleted')
    prove(S('SymbolSnapshot.Contains'),'snapshot_visible','tombstones mask base membership','&&','||',
          lambda t:t.op(r'id\) (..) !deleted',exists,Not(deleted)),Not(Or(Not(exists),deleted)))
    prove(S('SymbolSnapshot.Delete'),'snapshot_delete','deleting twice succeeds at most once for a visible base row',
          '&&','||',lambda t:count(t.op(r'id\) (..) deleted',exists,Not(deleted)),t.op(r'id\) (..) deleted',exists,False)),
          If(And(exists,Not(deleted)),1,0))

def bits():
    i,j,w,x=BitVecs('slot j word high',64)
    enabled=Bool('enabled')
    nonnegative=And(i>=0,j>=0)
    pub=S('SymbolSortKeyPublication.Publish')
    def publish(t):
        return w | (bv(1)<<(i&t.n(r'slot & (\d+)')))
    def contains(t,word,idx):
        return word&(bv(1)<<(idx&t.n(r'slot & (\d+)')))!=0
    get=S('SymbolSortKeyPublication.Contains')
    prove(pub,'publish_bit','publication is immediately visible to an in-bounds reader','& 63','& 62',
          lambda t:contains(get,publish(t),i),BoolVal(True),i>=0)
    prove(get,'publish_isolation','publication leaves every other slot of its word unchanged','& 63','& 31',
          lambda t:contains(t,publish(pub),j),contains(get,w,j),And(nonnegative,LShR(i,6)==LShR(j,6),i!=j))
    setrow=A('ASTAttributeBits.SetAttr')
    test=A('ASTAttributeBits.TestAttr')
    max_attr=max(map(int,re.findall(r'=> (\d+)',A('AttributeIndex'))))
    def write(t):
        mask=bv(1)<<URem(i,bv(t.n(r'index % (\d+)')))
        use=t.op('index ([<=]+) 64',i,64)
        def bit(word): return If(enabled,word|mask,word&~mask)
        return If(use,bit(w),w),If(use,x,bit(x))
    def read(t,words,idx):
        word=If(t.op('index ([<=]+) 64',idx,64),*words)
        return word&(bv(1)<<URem(idx,bv(t.n(r'index % (\d+)'))))!=0
    prove(setrow,'attribute_update','write then read agrees at every declared attribute','index <','index <=',
          lambda t:read(test,write(t),i),enabled,ULE(i,max_attr))
    prove(test,'attribute_other','independent attributes do not interfere across either word','% 64','% 32',
          lambda t:read(t,write(setrow),j),read(test,(w,x),j),And(i!=j,ULE(i,max_attr),ULE(j,max_attr)))
    a,b=Ints('wordIndex bitIndex')
    prove(A('ASTAttributeBits.GetAllIdxOfAttr'),'attribute_enumeration','enumerated index recovers source word and bit',
          '* 64','* 63',lambda t:a*t.n(r'wordIndex \* (\d+)')+b,lambda z:And(z/64==a,z%64==b),And(a>=0,a<2,b>=0,b<64))
    row=file('ast/PackageSemaTable')
    mask=bv(1,32)<<low(i,32)
    def update(t):
        old=low(w,32)|(mask<<t.n(r'mask << (\d+)'))
        return If(enabled,old|mask,old&~mask)
    def find(t,bits):
        return (bits&(mask<<t.n(r'mask << (\d+)'))!=0,bits&mask!=0)
    for key in ['SetFlag','FindFlag']:
        prove(row('PackageSemaTable.'+key),'sema_'+key,'written bit distinguishes an explicit false from absence','<< 16','<< 15',
              lambda t:find(t if key=='FindFlag' else row('PackageSemaTable.FindFlag'),
                            update(t if key=='SetFlag' else row('PackageSemaTable.SetFlag'))),
              (BoolVal(True),enabled),ULT(i,12))

def sets():
    a,b,key=BitVecs('a b key',32)
    ptr=BitVec('ptr',32)
    def encode(t,idx):
        return (zext(ptr)<<t.n(r'<< (\d+)'))|zext(bv(t.n(r'(0x\w+?)u32'),32)-idx)
    def decode(t,x):
        return bv(t.n(r'(0x\w+?)u32'),32)-low(x&t.n(r'& (0x\w+?)u64'),32)
    prove(S('SymbolIdSet.Key'),'posting_order','equal pointer keys order more recent registrations first',
          '<< 32','<< 31',lambda t:ULT(encode(t,a),encode(t,b)),UGT(a,b))
    prove(S('SymbolIdSet.IdAt'),'posting_inverse','extract full identity from sorted posting key','0xFFFFFFFFu64','0x7FFFFFFFu64',
          lambda t:decode(t,encode(S('SymbolIdSet.Key'),a)),a)
    x,y,op=Bools('left right insert')
    for name,flag,spec in [('Union','keepLeft: true',Or(x,y)),('Intersection','keepShared: true',And(x,y)),('Difference','keepLeft: true',And(x,Not(y)))]:
        def merge(t):
            l,m,r=[t.flag('keep'+f+': ') for f in ('Left','Shared','Right')]
            return Or(And(x,Not(y),l),And(x,y,m),And(Not(x),y,r))
        prove(S('SymbolIdSet.'+name),'merge_'+name,'merge-path membership for left, shared, right and absent keys',
              flag,flag.replace('true','false'),merge,spec)
    i,j,n,k=Ints('low high size index')
    prove(S('SymbolIdSet.LowerBound'),'lower_progress','nonempty binary-search interval strictly shrinks without losing partition',
          'mid + 1','mid + 0',lambda t:If(ULT(a,key),j-(i+(j-i)/2+t.n(r'mid \+ (\d+)')),(j-i)/2),
          lambda v:And(v>=0,v<j-i),And(i>=0,j>i))
    prove(S('SymbolIdSet.Remove'),'remove_hit','remove only in-range exact lower bound matches','&&','||',
          lambda t:t.op('size (..) items',k<n,a==key),Not(Or(k==n,a!=key)),And(k>=0,k<=n))
    prove(S('SymbolIdSet.Select'),'select_membership','selection mode partitions matches from nonmatches','== shared','!= shared',
          lambda t:t.op('found (..) shared',And(k<n,a==key),x),If(x,And(k<n,a==key),Or(k==n,a!=key)),And(k>=0,k<=n))
    # Single-key projection of the persistent set. A successful write records
    # its polarity. Reset replays the inverse operations in reverse order.
    def reset(t,p):
        actions=re.findall(r'data\.(add|remove)\(entry.data\)',t)
        return If(p,actions[0]=='add',actions[1]=='add')
    for add in (True,False):
        name='checkIn' if add else 'checkOut'
        prove(P('PSet.'+name),'log_'+name,'log a change iff the key membership actually changes',
              '!contains(value)' if add else 'contains(value)','contains(value)' if add else '!contains(value)',
              lambda t:Not(x) if 'if (!contains(value))' in t else x,
              x!=add)
    prove(P('PSet.resetOne'),'reset_inverse','reversing one logged change restores prior membership',
          'data.remove','data.add',lambda t:reset(t,op),x,x!=op)
    prove(P('PSet.applyOne'),'apply_forward','replayed change restores the recorded membership',
          'data.add','data.remove',lambda t:reset(t,op),op)
    prove(P('PSet.reset'),'undo_order','two opposite changes are undone last-in first-out',
          'idx--','idx++',lambda t:(IntVal(1+t.step('idx')),reset(P('PSet.resetOne'),op)),
          (IntVal(0),x),x!=op)
    prove(P('PSet.merge',120),'merge_consume','distinct source is emptied and destination contains the union',
          'src.clear()','',lambda t:(Or(x,And(y,t.has('insert(value)'))),And(y,not t.has('src.clear()'))),
          (Or(x,y),BoolVal(False)))
    prove(P('PSet.resetSoft'),'commit_depth','merge a nested log while retaining at least one frame','size > 1','size >= 1',
          lambda t:If(t.op('size ([>=]+) 1',n,1),n-1,n),vmax(1,n-1),n>=1)
    prove(P('PSet.apply'),'version_index','every positive in-range version selects its own zero-based stash',
          'version - 1','version - 0',lambda t:k-t.n(r'version - (\d+)'),lambda z:And(z>=0,z<n,z+1==k),And(k>0,k<=n))

def union_find():
    i,p,g,a,b,x,y,cap,d,h=Ints('node parent grandparent root1 root2 size1 size2 cap depth height')
    row=U('SplitCallGraph.Root')
    roots=Array('roots',IntSort(),IntSort())
    owner=Function('component',IntSort(),IntSort())
    tree=And(i>p,p>=g,g>=0,roots[i]==p,roots[p]==g,owner(i)==owner(p),owner(p)==owner(g))
    def halve(t):
        r=roots[roots[i]] if 'roots[r] = roots[roots[r]]' in t else i
        return Store(roots,i,r)
    prove(row,'path_halving','one path-halving step decreases index and keeps component and off-path links',
          'roots[r] = roots[roots[r]]','roots[r] = r',halve,
          lambda arr:And(arr[i]<i,owner(arr[i])==owner(i),Implies(a!=i,arr[a]==roots[a])),tree)
    prove(row,'root_stop','loop exits exactly at a self-parented representative','r !=','r ==',
          lambda t:t.op('r (..) roots',i,roots[i]),roots[i]<i,And(roots[i]>=0,roots[i]<=i))
    co=U('SplitCallGraph.Coalesce')
    for name,cmp,spec in [('SplitMin','<',vmin(a,b)),('SplitMax','>',vmax(a,b))]:
        prove(U(name),'representative_'+name,'root selection follows the deterministic node index order',cmp,'>' if cmp=='<' else '<',
              lambda t:If(t.op('a (.) b',a,b),a,b),spec,And(a>=0,b>=0))
    def join(t):
        high=vmax(a,b)
        new=vmin(a,b) if 'roots[SplitMax(a, b)] = SplitMin(a, b)' in t else high
        return Store(roots,high,new)
    prove(co,'join_forest','union points larger root to smaller and preserves every other link',
          'roots[SplitMax(a, b)] = SplitMin','roots[SplitMax(a, b)] = SplitMax',join,
          lambda r:And(r[a]==r[b],r[a]==vmin(a,b),Implies(i!=vmax(a,b),r[i]==roots[i])),
          And(a>=0,b>=0,a!=b,roots[a]==a,roots[b]==b))
    bound=co.const('CGU_COALESCE_MAX_WOPS')
    maxdepth=co.const('CGU_DOM_MAX_HOPS')
    prove(co,'union_cost','general coalescing requires distinct roots and both cost ceilings',
          '<= boundedCap','< boundedCap',
          lambda t:And(a!=b,t.op(r'sizes\[b\] ([<=]+) boundedCap',x+y,vmin(cap,bound))),
          And(a!=b,x+y<=cap,x+y<=bound),And(x>=0,y>=0,cap>=0))
    prove(co,'union_height','admitted directed helper tree remains within hop budget',
          '> CGU_DOM_MAX_HOPS','>= CGU_DOM_MAX_HOPS',
          lambda t:Not(t.op(r'heights\[b\] ([>=]+) CGU_DOM_MAX_HOPS',d+h,maxdepth)),
          vmax(i,d+h)<=maxdepth,And(d>=1,h>=0,i>=0,i<=maxdepth))
    prove(co,'union_size','cluster weight is conserved by distinct-root union',
          'sizes[root] +=','sizes[root] -=',lambda t:t.op(r'sizes\[root\] (.)=',x,y),lambda z:And(z-x==y,z-y==x),
          And(a!=b,x>0,y>0,x+y<=bound))

def worklists():
    n,i,h,p,r,k=Ints('tasks index threads peak requested local')
    enabled,ready,nested,spawn,done=Bools('enabled ready nested spawned done')
    x,y=BitVecs('priority nextPriority',64)
    prove(W('Task.<'),'priority_order','ascending sort and tail removal select higher unsigned priority first',
          '< other','> other',lambda t:If(t.op('priority (.) other',x,y,True),y,x),lambda z:And(UGE(z,x),UGE(z,y),Or(z==x,z==y)))
    prove(W('TaskQueue.init'),'thread_min','nonpositive request falls back to one thread','> 0','>= 0',
          lambda t:If(t.op('threadsNum ([>=]+) 0',r,0),r,1),vmax(r,1))
    create=W('TaskQueue.createThreads')
    prove(create,'worker_bound','attempts never exceed task count or configured worker count','size <','size >',
          lambda t:If(t.op('size (.) threadsNum',n,h),n,h),vmin(n,h),And(n>0,h>0))
    prove(create,'worker_fallback','nonempty queue always has an executor on normal spawn-loop exit',
          '!hasWorker','hasWorker',lambda t:i+count(i==0 if '!hasWorker' in t else i!=0),
          vmax(i,1),And(i>=0,i<=n,n>0))
    prove(W('TaskQueue.doTask').need('synchronized(mutex)','tasks.remove(at: lastIdx)'),'atomic_pop',
          'two serialized pops remove distinct in-bounds tail slots','size - 1','size - 0',
          lambda t:(n-t.n(r'size - (\d+)'),n-1-t.n(r'size - (\d+)')),
          lambda z:And(z[0]<n,z[1]<z[0],z[1]>=0,z[0]+z[1]==2*n-3),n>=2)
    for name in ['complete','fail']:
        prove(W('TaskResult.'+name),'signal_'+name,'a single completion publishes readiness as the wait counter reaches zero',
              'counter.dec()','counter.inc()',lambda t:(If(t.flag('completed = '),1,0),i+(-1 if 'counter.dec()' in t else 1)),
              (IntVal(1),IntVal(0)),i==1)
    prove(W('TaskQueue.WaitForAllTasksCompleted'),'join_failure','first failure survives subsequent worker exceptions',
          'firstFailure.isNone()','firstFailure.isSome()',lambda t:If(done==t.has('firstFailure.isNone()'),i,k),
          If(done,i,k),And(i>=0,k>=0))
    prove(C('ConcurrencyBudget.GetParallelism'),'jobserver_limit','only enabled ready jobserver substitutes normalized hardware count',
          '&&','||',lambda t:If(t.op('enabled (..) jobserver',enabled,ready),vmax(1,h),vmax(1,r)),
          vmax(1,If(And(enabled,ready),h,r)))
    acquire=C('ConcurrencyBudget.TryAcquire')
    prove(acquire,'lease_nested','enabled token owners cannot acquire another worker slot',
          'enabled &&','enabled ||',lambda t:t.op('enabled (..) leaseThread',enabled,nested),count(enabled,nested)==2)
    prove(acquire,'local_cap','local admission preserves the configured concurrency ceiling',
          'localHeld <','localHeld <=',lambda t:If(t.op('localHeld ([<=]+) localLimit',k,h),k+t.step('localHeld'),k),
          vmin(k+1,h),And(k>=0,k<=h,h>=1))
    prove(C('ConcurrencyBudget.RecordAcquire'),'peak_active','reported peak never drops or trails active count',
          'activeCount >','activeCount <',lambda t:If(t.op('activeCount (.) peak',k+t.step('activeCount'),p),k+1,p),
          vmax(k+1,p),And(p>=k,k>=0))
    prove(C('ConcurrencyBudget.ReleaseLease'),'local_release','release saturates when no local slot remains','localHeld >','localHeld >=',
          lambda t:If(t.op('localHeld ([>=]+) 0',k,0),k+t.step('localHeld'),k),vmax(k-1,0),k>=0)
    prove(C('ConcurrencyBudget.SpawnWithLease'),'spawn_cleanup','lease released exactly once on spawn failure or worker exit',
          'lease.Release() throw','throw',lambda t:If(spawn,t.split('catch')[0].count('lease.Release()'),t.split('catch')[1].count('lease.Release()')),1)

def queries():
    q=file('ast/Query')
    i,j,k=Ints('begin pos end')
    f,g=BitVecs('file1 file2',64)
    prove(q('ComparePosition'),'query_file','file ID takes precedence even for opposing coordinate order','fileID <','fileID >',
          lambda t:If(t.op('fileID (.) right',f,g,True),-1,If(UGT(f,g),1,If(i<j,-1,If(j<i,1,0)))),
          If(f==g,If(i==j,0,If(i<j,-1,1)),If(ULT(f,g),-1,1)))
    prove(q('PositionQuery.Match'),'query_contains','inclusive query contains endpoints and rejects exterior positions',
          'pos) <=','pos) <',lambda t:And(t.op(r'begin, pos\) ([<=]+) 0',i,j),j<=k),
          Not(Or(j<i,j>k)),i<=k)
