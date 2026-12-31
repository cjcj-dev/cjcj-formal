"""Hand-written domain laws. Each law is stated from its standard, not from the implementation under test.

A spec is (id, repo, file, symbol, law text, mutation (old, new), function). The function runs the real body and
returns constraints that are unsatisfiable exactly when the law holds within the stated bounds.
"""
from z3 import *
import front, src, sx
from sx import V, Arr, Opt, Tup, Unk, B, T, F, UNIT

X, R = 'cangjie-stdx', 'cangjie-runtime'
S, L = 'src/stdx/', 'stdlib/libs/std/'
SPECS = []


def spec(id, repo, file, sym, law, mut, nth=0):
    def d(f):
        SPECS.append(dict(id=id, repo=repo, file=file, sym=sym, law=law, mut=mut, nth=nth, f=f))
        return f
    return d


class Run:
    """Executes the (possibly mutated) production body."""

    def __init__(self, s, mutant=False):
        self.s = s
        self.row = src.find(s['repo'], s['file'], s['sym'], s['nth'])
        self.h, self.b = src.text(s['repo'], s['file'], self.row)
        if mutant:
            a, b = s['mut']
            if a not in self.b:
                raise KeyError('mutation site missing: ' + a)
            self.b = self.b.replace(a, b, 1)
        self.native = not s['file'].endswith('.cj')

    def __call__(self, env, **kw):
        ex = sx.Ex(self.s['repo'], self.s['file'], wrap='OverflowWrapping' in self.h, **kw)
        for n, t in src.params(self.h, self.native) if '(' in self.h else []:
            ex.kinds[n] = t
        ex.run(front.parse(self.b, self.native), env)
        self.ex = ex
        self.rets = [(q, v) for k, q, v in ex.exits if k == 'return']
        self.throws = [q for k, q, v in ex.exits if k == 'throw']
        return self

    def bad(self, *cls):
        return Or([f for c, f, _ in self.ex.ob if c in cls] or [F])

    def every(self, p, v=None):
        """Violation of p(state, value) at some normal return."""
        return Or([And(q.pc, Not(p(q, x))) for q, x in self.rets] or [F])


def arr(n, lo, hi, w=8):
    z = BitVec(n + '_size', 64)
    return Arr(Array(n, BitVecSort(64), BitVecSort(w)), B(0), z, w, False), And(z >= lo, z <= hi)


def i64(n):
    return V(BitVec(n, 64), True)


def u(n, w):
    return V(BitVec(n, w), False)


Z = lambda e, w=64: ZeroExt(w - e.size(), e)
RNG = lambda e, a, b: And(UGE(e, a), ULE(e, b))


# ---- X.690 DER -------------------------------------------------------------------------------------------------
DP = S + 'crypto/x509/der_parser.cj'


def der():
    a, p = arr('der', 0, 2**40)
    o = i64('off')
    return dict(body=a, offset=o), And(p, o.e >= 0, o.e <= a.n), a, o.e


def length(m):
    env, pre, a, o = der()
    return m(env, unroll=10, inline=['checkOutOfIndex']), pre, a, o


@spec('der_length_in_buffer', X, DP, 'parseDerLength', 'every octet read lies inside the DER buffer', ('checkOutOfIndex()', '()'))
def _(m):
    r, pre, a, o = length(m)
    return [pre, r.bad('index')]


@spec('der_length_long_form_minimal', X, DP, 'parseDerLength', 'X.690 10.1: a long-form length is at least 128 and has no leading zero octet', ('result < 128', 'result < 0'))
def _(m):
    r, pre, a, o = length(m)
    f, g = a.at(o).e, a.at(o + 1).e
    return [pre, UGE(f, 128), r.every(lambda q, v: And(v.e >= 128, g != 0))]


@spec('der_length_no_sign_wrap', X, DP, 'parseDerLength', 'a decoded length is never negative, whatever the octets', ('let maxDerLength = 7', 'let maxDerLength = 9'))
def _(m):
    r, pre, a, o = length(m)
    f = a.at(o).e
    # the caller-visible value must equal the unbounded big-endian integer
    n = Z(f & 0x7f)
    big = B(0, 80)
    for i in range(9):
        big = If(B(i) < n, (big << 8) | ZeroExt(72, a.at(o + 1 + i).e), big)
    return [pre, UGE(f, 128), r.every(lambda q, v: SignExt(16, v.e) == big)]


