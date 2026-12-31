#!/usr/bin/env python3
"""Z3 proofs for spec_rt_schmon_width_iouring. `unknown` is a failure.
PROVE: negation must be unsat. REFUTE: a deliberately wrong claim or a witness must be sat."""
import sys, time
from z3 import *

T0 = time.time(); stats = dict(proved=0, refuted=0, failed=0)

def run(kind, name, cons, want):
    s = Solver(); s.set('timeout', 15000); s.add(*cons); r = s.check()
    good = r == want; stats['failed' if not good else kind] += 1
    print('[%s] %s %s' % ('OK' if good else 'FAIL', kind, name) + ('' if good else ' -> %s' % r), flush=True)
def prove(name, pre, claim): run('proved', name, list(pre) + [Not(claim)], unsat)
def refute(name, pre, claim): run('refuted', name, list(pre) + [Not(claim)], sat)
def witness(name, cons): run('refuted', name, list(cons), sat)

# ---- 1. user_data packing (iouring_ring.cj:29-86) ----
MASK = 0x03FFFFFF
def pack(t, g, s): return ((t & 7) << 58) | ((g & MASK) << 32) | (s & 0xFFFFFFFF)
tag = lambda u: LShR(u, 58) & 7
gen = lambda u: LShR(u, 32) & MASK
slot = lambda u: u & 0xFFFFFFFF
t1, g1, s1, t2, g2, s2 = BitVecs('t1 g1 s1 t2 g2 s2', 64)
dom = lambda t, g, s: And(ULT(t, 8), ULE(g, MASK), ULT(s, 1 << 32))
D = [dom(t1, g1, s1), dom(t2, g2, s2)]
u1, u2 = pack(t1, g1, s1), pack(t2, g2, s2)
prove('pack/tag roundtrip', D, tag(u1) == t1)
prove('pack/gen roundtrip', D, gen(u1) == g1)
prove('pack/slot roundtrip', D, slot(u1) == s1)
prove('pack injective on (tag,gen,slot)', D + [u1 == u2], And(t1 == t2, g1 == g2, s1 == s2))
prove('pack fields disjoint', D, And((t1 << 58) & (g1 << 32) == 0, (t1 << 58) & s1 == 0, (g1 << 32) & s1 == 0))
prove('pack leaves bits 61-63 clear', D, Extract(63, 61, u1) == 0)
prove('cancel ud differs from op ud when tag != CANCEL', D + [t1 != 6], pack(t1, g1, s1) != pack(BitVecVal(6, 64), g1, s1))
refute('MUT no tag precondition: cancel ud differs from op ud', D, pack(t1, g1, s1) != pack(BitVecVal(6, 64), g1, s1))
refute('MUT unmasked 27-bit gen is still injective',
       [ULT(t1, 8), ULT(t2, 8), ULT(g1, 1 << 27), ULT(g2, 1 << 27), s1 == s2, u1 == u2], And(t1 == t2, g1 == g2))
nxt = lambda g: If(Or(g == 0, UGE(g, MASK)), BitVecVal(1, 64), g + 1)
prove('nextGen in [1,mask]', [ULE(g1, MASK)], And(UGE(nxt(g1), 1), ULE(nxt(g1), MASK)))
prove('nextGen always changes gen', [ULE(g1, MASK)], nxt(g1) != g1)
prove('stale CQE of the previous gen is rejected', [ULE(g1, MASK), ULT(s1, 1 << 32), ULT(t1, 8)], gen(pack(t1, g1, s1)) != nxt(g1))
live = Bool('live')
stale = Or(Not(live), gen(u1) != g2, slot(u1) != s2)
prove('stale predicate iff (sound and complete)', D, stale == Not(And(live, g1 == g2, s1 == s2)))
G, k1, k2, M = Ints('G k1 k2 M'); f = lambda k: If(G + k <= M, G + k, G + k - M)
P = [M == MASK, 1 <= G, G <= M]
stepf = lambda g: If(Or(g == 0, g >= M), 1, g + 1)
prove('gen closed form is inductive', P + [0 <= k1, k1 < M - 1], And(f(0) == G, f(k1 + 1) == stepf(f(k1))))
prove('ABA-free for every reuse distance < 2^26-1', P + [0 <= k1, k1 < k2, k2 < M], f(k1) != f(k2))
witness('gen repeats at distance exactly 2^26-1 (bound is tight)', P + [k1 == 0, G + M - 1 >= 1, stepf(f(M - 1)) == G])

