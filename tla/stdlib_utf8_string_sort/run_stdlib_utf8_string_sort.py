#!/usr/bin/env python3
"""Run bounded algorithm models, optional TLC and mandatory Z3.

No stdlib build or FFI harness. The models operate on ranks, indices and
bytes. A [FIND] identifies a source discrepancy, independent of model failures.
Set STDLIB_ROOT to check the manifest against a different stdlib checkout.
"""
import argparse
from collections import deque
from itertools import product
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("STDLIB_ROOT", HERE.parents[2] / "wt_009_stdlib"))
MAX_SIZE = (1 << 32) - 1


def anchors():
    manifest = json.loads((HERE / "anchors.json").read_text())
    assert manifest["repo"] == "stdlib"
    if not ROOT.is_dir() and "STDLIB_ROOT" not in os.environ:
        print("[SKIP] stdlib checkout unavailable for anchor checks")
        return
    for row in manifest["anchors"]:
        source = (ROOT / row["file"]).read_text()
        for name in row["symbols"]:
            assert re.search(r"\b" + re.escape(name) + r"\b", source), (row["file"], name)
        for pattern in row.get("patterns", []):
            assert re.search(pattern, source), (row["file"], pattern)
    print(f"[PASS] {len(manifest['anchors'])} source anchors")


def bfs(initial, successors):
    seen = set(initial)
    queue = deque(seen)
    while queue:
        for nxt in successors(queue.popleft()):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return len(seen)


def negative(name, test):
    try:
        test()
    except AssertionError:
        print(f"[NEG] rejected {name}")
    else:
        raise AssertionError(f"surviving mutation: {name}")


# Mirror the TLA+ sort state spaces, using zero-based item IDs. Terminal
# self-loops are implicit. Tags distinguish equal keys in the stable merge.
def sort_seeds(n):
    for a, rev in product(product(range(3), repeat=n), (False, True)):
        keys = tuple(2 - x if rev else x for x in a)
        ids = tuple(range(n))
        yield "pivot", rev, keys, ids, 0, n - 2, False
        for k in range(1, n):
            l, r = ids[:k], ids[k:]
            if stable(keys, l) and stable(keys, r):
                yield "merge", rev, keys, l, r, ()


def stable(keys, q):
    return all((keys[i], i) < (keys[j], j) for i, j in zip(q, q[1:]))


def sort_step(state, mutant=""):
    mode, rev, keys, *args = state
    n = len(keys)
    if mode == "merge":
        l, r, out = args
        assert sorted(out + l + r) == list(range(n))
        assert stable(keys, out + l) and stable(keys, out + r)
        if l or r:
            if not r or (l and (keys[l[0]] < keys[r[0]] or
                                (keys[l[0]] == keys[r[0]] and mutant != "ties"))):
                yield mode, rev, keys, l[1:], r, out + l[:1]
            else:
                yield mode, rev, keys, l, r[1:], out + r[:1]
        return

    q, b, e, done = args
    pivot = keys[-1]
    assert sorted(q) == list(range(n)) and 0 <= b <= e + 1 <= n
    assert all(keys[i] <= pivot for i in q[:b])
    if done:
        assert q[b] == n-1 and all(keys[i] > pivot for i in q[b+1:])
        return
    assert q[-1] == n-1 and all(keys[i] > pivot for i in q[e+1:-1])
    a = list(q)
    if b >= e:
        b += keys[a[b]] <= pivot
        if mutant != "pivot":
            a[b], a[-1] = a[-1], a[b]
        e = b
        done = True
    elif keys[a[b]] <= pivot:
        b += 1
    elif keys[a[e]] > pivot:
        e -= 1
    else:
        a[b], a[e] = a[e], a[b]
        b, e = b+1, e-1
    yield mode, rev, keys, tuple(a), b, e, done


def tree_seeds(degree):
    for l, r, inner in product(range(degree-2, 2*degree), range(degree-2, 2*degree), (0, 1)):
        if (l == degree-2) != (r == degree-2):
            n = l + 1 + r
            keys = tuple(range(n))
            children = tuple(range(n+1)) if inner else ()
            yield (n, inner, keys[:l], keys[l:l+1], keys[l+1:],
                   children[:l+1], children[l+1:], False)


