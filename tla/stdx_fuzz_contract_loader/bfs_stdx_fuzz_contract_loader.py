#!/usr/bin/env python3
"""Finite logic models only. Run with Python 3, no checkout or native libraries required."""

import re
from collections import deque
from itertools import product
from typing import NamedTuple
from urllib.parse import quote_plus

BITS = (False, True)
WIDTHS = (1, 2, 4, 8)
MAX_I64 = (1 << 63) - 1


def check(condition, rule, context=None):
    if not condition:
        raise AssertionError(rule, context)


def negative(fault, rule, verifier, *args):
    """Corrupt one observation and require the intended positive check to fail."""
    try:
        verifier(*args)
    except AssertionError as error:
        if error.args[0] != rule:
            raise
        print(f"[NEG] {fault} detected by {rule}")
        return
    raise AssertionError(f"undetected fault: {fault}")


def bfs(initial, edges):
    queue = deque([initial])
    seen = {initial}
    transitions = 0
    while queue:
        state = queue.popleft()
        for successor in edges(state):  # Check self-loops and revisits too.
            transitions += 1
            if successor not in seen:
                seen.add(successor)
                queue.append(successor)
    return len(seen), transitions


# fuzz/native/utf8_fix.c. Read only complete units, repair a copy.
def repair(raw):
    buf = bytearray(raw)
    i = 0
    while i < len(buf):
        b = buf[i]
        ones = 8 - (b ^ 255).bit_length()
        width = 2 if ones == 1 else ones if 2 <= ones <= 4 else 1
        if i + width > len(buf):
            break
        for j in range(i + 1, i + width):
            buf[j] = (buf[j] & 63) | 128
        if width == 1:
            buf[i] &= 127
        elif width == 2:
            buf[i] = 0xC0 | (b & 31)
            if not buf[i] & 30:
                buf[i] |= 2
        elif width == 3:
            if b == 0xE0:
                buf[i+1] |= 32
            if b == 0xED:
                buf[i+1] &= 0xDF
        else:
            if b > 0xF4:
                buf[i] &= 0xFB
            if buf[i] == 0xF0 and not buf[i+1] & 48:
                buf[i+1] |= 16
            if buf[i] == 0xF4:
                buf[i+1] &= 0xCF
        i += width
    return bytes(buf[:i])


def verify_utf(raw, out):
    # Independent byte intervals and the standard strict UTF-8 decoder.
    pos = 0
    for ch in out.decode("utf-8"):
        b = raw[pos]
        width = 1 if b < 128 or b >= 248 else 2 if b < 224 else 3 if b < 240 else 4
        check(len(ch.encode()) == width, "UTF unit width", (raw, out))
        if width == 1:
            check(ord(ch) == b % 128, "UTF ASCII projection")
        pos += width
    check(pos <= len(raw), "UTF budget")
    if pos < len(raw):
        b = raw[pos]
        need = 2 if 128 <= b < 224 else 3 if 224 <= b < 240 else 4 if 240 <= b < 248 else 1
        check(need > len(raw) - pos, "maximal UTF prefix", (raw, out))


class Read(NamedTuple):
    offset: int
    remaining: int
    status: str
    value: object


def consume(data, state, op):
    offset, left = state
    kind, n, w = op
    if n < 0:
        return Read(offset, left, "invalid", None)
    if kind in ("all", "allAscii", "allUtf"):
        size = left
    elif kind == "ascii":
        size = min(n, left)
    elif kind == "utf":
        size = min(3*n, left)
    elif n > left // w:
        return Read(offset, left, "exhausted", None)
    else:
        size = n*w
    raw = data[offset:offset+size]
    if kind in ("int", "uint", "rune"):
        value = 0
        for b in reversed(raw):
            value = (value << 8) | b
        if kind == "int" and raw[-1] & 128:
            value -= 1 << (8*w)
        if kind == "rune":
            value %= 0x110000
            if 0xD800 <= value < 0xE000:
                value -= 0xD800
    elif kind == "bools":
        value = tuple(bool(b & 1) for b in raw)
    elif kind in ("ascii", "allAscii"):
        value = bytes(b & 127 for b in raw)
    elif kind in ("utf", "allUtf"):
        value = repair(raw)
        size = len(value)
    else:  # Byte slices and native array copy spans
        value = raw
    return Read(offset + size, left - size, "ok", value)


