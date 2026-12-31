#!/usr/bin/env python3
"""Quantifier-free induction obligations for the stdlib algorithms.

For each base the induction is on the magnitude (format then parse), or
canonical digit length (parse then format). The quotient/prefix is smaller.
For a nonempty canonical prefix its value is positive, so the final digit is
actually emitted. Zero has the single spelling '0'. Alternate case, separators,
explicit +, leading zeroes and negative zero are outside the bijection.
"""
import z3 as z

TIMEOUT = 15000
WIDTHS = (8, 16, 32, 64)
U64 = 2**64 - 1


class Checks:
    def __init__(self):
        self.solver = z.Solver()
        self.solver.set(timeout=TIMEOUT)
        self.proved = self.controls = 0

    def query(self, name, formula, expected):
        self.solver.push()
        self.solver.add(formula)
        result = self.solver.check()
        if result != expected:
            detail = (self.solver.model() if result == z.sat else
                      self.solver.reason_unknown() if result == z.unknown else "unsat")
            raise AssertionError(f"{name}: expected {expected}, got {result} {detail}")
        self.solver.pop()

    def prove(self, name, premise, claim):
        self.query(name, z.And(premise, z.Not(claim)), z.unsat)
        self.proved += 1

    def control(self, name, counterexample):
        self.query(name, counterexample, z.sat)
        self.controls += 1


def alphabet(c):
    # @OverflowWrapping Byte subtractions, including bytes below '0'.
    b = z.BitVec("ascii", 8)
    d = z.BitVec("digit8", 8)
    def decode(x):
        low = (x | 32) - 97
        return z.If(z.ULE(x - 48, 9), x - 48, z.If(z.ULE(low, 25), low + 10, 100))
    encoded = z.If(z.ULT(d, 10), d + 48, d + 87)
    c.prove("digit inverse", z.ULT(d, 36), decode(encoded) == d)
    spec = z.If(z.And(z.UGE(b,48), z.ULE(b,57)), b-48,
                z.If(z.And(z.UGE(b,65), z.ULE(b,90)), b-55,
                     z.If(z.And(z.UGE(b,97), z.ULE(b,122)), b-87, 100)))
    c.prove("decode all 256 bytes", True, decode(b) == spec)

    word = z.BitVec("eight", 64)
    lanes = [z.Extract(8*i+7, 8*i, word) for i in range(8)]
    valid = z.And(*[z.And(z.UGE(x, 48), z.ULE(x, 57)) for x in lanes])
    digits = word - 0x3030303030303030
    packed_ok = ((digits | (word + 0x4646464646464646)) & 0x8080808080808080) == 0
    c.prove("eightDigits lane validation", True, packed_ok == valid)
    for shift in range(1, 6):
        mask = (1 << shift) - 1
        c.prove(f"shift/mask {shift}", True,
                z.And(z.LShR(word, shift) == z.UDiv(word, mask+1),
                      (word & mask) == z.URem(word, mask+1)))


