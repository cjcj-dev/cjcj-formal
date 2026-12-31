"""wasm32 address arithmetic, pointer trunc/zext, offsets and memop widths (wasmemit + rt_wasm)."""
import re

import z3
from z3 import (And, BitVec, BitVecVal, Extract, If, Implies, LShR, Not, Or, SignExt, UDiv, UGE, UGT,
                ULE, ULT, ZeroExt)

CHIR = "packages/wasmemit/src/ChirToWasm.cj"
BINARY = "packages/wasmemit/src/WasmBinary.cj"
HEAP = "packages/rt_wasm/wasm_heap.cj"
JSPI = "packages/rt_wasm/wasm_eh_reactor_jspi.cj"


def z64(x):
    return ZeroExt(64 - x.size(), x)


def c32(v):
    return BitVecVal(v, 32)


def c64(v):
    return BitVecVal(v, 64)


def match_arms(text, func):
    """TypeKind -> right-hand side of the arm, for one `private func` made of a single match."""
    start = text.index(f"private func {func}(")
    end = text.index("\n    }\n", start)
    arms, default = {}, None
    for lhs, rhs in re.findall(r"case (.+?) => (.+)", text[start:end]):
        if lhs == "_":
            default = rhs.strip()
        for kind in re.findall(r"TypeKind\.(\w+)", lhs):
            arms[kind] = rhs.strip()
    return arms, default


def memop(rhs):
    m = re.match(r"f\.([if])(32|64)(Load|Store)(8|16)?[SU]?\(", rhs)
    return f"WASM_{m[1].upper()}{m[2]}", int(m[4] or m[2]) // 8


def alloc(suite):
    size, ptr = BitVec("size", 32), BitVec("ptr", 32)
    up = (size + 7) & ~c32(7)
    aligned = If(ULT(up, 8), c32(8), up)
    size_ok = Not(UGT(size, c32(0xFFFFFFF8)))
    room = Not(UGT(aligned, c32(0xFFFFFFFF) - ptr))
    end = ptr + aligned
    pages = LShR(end, 16) + If((end & 0xFFFF) != 0, c32(1), c32(0))
    suite.prove("alloc: rounded size covers the request and stays 8-aligned", [size_ok],
                And(UGE(aligned, size), aligned & 7 == 0))
    suite.control("alloc: without the size guard rounding wraps to 8", [], UGE(aligned, size))
    suite.prove("alloc: ptr+aligned cannot wrap 2^32", [size_ok, room], z64(end) == z64(ptr) + z64(aligned))
    suite.control("alloc: without the room guard the bump pointer wraps", [size_ok], UGE(end, ptr))
    suite.prove("alloc: requested pages cover the new end", [size_ok, room], UGE(z64(pages) << 16, z64(end)))
    suite.control("alloc: floor page count would undershoot", [size_ok, room], UGE(z64(LShR(end, 16)) << 16, z64(end)))


def arrays(suite):
    n, i, arr = BitVec("len", 64), BitVec("idx", 64), BitVec("arr", 32)
    for elem in (1, 2, 4, 8):
        total = n * elem + 8
        guards = [ULE(n, c64(0xFFFFFFFF)), ULE(total, c64(0xFFFFFFF8))]
        placed = [ULE(z64(arr) + total, c64(1 << 32))]
        addr = arr + 8 + Extract(31, 0, i) * elem
        exact = And(z64(addr) == z64(arr) + 8 + i * elem, ULE(z64(addr) + elem, z64(arr) + total))
        suite.prove(f"raw array elem={elem}: wrapped i32 total equals the 64-bit total", guards,
                    z64(Extract(31, 0, total)) == total)
        suite.control(f"raw array elem={elem}: without guards the i32 total truncates", [],
                      z64(Extract(31, 0, total)) == total)
        suite.prove(f"raw array elem={elem}: idx <u len keeps the access inside the object",
                    [*guards, *placed, ULT(i, n)], exact)
        suite.control(f"raw array elem={elem}: signed bound check admits idx=-1", [*guards, *placed, i < n], exact)

    start, length, raw = BitVec("start", 64), BitVec("slice_len", 64), BitVec("raw_len", 64)
    window = [ULE(raw, c64(0x1FFFFFFE)), ULE(start, raw), ULE(length, raw - start),
              ULE(z64(arr) + 8 + raw * 8, c64(1 << 32))]
    where = arr + 8 + Extract(31, 0, start + i) * 8
    inside = And(z64(where) == z64(arr) + 8 + (start + i) * 8, ULT(start + i, raw))
    suite.prove("Array<T> slice: start+idx stays inside the raw array", [*window, ULT(i, length)], inside)
    suite.control("Array<T> slice: bounding the wrapped i32 index is not enough",
                  [*window, ULT(Extract(31, 0, i), Extract(31, 0, length))], inside)


