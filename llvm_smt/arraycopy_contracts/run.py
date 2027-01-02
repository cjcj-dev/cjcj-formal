"""Offline ZGC array copy contracts. snapshot.py checks the modelled barrier source."""
import z3 as z

GRANULE, D, BASE = 64, 256, 128


def check(name, domain, live, violation, mutant):
    for side, query, expected in [('live', live, z.sat), ('fixed', violation, z.unsat), ('neg', mutant, z.sat)]:
        # A fresh solver keeps the bit-vector preprocessing that push() disables.
        solver = z.Solver()
        solver.set(timeout=60000)
        solver.add(domain, query)
        got = solver.check()
        witness = str(solver.model()).replace('\n', '') if got == z.sat else ''
        if got != expected:
            raise AssertionError((name, side, got, witness))
        if side != 'live':
            print(f'[PASS] {name}/{side}: z3 {str(got).upper()} {witness}')
    # A control that holds in every model of the domain says nothing about the mutant.
    for scene in (live, True):
        solver = z.Solver()
        solver.set(timeout=30000)
        solver.add(domain, scene, z.Not(mutant))
        if solver.check() == z.sat:
            return
    raise AssertionError((name, 'neg', 'control is not falsifiable'))


def minimum(a, b):
    return z.If(z.ULT(a, b), a, b)


def progress():
    # Induction over the outer loops: any state with words left, any granule size
    # from 8 bytes up. The heap base is granule aligned and addresses stay below 2^62.
    base, shift, d, s, rem, x = z.BitVecs('base shift d s rem x', 64)
    granule = z.BitVecVal(1, 64) << shift
    mask = granule - 1
    domain = z.And(z.ULE(3, shift), z.ULE(shift, 40), base & mask == 0, z.ULT(base, 1 << 61),
                   z.ULE(base, d), z.ULT(d, 1 << 62), z.ULT(s, 1 << 62), z.ULT(0, rem), z.ULT(rem, 1 << 58))
    aligned = (d | s) & 7 == 0
    off = d - base
    boundary = z.LShR(granule - (off & mask), 3)
    chunk = minimum(rem, boundary)
    after, source_after, left = d + (chunk << 3), s + (chunk << 3), rem - chunk
    check('ref.forward_progress', domain, z.And(aligned, z.ULT(boundary, rem)),
          z.And(aligned, z.Not(z.And(z.ULT(0, boundary), z.ULT(left, rem), (after | source_after) & 7 == 0))),
          z.And(off & mask == granule - 4, boundary == 0, left == rem, after == d))
    # Without the guard, every copy that leaves its first granule stalls in the next iteration.
    again = z.LShR(granule - ((after - base) & mask), 3)
    crossing = z.And(z.ULT(0, boundary), z.ULT(boundary, rem))
    misplaced = d & 7 != 0
    check('ref.forward_stall', domain, z.And(crossing, misplaced),
          z.And(crossing, misplaced, again != 0), z.And(crossing, z.Not(misplaced), again != 0))
    # d is the exclusive end here. The +1 makes progress independent of alignment.
    below = z.LShR((d - 8 - base) & mask, 3)
    back = minimum(rem, below + 1)
    check('ref.backward_progress', z.And(domain, z.ULE(base + (rem << 3), d)), z.ULT(below + 1, rem),
          z.Not(z.ULT(rem - back, rem)), z.And(aligned, rem - minimum(rem, below) == rem))
    # A page table index selects the interval [page, page + granule).
    page = z.LShR(off, shift) << shift
    same = z.LShR(x, shift) == z.LShR(off, shift)
    check('granule.interval', z.And(domain, z.ULT(x, 1 << 62)), z.And(same, x != off),
          z.Or(off & mask != off - page, same != z.And(z.ULE(page, x), z.ULT(x, page + granule))),
          same != z.And(z.ULE(page, x), z.ULE(x, page + granule)))


def atomic_alignment():
    # Every word is read with ptrAtomicLoad and written with ptrAtomicStore, both of which
    # require 8-byte alignment. k is the word index of any access made by either loop.
    dst, src, k, count = z.BitVecs('dst src k count', 64)
    domain = z.And(z.ULT(dst, 1 << 62), z.ULT(src, 1 << 62), z.ULT(k, count), z.ULT(count, 1 << 58))
    store, load = (dst + (k << 3)) & 7 == 0, (src + (k << 3)) & 7 == 0
    both = (dst | src) & 7 == 0
    # Each control drops one address from the guard. The violation is the same formula.
    for name, partial, kept in [('ref.load_alignment', dst & 7 == 0, store), ('ref.store_alignment', src & 7 == 0, load)]:
        check(name, domain, z.And(both, z.ULT(1, k)), z.And(both, z.Not(z.And(load, store))),
              z.And(partial, z.Not(z.And(load, store))))
        # The remaining test still protects its own side, so neither control covers for the other.
        check(name + '_isolated', domain, partial, z.And(partial, z.Not(kept)), z.Not(kept))


