#!/usr/bin/env python3
"""Independent explicit-state BFS of SpecChirRefinement.tla.

Transliterates Init/Next/invariants so the distinct-state count can be compared
with TLC. Rules are keyword overrides, used for the negative controls.
"""
import sys
from itertools import product

MIN, MAX, DMIN, DMAX = -8, 7, -3, 2
GOOD = dict(step="gap", bound="hop", div="exact", gate="closed", digest="config", abi="ptrlen")
NEGATIVES = {  # control -> (rule override, invariant that must break)
    "step": (dict(step="lt"), "NoLostTrap"),
    "bound": (dict(bound="nohop"), "NoLostTrap"),
    "div": (dict(div="nomin"), "NoLostTrap"),
    "gate": (dict(gate="nocov"), "GateFailClosed"),
    "digest": (dict(digest="notier"), "CacheSound"),
    "abi": (dict(abi="swapped"), "PanicAbi"),
}
BACKENDS = ("llvm", "wasmC", "wasmF")
TRAPS = ("panic", "ovf", "oob", "dz")
MSG = {
    "wasmC": dict(panic=(100, 1), ovf=(101, 1), oob=(102, 1), dz=(103, 1)),
    "wasmF": dict(panic=(100, 13), ovf=(113, 17), oob=(130, 25), dz=(155, 19)),
}
NOP = (0, 0)
W, DW = range(MIN, MAX + 1), range(DMIN, DMAX + 1)


