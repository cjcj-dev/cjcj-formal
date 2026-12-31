#!/usr/bin/env python3
"""SMT lemmas for the normalized CST and quiescent loader model.

Positions count runes after CRLF normalization. Offset arithmetic uses exact
integers and assumes representable Int32 results in stdx. The loader counts
open references, even if two successful opens return the same pointer.
"""
import sys
from typing import NamedTuple

sys.dont_write_bytecode = True

from z3 import And, Bool, Bools, If, Implies, Int, Ints, Not, Or, Solver, sat, unsat


class Proofs:
    def __init__(self):
        self.proved = self.controls = 0

    def check(self, label, assumptions, conclusion, *, mutant=False):
        solver = Solver()
        solver.set(timeout=15000)
        solver.add(*assumptions)
        if solver.check() != sat:
            raise RuntimeError(f"{label} has inconsistent or unknown premises")
        solver.add(Not(conclusion))
        status = solver.check()
        if status != (sat if mutant else unsat):
            detail = solver.model() if status == sat else solver.reason_unknown()
            raise RuntimeError(f"{label} returned {status} {detail}")
        if mutant:
            self.controls += 1
            print(f"[NEG] SAT {label}")
        else:
            self.proved += 1
            print(f"[SMT] UNSAT {label}")


def valid(d):
    return And(d[0] >= 0, d[1] >= If(d[0] > 0, 1, 0))


def move(p, d):
    # CodePosition.+ and Offset.move implement the same composition.
    return p[0] + d[0], If(d[0] > 0, d[1], p[1] + d[1])


def le(a, b):
    return Or(a[0] < b[0], And(a[0] == b[0], a[1] <= b[1]))


def equal(a, b):
    return And(a[0] == b[0], a[1] == b[1])


def syntax(proofs):
    p = Ints("line column")
    a, b, c, d = [Ints(f"{i}_lines {i}_col") for i in ("prefix", "left", "right", "tail")]
    domain = [p[0] >= 1, p[1] >= 1, *map(valid, (a, b, c, d))]
    proofs.check("offset closure and subtree flattening", domain,
                 And(valid(move(a, b)), equal(move(move(p, a), b), move(p, move(a, b)))))
    start = move(p, a)
    mid = move(start, b)
    end = move(mid, c)
    parent = move(p, move(move(a, b), move(c, d)))
    proofs.check("CST sibling monotonicity and parent containment", domain,
                 And(le(p, start), le(start, mid), le(mid, end), le(end, parent),
                     mid[1] >= 1, parent[1] >= 1))
    proofs.check("parent omits right subtree", domain, le(end, mid), mutant=True)

    # addWhitespaceWithoutComment, with needNewLine and a forward destination.
    dest = Ints("dest_line dest_column")
    gap = [*domain, dest[1] >= 1, le(p, dest)]
    nl = dest[0] - p[0]
    spaces = dest[1] - If(nl > 0, 1, p[1])
    at_line = move(p, (nl, If(nl > 0, 1, 0)))
    proofs.check("newline and space reconstruction reaches destination", gap,
                 And(spaces >= 0, le(p, at_line), equal(move(at_line, (0, spaces)), dest)))
    proofs.check("newline adds old column", [*gap, nl > 0],
                 p[1] + spaces == dest[1], mutant=True)

    # An arbitrary prefix already partitioned into leaves extends by one
    # leading gap, a nonempty terminal and trailing gap. A comment is a leaf.
    i, lead, width, trail, r = Ints("cursor leading width trailing rune")
    bounds = [i >= 0, lead >= 0, width > 0, trail >= 0]
    lo, hi = i + lead, i + lead + width
    after = hi + trail

    def coverage(token_start):
        hits = [And(i <= r, r < lo), And(token_start <= r, r < hi),
                And(hi <= r, r < after)]
        return sum(If(hit, 1, 0) for hit in hits) == If(And(i <= r, r < after), 1, 0)

    proofs.check("exactly one owner for every normalized rune", bounds, coverage(lo))
    proofs.check("trivia counted again by token", bounds, coverage(i), mutant=True)
    proofs.check("first token rune dropped", bounds, coverage(lo + 1), mutant=True)

    # isBetweenCursorAndDest assigns each comment start to one half-open
    # cursor interval. Include starts exactly at either boundary.
    comment = Ints("comment_line comment_column")
    before_mid = And(le(p, comment), Not(le(mid, comment)))
    after_mid = And(le(mid, comment), Not(le(end, comment)))
    inside = And(le(p, comment), Not(le(end, comment)))
    proofs.check("comment ownership across a cursor boundary", domain,
                 And(Or(before_mid, after_mid) == inside, Not(And(before_mid, after_mid))))
    proofs.check("inclusive comment endpoint", domain,
                 Not(And(le(p, comment), le(comment, mid), after_mid)), mutant=True)


COLD, PAIR, DL, MAIN, ABSENT, DEAD = range(6)


class State(NamedTuple):
    phase: object
    crypto: object
    ssl: object
    own_c: object
    own_s: object
    opened: object
    closed: object
    cached: object
    users: object


