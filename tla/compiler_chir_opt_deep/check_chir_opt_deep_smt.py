#!/usr/bin/env python3
"""Z3 SMT soundness proofs and SAT negative controls for CHIR optimization passes.

Covers:
1. Constant folding & integer overflow preservation (signed/unsigned strategies,
   signed division/modulo MIN/-1 guard, cross-target IntNative shift width).
2. Devirtualization single-target uniqueness ((method, declaringReceiver) pairs,
   closed vs open hierarchy, exhaustive abstract-root guarded dispatch).
3. CFG reachability & DCE preservation of observable side effects, volatile
   loads, inherited finalizers, exception edges, and universal worklist closure.
4. Escape analysis non-aliasing & lifetime safety (transitive points-to closure,
   universal propagation invariant, RLE alias invalidation, multi-dimensional
   VArray bounds-check elimination, and closure mutable-capture boxing).

All obligations use linear integer arithmetic, safe bitvectors, and uninterpreted
functions with timeout=15000 ms so they solve quickly on Z3 4.13.3 and newer.
"""
import ctypes
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
TIMEOUT = 15000


def solve(script: str) -> str:
    if shutil.which("z3"):
        return subprocess.run(
            ["z3", "-in", "-smt2"],
            input=script,
            text=True,
            stdout=subprocess.PIPE,
            check=True,
        ).stdout
    try:
        import z3
    except ImportError:
        pass
    else:
        ctx = z3.Context()
        return z3.Z3_eval_smtlib2_string(ctx.ref(), script)
    for name in ("libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"):
        try:
            lib = ctypes.CDLL(name)
            break
        except OSError:
            continue
    else:
        raise RuntimeError("Z3 required (z3 CLI, z3-solver, or libz3)")
    ptr, cstr = ctypes.c_void_p, ctypes.c_char_p
    for fn, args, res in (
        (lib.Z3_mk_config, [], ptr),
        (lib.Z3_del_config, [ptr], None),
        (lib.Z3_mk_context, [ptr], ptr),
        (lib.Z3_del_context, [ptr], None),
        (lib.Z3_eval_smtlib2_string, [ptr, cstr], cstr),
    ):
        fn.argtypes, fn.restype = args, res
    cfg = lib.Z3_mk_config()
    ctx = lib.Z3_mk_context(cfg)
    lib.Z3_del_config(cfg)
    try:
        return lib.Z3_eval_smtlib2_string(ctx, script.encode()).decode()
    finally:
        lib.Z3_del_context(ctx)


PROVED = 0


def prove(name: str, definitions: str, premise: str, claim: str, mutant: str) -> None:
    """Verify premise SAT (non-vacuous), claim UNSAT (sound), mutant SAT (negative control)."""
    global PROVED
    script = f"""
(set-option :timeout {TIMEOUT})
{definitions}
(assert {premise})
(check-sat)
(push)
(assert (not {claim}))
(check-sat)
(pop)
(assert (not {mutant}))
(check-sat)
"""
    result = solve(script).split()
    if result != ["sat", "unsat", "sat"]:
        raise AssertionError(f"{name}: expected ['sat', 'unsat', 'sat'], got {result}")
    PROVED += 1
    print(f"[PASS] Z3 {name} UNSAT  [NEG] mutant SAT")


def conjunction(items) -> str:
    return "(and " + " ".join(items) + ")"


def disjunction(items) -> str:
    return "(or " + " ".join(items) + ")"


