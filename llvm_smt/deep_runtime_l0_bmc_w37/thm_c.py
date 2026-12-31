"""Hand-written multi-step theorems: deque resize, color bits, barrier self-heal."""
import thm_b
from thm_b import *
T = []
def tc(*a, **k): thm_b._th(*a, **k); T.append(TA.pop())
GR = WD + ':dequeGrowWithDesc'; ZA = 'rt_zgc/src/z_address.cj'; SH = 'rt_zgc/src/z_barrier.cj:zBarrierSelfHealLoadGood'
def grow(E, cap=8): return E.g(GR, Q, P(I(0x7000), 'DequeRingDesc'), P(I(0x9000), 'UInt64'), cap)
def r1(E): dq(E, 6, 4); E.check(E.drive(grow(E)).f['ok']); E.check(E.call(PB, Q, 15)); E.check(got(E, [E.call(ST, Q) for _ in range(6)]) == [11, 12, 13, 14, 15])
tc('deque_resize_keeps_items_and_order', GR, 'dequeSlotPtr(newBuf, idx, newMask)', 'dequeSlotPtr(newBuf, idx, oldRing.mask)', r1, 'full wrapped ring 4 -> 8: all items stolen in order, a new push fits')
def r2(E):
    dq(E, 6, 3)
    def owner():
        yield from grow(E); r = yield from E.g(PB, Q, 14); E.check(r); r = yield from E.g(PO, Q); return r
    r = E.run([E.g(ST, Q), owner()], preempt=1); g = got(E, r); E.check(14 in g and sorted(g + got(E, [E.call(ST, Q) for _ in range(4)])) == [11, 12, 13, 14])
tc('deque_resize_racing_thief', GR, 'nextDesc.mask = newMask', 'nextDesc.mask = oldRing.mask', r2, 'thief holding the old or new ring: every item taken exactly once')
def r3(E): dq(E, 0, 2); before = E.ld(0x9000); E.check(NOT(E.drive(grow(E, 4)).f['ok'])); E.check(AND(eq(E.ld(0x9000), before), got(E, [E.call(PO, Q)]) == [12]))
tc('deque_resize_refuses_same_capacity', GR, 'newCapacity <= oldRing.capacity', 'newCapacity < oldRing.capacity', r3, 'capacity must grow; a refused resize changes nothing')
def flip(E, fn, fld, mask):
    m = K(E, mask, ZA); a = bv('bit'); low = m & -m; E.assume(OR(eq(a, I(low)), eq(a, I(m ^ low)))); c = E.drive(Frame(E, at(ZA), [{}], None).named('ZColorState', [])); E.ext['setGoodMasks'] = lambda *x: None; c.f[fld] = a
    E.call(ZA + ':ZColorState.' + fn, this=c); b = c.f[fld]; E.check(AND(ne(a, b), eq(binop('|', a, b), I(m)))); E.call(ZA + ':ZColorState.' + fn, this=c); E.check(eq(c.f[fld], a))
from frame import Frame, at
tc('color_young_mark_flip_alternates', ZA + ':ZColorState.flipYoungMarkStart', 'markedYoung ^', 'markedYoung |', lambda E: flip(E, 'flipYoungMarkStart', 'markedYoung', 'Z_POINTER_MARKED_YOUNG_MASK'), 'the good young-mark bit alternates, one bit at a time, so stale colors go bad')
tc('color_old_mark_flip_alternates', ZA + ':ZColorState.flipOldMarkStart', 'markedOld ^', 'markedOld |', lambda E: flip(E, 'flipOldMarkStart', 'markedOld', 'Z_POINTER_MARKED_OLD_MASK'), 'the good old-mark bit alternates, one bit at a time')
ZPT = lambda v: O('ZPointer', {'raw': v}, 'rt_zgc/src/z_address.cj')
def heal(E):
    o, g, s = bv('stale'), bv('healed'), bv('stored'); E.assume(AND(ne(o, s), ne(o, g), ne(g, s))); E.st(0x100, o)
    E.ext['zBarrierIsLoadGoodOrNullFastPath'] = lambda p, c: OR(eq(p.f['raw'], g), eq(p.f['raw'], s))
    def store(): yield ('sync',); E.st(0x100, s)
    E.run([E.g(SH, P(I(0x100), 'UInt64'), ZPT(o), ZPT(g), True, None), store()], preempt=3); E.check(eq(E.ld(0x100), s))
tc('barrier_selfheal_never_overwrites_store', SH, 'zxCasU64(slot, cur.raw, healPtr.raw)', 'zxExchangeU64(slot, healPtr.raw)', heal, 'self-heal racing a mutator store: the stored reference survives')
def heal2(E):
    o, g, h = bv('stale'), bv('healA'), bv('healB'); E.assume(AND(ne(o, g), ne(o, h))); E.st(0x100, o); E.ext['zBarrierIsLoadGoodOrNullFastPath'] = lambda p, c: OR(eq(p.f['raw'], g), eq(p.f['raw'], h))
    r = E.run([E.g(SH, P(I(0x100), 'UInt64'), ZPT(o), ZPT(x), True, None) for x in (g, h)], preempt=3); w = [E.branch(x) for x in r]; E.check(sum(w) == 1); E.check(eq(E.ld(0x100), g if w[0] else h))
tc('barrier_two_healers_one_winner', SH, 'return true', 'cur = observed', heal2, 'two healers: one CAS wins and the slot holds its good pointer')
