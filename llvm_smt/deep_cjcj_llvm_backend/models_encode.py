"""StackMapEncode.h / StackMaps.cpp / CJMetadata.cpp: executed-function and arithmetic theorems."""
from cxxvc import *
from z3 import *
ALL = []
ENC = "llvm/include/llvm/CodeGen/StackMapEncode.h"; SM = "llvm/lib/CodeGen/StackMaps.cpp"; MD = "llvm/lib/CodeGen/CJMetadata.cpp"

def T(id, f, sym, mut, vc, mvc, build, line=None):
    """build(m) -> goal; m.pre collects hypotheses.  mut=(old,new) on sym, or (function,old,new)."""
    ALL.append(dict(id=id, file=f, sym=sym, mut=mut if len(mut) == 3 else (sym,) + mut, vc=vc, mvc=mvc, build=build, line=line))
def C(id, f, sym, snip, types, pre, goal, mut, vc, nth=0, line=None):
    """Single extracted condition: goal(m, c)."""
    def build(m):
        for k, t in types.items(): m.set(k, t[0], t[1]) if isinstance(t, tuple) else m.var(k, t)
        if pre: m.pre += pre(m)
        return goal(m, m.cond(snip, nth=nth))
    T(id, f, sym, mut, vc, f"{mut[0]!r} -> {mut[1]!r}", build, line)
def V(id, f, sym, snip, types, pre, goal, mut, vc, nth=0, line=None):
    """Single extracted value: goal(m, v)."""
    def build(m):
        for k, t in types.items(): m.set(k, t[0], t[1]) if isinstance(t, tuple) else m.var(k, t)
        if pre: m.pre += pre(m)
        return goal(m, m.val(snip, nth=nth))
    T(id, f, sym, mut, vc, f"{mut[0]!r} -> {mut[1]!r}", build, line)
def F(id, f, sym, types, pre, goal, mut, vc):
    """Whole extracted function: goal(m, state, return value) on every path."""
    def build(m):
        for k, t in types.items(): m.var(k, t)
        if pre: m.pre += pre(m)
        return paths(m.exec(), lambda s, g: goal(m, s, g[1] if g and g[0] == "ret" else None))
    T(id, f, sym, mut, vc, f"{mut[-2]!r} -> {mut[-1]!r}", build)
def paths(ps, prop): return And([Implies(And(list(s.pc)), prop(s, g)) for s, g in ps])
def r32(v): return conv(v, S32)[0]
def zx(e, n=128): return ZeroExt(n - e.size(), e)

# ---- minimal byte widths
def fit(V, n, bits): return SignExt(32-bits, Extract(bits-1, 0, V)) == V
F("enc_min_int_lossless", ENC, "getMinBytesForInt", {"Value": "s32"}, None, lambda m, s, r: And(Or(r32(r) == 1, r32(r) == 2, r32(r) == 4), Implies(r32(r) == 1, fit(m.a("Value"), 1, 8)), Implies(r32(r) == 2, fit(m.a("Value"), 2, 16))),
  ("<= INT8_MAX", "<= UINT8_MAX"), "sext(trunc_{8n}(V)) == V for every int32")
F("enc_min_int_minimal", ENC, "getMinBytesForInt", {"Value": "s32"}, None, lambda m, s, r: And(Implies(r32(r) >= 2, Not(fit(m.a("Value"), 1, 8))), Implies(r32(r) == 4, Not(fit(m.a("Value"), 2, 16)))),
  ("Value <= INT16_MAX", "Value < INT16_MAX"), "no narrower signed width represents V")
F("enc_min_uint_lossless", ENC, "getMinBytesForUInt", {"Value": "u32"}, None, lambda m, s, r: And(UGE(r32(r), 1), ULE(r32(r), 4), Implies(ULT(r32(r), 4), LShR(m.a("Value"), 8*r32(r)) == 0)),
  ("0xFFFFFF", "0x1FFFFFF"), "V < 2^(8n) for every uint32")
F("enc_min_uint_minimal", ENC, "getMinBytesForUInt", {"Value": "u32"}, None, lambda m, s, r: Implies(r32(r) > 1, LShR(m.a("Value"), 8*(r32(r)-1)) != 0),
  ("<= UINT16_MAX", "< UINT16_MAX"), "V >= 2^(8(n-1)) when n > 1")
F("enc_varint_bits_int_shape", ENC, "getVarIntBitNumsForInt", {"Value": "s32"}, None, lambda m, s, r: And(ULE(r32(r), 36), URem(r32(r)-4, 8) == 0, (r32(r) == 4) == And(m.a("Value") >= 0, m.a("Value") <= 11)),
  ("BitsPerByte *", "BitsPerByte +"), "cost = 4 + 8n bits; 4 iff 0<=V<=11")
