"""Override signatures: call safety, runtime layout, visibility and generic bounds."""
from harness import find, prove, z3
from z3 import And, Bools, BoolSort, Const, Consts, Function, If, Implies, IntSort, Ints, Not, Or

_L = z3.Datatype("Layout")
_L.declare("ref")
_L.declare("blob", ("size", IntSort()))
_L.declare("pair", ("one", _L), ("two", _L))
Layout = _L.create()

_R = z3.Datatype("RTy")
_R.declare("cls", ("cid", IntSort()))
_R.declare("ifc", ("iid", IntSort()))
_R.declare("struct", ("sid", IntSort()))
_R.declare("gen", ("gid", IntSort()))
_R.declare("opt", ("some", _R))
_R.declare("tup", ("fst", _R), ("snd", _R))
R = _R.create()

Below = Function("Below", R, R, BoolSort())                 # closed class/interface inheritance
Bound = Function("Bound", IntSort(), R)                     # the declared bound of a generic
Inst = Function("Inst", IntSort(), R)                       # its instantiation at the call site
Size = Function("Size", IntSort(), IntSort())


def bare(t):
    return Or(R.is_cls(t), R.is_ifc(t), R.is_struct(t), R.is_gen(t))


def leaf_layout(t):
    return If(R.is_struct(t), Layout.blob(Size(R.sid(t))), Layout.ref)


def at_call(t):
    return If(R.is_gen(t), Inst(R.gid(t)), t)


def strict_leaf(x, y):
    """IsSubtype(implicitBoxed: false) on class, interface, struct and generic leaves."""
    classlike = Or(R.is_cls(x), R.is_ifc(x))
    return Or(x == y, And(classlike, Or(R.is_cls(y), R.is_ifc(y)), Below(x, y)),
              And(R.is_gen(x), Bound(R.gid(x)) == y))       # TypeManager.cj isGenericSubtype


def generic_guard(parent, child):
    """CheckReturnOverrideByGeneric: a bare generic needs a class among its bounds."""
    return Or(Not(R.is_gen(child)), parent == child, R.is_cls(Bound(R.gid(child))))


def legal_generic(t):
    """CheckInstTyWithUpperbound, and a class bound admits only its subclasses."""
    g = R.gid(t)
    return Implies(R.is_gen(t), And(Or(R.is_cls(Inst(g)), R.is_ifc(Inst(g)), R.is_struct(Inst(g))),
                                    Or(R.is_cls(Bound(g)), R.is_ifc(Bound(g))),
                                    Implies(R.is_cls(Bound(g)), R.is_cls(Inst(g)))))


def returns():
    p, c, p2, c2 = Consts("p c p2 c2", R)
    legal = [bare(p), bare(c), legal_generic(p), legal_generic(c)]
    same_layout = leaf_layout(at_call(p)) == leaf_layout(at_call(c))
    prove("override.return-keeps-layout", legal + [strict_leaf(c, p), generic_guard(p, c)], same_layout,
          {"no-generic-guard": legal + [strict_leaf(c, p)],
           "boxed-subtyping": legal + [Or(strict_leaf(c, p), And(R.is_struct(c), R.is_ifc(p))), generic_guard(p, c)]})
    legal2 = legal + [bare(p2), bare(c2), legal_generic(p2), legal_generic(c2)]
    accepted = [strict_leaf(c, p), strict_leaf(c2, p2),
                generic_guard(R.tup(p, p2), R.tup(c, c2))]  # the guard sees a tuple, not a generic
    pair = lambda a, b: Layout.pair(leaf_layout(at_call(a)), leaf_layout(at_call(b)))
    class_only = [Implies(R.is_gen(t), R.is_cls(Bound(R.gid(t)))) for t in (c, c2)]
    prove("override.tuple-return-keeps-layout-for-class-bounds", legal2 + class_only + accepted,
          pair(p, p2) == pair(c, c2), {"interface-bounds": legal2 + accepted})
    find("F1.override-tuple-of-generics-changes-layout",
         legal2 + accepted + [R.is_gen(c), c == c2, p == p2, Not(pair(p, p2) == pair(c, c2))],
         "StructInheritanceChecker.cj:1468 checks only a bare generic; (T, T) over (I, I) is accepted "
         "and crashes when T is a struct (repro/override_tuple_generic.cj)")
    find("F2.strict-subtyping-of-interface-bounded-generic",
         [strict_leaf(R.gen(0), Bound(0)), R.is_ifc(Bound(0)), legal_generic(R.gen(0)),
          Not(leaf_layout(at_call(R.gen(0))) == leaf_layout(Bound(0)))],
         "TypeManager.cj:3967 accepts T <: I without boxing, so (T, T) converts to (I, I) in place "
         "and crashes when T is a struct (repro/generic_tuple_upcast.cj)")


