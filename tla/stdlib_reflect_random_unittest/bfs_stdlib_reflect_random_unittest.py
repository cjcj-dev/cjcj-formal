#!/usr/bin/env python3
"""Bounded, deterministic logic checks. No stdlib runtime or external packages."""
from collections import deque
from functools import lru_cache
from itertools import product
import re


class Violation(Exception):
    """A named property with a concrete counterexample."""


def check(ok, name, witness):
    if not ok:
        raise Violation(name, witness)


def negative(run, fault, expected):
    try:
        run(fault)
    except Violation as error:
        name, witness = error.args
        if name != expected:
            raise
        print(f"[CONTROL] {fault} violates {name} at {witness}")
        return
    raise RuntimeError(f"undetected mutation {fault}")


# random/random.cj:41-55,76-82,112-150,233-239,610-623.
N, M = 312, 156
MASK = (1 << 64) - 1
MATRIX = 0xB5026F5AA96619E9
SEEDS = (5489, 0, 1, 1 << 63, MASK)


def initialize(seed):
    raw = [seed]
    for i in range(1, N):
        x = raw[-1]
        raw.append((6364136223846793005 * (x ^ (x >> 62)) + i) & MASK)
    return raw


def temper(w):
    w ^= (w >> 29) & 0x5555555555555555
    w ^= (w << 17) & 0x71D67FFFEDA60000
    w ^= (w << 37) & 0xFFF7EEE000000000
    return w ^ (w >> 43)


def cached(seed, fault):
    raw = initialize(seed)
    cache = [0] * N
    index = N
    while True:
        if index >= N:
            for i in range(N):
                # In-place second half and final wrap read already updated words.
                y = (raw[i] & 0xFFFFFFFF80000000) | (raw[(i + 1) % N] & 0x7FFFFFFF)
                w = raw[(i + M) % N] ^ (y >> 1) ^ (-(y & 1) & MATRIX)
                raw[i] = w
                cache[i] = temper(w)
            index = 0
        yield cache[index]
        index += 1
        if fault == "early refill" and index == N - 1:
            index = N


