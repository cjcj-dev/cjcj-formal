"""Hand-written multi-step theorems: rt_sync, rt_net, rt_sched deque."""
from thm_a import th as _th, T as TA, K, eq, ult, ule, ne, futex, wakeall
from engine import *
T = []
def th(*a, **k): _th(*a, **k); T.append(TA.pop())
SP = 'rt_sync/src/sync_primitives.cj'; SS = 'rt_sync/src/sync_store.cj'; SL = 'rt_sync/src/sync_pool.cj'; FD = 'rt_net/src/schdfd.cj'; IW = 'rt_net/src/iouring_worker.cj'; IR = 'rt_net/src/iouring_ring.cj'; WD = 'rt_sched/work_deque.cj'
INV = 2**64 - 1
# ---- semaphore
U = lambda a: P(I(a), 'UInt32')
def sem(E, init, n, pre=3): E.st(0x100, init, 32); r = E.run([E.g(SP + ':semTryDec', U(0x100)) for _ in range(n)], preempt=pre); return sum(E.branch(x) for x in r), E.ld(0x100, 32)
th('sem_never_underflows', SP + ':semTryDec', 'cur > 0u32', 'cur >= 0u32', lambda E: E.check((lambda r: AND(r[0] == 1, eq(r[1], I(0, 32))))(sem(E, 1, 2))), '1 permit, 2 threads: one success, final 0')
th('sem_each_permit_taken_once', SP + ':semTryDec', 'prev == cur', 'prev != 0u32', lambda E: E.check((lambda r: AND(r[0] == 2, eq(r[1], I(0, 32))))(sem(E, 2, 3, 2))), '2 permits, 3 threads: exactly two successes')
def semw(E):
    E.sleep = []; E.woke = 0; E.st(0x100, 0, 32); E.st(0x104, 0, 32); E.ext['wakeSequence'] = wakeall(E)
    def waiter():
        while True:
            ok = yield from E.g(SP + ':semTryDec', U(0x100))
            if E.branch(ok): return True
            yield ('sync',); E.st(0x104, binop('+', E.ld(0x104, 32), I(1, 32)), 32); yield from futex(E, 0x100, I(0, 32)); yield ('sync',); E.st(0x104, binop('-', E.ld(0x104, 32), I(1, 32)), 32)
    E.run([waiter(), E.g(SP + ':semRelease', 0x100)], preempt=4); E.check(AND(eq(E.ld(0x100, 32), I(0, 32)), eq(E.ld(0x104, 32), I(0, 32))))
th('sem_release_no_lost_wakeup', SP + ':semRelease', '> 0u32', '> 1u32', semw, 'waiter (tryDec, waiters+1, futexWait) racing release always gets the permit')
# ---- mutex: owner +8, count +16, state +24, waitNative +40
M = 0x1000
def mx(E, own=INV, cnt=0, st=0):
    E.st(M + 8, own); E.st(M + 16, cnt); E.st(M + 24, st); E.st(M + 40, 0x7000); E.sem = 0
    def rel(*a): E.sem += 1
    E.ext.update({'currentTidU64': lambda: I(100 + E.cur), 'syncLockdepEnabled': lambda: False, 'semRelease': rel})
