#!/usr/bin/env python3
"""Relational verification. Free variables are existential counterexample inputs.
Run standalone, or via the runner. No SMT tactic parameters beyond timeout.
"""

import argparse
import sys

sys.dont_write_bytecode = True
import z3 as z
from z3 import And, Bool, Bools, Concat, Extract, If, Int, Ints, LShR, Not, Or

from stdx_source import capture, escape_map, options, read_sources


def query(tag, formula, expected):
    s = z.Solver()
    s.set(timeout=15000)
    s.add(formula)
    result = s.check()
    if result != expected:
        detail = s.model() if result == z.sat else s.reason_unknown() if result == z.unknown else ""
        raise RuntimeError(f"{tag} expected {expected}, got {result} {detail}")


def prove(name, domain, impl, spec, extra, missing):
    # Both inclusions are checked separately. Mutants must have real witnesses.
    query(name + " soundness", And(domain, impl, Not(spec)), z.unsat)
    query(name + " completeness", And(domain, spec, Not(impl)), z.unsat)
    query(name + " overaccept", And(domain, extra, Not(spec)), z.sat)
    query(name + " underaccept", And(domain, spec, Not(missing)), z.sat)
    print(f"[SMT] {name}  Soundness UNSAT  Completeness UNSAT  controls SAT/SAT")


def value(name, domain, actual, expected, faulty):
    out = z.FreshConst(actual.sort())
    prove(name, domain, out == actual, out == expected, out == faulty, out == faulty)


def actors(src):
    cap = int(capture(r"DEFAULT_MAILBOX_CAPACITY = (\d+)", src["actors/mailbox"]))
    n, done, q, busy, phase, op, ticket = Ints("posts completed queue executing phase action id")
    dom = And(
        done >= 0,
        q >= 0,
        q <= cap,
        busy >= 0,
        busy <= 1,
        n == done + busy + q,
        phase >= 0,
        phase <= 2,
        Or(phase < 2, n == done),
    )
    # Labeled transition interface, including the exact ticket consumed.
    post = And(op == 1, phase == 0, ticket == n + 1, q < cap)
    start = And(op == 2, busy == 0, q > 0, ticket == n - q + 1)
    finish = And(op >= 3, op <= 5, busy == 1, ticket == n - q)
    cancel = And(op == 6, phase == 0, ticket == 0)
    stop = And(op == 7, phase == 1, busy == 0, q == 0, ticket == 0)
    impl = Or(post, start, finish, cancel, stop)
    spec = Or(
        And(op == 1, phase == 0, n < done + busy + 1000, ticket == n + 1),
        And(op == 2, done < n, done == n - q, ticket == done + 1),
        And(Or(op == 3, op == 4, op == 5), done < n - q, ticket == done + 1),
        And(ticket == 0, Or(And(phase == 0, op == 6), And(phase == 1, n == done, op == 7))),
    )
    prove(
        "actor FIFO, exclusion, cancel and drain",
        dom,
        impl,
        spec,
        Or(impl, And(op == 2, q > 0, ticket == n)),
        Or(post, start, finish, stop),
    )
    # On drain each worker action strictly decreases 2*queued + executing + 1.
    rank = 2 * q + busy + 1
    after = If(start, 2 * (q - 1) + 2, If(finish, 2 * q + 1, 0))
    value("drain progress", And(dom, phase == 1, impl), after, rank - 1, rank)
    ready, expired, poll = Bools("ready expired poll")
    outcome = Int("outcome")
    # -1 wait, 0 None, 1 value, 2 exception, 3 error. Timeout cannot publish.
    value(
        "future observation",
        And(outcome >= 1, outcome <= 3),
        If(ready, outcome, If(Or(poll, expired), 0, -1)),
        If(And(Not(ready), Not(poll), Not(expired)), -1, If(ready, outcome, 0)),
        If(expired, 0, outcome),
    )
    slots = [Bool(f"nonempty{i}") for i in range(1, 11)]
    idx = Int("priority")
    found = z.IntVal(0)
    for i, flag in enumerate(slots, 1):
        found = If(flag, i, found)
    highest = Or(*[And(idx == i + 1, flag, Not(Or(*slots[i + 1 :]))) for i, flag in enumerate(slots)])
    prove(
        "priority scan",
        Or(*slots),
        idx == found,
        highest,
        Or(*[And(idx == i + 1, f) for i, f in enumerate(slots)]),
        And(idx == found, idx < 10),
    )


