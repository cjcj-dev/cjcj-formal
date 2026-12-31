"""Actor delivery, future publication, and an explicit client supervision protocol."""
from bmc import *
MB='mb:BoundedMailbox.'
PM='mb:BoundedPriorityMailbox.'
Q='aq:ArrayBlockingQueue.'
PQ='pq:ConcurrentPriorityQueue.'
SS='ss:SingleConsumerSemaphore.'
AC='ac:SequentialDispatcher.'
FU='fu:ActorFuture.'

def fifo(c):
    post=c[AC+'post']
    add=c[MB+'add']
    take=c[MB+'remove']
    a=c[Q+'tryAdd']
    r=c[Q+'tryClaimRemove']
    pop=c[Q+'tryRemove']
    # Each producer posts a distinct future once. Ghost log records message IDs
    # at successful allocation CAS; occupied but unpublished slots cannot be read.
    m=Machine(8,3,tail=0,head=0,s0=0,s1=0,log0=0,log1=0,slot0=0,slot1=0,
              accepted=0,returned=0,delivered=0,error=0)
    for t in [0,1]:
        msg=t+1
        key='s'+str(t)
        old=m.v[key]
        m.step(t,0,'read allocated',**{key:m.tail})
        sent=post.has('mailbox.add(') and add.has('queue.add(item)')
        cas=Or(old==m.tail,not a.has('allocated.compareAndSwap'))
        win=And(old<2,cas)
        m.step(t,1,'reserve ticket',go=pick(win,2,0),
               tail=pick(And(win,sent),old+a.number(r'roundIndex \+ (\d+)'),m.tail),
               accepted=m.accepted+bit(win),
               log0=pick(And(win,m.accepted==0),msg,m.log0),
               log1=pick(And(win,m.accepted==1),msg,m.log1))
        payload=msg if a.has('buffer[index] = element') and sent else 0
        m.step(t,2,'publish slot',slot0=pick(old==0,payload,m.slot0),
               slot1=pick(old==1,payload,m.slot1),returned=m.returned+1)
    for p in [0,1]:
        item=pick(m.head==0,m.slot0,m.slot1)
        expect=pick(m.delivered==0,m.log0,m.log1)
        ready=Or(item!=0,not r.has('STATE_BITS, READABLE'))
        guard=And(m.head<m.tail,ready)
        # Empty or pending reads can be retried by the loop.
        removed=take.has('return queue.tryRemove()') and pop.has('return Some(e)')
        m.step(2,p,'poll and claim readable head',go=pick(guard,p+1,p),
               head=m.head+bit(guard)*r.number(r'roundIndex \+ (\d+)'),delivered=m.delivered+bit(And(guard,removed)),
               error=m.error|bit(And(guard,Or(item!=expect,item==0))))
    m.prove(c,
        post_enqueue=m.tail==m.accepted,
        mailbox_payload=Implies(m.returned==2,m.slot0*m.slot1==2),
        mailbox_poll=Implies(m.p2==2,m.delivered==2),
        fifo_tail_cas=m.accepted<=m.tail,
        fifo_write=Implies(m.returned>0,Or(m.slot0!=0,m.slot1!=0)),
        fifo_head=m.head<=m.returned,
        fifo_pending=m.error==0,
        fifo_return=Implies(m.delivered==0,m.head==0))
    return m
add=group(fifo)
add('post_enqueue',AC+'post','mailbox.add((this, fut.execute), priority)','','each post reserves one ticket')
add('mailbox_payload',MB+'add','queue.add(item)','','completed producers publish both future identities')
add('mailbox_poll',MB+'remove','return queue.tryRemove()','return None','zero-time removal returns a claimed message')
add('fifo_tail_cas',Q+'tryAdd','allocated.compareAndSwap','blindStore','competing producers get distinct tickets')
add('fifo_write',Q+'tryAdd','buffer[index] = element','','occupied slots contain submitted values')
add('fifo_head',Q+'tryClaimRemove','roundIndex + 1','roundIndex + 2','one ticket retired per delivered message')
add('fifo_pending',Q+'tryClaimRemove','STATE_BITS, READABLE','STATE_BITS, WRITEABLE','unpublished head cannot be consumed')
add('fifo_return',Q+'tryRemove','return Some(e)','return None','copy delivers the reserved head')

