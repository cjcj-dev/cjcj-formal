#!/usr/bin/env python3
"""Finite, deterministic models. No checkout, native engine or source parser required."""

from collections import deque
from itertools import product


class Violation(Exception):
    def __init__(self, name, witness):
        self.name = name
        super().__init__(f"{name} at {witness!r}")


def require(ok, name, witness):
    if not ok:
        raise Violation(name, witness)


def reject(name, test):
    """An unrelated failure or a surviving mutation must fail the suite."""
    try:
        test()
    except Violation as error:
        if error.name != name:
            raise
        print(f"[PASS] negative control detected {error}")
        return
    raise RuntimeError(f"undetected mutation for {name}")


def words(alphabet, limit):
    for size in range(limit + 1):
        yield from product(alphabet, repeat=size)


# A tag is immutable even when its key moves. Normalize descending by negation.
def check_sort(src, out, lo, hi, stable=True):
    witness = src, out, lo, hi
    require(out[:lo] == src[:lo] and out[hi:] == src[hi:], "frame", witness)
    # Unique tags make set equality plus equal length a multiset check.
    require(len(out) == len(src) and set(out) == set(src), "permutation", witness)
    for i in range(lo + 1, hi):
        (a, x), (b, y) = out[i - 1], out[i]
        require(a <= b, "order", witness)
        require(not stable or a != b or x < y, "stability", witness)


def extend_run(src, lo, hi, lower_bound=False):
    """getSequenceLength, then binaryInsertionSort, using exclusive hi."""
    a = src.copy()
    if hi - lo < 2:
        return a
    split = lo + 1
    while split < hi and a[split][0] == a[lo][0]:
        split += 1
    if split == hi:
        return a
    stop = split + 1
    if a[lo][0] > a[split][0]:
        while stop < hi and a[stop - 1][0] > a[stop][0]:
            stop += 1
        # Reverse only the strictly descending tail, then rotate the equal prefix.
        a[lo:stop] = a[split:stop][::-1] + a[lo:split]
    else:
        while stop < hi and a[stop - 1][0] <= a[stop][0]:
            stop += 1
    for i in range(stop, hi):
        point = a[i]
        left, right = lo, i
        while left < right:
            mid = left + (right - left) // 2
            require(lo <= mid < i, "probe bounds", (lo, i, mid))
            if point[0] < a[mid][0] or (lower_bound and point[0] == a[mid][0]):
                right = mid
            else:
                left = mid + 1
        a[left:i + 1] = [point] + a[left:i]
    return a


def merge(left, right, backward):
    """One logical move at a time, including the bulk-copy tails."""
    step = -1 if backward else 1
    i, j = (len(left) - 1, len(right) - 1) if backward else (0, 0)
    result = []
    while len(result) < len(left) + len(right):
        if not 0 <= i < len(left):
            take_left = False
        elif not 0 <= j < len(right):
            take_left = True
        else:
            greater = left[i][0] > right[j][0]
            take_left = greater if backward else not greater
        if take_left:
            require(0 <= i < len(left), "left buffer", i)
            result.append(left[i])
            i += step
        else:
            require(0 <= j < len(right), "right buffer", j)
            result.append(right[j])
            j += step
    return result[::step]


