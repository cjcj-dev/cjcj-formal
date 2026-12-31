"""rt_sync and scheduler park/unpark paths. Compare-and-park is atomic."""
from bmc import *

def futex(c):
    post=c['sh:futexSemPost']
    wait=c['sh:futexSemWait']
    sleeping=c.const('sh','SEM_SLEEPING')
    zero=bv(0,32)
    m=Machine(8,word=zero,old=zero,w=zero,asleep=0,taken=0)
    m.step(0,0,'load worker token',m.asleep==0,w=m.word)
    cas=Or(m.w==m.word,not wait.has('memCasU32(p, 0u32, SEM_SLEEPING)'))
    consume=And(m.w!=0,m.w!=sleeping)
    parked=If(m.w==0,bv(sleeping,32),m.word)
    m.step(0,1,'claim token or mark sleeping',go=pick(cas,pick(consume,3,2),0),
           word=If(cas,If(consume,m.w-wait.number(r'cur - (\d+)u32'),parked),m.word),
           taken=bit(And(cas,consume)))
    expected=wait.has('sysFutexWaitRelNanos(semAddr, SEM_SLEEPING,')
    m.step(0,2,'compare and park',go=0,asleep=bit(Or(m.word==sleeping,not expected)))
    m.step(1,0,'poster load',old=m.word)
    won=m.old==m.word
    nxt=If(m.old==sleeping,bv(post.number(r'SEM_SLEEPING\) \{ (\d+)u32'),32),m.old+1)
    m.step(1,1,'post CAS',go=pick(won,2,0),word=If(won,nxt,m.word))
    m.step(1,2,'wake sleeping carrier',asleep=pick(And(m.old==sleeping,post.has('sysFutexWakeAddr')),0,m.asleep))
    tokens=If(m.word==sleeping,zero,m.word)
    m.prove(c,
        parker_publish=Implies(And(m.p1>=2,m.taken==0),tokens==1),
        parker_wake=Implies(m.p1==3,m.asleep==0),
        parker_cas=tokens+z.ZeroExt(24,m.taken)==z.ZeroExt(24,bit(m.p1>=2)),
        parker_compare=Or(m.enabled(),m.taken==1),
        parker_consume=Implies(m.taken==1,tokens==0))
    return m
add=group(futex)
add('parker_publish','sh:futexSemPost','{ 1u32 }','{ 0u32 }','post replaces sleep marker with a credit')
add('parker_wake','sh:futexSemPost','sysFutexWakeAddr','skipWake','finished post leaves no sleeping recipient')
add('parker_cas','sh:futexSemWait','memCasU32(p, 0u32, SEM_SLEEPING)','blindStore(p, SEM_SLEEPING)','sleep transition cannot erase a racing post')
add('parker_compare','sh:futexSemWait','semAddr, SEM_SLEEPING,','semAddr, 1u32,','post before park prevents sleeping')
add('parker_consume','sh:futexSemWait','cur - 1u32','cur - 0u32','one wait spends exactly one post')

def native_sem(c):
    f=c['sy:semTryDec']
    m=Machine(6,word=bv(1,32),x=bv(0,32),y=bv(0,32),takes=0)
    for t,k in enumerate(['x','y']):
        m.step(t,0,'sem load',**{k:m.word})
        old=m.v[k]
        ok=And(z.UGT(old,0),Or(old==m.word,not f.has('prev == cur')))
        m.step(t,1,'decrement',go=pick(Or(old==0,ok),2,1),
               takes=m.takes+bit(ok),word=If(And(old==m.word,old!=0),old-f.number(r'cur - (\d+)u32'),m.word),
               **{k:m.word if f.has('cur = prev') else old})
    m.prove(c,
        native_sem_cas=m.takes<=1,
        native_sem_unit=m.word+z.ZeroExt(24,m.takes)==1)
    return m
add=group(native_sem)
add('native_sem_cas','sy:semTryDec','prev == cur','true','failed CAS grants no permit')
add('native_sem_unit','sy:semTryDec','cur - 1u32','cur - 2u32','successful wait consumes one permit')

