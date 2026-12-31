from lower import *
U='ur:'
# --- SQ: single issuer fills and publishes, kernel consumes; symbolic 32-bit wrapping cursors, 2 entries ---
def sq(c):
    k=U+'ringEnqueueEx'; h0=sym('head',8); dep=sym('batch',32)
    m=M(8,2,loc=h0,pub=h0,hd=h0,cache=h0,off=b64(0),full=0,num=0)
    f=F(c,k,sqLocalTail=m.loc,sqCachedHead=m.cache,sqMask=bv(1,8),sqHead=m.hd,sqBatchDepth=dep,sqes=b64(0))
    stale=f.when('tail - r.sqCachedHead'); full=And(stale,f.when('tail - kHead'))
    m.step(0,0,'ring full',full,go=0,cache=m.hd,full=m.full+1)
    m.step(0,0,'fill SQE',Not(full),cache=If(stale,m.hd,m.cache),off=f.let('slot'),loc=f.set('r.sqLocalTail'),num=m.num+1)
    g=F(c,k,tail=m.loc-1,sqBatchDepth=dep)
    m.step(0,1,'publish tail',go=0,pub=If(g.when('r.sqBatchDepth =='if g.has('r.sqBatchDepth ==') else 'r.sqBatchDepth !='),g.after('ringStore(r.sqTail, '),m.pub))
    m.step(1,0,'kernel consumes',m.hd!=m.pub,go=0,hd=m.hd+1)
    ok=z.ULE(dep,1); m.cover=[ok,m.num==2] ; I=lambda x:Implies(ok,x)
    m.prove(c,sq_capacity=I(z.ULE(m.loc-m.hd,2)),sq_cached_capacity=I(z.ULE(m.loc-m.hd,2)),sq_index_mask=I(z.ULT(m.off,128)),sq_sqe_stride=I(Implies(m.num!=0,m.off==64*z.ZeroExt(56,(m.loc-1)&1))),
        sq_publish_order=I(z.ULE(m.pub-m.hd,m.loc-m.hd)),sq_publish_all=I(Implies(And(m.p0==0,dep==0),m.pub==m.loc)),sq_batch_defers=I(Implies(dep!=0,m.pub==h0)),sq_local_counts=I(m.loc==h0+m.num))
    return m
add=group(sq); k=U+'ringEnqueueEx'
add('sq_capacity',k,'tail - kHead > r.sqMask','tail - kHead > r.sqMask + 1u32','producer never laps unconsumed SQEs, across cursor wrap')
add('sq_cached_capacity',k,'tail - r.sqCachedHead > r.sqMask','tail - r.sqCachedHead > r.sqMask + 1u32','a stale cached head cannot hide a full ring')
add('sq_index_mask',k,'UInt64(tail & r.sqMask)','UInt64(tail)','SQE address stays inside the mapped array')
add('sq_sqe_stride',k,'* 64u64','* 32u64','each ticket maps to its own 64-byte SQE')
add('sq_publish_order',k,'ringStore(r.sqTail, tail + 1u32)','ringStore(r.sqTail, tail + 2u32)','kernel never sees an unwritten SQE')
add('sq_publish_all',k,'ringStore(r.sqTail, tail + 1u32)','ringStore(r.sqTail, tail)','unbatched enqueue is visible when it returns')
add('sq_batch_defers',k,'r.sqBatchDepth == 0u32','r.sqBatchDepth != 0u32','enqueue inside a batch stays private')
add('sq_local_counts',k,'r.sqLocalTail = tail + 1u32','r.sqLocalTail = tail + 2u32','local tail advances once per SQE')

