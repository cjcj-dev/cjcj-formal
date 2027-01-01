"""Monitor steps, modular slot arithmetic, packed CAS and table-size induction."""
from engine import *

PREFIX='collection/concurrent/'
L=PREFIX+'blocking_queue'
B=PREFIX+'non_blocking_queue'
A=PREFIX+'array_blocking_queue'
H=PREFIX+'concurrent_hash_map'

def linked():
    c,n,x,w=Ints('capacity count observed waiters')
    dom=And(bounds(c,1),bounds(n,0,c))
    need('\n'.join(source(L)[1]),'type BlockingQueue<E> = LinkedBlockingQueue<E>')
    for f,line in [(L,30),(L,46),(L,66),(A,53),(A,67)]:
        b=Body(f,line,'throw IllegalArgumentException')
        label=('linked' if f==L else 'array')+'_capacity_'+str(line)
        b.test(label,'capacity <= 0','capacity < 0',bounds(c,-MAX-1),
               lambda reject:Implies(Not(reject),c>=1),capacity=c)
        if 'elements.size' in b.text:
            b.test(label+'_prefill','capacity < elements.size','capacity + 1 < elements.size',
                   And(bounds(c,1),bounds(n)),lambda bad:Implies(Not(bad),bounds(c-n)),capacity=c,elements_size=n)
    for line,put in [(113,True),(149,True),(301,True),(192,False),(229,False),(338,False)]:
        direction='put' if put else 'take'
        change='Add' if put else 'Sub'
        gate='count.load() == '+('capacity' if put else '0')
        b=Body(L,line,direction+'Monitor.lock()',direction+'Monitor.unlock()','count.fetch'+change+'(1)')
        label='linked_'+direction+'_'+str(line)
        # While the producer monitor is held only consumers can reduce count,
        # and conversely while the consumer monitor is held.
        pre=And(dom,bounds(x,0,c),n<=x if put else n>=x)
        def safe(t):
            guard=re.findall(r'count.load\(\) ([!=]=) (capacity|0)',t)[-1]
            stop=scalar('obs '+' '.join(guard),obs=x,capacity=c)
            amount=int(capture(t,r'count.fetch\w+\((\d+)'))
            return Implies(Not(stop),bounds(n+(amount if put else -amount),0,c))
        b.pair(label+'_linearization',gate,gate.replace('==','!='),pre,safe,occurrence=-1)
        b.pair(label+'_unit_step','fetch'+change+'(1)','fetch'+change+'(2)',pre,safe)
        transition='prevCount == '+('0' if put else 'capacity')
        b.test(label+'_signal',transition,transition.replace('==','!='),And(dom,n<c if put else n>0),
               lambda signal:signal==((n+1==1) if put else (n-1==c-1)),prevCount=n,capacity=c)
        if 'remaining' in b.text:
            b.test(label+'_timeout','remaining <= Duration.Zero','remaining < Duration.Zero',
                   True,lambda stop:Implies(Not(stop),w>0),remaining=w)
    for line in (363,374):
        b=Body(L,line,'finally {')
        b.pair('linked_wait_balance_'+str(line),'fetchSub(1)','fetchSub(2)',bounds(w,0,MAX-1),lambda t:
               w+int(capture(t,r'fetchAdd\((\d+)'))-int(capture(t,r'fetchSub\((\d+)'))==w)
    limit=1<<const(B,'BUF_SIZE_BITS')
    need('\n'.join(source(B)[1]),'BUF_SIZE: Int64 = 1 << BUF_SIZE_BITS')
    for line in (199,224,263):
        b=Body(B,line,'return BlockDone')
        b.test('queue_block_end_'+str(line),'index >= BUF_SIZE','index > BUF_SIZE',bounds(x),
               lambda stop:Implies(Not(stop),bounds(x,0,limit-1)),index=x,BUF_SIZE=limit)
        if line!=263:
            b.test('queue_block_cas_'+str(line),'index + 1','index + 2',bounds(x,0,limit-1),
                   lambda after:bounds(after,1,limit),index=x)

