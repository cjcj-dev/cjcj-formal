"""Chase-Lev, startup/exit and the scheduler's per-worker futex token."""
from bmc import *

def pop_steal(c,size):
    p=c['dq:popBottom']
    s=c['dq:stealTop']
    m=Machine(7,bot=size,top=0,b=0,t=0,other=0,limit=0,pop=0,stolen=0)
    # Slots contain their index+1. The speculative bottom is observable.
    m.step(0,0,'decrement bottom',b=m.bot-1,bot=m.bot-1)
    m.step(0,1,'fence and read top',t=m.top)
    inside=p.cmp('t <= b',m.t,m.b)
    many=Body(p.split('let item =')[1]).cmp('t < b',m.t,m.b)
    race=And(inside,Not(many))
    won=And(race,m.top==m.t)
    ok=And(inside,Or(many,won,not p.has('if (won)')))
    m.step(0,2,'last-item CAS or fast pop',pop=pick(ok,m.b+1,0),
           top=pick(won,m.t+p.number(r'topPtr, t, t \+ (\d+)'),m.top))
    m.step(0,3,'restore on singleton or empty',bot=pick(And(inside,many),m.bot,m.b+1))
    m.step(1,0,'read top',other=m.top)
    m.step(1,1,'fence and read bottom',limit=m.bot)
    valid=Not(s.cmp('t >= b',m.other,m.limit))
    steal=And(valid,m.top==m.other)
    m.step(1,2,'steal CAS',top=pick(steal,m.other+s.number(r'topPtr, t, t \+ (\d+)'),m.top),
           stolen=pick(steal,m.other+1,0))
    m.prove(c,
        deque_last_race=Or(m.pop==0,m.pop!=m.stolen),
        deque_loser=Implies(m.stolen>0,m.pop==0),
        deque_restore=Implies(m.p0==4,m.top<=m.bot),
        deque_empty=Implies(And(m.p0>=1,m.p1==3,m.stolen!=0),m.limit>m.other),
        deque_lifo=Implies(And(m.p0==4,m.p1==0),And(m.top==0,m.pop==size)),
        deque_fifo=Implies(And(m.p1==3,m.p0==0),And(m.top==1,m.stolen==1)))
    return m
add=group(pop_steal,1)
add('deque_last_race','dq:popBottom','t < b','t <= b','singleton has at most one winner')
add('deque_loser','dq:popBottom','if (won)','if (true)','losing owner does not report stolen item')
add('deque_restore','dq:popBottom','t + 1','t + 2','post-race extent equals unclaimed count')
add('deque_empty','dq:stealTop','t >= b','t > b','speculative bottom hides removed item')
group(pop_steal,2)('deque_lifo','dq:popBottom','t < b','t > b','two-item race preserves remaining extent')
group(pop_steal,2)('deque_fifo','dq:stealTop','t + 1','t + 2','steal advances one ticket even during pop')

def reuse(c):
    p=c['dq:pushBottom']
    s=c['dq:stealTop']
    m=Machine(8,3,top=0,bot=1,x=0,y=0,a=0,b=0,slot=1,dup=0,replaced=0)
    # One-slot ring. A suspended thief can retain both ticket and old value.
    for t,key,item in [(0,'x','a'),(1,'y','b')]:
        snap=m.v[key]
        m.step(t,0,'save top',**{key:m.top})
        m.step(t,1,'read ring slot',snap<m.bot,**{item:m.slot})
        cas=Or(m.top==snap,not s.has('atomicCasBoolI64('))
        m.step(t,2,'commit or abort',top=pick(cas,snap+1,m.top),
               dup=m.dup|bit(And(cas,Or(m.v[item]!=snap+1,snap!=m.top))))
    full=p.cmp('b - t >= Int64(ring.capacity)',m.bot-m.top,1)
    m.step(2,0,'check capacity',Not(full),replaced=bit(m.top==0))
    m.step(2,1,'reuse physical slot',slot=2,bot=m.bot+p.number(r'b \+ (\d+)'))
    m.prove(c,
        deque_aba=m.dup==0,
        deque_full=m.replaced==0,
        deque_push_extent=m.bot-m.top<=1)
    return m
