"""Finite reference semantics and breadth-first exploration for FrontendLltext."""
from collections import deque
from itertools import product
from typing import NamedTuple
import re

CONTROLS = {"order": "PhaseOrder", "gate": "FailClosed", "tool": "FailClosed",
            "slash": "RoundTrip", "slot": "Metadata"}
ALPHABET = bytes([0, 10, 31, 32, 34, 36, 45, 46, 48, 57, 65, 92, 95, 97, 126, 127, 255])
IDENT = re.compile(rb'[-a-zA-Z$._][-a-zA-Z$._0-9]*')
HEX = b"0123456789ABCDEF"


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def escape(raw, fault="none"):
    buf = bytearray()
    for b in raw:
        if b < 32 or b > 126 or b == 34 or (b == 92 and fault != "slash"):
            buf.extend((92, HEX[b >> 4], HEX[b & 15]))
        else:
            buf.append(b)
    return bytes(buf)


def legal(b):
    return 65 <= b <= 90 or 97 <= b <= 122 or 48 <= b <= 57 or b in b'-.$_'


def quote(raw):
    if raw and not 48 <= raw[0] <= 57 and all(map(legal, raw)):
        return raw
    return b'"' + escape(raw) + b'"'


def decode(wire):
    # A strict independent scanner. Malformed output maps to None.
    result = bytearray()
    i = 0
    while i < len(wire):
        b = wire[i]
        if b == 92:
            pair = wire[i+1:i+3]
            if len(pair) != 2 or any(c not in b'0123456789ABCDEF' for c in pair):
                return None
            result.append(int(pair, 16))
            i += 3
        elif 32 <= b <= 126 and b != 34:
            result.append(b)
            i += 1
        else:
            return None
    return bytes(result)


def unquote(wire):
    if len(wire) >= 2 and wire[0] == wire[-1] == 34:
        return decode(wire[1:-1])
    return wire if IDENT.fullmatch(wire) else None


class Front(NamedTuple):
    request: int
    lower: bool
    todo: tuple
    trace: tuple = ()
    failed: int = 0
    closed: bool = False

    def steps(self, fault):
        if not self.todo:
            return
        i, *rest = self.todo
        if fault == "order" and i == 4:
            i = 6
        trace = self.trace + (i,)
        for signal in ("ok", "false", "diagnostic"):
            failure = signal != "ok"
            stop = failure and not (fault == "gate" and signal == "diagnostic"
                                    or fault == "tool" and self.closed and i == 13)
            todo = () if stop else tuple(rest)
            closed = not todo or self.request >= 16 and todo[0] >= 13
            yield Front(self.request, self.lower, todo, trace,
                        self.failed or (len(trace) if failure else 0), closed)

    def violation(self):
        if self.failed and (self.todo or not self.closed or len(self.trace) != self.failed):
            return "FailClosed"
        # Rank-based oracle, independent of the list splice in initial().
        r = self.request
        required = set(range(-1, min(r, 14) + 1))
        if r >= 16:
            required = set(range(-1, 12 if r == 19 else 13))
            required.update({16: (13, 14), 17: (14,)}.get(r, ()))
        if self.lower and 11 in required:
            required.add(12)
        expected = tuple(sorted(required, key=lambda i: 23-i if self.lower and i in (11, 12) else i))
        n = len(self.trace)
        if self.trace != expected[:n] or (not self.failed and self.trace + self.todo != expected):
            return "PhaseOrder"
        if self.closed != (not self.todo or r >= 16 and n >= len(required - {13, 14})):
            return "PhaseOrder"


class Payload(NamedTuple):
    raw: bytes = b''
    wire: bytes = b''
    plain: bool = False

    def steps(self, fault):
        if len(self.raw) < 2:
            for b in ALPHABET:
                plain = legal(b) and (self.plain if self.raw else not 48 <= b <= 57)
                yield Payload(self.raw + bytes([b]), self.wire + escape([b], fault), plain)

    def violation(self):
        name = self.raw if self.plain else b'"' + self.wire + b'"'
        if (decode(self.wire) != self.raw or unquote(name) != self.raw
                or self.plain != bool(IDENT.fullmatch(self.raw))):
            return "RoundTrip"


class Metadata(NamedTuple):
    edges: tuple
    queue: tuple = (1,)
    pos: int = 0
    slots: tuple = (0, -1, -1)
    clean: bool = False

    def steps(self, fault):
        if self.clean:
            return
        if self.pos == len(self.queue):
            yield self._replace(clean=True, slots=(-1,)*3)
            return
        ref = self.edges[self.queue[self.pos]-1]
        q, slots = self.queue, list(self.slots)
        if ref and slots[ref-1] < 0:
            if fault != "slot":
                slots[ref-1] = len(q)
            q += (ref,)
        yield Metadata(self.edges, q, self.pos+1, tuple(slots))

    def violation(self):
        q = self.queue
        if len(set(q)) != len(q) or any(self.edges[i-1] not in (0,) + q for i in q[:self.pos]):
            return "Metadata"
        if self.clean:
            reachable = {1}
            for _ in self.edges:
                reachable.update({self.edges[i-1] for i in reachable} - {0})
            if set(q) != reachable or self.slots != (-1,)*3:
                return "Metadata"
        elif any(self.slots[node-1] != idx for idx, node in enumerate(q)):
            return "Metadata"


def initial(pipeline):
    for r, lower in product(range(20), (False, True)):
        end = (14, 12, 12, 12, 11)[r-15] if r >= 15 else r
        schedule = [-1]
        i = 0
        while i <= end:
            if pipeline[i] == 11 and lower:
                schedule.extend((12, 11))
                i += 2
            else:
                schedule.append(pipeline[i])
                i += 1
        if r == 16:
            schedule.append(13)
        if r in (16, 17):
            schedule.append(14)
        yield Front(r, lower, tuple(schedule))
    yield Payload()
    for edges in product(range(4), repeat=3):
        yield Metadata(edges)


def bfs(pipeline, fault="none"):
    queue = deque(initial(pipeline))
    seen = set(queue)
    successes = set()
    while queue:
        state = queue.popleft()
        violation = state.violation()
        if violation:
            require(CONTROLS.get(fault) == violation, (fault, violation, state))
            print(f"[NEG] BFS {fault} violates {violation} at {state}")
            return
        if isinstance(state, Front) and not state.todo and not state.failed:
            successes.add((state.request, state.lower))
        for successor in state.steps(fault):
            if successor not in seen:
                seen.add(successor)
                queue.append(successor)
    require(fault == "none", f"undetected mutation {fault}")
    require(len(successes) == 40, "missing successful route")
    print(f"[PASS] BFS {len(seen)} states, all 40 request/lowering combinations reach success")
    return len(seen)
