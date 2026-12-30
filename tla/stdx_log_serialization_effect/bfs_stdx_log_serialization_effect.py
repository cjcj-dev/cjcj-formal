#!/usr/bin/env python3
"""Finite, deterministic stdx models. No checkout, compiler or services needed."""
import json
import re
import struct
from collections import deque
from itertools import product
from typing import NamedTuple


class Violation(Exception):
    pass


def check(ok, rule, witness):
    if not ok:
        raise Violation(rule, witness)


def control(model, mutation, expected_rule):
    """Only the targeted violation counts as a successful negative control."""
    try:
        model(mutation)
    except Violation as err:
        if err.args[0] != expected_rule:
            raise
        print(f"[NEG] {mutation} caught by {expected_rule} at {err.args[1]!r}")
        return
    raise RuntimeError(f"undetected mutation: {mutation}")


# --- effect/common.cj and immediate.cj, plus a scoped one-shot contract ---

FRAMES = ("A", "B", "AB", "ABAA", "ABAB")
OUTCOMES = ("Result", "Exc", "Err")


class Call(NamedTuple):
    token: int
    command: str
    saved: int
    owner: int  # zero-based index, also the depth visible inside h(cmd)
    slot: int
    deferred: bool = False


class State(NamedTuple):
    stack: tuple = ()
    active: tuple = ()
    calls: tuple = ()
    # A token's history is empty until consumed. Keep it after scope exit.
    history: tuple = ()
    finalizing: bool = False


def dispatch(stack, cmd, fault):
    frames = range(len(stack))
    for i in frames if fault == "outer-first" else reversed(frames):
        cases = stack[i]
        extra = list(range(2, len(cases)))
        if fault != "forward-extra":
            extra.reverse()
        for j in extra + [1, 0]:
            if j < len(cases) and cases[j] == cmd:
                return i, j
    return None


def step(s, fault):
    if s.finalizing:
        yield "finalize", s._replace(stack=s.stack[:-1], finalizing=False)
        return
    if not s.calls:
        if len(s.stack) < 3:
            for f in FRAMES:
                frames = s.stack + (f,)
                yield "start " + f, s._replace(stack=frames, active=frames)
        if s.stack:
            yield "leave", s._replace(active=s.active[:-1], finalizing=True)
    if not s.calls or not s.calls[-1].deferred or fault == "run-parked":
        for cmd in "AB":
            hit = dispatch(s.active, cmd, fault)
            if hit is None:
                yield "unhandled" if cmd == "A" else "default", s
            elif len(s.history) < 3:
                i, j = hit
                k = Call(len(s.history), cmd, len(s.active), i, j)
                yield "perform " + cmd, s._replace(
                    active=s.active[:i + (fault == "self-visible")],
                    calls=s.calls + (k,), history=s.history + ((),))
    if s.calls:
        k = s.calls[-1]
        if not k.deferred:
            parked = k._replace(deferred=True)
            yield "defer", s._replace(calls=s.calls[:-1] + (parked,))
        for result in OUTCOMES:
            old = s.stack[:k.saved]
            if fault == "leak-on-error" and result == "Err":
                old = s.active
            h = list(s.history)
            h[k.token] += (result,)
            mode = "later " if k.deferred else "now "
            yield mode + result, s._replace(
                active=old, calls=s.calls[:-1], history=tuple(h))
    for t, delivered in enumerate(s.history):
        if delivered:
            if fault == "reuse-token":
                h = list(s.history)
                h[t] += ("Result",)
                yield "double", s._replace(history=tuple(h))
            else:
                yield "double", s  # DoubleResumeException
        elif t != s.calls[-1].token:
            yield "not-top", s  # cannot bypass a nested invocation


