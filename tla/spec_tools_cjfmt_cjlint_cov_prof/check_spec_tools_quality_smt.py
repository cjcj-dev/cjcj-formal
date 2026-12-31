#!/usr/bin/env python3
"""SMT refinement checks. All symbols are universally tested by counterexample search."""
import z3 as z

TIMEOUT = 15000
I, A, O, Not = z.If, z.And, z.Or, z.Not
MAX = (1 << 63) - 1


def bit(p):
    return I(p, 1, 0)


def bounded(xs, lo, hi):
    return A(*[A(x >= lo, x <= hi) for x in xs])


def check(name, guard, bad, expected=z.unsat):
    solver = z.Solver()
    solver.set(timeout=TIMEOUT)
    solver.add(guard, bad)
    answer = solver.check()
    if answer != expected:
        reason = solver.model() if answer == z.sat else solver.reason_unknown()
        raise AssertionError(f'{name}: {answer}, expected {expected}, {reason}')


def prove(name, guard, pairs, controls):
    """Pairs are observed/required multiplicities. Split inclusion both ways."""
    check(name + ' domain', guard, True, z.sat)
    check(name + ' Soundness', guard, O(*[u > v for u, v in pairs]))
    check(name + ' Completeness', guard, O(*[u < v for u, v in pairs]))
    for mutant, bad in controls.items():
        check(name + ' ' + mutant, guard, bad, z.sat)
    print(f'[SMT] {name} Soundness UNSAT, Completeness UNSAT, SAT controls {", ".join(controls)}')


def helpers():
    nodes = range(4)
    edges = [[z.Bool(f'edge{i}_{j}') for j in nodes] for i in nodes]
    seeds = z.Ints('seed0 seed1 seed2 seed3')
    skip, one, two, three, sleep, dormant, spawn = z.Bools('skip r1 r2 r3 sleep dormant spawn')
    conditional = [z.Bool(f'guard{i}') for i in nodes]

    def sweep(y, m):
        y, m = list(y), list(m)
        for i in nodes:
            y[i] = O(y[i], seeds[i] > 0, *[A(e, y[j]) for j, e in enumerate(edges[i])])
            m[i] = O(m[i], seeds[i] == 2, A(Not(conditional[i]), O(*edges[i]),
                     *[z.Implies(e, m[j]) for j, e in enumerate(edges[i])]))
        return y, m

    y = m = [False]*4
    for _ in nodes:
        prev = y
        y, m = sweep(y, m)
    # Semantics via finite proof trees. A repeated vertex cannot witness
    # a least fixed point without a seed. No iteration order in this oracle.
    def tree(i, stack, must):
        seed = seeds[i] >= (2 if must else 1)
        if i in stack:
            return False
        sub = [tree(j, stack | {i}, must) for j in nodes]
        if must:
            return O(seed, A(Not(conditional[i]), O(*edges[i]),
                             Not(O(*[A(e, Not(sub[j])) for j, e in enumerate(edges[i])]))))
        return O(seed, O(*[A(e, sub[j]) for j, e in enumerate(edges[i])]))

    yr, mr = ([tree(i, set(), must) for i in nodes] for must in (False, True))
    pairs = [(bit(u), bit(v)) for u, v in zip(y+m, yr+mr)]
    yn, mn = sweep(y, m)
    pairs += [(bit(u), bit(v)) for u, v in zip(yn+mn, y+m)]
    # One ordinary lexical sleep site and one spawned site. A dormant nested
    # declaration is not an executing site. Skip only masks assertion rules.
    code = I(skip, 0, I(Not(y[0]), 1, I(m[0], 0, 3)))
    pairs += [(bit(A(one, code == 1)), bit(A(one, Not(skip), Not(yr[0])))),
              (I(two, bit(sleep)+bit(spawn), 0), bit(A(two, sleep))+bit(A(two, spawn))),
              (bit(A(three, code == 3)), bit(A(three, Not(skip), yr[0], Not(mr[0]))))]
    prove('G.TST.01..03 / least fixpoint', bounded(seeds, 0, 2), pairs, {
        'one round short': A(yr[0], Not(prev[0])),
        'any as must': A(three, code == 3, y[0]),
        'walk dormant sleep': A(two, dormant, Not(sleep), Not(spawn)),
        'dormant lambda credit': A(one, code == 1, dormant)})


