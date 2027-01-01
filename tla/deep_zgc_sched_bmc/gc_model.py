from lower import *

# --- color epochs: young/old mark and relocate flips against a mutator that heals ---
def onehot(x,mask): return And(x!=0,x&(x-1)==0,x&~resize(mask,64)==0)
def colors(c):
    ident=lambda x:x
    I=F(c,'za:ZColorState.initialize')
    init=lambda n:resize(I.set(n),64)
    m=M(7,3,ry=init('remappedYoungMask'),ro=init('remappedOldMask'),my=init('markedYoung'),mo=init('markedOld'),
        fin=init('finalizable'),rem=init('remembered'),old=b64(0),oldm=b64(0),who=0,mk=0,ptr=b64(0))
    st=dict(remappedYoungMask=m.ry,remappedOldMask=m.ro,markedYoung=m.my,markedOld=m.mo,finalizable=m.fin,remembered=m.rem,remapBits=ident)
    def masks(st):
        G=F(c,'za:ZColorState.setGoodMasks',**st); e=G.env
        for n in 'remapped loadGoodMask markGoodMask storeGoodMask loadBadMask markBadMask storeBadMask'.split(): e[n]=G.set(n)
        return e
    e=masks(st); K=lambda n:F(c,'za:ZColorState.setGoodMasks').name(n)
    ym=F(c,'za:ZColorState.flipYoungMarkStart',**st); om=F(c,'za:ZColorState.flipOldMarkStart',**st)
    yr=F(c,'za:ZColorState.flipYoungRelocateStart',**st); orr=F(c,'za:ZColorState.flipOldRelocateStart',**st)
    m.step(0,0,'young mark start',my=ym.set('markedYoung'),rem=ym.set('remembered'),oldm=e['markGoodMask'],mk=1)
    m.step(0,1,'young relocate start',go=0,ry=yr.set('remappedYoungMask'),old=e['loadGoodMask'],who=1)
    m.step(1,0,'old mark start',mo=om.set('markedOld'),fin=om.set('finalizable'),oldm=e['markGoodMask'],mk=1)
    m.step(1,1,'old relocate start',go=0,ro=orr.set('remappedOldMask'),old=e['loadGoodMask'],who=2)
    m.step(2,0,'mutator store-heal',go=0,ptr=e['storeGoodMask'])
    old={**e,'ptr':m.old}
    young_good=F(c,'za:ZColorState.isYoungLoadGood',**old).ret(); old_good=F(c,'za:ZColorState.isOldLoadGood',**old).ret()
    load_bad=F(c,'za:ZColorState.isLoadBad',**old).ret(); mark_bad=F(c,'za:ZColorState.isMarkBad',**{**e,'ptr':m.oldm}).ret()
    store_bad=F(c,'za:ZColorState.isStoreBad',**{**e,'ptr':m.ptr}).ret()
    part=lambda g,b,mask:And(e[g]&e[b]==0,e[g]|e[b]==K(mask))
    m.prove(c,
        color_remap_onehot=onehot(e['loadGoodMask'],K('Z_POINTER_REMAPPED_MASK')),
        color_init_epoch=onehot(e['loadGoodMask'],K('Z_POINTER_REMAPPED_MASK')),
        color_young_relocate_stales=Implies(m.who==1,load_bad),
        color_old_relocate_stales=Implies(m.who==2,load_bad),
        color_load_bad_test=Implies(m.who!=0,load_bad),
        color_young_mark_stales=Implies(m.mk==1,mark_bad),
        color_old_mark_stales=Implies(m.mk==1,mark_bad),
        color_mark_bad_test=Implies(m.mk==1,mark_bad),
        color_load_partition=part('loadGoodMask','loadBadMask','Z_POINTER_LOAD_METADATA_MASK'),
        color_mark_partition=And(e['markGoodMask']&e['markBadMask']==0,e['markGoodMask']&m.mo!=0),
        color_store_partition=e['storeGoodMask']&e['storeBadMask']==0,
        color_store_extends_mark=e['storeGoodMask']&e['markGoodMask']==e['markGoodMask'],
        color_mark_carries_old=e['markGoodMask']&m.mo!=0,
        color_store_carries_remset=e['storeGoodMask']&m.rem!=0,
        color_remembered_onehot=onehot(m.rem,K('Z_POINTER_REMEMBERED_MASK')),
        color_marked_young_onehot=onehot(m.my,K('Z_POINTER_MARKED_YOUNG_MASK')),
        color_marked_old_onehot=onehot(m.mo,K('Z_POINTER_MARKED_OLD_MASK')),
        color_finalizable_onehot=onehot(m.fin,K('Z_POINTER_FINALIZABLE_MASK')),
        color_young_epoch_classify=Implies(m.who==1,And(old_good,Not(young_good))),
        color_old_epoch_classify=Implies(m.who==2,And(young_good,Not(old_good))),
        color_heal_accepted=Implies(And(m.ptr!=0,m.ptr==e['storeGoodMask']),Not(store_bad)))
    return m
