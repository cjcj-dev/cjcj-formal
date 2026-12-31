"""Symbolic transcription of strict IsSubtype (implicitBoxed: false), one constructor deep.

`sub(x, y)` is the source rule at the root. It calls the uninterpreted `S` on components, so a
query about `sub` plus the hypothesis for `S` at the components is one step of an induction on type
depth. That covers every depth without quantifiers.
"""
from harness import z3
from z3 import And, BoolSort, Const, Function, IntSort, Or

_T = z3.Datatype("Ty")
_T.declare("nothing")
_T.declare("any")
_T.declare("nom", ("decl", IntSort()), ("arg", _T))          # class or interface, one type argument
_T.declare("val", ("vdecl", IntSort()), ("varg", _T))        # primitive, struct or enum
_T.declare("fun", ("par", _T), ("ret", _T))
_T.declare("tup", ("fst", _T), ("snd", _T))
_T.declare("arr", ("elem", _T))
_T.declare("alias", ("adecl", IntSort()), ("aarg", _T))
Ty = _T.create()

S = Function("S", Ty, Ty, BoolSort())                        # IsSubtype on components
Inh = Function("Inh", IntSort(), IntSort(), BoolSort())      # closed inheritance relation
Up = Function("Up", IntSort(), IntSort(), Ty, Ty)            # supertype argument after substitution


def tys(names):
    return [Const(n, Ty) for n in names.split()]


def both(kind, x, y):
    test = getattr(Ty, "is_" + kind)
    return And(test(x), test(y))


def classlike(t):
    return Or(Ty.is_nom(t), Ty.is_any(t))


def sub(x, y, par="contra", ret="co", arr="inv", nom_arg="inv"):
    """TypeManager.cj IsSubtype and ComputeSubtype. The keywords select a mutant."""
    p_ok = {"contra": S(Ty.par(y), Ty.par(x)), "co": S(Ty.par(x), Ty.par(y))}[par]
    r_ok = {"co": S(Ty.ret(x), Ty.ret(y)), "none": z3.BoolVal(True)}[ret]
    fwd, back = S(Ty.elem(x), Ty.elem(y)), S(Ty.elem(y), Ty.elem(x))
    a_ok = {"inv": And(fwd, back), "co": fwd, "contra": back}[arr]          # IsTyEqual
    image = Up(Ty.decl(x), Ty.decl(y), Ty.arg(x))
    n_ok = {"inv": Ty.arg(y) == image, "co": S(image, Ty.arg(y)), "drop": z3.BoolVal(True)}[nom_arg]
    return Or(x == y, Ty.is_nothing(x),
              And(Ty.is_any(y), classlike(x)),
              And(both("nom", x, y), Inh(Ty.decl(x), Ty.decl(y)), n_ok),
              And(both("fun", x, y), p_ok, r_ok),
              And(both("tup", x, y), S(Ty.fst(x), Ty.fst(y)), S(Ty.snd(x), Ty.snd(y))),
              And(both("arr", x, y), a_ok))


COVARIANT = (Ty.ret, Ty.fst, Ty.snd, Ty.elem)


def components(*ts):
    """Component tuples in both orders, since parameters and arrays also ask the reverse."""
    for field in COVARIANT + (Ty.par,):
        parts = [field(t) for t in ts]
        yield parts
        yield parts[::-1]


def inheritance(*ts):
    """Hypotheses on declarations: inheritance is a partial order (CheckInheritanceCycleDFS rejects
    cycles) and supertype arguments compose (readAllSuperTysNoSubst closes under substitution)."""
    out = []
    for a in ts:
        i = Ty.decl(a)
        out += [Inh(i, i), Up(i, i, Ty.arg(a)) == Ty.arg(a)]
        for b in ts:
            j = Ty.decl(b)
            out.append(z3.Implies(And(Inh(i, j), Inh(j, i)), i == j))
            for c in ts:
                k = Ty.decl(c)
                out += [z3.Implies(And(Inh(i, j), Inh(j, k)), Inh(i, k)),
                        z3.Implies(And(Inh(i, j), Inh(j, k)),
                                   Up(j, k, Up(i, j, Ty.arg(a))) == Up(i, k, Ty.arg(a)))]
    return out
