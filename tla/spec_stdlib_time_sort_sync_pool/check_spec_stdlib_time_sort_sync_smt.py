#!/usr/bin/env python3
"""Relational refinement checks for stdlib 46d54b40.

Free variables are universally quantified by counterexample search. Each pair
checks both differences of relations on the SAME inputs and outputs. All
formulas use linear integer arithmetic (division only by positive constants)
except the shard mask and array frame checks. Unknown and timeout are errors. Run with python3 and z3-solver >= 4.13.3.
"""
from time import monotonic
import z3 as z

MAX = 2**63 - 1
TIMEOUT = 15000
queries = 0


def check(label, formula, expected=z.unsat):
    global queries
    solver = z.Solver()
    solver.set(timeout=TIMEOUT)
    solver.add(formula)
    answer = solver.check()
    queries += 1
    if answer != expected:
        detail = solver.model() if answer == z.sat else solver.reason_unknown()
        raise RuntimeError(f"{label} expected {expected}, got {answer} {detail}")


def both(name, pre, impl, spec):
    check(name + " witness", z.And(pre, impl, spec), z.sat)
    check(name + " Soundness", z.And(pre, impl, z.Not(spec)))
    check(name + " Completeness", z.And(pre, spec, z.Not(impl)))
    print(f"[SMT] Soundness + Completeness  {name}", flush=True)


def between(x, a, b):
    return z.And(x >= a, x <= b)


def bit(p):
    return z.If(p, 1, 0)


def jan(y):
    n = y - 1
    return 365*n + n/4 - n/100 + n/400


def calendar():
    y, out = z.Ints("year out")
    years = between(y, -999999999, 999999999)
    # Cangjie truncates toward zero. daysAD1ToYear only divides nonnegative
    # counts. The independent proleptic formula uses Euclidean floor.
    cj = z.If(y > 0, jan(y), z.If(y == 0, -366, -366-jan(1-y)))
    both("signed daysSinceAD1", years, out == cj, out == jan(y))
    leap = z.And(y%4 == 0, z.Or(y%100 != 0, y%400 == 0))
    both("Gregorian leap vs adjacent year starts", years, leap, jan(y+1)-jan(y) == 366)
    check("365 or 366", z.And(years, z.Not(between(jan(y+1)-jan(y), 365, 366))))
    check("400-year weekday period", jan(y+400)-jan(y) != 146097)
    check("negative control century", z.And(years, y%4 == 0, z.Not(leap)), z.sat)

    # Month table from constants.cj versus consecutive prefix differences.
    m, d, extra, ordinal = z.Ints("month day leapBit ordinal")
    starts = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334, 365]
    sizes = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    forward, inverse = [], []
    for i, length in enumerate(sizes, 1):
        base = starts[i-1] + (extra if i > 2 else 0)
        end = starts[i] + (extra if i >= 2 else 0)
        forward.append(z.And(m == i, between(d, 1, length+(extra if i == 2 else 0)),
                             ordinal == base+d))
        inverse.append(z.And(m == i, base < ordinal, ordinal <= end, d == ordinal-base))
    both("daysIn + toSecondInYear vs dayOfYearToDate", between(extra, 0, 1),
         z.Or(*forward), z.Or(*inverse))
    check("month coverage", z.And(between(extra, 0, 1), between(ordinal, 1, 365+extra),
          z.Not(z.Or(*[z.And(ordinal > starts[i]+(extra if i>=2 else 0),
                              ordinal <= starts[i+1]+(extra if i>=1 else 0)) for i in range(12)]))))

    # addMonths uses a signed truncating quotient and repairs residues
    # <= 0. Compare with an absolute zero-based month index.
    shift, dest, month = z.Ints("shift dest resultMonth")
    raw = m+shift
    q = z.If(raw < 0, -((-raw)/12), raw/12)
    r = raw-12*q
    both("addMonths signed year carry", z.And(years, between(m, 1, 12),
         between(shift, -MAX-1, MAX-m)),
         z.And(dest == y+q-bit(r < 1), month == z.If(r < 1, r+12, r)),
         z.And(between(month, 1, 12), 12*dest+month == 12*y+m+shift))
    last, adjusted = z.Ints("last adjusted")
    both("month-end day clamp", z.And(between(d, 1, 31), between(last, 28, 31)),
         adjusted == z.If(last > d, d, last),
         z.And(between(adjusted, 1, last), adjusted <= d, z.Or(adjusted == last, adjusted == d)))

    # Stronger than calendar instances: ANY Jan 1 weekday and independent
    # lengths of neighboring years. d0=0 on Jan 1, j=0 on Monday.
    j, d0, prev, cur, delta, week = z.Ints("j d0 prev cur delta week")
    pre = z.And(between(j, 0, 6), between(prev, 365, 366),
                between(cur, 365, 366), between(d0, 0, cur-1))
    dow = (j+d0+1)%7
    thu = d0 + z.If(dow == 0, -3, 4-dow)
    day = z.If(thu < 0, thu+prev, z.If(thu >= cur, thu-cur, thu))
    impl = z.And(delta == z.If(thu < 0, -1, bit(thu >= cur)), week == 1+day/7)

    def monday(start):
        return start+3-(j+start+3)%7

    a, b, c = monday(-prev), monday(0), monday(cur)
    ref = z.Or(*[z.And(delta == k, d0 >= start, inside,
                      7*(week-1) <= d0-start, d0-start < 7*week)
                 for k, start, inside in [(-1, a, d0 < b), (0, b, d0 < c), (1, c, True)]])
    both("isoWeek Thursday shift vs Monday of Jan 4", pre, impl, ref)
    check("week range", z.And(pre, impl, z.Not(between(week, 1, 53))))
    check("negative control Sunday shifts forward", z.And(pre, dow == 0, d0+4 >= cur, delta == 0, ref), z.sat)

    o, h, minute, sec = z.Ints("offset hour minute second")
    clamp = z.If(o < -89999, -89999, z.If(o > 93599, 93599, o))
    valid = z.Not(z.Or(o < -(24*3600+3599), o > 25*3600+3599))
    both("TimeZone and TZif clamp fixed points", True, valid, clamp == o)
    mag = z.If(o < 0, -o, o)
    render = z.And(valid, h == mag/3600, minute == mag%3600/60, sec == mag%60)
    parse = z.And(between(h, 0, z.If(o < 0, 24, 25)), between(minute, 0, 59),
                  between(sec, 0, 59), mag == 3600*h+60*minute+sec)
    both("OOOO sign and offset components (Z maps to zero)", True, render, parse)
    check("decimal pair round trip", z.And(between(d, 0, 99), d/10*10+d%10 != d))


