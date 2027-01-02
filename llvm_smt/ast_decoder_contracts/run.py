#!/usr/bin/env python3
"""Check byte decoding, lexer progress and operator parsing in std.ast and stdx."""
from itertools import product
import json
from pathlib import Path

import z3 as z

SOURCE = json.loads(Path(__file__).with_name('snapshot.json').read_text())
LOW, HIGH = -2**63, 2**63 - 1
counts = {'pairs': 0, 'findings': 0}


def solve(query):
    solver = z.Solver()
    solver.set(timeout=20000)
    solver.add(query)
    result = solver.check()
    return result, str(solver.model()).replace('\n', '') if result == z.sat else ''


def check(name, live, violation, mutant):
    for side, query, expected in (('live', live, z.sat), ('fixed', violation, z.unsat), ('neg', mutant, z.sat)):
        got, witness = solve(query)
        if got != expected:
            raise AssertionError((name, side, got, witness))
        if side != 'live':
            print(f'[PASS] {name}/{side}: z3 {str(got).upper()} {witness}')
    counts['pairs'] += 1


def finding(name, query):
    got, witness = solve(query)
    if got != z.sat:
        raise AssertionError((name, got))
    print(f'[FIND] {name}: z3 SAT {witness}')
    counts['findings'] += 1


def representable(*values):
    return z.And(*[z.And(LOW <= value, value <= HIGH) for value in values])


def join(data, shift=8):
    width = 8 * len(data)
    return z.simplify(sum((z.ZeroExt(width - 8, byte) << (shift * i) for i, byte in enumerate(data)),
                          z.BitVecVal(0, width)))


def integers():
    for count in (2, 4, 8):
        data = z.BitVecs(' '.join(f'b{i}' for i in range(count)), 8)
        differs = lambda value: z.Or(*[z.Extract(8 * i + 7, 8 * i, value) != byte for i, byte in enumerate(data)])
        check(f'little-endian-{8 * count}', data[0] != data[1], differs(join(data)), differs(join(data[::-1])))
    size = z.Int('size')
    reads = lambda indexes: z.And(size >= 0, *[index < size for index in indexes])
    # The second half is read through a slice that starts at 2.
    check('short-integer-rejected', reads([0, 1, 2, 3]), z.And(reads([0, 1, 2, 3]), size < 4),
          z.And(reads([0, 1]), size < 4))


def spans():
    n, pos, size, offset, length = z.Ints('n pos size offset length')
    span = lambda at, count: z.And(at >= 0, at <= n - count)
    domain = z.And(0 <= n, n <= HIGH, 0 <= size, size <= 2**35, representable(pos))
    exact = z.And(pos >= 0, pos + size <= n)
    check('span-check', z.And(domain, span(pos, size)),
          z.And(domain, z.Or(z.Not(representable(n - size)), span(pos, size) != exact)),
          z.And(domain, pos >= 0, z.Not(representable(pos + size))))
    table = z.And(8 <= n, n < 2**62, span(pos, 4), 0 <= offset, offset < 2**32)
    follow = z.And(table, span(pos + offset, 4))
    check('relative-offset-progress', z.And(follow, offset >= 4),
          z.And(follow, offset >= 4, z.Not(z.And(pos < pos + offset, pos + offset + 4 <= n))),
          z.And(follow, pos + offset <= pos))
    text = z.And(8 <= n, n < 2**62, span(pos, 4), 0 <= length, length < 2**32)
    end = pos + 4 + length
    check('string-terminator-bounds', z.And(text, span(pos + 4, length + 1)),
          z.And(text, span(pos + 4, length + 1), z.Not(z.And(0 <= end, end < n))),
          z.And(text, span(pos + 4, length), end >= n))


def tables():
    n, pos, vt, vsize, size, slot, offset = z.Ints('n pos vt vsize size slot offset')
    even = vsize % 2 == 0
    shape = z.And(pos >= 8, vt >= 8, 4 <= vsize, vsize < 65536, 4 <= size, size < 65536,
                  z.Not(z.And(vt < pos + 4, pos < vt + vsize)), vt + vsize <= n, pos + size <= n, n < 2**62)
    entry = 4 + 2 * slot
    lookup = z.And(shape, slot >= 0, entry < vsize)
    outside = entry + 2 > vsize
    check('vtable-entry-bounds', z.And(lookup, even), z.And(lookup, even, outside), z.And(lookup, outside))

    def accepted(width, guard):
        clauses = [shape, even, offset >= 4, offset < size, (pos + offset) % width == 0,
                   z.Not(z.And(vt < pos, offset + width > size)), pos + offset + width <= n]
        if guard:
            clauses.append(z.Not(z.And(vt > pos, pos + offset + width > vt)))
        return z.And(*clauses)

    def overlap(width):
        return z.And(pos + offset < vt + vsize, vt < pos + offset + width)

    widths = (1, 2, 4, 8)
    check('field-avoids-vtable', z.Or(*[accepted(w, True) for w in widths]),
          z.Or(*[z.And(accepted(w, True), overlap(w)) for w in widths]),
          z.Or(*[z.And(accepted(w, False), overlap(w)) for w in widths]))


