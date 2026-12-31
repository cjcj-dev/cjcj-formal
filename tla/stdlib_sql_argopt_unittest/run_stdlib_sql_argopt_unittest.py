#!/usr/bin/env python3
"""Read-only source checks, finite model exploration, differential tests and SMT.

Run with Python 3.10+ and libz3 or z3-solver. Optional TLC via tlc on PATH
or JAVA and TLA2TOOLS_JAR. No network, compiler, DB or worker processes
are needed by the models. Findings describe the anchored source revision.
"""
import argparse
from collections import deque
from functools import lru_cache
from itertools import combinations, product
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from time import monotonic
from typing import NamedTuple

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
DEFAULT = "/root/cj_build/wt_009_stdlib"
PREFIX = "stdlib/libs/std/"


def require(condition, details):
    if not condition:
        raise AssertionError(details)


class Sources:
    def __init__(self, root):
        manifest = json.loads((HERE / "anchors.json").read_text())
        require(manifest["repo"] == "stdlib" and manifest["anchors"], "wrong manifest")
        self.files = {}
        self.findings = 0
        for a in manifest["anchors"]:
            path = a["file"]
            code = (root / path).read_text()
            self.files[path.removeprefix(PREFIX)] = code
            for symbol in a["symbols"]:
                require(re.search(r"\b" + re.escape(symbol) + r"\b", code), (path, symbol))
            for pattern in a["patterns"]:
                require(re.search(pattern, code), (path, pattern))
        print(f"[PASS] {len(self.files)} source anchors at {root}")

    def find(self, file, marker, message):
        lines = self.files[file].splitlines()
        hits = [i for i, line in enumerate(lines, 1) if marker in line]
        if not hits:
            print(f"[FIXED] {PREFIX}{file} {message}")
            return
        self.findings += 1
        print(f"[FIND] {PREFIX}{file}:{hits[0]} {message}")


# Same state components as SqlPoolTxLifecycle.tla. Two independent bit masks
# retain terminal events for the current epoch on each physical entry.
class State(NamedTuple):
    phase: tuple
    count: int = 0
    closed: bool = False
    swept: bool = True
    committed: int = 0
    rolled: int = 0


def successors(s, cap, limit, mutant):
    q, n, closed, swept, c, r = s
    idle = {i for i, p in enumerate(q) if p in ("idle", "old")}
    fresh = sorted(i for i in idle if q[i] == "idle")

    def drain(keep, closing):
        after = tuple("destroy" if i in idle and i not in keep else p for i, p in enumerate(q))
        return State(after, n - len(idle) + len(keep), closing, True, c, r)

    if not closed:
        yield "close", drain((), True)
        for keep in combinations(fresh, min(len(fresh), limit + (mutant == "trim"))):
            yield "sweep", drain(keep, False)
    elif all(p == "free" for p in q):
        yield "done", s

    for i, p in enumerate(q):
        bit = 1 << i

        def move(dest, **changes):
            return s._replace(phase=q[:i] + (dest,) + q[i + 1:], **changes)

        reset = dict(committed=c & ~bit, rolled=r & ~bit)
        if p == "free":
            if (not closed or mutant == "closed") and not idle and n < cap + (mutant == "reserve"):
                yield f"reserve{i}", move("reserved", count=n+1)
        elif p == "reserved":
            yield f"create{i}", move("out")
            yield f"error{i}", move("free", count=n-1 + (mutant == "leak"))
        elif i in idle:
            if not closed:
                yield f"reuse{i}", move("out")
            if p == "idle":
                yield f"age{i}", move("old")
        elif p == "out":
            yield f"begin{i}", move("tx", **reset)
            if not closed or mutant == "return":
                yield f"return{i}", move("idle", swept=False, **reset)
            yield f"discard{i}", move("destroy", count=n-1, **reset)
            if mutant == "finish":
                yield f"lateRollback{i}", move("out", rolled=r | bit)
        elif p in ("tx", "saved"):
            if p == "tx":
                yield f"save{i}", move("saved")
            else:
                yield f"rollbackToOrRelease{i}", move("tx")
            yield f"commit{i}", move("out", committed=c | bit)
            yield f"rollback{i}", move("out", rolled=r | bit)
        elif p == "destroy":
            yield f"destroy{i}", move("free")


