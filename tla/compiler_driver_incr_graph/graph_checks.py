"""Finite mirrors of the TLA+ actions, with independent result oracles."""
from collections import deque
from fnmatch import fnmatchcase
from itertools import permutations, product
from typing import NamedTuple


def check(ok, details):
    if not ok:
        raise AssertionError(details)


EMPTY = frozenset()
EVENTS = frozenset(range(1, 9))
USES = {1: {6, 3}, 2: {3}, 3: {5}, 5: {7}, 6: {2, 7}, 7: {6}}


class Cache(NamedTuple):
    seeds: frozenset
    seen: frozenset
    todo: frozenset
    phase: str = "diff"
    final: str = "old"
    pending: bool = False
    artifacts: str = "old"


def changes():
    # Compare old vs current signature and body fingerprints for decl 1,
    # body-only edits for 2 and 4, and package/args fallback.
    for fingerprints in product(range(2), repeat=4):
        seeds = frozenset(e for e, v in zip((1, 5, 6, 8), fingerprints) if v != 0)
        yield Cache(seeds, seeds, seeds)
    yield Cache(EVENTS, EVENTS, EVENTS)


def invalidate(s, fault):
    if s.phase in ("ok", "error"):
        return
    if s.todo:
        for e in s.todo:
            new = USES.get(e, EMPTY) - s.seen
            if fault == "oneHop" and e not in s.seeds:
                new = EMPTY
            yield s._replace(seen=s.seen | new, todo=(s.todo - {e}) | new)
        return
    yield s._replace(phase="error", pending=False,
                     final="new" if fault == "leak" and s.pending else s.final)
    if s.phase == "diff":
        yield s._replace(phase="codegen", final="absent")
    elif s.phase == "codegen":
        yield s._replace(phase="backend", pending=True, artifacts="partial")
    elif s.phase == "backend":
        yield s._replace(phase="copy")
    elif s.phase == "copy":
        yield s._replace(phase="commit", artifacts="new")
    elif s.phase == "commit" and s.pending:
        yield s._replace(phase="ok", final="new", pending=False)


def cache_problem(s):
    # Precomputed reachability per independent seed in this graph.
    cycle = {2, 3, 5, 6, 7}
    required = s.seeds | (cycle if s.seeds & (cycle | {1}) else EMPTY)
    if not s.todo <= s.seen <= required or not s.seeds <= s.seen:
        return "spurious invalidation"
    if not s.todo and s.seen != required:
        return "missing dependent"
    if (s.final == "new") != (s.phase == "ok") or (
            s.final != "absent" and s.artifacts != s.final):
        return "publication"
    if s.pending != (s.phase in ("backend", "copy", "commit")):
        return "pending"


class Pipeline(NamedTuple):
    cli: tuple
    lowering: bool
    reg: tuple = ()
    phase: str = "load"
    stage: int = 1
    cursor: int = 1
    log: tuple = ()
    saved: bool = False
    live: frozenset = EMPTY
    done: frozenset = EMPTY


PRIORITY = {1: 2, 2: 1, 3: 2}
MASK = {1: 15, 2: 5, 3: 11}
JOBS = frozenset(range(1, 6))
DEPS = {1: EMPTY, 2: EMPTY, 3: {1}, 4: {2}, 5: {1, 2, 3, 4}}


def registrations():
    for order in permutations(PRIORITY):
        for lowering in (False, True):
            yield Pipeline(order, lowering)


def dispatch(s, fault):
    if s.phase == "load":
        x = s.cli[len(s.reg)]
        pos = len(s.reg)
        while pos:
            delta = PRIORITY[s.reg[pos-1]] - PRIORITY[x]
            if delta < 0 or (delta == 0 and fault != "unstable"):
                break
            pos -= 1
        reg = s.reg[:pos] + (x,) + s.reg[pos:]
        yield s._replace(reg=reg, phase="hook" if len(reg) == 3 else "load")
    elif s.phase == "hook":
        if s.cursor == 4:
            yield s._replace(phase="batch" if s.stage == 4 else "hook", stage=s.stage+1,
                             cursor=1, saved=s.saved or s.stage == (4 if s.lowering else 2))
            return
        x = s.reg[s.cursor-1]
        step = s._replace(cursor=s.cursor+1)
        if MASK[x] & (1 << (s.stage-1)):
            step = step._replace(log=s.log + ((s.stage, x),))
            yield step._replace(phase="error")
        yield step
    elif s.phase in ("batch", "drain"):
        if s.phase == "batch" and len(s.live) < 2:
            for job in JOBS - s.live - s.done:
                if DEPS[job] <= s.done or (fault == "early" and job == 5):
                    yield s._replace(live=s.live | {job})
        for job in s.live:
            joined = s._replace(live=s.live - {job})
            yield joined._replace(done=s.done | {job}, phase="ok" if job == 5 else s.phase)
            yield joined._replace(phase="drain")
        if s.phase == "drain" and not s.live:
            yield s._replace(phase="error")


