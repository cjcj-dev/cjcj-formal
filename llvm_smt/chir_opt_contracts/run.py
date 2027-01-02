#!/usr/bin/env python3
"""Check escape states, scalar replacement, overflow limits, dominance and host macro lookup."""
from itertools import combinations, product

import z3 as z

counts = {'checks': 0, 'findings': 0}


def check(name, live, violation, mutant):
    for side, query, expected in (('live', live, z.sat), ('fixed', violation, z.unsat), ('neg', mutant, z.sat)):
        solver = z.Solver()
        solver.set(timeout=20000)
        solver.add(query)
        got = solver.check()
        witness = str(solver.model()).replace('\n', '') if got == z.sat else ''
        if got != expected:
            raise AssertionError((name, side, got, witness))
        if side != 'live':
            print(f'[PASS] {name}/{side}: z3 {str(got).upper()} {witness}')
    counts['checks'] += 1


def enumerate_cases(name, cases, violates, mutant_violates):
    total, mutants = 0, []
    for case in cases:
        if violates(*case):
            raise AssertionError((name, case))
        total += 1
        if mutant_violates(*case):
            mutants.append(case)
    if not total or not mutants:
        raise AssertionError((name, total, 'mutant survived'))
    print(f'[PASS] {name}/fixed: {total} cases')
    print(f'[PASS] {name}/neg: {len(mutants)} counterexamples, first {mutants[0]}')
    counts['checks'] += 1


def escape():
    a, b = z.Ints('a b')
    states = z.And(0 <= a, a <= 2, 0 <= b, b <= 2)
    upper = z.If(a >= b, a, b)
    join = z.If(z.Or(a == 2, b == 2), 2, z.If(a == 0, b, a))
    check('escape-join', states, z.And(states, join != upper), z.And(states, z.If(a == 0, b, a) != upper))
    roots, fields = z.BitVecs('root other', 32), z.BitVecs('field other_field', 32)
    valid = z.And(*[root != 0xffffffff for root in roots])
    place = lambda i, shift: (z.ZeroExt(32, roots[i]) << shift) | z.ZeroExt(32, fields[i])
    clash = lambda shift: z.And(valid, z.Or(place(0, shift) == 2**64 - 1, z.And(
        place(0, shift) == place(1, shift), z.Or(roots[0] != roots[1], fields[0] != fields[1]))))
    check('escape-place-identity', valid, clash(32), clash(24))


def path_keys():
    parents, fields = z.BitVecs('parent other', 32), z.BitVecs('field other_field', 64)
    domain = z.And(*[z.And(parent >= -1, parent < 2**31 - 1) for parent in parents],
                   z.Or(parents[0] != parents[1], fields[0] != fields[1]))
    guard = z.And(*[z.ULT(field, 2**32 - 1) for field in fields])
    key = lambda i: (z.ZeroExt(32, parents[i] + 1) << 32) | fields[i]
    check('scalar-path-key', z.And(domain, guard), z.And(domain, guard, key(0) == key(1)),
          z.And(domain, key(0) == key(1)))


PATHS = ((0,), (1,), (0, 0), (0, 1), (1, 0), (1, 1))


def forwards(operations, guarded=True):
    """Replay linear scalar replacement: the value of each load, or None when the object is kept."""
    accessed, prefixes, latest, loads = set(), set(), {}, []
    for _, path in operations:
        for length in range(1, len(path)):
            if guarded and path[:length] in accessed:
                return None
            prefixes.add(path[:length])
        if guarded and path in prefixes:
            return None
        accessed.add(path)
    for number, (store, path) in enumerate(operations):
        if store:
            latest[path] = number
        elif path not in latest:
            return None
        else:
            loads.append(latest[path])
    return loads


def memory(operations):
    """Execute the accesses on leaves; a load of one store must see that store in every leaf."""
    leaves, loads = {}, []
    for number, (store, path) in enumerate(operations):
        covered = [leaf for leaf in PATHS if len(leaf) == 2 and leaf[:len(path)] == path]
        if store:
            leaves.update({leaf: number for leaf in covered})
        else:
            values = {leaves.get(leaf) for leaf in covered}
            loads.append(values.pop() if len(values) == 1 else 'mixed')
    return loads


