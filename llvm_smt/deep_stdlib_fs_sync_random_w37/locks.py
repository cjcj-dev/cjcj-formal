"""Linearization steps. Native calls are interpreted under their atomic contracts."""
from engine import *

A='sync/atomic'
R='sync/reentrant_read_write_mutex'
T='sync/timer'

def atomics():
    mutations={'fetchAdd':'fetchSub','fetchSub':'fetchAdd','fetchAnd':'fetchOr',
               'fetchOr':'fetchXor','fetchXor':'fetchAnd','swap':'fetchAdd'}
    for row in source(A)[2]:
        name,method=row['qualified'].split('.',1) if '.' in row['qualified'] else ('','')
        if not re.fullmatch(r'AtomicU?Int\d+',name) or 'memoryOrder' in row['signature'] or 'successOrder' in row['signature']:
            continue
        b=Body(A,row['line'],'atomicSeqCst')
        w=int(capture(name,r'(\d+)'))
        x,v,expected=BitVecs('prior input expected',w)
        label=name.lower()+'_'+method.lower()
        if method=='compareAndSwap':
            def cas(t):
                first,second=capture(t,r'\(this, (\w+), (\w+), atomicSeqCst, atomicSeqCst\)')
                args=dict(old=expected,new=v)
                ok=x==args[first]
                updated=If(ok,args[second],x)
                return And(Implies(x==expected,And(ok,updated==v)),Implies(x!=expected,And(Not(ok),updated==x)))
            b.pair(label+'_conditional_commit','old, new','new, old',True,cas)
        if method not in mutations:
            continue
        def algebra(t):
            operation,carrier,width=capture(t,r'(\w+)<(Atomic\w+), U?Int(\d+)>\(this, val, atomicSeqCst\)')
            if carrier!=name or int(width)!=w:
                raise ValueError(t)
            transition={'fetchAdd':op.add,'fetchSub':op.sub,'fetchAnd':op.and_,
                        'fetchOr':op.or_,'fetchXor':op.xor,'swap':lambda _,y:y}[operation]
            y=transition(x,v)
            # Modular conservation, lattice laws and undo laws.
            return {'fetchAdd':y-v==x,'fetchSub':y+v==x,
                    'fetchAnd':And(y | x == x,y | v == v, y | (x ^ v) == x | v),
                    'fetchOr':And(y & x == x,y & v == v, y & ~(x|v)==0),
                    'fetchXor':transition(y,v)==x,
                    'swap':And(transition(y,x)==x,transition(y,v)==y)}[method]
        b.pair(label+'_transition',method+'<',mutations[method]+'<',True,algebra)
    b=Body(A,1002)
    v=Bool('v')
    def encoding(t):
        yes,no=capture(t,r'if \(v\) { (\d+) } else { (\d+) }')
        return (If(v,int(yes),int(no))==1)==v
    b.pair('atomic_bool_roundtrip','{ 1 }','{ 2 }',True,encoding)
    Body(A,1009).test('atomic_bool_decode','v == 1','v == 0',True,lambda x:x==v,v=If(v,1,0))

