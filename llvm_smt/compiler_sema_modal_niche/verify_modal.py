#!/usr/bin/env python3
"""Local Mode lattice, coercion and escape rules.

Hand transcription of LocalModeAnalysis.cj, ASTModalInfo.cj, ModalValue.cj and the
mode comparisons in TypeManager.cj. It does not run the compiler.

Regions, longest-lived first: HEAP, OUTER (any region older than the caller's),
CALLER, CURRENT. The checker sees only a mode and a RegionOrigins mask
(1 = internal, 2 = external). `denotes` states which regions a pair may stand for.
"""
import sys

from z3 import And, BitVec, BitVecVal, Bool, BoolVal, Const, EnumSort, If, Implies, Int, Not, Or

from harness import Suite

Mode, (NOT, FULL, HALF) = EnumSort("Mode", ["NOT", "FULL", "HALF"])
HEAP, OUTER, CALLER, CURRENT = range(4)


def sub_mode(a, b):                                   # ASTModalInfo.cj IsSubMode
    return Or(a == b, b == HALF)


def join(a, b):                                       # ModalValue.cj JoinResultModes
    return If(a == b, a, HALF)


def bit(mask, n):
    return (mask & BitVecVal(n, 2)) != 0


def denotes(mode, mask, region):
    """Regions a reference may live in. RegionOrigins yields 0 only for values that hold no
    reference (Nothing, a nullary enum constructor), so a reference never has mask 0."""
    return And(mask != 0, region >= HEAP, region <= CURRENT, If(
        mode == NOT, region == HEAP, If(
            mode == FULL,
            Or(And(bit(mask, 1), region == CURRENT), And(bit(mask, 2), region == CALLER)),
            Or(bit(mask, 1), region <= CALLER))))


def return_accepts(src, mask, ret, boxes, check_origin=True, check_box=True):
    """CheckReturn outside an exclave, for a value that is not Copyable."""
    bad = Or(bit(mask, 1) if check_origin else BoolVal(False),
             boxes if check_box else BoolVal(False))
    return And(sub_mode(src, ret), Not(And(ret != NOT, src != NOT, bad)))


def store_accepts(src, smask, slot, dmask, check_region=True):
    """CheckStore for a member slot, for a value that is not Copyable.

    HALF slots are writable only by their own constructor/finalizer and are excluded.
    """
    clash = And(smask != 0, dmask != 0, Or(smask != dmask, smask == 3))
    return And(sub_mode(src, slot), slot != HALF,
               Or(slot != FULL, Not(clash) if check_region else BoolVal(True)))


def store_box_accepts(dmask, slot_iface, slot_option_iface, src_class_like, option_guard=False):
    """The boxing guard in CheckStore. The real rule tests only lt.IsInterface()."""
    guarded = Or(slot_iface, slot_option_iface) if option_guard else slot_iface
    return Not(And(bit(dmask, 2), guarded, Not(src_class_like)))


def capture_accepts(src, closure, allow_full=False, need_half_closure=True):
    """ResolveRef on a captured variable."""
    return Or(src == NOT,
              And(src == HALF, closure == HALF if need_half_closure else BoolVal(True)),
              And(src == FULL, BoolVal(allow_full)))