def ring():
    c,f,r,i,q,n=Ints('capacity front rear index round size')
    dom=And(bounds(c,1),bounds(f,0,U64-c),bounds(r,f,f+c))
    for line in (53,67):
        b=Body(A,line,'Array<AtomicUInt64>(wordCount')
        b.test('array_word_ceiling_'+str(line),'((capacity - 1) >> 3) + 1','(capacity >> 3) + 1',
               bounds(c,1),lambda count:And((count-1)*8<c,c<=count*8,bounds(count,1)),capacity=c)
    size=Body(A,97,'front = reserved.load()','rear = allocated.load()')
    size.test('array_sequential_size','rear - front','rear + front',dom,
              lambda v:bounds(v,0,c),rear=r,front=f)
    Body(A,477).test('array_full_snapshot','allocated.load() >= reserved.load() + unsignedCapacity',
            'allocated.load() > reserved.load() + unsignedCapacity',dom,
            lambda full:full==(r-f==c),allocated=r,reserved=f,unsignedCapacity=c)
    for line,put in ((330,True),(389,False)):
        b=Body(A,line,'matchState(','compareAndSwap(roundIndex, roundIndex + 1)')
        b.test('array_claim_'+str(line),'roundIndex + 1','roundIndex + 2',
               And(dom,r-f<c if put else r>f),lambda next_:bounds(next_-f if put else r-next_,0,c),
               roundIndex=r if put else f)
    for line in (149,237):
        Body(A,line,'timeout - elapsed').test('array_timeout_'+str(line),'elapsed >= timeout','elapsed > timeout',
            And(i>=0,n>0),lambda stop:Implies(Not(stop),bounds(n-i,1,n)),elapsed=i,timeout=n)
    idx=Body(A,490)
    rnd=Body(A,485)
    valid=And(bounds(c,1),bounds(i,0,U64))
    idx.test('array_mod_index','roundIndex % unsignedCapacity','roundIndex / unsignedCapacity',valid,
             lambda pos:bounds(pos,0,c-1),roundIndex=i,unsignedCapacity=c)
    # Both recurrences include capacity one and the last slot of each round.
    idx.test('array_wrap_successor','roundIndex % unsignedCapacity','roundIndex % (unsignedCapacity + 1)',
             And(valid,i<U64),lambda pos:If(pos+1==c,0,pos+1)==(i+1)%c,roundIndex=i,unsignedCapacity=c)
    rnd.test('array_quotient_advance','roundIndex / unsignedCapacity','roundIndex / (unsignedCapacity + 1)',
             And(valid,i+c<=U64),lambda turn:turn+1==(i+c)/c,roundIndex=i,unsignedCapacity=c)
    state_bits,rb=const(A,'STATE_BITS'),const(A,'ROUND_BIT')
    parity=BitVec('parity',8)
    for line,token,flip in [(496,'READABLE',False),(505,'WRITEABLE',True),(514,'LOCK',False)]:
        b=Body(A,line)
        tag=const(A,token)
        need('\n'.join(source(A)[1]),token+'_ODD: UInt8 = (1 << ROUND_BIT) | '+token,token+'_EVEN: UInt8 = '+token)
        def code(t):
            which,other=capture(t,r'== 1\) { \w+_(ODD|EVEN) } else { \w+_(ODD|EVEN) }')
            v=If(parity==1,BitVecVal(tag+((which=='ODD')<<rb),8),BitVecVal(tag+((other=='ODD')<<rb),8))
            return And(v & state_bits==tag,LShR(v,rb)==(parity^int(flip)))
        b.pair('slot_'+token.lower()+'_phase',token+'_ODD',token+'_EVEN',ULE(parity,1),code)
    b=Body(A,526,'state == expectState')
    ticket=BitVec('ticket',64)
    b.pair('slot_match_period_two','round & 1','round & 2',ULE(parity,1),
           lambda t: ((ticket & int(capture(t,r'round & (\d+)')))==ZeroExt(56,parity))==
                     (URem(ticket,2)==ZeroExt(56,parity)))
    word,index=BitVecs('word slot',64)
    byte=BitVec('byte',8)
    for line in (432,439,456):
        b=Body(A,line,'state[index >> 3]','0xFFu64')
        def lane(t):
            mask,shift=map(int,capture(t,r'index & (\d+)\) << (\d+)'))
            return (index & mask)<<shift
        b.pair('slot_shift_'+str(line),'<< 3','<< 4',True,
               lambda t:And(ULE(lane(t),56),LShR(lane(t),3)==index&7))
        if line!=432:
            def update(t):
                sh=lane(t)
                mask=BitVecVal(int(capture(t,r'!\((0x\w+)u64'),0),64)<<sh
                out=word & ~mask | (ZeroExt(56,byte)<<sh)
                return And(Extract(7,0,LShR(out,sh))==byte,
                           (word^out)&~(BitVecVal(255,64)<<sh)==0)
            b.pair('slot_other_bytes_preserved_'+str(line),'0xFFu64','0x7Fu64',True,update)
    # Sequential alternating add/remove through wrap. At capacity 3 the
    # low counter restarts at slot 0, not the mathematical successor 1.
    last=BitVec('last',64)
    after=last+1
    witness('ring_rollover',And(last==U64,URem(after,3)!=URem(URem(last,3)+1,3)),
            ticket=last,lastSlot=URem(last,3),nextSlot=URem(after,3),expected=URem(URem(last,3)+1,3))
    witness('ring_mixed_snapshot',And(c==1,f==0,r==2,r-f>c),
            capacity=c,oldFront=f,newRear=r,reported=r-f)

