#!/usr/bin/env python3
"""Reproduce every entry of FINDINGS.md: the current body is SAT (witness printed), the proposed fix is UNSAT."""
import sys
sys.dont_write_bytecode = True
from z3 import Array, BitVecSort, BoolVal, If, Implies, ULE, Z3_BOOL_SORT, And, Or, Not, BitVec, BitVecVal, Solver, sat, unsat, UGE
import specs, sx
from specs import Run, X, S, DP, der, b128

DC = S + 'crypto/x509/native/der_cert.c'


def size(q):
    v = q.env.get('result.size')
    if v is None and 'outIdx' in q.env:
        # The copy loop forgets struct fields. Line 478 stored validCnt just before it and nothing in the loop writes size.
        return q.env['validCnt'].e
    return BitVecVal(0, 64) if v is None else v.e


def eku_alloc(m):
    e, n = BitVec('extusage', 64), BitVec('sk_num', 32)
    r = m(dict(extusage=sx.V(e, False), result=sx.V(BitVec('result', 64), False), dynMsg=sx.V(BitVec('dynMsg', 64), False)),
          calls=dict(DYN_OPENSSL_sk_num=lambda ex, st, a, rc: (st, sx.V(n, True))))
    # The caller sets size to 0 first; a non-empty extension must never leave it 0, since 0 means "unrestricted".
    return [e != 0, n > 0, Or([And(q.pc, size(q) == 0) for q, _ in r.rets])], dict(extusage=e, sk_num=n), r


def eku_crit(m):
    crit, cert, ext = BitVec('crit', 32), BitVec('cert', 64), BitVec('ext', 64)
    r = m(dict(derBlob=sx.V(BitVec('derBlob', 64), False), length=sx.V(BitVec('length', 64), False), crit=sx.V(crit, True),
               result=sx.V(BitVec('result', 64), False), dynMsg=sx.V(BitVecVal(0, 64), False)),
          calls=dict(DYN_d2i_X509=lambda ex, st, a, rc: (st, sx.V(cert, False)), DYN_X509_get_ext_d2i=lambda ex, st, a, rc: (st, sx.V(ext, False))))
    # X509V3_get_d2i(3): NULL with *crit == -1 is "absent", -2 is "occurs more than once", 0 or 1 is "present, not decodable".
    return [BitVec('result', 64) != 0, cert != 0, ext == 0, Or(crit == -2, crit == 0, crit == 1),
            Or([And(q.pc, size(q) == 0) for q, _ in r.rets])], dict(cert=cert, ext=ext, crit=crit), r


def tag_minimal(m):
    env, pre, a, o = der()
    r = m(env, unroll=11, inline=['checkOutOfIndex', 'parseDerIntU64'])
    b = [a.at(o + i).e for i in range(3)]
    return [pre, o == 0, a.n <= 3, r.every(lambda q, v: Or(b[0] & 31 != 31, UGE(q.env['typeIdentifier'].e, 31)))], dict(size=a.n, b0=b[0], b1=b[1], b2=b[2]), r


def arc_minimal(m):
    r, pre, a, o = b128(m)
    b = [a.at(o + i).e for i in range(3)]
    return [pre, o == 0, a.n <= 3, r.every(lambda q, v: b[0] != 0x80)], dict(size=a.n, b0=b[0], b1=b[1], b2=b[2]), r


PF = 'stdlib/libs/std/convert/parsable.cj'
MU = S + 'net/http/message_utils.cj'


def decode(ex, st, x, rc):
    d = Run(dict(repo=specs.R, file='stdlib/libs/std/convert/base.cj', sym='decodeDigit', nth=0, mut=None))
    d({specs.src.params(d.h, False)[0][0]: x[0]})
    out = d.rets[-1][1].e
    for q, v in d.rets[:-1]:
        out = If(q.pc, v.e, out)
    return st, sx.V(out, False)