def effects(fault=None):
    todo = deque([State()])
    seen = set(todo)
    covered = set()
    edges = 0
    while todo:
        s = todo.popleft()
        for action, n in step(s, fault):
            edges += 1
            covered.add(action)
            witness = (s, action)
            if s.calls and s.calls[-1].deferred:
                check(action.startswith("later ") or action in ("double", "not-top"),
                      "suspended", witness)
            if action == "leave":
                check(not s.calls and n.finalizing and n.active == s.stack[:-1],
                      "before-finalizer", witness)
            if s.finalizing:
                check(action == "finalize" and n.stack == s.stack[:-1]
                      and not n.finalizing, "pop-once", witness)
            if action in ("unhandled", "default"):
                cmd = "A" if action == "unhandled" else "B"
                check(n == s and all(cmd not in f for f in s.active),
                      "fallback", witness)
            if action.startswith("perform"):
                k = n.calls[-1]
                hits = [(i, j) for i, f in enumerate(s.active)
                        for j, c in enumerate(f) if c == action[-1]]
                check((k.owner, k.slot) == max(hits), "nearest", witness)
            if action.startswith(("now ", "later ")):
                k = s.calls[-1]
                check(k.deferred == action.startswith("later ")
                      and n.history[k.token] == (action.split()[1],)
                      and n.calls == s.calls[:-1], "delivery", witness)
            if action == "defer":
                check(n.history == s.history and n.calls[-1].deferred,
                      "park", witness)
            if action in ("double", "not-top"):
                check(n == s, "reject-resume", witness)
            depth = len(n.stack) - int(n.finalizing)
            for index, k in enumerate(n.calls):
                check(k.saved == depth and k.owner < depth and
                      (not k.deferred or index == len(n.calls)-1), "nesting", witness)
                depth = k.owner
            check(n.active == n.stack[:depth], "visible-scope", witness)
            live = {k.token for k in n.calls}
            check(len(live) == len(n.calls) and
                  live == {i for i, h in enumerate(n.history) if not h} and
                  all(len(h) <= 1 for h in n.history) and
                  all(not old or old == new for old, new in zip(s.history, n.history)),
                  "one-shot", witness)
            if n not in seen:
                todo.append(n)
                seen.add(n)
    required = {"now " + x for x in OUTCOMES} | {"later " + x for x in OUTCOMES}
    required.update(("defer", "double", "not-top", "unhandled", "default", "finalize"))
    check(required <= covered and any(len(s.calls) == 3 for s in seen),
          "effect-coverage", required - covered)
    return f"{len(seen)} states, {edges} transitions"


# --- serialization/serialization: model tags are distinct from target types ---

INTS = {prefix + str(bits): (-(1 << (bits-1)), (1 << (bits-1))-1)
        if prefix == "Int" else (0, (1 << bits)-1)
        for prefix in ("Int", "UInt") for bits in (8, 16, 32, 64)}
FLOATS = {"Float16": ("e", 2047), "Float32": ("f", 16777215),
          "Float64": ("d", 9007199254740991)}
NULL = ("Null", None)
# None is absent, (value,) represents Some(value). A type like
# ("Array", ("Option", "Bool")) supplies the external decoding schema.


class BadModel(ValueError):
    pass


def narrow(t, x):
    lo, hi = INTS[t]
    if not lo <= x <= hi:
        raise OverflowError
    return x


def rounded(t, x):
    fmt = ">" + FLOATS[t][0]
    return struct.unpack(fmt, struct.pack(fmt, x))[0]


def encode(t, x, fault=None):
    if t in INTS:
        return "Int", narrow("Int64", x)
    if t in FLOATS:
        return "Float", float(x)
    if t == "Bool":
        return ("Int", int(x)) if fault == "bool-as-int" else ("Bool", x)
    if t in ("String", "Rune"):
        return "String", x
    kind, child = t
    if kind == "Option":
        return NULL if x is None else encode(child, x[0], fault)
    if kind == "Map":
        fields = {}
        for key, value in x:
            if type(key) is not str:
                raise BadModel
            fields[key] = encode(child, value, fault)
        return "Struct", tuple(fields.items())
    return "Seq", tuple(encode(child, v, fault) for v in x)


