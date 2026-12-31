#!/usr/bin/env python3
"""Functional contracts only. Every theorem checks SAT premises and UNSAT negation."""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
try:
    import z3 as z
except ModuleNotFoundError:
    # Optional preinstalled verification environment on the build host.
    site = Path("/tmp/cjcj_ext_tools/v/lib") / f"python{sys.version_info.major}.{sys.version_info.minor}/site-packages"
    if (site / "z3").is_dir():
        sys.path.append(str(site))
    import z3 as z

PROFILES = {"MD5": (64, 16), "SHA1": (64, 20), "SHA224": (64, 28),
            "SHA256": (64, 32), "SM3": (64, 32), "SHA384": (128, 48),
            "SHA512": (128, 64)}
KINDS = ("Null", "Bool", "Int", "Float", "String", "Array", "Object")
MAX_I64 = (1 << 63) - 1
MAX_I32 = (1 << 31) - 1


def check(name, assumptions, claim, *, mutant=False):
    s = z.Solver()
    s.set(timeout=15000)
    s.add(*assumptions)
    if s.check() != z.sat:
        raise RuntimeError(f"{name} premises unsatisfiable or unknown {s.reason_unknown()}")
    s.add(z.Not(claim))
    result = s.check()
    if result != (z.sat if mutant else z.unsat):
        detail = s.model() if result == z.sat else s.reason_unknown()
        raise RuntimeError(f"{name} returned {result} {detail}")
    if mutant:
        print(f"[NEG] Z3 {name} SAT {s.model()}")
    else:
        print(f"[PASS] Z3 {name} UNSAT")


