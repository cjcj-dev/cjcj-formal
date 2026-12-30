#!/usr/bin/env python3
"""Exhaustive BFS model checker for WasmExecContextThreads & TlsSessionWatchdog.

Pure Python 3, zero external dependencies. Mirrors both TLA+ specs 1:1,
verifies every safety invariant + coverage witnesses on the fixed protocols,
verifies negative-control buggy variants catch their expected invariant
violations, runs an as-written probe for the SessionStore peek/tryRemove
TOCTOU race, and validates TLA+/cfg identifier consistency.

Usage: bfs_wasm_tls.py [-v]
"""
import os
import re
import sys
import time
from collections import namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))
VERBOSE = "-v" in sys.argv[1:]
MAX_STATES = 2_000_000
results = {"PASS": 0, "FAIL": 0, "FIND": 0}


def report(kind, name, detail):
    results[kind] += 1
    print(f"[{kind}] {name}: {detail}", flush=True)


# ------------------------------------------------------------------ BFS engine
Result = namedtuple("Result", "states edges depth actions broken trace")


def explore(model):
    """Exhaustive BFS over all reachable states; returns first violation."""
    init = model.init()
    parent = {init: None}
    level, depth, edges, actions = [init], 0, 0, set()

    def trace(s):
        out = []
        while parent[s] is not None:
            s, label = parent[s]
            out.append(label)
        return out[::-1]

    def broken(s):
        return next((n for n, inv in model.invariants.items() if not inv(s)), None)

    bad0 = broken(init)
    if bad0:
        return Result(1, 0, 0, actions, bad0, [])

    while level:
        nxt = []
        for s in level:
            for label, t in model.next(s):
                edges += 1
                actions.add(label.split("(")[0])
                if t in parent:
                    continue
                parent[t] = (s, label)
                bad = broken(t)
                if bad:
                    return Result(len(parent), edges, depth + 1, actions, bad, trace(t))
                nxt.append(t)
        if len(parent) > MAX_STATES:
            raise RuntimeError(f"state space exceeds {MAX_STATES}")
        level = nxt
        depth += bool(nxt)
    return Result(len(parent), edges, depth, actions, None, [])


def put(tup, i, v):
    return tup[:i] + (v,) + tup[i + 1:]


# ----------------------------------------- 1. WasmExecContextThreads.tla
WX = namedtuple(
    "WX",
    "head regLock next exc thrObj freed thrown life opPc "
    "unregPrev unregNext unregSnapExc unregSnapObj "
    "objSnapNext objSnapExc futexWord waitPc notifierPc",
)