def scalar_replacement():
    accesses = [(store, path) for store in (True, False) for path in PATHS]
    wrong = lambda guarded: lambda *ops: forwards(ops, guarded) not in (None, memory(ops))
    cases = (ops for length in range(1, 5) for ops in product(accesses, repeat=length))
    if forwards(((True, (0, 0)), (True, (1,)), (False, (0, 0)))) != [0]:
        raise AssertionError('no field is promoted')
    enumerate_cases('scalar-forwarding', cases, wrong(True), wrong(False))


def stored_before_use(successors, first, complete=True):
    seen, work = {0}, [0]
    for block in work:
        if first[block] == 'load':
            return False
        if first[block] == 'store':
            if complete:
                continue
            return True
        for following in successors[block]:
            if following not in seen:
                seen.add(following)
                work.append(following)
    return True


def definitely_stored(successors, first):
    """Greatest fixed point: every reachable first load has a store on all incoming paths."""
    size = len(first)
    reachable = reach(successors, size)
    entry = [block != 0 for block in range(size)]
    while True:
        leaving = [entry[block] or first[block] == 'store' for block in range(size)]
        update = [block != 0 and all(leaving[source] for source in reachable if block in successors[source])
                  for block in range(size)]
        if update == entry:
            return all(entry[block] or first[block] != 'load' for block in reachable)
        entry = update


def reach(successors, size, removed=None, removed_edge=None):
    if removed == 0:
        return set()
    seen, work = {0}, [0]
    for block in work:
        for following in successors[block]:
            if following not in seen and following != removed and (block, following) != removed_edge:
                seen.add(following)
                work.append(following)
    return seen


def initialization():
    edges = [subset for length in range(3) for subset in combinations(range(3), length)]
    cases = product(product(edges, repeat=3), product((None, 'store', 'load'), repeat=3))
    wrong = lambda complete: lambda successors, first: (
        stored_before_use(successors, first, complete) != definitely_stored(successors, first))
    enumerate_cases('scalar-stored-before-use', cases, wrong(True), wrong(False))


def saturation():
    left, right = z.BitVecs('left right', 8)
    wide = {True: (z.SignExt(8, left), z.SignExt(8, right)), False: (z.ZeroExt(8, left), z.ZeroExt(8, right))}
    low, high = z.BitVecVal(-128, 16), z.BitVecVal(127, 16)
    exact = {name: {signed: value(*wide[signed]) for signed in wide} for name, value in
             (('add', lambda a, b: a + b), ('sub', lambda a, b: a - b), ('mul', lambda a, b: a * b))}
    positive = {'add': (left > 0, left < 0), 'sub': (left >= 0, left > 0),
                'mul': ((left ^ right) >= 0, left >= 0)}
    for name, (current, mutant) in positive.items():
        value = exact[name][True]
        overflow = z.Or(value < low, value > high)
        wrong = lambda sign: z.And(overflow, z.If(sign, high, low) != z.If(value > high, high, low))
        check(f'signed-saturation-{name}', overflow, wrong(current), wrong(mutant))
        value = exact[name][False]
        # A wrapped 16-bit difference is above the 8-bit maximum, like any other unsigned overflow.
        overflow = z.UGT(value, 0xff)
        clamp = 0 if name == 'sub' else 0xff
        expected = z.If(z.ULT(wide[False][0], wide[False][1]), 0, 0xff) if name == 'sub' else z.BitVecVal(0xff, 16)
        check(f'unsigned-saturation-{name}', overflow, z.And(overflow, expected != clamp),
              z.And(overflow, expected != 0xff - clamp))