TLK, UNL = SP + ':syncMutexTryLock', SP + ':syncMutexUnlockCount'
def tl2(E): mx(E); r = E.run([E.g(TLK, M) for _ in range(2)], preempt=3); w = [E.branch(x) for x in r]; E.check(sum(w) == 1); E.check(AND(eq(E.ld(M + 8), I(100 + (0 if w[0] else 1))), eq(E.ld(M + 16), I(1)), eq(E.ld(M + 24), I(4))))
th('mutex_trylock_mutual_exclusion', TLK, 'MUTEX_STATE_LOCKED | MUTEX_STATE_STARVING)', 'MUTEX_STATE_STARVING | MUTEX_STATE_STARVING)', tl2, 'two threads: one owner, count 1, state LOCKED')
def tl3(E): c = bv('c'); mx(E, 100, c, 4); E.check(E.call(TLK, M)); E.check(AND(eq(E.ld(M + 16), binop('+', c, I(1))), eq(E.ld(M + 24), I(4))))
th('mutex_trylock_reentrant_counts', TLK, 'CJ_MUTEX_OFF_OWN_COUNT) + 1u64', 'CJ_MUTEX_OFF_OWN_COUNT) + 0u64', tl3, 'owner re-enters: count + 1, state untouched')
def tl4(E): s = bv('s'); mx(E, INV, 0, s); E.assume(ne(binop('&', s, I(2)), I(0))); E.check(NOT(E.call(TLK, M))); E.check(eq(E.ld(M + 24), s))
th('mutex_trylock_respects_starvation', TLK, 'MUTEX_STATE_LOCKED | MUTEX_STATE_STARVING)', 'MUTEX_STATE_LOCKED | MUTEX_STATE_LOCKED)', tl4, 'STARVING state: a newcomer cannot barge')
def tl5(E): s = bv('s'); E.assume(AND(eq(binop('&', s, I(7)), I(0)), eq(s, I(0)))); mx(E, INV, 0, s); E.check(E.call(TLK, M)); E.call(UNL, M, 1); E.check(AND(eq(E.ld(M + 8), I(INV)), eq(E.ld(M + 16), I(0)), eq(E.ld(M + 24), I(0)), E.sem == 0))
th('mutex_lock_unlock_restores_free_state', UNL, 'atomicFetchSubU64(statePtr, MUTEX_STATE_LOCKED)', 'atomicFetchSubU64(statePtr, MUTEX_STATE_WAITER_UNIT)', tl5, 'tryLock; unlock -> no owner, count 0, state 0, no wake')
def tl6(E): c, n = bv('c'), bv('n'); E.assume(AND(ult(I(0), n), ule(n, c))); mx(E, 100, c, 4); E.call(UNL, M, n); full = E.branch(eq(c, n)); E.check(AND(eq(E.ld(M + 16), binop('-', c, n)), eq(E.ld(M + 8), I(INV if full else 100)), eq(E.ld(M + 24), I(0 if full else 4))))
th('mutex_partial_unlock_keeps_ownership', UNL, 'oldCount > count', 'oldCount >= count', tl6, 'unlock n of c levels: released iff n = c')
def wk(E, flags): w = bv('w'); E.assume(AND(ult(I(0), w), ult(w, I(1 << 40)))); s = binop('+', binop('*', w, I(8)), I(flags | 4)); mx(E, 100, 1, s); E.call(UNL, M, 1); return w, E.ld(M + 24)
def wk1(E): w, s = wk(E, 0); E.check(AND(E.sem == 1, eq(s, binop('|', binop('*', binop('-', w, I(1)), I(8)), I(1)))))
def wk2(E): w, s = wk(E, 2); E.check(AND(E.sem == 1, eq(s, binop('|', binop('*', w, I(8)), I(2)))))
def wk3(E): w, s = wk(E, 1); E.check(AND(E.sem == 0, eq(s, binop('|', binop('*', w, I(8)), I(1)))))
th('mutex_unlock_wakes_one_and_accounts_it', UNL, '(rem - MUTEX_STATE_WAITER_UNIT) | MUTEX_STATE_SPINNING', 'rem | MUTEX_STATE_SPINNING', wk1, 'w waiters: one permit, waiter count w - 1, SPINNING set')
th('mutex_unlock_starving_hands_off', UNL, '(rem & MUTEX_STATE_STARVING) == 0u64', '(rem & MUTEX_STATE_STARVING) != 0u64', wk2, 'starving: one permit, waiter bookkeeping left to the woken waiter')
th('mutex_unlock_no_second_wake_while_spinning', UNL, 'MUTEX_STATE_LOCKED | MUTEX_STATE_SPINNING', 'MUTEX_STATE_LOCKED | MUTEX_STATE_LOCKED', wk3, 'a waiter is already awake: no extra permit')
def wk4(E): mx(E, 100, 1, 0x14); r = E.run([E.g(UNL, M, 1), E.g(TLK, M)], preempt=3); got = E.branch(r[1]); s = E.ld(M + 24); E.check(AND(E.sem == 1 or got, E.sem <= 1, eq(binop('&', s, I(4)), I(4 if got else 0)), eq(E.ld(M + 8), I(101 if got else INV))))
th('mutex_unlock_vs_trylock_barging', UNL, 'atomicCasBoolU64(statePtr, rem, next)', 'atomicExchangeU64(statePtr, next) != !0u64', wk4, 'unlock with waiters racing a barging tryLock: the new owner\'s LOCKED bit survives')
# ---- condition variable
CN, WS = SP + ':condNotifyNode', SP + ':wakeSequence'
def cv(E):
    E.sleep = []; E.woke = 0; E.st(0x100, 9, 32); E.st(0x104, 0, 32); E.ext['wakeSequence'] = wakeall(E); fl = [0]
    def waiter():
        yield ('lock', 0x900); E.locks[0x900] = 0; yield ('sync',); q = E.ld(0x100, 32); yield ('sync',); E.st(0x104, 1, 32); ready = fl[0]; yield ('sync',); del E.locks[0x900]
        while not ready:
            yield ('sync',)
            if E.branch(ne(E.ld(0x100, 32), q)): break
            yield from futex(E, 0x100, q)
        yield ('sync',); E.st(0x104, 0, 32)
    def notifier(): yield ('lock', 0x900); E.locks[0x900] = 1; fl[0] = 1; yield ('sync',); del E.locks[0x900]; yield from E.g(CN, 0x100, False)
    E.run([waiter(), notifier()], preempt=4); E.check(True)
