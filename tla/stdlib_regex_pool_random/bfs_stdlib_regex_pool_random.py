#!/usr/bin/env python3
"""Finite-state checks independent of TLC. No Cangjie, PCRE2 or native calls."""
from collections import deque
from itertools import product
from struct import pack, unpack


class Violation(AssertionError):
    pass


def require(test, name):
    if not test:
        raise Violation(name)


def bfs(initial, successors, fault):
    seen = set(initial)
    work = deque(seen)
    while work:
        current = work.popleft()
        for new in successors(current, fault):
            if new not in seen:
                seen.add(new)
                work.append(new)
    return len(seen)


def changed(seq, i, value):
    return seq[:i] + (value,) + seq[i+1:]


# Per-worker location is a zero-based fast-slot index during probes and
# handoff. Object zero means None. Both slots of a shard share a FIFO.
EMPTY, WRITING, FULL, READING = range(4)
IDLE = ("idle", None, 0, False)
COLD = ((EMPTY,)*4, (0,)*4, ((), ()), (IDLE, IDLE), 0)
WARM = ((FULL, FULL, EMPTY, EMPTY), (1, 2, 0, 0), ((3,), ()), (IDLE, IDLE), 3)


def pool_steps(current, fault):
    states, items, queues, workers, issued = current
    objects = items + queues[0] + queues[1] + tuple(w[2] for w in workers)
    for i, state in enumerate(states):
        owners = [pc for pc, loc, _, _ in workers if loc == i
                  and pc in ("write", "publish", "read", "release")]
        expected = {EMPTY: [], FULL: [], WRITING: ["publish" if items[i] else "write"],
                    READING: ["read" if items[i] else "release"]}
        require(owners == expected[state] and (state != EMPTY or not items[i])
                and (state != FULL or items[i]), "SlotProtocol")
    require(sorted(filter(None, objects)) == list(range(1, issued+1)), "Conservation")
    for w, (pc, slot, obj, clean) in enumerate(workers):
        require(pc != "use" or clean, "ResetBeforeReuse")
        require(bool(obj) == (pc in ("release", "reset", "use", "put2", "putQ", "write")),
                "Ownership")

        def step(client, flags=states, payload=items, fifo=queues, total=issued):
            return flags, payload, fifo, changed(workers, w, client), total

        if pc in ("idle", "use", "put2", "get2"):
            put = pc in ("use", "put2")
            for i in ((0, 2) if slot is None else (slot+1,)):
                if states[i] == (EMPTY if put else FULL):
                    phase = "write" if put else "read"
                    flags = changed(states, i, WRITING if put else READING)
                    yield step((phase, i, obj, False), flags)
                else:
                    phase = ("put" if put else "get") + ("Q" if i % 2 else "2")
                    yield step((phase, i, obj, False))
        elif pc == "write":
            yield step(("publish", slot, 0, False), payload=changed(items, slot, obj))
        elif pc == "publish":
            yield step(IDLE, changed(states, slot, FULL))
        elif pc == "read":
            payload = items if fault == "stale" else changed(items, slot, 0)
            yield step(("release", slot, items[slot], False), payload=payload)
        elif pc == "release":
            yield step(("reset", None, obj, False), changed(states, slot, EMPTY))
        elif pc == "reset":
            yield step(("use", None, obj, fault != "skipReset"))
        elif pc in ("putQ", "getQ"):
            s = slot // 2
            q = queues[s]
            if pc == "putQ":
                yield step(IDLE, fifo=changed(queues, s, q+(obj,)))
            elif q:
                yield step(("reset", None, q[0], False), fifo=changed(queues, s, q[1:]))
            elif issued < 3:
                yield step(("reset", None, issued+1, False), total=issued+1)
            else:
                yield step(IDLE)  # untracked fresh allocation, reset and discard
        else:
            raise AssertionError(pc)


def pool(fault):
    return bfs([COLD, WARM], pool_steps, fault)


def scans():
    for n in range(5):
        for widths in product((False, True), repeat=max(n-1, 0)):
            cont = frozenset(i+1 for i, flag in enumerate(widths) if flag)
            for begin in range(n+1):
                if begin not in cont:
                    for stop in range(begin, n+1):
                        yield n, cont, stop, begin, -1, -1, -1, False


def scan_steps(current, fault):
    n, cont, stop, cursor, prior, start, end, done = current
    require(prior < cursor <= n+1 and cursor not in cont, "Progress")
    if prior >= 0:
        expected = end if start < end else min(set(range(end+1, n+2)) - cont)
        require(cursor == expected and (end <= stop or done), "Progress")
    if done:
        return
    yield current[:-1] + (True,)  # no further match
    for a in range(cursor, n+1):
        for b in range(a, n+1):
            if a in cont or b in cont:
                continue
            nxt = b
            if a == b and fault != "stall":
                nxt += 1
                while nxt in cont and fault != "splitUtf":
                    nxt += 1
            yield n, cont, stop, nxt, cursor, a, b, b > stop or nxt > n


def scan(fault):
    return bfs(scans(), scan_steps, fault)


def group_steps(current, fault):
    rc, positions, named, g, result = current
    if result == "ask":
        if named:
            if not positions:
                action = "missing"
            else:
                try:
                    range(rc)[g]  # checked groups[index] for a resolved name
                except IndexError:
                    action = "arrayBounds"
                else:
                    action = "read"
        elif g == 0:
            action = "whole"
        elif not positions and rc > 1 and g > 0:
            action = "disabled"
        elif g < 0 or g >= rc + (fault == "onePast"):
            action = "invalid"
        else:
            action = "read"
        yield rc, positions, named, g, action
    else:
        require((result == "read") == (positions and 1 <= g <= rc-1)
                and (result == "whole") == (g == 0)
                and (result == "arrayBounds") == (named and positions and g >= rc), "GroupBounds")


