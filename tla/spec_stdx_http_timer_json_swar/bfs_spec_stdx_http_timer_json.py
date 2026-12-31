"""Python BFS: exact port of TimerWheel (links, masks, dirty/minCount) and an
independent line/framing enumeration.  Imported by the runner."""
import itertools, random
NONE = -1
class Bug(Exception): pass

class Wheel:
    """timer_wheel.cj, parametrised by geometry. mut: '' = code."""
    __slots__ = ("TK","B0","B1","N0","N1","OVF","due","prev","next","bkt","heads","tails","mind","minc",
                 "m0","dirty","cur","spec","len","mut")
    def __init__(s, n, TK=250, B0=6, B1=6, mut=""):
        s.TK, s.B0, s.B1, s.N0, s.N1 = TK, B0, B1, 1 << B0, 1 << B1
        s.OVF = s.N0 + s.N1; k = s.OVF + 1
        s.due, s.prev, s.next, s.bkt = [0]*n, [NONE]*n, [NONE]*n, [NONE]*n
        s.heads, s.tails, s.mind, s.minc = [NONE]*k, [NONE]*k, [0]*k, [0]*k
        s.m0 = s.dirty = s.cur = s.len = 0; s.spec = False; s.mut = mut
    def key(s): return (tuple(s.due), tuple(s.prev), tuple(s.next), tuple(s.bkt), tuple(s.heads), tuple(s.tails),
                        tuple(s.mind), tuple(s.minc), s.m0, s.dirty, s.cur, s.spec, s.len)
    def load(s, k):
        s.due, s.prev, s.next, s.bkt, s.heads, s.tails, s.mind, s.minc = map(list, k[:8])
        s.m0, s.dirty, s.cur, s.spec, s.len = k[8:]
    def bucket(s, d):
        t = d // s.TK
        if t <= s.cur: return s.cur & (s.N0-1)
        c1, t1 = s.cur >> s.B0, t >> s.B0
        if t1 == c1: return t & (s.N0-1)
        if t1 >> s.B1 == c1 >> s.B1: return s.N0 + (t1 & (s.N1-1))
        return s.OVF
    def first(s):
        if s.m0: return (s.m0 & -s.m0).bit_length() - 1
        return s.OVF if s.heads[s.OVF] != NONE else s.OVF + 1
    def isd(s, b): return s.dirty >> b & 1
    def link(s, i, d, b):
        t = s.tails[b]; s.due[i], s.prev[i], s.next[i], s.bkt[i] = d, t, NONE, b
        if t == NONE:
            s.heads[b] = s.tails[b] = i; s.mind[b] = d; s.minc[b] = 1
            if b < s.OVF: s.m0 |= 1 << b
            s.dirty &= ~(1 << b); return
        s.next[t] = i; s.tails[b] = i; m = s.mind[b]
        if s.isd(b):
            if d <= m: s.mind[b] = d; s.minc[b] = 1; s.dirty &= ~(1 << b)
        elif d < m: s.mind[b] = d; s.minc[b] = 1
        elif d == m: s.minc[b] += 1
    def unlink(s, i):
        b = s.bkt[i]
        if b == NONE: return
        p, n, d = s.prev[i], s.next[i], s.due[i]
        if p == NONE: s.heads[b] = n
        else: s.next[p] = n
        if n == NONE: s.tails[b] = p
        else: s.prev[n] = p
        s.bkt[i] = NONE; s.due[i], s.prev[i], s.next[i] = 0, NONE, NONE; s.len -= 1
        if s.heads[b] == NONE:
            s.mind[b] = s.minc[b] = 0; s.dirty &= ~(1 << b)
            if b < s.OVF and s.mut != "stalemask": s.m0 &= ~(1 << b)
        elif not s.isd(b) and d == s.mind[b]:
            if s.minc[b] > 1: s.minc[b] -= 1
            else:
                s.minc[b] = 0
                if s.mut != "nodirty": s.dirty |= 1 << b
    def set(s, i, d):
        if d is None:
            if s.bkt[i] != NONE: s.unlink(i)
            return
        if s.bkt[i] != NONE:
            if s.due[i] == d: return
            s.unlink(i)
        if s.len == 0: s.cur = d // s.TK; s.spec = True
        s.link(i, d, s.bucket(d)); s.len += 1
    def scan(s, b):
        i, ds = s.heads[b], []
        while i != NONE: ds.append(s.due[i]); i = s.next[i]
        return (min(ds), ds.count(min(ds))) if ds else (0, 0)
    def nxt(s):
        b = s.first()
        if b > s.OVF: return None
        return s.scan(b)[0] if s.isd(b) else s.mind[b]
    def refresh(s, b): s.mind[b], s.minc[b] = s.scan(b); s.dirty &= ~(1 << b)
    def cached(s):
        b = s.first()
        if b > s.OVF: return None
        if s.isd(b): s.refresh(b)
        return s.mind[b]
    def detach(s, b):
        h = s.heads[b]; s.heads[b] = s.tails[b] = NONE; s.mind[b] = s.minc[b] = 0
        s.dirty &= ~(1 << b)
        if b < s.OVF: s.m0 &= ~(1 << b)
        return h
    def reinsert(s, i):
        while i != NONE:
            n = s.next[i]; s.link(i, s.due[i], s.bucket(s.due[i])); i = n
    def pophead(s, b): i = s.heads[b]; s.unlink(i); return i
    def popin(s, b, now):
        if now <= s.mind[b] if s.isd(b) else now < s.mind[b]: return None
        orig, best, cnt = s.tails[b], None, 0
        while True:
            i = s.heads[b]; d = s.due[i]
            if d <= now: s.unlink(i); return i
            if cnt == 0 or d < best: best, cnt = d, 1
            elif d == best: cnt += 1
            if i == orig: break
            nh, t = s.next[i], s.tails[b]
            s.heads[b] = nh; s.prev[nh] = NONE; s.next[t] = i
            s.prev[i], s.next[i] = t, NONE; s.tails[b] = i
        s.mind[b], s.minc[b] = best, cnt; s.dirty &= ~(1 << b); return None
    def pop(s, now):
        if s.len == 0: return None
        nt = now // s.TK
        if s.spec:
            s.spec = False
            if nt < s.cur:
                h = t = NONE
                for b in range(s.OVF):
                    if s.heads[b] == NONE: continue
                    bt = s.tails[b]; bh = s.detach(b)
                    if h == NONE: h = bh
                    else: s.next[t] = bh
                    t = bt
                s.cur = nt; s.reinsert(h)
        n1 = nt >> s.B0; n2 = n1 >> s.B1
        for _ in range(1000):
            b = s.first()
            if b > s.OVF: return None
            c0 = s.cur & (s.N0-1); c1 = s.cur >> s.B0; c2 = c1 >> s.B1
            if b < s.N0:
                bt = c1 << s.B0 | b
                if b != c0:
                    if bt > nt: return None
                    s.cur = bt
                return s.pophead(b) if bt < nt else s.popin(b, now)
            if b < s.OVF:
                b1 = c2 << s.B1 | (b - s.N0)
                if b1 > n1: s.cur = max(s.cur, nt); return None
                if b1 < n1: return s.pophead(b)
                if s.mut == "nocascade": return None
                h = s.detach(b); s.cur = b1 << s.B0; s.reinsert(h); continue
            if n2 <= c2: return None
            o = s.OVF
            if s.isd(o) and s.mind[o] < now: s.refresh(o)
            if s.mind[o] > now or (s.isd(o) and s.mind[o] == now):
                if n2 < (s.mind[o] // s.TK) >> (s.B0 + s.B1): s.cur = max(s.cur, nt); return None
            h = s.detach(o); s.cur = n2 << (s.B0 + s.B1); s.reinsert(h)
        raise Bug("popDue does not terminate")
    def check(s):
        seen = 0
        for b in range(s.OVF + 1):
            i, p, ds = s.heads[b], NONE, []
            while i != NONE:
                if s.bkt[i] != b or s.prev[i] != p or len(ds) > len(s.due): raise Bug("list links")
                if s.bucket(s.due[i]) != b: raise Bug("bucket != bucketFor(cur,due)")
                ds.append(s.due[i]); p, i = i, s.next[i]
            if s.tails[b] != p: raise Bug("tail")
            if b < s.OVF and bool(ds) != bool(s.m0 >> b & 1): raise Bug("occupancy mask")
            if ds:
                if s.isd(b):
                    if s.mind[b] >= min(ds): raise Bug("dirty minDue not a strict lower bound")
                elif (s.mind[b], s.minc[b]) != (min(ds), ds.count(min(ds))): raise Bug("minDue/minCount")
            seen += len(ds)
        if seen != s.len: raise Bug("_len")

def step(w, ref, op, a, b):
    """apply op to the port and the oracle dict; raise Bug on any difference"""
    if op == "set":
        w.set(a, b); ref.pop(a, None)
        if b is not None: ref[a] = b
    elif op == "pop":
        i = w.pop(a)
        if i is None:
            if any(d <= a for d in ref.values()): raise Bug("missed timer")
        elif ref.pop(i, a + 1) > a: raise Bug("early or duplicate pop")
    elif op == "cached": w.cached()
    if w.nxt() != (min(ref.values()) if ref else None): raise Bug("next() is not the exact minimum")
    w.check()

def wheel_bfs(slots, maxnow, delays, mut="", limit=10**7):
    w = Wheel(slots, 2, 1, 1, mut); init = (w.key(), 0); seen = {init}; front = [init]; trans = 0
    while front:
        nf = []
        for k, now in front:
            ref0 = {i: d for i, d in enumerate(k[0]) if k[3][i] != NONE}
            ops = [("set", i, now + d) for i in range(slots) for d in delays] + [("set", i, None) for i in ref0]
            ops += [("pop", now, 0), ("cached", 0, 0)]
            for op, a, b in ops:
                w.load(k); step(w, dict(ref0), op, a, b); trans += 1
                n = (w.key(), now)
                if n not in seen: seen.add(n); nf.append(n)
            if now < maxnow:
                n = (k, now + 1)
                if n not in seen: seen.add(n); nf.append(n)
        front = nf
        if len(seen) > limit: raise Bug("state limit")
    return len(seen), trans

def wheel_random(seed, steps, mut=""):
    """real 250 ms x 64 x 64 geometry, against the oracle, in full"""
    r = random.Random(seed); w = Wheel(24, mut=mut); ref = {}; now = r.randrange(10**7); pops = 0; ovf = 0
    for _ in range(steps):
        x = r.random()
        if x < .45: step(w, ref, "set", r.randrange(24), now + int(10 ** r.uniform(0, 7)))
        elif x < .55: step(w, ref, "set", r.randrange(24), None)
        elif x < .6: step(w, ref, "cached", 0, 0)
        else:
            now += int(10 ** r.uniform(0, 6.3)) if r.random() < .5 else r.randrange(300)
            while True:
                n = len(ref); step(w, ref, "pop", now, 0)
                if len(ref) == n: break
                pops += 1
        ovf += w.heads[w.OVF] != NONE
    return pops, ovf

def order_witness():
    """arm 200 ms then 100 ms; the driver wakes late -> popped in arm order"""
    w = Wheel(2); w.set(0, 200); w.set(1, 100); out = []
    while (i := w.pop(260)) is not None: out.append([200, 100][i])
    w = Wheel(2); w.pop(0); w.set(0, 1); w.pop(1); w.set(0, 31000); w.set(1, 17000); w.set(0, None)
    return out

FV = set("TCSOD")
def line_enum(n):
    """scanner vs. a regular-grammar DFA, every string over 8 byte classes up to length n"""
    cnt = 0
    def scan(q):
        L = len(q); c = 0
        if L < 2 or q[0] == "R" and q[1] == "L": return None
        while c < L and q[c] == "T": c += 1
        if c == 0 or c >= L or q[c] != "C": return None
        b = c + 1
        while b < L and q[b] == "S": b += 1
        e = b
        while e < L and q[e] in FV: e += 1
        if e + 2 > L or q[e] != "R" or q[e+1] != "L": return None
        l = e
        while l > b and q[l-1] == "S": l -= 1
        return c, b, l, e
    import re
    rx = re.compile(r"(T+)C(S*)([TCOD](?:[TCSOD]*[TCOD])?)?(S*)RL")
    for k in range(n + 1):
        for q in itertools.product("TCSRLXOD", repeat=k):
            t = "".join(q); g = scan(t); m = rx.match(t); cnt += 1
            if (g is None) != (m is None): raise Bug("line " + t)
            if m and ("".join(t[g[1]:g[2]]) != (m[3] or "") or g[0] != m.end(1) or g[3] + 2 != m.end()): raise Bug("slice " + t)
    return cnt