def counters():
    cap,x,a,w=Ints('capacity count amount waiters')
    sem='sync/semaphore'
    ctr='sync/sync_counter'
    for f,l,key in [(sem,22,'semaphore'),(ctr,20,'counter')]:
        Body(f,l,'AtomicInt64(count)','throw IllegalArgumentException').test(key+'_initial',
            'count < 0','count < -1',bounds(x,-MAX-1),lambda bad: Implies(Not(bad),x>=0),count=x)
    domain=And(bounds(cap),bounds(x,0,cap))
    valid=And(domain,bounds(a,0,cap))
    for line,method in [(48,'acquire'),(71,'try_acquire'),(92,'release')]:
        b=Body(sem,line,'synchronized(monitor)')
        b.test('semaphore_'+method+'_amount','amount < 0 || amount > initValue','amount > initValue',
               And(domain,bounds(a,-MAX-1)),lambda bad: Not(bad)==bounds(a,0,cap),amount=a,initValue=cap)
        if line!=92:
            need(b.text,'countValue.fetchSub(amount)')
            b.test('semaphore_'+method+'_balance','countValue.load() < amount','countValue.load() > amount',
                   valid,lambda wait: And(bounds(If(wait,x,x-a),0,cap),Implies(wait,x<a)),countValue=x,amount=a)
    Body(sem,48,'finally { waiters--').pair('semaphore_wait_cleanup','waiters--','waiters++',
        bounds(w,0,MAX-1),lambda t: w+sum(1 if s=='++' else -1 for s in re.findall(r'waiters(\+\+|--)',t))==w)
    b=Body(sem,92,'countValue.store(initValue)','countValue.store(oldValue + amount)')
    b.test('semaphore_saturating_release','amount > initValue - oldValue','amount > initValue',
           valid,lambda g: If(g,cap,x+a)==If(x+a>cap,cap,x+a),amount=a,initValue=cap,oldValue=x)
    b.test('semaphore_release_wake','waiters > 0','waiters > 1',bounds(w),
           lambda notify: Implies(Not(notify),w==0),waiters=w)
    b=Body(ctr,42,'compareAndSwap(cur, cur - 1)','syncList.notifyAll()')
    b.test('counter_zero_absorbing','cur <= 0','cur < 0',bounds(x),
           lambda done: bounds(If(done,x,x-1),0,x),cur=x)
    b.test('counter_last_wakes','cur == 1','cur == 0',bounds(x,1),
           lambda notify: notify==(x-1==0),cur=x)
    b.test('counter_cas_progress','cur - 1','cur - 2',bounds(x,1),
           lambda y: bounds(y,0,x-1),cur=x)
    waiting=Body(ctr,65)
    waiting.test('counter_wait_predicate','countValue.load() > 0','countValue.load() >= 0',
                 bounds(x),lambda asleep: Not(asleep)==(x==0),countValue=x)
    barrier=Body('sync/barrier',32,'syncCounter.waitUntilZero(timeout: timeout)')
    def arrival(t):
        state=x
        for _ in range(t.split('syncCounter.waitUntilZero')[0].count('syncCounter.dec()')):
            state=If(scalar(capture(b.text,r'if \((cur .*?)\)'),cur=state),state,
                     scalar(capture(b.text,r'compareAndSwap\(cur, (.*?)\)'),cur=state))
        blocked=scalar(capture(waiting.text,r'=> (.*?)},'),countValue=state)
        return And(bounds(state,0,x),blocked==(x>1))
    barrier.pair('barrier_arrival_before_wait','syncCounter.dec()','syncCounter.dec(); syncCounter.dec()',bounds(x),arrival)
    owner,abandoned=Bools('owner abandoned')
    m='sync/mutex_cjnative'
    Body(m,22,'throwMutexNotOwned()').pair('mutex_check_status','!mutexCheckStatus','mutexCheckStatus',
        True,lambda t: Not(scalar(capture(t,r'if \((!?mutexCheckStatus)'),mutexCheckStatus=owner))==owner)
    for f,line in [('sync/reentrant_mutex',57),(m,71),('sync/monitor',38)]:
        b=Body(f,line,'mutexUnlock(')
        check=capture(b.text,r'(checkMutexOwned\(\w+\))')
        b.pair('mutex_guard_'+f.split('/')[1],check,'()',
               And(bounds(x),owner==(x>0)),lambda t:
               Implies(Or(owner,'checkMutexOwned(' not in t.split('mutexUnlock(')[0]),x-1>=0))
    sl='sync/sync_list'
    b=Body(m,178,'return MAX_TIMEOUT_NS','throwInvalidSyncTimeout(timeout)')
    limit=const(sl,'MAX_TIMEOUT_NS')
    b.test('timeout_clamp','timeout > MAX_TIMEOUT_DURATION','timeout > MAX_TIMEOUT_DURATION + 1',
           x>0,lambda g: bounds(If(g,limit,x),1,MAX),timeout=x,MAX_TIMEOUT_DURATION=limit)
    b.test('timeout_positive','timeout <= Duration.Zero','timeout < Duration.Zero',True,
           lambda g: Implies(Not(g),x>0),timeout=x)
    b=Body(sl,29,'notified = true','condition.notify()')
    b.test('notify_once_excludes_abandoned','!notified && !abandoned','!notified || !abandoned',True,
           lambda g: Implies(g,Not(Or(owner,abandoned))),notified=owner,abandoned=abandoned)
    for f,l,spent,limit in [(m,138,'spentTime','timeoutNanos'),('sync/read_write_lock',108,'spentTime','timeout'),
                            (sl,58,'restOfTimeout','Duration.Zero')]:
        b=Body(f,l)
        expr=spent+' >= '+limit if l!=58 else 'restOfTimeout <= Duration.Zero'
        b.test('wait_budget_'+str(l),expr,expr.replace('=',''),And(x>0,w>=0),
               lambda g: Implies(Not(g),x-w>0),spentTime=w,timeout=x,timeoutNanos=x,restOfTimeout=x-w)