@spec('der_length_rejects_indefinite', X, DP, 'parseDerLength', 'X.690 10.1: the indefinite form 0x80 is rejected', ('(first & 0x80) == 0', '(first & 0x7f) == 0'))
def _(m):
    r, pre, a, o = length(m)
    return [pre, a.at(o).e == 0x80, Or([q.pc for q, _ in r.rets] or [F])]


@spec('der_length_progress', X, DP, 'parseDerLength', 'the cursor strictly advances and stays within the buffer', ('offset++', '()'))
def _(m):
    r, pre, a, o = length(m)
    return [pre, r.every(lambda q, v: And(q.env['offset'].e > o, q.env['offset'].e <= a.n))]


def hooklen(ex, st, a, recv):
    n = ex.fresh('len')
    o = ex.fresh('off2')
    st = st.copy(And(n >= 0, n < 2**56, o > st.env['offset'].e, o <= st.env['body'].n))
    st.env['offset'] = V(o)
    return st, V(n)


def hookty(ex, st, a, recv):
    o = ex.fresh('off1')
    st = st.copy(And(o > st.env['offset'].e, o <= st.env['body'].n))
    st.env['offset'] = V(o)
    return st, Unk('ty')


for nm in ('skipDerField', 'parseNextDerField'):
    @spec('der_' + nm + '_containment', X, DP, nm, 'a field never extends past its enclosing buffer and always consumes input', ('offset + length > body.size', 'offset > body.size'))
    def _(m):
        env, pre, a, o = der()
        r = m({**env, 'depth': i64('depth')}, unroll=8, calls=dict(parseDerLength=hooklen, parseDerType=hookty))
        return [pre, Or(r.bad('index', 'overflow'), r.every(lambda q, v: And(q.env['offset'].e > o, q.env['offset'].e <= a.n)))]


def b128(m):
    env, pre, a, o = der()
    return m(env, unroll=11, inline=['checkOutOfIndex']), pre, a, o


@spec('der_base128_in_buffer', X, DP, 'parseDerIntU64', 'base-128 decoding stops at the end of the buffer', ('checkOutOfIndex()', '()'))
def _(m):
    r, pre, a, o = b128(m)
    return [pre, r.bad('index')]


@spec('der_base128_no_truncation', X, DP, 'parseDerIntU64', 'an arc is never silently reduced modulo 2^64', ('UInt64.Max >> 7', 'UInt64.Max >> 6'))
def _(m):
    r, pre, a, o = b128(m)
    big = B(0, 80)
    go = T
    for i in range(10):
        c = a.at(o + i).e
        big = If(go, (big << 7) | ZeroExt(72, c & 0x7f), big)
        go = And(go, UGE(c, 128))
    return [pre, r.every(lambda q, v: ZeroExt(16, v.e) == big)]


@spec('der_type_class_total', X, DP, 'parseDerType', 'tag parsing never reads outside the buffer', ('checkOutOfIndex()', '()'))
def _(m):
    env, pre, a, o = der()
    r = m(env, unroll=11, inline=['checkOutOfIndex', 'parseDerIntU64'])
    return [pre, r.bad('index')]


# ---- HTTP ------------------------------------------------------------------------------------------------------
HU, H2 = S + 'net/http/utils.cj', S + 'net/http/utils2_0.cj'


@spec('http_hex_digit_alphabet', X, HU, 'fromHexByte', 'RFC 9112 7.1: exactly the 22 HEXDIG octets are accepted, with their value', ("b'f'", "b'g'"))
def _(m):
    h = u('h', 8)
    r = m(dict(h=h))
    x = h.e
    ok = Or(RNG(x, 48, 57), RNG(x, 65, 70), RNG(x, 97, 102))
    val = If(ULE(x, 57), Z(x) - 48, (Z(x) | 32) - 87)
    return [Or(r.bad('overflow'), r.every(lambda q, v: And(v.some == ok, Implies(ok, And(v.v.e == val, v.v.e >= 0, v.v.e < 16)))))]