class WasmExecContextThreads:
    """1:1 mirror of WasmExecContextThreads.tla."""

    N = 2
    WAITER = 1
    NOTIFIER = 2
    witnesses = {
        "RegFinish",
        "UnregWriteAndFreeHead",
        "UnregWriteAndFreeNeighbor",
        "ThrowExc",
        "SetObjWrite",
        "WaitLoad",
        "WaitAtomicPark",
        "WaitNotEqual",
        "InitStore",
        "InitNotifyWake",
    }

    def __init__(
        self,
        targeted_field_writes=True,
        atomic_wait_check=True,
        atomic_notify=True,
        only_invariant=None,
    ):
        self.targeted = targeted_field_writes
        self.atomic_wait_check = atomic_wait_check
        self.atomic_notify = atomic_notify
        all_invs = {
            "NoListUaf": self._inv_no_list_uaf,
            "NoLostException": self._inv_no_lost_exception,
            "NoLostAtomicWake": self._inv_no_lost_atomic_wake,
        }
        if only_invariant is not None:
            self.invariants = {only_invariant: all_invs[only_invariant]}
        else:
            self.invariants = all_invs

    def list_nodes(self, s):
        seen = set()
        cur = s.head
        fuel = self.N + 1
        while cur != 0 and fuel > 0:
            seen.add(cur)
            cur = s.next[cur - 1]
            fuel -= 1
        return seen

    def _inv_no_list_uaf(self, s):
        return all(not s.freed[t - 1] for t in self.list_nodes(s))

    def _inv_no_lost_exception(self, s):
        return all(
            not (s.life[i] == "active" and s.thrown[i]) or s.exc[i] == 1
            for i in range(self.N)
        )

    def _inv_no_lost_atomic_wake(self, s):
        if s.notifierPc != "done":
            return True
        return all(s.waitPc[i] != "parked" for i in range(self.N))

    def init(self):
        z = (0,) * self.N
        f = (False,) * self.N
        return WX(
            head=0,
            regLock=0,
            next=z,
            exc=z,
            thrObj=z,
            freed=f,
            thrown=f,
            life=("init",) * self.N,
            opPc=("idle",) * self.N,
            unregPrev=z,
            unregNext=z,
            unregSnapExc=z,
            unregSnapObj=z,
            objSnapNext=z,
            objSnapExc=z,
            futexWord=1,
            waitPc=("idle",) * self.N,
            notifierPc="idle",
        )

    def next(self, s):
        nodes = self.list_nodes(s)
        for i in range(self.N):
            t = i + 1
            lf = s.life[i]
            op = s.opPc[i]
            wp = s.waitPc[i]

            # RegLock(t)
            if lf == "init" and s.regLock == 0:
                yield f"RegLock({t})", s._replace(
                    regLock=t, life=put(s.life, i, "reg_lock")
                )

            # RegFinish(t)
            if lf == "reg_lock":
                yield f"RegFinish({t})", s._replace(
                    next=put(s.next, i, s.head),
                    head=t,
                    regLock=0,
                    life=put(s.life, i, "active"),
                )

            # UnregLock(t)
            if (
                lf == "active"
                and op in ("idle", "done")
                and wp in ("idle", "done")
                and (t != self.NOTIFIER or s.notifierPc in ("idle", "done"))
                and s.regLock == 0
            ):
                yield f"UnregLock({t})", s._replace(
                    regLock=t, life=put(s.life, i, "unreg_lock")
                )

            # UnregTraverse(t)
            if lf == "unreg_lock":
                candidates = [0] + sorted(nodes)
                for p in candidates:
                    matches = (s.head == t) if p == 0 else (s.next[p - 1] == t)
                    if not matches:
                        continue
                    snap_exc = 0 if p == 0 else s.exc[p - 1]
                    snap_obj = 0 if p == 0 else s.thrObj[p - 1]
                    yield f"UnregTraverse({t},prev={p})", s._replace(
                        unregPrev=put(s.unregPrev, i, p),
                        unregNext=put(s.unregNext, i, s.next[i]),
                        unregSnapExc=put(s.unregSnapExc, i, snap_exc),
                        unregSnapObj=put(s.unregSnapObj, i, snap_obj),
                        life=put(s.life, i, "unreg_write"),
                    )

            # UnregWriteAndFree(t)
            if lf == "unreg_write":
                p = s.unregPrev[i]
                nx = s.unregNext[i]
                new_head = nx if p == 0 else s.head
                new_next = put(s.next, i, 0)
                if p != 0:
                    new_next = put(new_next, p - 1, nx)
                new_exc = s.exc
                new_obj = s.thrObj
                if not self.targeted and p != 0:
                    new_exc = put(new_exc, p - 1, s.unregSnapExc[i])
                    new_obj = put(new_obj, p - 1, s.unregSnapObj[i])
                kind = "Head" if p == 0 else "Neighbor"
                yield f"UnregWriteAndFree{kind}({t})", s._replace(
                    head=new_head,
                    next=new_next,
                    exc=new_exc,
                    thrObj=new_obj,
                    freed=put(s.freed, i, True),
                    regLock=0,
                    life=put(s.life, i, "freed"),
                )

            # ThrowExc(t)
            if (
                lf == "active"
                and op in ("idle", "done")
                and wp in ("idle", "done")
                and not s.thrown[i]
            ):
                yield f"ThrowExc({t})", s._replace(
                    exc=put(s.exc, i, 1),
                    thrown=put(s.thrown, i, True),
                )

            # SetObjRead(t)
            if lf == "active" and op == "idle" and wp in ("idle", "done"):
                yield f"SetObjRead({t})", s._replace(
                    objSnapNext=put(s.objSnapNext, i, s.next[i]),
                    objSnapExc=put(s.objSnapExc, i, s.exc[i]),
                    opPc=put(s.opPc, i, "setobj_read"),
                )

            # SetObjWrite(t)
            if lf == "active" and op == "setobj_read":
                new_next = s.next if self.targeted else put(s.next, i, s.objSnapNext[i])
                new_exc = s.exc if self.targeted else put(s.exc, i, s.objSnapExc[i])
                yield f"SetObjWrite({t})", s._replace(
                    thrObj=put(s.thrObj, i, 1),
                    next=new_next,
                    exc=new_exc,
                    opPc=put(s.opPc, i, "done"),
                )

            # WaitLoad(t)
            if (
                t == self.WAITER
                and lf == "active"
                and op in ("idle", "done")
                and wp == "idle"
            ):
                nxt_wp = "checked" if s.futexWord == 1 else "done"
                yield f"WaitLoad({t})", s._replace(waitPc=put(s.waitPc, i, nxt_wp))

            # WaitAtomicPark(t)
            if t == self.WAITER and lf == "active" and wp == "checked":
                if self.atomic_wait_check and s.futexWord != 1:
                    yield f"WaitNotEqual({t})", s._replace(
                        waitPc=put(s.waitPc, i, "done")
                    )
                else:
                    yield f"WaitAtomicPark({t})", s._replace(
                        waitPc=put(s.waitPc, i, "parked")
                    )

            # InitStore(t)
            if (
                t == self.NOTIFIER
                and lf == "active"
                and op in ("idle", "done")
                and s.notifierPc == "idle"
            ):
                yield f"InitStore({t})", s._replace(
                    futexWord=2, notifierPc="stored"
                )

            # InitNotify(t)
            if t == self.NOTIFIER and lf == "active" and s.notifierPc == "stored":
                had_parked = any(w == "parked" for w in s.waitPc)
                if self.atomic_notify:
                    new_wait = tuple(
                        "done" if w == "parked" else w for w in s.waitPc
                    )
                else:
                    new_wait = s.waitPc
                label = "InitNotifyWake" if (self.atomic_notify and had_parked) else "InitNotify"
                yield f"{label}({t})", s._replace(
                    waitPc=new_wait, notifierPc="done"
                )