def run(suite):
    a, b, c = (Const(n, Mode) for n in "abc")
    m, n = BitVec("m", 2), BitVec("n", 2)
    r, rd = Int("r"), Int("rd")
    prove, control = suite.prove, suite.control

    prove("mode.partial-order", [], And(
        sub_mode(a, a),
        Implies(And(sub_mode(a, b), sub_mode(b, a)), a == b),
        Implies(And(sub_mode(a, b), sub_mode(b, c)), sub_mode(a, c))))
    prove("mode.half-is-top-and-heap-local-incomparable", [], And(
        sub_mode(a, HALF), Not(sub_mode(NOT, FULL)), Not(sub_mode(FULL, NOT))))
    prove("mode.join-is-least-upper-bound", [], And(
        sub_mode(a, join(a, b)), sub_mode(b, join(a, b)), join(a, b) == join(b, a),
        join(a, join(b, c)) == join(join(a, b), c),
        Implies(And(sub_mode(a, c), sub_mode(b, c)), sub_mode(join(a, b), c))))
    swap = lambda x, y: Or(sub_mode(x, y), And(x != HALF, y != HALF))      # NOT and FULL interchangeable
    control("mode.partial-order-with-heap-local-cycle", [], Implies(And(swap(a, b), swap(b, a)), a == b))
    control("mode.heap-local-comparable", [], Not(swap(FULL, NOT)))
    control("mode.join-keeps-left", [], sub_mode(b, a))
    prove("coercion.monotone", [sub_mode(a, b), denotes(a, m, r)], denotes(b, m, r))
    control("coercion.full-below-heap", [Or(sub_mode(a, b), And(a == FULL, b == NOT)),
                                         denotes(a, m, r)], denotes(b, m, r))

    # Function subtyping / overriding: leaf replaces root. An argument valid for root must
    # be valid for leaf, and a leaf result must be valid wherever a root result is.
    lp, rp, lr, rr, arg, want = (Const(x, Mode) for x in ("lp", "rp", "lr", "rr", "arg", "want"))
    usable = And(sub_mode(arg, lp), sub_mode(lr, want))
    call = [sub_mode(arg, rp), sub_mode(rr, want)]
    prove("variance.function-substitution", [sub_mode(rp, lp), sub_mode(lr, rr), *call], usable)
    control("variance.covariant-parameter", [sub_mode(lp, rp), sub_mode(lr, rr), *call], usable)
    control("variance.contravariant-result", [sub_mode(rp, lp), sub_mode(rr, lr), *call], usable)

    boxes = Bool("boxes")
    ret_goal = And(r <= CALLER, Implies(b == NOT, r == HEAP), Implies(And(a != NOT, b != NOT), Not(boxes)))
    prove("escape.return", [denotes(a, m, r), return_accepts(a, m, b, boxes)], ret_goal)
    control("escape.return-ignores-origin",
            [denotes(a, m, r), return_accepts(a, m, b, boxes, check_origin=False)], ret_goal)
    control("escape.return-ignores-box",
            [denotes(a, m, r), return_accepts(a, m, b, boxes, check_box=False)], ret_goal)

    # FULL slot: same region as its container. NOT slot (heap field, global, static): heap only.
    store = [denotes(a, m, r), denotes(FULL, n, rd)]
    st_goal = If(b == FULL, r == rd, r == HEAP)
    prove("escape.store-without-boxing", [*store, store_accepts(a, m, b, n)], st_goal)
    control("escape.store-ignores-region", [*store, store_accepts(a, m, b, n, check_region=False)], st_goal)
    prove("escape.heap-field-and-global", [denotes(a, m, r), sub_mode(a, NOT)], r == HEAP)
    copy = Bool("copy")
    control("escape.non-copy-treated-as-copy", [denotes(a, m, r), Or(copy, sub_mode(a, NOT))], r == HEAP)

    # A heap closure may hold heap values only; a local closure lives in CURRENT.
    closure_region = If(b == NOT, HEAP, CURRENT)
    cap = [denotes(a, m, r), b != FULL]
    prove("escape.closure-capture", [*cap, capture_accepts(a, b)], r <= closure_region)
    prove("escape.closure-capture-is-never-full", [capture_accepts(a, b)], a != FULL)
    control("escape.capture-allows-full", [capture_accepts(a, b, allow_full=True)], a != FULL)
    control("escape.capture-full", [*cap, capture_accepts(a, b, allow_full=True)], r <= closure_region)
    control("escape.capture-half-in-heap-closure",
            [*cap, capture_accepts(a, b, need_half_closure=False)], r <= closure_region)

    # A FULL argument must be internal, so the callee's CALLER is one well-defined region.
    prove("call.full-argument-is-in-current-region",
          [denotes(FULL, m, r), Not(bit(m, 2))], r == CURRENT)
    control("call.external-full-argument", [denotes(FULL, m, r)], r == CURRENT)

    pick = Bool("pick")
    branch = [If(pick, denotes(a, m, r), denotes(b, n, r))]
    prove("origin.branch-union", branch, denotes(join(a, b), m | n, r))
    control("origin.branch-drops-one-side", branch, denotes(join(a, b), n, r))
    # BindProjection: a value projected out of an external FULL value becomes (HALF, 1).
    proj = [denotes(FULL, m, r), bit(m, 2)]
    prove("origin.external-projection", proj, denotes(HALF, BitVecVal(1, 2), r))
    control("origin.projection-stays-full", proj, denotes(FULL, BitVecVal(1, 2), r))

    # Boxing a struct into an external slot allocates outside the slot's region, so it must be
    # rejected whether the slot is I or ?I.
    iface, opt, cls = Bool("slot_is_I"), Bool("slot_is_option_I"), Bool("src_class_like")
    ext = [bit(n, 2), Not(And(iface, opt)), Or(iface, opt)]
    prove("box.store-into-interface-slot", [*ext, Not(opt), store_box_accepts(n, iface, opt, cls)], cls)
    control("box.store-without-guard", [*ext, Not(opt)], cls)
    prove("box.store-with-option-guard-added",
          [*ext, store_box_accepts(n, iface, opt, cls, option_guard=True)], cls)
    suite.fence("box.store-into-option-interface-slot", [*ext, store_box_accepts(n, iface, opt, cls)], cls,
                "packages/sema/src/TypeCheckExpr/LocalModeAnalysis.cj:499 CheckStore rejects boxing a "
                "@local! struct into an external slot of type I but not ?I; CheckReturn:451 rejects both")

    # A box may hold only references that live at least as long as the box. Boxing into I follows
    # the value's mode; boxing into ?I in an assignment or initializer gave a heap object. Both facts
    # were read from emitted IR (AUDIT.md, finding 2), so these two checks illustrate the finding and
    # do not transcribe a compiler rule.
    held = [denotes(a, m, r), a != NOT]
    follows_mode, dropped_mode = If(a == NOT, HEAP, CURRENT), HEAP
    prove("box.allocation-follows-mode", held, r <= follows_mode)
    suite.fence("box.option-box-allocation-drops-mode", held, r <= dropped_mode,
                "a @local! struct boxed into ?I by an assignment or initializer becomes a heap object holding "
                "local references; suspected cause (not confirmed): packages/sema/src/Desugar/AutoBoxing.cj:118 "
                "BoxExprIfNeeded drops the mode (callers :333, :342)")


if __name__ == "__main__":
    s = Suite()
    run(s)
    sys.exit(1 if s.failures else 0)