@spec('http_prev_slash_bound', X, HU, 'findPrevSlash', 'the rewound write position points at a slash below the cursor, or at the root', ('prev >= 0', 'prev >= -1'))
def _(m):
    a, p = arr('path', 1, 8)
    c = i64('curIdx')
    r = m(dict(path=a, curIdx=c), unroll=9)
    return [p, c.e >= 1, c.e <= a.n, Or(r.bad('index', 'overflow'), r.every(lambda q, v: And(v.e >= -1, v.e < c.e, Implies(And(v.e >= 0, c.e > 1), a.at(v.e).e == 47))))]


@spec('http_boundary_charset', X, HU, 'checkBoundary', 'RFC 2046 5.1.1: an accepted boundary has 1 to 70 octets and no control octet, so CRLF cannot be injected', ('case _ => return false', 'case _ => continue'))
def _(m):
    a, p = arr('boundary', 0, 5)
    r = m(dict(boundary=a), unroll=5, calls=dict(endsWith=lambda ex, st, x, rc: (st, V(And(a.n > 0, a.at(a.n - 1).e == 32)))))
    i = BitVec('i', 64)
    return [p, i >= 0, i < a.n, r.every(lambda q, v: Implies(v.e, And(a.n >= 1, UGE(a.at(i).e, 32), ULT(a.at(i).e, 127), a.at(a.n - 1).e != 32)))]


@spec('http_boundary_length', X, HU, 'checkBoundary', 'RFC 2046 5.1.1: a boundary longer than 70 octets is rejected', ('> 70', '> 700'))
def _(m):
    a, p = arr('boundary', 71, 71)
    r = m(dict(boundary=a), unroll=72, calls=dict(endsWith=lambda ex, st, x, rc: (st, V(ex.fb()))))
    return [p, r.every(lambda q, v: Not(v.e))]


@spec('h2_stream_id_31_bit', X, H2, 'streamIdOverflow', 'RFC 9113 5.1.1: identifiers use 31 bits', ('>', '>='))
def _(m):
    i = u('id', 32)
    r = m(dict(id=i))
    return [r.every(lambda q, v: v.e == (Extract(31, 31, i.e) == 1))]


@spec('h2_stream_id_nonzero', X, H2, 'checkStreamId', 'RFC 9113 5.1.1: stream 0 and reserved-bit identifiers are never request streams', ('id != 0 &&', 'id == 0 ||'))
def _(m):
    i = u('id', 32)
    r = m(dict(id=i), inline=['streamIdOverflow'])
    return [r.every(lambda q, v: v.e == (SignExt(1, i.e) > 0))]


@spec('h2_padding_zero', X, H2, 'checkPad', 'RFC 9113 6.1: a frame with any non-zero padding octet is refused', ('return false', 'return true'))
def _(m):
    a, p = arr('pad', 0, 6)
    r = m(dict(pad=a), unroll=6)
    allz = And([Implies(B(i) < a.n, a.at(B(i)).e == 0) for i in range(6)])
    return [p, r.every(lambda q, v: v.e == allz)]


@spec('h2_uint32_big_endian', X, H2, 'convertUInt32', 'RFC 9113 2.2: 32-bit fields are big-endian and never overflow', ('<< 16', '<< 17'))
def _(m):
    a = [u(c, 8) for c in 'abcd']
    r = m(dict(zip('abcd', a)))
    return [Or(r.bad('overflow'), r.every(lambda q, v: v.e == Concat(*[x.e for x in a])))]


@spec('hpack_insert_within_limit', X, S + 'net/http/hpack_header_table.cj', 'insert', 'RFC 7541 4.4: after an insertion the table never exceeds its maximum size', ('maxSize - incrSize', 'maxSize'))
def _(m):
    s, mx, inc = i64('size'), i64('maxSize'), BitVec('inc', 64)

    def red(ex, st, a, rc):
        n = ex.fresh('sz')
        st = st.copy(And(n >= 0, n <= a[0].e, n <= st.env['size'].e))
        st.env['size'] = V(n)
        return st, UNIT
    r = m(dict(size=s, maxSize=mx, field=Unk('field'), insertedCnt=i64('ins'), evictedCnt=i64('ev')), calls=dict(fieldSize=lambda ex, st, a, rc: (st, V(inc)), reduceSizeTo=red))
    return [s.e >= 0, s.e <= mx.e, mx.e <= 2**32, inc >= 32, inc <= 2**40, r.every(lambda q, v: And(q.env['size'].e >= 0, q.env['size'].e <= mx.e))]