th('cond_notify_no_lost_wakeup', CN, 'atomicFetchAddU32(seqPtr, 1u32)', 'atomicFetchAddU32(seqPtr, 0u32)', cv, 'predicate set under the mutex; notify after unlock: the waiter always leaves')
def cn(E, w, all_=False): E.calls = []; E.ext['wakeSequence'] = lambda p, a: E.calls.append((p, a)); E.st(0x104, w, 32); E.call(CN, 0x100, all_)
th('cond_notify_without_waiters_is_silent', CN, '> 0u32', '>= 0u32', lambda E: (cn(E, 0), E.check(E.calls == [])), 'no waiter registered -> no wake call')
th('cond_notify_all_reaches_everyone', CN, 'wakeSequence(seqPtr, true)', 'wakeSequence(seqPtr, false)', lambda E: (cn(E, 3, True), E.check(AND(len(E.calls) == 1, E.calls[0][1], eq(E.calls[0][0], I(0x100))))), 'notifyAll -> one broadcast on the sequence word')
def cnull(E): E.ext['wakeSequence'] = lambda *a: None; E.call(CN, 0, True); E.check(not E.cells)
th('cond_notify_null_node_touches_nothing', CN, 'waitNode == 0u64', 'waitNode == 1u64', cnull, 'condition without a wait node: no memory access')
def sq(E): v, a = bv('v', 32), bv('a', 32); E.st(0x200, 0x300); E.st(0x208, conv(a, 64)); E.st(0x300, v, 32); r = E.call(SP + ':sequenceChanged', 0x200); E.check(eq(eq(r, I(1)), ne(v, a)))
th('park_predicate_matches_sequence', SP + ':sequenceChanged', '{ 0u64 } else { 1u64 }', '{ 1u64 } else { 0u64 }', sq, 'parked fiber may resume iff the sequence moved')
def ws(E, act, one, all_):
    E.ev = []; f = lambda n, r=None: (lambda *a: (E.ev.append((n, a[0])), r)[1]); E.ext.update({'schedLiveIsActive': lambda: act, 'schedLiveWaitqueueWakeAll': f('qa', I(1, 32, True)), 'schedLiveWaitqueueWakeOne': f('q1', I(one, 32, True)), 'osAddrWakeAll32': f('oa', I(0, 32)), 'osAddrWakeOne32': f('o1', I(0, 32))}); E.call(WS, U(0x400), all_)
    return [n for n, _ in E.ev], E.ev
th('wake_one_fiber_does_not_wake_a_thread_too', WS, '== 0i32', '!= 0i32', lambda E: E.check(ws(E, True, 0, False)[0] == ['q1']), 'a parked fiber was woken -> no OS wake')
th('wake_one_falls_back_to_os_thread', WS, 'SYNC_NODE_OFF_TS', 'SYNC_NODE_OFF_NOW', lambda E: (lambda r: E.check(AND(r[0] == ['q1', 'o1'], eq(r[1][0][1], I(0x410)), eq(r[1][1][1], I(0x400)))))(ws(E, True, 1, False)), 'no parked fiber -> futex wake on the word; queue at node + 16')
th('wake_all_reaches_fibers_and_threads', WS, 'let _ = osAddrWakeAll32(word)', 'let _ = osAddrWakeOne32(word)', lambda E: E.check(ws(E, True, 0, True)[0] == ['qa', 'oa']), 'broadcast covers the wait queue and OS threads')
# ---- wait-node store
SB = 0x10000; NN, NF, NL, RU = [SS + ':' + x for x in ('nodeNew', 'nodeFree', 'nodeLink', 'retireUnlink')]
def store(E, *free):
    E.ext['syncPoolGet'] = lambda: I(SB); fl = list(free) + [0]; E.st(SB + 1160, fl[0])
    for a, b in zip(fl, fl[1:]): E.st(a + 104, b); E.st(a + 96, 5, 32)