def syntax(src):
    l, c, dl, dc, el, ec = Ints("line col dl dc el ec")
    dom = And(
        l >= 1, c >= 1, dl >= 0, dc >= 0, el >= 0, ec >= 0, Or(dl == 0, dc > 0), Or(el == 0, ec > 0)
    )
    # CodePosition + composed Offset vs sequential advancement, after CRLF normalization.
    combined = If(el > 0, ec, dc + ec)
    value(
        "syntax column composition",
        dom,
        If(dl + el > 0, combined, c + combined),
        If(el == 0, If(dl == 0, c + dc, dc) + ec, ec),
        c + dc + ec,
    )
    seen, same = Bools("fileSeen sameFile")
    guard = And(Or(same, Not(seen)), Or(Not(same), Not(Or(l > el, And(l == el, c > ec)))))
    ref = Or(And(Not(same), Not(seen)), And(same, Or(el > l, And(el == l, ec >= c))))
    prove(
        "token file runs and half-open spans",
        dom,
        guard,
        ref,
        Or(Not(same), guard),
        And(guard, Or(el != l, ec != c)),
    )
    parent, child = Ints("parent child")
    rhs = Bool("rhs")
    impl = And(child <= parent, Or(child < parent, If(parent == 3, Not(rhs), rhs)))
    # Pratt binding powers. A stronger child remains intact without parentheses.
    need = child < parent + If(If(parent == 3, Not(rhs), rhs), 1, 0)
    prove(
        "binary AST grouping",
        And(child >= 1, child <= 3, parent >= 1, parent <= 3),
        impl,
        need,
        child <= parent,
        child < parent,
    )


def logs(src):
    threshold, level = Ints("threshold level")
    closed = Bool("closed")
    dom = And(threshold >= -(2**31), threshold < 2**31, level >= -(2**31), level < 2**31)
    prove(
        "level overload and open sink",
        dom,
        And(threshold <= level, Not(closed)),
        Not(Or(closed, level - threshold < 0)),
        Not(closed),
        And(level > threshold, Not(closed)),
    )
    # withAttrs clones the inherited list then appends caller attrs.
    left, right, i, j = Ints("inherited local slot sourceIndex")
    local = Bool("fromLocal")
    valid = And(i >= 0, i < left + right)
    impl = And(valid, local == (i >= left), j == If(i < left, i, i - left))
    spec = And(j >= 0, If(local, And(j < right, i == left + j), And(j < left, i == j)))
    bad = And(valid, local == (i >= right), j == If(i < right, i, i - right))
    prove("attribute snapshot order", And(left >= 0, right >= 0), impl, spec, bad, bad)
    b = Int("byte")
    for mode, f in [("text", "logger/str_ext"), ("json", "encoding/json/stream/string_serialize")]:
        code = src[f]
        # Distinct tags encode raw, short escape, and unicode escape payloads.
        table = escape_map(code)
        tag = If(Or(b < 32, b == 127, b == 34, b == 92), 512 + b, b)
        for raw, escaped in table.items():
            tag = If(b == raw, 256 + escaped, tag)
        short = {8: 98, 9: 116, 10: 110, 12: 102, 13: 114, 34: 34, 92: 92}
        ref = If(Or(And(b >= 32, b <= 126), b > 127), b, 512 + 16 * (b / 16) + b % 16)
        for raw, escaped in short.items():
            ref = If(b == raw, 256 + escaped, ref)
        value(mode + " escape tokens", And(b >= 0, b < 256), tag, ref, If(b == 10, b, tag))
    conf = src["encoding/json/stream/json_writer"]
    capacity = int(capture(r"DEFAULT_CAPACITY: Int64 = (\d+)", conf))
    threshold = int(capture(r"FLUSH_THRESHOLD: Int64 = (\d+)", conf))
    p, w = Ints("bufferPosition escapeWidth")
    value(
        "JSON escape flush",
        And(p >= 0, p <= capacity, Or(w == 2, w == 6)),
        If(p + w > capacity, w, p + w),
        If(capacity - p >= w, p + w, w),
        If(p + w >= capacity, w, p + w),
    )
    query("closing quote fits", And(p >= 0, p <= capacity, If(p >= threshold, 0, p) >= capacity), z.unsat)


