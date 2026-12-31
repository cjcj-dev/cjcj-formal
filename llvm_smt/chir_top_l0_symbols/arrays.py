"""ArenaLocalArrayElementTypes: AnalyzeRawArray use rules and the four initialization forms."""
from core import *

U64 = 2**64
IMAX, IMIN = 2**63 - 1, -2**63


def aliases():
    # One use of a tracked raw alias. at = operand position holding the alias.
    kinds = 'DEBUG SIZE GET SET INIT_VALUE INIT_LITERAL STORE_ELEM STORE OTHER'.split()
    K = {k: i for i, k in enumerate(kinds)}
    kind, n, at, path, field, dst = Ints('kind n at path field dst')
    is_raw, prior, res_used, same_group, dup, dst_array = Bools('isRaw priorInit resultUsed sameGroup alsoStored dstIsStdArray')
    # dst: 0 pointer slot of the exact type, 1 GEP field 0 of a std Array slot, 2 anything else.
    dom = And(kind >= 0, kind < len(kinds), n >= 1, at >= 0, at < n, path >= 0, field >= 0,
              dst >= 0, dst <= 2, Implies(kind == K['SET'], n == 3), Implies(kind == K['GET'], n == 2),
              Implies(kind == K['SIZE'], n == 1), Implies(kind == K['INIT_VALUE'], n == 3),
              Implies(Or(kind == K['STORE'], kind == K['STORE_ELEM']), n == 2), Implies(dup, n >= 2))
    def accept(selfstore=True, group=True, zero=True, other=False, exact=True):
        arms = {
            'DEBUG': True, 'SIZE': And(n == 1, at == 0), 'GET': And(n == 2, at == 0),
            'SET': And(n == 3, at == 0, Not(dup) if selfstore else True),
            'INIT_VALUE': And(is_raw, Not(prior), n == 3, at == 0, Not(dup), Not(res_used)),
            'INIT_LITERAL': And(is_raw, Not(prior), n >= 2, at == 0, Not(dup), Not(res_used)),
            'STORE_ELEM': And(n == 2, at == 0, path == 1, field == 0 if zero else True, dst_array),
            'STORE': And(n == 2, at == 0, Not(dup), Or(dst == 0, And(dst == 1, dst_array)) if exact else True),
            'OTHER': other}
        return And(same_group if group else True, Or([And(kind == K[k], a) for k, a in arms.items()]))
    # Specification: the alias neither escapes nor becomes an element, and any new
    # location holding it is itself on the worklist.
    writes = Or([kind == K[k] for k in ('SET', 'INIT_VALUE', 'INIT_LITERAL')])
    stores = Or(kind == K['STORE'], kind == K['STORE_ELEM'])
    tracked = And(same_group, kind != K['OTHER'],
                  Implies(kind != K['DEBUG'], at == 0),
                  Implies(writes, Not(dup)),
                  Implies(kind == K['STORE'], Or(dst == 0, And(dst == 1, dst_array))),
                  Implies(kind == K['STORE_ELEM'], And(dst_array, path == 1, field == 0)))
    prove('alias use is tracked', And(dom, accept()), tracked)
    prove('single bulk initializer', And(dom, accept(), Or(kind == K['INIT_VALUE'], kind == K['INIT_LITERAL'])),
          And(Not(prior), is_raw))
    reject('array stored into itself', And(dom, accept(selfstore=False)), tracked, kind, dup)
    reject('cross-lambda capture accepted', And(dom, accept(group=False)), tracked, kind, same_group)
    reject('raw stored in length field', And(dom, accept(zero=False)), tracked, kind, field)
    reject('unknown use accepted', And(dom, accept(other=True)), tracked, kind)
    reject('store to untracked slot', And(dom, accept(exact=False)), tracked, kind, dst)

    # Slot uses. use: 0 debug, 1 store into slot, 2 load, 3 GEP, 4 load struct then FIELD, 5 other.
    use, f, gk = Ints('slotUse fieldIdx gepUser')
    known, addr = Bools('valueIsAlias slotIsAddress')
    sdom = And(use >= 0, use <= 5, f >= 0, gk >= 0, gk <= 3)  # gk: debug, load, store, other
    def slot(alias=True, fields=True):
        inner = And(Or(f == 0, f == 1, f == 2) if fields else True,
                    Implies(f == 0, And(gk != 3, Implies(gk == 2, And(addr, known if alias else True)))),
                    Implies(f != 0, Or(gk <= 1, And(gk == 2, addr))))
        return Or(use == 0, And(use == 1, addr, Implies(f == 0, known if alias else True),
                                Or(f == 0, f == 1, f == 2) if fields else True),
                  And(use == 2, addr), And(use == 3, inner),
                  And(use == 4, Or(f == 0, f == 1, f == 2) if fields else True))
    writes0 = Or(And(use == 1, f == 0), And(use == 3, f == 0, gk == 2))
    clean = And(use != 5, Implies(writes0, known), Implies(Or(use == 1, use >= 3), f <= 2))
    prove('slot holds only aliases', And(sdom, slot()), clean)
    reject('foreign raw array in slot', And(sdom, slot(alias=False)), clean, use, f, known)
    reject('unknown Array field', And(sdom, slot(fields=False)), clean, use, f)

    # Worklist closure: a drained queue is closed under store/load edges, so paths stay inside.
    S = Function('seen', IntSort(), BoolSort())
    edge = Function('flows', IntSort(), IntSort(), BoolSort())
    x, y, z = Ints('x y z')
    closed = And(Implies(And(S(x), edge(x, y)), S(y)), Implies(And(S(y), edge(y, z)), S(z)))
    prove('alias closure induction', And(closed, S(x), edge(x, y), edge(y, z)), S(z))
    reject('undrained queue', And(Implies(And(S(x), edge(x, y)), S(y)), S(x), edge(x, y), edge(y, z)), S(z), x, y, z)

    # Accumulate CollectExactTypes over storedValues. Bit i = type i.
    stored, result, ty, ok = BitVec('storedTypes', 32), BitVec('resultTypes', 32), BitVec('nextType', 32), Bool('collected')
    literal = Bool('fromLiteralInit')
    prove('result covers every stored type', And(stored & ~result == 0, ok), (stored | ty) & ~(result | ty) == 0)
    reject('literal elements forgotten', And(stored & ~result == 0, ok, ty != 0),
           (stored | ty) & ~If(literal, result, result | ty) == 0, stored, result, ty, literal)


