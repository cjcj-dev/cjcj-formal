#!/usr/bin/env python3
"""Finite pure models. Run with Python 3.10+, without a checkout, SDK or input files."""
from collections import Counter, deque
from itertools import product
import re
from struct import pack, unpack_from


def check(condition, *context):
    if not condition:
        raise AssertionError(context)


def control(label, oracle, normal, mutated):
    """Require the same observation to accept the model and kill the mutant."""
    check(normal == oracle, label, normal, oracle)
    check(mutated != oracle, "surviving negative control", label, mutated)
    print(f"[NEG] {label} caught")


def words(alphabet, depth):
    for length in range(depth + 1):
        yield from product(alphabet, repeat=length)


# cjtrace-recover. Model one nonempty ASCII mapping line at a time.
FILTER = {"user.main", "cj_entry$", "_CN8std$core", "rt$"}


def parse_row(line):
    fields = [s for s in line.replace("\r", "").split(" ") if s]
    if len(fields) not in (2, 3):
        return None
    return (*fields, "") if len(fields) == 2 else tuple(fields)


def load(table, row, fault=None):
    if row is None:
        return None
    name, key, path = row
    if key in table:
        prev, source = table[key]
        if (name != prev or (path and source and path != source)) and fault != "overwrite":
            return None
        if not path and fault != "erase":
            return table
    return {**table, key: (name, path)}


def inverse_spec(rows):
    if None in rows:
        return None
    result = {}
    for key in {k for _, k, _ in rows}:
        names = {n for n, k, _ in rows if k == key}
        paths = {p for _, k, p in rows if k == key and p}
        if len(names) != 1 or len(paths) > 1:
            return None
        result[key] = (names.pop(), next(iter(paths), ""))
    return result


FRAME = re.compile(r"\s*at \S*\(\S*:\S*\)")
NAME = re.compile(r"at \S*\(")


def recover(table, trace, demangle=str, fault=None):
    out = []
    for line in trace.replace("\r", "").split("\n"):
        if not line:
            continue
        if not FRAME.fullmatch(line):
            out.append(line)
            continue
        name = NAME.search(line)[0][3:-1]
        key = name.lstrip("_") if fault == "strip all" else name.removeprefix("_")
        if key not in table:
            out.append(line)
            continue
        orig, path = table[key]
        if orig in FILTER:
            continue
        dem = demangle(orig)
        if not dem:
            return "", False
        line = NAME.sub(lambda _: "at " + dem + "(", line)
        out.append(line.replace("(SOURCE:", "(" + path + ":").replace(":0)", ")"))
    return "".join(line + "\n" for line in out), True


def traces():
    rows = tuple(product(("A", "B", "user.main"), ("x", "y"), ("", "p", "q")))
    for row in rows:
        check(parse_row("  ".join(row) + "\r") == row, row)
    for bad in ("A", "A\tx", "  ", "A x p extra"):
        check(parse_row(bad) is None, bad)

    # History is part of each BFS state, including duplicates and file order.
    queue = deque([((), {})])
    rejects = accepted = 0
    tables = set()
    while queue:
        history, table = queue.popleft()
        check(table == inverse_spec(history), history, table)
        if table is None:
            rejects += 1
            continue  # main exits before recoverTrace
        accepted += 1
        tables.add(tuple(sorted(table.items())))
        if len(history) < 3:
            for row in rows + (None,):
                queue.append((history + (row,), load(table, row)))

    cases = 0
    for items in sorted(tables):
        table = dict(items)
        for token, key in (("x", "x"), ("_x", "x"), ("__x", "_x"), ("y", "y"), ("z", "z")):
            for source, number in product(("SOURCE", "f.cj"), ("0", "7")):
                raw = f"  at {token}({source}:{number})"
                expected = raw + "\n"
                if key in table:
                    orig, path = table[key]
                    loc = path if source == "SOURCE" else source
                    suffix = "" if number == "0" else ":" + number
                    expected = "" if orig in FILTER else f"  at {orig}({loc}{suffix})\n"
                result = recover(table, "message\r\n\n" + raw + "\nend")
                check(result == ("message\n" + expected + "end\n", True), items, raw, result)
                cases += 1
    t = {"x": ("A", "p")}
    frame = "at x(SOURCE:0)"
    for name in FILTER:
        check(recover({"x": (name, "")}, frame) == ("", True), name)
    for line in ("at x(p)", "at x(p:1) extra", "at x(a b:2)", "prefix " + frame):
        check(recover(t, line) == (line + "\n", True), line)
    check(recover(t, "msg\n" + frame, lambda _: "") == ("", False))
    check(recover(t, frame, lambda _: "pkg.A") == ("at pkg.A(p)\n", True))
    print(f"[PASS] trace BFS {accepted} accepted prefixes, {rejects} rejected, "
          f"{len(tables)} maps, {cases} frame cases")
    for row, fault in [(("B", "x", "p"), "overwrite"), (("A", "x", "q"), "overwrite"),
                       (("A", "x", ""), "erase")]:
        control(f"map {fault} with {row}", inverse_spec((("A", "x", "p"), row)),
                load(t, row), load(t, row, fault))
    raw = "at __x(SOURCE:0)"
    control("strip all underscores", (raw + "\n", True), recover(t, raw),
            recover(t, raw, fault="strip all"))
    shadow = {**t, "_x": ("B", "q")}
    check(recover(shadow, "at _x(SOURCE:0)") == ("at A(p)\n", True))
    check(recover(shadow, raw) == ("at B(q)\n", True))
    print("[FIND] raw _x selects x even when _x has its own entry")