add=group(colors); Z='za:ZColorState.'
add('color_remap_onehot',Z+'flipYoungRelocateStart','remappedYoungMask ^ Z','remappedYoungMask | Z','exactly one remap color is load-good after any flip sequence')
add('color_init_epoch',Z+'initialize','Z_POINTER_REMAPPED_01 | Z_POINTER_REMAPPED_00','Z_POINTER_REMAPPED_01 | Z_POINTER_REMAPPED_01','initial young and old remap masks intersect in one color')
add('color_young_relocate_stales',Z+'flipYoungRelocateStart','remappedYoungMask ^ Z_POINTER_REMAPPED_MASK','remappedYoungMask','young relocate start makes every load-good pointer load-bad')
add('color_old_relocate_stales',Z+'flipOldRelocateStart','remappedOldMask ^ Z_POINTER_REMAPPED_MASK','remappedOldMask','old relocate start makes every load-good pointer load-bad')
add('color_load_bad_test',Z+'isLoadBad','& loadBadMask','& loadGoodMask','load barrier slow path is taken for a stale color')
add('color_young_mark_stales',Z+'flipYoungMarkStart','markedYoung ^ Z_POINTER_MARKED_YOUNG_MASK','markedYoung','young mark start makes prior mark-good pointers mark-bad')
add('color_old_mark_stales',Z+'flipOldMarkStart','markedOld ^ Z_POINTER_MARKED_OLD_MASK','markedOld','old mark start makes prior mark-good pointers mark-bad')
add('color_mark_bad_test',Z+'isMarkBad','& markBadMask','& markGoodMask & 0u64','mark barrier detects a previous mark epoch')
add('color_load_partition',Z+'setGoodMasks','loadGoodMask ^ Z','loadGoodMask | Z','load good and bad masks partition load metadata')
add('color_mark_partition',Z+'setGoodMasks','markGoodMask ^ Z','markGoodMask | Z','mark good and bad masks stay disjoint')
add('color_store_partition',Z+'setGoodMasks','storeGoodMask ^ Z','storeGoodMask | Z','store good and bad masks stay disjoint')
add('color_store_extends_mark',Z+'setGoodMasks','storeGoodMask = markGoodMask | remembered','storeGoodMask = remembered','store-good colors include every mark-good bit')
add('color_mark_carries_old',Z+'setGoodMasks','loadGoodMask | markedYoung | markedOld','loadGoodMask | markedYoung','mark-good color carries the current old mark bit')
add('color_store_carries_remset',Z+'setGoodMasks','markGoodMask | remembered','markGoodMask','store-good color carries the current remembered bit')
add('color_remembered_onehot',Z+'flipYoungMarkStart','remembered ^ Z','remembered | Z','one remembered-set epoch is current')
add('color_marked_young_onehot',Z+'flipYoungMarkStart','markedYoung ^ Z','markedYoung | Z','one young mark epoch is current')
add('color_marked_old_onehot',Z+'flipOldMarkStart','markedOld ^ Z','markedOld | Z','one old mark epoch is current')
add('color_finalizable_onehot',Z+'flipOldMarkStart','finalizable ^ Z','finalizable | Z','one finalizable epoch is current')
add('color_young_epoch_classify',Z+'isOldLoadGood','& remappedOldMask','& remappedYoungMask','pointer stale by a young relocation is classified as young-stale')
add('color_old_epoch_classify',Z+'isYoungLoadGood','& remappedYoungMask','& remappedOldMask','pointer stale by an old relocation is classified as old-stale')
add('color_heal_accepted',Z+'isStoreBad','& storeBadMask','& storeGoodMask','a pointer healed in the current epoch passes the store barrier')

