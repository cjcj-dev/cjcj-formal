"""Exhaust the three disjoint state spaces in BufferedStreamSeek.tla."""
from collections import deque
from dataclasses import dataclass, replace

CAP, LIMIT = 2, 4
SOURCE = bytes(range(1, LIMIT + 1))
PARTS = (b"", SOURCE[:2], b"", SOURCE[2:], b"")


def seeks(pos, size):
    for origin, base in (("Begin", 0), ("Current", pos), ("End", size)):
        for delta in (range(LIMIT + 2) if origin == "Begin" else (-1, 0, 1)):
            if base + delta <= LIMIT + 1:
                yield origin, delta, base + delta


def target(origin, delta, physical, end):
    if origin == "Current":
        return physical + delta
    if origin == "End":
        return end + delta
    return delta


def queries(physical, end, unread, pos, size):
    old = target("Current", 0, physical, end)
    length = target("End", 0, old, end)
    restored = length if old == length else target("Begin", old, length, end)
    return (restored, old - unread, length, length - (old - unread)) == (
        physical, pos, size, size - pos)


@dataclass(frozen=True)
class Input:
    phys: int = 0
    pos: int = 0
    buf: bytes = b""
    cur: int = 0
    avail: int = 0
    todo: int = 0
    bad: bool = False

    def safe(self):
        u = max(0, self.avail)
        return (not self.bad and 0 <= self.todo <= 3 and 0 <= self.pos <= LIMIT + 1
                and -1 <= self.avail <= CAP and 0 <= self.cur <= len(self.buf) <= CAP
                and self.cur + u <= len(self.buf)
                and (self.avail != -1 or self.phys >= len(SOURCE))
                and queries(self.phys, len(SOURCE), u, self.pos, len(SOURCE))
                and self.buf[self.cur:self.cur + u] == SOURCE[self.pos:self.pos + u])

    def take(self, data, **updates):
        n = len(data)
        return replace(self, todo=self.todo - n, pos=self.pos + n,
                       bad=data != SOURCE[self.pos:self.pos + n], **updates)

    def next(self, fault):
        if self.todo:
            if self.avail > 0:
                n = min(self.avail, self.todo)
                yield "copy", self.take(self.buf[self.cur:self.cur + n],
                                        cur=self.cur + n, avail=self.avail - n)
            elif self.phys >= len(SOURCE):
                yield "EOF", replace(self, todo=0, avail=-1)
            elif self.todo >= CAP:
                data = SOURCE[self.phys:self.phys + self.todo // CAP * CAP]
                yield "direct", self.take(data, phys=self.phys + len(data))
            else:
                data = SOURCE[self.phys:self.phys + CAP]
                yield "fill", replace(self, buf=data, cur=0, avail=len(data),
                                      phys=self.phys + len(data))
            return
        for n in (1, 2, 3):
            yield f"read({n})", self if self.avail == -1 else replace(self, todo=n)
        for origin, delta, want in seeks(self.pos, len(SOURCE)):
            move = delta
            if origin == "Current" and fault != "omitUnread":
                move -= max(0, self.avail)
            p = target(origin, move, self.phys, len(SOURCE))
            # Failure leaves both physical and buffered state untouched.
            t = replace(self, bad=want >= 0) if p < 0 else replace(
                self, phys=p, pos=want, cur=0, avail=self.avail if fault == "stale" else 0)
            yield f"{origin}({delta})", t


def resize(data, size):
    return data[:size].ljust(size, b"\0")


@dataclass(frozen=True)
class Output:
    data: bytes = b""
    start: int = 0
    length: int = 0
    pending: bytes = b""
    closed: bool = False
    ref: bytes = b""
    pos: int = 0
    bad: bool = False

    def append(self, data):
        n = max(self.length, 0)
        return replace(self, data=resize(self.data, self.start + n) + data,
                       length=n + len(data))

    def flush(self):
        return replace(self.append(self.pending), pending=b"") if self.pending else self

    def safe(self):
        t = self.flush()
        return (not self.bad and self.start == self.pos and 0 <= self.pos <= LIMIT + 1
                and self.start + self.length == len(self.data) and len(self.ref) <= LIMIT
                and len(self.pending) <= CAP and not (self.closed and self.pending)
                and t.data == self.ref
                and queries(t.start, t.start + t.length, 0, self.pos, len(self.ref)))

    def next(self, fault):
        if self.closed:
            yield "closed", self
            return
        for q in (bytes([1]), bytes([2]), bytes([1, 2]), bytes([2, 1, 2])):
            ref = self.ref.ljust(self.pos, b"\0") + q
            if len(ref) > LIMIT:
                continue
            if len(q) < CAP and len(self.pending) + len(q) <= CAP:
                t = replace(self, pending=self.pending + q)
            elif len(q) >= CAP:
                t = self.flush().append(q)
            else:
                t = replace(self.flush(), pending=q)
            yield f"write({q.hex()})", replace(t, ref=ref)
        yield "flush", self.flush()
        yield "close", replace(self.flush(), closed=True)
        t = self if fault == "skipFlush" else self.flush()
        for origin, delta, want in seeks(self.pos, len(self.ref)):
            p = target(origin, delta, t.start, t.start + t.length)
            result = replace(t, bad=want >= 0) if p < 0 else replace(
                t, start=p, length=t.length if fault == "moveEnd" else t.length + t.start - p,
                pos=want, bad=bool(t.pending))
            yield f"{origin}({delta})", result
        if not self.pending:
            for k in (1, 2):
                n = min(k, max(self.length, 0))
                got = self.data[self.start:self.start + n]
                want = self.ref[self.pos:self.pos + k]
                yield f"read({k})", replace(self, start=self.start + n, length=self.length - n,
                                           pos=self.pos + len(want), bad=got != want)
            for n in range(LIMIT + 1):
                yield f"setLength({n})", replace(
                    self, data=resize(self.data, n), start=min(self.start, n),
                    length=n - min(self.start, n), ref=resize(self.ref, n), pos=min(self.pos, n))


@dataclass(frozen=True)
class Chain:
    ix: int = 0
    off: int = 0
    got: bytes = b""

    def safe(self):
        part = PARTS[self.ix] if self.ix < len(PARTS) else b""
        return (0 <= self.ix <= len(PARTS) and 0 <= self.off <= len(part)
                and self.got == b"".join(PARTS[:self.ix]) + part[:self.off])

    def next(self, fault):
        if self.ix == len(PARTS):
            yield "EOF", self
            return
        tail = PARTS[self.ix][self.off:]
        if not tail:
            yield "advance", Chain(self.ix + 1, 0, self.got)
        for n in range(1, min(2, len(tail)) + 1):
            yield f"part({n})", Chain(self.ix + (fault == "skipPart"), self.off + n,
                                      self.got + tail[:n])


def explore(initial, fault="none"):
    queue = deque([(initial, ())])
    seen = {initial}
    while queue:
        state, path = queue.popleft()
        if not state.safe():
            trace = " -> ".join(path)
            if fault == "none":
                raise AssertionError(f"{trace} reached {state}")
            print(f"[NEG] BFS {fault} caught by {trace}")
            return
        for label, successor in state.next(fault):
            if successor not in seen:
                seen.add(successor)
                queue.append((successor, path + (label,)))
    if fault != "none":
        raise AssertionError(f"undetected mutation {fault}")
    print(f"[BFS] {type(initial).__name__} exhausted {len(seen)} states")
    return len(seen)


def main():
    count = sum(explore(s) for s in (Input(), Output(), Chain()))
    for initial, fault in ((Input(), "omitUnread"), (Input(), "stale"),
                           (Output(), "skipFlush"), (Output(), "moveEnd"),
                           (Chain(), "skipPart")):
        explore(initial, fault)
    return count


if __name__ == "__main__":
    main()
