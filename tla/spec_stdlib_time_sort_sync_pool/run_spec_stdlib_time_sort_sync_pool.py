#!/usr/bin/env python3
"""Run from any directory with Python 3, z3-solver and /tmp/npt_tlc_dl.

Read-only source anchors bind the manually transcribed branches to the target.
This is refinement of abstractions, not execution or verification of Cangjie
machine code. TLC checks finite safety, Python independently enumerates the
entire labeled-by-state graph and tests larger domains, SMT proves local lemmas.
Assumptions: total key order, SC atomic operations, unique pool object ownership,
atomic overflow queue calls, no fairness or scheduler progress assumption.
"""
import argparse
import calendar
from collections import Counter, deque
from datetime import date, timedelta
from itertools import permutations, product
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
MODEL = "SpecStdlibTimeSortSync"
TOOLS = Path("/tmp/npt_tlc_dl")
DEFAULT = "/root/cj_build/wt_010_stdlib"
HEAD = "931bcd90a48d12a71897afc0dde7ee9d049ff8cb"
PREFIX = "stdlib/libs/std/"
EMPTY = (0, 0, 0, 0)
IDLE = (0, 0, 0)


def require(ok, detail):
    if not ok:
        raise RuntimeError(str(detail))


def anchors(root):
    data = json.loads((HERE / "anchors.json").read_text())
    require(data["repo"] == "stdlib" and data["anchors"], "invalid anchors")
    sources = {}
    for entry in data["anchors"]:
        path = entry["file"]
        require(path.startswith(PREFIX) and entry["model"] == MODEL+".tla", path)
        src = (root / path).read_text(encoding="utf-8")
        sources[path[len(PREFIX):]] = src
        for sym in entry["symbols"]:
            require(re.search(r"\b"+re.escape(sym)+r"\b", src), f"missing {path} {sym}")
        for pattern in entry["patterns"]:
            require(re.search(pattern, src), f"source drift {path} {pattern}")
    rev = "unversioned"
    if (root / ".git").exists() and shutil.which("git"):
        rev = subprocess.check_output(["git", "--no-optional-locks", "-C", str(root),
                                       "rev-parse", "HEAD"], text=True).strip()
        if rev != HEAD:
            print(f"[WARN] expected {HEAD}, got {rev} (anchors & patterns verified)")
    print(f"[PASS] {len(sources)} source files at {root} ({rev})")
    return sources


