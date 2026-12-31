#!/usr/bin/env python3
"""Explicit-state BFS of the poller protocol, written separately from the TLA+
module (same abstraction). Production must be clean, every negative control must
violate its own invariant, and the wait-only variant is a non-blocking [FIND]."""
import sys
from collections import deque, namedtuple

F = ("be slot pc gen st cookie pin closing mask data edge ev refs timed got "
     "timer firing stale op ccq canc cpc bad")
S = namedtuple("S", F)
NW, RDY, WT, CJ = "nowait", "ready", "wait", "cjt"
PROD = dict(gen=True, keep=True, repark=True, drain=True, urefs=True,
            waitonly=False, honour=False)
MAXGEN = 1


def unblock(s, ready):
    """pollUnblock: only the CAS winner owns the CJThread pointer."""
    nx = RDY if ready else NW
    if s.slot in (RDY, nx):
        return s
    if s.slot == CJ:
        if s.pc != "parked":
            return s._replace(bad="doublewake")
        return s._replace(slot=nx, pc="resumed")
    return s._replace(slot=nx)


def succ(s, c):
    r, out = s._replace, []
    add = lambda name, t: out.append((name, t))
    poll, pc = s.be in ("epoll", "kqueue"), s.pc
    tmo = s.timed and s.mask
    # coroutine
    if pc == "idle" and s.st == "live" and not s.closing:
        add("pin", r(pc="try", refs=1))
    elif pc == "try":
        if poll:
            add("io", r(data=False, pc="fin") if s.data else r(pc="arm"))
        elif s.be == "iocp":
            add("io-immediate", r(pc="fin"))
            add("submit", r(op="pending", canc=False, pc="arm"))
        else:
            add("submit", r(op="pending", canc=False, pc="uwait"))
    elif pc == "arm":
        add("wait-forever", r(timed=False, pc="reserve"))
        if poll and s.slot == RDY:
            add("consume", r(slot=NW, pc="try"))
        else:
            add("wait-timed", r(timed=True, mask=False, timer="armed", pc="reserve"))
    elif pc == "reserve":
        if s.slot == RDY and c["keep"]:
            add("reserve-ready", r(slot=NW, got=not poll or not s.closing, pc="after"))
        else:
            add("reserve", r(slot=WT, pc="check"))
    elif pc == "check":
        if not s.canc and (s.closing or tmo):
            add("check-abort", r(slot=NW if s.slot == WT else s.slot, got=False, pc="after"))
        else:
            add("check", r(pc="park"))
    elif pc == "park":
        add("park", r(slot=CJ, pc="parked") if s.slot == WT else r(pc="resumed"))
    elif pc == "resumed":
        add("resume", r(got=s.slot == RDY and (not poll or not s.closing),
                        slot=NW if s.slot == RDY else s.slot, pc="after"))
    elif pc == "after":
        if s.firing == 0 or not c["drain"]:
            add("drain-timer", r(timer="off", stale=s.stale or s.firing != 0, pc="ret"))
    elif pc == "ret":
        if s.be == "iocp":
            if s.got:  # schedWinAwait returns only after consuming READY
                add("complete", r(op="none" if s.op == "done" else s.op,
                                  canc=False, pc="fin"))
            elif (s.closing or tmo) and not s.canc:
                add("CancelIoEx", r(canc=True, timed=False,
                                    pc="reserve" if c["repark"] else "fin"))
            else:
                add("rewait", r(pc="reserve"))
        elif s.closing:
            add("ret-close", r(pc="fin"))
        elif s.got and (c["honour"] or not tmo):
            add("ret-ready", r(pc="try"))
        elif tmo:
            add("ret-timeout", r(pc="arm" if c["waitonly"] else "try"))
        else:
            add("ret-bogus", r(bad="falseclose", pc="fin"))
    elif pc == "fin":
        add("unpin", r(refs=0, timed=False, got=False, pc="idle"))
    # kernel
    if poll and s.st == "live":
        add("arrive", r(data=True, edge=True))
        if s.be == "epoll":
            add("spurious", r(edge=True))
    if s.op == "pending":
        if s.be == "iocp":
            add("packet", r(op="packet"))
        else:
            add("op-cqe", r(op="none", pc=pc if s.ccq and c["urefs"] else "fin"))
            if pc == "uwait" and not s.canc:
                add("cancel-sqe", r(canc=True, ccq=True))
    if s.ccq:
        add("cancel-cqe", r(ccq=False, pc="fin" if s.op == "none" and pc == "uwait" else pc))
    # poller thread
    if s.ev is None:
        if poll and s.edge and s.cookie is not None:
            add("harvest", r(edge=False, ev=s.cookie))
        if s.op == "packet":
            add("dequeue", r(op="harv", ev=s.gen))
    elif not s.pin:
        if s.cookie == s.ev:
            add("pin-event", r(pin=True))
        elif c["gen"]:
            add("drop-stale", r(ev=None))
        else:
            add("pin-stale", r(pin=True, bad="staleevent"))
    if s.pin:
        add("dispatch", unblock(r(pin=False, ev=None,
                                  op="done" if s.op == "harv" else s.op), True))
    # timer
    if s.timer == "armed":
        add("fire", r(timer="off", firing=1))
    if s.firing == 1:
        add("set-mask", r(mask=True, firing=2, bad="latetimer" if s.stale else s.bad))
    if s.firing == 2:
        add("timer-wake", unblock(r(firing=0, stale=False), False))
    # close / reuse
    if s.st == "live" and not s.closing:
        add("close", r(closing=True, st="busy", cpc="wake"))
    if s.cpc == "wake":
        add("close-wake", unblock(r(cpc="drain"), False))
    elif s.cpc == "drain" and s.refs == 0:
        add("close-drained", r(cpc="del"))
    elif s.cpc == "del" and not s.pin:
        add("poll-del", r(cookie=None, cpc="os"))
    elif s.cpc == "os":
        add("close(2)", r(cpc="none", st="free", closing=False, slot=NW,
                          data=False, edge=False, mask=False))
    if s.st == "free" and s.gen < MAXGEN:
        add("reopen", r(st="live", gen=s.gen + 1, cookie=s.gen + 1))
    return out