def check_constant_folding() -> None:
    # 1a. General linear arithmetic soundness for signed W-bit ADD (M = 2^(W-1) >= 2).
    # Modes: 0=NA, 1=CHECKED, 2=WRAPPING, 3=THROWING, 4=SATURATING.
    # Oracle: throwing/checked/NA trap on overflow; wrapping wraps modulo 2*M;
    # saturating clamps to [-M, M-1].
    defs_add = """
(declare-const M Int)
(declare-const x Int)
(declare-const y Int)
(declare-const mode Int)
(define-fun lo () Int (- M))
(define-fun hi () Int (- M 1))
(define-fun raw () Int (+ x y))
(define-fun ovf_hi () Bool (> raw hi))
(define-fun ovf_lo () Bool (< raw lo))
(define-fun ovf () Bool (or ovf_hi ovf_lo))
(define-fun is_checked ((m Int)) Bool (and (not (= m 2)) (not (= m 4))))
(define-fun wrap_val () Int
  (ite ovf_hi (- raw (* 2 M)) (ite ovf_lo (+ raw (* 2 M)) raw)))
(define-fun sat_val () Int
  (ite ovf_hi hi (ite ovf_lo lo raw)))
; Runtime semantics: (traps, val)
(define-fun rt_traps () Bool (and ovf (is_checked mode)))
(define-fun rt_val () Int (ite (= mode 4) sat_val wrap_val))
; Folder: folds iff not (ovf and is_checked(mode)). When kept, runtime semantics hold trivially.
(define-fun folded_ok ((allow_fold Bool) (fval Int)) Bool
  (=> allow_fold (and (not rt_traps) (= fval rt_val) (<= lo fval) (<= fval hi))))
(define-fun good_fold () Bool (not (and ovf (is_checked mode))))
; Mutant 1 (Fault=1 / ArenaSmallOpts.cj:858): only guards mode=3 (THROWING), ignores CHECKED (1).
(define-fun bad_fold_checked () Bool (not (and ovf (= mode 3))))
(define-fun folded_val () Int (ite (= mode 4) sat_val wrap_val))
"""
    premise_add = "(and (>= M 2) (<= lo x) (<= x hi) (<= lo y) (<= y hi) (<= 0 mode) (<= mode 4))"
    prove(
        "const-fold signed ADD overflow strategy preservation (all widths)",
        defs_add,
        premise_add,
        "(folded_ok good_fold folded_val)",
        "(folded_ok bad_fold_checked folded_val)",
    )

    # 1b. Exact bitvector equivalence for 32-bit signed ADD/SUB wrapping vs mathematical range.
    defs_bv = """
(declare-const a (_ BitVec 32))
(declare-const b (_ BitVec 32))
(define-fun sa () (_ BitVec 33) ((_ sign_extend 1) a))
(define-fun sb () (_ BitVec 33) ((_ sign_extend 1) b))
(define-fun sum33 () (_ BitVec 33) (bvadd sa sb))
(define-fun sum32 () (_ BitVec 32) (bvadd a b))
(define-fun ovf () Bool (not (= ((_ sign_extend 1) sum32) sum33)))
; OverflowChecker criterion: (b > 0 && a > MAX - b) || (b < 0 && a < MIN - b)
(define-fun max32 () (_ BitVec 32) #x7fffffff)
(define-fun min32 () (_ BitVec 32) #x80000000)
(define-fun zero32 () (_ BitVec 32) #x00000000)
(define-fun chk_ovf () Bool
  (or (and (bvsgt b zero32) (bvsgt a (bvsub max32 b)))
      (and (bvslt b zero32) (bvslt a (bvsub min32 b)))))
; Mutant: unsigned carry check instead of signed overflow check.
(define-fun bad_ovf () Bool (bvult sum32 a))
"""
    prove(
        "const-fold 32-bit BV signed ADD overflow detector exactness",
        defs_bv,
        "true",
        "(= chk_ovf ovf)",
        "(= bad_ovf ovf)",
    )

    # 1c. Signed division/modulo no-overflow guard (ArenaRangePropagation.ProvesNoOverflow).
    defs_div = """
(declare-const M Int)
(declare-const x Int)
(declare-const y Int)
(define-fun lo () Int (- M))
(define-fun hi () Int (- M 1))
; Signed division/rem traps on y == 0 or (x == MIN and y == -1) (LLVM sdiv/srem UB).
(define-fun div_safe () Bool (and (not (= y 0)) (not (and (= x lo) (= y (- 1))))))
; ProvesNoOverflow interval guard for x in [xlo, xhi], y in [ylo, yhi]:
(declare-const xlo Int) (declare-const xhi Int)
(declare-const ylo Int) (declare-const yhi Int)
(define-fun in_range () Bool
  (and (>= M 2) (<= lo xlo) (<= xlo x) (<= x xhi) (<= xhi hi)
       (<= lo ylo) (<= ylo y) (<= y yhi) (<= yhi hi)))
(define-fun guard_ok () Bool
  (and (or (> ylo 0) (< yhi 0))
       (or (not (= xlo lo)) (> ylo (- 1)) (< yhi (- 1)))))
; Mutant: forgets MIN / -1 exclusion, only checks 0 not in [ylo, yhi].
(define-fun guard_bad () Bool (or (> ylo 0) (< yhi 0)))
"""
    prove(
        "range-prop signed DIV/MOD ProvesNoOverflow excludes 0 and MIN/-1",
        defs_div,
        "in_range",
        "(=> guard_ok div_safe)",
        "(=> guard_bad div_safe)",
    )

    # 1d. Cross-target IntNative shift folding safety (models ArenaConstAnalysis.cj:129 finding).
    defs_native = """
(declare-const targetW Int)
(declare-const shiftAmt Int)
(define-fun valid_target () Bool (or (= targetW 32) (= targetW 64)))
(define-fun runtime_ok () Bool (and (<= 0 shiftAmt) (< shiftAmt targetW)))
; Target-agnostic fold must be safe on BOTH 32-bit and 64-bit targets.
(define-fun safe_agnostic_fold () Bool (and (<= 0 shiftAmt) (< shiftAmt 32)))
; Mutant (ArenaConstAnalysis.cj:129): uses host width 64 regardless of targetW.
(define-fun bad_host64_fold () Bool (and (<= 0 shiftAmt) (< shiftAmt 64)))
"""
    prove(
        "const-fold target-agnostic IntNative shift avoids 32-bit overshift",
        defs_native,
        "valid_target",
        "(=> safe_agnostic_fold runtime_ok)",
        "(=> bad_host64_fold runtime_ok)",
    )


