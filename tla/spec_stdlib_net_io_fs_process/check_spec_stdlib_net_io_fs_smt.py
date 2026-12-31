#!/usr/bin/env python3
"""Inductive arithmetic and ownership obligations for SpecStdlibNetIoFs.

All Int expressions are mathematical. We check representability before
conversions and updates. Total byte counts used only by the specification
need not fit Int64. No quantifier instantiation or loop unrolling is needed.
"""
from z3 import (And, BitVecs, BitVecVal, Bool, Extract, If, Implies, Ints, Not, Or,
                Solver, ZeroExt, get_version_string, sat, unsat)

MAX = 2**63 - 1
BATCH = 2**31 - 1
TIMEOUT = 15000


def within(x, hi=MAX, lo=0):
    return And(lo <= x, x <= hi)


def smaller(x, y):
    return If(x < y, x, y)


class Checks:
    def __init__(self):
        self.proofs = self.controls = 0

    def query(self, name, formula, expected):
        solver = Solver()
        solver.set(timeout=TIMEOUT)
        solver.add(formula)
        result = solver.check()
        if result != expected:
            detail = solver.model() if result == sat else solver.reason_unknown()
            raise RuntimeError(f"{name}: expected {expected}, got {result} {detail}")
        if result == sat:
            return solver.model()

    def prove(self, name, domain, claim):
        self.query(name + " feasible", domain, sat)
        self.query(name, And(domain, Not(claim)), unsat)
        self.proofs += 1

    def both(self, name, domain, implementation, contract):
        # Require an actual accepted case in addition to feasible inputs.
        self.query(name + " accepted", And(domain, contract), sat)
        self.prove(name + " soundness", domain, Implies(implementation, contract))
        self.prove(name + " completeness", domain, Implies(contract, implementation))

    def mutant(self, name, formula):
        model = self.query(name, formula, sat)
        self.controls += 1
        return model


def sockets(ch):
    a, b, i, j, n, x, y = Ints("len1 len2 off1 off2 transferred next1 next2")
    null = Bool("null")
    for read in (False, True):
        accepted = And(Not(Or(a < 0, And(a > 0, null))), a != 0 if read else True)
        allowed = Or(And(a > 0, Not(null)), And(a == 0, not read))
        ch.both("raw " + ("read" if read else "write"), within(a, MAX, -MAX-1),
                accepted, allowed)

    # Each positive length denotes a valid stable region supplied by the
    # unsafe caller. A syscall cannot transfer beyond its submitted window.
    single = And(within(a), within(i, a), i < a)
    count = smaller(a-i, BATCH)
    ch.prove("readRaw and writeRaw slice", single,
             And(within(count, BATCH, 1), i+count <= a))
    ch.both("recv including EOF", And(single, i == 0), within(n, count),
            And(within(n, BATCH), n <= a))
    ch.prove("send retry progress", And(single, within(n, count, 1)),
             And(within(i+n, a), a-(i+n) < a-i))

    inv = And(within(a), within(b), within(i, a), within(j, b), Or(i == a, j == 0))
    active = And(inv, Or(i < a, j < b))
    u = smaller(a-i, BATCH)
    v = smaller(b-j, BATCH-u)
    left = a-i+b-j
    ch.prove("writeAll iovec[2] and signed result width", active,
             And(within(u, BATCH), within(v, BATCH), i+u <= a, j+v <= b,
                 within(u+v, BATCH, 1), u+v == smaller(left, BATCH),
                 Implies(v > 0, i+u == a)))
    ch.both("writeAll return", inv, Not(Or(i < a, j < b)), left == 0)
    # Reference relation: the next offsets describe exactly the consumed
    # prefix, independently of the split used by the submit callback.
    step = And(within(n, u+v, 1), x == i+If(n <= u, n, u),
               y == j+If(n <= u, 0, n-u))
    prefix = And(within(n, BATCH, 1), within(x, a, i), within(y, b, j),
                 Or(x == a, y == 0), x+y == i+j+n)
    ch.both("short, exact and cross-boundary send", active, step, prefix)
    ch.prove("inductive offsets and decreasing remaining bytes", And(active, step),
             And(within(x, a), within(y, b), Or(x == a, y == 0),
                 a-x+b-y >= 0, a-x+b-y < left))
    # EAGAIN keeps offsets, zero and fatal errors must not enter a retry.
    again = Bool("wouldBlock")
    ch.both("send retry", And(active, n <= u+v),
            Or(And(n < 0, again), And(n > 0, n < left)),
            And(n != 0, n != left, Or(n >= 0, again)))
    ch.mutant("second vector gets full batch", And(active, u+smaller(b-j, BATCH) > BATCH))
    ch.mutant("forgot first-vector credit", And(active, step, n > u, j+n > b))
    ch.mutant("reject legal partial writes", And(active, prefix, n < u+v))
    ch.mutant("unchecked sum of Int64 lengths", And(active, a+b > MAX))


