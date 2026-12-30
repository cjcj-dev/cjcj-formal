#!/usr/bin/env python3
"""Finite, deterministic logic checks. No database, Cangjie or source tree needed."""
from collections import deque
from itertools import product
from typing import NamedTuple


def require(ok, *context):
    if not ok:
        raise AssertionError(context)


def control(label, survives, witness):
    require(not survives, "undetected mutation", label, witness)
    print(f"[NEG] rejected {label} at {witness}")


# ------ std.overflow -------------------------------------------------------
# Intrinsic policy assumptions and exceptions are detailed in AUDIT.md.
ZERO = "ArithmeticException"
OVER = "OverflowException"
SHIFT = "OvershiftException"


class Results(NamedTuple):
    checked: object
    wrapping: object
    saturating: object
    throwing: object
    carrying: object


def policies(w, signed, op, x, y=0):
    mask = (1 << w) - 1
    top = mask >> signed
    bottom = -top - 1 if signed else 0

    def narrow(n):
        bits = n & mask
        return bits - (1 << w) if bits > top else bits

    if op in ("shl", "shr"):
        def shift(k):
            return narrow(x << k) if op == "shl" else x >> k

        wrap = shift(y & (w - 1))
        sat = shift(w - 1 if y >= w else y)
        checked = None if y >= w else shift(y)
        throwing = SHIFT if y >= w else shift(y)
    else:
        if op in ("div", "mod"):
            if y == 0:
                return Results(ZERO, ZERO, ZERO, ZERO, ZERO)
            q = abs(x) // abs(y)
            if (x < 0) != (y < 0):
                q = -q
            n = q if op == "div" else x - y * q
        elif op == "pow":
            n = x ** y
        else:
            n = {"add": x+y, "sub": x-y, "mul": x*y,
                 "neg": -x, "inc": x+1, "dec": x-1}[op]
        wrap = narrow(n)
        sat = min(top, max(bottom, n))
        # Both checked operations guard MIN/-1, even for a zero remainder.
        bad_mod = op == "mod" and x == bottom and y == -1
        checked = None if bad_mod or wrap != n else n
        throwing = OVER if n < bottom or n > top else n
    return Results(checked, wrap, sat, throwing, (checked is None, wrap))


def arithmetic_laws(w, signed, op, x, y, result):
    """Independent integer specifications. No machine masks or floating division."""
    m = 2 ** w
    lo = -m // 2 if signed else 0
    hi = lo + m - 1
    checked, wrap, sat, thrown, carry = result
    if op in ("div", "mod") and not y:
        return all(v == ZERO for v in result)
    if not (lo <= wrap <= hi and lo <= sat <= hi and carry == (checked is None, wrap)):
        return False
    if op in ("shl", "shr"):
        def expected(k):
            if op == "shr":
                return x // (2 ** k)
            return lo + (x * (2 ** k) - lo) % m

        return (wrap == expected(y % w) and sat == expected(min(y, w-1))
                and checked == (wrap if y < w else None)
                and thrown == (wrap if y < w else SHIFT))

    if op in ("div", "mod"):
        # Convert Python floor division to truncation using the remainder sign.
        q, r = divmod(x, y)
        if r and (r < 0) != (x < 0):
            q, r = q + 1, r - y
        n = q if op == "div" else r
        fits = lo <= q <= hi
    elif op == "pow":
        n = 1
        for _ in range(y):
            n *= x
        fits = lo <= n <= hi
    else:
        n = {"add": x+y, "sub": x-y, "mul": x*y, "neg": 0-x,
             "inc": x+1, "dec": x-1}[op]
        fits = lo <= n <= hi
    return ((wrap - n) % m == 0
            and checked == (n if fits else None)
            and thrown == (n if lo <= n <= hi else OVER)
            and sat == (lo if n < lo else hi if n > hi else n))