F("enc_varint_bits_uint_shape", ENC, "getVarIntBitNumsForUInt", {"Value": "u32"}, None, lambda m, s, r: And(ULE(r32(r), 36), URem(r32(r)-4, 8) == 0, (r32(r) == 4) == ULE(m.a("Value"), 11)),
  ("<= SingleVarIntMaxValue", "< SingleVarIntMaxValue"), "inline nibble used iff V<=11")
F("enc_valid_bits_cover", ENC, "getValidBitNums", {"Value": "u32"}, None, lambda m, s, r: Or(r32(r) == 32, And(r32(r) >= 1, r32(r) < 32, LShR(m.a("Value"), r32(r)) == 0)),
  ("I + 1", "I"), "V < 2^bits for every column maximum")
F("enc_valid_bits_minimal", ENC, "getValidBitNums", {"Value": "u32"}, None, lambda m, s, r: Implies(UGT(m.a("Value"), 1), Extract(0, 0, LShR(m.a("Value"), r32(r)-1)) == 1),
  ("I >= 1", "I >= 2"), "top encoded bit is the MSB of V")
F("enc_valid_bits_shift_defined", ENC, "getValidBitNums", {"Value": "u32"}, None, lambda m, s, r: And(list(s.ob) + [r32(r) <= 32]),
  ("I = 31", "I = 32"), "1<<I stays inside int width on every iteration")

# ---- bit buffer writer / reader
def wst(m, n=1):
    B, R, val = m.var("BitNums", "u32"), m.var("RemainedBits", "u32"), m.var("Value", "s64"); w = BitVec("w0", 64)
    m.st.G["Buffer"] = [w]; m.pre += [ULE(B, 64), ULE(R, 63), Implies(R != 0, LShR(w, 64 - ZeroExt(32, R)) == 0)]
    return B, R, val, w
def W(id, goal, mut, vc, extra=None):
    def build(m):
        v = wst(m)
        if extra: m.pre += extra(*v)
        return paths(m.exec(), lambda s, g: goal(s, *v))
    T(id, ENC, "writeBits", mut, vc, f"{mut[0]!r} -> {mut[1]!r}", build)
rem = lambda s: s["RemainedBits"]; buf = lambda s: s.G["Buffer"]
W("enc_write_remaining_range", lambda s, B, R, v, w: ULE(rem(s), 63), ("RemainedBits = BufferWidth - BitNums", "RemainedBits = BufferWidth"), "0 <= RemainedBits < 64 is inductive")
W("enc_write_shifts_defined", lambda s, B, R, v, w: And(list(s.ob) or [BoolVal(True)]), ("BitNums != BufferWidth", "BitNums == BufferWidth"), "every shift count < 64")
W("enc_write_length_advance", lambda s, B, R, v, w: 64*len(buf(s)) - rem(s) == 64 - R + B, ("BufferWidth - (BitNums - RemainedBits)", "BufferWidth - BitNums"), "stream length grows by exactly BitNums")
W("enc_write_prefix_stable", lambda s, B, R, v, w: (buf(s)[0] ^ w) & (BitVecVal(-1, 64) >> 0 if False else If(R == 0, BitVecVal(-1, 64), (BitVecVal(1, 64) << (64 - ZeroExt(32, R))) - 1)) == 0, ("Buffer.back() |= Temp", "Buffer.back() = Temp"), "previously written bits never change")
W("enc_write_zero_tail", lambda s, B, R, v, w: Implies(rem(s) != 0, LShR(buf(s)[-1], 64 - ZeroExt(32, rem(s))) == 0), ("<< BitNums) - 1)", "<< BitNums) - 0)"), "unused high bits of the last word stay zero")
W("enc_write_zero_width_noop", lambda s, B, R, v, w: And(BoolVal(len(buf(s)) == 1), rem(s) == R, buf(s)[0] == w), ("BitNums == 0", "BitNums == 1"), "zero-width column emits nothing", lambda B, R, v, w: [B == 0])

def rt(m):
    B, R, val, w = wst(m); m.st.G["ReadBitsAll"] = (64 - R, U32); st = m.st; res = []
    for s, _ in m.exec():
        x = m.pure("readBits", [P("BitNums").expr()], s); res.append(Implies(And(list(s.pc)), x[0] == If(B == 64, val, val & ((BitVecVal(1, 64) << ZeroExt(32, B)) - 1))))
    m.pre += [UGE(B, 1)]; m.split = [R == i for i in range(64)]
    return And(res)