class Model:
    def __init__(self, **over):
        self.r = dict(GOOD, **over)
        self.memo = {}

    # p for loop = (g, step, start, i, size, limit, hop)
    def elide_step(self, g, step):
        return g >= step if self.r["step"] == "gap" else g >= 1

    def elide_bound(self, hop, start):
        return (hop or self.r["bound"] == "nohop") and start >= 0

    def elide_div(self, xl, yl, yh):
        zero, minm1 = yl <= 0 <= yh, xl == DMIN and yl <= -1 <= yh
        return not zero and (self.r["div"] == "nomin" or not minm1)

    @staticmethod
    def src_div(k, x, y):
        return "dz" if y == 0 else "ovf" if k == "div" and x == DMIN and y == -1 else "ok"

    def push(self, be, t):
        if be == "llvm":
            return NOP
        m = MSG[be][t]
        return m if self.r["abi"] == "ptrlen" else m[::-1]

    def pipe(self, t, c, l):
        gate = l in ("O2", "O3") and (c == "none" or (self.r["gate"] == "nocov" and c == "cov"))
        return t if t != "hot" and c not in ("lto", "custom") and gate else l

    def fresh(self, t, c, l):
        return (self.pipe(t, c, l), c, l)

    def digest(self, t, c, l):
        return self.fresh(t, c, l) if self.r["digest"] == "config" else ("base", c, l)

    def init(self):
        none = ("none",) * 3
        for be, (g, s), st, size, lim, hop in product(
                BACKENDS, ((1, 1), (2, 2), (1, 2)), (-1, 0, 1), range(MAX + 1), W, (False, True)):
            if not hop or lim <= size:
                yield ("head", "loop", be, (g, s, st, st, size, lim, hop), "run", "run", NOP, none)
        iv = [(a, b, v) for a in DW for b in range(a, DMAX + 1) for v in range(a, b + 1)]
        for k, be, x, y in product(("div", "mod"), BACKENDS, iv, iv):
            yield ("head", k, be, x + y, "run", "run", NOP, none)
        one = list(product(("meta", "cold", "hot"), ("none", "cov", "san", "pgo", "lto", "custom"),
                           ("O1", "O2", "O3")))
        for a, b in product(one, one):
            yield ("head", "cgu", "llvm", a + b, "run", "run", NOP, none)

    def step(self, s):
        pc, k, be, p, src, tgt, pan, art = s

        def trap(t, elided):
            return ("done", k, be, p, t, "lost" if elided else t, NOP if elided else self.push(be, t), art)
        if pc == "done":
            return s
        ok = ("done", k, be, p, "ok", "ok", pan, art)
        if k == "loop":
            g, st, start, i, size, lim, hop = p
            if pc == "head":
                if i + g - 1 > MAX:
                    return trap("ovf", False)
                return ("index",) + s[1:] if i + g <= lim else ok
            if pc == "index":
                return ("add",) + s[1:] if 0 <= i < size else trap("oob", self.elide_bound(hop, start))
            if i + st > MAX:
                return trap("ovf", self.elide_step(g, st))
            return ("head", k, be, (g, st, start, i + st, size, lim, hop), src, tgt, pan, art)
        if k in ("div", "mod"):
            xl, xh, x, yl, yh, y = p
            t = self.src_div(k, x, y)
            return ok if t == "ok" else trap(t, self.elide_div(xl, yl, yh))
        if pc == "head":
            return ("build2", k, be, p, src, tgt, pan, self.fresh(*p[:3]))
        hit = self.digest(*p[:3]) == self.digest(*p[3:])
        return ("done", k, be, p, "ok", "ok", pan, art if hit else self.fresh(*p[3:]))

    def cached(self, key, fn):
        if key not in self.memo:
            self.memo[key] = fn()
        return self.memo[key]

    def violated(self, s, complete=True):
        pc, k, be, p, src, tgt, pan, art = s
        if src != tgt:
            return "NoLostTrap"
        if pc == "done" and be != "llvm" and tgt in TRAPS:
            if pan != MSG[be][tgt] or pan[1] < 1 or sum(m == pan for m in MSG[be].values()) != 1:
                return "PanicAbi"
        if k == "cgu":
            t, c, l = p[:3]
            if pc == "build2":
                if art[0] in ("meta", "cold") and not (c == "none" and l != "O1" and t == art[0]):
                    return "GateFailClosed"
                if complete and t != "hot" and c == "none" and l != "O1" and art[0] != t:
                    return "CompleteTier"
            if pc == "done" and art != self.fresh(*p[3:]):
                return "CacheSound"
        if not complete or pc != "head":
            return None
        if k == "loop":
            g, st, start, _, _, _, hop = p
            need = self.cached(("s", g, st), lambda: all(i + st <= MAX for i in W for n in W if i + g <= n))
            if self.elide_step(g, st) != need:
                return "CompleteStep"
            safe = self.cached(("b", g, start, hop), lambda: all(
                0 <= i < z for i in range(start, MAX + 1) for n in W for z in range(MAX + 1)
                if i + g <= n and (not hop or n <= z)))
            if self.elide_bound(hop, start) != safe:
                return "CompleteBound"
        elif k in ("div", "mod"):
            xl, xh, _, yl, yh, _ = p
            safe = self.cached((k, xl, xh, yl, yh), lambda: all(
                self.src_div(k, a, b) == "ok" for a in range(xl, xh + 1) for b in range(yl, yh + 1)))
            el = self.elide_div(xl, yl, yh)
            if k == "div" and el != safe:
                return "CompleteDiv"
            if k == "mod" and safe and not el and not (xl == DMIN and yl <= -1 <= yh):
                return "CompleteMod"
        return None

    def run(self, complete=True):
        """Return (distinct, depth, violated invariant or None, state)."""
        seen, depth = set(), 0
        front = list(dict.fromkeys(self.init()))
        while front:
            depth += 1
            nxt = []
            for s in front:
                if s in seen:
                    continue
                seen.add(s)
                bad = self.violated(s, complete)
                if bad:
                    return len(seen), depth, bad, s
                t = self.step(s)
                if t not in seen:
                    nxt.append(t)
            front = nxt
        return len(seen), depth, None, None


def main():
    n, depth, bad, st = Model().run()
    ok = bad is None
    print(f"BFS main: distinct={n} depth={depth} violation={bad} {st or ''}")
    for name, (over, want) in NEGATIVES.items():
        _, _, got, st = Model(**over).run(complete=False)
        ok &= got == want
        print(f"BFS neg {name}: expected={want} got={got} state={st}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