def decode(t, dm, fault=None):
    tag, v = dm
    if t in INTS and tag == "Int":
        return narrow(t, v)
    if t in FLOATS:
        if tag == "Float":
            return rounded(t, v)
        if tag == "Int" and (fault == "no-safe-limit" or abs(v) <= FLOATS[t][1]):
            return rounded(t, v)
    if (t, tag) in (("String", "String"), ("Bool", "Bool")):
        return v
    if t == "Rune" and tag == "String":
        if len(v) != 1:
            raise ValueError("Expected Rune")
        return v
    if isinstance(t, tuple):
        kind, child = t
        if kind == "Option":
            return None if tag == "Null" else (decode(child, dm, fault),)
        if kind in ("Array", "ArrayList", "Set") and tag == "Seq":
            items = tuple(decode(child, item, fault) for item in v)
            if kind == "Set":
                return frozenset(items)
            return items[::-1] if fault == "reverse-seq" else items
        if kind == "Map" and tag == "Struct":
            return tuple((key, decode(child, item, fault)) for key, item in v)
    raise BadModel


def rejects(exc, f, *args):
    try:
        f(*args)
    except exc:
        return True
    return False


def domains():
    for t, (lo, hi) in INTS.items():
        yield t, sorted({lo, min(hi, 2**63-1), 0, 1, max(lo, -1)})
    for t in FLOATS:
        yield t, [-1.5, -0.0, 0.0, 0.5, 1.0, rounded(t, 0.1)]
    yield "Bool", (False, True)
    yield "String", ("", "a", "界", 'x\n"')
    yield "Rune", ("a", "界", "😀")
    for t, xs in [("Int8", (-1, 0, 1)), ("String", ("", "界")),
                  ("Bool", (False, True))]:
        opts = (None,) + tuple((x,) for x in xs)
        yield ("Option", t), opts
        yield ("Set", t), [frozenset(s) for s in product(xs, repeat=2)] + [frozenset()]
        for child, values in [(t, xs), (("Option", t), opts)]:
            rows = [s for n in range(4) for s in product(values, repeat=n)]
            for kind in ("Array", "ArrayList"):
                yield (kind, child), rows
            yield ("Map", child), [tuple(zip(("b", "a", ""), row)) for row in rows]
        yield ("Option", ("Array", t)), [None, ((),), (xs,)]