def repair(state, degree, mutant=False):
    n, inner, l, sep, r, lc, rc, done = state
    assert l + sep + r == tuple(range(n))
    assert lc + rc == (tuple(range(n+1)) if inner else ())
    assert len(lc) == inner*(len(l)+1) and len(rc) == inner*(len(r)+len(sep))
    if done:
        if sep:
            assert all(degree-1 <= len(x) < 2*degree for x in (l, r))
        else:
            assert not r and 1 <= len(l) < 2*degree
        return
    if len(l) >= degree:
        l, sep, r = l[:-1], l[-1:], sep+r
        lc, rc = lc[:-1], lc[-1:]+rc
    elif len(r) >= degree:
        l, sep, r = l+sep, r[:1], r[1:]
        if not mutant:
            lc, rc = lc+rc[:1], rc[1:]
    else:
        l, sep, r = l+sep+r, (), ()
        lc, rc = lc+rc, ()
    yield n, inner, l, sep, r, lc, rc, True


def model():
    cfg = (HERE / "SortTreeOrder.cfg").read_text()

    def constant(name):
        return int(re.search(rf"\b{name}\s*=\s*(\d+)", cfg)[1])

    n, degree = constant("N"), constant("Degree")
    count = bfs(sort_seeds(n), sort_step)
    count += bfs(tree_seeds(degree), lambda s: repair(s, degree))
    count += avl(constant("AvlKeys"))
    print(f"[PASS] SortTreeOrder Python BFS: {count} distinct states")
    for fault in ("ties", "pivot"):
        negative(f"wrong merge/partition rule ({fault})",
                 lambda: bfs(sort_seeds(n), lambda s: sort_step(s, fault)))
    negative("missing B-tree child transfer",
             lambda: bfs(tree_seeds(degree), lambda s: repair(s, degree, True)))
    return count


# Supplementary textbook AVL insertion, independent of TreeMap's B-tree.
# Tuple nodes are (key, left, right). Recompute structural heights so a
# cached-height mistake cannot silently turn an imbalance into a success.
def height(t):
    return 0 if not t else 1 + max(height(t[1]), height(t[2]))


def rotate_left(t):
    k, l, (p, middle, r) = t
    return p, (k, l, middle), r


def rotate_right(t):
    k, (p, l, middle), r = t
    return p, l, (k, middle, r)


def insert(t, x, skip=False):
    if not t:
        return x, (), ()
    k, l, r = t
    if x < k:
        l = insert(l, x, skip)
    else:
        r = insert(r, x, skip)
    delta = height(l) - height(r)
    if not skip and delta > 1:
        return rotate_right((k, rotate_left(l) if x > l[0] else l, r))
    if not skip and delta < -1:
        return rotate_left((k, l, rotate_right(r) if x < r[0] else r))
    return k, l, r


def inorder(t):
    if not t:
        return ()
    k, l, r = t
    assert abs(height(l) - height(r)) <= 1
    return inorder(l) + (k,) + inorder(r)


def avl_step(t, size, skip=False):
    keys = inorder(t)
    for x in set(range(size)).difference(keys):
        child = insert(t, x, skip)
        assert inorder(child) == tuple(sorted(keys + (x,)))
        yield child


def avl(size):
    count = bfs([()], lambda t: avl_step(t, size))
    print(f"[PASS] independent AVL insertion BFS: {count} trees")
    negative("omitted AVL rotations", lambda: bfs([()], lambda t: avl_step(t, size, True)))
    return count


def bound(a, point, start, end, upper):
    l, r = start, end
    while l < r:
        m = l + ((r-l) >> 1)
        if point < a[m][0] or (not upper and point == a[m][0]):
            r = m
        else:
            l = m + 1
    assert all(x < point or (upper and x == point) for x, _ in a[start:l])
    assert all(x > point or (not upper and x == point) for x, _ in a[l:end])
    return l