# cjprof. IDs in the trace table are leaf first. IDs 7, 8 and 9 exercise errors.
FRAMES = {1: "a", 2: "b"}
STACKS = {1: (1,), 2: (2,), 3: (1, 2), 4: (2, 1), 5: (1, 1),
          6: (2, 1, 2), 7: (), 8: (3,)}
MASK = (1 << 32) - 1


def stack_key(names):
    return "".join(f"{len(n.encode())}:{n}" for n in names)


def writer_counts(stream, fault=None):
    # Use fixed trace IDs for the bounded stacks, up to renaming by first use.
    index = {}
    counts = Counter()
    for tid in stream:
        if not STACKS[tid]:
            continue
        key = stack_key(FRAMES[i] for i in STACKS[tid])
        slot = index.setdefault(key, tid)
        if fault == "reset":
            counts[slot] = 0
        counts[slot] += 1
    return counts


def payload(period, pairs):
    # ProfileWriter.big(...,4) writes the low four bytes of a UInt64.
    return pack(">II", period, len(pairs)) + b"".join(
        pack(">II", count & MASK, tid) for count, tid in pairs)


def parse_samples(records, fault=None):
    samples = {}
    for data in records:
        if len(data) < 8:
            return None
        period, size = unpack_from(">II", data)
        if len(data) != 8 + size * 8:
            return None
        entries = samples.setdefault(period, {})
        for i in range(size):
            count, tid = unpack_from(">II", data, 8 + 8*i)
            if fault == "sum":
                count += entries.get(tid, 0)
            entries[tid] = count
    return samples


def report(samples, fault=None):
    total = 0
    flat, children, tree = Counter(), Counter(), Counter()
    for entries in samples.values():
        for tid, weight in entries.items():
            ids = STACKS.get(tid)
            if not ids or any(i not in FRAMES for i in ids):
                return None
            names = tuple(FRAMES[i] for i in ids)
            total += weight
            for name in names:
                children[name] += weight
            flat[names[-1 if fault == "caller" else 0]] += weight
            if fault == "all frames":
                for name in names[1:]:
                    flat[name] += weight
            if len(names) == 1:
                children[names[0]] -= weight
            path = ()
            tree[path] += weight
            for name in reversed(names):
                path += (name,)
                tree[path] += weight if fault != "unit" else 1
    return (total, flat, children, tree) if total else None


def terminal_weights(tree):
    # A stack may end at an internal node when another stack extends it.
    ends = tree.copy()
    for path, count in tree.items():
        if path:
            ends[path[:-1]] -= count
    return ends


def verify_report(events, samples):
    # Independent last-occurrence specification on a flat event stream.
    latest = {}
    for p, tid, n in reversed(events):
        latest.setdefault((p, tid), n)
    check({(p, t): n for p, e in samples.items() for t, n in e.items()} == latest, events)
    result = report(samples)
    mass = sum(latest.values())
    if mass == 0:
        check(result is None, events)
        return
    total, flat, children, tree = result
    ends = terminal_weights(tree)
    expected = Counter()
    for (_, tid), n in latest.items():
        expected[tuple(FRAMES[i] for i in STACKS[tid][::-1])] += n
    check(total == mass == sum(flat.values()) == tree[()] == sum(ends.values()), events)
    check(ends == expected and all(n >= 0 for n in ends.values()), events, ends)
    for name in FRAMES.values():
        check(flat[name] == sum(n for path, n in expected.items() if path[-1] == name), events)
        check(children[name] == sum(n * path.count(name) for path, n in expected.items()
                                    if len(path) > 1), events)


