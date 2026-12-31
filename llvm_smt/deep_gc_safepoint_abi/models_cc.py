"""Compiler-side theorems: lifetime/GC-root, statepoint/layout ABI, PEA, loop versioning, small powers."""
from engine import *
from models_z import onehot
from models_obj import FIELDS, layout
MODELS = []
def M(id, srcs, thm, mut, say): MODELS.append((id, srcs, thm, mut, say))
A, O, N, Im = z3.And, z3.Or, z3.Not, z3.Implies
class V:
    """Opaque host object: attributes are fields or callables."""
    def __init__(s, **k): s.__dict__.update(k)
class LV:
    """An LLVM Value*: always non-null, carries its run-time value."""
    def __init__(s, v, ty=None): s.v, s.ty = v, ty
    def getType(s): return s.ty
# ---- (c) emitBoundsCheckGuard: interpret the IR it builds ------------------
PRED = {"ULT": z3.ULT, "ULE": z3.ULE, "UGT": z3.UGT, "UGE": z3.UGE, "SLT": lambda a, b: a < b, "SLE": lambda a, b: a <= b, "SGT": lambda a, b: a > b, "SGE": lambda a, b: a >= b, "NE": lambda a, b: a != b, "EQ": lambda a, b: a == b}
class IRB:
    def __getattr__(s, n):
        if n.startswith("CreateICmp") and n[10:] in PRED: return lambda a, b, *_: LV(PRED[n[10:]](a.v, b.v))
        raise Unsupported("IRBuilder." + n)
    def CreateFreeze(s, v, *_): return v
    def CreateICmp(s, p, a, b, *_): return LV(PRED[p](a.v, b.v))
    def CreateAdd(s, a, b, *_): return LV(a.v + b.v)
    def CreateSub(s, a, b, *_): return LV(a.v - b.v)
    def CreateAnd(s, a, b, *_): return LV(A(a.v, b.v))
    def CreateNot(s, a, *_): return LV(N(a.v))
    def CreateSelect(s, c, a, b, *_): return LV(z3.If(c.v, a.v, b.v))
    def GetInsertBlock(s): return V(getModule=lambda: None)
    def CreateCall(s, f, a, *_): return f(*a)
    def CreateExtractValue(s, p, i, *_): return p[i]
def guard(r, w, **c):
    ty = V(getIntegerBitWidth=lambda: w); ln = z3.BitVec("len", w); mk = lambda v: LV(v if z3.is_expr(v) else z3.BitVecVal(v, w))
    ov = {"u": lambda a, b: [LV(a.v + b.v), LV(N(z3.BVAddNoOverflow(a.v, b.v, False)))], "s": lambda a, b: [LV(a.v + b.v), LV(N(A(z3.BVAddNoOverflow(a.v, b.v, True), z3.BVAddNoUnderflow(a.v, b.v))))]}
    r.host.update({"isa": lambda t, x: False, "ConstantInt::get": lambda t, v: mk(v), "APInt::getSignedMaxValue": lambda b: z3.BitVecVal(2 ** (w - 1) - 1, w), "APInt::getMaxValue": lambda b: z3.BitVecVal(2 ** w - 1, w),
                   "m_Zero": lambda: "zero", "match": lambda v, p: v.v == 0, "Intrinsic::uadd_with_overflow": "u", "Intrinsic::sadd_with_overflow": "s", "Intrinsic::getOrInsertDeclaration": lambda m, n, t: ov[n]})
    return r.call("emitBoundsCheckGuard", IRB(), V(**c), LV(ln, ty)).v, ln
def loop(cont, header, check, w=32):
    """k-th execution of the check is reached iff every earlier continue-comparison held (closed form of the unit-step IV)."""
    def t(r):
        # Bijective re-parameterisation (no generality lost): limit = first + dist, init = base -/+ off.
        li, dist, base, off, k = z3.BitVecs("linit dist base off k", w); nx, sub = r.branch(z3.Bool("comparesNext")), r.branch(z3.Bool("offIsSub"))
        first = li + 1 if nx and not header else li; lm = first + dist; init = base + off if sub else base - off
        g, ln = guard(r, w, IndexMax=None, LatchInit=LV(li), LatchLimit=LV(lm), Init=LV(init), Offsets=[V(first=LV(off), second=sub)], IsHeaderExit=header, ComparesNext=nx, ContinuePred=cont, CheckPred=check)
        top = z3.BitVecVal(2 ** (w - 1) - 1 if cont[0] == "S" else 2 ** w - 1, w)
        def holds(j):  # all continue tests 0..j on the unit-step value first+j succeed
            if cont == "NE": return z3.ULT(j, lm - first)
            if cont[1:] == "LT": return A(PRED[cont](first, lm), z3.ULT(j, lm - first))
            return A(PRED[cont](first, lm), O(lm == top, z3.ULE(j, lm - first)))
        reached = holds(k) if header else O(k == 0, holds(k - 1))
        return Im(A(g, reached), PRED[check]((init - off if sub else init + off) + k, ln))
    t.som = True
    return t
