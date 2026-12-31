#!/usr/bin/env python3
"""Bounded and exhaustive checks for cjcj codegen, wasmemit, mangle and lltext.

Tables (Wasm opcodes, type matches, TypeInfo offsets, primitive codes) are parsed
from the cjcj sources. Control flow is ported by hand; pin() fails the run when the
source text a port depends on changes. [FIND] lines report source defects and do not
change the exit status. A failed proof or an unrejected negative control exits 1.
"""
import argparse
import itertools
import json
import os
import random
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []
FINDS = []
SRC = {}
ROOT = ""


def check(ok, msg):
    print(("  [PASS] " if ok else "  [FAIL] ") + msg)
    if not ok:
        FAILS.append(msg)


def control(rejected, msg):
    check(rejected, "negative control rejected: " + msg)


def find(msg):
    FINDS.append(msg)
    print("  [FIND] " + msg)


def src(rel):
    if rel not in SRC:
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            SRC[rel] = fh.read()
    return SRC[rel]


def pin(rel, *needles):
    text = re.sub(r"\s+", " ", src(rel))
    missing = [n for n in needles if re.sub(r"\s+", " ", n) not in text]
    check(not missing, "source matches the port: " + rel + (" missing " + repr(missing) if missing else ""))


def body(rel, name):
    text = src(rel)
    start = re.search(r"func " + name + r"\(", text).start()
    end = re.search(r"\n    }\n|\n}\n", text[start:]).start()
    return text[start:start + end]


def z3_prove(label, build):
    """Repeat a finite-domain result on full-width bitvectors when z3 is available."""
    try:
        import z3
        solver = z3.Solver()
        solver.add(z3.Not(build(z3)))
        result = solver.check()
    except Exception as exc:
        print("  [INFO] z3 unavailable for %s (%s); exact Python result stands" % (label, type(exc).__name__))
        return
    check(result == z3.unsat, "z3 proves " + label)


# ---------------------------------------------------------------- Proof 1
TI = "packages/codegen/src/IRBuilderTypeInfo.cj"
RL = "packages/codegen/src/RuntimeLayout.cj"
CD = "packages/codegen/src/CGCommonDef.cj"


def func_slot(idx, n):
    return 0 if idx + 1 == n else idx + 1


def align_to(v, a):
    return (v + a - 1) // a * a


def natural_layout(fields):
    off, big, offs = 0, 1, []
    for size, align in fields:
        off = align_to(off, align)
        offs.append(off)
        off += size
        big = max(big, align)
    return offs, align_to(off, big)


class Memory:
    """TypeInfo records in byte-addressed memory; reading an unset address faults."""

    def __init__(self, ptr, offs):
        self.ptr, self.offs, self.mem, self.next = ptr, offs, {}, 0x1000

    def alloc(self, size):
        at = self.next
        self.next += size + 64
        return at

    def info(self, type_args=None, sup=0):
        at = self.alloc(128)
        arr = 0
        if type_args is not None:
            arr = self.alloc(self.ptr * len(type_args))
            for i, value in enumerate(type_args):
                self.mem[arr + i * self.ptr] = value
        self.mem[at + self.offs["typeArgs"]] = arr
        self.mem[at + self.offs["superTypeInfo"]] = sup
        return at

    def load(self, addr):
        if addr not in self.mem:
            raise LookupError(hex(addr))
        return self.mem[addr]


def dispatch(m, kind, ti, idx, n, offs, use_super=True, reorder=True):
    if use_super and kind in ("RawArray", "VArray", "CPointer"):
        return m.load(ti + offs["superTypeInfo"])
    args = m.load(ti + offs["typeArgs"])
    slot = func_slot(idx, n) if reorder else idx
    if kind == "Closure":
        inner = m.load(m.load(args) + offs["typeArgs"])
        return m.load(inner + slot * m.ptr)
    if kind == "CFunc":
        return m.load(args + slot * m.ptr)
    return m.load(args + idx * m.ptr)


