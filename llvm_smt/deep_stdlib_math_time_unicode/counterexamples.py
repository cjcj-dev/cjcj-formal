#!/usr/bin/env python3
"""Replay source boundary cases separately from the fixed/neg evidence."""
from paired_smt import check_z3
import sys
sys.dont_write_bytecode = True
from core import Body, Ints, Solver, Not, between, expr, nums, sat, MIN, MAX
from calendar_vcs import T, C, day, epoch, lower, upper, ns, guard
from containers import Q, A, S


def witness(site, fields, *conditions):
    solver = Solver()
    solver.set(timeout=5000)
    solver.add(*conditions)
    status = check_z3(solver)
    if status != sat:
        raise RuntimeError((site, status, solver.reason_unknown()))
    model = solver.model()
    print(site, "SAT", *(f"{key}={model.eval(value)}" for key, value in fields.items()))


def dates():
    Body('time/timezone', 191).need('second < MIN_OFFSET || second > MAX_OFFSET',
                                   'this.cache = (Int64.Min, Int64.Max, localTimes[0])')
    Body(T, 'DateTime.ofUnchecked').need('return DateTime(secSinceAD1 - offset, UInt32(nanosecond), timeZone)')
    Body(T, 'checkResultYear').need('seconds >= SECS_OF_MAX_TO_AD1 || seconds < SECS_OF_MIN_TO_AD1')
    raw_guard = Body(T, 'isSumOverflow').code.removeprefix('return ')
    def overflow(a, b):
        code = raw_guard.replace('Int64.Min', 'MIN_INT64').replace('Int64.Max', 'MAX_INT64')
        return expr(code, left=a, right=b, **C)

    sec, off, n, u, v = Ints('sec offset n nanos rhs_nanos')
    valid = (between(off, C['MIN_OFFSET'], C['MAX_OFFSET']), between(sec+off, lower, upper-1),
             between(sec, MIN, MAX), between(n, MIN, MAX))
    fields = dict(sec=sec, offset=off, n=n)

    Body(T, 826).need('checkSecAdd(d.sec, r.sec) var sec = d.sec + r.sec',
                      'if (ns >= NS_PER_SEC) { sec += 1 ns -= NS_PER_SEC }')
    rejected = expr(guard(Body(T, 'checkSecAdd')), left=sec, right=n, **C)
    local = sec+n+1+off
    witness('DateTime.+', dict(**fields, ns=u, rhs_ns=v, raw=sec+n, normalized_local=local),
            *valid, sec+off == lower, off == C['MAX_OFFSET'], u == 1, n == -1, v == ns-1,
            rejected, u+v >= ns, between(local, lower, upper-1), u+v-ns == 0)

    Body(T, 'DateTime.addSeconds').need('if (isSumOverflow(d.sec, n))', 'let seconds = d.sec + n',
                                       'lookup(seconds - SECS_OF_UNIX_TO_AD1)', 'checkResultYear(seconds + offset)')
    unix = sec+n-epoch
    witness('DateTime.addSeconds lookup', dict(**fields, unix=unix),
            *valid, sec == 0, off == 0, n == MIN, Not(overflow(sec,n)), unix < MIN)
    witness('DateTime.addSeconds local', dict(**fields, local=sec+n+off),
            *valid, sec == 0, off == 1, n == MAX, Not(overflow(sec,n)),
            between(unix, MIN, MAX-1), sec+n+off > MAX)

    Body(T, 'DateTime.addDays').need('checkMul(SECS_PER_DAY, n)', 'var seconds = n * SECS_PER_DAY',
                                    'isSumOverflow(offset, seconds) || isSumOverflow(d.sec, seconds + offset)',
                                    'seconds = d.sec + seconds + offset')
    Body(T, 'checkMul').need('right > Int64.Max / left', 'right < Int64.Min / left')
    delta = n*day
    witness('DateTime.addDays', dict(**fields, delta=delta, intermediate=sec+delta, local=sec+delta+off),
            *valid, off == -1, n == MAX//day, between(delta, MIN, MAX),
            Not(overflow(off,delta)), Not(overflow(sec,delta+off)), sec+delta > MAX)


def sizes():
    cap, size, extra = Ints('capacity size additional')
    body = Body(Q, 'ArrayDeque.reserve')
    k, inc = nums(body.need('if (additional <= free) { return }'),
                  r'free = _data.size - size - (\d+).*?grow\(size \+ additional \+ (\d+)')
    witness('ArrayDeque.reserve', dict(cap=cap, size=size, additional=extra, required=size+extra+inc),
            cap == 8, size == 0, extra == MAX, extra > cap-size-k, size+extra+inc > MAX)
    shift, = nums(Body(Q, 'ArrayDeque.grow').code, r'oldCapacity \+ \(oldCapacity >> (\d+)\)')
    grown = cap+cap/(1<<shift)
    witness('ArrayDeque.grow (abstract)', dict(cap=cap, minimum=cap+1, grown=grown),
            cap == 6148914691236517206, cap+1 <= MAX, grown > MAX)
    Body(Q, 'ArrayDeque.addFirst').need('grow(_data.size + 1, full: true)')
    Body(Q, 'ArrayDeque.addLast').need('grow(capacity + 1, full: true)')
    witness('ArrayDeque full insertion (abstract)', dict(cap=cap, before=size, minimum=cap+1),
            cap == MAX, size == cap-1, cap+1 > MAX)

    for file, line in [(S,173), (S,663), (A,3514)]:
        body = Body(file, line)
        begin, end, child, parent = (('start','finish','childIndex','parentIndex')
                                     if file == A else ('begin','end','si','fi'))
        body.need(f'while ({begin} + {child} <= {end})', f'this[{begin} + {child}]',
                  f'{parent} = {child} {child} = ({parent} << 1) + 1')
    i, last = Ints('parent last')
    wrapped = (2*i+1-MIN) % (1<<64) + MIN
    witness('heapify (abstract, all three bodies)', dict(parent=i, last=last, child=wrapped),
            i == 1<<62, last == i, 2*i+1 > last, wrapped <= last, wrapped < 0)


if __name__ == '__main__':
    dates()
    sizes()
