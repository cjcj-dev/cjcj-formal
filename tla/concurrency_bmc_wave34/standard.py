"""std.sync. Where a method delegates to the VM, use its primitive contract."""
from bmc import *

def mutex(c,mon=False):
    cls='mon:Monitor.' if mon else 'mu:ReentrantMutex.'
    lock=c[cls+'lock']
    unlock=c[cls+'unlock']
    owned=c['mx:checkMutexOwned']
    trial=c['mu:ReentrantMutex.tryLock']
    # T0 recursively owns the mutex. T1 tries to steal it or to unlock it.
    m=Machine(7,owner=0,depth=0,a=0,b=0)
    take=lock.has('mutexLock(mutex)')
    for p in [0,1]:
        m.step(0,p,'lock',Or(m.owner!=2,not take),a=m.a+1,
               owner=1 if take else m.owner,depth=m.depth+int(take))
    for p in [2,3]:
        m.step(0,p,'unlock',a=m.a-1,depth=m.depth-1,owner=pick(m.depth==1,0,m.owner))
    checked=unlock.has('checkMutexOwned(') and owned.has('!mutexCheckStatus(carrier)')
    m.step(1,0,'foreign unlock attempt',m.a>0,owner=m.owner if checked else 0,
           depth=m.depth if checked else 0)
    ok=Or(m.owner==0,not trial.has('return mutexTryLock(mutex)'))
    m.step(1,1,'tryLock',b=bit(ok),depth=m.depth+bit(ok),owner=pick(ok,2,m.owner))
    m.prove(c,
        mutex_entry=Implies(m.a>0,m.owner==1),
        monitor_entry=m.depth>=m.a,
        mutex_owner=Implies(And(m.p1==1,m.a>0),m.owner==1),
        monitor_owner=m.depth==m.a+m.b,
        mutex_try_result=m.a*m.b==0,
        mutex_status=Implies(And(m.p1==1,m.a==2),m.depth==2))
    return m
for mon,cls in [(False,'mu:ReentrantMutex.'),(True,'mon:Monitor.')]:
    add=group(mutex,mon)
    add(('monitor' if mon else 'mutex')+'_entry',cls+'lock','mutexLock(mutex)','','recursive critical section has one owner')
    add(('monitor' if mon else 'mutex')+'_owner',cls+'unlock','checkMutexOwned('+('lock' if mon else 'carrier')+')','','foreign unlock preserves depth')
add=group(mutex)
add('mutex_try_result','mu:ReentrantMutex.tryLock','return mutexTryLock(mutex)','return true','positive tryLock grants exclusive ownership')
add('mutex_status','mx:checkMutexOwned','!mutexCheckStatus(carrier)','false','invalid release rejected by carrier status')

def monitor(c):
    f=c['mon:Monitor.wait']
    n=c['mon:Monitor.notifyAll']
    check=c['mu:ReentrantMutex.checkMutexStatus']
    m=Machine(7,owner=0,waiting=0,awake=0,foreign=0)
    m.step(0,0,'acquire',owner=1)
    m.step(0,1,'wait and release',m.owner==1,waiting=int(f.has('monitorWait(')),owner=0)
    m.step(0,2,'restore ownership',And(m.awake==1,m.owner==0),owner=1)
    # Bad non-owner call before T1 acquires, followed by a legal notification.
    permitted=Or(m.owner==2,not n.has('checkMutexStatus()'),not check.has('checkMutexOwned(mutex)'))
    m.step(1,0,'foreign notifyAll',foreign=bit(And(permitted,m.waiting==1)))
    m.step(1,1,'acquire',And(m.p0>=2,m.owner==0),owner=2)
    m.step(1,2,'broadcast',awake=m.waiting,waiting=0)
    m.step(1,3,'release',owner=0)
    m.prove(c,monitor_wait=Or(m.enabled(),m.p0==3),
            monitor_checked_notifyAll=Implies(m.p0==2,m.foreign==0))
    return m
add=group(monitor)
add('monitor_wait','mon:Monitor.wait','monitorWait(','skipWait(','waiter can reacquire after broadcast')
add('monitor_checked_notifyAll','mon:Monitor.notifyAll','checkMutexStatus()','','foreign notification cannot reach sleeper')

