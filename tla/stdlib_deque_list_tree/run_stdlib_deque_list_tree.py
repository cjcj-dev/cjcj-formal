#!/usr/bin/env python3
"""Run with Python 3 and libz3. Optional TLC via TLA2TOOLS_JAR or tlc on PATH.

Pure sequential models, assuming successful allocation, representable sizes,
total key order and non-reentrant comparisons. No Cangjie build or execution.
"""

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from collections import Counter, deque
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
DEFAULT = "/root/cj_build/wt_009_stdlib"
MODEL = "DequeListTreeOps"


def anchors(root):
    manifest = json.loads((HERE / "anchors.json").read_text())
    assert manifest["repo"] == "stdlib"
    sources = {}
    for item in manifest["anchors"]:
        path = root / item["file"]
        raw = path.read_text()
        code = re.sub(r"/\*.*?\*/|//[^\n]*", lambda m: "\n" * m[0].count("\n"), raw, flags=re.DOTALL)
        for sym in item["symbols"]:
            assert re.search(r"\b" + re.escape(sym) + (r"\b" if sym.isidentifier() else ""), code), (
                path,
                sym,
            )
        for pattern in item.get("patterns", []):
            assert re.search(pattern, code), (path, pattern)
        sources[path.name] = code
    assert len(sources) == 7
    print(f"[PASS] {len(sources)} source files anchored in {root}")
    return sources


def bfs(label, start, edges):
    pending = deque([start])
    seen = {start}
    steps = 0
    while pending:
        state = pending.popleft()
        for dest in edges(state):
            steps += 1
            if dest not in seen:
                seen.add(dest)
                pending.append(dest)
    print(f"[PASS] BFS {label} {len(seen)} states, {steps} transitions")


def negative(label, test):
    try:
        test()
    except AssertionError as error:
        if str(error) != label:
            raise
        print("[NEG] rejected", label)
        return
    raise AssertionError(f"mutant survived: {label}")


def bump_check(saved, current, changed):
    # next() checks before testing for end or dereferencing a detached node.
    rejected = saved != current
    assert rejected == changed, "stale iterator"


def grow(cap, need):
    return max(cap + (cap >> 1), need)