def capacity(c):
    wait=c[Q+'add#0']
    full=c[Q+'isFull']
    release=c[Q+'releaseRemovedSlot']
    # Saturated capacity-one instance. A failed tryAdd waits, then retries.
    m=Machine(7,tail=1,head=0,free=0,blocked=0,posted=0,drop=0)
    full_now=full.cmp('allocated.load() >= reserved.load() + unsignedCapacity',m.tail,m.head+1)
    wait_loop=wait.has('while (!tryAdd(element))')
    m.step(0,0,'attempt add',m.blocked==0,go=pick(Or(m.free==1,not wait_loop),1,0),
           posted=m.free,tail=m.tail+m.free,drop=bit(And(m.free==0,not wait_loop)),
           blocked=bit(And(m.free==0,full_now)))
    m.step(0,1,'post returns')
    m.step(1,0,'claim only slot',head=1)
    m.step(1,1,'clear slot',free=int(release.has('writeableState(roundBit)')))
    m.step(1,2,'notify producer',blocked=0 if release.has('receiveMonitor.notify()') else m.blocked)
    m.prove(c,
        mailbox_backpressure=Implies(m.p0==2,And(m.posted==1,m.tail==2)),
        mailbox_recycle=Implies(m.p1==3,m.free==1),
        mailbox_resume=Or(m.enabled(),m.posted==1))
    return m
add=group(capacity)
add('mailbox_backpressure',Q+'add#0','while (!tryAdd(element))','if (!tryAdd(element))','full queue cannot acknowledge dropped post')
add('mailbox_recycle',Q+'releaseRemovedSlot','writeableState(roundBit)','readableState(roundBit)','released slot becomes writable')
add('mailbox_resume',Q+'releaseRemovedSlot','receiveMonitor.notify()','','blocked writer can resume after removal')

def priority(c,with_priority):
    f=c[(PQ if with_priority else MB)+'add']
    top=c.const('pq' if with_priority else 'mb','DEFAULT_NUM_OF_PRIORITIES' if with_priority else 'MAX_MAILBOX_PRIORITY')
    m=Machine(6,count=0,error=0,ok=0)
    for t,values in enumerate([[0,1],[top+1,top]]):
        for p,value in enumerate(values):
            v=bv(value,8)
            low=f.cmp('priority <= 0',v,0)
            high=f.cmp('priority > '+('numOfPriorities' if with_priority else 'MAX_MAILBOX_PRIORITY'),v,top)
            accepted=Not(Or(low,high))
            m.step(t,p,'post priority '+str(value),count=m.count+bit(accepted),
                   error=m.error|bit(And(accepted,p==0)),ok=m.ok+bit(And(accepted,p==1)))
    m.check(Implies(And(m.p0==2,m.p1==2),m.ok==2))
    return m
group(priority,True)('priority_max',PQ+'add','priority > numOfPriorities','priority >= numOfPriorities','highest legal priority is accepted')