def packed():
    fair=Bool('fair')
    waiters=Int('waitingWriters')
    rw=Body('sync/read_write_lock',32,'_fair = fair','_readLock = ReadLock(readWriteLockImpl)',
            '_writeLock = WriteLock(readWriteLockImpl)')
    read=Body(R,225,'isFair && waitingWriters.load() > 0')
    def admission(t):
        flag=scalar(capture(t,r'isFair: (!?fair)\)'),fair=fair)
        gated=scalar(capture(read.text,r'else if \((isFair .*?)\) {'),isFair=flag,waitingWriters=waiters)
        return gated==And(fair,waiters>=1)
    rw.pair('rw_fair_admission','isFair: fair','isFair: !fair',bounds(waiters),admission)
    s,d=BitVecs('packed delta',64)
    low=lambda v: ZeroExt(32,Extract(31,0,v))
    high=lambda v: ZeroExt(32,Extract(63,32,v))
    unit,wu=const(R,'SHARE_UNIT'),const(R,'WRITE_UNIT')
    limit=const(R,'MAX_SHARE_COUNT')
    Body(R,153).test('rw_write_projection','state & 0xFFFFFFFF','state & 0x7FFFFFFF',
                     True,lambda v:v==low(s),state=s)
    Body(R,157).pair('rw_reader_projection','>> 32','>> 31',True,
                     lambda t:LShR(s,int(capture(t,r'>> (\d+)')))==high(s))
    y=low(s)
    b=Body(R,165,'state.fetchAdd(WRITE_UNIT * UInt64(writeCount))')
    b.test('rw_write_no_carry','writeCount < 0 || writeCount > MAX_WRITE_COUNT - currWriteCount',
           'writeCount < 0 || writeCount > MAX_WRITE_COUNT',True,
           lambda bad: Implies(Not(bad),And(high(s+d*wu)==high(s),low(s+d*wu)==y+d)),
           writeCount=d,MAX_WRITE_COUNT=BitVecVal(const(R,'MAX_WRITE_COUNT'),64),currWriteCount=y)
    Body(R,173).pair('rw_release_no_borrow','fetchSub','fetchAdd',And(d>0,d<=y),lambda t:
        And(high(s-d*wu if 'fetchSub' in t else s+d*wu)==high(s),
            low(s-d*wu if 'fetchSub' in t else s+d*wu)==y-d))
    for line in (181,225,282):
        b=Body(R,line,'currState + SHARE_UNIT')
        b.pair('rw_share_no_wrap_'+str(line),'>= MAX_SHARE_COUNT','> MAX_SHARE_COUNT',True,
               lambda t: Implies(Not(scalar('readers '+capture(t,r'(>=? MAX_SHARE_COUNT)'),
                                    readers=high(s),MAX_SHARE_COUNT=limit)),
                                And(high(s+unit)==high(s)+1,low(s+unit)==y)))
    Body(R,193).pair('rw_downgrade_preserves_writer','fetchSub','fetchAdd',high(s)>0,
        lambda t: And(high(s-unit if 'fetchSub' in t else s+unit)==high(s)-1,low(s-unit)==y))
    b=Body(R,320,'currState - SHARE_UNIT','writerSyncList.notifyOne()')
    b.test('rw_last_reader_wakes','currState == SHARE_UNIT','currState == 0',And(y==0,high(s)>0),
           lambda notify:notify==(s-unit==0),currState=s,SHARE_UNIT=unit)
    x,n=Ints('local holds')
    b.test('rw_local_underflow','hold.count < 1','hold.count < 0',bounds(x),
           lambda bad:Implies(Not(bad),x-1>=0),hold_count=x)
    b=Body(R,357,'waitingWriters.fetchAdd(1)','finally','state.compareAndSwap(0,')
    b.test('rw_write_nonzero','writeCount < 1 || writeCount > MAX_WRITE_COUNT','writeCount < 0 || writeCount > MAX_WRITE_COUNT',
           bounds(x),lambda bad:Implies(Not(bad),bounds(wu*x,1,limit)),writeCount=x,MAX_WRITE_COUNT=limit)
    b.pair('rw_contended_balance','waitingWriters.fetchSub(1)','waitingWriters.fetchSub(2)',bounds(x,0,MAX-1),
           lambda t:x+1-int(capture(t,r'waitingWriters.fetchSub\((\d+)'))==x)
    b=Body(R,418,'return false','state.compareAndSwap(currState, WRITE_UNIT)')
    b.pair('rw_try_writer_exclusion','decodeShareCount(currState) > 0','decodeShareCount(currState) > 1',
           True,lambda t: Implies(And(y==0,high(s)<=int(capture(t,r'decodeShareCount\(currState\) > (\d+)'))),s==0))
    Body(R,454).test('rw_owner_check','writeOwner.load() != currThread','writeOwner.load() == currThread',
           True,lambda bad:Implies(Not(bad),x==n),writeOwner=x,currThread=n)
    Body(R,461).test('rw_condition_no_read_hold','hold.count != 0','hold.count > 1',bounds(x),
           lambda bad:Implies(Not(bad),x==0),hold_count=x)
    Body(R,473,'writeOwner.store(NO_THREAD)').pair('rw_final_release_owner',
           '== writeCount','< writeCount',And(d>0,d<=y),lambda t:
           scalar('depth '+capture(t,r'decodeWriteCount\(currState\) (.*?writeCount)'),depth=y,writeCount=d)==(low(s-d)==0))
    Body('sync/read_write_lock',87,'lock.writeUnlock(writeCount: writeCount)').pair('rw_condition_restores_depth',
           'lock.writeLock(writeCount: writeCount)','lock.writeLock(writeCount: 1)',bounds(x,1,limit),
           lambda t:x-x+scalar(capture(t,r'lock.writeLock\(writeCount: (\w+)'),writeCount=x)==x)