# ----------------------------------------- 2. TlsSessionWatchdog.tla
TS = namedtuple(
    "TS",
    "now nextId queue sessions armed timers timerDue wpc prematureEvict",
)


class TlsSessionWatchdog:
    """1:1 mirror of TlsSessionWatchdog.tla."""

    CAPACITY = 2
    TIMEOUT = 2
    MAX_TIME = 4
    MAX_PUTS = 3
    witnesses = {
        "Put",
        "PutCapEvict",
        "GetHit",
        "GetMiss",
        "Tick",
        "TimerFire",
        "TimerEvictAtomic",
        "TimerBreak",
        "TimerRearm",
        "TimerRearmEmpty",
        "TimerRearmAlreadyArmed",
    }

    def __init__(
        self,
        single_watchdog=True,
        check_age_on_pop=True,
        atomic_expired_pop=True,
        rearm_after_evict=True,
        only_invariant=None,
    ):
        self.single_watchdog = single_watchdog
        self.check_age_on_pop = check_age_on_pop
        self.atomic_expired_pop = atomic_expired_pop
        self.rearm_after_evict = rearm_after_evict
        all_invs = {
            "AtMostOneTimer": self._inv_at_most_one_timer,
            "NoPrematureEviction": self._inv_no_premature_eviction,
            "WatchdogLive": self._inv_watchdog_live,
        }
        if only_invariant is not None:
            self.invariants = {only_invariant: all_invs[only_invariant]}
        else:
            self.invariants = all_invs

    def _inv_at_most_one_timer(self, s):
        if s.timers > 1:
            return False
        if s.wpc in ("evict", "pop") and s.timers != 0:
            return False
        return True

    def _inv_no_premature_eviction(self, s):
        return not s.prematureEvict

    def _inv_watchdog_live(self, s):
        if len(s.queue) > 0 and s.wpc == "idle":
            return s.armed and s.timers == 1
        return True

    def init(self):
        return TS(
            now=0,
            nextId=1,
            queue=(),
            sessions=frozenset(),
            armed=False,
            timers=0,
            timerDue=0,
            wpc="idle",
            prematureEvict=False,
        )

    def _drain_expired(self, q, now):
        idx = 0
        while idx < len(q) and now - q[idx][1] >= self.TIMEOUT:
            idx += 1
        return q[idx:]

    def _qids(self, q):
        return frozenset(e[0] for e in q)

    def next(self, s):
        # Put
        if s.nextId <= self.MAX_PUTS:
            cap_evict = len(s.queue) == self.CAPACITY
            q0 = s.queue[1:] if cap_evict else s.queue
            q1 = q0 + ((s.nextId, s.now),)
            label = "PutCapEvict" if cap_evict else "Put"
            if not self.single_watchdog:
                new_due = q1[0][1] + self.TIMEOUT
                due = (
                    new_due
                    if (s.timers == 0 or new_due < s.timerDue)
                    else s.timerDue
                )
                yield f"{label}({s.nextId}@{s.now})", s._replace(
                    queue=q1,
                    sessions=self._qids(q1),
                    nextId=s.nextId + 1,
                    armed=True,
                    timers=s.timers + 1,
                    timerDue=due,
                )
            elif s.armed:
                yield f"{label}({s.nextId}@{s.now})", s._replace(
                    queue=q1,
                    sessions=self._qids(q1),
                    nextId=s.nextId + 1,
                )
            else:
                q2 = self._drain_expired(q1, s.now)
                non_empty = len(q2) > 0
                yield f"{label}({s.nextId}@{s.now})", s._replace(
                    queue=q2,
                    sessions=self._qids(q2),
                    nextId=s.nextId + 1,
                    armed=non_empty,
                    timers=s.timers + (1 if non_empty else 0),
                    timerDue=(q2[0][1] + self.TIMEOUT) if non_empty else 0,
                )

        # GetHit / GetMiss
        if s.sessions:
            yield "GetHit()", s
        if len(s.sessions) < self.MAX_PUTS:
            yield "GetMiss()", s

        # Tick
        if s.now < self.MAX_TIME:
            yield f"Tick({s.now + 1})", s._replace(now=s.now + 1)

        # TimerFire
        if s.timers > 0 and s.wpc == "idle" and s.now >= s.timerDue:
            yield f"TimerFire(@{s.now})", s._replace(
                timers=s.timers - 1, wpc="evict"
            )

        # TimerBlindPop (pre-fix buggy callback)
        if not self.check_age_on_pop and s.wpc == "evict":
            if s.queue:
                head = s.queue[0]
                prem = s.prematureEvict or (s.now - head[1] < self.TIMEOUT)
                q2 = s.queue[1:]
                yield f"TimerBlindPop({head[0]})", s._replace(
                    queue=q2,
                    sessions=self._qids(q2),
                    armed=False,
                    wpc="idle",
                    prematureEvict=prem,
                )
            else:
                yield "TimerBlindPopEmpty()", s._replace(armed=False, wpc="idle")

        # TimerEvictAtomic (fixed atomic check+pop)
        if (
            self.check_age_on_pop
            and self.atomic_expired_pop
            and s.wpc == "evict"
            and s.queue
            and s.now - s.queue[0][1] >= self.TIMEOUT
        ):
            head = s.queue[0]
            q2 = s.queue[1:]
            yield f"TimerEvictAtomic({head[0]})", s._replace(
                queue=q2, sessions=self._qids(q2)
            )

        # TimerPeekExpired + TimerPopAfterPeek (as-written sessions.cj unlocked split)
        if (
            self.check_age_on_pop
            and not self.atomic_expired_pop
            and s.wpc == "evict"
            and s.queue
            and s.now - s.queue[0][1] >= self.TIMEOUT
        ):
            yield f"TimerPeekExpired({s.queue[0][0]})", s._replace(wpc="pop")

        if (
            self.check_age_on_pop
            and not self.atomic_expired_pop
            and s.wpc == "pop"
        ):
            if s.queue:
                head = s.queue[0]
                prem = s.prematureEvict or (s.now - head[1] < self.TIMEOUT)
                q2 = s.queue[1:]
                yield f"TimerPopAfterPeek({head[0]})", s._replace(
                    queue=q2,
                    sessions=self._qids(q2),
                    wpc="evict",
                    prematureEvict=prem,
                )
            else:
                yield "TimerPopAfterPeekEmpty()", s._replace(wpc="evict")

        # TimerBreak
        if (
            self.check_age_on_pop
            and s.wpc == "evict"
            and (not s.queue or s.now - s.queue[0][1] < self.TIMEOUT)
        ):
            yield "TimerBreak()", s._replace(
                armed=False,
                wpc="rearm" if self.rearm_after_evict else "idle",
            )

        # TimerRearm
        if s.wpc == "rearm":
            if not s.queue:
                yield "TimerRearmEmpty()", s._replace(wpc="idle")
            elif s.armed:
                yield "TimerRearmAlreadyArmed()", s._replace(wpc="idle")
            else:
                q2 = self._drain_expired(s.queue, s.now)
                non_empty = len(q2) > 0
                yield "TimerRearm()", s._replace(
                    queue=q2,
                    sessions=self._qids(q2),
                    armed=non_empty,
                    timers=s.timers + (1 if non_empty else 0),
                    timerDue=(q2[0][1] + self.TIMEOUT) if non_empty else 0,
                    wpc="idle",
                )


