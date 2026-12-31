#!/usr/bin/env python3
"""Bidirectional refinement of protocol relations. See README for bounds."""

import sys

sys.dont_write_bytecode = True
import re
import z3 as z
from z3 import And, Or, Not, If, Int, Ints, Bool, Bools, BitVec, Extract
from source_checks import sources, options, required, codebook, token_chars, BCHARS

MAX = 2**31 - 1
I64 = 2**63 - 1
TIMEOUT = 15000


def within(x, lo, hi):
    return And(x >= lo, x <= hi)


def one(x, values):
    return Or(*[x == v for v in values])


def proof(name, domain, impl, spec, mutant, missing=False):
    """Look for an extra and a missing (input, result) pair independently."""

    def check(pred, expected, kind):
        solver = z.Solver()
        solver.set(timeout=TIMEOUT)
        solver.add(domain, pred)
        status = solver.check()
        if status != expected:
            detail = solver.model() if status == z.sat else solver.reason_unknown()
            raise RuntimeError(f"{name} {kind}: {status}, expected {expected}: {detail}")

    check(And(impl, spec), z.sat, "non-vacuity")
    check(And(impl, Not(spec)), z.unsat, "Soundness")
    check(And(spec, Not(impl)), z.unsat, "Completeness")
    diff = And(spec, Not(mutant)) if missing else And(mutant, Not(spec))
    check(diff, z.sat, "undetected mutant")
    print(
        f"[SMT] {name}: Soundness UNSAT, Completeness UNSAT,"
        f" {'missing' if missing else 'extra'} control SAT"
    )