def ring_step(state, op, arg=0, fault=""):
    data, h, t, q = state
    a = list(data)
    cap = len(a)
    size = cap - h + t if h > t else t - h
    assert size == len(q) < cap
    need = 0
    version = 0
    if op in ("addFirst", "addLast"):
        if op == "addFirst":
            h = cap - 1 if h == 0 else h - 1
            a[h] = arg
            q = (arg,) + q
        else:
            a[t] = arg
            t = 0 if t == cap - 1 else t + 1
            q += (arg,)
        version += 1
        if h == t:
            size, need = cap, cap + 1
    elif op == "reserve":
        if arg > cap - size:
            need = size + arg
            version += 1
    elif op == "clear":
        for j in range(h, cap if h > t else t):
            a[j] = 0
        if h > t:
            a[:t] = [0] * t
        h = t = 0
        q = ()
        version += 1
    elif h != t:
        if op == "removeFirst":
            assert a[h] == q[0]
            a[h] = 0
            h = 0 if h == cap - 1 else h + 1
            q = q[1:]
        else:
            t = cap - 1 if t == 0 else t - 1
            assert a[t] == q[-1]
            a[t] = 0
            q = q[:-1]
        version += 1
    if need:
        new = [0] * grow(cap, need)
        if h < t:
            new[: t - h] = a[h:t]
        elif size:
            count = cap - h
            new[:count] = a[h:]
            offset = 0 if fault == "copy" else count
            new[offset : offset + t] = a[:t]
        a, h, t = new, 0, size
    bump_check(0, version, op == "clear" or q != state[-1] or len(a) != cap)
    assert 0 <= h < len(a) and 0 <= t < len(a)
    assert len(q) < len(a) and (t - h) % len(a) == len(q)
    assert tuple(a[(h + j) % len(a)] for j in range(len(a))) == q + (0,) * (len(a) - len(q)), (
        "ring order"
    )
    if q:
        assert (a[h], a[t - 1]) == (q[0], q[-1])
    if op == "reserve":
        assert len(a) == (cap if size + arg <= cap else max(3 * cap // 2, size + arg))
    return tuple(a), h, t, q


def ring_edges(s):
    for op in ("removeFirst", "removeLast", "clear"):
        yield ring_step(s, op)
    if len(s[3]) < 8:
        for op in ("addFirst", "addLast"):
            for value in (1, 2):
                yield ring_step(s, op, value)
    if len(s[0]) == 8:
        yield ring_step(s, "reserve", 9 - len(s[3]))
        ring_step(s, "reserve", 17)
        ring_step(s, "reserve", 8 - len(s[3]))


def stack_edges(s):
    data, n, q = s
    for op in ("pop", "reserve", "clear", 1, 2):
        a = list(data)
        size, expected, cap = n, q, len(a)
        if op == "pop":
            if n:
                assert a[n - 1] == q[0]
                size -= 1
                a[size] = 0
                expected = q[1:]
        elif op == "reserve":
            if cap >= 12:
                continue
            a += [0] * (grow(cap, n + 9) - cap)
        elif op == "clear":
            a[:n] = [0] * n
            size, expected = 0, ()
        else:
            if n == 9:
                continue
            if size == cap:
                a += [0] * (grow(cap, size + 1) - cap)
            a[size] = op
            size += 1
            expected = (op,) + q
        assert size == len(expected) <= len(a)
        assert tuple(reversed(a[:size])) == expected and not any(a[size:])
        yield tuple(a), size, expected


def arrays():
    start = ((0,) * 8, 0, 0, ())
    bfs("ArrayDeque + ArrayQueue", start, ring_edges)
    bfs("ArrayStack", ((0,) * 8, 0, ()), stack_edges)
    # Longer FIFO trace crosses several physical ends and growth thresholds.
    s = start
    for k in range(1, 180):
        s = ring_step(s, "addLast", k)
        if k % 3:
            s = ring_step(s, "removeFirst")
    negative("ring order", lambda: ring_step(((2, 0, 0, 1), 3, 1, (1, 2)), "reserve", 4, "copy"))


# A tuple stores each link direction by node id. Slot 0 is never followed.
IDS = frozenset(range(1, 6))
EMPTY = (0, 0, (0,) * 6, (0,) * 6, ())


def links(h, t, prev, nxt, owners, ref):
    assert owners == set(ref) and len(owners) == len(ref), "list ownership"
    for start, step, back, order in ((h, nxt, prev, ref), (t, prev, nxt, ref[::-1])):
        node, last = start, 0
        for expected in order:
            assert node == expected and back[node] == last, "list reciprocity"
            node, last = step[node], node
        assert node == 0, "list reciprocity"
    # Dead nodes may retain links, but checkNode excludes them from future operations.
    return (
        h,
        t,
        tuple(prev[i] if i in owners else 0 for i in range(6)),
        tuple(nxt[i] if i in owners else 0 for i in range(6)),
        ref,
    )


def list_edges(state, fault=""):
    h, t, p, n, q = state
    live = set(q)
    for i in range(len(q) + 1):
        for v in IDS - live:
            a, b = q[i - 1] if i else 0, q[i] if i < len(q) else 0
            prev, nxt = list(p), list(n)
            prev[v], nxt[v] = a, b
            if a:
                nxt[a] = v
            if b:
                prev[b] = v
            yield links(h if a else v, t if b else v, prev, nxt, live | {v}, q[:i] + (v,) + q[i:])
    for i, v in enumerate(q):
        prev, nxt = list(p), list(n)
        a, b = p[v], n[v]
        if a:
            nxt[a] = b
        if b and fault != "unlink":
            prev[b] = a
        yield links(h if a else b, t if b else a, prev, nxt, live - {v}, q[:i] + q[i + 1 :])

        # splitOff transfers the entire suffix, severs both boundary links.
        prev, nxt, moved = list(p), list(n), set()
        node = v
        while node:
            assert node not in moved
            moved.add(node)
            node = n[node]
        prev[v] = 0
        if a:
            nxt[a] = 0
        if fault == "owner":
            moved.remove(v)
        yield links(v, t, prev, nxt, moved, q[i:])
        yield links(h if a else 0, a, prev, nxt, live - moved, q[:i])
    prev, nxt, node = list(p), list(n), h
    while node:
        following = nxt[node]
        prev[node], nxt[node] = nxt[node], prev[node]
        node = following
    yield links(t, h, prev, nxt, live, q[::-1])
    yield EMPTY


def list_next(state, cursor, backward, lock, version):
    if lock != version:
        return "ConcurrentModificationException", cursor
    if not cursor:
        return None, 0
    _, _, prev, nxt, _ = state
    return cursor, (prev if backward else nxt)[cursor]


def list_iterators(state, edits, fault=False):
    # Translating both versions by a constant preserves equality. Start the
    # iterator at version zero and exercise edits at each cursor position.
    for backward in (False, True):
        order = state[-1][::-1] if backward else state[-1]
        for mark in range(len(order) + 1):
            cursor = order[mark] if mark < len(order) else 0
            for expected in (*order[mark:], None):
                for changed in edits:
                    got, _ = list_next(changed, cursor, backward, 0, 0 if fault else 1)
                    assert got == "ConcurrentModificationException", "stale iterator"
                got, cursor = list_next(state, cursor, backward, 0, 0)
                assert got == expected, "list iterator order"


def lists():
    def edges(state):
        edits = list(list_edges(state))
        list_iterators(state, edits)
        yield from edits

    bfs("LinkedList", EMPTY, edges)
    pair = (1, 2, (0, 0, 1, 0, 0, 0), (0, 2, 0, 0, 0, 0), (1, 2))
    negative("list reciprocity", lambda: list(list_edges(pair, "unlink")))
    negative("list ownership", lambda: list(list_edges(pair, "owner")))
    negative("stale iterator", lambda: list_iterators(pair, [EMPTY], True))


class Node:
    def __init__(self, parent=None, frozen=((), ())):
        self.parent = parent
        self.entries = list(frozen[0])
        self.children = [Node(self, child) for child in frozen[1]]

    def freeze(self):
        return tuple(self.entries), tuple(c.freeze() for c in self.children)

    def search(self, k):
        lo, hi = 0, len(self.entries)
        while lo < hi:
            mid = lo + ((hi - lo) >> 1)
            key = self.entries[mid][0]
            if k == key:
                return mid, True
            if k > key:
                lo = mid + 1
            else:
                hi = mid
        return lo, False


def adjacent(cursor, forward):
    node, i = cursor
    if node.children:
        node = node.children[i + int(forward)]
        while node.children:
            node = node.children[0 if forward else -1]
        return node, 0 if forward else len(node.entries) - 1
    if forward:
        i += 1
    while i == len(node.entries) if forward else i == 0:
        if node.parent is None:
            return None
        i = node.parent.children.index(node)
        node = node.parent
    return node, i if forward else i - 1


def item(cursor):
    node, i = cursor
    return node.entries[i]


class Tree:
    def __init__(self, degree, frozen=((), ()), fault=""):
        self.root = Node(frozen=frozen)
        self.d = degree
        self.version = 0
        self.fault = fault
        self.events = Counter()

    def seek(self, k, forward, inclusive=True):
        node, nearest = self.root, None
        while True:
            i, found = node.search(k)
            if found:
                return (node, i) if inclusive else adjacent((node, i), forward)
            if forward and i < len(node.entries):
                nearest = node, i
            elif not forward and i > 0:
                nearest = node, i - 1
            if not node.children:
                return nearest
            node = node.children[i]

    def split(self, parent, i):
        left = parent.children[i]
        r = Node(parent)
        d = self.d
        self.events["split"] += 1
        r.entries = left.entries[d:]
        parent.entries.insert(i, left.entries[d - 1])
        del left.entries[d - 1 :]
        r.children = left.children[d:]
        del left.children[d:]
        for c in r.children:
            c.parent = r
        parent.children.insert(i + 1, r)

    def add(self, k, value):
        full = 2 * self.d - 1
        if len(self.root.entries) == full:
            new = Node()
            new.children.append(self.root)
            self.root.parent = new
            self.split(new, 0)
            self.root = new
        node = self.root
        while True:
            i, found = node.search(k)
            if found:
                old = node.entries[i][1]
                node.entries[i] = k, value
                return old
            if not node.children:
                node.entries.insert(i, (k, value))
                self.version += 1
                return None
            if len(node.children[i].entries) == full:
                self.split(node, i)
                middle, old = node.entries[i]
                if k == middle:
                    node.entries[i] = k, value
                    return old
                i += int(k > middle)
            node = node.children[i]

    def remove(self, k):
        cur = self.seek(k, True)
        if cur is None or item(cur)[0] != k:
            return None
        node, i = cur
        if node.children:
            self.events["predecessor swap"] += 1
            pred, j = adjacent(cur, False)
            node.entries[i], pred.entries[j] = pred.entries[j], node.entries[i]
            node, i = pred, j
        old = node.entries.pop(i)[1]
        self.version += 1
        minimum = self.d - 1
        while node.parent and len(node.entries) < minimum:
            parent = node.parent
            i = parent.children.index(node)
            left = parent.children[i - 1] if i else None
            right = parent.children[i + 1] if i + 1 < len(parent.children) else None
            if left and len(left.entries) > minimum:
                self.events["left borrow"] += 1
                node.entries.insert(0, parent.entries[i - 1])
                parent.entries[i - 1] = left.entries.pop()
                if left.children:
                    node.children.insert(0, left.children.pop())
                    node.children[0].parent = node
                break
            if right and len(right.entries) > minimum:
                self.events["right borrow"] += 1
                node.entries.append(parent.entries[i])
                donor = right.entries.pop(0)
                if self.fault != "borrow":
                    parent.entries[i] = donor
                if right.children:
                    node.children.append(right.children.pop(0))
                    node.children[-1].parent = node
                break
            self.events["left merge" if left else "right merge"] += 1
            j = i - 1 if left else i
            dst = parent.children[j]
            src = parent.children.pop(j + 1)
            dst.entries.append(parent.entries.pop(j))
            dst.entries.extend(src.entries)
            dst.children.extend(src.children)
            for c in src.children:
                c.parent = dst
            if parent.parent is None and not parent.entries:
                self.events["root collapse"] += 1
                self.root = dst
                dst.parent = None
                break
            node = parent
        return old

    def verify(self, ref):
        visited, depths, cursors = set(), set(), []

        def visit(node, parent, depth):
            assert node not in visited and node.parent is parent
            visited.add(node)
            size = len(node.entries)
            low = self.d - 1 if parent else int(bool(node.children))
            assert low <= size <= 2 * self.d - 1
            if node.children:
                assert len(node.children) == size + 1
            else:
                depths.add(depth)
            for i in range(size):
                if node.children:
                    visit(node.children[i], node, depth + 1)
                cursors.append((node, i))
            if node.children:
                visit(node.children[-1], node, depth + 1)

        visit(self.root, None, 0)
        assert len(depths) == 1
        assert list(map(item, cursors)) == sorted(ref.items()), "B-tree order/content"
        for i, cur in enumerate(cursors):
            assert adjacent(cur, False) == (cursors[i - 1] if i else None)
            assert adjacent(cur, True) == (cursors[i + 1] if i + 1 < len(cursors) else None)

    def submap(self, lo, hi, inc_lo, inc_hi, forward):
        # Compose a directional iterator with a stop bound. TreeSet projects keys.
        if self.fault == "inclusive":
            inc_lo = True
        cur = self.seek(lo, True, inc_lo) if forward else self.seek(hi, False, inc_hi)
        out = []
        while cur:
            k, _ = item(cur)
            if forward and (k > hi or (k == hi and not inc_hi)):
                break
            if not forward and (k < lo or (k == lo and not inc_lo)):
                break
            out.append(k)
            cur = adjacent(cur, forward)
        return out

    def ranges(self, ref, marks):
        keys = sorted(ref)
        for lo in marks:
            for hi in marks:
                for l in (True, False):
                    for r in (True, False):
                        want = [
                            k
                            for k in keys
                            if (k > lo or (l and k == lo)) and (k < hi or (r and k == hi))
                        ]
                        assert self.submap(lo, hi, l, r, True) == want, "submap bounds"
                        assert self.submap(lo, hi, l, r, False) == want[::-1], "submap bounds"


def tree_step(tree, ref, k, adding):
    old = ref.get(k)
    saved = tree.version
    if adding:
        result = tree.add(k, 10 * k)
        ref[k] = 10 * k
    else:
        result = tree.remove(k)
        ref.pop(k, None)
    # TreeSet.add uses isNone, remove uses isSome.
    assert result == old
    changed = (old is None) if adding else (old is not None)
    bump_check(saved, tree.version, changed)
    tree.verify(ref)


def trees():
    def edges(state):
        frozen, keys = state
        model = {k: 10 * k for k in keys}
        Tree(2, frozen).ranges(model, range(-1, 8))
        for k in range(7):
            for adding in (True, False):
                ref = model.copy()
                tree = Tree(2, frozen)
                tree_step(tree, ref, k, adding)
                yield tree.root.freeze(), frozenset(ref)

    bfs("TreeMap/TreeSet degree 2", (((), ()), frozenset()), edges)
    rng = random.Random(163)
    events = Counter()
    for mode in range(3):
        order = list(range(0, 512, 2))
        if mode == 1:
            order.reverse()
        if mode == 2:
            rng.shuffle(order)
        ref, tree = {}, Tree(6)
        for k in order:
            tree_step(tree, ref, k, True)
        tree.ranges(ref, [-1, 0, 1, 42, 87, 146, 255, 256, 509, 510, 512])
        if mode == 2:
            rng.shuffle(order)
        for k in order:
            tree_step(tree, ref, k, False)
        events.update(tree.events)
    assert all(
        events[name]
        for name in (
            "left borrow",
            "right borrow",
            "left merge",
            "right merge",
            "root collapse",
            "split",
            "predecessor swap",
        )
    )
    print("[PASS] degree 6", dict(events))

    def bad_borrow():
        tree, ref = Tree(2, fault="borrow"), {}
        for k in range(4):
            tree_step(tree, ref, k, True)
        tree_step(tree, ref, 0, False)

    negative("B-tree order/content", bad_borrow)
    bad_range = Tree(2, fault="inclusive")
    bad_range.add(1, 10)
    negative("submap bounds", lambda: bad_range.ranges({1: 10}, [0, 1, 2]))


def sets():
    # Reach all pairs by independent insertions. Implement operators with
    # membership loops, and compare against the algebra of native sets.
    def check(a, b, fault=False):
        union = set(a)
        for k in b:
            union.add(k)
        common = {k for k in a if k in b}
        diff = {k for k in a if (k not in b) != fault}
        subset = all(k in b for k in a)
        assert union == a | b and common == a & b and diff == a - b, "set difference"
        assert subset == (a <= b) == (not diff)
        assert common.isdisjoint(diff) and common | diff == a
        assert len(union) + len(common) == len(a) + len(b)
        assert (a | common) == a and a & union == a

    def edges(state):
        a, b = state
        check(a, b)
        for k in range(6):
            yield a | {k}, b
            yield a, b | {k}

    bfs("HashSet/TreeSet algebra", (frozenset(), frozenset()), edges)
    negative("set difference", lambda: check({1, 2}, {2}, True))


def findings(code):
    # A replacement must keep iterators usable (also exercised for a small
    # map by stdlib/tests/tree_map_model.cj). Only report these witnesses for
    # the source paths encoded below. Recompute line numbers for this checkout.
    def section(start, end):
        return code[code.index(start) : code.index(end, code.index(start) + 1)]

    def line(token, start=0):
        assert code.count(token, start) == 1, token
        return code.count("\n", 0, code.index(token, start)) + 1

    root_call = "splitNode(newNode, this.root, 0)"
    child_call = "splitNode(node, child, index)"
    add = section("public func add(key:", "public func add(all!")
    insert = section("private func insertEntry(", "func splitNode(")
    split = section("func splitNode(", "func deleteEntry(")
    iterator = section("class TreeMapIterator", "class Node<")
    if not (
        root_call in add
        and child_call in insert
        and "modCount" not in add + split
        and insert.count("modCount") == 1
        and "splitNode.entries.remove(at: i)" in split
        and "node.insertEntry(index, midEntry)" in split
        and "let item = node.entries[index]" in iterator
        and "return oldValue" in insert
        and "searchEntry" not in add
    ):
        print("[INFO] split/replacement implementation differs, stale-cursor witnesses inapplicable")
        return

    read = line("let item = node.entries[index]", code.index("class TreeMapIterator"))

    def replay(keys, pending, replace, site):
        tree = Tree(6)
        ref = {}
        for k in keys:
            tree_step(tree, ref, k, True)
        cursor = tree.seek(min(ref), True)
        for _ in range(sorted(ref).index(pending)):
            cursor = adjacent(cursor, True)
        # entryView(k) caches the same node and index as the pending iterator.
        view = tree.seek(pending, True)
        assert view == cursor
        saved = tree.version
        assert item(cursor)[0] == pending
        splits = tree.events["split"]
        assert tree.add(replace, -999) == ref[replace]
        ref[replace] = -999
        tree.verify(ref)
        assert tree.events["split"] == splits + 1 and tree.version == saved
        node, index = cursor
        if index >= len(node.entries):
            result = f"index {index} outside {len(node.entries)} remaining entries"
        else:
            assert item(cursor)[0] != pending
            result = f"returns key {item(cursor)[0]} instead of {pending}"
        print(
            f"[FIND] tree_map.cj:{line(site)} split on replacement leaves modCount unchanged. "
            f"Insert {keys}, pause before {pending}, replace {replace}. "
            f"tree_map.cj:{read} {result}."
        )

        setter = "node.entries[curNode.index] = TreeMapEntry<K, V>(entry.key, v.getOrThrow())"
        if index < len(node.entries) and setter in code:
            wrong_key = item(view)[0]
            node.entries[index] = (wrong_key, 12345)
            assert item(tree.seek(wrong_key, True)) == (wrong_key, 12345)
            assert item(tree.seek(pending, True)) == (pending, ref[pending])
            print(
                f"[FIND] tree_map.cj:{line(setter)} after the split at tree_map.cj:{line(site)}, "
                f"writing the saved entryView({pending}) updates key {wrong_key}."
            )

    replay(range(11), 5, 5, root_call)
    replay(range(17), 11, 11, child_call)
    replay([*range(18), *range(-1, -7, -1)], 5, -1, child_call)


def tlc():
    jar = os.getenv("TLA2TOOLS_JAR") or os.getenv("TLA2TOOLS") or os.getenv("TLC_JAR")
    java = shutil.which("java")
    if not java and os.getenv("JAVA_HOME"):
        java = shutil.which(str(Path(os.environ["JAVA_HOME"]) / "bin/java"))
    if not jar:
        jar = next(
            (
                p
                for p in [
                    HERE / "tla2tools.jar",
                    Path("/usr/share/java/tla2tools.jar"),
                    Path.home() / ".local/share/tla2tools.jar",
                ]
                if p.is_file()
            ),
            None,
        )
    cli = shutil.which("tlc")
    if java and jar:
        command = [java, "-Xmx256m", "-XX:+UseParallelGC", "-cp", str(Path(jar).resolve()), "tlc2.TLC"]
    elif cli:
        command = [cli]
    else:
        print("[SKIP] TLC unavailable (provide java and TLA2TOOLS_JAR or tlc on PATH)")
        return
    # All generated modules, state files and error traces stay under HERE.
    with TemporaryDirectory(dir=HERE) as tmp:
        env = dict(os.environ, HOME=tmp, TMPDIR=tmp)
        env["JAVA_TOOL_OPTIONS"] = f"-XX:-UsePerfData -Djava.io.tmpdir={tmp} -Duser.home={tmp}"
        shutil.copy(HERE / (MODEL + ".tla"), tmp)
        cfg = (HERE / (MODEL + ".cfg")).read_text()
        for fault in ("none", "copy", "prev", "version", "rotate"):
            (Path(tmp) / (MODEL + ".cfg")).write_text(cfg.replace('"none"', f'"{fault}"'))
            p = subprocess.run(
                command + ["-workers", "1", "-cleanup", "-metadir", "states", MODEL],
                check=False,
                cwd=tmp,
                env=env,
                text=True,
                stderr=subprocess.STDOUT,
                stdout=subprocess.PIPE,
                timeout=120,
            )
            if fault == "none":
                if p.returncode or "No error has been found" not in p.stdout:
                    raise RuntimeError(p.stdout)
                print(
                    "[PASS] TLC", next(s for s in p.stdout.splitlines() if "distinct states found" in s)
                )
            elif p.returncode and "Invariant Safety is violated" in p.stdout:
                print("[NEG] TLC rejected", fault)
            else:
                raise RuntimeError(f"unexpected TLC response for {fault}\n{p.stdout}")


def main():
    if not __debug__:
        raise RuntimeError("Python assertions must be enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdlib", type=Path, default=os.getenv("STDLIB_ROOT", DEFAULT))
    args = parser.parse_args()
    start = time.monotonic()
    sources = anchors(args.stdlib.resolve())
    arrays()
    lists()
    trees()
    sets()
    findings(sources["tree_map.cj"])
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", str(HERE / "check_deque_tree_smt.py")], check=True, cwd=HERE)
    tlc()
    print(f"[PASS] verification completed in {time.monotonic() - start:.2f}s (findings non-blocking)")


if __name__ == "__main__":
    main()
