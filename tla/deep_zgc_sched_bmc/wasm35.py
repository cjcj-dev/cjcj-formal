from lower import *
W='wj:'
def bv16(x): return bv(x,16)
# --- iovec transfer: wasm side against a host that returns any clamped count or an errno ---
def transfer(c,reading):
    k=W+'jsTransfer'; l0,l1,p0,p1=[sym(n,8) for n in ('len0','len1','ptr0','ptr1')]
    ans=[sym('n%d'%i,8) for i in range(4)]
    m=M(8,2,ptr=p0,left=l0,iov=0,total=0,res=0,sent=0,req=0,rep=0,ret=0,calls=0,lo=p0,hi=p0+l0,oob=0,rc=0)
    f=F(c,k,maxw=8,total=m.total,ptr=m.ptr,left=m.left,n=m.rep,i=m.iov,reading=reading); f.body=f.body
    m.step(0,0,'call host',And(m.iov<2,m.left!=0),go=1,req=1,calls=m.calls+1,oob=m.oob|bit(Or(z.ULT(m.ptr,m.lo),z.UGT(m.ptr+m.left,m.hi))))
    m.step(0,0,'next iov',And(m.iov<2,m.left==0),go=0,iov=m.iov+1,ptr=p1,left=If(m.iov==0,l1,bv(0,8)),lo=p1,hi=p1+l1)
    m.step(0,0,'done',m.iov==2,go=9)
    a=ans[0]
    for i in range(1,4): a=If(m.calls==i+1,ans[i],a)
    m.step(1,0,'host replies',m.req==1,go=0,req=2,rep=If(a>m.left,m.left,a),sent=m.sent+If(a>m.left,m.left,If(a>0,a,bv(0,8))))
    err=f.when('n < 0i32'); stop=f.when('n <= 0i32' if f.has('n <= 0i32') else 'n < 0i32) { return JS'); 
    sh=f.when('reading && ') if reading else False
    tot=f.set('total'); f2=F(c,k,maxw=8,total=tot,n=m.rep)
    m.step(0,1,'consume reply',m.req==2,go=If(Or(err,stop),bv(9,8),If(sh,bv(9,8),bv(0,8))),req=0,rc=If(err,-m.rep,m.rc),
        total=If(Or(err,stop),m.total,tot),res=If(Or(err,stop),m.res,f2.after('wasmWriteU32(result, ',1)),ptr=If(Or(err,stop),m.ptr,f.set('ptr')),left=If(Or(err,stop),m.left,f.set('left')),ret=If(stop,bv(2,8),bv(1,8)))
    ok=And(*[And(x>=0,x<=20) for x in (l0,l1)],*[And(x>=0,x<=60) for x in (p0,p1)],*[And(x>=-9,x<=20) for x in ans],l0>0); m.cover=[ok,m.calls>=1]; I=lambda x:Implies(ok,x)
    done=And(m.p0==9)
    m.prove(c,xfer_total=I(Implies(m.req==0,m.total==m.sent)),xfer_slice=I(m.oob==0),xfer_left=I(m.oob==0),xfer_result=I(m.res==m.total),
        xfer_partial_success=I(Implies(And(done,m.total>0),m.rc==0)),xfer_zero_stops=I(Implies(And(m.p0==0,m.ret!=0),m.rep>0)),xfer_short_read=I(Implies(And(m.p0==0,m.ret!=0,m.calls==1,m.iov==0),m.left==0)))
    return m
add=group(transfer,False); k=W+'jsTransfer'
add('xfer_total',k,'total += UInt32(n)','total = UInt32(n)','byte count equals bytes the host accepted')
add('xfer_slice',k,'ptr += UInt32(n)','ptr += left','every host slice stays inside its iovec')
add('xfer_left',k,'left -= UInt32(n)','left -= 0u32','a short write resumes with the remaining length')
add('xfer_result',k,'wasmWriteU32(result, total)','wasmWriteU32(result, UInt32(n))','caller result equals the running total')
add('xfer_partial_success',k,'n < 0i32 && total == 0u32','n < 0i32','error after progress reports the partial count')
add('xfer_zero_stops',k,'if (n <= 0i32) {','if (n < 0i32) {','a zero-byte reply ends the transfer')
add=group(transfer,True)
add('xfer_short_read',k,'reading && UInt32(n) < left','reading && UInt32(n) > left','a short read returns without blocking again')