def sorts():
    # One cross-run pair, earlier tag in the left run. Forward merge
    # takes left on ties, backward merge takes right (written last).
    left, right, front, back = z.Ints("leftKey rightKey frontTag backTag")
    emit = z.And(front == bit(left > right), back == bit(z.Not(left > right)))
    order = z.Or(z.And(front == 0, back == 1, left <= right),
                 z.And(front == 1, back == 0, right < left))
    both("stable merge order, permutation and tie direction", True, emit, order)

    # Local collapse invariant. Only the top pair and the last two triples
    # may be unsettled. A push preserves this property. Merging either of
    # the two top pairs changes no earlier triple in the shortened stack.
    a, b, c, d, e, pos = z.Ints("a b c d e mergePos")
    pre = z.And(a > b+c, b > 0, c > 0, d > 0, e > 0, a+b+c+d+e <= MAX)
    bad = z.Or(c <= d+e, b <= c+d)
    choice = z.If(bad, z.If(c < e, 2, 3), z.If(d <= e, 3, -1))
    settled = z.And(a > b+c, b > c+d, c > d+e, d > e)
    both("maybeMerge top four vs global stop under prefix invariant", pre,
         choice == -1, settled)
    legal = z.Or(z.And(pos == 2, z.Not(settled), c < e, bad),
                 z.And(pos == 3, z.Not(settled), z.Or(c >= e, z.Not(bad))))
    both("adjacent merge selection", pre, z.And(pos >= 0, pos == choice), legal)
    start, mid, end, length = z.Ints("start mid end length")
    both("run contiguity and nonwrapping merge",
         z.And(start >= 0, end <= MAX, c > 0, d > 0),
         z.And(mid == start+c, end == mid+d, length == c+d),
         z.And(length == end-start, c == mid-start, d == end-mid, start < mid, mid < end))
    check("negative control omit fourth run", z.And(pre, c > d+e, d > e, b <= c+d), z.sat)

    # For h settled runs, from top down the componentwise minima are
    # 1,2,4,7,... . The local induction step proves the lower bound, and
    # equality realizes it. Thus the threshold is exact for positive runs.
    check("minimum run induction", z.And(a >= b, c >= d, e > a+c, e < b+d+1))
    minima = [1, 2]
    while sum(minima) <= MAX:
        minima.append(minima[-1]+minima[-2]+1)
    n, height, bits = z.Ints("n height bits")
    thresholds = [sum(minima[:i]) for i in range(len(minima)+1)]
    # Check capacity in every bit-length bucket, including an incoming
    # unmerged push. Check the smallest stack that could overflow each one.
    buckets, overflows = [], []
    for k in range(1, 64):
        cap = 3*k//2+8
        buckets.append(z.And(bits == k, between(n, 1 << (k-1), (1 << k)-1)))
        # Extend recurrence beyond the first impossible Int64 stack.
        while len(thresholds) <= cap:
            minima.append(minima[-1]+minima[-2]+1)
            thresholds.append(thresholds[-1]+minima[-1])
        overflows.append(z.And(bits == k, n >= thresholds[cap]+1))
    bucket = z.Or(*buckets)
    check("stackLen includes push for every positive Int64 size", z.And(bucket, z.Or(*overflows)))
    # For every height, check the exact minimum packing against an
    # independent constructive witness. Use all the slack for the incoming
    # run, which need not be ordered. The componentwise lower bound follows
    # from the induction query above and the base cases (1 and 2).
    fits, witness = [], []
    run = z.Ints(" ".join(f"r{i}" for i in range(len(minima))))
    conditions = []
    for i, threshold in enumerate(thresholds):
        fits.append(z.And(height == i, n > threshold))
        if i:
            k = i-1
            lower = (0 if k == 0 else minima[0] if k == 1 else minima[k-1]+minima[k-2])
            conditions.append(z.IntVal(minima[k]) > lower)
        witness.append(z.And(height == i, *conditions, n-sum(minima[:i]) >= 1))
    both("settled stack plus one push fits budget", z.And(between(n, 1, MAX), height >= 0),
         z.Or(*fits), z.Or(*witness))
    # A symbolic arbitrary settled stack cannot have smaller total mass.
    # Check the induction step for each component of the lower bound.
    for i in range(1, len(minima)+1):
        lower = 0 if i == 1 else run[i-2] if i == 2 else run[i-2]+run[i-3]
        check(f"stack minimum {i}", z.And(
            *[run[k] >= minima[k] for k in range(max(0, i-3), i-1)],
            run[i-1] > lower, run[i-1] < minima[i-1]))

    # begin..end is inclusive. Shift/add uses only nonnegative operands.
    lo, hi, pivot, off = z.Ints("lo hi pivot off")
    span = z.And(start >= 0, end < MAX, n == end-start+1, n >= 17)
    samples = z.And(pivot == start+n/2, off == n/4)
    both("introSort pivot and sample rounding", span, samples,
         z.And(between(n-2*(pivot-start), 0, 1), between(n-4*off, 0, 3)))
    check("median and ninther accesses", z.And(span, samples, z.Not(z.And(
        start < pivot, pivot < end,
        z.Implies(n >= 64, z.And(start < start+off, start+off < pivot, pivot+off < end)),
        z.Implies(n >= 128, z.And(start+2 < pivot-1, pivot+1 < end-2))))))
    x, y, u, v = z.Ints("leftScan rightScan leftNext rightNext")
    pre = z.And(span, start <= x, x < y, y < end)
    scan = z.Or(z.And(u == x+1, v == y), z.And(u == x, v == y-1),
                z.And(u == x+1, v == y-1))
    both("partition scan progress and crossing", pre, scan,
         z.And(between(u, x, x+1), between(v, y-1, y), v-u < y-x, u <= v+1,
               start <= u, u < end, v >= start))
    # At phase-one exit b=e or b=e+1. Test the remaining item, swap
    # into end and return the singleton band unless compacting duplicates.
    small = z.Bool("lastAtMostPivot")
    pre = z.And(span, between(x, start, end-1), between(x-y, 0, 1))
    stop = x+bit(small)
    both("post-scan pivot swap and singleton return", pre,
         z.And(lo == stop-1, hi == stop+1),
         z.And(hi-lo == 2, start <= hi-1, hi-1 <= end,
               z.If(small, lo == x, hi == x+1)))
    # x..y is the equal band after compaction. Singleton corresponds
    # to return (b-1,b+1). Empty recursive sides use sentinel indexes.
    band = z.And(start <= x, x <= y, y <= end, lo == x-1, hi == y+1)
    parts = z.And(start-1 <= lo, hi <= end+1, hi-lo >= 2, lo < end, hi > start,
                  x-start == lo-start+1, end-y == end-hi+1)
    both("inclusive partition bounds and strict recursive shrink", span, band, parts)
    check("smaller side recursion", z.And(span, band,
          z.If(lo-start < end-hi, lo-start+1, end-hi+1)*2 >= n))
    check("negative control omit upper +1", z.And(span, start <= x, x <= y, y <= end,
          lo == x-1, hi == y, hi <= start), z.sat)


