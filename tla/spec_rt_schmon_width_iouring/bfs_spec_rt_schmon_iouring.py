#!/usr/bin/env python3
"""Independent explicit-state BFS of the three components of SpecRtSchmonIoUring.tla.
Prints one JSON line per component; the runner requires these counts to equal TLC's."""
import json, sys, time
from collections import namedtuple, deque

S = namedtuple('S', 'pc mv mw sl run tm retry ex xs wk pr jobs tms fails q')

def schmon(NW=2, Jobs=1, Timers=1, Fails=1, Bug='none'):
    init = S('sample', False, 0, 'short', 0, 'none', False, False, False, ('idle',)*NW, 'idle', Jobs, Timers, Fails, 0)
    free = lambda s: all(x in ('idle', 'probe') for x in s.wk)
    short = lambda s: s._replace(mw=0, sl='short', pc='pre')
    sig = lambda s: s._replace(mv=True, pc='post' if s.pc == 'blocked' else s.pc)
    setw = lambda s, i, v: s.wk[:i] + (v,) + s.wk[i+1:]
    CH = {'rexit': (lambda s: s.ex, 'rretry'), 'rretry': (lambda s: s.retry, 'rfree'),
          'rfree': (lambda s: not free(s), 'rrunq'), 'rrunq': (lambda s: s.run > 0, 'rtimer')}
    def nxt(s):
        r = []; pc = s.pc; idle = s.wk.index('idle') if 'idle' in s.wk else None
        late = Bug == 'late_arm'
        if pc == 'sample':
            ti = free(s) and s.run == 0 and not s.retry and s.tm == 'none' and s.pr == 'idle'
            r.append(s._replace(mv=False, pc='st', q=min(s.q+1, 3) if ti else 0))
        elif pc == 'st': r.append(s._replace(pc='done' if s.ex else 'chk'))
        elif pc == 'chk': r.append(short(s) if not free(s) else s._replace(pc='rexit' if late else 'arm'))
        elif pc == 'arm': r.append(s._replace(mw=1, pc='rexit'))
        elif pc in CH: r.append(short(s) if CH[pc][0](s) else s._replace(pc=CH[pc][1]))
        elif pc == 'rtimer':
            if s.tm == 'due' or (Bug == 'no_disarm' and s.tm == 'none'): r.append(short(s))
            else: r.append(s._replace(sl='timed' if s.tm == 'future' else 'inf', pc='armlate' if late else 'pre'))
        elif pc == 'armlate': r.append(s._replace(mw=1, pc='pre'))
        elif pc == 'pre':
            r.append(s._replace(mw=0, pc='done') if s.ex else
                     s._replace(pc='futex', mv=False if Bug == 'late_sample' else s.mv))
        elif pc == 'futex': r.append(s._replace(pc='post' if s.mv else 'blocked'))
        elif pc == 'blocked':
            if s.sl == 'short' or (s.sl == 'timed' and s.tm == 'due'): r.append(s._replace(pc='post'))
        elif pc == 'post': r.append(s._replace(mw=0, pc='st2'))
        elif pc == 'st2': r.append(s._replace(pc='done' if s.ex else 'rtm'))
        elif pc == 'rtm':
            r.append(s._replace(tm='none', run=s.run+1, pc='resc') if s.tm == 'due' else s._replace(pc='resc'))
        elif pc == 'resc':
            ok = not s.ex and idle is not None
            if (s.run > 0 or s.retry) and ok: r.append(s._replace(wk=setw(s, idle, 'run'), retry=False, pc='sample'))
            else: r.append(s._replace(retry=False, pc='sample'))
            if s.run > 0 and s.fails > 0 and ok: r.append(s._replace(retry=True, fails=s.fails-1, pc='sample'))
        z = s._replace(q=0)
        for i, w in enumerate(s.wk):
            if w == 'run': r.append(z._replace(run=s.run-1) if s.run else z._replace(wk=setw(s, i, 'commit')))
            elif w == 'commit': r.append(z._replace(wk=setw(s, i, 'probe')))
            elif w == 'probe': r.append(z._replace(wk=setw(s, i, 'wk' if s.run and not s.ex else 'idle')))
            elif w == 'wk': r.append(z._replace(mw=0, wk=setw(s, i, 'sig')) if s.mw else z._replace(wk=setw(s, i, 'run')))
            elif w == 'sig': r.append(sig(z._replace(wk=setw(s, i, 'run'))))
        if s.pr == 'idle' and not s.ex:
            if s.jobs: r.append(z._replace(jobs=s.jobs-1, run=s.run+1, pr='elect'))
            if s.tms and s.tm == 'none': r.append(z._replace(tms=s.tms-1, tm='future', pr='wk'))
        elif s.pr == 'elect':
            ok = idle is not None and not s.ex
            r.append(z._replace(wk=setw(s, idle, 'run'), pr='wk') if ok else z._replace(pr='idle'))
            if ok and s.fails: r.append(z._replace(retry=True, fails=s.fails-1, pr='sig'))
        elif s.pr == 'wk': r.append(z._replace(mw=0, pr='sig') if s.mw else z._replace(pr='idle'))
        elif s.pr == 'sig': r.append(sig(z._replace(pr='idle')))
        if s.tm == 'future': r.append(z._replace(tm='due'))
        if not s.ex: r.append(z._replace(ex=True))
        if s.ex and not s.xs: r.append(sig(z._replace(xs=True)))
        return r
    def inv(s):
        if s.q > 2: return 'QuiescentBound'
        if s.pc == 'blocked' and s.sl == 'inf' and s.pr == 'idle' and not any(x in ('wk', 'sig') for x in s.wk):
            if s.xs: return 'NoLostWakeup'
            if not s.ex and (s.retry or s.tm != 'none' or not free(s) or (s.run and 'probe' not in s.wk)): return 'NoLostWakeup'
    return [init], nxt, inv, lambda s: s.pc == 'done' or (s.pc == 'blocked' and s.sl == 'inf')