FNG = "emitBoundsCheckGuard"
MU = {"ULT": ("B.CreateAnd(NoOv, InBounds", "B.CreateAnd(InBounds, InBounds"), "NE": ("B.CreateICmpULT(End, Len", "B.CreateICmpULE(End, Len"), "SLT": ("LastNonNeg, NoOv), InBounds", "LastNonNeg, LastNonNeg), InBounds"), "SGE": ("B.CreateAnd(StartOk, LastNonNeg), NoOv", "B.CreateAnd(StartOk, LastNonNeg), StartOk")}
for cont in ("SLT", "ULT", "SLE", "ULE", "NE"):
    for hd in (True, False):
        for ck in ("ULT", "NE", "SLT", "SGE"):
            M(f"range_guard_{cont.lower()}_{'header' if hd else 'latch'}_{ck.lower()}", ("R",), loop(cont, hd, ck), ("R", FNG, *MU[ck]), f"guard true => every reached iteration passes the {ck} check ({cont} {'header' if hd else 'latch'} exit, i32)")
for cont in ("SLE", "ULE"):
    M(f"range_guard_{cont.lower()}_finite_loop", ("R",), loop(cont, True, "ULT", 64), ("R", FNG, "LoopFiniteOk ? B.CreateAnd(LoopFiniteOk, CheckOk", "LoopFiniteOk ? B.CreateAnd(CheckOk, CheckOk"), f"{cont} to the type maximum (infinite loop) is rejected (i64)")
for w in (32, 64):
    def t(r, w=w):
        ix, kz = z3.BitVecs("idx knownZero", w); mx = ~kz; r.assume(ix & kz == 0); r.assume(z3.ULE(mx, 0xFFFF)); g, ln = guard(r, w, IndexMax=LV(mx)); return Im(g, z3.ULT(ix, ln))
    M(f"range_knownbits_max_i{w}", ("R",), t, ("R", FNG, "CreateICmpULT(C.IndexMax, Len", "CreateICmpULE(C.IndexMax, Len"), f"KnownBits max < len => every index value in the loop is in bounds (i{w}, no wrap)")
# ---- (c) small constant powers --------------------------------------------
def power(e, signed, checked):
    """8-bit base; the reference is the exact integer power, tabulated over all 256 bases."""
    def t(r):
        x = z3.BitVec("x", 8); f = z3.BoolVal(False); lo, hi = (-128, 127) if signed else (0, 255)
        def mul(ir, k, l, a, b): return [a * b, N(A(z3.BVMulNoOverflow(a, b, signed), z3.BVMulNoUnderflow(a, b)) if signed else z3.BVMulNoOverflow(a, b, False))]
        ir = V(GetFalse=lambda: f, CreateOr=lambda a, b: O(a, b), CreateExtractValue=lambda p, i: p[z3.simplify(i.z).as_long()], CreateBinary=lambda k, a, b: a * b)
        r.host.update(ExprKind=V(MUL="mul"), GenerateOverflowCheckedFunc=mul, LLVMTypeOf=lambda v: 8, LLVMConstInt=lambda ty, v, s: z3.Extract(7, 0, v.z))
        v, ov = r.call("EmitSmallIntegerPower", ir, x, e, "lhs" if checked else None); rows_ = [(b, b ** e) for b in range(lo, hi + 1)]
        big = O(f, *[x == z3.BitVecVal(b, 8) for b, q in rows_ if not lo <= q <= hi]); value = A(*[Im(x == z3.BitVecVal(b, 8), v == z3.BitVecVal(q, 8)) for b, q in rows_])
        return A(value, ov == big) if checked else A(value, N(ov))
    return t