def tables():
    size=Body(H,1268,'if (cap <= DEFAULT_CAPACITY)','if (cap < MAX_SIZE)','return MAX_SIZE')
    base,limit=const(H,'DEFAULT_CAPACITY'),const(H,'MAX_SIZE')
    x,h,c=BitVecs('request hash cap',64)
    def round_up(t):
        v=x-int(capture(t,r'n: Int64 = cap - (\d+)'))
        for shift in re.findall(r'n \|= n >> (\d+)',t):
            v=v | LShR(v,int(shift))
        return If(x<=base,BitVecVal(base,64),If(x<limit,v+int(capture(t,r'return n \+ (\d+)')),BitVecVal(limit,64)))
    size.pair('hash_power_of_two','>> 32','>> 33',x>=0,
              lambda t:And(round_up(t)>=base,round_up(t)<=limit,round_up(t)&(round_up(t)-1)==0))
    size.pair('hash_smallest_fitting_capacity','cap - 1','cap - 0',And(x>base,x<limit),
              lambda t:And(round_up(t)>=x,LShR(round_up(t),1)<x))
    pow2=And(c>=base,c<=limit,c&(c-1)==0)
    Body(H,1179,'sz << 1').test('hash_resize_no_wrap','sz >= MAX_SIZE','sz > MAX_SIZE',pow2,
        lambda stop:Implies(Not(stop),And(c<<1>c,c<<1<=limit)),sz=c,MAX_SIZE=limit)
    for line,key,field in [(420,'lookup','buckets.size'),(769,'contains','table.buckets.size'),
                (820,'insert','curHT.buckets.size'),(1008,'put','curHT.buckets.size'),
                (1039,'remove','curHT.buckets.size'),(1077,'view','table.buckets.size'),
                (1388,'iterator','curHT.buckets.size')]:
        expr='hash & ('+field+' - 1)'
        Body(H,line).test('hash_'+key+'_bucket',expr,expr.replace('- 1','+ 1'),pow2,
                         lambda idx:And(idx>=0,idx<c),hash=h,**{field.replace('.','_'):c})
    for line,cap in [(409,'p'),(490,'previous'),(503,'preHT'),(547,'preHT')]:
        expr='index & ('+cap+'.buckets.size - 1)'
        Body(H,line).test('hash_previous_bucket_'+str(line),expr,expr.replace('- 1','- 2'),
                         And(pow2,c<limit),lambda idx:idx==h&(c-1),index=h&((c<<1)-1),**{cap+'_buckets_size':c})
    Body(H,337).test('hash_lock_stripe','index & mod','index | mod',pow2,
                     lambda idx:And(idx>=0,idx<c),index=h,mod=c-1)
    m,n,i=Ints('capacity length index')
    for line,var in [(702,'capacity'),(735,'size')]:
        Body(H,line).test('hash_init_'+var,var+' < 0',var+' < -1',bounds(n,-MAX-1),
                          lambda fail:Implies(Not(fail),n>=0),**{var:n})
    b=Body(H,99,'newCap = newSize','newArr[mySize]')
    b.test('bucket_insert_growth','newSize > oldCap','newSize > oldCap + 1',
           And(bounds(m,0,MAX//2),bounds(n,0,m)),
           lambda grow:If(grow,If(m+m/2<n+1,n+1,m+m/2),m)>n,newSize=n+1,oldCap=m)
    b=Body(H,128,'mySize - 1')
    b.test('bucket_erase_segments','mySize - idx - 1','mySize - idx',And(bounds(n,1),bounds(i,0,n-1)),
           lambda length:And(length>=0,i+length==n-1),mySize=n,idx=i)
    Body(H,175).test('bucket_amortized_growth','oldCapacity + (oldCapacity >> 1)','oldCapacity + (oldCapacity >> 2)',
        bounds(m,const(H,'INIT_ARRAY_SIZE'),MAX//2),lambda new:bounds(new,m+1,MAX),oldCapacity=m)
    present,desired=Bools('present desired')
    b=Body(H,275,'return -1','return 0')
    def delta(t):
        update,insert,remove=map(int,capture(t,r'isSome\(\)\) { (\d+) } else { (\d+) }.*?return (-?\d+)'))
        diff=If(desired,If(present,update,insert),If(present,remove,0))
        return n+diff==n-If(present,1,0)+If(desired,1,0)
    b.pair('hash_rebase_delta','return -1','return 0',And(n>=0,Implies(present,n>0)),delta)
    Body(H,1039,'if (ret.isSome())').pair('hash_successful_remove','fetchSub(1)','fetchSub(2)',bounds(n,1),
        lambda t:n-int(capture(t,r'fetchSub\((\d+)'))>=0)
    Body(H,1286,'fetchAdd(1)').test('hash_count_absent_only','ret.isNone()','!ret.isNone()',bounds(n,0,MAX-1),
        lambda inc:If(inc,n+1,n)==If(present,n,n+1),ret_isNone=Not(present))
    b=Body(H,972,'cnt += counts[i].load()')
    stripes=1<<const(H,'COUNT_SIZE')
    b.pair('hash_counter_scan','1 << COUNT_SIZE','2 << COUNT_SIZE',i>=0,
           lambda t:Implies(i<int(capture(t,r'\((\d+) << COUNT_SIZE'))*stripes,i<stripes))
    b.pair('hash_nonnegative_sum','cnt +=','cnt -=',And(n>=0,m>=0,n+m<=MAX),
        lambda t:bounds(n+m if 'cnt +=' in t else n-m))

def verify():
    linked()
    ring()
    tables()