add=group(reuse)
add('deque_aba','dq:stealTop','atomicCasBoolI64(','blindStore(','slot reuse cannot validate a stale ticket')
add('deque_full','dq:pushBottom','b - t >=','b - t >','a full ring cannot overwrite a live slot')
add('deque_push_extent','dq:pushBottom','b + 1','b + 2','reused ring stays within capacity')

def publish(c):
    f=c['dq:pushBottom']
    g=c['dq:stealTop']
    m=Machine(6,slot=0,tail=0,pub=0,seen=0,visible=0,read=0)
    first=f.before('atomicStoreU64(slot','atomicStoreI64(botPtr')
    release=f.has('b + 1, MEMORY_ORDER_RELEASE')
    acquire=g.has('atomicLoadI64(botPtr, MEMORY_ORDER_ACQUIRE)')
    m.step(0,0,'write slot',slot=int(first))
    m.step(0,1,'advance bottom',tail=1,pub=m.slot if release else 0)
    m.step(1,0,'sample top')
    m.step(1,1,'sample bottom',seen=m.tail,visible=m.pub if acquire else 0)
    m.step(1,2,'steal payload',m.seen==1,read=m.visible)
    m.prove(c,deque_release=Implies(m.seen==1,m.pub==1),deque_acquire=Implies(m.p1==3,m.read==1))
    m.cover=[m.p1==3]
    return m
group(publish)('deque_release','dq:pushBottom','b + 1, MEMORY_ORDER_RELEASE','b + 1, MEMORY_ORDER_RELAXED','bottom publishes payload')
group(publish)('deque_acquire','dq:stealTop','botPtr, MEMORY_ORDER_ACQUIRE','botPtr, MEMORY_ORDER_RELAXED','thief imports published slot')

def resize(c):
    grow=c['dq:dequeGrowWithDesc']
    put=c['dq:dequeStoreRingRelease']
    get=c['dq:dequeLoadRingAcquire']
    s=c['dq:stealTop']
    m=Machine(7,copied=0,desc=0,ptr=0,view=0,tail=0,limit=0,old=0,ring=0,imported=0)
    m.step(0,0,'copy old prefix',copied=int(grow.has('while (idx < b)')))
    m.step(0,1,'initialize descriptor',desc=m.copied if grow.has('newRingDesc.write(nextDesc)') else 0)
    m.step(0,2,'publish pointer',ptr=int(grow.has('dequeStoreRingRelease(')),
           view=m.desc if put.has('MEMORY_ORDER_RELEASE') else 0)
    m.step(0,3,'post-grow push',tail=1)
    m.step(1,0,'thief takes top snapshot',old=m.ptr)
    m.step(1,1,'acquire bottom',limit=m.tail)
    after=s.before('atomicLoadI64(botPtr','dequeLoadRingAcquire(dq)')
    seen=m.ptr if after else m.old
    m.step(1,2,'read descriptor',ring=seen,imported=m.view if get.has('MEMORY_ORDER_ACQUIRE') else 0)
    m.prove(c,grow_copy=Implies(m.ring==1,m.copied==1),
            grow_pointer=Implies(And(m.p1==3,m.limit==1),m.ring==1),
            grow_release=Implies(m.ring==1,m.view==1),
            grow_acquire=Implies(m.ring==1,m.imported==1))
    return m
add=group(resize)
add('grow_copy','dq:dequeGrowWithDesc','while (idx < b)','while (idx > b)','published ring includes copied live prefix')
add('grow_pointer','dq:dequeGrowWithDesc','dequeStoreRingRelease(dq, newRingDesc)','','new bottom implies new descriptor')
add('grow_release','dq:dequeStoreRingRelease','MEMORY_ORDER_RELEASE','MEMORY_ORDER_RELAXED','descriptor fields visible after publication')
add('grow_acquire','dq:dequeLoadRingAcquire','MEMORY_ORDER_ACQUIRE','MEMORY_ORDER_RELAXED','descriptor reader acquires copied slots')

