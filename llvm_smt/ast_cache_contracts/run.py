"""Offline incremental AST cache contracts. snapshot.py checks the modelled hashers."""
from itertools import product
import json
from pathlib import Path

import z3 as z

SOURCE = json.loads(Path(__file__).with_name('snapshot.json').read_text())
# Format strings of the keys that released or tested caches may still hold.
FORMER_VERSIONS = ('globalAsm-v1/func-arity-v1', 'globalAsm-v1/func-arity-v1/ast-shape-v1')
TOKENS = z.SeqSort(z.IntSort())
EMPTY = z.Empty(TOKENS)


def check(name, domain, live, violation, mutant):
    for side, query, expected in [('live', live, z.sat), ('fixed', violation, z.unsat), ('neg', mutant, z.sat)]:
        solver = z.Solver()
        solver.set(timeout=30000)
        solver.add(domain, query)
        got = solver.check()
        witness = str(solver.model()).replace('\n', '') if got == z.sat else ''
        if got != expected:
            raise AssertionError((name, side, got, witness))
        if side != 'live':
            print(f'[PASS] {name}/{side}: z3 {str(got).upper()} {witness}')


def token(value):
    return z.Unit(value if z.is_expr(value) else z.IntVal(value))


def join(*parts):
    return z.Concat(*parts)


def decodes(a, rest_a, b, rest_b):
    """Induction hypothesis: a node encoding is determined by any stream it starts."""
    return z.Implies(join(a, rest_a) == join(b, rest_b), z.And(a == b, rest_a == rest_b))


class Optional:
    """An optional child: present, and the token stream of the child when present."""
    def __init__(self, name):
        self.present = z.Bool(name)
        self.child = z.Const(name + 'Hash', TOKENS)

    def tagged(self):
        return z.If(self.present, join(token(1), self.child), token(0))

    def untagged(self):
        return z.If(self.present, self.child, EMPTY)

    def same(self, other):
        return z.And(self.present == other.present, z.Implies(self.present, self.child == other.child))


def fields(tag, children, tail):
    """The stream of consecutive optional children, and the suffix after each child."""
    rests = [tail]
    for child in reversed(children):
        rests.insert(0, join(child.tagged() if tag else child.untagged(), rests[0]))
    return rests[0], rests[1:]


def optional_children(name, slots, tail, other_tail, left_only, right_only):
    """Two nodes of one kind: equal streams must mean equal children and equal tails."""
    a, b = ([Optional(side + slot) for slot in slots] for side in 'ab')
    encoded, rests = fields(True, a, tail)
    other, other_rests = fields(True, b, other_tail)
    domain = [decodes(x.child, r, y.child, q) for x, r, y, q in zip(a, rests, b, other_rests)]
    # Every encoding starts with the kind index of its node.
    domain += [z.Length(x.child) > 0 for x in a + b]
    equal = z.And(tail == other_tail, *[x.same(y) for x, y in zip(a, b)])
    shifted = z.And(*[x.present == (slot == left_only) for x, slot in zip(a, slots)],
                    *[x.present == (slot == right_only) for x, slot in zip(b, slots)], tail == other_tail)
    check(name, z.And(*domain), shifted, z.And(encoded == other, z.Not(equal)),
          z.And(shifted, fields(False, a, tail)[0] == fields(False, b, other_tail)[0]))
    return a, b, encoded, other


def node_hashes():
    # HashSpecs skips positions, so only the operands distinguish these nodes. Tokens
    # are the values folded by CombineHash. Equal streams collide for any hash.
    rest, other_rest = z.Consts('rest otherRest', TOKENS)
    optional_children('hash.optional_child', ['first', 'second'], rest, other_rest, 'first', 'second')
    # [1..] and [..1]; the tail starts with isClosed.
    closed, other_closed = z.Ints('aClosed bClosed')
    optional_children('hash.range_expr', SOURCE['range'], join(token(closed), rest),
                      join(token(other_closed), other_rest), 'startExpr', 'stopExpr')
    # resume with x and resume throwing x.
    a, b, encoded, other = optional_children('hash.resume_expr', SOURCE['resume'], rest, other_rest,
                                             'withExpr', 'throwingExpr')
    one_edit = z.And(rest == other_rest, a[1].same(b[1]), z.Not(a[0].same(b[0])))
    cancels = decodes(a[0].child, join(a[1].tagged(), rest), b[0].child, join(b[1].tagged(), other_rest))
    omitted = join(token(0), rest) == join(token(0), other_rest)
    check('hash.resume_operands', z.And(cancels, z.Length(a[0].child) > 0), one_edit,
          z.And(one_edit, encoded == other), z.And(one_edit, omitted))

    # A counted list: one step of the induction over its length. items holds the
    # remaining nodes, and its hypothesis is the same statement for length - 1.
    size, other_size = z.Ints('size otherSize')
    node, items, other_node, other_items = z.Consts('node items otherNode otherItems', TOKENS)
    body = z.If(size > 0, join(node, items), EMPTY)
    other_body = z.If(other_size > 0, join(other_node, other_items), EMPTY)
    hypotheses = z.And(size >= 0, other_size >= 0,
                       decodes(node, join(items, rest), other_node, join(other_items, other_rest)),
                       z.Implies(size == other_size, decodes(items, rest, other_items, other_rest)))
    same = z.And(size == other_size, body == other_body, rest == other_rest)
    check('hash.counted_list', hypotheses, z.And(size == 2, z.Not(same)),
          z.And(join(token(size), body, rest) == join(token(other_size), other_body, other_rest), z.Not(same)),
          z.And(size == 1, other_size == 0, z.Length(node) > 0, join(body, rest) == join(other_body, other_rest)))