def streams(ch):
    cap, cur, avail, size, used, p, n, delta, target = Ints(
        "capacity curPos availLen size count physical n delta target")
    base = And(within(cap, MAX, 1), within(cur, cap), within(size), within(used, size))
    rest = size-used
    valid = And(base, within(avail, cap-cur, -1))
    copy = smaller(rest, avail)
    ch.prove("input copyTo both slices and consumption", And(valid, rest > 0, avail > 0),
             And(copy > 0, cur+copy <= cap, used+copy <= size,
                 avail-copy >= 0, cur+copy+avail-copy <= cap))
    ch.prove("readByte", And(valid, avail > 0),
             And(cur < cap, within(avail-1, cap-(cur+1))))
    ch.prove("fillInBuf resets curPos", And(valid, avail == 0, within(n, cap, 1)),
             And(within(0, cap-1), within(n-1, cap-1)))
    # Isolate Euclidean division from the linear obligations.
    aligned = rest - rest % cap
    ch.prove("direct-read alignment", And(base, rest >= cap),
             And(aligned > 0, aligned <= rest, used+aligned <= size))
    ch.prove("direct-read short result", And(base, within(n, rest, 1)),
             And(used+n <= size, size-(used+n) == rest-n, rest-n < rest))
    ch.prove("output flush slice and writeByte", base,
             And(within(cur, cap), within(If(cur == cap, 0, cur), cap-1)))
    fits = And(size < cap, size <= cap-cur)
    direct = size >= cap
    dirty = If(fits, cur+size, If(direct, 0, size))
    flushed = If(fits, 0, cur)
    physical = p+flushed+If(direct, size, 0)
    out = And(base, within(p), p+cur+size <= MAX)
    ch.prove("output buffered, flush-then-buffer and bypass slices", out,
             And(Implies(fits, cur+size <= cap),
                 Implies(And(Not(fits), Not(direct)), size <= cap),
                 within(dirty, cap), within(physical), physical+dirty == p+cur+size))
    ch.both("output position after flush", out, target == physical+dirty,
            target == p+cur+size)
    ch.both("output Current after flush", And(out, within(delta, MAX, -MAX-1),
                                               within(p+cur+size+delta)),
            target == physical+dirty+delta, target == p+cur+size+delta)

    unread = If(avail > 0, avail, 0)
    logical = p-unread
    inp = And(valid, within(p), unread <= p)
    ch.both("input position incl EOF", inp, target == p-unread,
            And(within(target), target+unread == p))
    seek = And(inp, within(delta, MAX, -MAX-1))
    adjusted = delta-unread
    ch.both("Current physical adjustment and invalidation", seek,
            And(within(adjusted, MAX, -MAX-1), within(p+adjusted), target == p+adjusted),
            And(within(target), target == logical+delta))
    ch.prove("input read advances logical cursor", And(inp, within(n, unread, 1)),
             p-(avail-n) == logical+n)
    ch.prove("refill preserves logical cursor", And(inp, avail == 0, within(n, cap),
                                                      p+n <= MAX), p+n-n == logical)
    ch.prove("remainLength restores physical cursor", And(inp, within(n, MAX, p)),
             And(If(n != p, p, n) == p, n-logical == n-p+unread))
    ch.mutant("seek ignores unread bytes", And(seek, within(logical+delta),
                                               within(p+delta), p+delta != logical+delta))
    ch.mutant("append without space", And(base, size < cap, cur+size > cap))
    ch.mutant("position skips flush", And(out, p != p+cur))


def paths(ch):
    length, start, part, dst, root, hops, limit, todo = Ints(
        "length start part dst root hops limit pending")
    # newIdx cannot overtake the consumed raw prefix. When another
    # separator is needed one separator has already been consumed.
    sep = If(dst == root, 0, 1)
    norm = And(within(length), within(root, dst), within(start, length),
               within(dst, start), dst+sep <= start, within(part, length-start, 1))
    ch.prove("normalizePart source and destination", norm,
             And(start+part <= length, dst+sep+part <= start+part,
                 Implies(part == 2, dst+sep+1 < length)))
    walk = And(within(limit), within(hops, limit), todo > 0)
    ch.both("resolver follows link", walk, hops < limit, hops+1 <= limit)
    ch.prove("bounded expansion rank (targets up to two components)",
             And(walk, hops < limit), 3*(limit-hops-1)+todo+1 < 3*(limit-hops)+todo)
    ch.prove("readlink terminator", within(length, 4096), length < 4096+1)
    # Linux realpath success returns a nonempty NUL-terminated path in
    # PATH_MAX bytes. Cangjie itself only checks for a positive length.
    ch.prove("canonicalizePath slice", And(length > 0, length+1 <= 4096),
             within(length, 4096))
    ch.mutant("off by one hop", And(walk, hops <= limit, hops+1 > limit))