def check_overflow():
    cases = 0
    for w, signed in product((8, 16, 32, 64), (False, True)):
        lo = -(1 << (w-1)) if signed else 0
        hi = lo + (1 << w) - 1
        # Exhaust both byte domains, take boundary products for wider types.
        values = range(lo, hi+1) if w == 8 else sorted(
            {lo, lo+1, hi-1, hi, 0, 1, 2, hi//2} | ({-2, -1} if signed else set()))
        shifts = (*range(w+2), 2*w-1, 2*w, (1 << 64)-1)
        for x in values:
            for y in values:
                pair = {}
                for op in ("add", "sub", "mul", "div", "mod"):
                    result = policies(w, signed, op, x, y)
                    require(arithmetic_laws(w, signed, op, x, y, result), w, signed, op, x, y, result)
                    cases += 1
                    if op in ("div", "mod"):
                        pair[op] = result.wrapping
                if y:
                    q, r = pair["div"], pair["mod"]
                    require((x - q*y - r) % (1 << w) == 0
                            and abs(r) < abs(y) and r*x >= 0, x, y, q, r)
            for op, operands in (("inc", (0,)), ("dec", (0,)), ("neg", (0,)),
                                 ("shl", shifts), ("shr", shifts),
                                 ("pow", (0, 1, 2, 3, 62, 63, 64, 65) if signed and w == 64 else ())):
                for y in operands:
                    result = policies(w, signed, op, x, y)
                    require(arithmetic_laws(w, signed, op, x, y, result), w, signed, op, x, y, result)
                    cases += 1
    print(f"[PASS] overflow {cases} policy vectors")
    for label, op, x, y, change in (
        ("lost carry", "add", 127, 1, dict(carrying=(False, -128))),
        ("wrap instead of clamp", "neg", -128, 0, dict(saturating=-128)),
        ("accept width shift", "shl", 1, 8, dict(checked=1, carrying=(False, 1))),
        ("clamp wrapping count", "shr", 64, 8, dict(wrapping=0, carrying=(True, 0))),
        ("floor remainder", "mod", -7, 3, dict(wrapping=2, carrying=(False, 2))),
        ("accept checked MIN mod -1", "mod", -128, -1, dict(checked=0, carrying=(False, 0))),
        ("zero divisor as None", "div", 1, 0, dict(checked=None)),
    ):
        mutant = policies(8, True, op, x, y)._replace(**change)
        control(label, arithmetic_laws(8, True, op, x, y, mutant), (op, x, y))


# ------ std.argopt.parseArguments (arg_opt.cj:557-812) --------------------
# Every option and NonOptions has an action. Record invocations as values.
FLAG, REQUIRED, OPTIONAL = "NoValue", "RequiredValue", "OptionalValue"
SPECS = (("alpha", "a", FLAG), (None, "b", FLAG), ("out", "o", REQUIRED),
         ("pick", "p", OPTIONAL), ("ab", None, FLAG))


def register(specs):
    short, long = {}, {}
    for name, rune, mode in specs:
        if rune is not None and (rune in short or rune in long):
            raise ValueError(rune)
        if name is not None and (name in long or (len(name.encode()) == 1 and name in short)):
            raise ValueError(name)
        if rune is not None:
            short[rune] = (name or rune, mode)
        if name is not None:
            long[name] = (rune or name, mode)
    return short, long


SHORT, LONG = register(SPECS)


class ParseResult(NamedTuple):
    error: str
    options: dict
    positional: tuple
    callbacks: tuple


def parse(args, fault=""):
    i, state = 0, "Start"
    options, positional, pending, calls = {}, [], [], []

    def record(key, alias, value):
        options[key] = value
        if fault != "omit alias":
            options[alias] = value
        event = (SHORT[key][0] if key in SHORT else key, value)
        pending.append(event)
        if fault == "eager action":
            calls.append(event)

    def option(token):
        nonlocal i
        double = token.startswith("--")
        body = token[2 if double else 1:]
        if not body:
            return "empty"
        name, eq, value = body.partition("=")
        if name in LONG:  # Single dash tries long first too.
            alias, mode = LONG[name]
            if eq and mode == FLAG:
                return "unexpected"
            if not eq and mode == REQUIRED:
                if i+1 == len(args):
                    return "missing"
                i += 1
                value = args[i]
            record(name, alias, value)
            return ""
        if double:
            return "unknown"
        # The prefix stops at the first unknown, repeated or value-taking rune.
        for j, key in enumerate(body):
            if key not in SHORT:
                return "unknown"
            alias, mode = SHORT[key]
            if mode == FLAG:
                if alias in options:
                    return "internal" if j == len(body)-1 else "unknown"
                record(key, alias, "")
            else:
                value = body[j+1:]
                if mode == REQUIRED and not value:
                    if i+1 == len(args):
                        return "missing"
                    i += 1
                    value = args[i]
                record(key, alias, value)
                break
        return ""

    while i < len(args):
        cur = args[i]
        # Rank falls even on Start -> Option/NonOption, which reuses i.
        rank = 2*(len(args)-i) + (state == "Start")
        if state == "Start":
            if cur == "--":
                state = "Start" if fault == "ignore terminator" else "End"
                i += 1
            else:
                state = "Option" if cur.startswith("-") else "NonOption"
        elif state == "Option":
            error = option(cur)
            if error:
                # The failed parse publishes no ParsedArguments.
                return ParseResult(error, {}, (), tuple(calls))
            state = "Start"
            i += 1
        else:
            require(state in ("NonOption", "End"), state)
            positional.append(cur)
            if state == "NonOption":
                state = "Start"
            i += 1
        require(0 <= i <= len(args) and 2*(len(args)-i) + (state == "Start") < rank, args, i)
    calls.extend(pending)
    calls.append(("NonOptions", tuple(positional)))
    return ParseResult("", options, tuple(positional), tuple(calls))


# Independent token meanings for the bounded language. None takes the next
# token literally, including "--". Upper-case A/B encode guarded short flags.
ATOMS = {
    "-a": (("A", ""),), "-b": (("B", ""),), "-ba": (("B", ""), ("A", "")),
    "-aa": (("A", ""), ("A", "")), "-ab": (("ab", ""),),
    "--alpha": (("alpha", ""),), "--alpha=x": "unexpected",
    "-o": (("out", None),), "-ox": (("out", "x"),), "-ao": (("A", ""), ("out", None)),
    "-aox": (("A", ""), ("out", "x")), "--out": (("out", None),),
    "--out=": (("out", ""),), "--out=x=y": (("out", "x=y"),),
    "-p": (("pick", ""),), "-apx": (("A", ""), ("pick", "x")),
    "--pick": (("pick", ""),), "--pick=x": (("pick", "x"),),
    "-": "empty", "--a": "unknown", "-az": (("A", ""), ("unknown", "")),
}
ALIASES = {"alpha": ("a", "alpha"), "b": ("b",), "ab": ("ab",),
           "out": ("o", "out"), "pick": ("p", "pick")}


def reference_parse(args):
    events, rest, seen = [], [], set()
    tokens = iter(args)
    for token in tokens:
        if token == "--":
            rest.extend(tokens)
            break
        if token not in ATOMS:
            rest.append(token)
            continue
        atom = ATOMS[token]
        if isinstance(atom, str):
            return ParseResult(atom, {}, (), ())
        for j, (tag, value) in enumerate(atom):
            key = {"A": "alpha", "B": "b"}.get(tag, tag)
            if tag == "unknown":
                return ParseResult("unknown", {}, (), ())
            if tag in ("A", "B") and key in seen:
                error = "internal" if j+1 == len(atom) else "unknown"
                return ParseResult(error, {}, (), ())
            if value is None:
                value = next(tokens, None)
                if value is None:
                    return ParseResult("missing", {}, (), ())
            events.append((key, value))
            seen.add(key)
    options = {name: val for key, val in events for name in ALIASES[key]}
    return ParseResult("", options, tuple(rest), (*events, ("NonOptions", tuple(rest))))


def check_argopt():
    unicode_short, unicode_long = (None, "é", FLAG), ("é", None, FLAG)
    short, long = register((unicode_short, unicode_long))
    require("é" in short and "é" in long, short, long)
    for pair in ((SPECS[0], SPECS[0]), (("a", None, FLAG), SPECS[0]),
                 (SPECS[0], ("a", None, FLAG)), (SPECS[-1], SPECS[-1]),
                 (unicode_long, unicode_short)):
        try:
            register(pair)
        except ValueError:
            continue
        raise AssertionError(("duplicate accepted", pair))
    alphabet = (*ATOMS, "", "file", "--")
    errors = set()
    cases = 0
    for length in range(4):
        for args in product(alphabet, repeat=length):
            result = parse(args)
            expected = reference_parse(args)
            require(result == expected, args, result, expected)
            errors.add(result.error)
            cases += 1
    require(errors == {"", "empty", "missing", "unexpected", "unknown", "internal"}, errors)
    print(f"[PASS] argopt {cases} argv sequences, duplicate specs and all error classes")
    print("[FIND] -aa reaches internal error, duplicate é depends on registration order")
    for fault, args in (("eager action", ("-a", "--a")), ("omit alias", ("-ox",)),
                        ("ignore terminator", ("--", "-a"))):
        control(fault, parse(args, fault) == reference_parse(args), args)


# ------ std.database.sql ---------------------------------------------------
# Three single-use proxy identities. A failed construction can be retried.
# Keep released identities to test stale close attempts after a new checkout.
class Proxy(NamedTuple):
    state: str = "new"
    entry: int = 0
    tx: str = "none"
    points: tuple = ()


class Pool(NamedTuple):
    closed: bool = False
    count: int = 0
    made: int = 0
    idle: tuple = ()
    destroyed: tuple = ()
    clients: tuple = (Proxy(),) * 3

    def update(self, i, proxy, **pool):
        clients = self.clients[:i] + (proxy,) + self.clients[i+1:]
        return self._replace(clients=clients, **pool)

    def discard(self, entries):
        return self._replace(count=self.count-len(entries),
                             destroyed=tuple(sorted(self.destroyed + entries)))


def transactions(p, fault):
    if p.tx == "none":
        yield "begin", p._replace(tx="active")
    if p.tx == "active":
        for end in ("commit", "rollback"):
            yield end, p._replace(tx=end, points=p.points if fault == "retain points" else ())
        for name in ("x", "y"):
            if name not in p.points:
                yield "save " + name, p._replace(points=p.points+(name,))
            else:
                j = p.points.index(name)
                kept = j if fault == "drop target" else j+1
                yield "rollback to " + name, p._replace(points=p.points[:kept])
                yield "release " + name, p._replace(points=p.points[:j])
    if p.tx == "commit" and fault == "double finish":
        yield "rollback", p._replace(tx="rollback")


def pool_steps(s, capacity, fault="", disciplined=True):
    if not s.closed:
        yield "close", s.discard(s.idle)._replace(closed=True, idle=())
    # An atomic idle sweep can remove expired entries or keep just the
    # first maxIdleSize eligible entries. These are distinct from capacity.
    for j, e in enumerate(s.idle):
        yield "expire", s.discard((e,))._replace(idle=s.idle[:j]+s.idle[j+1:])
    for limit in (0, 1):
        if len(s.idle) > limit:
            keep = 0 if fault == "trim all" else limit
            yield f"trim {limit}", s.discard(s.idle[keep:])._replace(idle=s.idle[:keep])
    for i, p in enumerate(s.clients):
        tag = f"{i}."
        if p.state == "new" and not s.closed:
            if s.idle:
                yield tag+"reuse", s.update(i, Proxy("held", s.idle[0]), idle=s.idle[1:])
            elif s.count < capacity or fault == "ignore capacity":
                yield tag+"reserve", s.update(i, Proxy("pending"), count=s.count+1)
            # At capacity a timeout has no effect on the pool.
        elif p.state == "pending":
            yield tag+"fail", s.update(i, Proxy(), count=s.count-(fault != "leak reservation"))
            e = s.made+1
            yield tag+"create", s.update(i, Proxy("held", e), made=e)
        elif p.state == "held":
            for action, after in transactions(p, fault):
                yield tag+action, s.update(i, after)
            # The caller discipline is stronger than ProxyConnection.close.
            if not disciplined or p.tx != "active":
                yield tag+"proxy close", s.update(i, p._replace(state="returning"))
        elif p.state == "returning":
            returned = s.update(i, p._replace(state="released"))
            if not s.closed or fault == "requeue closed":
                yield tag+"enqueue", returned._replace(idle=s.idle+(p.entry,))
            yield tag+"discard", returned.discard((p.entry,))
        elif p.state == "released" and fault == "repeat close":
            yield tag+"proxy close", s.update(i, p._replace(state="returning"))


def pool_violation(before, s, capacity, label=""):
    pending = sum(p.state == "pending" for p in s.clients)
    occupied = tuple(p.entry for p in s.clients if p.state in ("held", "returning"))
    if not 0 <= s.count <= capacity:
        return "capacity"
    if s.count != s.made - len(s.destroyed) + pending:
        return "accounting"
    if sorted(occupied+s.idle+s.destroyed) != list(range(1, s.made+1)):
        return "ownership"
    if s.closed and s.idle:
        return "closed queue"
    if before.closed and (not s.closed or s.count > before.count):
        return "shutdown"
    if label.startswith("trim "):
        if len(s.idle) != int(label[-1]) or s.idle != before.idle[:len(s.idle)]:
            return "idle prefix"
    if "." in label:
        client, action = label.split(".")
        old, new = before.clients[int(client)], s.clients[int(client)]
        if action.startswith(("rollback to ", "release ", "save ")):
            target = action[-1]
            if old.tx != "active" or new.tx != "active":
                return "inactive savepoint"
            if action.startswith("save "):
                if target in old.points or new.points != (*old.points, target):
                    return "invalid save"
            elif (target not in old.points or new.points != old.points[:len(new.points)]
                  or len(new.points) != old.points.index(target) + action.startswith("rollback")):
                return "savepoint prefix"
        if action == "reuse" and (new.entry != before.idle[0] or s.idle != before.idle[1:]):
            return "FIFO"
    for old, p in zip(before.clients, s.clients):
        if old.state == "released" and p != old:
            return "stale proxy"
        if p.points and p.tx != "active":
            return "orphan savepoint"
        if len(set(p.points)) != len(p.points) or not set(p.points) <= {"x", "y"}:
            return "invalid savepoint"
        if p.tx == "active" and p.state != "held":
            return "unowned transaction"
        if old.tx != p.tx and (old.tx, p.tx) not in {
                ("none", "active"), ("active", "commit"), ("active", "rollback")}:
            return "transaction order"
    return ""


def explore(capacity, fault=""):
    start = Pool()
    require(not pool_violation(start, start, capacity), start)
    todo = deque([start])
    paths = {start: ()}
    actions = set()
    examples = {}
    edges = 0
    while todo:
        s = todo.popleft()
        for label, after in pool_steps(s, capacity, fault):
            edges += 1
            action = label.split(".")[-1]
            actions.add(action)
            problem = pool_violation(s, after, capacity, label)
            if problem:
                return problem, paths[s]+(label,)
            if after not in paths:
                paths[after] = paths[s]+(label,)
                todo.append(after)
            if action == "close" and any(p.state == "held" for p in after.clients):
                examples.setdefault("close with borrower", paths[s]+(label,))
            if action == "create" and s.closed:
                examples.setdefault("in-flight create", paths[s]+(label,))
            if action == "trim 0":
                examples.setdefault("default trim", paths[s]+(label,))
    if not fault:
        expected = {"reserve", "create", "fail", "reuse", "proxy close", "enqueue", "discard",
                    "close", "expire", "trim 0", "begin", "commit", "rollback",
                    "save x", "save y", "rollback to x", "release y"}
        if capacity > 1:
            expected.add("trim 1")
        require(expected <= actions and len(examples) == 3, expected-actions, examples)
        print(f"[PASS] SQL capacity {capacity}, {len(paths)} states, {edges} edges")
        if capacity == 1:
            for case, path in examples.items():
                print(f"[FIND] {case}", " -> ".join(path))
    return "", ()


def check_sql():
    for capacity in (1, 2):
        problem, path = explore(capacity)
        require(not problem, problem, path)
    for fault, expected in (("ignore capacity", "capacity"), ("leak reservation", "accounting"),
                            ("requeue closed", "closed queue"), ("repeat close", "ownership"),
                            ("retain points", "orphan savepoint"), ("double finish", "transaction order"),
                            ("drop target", "savepoint prefix"), ("trim all", "idle prefix")):
        problem, path = explore(2 if fault == "trim all" else 1, fault)
        control(fault, problem != expected, " -> ".join(path))

    # Remove just the client precondition, leaving the source close rules.
    # A driver that does no implicit cleanup can expose the same entry again.
    s = Pool()
    path = ("0.reserve", "0.create", "0.begin", "0.proxy close", "0.enqueue", "1.reuse")
    for action in path:
        s = dict(pool_steps(s, 1, disciplined=False))[action]
    a, b, _ = s.clients
    require(a.tx == "active" and a.state == "released" and b.state == "held"
            and a.entry == b.entry, s)
    print("[FIND] active transaction with undisciplined return", " -> ".join(path))


if __name__ == "__main__":
    check_overflow()
    check_argopt()
    check_sql()