PWM = {0: ("EmitSmallIntegerPower", "1u64, 0", "0u64, 0"), 1: ("EmitSmallIntegerPower", "return (base, ir.GetFalse())", "return (ir.CreateBinary(ExprKind.MUL, base, base), ir.GetFalse())")}
for e in range(9):
    for sg in (True, False):
        mu = PWM.get(e) or (("EmitPowerProduct", "ir.CreateOr(earlierOverflow, ir.CreateExtractValue(pair, 1u32))", "ir.CreateExtractValue(pair, 1u32)") if e > 4 else ("EmitPowerProduct", "ir.CreateExtractValue(pair, 1u32)", "earlierOverflow"))
        M(f"power_{'s' if sg else 'u'}8_exp{e}_overflow_equiv", ("V",), power(e, sg, True), ("V", *mu), f"squaring chain x^{e}: value and overflow flag equal exact integer power ({'signed' if sg else 'unsigned'} 8-bit)")
for e in (2, 3, 5, 8): M(f"power_wrap8_exp{e}", ("V",), power(e, False, False), ("V", "EmitPowerProduct", "return (ir.CreateBinary(ExprKind.MUL, a, b), earlierOverflow)", "return (a, earlierOverflow)"), f"unchecked x^{e} equals x**{e} mod 2^8")
# ---- (c) PEA ---------------------------------------------------------------
def flags(r):
    txt = rows("cjcj", "llvm_passes/lib/Transforms/IPO/CJPartialEscapeAnalysis.cpp")[0]
    for m in re.finditer(r"^\s*(InfoEscaped\w+|Escape(?:Param|Global|Ret|Loop)) = 0x1 << (\d+)", txt, re.M): r.host[m[1]] = val(1 << int(m[2]), 32)
def loc(r): flags(r); return Obj("ObjectLocation", Escaped=z3.Bool("esc"), HasSelfReference=z3.Bool("selfref"), EscapeDepth=bv("depth", 32, True), EscapeState=bv("st", 32), InfoEscapeLoc=V(clear=lambda: None))
SIE = "setInfoEscaped"
def pea(id, thm, fn, old, new, say, srcs=("E",)): M("pea_" + id, srcs, thm, ("E", fn, old, new), say)
def t_mono(r): l = loc(r); d, s, e = l.EscapeDepth.z, l.EscapeState.z, l.Escaped; c = r.call(SIE, bv("i", 32, True), self=l); same = A(l.EscapeDepth.z == d, l.EscapeState.z == s, B(l.Escaped) == e); return A(l.EscapeDepth.z <= d, l.EscapeState.z & s == s, Im(e, B(l.Escaped)), Im(c.z == 0, same), Im(c.z != 0, N(same)))
pea("info_escape_monotone", t_mono, SIE, "EscapeDepth < i ||", "EscapeDepth > i ||", "escape lattice only descends and the change flag is exact")
def t_neg(r): l = loc(r); i = z3.BitVec("i", 32); r.call(SIE, I(i, True), self=l); return Im(O(i < 0, A(i == 0, z3.Bool("selfref"))), B(l.Escaped))
pea("negative_path_escapes", t_neg, SIE, "i < 0", "i < -1", "a negative dereference path (address taken) or self-reference always escapes")
def t_self(r): l = loc(r); r.assume(z3.Bool("selfref")); r.call(SIE, val(0, 32, True), self=l); return B(l.Escaped)
pea("self_reference_escapes", t_self, SIE, "i == 0 && HasSelfReference", "i == 0 && Escaped", "self-referential object at depth 0 is never stack-promoted")
def t_idem(r): l = loc(r); r.call(SIE, bv("i", 32, True), self=l); return r.call(SIE, bv("i", 32, True), self=l).z == 0
pea("info_escape_idempotent", t_idem, SIE, "EscapeState |= InfoEscapedDirect", "EscapeState |= InfoEscapedParam", "re-applying the same escape edge reports no change (fixpoint terminates)")
def t_ie(r): l = loc(r); i = z3.BitVec("i", 32); r.assume(l.EscapeDepth.z >= i); r.call(SIE, I(i, True), self=l); return O(B(l.Escaped), B(r.call("isInfoEscaped", self=l)))
pea("applied_edge_is_recorded", t_ie, "isInfoEscaped", "InfoEscapedDirect) != 0", "InfoEscapedDirect) == 0", "after an edge at reachable depth the location is escaped or info-escaped")
pea("global_escape_implies_escaped", lambda r: (lambda l: Im(B(r.call("isGlobalEscaped", self=l)), B(r.call("isEscaped", self=l))))(loc(r)), "isEscaped", "(EscapeParam | EscapeGlobal)", "EscapeParam", "globally escaped locations are never promotable")
pea("param_escape_implies_escaped", lambda r: (lambda l: Im(B(r.call("isEscapeParam", self=l)), B(r.call("isEscaped", self=l))))(loc(r)), "isEscaped", "(EscapeParam | EscapeGlobal)", "EscapeGlobal", "parameter-escaped locations are never promotable")
def klass(r):
    a, i, f = z3.Bool("attr"), z3.Bool("init"), bv("flags", 8); h = rows("cjcj", "llvm_passes/include/cjcj/Transforms/Scalar/CJFillMetadata.h")[0]; m = re.search(r"TF_HAS_FINALIZER\s*=\s*([^,\n]+)", h)
    r.host.update(CIT_FLAG=2, TF_HAS_FINALIZER=val(eval(m[1].split("//")[0].rstrip("uU ")), 64), cast=lambda t, x: x); v = V(getZExtValue=lambda: cast(f, 64))
    return a, i, f.z, V(hasAttribute=lambda n: a, hasInitializer=lambda: i, getInitializer=lambda: V(getAggregateElement=lambda n: v))