def verify_read(data, state, op, result):
    i, left = state
    k, n, w = op
    j, after, status, value = result
    check(0 <= j <= len(data) and 0 <= after <= len(data), "cursor bounds")
    check(i <= j and after <= left, "monotonicity")
    check(j + after == len(data), "conservation")
    fixed = k in ("array", "bools", "int", "uint", "rune")
    expected = "invalid" if n < 0 else "exhausted" if fixed and n*w > left else "ok"
    check(status == expected, "argument and exhaustion guards", (op, left))
    if expected != "ok":
        check(state == (j, after) and value is None, "atomic rejection")
        return
    if fixed:
        check(j-i == n*w, "exact byte count")
    raw = data[i:j]
    if k in ("int", "uint"):
        lower = -(1 << (8*w-1)) if k == "int" else 0
        check(lower <= value < lower + (1 << (8*w)), "integer range")
        check(value == int.from_bytes(raw, "little", signed=k == "int"), "little endian")
    elif k == "rune":
        check(0 <= value <= 0x10FFFF and not 0xD800 <= value <= 0xDFFF, "scalar range")
        r = int.from_bytes(raw, "little") % 0x110000
        check(value == (r % 2048 if 0xD800 <= r <= 0xDFFF else r), "rune remap")
    elif k == "bools":
        check(value == tuple(b % 2 == 1 for b in raw), "boolean parity")
    elif k in ("ascii", "allAscii"):
        check(j-i == (left if k == "allAscii" else min(n, left)), "ASCII length")
        check(value == bytes(b % 128 for b in raw), "ASCII mask")
    elif k in ("utf", "allUtf"):
        peek = left if k == "allUtf" else min(3*n, left)
        check(j-i == len(value) <= peek, "UTF byte count")
        verify_utf(data[i:i+peek], value)
    else:
        check(value == raw and (k != "all" or after == 0), "array span")


def provider():
    ops = [(k, 1, w) for k in ("int", "uint") for w in WIDTHS] + [("rune", 1, 4)]
    for n in (-1, 0, 1, 2, 3, 8, 9, MAX_I64):
        ops += [("array", n, w) for w in WIDTHS]
        ops += [(k, n, 1) for k in ("ascii", "bools")]
        if n <= MAX_I64 // 3:
            ops.append(("utf", n, 1))
    ops += [(k, 0, 1) for k in ("all", "allAscii", "allUtf")]
    tapes = {bytes(t) for n in range(5) for t in product((0, 65, 128, 224, 255), repeat=n)}
    tapes.update((bytes(range(16)), b"\xff"*16, b"\x00"*16, b"\x80"*8,
                  b"\xf0\x80\x80\x80", b"\xed\xa0\x80", b"\xf4\xbf\xbf\xbf"))
    tapes.update(x.to_bytes(4, "little") for x in
                 (0xD7FF, 0xD800, 0xDFFF, 0xE000, 0x10FFFF, 0x110000, 0x11D800))
    states = edges = 0
    outcomes = set()
    for data in sorted(tapes):
        def successors(state):
            for op in ops:
                r = consume(data, state, op)
                verify_read(data, state, op, r)
                outcomes.add((op[0], r.status))
                yield r.offset, r.remaining

        s, e = bfs((0, len(data)), successors)
        check(s == len(data)+1, "every cursor reachable")
        states += s
        edges += e
    check(all((op[0], "ok") in outcomes for op in ops) and
          {("array", "invalid"), ("array", "exhausted")} <= outcomes, "read coverage")
    for width in (1, 2):
        for t in product(range(256), repeat=width):
            raw = bytes(t)
            for kind in ("int", "uint"):
                args = (raw, (0, width), (kind, 1, width))
                verify_read(*args, consume(*args))
            probe = raw + b"\\x00\\xff"
            verify_utf(probe, repair(probe))
    print(f"[PASS] provider {len(tapes)} tapes, {states} states, {edges} edges")
    print("[PASS] all 8/16-bit signed and unsigned inputs, 65792 UTF probes")

    args = (b"\x80a", (0, 2), ("int", 1, 1))
    r = consume(*args)
    negative("overread", "cursor bounds", verify_read, *args, r._replace(offset=3))
    negative("skip debit", "conservation", verify_read, *args, r._replace(remaining=2))
    negative("unsigned cast", "integer range", verify_read, *args, r._replace(value=128))
    negative("rewind", "monotonicity", verify_read, b"ab", (1, 1), ("array", 0, 1),
             Read(0, 2, "ok", b""))
    negative("partial array on exhaustion", "atomic rejection", verify_read, b"a", (0, 1),
             ("array", 1, 2), Read(1, 0, "exhausted", None))
    negative("unmasked ASCII", "ASCII mask", verify_read, *args[:2], ("ascii", 1, 1),
             r._replace(value=b"\x80"))
    negative("drop complete unit", "maximal UTF prefix", verify_utf, b"abc", b"ab")
    negative("retain surrogate", "scalar range", verify_read, b"\0\xd8\0\0", (0, 4),
             ("rune", 1, 4), Read(4, 0, "ok", 0xD800))

    text = consume(b"abc", (0, 3), ("utf", 1, 1))
    stalled = consume(b"\xf0\x80\x80\x80", (0, 4), ("utf", 1, 1))
    check(text.value == b"abc" and stalled.offset == 0, "UTF witnesses")
    print("[FIND] consumeString(1) returns 'abc' on ASCII or stalls on a four-byte unit")


