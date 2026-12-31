from lower import *
BIT=lambda i:bv(1,8)<<resize(i,8)
# --- owner popBottom against single-item stealTop, last-item CAS race ---
def deque(c):
    P=c['dq:popBottom']; S=c['dq:stealTop']
    two=sym('two',1)==1
    m=M(8,2,top=0,bot=pick(two,2,1),taken=0,dup=0,b=0,t=0,h=0,sb=0)
    A=lambda **e:F(c,'dq:popBottom',signed=True,**e)
    dec=A(atomicLoadI64=lambda *a:m.bot,botPtr=0,MEMORY_ORDER_RELAXED=0).let('b')
    f=A(t=m.t,b=m.b); fast=f.when('t < b' if P.has('if (t < b)') else 't <= b) { res.ok'); some=f.when('t <= b')
    take=lambda i:dict(taken=m.taken|BIT(i),dup=m.dup|(m.taken&BIT(i)))
    m.step(0,0,'pop: bottom--',bot=dec,b=dec); m.step(0,1,'pop: load top',t=m.top)
    m.step(0,2,'pop fast',And(some,fast),go=0,**take(m.b))
    win=m.top==m.t
    m.step(0,2,'pop last CAS',And(some,Not(fast)),go=pick(P.has('atomicStoreI64(botPtr, b + 1, MEMORY_ORDER_RELAXED) if (won)'),3,3),top=If(win,f.after('atomicCasBoolI64(topPtr, t, '),m.top),
           taken=If(win,m.taken|BIT(m.b),m.taken),dup=If(win,m.dup|(m.taken&BIT(m.b)),m.dup))
    m.step(0,2,'pop empty',Not(some),go=3)
    m.step(0,3,'pop: restore bottom',go=5,bot=f.after('atomicStoreI64(botPtr, ',1))
    m.step(1,0,'steal: load top',h=m.top); m.step(1,1,'steal: load bottom',sb=m.bot,go=pick(m.h<m.bot,2,0))
    w=Or(m.top==m.h,not S.has('atomicCasBoolI64'))
    m.step(1,2,'steal CAS',go=0,top=If(w,m.h+1,m.top),taken=If(w,m.taken|BIT(m.h),m.taken),dup=If(w,m.dup|(m.taken&BIT(m.h)),m.dup))
    m.prove(c,deque_last_unique=m.dup==0,deque_steal_unique=m.dup==0,deque_restore_bottom=Implies(m.p0==5,m.bot>=m.top),deque_reserve_first=m.dup==0,deque_pop_commits_top=m.top<=2)
    return m
add=group(deque); k='dq:popBottom'
add('deque_last_unique',k,'if (t < b) { res.ok','if (t <= b) { res.ok','owner and thief never both take the last task')
add('deque_steal_unique','dq:stealTop','atomicCasBoolI64','blindStoreBoolI64','thief needs its CAS to own a task')
add('deque_restore_bottom',k,'atomicStoreI64(botPtr, b + 1, MEMORY_ORDER_RELAXED) if (won)','atomicStoreI64(botPtr, b, MEMORY_ORDER_RELAXED) if (won)','losing the last-task race restores bottom to top')
add('deque_reserve_first',k,'MEMORY_ORDER_RELAXED) - 1','MEMORY_ORDER_RELAXED) - 0','bottom is decremented before top is read')
add('deque_pop_commits_top',k,'t, t + 1)','t, t + 2)','last-task claim advances top by one')