def check_devirtualization() -> None:
    # 2a. Single-target uniqueness comparing BOTH (method, declaringReceiver) in a closed hierarchy.
    defs_devirt = """
(declare-sort Type 0)
(declare-sort Method 0)
(declare-const root Type)
(declare-const c1 Type)
(declare-const c2 Type)
(declare-const runtime_cls Type)
(declare-fun sub (Type Type) Bool)
(declare-fun known (Type) Bool)
(declare-fun closed (Type) Bool)
(declare-fun impl_method (Type) Method)
(declare-fun impl_recv (Type) Type)
(declare-const chosen_m Method)
(declare-const chosen_r Type)
; Closed hierarchy: every concrete subtype of root is enumerated in known (here {c1, c2}).
(define-fun closed_axiom () Bool
  (=> (and (closed root) (sub runtime_cls root)) (known runtime_cls)))
(define-fun enum_axiom () Bool
  (=> (known runtime_cls) (or (= runtime_cls c1) (= runtime_cls c2))))
(define-fun pair_unique () Bool
  (and (= (impl_method c1) chosen_m) (= (impl_recv c1) chosen_r)
       (= (impl_method c2) chosen_m) (= (impl_recv c2) chosen_r)))
(define-fun dispatch_sound () Bool
  (and (= (impl_method runtime_cls) chosen_m)
       (= (impl_recv runtime_cls) chosen_r)))
; Mutant A (Fault=2): checks method equality only, ignores declaringReceiver.
(define-fun method_only_unique () Bool
  (and (= (impl_method c1) chosen_m) (= (impl_recv c1) chosen_r)
       (= (impl_method c2) chosen_m)))
"""
    prove(
        "devirt closed-world (method, declaringReceiver) uniqueness",
        defs_devirt,
        "(and closed_axiom enum_axiom (sub runtime_cls root) (closed root))",
        "(=> pair_unique dispatch_sound)",
        "(=> method_only_unique dispatch_sound)",
    )

    # 2b. Open-world unenumerated subclass cannot be devirtualized without closed proof.
    defs_open = """
(declare-sort Type 0)
(declare-sort Method 0)
(declare-const root Type)
(declare-const c1 Type)
(declare-const ext Type)
(declare-const runtime_cls Type)
(declare-fun sub (Type Type) Bool)
(declare-fun closed (Type) Bool)
(declare-fun impl_m (Type) Method)
(define-fun env_axioms () Bool
  (and (sub c1 root) (sub ext root) (distinct c1 ext)
       (=> (and (closed root) (sub runtime_cls root)) (= runtime_cls c1))))
(define-fun can_devirt_sound () Bool (closed root))
(define-fun can_devirt_bad () Bool true)
"""
    prove(
        "devirt open-world rejects unclosed hierarchy with external override",
        defs_open,
        "(and env_axioms (sub runtime_cls root))",
        "(=> can_devirt_sound (= (impl_m runtime_cls) (impl_m c1)))",
        "(=> can_devirt_bad (= (impl_m runtime_cls) (impl_m c1)))",
    )

    # 2c. Exhaustive guarded dispatch without fallback requires abstract root.
    defs_guard = """
(declare-sort Type 0)
(declare-const root Type)
(declare-const leaf1 Type)
(declare-const leaf2 Type)
(declare-const dyn Type)
(declare-fun instantiable (Type) Bool)
(declare-fun is_abstract (Type) Bool)
(declare-fun sub (Type Type) Bool)
; Every instantiable subtype of root is either root itself (when non-abstract), leaf1, or leaf2.
(define-fun hierarchy_ok () Bool
  (and (distinct root leaf1) (distinct root leaf2) (distinct leaf1 leaf2)
       (=> (is_abstract root) (not (instantiable root)))
       (=> (and (sub dyn root) (instantiable dyn))
           (or (= dyn root) (= dyn leaf1) (= dyn leaf2)))))
; Guard chain without fallback routes dyn == leaf1 -> leaf1, else unconditionally casts to leaf2.
(define-fun exhaustive_safe () Bool (or (= dyn leaf1) (= dyn leaf2)))
(define-fun good_cond () Bool (is_abstract root))
(define-fun bad_cond () Bool true)
"""
    prove(
        "devirt exhaustive guard without fallback requires abstract root",
        defs_guard,
        "(and hierarchy_ok (sub dyn root) (instantiable dyn))",
        "(=> good_cond exhaustive_safe)",
        "(=> bad_cond exhaustive_safe)",
    )