def build_type(m, kind, n):
    elems = [m.info() for _ in range(n)]
    if kind in ("RawArray", "VArray", "CPointer"):
        return m.info(None, elems[0]), elems
    runtime = [elems[-1]] + elems[:-1]
    if kind == "Closure":
        return m.info([m.info(runtime)]), elems
    return m.info(runtime if kind == "CFunc" else elems), elems


def dispatch_ok(ptr, offs, read_offs, counts, **variant):
    for kind in ("RawArray", "VArray", "CPointer", "Closure", "CFunc", "Generic"):
        for n in ([1] if kind in ("RawArray", "VArray", "CPointer") else counts):
            m = Memory(ptr, offs)
            ti, elems = build_type(m, kind, n)
            for i in range(n):
                try:
                    if dispatch(m, kind, ti, i, n, read_offs, **variant) != elems[i]:
                        return False
                except LookupError:
                    return False
    return True


def proof1():
    print("Proof 1: codegen type-argument dispatch and layout")
    pin(TI, "return if (chirArgIdx + 1 == chirArgNum) { 0 } else { chirArgIdx + 1 }",
        "return derefType.IsRawArray() || derefType.IsVArray() || derefType.IsCPointer()",
        "if (UsesSuperTypeInfoAsElementArg(derefType)) {",
        "let funcTi = irBuilder.GetTypeInfoFromTiArray(typeArgs, 0,",
        "return irBuilder.GetTypeInfoFromTiArray(typeArgs, chirArgIdx,")
    layout = re.search(r"\b(?:class|struct) TypeInfoLayout\b.*?\n}", src(RL), re.S).group(0)
    idx = {k: int(v) for k, v in re.findall(r"let (\w+)Index: Int64 = (\d+)", layout)}
    want = {k: int(v) for k, v in re.findall(r"let (\w+)Offset: UInt64 = (\d+)u64", layout)}
    kinds = dict(re.findall(r"body\[TypeInfoLayout\.(\w+)Index\] = (\w+)", src(CD)))
    order = sorted(idx, key=idx.get)
    check([idx[k] for k in order] == list(range(len(order))) and set(order) <= set(kinds),
          "TypeInfo indices are contiguous and all %d fields have an LLVM type" % len(order))
    width = {"i8Ty": 1, "i16Ty": 2, "i32Ty": 4}
    offs = {}
    for ptr in (8, 4):
        sizes = [width.get(kinds[k], ptr) for k in order]
        placed, _ = natural_layout([(s, s) for s in sizes])
        offs[ptr] = dict(zip(order, placed))
    check(all(offs[8][k] == v for k, v in want.items()) and len(want) >= 17,
          "64-bit natural layout reproduces all %d declared TypeInfo offsets" % len(want))
    print("  [INFO] typeArgs/superTypeInfo offsets: 64-bit %d/%d, 32-bit %d/%d" % (
        offs[8]["typeArgs"], offs[8]["superTypeInfo"], offs[4]["typeArgs"], offs[4]["superTypeInfo"]))
    # typeArgsNum is an i8 field, so n <= 255 covers every representable signature.
    check(kinds["typeArgsNum"] == "i8Ty" and all(
        sorted(func_slot(i, n) for i in range(n)) == list(range(n)) and func_slot(n - 1, n) == 0
        for n in range(1, 256)), "CHIR-to-runtime slot map is a bijection for every n in 1..255")
    z3_prove("the slot map is injective and in bounds on 64-bit values", lambda z: (
        lambda a, b, n, f: z.Implies(z.And(z.ULT(a, n), z.ULT(b, n), a != b),
                                     z.And(z.ULT(f(a, n), n), f(a, n) != f(b, n))))(
        z.BitVec("a", 64), z.BitVec("b", 64), z.BitVec("n", 64),
        lambda i, n: z.If(i + 1 == n, z.BitVecVal(0, 64), i + 1)))
    counts = [1, 2, 3, 8, 255]
    for ptr in (8, 4):
        check(dispatch_ok(ptr, offs[ptr], offs[ptr], counts),
              "dispatch returns the CHIR argument for all six type shapes, %d-bit pointers" % (ptr * 8))
    control(not dispatch_ok(8, offs[8], offs[8], counts, use_super=False), "element read through typeArgs (NULL for arrays)")
    control(not dispatch_ok(8, offs[8], offs[8], counts, reorder=False), "function arguments read without reordering")
    control(not dispatch_ok(4, offs[4], offs[8], counts), "64-bit offsets applied to a 32-bit TypeInfo")
    pin("packages/lltext/src/Layout.cj", "return (value + align - 1) / align * align",
        "offset = AlignTo(offset, Align(ty.elems[i]))")
    ok = all(align_to(v, a) == ((v + a - 1) & ~(a - 1)) and align_to(v, a) % a == 0 and v <= align_to(v, a) < v + a
             for a in (1, 2, 4, 8, 16) for v in range(1 << 16))
    check(ok, "AlignTo equals the mask form and is minimal for every 16-bit offset")
    z3_prove("the mask form aligns 32-bit offsets", lambda z: (
        lambda v, a: z.Implies(z.And(z.Or([a == k for k in (1, 2, 4, 8, 16)]), z.ULT(v, 0xFFFFFF00)),
                               z.And((((v + a - 1) & ~(a - 1)) & (a - 1)) == 0, z.UGE((v + a - 1) & ~(a - 1), v))))(
        z.BitVec("v", 32), z.BitVec("a", 32)))

    def sound(fields, offsets, size):
        ends = [0] + [o + s for o, (s, _) in zip(offsets, fields)]
        return all(o % a == 0 and o >= e for o, (_, a), e in zip(offsets, fields, ends)) and size >= ends[-1]

    total = 0
    good = True
    for ptr in (8, 4):
        for n in range(1, 6):
            for sizes in itertools.product((1, 2, 4, 8, "p"), repeat=n):
                fields = [(ptr, ptr) if s == "p" else (s, s) for s in sizes]
                good = good and sound(fields, *natural_layout(fields))
                total += 1
    check(good, "fields are aligned and disjoint in all %d records of up to 5 fields" % total)
    packed = [(1, 1), (8, 8)]
    control(not sound(packed, [0, 1], 9), "packed offsets used for an aligned record")