def check(s):
    if s.bad != "ok":
        return s.bad
    if (s.slot == CJ) != (s.pc == "parked"):
        return "doublewake"
    if s.pc == "parked":
        coming = s.firing or s.timer == "armed" or s.cpc == "wake"
        if s.be in ("epoll", "kqueue") and s.data and not (s.edge or s.ev == s.gen or coming):
            return "lostwakeup"
        if s.be == "iocp" and s.op not in ("pending", "packet", "harv"):
            return "lostwakeup"
        if s.closing and not s.canc and s.cpc != "wake":
            return "lostwakeup"
        if s.timed and s.mask and not s.canc and not s.firing:
            return "lostwakeup"
    if s.pc == "uwait" and s.op != "pending" and not s.ccq:
        return "lostwakeup"
    if s.pc in ("fin", "idle") and (s.op != "none" or s.ccq):
        return "bufferlost"
    if s.be == "iocp" and s.pc == "ret" and s.got and s.op != "done":
        return "earlyready"
    if s.cpc in ("del", "os") and s.refs:
        return "closewithrefs"
    return None


def explore(be, **over):
    c = dict(PROD, **over)
    s0 = S(be, NW, "idle", 0, "live", 0, False, False, False, False, False, None,
           0, False, False, "off", 0, False, "none", False, False, "none", "ok")
    par, q, rev = {s0: None}, deque([s0]), {}
    while q:
        s = q.popleft()
        bad = check(s)
        if bad:
            tr = []
            while par[s]:
                s, a = par[s]
                tr.append(a)
            return len(par), bad, tr[::-1]
        for a, t in succ(s, c):
            rev.setdefault(t, []).append(s)
            if t not in par:
                par[t] = (s, a)
                q.append(t)
    # every closing state can still finish the close (no trapped state)
    ok = {s for s in par if not s.closing}
    st = list(ok)
    while st:
        for p in rev.get(st.pop(), ()):
            if p not in ok:
                ok.add(p)
                st.append(p)
    return len(par), (None if len(ok) == len(par) else "closestuck"), []


NEG = [("no generation check", dict(gen=False), ("epoll", "kqueue"), "staleevent"),
       ("READY cleared before park", dict(keep=False), ("epoll", "kqueue"), "lostwakeup"),
       ("IOCP returns after CancelIoEx", dict(repark=False), ("iocp",), "bufferlost"),
       ("timer not drained", dict(drain=False), ("epoll", "kqueue"), "latetimer"),
       ("io_uring readied on op CQE", dict(urefs=False), ("uring",), "bufferlost")]


def main():
    fail = 0
    for be in ("epoll", "kqueue", "iocp", "uring"):
        n, bad, tr = explore(be)
        print(f"[BFS] {be:7s} production: {n} states, {bad or 'clean'}")
        if bad:
            fail = 1
            print("      " + " > ".join(tr))
    for name, over, bes, want in NEG:
        for be in bes:
            n, bad, tr = explore(be, **over)
            good = bad == want
            fail |= not good
            print(f"[NEG] {be:7s} {name}: {bad} {'(expected)' if good else 'WANTED ' + want}")
    for be in ("epoll", "kqueue"):
        n, bad, tr = explore(be, waitonly=True)
        print(f"[FIND] {be} wait-only caller after TIMEOUT: {bad}: {' > '.join(tr)}")
        n2, bad2, _ = explore(be, waitonly=True, honour=True)
        print(f"[FIX] {be} READY honoured before the mask: {n2} states, {bad2 or 'clean'}")
        fail |= bad != "lostwakeup" or bad2 is not None
    return int(fail)


if __name__ == "__main__":
    sys.exit(main())
