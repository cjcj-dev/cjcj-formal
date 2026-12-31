"""cjcj-llvm (Cangjie GC / statepoint / stack-map lowering) verification conditions."""
from z3 import And, Implies, Not, Or, UGE, ULE
from vc import after, at, cases

MODELS = []
BL, SP = "CJBarrierLowering.cpp", "CJStackPointerInserter.cpp"
SL = "SelectionDAG/StatepointLowering.cpp"


def M(mid, file, sym, parts, spec, mut, note, **kw):
    MODELS.append(dict(id=mid, repo="cjcj-llvm", file="llvm/lib/CodeGen/" + file, sym=sym,
                       parts=parts, spec=spec, mut=mut, note=note, **kw))


def op(n, f):
    return f"MI.getOperand({n}).{f}()"


M("llvm_sp_fi_access_width", SP, "extractConstantFIStackAccess",
  lambda b: dict(ld=after(b, "MemWidth = TypeSize::getFixed(0);\nif ("), isst=after(b, "const bool IsStore = "), rej=at(b, "if (MI.mayStore() && (!IsStore", "MI.mayStore() && (!IsStore")),
  lambda E, x: (x.b("IsStore") == E.b("isst"),
                And(Implies(E.b("ld"), And(x.v("MemWidth.getKnownMinValue()") > 0, Not(x.b("MI.mayStore()")))),
                    Implies(And(x.b("MI.mayStore()"), Not(E.b("rej"))), And(Not(x.b("MI.mayLoad()")), x.v("BaseIdx") == 0, x.v("MI.getNumExplicitOperands()") == 6)))),
  ("rej", "BaseIdx != 0 ||", "BaseIdx != 0 &&"), "x86 stack stores are decoded only as pure 6-operand stores with a leading address")

M("llvm_sp_store_pair_offset", SP, "decodeExact8ByteStackStores",
  lambda b: dict(a=after(b, "int BaseByteOff = "), z=at(b, "{StoreFI, BaseByteOff + 8", "BaseByteOff + 8"), x86=after(b, "if (Target.isX86()) {\nif (")),
  lambda E, x: (And(x.v(op(3, "getImm")) >= -64, x.v(op(3, "getImm")) <= 63, x.v("BaseByteOff") == E.i("a")),
                And(E.i("z") - E.i("a") == 8, E.i("a") & 7 == 0, E.i("a") >= -512, E.i("z") <= 512,
                    Implies(E.b("x86"), And(x.v(op(1, "getImm")) == 1, x.v(op(2, "getReg")) == 0, x.v(op(4, "getReg")) == 0)))),
  ("z", "+ 8", "+ 4"), "STP imm7 is scaled by 8 and its second register lands exactly one pointer later")

M("llvm_sp_nonpointer_store", SP, "isKnownNonPointerStore",
  lambda b: dict(g=after(b, "if ("), r=at(b, "if (!MO.isReg()", "!MO.isReg()")),
  lambda E, x: (True, And(Implies(Not(E.b("g")), And(x.b("MI.mayStore()"), Not(x.b("MI.mayLoad()")), Not(x.b("MI.isCall()")), Not(x.b("MI.isInlineAsm()")))),
                Implies(Not(E.b("r")), And(x.b("MO.isReg()"), Or(Not(x.b("MO.getReg()")), Not(x.b("PointerRC->contains(MO.getReg())"))))))),
  ("r", "MO.getReg() && PointerRC", "!MO.getReg() && PointerRC"), "a store is non-pointer only if every stored register is outside the pointer class")

M("llvm_sp_transfer_load_class", SP, "transferLoad",
  lambda b: dict(fold=after(b, "bool Folded = "), word=after(b, "bool Word = "), pair=after(b, "bool Pair = "), other=at(b, "if (!Word", "!Word")),
  lambda E, x: (And(x.b("Folded") == E.b("fold"), x.b("Word") == E.b("word"), x.b("Pair") == E.b("pair")),
                And(Implies(E.b("fold"), E.b("word")), Not(And(E.b("word"), E.b("pair"))),
                    Implies(Or([x.v("Op") == x.c(f'"{k}"') for k in ("MOV64rm", "LDRXui", "LDURXi", "LDPXi", "LDNPXi", "CMOV64rm")]), Not(E.b("other"))))),
  ("word", "Folded ||", "Folded &&"), "every pointer-width load opcode is classified as exactly word or pair")

