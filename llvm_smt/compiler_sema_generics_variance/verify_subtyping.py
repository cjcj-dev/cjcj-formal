"""Order laws, variance, alias-modulo laws and multiple bounds for strict subtyping."""
from harness import prove, z3
from types_model import S, Ty, components, inheritance, sub, tys
from z3 import And, BoolSort, Consts, Function, Implies, Int, Not, Or

x, y, z = tys("x y z")


def order_laws():
    prove("order.reflexive", [y == x], sub(x, y), {"unrelated-type": []})
    congruent = [Ty.is_fun(x), Ty.is_fun(y), S(Ty.par(y), Ty.par(x)), S(Ty.ret(x), Ty.ret(y))]
    prove("order.function-rule-is-complete", congruent, sub(x, y), {"return-unrelated": congruent[:3]})

    trans_ih = [Implies(And(S(a, b), S(b, c)), S(a, c)) for a, b, c in components(x, y, z)]
    base = trans_ih + inheritance(x, y, z)
    no_alias = [Not(Ty.is_alias(t)) for t in (x, y, z)]
    prove("order.transitive", base + no_alias + [sub(x, y), sub(y, z)], sub(x, z),
          {"inheritance-not-closed": trans_ih + no_alias + [sub(x, y), sub(y, z)],
           "component-ih-dropped": inheritance(x, y, z) + no_alias + [sub(x, y), sub(y, z)]})

    anti_ih = [Implies(And(S(a, b), S(b, a)), a == b) for a, b in components(x, y)]
    base = anti_ih + inheritance(x, y)
    prove("order.antisymmetric", base + [sub(x, y), sub(y, x)], x == y,
          {"return-ignored": base + [sub(x, y, ret="none"), sub(y, x, ret="none")],
           "class-argument-ignored": base + [sub(x, y, nom_arg="drop"), sub(y, x, nom_arg="drop")]})


def modulo_aliases():
    """SubstituteTypeAliasInTy runs before subtyping, so the relation is sub(E(x), E(y))."""
    E = Function("E", Ty, Ty)
    ts = (x, y, z)
    norm = [And(E(E(t)) == E(t), Not(Ty.is_alias(E(t)))) for t in ts]
    e = [E(t) for t in ts]
    trans_ih = [Implies(And(S(a, b), S(b, c)), S(a, c)) for a, b, c in components(*e)]
    anti_ih = [Implies(And(S(a, b), S(b, a)), a == b) for a, b in components(e[0], e[1])]
    inh = inheritance(*e)
    prove("alias.reflexive-modulo", norm + [Ty.is_alias(x), y == E(x)], And(sub(E(x), E(y)), sub(E(y), E(x))),
          {"not-the-expansion": norm + [Ty.is_alias(x)]})
    prove("alias.no-expansion-breaks-it", norm + [Ty.is_alias(x), Not(Ty.is_nothing(E(x)))], Not(sub(E(x), x)),
          {"target-is-nothing": norm + [Ty.is_alias(x)]})
    prove("alias.transitive-modulo", norm + trans_ih + inh + [sub(e[0], e[1]), sub(e[1], e[2])], sub(e[0], e[2]),
          {"middle-link-unexpanded": norm + trans_ih + inh + [sub(e[0], e[1]), sub(y, e[2])]})
    hyp = norm + anti_ih + inh + [sub(e[0], e[1]), sub(e[1], e[0])]
    prove("alias.antisymmetric-modulo", hyp, E(x) == E(y),
          {"one-direction-only": hyp[:-1]})
    prove("alias.expansion-hides-only-names", hyp + [Not(Ty.is_alias(x)), E(x) == x, E(y) == y], x == y,
          {"raw-equality-of-alias-names": hyp})


