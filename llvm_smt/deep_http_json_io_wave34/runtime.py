"""Induction steps for buffered IO, paths, socket state and synchronization."""
from core import *

def models():
    buffered()
    paths()
    sockets()
    sync()

def buffered():
    f='io/buffered_input_stream'
    b=Body(f,'read').need('if (availLen == -1) { return 0 }','if (len <= availLen)','inBuf.copyTo(buffer, curPos, 0, len) curPos += len availLen -= len return len')
    c,a,n,cap,count,got=Ints('cursor available remaining capacity count got')
    inv=And(c>=0,a>=0,c+a<=cap,cap<=MAX,n>0,count>=0,n+count<=MAX)
    b.check('input_fast_path_window',And(inv,n<=a),lambda m:
        And(between(c+n,c,cap),a-n>=0,c+n+(a-(a if m else n))==c+a),'discard unread tail')
    b.need('if (len >= inBuf.size)','let size = len - len % inBuf.size','buffer.slice(count, size)','if (n <= 0)','availLen = -1','count += n len -= n continue')
    def bulk(m):
        size=n-n%cap+int(m)
        return And(between(size,cap,n),size%cap==0,n-size<cap,count+size<=MAX)
    b.check('input_direct_read_blocks',And(inv,a==0,cap>0,n>=cap),bulk,'read one past aligned block')
    b.check('input_direct_short_read',And(inv,a==0,cap>0,n>=cap,between(got,1,n-n%cap)),lambda m:
        And(count+got+n-(n-n%cap if m else got)==count+n,between(n-got,0,n-1)),'charge full request on partial read')
    b.need('copyLen = if (availLen <= len) { availLen } else { len }','curPos += copyLen availLen -= copyLen count += copyLen len -= copyLen')
    def copy(m):
        k=If(a<=n,a,n) if not m else If(a<=n,n,a)
        return And(between(c+k,c+1,cap),between(count+k,count+1,count+n),a-k>=0,Or(n-k==0,a-k==0))
    b.check('input_copy_exhausts_one_side',And(inv,a>0),copy,'select maximum copy length')
    b=Body(f,'readByte').need('availLen <= 0','availLen == -1','return None','fillInBuf()','availLen == -1','return None','availLen--','inBuf[curPos] curPos++')
    b.check('input_byte_after_refill',And(cap>0,between(got,0,cap),a==0),lambda m:
        Implies(Or(got>0,m),And(between(got-1,0,cap-1),1<=cap)),'ignore EOF after refill')
    b=Body(f,'seek').need('Current(offset) => inputStream.seek(Current(offset - unreadLength()))','curPos = 0 availLen = 0')
    phys,off=Ints('physical offset')
    b.check('input_relative_seek_compensation',And(phys>=a,a>=0,between(phys-a+off,0,MAX)),lambda m:
        phys+off-(0 if m else a)==(phys-a)+off,'seek from physical cursor')
    b=Body(f,'remainLength').need('oldPos = oldPhysicalPos - unreadLength()','length = inputStream.seek(End(0))','length != oldPhysicalPos','inputStream.seek(Begin(oldPhysicalPos))','length - oldPos')
    b.check('input_length_includes_readahead',And(between(a,0,phys),phys<=n),lambda m:
        n-(phys-(0 if m else a))==n-phys+a,'omit unread bytes')
    f='io/buffered_output_stream'
    b=Body(f,'write').need('if (len < outBufSize && len <= outBufSize - curPos)','curPos += len return','if (curPos > 0) { flushOutBuf() }','if (len >= outBufSize) { outputStream.write(buffer)','buffer.copyTo(outBuf, 0, 0, len) curPos = len')
    p=And(cap>0,between(c,0,cap),n>0,n<=MAX,cap<=MAX)
    def write(m):
        fast=And(n<cap,n<=cap-c+int(m))
        held=If(fast,c+n,If(n>=cap,0,n))
        sent=If(fast,0,c+If(n>=cap,n,0))
        return And(between(held,0,cap),held+sent==c+n)
    b.check('output_write_conservation',p,write,'overstate buffer room')
    b.check('output_direct_bypass',p,lambda m:
        Implies(n>=cap,If(And(c>0,Not(m)),c,0)+n==c+n),'bypass pending flush')
    b=Body(f,'writeByte').need('if (curPos == outBufSize) { flushOutBuf() } outBuf[curPos] = v curPos++')
    b.check('output_single_byte_rollover',p,lambda m:
        between(If(c==cap+int(m),0,c)+1,1,cap),'flush only beyond capacity')
    b=Body(f,'flushOutBuf').need('if (curPos > 0)','curPos == outBuf.size','outputStream.write(outBuf)','outputStream.write(outBuf.slice(0, curPos))','curPos = 0')
    b.check('output_flush_exact_prefix',between(c,0,cap),lambda m:
        If(c>0,If(Or(c==cap,m),cap,c),0)==c,'write capacity on partial flush')
    b=Body(f,'reset').need('if (!_closed) { flush() } outputStream = output curPos = 0 _closed = false')
    closed=Bool('closed')
    b.check('output_rebind_isolation',between(c,0,cap),lambda m:
        And(If(Not(closed),c,0)+If(closed,c,0)==c,If(And(closed,m),c,0)==0),'carry stale cursor from closed stream')
    f='io/byte_buffer'
    b=Body(f,'seek',312).need('case End(offset) => this.start + this._length + offset','if (pos < 0)','this._length += this.start - pos this.start = pos')
    b.check('bytebuffer_seek_preserves_end',And(between(c,0,MAX),between(c+a,0,MAX),between(n,0,MAX)),lambda m:
        And(between(a+c-n,-MAX,MAX),n+a+(0 if m else c)-n==c+a),'omit original start in length adjustment')
    b=Body(f,'setLength').need('if (length > size) { grow(length)','if (start > length) { start = length } _length = length - start')
    b.check('bytebuffer_truncation_clamp',And(c>=0,n>=0),lambda m:
        between(n-If(And(c>n,Not(m)),n,c),0,n),'omit cursor clamp')
    b=Body(f,'reserve',257).need('_length >= 0 && myData.size - start - _length >= additional','_length < 0 && myData.size - start >= additional','checkGrowSize(myData.size, additional)','checkGrowSize(this.start, additional)')
    b.check('bytebuffer_sparse_reserve',And(n>=0,c>=0,between(c+a,0,cap)),lambda m:
        Or(And(a>=0,cap-c-a>=n),And(a<0,cap-c-(a if m else 0)>=n))==
        (If(c>c+a,c,c+a)+n<=cap),'include negative remaining length as free space')