# --- live scheduler: owner grabs one, thief grabs half, both by CAS on top ---
def grab(c):
    k='dq:runqGrab'
    m=M(8,2,top=0,bot=3,taken=0,dup=0,h0=0,h1=0,t0=0,t1=0,cnt=0,av=0)
    for t in range(2):
        h,b=m.v['h%d'%t],m.v['t%d'%t]; f=F(c,k,signed=True,h=h,t=b,limit=bv(1 if t==0 else 32,8),maxw=8)
        n=f.let('count')
        m.step(t,0,'load top',**{'h%d'%t:m.top}); m.step(t,1,'load bottom',**{'t%d'%t:m.bot},go=pick(m.bot<=h,9,2))
        w=Or(m.top==h,not f.has('if (atomicCasBoolI64(')); mask=((bv(1,8)<<n)-1)<<h
        extra={'cnt':If(w,n,m.cnt),'av':If(w,b-h,m.av)} if t else {}
        m.step(t,2,'CAS top',go=0,top=If(w,resize(f.after('CasBoolI64(head, h, ') if f.has('CasBoolI64(head, h, ') else h+n,8),m.top),
               taken=If(w,m.taken|mask,m.taken),dup=If(w,m.dup|(m.taken&mask),m.dup),**extra)
    m.prove(c,grab_unique=m.dup==0,grab_half=2*m.cnt<=m.av+1,grab_limit=z.ULT(m.taken,8),grab_advances=m.dup==0)
    return m
add=group(grab); k='dq:runqGrab'
add('grab_unique',k,'if (atomicCasBoolI64(','if (storeBoolI64(','owner and batch thief claims are disjoint')
add('grab_half',k,'+ 1u64) >> 1u64','+ 1u64) >> 0u64','a thief leaves at least the lower half of the queue')
add('grab_limit',k,'if (half < limit) { half } else { limit }','if (half < limit) { limit } else { limit }','a grab never copies past bottom')
add('grab_advances',k,'h + Int64(count)))','h + Int64(count) - 1))','claimed tasks leave the queue')

def push(c):
    m=M(8,2,top=0,bot=0,puts=0,takes=0)
    f=F(c,'dq:pushBottom',signed=True,b=m.bot,t=m.top,ring=0,capacity=bv(2,8),maxw=8); full=f.when('Int64(ring.capacity)')
    m.step(0,0,'push refused',full,go=0); m.step(0,0,'push',Not(full),go=0,bot=f.after('atomicStoreI64(botPtr, '),puts=m.puts+1)
    m.step(1,0,'steal',m.top<m.bot,go=0,top=m.top+1,takes=m.takes+1)
    m.cover=[m.puts==3]
    m.prove(c,push_capacity=m.bot-m.top<=2,push_publishes_one=m.bot-m.top==m.puts-m.takes)
    return m
add=group(push); k='dq:pushBottom'
add('push_capacity',k,'b - t >= Int64','b - t > Int64','a full ring never overwrites an unstolen slot')
add('push_publishes_one',k,'b + 1, MEM','b + 2, MEM','each push publishes exactly one slot')

# --- LIFO next slot with displacement, deque overflow, and a concurrent popper ---
def nextslot(c):
    e=c['cj:processorEnqueueLocal']; p=c['cj:processorPopLocal']; full=sym('full',1)==1
    m=M(7,2,nxt=0,hand=0,q=0,taken=0,dup=0,spill=0,given=0)
    x=F(c,'cj:processorEnqueueLocal',toPush=m.hand)
    zero=x.when('toPush == 0' if x.has('toPush == 0') else 'toPush != 0')
    for i in range(2):
        s=3*i
        m.step(0,s,'exchange next',nxt=1<<i,hand=m.nxt,given=m.given|(1<<i))
        m.step(0,s+1,'displaced?',go=pick(zero,s+3,s+2),hand=If(zero,bv(0,8),m.hand))
        ret=e.has('return toPush')
        m.step(0,s+2,'push displaced',hand=0,q=If(full,m.q,m.q|m.hand),spill=If(And(full,ret),m.spill|m.hand,m.spill))
    clear=p.has('atomicExchangeU64(nextPtr, 0u64)')
    m.step(1,0,'pop next',go=0,guard=m.nxt!=0,nxt=pick(clear,0,m.nxt),taken=m.taken|m.nxt,dup=m.dup|(m.taken&m.nxt))
    m.prove(c,next_displaced_kept=(m.nxt|m.hand|m.q|m.taken|m.spill)==m.given,next_overflow_returned=(m.nxt|m.hand|m.q|m.taken|m.spill)==m.given,next_pop_once=m.dup==0)
    return m