def nn1(E): store(E, 0x3000, 0x4000); a = E.call(NN); E.check(AND(eq(a, I(0x3000)), *[eq(E.ld(0x3000 + i), I(0)) for i in range(0, 128, 8)])); E.call(NF, a); E.check(AND(eq(E.ld(SB + 1160), I(0x3000)), eq(E.ld(0x3000 + 104), I(0x4000))))
th('waitnode_reuse_starts_clean', NN, 'rawMemZero(node, NODE_BYTES)', '()', nn1, 'recycled node carries no stale BUSY/DEAD/waiter state')
def nn2(E): store(E, 0x3000, 0x4000); r = E.run([E.g(NN), E.g(NN)], preempt=3); E.check(AND(ne(r[0], r[1]), eq(E.ld(SB + 1160), I(0))))
th('waitnode_concurrent_alloc_distinct', NN, 'rawWriteU64(store + STORE_FREE_LIST, rawReadU64(node + NODE_NEXT))', 'rawWriteU64(store + STORE_FREE_LIST, node)', nn2, 'two allocators never share a node')
def nf2(E): store(E); E.run([E.g(NF, 0x3000), E.g(NF, 0x4000)], preempt=3); a = E.ld(SB + 1160); b = E.ld(E.conc(a) + 104); E.check(AND(eq(binop('+', a, b), I(0x7000)), eq(E.ld(E.conc(b) + 104) if b.v else I(1), I(0))))
th('waitnode_concurrent_free_keeps_both', NF, 'rawReadU64(store + STORE_FREE_LIST)', '0u64', nf2, 'two frees: both nodes on the free list')
def slab(E, err): store(E); E.ext.update({'sysMmap': lambda *a: O('MapRes', {}, ''), '.isErr': lambda o: err, '.valU64': lambda o: I(0x20000)}); return E.call(NN)
def nn3(E): r = slab(E, False); n = [r, E.ld(SB + 1160)]; n.append(E.ld(E.conc(n[1]) + 104)); E.check(AND(*[AND(ule(I(0x20000), x), ule(binop('+', x, I(128)), I(0x20000 + 384)), eq(binop('&', x, I(127)), I(0))) for x in n], *[ne(n[i], n[j]) for i in range(3) for j in range(i)], eq(E.ld(E.conc(n[2]) + 104), I(0))))
th('waitnode_slab_carving_disjoint', NN, 'off + NODE_BYTES', 'off + NODE_BUSY', nn3, 'slab of 3 nodes: aligned, disjoint, inside the mapping', consts={'NODE_SLAB_BYTES': 384})
th('waitnode_alloc_failure_releases_lock', NN, 'storeUnlock(store + STORE_FREE_LOCK)', '()', lambda E: (E.check(eq(slab(E, True), I(0))), E.check(not E.locks)), 'mmap failure: returns 0 and the free-list lock is not left held')
def nl(E): store(E); E.st(SB + 1032, 0); E.run([E.g(NL, 0x3000, 1032), E.g(NL, 0x4000, 1032)], preempt=3); a = E.ld(SB + 1032); E.check(AND(eq(binop('+', a, E.ld(E.conc(a) + 104)), I(0x7000)), not E.locks))
th('waitnode_concurrent_link_keeps_both', NL, 'rawReadU64(store + listOff)', '0u64', nl, 'two links: both nodes on the live list')
def ru(E):
    ns = (0x3000, 0x4000, 0x5000); E.st(0x100, ns[0]); d = [bv('dead%d' % i, 32) for i in range(3)]; b = [bv('busy%d' % i, 32) for i in range(3)]; E.ext['nodeBusy'] = lambda n: E.ld(binop('+', n, I(96)), 32)
    for i, n in enumerate(ns): E.st(n + 104, (ns + (0,))[i + 1]); E.st(n + 116, d[i], 32); E.st(n + 96, b[i], 32)
    h = E.conc(E.call(RU, 0x100)); gone = []; keep = []; c = E.conc(E.ld(0x100))
    while h: gone.append(h); h = E.conc(E.ld(h + 120))
    while c: keep.append(c); c = E.conc(E.ld(c + 104))
    return ns, d, b, gone, keep
def ru1(E): ns, d, b, g, k = ru(E); E.check(AND(sorted(g + k) == list(ns), *[eq(AND(ne(d[i], I(0, 32)), eq(b[i], I(0, 32))), n in g) for i, n in enumerate(ns)]))
def ru2(E): ns, d, b, g, k = ru(E); E.check(AND(*[eq(E.ld(n + 116, 32), I(0, 32)) for n in ns]))
th('waitnode_retire_never_takes_busy_node', RU, 'dead && nodeBusy(node) == 0u32', 'dead', ru1, '3-node list, symbolic DEAD/BUSY: unlinked iff dead and not busy, nothing lost')
th('waitnode_retire_clears_dead_marks', RU, 'rawWriteU32(node + NODE_DEAD, 0u32)', '()', ru2, 'a survivor needs a fresh dead mark from the next cycle')
PINM, UNP = SS + ':livePinMutex', SS + ':liveUnpinMutex'
def pin(E, node): E.hk = []; E.ext.update({'schedLiveIsActive': lambda: True, 'liveLoad64': lambda a: I(node), 'liveHook': lambda *a: (E.hk.append(a), I(0x40))[1], 'nodeBusy': lambda n: E.ld(binop('+', n, I(96)), 32)}); E.st(0x3000 + 96, 0, 32); return E.call(PINM, 0x900)
def pn1(E): p = pin(E, 0x3000); E.check(eq(E.ld(0x3060, 32), I(1, 32))); E.call(UNP, p); E.check(AND(eq(E.ld(0x3060, 32), I(0, 32)), E.hk == []))
def pn2(E): p = pin(E, 0); E.call(UNP, p); E.check(AND(len(E.hk) == 2, eq(E.hk[1][1], I(0x40)) if len(E.hk) == 2 else False))
def pn3(E): p = pin(E, 0x3000); E.st(0x100, 0x3000); E.st(0x3000 + 104, 0); E.st(0x3000 + 116, 1, 32); E.check(AND(eq(E.call(RU, 0x100), I(0)), eq(E.ld(0x100), I(0x3000))))
th('mutex_pin_unpin_balanced', UNP, 'atomicFetchSubU32(', 'atomicFetchAddU32(', pn1, 'pin; unpin -> BUSY back to 0')
th('mutex_pin_frame_root_token_round_trip', UNP, 'pin ^ PIN_FRAME_ROOT', 'pin', pn2, 'unpin pops exactly the frame that pin pushed')
th('mutex_pin_blocks_retirement', PINM, '1u32)', '0u32)', pn3, 'a pinned node marked dead is not unlinked')
# ---- sync node pool
SA, SF = SL + ':syncNodeAlloc', SL + ':syncNodeFree'
def pool(E, *free):
    k = lambda n: K(E, n, SL); E.ext.update({'syncPoolGet': lambda: I(SB), 'asmRtRootSlot': lambda *a: P(I(0x800), 'UInt64')}); E.st(0x800, SB); E.fl, E.iu, nx = SB + k('POOL_OFF_FREELIST'), SB + k('POOL_OFF_INUSE'), k('SYNC_NODE_OFF_NEXT'); fl = list(free) + [0]; E.st(E.fl, fl[0]); E.st(E.iu, 0); E.nx = nx
    for a, b in zip(fl, fl[1:]): E.st(a + nx, b)