def integers(c):
    x, n, a, d, limit = z.Ints("x n prefix digit limit")
    for width in WIDTHS:
        modulus = 1 << width
        half = modulus // 2
        for signed in (True, False):
            lo, hi = (-half, half-1) if signed else (0, modulus-1)
            label = ("Int" if signed else "UInt") + str(width)
            neg = x < 0
            # Wrapping negation followed by UInt64 conversion, including Int64.Min.
            mag = z.If(neg, (-x) % (1 << 64), x)
            bound = z.If(neg, -lo, hi)
            raw = z.If(neg, -mag, mag) % modulus
            result = z.If(raw >= half, raw-modulus, raw) if signed else raw
            c.prove(label+" sign roundtrip", z.And(lo <= x, x <= hi),
                    z.And(mag >= 0, mag <= bound, bound <= U64,
                          result == x, neg == (result < 0)))
            for negative in ((False, True) if signed else (False,)):
                maximum = -lo if negative else hi
                value = -n if negative else n
                # Reverse direction on canonical spellings: no negative zero.
                encoded = value % modulus
                parsed = z.If(encoded >= half, encoded-modulus, encoded) if signed else encoded
                c.prove(label+" restore sign and magnitude",
                        z.And(n >= int(negative), n <= maximum),
                        z.And((parsed < 0) == negative, z.If(parsed < 0, -parsed, parsed) == n))
                c.prove(label+" exact range", n >= 0,
                        (n <= maximum) == z.And(value >= lo, value <= hi))

                # Instantiate the guard with every source width, sign and radix.
                for base in range(2, 37):
                    cutoff = maximum // base
                    allow = z.And(a <= cutoff, maximum - a*base >= d)
                    c.prove(f"{label} negative={negative} radix={base}",
                            z.And(0 <= a, a <= maximum, 0 <= d, d < base),
                            allow == (a*base+d <= maximum))

    # A symbolic limit covers all 12 sign-dependent bounds above in EVERY base.
    # The two source checks happen before the respective machine operations.
    for r in range(2, 37):
        tag = f"base {r}"
        q, rem = n / r, n - (n / r)*r
        valid = z.And(0 <= limit, limit <= U64, 0 <= n, n <= limit)
        c.prove(tag+" format -> parse induction", valid,
                z.And(q >= 0, rem >= 0, rem < r,
                      z.Implies(n >= r, z.And(0 < q, q < n)),
                      z.Implies(n < r, z.And(q == 0, rem == n)),
                      q <= limit/r, limit-q*r >= rem, q*r + rem == n))
        appended = a*r + d
        before = z.And(0 <= limit, limit <= U64, 0 <= a, a <= limit,
                       0 <= d, d < r)
        mul_ok = a <= limit/r
        guard = z.And(mul_ok, limit-a*r >= d)
        c.prove(tag+" multiply and add overflow", before,
                z.And(mul_ok == (a*r <= limit), guard == (appended <= limit),
                      z.Implies(mul_ok, z.And(a*r <= U64, limit-a*r >= 0)),
                      z.Implies(guard, appended <= U64)))
        c.prove(tag+" parse -> format induction", z.And(before, guard),
                z.And(appended / r == a, appended % r == d,
                      (appended < r) == (a == 0),
                      z.Implies(a > 0, appended > a)))
        if r & (r-1):
            c.prove(tag+" 44-byte buffer including sign", valid, n < r**43)
        else:
            bits = z.Int("bits")
            shift = r.bit_length()-1
            count = (bits+shift-1)/shift
            c.prove(tag+" bit length ceiling", z.And(bits >= 1, bits <= 64),
                    z.And((count-1)*shift < bits, bits <= count*shift, count <= 64))
    # Decimal writeDigits64 emits base-10^8 chunks in two four-digit halves.
    block = n % 100000000
    c.prove("decimal group decomposition", z.And(n >= 0, n <= U64),
            z.And(n == (n/100000000)*100000000 + (block/10000)*10000 + block%10000,
                  block/10000 < 10000, block%10000 < 10000,
                  z.Implies(n >= 100000000, n/100000000 < n)))
    c.prove("19 decimal digits fit", z.And(n >= 0, n < 10**19), n <= U64)
    c.control("omit final digit guard", z.And(a >= 0, a <= 127 // 10,
                                              d >= 0, d < 10, a*10+d > 127))