def profiles():
    names = ("a", "b", "a:b", "b:c", "c", "", "\0", "名")
    keys = {}
    for stack in words(names, 3):
        if stack:
            check(keys.setdefault(stack_key(stack), stack) == stack, stack)
    streams = 0
    for stream in words(range(1, 8), 4):
        counts = writer_counts(stream)
        record = payload(1, [(n, tid) for tid, n in counts.items()])
        events = [(1, tid, stream.count(tid)) for tid in range(1, 7) if tid in stream]
        verify_report(events, parse_samples([record]))
        streams += 1
    pairs = ((1, 1), (2, 1))
    record = payload(1, pairs)
    for bad in [record[:i] for i in range(len(record))] + [record + b"!"]:
        check(parse_samples([bad]) is None, bad)
    for tid in (7, 8, 9):
        check(report(parse_samples([payload(1, ((1, 1), (0, tid)))])) is None, tid)
    alphabet = tuple(product((1, 2), range(1, 7), (0, 1, 3)))
    encoded = {(p, t, n): payload(p, ((n, t),)) for p, t, n in alphabet}
    cases = 0
    for events in words(alphabet, 3):
        samples = parse_samples(encoded[e] for e in events)
        verify_report(events, samples)
        cases += 1
    print(f"[PASS] profile {len(keys)} stack keys, {streams} writer streams, "
          f"{cases} sample streams")
    control("reset repeated stack", {1: 2}, writer_counts((1, 1)), writer_counts((1, 1), "reset"))
    control("add duplicate IDs", {1: {1: 2}}, parse_samples([record]),
            parse_samples([record], "sum"))
    sample = {1: {3: 3}}
    for fault in ("caller", "all frames"):
        control(f"self charged to {fault}", {"a": 3}, report(sample)[1], report(sample, fault)[1])
    control("unweighted flame increments", Counter({("b", "a"): 3}),
            terminal_weights(report(sample)[3]), terminal_weights(report(sample, "unit")[3]))
    check(report(parse_samples([record]))[0] == 2)
    wrapped = parse_samples([payload(1, ((1 << 32, 1),))])
    check(wrapped == {1: {1: 0}} and report(wrapped) is None)
    check(report({1: {5: 1}})[2]["a"] == 2)
    print("[FIND] duplicate (period, trace) weights 1,2 yield 2")
    print("[FIND] a 2^32 writer count yields 0")
    print("[FIND] one recursive (a,a) sample gives children[a] = 2")


# cjcompat. Project the catalog to selected rule IDs and API/ABI masks.
API, ABI, BOTH = 1, 2, 3
PKG = "PACKAGE_DECL_CHANGED"
DELETE = "FUNC_DELETED"
ACCESS = "FUNC_ACCESS_MODIFIER_MODIFIED"
ADDED = "CLASS_INSTANCE_MEMBER_FUNC_ADDED"
WIDEN = "FUNC_CHANGE_TYPE_OF_PARAMETER"
NARROW = "FUNC_CHANGE_TYPE_OF_PARAMETER_NOT_PARENT_TYPE"
RETURN = "FUNC_RETURN_TYPE_SUBTYPE"
VALUE = "FUNC_RETURN_TYPE_CLASS_LIKE"
ARITY = "FUNC_NUM_PARAMS"
APPEND = "FUNC_PARAM_ADDED_ABI"
NAMED = "FUNC_PARAMETER_UNNAMED_TO_NAMED"
CATALOG = {PKG: BOTH, DELETE: BOTH, ACCESS: BOTH, ADDED: API, WIDEN: ABI,
           NARROW: BOTH, RETURN: BOTH, VALUE: ABI, ARITY: BOTH, APPEND: ABI, NAMED: BOTH}


def header_ok(errors, has_version):
    return not errors and has_version


def emit(events, flags, fault=None):
    mode = flags or BOTH
    findings = []
    used = set()
    for rule, bad, old, new in events:
        if not bad:
            continue
        mask = CATALOG[rule]
        if fault == "union":
            mask |= mode
        elif not ((mode & API and mask & API) or (mode & ABI and mask & ABI)):
            continue
        key = rule if fault == "collapse" else (rule, old, new)
        if key not in used:
            used.add(key)
            findings.append((rule, old, new, mask & mode))
    return findings


def run(before, after, events, flags):
    # Successful loading except for the two header predicates. Compare package
    # name and normalized access first. Event inputs are already matched nodes.
    for header, _ in (before, after):
        if not header_ok(*header):
            return 1, []
    if before[1] != after[1]:
        events = [(PKG, True, None, None)]
    return 0, emit(events, flags)


def signature(a, b, fault=None):
    # One visible, non-open function. Unnamed parameter, unchanged identifier.
    # Base is an interface implemented by Child (class) and Value (struct).
    def sub(child, parent):
        return child == parent or (parent == "Base" and child in ("Child", "Value"))

    param, result = a
    new_param, new_result = b
    rules = []
    if param != new_param:
        wider = sub(new_param, param) if fault == "reverse" else sub(param, new_param)
        rules.append(WIDEN if wider else NARROW)
    if result != new_result:
        if not sub(new_result, result):
            rules.append(RETURN)
        elif result == "Value" or new_result == "Value":
            rules.append(VALUE)
    return rules