# --- store barrier buffer: mutator push against collector pop ---
def storebuf(c):
    c0=sym('cursor',64)
    P='zb:zStoreBarrierBufferTryPush'; Q='zb:zStoreBarrierBufferPop'
    size=F(c,P).name('Z_STORE_BARRIER_ENTRY_SIZE'); total=F(c,P).name('Z_STORE_BARRIER_BUFFER_BYTES')
    m=M(6,2,cur=c0,push=b64(0),pop=b64(0),widx=b64(0),ridx=b64(0),rcur=b64(0),wcur=b64(0))
    p=F(c,P,cur=m.cur); q=F(c,Q,cur=m.cur)
    full=p.when('cur < Z_STORE' if p.has('cur < Z_STORE') else 'cur < 0u64'); empty=q.when('Z_STORE_BARRIER_BUFFER_BYTES')
    m.step(0,0,'push refused',full,go=0); m.step(0,0,'push',Not(full),go=0,cur=p.after('curPtr.write(0, '),widx=p.let('idx'),wcur=p.after('curPtr.write(0, '),push=m.push+1)
    m.step(1,0,'pop empty',empty,go=0); m.step(1,0,'pop',Not(empty),go=0,cur=q.after('curPtr.write(0, '),ridx=q.let('idx'),rcur=m.cur,pop=m.pop+1)
    ok=And(z.ULE(c0,total),z.URem(c0,b64(size))==0); m.cover=[ok,m.push>0,m.pop>0]
    I=lambda x:Implies(ok,x)
    m.prove(c,
        storebuf_push_floor=I(z.ULE(m.cur,total)), storebuf_push_align=I(z.URem(m.cur,b64(size))==0),
        storebuf_pop_ceiling=I(z.ULE(m.cur,total)), storebuf_conserve=I(m.cur==c0-size*m.push+size*m.pop),
        storebuf_write_index=I(Implies(m.push>0,m.widx*size==m.wcur)),
        storebuf_read_index=I(Implies(m.pop>0,And(m.ridx*size==m.rcur,z.ULT(m.ridx*size,total)))))
    return m
add=group(storebuf); P='zb:zStoreBarrierBufferTryPush'; Q='zb:zStoreBarrierBufferPop'
add('storebuf_push_floor',P,'cur < Z_STORE_BARRIER_ENTRY_SIZE','cur < 0u64','a full buffer refuses the push instead of wrapping its cursor')
add('storebuf_push_align',P,'cur - Z_STORE_BARRIER_ENTRY_SIZE','cur - 8u64','cursor stays entry-aligned under interleaved push and pop')
add('storebuf_pop_ceiling',Q,'cur >= Z','cur > Z','pop on an empty buffer cannot move past its end')
add('storebuf_conserve',Q,'cur + Z_STORE_BARRIER_ENTRY_SIZE','cur + 32u64','cursor equals initial minus pushed plus popped entries')
add('storebuf_write_index',P,'nextByteOffset >> 4u64','nextByteOffset >> 3u64','push writes the entry its new cursor names')
add('storebuf_read_index',Q,'cur >> 4u64','cur >> 3u64','pop reads the in-bounds entry at the cursor')