def http2():
    # Orientation-free lifecycle as two endpoint permissions vs transition table.
    s, side, op, out = Ints("phase side action next_phase")
    domain = And(within(s, 0, 6), within(side, 0, 1), within(op, 1, 6))
    reserved = s == side + 1
    mine = s == 4 + side
    theirs = s == 5 - side
    can_data = Or(s == 3, theirs)
    head = one(op, (2, 3))
    fin = one(op, (3, 5))
    eligible = Or(
        And(op == 1, s == 0),
        And(op == 6, within(s, 1, 5)),
        And(head, Or(s == 0, reserved, can_data)),
        And(one(op, (4, 5)), can_data),
    )
    nxt = If(
        op == 1,
        side + 1,
        If(op == 6, 6, If(Or(theirs, reserved), If(fin, 6, 5 - side), If(fin, 4 + side, 3))),
    )
    # Rows: idle, reserved L/R, open, half-closed L/R, closed.
    local = [
        [1, 3, 4, -1, -1, -1],
        [-1, 5, 6, -1, -1, 6],
        [-1, -1, -1, -1, -1, 6],
        [-1, 3, 4, 3, 4, 6],
        [-1, -1, -1, -1, -1, 6],
        [-1, 5, 6, 5, 6, 6],
        [-1] * 6,
    ]
    flip = [0, 2, 1, 3, 5, 4, 6]
    ref = Or(
        *[
            And(s == i, side == d, op == a, out == (flip[j] if d else j))
            for i in range(7)
            for d in range(2)
            for a, j in enumerate(local[flip[i] if d else i], 1)
            if j >= 0
        ]
    )
    proof(
        "HTTP/2 lifecycle",
        domain,
        And(eligible, out == nxt),
        ref,
        And(Or(eligible, And(mine, op == 4)), out == nxt),
    )

    owner, sid, typ, after = Ints("owner sid type after")
    end, ack = Bools("end_headers ack")
    dom = And(within(owner, 0, MAX), within(sid, 0, MAX), within(typ, 0, 255))
    start = one(typ, (1, 5))
    gate = And(If(owner == 0, typ != 9, And(typ == 9, sid == owner)), Or(Not(start), sid > 0))
    impl = And(gate, after == If(And(Or(start, typ == 9), Not(end)), sid, 0))
    ref = Or(
        And(owner == 0, Not(one(typ, (1, 5, 9))), after == 0),
        And(
            sid > 0,
            Or(And(owner == 0, start), And(typ == 9, owner == sid)),
            Or(And(end, after == 0), And(Not(end), after == sid)),
        ),
    )
    proof("HTTP/2 contiguous field blocks", dom, impl, ref, And(impl, typ != 5), True)

    n, lim, pad, inc = Ints("length negotiated padding increment")
    padded, priority = Bools("padded priority")
    dom = And(
        within(typ, 0, 9),
        within(n, 0, 2**24 - 1),
        within(sid, 0, MAX),
        within(lim, 16384, 2**24 - 1),
        within(pad, 0, 255),
        within(inc, 0, MAX),
    )
    # Shape projection, independent of field semantics and lifecycle.
    extra = If(padded, pad + 1, 0)
    low = If(typ == 1, If(priority, 5, 0), If(typ == 5, 4, 0))
    impl = And(
        n <= lim,
        Or(typ == 8, (sid == 0) == one(typ, (4, 6, 7))),
        z.Implies(one(typ, (0, 1, 5)), n - extra >= low),
        z.Implies(typ == 2, n == 5),
        z.Implies(one(typ, (3, 8)), n == 4),
        z.Implies(typ == 4, And(n % 6 == 0, Or(Not(ack), n == 0))),
        z.Implies(typ == 6, n == 8),
        z.Implies(typ == 7, n >= 8),
        z.Implies(typ == 8, inc > 0),
    )
    shape = [
        And(sid > 0, n >= extra),
        And(sid > 0, n >= extra + If(priority, 5, 0)),
        And(sid > 0, n == 5),
        And(sid > 0, n == 4),
        And(sid == 0, If(ack, n == 0, n == 6 * (n / 6))),
        And(sid > 0, n >= 4 + extra),
        And(sid == 0, n == 8),
        And(sid == 0, n >= 8),
        And(inc != 0, n == 4),
        sid != 0,
    ]
    ref = And(lim >= n, Or(*[And(typ == i, f) for i, f in enumerate(shape)]))
    proof("HTTP/2 frame shapes 0..9", dom, impl, ref, And(impl, sid > 0), True)

    c, w, base, amount, action = Ints("conn stream initial amount event")
    x, y, b = Ints("conn_out stream_out initial_out")
    dom = And(
        within(c, 0, MAX),
        within(base, 0, MAX),
        within(w, base - MAX, MAX),
        within(amount, 0, 2**32 - 1),
        within(action, 0, 3),
    )

    # 0 DATA (whole payload, empty means END_STREAM), 1/2 WINDOW_UPDATE, 3 SETTINGS
    def update(debit):
        return And(
            If(
                action == 0,
                And(amount <= 2**24 - 1, amount <= c, Or(amount == 0, amount <= w)),
                And(amount <= MAX, Or(action == 3, amount > 0)),
            ),
            x == c + If(action == 1, amount, If(action == 0, -debit, 0)),
            b == If(action == 3, amount, base),
            y == w + If(action == 0, -amount, If(action == 2, amount, b - base)),
            x <= MAX,
            y <= MAX,
        )

    debt = base - w
    ref = Or(
        And(
            action == 0,
            amount < 2**24,
            x >= 0,
            x + amount == c,
            Or(y >= 0, amount == 0),
            y + amount == w,
            b == base,
        ),
        And(action == 1, x - c == amount, x > c, x <= MAX, w == y, b == base),
        And(action == 2, y - w == amount, y > w, amount <= MAX, y <= MAX, x == c, b == base),
        And(action == 3, b == amount, b <= MAX, b - y == debt, y <= MAX, x == c),
    )
    proof("HTTP/2 signed flow and SETTINGS delta", dom, update(amount), ref, update(0))

    # Compose block ordering, stream state, frame sizing and both windows
    # for local DATA on an already allocated stream. Only END_STREAM may
    # consume no credit when the stream has a negative balance.
    body, padding = Ints("body pad_length")
    dom = And(
        within(s, 0, 6),
        within(c, 0, MAX),
        within(w, -MAX, MAX),
        within(owner, 0, MAX),
        within(body, 0, 2**24 - 1),
        within(padding, 0, 255),
        within(lim, 16384, 2**24 - 1),
    )
    charge = body + If(padded, 1 + padding, 0)
    enabled = And(
        owner == 0, one(s, (3, 5)), charge <= lim, c >= charge, Or(w >= charge, And(fin, charge == 0))
    )
    after_stream = If(fin, If(s == 3, 4, 6), s)
    impl = And(enabled, out == after_stream, x == c - charge, y == w - charge)
    ref = And(
        owner == 0,
        c - x == w - y,
        x >= 0,
        c - x <= lim,
        If(padded, c - x - body == padding + 1, c - x == body),
        Or(y >= 0, And(fin, x == c)),
        Or(And(s == 3, out == If(fin, 4, 3)), And(s == 5, out == If(fin, 6, 5))),
    )
    proof(
        "HTTP/2 DATA state and padding debit",
        dom,
        impl,
        ref,
        And(enabled, out == after_stream, x == c - body, y == w - body),
    )

    # Inbound connection accounting includes unadvertised consumed bytes.
    q, p, k, q2, p2 = Ints("queued pending op queued2 pending2")
    dom = And(c >= 0, q >= 0, p >= 0, c + q + p == 65535, within(k, 0, 2), amount > 0)
    impl = And(
        amount <= If(k == 0, c, If(k == 1, q, p)),
        x == c + If(k == 0, -amount, If(k == 2, amount, 0)),
        q2 == q + If(k == 0, amount, If(k == 1, -amount, 0)),
        p2 == p + If(k == 1, amount, If(k == 2, -amount, 0)),
    )
    ref = And(
        x + q2 + p2 == 65535,
        x >= 0,
        q2 >= 0,
        p2 >= 0,
        Or(
            And(k == 0, p2 == p, q2 - q == amount),
            And(k == 1, x == c, p2 - p == amount),
            And(k == 2, q2 == q, x - c == amount),
        ),
    )
    proof("HTTP/2 receive, consume, refund", dom, impl, ref, And(impl, x != 0), True)