# ---- 2. WidthController (width_ctl.cj:314-513) ----
imin = lambda a, b: If(a < b, a, b)
imax = lambda a, b: If(a > b, a, b)
CR, PU, DR = 0, 1, 2
def pick(cases, dflt):
    n = len(dflt); out = list(dflt)
    for c, v in reversed(cases): out = [If(c, v[i], out[i]) for i in range(n)]
    return out
def wstep(t, op, p, c, r, sc, sp, ph, fl, cfs, psi, mem, gain, idle, warm, Sus, CD, clampOn=True):
    cont = Or(cfs, psi); chg = p != op; dn = If(t > 1, t - 1, t)
    pw = If(r <= 0, 1, If(r == 1, 2, If(r == 2, 4, If(r == 3, 8, 16))))
    rc = If(CD == 0, 0, CD * pw)
    rej = (imin(dn, p), rc, imin(r + 1, 4), If(rc > 0, DR, CR))
    dec = (imax(c - 1, 0), r, If(c <= 1, CR, ph))
    sc2 = If(cfs, imin(sc + 1, Sus), 0); sp2 = If(psi, imin(sp + 1, Sus), 0)
    ready = Or(And(cfs, sc2 >= Sus), And(psi, sp2 >= Sus))
    n = imax(imax(imax((3 * t) / 4, fl), (t + 1) / 2), 1)
    A1 = And(chg, ph != PU, t > p, clampOn); A2 = And(chg, ph != PU, t == op, t < p, Not(cont), Not(mem), c == 0, sc == 0, sp == 0)
    return pick([
        (And(A1, Not(cont), c > 0), (p,) + dec), (A1, (p, c, r, If(c == 0, CR, ph))),
        (A2, (p, c, r, ph)),
        (And(cont, ph == PU), rej), (And(cont, ready, n < t), (n, CD, 0, If(CD > 0, DR, CR))), (cont, (t, c, r, ph)),
        (And(ph == PU, Or(Not(gain), mem)), rej), (ph == PU, (imin(t, p), c, 0, CR)),
        (c > 0, (t,) + dec),
        (And(t < p, idle, warm, Not(mem)), (p, c, 0, ph)), (And(t < p, Or(idle, mem)), (t, c, r, ph)),
        (t < p, (t + 1, c, r, PU))], (t, c, r, ph))
t, op, p, c, r, sc, sp, ph, fl, Sus, CD, cap = Ints('t op p c r sc sp ph fl Sus CD cap')
cfs, psi, mem, gain, idle, warm = Bools('cfs psi mem gain idle warm')
A = (t, op, p, c, r, sc, sp, ph, fl, cfs, psi, mem, gain, idle, warm, Sus, CD)
I = [1 <= t, t <= op, op <= cap, 1 <= cap, cap <= 256, 1 <= p, p <= cap, 0 <= c, 0 <= r, r <= 4, 0 <= sc, sc <= Sus,
     0 <= sp, sp <= Sus, Sus >= 1, 0 <= CD, CD <= 1000, 0 <= ph, ph <= 2, 1 <= fl, fl <= p, Implies(ph == PU, c == 0), c <= 16 * CD]