@spec('hpack_get_live_entry', X, S + 'net/http/hpack_header_table.cj', 'get', 'RFC 7541 2.3.3: an index past the live entries is a decoding error, never an evicted slot', ('dynamicIndex < dynamicCount', 'dynamicIndex <= dynamicCount'))
def _(m):
    st, p1 = arr('STATIC', 62, 62)
    ring, p2 = arr('ring', 1, 2**20)
    ins, ev, idx = i64('inserted'), i64('evicted'), i64('index')
    k = BitVec('k', 64)
    r = m(dict(index=idx, ring=ring, ringMask=V(ring.n - 1), insertedCnt=ins, evictedCnt=ev), const=dict(STATIC_TABLE=st))
    dyn = idx.e - 62
    return [p1, p2, ring.n & (ring.n - 1) == 0, ev.e >= 0, ins.e >= ev.e, ins.e <= 2**40, ins.e - ev.e <= ring.n,
            Or(r.bad('index'), And(Or([q.pc for q, _ in r.rets]), Not(And(idx.e > 0, idx.e < 62 + ins.e - ev.e))))]


@spec('hpack_integer_bound', X, S + 'net/http/hpack_decoder.cj', 'decodeIntAt', 'RFC 7541 5.1: a prefixed integer is non-negative, does not wrap and stays inside the block', ('pos >= end', 'pos > end'))
def _(m):
    a, p = arr('block', 0, 14)
    n, s, e = i64('n'), i64('startPos'), i64('end')
    r = m(dict(b=u('b', 8), n=n, block=a, startPos=s, end=e), unroll=12)
    return [p, n.e >= 1, n.e <= 8, s.e >= 0, s.e <= e.e, e.e == a.n, Or(r.bad('index', 'overflow'), r.every(lambda q, v: And(v.v[0].e >= 0, v.v[1].e >= s.e, v.v[1].e <= e.e)))]


# ---- UTF-8 -----------------------------------------------------------------------------------------------------
SC, CE = L + 'core/string_common.cj', L + 'core/char_extension.cj'
CONT = lambda b: RNG(b, 0x80, 0xbf)


def wf(b, n):
    """RFC 3629 section 4 well-formed sequence of n octets."""
    if n == 1:
        return ULT(b[0], 0x80)
    if n == 2:
        return And(RNG(b[0], 0xc2, 0xdf), CONT(b[1]))
    if n == 3:
        return And(CONT(b[2]), Or(And(b[0] == 0xe0, RNG(b[1], 0xa0, 0xbf)), And(Or(RNG(b[0], 0xe1, 0xec), RNG(b[0], 0xee, 0xef)), CONT(b[1])), And(b[0] == 0xed, RNG(b[1], 0x80, 0x9f))))
    return And(CONT(b[2]), CONT(b[3]), Or(And(b[0] == 0xf0, RNG(b[1], 0x90, 0xbf)), And(RNG(b[0], 0xf1, 0xf3), CONT(b[1])), And(b[0] == 0xf4, RNG(b[1], 0x80, 0x8f))))


def scalar(b, n):
    x = Z(b[0] & {1: 0x7f, 2: 0x1f, 3: 0x0f, 4: 7}[n], 32)
    for c in b[1:n]:
        x = (x << 6) | Z(c & 0x3f, 32)
    return x


def rune(ex, st, a, rc):
    v = ex.conv(a[0], 32, False)
    bad = Or(RNG(v.e, 0xd800, 0xdfff), UGT(v.e, 0x10ffff))
    ex.exits.append(('throw', st.copy(bad), UNIT))
    return st.copy(Not(bad)), v


def aget(ex, st, a, rc):
    i = ex.conv(a[1], 64, True).e
    ex.obl('index', st, Not(And(i >= 0, i < a[0].n)), 'unchecked read')
    return st, a[0].at(i)