def hpack(files):
    overhead = int(required(files["hpack_utils"], r"field\[1\].size \+ (\d+)")[1])
    cap, extra, kept, size = Ints("cap extra kept size")
    rows = Ints("oldest mid1 mid2 newest")
    insert = Bool("insert")
    # Exact number of survivors identifies the suffix (FIFO). Zero denotes
    # absent entries, compacted at the front. Resize is insert=false.
    dom = And(
        within(cap, 0, 2**32 - 1),
        within(extra, 0, 2**32 - 1),
        *[Or(a == 0, a >= 32) for a in rows],
        sum(rows) <= 2**32 - 1,
        *[Or(a == 0, b > 0) for a, b in zip(rows, rows[1:])],
    )
    charge = If(insert, extra + overhead, 0)
    total = sum(rows)
    count = sum(If(a > 0, 1, 0) for a in rows)
    for a in rows:
        evict = And(a > 0, total > cap - charge)
        total = If(evict, total - a, total)
        count = If(evict, count - 1, count)
    impl = And(
        kept == count + If(And(insert, charge <= cap), 1, 0),
        size == total + If(charge <= cap, charge, 0),
    )
    newest = If(insert, extra + 32, 0)
    ref = Or(
        And(newest > cap, kept == 0, size == 0),
        *[
            And(
                size == newest + sum(rows[i:]),
                size <= cap,
                kept == 4 - i + If(insert, 1, 0),
                True if i == 4 else rows[i] > 0,
                True if i == 0 else Or(rows[i - 1] == 0, size + rows[i - 1] > cap),
            )
            for i in range(5)
        ],
    )
    proof("HPACK maximal suffix / resize / oversize", dom, impl, ref, And(impl, size < cap), True)

    # Three peer SETTINGS before one header block. The first update
    # communicates the minimum when the final target is larger.
    a, b, c, first, last = Ints("a b c first_update last_update")
    dom = And(*[within(k, 0, 2**32 - 1) for k in (cap, a, b, c)])
    low = cap
    for k in (a, b, c):
        low = If(k < low, k, low)
    target = If(c < cap, c, cap)
    impl = And(first == If(low < target, low, -1), last == target)
    smallest = If(first == -1, last, first)
    ref = And(
        Or(first == -1, And(first >= 0, first < last)),
        last <= c,
        last <= cap,
        Or(last == cap, last == c),
        one(smallest, (a, b, c, cap)),
        *[smallest <= k for k in (a, b, c, cap)],
    )
    proof("HPACK coalesced size updates", dom, impl, ref, And(impl, first == -1), True)

    # Encoding relation split into prefix and radix-128 steps, valid for
    # each prefix width 1..8. -1 means no tail. Each step consumes a digit.
    v, mask, prefix, tail = Ints("value mask prefix tail")
    dom = And(within(v, 0, I64), one(mask, [2**i - 1 for i in range(1, 9)]))
    impl = And(prefix == If(v < mask, v, mask), tail == If(v < mask, -1, v - mask))
    ref = Or(
        And(prefix >= 0, prefix < mask, tail == -1, v == prefix),
        And(prefix == mask, tail >= 0, v == prefix + tail),
    )
    proof("HPACK UInt prefix saturation", dom, impl, ref, And(prefix == v, tail == -1))
    octet, rest = Ints("octet rest")
    dom = And(within(v, 0, I64), within(octet, 0, 255))
    impl = And(octet == v % 128 + If(v >= 128, 128, 0), rest == v / 128)
    ref = Or(
        And(octet < 128, rest == 0, v == octet),
        And(octet >= 128, rest > 0, rest < v, v == 128 * rest + octet - 128),
    )
    proof("HPACK canonical continuation digit", dom, impl, ref, And(impl, octet != 128), True)
    acc, digit, result, scale = Ints("acc digit result scale")
    dom = And(within(acc, 0, I64), within(digit, 0, 127), one(scale, range(10)))
    # Specialize each shift to keep all arithmetic linear. Shift 63
    # exceeds the implementation budget even for a redundant zero group.
    impl = Or(
        *[
            And(scale == i, digit <= (I64 - acc) / (128**i), result == acc + digit * (128**i))
            for i in range(9)
        ]
    )
    ref = And(
        scale < 9,
        result <= I64,
        Or(*[And(scale == i, result - acc == digit * 128**i) for i in range(10)]),
    )
    proof("HPACK checked Int64 decode step", dom, impl, ref, And(impl, scale < 8), True)
    integer_wire()
    huffman(files)