def builder():
    n, used, table, start, field, vsize, target, length = z.Ints('n used table start field vsize target length')

    def rejected(width, alignment):
        pos, offset, size = n - table, table - field, table - start
        vt = pos - vsize
        built = z.And(n % alignment == 0, table % 4 == 0, vsize >= 4, vsize % 2 == 0, start >= 0,
                      field % width == 0, field - width >= start, field <= table - 4,
                      n >= table + vsize + 8, size < 65536, n < 2**31)
        reject = z.Or(pos < 8, vt < 8, size < 4, z.And(vt < pos + 4, pos < vt + vsize), offset < 4, offset >= size,
                      (pos + offset) % width != 0, offset + width > size, pos + offset + width > n)
        return built, reject

    cases = [rejected(width, 8) for width in (1, 2, 4, 8)]
    loose = [rejected(width, 4) for width in (1, 2, 4, 8)]
    check('reader-accepts-built-table', cases[3][0], z.Or(*[z.And(*case) for case in cases]),
          z.Or(*[z.And(*case) for case in loose]))
    domain = z.And(0 < target, target <= used, used % 4 == 0, used + 4 <= n, n < 2**31)
    at = n - (used + 4)
    lost = lambda offset: z.Or(offset < 4, at + offset != n - target)
    check('relative-offset-round-trip', domain, z.And(domain, lost(used + 4 - target)),
          z.And(domain, lost(used - target)))
    text = z.And(used >= 0, length >= 0, used + length < 2**31)
    pad = lambda following: (4 - (used + following) % 4) % 4
    wrong = lambda amount: z.Or(amount < 0, amount > 3, (used + amount + length + 1) % 4 != 0)
    check('string-length-alignment', text, z.And(text, wrong(pad(length + 1))), z.And(text, wrong(pad(0))))


def utf8():
    value = z.BitVec('value', 32)
    byte = lambda prefix, shift: prefix | ((value >> shift) & 0x3f)
    forms = ((0x80, 0x7ff, (0xc0 | (value >> 6), byte(0x80, 0)), 0x1f),
             (0x800, 0xffff, (0xe0 | (value >> 12), byte(0x80, 6), byte(0x80, 0)), 0x0f),
             (0x10000, 0x10ffff, (0xf0 | (value >> 18), byte(0x80, 12), byte(0x80, 6), byte(0x80, 0)), 0x07))

    def lost(wrong_mask=None):
        cases = []
        for low, high, data, mask in forms:
            first = data[0]
            size = z.If(z.UGE(first, 0xf0), 4, z.If(z.UGE(first, 0xe0), 3, 2))
            decoded = first & (wrong_mask or mask)
            for following in data[1:]:
                decoded = (decoded << 6) | (following & 0x3f)
            rejected = z.Or(z.ULT(first, 0xc2), z.UGE(first, 0xf8), size != len(data),
                            *[(following & 0xc0) != 0x80 for following in data[1:]])
            cases.append(z.And(z.ULE(low, value), z.ULE(value, high), z.Or(rejected, decoded != value)))
        return z.Or(*cases)

    check('utf8-round-trip', value == 0x1f600, lost(), lost(0x1f))
    n, offset, size, index = z.Ints('n offset size index')
    domain = z.And(0 <= offset, offset < n, n < 2**62, 2 <= size, size <= 4, 1 <= index, index < size)
    bounded = z.And(domain, offset + size <= n)
    check('utf8-truncated-input', bounded, z.And(bounded, offset + index >= n), z.And(domain, offset + index >= n))


