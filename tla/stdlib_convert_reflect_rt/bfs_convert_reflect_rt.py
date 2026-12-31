"""Finite graph cross-check for ConvertReflectRt.tla, plus small interleavings."""
from collections import deque
from itertools import product
from typing import NamedTuple


def check(condition, reason):
    if not condition:
        raise AssertionError(reason)


class Parse(NamedTuple):
    base: int
    limit: int
    word: str = ""
    acc: int = 0
    sep: bool = False
    bad: bool = False

    def steps(self, fault):
        if self.bad or len(self.word) == 3:
            return
        for ch in "_0123":
            sep = ch == "_"
            if sep:
                bad = not self.word or self.sep
            else:
                d = int(ch)
                bad = (d >= self.base or self.acc > self.limit // self.base or
                       (fault != 1 and self.limit - self.acc * self.base < d))
            yield self._replace(word=self.word+ch, sep=sep, bad=bad,
                                acc=self.acc if sep or bad else self.acc*self.base+d)

    def safe(self):
        # Independent oracle: Python's base parser accepts internal separators.
        # A trailing separator may be pending but may not end a literal.
        try:
            n = int(self.word.removesuffix("_") or "0", self.base)
            valid = not self.word.startswith("_") and n <= self.limit
        except ValueError:
            valid = False
        return (self.bad != valid and (not valid or self.acc == n) and
                self.sep == self.word.endswith("_"))


class Reflect(NamedTuple):
    member: str
    abstract: bool
    missing: bool
    owner: bool
    arity: int
    argc: int
    compatible: bool
    pc: str = "lookup"

    def steps(self, fault):
        if self.pc == "lookup":
            if self.member == "ctor":
                ok = not (self.abstract or self.missing)
            elif self.member == "static":
                ok = self.owner and not self.missing
            else:
                ok = self.owner and not (self.abstract and self.missing)
            yield self._replace(pc="args" if ok else "deny")
        elif self.pc == "args":
            ok = self.compatible and (fault == 2 or self.arity == self.argc)
            yield self._replace(pc="invoke" if ok else "deny")

    def safe(self):
        deny = (not self.compatible or self.arity != self.argc or
                (self.member != "ctor" and not self.owner) or
                (self.member == "ctor" and self.abstract) or
                (self.missing and (self.abstract or self.member != "instance")))
        return self.pc in ("lookup", "args") or (self.pc == "deny") == deny


class Timer(NamedTuple):
    count: int
    pc: str = "queue"
    now: int = 0
    due: int = 1
    runs: int = 0
    enabled: bool = True
    frozen: int = -1
    cancels: int = 0

    def steps(self, fault):
        if self.enabled:
            yield self._replace(enabled=False, frozen=self.runs, cancels=self.cancels+1)
        if self.now < 4 and self.pc != "done":
            yield self._replace(now=self.now+1)
        end = self._replace(pc="done")
        if self.pc == "queue":
            if not self.enabled:
                yield end
            elif self.now >= self.due:
                yield self._replace(pc="worker")
        elif self.pc == "worker":
            if self.enabled or fault == 3:
                yield self._replace(pc="task", runs=self.runs+1)
            else:
                yield end
        elif self.pc == "task":
            yield self._replace(pc="reload") if self.runs < self.count or fault == 4 else end
        elif self.pc == "reload":
            yield self._replace(pc="check", due=self.now+1) if self.enabled else end
        elif self.pc == "check":
            yield self._replace(pc="add") if self.enabled else end
        elif self.pc == "add":
            yield self._replace(pc="queue")

    def safe(self):
        return (0 <= self.runs <= self.count and self.cancels == int(not self.enabled)
                and self.frozen == (-1 if self.enabled else self.runs)
                and (self.pc not in ("worker", "task") or self.now >= self.due)
                and (self.pc in ("task", "done") or self.runs < self.count))


class Memory(NamedTuple):
    ret: int
    result: str = "pending"

    def steps(self, fault):
        if self.result == "pending":
            outcome = ("bytes" if self.ret >= 0 else "open" if self.ret == -1 else
                       "value" if self.ret == -2 and fault != 5 else "unknown")
            yield self._replace(result=outcome)

    def safe(self):
        return self.result in ("pending", ("unknown","value","open","bytes","bytes","bytes")[self.ret+3])


class Float(NamedTuple):
    length: int
    nonzero: bool
    zero_low: bool
    negative: bool
    route: str = "scan"

    def steps(self, fault):
        if self.route == "scan":
            if self.length > 19 and fault != 6:
                route = "original"
            elif self.zero_low:
                route = "-zero" if self.negative else "+zero"
            else:
                route = "convert"
            yield self._replace(route=route)

    def safe(self):
        if self.route == "scan":
            return True
        if self.length >= 20:
            return self.route == "original"
        expected = "convert" if self.nonzero else ("-zero" if self.negative else "+zero")
        return self.route == expected