def gate():
    b = z.Ints('base0 base1 base2')
    keys = z.Ints('k0 k1 k2 k3 k4')
    flag = z.Int('flag')
    enabled = flag != 0
    guard = A(*[n >= 0 for n in b], bounded(keys, 0, 2), bounded([flag], 0, 2))
    left = [I(enabled, n, 0) for n in b]
    new, pairs = [], []
    for i, key in enumerate(keys):
        credit = sum(I(key == j, n, 0) for j, n in enumerate(left))
        new.append(bit(credit == 0))
        before = sum(bit(k == key) for k in keys[:i])
        ref = O(Not(enabled), *[A(key == j, before >= n) for j, n in enumerate(b)])
        pairs.append((new[-1], bit(ref)))
        left = [I(A(key == j, n > 0), n-1, n) for j, n in enumerate(left)]
    current = [sum(bit(k == j) for k in keys) for j in range(3)]
    delta = [I(c > n, c-n, 0) for n, c in zip(b, current)]
    pairs += [(l, I(A(enabled, n > c), n-c, 0)) for l, n, c in zip(left, b, current)]
    fail = A(enabled, sum(new) > 0)
    pairs += [(bit(fail), bit(A(enabled, sum(delta) > 0))),
              (sum(new), I(enabled, sum(delta), len(keys))),
              (sum(left)+len(keys), sum(new)+I(enabled, sum(b), 0))]
    prove('--baseline / --ratchet-diff', guard, pairs, {
        'set credit': A(enabled, fail, *[n > 0 for n in b]),
        'pooled roots': A(fail, sum(b) >= len(keys)),
        'fail on old': A(enabled, Not(fail), sum(new) == 0)})
    # Unbounded batch step for one fingerprint, independent of stream length.
    n, c, q = z.Ints('n c q')
    pos = lambda v: I(v >= 0, v, 0)
    prove('credit induction', A(n >= 0, c >= 0, q >= 0), [
        (pos(c-n)+pos(q-pos(n-c)), pos(c+q-n)), (pos(pos(n-c)-q), pos(n-c-q))],
        {'reset between batches': pos(c-n)+pos(q-n) != pos(c+q-n)})


def fingerprints():
    # A logical source root is stable across separate checkouts. Arbitrary
    # normalized paths and descriptions are represented by equality classes.
    def row(prefix):
        return z.Ints(' '.join(prefix+field for field in ('root', 'path', 'rule', 'desc', 'line')))

    old = [row('old'+str(i)) for i in range(2)]
    current = [row('cur'+str(i)) for i in range(3)]

    def eq(a, b):
        return A(*[x == y for x, y in zip(a[:4], b[:4])])

    left = [True, True]
    pairs = []
    for j, entry in enumerate(current):
        used = False
        for i, baseline in enumerate(old):
            take = A(Not(used), left[i], eq(entry, baseline))
            left[i] = A(left[i], Not(take))
            used = O(used, take)
        credit = sum(bit(eq(entry, prior)) for prior in old)
        rank = sum(bit(eq(entry, other)) for other in current[:j+1])
        pairs.append((bit(Not(used)), bit(rank > credit)))
    b, c = old[0], current[0]
    prove('normalized fingerprint identity', True, pairs, {
        'merge roots': A(b[0] != c[0], *[b[i] == c[i] for i in (1, 2, 3)], pairs[0][1] == 1),
        'key includes line': A(eq(b, c), b[4] != c[4], Not(eq(old[1], c)), pairs[0][1] == 0),
        'ignore rule': A(b[0] == c[0], b[1] == c[1], b[2] != c[2], b[3] == c[3], pairs[0][1] == 1)})