# ------------------------------------------------------------------ Drivers
def check_fixed(name, model):
    r = explore(model)
    missing = model.witnesses - r.actions
    if r.broken:
        report("FAIL", f"{name}/fixed", f"{r.broken} violated: {' > '.join(r.trace)}")
    elif missing:
        report("FAIL", f"{name}/fixed", f"vacuous, never reached {sorted(missing)}")
    else:
        report(
            "PASS",
            f"{name}/fixed",
            f"{r.states} states, {r.edges} edges, depth {r.depth}; "
            f"{len(model.invariants)} invariants, {len(model.witnesses)} witnesses reached",
        )
    return r.states


def check_buggy(name, toggle, model, expect):
    r = explore(model)
    if r.broken == expect:
        report("PASS", f"{name}/neg:{toggle}", f"caught {expect} in {len(r.trace)} steps")
        if VERBOSE:
            print("         " + " > ".join(r.trace))
    else:
        report("FAIL", f"{name}/neg:{toggle}", f"expected {expect}, got {r.broken}")


def lint_tla(mod):
    tla_path = os.path.join(HERE, mod + ".tla")
    cfg_path = os.path.join(HERE, mod + ".cfg")
    with open(tla_path, encoding="utf-8") as f:
        tla = f.read()
    with open(cfg_path, encoding="utf-8") as f:
        cfg = f.read()
    errs = []
    if not re.search(rf"^-+ MODULE {mod} -+$", tla, re.M) or not re.search(
        r"^=+$", tla, re.M
    ):
        errs.append("module header/footer")
    for name in re.findall(r"^(?:INIT|NEXT|INVARIANT)\s+(\w+)", cfg, re.M):
        if not re.search(rf"^{name}\s*==", tla, re.M):
            errs.append(f"undefined {name}")
    m = re.search(r"^CONSTANTS(.*?)^VARIABLES", tla, re.M | re.S)
    if not m:
        errs.append("missing CONSTANTS..VARIABLES block")
    else:
        decl = re.sub(r"\\\*.*", "", m.group(1))
        declared = set(re.findall(r"\w+", decl))
        assigned = set(re.findall(r"^\s+(\w+)\s*=", cfg, re.M))
        if declared != assigned:
            errs.append(f"constants differ: {sorted(declared ^ assigned)}")
    return errs