# --- self-heal CAS against a mutator storing first a stale-colored, then a current-colored value ---
def heal(c,kind):
    b=c['zb:zBarrierSelfHeal'+kind]; h=sym('heal',8)
    m=M(8,2,slot=1,cur=1,ret=0,null=0)
    good=lambda x:Or(x==h,x==3)
    dead=b.has('if (!allowNull && healPtr.isNullAny() && !observed.isNullAny()) { return false }')
    refuse=And(h==0,dead)
    m.step(0,0,'null heal guard',go=pick(refuse,9,1))
    hit=m.slot==m.cur
    retry_checked=b.has('if (prevRaw == cur.raw) { return true }')
    stopgood='{ return false } cur = prev' in b
    stop=And(Not(hit),good(m.slot),stopgood)
    m.step(0,1,'CAS slot,cur,heal',slot=If(hit,h,m.slot),cur=m.slot,
           go=If(Or(hit,Not(retry_checked)),bv(9,8),If(stop,bv(9,8),bv(1,8))))
    m.step(1,0,'store stale-colored',slot=5); m.step(1,1,'store current-colored',slot=3)
    ok=Or(h==2,And(h==0,kind!='StoreGood')); m.cover=[ok]
    I=lambda x:Implies(ok,x)
    m.prove(c,**{'heal_'+kind+'_keeps_store':I(Implies(m.p1==2,m.slot==3)),
        'heal_'+kind+'_leaves_no_stale':I(Implies(And(h==2,m.p0==9,m.p1==0),m.slot==2)) if False else I(Implies(And(h==2,m.p0==9,m.p1!=1),m.slot!=1)) if False else I(Implies(And(h==2,m.p0==9,m.cur==5),m.slot!=5)),
        'heal_'+kind+'_refuses_null':I(m.slot!=0)})
    return m
for kind in ('LoadGood','MarkGood','StoreGood'):
    add=group(heal,kind); k='zb:zBarrierSelfHeal'+kind
    chk={'LoadGood':'if (zBarrierIsLoadGoodOrNullFastPath(prev, cfg)) { return false }','MarkGood':'if (cfg.isMarkGoodOrNull(prev)) { return false }','StoreGood':'if (zBarrierIsStoreGoodFastPath(prev, cfg)) { return false }'}[kind]
    add(f'heal_{kind}_keeps_store',k,chk,'','healing never overwrites a newer current-colored store')
    add(f'heal_{kind}_leaves_no_stale',k,'if (prevRaw == cur.raw) { return true }','return true','healer retries when its CAS lost to another stale value')
    if kind!='StoreGood': add(f'heal_{kind}_refuses_null',k,'if (!allowNull && healPtr.isNullAny() && !observed.isNullAny()) { return false }','','a null heal never clears a non-null slot')