def groups(fault):
    return bfs(((rc, enabled and rc > 1, named, g, "ask")
                for rc in (1, 2, 3, 64, 65) for enabled in (False, True)
                for named in (False, True) for g in range(-1, rc+2)
                if not named or (enabled and g > 0)), group_steps, fault)


def cache_steps(current, fault):
    shared, tls, users, refs = current
    live = (shared,) + tls + users
    require(refs == tuple(live.count(i) for i in range(1, 7)), "CacheOwnership")
    for t in (0, 1):
        def release(h):
            return changed(refs, h-1, refs[h-1]-1)

        if users[t]:
            yield shared, tls, changed(users, t, 0), release(users[t])
            continue
        if tls[t]:
            yield shared, changed(tls, t, 0), users, release(tls[t])
        for handles in (range(1, 4), range(4, 7)):
            local = tls[t] in handles
            hit = shared in handles
            if local or hit:
                choices = [tls[t] if local else shared]
            else:
                choices = [h for h in handles if refs[h-1] == 0]
            for h in choices:
                after = list(refs)
                after[h-1] += 1  # caller
                if not local:
                    after[h-1] += 1
                    if tls[t]:
                        after[tls[t]-1] -= 1
                    if not hit:
                        after[h-1] += 1
                        if shared and fault != "leak":
                            after[shared-1] -= 1
                yield (shared if local else h, changed(tls, t, h),
                       changed(users, t, h), tuple(after))


def cache(fault):
    return bfs([(0, (0, 0), (0, 0), (0,)*6)], cache_steps, fault)


# random.cj initialMtArray, twist, nextUInt64. Compare the split buffer
# against the infinite-word recurrence with no wraparound indexing.
N, M, MASK = 312, 156, (1 << 64)-1
MATRIX = 0xB5026F5AA96619E9


def temper(w):
    w ^= (w >> 29) & 0x5555555555555555
    w ^= (w << 17) & 0x71D67FFFEDA60000
    w ^= (w << 37) & 0xFFF7EEE000000000
    return w ^ (w >> 43)


def mt(fault):
    for seed in (5489, 0, 1, MASK):
        words = [seed]
        for i in range(1, N):
            prev = words[-1]
            words.append((6364136223846793005 * (prev ^ (prev >> 62)) + i) & MASK)
        buf = [0]*N + words
        mti = N
        for i in range(3*N+1):
            if mti >= N:
                for k in range(N):
                    s = N+k
                    adj = s+1 if k < N-1 else N
                    tap = s+M if k < N-M else s-(N-M)
                    if fault == "wrap" and k == N-1:
                        tap += 1
                    y = (buf[s] & 0xffffffff80000000) | (buf[adj] & 0x7fffffff)
                    buf[s] = buf[tap] ^ (y >> 1) ^ ((-(y & 1)) & MATRIX)
                    buf[k] = temper(buf[s])
                mti = 0
            pair = (words[i] >> 31 << 31) + words[i+1] % (1 << 31)
            raw = words[i+M] ^ (pair // 2) ^ (MATRIX if pair % 2 else 0)
            words.append(raw)
            require(buf[N+mti] == raw and buf[mti] == temper(raw), "Twist")
            if seed == 5489 and i == 0:
                require(buf[mti] == 14514284786278117030, "MT reference word")
            mti += 1


def ranges(fault):
    for maximum in (127, 255):
        for upper in range(1, maximum+1):
            t = maximum - (maximum % upper + 1) % upper
            counts = [0]*upper
            for x in range(-128 if maximum == 127 else 0, maximum+1):
                if x >= 0 and x <= t - (fault == "exclusive"):
                    counts[x % upper] += 1
            require(counts == [(maximum+1)//upper]*upper, "ResidueCounts")


def floats(fault):
    for fmt, p in (("e", 11), ("f", 24), ("d", 53)):
        scale = 1 << p
        mask = scale-1
        for num in (*range(2048), scale//2, mask-1, mask, scale):
            x = (num & (mask + (fault == "wide"))) / scale
            rounded, = unpack(fmt, pack(fmt, x))
            require(0 <= rounded < 1 and x == rounded, "UnitInterval")


CONTROLS = (
    (pool, "stale", "SlotProtocol"), (pool, "skipReset", "ResetBeforeReuse"),
    (scan, "stall", "Progress"), (scan, "splitUtf", "Progress"),
    (groups, "onePast", "GroupBounds"), (cache, "leak", "CacheOwnership"),
    (mt, "wrap", "Twist"), (ranges, "exclusive", "ResidueCounts"),
    (floats, "wide", "UnitInterval"),
)


def main():
    p, s, g, c = (model("none") for model in (pool, scan, groups, cache))
    print(f"[PASS] Python BFS pool {p}, regex {s+g+c} (scan {s}, groups {g}, cache {c})")
    for model in (mt, ranges, floats):
        model("none")
    print("[PASS] MT refills, exhaustive Int8/UInt8 ranges, floating-point rounding")
    for model, fault, expected in CONTROLS:
        try:
            model(fault)
        except Violation as exc:
            if str(exc) != expected:
                raise
        else:
            raise AssertionError(f"undetected {fault}")
    print("[NEG] Python caught", ", ".join(fault for _, fault, _ in CONTROLS))
    return p, s+g+c


if __name__ == "__main__":
    main()
