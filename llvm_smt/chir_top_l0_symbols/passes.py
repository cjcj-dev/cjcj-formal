"""ArenaDevirtualization.RunOnPackageWithCandidates and the private ArenaRulesChecking.Replay."""
import re
from core import *
from tables import enum, finite


def source(file):
    return (SRC / 'opt' / file).read_text()


def dispatch():
    text = source('ArenaDevirtualization.cj')
    cold = int(re.search(r'ARENA_OPEN_WORLD_GUARDS_PER_CALLER = (\d+)', text)[1])
    hot_budget = int(re.search(r'let armBudget = if \(hot\) \{ (\d+) \}', text)[1])
    require((cold, hot_budget) == (8, 12), 'arm budgets')
    iface, closed, hot, gx, covered, xcovered = Bools('interface closed hot guardExhaustive guardCovers exactCovers')
    n, elems, exact = Ints('targets elementTypes exactArms')
    # Callee contracts read from GuardTargets, ExactSetGuardTargets and AnalyzeRawArray.
    dom = And(n >= 0, n <= 4, elems >= 0, exact >= 0, exact <= elems,
              Implies(gx, And(closed, Not(iface), n >= 2, covered)),
              Implies(And(elems >= 2, exact == elems), xcovered))
    def select(all_arms=True, open_two=False):
        first = If(iface, n > 0, If(closed, n >= 2, If(open_two, n >= 1, n == 1)))
        retry = Or(Not(first), And(hot, Not(gx), n >= 2))
        take = And(retry, elems >= 2, elems <= 4, exact == elems if all_arms else exact >= 2)
        return Or(first, take), If(take, exact, n), Or(take, gx), If(take, xcovered, covered), take
    ok, size, exh, cov, take = select()
    prove('selected guard set', And(dom, ok), And(size >= 1, size <= 4, Implies(exh, And(size >= 2, cov))))
    prove('class sites open world', And(dom, ok, Not(iface), Not(closed), Not(take)), And(size == 1, Not(exh)))
    ok, size, exh, cov, take = select(all_arms=False)
    reject('partial exact set is exhaustive', And(dom, ok), Implies(exh, cov), elems, exact)

    # GuardDispatch chain. t = exact arm types, R = runtime receiver type.
    R, k = Ints('receiverType armCount')
    t = Ints('t0 t1 t2 t3')
    method = Function('method', IntSort(), IntSort())
    exhaustive, member = Bools('exhaustive receiverCovered')
    invoke = method(R)
    def chain(order, exhaustive, target=method):
        call = invoke
        for p in reversed(range(4)):
            here = If(And(exhaustive, p == k - 1), target(order[p]), If(R == order[p], target(order[p]), call))
            call = If(p < k, here, call)
        return call
    inset = Or([And(p < k, R == t[p]) for p in range(4)])
    cdom = And(k >= 1, k <= 4, Distinct(*t), member == inset, Implies(exhaustive, And(k >= 2, member)))
    prove('guard chain equals virtual dispatch', cdom, chain(t, exhaustive) == invoke)
    # Hot-first ordering is a permutation. Adjacent swaps generate all of them.
    for p in range(3):
        swapped = t[:p] + [t[p + 1], t[p]] + t[p + 2:]
        prove('priority swap %d' % p, And(cdom, p + 1 < k), chain(swapped, exhaustive) == invoke)
    free = And(k >= 1, k <= 4, Distinct(*t), member == inset)
    reject('open set treated as exhaustive', And(free, k >= 2), chain(t, BoolVal(True)) == invoke, R, k, *t)
    bad = [t[1], t[0], t[2], t[3]]
    def shuffled(x): return method(If(x == t[0], t[1], If(x == t[1], t[0], x)))
    reject('targets reordered without types', cdom, chain(t, exhaustive, shuffled) == invoke, R, k, *t)

    # Per-caller budgets. Hot sites run first, so the count only has to respect 12 there.
    arms, add = Ints('arms add')
    limit = If(hot, hot_budget, cold)
    guard = And(arms < limit, arms + add <= limit)
    prove('open-world arm budget', And(arms >= 0, arms <= hot_budget, add >= 1, add <= 4, guard),
          And(arms + add <= limit, arms + add <= hot_budget))
    reject('budget checks arms only', And(arms >= 0, add >= 1, add <= 4, arms < limit), arms + add <= limit, arms, add, hot)
    bfs('arm budget over sites', (True, 0), lambda s: [
        (h, s[1] + a) for h in ((True, False) if s[0] else (False,)) for a in range(1, 5)
        if s[1] < (hot_budget if h else cold) and s[1] + a <= (hot_budget if h else cold)] + [(False, s[1])],
        lambda s: s[1] <= hot_budget)

    # Linkage rule: an exported open-world body never gains an internal callee.
    exported, l0, l1 = Bools('exported internal0 internal1')
    emit = Or(closed, Not(exported), Not(Or(l0, l1)))
    prove('linkage filter', And(emit, Not(closed), exported), And(Not(l0), Not(l1)))
    reject('linkage checks first arm only', And(Or(closed, Not(exported), Not(l0)), Not(closed), exported), And(Not(l0), Not(l1)), l0, l1)

    # Edit accounting for one body. A guarded site always emits at least one arm.
    direct, sites = Ints('directEdits guardedArms')
    changed = direct + sites
    prove('edited body reported', And(direct >= 0, sites >= 0, Or(direct > 0, sites > 0)), And(changed != 0, Not(changed == 0)))
    reject('guard arms not counted', And(direct >= 0, sites >= 0, Or(direct > 0, sites > 0)), direct != 0, direct, sites)
    mono, special, body, inline = Bools('mono specialized hasBody inlineDirect')
    sp = And(Not(mono), special)
    dr = Or(And(mono, inline), And(Not(mono), Not(special), inline, body))
    prove('inline worklists disjoint', True, Not(And(sp, dr)))
    reject('specialized also direct', True, Not(And(sp, Or(dr, And(inline, body)))), mono, special, body, inline)


