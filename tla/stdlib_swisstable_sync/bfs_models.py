"""Finite independent state machines. Each transition yields (label, successor)."""
from collections import deque
from typing import NamedTuple


def explore(name, initial, transitions, invariant, fault="", expected=None):
    queue = deque((s, ()) for s in initial)
    seen = {s for s, _ in queue}
    edges = 0
    while queue:
        state, path = queue.popleft()
        error = invariant(state)
        if error:
            trace = " -> ".join(path)
            if error == expected:
                print(f"[PASS] BFS control {fault} violates {error} via {trace}")
                return
            raise RuntimeError(f"{name}: {error} after {trace}: {state}")
        start = edges
        for action, nxt in transitions(state, fault):
            edges += 1
            if nxt not in seen:
                seen.add(nxt)
                queue.append((nxt, path + (action,)))
        if edges == start:
            raise RuntimeError(f"{name}: deadlock after {path}")
    if expected or not seen:
        raise RuntimeError(f"{name}: no witness for {fault or 'initial state'}")
    print(f"[PASS] BFS {name}: {len(seen)} states, {edges} edges")
    return len(seen)


def change(seq, i, v):
    return seq[:i] + (v,) + seq[i+1:]


# Actual bucket positions are one-based here so zero can encode empty.
# Project hash codes to high nibble + low byte as in the TLA+ model.
HIGH = (0, 15, 15, 14, 0, 4, 6, 8)
TAG = (0, 1, 1, 1, 255, 5, 7, 9)


def home(k, cap):
    return HIGH[k] * cap >> 4


def find(b, pool, k):
    mask = len(b) - 1
    i = home(k, len(b))
    for _ in b:
        tag, p = b[i]
        if not tag or (tag == TAG[k] and pool[p] == k):
            return i
        i = (i + 1) & mask
    raise RuntimeError("nonterminating probe")


def place(b, pool, free, k, swap=False):
    i = find(b, pool, k)
    h = home(k, len(b))
    if swap and i == (h+1) % len(b):
        p = b[h][1]
        if {pool[p], k} == {1, 2}:
            pool[p], k = k, pool[p]
    if free:
        p = free.pop()
        pool[p] = k
    else:
        p = len(pool)
        pool.append(k)
    b[i] = TAG[k], p


def build(cap, keys):
    b, pool, free = [(0, 0)] * cap, [0], []
    for k in keys:
        if k:
            place(b, pool, free, k)
    return b, pool, free


def hash_steps(state, fault):
    buckets, entries, holes, live = state
    cap = len(buckets)
    mask = cap - 1
    if cap == 8 and len(live) < 6:
        source = entries[1:]
        if fault == "stop at hole" and 0 in source:
            source = source[:source.index(0)]
        b, pool, free = build(16, source)
        yield "reserve(7-size)", (tuple(b), tuple(pool), tuple(free), live)
    for k in range(1, 5):
        b, pool, free = list(buckets), list(entries), list(holes)
        if k in live:
            hole = find(b, pool, k)
            p = b[hole][1]
            pool[p] = 0
            free.append(p)
            cur = (hole+1) & mask
            while b[cur][0] and fault != "skip shift":
                start = home(pool[b[cur][1]], cap)
                if ((cur-start) & mask) >= ((cur-hole) & mask):
                    b[hole] = b[cur]
                    hole = cur
                cur = (cur+1) & mask
            b[hole] = (128, 0) if fault == "ctrl tombstone" else (0, 0)
            action = "erase"
        else:
            full = len(live) >= cap - (cap >> 2)
            if full:
                b, pool, free = build(2*cap, pool[1:])
                if fault == "lose on grow":
                    b[find(b, pool, 5)] = (0, 0)
            place(b, pool, free, k, not full)
            action = "grow+add" if full else "add"
        yield f"{action}({k})", (tuple(b), tuple(pool), tuple(free), live ^ {k})