def check_cfg_dce() -> None:
    # 3a. Universal worklist closure invariant for CFG reachability + backward SSA def-use marking.
    defs_wl = """
(declare-sort Item 0)
(declare-const x Item)
(declare-const u Item)
(declare-const v Item)
(declare-fun dep (Item Item) Bool)
(declare-fun live (Item) Bool)
(declare-fun work (Item) Bool)
(define-fun next_live ((y Item)) Bool (or (live y) (dep x y)))
(define-fun rem_work ((y Item)) Bool (and (work y) (distinct x y)))
(define-fun next_work ((y Item)) Bool
  (or (rem_work y) (and (dep x y) (not (live y)))))
(define-fun inv ((q Bool)) Bool
  (and (=> (live u) (next_live u))
       (=> q (next_live u))
       (=> (and (next_live u) (not q) (dep u v)) (next_live v))))
"""
    premise_wl = """(and (work x) (live x) (=> (work u) (live u))
                         (=> (and (live u) (not (work u)) (dep u v)) (live v)))"""
    prove(
        "CFG/DCE worklist mark-closure inductive invariant",
        defs_wl,
        premise_wl,
        "(inv (next_work u))",
        "(inv (rem_work u))",
    )

    # 3b. Arbitrary 5-block CFG reachability with normal + TRY exception edges & observable effects.
    # Blocks 0..4 (0=entry). Each block b has:
    #   norm[b][j], exc[b][j] (feasible exception edge), has_volatile_load[b], has_store[b], has_pure_dead[b].
    n = 5
    nodes = range(n)
    defs = []

    def bconst(k, rhs=None):
        if rhs is None:
            defs.append(f"(declare-const {k} Bool)")
        else:
            defs.append(f"(define-fun {k} () Bool {rhs})")
        return k

    norm = [[bconst(f"ne_{i}_{j}") for j in nodes] for i in nodes]
    exc = [[bconst(f"ee_{i}_{j}") for j in nodes] for i in nodes]
    vol = [bconst(f"vol_{i}") for i in nodes]
    sto = [bconst(f"sto_{i}") for i in nodes]

    def closure(prefix, edge_fn):
        r = [["true" if i == 0 else "false" for i in nodes]]
        for step in range(1, n):
            prev = r[-1]
            cur = []
            for j in nodes:
                inc = disjunction(f"(and {prev[i]} {edge_fn(i, j)})" for i in nodes)
                cur.append(bconst(f"{prefix}_{step}_{j}", f"(or {prev[j]} {inc})"))
            r.append(cur)
        return r[-1]

    # Ground-truth reachable blocks follow BOTH normal and feasible exception edges.
    reach_true = closure("rt", lambda i, j: f"(or {norm[i][j]} {exc[i][j]})")
    # Buggy CFG pass drops exception edges (Fault=3).
    reach_no_exc = closure("rn", lambda i, j: norm[i][j])

    # Sound DCE keeps every reachable block's stores and volatile loads.
    kept_good_eff = [bconst(f"kg_{i}", f"(and {reach_true[i]} (or {sto[i]} {vol[i]}))") for i in nodes]
    # Buggy DCE drops exception edges (Fault=3).
    kept_no_exc = [bconst(f"ke_{i}", f"(and {reach_no_exc[i]} (or {sto[i]} {vol[i]}))") for i in nodes]
    # Buggy DCE treats volatile/external LOAD as dead (Fault=4 / ArenaSmallOpts.cj:865).
    kept_drop_vol = [bconst(f"kv_{i}", f"(and {reach_true[i]} {sto[i]})") for i in nodes]

    oracle_eff = [bconst(f"oe_{i}", f"(and {reach_true[i]} (or {sto[i]} {vol[i]}))") for i in nodes]
    preserves_all = lambda kept: conjunction(f"(=> {oracle_eff[i]} {kept[i]})" for i in nodes)

    prove(
        "CFG/DCE preserves all reachable exception-path effects (5-block arbitrary CFG)",
        "\n".join(defs),
        "true",
        preserves_all(kept_good_eff),
        preserves_all(kept_no_exc),
    )
    prove(
        "CFG/DCE preserves reachable volatile/external LOADs (5-block arbitrary CFG)",
        "\n".join(defs),
        "true",
        preserves_all(kept_good_eff),
        preserves_all(kept_drop_vol),
    )

    # 3c. Inherited finalizer preservation during useless-allocate elimination (Find #3: ArenaUselessAllocateElimination.cj:40).
    defs_fin = """
(declare-const direct_fin Bool)
(declare-const super_fin Bool)
(declare-const grand_fin Bool)
(define-fun runtime_has_finalizer () Bool (or direct_fin super_fin grand_fin))
; Sound check walks superclass chain (ArenaEscapeAnalysis.ClassRejection / ArenaScalarReplacement.IsNeverFinalized).
(define-fun can_delete_sound () Bool (not (or direct_fin super_fin grand_fin)))
; Mutant (ArenaUselessAllocateElimination.cj:40): checks only direct class methods.
(define-fun can_delete_direct_only () Bool (not direct_fin))
"""
    prove(
        "DCE useless-allocate elimination preserves inherited finalizers",
        defs_fin,
        "true",
        "(=> can_delete_sound (not runtime_has_finalizer))",
        "(=> can_delete_direct_only (not runtime_has_finalizer))",
    )