def refute_bfs(label, *args):
    try:
        bfs(label, *args)
    except AssertionError as error:
        print('REJECT ' + label + ' SAT ' + str(error))
        counts['negative'] += 1
    else:
        raise AssertionError('mutant survived: ' + label)


def initialization():
    n, ops, i, j, at_init, at_read = Ints('n operands i j initPos firstRead')
    # Forms A/B: the scan accepts only if the initializer precedes every blocked read.
    base = And(n > 0, j >= 0, j < n, at_init > 0, at_read > 0, at_init != at_read)
    prove('literal initializer covers', And(base, n == ops - 1, at_init < at_read),
          And(j + 1 >= 1, j + 1 < ops, at_init < at_read))
    reject('literal operand off by one', And(base, n == ops), j + 1 < ops, n, ops, j)
    size = Int('initSize')
    prove('by-value initializer covers', And(base, size == n, at_init < at_read), j < size)
    reject('by-value size ignored', And(base, size > 0), j < size, n, size, j)

    # Form C: remaining = number of uncovered indices below n, for the full limit 64.
    c = Bools(' '.join('c%d' % k for k in range(64)))
    rem, idx = Ints('remaining idx')
    count = Sum([If(And(k < n, Not(c[k])), 1, 0) for k in range(64)])
    small = And(n >= 1, n <= 64)
    prove('remaining zero means covered', And(small, rem == count, rem == 0),
          And([Implies(k < n, c[k]) for k in range(64)]))
    for k in range(64):
        after = Sum([If(And(q < n, Not(True if q == k else c[q])), 1, 0) for q in range(64)])
        prove('covered step %d' % k, And(small, k < n, Not(c[k]), rem == count), rem - 1 == after)
    d = Bools('d0 d1 d2 d3')
    dc = Sum([If(d[k], 0, 1) for k in range(4)])
    da = Sum([If(Or(d[k], idx == k), 0, 1) for k in range(4)])
    prove('dedup counter', And(idx >= 0, idx < 4, Not(Or([And(idx == k, d[k]) for k in range(4)])), rem == dc), rem - 1 == da)
    reject('duplicate index counted twice', And(idx >= 0, idx < 4, rem == dc), rem - 1 == da, idx, rem)
    reject('index out of range counted', And(rem == dc, idx >= 0, Not(Or([And(idx == k, d[k]) for k in range(4)]))),
           rem - 1 == da, idx)

    # Form D: j is an arbitrary index. F is membership of j in the filled set.
    F = Bool('filled_j')
    pre = And(n >= 0, j >= 0, j < n)
    inv = lambda i, F: And(i >= 0, i <= n, Implies(j < i, F))
    prove('fill loop entry', pre, inv(IntVal(0), F))
    prove('fill loop step', And(pre, inv(i, F), i < n), inv(i + 1, Or(F, j == i)))
    prove('fill loop exit', And(pre, inv(i, F), Not(i < n)), F)
    reject('counter starts at one', pre, inv(IntVal(1), F), j, F)
    reject('counter advances by two', And(pre, inv(i, F), i + 2 <= n), inv(i + 2, Or(F, j == i)), i, j, F)
    reject('limit shorter than array', And(pre, inv(i, F), Not(i < n - 1)), F, i, j, n)
    reject('write follows increment', And(pre, inv(i, F), i < n), inv(i + 1, Or(F, j == i + 1)), i, j)

    # CFG protocol and allocation re-entry. An alias may name the instance of an
    # earlier outer iteration. State: block, old length or -1, len, i, filled mask.
    def succ(stale=False, skip=False, early=False, trap=True):
        def go(s):
            b, old, ln, k, mask = s
            if b == 'alloc': return [('head', old, m, 0, 0) for m in range(4)]
            if b == 'head': return [('body' if k < ln else 'exit', old, ln, k, mask)]
            if b == 'body':
                out = [('latch', old, ln, k, mask)]
                if skip and k + 1 <= ln: out.append(('head', old, ln, k + 1, mask))
                if early: out.append(('exit', old, ln, k, mask))
                return out
            if b == 'latch':
                if stale:
                    # The write lands in the older array. Bounds failure raises.
                    if trap and k >= old: return [('raise', old, ln, k, mask)]
                    return [('head', old, ln, k + 1, mask)]
                return [('head', old, ln, k + 1, mask | 1 << k)]
            if b == 'exit': return [('alloc', ln, 0, 0, 0)]
            return []
        return go
    full = lambda s: s[0] != 'exit' or s[4] == (1 << s[2]) - 1
    start = ('alloc', -1, 0, 0, 0)
    bfs('form D current instance', start, succ(), full)
    bfs('form D stale instance traps first', start, succ(stale=True), full)
    refute_bfs('form D unchecked stale write', start, succ(stale=True, trap=False), full)
    refute_bfs('form D continue skips latch', start, succ(skip=True), full)
    refute_bfs('form D early exit', start, succ(early=True), full)

    # ConstantIntValue feeds every form. INT literals keep raw 64-bit two's complement.
    v, bits = Ints('literal bits')
    encoded = And(v >= IMIN, v <= IMAX, bits == If(v < 0, v + U64, v))
    finding('F1 ConstantIntValue checked narrowing', And(encoded, v == -1), bits <= IMAX, v, bits)
    prove('ConstantIntValue nonnegative literals', And(encoded, v >= 0), And(bits <= IMAX, bits == v))
    prove('BCHIRCellFromUInt64 total', And(encoded, bits > IMAX),
          And(U64 - 1 - bits >= 0, U64 - 1 - bits <= IMAX, -(U64 - 1 - bits) - 1 >= IMIN, -(U64 - 1 - bits) - 1 == v))
    reject('cell decode without minus one', And(encoded, bits > IMAX), -(U64 - 1 - bits) == v, v, bits)