tn, cn, rn, pn = wstep(*A); cont = Or(cfs, psi)
prove('width inductive: 1 <= target <= pEff <= maxSlots', I, And(1 <= tn, tn <= p))
prove('width inductive: cooldown/rejects/phase ranges', I, And(0 <= cn, cn <= 16 * CD, 0 <= rn, rn <= 4, 0 <= pn, pn <= 2, Implies(pn == PU, cn == 0)))
prove('quota shrink clamps in the same epoch', I + [p < t], tn <= p)
prove('contention never raises the target', I + [cont], tn <= t)
prove('any raise requires cooldown == 0', I + [tn > t], c == 0)
prove('raise is +1 probe, idle warm restore, or tracked growth', I + [tn > t], Or(And(tn == t + 1, pn == PU), And(tn == p, idle), And(tn == p, t == op, p != op)))
prove('controller drop with CD>=1 arms cooldown >= CD', I + [CD >= 1, tn < t, Not(And(p != op, t > p))], cn >= CD)
prove('one shed keeps at least half of the target', I + [cont, ph != PU, p >= t], 2 * tn >= t)
prove('a shed respects the entitlement floor', I + [cont, ph != PU, p >= t, t >= fl], tn >= fl)
prove('sustain>=2: a first contended epoch does not shed', I + [Sus >= 2, sc == 0, sp == 0, cont, ph != PU, p >= t], tn == t)
prove('cooldown decreases by at most one per epoch', I + [Not(And(cont, ph != PU)), ph != PU], cn >= c - 1)
prove('rejected probe undoes exactly its +1', I + [ph == PU, t > 1, p >= t, Or(cont, Not(gain), mem)], tn == t - 1)
prove('memory pressure never raises the target', I + [mem], tn <= t)
tn3 = wstep(*A, clampOn=False)[0]
refute('MUT no entitlement clamp: target <= pEff', I, tn3 <= p)
refute('MUT cooldown 0 config: a drop still arms a cooldown', I + [CD == 0, tn < t, Not(And(p != op, t > p))], cn >= 1)
refute('WITNESS floor is not invariant (growth while contended)', I + [t >= 1, op == t], tn >= fl)
q1, q2, cpus, ms = Ints('q1 q2 cpus ms')
for per in (1000, 10000, 50000, 100000, 1000000):
    pe = lambda q: imax(imin(imin((q + per - 1) / per, cpus), ms), 1)
    ce = lambda q: imax(imin(cpus * 1000, (q * 1000) / per), 1)
    flr = lambda q: imax(imin((ce(q) + 1999) / 2000, ms), 1)
    E = [q1 >= 1, q1 <= q2, q2 <= 1 << 40, 1 <= cpus, cpus <= 4096, 1 <= ms, ms <= 256]
    prove('entitlement bounded, monotone, floor <= pEff (period=%dus)' % per, E,
          And(1 <= pe(q1), pe(q1) <= ms, pe(q1) <= cpus, pe(q1) <= pe(q2), flr(q1) <= flr(q2), flr(q1) <= pe(q1)))

# ---- 3. schmon arm / publish store-load and futex word ----
wM, rD, wD, rM = Ints('wM rD wD rM')   # schmon: MON_WAIT=1 ; fence ; read demand.  waker: publish ; fence/RMW ; read MON_WAIT
seesD, seesM = wD < rD, wM < rM
sc_order = [Distinct(wM, rD, wD, rM), wM < rD, wD < rM]
prove('Dekker: schmon sees the demand or the waker sees MON_WAIT', sc_order, Or(seesD, seesM))
refute('MUT schmon store-load reordered', [Distinct(wM, rD, wD, rM), wD < rM], Or(seesD, seesM))
refute('MUT waker store-load reordered', [Distinct(wM, rD, wD, rM), wM < rD], Or(seesD, seesM))
sample, wait, bump, wake = Ints('sample wait bump wake')
F = [sample < wM, wM < wait, bump < wake, Distinct(sample, wM, wait, bump, wake)]
eagain, woken = And(sample < bump, bump < wait), wait < wake
prove('futex: signal after MON_WAIT=1 never sleeps through', F + [wM < bump], Or(eagain, woken))
refute('MUT word sampled after arming', [wM < sample, sample < wait, bump < wake, wM < bump, Distinct(sample, wM, wait, bump, wake)], Or(eagain, woken))
w0, nsig = BitVecs('w0 nsig', 32)
prove('u32 sleep word changes for 1..2^32-1 signals', [nsig != 0], w0 + nsig != w0)
until, now = Ints('until now')
prove('timer sleep is never encoded as the infinite 0 timeout', [until > now], until - now > 0)

print('SMT proved=%(proved)d refuted=%(refuted)d failed=%(failed)d' % stats + ' secs=%.2f z3=%s' % (time.time() - T0, get_version_string()))
sys.exit(1 if stats['failed'] else 0)