def page_age():
    # key is the offset used for the one page lookup of a chunk, inside [page, page + size).
    page, size, off, rem, j, start = z.Ints('page granule off rem j start')
    domain = z.And(page >= 0, page % 8 == 0, size >= 8, size % 8 == 0, rem > 0, j >= 0)
    aligned = off % 8 == 0

    def looked_up(key):
        return z.And(page <= key, key < page + size)

    def covered(slot):
        return z.And(page <= slot, slot + 8 <= page + size)

    def least(a, b):
        return z.If(a < b, a, b)

    to_end = size - (off - page)
    chunk = least(rem, to_end / 8)
    here = z.And(domain, looked_up(off))
    # Rounding up instead of guarding restores progress but reads the wrong page age.
    check('ref.forward_page_age', here, z.And(aligned, chunk > 1), z.And(aligned, j < chunk, z.Not(covered(off + 8*j))),
          z.And(z.Not(aligned), j < least(rem, (to_end + 7) / 8), z.Not(covered(off + 8*j))))
    back = least(rem, (off - page) / 8 + 1)
    check('ref.backward_page_age', here, z.And(aligned, back > 1), z.And(aligned, j < back, z.Not(covered(off - 8*j))),
          z.And(z.Not(aligned), j < back, z.Not(covered(off - 8*j))))

    # {word, ref, word}: one lookup at the reference covers every complete element below
    # the limit. An element that straddles the limit is copied alone.
    ref = off + 8

    def element(key):
        room = least(rem, size - (key - page))
        return z.And(looked_up(key), z.If(room < 24, start == 0, start + 24 <= room))

    elements = z.And(domain, off >= 0, aligned, rem >= 24, start >= 0, start % 24 == 0)
    check('mid24.page_age', elements, z.And(element(ref), start == 24), z.And(element(ref), z.Not(covered(ref + start))),
          z.And(element(off), z.Not(covered(ref + start))))
    limit = least(rem, size - (ref - page))
    moved = z.If(limit < 24, 24, limit - limit % 24)
    check('mid24.progress', z.And(domain, aligned, looked_up(ref)), z.And(rem >= 24, limit < 24),
          z.And(rem >= 24, z.Or(moved < 24, moved > rem)), z.And(rem < 24, moved > rem))


# The loops below only add, subtract and compare, so wrapping UInt64 operations are
# written over the integers and the queries stay linear.
WORD = 1 << 64


def add(a, b):
    return z.If(a + b < WORD, a + b, a + b - WORD)


def sub(a, b):
    return z.If(a >= b, a - b, a - b + WORD)


def struct_bounds():
    total, stride, last = z.Ints('total stride last')
    top = sub(total, stride)
    domain = z.And(0 < stride, stride < 1 << 32, 0 <= total, total < WORD, 0 <= last, last < WORD)
    guard, inside = stride <= total, last <= top
    following = add(last, stride)

    def in_bounds(off):
        # The end is compared without wrapping: this is the property, not the code.
        return off + stride <= total

    check('struct.entry', domain, guard, z.And(guard, last == 0, z.Not(z.And(inside, in_bounds(last)))),
          z.And(z.Not(guard), last == 0, inside, z.Not(in_bounds(last))))
    invariant = z.And(domain, guard, inside)
    step = sub(top, last) >= stride
    check('struct.find_last', invariant, step,
          z.And(step, z.Not(z.And(last < following, following <= top, sub(top, following) < sub(top, last)))),
          z.And(following < total, following > top))
    check('struct.exit', invariant, z.Not(step),
          z.And(z.Not(step), z.Not(z.And(in_bounds(last), total - (last + stride) < stride))),
          z.And(sub(top, last) <= stride, total - (last + stride) == stride))
    # The former inline test is equivalent once the caller has checked the size.
    check('struct.inline_test', domain, z.And(guard, inside, step), z.And(guard, inside, (following <= top) != step),
          z.And(inside, (following <= top) != step))
    lower = sub(last, stride)
    check('struct.walk_down', invariant, last >= stride,
          z.Or(z.Not(in_bounds(last)),
               z.And(last >= stride, z.Not(z.And(lower <= top, lower < last, in_bounds(lower))))),
          z.Not(in_bounds(lower)))
    # last = n * stride, so the walk ends with element zero.
    n, size, offset = z.Ints('n size offset')
    check('struct.first_element', z.And(size > 0, n >= 0, offset >= 0, offset < size), n > 0,
          z.And(n*size < size, n*size != 0), z.And(n*size + offset < size, n*size + offset != 0))


