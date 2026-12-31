"""Z3 SMT proofs & negative controls for cjcj ZGC 3-instruction inline read barrier,
carrier TLS register (R15) preservation, and EH invoke/landingpad/resume/catch lowering.

Every solver uses timeout=15000 ms. Positive proofs check:
  (1) hypotheses are satisfiable (non-vacuous), and
  (2) hypotheses & Not(claim) is UNSAT.
Every negative control mutates a rule and checks that Not(claim) becomes SAT.
Real bugs found in the audited source are modeled and witnessed as non-blocking [FIND].
"""
from __future__ import annotations

TIMEOUT_MS = 15000


def run(rep, z3) -> None:
    And = z3.And
    BitVec = z3.BitVec
    BitVecVal = z3.BitVecVal
    Bool = z3.Bool
    BoolVal = z3.BoolVal
    If = z3.If
    Implies = z3.Implies
    Int = z3.Int
    IntVal = z3.IntVal
    LShR = z3.LShR
    Not = z3.Not
    Or = z3.Or
    UGE = z3.UGE
    UGT = z3.UGT
    ULE = z3.ULE
    ULT = z3.ULT
    sat = z3.sat
    unsat = z3.unsat

    def check(*constraints):
        s = z3.Solver()
        s.set(timeout=TIMEOUT_MS)
        s.add(*constraints)
        return s.check(), s

    def prove(name, hyp, claim, mutants):
        h_list = list(hyp) if isinstance(hyp, (list, tuple)) else [hyp]
        live, _ = check(*h_list)
        res, s = check(*h_list, Not(claim))
        ok = (live == sat and res == unsat)
        detail = "" if ok else f"vacuity={live} res={res}"
        rep.proof(name, ok, detail)
        assert mutants, f"{name} must have at least one negative control"
        for mname, mhyp in mutants.items():
            mh = list(mhyp) if isinstance(mhyp, (list, tuple)) else [mhyp]
            mres, ms = check(*mh, Not(claim))
            rep.control(f"{name} / {mname}", mres == sat, str(mres))

    def witness_find(where, title, constraints, summary):
        res, s = check(*constraints)
        ok = (res == sat)
        rep.proof(f"witness {title}", ok, "sat counterexample confirmed" if ok else f"unexpected {res}")
        rep.find(where, f"{title}: {summary}")

    # =========================================================================
    # SECTION 1: 3-instruction inline ZGC read barrier (x86-64)
    #   Fast path:
    #     1) mov  (%slot), %reg              ; load colored 64-bit word
    #     2) test 8(%gcdata), %reg           ; LoadBadMask (strong) or 16(%gcdata) MarkBadMask (weak)
    #     3) jnz  slow_path                  ; CJ_MCC_LoadBarrierOn[Weak]OopFieldPreloaded(loaded, slot)
    #     4) shr  $16, %reg                  ; ZPointer::uncolor (fixed shift = 16)
    # =========================================================================
    addr = BitVec("addr", 64)
    color = BitVec("color", 64)
    load_bad = BitVec("load_bad", 64)
    mark_bad = BitVec("mark_bad", 64)
    good_mask = BitVec("good_mask", 64)

    # ZGC colored pointer bit layout:
    #   bits [63:16] = 48-bit uncolored heap address (addr < 2^48)
    #   bits [15:0]  = color metadata bits (4 remapped/marked/finalizable color bits in low 16 bits)
    valid_addr = ULT(addr, BitVecVal(1 << 48, 64))
    valid_color = ULE(color, BitVecVal(0xFFFF, 64))
    valid_load_bad = ULE(load_bad, BitVecVal(0xFFFF, 64))
    valid_mark_bad = ULE(mark_bad, BitVecVal(0xFFFF, 64))

    tagged = (addr << BitVecVal(16, 64)) | color
    uncolored = LShR(tagged, BitVecVal(16, 64))

    # P1: Fast-path uncolor (shr $16) is exact inverse for all 48-bit addresses and all 16-bit colors,
    # and maps null (0) -> null (0).
    u_out = BitVec("u_out", 64)
    prove(
        "ZGC_read_barrier_uncolor_shift16_contract",
        [valid_addr, valid_color, u_out == LShR(tagged, BitVecVal(16, 64))],
        And(u_out == addr, Implies(tagged == BitVecVal(0, 64), u_out == BitVecVal(0, 64))),
        {
            "shift_by_15_corrupts_addr": [valid_addr, valid_color, u_out == LShR(tagged, BitVecVal(15, 64))],
            "shift_by_12_leaks_color": [valid_addr, valid_color, u_out == LShR(tagged, BitVecVal(12, 64))],
            "addr_49bit_truncates": [UGE(addr, BitVecVal(1 << 48, 64)), valid_color, u_out == LShR(tagged, BitVecVal(16, 64))],
        },
    )

    # P2: Fast-path color test `(tagged & bad_mask) == 0` depends strictly on low 16 color bits,
    # never on high 48 address bits, and null (0) ALWAYS takes the fast path.
    fast_strong = (tagged & load_bad) == BitVecVal(0, 64)
    fast_strong_color_only = (color & load_bad) == BitVecVal(0, 64)
    prove(
        "ZGC_read_barrier_fast_test_address_invariant_and_null_fast",
        [valid_addr, valid_color, valid_load_bad],
        And(
            fast_strong == fast_strong_color_only,
            Implies(tagged == BitVecVal(0, 64), fast_strong),
        ),
        {
            "bad_mask_leaks_into_addr_bits": [valid_addr, valid_color, UGT(load_bad, BitVecVal(0xFFFF, 64))],
        },
    )

    # P3: Strong vs Weak read barrier mask discipline:
    #   ZGC invariant: LoadBadMask is a subset of MarkBadMask (a pointer that is bad to load
    #   is also mark-bad, while a remapped-but-unmarked pointer is load-good yet mark-bad).
    #   Weak loads MUST test MarkBadMask (offset +16), never LoadBadMask (offset +8).
    #   Specifically, if a pointer has a bad mark bit set (`(color & mark_bad) != 0`),
    #   the weak barrier MUST take the slow path (`CJ_MCC_LoadBarrierOnWeakOopFieldPreloaded`).
    weak_takes_slow = Bool("weak_takes_slow")
    strong_takes_slow = Bool("strong_takes_slow")
    subset_inv = (load_bad & ~mark_bad) == BitVecVal(0, 64)
    prove(
        "ZGC_strong_vs_weak_bad_mask_soundness",
        [
            valid_addr, valid_color, valid_load_bad, valid_mark_bad, subset_inv,
            strong_takes_slow == ((tagged & load_bad) != BitVecVal(0, 64)),
            weak_takes_slow == ((tagged & mark_bad) != BitVecVal(0, 64)),
        ],
        And(
            Implies((color & load_bad) != BitVecVal(0, 64), strong_takes_slow),
            Implies((color & mark_bad) != BitVecVal(0, 64), weak_takes_slow),
            Implies(strong_takes_slow, weak_takes_slow),
        ),
        {
            "weak_uses_load_bad_mask": [
                valid_addr, valid_color, valid_load_bad, valid_mark_bad, subset_inv,
                strong_takes_slow == ((tagged & load_bad) != BitVecVal(0, 64)),
                weak_takes_slow == ((tagged & load_bad) != BitVecVal(0, 64)),
            ],
            "inverted_branch_polarity": [
                valid_addr, valid_color, valid_load_bad, valid_mark_bad, subset_inv,
                strong_takes_slow == ((tagged & load_bad) == BitVecVal(0, 64)),
                weak_takes_slow == ((tagged & mark_bad) != BitVecVal(0, 64)),
            ],
        },
    )

    # P4: ZGC 4-phase good/bad mask complementarity (remapped_0/1 + marked_0/1):
    #   When color is one of the 4 single-bit ZGC colors (0x1000, 0x2000, 0x4000, 0x8000)
    #   and load_bad = 0xF000 ^ good_mask (good_mask in {0x1000, 0x2000, 0x4000, 0x8000}),
    #   the fast path passes iff color == good_mask (or color == 0 for null).
    is_valid_zgc_color = Or(
        color == BitVecVal(0x1000, 64),
        color == BitVecVal(0x2000, 64),
        color == BitVecVal(0x4000, 64),
        color == BitVecVal(0x8000, 64),
    )
    is_valid_good_mask = Or(
        good_mask == BitVecVal(0x1000, 64),
        good_mask == BitVecVal(0x2000, 64),
        good_mask == BitVecVal(0x4000, 64),
        good_mask == BitVecVal(0x8000, 64),
    )
    phase_bad_mask = BitVecVal(0xF000, 64) ^ good_mask
    prove(
        "ZGC_4phase_good_bad_mask_bijection",
        [valid_addr, is_valid_zgc_color, is_valid_good_mask, load_bad == phase_bad_mask],
        (((tagged & load_bad) == BitVecVal(0, 64)) == (color == good_mask)),
        {
            "bad_mask_missing_one_phase_bit": [
                valid_addr, is_valid_zgc_color, is_valid_good_mask,
                load_bad == (BitVecVal(0x7000, 64) ^ good_mask),
            ],
        },
    )

    # P5: CallGCReadRef & KeepsIntrinsicBaseObj (IRBuilderGC.cj:234-249, 1095-1111)
    #   Native AS1 load is emitted ONLY when:
    #     HasLLVMStoreCJStrength && slot_as == 1 && !plain_local &&
    #     !base_is_null_or_inttoptr && !base_is_mut_bp && !slot_is_mut_this.
    has_cj_strength = Bool("has_cj_strength")
    slot_as1 = Bool("slot_as1")
    plain_local = Bool("plain_local")
    base_null_or_i2p = Bool("base_null_or_i2p")
    base_mut_bp = Bool("base_mut_bp")
    slot_mut_this = Bool("slot_mut_this")
    emit_native_load = Bool("emit_native_load")

    keeps_intrinsic = Or(Not(slot_as1), plain_local, base_null_or_i2p, base_mut_bp, slot_mut_this)
    # Soundness goal: if native AS1 load is emitted, it MUST be a non-plain AS1 slot and
    # MUST NOT drop a record_mut ($BP/this) or null/inttoptr sentinel owner needed by lowering.
    native_load_safe = Implies(
        emit_native_load,
        And(has_cj_strength, slot_as1, Not(plain_local), Not(base_null_or_i2p), Not(base_mut_bp), Not(slot_mut_this)),
    )
    prove(
        "CallGCReadRef_native_AS1_load_vs_KeepsIntrinsicBaseObj",
        [emit_native_load == And(has_cj_strength, Not(keeps_intrinsic))],
        native_load_safe,
        {
            "drop_record_mut_this_check": [
                emit_native_load == And(has_cj_strength, Not(Or(Not(slot_as1), plain_local, base_null_or_i2p, base_mut_bp)))
            ],
            "drop_null_inttoptr_sentinel_check": [
                emit_native_load == And(has_cj_strength, Not(Or(Not(slot_as1), plain_local, base_mut_bp, slot_mut_this)))
            ],
            "allow_non_as1_native_load": [
                emit_native_load == And(has_cj_strength, Not(Or(plain_local, base_null_or_i2p, base_mut_bp, slot_mut_this)))
            ],
        },
    )

    # P6: Two-tier !cj.heap.slot metadata soundness (IRBuilderGC.cj:256-399, 896-903)
    #   Origin kinds:
    #     0=MALLOC_HEAP, 1=GCREAD_STATIC_PROVEN_GV, 2=GCREAD_STATIC_UNPROVEN,
    #     3=ARGUMENT (may be PEA stack-promoted or @local!), 4=ALLOCA,
    #     5=ADDRSPACECAST, 6=INTTOPTR, 7=MALLOC_LOCAL, 8=CONSTANT
    orig = Int("orig")
    slot_marked = Bool("slot_marked")
    same_base = Bool("same_base")
    as1 = Bool("as1")
    attach_heap_slot = Bool("attach_heap_slot")

    valid_orig = And(orig >= 0, orig <= 8)
    # Tier A: globally escaped heap root (proven GV static ref; chained gcread from Tier A)
    tier_a = And(as1, orig == 1)
    # Tier B: same-function heap MALLOC_* or Tier A
    tier_b = And(as1, Or(orig == 0, tier_a))
    # Could hold stack/PEA/@local/non-heap memory:
    potentially_non_heap = Or(Not(as1), orig == 2, orig == 3, orig == 4, orig == 5, orig == 6, orig == 7, orig == 8)

    prove(
        "SetHeapSlotMetadata_two_tier_fail_closed_provenance",
        [valid_orig, attach_heap_slot == And(slot_marked, same_base, tier_b)],
        Implies(attach_heap_slot, And(Not(potentially_non_heap), same_base, slot_marked)),
        {
            "trust_AS1_argument_PEA_unsound": [
                valid_orig, attach_heap_slot == And(slot_marked, same_base, as1, Or(orig == 0, orig == 1, orig == 3))
            ],
            "trust_unproven_static_slot": [
                valid_orig, attach_heap_slot == And(slot_marked, same_base, as1, Or(orig == 0, orig == 1, orig == 2))
            ],
            "trust_malloc_local_region": [
                valid_orig, attach_heap_slot == And(slot_marked, same_base, as1, Or(orig == 0, orig == 1, orig == 7))
            ],
            "skip_owner_slot_base_match": [
                valid_orig, attach_heap_slot == And(slot_marked, tier_b)
            ],
        },
    )

    # P7: CreateReferenceLoad read-barrier completeness (IRBuilder.cj:568-606)
    is_plain_local = Bool("is_plain_local")
    has_managed_base = Bool("has_managed_base")
    is_untagged_local_alloc = Bool("is_untagged_local_alloc")
    # Load kind: 0=PLAIN, 1=GCREAD_HEAP, 2=GCREAD_STATIC
    load_kind = Int("load_kind")
    model_ref_load = If(
        is_plain_local,
        IntVal(0),
        If(has_managed_base, IntVal(1), If(is_untagged_local_alloc, IntVal(0), IntVal(2))),
    )
    is_heap_or_static = And(Not(is_plain_local), Not(is_untagged_local_alloc))
    prove(
        "CreateReferenceLoad_every_non_local_ref_has_barrier",
        [load_kind == model_ref_load],
        And(
            Implies(is_heap_or_static, Or(load_kind == 1, load_kind == 2)),
            Implies(And(Not(is_plain_local), has_managed_base), load_kind == 1),
            Implies(And(is_heap_or_static, Not(has_managed_base)), load_kind == 2),
        ),
        {
            "drop_static_fallback_barrier": [
                load_kind == If(is_plain_local, IntVal(0), If(has_managed_base, IntVal(1), IntVal(0)))
            ],
            "skip_managed_base_check": [
                load_kind == If(is_plain_local, IntVal(0), If(is_untagged_local_alloc, IntVal(0), IntVal(2)))
            ],
        },
    )

    # [FIND-4] Witness: IRBuilderGC.cj:755-759 CreateRefStore uses LLVMGetPreviousParam(this)
    # instead of LLVMGetNextParam(this) for record_mut $BP companion parameter!
    has_sret = Bool("has_sret")
    this_idx = If(has_sret, IntVal(1), IntVal(0))
    actual_bp_idx = this_idx + IntVal(1)  # ArenaCGModuleDeclarations.cj:138-145, IRBuilderGC.cj:222
    buggy_prev_idx = this_idx - IntVal(1)  # IRBuilderGC.cj:758 LLVMGetPreviousParam(base)
    witness_find(
        "packages/codegen/src/IRBuilderGC.cj:755-759",
        "FIND-4_CreateRefStore_record_mut_BP_wrong_param_direction",
        [buggy_prev_idx != actual_bp_idx, Or(And(Not(has_sret), buggy_prev_idx == -1), And(has_sret, buggy_prev_idx == 0))],
        "CreateRefStore calls LLVMGetPreviousParam(this) instead of LLVMGetNextParam(this); "
        "record_mut places $BP at thisIndex+1 (ArenaCGModuleDeclarations.cj:138-145, IRBuilderGC.cj:219-224). "
        "Without sret this yields NULL; with sret it returns the AS0 sret buffer pointer as baseObj!",
    )

    # =========================================================================
    # SECTION 2: Carrier TLS Register (R15) Preservation & Native Stubs
    #   CangjieRuntimeABI.cj:49-83, 184-215, 252-270
    #   ArenaCGModuleDeclarations.cj:482-484, ArrayImpl.cj:225-228, 685-688
    # =========================================================================
    # Intrinsic kinds:
    #   0=SLEEP, 1=CJ_MUTEX_LOCK, 2=FUTURE_WAIT, 3=MONITOR_WAIT, 4=MULTICOND_WAIT (parking!)
    #   5=FUTURE_INIT, 6=FUTURE_IS_COMPLETE, 7=FUTURE_NOTIFYALL, 8=MUTEX_INIT,
    #   9=MUTEX_TRY_LOCK, 10=MUTEX_CHECK_STATUS, 11=MUTEX_UNLOCK, 12=WAITQUEUE_INIT,
    #   13=MONITOR_INIT, 14=MONITOR_NOTIFY, 15=MONITOR_NOTIFY_ALL,
    #   16=MULTICOND_NOTIFY, 17=MULTICOND_NOTIFY_ALL (non-parking live sync)
    ik = Int("intrinsic_kind")
    valid_ik = And(ik >= 0, ik <= 17)
    can_park_and_migrate_carrier = And(ik >= 0, ik <= 4)
    parks_caller_frame = Or(ik == 0, ik == 1, ik == 2, ik == 3, ik == 4)
    in_live_sync = And(ik >= 5, ik <= 17)
    # Route: 0=CALLEE_SAVED_STUB (saves rbx, reloads R15 TLS on carrier resume), 1=DIRECT_LIVE_SYNC
    route = Int("sync_route")
    model_route = If(parks_caller_frame, IntVal(0), If(in_live_sync, IntVal(1), IntVal(0)))

    # P8: Every intrinsic that can park the cjthread and resume on another OS carrier
    # MUST take the callee-saved stub (route == 0) so R15 (carrier TLS) is reloaded
    # and callee-saved register state (e.g. sret in rbx) is published to the stack walker.
    prove(
        "Carrier_TLS_R15_reload_all_parking_sync_use_stub",
        [valid_ik, route == model_route],
        And(
            Implies(can_park_and_migrate_carrier, route == 0),
            Implies(route == 1, Not(can_park_and_migrate_carrier)),
        ),
        {
            "direct_call_mutex_lock_clobbers_carrier_TLS": [
                valid_ik,
                route == If(Or(ik == 0, ik == 2, ik == 3, ik == 4), IntVal(0), IntVal(1)),
            ],
            "direct_call_sleep_skips_stub": [
                valid_ik,
                route == If(Or(ik == 1, ik == 2, ik == 3, ik == 4), IntVal(0), IntVal(1)),
            ],
        },
    )

    # P9: Carrier TLS register preservation across live-sync leaf vs hook vs stub calls
    #   Model carrier_before -> carrier_after.
    #   If a call can migrate (can_park), carrier_after may differ from carrier_before;
    #   the stub reloads r15_after = tls_of(carrier_after). Without stub reload, r15 stays
    #   stale tls_of(carrier_before) != tls_of(carrier_after).
    c_before = Int("carrier_before")
    c_after = Int("carrier_after")
    r15_before = Int("r15_before")
    r15_after = Int("r15_after")
    no_migrate_if_nonpark = Implies(Not(can_park_and_migrate_carrier), c_after == c_before)
    # Stub reloads r15 from c_after; direct live call preserves r15 == r15_before
    r15_transition = If(route == 0, r15_after == c_after, r15_after == r15_before)
    prove(
        "Carrier_TLS_R15_matches_resumed_carrier_invariant",
        [valid_ik, r15_before == c_before, no_migrate_if_nonpark, route == model_route, r15_transition],
        r15_after == c_after,
        {
            "parking_call_without_TLS_reload_stale_R15": [
                valid_ik, r15_before == c_before, no_migrate_if_nonpark,
                route == IntVal(1), r15_transition,
            ],
        },
    )

    # P10: FOREIGN function attribute mutual exclusion in ArenaCGModuleDeclarations.cj:482-484
    is_foreign = Bool("is_foreign")
    freestanding = Bool("freestanding")
    fast_native = Bool("fast_native")
    has_fast_attr = Bool("has_fast_attr")
    has_cj2c_attr = Bool("has_cj2c_attr")
    prove(
        "Foreign_decl_FAST_NATIVE_vs_CJ2C_mutual_exclusion",
        [
            is_foreign,
            has_fast_attr == Or(freestanding, fast_native),
            has_cj2c_attr == Not(Or(freestanding, fast_native)),
        ],
        And(
            Not(And(has_fast_attr, has_cj2c_attr)),
            Implies(freestanding, Not(has_cj2c_attr)),
            Implies(fast_native, Not(has_cj2c_attr)),
        ),
        {
            "unconditional_cj2c_violates_freestanding_and_fastnative": [
                is_foreign,
                has_fast_attr == Or(freestanding, fast_native),
                has_cj2c_attr == BoolVal(True),
            ],
        },
    )

    # [FIND-5] Witness: ArrayImpl.cj:225-228 and :685-688 unconditionally add CJ2C_ATTR
    # when a FOREIGN function pointer is stored, ignoring freestanding and @FastNative!
    witness_find(
        "packages/codegen/src/ArrayImpl.cj:225-228,685-688",
        "FIND-5_Foreign_fnptr_store_unconditionally_adds_CJ2C_ATTR",
        [
            is_foreign,
            Or(freestanding, fast_native),
            has_fast_attr == Or(freestanding, fast_native),
            has_cj2c_attr == BoolVal(True),
            And(has_fast_attr, has_cj2c_attr),
        ],
        "GenerateStore (:225-228) and GenerateStoreElementRef (:685-688) unconditionally call "
        "AddFnAttr(fn, CJ2C_ATTR) on stored FOREIGN function pointers, contradicting "
        "ArenaCGModuleDeclarations.cj:482-484 and attaching 'cj2c' in --freestanding and @FastNative builds.",
    )

    # =========================================================================
    # SECTION 3: EH invoke / landingpad / resume / catch type-tag & cleanup lowering
    #   ArenaEmitFunctionIR.cj:76-94, TerminatorExprDispatcher.cj:160-200,
    #   IRBuilderControlFlow.cj:196-260, 309-364, IRBuilderCall.cj:92-108,
    #   EmitCjStringLiteralIR.cj:225-238, EmitPackageIR.cj:1440-1500, 1760-1795,
    #   ColdRaiseOutliner.cj:565-609
    # =========================================================================
    # P11: Unwind scope & invoke/call dispatch + personality attachment
    in_unwind_scope = Bool("in_unwind_scope")
    is_landing_pad = Bool("is_landing_pad")
    emits_invoke = Bool("emits_invoke")
    splits_normal_dest = Bool("splits_normal_dest")
    has_personality = Bool("has_personality")
    num_catch_types = Int("num_catch_types")
    has_catch_all = Bool("has_catch_all")
    has_cleanup = Bool("has_cleanup")
    emits_type_clauses = Int("emits_type_clauses")

    # ArenaEmitFunctionIR.cj:76-94 & IRBuilderControlFlow.cj:200-214
    prove(
        "EH_landingpad_clauses_and_personality_invariant",
        [
            is_landing_pad,
            num_catch_types >= 0,
            has_personality == BoolVal(True),  # CreateLandingPad attaches __cj_personality_v0$ if missing
            has_catch_all == (num_catch_types == 0),
            emits_type_clauses == If(num_catch_types == 0, IntVal(0), num_catch_types),
        ],
        And(
            has_personality,
            Or(has_catch_all, emits_type_clauses > 0),  # LLVM verifier: non-cleanup landingpad needs >=1 clause
            Implies(num_catch_types == 0, And(has_catch_all, emits_type_clauses == 0)),
            Implies(num_catch_types > 0, And(Not(has_catch_all), emits_type_clauses == num_catch_types)),
        ),
        {
            "empty_catch_without_catchall_invalid_IR": [
                is_landing_pad, num_catch_types >= 0, has_personality == BoolVal(True),
                has_catch_all == BoolVal(False), emits_type_clauses == num_catch_types,
            ],
            "missing_personality_on_retained_import": [
                is_landing_pad, num_catch_types >= 0, has_personality == BoolVal(False),
                has_catch_all == (num_catch_types == 0),
                emits_type_clauses == If(num_catch_types == 0, IntVal(0), num_catch_types),
            ],
        },
    )

    # P12: CreateCallOrInvoke & Cold overflow helper unwind isolation
    #   IRBuilderCall.cj:92-108, IRBuilderControlFlow.cj:309-364:
    #   Caller inside try-scope calls cold helper -> invoke to caller's unwindDest.
    #   Cold helper body runs inside CodeGenUnwindBlockScope(cgMod, LLVMNullBasicBlock()) ->
    #   its internal constructor/throw calls do NOT inherit caller's landingpad!
    caller_has_pad = Bool("caller_has_pad")
    helper_body_has_pad = Bool("helper_body_has_pad")
    call_to_helper_is_invoke = Bool("call_to_helper_is_invoke")
    helper_internal_inherits_caller_pad = Bool("helper_internal_inherits_caller_pad")
    prove(
        "EH_cold_overflow_helper_unwind_scope_isolation",
        [
            helper_body_has_pad == BoolVal(False),  # null unwind scope in IRBuilderControlFlow.cj:340
            call_to_helper_is_invoke == caller_has_pad,  # IRBuilderControlFlow.cj:363
            helper_internal_inherits_caller_pad == helper_body_has_pad,
        ],
        And(
            Not(helper_internal_inherits_caller_pad),
            Implies(caller_has_pad, call_to_helper_is_invoke),
            Implies(Not(caller_has_pad), Not(call_to_helper_is_invoke)),
        ),
        {
            "helper_inherits_caller_pad_cross_function_BB": [
                helper_body_has_pad == caller_has_pad,
                call_to_helper_is_invoke == caller_has_pad,
                helper_internal_inherits_caller_pad == helper_body_has_pad,
            ],
            "direct_call_to_helper_drops_try_catch": [
                helper_body_has_pad == BoolVal(False),
                call_to_helper_is_invoke == BoolVal(False),
                helper_internal_inherits_caller_pad == helper_body_has_pad,
            ],
        },
    )

    # P13: Cleanup landingpad + noexcept cleanup call + resume token protocol
    #   EmitCjStringLiteralIR.cj:225-238:
    #   - Body runs under unwindScope(failed)
    #   - failed block: landingpad token cleanup (0 catch clauses, cleanup=true)
    #   - cleanup call `PackageInitFail` uses plain CreateCall (not invoke -> cannot re-enter failed)
    #   - terminates with `resume token %landingPad` -> propagates original exception
    cleanup_reinvokes_self = Bool("cleanup_reinvokes_self")
    terminates_with_resume = Bool("terminates_with_resume")
    swallows_exception = Bool("swallows_exception")
    prove(
        "EH_cleanup_landingpad_resume_protocol",
        [
            has_cleanup == BoolVal(True),
            has_catch_all == BoolVal(False),
            emits_type_clauses == IntVal(0),
            cleanup_reinvokes_self == BoolVal(False),
            terminates_with_resume == BoolVal(True),
            swallows_exception == Not(terminates_with_resume),
        ],
        And(
            Or(has_cleanup, has_catch_all, emits_type_clauses > 0),  # valid LLVM landingpad
            Not(cleanup_reinvokes_self),
            Not(swallows_exception),
        ),
        {
            "cleanup_flag_omitted_zero_clauses_invalid": [
                has_cleanup == BoolVal(False),
                has_catch_all == BoolVal(False),
                emits_type_clauses == IntVal(0),
                cleanup_reinvokes_self == BoolVal(False),
                terminates_with_resume == BoolVal(True),
                swallows_exception == Not(terminates_with_resume),
            ],
            "cleanup_invokes_same_pad_infinite_unwind_loop": [
                has_cleanup == BoolVal(True),
                has_catch_all == BoolVal(False),
                emits_type_clauses == IntVal(0),
                cleanup_reinvokes_self == BoolVal(True),
                terminates_with_resume == BoolVal(True),
                swallows_exception == Not(terminates_with_resume),
            ],
        },
    )

    # P14: ColdRaiseOutliner::IsTransferableLiveIn safety (ColdRaiseOutliner.cj:565-609)
    #   Kind: 0=SCALAR, 1=AS0_ARG_PLAIN, 2=AS0_ARG_SRET_OR_BYVAL, 3=AS0_NON_ARG,
    #         4=AS1_BASE_LOAD_CALL, 5=AS1_ARG_NORMAL, 6=AS1_ARG_MUT_THIS, 7=AS1_DERIVED_GEP
    val_kind = Int("val_kind")
    valid_vk = And(val_kind >= 0, val_kind <= 7)
    transferable = Bool("transferable")
    model_transfer = Or(val_kind == 0, val_kind == 1, val_kind == 4, val_kind == 5)
    unsafe_livein = Or(val_kind == 2, val_kind == 3, val_kind == 6, val_kind == 7)
    prove(
        "EH_ColdRaiseOutliner_IsTransferableLiveIn_GC_safety",
        [valid_vk, transferable == model_transfer],
        Implies(transferable, Not(unsafe_livein)),
        {
            "forward_derived_AS1_pointer_corrupts_statepoint_base": [
                valid_vk, transferable == Or(val_kind == 0, val_kind == 1, val_kind == 4, val_kind == 5, val_kind == 7)
            ],
            "forward_record_mut_this_loses_BP_companion": [
                valid_vk, transferable == Or(val_kind == 0, val_kind == 1, val_kind == 4, val_kind == 5, val_kind == 6)
            ],
            "forward_sret_byval_breaks_caller_ABI": [
                valid_vk, transferable == Or(val_kind == 0, val_kind == 1, val_kind == 2, val_kind == 4, val_kind == 5)
            ],
        },
    )

    # P15 & [FIND-6]: Runtime pending-exception clearing before atExit callbacks / exit
    #   State: 0=IDLE, 1=PENDING_UNWIND, 2=CLEARED
    #   Primary catch-all (EmitPackageIR.cj:1441-1444) and reset secondaryPad (:1790-1793)
    #   call GetExceptionWrapper + PostThrowException (1 -> 2) before running cleanup/callbacks.
    #   rethrowBb (EmitPackageIR.cj:1493-1499) calls ExecAtExitCallbacks directly while still in state 1!
    eh_before = Int("eh_before")
    calls_post_throw = Bool("calls_post_throw")
    eh_at_atexit = Int("eh_at_atexit")
    eh_step = If(calls_post_throw, IntVal(2), eh_before)
    prove(
        "EH_catch_all_clears_pending_exception_with_PostThrowException",
        [eh_before == 1, calls_post_throw == BoolVal(True), eh_at_atexit == eh_step],
        eh_at_atexit == 2,
        {
            "omit_PostThrowException_leaves_pending_exception": [
                eh_before == 1, calls_post_throw == BoolVal(False), eh_at_atexit == eh_step,
            ],
        },
    )
    witness_find(
        "packages/codegen/src/EmitPackageIR.cj:1493-1499",
        "FIND-6_TryCatchWrapper_rethrowBb_omits_PostThrowException",
        [eh_before == 1, calls_post_throw == BoolVal(False), eh_at_atexit == eh_step, eh_at_atexit != 2],
        "CreateUnwindBlockForTryCatchWrapper's secondary catch-all landingpad (rethrowBb, :1493-1499) "
        "calls CreateExecAtExitCallbacksCall() and returns 1 without calling GetExceptionWrapper + "
        "PostThrowException (unlike primary pad :1441-1444 and reset secondaryPad :1790-1793), "
        "leaving the thread's pending runtime exception state uncleared during user atExit callbacks.",
    )
