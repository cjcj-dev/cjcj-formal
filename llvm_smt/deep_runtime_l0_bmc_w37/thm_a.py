"""Hand-written multi-step theorems: rt_loader, rt_sched timers, rt_zgc, rt_zgc_cycle."""
from engine import *
from frame import Frame, at
T = []
def th(id, fn, old, new, h, txt, anchor=None, **kw): T.append(dict(id=id, fn=fn, old=old, new=new, h=h, txt=txt, anchor=anchor or fn, kw=kw))
def K(E, n, rel): return E.drive(Frame(E, at(rel), [{}], None).ev(('id', n))).v
FM = 'rt_loader/src/type_info_fast_map.cj'; TC = 'rt_loader/src/type_lookup_cache.cj'; PI = 'rt_loader/src/package_init.cj'; DL = 'rt_loader/src/dynamic_loader.cj'
TL = 'rt_sched/timer_live.cj'; ZF = 'rt_zgc/src/z_forwarding.cj'; ZM = 'rt_zgc/src/z_mark_stack.cj'; ZR = 'rt_zgc_cycle/src/z_remembered_set.cj'
ZP = 'rt_zgc_cycle/src/z_page_allocator.cj'; ZL = 'rt_zgc_cycle/src/z_relocate.cj'
ult = lambda a, b: binop('<', a, b); ule = lambda a, b: binop('<=', a, b); ne = lambda a, b: NOT(eq(a, b))
# ---- type info fast map (capacity 4)
def fm(E, n):
    t = 0x1000; k = lambda x: K(E, x, FM); E.st(t + k('TFM_TABLE_OFF_CAPACITY'), 4); E.st(t + k('TFM_TABLE_OFF_SLOTS'), 0x2000); E.st(t + k('TFM_TABLE_OFF_SIZE'), 0)
    for i in range(4): E.st(0x2000 + 8 * i, 0)
    es = []
    for i in range(n):
        e = 0x3000 + 0x100 * i; h, tt = bv('h%d' % i), bv('tt%d' % i); E.st(e + k('TFM_ENTRY_OFF_HASH'), h); E.st(e + k('TFM_ENTRY_OFF_TT'), tt); E.st(e + k('TFM_ENTRY_OFF_ARG_SIZE'), 0, 32); es.append((e, h, tt))
    return t, es, t + k('TFM_TABLE_OFF_SIZE')
def fm_find(E):
    t, es, _ = fm(E, 1); E.call(FM + ':tiFastMapInsertIntoTable', t, es[0][0]); E.check(eq(E.call(FM + ':tiFastMapFindInTable', t, es[0][1], es[0][2], I(0, 32), 0x9000), I(0x3000)))
def fm_two(E):
    t, es, _ = fm(E, 2); E.assume(ne(es[0][2], es[1][2]))
    for e in es: E.call(FM + ':tiFastMapInsertIntoTable', t, e[0])
    for e in es: E.check(eq(E.call(FM + ':tiFastMapFindInTable', t, e[1], e[2], I(0, 32), 0x9000), I(e[0])))
def fm_full(E):
    t, es, sz = fm(E, 1)
    for i in range(4): E.st(0x2000 + 8 * i, 0x7000 + i)
    E.check(eq(E.call(FM + ':tiFastMapInsertIntoTable', t, es[0][0]), I(0, 32))); E.check(AND(eq(E.ld(sz), I(0)), *[eq(E.ld(0x2000 + 8 * i), I(0x7000 + i)) for i in range(4)]))
def fm_size(E):
    t, es, sz = fm(E, 2)
    for e in es: E.call(FM + ':tiFastMapInsertIntoTable', t, e[0])
    E.check(eq(E.ld(sz), I(2)))
def fm_absent(E):
    t, es, _ = fm(E, 1); E.call(FM + ':tiFastMapInsertIntoTable', t, es[0][0]); q = bv('q'); E.assume(ne(q, es[0][2])); E.check(eq(E.call(FM + ':tiFastMapFindInTable', t, es[0][1], q, I(0, 32), 0x9000), I(0)))
def fm_race(E):
    t, es, _ = fm(E, 1); r = E.run([E.g(FM + ':tiFastMapInsertIntoTable', t, es[0][0]), E.g(FM + ':tiFastMapFindInTable', t, es[0][1], es[0][2], I(0, 32), 0x9000)]); E.check(OR(eq(r[1], I(0)), eq(r[1], I(0x3000))))
def fm_norm(E):
    c = bv('c'); E.assume(ule(c, I(1024))); r = E.call(FM + ':tiFastMapNormalizeCapacity', c); E.check(AND(ule(c, r), eq(binop('&', r, binop('-', r, I(1))), I(0)), OR(eq(r, I(8)), ult(binop('>>', r, I(1)), c))))