def cl_digits(m):
    # The accept path of checkCl on a value without list syntax: hasNoLeadingZeros, then Int64.tryParse, whose two stages are
    # fastParseSignedCore and, on status 2, tryParseCompInt with base 10. The value is limited to 1 to 4 octets.
    a = specs.Arr(Array('cl', BitVecSort(64), BitVecSort(8)), BitVecVal(0, 64), BitVec('n', 64), 8, False)
    c = [a.at(BitVecVal(i, 64)).e for i in range(4)]
    r = m(dict(s=a), unroll=5)
    k = lambda v: sx.V(BitVecVal(v, 64), False)
    raw = lambda ex, st, x, rc: (st, a.at(x[0].e))
    fast = Run(dict(repo=specs.R, file=PF, sym='fastParseSignedCore', nth=0, mut=None))
    f = fast(dict(data=a, maxPos=k(2**63 - 1), maxNeg=k(2**63), maxDigits=sx.V(BitVecVal(19, 64), True)), unroll=5,
             calls=dict(rawData=lambda ex, st, x, rc: (st, a), getUnchecked=raw, eightDigits=lambda ex, st, x, rc: (st, sx.V(ex.fresh('d8'), False))))
    slow = Run(dict(repo=specs.R, file=PF, sym='tryParseCompInt', nth=0, mut=None))
    s = slow(dict(rawData=a, startOffset=sx.V(BitVecVal(0, 64), True), formatBaseNum=k(10), multmin=k((2**63 - 1) // 10), maxAbsVal=k(2**63 - 1),
                  isMark=sx.V(BoolVal(True), False)), unroll=5, calls=dict(decodeDigit=decode, getUnchecked=raw))
    val, st = BitVec('value', 64), BitVec('status', 64)
    B1 = lambda v: v.e if v.e.sort().kind() == Z3_BOOL_SORT else v.e != 0
    item = lambda v, i: list(vars(v).values())[0][i]
    return [a.n >= 1, a.n <= 4, c[0] != 45,
            Or([And(q.pc, B1(v)) for q, v in r.rets]),
            Or([And(q.pc, item(v, 0).e == st, Implies(st == 0, item(v, 1).e == val)) for q, v in f.rets]), st != 1,
            Implies(st == 2, Or([And(q.pc, B1(item(v, 0)), item(v, 1).e == val) for q, v in s.rets])),
            Not(And([Implies(BitVecVal(i, 64) < a.n, And(UGE(c[i], 48), ULE(c[i], 57))) for i in range(4)]))], \
        dict(n=a.n, b0=c[0], b1=c[1], b2=c[2], b3=c[3], value=val), r


DIGITS = 'for (i in 0..s.size) { if (s[i] < 48u8 || s[i] > 57u8) { return false } }\n if (s.isEmpty())'
OOM = 'if (result->buffer == NULL) {'
CASES = [
    ('F1', DC, 'StoreExtKeyUsageResult', eku_alloc, [(OOM, OOM + ' result->size = 1;', -1)]),
    ('F2', DC, 'DYN_CJGetX509ExtKeyUsage', eku_crit, [('NULL, NULL, dynMsg);', '&crit, NULL, dynMsg); if (extusage == NULL && crit != -1) { result->size = 1; DYN_X509_free(cert, dynMsg); return; }', 1)]),
    ('F3', DP, 'parseDerType', tag_minimal, [('let derClass = match', 'if (typeIdentifierBits == 0x1f && typeIdentifier < 31) { throw X509Exception("") }\n let derClass = match', 1)]),
    ('F4', DP, 'parseDerIntU64', arc_minimal, [('if (result > (UInt64.Max >> 7))', 'if ((iterations == 0 && next == 0x80u8) || result > (UInt64.Max >> 7))', 1)]),
    ('F5', MU, 'hasNoLeadingZeros', cl_digits, [('if (s.isEmpty())', DIGITS, 1)]),
]


def solve(c, fixed):
    _, file, sym, f, edits = c
    m = Run(dict(repo=X, file=file, sym=sym, nth=0, mut=None))
    if fixed:
        for a, b, n in edits:
            assert a in m.b, a
            m.b = m.b.replace(a, b, n)
    fs, show, r = f(m)
    s = Solver()
    s.set('timeout', 5000)
    s.add(*fs)
    k = s.check()
    live = Solver()
    live.add(Or([q.pc for q, _ in r.rets]))
    return k, {n: s.model().eval(e, True) for n, e in show.items()} if k == sat else {}, m.row['line'], live.check() == sat


def calibrate():
    """The F5 model must agree with hand-computed parses, so its witness is not an artefact of a loose abstraction."""
    ok = True
    for text, want in ((b'123', 123), (b'1_0', 10), (b'9', 9), (b'1__0', None), (b'12x', None), (b'012', None), (b':', None), (b'1_', None)):
        fs, w, _ = cl_digits(Run(dict(repo=X, file=MU, sym='hasNoLeadingZeros', nth=0, mut=None)))
        s = Solver()
        s.add(*fs[:-1], w['n'] == len(text), *[w[f'b{i}'] == c for i, c in enumerate(text)])
        k = s.check()
        got = s.model().eval(w['value']).as_long() if k == sat else None
        unique = k == unsat or (s.add(w['value'] != got), s.check())[1] == unsat
        ok &= got == want and unique
        print(f'calibration {text}: accepted as {got}, expected {want}, unique {unique}')
    return ok


if __name__ == '__main__':
    good = calibrate()
    for c in CASES:
        k, w, line, _ = solve(c, False)
        k2, _, _, live = solve(c, True)
        good &= k == sat and k2 == unsat and live
        print(f'{c[0]} {c[1]}:{line} {c[2]} current: {k} {w}; with fix: {k2}, normal returns still reachable: {live}')
    sys.exit(0 if good else 1)