def violation(s, t, cap, limit):
    q = t.phase
    idle = q.count("idle") + q.count("old")
    if t.count != len(q) - q.count("free") - q.count("destroy"):
        return "Accounting"
    if t.count > cap:
        return "OpenBound"
    if t.swept and idle > limit:
        return "IdleBound"
    if t.closed and idle:
        return "ClosedDrain"
    if s.closed and (not t.closed or t.count > s.count):
        return "ClosedReserve"
    if t.committed & t.rolled:
        return "TxExclusive"
    if any(p != "out" and (t.committed | t.rolled) & (1 << i) for i, p in enumerate(q)):
        return "TxOwnership"


def bfs(cap=2, limit=1, mutant=""):
    init = State(("free",) * (cap+1))
    todo = deque([init])
    paths = {init: ()}
    edges = 0
    witnesses = {}
    while todo:
        s = todo.popleft()
        path = paths[s]
        enabled = False
        for action, t in successors(s, cap, limit, mutant):
            enabled = True
            edges += 1
            bad = violation(s, t, cap, limit)
            if bad:
                require(mutant, (bad, path + (action,), t))
                return bad, path + (action,)
            if t not in paths:
                todo.append(t)
                paths[t] = path + (action,)
            if s.closed and action.startswith("create"):
                witnesses.setdefault("late", path + (action,))
            if action == "close" and "out" in t.phase:
                witnesses.setdefault("close", path + (action,))
            if "destroy" in t.phase and t.phase.count("out") == cap and not t.closed:
                witnesses.setdefault("physical", path + (action,))
            if action == "sweep" and "idle" in s.phase and "idle" not in t.phase:
                witnesses.setdefault("zero", path + (action,))
            if action == "sweep" and "old" in t.phase:
                raise AssertionError(("expired survivor", path))
        require(enabled, ("deadlock", s, path))
    require(not mutant, ("surviving mutant", mutant))
    print(f"[PASS] SQL BFS maxOpen={cap} maxIdle={limit} | {len(paths)} states, {edges} edges")
    return len(paths), witnesses


def sql(src):
    count, w = bfs()
    _, zero = bfs(1, 0)
    _, explicit = bfs(1, 2**31-1)
    require("zero" in zero and "zero" not in explicit, "constructor vs setter")
    controls = {"reserve": "OpenBound", "trim": "IdleBound", "closed": "ClosedReserve",
                "leak": "Accounting", "finish": "TxExclusive", "return": "ClosedDrain"}
    for mutant, invariant in controls.items():
        bad, trace = bfs(mutant=mutant)
        require(bad == invariant, (mutant, bad, trace))
        print(f"[PASS] negative control {mutant} violates {bad} via {' '.join(trace)}")

    resource = "database/sql/resource_pool.cj"
    ds = "database/sql/pooled_datasource.cj"
    src.find(ds, "Blocks until all connections",
             f"Close comment conflicts with idle-only drain and non-blocking API guide. {' '.join(w['close'])}")
    src.find(resource, "liveEntries.add(entry)",
             f"In-flight creation can publish after close if the driver succeeds. {' '.join(w['late'])}")
    src.find(resource, "options.destructor(entry.value)",
             f"Physical connections can exceed maxSize until destruction completes. {' '.join(w['physical'])}")
    src.find(resource, "Int32(list.size) >= options.maxIdleSize",
             f"Default zero evicts even fresh entries, explicit zero retains them. {' '.join(zero['zero'])}")

    # Source-specific probes outside the fixed-cap, disciplined-client model.
    code = src.files[resource]
    # The keepaliveTime setter replaces the running timer under the pool lock.
    steps = ["synchronized(mux)", "Timer.repeat(Duration.second, value, checkLife", "ticker.cancel()",
             "ticker = next", "options.keepaliveTime = value"]
    setter = code.split("mut prop keepaliveTime")[1].split("set(value)")[1]
    at = [setter.find(s) for s in steps]
    if -1 in at or at != sorted(at):
        raise AssertionError(("keepaliveTime setter", at))
    resize_checks(src, resource)
    # Drop the caller discipline for a distinct source-level probe. A proxy
    # CAS prevents double return, but is local to the old proxy only.
    proxy = "database/sql/proxy_conn.cj"
    if "rollback(" not in src.files[proxy] + code:
        current = State(("free",))
        for event in ("reserve0", "create0", "begin0"):
            current = dict(successors(current, 1, 1, ""))[event]
        pending = current.phase[0] == "tx"
        released = current._replace(phase=("idle",), swept=False)
        reused = dict(successors(released, 1, 1, ""))["reuse0"]
        if pending and reused.phase == ("out",):
            src.find(proxy, "poolEntry.release()",
                     "Driver-dependent risk. begin, proxy close, reuse can transfer a pending transaction without reset.")
    return count