F_, I_ = FM + ':tiFastMapFindInTable', FM + ':tiFastMapInsertIntoTable'
th('fastmap_insert_then_find', F_, 'hash & (capacity - 1u64)', 'hash & capacity', fm_find, 'insert(e); find(key(e)) = e for every hash')
th('fastmap_colliding_keys_both_found', F_, '(slot + 1u64)', '(slot + 2u64)', fm_two, 'two distinct keys, any hashes: both found by linear probing')
th('fastmap_full_table_rejects', I_, '== 0u64', '!= 0u64', fm_full, 'insert into a full table returns 0 and changes no slot')
th('fastmap_size_counts_inserts', I_, 'rawReadU64(sizeAddr) + 1u64', 'rawReadU64(sizeAddr)', fm_size, 'two inserts -> size 2')
th('fastmap_absent_key_not_found', FM + ':tiFastMapEntryMatches', '|| rawReadU64(entry + TFM_ENTRY_OFF_TT) != tt', '', fm_absent, 'same hash, other type -> not found')
th('fastmap_lockfree_reader_sees_null_or_entry', I_, 'atomicStoreReleaseU64(slotPtr, entry)', 'atomicStoreReleaseU64(slotPtr, entry + 8u64)', fm_race, 'reader racing one insert gets 0 or the published entry')
th('fastmap_capacity_is_least_power_of_two', FM + ':tiFastMapNormalizeCapacity', '<< 1u64', '<< 2u64', fm_norm, 'cap <= 1024: result is the least power of two >= max(8, cap)')
# ---- type lookup cache
def tag_exact(E):
    i, j = bv('i'), bv('j'); E.assume(AND(ult(i, I(65536)), ult(j, I(65536)))); m = E.call(TC + ':timTagMatches', E.call(TC + ':timOuterTag', i), E.call(TC + ':timOuterTag', j)); E.check(eq(m if not isinstance(m, bool) else m, eq(i, j)))
def tag_oob(E):
    i, j = bv('i'), bv('j'); E.assume(AND(ule(I(65536), i), ult(j, I(65536)))); a = E.call(TC + ':timOuterTag', i); E.check(eq(a, I(0))); E.check(NOT(E.call(TC + ':timTagMatches', a, E.call(TC + ':timOuterTag', j))))
def fill(E, ep, ti, v): return E.g(TC + ':timCacheFill', 0x1000, ep, ti, 7, v, False, 0, 0)
def cf_reader(E):
    for o, v in ((0, 2), (8, 100), (16, 7), (24, 1000)): E.st(0x1000 + o, v)
    def rd():
        o = []
        for a in (0x1000, 0x1008, 0x1018, 0x1000): yield ('sync',); o.append(E.ld(a))
        return o
    r = E.run([fill(E, 4, 101, 1001), rd()], preempt=3)[1]; E.check(IMP(AND(eq(r[0], r[3]), ne(r[0], I(1))), OR(AND(eq(r[1], I(100)), eq(r[2], I(1000))), AND(eq(r[1], I(101)), eq(r[2], I(1001))))))
def cf_two(E):
    for o, v in ((0, 2), (8, 100), (16, 7), (24, 1000)): E.st(0x1000 + o, v)
    E.run([fill(E, 4, 101, 1001), fill(E, 4, 102, 1002)], preempt=3); a, b = E.ld(0x1008), E.ld(0x1018); E.check(OR(AND(eq(a, I(101)), eq(b, I(1001))), AND(eq(a, I(102)), eq(b, I(1002)))))
def cf_stale(E):
    s, e = bv('s'), bv('e'); E.assume(AND(ule(e, s), ult(I(1), e))); E.st(0x1000, s); E.st(0x1008, 5); E.drive(fill(E, e, 101, 9)); E.check(AND(eq(E.ld(0x1000), s), eq(E.ld(0x1008), I(5))))
th('typecache_outer_tag_injective', TC + ':timTagMatches', 'return tags == tag', 'return (tags & tag) != 0u64', tag_exact, 'for all i, j < 65536: tags match iff i = j')
th('typecache_outer_tag_out_of_range', TC + ':timOuterTag', '{ 0u64 }', '{ 1u64 }', tag_oob, 'index >= 65536 has tag 0 and matches no valid tag')
th('typecache_seqlock_reader_not_torn', TC + ':timCacheFill', 'stamp, 1u64) != stamp', 'stamp, stamp) != stamp', cf_reader, 'equal even stamps around the read -> (type, value) belong together')
th('typecache_two_writers_no_mixed_entry', TC + ':timCacheFill', 'stamp == 1u64 || ', '', cf_two, 'two racing fills leave one writer\'s complete entry')
th('typecache_older_epoch_cannot_overwrite', TC + ':timCacheFill', 'stamp >= epoch', 'stamp > epoch', cf_stale, 'stamp >= epoch -> slot unchanged')
# ---- package initialisation coordinator (3 waiters, 3 tokens)
PK = dict(consts={'PI_MAX_WAITERS': 3, 'PI_MAX_TOKENS': 3})
def pi(E, cs=(0, 0, 0)):
    E.st(0x1000 + 40, 0x2000); E.st(0x1000 + 48, 0x3000)
    for i, c in enumerate(cs): E.st(0x2000 + 16 * i, c); E.st(0x2008 + 16 * i, bv('s%d' % i))
    return 0x1000