# POSIX FindFunction after any direct weak-symbol attempt has missed.
# Empty strings stand for NULL. The two named libraries have distinct handles.
class Loader(NamedTuple):
    configured: bool = False
    mode: str = "new"
    handles: tuple = ("", "")
    owned: tuple = (False, False)
    cache: tuple = ("", "")


def configure(s, env, lengths):
    if not all(0 < n <= 4096 for n in lengths):
        return s
    if env or s.configured or any(s.handles) or s.mode != "new":
        return s
    return s._replace(configured=True)


def select(s, env, apple, anchors, crypto, ssl):
    if apple and anchors:
        return s._replace(mode="main")
    if crypto and ssl:
        return s._replace(mode="dl", handles=("C", "S"), owned=(True, True))
    if not (env or s.configured) and (crypto or ssl):
        handle = "C" if crypto else "S"
        return s._replace(mode="dl", handles=(handle, handle), owned=(crypto, ssl))
    return s._replace(mode="unavailable")


def verify_backend(s, explicit):
    # Terminal destructor projection, assuming dlclose is available.
    releases = [h for h, own in zip(s.handles, s.owned) if own]
    live = set(s.handles) - {""}
    check(sorted(releases) == sorted(live), "handle ownership", s)
    check(all(s.handles) if s.mode == "dl" else not live, "backend handles", s)
    if explicit and s.mode == "dl":
        check(s.handles == ("C", "S"), "configured pair only")


def resolve(s, apple, index, exports):
    if s.cache[index]:
        return s, ()
    probes = []
    if s.mode == "main":
        probes.append("M")
    elif s.mode == "dl":
        if not apple:
            probes.append("D")  # ELF AUTO, RTLD_DEFAULT
        if not probes or probes[-1] not in exports:
            preferred, other = s.handles[index], s.handles[1-index]
            probes.append(preferred)
            if preferred not in exports and other != preferred:
                probes.append(other)
    cache = list(s.cache)
    if probes and probes[-1] in exports:
        cache[index] = probes[-1]
    return s._replace(cache=tuple(cache)), tuple(probes)


def verify_lookup(s, apple, index, exports, result):
    t, probes = result
    check(t[:4] == s[:4], "stable backend")
    check(t.cache[1-index] == s.cache[1-index], "independent symbol slots")
    if s.cache[index]:
        check(t == s and not probes, "immutable cache hit")
        return
    if s.mode == "dl":
        handles = s.handles if index == 0 else reversed(s.handles)
        order = ("" if apple else "D") + "".join(dict.fromkeys(handles))
    else:
        order = "M" if s.mode == "main" else ""
    hit = next((h for h in order if h in exports), "")
    expected = order[:order.index(hit)+1] if hit else order
    check(probes == tuple(expected), "scope and probe order", (s, probes, expected))
    check(t.cache[index] == hit, "publish only successful lookups")


def verify_publish(old, candidate, new):
    check(new == (old or candidate), "first nonzero wins")


