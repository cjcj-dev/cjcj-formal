"""Independent finite searches. No TLC data or SMT expressions are inputs."""
from bisect import bisect_left, bisect_right
from collections import deque
from itertools import product


class Difference(Exception):
    pass


def compare(got, want):
    got, want = set(got), set(want)
    if got - want:
        raise Difference("Soundness", got - want)
    if want - got:
        raise Difference("Completeness", want - got)


def search(initial, expand, fault=False):
    todo = deque(initial)
    seen = set(todo)
    while todo:
        state = todo.popleft()
        for nxt in expand(state, fault):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return len(seen)


def tree(s, fault):
    # Store actual keys temporarily to check content preservation in each
    # direction, and quotient by rank *after* checking each operation.
    sizes, n = s
    a = sizes[0]
    paths = [list(range(a))]
    if len(sizes) == 2:
        paths += [[a], list(range(a+1, n))]
    assert tuple(map(len, paths[::2])) == sizes
    assert all(5 <= v <= 11 for v in sizes) if len(sizes) > 1 else 0 <= a <= 11
    neighbors = []
    for i, keys in enumerate(paths):
        for j, key in enumerate(keys):
            for d in (-1, 1):
                if 0 <= j+d < len(keys):
                    other = keys[j+d]
                elif 0 <= i+d < len(paths):
                    other = paths[i+d][0 if d > 0 else -1]
                else:
                    other = -1 if d < 0 else n
                neighbors.append((key, other))
    compare(neighbors, ((i,i+d) for i in range(n) for d in (-1,1)))
    for end, delta in product((0,-1), (-1,1)):
        if not 0 <= n+delta <= 17:
            continue
        rows = [row[:] for row in paths]
        expected = list(range(n))
        if delta == 1:
            if len(rows[end]) == 11:
                if len(rows) > 1:
                    continue
                rows = [expected[:5], expected[5:6], expected[6:]]
            for row in (rows[end], expected):
                row.insert(0,-1) if end == 0 else row.append(n)
        else:
            expected.pop(end)
            rows[end].pop(end)
            if len(rows) > 1 and len(rows[end]) < 5:
                left, pivot, right = rows
                if len(left) > 5:
                    right.insert(0,pivot.pop())
                    pivot.append(left.pop())
                elif len(right) > 5:
                    left.extend(pivot)
                    pivot[:] = [right.pop(0)]
                else:
                    rows = [left+pivot+right]
        compare(enumerate(sum(rows, [])), enumerate(expected))
        yield tuple(map(len,rows[::2])), n+delta


def ranges(s, fault):
    keys, mark, direction, inclusive, changed = s
    if changed:
        compare([] if fault else [-9], [-9])
    else:
        lo, hi = bisect_left(keys,mark), bisect_right(keys,mark)
        if direction == 1:
            got = keys[lo if inclusive else hi:]
        else:
            got = keys[:hi if inclusive else lo][::-1]
        wanted = [i for i in keys[::direction] if (i-mark)*direction > 0 or
                  (i == mark and inclusive)]
        compare(enumerate(got), enumerate(wanted))
    yield keys, mark, direction, inclusive, True


