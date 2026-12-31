"""Executable contract. Enumerate the whole transition graph and compare TLC's dump."""
from collections import Counter, deque
from itertools import product
import re


def require(test, why):
    if not test:
        raise AssertionError(why)


def inputs():
    for graph in [((2,), (3,), ()), ((2,), (3,), (1,)), ((2, 3), (), (2,)), ((1,), (), ())]:
        for seeds, sleep, skip in product(product(range(3), repeat=3), (False, True), (False, True)):
            yield 'lint', (tuple(map(frozenset, graph)), seeds, sleep, skip), (frozenset(), frozenset())
    for b, rows, flag in product(product(range(3), repeat=2), product((1, 2), repeat=3), range(3)):
        yield 'gate', (b, rows, flag), (b if flag else (0, 0), frozenset())
    for rows, region in product(product(range(1, 10), repeat=3), ((1, 2, 3), (2,))):
        yield 'fmt', (rows, frozenset(region)), ()
    events = [(1, 0, 0, 0), (1, 1, 1, 0), (1, 2, 1, 2), (1, 2, 2, 1), (2, 1, 0, 0), (2, 2, 1, 1)]
    for rows in product(events, repeat=3):
        yield 'cov', rows, ((0, 0), frozenset(), (0,)*4)
    for rows in product(product((1, 2), range(3)), repeat=3):
        yield 'prof', rows, ((0, 0), (0, 0), (0,)*6)
    for rows in product(range(1, 7), repeat=3):
        yield 'trace', rows, ()


def change(xs, idx, value):
    return xs[:idx] + (value,) + xs[idx+1:]


def step(task, x, i, a, fault=''):
    if task == 'lint':
        graph, seeds, _, _ = x
        may, must = a
        yes = frozenset(j for j, callees in enumerate(graph, 1)
                        if seeds[j-1] or callees & may)
        certain = frozenset(j for j, callees in enumerate(graph, 1)
                            if seeds[j-1] == 2 or (callees and callees <= must))
        return (may, must) if fault == 'early' and i == 2 else (yes, certain)
    if task == 'gate':
        k = x[1][i] - 1
        left, new = a
        if left[k]:
            return a if fault == 'reuse' else (change(left, k, left[k]-1), new)
        return left, new | {i+1}
    if task == 'fmt':
        t = x[0][i]
        if i+1 in x[1]:
            t = {1: 2, 3: 4, 5: 6, 7: 9 if fault == 'literal' else 8}.get(t, t)
        return a + (t,)
    if task == 'cov':
        line, seen, counts = a
        l, kind, b, w = x[i]
        line = change(line, l-1, max(line[l-1], kind))
        if b:
            seen = seen | {(l, b)}
            idx = (l-1)*2 + b-1
            counts = change(counts, idx, w if fault == 'overwrite' else min(3, counts[idx]+w))
        return line, seen, counts
    if task == 'prof':
        leaf, caller = x[i]
        own, incl, paths = a
        own = change(own, leaf-1, own[leaf-1]+1)
        for name in (x[i] if fault == 'recursion' else set(x[i])):
            if name:
                incl = change(incl, name-1, incl[name-1]+1)
        idx = (caller-1)*3 + leaf if caller else (leaf-1)*3
        return own, incl, change(paths, idx, paths[idx]+1)
    frame = x[i]
    if frame == 5:
        return a
    mapping = {3: 7, 4: 8, 6: 7}
    if fault == 'underscore':
        del mapping[4]
    return a + (mapping.get(frame, frame),)