def batch(c):
    f=c['dq:stealHalfBatch']
    m=Machine(6,top=0,bot=4,limit=0,nout=0)
    target=z.LShR(m.bot-m.top+1,1)
    m.step(0,0,'sample batch',limit=pick(f.cmp('target > maxOut',target,1),1,target))
    for p in [1,2,3]:
        m.step(0,p,'steal one',And(f.cmp('stolen < target',m.nout,m.limit),m.top<m.bot),
               top=m.top+1,nout=m.nout+1)
    for p in [0,1]:
        m.step(1,p,'owner pop',m.top<m.bot,bot=m.bot-1)
    m.check(m.nout<=1,m.top<=m.bot)
    return m
group(batch)('deque_batch_limit','dq:stealHalfBatch','target > maxOut','target < maxOut','owner interference cannot overrun output buffer')

def startup(c,nowait,fail):
    f=c['sh:schedLiveScheduleStart'+('NoWait' if nowait else '')]
    close=c['sh:closeAdmission']
    stop=c['sh:scheduleStopMode']
    idle,running,exiting,exited=[c.const('sh','SCHD_STATE_'+x) for x in ['INIT','RUNNING','EXITING','EXITED']]
    m=Machine(8,3,state=idle,lock=0,winners=0,monitor=0,closed=0,joined=0,bad=0)
    for t in [0,1]:
        m.step(t,0,'precheck',go=pick(m.state==idle,1,4))
        holds=not nowait and f.before('spinLockAddr(', 'memCasU32(')
        checks=f.has('memCasU32(u64ToU32Ptr(sch + SCH_OFF_STATE), SCHD_STATE_INIT, SCHD_STATE_RUNNING)')
        win=Or(m.state==idle,not checks)
        m.step(t,1,'INIT CAS',m.lock==0,go=pick(win,2,4),
               state=pick(win,running,m.state),lock=bit(And(win,holds)),
               winners=m.winners+bit(win),bad=m.bad|bit(And(win,m.closed==1)))
        failure=fail and t==0
        rollback=f.has('SCHD_STATE_RUNNING, SCHD_STATE_INIT)')
        m.step(t,2,'rollback' if failure else 'startup success',lock=0,
               state=pick(And(failure,rollback,m.state==running),idle,m.state),
               winners=m.winners-int(failure),monitor=m.monitor+int(not failure and not nowait))
    gate=close.startswith('spinLockAddr(') and not nowait
    m.step(2,0,'publish EXITING',Or(m.lock==0,not gate),closed=1,
           state=exiting if nowait or close.has('SCHD_STATE_EXITING') else m.state)
    m.step(2,1,'join monitor',joined=m.monitor if stop.has('SCHED_HOOK_PTHREAD_JOIN, g_schmonThreadId') else 0)
    m.step(2,2,'finish stop',state=exited if stop.has('SCHD_STATE_EXITED') else exiting)
    m.prove(c,
        scheduler_start_once=m.winners<=1,
        scheduler_stop_gate=m.bad==0,
        scheduler_monitor_join=Implies(m.p2==3,m.monitor==m.joined),
        scheduler_stop_lock=Implies(m.p2>=2,m.monitor==m.joined),
        scheduler_terminal=Implies(m.p2==3,m.state==exited),
        scheduler_nowait_cas=And(m.winners<=1,m.bad==0),
        scheduler_failed_create=Implies(And(m.state==running,m.closed==0),m.winners==1))
    return m
add=group(startup,False,False)
add('scheduler_start_once','sh:schedLiveScheduleStart','memCasU32(','blindStore(','only one starter wins INIT')
add('scheduler_stop_gate','sh:closeAdmission','SCHD_STATE_EXITING','SCHD_STATE_INIT','stale starter cannot reopen admission')
add('scheduler_monitor_join','sh:scheduleStopMode','SCHED_HOOK_PTHREAD_JOIN','skipJoin','monitor creation precedes join')
add('scheduler_stop_lock','sh:closeAdmission','spinLockAddr(sch + SCH_IDLE_LOCK)','','stop cannot miss an in-flight monitor')
add('scheduler_terminal','sh:scheduleStopMode','SCHD_STATE_EXITED','SCHD_STATE_EXITING','completed stop is terminal')
group(startup,True,False)('scheduler_nowait_cas','sh:schedLiveScheduleStartNoWait','memCasU32(','blindStore(','non-default start cannot overwrite shutdown')
group(startup,False,True)('scheduler_failed_create','sh:schedLiveScheduleStart','SCHD_STATE_RUNNING, SCHD_STATE_INIT)','SCHD_STATE_RUNNING, SCHD_STATE_RUNNING)','failed creation rolls back before unlocking')