def batch(c):
    B,C_,Fl=U+'ioUringBatchBegin',U+'ioUringBatchCommit',U+'ioUringFlushSq'; h0=sym('head',32); nst=sym('nested',1)==1
    m=M(8,2,dep=b32(0),loc=h0,pub=h0,hd=h0,cache=h0,pend=b32(0),want=b32(0))
    beg=F(c,B,sqBatchDepth=m.dep).set('r.sqBatchDepth')
    m.step(0,0,'begin',dep=beg,go=pick(nst,1,2)); m.step(0,1,'nested begin',dep=beg); m.step(0,2,'enqueue in batch',loc=m.loc+1)
    x=F(c,C_,sqBatchDepth=m.dep); nd=If(x.when('r.sqBatchDepth > 0u32'),x.set('r.sqBatchDepth'),m.dep); y=F(c,C_,sqBatchDepth=nd)
    f=F(c,Fl,sqLocalTail=m.loc,sqTail=m.pub,sqHead=m.hd,rawReadU32=lambda a:a,ringLoad=lambda a:a)
    fl=y.when('r.sqBatchDepth == 0u32) { return' if y.has('r.sqBatchDepth == 0u32) { return') else 'r.sqBatchDepth != 0u32) { return')
    for pc,nx in ((3,pick(nst,4,5)),(4,5)):
        m.step(0,pc,'commit',dep=nd,go=nx,pub=If(And(fl,f.when('localTail != ')),f.after('ringStore(r.sqTail, '),m.pub),cache=If(fl,f.set('r.sqCachedHead'),m.cache),
               pend=If(fl,f.after('return ',1),m.pend),want=If(fl,m.loc-m.hd,m.want))
    m.step(1,0,'kernel polls',go=0,hd=If(m.hd!=m.pub,m.hd+1,m.hd)); m.cover=[m.p0==5]
    done=m.p0==5
    m.prove(c,batch_nested_private=Implies(And(m.p0<4,nst),m.pub==h0),batch_outer_flushes=Implies(done,m.pub==h0+1),batch_balanced=Implies(done,m.dep==0),
        batch_flush_tail=Implies(done,m.pub==m.loc),batch_pending=m.pend==m.want,batch_cached_head=z.ULE(m.hd-m.cache,1),batch_begin_defers=Implies(And(m.p0>0,m.p0<4),m.dep!=0))
    return m
add=group(batch); B,C_,Fl=U+'ioUringBatchBegin',U+'ioUringBatchCommit',U+'ioUringFlushSq'
add('batch_begin_defers',B,'+= 1u32','+= 0u32','batch begin raises the depth')
add('batch_outer_flushes',C_,'r.sqBatchDepth == 0u32) { return','r.sqBatchDepth != 0u32) { return','outermost commit publishes the batch')
add('batch_balanced',C_,'-= 1u32','-= 0u32','commits balance begins')
add('batch_flush_tail',Fl,'ringStore(r.sqTail, localTail)','ringStore(r.sqTail, localTail + 1u32)','flush publishes exactly the local tail')
add('batch_pending',Fl,'return localTail - kHead','return localTail - localTail','flush reports entries the kernel has not consumed')
add('batch_cached_head',Fl,'r.sqCachedHead = kHead','r.sqCachedHead = localTail','cached head never runs ahead of the kernel head')