def resize_checks(src, file):
    """Look for stale queue handles and lost entries across maxSize writes."""
    def resize(q, old, new):
        if new <= old:
            return q
        dest = deque()
        while q:
            entry = q.popleft()
            if len(dest) < new:
                dest.append(entry)
            # On tryAdd failure the source clears isIdle but keeps entryCount.
        return dest

    waiter = deque()  # cap=1, sole connection borrowed, remove(timeout) started
    replacement = resize(waiter, 1, 2)
    replacement.append(0)
    if not waiter and replacement:
        src.find(file, "idleEntry = newIdleEntry",
                 "Growing maxSize can strand a waiter on the old empty queue while a return fills the new one.")
    live = set(range(3))
    queue = resize(deque(sorted(live)), 3, 1)
    # With maxIdleSize=3 and all entries fresh the timer retains all three.
    shrunk = State(("idle",) * len(queue), len(queue), swept=False)
    after = dict(successors(shrunk, 1, 3, ""))["sweep"]
    if after.phase.count("idle") > 1:
        src.find(file, "options.maxSize = newValue",
                 "Shrink 3 to 1 with maxIdleSize=3. Fresh entries can survive sweeps and be reused above the new cap.")
    queue = resize(queue, 1, 2)
    if live.difference(queue):
        src.find(file, "if (!newIdleEntry.tryAdd(e))",
                 "Resize 3 to 1 to 2 with three idle entries. One remains counted but unreachable even by close.")


class Spec(NamedTuple):
    short: str
    long: str
    mode: str


def register(specs):
    shorts, longs = {}, {}
    for spec in specs:
        s, l, _ = spec
        if s and (s in shorts or s in longs):
            return None
        if l and (l in longs or (len(l.encode()) == 1 and l in shorts)):
            return None
        if s:
            shorts[s] = spec
        if l:
            longs[l] = spec
    return shorts, longs


SPECS = (Spec("a", "alpha", "flag"), Spec("b", "", "flag"),
         Spec("o", "out", "required"), Spec("v", "verbose", "optional"),
         Spec("", "ab", "flag"))
SHORT, LONG = register(SPECS)


class ParseError(Exception):
    pass


def parse(argv, mutate=""):
    """ArgParser. Assume every spec has a callback and no callback throws."""
    values, rest, pending = {}, [], []

    def emit(spec, value):
        for key in spec[:2]:
            if key:
                values[key] = value
        pending.append((spec.long or spec.short, value))

    def value_for(spec, name, attached):
        nonlocal i
        if spec.mode == "flag" and attached is not None:
            raise ParseError("unexpected", name)
        if attached is not None:
            return attached
        if spec.mode != "required":
            return ""
        if i == len(argv):
            raise ParseError("missing", name)
        i += 1
        return argv[i-1]

    i = 0
    ended = False
    try:
        while i < len(argv):
            cur = argv[i]
            i += 1
            if ended or not cur.startswith("-"):
                rest.append(cur)
                continue
            if cur == "--":
                ended = mutate != "stop"
                continue
            two = cur.startswith("--")
            body = cur[2 if two else 1:]
            if not body:
                raise ParseError("empty", "")
            key, sep, arg = body.partition("=")
            if key in LONG and (two or mutate != "precedence"):
                spec = LONG[key]
                emit(spec, value_for(spec, key, arg if sep else None))
                continue
            if two or body[0] not in SHORT:
                raise ParseError("unknown", body)
            # generateNoValueSpecForShortOption collects a unique unused prefix.
            flags = []
            seen = set()
            for rune in body:
                spec = SHORT.get(rune)
                if (not spec or spec.mode != "flag" or
                        (mutate != "repair" and (rune in seen or (spec.long or rune) in values))):
                    break
                flags.append(spec)
                seen.add(rune)
            for spec in flags:
                emit(spec, "")
            tail = body[len(flags):]
            if not tail:
                continue
            spec = SHORT.get(tail[0])
            diag = body[0] if len(tail) == 1 and mutate != "repair" else tail[0]
            if not spec:
                raise ParseError("unknown", diag)
            if spec.mode == "flag":
                raise ParseError("internal" if len(tail) == 1 else "unknown", diag)
            emit(spec, value_for(spec, diag, tail[1:] or None))
    except ParseError as err:
        return err.args, None, (), ()
    return None, values, tuple(rest), tuple(pending)


