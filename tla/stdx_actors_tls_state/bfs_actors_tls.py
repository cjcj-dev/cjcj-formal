"""Independent finite-state traversals of the two TLC configurations."""
from collections import deque
from typing import NamedTuple


def explore(initial, step, invariant, fault=""):
    todo = deque(initial)
    seen = set(initial)
    while todo:
        state = todo.popleft()
        error = invariant(state, fault)
        if error:
            if fault and error == fault:
                print(f"[PASS] BFS rejected mutant {fault}")
                return
            raise AssertionError(f"{error} in {state}")
        for nxt in step(state, fault):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    if fault:
        raise AssertionError(f"undetected mutant {fault}")
    return seen


class Actor(NamedTuple):
    priority: bool
    posted: int = 0
    queue: tuple = ()
    pc: str = "check"
    running: int = 0
    cutoff: int = 0
    result: tuple = (0, 0, 0)
    ready: frozenset = frozenset()
    limit: int = 5
    expired: bool = False
    reply: int = 0  # 0 waiting, -1 timeout, 1..3 Okay/Exc/Err
    observed: bool = False

    def lane(self, j):
        return 2 if self.priority and j == 2 else 1


def actor_step(a, fault):
    change = a._replace
    j = a.posted + 1
    if j <= 3 and sum(a.lane(k) == a.lane(j) for k in a.queue) < 2:
        yield change(posted=j, queue=a.queue + (j,))
    if a.limit == 5:
        yield change(limit=len(a.ready) + (a.pc != "check"))
    if a.pc == "check":
        stop = a.limit < 5 and fault != "shutdown"
        yield change(pc="stop" if stop else "remove")
    elif a.pc == "remove":
        if not a.queue:
            yield change(pc="check")
        else:
            job = a.queue[-1] if fault == "order" else max(a.queue, key=a.lane)
            yield change(pc="run", running=job, cutoff=a.posted,
                         queue=tuple(k for k in a.queue if k != job))
    elif a.pc == "run":
        for outcome in (1, 2, 3):
            results = list(a.result)
            if fault != "publication":
                results[a.running - 1] = outcome
            yield change(pc="check", running=0, cutoff=0,
                         result=tuple(results), ready=a.ready | {a.running})
    if a.posted and not a.reply:
        if not a.expired:
            yield change(expired=True)
        ready = 1 in a.ready
        if ready or a.expired:
            timeout = not ready or (fault == "timeout" and a.expired)
            yield change(reply=-1 if timeout else a.result[0], observed=ready)


def actor_ok(a, fault):
    active = [a.running] if a.running else []
    if sorted([*a.ready, *active, *a.queue]) != list(range(1, a.posted + 1)):
        return "conservation"
    if a.ready != {j for j, v in enumerate(a.result, 1) if v}:
        return "publication"
    if (a.pc == "run") != bool(active) or len(a.ready) + len(active) > a.limit:
        return "shutdown"
    if any(sum(a.lane(j) == p for j in a.queue) > 2 for p in (1, 2)):
        return "capacity"
    if a.running:
        candidates = set(range(1, a.cutoff + 1)) - a.ready
        if a.running != min(candidates, key=lambda j: (-a.lane(j), j)):
            return "order"
    if a.reply == -1 and (a.observed or not a.expired):
        return "timeout"
    if a.reply > 0 and (not a.observed or a.reply != a.result[0]):
        return "result"


KEYS = (b"a", b"ab", b"b")
EMPTY_STORE = ((), (0, 0, 0))


def put(state, key, holder, fault=""):
    q, values = state
    table = list(values)
    if len(q) == 2:
        if fault != "eviction":
            table[KEYS.index(q[0][0])] = 0
        q = q[1:]
    table[KEYS.index(key)] = holder
    return q + ((key, holder, 0),), tuple(table)


def remove(state, key):
    q, values = state
    table = list(values)
    table[KEYS.index(key)] = 0
    return q, tuple(table)


def tick(state):
    q, values = state
    return tuple((k, h, min(2, age + 1)) for k, h, age in q), values


def drain(state):
    q, values = state
    while q and q[0][2] >= 2:
        q, values = remove((q[1:], values), q[0][0])
    return q, values


def store_step(state, fault):
    for key in KEYS:
        yield remove(state, key)
        for holder in (1, 2):
            yield put(state, key, holder, fault)
    yield tick(state)
    yield drain(state)
    yield EMPTY_STORE