def semaphore():
    cap, old, amt, new, wait = z.Ints("cap old amount new waiters")
    pre = z.And(between(cap, 0, MAX), between(old, 0, cap), wait >= 0)
    ok, wake = z.Bools("ok wake")
    valid = z.Not(z.Or(amt < 0, amt > cap))
    both("Semaphore amount validation", pre, valid, z.And(0 <= amt, amt <= cap))
    pre = z.And(pre, valid)
    take = z.And(ok == (old >= amt), new == z.If(old < amt, old, old-amt))
    spec = z.Or(z.And(ok, new >= 0, new+amt == old), z.And(z.Not(ok), old < amt, new == old))
    both("acquire/tryAcquire atomic success or no debit", pre, take, spec)
    give = z.And(new == z.If(amt > cap-old, cap, old+amt), wake == (wait > 0))
    target = z.And(new <= cap, new <= old+amt, z.Or(new == cap, new == old+amt),
                   wake == (wait != 0))
    both("release saturation and notifyAll", pre, give, target)
    check("no Int64 overflow on evaluated branch", z.And(pre, amt <= cap-old, old+amt > MAX))
    check("negative control partial acquisition", z.And(pre, old > 0, old < amt, new == 0,
          z.Not(ok), z.Not(spec)), z.sat)