T("enc_write_read_roundtrip", ENC, "writeBits", ("Temp >> RemainedBits", "Temp >> BitNums"), "readBits(writeBits(B,V)) == V mod 2^B across word boundary", "Temp >> RemainedBits -> Temp >> BitNums", rt)

def Rd(id, goal, mut, vc, build2=None):
    def build(m):
        B, A = m.var("BitNums", "u32"), m.var("ReadBitsAll", "u32"); m.st.G["Buffer"] = [BitVec("w0", 64), BitVec("w1", 64)]
        m.pre += [ULE(B, 64), ULE(A, 128), ULE(A + B, 128)]
        return paths(m.exec(), lambda s, g: goal(s, B, A, g[1][0], m))
    T(id, ENC, "readBits", mut, vc, f"{mut[0]!r} -> {mut[1]!r}", build)
Rd("enc_read_shifts_and_bounds", lambda s, B, A, r, m: And(list(s.ob) or [BoolVal(True)]), ("<= BufferWidth) {", "< BufferWidth) {"), "Buffer.at index in range and shift counts < 64")
Rd("enc_read_cursor", lambda s, B, A, r, m: s["ReadBitsAll"] == A + B, ("ReadBitsAll += BitNums", "ReadBitsAll = BitNums"), "read cursor advances by BitNums")
Rd("enc_read_width", lambda s, B, A, r, m: Or(B == 64, LShR(conv((r, U64) if r.size() == 64 else (r, S32), U64)[0], ZeroExt(32, B)) == 0), ("Value &= ((uint64_t)1 << BitNums) - 1", "Value |= ((uint64_t)1 << BitNums) - 1"), "result < 2^BitNums")

def rbi(w, mut):
    def build(m):
        m.set("BitNums", w, "u32"); x = BitVec("w0", 64); m.st.G["Buffer"] = [x]; m.set("ReadBitsAll", 0, "u32")
        return paths(m.exec(), lambda s, g: And(BoolVal("fatal" not in s.fx), r32(g[1]) == (SignExt(32-w, Extract(w-1, 0, x)) if w < 32 else Extract(31, 0, x))))
    T(f"enc_read_sext_i{w}", ENC, "readBitsAsInt", mut, f"{w}-bit column decodes as two's complement", f"{mut[0]!r} -> {mut[1]!r}", build)
rbi(8, ("TempValue & 0xFF;", "TempValue & 0x7F;")); rbi(16, ("0xFFFF;", "0x7FFF;")); rbi(32, ("0xFFFFFFFF;", "0x7FFFFFFF;"))

def vrt(wr, rd, t, mut, id, vc):
    def build(m):
        V = m.var("Value", t); m.st.G["Buffer"] = []; m.set("RemainedBits", 0, "u32"); m.set("ReadBitsAll", 0, "u32"); m.set("IsUnsigned", BoolVal(False), "bool")
        r = []
        for s, _ in m.do(wr, P("Value").expr()):
            x = m.pure(rd, [], s); r.append(Implies(And(list(s.pc)), conv(x, S32)[0] == V))
        return And(r)
    T(id, ENC, wr, mut, vc, f"{mut[-2]!r} -> {mut[-1]!r}", build)
vrt("writeVarInt", "readVarInt", "s32", ("ByteNums + SingleVarIntMaxValue", "ByteNums + SingleVarIntBits"), "enc_varint_signed_roundtrip", "readVarInt(writeVarInt(V)) == V for all int32")
def cost(fn, wr, t, id, mut):
    def build(m):
        V = m.var("Value", t); m.st.G["Buffer"] = []; m.set("RemainedBits", 0, "u32"); c = r32(m.pure(fn, [P("Value").expr()], m.st))
        return paths(m.do(wr, P("Value").expr()), lambda s, g: 64*len(buf(s)) - rem(s) == c)
    T(id, ENC, fn, mut, f"{fn} equals bits emitted by {wr}", f"{mut[0]!r} -> {mut[1]!r}", build)
cost("getVarIntBitNumsForUInt", "writeVarUint", "u32", "enc_varuint_cost_exact", ("SingleVarIntBits + BitsPerByte", "BitsPerByte + BitsPerByte"))
cost("getVarIntBitNumsForInt", "writeVarInt", "s32", "enc_varint_cost_exact", ("Value >= 0", "Value > 0"))
def tag(m):
    V = m.var("Value", "s32"); m.st.G["Buffer"] = []; m.set("RemainedBits", 0, "u32"); m.pre += [Or(V < 0, V > 11)]
    return paths(m.do("writeVarInt", P("Value").expr()), lambda s, g: UGE(Extract(3, 0, buf(s)[0]), 12))
