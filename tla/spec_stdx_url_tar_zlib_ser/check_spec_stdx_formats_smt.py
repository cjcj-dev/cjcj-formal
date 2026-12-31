#!/usr/bin/env python3
"""Relational proofs for the stdx formats contract. Run directly with z3-solver.

For a fixed input, the relations describe *sets of successful outputs*.
Both directions quantify over a free output as well as the input. Rejection
means the successful set is empty. See README.md for abstraction boundaries.
"""
import z3 as z

TIMEOUT = 15000
proofs = controls = 0


def query(name, expected, *terms):
    solver = z.Solver()
    solver.set(timeout=TIMEOUT)
    solver.add(*terms)
    result = solver.check()
    if result != expected:
        detail = solver.model() if result == z.sat else solver.reason_unknown()
        raise AssertionError(f"{name} expected {expected}, got {result} {detail}")


def both(name, domain, machine, spec):
    global proofs
    query(name + " positive witness", z.sat, domain, machine, spec)
    query(name + " soundness", z.unsat, domain, machine, z.Not(spec))
    query(name + " completeness", z.unsat, domain, spec, z.Not(machine))
    proofs += 1
    print(f"[PASS] {name}  Soundness UNSAT  Completeness UNSAT")


def negative(name, *terms):
    global controls
    query(name, z.sat, *terms)
    controls += 1
    print(f"[NEG] {name}  SAT")


def one(x, values):
    return z.Or(*[x == v for v in values])


def between(x, lo, hi):
    return z.And(x >= lo, x <= hi)


def url():
    # One ASCII grammar position. Percent tokens have already consumed
    # their two hex digits. Slash and question mark are context dependent.
    c, part = z.Ints("char part")
    alpha = z.Or(between(c, 65, 90), between(c, 97, 122))
    digit = between(c, 48, 57)
    pchar = z.Or(alpha, digit, one(c, b"-._~!$&'()*+,;=:@%"))
    grammar = z.Or(z.And(part == 0, alpha),
                   z.And(part == 1, z.Or(alpha, digit, one(c, b"+-."))),
                   z.And(part >= 2, z.Or(pchar, c == 47, z.And(part >= 3, c == 63))))
    # scheme initial, continuation, path, query, fragment
    letters = b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    alnum = letters + b"0123456789"
    path = alnum + b"!$%&'()*+,-./:;=@_~"
    table = z.Or(*[z.And(part == i, one(c, mask)) for i, mask in
                   enumerate((letters, alnum + b"+-.", path, path+b"?", path+b"?"))])
    both("URL ASCII component grammar", z.And(between(c, 0, 127), between(part, 0, 4)),
         table, grammar)

    a, b, raw, out = z.BitVecs("hi lo byte decoded", 8)
    avail = z.Int("avail")
    def nib(x):
        lower = x | 32
        return z.If(z.ULE(x - 48, 9), x - 48,
                    z.If(z.ULE(lower - 97, 5), lower - 87, z.BitVecVal(255, 8)))

    def hexval(x):
        return z.If(z.ULE(x, 57), x-48, z.If(z.ULE(x, 70), x-55, x-87))

    def valid(x):
        return one(x, b"0123456789ABCDEFabcdef")

    # Byte syntax, before UTF-8 and the parser's additional NUL restriction.
    high, low = nib(a), nib(b)
    parse = z.And(avail > 2, (high | low) & 240 == 0, out == (high << 4 | low))
    syntax = z.And(avail >= 3, valid(a), valid(b), out == 16 * hexval(a) + hexval(b))
    both("URL %HH decoding", avail >= 1, parse, syntax)
    negative("URL truncated triplet accepted", avail == 2, valid(a), valid(b),
             out == (high << 4 | low), z.Not(syntax))

    def emit(x):
        return z.If(z.ULT(x, 10), x+48, x+55)

    # Wire is a byte or a three-byte escape. Also require the actual
    # decoder's result, so a lossy codec cannot satisfy the reverse proof.
    wire = z.BitVec("wire", 24)
    safe = one(raw, alnum + b"!'-.*()_~")
    encoded = z.If(safe, z.ZeroExt(16, raw),
                   z.Concat(z.BitVecVal(37, 8), emit(z.LShR(raw, 4)), emit(raw & 15)))
    roundtrip = z.If(safe, raw, nib(z.Extract(15, 8, wire)) << 4 | nib(z.Extract(7, 0, wire)))
    hi, lo = z.UDiv(raw, 16), z.URem(raw, 16)
    canonical = z.If(safe, z.ZeroExt(16, raw), z.Concat(z.BitVecVal(37, 8),
                     z.If(z.UGT(hi, 9), hi+55, hi+48), z.If(z.UGT(lo, 9), lo+55, lo+48)))
    both("URL encodeComponent byte roundtrip", True,
         z.And(wire == encoded, out == roundtrip), z.And(wire == canonical, out == raw))

    # Four absolute segments, MSB first, nonzero 4-bit tokens as in TLA+.
    # Forward stack vs a right-to-left survivor test. Leading zero nibbles
    # are unused. An encoded dot or slash never counts as a delimiter.
    xs = z.BitVecs("seg0 seg1 seg2 seg3", 4)
    result = z.BitVec("path", 16)
    dom = z.And(*[z.And(z.UGE(x, 1), z.ULE(x, 7)) for x in xs])
    stack = z.BitVecVal(0, 16)
    for x in xs:
        stack = z.If(x == 6, z.LShR(stack, 4),
                     z.If(x == 5, stack, stack << 4 | z.ZeroExt(12, x)))
    trailing = one(xs[-1], (5, 6))
    machine = z.And(*[x != 7 for x in xs],
                    result == z.If(trailing, stack << 4 | 2, stack))
    debt = z.BitVecVal(0, 4)
    keep = []
    for x in reversed(xs):
        keep.append(z.And(z.ULE(x, 4), debt == 0))
        debt = z.If(x == 6, debt+1, z.If(z.And(x != 5, debt != 0), debt-1, debt))
    norm = z.BitVecVal(0, 16)
    for x, live in zip(xs, reversed(keep)):
        norm = z.If(live, norm * 16 + z.ZeroExt(12, x), norm)
    ref = z.And(z.Not(one(z.BitVecVal(7, 4), xs)),
                result == z.If(trailing, 16*norm+2, norm))
    both("URL RFC 3986 §5.2.4 absolute path", dom, machine, ref)
    negative("URL dropped trailing slash", dom, trailing, result == stack, z.Not(ref),
             *[x != 7 for x in xs])