def count(c, s):
    return If(c, 1, 0) + If(s, 1, 0)


def live(x, ref):
    return Or(And(x.phase == MAIN, ref == 3),
              And(x.phase == DL, Or(And(ref == 1, x.own_c), And(ref == 2, x.own_s))))


def invariant(x):
    routed = And(Or(x.own_c, x.own_s),
                 x.crypto == If(x.own_c, 1, 2), x.ssl == If(x.own_s, 2, 1))
    empty = And(x.crypto == 0, x.ssl == 0, Not(x.own_c), Not(x.own_s))
    return And(x.phase >= COLD, x.phase <= DEAD, x.closed >= 0, x.users >= 0,
               x.opened == x.closed + count(x.own_c, x.own_s),
               If(x.phase == DL, routed, empty),
               x.cached >= 0, x.cached <= 3,
               Or(x.phase == DEAD, x.cached == 0, live(x, x.cached)),
               Implies(x.users > 0, live(x, x.cached)))


def loader(proofs):
    x = State(Int("phase"), Int("crypto"), Int("ssl"), Bool("own_c"), Bool("own_s"),
              Int("opened"), Int("closed"), Int("cache"), Int("users"))
    inv = invariant(x)
    proofs.check("loader initial state", [], invariant(State(COLD, 0, 0, False, False, 0, 0, 0, 0)))
    c, s, configured = Bools("crypto_open ssl_open configured")
    n = count(c, s)
    start = [inv, x.phase == COLD]
    proofs.check("main image selection borrows no handles", start, invariant(x._replace(phase=MAIN)))
    rollback = x._replace(phase=If(configured, ABSENT, PAIR),
                          opened=x.opened + n, closed=x.closed + n)
    proofs.check("failed pair releases partial references", [*start, n < 2], invariant(rollback))
    proofs.check("forgot partial close", [*start, n < 2],
                 invariant(rollback._replace(closed=x.closed)), mutant=True)
    install = x._replace(phase=DL, crypto=If(c, 1, 2), ssl=If(s, 2, 1),
                         own_c=c, own_s=s, opened=x.opened + n)
    proofs.check("pair or standalone fallback with alias", [inv, Or(And(x.phase == COLD, n == 2),
                 And(x.phase == PAIR, n > 0))], invariant(install))
    proofs.check("fallback failure", [inv, x.phase == PAIR], invariant(x._replace(phase=ABSENT)))

    ssl_first, export_c, export_s, export_main = Bools("ssl_first export_c export_s export_main")
    first = If(ssl_first, x.ssl, x.crypto)
    second = If(ssl_first, x.crypto, x.ssl)

    def hit(h):
        return Or(And(h == 1, export_c), And(h == 2, export_s))

    selected = If(hit(first), first, If(And(first != second, hit(second)), second, 0))
    resolved = If(x.phase == MAIN, If(export_main, 3, 0), If(x.phase == DL, selected, 0))
    ready = [inv, Or(x.phase == DL, x.phase == MAIN, x.phase == ABSENT)]
    proofs.check("preferred and distinct fallback lookup", ready,
                 And(Or(resolved == 0, live(x, resolved)),
                     Implies(x.phase == DL, (resolved != 0) ==
                             Or(And(x.own_c, export_c), And(x.own_s, export_s))),
                     Implies(And(x.phase == DL, hit(first)), resolved == first)))
    # CAS against zero, followed by an acquire reload. x.cached may already
    # contain a winner published by another caller.
    winner = If(And(x.cached == 0, resolved != 0), resolved, x.cached)
    call = x._replace(cached=winner, users=x.users + If(winner == 0, 0, 1))
    proofs.check("first publication wins and only live calls start", ready,
                 And(invariant(call), Implies(x.cached != 0, winner == x.cached),
                     Implies(call.users > x.users, live(x, winner))))
    proofs.check("return from live call", [inv, x.users > 0],
                 invariant(x._replace(users=x.users - 1)))
    # CloseSymbolTable leaves function-local caches intact. No call or
    # publication is allowed after teardown. Assume close operations succeed.
    shut = x._replace(phase=DEAD, crypto=0, ssl=0, own_c=False, own_s=False,
                      closed=x.closed + count(x.own_c, x.own_s))
    idle = [*ready, x.users == 0]
    proofs.check("quiescent destructor balances all opens", idle,
                 And(invariant(shut), shut.opened == shut.closed))
    proofs.check("close both aliased slots", [*idle, x.phase == DL],
                 invariant(shut._replace(closed=x.closed + 2)), mutant=True)
    proofs.check("unload during a call", [*ready, x.users > 0], invariant(shut), mutant=True)
    proofs.check("reuse cached function after shutdown", [*idle, x.phase == DL, x.cached != 0],
                 invariant(shut._replace(users=1)), mutant=True)


def main():
    proofs = Proofs()
    syntax(proofs)
    loader(proofs)
    print(f"[OK] Z3 proved {proofs.proved} obligations and detected {proofs.controls} negative controls")


if __name__ == "__main__":
    main()