def reflection(c):
    mask = z.BitVec("mask", 32)
    supported, owner, subtype, null, cls_abs, setter = z.Bools(
        "supported owner subtype null cls_abs setter")
    abstract = (mask & 512) != 0
    public = z.Or((mask & 8) != 0, (mask & 1024) != 0)
    # Package enumeration only. apply() itself has no such visibility predicate.
    listed = z.If(z.Not(supported), False, z.If(z.Not(public), False, True))
    c.prove("public or sealed package type", True,
            listed == z.And(supported, (mask & 1032) != 0))
    write = z.If(mask & 16 != 0, False, z.If(owner, subtype, False))
    c.prove("instance variable write", True,
            write == z.And(z.Extract(4,4,mask) == 0, owner, subtype))
    # Setter availability is independent of a backing field's final bit.
    delegated = z.Bool("setterApplySucceeded")
    c.prove("instance property setter", True,
            z.If(abstract, False, z.If(setter, delegated, False)) ==
            z.And(z.Not(abstract), setter, delegated))
    # checkArgsSizeAndType scans left to right. An arbitrary first mismatch
    # is enough to characterize the result for any finite number of args.
    i, bad = z.Ints("checked firstMismatch")
    size = z.Int("parameterCount")
    scanning = z.And(i >= 0, i < size, bad >= i, bad <= size)
    c.prove("argument scan advances only past a compatible slot", scanning,
            z.Implies(i != bad, z.And(i+1 <= bad, size-i-1 < size-i)))
    c.prove("argument scan exit", z.And(i == size, bad >= i, bad <= size), bad == size)
    argc, arity, actual_g, formal_g = z.Ints("argc arity actual_g formal_g")
    generic, native_ok = z.Bools("generic native_ok")
    domain = z.And(argc >= 0, arity >= 0, actual_g >= 0, formal_g >= 0,
                   z.Implies(z.Not(generic), actual_g == 0))
    # subtype summarizes the conjunction over all actual arguments. The
    # generic path delegates this test to checkMethodActualArgs instead.
    args = z.If(generic,
                z.If(z.Or(formal_g == 0, actual_g != formal_g, argc != arity),
                     False, native_ok),
                z.If(z.Or(formal_g > 0, argc != arity), False, subtype))
    signature = z.And(argc == arity, actual_g == formal_g, generic == (formal_g > 0),
                      z.If(generic, native_ok, subtype))
    for kind, reject, require in [
        ("instance", z.Or(z.And(abstract, null), z.Not(owner)),
         z.And(owner, z.Or(z.Not(abstract), z.Not(null)))),
        ("static", z.Or(null, z.Not(owner)), z.And(owner, z.Not(null))),
        ("global", False, True),
        ("constructor", z.Or(abstract, cls_abs, null, generic),
         z.And(z.Not(abstract), z.Not(cls_abs), z.Not(null), z.Not(generic)))]:
        invoke = z.If(reject, False, args)
        c.prove(kind+" access & arity", domain, invoke == z.And(require, signature))
        c.control(kind+" reachable", z.And(domain, invoke))
    c.control("ignore arity", z.And(domain, owner, subtype, argc != arity,
                                     formal_g == 0, z.Not(generic), z.Not(args)))
    c.control("ignore immutable", z.And(owner, subtype, (mask & 16) != 0, z.Not(write)))