def effects_and_cache():
    # Two frames, three cases each. 0 is Command.defaultImpl.
    matches = [Bool(f"match{i}") for i in range(6)]
    k = Int("handler")
    choice = z.IntVal(0)
    for i, cond in enumerate(matches, 1):
        choice = If(cond, i, choice)
    ref = And(k >= 0, k <= 6, *[And(Or(k != i, f), Or(Not(f), k >= i)) for i, f in enumerate(matches, 1)])
    prove(
        "effect innermost, last case first",
        True,
        choice == k,
        ref,
        Or(k == 0, choice == k),
        And(choice == k, k != 0),
    )
    frame, outer, kind, during, after, result = Ints("active parent kind during after result")
    # start() installs frame; tryHandle temporarily pops to parent, restores in finally.
    # The frame finalizer sees the previous box even for Exc and Err.
    actual = And(during == outer, after == frame, result == If(kind == 0, 0, -kind))
    contract = And(
        after == frame,
        during == outer,
        Or(And(kind == 0, result == 0), And(kind == 1, result == -1), And(kind == 2, result == -2)),
    )
    bad = And(during == outer, after == If(kind == 0, frame, outer), result == -kind)
    prove(
        "immediate handler unwind", And(frame != outer, kind >= 0, kind <= 2), actual, contract, bad, bad
    )
    size, limit, cap, n = Ints("bytes maxLength capacity residents")
    hit, configured = Bools("hit configured")
    allowed = And(configured, size <= limit, size != 0)
    prove(
        "intern admission",
        And(size >= 0, limit > 0),
        allowed,
        And(configured, size >= 1, limit - size >= 0),
        configured,
        And(allowed, size < limit),
    )
    # spoolChunkSize=1 for InternStringPool; LRU promotion rank 0 is MRU.
    count = If(hit, n, n + 1)
    value(
        "bounded intern eviction",
        And(n >= 0, n <= cap, cap > 0, Or(Not(hit), n > 0)),
        If(count > cap, count - 1, count),
        If(Or(hit, n == cap), n, n + 1),
        If(count >= cap, count - 1, count),
    )
    rank, target = Ints("rank oldRank")
    value(
        "LRU promotion",
        And(rank >= 0, rank < n, target >= 0, target < n),
        If(rank == target, 0, If(rank < target, rank + 1, rank)),
        If(rank > target, rank, If(target > rank, rank + 1, 0)),
        rank,
    )
    winner, a, b = Ints("winner callerA callerB")
    first = Bool("aFirst")
    # Both callers missed; putIfAbsent rechecks under the lock, no eviction between them.
    a_ret = If(first, a, b)
    b_ret = If(Not(first), b, a)
    prove(
        "intern competing misses",
        a != b,
        And(winner == a_ret, winner == b_ret),
        And(Or(winner == a, winner == b), first == (winner == a)),
        Or(winner == a, winner == b),
        And(winner == a, winner == b_ret),
    )