def pl1(E): pool(E, 0x3000, 0x4000); a = E.call(SA); E.check(eq(E.ld(E.iu), I(1))); E.call(SF, a); E.check(AND(eq(E.ld(E.iu), I(0)), eq(E.ld(E.fl), a), eq(E.ld(E.conc(a) + E.nx), I(0x4000))))
th('syncpool_inuse_balanced', SF, 'POOL_OFF_INUSE) - 1u64', 'POOL_OFF_INUSE) - 0u64', pl1, 'alloc; free -> in-use 0 and list restored')
def pl2(E): pool(E, 0x3000, 0x4000); r = E.run([E.g(SA), E.g(SA)], preempt=3); E.check(AND(ne(r[0], r[1]), eq(E.ld(E.iu), I(2)), eq(E.ld(E.fl), I(0))))
th('syncpool_concurrent_alloc_distinct', SA, 'rawWriteU64(pool + POOL_OFF_FREELIST, next)', 'rawWriteU64(pool + POOL_OFF_FREELIST, head)', pl2, 'two allocators: different nodes, in-use 2')
def pl3(E): pool(E, 0x3000); r = E.run([E.g(SA), E.g(SF, 0x5000)], preempt=3); f = E.ld(E.fl); E.check(AND(eq(binop('+', r[0], f), I(0x8000)), eq(E.ld(E.conc(f) + E.nx), I(0)), eq(E.ld(E.iu), I(0))))
th('syncpool_alloc_vs_free_conserves_nodes', SF, 'rawWriteU64(pool + POOL_OFF_FREELIST, node)', 'rawWriteU64(pool + POOL_OFF_FREELIST, head)', pl3, 'alloc racing free: every node is either owned or listed')
def pl4(E):
    pool(E); E.ext.update({'sysMmap': lambda *a: O('MapRes', {}, ''), '.isErr': lambda o: False, '.valU64': lambda o: I(0x20000)}); sz = K(E, 'SYNC_NODE_BYTES', SL); n = [E.call(SA) for _ in range(3)]
    E.check(AND(*[OR(ule(binop('+', n[i], I(sz)), n[j]), ule(binop('+', n[j], I(sz)), n[i])) for i in range(3) for j in range(i)], eq(E.ld(E.fl), I(0))))
th('syncpool_grow_carves_disjoint_nodes', SL + ':syncPoolGrowLocked', 'i * SYNC_NODE_BYTES', 'i * SYNC_NODE_OFF_BUSY', pl4, 'grow, then three allocs: nodes do not overlap', consts={'SYNC_SLAB_NODES': 3})
# ---- fd table entry: ref +0, pd +8, rlock +32, wlock +36, active +52, close queue +128
CL = 1 << 63; EN = 0x2000; PN, CE, DR, LE, UE, DN = [FD + ':' + x for x in ('schdfdPin', 'closeEntry', 'schdfdDropRef', 'schdfdLockEntry', 'schdfdUnlockEntry', 'schdfdDrained')]
def fd(E, ref=1, act=5):
    E.st(EN, ref); E.st(EN + 8, 0x9000); E.st(EN + 48, 7, 32); E.st(EN + 52, act, 32); E.wq = 0; E.pdw = 0; E.sleep = []; E.woke = 0
    def w1(*a):
        E.wq += 1
        for m in E.sleep: m[0] = True
        return I(0, 32, True)
    def pw(*a): E.pdw += 1
    E.ext.update({'schedLiveWaitqueueWakeOne': w1, 'schdfdWake': pw, 'signalRingCloseForFd': lambda *a: None, 'schedLiveWaitqueueGetWaitNum': lambda *a: I(0, 32), 'fdWaitQueue': lambda *a: I(0x7000), 'schedOnWorker': lambda: False, 'syncEnterSaferegion': lambda: I(0), 'syncLeaveSaferegion': lambda *a: None})