def paths():
    f='fs/path'
    b=Body(f,'join',223).need('if (path.isEmpty())','if (isSlash(_rawPath[_rawPath.size - 1])) { return this }','let joined = _rawPath + SLASH_STRING','if (isAbsolutePath(path))','throw FSException','let addSlash = !isSlash(_rawPath[_rawPath.size - 1])','joinPathStrings(_rawPath, path, addSlash)')
    slash,absolute=Bools('ends_in_separator absolute')
    n,r,k,start,root,l,prev=Ints('length right old start root segment previous')
    p=And(n>=1,r>=0,n+r<MAX)
    b.check('path_join_single_separator',And(p,Not(absolute)),lambda m:
        If(r==0,If(slash,n,n+1),n+If(Or(Not(slash),m),1,0)+r)+If(slash,1,0)==n+r+1,'always add separator for nonempty right side')
    b=Body('fs/utils','joinPathStrings')
    yes,no=b.nums('let slashLen = if (addSlash) { # } else { # }')
    b.need('leftLen + slashLen + rightLen','leftRaw.copyTo(buf, 0, 0, leftLen)','buf.setUnchecked(leftLen, PATH_SEPARATOR_BYTE)','rightRaw.copyTo(buf, 0, leftLen + slashLen, rightLen)')
    add=Bool('add')
    b.check('path_join_disjoint_spans',And(p,r>0),lambda m:
        And(n+If(add,yes,no)+r<=MAX,n+If(add,0 if m else yes,no)>If(add,n,n-1)),'overwrite inserted separator')
    b=Body(f,'normalize').need('var (left, right, newIdx) = (rootLen, rootLen, rootLen)','if (!isSlash(_rawPath[right])) { right++ continue }','normalizePart(raw, left, right - left','right++ left = right','if (left < right)','normalizePart(raw, left, right - left')
    b.check('path_separator_scan_induction',And(root>=0,root<=start,start<=r,r<n,between(k,root,r)),lambda m:
        And(r+1<=n,If(slash,r+int(not m),start)<=r+1,Implies(slash,k<r+int(not m))),'reuse separator as left boundary')
    b=Body(f,'normalizePart').need("len == 0 || (len == 1 && raw[start] == b'.')","len == 2 && raw[start] == b'.' && raw[start + 1] == b'.'","return processDotDot","if (pos != rootLen)","pos++","raw.copyTo(newPath, start, pos, len) return pos + len")
    first,second=Bools('dot0 dot1')
    b.check('path_dot_dispatch',l>=0,lambda m:
        If(Or(l==0,And(l==1,first)),0,If(And(l==2,first,Or(second,m)),1,2))==
        If(And(l==2,first,second),1,If(Or(l==0,And(first,l==1)),0,2)),'classify .x as parent')
    b.check('path_append_frontier',And(root>=0,k>=root,Or(And(k==root,k<=start),k<start),l>0,start+l<=n),lambda m:
        between(k+If(Or(k!=root,m),1,0)+l,root+1,start+l),'insert extra separator at root')
    b=Body(f,'processDotDot').need('newIdx == rootLen','rootLen > 0 && isSlash(newPath[rootLen - 1])','return newIdx','return newIdx + 2','while (prev >= rootLen)','skipPrevSlash = true','prev--','prev + 3 == newIdx','return newIdx + 3','if (skipPrevSlash) { prev } else { prev + 1 }')
    b.check('path_parent_at_root',And(root>=0,k==root,Implies(slash,root>0)),lambda m:
        If(And(root>0,Or(slash,m)),k,k+2)==If(slash,root,root+2),'suppress parent after unslashed volume')
    b.check('path_parent_removes_one',And(root>=0,between(prev,root-1,k-2)),lambda m:
        between(If(prev>=root,prev,prev+int(not m)),root,k-1),'return search sentinel')
    b.check('path_parent_chain_capacity',And(root>=0,k>root,prev+3==k,prev>=root-1,start>=k+1,start+2<=n),lambda m:
        k+3+int(m)<=n,'append four for slash and two dots')