def binary_insertion(a):
    for i in range(1, len(a)):
        j = bound(a, a[i][0], 0, i, True)
        a.insert(j, a.pop(i))


def merge_runs(a, b):
    # mergeFromLeft takes the left tie, mergeFromRight the right tie.
    left, right = deque(a), deque(b)
    backwards = len(a) > len(b)
    out = deque()
    while left and right:
        if backwards:
            take = left if left[-1][0] > right[-1][0] else right
            out.appendleft(take.pop())
        else:
            take = left if left[0][0] <= right[0][0] else right
            out.append(take.popleft())
    rest = list(left or right)
    return rest + list(out) if backwards else list(out) + rest


def merge_slot(lengths, force=False):
    """maybeMerge / mergeAll, with the four-run lookback."""
    i = len(lengths) - 2
    if i < 0:
        return None
    a, b = lengths[i:]
    if i and (force or lengths[i-1] <= a+b or
              (i > 1 and lengths[i-2] <= lengths[i-1]+a)):
        return i-1 if lengths[i-1] < b else i
    return i if force or a <= b else None


def stack_step(stack, omit=False):
    # Contiguous runs described by (start, length). Arbitrary small runs
    # stress the scheduling rule independently of the minimum run length.
    total = sum(n for _, n in stack)
    for size in range(1, min(8, 40-total)+1):
        runs = list(stack) + [(total, size)]
        assert len(runs) <= (3*(total+size-1).bit_length())//2 + 8
        for force in (False, True):
            while (i := merge_slot([n for _, n in runs], force)) is not None:
                start, a = runs[i]
                other, b = runs[i+1]
                assert start+a == other
                runs[i:i+2] = [(start, a+b)]
                if omit and i+1 < len(runs):
                    runs.pop()
            lengths = [n for _, n in runs]
            assert sum(lengths) == total+size
            if not force:
                assert all(a > b for a, b in zip(lengths, lengths[1:]))
                assert all(a > b+c for a, b, c in zip(lengths, lengths[1:], lengths[2:]))
                yield tuple(runs)
            else:
                assert runs == [(0, total+size)]


def partition(a):
    """Generic getPartition, with equivalent left/right scans fused.

    Return half-open boundaries for the excluded equal band. Only the
    pivot itself is excluded when the duplicate threshold isn't reached.
    """
    def sample(i, j, k):
        x, y, z = a[i], a[j], a[k]
        if x[0] > y[0]:
            x, y = y, x
        if z[0] < x[0]:
            x, y, z = z, x, y
        elif z[0] < y[0]:
            y, z = z, y
        a[i], a[j], a[k] = x, y, z

    n = len(a)
    mid, off = n >> 1, n >> 2
    if n >= 64:
        sample(0, off, mid)
        sample(mid, mid+off, n-1)
    sample(0, mid, n-1)
    a[mid], a[-1] = a[-1], a[mid]
    pivot = a[-1][0]
    assert a[0][0] <= pivot <= a[mid][0]
    b, e, first, count = 0, n-2, 0, 0
    while b < e:
        if a[b][0] > pivot:
            if a[e][0] > pivot:
                e -= 1
                continue
            a[b], a[e] = a[e], a[b]
            e -= 1
        if a[b][0] == pivot:
            if count == 0:
                first = b
            count += 1
        b += 1
    b += a[b][0] <= pivot
    a[b], a[-1] = a[-1], a[b]
    hi = b+1
    if b-first < count*count:
        b, e = first, b-1
        while b < e:
            if a[e][0] == pivot:
                e -= 1
            elif a[b][0] != pivot:
                b += 1
            else:
                a[b], a[e] = a[e], a[b]
                b, e = b+1, e-1
        b += a[b][0] != pivot
    assert 0 <= b < hi <= n
    assert all(x <= pivot for x, _ in a[:b])
    assert all(x == pivot for x, _ in a[b:hi])
    assert all(x > pivot for x, _ in a[hi:])
    return b, hi