# Canonical code lengths by symbol, RFC 7541 Appendix B, including EOS.
LENGTHS = bytes.fromhex(
    "0d171c1c1c1c1c1c1c181e1c1c1e1c1c1c1c1c1c1c1c1e1c1c1c1c1c1c1c1c1c060a0a0c0d06080b"
    "0a0a080b080606060505050606060606060607080f060c0a0d060707070707070707070707070707"
    "07070707070707070807080d130d0e060f0506050605060606050707060606050607060505060707"
    "0707070f0b0e0d1c1416141416161617161717171717181718181617181717171715161716171718"
    "16151416161717151716161815161717151516151716171714161616171616171a1a141316171619"
    "1a1a1a1b1b1a181913151a1b1b1a1b1815151a1a1c1b1b1b14181415161515171616191918181a17"
    "1a1b1a1a1b1b1b1b1b1c1b1b1b1b1b1a1e"
)


def integer_wire():
    # Masked prefix plus zero to nine octets. Zero unused positions.
    v, mask, first = z.BitVecs("integer prefix_mask first", 64)
    count = Int("count")
    wire = [BitVec(f"octet{i}", 8) for i in range(9)]
    dom = And(z.ULE(v, I64), one(mask, [2**i - 1 for i in range(1, 9)]))
    short = z.ULT(v, mask)
    left = If(short, z.BitVecVal(0, 64), v - mask)
    enc = [first == If(short, v, mask)]
    active = Not(short)
    size = If(short, 0, 1)
    for byte in wire:
        more = z.UGE(left, 128)
        digit = z.Concat(If(more, z.BitVecVal(1, 1), z.BitVecVal(0, 1)), Extract(6, 0, left))
        enc.append(byte == If(active, digit, z.BitVecVal(0, 8)))
        size = size + If(more, 1, 0)
        active = more
        left = z.LShR(left, 7)
    enc.append(count == size)
    # Decode by concatenating seven-bit groups in reverse. With at most
    # 63 payload bits, adding the prefix cannot overflow a 64-bit word.
    payload = z.ZeroExt(1, z.Concat(*[Extract(6, 0, x) for x in reversed(wire)]))
    flags = [
        If(count <= i, byte == 0, (Extract(7, 7, byte) == 1) == (i + 1 < count))
        for i, byte in enumerate(wire)
    ]
    minimal = [z.Implies(count == i + 1, wire[i] != 0) for i in range(1, 9)]
    ref = And(
        *flags,
        *minimal,
        Or(
            And(count == 0, z.ULT(first, mask), first == v),
            And(within(count, 1, 9), first == mask, v == mask + payload),
        ),
    )
    proof("HPACK whole canonical Int64 wire", dom, And(*enc), ref, And(*enc, count < 9), True)