for n, lead in ((2, (0xc0, 0xdf)), (3, (0xe0, 0xef)), (4, (0xf0, 0xf7))):
    for exc in ('', 'WithoutException'):
        def f(m, n=n, lead=lead, exc=exc):
            a, p = arr('arr', 1, 16)
            s = i64('startIndex')
            r = m(dict(arr=a, startIndex=s, endIndex=V(a.n)), calls=dict(Rune=rune, arrayGetUnchecked=aget))
            b = [a.at(s.e + i).e for i in range(n)]
            good = And(s.e + n <= a.n, wf(b, n))
            pre = [p, s.e >= 0, s.e < a.n, RNG(b[0], *lead)]
            if exc:
                return pre + [Or(r.bad('index'), r.every(lambda q, v: r.ex.bool(v) == good))]
            return pre + [Or(r.bad('index'), Or([And(q.pc, good) for q in r.throws]), r.every(lambda q, v: And(good, r.ex.conv(v, 32, False).e == scalar(b, n))))]
        spec(f'utf8_decode_{n}{"_bool" if exc else ""}', R, SC, f'checkUtf8Of{n}Bytes{exc}', f'RFC 3629: a {n}-octet sequence is accepted exactly when well-formed, without reading past the end', ('||', '&&'))(f)


def aset(ex, st, a, rc):
    o = st.env['@out']
    j = ex.conv(a[1], 64, True).e
    st.env['@out'] = Arr(Store(o.a, j, ex.conv(a[2], 8, False).e), o.off, o.n)
    return st, UNIT


def encoded(r, ch, base, n_of):
    def ok(q, v):
        o = q.env['@out']
        b = [o.at(base + i).e for i in range(4)]
        return Or([And(n_of(q, v) == n, wf(b, n), scalar(b, n) == ch) for n in (1, 2, 3, 4)])
    return r.every(ok)


VALID = lambda c: And(ULE(c, 0x10ffff), Not(RNG(c, 0xd800, 0xdfff)))


@spec('utf8_encode_roundtrip', R, CE, 'writeUtf8Unchecked', 'RFC 3629: every scalar value is written as its unique well-formed encoding', ('>> SHIFT_12', '>> SHIFT_6'))
def _(m):
    c, i = u('ch', 32), i64('index')
    o, _ = arr('out', 0, 8)
    r = m({'ch': c, 'arr': Unk('arr'), 'index': i, '@out': o}, calls=dict(arraySetUnchecked=aset))
    return [VALID(c.e), i.e >= 0, i.e < 2**40, Or(Or([q.pc for q in r.throws] or [F]), encoded(r, c.e, i.e, lambda q, v: r.ex.conv(v, 64, True).e))]


@spec('utf8_size_scalar', R, CE, 'utf8Size', 'RFC 3629 section 3: the encoded size follows the scalar range', ('UTF8_2_MAX', 'UTF8_3_MAX'), 1)
def _(m):
    c = u('c', 32)
    r = m(dict(c=c), calls=dict(Rune=rune))
    x = c.e
    n = If(ULT(x, 0x80), B(1), If(ULT(x, 0x800), B(2), If(ULT(x, 0x10000), B(3), B(4))))
    return [VALID(x), r.every(lambda q, v: r.ex.conv(v, 64, True).e == n)]


@spec('utf8_size_lead_octet', R, CE, 'utf8SizeUnchecked', 'RFC 3629: a lead octet determines the length of its sequence', ('=> 3', '=> 2'))
def _(m):
    c = u('byte', 8)
    r = m(dict(byte=c))
    x = c.e
    n = If(ULT(x, 0x80), B(1), If(ULT(x, 0xe0), B(2), If(ULT(x, 0xf0), B(3), B(4))))
    return [Or(ULT(x, 0x80), RNG(x, 0xc2, 0xf4)), r.every(lambda q, v: r.ex.conv(v, 64, True).e == n)]


JR = S + 'encoding/json/stream/json_reader.cj'


@spec('json_utf8_output', X, JR, 'charToByteArr', 'RFC 8259 8.1: a decoded escape is appended as well-formed UTF-8', ('HIGH_3_MASK', 'HIGH_2_MASK'))
def _(m):
    c = u('ch', 32)
    o, _ = arr('out', 0, 8)

    def app(ex, st, a, rc):
        k = st.env['@n'].e
        q = st.env['@out']
        st.env['@out'] = Arr(Store(q.a, k, ex.conv(a[0], 8, False).e), q.off, q.n)
        st.env['@n'] = V(k + 1)
        return st, UNIT
    r = m({'ch': c, '@out': o, '@n': V(B(0))}, calls=dict(append=app))
    return [VALID(c.e), Or(Or([q.pc for q in r.throws] or [F]), encoded(r, c.e, B(0), lambda q, v: q.env['@n'].e))]