ok0 = lambda r: E_ok(r)
def E_ok(r): return eq(r, I(0, 32, True))
def f1(E): fd(E); E.call(CE, EN); E.check(NOT(E_ok(E.call(PN, EN)))); E.check(eq(E.ld(EN), I(CL | 1)))
th('fd_pin_after_close_fails', PN, '(old & SCHDFD_CLOSING_BIT) != 0u64', 'false', f1, 'close; pin -> CLOSING, reference count unchanged')
def f2(E): fd(E); r = E.run([E.g(PN, EN), E.g(CE, EN)], preempt=3); E.check(eq(E.ld(EN), I(CL | (2 if E.branch(E_ok(r[0])) else 1))))
th('fd_pin_racing_close_keeps_exact_count', PN, 'atomicCasValU64(refPtr, old, old + 1u64) == old', 'atomicExchangeU64(refPtr, old + 1u64) == old', f2, 'final ref = CLOSING | (1 + successful pins)')
def f3(E):
    fd(E)
    def reuse(): yield ('sync',); E.st(EN + 52, 9, 32)
    r = E.run([E.g(PN, EN), reuse()], preempt=3); E.check(eq(E.ld(EN), I(2 if E.branch(E_ok(r[0])) else 1)))
th('fd_pin_generation_change_drops_reference', PN, 'schdfdDropRef(entry)', '()', f3, 'slot recycled during pin: error and no leaked reference')
def f4(E): p = bv('r'); E.assume(AND(ult(I(0), p), ne(p, I(CL)))); fd(E, p); E.call(DR, EN); E.check(eq(E.wq == 1, eq(p, I(CL | 2))))
th('fd_last_user_wakes_closer', DR, 'SCHDFD_CLOSING_BIT | 2u64', 'SCHDFD_CLOSING_BIT | 1u64', f4, 'wake iff closing and only the table reference remains')
def f5(E): fd(E, CL | 3); E.run([E.g(DR, EN), E.g(DR, EN)], preempt=3); E.check(AND(E.wq == 1, eq(E.ld(EN), I(CL | 1))))
th('fd_two_last_users_one_wake', DR, 'prev ==', 'prev >=', f5, 'two racing drops: exactly one wake')
def f6(E):
    fd(E, 2)
    def closer():
        yield from E.g(CE, EN)
        while True:
            d = yield from E.g(DN, EN)
            if E.branch(eq(d, I(1))): return True
            me = [False]; d = E.call(DN, EN)        # the wait queue re-checks the predicate under its own lock
            if not E.branch(eq(d, I(1))): E.sleep.append(me); yield ('wait', lambda: me[0])
    E.run([closer(), E.g(DR, EN)], preempt=4); E.check(eq(E.ld(EN), I(CL | 1)))
th('fd_close_waits_for_users_without_deadlock', DN, 'refs <= 1u64', 'refs == 0u64', f6, 'closer parks until drained; the last drop always releases it')
def f7(E): fd(E); E.run([E.g(CE, EN), E.g(CE, EN)], preempt=3); E.check(AND(E.pdw == 2, eq(E.ld(EN), I(CL | 1))))
th('fd_double_close_wakes_once', CE, '{ return }', '{ break }', f7, 'two closers: one wins and wakes reader and writer once')
def f8(E): fd(E); r = E.call(LE, EN, I(1, 32)); E.check(E_ok(r)); E.check(eq(E.ld(EN), I(2))); E.call(UE, EN, I(1, 32)); E.check(AND(eq(E.ld(EN), I(1)), not E.locks))
th('fd_lock_unlock_balances_reference', UE, 'schdfdDropRef(entry)', '()', f8, 'lock; unlock -> ref restored, lock free')
def f9(E): fd(E); r = E.run([E.g(LE, EN, I(1, 32)), E.g(CE, EN)], preempt=3); o = E.branch(E_ok(r[0])); E.check(AND(eq(E.ld(EN), I(CL | (2 if o else 1))), len(E.locks) == (1 if o else 0)))
th('fd_lock_racing_close_leaves_no_lock', LE, 'releaseFdLock(entry, lockOff)', '()', f9, 'error return holds neither the fd lock nor a reference')
def f10(E): fd(E); rd, wr = K(E, 'SCHDFD_EV_READ', FD), K(E, 'SCHDFD_EV_WRITE', FD); a, b = E.call(LE, EN, I(rd, 32)), E.call(LE, EN, I(wr, 32)); E.check(AND(E_ok(a), E_ok(b), len(E.locks) == 2))
th('fd_reader_does_not_block_writer', LE, '{ FD_OFF_WLOCK }', '{ FD_OFF_RLOCK }', f10, 'read and write directions use different locks')
def f11(E):
    fd(E); inn = [0]
    rd = K(E, 'SCHDFD_EV_READ', FD)
    def t():
        r = yield from E.g(LE, EN, I(rd, 32)); E.check(E_ok(r)); inn[0] += 1; E.check(inn[0] == 1); yield ('sync',); inn[0] -= 1; yield from E.g(UE, EN, I(rd, 32))
    E.run([t(), t()], preempt=2); E.check(AND(eq(E.ld(EN), I(1)), not E.locks))