def parse_repaired(args):
    return parse(args, "repair")


def expected(argv):
    """Independent one-rune grammar. Repeated assignments are last-write-wins."""
    words = deque(argv)
    calls, rest = [], []
    while words:
        word = words.popleft()
        if word == "--":
            rest.extend(words)
            break
        if not word.startswith("-"):
            rest.append(word)
            continue
        if word == "-":
            return ("empty", ""), None, (), ()
        long_only = word.startswith("--")
        text = word.removeprefix("--" if long_only else "-")
        parts = text.split("=", 1)
        if parts[0] in LONG:
            spec = LONG[parts[0]]
            name = parts[0]
            arg = parts[1] if len(parts) == 2 else None
            if spec.mode == "flag" and arg is not None:
                return ("unexpected", name), None, (), ()
        elif long_only:
            return ("unknown", text), None, (), ()
        else:
            for j, name in enumerate(text):
                if name not in SHORT:
                    return ("unknown", text if j == 0 else name), None, (), ()
                spec = SHORT[name]
                if spec.mode != "flag":
                    arg = text[j+1:] or None
                    break
                calls.append((spec, ""))
            else:
                continue
        if arg is None and spec.mode == "required":
            if not words:
                return ("missing", name), None, (), ()
            arg = words.popleft()
        calls.append((spec, arg or ""))
    values = {key: val for spec, val in calls for key in spec[:2] if key}
    return None, values, tuple(rest), tuple((sp.long or sp.short, v) for sp, v in calls)


def vectors(alphabet, max_length):
    for n in range(max_length + 1):
        yield from product(alphabet, repeat=n)


def argopt(src):
    file = "argopt/arg_opt.cj"
    pool = SPECS + (Spec("", "b", "flag"), Spec("x", "alpha", "required"))
    for specs in vectors(pool, 3):
        names = [key for spec in specs for key in spec[:2] if key]
        require((register(specs) is None) == (len(names) != len(set(names))), specs)
    short, long = Spec("é", "", "flag"), Spec("", "é", "required")
    if register([short, long]) and register([long, short]) is None:
        src.find(file, "s.size == 1 && _shortOptionSpecs",
                 "Short é then Long é share a key. Reversing registration rejects the duplicate.")
    tokens = ("", "x", "-", "--", "-a", "-b", "-ba", "-aa", "-ab", "-o", "-ao", "-aoX",
              "-v", "-av", "-vx", "-ax", "-x", "-out", "--out", "--out=", "--out=x=y",
              "--alpha", "--alpha=x", "--verbose", "--verbose=x", "--a", "--ab", "--unknown")
    checked = differences = 0
    for args in vectors(tokens, 3):
        actual, oracle = parse(args), expected(args)
        checked += 1
        if actual == oracle:
            continue
        # Cross-check the mismatches after removing the duplicate-flag
        # early exit and using the offending rune in diagnostics.
        err = actual[0]
        require(err is not None and not actual[3], (args, actual, oracle))
        if err[0] == "internal" or (err[0] == "unknown" and err[1] in ("a", "b")):
            require(parse_repaired(args) == oracle, (args, actual, oracle))
        else:
            require(err[0] == "missing" and oracle[0] == ("missing", "o")
                    and err[1] in ("a", "b"), (args, actual, oracle))
        differences += 1
    bundles = 0
    for runes in vectors("abovx", 5):
        bundles += 1
        args = ("-" + "".join(runes),)
        source, oracle = parse(args), expected(args)
        if source != oracle:
            require(source[0] and source[0][1] in ("a", "b"), (args, source, oracle))
            require(parse_repaired(args) == oracle, args)
    if (parse(["-aa"])[0] == parse(["-a", "-a"])[0] == ("internal", "a")
            and not parse(["--alpha", "--alpha"])[0] and not expected(["-aa"])[0]):
        src.find(file, "Internal error: unreachable branch",
                 "Repeated -aa or -a -a reaches an internal error. Repeated --alpha succeeds.")
    if parse(["-aab"])[0] == ("unknown", "a"):
        src.find(file, 'throw ArgumentParseException("Unknown option \'${runeArray[noValueSpecs.size]}',
                 "A repeated flag inside -aab is reported as unknown even though a is registered.")
    if parse(["-ao"])[0] == ("missing", "a"):
        src.find(file, "let value = next ?? throw",
                 "With -ao and no following value, the message blames a instead of o.")
    if parse(["-ax"])[0] == ("unknown", "a"):
        src.find(file, '"Unknown option \'${cur}',
                 "With -ax, the final unknown x is reported as the valid flag a.")
    for mutation, argv in [("stop", ("--", "-a")), ("precedence", ("-ab",))]:
        require(parse(argv, mutation) != expected(argv), mutation)
    print(f"[PASS] argopt {checked} argv vectors, {differences} known differences, "
          f"{bundles} bundle vectors, 2 negative controls")
    legacy_probes(src, file)