def overlap():
    # Addresses are word indices below 2^44, which the alignment guard permits.
    # original is the heap before the call. Each loop invariant gives its contents in
    # closed form, and a is any address, so the steps hold for every length.
    d, s, n, i, a = z.Ints('dst src count i a')
    original = z.Function('original', z.IntSort(), z.IntSort())
    domain = z.And(0 < d, d < 1 << 44, 0 < s, s < 1 << 44, d != s, 0 < n, n < 1 << 43, 0 <= i, i <= n, 0 <= a)
    distance = sub(8*d, 8*s)
    backward = z.And(8*d > 8*s, distance < 8*n)
    can_batch = distance >= 32

    def upper(k):
        return lambda x: z.If(z.And(d + k <= x, x < d + n), original(x - d + s), original(x))

    def lower(k):
        return lambda x: z.If(z.And(d <= x, x < d + k), original(x - d + s), original(x))

    def store(memory, address, value):
        return lambda x: z.If(x == address, value, memory(x))

    def batch(memory, k):
        values = [memory(s + k + w) for w in range(4)]
        for w in (3, 2, 1, 0):
            memory = store(memory, d + k + w, values[w])
        return memory

    def slots(memory, k, order):
        for w in order:
            memory = store(memory, d + k + w, memory(s + k + w))
        return memory

    memory = z.Function('memory', z.IntSort(), z.IntSort())
    same = batch(memory, i)(a) == slots(memory, i, (3, 2, 1, 0))(a)
    # dst > src is part of the guard: dst - src wraps to a large distance otherwise.
    check('overlap.batch_is_sequential', domain, z.And(backward, can_batch), z.And(backward, can_batch, z.Not(same)),
          z.And(d < s, can_batch, z.Not(same)))
    # The threshold is sufficient, not necessary: descending slots never reload a stored word.
    near = z.And(backward, z.Not(can_batch))
    check('overlap.batch_near', domain, near, z.And(near, z.Not(same)),
          z.And(near, batch(memory, i)(a) != slots(memory, i, (0, 1, 2, 3))(a)))
    check('overlap.backward_batch', z.And(domain, i >= 4), z.And(backward, can_batch),
          z.And(backward, can_batch, batch(upper(i), i - 4)(a) != upper(i - 4)(a)),
          z.And(d < s, can_batch, batch(upper(i), i - 4)(a) != upper(i - 4)(a)))
    check('overlap.backward_slot', z.And(domain, i >= 1), backward,
          z.And(backward, slots(upper(i), i - 1, (0,))(a) != upper(i - 1)(a)),
          z.And(d < s, slots(upper(i), i - 1, (0,))(a) != upper(i - 1)(a)))
    check('overlap.forward_batch', z.And(domain, i + 4 <= n), z.Not(backward),
          z.And(z.Not(backward), batch(lower(i), i)(a) != lower(i + 4)(a)),
          z.And(backward, can_batch, batch(lower(i), i)(a) != lower(i + 4)(a)))
    check('overlap.forward_slot', z.And(domain, i + 1 <= n), z.Not(backward),
          z.And(z.Not(backward), slots(lower(i), i, (0,))(a) != lower(i + 1)(a)),
          z.And(backward, slots(lower(i), i, (0,))(a) != lower(i + 1)(a)))
    # i words remain and a batch needs a chunk of at least four of them.
    words = z.Int('inGranule')
    chunk = z.If(i < words, i, words)
    outside = z.Or(i - 4 < 0, i > n)
    check('overlap.batch_bounds', z.And(domain, words >= 1), chunk >= 4, z.And(chunk >= 4, outside),
          z.And(words >= 4, outside))


def guard(dst, src):
    return (dst | src) & 7 == 0