def tar():
    # Independent layout: sum one term per byte vs sum all minus the
    # stored field plus eight spaces. Octal checksum text is checked below.
    data = z.IntVector("header", 512)
    stored = z.Int("stored")
    octets = z.And(*[between(b, 0, 255) for b in data])
    total = z.Sum(*[32 if 148 <= i < 156 else b for i, b in enumerate(data)])
    expected = z.Sum(data) - z.Sum(data[148:156]) + 256
    both("TAR checksum over 512 octets", octets, stored == total,
         z.And(stored == expected, between(stored, 256, 0o777777)))
    negative("TAR includes stored field in checksum", octets, stored == z.Sum(data),
             stored != expected)
    for digits, field in [(6, "checksum"), (11, "size")]:
        ds = z.IntVector(field, digits)
        n = z.Int(field + "_value")
        value = 0
        for d in ds:
            value = value * 8 + d - 48
        # Canonical fixed-width digits with terminator handled by framing.
        parse = z.And(*[between(d, 48, 55) for d in ds], n == value)
        spec = z.And(between(n, 0, 8**digits-1),
                     n == sum((d-48) * 8**(digits-i-1) for i, d in enumerate(ds)),
                     *[between(d-48, 0, 7) for d in ds])
        both("TAR octal " + field, z.And(*[between(d, 0, 255) for d in ds]), parse, spec)

    n, total, pad, typ = z.Ints("size archive padding type")
    pax = one(typ, (120, 103))  # x, g
    domain = z.And(total >= -1, total < 2**63, n >= -(2**63), n < 2**63,
                   one(typ, (48, 120, 103)))
    # -1 denotes an unseekable stream. This is the entry sanity check,
    # not a claim that the remaining bytes can be read.
    guard = z.And(n >= 0, z.Not(z.And(total >= 0, n > total)),
                  z.Not(z.And(pax, n > 8*1024*1024)))
    aligned = z.And(n >= 0, z.Or(total == -1, n <= total),
                    z.Or(typ == 48, n <= 8388608),
                    between(pad, 0, 511), (n + pad) % 512 == 0)
    both("TAR effective size, PAX cap and padding", domain,
         z.And(guard, pad == (512 - n % 512) % 512), aligned)
    negative("TAR extra block on aligned entry", domain, guard, n % 512 == 0,
             pad == 512 - n % 512, z.Not(aligned))
    prev, d, end = z.Ints("prefix digit record_length")
    maximum = 2**63 - 1
    both("PAX decimal length overflow guard", z.And(between(prev, 0, maximum), between(d, 0, 9)),
         z.And(prev <= (maximum-d)/10, end == 10*prev+d),
         z.And(end <= maximum, end-d == 10*prev))
    # Non-empty ASCII keyword, '=' at eq, newline at limit-1. Indices
    # measured from the record start (unbounded mathematical addition).
    sp, eq, limit, size, nl = z.Ints("space equal limit payload newline")
    both("PAX record framing", z.And(sp >= 1, eq > sp+1, limit > 0, size >= 0),
         z.And(limit <= size, eq < limit-1, nl == limit-1),
         z.And(nl >= eq+1, nl < size, limit == nl+1))

    # For relative paths normalized left to right, the number of components
    # above the extraction root must never be positive. Tokens are ordinary,
    # '.', '..', and empty. Distinct from URL semantics at the root.
    path = z.IntVector("member", 5)
    depth = 0
    checks = []
    for x in path:
        checks.append(z.Or(x != 2, depth > 0))
        depth = z.If(x == 2, depth-1, z.If(x == 0, depth+1, depth))
    prefixes = [sum(z.If(x == 0, 1, 0) - z.If(x == 2, 1, 0) for x in path[:i])
                for i in range(1, 6)]
    both("TAR relative member containment", z.And(*[between(x, 0, 3) for x in path]),
         z.And(*checks), z.And(*[v >= 0 for v in prefixes]))