def pointers(suite):
    p, w = BitVec("p", 32), BitVec("w", 64)
    suite.prove("ptrtoint/inttoptr: trunc(zext p) == p", [], Extract(31, 0, ZeroExt(32, p)) == p)
    suite.prove("zext preserves unsigned pointer order", [ULT(p, BitVec("q", 32))],
                ULT(ZeroExt(32, p), ZeroExt(32, BitVec("q", 32))))
    suite.control("a signed compare breaks pointer order", [ULT(p, BitVec("q", 32))], p < BitVec("q", 32))
    suite.control("sext of a pointer above 2 GiB is not its address", [], SignExt(32, p) == ZeroExt(32, p))
    suite.prove("i64 -> i32 pointer truncation is exact when the high word is 0", [LShR(w, 32) == 0],
                ZeroExt(32, Extract(31, 0, w)) == w)
    suite.control("i64 -> i32 truncation loses a non-zero high word", [], ZeroExt(32, Extract(31, 0, w)) == w)


def memops(suite, chir):
    loads, load_default = match_arms(chir, "emitLoadScalar")
    stores, store_default = match_arms(chir, "emitStoreScalar")
    sizes, size_default = match_arms(chir, "scalarByteSize")
    values, value_default = match_arms(chir, "wasmValType")
    kinds = sorted({*loads, *stores, *sizes, *values, "POINTER_LIKE"})
    bad = []
    for kind in kinds:
        size = int(sizes.get(kind, size_default)[:-3])
        local = values.get(kind, value_default)
        if kind == "TYPE_FLOAT16":
            # binary16 bits in memory, widened to an f32 local by unpackHalf / packHalf.
            half = r"case TypeKind.TYPE_FLOAT16 =>\s+"
            if (size, local) != (2, "WASM_F32") or not (
                    re.search(half + r"f\.i32Load16U\(offset: offset\)\s+unpackHalf\(f\)", chir) and
                    re.search(half + r"f\.op\(0xBBu8\)\s+packHalf\(f\)\s+f\.i32Store16\(offset: offset\)", chir)):
                bad.append(kind)
            continue
        for table, default in ((loads, load_default), (stores, store_default)):
            if memop(table.get(kind, default)) != (local, size):
                bad.append(kind)
    suite.bounded(f"emitLoad/StoreScalar match storage width and local type for {len(kinds)} kinds", not bad, str(bad))
    suite.reject("an i64 memop for a pointer-like kind is detected",
                 memop("f.i64Load(offset: offset)") != (value_default, int(size_default[:-3])))

    mem = z3.Array("mem", z3.BitVecSort(32), z3.BitVecSort(8))
    a, v = BitVec("a", 32), BitVec("v", 64)

    def store(width):
        m = mem
        for k in range(width):
            m = z3.Store(m, a + k, Extract(8 * k + 7, 8 * k, v))
        return m
    next_field = z3.And(*[z3.Select(store(4), a + 4 + k) == z3.Select(mem, a + 4 + k) for k in range(4)])
    clobbered = z3.And(*[z3.Select(store(8), a + 4 + k) == z3.Select(mem, a + 4 + k) for k in range(4)])
    suite.prove("i32.store of a pointer field leaves the next field intact", [], next_field)
    suite.control("i64.store of a pointer field clobbers the next field", [], clobbered)

    loaded = z3.Concat(*[z3.Select(store(4), a + k) for k in reversed(range(4))])
    wide = z3.Concat(*[z3.Select(store(4), a + k) for k in reversed(range(8))])
    suite.prove("i32.load reads back the stored pointer", [], loaded == Extract(31, 0, v))
    suite.control("i64.load of a 4-byte pointer slot reads neighbouring bytes", [LShR(v, 32) == 0], wide == v)


def layout(suite):
    off = BitVec("off", 32)
    for al in (2, 4, 8):
        nxt = (off + al - 1) & ~c32(al - 1)
        hyp = [ULE(off, 1 << 24)]
        suite.prove(f"fieldOffset align={al}: aligned, monotone, padding < align", hyp,
                    And(nxt & (al - 1) == 0, UGE(nxt, off), ULT(nxt - off, al)))
        suite.control(f"fieldOffset align={al}: rounding down overlaps the previous field", hyp,
                      UGE(off & ~c32(al - 1), off))


