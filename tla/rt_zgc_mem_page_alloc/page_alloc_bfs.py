#!/usr/bin/env python3
"""Concrete model of z_page_allocator.cj with real descriptors, boundary map,
size bins + bitmask and the LRU list.  Unit = one granule.

BFS over all reachable states of a small heap, a seeded random run on a large
heap (reaches the logarithmic bins), negative controls, and FIND scenarios.
"""
import ctypes, mmap, random, sys, time
from collections import deque

NO = None


def bin_for(g):                                   # zExtentBinFor
    if g <= 8:
        return 0 if g == 0 else g - 1
    return min(g.bit_length() - 1 + 5, 31)


class Bad(Exception):
    pass


class Ext:                                        # free-extent index
    def __init__(s, V, bug=""):
        s.map, s.V, s.bug = {}, V, bug
        s.heads, s.mask = [None] * 32, 0
        s.root = [None, None, None, None, None, None]
        s.root[4] = s.root[5] = s.root            # circular LRU sentinel
    # node = [start, size, bprev, bnext, lprev, lnext]

    def raw(s, st, sz):
        d = [st, sz, None, None, None, None]
        s.map[st] = d
        s.map[st + sz - 1] = d
        b = bin_for(sz)
        d[3] = s.heads[b]
        if d[3] is not None:
            d[3][2] = d
        s.heads[b] = d
        s.mask |= 1 << b
        d[4], d[5] = s.root, s.root[5]
        s.root[5][4] = d
        s.root[5] = d

    def unlink(s, d):                             # zExtentUnlink
        st, sz = d[0], d[1]
        s.map.pop(st, None)
        s.map.pop(st + sz - 1, None)
        b = bin_for(sz)
        if d[2] is not None:
            if s.bug != "badunlink":
                d[2][3] = d[3]
        else:
            s.heads[b] = d[3]
        if d[3] is not None:
            d[3][2] = d[2]
        if s.heads[b] is None:
            s.mask &= ~(1 << b)
        d[4][5], d[5][4] = d[5], d[4]

    def insert(s, st, sz):                        # zExtentInsert
        a, n = st, sz
        l = s.map.get(st - 1)
        if l is not None:
            a, n = l[0], n + l[1]
            s.unlink(l)
        r = s.map.get(st + sz)
        if r is not None:
            n += r[1]
            s.unlink(r)
        s.raw(a, n)

    def remove(s, req):                           # zExtentRemove
        if req == 0 or s.mask == 0:
            return NO
        b, best = bin_for(req), None
        if req <= 9 or (b < 31 and req & (req - 1) == 0):
            c = s.mask >> b << b
            if not c:
                return NO
            best = s.heads[(c & -c).bit_length() - 1]
        else:
            cur, k = s.heads[b], 0
            while cur is not None and k < 4:
                if cur[1] >= req:
                    best = cur
                    break
                cur, k = cur[3], k + 1
            if best is None:
                c = s.mask >> (b + 1) << (b + 1)
                if c:
                    best = s.heads[(c & -c).bit_length() - 1]
                else:
                    cur = s.heads[b]
                    while cur is not None:
                        if cur[1] >= req:
                            best = cur
                            break
                        cur = cur[3]
        if best is None:
            return NO
        if best[1] < req:
            raise Bad("bin head smaller than request")
        st, sz = best[0], best[1]
        s.unlink(best)
        if sz > req:
            s.insert(st + req, sz - req)
        return st

    def order(s):
        out, d = [], s.root[5]
        while d is not s.root:
            if d[5][4] is not d:
                raise Bad("LRU link broken")
            out.append((d[0], d[1]))
            d = d[5]
        return out

    def check(s):
        o = s.order()
        ids = {}
        for a, n in o:
            ids.setdefault(bin_for(n), []).append((a, n))
            for k in (a, a + n - 1):
                m = s.map.get(k)
                if m is None or (m[0], m[1]) != (a, n):
                    raise Bad("boundary map wrong")
        if len(s.map) != sum(1 if n == 1 else 2 for _, n in o):
            raise Bad("stale boundary map entry")
        for b in range(32):
            seen, d, p = [], s.heads[b], None
            while d is not None:
                if d[2] is not p or len(seen) > len(o):
                    raise Bad("bin link broken")
                seen.append((d[0], d[1]))
                p, d = d, d[3]
            if seen != ids.get(b, []):
                raise Bad("bin list disagrees with LRU list")
            if bool(s.mask >> b & 1) != bool(seen):
                raise Bad("bin mask wrong")
        return o


