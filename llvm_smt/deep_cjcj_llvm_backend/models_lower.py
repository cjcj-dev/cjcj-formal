"""GC-info bitmaps, stack-pointer tracking, barrier bounds, AArch64/X86 frame lowering theorems."""
from models_encode import *
from models_encode import T, C, V, F, zx
GCI = "llvm/lib/IR/CJStructTypeGCInfo.cpp"; SP = "llvm/lib/CodeGen/CJStackPointerInserter.cpp"; BL = "llvm/lib/CodeGen/CJBarrierLowering.cpp"
FV = "llvm/lib/CodeGen/CJFrameSymmetryVerifier.cpp"; A64 = "llvm/lib/Target/AArch64/CangjieAArch64AsmPrinter.cpp"; X86 = "llvm/lib/Target/X86/CangjieX86MCInstLower.cpp"
SSC = "llvm/include/llvm/CodeGen/CangjieStackSizeCheck.h"
def B(m, s): return tobool(m.ex(m.grab(s)))
def G(id, f, sym, types, body, mut, vc):
    """types: atom typing; body(m) builds the goal from any number of extracted fragments."""
    def build(m):
        for k, t in types.items(): m.set(k, t[0], t[1]) if isinstance(t, tuple) else m.var(k, t)
        return body(m)
    T(id, f, sym, mut, vc, f"{mut[-2]!r} -> {mut[-1]!r}", build)
def one(v): return And(v != 0, v & (v-1) == 0)
def pre(m, *p): m.pre += list(p); return True
even = lambda x: Extract(0, 0, x) == 0
# GC info
for i, (fn, md, st, sense) in enumerate([("lookupParamLayoutMD", "MD", "if (!MD ||", 0), ("updateParamLayoutMD", "OldMD", "if (OldMD && (", 1), ("remapParamLayoutMD", "OldMD", "if (!OldMD ||", 0)]):
    a = md + "->getNumOperands()"
    G("gctib_" + fn.replace("ParamLayoutMD", "") + "_pairs_even", GCI, fn, {a: "u32"}, lambda m, a=a, st=st, sense=sense: Implies(m.cond(st) if sense else Not(m.cond(st)), even(m.a(a))), ("% 2", "% 3"), "operand I+1 always exists when walking (index, layout) pairs")
FB = "CJStructTypeGCInfo.fillBMInfo"
for v in ("LaneOff", "BaseOff"):
    G(f"gctib_{v.lower()}_pointer_aligned", GCI, FB, {v: "u64", "PtrSize": (8, "u32")}, lambda m, v=v: Implies(Not(m.cond(f"if ({v} % PtrSize")), m.a(v) & 7 == 0), (v + " % PtrSize != 0", v + " % PtrSize == 1"), f"accepted {v} indexes a whole bitmap word")
NA = "CJStructTypeGCInfo.insertNonArrayTypeGCInfo"
for w in (8, 4):
    def wc(m, w=w):
        s = m.a("SizeInBytes"); pre(m, ULT(s, 1 << 40)); v = m.ex(m.grab("(SizeInBytes + static_cast<uint64_t>(PtrSize) - 1) / PtrSize"))[0]
        return And(UGE(v*w, s), ULT(v*w, s + w))
    G(f"gctib_word_count_ceil_{w}", GCI, NA, {"SizeInBytes": "u64", "PtrSize": (w, "u32")}, wc, ("- 1) / PtrSize", "- 2) / PtrSize"), f"bitmap covers every {w}-byte word, no spare word")
def ali(m):
    x, a = m.a("AlignSize"), m.a("STAlign"); pre(m, one(a), ULE(a, 1 << 20), ULT(x, 1 << 40)); v = m.ex(m.grab("(AlignSize + STAlign - 1) & (~(STAlign - 1))"))[0]
    return And(v & (a-1) == 0, UGE(v, x), ULT(v, x + a))