def store_ok(state, fault):
    q, values = state
    ages = [age for _, _, age in q]
    if len(q) > 2 or ages != sorted(ages, reverse=True):
        return "fifo"
    newest = {key: h for key, h, _ in q}
    for key, holder in zip(KEYS, values):
        if holder and newest.get(key) != holder:
            return "eviction"


CONFIGS = ((0, 0, 1), (1, 0, 1), (1, 1, 1), (1, 2, 1), (1, 1, 2))
EMPTY_CACHE = (((None, 2), (None, 2)), 0)


def lookup(slots, key, fault):
    for i, (candidate, age) in enumerate(slots):
        if candidate is None or (age >= 2 and fault != "expiry"):
            continue
        if candidate == key or (fault == "identity" and candidate[::2] == key[::2]):
            return i
    return None


def cache_step(state, fault):
    slots, cursor = state
    for key in CONFIGS:
        hit = lookup(slots, key, fault)
        if hit is None:
            new = list(slots)
            new[cursor] = (key, 0)
            yield tuple(new), (cursor + 1) % 2
    yield tuple((key, min(2, age + 1)) for key, age in slots), cursor
    yield tuple((None if age == 2 else key, age) for key, age in slots), cursor


def cache_ok(state, fault):
    slots, cursor = state
    if slots[cursor][1] < slots[1 - cursor][1]:
        return "ring"
    live = [key for key, age in slots if age < 2]
    if len(set(live)) != len(live):
        return "duplicate"
    for key in CONFIGS:
        hit = lookup(slots, key, fault)
        if hit is not None and slots[hit][0] != key:
            return "identity"
        if hit is not None and slots[hit][1] >= 2:
            return "expiry"
        if (hit is None) != (key not in live):
            return "lookup"


NAMES = (b"a", b"ab", b"c")
SERVER = (b"ab", b"a")


def frame(p):
    # Mirror the helper's sole length guard, including its empty-name case.
    if len(p) > 255:
        raise ValueError("oversize name")
    return bytes([len(p)]) + p


class Offer(NamedTuple):
    names: tuple = ()
    wire: bytes = b""
    read: tuple = ()
    pos: int = 0
    phase: str = "offer"
    choice: bytes = b""


def offer_step(a, fault):
    if a.phase == "offer":
        yield a._replace(phase="parse")
        if len(a.names) < 3:
            for p in NAMES:
                part = bytes([len(p) - 1]) + p if fault == "framing" else frame(p)
                yield a._replace(names=a.names + (p,), wire=a.wire + part)
    elif a.phase == "parse":
        if a.pos < len(a.wire):
            start = a.pos + 1
            end = start + a.wire[a.pos]
            yield a._replace(read=a.read + (a.wire[start:end],), pos=end)
        else:
            candidates = a.read if fault == "preference" else SERVER
            pick = next((p for p in candidates if p in a.read and p in SERVER), b"")
            yield a._replace(phase="done", choice=pick)


def offer_ok(a, fault):
    if a.pos > len(a.wire) or a.read != a.names[:len(a.read)]:
        return "framing"
    if a.phase == "done":
        if a.read != a.names:
            return "framing"
        if a.choice != (b"ab" if b"ab" in a.names else b"a" if b"a" in a.names else b""):
            return "preference"


def check_bfs():
    def run(name, initial, step, invariant, faults):
        states = explore(initial, step, invariant)
        print(f"[PASS] BFS {name} | {len(states)} states")
        for fault in faults:
            explore(initial, step, invariant, fault)
        return states

    actors = run("ActorFutureMailbox", [Actor(False), Actor(True)], actor_step, actor_ok,
                 ("order", "shutdown", "publication", "timeout"))
    assert any(a.reply == -1 and 1 in a.ready for a in actors)
    assert any(a.limit < 5 and a.pc == "run" for a in actors)
    store = run("SessionStore", [EMPTY_STORE], store_step, store_ok, ("eviction",))
    cache = run("ContextCache", [EMPTY_CACHE], cache_step, cache_ok, ("identity", "expiry"))
    alpn = run("ALPN", [Offer()], offer_step, offer_ok, ("framing", "preference"))
    return {"ActorFutureMailbox": len(actors), "TlsSessionAlpn": len(store) + len(cache) + len(alpn)}