def huffman(files):
    # Canonical codes partition the space of 30-bit lookahead words. Compare
    # the extracted high-bit patterns to independently computed intervals.
    book = codebook(files)
    word, sym = BitVec("lookahead", 30), BitVec("symbol", 9)
    available, used = z.BitVecs("bits_left used", 8)
    intervals = []
    pos = 0
    for i in sorted(range(257), key=LENGTHS.__getitem__):
        n = LENGTHS[i]
        width = 1 << (30 - n)
        if pos % width:
            raise ValueError("noncanonical reference")
        intervals.append((pos, i))
        pos += width
    if pos != 1 << 30:
        raise ValueError("incomplete Huffman reference")

    impl = Or(
        *[And(sym == i, Extract(29, 30 - n, word) == c, used == n) for i, (c, n) in enumerate(book)]
    )
    ref = Or(
        *[
            And(
                sym == i,
                used == LENGTHS[i],
                z.UGE(word, lo),
                z.ULE(word, lo + (1 << (30 - LENGTHS[i])) - 1),
            )
            for lo, i in intervals
        ]
    )
    proof("HPACK 257 prefix classes incl EOS", True, impl, ref, And(impl, sym != 256), True)
    # Detect duplicate/overlapping patterns even for incomplete final bytes.
    for (lo, i), (hi, j) in zip(intervals, intervals[1:]):
        c, n = book[i]
        if c << (30 - n) != lo or (c + 1) << (30 - n) != hi:
            raise ValueError(f"bad prefix interval {i}")
    if book[256] != (2**30 - 1, 30):
        raise ValueError("EOS")
    dom = And(ref, within(available, 0, 64))
    impl = And(sym != 256, used <= available)
    ref_ok = And(
        z.ULT(word, 2**30 - 1), Or(*[And(sym == i, available >= LENGTHS[i]) for i in range(256)])
    )
    proof("HPACK complete symbol, no EOS", dom, impl, ref_ok, used <= available)
    available = Int("available")
    buf = BitVec("pending", 64)
    ones = z.BitVecVal(2**64 - 1, 64)
    right = z.LShR(ones, z.Int2BV(available, 64))
    impl = And(available < 8, (buf | right) == ones)
    ref = Or(
        available == 0,
        *[And(available == i, Extract(63, 64 - i, buf) == (1 << i) - 1) for i in range(1, 8)],
    )
    proof("HPACK EOS-prefix padding", within(available, 0, 64), impl, ref, (buf | right) == ones)