def sockets():
    f='net/socket_state'
    def constant(name): return uint(re.search(name+r': UInt\d+ = (\w+)',source(f))[1])
    mask,sm,shift=map(constant,['COUNTER_MASK','NATIVE_STATE_MASK','NATIVE_STATE_SHIFT'])
    b=Body(f,'useCounter').need('value & COUNTER_MASK','(newValue & !COUNTER_MASK) != 0','incrementFailed()','value = (value & !COUNTER_MASK) | newValue')
    v,u=BitVecs('socket new',32)
    b.check('socket_counter_field',u&~mask==0,lambda m:
        ((v&(~mask if not m else mask))|u)==Concat(Extract(31,25,v),low(u,25)),'invert preservation mask')
    b=Body(f,'nativeStateNum').need('(value & NATIVE_STATE_MASK) >> NATIVE_STATE_SHIFT','(value & !NATIVE_STATE_MASK) | ((newValue << NATIVE_STATE_SHIFT) & NATIVE_STATE_MASK)')
    b.check('socket_state_isolation',ULE(u,3),lambda m:
        ((v&~sm)|((u<<(shift+int(m)))&sm))==Concat(Extract(31,27,v),low(u,2),low(v,25)),'shift state into failed flag')
    b=Body(f,'nativeState').need('case SocketClosing => STATE_CLOSING_CODE','case SocketDisposed => STATE_DISPOSED_CODE','if (nativeStateNum > newValue)','throw IllegalArgumentException','nativeStateNum = newValue')
    st=LShR(v&sm,shift)
    b.check('socket_shutdown_monotonicity',And(UGE(st,2),ULE(u,3)),lambda m:
        UGE(If(And(UGT(st,u),Not(m)),st,u),2),'permit backward transition')
    f='net/ip_prefix'
    b=Body(f,'IPv4Prefix.netmaskBits')
    bits=b.num('checkedShl(# - UInt64(_prefixLength))')
    Body(f,'IPv4Prefix.hostmaskBits').need('UInt32.Max.checkedShr(UInt64(_prefixLength)).getOrDefault({=> 0})')
    plen=BitVec('prefix',32)
    host=LShR(bv(-1,32),plen)
    net=bv(-1,32)<<(bits-plen)
    b.check('ipv4_prefix_partition',ULE(plen,32),lambda m:
        ((bv(-1,32)<<(bits-plen+int(m)))^host)==bv(-1,32),'omit last network bit')
    b=Body(f,'contains',133).need('this.network() <= rhs && rhs <= this.broadcast()')
    Body(f,'IPv4Prefix.network').need('_ip.toBits() & netmaskBits()')
    Body(f,'IPv4Prefix.broadcast').need('_ip.toBits() | hostmaskBits()')
    b.check('ipv4_membership_by_prefix',ULE(plen,32),lambda m:
        And(ULE(v&net,u),ULT(u,v|host) if m else ULE(u,v|host))==((u&net)==(v&net)),'exclude broadcast endpoint')
    b=Body(f,'IPv4Prefix.overlaps').need('rhs.contains(this._ip) || rhs.contains(this.broadcast()) || this.contains(rhs._ip) || this.contains( rhs.broadcast())')
    l,x,h,r,y,t=Ints('left ip last peer other end')
    b.check('prefix_overlap_interval',And(between(x,l,h),between(y,r,t)),lambda m:
        Or(between(x,r,t),between(h,r,t),between(y,l,h),And(Not(m),between(t,l,h)))==And(l<=t,r<=h),'drop peer upper endpoint')