def legacy_probes(src, file):
    # Deprecated ParserHelper uses a format string, not ArgumentSpec.
    def short_key(fmt, word):
        key = word[:2]
        index = fmt.find(key[1])
        if index < 0:
            return None
        needs_value = fmt[index+1:index+2] == ":"
        return key if needs_value or len(word) == 2 else None

    if short_key("a:", "-:") == "-:":
        src.find(file, "shortStr.indexOf(key[1])",
                 "Deprecated ArgOpt accepts -: as a flag because it searches the format delimiter too.")
    def long_option(args, formats):
        key, sep, value = args[0].partition("=")
        for fmt in formats:
            name, has_arg, _ = fmt.partition("=")
            if not name.startswith("--"):
                name = "--" + name
            if name != key:
                continue
            if sep and not has_arg:
                return None
            if has_arg and not sep:
                return (args[1], 2) if len(args) > 1 else None
            return value, 1
        return None

    formats = ("out=", "--verbose")
    require(long_option(["--out"], formats) is None, "missing legacy value")
    require(long_option(["--out=x=y"], formats) == ("x=y", 1), "split legacy value")
    require(long_option(["--ou"], formats) is None, "legacy abbreviation")
    if long_option(["--out", "--verbose"], formats) == ("--verbose", 2):
        src.find(file, "optArg = args[i + 1]",
                 "Deprecated ArgOpt consumes --verbose as the value of --out despite its documented prefix restriction.")


@lru_cache(None)
def full_match(name, pattern, mutant=False):
    if "*" not in pattern:
        return name == pattern
    s, p = b" " + name.encode(), b" " + pattern.encode()
    n = len(p)
    dp = [False] * (len(s) * n)
    dp[0] = True
    for i in range(len(dp)):
        row, col = divmod(i, n)
        if not col:
            continue
        if p[col] == ord("*"):
            dp[i] = (not mutant and dp[i-1]) or (row > 0 and dp[i-n])
        else:
            dp[i] = row > 0 and dp[i-n-1] and s[row] == p[col]
    return dp[-1]


def filters(raw):
    inc, exc = [], []
    for item in filter(None, raw.strip().split(",")):
        item = item.strip()
        text = item.removeprefix("-")
        # core/string.cj split("", delimiter, 2) returns an empty array.
        pieces = text.split(".", 1) if text else []
        if not pieces:
            raise IndexError("FilterOption.fromString parts[0]")
        (exc if item.startswith("-") else inc).append(
            (pieces[0], pieces[1] if len(pieces) == 2 else "*", len(pieces) == 2))
    return inc or [("*", "*", False)], exc


def selected(raw, suite, name, top=False):
    inc, exc = filters(raw)
    target = name if top else suite
    class_ok = (not any(not func and full_match(target, cls) for cls, _, func in exc)
                and any((not top or not func) and full_match(target, cls) for cls, _, func in inc))

    def matches(f):
        return full_match(suite + "." + name, f[0] + "." + f[1])

    case_ok = top or (not any(map(matches, exc)) and any(map(matches, inc)))
    return class_ok, case_ok


def tag_match(tags, include, exclude):
    def hit(raw):
        for group in filter(None, raw.split(",")):
            need = {s.strip() for s in group.split("+") if s}
            if sum(t in need for t in tags) == len(need):
                return True
        return False

    return not hit(exclude) and (not include or hit(include))