G("gctib_struct_size_rounding", GCI, NA, {"AlignSize": "u64", "STAlign": "u64"}, ali, ("(~(STAlign", "((STAlign"), "size rounds up to the next power-of-two alignment")
G("gctib_inline_tag_disjoint", GCI, "CommonBitmap.insertBitMapU64", {"I": "u32"}, lambda m: And(pre(m, ULT(m.a("I"), 63)), m.ex(m.grab("(uint64_t)1 << I"))[0] & m.ex(m.grab("(uint64_t)1 << 63"))[0] == 0), ("1 << 63", "1 << 62"), "inline-bitmap tag never collides with a payload bit (I<63)")
G("gctib_inline_length_limit", GCI, "CommonBitmap.getOrInsertBitMap", {"BMStr.length()": "u64"}, lambda m: Implies(m.cond("if (BMStr.length() < 64"), ULE(m.a("BMStr.length()"), 63)), ("< 64", "<= 64"), "inline form only when payload leaves bit 63 free")
G("gctib_gv_bit_in_byte", GCI, "CommonBitmap.insertBitMapGV", {"I": "u32"}, lambda m: (lambda v: And(one(v), ULE(v, 128)))(m.ex(m.grab("1 << (I % 8)"))[0]), ("% 8", "% 9"), "each reference sets one bit of its own byte")
G("gctib_gv_flush_boundary", GCI, "CommonBitmap.insertBitMapGV", {"I": "u32"}, lambda m: m.cond("if ((I + 1) % 8") == (m.a("I") & 7 == 7), ("(I + 1)", "(I + 0)"), "byte emitted exactly after its eighth bit")
G("gc_reference_addrspace", GCI, "containsReferenceType", {"Ty->getPointerAddressSpace()": "u32"}, lambda m: B(m, "return Ty->getPointerAddressSpace()") == (m.a("Ty->getPointerAddressSpace()") == 1), ("== 1", "!= 0"), "only addrspace(1) pointers are GC references")
# stack pointer inserter
def ov(m):
    s, z, o = m.a("Start"), m.a("Size"), m.a("Offset"); L = 1 << 40; pre(m, s > -L, s < L, o > -L, o < L, z > 0, z < L); k = BitVec("k", 64)
    c = m.cond("if (Start >= Offset + 8"); return And(Implies(And(k >= 0, k < z, s + k >= o, s + k < o + 8), Not(c)), Implies(Not(c), And(s < o + 8, o < s + z)))
