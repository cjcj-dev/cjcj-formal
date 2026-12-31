"""Tagged total-order models. Reverse order is represented by negated keys."""
from itertools import product
from math import isqrt
from random import Random
from bfs_sort_unicode_binary import which, collapsed

def key(t):
    return t[0]


def exchange(a, i, j):
    assert 0 <= i < len(a) and 0 <= j < len(a)
    a[i], a[j] = a[j], a[i]


def sample(a, i, j, k):
    for x, y in ((i,j), (j,k), (i,j)):
        if key(a[x]) > key(a[y]):
            exchange(a,x,y)
    assert key(a[i]) <= key(a[j]) <= key(a[k])


def intro(a):
    n = len(a)
    m, off = n//2, n//4
    if n >= 64:
        sample(a,0,off,m)
        sample(a,m,m+off,n-1)
    sample(a,0,m,n-1)
    exchange(a,m,n-1)
    p = key(a[-1])
    i, j, count, first = 0, n-2, 0, 0
    # Both getPartition scan phases process <= on the left and > on
    # the right. The first counted equal fixes the compaction start.
    while i < j:
        if key(a[i]) > p:
            while i < j and key(a[j]) > p:
                j -= 1
            if i >= j:
                break
            exchange(a,i,j)
            j -= 1
        if key(a[i]) == p:
            if count == 0:
                first = i
            count += 1
        i += 1
    assert i < n-1
    if key(a[i]) <= p:
        i += 1
    exchange(a,i,n-1)
    pos = i
    if i-first >= count*count:
        lo = i-1
    else:
        i, j = first, pos-1
        while i < j:
            while i < j and key(a[j]) == p:
                j -= 1
            while i < j and key(a[i]) != p:
                i += 1
            if i < j:
                exchange(a,i,j)
                i, j = i+1, j-1
        lo = i - (key(a[i]) == p)
    assert -1 <= lo < pos < n
    assert all(key(t) <= p for t in a[:lo+1])
    assert all(key(t) == p for t in a[lo+1:pos+1])
    assert all(key(t) > p for t in a[pos+1:])
    return lo, pos+1


def block(a, f, l, left, right, p):
    # Encode bad offsets as nibbles in the order consumed by cyclicSwapBlock.
    def offsets(base, step, size, bad):
        buf = count = 0
        for i in range(size):
            if (key(a[base+step*i]) < p) == bad:
                buf |= i << (count*4)
                count += 1
        assert buf < 2**64
        return [base+step*((buf >> (4*i)) & 15) for i in range(count)]
    assert 0 <= left <= 16 and 0 <= right <= 16 and left+right <= l-f
    x = offsets(f, 1, left, False)
    y = offsets(l-1, -1, right, True)
    k = min(len(x),len(y))
    if k:
        tmp = a[x[0]]
        for i in range(k):
            if i:
                a[y[i-1]] = a[x[i]]
            a[x[i]] = a[y[i]]
        a[y[k-1]] = tmp
    if k == len(x):
        f += left
    if k == len(y):
        l -= right
    return f, l, len(x)-k, len(y)-k