def codecs(src):
    code = src["encoding/base64/base64_string"]
    mask2 = int(capture(r"t1 & (0x\w+?)u8", code), 16)
    mask1 = int(capture(r"t2 & (0x\w+?)u8", code), 16)
    a, b, c, d = z.BitVecs("a b c d", 8)
    pad = Int("padding")
    # Table values are sextets or 255. Distinguish '=' via the padding count.
    dom = And(pad >= 0, pad <= 2, Or(pad == 0, d == 0), Or(pad < 2, c == 0))
    valid = lambda x: z.ULT(x, 64)
    base = ((a | b) & 192) == 0
    impl = And(base, If(pad == 2, b & mask2 == 0, If(pad == 1, c & mask1 == 0, (c | d) & 192 == 0)))
    spec = And(
        *(valid(x) for x in (a, b, c, d)),
        Or(pad != 2, z.URem(b, 16) == 0),
        Or(pad != 1, z.URem(c, 4) == 0),
    )
    prove("Base64 canonical tail", dom, impl, spec, And(base, valid(c), valid(d)), And(impl, pad != 2))
    sextet = lambda x: Extract(5, 0, x)
    packed = Concat(sextet(a), sextet(b), sextet(c), sextet(d))
    decoded = Concat((a << 2) | LShR(b, 4), (b << 4) | LShR(c, 2), (c << 6) | d)
    value(
        "Base64 decode including zero-filled tails",
        And(dom, spec),
        decoded,
        packed,
        Concat((a << 2) | LShR(b, 3), (b << 4) | LShR(c, 2), (c << 6) | d),
    )
    encoded = Concat(
        sextet(LShR(a, 2)),
        sextet(((a & 3) << 4) | LShR(b, 4)),
        sextet(((b & 15) << 2) | LShR(c, 6)),
        sextet(c & 63),
    )
    value("Base64 encode triplet", True, encoded, Concat(a, b, c), encoded & 0xFFFFFE)
    n = Int("inputLength")
    value(
        "Base64 output length", n >= 0, 4 * (n / 3 + If(n % 3 == 0, 0, 1)), 4 * ((n + 2) / 3), 4 * (n / 3)
    )
    prove(
        "hex pair guard",
        True,
        (a | b) & 240 == 0,
        And(z.ULT(a, 16), z.ULT(b, 16)),
        (a | b) & 224 == 0,
        (a | b) & 248 == 0,
    )
    value(
        "hex pair packing",
        And(z.ULT(a, 16), z.ULT(b, 16)),
        (a << 4) | b,
        Concat(Extract(3, 0, a), Extract(3, 0, b)),
        (a << 3) | b,
    )
    digits, spaces = Ints("digits spaces")
    ok = Or(n == 0, And(n >= 2, digits % 2 == 0, digits / 2 > 0))
    prove(
        "hex finish after whitespace",
        And(n == digits + spaces, digits >= 0, spaces >= 0),
        ok,
        Or(n == 0, And(digits > 0, digits % 2 == 0)),
        digits % 2 == 0,
        And(ok, spaces == 0),
    )