def formatter():
    # Kinds: code, line comment, block comment, interpolation close, @local!,
    # @local?, opaque literal. A gap is the trivia AFTER the token. Payload
    # IDs include literal bytes and nested comment text; no reordering.
    kinds = z.Ints('t0 t1 t2 t3')
    payload = z.Ints('v0 v1 v2 v3')
    gaps = z.Ints('g0 g1 g2 g3')
    lo, hi = z.Ints('lo hi')
    valid, local = z.Bools('parseOK localMode')
    guard = A(bounded(kinds, 0, 6), bounded(gaps, 0, 3), lo >= 0, lo <= hi, hi < 4,
              *[z.Implies(k == 1, g >= 2) for k, g in zip(kinds, gaps)])
    modal = O(*[O(k == 4, k == 5) for k in kinds])
    accept = A(valid, O(local, Not(modal)))

    def render(tokens):
        result = []
        for j, (k, v, g) in enumerate(tokens):
            active = A(accept, j >= lo, j <= hi)
            spacing = I(k == 1, 2, I(O(k == 3, k == 4, k == 5), 0, I(k == 6, g, 1)))
            result.append((k, v, I(active, spacing, g)))
        return result

    source = list(zip(kinds, payload, gaps))
    out = render(source)
    again = render(out)
    pairs = []
    # Equality of the sets of (position,kind,payload,gap) observations.
    query = z.Ints('kind value spacing')

    def member(row):
        return bit(A(*[a == b for a, b in zip(query, row)]))

    for j, ((k, v, g), row, twice) in enumerate(zip(source, out, again)):
        enabled = A(valid, Not(A(modal, Not(local))), lo <= j, j <= hi)
        canonical = bit(O(k == 0, k == 2)) + 2*bit(k == 1) + I(k == 6, g, 0)
        # Ordered observations at each position. Both missing and modified
        # payloads are observable, including literal leading spaces.
        pairs.append((member(row), member((k, v, I(enabled, canonical, g)))))
        pairs.append((member(twice), member(row)))
    prove('comments / interpolation / local-mode / idempotence', guard, pairs, {
        'soften // before close': A(accept, kinds[1] == 1, kinds[2] == 3, out[1][2] == 2, lo == 0, hi == 3),
        'swap comments': A(kinds[0] == 2, kinds[1] == 2, out[0][1] != payload[1]),
        'drop local polarity': A(accept, kinds[1] == 5, out[1][0] != 4),
        'edit outside': A(lo > 0, gaps[0] != 1, out[0][2] != 1),
        'indent drift': A(accept, lo == 0, kinds[0] == 0, out[0][2]+1 != again[0][2])})


def directives():
    # Four tokens separated by three optional physical breaks. Last token
    # is a same-line ignore directive. Compare a backward scan from that
    # directive with the directive/diagnostic line numbers before rendering.
    old = z.Bools('b0 b1 b2')
    candidate = z.Bools('c0 c1 c2')
    sites = z.Bools('s0 s1 s2')
    def scan(bits):
        suffix = True
        result = []
        for i in reversed(range(3)):
            suffix = A(suffix, Not(bits[i]))
            result.insert(0, A(suffix, sites[i]))
        return result
    prev, proposed = map(scan, (old, candidate))
    accepted = A(*[l == r for l, r in zip(prev, proposed)])
    final = scan([I(accepted, c, b) for c, b in zip(candidate, old)])
    reference = [A(sites[i], sum(map(bit, old[:i])) == sum(map(bit, old))) for i in range(3)]
    prove('comment directive attachment', True, [(bit(a), bit(b)) for a, b in zip(final, reference)],
          {'compare only comment text': A(reference[1], Not(proposed[1])),
           'silence unrelated code': A(Not(reference[0]), proposed[0])})


def coverage():
    line_hits = z.Ints('lh0 lh1 lh2 lh3')
    lines, branches, hits = [z.Ints(' '.join(f'{name}{j}' for j in range(4)))
                             for name in ('line', 'branch', 'hits')]
    # line id + branch id are compared with an arbitrary query bucket (0,0).
    # -1 hits is noncode; -1 branch means absent. Zero is a present miss.
    guard = A(bounded(line_hits, -1, MAX), bounded(hits, 0, MAX),
              *[b >= -1 for b in branches],
              *[z.Implies(h <= 0, O(b == -1, w == 0)) for h, b, w in zip(line_hits, branches, hits)])
    code = covered = seen = False
    count = last = 0
    relevant = []
    for l, b, h, line in zip(lines, branches, hits, line_hits):
        code, covered = O(code, A(l == 0, line >= 0)), O(covered, A(l == 0, line > 0))
        match = A(l == 0, b == 0)
        relevant.append(I(match, h, 0))
        seen = O(seen, match)
        last = I(match, h, last)
        count = I(match, I(count > MAX-h, MAX, count+h), count)
    total = sum(relevant)
    priority = sum(bit(A(l == 0, h > 0)) for l, h in zip(lines, line_hits))
    eligible = sum(bit(A(l == 0, h != -1)) for l, h in zip(lines, line_hits))
    events = sum(bit(A(l == 0, b == 0)) for l, b in zip(lines, branches))
    prove('line union / (line,branch) saturation', guard, [
        (bit(covered), bit(priority > 0)), (bit(A(code, Not(covered))), bit(A(eligible > 0, priority == 0))),
        (bit(seen), bit(events > 0)), (count, I(total >= MAX, MAX, total)), (bit(count > 0), bit(total > 0))],
        {'overwrite': A(last == 0, total > 0), 'wrap': total == MAX+1,
         'lose zero branch': A(seen, count == 0), 'double denominator': eligible > 1})


