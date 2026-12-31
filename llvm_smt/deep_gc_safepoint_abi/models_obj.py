"""Runtime object-header, array-size, wasm32 heap ABI and raw-alignment theorems."""
from engine import *
from models_z import Cls, onehot
MODELS = []
def M(id, srcs, thm, mut, say): MODELS.append((id, srcs, thm, mut, say))
A, O, N, Im = z3.And, z3.Or, z3.Not, z3.Implies
def OH(id, thm, fn, old, new, say): M("hdr_" + id, ("O",), thm, ("O", fn, old, new), say)
def ohost(r):
    r.host["StateWord"] = Cls(r, "StateWord", ["rawBits"]); r.host["ObjectState"] = Cls(r, "ObjectState", ["stateBits"])
    return lambda m, *a, o=None: r.call(m, *a, self=o)
def sw(): return Obj("StateWord", rawBits=bv("w"))
M48 = (1 << 48) - 1; w64 = z3.BitVec("w", 64); k8 = lambda: bv("k", 8, True)
def oh(f): return lambda r: f(r, ohost(r))
def enc(c): return c("StateWord.encodeWithState", bv("t"), bv("s", 16))
OH("encode_state_roundtrip", oh(lambda r, c: A(c("StateWord.typeInfoAddr", o=enc(c)).z == z3.BitVec("t", 64) & M48, c("StateWord.stateBits", o=enc(c)).z == z3.BitVec("s", 16))), "StateWord.encodeWithState", "<< 48", "<< 47", "StateWord encode/decode is lossless for 48-bit TypeInfo + 16-bit state")
OH("encode_invisible", oh(lambda r, c: B(c("StateWord.isInvisible", o=c("StateWord.encode", bv("t"), z3.Bool("inv")))) == z3.Bool("inv")), "StateWord.encode", "OBJECT_STATE_NORMAL | OBJECT_STATE_INVISIBLE_BIT", "OBJECT_STATE_NORMAL", "encode publishes exactly the requested visibility")
OH("typeinfo_addr_is_low48", oh(lambda r, c: c("StateWord.typeInfoAddr", o=sw()).z == c("stateWordBitsTypeInfoAddr", bv("w")).z), "StateWord.typeInfoAddr", "high << 32", "high << 31", "split low32/high16 reads equal the direct 48-bit mask")
OH("typeinfo_low32_view", oh(lambda r, c: c("StateWord.typeInfoLow32", o=sw()).z == z3.Extract(31, 0, w64)), "StateWord.typeInfoLow32", "rawBits &", "(rawBits >> 1) &", "low half read equals bytes 0..3")
OH("typeinfo_high16_view", oh(lambda r, c: c("StateWord.typeInfoHigh16", o=sw()).z == z3.Extract(47, 32, w64)), "StateWord.typeInfoHigh16", ">> 32", ">> 33", "high half read equals bytes 4..5")
OH("state_bits_view", oh(lambda r, c: c("StateWord.stateBits", o=sw()).z == z3.Extract(15, 0, z3.LShR(w64, 8 * r.const("STATE_WORD_OBJECT_STATE_BYTE_OFFSET").z))), "StateWord.stateBits", ">> 48", ">> 49", "decoded state equals the u16 at the published byte offset")
OH("retarget_keeps_state", oh(lambda r, c: (lambda w: A(c("StateWord.stateBits", o=w).z == c("StateWord.stateBits", o=sw()).z, c("StateWord.typeInfoAddr", o=w).z == z3.BitVec("n", 64) & M48))(c("StateWord.withTypeInfoAddr", bv("n"), o=sw()))), "StateWord.withTypeInfoAddr", "stateBits()", "0u16", "withTypeInfoAddr preserves the state half-word")
OH("valid_address_encodes_valid", oh(lambda r, c: Im(B(c("StateWord.isValidTypeInfoAddress", bv("t"))), A(B(c("StateWord.isValid", o=enc(c))), c("StateWord.typeInfoAddr", o=enc(c)).z == z3.BitVec("t", 64)))), "StateWord.isValidTypeInfoAddress", "(!STATE_WORD_ADDR48_MASK)", "0u64", "every admissible TypeInfo address survives the header encoding")
OH("invisible_views_agree", oh(lambda r, c: B(c("StateWord.isInvisible", o=sw())) == B(c("ObjectState.isInvisible", o=c("StateWord.objectState", o=sw())))), "ObjectState.isInvisible", "!= 0u16", "== 0u16", "word and ObjectState invisibility agree")
def t_inv(r):
    c = ohost(r); s = Obj("ObjectState", stateBits=bv("s", 16)); q = c("ObjectState.withInvisible", z3.Bool("inv"), o=s); return A(B(c("ObjectState.isInvisible", o=q)) == z3.Bool("inv"), (q.stateBits.z ^ s.stateBits.z) & ~z3.BitVecVal(4, 16) == 0)