M("llvm_sp_live_unknown_fi", SP, "computeStackLiveStep",
  lambda b: dict(u=after(b, "for (int UFI : UnknownLoadFIs) {\nif ("), done=at(b, "if (!Loads.empty()", "!Loads.empty()")),
  lambda E, x: (True, And(Implies(Not(E.b("u")), And(x.v("MFI.getObjectAllocation(UFI)") == x.v("nullptr"), Not(x.b("MFI.isSpillSlotObjectIndex(UFI)")),
                Or(Not(x.b("MFI.isFixedObjectIndex(UFI)")), Not(x.b("isPointerByFixedObject(UFI)"))))),
                Implies(Not(E.b("done")), And(x.b("Loads.empty()"), x.b("UnknownLoadFIs.empty()"))))),
  ("u", "||", "&&"), "an undecoded load keeps every alloca, spill and pointer argument slot live")

M("llvm_bl_typeinfo_size_overflow", BL, "getTypeInfoObjectBytes",
  lambda b: dict(ok=after(b, "DL.getTypeAllocSize(ST).getFixedValue();\nif ("), ret=at(b, "return HeaderBytes + Payload", "HeaderBytes + Payload"), h=at(b, "if (HeaderBytes", "HeaderBytes")),
  lambda E, x: (Not(E.b("h")), And(x.v("HeaderBytes") == 8, Implies(E.b("ok"), And(UGE(E.i("ret"), x.v("Payload")), UGE(E.i("ret"), x.v("HeaderBytes")))))),
  ("ok", "UINT64_MAX - HeaderBytes", "UINT64_MAX"), "object size = header + payload never wraps 64 bits", unsigned=True)

M("llvm_bl_barrier_intrinsic_set", BL, "CJBarrierLowering.isCJBarrier",
  lambda b: dict(s=cases(b, "CI->getIntrinsicID()", "return true;")),
  lambda E, x: (True, And([E.on("s", "CI->getIntrinsicID()", x.c("Intrinsic::cj_" + k)) for k in
                ("gcwrite_ref", "gcwrite_struct", "gcwrite_static_ref", "gcread_ref", "gcread_weakref", "atomic_store", "atomic_load",
                 "atomic_swap", "atomic_compare_swap", "array_copy_ref", "gcwrite_generic")] + [Not(E.on("s", "CI->getIntrinsicID()", x.c("Intrinsic::memcpy")))])),
  ("s", "Intrinsic::cj_atomic_swap", "Intrinsic::memcpy"), "every heap read/write/atomic intrinsic is seen by barrier lowering")

M("llvm_bl_heap_slot_threading", BL, "threadReservedHeapSlot",
  lambda b: dict(a=after(b, "dyn_cast<PHINode>(InHeap);\nif ("), s=after(b, "BasicBlock *PlainBB = Br->getSuccessor(1);\nif (")),
  lambda E, x: (True, And(Implies(Not(E.b("a")), And(x.b("In"), x.b("In->hasOneUse()"))),
                Implies(Not(E.b("s")), And([
                    And(x.v(bb) != x.v("Done"),
                        Or(x.b(f"{bb}->empty()"), Not(x.b(f"isa<PHINode>({bb}->front())"))))
                    for bb in ("HeapBB", "PlainBB")])))),
  ("s", "HeapBB == Done ||", "HeapBB == Done &&"), "edges are threaded only for a single-use phi whose successors leave the merge block")

M("llvm_frame_pad_sp_known", "CJFrameSymmetryVerifier.cpp", "FrameVerifier.run",
  lambda b: dict(u=after(b, "PadState = PrologueState(S);\nif ("), it=at(b, "if (HasFP", "HasFP")),
  lambda E, x: (True, And(Implies(Not(E.b("u")), And(x.b("WholePrologueInEntry"), x.b("TFI.hasReservedCallFrame(MF)"), Not(x.b("CallsMayPop")))),
                Implies(E.b("it"), Not(x.b("P.FP"))))),
  ("u", "!TFI.hasReservedCallFrame(MF) ||", "!TFI.hasReservedCallFrame(MF) &&"),
  "landing-pad SP is trusted only with a reserved call frame and no callee-pop calls")

def loop_budget(E, x):
    # Size starts at zero. Each continued iteration must preserve Size <= 192,
    # so ++Size cannot wrap even at the source's 32-bit unsigned width.
    size = x.v("Size")
    blocks = x.v("L.getNumBlocks()")
    return True, And(
        Implies(Not(E.b("g")), And(x.b("L.isInnermost()"), UGE(blocks, 1),
                                   ULE(blocks, 24), x.b("L.isSafeToClone()"))),
        E.i("init") == 0,
        Implies(ULE(size, 192), Not(E.b("n")) == ULE(size + 1, 192)),
        Implies(Not(E.b("st")), And(Not(x.b("SI->isVolatile()")), Not(x.b("SI->isAtomic()")))))


