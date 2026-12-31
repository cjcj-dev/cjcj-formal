"""Heap growth, wasm32 layout, wasm encoding, and the browser compiler protocol."""
from rest import *
from rest import e as _e
H = lambda n: rt("wasm_heap", n)
a, base, blk, mb, old, pg, size = BitVecs("addr base block min_blocks old_pages pages size", 32)
ret = lambda t, e: ev(re.sub(r"c\.read\(0\)\.base", "base", re.search(r"return (.*?)(?: \}|$)", t, re.M)[1]), e).b
he = {"a": u(a), "base": u(base), "b": u(blk)}
for n, sh in (("granuleOf", 3), ("blockOf", 12)):
    prove(H(n), "heap_" + n.lower(), f"{n} is floor((a - base) / {1 << sh})", lambda t, sh=sh: And(UGE(a, base), Or(UGT(ret(t, he) << sh, a - base), UGE(a - base - (ret(t, he) << sh), 1 << sh))), (">>", "<<"))
prove(H("blockAddr"), "heap_block_roundtrip", "blockOf inverts blockAddr for every block below 4 GiB", lambda t: And(ULT(blk, 1 << 20), ULE(base, 0xFFFFFFFF - (blk << 12)), ret(H("blockOf").t, {"a": u(ret(t, he)), "base": u(base)}) != blk), ("(b << CJW_BLOCK_SHIFT)", "(b << CJW_GRANULE_SHIFT)"))
prove(H("findChunk"), "heap_page_dir_index", "every 32-bit address indexes one of 65536 page directory entries", lambda t: UGE(ev(args(t, "Int64")[0], he).b, 65536), ("a >> 16", "a >> 15"))
bi6 = lambda t: ev(re.search(r"\(i & \d+u32\)", t)[0], {"i": u(i)}).b
prove(H("testBit"), "heap_bitmap_index", "word and bit index decompose the granule number exactly", lambda t: Or(ev(args(t, "Int64")[0], {"i": u(i)}).b * 64 + bi6(t) != i, UGE(bi6(t), 64)), ("63u32", "31u32"))
NC = H("newChunk")
def nc(t):
    x = ev(after(t, r"var bytes = "), {"minBlocks": u(mb)}); x = ite(ev(cond(t, "CJW_CHUNK_BYTES"), {"bytes": x}), ev(re.search(r"\{ bytes = (\w+) \}", t)[1]), x)
    p = ev(rhs(t, "pages"), {"bytes": x}); return p.b, ev(rhs(t, "n"), {"pages": p}).b