def signed_bounds(suite, binary):
    pages = int(re.search(r"maxPages: UInt32 = (\d+)u32", binary)[1])
    n, i = BitVec("n", 32), BitVec("i", 32)
    same = (i >= n) == UGE(i, n)
    suite.prove(f"signed loop bounds agree with unsigned ones at maxPages={pages}",
                [ULE(z64(n), c64(pages << 16)), ULE(i, n)], same)
    suite.control("signed loop bounds break at 65536 pages", [ULE(z64(n), c64(65536 << 16)), ULE(i, n)], same)


def size_classes(suite, heap):
    rows = re.findall(r"p_classBytes\(\)\.write\((\d+), (\d+)u16\);\s*p_classDivMagic\(\)\.write\(\1, (\d+)u32\)", heap)
    table = [(int(b), int(m)) for _, b, m in rows]

    def exact(b, m, block=4096):
        return all((o * m) >> 24 == o // b and o * m < 1 << 32 for o in range(block))
    suite.bounded(f"kClassDivMagic is exact for all block offsets in {len(table)} classes",
                  len(table) == 29 and all(exact(b, m) for b, m in table))
    suite.reject("an off-by-one magic is detected", not exact(24, 699050))


def fiber_stack(suite, jspi):
    guard = int(re.search(r"JSPI_GUARD_BYTES: UInt32 = (\d+)u32", jspi)[1])
    stack = 1 << int(re.search(r"JSPI_STACK_BYTES: UInt32 = 1u32 << (\d+)u32", jspi)[1])
    slab, sp = BitVec("slab", 32), BitVec("sp", 32)
    fiber = slab + guard + stack
    total = guard + stack + 16 + 76
    placed = [slab & 15 == 0, slab != 0, ULE(z64(slab) + total, c64(1 << 32))]
    low, high = UGE(sp, fiber - (guard + stack) + guard), ULE(sp, fiber)
    inside = And(UGE(sp, slab + guard), ULE(sp, slab + guard + stack), UGT(sp, slab))
    suite.prove("checkFiberStack admits only this slab's stack, above the canary", [*placed, low, high], inside)
    suite.control("checkFiberStack without its lower bound admits the guard page", [*placed, high], inside)
    aligned = And(fiber & 15 == 0, UGT(fiber, slab))
    suite.prove("fiber address is a 16-aligned initial SP", placed, aligned)
    suite.control("an unaligned slab gives an unaligned initial SP", placed[1:], aligned)


def boxes(suite, chir):
    mem = z3.Array("heap32", z3.BitVecSort(32), z3.BitVecSort(32))
    box, agg = BitVec("box", 32), BitVec("agg", 32)
    after = z3.Store(mem, box + 8, agg)
    hyp = [box & 7 == 0, agg & 7 == 0, ULT(box, 1 << 26), ULT(agg, 1 << 26), Or(UGE(agg, box + 16), ULE(agg + 8, box))]
    suite.prove("UNBOX_TO_VALUE returns the boxed aggregate pointer", hyp, z3.Select(after, box + 8) == agg)
    suite.control("reading the box header instead of its payload is not the aggregate", hyp,
                  z3.Select(after, box) == agg)
    arm = chir[chir.index("case ExprKind.UNBOX_TO_REF =>"):][:260]
    s, _ = suite._solve([*hyp, box + 8 != agg])
    suite.fence("UNBOX_TO_REF returns the slot address, not the aggregate address",
                s == z3.sat and "i32Const(8); f.op(0x6Au8)" in arm and "i32Load" not in arm,
                f"{CHIR}:1468 UNBOX_TO_REF yields box+8, but BOX (1452-1459) stores an aggregate's *pointer* there; "
                "a Ref<struct> consumer then treats the pointer word as the struct bytes")


def run(suite, cjcj, rt):
    chir = (cjcj / CHIR).read_text()
    alloc(suite)
    arrays(suite)
    pointers(suite)
    memops(suite, chir)
    layout(suite)
    signed_bounds(suite, (cjcj / BINARY).read_text())
    size_classes(suite, (rt / HEAP).read_text())
    fiber_stack(suite, (rt / JSPI).read_text())
    boxes(suite, chir)