def nz(E, *v): E.assume(AND(*[ne(x, I(0)) for x in v], *[ne(x, y) for i, x in enumerate(v) for y in v[:i]]))
S_, FN_, C_ = PI + ':piSetWaiterEdge', PI + ':piFindWaiterEdge', PI + ':piClearWaiterEdge'
def e_set(E): c = pi(E); a, s = bv('a'), bv('s'); nz(E, a, s); E.check(E.call(S_, c, a, s)); E.check(eq(E.call(FN_, c, a), s))
def e_dup(E):
    a, b, s = bv('a'), bv('b'), bv('s'); nz(E, a, b, s); c = pi(E, (0, a, b)); E.call(S_, c, a, s)
    E.check(AND(eq(E.ld(0x2000), I(0)), eq(E.ld(0x2010), a), eq(E.ld(0x2018), s), eq(E.ld(0x2028), bv('s2'))))
def e_clear(E): a, b = bv('a'), bv('b'); nz(E, a, b); c = pi(E, (b, a, 0)); E.call(C_, c, a); E.check(AND(eq(E.ld(0x2010), I(0)), eq(E.ld(0x2000), b), eq(E.call(FN_, c, a), I(0))))
def e_full(E):
    v = [bv('a'), bv('b'), bv('d'), bv('e')]; nz(E, *v); c = pi(E, v[:3]); E.check(NOT(E.call(S_, c, v[3], 5))); E.check(AND(*[eq(E.ld(0x2000 + 16 * i), v[i]) for i in range(3)]))
def cyc(E, n, close, st=1):
    ids = [bv('t%d' % i) for i in range(n)]; nz(E, *ids); c = pi(E, ids[1:] + [0] * (4 - n))
    for i in range(n): E.st(0x5000 + 0x100 * i + 16, ids[i]); E.st(0x5000 + 0x100 * i + 28, st, 32)
    for i in range(1, n): E.st(0x2008 + 16 * (i - 1), 0x5000 + 0x100 * ((i + 1) % n) if i < n - 1 or close else 0)
    return E.call(PI + ':piHasCycle', c, ids[0], 0x5100)
th('pkginit_edge_visible_after_set', S_, 'PI_W_STATE, stateAddr)\n        return true\n    }\n    return false', 'PI_W_STATE, 0u64)\n        return true\n    }\n    return false', e_set, 'setEdge(t, s); findEdge(t) = s', **PK)
th('pkginit_edge_updated_in_place', S_, 'c == caller', 'c == stateAddr', e_dup, 'existing edge is updated even when an earlier slot is free', **PK)
th('pkginit_edge_clear_frees_only_own_slot', C_, 'rawWriteU64(e + PI_W_CALLER, 0u64)', 'rawWriteU64(e + PI_W_CALLER, caller)', e_clear, 'clear frees this caller only', **PK)
th('pkginit_edge_table_full_fails_closed', S_, 'c == 0u64 && freeSlot', 'c != 0u64 && freeSlot', e_full, 'full table -> false, no edge overwritten', **PK)
th('pkginit_two_party_cycle_detected', PI + ':piHasCycle', 'owner == caller', 'owner == targetState', lambda E: E.check(cyc(E, 2, True)), 'A waits B, B waits A -> cycle', **PK)
th('pkginit_three_party_cycle_detected', PI + ':piHasCycle', 'hops < PI_MAX_WAITERS', 'hops < 1u64', lambda E: E.check(cyc(E, 3, True)), 'A -> B -> C -> A -> cycle', **PK)
th('pkginit_chain_without_edge_is_no_cycle', PI + ':piHasCycle', 'nextState == 0u64 ||', '', lambda E: E.check(NOT(cyc(E, 3, False))), 'open wait chain -> no cycle', **PK)
th('pkginit_finished_state_breaks_cycle', PI + ':piHasCycle', '!= PI_STATUS_INITIALIZING', '== PI_STATUS_INITIALIZING', lambda E: E.check(NOT(cyc(E, 3, True, 2))), 'edge to an INITIALIZED unit is not followed', **PK)
def futex(E, addr, seq, w=32):
    """futexWait(addr, seq): sleep only if *addr = seq; wake needs a later wake call."""
    yield ('sync',)
    if E.branch(eq(E.ld(addr, w), seq)):
        me = [False]; E.sleep.append(me); yield ('wait', lambda: me[0])
def wakeall(E):
    def f(*a):
        for m in E.sleep: m[0] = True
        E.woke += 1; return I(0, 32, True)
    return f
def pub(E):
    s = 0x1000; E.sleep = []; E.woke = 0; E.st(s + 28, 1, 32); E.st(s + 36, 9, 32); E.st(s + 16, 77); E.st(s + 32, 0, 32); E.ext['osAddrWakeAll32'] = wakeall(E)
    def waiter():
        while True:
            yield ('sync',); q = E.ld(s + 36, 32); yield ('sync',); st = E.ld(s + 28, 32)
            if E.branch(ne(st, I(1, 32))): break
            yield from futex(E, s + 36, q)
        yield ('sync',); return st, E.ld(s + 32, 32), E.ld(s + 16)
    return E.run([waiter(), E.g(PI + ':piPublish', s, I(3, 32), I(42, 32))], preempt=3)[0]