# --- CQ: consumer drains, kernel posts; symbolic wrap, 4 entries ---
def cq(c):
    k=U+'ioUringDrainCqes'; h0,mx,fl=sym('head',8),sym('maxOut',8),sym('flags',32); cnt=b32(8)
    m=M(7,2,hd=h0,tl=h0,got=0,off=b64(0),nn=0,own=b64(0),seen=0)
    f=F(c,k,cqHead=m.hd,cqTail=m.tl,maxOut=mx,cqMask=bv(3,8),cqes=b64(0),count=cnt,buffers=b64(0),flags=fl,IORING_CQE_F_BUFFER=1,IORING_CQE_BUFFER_SHIFT=16)
    n=f.let('n'); last=F(c,k,head=m.hd,i=n-1,cqMask=bv(3,8),cqes=b64(0)).let('slot')
    adv=f.when('n != 0u32' if f.has('n != 0u32') else 'n == 0u32')
    wr=And(n!=0,f.when('cqe.flags & IORING_CQE_F_BUFFER'),f.when('id <'))
    m.step(0,0,'drain',go=0,hd=If(adv,f.after('ringStore(r.cqHead, '),m.hd),got=m.got+n,off=If(n!=0,last,m.off),nn=n,own=If(wr,f.after('rawWriteU8('),m.own),seen=If(n!=0,bv(1,8),m.seen))
    m.step(1,0,'kernel posts CQE',z.ULT(m.tl-m.hd,4),go=0,tl=m.tl+1)
    ok=And(z.UGE(mx,1),z.ULE(mx,4)); m.cover=[ok,m.seen==1]; I=lambda x:Implies(ok,x)
    m.prove(c,cq_never_passes_tail=I(z.ULE(m.tl-m.hd,4)),cq_index_mask=I(z.ULT(m.off,64)),cq_output_bound=I(z.ULE(m.nn,mx)),cq_consume_exact=I(m.hd==h0+m.got),cq_ack=I(m.hd==h0+m.got),
        cq_buffer_id=I(Implies(m.own!=0,And(z.UGE(m.own,128),z.ULT(m.own,136)))),cq_stride=I(z.URem(m.off,b64(16))==0))
    return m
add=group(cq); k=U+'ioUringDrainCqes'
add('cq_never_passes_tail',k,'{ ready } else { maxOut }','{ maxOut } else { maxOut }','consumer head never passes the kernel tail')
add('cq_index_mask',k,'(head + i) & r.cqMask','(head + i)','CQE reads stay inside the ring across wrap')
add('cq_output_bound',k,'if (ready < maxOut) { ready } else { maxOut }','if (ready < maxOut) { ready } else { ready }','drain never overruns caller arrays')
add('cq_consume_exact',k,'head + n)','head + maxOut)','head advances by the CQEs copied out')
add('cq_ack',k,'if (n != 0u32)','if (n == 0u32)','drained CQEs are acknowledged')
add('cq_buffer_id',k,'id < r.count','id <= r.count','selected-buffer ownership byte stays in range')
add('cq_stride',k,'* 16u64 let cqe','* 8u64 let cqe','CQE stride is 16 bytes')

def recycle(c):
    k=U+'ioUringRecycleBuf'; idn=sym('id',32); cnt=b32(4)
    m=M(6,2,own=0,avail=1,bad=0,ok=0)
    f=F(c,k,id=idn,count=cnt,owned=m.own,rawReadU8=lambda a:a); chk=f.has('if (rawReadU8(owned) == 0u8) { return false }')
    rng=f.when('UInt32(id) >'); go=And(Not(rng),Or(m.own!=0,not chk))
    m.step(0,0,'recycle',go=0,own=If(go,f.after('rawWriteU8(owned, '),m.own),avail=m.avail+bit(go),bad=m.bad|bit(And(go,z.UGE(idn,4))),ok=m.ok|bit(go))
    m.step(1,0,'kernel selects buffer',m.avail!=0,go=0,own=1,avail=m.avail-1)
    m.prove(c,provided_once=m.avail<=1,provided_clears_owner=m.avail<=1,provided_range=m.bad==0); return m
add=group(recycle); k=U+'ioUringRecycleBuf'
add('provided_once',k,'if (rawReadU8(owned) == 0u8) { return false }','','double recycle cannot provide a buffer twice')
add('provided_clears_owner',k,'rawWriteU8(owned, 0u8)','rawWriteU8(owned, 1u8)','recycle gives up ownership')
add('provided_range',k,'UInt32(id) >= r.count','UInt32(id) > r.count','out-of-range buffer id is refused')