def digest():
    r, n, m = z.Ints("used chunk next_chunk")
    for block, width in ((64, 32), (128, 64)):
        # Append64 / Sha512Append: fill a partial block, run direct blocks,
        # then copy the remaining suffix. Compare with one Euclidean split.
        def append(used, count):
            partial = z.And(used > 0, count >= block - used)
            remain = count - z.If(partial, block - used, 0)
            return (z.If(partial, 1, 0) + remain / block,
                    z.If(count < block - used, used + count, remain % block))

        a, tail = append(r, n)
        b, last = append(tail, m)
        domain = [r >= 0, r < block, n >= 0, m >= 0]
        check(f"{block}B append and split", domain, z.And(
            a >= 0, tail >= 0, tail < block, block*a + tail == r+n,
            a+b == (r+n+m)/block, last == (r+n+m) % block))
        # Each source position must map to the same block and offset as in
        # the logical concatenation, including a short copy into an old tail.
        j = z.Int("source_position")
        first = z.If(r == 0, 0, block-r)
        direct = j-first
        full = z.If(r == 0, 0, 1) + direct/block
        dst = z.If(j < first, r+j, full*block+direct % block)
        check(f"{block}B byte position across partial and direct copies",
              domain + [j >= 0, j < n],
              z.And(dst == r+j, (dst >= a*block) == (j >= n-tail)))
        offset = block - block//8
        pad = z.If(r+1 > offset, 2, 1)
        zeros = z.If(pad == 2, block-r-1+offset, offset-r-1)
        check(f"{block}B final marker and length", domain, z.And(
            zeros >= 0, zeros < block, r+1+zeros+block//8 == pad*block))
        # Two-word byte counter and trailer, modulo the field width.
        hi, lo = z.BitVecs("hi lo", width)
        delta = z.BitVec("delta", 64)
        old = z.Concat(hi, lo)
        if width == 32:
            count = old + delta
            upper, lower = z.Extract(63, 32, count), z.Extract(31, 0, count)
        else:
            lower = lo + delta
            upper = hi + z.If(z.ULT(lower, delta), z.BitVecVal(1, 64), z.BitVecVal(0, 64))
            count = old + z.ZeroExt(64, delta)
        trailer = z.Concat((upper << 3) | z.LShR(lower, width-3), lower << 3)
        check(f"{block}B carry and bit count", [], z.And(
            z.Concat(upper, lower) == count, trailer == count << 3,
            z.ZeroExt(width, lo & (block-1)) == old & (block-1)))
    check("drop partial block", [r > 0, r < 64, n == 64-r],
          r+n == (r+n) % 64, mutant=True)


def hmac():
    k, block, d, i = z.Ints("key_len block digest index")
    raw, hashed = z.BitVecs("raw hashed", 8)
    domain = [k >= 1, k <= MAX_I32, i >= 0, i < block,
              z.Or(*(z.And(block == b, d == size) for b, size in set(PROFILES.values())))]
    effective = z.If(k > block, d, k)
    byte = z.If(i < effective, z.If(k > block, hashed, raw), 0)
    inner = byte ^ 0x36
    outer = inner ^ 0x36 ^ 0x5c
    check("SetHmacKey normalization, zero fill and XOR", domain, z.And(
        effective > 0, effective <= block, block <= 128,
        z.Implies(k == block, byte == raw),
        z.Implies(z.And(k > block, i < d), byte == hashed),
        z.Implies(z.Or(z.And(k <= block, i >= k), z.And(k > block, i >= d)), byte == 0),
        inner != outer, outer == byte ^ 0x5c, inner ^ outer == 0x6a))
    check("rehash equal-length key", domain + [k == block],
          z.If(k >= block, d, k) == effective, mutant=True)


def pkcs7():
    # Exact unsigned 32-bit CheckPadding loop, indexed from the last byte.
    tail = [z.ZeroExt(24, z.BitVec(f"byte_{i}", 8)) for i in range(16)]
    size = tail[0]
    bad = z.LShR(16-size, 31)
    for i, byte in enumerate(tail):
        bad |= -z.LShR(i-size, 31) & (byte ^ size)
    accepted = size & -z.LShR(bad-1, 31)
    valid = z.And(z.UGE(size, 1), z.ULE(size, 16),
                  *(z.Or(z.ULE(size, i), byte == size) for i, byte in enumerate(tail)))
    check("CheckPadding agrees with valid suffix for all 16-byte blocks", [],
          accepted == z.If(valid, size, 0))

    # Pointwise inverses over arbitrary byte arrays. In the reverse direction
    # the valid-suffix premise is instantiated at the arbitrary compared index.
    n, j, length, p = z.Ints("plain_len index padded_len pad_size")
    data = z.Array("data", z.IntSort(), z.IntSort())
    pad = 16 - n % 16
    cap = (n/16 + 1)*16
    check("PKCS7 capacity and bounds", [n >= 0, n <= MAX_I64-16], z.And(
        pad >= 1, pad <= 16, cap == n+pad, cap % 16 == 0, cap <= MAX_I64,
        z.Implies(n % 16 == 0, pad == 16)))
    def padded(at):
        return z.If(at < n, data[at], pad)
    decoded = padded(cap-1)
    check("PKCS7 unpad(pad(x))", [n >= 0, j >= 0, j < cap], z.And(
        decoded >= 1, decoded <= 16, cap-decoded == n,
        z.If(j >= cap-decoded, padded(j) == decoded, padded(j) == data[j])))
    plain = length-p
    fresh = 16 - plain % 16
    check("PKCS7 pad(unpad(y)) on valid encodings",
          [length > 0, length % 16 == 0, p >= 1, p <= 16, data[length-1] == p,
           j >= 0, j < length, z.Implies(j >= length-p, data[j] == p)],
          z.And(plain >= 0, plain+fresh == length, z.If(j < plain, data[j], fresh) == data[j]))
    check("omit mandatory full block", [n >= 0, n % 16 == 0],
          n + pad % 16 == cap, mutant=True)


def sm4():
    t, n, r, iv, key, mode = z.Ints("tag n tail iv key mode")
    # Modes 0,1,2 denote ECB, fixed-IV modes, GCM respectively.
    ctor = z.And(key == 16, z.If(mode == 2, z.And(iv > 0, t >= 12, t <= 16),
                                 z.Or(mode == 0, iv == 16)))
    native = z.Or(mode != 2, iv == 12, z.And(iv >= 1, iv <= 128))
    check("SM4 IV and GCM tag acceptance through ControlGcm",
          [mode >= 0, mode <= 2, iv >= 0],
          z.And(ctor, native) == z.And(key == 16, z.Or(
              mode == 0, z.And(mode == 1, iv == 16),
              z.And(mode == 2, iv >= 1, iv <= 128, t >= 12, t <= 16))))
    check("GCM direct capacity, tag split and short input",
          [t >= 12, t <= 16, n >= 0, n <= 0x3fff0000], z.And(
              n+t <= MAX_I32, n+16 <= MAX_I32, (n-t >= 0) == (n >= t),
              z.Implies(n >= t, z.And(n-t < n, n-t+t == n))))
    # decrypt(InputStream): keep all, replace tail, or shift a partial tail.
    small = r+n <= t
    old = z.If(small, 0, z.If(n >= t, r, r+n-t))
    new = z.If(n >= t, n-t, 0)
    kept = z.If(small, r+n, t)
    check("GCM streaming split conserves tag suffix",
          [t >= 12, t <= 16, r >= 0, r <= t, n > 0, n <= 4096],
          z.And(old >= 0, old <= r, new >= 0, new <= n, kept <= t,
                z.Implies(new > 0, old == r), old+new+kept == r+n,
                (kept == t) == (r+n >= t)))


def json_contracts():
    # Distinct constructors even for numerically equal Int and Float values.
    kind = z.Datatype("JsonValue")
    sorts = (None, z.BoolSort(), z.IntSort(), z.Float64(), z.StringSort(),
             z.SeqSort(z.IntSort()), z.ArraySort(z.StringSort(), z.IntSort()))
    for name, sort in zip(KINDS, sorts):
        kind.declare("Js"+name, *([] if sort is None else [(name+"Value", sort)]))
    kind = kind.create()
    value = z.Const("value", kind)
    tests = [getattr(kind, "is_Js"+k)(value) for k in KINDS]
    tag = z.Sum([z.If(test, i, 0) for i, test in enumerate(tests)])
    check("JsonKind exclusive tags and asFloat widening", [], z.And(
        z.PbEq([(test, 1) for test in tests], 1),
        *(test == (tag == i) for i, test in enumerate(tests)),
        z.Or(tests[2], tests[3]) == z.And(tag >= 2, tag <= 3)))

    # Child IDs stand for equivalence classes under structural equality.
    # An object is a finite map represented by stores over a missing sentinel.
    # Independent field insertions commute, unlike appends to an ordered array.
    fields = z.Const("fields", sorts[6])
    k1, k2 = z.Strings("k1 k2")
    x, y = z.Ints("x y")
    xy = z.Store(z.Store(fields, k1, x), k2, y)
    yx = z.Store(z.Store(fields, k2, y), k1, x)
    check("JsonObject put and field order", [k1 != k2, x != y], z.And(
        kind.JsObject(xy) == kind.JsObject(yx), xy[k1] == x, xy[k2] == y,
        z.Store(xy, k1, y) == z.Store(z.Store(fields, k1, y), k2, y)))
    items = z.Const("items", sorts[5])
    appended = z.Concat(items, z.Unit(x), z.Unit(y))
    check("JsonArray add and order", [x != y], z.And(
        z.Length(appended) == z.Length(items)+2,
        kind.JsArray(appended) != kind.JsArray(z.Concat(items, z.Unit(y), z.Unit(x)))))

    a, b, digit = z.Ints("accumulator magnitude digit")
    neg = z.Bool("negative")
    limit = 1 << 63
    after = a*10+digit
    heap = a <= limit//10
    local = z.And(a <= (2**64-1)//10, 2**64-1-a*10 >= digit)
    check("decimal accumulator guards", [a >= 0, a < 2**64, digit >= 0, digit <= 9],
          z.And(z.Implies(heap, after < 2**64), local == (after < 2**64),
                z.Implies(after <= limit, z.And(heap, local))))
    signed = z.If(neg, -b, b)
    fast = z.Or(b <= MAX_I64, z.And(neg, b == limit))
    magnitude = z.If(signed < 0, -(signed+1)+1, signed)
    check("Int64 signed boundaries and magnitude recovery", [b >= 0, b < 2**64],
          z.And(fast == z.And(signed >= -limit, signed <= MAX_I64),
                z.Implies(fast, z.And(magnitude == b, magnitude < 10**19))))
    bits = z.BitVec("float64_bits", 64)
    f = z.fpBVToFP(bits, z.Float64())
    check("Float64 finite parse/write guard", [],
          z.Or(z.fpIsNaN(f), z.fpIsInf(f)) == (z.Extract(62, 52, bits) == 2047))
    def as_float(n):
        return z.fpSignedToFP(z.RNE(), z.BitVecVal(n, 64), z.Float64())
    edge = 2**53
    check("asFloat binary64 precision boundary", [], z.And(
        as_float(edge-1) != as_float(edge), as_float(edge) == as_float(edge+1),
        as_float(edge+2) != as_float(edge), as_float(-edge-1) == as_float(-edge)))
    check("allow positive 2^63", [b == limit, z.Not(neg)], (b <= limit) == fast, mutant=True)


def main():
    digest()
    hmac()
    pkcs7()
    sm4()
    json_contracts()


if __name__ == "__main__":
    main()