def hash_inv(state):
    b, pool, free, live = state
    slots = [p for tag, p in b if tag]
    if any(tag != TAG[pool[p]] or (tag and tag % 2 == 0) for tag, p in b):
        return "CtrlAndLoad"
    if len(slots) != len(live) or len(live) > len(b)*3//4:
        return "CtrlAndLoad"
    if (sorted(slots + list(free)) != list(range(1, len(pool)))
            or any(pool[p] for p in free) or {pool[p] for p in slots} != live):
        return "FreeList"
    for k in range(1, 8):
        if pool[b[find(b, pool, k)][1]] != (k if k in live else 0):
            return "ProbeReachable"


def list_steps(state, fault):
    n, cap, _ = state
    if n:
        yield "remove", (n-1, cap, 0)
    for a in (1, 3):
        need = n+a
        if need <= 18:
            new = cap
            if need > cap:
                new += cap >> 1
                if fault != "omit minimum":
                    new = max(new, need)
            yield f"reserve({a})", (n, new, need)
            yield f"append({a})", (need, new, need)


def list_inv(state):
    n, cap, want = state
    if not 0 <= n <= cap or want > cap:
        return "ListCapacity"


# One split. None means not migrated; an all-zero tuple means migrated empty.
# Use actual masked hashes and separate lists for the two destinations.
HASHES = (0, 32, 16)


class Table(NamedTuple):
    result: int
    old: tuple = (1, 0, 1)
    cells: tuple = (None, None)
    logical: tuple = (1, 0, 1)
    count: int = 2
    reports: int = 0
    head: int = 0
    failed: bool = False
    pre: bool = True
    pub: str = "idle"
    view: str = "enter"
    calls: int = 0


def migrate(t, i):
    if t.cells[i] is not None:
        return t
    cell = tuple(v if h & 31 == i*16 else 0 for v, h in zip(t.old, HASHES))
    return t._replace(cells=change(t.cells, i, cell))


def put(t, k, value, old=False):
    i = (HASHES[k] & 31) >> 4
    if not old:
        t = migrate(t, i)
    row = t.old if old else t.cells[i]
    delta = bool(value) - bool(row[k])
    row = change(row, k, value)
    t = t._replace(logical=change(t.logical, k, value), count=t.count+delta)
    if old:
        return t._replace(old=row)
    return t._replace(cells=change(t.cells, i, row))


def chm_steps(t, fault):
    frozen = t.cells != (None, None)
    if not t.head:
        yield "publish split", t._replace(head=1)
    if t.view == "enter":
        yield "invoke", t._replace(view="callback", calls=t.calls+1)
    if t.view == "callback":
        for k, v in ((0, 0), (1, 2)):
            if not t.head:
                yield f"nested old({k})", put(t, k, v, old=True)
            else:
                yield f"nested new({k})", put(t, k, v)
        if frozen:
            yield "visited", t._replace(view="retry")
        else:
            yield "commit old", put(t, 0, t.result, old=True)._replace(view="done")
    if t.view == "retry":
        u = migrate(t, 0)
        if fault == "stale rebase":
            u = u._replace(cells=((u.cells[0][0], 0, 0), u.cells[1]))
        yield "rebase", put(u, 0, t.result)._replace(
            view="done", calls=t.calls + (fault == "repeat callback"))
    if t.head and t.view in ("retry", "done"):
        for v in (0, 2):
            u = put(t, 2, v)
            if fault == "drop empty" and v == 0 and t.pre:
                u = u._replace(cells=(u.cells[0], None))
            yield f"write split({v})", u
        for i in (0, 1):
            if not t.reports & (1 << i):
                yield f"report({i})", migrate(t, i)._replace(reports=t.reports | (1 << i))
        if t.reports != 3 and not t.failed:
            yield "abort", t._replace(failed=True)
    if t.head and (t.reports == 3 or fault == "early detach") and not t.failed and t.pub == "idle":
        yield "elect", t._replace(pre=False, pub="elected")
    if t.pub == "elected":
        yield "allocation failure", t._replace(pub="idle")
        yield "publish", t._replace(pub="published")