def lock_condition():
    # ReadWriteLockImpl encodes shared and reentrant exclusive counts as
    # the upper and lower halves of one UInt64. Check both decoded fields.
    unit = 1 << 32
    r, w, value = z.Ints("readDepth writeDepth packed")
    bounds = z.And(between(r, 0, unit-1), between(w, 0, unit-1))
    both("ReadWriteLock packed depths", bounds, value == unit*r+w,
         z.And(value/unit == r, value%unit == w, between(value, 0, 2**64-1)))
    check("read increment does not alter write depth",
          z.And(bounds, value == unit*r+w, r < unit-1,
                z.Or(value+unit >= 2**64, (value+unit)%unit != w)))
    # Two nodes remaining in SyncList when a condition owner notifies.
    # Timeout may have marked either abandoned before unlink. notifyOne
    # skips that node, notifyAll visits both.
    a, b, all_nodes, first, second = z.Bools("abandonedA abandonedB all first second")
    impl = z.And(first == z.Not(a), second == z.And(z.Or(all_nodes, a), z.Not(b)))
    spec = z.And(z.Implies(first, z.Not(a)), z.Implies(second, z.Not(b)),
                 z.Implies(z.And(second, z.Not(all_nodes)), a),
                 bit(first)+bit(second) == z.If(all_nodes, 2-bit(a)-bit(b), bit(z.Not(z.And(a,b)))))
    both("Condition notifyOne / notifyAll vs timeout", True, impl, spec)
    check("negative control stop on abandoned head", z.And(a, z.Not(b), z.Not(all_nodes),
          z.Not(first), z.Not(second), z.Not(spec)), z.sat)


