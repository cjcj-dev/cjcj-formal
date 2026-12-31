#!/usr/bin/env python3
"""Z3 models of the cjcj .cjo FlatBuffers verifier, field encodings and output ordering.

Each case proves a claim (its negation must be unsat) and then drops one guard and
requires a counterexample (sat). `unknown` fails both. Int64 is a 64-bit vector, so a
missing range check shows up as wraparound. Tag tables are parsed from the compiler
sources at run time, so a changed mapping changes the model.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True


def load_z3():
    try:
        import z3
        return z3
    except ImportError:
        pass
    for path in (os.environ.get("Z3_PYTHONPATH"), os.path.join(HERE, ".deps")):
        if path and os.path.isdir(path):
            sys.path.insert(0, path)
            try:
                import z3
                return z3
            except ImportError:
                sys.path.remove(path)
    return None


z3 = load_z3()
if z3 is None:
    print("SKIPPED: Z3 is unavailable, no proof was run. Run "
          "python3 -m pip install --target .deps z3-solver in the suite directory")
    sys.exit(3)
from z3 import (And, BitVec, BitVecVal, Bool, BoolVal, Concat, Extract, If, Implies, Int, LShR, Not, Or,
                SignExt, Solver, UDiv, UGE, UGT, ULE, ULT, URem, ZeroExt, sat, unsat)

ROOT = os.environ.get("CJCJ_ROOT", "/tmp/wt_cjcj_integrated")
FB = "packages/flatbuffers/src/"
MO = "packages/modules/src/"
AST = "packages/ast/src/"
RESULTS = []        # (name, ok, detail)
INT32_MAX = 2**31 - 1


def src(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


def solve(assume, goal):
    s = Solver()
    s.set("timeout", 15000)
    s.add(*assume)
    s.add(Not(goal))
    r = s.check()
    return r, (s.model() if r == sat else None)


def case(name, assume, goal, controls):
    r, m = solve(assume, goal)
    RESULTS.append((name, r == unsat, "proved" if r == unsat else f"{r} {m}"))
    if not controls:
        RESULTS.append((name + " / control", False, "no negative control"))
    for label, c_assume, c_goal in controls:
        r, m = solve(c_assume, c_goal)
        text = ", ".join(f"{d}={m[d]}" for d in m.decls()[:6]) if r == sat else str(r)
        RESULTS.append((f"{name} / control: {label}", r == sat, "counterexample " + text))


def fact(name, ok, detail):
    RESULTS.append((name, bool(ok), detail))


def z64(x):
    return ZeroExt(64 - x.size(), x)


def bv(name, bits=64):
    return BitVec(name, bits)


size = bv("size")
SIZE = [size > 0, size < INT32_MAX]              # FlatBufferRuntime.cj: size_ < opts.maxSize


def fits(e, n):
    """VerifierTemplate.Verify(elem, elemLen)."""
    return And(e >= 0, n >= 0, n < size, e <= size - n)


def inside(e, n):
    return And(e >= 0, n >= 0, e + n >= e, e + n <= size)


# ---------------------------------------------------------------- A. verifier bounds
def bounds():
    e, n = bv("elem"), bv("len")
    case("A1 Verify(elem, len) implies a wrap-free in-buffer range", SIZE + [fits(e, n)], inside(e, n),
         [("wrapping sum elem + len <= size", SIZE + [e >= 0, n >= 0, e + n <= size], inside(e, n))])

    pos, i = bv("pos"), bv("i")
    soff, vts = bv("soffset", 32), bv("vtsize", 16)
    vt = pos - SignExt(32, soff)
    start = SIZE + [fits(pos, BitVecVal(4, 64)), fits(vt, BitVecVal(2, 64)), fits(vt, z64(vts))]
    even, minimum = [vts & 1 == 0], [z64(vts) >= 4]
    slot = 4 + i * 2
    index = [i >= 0, i < 64, slot < z64(vts)]
    case("A2 vtable header and every admitted slot are in bounds", start + even + minimum + index,
         And(inside(vt, BitVecVal(4, 64)), inside(vt + slot, BitVecVal(2, 64)), vt + slot + 2 <= vt + z64(vts)),
         [("no even-size check", start + minimum + index, inside(vt + slot, BitVecVal(2, 64))),
          ("no vtSize >= 4 check", start + even, inside(vt, BitVecVal(4, 64)))])

    ts, off, w = bv("tableSize", 16), bv("fieldOffset", 16), bv("width")
    table = SIZE + [fits(pos, z64(ts)), z64(ts) >= 4]
    widths = [Or(*[w == k for k in (1, 2, 3, 4, 8, 20, 40)])]     # every Inline width in the layouts
    field = pos + z64(off)
    ok = And(inside(field, w), field >= pos + 4, field + w <= pos + z64(ts))
    case("A3 inline field stays inside its table and off the soffset",
         table + widths + [z64(off) >= 4, w <= z64(ts) - z64(off)], ok,
         [("no width <= available check", table + widths + [z64(off) >= 4], ok),
          ("no offset >= 4 check", table + widths + [w <= z64(ts) - z64(off)], ok)])

    vec, k, count = bv("vec"), bv("k"), bv("count", 32)
    for es in (1, 2, 4, 8):
        n64 = 4 + es * z64(count)
        n32 = z64(4 + BitVecVal(es, 32) * count)
        elem = vec + 4 + k * es
        good = And(inside(elem, BitVecVal(es, 64)), z64(count) * es <= size)
        base = SIZE + [fits(vec, BitVecVal(4, 64)), k >= 0, k < z64(count)]
        case(f"A4 vector of {es}-byte elements: length * elemSize cannot overflow",
             base + [z64(count) < INT32_MAX // es, fits(vec, n64)], good,
             [("32-bit product, no maxElems check", base + [fits(vec, n32)], good)])

    p, uo = bv("start"), bv("uoffset", 32)
    target = p + z64(uo)
    edge = SIZE + [fits(p, BitVecVal(4, 64)), uo != 0, SignExt(32, uo) >= 0, fits(target, BitVecVal(1, 64))]
    signed = p + SignExt(32, uo)
    case("A5 a uoffset edge strictly advances and lands in the buffer", edge, And(target > p, target < size),
         [("signed uoffset without the sign check",
           SIZE + [fits(p, BitVecVal(4, 64)), uo != 0, fits(signed, BitVecVal(1, 64))], signed > p),
          ("zero offset accepted",
           SIZE + [fits(p, BitVecVal(4, 64)), SignExt(32, uo) >= 0, fits(target, BitVecVal(1, 64))], target > p)])

    # Ranking function: a child table's position exceeds its parent's, directly or through a vector.
    par, fo = bv("parent"), bv("fieldOffset", 16)
    u1, u2 = bv("u1", 32), bv("u2", 32)
    f0 = par + z64(fo)
    c1 = f0 + z64(u1)
    el = c1 + 4 + k * 4
    c2 = el + z64(u2)
    walk = SIZE + [par >= 0, par < size, z64(fo) >= 4, fits(f0, BitVecVal(4, 64)), u1 != 0, SignExt(32, u1) >= 0,
                   fits(c1, BitVecVal(4, 64))]
    more = [k >= 0, k < z64(count), z64(count) < INT32_MAX // 4, fits(c1, 4 + 4 * z64(count)),
            u2 != 0, SignExt(32, u2) >= 0, fits(c2, BitVecVal(1, 64))]
    c2s = el + SignExt(32, u2)
    case("A6 the table graph is acyclic: child position > parent position", walk + more, And(c1 > par, c2 > c1, c2 > par),
         [("signed element offset", walk + more[:4] + [u2 != 0, fits(c2s, BitVecVal(1, 64))], c2s > par)])

    d, t, md, mt = (bv(x, 32) for x in ("depth", "tables", "maxDepth", "maxTables"))
    inv = [ULE(d, md), ULE(t, mt)]
    after = And(ULE(d + 1, md), ULE(t + 1, mt), UGT(d + 1, d), UGT(t + 1, t), d + 1 - 1 == d)
    case("A7 VerifyComplexity keeps depth <= maxDepth and tables <= maxTables", inv + [ULT(d, md), ULT(t, mt)], after,
         [("<= instead of <", inv + [ULE(d, md), ULE(t, mt)], after)])

    text = src(FB + "CjoVerifier.cj")
    lo, hi = (int(re.search(rf"{x}_CJO_MAX_TABLES: UInt32 = ([\d_]+)u32", text)[1].replace("_", "")) for x in ("MIN", "MAX"))
    s32 = Extract(31, 0, size)
    cand = s32 * 4
    capped = If(size >= hi // 4, BitVecVal(hi, 32), If(ULT(cand, lo), BitVecVal(lo, 32), cand))
    uncapped = If(ULT(cand, lo), BitVecVal(lo, 32), cand)

    def budget(x):
        return And(UGE(x, lo), ULE(x, hi), Or(x == hi, z64(x) >= size * 4))
    case("A8 the table budget is clamped and size * 4 does not wrap", SIZE, budget(capped),
         [("no upper clamp", SIZE, budget(uncapped))])

    # CjoFlatBuffer re-checks its own reads, so a slot missing from the layout is still memory safe.
    rs = bv("slot")
    fp = pos + z64(off)
    guard = SIZE + [pos >= 0, pos < size, off != 0]
    case("A9 CjoFlatBuffer.U8Field stays in bounds for a slot the verifier skipped",
         guard + [fp >= 0, fp <= size - 1], inside(fp, BitVecVal(1, 64)),
         [("no IsInBounds", guard, inside(fp, BitVecVal(1, 64)))])
    case("A10 the reader's slot <= vtableSize - 2 test covers both bytes of the slot",
         [rs >= 0, rs <= z64(vts) - 2], And(rs + 2 <= z64(vts), rs + 2 > rs),
         [("slot < vtableSize", [rs >= 0, rs < z64(vts)], rs + 2 <= z64(vts))])

    unverified = SIZE + [vec >= 0, vec <= size - 4]
    case("A12 a verified vector's length is bounded by the file size",
         unverified + [z64(count) < INT32_MAX // 4, fits(vec, 4 + 4 * z64(count))], z64(count) * 4 < size,
         [("VectorField check only, as for the slots in FIND 1", unverified + [size == 64], z64(count) * 4 < size)])

    ti, tc = bv("wireIndex", 32), bv("count64")
    base = [tc >= 0, tc < INT32_MAX, ti != 0]
    zero_based = And(z64(ti) - 1 >= 0, z64(ti) - 1 < tc)
    case("A11 1-based type and decl indices map into the table", base + [z64(ti) <= tc], zero_based,
         [("nonzero check only, as in GetFormatExprByIndex", base, zero_based)])


# ---------------------------------------------------------------- B. encodings
def function_body(text, name):
    m = re.search(rf"^( *)(?:public |private )*func {name}\(", text, re.M)
    if not m:
        return ""
    end = text.find(f"\n{m[1]}}}\n", m.start())
    return text[m.start():end + len(m[1]) + 3]


def arms(body):
    out = []
    for labels, value in re.findall(r"case ([\w.| ]+?) => (?:return )?(\d+)u(?:8|16)\b", body):
        out += [(x.strip().split(".")[-1], int(value)) for x in labels.split("|") if x.strip() != "_"]
    out += [(a or b, int(v)) for a, b, v in
            re.findall(r"if \(+\w+ (?:as (\w+)\)\.isSome\(\)|is (\w+))\)+ \{ return (\d+)u", body)]
    out += [(a, int(v)) for a, v in re.findall(r"== TokenKind\.(\w+)\) \{ return (\d+)u", body)]
    return out


def table(x, values):
    e = BitVecVal(0xFFFF, 16)
    for idx, v in enumerate(values):
        e = If(x == idx, BitVecVal(v, 16), e)
    return e


KNOWN_ALIASES = {("PackageAccess", "INTERNAL", "PRIVATE")}     # FIND 5
aliases = set()


def tags():
    text = src(MO + "CjoWireMapping.cj")
    x, y = bv("x", 16), bv("y", 16)
    names = [n for n in re.findall(r"^(?:public )?func (\w+)\(", text, re.M) if len(arms(function_body(text, n))) > 1]
    fact("B1 tag tables found in CjoWireMapping.cj", len(names) >= 10, f"{len(names)}: {' '.join(names)}")
    for name in names:
        pairs = arms(function_body(text, name))
        values, n = [v for _, v in pairs], len(pairs)
        clash = {(name, a, b) for i, (a, v) in enumerate(pairs) for b, u in pairs[i + 1:] if u == v}
        aliases.update(clash)
        labels = [a for a, _ in pairs]
        skip = [Not(Or(And(x == labels.index(a), y == labels.index(b)), And(y == labels.index(a), x == labels.index(b))))
                for f, a, b in clash & KNOWN_ALIASES]
        dom = [ULT(x, n), ULT(y, n), x != y]
        merged = [values[1]] + values[1:]
        case(f"B1 {name}: {n} tags, no aliasing" + (" outside the known pair" if skip else ""),
             dom + skip, table(x, values) != table(y, values),
             [("first two tags merged", dom, table(x, merged) != table(y, merged))]
             + ([("known alias INTERNAL/PRIVATE", dom, table(x, values) != table(y, values))] if skip else []))


def modes():
    text = src(AST + "ASTModalInfo.cj")
    enc = dict(re.findall(r"case (\w+) => (\d)u8", text))
    dec = {v: k for v, k in re.findall(r"case (\d)u8 => (\w+)", text)}
    names = sorted(enc)
    fact("B2 local modes parsed", names == ["FULL", "HALF", "NOT"] and len(dec) == 3, f"encode {enc} decode {dec}")
    m, byte = bv("mode", 16), bv("byte", 16)
    e = table(m, [int(enc[n]) for n in names])

    def back(v, d):
        out = BitVecVal(0xFFFF, 16)                             # FromWire throws
        for value, name in d.items():
            out = If(v == int(value), BitVecVal(names.index(name), 16), out)
        return out
    good = And(back(e, dec) == m, Implies(back(byte, dec) != 0xFFFF, table(back(byte, dec), [int(enc[n]) for n in names]) == byte))
    lossy = {v: ("FULL" if k == "HALF" else k) for v, k in dec.items()}
    case("B2 local mode WireValue/FromWire is a bijection and rejects other bytes", [ULT(m, 3)], good,
         [("HALF decoded as FULL", [ULT(m, 3)], back(e, lossy) == m)])


def annotation_targets():
    t = bv("targets", 16)
    split = t & 0xFF80 != 0
    a1 = If(t == 0xFFFF, BitVecVal(0xFF, 8), If(split, Extract(7, 0, t & 0x7F), Extract(7, 0, t)))
    a2 = If(And(t != 0xFFFF, split), Extract(7, 0, LShR(t & 0xFF80, 7)), BitVecVal(0, 8))

    def decode(lo, hi):
        return If(lo == 0xFF, BitVecVal(0xFFFF, 16), (ZeroExt(8, hi) << 7) | ZeroExt(8, lo))
    dom = [Or(ULE(t, 0x7FFF), t == 0xFFFF)]
    one_byte = Extract(7, 0, t)
    case("B3 annotation targets round trip for bits 0..14 and the all-targets value", dom,
         And(decode(a1, a2) == t, (a1 == 0xFF) == (t == 0xFFFF)),
         [("bit 15 allowed (FIND 6)", [], decode(a1, a2) == t),
          ("low byte only", dom, decode(one_byte, BitVecVal(0, 8)) == t)])


def attributes():
    pack = dict((n, int(v)) for n, v in re.findall(r"case Attribute\.(\w+) => (\d+)\b", src(AST + "AttributePack.cj")))
    fact("B4 AttributeIndex is injective", len(pack) > 100 and len(set(pack.values())) == len(pack),
         f"{len(pack)} attributes, max index {max(pack.values())}")
    body = function_body(src(MO + "CjoPackageIndex.cj"), "IndexFlags")
    uses = re.findall(r"HasWireAttribute\((lo|hi), Attribute\.(\w+)\)", body)
    bad = [f"{w}:{n}={pack[n]}" for w, n in uses if (pack[n] // 64) != (w == "hi")]
    fact("B4 IndexFlags reads every attribute from the word that holds it", len(uses) >= 11 and not bad,
         f"{len(uses)} uses, wrong word: {bad or 'none'}")
    a, b = bv("a"), bv("b")
    one = BitVecVal(1, 64)
    dom = [ULE(a, max(pack.values())), ULE(b, max(pack.values())), a != b]

    def bit(v):
        return one << URem(v, BitVecVal(64, 64))
    case("B4 (word, bit) addressing separates distinct attributes",
         dom, Or(UDiv(a, BitVecVal(64, 64)) != UDiv(b, BitVecVal(64, 64)), bit(a) & bit(b) == 0),
         [("word index ignored", dom, bit(a) & bit(b) == 0)])
    s, i = bv("set", 128), bv("i", 128)
    lo, hi = Extract(63, 0, s), Extract(127, 64, s)

    def read(low, high):
        return Extract(0, 0, LShR(If(ULT(i, 64), ZeroExt(64, low), ZeroExt(64, high)), URem(i, BitVecVal(64, 128))))
    case("B4 attribute words round trip every bit of the set", [ULT(i, 128)], read(lo, hi) == Extract(0, 0, LShR(s, i)),
         [("second word dropped", [ULT(i, 128)], read(lo, BitVecVal(0, 64)) == Extract(0, 0, LShR(s, i)))])


def runtime_annotations():
    w = {n: int(v, 16) for n, v in re.findall(
        r"AstAnnotationKind\.(\w+)\)\) \{ bits \|= 0x([0-9a-f]+)u8", src(MO + "CjoDeclWriter.cj"))}
    r = {n: int(v, 16) for v, n in re.findall(
        r"\(0x([0-9a-f]+)u8, AstAnnotationKind\.(\w+),", src(MO + "CjoDeclLoader.cj"))}
    fact("B5 writer and loader agree on runtime annotation masks", len(w) == 5 and w == r, str(w))
    on = {n: Bool("has_" + n) for n in w}
    pure = Bool("pureDefaultInit")

    def pack(masks):
        out = BitVecVal(0, 8)
        for n in w:
            out = out | If(on[n], BitVecVal(masks[n], 8), BitVecVal(0, 8))
        return out | If(pure, BitVecVal(5, 8), BitVecVal(0, 8))

    def good(masks):
        bits = pack(masks)
        return And(*[(bits & r[n] != 0) == Or(on[n], And(pure, BoolVal(r[n] & 5 != 0))) for n in w])
    first, second = list(w)[:2]
    case("B5 runtime annotation byte decodes to the encoded set", [], good(w),
         [("two annotations share a bit", [], good({**w, second: w[first]}))])


def index_flags():
    flags = [int(v) for v in re.findall(r"const CJO_[A-Z_]+: UInt16 = (\d+)\b", src(MO + "CjoPackageIndex.cj"))]
    x, y = bv("x", 16), bv("y", 16)
    dom = [ULT(x, len(flags)), ULT(y, len(flags)), x != y]
    fact("B6 index flags parsed", len(flags) == 12, str(flags))

    def disjoint(v):
        return And(table(x, v) & table(y, v) == 0, table(x, v) != 0)
    case("B6 package index flags use disjoint bits", dom, disjoint(flags),
         [("one flag set to 3", dom, disjoint([3] + flags[1:]))])


def positions():
    f, p = bv("file", 32), bv("pkg", 32)
    line, col, ig = bv("line"), bv("column"), bv("ignored", 8)

    def le(x):
        return [Extract(j + 7, j, x) for j in range(0, x.size(), 8)]
    data = le(f) + le(p) + le(Extract(31, 0, line)) + le(Extract(31, 0, col)) + [ig] + [BitVecVal(0, 8)] * 3
    fact("B7 Position struct is 20 bytes", len(data) == 20, f"{len(data)} bytes")

    def word(at):
        return Concat(*reversed(data[at:at + 4]))
    good = And(word(0) == f, word(4) == p, SignExt(32, word(8)) == line, SignExt(32, word(12)) == col, data[16] == ig)
    dom = [line >= -2**31, line < 2**31, col >= -2**31, col < 2**31]
    case("B7 Position bytes round trip for Int32 lines and columns", dom, good, [("Int64 line", dom[2:], good)])


def defaults():
    v, wd, rd = bv("value", 8), bv("writerDefault", 8), bv("readerDefault", 8)
    got = If(v == wd, rd, v)
    case("B8 a field omitted at its default is restored when both sides use the same default", [wd == rd], got == v,
         [("different defaults", [], got == v)])
    writer, reader = src(MO + "ModuleFormatWriteBindings.cj"), src(MO + "CjoSignatureMaterializer.cj")
    fact("B8 withImplicitExport defaults to true on both sides",
         "AddBool(8, withImplicitExport, defaultValue: true)" in writer
         and "withImplicitExport = reader.U8Field(importTable, 20, 1u8)" in reader, "writer true, reader 1")


# ---------------------------------------------------------------- C. ordering
def ordering():
    # InsertTypeByString: insert before the first element whose key is greater.
    a, b, c, v = (Int(n) for n in ("k0", "k1", "k2", "key"))
    seq = [a, b, c]
    at = If(a > v, 0, If(b > v, 1, If(c > v, 2, 3)))
    late = If(a > v, 1, If(b > v, 2, 3))

    def insert(pos):
        return [If(pos > j, seq[j] if j < 3 else v, If(pos == j, v, seq[j - 1] if j else v)) for j in range(4)]

    def ordered(s):
        return And(*[s[j] <= s[j + 1] for j in range(3)])
    case("C1 InsertTypeByString keeps the bounds sorted", [a <= b, b <= c], ordered(insert(at)),
         [("insertion one place late", [a <= b, b <= c], ordered(insert(late)))])

    # Two sorted arrangements of the same elements coincide when keys are distinct.
    n = 4
    key = [Int(f"key{j}") for j in range(n)]
    p, q = [Int(f"p{j}") for j in range(n)], [Int(f"q{j}") for j in range(n)]

    def at_key(idx):
        out = key[n - 1]
        for j in range(n - 1):
            out = If(idx == j, key[j], out)
        return out
    perm = [And(z[j] >= 0, z[j] < n) for z in (p, q) for j in range(n)]
    perm += [z[i] != z[j] for z in (p, q) for i in range(n) for j in range(i)]
    srt = [at_key(z[j]) <= at_key(z[j + 1]) for z in (p, q) for j in range(n - 1)]
    unique = [key[i] != key[j] for i in range(n) for j in range(i)]
    same = And(*[p[j] == q[j] for j in range(n)])
    case("C2 sorting by distinct keys gives one order for any input order", perm + srt + unique, same,
         [("equal keys, e.g. equal String() (FIND 8)", perm + srt, same)])

    nxt, i1, i2 = bv("next", 32), bv("i1", 32), bv("i2", 32)
    inv = [UGE(i1, 1), ULE(i1, nxt), ULT(nxt, 2**32 - 1)]
    case("C3 memoised 1-based indices are dense and never reused", inv + [i2 == nxt + 1],
         And(i1 != i2, UGE(i2, 1), ULE(i2, nxt + 1)),
         [("counter not advanced", inv + [i2 == nxt], i1 != i2)])

    x, y, shift = bv("id1"), bv("id2"), bv("shift")
    ids = [x >= 0, x < y, y < 2**40, shift >= 0, shift < 2**40]
    slot_x, slot_y = (x + shift) & 15, (y + shift) & 15
    case("C4 ordering nodes by objectId ignores how many nodes were created earlier", ids, x + shift < y + shift,
         [("ordering by hash slot (FIND 7)", ids + [x & 15 < y & 15], slot_x < slot_y)])

    # MarkImplicitExportOfImportSpec for one package name and up to three import specs.
    used = [Bool(f"present{j}") for j in range(3)]
    reexp = [Bool(f"reexport{j}") for j in range(3)]
    flag = [Bool(f"w{j}") for j in range(3)]
    common, need1, need2 = Bool("common"), Bool("need1"), Bool("need2")

    def run(need, present, re_, w):
        out = []
        for on, r, f in zip(present, re_, w):
            clear = And(on, Not(need), Not(r), Not(common))
            out.append(If(clear, BoolVal(False), f))
            need = And(need, Not(on))
        return need, out
    left, w1 = run(need1, used, reexp, flag)
    # A needed package no spec consumed is appended with withImplicitExport = true.
    present2, re2, start2 = used + [left], reexp + [BoolVal(False)], w1 + [BoolVal(True)]

    def again(need):
        rest, w2 = run(need, present2, re2, start2)
        return And(Not(rest), *[Implies(on, u == o) for on, u, o in zip(present2, w2, start2)])
    exported = [Implies(And(need2, used[0]), w1[0])]
    case("C5 marking implicit exports twice with the same needs changes nothing", [need1 == need2], again(need2),
         [("second export needs another package (FIND 9)", [flag[0], used[0]], And(*exported))])


# ---------------------------------------------------------------- D. layout coverage
def split_top(text):
    out, depth, cur = [], 0, ""
    for ch in text:
        depth += ch in "([" 
        depth -= ch in ")]"
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    return [x for x in out + [cur.strip()] if x]


def bracket(text, at):
    depth = 0
    for j in range(at, len(text)):
        depth += text[j] == "["
        depth -= text[j] == "]"
        if depth == 0:
            return text[at + 1:j]
    return ""


KNOWN_GAPS = {"Decl": (20, 22), "FuncDecl": (8, 9), "Reference": (5, 6), "Binary": (1, 2), "Try": (2, 5)}
gaps = {}


def layout_coverage():
    text = re.sub(r"//[^\n]*", "", src(FB + "CjoVerifier.cj"))

    def layout(name):
        return split_top(bracket(text, text.index("[", text.index(f"private let {name} = "))))
    counts = {n[0].upper() + n[1:]: len(layout(n)) for n in ("decl", "expr", "pattern", "semaTy", "importSpec")}
    exprs = ("Call Unary Binary IncOrDec LitConst Reference Lambda Assign Array Jump FuncArg Subscript Match "
             "Block Try LetPatternDestructor ForIn MatchCase Spawn").split()
    exprs = dict(zip(exprs, (len(split_top(x[1:-1])) for x in layout("exprInfo"))))
    fact("D1 expression layouts parsed", len(exprs) == 19, str(exprs))
    counts.update(exprs)
    counts["FuncDecl"] = len(split_top(layout("declInfo")[9][1:-1]))
    bind = src(MO + "ModuleFormatWriteBindings.cj")
    writer = {}
    for n in counts:
        fn = {"Decl": "CreateDecl", "Expr": "CreateExpr", "Pattern": "CreatePattern", "SemaTy": "CreateSemaTy"}.get(n, f"Create{n}Info")
        body = function_body(src(MO + "CjoDeclWriter.cj"), "SaveFuncInfo") if n == "FuncDecl" else function_body(bind, fn)
        m = re.search(r"StartTable\(([^\n]*)", body)
        if m:
            writer[n] = max(int(v) for v in re.findall(r"\d+", m[1]))
    gaps.update({n: (counts[n], k) for n, k in writer.items() if k > counts[n]})
    new = {n: g for n, g in gaps.items() if KNOWN_GAPS.get(n) != g}
    fact("D1 no layout gap beyond the recorded ones", len(writer) >= 15 and not new,
         f"compared {len(writer)} tables; unverified slots {gaps}; new {new or 'none'}")
    k = bv("slotIndex")
    clean = [n for n in writer if n not in gaps]
    covered = And(*[Implies(And(k >= 0, k < writer[n]), k < counts[n]) for n in clean])
    control = [(f"{n} (FIND 1)", [k >= 0, k < g[1]], k < g[0]) for n, g in sorted(gaps.items())]
    case(f"D2 every written slot of {len(clean)} tables has a layout entry", [], covered,
         control or [("one entry removed", [k >= 0, k < writer[clean[0]]], k < writer[clean[0]] - 1)])


def run_all():
    for part in (bounds, tags, modes, annotation_targets, attributes, runtime_annotations, index_flags, positions,
                 defaults, ordering, layout_coverage):
        try:
            part()
        except Exception as e:                                  # a parse or model error is a failure, not a skip
            fact(f"{part.__name__} raised", False, f"{type(e).__name__}: {e}")
    fact("B1 no unrecorded alias", aliases <= KNOWN_ALIASES, str(sorted(aliases - KNOWN_ALIASES) or "none"))
    return RESULTS


if __name__ == "__main__":
    failed = 0
    for name, ok, detail in run_all():
        failed += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    sys.exit(1 if failed else 0)