def variance():
    """has(v, t): value v may be stored in a slot of type t. S is assumed sound on components."""
    Val = z3.DeclareSort("Val")
    has = Function("has", Val, Ty, BoolSort())
    call = Function("call", Val, Val, Val)
    f, v = Consts("f v", Val)
    sound = [Implies(And(S(a, b), has(w, a)), has(w, b))
             for a, b in components(x, y) for w in (v, call(f, v))]
    # f is a value of x. Its caller sees y and passes any v the y signature allows.
    view = sound + [Ty.is_fun(x), Ty.is_fun(y), has(v, Ty.par(y)), x != y,
                    Implies(has(v, Ty.par(x)), has(call(f, v), Ty.ret(x)))]
    prove("variance.function-call-through-supertype", view + [sub(x, y)],
          And(has(v, Ty.par(x)), has(call(f, v), Ty.ret(y))),
          {"covariant-parameter": view + [sub(x, y, par="co")],
           "unchecked-return": view + [sub(x, y, ret="none")]})
    store = sound + [Ty.is_arr(x), Ty.is_arr(y), x != y]
    prove("variance.array-write-through-alias-view", store + [sub(x, y), has(v, Ty.elem(y))], has(v, Ty.elem(x)),
          {"covariant-array": store + [sub(x, y, arr="co"), has(v, Ty.elem(y))]})
    prove("variance.array-read-through-alias-view", store + [sub(x, y), has(v, Ty.elem(x))], has(v, Ty.elem(y)),
          {"contravariant-array": store + [sub(x, y, arr="contra"), has(v, Ty.elem(x))]})
    anti = [Implies(And(S(a, b), S(b, a)), a == b) for a, b in components(x, y)]
    prove("variance.array-is-invariant", anti + [Ty.is_arr(x), Ty.is_arr(y), sub(x, y)], Ty.elem(x) == Ty.elem(y),
          {"covariant-array": anti + [Ty.is_arr(x), Ty.is_arr(y), sub(x, y, arr="co")]})
    same = inheritance(x, y) + [Ty.is_nom(x), Ty.is_nom(y), Ty.decl(x) == Ty.decl(y)]
    prove("variance.generic-class-is-invariant", same + [sub(x, y)], Ty.arg(x) == Ty.arg(y),
          {"covariant-class-argument": same + [sub(x, y, nom_arg="co")]})


def multiple_bounds():
    """T <: B0 & B1 & B2. Le is the boxed relation that CheckInstTyWithUpperbound asks for."""
    Le = Function("Le", Ty, Ty, BoolSort())
    a, m, r = tys("a m r")
    bs = tys("b0 b1 b2")
    i = Int("i")
    pick = z3.If(i == 0, bs[0], z3.If(i == 1, bs[1], bs[2]))
    trans = [Implies(And(Le(p, q), Le(q, s)), Le(p, s)) for p, q, s in [(a, b, r) for b in bs] + [(a, m, b) for b in bs]]
    used = trans + [0 <= i, i < 3, Le(pick, r)]                 # isGenericSubtype: some bound <: r
    prove("bounds.instantiation-check-justifies-every-use", used + [Le(a, b) for b in bs], Le(a, r),
          {"only-first-bound-checked": used + [Le(a, bs[0])],
           "any-bound-suffices": used + [Or(*[Le(a, b) for b in bs])]})
    prove("bounds.reduction-to-meet-keeps-solutions", trans + [Le(m, b) for b in bs] + [Le(a, m)],
          And(*[Le(a, b) for b in bs]),
          {"meet-misses-a-bound": trans + [Le(m, b) for b in bs[:2]] + [Le(a, m)]})
    prove("bounds.reduction-to-meet-loses-nothing",
          trans + [Le(m, b) for b in bs] + [Or(*[m == b for b in bs])] + [Le(a, b) for b in bs], Le(a, m),
          {"meet-outside-the-set": trans + [Le(m, b) for b in bs] + [Le(a, b) for b in bs]})
    # GetAllUpperBounds: pop one, push only bounds that were new to `out`. n bounds exist in total.
    n, out, work, k = z3.Ints("n out work k")
    step = [n >= out, out >= 0, work > 0, k >= 0]
    measure, after = 2 * (n - out) + work, 2 * (n - out - k) + work - 1 + k
    prove("bounds.closure-worklist-terminates", step + [k <= n - out], And(after < measure, after >= 0),
          {"no-visited-set": [n >= out, out >= 0, work > 0, k >= 0, k > n - out]})


def run():
    order_laws()
    modulo_aliases()
    variance()
    multiple_bounds()