def serialization(fault=None):
    cases = 0
    for t, xs in domains():
        for x in xs:
            dm = encode(t, x, fault)
            # Require an exact carrier even where Python equates True, 1 and 1.0.
            if t in INTS or t in FLOATS or isinstance(t, str):
                tag, typ = (("Int", int) if t in INTS else
                            ("Float", float) if t in FLOATS else
                            ("Bool", bool) if t == "Bool" else ("String", str))
                check(dm[0] == tag and type(dm[1]) is typ, "carrier", (t, x, dm))
            y = decode(t, dm, fault)
            check(type(y) is type(x) and y == x and
                  (t not in FLOATS or x.hex() == y.hex()), "round-trip", (t, x, y))
            # Set iteration order is unspecified. Test extensional equality above.
            if not isinstance(t, tuple) or t[0] != "Set":
                check(encode(t, y, fault) == dm, "canonical", (t, dm))
            cases += 1

    probes = [NULL, ("Int", 1), ("Float", 1.0), ("String", "x"),
              ("Bool", True), ("Seq", ()), ("Struct", ())]
    for t, _ in domains():
        if isinstance(t, tuple):
            if t[0] == "Option":
                continue
            allowed = {"Struct"} if t[0] == "Map" else {"Seq"}
        else:
            allowed = ({"Int"} if t in INTS else {"Int", "Float"} if t in FLOATS
                       else {"Bool"} if t == "Bool" else {"String"})
        for dm in probes:
            if dm[0] not in allowed:
                check(rejects(BadModel, decode, t, dm, fault), "wrong-tag", (t, dm))
                cases += 1
    for t, bits in zip(FLOATS, (11, 24, 53)):
        for sign, delta in product((-1, 1), (-1, 0, 1)):
            x = sign * (2**bits + delta)
            if delta < 0:
                check(decode(t, ("Int", x), fault) == x, "safe-int", (t, x))
            else:
                check(rejects(BadModel, decode, t, ("Int", x), fault),
                      "safe-int", (t, x))
            cases += 1
    for t, (lo, hi) in INTS.items():
        for x in (lo-1, hi+1):
            if -(2**63) <= x < 2**63:
                check(rejects(OverflowError, decode, t, ("Int", x)), "width", (t, x))
                cases += 1
    check(rejects(OverflowError, encode, "UInt64", 2**63), "carrier-width", "UInt64")
    for x in ("", "ab", "e\u0301"):
        check(rejects(ValueError, decode, "Rune", ("String", x)), "rune", x)
    check(rejects(BadModel, encode, ("Map", "Bool"), ((1, True),)), "key", 1)
    check(decode(("Set", "Int8"), ("Seq", (("Int", 1), ("Int", 1))))
          == frozenset({1}), "deduplicate", "HashSet<Int8>")
    check(rejects(BadModel, decode, ("Array", "Bool"), ("Seq", (("Int", 1),))),
          "element-tag", "Array<Bool>")
    nested = ("Option", ("Option", "Int8"))
    check(encode(nested, (None,)) == NULL == encode(nested, None)
          and decode(nested, NULL) is None, "nested-option-witness", nested)
    return f"{cases} typed and boundary cases plus rejection and collision witnesses"


def fields(fault=None):
    """Linear first-match oracle vs lazy index, including list aliasing."""
    # Seed a unique prefix and explore all suffixes across size > 8.
    ops = ("k0", "k8", "k9", "expose", "rename")
    cases = 0
    for size, suffix in product(range(7, 11), product(ops, repeat=4)):
        reference = [(f"k{i}", ("Int", i)) for i in range(size)]
        actual = reference.copy()
        index = None
        exposed = False

        def locate(name):
            nonlocal index
            if len(actual) > 8 and not exposed:
                if index is None:
                    index = {}
                    for i, (key, _) in enumerate(actual):
                        index.setdefault(key, i)
                return index.get(name)
            return next((i for i, (k, _) in enumerate(actual) if k == name), None)

        for step_no, op in enumerate(suffix):
            if op == "expose":
                if fault != "keep-index":
                    exposed = True
                    index = None
            elif op == "rename":
                if "expose" not in suffix[:step_no]:
                    break
                # A same-size mutation through the exposed list.
                actual[0] = reference[0] = ("alias", ("Bool", True))
            else:
                field = (op, ("Int", -step_no-1))
                pos = locate(op)
                if pos is None:
                    if index is not None:
                        index[op] = len(actual)
                    actual.append(field)
                else:
                    actual[pos] = field
                names = [k for k, _ in reference]
                if op in names:
                    reference[names.index(op)] = field
                else:
                    reference.append(field)
            witness = (size, suffix[:step_no+1])
            check(actual == reference, "field-order", witness)
            for name in ("alias", "k0", "k8", "k9", "absent"):
                pos = locate(name)
                got = NULL if pos is None else actual[pos][1]
                want = next((v for k, v in reference if k == name), NULL)
                check(got == want, "field-lookup", (witness, name))
                cases += 1
    return f"{cases} field lookups"


# --- log/logger.cj, logger/common_logger.cj and the two structured writers ---

LEVELS = {"ALL": -(2**31), "TRACE": 1000, "DEBUG": 2000, "INFO": 3000,
          "WARN": 4000, "ERROR": 5000, "FATAL": 6000, "OFF": 2**31-1,
          "ALIAS": 3000}