def t_fz(r): a, i, f, k = klass(r); return B(r.call("isFinalizableAllocation", k)) == O(a, A(i, f & r.const("TYPE_FLAG_HAS_FINALIZER").z != 0))
pea("finalizer_flag_matches_runtime", t_fz, "isFinalizableAllocation", "& TF_HAS_FINALIZER", "& (TF_HAS_FINALIZER >> 1)", "promotion blocker == attribute or the runtime's TYPE_FLAG_HAS_FINALIZER bit", ("E", "O"))
def t_fa(r): a, i, f, k = klass(r); return Im(a, B(r.call("isFinalizableAllocation", k)))
pea("finalizer_attribute_blocks", t_fa, "isFinalizableAllocation", "return true", "return false", "HasFinalizer attribute always blocks stack promotion")
def t_rnd(r): s = z3.BitVec("sz", 64); r.assume(z3.ULE(s, 1 << 20)); q = r.text("getAllocaType", r"ObjSize \+= ObjHead;\s*ObjSize = ", ObjSize=I(s)).z; return A(q & 7 == 0, z3.UGE(q, s), z3.ULT(q - s, 8))
pea("alloca_size_rounding", t_rnd, "getAllocaType", "(ObjSize + 7)", "(ObjSize + 3)", "stack object size is the least multiple of 8 covering header+payload")
def mod(r): w32, w, p = z3.Bool("wasm32"), z3.Bool("wasm"), bv("ptrsize", 32); r.assume(Im(w32, w)); r.assume(p.z == z3.If(w32, z3.BitVecVal(4, 32), z3.BitVecVal(8, 32))); r.host.update(isWasm32Module=lambda m: w32, isWasmModule=lambda m: w, sizeof=lambda t: 8); return w32, V(getDataLayout=lambda: V(getPointerSize=lambda n: p))
def hdr(fn, wn, on):
    def t(r): w32, m = mod(r); z = r.call(fn, m).z; r.fn("cjwTiSize"); r.fn("calculateArrayByteSize"); return A(Im(w32, z == r.const(wn).z), Im(N(w32), z == z3.Extract(31, 0, r.const(on).z)))
    return t