# ---------------------------------------------------------------- Proof 2
WB = "packages/wasmemit/src/WasmBinary.cj"
CW = "packages/wasmemit/src/ChirToWasm.cj"
WH = "packages/wasmemit/src/WasmRuntimeHelpers.cj"
# WebAssembly core specification: opcode -> (value type, access bytes, signedness, store?)
SPEC = {0x28: ("I32", 4, "", 0), 0x29: ("I64", 8, "", 0), 0x2A: ("F32", 4, "", 0), 0x2B: ("F64", 8, "", 0),
        0x2C: ("I32", 1, "S", 0), 0x2D: ("I32", 1, "U", 0), 0x2E: ("I32", 2, "S", 0), 0x2F: ("I32", 2, "U", 0),
        0x30: ("I64", 1, "S", 0), 0x31: ("I64", 1, "U", 0), 0x32: ("I64", 2, "S", 0), 0x33: ("I64", 2, "U", 0),
        0x34: ("I64", 4, "S", 0), 0x35: ("I64", 4, "U", 0),
        0x36: ("I32", 4, "", 1), 0x37: ("I64", 8, "", 1), 0x38: ("F32", 4, "", 1), 0x39: ("F64", 8, "", 1),
        0x3A: ("I32", 1, "", 1), 0x3B: ("I32", 2, "", 1), 0x3C: ("I64", 1, "", 1), 0x3D: ("I64", 2, "", 1),
        0x3E: ("I64", 4, "", 1)}
SIGN = {"INT8": "S", "INT16": "S", "UINT8": "U", "UINT16": "U", "BOOLEAN": "U"}


def arms(name):
    table = {}
    pattern = r"case\s+((?:TypeKind\.\w+\s*\|\s*)*TypeKind\.\w+|_)\s*=>\s*([^\n]+)"
    for left, right in re.findall(pattern, body(CW, name)):
        for kind in re.findall(r"TYPE_(\w+)", left) or ["_"]:
            table[kind] = right.strip()
    return lambda k: table.get(k, table["_"])