@spec('json_control_rejected', X, JR, 'checkJsonStringCharacter', 'RFC 8259 7: raw control octets U+0000 to U+001F are refused in strings', ('< 0x20', '< 0x1f'))
def _(m):
    b = u('b', 8)
    r = m(dict(b=b))
    return [Or(And(ULT(b.e, 32), Or([q.pc for q, _ in r.rets])), And(UGE(b.e, 32), Or([q.pc for q in r.throws])))]


@spec('json_whitespace_set', X, JR, 'isJsonWhiteSpace', 'RFC 8259 2: insignificant whitespace is exactly four octets', ("b'\\t'", "b'\\v'"))
def _(m):
    b = u('b', 8)
    r = m(dict(b=b))
    return [r.every(lambda q, v: v.e == Or(b.e == 9, b.e == 10, b.e == 13, b.e == 32))]


# ---- std.net, std.fs, std.collection ---------------------------------------------------------------------------
IP = L + 'net/ip_addess.cj'
DIG = K(BitVecSort(64), B(255, 8))
for c in range(256):
    if chr(c) in '0123456789abcdefABCDEF':
        DIG = Store(DIG, B(c), B(int(chr(c), 16), 8))
OKERR = dict(Ok=lambda ex, st, a, rc: (st, Opt(T, a[0])), Err=lambda ex, st, a, rc: (st, Opt(F, None)), IPv4Address=lambda ex, st, a, rc: (st, a[0]))


def ipv4(m, lo=7, hi=8):
    a, p = arr('address', lo, hi)
    return m(dict(address=a, origin=Unk('origin')), unroll=5, calls=OKERR, const=dict(ipDigits=Arr(DIG, B(0), B(256)))), p, a


@spec('ipv4_no_overflow_no_oob', R, IP, 'parseIPv4', 'no input drives the parser out of bounds or past 32 bits', ('pos < address.size', 'pos <= address.size'))
def _(m):
    r, p, a = ipv4(m)
    return [p, r.bad('index', 'overflow')]


@spec('ipv4_dotted_quad', R, IP, 'parseIPv4', 'an accepted address contains only decimal digits and dots, so 0x, port and zone suffixes cannot be smuggled', ('pos != address.size', 'pos > address.size'))
def _(m):
    r, p, a = ipv4(m)
    i = BitVec('i', 64)
    c = a.at(i).e
    return [p, i >= 0, i < a.n, r.every(lambda q, v: Implies(v.some, Or(c == 46, RNG(c, 48, 57))))]


@spec('ipv4_no_leading_zero', R, IP, 'parseIPv4', 'octal-looking octets are refused, so filters and resolvers agree on the address', ('pos - begin > 1', 'pos - begin > 2'))
def _(m):
    r, p, a = ipv4(m)
    return [p, a.at(B(0)).e == 48, RNG(a.at(B(1)).e, 48, 57), Or([And(q.pc, v.some) for q, v in r.rets])]


SL = dict(isSlash=lambda ex, st, a, rc: (st, V(a[0].e == 47)))


@spec('path_dotdot_above_root', R, L + 'fs/path.cj', 'processDotDot', 'resolving ".." never moves the write cursor above the root', ('prev >= rootLen', 'prev >= rootLen - 1'))
def _(m):
    a, p = arr('newPath', 0, 10)
    i, k = i64('newIdx'), i64('rootLen')
    r = m(dict(newPath=a, newIdx=i, rootLen=k), calls=SL, unroll=11)
    return [p, k.e >= 0, k.e <= i.e, i.e <= a.n - 3, Or(r.bad('index', 'overflow'), r.every(lambda q, v: And(r.ex.conv(v, 64, True).e >= k.e, r.ex.conv(v, 64, True).e <= a.n)))]


HM = L + 'collection/hash_map.cj'


@spec('swisstable_load_leaves_empty', R, HM, 'maxLoadForCap', 'a full-load table keeps at least one EMPTY slot, so probing terminates', ('-', '+'))
def _(m):
    c = i64('cap')
    r = m(dict(cap=c))
    return [c.e >= 8, c.e <= 2**40, c.e & (c.e - 1) == 0, Or(r.bad('overflow'), r.every(lambda q, v: And(v.e > 0, v.e < c.e)))]