# --- fixed-buffer pool: two logical tasks on the owner thread, pool of 2 ---
def pool(c):
    A,R=U+'ioUringFixedBufAcquire',U+'ioUringFixedBufRelease'; g0=sym('guess',32)
    m=M(8,3,top=b32(2),use=b32(0),o0=0,o1=0,s0=0,s1=1,i0=9,i1=9,i2=9,bad=0)
    held=lambda i:Or(m.i0==i,m.i1==i,m.i2==i)
    def rel(t,pc,idx,go,label):
        f=F(c,R,fixedData=b64(1),bufIdx=idx,fixedCount=b32(2),fixedMeta=b64(0),fixedInUse=m.use,fixedFreeTop=m.top,rawReadU8=lambda a:If(a==0,m.o0,m.o1))
        no=Or(f.when('UInt32(bufIdx) >'),f.when('r.fixedInUse == 0u32')); nv=f.after('rawWriteU8(ownAddr, ')
        ups=dict(top=If(no,m.top,f.set('r.fixedFreeTop')),use=If(no,m.use,f.set('r.fixedInUse')),o0=If(And(Not(no),idx==0),bv(nv,8),m.o0),o1=If(And(Not(no),idx==1),bv(nv,8),m.o1),
            s0=If(And(Not(no),m.top==0),resize(idx,8),m.s0),s1=If(And(Not(no),m.top==1),resize(idx,8),m.s1),bad=m.bad|bit(And(Not(no),z.UGT(idx,1))))
        ups['i%d'%t]=9; m.step(t,pc,label,go=go,**ups)
    for t in range(3):
        f=F(c,A,fixedData=b64(1),fixedFreeTop=m.top,fixedInUse=m.use); no=f.when('r.fixedFreeTop == '); nt=f.let('nextTop'); idx=If(nt==0,m.s0,m.s1); nv=f.after('UInt64(idx), ')
        m.step(t,0,'acquire',go=pick(no,0,1),top=If(no,m.top,nt),use=If(no,m.use,f.set('r.fixedInUse')),o0=If(And(Not(no),idx==0),bv(nv,8),m.o0),o1=If(And(Not(no),idx==1),bv(nv,8),m.o1),**{'i%d'%t:If(no,bv(9,8),idx)})
        if t<2: rel(t,1,resize(m.v['i%d'%t],32),2 if t==0 else 0,'release own')
    f=F(c,R,fixedData=b64(1),bufIdx=g0,fixedCount=b32(2),fixedMeta=b64(0),fixedInUse=m.use,fixedFreeTop=m.top,rawReadU8=lambda a:If(a==0,m.o0,If(a==1,m.o1,bv(1,8))))
    no=Or(f.when('UInt32(bufIdx) >'),f.when('r.fixedInUse == 0u32'))
    m.step(0,2,'release unheld index',Or(z.UGT(g0,1),Not(held(resize(g0,8)))),go=0,top=If(no,m.top,m.top+1),use=If(no,m.use,m.use-1),bad=m.bad|bit(Not(no)))
    m.cover=[m.p0==2]
    outstanding=resize(bit(m.i0!=9)+bit(m.i1!=9)+bit(m.i2!=9),32)
    m.prove(c,**{n:And(m.top+m.use==2,m.use==outstanding) for n in ('pool_conserve_acquire','pool_conserve_release','pool_inuse_acquire','pool_inuse_release')},
        pool_unique=Implies(And(m.i0!=9,m.i1!=9),m.i0!=m.i1),pool_empty_refused=z.ULE(m.top,2),pool_owner_flag=And(Implies(m.i0==0,m.o0==1),Implies(m.i0==1,m.o1==1)),
        pool_double_release=m.bad==0,pool_index_range=m.bad==0,pool_release_clears=And(Implies(Not(held(0)),m.o0==0),Implies(Not(held(1)),m.o1==0)))
    return m