W = namedtuple('W', 't p c r sc sp ph since ok')

def wcore(x, p, cfs, psi, mem, gain, busy, Sus, CD, Bug='none'):
    """Port of widthCtlStep (width_ctl.cj:314) lines 371-513 with boolean telemetry."""
    cd0 = 0 if Bug == 'no_cooldown' else CD
    old = x.p; chg = p != old; x = x._replace(p=p); cont = cfs or psi
    rej = lambda y: y._replace(c=cd0 << min(y.r, 4), r=min(y.r+1, 4), ph='D' if cd0 else 'C')
    dec = lambda y: y._replace(c=y.c-1, ph='C' if y.c == 1 else y.ph)
    if chg and x.ph != 'P':
        if x.t > p and Bug != 'no_clamp':
            y = x._replace(t=p, sc=0, sp=0)
            if not cont and y.c > 0: return dec(y)
            return y._replace(ph='C') if y.c == 0 else y
        if x.t == old and x.t < p and not cont and not mem and x.c == x.sc == x.sp == 0: return x._replace(t=p)
    dn = x.t-1 if x.t > 1 else x.t
    if cont:
        if x.ph == 'P':
            y = rej(x._replace(t=min(dn, p)))
            return y._replace(sc=min(x.sc+1, Sus) if cfs else x.sc, sp=min(x.sp+1, Sus) if psi else x.sp)
        x = x._replace(sc=min(x.sc+1, Sus) if cfs else 0, sp=min(x.sp+1, Sus) if psi else 0)
        if not ((cfs and x.sc >= Sus) or (psi and x.sp >= Sus)): return x
        n = max(3*x.t//4, (p+1)//2, (x.t+1)//2, 1)
        return x._replace(t=n, c=cd0, ph='D' if cd0 else 'C', r=0, sc=0, sp=0) if n < x.t else x
    x = x._replace(sc=0, sp=0)
    if x.ph == 'P':
        return rej(x._replace(t=min(dn, p))) if (not gain or mem) else x._replace(ph='C', r=0, t=min(x.t, p))
    if x.c > 0: return dec(x)
    if x.t < p and not mem: return x._replace(t=x.t+1, ph='P') if busy else x._replace(t=p, r=0)
    return x

B = (False, True)
def width(Cap=4, Sus=2, CD=1, Bug='none'):
    inputs = [(p, a, b, m, g, h) for p in range(1, Cap+1) for a in B for b in B for m in B for g in B for h in B]
    def nxt(x):
        out = []
        for i in inputs:
            p, a, b, m, g, h = i
            y = wcore(x, *i, Sus, CD, Bug)
            clamp = p != x.p and x.t > p and (x.ph != 'P' or (not a and not b and g and not m))
            out.append(y._replace(ok=x.ok and not (y.t > x.t and x.since < CD),
                                  since=0 if y.t < x.t and not clamp else min(x.since+1, CD)))
        return out
    inv = lambda x: 'WidthBounds' if not 1 <= x.t <= x.p <= Cap else None if x.ok else 'NoThrash'
    return [W(p, p, 0, 0, 0, 0, 'C', CD, True) for p in range(1, Cap+1)], nxt, inv, None

U = namedtuple('U', 'live clo arm can infl fd uid kops kcan kdy cq ex bad')
def uring(MaxUid=10, GenMod=64, Bug='none'):
    E = frozenset(); G = lambda n: n % GenMod
    arm = lambda x: x._replace(uid=x.uid+1, arm=True, infl=x.infl+1, kops=x.kops | {x.uid+1})
    def nxt(u):
        r = []; n = len(u.cq)
        if not u.live and not u.ex and u.uid+2 <= MaxUid:
            r.append(arm(u._replace(live=True, fd=True, clo=False, can=False, infl=0)))
        if u.live and not u.clo: r.append(u._replace(clo=True))
        if not u.ex: r.append(u._replace(ex=True, clo=u.live))
        for k in u.kops:
            if n < 2: r.append(u._replace(cq=u.cq+(('op', k, True),)))
            if n < 3: r.append(u._replace(cq=u.cq+(('op', k, False),), kops=u.kops-{k}))
        if n <= 2:
            for c in u.kcan:
                m = [k for k in u.kops if G(k) == G(c)]; cc = ('cancel', c, False); x = u._replace(kcan=u.kcan-{c})
                if not m: r.append(x._replace(cq=u.cq+(cc,)))
                for k in m:
                    f = ('op', k, False); y = x._replace(kops=u.kops-{k})
                    r += [y._replace(cq=u.cq+(cc, f)), y._replace(cq=u.cq+(f, cc)),
                          y._replace(cq=u.cq+(cc,), kdy=u.kdy | {k})]
        if n < 4:
            for k in u.kdy: r.append(u._replace(cq=u.cq+(('op', k, False),), kdy=u.kdy-{k}))
        if n:
            tag, k, more = u.cq[0]; x = u._replace(cq=u.cq[1:])
            if u.live and G(k) == G(u.uid):
                y = x._replace(bad=u.bad or k != u.uid)
                if tag == 'cancel':
                    x = (y._replace(can=False, arm=False, infl=0) if Bug == 'cancel_is_drain'
                         else y._replace(can=False, infl=max(u.infl-1, 0)))
                elif more: x = y
                else:
                    x = y._replace(arm=False, infl=max(u.infl-1, 0))
                    if not u.clo and u.uid+2 <= MaxUid: x = arm(x)
            r.append(x)
        if Bug != 'no_cancel' and u.live and u.clo and u.arm and not u.can:
            r.append(u._replace(can=True, infl=u.infl+1, kcan=u.kcan | {u.uid}))
        gate = (u.can or not u.arm) if Bug == 'no_gate' else (u.infl == 0 and not u.arm and not u.can)
        if u.live and u.clo and gate:
            r.append(u._replace(live=False, fd=False, clo=False, arm=False, can=False, infl=0, uid=u.uid+1))
        return r
    def inv(u):
        if u.bad: return 'NoAba'
        if not u.live and (u.kops or u.kcan or u.kdy or u.cq): return 'DrainGate'
        if (u.kops or u.kdy) and not u.fd: return 'FdHeld'
        if u.infl != u.arm + u.can: return 'InflightExact'
    init = U(False, False, False, False, 0, False, 0, E, E, E, (), False, False)
    return [init], nxt, inv, lambda u: not u.live

def explore(m):
    inits, nxt, inv, goal = m
    seen = {}; q = deque(); pred = []; gen = len(inits); order = []
    def add(x):
        if x not in seen:
            seen[x] = len(order); order.append(x); pred.append([]); q.append(x)
            bad = inv(x)
            if bad: raise SystemExit('BFS invariant %s violated: %s' % (bad, x))
        return seen[x]
    for x in inits: add(x)
    while q:
        x = q.popleft(); i = seen[x]
        for y in nxt(x):
            gen += 1; j = add(y)
            if goal: pred[j].append(i)
    trapped = 0
    if goal:  # AG EF goal: no reachable state is cut off from quiescence / a drained slot
        ok = {i for i, x in enumerate(order) if goal(x)}; st = list(ok)
        while st:
            for i in pred[st.pop()]:
                if i not in ok: ok.add(i); st.append(i)
        trapped = len(order) - len(ok)
    return order, gen, trapped

def converge(states, Cap, Sus, CD):
    """Constant telemetry from every reachable controller state: settle or bounded, slow probing."""
    core = {x._replace(since=0, ok=True) for x in states}; worst = 0; gaps = set(); runs = 0
    H = 16*CD + 8*Cap + 8
    for x0 in core:
        for p in range(1, Cap+1):
            for busy, gain in ((True, True), (False, True), (True, False)):
                x = x0; hist = []; runs += 1
                for _ in range(H if gain else 6*(16*CD+2)+H):
                    x = wcore(x, p, False, False, False, gain, busy, Sus, CD); hist.append(x.t)
                if gain:  # converges to pEff and never moves again
                    k = next(i for i in range(len(hist)) if all(t == p for t in hist[i:]))
                    worst = max(worst, k+1)
                else:     # probes never pay off: amplitude 1, period backs off to 16*CD+2
                    tail = hist[-3*(16*CD+2):]; assert max(tail)-min(tail) <= 1
                    up = [i for i in range(1, len(tail)) if tail[i] > tail[i-1]]
                    gaps |= {b-a for a, b in zip(up, up[1:])}
            x = x0; prev = None; runs += 1  # sustained contention: non-increasing, reaches a fixpoint
            for _ in range(H):
                x = wcore(x, p, True, False, False, True, True, Sus, CD)
                assert prev is None or x.t <= prev; prev = x.t
            assert wcore(x, p, True, False, False, True, True, Sus, CD).t == x.t
    assert gaps <= {16*CD+2}, gaps
    return dict(converge_runs=runs, worst_epochs_to_pEff=worst, futile_probe_period=sorted(gaps))

if __name__ == '__main__':
    for name, m in (('schmon', schmon()), ('width', width()), ('uring', uring())):
        if len(sys.argv) > 1 and name not in sys.argv[1:]: continue
        t0 = time.time(); order, gen, trapped = explore(m)
        res = dict(comp=name, distinct=len(order), generated=gen, trapped=trapped)
        if name == 'width':
            res['below_half_entitlement'] = sum(2*x.t < x.p for x in order)
            res.update(converge(order, 4, 2, 1))
        res['secs'] = round(time.time()-t0, 2); print(json.dumps(res), flush=True)
        assert trapped == 0