ORDER = ("ALL", "TRACE", "DEBUG", "INFO", "WARN", "ERROR", "FATAL", "OFF")
TIME = "2025-01-01T00:00:00Z"


def gate(limit, level, api, closed, fault):
    """Return lazy evaluations and emitted records. close can win at ioLock."""
    enabled = LEVELS[limit] <= LEVELS[level]
    if fault == "strict-level":
        enabled = LEVELS[limit] < LEVELS[level]
    if api != "record" and not enabled:
        return int(fault == "eager" and api == "lazy"), 0
    evaluations = int(api == "lazy")
    if closed == "before" or (closed == "at-lock" and fault != "skip-recheck"):
        return evaluations, 0
    return evaluations, 1


def levels(fault=None):
    count = 0

    def rank(name):
        return ORDER.index("INFO" if name == "ALIAS" else name)

    for args in product(LEVELS, LEVELS, ("string", "lazy", "record"),
                        ("open", "before", "at-lock")):
        limit, level, api, closed = args
        evaluated, emitted = gate(*args, fault)
        accepted = api == "record" or rank(level) >= rank(limit)
        check(emitted == int(accepted and closed == "open"), "threshold-close", args)
        check(evaluated == int(api == "lazy" and accepted), "lazy", args)
        count += 1
    return f"{count} level, overload and close combinations"


class Object(NamedTuple):
    pairs: tuple


# None denotes Option<Int64>.None (JsonSerializable). This sentinel denotes
# the separate writeNone path through LogValue.writeTo.
WRITE_NONE = object()
SHORT = dict(zip('\b\t\n\f\r"\\', 'btnfr"\\'))


def escape(s, text):
    parts = []
    for c in s:
        if c in SHORT:
            parts.append("\\" + SHORT[c])
        elif ord(c) < 32 or ord(c) == 127:
            parts.append("\\u" + format(ord(c), "04X" if text else "04x"))
        else:
            parts.append(c)
    return "".join(parts)


def render(fields, text, fault=None, root=True):
    def value(v):
        if isinstance(v, Object):
            return render(v.pairs, text, fault, False)
        if isinstance(v, tuple):
            return "[" + ",".join(value(x) for x in v) + "]"
        if v is WRITE_NONE:
            return "None" if text else '"None"'
        if v is None:
            if fault == "string-null" and not text:
                return '"None"'
            return "None" if text else "null"
        if isinstance(v, str):
            return '"' + escape(v, text) + '"'
        return str(v).lower()

    top = text and root
    parts = []
    for i, (key, v) in enumerate(fields):
        quote = not text or not key or any(
            c in ' ="' or ord(c) < 32 or ord(c) == 127 for c in key)
        label = escape(key, text)
        if quote and not (text and fault == "bare-key"):
            label = '"' + label + '"'
        data = TIME if top and i == 0 else value(v)
        parts.append(label + ("=" if top else ":") + data)
    if top:
        line = " ".join(parts)
    else:
        line = "{" + ",".join(parts) + "}"
    if root:
        return line + ("" if fault == "no-json-lf" and not text else "\n")
    return line


def quoted(s):
    """Independent string oracle using the standard JSON encoder."""
    raw = json.dumps(s, ensure_ascii=False).replace("\x7f", r"\u007F")
    # Uppercase control digits but leave literal backslash-u sequences alone.
    return re.sub(r'\\\\|\\u00[0-9a-f]{2}', lambda m: m[0][:2] + m[0][2:].upper(), raw)


def text_key(k):
    if not k or re.search(r'[\x00-\x20"=\x7f]', k):
        return quoted(k)
    return quoted(k)[1:-1]


def text_value(x):
    if isinstance(x, Object):
        return "{" + ",".join(text_key(k) + ":" + text_value(v) for k, v in x.pairs) + "}"
    if isinstance(x, tuple):
        return "[" + ",".join(text_value(v) for v in x) + "]"
    if x is None or x is WRITE_NONE:
        return "None"
    if isinstance(x, str):
        return quoted(x)
    return json.dumps(x)