th('pkginit_publish_no_lost_wakeup', PI + ':piPublish', 'atomicFetchAddU32(futexPtr, 1u32)', '0u32', lambda E: (pub(E), E.check(True)), 'waiter (sequence, status, futexWait) always terminates')
th('pkginit_publish_payload_before_status', PI + ':piPublish', 'PI_U_FAILURE, failure', 'PI_U_FAILURE, 0u32', lambda E: E.check(eq(pub(E), (I(3, 32), I(42, 32), I(0)))), 'woken waiter reads final status, failure code and cleared owner')
def tok(E, full):
    c = pi(E); n = bv('n'); E.st(c + 24, n)
    for i in range(3): E.st(0x3000 + 16 * i, 9 if full or i == 0 else 0); E.st(0x3008 + 16 * i, 0)
    r = E.call(PI + ':piBindToken', c, 55, 66); E.check(eq(r, not full))
    E.check(AND(eq(E.ld(c + 24), binop('+', n, I(0 if full else 1))), eq(E.ld(0x3000), I(9)), *([] if full else [eq(E.ld(0x3010), I(55)), eq(E.ld(0x3018), I(66))])))
th('pkginit_token_bind_counts_active', PI + ':piBindToken', 'PI_HDR_ACTIVE_TOKENS) + 1u64', 'PI_HDR_ACTIVE_TOKENS)', lambda E: tok(E, False), 'token stored in the first free slot, active + 1', **PK)
th('pkginit_token_table_full_fails_closed', PI + ':piBindToken', 'PI_T_TOKEN) == 0u64', 'PI_T_TOKEN) != 0u64', lambda E: tok(E, True), 'no free slot -> false, no token replaced', **PK)
def claim(E, two=True, own=0):
    E.ext['findSlotLocked'] = lambda *a: I(0, 64, True); E.ext['loaderSlotAddr'] = lambda *a: I(0x8000); f = bv('fl'); p = K(E, 'SLOT_FLAG_INIT_PENDING', DL); of, oo = K(E, 'SLOT_OFF_FLAGS', DL), K(E, 'SLOT_OFF_INIT_OWNER', DL)
    E.assume(ne(binop('&', f, I(p)), I(0))); E.st(0x8000 + of, f); E.st(0x8000 + oo, own)
    r = E.run([E.g(DL + ':loaderClaimPendingInit', 0x4000, 0x10, 7 + i) for i in range(2 if two else 1)], preempt=3)
    return r, E.ld(0x8000 + of), E.ld(0x8000 + oo), f, p
def cl1(E): r, f, o, f0, p = claim(E); E.check(NOT(eq(r[0], r[1]))); E.check(eq(o, I(7) if E.branch(r[0]) else I(8)))
def cl2(E): r, f, o, f0, p = claim(E, False); E.check(AND(r[0], eq(f, binop('&', f0, I(~p))), eq(o, I(7))))
def cl3(E): r, f, o, f0, p = claim(E, False, 99); E.check(AND(NOT(r[0]), eq(f, f0), eq(o, I(99))))
LC = DL + ':loaderClaimPendingInit'
th('loader_pending_init_claimed_once', LC, 'futexMutexLock(regLock)', 'futexMutexTryLock(regLock)', cl1, 'two claimers: exactly one wins and is the recorded owner')
th('loader_pending_init_keeps_other_flags', LC, 'flags & !SLOT_FLAG_INIT_PENDING', '0u64', cl2, 'claim clears only INIT_PENDING')
th('loader_pending_init_owned_not_stolen', LC, 'SLOT_OFF_INIT_OWNER) == 0u64', 'SLOT_OFF_INIT_OWNER) != 0u64', cl3, 'slot with an owner is not claimed')
def pins(E):
    off = K(E, 'DYN_L_SYM_READERS', DL); E.un = []; E.ext['sysMunmap'] = lambda a, n: E.un.append((a, n)); E.st(0x100, 0x200); E.st(0x108, 3); m = bv('mapped'); E.st(0x110, m)
    for i, l in enumerate((0x6000, 0, 0x7000)): E.st(0x200 + 8 * i, l)
    E.call(DL + ':loaderReleasePinnedLibs', 0x100); a, b = E.ld(0x6000 + off, 32), E.ld(0x7000 + off, 32)
    E.p1 = AND(*[eq(binop('+', x, I(1, 32)), bv('m_%x_32' % (y + off), 32)) for x, y in ((a, 0x6000), (b, 0x7000))]); E.p2 = eq(len(E.un) == 1 and ne(m, I(0)) is not False, ne(m, I(0)))
th('loader_pins_released_exactly_once', DL + ':loaderReleasePinnedLibs', 'DYN_L_SYM_READERS), 1u32', 'DYN_L_SYM_READERS), 2u32', lambda E: (pins(E), E.check(E.p1)), 'each pinned library loses one reader, null entries skipped')
th('loader_pin_buffer_unmapped_iff_mapped', DL + ':loaderReleasePinnedLibs', 'pinMappedBytes != 0u64', 'pinMappedBytes == 0u64', lambda E: (pins(E), E.check(E.p2)), 'munmap once iff the buffer was mapped')
# ---- timers: 4-ary heap
def heap(E, n, bad):
    """n entries at 0x2000 (node id 500+i, symbolic deadline); heap order holds on every edge that does not touch index `bad`."""
    d = [bv('d%d' % i) for i in range(n)]; E.st(0x1008, 0x2000); E.st(0x1010, n); E.st(0x1018, 64)
    for i in range(n): E.st(0x2000 + 16 * i, 500 + i); E.st(0x2008 + 16 * i, d[i])
    for i in range(1, n):
        p = (i - 1) // 4
        if bad not in (i, p): E.assume(ule(d[p], d[i]))
    return d