T("enc_varint_length_tag", ENC, "writeVarInt", ("getMinBytesForInt", "return 4", "return 5"), "multi-byte tag stays in 12..15 (fits 4 bits)", "return 4 -> return 5", tag)
def pad(goal):
    def build(m):
        R = m.var("RemainedBits", "u32"); m.st.G["Buffer"] = [BitVec("w0", 64)]; m.pre += [ULE(R, 63)]
        return goal(m)
    return build
T("enc_padding_byte_aligned", ENC, "writeBitsToPadding", ("% BitsPerByte", "% SingleVarIntBits"), "stream length % 8 == 0 after padding", "% BitsPerByte -> % SingleVarIntBits",
  pad(lambda m: paths(m.exec(), lambda s, g: URem(rem(s), 8) == 0)))
T("enc_padding_inline_nibble", ENC, "writeBitsToPadding", ("% BitsPerByte", "% BufferWidth"), "padding count <= 7 so its own varint is one nibble", "% BitsPerByte -> % BufferWidth",
  pad(lambda m: ULE(m.val("unsigned PaddingBits ="), 7)))
def bvw(m):
    B = m.var("BitNums", "u32"); m.st.G["Value"] = [BitVec("v0", 64), BitVec("v1", 64)]; m.st.G["Buffer"] = []; m.set("RemainedBits", 0, "u32")
    m.pre += [UGE(B, 65), ULE(B, 260)]
    return paths(m.exec(), lambda s, g: 64*len(buf(s)) - rem(s) == B)
T("enc_bitvec_exact_width", ENC, "writeBitVec", ("BitNums -= BufferWidth;", ";"), "slot bitmap column emits exactly BitNums bits", "drop one BitNums -= BufferWidth", bvw)
# ---- compressed bitmap word tags
def ctag(m): x, f = BitVec("cnt", 32), BitVec("flag", 32); m.set("Value [ Idx ]", x | f, "u32"); m.pre += [ULT(x, 1 << 30), Or(f == 0, f == 0x40000000)]; return x, f
WC = "writeCompressedBitVec"
def cc(id, snip, goal, mut, vc, val=False):
    def build(m): x, f = ctag(m); return goal(x, f, m.val(snip) if val else m.cond(snip))
    T(id, ENC, WC, mut, vc, f"{mut[0]!r} -> {mut[1]!r}", build)
cc("enc_run_never_raw", "if (Value[Idx] & 0x80000000", lambda x, f, c: Not(c), ("0x80000000", "0x40000000"), "run-length word never classified as raw data")
cc("enc_run_kind_recovered", "if (Value[Idx] & 0x40000000", lambda x, f, c: c == (f != 0), ("0x40000000", "0x20000000"), "all-one/all-zero flag recovered exactly")
cc("enc_run_count_recovered", "uint32_t VarIntVal =", lambda x, f, v: v == x, ("0x3fffffff", "0x1fffffff"), "30-bit run count recovered exactly", True)
C("enc_compressed_left_nowrap", ENC, WC, "if (BitNums < BitCnt", {"BitNums": "u32", "BitCnt": "u32"}, None, lambda m, c: Implies(Not(c), ULE(m.a("BitNums") - m.a("BitCnt"), m.a("BitNums"))), ("<", ">"), "LeftBits = BitNums - BitCnt cannot wrap past the guard")
V("enc_raw_word_payload", ENC, WC, "Value[Idx] & 0x7fffffff", {"Value [ Idx ]": "u32"}, None, lambda m, v: And(ULT(v, 1 << 31), v | (m.a("Value [ Idx ]") & 0x80000000) == m.a("Value [ Idx ]")), ("0x7fffffff", "0x3fffffff"), "31-bit raw payload + tag reconstructs the word")

# ---- StackMaps.cpp slot geometry
CS = "calculateStackSlots"
def geo(slot, goal, span=None):
    def build(m):
        X, N, O = m.var("MaxOffset"), m.var("MinOffset"), m.var("Offset"); m.set("SlotSize", slot, "s32")
        m.pre += [N <= O, O <= X, X >= -(1 << 31), X < (1 << 31), N >= -(1 << 31)]
        if span: m.pre += [X - N <= span]
        mx = m.val("uint32_t MaxBitIdx ="); m.set("MaxBitIdx", Extract(31, 0, mx), "u32"); bi = m.val("uint32_t BitIdx ="); m.set("BitIdx", Extract(31, 0, bi), "u32")
        return goal(m, Extract(31, 0, mx), Extract(31, 0, bi))
    return build