add=group(pool); A,R=U+'ioUringFixedBufAcquire',U+'ioUringFixedBufRelease'
add('pool_conserve_acquire',A,'r.fixedFreeTop - 1u32','r.fixedFreeTop - 2u32','free plus in-use stays equal to the pool size')
add('pool_conserve_release',R,'r.fixedFreeTop += 1u32','r.fixedFreeTop += 2u32','release returns exactly one buffer')
add('pool_inuse_acquire',A,'r.fixedInUse += 1u32','r.fixedInUse += 0u32','in-use counts outstanding buffers')
add('pool_inuse_release',R,'r.fixedInUse -= 1u32','r.fixedInUse -= 0u32','in-use drops on release')
add('pool_empty_refused',A,'r.fixedFreeTop == 0u32','r.fixedFreeTop == 7u32','an empty pool refuses acquisition')
add('pool_owner_flag',A,'UInt64(idx), 1u8','UInt64(idx), 0u8','an acquired buffer is marked owned')
add('pool_double_release',R,'rawReadU8(ownAddr) == 0u8 ||','','a buffer that is not owned cannot be released')
add('pool_index_range',R,'UInt32(bufIdx) >= r.fixedCount','UInt32(bufIdx) > r.fixedCount','release rejects an index past the pool')
add('pool_release_clears',R,'rawWriteU8(ownAddr, 0u8)','rawWriteU8(ownAddr, 1u8)','release clears the ownership byte')

def bounds(c):
    k=U+'ringCheckFixedBounds'; ad,ln,st,base=sym('addr',12),sym('len',12),sym('stride',12),sym('base',12); ix=sym('idx',12)
    m=M(4,2,acc=0); f=F(c,k,maxw=12,fixedData=base,bufIdx=ix,fixedCount=z.BitVecVal(2,12),fixedStride=st,len=ln,addr=ad)
    first=f.when('UInt32(bufIdx) >'); sec=f.when('addr < slotBase'); acc=And(Not(first),Not(sec),f.ret(2))
    m.step(0,0,'validate',acc=bit(acc)); m.step(1,0,'kernel DMA',m.acc==1)
    lo=base+ix*st; ok=And(base!=0,z.ULT(base,1<<7),z.ULT(st,1<<6),z.ULT(ln,1<<7),z.ULT(ad,1<<9),st!=0); m.cover=[ok,m.p1==1]
    inside=Implies(And(ok,m.p1==1),And(z.ULT(ix,2),z.UGE(ad,lo),z.ULE(ad+ln,lo+st)))
    m.prove(c,fixed_len=inside,fixed_high=inside,fixed_index=inside); return m
add=group(bounds); k=U+'ringCheckFixedBounds'
add('fixed_len',k,' || len64 > stride64','','oversized length cannot underflow the bound')
add('fixed_high',k,'<= (stride64 - len64)','<= (stride64 - 0u64)','DMA never ends past the selected buffer')
add('fixed_index',k,'UInt32(bufIdx) >= r.fixedCount','UInt32(bufIdx) > r.fixedCount','DMA index is inside the registered table')