G("argslot_overlap_exact", SP, "findPointerArgFI", {"Start": "s64", "Size": "s64", "Offset": "s64"}, ov, ("Start >= Offset + 8", "Start > Offset + 8"), "object kept iff some byte lies in [Offset, Offset+8)")
G("argslot_offset_aligned", SP, "canAlignStackPtrSlot", {"ByteOffset": "s64"}, lambda m: Implies(Not(m.cond("if (ByteOffset % 8")), m.a("ByteOffset") & 7 == 0), ("ByteOffset % 8", "ByteOffset % 4"), "misaligned slot offset (either sign) rejected")
G("argslot_absolute_aligned", SP, "canAlignStackPtrSlot", {"ByteOffset": "s64", "MFI.getObjectOffset(FI)": "s64"}, lambda m: Implies(B(m, "return (MFI.getObjectOffset"), (m.a("MFI.getObjectOffset(FI)") + m.a("ByteOffset")) & 7 == 0), (") % 8", ") % 4"), "frame-relative root address is 8-byte aligned")
PA = "parseFuncArgPointers"; TS = "DL.getTypeSizeInBits(Ty).getFixedValue()"
G("arg_slot_count_ceil", SP, PA, {TS: "u64"}, lambda m: (lambda v, b: And(pre(m, ULT(b, 1 << 20)), UGE(v*64, b), ULT(v*64, b + 64)))(conv((m.val("unsigned Slots ="), U32), U64)[0] if m.val("unsigned Slots =").size() == 32 else m.val("unsigned Slots ="), m.a(TS)), ("64)", "32)"), "argument occupies ceil(bits/64) registers")
G("arg_gpr_even_pair", SP, PA, {"GPR": "u32"}, lambda m: (lambda v: And(pre(m, ULT(m.a("GPR"), 64)), even(v), UGE(v, m.a("GPR") if v.size() == 32 else ZeroExt(32, m.a("GPR"))), ULE(v, (m.a("GPR") if v.size() == 32 else ZeroExt(32, m.a("GPR"))) + 1)))(m.ex(m.grab("alignTo(GPR, 2)"))[0]), ("2", "3"), "16-aligned argument starts at an even GPR")
G("arg_gpr_fit_exact", SP, PA, {"GPR": "u32", "Slots": "u32", "Regs.size()": "u64"}, lambda m: And(pre(m, ULT(m.a("GPR"), 64), ULT(m.a("Slots"), 1 << 20), ULT(m.a("Regs.size()"), 64)), m.cond("if (GPR + Slots <=") == ULE(zx(m.a("GPR"), 64) + zx(m.a("Slots"), 64), m.a("Regs.size()"))), ("<=", "<"), "argument stays in registers iff all its slots fit")
G("arg_stack_offset_aligned", SP, PA, {"StackOffset": "u64", "StackAlign": (16, "u64")}, lambda m: (lambda v, x: And(pre(m, ULT(x, 1 << 40)), v & 15 == 0, UGE(v, x)))(m.ex(m.grab("alignTo(StackOffset, StackAlign)"))[0], m.a("StackOffset")), ("alignTo", "alignDown"), "stack argument offset never moves backwards")
D = {"DwarfRegNum": "s32"}
G("x86_trackable_excludes_frame_regs", SP, "isTrackableSPReg", D, lambda m: Implies(B(m, "return DwarfRegNum <= 15"), And(m.a("DwarfRegNum") <= 15, m.a("DwarfRegNum") != 6, m.a("DwarfRegNum") != 7)), ("!= 6", "!= 5"), "RBP(6)/RSP(7) never tracked as GC-visible GPR")
G("a64_trackable_excludes_fp_lr_sp", SP, "isTrackableSPReg", D, lambda m: Implies(B(m, "return DwarfRegNum <= 28"), m.a("DwarfRegNum") < 29), ("<= 28", "<= 29"), "x29/x30/sp never tracked")
def ist(m):
    i, p, z = m.a("Imm"), m.a("CurPos"), m.a("StructSize"); pre(m, p >= 0, p < 1 << 40, z > 0, z < 1 << 40)
    return Implies(Not(m.cond("if (Imm < CurPos")), And(i >= p, i < p + z))