def loader():
    exports = [set(h for h, ok in zip("CSDM", flags) if ok)
               for flags in product(BITS, repeat=4)]
    modes = set()
    states = transitions = 0
    for apple, env in product(BITS, repeat=2):
        def successors(s):
            modes.add(s.mode)
            verify_backend(s, env or s.configured)
            for lengths in product((0, 1, 4096, 4097), repeat=2):
                t = configure(s, env, lengths)
                valid = min(lengths) > 0 and max(lengths) <= 4096
                allowed = valid and not env and s == Loader()
                check(t == (Loader(configured=True) if allowed else s), "configuration freeze")
                yield t
            if s.mode == "new":
                for anchors, crypto, ssl in product(BITS, repeat=3):
                    t = select(s, env, apple, anchors, crypto, ssl)
                    available = crypto and ssl if env or s.configured else crypto or ssl
                    expected = "main" if apple and anchors else "dl" if available else "unavailable"
                    check(t.mode == expected, "once selection")
                    yield t
            else:
                for index, present in product(range(2), exports):
                    result = resolve(s, apple, index, present)
                    verify_lookup(s, apple, index, present, result)
                    yield result[0]

        count, edges = bfs(Loader(), successors)
        states += count
        transitions += edges
    check(modes == {"new", "main", "dl", "unavailable"}, "backend coverage")

    # Two callers can both have missed the initial cache read. Each attempts
    # publication once. Explore both orders, including NULL candidates.
    def publications(state):
        slot, pending = state
        for i, candidate in enumerate(pending):
            new = slot
            if candidate and slot == "":
                new = candidate
            verify_publish(slot, candidate, new)
            yield new, pending[:i] + pending[i+1:]

    races = sum(bfs(("", pair), publications)[1] for pair in product(("", "A", "B"), repeat=2))
    print(f"[PASS] loader {states} states, {transitions} edges, {races} publication edges")
    single = Loader(mode="dl", handles=("C", "C"), owned=(True, False))
    negative("close alias twice", "handle ownership", verify_backend,
             single._replace(owned=(True, True)), False)
    negative("standalone configured handle", "configured pair only", verify_backend, single, True)
    negative("overwrite cache", "first nonzero wins", verify_publish, "A", "B", "B")
    main = Loader(mode="main")
    negative("fall through main image", "scope and probe order", verify_lookup,
             main, True, 0, {"C"}, (main, ("M", "C")))
    failed = select(Loader(), False, False, False, False, False)
    check(resolve(failed, False, 0, {"D"}) == (failed, ()), "unavailable gate")
    print("[FIND] unavailable ELF AUTO backend skips the default-scope probe")


# contract/macros/generate/constructor.cj. One requires, one $pre, one
# ensures and one throws clause. Model a single unswallowed constructor exit.
def constructor(enabled, requires, before, after, raised, active, violates):
    trace = []
    snapshot = None
    if enabled:
        trace.append("requires")
        if not requires:
            return trace, "pre-failure"
        snapshot = before
        trace.append("snapshot")
    trace.append("body")
    if raised:
        if enabled:
            trace.append("dispatch")
            if violates:
                return trace, "throws-failure"
        return trace, "exception"
    if enabled:
        trace.append("exit")
        if active:
            return trace, "throws-failure"
        trace.append("ensures")
        if after != snapshot:  # example clause: field == $pre(field)
            return trace, "post-failure"
    return trace, "return"


def verify_contract(inputs, result):
    enabled, requires, before, after, raised, active, violates = inputs
    trace, outcome = result
    if not enabled:
        check(trace == ["body"], "disabled gate")
        expected = "exception" if raised else "return"
    elif not requires:
        check(trace == ["requires"], "precondition blocks body")
        expected = "pre-failure"
    else:
        check(trace[:3] == ["requires", "snapshot", "body"], "entry ordering")
        if raised:
            check(trace[3:] == ["dispatch"], "exception bypasses ensures")
            expected = "throws-failure" if violates else "exception"
        else:
            check(trace[3:] == (["exit"] if active else ["exit", "ensures"]), "exit ordering")
            expected = "throws-failure" if active else "return" if before == after else "post-failure"
    check(outcome == expected, "contract outcome", inputs)


def contracts():
    for args in product(BITS, repeat=7):
        verify_contract(args, constructor(*args))
    print("[PASS] constructor 128 gate, snapshot, exit and exception cases")
    negative("evaluate disabled snapshot", "disabled gate", verify_contract,
             (False,)*7, (["snapshot", "body"], "return"))
    inputs = (True, True, False, True, False, False, False)
    negative("snapshot after body", "contract outcome", verify_contract,
             inputs, (constructor(*inputs)[0], "return"))