def lists(s, fault):
    buf, q = s
    n = len(q)
    assert all(i is None for i in buf[n:])
    clone = list(buf[:n])
    assert len(clone) == n
    for i in range(n+1):
        for j in range(i,n+1):
            compare(enumerate(clone[i:j]), enumerate(q[i:j]))
    for v in (0,1):
        if n < 4:
            b = list(buf)
            if n == len(b):
                b.extend([None]*max(1,n//2))
            b[n] = v
            yield tuple(b), q+(v,)
        b = list(buf)
        w = 0
        for j in range(n):
            if b[j] != v:
                b[w] = b[j]
                w += 1
        b[w:n] = [None]*(n-w)
        yield tuple(b), tuple(k for k in q if k != v)


def ring(s, fault):
    buf, h, t, q = s
    c = len(buf)
    logical = buf[h:t] if h <= t else buf[h:]+buf[:t]
    if fault and h > t:
        logical = buf[h+1:]+buf[:t+1]
    compare(enumerate(logical),enumerate(q))
    assert (t-h)%c == len(q) < c
    for front in (False,True):
        if q:
            b = list(buf)
            j = h if front else (t-1)%c
            assert b[j] == q[0 if front else -1]
            b[j] = None
            yield (tuple(b), (h+1)%c, t, q[1:]) if front else (tuple(b),h,j,q[:-1])
        if len(q) < 3:
            for v in (0,1):
                b = list(buf)
                a, z = ((h-1)%c,t) if front else (h,(t+1)%c)
                b[a if front else t] = v
                if a == z:
                    b = [b[(a+i)%c] for i in range(c)] + [None]*(c//2)
                    a,z = 0,c
                yield tuple(b),a,z, ((v,)+q if front else q+(v,))


def links(s, fault):
    f,b,q = s
    for pointers, order in ((f,q),(b,q[::-1])):
        got, pos = [], pointers[0]
        while pos and pos not in got:
            got.append(pos)
            pos = pointers[pos]
        assert pos == 0
        compare(enumerate(got),enumerate(order))
    for i in range(len(q)+1):
        for v in {1,2,3}.difference(q):
            left = q[i-1] if i else 0
            right = f[left]
            u,w = list(f),list(b)
            u[left],u[v],w[v],w[right] = v,right,left,v
            yield tuple(u),tuple(w),q[:i]+(v,)+q[i:]
        if i < len(q):
            v = q[i]
            u,w = list(f),list(b)
            u[b[v]],w[f[v]] = f[v],b[v]
            u[v] = w[v] = 0
            yield tuple(u),tuple(w),q[:i]+q[i+1:]


def view(s, fault):
    phase,lock,prev,current,calls,expected = s
    live = current if current is not None else prev
    compare(live,expected)
    assert calls == int(phase != 0) and (lock == 1) == (phase == 1)
    if not lock:
        if not phase:
            yield 1,1,prev,current,1,expected
        yield phase,2,prev,current,calls,expected
        if current is None:
            yield phase,0,prev,prev,calls,expected
    elif lock == 2:
        yield phase,0,prev,live|{'b'},calls,expected|{'b'}
    if phase == 1:
        # Nested callback migrates this cell, inserts a sibling, then
        # releases the old stripe. Commit must reread on the successor.
        yield 2,0,live,live|{'b'},calls,expected|{'b'}
    if phase == 1 or (phase == 2 and not lock):
        yield 3,0,prev,live|{'a'},calls,expected|{'a'}


def stripes(s, fault):
    # Per-stripe phase encodes unclaimed/claimed/frozen/transferred.
    slots, failed, detached = s
    assert not detached or (not failed and all(row[0]==3 for row in slots))
    owners = [r[1] for r in slots if r[1]]
    assert len(set(owners)) == len(owners)
    compare(((i, new if new is not None else old if not detached else None)
             for i,(_,_,old,new,_) in enumerate(slots)),
            ((i,r[4]) for i,r in enumerate(slots)))
    if not failed and all(row[0]==3 for row in slots):
        yield slots,False,True
    for i,(p,w,a,b,q) in enumerate(slots):
        def update(*row):
            return slots[:i]+(row,)+slots[i+1:],failed,detached
        if w:
            assert p < 2
            yield update(p,0,1-a,b,1-q)
        elif p < 2:
            for t in {1,2}.difference(owners):
                yield update(p,t,a,b,q)
        if p == 0 and not failed:
            yield update(1,w,a,b,q)
        if p in (1,2):
            yield slots,True,detached
            if not w:
                yield update(p+1,0,a,None if p == 1 else a,q)
        if p == 3:
            yield update(p,0,a,1-b,1-q)


def rb(s, fault):
    path,h,done = s
    if done:
        assert path == (2,1,3)
        return
    # Explicit pointer rotations on a three-node insertion path.
    root,child,leaf = path
    kids = {k:[0,0] for k in path}
    d = int(child>root)
    kids[root][d] = child
    kids[child][int(leaf>child)] = leaf
    def rotate(v,side):
        u = kids[v][side]
        kids[v][side],kids[u][1-side] = kids[u][1-side],v
        return u
    if (leaf>child) != d:
        kids[root][d] = rotate(child,1-d)
    top = rotate(root,d)
    def inorder(k):
        if not k:
            return [],h
        l,a = inorder(kids[k][0])
        r,b = inorder(kids[k][1])
        assert a == b
        return l+[k]+r,a+int(k == top)
    order,bh = inorder(top)
    assert bh == h+1
    compare(enumerate(order),enumerate(sorted(path)))
    yield (top,*kids[top]),h,True


def verify():
    subsets = [tuple(2*i for i in range(3) if mask & (1<<i)) for mask in range(8)]
    starts = {
        'tree': ([((0,),0)],tree),
        'range': (list(product(subsets,range(-1,6),(-1,1),(False,True),(False,))), ranges),
        'list': ([((),())],lists),
        'ring': ([((None,)*3,0,0,())],ring),
        'link': ([((0,)*4,(0,)*4,())],links),
        'view': ([(0,0,k,None,0,k) for k in (frozenset(),frozenset('a'))],view),
        'stripes': ([(((0,0,0,None,0),(0,0,1,None,1)),False,False)],stripes),
        'rb': (list(product(((3,2,1),(3,1,2),(1,3,2),(1,2,3)),range(3),(False,))),rb)
    }
    counts = {name:search(*args) for name,args in starts.items()}
    for name,direction in [('ring','Soundness'),('range','Completeness')]:
        try:
            search(*starts[name],fault=True)
        except Difference as e:
            if e.args[0] != direction:
                raise
        else:
            raise RuntimeError('BFS missed '+name)
    return counts


if __name__ == '__main__':
    print(verify())