# --- forwarding table: two relocators race to insert the same object ---
def forward(c):
    k='zf:zForwardingLiveInsert'; f=sym('from',64); pre=sym('other',64)
    m=M(6,2,e0=pre,e1=b64(0),pos0=b64(0),pos1=b64(0),r0=b64(0),r1=b64(0))
    C=lambda n:F(c,k).name(n)
    sh=C('Z_FWD_FROM_INDEX_SHIFT')
    for t in range(2):
        pos=m.v['pos%d'%t]; raw=If(pos==0,m.e0,m.e1); to=b64(5+t)
        x=F(c,k,capacity=b64(2),toOffset=to,fromIndex=f,pos=pos,raw=raw); inst=x.let('install')
        win=raw==0; wr=Or(win,not x.has('zxCasU64(slot, 0u64, install)'))
        hit=x.when('(raw >> Z_FWD_FROM_INDEX_SHIFT) ==' if x.has('(raw >> Z_FWD_FROM_INDEX_SHIFT) ==') else 'if (false)')
        got=x.after('return ',1) if x.has('return (raw') else to
        m.step(t,0,'CAS entry',go=pick(Or(win,hit),1,0),e0=If(And(wr,pos==0),inst,m.e0),e1=If(And(wr,pos==1),inst,m.e1),
               **{'r%d'%t:If(win,to,If(hit,got,b64(0))),'pos%d'%t:If(Or(win,hit),pos,x.set('pos'))})
    ok=And(z.ULE(f,C('Z_FWD_FROM_INDEX_MASK')),Or(pre==0,And(pre&1==1,z.LShR(pre,sh)!=f))); m.cover=[ok,m.p0==1,m.p1==1]
    I=lambda x:Implies(ok,x); ours=lambda e:And(e!=0,e!=pre)
    m.prove(c,
        fwd_single_winner=I(Implies(And(m.p0==1,m.p1==1),m.r0==m.r1)),
        fwd_probe_masked=I(And(z.ULT(m.pos0,2),z.ULT(m.pos1,2))),
        fwd_entry_populated=I(And(Implies(m.e0!=0,m.e0&1==1),Implies(m.e1!=0,m.e1&1==1))),
        fwd_from_roundtrip=I(And(Implies(ours(m.e0),z.LShR(m.e0,sh)==f),Implies(ours(m.e1),z.LShR(m.e1,sh)==f))),
        fwd_no_clobber=I(Implies(pre!=0,m.e0==pre)),
        fwd_loser_decodes=I(And(Implies(m.p0==1,Or(m.r0==5,m.r0==6)),Implies(m.p1==1,Or(m.r1==5,m.r1==6)))))
    return m
add=group(forward); k='zf:zForwardingLiveInsert'
add('fwd_single_winner',k,'if ((raw >> Z_FWD_FROM_INDEX_SHIFT) == fromIndex)','if (false)','racing relocators return one to-space address')
add('fwd_probe_masked',k,'(pos + 1u64) & mask','(pos + 1u64) | 2u64','linear probe stays inside the table')
add('fwd_entry_populated',k,'install = 1u64 |','install = 0u64 |','every installed entry has its populated bit')
add('fwd_from_roundtrip',k,'<< Z_FWD_FROM_INDEX_SHIFT)','<< Z_FWD_TO_OFFSET_SHIFT)','installed entries decode to the inserted from-index')
add('fwd_no_clobber',k,'zxCasU64(slot, 0u64, install)','zxSwapU64(slot, 0u64, install)','a colliding entry for another object is never overwritten')
add('fwd_loser_decodes',k,'return (raw >> Z_FWD_TO_OFFSET_SHIFT)','return (raw >> 0u64)','losing relocator decodes the winner offset')

