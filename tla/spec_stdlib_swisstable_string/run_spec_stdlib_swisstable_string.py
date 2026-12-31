#!/usr/bin/env python3
"""Runner: SwissTable HashMap + overlapping-word String.== (stdlib 5ef09e7d).

  python3 run_spec_stdlib_swisstable_string.py [--stdlib DIR]     (or STDLIB_ROOT=DIR)

Phases: 1 anchors  2 source conformance + K.==/modCount audit  3 TLC + negative controls
        4 independent Python BFS (state-count parity) + negative controls  5 Z3
        6 executable 64-bit port of the table checked against dict  7 findings (non-blocking)
All scratch files live in <suite>/.run and are removed on exit.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
SUITE = Path(__file__).resolve().parent
sys.path.insert(0, str(SUITE))
import check_spec_stdlib_swiss_string_smt as smt  # noqa: E402

DEFAULT_STDLIB = "/root/cj_build/wt_010_perf_stdlib"
_JAVA_CAND = os.environ.get("JAVA") or ("/tmp/npt_tlc_dl/jre/bin/java" if Path("/tmp/npt_tlc_dl/jre/bin/java").is_file() else shutil.which("java"))
_JAR_CAND = next((p for p in (os.environ.get("TLA2TOOLS_JAR"), "/tmp/npt_tlc_dl/tla2tools.jar", "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), None)
JAVA = Path(_JAVA_CAND) if _JAVA_CAND else Path("/nonexistent/java")
JAR = Path(_JAR_CAND) if _JAR_CAND else Path("/nonexistent/tla2tools.jar")
MODEL = "SpecStdlibSwissString"
MAP = "stdlib/libs/std/collection/hash_map.cj"
STR = "stdlib/libs/std/core/string.cj"
BUGS = ["StrGap", "StrOob", "EraseEmpty", "NoRefund", "NoTombRehash", "TombFirst", "SwapLost",
        "NoModCheck", "NoCME"]
STRMAX = 300


# ================================================================= 1. anchors
def phase_anchors(root):
    data = json.loads((SUITE / "anchors.json").read_text(encoding="utf-8"))
    n = 0
    for a in data["anchors"]:
        assert a["repo"] == "stdlib" and a["model"] == MODEL, a
        src = (root / a["file"]).read_text(encoding="utf-8")
        for sym in a["symbols"]:
            assert sym in src, f"anchor missing in {a['file']}: {sym}"
            n += 1
    print(f"[1] anchors: {len(data['anchors'])} files, {n}/{n} exact symbols [PASS]")
    return n


# ==================================================== 2. source conformance
def norm(text):
    return re.sub(r"\s+", "", re.sub(r"//[^\n]*", "", text))


SNIPPETS = {   # source fragments the models were derived from, with minimum occurrence counts
    MAP: [
        ("let x = word ^ splat return (x - SWAR_ONES) & !x & SWAR_HIGH", 1),
        ("return word & !(word << 1) & SWAR_HIGH", 1),
        ("return (((w0 & !(w0 << 1)) | (w1 & !(w1 << 1))) & SWAR_HIGH) != 0u64", 1),
        ("return word & SWAR_HIGH", 1),
        ("return Int64((((mask & (0u64 - mask)) >> 7) * SWAR_LANE_MUL) >> 56)", 1),
        ("return (UInt64(h) >> 1) & 0x7Fu64", 1),
        ("* 0x9E3779B97F4A7C15u64) | 1u64", 1),
        ("return cap - (cap >> 2)", 1),
        ("var n: Int64 = (required + ((required + 2) / 3)) - 1", 1),
        ("let nw = if (cap == HASHMAP_MIN_CAPACITY) { 2 } else { cap >> 3 }", 2),
        ("g2Shift = if (cap == HASHMAP_MIN_CAPACITY) { 63u64 } else { shiftForCap(cap) + 3u64 }", 2),
        ("g2Mask = if (cap == HASHMAP_MIN_CAPACITY) { 0 } else { nw - 2 }", 2),
        ("ctrl = Array<UInt64>(nw, repeat: SWAR_HIGH)", 2),
        ("let g2 = wi & !1", 2),
        ("let tag = if (swarHasEmpty2(w0, w1)) { growthLeft++ CTRL_EMPTY } else { CTRL_DELETED }", 2),
        ("if (((old >> sh) & 0xFFu64) == CTRL_EMPTY) { growthLeft-- }", 2),
        ("if (count > threshold - (oldCap >> 3) && oldCap < HASHMAP_MAX_CAPACITY) { rehash(oldCap << 1) } else { rehash(oldCap) }", 2),
        ("newSlots.growthLeft = maxLoadForCap(newCap) - count slots = newSlots threshold = maxLoadForCap(newCap) modCount++", 1),
        ("slots.erase(slotIdx) count-- modCount++", 2),
        ("slots.growthLeft = threshold count = 0 } modCount++", 2),
        ("if (lockVersion != data.modCount) { throw ConcurrentModificationException() }", 2),
        ("data.removeAtSlot(lastIdx) lastIdx = -1 lockVersion = data.modCount", 1),
        ("slotsArr.insertSlot(firstTomb, h, prev.key, prev.value)", 1),
    ],
    STR: [
        ("if (n == 0 || sameStorage(other)) { return true }", 1),
        ("if (n < 17) { if (n >= 8) { let last = n - 8 return ((readU64LE(a, x) ^ readU64LE(b, y)) | (readU64LE(a, x + last) ^ readU64LE(b, y + last))) == 0u64 }", 1),
        ("if (n >= 4) { let last = n - 4 return ((readU32LE(a, x) ^ readU32LE(b, y)) | (readU32LE(a, x + last) ^ readU32LE(b, y + last))) == 0u32 }", 1),
        ("(arrayGetUnchecked(a, x + n - 1) ^ arrayGetUnchecked(b, y + n - 1))) == 0u8", 1),
        ("if (n < 32) { return ((readU64LE(a, x) ^ readU64LE(b, y)) | (readU64LE(a, x + 8) ^ readU64LE(b, y + 8)) | (readU64LE(a, x + n - 16) ^ readU64LE(b, y + n - 16)) | (readU64LE(a, x + n - 8) ^ readU64LE(b, y + n - 8))) == 0u64 }", 1),
        ("if (size <= 64) { return vectorCompare32(a, x, b, y) == 32 && vectorCompare32(a, x + size - 32, b, y + size - 32) == 32 } return firstUnequalVector(a, x, b, y, size) == size", 1),
        ("let last = size - 8 var i = 0 while (i < last) { if (readU64LE(a, x + i) != readU64LE(b, y + i)) { return false } i += 8 } return readU64LE(a, x + last) == readU64LE(b, y + last)", 1),
        ("let pos = if (i > size - 32) { size - 32 } else { i }", 1),
        ("return intrinsicRefEqRawArray(myData, other.myData) && start == other.start", 1),
    ],
}


def phase_source(root):
    total = 0
    for f, items in SNIPPETS.items():
        src = norm((root / f).read_text(encoding="utf-8"))
        for frag, cnt in items:
            got = src.count(norm(frag))
            assert got >= cnt, f"{f}: model/source drift, found {got} < {cnt}: {frag}"
            total += 1
    text = (root / MAP).read_text(encoding="utf-8")
    lines = text.split("\n")
    # step2 += 2 is always followed by g2 = (g2 + step2) & mask
    steps = [i for i, l in enumerate(lines) if l.strip() == "step2 += 2"]
    assert steps and all(re.fullmatch(r"g2 = \(g2 \+ step2\) & (g2Mask|newMask)", lines[i + 1].strip()) for i in steps)
    # every count change publishes a modCount change
    cnt = [i for i, l in enumerate(lines) if l.strip() in ("count++", "count--")]
    assert cnt and all(lines[i + 1].strip() == "modCount++" for i in cnt), "count change without modCount++"
    # every user-visible K.== is followed by a modCount re-check
    cur, local, checked, nolocal, other = "?", False, 0, [], []
    for i, l in enumerate(lines):
        m = re.search(r"\bfunc ([^\s(<]+)", l)
        if m:
            cur, local = m.group(1), "@local" in l
        if re.search(r"\b(lookupKey|key) == (e\.key|unsafe)", l):
            if "modCount" in "\n".join(lines[i + 1:i + 14]):
                checked += 1
            elif local:
                nolocal.append((i + 1, cur))
            else:
                other.append((i + 1, cur))
    assert checked >= 40, checked
    # putWithoutResize is only used on maps private to a constructor / builder
    unchecked = [x for x in other if x[1] != "putWithoutResize"]
    other = [x for x in other if x[1] == "putWithoutResize"]
    print(f"[2] source conformance: {total} fragments, {len(steps)} probe steps, {len(cnt)} count/modCount pairs, "
          f"{checked} global K.== sites re-check modCount "
          f"(exempt: {len(other)} putWithoutResize on unpublished maps, {len(nolocal)} @local) [PASS]")
    return nolocal, unchecked


# ==================================================================== 3. TLC
def tlc(name, cfg, scratch, workers):
    d = scratch / name
    d.mkdir(parents=True)
    p = subprocess.run([str(JAVA), "-XX:+UseParallelGC", "-Xmx512m", f"-Djava.io.tmpdir={d}", "-cp", str(JAR),
                        "tlc2.TLC", "-workers", str(workers), "-nowarning", "-noGenerateSpecTE",
                        "-metadir", str(d / "meta"), "-config", str(cfg), str(SUITE / f"{MODEL}.tla")],
                       capture_output=True, text=True, timeout=180, cwd=d)
    return p.returncode, p.stdout + p.stderr


def phase_tlc(scratch):
    if not (JAVA.is_file() and JAR.is_file()):
        raise AssertionError(f"TLC runtime missing (JAVA={JAVA}, JAR={JAR})")
    base = (SUITE / f"{MODEL}.cfg").read_text()
    jobs = {}
    with ThreadPoolExecutor(4) as ex:
        jobs["none"] = ex.submit(tlc, "none", SUITE / f"{MODEL}.cfg", scratch, 2)
        for b in BUGS:
            cfg = scratch / f"{b}.cfg"
            cfg.write_text(base.replace('Bug = "none"', f'Bug = "{b}"'))
            jobs[b] = ex.submit(tlc, b, cfg, scratch, 1)
    rc, out = jobs["none"].result()
    m = re.search(r"(\d+) states generated, (\d+) distinct states found, 0 states left", out)
    assert rc == 0 and m and "No error has been found" in out, out[-3000:]
    gen, dist = int(m.group(1)), int(m.group(2))
    neg = {}
    for b in BUGS:
        _, o = jobs[b].result()
        v = re.search(r"Invariant (\w+) is violated", o)
        assert v, f"TLC negative control {b} not caught:\n{o[-2000:]}"
        neg[b] = v.group(1)
    print(f"[3] TLC: {gen} states generated, {dist} distinct, 0 errors; negative controls {len(neg)}/{len(BUGS)} caught [PASS]")
    return gen, dist, neg


# ============================================== 4. independent BFS of the model
class Model:
    """Hand-written transition system; shares no code with the TLA+ evaluation."""
    HOME = {1: 0, 2: 0, 3: 0, 4: 2, 5: 1}
    FULL = {1: 7, 2: 7, 3: 9, 4: 11, 5: 13}
    KEYS = (1, 2, 3, 4, 5)
    NOP = ("none", 0, -1, False, False)
    NOI = (False, 0, frozenset(), False, -1)

    def __init__(self, bug):
        self.bug = bug
        self.cover = set()

    def path(self, k, t):
        g = len(t) // 2
        x, out = self.HOME[k] // (4 // g), []
        for i in range(g):
            x = (x + i) % g
            out.append(x)
        return out

    def walk(self, k, t):
        for x in self.path(k, t):
            yield x
            if 0 in t[2 * x:2 * x + 2]:
                return

    def find(self, k, t):
        for x in self.walk(k, t):
            for s in (2 * x, 2 * x + 1):
                if t[s] == k:
                    return s
        return -1

    def fresh(self, k, t):
        return next(s for x in self.path(k, t) for s in (2 * x, 2 * x + 1) if t[s] <= 0)

    @staticmethod
    def thr(t):
        return len(t) - len(t) // 4

    @staticmethod
    def put(t, *kv):
        t = list(t)
        for s, v in kv:
            t[s] = v
        return tuple(t)

    def rehash(self, t, cap):
        n = (0,) * cap
        for k in t:
            if k > 0:
                n = self.put(n, (self.fresh(k, n), k))
        return n, self.thr(n) - sum(k > 0 for k in t)

    def ins_fresh(self, tl, k):
        t, l = tl
        s = self.fresh(k, t)
        return self.put(t, (s, k)), l - (t[s] == 0)

    def insert(self, k, t, l, swap):
        c, tomb, sw, emp = sum(x > 0 for x in t), -1, -1, -1
        for x in self.walk(k, t):
            for s in (2 * x, 2 * x + 1):
                if t[s] > 0 and self.FULL[t[s]] == self.FULL[k] and sw < 0 and swap:
                    sw = s
            es = [s for s in (2 * x, 2 * x + 1) if t[s] == 0]
            if es:
                emp = es[0]
            elif tomb < 0:
                tomb = next((s for s in (2 * x, 2 * x + 1) if t[s] == -1), -1)
        if c >= self.thr(t):
            self.cover.add("grow")
            return self.ins_fresh(self.rehash(t, 2 * len(t)), k)
        if tomb < 0 and l <= 0 and self.bug != "NoTombRehash":
            dbl = c > self.thr(t) - len(t) // 8
            self.cover.add("rehash-double" if dbl else "rehash-same-cap")
            return self.ins_fresh(self.rehash(t, len(t) * (2 if dbl else 1)), k)
        tgt = tomb if tomb >= 0 else emp
        if tomb >= 0:
            self.cover.add("tombstone-reuse")
        else:
            l -= 1
        if sw < 0:
            return self.put(t, (tgt, k)), l
        self.cover.add("swapSlot")
        return (self.put(t, (sw, k)) if self.bug == "SwapLost" else self.put(t, (tgt, t[sw]), (sw, k))), l

    def erase(self, s, t, l):
        b = s & ~1
        if 0 in t[b:b + 2] or self.bug == "EraseEmpty":
            self.cover.add("erase-EMPTY")
            return self.put(t, (s, 0)), l + (self.bug != "NoRefund")
        self.cover.add("erase-DELETED")
        return self.put(t, (s, -1)), l

    def find_for_add(self, k, t):
        f = self.find(k, t)
        if self.bug == "TombFirst" and f >= 0:
            for x in self.walk(k, t):
                if -1 in t[2 * x:2 * x + 2]:
                    return f if f // 2 == x else -1
        return f

    def mutate(self, t, l, a):
        for k in self.KEYS:
            if k not in a:
                yield (*self.insert(k, t, l, True), a | {k})
            else:
                f = self.find(k, t)
                if f >= 0:
                    yield (*self.erase(f, t, l), a - {k})
        yield ((0,) * len(t), self.thr(t), frozenset()) if any(x > 0 for x in t) else (t, l, frozenset())
        if len(t) == 4:
            yield (*self.rehash(t, 8), a)

    def next(self, st):
        sn, t, l, a, p, it, ok = st
        if sn < STRMAX:
            yield (sn + 1, t, l, a, p, it, ok)
            return
        if p != self.NOP:
            kind, k, slot, stale, was = p
            if not stale:
                for t2, l2, a2 in self.mutate(t, l, a):
                    yield (sn, t2, l2, a2, (kind, k, slot, True, was), it, ok)
            f = self.find(k, t) if stale and self.bug != "NoModCheck" else slot
            if kind == "get":
                r = slot >= 0 or f >= 0
                yield (sn, t, l, a, self.NOP, it, ok and r in (was, k in a))
            elif kind == "remove":
                t2, l2 = self.erase(f, t, l) if 0 <= f < len(t) else (t, l)
                yield (sn, t2, l2, a - {k}, self.NOP, it, ok and (f >= 0) == (k in a))
            else:
                t2, l2 = (t, l) if f >= 0 else self.insert(k, t, l, not stale)
                yield (sn, t2, l2, a | {k}, self.NOP, it, ok and (f >= 0) == (k in a))
            return
        if it[0]:
            _, off, seen, stale, last = it
            if stale:
                yield (sn, t, l, a, p, self.NOI, ok)
                return
            s = next((s for s in range(off, len(t)) if t[s] > 0), -1)
            if s < 0:
                yield (sn, t, l, a, p, self.NOI, ok and seen == a)
            else:
                yield (sn, t, l, a, p, (True, s + 1, seen | {t[s]}, False, s), ok)
            if last >= 0 and last < len(t) and t[last] > 0:
                t2, l2 = self.erase(last, t, l)
                yield (sn, t2, l2, a - {t[last]}, p, (True, off, seen - {t[last]}, False, -1), ok)
            for t2, l2, a2 in self.mutate(t, l, a):
                yield (sn, t2, l2, a2, p, it if self.bug == "NoCME" else (True, 0, frozenset(), True, -1), ok)
            return
        for k in self.KEYS:
            for kind in ("get", "add", "remove"):
                s = self.find_for_add(k, t) if kind == "add" else self.find(k, t)
                yield (sn, t, l, a, (kind, k, s, False, k in a), it, ok)
        for t2, l2, a2 in self.mutate(t, l, a):
            yield (sn, t2, l2, a2, p, it, ok)
        yield (sn, t, l, a, p, (True, 0, frozenset(), False, -1), ok)

    def reads(self, n):
        if 0 < n < 32:
            r = smt.plan(n)
            if self.bug == "StrGap" and n == 17 or self.bug == "StrOob" and n == 7:
                r = [(0, 8), (n - 8, 8)]
            return r
        if n <= 64:
            return smt.plan(n)
        r, i = [], 0
        while i + 128 <= n:
            r += [(i + d, 32) for d in (0, 32, 64, 96)]
            i += 128
        while i < n:
            r.append((min(i, n - 32), 32))
            i += 32
        return r

    def bad(self, st):
        sn, t, l, a, p, it, ok = st
        out = set()
        cov = {b for o, w in self.reads(sn) for b in range(o, o + w)}
        full = set(range(sn))
        if cov - full:
            out.add("InvStrSound")
        if full - cov:
            out.add("InvStrComplete")
        live = [k for k in t if k > 0]
        if len(live) != len(a) or set(live) != a:
            out.add("InvAbs")
        if any((self.find(k, t) >= 0) != (k in a) for k in self.KEYS):
            out.add("InvLookup")
        ne = t.count(0)
        if l != self.thr(t) - (len(t) - ne) or l < 0 or len(live) > self.thr(t):
            out.add("InvGrowth")
        if ne < 1 or 4 * ne < len(t):
            out.add("InvEmptyExists")
        if it[0] and not it[3] and it[2] != {k for k in t[:it[1]] if k > 0}:
            out.add("InvIter")
        if not ok:
            out.add("InvResult")
        return out

    def run(self):
        init = (0, (0,) * 4, 3, frozenset(), self.NOP, self.NOI, True)
        seen, frontier = {init}, [init]
        while frontier:
            viol = set().union(*(self.bad(s) for s in frontier))
            if viol:
                return seen, viol
            nxt = []
            for s in frontier:
                for s2 in self.next(s):
                    if s2 not in seen:
                        seen.add(s2)
                        nxt.append(s2)
            frontier = nxt
        return seen, set()


def phase_bfs(tlc_distinct, tlc_neg):
    m = Model("none")
    states, viol = m.run()
    assert not viol, f"BFS violations {viol}"
    assert len(states) == tlc_distinct, f"BFS {len(states)} != TLC {tlc_distinct}"
    need = {"grow", "rehash-same-cap", "tombstone-reuse", "swapSlot", "erase-EMPTY", "erase-DELETED"}
    assert need <= m.cover, f"behaviours never exercised: {need - m.cover}"
    for b in BUGS:
        _, v = Model(b).run()
        assert tlc_neg[b] in v, f"control {b}: TLC reports {tlc_neg[b]}, BFS {v}"
    print(f"[4] Python BFS: {len(states)} distinct (exact parity with TLC); behaviours covered: {', '.join(sorted(m.cover))}; "
          f"negative controls {len(BUGS)}/{len(BUGS)} agree with TLC [PASS]")
    for b in BUGS:
        print(f"      control {b:13s} -> {tlc_neg[b]}")
    res = [s for s in states if s[0] == STRMAX and s[4] == Model.NOP
           and len(s[3]) < Model.thr(s[1]) and s[2] < Model.thr(s[1]) - len(s[3])]
    return len(states), len(res)


# ================================= 6. executable port with real 64-bit words
M64 = 2 ** 64 - 1


class PortMap:
    """Line-by-line port of add/remove/get/rehash with the 16-way SWAR control words."""

    def __init__(self, C, mix):
        self.C, self.mix = C, mix
        self.stats = {"tomb": 0, "same": 0, "grow": 0, "overflow": 0, "maxprobe": 0, "fp": 0}
        self.count = 0
        self.alloc(8)

    def alloc(self, cap):
        self.cap, self.thr = cap, cap - (cap >> 2)
        nw = 2 if cap == 8 else cap >> 3
        self.shift = 63 if cap == 8 else smt.shift_for_cap(cap) + 3
        self.mask = 0 if cap == 8 else nw - 2
        self.ctrl, self.hashes, self.ent = [self.C["SWAR_HIGH"]] * nw, [0] * cap, [None] * cap
        self.gl = self.thr

    def h2(self, w, sp):
        x = w ^ sp
        return (x - self.C["SWAR_ONES"]) & ~x & self.C["SWAR_HIGH"] & M64

    def e(self, w):
        return w & ~(w << 1) & self.C["SWAR_HIGH"]

    def lane(self, m):
        return ((((m & -m) >> 7) * self.C["SWAR_LANE_MUL"]) & M64) >> 56

    def write(self, s, tag):
        sh = (s & 7) * 8
        self.ctrl[s >> 3] = (self.ctrl[s >> 3] & ~(0xFF << sh)) | (tag << sh)

    def probe(self, h):
        g, st, n = (h >> self.shift) & self.mask, 0, 0
        while True:
            n += 1
            assert n <= max(1, self.cap >> 4), "probe revisited a group"
            self.stats["maxprobe"] = max(self.stats["maxprobe"], n)
            yield g, self.ctrl[g], self.ctrl[g + 1]
            st += 2
            g = (g + st) & self.mask
            self.stats["overflow"] += 1

    def lookup(self, k, h):
        sp = ((h >> 1) & 0x7F) * self.C["SWAR_ONES"]
        tomb = sw = -1
        for g, w0, w1 in self.probe(h):
            for base, w in ((g << 3, w0), ((g + 1) << 3, w1)):
                m = self.h2(w, sp)
                while m:
                    s = base | self.lane(m)
                    m &= m - 1
                    if self.hashes[s] == h:
                        if self.ent[s][0] == k:
                            return s, tomb, sw, -1
                        sw = s if sw < 0 else sw
                    elif (w >> (8 * (s & 7))) & 0xFF != sp & 0xFF:
                        self.stats["fp"] += 1
            e0, e1 = self.e(w0), self.e(w1)
            if e0 or e1:
                return -1, tomb, sw, ((g << 3) | self.lane(e0)) if e0 else (((g + 1) << 3) | self.lane(e1))
            if tomb < 0:
                d0, d1 = w0 & self.C["SWAR_HIGH"], w1 & self.C["SWAR_HIGH"]
                tomb = ((g << 3) | self.lane(d0)) if d0 else ((((g + 1) << 3) | self.lane(d1)) if d1 else -1)

    def insert_slot(self, s, h, ent):
        if (self.ctrl[s >> 3] >> (8 * (s & 7))) & 0xFF == self.C["CTRL_EMPTY"]:
            self.gl -= 1
        self.write(s, (h >> 1) & 0x7F)
        self.hashes[s], self.ent[s] = h, ent

    def fresh(self, h, ent):
        for g, w0, w1 in self.probe(h):
            for base, w in ((g << 3, w0), ((g + 1) << 3, w1)):
                d = w & self.C["SWAR_HIGH"]
                if d:
                    s = base | self.lane(d)
                    assert s < self.cap
                    return self.insert_slot(s, h, ent)

    def rehash(self, cap):
        old = [(h, e) for h, e in zip(self.hashes, self.ent) if h & 1]
        self.alloc(cap)
        for h, e in old:
            self.fresh(h, e)
        assert self.gl == self.thr - len(old)

    def add(self, k, v):
        h = self.mix(k)
        s, tomb, sw, emp = self.lookup(k, h)
        if s >= 0:
            old, self.ent[s] = self.ent[s][1], (k, v)
            return old
        self.count += 1
        if self.count - 1 >= self.thr:
            self.stats["grow"] += 1
            self.rehash(self.cap * 2)
            return self.fresh(h, (k, v))
        if tomb < 0 and self.gl <= 0:
            dbl = self.count - 1 > self.thr - (self.cap >> 3)
            self.stats["grow" if dbl else "same"] += 1
            self.rehash(self.cap * (2 if dbl else 1))
            return self.fresh(h, (k, v))
        self.stats["tomb"] += tomb >= 0
        t = tomb if tomb >= 0 else emp
        self.insert_slot(t, h, self.ent[sw] if sw >= 0 else (k, v))
        if sw >= 0:
            self.ent[sw] = (k, v)

    def remove(self, k):
        s = self.lookup(k, self.mix(k))[0]
        if s < 0:
            return None
        v = self.ent[s][1]
        self.hashes[s], self.ent[s] = 0, None
        g = 0 if self.cap == 8 else (s >> 3) & ~1
        if self.cap == 8 or self.e(self.ctrl[g]) | self.e(self.ctrl[g + 1]):
            self.write(s, self.C["CTRL_EMPTY"])
            self.gl += 1
        else:
            self.write(s, self.C["CTRL_DELETED"])
        self.count -= 1
        return v

    def check(self, ref):
        by = [(w >> (8 * i)) & 0xFF for w in self.ctrl for i in range(8)]
        assert all((b <= 0x7F) == bool(h & 1) and (not h & 1 or b == (h >> 1) & 0x7F) for b, h in zip(by, self.hashes))
        ne = by[:self.cap].count(0x80)
        assert self.gl == self.thr - (self.cap - ne) >= 0 and 4 * ne >= self.cap
        assert self.cap > 8 or self.ctrl[1] == self.C["SWAR_HIGH"]
        assert self.count == len(ref) and dict(e for e in self.ent if e) == ref


def phase_port(root):
    C = smt.load_constants(root)
    rnd, ops, tot = random.Random(20261231), 0, {}
    good = lambda k: ((((k ^ (k >> 32)) * 0x9E3779B97F4A7C15) & M64) | 1)
    mixers = {
        "mixHash": good,
        "same-home": lambda k: (good(k) & ((1 << 40) - 1)) | 1,
        "same-hash pairs": lambda k: good(k // 2),
        "adjacent-tags": lambda k: ((k % 3) << 62 | (k << 8) | ((k & 3) << 1) | 1) & M64,
    }
    for nm, mix in mixers.items():
        for keys in (7, 60, 200):
            m, ref = PortMap(C, mix), {}
            for step in range(4000):
                k = rnd.randrange(keys)
                if rnd.random() < (0.75 if (step // 500) % 2 == 0 else 0.35):
                    assert m.add(k, step) == ref.get(k)
                    ref[k] = step
                else:
                    assert m.remove(k) == ref.pop(k, None)
                q = rnd.randrange(keys)
                s = m.lookup(q, mix(q))[0]
                assert (s >= 0) == (q in ref) and (s < 0 or m.ent[s][1] == ref[q])
                ops += 1
                if step % 50 == 0:
                    m.check(ref)
            for a, b in m.stats.items():
                tot[a] = max(tot.get(a, 0), b) if a == "maxprobe" else tot.get(a, 0) + b
    # directed: tombstones exhaust growthLeft at cap 64 -> exactly one same-capacity rehash, no growth
    m, ref = PortMap(C, lambda k: (k[0] << 62) | (k[1] << 8) | ((k[1] & 0x7F) << 1) | 1), {}
    for k in [(0, i) for i in range(16)] + [(1, i) for i in range(16)] + [(2, i) for i in range(15)]:
        m.add(k, k[1])
        ref[k] = k[1]
    assert (m.cap, m.gl) == (64, 1)
    for k in [k for k in ref if k[0] < 2]:
        assert m.remove(k) == ref.pop(k)
    assert m.gl == 1 and m.count == 15          # 32 tombstones, no refund: groups 0 and 1 had overflowed
    for i in range(2):
        m.add((3, i), i)
        ref[(3, i)] = i
        m.check(ref)
    assert m.cap == 64 and m.stats["same"] == 1 and m.gl == 48 - 17
    tot["same"] += m.stats["same"]
    ops += 47 + 32 + 2
    assert all(tot[x] for x in ("tomb", "same", "grow", "overflow", "fp")), tot
    print(f"[6] executable port vs dict: {ops} mutations, each random one followed by a lookup, {len(mixers)} hash families, stats {tot} [PASS]")
    return ops


# ================================================================ 7. findings
def line_of(root, f, needle, nth=0):
    hits = [i for i, l in enumerate((root / f).read_text(encoding="utf-8").split("\n"), 1) if needle in l]
    return hits[nth]


def phase_findings(root, nolocal, unchecked, reserve_states):
    print(f"[7] findings: {len(unchecked)} [FIND-UNSOUND], 0 [FIND-FP] in the verified scope")
    for ln, fn in unchecked:
        print(f"      [FIND-UNSOUND] {MAP}:{ln} {fn}() uses a captured slot after K.== without re-checking modCount")
    a = line_of(root, MAP, "public func reserve(additional: Int64): Unit")
    print(f"      [INFO] {MAP}:{a} reserve() compares against threshold, not growthLeft; {reserve_states} reachable model "
          "states have reserved-looking room partly held by tombstones, so a later add may do one same-cap rehash (performance only)")
    b = line_of(root, MAP, "public func forEach(action: (K, V) -> Unit): Unit")
    print(f"      [INFO] {MAP}:{b} forEach/all/any/fold do not check modCount (iterator and removeIf do); reads stay in bounds "
          "through captured arrays; same behaviour before 5ef09e7d")
    if nolocal:
        wr = [ln for ln, fn in nolocal if fn not in ("get", "contains")]
        print(f"      [INFO] {MAP}:{','.join(map(str, wr))} mutating @local overloads do not re-check modCount after K.==; "
              "whether a key's == can reach a @local map was NOT verified")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stdlib", default=os.environ.get("STDLIB_ROOT", DEFAULT_STDLIB))
    root = Path(ap.parse_args().stdlib).resolve()
    t0 = time.time()
    scratch = SUITE / ".run"
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir()
    try:
        print(f"stdlib root: {root}")
        nsym = phase_anchors(root)
        nolocal, unchecked = phase_source(root)
        gen, dist, neg = phase_tlc(scratch)
        bfs, reserve_states = phase_bfs(dist, neg)
        print(f"[5] Z3 {smt.z3.get_version_string()} (timeout {smt.TIMEOUT_MS} ms per query)")
        st = smt.run(root)
        ops = phase_port(root)
        phase_findings(root, nolocal, unchecked, reserve_states)
    except (AssertionError, OSError, subprocess.TimeoutExpired) as ex:
        print(f"[FAIL] {type(ex).__name__}: {ex}")
        return 1
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    dt = time.time() - t0
    print(f"SUMMARY: anchors={nsym} TLC={gen} generated/{dist} distinct BFS={bfs} distinct model-controls={len(BUGS)}x2 "
          f"Z3 soundness={st['soundness']} completeness={st['completeness']} controls={st['control']} exhaustive-evals={st['exhaustive']} port-ops={ops} "
          f"findings={len(unchecked)} runtime={dt:.2f}s")
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
