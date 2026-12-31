#!/usr/bin/env python3
"""Wave 31. Source-pinned SMT models of selected paths, with paired mutations."""
import hashlib
import json
from pathlib import Path
import re
import time

from z3 import (And, BitVec, Bool, Bools, Concat, If, Implies, Int, Ints, Not,
                Or, Solver, StrFromCode, String, Strings, sat, unsat)

HERE = Path(__file__).resolve().parent
import os
ROOTS = {
    'stdlib': Path(os.environ.get('STDLIB_ROOT') or '/root/cj_build/wt_010_perf_stdlib').resolve(),
    'stdx': Path(os.environ.get('STDX_ROOT') or '/root/cj_build/wt_010_perf_stdx').resolve(),
    'tools': Path(os.environ.get('TOOLS_ROOT') or os.environ.get('CJCJ_TOOLS_ROOT') or '/root/cj_build/wt_010_fix_tools').resolve(),
}
MANIFEST_SHA256 = '05564e64b43da1a09f25f2312b8b206d079ce6890aeca49b5d5db14372eb55c1'
anchors, body = {}, {}
checked, findings = set(), set()


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def bind():
    data = (HERE / 'anchors.json').read_bytes()
    require(hashlib.sha256(data).hexdigest() == MANIFEST_SHA256, 'manifest changed')
    for a in json.loads(data)['anchors']:
        i = a['rank']
        root = ROOTS[a['repo']]
        path = (root / a['file']).resolve()
        require(path.is_relative_to(root), 'path outside pinned tree')
        src = path.read_bytes()
        require(hashlib.sha256(src).hexdigest() == a['sha256'], f'source drift {path}')
        lines = src.decode().splitlines()[a['line'] - 1:a['end']]
        require(lines[0].strip().startswith(a['signature']) and lines[-1].strip() == '}',
                f'declaration mismatch {path}:{a["line"]}')
        anchors[i], body[i] = a, '\n'.join(lines)
    require(set(anchors) == set(range(1, 41)), 'wrong coverage')


def solve(label, expected, *constraints):
    solver = Solver()
    solver.set(timeout=5000)
    solver.add(*constraints)
    result = solver.check()
    if result != expected:
        detail = solver.model() if result == sat else solver.reason_unknown()
        raise RuntimeError(f'{label} expected {expected}, got {result} {detail}')
    if result == sat:
        return ' '.join(str(solver.model()).split())


def check(i, edit, domain, actual, mutant, contract):
    """A mutant must violate the identical postcondition under the same premises."""
    a = anchors[i]
    name = a['model']
    require(i not in checked, f'duplicate {name}')
    solve(name + ' premises', sat, domain)
    solve(name, unsat, domain, Not(contract(actual)))
    witness = solve(name + ' mutant', sat, domain, Not(contract(mutant)))
    checked.add(i)
    print(f'PASS {i:02} {name} {a["symbols"][0]} UNSAT | KILLED {edit} SAT {witness}')


def finding(i, label, *constraints):
    witness = solve(label, sat, *constraints)
    findings.add(i)
    print(f'FINDING {i:02} {label} SAT {witness}')


def table(key, values, default=-1):
    result = default
    for j in reversed(range(len(values))):
        result = If(key == j, values[j], result)
    return result