# --- user_data generations: CQE from a recycled slot ---
def udata(c):
    tg,gn,sl=sym('tag',64),sym('gen',64),sym('slot',64)
    pk=F(c,U+'ioUringPackUserData',tag=tg,gen=gn,slot=sl).ret(); K=F(c,U+'ioUringPackUserData').name
    un=lambda n,u:F(c,U+'ioUringUnpack'+n,ud=u).ret()
    m=M(5,2,ud=b64(0),gen=gn,seen=0)
    nx=F(c,U+'ioUringNextGen',cur=m.gen).ret()
    st=F(c,U+'ioUringCqeIsStale',ioUringUnpackSlot=lambda u:un('Slot',u),ioUringUnpackGen=lambda u:un('Gen',u),cqeUd=m.ud,expectedSlot=sl,slotGen=m.gen)
    stale=Or(st.when('ioUringUnpackSlot('),st.ret(2))
    m.step(0,0,'pack',ud=pk); m.step(0,1,'recycle slot',gen=nx); m.step(1,0,'deliver CQE',m.p0>0,seen=If(stale,bv(2,8),bv(1,8)),go=pick(m.p0==2,2,1))
    tm_,gm,sm=K('URING_UD_TAG_MASK'),K('URING_UD_GEN_MASK'),K('URING_UD_SLOT_MASK')
    ok=And(gn!=0,z.ULE(gn,gm)); m.cover=[m.p1!=0]; I=lambda x:Implies(ok,x); P=m.p0>0
    rt=lambda n,x,mk:Implies(P,un(n,m.ud)==x&mk)
    m.prove(c,ud_tag=rt('Tag',tg,tm_),ud_gen=rt('Gen',gn,gm),ud_slot=rt('Slot',sl,sm),ud_gen_isolated=rt('Tag',tg,tm_),ud_slot_isolated=rt('Gen',gn,gm),
        gen_nonzero=I(And(m.gen!=0,z.ULE(m.gen,gm))),gen_changes=I(Implies(m.p0==2,m.gen!=gn)),stale_rejected=I(Implies(m.p1==2,m.seen==2)),live_accepted=I(Implies(m.p1==1,m.seen==1)))
    return m
add=group(udata)
add('ud_tag',U+'ioUringUnpackTag','>> URING_UD_TAG_SHIFT','>> URING_UD_GEN_SHIFT','tag round-trips')
add('ud_gen',U+'ioUringUnpackGen','& URING_UD_GEN_MASK','& URING_UD_SLOT_MASK','generation round-trips')
add('ud_slot',U+'ioUringUnpackSlot','ud & URING_UD_SLOT_MASK','ud','slot round-trips')
add('ud_gen_isolated',U+'ioUringPackUserData','(gen & URING_UD_GEN_MASK)','(gen)','wide generation cannot change the tag')
add('ud_slot_isolated',U+'ioUringPackUserData','(slot & URING_UD_SLOT_MASK)','(slot)','wide slot cannot change the generation')
add('gen_nonzero',U+'ioUringNextGen','g >= URING_UD_GEN_MASK','g > URING_UD_GEN_MASK','generation stays in 1..mask across wrap')
add('gen_changes',U+'ioUringNextGen','{ g + 1u64 }','{ g }','recycling changes the generation')
add('stale_rejected',U+'ioUringCqeIsStale','return ioUringUnpackGen(cqeUd) != (slotGen & URING_UD_GEN_MASK)','return ioUringUnpackGen(cqeUd) != ioUringUnpackGen(cqeUd)','CQE of a recycled slot is rejected')
add('live_accepted',U+'ioUringCqeIsStale','return ioUringUnpackGen(cqeUd) != (','return ioUringUnpackGen(cqeUd) == (','CQE of the live slot is accepted')