def filter_checks(src):
    n = 0
    for p in vectors("a.*é", 4):
        pattern = "".join(p)
        reference = re.compile(".*".join(map(re.escape, pattern.split("*"))), re.S)
        for s in vectors("a.é", 3):
            name = "".join(s)
            require(full_match(name, pattern) == bool(reference.fullmatch(name)), (name, pattern))
            n += 1
    require(not full_match("", "*", True), "star mutant survived")
    for raw, top, result in [
        ("", False, (True, True)), ("S.f*, -S.foo", False, (True, False)),
        ("-S", False, (False, False)), ("-S.bar", False, (True, True)),
        ("S.other", False, (True, False)), ("*.foo", True, (False, True)),
        ("foo, -S.foo", True, (True, True)), ("-f*", True, (False, True))
    ]:
        require(selected(raw, "S", "foo", top) == result, (raw, top))
    for tags in ((), ("x",), ("y",), ("x", "y")):
        for inc, exc in product(("", "x", "y", "x+y", "x,y"), repeat=2):
            def matches(expr):
                return any(set(g.split("+")) <= set(tags) for g in expr.split(","))
            require(tag_match(tags, inc, exc) == (not matches(exc) and (not inc or matches(inc))),
                    (tags, inc, exc))
    try:
        filters("-")
    except IndexError:
        src.find("unittest/filtration.cj", "_funcRegex: parts[1]",
                 "A lone exclusion sign in --filter=- leaves zero split fields and indexes parts[0].")
    print(f"[PASS] unittest {n} byte-DP vs regex checks, name and tag filters, star negative control")


def register_worker(suites, worker, workers, skip=0, mutant=False):
    """suites are (parallel, cases) pairs. None denotes a filtered benchmark."""
    entity = local = -1
    assigned = []
    for parallel, cases in suites:
        if not parallel:
            entity += 1
        for case in cases:
            if case is None:
                continue
            if parallel:
                entity += 1
            if entity % workers == worker or mutant:
                local += 1
                if local >= skip:
                    assigned.append(case)
    return tuple(assigned)


def worker_checks(src):
    checks = 0
    for modes in product((False, True), repeat=3):
        suites = tuple(zip(modes, (("a", None, "b"), ("c",), ("d", "e", "f"))))
        # Independent oracle constructs scheduling units, then distributes whole units.
        units = []
        for parallel, cases in suites:
            cases = tuple(c for c in cases if c is not None)
            units.extend([(c,) for c in cases] if parallel else [cases])
        for workers in range(1, 5):
            for w in range(workers):
                owned = tuple(c for unit in units[w::workers] for c in unit)
                for skip in range(len(owned)+2):
                    require(register_worker(suites, w, workers, skip) == owned[skip:],
                            (suites, w, workers, skip))
                    checks += 1
    require(register_worker(suites, 0, 2, mutant=True) != register_worker(suites, 0, 2),
            "worker ownership mutant survived")
    # A BeforeAll assertion failure produces two lifecycle headers but no
    # case header. A later worker crash accounts for one extra case only.
    suites = ((False, ("A.a",)), (False, ("B.b",)))
    failed = interleave(((Case("A.a"),),), {("beforeAll", "")})[0][0]
    # Only finished case results count, never BeforeAll or AfterAll. B.b
    # crashes in its body, so commitCrashResult contributes exactly one.
    completed = sum(k in ("afterEach", "skip", "noRun") for k, _ in failed.events)
    restart = completed + 1
    if register_worker(suites, 0, 1, restart) == ("B.b",):
        src.find("unittest/execution.cj", "currentTestIdx += nSkipPassed",
                 "A.beforeAll fails, then B.b crashes. Counting case results skips A.a on restart and reruns B.b.")
    print(f"[PASS] unittest {checks} sequential/parallel ownership and restart checks, ownership negative control")


class Case(NamedTuple):
    name: str
    skip: bool = False
    filtered: bool = False


class Worker(NamedTuple):
    stage: str = "start"
    index: int = 0
    hooks: bool = False
    events: tuple = ()
    failures: tuple = ()