dn = (UGE(mb, 1), ULE(mb, 0x80001))
prove(NC, "heap_grow_covers_request", "the grown pages cover the requested blocks for every admissible request", lambda t: Or(ULT(nc(t)[1], mb), ULT(ZeroExt(32, nc(t)[0]) << 16, ZeroExt(32, mb) << 12)), (" + CJW_WASM_PAGE - 1u32", ""), dn)
prove(NC, "heap_grow_minimum_chunk", "each growth is at least 1 MiB", lambda t: ULT(nc(t)[0], 16), ("bytes < CJW_CHUNK_BYTES", "bytes > CJW_CHUNK_BYTES"), dn)
prove(NC, "heap_blocks_match_pages", "the block count equals 64 KiB pages divided into 4 KiB blocks", lambda t: ZeroExt(32, nc(t)[1]) << 12 != ZeroExt(32, nc(t)[0]) << 16, ("pages << 4", "pages << 3"), dn)
def b(t): return And(ULE(old, 65536), ULE(pg, 65536 - old), pg != 0, bv(ev(after(t, r"g_heapMaxAddr = "), {"old": u(old), "pages": u(pg)}), 64) != (ZeroExt(32, old) + ZeroExt(32, pg)) << 16)
prove(NC, "heap_end_no_4gib_wrap", "the heap end is exact at 4 GiB, where a 32-bit product wraps to zero", b, ("UInt64(old + pages) * UInt64(CJW_WASM_PAGE)", "UInt64((old + pages) * CJW_WASM_PAGE)"))
prove(NC, "heap_grow_failure_checked", "memory.grow's -1 is the only rejected result", lambda t: ev(cond(t, "old =="), {"old": u(old)}) != (old == BitVecVal(-1, 32)), ("0xFFFFFFFFu32", "0x7FFFFFFFu32"))
SC, AF, SLW, HA = H("sizeClassOf"), H("allocFast"), H("allocSlow"), H("cjw_heap_alloc")
ci = lambda t, un: ev(args(t, "Int64")[0], {"unit": u(un)}).b
fi = lambda t: ev(args(t, "Int64")[0], {"size": u(size)}).b
prove(SC, "heap_class_index", "the class table index rounds up to granules and stays within 257 entries", lambda t: And(ev(cond(t, "unit"), {"unit": u(size)}), Or(UGT(ci(t, size), 256), ULT(ci(t, size) << 3, size), UGE((ci(t, size) << 3) - size, 8))), ("unit + CJW_GRANULE - 1u32", "unit + CJW_GRANULE"))
prove(AF, "heap_fast_slow_agree", "fast and slow allocation choose the same class for size + 1", lambda t: And(ULT(size, 2048), fi(t) != ci(SC.t, size + 1)), ("size + CJW_GRANULE", "size + CJW_GRANULE + CJW_GRANULE"))
prove(AF, "heap_fast_index_bound", "the fast path never reads past class table entry 256", lambda t: And(Not(ev(cond(t, "size >"), {"size": u(size), "remain": u(left)})), UGT(fi(t), 256)), ("size >= CJW_SMALL_MAX", "size > CJW_SMALL_MAX + CJW_GRANULE"))
sl = lambda t: ev(re.search(r"\(size \+ CJW_BLOCK_BYTES[^)]*\) >> \w+", t)[0], {"size": u(size)}).b
lim = lambda t: ev(cond(t, "size > 0x"), {"size": u(size)})
prove(SLW, "heap_large_covers_sentinel", "a large run holds the object plus one conservative-pointer byte", lambda t: And(ULE(size, 0x80000000), ULE(ZeroExt(32, sl(t)) << 12, ZeroExt(32, size))), ("size + CJW_BLOCK_BYTES", "size + CJW_BLOCK_BYTES - 1u32"))
prove(HA, "heap_limit_prevents_wrap", "accepted sizes cannot wrap when rounded to blocks", lambda t: And(Not(lim(t)), ULE(ZeroExt(32, sl(SLW.t)) << 12, ZeroExt(32, size))), ("0x80000000u32", "0xFFFFFFFEu32"))
prove(HA, "heap_zero_size", "a zero byte request still consumes one granule", lambda t: ite(ev(cond(t, "size == "), {"size": u(size)}), ev(re.search(r"\{ size = (\w+) \}", t)[1]), u(size)).b == 0, ("size == 0u32", "size == 1u32"))
prove(H("cjw_alloc"), "heap_alignment_guard", "alignments above the 8 byte granule are rejected", lambda t: And(Not(ev(cond(t, "align"), {"align": u(size)})), UGT(size, 8)), ("align > CJW_GRANULE", "align > CJW_BLOCK_BYTES"))
NA = H("newArrayOf"); cnt = BitVec("count", 64); el = BitVec("elem7", 7)
def na(t):
    x = {"count64": u(cnt), "elemBytes": u(ZeroExt(25, el))}; x["maxPayload"] = ev(rhs(t, "maxPayload"), x); x["payloadBytes"] = ev(after(t, r"\npayloadBytes = "), x)
    return Not(ev(cond(t, "maxPayload"), x)), x["payloadBytes"].b