def sempark(c):
    a=c['sy:semAcquireImpl']
    r=c['sy:semRelease']
    g=c['sy:sequenceChanged']
    park=c['sy:parkOnSequence']
    m=Machine(7,count=0,registered=0,asleep=0,taken=0)
    m.step(0,0,'fast path miss',m.count==0)
    m.step(0,1,'register',registered=int(a.has('atomicFetchAddU32(wPtr,')))
    m.step(0,2,'recheck token',go=pick(m.count==1,4,3),taken=m.count,count=0)
    changed=And(park.has('= sequenceChanged'),g.has('value == UInt32'),m.count!=0)
    m.step(0,3,'park callback',asleep=bit(Not(changed)),go=pick(changed,2,5))
    m.step(1,0,'release',count=m.count+r.number(r'atomicFetchAddU32\(semPtr, (\d+)u32'))
    m.step(1,1,'wake registered waiter',asleep=pick(And(m.registered>0,r.has('wakeSequence(')),0,m.asleep))
    m.prove(c,
        sem_park_registered=Implies(m.asleep==1,m.registered==1),
        sem_park_release=Implies(m.p1==2,m.asleep==0),
        sem_park_callback=Implies(And(m.asleep==1,m.p1==2),m.count==0),
        sem_park_expected=Implies(And(m.p1==2,m.taken==0,m.p0==5),m.asleep==0))
    return m
add=group(sempark)
add('sem_park_registered','sy:semAcquireImpl','atomicFetchAddU32(wPtr,','skipRegistration(wPtr,','registered sleeper is counted by release')
add('sem_park_release','sy:semRelease','wakeSequence(semPtr, false)','','release wakes parked worker')
add('sem_park_callback','sy:parkOnSequence','= sequenceChanged','= alwaysSleep','late parker observes changed token')
add('sem_park_expected','sy:sequenceChanged','value == UInt32','value != UInt32','sequence mismatch cancels pending sleep')

def future_wait(c):
    w=c['sy:syncFutureWait']
    n=c['sy:syncFutureNotifyAll']
    m=Machine(8,ready=0,qinit=0,seq=0,snap=0,registered=0,asleep=0)
    m.step(0,0,'publish queue',qinit=int(w.has('CJ_FUTURE_OFF_WQ_INIT), 1u32')))
    m.step(0,1,'loop guard',go=pick(m.ready==1,6,2))
    m.step(0,2,'snapshot',snap=m.seq)
    late=And(m.ready==1,w.has('if (syncFutureIsComplete(futureAddr))'))
    m.step(0,3,'recheck',go=pick(late,6,4))
    m.step(0,4,'register and compare-park',registered=1,asleep=bit(m.snap==m.seq))
    m.step(1,0,'complete',ready=1)
    m.step(1,1,'inspect queue and advance',go=pick(m.qinit==1,2,3),
           seq=m.seq+m.qinit*n.number(r'atomicFetchAddU32\(seqPtr, (\d+)u32'))
    m.step(1,2,'wake all',asleep=pick(And(m.registered!=0,n.has('wakeSequence(seqPtr, true)')),0,m.asleep))
    m.prove(c,
        future_queue_init=Implies(m.asleep==1,m.qinit==1),
        future_recheck=Implies(And(m.ready==1,m.snap==1),m.asleep==0),
        future_sequence=Implies(And(m.p1==3,m.asleep==1),m.seq!=m.snap),
        future_unpark=Implies(m.p1==3,m.asleep==0))
    return m
add=group(future_wait)
add('future_queue_init','sy:syncFutureWait','CJ_FUTURE_OFF_WQ_INIT), 1u32','CJ_FUTURE_OFF_WQ_INIT), 0u32','queue published before waiting')
add('future_recheck','sy:syncFutureWait','if (syncFutureIsComplete(futureAddr))','if (false)','completion before snapshot excludes sleep')
add('future_sequence','sy:syncFutureNotifyAll','seqPtr, 1u32','seqPtr, 0u32','pre-park completion changes expected word')
add('future_unpark','sy:syncFutureNotifyAll','wakeSequence(seqPtr, true)','','completion reaches sleeping future client')

def condition(c):
    w=c['sy:condWaitOnNode']
    n=c['sy:condNotifyNode']
    m=Machine(7,depth=2,saved=0,seq=0,snap=0,waiting=0,asleep=0)
    m.step(0,0,'snapshot and register',snap=m.seq,saved=m.depth,
           waiting=int(w.has('atomicFetchAddU32(wPtr,')))
    m.step(0,1,'fully unlock',depth=0 if w.has('syncMutexUnlockCount(mutexAddr, savedCount)') else 1)
    m.step(0,2,'compare and wait',asleep=bit(m.seq==m.snap))
    m.step(0,3,'reacquire',And(m.depth==0,m.asleep==0),
           depth=m.saved if w.has('syncMutexLockCount(mutexAddr, savedCount)') else 1)
    m.step(1,0,'take mutex',m.depth==0,depth=1)
    m.step(1,1,'increment sequence',seq=m.seq+n.number(r'atomicFetchAddU32\(seqPtr, (\d+)u32'))
    m.step(1,2,'notify and unlock',depth=0,asleep=pick(And(m.waiting>0,n.has('wakeSequence(seqPtr, false)')),0,m.asleep))
    m.prove(c,
        condition_reentrant=Implies(m.p0==4,m.depth==2),
        condition_register=Implies(m.asleep==1,m.waiting==1),
        condition_sequence=Implies(m.p1==3,m.seq!=m.snap),
        condition_wake=Or(m.enabled(),And(m.p0==4,m.p1==3)))
    return m