def copy_ref(dst, src, count, fast=guard):
    """Run the two loops over byte addresses.

    Returns the memory, or None on a stall, and the operands that an atomic access found
    unaligned. The access still completes, so a stall further on stays observable.
    """
    memory = {D + x: x for x in range(-BASE, 2*GRANULE + 64)}
    unaligned = set()
    descending = dst > src and dst - src < count*8

    def load(at):
        return [memory[at + x] for x in range(8)]

    def store(at, word):
        memory.update((at + x, v) for x, v in enumerate(word))

    def atomic(operand, at):
        if at & 7:
            unaligned.add(operand)
        return at

    if not fast(dst, src):
        for w in reversed(range(count)) if descending else range(count):
            store(dst + 8*w, load(src + 8*w))
        return memory, unaligned
    d, s, rem = (dst + 8*count, src + 8*count, count) if descending else (dst, src, count)
    while rem:
        if descending:
            chunk = min(rem, ((d - 8 - BASE) % GRANULE >> 3) + 1)
        else:
            chunk = min(rem, (GRANULE - (d - BASE) % GRANULE) >> 3)
        if not chunk:
            return None, unaligned
        rem -= chunk
        while chunk:
            width = 4 if chunk >= 4 and (not descending or dst - src >= 32) else 1
            if descending:
                d, s = d - 8*width, s - 8*width
            words = [load(atomic('src', s + 8*w)) for w in range(width)]
            for w in reversed(range(width)) if descending else range(width):
                store(atomic('dst', d + 8*w), words[w])
            if not descending:
                d, s = d + 8*width, s + 8*width
            chunk -= width
    return memory, unaligned


def last_elements(total, stride, condition):
    last = 0
    while condition(last, total, stride):
        last += stride
    return last


def replay():
    # Bounded cross-check of the proofs against a direct transcription of the loops.
    # Removing either address from the guard must expose that operand to an unaligned access.
    weakened = {'src': lambda dst, src: dst & 7 == 0, 'dst': lambda dst, src: src & 7 == 0}
    witnesses = {operand: [] for operand in weakened}
    cases = stalls = 0
    for count in range(1, 15):
        for dst in range(D, D + 72, 4):
            for src in range(D, D + 72, 4):
                if dst == src:
                    continue
                expected = {D + x: x for x in range(-BASE, 2*GRANULE + 64)}
                expected.update({dst + x: src + x - D for x in range(8*count)})
                if copy_ref(dst, src, count) != (expected, set()):
                    raise AssertionError(('ref.replay', dst, src, count))
                cases += 1
                misplaced = {'dst': dst & 7 != 0, 'src': src & 7 != 0}
                for operand, fast in weakened.items():
                    _, unaligned = copy_ref(dst, src, count, fast)
                    if unaligned - {operand}:
                        raise AssertionError(('ref.alignment', operand, dst, src, count))
                    if unaligned:
                        witnesses[operand].append((dst, src, count))
                descending = dst > src and dst - src < count*8
                if not any(misplaced.values()) or descending:
                    continue
                left = (GRANULE - (dst - BASE) % GRANULE) >> 3
                stalled = copy_ref(dst, src, count, lambda dst, src: True)[0] is None
                if stalled != (misplaced['dst'] and count > left):
                    raise AssertionError(('ref.stall', dst, src, count))
                stalls += stalled
    if not stalls:
        raise AssertionError('ref.stall: no unguarded copy stalled')
    print(f'[PASS] ref.replay/fixed: {cases} copies equal memmove with every atomic access aligned')
    print(f'[PASS] ref.replay/neg: {stalls} unguarded copies stall')
    for operand, found in witnesses.items():
        if not found:
            raise AssertionError(('ref.alignment', operand))
        dst, src, count = found[0]
        print(f'[PASS] ref.replay_{operand}_alignment/neg: {len(found)} copies without the {operand} test access '
              f'{operand} unaligned, first dst={dst} src={src} count={count}')
    sizes = overruns = 0
    for stride in range(1, 41):
        for total in range(stride, 6*stride):
            want = (total//stride - 1)*stride
            sizes += 1
            if last_elements(total, stride, lambda at, t, w: t - w - at >= w) != want:
                raise AssertionError(('struct.replay', stride, total))
            overruns += last_elements(total, stride, lambda at, t, w: at + w < t) + stride > total
    if not overruns:
        raise AssertionError('struct.replay: the former test stayed in bounds')
    print(f'[PASS] struct.replay/fixed: {sizes} sizes end at the last complete element')
    print(f'[PASS] struct.replay/neg: {overruns} sizes overrun with the former test')


if __name__ == '__main__':
    progress()
    atomic_alignment()
    page_age()
    struct_bounds()
    overlap()
    replay()