add=group(nextslot); k='cj:processorEnqueueLocal'
add('next_displaced_kept',k,'if (toPush == 0) { return 0 }','if (toPush != 0) { return 0 }','displaced next task reaches the deque')
add('next_overflow_returned',k,'return 0 } return toPush','return 0 } return 0','deque overflow hands the task back to the caller')
add('next_pop_once','cj:processorPopLocal','atomicExchangeU64(nextPtr, 0u64)','atomicLoadU64(nextPtr, 0u64)','next slot is consumed once')

# --- reserved-stack latch ---
def latch(c):
    w0=sym('old',64); want=sym('want',64); T,Z='cj:reservedLatchTrySet','cj:reservedLatchFreeze'
    s=F(c,T,newBytes=want); D=s.name('STACK_DEFAULT_RESERVED')
    m=M(8,2,word=w0<<1,c0=b64(0),c1=b64(0),okset=0,ret=b64(0))
    s.env['cur']=m.c0; s.env['STACK_DEFAULT_RESERVED']=D; bad=s.when('newBytes <'); frozen=s.when('(cur & 1) != 0') if s.has('(cur & 1) != 0') else False
    m.step(0,0,'load',c0=m.word,go=pick(bad,9,1))
    m.step(0,1,'set refused',frozen,go=9); m.step(0,1,'set CAS',Not(frozen),go=pick(m.word==m.c0,9,1),okset=pick(m.word==m.c0,1,0),word=If(m.word==m.c0,s.after('atomicCasValU64(wordPtr, cur, '),m.word),c0=m.word)
    f=F(c,Z,cur=m.c1); go=f.when('(cur & 1) == 0'); d=f.let('desired')
    m.step(1,0,'load',c1=m.word); m.step(1,1,'freeze CAS',go,go=1,word=If(m.word==m.c1,d,m.word),c1=If(m.word==m.c1,d,m.word))
    m.step(1,1,'frozen',Not(go),go=9,ret=f.ret())
    ok=z.ULT(w0,1<<62); m.cover=[ok,m.p1==9]; I=lambda x:Implies(ok,x); sz=z.LShR(m.word,1)
    m.prove(c,latch_frozen_stable=I(Implies(m.p1==9,m.ret==sz)),latch_return_decodes=I(Implies(m.p1==9,m.ret==sz)),
        latch_freeze_preserves=I(Or(sz==w0,sz==want)),latch_only_freezer_freezes=I(Implies(m.p1==0,m.word&1==0)),
        latch_no_truncate=I(Or(sz==w0,sz==want)),latch_minimum=I(Implies(m.okset==1,z.UGE(sz,D))))
    return m
add=group(latch); T,Zk='cj:reservedLatchTrySet','cj:reservedLatchFreeze'
add('latch_frozen_stable',T,'if ((cur & 1) != 0) { return false }','','no resize succeeds after freeze returns')
add('latch_return_decodes',Zk,'cur >> 1','cur >> 0','freeze returns the decoded reservation')
add('latch_freeze_preserves',Zk,'cur | 1','cur | 3','freezing changes only the latch bit')
add('latch_only_freezer_freezes',T,'newBytes << 1','newBytes | 1','resize cannot set the frozen bit')
add('latch_no_truncate',T,'0xFFFFFFFFFFFFFFFF_u64 >> 1','0xFFFFFFFFFFFFFFFF_u64 >> 0','a reservation that loses its top bit is refused')
add('latch_minimum',T,'newBytes < STACK_DEFAULT_RESERVED','newBytes < 0','accepted reservation is at least the default')