def websocket(files):
    code, length, marker = Ints("status length len7")
    src = files["websocket"].split("func isValidCloseStatusCode", 1)[1].split("}", 1)[0]
    lo, hi, a, b, c, d, first, last = map(int, re.findall(r"status [<>=]+ (\d+)", src))
    closed = Not(Or(code < lo, code >= hi, one(code, (a, b, c, d)), within(code, first, last)))
    valid = Or(within(code, 1000, 1003), within(code, 1007, 1014), within(code, 3000, 4999))
    proof(
        "WS close codes, no extensions", within(code, 0, 65535), closed, valid, Or(closed, code == 1005)
    )
    dom = And(within(length, 0, 2**64 - 1), within(marker, 0, 127))
    impl = If(
        marker == 127,
        within(length, 65536, I64),
        If(marker == 126, within(length, 126, 65535), length == marker),
    )
    ref = And(length < 2**63, marker == If(length < 126, length, If(length < 65536, 126, 127)))
    proof("WS minimal length", dom, impl, ref, And(impl, length != 65535), True)

    op, state, out, rsv = Ints("opcode frag next rsv")
    fin, mask, client, utf8 = Bools("fin mask receiving_client valid_reason")
    dom = And(
        within(op, 0, 15),
        within(state, 0, 3),
        within(length, 0, I64),
        within(rsv, 0, 7),
        within(code, 0, 65535),
    )
    mapping = dict(
        (k, int(i)) for i, k in re.findall(r"case (\d+) => (\w+)WebFrame", files["websocket_frame"])
    )
    cont, text, binary, close, ping, pong = [
        mapping[key] for key in ("Continuation", "Text", "Binary", "Close", "Ping", "Pong")
    ]
    control = one(op, (close, ping, pong))
    data = one(op, (text, binary))
    enabled = And(
        state != 3,
        mask != client,
        rsv == 0,
        Or(And(control, fin, length <= 125), And(data, state == 0), And(op == cont, state > 0)),
        Or(op != close, length == 0, And(length >= 2, closed, Or(length == 2, utf8))),
    )
    nxt = If(op == close, 3, If(control, state, If(fin, 0, If(data, op, state))))
    impl = And(enabled, out == nxt)
    ref = And(
        state < 3,
        Or(And(mask, Not(client)), And(Not(mask), client)),
        rsv == 0,
        Or(
            And(op == 0, one(state, (1, 2)), out == If(fin, 0, state)),
            And(state == 0, one(op, (1, 2)), out == If(fin, 0, op)),
            And(
                fin,
                length < 126,
                Or(
                    And(one(op, (9, 10)), out == state),
                    And(
                        op == 8,
                        out == 3,
                        Or(length == 0, And(length == 2, valid), And(length > 2, valid, utf8)),
                    ),
                ),
            ),
        ),
    )
    proof(
        "WS fragmentation, mask, control and Close",
        dom,
        impl,
        ref,
        And(impl, Or(Not(control), state == 0)),
        True,
    )