def semaphore(c,mode):
    ac=c['se:Semaphore.acquire']
    tr=c['se:Semaphore.tryAcquire']
    re=c['se:Semaphore.release']
    # Monitor serializes each predicate+update; blocked acquire re-enters at PC0.
    initial=0 if mode=='wake' else 1
    m=Machine(6,count=initial,asleep=0,issued=0,taken=0,attempt=0,bad=0)
    insufficient=ac.cmp('countValue.load() < amount',m.count,1)
    m.step(0,0,'invoke acquire')
    m.step(0,1,'acquire or enqueue',m.asleep==0,go=pick(insufficient,1,2),
           asleep=bit(insufficient),count=m.count-bit(Not(insufficient))*int(ac.has('fetchSub(amount)')),
           taken=m.taken+bit(Not(insufficient)),attempt=1)
    m.step(0,2,'use permit')
    full=re.cmp('amount > initValue - oldValue',bv(1,8),1-m.count)
    wake=re.cmp('waiters > 0',m.asleep,0)
    for p in [0,1]:
        m.step(1,p,'release',count=pick(full,1,m.count+1),issued=m.issued+bit(m.count<1),
               asleep=pick(wake,0,m.asleep))
    amount=2 if mode=='invalid' else 1
    invalid=tr.cmp('amount > initValue',bv(amount,8),1)
    deny=tr.cmp('countValue.load() < amount',m.count,amount)
    ok=And(Not(invalid),Not(deny))
    m.step(1,2,'tryAcquire',count=m.count-bit(ok)*amount,taken=m.taken+bit(ok)*amount,
           bad=bit(Or(invalid,And(ok,not tr.has('return true')))))
    m.prove(c,
        sem_no_overdraw=Implies(m.p0==2,m.count>=0),
        sem_conserve=m.taken+m.count==initial+m.issued,
        sem_try_empty=Implies(m.p1==3,m.count>=0),
        sem_try_linearization=Implies(And(m.p1==3,m.taken>0),m.bad==0),
        sem_saturation=m.count<=1,
        sem_wake=Not(And(m.asleep==1,m.count>0)),
        sem_invalid=Implies(m.p1==3,m.bad==1))
    return m
add=group(semaphore,'normal')
add('sem_no_overdraw','se:Semaphore.acquire','load() < amount','load() > amount','waiting acquirer cannot overdraw')
add('sem_conserve','se:Semaphore.acquire','countValue.fetchSub(amount)','','successful acquisitions consume permits')
add('sem_try_empty','se:Semaphore.tryAcquire','load() < amount','load() > amount','failed try leaves count intact')
add('sem_try_linearization','se:Semaphore.tryAcquire','return true','return false','try reports its committed decrement')
add('sem_saturation','se:Semaphore.release','amount > initValue - oldValue','amount < initValue - oldValue','redundant releases saturate')
group(semaphore,'wake')('sem_wake','se:Semaphore.release','waiters > 0','waiters > 1','a permit cannot strand a registered waiter')
group(semaphore,'invalid')('sem_invalid','se:Semaphore.tryAcquire','amount > initValue','amount < initValue','oversized requests rejected before contention')

def counter(c,initial):
    f=c['co:SyncCounter.dec']
    m=Machine(7,count=bv(initial,64),x=bv(0,64),y=bv(0,64),wins=0,signals=0)
    for t,key in enumerate(['x','y']):
        old=m.v[key]
        m.step(t,0,'load',**{key:m.count})
        done=f.cmp('cur <= 0',old,0)
        won=And(Not(done),old==m.count)
        delta=f.number(r'cur - (\d+)')
        retry=f.has('while (true)')
        m.step(t,1,'CAS or retry',go=pick(Or(done,won,not retry),2,0),
               count=If(won,old-delta,m.count),wins=m.wins+bit(won),
               signals=m.signals+bit(And(won,f.cmp('cur == 1',old,1))))
    m.prove(c,
        counter_floor=Implies(And(m.p0==2,m.p1==2),m.wins==1),
        counter_retry=Implies(And(m.p0==2,m.p1==2),m.count==0),
        counter_last_wake=m.signals==bit(m.count==0),
        counter_unit=m.count+z.ZeroExt(56,m.wins)==initial)
    return m