# --- global queue batch read by two processors ---
def globalq(c):
    q0,pn=sym('queued',8),sym('procs',8)
    m=M(4,2,num=q0,sum=z.BitVecVal(0,8),rd=z.BitVecVal(0,8),qb=z.BitVecVal(0,8),lt=z.BitVecVal(0,8))
    div=None
    for t in range(2):
        f=F(c,'sh:procGlobalRead',maxw=8,queued=m.num,pnum=pn); d=f.let('div'); f.env['div']=d; rn=f.set('readNum'); f.env['readNum']=rn
        cap=If(f.when('readNum > 6'),bv(64,8),rn)
        tk=If(z.ULT(cap,m.num),cap,m.num); tk=If(tk==0,bv(1,8),tk); f.env['taken']=tk
        m.step(t,0,'queue empty',m.num==0)
        m.step(t,0,'batch read under lock',m.num!=0,num=f.after('SCH_OFF_RUNQ_NUM), ',2),sum=m.sum+tk,rd=cap,qb=m.num,lt=tk)
    ok=And(z.ULE(q0,100),z.ULE(pn,3)); m.cover=[ok]; I=lambda x:Implies(ok,x); dv=If(pn==0,bv(1,8),pn)
    m.prove(c,globalq_buffer=I(z.ULE(m.rd,64)),globalq_conserve=I(m.num==q0-m.sum),globalq_fair_ceiling=I(Implies(m.lt!=0,Or(m.lt==64,z.UGE(m.lt*dv,m.qb)))),globalq_zero_procs=I(d!=0))
    return m
add=group(globalq); k='sh:procGlobalRead'
add('globalq_buffer',k,'readNum > 64u64','readNum > 69u64','batch never exceeds the 64-entry stack buffer')
add('globalq_conserve',k,'queued - taken','queued - 1u64','queue count drops by exactly the tasks removed')
add('globalq_fair_ceiling',k,'(queued + div - 1u64) / div','(queued) / div','each processor takes a ceiling share')
add('globalq_zero_procs',k,'if (pnum > 0u64)','if (pnum >= 0u64)','zero processor count does not divide by zero')

# --- park against two broadcasters ---
def ready(c):
    f=F(c,'sh:schedLiveCJThreadReadyForBroadcast'); m=M(5,3,st=0,enq=0,won=0)
    a=f.body[f.body.index('memCasU32(stPtr, ')+17:]; a=a[:a.index(')')].split(', '); V={'CJTHREAD_STATE_PENDING':1,'CJTHREAD_STATE_READY':2}
    op=re.search(r'memCasU32\([^)]*\) (==|!=) CJTHREAD_STATE_PENDING',f.body)[1]
    m.step(0,0,'park publishes PENDING',m.st==0,st=1)
    for t in (1,2):
        hit=m.st==V[a[0]]; lose=(m.st!=1) if op=='!=' else (m.st==1)
        m.step(t,0,'CAS PENDING->READY',st=If(hit,bv(V[a[1]],8),m.st),enq=m.enq+bit(Not(lose)),won=m.won+bit(hit))
    m.prove(c,ready_one_winner=m.enq<=1,ready_winner_enqueues=m.enq==m.won)
    return m
add=group(ready); k='sh:schedLiveCJThreadReadyForBroadcast'
add('ready_one_winner',k,'CJTHREAD_STATE_PENDING, CJTHREAD_STATE_READY)','CJTHREAD_STATE_PENDING, CJTHREAD_STATE_PENDING)','a parked thread is enqueued at most once')
add('ready_winner_enqueues',k,') != CJTHREAD_STATE_PENDING',') == CJTHREAD_STATE_PENDING','only the CAS winner enqueues the thread')

# --- timers: deadline saturation, 4-ary heap links, stop against fire ---
def deadline(c):
    now,dur=sym('now',64),sym('dur',64); f=F(c,'tm:timerCalcDeadline',now=now,dur=dur)
    m=M(4,2,ddl=b64(0),clk=now,early=0)
    m.step(0,0,'arm',ddl=f.ret()); m.step(1,0,'clock ticks',m.clk+1!=0,go=0,clk=m.clk+1)
    armed=m.p0==1
    m.prove(c,timer_no_wrap=Implies(armed,z.UGE(m.ddl,now)),timer_saturates=Implies(armed,Or(m.ddl-now==dur,And(m.ddl==~b64(0),z.UGT(dur,~now)))))
    return m
