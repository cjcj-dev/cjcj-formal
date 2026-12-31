"""Independent, zero-based finite-state explorer. No TLC outputs are inputs."""
from collections import Counter, deque
import decimal as dec
from itertools import product
import re


def reduce_power(v, m, fault):
    if not m or (fault == 3 and v == abs(m)):
        return v
    return v % abs(m)


def seeds(fault):
    yield ("cache", (0, 0), (0, 0), (0, 0), (0, 0), (0, 0, 0))
    for x, n, m in product(range(-3, 4), range(6), range(-4, 5)):
        if fault != 3 or (x,n,m) == (2,2,4):
            yield ("pow", x, n, m, n, 1, reduce_power(abs(x),m,fault))
    yield from product(["arith"], range(-5, 6), range(-3, 4), range(4))
    yield from product(["round"], range(-25, 26), range(6))
    yield from product(["convert"], [-129,-128,-13,-1,0,1,13,127,128], [-1,0,1,2], range(3))
    yield from product(["convert"], [-1,0,1], [-8], range(3))
    yield from product(["digit"], [1,2,10,16,36,37], [0,7,15,25,26,127,128], [0,1,5,6,15,35,36])
    yield from product(["half"], [0,1,1023,1024,15360,31743], [-1,0,1], [0,1])
    yield from product(["scan"], map(bytes, product(b"\nab", repeat=3)), range(4), range(4))


def shard(key):
    return int(key == 3)


def cache_steps(state, fault):
    _, shared, local, phase, held, counts = state
    for worker, task in enumerate(phase):
        for key in ([abs(task)] if task else [1,2,3]):
            g, t, q, h, refs = map(list, state[1:])

            def adjust(k, amount):
                if k:
                    refs[k-1] += amount

            def hit(old):
                return old == key or (fault == 1 and old and shard(old) == shard(key))

            slot = shard(key)
            if task > 0:
                adjust(h[worker], -1)
                q[worker] = h[worker] = 0
            else:
                if task == 0 and hit(t[worker]):
                    result = t[worker]
                elif hit(g[slot]):
                    result = g[slot]
                    adjust(key, -int(task < 0))  # lost compile race
                elif task == 0:
                    q[worker] = -key
                    adjust(key, 1)
                    result = 0
                else:
                    adjust(g[slot], -1)
                    g[slot] = result = key  # transfer private owner to cache
                if result:
                    adjust(t[worker], -1)
                    adjust(result, 2)
                    t[worker] = h[worker] = result
                    q[worker] = key
            yield ("cache", *map(tuple, (g,t,q,h,refs)))


def steps(state, fault):
    if state[0] == "cache":
        yield from cache_steps(state, fault)
    elif state[0] == "pow" and state[3] and state[4]:
        _, x, n, m, remaining, result, power = state
        if remaining & 1:
            result = reduce_power(result*power,m,fault)
        yield ("pow", x, n, m, remaining >> 1, result, reduce_power(power*power,m,fault))
    else:
        yield state


def signed(x, n):
    return -n if x < 0 else n


def scan(text, offset, kind):
    for start in range(offset, len(text)):
        if kind == 3:
            if not (text[start:start+1].isalnum() or text[start] == 95):
                continue
            end = start+1
            while end < len(text) and (text[end:end+1].isalnum() or text[end] == 95):
                end += 1
        elif text[start] != 97:
            continue
        else:
            end = start+1
            if kind == 1:
                if end == len(text) or text[end] == 10:
                    continue
                end += 1
            if kind == 2:
                while end < len(text) and text[end] == 98:
                    end += 1
        return {(start, end)}
    return set()


