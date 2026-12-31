"""ZGC cycle and handshake slices. Fixed registry, one driver, stable epoch per scan."""
from bmc import *

def pause(c):
    stop=c['zd:zStopMutators']
    begin=c['zd:zPauseBegin']
    end=c['zd:zResumeMutators']
    park=c['zm:zMutatorPark']
    resume=c['zm:zMutatorResume']
    poll=c['zm:zMutatorPoll']
    m=Machine(8,armed=0,carrier=0,safe=0,run=1,frame=0,scanning=0,done=0,stale=0)
    m.step(0,0,'arm pause',armed=int(stop.has('ZH_PAUSE_ARMED, 1u64')))
    m.step(0,1,'publish carrier pause',carrier=int(stop.has('ZH_CARRIER_PAUSE, 1u64')))
    observed=Or(m.safe==1,not stop.has('while (!handshakeObservedSafe(s))'),not begin.has('zStopMutators(h)'))
    m.step(0,2,'observe safe then flush',observed,scanning=1,stale=bit(m.frame==0))
    m.step(0,3,'finish pause and disarm',done=1,scanning=0,
           armed=int(not end.has('ZH_PAUSE_ARMED, 0u64')))
    m.step(0,4,'clear carrier and wake',carrier=int(not end.has('ZH_CARRIER_PAUSE, 0u64')))
    m.step(1,0,'poll armed',And(Or(m.armed==1,m.carrier==1),poll.has('zMutatorPark(m)')),
           run=0,frame=int(park.has('zSaveRegisters(')))
    m.step(1,1,'publish safe',safe=int(park.has('handshakeEnterSafe(')))
    m.step(1,2,'return to managed code',And(m.armed==0,m.carrier==0,resume.has('handshakeLeaveSafe(')),run=1,safe=0)
    m.prove(c,
        gc_observe=m.scanning*m.run==0,
        gc_flush=m.stale==0,
        gc_frame=Implies(m.scanning==1,m.frame==1),
        gc_enter=Or(m.enabled(),And(m.p0==5,m.p1==3)),
        gc_disarm=Implies(m.p0==5,m.armed==0),
        gc_carrier=Implies(m.p0==5,m.carrier==0))
    return m
add=group(pause)
add('gc_observe','zd:zStopMutators','while (!handshakeObservedSafe(s))','while (false)','collector never scans a running mutator')
add('gc_flush','zd:zPauseBegin','zStopMutators(h)','0u64','flush requires a parked snapshot')
add('gc_frame','zm:zMutatorPark','zSaveRegisters(','skipSave(','registers saved before collector scan')
add('gc_enter','zm:zMutatorPark','handshakeEnterSafe(','skipSafe(','no stuck driver after park')
add('gc_disarm','zd:zResumeMutators','ZH_PAUSE_ARMED, 0u64','ZH_PAUSE_ARMED, 1u64','pause flag cleared at exit')
add('gc_carrier','zd:zResumeMutators','ZH_CARRIER_PAUSE, 0u64','ZH_CARRIER_PAUSE, 1u64','carrier gate opens on resume')

def resume_race(c):
    r=c['zm:zMutatorResume']
    s=c['hs:handshakeLeaveSafe']
    m=Machine(7,armed=0,safe=1,managed=0,scan=0,epoch=0,watermark=0,stale=0)
    m.step(0,0,'arm',armed=1)
    m.step(0,1,'observe safe',m.safe==1,scan=1)
    m.step(0,2,'change epoch',epoch=2)
    m.step(0,3,'release',scan=0,armed=0)
    m.step(1,0,'wait disarmed',m.armed==0)
    m.step(1,1,'leave safe',safe=s.number(r'hstateInSafePtr\(s\), (\d+)'))
    ok=Or(m.armed==0,not r.has('ZH_PAUSE_ARMED) == 0u64 &&'))
    sync=And(m.epoch!=m.watermark,r.has('zProcessCarrier('))
    m.step(1,2,'fence and recheck',go=pick(ok,3,0),safe=pick(ok,m.safe,1),managed=bit(ok),
           watermark=pick(And(ok,sync),m.epoch,m.watermark),
           stale=bit(And(ok,m.epoch!=m.watermark,Not(sync))))
    m.prove(c,
        gc_resume_recheck=m.scan*m.managed==0,
        gc_resume_epoch=m.stale==0,
        gc_leave_safe=Implies(m.managed==1,m.safe==0))
    return m
add=group(resume_race)
add('gc_resume_recheck','zm:zMutatorResume','ZH_PAUSE_ARMED) == 0u64 &&','ZH_PAUSE_ARMED) != 0u64 ||','pause arriving during exit excludes managed code')
add('gc_resume_epoch','zm:zMutatorResume','zProcessCarrier(','skipProcess(','resume processes new epoch')
add('gc_leave_safe','hs:handshakeLeaveSafe','hstateInSafePtr(s), 0','hstateInSafePtr(s), 1','managed thread not marked safe')