def ast_and_strings():
    # 2. Argument and FuncParam lists. Each element emits a nonempty payload
    # and optionally one terminal comma. Include the post-loop removal.
    n, j = Ints('size index')
    comma = Bool('already_comma')
    last = j == n - 1
    have = If(comma, 1, 0)
    add = If(And(Not(comma), Not(last)), 1, 0)
    trim = If(And(last, comma), 1, 0)
    check(2, 'omit terminal comma removal', And(j >= 0, j < n),
          have + add - trim, have + add, lambda count: count == If(last, 0, 1))

    # 8. Read the delimiter sites for every array specialization.
    cases = re.split(r'case elems: Array<\w+> =>', body[8])[1:]
    require(len(cases) == 11, 'missing array cases')
    kind = Int('kind')
    brackets = table(kind, [s.count('TokenKind.LSQUARE') + s.count('TokenKind.RSQUARE')
                            for s in cases])
    commas = table(kind, [s.count('TokenKind.COMMA') for s in cases])
    check(8, 'emit separator after last element', And(kind >= 0, kind < 11, n >= 0),
          brackets + If(n > 0, n - 1, 0) * commas, brackets + n * commas,
          lambda overhead: overhead == If(n == 0, 2, n + 1))

    # 13. One nonoverlapping match in either the cached or spilled copy loop.
    src, dst, pos, old, new, delta = Ints('source dest match old new prior_delta')
    next_dst = dst + (pos - src) + new
    check(13, 'advance source by replacement width',
          And(src >= 0, dst >= 0, dst - src == delta, src <= pos,
              pos + old <= n, n <= 2**32 - 1, old > 0, new >= 0),
          pos + old, pos + new,
          lambda cursor: And(cursor > src, cursor <= n,
                             next_dst + n - cursor == n + delta + new - old))

    # 16. Alphabet quotient of the ordinary ASCII loop. -1 is absorbing.
    chars = Ints('c0 c1 c2 c3')
    def mode(allow_digit):
        state = 0
        for c in chars:
            alpha, digit, op = c == 0, c == 1, c == 2
            state = If(state == 0, If(Or(alpha, And(allow_digit, digit)), 1, If(op, 2, -1)),
                       If(And(state == 1, Or(alpha, digit)), 1,
                          If(And(state == 2, op), 2, -1)))
        return state > 0
    grammar = Or(And(chars[0] == 0, *[c <= 1 for c in chars[1:]]),
                 And(*[c == 2 for c in chars]))
    check(16, 'permit digit lead', And(*[And(c >= 0, c <= 3) for c in chars]),
          mode(False), mode(True), lambda accepted: accepted == grammar)

    # 36. Nonempty delimiter, positive cap >1, a retained segment at a match.
    total, limit, fill, width = Ints('retained limit filled width')
    count = If(limit < total, limit, total)
    rest = And(fill == count - 1, total > count)
    check(36, 'truncate capped last item at delimiter',
          And(limit > 1, fill >= 0, fill < count, src >= 0, pos >= src,
              width > 0, src >= fill*width, pos + width <= n,
              n >= pos + (total-fill-1)*width),
          If(rest, n - src, pos - src), pos - src,
          lambda length: And(length >= 0, src + length <= n,
                             src + length == If(And(fill + 1 == limit, total > limit), n, pos)))


def collections():
    # 12. Full-hash candidate. 0 scan, 1 reload slot, 2 saved value, 3 restart.
    eq, changed = Bools('equal modified')
    hit = If(Not(changed), 1, 2)
    check(12, 'continue stale scan on miss', True,
          If(eq, hit, If(changed, 3, 0)), If(eq, hit, 0),
          lambda action: And((action == 3) == And(changed, Not(eq)),
                             (action == 1) == And(eq, Not(changed)),
                             (action == 2) == And(eq, changed),
                             (action == 0) == And(Not(eq), Not(changed))))

    # 28. Getter after equality callback. Re-lookup may throw on a vanished key.
    saved, slot, fresh = Ints('saved slot fresh')
    found = Bool('found')
    def lookup(reload):
        return (And(Not(eq), changed, Not(found)),
                If(eq, If(reload, slot, saved), fresh))
    check(28, 'reload invalidated slot', Or(eq, changed), lookup(Not(changed)), lookup(True),
          lambda result: And(Implies(eq, And(Not(result[0]),
                                             result[1] == If(changed, saved, slot))),
                             Implies(Not(eq), And(result[0] == Not(found),
                                                  Implies(found, result[1] == fresh)))))

    # 21/22. Stable comparison step in each direction, including the cursor gap.
    left, right, ti, s, remaining = Ints('left right dest live_cursor buffered')
    for i, forward in [(21, True), (22, False)]:
        direction = 1 if forward else -1
        def step(gt):
            buffered = Not(gt)
            return (If(gt, right if forward else left, left if forward else right),
                    buffered, s + If(gt, direction, 0), remaining - If(buffered, 1, 0))
        def invariant(out):
            key, used_buffer, cursor, count = out
            return And(key <= left if forward else key >= left,
                       key <= right if forward else key >= right,
                       Implies(left == right, used_buffer),
                       (cursor - (ti + direction)) * direction == count)
        check(i, 'take live run on tie', And(remaining >= 2, ti >= 1, s >= 1,
              (s - ti)*direction == remaining),
              step(left > right), step(left >= right), invariant)

    # 27. Descending suffix after an equal prefix. Compose reversal and rotation.
    e, r, x, y = Ints('prefix suffix x y')
    def dest(k):
        return If(k < e, k + r, e + r - 1 - k)
    def order(pair):
        a, b = pair
        return And(a >= 0, a < e+r, b >= 0, b < e+r, If(y < e, a < b, a > b))
    check(27, 'reverse equal prefix too', And(e >= 2, r >= 1, x >= 0, x < y, y < e+r),
          (dest(x), dest(y)), (e+r-1-x, e+r-1-y), order)