def step(w, cases, fail, skip_suite, no_run, mutant=""):
    """One step of TestSuiteExecutor. Failure IDs are (hook, case name)."""
    stage, i, hooks, events, failures = w
    if stage == "start":
        hooks = not (skip_suite or no_run or all(c.skip for c in cases))
        return Worker("beforeAll" if hooks else "select", hooks=hooks)
    if stage == "select":
        if i == len(cases):
            return w._replace(stage="afterAll" if hooks else "done")
        c = cases[i]
        if skip_suite or c.skip or c.filtered or no_run:
            kind = "skip" if skip_suite or c.skip or c.filtered else "noRun"
            return w._replace(index=i+1, events=events + ((kind, c.name),))
        return w._replace(stage="beforeEach")
    name = "" if stage.endswith("All") else cases[i].name
    event = (stage, name)
    failed = event in fail
    if failed and not (stage.startswith("after") and any(x[1] == name for x in failures)):
        failures += (event,)
    if stage == "beforeAll":
        dest = "afterAll" if failed else "select"
    elif stage == "beforeEach":
        dest = "afterEach" if failed else "body"
    elif stage == "body":
        dest = "select" if mutant == "cleanup" else "afterEach"
        if dest == "select":
            i += 1
    elif stage == "afterEach":
        i += 1
        dest = "select"
    else:
        require(stage == "afterAll", stage)
        dest = "done"
    return Worker(dest, i, hooks, events + (event,), failures)


def order_ok(w, cases, fail, skip_suite, no_run):
    """Trace grammar independent of the executor program counter."""
    hooks = not skip_suite and not no_run and any(not c.skip for c in cases)
    wanted = [("beforeAll", "")] if hooks else []
    if not hooks or ("beforeAll", "") not in fail:
        for c in cases:
            if c.skip or c.filtered or skip_suite:
                wanted.append(("skip", c.name))
            elif no_run:
                wanted.append(("noRun", c.name))
            else:
                wanted.append(("beforeEach", c.name))
                if ("beforeEach", c.name) not in fail:
                    wanted.append(("body", c.name))
                wanted.append(("afterEach", c.name))
    if hooks:
        wanted.append(("afterAll", ""))
    first = {}
    for event in wanted:
        if event in fail:
            first.setdefault(event[1], event)
    return w.events == tuple(wanted) and w.failures == tuple(first.values())


def interleave(groups, fail=frozenset(), skip_suite=False, no_run=False, mutant=""):
    initial = tuple(Worker() for _ in groups)
    seen, pending = {initial}, deque([initial])
    terminal = None
    overlap = False
    while pending:
        state = pending.popleft()
        if all(w.stage == "done" for w in state):
            for w, cases in zip(state, groups):
                if not order_ok(w, cases, fail, skip_suite, no_run):
                    return None
            terminal = state
        if sum(w.stage == "body" for w in state) > 1:
            overlap = True
        for i, w in enumerate(state):
            if w.stage == "done":
                continue
            new = step(w, groups[i], fail, skip_suite, no_run, mutant)
            nxt = state[:i] + (new,) + state[i+1:]
            if nxt not in seen:
                seen.add(nxt)
                pending.append(nxt)
    require(terminal is not None, "lifecycle deadlock")
    return terminal, overlap, len(seen)


def lifecycle(src):
    states = 0
    file = "unittest/suite_executor.cj"
    for n in range(3):
        for kinds in product(("run", "skip", "filter"), repeat=n):
            cases = tuple(Case("ab"[i], k == "skip", k == "filter") for i, k in enumerate(kinds))
            for no_run, skip in product((False, True), repeat=2):
                for bits in product((False, True), repeat=5):
                    fail = {event for event, bit in zip(
                        (("beforeAll", ""), ("afterAll", ""), ("beforeEach", "a"),
                         ("body", "a"), ("afterEach", "a")), bits) if bit}
                    result = interleave((cases,), fail, skip, no_run)
                    require(result is not None and not result[1], (cases, fail, skip, no_run))
                    states += result[2]
    for parallel, workers in product((False, True), (1, 2, 3)):
        suites = [(parallel, ("a", "b", "c"))]
        groups = [tuple(Case(x) for x in register_worker(suites, i, workers)) for i in range(workers)]
        for fail in (set(), {("beforeEach", "b")}, {("body", "a"), ("afterEach", "a")}):
            result = interleave(groups, fail)
            can_run = sum(any(("beforeEach", c.name) not in fail for c in g) for g in groups)
            require(result and result[1] == (can_run > 1), (groups, fail))
            states += result[2]
    require(interleave(((Case("a"),),), mutant="cleanup") is None, "missing cleanup survived")
    suite, case = selected("S.other", "S", "foo")
    one = ((Case("foo", filtered=not case),),)
    w = interleave(one, skip_suite=not suite)[0][0]
    if tuple(e[0] for e in w.events) == ("beforeAll", "skip", "afterAll"):
        src.find(file, "testCases.isEmpty() || allSkipped",
                 "Filter S.other with only S.foo runs both suite hooks even though the case is filtered out.")
    failures = {("beforeAll", ""), ("afterAll", "")}
    w = interleave(((Case("a"),),), failures)[0][0]
    if len(w.events) == 2 and len(w.failures) == 1:
        src.find(file, "result.add(afterAllResult)",
                 "If both suite hooks fail, the local suite result omits the afterAll failure.")
    failures = {("body", "a"), ("afterEach", "a")}
    w = interleave(((Case("a"),),), failures)[0][0]
    if ("afterEach", "a") in w.events and len(w.failures) == 1:
        src.find(file, "if (!result.hasFailures() && afterEachResult",
                 "Documented suppression. A body failure hides a subsequent afterEach failure in the case result.")
    print(f"[PASS] unittest lifecycle BFS {states} states across scenarios, cleanup negative control")