def invalidation():
    # CombineHash is injective in the new value, so changing only the version string
    # always changes the accumulator. It is not injective in the accumulator.
    acc, other_acc, value, other_value = z.BitVecs('acc otherAcc value otherValue', 64)

    def combine(acc, value):
        return acc ^ (value + 0x9e3779b9 + (acc << 6) + z.LShR(acc, 2))

    collides = combine(acc, value) == combine(acc, other_value)
    check('hash.combine_value', True, value != other_value, z.And(value != other_value, collides),
          z.And(acc != other_acc, value == other_value, combine(acc, value) == combine(other_acc, other_value)))

    # The package key folds specs, the format version and one value per assembly file.
    versions = [*FORMER_VERSIONS, SOURCE['version']]
    if len(set(versions)) != len(versions):
        raise ValueError('a cache format version was reused')
    hashes = z.Ints(' '.join(f'version{i}' for i in range(len(versions))))
    stored, current = z.Ints('stored current')
    specs, assembly = z.Consts('specs assembly', TOKENS)

    def version(index):
        return z.If(index == 0, hashes[0], z.If(index == 1, hashes[1], hashes[2]))

    def key(index, bumped=True):
        return join(specs, token(version(index) if bumped else hashes[0]), assembly)

    history = z.And(0 <= stored, stored < current, current < len(versions), z.Distinct(*hashes))
    check('cache.version_bump', history, current == stored + 2, key(stored) == key(current),
          key(stored, bumped=False) == key(current, bumped=False))

    # An enum flattens constructors and members. Each member contributes one hash.
    parts = z.Consts('constructors members otherConstructors otherMembers', TOKENS)
    constructors, members, other_constructors, other_members = parts
    flat, other_flat = join(constructors, members), join(other_constructors, other_members)
    count, other_count = z.Length(constructors), z.Length(other_constructors)
    total = z.Length(flat) == z.Length(other_flat)
    moved = z.Or(constructors != other_constructors, members != other_members)
    # The prefix of a concatenation is recovered from its length.
    split = z.And(z.Extract(flat, 0, count) == constructors, z.Extract(other_flat, 0, other_count) == other_constructors)
    check('cache.enum_partition', split, z.And(moved, total), z.And(moved, count == other_count, flat == other_flat),
          z.And(moved, count == other_count + 1, total, flat == other_flat))


def file_memo():
    # A declaration keeps its last hash. Walks see one file at a path with some content,
    # either tracked by the memo or through an aliased path that bypasses it.
    def stale(steps, evict, clear, restore):
        memo, live = {}, None
        for path, content, tracked in steps:
            if evict:
                memo = {p: v for p, v in memo.items() if p == path}
            if not tracked:
                if clear:
                    memo = {}
                live = content
            elif memo.get(path) == content:
                live = content if restore else live
            else:
                live = memo[path] = content
            if live != content:
                return True
        return False

    walks = list(product('PQ', (0, 1), (True, False)))
    runs = [steps for length in range(1, 5) for steps in product(walks, repeat=length)]
    for name, flags in [('cache.memo_evict', (True, True, False)), ('cache.memo_restore', (False, False, True))]:
        if any(stale(steps, *flags) for steps in runs):
            raise AssertionError(name)
        print(f'[PASS] {name}/fixed: {len(runs)} walk sequences')
    for name, flags in [('cache.memo_move', (False, True, False)), ('cache.memo_alias', (True, False, False))]:
        witness = next((steps for steps in runs if stale(steps, *flags)), None)
        if witness is None:
            raise AssertionError(name)
        print(f'[PASS] {name}/neg: {witness}')


if __name__ == '__main__':
    node_hashes()
    invalidation()
    file_memo()
