"""Concrete cross-checks, using no OS clock, filesystem, or stream calls."""
from bisect import bisect_right
from datetime import date
from itertools import product
import posixpath

BEFORE = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334, 365)
MONTH = (0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def equal(got, expected, context):
    if got != expected:
        raise AssertionError(f"{context!r}: got {got!r}, expected {expected!r}")


def leap(y):
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def january(y):
    if y <= 0:
        return -366 - january(1 - y)
    n = y - 1
    return 365 * n + n // 4 - n // 100 + n // 400


def civil_day(day):
    # toYearAndSecond at midnight, followed by getDate.
    y = 1
    if day < 0:
        y = -999999999
        day -= january(y)
    cycles, d = divmod(day, 146097)
    y += cycles * 400
    for years, days in ((100, 36524), (4, 1461), (1, 365)):
        q = d // days
        if years != 4:
            q -= q >> 2
        y += years * q
        d -= days * q
    if leap(y):
        if d == 59:
            return y, 2, 29
        d -= d > 59
    m = bisect_right(BEFORE, d)
    return y, m, d - BEFORE[m - 1] + 1


def day_number(y, m, d):
    return january(y) + BEFORE[m - 1] + d - 1 + (m > 2 and leap(y))


def iso_week(y, day):
    weekday = (day + 1) % 7
    thursday = day + (4 - weekday if weekday else -3)
    if thursday < january(y):
        y -= 1
    elif thursday >= january(y + 1):
        y += 1
    return y, (thursday - january(y)) // 7 + 1, weekday or 7


def calendar():
    for day in range(146097):
        y, m, d = civil_day(day)
        ref = date.fromordinal(day + 1)
        equal((y, m, d), (ref.year, ref.month, ref.day), day)
        equal(day_number(y, m, d), day, ref)
        equal(iso_week(y, day), tuple(ref.isocalendar()), ref)
        # addYears(1) leap-day clamp must match addMonths(12).
        adjusted = d - (leap(y) and day - january(y) == 59 and not leap(y + 1))
        equal(adjusted, min(d, MONTH[m] + (m == 2 and leap(y + 1))), ref)
    for y in (-999999999, -401, -400, -100, -4, -1, 0, 999999999):
        for day in range(january(y), january(y + 1)):
            equal(day_number(*civil_day(day)), day, (y, day))
            base = (y - 1) % 400 + 1
            ref = date.fromordinal(day - january(y) + january(base) + 1)
            iy, w, wd = ref.isocalendar()
            equal(iso_week(y, day), (iy + y - base, w, wd), (y, day))
    print("[PASS] all 146097 Gregorian cycle days, ISO triples, signed years and endpoints")


# path.cj and utils.cj operate on byte positions, including UTF-8.
# Mirror the in-place write index and backward scan, independently of
# the SMT component stack and Python's lexical normpath.
def windows_root(raw):
    # Both Windows separators have been folded to "/" without changing
    # byte offsets. Model ordinary drive, single-root and UNC server/share
    # forms. Device prefixes and redundant UNC leaders are outside this set.
    if raw[:1].isalpha() and raw[1:2] == b":":
        return 3 if raw[2:3] == b"/" else 2
    if raw.startswith(b"//"):
        if raw.startswith((b"///", b"//?/", b"//./")):
            raise ValueError("outside ordinary UNC domain")
        separators = 0
        for i in range(2, len(raw)):
            if raw[i] == 47 and raw[i - 1] != 47:
                separators += 1
                if separators == 2:
                    return i + 1
        return len(raw)
    return int(raw.startswith(b"/"))


def normalize(raw, windows=False):
    if windows:
        raw = raw.replace(b"\\", b"/")
    root = windows_root(raw) if windows else int(raw.startswith(b"/"))
    out = bytearray(len(raw))
    out[:root] = raw[:root]
    i = root
    for part in raw[root:].split(b"/"):
        if part in (b"", b"."):
            continue
        if part == b"..":
            if i == root:
                if root and out[root - 1] == 47:
                    continue
            else:
                prev = i - 1
                while prev >= root and out[prev] != 47:
                    prev -= 1
                if i != prev + 3 or out[prev + 1:i] != b"..":
                    i = max(prev, root)
                    continue
        if i != root:
            out[i] = 47
            i += 1
        for c in part:
            out[i] = c
            i += 1
    result = bytes(out[:i]) or b"."
    if windows:
        result = result.replace(b"/", b"\\")
        if b"\\??\\" in result:
            raise ValueError("Windows special prefix")
        if root != len(raw):
            drive = not root and result[:1].isalpha() and result[1:2] == b":"
            colon = raw.find(b":")
            middle = colon > 1 and b"/" in raw[:colon]
            if drive or (middle and result.find(b":") == 1):
                return b".\\" + result
    return result


def join(left, right):
    if not left or right.startswith(b"/") or b"\0" in left or b"\0" in right:
        raise ValueError("invalid join")
    return left + (b"" if left.endswith(b"/") else b"/") + right


def split(raw):
    root = int(raw.startswith(b"/"))
    end = len(raw)
    while end > root and raw[end - 1] == 47:
        end -= 1
    start = end
    while start > root and raw[start - 1] != 47:
        start -= 1
    name = raw[start:end]
    while start > root and raw[start - 1] == 47:
        start -= 1
    return raw[:start], name


def paths():
    names = (b"", b".", b"..", b"a", b".env", b"a.b.c", b"b.", "目录".encode())
    count = 0
    for fields in product(names, repeat=4):
        for prefix in (b"", b"/"):
            raw = prefix + b"/".join(fields)
            normal = normalize(raw)
            # std.fs folds even exactly two leading slashes to one.
            ref = posixpath.normpath(raw)
            if ref.startswith(b"//"):
                ref = ref[1:]
            equal(normal, ref, raw)
            equal(normalize(normal), normal, raw)
            equal(normal.startswith(b"/"), raw.startswith(b"/"), raw)
            parent, name = split(raw)
            if name:
                equal(normalize(join(parent or b".", name)), normal, raw)
            dot = name.rfind(b".")
            stem, ext = (name[:dot], name[dot + 1:]) if dot >= 0 else (name, b"")
            equal(stem + (b"." if dot >= 0 else b"") + ext, name, raw)
            equal(b"." in ext, False, raw)
            equal(normalize(join(raw, b"")), normal, raw)
            equal(normalize(join(raw, b"child/..")), normal, raw)
            equal(split(join(raw, b"child")), (raw.rstrip(b"/") or b"/", b"child"), raw)
            count += 1

    # There is no Path.relativeTo API. Construct a relative operand by
    # removing the common prefix, then check isRelative and join's inverse.
    dirs = [parts for n in range(4) for parts in product((b"a", b"b", b".env"), repeat=n)]
    for left, right in product(dirs, repeat=2):
        k = 0
        while k < min(len(left), len(right)) and left[k] == right[k]:
            k += 1
        rel = b"/".join((b"..",) * (len(left) - k) + right[k:]) or b"."
        equal(rel.startswith(b"/"), False, rel)
        for prefix in (b"", b"/"):
            base = prefix + b"/".join(left) or b"."
            goal = prefix + b"/".join(right) or b"."
            equal(normalize(join(base, rel)), goal, (base, rel))
    for invalid in (b"/a", b"//", b"a\0b"):
        try:
            join(b"dir", invalid)
        except ValueError:
            continue
        raise AssertionError(invalid)
    equal(normalize(b""), b".", "empty")
    print(f"[PASS] {count} POSIX paths and {2*len(dirs)**2} relative join round trips")


def windows_paths():
    roots = (b"", b"C:", b"C:/", b"\\", b"//host/share/", b"\\\\host\\\\share\\")
    count = 0
    for root in roots:
        for parts in product((b"a", b".", b"..", b"b.txt", b".env"), repeat=4):
            raw = root + b"/".join(parts)
            norm = normalize(raw, True)
            equal(normalize(norm, True), norm, raw)
            equal(norm.startswith(root.replace(b"/", b"\\")), True, raw)
            count += 1
    for raw, expected in (
        (b"//host/share/../../a", b"\\\\host\\share\\a"),
        (b"C:../a/../..", b"C:..\\.."),
        (b"C:\\a/../../b", b"C:\\b"),
        (b"a/../C:/b", b".\\C:\\b"),
    ):
        equal(normalize(raw, True), expected, raw)
        equal(normalize(expected, True), expected, raw)
    print(f"[PASS] {count} Windows paths with ordinary names and stable roots")

    # Path accepts this as a lexical string. No statement about whether
    # Windows would allow the name in a filesystem operation.
    raw = b"/./:x"
    first = normalize(raw, True)
    second = normalize(first, True)
    if first != second:
        print(f"[FIND] stdlib/libs/std/fs/path.cj:397 Windows lexical normalization "
              f"{raw!r} -> {first!r} -> {second!r}. The colon at byte 1 after a "
              "root slash triggers the relative prefix at line 398.")