def epoch(c,task):
    claim=c['zr:zClaimStack']
    scan=c['zr:zProcessTask' if task else 'zr:zProcessCarrier']
    start=c['zr:zStartStackEpoch']
    m=Machine(7,word=bv(0,64),epoch=bv(0,64),a=bv(0,64),b=bv(0,64),busy=0,claims=0,finished=0)
    delta=start.number(r'WATERMARK_EPOCH\), (\d+)u64')
    # Driver starts epoch and publishes job; two contenders claim same image.
    for t,k in enumerate(['a','b']):
        if t==0: m.step(0,0,'publish epoch',epoch=m.epoch+delta)
        old=m.v[k]
        m.step(t,1 if t==0 else 0,'read watermark',m.epoch!=0,go=2,**{k:m.word})
        done=claim.cmp('seen == epoch',old,m.epoch)
        odd=And((old&1)!=0,claim.has('(seen & 1u64) != 0u64'))
        win=And(Not(done),Not(odd),Or(m.word==old,not claim.has('atomicCasValU64(')))
        mask=claim.number(r'epoch \| (\d+)u64')
        m.step(t,2,'claim odd watermark',go=pick(win,3,pick(done,4,1 if t==0 else 0)),
               word=If(win,m.epoch|mask,m.word),claims=m.claims+bit(win),busy=m.busy+bit(win))
        release=scan.has('zStRel(task + TASK_WATERMARK, epoch)') if task else scan.has('zStRel(m + ZM_STACK_WATERMARK, epoch)')
        m.step(t,3,'finish scanning',word=m.epoch if release else m.word,
               busy=m.busy-1,finished=m.finished+1)
    m.prove(c,
        epoch_cas=m.busy<=1,
        epoch_busy=m.claims<=1,
        epoch_once=m.finished<=1,
        epoch_tag=Implies(m.busy==1,(m.word&1)==1),
        epoch_even=Implies(m.epoch!=0,m.epoch==2),
        epoch_carrier_done=Implies(m.finished==1,m.word==m.epoch),
        epoch_task_done=Implies(m.finished>0,(m.word&1)==0))
    return m
add=group(epoch,False)
add('epoch_cas','zr:zClaimStack','atomicCasValU64(','blindStore(','stale snapshot cannot claim an occupied carrier')
add('epoch_busy','zr:zClaimStack','(seen & 1u64) != 0u64','false','odd reservations exclude second scanner')
add('epoch_once','zr:zClaimStack','seen == epoch','seen > epoch','completed epoch is not rescanned')
add('epoch_tag','zr:zClaimStack','epoch | 1u64','epoch | 0u64','in-flight scan owns low tag bit')
add('epoch_even','zr:zStartStackEpoch','WATERMARK_EPOCH), 2u64','WATERMARK_EPOCH), 1u64','new generation reserves low bit for claims')
add('epoch_carrier_done','zr:zProcessCarrier','zStRel(m + ZM_STACK_WATERMARK, epoch)','','carrier completion clears busy tag')
group(epoch,True)('epoch_task_done','zr:zProcessTask','zStRel(task + TASK_WATERMARK, epoch)','','saved stack completion clears busy tag')

def handshake(c):
    leave=c['hs:handshakeLeaveSafe']
    slow=c['hs:handshakeLeaveSafeSlow']
    take=c['hs:handshakeTryProcess']
    m=Machine(7,safe=1,lock=0,managed=0,remote=0,pending=1)
    m.step(0,0,'observe safe',m.safe==1)
    m.step(0,1,'claim',lock=1)
    recheck=take.count('if (!handshakePossiblyCanProcess(s))')==2
    m.step(0,2,'validate after claim',remote=bit(Or(m.safe==1,not recheck)))
    m.step(0,3,'pop and unlock',remote=0,pending=1-m.remote,lock=0)
    m.step(1,0,'publish unsafe',safe=0)
    wait=And(m.pending==1,leave.has('handshakeLeaveSafeSlow(s)'),slow.has('rawMutexLock(lock)'))
    m.step(1,1,'serialize with remote',Or(Not(wait),m.lock==0),managed=1)
    m.prove(c,handshake_leave=m.managed*m.remote==0,handshake_recheck=Implies(m.p1==2,m.remote==0))
    return m
add=group(handshake)
add('handshake_leave','hs:handshakeLeaveSafe','handshakeLeaveSafeSlow(s)','','pending handshaker delays managed entry')
add('handshake_recheck','hs:handshakeTryProcess','if (!handshakePossiblyCanProcess(s)) { rawMutexUnlock','if (false) { rawMutexUnlock','remote revalidates safe status after claim')