prove(NA, "array_size_no_wrap", "an accepted array (element 1..127 bytes) has an exact payload below 2 GiB", lambda t: And(na(t)[0], el != 0, Or(UGT(na(t)[1] + 16, 0x7FFFFFFF), UGT(cnt, 0x7FFFFFFF))), ("count64 > maxPayload || ", ""), (cnt >= 0,))
prove(NA, "array_size_within_heap_limit", "every accepted byte-array size is admissible to cjw_heap_alloc", lambda t: And(na(t)[0], el == 1, substitute(lim(HA.t), (size, Extract(31, 0, na(t)[1]) + 16))), ("0x7FFFFFFFu64", "0xFFFFFFFFu64"), (cnt >= 0,))
MG = rt("wasm_atomics", "cjw_selfhost_memory_grow")
prove(MG, "grow_sbrk_nonnegative", "the byte increment passed to sbrk is exact and nonnegative as intptr_t", lambda t: And(Not(ev(cond(t, "pages >="), {"pages": u(pg)})), Or(pg << 16 < 0, LShR(pg << 16, 16) != pg)), ("0x8000u32", "0x8001u32"))
CB = rt("wasm_wasip3", "cabi_realloc"); al = BitVec("align", 32); ce = {"align": u(al), "newSize": u(size), "oldSize": u(old)}
def cb(t): x = dict(ce); x["unit"] = ev(rhs(t, "unit"), x); return x
rnd = lambda t: ev(re.search(r"\(newSize \+ unit - 1u32\) & \(!\(unit - \d+u32\)\)", t)[0], cb(t)).b
pow2 = Or([al == 1 << q for q in range(32)])
prove(CB, "realloc_align_power_of_two", "exactly the powers of two are accepted as canonical ABI alignments", lambda t: ev(cond(t, "align"), ce) == pow2, ("align == 0u32 || ", ""))
prove(CB, "realloc_rounding_no_wrap", "the rounded size is aligned, large enough and did not wrap", lambda t: And(Not(ev(cond(t, "newSize >"), cb(t))), Or(ULT(rnd(t), size), rnd(t) & (al - 1) != 0)), ("0xFFFFFFFFu32 - (unit - 1u32)", "0xFFFFFFFFu32"), (pow2,))
prove(CB, "realloc_minimum_unit", "allocation units are at least four bytes and never below the alignment", lambda t: Or(ULT(cb(t)["unit"].b, 4), ULT(cb(t)["unit"].b, al)), ("align < 4u32", "align > 4u32"), (pow2,))
# ---- lltext layout for wasm32 ----
L = lambda n: cj("lltext/src/Layout", n); val, dig = Ints("value digit")
prove(L("StoreSize"), "layout_store_size", "store size is the ceiling of bits / 8", lambda t: (lambda r: Or(r * 8 < val, r * 8 >= val + 8))(ev(after(t, r"return "), {"SizeBits": lambda *_: val, "ty": 0})), ("+ 7", "+ 8"), (val >= 0,))
AT = L("AlignTo"); at = lambda t, v, n: ev(after(t, r"return "), {"value": v, "align": n})
prove(AT, "layout_align_multiple", "AlignTo returns a multiple of every wasm32 alignment", lambda t: Or([at(t, val, n) % n != 0 for n in (1, 2, 4, 8, 16)]), ("/ align * align", "/ align * align + 1"), (val >= 0,))
prove(AT, "layout_align_minimal", "AlignTo never lowers an offset and adds less than one alignment", lambda t: Or([Or(at(t, val, n) < val, at(t, val, n) >= val + n) for n in (1, 2, 4, 8, 16)]), ("+ align - 1", "+ align"), (val >= 0,))
prove(L("ParseNumber"), "layout_parse_digit", "each datalayout digit extends the number in base ten", lambda t: ev(after(t, r"value = (?=value)").replace("UInt64(b - b'0')", "digit"), {"value": val, "digit": dig, "$int": 1}) != 10 * val + dig, ("* 10", "* 8"), (val >= 0, dig >= 0, dig < 10))
w, bi, be = Ints("width bits best")
prove(L("IntAlign"), "layout_int_align_narrowest", "integer alignment uses the narrowest specified width that holds the type", lambda t: ev(cond(t.replace("(best ?? 0xFFFFFFFFu32)", "best"), "best"), {"width": w, "bits": bi, "best": be}) != And(w >= bi, w < be), ("width >= bits", "width > bits"))
DL = cj("codegen/src/CGModule", "GetDataLayoutString"); dls = next(x for x in re.findall(r'"([^"]*)"', DL.t) if "-p10:" in x)
def num(t, h):
    parts = next(x for x in re.findall(r'"([^"]*)"', t) if "-p10:" in x).split("-")
    return int(next(re.fullmatch(h + r":?(\d+).*", x)[1] for x in parts if re.fullmatch(h + r":?(\d+).*", x) and (h != "p" or x.startswith("p:"))))