def timers():
    x,n,k=Ints('time limit index')
    for line,field in [(137,'interval'),(167,'period'),(167,'interval'),(202,'count'),(202,'interval')]:
        b=Body(T,line,'throw IllegalArgumentException')
        expr=field+' <= '+('0' if field=='count' else 'Duration.Zero')
        b.test(f'timer_{line}_{field}',expr,expr.replace('<=','<'),True,
               lambda fail:Implies(Not(fail),x>0),**{field:x})
    for line,field in [(81,'delay'),(262,'duration'),(312,'delay'),(358,'delay'),(403,'delay')]:
        b=Body(T,line,'Duration.Zero }')
        b.test('timer_delay_floor_'+str(line),field+' > Duration.Zero',field+' < Duration.Zero',
               True,lambda positive:And(If(positive,x,0)>=0,If(positive,x,0)>=x),**{field:x})
    for line,end in [(262,'nextEnd > cutoff'),(403,'nextTickTime > finalTime')]:
        b=Body(T,line)
        b.test('timer_inclusive_cutoff_'+str(line),end,end.replace('>','>='),True,
               lambda stop:Not(stop)==(x<=n),nextEnd=x,cutoff=n,nextTickTime=x,finalTime=n)
    Body(T,312,'return nextTime - now','return Duration.Zero').test('timer_burst_lateness',
        'nextTime >= now','nextTime <= now',True,lambda ahead:If(ahead,x-n,0)>=0,nextTime=x,now=n)
    Body(T,358,'scheduledTick += interval').test('timer_skip_progress',
        'scheduledTick <= currentTime','scheduledTick < currentTime',And(x<=n,k>0),
        lambda more:Implies(Not(more),x>n),scheduledTick=x,currentTime=n)
    Body(T,452,'cnt.value++','return None').test('timer_tick_budget','cnt.value >= count','cnt.value > count',
        And(bounds(n,1),bounds(x,1,n)),lambda done:bounds(If(done,x,x+1),1,n),cnt_value=x,count=n)
    cap=const(T,'SCHEDULER_COUNT')
    ident=BitVec('id',64)
    Body(T,470).pair('timer_scheduler_mask','SCHEDULER_COUNT - 1','SCHEDULER_COUNT - 0',True,
        lambda t: ULT(ident & (cap-int(capture(t,r"SCHEDULER_COUNT - ([0-9]+)"))),cap))
    fan=const(T,'NODE_SIZE')
    Body(T,637).test('heap_parent_strict_progress','(i - 1) / NODE_SIZE','(i + 3) / NODE_SIZE',
        bounds(k,1),lambda p:bounds(p,0,k-1),i=k,NODE_SIZE=fan)
    Body(T,649,'if (childIndex > size - 1)').test('heap_first_child','NODE_SIZE * i + 1','NODE_SIZE * i',
        bounds(k,0,(MAX-1)//fan),lambda c:And(c>k,(c-1)/fan==k),i=k,NODE_SIZE=fan)
    Body(T,666,'data[i].endTime').test('heap_sibling_bounds','i < size','i <= size',And(k>=1,n>0),
        lambda g:Implies(g,k<n),i=k,size=n)
    Body(T,882,'_size--').test('timer_list_suffix','_size - at - 1','_size - at',
        And(bounds(n,1),bounds(k,0,n-1)),lambda count:And(count>=0,k+1+count==n),_size=n,at=k)
    cap=const(T,'TIMER_BLOCK_BUFFER_SIZE')
    for line,var in [(714,'index'),(731,'index'),(760,'peekIndex')]:
        b=Body(T,line,'buffer['+var+']')
        expr=var+' >= TIMER_BLOCK_BUFFER_SIZE'
        b.test('timer_block_'+str(line),expr,expr.replace('>=','>'),bounds(k),
               lambda g:Implies(Not(g),bounds(k,0,cap-1)),index=k,peekIndex=k,TIMER_BLOCK_BUFFER_SIZE=cap)
    b=Body(T,230,'isEnabled.compareAndSwap(true, false)','scheduler.addCancelCount()','scheduler.subCancelCount()')
    sched,active=Bools('scheduled enabled')
    def cancel(t):
        old,new=capture(t,r'isEnabled.compareAndSwap\((\w+), (\w+)\)')
        first=active==(old=='true')
        after=If(first,new=='true',active)
        return And(Not(after),Implies(And(first,sched),active))
    b.pair('timer_cancel_idempotent','true, false','false, true',True,cancel)
    # A successful accounting CAS precedes the increment. Scheduler can
    # consume that flag between the two operations.
    need(b.text,'cancelAccounted.compareAndSwap(false, true)) { scheduler.addCancelCount()')
    poll=Body(T,526,'if (!timer.isEnabled.load())','timer.inScheduler.store(false)',
              'timer.cancelAccounted.compareAndSwap(true, false)) { cancelCount.fetchSub(1)')
    dec=int(capture(poll.text,r'cancelCount.fetchSub\((\d+)'))
    inc=int(capture(Body(T,574).text,r'cancelCount.fetchAdd\((\d+)'))
    flagged=Bool('accounted')
    published=And(active,sched,Not(flagged))
    removed=And(published,Not(And(active,Not(published))))
    between=x-If(removed,dec,0)
    settled=between+If(published,inc,0)
    witness('timer_cancel_gap',And(x==0,between<0,settled==0),
            initial=x,enabled=active,queued=sched,accounted=flagged,between=between,settled=settled)

def verify():
    atomics()
    counters()
    packed()
    timers()