@spec('swisstable_capacity_sufficient', R, HM, 'tableSizeForCapacity', 'the chosen table is a power of two that keeps an EMPTY slot at the required load', ('<', '>'))
def _(m):
    c = i64('required')
    r = m(dict(required=c), unroll=24, inline=['maxLoadForCap'])
    return [c.e >= 1, c.e <= 2**40, r.every(lambda q, v: And(v.e & (v.e - 1) == 0, v.e > c.e))]


@spec('swisstable_empty_match_exact', R, HM, 'swarMatchEmpty', 'the group scan reports exactly the EMPTY lanes, so a tombstone never ends a probe early', ('!(word << 1)', '(word << 1)'))
def _(m):
    w = u('word', 64)
    r = m(dict(word=w))
    return [CTRL(w.e), r.every(lambda q, v: And([(Extract(8 * i + 7, 8 * i, v.e) == 0x80) == (Extract(8 * i + 7, 8 * i, w.e) == 0x80) for i in range(8)]))]


CTRL = lambda w: And([Or(ULT(Extract(8 * i + 7, 8 * i, w), 0x80), Extract(8 * i + 7, 8 * i, w) == 0x80, Extract(8 * i + 7, 8 * i, w) == 0xfe) for i in range(8)])


@spec('swisstable_probe_stop', R, HM, 'swarHasEmpty2', 'a 16-slot probe stops exactly when one of its lanes is EMPTY', ('!(w1 << 1)', '(w1 << 1)'))
def _(m):
    a, b = u('w0', 64), u('w1', 64)
    r = m(dict(w0=a, w1=b))
    some = Or([Extract(8 * i + 7, 8 * i, x.e) == 0x80 for x in (a, b) for i in range(8)])
    return [CTRL(a.e), CTRL(b.e), r.every(lambda q, v: v.e == some)]


@spec('swisstable_h2_no_miss', R, HM, 'swarMatchH2', 'a lane holding the wanted fingerprint is always reported, so lookups never miss a present key', ('word ^ splat', 'word | splat'))
def _(m):
    w, h = u('word', 64), BitVec('h2', 8)
    r = m(dict(word=w, splat=V(Concat(*[h] * 8), False)))
    return [CTRL(w.e), ULT(h, 0x80), r.every(lambda q, v: And([Implies(Extract(8 * i + 7, 8 * i, w.e) == h, Extract(8 * i + 7, 8 * i, v.e) == 0x80) for i in range(8)]))]


for sym, lo, hi, mu in (('isHighSurrogate', 0xd800, 0xdbff, ('&&', '||')), ('isLowSurrogate', 0xdc00, 0xdfff, ('&&', '||'))):
    def g(m, lo=lo, hi=hi):
        c = u('c', 32)
        n = src.params(m.h, False)[0][0]
        r = m({n: c})
        return [r.every(lambda q, v: v.e == RNG(c.e, lo, hi))]
    spec('json_' + sym, X, JR, sym, f'RFC 8259 7 and Unicode D71-D73: exactly U+{lo:X} to U+{hi:X}', mu)(g)


# ---- limits on untrusted sizes and nesting ---------------------------------------------------------------------
@spec('http_chunk_size_widest', X, HU, 'fromHexStr', 'RFC 9112 7.1: a 16-digit chunk size is accepted only when all octets are HEXDIG, and is never negative', ('> 7)', '> 8)'))
def _(m):
    a = Arr(Array('hex', BitVecSort(64), BitVecSort(8)), B(0), B(16), 8, False)
    o = [a.at(B(i)).e for i in range(16)]
    r = m(dict(hexRaw=a), unroll=17, inline=['fromHexByte'])
    good = And([Or(RNG(c, 48, 57), RNG(c, 65, 70), RNG(c, 97, 102)) for c in o])
    return [o[0] != 48, Or(r.bad('index'), r.every(lambda q, v: And(good, v.e >= 0)))]


@spec('json_write_depth_limit', X, S + 'encoding/json/write_buffer.cj', 'checkJsonWriteDepth', 'nesting beyond 100 levels never reaches the writer', ('depth > MAX_JSON_WRITE_DEPTH', 'depth > MAX_JSON_WRITE_DEPTH + 1'))
def _(m):
    d = i64('depth')
    r = m(dict(depth=d))
    return [r.every(lambda q, v: d.e <= 100)]