def timers(c):
    count, runs, credits, frozen = z.Ints("count runs credits frozen")
    live, cancel, worker, some = z.Bools("live cancel worker some")
    # Induction over cancel, worker admission, or neither. credits counts
    # successful CAS operations for one timer, not scheduler.cancelCount.
    inv = z.And(count > 0, count < 2**63, runs >= 0, runs <= count,
                credits == z.If(live, 0, 1), z.Or(live, frozen == runs))
    pre = z.And(inv, z.Not(z.And(cancel,worker)), z.Implies(worker, runs < count))
    won = z.And(live, cancel)
    enabled = z.And(live, z.Not(won))
    committed = z.And(worker, live)
    after = runs + z.If(committed, 1, 0)
    saved = z.If(won, runs, frozen)
    c.prove("CAS idempotence, freeze and run bound", pre,
            z.And(credits + z.If(won,1,0) == z.If(enabled,0,1),
                  z.Or(enabled, saved == after), after >= 0, after <= count,
                  z.Implies(z.Not(live), z.Not(committed))))
    # tickTimes starts at 1 and is evaluated after each callback.
    task = z.And(inv, runs >= 1)
    again = z.If(runs >= count, False, some)
    c.prove("repeatTimes/once", task,
            z.And(z.Implies(again, z.And(runs+1 <= count, runs+1 < 2**63)),
                  z.Implies(z.Or(count == 1, runs == count, z.Not(some)), z.Not(again)),
                  z.Implies(z.And(runs < count, some), again)))
    # Complementary induction connects worker eligibility to tickTimes.
    # WAIT covers queue/worker. RELOAD covers the enabled checks and add.
    # The counter is initialized before the first admission and incremented
    # by tickTimes only after the callback. DONE carries no further permit.
    WAIT, RUN, RELOAD, DONE = range(4)
    phase, cnt = z.Ints("phase tickCounter")
    def permitted(p, k, done):
        return z.And(0 <= done, done <= count, 1 <= k, k <= count,
                     z.Or(z.And(z.Or(p == WAIT, p == RELOAD), k == done+1),
                          z.And(p == RUN, k == done), p == DONE))
    c.prove("initial tick permit", count > 0, permitted(WAIT, 1, 0))
    reachable = z.And(inv, permitted(phase, cnt, runs))
    resume = z.And(cnt < count, some)
    step_phase = z.If(phase == WAIT, z.If(live, RUN, DONE),
                 z.If(phase == RUN, z.If(resume, RELOAD, DONE),
                 z.If(z.And(phase == RELOAD, live), WAIT, DONE)))
    next_cnt = z.If(z.And(phase == RUN, cnt < count), cnt+1, cnt)
    next_runs = z.If(z.And(phase == WAIT, live), runs+1, runs)
    c.prove("worker permit preserved through repeat and reload", reachable,
            z.And(permitted(step_phase, next_cnt, next_runs),
                  z.Implies(phase == WAIT, runs < count),
                  z.Implies(z.Not(live), next_runs == runs),
                  z.Implies(z.And(phase == RUN, runs == count), step_phase == DONE)))
    first, second, add, execute = z.Bools("first second add execute")
    ordered = z.And(z.Implies(first, live), z.Implies(second, first),
                    z.Implies(add, second), z.Implies(execute, add))
    queued = z.And(again, first, second, add)
    c.prove("reload and worker recheck", z.And(task, ordered),
            z.Implies(z.And(queued,execute), z.And(live, runs < count, some)))
    now, last, step, end, tick = z.Ints("now last step end tick")
    delay = z.If(last+step >= now, last+step-now, 0)
    c.prove("Burst nonnegative catchup", step > 0,
            z.And(delay >= 0, now+delay >= last+step,
                  z.Or(delay == 0, now+delay == last+step)))
    c.prove("Delay and after clamp", True,
            z.And(now + z.If(step > 0, step, 0) >= now,
                  z.Implies(step > 0, now + step > now)))
    c.prove("Skip loop ranking", z.And(step > 0, tick < now),
            z.And(now-tick > 0, now-(tick+step) < now-tick))
    c.prove("Skip loop exit bracket", z.And(step > 0, tick < now, tick+step >= now),
            z.And(tick < now, now-tick <= step))
    c.prove("repeatDuring sampled deadline", step >= 0,
            z.If(now > end, False, z.Not(now+step > end)) == (step <= end-now))
    c.control("commit disabled worker", z.And(pre, worker, z.Not(live), runs+1 > frozen))
    c.control("replace >= by >", z.And(task, runs == count, runs+1 > count))


def main():
    c = Checks()
    for group in (alphabet, integers, reflection, timers):
        before = c.proved
        group(c)
        print(f"[SMT] {group.__name__}: {c.proved-before} UNSAT")
    print(f"[PASS] Z3 {z.get_version_string()} timeout={TIMEOUT} ms, {c.proved} proofs, "
          f"{c.controls} SAT controls/witnesses, 8 integer types x radices 2..36")


if __name__ == "__main__":
    main()
