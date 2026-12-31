#!/usr/bin/env python3
"""Counterexample queries for the contracts in SpecToolsLspCjpm.tla.

Int-valued fingerprints are opaque equality tokens. No claim of injectivity
is made for a real hash function. Ideal keys retain task IDs and output roles.
"""
import sys
sys.dont_write_bytecode = True

import z3 as z


def query(name, formula, expected=z.unsat):
    solver = z.Solver()
    solver.set(timeout=15000)
    solver.add(formula)
    result = solver.check()
    if result != expected:
        detail = solver.model() if result == z.sat else solver.reason_unknown()
        raise AssertionError(f"{name}: expected {expected}, got {result} {detail}")
    print(f"[{'PROOF' if expected == z.unsat else 'WITNESS'}] {name} {result}")


def witness(name, *terms):
    query(name, z.And(*terms), z.sat)


def snapshot():
    # Change is partial within one open lifetime. A later Open may reset
    # the version, while the worker generation continues to advance.
    base, incoming = z.Ints("base incoming")
    reject = incoming <= base
    advanced = z.If(reject, base, incoming)
    query("document version monotonicity", advanced < base)
    query("all increasing versions accepted", z.And(incoming > base, advanced != incoming))
    query("duplicate and older edits rejected", z.And(incoming <= base, z.Not(reject)))
    # The ticket is taken before a macro. A later edit can race both the
    # commit and the notification loop. Counts represent arbitrary bursts.
    old, ticket, before, after, version, reopened = z.Ints(
        "completed ticket beforeCommit afterCommit version reopened")
    stopped, shutdown, opened, close, reopen = z.Bools(
        "stopped shutdown openAtTake closeAfterCommit reopen")
    gen = ticket + before
    latest = gen + after
    domain = z.And(old >= 0, ticket > old, before >= 0, after >= 0,
                   z.Implies(close, after >= 1),
                   z.Implies(reopen, z.And(close, after >= 2)))
    commit = z.And(z.Not(stopped), ticket == gen)
    completed = z.If(commit, ticket, old)
    query("snapshot monotonicity and upper bound",
          z.And(domain, z.Or(completed < old, completed > gen,
                             z.And(completed != old, completed != gen))))
    query("latest live analysis commits",
          z.And(domain, before == 0, z.Not(stopped), completed != ticket))
    live = z.If(close, reopen, opened)
    editor = z.If(reopen, reopened, version + after)
    # At send the worker rechecks the ticket under mutex. A clear on close
    # is a separate empty notification and is not an analysis publication.
    queued = z.And(commit, opened)
    send = z.And(queued, z.Not(shutdown), latest == ticket)
    stale = z.Or(completed != latest, z.Not(live), version != editor,
                 shutdown, stopped, close)
    query("no stale diagnostic publication", z.And(domain, send, stale))
    eligible = z.And(opened, before + after == 0, z.Not(stopped), z.Not(shutdown))
    query("no dropped current diagnostic", z.And(domain, eligible, z.Not(send)))
    witness("current diagnostic reachable", domain, send)
    witness("mutant without send recheck, same version after reopen",
            domain, queued, reopen, reopened == version, stale)
    cancelled = z.Or(stopped, ticket != gen)
    query("macro poll cancels superseded work", z.And(domain, before > 0, z.Not(cancelled)))
    query("macro poll keeps live work", z.And(domain, before == 0, z.Not(stopped), cancelled))
    witness("mutant checks only shutdown during macro", domain, before >= 2,
            z.Not(stopped), cancelled)
    # Retire one arbitrary AST identity. Successful units live in lastGood,
    # failed units in packages. Check the shared-reference case too.
    ok, pkg, good, keep_pkg, keep_good = z.Bools("ok pkg good keepPkg keepGood")
    ownership = z.And(z.Implies(good, ok), z.Implies(keep_good, ok),
                      z.Implies(z.And(ok, pkg), good),
                      z.Implies(z.And(ok, keep_pkg), keep_good))
    release = z.And(z.Or(z.And(pkg, z.Not(ok)), good),
                    z.Not(z.If(ok, keep_good, keep_pkg)))
    query("never retire a retained AST", z.And(ownership, release, z.Or(keep_pkg, keep_good)))
    query("retire every unshared AST", z.And(ownership, z.Or(pkg, good),
          z.Not(keep_pkg), z.Not(keep_good), z.Not(release)))