def reference(task, x):
    """Batch definitions, independent of the streaming step."""
    if task == 'lint':
        graph, seeds, sleep, skip = x

        def proof(j, stack, universal):
            if seeds[j-1] >= (2 if universal else 1):
                return True
            if j in stack or not graph[j-1]:
                return False
            return (all if universal else any)(proof(k, stack | {j}, universal) for k in graph[j-1])

        y, z = ({j for j in range(1, 4) if proof(j, set(), u)} for u in (False, True))
        reports = {2} if sleep else set()
        if not skip and 1 not in z:
            reports.add(3 if 1 in y else 1)
        return y, z, reports
    if task == 'gate':
        baseline, rows, flag = x
        b = Counter(dict(enumerate(baseline, 1))) if flag else Counter()
        delta = Counter(rows)-b
        left = b-Counter(rows)
        positions = {p for p, k in enumerate(rows, 1) if rows[p:].count(k) < delta[k]}
        return (left[1], left[2]), positions, bool(flag and delta)
    if task == 'fmt':
        rows, region = x
        return tuple(t if j not in region or t == 9 else 2*((t+1)//2)
                     for j, t in enumerate(rows, 1))
    if task == 'cov':
        lines = tuple(max((e[1] for e in x if e[0] == l), default=0) for l in (1, 2))
        present = {(l, b) for l, _, b, _ in x if b}
        counts = tuple(min(3, sum(w for l, _, b, w in x if (l, b) == key))
                       for key in product((1, 2), repeat=2))
        return lines, present, counts
    if task == 'prof':
        paths = Counter(tuple(reversed(s)) if s[1] else s for s in x)
        return (tuple(sum(row[0] == k for row in x) for k in (1, 2)),
                tuple(sum(k in row for row in x) for k in (1, 2)),
                tuple(paths[p] for p in product((1, 2), range(3))))
    return tuple((1, 2, 7, 8, 5, 7)[j-1] for j in x if j != 5)


def output(task, x, a):
    if task == 'lint':
        y, z = a
        reports = {1} if 1 not in y else {3} if 1 not in z else set()
        return y, z, (set() if x[3] else reports) | ({2} if x[2] else set())
    if task == 'gate':
        return (*a, bool(x[2] and a[1]))
    return a


def encode(t):
    if type(t) is bool:
        return str(t).upper()
    if isinstance(t, tuple):
        return '<<' + ','.join(map(encode, t)) + '>>'
    if isinstance(t, frozenset):
        return '{' + ','.join(map(encode, sorted(t))) + '}'
    return str(t)


def signature(task, x, i, a):
    if task in ('prof', 'cov'):
        pairs = product((1, 2), range(3) if task == 'prof' else (1, 2))
        table = '@@'.join(encode(p)+':>'+str(v) for p, v in zip(pairs, a[2]))
        acc = '<<'+encode(a[0])+','+encode(a[1])+',('+table+')>>'
    else:
        acc = encode(a)
    return task, encode(x), str(i), acc


def compare_dump(dump, expected):
    actual = set()
    for block in re.split(r'(?m)^State \d+:\s*', dump)[1:]:
        env = dict(field.split('=', 1) for field in ''.join(block.split()).split('/\\')[1:])
        actual.add((env['task'].strip('"'), env['x'], env['i'], env['a']))
    diff = actual ^ expected
    require(not diff, f'TLC/BFS state divergence ({len(diff)}), e.g. {next(iter(diff), None)}')


def run():
    queue = deque((task, x, 0, a) for task, x, a in inputs())
    seen = set()
    counts = Counter()
    killed = set()
    mutants = dict(lint='early', gate='reuse', fmt='literal', cov='overwrite',
                   prof='recursion', trace='underscore')
    while queue:
        state = queue.popleft()
        if state in seen:
            continue
        seen.add(state)
        task, x, i, a = state
        counts[task] += 1
        if i < 3:
            queue.append((task, x, i+1, step(task, x, i, a)))
            continue
        ref = reference(task, x)
        require(output(task, x, a) == ref, f'{state} expected {ref}')
        if task == 'fmt':
            twice = ()
            for j in range(3):
                twice = step(task, (a, x[1]), j, twice)
            require(a == twice, f'unstable {state}')
        if task not in killed:
            init = {'lint': (frozenset(),)*2,
                    'cov': ((0, 0), frozenset(), (0,)*4),
                    'prof': ((0, 0), (0, 0), (0,)*6)}.get(task, ())
            if task == 'gate':
                init = (x[0] if x[2] else (0, 0), frozenset())
            for j in range(3):
                init = step(task, x, j, init, mutants[task])
            if output(task, x, init) != ref:
                killed.add(task)
    require(killed == set(mutants), f'BFS surviving mutants {set(mutants)-killed}')
    print(f'[BFS] {len(seen)} states {dict(counts)}, both directions, 6 negative controls')
    return {signature(*state) for state in seen}


if __name__ == '__main__':
    run()