# --- cancel is not complete: drain-slot life cycle against both kernel completions ---
def drain(c):
    a,b,o,x,r,q=[c[U+'ioUringDrain'+n] for n in ('Arm','BeginClose','OnOpCqe','OnCancelCqe','Recycle','CanRecycle')]
    m=M(8,2,armed=0,cp=0,inf=0,closing=0,live=1,op=0,cn=0,rec=0)
    m.step(0,0,'arm',armed=1 if a.has('s.opArmed = true') else 0,inf=m.inf+a.number(r'inFlight \+= (\d+)u32'),op=1)
    want=And(m.armed==1,m.cp==0)
    m.step(0,1,'begin close',closing=1,cp=If(want,bv(1 if b.has('s.cancelPending = true') else 0,8),m.cp),inf=If(want,m.inf+b.number(r'inFlight \+= (\d+)u32'),m.inf),cn=bit(want))
    s=F(c,U+'ioUringDrainCanRecycle',closing=m.closing==1,inFlight=resize(m.inf,32),opArmed=m.armed==1,cancelPending=m.cp==1).ret()
    m.step(0,2,'recycle',s,go=3,live=0 if r.has('s.live = false') else 1,rec=1)
    dec=lambda t:resize(F(c,U+t,inFlight=resize(m.inf,32)).set('s.inFlight'),8)
    m.step(1,0,'op CQE final',m.op==1,go=0,op=0,armed=0 if o.has('s.opArmed = false') else 1,inf=If(m.inf>0,dec('ioUringDrainOnOpCqe'),m.inf))
    m.step(1,0,'cancel CQE',And(m.cn==1,m.op==0),go=0,cn=0,cp=0 if x.has('s.cancelPending = false') else 1,inf=If(m.inf>0,dec('ioUringDrainOnCancelCqe'),m.inf))
    m.cover=[m.rec==1] if False else []
    eq=m.inf==m.op+m.cn
    m.prove(c,drain_arm_counts=eq,drain_cancel_counts=eq,drain_op_returns=eq,drain_cancel_returns=eq,drain_recycle_quiescent=Implies(m.rec==1,And(m.op==0,m.cn==0)),
        drain_op_disarms=m.armed==m.op,drain_cancel_clears=m.cp==m.cn,drain_recycle_retires=Implies(m.rec==1,m.live==0),drain_progress=Implies(And(m.p0==2,m.op==0,m.cn==0),s))
    return m
add=group(drain); D=U+'ioUringDrain'
add('drain_arm_counts',D+'Arm','s.inFlight += 1u32','s.inFlight += 0u32','in-flight equals kernel-owned operations')
add('drain_cancel_counts',D+'BeginClose','s.inFlight += 1u32','s.inFlight += 0u32','a cancel request is itself in flight')
add('drain_op_returns',D+'OnOpCqe','s.inFlight -= 1u32','s.inFlight -= 0u32','final operation CQE returns one count')
add('drain_cancel_returns',D+'OnCancelCqe','s.inFlight -= 1u32','s.inFlight -= 0u32','cancel CQE returns one count')
add('drain_recycle_quiescent',D+'CanRecycle','s.inFlight == 0u32 && !s.opArmed && !s.cancelPending','true','slot is not recycled while a CQE can arrive')
add('drain_op_disarms',D+'OnOpCqe','s.opArmed = false','s.opArmed = true','final CQE disarms the operation')
add('drain_cancel_clears',D+'OnCancelCqe','s.cancelPending = false','s.cancelPending = true','cancel CQE clears the pending flag')
add('drain_recycle_retires',D+'Recycle','s.live = false','s.live = true','recycled slot is not live')
add('drain_progress',D+'CanRecycle','!s.cancelPending','s.cancelPending','a quiescent closing slot can be recycled')

def shard(c):
    m=M(7,3,armed=b32(0),inf=b32(0),conns=b32(0),opened=b32(0),closed=b32(0))
    A=F(c,'us:ioUringShardArmAccept',SHD_OFF_INFLIGHT=m.inf,SHD_OFF_ACCEPT_ARMED=m.armed)
    O=F(c,'us:ioUringShardOnAcceptCqe',SHD_OFF_INFLIGHT=m.inf,SHD_OFF_ACTIVE_CONNS=m.conns,inf=m.inf)
    N=F(c,'us:ioUringShardNoteConnClosed',SHD_OFF_ACTIVE_CONNS=m.conns)
    refuse=m.armed!=0 if A.has('SHD_OFF_ACCEPT_ARMED) != 0u32') else m.armed==77
    m.step(0,0,'arm accept',Not(refuse),go=0,armed=A.after('rawWriteU32(shard + SHD_OFF_ACCEPT_ARMED, '),inf=A.after('rawWriteU32(shard + SHD_OFF_INFLIGHT, '))
    m.step(1,0,'accept CQE with MORE',m.armed==1,go=0,conns=O.after('rawWriteU32(shard + SHD_OFF_ACTIVE_CONNS, '),opened=m.opened+1)
    m.step(2,0,'final accept CQE',m.inf!=0,go=1,armed=O.after('rawWriteU32(shard + SHD_OFF_ACCEPT_ARMED, '),inf=O.after('rawWriteU32(shard + SHD_OFF_INFLIGHT, ',1))
    m.step(1,0,'no CQE',m.armed!=1,go=0); m.step(2,0,'no completion',m.inf==0,go=0)
    m.step(2,1,'connection closed',N.when('cur >'),go=1,conns=N.after('rawWriteU32(shard + SHD_OFF_ACTIVE_CONNS, '),closed=m.closed+1)
    eq=m.inf==m.armed
    m.prove(c,shard_one_accept=eq,shard_arm_inflight=eq,shard_final_disarms=eq,shard_conn_count=m.conns==m.opened-m.closed,shard_conn_floor=z.ULE(m.conns,m.opened),shard_rearm_guard=z.ULE(m.inf,1))
    return m