def chm_inv(t):
    if not t.head and (t.cells != (None, None) or not t.pre):
        return "ResizeSafety"
    if (not t.pre or t.pub != "idle") and (t.reports != 3 or t.failed):
        return "ResizeSafety"
    for i, cell in enumerate(t.cells):
        if cell is None and t.reports & (1 << i):
            return "ResizeSafety"
    for k, h in enumerate(HASHES):
        cell = t.cells[(h & 31) >> 4]
        value = cell[k] if cell is not None else t.old[k] if t.pre else 0
        if value != t.logical[k]:
            return "ResizeSafety"
    if (t.calls != int(t.view != "enter") or t.count != sum(map(bool, t.logical))
            or (t.view == "done" and t.logical[0] != t.result)):
        return "EntryView"


# Local states: positive depth holds the carrier, negative depth is saved
# during wait. 'owed' is the client's independent lock/unlock balance.
THREADS = range(3)
ZERO = (0, 0, 0)


def monitor_steps(state, fault):
    depth, owed, ready = state
    owner = next((i for i in THREADS if depth[i] > 0), None)
    parked = frozenset(i for i in THREADS if depth[i] < 0 and i not in ready)
    for i in THREADS:
        d = depth[i]
        if d < 0:
            if i in ready and owner is None:
                yield "resume", (change(depth, i, 1 if fault == "forget depth" else -d),
                                 owed, ready - {i})
            elif i in parked:
                yield "timeout/notify", (depth, owed, ready | {i})
        elif owner in (None, i) or fault == "ignore owner":
            if d < 2:
                yield f"lock({i})", (change(depth, i, d+1), change(owed, i, owed[i]+1), ready)
            if d:
                yield "unlock", (change(depth, i, d-1), change(owed, i, owed[i]-1), ready)
                yield "wait", (change(depth, i, -d), owed, ready)
    if owner is not None and parked:
        yield "notifyAll", (depth, owed, ready | parked)


def monitor_inv(state):
    depth, owed, ready = state
    if sum(d > 0 for d in depth) > 1 or any(depth[i] >= 0 for i in ready):
        return "MutexOwnership"
    if tuple(map(abs, depth)) != owed:
        return "MonitorDepth"


# Per-thread intents: r/w wait on queues, R/W have been signalled and
# must retry that operation. Only writers blocked by readers are counted.
class RW(NamedTuple):
    fair: bool
    reads: tuple = ZERO
    shared: int = 0
    owner: int = -1
    depth: int = 0
    intent: tuple = ("", "", "")
    counted: frozenset = frozenset()


def wake_writer(t):
    if "w" not in t.intent:
        yield t
    for j, op in enumerate(t.intent):
        if op == "w":
            yield t._replace(intent=change(t.intent, j, "W"))


def rw_steps(s, fault):
    for i, op in enumerate(s.intent):
        if op in ("r", "w"):
            continue
        r = s.reads[i]
        own = s.owner == i
        idle = s.owner == -1
        clear = change(s.intent, i, "")
        if op != "W":
            blocked = not own and (not idle or (s.fair and s.counted and not r))
            if blocked:
                yield "queue read", s._replace(intent=change(s.intent, i, "r"))
            if r < 2 and (not blocked or (idle and op == "")):
                yield f"read({i})", s._replace(intent=clear, shared=s.shared+1,
                                              reads=change(s.reads, i, r+1))
            if r:
                t = s._replace(reads=change(s.reads, i, r-1), shared=s.shared-1)
                if not t.shared and idle and fault != "skip last wake":
                    for u in wake_writer(t):
                        yield "last reader", u
                else:
                    yield "read unlock", t
        if op == "R":
            continue
        if own:
            if s.depth < 2:
                yield "reenter", s._replace(depth=s.depth+1)
            if s.depth > 1:
                yield "write unlock", s._replace(depth=s.depth-1)
            else:
                t = s._replace(owner=-1, depth=0)
                if s.shared or s.fair or "w" not in s.intent:
                    t = t._replace(intent=tuple("R" if q == "r" else q for q in t.intent))
                if s.shared:
                    yield "downgrade", t
                else:
                    for u in wake_writer(t):
                        yield "last writer", u
        elif not r:
            if idle and (not s.shared or fault == "ignore readers"):
                yield f"write({i})", s._replace(owner=i, depth=1, intent=clear,
                                               counted=s.counted - {i})
            else:
                yield "queue write", s._replace(intent=change(s.intent, i, "w"),
                                                counted=s.counted | {i} if idle else s.counted - {i})