def pipeline_problem(s):
    order = sorted(s.cli, key=PRIORITY.get)
    if s.reg != tuple(sorted(s.cli[:len(s.reg)], key=PRIORITY.get)):
        return "unstable registration"
    expected = tuple((stage, x) for stage in range(1, 5) for x in order
                     if MASK[x] & (1 << (stage-1)))
    if s.log != expected[:len(s.log)] or (s.stage == 5 and s.log != expected):
        return "dispatch order"
    if s.saved != (s.stage > (4 if s.lowering else 2)):
        return "CJO phase"
    if any(DEPS[j] - s.done for j in s.live | s.done):
        return "dependency barrier"
    if len(s.live) > 2 or s.live & s.done or (s.phase in ("error", "ok") and s.live):
        return "join"
    if s.phase == "ok" and s.done != JOBS:
        return "unfinished jobs"


MODELS = {
    "IncrDepInvalidation": (changes, invalidate, cache_problem,
                            {"oneHop": "missing dependent", "leak": "publication"}),
    "PluginPhaseOrder": (registrations, dispatch, pipeline_problem,
                         {"unstable": "unstable registration", "early": "dependency barrier"}),
}


def bfs(model, fault="none"):
    initial, transitions, invariant, faults = MODELS[model]
    roots = set(initial())
    queue = deque((s, 0) for s in roots)
    seen = set(roots)
    outcomes = {"ok": set(), "error": set()}
    while queue:
        state, depth = queue.popleft()
        issue = invariant(state)
        if issue:
            check(issue == faults.get(fault), (issue, state))
            print(f"[NEG] BFS {model} caught {fault} at depth {depth} ({issue})")
            return
        successors = list(transitions(state, fault))
        if state.phase in outcomes:
            check(not successors, state)
            outcomes[state.phase].add(state[:2] if model == "PluginPhaseOrder" else state.seeds)
        else:
            check(successors, ("deadlock", state))
        for child in successors:
            if child not in seen:
                seen.add(child)
                queue.append((child, depth + 1))
    check(fault == "none", f"surviving mutant {fault}")
    check(all(len(x) == len(roots) for x in outcomes.values()), outcomes)
    print(f"[PASS] BFS {model} {len(seen)} states, success and failure from all {len(roots)} inputs")
    return len(seen)


def tarjan(deps):
    # ResolveDependence visits importer -> import, emitting SCCs on return.
    index, low, stack, groups = {}, {}, [], []

    def visit(u):
        index[u] = low[u] = len(index) + 1
        stack.append(u)
        for w in deps[u]:
            if w not in index:
                visit(w)
                low[u] = min(low[u], low[w])
            elif w in stack:
                low[u] = min(low[u], index[w])
        if low[u] == index[u]:
            start = stack.index(u)
            groups.append(stack[start:][::-1])
            del stack[start:]

    for u in range(len(deps)):
        if u not in index:
            visit(u)
    return groups


def packages():
    nodes = range(4)
    edges = list(permutations(nodes, 2))
    acyclic = 0
    for bits in range(1 << len(edges)):
        deps = [[] for _ in nodes]
        reach = [{i} for i in nodes]
        for k, (i, j) in enumerate(edges):
            if bits & (1 << k):
                deps[i].append(j)
                reach[i].add(j)
        for k, i in product(nodes, repeat=2):
            if k in reach[i]:
                reach[i].update(reach[k])
        groups = tarjan(deps)
        rank = {x: i for i, group in enumerate(groups) for x in group}
        check(sorted(sum(groups, [])) == list(nodes), groups)
        for i, j in edges:
            check((rank[i] == rank[j]) == (i in reach[j] and j in reach[i]), deps)
            check(j not in reach[i] or rank[j] <= rank[i], deps)
        acyclic += all(len(g) == 1 for g in groups)
    check(acyclic == 543, acyclic)
    print(f"[PASS] Tarjan SCC partition and dependency order, 4096 loop-free edge sets ({acyclic} DAGs)")