def streams():
    # One public operation. A data step emits n bytes. Flush drains only
    # the output buffer. Finish may produce a tail before close drains it.
    # API transition relation over arbitrary nonnegative byte counters.
    mode, phase, op, p, w, n = z.Ints("mode phase op pending written produced")
    nxt, left, sent, flag = z.Ints("next_phase left sent flush_flag")
    # 0 write, 1 flush, 2 close, 3 inflate's last chunk, 4 native failure
    dom = z.And(between(mode, 0, 1), between(phase, 0, 2), between(op, 0, 4),
                p >= 0, w >= 0, n >= 0, z.Implies(phase == 2, p == 0),
                z.Implies(mode == 0, phase != 1))
    close, flush = op == 2, op == 1
    finish = z.And(close, phase == 0, mode == 0)
    allowed = z.If(close, z.Or(mode == 0, phase != 0),
                   z.And(phase != 2, z.Or(flush, z.And(phase == 0,
                         z.Or(op == 0, z.And(op == 3, mode == 1))))))
    drain = z.Or(close, flush)
    machine = z.And(allowed, nxt == z.If(close, 2, z.If(op == 3, 1, phase)),
                    left == z.If(drain, 0, p+n), sent == z.If(drain, w+p+z.If(finish, n, 0), w),
                    flag == z.If(finish, 4, z.If(drain, -1, 0)))

    def edge(action, before, after, held, delivered, native):
        return z.And(op == action, phase == before, nxt == after, left == held,
                     sent == delivered, flag == native)

    spec = z.Or(edge(0, 0, 0, p+n, w, 0), edge(1, 0, 0, 0, w+p, -1),
                z.And(mode == 0, edge(2, 0, 2, 0, w+p+n, 4)),
                z.And(mode == 1, edge(3, 0, 1, p+n, w, 0)),
                edge(1, 1, 1, 0, w+p, -1), edge(2, 1, 2, 0, w+p, -1),
                edge(2, 2, 2, 0, w, -1))
    for m, name in enumerate(("deflate", "inflate")):
        both("zlib " + name + " wrapper", z.And(dom, mode == m), machine, spec)
    negative("zlib flush calls Finish", dom, mode == 0, edge(1, 0, 2, 0, w+p+n, 4),
             z.Not(spec))
    negative("zlib repeated close rejected", dom, spec, phase == 2, close,
             z.Not(z.And(machine, phase != 2)))
    # Each native OK / STREAM_END iteration, including repeated Finish.
    avail, cap, ri, ro, off, new, used, produced, ret = z.Ints(
        "inLen outLen remaining free offset newOffset used bytes ret")
    done, needs = z.Bools("finished needsInput")
    domain = z.And(between(avail, 0, 0xffffffff), between(cap, 1, 0xffffffff),
                   between(ri, 0, avail), between(ro, 0, cap), off >= 0)
    both("zlib native cursor conservation", domain,
         z.And(one(ret, (0, 1)), used == avail-ri, new == off+used, produced == cap-ro,
               done == (ret == 1), needs == z.And(z.Not(done), ri == 0)),
         z.And(used+ri == avail, new+ri == off+avail, produced+ro == cap,
               z.Or(z.And(ret == 0, z.Not(done), needs == (used == avail)),
                    z.And(ret == 1, done, z.Not(needs)))))