G("struct_field_probe_in_bounds", SP, "isPointerInStruct", {"Imm": "s64", "CurPos": "s64", "StructSize": "u64"}, ist, (">= StructSize", "> StructSize"), "accepted offset lies inside [CurPos, CurPos+size)")
G("array_field_probe_aligned", SP, "isPointerInArray", {"Imm": "s64", "CurPos": "s64", "PtrSize": (8, "u64")}, lambda m: B(m, "return static_cast<uint64_t>(Imm - CurPos) % PtrSize") == ((m.a("Imm") - m.a("CurPos")) & 7 == 0), ("== 0", "!= 1"), "only exact pointer boundaries count as roots")
lt = {"UOff": "u64", "Count": "u64", "ElemSize": (24, "u64")}
G("alloca_probe_in_bounds", SP, "isPointerByLocalStack", lt, lambda m: And(pre(m, ULT(m.a("UOff"), 1 << 32), ULT(m.a("Count"), 1 << 32)), Implies(Not(m.cond("if (Count == 0")), ULT(m.a("UOff"), 24*m.a("Count")))), (">= Count", "> Count"), "offset lies inside the alloca array (24-byte element)")
G("alloca_element_offset_reduced", SP, "isPointerByLocalStack", lt, lambda m: ULT(m.val("uint64_t ElemOff ="), 24), ("UOff % ElemSize", "UOff / ElemSize"), "element-relative offset < element size")
G("tracked_slot_last_byte", SP, "overlapsTrackedSlot", {"SlotByteOff": "s64", "AccessByteOff": "s64"}, lambda m: And(pre(m, m.a("SlotByteOff") < 1 << 40, m.a("SlotByteOff") > -(1 << 40)), m.ex(m.grab("SlotByteOff + 8 > AccessByteOff"))[0] == B(m, "SlotByteOff + 8 > AccessByteOff") if False else B(m, "SlotByteOff + 8 > AccessByteOff") == (m.a("SlotByteOff") + 7 >= m.a("AccessByteOff"))), ("+ 8", "+ 4"), "access touching any of the 8 slot bytes kills it")
G("stackcheck_mask_sets_one", SP, "placeStackCheck", {"Reg": "u32"}, lambda m: one(m.ex(m.grab("1u << (Reg % 32)"))[0]), ("1u", "3u"), "live-in preservation sets exactly one register")
G("stackcheck_mask_clears_one", SP, "placeStackCheck", {"(*AI).id()": "u32"}, lambda m: one(~m.ex(m.grab("~(1u << ((*AI).id() % 32))"))[0]), ("~(1u", "(1u"), "alias clearing removes exactly one register")
for fn in ("getLoadStackOffset", "getStoreStackOffset"):
    G(f"a64_{fn[3:].lower()}_scaled", SP, "" + fn, {"MI.getOperand(2).getImm()": "s64"}, lambda m: And(pre(m, m.a("MI.getOperand(2).getImm()") >= 0, m.a("MI.getOperand(2).getImm()") < 4096), LShR(m.ex(m.grab("MI.getOperand(2).getImm() * 8"))[0], 3) == m.a("MI.getOperand(2).getImm()")), ("* 8", "* 4"), "byte offset is 8 * uimm12")
# barrier lowering
GA = "getArrayAllocationBytes"
for e in (8, 4):
    def arr(m, e=e):
        n = m.ex("Length->getZExtValue()")[0]; c = B(m, "Length->getValue().ugt((UINT64_MAX - HeaderBytes) / ElementBytes)")
        return Implies(Not(c), ULE(zx(n)*e + 16, BitVecVal(2**64-1, 128)))
    G(f"array_bytes_no_overflow_elt{e}", BL, GA, {"HeaderBytes": (16, "u64"), "ElementBytes": (e, "u64")}, arr, ("(UINT64_MAX - HeaderBytes)", "UINT64_MAX"), f"Header + Length*{e} fits uint64 past the guard")