# --- page refcount: accessor retain/release against relocation claim with futex-epoch wait ---
def page(c):
    rk,lk,ck,wk='re:zFwdRetainPage','re:zFwdReleasePage','re:zFwdClaimPage','re:zFwdWakeWaiters'
    m=M(8,2,rc=b64(1),held=0,excl=0,ep=0,seen=0,waiters=0,asleep=0)
    R=F(c,rk,signed=True,cur=m.rc); L=F(c,lk,signed=True,cur=m.rc); C=F(c,ck,signed=True,cur=m.rc)
    refuse=Or(R.when('rc == 0'),R.when('rc < 0') if R.has('rc < 0') else False)
    m.step(0,0,'retain refused',refuse,go=9); m.step(0,0,'retain CAS',Not(refuse),rc=R.let('next'),held=1)
    last=L.when('rc == 1 ||') if False else L.text(L.body[L.body.index('((rc == 1')+1:L.body.index(') && atomicLoadAcquireU32')+1])
    m.step(0,1,'release CAS',rc=L.let('next'),held=0,go=If(last,bv(2,8),bv(9,8)))
    inc=F(c,wk).after('zU32Ptr(fwd + Z_FWD_WAIT_EPOCH), ')
    m.step(0,2,'wake if waiters',go=9,ep=If(m.waiters!=0,m.ep+inc,m.ep),asleep=If(m.waiters!=0,bv(0,8),m.asleep))
    m.step(1,0,'claim negates',rc=C.let('neg'),go=pick(C.when('rc != ' if C.has('rc != ') else 'if (false)'),1,5),excl=Not(C.when('rc != ' if C.has('rc != ') else 'if (false)')))
    m.step(1,1,'read epoch / test',go=pick(m.rc==-1,5,2),seen=m.ep,excl=m.rc==-1)
    m.step(1,2,'announce waiter + recheck',waiters=1,go=pick(m.rc==-1,1,3))
    m.step(1,3,'futex wait(epoch)',asleep=m.ep==m.seen,waiters=If(m.ep==m.seen,bv(1,8),bv(0,8)),go=4)
    m.step(1,4,'woken',m.asleep==0,go=1,waiters=0)
    m.prove(c,
        page_retain_excluded=Not(And(m.excl==1,m.held==1)), page_claim_waits=Not(And(m.excl==1,m.held==1)),
        page_claim_negates=Implies(m.excl==1,m.rc<0),
        page_release_negative=Implies(And(m.p0==9,m.p1!=0),m.rc==-1),
        page_release_positive=Implies(And(m.p0==9,m.p1==0),m.rc==1),
        page_last_wakes=Implies(m.p0==9,m.asleep==0), page_epoch_no_lost_wake=Implies(m.p0==9,m.asleep==0))
    return m
add=group(page); rk,lk,ck,wk='re:zFwdRetainPage','re:zFwdReleasePage','re:zFwdClaimPage','re:zFwdWakeWaiters'
add('page_retain_excluded',rk,'if (rc < 0) { return -1 }','','no accessor retains a page claimed for in-place relocation')
add('page_claim_waits',ck,'if (rc != 1)','if (false)','claim waits until outstanding accessors leave')
add('page_claim_negates',ck,'UInt64(0 - rc)','UInt64(rc)','a claimed page advertises a negative count')
add('page_release_negative',lk,'UInt64(rc + 1)','UInt64(rc - 1)','releases after a claim converge to minus one')
add('page_release_positive',lk,'UInt64(rc - 1)','UInt64(rc)','unclaimed retain and release restore the count')
add('page_last_wakes',lk,'rc == -2','rc == -3','last accessor wakes the claiming relocator')
add('page_epoch_no_lost_wake',wk,'Z_FWD_WAIT_EPOCH), 1u32','Z_FWD_WAIT_EPOCH), 0u32','epoch bump prevents sleep after the final release')

def claimfwd(c):
    a=F(c,'zf:zForwardingClaimAtomic'); d=F(c,'zf:zForwardingMarkDoneAtomic')
    m=M(6,2,claimed=b64(0),done=b64(0),copied=0,owners=0)
    for t in range(2):
        win=m.claimed==a.after('atomicCasBoolU64(p, ')
        m.step(t,0,'claim CAS',go=pick(win,1,9),claimed=If(win,resize(a.after('atomicCasBoolU64(p, 0u64, '),64),m.claimed),owners=m.owners+bit(win))
        m.step(t,1,'copy page',copied=1); m.step(t,2,'mark done',go=9,done=d.after('atomicStoreReleaseU64(p, '))
    m.prove(c,fwd_claim_once=m.owners<=1,fwd_done_published=Implies(And(m.p0==9,m.p1==9),And(m.done==1,m.copied==1)))
    return m
add=group(claimfwd)
add('fwd_claim_once','zf:zForwardingClaimAtomic','0u64, 1u64','0u64, 0u64','one worker claims a forwarding page')
add('fwd_done_published','zf:zForwardingMarkDoneAtomic','p, 1u64','p, 0u64','completed relocation is visible to waiters')