def proof2():
    print("Proof 2: wasmemit memory operations")
    ops = {n: (int(o, 16), int(a)) for n, o, a in re.findall(
        r"func (\w+)\(offset!: UInt32 = 0u32\): Unit \{ memOp\(0x(\w\w)u8, (\d+)u32, offset\) \}", src(WB))}
    check(len(ops) == src(WB).count("{ memOp("), "parsed all %d memOp wrappers" % len(ops))

    def legal(name, op, align):
        ty, size, sign, store = SPEC[op]
        want = ty.lower() + ("Store" if store else "Load") + ({1: "8", 2: "16"}.get(size, "")) + sign
        return name == want and (1 << align) <= size

    check(all(legal(n, o, a) for n, (o, a) in ops.items()), "every wrapper matches the spec opcode and 2^align <= width")
    check(all((1 << a) == SPEC[o][1] for o, a in ops.values()), "every wrapper declares its natural alignment")
    print("  [INFO] spec opcodes with no wrapper: " + ", ".join(
        "0x%02X" % o for o in sorted(set(SPEC) - {o for o, _ in ops.values()})))
    load, store, val, size = arms("emitLoadScalar"), arms("emitStoreScalar"), arms("wasmValType"), arms("scalarByteSize")
    kinds = sorted(set(re.findall(r"=> TypeKind\.TYPE_(\w+)", body(CW, "wireTypeKind"))))

    def scalar_ok(kind, load_name=None):
        if kind == "FLOAT16":
            # Half values have an f32 SSA carrier and a packed two-byte memory representation.
            return (val(kind) == "WASM_F32" and size(kind) == "2u32"
                    and (load_name or load(kind).split("(")[0]) == "f.i32Load16U"
                    and re.search(r"f\.i32Load16U\(offset: offset\)\s+unpackHalf\(f\)", body(CW, "emitLoadScalar"))
                    and re.search(r"f\.op\(0xBBu8\)\s+packHalf\(f\)\s+f\.i32Store16\(offset: offset\)",
                                  body(CW, "emitStoreScalar")))
        ld = SPEC[ops[load_name or re.match(r"f\.(\w+)", load(kind)).group(1)][0]]
        st = SPEC[ops[re.match(r"f\.(\w+)", store(kind)).group(1)][0]]
        ty = re.match(r"WASM_(\w+)", val(kind)).group(1)
        width = int(re.match(r"(\d+)u32", size(kind)).group(1))
        return (ld[0] == st[0] == ty and ld[1] == st[1] == width and ld[2] == SIGN.get(kind, "")
                and not ld[3] and st[3])

    bad = [k for k in kinds if not scalar_ok(k)]
    check(len(kinds) > 20 and not bad, "load, store, SSA type and storage size agree for all %d type kinds %s" % (len(kinds), bad or ""))
    control(not scalar_ok("FLOAT16", "f.f32Load"), "four-byte load from a packed half")
    control(not scalar_ok("INT64", "i32Load"), "i32.load feeding an i64 SSA value")
    control(not scalar_ok("FLOAT64", "i64Load"), "i64.load feeding an f64 SSA value")
    control(not legal("i32Load", 0x28, 3), "i32.load with align=3 (8 > 4 bytes)")
    helper = re.findall(r"\.(\w+(?:Load|Store)\w*)\(offset: (\d+)u32\)", src(WH) + src(CW))
    multi = [(n, int(o)) for n, o in helper if n in ops and SPEC[ops[n][0]][1] > 1]
    check(bool(multi) and all(o % SPEC[ops[n][0]][1] == 0 for n, o in multi),
          "all %d constant multi-byte offsets are naturally aligned" % len(multi))
    pin(CW, "off = (off + al - 1u32) & (!(al - 1u32))", "return (UInt32(8 + (idx - 1) * 8), ARENA_INVALID_ID)",
        "let sz = 8u32 + 8u32 * maxP", "var off: UInt32 = if (def.kind == 2u8) { 4u32 } else { 0u32 }")
    good, total = True, 0
    for base in (0, 4):
        for n in range(1, 6):
            for sizes in itertools.product((1, 2, 4, 8), repeat=n):
                off = base
                for s in sizes:
                    at = (off + s - 1) & ~(s - 1)
                    good = good and at % s == 0 and at >= off
                    off = at + s
                good = good and (8 if off < 8 else (off + 7) & ~7) >= off
                total += 1
    check(good, "wasm struct/class fields are aligned and in bounds for %d layouts" % total)
    check(all(8 + (i - 1) * 8 + 8 <= max(32, 8 + 8 * m) for m in range(256) for i in range(1, m + 1)),
          "enum payload slots stay inside the allocation for up to 255 payloads")
    fallback = "case _ => return (UInt32(idx * 8), ARENA_INVALID_ID)"
    flat = re.sub(r"\s+", " ", body(CW, "fieldOffsetAndType"))
    if fallback in flat and "TYPE_VARRAY" not in flat and "UInt32(row.auxBits) * fieldStorageSize(elem)" in src(CW):
        print("  [NOTE] VArray elements are stored at fieldStorageSize stride but fieldOffsetAndType indexes them at"
              " 8 bytes; latent, because no VArray constructor or accessor is handled in ChirToWasm.cj")


