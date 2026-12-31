#!/usr/bin/env python3
"""Counterexample queries for stdx algorithm contracts. Requires z3-solver."""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / ".deps"))
import z3 as z


def check(label, domain, claim, *, mutant=False):
    solver = z.Solver()
    solver.set(timeout=15000)
    solver.add(domain)
    if solver.check() != z.sat:
        raise RuntimeError(f"{label}: empty or unknown proof domain")
    solver.add(z.Not(claim))
    result = solver.check()
    if result != (z.sat if mutant else z.unsat):
        detail = solver.model() if result == z.sat else solver.reason_unknown()
        raise RuntimeError(f"{label}: unexpected {result} {detail}")
    print(f"[{'NEG' if mutant else 'PASS'}] {label} ({result})")


def surrogate():
    # UInt32 temporaries in both handleEscape implementations.
    h, l, cp = z.BitVecs("high low cp", 32)

    def between(x, a, b):
        return z.And(z.UGE(x, a), z.ULE(x, b))

    def valid(x, y):
        return z.And(between(x, 0xD800, 0xDBFF), between(y, 0xDC00, 0xDFFF))

    def decode(x, y, shift=10):
        return (((x & 1023) << shift) | (y & 1023)) + 0x10000

    def encode(x):
        return 0xD800 + z.LShR(x - 0x10000, 10), 0xDC00 + ((x - 0x10000) & 1023)

    scalar = decode(h, l)
    a, b = encode(scalar)
    check("UTF-16 pair -> supplementary scalar -> pair", valid(h, l),
          z.And(between(scalar, 0x10000, 0x10FFFF), h == a, l == b))
    a, b = encode(cp)
    check("supplementary scalar -> UTF-16 pair -> scalar", between(cp, 0x10000, 0x10FFFF),
          z.And(valid(a, b), decode(a, b) == cp))
    check("shift high surrogate by 9", valid(h, l), decode(h, l, 9) == scalar, mutant=True)


def percent():
    # URL.encodeByTuple / decodeByTuple, over octets before UTF-8 validation.
    # Distinct first bytes and exact consumption make the inverse compositional.
    x, hi, lo = z.BitVecs("byte hi lo", 8)
    component = z.Bool("component")

    def in_range(c, a, b):
        return z.And(z.UGE(c, ord(a)), z.ULE(c, ord(b)))

    def member(c, chars):
        return z.Or(*(c == ord(k) for k in chars))

    def reserved(c):
        return member(c, "#$&+,/:;=?@")

    safe = z.Or(in_range(x, '0', '9'), in_range(x, 'a', 'z'), in_range(x, 'A', 'Z'),
                member(x, "!'-.*()_~"), z.And(z.Not(component), reserved(x)))

    def digit(n):
        return z.If(z.ULT(n, 10), 48 + n, 55 + n)

    def unhex(c):
        return z.If(in_range(c, '0', '9'), c - 48,
                    z.If(in_range(c, 'A', 'F'), c - 55,
                         z.If(in_range(c, 'a', 'f'), c - 87, 255)))

    def inverse(mask):
        first = z.If(safe, x, ord('%'))
        h, l = unhex(digit(z.LShR(x, 4))), unhex(digit(x & mask))
        decoded = (h << 4) | l
        escaped = first == ord('%')
        return z.And(z.If(escaped, 3, 1) == z.If(safe, 1, 3),
                     z.Implies(escaped, z.And(((h | l) & 240) == 0,
                                            z.Or(component, z.Not(reserved(decoded))))),
                     z.If(escaped, decoded, first) == x)

    check("URL and component percent roundtrip + width", True, inverse(15))
    hex_chars = "0123456789aAbBcCdDeEfF"
    check("percent escape rejects exactly non-hex pairs", True,
          (((unhex(hi) | unhex(lo)) & 240) == 0) ==
          z.And(member(hi, hex_chars), member(lo, hex_chars)))
    check("truncate low nibble", True, inverse(7), mutant=True)