th('fd_same_direction_mutual_exclusion', UE, '{ FD_OFF_RLOCK }', '{ FD_OFF_WLOCK }', f11, 'two users of one direction are serialised and both references return')
NS = 'schedMonotonicNanos'
def clk(E, *v): q = list(v); E.ext[NS] = lambda: conv(q.pop(0), 64, True)
def g1(E): n, t = bv('ns'), bv('t'); clk(E, t); E.assume(ne(n, I(INV))); r = E.call(FD + ':fdDeadline', n); E.check(AND(ne(r, I(INV)), OR(eq(r, binop('+', t, n)), eq(r, I(INV - 1)))))
th('fd_finite_timeout_never_becomes_infinite', FD + ':fdDeadline', 'ns >= !0u64 - now', 'ns > !0u64 - now', g1, 'finite ns -> deadline is not the "no deadline" sentinel')
def g2(E): d, t = bv('ddl'), bv('t'); clk(E, t); E.assume(ne(d, I(INV))); r = E.call(FD + ':fdRemaining', d); E.check(AND(ule(r, d), IMP(ule(d, t), eq(r, I(0)))))
th('fd_expired_deadline_has_no_time_left', FD + ':fdRemaining', 'ddl > now', 'ddl != now', g2, 'remaining = max(0, deadline - now)')
def g3(E): n, t, u = bv('ns'), bv('t'), bv('u'); E.assume(ule(t, u)); clk(E, t, u); E.assume(ne(n, I(INV))); E.check(ule(E.call(FD + ':fdRemaining', E.call(FD + ':fdDeadline', n)), n))
th('fd_remaining_never_exceeds_request', FD + ':fdDeadline', '{ now + ns }', '{ now + ns + 1u64 }', g3, 'remaining(deadline(ns)) <= ns under a monotonic clock')
# ---- io_uring operation slots (2 or 3 slots)
AL, RL = IW + ':allocOpSlot', IW + ':releaseOpSlot'
def io(E, n=3): E.kc['IO_ENTRIES'] = n; k = lambda x: K(E, x, IW); E.ft, E.ini, E.tb = 0x10000 + k('IO_OP_FREE_TOP'), 0x10000 + k('IO_OP_INIT_NEXT'), 0x10000 + k('IO_OP_TABLE'); E.st(E.ft, 0, 32); E.st(E.ini, 0, 32); [E.st(E.tb + 16 * i + 8, bv('gen%d' % i)) for i in range(n)]
def al(E, op=1): return E.call(AL, 0x10000, op)
def io1(E): io(E); a = al(E); E.call(RL, 0x10000, a[0]); b = al(E); E.check(AND(eq(a[0], b[0]), ne(a[1], b[1])))
th('uring_slot_reuse_changes_generation', RL, 'rawWriteU64(entryAddr + 8u64, nextGen)', 'rawWriteU64(entryAddr + 8u64, 0u64)', io1, 'a late CQE of the old operation cannot match the new one')
def io2(E): io(E); a, b = al(E), al(E); E.check(AND(ne(a[0], b[0]), ult(a[0], I(3)), ult(b[0], I(3))))
th('uring_two_operations_two_slots', AL, 'initNext + 1u32', 'initNext + 0u32', io2, 'outstanding operations never share a slot')
def io3(E): io(E, 2); al(E); al(E); r = al(E); E.check(AND(eq(r[0], I(INV)), eq(r[1], I(0)), 0 not in [0 if a >= E.tb + 32 and a < E.tb + 48 else 1 for a in E.cells]))
th('uring_slot_exhaustion_is_reported', AL, 'if (slotIdx >= IO_ENTRIES) { return (!0u64, 0u64) }', '', io3, 'full table -> no slot, no write past the table')
def io4(E): io(E); a, b = al(E), al(E); E.call(RL, 0x10000, a[0]); E.call(RL, 0x10000, b[0]); c, d = al(E), al(E); E.check(AND(eq(c[0], b[0]), eq(d[0], a[0]), eq(E.ld(E.ft, 32), I(0, 32))))
th('uring_free_stack_returns_every_slot', RL, 'freeTop + 1u32', 'freeTop | 1u32', io4, 'two releases -> both slots come back, LIFO')
def io5(E): io(E); before = dict(E.cells); i = bv('i'); E.assume(AND(ule(I(3), i), ult(i, I(8)))); E.call(RL, 0x10000, i); E.check(before.keys() == E.cells.keys() and eq(E.ld(E.ft, 32), I(0, 32)))
th('uring_out_of_range_release_ignored', RL, 'slotIdx >= IO_ENTRIES', 'slotIdx > IO_ENTRIES', io5, 'release(i >= entries) touches nothing')
def io6(E): g = bv('g'); mk = K(E, 'URING_UD_GEN_MASK', IR); r = E.call(IR + ':ioUringNextGen', g); E.check(AND(ule(I(1), r), ule(r, I(mk)), ne(r, binop('&', g, I(mk)))))
th('uring_generation_nonzero_and_fresh', IR + ':ioUringNextGen', 'g >= URING_UD_GEN_MASK', 'g > URING_UD_GEN_MASK', io6, 'next generation is in 1..mask and differs from the current one')
def ps(E, nxt, fl):
    k = lambda x: K(E, x, IW); E.rs = 0
    def r(*a): E.rs += 1
    E.ext['rescanOwner'] = r; E.st(0x3000, nxt); s = 0x1000; E.st(s + k('ST_HEAD'), 0x3000); E.st(s + k('ST_TAIL'), 0x3000 if nxt == 0 else nxt); E.st(s + k('ST_FLAGS'), fl, 32); E.call(IW + ':popStream', s, 0x3000); return E.ld(s + k('ST_HEAD')), E.ld(s + k('ST_TAIL')), k('ST_ARMED')