pea("object_header_matches_runtime", hdr("getObjectHeadSize", "CJW_OBJECT_HEADER_SIZE", "OBJECT_HEADER_SIZE"), "getObjectHeadSize", "return 8", "return 4", "PEA object header == wasm32 and native runtime headers", ("E", "T", "W", "O"))
pea("array_header_matches_runtime", hdr("getArrayHeadSize", "CJW_ARRAY_HEADER_SIZE", "ARRAY_HEADER_SIZE"), "getArrayHeadSize", "sizeof(uint64_t)", "4", "PEA array header == wasm32 and native runtime headers", ("E", "T", "W", "O"))
# ---- (a) CJGCLiveAnalysis --------------------------------------------------
class AP:
    def __init__(s, w, v=0, sg=False): w = z3.simplify(w.z).as_long() if isinstance(w, I) else w; s.v = cast(v, w, True).z
    def isNegative(s): return s.v < 0
    def getActiveBits(s): return I(sum([z3.If(z3.LShR(s.v, i) != 0, z3.BitVecVal(1, 32), z3.BitVecVal(0, 32)) for i in range(1, s.v.size())], z3.If(s.v != 0, z3.BitVecVal(1, 32), z3.BitVecVal(0, 32))))
    def getZExtValue(s): return cast(I(s.v), 64)
    def getValue(s): return s
    def sextOrTrunc(s, w): q = AP(8); q.v = cast(I(s.v, True), w).z; return q
    def zextOrTrunc(s, w): q = AP(8); q.v = cast(I(s.v), w).z; return q
def live(id, thm, fn, old, new, say): M("gclive_" + id, ("L",), thm, ("L", fn, old, new), say)
def cov(ps):
    def t(r):
        o, s, d = z3.BitVecs("off size delta", 64); f = o + d; x = lambda v: z3.ZeroExt(2, v);  # field = off + delta is a bijection
        r.assume(z3.ULE(x(o) + x(s), (1 << 64) - 1)); c = r.call("covers", I(f), val(ps, 32), self=Obj("GCWrite", Offset=I(o), Size=I(s)))
        return B(c) == A(z3.UGE(x(f), x(o)), z3.ULE(x(f) + ps, x(o) + x(s)))
    return t
for ps, o, nw in ((4, "Size - PtrSize", "Size"), (8, "Size >= PtrSize && ", ""), (16, "Field - Offset <=", "Offset - Field <=")): live(f"covers_exact_ptr{ps}", cov(ps), "covers", o, nw, f"covers() == whole {ps}-byte root slot inside the write, no wrap")
def t_cms(r): a = AP(128, bv("sz", 128)); r.host["dyn_cast"] = lambda t, x: x; v = r.call("getConstantMemorySize", a).z; return O(v == 0, z3.ZeroExt(64, v) == a.v)
live("constant_size_not_truncated", t_cms, "getConstantMemorySize", "<= 64", "<= 128", "a constant length is exact or 0 (unknown), never truncated")
def rng(w):
    def t(r):
        real = bv("real", w, True); size = z3.BitVec("size", 64)
        def strip(dl, off, nib): off.v = real.z; return V(isAI=True)
        r.host.update({"APInt": AP, "dyn_cast": lambda t, x: x, "std::nullopt": None, "std::numeric_limits::max": lambda: val(2 ** 64 - 1), "GCWrite": lambda a, b, c: V(AI=a, Offset=b, Size=c)})
        g = r.call("getGCWriteRange", V(getType=lambda: V(isPointerTy=lambda: True), stripAndAccumulateConstantOffsets=strip), I(size), V(getIndexTypeSizeInBits=lambda t: w), False)
        x = lambda v: z3.ZeroExt(2, v); ok = A(size != 0, real.z >= 0, z3.ULE(x(cast(real, 64).z) + x(size), (1 << 64) - 1))
        return N(ok) if g is None else A(ok, g.Offset.z == cast(real, 64).z, g.Size.z == size)
    return t
live("write_range_no_wrap", rng(64), "getGCWriteRange", "::max() - Begin", "::max()", "a recorded root write never wraps the address space (64-bit index)")
live("write_range_rejects_negative_offset", rng(32), "getGCWriteRange", "Offset.isNegative()", "false", "negative alloca offsets are never treated as root initialisation (32-bit index)")
# ---- (a) HomePlan / sret lifetime -------------------------------------------
HP = next(x["qualified"] for x in rows("cjcj", "packages/codegen/src/HomePlan.cj")[1] if x["qualified"].endswith("StartLifetime") and x["has_body"]).rsplit(".", 1)[0]
IB = next(x["qualified"] for x in rows("cjcj", "packages/codegen/src/IRBuilderCall.cj")[1] if x["qualified"].endswith("CreateSRetForUnknownSize") and x["has_body"]).rsplit(".", 1)[0]
b64 = z3.BitVecSort(64); KIND = z3.Function("kindOf", b64, z3.BitVecSort(32)); HASREF = z3.Function("containsRef", b64, z3.BoolSort()); STRUCT = 10
class Lst(list): add = list.append
class Pend(dict):
    def contains(s, k): return k in s