key='co:SyncCounter.dec'
group(counter,1)('counter_floor',key,'cur <= 0','cur <= 1','last credit is consumed despite competing decrements')
add=group(counter,2)
add('counter_retry',key,'while (true)','if (true)','two completed decrements exhaust two credits')
add('counter_last_wake',key,'cur == 1','cur == 2','only transition to zero broadcasts')
add('counter_unit',key,'cur - 1','cur - 2','CAS winners preserve countdown sum')

def barrier(c):
    f=c['ba:Barrier.wait']
    w=c['co:SyncCounter.waitUntilZero']
    m=Machine(6,count=2,published=0,passed=0)
    for t in range(2):
        m.step(t,0,'pre-barrier write',published=m.published|(1<<t))
        m.step(t,1,'count down',count=m.count-int(f.has('syncCounter.dec()')))
        block=And(f.has('syncCounter.waitUntilZero('),w.cmp('load() > 0',m.count,0))
        m.step(t,2,'return from wait',Not(block),passed=m.passed+1)
    m.prove(c,
        barrier_arrival=Or(m.enabled(),m.passed==2),
        barrier_publication=Implies(m.passed>0,m.published==3),
        counter_wait_predicate=Implies(m.passed>0,m.count==0))
    return m
add=group(barrier)
add('barrier_arrival','ba:Barrier.wait','syncCounter.dec()','','unfinished participants have an enabled step')
add('barrier_publication','ba:Barrier.wait','syncCounter.waitUntilZero(timeout: timeout)','','untimed returns see both arrivals')
add('counter_wait_predicate','co:SyncCounter.waitUntilZero','load() > 0','load() > 1','last outstanding arrival still blocks')

def waiter(c):
    f=c['sl:SyncList.waitIf']
    n=c['sl:SyncList.notifyAll']
    m=Machine(6,pred=1,intent=0,queued=0,woke=0)
    m.step(0,0,'outer predicate',go=pick(m.pred==1,1,3))
    m.step(0,1,'under mutex publish',intent=int(f.has('hasWaiters.store(true)')))
    again=f.count('if (!pred())')==2
    m.step(0,2,'recheck and link',queued=m.pred if again else 1)
    m.step(1,0,'clear predicate',pred=0)
    skip=And(n.has('!hasWaiters.load()'),m.intent==0)
    m.step(1,1,'inspect intent',go=pick(skip,3,2))
    m.step(1,2,'unlink and notify',m.p0!=2,queued=0 if n.has('removeWaiter(current)') else m.queued,woke=m.queued)
    m.prove(c,
        waiter_intent=Implies(m.queued==1,m.intent==1),
        waiter_double_check=Implies(And(m.p0==3,m.p1==3),m.queued==0),
        waiter_unlink=Implies(m.woke==1,m.queued==0))
    return m
add=group(waiter)
add('waiter_intent','sl:SyncList.waitIf','hasWaiters.store(true)','','fast notify cannot miss linked sleeper')
add('waiter_double_check','sl:SyncList.waitIf','hasWaiters.store(true) if (!pred())','hasWaiters.store(true) if (false)','predicate change before registration prevents sleep')
add('waiter_unlink','sl:SyncList.notifyAll','removeWaiter(current)','','broadcast drains registered queue')

def once(c):
    f=c['sl:NotifyOnce.notify']
    w=c['sl:NotifyOnce.waitWithTimeout']
    m=Machine(5,expired=0,signals=0,flag=0)
    m.step(0,0,'start timed wait')
    m.step(0,1,'timeout under mutex',expired=bit(And(m.flag==0,w.has('abandoned = true'))))
    for p in [0,1]:
        ok=And(Or(m.flag==0,not f.has('!notified')),Or(m.expired==0,not f.has('!abandoned')))
        m.step(1,p,'notify attempt',signals=m.signals+bit(ok),flag=m.flag|bit(ok))
    m.prove(c,
        notify_single=m.signals<=1,
        notify_timeout=m.signals*m.expired==0)
    return m