add=group(deadline)
add('timer_no_wrap','tm:timerCalcDeadline','dur > !0u64 - now','dur > !0u64','huge durations never wrap into the past')
add('timer_saturates','tm:timerCalcDeadline','{ !0u64 } else','{ now } else','overflowing deadline saturates to never')
def heap(c):
    i,o=sym('idx',32),sym('fork',32); up=F(c,'tm:timerSiftUp'); dn=F(c,'tm:timerSiftDown'); K=dn.name('TIMER_FORKS')
    m=M(4,2,ch=i,par=b32(0),fst=b32(0),end=b32(0))
    dn.env['idx']=i; first=dn.let('child'); dn.env['child']=first; up.env['idx']=m.ch
    m.step(0,0,'sift-down picks child',ch=first+o,fst=first,end=dn.let('end'))
    m.step(1,0,'sift-up from child',m.p0==1,par=up.let('parent'))
    ok=And(z.ULT(i,1<<28),z.ULT(o,K)); m.cover=[ok,m.p1==1]; I=lambda x:Implies(ok,x)
    m.prove(c,heap_parent_inverse=I(Implies(m.p1==1,m.par==i)),heap_child_base=I(Implies(m.p1==1,m.par==i)),heap_child_range=I(Implies(m.p0==1,And(z.ULT(m.ch,m.end),m.end-m.fst==K))))
    return m
add=group(heap)
add('heap_parent_inverse','tm:timerSiftUp','(idx - 1u64) / TIMER_FORKS','idx / TIMER_FORKS','sift-up reverses the sift-down link')
add('heap_child_base','tm:timerSiftDown','TIMER_FORKS + 1u64','TIMER_FORKS + 2u64','children of idx start at 4*idx+1')
add('heap_child_range','tm:timerSiftDown','child + TIMER_FORKS','child + 3u64','sift-down scans all four children')
def stop(c):
    k='tm:schedLiveTimerTryStop'; b=c[k]; W,RU,S,MOD,RS=1,2,3,6,10
    V=dict(TIMER_WAITING=1,TIMER_RUNNING=2,TIMER_STOPPED=3,TIMER_MODIFYING=6,TIMER_RUNNING_STOPPED=10)
    nm=lambda s:V[re.search(s,b)[1]]; per=sym('period',1)==1
    m=M(7,2,st=1,stopped=0,okstop=0,fires=0,wrong=0)
    m.step(0,0,'stop CAS waiting',m.st==1,st=nm(r'st, (TIMER_\w+)\) == st')); m.step(0,0,'stop CAS running',And(m.st==2,per),st=nm(r'TIMER_RUNNING, (TIMER_\w+)\)'),go=3,okstop=1)
    m.step(0,0,'stop fails',Or(m.st==4,And(m.st==2,Not(per))),go=9)
    m.step(0,1,'count stopped',stopped=m.stopped+(resize(F(c,k).after('TH_OFF_STOPPED), '),8)))
    m.step(0,2,'publish STOPPED',st=nm(r'memStU32\(stPtr, (TIMER_\w+)'),okstop=1)
    m.step(1,0,'fire CAS',m.st==1,st=2,fires=m.fires+1,wrong=m.wrong|m.okstop)
    m.step(1,1,'callback done',go=pick(And(per,m.st==2),0,2),st=If(m.st==10,bv(3,8),If(per,bv(1,8),bv(4,8))),stopped=m.stopped+bit(m.st==10))
    m.prove(c,timer_no_fire_after_stop=m.wrong==0,timer_stop_running=m.wrong==0,timer_stop_count=Implies(And(m.st==3),m.stopped==1),timer_modifying_guard=Implies(m.p0==1,m.p1!=1))
    return m
