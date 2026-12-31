"""Independent explicit-state search, finite oracles, and mutation checks."""
from collections import deque
from itertools import product
from typing import NamedTuple


class Violation(AssertionError):
    pass


def require(condition, message):
    if not condition:
        raise Violation(message)


def explore(seeds, step, invariant):
    """Count each unique vertex once. Check progress by eliminating sinks.

    No stuttering edges here. Every maximal path must end at a legal terminal,
    so even an optional infinite non-stuttering loop is an error.
    """
    queue = deque(seeds)
    seen = set(queue)
    parents = {}
    degree = {}
    sinks = deque()
    while queue:
        state = queue.popleft()
        terminal = invariant(state)
        children = list(step(state))
        if not children:
            require(terminal, f"deadlock {state}")
            sinks.append(state)
        degree[state] = len(children)
        for child in children:
            parents.setdefault(child, []).append(state)
            if child not in seen:
                seen.add(child)
                queue.append(child)
    while sinks:
        state = sinks.popleft()
        for parent in parents.get(state, ()):
            degree[parent] -= 1
            if degree[parent] == 0:
                sinks.append(parent)
    require(not any(degree.values()), "reachable non-stuttering cycle")
    return len(seen)


class Worker(NamedTuple):
    gen: int = 0
    version: int = 0
    current: int = 0                 # committed generation
    pending: int = 0
    phase: str = "idle"
    job: tuple = (0, 0)              # generation, captured version
    stopped: bool = False
    last_close: int = 0
    invalid: bool = False
    owner: int = 0                   # committed unit identity
    other: int = 0
    allocated: frozenset = frozenset()
    diagnostics: int = 0
    emitted: bool = False
    at_send: tuple = (0, 0)
    accepted: int = 0
    polled: bool = False


def workers(max_gen, fault=""):
    coverage = set()

    def successors(w):
        edit = w._replace
        t, v = w.job
        obsolete = w.stopped or w.gen > t
        if not w.stopped:
            yield edit(stopped=True, pending=0)
            if w.gen < max_gen:
                g = w.gen + 1
                pending = w.pending if fault == "drop" and w.pending else g
                yield edit(gen=g, version=w.version + 1, pending=pending,
                           invalid=w.invalid and fault != "forget")
                if w.version:
                    yield edit(gen=g, version=0, last_close=g, invalid=True,
                               pending=pending, diagnostics=0)
        if w.phase == "idle":
            if w.stopped:
                yield edit(phase="joined", owner=0, allocated=frozenset())
            elif w.pending:
                choices = [w.pending if w.version else 0]
                if w.owner and w.version and not w.invalid:
                    choices.append(w.owner)
                for handle in choices:
                    yield edit(phase="macro", job=(w.pending, w.version), pending=0,
                               emitted=False, polled=False, other=handle,
                               allocated=w.allocated.union([handle] if handle else []))
        elif w.phase == "macro":
            if obsolete and w.gen >= t + 2:
                coverage.add("storm")
            yield edit(phase="retire" if obsolete and fault != "spin" else "check",
                       polled=True, accepted=0 if obsolete else t)
        elif w.phase == "check":
            if obsolete and fault != "stale":
                yield edit(phase="retire")
            else:
                require(t >= w.current, "snapshot regression")
                yield edit(phase="notify", current=t, owner=w.other, other=w.owner,
                           accepted=0 if w.stopped else w.gen, invalid=False)
        elif w.phase == "notify":
            publish = bool(v and (not obsolete or fault == "publish"))
            if obsolete and w.last_close > t and v == w.version and v:
                coverage.add("reopened")
            yield edit(phase="retire", emitted=publish,
                       at_send=(w.gen if not w.stopped else 0, w.version) if publish else (0, 0),
                       diagnostics=t if publish else w.diagnostics)
        elif w.phase == "retire":
            if w.owner and w.owner == w.other:
                coverage.add("shared")
            free = (w.other != w.owner and fault != "leak") or fault == "double"
            yield edit(phase="idle", other=0,
                       allocated=w.allocated.difference([w.other]) if free else w.allocated)

    def invariant(w):
        t, v = w.job
        require(0 <= w.current <= w.gen and t <= w.gen, "future generation")
        require(not w.pending or w.pending == w.gen, "coalescing")
        require(w.invalid == (w.current < w.last_close), "lost close")
        require(w.allocated == {w.owner, w.other} - {0}, "unit ownership")
        if w.phase == "check":
            require(w.polled and w.accepted == t, "missed cancellation")
        if w.phase == "notify":
            require(w.current == t == w.accepted, "stale commit")
        if w.emitted:
            require(w.job == w.at_send and v > 0, "stale publication")
        require(w.version or not w.diagnostics, "uncleared diagnostics")
        if not w.stopped and w.current < w.gen:
            require(w.pending or (w.phase != "idle" and t == w.gen), "lost latest")
        if w.phase == "idle" and not w.pending and not w.stopped:
            require(w.gen == w.current, "uncommitted stable state")
            if w.version:
                require(w.diagnostics == w.gen and w.owner, "missed diagnostic")
            else:
                require(not w.allocated, "closed overlay still alive")
        if w.phase == "joined":
            require(w.stopped and not w.allocated, "shutdown leak")
            return True
        return False

    count = explore([Worker()], successors, invariant)
    require(coverage == {"storm", "shared", "reopened"}, "LSP coverage")
    return count