T("slots_word_index_in_vector", SM, CS, ("(MaxBitIdx / 64) + 1", "(MaxBitIdx / 65) + 1"), "BitIdx/64 < SlotBitVecSize", "/ 64 -> / 65", geo(8, lambda m, x, b: ULT(UDiv(b, 64), Extract(31, 0, m.val("uint32_t SlotBitVecSize =")))))
T("slots_raw31_index_in_vector", SM, CS, ("(MaxBitIdx / RawDataWidth) + 1", "(MaxBitIdx / RawDataWidth) + 0"), "BitIdx/31 < OriDataVecSize for frames <= 64 KiB", "+ 1 -> + 0", geo(8, lambda m, x, b: ULT(UDiv(b, 31), Extract(31, 0, m.val("uint32_t OriDataVecSize ="))), 1 << 16))
V("slots_raw31_tag_bit_clear", SM, CS, "((uint32_t)1 << (BitIdx % RawDataWidth))", {"BitIdx": "u32"}, None, lambda m, v: And(v != 0, v & 0x80000000 == 0), ("% RawDataWidth", "% 32"), "raw payload never sets the bit-31 tag")
V("slots_word_single_bit", SM, CS, "((uint64_t)1 << (BitIdx % 64))", {"BitIdx": "u32"}, None, lambda m, v: And(v != 0, v & (v-1) == 0), ("% 64", "% 65"), "exactly one slot bit is set per root")
for sl in (8, 4):
    C(f"slots_alignment_guard_{sl}", SM, CS, "if (Offset % SlotSize", {"Offset": "s64", "SlotSize": (sl, "s32")}, None, lambda m, c, sl=sl: c == (m.a("Offset") & (sl-1) != 0), ("!= 0", "> 0"), f"negative and positive offsets rejected iff not {sl}-byte aligned")
def dec(sl):
    def build(m):
        X, O = m.var("MaxOffset"), m.var("Offset"); m.set("SlotSize", sl, "s32"); m.set("Data . SlotSize", sl, "s32")
        m.pre += [O <= X, X < (1 << 31), O >= -(1 << 31), X - O < (1 << 31), (X - O) & (sl-1) == 0]
        m.set("Idx", Extract(31, 0, m.val("uint32_t BitIdx =", CS)), "u32"); m.set("BaseOffset", Extract(31, 0, X), "s32")
        return m.val("int32_t Off =") == Extract(31, 0, O)
    T(f"slots_decode_inverse_{sl}", SM, "emitCommentForSlots", ("BaseOffset - Idx", "BaseOffset + Idx"), f"BaseOffset - Idx*{sl} recovers the root offset", "- Idx -> + Idx", build)
dec(8); dec(4)
C("slots_run_limit", SM, CS, "if (Value >= (uint32_t)1 << 30", {"Value": "u32"}, None, lambda m, c: Implies(Not(c), (m.a("Value") | 0x40000000) & 0x3fffffff == m.a("Value")), ("<< 30", "<< 31"), "accepted run counts survive flag tagging")
def ccost(m):
    V = m.var("Value", "u32"); m.st.G["Buffer"] = []; m.set("RemainedBits", 0, "u32"); e = r32(m.ex(m.grab("getVarIntBitNumsForUInt(Value) + 2")))
    return paths(m.do("writeVarUint", P("Value").expr()), lambda s, g: 64*len(buf(s)) - rem(s) + 2 == e)
T("slots_run_cost_exact", SM, CS, ("+ 2", "+ 1"), "CompressedBitCnt charges two tag bits + emitted varint", "+ 2 -> + 1", ccost)
def pro(m):
    x = m.var("CS . second"); m.set("Data . SlotSize", 8, "s32"); m.pre += [x > -(1 << 31), x < (1 << 31), x & 7 == 0]
    return paths(m.exec(m.region("int Offset =", "-Offset;")), lambda s, g: And(s["Offset"] >= 0, 8*SignExt(32, s["Offset"]) == If(x < 0, -x, x)))
T("prologue_csr_offset_magnitude", SM, "setPrologueInfo", ("-Offset;", "Offset;"), "recorded callee-save slot = |offset|/8 >= 0", "-Offset -> Offset", pro)
def pss(m):
    x = m.var("FnInfo . StackSize", "u64"); m.var("Data . StackSize", "u64"); return paths(m.exec(m.region("if (FnInfo.StackSize", "FnInfo.StackSize; }")), lambda s, g: s["Data . StackSize"] == If(x == BitVecVal(-1, 64), BitVecVal(0, 64), x))