def lanes(c):
    put=c[PQ+'add']
    get=c[PQ+'remove']
    wrapper=c[PM+'add']
    m=Machine(8,3,low=0,high=0,signals=0,credit=0,done=0,selected=0,candidate=0,offered=0)
    for t in [0,1]:
        idx=(t+1 if wrapper.has('queue.add(item, priority)') else 1)-put.number(r'priority - (\d+)')
        m.step(t,0,'publish in lane',low=m.low+int(idx==0),high=m.high+int(idx==1))
        m.step(t,1,'signal',signals=m.signals+int(put.has('semaphore.signal()')))
    waits=get.has('!semaphore.wait(timeout)')
    m.step(2,0,'invoke remove')
    m.step(2,1,'reserve signal',Or(m.signals>0,not waits),credit=1)
    m.step(2,2,'scan low lane',candidate=bit(m.low>0))
    choose_high=And(m.high>0,Or(m.candidate==0,not get.has('index = i break')))
    m.step(2,3,'scan high and remove',low=m.low-bit(And(m.candidate==1,Not(choose_high))),
           high=m.high-bit(choose_high),done=1,selected=pick(choose_high,2,m.candidate),
           offered=m.high)
    m.prove(c,
        priority_forward=m.low<=1,
        priority_index=Implies(And(m.p0==2,m.p1==2),m.low+m.high+m.done==2),
        priority_signal=Implies(And(m.p0==2,m.p1==2),m.signals==2),
        priority_wait=m.credit<=m.signals,
        priority_selection=Implies(m.offered>0,m.selected==2))
    return m
add=group(lanes)
add('priority_forward',PM+'add','queue.add(item, priority)','queue.add(item, 1)','two distinct priorities reach separate lanes')
add('priority_index',PQ+'add','priority - 1','priority - 0','one-based priorities map to zero-based lanes')
add('priority_signal',PQ+'add','semaphore.signal()','','completed enqueues create matching credits')
add('priority_wait',PQ+'remove','!semaphore.wait(timeout)','false','removal must reserve an existing credit')
add('priority_selection',PQ+'remove','index = i','index = i break','last populated lane wins a two-lane scan')

def credits(c):
    s=c[SS+'signal']
    w=c[SS+'wait']
    m=Machine(7,count=0,posts=0,takes=0,sleep=0,prior=0)
    m.step(0,0,'increment',prior=m.count,count=m.count+s.number(r'fetchAdd\((\d+)'),posts=1)
    m.step(0,1,'notify',sleep=pick(s.cmp('n == 0',m.prior,0),0,m.sleep))
    for p in [0,1]:
        fast=w.cmp('n > 0',m.count,0)
        m.step(1,p,'wait or take',m.sleep==0,go=pick(fast,p+1,p),sleep=bit(Not(fast)),
               takes=m.takes+bit(fast),count=m.count-bit(fast)*w.number(r'fetchSub\((\d+)'))
    m.prove(c,
        credit_wake=Implies(m.p0==2,Not(And(m.sleep==1,m.count>0))),
        credit_increment=m.count+m.takes==m.posts,
        credit_debit=m.takes<=m.posts)
    return m
add=group(credits)
add('credit_wake',SS+'signal','n == 0','n == 1','first credit excludes stranded consumer')
add('credit_increment',SS+'signal','fetchAdd(1)','fetchAdd(2)','one signal creates one credit')
add('credit_debit',SS+'wait','fetchSub(1)','fetchSub(0)','consumer cannot reuse a credit')

def future(c,method,outcome):
    f=c[FU+'execute']
    g=c[FU+method]
    m=Machine(7,3,data=0,ready=0,visible=0,sleep=0,bad=0)
    result=outcome if f.has(['','Okay(closure())','Exc(e)','Err(e)'][outcome]) else 0
    first=f.before('this.result = outcome','isReady.store(true)')
    m.step(0,0,'execute outside lock',data=result if first else 0)
    m.step(0,1,'publish ready',ready=1,visible=m.data)
    m.step(0,2,'broadcast',sleep=0 if f.has('cond.notifyAll()') else m.sleep,data=result)
    for t in [1,2]:
        fast=m.ready==1 if g.startswith('if (isReady.load())') else m.ready==0
        m.step(t,0,'poll ready',go=pick(fast,2,1),bad=m.bad|bit(And(fast,m.visible!=outcome)))
        if method=='get#0':
            m.step(t,1,'locked recheck',And(m.sleep==0,m.p0!=1,m.p0!=2),
                   go=pick(m.ready==1,2,1),sleep=bit(m.ready==0))
        else:
            m.step(t,1,'empty or expired',go=3)
    m.prove(c,
        future_success=Implies(And(m.ready==1,m.p1==2),m.visible==1),
        future_exception=Implies(And(m.ready==1,m.p2==2),m.visible==2),
        future_error=Implies(And(m.p1==2,m.p2==2),m.visible==3),
        future_order=Implies(m.ready==1,m.visible==1),
        future_broadcast=Implies(m.p0==3,m.sleep==0),
        future_read_get_0=Implies(Or(m.p1==2,m.p2==2),m.ready==1),
        future_read_tryGet=Implies(m.p1==2,m.bad==0))
    return m