class Rune(NamedTuple):
    code: int
    pc: str = "hex"

    def steps(self, fault):
        if self.pc == "hex":
            invalid = self.code > 0x10ffff or (fault != 7 and 0xd800 <= self.code <= 0xdfff)
            yield self._replace(pc="reject" if invalid else "scalar")

    def safe(self):
        try:
            chr(self.code).encode("utf-8")
            expected = "scalar"
        except (ValueError, UnicodeEncodeError):
            expected = "reject"
        return self.pc in ("hex", expected)


class Profile(NamedTuple):
    opened: bool
    success: bool
    pc: str = "open"
    closed: bool = False

    def steps(self, fault):
        if self.pc == "open":
            yield self._replace(pc="action" if self.opened else "error")
        elif self.pc == "action":
            yield self._replace(pc="return" if self.success else "error",
                                closed=self.success or fault != 8)

    def safe(self):
        return self.pc in ("open", "action") or (
            self.closed == self.opened and (self.pc == "return") == (self.opened and self.success))


class Publication(NamedTuple):
    """Two getOrPublish readers, allowing both to miss before either CAS."""
    slot: int = 0
    readers: tuple = (-1, -1)  # -1 initial, 0 prepared, positive returned identity

    def steps(self, fault):
        for i, result in enumerate(self.readers):
            if result > 0:
                continue
            slot = self.slot
            if result == 0:
                slot = slot or i+1
            value = i+1 if fault == 9 and result == 0 else slot
            readers = list(self.readers)
            readers[i] = value
            yield Publication(slot, tuple(readers))

    def safe(self):
        return all(v <= 0 or v == self.slot for v in self.readers)


class Group(NamedTuple):
    """Serialized launch/cancelAll, completion queue, single result consumer."""
    launched: int = 0
    cancelled: bool = False
    requested: int = 0
    completed: int = 0
    consumed: int = 0
    unconsumed: int = 0

    def steps(self, fault):
        if self.launched < 3:
            yield self._replace(launched=self.launched+1, unconsumed=self.unconsumed+1,
                                requested=self.requested+int(self.cancelled and fault != 10))
        if not self.cancelled:
            yield self._replace(cancelled=True, requested=self.launched)
        if self.completed < self.launched:
            yield self._replace(completed=self.completed+1)
        if self.consumed < self.completed:
            yield self._replace(consumed=self.consumed+1, unconsumed=self.unconsumed-1)

    def safe(self):
        return (0 <= self.consumed <= self.completed <= self.launched and
                self.unconsumed == self.launched-self.consumed and
                self.requested == (self.launched if self.cancelled else 0))


def explore(initial, fault=0):
    todo = deque(initial)
    parent = dict.fromkeys(initial)
    generated = len(initial)
    while todo:
        state = todo.popleft()
        if not state.safe():
            trace = []
            while state is not None:
                trace.append(state)
                state = parent[state]
            return len(parent), generated, trace[::-1]
        for nxt in state.steps(fault):
            generated += 1
            if nxt not in parent:
                parent[nxt] = state
                todo.append(nxt)
    return len(parent), generated, []


def run():
    booleans = (False, True)
    graphs = [
        ([Parse(b,m) for b,m in product((2,3),(3,4,7))], [1]),
        ([Reflect(*fields) for fields in product(("instance","static","ctor"), booleans,
            booleans, booleans, range(3), range(3), booleans)], [2]),
        ([Timer(i) for i in range(1,4)], [3,4]),
        ([Memory(i) for i in range(-3,3)], [5]),
        ([Float(n, m != 0, (m % (1<<64)) == 0, neg)
          for n, m, neg in product((1,19,20,21), (0,1,1<<64), booleans) if m < 10**n], [6]),
        ([Rune(n) for n in (0,0xd7ff,0xd800,0xdfff,0xe000,0x10ffff,0x110000)], [7]),
        ([Profile(*pair) for pair in product(booleans,repeat=2)], [8]),
        ([Publication()], [9]), ([Group()], [10])]
    distinct = generated = 0
    for initial, faults in graphs:
        name = type(initial[0]).__name__
        n, edges, trace = explore(initial)
        check(not trace, f"{name}: {trace}")
        if faults[0] <= 8:
            distinct += n
            generated += edges
        print(f"[BFS] {name}: {n} distinct, {edges} generated")
        for fault in faults:
            _, _, trace = explore(initial, fault)
            check(len(trace) > 1, f"undetected fault {fault}")
            print(f"[NEG] BFS fault {fault} caught in {len(trace)-1} steps: {trace[-1]}")
    return distinct, generated


if __name__ == "__main__":
    print("TLA graphs (distinct, generated)", run())