T("prologue_dynamic_size_sentinel", SM, "setPrologueInfo", ("Data.StackSize = 0", "Data.StackSize = UINT64_MAX"), "UINT64_MAX sentinel never reaches the encoder", "0 -> UINT64_MAX", pss)
C("callsite_pairs_even", SM, "parseCallsiteRefs", "if (CSI.RefPairs.size() % 2", {"CSI . RefPairs . size ( )": "u64"}, None, lambda m, c: c == (Extract(0, 0, m.a("CSI . RefPairs . size ( )")) == 1), ("% 2", "% 3"), "odd base/derived list always rejected")
PC = "prepareCompressedData"; col = {"Data . MaxBits . " + n: "u32" for n in "RegIdx SlotIdx LNIdx DerivedIdx SPRegIdx SPSlotIdx".split()}
V("item_row_byte_aligned", SM, PC, "uint32_t PaddingBits =", col, None, lambda m, v: URem(v + sum(m.a(k) for k in col), 8) == 0, ("(8 - ", "(7 - "), "callsite row width is a multiple of 8 bits")
V("item_row_padding_minimal", SM, PC, "uint32_t PaddingBits =", col, None, lambda m, v: ULT(v, 8), (")) % 8", ")) % 16"), "row padding < 8 bits")
C("format_choice_strictly_smaller", SM, PC, "if (EnableCompressedBitMap", {"Data . MaxBits . SlotBit": "u32", "WidthInfo . CompressedSlotBit": "u32", "Data . StackSize": "u64"}, None, lambda m, c: Implies(c, And(UGT(m.a("Data.MaxBits.SlotBit"), m.a("WidthInfo.CompressedSlotBit")), m.a("WidthInfo.CompressedSlotBit") != 0)), ("Data.MaxBits.SlotBit > ", "Data.MaxBits.SlotBit >= "), "compressed format only when strictly smaller")
C("format_choice_large_frames", SM, PC, "if (EnableCompressedBitMap", {"Data . StackSize": "u64"}, None, lambda m, c: Implies(c, UGT(m.a("Data.StackSize"), 1024)), ("> 1024", "> 1008"), "frames <= 1024 bytes always use the plain bitmap")
V("slot_column_covers_max_index", SM, PC, "Data.MaxBits.SlotBit =", {"WidthInfo . SlotBitIdx": "u32"}, lambda m: [ULT(m.a("WidthInfo.SlotBitIdx"), 1 << 31)], lambda m, v: ULT(m.a("WidthInfo.SlotBitIdx"), v), ("+ 1", "+ 0"), "largest slot index < column width")
def bob(m):
    m.var("StackSlot . BaseOffset", "s32"); b = r32(m.pure("getMinBytesForInt", [P("StackSlot.BaseOffset").expr()], m.st)); m.set("WidthInfo . BaseOffsetBytes", b, "u32"); v = m.val("Data.MaxBits.BaseOffset =")
    return Or(v == 8, v == 16, v == 32)
T("baseoffset_column_decodable", SM, PC, ("* 8", "* 4"), "BaseOffset width is one readBitsAsInt accepts (8/16/32)", "* 8 -> * 4", bob)
def reg(m):
    m.var("DwarfRegNum", "u32"); m.var("isAArch64()"); m.set("MaxRegIdx", Extract(31, 0, m.val("unsigned MaxRegIdx =")), "u32")
    return Implies(Not(m.cond("if (DwarfRegNum > MaxRegIdx")), ULT(m.a("DwarfRegNum"), 32))
T("ref_register_fits_mask", SM, "parseRegOperand", ("? 31 : 15", "? 32 : 15"), "accepted GC register number < 32 so 1u<<Reg is defined", "31 -> 32", reg)
V("ref_register_single_bit", SM, "addItemInfo", "1u << Loc.Reg", {"Loc . Reg": "u32"}, lambda m: [ULT(m.a("Loc.Reg"), 32)], lambda m, v: And(v != 0, v & (v-1) == 0), ("1u", "2u"), "each GC register owns one mask bit")
def mln(m):
    a, b = m.var("MaxLN", "u32"), m.var("LineNumber . LN", "u32"); v = m.ex(m.grab("(MaxLN > LineNumber.LN) ? MaxLN : LineNumber.LN"))[0]; return And(UGE(v, a), UGE(v, b), Or(v == a, v == b))
T("line_column_is_maximum", SM, PC, (">", "<"), "MaxLN is the least upper bound of recorded lines", "> -> <", mln)
def ebuf(goal, id, mut, vc):
    def build(m):
        x, R = m.var("Value", "u64"), m.var("RemainedBits", "u32"); m.pre += [ULE(R, 63), Implies(R != 0, LShR(x, 64 - ZeroExt(32, R)) == 0)]
        return paths(m.exec(m.region("int32_t UsedBits =", "UsedBits -= 8; }")), lambda s, g: goal(s, x, R))
    T(id, SM, "emitBufferContent", mut, vc, f"{mut[0]!r} -> {mut[1]!r}", build)