def tlc(expected_states, mandatory, timeout):
    java = os.environ.get("JAVA") or shutil.which("java")
    jars = [os.environ.get("TLA2TOOLS_JAR"), HERE / "tla2tools.jar",
            HERE.parent / "tla2tools.jar", HERE.parent / "existing/tla2tools.jar",
            "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar", "/opt/tla2tools.jar"]
    jar = next((Path(p).resolve() for p in jars if p and Path(p).is_file()), None)
    if java and jar:
        cmd = [java, "-XX:+UseParallelGC", "-Xmx384m", "-cp", str(jar), "tlc2.TLC"]
    elif shutil.which("tlc"):
        cmd = [shutil.which("tlc")]
    else:
        require(not mandatory, "TLC requested but unavailable")
        print("[SKIP] TLC unavailable. Set JAVA and TLA2TOOLS_JAR or put tlc on PATH.")
        return
    stem = "SqlPoolTxLifecycle"
    with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as scratch:
        for ext in (".tla", ".cfg"):
            shutil.copyfile(HERE / (stem + ext), Path(scratch) / (stem + ext))
        env = dict(os.environ, TMPDIR=scratch, HOME=scratch)
        env["JAVA_TOOL_OPTIONS"] = (env.get("JAVA_TOOL_OPTIONS", "") +
            f" -XX:-UsePerfData -Djava.io.tmpdir={scratch} -Duser.home={scratch}")
        result = subprocess.run(cmd + ["-workers", "1", "-metadir", "states", stem],
                                text=True, cwd=scratch, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=timeout)
        match = re.search(r"([0-9,]+) distinct states found", result.stdout)
        require(result.returncode == 0 and "No error has been found" in result.stdout and match,
                result.stdout)
        states = int(match[1].replace(",", ""))
        require(states == expected_states, ("TLC and BFS disagree", states, expected_states))
        print(f"[PASS] TLC complete, {states} distinct states agree with Python BFS")


def main():
    start = monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdlib", type=Path, default=os.getenv("STDLIB_ROOT") or DEFAULT,
                        help="repository root (default $STDLIB_ROOT or %(default)s)")
    parser.add_argument("--require-tlc", action="store_true", help="fail when TLC is unavailable")
    args = parser.parse_args()
    src = Sources(args.stdlib.expanduser().resolve())
    print("Scope: fixed logical pool limits, quiescent idle sweeps, "
          "successful driver transitions and caller completion before return.")
    states = sql(src)
    argopt(src)
    filter_checks(src)
    worker_checks(src)
    lifecycle(src)
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", str(HERE / "check_sql_argopt_smt.py")],
                   check=True, cwd=HERE, timeout=120, env=dict(os.environ, TMPDIR=str(HERE)))
    tlc(states, args.require_tlc, max(30, 180 - (monotonic() - start)))
    print(f"[PASS] All checks completed in {monotonic()-start:.2f}s, {src.findings} non-blocking findings")


if __name__ == "__main__":
    try:
        main()
    except (OSError, AssertionError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"[FAIL] {exc}")