add=group(condition)
add('condition_reentrant','sy:condWaitOnNode','syncMutexLockCount(mutexAddr, savedCount)','syncMutexLockCount(mutexAddr, 1u64)','reacquisition restores recursive depth')
add('condition_register','sy:condWaitOnNode','atomicFetchAddU32(wPtr,','skipRegistration(wPtr,','notifier sees a sleeping waiter')
add('condition_sequence','sy:condNotifyNode','seqPtr, 1u32','seqPtr, 0u32','unlock-to-park race observes sequence change')
add('condition_wake','sy:condNotifyNode','wakeSequence(seqPtr, false)','','notify-one prevents indefinite park')

def spin(c):
    a=c['ap:rawMutexTryLock']
    u=c['ap:rawMutexUnlock']
    m=Machine(8,state=0,inside=0,data=0,pub=0,stale=0)
    for t in range(2):
        m.step(t,0,'poll',m.state==0)
        win=Or(m.state==0,not a.has('memAtomicCasBoolU32'))
        m.step(t,1,'CAS',go=pick(win,2,0),state=1,inside=m.inside+bit(win),
               stale=m.stale|bit(And(win,m.pub!=m.data)))
        m.step(t,2,'write under lock',data=t+1)
        m.step(t,3,'unlock',state=u.number(r'statePtr, (\d+)u32'),
               pub=m.data if u.has('MEMORY_ORDER_RELEASE') else m.pub,inside=m.inside-1)
    m.prove(c,
        spin_exclusion=m.inside<=1,
        spin_visibility=m.stale==0,
        spin_progress=Or(m.enabled(),And(m.p0==4,m.p1==4)))
    return m
add=group(spin)
add('spin_exclusion','ap:rawMutexTryLock','memAtomicCasBoolU32','blindStore','poll does not substitute for CAS')
add('spin_visibility','ap:rawMutexUnlock','MEMORY_ORDER_RELEASE','MEMORY_ORDER_RELAXED','new owner sees previous write')
add('spin_progress','ap:rawMutexUnlock','statePtr, 0u32','statePtr, 1u32','contender can progress after unlock')

def nested(c):
    b=c['sr:syncGcPauseBegin']
    e=c['sr:syncGcPauseEnd']
    l=c['sr:syncLeaveSaferegion']
    m=Machine(7,3,depth=0,active=0,sleep=0,resumed=0)
    for t in range(2):
        m.step(t,0,'begin pause',depth=m.depth+b.number(r'PAUSE\), (\d+)u32'),active=m.active+1)
        m.step(t,1,'end pause',depth=m.depth-e.number(r'pausePtr, (\d+)u32'),active=m.active-1,
               sleep=pick(And(m.depth==1,e.has('osAddrWakeAll32')),0,m.sleep))
    m.step(2,0,'leave safe',m.depth>0)
    allowed=Or(m.depth==0,not l.has('if (pauseVal == 0u32)'))
    m.step(2,1,'pause gate',m.sleep==0,sleep=bit(Not(allowed)),go=pick(allowed,2,1),resumed=bit(And(allowed,m.active>0)))
    m.prove(c,
        gc_pause_depth=Implies(And(m.p0==1,m.p1==1),m.depth==2),
        gc_pause_end=Implies(And(m.p0==2,m.p1==2),m.depth==0),
        gc_pause_wake=Implies(m.active==0,m.sleep==0),
        gc_pause_gate=m.resumed==0)
    return m
add=group(nested)
add('gc_pause_depth','sr:syncGcPauseBegin','PAUSE), 1u32','PAUSE), 2u32','nested pause count tracks live collectors')
add('gc_pause_end','sr:syncGcPauseEnd','pausePtr, 1u32','pausePtr, 0u32','each end consumes exactly one pause')
add('gc_pause_wake','sr:syncGcPauseEnd','osAddrWakeAll32','skipWake','last release wakes blocked carrier')
add('gc_pause_gate','sr:syncLeaveSaferegion','if (pauseVal == 0u32)','if (true)','no managed resume under active pause')
