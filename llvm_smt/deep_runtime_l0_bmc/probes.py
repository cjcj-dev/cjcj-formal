"""Reachability-free probes: SAT witnesses for hazards that a caller-side precondition must exclude. Not counted as proofs."""
from thm_b import *
from thm_a import FM, ZP, fm, I_, F_, T as TA_
P_ = []
def probe(id, fn, h, txt, **kw): P_.append(dict(id=id, fn=fn, h=h, txt=txt, kw=kw, anchor=fn))
def norm(E): c = bv('capacity'); E.assume(ult(I(1 << 63), c)); E.call(FM + ':tiFastMapNormalizeCapacity', c); E.check(True)
probe('fastmap_normalize_capacity_never_returns', FM + ':tiFastMapNormalizeCapacity', norm, 'capacity > 2^63: normalized shifts to 0 and the loop never ends (70 iterations unrolled)', unwind=70)
def cap2(E): c, m, a, b = [bv(x) for x in ('capacity', 'max', 'sizeA', 'sizeB')]; E.assume(AND(ule(c, m), eq(m, I(64)), eq(c, I(32)))); E.st(0x100, c); E.st(0x108, m); E.run([E.g(ZP + ':zPartitionLiveIncreaseCapacity', 0x100, 0x108, x) for x in (a, b)], preempt=2); E.check(ule(E.ld(0x100), m))
probe('partition_unlocked_increase_exceeds_max', ZP + ':zPartitionLiveIncreaseCapacity', cap2, 'two unlocked callers both read the same room, then both add')
def used2(E): u, a, b = bv('used'), bv('sizeA'), bv('sizeB'); E.st(0x100, u); E.run([E.g(ZP + ':zPartitionLiveChargeUsed', 0x100, x) for x in (a, b)], preempt=2); E.check(eq(E.ld(0x100), binop('+', binop('+', u, a), b)))
probe('partition_unlocked_charge_loses_update', ZP + ':zPartitionLiveChargeUsed', used2, 'plain load/store: one of two unlocked charges is lost')
def ins2(E): t, es, sz = fm(E, 2); E.run([E.g(I_, t, e[0]) for e in es], preempt=2); E.check(AND(*[OR(*[eq(E.ld(0x2000 + 8 * i), I(e[0])) for i in range(4)]) for e in es]))
probe('fastmap_unlocked_inserts_lose_entry', I_, ins2, 'check-then-store without CAS: two unlocked inserts can take the same slot')
