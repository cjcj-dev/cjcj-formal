"""Independent explicit-state search for the TarZlibStream.cfg instance."""
from collections import Counter, deque
from dataclasses import dataclass, replace
from pathlib import Path
import re

CFG = Path(__file__).with_name("TarZlibStream.cfg").read_text()
HEADERS, INPUT, CHUNK, CAPACITY, OUTPUT = (
    int(re.search(rf"\b{key}\s*=\s*(\d+)", CFG)[1])
    for key in ("Headers", "Input", "Chunk", "Capacity", "Output")
)


@dataclass(frozen=True)
class Archive:
    phase: str = "Header"
    count: int = 0
    wire: int = 0
    blocks: int = 0
    size: int = 0
    left: int = 0
    pax: bool = False
    zeros: int = 0

    def steps(self, bug):
        if self.phase == "Header":
            yield replace(self, phase="Error")
            if not self.pax:
                yield replace(self, phase="Zero", wire=self.wire+512, zeros=1)
            if self.count == HEADERS:
                return
            sizes = [0, 1, 511, 512, 513]
            if self.pax and bug != "ignore PAX size":
                sizes = [513]
            if not self.pax and self.count + 1 < HEADERS:
                sizes.append(12)  # local extension
            for n in sizes:
                yield Archive("Data" if n else "Pad", self.count+1, self.wire+512,
                              self.blocks+1+(n+511)//512, n, n, n == 12)
        elif self.phase == "Data":
            yield replace(self, phase="Error")
            for k in {min(255, self.left), self.left}:  # read or drain
                yield replace(self, phase="Pad" if self.left == k else "Data",
                              wire=self.wire+k, left=self.left-k)
        elif self.phase == "Pad":
            padding = (-self.size) % 512
            if padding:
                yield replace(self, phase="Error")
            yield replace(self, phase="Header", size=0,
                          wire=self.wire + (0 if bug == "omit padding" else padding))
        elif self.phase == "Zero":
            yield replace(self, phase="Done", wire=self.wire+512,
                          zeros=1 if bug == "one end block" else 2)

    def check_step(self, nxt):
        if nxt.phase == "Error":
            return
        if self.phase == "Header" and self.pax:
            assert nxt.phase == "Data" and nxt.size == 513 and not nxt.pax, "local override"
        if self.phase == "Data":
            assert nxt.left < self.left and nxt.wire-self.wire == self.left-nxt.left

    def check(self):
        assert 0 <= self.left <= self.size and 0 <= self.count <= HEADERS
        assert not self.pax or (self.count < HEADERS and self.size in (0, 12))
        if self.phase in ("Data", "Pad"):
            assert (self.phase == "Data") == (self.left > 0)
            assert self.wire+self.left+(-self.size)%512 == 512*self.blocks
        if self.phase in ("Header", "Zero", "Done"):
            assert self.left == 0 and self.wire == (self.blocks+self.zeros)*512, "alignment"
        if self.phase == "Done":
            assert self.zeros == 2 and not self.pax


@dataclass(frozen=True)
class Stream:
    mode: str
    total: int
    phase: str = "Open"
    supplied: int = 0
    used: int = 0
    avail: int = 0
    cursor: int = 0
    made: int = 0
    sent: int = 0
    ended: bool = False

    def steps(self, bug):
        if self.phase == "Drain":
            yield replace(self, phase="Done", sent=self.sent+self.cursor, cursor=0)
        elif self.phase == "Open":
            if self.cursor:
                yield replace(self, cursor=0, sent=self.sent+self.cursor)
            if self.supplied < self.total:
                n = min(CHUNK, self.total-self.supplied)
                yield replace(self, phase="NoFlush", supplied=self.supplied+n, avail=n)
            elif self.total:
                yield replace(self, phase="Finish")
            else:
                yield replace(self, phase="Done" if self.mode == "deflate" else "Error")
        elif self.cursor == CAPACITY:
            yield replace(self, cursor=0, sent=self.sent+self.cursor)
        else:
            yield replace(self, phase="Error")  # Z_BUF_ERROR or native failure
            if bug == "retry stalled call":
                yield self
            room = min(CHUNK, CAPACITY-self.cursor, OUTPUT-self.made)
            for taken in range(self.avail+1):
                for put in range(room+1):
                    if self.phase == "Finish" and self.mode == "inflate" and not put:
                        continue
                    nxt = replace(self, used=self.used+taken, avail=self.avail-taken,
                                  made=self.made+put, cursor=self.cursor+put)
                    if taken and bug == "lost debit":
                        nxt = replace(nxt, used=self.used)
                    if bug == "premature end" or (nxt.used == self.total and
                            (self.phase == "Finish" or self.mode == "inflate")):
                        yield replace(nxt, phase="Drain", ended=True)
                    if taken or put:
                        if self.phase == "NoFlush" and not nxt.avail:
                            nxt = replace(nxt, phase="Open")
                        yield nxt

    def check_step(self, nxt):
        if self.phase == "Finish":
            assert nxt.phase in ("Finish", "Drain", "Error")
        if self.phase == nxt.phase == "Open":
            assert nxt.sent == self.sent+self.cursor and nxt.cursor == 0 and not nxt.ended
        if self.phase in ("NoFlush", "Finish") and self.cursor < CAPACITY and nxt.phase != "Error":
            assert nxt.used > self.used or nxt.made > self.made or nxt.ended, "stalled pump"
        assert not self.ended or nxt.ended

    def check(self):
        assert 0 <= self.avail <= CHUNK and 0 <= self.cursor <= CAPACITY
        assert 0 <= self.used <= self.supplied <= self.total
        assert self.used+self.avail == self.supplied, "input conservation"
        assert 0 <= self.sent <= self.made <= OUTPUT and self.sent+self.cursor == self.made
        if self.phase in ("Finish", "Drain", "Done"):
            assert self.used == self.total, "unconsumed input"
        if self.phase in ("Open", "NoFlush"):
            assert (self.phase == "Open") == (self.avail == 0)
        assert self.ended == (self.phase == "Drain" or (self.phase == "Done" and self.total > 0))
        if self.phase == "Done":
            assert self.cursor == 0 and (self.ended or self.mode == "deflate")


def explore(bug=None):
    queue = deque([Archive()] + [Stream(m, n) for m in ("inflate", "deflate") for n in (0, INPUT)])
    seen = set(queue)
    graph, indegree = {}, Counter()
    while queue:
        s = queue.popleft()
        s.check()
        terminal = s.phase in ("Error", "Done")
        graph[s] = set() if terminal else set(s.steps(bug))
        assert terminal or graph[s], f"deadlock at {s}"
        for t in graph[s]:
            t.check()
            s.check_step(t)
            indegree[t] += 1
            if t not in seen:
                seen.add(t)
                queue.append(t)
    # Remove stuttering at terminals. A cycle would refute fair termination.
    queue.extend(s for s in seen if not indegree[s])
    while queue:
        for t in graph[queue.popleft()]:
            indegree[t] -= 1
            if not indegree[t]:
                queue.append(t)
    assert not any(indegree.values()), "nonterminal cycle"
    for mode in ("deflate", "inflate"):
        assert any(isinstance(s, Stream) and s.mode == mode and s.ended and
                   s.phase == "Done" and s.sent > 0 for s in seen)
    assert any(isinstance(s, Archive) and s.pax and s.phase == "Header" for s in seen)
    assert any(isinstance(s, Archive) and s.phase == "Done" and s.count == HEADERS for s in seen)
    return len(seen)


def check_bfs():
    count = explore()
    print(f"[PASS] BFS {count} states, no deadlock or nonterminal cycle")
    for bug, violation in [("omit padding", "alignment"), ("one end block", "alignment"),
                           ("lost debit", "input conservation"), ("premature end", "unconsumed input"),
                           ("ignore PAX size", "local override"), ("retry stalled call", "stalled pump")]:
        try:
            explore(bug)
        except AssertionError as error:
            if str(error) != violation:
                raise
            print(f"[CONTROL] BFS caught {bug} ({violation})")
        else:
            raise AssertionError(f"surviving mutant {bug}")
    return count