def scheduler(jobs, fault=""):
    # ready, running and completed are disjoint bit sets. Incremental
    # indegree wakeups are checked against the full predecessor relation.
    deps = (0, 0, 0, 3, 12)
    tasks = range(5)

    def step(state):
        ready, busy, done = state
        for i in tasks:
            bit = 1 << i
            if ready & bit and (busy.bit_count() < jobs or fault == "cap"):
                yield ready ^ bit, busy | bit, done
            if busy & bit:
                wake = sum(1 << j for j in tasks if deps[j] & ~done == bit)
                yield ready | (0 if fault == "starve" else wake), busy ^ bit, done | bit

    def check(state):
        ready, busy, done = state
        require(busy.bit_count() <= jobs, "worker cap")
        require(not (busy & done or ready & (busy | done)), "duplicate task")
        for i, needs in enumerate(deps):
            eligible = needs & done == needs
            require(bool((ready | busy | done) & (1 << i)) == eligible, "ready frontier")
        return done == 31

    return explore([(7, 0, 0)], step, check)


def cache(fault=""):
    # A bit denotes a difference from the persisted product. First eight
    # describe input/output values, remaining four deny reuse independently.
    def step(state):
        mask, result, build = state
        if result is None:
            key = tuple((i, (mask >> i) & 1) for i in range(8)
                        if not (fault == "omit" and i == 2))
            yield mask, (mask < 256 and not any(v for _, v in key) and fault != "miss"), build
        elif not result and build is None:
            for outcome, denied in (("ok", 0), ("failed", 1024), ("missing", 512)):
                yield (0 if fault == "retain" else denied), None, outcome

    def check(state):
        mask, result, build = state
        if result is not None:
            require(result == (mask == 0), "cache equivalence")
            if build:
                require(result == (build == "ok"), "cache after rebuild")
            return result or bool(build)
        return False

    return explore(((m, None, None) for m in range(4096)), step, check)


def content_inputs():
    """Compare the length-framed pre-hash encoding with structured inputs."""
    def frame(parts):
        return b"".join(str(len(part)).encode() + b":" + part for part in parts)

    samples = (b"", b"a", b"b", b"a b", b":", b"1:a", b"a\x00b", "包".encode())
    encodings = {}
    for length in range(4):
        for args in product(samples, repeat=length):
            encoded = frame(args)
            require(encodings.setdefault(encoded, args) == args, "argv boundary loss")

    def package(rows):
        return sorted(frame((name, data)) for name, data, mtime in rows
                      if name.endswith(b".cj") and not name.endswith(b"_test.cj"))

    first = (b"a.cj", b"abc", 5)
    second = (b"b.cj", b"def", 6)
    baseline = package([first, second])
    require(package([second, (b"a.cj", b"abc", 7), (b"x_test.cj", b"x", 1)]) == baseline,
            "timestamp, test exclusion or order caused false miss")
    for edit in [(b"a.cj", b"abd", 5), (b"x.cj", b"abc", 5)]:
        require(package([edit, second]) != baseline, "same-size edit or rename missed")
    require(package([(b"a.cj", b"def", 5), (b"b.cj", b"abc", 6)]) != baseline,
            "source names lost")
    print(f"[INPUTS] {len(encodings)} framed argv sequences, source edits and permutations")


def manifests(fault=""):
    # tmp=None before stage, tmp=0 after atomic rename. A malformed or
    # absent sidecar never contributes its ID.
    def step(state):
        binary, side, tmp, result = state
        if result is not None:
            return
        if binary == 1:
            yield 2, side, tmp, None
        if tmp is None:
            yield binary, side, binary, None
        elif tmp:
            yield binary, tmp, 0, None
        digest = side if fault == "sidecar" else binary
        yield binary, side, tmp, (digest, side if side == binary else 0)

    def check(state):
        binary, side, tmp, result = state
        if result is not None:
            digest, ident = result
            require(digest == binary, "stale digest")
            require(ident == (binary if side == binary else 0), "sidecar trust")
            return True
        return False

    return explore(((1, h, None, None) for h in range(4)), step, check)


def graphs(n):
    rows = range(1 << n)
    return product(rows, repeat=n)


def closure(rows):
    # Independent positive-length BFS, deliberately no reflexive seed.
    found = []
    for frontier in rows:
        visited = 0
        while frontier:
            first = frontier & -frontier
            visited |= first
            frontier = (frontier | rows[first.bit_length()-1]) & ~visited
        found.append(visited)
    return found