def revisions(mutant=False):
    # Inputs are immutable within each revision. Query definitions are fixed.
    # A dynamic read switches between two file hashes. A parity projection
    # permits changed inputs with unchanged output (early cutoff).
    cutoffs = 0
    for history in product(product(range(2), range(3), range(3)), repeat=3):
        values, changed, verified, reads = {}, {}, {}, {}
        for rev, inputs in enumerate(history, 1):
            for key, value in enumerate(inputs):
                if values.get(key) != value:
                    values[key], changed[key] = value, rev
            computed = set()

            def evaluate(key):
                if key < 3 or verified.get(key) == rev:
                    return values[key]
                if key in verified:
                    for dep in reads[key]:
                        evaluate(dep)
                        if changed[dep] > verified[key] + int(mutant):
                            break
                    else:
                        verified[key] = rev
                        return values[key]
                log = []

                def get(dep):
                    if dep not in log:
                        log.append(dep)
                    return evaluate(dep)

                result = get(1 + get(0)) % 2 if key == 3 else get(3) + get(3)
                if values.get(key) != result:
                    changed[key] = rev
                reads[key], values[key], verified[key] = log, result, rev
                computed.add(key)
                return result

            fresh = 2 * (inputs[1 + inputs[0]] % 2)
            if evaluate(4) != fresh:
                return False
            check(reads[3] == [0, 1 + inputs[0]] and reads[4] == [3], history)
            check((4 in computed) == (changed[3] == rev), history)
            cutoffs += computed == {3}
    check(cutoffs > 0, "no early cutoff exercised")
    return True


def options():
    # ReprocessObfuseOption fills unset toggles. Explicit false survives --all.
    flags = set()
    for all_on in (False, True):
        for toggles in product((None, False, True), repeat=5):
            normalized = tuple(all_on if x is None else x for x in toggles)
            check(any(normalized) == (True in toggles or (all_on and None in toggles)), toggles)
            flags.add(any(normalized))
    # Abstract target predicates as Booleans. Jobs=7, explicit APC=3, split=5.
    count = 0
    for obf in flags:
        for args in product((False, True), repeat=10):
            unsupported, lto, cov, file_out, explicit, bare, split, tls, opt, micro = args
            if unsupported or obf or lto or cov or file_out:
                width = 1
            elif explicit:
                width = 3
            elif bare:
                width = 7
            elif split:
                width = 5
            elif tls:
                width = 1
            elif opt:
                width = 24 if micro else 1
            else:
                width = 4
            # Declarative precedence, from default to strongest override.
            want = 4
            for enabled, value in [(opt, 1), (opt and micro, 24), (tls, 1), (split, 5),
                                   (bare, 7), (explicit, 3), (file_out, 1), (cov, 1),
                                   (lto, 1), (obf, 1), (unsupported, 1)]:
                if enabled:
                    want = value
            check(width == want, (obf, args))
            count += 1
    print(f"[PASS] obfuscation defaults and {count} APC precedence cases")


def apply_to(pattern, package):
    """The standalone glob contract, using one DP row per pattern prefix."""
    row = [True] + [False] * len(package)
    for token in pattern:
        prev = row
        row = [token == "*" and prev[0]]
        for j, char in enumerate(package, 1):
            if token == "*":
                row.append(prev[j] or row[-1])
            else:
                row.append(prev[j-1] and token in ("?", char))
    return row[-1]


def glob_cases():
    # Only the shared literal/?/* sublanguage of fnmatchcase is the oracle.
    def words(alphabet):
        return ["".join(chars) for size in range(5) for chars in product(alphabet, repeat=size)]

    packages = words("a.b") + ["std.collection", "std.类", "STD.io"]
    patterns = words("a.*?") + ["std.*", "std.?", "*.*", "**io"]
    for pattern, package in product(patterns, packages):
        check(apply_to(pattern, package) == fnmatchcase(package, pattern), (pattern, package))
    print(f"[PASS] {len(patterns) * len(packages)} standalone apply-to matches against fnmatchcase")


def auxiliary():
    packages()
    check(revisions(), "stale memo")
    check(not revisions(True), "late invalidation survived")
    print("[PASS] 5832 three-revision histories, dynamic read logs and early cutoff")
    print("[NEG] caught late changedAt comparison")
    options()
    glob_cases()