AG = S("__wasi_args_get")
prove(DL, "layout_ptr_matches_runtime", "the wasm datalayout pointer size equals the runtime's argv pointer stride", lambda t: ev(args(AG.t, "wasmWriteU32")[0], {"pointers": u(ptr), "i": u(i)}).b != ptr + i * (num(t, "p") // 8), (dls, dls.replace("p:32:32", "p:64:64", 1)))
prove(DL, "layout_i64_matches_array_length", "i64 alignment equals the runtime array length offset", lambda t: BitVecVal(num(t, "i64") // 8, 32) != CONST["CJW_ARRAY_LENGTH_OFFSET"].b, (dls, dls.replace("i64:64", "i64:32", 1)))
prove(DL, "layout_stack_alignment", "S128 stack alignment equals the alignment the fiber switch enforces", lambda t: And(UGE(sp, slab + GRD), ULE(sp, fa), ev(cond(CK.t, "stackStart"), ck(CK.t)) != (URem(sp, BitVecVal(num(t, "S") // 8, 32)) != 0)), (dls, dls.replace("S128", "S64", 1)), dm)
# ---- wasm encoding ----
WB = lambda n, *a: cj("wasmemit/src/WasmBinary", n, *a); U3 = WB("ByteBuf.u32", 29); RL = cj("driver/src/WasmExportVerify", "readExportUleb128"); x0 = BitVec("x", 32)
def enc(t):
    x, out = u(x0), []
    for _ in range(5):
        by = ev(after(t, r"var b = "), {"x": x}); x = ev(re.search(r"x = (x >> \d+)", t)[1], {"x": x}); more = ev(cond(t, "x != 0"), {"x": x})
        out.append(ite(more, ev(re.search(r"\{ b = (.*?) \}", t)[1], {"b": by}), by).b)
    return out
def dec(t, bs):
    res, done, bad = V(BitVecVal(0, 64), True), BoolVal(False), BoolVal(False)
    for q, y in enumerate(bs):
        e = {"b": V(ZeroExt(56, y), True), "shift": 7 * q}
        bad = Or(bad, And(Not(done), ev(cond(t, "shift == 28").replace("shift == 28", "true" if q == 4 else "false"), e))); live = Not(Or(done, bad))
        res = V(If(live, res.b | ev(after(t, r"result \|= "), e).b, res.b), True); done = Or(done, And(live, ev(cond(t, "0x80) == 0"), e)))
    return res.b, done, bad
prove(U3, "leb_u32_roundtrip", "the export verifier decodes every u32 that the emitter encodes", lambda t: (lambda r: Or(Not(r[1]), r[2], r[0] != ZeroExt(32, x0)))(dec(RL.t, enc(t))), ("0x80u8", "0x40u8"))
bs = BitVecs("b0 b1 b2 b3 b4", 8)
prove(RL, "leb_reader_u32_range", "an accepted length is below 2^32 for any five input bytes", lambda t: (lambda r: And(r[1], Not(r[2]), UGE(r[0], BitVecVal(1 << 32, 64))))(dec(t, bs)), ("0xF0", "0x80"))
xi = BitVec("xi", 64)
for n in ("i32", "i64"):
    def b(t):
        by = ev(rhs(t, "b"), {"x": s(xi)}); nx = ev(re.search(r"x = (x >> \d+)", t)[1], {"x": s(xi)}); return And(ev(rhs(t, "done"), {"x": nx, "b": by}), SignExt(57, Extract(6, 0, by.b)) != xi)
    prove(WB("ByteBuf." + n), f"leb_{n}_terminal_sign", "the final signed LEB byte sign-extends to the remaining value", b, ("(b & 0x40u8) == 0u8", "(b & 0x40u8) != 0u8"))
AD, CE = WB("addData"), WB("currentDataEnd"); nx = BitVec("next", 32)
def b(t):
    e = {"align": u(al), "nextDataOffset": u(nx)}; e["mask"] = ev(rhs(t, "mask"), e); o = ev(rhs(t, "off"), e).b
    return Or(ULT(o, nx), o & (al - 1) != 0, UGE(o - nx, al))
prove(AD, "data_segment_alignment", "data segments below 2 GiB start at the next aligned free byte", b, ("+ mask)", "+ mask + 1u32)"), (pow2, ULT(al, 1 << 20), ULT(nx, 1 << 31)))
prove(CE, "data_end_stack_aligned", "the data end is rounded to the 16 byte stack alignment", lambda t: (lambda o: Or(ULT(o, nx), o & 15 != 0, UGE(o - nx, 16)))(ev(after(t, r"return "), {"nextDataOffset": u(nx)}).b), ("!15u32", "!7u32"), (ULT(nx, 1 << 31),))
import rest3