def main():
    start = time.time()

    print("== 1. WasmExecContextThreads (rt_wasm --wasm-threads)")
    check_fixed("WasmExecContextThreads", WasmExecContextThreads())
    check_buggy(
        "WasmExecContextThreads",
        "whole-struct-76B-rmw(NoListUaf)",
        WasmExecContextThreads(targeted_field_writes=False, only_invariant="NoListUaf"),
        "NoListUaf",
    )
    check_buggy(
        "WasmExecContextThreads",
        "whole-struct-76B-rmw(NoLostException)",
        WasmExecContextThreads(
            targeted_field_writes=False, only_invariant="NoLostException"
        ),
        "NoLostException",
    )
    check_buggy(
        "WasmExecContextThreads",
        "split-wait-check-then-park",
        WasmExecContextThreads(
            atomic_wait_check=False, only_invariant="NoLostAtomicWake"
        ),
        "NoLostAtomicWake",
    )
    check_buggy(
        "WasmExecContextThreads",
        "missing-default-atomic-notify",
        WasmExecContextThreads(atomic_notify=False, only_invariant="NoLostAtomicWake"),
        "NoLostAtomicWake",
    )

    print("== 2. TlsSessionWatchdog (stdx.net.tls SessionStore)")
    check_fixed("TlsSessionWatchdog", TlsSessionWatchdog())
    check_buggy(
        "TlsSessionWatchdog",
        "per-put-unconditional-timer",
        TlsSessionWatchdog(
            single_watchdog=False, check_age_on_pop=False, only_invariant="AtMostOneTimer"
        ),
        "AtMostOneTimer",
    )
    check_buggy(
        "TlsSessionWatchdog",
        "blind-tryRemove",
        TlsSessionWatchdog(
            single_watchdog=True,
            check_age_on_pop=False,
            only_invariant="NoPrematureEviction",
        ),
        "NoPrematureEviction",
    )
    check_buggy(
        "TlsSessionWatchdog",
        "missing-rearm-after-evict",
        TlsSessionWatchdog(rearm_after_evict=False, only_invariant="WatchdogLive"),
        "WatchdogLive",
    )

    print("== 3. As-written probe: sessions.cj unlocked peek() + tryRemove() TOCTOU")
    r_find = explore(
        TlsSessionWatchdog(
            single_watchdog=True,
            check_age_on_pop=True,
            atomic_expired_pop=False,
        )
    )
    if r_find.broken == "NoPrematureEviction":
        report(
            "FIND",
            "TlsSessionWatchdog/as-written",
            "unlocked queue.peek()+age check racing enqueue() capacity-evict causes "
            "queue.tryRemove() to evict an unexpired session: "
            + " > ".join(r_find.trace),
        )
    else:
        report(
            "FAIL",
            "TlsSessionWatchdog/as-written",
            f"expected NoPrematureEviction finding, got {r_find.broken}",
        )

    print("== 4. TLA+ / cfg consistency lint")
    for mod in ("WasmExecContextThreads", "TlsSessionWatchdog"):
        errs = lint_tla(mod)
        report(
            "FAIL" if errs else "PASS",
            f"lint {mod}",
            "; ".join(errs) or "spec and cfg identifiers agree",
        )

    print(
        f"== {results['PASS']} passed, {results['FAIL']} failed, "
        f"{results['FIND']} findings in {time.time() - start:.2f}s"
    )
    return 1 if results["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