def hp(E, n): return AND(*[ule(E.ld(0x2008 + 16 * ((i - 1) // 4)), E.ld(0x2008 + 16 * i)) for i in range(1, n)])
def perm(E, n, d): return AND(*[OR(*[AND(eq(E.ld(0x2000 + 16 * j), I(500 + i)), eq(E.ld(0x2008 + 16 * j), d[i])) for j in range(n)]) for i in range(n)])
def su(E): d = heap(E, 6, 5); E.call(TL + ':timerSiftUp', 0x1000, 5); return d
def sd(E, n=6): d = heap(E, n, 0); E.call(TL + ':timerSiftDown', 0x1000, 0); return d
def pop(E): d = heap(E, 6, None); E.ext['timerHeapUpdateDdl0'] = lambda *a: None; E.call(TL + ':timerPop', 0x1000); E.check(AND(eq(E.ld(0x1010), I(5)), hp(E, 5))); E.check(AND(*[ule(d[0], E.ld(0x2008 + 16 * i)) for i in range(5)], *[NOT(eq(E.ld(0x2000 + 16 * i), I(500))) for i in range(5)]))
th('timer_siftup_restores_heap', TL + ':timerSiftUp', 'ddl >= when', 'ddl <= when', lambda E: (su(E), E.check(hp(E, 6))), '6-entry 4-ary heap, symbolic deadlines')
th('timer_siftup_is_permutation', TL + ':timerSiftUp', 'rawReadU64(slot), when)', 'node, when)', lambda E: E.check(perm(E, 6, su(E))), 'no node lost or duplicated')
th('timer_siftdown_restores_heap', TL + ':timerSiftDown', 'when < minDdl', 'when > minDdl', lambda E: (sd(E), E.check(hp(E, 6))), '6-entry heap after root replacement')
th('timer_siftdown_checks_all_four_children', TL + ':timerSiftDown', 'child + TIMER_FORKS', 'child + 3u64', lambda E: (sd(E, 5), E.check(hp(E, 5))), 'fourth child takes part in the minimum')
th('timer_siftdown_is_permutation', TL + ':timerSiftDown', 'rawReadU64(buf + best * TW_SIZE)', 'node', lambda E: E.check(perm(E, 5, sd(E, 5))), 'no node lost or duplicated')
th('timer_pop_removes_minimum', TL + ':timerPop', 'last != 0u64', 'last == 0u64', pop, 'pop removes the root, count - 1, rest is a heap')
def cdl(E): a, b = bv('now'), bv('dur'); r = E.call(TL + ':timerCalcDeadline', a, b); E.check(AND(ule(a, r), ule(b, r), OR(eq(r, I(2**64 - 1)), eq(binop('-', r, a), b))))
th('timer_deadline_saturates', TL + ':timerCalcDeadline', 'dur > !0u64 - now', 'dur > !0u64', cdl, 'now + dur never wraps')
def wt(E): r = E.call(TL + ':timerWakeTime', 0x1000); a, t = E.ld(0x1000 + 136), E.ld(0x1000 + 128); E.check(AND(IMP(ne(t, I(0)), ule(r, t)), IMP(AND(ne(a, I(0)), ne(t, I(0))), ule(r, a)), OR(eq(r, a), eq(r, t)), IMP(eq(r, I(0)), AND(eq(a, I(0)), eq(t, I(0))))))
th('timer_wake_time_is_earliest', TL + ':timerWakeTime', 'adjusted < top', 'adjusted > top', wt, 'earliest nonzero of heap top and adjusted deadline')
def ncmp(E): r = E.call(TL + ':timerNeedsCompaction', 0x1000); z_, n = E.ld(0x1000 + 144), E.ld(0x1000 + 16); E.assume(ult(z_, I(1 << 60))); E.check(IMP(r, ult(n, binop('*', z_, I(4)))))
th('timer_compaction_needs_quarter_zombies', TL + ':timerNeedsCompaction', '/ 4u64', '/ 8u64', ncmp, 'compaction only when more than n/4 are stopped')
def rel(E):
    E.freed = 0
    def fr(*a): E.freed += 1
    E.ext['schedFree'] = fr; nd = 0x3000; E.st(nd + 40, 0x1000); E.st(nd + 48, 4, 32); E.st(nd + 52, 0, 32)
    def rem(): yield ('lock', 0x1000); E.locks[0x1000] = 0; yield from E.g(TL + ':timerRemoved', nd); yield ('sync',); del E.locks[0x1000]
    E.run([rem(), E.g(TL + ':schedLiveTimerRelease', nd)], preempt=3); E.check(E.freed == 1)
th('timer_release_vs_removal_frees_once', TL + ':schedLiveTimerRelease', 'st == TIMER_REMOVED', 'st != TIMER_REMOVED', rel, 'release racing removal under the heap lock: exactly one free')
def stop(E, n=2, st=1, per=0):
    E.st(0x3000 + 40, 0x1000); E.st(0x3000 + 48, st, 32); E.st(0x3000 + 16, per); E.st(0x1000 + 144, 0); return E.run([E.g(TL + ':schedLiveTimerTryStop', 0x3000) for _ in range(n)], preempt=2)
def st2(E): r = stop(E); E.check(AND(eq(E.ld(0x1090), I(1)), eq(E.ld(0x3030, 32), I(3, 32)), NOT(eq(eq(r[0], I(0, 32)), eq(r[1], I(0, 32))))))
def st3(E): p = bv('per'); r = stop(E, 1, 2, p); w = ne(p, I(0)); E.check(AND(eq(eq(r[0], I(0, 32)), w), eq(E.ld(0x3030, 32), I(10, 32) if E.branch(w) else I(2, 32)), eq(E.ld(0x1090), I(0))))
th('timer_concurrent_stop_single_winner', TL + ':schedLiveTimerTryStop', 'memCasU32(stPtr, st, TIMER_MODIFYING) == st', 'memLdU32(stPtr, MEMORY_ORDER_ACQUIRE) == st', st2, 'two stops: one success, zombie count 1, state STOPPED', unwind=6)
th('timer_stop_running_only_if_periodic', TL + ':schedLiveTimerTryStop', '> 0u64', '== 0u64', st3, 'RUNNING one-shot is not stopped, periodic becomes RUNNING_STOPPED')
# ---- ZGC
FE = ZF + ':ZForwardingEntry.make'
def fwd(E):
    f, t = bv('f'), bv('t'); mf, mt = K(E, 'Z_FWD_FROM_INDEX_MASK', ZF), K(E, 'Z_FWD_TO_OFFSET_MASK', ZF); E.assume(AND(ule(f, I(mf)), ule(t, I(mt)))); e = E.call(FE, f, t)
    g = lambda n: E.call(ZF + ':ZForwardingEntry.' + n, this=e); E.check(AND(g('populated'), eq(g('fromIndex'), f), eq(g('toOffset'), t)))
th('fwd_entry_fields_do_not_overlap', FE, '<< Z_FWD_FROM_INDEX_SHIFT', '<< Z_FWD_TO_OFFSET_SHIFT', fwd, 'populated, fromIndex and toOffset survive packing for all in-range inputs')
def nent(E): n = bv('n'); E.assume(ule(n, I(512))); r = E.call(ZF + ':zForwardingNEntries', n); E.check(AND(ule(binop('*', n, I(2)), r), ule(I(2), r), eq(binop('&', r, binop('-', r, I(1))), I(0))))
th('fwd_table_load_factor_at_most_half', ZF + ':zForwardingNEntries', 'cap < required', 'cap < objectCountUpperBound', nent, 'n <= 512: capacity is a power of two >= 2n, so a probe always meets an empty slot')
def nent2(E): n = bv('n'); E.assume(ult(I(1 << 61), n)); E.check(eq(E.call(ZF + ':zForwardingNEntries', n), I(0)))
th('fwd_table_size_overflow_rejected', ZF + ':zForwardingNEntries', '1u64 << 61u64', '1u64 << 63u64', nent2, 'n > 2^61 -> 0, loop never entered')
def tslot(E):
    a, b, p, q = bv('a'), bv('b'), bv('p'), bv('q'); m, s = K(E, 'ZH_TARGET_MEDIUM', ZL), K(E, 'ZH_TARGET_SMALL', ZL); n = abs(m - s) // 8; med = I(K(E, 'Z_PAGE_TYPE_MEDIUM', ZL)); E.assume(AND(ult(a, I(n)), ult(b, I(n)), OR(ne(a, b), NOT(eq(eq(p, med), eq(q, med))))))
    x = E.call(ZL + ':zTargetSlot', 0x10000, p, a); y = E.call(ZL + ':zTargetSlot', 0x10000, q, b); E.check(OR(ule(binop('+', x, I(8)), y), ule(binop('+', y, I(8)), x)))
th('relocate_target_slots_disjoint', ZL + ':zTargetSlot', 'age << 3u64', 'age << 2u64', tslot, 'different (size class, age) -> 8-byte slots do not overlap')
def undo(E):
    E.ext.update({'zPageOf': lambda *a: I(0x9000), 'zOffsetOf': lambda *a: I(0x100), 'zPageAlign': lambda *a: I(8), 'zAlign': lambda *a: I(0x40)}); top = 0x9000 + K(E, 'ZP_TOP', ZL); E.st(top, 0x140)
    def other(): yield ('sync',); v = E.ld(top); yield ('sync',); ok = E.branch(eq(E.ld(top), v)); (E.st(top, binop('+', v, I(0x20))) if ok else None); return v, ok
    r = E.run([E.g(ZL + ':zUndoAllocTarget', 1, 2, 0x40), other()], preempt=3)[1]; e = binop('+', r[0], I(0x20)); E.check(IMP(r[1], ule(e, E.ld(top))))
th('relocate_undo_keeps_later_allocation', ZL + ':zUndoAllocTarget', 'off + aligned, off)', 'rawReadU64(d + ZP_TOP), off)', undo, 'undo of a lost relocation never frees an object bumped after it')
MP = P(I(0x1000), 'UInt64')
def rmap(E, n): return [bv('m_%x_64' % (0x1000 + 8 * i)) for i in range(n)] if [E.ld(0x1000 + 8 * i) for i in range(n)] else 0
def crange(E, bits=192, lo=None, hi=None):
    n = bits // 64; old = rmap(E, n); f, l = lo or bv('first'), hi or bv('last'); E.assume(AND(ult(f, I(bits)), ule(l, I(256)))); r = E.call(ZR + ':zRememberedSetLiveClearRange', MP, bits, f, l); return n, old, f, l, r
def cr1(E):
    n, old, f, l, r = crange(E); k = bv('k'); E.assume(ult(k, I(192))); w = E.conc(binop('>>', k, I(6))); b = binop('&', k, I(63)); bit = lambda x: ne(binop('&', binop('>>', x, b), I(1)), I(0))
    E.check(eq(bit(E.ld(0x1000 + 8 * w)), AND(bit(old[w]), NOT(AND(ule(f, k), ult(k, l))))))
def cr2(E): crange(E, 128); E.check(0x1010 not in E.cells)
CR = ZR + ':zRememberedSetLiveClearRange'
th('remset_clear_range_exact', CR, '!((1u64 << (end & 63u64)) - 1u64)', '0u64', cr1, '192-bit map, all first/last: bit k cleared iff first <= k < last')
th('remset_clear_range_no_write_past_map', CR, '(end & 63u64) != 0u64', '(end & 63u64) == 0u64', cr2, 'range ending at the map end never touches the next word')
def nx(E): rmap(E, 2); f = bv('from'); E.assume(ult(f, I(128))); return f, E.call(ZR + ':zRememberedSetLiveNext', MP, 128, f)
def isset(E, k, n=2): return OR(*[AND(eq(binop('>>', k, I(6)), I(i)), ne(binop('&', binop('>>', E.ld(0x1000 + 8 * i), binop('&', k, I(63))), I(1)), I(0))) for i in range(n)])
def nx1(E): f, r = nx(E); E.check(AND(ule(f, r), ule(r, I(128)), IMP(ult(r, I(128)), isset(E, r))))
def nx2(E): f, r = nx(E); k = bv('k'); E.assume(AND(ule(f, k), ult(k, I(128)), isset(E, k))); E.check(ule(r, k))
def nx3(E): nx(E); E.check(0x1010 not in E.cells)
NX = ZR + ':zRememberedSetLiveNext'
th('remset_next_returns_set_bit_at_or_after', NX, '0xffffffffffffffffu64 << (from & 63u64)', '0xffffffffffffffffu64 << 0u64', nx1, 'result is a set bit >= from, or the end')
th('remset_next_skips_no_set_bit', NX, 'zxCtz(value)', '63u64', nx2, 'no set bit between from and the result')
th('remset_next_stays_inside_map', NX, '(bits - 1u64) >> 6u64', 'bits >> 6u64', nx3, '128-bit map: word 2 is never read')
def bs(E, same):
    a, b = bv('a'), bv('b'); E.assume(AND(ult(a, I(1024)), ult(b, I(1024)), eq(binop('&', a, I(7)), I(0)), eq(binop('&', b, I(7)), I(0)), eq(a, b) if same else ne(a, b))); [E.st(0x1000 + 8 * i, 0) for i in range(2)]
    r = E.run([E.g(ZR + ':zBitSet', 0x1000, x) for x in (a, b)], preempt=2); E.check(NOT(eq(r[0], r[1])) if same else AND(r[0], r[1]))
th('remset_bitset_race_one_first_setter', ZR + ':zBitSet', '(old & bit) == 0u64', 'old == old', lambda E: bs(E, True), 'two threads record the same field: exactly one sees it as new')
th('remset_bitset_distinct_fields_distinct_bits', ZR + ':zBitSet', '(off >> 3u64)', '(off >> 4u64)', lambda E: bs(E, False), 'different 8-byte fields never share a bit')
def bn(E):
    a = bv('a'); E.assume(AND(ult(a, I(1024)), eq(binop('&', a, I(7)), I(0)))); [E.st(0x1000 + 8 * i, 0) for i in range(2)]; E.call(ZR + ':zBitSet', 0x1000, a); E.check(eq(E.call(ZR + ':zBitNext', 0x1000, 0, 1024), a))
th('remset_bitnext_finds_recorded_field', ZR + ':zBitNext', 'zxCtz(word) << 3u64', 'zxCtz(word) << 2u64', bn, 'set(off); next(0) = off for every field offset')
def inc(E): c, m, s = bv('c'), bv('m'), bv('s'); E.assume(ule(c, m)); E.st(0x100, c); E.st(0x108, m); r = E.call(ZP + ':zPartitionLiveIncreaseCapacity', 0x100, 0x108, s); E.check(AND(ule(E.ld(0x100), m), eq(binop('-', E.ld(0x100), c), r), ule(r, s)))
th('partition_capacity_never_exceeds_max', ZP + ':zPartitionLiveIncreaseCapacity', 'size < room', 'size > room', inc, 'capacity <= max is preserved, returned amount is what was added')
def dec(E): c, s, f = bv('c'), bv('s'), bv('f'); E.assume(ule(s, c)); E.st(0x100, c); E.st(0x108, c); E.call(ZP + ':zPartitionLiveDecreaseCapacity', 0x100, 0x108, s, f); E.check(AND(ule(E.ld(0x100), E.ld(0x108)), eq(E.ld(0x108), binop('-', c, s) if E.branch(ne(f, I(0))) else c)))
th('partition_max_lowered_only_on_request', ZP + ':zPartitionLiveDecreaseCapacity', 'setMax != 0u64', 'setMax == 0u64', dec, 'capacity <= max after decrease; max moves only with setMax')
def harv(E): s, so, co, mx, ca = [bv(x) for x in ('s', 'so', 'co', 'mx', 'ca')]; r = E.call(ZP + ':zPartitionLiveHarvestTarget', s, so, co, mx, ca); E.check(AND(ule(r, s), ule(r, ca), IMP(AND(ule(co, so), ule(s, binop('-', so, co))), eq(r, I(0)))))
th('partition_harvest_bounded_by_cache', ZP + ':zPartitionLiveHarvestTarget', 'size < cached', 'size > cached', harv, 'harvest <= min(request, cached); none while the soft limit has room')
def chg(E): u, s = bv('u'), bv('s'); E.st(0x100, u); E.call(ZP + ':zPartitionLiveChargeUsed', 0x100, s); E.call(ZP + ':zPartitionLiveReleaseUsed', 0x100, s); E.check(eq(E.ld(0x100), u))
th('partition_charge_release_balanced', ZP + ':zPartitionLiveReleaseUsed', 'before - size', 'before + size', chg, 'charge(n); release(n) restores the used counter')
SK = P(I(0x1000), 'ZMarkStripeStack')
def mse(n): return O('ZMarkStackEntry', {src().fields('ZMarkStackEntry', ZM)[0][0][0]: n}, ZM)
def ms(E, top, cap): E.st(0x1000, top); E.st(0x1008, cap)
def ms1(E):
    ms(E, 1, 4); a, b = bv('a'), bv('b'); E.check(AND(E.call(ZM + ':zMarkStackPush', SK, mse(a)), E.call(ZM + ':zMarkStackPush', SK, mse(b)))); r = [E.call(ZM + ':zMarkStackPop', SK) for _ in range(2)]
    E.check(AND(r[0][0], r[1][0], *[eq(list(x[1].f.values())[0], v) for x, v in zip(r, (b, a))], eq(E.ld(0x1000), I(1))))
def ms2(E): ms(E, 4, 4); before = set(E.cells); r = E.call(ZM + ':zMarkStackPush', SK, mse(5)); E.check(AND(NOT(r), eq(E.ld(0x1000), I(4)), set(E.cells) == before))
def ms3(E): ms(E, 0, 4); r = E.call(ZM + ':zMarkStackPop', SK); E.check(AND(NOT(r[0]), eq(E.ld(0x1000), I(0))))
th('markstack_push_pop_lifo', ZM + ':zMarkStackPop', 'hdr.top - 1u64', 'hdr.top - 2u64', ms1, 'push a, push b, pop = b, pop = a, depth restored')
th('markstack_full_push_writes_nothing', ZM + ':zMarkStackPush', 'hdr.top >= hdr.capacity', 'hdr.top > hdr.capacity', ms2, 'full stack: false and no write past the entry array')
th('markstack_empty_pop_no_underflow', ZM + ':zMarkStackPop', 'hdr.top == 0u64', 'hdr.top == 1u64', ms3, 'empty stack: false, top stays 0')
def ml(E):
    E.n = 0x6000
    def al(*a): E.n += 0x100; [E.st(E.n + 8 * i, 0) for i in range(4)]; return P(I(E.n), 'UInt8')
    E.ext['zRawCallocBytes'] = al; E.st(0x1000, 0); E.st(0x1008, 0); E.run([E.g(ZM + ':zMarkStackListPushAtomic', P(I(0x1000), 'ZMarkStripeStackList'), P(I(0x2000 + i), 'ZMarkStripeStack')) for i in range(2)], preempt=3)
    h = E.ld(0x1000); n = E.ld(E.conc(h) + 8); E.check(ne(n, I(0))); E.check(AND(eq(E.ld(0x1008), I(2)), eq(binop('+', E.ld(E.conc(h)), E.ld(E.conc(n) if E.branch(ne(n, I(0))) else 0x6000)), I(0x4001)), eq(E.ld(E.conc(n) + 8), I(0))))
th('markstack_list_push_race_loses_no_stack', ZM + ':zMarkStackListPushAtomic', 'nodeU64.write(1, oldHead)', 'nodeU64.write(1, 0u64)', ml, 'two concurrent pushes: both stacks reachable, length 2')