class Heap:
    def __init__(s, V, M, R=1, bug=""):
        s.V, s.M, s.R, s.bug = V, M, R, bug
        s.cache, s.vmem = Ext(V, bug), Ext(V, bug)
        s.used, s.pend = set(), set()
        s.top = s.cap = s.ub = s.cb = 0

    @classmethod
    def load(c, st, V, M, R, bug):
        h = c(V, M, R, bug)
        u, p, ca, vm, h.top, h.cap, h.ub, h.cb = st
        h.used, h.pend = set(u), set(p)
        for e in reversed(ca):
            h.cache.raw(*e)
        for e in reversed(vm):
            h.vmem.raw(*e)
        return h

    def uncommit(s, want_total, fail_after=99):   # zUncommitLocked
        done = 0
        while done < want_total:
            d = s.cache.root[4]
            if d is s.cache.root or fail_after == 0:
                break
            fail_after -= 1
            st, sz = d[0], d[1]
            want = -(-(want_total - done) // s.R) * s.R
            take = min(want, sz)
            s.cache.unlink(d)
            if take < sz:
                s.cache.insert(st, sz - take)
            s.vmem.insert(st + sz - take, take)
            s.cb -= take
            s.cap -= take
            done += take
        return done

    def alloc(s, n, nodesc=False, fail_after=99):  # zAllocatePage
        commit = False
        st = s.cache.remove(n)
        if st is not NO:
            s.cb -= n
        else:
            w = s.cap + n                         # zReserveNewLocked
            if w > s.M:
                if w - s.M > s.cb:
                    return "oom-capacity"
                s.uncommit(w - s.M, fail_after)
                if s.cap + n > s.M:
                    return "oom-uncommit"
            st = s.vmem.remove(n)
            if st is NO:
                if n > s.V - s.top:
                    return "oom-virtual"
                st = s.top
                s.top += n
            s.cap += n
            commit = True
        if nodesc:
            if commit:
                s.cap -= n
                s.vmem.insert(st, n)
            else:
                s.cache.insert(st, n)
                s.cb += n
            return "oom-desc"
        s.ub += n
        (s.pend if commit else s.used).add((st, n))
        return (st, n)

    def commit(s, p, ok):
        s.pend.discard(p)
        if ok:
            s.used.add(p)
            return
        s.ub -= p[1]
        s.cap -= p[1]
        if s.bug != "leakrange":
            s.vmem.insert(*p)

    def free(s, p):
        s.used.discard(p)
        s.ub -= p[1]
        s.cb += p[1]
        s.cache.insert(*p)

    def check(s):
        ca, vm = s.cache.check(), s.vmem.check()
        al = sorted(list(s.used) + list(s.pend) + ca + vm)
        pos = 0
        for a, n in al:                           # exact tiling of [0,top)
            if n <= 0 or a != pos:
                raise Bad("overlap or leaked range at %d" % pos)
            pos = a + n
        if pos != s.top or s.top > s.V:
            raise Bad("leaked range below top")
        if s.ub + s.cb != s.cap or s.cap > s.M:
            raise Bad("capacity accounting")
        if s.cb != sum(n for _, n in ca) or \
           s.ub != sum(n for _, n in s.used | s.pend):
            raise Bad("used/cached accounting")
        for lst in (ca, vm):
            q = sorted(lst)
            if any(x[0] + x[1] == y[0] for x, y in zip(q, q[1:])):
                raise Bad("uncoalesced neighbours")
        return (tuple(sorted(s.used)), tuple(sorted(s.pend)), tuple(ca),
                tuple(vm), s.top, s.cap, s.ub, s.cb)


def bfs(V, M, sizes, R=2, bug="", limit=22.0):
    t0, init = time.time(), Heap(V, M).check()
    seen, q, edges, oom = {init}, deque([init]), 0, set()
    while q:
        if time.time() - t0 > limit:
            return ("timeout", len(seen), edges, oom)
        st = q.popleft()
        acts = [("alloc", n, nd, fa) for n in sizes for nd, fa in
                ((False, 99), (True, 99), (False, 0), (False, 1))]
        acts += [("commit", p, ok) for p in st[1] for ok in (True, False)]
        acts += [("free", p) for p in st[0]]
        acts += [("uncommit", k) for k in range(1, st[7] + 1)]
        for a in acts:
            h = Heap.load(st, V, M, R, bug)
            try:
                r = getattr(h, a[0])(*a[1:])
                n = h.check()
            except Bad as e:
                return ("violation: %s after %s" % (e, a), len(seen), edges, oom)
            if a[0] == "alloc" and isinstance(r, str):
                oom.add(r)
                if (n[0], n[1], n[6]) != (st[0], st[1], st[6]):
                    return ("violation: failed alloc changed USED", len(seen), edges, oom)
            edges += 1
            if n not in seen:
                seen.add(n)
                q.append(n)
    return ("ok", len(seen), edges, oom)


def rand_run(V, M, sizes, steps, seed, R=32):
    rng, h = random.Random(seed), Heap(V, M, R)
    for i in range(steps):
        x = rng.random()
        if x < .5:
            h.alloc(rng.choice(sizes), rng.random() < .03, rng.choice((99, 99, 99, 1)))
        elif x < .7 and h.pend:
            h.commit(rng.choice(sorted(h.pend)), rng.random() < .85)
        elif x < .97 and h.used:
            h.free(rng.choice(sorted(h.used)))
        else:
            h.uncommit(rng.randrange(1, M))
        h.check()
    return "ok"


def replay(ops, V, M):
    """ops: n > 0 allocates n units, -k frees the k-th live page (by address)."""
    h, log = Heap(V, M), []
    for o in ops:
        if o > 0:
            r = h.alloc(o)
            log.append("alloc %d -> %s" % (o, r))
            if isinstance(r, tuple) and r in h.pend:
                h.commit(r, True)
            h.check()
            if r == "oom-virtual":
                k = max([n for a, n in h.vmem.order() if a + n == h.top] or [0])
                if k and k + V - h.top >= o:       # contiguous room exists
                    return h, log, o, k
        else:
            u = sorted(h.used)
            if -o > len(u):
                continue
            h.free(u[-o - 1])
            log.append("free %s" % (u[-o - 1],))
            h.check()
    return None


def tail_search(V, M, sizes, tries=3000, seed=1):
    """Allocation fails although [VMEM extent][untouched tail] is contiguous
    and large enough.  Only alloc/free, no injected failures."""
    rng, best = random.Random(seed), None
    for _ in range(tries):
        ops = [rng.choice(sizes) if rng.random() < .55 else -rng.randint(1, 4)
               for _ in range(40)]
        if replay(ops, V, M):
            i = 0
            while i < len(ops):                   # greedy shrink
                c = ops[:i] + ops[i + 1:]
                if replay(c, V, M):
                    ops, i = c, 0
                else:
                    i += 1
            if best is None or len(ops) < len(best):
                best = ops
            if len(best) <= 8:
                break
    return best


def pinned(heap_mib, page_granules):
    M = heap_mib * 16                             # 64 KiB granules
    h, k = Heap(2 * M, M, 32), 0
    while isinstance(h.alloc(page_granules), tuple):
        k += 1
        h.check()
    return k


def zero_len_syscalls():
    libc = ctypes.CDLL(None, use_errno=True)
    m = mmap.mmap(-1, 8192)
    a = ctypes.addressof(ctypes.c_char.from_buffer(m))
    f = [libc.madvise(ctypes.c_void_p(a), ctypes.c_size_t(0), 4),
         libc.mprotect(ctypes.c_void_p(a), ctypes.c_size_t(0), 0)]
    return f


def main():
    bad = 0
    r = bfs(6, 3, (1, 2, 3))
    print("BFS V=6 MAX=3 sizes=1,2,3: %s, %d states, %d transitions, OOM paths hit: %s"
          % (r[0], r[1], r[2], ",".join(sorted(r[3]))))
    bad |= r[0] != "ok" or not {"oom-capacity", "oom-uncommit", "oom-desc"} <= r[3]
    for bug in ("leakrange", "badunlink"):
        r = bfs(8, 4, (1, 2, 3), bug=bug, limit=6)
        print("BFS negative %s: %s" % (bug, r[0]))
        bad |= not r[0].startswith("violation")
    try:
        rand_run(4096, 2048, (1, 2, 3, 9, 11, 16, 17, 32, 33, 100, 300, 512), 6000, 7)
        print("RANDOM V=4096 MAX=2048, 6000 steps: ok")
    except Bad as e:
        bad = 1
        print("RANDOM violation: %s" % e)
    V, M, sizes = 14, 7, (1, 3, 4, 5)
    ops = tail_search(V, M, sizes, 400)
    if ops is None:
        print("TAIL no trace found")
    else:
        h, log, n, k = replay(ops, V, M)
        print("TAIL unit=2MiB, MAX=%d (%dMiB heap) VIRT=%d: alloc %d fails with USED=%d; VMEM extent [%d,%d) "
              "touches VIRTUAL_TOP and the untouched tail is %d, so %d contiguous units are free"
              % (M, 2 * M, V, n, h.ub, h.top - k, h.top, V - h.top, k + V - h.top))
        print("TAIL trace: " + "; ".join(log))
    print("PINNED 300KiB objects, one page each: 16MiB heap %d, 256MiB heap %d; "
          "with 1MiB pages 256MiB heap %d" % (pinned(16, 512), pinned(256, 512), pinned(256, 16)))
    print("ZEROLEN madvise/mprotect(len=0) return %s" % zero_len_syscalls())
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main())