def observations(state, fault):
    tag, *args = state
    if tag == "cache":
        g, t, q, h, refs = args
        owners = Counter(g+t+h+tuple(-k for k in q if k < 0))
        if refs != tuple(owners[k] for k in (1,2,3)) or any(
                k and shard(k) != i for i, k in enumerate(g)):
            raise AssertionError(("ownership", state))
        return ({(i,v) for i,v in enumerate(h) if v},
                {(i,v) for i,v in enumerate(q) if v > 0})
    if tag == "pow":
        x, n, m, remaining, acc, power = args
        if m and (acc*power**remaining - abs(x)**n) % abs(m):
            raise AssertionError(("power residue", state))
        if not m or remaining:
            return set(), set()
        val = x**n
        return {signed(x if n&1 else 1, 0 if abs(m) == 1 else acc)}, {val-int(val/abs(m))*abs(m)}
    if tag == "arith":
        x,y,n = args
        a, b = abs(x), abs(y)
        plus = signed(x, a+b if (x<0) == (y<0) else a-b)
        right = -(((a-1) >> n)+1) if x < 0 else a >> n
        qr = (signed(x*y, a//b), signed(x, a%b)) if y else None
        reference = (int(x/y), x-int(x/y)*y) if y else None
        return {(plus,signed(x*y,a*b),signed(x,a*2**n),right,qr)}, {(x+y,x*y,x<<n,x>>n,reference)}
    if tag == "round":
        x, mode = args
        q,r = divmod(abs(x),10)
        carry = r != 0 and (True, False, x>0, x<0, r>=5, r>5 or (r==5 and q%2==1))[mode]
        modes = (dec.ROUND_UP, dec.ROUND_DOWN, dec.ROUND_CEILING,
                 dec.ROUND_FLOOR, dec.ROUND_HALF_UP, dec.ROUND_HALF_EVEN)
        want = (dec.Decimal(x)/10).to_integral_value(rounding=modes[mode])
        return {signed(x,q+carry)}, {int(want)}
    if tag == "convert":
        x,k,p = args
        v = x*10**(-k) if k < 0 else signed(x,abs(x)//10**k)
        if not x or (k > -8 and abs(v) <= 127+(x < 0)):
            actual = {v}
        elif p == 0:
            actual = set()
        elif p == 1:
            actual = {0 if k <= -8 else int.from_bytes(bytes([v & 255]), signed=True)}
        else:
            actual = {-128 if x < 0 else 127}
        v = int(dec.Decimal(x).scaleb(-k))
        return actual, ({v} if -128 <= v <= 127 else
                        (set(), {(v+128)%256-128}, {min(127,max(-128,v))})[p])
    if tag == "digit":
        b,a,d = args
        ok = 2 <= b <= 36 and d < b and a <= 255//b and d+(fault==2) <= 255-a*b
        want = b in range(2,37) and d in range(b) and a*b+d < 256
        return ({a*b+d} if ok else set()), ({a*b+d} if want else set())
    if tag == "half":
        low,cmp,neg = args
        up = cmp > 0 or (cmp == 0 and low & 1)
        return {(neg << 15) | (low+up)}, {neg*32768+round(low+0.5+cmp*0.25)}
    if tag == "scan":
        text, offset, kind = args
        hit = re.compile((b"a",b"a.",b"ab*",rb"\w+")[kind]).search(text,offset)
        return scan(text,offset,kind), ({hit.span()} if hit else set())
    raise ValueError(tag)


def bfs(fault=0):
    queue = deque((s,1) for s in seeds(fault))
    seen = {s for s,_ in queue}
    generated = len(queue)
    coverage = Counter()
    while queue:
        s, depth = queue.popleft()
        coverage[s[0]] += 1
        got, want = observations(s, fault)
        if got-want or want-got:
            which = "Soundness" if got-want else "Completeness"
            if fault:
                return which, s
            raise AssertionError((which,s,got,want))
        for successor in steps(s, fault):
            generated += 1
            if successor not in seen:
                seen.add(successor)
                queue.append((successor, depth+1))
    if fault:
        raise AssertionError("BFS failed to kill mutant")
    print("[BFS]", dict(coverage))
    return generated, len(seen), depth