def p1(E): h, t, _ = ps(E, 0, 0); E.check(AND(eq(h, I(0)), eq(t, I(0))));
def p2(E): f = bv('fl', 32); h, t, a = ps(E, 0, f); E.check(eq(E.rs == 1, eq(binop('&', f, I(a, 32)), I(0, 32))))
def p3(E): h, t, _ = ps(E, 0x4000, 0); E.check(AND(eq(h, I(0x4000)), eq(t, I(0x4000)), E.rs == 0))
th('uring_stream_drain_resets_tail', IW + ':popStream', 'ST_TAIL, 0u64', 'ST_TAIL, node', p1, 'last buffer popped -> no dangling tail pointer')
th('uring_stream_rearm_iff_disarmed', IW + ':popStream', '& ST_ARMED) == 0u32', '& ST_ARMED) != 0u32', p2, 'drained stream asks the owner to re-arm exactly when the multishot ended')
th('uring_stream_pop_keeps_rest', IW + ':popStream', 'next == 0u64', 'next != 0u64', p3, 'queue with more buffers keeps head, tail and arming')
# ---- work-stealing deque (capacity 4)
PB, PO, ST = [WD + ':' + x for x in ('pushBottom', 'popBottom', 'stealTop')]; Q = P(I(0x1000), 'WorkStealDeque')
def dq(E, base=0, items=0):
    E.check(E.call(WD + ':dequeInit', Q, P(I(0x8000), 'UInt64'), 4)); E.t, E.b = E.call(WD + ':dequeTopPtr', Q).a, E.call(WD + ':dequeBottomPtr', Q).a; E.st(E.t, base); E.st(E.b, base)
    for i in range(items): E.check(E.call(PB, Q, 11 + i))
def okp(E, r): return E.branch(eq(r.f['ok'], True) if not isinstance(r.f['ok'], bool) else r.f['ok'])
def got(E, rs): return [E.conc(r.f['item']) for r in rs if ('ok' in r.f and okp(E, r)) or ('status' in r.f and E.branch(eq(r.f['status'], I(K(E, 'DEQUE_STEAL_SUCCESS', WD), 32))))]
def d1(E): dq(E, 2**63 - 1 - 8, 4); E.check(NOT(E.call(PB, Q, 99))); E.check(got(E, [E.call(ST, Q) for _ in range(5)]) == [11, 12, 13, 14])
th('deque_full_push_rejected_nothing_overwritten', PB, 'b - t >= Int64(ring.capacity)', 'b - t > Int64(ring.capacity)', d1, '4 items in a 4-slot ring: 5th push refused, thieves still get 11..14 in order')
def d2(E): dq(E, 6, 3); E.check(got(E, [E.call(PO, Q) for _ in range(4)]) == [13, 12, 11]); E.check(AND(eq(E.ld(E.t), E.ld(E.b))))
th('deque_owner_lifo_across_wraparound', PO, '} else {\n            atomicStoreI64(botPtr, b + 1', '} else {\n            atomicStoreI64(botPtr, b', d2, 'indices wrap the ring: LIFO order; an empty pop restores bottom')
def d3(E): dq(E, 3, 3); r = E.run([E.g(ST, Q), E.g(ST, Q), E.g(ST, Q)], preempt=1); g = got(E, r); E.check(len(set(g)) == len(g) and len(g) >= 1); E.check(eq(E.ld(E.t), I(3 + len(g))))
th('deque_three_thieves_no_duplicate', ST, '!atomicCasBoolI64(topPtr, t, t + 1)', 'atomicExchangeU64(CPointer<UInt64>(topPtr), UInt64(t + 1)) == !0u64', d3, 'three thieves: distinct items, top advanced once per success')
def d4(E):
    dq(E, 0, 2)
    def owner():
        o = []
        for op, a in ((PO, ()), (PO, ()), (PB, (21,)), (PB, (22,))): r = yield from E.g(op, Q, *a); o.append(r)
        return o
    r = E.run([E.g(ST, Q), owner()], preempt=1); g = got(E, [r[0]] + r[1][:2]); left = got(E, [E.call(ST, Q) for _ in range(3)]); E.check(sorted(g + left) == [11, 12, 21, 22])
th('deque_aba_pop_push_under_stalled_thief', PO, 'atomicCasBoolI64(topPtr, t, t + 1)', 'true', d4, 'thief stalled while the owner empties and refills the same slots: every item taken once')
def d5(E): dq(E); t, b = bv('t'), bv('b'); E.assume(AND(ult(t, I(1 << 62)), ult(b, I(1 << 62)))); E.st(E.t, t); E.st(E.b, b); r = E.call(WD + ':dequeApproxLen', Q); E.check(eq(r, binop('-', b, t) if E.branch(ult(t, b)) else I(0)))
th('deque_length_never_negative', WD + ':dequeApproxLen', 'b > t', 'b != t', d5, 'transient bottom < top reads as 0, not as 2^64 - 1')