def tlc(fault, directory):
    """Use a fresh directory for every run, including generated error traces."""
    shutil.copy(HERE / (MODEL+".tla"), directory)
    cfg = (HERE / (MODEL+".cfg")).read_text()
    (directory / (MODEL+".cfg")).write_text(cfg.replace("Fault = 0", f"Fault = {fault}"))
    java = os.environ.get("JAVA") or (str(TOOLS / "jre/bin/java") if (TOOLS / "jre/bin/java").is_file() else shutil.which("java"))
    jar = next((p for p in (os.environ.get("TLA2TOOLS_JAR"), str(TOOLS / "tla2tools.jar"), "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), None)
    require(bool(java) and bool(jar), "TLC requires java and tla2tools.jar")
    cmd = [str(java), "-XX:-UsePerfData", "-XX:+UseParallelGC",
           "-Djava.io.tmpdir="+str(directory), "-Duser.home="+str(directory),
           "-Xmx512m", "-cp", str(jar), "tlc2.TLC",
           "-workers", "1", "-fp", "0", "-seed", "42", "-cleanup"]
    if not fault:
        cmd += ["-dump", "dot", "graph.dot"]
    proc = subprocess.run(cmd+[MODEL], cwd=directory, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=120)
    log = proc.stdout
    if fault:
        expected = "Completeness" if fault == 2 else "Soundness"
        defect = ("", "uncapped release", "missing acquire", "publish before payload",
                  "Sunday shift", "stable tie swap")[fault]
        require(proc.returncode != 0 and f"Invariant {expected} is violated" in log, log)
        print(f"[PASS] TLC negative control {defect} violated {expected}")
        return
    require(proc.returncode == 0 and "No error has been found" in log, log)
    print("[PASS] TLC", next(line for line in log.splitlines() if "distinct states found" in line))
    return read_graph(directory / "graph.dot")


def read_graph(path):
    def freeze(x):
        return tuple(map(freeze, x)) if isinstance(x, list) else x

    vertices, initial, arcs = {}, set(), set()
    for line in path.read_text().splitlines():
        vertex = re.match(r'(-?\d+) \[label="s = ([^"]+)"', line)
        edge = re.match(r'(-?\d+) -> (-?\d+)', line)
        if vertex:
            fp, label = vertex.groups()
            state = freeze(json.loads(label.replace("<<", "[").replace(">>", "]")))
            vertices[fp] = state
            if "style = filled" in line:
                initial.add(state)
        if edge:
            arcs.add(edge.groups())
    return initial, set(vertices.values()), {(vertices[x], vertices[y]) for x, y in arcs}


def seeds():
    for year in (1899, 1900, 1999, 2000, 2004, 2009, 2015, 2016, 2019, 2020, 2021, 2100):
        days = 365+calendar.isleap(year)
        for d in (*range(7), *range(57, 62), *range(days-7, days)):
            yield 1, year, d
    for stable, keys in product(range(2), product(range(3), repeat=3)):
        yield 2, stable, keys
    yield 3, (), 0
    yield 4, 2, 0
    yield 5, IDLE, IDLE
    yield 6, 0, 0, 0, 0
    yield 7, EMPTY, EMPTY, 0
    for offset in (-90000, -89999, -3600, -1, 0, 1, 3599, 93599, 93600):
        yield 8, offset
    for size in (17, 18, 64):
        for left in range(size):
            for right in range(left, size):
                yield 9, size, left, right


def merge_at(runs):
    # Reference checks ALL adjacent inequalities, including below the top four.
    broken = [i for i in range(len(runs)-2) if runs[i] <= runs[i+1]+runs[i+2]]
    if broken:
        require(min(broken) >= len(runs)-4, ("unrepaired prefix", runs))
        return len(runs)-(3 if runs[-3] < runs[-1] else 2)
    if len(runs) > 1 and runs[-2] <= runs[-1]:
        return len(runs)-2
    return None


def stack(runs, total):
    require(total == sum(runs) <= 16 and all(x > 0 for x in runs), runs)
    j = merge_at(runs)
    if j is not None:
        yield 3, runs[:j]+(sum(runs[j:j+2]),)+runs[j+2:], total
    elif total == 16:
        yield 3, runs, total
    else:
        for end in range(total+1, 17):
            yield 3, runs+(end-total,), end


def semaphore(count, pending):
    require(0 <= count <= 2 and abs(pending) <= 2, (count, pending))
    for amt in range(3):
        if amt <= count:
            yield 4, count-amt, pending
        elif not pending:
            yield 4, count, amt
        yield 4, min(2, count+amt), -abs(pending)
    if pending < 0:
        if count < -pending:
            yield 4, count, -pending
        else:
            yield 4, count+pending, 0


def locks(*workers):
    for t, (r, w, saved) in enumerate(workers):
        other = workers[1-t]
        require(not (w and any(other[:2])) and not (saved and (r or w)), workers)

        def update(state):
            return (5, other, state) if t else (5, state, other)

        if saved < 0:
            yield update((0, 0, 2-saved))  # timeout
            if other[1]:
                yield update((0, 0, -saved))  # notify by the current writer
        elif saved > 0:
            if not any(other[:2]):
                yield update((0, (saved-1) % 2+1, 0))
        else:
            if not other[1] and r < 2:
                yield update((r+1, w, 0))
            if r:
                yield update((r-1, w, 0))
            if w < 2 and (w or not (r or any(other[:2]))):
                yield update((r, w+1, 0))
            if w:
                yield update((r, w-1, 0))
                if not r:
                    yield update((0, 0, -w))


def timer(cancel, phase, accounted, count):
    # Derive the counter from the outstanding CAS obligation rather than
    # incrementing and decrementing it like the scheduler implementation.
    def event(c, p, a):
        return 6, c, p, a, a-int(c == 3)

    require(count == accounted-int(cancel == 3), (cancel, phase, accounted, count))
    yield event(cancel, phase, accounted)
    if cancel < 5:
        next_cancel = (1, 2 if phase == 0 else 5, 3, 4, 5)[cancel]
        credit = 1 if cancel == 2 else accounted
        yield event(next_cancel, phase, 0 if cancel == 4 and phase else credit)
    if phase < 4:
        nxt = 4 if phase == 2 and cancel else phase+1
        yield event(cancel, nxt, 0 if phase == 1 else accounted)
    if phase == 3 and not cancel:
        yield event(0, 0, 0)


def pool(first, second, overflow):
    slots = first, second
    busy = [w for _, w, _, _ in slots if w]
    live = [x for x in (first[2], first[3], second[2], second[3], overflow) if x]
    require(len(set(busy)) == len(busy) and len(set(live)) == len(live), (slots, overflow))

    def replace(index, slot):
        return (7, first, slot, overflow) if index else (7, slot, second, overflow)

    for index, (phase, owner, item, held) in enumerate(slots):
        if phase == 1:
            yield replace(index, (2, 0, item, 0) if item else (1, owner, held, 0))
        if phase == 3:
            yield replace(index, EMPTY if held else (3, owner, 0, item))
    for worker in {1, 2}-set(busy):
        for token in {1, 2, 3}-set(live):
            for index, slot in enumerate(slots):
                if slot == EMPTY:
                    yield replace(index, (1, worker, 0, token))
                    break
            else:
                if not overflow:
                    yield 7, first, second, token
        for index, slot in enumerate(slots):
            if slot[0] == 2:
                yield replace(index, (3, worker, slot[2], 0))
                break
        else:
            if overflow:
                yield 7, first, second, 0


def bfs():
    transitions = {3: stack, 4: semaphore, 5: locks, 6: timer, 7: pool}
    initial = set(seeds())
    seen, queue, edges = set(initial), deque(initial), set()
    while queue:
        s = queue.popleft()
        step = transitions.get(s[0])
        targets = set(step(*s[1:])) if step else {s}
        require(targets, ("deadlock", s))
        for t in targets:
            edges.add((s, t))
            if t not in seen:
                seen.add(t)
                queue.append(t)
    require(any(s[0] == 6 and s[-1] == -1 for s in seen), "timer race not exercised")
    require(any(s[0] == 7 and s[-1] for s in seen), "no overflow handoff")
    require(((5, (0, 0, 2), IDLE), (5, (0, 2, 0), IDLE)) in edges, "no depth restore")
    print(f"[BFS] {len(seen)} states, {len(edges)} edges", dict(sorted(Counter(s[0] for s in seen).items())))
    return initial, seen, edges


def compare_graphs(actual, expected):
    for kind, got, want in zip(("Init", "states", "edges"), actual, expected):
        for direction, diff in (("Soundness", got-want), ("Completeness", want-got)):
            require(not diff, (kind, direction, next(iter(diff), None)))
    print("[PASS] TLC vs independent BFS Soundness + Completeness for Init, states and edges")


def leap(y):
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def january(y):
    def positive(n):
        return 365*n + n//4 - n//100 + n//400
    return positive(y-1) if y > 0 else -366-positive(-y)


def iso(y, ordinal):
    dow = (january(y)+ordinal+1) % 7
    t = ordinal + (4-dow if dow else -3)
    if t < 0:
        y -= 1
        t += 365+leap(y)
    elif t >= 365+leap(y):
        t -= 365+leap(y)
        y += 1
    return y, t//7+1


def civil(day, starts):
    # toYearAndSecond followed by getDate, with time of day factored out.
    y = 1
    if day < 0:
        y = -999999999
        day -= january(y)
    cycles, day = divmod(day, 146097)
    y += 400*cycles
    for span, years in ((36524, 100), (1461, 4), (365, 1)):
        q = day//span
        if years != 4:
            q -= q >> 2
        y += years*q
        day -= span*q
    if leap(y):
        if day == 59:
            return y, 2, 29
        day -= day > 59
    for month in range(1, 13):
        if day < starts[month]:
            return y, month, day-starts[month-1]+1
    raise RuntimeError("invalid ordinal")


def offset_text(o):
    if not o:
        return "Z"
    h, rest = divmod(abs(o), 3600)
    m, s = divmod(rest, 60)
    return ("-" if o < 0 else "+")+f"{h:02}:{m:02}"+(f":{s:02}" if s else "")


def parse_offset(text):
    if text == "Z":
        return 0
    if not re.fullmatch(r"[+-][0-9]{2}:[0-9]{2}(:[0-9]{2})?", text):
        return None
    parts = list(map(int, text[1:].split(":")))
    h, m, s = (parts+[0])[:3]
    if h > (24 if text[0] == "-" else 25) or max(m, s) > 59:
        return None
    return (-1 if text[0] == "-" else 1)*(3600*h+60*m+s)


def render(day, clock, ns, offset):
    h, rest = divmod(clock, 3600)
    m, s = divmod(rest, 60)
    frac = ("."+f"{ns:09}".rstrip("0")) if ns else ""
    return f"{day.isoformat()}T{h:02}:{m:02}:{s:02}{frac}"+offset_text(offset)


def parse(text):
    match = re.fullmatch(r"([0-9]{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.(\d{1,9}))?(.+)", text)
    if not match:
        return None
    y, m, d, hour, minute, second = map(int, match.groups()[:6])
    offset = parse_offset(match[8])
    if offset is None or hour > 23 or max(minute, second) > 59:
        return None
    try:
        day = date(y, m, d)
    except ValueError:
        return None
    return day, hour*3600+minute*60+second, int((match[7] or "").ljust(9, "0")), offset


def time_tests(sources):
    constants = sources["time/constants.cj"]

    def table(name):
        return json.loads(re.search(name+r": Array<Int64> = (\[.*?\])", constants)[1])

    starts, sizes = table("DAYS_BEFORE"), table("DAYS_OF_MONTH")
    for y in range(2000, 2400):
        for m in range(1, 13):
            last = sizes[m]+(m == 2 and leap(y))
            require(last == calendar.monthrange(y, m)[1], (y, m, last))
            for d in range(1, last+1):
                day = date(y, m, d)
                ordinal = starts[m-1]+d-1+(m > 2 and leap(y))
                require(january(y)+ordinal == day.toordinal()-1, day)
                require(civil(day.toordinal()-1, starts) == (y, m, d), day)
                require(iso(y, ordinal) == day.isocalendar()[:2], day)
                require(date.fromisocalendar(*iso(y, ordinal), day.isoweekday()) == day, day)
    for y in (-999999999, -401, -400, -100, -1, 0, 1, 999999999):
        for d in (0, 1, 58, 59, 60, 363, 364+leap(y)):
            proxy = 2000+y % 400
            oracle = date(proxy, 1, 1)+timedelta(days=d)
            yy, week, _ = oracle.isocalendar()
            require(iso(y, d) == (y+yy-proxy, week), (y, d))
            require(civil(january(y)+d, starts) == (y, oracle.month, oracle.day), (y, d))
    # addMonths uses truncating division, then corrects a nonpositive remainder.
    for y, m, shift in product((1900, 1999, 2000, 2020, 2100), range(1, 13), range(-25, 26)):
        last = calendar.monthrange(y, m)[1]
        raw = m+shift
        quotient = (1 if raw >= 0 else -1)*(abs(raw)//12)
        yy, mm = y+quotient, raw-12*quotient
        if mm < 1:
            yy, mm = yy-1, mm+12
        end = sizes[mm]+(mm == 2 and leap(yy))
        ref_y, ref_m = divmod(12*y+m-1+shift, 12)
        require((yy, mm, min(last, end)) ==
                (ref_y, ref_m+1, min(last, calendar.monthrange(ref_y, ref_m+1)[1])), (y, m, shift))
    for o in range(-90001, 93602):
        expected = o if max(-89999, min(93599, o)) == o else None
        require(parse_offset(offset_text(o)) == expected, o)
    for invalid in ("+26:00", "-25:00", "+00:60", "+25:01:60", "09:00"):
        require(parse_offset(invalid) is None, invalid)
    for sample in product((date(1, 1, 1), date(2000, 2, 29), date(2021, 1, 1), date(9999, 12, 31)),
                          (0, 1, 43200, 86399), (0, 1, 120000000, 100010, 999999999),
                          (-89999, -3600, -1, 0, 1, 19800, 93599)):
        text = render(*sample)
        require(parse(text) == sample and render(*parse(text)) == text, (sample, text))
    print("[PASS] 146097 Gregorian days, signed boundaries, month shifts, offset clamp and default round trips")


def findings(sources):
    """Concrete counterexamples from the anchored source, outside the proved
    canonical domains. Suppress a diagnostic if its branch no longer matches.
    """
    dt, fmt = "time/date_time.cj", "time/format.cj"
    src = sources[dt]

    def at(file, needle):
        return PREFIX+file+":"+str(1+sources[file][:sources[file].index(needle)].count("\n"))

    check_extra = src.split("func checkExtraInfo(", 1)[1].split("if (dayOfWeek", 1)[0]
    parse_week = src.split("mut func parseISOWeek(", 1)[1].split("mut func ", 1)[0]
    for raw in ("00", "01", "53"):
        supplied = int(raw)
        expected = iso(2021, 0)[1]
        if (supplied != expected and (not supplied or supplied == expected)
                and "if (isoWeek != 0)" in check_extra
                and re.search(r"let isoWeek = parseExtraInteger\(length\)\s+this.move\(this.parseLen\)\s+return isoWeek", parse_week)):
            print("[FIND-UNSOUND]", at(dt, "if (isoWeek != 0)"),
                  f"yyyy-MM-dd WW accepts 2021-01-01 {raw} as absent, expected {expected}")
    gmt = src.split("mut func parseGMTOffset(", 1)[1].split("mut func ", 1)[0]
    for hour in range(10, 100):
        if (hour*3600 > 93599 and hour*3600 != 93600 and
                re.search(r"this.parseLen = 2\s+let zoneOffset = getInteger\(\) \* SECS_PER_HOUR \* isPositive\s+this.move\(parseLen\)\s+return zoneOffset", gmt)):
            # GMT+26 equals the sentinel MAX_OFFSET+1, use +27 instead.
            print("[FIND-UNSOUND]", at(dt, "let zoneOffset = getInteger() * SECS_PER_HOUR * isPositive"),
                  f"yyyy-MM-dd Z accepts 2020-01-01 GMT+{hour} ({hour*3600}s > 93599s) via internal TimeZone")
            break
    # yy is a two-digit parser even though DateBuffer.year emits one digit.
    example = str(2005 % 100)+"-01-01"
    if ("number(y % 100, 1)" in sources[fmt] and "n < 10 && width == 1" in sources[fmt]
            and "length < 5 && length != 2" in src and not example[:2].isdigit()):
        print("[FIND-FP]", at(dt, "parsedYear = this.getInteger()"),
              f"yy-MM-dd rejects its own 2005 output {example!r} from", at(fmt, "number(y % 100, 1)"))


# Tagged elements are (key, original index). All implementation comparisons
# project away the tag. Tests compare tags separately from key order.
def insertion(a, start=1):
    for i in range(start, len(a)):
        p = a[i]
        j = i
        while j and a[j-1][0] > p[0]:
            a[j] = a[j-1]
            j -= 1
        a[j] = p
    return a


def stable_sort(a):
    """Run extension and maybeMerge with scalar forward/backward merge.
    Galloping and the temporary allocation policy are abstracted away.
    """
    n = len(a)
    if n <= 64:
        return insertion(a)
    m, rem = n, 0
    while m >= 64:
        rem |= m & 1
        m >>= 1
    runs = []

    def merge(j):
        left, right = map(deque, runs[j:j+2])
        result = deque()
        if len(left) <= len(right):
            while left and right:
                result.append((right if left[0][0] > right[0][0] else left).popleft())
            merged = list(result)+list(left)+list(right)
        else:
            while left and right:
                result.appendleft((left if left[-1][0] > right[-1][0] else right).pop())
            merged = list(left)+list(right)+list(result)
        runs[j:j+2] = [merged]

    i = 0
    while i < n:
        j = i+1
        while j < n and a[j][0] == a[i][0]:
            j += 1
        if j < n and a[j][0] < a[i][0]:
            k = j+1
            while k < n and a[k-1][0] > a[k][0]:
                k += 1
            run = a[j:k][::-1]+a[i:j]
            j = k
        else:
            while j < n and a[j-1][0] <= a[j][0]:
                j += 1
            run = a[i:j]
        runs.append(insertion(run+a[j:i+m+rem], len(run)))
        i += len(runs[-1])
        require(len(runs) <= 3*n.bit_length()//2+8, ("stack overflow", n))
        while True:
            lengths = list(map(len, runs))
            pos = merge_at(lengths)
            if pos is None:
                break
            merge(pos)
        require(sum(lengths) == i, lengths)
    while len(runs) > 1:
        merge(len(runs)-2)
    return runs[0]


def partition(a):
    """Inclusive getPartition. Coalesce the pre/post first-equal loops while
    recording the first equality. Keep the final singleton test separate.
    """
    n = len(a)
    mid, off, end = n//2, n//4, n-1

    def compare3(i, j, k):
        require(0 <= i < j < k < n, (i, j, k, n))
        a[i], a[j], a[k] = insertion([a[i], a[j], a[k]])

    if n >= 64:
        compare3(0, off, mid)
        compare3(mid, mid+off, end)
    compare3(0, mid, end)
    pivot = a[mid][0]
    a[end], a[mid] = a[mid], a[end]
    b, e, first, count = 0, end-1, 0, 0
    while b < e:
        if a[b][0] > pivot:
            if a[e][0] > pivot:
                e -= 1
                continue
            a[b], a[e] = a[e], a[b]
            e -= 1
        if a[b][0] == pivot:
            if not count:
                first = b
            count += 1
        b += 1
    b += a[b][0] <= pivot
    a[b], a[end] = a[end], a[b]
    hi = b+1
    if count == 0 or (b-first)//count >= count:
        lo = b-1
    else:
        b, e = first, b-1
        while b < e:
            if a[e][0] == pivot:
                e -= 1
            elif a[b][0] != pivot:
                b += 1
            else:
                a[b], a[e] = a[e], a[b]
                b, e = b+1, e-1
        lo = b-(a[b][0] == pivot)
    require(-1 <= lo < hi-1 < n and all(k <= pivot for k, _ in a[:lo+1])
            and all(k == pivot for k, _ in a[lo+1:hi])
            and all(k >= pivot for k, _ in a[hi:]), ("partition", a, lo, hi, pivot))
    return lo, hi


def unstable_sort(a):
    # Exercise generic partition even on monotone arrays. Small leaves
    # use insertion. The depth-limit heapsort fallback is outside this model.
    if len(a) <= 16:
        return insertion(a)
    lo, hi = partition(a)
    return unstable_sort(a[:lo+1])+a[lo+1:hi]+unstable_sort(a[hi:])


def sort_tests():
    rng = random.Random(46)
    count = 0

    def verify(keys):
        nonlocal count
        a = [(key, i) for i, key in enumerate(keys)]
        expected = sorted(a)
        for stable, algo in ((True, stable_sort), (False, unstable_sort)):
            result = algo(a.copy())
            require(sorted(result) == expected, ("permutation", keys))
            require(all(x[0] <= y[0] for x, y in zip(result, result[1:])), ("order", keys))
            require(not stable or result == expected, ("stability", keys))
            count += 1

    for size in range(8):
        for keys in product(range(3), repeat=size):
            verify(keys)
    for size in (17, 18, 31, 32, 63, 64, 65, 127, 128, 129, 255, 512, 1025, 4097):
        for keys in (list(range(size)), [2]*size, [i % 2 for i in range(size)],
                     [rng.randrange(6) for _ in range(size)], [rng.randrange(size) for _ in range(size)]):
            verify(keys)
            verify([-x for x in keys])
    # Enumerate all order types of a 3-key input, then exhaustively
    # compare the unstable abstraction's tie choices with all legal orders.
    for keys in product(range(3), repeat=3):
        candidates = {(0, 1, 2)}
        for i in (0, 1, 0):
            nxt = set()
            for p in candidates:
                x, y = p[i:i+2]
                if keys[x] <= keys[y]:
                    nxt.add(p)
                if keys[x] >= keys[y]:
                    nxt.add(p[:i]+(y, x)+p[i+2:])
            candidates = nxt
        require(candidates == {p for p in permutations(range(3)) if
                [keys[i] for i in p] == sorted(keys)}, keys)
    print(f"[PASS] {count} tagged sort replays, stable ties and unstable admissible orders")


def main():
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdlib", type=Path, default=os.environ.get("STDLIB_ROOT", DEFAULT),
                        help="stdlib checkout root (default STDLIB_ROOT or %(default)s)")
    sources = anchors(parser.parse_args().stdlib.resolve())
    findings(sources)
    time_tests(sources)
    sort_tests()
    graph = bfs()
    for fault in range(6):
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as scratch:
            actual = tlc(fault, Path(scratch))
            if not fault:
                compare_graphs(actual, graph)
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", str(HERE / "check_spec_stdlib_time_sort_sync_smt.py")],
                   cwd=HERE, check=True, timeout=120)
    print(f"[PASS] stdlib time/sort/sync/objectpool in {time.monotonic()-start:.2f}s")


if __name__ == "__main__":
    main()