def rounding():
    # 17. Nearest-even from quotient/remainder for exponent 1006..1066.
    q, rem, half = Ints('quotient remainder half')
    inc = Or(rem > half, And(rem == half, q % 2 == 1))
    def nearest(v):
        error = If(v == q, 0, 2*half) - rem
        return And(Or(v == q, v == q+1), error >= -half, error <= half,
                   Implies(Or(error == half, error == -half), v % 2 == 0))
    mantissa = Int('mantissa')
    check(17, 'round ties up', And(q >= 0, half > 0, rem >= 0, rem < 2*half,
          mantissa >= 2**52, mantissa < 2**53,
          Or(*[And(half == 2**h, q*2**(h+1) + rem == mantissa*15625)
               for h in range(2, 63)])),
          q + If(inc, 1, 0), q + If(rem >= half, 1, 0), nearest)

    # 29. Exponents 1002..1004. Low limb supplies the sticky bit.
    hi, lo, k = Ints('high low shift')
    unit = 2**64
    d = table(k, [1, 2, 4, 8])
    def rounded(sticky):
        tie = And(rem == d/2, Or(sticky, q % 2 == 1))
        return q + If(Or(rem > d/2, tie), 1, 0)
    def exact(v):
        error = (table(k, [v, 2*v, 4*v, 8*v]) - hi)*unit - lo
        return And(2*error >= -d*unit, 2*error <= d*unit,
                   Implies(Or(2*error == d*unit, 2*error == -d*unit), v % 2 == 0))
    # Expand the three constant divisors to keep the arithmetic linear.
    domain = And(k >= 1, k <= 3, lo >= 0, lo < unit, rem >= 0, rem < d,
                 mantissa >= 2**52, mantissa < 2**53, hi*unit + lo == mantissa*15625,
                 hi == table(k, [q, 2*q, 4*q, 8*q]) + rem)
    check(29, 'discard sticky bit', domain, rounded(lo != 0), rounded(False), exact)

    # 30. Local overload, 1067..1074. Fractional scaling fits UInt32.
    shift, frac = Ints('shift fractional_bits')
    div = table(shift-1, [2**s for s in range(1, 9)])
    scaled = frac * 1000000
    def valid(v):
        error = table(shift-1, [v * 2**s for s in range(1, 9)]) - scaled
        return And(scaled < 2**32, v >= 0, v < 1000000, 2*error >= -div,
                   2*error <= div, Implies(Or(2*error == div, 2*error == -div), v % 2 == 0))
    check(30, 'truncate local fraction', And(shift >= 1, shift <= 8, frac >= 0, frac < div,
          q == scaled/div, rem == scaled%div, half == div/2), q + If(inc, 1, 0), q, valid)