def small_power(base, exponent, signed, sticky=True):
    low, high = (-128, 127) if signed else (0, 255)

    def multiply(a, b, earlier):
        value = a * b
        overflow = not low <= value <= high
        return (value - low) % 256 + low, overflow or (sticky and earlier)

    if exponent == 0:
        return 1, False
    if exponent == 1:
        return base, False
    half, earlier = small_power(base, exponent // 2, signed, sticky)
    square, overflow = multiply(half, half, earlier)
    return (square, overflow) if exponent % 2 == 0 else multiply(square, base, overflow)


def powers():
    bounds = {True: (-128, 127), False: (0, 255)}
    cases = [(base, exponent, signed) for signed, (low, high) in bounds.items()
             for base in range(low, high + 1) for exponent in range(9)]

    def wrong(sticky):
        def violates(base, exponent, signed):
            low, high = bounds[signed]
            value, overflow = small_power(base, exponent, signed, sticky)
            exact = base ** exponent
            return overflow != (not low <= exact <= high) or (not overflow and value != exact)
        return violates

    enumerate_cases('small-power-overflow', cases, wrong(True), wrong(False))

    def limit(parity):
        def violates(base, exponent, signed):
            exact = base ** exponent
            if not signed or -128 <= exact <= 127:
                return False
            return (base > 0 or (parity and exponent % 2 == 0)) != (exact > 127)
        return violates

    enumerate_cases('signed-saturation-power', cases, limit(True), limit(False))


def immediate_dominators(successors, size, intersecting=True):
    order, seen = [], set()

    def visit(block):
        seen.add(block)
        for following in successors[block]:
            if following not in seen:
                visit(following)
        order.append(block)

    visit(0)
    index = {block: i for i, block in enumerate(order)}
    idom = [-1] * len(order)
    idom[-1] = len(order) - 1
    changed = True
    while changed:
        changed = False
        for position in range(len(order) - 2, -1, -1):
            chosen = -1
            for source in order:
                if order[position] not in successors[source] or idom[index[source]] < 0:
                    continue
                other = index[source]
                if chosen < 0:
                    chosen = other
                elif intersecting:
                    while chosen != other:
                        while chosen < other:
                            chosen = idom[chosen]
                        while other < chosen:
                            other = idom[other]
                else:
                    chosen = max(chosen, other)
            if idom[position] != chosen:
                idom[position], changed = chosen, True
    return index, idom


def dominates(tree, above, below):
    index, idom = tree
    position, target = index[below], index[above]
    while position < target:
        position = idom[position]
    return position == target


def graphs(size):
    edges = [subset for length in range(size) for subset in combinations(range(1, size), length)]
    return product(edges, repeat=size)


def dominance():
    size = 4

    def wrong(intersecting):
        def violates(*successors):
            tree = immediate_dominators(successors, size, intersecting)
            reachable = reach(successors, size)
            return any(dominates(tree, a, b) != (a == b or b not in reach(successors, size, removed=a))
                       for a in reachable for b in reachable)
        return violates

    enumerate_cases('dominator-tree', graphs(size), wrong(True), wrong(False))

    uses = []
    for successors in graphs(size):
        reachable = reach(successors, size)
        for definition in reachable:
            if len(successors[definition]) == 2:
                uses += [(successors, definition, normal, use) for normal in successors[definition]
                         for use in reachable - {definition}]

    def available(successors, definition, normal, use):
        return use not in reach(successors, size, removed_edge=(definition, normal))

    def accepted(successors, definition, normal, use):
        return dominates(immediate_dominators(successors, size), definition, use)

    # The verifier must not reject a use that the normal edge reaches first.
    enumerate_cases('invoke-result-valid-use', uses, lambda *case: available(*case) and not accepted(*case),
                    lambda *case: available(*case) and case[2] != case[3])
    missed = [case for case in uses if accepted(*case) and not available(*case)]
    if not missed:
        raise AssertionError('invoke-result-unwind-use')
    print(f'[FIND] invoke-result-unwind-use: {len(missed)} invalid uses accepted, first '
          f'(successors, invoke, normal, use) = {missed[0]}')
    counts['findings'] += 1


def host_macros():
    root, macro, related, visible, standard, missing = z.Bools('root macro related visible standard missing')
    resolution = lambda check_visible: z.Or(
        z.And(z.Not(macro), related, z.Or(z.Not(visible), not check_visible)), z.And(z.Not(macro), standard))
    permitted = z.And(root, z.Not(macro))
    prefetch = z.Or(z.And(permitted, related, z.Not(visible)), z.And(permitted, standard))
    domain = z.And(root, missing)
    check('host-macro-prefetch', z.And(domain, prefetch), z.And(domain, prefetch != resolution(True)),
          z.And(domain, prefetch != resolution(False)))
    exposed = z.And(domain, z.Or(macro, z.And(visible, z.Not(standard))))
    check('host-macro-visible-import', exposed, z.And(exposed, resolution(True)), z.And(exposed, resolution(False)))


if __name__ == '__main__':
    for group in (escape, path_keys, scalar_replacement, initialization, saturation, powers, dominance, host_macros):
        group()
    print(f"chir_opt_contracts: {counts['checks']} checks with negative controls, {counts['findings']} findings")