add=group(stop); k='tm:schedLiveTimerTryStop'
add('timer_no_fire_after_stop',k,'memStU32(stPtr, TIMER_STOPPED','memStU32(stPtr, TIMER_WAITING','a stopped waiting timer never fires')
add('timer_stop_running',k,'TIMER_RUNNING, TIMER_RUNNING_STOPPED)','TIMER_RUNNING, TIMER_RUNNING)','a stopped periodic timer is not re-armed by its callback')
add('timer_stop_count',k,'TH_OFF_STOPPED), 1u64','TH_OFF_STOPPED), 0u64','stopped count covers each stopped heap entry')
add('timer_modifying_guard',k,'st, TIMER_MODIFYING)','st, TIMER_WAITING)','the MODIFYING state excludes a concurrent fire')

# --- lockdep: AB/BA under strict mode ---
def lockdep(c):
    ck=F(c,'ld:lockdepCheckLocked'); pu,re_='ld:lockdepStackPush','ld:syncLockdepOnRelease'
    m=M(8,2,ab=0,ba=0,d0=b32(0),d1=b32(0),in0=0,in1=0,trap=0)
    detect=ck.has('if (cycleHit != LD_NODE_NONE)')
    push=lambda d:F(c,pu,depth=d).after('rawWriteU32(slot + 8u64, '); pop=lambda d:F(c,re_,depth=d).let('newDepth')
    for t in range(2):
        d=m.v['d%d'%t]; mine,other=(m.ab,m.ba) if t==0 else (m.ba,m.ab); e='ab' if t==0 else 'ba'
        D='d%d'%t; H='in%d'%t; cyc=And(other==1,detect)
        m.step(t,0,'acquire first',**{D:push(d),H:1})
        m.step(t,1,'check + acquire second',**{D:If(cyc,d,push(d)),H:pick(cyc,1,2),e:If(cyc,mine,bv(1 if ck.has('lockdepAdjAdd(st, heldId, targetId)') else 0,8))},go=pick(cyc,2,2),trap=m.trap|bit(cyc))
        m.step(t,2,'release',m.v[H]!=0,go=2,**{D:pop(d),H:m.v[H]-1})
    both=And(m.p0==2,m.p1==2)
    m.prove(c,lockdep_acyclic=Not(And(m.ab==1,m.ba==1)),lockdep_detects_inversion=Implies(both,m.trap==1),
        lockdep_push_tracks=And(resize(m.in0,32)==m.d0,resize(m.in1,32)==m.d1),lockdep_pop_tracks=And(resize(m.in0,32)==m.d0,resize(m.in1,32)==m.d1))
    return m
add=group(lockdep)
add('lockdep_acyclic','ld:lockdepCheckLocked','if (cycleHit != LD_NODE_NONE)','if (false)','the recorded order graph stays acyclic')
add('lockdep_detects_inversion','ld:lockdepCheckLocked','lockdepAdjAdd(st, heldId, targetId)','','every AB/BA interleaving is reported once both orders ran')
add('lockdep_push_tracks','ld:lockdepStackPush','depth + 1u32','depth + 2u32','held depth equals locks held')
add('lockdep_pop_tracks','ld:syncLockdepOnRelease','depth - 1u32','depth - 0u32','release removes one held entry')

def adj(c):
    k='ld:lockdepAdjAdd'; a,b_,x,y=[sym(n,32) for n in ('from0','to0','from1','to1')]
    m=M(4,2,w0=b64(0),w1=b64(0),b0=b64(0),b1=b64(0),loop=0)
    A=lambda p,q:F(c,k,fromId=p,toId=q,st=b64(0))
    g=lambda p,q:Or(p!=q,not c[k].has('if (fromId == toId) { return }'))
    m.step(0,0,'add edge',g(a,b_),w0=A(a,b_).let('wordAddr'),b0=A(a,b_).let('bit'),loop=m.loop|bit(a==b_))
    m.step(1,0,'add edge',g(x,y),w1=A(x,y).let('wordAddr'),b1=A(x,y).let('bit'),loop=m.loop|bit(x==y))
    N=F(c,k).name('LD_MAX_LOCKS'); ok=And(*[z.ULT(q,N) for q in (a,b_,x,y)]); m.cover=[ok,m.p0==1,m.p1==1]; I=lambda q:Implies(ok,q)
    lo,hi=F(c,k).name('LD_OFF_ADJ'),F(c,k).name('LD_OFF_THREADS')
    inj=I(Implies(And(m.p0==1,m.p1==1,m.w0==m.w1,m.b0==m.b1),And(a==x,b_==y)))
    m.prove(c,adj_injective=inj,adj_row_stride=inj,adj_bit_nonzero=I(And(Implies(m.p0==1,m.b0!=0),Implies(m.p1==1,m.b1!=0))),adj_in_bounds=I(Implies(m.p0==1,And(z.UGE(m.w0,lo),z.ULE(m.w0+8,hi)))),adj_no_self=I(m.loop==0))
    return m