def lay(z_): return V(isNull=lambda: z_ == 0, toUIntNative=lambda: I(z_), z=z_)
def ty(p): return V(IsRef=lambda: z3.Bool(p + "IsRef"), IsTuple=lambda: z3.Bool(p + "Tuple"), IsStruct=lambda: z3.Bool(p + "Struct"), IsEnum=lambda: z3.Bool(p + "Enum"), IsGeneric=lambda: z3.Bool(p + "Generic"), p=p)
def plan(r):
    ev = []; r.host.update({"None": None, "Some": lambda x: x, "ArrayList": lambda t: Lst(), "BUILDER_LLVM_STRUCT_TYPE_KIND": STRUCT, "LLVMIsAAllocaInst": lambda s: V(isNull=lambda: N(s.isAlloca)), "LLVMGetAllocatedType": lambda s: lay(s.ty),
                            "LLVMGetTypeKind": lambda l: I(KIND(l.z)), "LLVMIsOpaqueStruct": lambda l: bv("opaque", 32), "LLVMConstNull": lambda t: "null", "GetLLVMContext": lambda: None})
    cg = V(GetArenaCGType=lambda t: V(GetSize=lambda: bv(t.p + "Size", 64, True), GetLLVMType=lambda: lay(z3.BitVec(t.p + "Layout", 64)), IsReference=lambda: z3.Bool(t.p + "IsRef"), slot=t.p))
    has = z3.Bool("hasLastUse"); h = Obj(HP, lastUses=V(get=lambda i: 7 if r.branch(has) else None), pendingEnds=Pend(), cgMod=cg, builder=V(IsTypeContainsRef=lambda l: HASREF(l.z)), EmitMarker=lambda n, s: ev.append((n, s)))
    return h, ev, V(id=1, ResultType=lambda: ty("res")), V(isAlloca=z3.Bool("isAlloca"), ty=z3.BitVec("allocTy", 64)), cg
SL = HP + ".StartLifetime"; GUARD = next(l.strip() for l in rows("cjcj", "packages/codegen/src/HomePlan.cj")[0].split("\n") if "SameLayout(HomeLayout(expr.ResultType())" in l and "return }" in l)
def home(id, thm, fn, old, new, say): M("lifetime_" + id, ("H",), thm, ("H", fn, old, new), say)
def start(prop):
    def t(r): h, ev, x, s, cg = plan(r); r.call(SL, x, s, self=h); return prop(h, ev, s)
    return t