def parameter_rules(ctor, old, new):
    # Each parameter is (identifier, type, named, has default). This projection
    # retains the arity rules and the unnamed-to-named rule for one old parameter.
    appended = ctor and len(new) == len(old) + 1
    if appended:
        appended = all(x[:2] == y[:2] for x, y in zip(old, new)) and all(new[-1][2:])
    if appended:
        return [APPEND]
    if len(old) != len(new):
        return [ARITY]
    return [NAMED] if not old[0][2] and new[0][2] else []


def compatibility():
    headers = tuple(product((0, 1), (False, True)))
    packages = tuple(product(("p", "q"), ("public", "internal")))
    libs = tuple(product(headers, packages))
    deleted = (DELETE, True, 1, None)
    for a, b in product(libs, repeat=2):
        code, findings = run(a, b, [deleted], 0)
        if a[0] != (0, True) or b[0] != (0, True):
            check((code, findings) == (1, []), a, b)
        else:
            expected = (PKG, None, None, BOTH) if a[1] != b[1] else (DELETE, 1, None, BOTH)
            check((code, findings) == (0, [expected]), a, b)

    types = ("Base", "Child", "Value", "Other")
    signatures = tuple(product(types, repeat=2))
    for a, b in product(signatures, repeat=2):
        expected = []
        if a[0] != b[0]:
            expected.append(WIDEN if (a[0], b[0]) in {("Child", "Base"), ("Value", "Base")}
                            else NARROW)
        if a[1] != b[1] and (a[1], b[1]) != ("Base", "Child"):
            expected.append(VALUE if (a[1], b[1]) == ("Base", "Value") else RETURN)
        check(signature(a, b) == expected, a, b)
    old = (("x", "Base", False, False),)
    tail = ("y", "Base", True, True)
    param_cases = 0
    tails = ((), (("y", "Base", False, False),), (("y", "Base", True, False),), (tail,))
    for ctor, key, ty, named, extra in product((False, True), ("x", "z"), types,
                                               (False, True), tails):
        prefix = ((key, ty, named, False),)
        new = prefix + extra
        if not extra:
            expected = [NAMED] if named else []
        else:
            expected = [APPEND] if ctor and extra == (tail,) and (key, ty) == ("x", "Base") else [ARITY]
        check(parameter_rules(ctor, old, new) == expected, new)
        param_cases += 1

    # Candidate diagnostics include gates from Deleted, CompareModifiers and
    # AddedCallable. The latter takes HasUnimplemented as an abstract input.
    events = [(DELETE, visible, 1, None) for visible in (False, True)]
    events += [(ACCESS, not new_visible, 1, 2) for new_visible in (False, True)]
    events += [(ADDED, unimplemented, None, 2) for unimplemented in (False, True)]
    events += [(rule, True, 1, 2) for rule in (WIDEN, NARROW, RETURN, VALUE, ARITY, APPEND, NAMED)]
    events += [(ACCESS, True, 1, 3), (ACCESS, True, 4, 2)]
    streams = 0
    for seq in words(events, 3):
        unique = list(dict.fromkeys((r, x, y) for r, bad, x, y in seq if bad))
        by_mode = [emit(seq, mode) for mode in range(4)]
        check(by_mode[0] == by_mode[BOTH], seq)
        for mode in (API, ABI, BOTH):
            expected = [(r, x, y, mode & CATALOG[r]) for r, x, y in unique if mode & CATALOG[r]]
            check(by_mode[mode] == expected, seq, mode)
        streams += 1
    print(f"[PASS] compatibility {len(libs)**2} library pairs, {len(signatures)**2} "
          f"signature pairs, {param_cases} parameter cases, {streams} streams in four modes")
    a, b = ("Child", "Base"), ("Base", "Child")
    control("reverse parameter variance", [WIDEN], signature(a, b), signature(a, b, "reverse"))
    one = [(ADDED, True, None, 2)]
    control("leak API-only rule into ABI", [], emit(one, ABI), emit(one, ABI, "union"))
    two = [deleted, (DELETE, True, 2, None)]
    control("deduplicate by rule alone", [(DELETE, 1, None, BOTH), (DELETE, 2, None, BOTH)],
            emit(two, 0), emit(two, 0, "collapse"))
    changed = (("x", "Base", True, False),)
    check(parameter_rules(True, old, changed) == [NAMED])
    rules = parameter_rules(True, old, changed + (tail,))
    check(rules == [APPEND] and not emit([(r, True, 1, 2) for r in rules], API))
    print("[FIND] appending a defaulted constructor parameter can mask a namedness change")


if __name__ == "__main__":
    traces()
    profiles()
    compatibility()
    print("[PASS] all bounded checks and negative controls")