def fds(c):
    fd,ck=sym('fd',32),sym('clock',32); names=['fd_write','fd_read','fd_fdstat_get','fd_filestat_get']
    m=M(6,2,w=0,r=0,st=0,fs=0,ck=0)
    g=[F(c,W+'__wasi_'+n,fd=fd) for n in names]; rej=[x.when('fd ') for x in g]
    for i,a in enumerate(('w','r','st','fs')): m.step(0,i,names[i],**{a:pick(rej[i],2,1)})
    m.step(1,0,'clock_time_get',ck=pick(F(c,W+'__wasi_clock_time_get',clock=ck).when('clock > '),2,1))
    m.prove(c,iso_write_fds=Implies(m.w==1,Or(fd==1,fd==2)),iso_read_fd=Implies(m.r==1,fd==0),iso_fdstat=Implies(m.st==1,z.ULE(fd,2)),iso_filestat=Implies(m.fs==1,z.ULE(fd,2)),iso_clock=Implies(m.ck==1,z.ULE(ck,3)))
    return m
add=group(fds)
add('iso_write_fds',W+'__wasi_fd_write','fd != 1u32 && fd != 2u32','fd != 1u32 && fd != 2u32 && fd != 3u32','only stdout and stderr reach the host write')
add('iso_read_fd',W+'__wasi_fd_read','fd != 0u32','fd != 0u32 && fd != 3u32','only stdin reaches the host read')
add('iso_fdstat',W+'__wasi_fd_fdstat_get','fd > 2u32','fd > 3u32','no descriptor beyond stdio exists')
add('iso_filestat',W+'__wasi_fd_filestat_get','fd > 2u32','fd > 3u32','no file metadata beyond stdio exists')
add('iso_clock',W+'__wasi_clock_time_get','clock > 3u32','clock > 4u32','unknown clocks are rejected')

# --- two-phase string table: sizes_get, allocate, get ---
def table(c,w):
    S,G=W+'__wasi_%s_sizes_get'%w,W+'__wasi_%s_get'%w; a,b=sym('len0',16),sym('len1',16); buf=bv16(4096); tab=bv16(256)
    m=M(8,2,size=bv16(0),j=0,ptr=buf,q0=bv16(0),q1=bv16(0),s0=bv16(0),s1=bv16(0),n0=bv16(0),n1=bv16(0),end=bv16(0),ln=bv16(0))
    L=If(m.j==0,a,b)
    f=F(c,S,maxw=16,size=m.size,len=L); g=F(c,G,maxw=16,ptr=m.ptr,len=L,pointers=tab,i=resize(m.j,16))
    m.step(0,0,'sizes_get entry',go=pick(m.j==1,1,0),size=f.set('size'),j=pick(m.j==1,0,1))
    m.step(0,1,'allocate',go=2)
    first=m.j==0; at=g.after('wasmWriteU32('); val_=g.text('ptr'); nul=g.after('wasmWriteU8(')
    m.step(1,0,'get entry',m.p0==2,go=pick(first,0,1),j=1,ptr=g.set('ptr'),q0=If(first,val_,m.q0),q1=If(first,m.q1,val_),s0=If(first,at,m.s0),s1=If(first,m.s1,at),n0=If(first,nul,m.n0),n1=If(first,m.n1,nul),end=nul+1)
    ok=And(z.ULT(a,1<<12),z.ULT(b,1<<12)); m.cover=[ok,m.p1==1]; I=lambda x:Implies(ok,x); d=m.p1==1
    m.prove(c,**{w+'_size_covers':I(Implies(d,m.end-buf==m.size)),w+'_no_overlap':I(Implies(d,m.q1==m.n0+1)),w+'_nul_at_end':I(Implies(d,And(m.n0==m.q0+a,m.n1==m.q1+b))),w+'_pointer_slots':I(Implies(d,And(m.s0==tab,m.s1==tab+4)))})
    return m