def admission(c):
    a=c['sh:admitDonation']
    b=c['sh:startLocked']
    d=c['sh:finishStart']
    close=c['sh:closeAdmission']
    m=Machine(6,live=1,starting=0,active=0,notified=0,bad=0)
    admit=Or(m.live==1,not a.has('if (live)'))
    m.step(0,0,'admit under idle lock',go=pick(admit,1,2),active=bit(admit),
           starting=bit(admit)*b.number(r'\+ (\d+)u32'),bad=bit(And(admit,m.live==0)))
    left=m.starting-d.number(r'- (\d+)u32')
    m.step(0,1,'finish binder',starting=left,active=0,
           notified=bit(And(left==0,m.live==0,d.has('notifyExitWaiters()'))))
    m.step(1,0,'close admission',live=0)
    m.step(1,1,'finish drain',Or(m.starting==0,not close.has('SCH_STARTING) != 0u32')))
    m.prove(c,
        donation_closed=Implies(m.p1==2,m.active==0),
        binder_charge=Implies(m.active==1,m.starting==1),
        binder_return=Implies(m.p0==2,m.starting==0),
        shutdown_drain=Implies(m.p1==2,m.active==0))
    return m
add=group(admission)
add('donation_closed','sh:admitDonation','if (live)','if (true)','closed scheduler rejects donation')
add('binder_charge','sh:startLocked','+ 1u32','+ 2u32','each admitted binder is counted once')
add('binder_return','sh:finishStart','- 1u32','- 0u32','finished binder discharges its count')
add('shutdown_drain','sh:closeAdmission','SCH_STARTING) != 0u32','SCH_STARTING) == 0u32','shutdown drains outstanding starts')

def ui_stop(c):
    f=c['sh:schedLiveStopSubScheduler']
    start=c['sh:schedLiveScheduleStart']
    idle,run,closing,closed=[c.const('sh','SCHD_STATE_'+x) for x in ('INIT','RUNNING','EXITING','EXITED')]
    m=Machine(8,3,st=idle,x=0,y=0,claim=0,joins=0,started=0,bad=0)
    m.step(0,0,'start precheck',m.st==idle)
    won=Or(m.st==idle,not start.has('memCasU32(u64ToU32Ptr(sch + SCH_OFF_STATE), SCHD_STATE_INIT'))
    m.step(0,1,'start CAS',started=bit(won),st=pick(won,run,m.st),bad=bit(And(won,m.claim>0)))
    for t,key in [(1,'x'),(2,'y')]:
        old=m.v[key]
        m.step(t,0,'stop snapshot',**{key:m.st})
        valid=And(Or(old!=closing,not f.has('before == SCHD_STATE_EXITING')),
                  Or(old!=closed,not f.has('before == SCHD_STATE_EXITED')))
        success=And(valid,Or(old==m.st,not f.has('memCasU32(state, before, SCHD_STATE_EXITING)')))
        m.step(t,1,'claim shutdown',go=pick(success,2,3),st=pick(success,closing,m.st),
               claim=m.claim+bit(success))
        m.step(t,2,'stop outside and join',joins=m.joins+1,st=closed)
    m.prove(c,ui_stop_cas=m.claim<=1,ui_stop_exit=m.joins<=1,
            ui_stop_final=Implies(m.joins>0,m.st==closed),ui_start_stop=m.bad==0)
    return m
add=group(ui_stop)
key='sh:schedLiveStopSubScheduler'
add('ui_stop_cas',key,'memCasU32(state, before, SCHD_STATE_EXITING)','blindStore(state, SCHD_STATE_EXITING)','one UI shutdown claim despite two stale loads')
add('ui_stop_exit',key,'before == SCHD_STATE_EXITING','false','EXITING excludes a duplicate join')
add('ui_stop_final',key,'before == SCHD_STATE_EXITED','false','EXITED cannot reopen to EXITING')
add('ui_start_stop','sh:schedLiveScheduleStart','memCasU32(','blindStore(','UI startup cannot overtake a successful stop')