OH("with_invisible_sets_only_bit2", t_inv, "ObjectState.withInvisible", "!OBJECT_STATE_INVISIBLE_BIT", "OBJECT_STATE_INVISIBLE_BIT", "withInvisible changes only the invisible bit")
CAB = "calculateArrayByteSize"; n, m = z3.BitVec("n", 64), z3.BitVec("m", 64); size = lambda r, e: r.call(CAB, bv("n", 64, True), val(e, 32), bv("m")).z
def exact(e):
    def t(r): r.assume(z3.UGT(m, 16)); v = size(r, e); x = lambda q: z3.ZeroExt(8, q); return A(z3.ULE(v, m), Im(v != m, x(v) == x(n) * e + 16))
    return t
for e in (1, 2, 4, 8, 16, 32): OH(f"array_size_exact_elem{e}", exact(e), CAB, "* eb + headerBytes", "* eb", f"unsaturated array size == count*{e}+header without wrap, never above the cap")
OH("array_size_negative_rejected", lambda r: (r.assume(n < 0), size(r, 1) == m)[1], CAB, "nElems < 0", "false", "negative counts saturate to the reject value")
OH("array_size_zero_elem", lambda r: (r.assume(A(n >= 0, z3.UGT(m, 16))), size(r, 0) == 16)[1], "ARRAY_HEADER_SIZE", "16", "8", "zero-width element arrays occupy exactly the header")
OH("ref_kind_is_sign_bit", lambda r: B(r.call("isRefTypeKind", k8())) == (z3.Extract(7, 7, k8().z) == 1), "isRefTypeKind", "< 0i8", "<= 0i8", "reference kinds are exactly the negative kinds")
OH("class_kinds_are_refs", lambda r: Im(O(*[B(r.call(f, k8())) for f in ("typeKindIsClass", "typeKindIsInterface", "typeKindIsFunc", "typeKindIsTempEnum")]), B(r.call("isRefTypeKind", k8()))), "typeKindIsInterface", "== TYPE_KIND_INTERFACE", "!= TYPE_KIND_INTERFACE", "class/interface/func/temp-enum kinds are references")
OH("struct_like_partition", lambda r: (lambda k: A(B(r.call("isStructLikeTypeKind", k)) == O(*[B(r.call("typeKindIs" + x, k)) for x in ("Struct", "Tuple", "Enum")]), Im(B(r.call("isStructLikeTypeKind", k)), N(B(r.call("isRefTypeKind", k))))))(k8()), "isStructLikeTypeKind", "|| kind == TYPE_KIND_ENUM", "", "struct-like == struct|tuple|enum and never a reference")
OH("inline_gctib_is_msb", lambda r: B(r.call("isInlineGCTibWord", bv("w"))) == (w64 < 0), "GCTIB_INLINE_SIGN_BIT", "0x8000", "0x4000", "inline GCTib tag is the sign bit")
def W(id, thm, fn, old, new, say, srcs=("W",), who="W"): M("wasm_" + id, srcs, thm, (who, fn, old, new), say)
def wmem(r):
    r.mem = r.m0 = z3.Array("m8", z3.BitVecSort(32), z3.BitVecSort(8)); rd = lambda a, n: z3.Concat(*[r.mem[a.z + i] for i in reversed(range(n))]) if n > 1 else r.mem[a.z]
    def w8(a, v): r.mem = z3.Store(r.mem, a.z, cast(v, 8).z)
    r.host.update(wasmReadU8=lambda a: I(rd(a, 1)), wasmReadI8=lambda a: I(rd(a, 1), True), wasmReadU32=lambda a: I(rd(a, 4)), cjwFail=lambda *a: None, wasmWriteU8=w8); return rd