home("start_requires_reffree_struct", start(lambda h, ev, s: not ev or A(KIND(s.ty) == STRUCT, N(HASREF(s.ty)))), SL, GUARD, "", "lifetime.start only on an alloca whose type is a ref-free struct (mutant = pre-f0dec73963)")
def t_mp(r): h, ev, x, s, cg = plan(r); r.assume(KIND(s.ty) != STRUCT); r.call(SL, x, s, self=h); return not ev
home("never_on_managed_pointer_slot", t_mp, SL, GUARD, "", "no lifetime.start on a managed-pointer sret slot (mutant = pre-f0dec73963)")
home("start_requires_alloca", start(lambda h, ev, s: not ev or s.isAlloca), SL, "if (unsafe { LLVMIsAAllocaInst(storage) }.isNull()) { return }", "", "markers never target caller-provided sret arguments")
home("start_requires_last_use", start(lambda h, ev, s: not ev or z3.Bool("hasLastUse")), SL, "?? return ()", "?? 7", "a home without a planned last use gets no marker")
home("start_is_paired_with_end", start(lambda h, ev, s: len(ev) == sum(len(v) for v in h.pendingEnds.values())), SL, "pendingEnds[last].add(storage)", "", "each lifetime.start queues exactly one lifetime.end at the last use")
home("reference_results_never_marked", start(lambda h, ev, s: not ev or N(z3.Bool("resIsRef"))), HP + ".HomeLayout", "valueTy.IsRef() || ", "", "reference-typed results never get a home marker")
home("home_layout_is_reffree", start(lambda h, ev, s: not ev or N(HASREF(s.ty))), HP + ".HomeLayout", "|| builder.IsTypeContainsRef(layout)", "", "aggregates containing references keep their entry initialisation")
home("zero_size_never_marked", start(lambda h, ev, s: not ev or z3.BitVec("resSize", 64) > 0), HP + ".HomeLayout", "<= 0", "< 0", "unsized or empty layouts never get markers")
home("same_layout_is_identity", start(lambda h, ev, s: not ev or s.ty == z3.BitVec("resLayout", 64)), HP + ".SameLayout", "l.toUIntNative() == r.toUIntNative()", "true", "marker implies allocated type is identical to the result layout")
def sret(r):
    """CreateSRetForUnknownSize followed by StartLifetime; returns (events, slot) in program order."""
    h, ev, x, s, cg = plan(r); REF = z3.BitVec("refType", 64); r.assume(KIND(REF) != STRUCT)
    def alloca(t, *a):
        z_ = t.z if hasattr(t, "z") else REF if t.slot == "ret" and r.branch(z3.Bool("retGeneric")) else z3.BitVec(t.slot + "Layout", 64); return V(isAlloca=z3.BoolVal(True), ty=z_)
    box = V(isAlloca=z3.Bool("dynAlloca"), ty=z3.BitVec("i8", 64)); st = lambda v, p: ev.append(("store", p))
    r.host.update(ArenaCGType=V(GetRefType=lambda c: None))
    b = Obj(IB, cgMod=cg, GetGenericSRetRuntimeType=lambda a, c: None, CreateEntryAlloca=alloca, CreateStore=st, CallAllocaGeneric=lambda t: box, CallAllocaGenericWithTypeInfo=lambda t, i: box, GetLLVMContext=lambda: None)
    info = "ti" if r.branch(z3.Bool("hasTI")) else None; slot = r.call(IB + ".CreateSRetForUnknownSize", ty("ret"), ty("res"), info, "sret", self=b); r.call(SL, x, slot, self=h); return ev, slot
def t_order(r): ev, slot = sret(r); names = [n for n, p in ev if p is slot]; return not ("store" in names and "llvm.lifetime.start" in names[names.index("store"):])
home("no_start_after_generic_sret_store", t_order, SL, GUARD, "", "CreateSRetForUnknownSize + StartLifetime never emits lifetime.start after an initialising store (mutant = pre-f0dec73963)")
# ---- (b) statepoint / layout ABI ---------------------------------------------
def stp(ix, arm):
    def t(r):
        w = r.text("lowerStructFieldsValue", r"MVT VT =\s*", Builder=V(DAG=V(getTarget=lambda: V(getTargetTriple=lambda: V(isARM=lambda: arm)))), **{"MVT::i32": 32, "MVT::i64": 64}); s = bv("fieldOff", 32, True); r.host["APInt"] = AP
        q = r.text("lowerStructFieldsValue", r"APInt Offsets = ", DL=V(getIndexSizeInBits=lambda a: ix), P=V(second=s), VT=V(getSizeInBits=lambda: w)); return w == q.v.size() and q.v == cast(s, w).z
    return t
for id, ix, arm, o, nw in (("wasm32_i64_operand", 32, False, ".sextOrTrunc(VT.getSizeInBits())", ""), ("native64_i64_operand", 64, False, "DL.getIndexSizeInBits(0)", "16"), ("arm32_i32_operand", 32, True, "MVT::i32", "MVT::i64"), ("whole_alloca_marker_sign", 32, False, ".sextOrTrunc", ".zextOrTrunc")):
    M("statepoint_" + id, ("S",), stp(ix, arm), ("S", "lowerStructFieldsValue", o, nw) if id != "arm32_i32_operand" else ("S", "lowerStructFieldsValue", "P.second, true", "8, true"), f"struct-field stack-map operand has the MVT width and keeps the signed offset (index {ix}, {'ARM' if arm else 'non-ARM'})")