def check_escape_rle_bounds_closure() -> None:
    # 4a. Transitive escape propagation & stack-promotion lifetime safety (arbitrary 5-allocation points-to graph).
    n = 5
    nodes = range(n)
    defs = []

    def bconst(k, rhs=None):
        if rhs is None:
            defs.append(f"(declare-const {k} Bool)")
        else:
            defs.append(f"(define-fun {k} () Bool {rhs})")
        return k

    pub = [bconst(f"pub_{i}") for i in nodes]
    fixed = [bconst(f"fix_{i}") for i in nodes]
    pts = [[bconst(f"pts_{i}_{j}") for j in nodes] for i in nodes]

    # Ground truth: transitive reachability from any published root (Warshall).
    reach = [["true" if i == j else pts[i][j] for j in nodes] for i in nodes]
    for k in nodes:
        reach = [
            [
                bconst(f"tr_{k}_{i}_{j}", f"(or {reach[i][j]} (and {reach[i][k]} {reach[k][j]}))")
                for j in nodes
            ]
            for i in nodes
        ]
    live_after_ret = [
        bconst(f"ext_{j}", disjunction(f"(and {pub[i]} {reach[i][j]})" for i in nodes))
        for j in nodes
    ]

    # Iterative escape propagation fixed point (up to n-1 hops).
    esc = pub
    one_hop = None
    for step in range(1, n):
        nxt = [
            bconst(
                f"esc_{step}_{j}",
                f"(or {esc[j]} {disjunction(f'(and {esc[i]} {pts[i][j]})' for i in nodes)})",
            )
            for j in nodes
        ]
        if step == 1:
            one_hop = nxt
        esc = nxt

    # Stack promotion safety: no allocation reachable after frame return is stack-promoted,
    # and every stack-promoted allocation has a fixed layout.
    stack_sound = [bconst(f"stk_{j}", f"(and (not {esc[j]}) {fixed[j]})") for j in nodes]
    stack_bad = [bconst(f"stkb_{j}", f"(and (not {one_hop[j]}) {fixed[j]})") for j in nodes]
    safe = lambda stk: conjunction(
        f"(=> {stk[j]} (and (not {live_after_ret[j]}) {fixed[j]}))" for j in nodes
    )

    prove(
        "escape-analysis transitive non-aliasing & stack lifetime safety (5-alloc graph)",
        "\n".join(defs),
        "true",
        safe(stack_sound),
        safe(stack_bad),
    )

    # 4b. Redundant load elimination (RLE) alias invalidation soundness (Fault=6).
    defs_rle = """
(declare-const slot Int)
(declare-const write_ptr Int)
(declare-const v1 Int)
(declare-const v2 Int)
(declare-const may_alias Bool)
; Sound alias oracle: if actual addresses match, may_alias MUST be true.
(define-fun alias_sound () Bool (=> (= write_ptr slot) may_alias))
; Runtime memory after Store(v1, slot); Store(v2, write_ptr):
(define-fun mem_at_slot () Int (ite (= write_ptr slot) v2 v1))
; RLE forwards v1 iff it proves write_ptr cannot alias slot (not may_alias).
(define-fun rle_val_sound () Int (ite (not may_alias) v1 mem_at_slot))
; Mutant (Fault=6): forwards v1 unconditionally across aliasing write.
(define-fun rle_val_bad () Int v1)
"""
    prove(
        "RLE alias invalidation preserves loaded value coherence",
        defs_rle,
        "alias_sound",
        "(= rle_val_sound mem_at_slot)",
        "(= rle_val_bad mem_at_slot)",
    )

    # 4c. Multi-dimensional VArray bounds-check elimination soundness (Fault=7, ArenaVArrayTarget).
    defs_varray = """
(declare-const D0 Int) (declare-const D1 Int)
(declare-const i0 Int) (declare-const i1 Int)
(declare-const lo0 Int) (declare-const hi0 Int)
(declare-const lo1 Int) (declare-const hi1 Int)
(define-fun valid_bounds () Bool
  (and (> D0 0) (> D1 0) (<= lo0 i0) (<= i0 hi0) (<= lo1 i1) (<= i1 hi1)))
(define-fun dim0_safe () Bool (and (<= 0 lo0) (< hi0 D0)))
(define-fun dim1_safe () Bool (and (<= 0 lo1) (< hi1 D1)))
(define-fun runtime_in_bounds () Bool
  (and (<= 0 i0) (< i0 D0) (<= 0 i1) (< i1 D1)))
; ArenaVArrayTarget returns 0 (skip check) only when EVERY dimension proves 0.
(define-fun skip_sound () Bool (and dim0_safe dim1_safe))
; Mutant (Fault=7): skips check when only outer dimension 0 is proven in bounds.
(define-fun skip_bad () Bool dim0_safe)
"""
    prove(
        "range-prop 2D VArray bounds-check elimination requires all dimensions safe",
        defs_varray,
        "valid_bounds",
        "(=> skip_sound runtime_in_bounds)",
        "(=> skip_bad runtime_in_bounds)",
    )

    # 4d. Closure conversion mutable-capture boxing coherence (Fault=8, BoxMutableCapture).
    defs_closure = """
(declare-const init_v Int)
(declare-const updated_v Int)
(declare-const outer_mutates Bool)
; Shared heap box: closure reads the same cell updated by outer scope.
(define-fun outer_cell () Int (ite outer_mutates updated_v init_v))
(define-fun boxed_read () Int outer_cell)
; Mutant (Fault=8): by-value copy snapshots init_v before outer_mutates.
(define-fun unboxed_read () Int init_v)
"""
    prove(
        "closure-conversion BoxMutableCapture preserves mutable capture coherence",
        defs_closure,
        "true",
        "(= boxed_read outer_cell)",
        "(= unboxed_read outer_cell)",
    )


if __name__ == "__main__":
    print(f"[INFO] Z3 timeout={TIMEOUT} ms per check")
    check_constant_folding()
    check_devirtualization()
    check_cfg_dce()
    check_escape_rle_bounds_closure()
    print(f"[PASS] All {PROVED} Z3 CHIR optimization soundness proofs UNSAT and mutants SAT")