def replay():
    text = source('ArenaRulesChecking.cj')
    body = text[text.index('private func Replay('):]
    body = body[:body.index('\n    }\n')]
    rules = re.findall(r'\| (\w+)', re.search(r'enum ArenaRule \{(.+?)\}', text)[1])
    top = [m for a in re.findall(r'^            case (ArenaRule\..+?) =>', body, re.M) for m in re.findall(r'ArenaRule\.(\w+)', a)]
    # Branch, Assign appear once more in the two leading single-purpose matches.
    extra = [r for r in top if top.count(r) > 1]
    require(set(top) == set(rules) and set(extra) == {'Branch', 'Assign'} and len(rules) == 14, 'rule coverage')
    finite('replay rule totality', rules, lambda r: r if r in top else 'NONE', lambda r: r,
           lambda r: 'NONE' if r == 'Step' else r)

    # ArenaRuleToken throws outside arithmetic. Check the domains that reach it.
    kinds = enum('Enums', 'ExprKind')
    arith = re.search(r'private func ArenaRuleToken.+?\n\}', text, re.S)[0]
    token = {k: v for a, v in re.findall(r'case (ExprKind.+?) => "(.+?)"', arith) for k in re.findall(r'ExprKind\.(\w+)', a)}
    local = dict(re.findall(r'case ExprKind\.(\w+) => "(.+?)"', body))
    unary = kinds[kinds.index('NEG'):kinds.index('BITNOT') + 1]
    binary = kinds[kinds.index('ADD'):kinds.index('OR') + 1]
    spelling = dict(NEG='-', NOT='!', BITNOT='~', ADD='+', SUB='-', MUL='*', DIV='/', MOD='%', EXP='**', LSHIFT='<<',
                    RSHIFT='>>', BITAND='&', BITOR='|', BITXOR='^', LT='<', GT='>', LE='<=', GE='>=', EQUAL='==',
                    NOTEQUAL='!=', AND='&&', OR='||')
    require(set(unary + binary) == set(spelling), 'operator range')
    finite('unused operator token', unary + binary, lambda k: local.get(k, token.get(k, 'THROW')), spelling.get,
           lambda k: token.get(k, 'THROW'))
    ranges = source('ArenaRangeAnalysis.cj')
    emitted = re.findall(r'ExprKind\.(\w+)', re.search(r'func ArenaArith.+?=> true', ranges, re.S)[0]) + ['EXP']
    require(len(emitted) == 7, 'arithmetic domain')
    finite('overflow token', emitted, lambda k: token.get(k, 'THROW'), spelling.get,
           lambda k: 'THROW' if k == 'EXP' else token[k])

    # Shift note: rank below the bias is exactly a negative right operand.
    for w in (8, 16, 32, 64):
        for signed in (False, True):
            bits = BitVec('shiftBits', w)
            bias = BitVecVal(1 << (w - 1) if signed else 0, w)
            prove(f'shift sign note {w} {signed}', True, ULT(bits ^ bias, bias) == (bits < 0 if signed else BoolVal(False)))
    raw = BitVec('rawShift', 8)
    reject('sign note on raw bits', True, ULT(raw, BitVecVal(128, 8)) == (raw < 0), raw)

    # Bounds operand: GET(array, index...), SET(array, value, index...), method(callee, this, index...).
    form, dim, dims = Ints('boundsForm dimension dimensions')
    first = If(form == 0, 1, 2)
    layout = And(form >= 0, form <= 2, dims >= 1, dim >= 0, dim < dims, Implies(form == 2, dims == 1))
    prove('bounds index operand', layout, And(first + dim >= If(form == 0, 1, 2), first + dim < If(form == 0, 1, 2) + dims))
    reject('VARRAY_GET uses set layout', And(layout, form == 0), 2 + dim < 1 + dims, dim, dims)

    # Range gates and duplicate-hint suppression for ArenaRule.Dead.
    assign, valid, cross = Bools('assign validRange crossPackage')
    prove('invalid range silent except assign', True, Implies(And(Not(valid), Not(And(Not(assign), Not(valid)))), assign))
    reject('assign gate removed', True, Implies(assign, valid), assign, valid)
    b, e, hb, he, fb, fh, p = Ints('begin end hintBegin hintEnd file hintFile point')
    force = Bool('forceHint')
    wf = And(b <= e, hb <= he)
    hint = Or(force, fb != fh, e < hb, he < b)
    prove('hint only omitted on overlap', And(wf, Not(hint)), And(fb == fh, mx(b, hb) <= mn(e, he)))
    prove('disjoint hint kept', And(wf, fb == fh, mx(b, hb) > mn(e, he)), hint)
    reject('hint file ignored', And(wf, Not(Or(force, e < hb, he < b))), fb == fh, fb, fh)
    # Dead-code labels: flag bit 0 gates operator/call. Kind has already lost its TRY_ prefix.
    calls = re.search(r'let call = (.+)', body)[1]
    named = set(re.findall(r'ExprKind\.(\w+)', calls))
    plain = dict(re.findall(r'case ExprKind\.(TRY_\w+) => ExprKind\.(\w+)', (SRC / 'Enums.cj').read_text().split('func PlainExprKind')[1].split('\n}')[0]))
    family = [k for k in kinds if re.fullmatch(r'(TRY_)?(APPLY|INVOKE|INVOKESTATIC)', k)]
    # Pin today's labels exactly. The two TRY_ rows are the observation in FINDINGS.md.
    want = dict(APPLY=True, INVOKE=True, INVOKESTATIC=True, TRY_APPLY=True, TRY_INVOKE=False, TRY_INVOKESTATIC=False)
    require(set(want) == set(family), 'call family')
    finite('dead call label', family, lambda k: plain.get(k, k) in named, want.get,
           lambda k: False if k == 'APPLY' else plain.get(k, k) in named)
    i = Int('call_kind_row')
    row = family.index('TRY_INVOKE')
    finding('O2 dead TRY_INVOKE loses the call label', i == row,
            Or([i == j for j, k in enumerate(family) if plain.get(k, k) in named]), i)


def mn(x, y): return If(x < y, x, y)
def mx(x, y): return If(x > y, x, y)