add=group(once)
add('notify_single','sl:NotifyOnce.notify','!notified','true','only one successful notification')
add('notify_timeout','sl:NotifyOnce.notify','!abandoned','true','timeout wins exclude a later signal')

def atomic(c,boolean):
    cls='at:Atomic'+('Bool' if boolean else 'Int64')+'.'
    load,cas=c[cls+'load#0'],c[cls+'compareAndSwap#0']
    width=cas.number(r'Atomic\w+, Int(\d+)>')
    zero=bv(0,width)
    m=Machine(7,v=zero,x=zero,y=zero,wins=0,collisions=0)
    for t,key in enumerate(['x','y']):
        old=m.v[key]
        m.step(t,0,'snapshot',**{key:m.v['v']})
        new=old^1 if boolean else old+1
        expected=old if cas.has('this, old') else new
        written=new if cas.has(', new') else old
        won=m.v['v']==expected
        m.step(t,1,'client CAS loop',go=pick(won,2,0),v=If(won,written,m.v['v']),
               wins=m.wins+bit(won),collisions=m.collisions+bit(Not(won)))
    expected=(m.wins&1) if boolean else z.ZeroExt(56,m.wins)
    m.check(m.collisions<=1 if c.case.name.endswith('retry') else m.v['v']==expected)
    return m
for isbool,cls in [(False,'Int64'),(True,'Bool')]:
    key='at:Atomic'+cls+'.compareAndSwap#0'
    suffix='Int8' if isbool else ''
    add=group(atomic,isbool)
    add('cas_'+cls+'_retry',key,'this, old'+suffix,'this, new'+suffix,'at most one retry for two single-update clients')
    add('cas_'+cls+'_commit',key,', new'+suffix+',',', old'+suffix+',','committed value reflects all successful updates')

def visibility(c,cls):
    f=c['at:Atomic'+cls+'.store#0']
    g=c['at:Atomic'+cls+'.load#0']
    m=Machine(4,data=0,flag=0,pub=0,seen=0,view=0)
    m.step(0,0,'write payload',data=1)
    m.step(0,1,'release flag',flag=1,pub=m.data if f.has('atomicSeqCst') else 0)
    m.step(1,0,'acquire flag',seen=m.flag,view=m.pub if g.has('atomicSeqCst') else 0)
    m.step(1,1,'read payload')
    m.check(Implies(m.seen==1,m.view==1))
    m.cover=[m.seen==1]
    return m
group(visibility,'Bool')('atomic_Bool_load','at:AtomicBool.load#0','atomicSeqCst','atomicRelaxed','flag observation imports prior payload')

RW='rw:ReadWriteLockImpl.'
def readwrite(c,trial,writer):
    init=c['lock:ReadWriteLock.init']
    same=init.has('WriteLock(readWriteLockImpl)')
    r=c[RW+('tryReadLock' if trial else 'readLock')]
    w=c[RW+('tryWriteLock' if trial else 'writeLock')]
    shift=c[RW+'decodeShareCount'].number(r'>> (\d+)')
    mask=c[RW+'decodeWriteCount'].number(r'& (0x[\dA-F]+)')
    u=bv(1<<Body(module('rw')[0]).number(r'SHARE_UNIT: UInt64 = 1 << (\d+)'),64)
    m=Machine(7,word=bv(0,64),x=bv(0,64),y=bv(0,64),readers=0,writers=0,owner=0)
    for t,key in enumerate(['x','y']):
        write=t==1 and writer
        snapshot=m.v[key]
        m.step(t,0,'load packed state',**{key:m.word})
        if write:
            if trial:
                free=And((snapshot&mask)==0,z.LShR(snapshot,shift)==0)
                cas=w.has('compareAndSwap(currState, WRITE_UNIT)')
            else:
                free=snapshot==0
                cas=w.has('state.compareAndSwap(0, WRITE_UNIT * UInt64(writeCount))')
            win=Or(not same,And(free,Or(not cas,snapshot==m.word)))
            m.step(t,1,'writer CAS',go=pick(win,2,0),word=If(win,bv(1,64),m.word),
                   writers=m.writers+bit(win))
            m.step(t,2,'publish writer id',owner=2 if w.has('writeOwner.store(currThread)') else 0)
        else:
            can=(snapshot&mask)==0
            win=And(can,Or(snapshot==m.word,not r.has('state.compareAndSwap(')))
            delta=u if r.has('currState + SHARE_UNIT') else bv(1,64)
            m.step(t,1,'reader CAS',go=pick(win,2,0),word=If(win,snapshot+delta,m.word),
                   readers=m.readers+bit(win))
            m.step(t,2,'read protected data')
    m.prove(c,
        rw_shared_impl=m.readers*m.writers==0,
        rw_writeLock_race=Implies(m.p1==2,m.readers==0),
        rw_tryWriteLock_race=Implies(m.p1==3,m.readers==0),
        rw_writeLock_id=Implies(m.p1==3,m.owner==2),
        rw_tryWriteLock_id=Implies(And(m.p1==3,m.p0!=0),m.owner==2),
        rw_readLock_race=Implies(m.p0==2,m.writers==0),
        rw_tryReadLock_race=Implies(m.p0==3,m.writers==0),
        rw_tryReadLock_unit=m.word==u*z.ZeroExt(56,m.readers),
        rw_readLock_unit=Implies(m.readers>0,(m.word&mask)==0),
        rw_decode_share=z.LShR(m.word,shift)==z.ZeroExt(56,m.readers),
        rw_decode_write=(m.word&mask)==z.ZeroExt(56,m.writers))
    return m