def pdq(a, eq=False):
    n = len(a)
    m = n//2
    if n >= 128:
        sample(a,0,m,n-1)
        sample(a,1,m-1,n-2)
        sample(a,2,m+1,n-3)
        sample(a,m-1,m,m+1)
        exchange(a,0,m)
    else:
        sample(a,m,0,n-1)
    p = key(a[0])
    def left(t):
        return key(t) <= p if eq else key(t) < p
    f, l, first = 1, n, True
    while True:
        while f < l and left(a[f]):
            f += 1
        while f < l and not left(a[l-1]):
            l -= 1
        if f >= l:
            break
        exchange(a,f,l-1)
        f, l = f+1, l-1
        if first and not eq and l-f >= 16:
            # Rescanning a retained block reconstructs its remaining offsets.
            x = y = 0
            while l-f >= 32:
                f, l, x, y = block(a,f,l,16,16,p)
            rem = l-f
            if (x or y) and rem > 16:
                width = 16 if x else rem-16
                f, l, _, _ = block(a,f,l,width,rem-width,p)
            elif not x and not y and rem >= 8:
                f, l, _, _ = block(a,f,l,rem//2,rem-rem//2,p)
        first = False
    exchange(a,0,f-1)
    assert f == l and key(a[f-1]) == p
    assert all(map(left,a[:f-1])) and not any(map(left,a[f:]))
    return f-2, f


def heap(a):
    def sift(i, n):
        while 2*i+1 < n:
            j = 2*i+1
            if j+1 < n and key(a[j]) < key(a[j+1]):
                j += 1
            if key(a[i]) >= key(a[j]):
                break
            exchange(a,i,j)
            i = j
    for i in reversed(range(len(a)//2)):
        sift(i,len(a))
    for end in reversed(range(1,len(a))):
        assert all(key(a[(i-1)//2]) >= key(a[i]) for i in range(1,end+1))
        exchange(a,0,end)
        sift(0,end)


def insert(a, done):
    for i in range(done,len(a)):
        x = a[i]
        l, r = 0, i
        while l < r:
            m = l+(r-l)//2
            if key(x) < key(a[m]):
                r = m
            else:
                l = m+1
        a[l+1:i+1] = a[l:i]
        a[l] = x
    return a


def run(a):
    # Equal prefix followed by a strictly decreasing run must keep tag order.
    h = 1
    while h < len(a) and key(a[h]) == key(a[0]):
        h += 1
    if h == len(a):
        return a
    desc = key(a[h]) < key(a[0])
    j = h+1
    while j < len(a) and (key(a[j]) < key(a[j-1])) == desc:
        j += 1
    return a[h:j][::-1]+a[:h] if desc else a[:j]


def merge(x,y,backward):
    # Each scalar pick represents one element, including within a gallop.
    i = j = 0
    out = []
    if backward:
        x, y = x[::-1], y[::-1]
    while i < len(x) and j < len(y):
        assert len(out) == i+j < len(x)+len(y)
        if (key(x[i]) > key(y[j])) == backward:
            out.append(x[i])
            i += 1
        else:
            out.append(y[j])
            j += 1
    out += x[i:]+y[j:]
    return out[::-1] if backward else out


def tim(a):
    n = len(a)
    if not n:
        return []
    m, bit = n, 0
    while m >= 64:
        bit |= m & 1
        m >>= 1
    minimum = m+bit if n > 64 else n
    runs = []
    pos = 0
    while pos < n:
        part = run(a[pos:])
        assert part == sorted(a[pos:pos+len(part)], key=key)
        done = len(part)
        part.extend(a[pos+done:pos+minimum])
        runs.append(insert(part,done))
        pos += len(part)
        assert len(runs) <= 3*n.bit_length()//2+8
        while (i := which(list(map(len,runs)), pos == n)) is not None:
            x,y = runs[i:i+2]
            assert min(len(x),len(y)) <= n//2
            runs[i:i+2] = [merge(x,y,len(x)>len(y))]
        assert collapsed(list(map(len,runs))) and sum(map(len,runs)) == pos
    assert len(runs) == 1
    return runs[0]


def bottom_up(a):
    src = []
    for i in range(0,len(a),32):
        src += insert(a[i:i+32],1)
    w = 32
    while w < len(a):
        dest = []
        for l in range(0,len(a),2*w):
            x,y = src[l:l+w],src[l+w:l+2*w]
            dest += x+y if not y or key(x[-1]) <= key(y[0]) else merge(x,y,False)
        src, w = dest, w*2
    return src


def check_pivot_threshold(text, report):
    # Compressed input [0,-1,0,...,0] in a generic total order. Neither
    # monotone shortcut applies. All five samples are zero. getPartition
    # counts indices 0..n-3 except 1, then the last <= test advances to n-1.
    count = isqrt((1 << 63)-1)+1
    n = count+3
    assert 1 not in (0, n//4, n//2, n//2+n//4, n-1)
    exact = (n-3)**2
    wrapped = (exact+(1 << 63)) % (1 << 64) - (1 << 63)
    if wrapped <= n-1 < exact:
        for expr in ('pointNum * pointNum', 'pivotEqualCount * pivotEqualCount'):
            if expr not in text:
                continue
            idx = text.index(expr)
            definition = text.rindex('private func getPartition(', 0, idx)
            assert text[:definition].rstrip().endswith('@OverflowWrapping')
            report('sort/unstable_sort.cj', text.count('\n',0,idx)+1,
                   f'Int64 pivot count {count} squared wraps to {wrapped}, '
                   f'skipping duplicate compaction for [0,-1,0,...,0] of size {n} (heuristic only)')


def check_sort():
    # Minimal collapsed stack top-first: each deeper length exceeds the
    # preceding two combined. Reserve space for a single uncollapsed push.
    minimal = [1,2]
    for _ in range(110):
        minimal.append(1+sum(minimal[-2:]))
    for bits in range(1,64):
        capacity = bits*3//2+8
        assert sum(minimal[:capacity]) > (1 << bits)-1
    rng = Random(901)
    count = 0
    def cases():
        for n in range(8):
            yield from product(range(3),repeat=n)
        for n in (8,16,17,23,24,25,31,32,33,35,36,47,63,64,65,95,96,127,128,129,255,257,513,1025):
            yield list(range(n))
            yield list(reversed(range(n)))
            yield [3]*n
            for base in (2,4,9,n):
                for _ in range(4):
                    yield [rng.randrange(base) for i in range(n)]
    for values in cases():
        count += 1
        a = [(v,i) for i,v in enumerate(values)]
        goal = sorted(a,key=key)
        h = a.copy()
        heap(h)
        assert list(map(key,h)) == list(map(key,goal)) and sorted(h) == goal
        assert tim(a) == goal
        desc = [(-v,i) for v,i in a]
        assert bottom_up(desc) == sorted(desc,key=key)
        if len(a) >= 3:
            for partition in (intro,pdq,lambda arr: pdq(arr,True)):
                h = a.copy()
                lo, hi = partition(h)
                assert sorted(h) == goal and -1 <= lo < hi-1 < len(h)
    print(f'[OK] {count} tagged sort cases, heap, Intro/PDQ partitions, TimSort stack, descending merge')