def heap_sort(src, lo, hi):
    """The unstable introSort depth fallback. Heap indices are relative to lo."""
    a = src.copy()

    def sift(root, size):
        while 2 * root + 1 < size:
            child = 2 * root + 1
            require(0 <= root < child < size <= hi - lo, "heap bounds", (root, child, size))
            if child + 1 < size and a[lo + child][0] < a[lo + child + 1][0]:
                child += 1
            if a[lo + root][0] >= a[lo + child][0]:
                break
            a[lo + root], a[lo + child] = a[lo + child], a[lo + root]
            root = child

    for i in reversed(range((hi - lo) // 2)):
        sift(i, hi - lo)
    for end in range(hi - 1, lo, -1):
        a[lo], a[end] = a[end], a[lo]
        sift(0, end - lo)
    return a


def collapse(stack):
    # maybeMerge tests both the top triple and the next one down.
    a = list(stack)
    while len(a) > 1:
        i = len(a) - 2
        if ((i > 0 and a[i - 1] <= a[i] + a[i + 1]) or
                (i > 1 and a[i - 2] <= a[i - 1] + a[i])):
            if a[i - 1] < a[i + 1]:
                i -= 1
        elif a[i] > a[i + 1]:
            break
        a[i:i + 2] = [a[i] + a[i + 1]]
    return tuple(a)


def stack_bfs(limit):
    # Overapproximate the run generator with every positive run length.
    queue = deque([()])
    seen = {()}
    while queue:
        stack = queue.popleft()
        used = sum(stack)
        for size in range(1, limit - used + 1):
            pushed = stack + (size,)
            total = used + size
            require(len(pushed) <= total.bit_length() * 3 // 2 + 8, "stack bound", pushed)
            after = collapse(pushed)
            require(sum(after) == total and min(after) > 0, "run lengths", pushed)
            if after in seen:
                continue
            require(all(x > y for x, y in zip(after, after[1:])), "run order", after)
            require(all(x > y + z for x, y, z in zip(after, after[1:], after[2:])),
                    "run triples", after)
            seen.add(after)
            queue.append(after)
    return len(seen)


def check_sorts():
    slices = merges = 0
    for keys in words((-1, 0, 1), 6):
        n = len(keys)
        for sign in (1, -1):
            a = [(sign * k, i) for i, k in enumerate(keys)]
            for lo in range(n + 1):
                for hi in range(lo, n + 1):
                    check_sort(a, extend_run(a, lo, hi), lo, hi)
                    check_sort(a, heap_sort(a, lo, hi), lo, hi, stable=False)
                    slices += 1
            for mid in range(1, n):
                left = extend_run(a, 0, mid)[:mid]
                right = extend_run(a, mid, n)[mid:]
                for backward in (False, True):
                    check_sort(a, merge(left, right, backward), 0, n)
                    merges += 1
    for n in (7, 8, 9, 15, 16, 17, 63, 64, 65, 127, 128, 129):
        for keys in (range(n), reversed(range(n)), [1] * n, [i % 3 for i in range(n)]):
            a = [(v, i) for i, v in enumerate(keys)]
            check_sort(a, extend_run(a, 0, n), 0, n)
            check_sort(a, heap_sort(a, 0, n), 0, n, stable=False)
    print(f"[PASS] sort {slices} slices, {merges} merges, {stack_bfs(72)} run stacks")


# Utf8CaseBuffer.pushCodePoint has a scalar precondition. Expose it explicitly.
def scalar(cp):
    return 0 <= cp <= 0x10FFFF and not 0xD800 <= cp <= 0xDFFF


def encode(cp):
    if not scalar(cp):
        return None
    if cp <= 0x7F:
        return bytes((cp,))
    last = 0x80 | (cp & 63)
    if cp <= 0x7FF:
        return bytes((0xC0 | cp >> 6, last))
    third = 0x80 | ((cp >> 6) & 63)
    if cp <= 0xFFFF:
        return bytes((0xE0 | cp >> 12, third, last))
    return bytes((0xF0 | cp >> 18, 0x80 | ((cp >> 12) & 63), third, last))


def decode(data, i=0, omit=None):
    """Rune.fromUtf8 at a byte index. None abstracts an invalid argument."""
    if not 0 <= i < len(data):
        return None
    lead = data[i]
    if lead < 128:
        return lead, 1
    if not 0xC0 <= lead < 0xF8:
        return None
    width = 2 if lead < 0xE0 else 3 if lead < 0xF0 else 4
    if i + width > len(data):
        return None
    b = data[i + 1]
    if omit != "shortest" and (lead < 0xC2 or lead == 0xE0 and b < 0xA0
                               or lead == 0xF0 and b < 0x90):
        return None
    if omit != "surrogate" and lead == 0xED and b >= 0xA0:
        return None
    if lead > 0xF4 or lead == 0xF4 and b > 0x8F:
        return None
    cp = lead & (0x7F >> width)
    for j in range(i + 1, i + width):
        if data[j] & 0xC0 != 0x80:
            return None
        cp = (cp << 6) | (data[j] & 63)
    return cp, width


def check_decode(data, omit=None):
    # Independent validity criterion: canonical re-encoding of the first scalar.
    result = decode(data, omit=omit)
    if result is not None:
        cp, width = result
        require(scalar(cp), "scalar", data)
        require(encode(cp) == data[:width], "canonical UTF-8", data)
    else:
        # All legal first sequences must be accepted, even with trailing bytes.
        for width in range(1, min(4, len(data)) + 1):
            cp = data[0] % (128 if width == 1 else 2 ** (7 - width))
            for b in data[1:width]:
                cp = cp * 64 + b % 64
            require(encode(cp) != data[:width], "false rejection", data)


def check_utf8():
    count = 0
    for cp in range(0x110000):
        data = encode(cp)
        if 0xD800 <= cp <= 0xDFFF:
            require(data is None, "surrogate encoding", cp)
            continue
        width = 1 + (cp >= 128) + (cp >= 2048) + (cp >= 65536)
        require(data is not None and len(data) == width and decode(data) == (cp, width),
                "round trip", cp)
        count += 1
    for cp in (-1, 0x110000, 0xFFFFFFFF):
        require(encode(cp) is None, "invalid scalar", cp)
    for cp, raw in ((0, b"\0"), (0x80, b"\xc2\x80"), (0x800, b"\xe0\xa0\x80"),
                    (0xD7FF, b"\xed\x9f\xbf"), (0xE000, b"\xee\x80\x80"),
                    (0x10000, b"\xf0\x90\x80\x80"), (0x10FFFF, b"\xf4\x8f\xbf\xbf")):
        require(encode(cp) == raw, "encoding boundary", cp)
        require(decode(b"x" + raw + b"y", 1) == (cp, len(raw)), "offset", cp)
        for i in range(1, len(raw)):
            require(decode(raw, i) is None and decode(raw[:i]) is None, "partial", raw)
    for i in (-1, 1, 2):
        require(decode(b"a", i) is None, "index", i)
    check_decode(b"")
    edges = (0x00, 0x7F, 0x80, 0x8F, 0x90, 0x9F, 0xA0, 0xBF, 0xC0, 0xFF)
    probes = 1
    for lead in range(256):
        for tail in words(edges, 3):
            check_decode(bytes((lead,) + tail))
            probes += 1
    print(f"[PASS] UTF-8 {count} scalar round trips, {probes} byte probes")


# Projections of unicode_extension.cj tables. Only the whitespace table is
# complete. Query the other projections on the sample alphabet below.
SPACE = ((9, 13), (32, 32), (0x85, 0x85), (0xA0, 0xA0), (0x1680, 0x1680),
         (0x2000, 0x200A), (0x2028, 0x2028), (0x2029, 0x2029),
         (0x202F, 0x202F), (0x205F, 0x205F), (0x3000, 0x3000))
LOWER = ((97, 122), (0xDF, 0xF6), (0x101, 0x101), (0x131, 0x131),
         (0x1C6, 0x1C6), (0x3AC, 0x3CE), (0x10428, 0x1044F))
UPPER = ((65, 90), (0xC0, 0xD6), (0x100, 0x100), (0x130, 0x130),
         (0x1C4, 0x1C4), (0x391, 0x3A1), (0x3A3, 0x3AB), (0x10400, 0x10427))
TITLE = ((0x1C5, 0x1C5),)
OTHER = ((0xAA, 0xAA), (0x4E00, 0x9FFC))
NUMBER = ((48, 57), (0xB2, 0xB3), (0x660, 0x669), (0x2160, 0x2182))


def lookup(table, cp, exclusive=False):
    left, right = 0, len(table)
    while left < right:
        mid = (left + right) // 2
        start, end, *_ = table[mid]
        if cp < start:
            right = mid
        elif cp > end or (exclusive and cp == end):
            left = mid + 1
        else:
            return table[mid]
    return None


def classify(cp):
    lower, upper, title = (bool(lookup(t, cp)) for t in (LOWER, UPPER, TITLE))
    return (lower or upper or title or bool(lookup(OTHER, cp)), bool(lookup(NUMBER, cp)),
            lower or cp == 0xAA, upper or 0x2160 <= cp <= 0x216F,
            title, bool(lookup(SPACE, cp)))


# Offsets are in upper, lower, title order. None means SPECIAL_UNICODE.
CASES = (
    (65, 90, 0, 32, 0), (97, 122, -32, 0, -32),
    (0xDF, 0xDF, None, None, None), (0x100, 0x12F, "pair", "pair", "pair"),
    (0x130, 0x130, 0, None, 0), (0x131, 0x131, -232, 0, -232),
    (0x1C4, 0x1C4, 0, 2, 1), (0x1C5, 0x1C5, -1, 1, 0), (0x1C6, 0x1C6, -2, 0, -1),
    (0x3A3, 0x3AB, 0, 32, 0), (0x3C2, 0x3C2, -31, 0, -31),
    (0x3C3, 0x3CB, -32, 0, -32), (0x10400, 0x10427, 0, 40, 0),
    (0x10428, 0x1044F, -40, 0, -40),
)
SPECIAL = {0xDF: ("SS", "ß", "Ss"), 0x130: ("İ", "i\u0307", "İ")}


def change(ch, mode, full=False, locale="Other"):
    cp = ord(ch)
    row = lookup(CASES, cp)
    if row is None:
        return ch
    delta = row[2 + "ULT".index(mode)]
    turkic = locale in ("TR", "AZ")
    if delta == "pair":
        return chr(row[0] + ((cp - row[0]) & ~1) + (mode == "L"))
    if delta is None:
        if full and turkic and ch == "İ" and mode == "L":
            return "i"
        return SPECIAL[cp]["ULT".index(mode)] if full else ch
    if turkic and ch == "I" and mode == "L":
        return "ı"
    if turkic and ch == "i" and mode != "L":
        return "İ"
    return chr(cp + delta) if 0 <= cp + delta <= 0x10FFFF else ch


def lower_sigma(s):
    # On this alphabet the only case-ignorable character is combining acute.
    def neighbor(i, step):
        i += step
        while 0 <= i < len(s) and s[i] == "\u0301":
            i += step
        return 0 <= i < len(s) and any(classify(ord(s[i]))[2:5])

    return "".join("ς" if ch == "Σ" and neighbor(i, -1) and not neighbor(i, 1)
                   else change(ch, "L", full=True) for i, ch in enumerate(s))


def check_unicode():
    for table in (LOWER, UPPER, TITLE, OTHER, NUMBER, SPACE, CASES):
        require(all(a[1] < b[0] for a, b in zip(table, table[1:])), "table order", table)
        for start, end, *_ in table:
            for cp in (start - 1, start, end, end + 1):
                expected = next((r for r in table if r[0] <= cp <= r[1]), None)
                require(lookup(table, cp) == expected, "range search", cp)
    for cp in range(128):
        a, b = 97 <= cp <= 122, 65 <= cp <= 90
        require(classify(cp) == (a or b, 48 <= cp <= 57, a, b, False, cp in b" \t\n\v\f\r"),
                "ASCII class", cp)
        for mode in "ULT":
            want = cp + 32 * b if mode == "L" else cp - 32 * a
            require(ord(change(chr(cp), mode)) == want, "ASCII case", cp)
    for ch, expected in (("ª", "Ll"), ("ß", "Ll"), ("Σ", "Lu"), ("ǅ", "Lt"),
                         ("中", "L"), ("²", "N"), ("٣", "N"), ("Ⅰ", "Nu"),
                         ("\U00010428", "Ll"), ("\u00a0", "W"), ("\u3000", "W"),
                         ("\u200b", ""), ("\ufeff", ""), ("🙂", "")):
        require(classify(ord(ch)) == tuple(k in expected for k in "LNlutW"), "class", ch)
    for ch in map(chr, range(0x100, 0x130)):
        require(ord(change(ch, "U")) == ord(ch) & ~1 and
                ord(change(ch, "L")) == ord(ch) | 1, "alternating pair", ch)
    for ch, expected in (("ß", "ßßß"), ("İ", "İİİ"), ("ı", "IıI"), ("ǅ", "Ǆǆǅ"),
                         ("ς", "ΣςΣ"), ("Σ", "ΣσΣ"), ("𐐨", "𐐀𐐨𐐀"), ("🙂", "🙂🙂🙂")):
        require("".join(change(ch, m) for m in "ULT") == expected, "Rune case", ch)
    for ch, mode, want in (("ß", "U", "SS"), ("ß", "T", "Ss"), ("İ", "L", "i\u0307")):
        require(change(ch, mode, True) == want, "expansion", ch)
    for loc in ("TR", "AZ"):
        require(change("i", "U", locale=loc) == "İ" and change("I", "L", locale=loc) == "ı",
                "Turkic I", loc)
        require(change("İ", "L", False, loc) == "İ" and change("İ", "L", True, loc) == "i",
                "dotted I distinction", loc)
    for s, want in (("Σ", "σ"), ("AΣ", "aς"), ("AΣB", "aσb"),
                    ("A\u0301Σ\u0301!", "a\u0301ς\u0301!"), ("AΣ\u0301B", "aσ\u0301b")):
        require(lower_sigma(s) == want, "final sigma", s)
    print("[PASS] range endpoints, ASCII, selected Rune classes and case mappings")
    print("[FIND] TR/AZ lower of U+0130 differs for Rune and String")


UNSET = (-1, -1)


def next_offset(data, span, utf, native=False, fault=None):
    start, end = span
    if start != end or fault == "stall":
        return end
    if native and end == len(data):
        return None  # PCRE2_UNSET at exhaustion
    pos = end + 1
    if utf and fault != "byte":
        while pos < len(data) and data[pos] & 0xC0 == 0x80:
            pos += 1
    return pos


def check_advance(data, boundaries, offset, span, utf, fault=None):
    start, end = span
    pos = next_offset(data, span, utf, fault=fault)
    require(offset <= start <= end and offset < pos <= len(data) + 1,
            "matcher progress", (offset, span, pos))
    expected = end if start < end else boundaries[boundaries.index(end) + 1]
    require(pos == expected, "next boundary", (data, span, pos))
    native = next_offset(data, span, utf, native=True)
    require(native == (None if pos > len(data) else pos), "batch agreement", (native, pos))
    return pos


def materialize(pairs, truncate=False):
    # rc is one past the last participating pair. Internal holes remain.
    rc = len(pairs)
    while rc > 1 and pairs[rc - 1] == UNSET:
        rc -= 1
    flat = tuple(x for pair in pairs[:rc] for x in pair)
    copied = flat[:128]
    if rc > 64 and not truncate:
        copied = flat  # second, deterministic call with rc slots
    return tuple(zip(copied[::2], copied[1::2]))


def position(groups, i, enabled):
    if i == 0:
        return groups[0]
    if enabled and 0 < i < len(groups):
        return groups[i]
    return None  # invalid index or captures disabled


def check_groups(pairs, boundaries, truncate=False):
    groups = materialize(pairs, truncate)
    rc = max(i for i, pair in enumerate(pairs) if pair != UNSET) + 1
    require(len(groups) == rc, "capture count", (rc, len(groups)))
    start, end = groups[0]
    require(start in boundaries and end in boundaries and start <= end, "whole span", groups)
    for i, pair in enumerate(groups):
        if pair != UNSET:
            x, y = pair
            require(start <= x <= y <= end and x in boundaries and y in boundaries,
                    "capture bounds", pair)
        require(position(groups, i, True) == pairs[i], "capture copy", (i, pair))
        require(position(groups, i, False) == (pairs[0] if i == 0 else None),
                "disabled capture", i)
    for i in (-1, rc):
        require(position(groups, i, True) is None, "group index", i)


def matcher_bfs():
    # Abstract the engine by every legal whole span at/after the cursor.
    # Captures do not affect the next search, so merge states by cursor.
    states = edges = 0
    for text in words((0x61, 0xE9, 0x4E2D, 0x1F642), 4):
        data = b"".join(map(encode, text))
        ends = [0]
        for cp in text:
            ends.append(ends[-1] + len(encode(cp)))
        for utf in (False, True):
            boundaries = (ends if utf else list(range(len(data) + 1))) + [len(data) + 1]
            legal = boundaries[:-1]
            queue = deque([0])
            seen = {0}
            while queue:
                offset = queue.popleft()
                states += 1
                if offset > len(data):
                    continue
                # A miss ends the consumer. Every success must lower this rank.
                rank = len(data) + 1 - offset
                for start in legal:
                    if start < offset:
                        continue
                    for end in legal:
                        if end < start:
                            continue
                        span = start, end
                        pos = check_advance(data, boundaries, offset, span, utf)
                        require(len(data) + 1 - pos < rank, "rank", (offset, span))
                        if pos not in seen:
                            seen.add(pos)
                            queue.append(pos)
                        edges += 1
                        # Test copying only once per span, independently of offset.
                        if start == offset:
                            check_groups((span, UNSET, span), legal)
                            check_groups((span, span, UNSET), legal)
                            check_groups((span, UNSET, UNSET), legal)
                            for mid in legal:
                                if start <= mid <= end:
                                    check_groups((span, (start, mid), (mid, end)), legal)
            require(seen == set(boundaries), "reachable cursors", (data, seen))
    for rc in (1, 2, 63, 64, 65, 128):
        check_groups(((0, 1),) * rc, [0, 1])
    print(f"[PASS] matcher {states} states, {edges} successful edges, capture vectors through 128 pairs")


def word_byte(b):
    return ((b | 32) - 97) % 256 <= 25 or (b - 48) % 256 <= 9 or b == 95


def scanner(data, cursor, prefix, repeat=None, dot=False):
    """BytePattern.next for valid parsed patterns in normal byte mode."""
    while cursor < len(data):
        start = cursor
        cursor += 1
        if not prefix:
            if not word_byte(data[start]):
                continue
            while cursor < len(data) and word_byte(data[cursor]):
                cursor += 1
            return start, cursor
        end = start + len(prefix)
        if data[start:end] != prefix:
            continue
        if dot:
            if end == len(data) or data[end] == 10:
                continue
            end += 1
        while end < len(data) and data[end] == repeat:
            end += 1
        return start, end
    return None


def byte_language(chunk, prefix, repeat=None, dot=False):
    """Membership of a nonempty substring, independent of the scan loop."""
    if not prefix:
        return all(map(word_byte, chunk))
    if dot:
        return chunk[:-1] == prefix and chunk[-1] != 10
    if repeat is None:
        return chunk == prefix
    return chunk.startswith(prefix) and all(b == repeat for b in chunk[len(prefix):])


def check_scanner():
    for b in range(256):
        require(word_byte(b) == (65 <= b <= 90 or 97 <= b <= 122 or 48 <= b <= 57 or b == 95),
                "word class", b)
    cases = 0
    for raw in words(b"ab_\n", 5):
        data = bytes(raw)
        for pattern in ((b"",), (b"ab",), (b"a", 97), (b"a", 98), (b"aa", None, True)):
            # Earliest start, then longest match. Include the exhausted search.
            candidates = [(i, j) for i in range(len(data)) for j in range(len(data), i, -1)
                          if byte_language(data[i:j], *pattern)]
            offset = count = 0
            while True:
                span = scanner(data, offset, *pattern)
                want = next((p for p in candidates if p[0] >= offset), None)
                require(span == want, "leftmost greedy scan", (data, pattern, offset, span, want))
                if span is None:
                    break
                start, end = span
                require(offset <= start < end <= len(data), "scanner progress", span)
                offset = end
                count += 1
            if pattern == (b"a", 98):
                require(count == sum(b == 97 for b in data), "count shortcut", data)
            cases += 1
    print(f"[PASS] {cases} nonempty byte scanner runs")

    # Matcher.setRegion(0,1) on "ba" with pattern "a", a non-full region.
    data, begin, end = b"ba", 0, 1
    found = scanner(data, begin, b"a")
    accepted = found is not None and begin <= found[0] and found[1] <= end
    cursor, count = begin, 0
    while cursor <= end:
        span = scanner(data, cursor, b"a")
        if span is None:
            break
        count += 1
        cursor = span[1]
    require(not accepted and count == 1, "region witness", (found, count))
    print("[FIND] region [0,1) on 'ba' with /a/ gives find=None and allCount=1")


def negative_controls():
    a = [(1, 0), (2, 1), (1, 2)]
    reject("stability", lambda: check_sort(a, extend_run(a, 0, 3, lower_bound=True), 0, 3))
    reject("permutation", lambda: check_sort(a, [a[0], a[0], a[1]], 0, 3))
    reject("order", lambda: check_sort(a, a, 0, 3))
    reject("frame", lambda: check_sort(a, a[::-1], 1, 2))
    reject("canonical UTF-8", lambda: check_decode(b"\xc0\x80", "shortest"))
    reject("scalar", lambda: check_decode(b"\xed\xa0\x80", "surrogate"))
    reject("range endpoint", lambda: require(lookup(SPACE, 13, exclusive=True),
                                            "range endpoint", 13))
    reject("matcher progress", lambda: check_advance(b"", [0, 1], 0, (0, 0), True, "stall"))
    reject("next boundary", lambda: check_advance(b"\xc3\xa9", [0, 2, 3], 0, (0, 0), True, "byte"))
    reject("capture bounds", lambda: check_groups(((0, 1), (-1, 1)), [0, 1]))
    reject("capture count", lambda: check_groups(((0, 1),) * 65, [0, 1], truncate=True))


if __name__ == "__main__":
    check_sorts()
    check_utf8()
    check_unicode()
    matcher_bfs()
    check_scanner()
    negative_controls()
    print("[PASS] stdlib_regex_sort")