# net/http/str.cj, cookie.cj and HttpHeaders.checkField (untrimmed).
def fields(raw):
    name = bool(raw) and all(bytes([b]).isalnum() or b in b"!#$%&'*+-.^_" + bytes([96]) + b"|~"
                             for b in raw)
    header = all(b == 9 or (b >= 32 and b != 127) for b in raw)
    v = raw[1:-1] if len(raw) >= 2 and raw[0] == raw[-1] == 34 else raw
    cookie = all(33 <= b < 127 and b not in (34, 44, 59, 92) for b in v)
    path = all(b < 128 and b >= 32 and b not in (127, 59) for b in raw)
    return name, header, cookie, path


def verify_fields(raw, flags):
    # Independent byte grammars including both alternatives for cookie-value.
    octets = rb"[\x21\x23-\x2b\x2d-\x3a\x3c-\x5b\x5d-\x7e]*"
    patterns = (rb"[!#$%&'*+.^_\x60|~a-zA-Z0-9-]+", rb"[\t -~\x80-\xff]*",
                octets + b'|"' + octets + b'"', rb"[\x20-\x3a\x3c-\x7e]*")
    for flag, pattern, rule in zip(flags, patterns, ("token", "field value", "cookie value", "path")):
        check(flag == bool(re.fullmatch(pattern, raw)), rule, raw)


def domain_valid(domain):
    if not domain:
        return True
    name = domain.removeprefix(b".")
    if len(name) > 255:
        return False
    for label in name.split(b"."):
        if not 1 <= len(label) <= 63 or label.startswith(b"-") or label.endswith(b"-"):
            return False
        if not all(bytes([b]).isalnum() or b == 45 for b in label):
            return False
    return True


def cookies():
    samples = {bytes([b]) for b in range(256)}
    samples.update(b'"' + bytes([b]) + b'"' for b in range(256))
    samples.update(bytes(t) for n in range(4) for t in product(b'a0;"\\, =\r\n\t\x7f\x80', repeat=n))
    for raw in sorted(samples):
        verify_fields(raw, fields(raw))
    label = rb"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
    domains = {bytes(t) for n in range(6) for t in product(b"a0.-_", repeat=n)}
    full = b".".join([b"x"*63]*4)
    domains.update((b"x"*63, b"x"*64, full, b"."+full, b"x."+full, full[:-1]+b".x"))
    for d in sorted(domains):
        grammar = re.fullmatch(rb"\.?" + label + rb"(?:\." + label + rb")*", d)
        check(domain_valid(d) == (not d or (len(d.lstrip(b".")) <= 255 and bool(grammar))),
              "domain labels", d)
    print(f"[PASS] cookie/header {len(samples)} byte strings, {len(domains)} domains")
    negative("allow semicolon in quotes", "cookie value", verify_fields,
             b'";"', (False, True, True, False))
    negative("allow line break", "field value", verify_fields, b"\n", (False, True, False, False))


# encoding/url/form.cj. Canonical key order is a quotient of HashMap iteration.
class Form(NamedTuple):
    count: int = 0
    rows: tuple = ()


def edit(form, action, key, value, limit):
    rows = dict(form.rows)
    old = rows.get(key, ())
    count = form.count
    if action == "remove":
        rows.pop(key, None)
        count -= len(old)
    elif action == "set" and old:
        rows[key] = (value,)
        count = count - len(old) + 1
    else:
        if count + 1 > limit:
            return form, "full"
        rows[key] = old + (value,)
        count += 1
    return Form(count, tuple(sorted(rows.items()))), "ok"


def verify_edit(form, action, key, value, limit, result):
    new, status = result
    rows = dict(form.rows)
    values = dict(new.rows)
    check(0 <= new.count <= limit and new.count == sum(map(len, values.values())), "item count")
    check(all(values.values()), "no empty bucket")
    if action == "set":
        rows[key] = (value,)
    elif action == "add":
        rows[key] = rows.get(key, ()) + (value,)
    else:
        rows.pop(key, None)
    if sum(map(len, rows.values())) > limit:
        check(status == "full" and form == new, "atomic form cap")
    else:
        check(status == "ok" and rows == values, "ordered per-key values")


def decode_part(raw):
    out = bytearray()
    i = 0
    while i < len(raw):
        if raw[i] == 37:  # %
            pair = raw[i+1:i+3]
            if not re.fullmatch(b"[0-9A-Fa-f]{2}", pair):
                raise ValueError("escape")
            out.append(int(pair, 16))
            i += 3
        else:
            out.append(32 if raw[i] == 43 else raw[i])
            i += 1
    return out.decode("utf-8")


