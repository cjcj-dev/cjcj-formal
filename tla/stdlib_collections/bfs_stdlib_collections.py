#!/usr/bin/env python3
"""Exhaustive, zero-dependency Python 3 BFS mirroring TreeMapBalance.tla and
HashMapArrayDeque.tla, with negative controls, coverage witnesses, TLA+/cfg
identifier lint, and stdlib source-anchor verification.

usage: bfs_stdlib_collections.py [--stdlib DIR]
"""

import argparse
import json
import re
import sys
import time
from collections import Counter, deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_STDLIB = Path("/root/cj_build/wt_009_stdlib")


def require(cond, msg):
    if not cond:
        raise ValueError(msg)


# ===========================================================================
# Model 1: TreeMapBalance.tla
# ===========================================================================

class TreeMapBalance:
    NAME = "TreeMapBalance"
    KEY_LIMIT = 10
    VARIABLES = ("root", "size", "expected")
    INVARIANTS = (
        "BstOrderPreserved",
        "RedBlackBalance",
        "SizeMatchesNodeCount",
        "KeySetExact",
    )
    REQUIRED_DEFS = (
        "Keys", "Node", "Empty", "N", "Leaf", "Prefix", "After", "Drop",
        "InsertAt", "Rank", "Hit", "Result", "SplitNode", "InsertEntry",
        "Add", "BorrowFromLeftSibling", "BorrowFromRightSibling",
        "MergeUnderflowNode", "RebalanceAfterDeleteStep", "Predecessor",
        "DeleteEntry", "Remove", "Init", "Apply", "Next", "Shape", "Nil",
        "Bin", "Expand", "Inorder", "BlackHeight", *INVARIANTS,
    )
    EMPTY = ((), ())

    @staticmethod
    def rank(a, k):
        c = 0
        for x in a:
            if x < k:
                c += 1
            else:
                break
        return c

    @staticmethod
    def split_node(p, i):
        pa, pc = p
        ta, tc = pc[i]
        if not tc:
            left = ((ta[0],), ())
            right = ((ta[2],), ())
        else:
            left = ((ta[0],), tc[:2])
            right = ((ta[2],), tc[2:])
        return (pa[:i] + (ta[1],) + pa[i:], pc[:i] + (left, right) + pc[i + 1:])

    @classmethod
    def insert_entry(cls, t, k, fault="", events=None):
        a, c = t
        i = cls.rank(a, k)
        if i < len(a) and a[i] == k:
            if events is not None:
                events.add("duplicate_add_noop")
            return t, (1 if fault == "double_count_dup" else 0)
        if not c:
            return (a[:i] + (k,) + a[i:], ()), 1
        if len(c[i][0]) == 3:
            if events is not None:
                events.add("internal_split")
            p = cls.split_node(t, i)
        else:
            p = t
        pa, pc = p
        j = cls.rank(pa, k)
        if j < len(pa) and pa[j] == k:
            if events is not None:
                events.add("duplicate_add_noop")
            return p, (1 if fault == "double_count_dup" else 0)
        nt, delta = cls.insert_entry(pc[j], k, fault, events)
        return (pa, pc[:j] + (nt,) + pc[j + 1:]), delta

    @classmethod
    def add(cls, t, k, fault="", events=None):
        if len(t[0]) == 3:
            if events is not None:
                events.add("root_split")
            t = cls.split_node(((), (t,)), 0)
        return cls.insert_entry(t, k, fault, events)

    @staticmethod
    def borrow_left(p, i, fault="", events=None):
        if events is not None:
            events.add("borrow_from_left")
        pa, pc = p
        la, lc = pc[i - 1]
        ta, tc = pc[i]
        sep = la[0] if fault == "borrow_wrong_sep" else la[-1]
        if not lc:
            x = (la[:-1], ())
            y = ((pa[i - 1],) + ta, tc)
        else:
            x = (la[:-1], lc[:-1])
            y = ((pa[i - 1],) + ta, (lc[-1],) + tc)
        return (pa[:i - 1] + (sep,) + pa[i:], pc[:i - 1] + (x, y) + pc[i + 1:])

    @staticmethod
    def borrow_right(p, i, fault="", events=None):
        if events is not None:
            events.add("borrow_from_right")
        pa, pc = p
        ta, tc = pc[i]
        ra, rc = pc[i + 1]
        if not rc:
            x = (ta + (pa[i],), ())
            y = (ra[1:], ())
        else:
            x = (ta + (pa[i],), tc + (rc[0],))
            y = (ra[1:], rc[1:])
        return (pa[:i] + (ra[0],) + pa[i + 1:], pc[:i] + (x, y) + pc[i + 2:])

    @staticmethod
    def merge_underflow(p, j, fault="", events=None):
        if events is not None:
            events.add("merge_underflow")
        pa, pc = p
        la, lc = pc[j]
        ra, rc = pc[j + 1]
        merged_keys = (la + ra) if fault == "merge_drops_sep" else (la + (pa[j],) + ra)
        x = (merged_keys, lc + rc)
        return (pa[:j] + pa[j + 1:], pc[:j] + (x,) + pc[j + 2:])

    @classmethod
    def rebalance_step(cls, p, i, fault="", events=None):
        pa, pc = p
        if len(pc[i][0]) >= 1:
            return p
        if fault == "skip_rebalance":
            return p
        if i > 0 and len(pc[i - 1][0]) > 1:
            return cls.borrow_left(p, i, fault, events)
        if i < len(pa) and len(pc[i + 1][0]) > 1:
            return cls.borrow_right(p, i, fault, events)
        return cls.merge_underflow(p, i - 1 if i > 0 else i, fault, events)

    @staticmethod
    def predecessor(t):
        while t[1]:
            t = t[1][-1]
        return t[0][-1]

    @classmethod
    def delete_entry(cls, t, k, fault="", events=None):
        a, c = t
        i = cls.rank(a, k)
        found = i < len(a) and a[i] == k
        if not c:
            if found:
                return (a[:i] + a[i + 1:], ()), -1
            return t, 0
        if found:
            if events is not None:
                events.add("delete_internal_predecessor")
            v = cls.predecessor(c[i])
        else:
            v = k
        nt, delta = cls.delete_entry(c[i], v, fault, events)
        if found and fault != "delete_drops_pred":
            na = a[:i] + (v,) + a[i + 1:]
        else:
            na = a
        p = (na, c[:i] + (nt,) + c[i + 1:])
        return cls.rebalance_step(p, i, fault, events), delta

    @classmethod
    def remove(cls, t, k, fault="", events=None):
        nt, delta = cls.delete_entry(t, k, fault, events)
        if len(nt[0]) == 0 and nt[1]:
            if fault != "no_root_shrink":
                if events is not None:
                    events.add("root_shrink")
                return nt[1][0], delta
        return nt, delta

    @classmethod
    def shape(cls, t, top):
        a, c = t
        n = len(a)
        leaf = len(c) == 0
        lo = 0 if (top and leaf) else 1
        if not (lo <= n <= 3):
            return False
        if not leaf and len(c) != n + 1:
            return False
        return all(cls.shape(ch, False) for ch in c)

    @classmethod
    def expand(cls, t):
        a, c = t
        n = len(a)
        if n == 0:
            return None

        def ch(idx):
            return None if (not c or idx >= len(c)) else cls.expand(c[idx])

        if n == 1:
            return ("B", a[0], ch(0), ch(1))
        if n == 2:
            return ("B", a[1], ("R", a[0], ch(0), ch(1)), ch(2))
        return ("B", a[1], ("R", a[0], ch(0), ch(1)), ("R", a[2], ch(2), ch(3)))

    @classmethod
    def inorder(cls, b):
        if b is None:
            return ()
        return cls.inorder(b[2]) + (b[1],) + cls.inorder(b[3])

    @classmethod
    def black_height(cls, b):
        if b is None:
            return 0
        col, _, left, right = b
        lh = cls.black_height(left)
        rh = cls.black_height(right)
        if lh < 0 or lh != rh:
            return -1
        if col == "R" and ((left is not None and left[0] == "R")
                           or (right is not None and right[0] == "R")):
            return -1
        return lh + (1 if col == "B" else 0)

    @classmethod
    def depth(cls, t):
        if not t[1]:
            return 1 if t[0] else 0
        return 1 + max(cls.depth(ch) for ch in t[1])

    @classmethod
    def has_four_node(cls, t):
        if len(t[0]) == 3:
            return True
        return any(cls.has_four_node(ch) for ch in t[1])

    @classmethod
    def check_invariants(cls, state):
        root, size, expected = state
        # Guard Expand when shape is broken (e.g. negative controls with N=0 internal root)
        shape_ok = cls.shape(root, True)
        b = cls.expand(root) if shape_ok else None
        if shape_ok:
            s = cls.inorder(b)
            rb_ok = (b is None or b[0] != "R") and cls.black_height(b) >= 0
        else:
            # Extract all keys recursively for BST/size/keyset diagnostics even when shape fails
            def raw_keys(node):
                a, c = node
                if not c:
                    return a
                out = ()
                for idx, key in enumerate(a):
                    if idx < len(c):
                        out += raw_keys(c[idx])
                    out += (key,)
                for idx in range(len(a), len(c)):
                    out += raw_keys(c[idx])
                return out
            s = raw_keys(root)
            rb_ok = False

        failed = []
        if not all(s[i - 1] < s[i] for i in range(1, len(s))):
            failed.append("BstOrderPreserved")
        if not rb_ok:
            failed.append("RedBlackBalance")
        if size != len(s):
            failed.append("SizeMatchesNodeCount")
        expected_set = {k for k in range(1, cls.KEY_LIMIT + 1) if expected & (1 << k)}
        if set(s) != expected_set:
            failed.append("KeySetExact")
        return failed

    @classmethod
    def bfs(cls, fault="", key_limit=None):
        limit = cls.KEY_LIMIT if key_limit is None else key_limit
        keys = range(1, limit + 1)
        s0 = (cls.EMPTY, 0, 0)
        seen = {s0}
        parent = {s0: None}
        q = deque([s0])
        generated = 1
        events = set()
        witnesses = set()

        def trace(st):
            path = []
            cur = st
            while parent[cur] is not None:
                prev, act = parent[cur]
                path.append(act)
                cur = prev
            path.reverse()
            return path

        while q:
            st = q.popleft()
            failures = cls.check_invariants(st)
            if failures:
                return failures, trace(st), len(seen), generated, witnesses

            root, size, expected = st
            if not fault:
                if size == 0:
                    witnesses.add("empty_root")
                if size == limit:
                    witnesses.add("full_keys")
                if cls.depth(root) >= 3:
                    witnesses.add("height_3_tree")
                if cls.has_four_node(root):
                    witnesses.add("four_node_expanded")

            for k in keys:
                bit = 1 << k
                nt, d = cls.add(root, k, fault, events)
                ns = (nt, size + d, expected | bit)
                generated += 1
                if ns not in seen:
                    seen.add(ns)
                    parent[ns] = (st, f"Add({k})")
                    q.append(ns)

                nt, d = cls.remove(root, k, fault, events)
                ns = (nt, size + d, expected & ~bit)
                generated += 1
                if ns not in seen:
                    seen.add(ns)
                    parent[ns] = (st, f"Remove({k})")
                    q.append(ns)

        witnesses |= events
        return [], [], len(seen), generated, witnesses

    CONTROLS = (
        ("no_root_shrink", "RedBlackBalance", 5),
        ("skip_rebalance", "RedBlackBalance", 5),
        ("borrow_wrong_sep", "BstOrderPreserved", 5),
        ("double_count_dup", "SizeMatchesNodeCount", 3),
        ("delete_drops_pred", "KeySetExact", 5),
        ("merge_drops_sep", "KeySetExact", 5),
    )

    EXPECTED_WITNESSES = frozenset({
        "empty_root",
        "full_keys",
        "height_3_tree",
        "four_node_expanded",
        "root_split",
        "internal_split",
        "duplicate_add_noop",
        "delete_internal_predecessor",
        "borrow_from_left",
        "borrow_from_right",
        "merge_underflow",
        "root_shrink",
    })