@spec('json_stream_stack_bound', X, S + 'encoding/json/stream/json_token.cj', 'put', 'the nesting stack stays within 100 levels', ('stacksize >= MAX_JSON_STREAM_DEPTH', 'stacksize > MAX_JSON_STREAM_DEPTH'))
def _(m):
    a, p = arr('stack', 8, 128, 64)
    n = i64('stacksize')
    r = m(dict(stack=a, stacksize=n, v=i64('v')))
    return [p, n.e >= 1, n.e <= 100, r.every(lambda q, v: And(q.env['stacksize'].e <= 100, q.env['stacksize'].e == n.e + 1))]


# ---- native crypto ---------------------------------------------------------------------------------------------
KC = S + 'crypto/keys/native/keys.c'


@spec('pem_password_within_buffer', X, KC, 'DYN_CjPemPasswordCb', 'OpenSSL pem_password_cb: the reported length never exceeds the supplied buffer', ('size > 0 &&', 'size > 0 ||'))
def _(m):
    n, ln = V(BitVec('size', 32)), BitVec('len', 64)
    r = m(dict(buf=Unk('buf'), size=n, rwflag=V(BitVec('rw', 32)), userdata=Unk('ud')), calls=dict(strlen=lambda ex, st, a, rc: (st, V(ln, False)), StdXCopyBytes=lambda ex, st, a, rc: (st, V(ULE(a[3].e, a[1].e)))))
    return [ULT(ln, 2**40), r.every(lambda q, v: Or(r.ex.conv(v, 32, True).e <= 0, r.ex.conv(v, 32, True).e < n.e))]


@spec('oaep_label_copy_in_bounds', X, KC, 'DYN_CJ_KEYS_OAEPSetting', 'the OAEP label and its terminator fit the allocation', ('labelLen + 1', 'labelLen'))
def _(m):
    n = V(BitVec('labelLen', 64))
    r = m(dict(ctx=Unk('ctx'), label=Unk('label'), labelLen=n, md=Unk('md'), mgf=Unk('mgf'), dynMsg=Unk('dynMsg')))
    return [n.e >= 0, r.bad('heap', 'null')]


@spec('pss_mprime_in_bounds', X, S + 'net/tls/native/provider_signature.c', 'KeylessPssComputeDigest', "RFC 8017 9.1.1: M' holds 8 zero octets, the hash and the salt", ('prefixZeroLen + hashLen + saltLen', 'hashLen + saltLen'))
def _(m):
    a, b = V(BitVec('hashLen', 64), False), V(BitVec('saltLen', 64), False)
    r = m(dict(hashMd=Unk('md'), mhash=Unk('mhash'), hashLen=a, salt=Unk('salt'), saltLen=b, digest=Unk('digest'), dynMsg=Unk('dyn')))
    return [ULE(a.e, 64), ULE(b.e, 2**31), r.bad('heap', 'null')]


@spec('pem_decrypt_output_fits', X, KC, 'DecryptKeyImpl', 'EVP_DecryptUpdate may write input + block size octets; that never exceeds the output buffer', ('keyLength + (size_t)blockSize > (size_t)bufferLength', 'keyLength > (size_t)bufferLength'))
def _(m):
    k, bl, bs = V(BitVec('keyLength', 64), False), V(BitVec('bufferLength', 32)), BitVec('block', 32)

    def upd(ex, st, a, rc):
        ex.obl('heap', st, Not(And(bl.e >= 0, ULE(k.e, 2**31), ULE(k.e + SignExt(32, bs), SignExt(32, bl.e)))), 'update')
        return st, V(ex.fresh('r', 32))
    r = m(dict(keyBody=Unk('body'), keyLength=k, cipher=Unk('c'), decryptKey=Unk('dk'), iv=Unk('iv'), outputBuffer=Unk('out'), bufferLength=bl, exception=Unk('e'), dynMsg=Unk('dyn')),
          calls=dict(DYN_EVP_CIPHER_get_block_size=lambda ex, st, a, rc: (st, V(bs)), DYN_EVP_DecryptUpdate=upd))
    return [bs <= 32, r.bad('heap')]


def verify(s, mutant, ms=30000):
    r = Run(s, mutant)
    fs = s['f'](r)
    return sx.check([*fs, *r.ex.pre, *r.ex.assume], ms)
