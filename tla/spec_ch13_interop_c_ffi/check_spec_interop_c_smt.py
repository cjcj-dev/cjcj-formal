#!/usr/bin/env python3
"""Refute both differences between Chapter 13 and a reference validator.
The Cangjie implementation is compared separately by the runner.
"""
from z3 import (And, Bool, Bools, If, Implies, Int, Ints, Not, Or, Solver,
                get_version_string, sat, unsat)

TIMEOUT = 15000


def among(x, *values):
    return Or(*(x == v for v in values))


def main():
    solver = Solver()
    solver.set(timeout=TIMEOUT)
    proofs = controls = 0
    print(f"Z3 {get_version_string()} timeout={TIMEOUT}ms")

    def query(label, expected, *facts):
        solver.push()
        solver.add(*facts)
        outcome = solver.check()
        if outcome != expected:
            why = solver.model() if outcome == sat else solver.reason_unknown()
            raise AssertionError(f"{label}: expected {expected}, got {outcome} {why}")
        solver.pop()

    def prove(label, legal, accept, *domain, weak=None, strict=None):
        nonlocal proofs, controls
        # Both kinds of input must exist in exactly the proof domain.
        query(label + " positive", sat, *domain, legal)
        query(label + " negative", sat, *domain, Not(legal))
        query(label + " Soundness", unsat, *domain, accept, Not(legal))
        query(label + " Completeness", unsat, *domain, legal, Not(accept))
        proofs += 2
        print(f"[SMT] {label}  Soundness UNSAT  Completeness UNSAT")
        for direction, mutant, want in (("unsound", weak, False), ("FP", strict, True)):
            if mutant is not None:
                query(label + " " + direction, sat, *domain, legal == want, mutant != want)
                controls += 1
                print(f"  [control] {direction} mutant SAT")

    # Type Mapping L356-390,425,505,544,580,699,746 and CType Interface L766-801.
    names = ("Unit Bool Int8 UInt8 Int16 UInt16 Int32 UInt32 Int64 UInt64 "
             "IntNative UIntNative Float32 Float64 CString CPointer VArray "
             "Struct CFunc CType Array Function Other").split()
    kind = dict(zip(names, range(len(names))))
    unit, cstring, ptr, va, struct, callback = [kind[k] for k in
        ("Unit", "CString", "CPointer", "VArray", "Struct", "CFunc")]
    t = Int("constructor")
    domain = And(t >= 0, t < len(names))
    child, child_ok, type_ann, intrinsic, sig = Bools("child childOK typeAnno structValid signatureValid")
    fields = Bool("allFieldsValid")
    # Structural induction. intrinsic and sig summarize intrinsic well-formedness.
    scalar = among(t, *(kind[k] for k in
        "Bool Int8 Int16 Int32 Int64 IntNative UInt8 UInt16 UInt32 UInt64 UIntNative Float32 Float64 Unit".split()))
    member = Or(scalar, t == cstring, And(t == ptr, child), And(t == va, child),
                And(t == struct, type_ann, intrinsic), And(t == callback, sig))
    # Classify by tag range then discharge constructor-specific obligations.
    checked = And(t <= callback, Implies(And(t >= ptr, t <= va), child_ok),
                  Implies(t == struct, And(type_ann, intrinsic)), Implies(t == callback, sig))
    types = (domain, child == child_ok)
    prove("CType closure (leaf + constructor step)", member, checked, *types,
          weak=Or(checked, t == ptr), strict=And(checked, t != va))
    # Universal list check by induction for fields, parameters, block members
    # and heterogeneous variadic arguments. No common type required.
    nil, head, tail, bad_head, bad_tail = Bools("nil head tail badHead badTail")
    prove("all slots (nil/cons)", Or(nil, And(head, tail)),
          If(nil, True, Not(Or(bad_head, bad_tail))),
          bad_head == Not(head), bad_tail == Not(tail), weak=Or(nil, head))
    inherit, implement, extend = Bools("inherit implement extend")
    prove("CType implicit membership only", And(member, Not(Or(inherit, implement, extend))),
          Not(Or(Not(checked), inherit, implement, extend)), *types, weak=checked)
    # Slots 0..5 = result, pointee, field, parameter, vararg, array element.
    slot = Int("slot")
    permitted = And(member, Implies(t == unit, among(slot, 0, 1)),
                    Implies(t == va, slot != 0))
    use = And(checked, If(slot == 0, t != va, Or(slot == 1, t != unit)))
    prove("Unit / VArray placement", permitted, use, *types,
          slot >= 0, slot <= 5, weak=checked, strict=And(use, t != unit))

    # Structs L634,672-705,738. Enum/capture restrictions apply at use sites.
    generic, enum, closure, flexible, layout = Bools("generic enumPayload closure flexible layoutMatches")
    struct_decl = And(type_ann, fields, Not(generic), Not(implement), Not(extend))
    struct_use = And(Not(enum), Not(closure), Not(flexible), layout)
    decl_error = Or(Not(type_ann), Not(fields), generic, implement, extend)
    mapping_error = Or(flexible, Not(layout))
    struct_ok = Not(Or(decl_error, mapping_error, enum, closure))
    prove("@C struct declaration + uses", And(struct_decl, struct_use), struct_ok,
          weak=Not(Or(decl_error, mapping_error, enum)), strict=And(struct_ok, Bool("nonempty")))

    # The foreign Keyword and @C L75-122 and CFunc L130-211.
    ann = Bool("functionAnno")
    function, top, foreign, modifier, body, typed_p, typed_r = Bools(
        "function top foreign modifier body explicitParams explicitResult")
    varargs, last, extras = Bools("ellipsis trailing allExtraSlots")
    named, default, external, params, result = Bools("named default external paramsOK resultOK")
    signature = And(params, result, Not(Or(named, default, external)))
    signature_error = Or(named, default, Not(params), Not(result), external)
    prove("CFunc signature", signature, Not(signature_error),
          weak=Not(Or(named, default, Not(params), Not(result))))
    target = And(function, top, Not(generic))
    imported = And(foreign, Not(body), Not(modifier), typed_p, typed_r,
                   Implies(varargs, And(last, extras)))
    exported = And(Not(foreign), ann, Not(varargs))
    valid_decl = And(target, Or(imported, exported), signature)
    faulty = Or(Not(function), Not(top), generic, Not(Or(ann, foreign)),
                And(foreign, Or(body, modifier, Not(typed_p), Not(typed_r))),
                And(varargs, Or(Not(foreign), Not(last), Not(extras))), signature_error)
    prove("@C function / implicit foreign / varargs", valid_decl, Not(faulty),
          weak=Or(Not(faulty), And(imported, generic)), strict=And(Not(faulty), ann))

    # L211. Fold external dependencies up from a leaf, through pointers
    # and arrays, and across all child slots of a signature.
    is_leaf, outer_param, left_dep, right_dep = Bools("leaf outerParam leftDep rightDep")
    closed_l, closed_r = Bools("closedL closedR")
    dependent = Or(And(is_leaf, outer_param), And(Not(is_leaf), Or(left_dep, right_dep)))
    prove("external dependency propagation", Not(dependent),
          If(is_leaf, Not(outer_param), And(closed_l, closed_r)),
          closed_l == Not(left_dep), closed_r == Not(right_dep),
          weak=Not(And(is_leaf, outer_param)))

    # A free reference can cross a CFunc boundary via a nested closure.
    lam, receiver, local, global_, crosses, nested = Bools(
        "isCFuncLambda receiver local global crosses indirectly")
    free = Or(receiver, And(Not(local), Not(global_), Or(crosses, nested)))
    allowed_ref = Or(Not(lam), Not(free))
    captures = And(lam, Or(receiver, And(Or(nested, crosses), Not(Or(local, global_)))))
    prove("CFunc capture prohibition", allowed_ref, Not(captures),
          weak=Not(And(lam, Or(receiver, crosses))), strict=And(Not(captures), Not(And(lam, global_))))

    # unsafe Context L24-41, CFunc L190, Pointers L440-444, Array Type L544-550.
    block, unsafe_fn, unsafe_body, cfunc = Bools("block unsafeFn unsafeBody cfunc")
    context = Or(block, unsafe_body)
    # call, value, +, -, read, write, cast, acquire, release, null, isNull,
    # pointer<->CFunc construction (assume well-typed operands).
    op = Int("operation")
    legal_op = Or(And(op == 0, Or(context, Not(Or(unsafe_fn, cfunc)))),
                  And(op == 1, Not(unsafe_fn)), And(op >= 2, op <= 8, context), op >= 9)

    def gate(call_guard):
        requires = Or(And(op == 0, call_guard), among(op, 2, 3, 4, 5, 6, 7, 8))
        return Not(Or(And(requires, Not(block), Not(unsafe_body)), And(op == 1, unsafe_fn)))

    prove("unsafe calls, first-class values and pointer operations", legal_op,
          gate(Or(unsafe_fn, cfunc)), op >= 0, op <= 11, weak=gate(unsafe_fn), strict=gate(True))

    # Pointer and callback constructors, L196 and L489. Direction selects
    # the target type, t classifies the operand. Null is the zero-arg pointer.
    to_ptr, nullary, good_target = Bools("toPtr nullary goodTarget")
    construction = And(good_target, Or(And(to_ptr, nullary),
        And(Not(nullary), member, Or(And(to_ptr, t == callback), And(Not(to_ptr), t == ptr)))))
    constructor_ok = If(nullary, And(to_ptr, good_target),
                        And(good_target, checked, t == If(to_ptr, callback, ptr)))
    prove("CPointer and CFunc interconversion", construction, constructor_ok, *types,
          weak=Or(constructor_ok, And(nullary, Not(to_ptr))))

    # inout Parameters L236-265 and VArray Type L595-613.
    # same = same base type after decay. Formal 0 scalar, 1 CPointer<T>,
    # 2 CPointer<VArray<T,N>>, 3 VArray<T,N>.
    formal, n, m = Ints("formal actualSize formalSize")
    var, direct, indirect, same, zero = Bools("var classRoot classAncestor sameBase zeroSized")
    array = t == va
    match = Or(And(among(formal, 1, 2), same),
               And(formal == 3, array, same, n == m))
    valid_arg = And(cfunc, context, member, t != cstring, t != unit, var,
                    Not(direct), Not(indirect), match)
    invalid_place = Or(Not(var), direct, indirect, t == unit, t == cstring, Not(checked))
    mismatch = Or(Not(same), formal == 0, And(formal == 3, Or(Not(array), n != m)))
    ref_ok = Not(Or(invalid_place, mismatch, Not(cfunc), Not(context)))
    bounds = (*types, formal >= 0, formal <= 3, n >= 0, m >= 0,
              Implies(And(array, n == 0), zero))
    prove("inout origin, CType, target and decay", valid_arg, ref_ok, *bounds,
          weak=And(Not(invalid_place), cfunc, context, same), strict=And(ref_ok, Not(zero)))
    byref = Bool("inout")
    prove("VArray formal requires exact inout", And(byref, array, n == m, same),
          Not(Or(Not(byref), Not(array), Not(same), n != m)), *bounds,
          weak=And(array, same, byref))
    # Compose the slot, signature, declaration and call rules. The formal
    # shape is independently checked by inout. params/result summarize the
    # other slots. The marked expression must be legal in a non-Unit slot.
    invocation = And(valid_decl, valid_arg, permitted)
    validate = If(faulty, False, And(use, ref_ok))
    prove("declared C function through inout call", invocation, validate, *bounds,
          slot == 3, cfunc == Or(ann, foreign),
          weak=And(Not(faulty), use, Not(invalid_place), Not(mismatch)),
          strict=And(validate, formal != 2))
    # Calling Convention L316-339. Block annotation inherited by each member.
    block_anno, explicit, cdecl = Bools("foreignBlock explicitConv CDECL")
    present = Or(block_anno, explicit)
    valid_site = And(top, Or(block_anno, foreign, And(function, cfunc)))
    prove("@CallingConv default / explicit / block", Or(Not(present), And(cdecl, valid_site)),
          If(present, Not(Or(Not(top), Not(cdecl),
             And(Not(block_anno), Not(foreign), Or(Not(function), Not(cfunc))))), True),
          weak=Or(Not(present), valid_site))
    print(f"[SMT PASS] {proofs} implications, {controls} mutation witnesses")


if __name__ == "__main__":
    main()