def parse_form(query):
    rows = {}
    count = 0
    for segment in query.encode().split(b"&"):
        if segment:
            key, _, value = segment.partition(b"=")
            k, v = decode_part(key), decode_part(value)
            if count == 4096:
                raise OverflowError("form cap")
            rows.setdefault(k, []).append(v)
            count += 1
    return Form(count, tuple(sorted((k, tuple(v)) for k, v in rows.items())))


def encode_part(part):
    out = []
    for b in part.encode():
        if bytes([b]).isalnum() or b in b"-._~":
            out.append(chr(b))
        elif b == 32:
            out.append("+")
        else:
            out.append(f"%{b:02X}")
    return "".join(out)


def forms():
    def successors(form):
        pairs = [(k, v) for k, vs in form.rows for v in vs]
        encoded = "&".join(encode_part(k) + "=" + encode_part(v) for k, v in pairs)
        reference = "&".join(quote_plus(k) + "=" + quote_plus(v) for k, v in pairs)
        check(encoded == reference and parse_form(encoded) == form, "form round trip", encoded)
        capacity = 2*form.count + 3*sum(len(k.encode()) + len(v.encode()) for k, v in pairs)
        check(len(encoded) <= capacity, "encoding capacity")
        for action, key, value in product(("add", "set", "remove"), ("", "a&"), ("+ =", "é")):
            args = (form, action, key, value, 4)
            result = edit(*args)
            verify_edit(*args, result)
            yield result[0]

    states, edges = bfs(Form(), successors)
    full = parse_form("a&"*4096)
    check(full.count == 4096, "real form cap")
    for action, key in product(("add", "set", "remove"), ("a", "b")):
        args = (full, action, key, "1", 4096)
        verify_edit(*args, edit(*args))
    for query, error in (("a&"*4097, OverflowError), ("a=%", ValueError), ("%2", ValueError),
                         ("a=%x0", ValueError), ("a=%FF", UnicodeDecodeError)):
        try:
            parse_form(query)
        except error:
            continue
        raise AssertionError("accepted invalid form", query)
    check(parse_form("&&x=1=2&%78&=+%2B&%26=%3D&") ==
          Form(4, (("", (" +",)), ("&", ("=",)), ("x", ("1=2", "")))), "split before decode")
    print(f"[PASS] form {states} states, {edges} edges and 4096/4097 boundary")
    negative("forget replaced values", "item count", verify_edit, full, "set", "a", "1", 4096,
             (Form(4096, (("a", ("1",)),)), "ok"))
    negative("ignore full error", "atomic form cap", verify_edit, full, "add", "a", "1", 4096,
             (full, "ok"))


MEDIA = "application/x-www-form-urlencoded"


def get_form(method, headers, cache=None):
    if cache is not None:
        return cache, 0
    if method not in ("POST", "PUT", "PATCH"):
        return "query", 0
    for field in headers:
        for part in field.split(";"):
            if part.strip(" \t\r\n\v\f").lower() == MEDIA:
                return "body", 1
    return "empty", 0


def verify_route(method, match, result):
    expected = ("query", 0)
    if method in {"POST", "PUT", "PATCH"}:
        expected = ("body", 1) if match else ("empty", 0)
    check(result == expected, "form selection")
    check(get_form(method, (), result[0]) == (expected[0], 0), "cached form")


def requests():
    headers = [((), False), (("text/plain",), False), ((MEDIA,), True),
               ((MEDIA.upper()+"; charset=utf-8",), True), (("text/plain", MEDIA), True),
               (("text/plain; "+MEDIA,), True), (("text/plain; x="+MEDIA,), False)]
    methods = ("POST", "PUT", "PATCH", "GET", "DELETE", "post")
    for method, (fields, match) in product(methods, headers):
        verify_route(method, match, get_form(method, fields))
    print(f"[PASS] HTTP {len(methods)*len(headers)} first and cached form reads")
    negative("route GET to body", "form selection", verify_route, "GET", True, ("body", 1))
    check(get_form("POST", ("text/plain; "+MEDIA,)) == ("body", 1), "segment witness")
    print("[FIND] a later semicolon segment alone can select the POST body")


if __name__ == "__main__":
    provider()
    loader()
    contracts()
    cookies()
    forms()
    requests()
    print("[PASS] positive checks passed and all negative controls detected")