def json_value(v):
    if isinstance(v, Object):
        return tuple((k, json_value(item)) for k, item in v.pairs)
    if isinstance(v, tuple):
        return [json_value(x) for x in v]
    return "None" if v is WRITE_NONE else v


def log_fields(level, msg, groups, attrs, fault):
    inherited = ()
    for batch in groups:
        inherited += batch
    merged = attrs + inherited if fault == "record-first" else inherited + attrs
    return (("time", TIME), ("level", level), ("msg", msg)) + merged


def formatting(fault=None):
    controls = "".join(map(chr, range(32))) + "\x7f"
    messages = ("", 'a"b\\c', controls, "你好", "a\nb")
    keys = ("", "plain", "a b", "a=b", "\\", '"', controls, "界", "msg", "time")
    values = (False, True, -2, 1.5, None, WRITE_NONE, "", "A" + controls, r"\u001a",
              (), (1, 2), Object(()), Object((("b", 2), ("a", 1))),
              Object((("a b", ('"', "\n")), ("界", ()))))
    groups = ((), ((("x", 1),),), ((("x", 1), ("x", 2)), (("msg", "prior"),)))
    records = [()] + [((key, v), ("x", 3)) for key, v in product(keys, values)]
    cases = 0
    for msg, attrs, batches in product(messages, records, groups):
        fields_out = log_fields("WARN", msg, batches, attrs, fault)
        expected = [("time", TIME), ("level", "WARN"), ("msg", msg)]
        for batch in batches:
            expected.extend(batch)
        expected.extend(attrs)
        witness = (msg, attrs, len(batches))
        check(list(fields_out) == expected, "attr-order", witness)
        text = render(fields_out, True, fault)
        want = "time=" + TIME
        for k, x in expected[1:]:
            want += " " + text_key(k) + "=" + text_value(x)
        check(text == want + "\n" and text.count("\n") == 1, "text", witness)
        line = render(fields_out, False, fault)
        check(line.endswith("}\n") and line.count("\n") == 1, "json-line", witness)
        decoded = json.loads(line, object_pairs_hook=tuple)
        check(repr(decoded) == repr(tuple((k, json_value(x)) for k, x in expected)),
              "json-pairs", witness)
        cases += 1
    # Two distinct maps collide in nested text syntax. JSON separates them.
    one = (("a:1,b", 2),)
    two = (("a", 1), ("b", 2))
    check(render(one, True, root=False) == render(two, True, root=False)
          and render(one, False) != render(two, False), "nested-key-witness", one)
    return f"{cases} paired text and JSON records"


def main():
    for model in (effects, serialization, fields, levels, formatting):
        print(f"[PASS] {model.__name__}: {model()}")
    mutations = (
        (effects, "outer-first", "nearest"),
        (effects, "forward-extra", "nearest"),
        (effects, "self-visible", "visible-scope"),
        (effects, "run-parked", "suspended"),
        (effects, "leak-on-error", "visible-scope"),
        (effects, "reuse-token", "reject-resume"),
        (serialization, "bool-as-int", "carrier"),
        (serialization, "reverse-seq", "round-trip"),
        (serialization, "no-safe-limit", "safe-int"),
        (fields, "keep-index", "field-lookup"),
        (levels, "strict-level", "threshold-close"),
        (levels, "eager", "lazy"),
        (levels, "skip-recheck", "threshold-close"),
        (formatting, "record-first", "attr-order"),
        (formatting, "bare-key", "text"),
        (formatting, "string-null", "json-pairs"),
        (formatting, "no-json-lf", "json-line"),
    )
    for model, mutation, rule in mutations:
        control(model, mutation, rule)
    print(f"[PASS] {len(mutations)} negative controls detected")


if __name__ == "__main__":
    main()