K = "CangjieRuntimeLayout::ArrayInitSegmentSize"
G("array_known_zero_segment", BL, "getBoundedArrayAllocationBytes", {"Bytes": "u64", K: "u64"}, lambda m: ULE(m.ex(m.grab("return"))[0], m.a(K)), ("<=", ">="), "claimed pre-zeroed extent never exceeds one init segment")
AS = "isAllocationSlotStore"; at = {"Offset": "s64", "Bytes": "u64", "SlotBytes": (8, "u64"), "HeaderBytes": (16, "u64")}
off = lambda m: m.a("Offset")
def slot(goal): return lambda m: Implies(B(m, "return Bytes >="), goal(m))
G("alloc_store_end_in_object", BL, AS, at, slot(lambda m: ULE(zx(off(m)) + 8, zx(m.a("Bytes")))), ("ule(Bytes - SlotBytes)", "ule(Bytes)"), "elided store writes entirely inside the allocation")
G("alloc_store_after_header", BL, AS, at, slot(lambda m: UGE(off(m), 16)), ("uge(HeaderBytes)", "uge(0)"), "elided store never targets the object header")
G("alloc_store_unknown_size", BL, AS, at, slot(lambda m: UGE(m.a("Bytes"), 24)), ("Bytes >= HeaderBytes + SlotBytes", "Bytes >= SlotBytes - SlotBytes"), "unknown (0) or tiny extent cannot wrap Bytes-SlotBytes")
G("alloc_field_strictly_inside", BL, "isAllocatedObjectField", {"Offset": "s64", "getAllocatedObjectBytes(Base)": "u64"}, lambda m: Implies(B(m, "return !Offset"), ULT(off(m), m.a("getAllocatedObjectBytes(Base)"))), ("ult", "ule"), "one-past-end address is not an object field")
GB = "isGEPInBoundedObject"; gt = {"Offset": "s64", "ObjBytes": "u64", "SlotBytes": (8, "u64")}
G("gep_const_offset_in_object", BL, GB, gt, lambda m: Implies(And(Not(m.cond("if (ObjBytes < SlotBytes")), B(m, "return !Offset.isNegative()")), ULE(zx(off(m)) + 8, zx(m.a("ObjBytes")))), ("ObjBytes < SlotBytes", "ObjBytes < SlotBytes - SlotBytes"), "ObjBytes-SlotBytes cannot wrap; slot stays inside")
G("gep_scaled_index_in_object", BL, GB, dict(gt, Idx="u64", Stride=(24, "u64")), lambda m: And(pre(m, UGE(m.a("ObjBytes"), 8), ULT(m.a("ObjBytes"), 1 << 32)), Implies(B(m, "Idx <= (ObjBytes - SlotBytes) / Stride"), ULE(zx(m.a("Idx"))*24 + 8, zx(m.a("ObjBytes"))))), ("(ObjBytes - SlotBytes)", "ObjBytes"), "Idx*Stride+Slot <= ObjBytes (24-byte stride, objects < 4 GiB)")
G("deref_extent_requires_liveness", BL, "getKnownSlotExtent", {"Bytes": "u64"}, lambda m: Implies(Or(m.b("CanBeNull"), m.b("CanBeFreed")), m.ex(m.grab("return"))[0] == 0), ("||", "&&"), "nullable or freeable pointer yields extent 0")
G("nonnull_recursion_bounded", BL, "condImpliesNonNull", {"Depth": "u32"}, lambda m: Implies(Not(m.cond("if (!Cond")), ULE(m.a("Depth"), 4)), ("> 4", "> 5"), "and/or walk recurses at most four levels")
# AArch64
AP = "AArch64AsmPrinter."
def split(size):
    def g(m):
        x = m.a(size); L, M_, S = [m.val(f"unsigned {n} =") for n in ("LargeNum", "MidNum", "SmallNum")]; f = lambda v: v if v.size() == 32 else Extract(31, 0, v)
        return And((f(L) << 24) + f(M_)*4096 + f(S) == x, ULT(f(M_), 4096), ULT(f(S), 4096))
    return g
G("a64_addsp_three_part_exact", A64, AP + "emitAddSP", {"AddSize": "u32"}, split("AddSize"), ("% (4096 * 4096) / 4096", "% (4096 * 2048) / 4096"), "large/mid/small immediates recompose the frame size")
G("a64_subsp_three_part_exact", A64, AP + "emitSubSP", {"RevertSize": "u32"}, split("RevertSize"), ("RevertSize % 4096", "RevertSize % 2048"), "revert size recomposes exactly")
G("a64_subsp_mid_uimm12", A64, AP + "emitSubSP", {"RevertSize": "u32"}, lambda m: ULT(m.val("unsigned MidNum ="), 4096), ("% (4096 * 4096) / 4096", "/ 4096"), "mid immediate encodable as uimm12, lsl 12")
EX = AP + "extendStackAndInsertFFIInfoForJmp"
def lo_hi(m):
    f = lambda v: v if v.size() == 32 else Extract(31, 0, v); l = f(m.ex(m.grab("CallFrameSize & 0xffff"))[0]); h = f(m.ex(m.grab("(CallFrameSize >> 16) & 0xffff"))[0]); return l, h, m.a("CallFrameSize")