ebuf(lambda s, x, R: And(8*len(s.fx) >= 64 - R, 8*len(s.fx) < 64 - R + 8), "flush_byte_count", ("UsedBits > 0", "UsedBits > 8"), "ceil(UsedBits/8) bytes are flushed")
ebuf(lambda s, x, R: Sum([BitVecVal(0, 64)] + [conv(b, U64)[0] << 8*i for i, (b, _) in enumerate(s.fx)]) == x, "flush_little_endian_exact", ("Value >>= 8", "Value >>= 4"), "flushed bytes reassemble the last word")
C("liveout_mask_bit", SM, "parseRegisterLiveOutMask", "if ((Mask[Reg / 32]", {"Mask [ Reg / 32 ]": "u32", "Reg": "u32"}, None, lambda m, c: c == (Extract(0, 0, LShR(m.a("Mask[Reg / 32]"), m.a("Reg") & 31)) == 1), ("Reg % 32", "Reg % 31"), "register-mask test reads bit Reg mod 32")
C("large_constant_pooled", SM, "recordStackMapOpers", "if (Loc.Type == Location::Constant && !isInt", {}, None, lambda m, c: Implies(And(Not(c), m.a("Loc.Type") == m.lit("Location::Constant")), SignExt(32, Extract(31, 0, m.a("Loc.Offset"))) == m.a("Loc.Offset")), ("isInt<32>", "isInt<33>"), "inline constants sign-extend from 32 bits losslessly")
C("callsite_u16_counts", SM, "emitCallsiteEntries", "if (CSLocs.size() > UINT16_MAX", {"CSLocs . size ( )": "u64", "LiveOuts . size ( )": "u64"}, None, lambda m, c: Implies(Not(c), And(ULE(m.a("CSLocs.size()"), 65535), ULE(m.a("LiveOuts.size()"), 65535))), ("||", "&&"), "both 16-bit record counters are lossless")
V("statepoint_stackptr_index_pairs", SM, "getNumStackPtrsIdx", "return (CurIdx", {"CurIdx": "u32", "StructArgSize": "u32"}, lambda m: [ULT(m.a("StructArgSize"), 1 << 20), ULT(m.a("CurIdx"), 1 << 20)], lambda m, v: LShR(v - m.a("CurIdx") - 1, 1) == m.a("StructArgSize"), ("2 *", "1 *"), "skips two operands per struct-arg entry")
V("statepoint_structarg_index_pairs", SM, "getNumStructArgEntriesIdx", "return (CurIdx", {"CurIdx": "u32", "GCMapSize": "u32"}, lambda m: [ULT(m.a("GCMapSize"), 1 << 20), ULT(m.a("CurIdx"), 1 << 20)], lambda m, v: And(LShR(v - m.a("CurIdx") - 1, 1) == m.a("GCMapSize"), Extract(0, 0, v - m.a("CurIdx") - 1) == 0), ("+ 1 +", "+ 2 +"), "skips ConstantOp plus two operands per GC-map pair")
V("array_root_offsets_aligned", SM, "processArrayType", "RefOffset + Index * getCJSlotSize(*this)", {"RefOffset": "s64", "Index": "u64", "getCJSlotSize ( * this )": (8, "u32")}, lambda m: [ULT(m.a("Index"), 1 << 28), m.a("RefOffset") > -(1 << 31), m.a("RefOffset") < 1 << 31], lambda m, v: And(v >= m.a("RefOffset"), (v - m.a("RefOffset")) & 7 == 0), ("* get", "+ get"), "unsigned index arithmetic is exact for negative frame offsets")
def lanes(m):
    m.var("RefOffset"); i = m.var("Index", "u32"); m.set("SlotSize", 8, "s32"); m.pre += [ULT(i, 1 << 16)]; t = m.grab("RefOffset + static_cast<int64_t>(Index) * SlotSize"); a = m.ex(t)[0]; m.set("Index", i + 1, "u32")
    return m.ex(t)[0] - a == 8
T("vector_root_lanes_disjoint", SM, "processVectorType", ("* SlotSize", "+ SlotSize"), "adjacent GC vector lanes are exactly one slot apart", "* SlotSize -> + SlotSize", lanes)
C("comment_slot_bit_test", SM, "emitCommentForSlots", "if (SlotBit &", {"SlotBit": "u64", "Idx": "u32"}, lambda m: [ULT(m.a("Idx"), 64)], lambda m, c: c == (Extract(0, 0, LShR(m.a("SlotBit"), ZeroExt(32, m.a("Idx")))) == 1), ("(uint64_t)1", "(uint64_t)2"), "decoder tests bit Idx of the 64-bit word")
C("comment_csr_bit_test", SM, "emitCommentForPrologueAndStackMapItemHeader", "if (CalleeSaveReg &", {"CalleeSaveReg": "u32", "I": "u32"}, lambda m: [ULT(m.a("I"), 32)], lambda m, c: c == (Extract(0, 0, LShR(m.a("CalleeSaveReg"), m.a("I"))) == 1), ("1u", "2u"), "callee-save decoder tests bit I")