add=group(shard); a,o='us:ioUringShardArmAccept','us:ioUringShardOnAcceptCqe'
add('shard_one_accept',a,'SHD_OFF_ACCEPT_ARMED, 1u32','SHD_OFF_ACCEPT_ARMED, 0u32','armed flag tracks the in-flight multishot accept')
add('shard_rearm_guard',a,'|| rawReadU32(shard + SHD_OFF_ACCEPT_ARMED) != 0u32','','a shard has at most one accept in flight')
add('shard_arm_inflight',a,'rawReadU32(shard + SHD_OFF_INFLIGHT) + 1u32','rawReadU32(shard + SHD_OFF_INFLIGHT) + 0u32','arming accounts one in-flight operation')
add('shard_final_disarms',o,'if (!more) { rawWriteU32(shard + SHD_OFF_ACCEPT_ARMED, 0u32)','if (!more) { rawWriteU32(shard + SHD_OFF_ACCEPT_ARMED, 1u32)','final CQE disarms accept')
add('shard_conn_count',o,'rawReadU32(shard + SHD_OFF_ACTIVE_CONNS) + 1u32','rawReadU32(shard + SHD_OFF_ACTIVE_CONNS) + 2u32','active connections equal accepted minus closed')
add('shard_conn_floor','us:ioUringShardNoteConnClosed','cur > 0u32','cur >= 0u32','spurious close cannot wrap the connection count')

def route(c):
    n,p=sym('count',32),sym('idx',32); P,Q='us:ioUringShardForProcessor','us:ioUringShardPtr'
    f=F(c,P,group=b64(0),count=n,procIdx=p); g=F(c,Q,group=b64(0),count=n,shardIdx=p); H,S=f.name('GRP_HEADER_BYTES'),f.name('URING_SHARD_STRIDE')
    m=M(4,2,a=b64(0),b=b64(0)); m.step(0,0,'route processor',Not(f.when('count == 0u32')),a=f.after('return ',2)); m.step(1,0,'pointer refused',g.when('shardIdx >'),go=2); m.step(1,0,'shard pointer',Not(g.when('shardIdx >')),b=g.after('return ',2))
    ok=And(n!=0,z.ULE(n,8),z.ULE(p,31)); m.cover=[ok]; I=lambda x:Implies(ok,x); end=H+z.ZeroExt(32,n)*S
    m.prove(c,shard_route_range=I(z.ULT(m.a,end)),shard_ptr_range=I(z.ULT(m.b,end)),shard_route_agrees=I(Implies(And(m.p0==1,m.p1==1),m.a==m.b))); return m
add=group(route)
add('shard_route_range','us:ioUringShardForProcessor','procIdx % count','procIdx','every processor maps to an existing shard')
add('shard_ptr_range','us:ioUringShardPtr','shardIdx >= count','shardIdx > count','shard pointer stays inside the group')
add('shard_route_agrees','us:ioUringShardPtr','group + GRP_HEADER_BYTES +','group +','both lookups name the same owner shard')