# ---------------------------------------------------------------- Proof 3
BM = "packages/mangle/src/BaseMangler.cj"
MU = "packages/mangle/src/MangleUtils.cj"
SP = "packages/mangle/src/StdPkg.cj"
B62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def mname(s):
    return "%d%s" % (len(s.encode()), s)


def mnum(n):
    n -= 1
    if n < 0:
        return "_"
    out = "" if n > 0 else "0"
    while n > 0:
        out += B62[n % 62]
        n //= 62
    return out + "_"


def mpkg(name, std):
    org, rest, pos = "", name, name.find("::")
    if pos >= 0:
        org, rest = name[:pos + 1], name[pos + 2:]
    return std[rest] if (not org and rest in std) else mname(org + rest)


def mpkg_buggy_prefix(name, std):
    org, rest, pos = "", name, name.find("::")
    if pos >= 0:
        org, rest = name[:pos + 1], name[pos + 2:]
    return std[rest] if rest in std else mname(org + rest)


def mtype(t, std):
    tag = t[0]
    if tag == "prim":
        return t[1]
    if tag == "ptr":
        return "P" + mtype(t[1], std)
    if tag in ("array", "varray"):
        return ("A" if tag == "array" else "V") + mnum(t[1]) + mtype(t[2], std)
    if tag == "tuple":
        return "T" + mnum(len(t[1])) + "".join(mtype(x, std) for x in t[1]) + "E"
    if tag == "func":
        return "F0" + mtype(t[1], std) + "".join(mtype(x, std) for x in t[2]) + "E"
    return "CN" + mpkg(t[1], std) + mname(t[2]) + ("I" + "".join(mtype(x, std) for x in t[3]) if t[3] else "") + "E"


def msig(sig, std):
    pkg, decl, gen, params = sig
    return ("_CN" + mpkg(pkg, std) + mname(decl) + ("I" + "".join(mtype(t, std) for t in gen) if gen else "")
            + "H" + ("".join(mtype(t, std) for t in params) or "v"))