def symbols():
    # Sorted start addresses, possibly nested intervals. The most recent
    # start wins among actual containers. Search backward from upper_bound.
    pc = z.Int('pc')
    begin = z.Ints('a0 a1 a2')
    size = z.Ints('size0 size1 size2')
    guard = A(0 <= pc, pc < 2**64, 0 <= begin[0], begin[0] < begin[1], begin[1] < begin[2],
              *[A(s > 0, b+s <= 2**64) for b, s in zip(begin, size)])
    upper = sum(bit(b <= pc) for b in begin)
    chosen = last = -1
    for j in reversed(range(3)):
        hit = A(j < upper, pc-begin[j] < size[j])
        chosen = I(A(chosen == -1, hit), j, chosen)
        last = I(A(j == upper-1, hit), j, last)
    covers = [A(b <= pc, pc < b+s) for b, s in zip(begin, size)]
    pairs = [(bit(chosen == j), bit(A(covers[j], Not(O(*covers[j+1:]))))) for j in range(3)]
    prove('ELF interval selection', guard, pairs, {
        'predecessor only': A(chosen >= 0, last == -1),
        'include one-past-end': A(chosen == -1, pc == begin[2]+size[2])})


def profile():
    frames = [z.Ints(f'leaf{j} parent{j} root{j}') for j in range(3)]
    weights = z.Ints('w0 w1 w2')
    target, caller = z.Ints('symbol caller')
    own = incl = prefix = repeated = 0
    for (l, p, r), w in zip(frames, weights):
        own += I(l == target, w, 0)
        incl += I(l == target, w, I(p == target, w, I(r == target, w, 0)))
        repeated += sum(I(f == target, w, 0) for f in (l, p, r))
        prefix += I(r == target, I(p == caller, w, 0), 0)
    def mass(pred):
        return sum(I(pred(*row), w, 0) for row, w in zip(frames, weights))
    actual, old, epoch, cached_epoch, query = z.Ints('new old epoch cachedEpoch name')
    cached = I(epoch == cached_epoch, old, actual)
    guard = A(*[w >= 1 for w in weights], z.Implies(epoch == cached_epoch, actual == old))
    prove('symbol refresh / self / inclusive / flame prefix', guard, [
        (own, mass(lambda l, p, r: l == target)),
        (incl, sum(weights)-mass(lambda l, p, r: A(l != target, p != target, r != target))),
        (prefix, mass(lambda l, p, r: A(p == caller, r == target))),
        (bit(cached == query), bit(actual == query))], {
        'count recursion twice': repeated > sum(weights),
        'leaf-first flame': prefix != mass(lambda l, p, r: A(l == target, p == caller)),
        'stale address': old != cached})


def trace():
    # Ordered compacting filter. Distinct IDs model uninterpreted frame text.
    frames = z.Ints('f0 f1 f2 f3')
    to = [1, 2, 7, 8, 0, 7]
    out = z.K(z.IntSort(), z.IntVal(0))
    size = 0
    for f in frames:
        name = I(f == 4, 8, I(O(f == 3, f == 6), 7, f))
        out = I(f != 5, z.Store(out, size, name), out)
        size = size + bit(f != 5)
    query = z.Int('recovered')
    pairs = [(size, 4-sum(bit(f == 5) for f in frames))]
    for i, f in enumerate(frames):
        rank = i-sum(bit(v == 5) for v in frames[:i])
        ref = sum(I(f == k, value, 0) for k, value in enumerate(to, 1))
        pairs.append((bit(A(f != 5, z.Select(out, rank) == query)), bit(A(ref != 0, ref == query))))
    prove('trace recovery / exact keys / order', bounded(frames, 1, 6), pairs, {
        'strip underscore': A(frames[0] == 4, z.Select(out, 0) != 4),
        'deduplicate frames': A(frames[0] == frames[1], size == 4),
        'leak filtered frame': size < 4})


def main():
    print(f'[Z3] {z.get_version_string()} timeout={TIMEOUT} ms per query')
    for suite in (helpers, gate, fingerprints, formatter, directives, coverage, symbols, profile, trace):
        suite()


if __name__ == '__main__':
    main()