def recurrence(seed, count):
    # Append-only specification, no cache, modular indices or split loops.
    x = initialize(seed)
    for i in range(count):
        y = (x[i] >> 31 << 31) + x[i + 1] % (1 << 31)
        x.append(x[i + M] ^ (y // 2) ^ (MATRIX if y % 2 else 0))
        yield temper(x[-1])


def streams(fault=None):
    result = {}
    for seed in SEEDS:
        a, b = cached(seed, fault), cached(seed, None)
        words = []
        for i, spec in enumerate(recurrence(seed, 3 * N)):
            word = next(a)
            check(word == next(b) == spec and 0 <= word <= MASK, "seed replay", (seed, i))
            words.append(word)
        result[seed] = words
    check(result[5489][0] == 14514284786278117030, "MT reference word", 5489)
    return result


# random/random.cj:305-475. Keep the source's inclusive endpoint and
# compare to a quotient-based half-open interval, including signed casts.
def threshold(maximum, upper, fault):
    if upper <= 0:
        return maximum if fault == "skip guard" else None
    if fault == "plain modulo":
        return maximum
    return maximum - (maximum % upper + 1) % upper


def accepts(r, limit, fault):
    return (fault == "allow negative" or r >= 0) and r <= limit


def ranges(fault=None):
    total = 0
    for bits, signed in product((3, 4, 8, 16, 32, 64), (False, True)):
        size = 1 << bits
        count = size >> signed
        minimum = count - size
        bounds = (range(minimum, count) if bits <= 8 else
                  sorted({minimum, 0, 1, 2, 3, count // 2 - 1, count // 2,
                          count // 2 + 1, count - 2, count - 1}))
        for upper in bounds:
            key = bits, signed, upper
            limit = threshold(count - 1, upper, fault)
            if upper <= 0:
                check(limit is None, "guard", key)
                continue
            copies = count // upper
            cut = copies * upper
            if bits <= 8:
                bins = [0] * upper
                for r in range(minimum, count):
                    if accepts(r, limit, fault):
                        check(r >= 0, "signed guard", (*key, r))
                        bins[r % upper] += 1
                check(bins == [copies] * upper, "equal preimages", (*key, bins))
            else:
                for r in {minimum, 0, limit, min(count - 1, limit + 1), count - 1}:
                    check(accepts(r, limit, fault) == (0 <= r < cut), "boundary", (*key, r))
            check(limit + 1 == cut and upper <= cut <= count, "complete blocks", key)
            total += 1
    return total


def retry_graphs(fault=None):
    """Reverse BFS from successful draws in the 8-bit analogue of the TLC model."""
    graphs_checked = longest = 0
    for count in (128, 256):
        for upper in range(1, count):
            limit = threshold(count - 1, upper, None)
            goals = [w for w in range(256)
                     if accepts(w if w < count else w - 256, limit, None)]
            for stride in range(1, 256, 2):
                step = 0 if fault == "zero stride" else stride
                distance = [0] * 256
                queue = deque(goals)
                for w in goals:
                    distance[w] = 1
                while queue:
                    w = queue.popleft()
                    prev = (w - step) % 256
                    if not distance[prev]:
                        distance[prev] = distance[w] + 1
                        queue.append(prev)
                check(all(distance), "no rejection cycle", (count, upper, step))
                longest = max(longest, max(distance))
                graphs_checked += 1
    return graphs_checked, longest


def samples(fault=None):
    total = longest = 0
    for seed, words in streams().items():
        for bits, signed in product((8, 16, 32, 64), (False, True)):
            size = 1 << bits
            count = size >> signed
            raw = [w % size for w in words]
            decoded = [w if w < count else w - size for w in raw]
            bounds = (range(1, count) if bits == 8 else
                      (1, 2, 3, count // 2 - 1, count // 2, count // 2 + 1, count - 2, count - 1))
            for upper in bounds:
                limit = threshold(count - 1, upper, fault)
                cut = count // upper * upper
                # Every starting cursor in two complete cache blocks. A third
                # block supplies lookahead; exhausting the budget is a failure.
                for start in range(2 * N):
                    key = seed, bits, signed, upper, start
                    pos = start
                    for draws in range(1, 65):
                        r = decoded[pos]
                        if accepts(r, limit, fault):
                            value = r % upper
                            check(raw[pos] < cut and 0 <= value < upper, "range", key)
                            check(pos == start + draws - 1, "cursor", key)
                            longest = max(longest, draws)
                            total += 1
                            break
                        check(raw[pos] >= cut, "first accepted", key)
                        if fault != "frozen retry":
                            pos += 1
                    else:
                        raise Violation("retry progress", key)
    check(longest > 1, "retry coverage", longest)
    return total, longest


# reflect/modifier_info.cj:25-59,113-140. The public predicate also
# recognizes sealed. Mut is distinct from the inverse immutable flag.
FLAGS = ("Open", "Override", "Redef", "Abstract", "Sealed", "Mut", "Static")


def modifiers(fault=None):
    for mask in range(1 << 13):
        decoded = tuple(name for i, name in enumerate(FLAGS, 6)
                        if mask & (1 << (9 if fault == "sealed alias" and i == 10 else i)))
        check(sum(1 << (FLAGS.index(name) + 6) for name in decoded) == mask & 0x1FC0,
              "modifier roundtrip", mask)
        check(("Open" in decoded, "Abstract" in decoded, "Sealed" in decoded) ==
              tuple(bool(mask & bit) for bit in (64, 512, 1024)), "class flags", mask)
        # Abstract rejection precedes lookup, even for a missing constructor.
        for available in (False, True):
            result = ("abstract" if "Abstract" in decoded else
                      "apply" if available else "missing")
            check((result == "abstract") == bool(mask & 512)
                  and (result == "apply") == (available and not (mask & 512)),
                  "construction guard", (mask, available))
        public = bool(mask & 8) or (fault != "public only" and bool(mask & 1024))
        check(public == (bool(mask & 8) or "Sealed" in decoded), "sealed visibility", mask)
        check((mask & 16 == 0) == (mask // 16 % 2 == 0), "mutable", mask)
    return 1 << 13


CLASSES = ("Object", "A", "B", "C")
INTERFACES = ("Any", "I", "J", "K")
TYPES = CLASSES + INTERFACES


def graphs():
    # Topological labels. A extends Object. B and C choose earlier parents.
    # I,J,K may extend earlier interfaces; each non-root class can implement
    # any subset. Direct edges need not form a transitive reduction.
    for b, c in product(CLASSES[:2], CLASSES[:3]):
        parents = {"Object": None, "A": "Object", "B": b, "C": c}
        edges = [(x, y) for x in TYPES for y in INTERFACES[1:]
                 if x in CLASSES[1:] or (x in INTERFACES and x > y)]
        for bits in range(1 << len(edges)):
            direct = {x: set() for x in TYPES}
            for i, (x, y) in enumerate(edges):
                if bits & (1 << i):
                    direct[x].add(y)
            yield (b, c, bits), parents, direct


def supers(x, pointers, fault=None):
    result = [p for p in pointers if p != x]
    if "Any" not in result and fault != "omit Any":
        result.append("Any")
    return result


def reachable(x, adjacent):
    seen, queue = {x}, deque([x])
    while queue:
        for y in adjacent[queue.popleft()]:
            if y not in seen:
                seen.add(y)
                queue.append(y)
    return seen


def subtype(x, target, closure, fault):
    # Model intrinsic isSubType as nominal reachability. Only the target
    # can be boxed in this domain. qualifiedName already exposes its argument.
    real = target[0] if isinstance(target, tuple) else target
    if real == "Any":
        return True
    if fault == "keep box":
        real = target
    return real in closure[x]


def sealed_types(t, sealed, public, hidden, closure, fault=None, loaded=True):
    if not sealed or not loaded:
        return []
    candidates = public if fault == "public scan" else public + hidden
    return [x for x in candidates if x != "Nothing" and subtype(x, t, closure, fault)]


def hierarchy(fault=None):
    total = 0
    for key, parents, direct in graphs():
        # Oracle: least fixed point over declared edges plus universal top.
        closure = {x: {x, "Any"} | direct[x] for x in TYPES}
        adjacent = {}
        for x in TYPES:
            pointers = [x, *sorted(direct[x])]
            if x in ("A", "I"):
                pointers.append("Any")
            si = supers(x, pointers, fault)
            check(set(si) <= set(INTERFACES) and si.count("Any") == 1
                  and (x == "Any" or x not in si), "super interfaces", (key, x))
            adjacent[x] = set(si)
            if x in CLASSES and x != "Object":
                closure[x].add(parents[x])
                if fault != "drop parent":
                    adjacent[x].add(parents[x])
        for via in TYPES:
            for x in TYPES:
                if via in closure[x]:
                    closure[x].update(closure[via])

        # Independent BFS through reflected superClass and superInterfaces.
        for x in TYPES:
            seen = reachable(x, adjacent)
            check(seen == closure[x], "hierarchy closure", (key, x, sorted(seen)))
            check(("Object" in seen) == (x in CLASSES), "class root", (key, x))
            for y in TYPES:
                sub = subtype(x, y, closure, fault)
                check(sub == (y in seen) == subtype(x, (y,), closure, fault),
                      "boxed target", (key, x, y))
                if sub:
                    check(closure[y] <= seen and (x == y or x not in closure[y]),
                          "transitive and antisymmetric", (key, x, y))

        # Vary which type is sealed. Place it in the public partition.
        for t in ("A", "I"):
            public = [t, "Nothing"]
            hidden = [x for x in TYPES if x not in ("Object", "Any", t)]
            found = sealed_types(t, True, public, hidden, closure, fault)
            expected = {x for x in TYPES if t in closure[x]}
            check(set(found) == expected and len(found) == len(expected)
                  and (t not in CLASSES or expected <= set(CLASSES)),
                  "sealed scan", (key, t, found, sorted(expected)))
            check(not sealed_types(t, False, public, hidden, closure)
                  and not sealed_types(t, True, public, hidden, closure, loaded=False),
                  "empty scan", (key, t))
        total += 1
    return total


# unittest/filtration.cj:134-385. Compare the '*' DP with full regular
# expression matches over a small ASCII name and pattern domain.
@lru_cache(None)
def matches(name, pattern):
    row = [True]
    for ch in pattern:
        row.append(ch == "*" and row[-1])
    for letter in name:
        prev, row = row, [False]
        for j, ch in enumerate(pattern, 1):
            row.append((row[-1] or prev[j]) if ch == "*" else
                       (ch == letter and prev[j - 1]))
    return row[-1]


def name_skips(args, top, fault=None):
    inc, exc = [], []
    for arg in args:
        parts = arg.lstrip("-").split(".", 1)
        (exc if arg.startswith("-") else inc).append(parts)
    if not inc:
        inc.append(["*"])
    suite = "foo" if top else "S"
    reject = any(len(p) == 1 and matches(suite, p[0]) for p in exc)
    allow = any((not top or len(p) == 1) and matches(suite, p[0]) for p in inc)
    if top:
        return reject or not allow, False

    def hit(p):
        return matches("S.foo", ".".join(p) if len(p) == 2 else p[0] + ".*")

    skip = any(map(hit, exc)) or not any(map(hit, inc))
    if fault == "include wins" and any(map(hit, inc)):
        skip = False
    return reject or not allow, skip


def filters(fault=None):
    names = ("*", "S", "X", "f*", "*.foo", "S.b*", "S.f*o", "X.*", "*.*", "foo")
    options = names + tuple("-" + n for n in names)
    total = 0
    for length in range(3):
        for args, top in product(product(options, repeat=length), (False, True)):
            suite = "foo" if top else "S"
            required = [p for p in args if not p.startswith("-")] or ["*"]
            banned = [p[1:] for p in args if p.startswith("-")]

            def match(s, p):
                return re.fullmatch(re.escape(p).replace(r"\*", ".*"), s) is not None

            # Suite ignores function exclusions. A top-level name never
            # matches a qualified include. Bare patterns extend to all cases.
            class_ok = (any(match(suite, p.partition(".")[0]) for p in required
                            if not top or "." not in p)
                        and not any(match(suite, p) for p in banned if "." not in p))

            def case_hit(p):
                return match("S.foo", p if "." in p else p + ".*")

            case_ok = top or (any(map(case_hit, required)) and not any(map(case_hit, banned)))
            check(name_skips(args, top, fault) == (not class_ok, not case_ok),
                  "name selection", (args, top))
            total += 1

    domain = (set(), {"a"}, {"b"}, {"a", "b"})
    groups = ((), ({"a"},), ({"b"},), ({"a", "b"},), ({"a"}, {"b"}))
    for suite, extra, inc, exc in product(domain, domain, groups, groups):
        tags = suite | extra

        def contains(target, actual):
            n = sum(t in target for t in actual)
            return n > 0 if fault == "any tag" else n == len(target)

        suite_skip = any(contains(g, suite) for g in exc)
        case_skip = (any(contains(g, tags) for g in exc)
                     or (bool(inc) and not any(contains(g, tags) for g in inc)))
        expected = any(g <= tags for g in exc) or (bool(inc) and all(g - tags for g in inc))
        check(suite_skip == any(g <= suite for g in exc) and case_skip == expected
              and (not suite_skip or case_skip), "tag selection", (suite, extra, inc, exc))
        total += 1
    return total


# Non-benchmark RunStepContext, no parent assertion context or user catch.
# P = successful check, E = failed expect, A = failed assert.
def assertions(fault=None):
    total = 0
    outcomes = set()
    for size in range(5):
        for program in product("PEA", repeat=size):
            passed = failures = executed = 0
            for op in program:
                executed += 1
                if op == "P":
                    passed += 1
                else:
                    failures += 1
                    if op == "A":
                        # asCheckResult returns None for an already recorded cause.
                        failures += int(fault == "record twice")
                        if fault != "continue assert":
                            break
                    elif fault == "stop expect":
                        break
            prefix = program[:program.index("A") + 1] if "A" in program else program
            check(executed == len(prefix) and passed == prefix.count("P")
                  and failures == len(prefix) - passed, "check accounting", "".join(program))
            outcomes.add("fail" if failures else "ok")
            total += 1
    check(outcomes == {"ok", "fail"}, "body coverage", outcomes)
    return total


# suite_executor.cj. Cases are projected onto the four distinct decisions:
# removed by framework, explicit skip, user-filtered, or runnable.
# Traces retain executed hooks, including failures suppressed in the report.
def traces(cases, skip, dry, fault=None):
    selected = tuple(c for c in cases if c != "removed")
    hooks = not (skip or dry or all(c == "skip" for c in selected))
    queue = deque([("beforeAll" if hooks else "dispatch", 0, (), ())])
    seen = set()
    while queue:
        state = queue.popleft()
        if state in seen:
            continue
        seen.add(state)
        pc, i, events, results = state
        check(len(events) <= 8, "finite lifecycle", state)

        def step(dest, event=None, record=None, advance=False):
            queue.append((dest, i + advance, events + ((event,) if event else ()),
                          results + ((record,) if record else ())))

        if pc == "beforeAll":
            step("dispatch", "BA+")
            step("afterAll", "BA-", "BA-")
        elif pc == "dispatch":
            if i == len(selected):
                step("afterAll" if hooks else "finish")
            elif skip or selected[i] == "skip" or (
                    selected[i] == "filtered" and fault != "run excluded"):
                step("dispatch", "skip", "skip", True)
            elif dry:
                step("dispatch", "dry", "dry", True)
            else:
                step("beforeEach")
        elif pc == "beforeEach":
            step("body", "BE+")
            step("body" if fault == "ignore setup" else "afterEach", "BE-")
        elif pc == "body":
            step("afterEach", "body+")
            step("afterEach", "body-")
        elif pc == "afterEach":
            failed = events[-1].endswith("-")
            for after in ("AE+", "AE-"):
                result = events[-1] if failed else ("ok" if after == "AE+" else after)
                if fault == "overwrite failure" and after == "AE-":
                    result = after
                step("dispatch", after, result, True)
        elif pc == "afterAll":
            step("finish", "AA+")
            step("finish", "AA-", None if events[0] == "BA-" else "AA-")
        elif pc == "finish":
            yield events, results
        else:
            raise RuntimeError(state)


def lifecycle(fault=None):
    # Declarative language of allowed complete histories, including both
    # teardown outcomes. Compare entire sets to catch lost paths too.
    runs = [(("BE-", end), ("BE-",)) for end in ("AE+", "AE-")]
    for body, end in product(("body+", "body-"), ("AE+", "AE-")):
        first = next((e for e in (body, end) if e.endswith("-")), "ok")
        runs.append((("BE+", body, end), (first,)))
    total = 0
    for n in range(3):
        for cases, skip, dry in product(product(("removed", "skip", "filtered", "run"), repeat=n),
                                        (False, True), (False, True)):
            choices = []
            for case in cases:
                if case != "removed":
                    status = "skip" if skip or case != "run" else "dry" if dry else None
                    choices.append([((status,), (status,))] if status else runs)
            hooks = not skip and not dry and any(c in ("run", "filtered") for c in cases)
            expected = set()
            for path in product(*choices):
                events = sum((e for e, r in path), ())
                results = sum((r for e, r in path), ())
                if hooks:
                    expected.add((("BA+",) + events + ("AA+",), results))
                    expected.add((("BA+",) + events + ("AA-",), results + ("AA-",)))
                else:
                    expected.add((events, results))
            if hooks:
                expected.update((("BA-", end), ("BA-",)) for end in ("AA+", "AA-"))
            actual = set(traces(cases, skip, dry, fault))
            check(actual == expected, "lifecycle language",
                  (cases, skip, dry, min(actual ^ expected, default=None)))
            total += len(actual)
    return total


def composition(fault=None):
    # Exercise both OR-composed user filters and the framework's test mode
    # before sending the resulting plan through the lifecycle machine.
    total = 0
    for flags in product((False, True), repeat=8):
        bench, suite_skip, case_skip, dry, suite_name, suite_tag, case_name, case_tag = flags
        skip = suite_skip or suite_name or suite_tag
        filtered = case_name or case_tag
        if fault == "intersect skips":
            filtered = case_name and case_tag
        kind = ("removed" if bench else "skip" if case_skip else
                "filtered" if filtered else "run")
        # Select the path with no hook or body failures.
        successes = [results for events, results in traces((kind,), skip, dry)
                     if all(not event.endswith("-") for event in events)]
        if bench:
            expected = ()
        elif any((suite_skip, case_skip, suite_name, suite_tag, case_name, case_tag)):
            expected = ("skip",)
        else:
            expected = ("dry",) if dry else ("ok",)
        check(successes == [expected], "filter composition", flags)
        total += 1
    return total


def examples():
    # Unmutated source-level witnesses for the observations in AUDIT.md.
    check(supers("Any", ["Any"]) == ["Any"], "Any self edge", "Any")

    def package(name):
        return name.rsplit(".", 1)[0] if "." in name else "std.core"

    check(package("Root") == "std.core" and package("p.Root<T>") == "p"
          and package("p.Root<q.T>") == "p.Root<q", "package split", "p.Root<q.T>")

    skip_suite, skip_case = name_skips(("S.other",), False)
    plan = ("filtered" if skip_case else "run",)
    check((("BA+", "skip", "AA+"), ("skip",)) in set(traces(plan, skip_suite, False)),
          "filtered hooks", plan)
    histories = set(traces(("run",), False, False))
    check((("BA-", "AA-"), ("BA-",)) in histories and
          (("BA+", "BE+", "body-", "AE-", "AA+"), ("body-",)) in histories,
          "teardown suppression", "two failures")


CONTROLS = (
    (streams, "early refill", "seed replay"),
    (ranges, "skip guard", "guard"),
    (ranges, "plain modulo", "equal preimages"),
    (ranges, "allow negative", "signed guard"),
    (retry_graphs, "zero stride", "no rejection cycle"),
    (samples, "frozen retry", "retry progress"),
    (modifiers, "sealed alias", "modifier roundtrip"),
    (modifiers, "public only", "sealed visibility"),
    (hierarchy, "omit Any", "super interfaces"),
    (hierarchy, "drop parent", "hierarchy closure"),
    (hierarchy, "keep box", "boxed target"),
    (hierarchy, "public scan", "sealed scan"),
    (filters, "include wins", "name selection"),
    (filters, "any tag", "tag selection"),
    (composition, "intersect skips", "filter composition"),
    (assertions, "record twice", "check accounting"),
    (assertions, "stop expect", "check accounting"),
    (assertions, "continue assert", "check accounting"),
    (lifecycle, "ignore setup", "lifecycle language"),
    (lifecycle, "overwrite failure", "lifecycle language"),
    (lifecycle, "run excluded", "lifecycle language"),
)


def main():
    calls, longest = samples()
    graphs_checked, cycle_max = retry_graphs()
    print(f"[PASS] random: {len(SEEDS)} seeds x {3*N} words, {ranges()} positive bounds, "
          f"{calls} calls, max {longest} draws")
    print(f"[PASS] rejection: {graphs_checked} full-cycle graphs, max {cycle_max} draws")
    print(f"[PASS] reflect: {modifiers()} masks, {hierarchy()} graphs")
    print(f"[PASS] unittest: {filters()} filter inputs, {composition()} combinations, "
          f"{assertions()} assertion programs, "
          f"{lifecycle()} terminal histories across plans")
    examples()
    print("[PASS] audit witnesses reproduced")
    for run, fault, expected in CONTROLS:
        negative(run, fault, expected)
    print(f"[PASS] all {len(CONTROLS)} negative controls detected")


if __name__ == "__main__":
    main()