def dot_segments():
    """Induction over unbounded token lists, with arbitrary ordinary names.

    Tokens 0..3 are '.', '..', '/.', '/..'. 4 is '/'. Larger odd IDs
    include a slash, even IDs are bare. Only position zero may be bare.
    Concatenating canonical tokens and retokenizing preserves boundaries:
    every subsequent token starts with its own slash, even the empty name.
    """
    n, m, i, x, y = z.Ints("remaining height index token following")
    stack = z.Array("out", z.IntSort(), z.IntSort())
    leading = z.Or(x == 0, x == 1)
    dot = z.Or(x == 2, x == 3)
    # A consumes the slash of the next token, dropping it if it was empty.
    # D consumes a terminal bare dot. B/C consume the dot token even when
    # they emit a final slash. E moves one whole ordinary segment.
    def width(t, remaining, following):
        return z.If(z.And(z.Or(t == 0, t == 1), remaining > 1, following == 4), 2, 1)

    consumed = width(x, n, y)

    def slashed(t):
        return z.Or(t == 2, t == 3, t == 4, z.And(t >= 5, t % 2 == 1))

    domain = z.And(n > 0, m >= 0, x >= 0, slashed(y),
                   z.Implies(m > 0, slashed(x)))

    def transition(token, height, buf, last, leak=False):
        pop = z.And(token == 3, height > 0)
        base = z.If(pop, height - 1, height)
        copy = token >= (3 if leak else 4)
        emit = z.Or(copy, z.And(z.Or(token == 2, token == 3), last))
        return (z.If(emit, base + 1, base),
                z.If(emit, z.Store(buf, base, z.If(copy, token, 4)), buf))

    size, updated = transition(x, m, stack, n == 1)
    check("RFC 3986 A-E strict rank and stack bound", domain,
          z.And(n - consumed >= 0, n - consumed < n, size >= 0, size <= m + consumed))
    # A alone strips a leading slash from y and can expose a bare name.
    # When y is "/" it is consumed; any third token is already slashed.
    stripped = z.If(y <= 3, y - 2, y + 1)
    third = z.Int("third")
    head = z.If(leading, z.If(y == 4, third, stripped), y)
    check("bare names only before first output", z.And(domain, slashed(third)),
          z.Implies(n > consumed, z.And(head >= 0, z.Or(size == 0, slashed(head)))))
    check("stall on slash-dot", domain, n - z.If(dot, 0, consumed) < n, mutant=True)

    def clean(k, t):
        return z.And(t >= 4, z.Or(k == 0, t == 4, t % 2 == 1))

    # Universal position i. Empty stack is vacuously clean. A bare ordinary
    # token is only possible at the start, before any output was produced.
    prior = z.And(domain, i >= 0, z.Implies(i < m, clean(i, stack[i])))
    check("dot removal preserves canonical stack", prior,
          z.Implies(i < size, clean(i, updated[i])))
    bad_size, bad = transition(x, m, stack, n == 1, leak=True)
    check("copy slash-dot-dot", prior, z.Implies(i < bad_size, clean(i, bad[i])), mutant=True)

    # Replay induction: after m moves, out[0:m] equals input[0:m].
    # No A-D branch can fire. At m = length the whole list is unchanged.
    src = z.Array("normal", z.IntSort(), z.IntSort())
    length = z.Int("length")
    replay = z.And(0 <= m, m < length, i >= 0, clean(m, src[m]),
                   z.Implies(i < m, stack[i] == src[i]))
    count, buf = transition(src[m], m, stack, m + 1 == length)
    check("canonical replay prefix (idempotence)", replay,
          z.And(width(src[m], length - m, src[m+1]) == 1, count == m + 1,
                z.Implies(i < count, buf[i] == src[i])))


def data_model():
    # These ordinals are proof labels for constructor dispatch, not wire IDs.
    # Source types can share a constructor (e.g. Int32 and Int64).
    kind, variants = z.EnumSort("ModelKind", [
        "DataModelNull", "DataModelBool", "DataModelInt", "DataModelFloat",
        "DataModelString", "DataModelSeq", "DataModelStruct"])
    null, boolean, integer, real, string, seq, struct = variants
    tag, value = z.Int("tag"), z.Const("kind", kind)

    def encode(v):
        return z.If(v == null, 0, z.If(v == boolean, 1, z.If(v == integer, 2,
               z.If(v == real, 3, z.If(v == string, 4, z.If(v == seq, 5, 6))))))

    def decode(t, last=struct):
        return z.If(t == 0, null, z.If(t == 1, boolean, z.If(t == 2, integer,
               z.If(t == 3, real, z.If(t == 4, string, z.If(t == 5, seq, last))))))

    code = encode(value)
    check("DataModel constructor -> tag -> constructor", True,
          z.And(0 <= code, code < 7, decode(code) == value))
    check("DataModel tag -> constructor -> tag", z.And(0 <= tag, tag < 7),
          encode(decode(tag)) == tag)
    check("alias Struct and Seq", True, decode(code, seq) == value, mutant=True)


def main():
    surrogate()
    percent()
    dot_segments()
    data_model()


if __name__ == "__main__":
    main()