def heap_sort(a):
    def sift(root, end):
        while (child := 2*root+1) < end:
            if child+1 < end and a[child][0] < a[child+1][0]:
                child += 1
            if a[root][0] >= a[child][0]:
                return
            a[root], a[child] = a[child], a[root]
            root = child

    for i in reversed(range(len(a)//2)):
        sift(i, len(a))
    for i in reversed(range(1, len(a))):
        a[0], a[i] = a[i], a[0]
        sift(0, i)


def intro(a, depth):
    # Both subproblems receive the same decremented budget. List slices
    # abstract away the choice of smaller recursion vs larger tail loop.
    if len(a) <= 16:
        binary_insertion(a)
    elif depth == 0:
        heap_sort(a)
    else:
        lo, hi = partition(a)
        a[:lo] = intro(a[:lo], depth-1)
        a[hi:] = intro(a[hi:], depth-1)
    return a


def sorts():
    print(f"[PASS] TimSort run-stack BFS: {bfs([()], stack_step)} stacks")
    negative("dropped right run", lambda: bfs([()], lambda s: stack_step(s, True)))
    cases = [q for n in range(8) for q in product(range(3), repeat=n)]
    for n in (16, 17, 31, 63, 64, 65, 128, 257):
        cases.extend([tuple(range(n)), (1,)*n, tuple(i % 2 for i in range(n)),
                      tuple((i*i+7*i) % 23 for i in range(n)), tuple(abs(n//2-i) for i in range(n))])
    for keys, direction in product(cases, (1, -1)):
        a = [(direction*x, i) for i, x in enumerate(keys)]
        n = len(a)
        expected = sorted(a)
        k = n//2
        left, right = a[:k], a[k:]
        binary_insertion(left)
        binary_insertion(right)
        assert merge_runs(left, right) == expected
        assert merge_runs(right, left) == sorted(right+left, key=lambda t: t[0])
        for upper in (True, False):
            for point in (-1, 0, 1, 2):
                bound(expected, point, n//3, n, upper)
        if n >= 3:
            probe = a.copy()
            partition(probe)
            assert sorted(probe) == expected
        for depth in (0, 1, 2*n.bit_length()):
            result = intro(a.copy(), depth)
            assert sorted(result) == expected
            assert [x for x, _ in result] == [x for x, _ in expected]
    print(f"[PASS] {2*len(cases)} comparator cases: bounds, stable merge, partition, introsort, heap")


def index_of(data, pat, start):
    start = max(start, 0)
    if not pat:
        return start if start <= len(data) else -1
    # Abstract byte probes as exact comparisons at candidate positions.
    last = len(data)-len(pat)
    for i in range(start, last+1):
        if data[i:i+len(pat)] == pat:
            return i
    return -1


def split(data, pat, limit, remove):
    n, width = len(data), len(pat)
    if not n or not limit:
        return []
    i, spans = 0, []
    if not width:
        capacity = min(limit, n) if limit > 0 else n
        while i < n:
            b = data[i]
            step = 1 if b < 128 else 2 if b < 224 else 3 if b < 240 else 4
            end = n if len(spans)+1 == capacity else i+min(step, n-i)
            spans.append((i, end))
            i = end
    elif not remove:
        while i <= n-width and (limit < 0 or len(spans) < limit-1):
            pos = index_of(data, pat, i)
            if pos < 0:
                break
            spans.append((i, pos))
            i = pos+width
        spans.append((i, n))
    else:
        while i < n and (limit < 0 or len(spans) <= limit):
            while i <= n-width and data[i:i+width] == pat:
                i += width
            if i == n:
                break
            if limit == 1:
                return [data]
            pos = index_of(data, pat, i)
            spans.append((i, n if pos < 0 else pos))
            i = n if pos < 0 else pos+width
        if 0 < limit < len(spans):
            spans = spans[:limit]
            spans[-1] = (spans[-1][0], n)
    assert all(0 <= a <= b <= n for a, b in spans)
    return [data[a:b] for a, b in spans]


def split_reference(text, sep, limit, remove):
    # Independent character-based oracle. The positive limit counts fields.
    if not text or limit == 0:
        return []
    if not sep:
        return list(text[:limit-1]) + [text[limit-1:]] if 0 < limit < len(text) else list(text)
    parts = text.split(sep)
    keep = [j for j, p in enumerate(parts) if p or not remove]
    if limit == 1 and keep:
        return [text]
    if 0 < limit < len(keep):
        return [parts[j] for j in keep[:limit-1]] + [sep.join(parts[keep[limit-1]:])]
    return [parts[j] for j in keep]


def lazy_nonempty(data, pat, limit, remove):
    """StringLazySplitIterator on nonempty separators, ignoring storage tiers."""
    if not data or limit == 0:
        return []
    positions, cursor, total = [], 0, 0
    while (pos := index_of(data, pat, cursor)) >= 0:
        positions.append(pos)
        total += not remove or cursor != pos
        cursor = pos+len(pat)
    if not positions:
        return [data]
    total += not remove or cursor != len(data)
    length = min(limit, total) if limit > 0 else total
    start, index, out = 0, 0, []
    while len(out) < length-1:
        end = positions[index]
        index += 1
        if not remove or start != end:
            out.append(data[start:end])
        start = end+len(pat)
    if length:
        end = len(data)
        if remove and index < len(positions) and length != 1:
            while index < len(positions):
                end = positions[index]
                index += 1
                if start != end:
                    break
                start = end+len(pat)
            if start > end or (limit > 0 and length != total):
                end = len(data)
        out.append(data[start:end])
    return out


def lazy_witness():
    # Differential contract also used by stdlib/tests/test_hash_ascii_w6.cj.
    # Only this source discrepancy is non-blocking. Control failures propagate.
    data, sep = b",a,", b","
    lazy = lazy_nonempty(data, sep, -1, True)
    eager = split(data, sep, -1, True)
    if lazy == eager:
        return
    rel = "stdlib/libs/std/core/string_common.cj"
    path = ROOT / rel
    if path.exists():
        source = path.read_text().splitlines()
        if len(source) < 879 or "resLen != 1" not in source[862] or "slice(this.itemStart" not in source[878]:
            print("[SKIP] lazySplit source changed; witness needs review")
            return
    print(f"[FIND] {rel}:863 and {rel}:879 — modeled lazySplit on {data!r}, "
          f"separator {sep!r}, removeEmpty=true, unlimited: {lazy!r} vs split "
          f"{eager!r}. resLen != 1 skips delimiter removal.")


def slice_valid(data, start, end, closed, step=1, mutant=False):
    if step != 1:
        return False
    if end is None:
        end = len(data)
    elif closed:
        end = -(1 << 63) if end == (1 << 63)-1 else end+1
    if not 0 <= start <= end <= len(data):
        return False
    return all(i == len(data) or data[i] >> 6 != 2 for i in ((start,) if mutant else (start, end)))


def repeat_size(width, count):
    if count < 0:
        return None
    if not width or not count:
        return 0
    return None if count > MAX_SIZE//width else width*count


def strings():
    alphabet = "aé中😀"
    texts = ["".join(q) for n in range(5) for q in product(alphabet, repeat=n)]
    for text in texts:
        data = text.encode()
        n = len(data)
        cuts = {len(text[:i].encode()) for i in range(len(text)+1)}
        for start, end in product(range(-1, n+2), repeat=2):
            for closed in (False, True):
                stop = end+closed
                ok = start in cuts and stop in cuts and start <= stop
                assert slice_valid(data, start, end, closed) == ok
        assert slice_valid(data, n, None, False)
        assert not slice_valid(data, 0, (1 << 63)-1, True)
        assert not slice_valid(data, 0, n, False, 2)
        for count in range(10):
            size = repeat_size(n, count)
            prefix = data if size else b""
            while len(prefix) < size:
                used = len(prefix)
                prefix += prefix[:min(used, size-used)]
                assert used < len(prefix) <= size and len(prefix) % n == 0
            assert prefix == data*count
        for sep in ("", *alphabet, "aa", "é中", "😀a"):
            pat = sep.encode()
            for start in range(-2, n+2):
                hit = index_of(data, pat, start)
                assert hit == data.find(pat, max(0, start))
                if hit >= 0 and pat:
                    assert hit in cuts and hit+len(pat) in cuts
            for limit, remove in product((-1, 0, 1, 2, 3, 5), (True, False)):
                fields = split(data, pat, limit, remove)
                if pat:
                    lazy = lazy_nonempty(data, pat, limit, remove)
                    if lazy != fields:
                        # Known single-result lazySplit path below.
                        assert remove and limit != 1 and len(fields) == 1 and lazy == [data]
                result = [s.decode() for s in fields]
                assert result == split_reference(text, sep, limit, remove), (text, sep, limit, remove)
    for width in (0, 1, 2, 3, 4, 65536, MAX_SIZE):
        cap = MAX_SIZE//max(1, width)
        for count in (-1, 0, cap, cap+1, (1 << 63)-1):
            expect = width*count if count >= 0 and width*count <= MAX_SIZE else None
            assert repeat_size(width, count) == expect
    # String.fromUtf8 short-ASCII probe coverage, including overlap.
    for n in range(1, 32):
        half = 16 if n >= 16 else 8 if n >= 8 else 4 if n >= 4 else 0
        probes = set(range(half)) | set(range(n-half, n)) if half else {0, n//2, n-1}
        assert probes == set(range(n))
    print(f"[PASS] {len(texts)} UTF-8 strings: repeat, split, indexOf, slicing and ASCII probe bounds")

    def bad_slice():
        assert not slice_valid("é".encode(), 0, 1, False, mutant=True)
    negative("ignored substring end boundary", bad_slice)
    lazy_witness()


def tlc(expected):
    java = os.environ.get("JAVA") or shutil.which("java")
    cli = shutil.which("tlc")
    jar = next((Path(p).resolve() for p in (
        os.environ.get("TLA2TOOLS_JAR"), HERE / "tla2tools.jar",
        HERE.parent / "existing/tla2tools.jar", HERE.parents[1] / "tla2tools.jar",
        "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar", "/opt/tla2tools.jar"
    ) if p and Path(p).is_file()), None)
    if java and jar:
        command = [java, "-XX:+UseParallelGC", "-cp", str(jar), "tlc2.TLC"]
    elif cli:
        command = [cli]
    else:
        print("[SKIP] TLC unavailable (set JAVA and TLA2TOOLS_JAR to enable)")
        return
    with tempfile.TemporaryDirectory(dir=HERE) as work:
        for suffix in ("tla", "cfg"):
            shutil.copyfile(HERE / f"SortTreeOrder.{suffix}", Path(work) / f"SortTreeOrder.{suffix}")
        flags = f"-XX:-UsePerfData -Djava.io.tmpdir={work} -Duser.home={work}"
        env = dict(os.environ, HOME=work, TMPDIR=work,
                   JAVA_TOOL_OPTIONS=os.environ.get("JAVA_TOOL_OPTIONS", "")+" "+flags)
        proc = subprocess.run(command + ["-workers", "1", "-config", "SortTreeOrder.cfg", "SortTreeOrder"],
                              cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, timeout=120)
        match = re.search(r"([\d,]+) distinct states found, 0 states left", proc.stdout)
        if proc.returncode or not match or "No error has been found" not in proc.stdout:
            raise RuntimeError(proc.stdout)
        actual = int(match[1].replace(",", ""))
        assert actual == expected, (actual, expected)
        print(f"[PASS] TLC: {actual} distinct states, agrees with Python BFS")


def main():
    global ROOT
    ap = argparse.ArgumentParser()
    ap.add_argument("--stdlib", type=Path, default=None)
    args = ap.parse_args()
    if args.stdlib is not None:
        ROOT = args.stdlib
    if not __debug__:
        raise RuntimeError("Python assertions required; run without -O")
    started = time.monotonic()
    anchors()
    states = model()
    sorts()
    strings()
    tlc(states)
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", str(HERE / "check_utf8_sort_smt.py")], check=True)
    print(f"[PASS] stdlib_utf8_string_sort in {time.monotonic()-started:.2f}s")


if __name__ == "__main__":
    main()
