"""Executable, zero-based mirror of the seven TLA+ machines, plus mutants."""
from collections import Counter, deque
from itertools import product


def which(a, force=False):
    n = len(a)
    if n < 2:
        return None
    if force or (n >= 3 and a[-3] <= a[-2]+a[-1]) or (n >= 4 and a[-4] <= a[-3]+a[-2]):
        return n-3 if n >= 3 and a[-3] < a[-1] else n-2
    return n-2 if a[-2] <= a[-1] else None


def collapsed(a):
    return (all(x > y for x, y in zip(a, a[1:])) and
            all(x > y+z for x, y, z in zip(a, a[1:], a[2:])))


def swap(a, i, j):
    b = list(a)
    b[i], b[j] = b[j], b[i]
    return tuple(b)


def seeds():
    for keys in product(range(3), repeat=4):
        for eq in (False, True):
            yield 'partition', keys, (0,1,2,3), eq, 1, 4, False
        if keys[0] <= keys[1] and keys[2] <= keys[3]:
            yield 'merge', keys, 0, 2, ()
    yield 'stack', (), 0
    for cp in range(135):
        yield 'search', cp, 0, 3, False
    for x, le in product(range(16), (False, True)):
        yield 'codec', x, le, (), 0, 0
    for x in range(-12, 17):
        yield 'arith', x, None
    for u in range(1, 16):
        yield 'draw', u, 0, (0,)*u


def transitions(state, budget, mutant):
    op, *args = state
    if op == 'partition':
        k, a, eq, l, r, done = args
        def left(i):
            return k[a[i]] < k[0] or (eq and k[a[i]] == k[0])
        assert sorted(a) == [0,1,2,3] and 1 <= l <= r <= 4
        assert a[l-1 if done else 0] == 0
        assert all(left(i) for i in (range(l-1) if done else range(1,l)))
        assert all(not left(i) for i in range(r,4))
        if done:
            assert l == r
            return
        if l == r:
            a, done = swap(a, 0, l-1), True
        elif left(l):
            l += 1
        elif not left(r-1):
            r -= 1
        else:
            a = a if mutant else swap(a, l, r-1)
            l, r = l+1, r-1
        yield op, k, a, eq, l, r, done
    elif op == 'merge':
        k, i, j, out = args
        assert 0 <= i <= 2 <= j <= 4
        assert list(out) == sorted([*range(i), *range(2,j)], key=lambda t: k[t])
        assert all((k[x],x) < (k[y],y) for x in out for y in (*range(i,2), *range(j,4)))
        if i == 2 and j == 4:
            return
        if j == 4 or (i < 2 and (k[i] < k[j] or (not mutant and k[i] == k[j]))):
            yield op, k, i+1, j, out+(i,)
        else:
            yield op, k, i, j+1, out+(j,)
    elif op == 'stack':
        a, used = args
        assert sum(a) == used <= budget and all(v > 0 for v in a)
        if which(a) is None:
            assert collapsed(a)
        i = which(a, used == budget)
        if i is not None:
            yield op, a[:i]+(a[i]+a[i+1]-int(mutant),)+a[i+2:], used
        else:
            for v in range(1, budget-used+1):
                yield op, a+(v,), used+v
    elif op == 'search':
        c, l, r, hit = args
        assert 0 <= l <= r <= 3
        rows = ((9,13),(32,32),(133,133))
        assert all(l <= t < r for t,(a,b) in enumerate(rows) if a <= c <= b)
        if hit or l == r:
            assert hit == (9 <= c <= 13 or c in (32,133))
            return
        m = (l+r)//2
        a, b = rows[m]
        if c < a:
            r = m
        elif c > b or (mutant and c == b):
            l = m+1
        else:
            hit = True
        yield op, c, l, r, hit
    elif op == 'codec':
        x, le, a, i, y = args
        assert len(a) <= 2 and 0 <= i <= 2 and all(0 <= v < 4 for v in a)
        if len(a) < 2:
            shift = 2*(len(a) if le else 1-len(a))
            yield op, x, le, a+((x >> shift) & 3,), i, y
        elif i < 2:
            shift = 2*(i if le != mutant else 1-i)
            yield op, x, le, a, i+1, y | (a[i] << shift)
        else:
            assert y == x
    elif op == 'arith':
        x, result = args
        if result is None:
            u = x % 8
            yield op, x, (u-8 if u >= 4 else u, -4 <= x <= 3, max(-4+int(mutant), min(3,x)))
        else:
            w, ok, sat = result
            assert -4 <= w <= 3 and (w-x)%8 == 0 and ok == (w == x)
            assert sat == min(range(-4,4), key=lambda t: abs(t-x))
    elif op == 'draw':
        u, r, hist = args
        assert hist == tuple(len(range(i,min(r,16//u*u),u)) for i in range(u))
        if r == 16:
            assert hist == (16//u,)*u
            return
        top = 15 - (15 % u + 1) % u
        if r <= top-int(mutant):
            b = r % u
            hist = hist[:b]+(hist[b]+1,)+hist[b+1:]
        yield op, u, r+1, hist
    else:
        raise ValueError(op)


def explore(budget, mutation=None):
    queue = deque(s for s in seeds() if mutation is None or s[0] == mutation)
    seen = set(queue)
    while queue:
        state = queue.popleft()
        for nxt in transitions(state, budget, mutation is not None):
            if nxt not in seen:
                queue.append(nxt)
                seen.add(nxt)
    return Counter(s[0] for s in seen)


def check_bfs(budget):
    counts = explore(budget)
    assert len(counts) == 7
    for op in counts:
        try:
            explore(budget, op)
        except AssertionError:
            continue
        raise RuntimeError('undetected BFS mutant '+op)
    print('[OK] BFS', sum(counts.values()), 'distinct states', dict(sorted(counts.items())), '7/7 mutants rejected')
    return sum(counts.values())