def job(c):
    send=c['zd:zSignal']
    wait=c['zd:zAwaitChange']
    driver=c['zd:zRunWorkers']
    worker=c['zd:zWorkerMain']
    m=Machine(8,word=0,idle=0,flushed=0,joined=0,result=0,view=0)
    m.step(0,0,'dispatch job',word=1)
    m.step(0,1,'driver work')
    changed=wait.cmp('v == expected',m.word,1)
    m.step(0,2,'await acknowledgement',Or(Not(changed),not driver.has('zAwaitChange(')),
           joined=1,view=m.result if wait.has('atomicLoadAcquireU32(ptr)') else 0)
    m.step(1,0,'receive work',m.word!=0)
    m.step(1,1,'finish marking',flushed=int(worker.has('zFlushMarkStacks(')))
    m.step(1,2,'acknowledge',word=0 if worker.has('zSignal(w + ZW_JOB, 0u32)') else 1,
           result=m.flushed if send.has('atomicStoreReleaseU32') else 0)
    m.prove(c,
        gc_job_join=Implies(m.joined==1,m.p1==3),
        gc_job_flush=Implies(m.joined==1,m.flushed==1),
        gc_job_ack=Or(m.enabled(),And(m.p0==3,m.p1==3)),
        gc_job_release=Implies(m.joined==1,m.view==1))
    return m
add=group(job)
add('gc_job_join','zd:zRunWorkers','zAwaitChange(','skipWait(','worker finishes before driver returns')
add('gc_job_flush','zd:zWorkerMain','zFlushMarkStacks(','skipFlush(','worker publishes flushed mark stacks')
add('gc_job_ack','zd:zWorkerMain','zSignal(w + ZW_JOB, 0u32)','zSignal(w + ZW_JOB, 1u32)','worker clears job to let driver proceed')
add('gc_job_release','zd:zSignal','atomicStoreReleaseU32','atomicStoreRelaxedU32','job acknowledgement publishes result')

def pages(c):
    f=c['zd:zClaimPage']
    m=Machine(6,3,cursor=0,x=0,y=0,zp=0,mask=0,duplicate=0)
    for t,k in enumerate(['x','y','zp']):
        m.step(t,0,'claim page',cursor=m.cursor+f.number(r'ZH_CURSOR\), (\d+)u64'),**{k:m.cursor})
        flag=bv(1,8)<<m.v[k]
        m.step(t,1,'process page',mask=m.mask|flag,duplicate=m.duplicate|bit((m.mask&flag)!=0))
    m.check(m.duplicate==0,Implies(And(m.p0==2,m.p1==2,m.p2==2),m.mask==7))
    return m
group(pages)('gc_page_partition','zd:zClaimPage','ZH_CURSOR), 1u64','ZH_CURSOR), 0u64','driver and two helpers partition three pages')

def lifecycle(c):
    f=c['hs:handshakeOpExecuteOn']
    d=c['hs:targetSetGCDetached']
    r=c['hs:targetReattachNextIncarnation']
    m=Machine(5,inc=1,detached=0,expected=0,invoked=0,bad=0)
    m.step(0,0,'capture incarnation',expected=m.inc)
    # A lifecycle lock excludes detach/reattach while validating and invoking.
    valid=And(Or(m.detached==0,not f.has('!targetIsGCDetached(thread)')),
              Or(m.inc==m.expected,not f.has('targetGetIncarnation(thread) == expectedIncarnation')))
    m.step(0,1,'validate under lifecycle lock',invoked=bit(valid),bad=bit(And(valid,m.p1>0)))
    m.step(1,0,'detach',m.p0>0,detached=d.number(r'if \(detached\) \{ (\d+)u32'))
    m.step(1,1,'reattach',detached=0,inc=m.inc+r.number(r'RELAXED\) \+ (\d+)'))
    m.prove(c,hs_reattach=Implies(m.p1==2,m.inc!=m.expected),
            hs_detached=Implies(m.p1==1,m.detached==1),hs_target=m.bad==0,
            hs_incarnation=Implies(And(m.p1==2,m.p0==2),m.bad==0))
    return m
add=group(lifecycle)
add('hs_reattach','hs:targetReattachNextIncarnation','RELAXED) + 1','RELAXED) + 0','reattach invalidates saved generation')
add('hs_detached','hs:targetSetGCDetached','{ 1u32 }','{ 0u32 }','detach visible to concurrent claim')
add('hs_target','hs:handshakeOpExecuteOn','!targetIsGCDetached(thread)','true','detached carrier cannot execute old request')
add('hs_incarnation','hs:handshakeOpExecuteOn','targetGetIncarnation(thread) == expectedIncarnation','true','recycled carrier cannot execute stale request')