def sync():
    f='sync/atomic'
    b=Body(f,'AtomicInt64.compareAndSwap',441).need('compareAndSwap<AtomicInt64, Int64>(this, old, new, atomicSeqCst, atomicSeqCst)')
    old,new,cur=BitVecs('old new current',64)
    # Assume the intrinsic is an indivisible conditional exchange; verify wrapper
    # argument order by the observable result and current value after the call.
    def cas(m):
        expected,desired=(new,old) if m else (old,new)
        ok=cur==expected
        nxt=If(ok,desired,cur)
        return And(Implies(ok,nxt==new),Implies(Not(ok),And(nxt==cur,cur!=old)))
    b.check('atomic_cas_linearization',True,cas,'exchange expected and desired')
    b=Body(f,'AtomicUInt64.fetchAdd',884).need('fetchAdd<AtomicUInt64, UInt64>(this, val, atomicSeqCst)')
    first,second,base=Ints("first second base")
    def tickets(m):
        next_base=base-first if m else base+first
        return And(next_base>base,next_base+second<=2**64-1,
                   next_base+second-base==first+second)
    b.check('atomic_ticket_intervals',And(base>=0,first>0,second>0,base+first+second<2**64),tickets,'substitute fetchSub for first reservation')
    b=Body(f,'AtomicInt64.fetchSub',463).need('fetchSub<AtomicInt64, Int64>(this, val, atomicSeqCst)')
    b.check('atomic_debit_nonnegative',And(first>=0,second>=0,first<=base,second<=base-first,base<=MAX),lambda m:
        between(base-first+(second if m else -second),0,base-first),'credit second debit')
    b=Body(f,'AtomicOptionReference.compareAndSwap',1147).need('match (old) { case Some(v) => Option<Object>.Some(v) case _ => Option<Object>.None }','match (new) { case Some(v) => Option<Object>.Some(v) case _ => Option<Object>.None }','atomicSeqCst, atomicSeqCst')
    ref,slot,second=Ints('ref slot second')
    # None is 0. Some references have strictly positive identities.
    b.check('atomic_option_publish_once',And(slot>=0,ref>0,second>0),lambda m:
        If(If(slot==0,0 if m else ref,slot)==0,second,If(slot==0,0 if m else ref,slot))==If(slot==0,ref,slot),'erase Some on first insertion')
    b=Body(f,'AtomicOptionReference.swap',1127).need('swap<AtomicOptionReference<T>, Option<T>>(this, val, atomicSeqCst)')
    def take_twice(m):
        after_first=slot if m else IntVal(0)
        return And(If(slot>0,1,0)+If(after_first>0,1,0)<=1,slot+after_first==slot)
    b.check('atomic_option_single_take',slot>=0,take_twice,'load instead of exchange with None')
    f='sync/semaphore'
    n,amount,cap,waiters=Ints('permits amount capacity waiters')
    inv=And(between(n,0,cap),between(amount,0,cap),cap<=MAX)
    b=Body(f,'acquire').need('amount < 0 || amount > initValue','synchronized(monitor)','while (countValue.load() < amount)','waiters++ try { monitor.wait() } finally { waiters-- }','countValue.fetchSub(amount)')
    observed=Int('before_sleep')
    b.check('semaphore_recheck_after_wake',And(inv,between(observed,0,cap),observed<amount),lambda m:
        Implies(Or(m,n>=amount),between(n-amount,0,cap)),'fall through on spurious wake')
    b.check('semaphore_waiter_balance',And(between(waiters,0,MAX-1),n<amount,inv),lambda m:
        And(waiters+1<=MAX,waiters+1-int(not m)==waiters),'omit finally decrement')
    b=Body(f,'tryAcquire').need('amount < 0 || amount > initValue','if (countValue.load() < amount) { return false } else { countValue.fetchSub(amount) return true }')
    def try_acquire(m):
        ok=n>=amount+int(m)
        nxt=If(ok,n-amount,n)
        return And(between(nxt,0,n),Implies(Not(ok),And(nxt==n,amount>n)),Implies(ok,nxt+amount==n))
    b.check('semaphore_try_exact',inv,try_acquire,'refuse exact fit')
    b=Body(f,'release').need('let oldValue = countValue.load()','if (amount > initValue - oldValue) { countValue.store(initValue) } else { countValue.store(oldValue + amount) }','if (waiters > 0) { monitor.notifyAll()')
    def release(m):
        saturated=amount>cap-(0 if m else n)
        v=If(saturated,cap,n+amount)
        return And(between(v,n,cap),Or(v==cap,v==n+amount),v<=n+amount)
    b.check('semaphore_saturating_release',inv,release,'compare against full capacity')
    b.check('semaphore_wake_eligible',And(inv,waiters>0,n<cap,amount>0),lambda m:
        Implies(n+amount>=cap,waiters>int(m)),'skip lone waiter notification')
    b=Body('sync/sync_counter','dec').need('let cur = countValue.load()','if (cur <= 0) { return }','countValue.compareAndSwap(cur, cur - 1)','if (cur == 1) { syncList.notifyAll() }')
    p=And(n>=0,n<=MAX,between(observed,0,n))
    def dec(m):
        return If(And(n>0,Or(n==observed,m)),n-1,observed)
    b.check('counter_stale_read_retry',p,lambda m:
        And(between(dec(m),0,observed),Implies(n!=observed,dec(m)==observed)),'replace CAS with store')
    b.check('counter_zero_notification',p,lambda m:
        And(n==observed,n==1+int(m))==And(observed>0,dec(False)==0),'notify on penultimate transition')
    b=Body('sync/sync_counter','waitUntilZero').need('syncList.waitIf({=> countValue.load() > 0}, timeout: timeout)')
    reg=Body('sync/sync_list','waitIf').need('if (!pred()) { return }','synchronized(m)','hasWaiters.store(true)','if (!pred())','hasWaiters.store(false)','return','addWaiter(node)')
    b.check('counter_wait_predicate',p,lambda m:
        And(n>=int(not m),observed>=int(not m))==(observed!=0),'include zero in wait predicate')
    # Ordered events: publish < predicate recheck, zero store < notifier load.
    publish,test,zero,load=Ints('publish check zero load')
    reg.check('counter_wait_publication_order',And(zero<load,Distinct(publish,test,zero,load)),lambda m:
        Implies(And(publish>test if m else publish<test,test<zero),publish<load),'publish after predicate check')
    b=Body('sync/sync_list','NotifyOnce.notify').need('synchronized(m)','if (!notified && !abandoned) { notified = true condition.notify() return true } return false')
    notified,abandoned=Bools('notified abandoned')
    b.check('notify_timeout_exclusion',Not(And(notified,abandoned)),lambda m:
        Not(And(Or(notified,And(Not(notified),Or(Not(abandoned),m))),abandoned)),'ignore timeout abandonment')
    b=Body('sync/reentrant_mutex','unlock').need('let carrier = mutex checkMutexOwned(carrier) mutexUnlock(carrier)')
    Body('sync/mutex_cjnative','checkMutexOwned').need('if (!mutexCheckStatus(carrier)) { throwMutexNotOwned() }')
    depth,owner,caller=Ints('depth owner caller')
    lock=And(depth>=0,owner>=0,caller>0,(depth==0)==(owner==0))
    b.check('reentrant_unlock_owner',lock,lambda m:
        Implies(Or(owner==caller,m),And(depth-1>=0,owner==caller)),'omit ownership check')
    b=Body('sync/reentrant_mutex','tryLock').need('return mutexTryLock(mutex)')
    def reenter(m):
        acquired=Or(depth==0,owner==caller)
        report=Not(acquired) if m else acquired
        after=If(acquired,depth+1,depth)
        return And(Implies(report,And(after>0,Or(owner==0,owner==caller))),after-If(report,1,0)==depth)
    b.check('reentrant_try_unlock_balance',lock,reenter,'invert native acquisition result')
    b=Body('sync/mutex_cjnative','MutexCondition.waitUntil',138).need('let startTime = MonoTime.now()','while (!predicate())','if (spentTime >= timeoutNanos)','monitorWait(monitor, timeoutNanos - spentTime)','if (!success) { return predicate() }','spentTime = (MonoTime.now() - startTime).toNanoseconds()')
    elapsed,previous,timeout=Ints('elapsed last timeout')
    b.check('mutex_wait_budget',And(between(previous,0,elapsed),elapsed<timeout,timeout<=MAX),lambda m:
        between(timeout-(elapsed-previous if m else elapsed),1,timeout-previous),'restart clock on spurious wake')