add=group(adj); k='ld:lockdepAdjAdd'
add('adj_injective',k,'>> 6u64','>> 7u64','distinct edges use distinct matrix bits')
add('adj_row_stride',k,'* LD_ROW_BYTES','* 64u64','distinct lock rows do not overlap')
add('adj_bit_nonzero',k,'UInt64(toId) & 63u64','UInt64(toId) & 127u64','edge bit is never shifted out')
add('adj_in_bounds',k,'LD_OFF_ADJ + UInt64(fromId)','LD_OFF_ADJ + 64u64 + UInt64(fromId)','edge words stay inside the adjacency region')
add('adj_no_self',k,'if (fromId == toId) { return }','','a lock never depends on itself')

def nodes(c):
    n0=sym('count',32); A,P,S='ld:lockdepGetOrAllocNode','ld:lockdepStackPush','ld:syncLockdepSetMode'
    dep0=sym('depth',32); mode=sym('mode',32)
    m=M(6,3,cnt=n0,off=b64(0),dep=dep0,soff=b64(0),md=b32(0))
    f=F(c,A,count=resize(m.cnt,64),st=b64(0),lockAddr=b64(0)); full=f.when('count >' )
    m.step(0,0,'alloc node',Not(full),go=0,off=f.after('rawWriteU64(',1),cnt=resize(f.after('rawWriteU32(st + LD_OFF_NODE_COUNT, '),32)); m.step(0,0,'alloc full',full,go=1)
    p=F(c,P,depth=m.dep,slot=b64(0)); over=p.when('UInt64(depth) >')
    m.step(1,0,'push held',Not(over),go=0,dep=p.after('rawWriteU32(slot + 8u64, '),soff=p.after('rawWriteU32(')); m.step(1,0,'push full',over,go=1)
    s=F(c,S,mode=mode); m.step(2,0,'set mode',md=s.let('clamped'))
    L=lambda q:f.name(q); ok=And(z.ULE(n0,L('LD_MAX_LOCKS')),z.ULE(dep0,L('LD_MAX_DEPTH'))); m.cover=[ok]; I=lambda x:Implies(ok,x)
    m.prove(c,node_table_bound=I(Implies(m.off!=0,z.ULE(m.off+8,L('LD_OFF_ADJ')))),held_stack_bound=I(z.ULE(m.dep,L('LD_MAX_DEPTH'))),held_slot_offset=I(Implies(m.soff!=0,z.ULE(m.soff+4,L('LD_THR_STRIDE')))),lockdep_mode_clamped=I(z.ULE(m.md,L('LOCKDEP_MODE_STRICT'))))
    return m
add=group(nodes)
add('node_table_bound','ld:lockdepGetOrAllocNode','count >= LD_MAX_LOCKS','count > LD_MAX_LOCKS','a full node table never writes into the edge matrix')
add('held_stack_bound','ld:lockdepStackPush','UInt64(depth) >= LD_MAX_DEPTH','UInt64(depth) > LD_MAX_DEPTH','held stack never exceeds its depth')
add('held_slot_offset','ld:lockdepStackPush','UInt64(depth) * 4u64','UInt64(depth) * 8u64','held entries stay inside one thread slot')
add('lockdep_mode_clamped','ld:syncLockdepSetMode','{ LOCKDEP_MODE_STRICT } else','{ mode } else','unknown modes clamp to strict')