class Demangler:
    def __init__(self, text, std, prims):
        self.s, self.i, self.prims = text, 0, prims
        self.std = {v: k for k, v in std.items()}

    def eat(self, lit):
        if self.s.startswith(lit, self.i):
            self.i += len(lit)
            return True
        return False

    def name(self):
        j = self.i
        while self.s[j].isdigit():
            j += 1
        n = int(self.s[self.i:j])
        self.i = j + n
        return self.s[j:j + n]

    def pkg(self):
        if self.s[self.i].isdigit():
            return re.sub(r"^([^:]*):(?!:)", r"\1::", self.name())
        self.i += 2
        return self.std[self.s[self.i - 2:self.i]]

    def num(self):
        j = self.s.index("_", self.i)
        digits, self.i = self.s[self.i:j], j + 1
        return sum(B62.index(c) * 62 ** k for k, c in enumerate(digits)) + 1 if digits else 0

    def types(self, stop):
        out = []
        while self.i < len(self.s) and not self.s.startswith(stop, self.i):
            out.append(self.type())
        return tuple(out)

    def type(self):
        for p in self.prims:
            if self.eat(p):
                return ("prim", p)
        if self.eat("P"):
            return ("ptr", self.type())
        if self.eat("A"):
            return ("array", self.num(), self.type())
        if self.eat("V"):
            return ("varray", self.num(), self.type())
        if self.eat("T"):
            self.num()
            out = ("tuple", self.types("E"))
        elif self.eat("F0"):
            ret = self.type()
            out = ("func", ret, self.types("E"))
        elif self.eat("CN"):
            pkg, name = self.pkg(), self.name()
            out = ("class", pkg, name, self.types("E") if self.eat("I") else ())
        else:
            raise ValueError(self.s[self.i:])
        if not self.eat("E"):
            raise ValueError("missing E")
        return out

    def sig(self):
        self.eat("_CN")
        pkg, name = self.pkg(), self.name()
        gen = self.types("H") if self.eat("I") else ()
        if not self.eat("H"):
            raise ValueError("missing H")
        return (pkg, name, gen, () if self.s[self.i:] == "v" else self.types("\0"))


def fnv32(name):
    h = 2166136261
    for c in name.encode():
        h = ((h ^ c) * 16777619) & 0xFFFFFFFF
    return h