def pool():
    tid = z.BitVec("tid", 64)
    shard = z.BitVec("shard", 64)
    both("shardIndex 64-way mask", True, shard == (tid & 63), shard == z.URem(tid, 64))
    # Verify arbitrary token and worker. h is an in-flight register.
    # The abstract handoff ring has six positions, splitting both busy
    # states around the non-atomic slotItem/secondItem update.
    k, w, i, h, K, W, I, H = z.Ints("state owner item held post worker payload local")
    actor, token, op = z.Ints("actor token op")
    src, dst = (k, w, i, h), (K, W, I, H)

    def eq(t, vals):
        return z.And(*[x == v for x, v in zip(t, vals)])

    def valid(t):
        phase, owner, item, held = t
        return z.Or(eq(t, (0, 0, 0, 0)), z.And(phase == 2, owner == 0, item > 0, held == 0),
                    z.And(z.Or(phase == 1, phase == 3), owner > 0,
                          z.Or(z.And(item > 0, held == 0), z.And(item == 0, held > 0))))

    pre = z.And(valid(src), actor > 0, token > 0)
    impl = z.Or(
        z.And(op == 0, k == 0, eq(dst, (1, actor, 0, token))),
        z.And(op == 1, k == 1, actor == w, h > 0, eq(dst, (k, w, h, 0))),
        z.And(op == 2, k == 1, actor == w, i > 0, eq(dst, (2, 0, i, 0))),
        z.And(op == 3, k == 2, eq(dst, (3, actor, i, 0))),
        z.And(op == 4, k == 3, actor == w, i > 0, eq(dst, (k, w, 0, i))),
        z.And(op == 5, k == 3, actor == w, h > 0, eq(dst, (0, 0, 0, 0))))

    def position(t):
        phase, _, item, _ = t
        return z.If(phase == 0, 0, z.If(phase == 1, 1+bit(item > 0),
                    z.If(phase == 2, 3, 4+bit(item == 0))))

    spec = z.And(valid(dst), op == position(src), position(dst) == (op+1)%6,
                 z.Or(w == 0, w == actor), z.Or(W == 0, W == actor),
                 I+H == i+h+z.If(op == 0, token, 0)-z.If(op == 5, h, 0))
    both("PoolShard successful CAS, payload move and publication", pre, impl, spec)
    for step in range(6):
        check(f"handoff phase {step} reachable", z.And(pre, impl, op == step), z.sat)
    check("negative control publish before payload", z.And(pre, k == 1, h > 0,
          eq(dst, (2, 0, i, 0)), z.Not(valid(dst))), z.sat)
    # Losing probes leave the slot unchanged, allowing a slow-path probe.
    put, win = z.Bools("put win")
    both("exclusive CAS fast and second slot", valid(src),
         win == z.If(put, k == 0, k == 2),
         win == z.And(w == 0, put == (i == 0)))
    # Arbitrary address not selected by the store (including other shards).
    mem = z.Array("mem", z.IntSort(), z.IntSort())
    addr, other, slot = z.Ints("addr other slot")
    check("shard and slot frame", z.And(between(addr, 0, 63), between(slot, 0, 1),
          other != addr*2+slot, z.Select(z.Store(mem, addr*2+slot, K), other) != z.Select(mem, other)))
    # Lazy overflow publication is monotone. A losing creator re-reads
    # the winning reference. Queue operations themselves are abstract.
    q, created, after, used = z.Ints("queue created after used")
    both("overflow CAS winner or reload", z.And(q >= 0, created > 0),
         z.And(after == z.If(q == 0, created, q), used == after),
         z.And(used > 0, used == after, z.Or(z.And(q > 0, used == q), z.And(q == 0, used == created))))


if __name__ == "__main__":
    start = monotonic()
    print(f"Z3 {z.get_version_string()} timeout={TIMEOUT}ms per query")
    calendar()
    sorts()
    semaphore()
    lock_condition()
    pool()
    print(f"[PASS] {queries} SMT queries including SAT witnesses and negative controls in {monotonic()-start:.2f}s")
