"""Protocol transitions are serialized at the indicated successful operations."""

import itertools as it
import re

import z3 as z

from core import check, graph, prove, require, source, violate

MAX = 2**31 - 1
I64 = 2**63 - 1


def websocket():
    n, marker, status = z.Ints("length marker status")
    fin, mask, client = z.Bools("fin mask receiving_client")
    masks = {
        k: int(v)
        for k, v in re.findall(r"const (\w+): UInt8 = (\d+)", source("net/http/websocket_frame.cj"))
    }
    code, zlen = z.BitVecs("code low7", 8)
    codes = [masks[x + "CODE"] for x in ("CONTINUATION", "TEXT", "BINARY", "CLOSE", "PING", "PONG")]
    check("assigned opcodes", codes == [0, 1, 2, 8, 9, 10])
    first = code | z.If(fin, z.BitVecVal(masks["FIN"], 8), z.BitVecVal(0, 8))
    second = zlen | z.If(mask, z.BitVecVal(masks["MASK"], 8), z.BitVecVal(0, 8))
    reserved = masks["RSV1"] | masks["RSV2"] | masks["RSV3"]
    prove(
        "first two octets preserve FIN, opcode, mask and length",
        [z.Or(*[code == v for v in codes]), z.ULT(zlen, 128)],
        z.And(
            (first & masks["OPCODE"]) == code,
            (first & reserved) == 0,
            (first & 128 != 0) == fin,
            (second & 128 != 0) == mask,
            (second & masks["PAYLOADLEN127"]) == zlen,
        ),
    )
    tag = z.If(n <= 125, n, z.If(n <= 65535, 126, 127))
    minimal = z.Or(
        z.And(marker < 126, n == marker),
        z.And(marker == 126, n >= 126, n <= 65535),
        z.And(marker == 127, n >= 65536, n <= I64),
    )
    prove(
        "minimal length is unique, including 63-bit ceiling",
        [n >= 0, n < 2**64, marker >= 0, marker <= 127],
        minimal == z.And(n <= I64, marker == tag),
    )
    width = 2 + z.If(n <= 125, 0, z.If(n <= 65535, 2, 8)) + z.If(mask, 4, 0)
    prove(
        "header allocation and mask offset",
        [n >= 0, n <= I64],
        z.And(width <= 14, width - z.If(mask, 4, 0) >= 2),
    )
    for k in (2, 8):
        x = z.BitVec("net", k * 8)
        bs = [z.Extract(i + 7, i, x) for i in reversed(range(0, k * 8, 8))]
        acc = z.BitVecVal(0, k * 8)
        for b in bs:
            acc = (acc << 8) | z.ZeroExt(8 * k - 8, b)
        prove(f"{k}-octet network order", [], acc == x)
    b, key = z.BitVecs("payload key_i_mod_4", 8)
    prove("mask involution at every key position", [], ((b ^ key) ^ key) == b)
    op = z.Int("opcode")
    rsv = z.Int("rsv")
    control = z.Or(op == 8, op == 9, op == 10)
    data = z.Or(op == 0, op == 1, op == 2)
    allowed = z.Not(
        z.Or(
            status < 1000,
            status >= 5000,
            status == 1004,
            status == 1005,
            status == 1006,
            status == 1015,
            z.And(status >= 1016, status <= 2999),
        )
    )
    constants = list(
        map(int, re.findall(r"UInt16 = (\d+)", source("net/http/websocket_status_code.cj")))
    )
    prove(
        "wire status set",
        [status >= 0, status <= 65535],
        allowed == z.Or(*[status == x for x in constants], z.And(status >= 3000, status < 5000)),
    )
    gate = z.And(
        rsv == 0,
        mask != client,
        z.Or(control, data),
        n <= 20 * 1024 * 1024,
        z.Implies(control, z.And(fin, n <= 125)),
        z.Implies(op == 8, z.Or(n == 0, z.And(n >= 2, allowed))),
    )
    prove(
        "close frame shape and receiver role",
        [gate, op == 8, n >= 0],
        z.And(fin, n != 1, n - 2 <= 123, mask == z.Not(client), rsv == 0),
    )
    violate(
        "mutant ignores control FIN",
        [op == 9, n >= 0, n <= 125, mask != client, rsv == 0],
        gate,
        op,
        fin,
        n,
    )
    sent_bytes, frame_size = z.Ints("sent_bytes frame_size")
    prove(
        "final continuation length is positive and bounded",
        [sent_bytes >= frame_size, frame_size > 0, sent_bytes < n, sent_bytes + frame_size >= n],
        z.And(n - sent_bytes > 0, n - sent_bytes <= frame_size),
    )

    # Enumerate the fragment latch and both independent Close latches.
    # Each event completes normally. Violations of framing take the fail path.
    def edges(state):
        sent, got, closed, frag, writes = state
        if closed:
            return
        yield "closeConn", (sent, got, True, frag, writes)
        yield "sendClose", (True, got, False, frag, writes + int(not sent))
        if not sent:
            yield "sendData", state
        if not got:
            yield "receiveClose", (sent, True, False, frag, writes)
            yield "ping/pong", state
            for kind, last in it.product(("text", "binary", "continue"), (False, True)):
                if (kind == "continue") != bool(frag):
                    yield "protocolError", (True, got, True, frag, 1)
                else:
                    nxt = "" if last else frag or kind
                    yield kind, (sent, got, False, nxt, writes)

    states = graph(
        "Close and fragmented messages",
        (False, False, False, "", 0),
        edges,
        lambda s: s[4] == int(s[0]) and s[3] in ("", "text", "binary"),
        [lambda s: s[:3] == (True, True, False), lambda s: s[3] == "text" and s[0]],
    )
    for s in states:
        for event, t in edges(s):
            require(
                not (s[0] and event == "sendData") and not (s[1] and event == "receiveClose"),
                (s, event),
            )
            require((not s[0] or t[0]) and (not s[1] or t[1]), (s, t))
            if event == "continue":
                require(s[3] and t[3] in ("", s[3]), (s, t))
    check(
        "caller can complete either close ordering; transport closure is explicit",
        all(any(a == "closeConn" and t[2] for a, t in edges(s)) for s in states if not s[2]),
    )
    for order in (("sendClose", "receiveClose"), ("receiveClose", "sendClose")):
        st = (False, False, False, "", 0)
        for event in order:
            st = dict(edges(st))[event]
        require(st == (True, True, False, "", 1) and dict(edges(st))["closeConn"][2], order)
    check("both close orderings reach exchanged state before closeConn", True)
    d, read = z.Ints("drained read")
    prove(
        "drain budget, allowing a partial final block",
        [0 <= d, d < 65536, 1 <= read, read <= 4096],
        z.And(d + read > d, d + read <= 65536 + 4095),
    )
    # First continuation restrictions are sufficient for canonical scalar range.
    a, b, c, d = z.Ints("a b c d")
    for size, lo, hi, start, end in [
        (2, 194, 223, 128, 2047),
        (3, 224, 239, 2048, 65535),
        (4, 240, 244, 65536, 1114111),
    ]:
        tail = [b, c, d][: size - 1]
        cp = a % (2 ** (7 - size))
        for v in tail:
            cp = cp * 64 + v - 128
        rules = z.And(
            z.Implies(a == 224, b >= 160),
            z.Implies(a == 237, b <= 159),
            z.Implies(a == 240, b >= 144),
            z.Implies(a == 244, b <= 143),
        )
        prove(
            f"UTF-8 scalar bounds for {size} bytes",
            [a >= lo, a <= hi] + [z.And(x >= 128, x <= 191) for x in tail],
            rules == z.And(cp >= start, cp <= end, z.Or(cp < 0xD800, cp > 0xDFFF)),
        )