def fnv64(name):
    h = 14695981039346656037
    for c in name.encode():
        h = ((h ^ c) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return h


def proof3():
    print("Proof 3: mangling")
    pin(MU, 'return "${str.size}${str}"', "return base62 + MANGLE_WILDCARD_PREFIX", "var num = parsed - 1")
    pin(BM, "orgName = packageName[0..pos + 1]",
        "if (orgName.isEmpty()) {",
        "if (let Some(shortName) <- StdPackageMangle(newPkgName)) { return shortName }",
        "return MangleName(orgName + newPkgName)", "newMangled += MangleName(name)",
        "MANGLE_TUPLE_PREFIX + DecimalToManglingNumber(", "hash = (hash ^ UInt64(ch)) * 1099511628211u64")
    std = dict(re.findall(r'case "(std\.[\w.]+)" => "(\w\w)"', src(SP)))
    prims = re.findall(r'case TypeKind\.TYPE_\w+ => "(\w+)"', body(MU, "PrimitiveTypeMangle"))
    check(len(std) > 20 and len(set(std.values())) == len(std), "all %d std package codes are distinct" % len(std))
    check(len(prims) >= 17 and not any(a != b and b.startswith(a) for a in prims for b in prims)
          and not any(p[0] in "PAVTFCNRGHIEYk0123456789" for p in prims), "the %d primitive codes are prefix-free" % len(prims))
    numbers = [mnum(n) for n in range(20000)]
    check(len(set(numbers)) == len(numbers), "DecimalToManglingNumber is injective on 0..19999")
    long_name = "a123456789_"
    names = ["a", "_", "a1", "a_", "_1", "__", "a11", long_name, "\u53d8\u91cf"]
    pkgs = ["p", "p1", "a", "std.core", "std.io", "acme::p"]
    i64, flag = ("prim", "l"), ("prim", "b")
    pool = [i64, flag, ("prim", "Dh"), ("array", 1, i64), ("varray", 12, i64), ("ptr", flag), ("tuple", (i64, flag)),
            ("func", i64, (flag,)), ("class", "p", "a1", ()), ("class", "p1", "a", ()), ("class", "p", "a", (i64, flag))]
    nested = pool + [("tuple", (x, y)) for x in pool for y in pool] + [("array", 2, x) for x in pool] + [
        ("class", "std.core", "a", (x, y)) for x in pool for y in pool]
    codes = sorted(mtype(t, std) for t in dict.fromkeys(nested))
    check(len(set(codes)) == len(codes) and not any(b.startswith(a) for a, b in zip(codes, codes[1:])),
          "type encodings are distinct and prefix-free for %d nested types" % len(codes))
    lists = [()] + [(t,) for t in pool] + list(itertools.product(pool[:7], repeat=2))
    seen, bad, total, charset = {}, None, 0, set()
    ordered = sorted(prims, key=len, reverse=True)
    for sig in itertools.product(pkgs, names, lists, lists):
        text = msig(sig, std)
        total += 1
        if text in seen:
            bad = (seen[text], sig)
            break
        seen[text] = sig
        # Lengths count bytes, so decode a one-character-per-byte view of the symbol.
        decoded = Demangler(text.encode().decode("latin-1"), std, ordered).sig()
        if (decoded[0], decoded[1].encode("latin-1").decode(), *decoded[2:]) != sig:
            bad = ("roundtrip", sig, text)
            break
        charset.update(text)
    check(bad is None, "%d signatures: no collision and every symbol decodes back %s" % (total, bad or ""))
    check("\0" not in charset and "@" not in charset and all(t.encode().decode() == t for t in list(seen)[:1000]),
          "symbols have no NUL (ELF, Mach-O, COFF) or '@' (ELF versions) and are valid UTF-8 (Wasm)")

    def flat(sig):
        return "_CN" + sig[0] + sig[1]
    control(flat(("ab", "c")) == flat(("a", "bc")) and msig(("ab", "c", (), ()), std) != msig(("a", "bc", (), ()), std),
            "unprefixed concatenation, (ab,c) and (a,bc) collide")
    tail = "x" * 18
    control(mname("1b") + mname(tail) == mname("b" + mname(tail)), "names that start with a digit (identifiers cannot)")
    print("  [INFO] out of scope: CJMangledCompression, local indices and generic-parameter codes")
    left, right = mpkg("std.core", std), mpkg("acme::std.core", std)
    check(left != right, "org-qualified std package 'acme::std.core' (%s) does not collide with 'std.core' (%s)" % (right, left))
    control(mpkg_buggy_prefix("std.core", std) == mpkg_buggy_prefix("acme::std.core", std),
            "pre-fix MangleFullPackageName collided 'std.core' and 'acme::std.core'")
    check(fnv64("module_dsvremkf.cj") != fnv64("module_ugctxykg.cj"),
          "64-bit FNV-1a separates 32-bit FNV-1a colliders module_dsvremkf.cj and module_ugctxykg.cj")
    control(fnv32("module_dsvremkf.cj") == fnv32("module_ugctxykg.cj"),
            "pre-fix 32-bit FNV-1a collided module_dsvremkf.cj and module_ugctxykg.cj")


# ---------------------------------------------------------------- Proof 4
LP = "packages/lltext/src/Printer.cj"


def special(b):
    return b < 32 or b > 126 or b in (0x22, 0x5C)


def escape(data):
    return "".join("\\%02X" % b if special(b) else chr(b) for b in data)


def quote_name(data):
    ok = b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-$._"
    plain = len(data) > 0 and not 48 <= data[0] <= 57 and all(b in ok for b in data)
    return data.decode() if plain else '"' + escape(data) + '"'


def unescape(text):
    """LLVM lexer rule: \\\\ is a backslash, \\ plus two hex digits is one byte."""
    raw, out, i = text.encode(), bytearray(), 0
    while i < len(raw):
        if raw[i] == 0x5C and raw[i + 1:i + 2] == b"\\":
            out.append(0x5C)
            i += 2
        elif raw[i] == 0x5C and re.fullmatch(rb"[0-9A-Fa-f]{2}", raw[i + 1:i + 3]):
            out.append(int(raw[i + 1:i + 3], 16))
            i += 3
        else:
            out.append(raw[i])
            i += 1
    return bytes(out)


def literal_ok(data, enc):
    text = enc(data)
    return '"' not in text and text.isascii() and text.isprintable() and unescape(text) == data


def name_ok(data):
    text = quote_name(data)
    if text.startswith('"'):
        return literal_ok(data, lambda _: text[1:-1])
    return re.fullmatch(r"[-a-zA-Z$._][-a-zA-Z$._0-9]*", text) is not None and text.encode() == data


def proof4():
    print("Proof 4: lltext escaping")
    pin(LP, "if (b < 32 || b > 126 || b == b'\"' || b == b'\\\\') { sb.append(\"\\\\\") AppendHex(sb, UInt64(b), 2)",
        'private const HEX: String = "0123456789ABCDEF"',
        "var plain = name.size > 0 && !(name[0] >= b'0' && name[0] <= b'9')",
        'return if (plain) { name } else { "\\"" + Escape(name.toArray()) + "\\"" }')
    small = [bytes(t) for n in (0, 1, 2) for t in itertools.product(range(256), repeat=n)]
    check(all(literal_ok(d, escape) for d in small), "literals round-trip for all %d strings of up to 2 bytes" % len(small))
    check(all(name_ok(d) for d in small if d), "names are valid and round-trip for all 1- and 2-byte strings")
    hard = [bytes(t) for t in itertools.product(b'"\\0Aa$- \x00\x1f\x7f\xc3\xff', repeat=4)]
    check(all(literal_ok(d, escape) and name_ok(d) for d in hard), "4-byte strings over 13 critical bytes round-trip (%d)" % len(hard))
    points = [c for c in range(0x110000) if not 0xD800 <= c <= 0xDFFF and (c < 0x3000 or c % 97 == 0 or c > 0x10FF00)]
    check(all(literal_ok(chr(c).encode(), escape) for c in points), "UTF-8 round-trips for %d code points of 1 to 4 bytes" % len(points))

    def no_escape(data):
        return data.decode("latin-1")

    def no_backslash(data):
        return "".join(chr(b) if b == 0x5C else escape(bytes([b])) for b in data)
    control(not literal_ok(b'a"b', no_escape), "raw quote ends the literal early")
    control(not literal_ok(b"\\41", no_backslash), "unescaped backslash turns 3 bytes into 1")
    tool = shutil.which("llvm-as")
    if not tool:
        print("  [INFO] llvm-as not found; LLVM cross-check skipped")
        return
    every = bytes(range(256))
    lines = ['@s = constant [256 x i8] c"%s"' % escape(every)]
    lines += ["@%s = global i8 0" % quote_name(b"n" + bytes([b]) + b"41") for b in range(1, 256)]
    lines += ["@%s = global i8 0" % quote_name(bytes([b])) for b in range(1, 256) if b not in b"s"]
    run = subprocess.run([tool, "-o", os.devnull, "-"], input="\n".join(lines).encode(), stderr=subprocess.PIPE)
    check(run.returncode == 0, "llvm-as accepts a 256-byte literal and %d names %s" % (len(lines) - 1, run.stderr.decode()[:200]))
    bad = subprocess.run([tool, "-o", os.devnull, "-"], input=b'@s = constant [3 x i8] c"\\41"', stderr=subprocess.PIPE)
    control(bad.returncode != 0, "llvm-as rejects the length change caused by an unescaped backslash")
    for case in ("codegen_typearg_dispatch.ll", "wasm32_ptr_trunc_zext.ll"):
        path = os.path.join(HERE, case)
        text = open(path, encoding="utf-8").read()
        run = subprocess.run([tool, "-o", os.devnull, path], stderr=subprocess.PIPE)
        check(run.returncode == 0 and "@src(" in text and "@tgt(" in text, "llvm-as accepts " + case)


def check_anchors():
    print("Anchors")
    with open(os.path.join(HERE, "anchors.json"), encoding="utf-8") as fh:
        anchors = json.load(fh)["anchors"]
    missing = [(a["file"], s) for a in anchors for s in a["symbols"] if s not in src(a["file"])]
    packages = {a["file"].split("/")[1] for a in anchors}
    check(not missing, "%d anchors resolve %s" % (len(anchors), missing or ""))
    check({"codegen", "wasmemit", "mangle", "lltext"} <= packages, "all four packages are anchored")


def main():
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cjcj", default="/tmp/wt_cjcj_integrated", metavar="DIR")
    ROOT = parser.parse_args().cjcj
    for step in (check_anchors, proof1, proof2, proof3, proof4):
        try:
            step()
        except Exception as exc:
            check(False, "%s raised %s: %s" % (step.__name__, type(exc).__name__, exc))
    print("RESULT: %s, %d failed check(s), %d finding(s)" % ("FAIL" if FAILS else "PASS", len(FAILS), len(FINDS)))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