def models():
    # Canonical scalar domain. Type is supplied by the generic caller.
    # DataModelFloat carries the same 64-bit payload (no numeric coercion).
    dm = z.Datatype("DM")
    dm.declare("Null")
    dm.declare("Bool", ("boolean", z.BoolSort()))
    dm.declare("Int", ("number", z.IntSort()))
    dm.declare("Float", ("bits", z.BitVecSort(64)))
    dm.declare("String", ("text", z.StringSort()))
    dm = dm.create()
    tag, i = z.Ints("type i")
    f, b, t = z.BitVec("bits", 64), z.Bool("bool"), z.String("text")
    wire = z.Const("dm", dm)
    dom = z.And(between(tag, 0, 4), between(i, -(2**63), 2**63-1))
    # Graph of the deserializer, compared with the image of serialization.
    decoder = z.Or(z.And(tag == 0, dm.is_Null(wire)),
                   z.And(tag == 1, dm.is_Bool(wire), dm.boolean(wire) == b),
                   z.And(tag == 2, dm.is_Int(wire), dm.number(wire) == i),
                   z.And(tag == 3, dm.is_Float(wire), dm.bits(wire) == f),
                   z.And(tag == 4, dm.is_String(wire), dm.text(wire) == t))
    encoder = wire == z.If(tag == 0, dm.Null, z.If(tag == 1, dm.Bool(b),
                      z.If(tag == 2, dm.Int(i), z.If(tag == 3, dm.Float(f), dm.String(t)))))
    both("DataModel scalar / non-nested Option", dom, decoder, encoder)
    negative("DataModel Int tag lost", dom, tag == 2, wire == dm.Float(f), z.Not(decoder))
    # Structural induction step at any position. Uninterpreted children
    # stand for already roundtripped subtrees. Indexing a map is extensional.
    child = z.DeclareSort("Child")
    x, y = z.Consts("x y", child)
    seq = z.Const("items", z.SeqSort(child))
    result = z.Const("result", z.SeqSort(child))
    length = z.Length(seq)
    both("DataModelSeq ordered append", True, result == z.Concat(seq, z.Unit(x)),
         z.And(z.Length(result) == length+1, z.SubSeq(result, 0, length) == seq,
               result[length] == x))
    fields = z.Array("fields", z.StringSort(), child)
    key, lookup = z.Strings("key lookup")
    both("DataModelStruct unique-key add / replace", True,
         z.Select(z.Store(fields, key, x), lookup) == y,
         z.Or(z.And(key == lookup, y == x), z.And(key != lookup, y == fields[lookup])))
    for precision in (11, 24, 53):
        limit = 2**precision - 1
        both(f"DataModelInt safe range p={precision}", between(i, -(2**63), 2**63-1),
             z.Not(z.Or(i > limit, i < -limit)), z.Abs(i) < 2**precision)


def main():
    print(f"Z3 {z.get_version_string()} timeout={TIMEOUT}ms per query")
    url()
    tar()
    streams()
    models()
    print(f"[PASS] {proofs} relation pairs, {controls} SAT negative controls")


if __name__ == "__main__":
    main()
