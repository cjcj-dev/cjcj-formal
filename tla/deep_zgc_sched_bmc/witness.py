#!/usr/bin/env python3
"""Defect probes: Z3 SAT traces on UNMUTATED production bodies. Writes witnesses.json."""
import sys; sys.dont_write_bytecode=True
import json
from bmc import Slice, solve
from lower import *
c=Slice()
def reuse():
    a=c['ld:lockdepGetOrAllocNode']; assert a.has('== lockAddr) { return UInt32(i) }')
    assert c['ld:lockdepCheckLocked'].has('if (cycleHit != LD_NODE_NONE)') and c['ld:lockdepAdjAdd'].has('prev | bit')
    m=M(8,2,nodeA=0,nodeB=0,edgeAB=0,liveA=1,liveC=0,heldB=0,trap=0)
    m.step(0,0,'lock A@0x10',nodeA=0x10); m.step(0,1,'lock B@0x20 while holding A (edge A->B)',nodeB=0x20,edgeAB=1)
    m.step(0,2,'unlock B, unlock A'); m.step(0,3,'A dies; new mutex C allocated at 0x10',liveA=0,liveC=1)
    m.step(1,0,'lock B@0x20',m.p0>=3,heldB=1)
    m.step(1,1,'lock C@0x10 while holding B',m.liveC==1,trap=bit(And(m.nodeA==0x10,m.edgeAB==1,m.heldB==1)))
    m.check(m.trap==0); return m
def moved():
    r=c['ld:syncLockdepOnRelease']; assert r.has('== lockAddr) { nodeId = UInt32(k) break }')
    m=M(5,2,addr=0x10,node=0,depth=b32(0),held=0)
    m.step(0,0,'acquire mutex',node=m.addr,held=1,depth=F(c,'ld:lockdepStackPush',depth=m.depth).after('rawWriteU32(slot + 8u64, '))
    m.step(0,1,'release resolves current address',held=0,depth=If(m.node==m.addr,F(c,'ld:syncLockdepOnRelease',depth=m.depth).let('newDepth'),m.depth))
    m.step(1,0,'GC relocates the held mutex object',m.held==1,addr=0x20)
    m.check(Implies(m.p0==2,m.depth==0)); return m
def accept():
    res=sym('res',32); O=F(c,'us:ioUringShardOnAcceptCqe',res=res,shard=b64(1),ioUringShardShouldStop=lambda x:False)
    A=F(c,'us:ioUringShardArmAccept',SHD_OFF_INFLIGHT=b32(0)); arm=A.after('rawWriteU32(shard + SHD_OFF_ACCEPT_ARMED, ')
    m=M(5,2,armed=b32(0),posted=0,res=b32(0),handled=0)
    m.step(0,0,'init arms multishot accept',armed=arm); m.step(1,0,'kernel posts final CQE without F_MORE',m.armed==1,posted=1,res=res)
    m.step(0,1,'ioUringShardOnAcceptCqe',m.posted==1,handled=1,armed=If(O.when('!ioUringShardShouldStop(shard) && res'),resize(arm,32),b32(0)))
    m.check(Implies(And(m.handled==1,z.UGT(res,0)),m.armed==1),True if False else z.BoolVal(True)); m.fix=res==-24; m.safety=[Implies(And(m.handled==1,res==-24),m.armed==1)]; return m
def poll():
    b=F(c,'wj:__wasi_poll_oneoff'); assert b.has('jsPollDelay(sub) <= delay')
    m=M(5,2,wall=b64(90),delay=b64(0),ready=0)
    d=F(c,'wj:jsPollDelay',timeout=b64(100),now=m.wall).ret(1)
    m.step(0,0,'pass 1: compute minimum delay',delay=d); m.step(0,1,'pass 2: re-read clock, emit events',ready=bit(z.ULE(d,m.delay)))
    m.step(1,0,'wall clock steps back 10ns',wall=m.wall-10)
    m.check(Implies(m.p0==2,m.ready>=1)); return m
def drain():
    b=c['ur:ioUringDrainBeginClose']; assert not b.has('s.live') and c['ur:ioUringDrainRecycle'].has('s.closing = false')
    m=M(6,2,closing=1,live=1,inf=0,recycled=0)
    s=F(c,'ur:ioUringDrainCanRecycle',closing=m.closing==1,inFlight=resize(m.inf,32),opArmed=False,cancelPending=False).ret()
    m.step(0,0,'recycle',s,go=0,closing=0,live=0,recycled=m.recycled+1); m.step(1,0,'close again on the dead slot',m.live==0,closing=1)
    m.check(m.recycled<=1); return m
def mix():
    m=M(8,2,top=0,bot=3,taken=0,dup=0,h=0,t=0); f=F(c,'dq:runqGrab',signed=True,maxw=8,h=m.h,t=m.t,limit=bv(32,8)); n=f.let('count')
    p=F(c,'dq:popBottom',signed=True,b=m.bot-1,t=m.top); assert p.has('if (t < b) { res.ok = true')
    m.step(0,0,'popBottom fast path (no CAS)',p.when('t < b'),go=0,bot=m.bot-1,taken=m.taken|(bv(1,8)<<(m.bot-1)),dup=m.dup|(m.taken&(bv(1,8)<<(m.bot-1))))
    m.step(1,0,'runqGrab loads top,bottom',h=m.top,t=m.bot); mask=((bv(1,8)<<n)-1)<<m.h
    m.step(1,1,'runqGrab CAS claims batch',m.top==m.h,top=m.top+n,taken=m.taken|mask,dup=m.dup|(m.taken&mask))
    m.check(m.dup==0); return m
out={}
for name,mk in (('D1_lockdep_address_reuse',reuse),('D2_lockdep_moved_mutex',moved),('D3_accept_not_rearmed',accept),('D4_poll_clock_reread',poll),('L1_drain_double_recycle',drain),('L2_pop_vs_batch_grab',mix)):
    r,t=solve(mk(),probe=True); print(f'[WITNESS] {name}: z3 {r.upper()}'); assert r=='sat'
    stop=next(i for i,x in enumerate(t) if x.get('violation')); t=t[:stop+1]; out[name]=t
    for x in t: print('   ',{k:v for k,v in x.items() if not re.fullmatch(r'p\d',k)})
open(__file__.replace('witness.py','witnesses.json'),'w').write(json.dumps(out,indent=1)+'\n')
