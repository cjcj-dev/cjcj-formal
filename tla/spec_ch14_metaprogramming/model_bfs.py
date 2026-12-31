"""Executable finite-state semantics for SpecMetaprogramming.tla."""
from collections import Counter, deque
from itertools import product
import re

FAULTS = {1: "Soundness", 2: "Soundness", 3: "Completeness",
          4: "Soundness", 5: "Completeness", 6: "Messages"}
CALLS = frozenset("IJOGU")
CHILDREN = frozenset("IJ")
EDGES = (("I", "O"), ("J", "O"), ("O", "G"))
ALPHABET = ("comment nl end @ $ badHole eagerQuote x ( ) esc( esc) esc@ esc$ "
            "sep hole emptyHole @M").split()


class Violation(Exception):
    pass


def words(alphabet, limit):
    for n in range(limit + 1):
        yield from product(alphabet, repeat=n)


def initial():
    for w in list(words(ALPHABET, 2)) + [
        ("@M", "(", "hole", ")"), ("x", "sep", "x"), ("(", "esc)", ")"),
        ("x", "hole", "x"), ("(", "(", "x", ")", ")"), ("quote", "(", "x", ")")]:
        yield "quote", "quote", w, 0, 0, True, False, (), None
    for mode, left, right in [("attr", "[", "]"), ("arg", "(", ")")]:
        alphabet = ["x", "@", "esc@", "(", ")", "[", "]", "esc"+left, "esc"+right]
        for w in list(words(alphabet, 2)) + [(left, "esc"+right, right)]:
            yield "quote", mode, w, 0, 0, True, False, (), None
    for w in list(words("$()EX", 4)) + [("$id",), tuple("$((E))"), tuple("$(E))")]:
        yield "splice", w, 0, 0, "start", None
    bits = (False, True)
    for case in product(bits, bits, bits, bits, bits, range(4), bits, bits, bits):
        yield "package", case, None
    yield "order", "", frozenset(), frozenset(), frozenset(), ("", ""), ()


def relation(legal, accepted, state, output_ok=True):
    if accepted and (not legal or not output_ok):
        raise Violation("Soundness", state)
    if legal and (not accepted or not output_ok):
        raise Violation("Completeness", state)


def quote(state, fault):
    _, mode, w, p, depth, ok, seen, out, accepted = state
    left, right = "[]" if mode == "attr" else "()"
    if accepted is not None:
        # Independent oracle using all prefix counts and a flat concatenation.
        parts = [x for x in w if x not in ("nl", "comment", "end")]
        valid = (bool(parts) and not set(parts).intersection(("@", "$", "badHole", "eagerQuote"))
                 and w.count(left) == w.count(right)
                 and all(w[:i].count(left) >= w[:i].count(right) for i in range(len(w))))
        values = {"hole": ("u", "v"), "emptyHole": ()}
        expected = tuple(v for x in parts for v in values.get(x, (x.removeprefix("esc"),)))
        relation(valid, accepted, state, expected == out)
    elif p == len(w):
        yield (*state[:-1], ok and depth == 0 and (seen or fault == 1))
    else:
        t = w[p]
        if t not in {"comment", "nl", "end"}:
            seen = True
            if t == "hole":
                out += ("v", "u") if fault == 2 else ("u", "v")
            elif t != "emptyHole":
                out += (t[3:] if t.startswith("esc") else t,)
            depth += (t == left) - (t == right)
            ok &= depth >= 0 and t not in {"@", "$", "badHole", "eagerQuote"}
        yield "quote", mode, w, p+1, depth, ok, seen, out, None


def splice(state, fault):
    _, w, p, depth, phase, accepted = state
    if accepted is not None:
        legal = bool(re.fullmatch(r"\$(?:id|\(E\)|\(\(E\)\))", "".join(w)))
        relation(legal, accepted, state)
    elif p == len(w):
        yield (*state[:-1], phase == "end" and depth == 0)
    else:
        x = w[p]
        nxt = "invalid"
        if phase == "start":
            nxt = {"$": "open", "$id": "end"}.get(x, nxt)
        elif phase == "open" and x == "(":
            depth += 1
            nxt = "open"
        elif phase == "open" and x == "E" and depth:
            nxt = "close"
        elif phase == "close" and x == ")":
            depth -= 1
            nxt = "close" if depth else "end"
        yield "splice", w, p+1, depth, nxt, None


def package(state, fault):
    _, case, accepted = state
    mp, macro, public, top, attr, n, typed, export, target = case
    if accepted is None:
        decl = (mp and top and public and typed and n in (1, 2) and attr == (n == 2)
                if macro else not (mp and public))
        yield "package", case, decl and (mp == target if export else fault != 3)
    else:
        invalid = (macro and (not all((top, mp, public, typed)) or n != 1 + attr)
                   or (mp and public and not macro) or (export and target != mp))
        relation(not invalid, accepted, state)


def order(state, fault):
    _, h, mail, received, errors, results, arg = state
    pending = CALLS.difference(h)
    expected = {x for x in pending if all(a in h for a,b in EDGES if x == b)}
    ready = set(pending)
    if not CHILDREN.issubset(h) and fault != 4:
        ready.discard("O")
    if "O" not in h:
        ready.discard("G")
    if fault == 5 and "I" not in h:
        ready.discard("J")
    if ready - expected or any(b in h and a not in h[:h.index(b)] for a,b in EDGES):
        raise Violation("Soundness", state)
    if expected - ready:
        raise Violation("Completeness", state)
    if (errors != set(h) - CHILDREN
            or received != ({("I", 1), ("J", 2)} if "O" in h else set())
            or arg != (("I", "+", "J") if "O" in h else ())):
        raise Violation("Messages", state)
    for x in sorted(ready):
        sent, got, failed, values, tokens = mail, received, errors, list(results), arg
        if x in CHILDREN:
            slot = "IJ".index(x)
            values[slot] = x
            if fault != 6:
                sent = mail | {(x, slot+1)}
        else:
            failed = errors | {x}  # AssertParentContext("Outer") misses
        if x == "O":
            got = frozenset(m for m in mail if m[0] in CHILDREN)
            tokens = (values[0], "+", values[1])
        yield "order", h+x, sent, got, failed, tuple(values), tokens


def bfs(fault=0):
    step = {"quote": quote, "splice": splice, "package": package, "order": order}
    queue = deque(initial())
    visited = set(queue)
    counts = Counter()
    while queue:
        state = queue.popleft()
        counts[state[0]] += 1
        for successor in step[state[0]](state, fault):
            if successor not in visited:
                visited.add(successor)
                queue.append(successor)
    return counts


def verify():
    counts = bfs()
    print(f"[BFS] {counts.total()} distinct states {dict(counts)}")
    for fault, invariant in FAULTS.items():
        try:
            bfs(fault)
        except Violation as err:
            if err.args[0] != invariant:
                raise
        else:
            raise RuntimeError(f"BFS missed fault {fault}")
    print("[BFS] Soundness, Completeness, Messages passed. All six mutants detected.")
    return counts.total()


if __name__ == "__main__":
    verify()
