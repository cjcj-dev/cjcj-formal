"""Range transitions, tagged unions, order embeddings."""

import re
from engine import A, Body, I, M, N, O, between
from z3 import BoolSort, BoolVal, Bools, Function, Implies, Int, IntSort, IntVal, Ints, Xor

a, b, c, t, r = Ints("a b c t r")
h, k, m, closed = Bools("h k m closed")
any_input = BoolVal(True)
f = "core/range"
q = Body(f, 24)
q.v(
    "range_constructor_excludes_zero",
    between(t, -M - 1, M),
    N(q.g(25, t)),
    t >= 0,
    lambda ok: ok == O(t < 0, t > 0),
    "allow zero and reject reverse",
)
q = Body(f, 42)
empty = I(
    q.g(43, closed),
    I(q.g(44, t), q.x(45, a, b), q.x(47, a, b)),
    I(q.g(49, t), q.x(50, a, b), q.x(52, a, b)),
)
q.v(
    "range_endpoint_singleton",
    A(t != 0, a == b),
    empty,
    a >= b,
    lambda e: e == N(closed),
    "always use half open test",
)
q.v(
    "range_empty_direction",
    A(t != 0, a != b),
    empty,
    a > b,
    lambda e: e == Xor(t > 0, b > a),
    "assume ascending",
)
q = Body(f, 62)
for direction, label in [(1, "forward"), (-1, "reverse")]:
    gap = (b - a) * direction
    step = t * direction
    # Abstract unsigned division by its Euclidean remainder law.
    div = Int("quotient")
    pre = A(step > 1, gap >= 0, r >= 0, r < step, gap == div * step + r, div >= 0, O(gap > 0, closed))
    last = I(
        q.g(71, r),
        b + I(q.g(72, t), q.x(73, r, rx=r"next\((.*)\)"), q.x(75, r, rx=r"next\((.*)\)")),
        I(q.g(79, closed), b, b + q.x(82, t, rx=r"next\((.*)\)")),
    )
    q.v(
        "range_" + label + "_last_aligned",
        pre,
        last,
        b,
        lambda x: (x - a) * direction == I(A(r == 0, N(closed)), div * step - step, div * step),
        "ignore remainder and exclusivity",
    )
    q.v(
        "range_" + label + "_next_outside",
        pre,
        last,
        last - t,
        lambda x: A(
            (x - a) * direction >= 0,
            I(closed, (x + t - b) * direction > 0, (x + t - b) * direction >= 0),
        ),
        "stop one stride early",
    )
q = Body(f, 106)
q.need("cur = cur.next(_step)", "return Some<T>(res)")
more = A(q.g(108, h), q.x(109, a, b))
q.v(
    "range_iterator_terminal_absorbing",
    any_input,
    more,
    a != b,
    lambda z: Implies(O(N(h), a == b), N(z)),
    "revive exhausted iterator",
)
q.v(
    "range_iterator_distance_decreases",
    A(h, t > 0, b - a >= t),
    I(more, a + t, a),
    a - t,
    lambda z: between(b - z, 0, b - a - 1),
    "reverse update",
)

# Option is a presence bit and an arbitrary payload. Absent payloads are unobservable.
f = "core/option"
F, G, H = [Function(name, IntSort(), IntSort()) for name in "FGH"]
P, Q = [Function(name, IntSort(), BoolSort()) for name in "PQ"]


def eq(x, y):
    return A(x[0] == y[0], Implies(x[0], x[1] == y[1]))


def tag(q):
    cases = dict(re.findall(r"case (Some|None)(?:\([^)]*\))? => (true|false)", q.body))
    q.need("match (this)")
    return I(h, cases["Some"] == "true", cases["None"] == "true")


none = Body(f, 79)
some = Body(f, 96)
no, yes = tag(none), tag(some)
none.v("option_observers_exhaustive", any_input, no, yes, lambda z: O(z, yes), "exchange observer arms")
some.v("option_observers_exclusive", any_input, yes, no, lambda z: N(A(z, no)), "invert observer")
q = Body(f, 71)
q.need("case Some(v) => v", "case None => other()")
q.v(
    "option_default_value_selection",
    any_input,
    I(yes, a, b),
    I(yes, b, a),
    lambda z: A(Implies(h, z == a), Implies(no, z == b)),
    "reverse default selection",
)
q = Body(f, 28)
q.need("case None => throw NoneValueException()", "case Some(v) => v")
q.v(
    "option_unwrap_defined_on_presence",
    any_input,
    no,
    yes,
    lambda throws: N(throws) == h,
    "throw for Some",
)
q = Body(f, 112)
q.need("case Some(v) => Some(transform(v))", "case None => None")