def literals():
    digits = z.Ints(' '.join(f'd{i}' for i in range(16)))

    def leaves_int64(count):
        value, steps = z.IntVal(0), []
        for digit in digits[:count]:
            steps += [value * 16, value * 16 + digit]
            value = value * 16 + digit
        return z.And(*[z.And(0 <= digit, digit < 16) for digit in digits], z.Not(representable(*steps)))

    check('unicode-escape-bounded', digits[0] == 1, leaves_int64(8), leaves_int64(16))
    # std.ast checks the digit count only after the loop, so the accumulator sees every digit.
    finding('unicode-escape-accumulator', leaves_int64(16))
    hashes = z.Int('hashes')
    narrow = hashes > 65535
    check('raw-delimiter-count', hashes == 65535, z.And(1 <= hashes, hashes <= 65535, narrow),
          z.And(1 <= hashes, narrow))
    finding('raw-delimiter-count', z.And(1 <= hashes, hashes <= 2**20, narrow))


def progress():
    p, n, step = z.Ints('p n step')
    paired = z.Bool('paired')
    # A missing byte reads as zero, so a two-byte delimiter implies that p + 1 is inside the input.
    scan = z.And(0 <= p, z.Implies(paired, p + 1 < n), step == z.If(paired, 2, 1))
    bad = z.Or(p >= n, step < 1, p + step > n)
    check('block-comment-progress', z.And(scan, p < n), z.And(scan, p < n, bad), z.And(scan, p <= n, bad))
    index, total, left, following = z.Ints('index total left following')
    state = z.And(0 <= index, index < total, 1 <= left, left <= 3, 1 <= following, following <= 3)
    measure = 4 * (total - index) + left
    consumed = 4 * (total - index - 1) + z.If(index + 1 < total, following, 0)
    divided = measure - 1
    check('token-cursor-progress', z.And(state, left == 3),
          z.And(state, z.Or(consumed >= measure, consumed < 0, z.And(left >= 2, divided >= measure))),
          z.And(state, left >= 2, measure >= measure))


RIGHT, LEFT, NONE = 'right', 'left', 'none'
OPERATORS = ((16, RIGHT), (15, LEFT), (14, LEFT), (9, NONE), (2, RIGHT))


def climb(operators, right_associative=True):
    """Follow parseOperation: operand i precedes operator i."""
    position = 0

    def operation(binding, left):
        nonlocal position
        while position < len(operators):
            precedence, kind = operators[position]
            if binding > precedence:
                break
            if binding == precedence:
                if kind == NONE:
                    raise SyntaxError
                if kind != RIGHT or not right_associative:
                    break
            at = position
            position += 1
            left = (at, left, operation(precedence, position))
        return left

    try:
        return operation(-1, 0), position
    except SyntaxError:
        return None, position


def grammar(operators, low, high):
    """Split at the loosest operator, on the side its associativity requires."""
    if low == high:
        return low
    loosest = min(operators[low:high])[0]
    places = [i for i in range(low, high) if operators[i][0] == loosest]
    kind = operators[places[0]][1]
    if kind == NONE and len(places) > 1:
        raise SyntaxError
    at = places[0] if kind == RIGHT else places[-1]
    return at, grammar(operators, low, at), grammar(operators, at + 1, high)


def precedence():
    total, mutants = 0, 0
    for length in range(7):
        for operators in product(OPERATORS, repeat=length):
            try:
                expected = grammar(operators, 0, length)
            except SyntaxError:
                expected = None
            tree, consumed = climb(operators)
            if tree != expected or (tree is not None and consumed != length):
                raise AssertionError(('precedence', operators, tree, expected))
            total += 1
            if climb(operators, False)[0] != expected:
                mutants += 1
                witness = operators if mutants == 1 else witness
    if not mutants:
        raise AssertionError('precedence mutant survived')
    print(f'[PASS] operator-precedence/fixed: {total} operator sequences match the grammar')
    print(f'[PASS] operator-precedence/neg: {mutants} mismatches, first {witness}')
    counts['pairs'] += 1


def type_kinds():
    kind = z.Int('kind')
    index = {name: i for i, name in enumerate(SOURCE['type_kinds'])}
    written = z.And(0 <= kind, kind < len(index))
    converted = lambda names: z.Or(*[kind == index[name] for name in names])
    names = SOURCE['converted_kinds']
    other = kind != index['VOID']
    check('chir-type-kind', z.And(written, other), z.And(written, other, z.Not(converted(names))),
          z.And(written, other, z.Not(converted([name for name in names if name != 'FUNC']))))
    finding('chir-void-type', z.And(written, z.Not(converted(names))))


if __name__ == '__main__':
    for group in (integers, spans, tables, builder, utf8, literals, progress, precedence, type_kinds):
        group()
    print(f"ast_decoder_contracts: {counts['pairs']} checks with negative controls, {counts['findings']} findings")