def map_search(fault=""):
    def step(state):
        edges, k, paths, _ = state
        if k < 3:
            via = 1 << k
            new = tuple(p | paths[k] if p & via and fault != "cycle" else p for p in paths)
            top = ()
            if k == 2 and fault != "rank":
                scores = []
                for i, row in enumerate(edges):
                    incoming = sum(bool(r & (1 << i)) for j, r in enumerate(edges) if j != i)
                    outgoing = (row & ~(1 << i)).bit_count()
                    scores.append((-incoming-outgoing, -incoming, i))
                top = tuple(item[-1] for item in sorted(scores)[:2])
            yield edges, k+1, new, top

    def check(state):
        edges, k, paths, top = state
        if k == 3:
            require(list(paths) == closure(edges), "path closure")
            pairs = {(i, j) for i, j in product(range(3), repeat=2) if i != j and edges[i] >> j & 1}
            def score(i):
                return sum(i in p for p in pairs), sum(b == i for a, b in pairs), -i
            require(len(set(top)) == 2 and all(score(top[0]) > score(top[1]) > score(j)
                    for j in set(range(3)) - set(top)), "coupling order")
            return True
        return False

    return explore(((e, 0, e, ()) for e in graphs(3)), step, check)


def tarjan(rows):
    """Iterative low-link algorithm corresponding to findTarjanCycles."""
    n = len(rows)
    index = [-1] * n
    low = [0] * n
    active = [False] * n
    stack, cycles = [], []
    serial = 0
    for root in range(n):
        if index[root] >= 0:
            continue
        frames = [(root, rows[root])]
        while frames:
            u, remaining = frames[-1]
            if index[u] < 0:
                low[u] = index[u] = serial
                serial += 1
                stack.append(u)
                active[u] = True
            if remaining:
                bit = remaining & -remaining
                w = bit.bit_length() - 1
                frames[-1] = (u, remaining ^ bit)
                if index[w] < 0:
                    frames.append((w, rows[w]))
                elif active[w]:
                    low[u] = min(low[u], index[w])
                continue
            frames.pop()
            if frames:
                parent = frames[-1][0]
                low[parent] = min(low[parent], low[u])
            if low[u] == index[u]:
                members = []
                while True:
                    w = stack.pop()
                    members.append(w)
                    active[w] = False
                    if w == u:
                        break
                if len(members) > 1 or rows[u] & (1 << u):
                    cycles.append(tuple(sorted(members)))
    return sorted(cycles)


def map_oracles():
    for rows in graphs(4):
        reach = closure(rows)
        expected = {tuple(j for j in range(4) if reach[i] >> j & reach[j] >> i & 1)
                    for i in range(4) if reach[i] >> i & 1}
        require(tarjan(rows) == sorted(expected), f"Tarjan mismatch {rows}")

    # Include ties, stable same-name overloads and limit > number of rows.
    # Tuple fields are lines, cc, package, name, input position.
    for values in product((1, 2), repeat=6):
        symbols = [(values[2*i], values[2*i+1], pkg, name, i)
                   for i, (pkg, name) in enumerate([("b", "x"), ("a", "y"), ("a", "y")])]
        for first, second in ((0, 1), (1, 0)):
            order = sorted(symbols, key=lambda x: (-x[first], -x[second], x[2], x[3]))
            for limit in (1, 2, 10):
                prefix = order[:limit]
                require(len(prefix) == min(limit, len(symbols)), "hotspot truncation")
                for x in prefix:
                    better = [y for y in symbols if y[first] > x[first] or
                              (y[first] == x[first] and (y[second] > x[second] or
                               (y[second] == x[second] and y[2:] < x[2:])))]
                    require(len(better) == prefix.index(x), "symbol order")
    print("[MAP] Tarjan vs mutual reachability on 65536 graphs, symbol top-k and stable ties")


def run(max_gen, jobs):
    suites = {
        "LSP": (lambda f: workers(max_gen, f), "drop forget spin stale publish leak double"),
        "queue": (lambda f: scheduler(jobs, f), "cap starve"),
        "cache": (cache, "omit miss retain"),
        "plugin": (manifests, "sidecar"),
        "map": (map_search, "cycle rank"),
    }
    total = 0
    for name, (search, mutants) in suites.items():
        count = search("")
        total += count
        for fault in mutants.split():
            try:
                search(fault)
            except Violation as error:
                if str(error) in ("LSP coverage", "reachable non-stuttering cycle"):
                    raise
            else:
                raise AssertionError(f"surviving mutant {fault}")
        print(f"[BFS] {name} {count} states, rejected {mutants}")
    content_inputs()
    map_oracles()
    return total


if __name__ == "__main__":
    print(f"[BFS] {run(5, 2)} distinct states")