M("llvm_bl_loop_version_budget", BL, "isVersionableReferenceLoop",
  lambda b: dict(g=after(b, "if ("), init=after(b, "unsigned Size = "), n=at(b, "if (++Size", "++Size"),
                 st=after(b, "dyn_cast<StoreInst>(&I)) {\nif (")), loop_budget,
  ("g", "> 24", "> 25"), "loop cloning is limited to 24 blocks / 192 instructions and rejects ordered stores", unsigned=True)

M("llvm_bl_as1_root_worklist", BL, "classifyAS1SlotRoots",
  lambda b: dict(skip=after(b, "Worklist.pop_back_val();\nif ("), al=after(b, "dyn_cast<GlobalAlias>(V)) {\nif ("), phi=at(b, "if (PN->getNumIncomingValues()", "PN->getNumIncomingValues()")),
  lambda E, x: (True, And(Implies(Not(E.b("skip")), And(x.b("V"), x.b("V->getType()->isPointerTy()"), x.b("Visited.insert(V).second"))),
                Implies(E.b("al"), Not(x.b("Alias->isInterposable()"))), Implies(Not(E.b("phi")), x.v("PN->getNumIncomingValues()") != 0))),
  ("skip", "!V ||", "!V &&"), "root classification dereferences only non-null, first-visited pointers")

M("llvm_sl_null_base_relocate", SL, "SelectionDAGBuilder.LowerStatepoint",
  lambda b: dict(z=after(b, "dyn_cast<ConstantSDNode>(BaseSD)) {\nif ("), va=at(b, "VarArg = ActualFTy", "ActualFTy"), patch=at(b, "if (I.getNumPatchBytes()", "I.getNumPatchBytes()")),
  lambda E, x: (True, And(E.b("z") == (x.v("Base->getZExtValue()") == 0), Implies(E.b("va"), x.b("ActualFTy")), Implies(Not(E.b("patch")), x.v("I.getNumPatchBytes()") == 0))),
  ("z", "== 0", "!= 0"), "under CangjieGC only a literal null base is dropped from the relocation set", unsigned=True)

M("llvm_sp_load_decode_mov64", SP, "decodeStackLoads",
  lambda b: dict(p=after(b, "!MemBytes.isZero()) {\nif ("), m=at(b, 'if (OpcName == "MOV64rm"', 'OpcName == "MOV64rm"')),
  lambda E, x: (True, And(Implies(E.b("p"), x.v("MemBytes") == 8),
                Implies(E.b("m"), And(UGE(x.v("MI.getNumOperands()"), 6), x.v(op(1, "getIndex")) == x.v("LoadFI"), x.v(op(2, "getImm")) == 1,
                                      x.v(op(3, "getReg")) == 0, x.v(op(5, "getReg")) == 0)))),
  ("m", "MI.getOperand(3).getReg() == 0", "MI.getOperand(3).getReg() != 0"), "an exact slot load has scale 1, no index, no segment and pointer width", unsigned=True)

M("llvm_sl_tail_statepoint", SL, "SelectionDAGBuilder.LowerAsSTATEPOINT",
  lambda b: dict(g=after(b, "const bool IsGCTransition =\n"), no=at(b, "if (SI.IsTailCall", "SI.IsTailCall")),
  lambda E, x: (x.b("IsGCTransition") == E.b("g"),
                And(E.b("g") == ((~x.v("SI.StatepointFlags") & x.c("StatepointFlags::GCTransition")) == 0),
                    Implies(And(x.b("SI.IsTailCall"), Not(E.b("no"))), And(Not(E.b("g")), x.b("SI.CLI.RetTy->isVoidTy()"), x.b("SI.GCRelocates.empty()"),
                            x.b("isStatepointTailCallSequenceSafe(CallSeqEnd)"))))),
  ("no", "IsGCTransition ||", "IsGCTransition &&"), "a statepoint stays a tail call only without transition, result or relocations", unsigned=True)

M("llvm_bl_heap_origin_budget", BL, "hasHeapAllocationOrigin",
  lambda b: dict(t=after(b, "Value *Ptr = Item.Ptr;\nif ("), cap=at(b, "if (SeenNonNull.size()", "SeenNonNull.size()"), done=at(b, "if (!SeenIt->second", "!SeenIt->second")),
  lambda E, x: (True, And(Implies(Not(E.b("t")), And(x.b("Ptr->getType()->isPointerTy()"), x.v("Ptr->getType()->getPointerAddressSpace()") == 1)),
                Implies(Not(E.b("cap")), ULE(x.v("SeenNonNull.size()") + 1, 64)), Implies(Not(E.b("done")), And(x.b("SeenIt->second"), Not(x.b("NonNullHere")))))),
  ("cap", ">= 64", "> 64"), "origin walk stays in addrspace(1) and visits at most 64 values", unsigned=True)