for w in ('args','environ'):
    add=group(table,w); S,G=W+'__wasi_%s_sizes_get'%w,W+'__wasi_%s_get'%w
    add(w+'_size_covers',S,'UInt32(len) + 1u32','UInt32(len)','reported size covers every string and its NUL')
    add(w+'_no_overlap',G,'ptr += UInt32(len) + 1u32','ptr += UInt32(len)','next string starts after the previous NUL')
    add(w+'_nul_at_end',G,'ptr + UInt32(len), 0u8','ptr + UInt32(len) + 1u32, 0u8','NUL is written directly after the UTF-8 bytes')
    add(w+'_pointer_slots',G,'pointers + i * 4u32','pointers + i * 2u32','pointer slots do not overlap')

def rand(c):
    k=W+'__wasi_random_get'; ln=sym('len',32); buf=b32(1<<20)
    m=M(8,2,ptr=buf,left=ln,req=0,done=b32(0),big=0,out=0)
    f=F(c,k,ptr=m.ptr,left=m.left); n=f.let('n')
    m.step(0,0,'request chunk',And(m.left!=0,m.req==0),go=0,req=1,big=m.big|bit(z.UGT(n,65536)),out=m.out|bit(Or(z.ULT(m.ptr,buf),z.UGT(m.ptr+n,buf+ln))))
    m.step(1,0,'host fills',m.req==1,go=0,req=0,ptr=f.set('ptr'),left=f.set('left'),done=m.done+n)
    ok=And(z.UGT(ln,0),z.ULE(ln,3<<16)); m.cover=[ok,z.UGT(m.done,65536)]; I=lambda x:Implies(ok,x)
    m.prove(c,random_quota=I(m.big==0),random_in_buffer=I(m.out==0),random_exact=I(m.done+m.left==ln),random_contiguous=I(m.ptr==buf+m.done))
    return m
add=group(rand); k=W+'__wasi_random_get'
add('random_quota',k,'left > 65536u32','left > 65537u32','one host fill never exceeds the Web Crypto quota')
add('random_in_buffer',k,'ptr += n','ptr += n + 1u32','random fill stays inside the caller buffer')
add('random_exact',k,'left -= n','left -= 1u32','filled plus remaining equals the request')
add('random_contiguous',k,'ptr += n','ptr += 65535u32','chunks are contiguous')

def sleep(c):
    ns,to,now=[sym(n,24) for n in ('ns','timeout','now')]; ab=sym('absolute',1)==1
    f=F(c,W+'jsSleepNs',maxw=24,ns=ns); d=F(c,W+'jsPollDelay',timeout=to,now=now,wasmReadU16=lambda x:If(ab,bv(1,16),bv(0,16)),sub=b32(0))
    ms=f.text(expr_at(f.body,f.body.index('Int64(')))
    m=M(4,2,ms=z.BitVecVal(0,24),dl=z.BitVecVal(0,24)); rel=d.when('& 1u16)')
    m.step(0,0,'sleep',Not(f.when('ns == 0u64')),ms=ms); m.step(1,0,'poll delay',dl=If(rel,to,d.after('return if (timeout') if False else d.ret(1)))
    ok=And(z.ULT(ns,4*10**6)); m.cover=[ok]; nsw=ns; w=m.ms*1000000; I=lambda x:Implies(And(ok,m.p0==1),x); J=lambda x:Implies(m.p1==1,x)
    m.prove(c,sleep_not_early=I(z.UGE(w,nsw)),sleep_ceiling=I(z.ULT(w-nsw,1000000)),poll_no_underflow=J(Implies(ab,z.ULE(m.dl,to))),poll_relative=J(Implies(Not(ab),m.dl==to)))
    return m
add=group(sleep)
add('sleep_not_early',W+'jsSleepNs','/ 1000000u64 + 1u64','/ 1000000u64 + 0u64','millisecond timer never wakes early')
add('sleep_ceiling',W+'jsSleepNs','(ns - 1u64)','(ns - 0u64)','sleep rounds up by less than one millisecond')
add('poll_no_underflow',W+'jsPollDelay','if (timeout > now)','if (timeout < now)','expired absolute deadline has zero delay')
add('poll_relative',W+'jsPollDelay','& 1u16) == 0u16','& 1u16) != 0u16','relative timeout does not consult the clock')