FIELDS = [("typeInfoName", 0), ("type", 1), ("flag", 1), ("fieldNum", 2), ("instanceSize", 4), ("gctib", 0), ("uuid", 4), ("align", 1), ("typeArgsNum", 1), ("validInheritNum", 2), ("fieldOffsets", 0), ("sourceGeneric", 0), ("typeArgs", 0), ("fields", 0), ("superTypeInfo", 0), ("vExtensionDataStart", 0), ("mTableDesc", 0), ("reflectInfo", 0)]
def layout(ps):
    """C struct layout rule over the 18 TypeInfo fields, parametric in the pointer size (width 0 = pointer)."""
    o, res = z3.BitVecVal(0, 64), {}
    for f, w in FIELDS: w = z3.BitVecVal(w, 64) if w else ps; o = (o + w - 1) & ~(w - 1); res[f] = o; o = o + w
    return res, (o + ps - 1) & ~(ps - 1)
for f, fn, c, sz in (("type", "cjwTiKind", "KIND", 1), ("flag", "cjwTiFlag", "FLAG", 1), ("instanceSize", "cjwTiSize", "SIZE", 4), ("gctib", "cjwTiGctib", "GCTIB", 4), ("superTypeInfo", "cjwTiSuper", "SUPER", 4)):
    def t(r, f=f, fn=fn, sz=sz): rd = wmem(r); ps = z3.BitVec("ps", 64); r.assume(ps == 4); return r.call(fn, bv("ti", 32)).z == rd(I(z3.BitVec("ti", 32) + z3.Extract(31, 0, layout(ps)[0][f])), sz)
    W(f"typeinfo_{f}_reads_compiler_slot", t, fn, "OFFSET", "OFFSET + 4u32", f"{fn} reads the 32-bit slot of compiler field {f}")
W("unaligned_u32_little_endian", lambda r: (lambda rd: r.call("wasmReadU32Unaligned", bv("a", 32)).z == rd(bv("a", 32), 4))(wmem(r)), "wasmReadU32Unaligned", "b3 << 24", "b3 << 16", "byte-assembled u32 equals the native little-endian load")
def t_tib(r):
    wmem(r); g, s, sz = z3.BitVecs("g s sz", 32); nb = z3.Concat(*[r.m0[g + i] for i in (3, 2, 1, 0)])
    r.assume(A(g != 0, z3.ULT(g, 1 << 30), z3.ULT(z3.LShR(s, 3), nb), z3.ULE(nb, 8192))); ok = B(r.call("setDerivedSlot", I(g + 4), I(s), I(sz)))
    return A(ok == A(z3.ULT(s, 65536), z3.ULE(4 * (z3.ZeroExt(8, s) + 1), z3.ZeroExt(8, sz))), Im(ok, B(r.call("tibMarks", I(g), I(s)))))
W("derived_slot_set_then_marked", t_tib, "setDerivedSlot", "slot & 7u32", "slot & 3u32", "setDerivedSlot admits only in-object slots and tibMarks observes the set bit", srcs=("G",), who="G")
W("raw_data_offset_no_wrap", lambda r: (wmem(r), (lambda v, a: Im(z3.ULE(a, 0xFFFFFFFF - 16), A(v == a + 16, z3.UGT(v, a))))(r.call("CJ_MCC_AcquireRawData", bv("a", 32), bv("c", 32)).z, z3.BitVec("a", 32)))[1], "CJ_MCC_AcquireRawData", "return array + CJW_ARRAY_HEADER_SIZE", "return array + CJW_OBJECT_HEADER_SIZE", "raw array payload sits at the 16-byte header end and never wraps", srcs=("G",), who="G")
def t_copy(r):
    wmem(r); seen = []; r.host["copyBytes"] = lambda d, s, q: seen.append(q.z); a, b = bv("ds", 32), bv("ss", 32); f = r.fn("CJ_MCC_ArrayCopyStruct")
    r.invoke(f, (bv("x", 32), bv("d", 32), a, bv("y", 32), bv("s", 32), b)); return A(z3.ULE(seen[0], a.z), z3.ULE(seen[0], b.z), O(seen[0] == a.z, seen[0] == b.z))