def calls():
    """The caller sees only the parent signature. has(v, t): v may be stored in a slot of type t."""
    T, V = z3.DeclareSort("T"), z3.DeclareSort("V")
    has = Function("has", V, T, BoolSort())
    pp, pr, cp, cr = Consts("pp pr cp cr", T)
    v, out = Consts("v out", V)
    seen = [has(v, pp), Implies(has(v, cp), has(out, cr))]
    ret_ok = Implies(has(out, cr), has(out, pr))            # AreReturnTypesCompatible
    prove("override.liskov-call", seen + [cp == pp, ret_ok], And(has(v, cp), has(out, pr)),
          {"parameter-not-compared": seen + [ret_ok],
           "return-not-compared": seen + [cp == pp]})
    # Option arguments: CheckTypeCompatibility turns "not INCOMPATIBLE" into IDENTICAL.
    base, derived = Consts("base derived", R)
    arg_sub = And(R.is_cls(derived), R.is_cls(base), Below(derived, base))
    parent, child = R.opt(derived), R.opt(base)
    identical = lambda l, r: Or(l == r, And(R.is_opt(l), R.is_opt(r), Or(R.some(l) == R.some(r), arg_sub)))
    exact = lambda l, r: l == r
    prove("override.exact-parameter-identity", [exact(parent, child)], base == derived,
          {"one-way-enum-compatibility": [identical(parent, child)]})
    find("F3.option-parameter-identity-is-one-way", [arg_sub, base != derived, identical(parent, child)],
         "TypeManager.cj:2283 calls Option<Derived> and Option<Base> IDENTICAL, so `override` is "
         "accepted for a method that never overrides (repro/override_option_param.cj)")


def visibility():
    pub, prot, priv, cpub, cprot, cpriv = Bools("pub prot priv cpub cprot cpriv")
    one = lambda a, b, c: z3.AtMost(a, b, c, 1)
    file, pkg, mod, subclass = Bools("file pkg mod subclass")
    sites = [Implies(file, pkg), Implies(pkg, mod)]

    def sees(public, protected, private):
        return Or(public, And(protected, Or(mod, subclass)), And(private, file),
                  And(Not(public), Not(protected), Not(private), pkg))

    weak = [And(pub, Not(cpub)), And(prot, Not(Or(cpub, cprot))), And(Not(Or(pub, prot, priv)), cpriv)]
    legal = sites + [one(pub, prot, priv), one(cpub, cprot, cpriv), Not(priv)]
    called = [sees(pub, prot, priv)]
    prove("override.visibility-never-narrows", legal + called + [Not(Or(*weak))], sees(cpub, cprot, cpriv),
          {f"clause-{i}-dropped": legal + called + [Not(Or(*(weak[:i] + weak[i + 1:])))] for i in range(3)})
    widened = legal + [Not(Or(*weak)), Not(pub), cpub]
    prove("override.visibility-may-widen", widened + called, sees(cpub, cprot, cpriv),
          {"narrowed-instead": legal + called + [pub, Not(cpub)]})


def bounds():
    """CheckGenericTypeBoundsMapped: each child bound is above some parent bound."""
    T = z3.DeclareSort("B")
    Le = Function("Le", T, T, BoolSort())
    a = Const("a", T)
    parents, children = Consts("p0 p1 p2", T), Consts("c0 c1 c2", T)
    trans = [Implies(And(Le(a, p), Le(p, c)), Le(a, c)) for p in parents for c in children]
    legal_call = trans + [Le(a, p) for p in parents]        # the caller satisfied the parent's bounds
    looser = [Or(*[Le(p, c) for p in parents]) for c in children]
    prove("override.child-bounds-hold-for-every-caller", legal_call + looser, And(*[Le(a, c) for c in children]),
          {"last-child-bound-unchecked": legal_call + looser[:2],
           "child-tighter-than-parent": legal_call + [Or(*[Le(c, p) for p in parents]) for c in children]})


def run():
    calls()
    returns()
    visibility()
    bounds()