def chir_tables():
    # Symbolic enum domains are numbered by name, independent of source case order.
    enc = re.findall(r'case (?:e: (\w+)|_) =>\s+exprKind\[.*?ExpressionElem_(\w+)', body[3])
    dec = re.findall(r'case .*?ExpressionElem_(\w+) =>\s+let exprFormat = '
                     r'pkgFormat.GetExprsAs(\w+)\(id-1\)', body[37])
    names = sorted((name or 'Expression').upper() for name, _ in enc)
    require(len(set(names)) == len(enc) == len(dec) == 23, 'CHIR cases incomplete')
    encode = {names.index((name or 'Expression').upper()): names.index(tag) for name, tag in enc}
    decode = {names.index(tag): names.index(name.upper()) for tag, name in dec}
    tags = [encode[j] for j in range(23)]
    accessors = [decode[j] for j in range(23)]
    kind, eid, size = Ints('kind id size')
    domain = And(kind >= 0, kind < len(names), eid >= 1, eid <= size, size < 2**32)
    tag = table(kind, tags)
    check(3, 'mistag Branch as Debug', domain,
          (eid-1, tag), (eid-1, If(kind == names.index('BRANCH'), names.index('DEBUG'), tag)),
          lambda out: And(out[0] >= 0, out[0] < size, out[0]+1 == eid, out[1] == kind))
    # Cold cache and supported tag, including Lambda and the plain Expression.
    check(37, 'use one-based read index', domain,
          (eid-1, table(tag, accessors)), (eid, table(tag, accessors)),
          lambda out: And(out[0] == eid-1, out[1] == kind))

    codes = dict(re.findall(r'case ' + chr(96) + r'?(\w+)' + chr(96) + r'?\s*=>\s*(\d+)', body[18]))
    kinds = ('Invalid Int8 Int16 Int32 Int64 IntNative UInt8 UInt16 UInt32 UInt64 UIntNative '
             'Float16 Float32 Float64 Bool Rune Unit Nothing CPointer CString ClassLike Enum '
             'Struct Tuple RawArray VArray Generic Ref Box This Func').split()
    values = [int(codes[name]) for name in kinds]
    check(18, 'alias Box to Ref', And(kind >= 0, kind < len(kinds)),
          table(kind, values), table(kind, values[:28]+[27]+values[29:]), lambda v: v == kind)

    # Reconstruct factory names for modal-carrying primitives, incl. CString.
    factories = re.findall(r'case TypeKind\.(\w+) => (\w+)Type\.get(\w*)\(modal: modal\)',
                           body[11].replace(chr(96), ''))
    rebuilt = {kinds.index(k): kinds.index(suffix or base) for k, base, suffix in factories}
    require(len(rebuilt) == 19, 'modal factories incomplete')
    old, requested = Ints('old requested')
    def update(use_modal):
        rebuilt_kind = table(kind, [rebuilt.get(i, -1) for i in range(len(kinds))])
        return If(old == requested, kind, rebuilt_kind), If(old == requested, old, use_modal)
    check(11, 'keep old modal on rebuild', Or(*[kind == k for k in rebuilt]),
          update(requested), update(old), lambda out: And(out[0] == kind, out[1] == requested))

    # Each annotation case must read and set the same variant for a present value.
    pairs = re.split(r'case CHIRFormat_Annotation\.Annotation_(\w+) =>', body[23])
    variants = pairs[1::2]
    require(len(variants) == 14, 'annotation cases incomplete')
    def index(pattern, case):
        return variants.index(re.search(pattern, case).group(1).upper())
    readers = [index(r'GetAnnosAs(\w+)\(', s) for s in pairs[2::2]]
    writers = [index(r'setAnno<(\w+),', s) for s in pairs[2::2]]
    read, write = table(kind, readers), table(kind, writers)
    check(23, 'swap first two setters', And(kind >= 0, kind < len(variants)),
          (read, write), (read, If(kind < 2, 1-write, write)),
          lambda out: And(out[0] == kind, out[1] == kind))

    # Encode ordinary binary kinds by index, try variants by index + N.
    ops = ('Add Sub Mul Div Mod Exp LShift RShift BitAnd BitOr BitXor LT GT LE GE '
           'Equal NotEqual And Or').split()
    attempt = Bool('is_try')
    mapping = dict(re.findall(r'case (\w+) => (.+)', body[38]))
    def op_id(name):
        return ops.index(name.removeprefix('Try')) + (len(ops) if name.startswith('Try') else 0)
    outputs = []
    for op in ops:
        branches = re.findall(r'ExprKind\.(\w+)', mapping[op])
        outputs.append(If(attempt, op_id(branches[0]), op_id(branches[-1])))
    check(38, 'suppress try dispatch on shifts', And(kind >= 0, kind < len(ops)),
          table(kind, outputs), table(kind, outputs[:6]+[6, 7]+outputs[8:]),
          lambda v: And(v % len(ops) == kind, (v >= len(ops)) == And(attempt, kind < 8)))