def project_transform(body):
    """Lower the two match arms, tracking an inactive payload separately."""
    cases = dict(re.findall(r"case (Some|None)(?:\(v\))? => ([^\n]+)", body.body))

    def apply(pair, fun):
        ok, val = pair
        transformed = fun(val)
        if cases["Some"] == "Some(transform(v))":
            some_tag, some_value = BoolVal(True), transformed
        elif cases["Some"] == "transform(v)":
            some_tag, some_value = transformed
        else:
            raise ValueError(cases)
        if cases["None"] != "None":
            raise ValueError(cases)
        return I(ok, some_tag, False), I(ok, some_value, IntVal(0))

    return apply


mapped = project_transform(q)
x = (h, a)
q.v(
    "option_map_identity",
    any_input,
    mapped(x, lambda v: v),
    (True, a),
    lambda z: eq(z, x),
    "wrap absent payload",
)
q.v(
    "option_map_composition",
    any_input,
    mapped(mapped(x, F), G),
    mapped(x, G),
    lambda z: eq(z, mapped(x, lambda v: G(F(v)))),
    "omit inner transform",
)
q = Body(f, 127)
q.need("case Some(v) => transform(v)", "case None => None")
bind = project_transform(q)
pure = lambda v: (BoolVal(True), v)
fn = lambda v: (P(v), F(v))
gn = lambda v: (Q(v), G(v))
q.v(
    "option_bind_left_unit",
    any_input,
    bind(pure(a), fn),
    mapped(pure(a), F),
    lambda z: eq(z, fn(a)),
    "rewrap failed transform",
)
q.v(
    "option_bind_right_unit",
    any_input,
    bind(x, pure),
    pure(a),
    lambda z: eq(z, x),
    "evaluate absent branch",
)
q.v(
    "option_bind_associativity",
    any_input,
    bind(bind(x, fn), gn),
    bind(mapped(x, F), gn),
    lambda z: eq(z, bind(x, lambda v: bind(fn(v), gn))),
    "ignore first failure",
)
q = Body(f, 197)
q.need("case Some(o) => o", "case None => None")
q.v(
    "option_flatten_map_is_bind",
    any_input,
    (A(yes, P(a)), F(a)),
    (yes, F(a)),
    lambda z: eq(z, bind(x, fn)),
    "keep outer tag only",
)
q = Body(f, 119)
q.need("this ?? return None", "return v")


def filt(x, pred):
    return A(x[0], q.g(121, pred(x[1]), aliases={"predicate(v)": "passTest"})), x[1]


q.v(
    "option_filter_conjunction",
    any_input,
    filt(filt(x, P), Q),
    filt(x, Q),
    lambda z: eq(z, filt(x, lambda v: A(P(v), Q(v)))),
    "discard first guard",
)
q.v(
    "option_filter_map_fusion",
    any_input,
    filt(mapped(x, F), P),
    mapped(filt(x, P), F),
    lambda z: eq(z, mapped(filt(x, lambda v: P(F(v))), F)),
    "test original payload",
)
q = Body(f, 151)
q.need("case (None, None) => true", "case _ => false")


def equal(h, a, k, b, q=q):
    return I(A(h, k), q.x(153, a, b, rx=r"=> (.*)"), A(N(h), N(k)))


q.v(
    "option_equality_transitive",
    A(equal(h, a, k, b), equal(k, b, m, c)),
    equal(h, a, m, c),
    a == c,
    lambda z: z,
    "compare absent payloads",
)
q = Body(f, 180)
q.need("case Some(v) => v.hashCode()")
zero = int(q.match(183, r"=> (\d+)")[1])
q.v(
    "option_equal_implies_equal_hash",
    equal(h, a, k, b),
    I(h, H(a), zero),
    H(a),
    lambda z: z == I(k, H(b), zero),
    "hash inactive payload",
)
# Encode Result's actual private variants, including distinct Error vs Exception.
q = Body("core/exclusive_scope", 44)
tags = {"Val": 0, "Ex": 1, "Err": 2}