def parsers(files):
    byte = Int("byte")
    src = files["cookie"].split("func isCookieValueCharValid", 1)[1].split("}", 1)[0]
    lo, hi, *bad = [int(n, 16) for n in re.findall("0x[0-9a-fA-F]+", src)]
    octet = And(byte >= lo, byte < hi, Not(one(byte, bad)))
    spec = Or(*[within(byte, a, b) for a, b in [(33, 33), (35, 43), (45, 58), (60, 91), (93, 126)]])
    proof("Cookie octets", within(byte, 0, 255), octet, spec, Or(octet, byte == 44))
    token = one(byte, sorted(map(ord, token_chars(files))))
    separators = '()<>@,;:\\"/[]?={} '
    ref = And(within(byte, 33, 126), Not(one(byte, list(map(ord, separators)))))
    proof("Cookie name token LUT", within(byte, 0, 255), token, ref, And(token, byte != 33), True)

    # After trimming and removing attributes. Alphabet: tchar, '=', quote,
    # other cookie-octet, illegal. Compare streaming recognition with splitting.
    chars = [Int(f"ch{i}") for i in range(8)]
    length = Int("length")
    dom = And(within(length, 0, len(chars)), *[within(ch, 1, 5) for ch in chars])
    state = 0
    for i, ch in enumerate(chars):
        regular = one(ch, (1, 2, 4))
        step = If(
            state == 0,
            If(ch == 1, 1, -1),
            If(
                state == 1,
                If(ch == 1, 1, If(ch == 2, 2, -1)),
                If(
                    state == 2,
                    If(ch == 3, 3, If(regular, 4, -1)),
                    If(
                        state == 3,
                        If(ch == 3, 5, If(regular, 3, -1)),
                        If(And(state == 4, regular), 4, -1),
                    ),
                ),
            ),
        )
        state = If(i < length, step, state)
    impl = one(state, (2, 4, 5))

    def value(xs):
        return And(*[one(c, (1, 2, 4)) for c in xs])

    choices = []
    for n in range(2, len(chars) + 1):
        for pos in range(1, n):
            tail = chars[pos + 1 : n]
            quoted = And(tail[0] == 3, tail[-1] == 3, value(tail[1:-1])) if len(tail) >= 2 else False
            choices.append(
                And(
                    length == n, *[c == 1 for c in chars[:pos]], chars[pos] == 2, Or(value(tail), quoted)
                )
            )
    proof(
        "Cookie name=value and quotes (up to 8 bytes)",
        dom,
        impl,
        Or(*choices),
        And(impl, state != 5),
        True,
    )

    # MIME bchars grammar after Content-Type parameter unquoting. The
    # corrected model permits spaces before a final non-space. The mutant
    # represents the narrower source validator at the pinned revision.
    token = one(byte, list(map(ord, BCHARS)))
    alnum = Or(within(byte, 48, 57), within(byte, 65, 90), within(byte, 97, 122))
    nonspace = Or(alnum, one(byte, [39, 40, 41, 43, 95, 44, 45, 46, 47, 58, 61, 63]))
    final = Bool("last")
    impl = Or(token, And(byte == 32, Not(final)))
    ref = If(final, nonspace, Or(nonspace, byte == 32))
    proof("MIME bchars by position", within(byte, 0, 255), impl, ref, token, True)
    chars = [Int(f"boundary{i}") for i in range(71)]
    dom = And(within(length, 0, 71), *[within(c, 0, 2) for c in chars])
    # 0 nonspace, 1 space, 2 invalid. DFA count resets on an invalid byte.
    count = 0
    for i, c in enumerate(chars):
        count = If(i >= length, count, If(c == 2, 0, count + 1))
    end = Or(*[And(length == i + 1, c == 0) for i, c in enumerate(chars)])
    impl = And(count == length, count <= 70, end)
    ref = And(
        within(length, 1, 70),
        *[Or(i >= length, c == 0, And(i + 1 < length, c == 1)) for i, c in enumerate(chars)],
    )
    proof("MIME boundary size and last byte", dom, impl, ref, And(impl, length < 70), True)

    # Suffix of a matched MIME delimiter. An ordinary part requires CRLF,
    # a closing line can also end at EOF. Whitespace is transport padding.
    # 0 dash, 1 SP/HTAB, 2 CR, 3 LF, 4 other.
    tail = [Int(f"suffix{i}") for i in range(7)]
    closing = Bool("closing")
    dom = And(within(length, 0, len(tail)), *[within(ch, 0, 4) for ch in tail])
    # 0 start, 1 one dash, 2/3 ordinary/closing padding, 4/5 CR,
    # 6/7 complete delimiter, -1 rejected.
    state = 0
    for i, ch in enumerate(tail):
        base = If(state == 0, 2, state)
        step = If(
            And(state == 0, ch == 0),
            1,
            If(
                And(state == 1, ch == 0),
                3,
                If(
                    And(one(base, (2, 3)), ch == 1),
                    base,
                    If(
                        And(one(base, (2, 3)), ch == 2),
                        base + 2,
                        If(And(one(base, (4, 5)), ch == 3), base + 2, -1),
                    ),
                ),
            ),
        )
        state = If(i < length, step, state)
    impl = If(closing, one(state, (3, 7)), state == 6)

    def matches(seq):
        return And(length == len(seq), *[x == v for x, v in zip(tail, seq)])

    ref = Or(
        *[
            And(closing == final, matches(seq))
            for final in (True, False)
            for ws in range(8)
            for end in (([], [2, 3]) if final else ([2, 3],))
            for seq in [([0, 0] if final else []) + [1] * ws + end]
            if len(seq) <= len(tail)
        ]
    )
    proof("MIME delimiter suffix incl transport padding", dom, impl, ref, And(impl, tail[0] != 1), True)


def verify(files):
    print(f"[SMT] Z3 {z.get_version_string()} timeout={TIMEOUT} ms/query")
    http2()
    hpack(files)
    websocket(files)
    parsers(files)


if __name__ == "__main__":
    verify(sources(options()))