def subtyping():
    # 31. Non-reference, equal data or bottom case. Identity precedes the cycle guard.
    same, visited, modal, same_data, bottom = Bools('same visited modal same_data bottom')
    def decision(seen):
        return If(same, True, If(seen, False, If(Not(modal), False, Or(same_data, bottom))))
    check(31, 'ignore previously visited pair',
          And(Or(same_data, bottom), Implies(same, And(modal, same_data))),
          decision(visited), decision(False),
          lambda result: result == Or(same, And(Not(visited), modal)))

    # Tuple helper (55-66) shares visited across both positions. Both compare
    # the same unequal, default-modal Nothing/Int64 pair. The first call adds it.
    first, second = Bools('first second')
    finding(31, 'repeated tuple pair rejected', Not(same), Not(visited), modal,
            Not(same_data), bottom, first == decision(visited),
            second == decision(Or(visited, Not(same))), first, Not(second))


def stdx_other():
    # 6. Size query excluded. Prove the buffer layout after the input guard.
    m, length, cap = Ints('modlen inlen outsize')
    ps = m - length - 3
    check(6, 'omit separator from capacity calculation',
          And(m > 0, m <= 2**31-1, cap >= m, length > 0, m >= 11, length <= m-11),
          ps, ps+1, lambda p: And(p >= 8, 2+p < m, 3+p+length == m, m <= cap))

    # 14. GCM streaming, one successful read. Count old/new bytes consumed.
    tail, n, tag = Ints('tail read tag')
    small = tail+n <= tag
    old = If(small, 0, If(n >= tag, tail, tail+n-tag))
    new = If(Or(small, n < tag), 0, n-tag)
    def split(pair):
        x, y = pair
        return And(0 <= x, x <= tail, 0 <= y, y <= n, Implies(y > 0, x == tail),
                   tail+n-x-y == If(tail+n < tag, tail+n, tag))
    check(14, 'retain one extra byte on short read', And(tag > 0, tail >= 0, tail <= tag, n > 0),
          (old, new), (If(And(Not(small), n < tag), old-1, old), new), split)

    # 9. All forward-edge DAGs of five notable segments. Source reverse
    # propagation vs Floyd-Warshall, each expression represents one row bit.
    N = 5
    edge = [[Bool(f'e{i}{j}') if i < j else False for j in range(N)] for i in range(N)]
    def propagate(order):
        rows = [row[:] for row in edge]
        for i in order:
            for b in range(i+1, N):
                for j in range(b+1, N):
                    rows[i][j] = Or(rows[i][j], And(edge[i][b], rows[b][j]))
        return rows
    reach = [row[:] for row in edge]
    for k in range(N):
        for i in range(k):
            for j in range(k+1, N):
                reach[i][j] = Or(reach[i][j], And(reach[i][k], reach[k][j]))
    check(9, 'propagate rows in ascending order', True,
          propagate(reversed(range(N))), propagate(range(N)),
          lambda rows: And(*[rows[i][j] == reach[i][j] for i in range(N) for j in range(i+1, N)]))

    # 39. Decimal extension and signed finalization, excluding fractional tails.
    u, digit = Ints('acc digit')
    negative = Bool('negative')
    top, limit = 2**64-1, 2**63
    value = 10*u+digit
    ok = And(u <= top//10, top-10*u >= digit)
    bound = If(negative, limit, limit-1)
    signed = If(negative, -value, value)
    check(39, 'reject negative Int64 minimum', And(u >= 0, u <= top, digit >= 0, digit <= 9),
          (ok, And(ok, value <= bound)), (ok, And(ok, value < limit)),
          lambda result: And(result[0] == (value <= top),
                             result[1] == And(signed >= -limit, signed < limit)))


def package_tools():
    # 1. Block-comment loop head. The second byte may be arbitrary at EOF.
    i, n, depth, line, c, d = Ints('pos size depth line byte next')
    opening = And(c == 47, i+1 < n, d == 42)
    closing = And(c == 42, i+1 < n, d == 47)
    def step(open_guard):
        return (i + If(Or(open_guard, closing), 2, 1),
                depth + If(open_guard, 1, If(closing, -1, 0)), line + If(c == 10, 1, 0))
    def valid(state):
        pos, nesting, row = state
        return And(i < pos, pos <= n, nesting >= 0,
                   (nesting == 0) == And(depth == 1, closing),
                   (pos == i+2) == Or(opening, closing), row-line == If(c == 10, 1, 0))
    check(1, 'drop opener lookahead bound',
          And(i >= 2, i < n, depth >= 1, line >= 1, 2*depth <= i,
              c >= 0, c <= 255, d >= 0, d <= 255),
          step(opening), step(And(c == 47, d == 42)), valid)

    # Ordinary double-quoted string, backslash then LF, then closing quote
    # and an identifier. This is scanner behavior, independent of parse success.
    token_line, after_escape = Ints('token_line after_escape')
    # Bytes [34, 97, 92, 10, 34, 32, 120]. The closing quote is byte 4.
    two = And(c == 92, i+1 < n)
    finding(1, 'escaped LF omitted from physical line count',
            line == 1, n == 7, i == 2, c == 92, d == 10,
            after_escape == i + If(two, 2, 1), after_escape == 4,
            token_line == line + If(c == 10, 1, 0),
            token_line != line + If(d == 10, 1, 0))

    # 25. Outer createForTarget only, independent of the nested per-set builder.
    guest, native, plugin, configured = Bools('guest native plugin configured')
    def classify(host):
        cross = And(Not(host), Or(configured, guest))
        return host, cross, If(cross, If(guest, 2, 1), 0)
    def target(state):
        host, cross, selected = state
        return And(Not(And(host, cross)), (selected == 2) == guest,
                   (selected == 1) == And(Not(guest), configured, Not(native), Not(plugin)),
                   (selected == 0) == Not(cross), (host == And(Not(guest), Or(native, plugin))))
    check(25, 'let native plugin override guest', Not(And(guest, native)),
          classify(And(Not(guest), Or(native, plugin))), classify(Or(native, plugin)), target)

    # 26. At a star, include the unconditional i++ after match.
    star = And(i+1 < n, c == 42)
    slash = And(i+2 < n, d == 47)
    def glob(triple):
        return i + 1 + If(star, If(triple, 2, 1), 0)
    check(26, 'leave slash after double star', And(i >= 0, i < n),
          glob(slash), glob(False),
          lambda end: And(i < end, end <= n, (end-i == 3) == And(star, slash),
                          (end-i == 1) == Not(star)))

    # Two-byte UTF-8 literal, no regex metacharacters. The loop emits one
    # Unicode scalar per byte rather than preserving the literal.
    a, b, literal = Ints('byte0 byte1 literal')
    emitted = String('emitted')
    finding(26, 'literal glob changes code points',
            a == 0xc3, b == 0xa9, literal == (a-192)*64 + b-128,
            literal == 0xe9, emitted == Concat(StrFromCode(a), StrFromCode(b)),
            emitted != StrFromCode(literal))


def lint_tools():
    # 4. A resolved VarDecl reference. 0 skip, 1 required global, 2 scope reference.
    decl, glob, pub, seen, init, member, mutable = Bools('decl global public seen init member mutable')
    depth = Int('spawn_depth')
    skip = Or(Not(decl), And(glob, pub), And(seen, Not(init)), member)
    def classify(spawn):
        return If(skip, 0, If(And(spawn, glob, mutable), 1, 2))
    eligible = And(decl, Or(Not(glob), Not(pub)), Or(Not(seen), init), Not(member))
    check(4, 'promote globals outside spawn', depth >= 0,
          classify(depth > 0), classify(depth >= 0),
          lambda v: And((v != 0) == eligible, (v == 1) == And(eligible, depth > 0, glob, mutable)))

    # 15. Recognized lock/unlock call. -2 unknown, -1 absent, >=0 concrete key.
    held, addr = Ints('held address')
    lock = Bool('lock')
    def transition(matches):
        return If(lock, If(addr < 0, -2, addr),
                  If(held >= 0, If(matches, -1, held), -1))
    def post(out):
        return And(Implies(lock, out == If(addr == -1, -2, addr)),
                   Implies(Not(lock), And((out == -1) == Or(held < 0, held == addr),
                                          Implies(out != -1, out == held))))
    check(15, 'release unrelated concrete lock', And(held >= -2, addr >= -1),
          transition(And(addr >= 0, held == addr)), transition(addr >= 0), post)

    # 24. Diagnostic callback for one argument, both rule modes.
    callee, canonicalize, verify, canon, tainted, path = Bools('callee mode verify canon tainted path')
    def report(skip_canon):
        skip = Or(Not(callee), And(canonicalize, Not(verify)),
                  And(Not(canonicalize), Or(verify, skip_canon)))
        return If(skip, False, And(tainted, path))
    check(24, 'warn on canonicalizer in verify mode', True, report(canon), report(False),
          lambda emits: emits == And(callee, tainted, path,
                                     If(canonicalize, verify, And(Not(verify), Not(canon)))))


def language_server():
    # 5. Interpolation with an unescaped opener and optional closing quote.
    start, size, op, dot, trim = Ints('start size open last_dot leading_spaces')
    quote = Bool('quote')
    end = start + size - If(quote, 1, 0)
    length = end - start - op - 2
    def insertion(bias):
        return If(dot >= 0, start+op+bias+dot, end-(length-trim))
    check(5, 'insert before dot', And(start >= 0, op >= 0, length >= 0, dot >= -1, dot < length,
          trim >= 0, trim <= length, Implies(dot >= 0, trim <= dot)),
          insertion(3), insertion(2),
          lambda at: And(at >= start+op+2, at <= end,
                         at-(start+op+2) == If(dot >= 0, dot+1, trim)))

    # 7. Frontend tokens emitted by one parsed entry, before retained language args.
    inp, obj, output, driver, keep, sep = Bools('input object output driver retained separated')
    def emit(drop):
        return If(inp, If(obj, 0, 1), If(drop, 0, 1 + If(sep, 1, 0)))
    check(7, 'drop retained driver options', True,
          emit(Or(output, And(driver, Not(keep)))), emit(Or(output, driver)),
          lambda count: And((count > 0) == Or(And(inp, Not(obj)),
                             And(Not(inp), Not(output), Or(Not(driver), keep))),
                            (count == 2) == And(count > 0, Not(inp), sep)))

    # 10. Model normal completion of indexing, without an exception during the walk.
    failed, cancel1, cancel2, cancel3, repair, compiled = Bools(
        'exception initial_cancel walk_cancel final_cancel repair compiled')
    errors = Int('errors')
    success = And(compiled, errors == 0)
    def probe(stop):
        return If(Or(failed, cancel1), False,
                  If(cancel2, False, And(repair, Not(success), Not(stop))))
    check(10, 'ignore cancellation after walk',
          And(errors >= 0, Implies(failed, Not(compiled)), Implies(cancel1, cancel2),
              Implies(cancel2, cancel3)), probe(cancel3), probe(False),
          lambda called: called == And(Not(failed), Not(cancel3), repair,
                                       Or(Not(compiled), errors > 0)))

    # 35. Two bindings on the selected line and path, resolved identities u and v.
    p, a, b, c, d, u, v = Ints('cursor a b c d identity1 identity2')
    def hits(inclusive):
        x = And(a <= p, p <= b if inclusive else p < b)
        y = And(c <= p, p <= d if inclusive else p < d)
        return If(And(x, y, u != v), -2, If(y, v, If(x, u, -1)))
    def select(result):
        x, y = And(p >= a, p < b), And(p >= c, p < d)
        return And((result == -1) == Not(Or(x, y)),
                   (result == -2) == And(x, y, u != v),
                   Implies(result >= 0, And(Implies(x, result == u), Implies(y, result == v))))
    check(35, 'include exclusive end', And(p >= 0, a >= 0, c >= 0, a < b, c < d, u >= 0, v >= 0),
          hits(False), hits(True), select)


def profiler():
    # 19. Wait status for a tracked thread, data acquisition succeeds.
    state = BitVec('wait_status', 32)
    stopped = state & 255 == 127
    event = state >> 16
    def action(exit_code):
        return If(stopped, If(event == 3, 1, If(event == exit_code, 2, 3)), 0)
    check(19, 'misclassify exit event', True, action(6), action(5),
          lambda a: And((a == 0) == Not(stopped), (a == 1) == And(stopped, event == 3),
                        (a == 2) == And(stopped, event == 6),
                        (a == 3) == And(stopped, event != 3, event != 6)))

    # 32. Accepted sections must fit before the fingerprint and after their predecessor.
    widths = list(map(int, re.search(r'widths: Array<Int64> = \[(.*?)\]', body[32])[1].split(',')))
    require(len(widths) == 8 and min(widths) > 0, 'invalid widths')
    idx, prev, off, end, count = Ints('section previous offset payload_end count')
    def accept(bias):
        return And(off >= prev, off <= end,
                   table(idx, [count <= (end-off)/w + bias for w in widths], False))
    check(32, 'allow one extra record', And(idx >= 0, idx < 8, prev >= 144, prev <= end,
          end <= 2**63-17, off >= 0, count >= 0, off < 2**64, count < 2**64),
          accept(0), accept(1),
          lambda ok: ok == And(prev <= off, off + table(idx, [count*w for w in widths]) <= end))

    # 33. Classify the API paths from source. One handler catches a failure
    # as 400, cluster-expand skips individual invalid ids. Other calls succeed.
    cases = re.split(r'case "(/api/[^"]+)" =>', body[33].split("case _ =>")[0])
    targets = cases[1::2]
    require(len(set(targets)) == len(targets) == 11, 'missing routes')
    children = targets.index('/api/dominance/children')
    cluster = targets.index('/api/dominance/cluster-expand')
    route = Int('route')
    bad = Bool('invalid_numeric_id')
    codes = [400 if 'return (400,' in case else 200 for case in cases[2::2]]
    require('UInt64.parse' in cases[2+2*cluster], 'cluster handler drift')
    def status(errors):
        return If(bad, table(route, errors), 200)
    mutant = codes.copy()
    mutant[cluster] = 400
    check(33, 'fail whole cluster on one invalid id', And(route >= 0, route < len(targets)),
          status(codes), status(mutant),
          lambda code: And((code == 400) == And(route == children, bad),
                           (code == 200) == Or(route != children, Not(bad))))


def hle():
    # 20. List tags, conditioned on successful recursive element parses.
    tag, count = Ints('tag count')
    opening, closing = Bools('opening closing')
    def parse(minimum):
        result = If(tag == 2, tag, If(count >= minimum, tag, -1))
        return If(opening, If(closing, result, -1), -1)
    check(20, 'accept empty union and intersection',
          And(tag >= 0, tag <= 2, count >= 0), parse(1), parse(0),
          lambda v: And((v == -1) == Or(Not(opening), Not(closing), And(count == 0, tag != 2)),
                        Implies(v >= 0, v == tag)))

    # 34. One arbitrary normalized name, two sibling methods. Classes and
    # interfaces start with owner generics. Namespace methods start fresh.
    ns, owner, first, second = Bools('namespace owner first second')
    inherited = And(Not(ns), owner)
    prior = Or(inherited, first)
    actual = If(ns, second, Or(prior, second))
    intended = Or(inherited, second)
    check(34, 'reuse namespace method generics', True,
          (prior, actual), (prior, Or(prior, second)),
          lambda out: And(out[0] == Or(inherited, first),
                          Implies(ns, out[1] == second),
                          Implies(Not(ns), Implies(intended, out[1]))))
    finding(34, 'sibling generic leaks', Not(ns), Not(owner), first, Not(second),
            actual, Not(intended))

    # 40. Primitive rendering is a left inverse of primitive type parsing.
    primitives = re.findall(r'case Identifier\("(\w+)"\) => (Ts\w+)\s*\n', body[20])
    render = dict(re.findall(r'case (Ts\w+) => "(\w+)"', body[40]))
    words = [w for w, _ in primitives]
    require(len(words) == 12, 'missing primitive cases')
    rendered = [words.index(render[t]) for _, t in primitives]
    check(40, 'swap string and number renderings', And(tag >= 0, tag < len(words)),
          table(tag, rendered), table(tag, [1, 0]+rendered[2:]), lambda v: v == tag)

    # Array(Intersection(A,B)) and Intersection(A,Array(B)).
    a, b, left, right = Strings('A B outer_array inner_array')
    def array_text(t, union):
        return If(union, Concat('(', t, ')[]'), Concat(t, '[]'))
    finding(40, 'distinct array trees render identically', a == 'A', b == 'B',
            left == array_text(Concat(a, ' & ', b), False),
            right == Concat(a, ' & ', array_text(b, False)), left == right)


def main():
    start = time.monotonic()
    bind()
    ast_and_strings()
    collections()
    rounding()
    chir_tables()
    subtyping()
    stdx_other()
    package_tools()
    lint_tools()
    language_server()
    profiler()
    hle()
    require(checked == set(anchors), 'missing theorem or negative control')
    require(findings == {1, 26, 31, 34, 40}, 'missing defect witness')
    print(f'PASS Wave 31 | {len(checked)} anchors | {len(checked)} theorems UNSAT | '
          f'{len(checked)} mutants killed SAT | {len(findings)} findings SAT | '
          f'{time.monotonic()-start:.3f}s')


if __name__ == '__main__':
    main()