W("array_struct_copy_bounded", t_copy, "CJ_MCC_ArrayCopyStruct", "srcSize < dstSize", "srcSize > dstSize", "struct-array copy length == min(src,dst)", srcs=("G",), who="G")
def t_elem(r): rd = wmem(r); a = bv("ai", 32); c = rd(I(a.z + 40), 4); v = r.call("arrayElemBytes", a).z; return Im(c != 0, v == z3.If(rd(I(c + 4), 1) < 0, z3.BitVecVal(4, 32), rd(I(c + 8), 4)))
W("array_elem_stride", t_elem, "arrayElemBytes", "< 0i8", "<= 0i8", "reference elements use 4-byte slots, values use instanceSize")
W("kinds_agree_ref", lambda r: B(r.call("cjwKindIsRef", k8())) == B(r.call("isRefTypeKind", k8())), "cjwKindIsRef", "< 0i8", "< 1i8", "wasm and native reference-kind predicates agree", srcs=("W", "O"))
W("kinds_agree_struct", lambda r: B(r.call("cjwKindIsStruct", k8())) == B(r.call("isStructLikeTypeKind", k8())), "CJW_KIND_TUPLE", "21i8", "20i8", "wasm and native struct-kind predicates agree", srcs=("W", "O"))
def t_coll(r):
    g = {x: bv(x, w) for x, w in (("g_collecting", 8), ("g_gcEvery", 8), ("g_autoThreshold", 32), ("g_sinceGc", 64))}; r.host.update(g); t, s, q = z3.ZeroExt(33, g["g_autoThreshold"].z), z3.ZeroExt(1, g["g_sinceGc"].z), z3.ZeroExt(33, z3.BitVec("size", 32))
    return Im(A(g["g_collecting"].z != 0, g["g_gcEvery"].z == 0), B(r.call("shouldCollect", bv("size", 32))) == A(t != 0, z3.UGT(s + q, t)))
W("gc_trigger_no_overflow", t_coll, "shouldCollect", "threshold - sz", "threshold", "trigger == (since+size > threshold) in 65-bit arithmetic")
def ral(r): r.host["RawAddr"] = Cls(r, "RawAddr", ["raw"]); a = z3.BitVec("al", 64); r.assume(A(onehot(a), z3.ULE(a, 1 << 20))); return Obj("RawAddr", raw=bv("x")), I(a)
def RA(id, thm, fn, old, new, say): M("align_" + id, ("P",), thm, ("P", "RawAddr." + fn, old, new), say)
def t_up(r): x, a = ral(r); r.assume(z3.ULT(x.raw.z, 1 << 62)); u = r.call("RawAddr.alignUp", a, self=x); return A(B(r.call("RawAddr.isAligned", a, self=u)), z3.UGE(u.raw.z, x.raw.z), z3.ULT(u.raw.z - x.raw.z, a.z))
RA("up_least_upper_bound", t_up, "alignUp", "raw + mask", "raw", "alignUp is the least aligned upper bound")
def t_dn(r): x, a = ral(r); u = r.call("RawAddr.alignDown", a, self=x); return A(B(r.call("RawAddr.isAligned", a, self=u)), z3.ULE(u.raw.z, x.raw.z), z3.ULT(x.raw.z - u.raw.z, a.z))
RA("down_greatest_lower_bound", t_dn, "alignDown", "!mask", "!align", "alignDown is the greatest aligned lower bound")
RA("add_sub_inverse", lambda r: (lambda x: r.call("RawAddr.subBytes", bv("n"), self=r.call("RawAddr.addBytes", bv("n"), self=x[0])).raw.z == x[0].raw.z)(ral(r)), "subBytes", "raw - bytes", "raw", "addBytes/subBytes are inverse")