def more_contracts(src):
    # A raw byte class is a sextet, '=' (64), or another invalid byte (65).
    # For an interior block only a four-sextet representation is legal.
    a, b, c, d = z.BitVecs("qa qb qc qd", 8)
    last = Bool("lastBlock")
    code = src["encoding/base64/base64_string"]
    m2 = int(capture(r"t1 & (0x\w+?)u8", code), 16)
    m1 = int(capture(r"t2 & (0x\w+?)u8", code), 16)
    allcodes = (a, b, c, d)
    dom = And(*[z.ULE(x, 65) for x in allcodes])

    def lookup(x):
        return If(z.ULT(x, 64), x, z.BitVecVal(255, 8))

    v, w, x, y = map(lookup, allcodes)
    full = (v | w | x | y) & 192 == 0
    accepted = If(
        And(last, d == 64), And((v | w) & 192 == 0, If(c == 64, w & m2 == 0, x & m1 == 0)), full
    )
    # Image of encoder for all lengths, stated without using decode masks.
    image = And(
        z.ULT(a, 64),
        z.ULT(b, 64),
        Or(
            And(z.ULT(c, 64), z.ULT(d, 64)),
            And(last, d == 64, Or(*[c == i for i in range(0, 64, 4)])),
            And(last, c == 64, d == 64, Or(b == 0, b == 16, b == 32, b == 48)),
        ),
    )
    prove(
        "Base64 quartet language and padding placement",
        dom,
        accepted,
        image,
        Or(accepted, And(last, d == 64)),
        full,
    )
    length = z.BitVec("inputSize", 64)
    prove(
        "Base64 length gate",
        True,
        length & 3 == 0,
        z.URem(length, 4) == 0,
        length & 1 == 0,
        length & 7 == 0,
    )
    # The eight-byte fast path must fall back at the same pair on any non-digit.
    eight = [z.BitVec("hex" + str(i), 8) for i in range(8)]
    union = eight[0]
    for h in eight[1:]:
        union |= h
    prove(
        "hex unrolled guard",
        True,
        z.ULT(union, 16),
        And(*[z.ULE(h, 15) for h in eight]),
        z.ULT(union, 32),
        z.ULT(union, 15),
    )
    # Check each frame's unwind trace including normal and exceptional completion.
    old, installed, handlerParent, kind, fin = Ints("old installed handlerParent exitKind finalizerExit")
    trace = Ints("handlerBox restoredBox finallyBox finalBox returnKind")
    h, restored, at_final, after, result = trace
    dom = And(old != installed, kind >= 0, kind <= 2, fin >= 0, fin <= 2)
    # A matching handler runs under frame.parent. Its finally restores the old active
    # frame. ImmediateFrame.start then uninstalls itself before invoking finalizer.
    step = And(
        h == handlerParent,
        restored == installed,
        at_final == old,
        after == at_final,
        result == If(fin != 0, fin, kind),
    )
    ref = And(
        h == handlerParent,
        restored == installed,
        after == old,
        at_final == after,
        Or(And(fin == 0, result == kind), And(fin > 0, result == fin)),
    )
    faulty = And(
        h == handlerParent, restored == installed, at_final == installed, after == old, result == kind
    )
    prove("frame finalization on value, exception and error", dom, step, ref, faulty, faulty)
    capacity, bound, previous, chosen = Ints("poolCapacity maxLength previousPool chosenPool")
    # Pool id 0 represents None. The candidate is fresh and positive.
    candidate = Int("candidatePool")
    valid = And(capacity > 0, bound > 0)
    impl = And(valid, chosen == If(previous == 0, candidate, previous))
    ref = And(
        capacity >= 1,
        bound >= 1,
        Or(And(previous > 0, chosen == previous), And(previous == 0, chosen == candidate)),
    )
    prove(
        "positive config and first CAS wins",
        And(previous >= 0, candidate > 0),
        impl,
        ref,
        And(valid, chosen == candidate),
        And(impl, capacity > 1),
    )
    # Root/nested separators in text mode, including the no-leading-separator rule.
    depth, fields, prefix, sep = Ints("objectDepth fields prefix sep")
    dom = And(depth >= 1, fields >= 0)
    impl = And(prefix == If(fields == 0, 0, If(depth > 1, 44, 32)), sep == If(depth > 1, 58, 61))
    ref = Or(
        And(depth == 1, prefix == If(fields >= 1, 32, 0), sep == 61),
        And(depth >= 2, prefix == If(fields >= 1, 44, 0), sep == 58),
    )
    faulty = And(prefix == If(fields == 0, 0, 32), sep == 61)
    prove("text field delimiters", dom, impl, ref, faulty, faulty)


def run(src):
    print(f"[Z3 {z.get_version_string()}] timeout=15000 ms per query")
    actors(src)
    syntax(src)
    logs(src)
    effects_and_cache()
    codecs(src)
    more_contracts(src)


if __name__ == "__main__":
    run(read_sources(options(argparse.ArgumentParser(description=__doc__)).stdx))