def processes(ch):
    # Descriptor identities for a single launch, independent of OS fd numbers.
    # Bits 0..2 are read ends, 3..5 write ends, 6/7 the exec-error pipe.
    # Borrowed descriptors are outside these banks. Every acquired end is
    # closed successfully when requested. No other code closes these ends.
    mask, live, released, old, acquired = BitVecs("pipes live released old acquired", 3)
    zero = BitVecVal(0, 3)
    made = ZeroExt(5, acquired)
    pairs = made | (made << 3)
    error_open = Bool("error_pipe_open")
    allocated = pairs | If(error_open, BitVecVal(192, 8), BitVecVal(0, 8))
    partial = And((acquired & ~mask) == zero, Implies(error_open, acquired == mask))
    rollback = allocated
    for index in range(3):
        ends = (1 << index) | (8 << index)
        rollback = If(acquired & (1 << index) != zero, rollback & ~ends, rollback)
    rollback = If(error_open, rollback & ~192, rollback)
    ch.prove("partial pipe setup or fork failure rollback", partial, rollback == 0)

    # Fork copies the entire table. HandleFd closes stdin.read, stdout.write
    # and stderr.write. Redirect closes the complements in the child.
    started = And(partial, acquired == mask, error_open)
    parent = allocated & ~(1 | 16 | 32 | 128)   # before ReadError
    child = allocated & ~(8 | 2 | 4 | 64)       # before exec
    inherited = child & ~128                     # close-on-exec
    parent = parent & ~64                        # after ReadError
    owner = Extract(2, 0, parent) | Extract(5, 3, parent)
    ch.prove("complementary endpoints, no inherited exec-error pipe", started,
             And((parent & inherited) == 0, (parent | inherited) == pairs,
                 owner == mask, (parent & 192) == 0, (inherited & 192) == 0))
    # Exec failure also drops the child table on exit. CloseParentPipes
    # releases each valid parent handle independently.
    failure = parent
    for channel, descriptor in ((1, 8), (2, 2), (4, 4)):
        failure = If(mask & channel != zero, failure & ~descriptor, failure)
    ch.prove("post-fork failure parent cleanup", started, failure == 0)
    ch.mutant("forget exec error read end", And(started, (allocated & ~128 & 192) != 0))

    # At each close, released and live form a partition of the parent ends.
    # Child exit drops its own table and cannot discharge this obligation.
    remaining = live
    partition = And((live | released) == mask, (live & released) == zero)
    ch.prove("ownership on handoff", started, And(owner == mask, (owner & ~mask) == zero))
    retired = released
    for bit in (1, 2, 4):
        close = remaining & bit
        after = remaining & ~bit
        ch.prove(f"close channel {bit} exactly once", partition,
                 And((close & retired) == zero, (after & (retired | close)) == zero,
                     (after | retired | close) == mask, (after & bit) == zero))
        retired = retired | close
        remaining = after
    ch.prove("no parent FDs after closeStdStream for any reachable subset",
             partition, And(remaining == zero, retired == mask))
    # Independent terminal relation for completed wait and retryable timeout.
    final = Bool("completed")
    ch.both("parent ownership transfer", partition,
            old == If(final, remaining, live),
            And(Implies(final, old == zero), Implies(Not(final), old == live)))
    z, code, count, previous = Ints("status code reaps previous")
    cached = Bool("cached")
    signal = Bool("signalled")
    status = If(signal, -z, z)
    decode = If(status < 0, -status, status)
    wait = And(If(signal, within(z, 127, 1), within(z, 255)),
               If(cached, And(count == 1, previous == z), And(count == 0, previous == -1)))
    ch.both("WEXITSTATUS or WTERMSIG and cached wait", wait,
            code == If(cached, previous, decode), code == z)
    ch.prove("serialized poll reaps exactly once", wait,
             And(count+If(cached, 0, 1) == 1, within(decode, 255)))
    # Under these concrete waitOutput preconditions, no completion order
    # exists. A child reading stdin until EOF keeps stdout open until exit.
    # A local executeWithOutput owner cannot separately close stdin.
    eof, exit_at, drain, done, close_in = Ints("eof exit_at drain done close_in")
    blocking_child = And(eof < exit_at, exit_at <= drain, drain < done, done < close_in)
    ch.prove("waitOutput cannot finish when child needs parent stdin EOF",
             blocking_child, Not(close_in <= eof))
    ch.mutant("skip stderr", And(partition, live & ~3 != zero))
    ch.mutant("reap cached pid", And(wait, cached, count+1 > 1))
    # Counterexample to unconditional FD freedom in the observed execute
    # timeout branch. Reaping is independent of the parent's file table.
    ch.mutant("drop local owner after timeout with stdout Pipe",
              And(started, mask == 2, live == owner, released == zero, partition,
                  old == live, old != zero, remaining == zero))


def main():
    checks = Checks()
    print(f"Z3 {get_version_string()} timeout={TIMEOUT} ms per query")
    for group in (sockets, streams, paths, processes):
        start = checks.proofs
        group(checks)
        print(f"  {group.__name__}: {checks.proofs-start} UNSAT obligations")
    print(f"[SMT] Soundness + Completeness: {checks.proofs} proved, "
          f"{checks.controls} SAT negative controls, all premises feasible")


if __name__ == "__main__":
    main()