def flow():
    raw = z.BitVec("wire", 32)
    inc = raw & MAX
    prove(
        "WINDOW_UPDATE ignores R and excludes zero",
        [],
        z.And(z.ULE(inc, MAX), (inc != 0) == (z.Extract(30, 0, raw) != 0)),
    )
    w, i, old, new, n = z.Ints("window increment old new payload")
    pre = [w >= 0, w <= MAX, i > 0, i <= MAX]
    prove(
        "UInt32 addition before maximum check cannot wrap",
        pre,
        z.And(w + i < 2**32, (w + i > MAX) == (i > MAX - w)),
    )
    violate("mutant accepts the entire UInt32 sum", pre + [w + i < 2**32], w + i <= MAX, w, i)
    adjusted = w + new - old
    # w-old is the net credit/debit since the initial setting.
    p = [old >= 0, old <= MAX, new >= 0, new <= MAX, w <= MAX, w - old >= -MAX]
    prove(
        "SETTINGS preserves debt and signed lower bound",
        p + [adjusted <= MAX],
        z.And(adjusted - new == w - old, adjusted >= -MAX, adjusted < 2**31),
    )
    violate(
        "mutant clamps stream debt to zero",
        p + [w >= 0, adjusted <= MAX],
        z.If(adjusted < 0, 0, adjusted) - new == w - old,
        w,
        old,
        new,
    )
    prove(
        "stream credit may still be negative after an update",
        [w >= -MAX, w <= MAX, i >= 1, i <= MAX, w + i <= MAX],
        z.And(w + i > w, w + i >= -MAX, (w + i > 0) == (i > -w)),
    )
    conn = z.Int("conn")
    prove(
        "positive DATA debits both windows",
        [n > 0, n <= conn, conn <= MAX, n <= w, w <= MAX],
        z.And(conn - n >= 0, w - n >= 0, (conn - n) - (w - n) == conn - w),
    )
    q, pending = z.Ints("queued pending")

    def inv(w, q, p):
        return z.And(w >= 0, q >= 0, p >= 0, w + q + p == 65535)

    prove(
        "server receive conservation",
        [inv(w, q, pending), n > 0, n <= w],
        inv(w - n, q + n, pending),
    )
    ret = z.If(n + pending >= 65535 // 2, pending + n, 0)
    prove(
        "batched consume, swap and connection credit",
        [inv(w, q, pending), n > 0, n <= q],
        z.And(inv(w + ret, q - n, pending + n - ret), ret <= MAX),
    )
    prove(
        "client immediate consume restores credit",
        [inv(w, q, 0), n > 0, n <= q],
        inv(w + n, q - n, 0),
    )
    # No interleavings. The server checks after its fetchAdd, the client before.
    overflow = w + i > MAX
    server_post = w + i
    client_post = z.If(overflow, w, w + i)
    prove(
        "successful stream updates agree",
        pre + [z.Not(overflow)],
        z.And(server_post == client_post, client_post <= MAX),
    )
    violate(
        "error path is non-mutating on both endpoints",
        pre + [overflow],
        server_post == client_post,
        w,
        i,
    )
    prove(
        "builder is a strict subset of wire SETTINGS",
        [new >= 0, new < 2**32],
        z.And(new <= MAX, z.Not(z.And(new > 0, new <= MAX))) == (new == 0),
    )


def hpack():
    name, value, total, cap, oldest, evicted = z.Ints("name value total cap oldest evicted")
    entry = name + value + 32
    prove(
        "oldest eviction decreases rank and conserves bytes",
        [total >= oldest, oldest >= 32, evicted >= 0, total > cap, cap >= 0],
        z.And(
            total - oldest >= 0,
            total - oldest < total,
            total - oldest + evicted + oldest == total + evicted,
        ),
    )
    prove(
        "insert after eviction",
        [name >= 0, value >= 0, cap >= 0, total >= 0, total <= cap - entry],
        z.And(total + entry <= cap, entry >= 32),
    )
    violate(
        "mutant omits HPACK overhead",
        [name > 0, value >= 0, total >= 0, cap >= total + name + value],
        total + entry <= cap,
        name,
        value,
        total,
        cap,
    )
    limit, prev, setting = z.Ints("limit prev setting")
    target = z.If(setting < limit, setting, limit)
    smallest = z.If(target < prev, target, prev)
    prove(
        "pending smallest then final update accepted by decoder",
        [limit >= 0, prev >= 0, prev <= limit, setting >= 0],
        z.And(smallest >= 0, smallest <= target, target <= limit, smallest <= prev),
    )
    # Oldest first. Compare loop with an independent maximal suffix oracle.
    cases = 0
    for n in range(5):
        for old in it.product((32, 33, 60), repeat=n):
            for bound, incr in it.product((0, 32, 64, 92, 128, 240), (0, 32, 33, 100, 241)):
                keep = list(enumerate(old))
                while keep and sum(x[1] for x in keep) > bound - incr:
                    keep.pop(0)
                if incr and incr <= bound:
                    keep.append((n, incr))
                full = list(enumerate(old)) + ([(n, incr)] if incr else [])
                expect = next(
                    full[i:] for i in range(len(full) + 1) if sum(x[1] for x in full[i:]) <= bound
                )
                require(keep == expect, (old, bound, incr))
                cases += 1
    check(f"resize and insertion including oversized clears ({cases} cases)", cases == 3630)
    idx, inserted, removed = z.Ints("idx inserted removed")
    order = inserted - 1 - (idx - 62)
    prove(
        "dynamic indexes start at 62 and exclude evictions",
        [inserted > removed, removed >= 0, idx >= 62, idx < 62 + inserted - removed],
        z.And(order >= removed, order < inserted, (idx == 62) == (order == inserted - 1)),
    )


def chunks():
    sent, total, size, limit, read = z.Ints("sent total size limit read")
    n = z.If(total - sent < 8192, total - sent, 8192)
    prove(
        "client and server split into positive bounded chunks",
        [sent >= 0, sent < total, total <= I64],
        z.And(n > 0, n <= 8192, sent + n <= total, total - sent - n < total - sent),
    )
    prove(
        "remaining bytes and read progress",
        [size > 0, read > 0, read <= size, sent >= 0, sent + size <= I64],
        z.And(size - read >= 0, size - read < size, sent + read + (size - read) == sent + size),
    )
    accept = z.And(total <= I64 - size, z.Or(limit == 0, total + size <= limit))
    prove(
        "configured body limit, zero disables only the policy limit",
        [limit >= 0, total >= 0, size >= 0, total <= I64, size <= I64],
        accept == (total + size <= z.If(z.Or(limit == 0, limit > I64), I64, limit)),
    )
    digit = z.Int("digit")
    prove(
        "hex accumulator step in signed range",
        [digit >= 0, digit < 16, size >= 0, size <= I64 // 16],
        z.And(
            16 * size + digit <= I64,
            (16 * size + digit) / 16 == size,
            (16 * size + digit) % 16 == digit,
        ),
    )

    # Lines are complete CRLF-delimited tokens. Data may split at any byte.
    def edges(state):
        phase, remaining = state
        if phase == "size":
            for k in range(5):
                yield k, ("data", k) if k else ("trailer", 0)
        elif phase == "data":
            for k in range(1, remaining + 1):
                yield k, ("data", remaining - k) if remaining > k else ("delimiter", 0)
        elif phase == "delimiter":
            yield "CRLF", ("size", 0)
        elif phase == "trailer":
            yield "field", state
            yield "CRLF", ("done", 0)

    graph(
        "chunked body",
        ("size", 0),
        edges,
        lambda s: (s[0] == "data") == (s[1] > 0) and s[1] >= 0,
        [lambda s: s == ("done", 0), lambda s: s == ("delimiter", 0)],
    )

    def parse_line(line):
        part = line.split(b";", 1)[0]
        if not re.fullmatch(rb"[0-9a-fA-F]{1,16}", part):
            return None
        val = int(part, 16)
        return val if val <= I64 else None

    check(
        "all writer size lines through CHUNK_SIZE and extension split",
        all(parse_line(f"{i:x};x=y".encode()) == i for i in range(8193)),
    )
    check(
        "observed size spelling limit", parse_line(b"0" * 17) is None and parse_line(b"0" * 16) == 0
    )

    def wire(parts, trailers):
        body = b"".join(f"{len(v):x}".encode() + b"\r\n" + v + b"\r\n" for v in parts if v)
        return body + b"0\r\n" + b"".join(t + b"\r\n" for t in trailers) + b"\r\n"

    def decode(data):
        body = bytearray()
        while True:
            line, sep, data = data.partition(b"\r\n")
            count = parse_line(line)
            if not sep or count is None:
                return None
            if count == 0:
                while True:
                    line, sep, data = data.partition(b"\r\n")
                    if not sep:
                        return None
                    if not line:
                        return bytes(body), data
                    if b":" not in line:
                        return None
            if data[count : count + 2] != b"\r\n":
                return None
            body.extend(data[:count])
            data = data[count + 2 :]

    for parts in it.product((b"", b"a", b"0\r\n", b"\r\n", b"x" * 8192), repeat=3):
        for trailers in ([], [b"X-Test: 1"]):
            encoded = wire(parts, trailers)
            require(decode(encoded + b"next") == (b"".join(parts), b"next"), parts)
            require(decode(encoded[:-2]) is None, "missing trailer terminator")
    check("250 chunk wire round trips preserve following bytes and need final CRLF", True)


def dispatch():
    # Regular HTTP/1 response paths, serialized by writerMtx.
    def edges(state):
        up, flushed, done = state
        yield "reset", (False, False, False)
        if not (up or flushed or done):
            yield "upgrade", (True, False, False)
        if not (done or up):
            yield "writer", (False, True, False)
            yield "respond", (False, flushed, True)

    graph(
        "HTTP/1 upgrade and normal writer exclusion",
        (False, False, False),
        edges,
        lambda s: not (s[0] and (s[1] or s[2])),
        [lambda s: s[0], lambda s: s[1] and s[2]],
    )
    status = source("net/http/http_status_code.cj")
    codes = dict(re.findall(r"const (STATUS_\w+): UInt16 = (\d+)", status))
    check(
        "WebSocket upgrade status constants",
        codes["STATUS_SWITCHING_PROTOCOLS"] == "101" and codes["STATUS_OK"] == "200",
    )
    enum = source("net/http/http_enum.cj")
    names = dict(re.findall(r'case "(HTTP/[^"]+)" => (http\d+)', enum))
    check(
        "protocol classification and factory routing",
        names == {"HTTP/1.0": "http10", "HTTP/1.1": "http11", "HTTP/2.0": "http20"}
        and all(
            f'case {kind} => return "{v}"' in enum
            for v, kind in zip(names, ("HTTP1_0", "HTTP1_1", "HTTP2_0"))
        )
        and 'HTTP1_1 | HTTP1_0 | UnknownProtocol("") => HttpServer1'
        in source("net/http/protocol_service.cj")
        and "HTTP2_0 => HttpServer2" in source("net/http/protocol_service.cj"),
    )
    # Canonical path strings as abstract keys. -1 is the NotFound sentinel.
    routes = z.Array("handlers", z.IntSort(), z.IntSort())
    key, raw, handler = z.Ints("canonical raw handler")
    new = z.Store(routes, key, handler)
    prove(
        "register then distribute via exact or normalized key",
        [handler >= 0, routes[key] == -1, routes[raw] == -1],
        z.If(new[raw] != -1, new[raw], new[key]) == handler,
    )
    # Structural key comparison, including an absent proxy and ignored payload.
    a, b, p, q, h, j, x, y = z.Ints("addr addr2 port port2 proxy proxy2 auth auth2")
    some, other = z.Bools("hasProxy hasProxy2")
    equal = z.And(a == b, p == q, x == y, some == other, z.Implies(some, h == j))
    prove(
        "connection map equality implies same hasher inputs",
        [equal],
        z.And(z.If(some, h, -1) == z.If(other, j, -1), a == b, p == q, x == y),
    )
    cap, front, idx, count = z.Ints("cap front index count")
    # Fixed ring capacities avoid nonlinear symbolic moduli.
    for k in (1, 2, 4, 8, 16):
        rear = (front + count - 1) % k
        prove(
            f"DefaultQueue forward/reverse slot agreement cap {k}",
            [front >= 0, front < k, count > 0, count <= k, idx >= 0, idx < count],
            (front + idx) % k == (rear - (count - 1 - idx) + k) % k,
        )

    def mq(state):
        closed, qs = state
        if closed:
            return
        yield "close", (True, (0, 0, 0))
        for i in range(3):
            if qs[i] < 2:
                yield "send", (False, qs[:i] + (qs[i] + 1,) + qs[i + 1 :])
        for rev in (True, False):
            order = range(3) if rev else reversed(range(3))
            i = next((i for i in order if qs[i]), None)
            if i is not None:
                require(not any(qs[:i] if rev else qs[i + 1 :]), state)
                yield "receive", (False, qs[:i] + (qs[i] - 1,) + qs[i + 1 :])

    graph(
        "HTTP priority queue snapshots",
        (False, (0, 0, 0)),
        mq,
        lambda s: all(0 <= v <= 2 for v in s[1]) and (not s[0] or sum(s[1]) == 0),
        [lambda s: sum(s[1]) == 6, lambda s: s[0]],
    )
    size = z.Int("viewSize")
    nextcap = z.If(size > cap, size, cap)
    prove(
        "transport views never shrink storage",
        [cap >= 4096, size >= 0, size <= I64],
        z.And(nextcap >= cap, nextcap >= size, nextcap <= cap + size),
    )

    # Two compute callers. A failed CAS retries from the published value.
    def lazy(s):
        box, workers = s
        if box == -2:
            yield "configure", (-1, workers)
            return
        for i, phase in enumerate(workers):
            if phase == 0:
                updated, result = box, (-1 if box == -1 else box)
            elif phase == -1:
                updated, result = (i + 1, i + 1) if box == -1 else (box, 0)
            else:
                continue
            yield "compute", (updated, workers[:i] + (result,) + workers[i + 1 :])

    graph(
        "transport lazy publication without explicit set",
        (-2, (0, 0)),
        lazy,
        lambda s: all(r <= 0 or r == s[0] for r in s[1]),
        [lambda s: s[1] == (1, 1), lambda s: s[1] == (2, 2)],
    )
    # Uninitialized and already-configured operations raise TlsException.
    box = z.Int("box_state")
    configure = z.If(box == -2, -1, box)
    error = z.If(box == -2, 0, 1)
    prove(
        "reconfiguration preserves the published value on error",
        [box >= -2, box <= 2],
        z.And((error == 1) == (configure == box), configure >= -1),
    )
    check(
        "exception tags for rejected HTTP, WebSocket and unconfigured transport operations",
        all(
            f'return "{tag}"' in source(path)
            for path, tag in [
                ("net/http/exception.cj", "WebSocketException"),
                ("net/http/exception.cj", "HttpException"),
                ("net/tls/common/tls_exception.cj", "TlsException"),
            ]
        )
        and 'throw TlsException("Lazy is not initialized.")' in source("net/tls/lazy.cj"),
    )