GAB = "getArrayAllocationBytes"
for e in (1, 2, 4, 8):
    def t(r, e=e):
        n = z3.BitVec("len", 64); h = r.text(GAB, r"const uint64_t HeaderBytes = ", DL=V(getPointerSize=lambda a: 8)); h = cast(h, 64); lim = r.text(GAB, r"Length->getValue\(\)\.ugt\(", UINT64_MAX=val(2 ** 64 - 1), HeaderBytes=h, ElementBytes=val(e))
        x = lambda v: z3.ZeroExt(8, v); r.fn("calculateArrayByteSize"); return A(h.z == r.const("ARRAY_HEADER_SIZE").z, Im(z3.ULE(n, lim.z), z3.ULE(x(n) * e + x(h.z), (1 << 64) - 1)))
    M(f"abi_array_alloc_bytes_elem{e}", ("B", "O"), t, ("B", GAB, "UINT64_MAX - HeaderBytes", "UINT64_MAX"), f"barrier lowering's 64-bit array size uses the runtime header and cannot wrap (elem {e})")
M("abi_fixed_load_shift_only_64bit", ("B",), lambda r: (r.host.update(CJFixedLoadShift=z3.Bool("opt"), CangjieJIT=z3.Bool("jit")), Im(B(r.call("useFixedLoadShift", V(getDataLayout=lambda: V(getPointerSizeInBits=lambda a: bv("pb", 32))))), A(z3.BitVec("pb", 32) == 64, N(z3.Bool("jit")))))[1], ("B", "useFixedLoadShift", "== 64", ">= 32"), "the fixed 16-bit colour shift is used only for 64-bit managed pointers")
TIF = "packages/codegen/src/ArenaCGTypeInfos.cj"
def owner():
    src, rs = rows("cjcj", TIF); ln = src[:src.index("TypeInfoLayout.typeInfoNameIndex")].count("\n") + 1
    return min((x for x in rs if x["has_body"] and x["line"] <= ln <= x["end_line"]), key=lambda x: x["end_line"] - x["line"])["qualified"]
OWN = owner()
for i, (f, _) in enumerate(FIELDS):
    def t(r, f=f, i=i):
        ps = z3.BitVec("ps", 64); r.assume(ps == 8); want = layout(ps)[0][f]; k = lambda j, n: cast(r_const(r, j, n), 64).z
        for q in (OWN, GAB, "StateWord.typeInfoAddr"): r.srcs[{OWN: 2, GAB: 3}.get(q, 4)].fn(q) if q != OWN else owner_touch(r)
        return A(k(0, f + "Index") == i, k(1, f + "Index") == i, k(0, f + "Offset") == want, k(1, f + "Offset") == want)
    M(f"abi_typeinfo_{f}", ("Y", "T", "I", "B", "O"), t, ("Y" if i % 2 else "T", f + "Offset", next(m[0] for m in [re.search(r"\d+", re.search(rf"{f}Offset[^=]*=\s*(\d+)", rows("cjcj", "packages/codegen/src/RuntimeLayout.cj")[0])[1])]), "3"), f"cjcj and LLVM TypeInfo tables place {f} at index {i} and its natural 64-bit offset")
def r_const(r, j, n): c = r.srcs[j].const(n); return coerce(r.ev(c[1], [{}], None, None, None), c[0])
def owner_touch(r):
    x = r.srcs[2]
    if not any(f.row["qualified"] == OWN for f in x.used):
        row = next(q for q in rows("cjcj", TIF)[1] if q["qualified"] == OWN and q["has_body"]); x.used.append(V(repo="cjcj", file=TIF, row=row))
for n, on, wn in (("ObjectHeaderSize", "OBJECT_HEADER_SIZE", "CJW_OBJECT_HEADER_SIZE"), ("ArrayLengthOffset", "ARRAY_LENGTH_OFFSET", "CJW_ARRAY_LENGTH_OFFSET"), ("ArrayHeaderSize", "ARRAY_HEADER_SIZE", "CJW_ARRAY_HEADER_SIZE")):
    def t(r, n=n, on=on, wn=wn):
        owner_touch(r); r.fn(GAB); r.fn("calculateArrayByteSize"); r.fn("arrayElemBytes"); v = [cast(r_const(r, 0, n), 64).z, cast(r_const(r, 1, n), 64).z, cast(r.const(on), 64).z, cast(r.const(wn), 64).z]; return A(*[x == v[0] for x in v], v[0] & 7 == 0)
    M(f"abi_{n}", ("Y", "T", "I", "B", "O", "W"), t, ("W", wn, "8" if "16" not in str(rows("cjcj-runtime", "packages/rt_wasm/wasm_heap.cj")[0].split(wn + ":")[1][:20]) else "16", "4"), f"{n} identical and 8-aligned in cjcj, LLVM, native and wasm32 runtimes")