group(readwrite,False,True)('rw_shared_impl','lock:ReadWriteLock.init','WriteLock(readWriteLockImpl)','WriteLock(ReadWriteLockImpl(isFair: fair))','both handles share one exclusion domain')
for trial,r,w in [(True,'tryReadLock','tryWriteLock'),(False,'readLock','writeLock')]:
    add=group(readwrite,trial,True)
    add('rw_'+w+'_race',RW+w,'state.compareAndSwap(','unconditionalStore(','stale writer cannot displace reader')
    add('rw_'+w+'_id',RW+w,'writeOwner.store(currThread)','','successful writer publishes its identity')
    add('rw_'+r+'_race',RW+r,'state.compareAndSwap(','unconditionalStore(','reader losing to writer retries')
    group(readwrite,trial,False)('rw_'+r+'_unit',RW+r,'currState + SHARE_UNIT','currState + WRITE_UNIT','two reader claims use the shared field')
group(readwrite,True,False)('rw_decode_share',RW+'decodeShareCount','>> 32','>> 33','decoded readers agree with successful claims')
group(readwrite,False,True)('rw_decode_write',RW+'decodeWriteCount','0xFFFFFFFF','0xFFFFFFFE','writer is visible in packed low bits')

def read_release(c):
    f=c[RW+'readUnlock']
    u=bv(1<<Body(module('rw')[0]).number(r'SHARE_UNIT: UInt64 = 1 << (\d+)'),64)
    m=Machine(7,word=u*2,x=u*0,y=u*0,waiting=1,releases=0)
    for t,key in enumerate(['x','y']):
        old=m.v[key]
        m.step(t,0,'reader snapshot',**{key:m.word})
        win=m.word==old
        last=f.cmp('currState == SHARE_UNIT',old,u)
        delta=u if f.has('currState - SHARE_UNIT') else bv(1,64)
        m.step(t,1,'release CAS',go=pick(Or(win,not f.has('continue')),2,0),
               word=If(win,old-delta,m.word),releases=m.releases+bit(win),
               waiting=pick(And(win,last,f.has('writerSyncList.notifyOne()')),0,m.waiting))
    m.prove(c,
        rw_unlock_retry=Implies(And(m.p0==2,m.p1==2),m.word==0),
        rw_last_reader=(m.waiting==0)==(m.releases==2),
        rw_release_unit=m.word==u*(2-z.ZeroExt(56,m.releases)))
    return m
add=group(read_release)
add('rw_unlock_retry',RW+'readUnlock','continue','return','last two readers can both release')
add('rw_last_reader',RW+'readUnlock','currState == SHARE_UNIT','currState != SHARE_UNIT','writer wake occurs at last reader')
add('rw_release_unit',RW+'readUnlock','currState - SHARE_UNIT','currState - WRITE_UNIT','read release preserves zero write depth')