for i,variant in enumerate(['Okay(closure())','Exc(e)','Err(e)'],1):
    group(future,'get#0',i)('future_'+['','success','exception','error'][i],FU+'execute',variant,'Pending','ready publishes '+variant+' to both readers')
group(future,'get#0',1)('future_broadcast',FU+'execute','cond.notifyAll()','','blocking readers cannot sleep past completion')
group(future,'tryGet',1)('future_order',FU+'execute','this.result = outcome isReady.store(true)','isReady.store(true) this.result = outcome','ready never exposes Pending')
for method in ['get#0','tryGet']:
    group(future,method,1)('future_read_'+method.replace('#','_'),FU+method,'if (isReady.load())','if (!isReady.load())','fast read cannot consume a pending outcome')

def turns(c,supervised):
    loop=c[AC+'startActorLoop']
    init=c[AC+'init']
    post=c[AC+'post']
    ex=c[FU+'execute']
    m=Machine(8,3,queued=1,active=0,completed=0,failed=0,gen=0,stopped=0)
    # One existing turn, then an ordinary post or a supervisor-provided retry.
    m.step(0,0,'take first',m.queued>0,active=m.active+1,queued=m.queued-1)
    m.step(0,1,'finish failed turn',active=m.active-1,completed=1,
           failed=int(ex.has('Exc(e)')),stopped=int(not loop.has('while (true)')))
    m.step(1,0,'invoke supervisor' if supervised else 'request post')
    m.step(1,1,'observe failure' if supervised else 'create future',m.failed==1 if supervised else True)
    m.step(1,2,'post replacement' if supervised else 'post next',
           queued=m.queued+int(post.has('mailbox.add(')),gen=int(supervised))
    # T2 denotes a candidate second dispatcher. Only a duplicate loop can run it.
    m.step(2,0,'check dispatcher configuration')
    for t,p in [(0,2),(2,1)]:
        m.step(t,p,'enter next turn',And(m.queued>0,m.stopped==0,
               t==0 or init.count('startActorLoop(mailbox)')>1),
               queued=m.queued-1,active=m.active+1)
        m.step(t,p+1,'finish next',active=m.active-1,completed=m.completed+1)
    m.prove(c,
        single_active_turn=m.active<=1,
        turn_continue=Implies(And(m.p0==2,m.p1==3,m.p2==1),m.enabled()),
        supervisor_observe=Implies(m.p0==2,m.failed==1),
        supervisor_repost=Implies(And(m.p0==2,m.p1==3),And(m.queued==1,m.gen==1,m.completed==1)))
    return m
add=group(turns,False)
add('single_active_turn',AC+'init','startActorLoop(mailbox)','startActorLoop(mailbox) startActorLoop(mailbox)','concurrent post cannot create overlapping turns')
add('turn_continue',AC+'startActorLoop','while (true)','if (true)','dispatcher remains live after a failed turn')
add=group(turns,True)
add('supervisor_observe',FU+'execute','Exc(e)','Pending','client supervisor receives failed outcome')
add('supervisor_repost',AC+'post','mailbox.add((this, fut.execute), priority)','','client retry queues a fresh generation')