def cache():
    # Two dependency tasks may arrive in either order. Their names are
    # distinct, and their output fingerprints can coincide.
    fields = "source argv plugin depA depB primary cjo extra".split()
    key = z.Datatype("Key")
    key.declare("pack", *((f, z.IntSort()) for f in fields))
    key = key.create()
    old = z.Ints(" ".join("old_" + f for f in fields))
    now = z.Ints(" ".join("new_" + f for f in fields))
    a, b = z.Ints("taskA taskB")
    reverse = z.Bool("reverse")
    valid, schema, present, success, enabled = z.Bools("valid schema present success enabled")
    ready = z.And(valid, schema, present, success, enabled)

    def encode(values, first, second):
        va, vb = values[3:5]
        return key.pack(*values[:3], z.If(first < second, va, vb),
                        z.If(first < second, vb, va), *values[5:])

    previous = encode(old, a, b)
    shuffled = now[:3] + [now[4], now[3]] + now[5:]
    current = z.If(reverse, encode(shuffled, b, a), encode(now, a, b))
    hit = z.And(ready, previous == current)
    invalidate = z.Or(z.Not(valid), z.Not(schema), z.Not(present),
                      z.Not(success), z.Not(enabled),
                      *[x != y for x, y in zip(old, now)])
    query("cache soundness, role-preserving key", z.And(a != b, hit, invalidate))
    query("cache completeness including reordered dependencies",
          z.And(a != b, z.Not(invalidate), z.Not(hit)))
    witness("cache hit reachable", a != b, reverse, hit)
    witness("mutant omits plugin", a != b, ready, invalidate,
            old[2] != now[2], previous == encode(now[:2] + [old[2]] + now[3:], a, b))
    order_sensitive = z.And(ready, key.pack(*old) == key.pack(*shuffled))
    witness("mutant rejects valid reordered inputs", a != b, reverse, z.Not(invalidate),
            hit, z.Not(order_sensitive))

    # Source projection: sorting untagged hashes loses their positions even
    # when the two fingerprints differ. This needs no hash collision.
    def bag(x, y):
        return (z.If(x < y, x, y), z.If(x < y, y, x))

    # Two named dependencies, two output roles. Hold other fields fixed
    # or compare them by identity. Use the pre-hash sorted sequences so
    # the only ambiguity under study is role erasure.
    equal_bags, swaps = [], []
    for i, label in ((3, "dependency identities"), (5, "primary and cjo roles")):
        x, y = old[i:i+2]
        u, v = now[i:i+2]
        equal_bags.append(z.And([p == q for p, q in zip(bag(x, y), bag(u, v))]))
        swaps.append(z.And(x != y, x == v, y == u))
        witness("untagged aggregate loses " + label, a != b, ready, x == 1, y == 2,
                u == y, v == x, previous != current,
                *[old[j] == now[j] for j in range(len(old)) if j not in (i, i+1)],
                equal_bags[-1])
    untagged = z.And(ready, *equal_bags, *[old[j] == now[j] for j in (0, 1, 2, 7)])
    query("untagged cache completeness", z.And(z.Not(invalidate), z.Not(untagged)))
    query("untagged cache soundness excluding role permutations",
          z.And(untagged, invalidate, z.Not(z.Or(swaps))))
    query("every accepted nontrivial role swap is stale",
          z.And(untagged, z.Or(swaps), z.Not(invalidate)))

    side, actual, fallback, ident = z.Ints("side actual fallback ident")
    parsed, has_id = z.Bools("parsed hasId")
    chosen = z.If(parsed, z.If(side == actual, z.If(has_id, ident, fallback), fallback), fallback)
    trusted = z.And(parsed, has_id, side == actual)
    query("manifest fallback", z.And(z.Not(trusted), chosen != fallback))
    query("matching manifest id used", z.And(trusted, chosen != ident))


def queue():
    jobs, tasks, busy = z.Ints("jobs tasks busy")
    cap = z.If(jobs > 0, jobs, 8)
    workers = z.If(tasks <= 0, 1, z.If(tasks < cap, tasks, cap))
    available = z.And(tasks > 0, busy >= 0, busy < tasks)
    query("admission respects worker cap", z.And(available, busy < workers, busy + 1 > cap))
    query("free worker admits ready work", z.And(available, busy < cap, busy >= workers))


def cycles(n=4):
    # Compare indegree peeling with non-reflexive transitive closure.
    # A surviving vertex can be downstream of an SCC, so only assert
    # global cycle existence for peeling, never per-vertex membership.
    nodes = range(n)
    edges = [[z.Bool(f"e_{i}_{j}") for j in nodes] for i in nodes]
    reach = edges
    alive = [z.BoolVal(True)] * n
    for k in nodes:
        reach = [[z.Or(reach[i][j], z.And(reach[i][k], reach[k][j]))
                  for j in nodes] for i in nodes]
        alive = [z.And(alive[j], z.Or([z.And(alive[i], edges[i][j])
                                       for i in nodes])) for j in nodes]
    report = z.Or(alive)
    cycle = z.Or([reach[i][i] for i in nodes])
    query("cycle detection soundness", z.And(report, z.Not(cycle)))
    query("cycle detection completeness", z.And(cycle, z.Not(report)))
    witness("mutant ignores singleton loops", cycle, edges[0][0],
            *[z.Not(edges[i][j]) for i in nodes for j in nodes if i != j])
    witness("mutant treats downstream residual as SCC", alive[1], z.Not(reach[1][1]))


def main():
    print(f"[SMT] Z3 {z.get_version_string()} timeout=15000 ms per query")
    snapshot()
    cache()
    queue()
    cycles()


if __name__ == "__main__":
    main()