def rw_inv(s):
    if (s.shared != sum(s.reads) or (s.depth == 0) != (s.owner == -1)
            or any(r and s.owner not in (-1, i) for i, r in enumerate(s.reads))):
        return "RWExclusion"
    if (all(s.intent[i] in ("r", "w") for i in THREADS)
            or any(s.intent[i] not in ("w", "W") for i in s.counted)
            or any(op and (s.reads[i] or s.owner == i) for i, op in enumerate(s.intent))):
        return "WaitQueues"


# Positive request = asleep. Negative = notified but not yet resumed.
def sem_steps(state, fault):
    limit, n, req, waiters = state
    for amount in range(limit+1):
        count = n+amount if fault == "uncapped" else min(limit, n+amount)
        notified = req if fault == "no notify" or not waiters else tuple(-abs(r) for r in req)
        yield f"release({amount})", (limit, count, notified, waiters)
        for i, r in enumerate(req):
            if not r:
                if amount <= n:
                    yield "acquire", (limit, n-amount, req, waiters)
                else:
                    yield "block", (limit, n, change(req, i, amount), waiters+1)
    for i, r in enumerate(req):
        if r < 0:
            if n >= -r or fault == "skip recheck":
                yield "resume", (limit, n+r, change(req, i, 0), waiters-1)
            else:
                yield "repark", (limit, n, change(req, i, -r), waiters)


def sem_inv(state):
    limit, n, req, waiters = state
    if not 0 <= n <= limit:
        return "PermitBounds"
    if sum(map(bool, req)) != waiters or any(0 < r <= n for r in req):
        return "WaiterAccounting"


def run():
    b, pool, free = build(8, [5, 6, 7])
    machines = [
        ("HashMap", [(tuple(b), tuple(pool), tuple(free), frozenset((5, 6, 7)))],
         hash_steps, hash_inv, {"stop at hole": "CtrlAndLoad", "skip shift": "ProbeReachable", "ctrl tombstone": "CtrlAndLoad",
                                "lose on grow": "CtrlAndLoad"}),
        ("ArrayList", [(0, n, 0) for n in (0, 1, 16)], list_steps, list_inv,
         {"omit minimum": "ListCapacity"}),
        ("ConcurrentHashMap", [Table(i) for i in range(3)], chm_steps, chm_inv,
         {"early detach": "ResizeSafety", "drop empty": "ResizeSafety",
          "stale rebase": "ResizeSafety", "repeat callback": "EntryView"}),
        ("ReentrantMutex/Monitor", [(ZERO, ZERO, frozenset())], monitor_steps, monitor_inv,
         {"ignore owner": "MutexOwnership", "forget depth": "MonitorDepth"}),
        ("ReadWriteLock", [RW(False), RW(True)], rw_steps, rw_inv,
         {"ignore readers": "RWExclusion", "skip last wake": "WaitQueues"}),
        ("Semaphore", [(n, n, (0, 0), 0) for n in range(3)], sem_steps, sem_inv,
         {"uncapped": "PermitBounds", "no notify": "WaiterAccounting", "skip recheck": "PermitBounds"}),
    ]
    counts = []
    for name, initial, steps, invariant, controls in machines:
        counts.append(explore(name, initial, steps, invariant))
        for fault, expected in controls.items():
            explore(name, initial, steps, invariant, fault, expected)
    return {"SwissTableHashMap": sum(counts[:3]), "StdSyncPrimitives": sum(counts[3:])}


if __name__ == "__main__":
    print(run())