# ---- CJMetadata.cpp
def uleb(goal):
    def build(m):
        x = m.var("Val", "u64"); m.st.G["Result"] = []
        return paths(m.exec(), lambda s, g: goal([Extract(7, 0, b) for b in s.G["Result"]], x))
    return build
T("uleb_decode_exact", MD, "ulebEncodeSignleStr", ("Val >>= 7", "Val >>= 8"), "sum((byte&0x7f)<<7i) == Val for all uint64", ">>= 7 -> >>= 8", uleb(lambda b, x: Sum([BitVecVal(0, 64)] + [ZeroExt(56, y & 0x7f) << 7*i for i, y in enumerate(b)]) == x))
T("uleb_continuation_bits", MD, "ulebEncodeSignleStr", ("0x80", "0x40"), "0x80 set on every byte except the last", "0x80 -> 0x40", uleb(lambda b, x: And([Extract(7, 7, y) == (1 if i < len(b)-1 else 0) for i, y in enumerate(b)])))
sq = {"std::sqrt ( TotalSize / 10 ) * 10": "u32"}
F("dict_split_range", MD, "getStrPoolDictSplitSize", dict(sq, TotalSize="u32"), None, lambda m, s, r: And(UGE(r[0], 1000), ULE(r[0], 5000)), (">= StrPoolDictSplitMaxSize", "== StrPoolDictSplitMaxSize"), "split size in [1000,5000], never a zero divisor")
F("dict_split_hundreds", MD, "getStrPoolDictSplitSize", dict(sq, TotalSize="u32"), None, lambda m, s, r: URem(r[0], 100) == 0, ("DesiredSize / 100 * 100", "DesiredSize"), "split size is a multiple of 100")
SZ = "SplitedMangledStr . Items . size ( )"
V("dict_label_count", MD, "emitStringPoolDictTable", "uint32_t NumDicts =", {SZ: "u64", "StrPoolDictSplitSize": (1000, "u32")}, lambda m: [UGE(m.a(SZ), 1), ULT(m.a(SZ), 1 << 20)], lambda m, v: And(ULT(1000*(v-1), m.a(SZ)), UGE(1000*v, m.a(SZ))), ("+ 1", "+ 0"), "offset table has exactly ceil(n/split) entries")
def dig(m): c = m.var("C", "s8"); return tobool(m.ex(m.grab("return"))) == And(c >= 48, c <= 57)
T("mangled_digit_class", MD, "isCurrentCharDigit", ("<= '9'", "< '9'"), "exactly ASCII 0-9 for signed char", "<= '9' -> < '9'", dig)
C("mangled_substr_in_bounds", MD, "splitStr", "if (IdentifyLen > StrLen - CurIdx", {"IdentifyLen": "u32", "StrLen": "u32", "CurIdx": "u32"}, lambda m: [ULE(m.a("CurIdx"), m.a("StrLen"))], lambda m, c: Implies(Not(c), ULE(zx(m.a("CurIdx")) + zx(m.a("IdentifyLen")), zx(m.a("StrLen")))), ("StrLen - CurIdx", "StrLen"), "CurIdx + IdentifyLen <= StrLen without wrap")
C("global_root_scalar_aligned", MD, "processAggregateTypeOffsets", "if (BaseOff % PtrSize", {"BaseOff": "u64", "PtrSize": (8, "u32")}, None, lambda m, c: Implies(Not(c), m.a("BaseOff") & 7 == 0), ("!= 0", "== 1"), "accepted global root offset is pointer aligned")
C("global_root_lane_aligned_ilp32", MD, "processAggregateTypeOffsets", "if (Off % PtrSize", {"Off": "u64", "PtrSize": (4, "u32")}, None, lambda m, c: Implies(Not(c), m.a("Off") & 3 == 0), ("!= 0", "== 3"), "accepted vector lane root offset is 4-byte aligned")
C("global_constant_skip", MD, "recordGlobalVariable", "if (GV->isConstant() && !GV", {}, None, lambda m, c: Implies(c, And(m.b("GV->isConstant()"), Not(m.b("GV->isExternallyInitialized()")))), ("&& !", "&& "), "only truly immutable globals are dropped from GC roots")