# ===========================================================================
# Model 2: HashMapArrayDeque.tla
# ===========================================================================

class HashMapArrayDeque:
    NAME = "HashMapArrayDeque"
    MAP_CAP = 4
    RING_CAP = 4
    KEYS = (1, 2, 3, 4)
    VALUES = (1, 2)
    HASH = (None, 7, 7, 0, 6)
    VARIABLES = ("mode", "table", "ref", "version", "dirty", "cursor", "ring", "fifo")
    INVARIANTS = (
        "BijectionPreservedAcrossRehash",
        "IteratorDetectsConcurrentMod",
        "RingIndicesInBounds",
        "FifoDequeOrder",
    )
    REQUIRED_DEFS = (
        "Keys", "Values", "Zero", "Blank", "Cap", "Load", "Hash", "Home",
        "Succ", "Dist", "Probe", "Find", "Insert", "CopyLive", "Rehash",
        "Add", "Shift", "Erase", "Change", "Put", "Remove", "ReserveMap",
        "Scan", "NextResult", "Iterator", "Advance", "MapStep", "Ring",
        "Width", "Size", "Grow", "Push", "Pop", "ReserveRing", "RingStep",
        "Init", "Next", *INVARIANTS,
    )

    @staticmethod
    def load(n):
        return n - (n // 4)

    @classmethod
    def home(cls, k, n):
        return 1 + (cls.HASH[k] * n) // 8

    @staticmethod
    def succ(i, n):
        return (i % n) + 1

    @staticmethod
    def dist(i, j, n):
        return (i + n - j) % n

    @staticmethod
    def blank(n):
        return ((0,) * n, (), (), 0)

    @classmethod
    def find(cls, b, pool, k):
        n = len(b)
        i = cls.home(k, n)
        for _ in range(n + 1):
            pos = b[i - 1]
            if pos == 0:
                return i
            if pool[pos - 1][0] == k:
                return i
            i = cls.succ(i, n)
        return i

    @staticmethod
    def insert_t(t, i, entry, events=None):
        b, pool, free, count = t
        if not free:
            pos = count + 1
            nb = list(b)
            nb[i - 1] = pos
            return (tuple(nb), pool + (entry,), (), count + 1)
        if events is not None:
            events.add("map_free_list_reuse")
        pos = free[0]
        nb = list(b)
        nb[i - 1] = pos
        np = list(pool)
        np[pos - 1] = entry
        return (tuple(nb), tuple(np), free[1:], count + 1)

    @classmethod
    def rehash(cls, t):
        b, pool, _, count = t
        dest = cls.blank(2 * len(b))
        i = 0
        while dest[3] < count:
            e = pool[i]
            if e[0] != 0:
                dest = cls.insert_t(dest, cls.find(dest[0], dest[1], e[0]), e)
            i += 1
        return dest

    @classmethod
    def add_t(cls, t, k, v, fault="", events=None):
        b, pool, free, count = t
        n = len(b)
        i = cls.find(b, pool, k)
        h = cls.home(k, n)
        pos = b[h - 1]
        e = (k, v)
        if b[i - 1] != 0:
            np = list(pool)
            np[b[i - 1] - 1] = e
            return (b, tuple(np), free, count)
        if count >= cls.load(n) and fault != "map_skip_load_rehash":
            if events is not None:
                events.add("map_rehash_on_load")
            u = cls.rehash(t)
            return cls.insert_t(u, cls.find(u[0], u[1], k), e)
        if pos != 0 and i == cls.succ(h, n) and cls.HASH[pool[pos - 1][0]] == cls.HASH[k]:
            if events is not None:
                events.add("map_home_swap")
            u = cls.insert_t(t, i, pool[pos - 1], events)
            np = list(u[1])
            np[pos - 1] = e
            return (u[0], tuple(np), u[2], u[3])
        return cls.insert_t(t, i, e, events)

    @classmethod
    def shift_t(cls, t, hole, i, events=None):
        b, pool, free, count = t
        n = len(b)
        nb = list(b)
        skipped_home = False
        while True:
            pos = nb[i - 1]
            if pos == 0:
                nb[hole - 1] = 0
                return (tuple(nb), pool, free, count)
            if cls.dist(i, cls.home(pool[pos - 1][0], n), n) >= cls.dist(i, hole, n):
                if skipped_home and events is not None:
                    events.add("map_shift_skip_home")
                nb[hole - 1] = pos
                hole = i
                i = cls.succ(i, n)
            else:
                skipped_home = True
                i = cls.succ(i, n)

    @classmethod
    def erase_t(cls, t, i, fault="", events=None):
        b, pool, free, count = t
        pos = b[i - 1]
        if fault == "map_naive_erase_hole":
            nb = list(b)
            nb[i - 1] = 0
            u = (tuple(nb), pool, free, count)
        else:
            u = cls.shift_t(t, i, cls.succ(i, len(b)), events)
        np = list(u[1])
        np[pos - 1] = (0, 0)
        return (u[0], tuple(np), (pos,) + u[2], u[3] - 1)

    @staticmethod
    def scan(pool, cursor):
        for i in range(cursor, len(pool) + 1):
            if pool[i - 1][0] != 0:
                return i
        return 0

    @classmethod
    def next_result(cls, table, version, cursor):
        if version != 0:
            return -1
        return cls.scan(table[1], cursor)

    @classmethod
    def check_map_invariants(cls, state):
        table, ref, version, dirty, cursor = state
        b, pool, free, count = table
        n = len(b)
        used = {i + 1 for i, p in enumerate(b) if p != 0}
        live = {i + 1 for i, e in enumerate(pool) if e[0] != 0}
        holes = set(free)
        wanted = {k for k in cls.KEYS if ref[k - 1] != 0}

        failed = []
        bij_ok = (
            count <= cls.load(n)
            and count == len(used)
            and count == len(live)
            and count == len(wanted)
            and {b[i - 1] for i in used} == live
            and holes == (set(range(1, len(pool) + 1)) - live)
            and len(holes) == len(free)
        )
        if bij_ok:
            for k in wanted:
                pos = b[cls.find(b, pool, k) - 1]
                if pos == 0 or pool[pos - 1] != (k, ref[k - 1]):
                    bij_ok = False
                    break
        if not bij_ok:
            failed.append("BijectionPreservedAcrossRehash")

        nr = cls.next_result(table, version, cursor)
        iter_ok = ((nr == -1) == dirty) and (1 <= cursor <= len(pool) + 1)
        if not iter_ok:
            failed.append("IteratorDetectsConcurrentMod")
        return failed

    @classmethod
    def grow_ring(cls, ring, full, fault=""):
        data, h, t = ring
        n = len(data)
        if full and fault == "ring_grow_full_as_empty":
            m = cls.dist(t, h, n)
        else:
            m = n if full else cls.dist(t, h, n)
        if h < t:
            a = data[h:t]
        elif m == 0:
            a = ()
        elif fault == "ring_grow_swapped_spans":
            a = data[0:t] + data[h:n]
        else:
            a = data[h:n] + data[0:t]
        return (a + (0,) * (n + n // 2 - m), 0, m)

    @classmethod
    def check_ring_invariants(cls, state):
        ring, fifo = state
        data, h, t = ring
        n = len(data)
        failed = []
        bounds_ok = (
            n in (cls.RING_CAP, cls.RING_CAP + cls.RING_CAP // 2)
            and 0 <= h < n
            and 0 <= t < n
        )
        if not bounds_ok:
            failed.append("RingIndicesInBounds")
            return failed
        size = cls.dist(t, h, n)
        order_ok = (size == len(fifo)) and all(
            data[(h + i) % n] == fifo[i] for i in range(len(fifo))
        )
        if not order_ok:
            failed.append("FifoDequeOrder")
        return failed

    @classmethod
    def bfs_map(cls, fault=""):
        s0 = (cls.blank(cls.MAP_CAP), (0, 0, 0, 0), 0, False, 1)
        seen = {s0}
        parent = {s0: None}
        q = deque([s0])
        generated = 1
        events = set()
        witnesses = set()

        def trace(st):
            path = []
            cur = st
            while parent[cur] is not None:
                prev, act = parent[cur]
                path.append(act)
                cur = prev
            path.reverse()
            return path

        while q:
            st = q.popleft()
            failures = cls.check_map_invariants(st)
            if failures:
                return failures, trace(st), len(seen), generated, witnesses

            table, ref, ver, dirty, cur = st
            n = len(table[0])
            if not fault:
                nr_now = cls.next_result(table, ver, cur)
                if nr_now == -1:
                    witnesses.add("map_iter_cme")
                if nr_now == 0 and not dirty and cur > 1:
                    witnesses.add("map_iter_scan_and_exhaust")

            for k in cls.KEYS:
                idx = cls.find(table[0], table[1], k)
                hit = table[0][idx - 1] != 0
                for v in cls.VALUES:
                    if hit and ver == 0 and not dirty and not fault:
                        witnesses.add("map_overwrite_keeps_iter_valid")
                    inc = 0 if hit else (2 if table[3] >= cls.load(n) else 1)
                    nt = cls.add_t(table, k, v, fault, events)
                    nr = ref[:k - 1] + (v,) + ref[k:]
                    nv = min(2, ver + inc)
                    nd = dirty or (ref[k - 1] == 0)
                    nc = cur if inc == 0 else 1
                    ns = (nt, nr, nv, nd, nc)
                    generated += 1
                    if ns not in seen:
                        seen.add(ns)
                        parent[ns] = (st, f"Put({k},{v})")
                        q.append(ns)

                nt = cls.erase_t(table, idx, fault, events) if hit else table
                nr = ref[:k - 1] + (0,) + ref[k:]
                inc = 0 if (not hit or fault == "map_no_ver_on_remove") else 1
                nv = min(2, ver + inc)
                nd = dirty or (ref[k - 1] != 0)
                nc = cur if inc == 0 else 1
                ns = (nt, nr, nv, nd, nc)
                generated += 1
                if ns not in seen:
                    seen.add(ns)
                    parent[ns] = (st, f"Remove({k})")
                    q.append(ns)

            if n == cls.MAP_CAP:
                if not fault:
                    witnesses.add("map_reserve_rehash")
                inc = 0 if fault == "map_no_ver_on_reserve" else 1
                nv = min(2, ver + inc)
                nc = cur if inc == 0 else 1
                ns = (cls.rehash(table), ref, nv, True, nc)
                generated += 1
                if ns not in seen:
                    seen.add(ns)
                    parent[ns] = (st, "ReserveMap")
                    q.append(ns)

            ns = (table, ref, 0, False, 1)
            generated += 1
            if ns not in seen:
                seen.add(ns)
                parent[ns] = (st, "Iterator")
                q.append(ns)

            nr_res = cls.next_result(table, ver, cur)
            ns = (table, ref, ver, dirty, nr_res + 1 if nr_res > 0 else cur)
            generated += 1
            if ns not in seen:
                seen.add(ns)
                parent[ns] = (st, "Advance")
                q.append(ns)

        witnesses |= events
        return [], [], len(seen), generated, witnesses

    @classmethod
    def bfs_ring(cls, fault=""):
        r0 = (((0,) * cls.RING_CAP, 0, 0), ())
        seen = {r0}
        parent = {r0: None}
        q = deque([r0])
        generated = 1
        witnesses = set()

        def trace(st):
            path = []
            cur = st
            while parent[cur] is not None:
                prev, act = parent[cur]
                path.append(act)
                cur = prev
            path.reverse()
            return path

        while q:
            st = q.popleft()
            failures = cls.check_ring_invariants(st)
            if failures:
                return failures, trace(st), len(seen), generated, witnesses

            ring, fifo = st
            data, h, t = ring
            n = len(data)
            if not fault and h > t and fifo:
                witnesses.add("ring_wraparound")

            for front in (True, False):
                for x in cls.VALUES:
                    if front:
                        nh = (h + n - 1) % n
                        nt = t
                        i = nh
                    else:
                        nh = h
                        nt = (t + 1) if fault == "ring_push_no_wrap_mod" else ((t + 1) % n)
                        i = t
                    if nh != nt or n == cls.RING_CAP:
                        nd = data[:i] + (x,) + data[i + 1:]
                        r = (nd, nh, nt)
                        if nh == nt:
                            if not fault and nh > 0:
                                witnesses.add("ring_full_grow_wrapped")
                            nr = cls.grow_ring(r, True, fault)
                        else:
                            nr = r
                        nf = ((x,) + fifo) if front else (fifo + (x,))
                        ns = (nr, nf)
                        generated += 1
                        if ns not in seen:
                            seen.add(ns)
                            parent[ns] = (st, f"Push({x},{'front' if front else 'back'})")
                            q.append(ns)
                if h != t:
                    if not fault:
                        witnesses.add("ring_pop_front" if front else "ring_pop_back")
                    i = h if front else (t + n - 1) % n
                    nh = (h + 1) % n if front else h
                    nt = t if front else i
                    nd = data[:i] + (0,) + data[i + 1:]
                    nf = () if not fifo else (fifo[1:] if front else fifo[:-1])
                    ns = ((nd, nh, nt), nf)
                    generated += 1
                    if ns not in seen:
                        seen.add(ns)
                        parent[ns] = (st, f"Pop({'front' if front else 'back'})")
                        q.append(ns)

            if n == cls.RING_CAP:
                if not fault and h > t and fifo:
                    witnesses.add("ring_reserve_wrapped")
                ns = (cls.grow_ring(ring, False, fault), fifo)
                generated += 1
                if ns not in seen:
                    seen.add(ns)
                    parent[ns] = (st, "ReserveRing")
                    q.append(ns)

        return [], [], len(seen), generated, witnesses

    MAP_CONTROLS = (
        ("map_naive_erase_hole", "BijectionPreservedAcrossRehash"),
        ("map_no_ver_on_remove", "IteratorDetectsConcurrentMod"),
        ("map_no_ver_on_reserve", "IteratorDetectsConcurrentMod"),
        ("map_skip_load_rehash", "BijectionPreservedAcrossRehash"),
    )
    RING_CONTROLS = (
        ("ring_grow_swapped_spans", "FifoDequeOrder"),
        ("ring_grow_full_as_empty", "FifoDequeOrder"),
        ("ring_push_no_wrap_mod", "RingIndicesInBounds"),
    )
    EXPECTED_WITNESSES = frozenset({
        "map_home_swap",
        "map_rehash_on_load",
        "map_reserve_rehash",
        "map_shift_skip_home",
        "map_free_list_reuse",
        "map_iter_cme",
        "map_iter_scan_and_exhaust",
        "map_overwrite_keeps_iter_valid",
        "ring_wraparound",
        "ring_full_grow_wrapped",
        "ring_reserve_wrapped",
        "ring_pop_front",
        "ring_pop_back",
    })


# ===========================================================================
# TLA+/cfg identifier lint & stdlib source-anchor check
# ===========================================================================

def lint_tla_cfg(model_name, expected_cfg, expected_vars, required_defs):
    tla_text = (HERE / f"{model_name}.tla").read_text(encoding="utf-8")
    tla_clean = re.sub(r"\\\*.*", "", tla_text)
    cfg_lines = [
        " ".join(line.split())
        for line in (HERE / f"{model_name}.cfg").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    require(
        Counter(cfg_lines) == Counter(expected_cfg),
        f"{model_name}.cfg differs from Python constants/invariants: {cfg_lines}",
    )
    require(
        re.search(rf"^[-]+ MODULE {model_name} [-]+$", tla_clean, re.M),
        f"{model_name}.tla missing module header",
    )
    var_match = re.search(r"^VARIABLES\s+([^\n]+)", tla_clean, re.M)
    require(
        var_match and tuple(re.findall(r"\w+", var_match.group(1))) == expected_vars,
        f"{model_name}.tla VARIABLES differ from Python model",
    )
    defs = set(re.findall(r"^(\w+)(?:\([^)]*\))?\s*==", tla_clean, re.M))
    missing = set(required_defs) - defs
    require(not missing, f"{model_name}.tla missing definitions {sorted(missing)}")


def validate_anchors(stdlib_dir):
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    require(data.get("suite") == "tla/stdlib_collections" and data.get("anchors"),
            "invalid anchors.json suite")
    sym_count = 0
    files = set()
    for item in data["anchors"]:
        rel = item["file"]
        require(item.get("repo") == "cangjie-runtime", f"unexpected repo in {rel}")
        require(rel.startswith("stdlib/libs/std/") and ".." not in Path(rel).parts
                and rel.endswith(".cj") and rel not in files and item.get("symbols"),
                f"invalid anchor entry {rel}")
        files.add(rel)
        target = stdlib_dir / rel
        require(target.is_file(), f"missing stdlib source file {target}")
        text = target.read_text(encoding="utf-8", errors="replace")
        missing = [
            s for s in item["symbols"]
            if re.search(r"\b" + re.escape(s) + r"\b", text) is None
        ]
        require(not missing, f"{rel} missing symbols {missing}")
        sym_count += len(item["symbols"])
    return len(files), sym_count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stdlib",
        type=Path,
        default=DEFAULT_STDLIB,
        help=f"root of cangjie-runtime/stdlib checkout (default: {DEFAULT_STDLIB})",
    )
    args = parser.parse_args()
    t0 = time.monotonic()

    # 1. TLA+/cfg identifier lint
    lint_tla_cfg(
        TreeMapBalance.NAME,
        [
            f"CONSTANT KeyLimit = {TreeMapBalance.KEY_LIMIT}",
            "INIT Init",
            "NEXT Next",
            *(f"INVARIANT {inv}" for inv in TreeMapBalance.INVARIANTS),
        ],
        TreeMapBalance.VARIABLES,
        TreeMapBalance.REQUIRED_DEFS,
    )
    lint_tla_cfg(
        HashMapArrayDeque.NAME,
        [
            f"CONSTANT MapCap = {HashMapArrayDeque.MAP_CAP}",
            f"CONSTANT RingCap = {HashMapArrayDeque.RING_CAP}",
            "INIT Init",
            "NEXT Next",
            *(f"INVARIANT {inv}" for inv in HashMapArrayDeque.INVARIANTS),
        ],
        HashMapArrayDeque.VARIABLES,
        HashMapArrayDeque.REQUIRED_DEFS,
    )
    n_files, n_syms = validate_anchors(args.stdlib)
    print(f"[PASS] TLA+/cfg identifier lint and {n_syms} source symbols across {n_files} files")

    # 2. TreeMapBalance exhaustive BFS + witnesses + negative controls
    failures, path, distinct, generated, witnesses = TreeMapBalance.bfs()
    require(not failures, f"TreeMapBalance failed {failures} via {' -> '.join(path)}")
    missing_w = TreeMapBalance.EXPECTED_WITNESSES - witnesses
    require(not missing_w, f"TreeMapBalance missing witnesses {sorted(missing_w)}")
    print(
        f"[PASS] TreeMapBalance (KeyLimit={TreeMapBalance.KEY_LIMIT}): "
        f"all {len(TreeMapBalance.INVARIANTS)} invariants hold over "
        f"{distinct} distinct states ({generated} generated), {len(witnesses)} witnesses"
    )
    for fault, expected_inv, lim in TreeMapBalance.CONTROLS:
        f_inv, f_path, _, _, _ = TreeMapBalance.bfs(fault=fault, key_limit=lim)
        require(
            expected_inv in f_inv,
            f"TreeMapBalance control {fault} expected {expected_inv}, got {f_inv}",
        )
        print(f"[NEG]  TreeMapBalance/{fault} -> {expected_inv} in {len(f_path)} steps: {' -> '.join(f_path)}")

    # 3. HashMapArrayDeque exhaustive BFS (map + ring projections) + witnesses + negative controls
    m_fail, m_path, m_dist, m_gen, m_wit = HashMapArrayDeque.bfs_map()
    require(not m_fail, f"HashMapArrayDeque(map) failed {m_fail} via {' -> '.join(m_path)}")
    r_fail, r_path, r_dist, r_gen, r_wit = HashMapArrayDeque.bfs_ring()
    require(not r_fail, f"HashMapArrayDeque(ring) failed {r_fail} via {' -> '.join(r_path)}")
    all_wit = m_wit | r_wit
    missing_hw = HashMapArrayDeque.EXPECTED_WITNESSES - all_wit
    require(not missing_hw, f"HashMapArrayDeque missing witnesses {sorted(missing_hw)}")
    print(
        f"[PASS] HashMapArrayDeque (MapCap={HashMapArrayDeque.MAP_CAP}, "
        f"RingCap={HashMapArrayDeque.RING_CAP}): "
        f"all {len(HashMapArrayDeque.INVARIANTS)} invariants hold over "
        f"{m_dist + r_dist} distinct states ({m_dist} map + {r_dist} ring, "
        f"{m_gen + r_gen} generated), {len(all_wit)} witnesses"
    )
    for fault, expected_inv in HashMapArrayDeque.MAP_CONTROLS:
        f_inv, f_path, _, _, _ = HashMapArrayDeque.bfs_map(fault=fault)
        require(
            expected_inv in f_inv,
            f"HashMapArrayDeque control {fault} expected {expected_inv}, got {f_inv}",
        )
        print(f"[NEG]  HashMapArrayDeque/{fault} -> {expected_inv} in {len(f_path)} steps: {' -> '.join(f_path)}")
    for fault, expected_inv in HashMapArrayDeque.RING_CONTROLS:
        f_inv, f_path, _, _, _ = HashMapArrayDeque.bfs_ring(fault=fault)
        require(
            expected_inv in f_inv,
            f"HashMapArrayDeque control {fault} expected {expected_inv}, got {f_inv}",
        )
        print(f"[NEG]  HashMapArrayDeque/{fault} -> {expected_inv} in {len(f_path)} steps: {' -> '.join(f_path)}")

    elapsed = time.monotonic() - t0
    print(f"RESULT: PASS (0 failures, {elapsed:.2f} s)")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"[FAIL] {exc}")