def dispatch(v, arms):
    return I(v == 0, arms[0], I(v == 1, arms[1], arms[2]))


saved = dispatch(a, [tags[q.match(i, r"result = (\w+)")[1]] for i in (47, 49, 51)])
q.v(
    "result_callback_preserves_variant",
    between(a, 0, 2),
    saved,
    I(a == 2, 1, saved),
    lambda z: z == a,
    "collapse Error into Exception",
)
q = Body("core/exclusive_scope", 23)
actions = {"v": 0, "throw ExclusiveScopeException(e)": 1, "throw e": 2}
arms = {tags[k]: actions[v] for k, v in re.findall(r"case (\w+)\(.\) => (.*)", q.body)}
q.need("cl.run(fn)")
q.v(
    "result_fold_preserves_error_and_wraps_exception",
    between(a, 0, 2),
    dispatch(saved, arms),
    dispatch(saved, [0, 2, 1]),
    lambda z: z == a,
    "swap failure continuations",
)
q = Body("deriving/utils_deriving", 24)
q.need("catch (cause: Exception)")
ok = I(h, q.match(26, r"(\w+)\(")[1] == "Ok", q.match(28, r"(\w+)\(")[1] == "Ok")
q.v("derive_result_exception_channel", any_input, ok, N(ok), lambda z: z == h, "swap Ok and Err")
q = Body("deriving/Derive", 19)
q.need(
    "match (parseDeclUnwrapSafe(input))",
    "case Ok(decl) => deriveImpl",
    "case Err(cause) => reportNonDeclInput",
)
handlers = {"deriveImpl": F(a), "reportNonDeclInput": G(b)}
arms = dict(re.findall(r"case (\w+)\(\w+\) => (\w+)\(", q.body))
q.v(
    "derive_result_fold_routes_only_success",
    any_input,
    I(ok, handlers[arms["Ok"]], handlers[arms["Err"]]),
    F(a),
    lambda z: z == I(h, F(a), G(b)),
    "run derive on parse failure",
)

for line, label in [(26, "equal"), (32, "greater"), (35, "less"), (38, "at_least"), (41, "at_most")]:
    q = Body("core/box", line)
    cmp = lambda x, y: q.x(line + 1, x, y)
    q.v(
        "box_" + label + "_transitive",
        A(cmp(a, b), cmp(b, c)),
        cmp(a, c),
        a != c if line == 26 else cmp(c, a),
        lambda z: z,
        "negate equality" if line == 26 else "reverse final operands",
    )
for file, line, label in [
    ("core/box", 53, "box"),
    ("core/char_extension", 351, "rune"),
    ("core/comparable", 472, "int64"),
]:
    q = Body(file, line)
    q.need("=> Ordering.LT", "=> Ordering.GT", "=> Ordering.EQ")

    def order(a, b):
        return I(
            q.x(line + 2, a, b, rx=r"case (.*) =>"), -1, I(q.x(line + 3, a, b, rx=r"case (.*) =>"), 1, 0)
        )

    q.v(
        label + "_compare_antisymmetric",
        any_input,
        order(a, b),
        I(a > b, -1, order(a, b)),
        lambda z: z == -order(b, a),
        "map greater to LT",
    )
    q.v(
        label + "_compare_strict_chain",
        A(order(a, b) < 0, order(b, c) < 0),
        order(a, c),
        order(c, a),
        lambda z: z < 0,
        "reverse composed comparison",
    )
q = Body("core/comparable", 339)
rank = {"LT": -1, "EQ": 0, "GT": 1}


def table(a, b):
    z = IntVal(1)
    for line in [342, 341]:
        pairs = re.findall(r"\((\w+), (\w+)\)", q.at(line))
        z = I(O(*[A(a == rank[x], b == rank[y]) for x, y in pairs]), rank[q.at(line).split()[-1]], z)
    return z


q.v(
    "ordering_compare_rank_embedding",
    A(between(a, -1, 1), between(b, -1, 1)),
    table(a, b),
    table(b, a),
    lambda z: z == I(a < b, -1, I(a > b, 1, 0)),
    "transpose ordering table",
)