G("a64_ffi_frame_movk_recompose", A64, EX, {"CallFrameSize": "u32"}, lambda m: (lambda l, h, x: l | (h << 16) == x)(*lo_hi(m)), (">> 16", ">> 15"), "MOVZ|MOVK rebuild the 32-bit frame size")
G("a64_ffi_frame_imm16", A64, EX, {"CallFrameSize": "u32"}, lambda m: (lambda l, h, x: And(ULE(l, 0xffff), ULE(h, 0xffff)))(*lo_hi(m)), ("& 0xffff", "& 0x1ffff"), "both halves encodable as imm16")
# X86
XP = "X86AsmPrinter."; PK = "MI.peekCJStackSize()"; b31 = lambda x: Extract(31, 31, x) == 1
G("x86_stackcmp_flag_size_split", X86, XP + "emitStackCmp", {PK: "u32"}, lambda m: And(m.cond("if ((MI.peekCJStackSize() >> 31)") == b31(m.a(PK)), m.val("unsigned AddSize =") | (m.a(PK) & 0x80000000) == m.a(PK)), ("0x7fffffff", "0x3fffffff"), "flag and 31-bit size partition the operand")
G("x86_stackcheck_flag", X86, XP + "emitCJStackCheck", {PK: "u32"}, lambda m: m.cond("if ((MI.peekCJStackSize() >> 31)") == b31(m.a(PK)), (">> 31", ">> 30"), "outline flag is bit 31")
G("x86_sofe_flag", X86, XP + "emitSOFECall", {"AddSize": "u32"}, lambda m: m.cond("if ((AddSize >> 31)") == b31(m.a("AddSize")), (">> 31", ">> 30"), "red-zone flag is bit 31")
G("x86_sofe_align_down", X86, XP + "emitSOFECall", {"AddSize": "u32", "Saved": "u32"}, lambda m: (lambda v, d: And(pre(m, UGE(m.a("AddSize"), m.a("Saved"))), v & 15 == 0, ULE(v, d), ULT(d - v, 16)))((lambda v: v if v.size() == 32 else Extract(31, 0, v))(m.ex(m.grab("alignDown(AddSize - Saved, 16u)"))[0]), m.a("AddSize") - m.a("Saved")), ("16u", "8u"), "unwound amount keeps 16-byte alignment (AddSize >= Saved)")
G("x86_stackgrow_flag", X86, XP + "emitStackGrow", {"NumBytes": "u32"}, lambda m: (m.ex(m.grab("((NumBytes >> 31) & 0x1)"))[0] != 0) == b31(m.a("NumBytes")), ("& 0x1", "& 0x2"), "grow flag is bit 31")
# frame verifier, stack limit
G("a64_step_shift_defined", FV, "FrameVerifier.stepAArch64", {"MI.getOperand(3).getImm()": "s64"}, lambda m: (lambda v: And(v >= 0, v < 64))(m.ex(m.grab("(MI.getOperand(3).getImm() & 0x3f)"))[0]), ("0x3f", "0x7f"), "decoded shifter immediate < 64")
G("x86_spillslot_operand_window", FV, "FrameVerifier.spillSlot", {"N": "u32"}, lambda m: Implies(Not(m.cond("if (!Scale")), UGE(m.a("N"), 4)), ("N < 4", "N < 2"), "operand indices N-4..N-1 are valid")
MX = "CangjieMaxStackSize"
G("stack_limit_reported", SSC, "checkCangjieStackSize", {"ReportedSize": "u64"}, lambda m: Implies(Not(m.cond("if (ReportedSize >=")), ULT(m.a("ReportedSize"), m.ex(MX)[0])), (">=", ">"), "accepted frame size strictly below the limit")
