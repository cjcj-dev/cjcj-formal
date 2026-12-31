#!/usr/bin/env python3
"""Local refinement proofs. The left relation is normative, the right one
is a staged checker. Source deviations are separate, witnessed queries.
See RULES.md for the meaning of abstract inputs and limits of the proof.
"""

import z3 as z
from z3 import And, Bools, Implies, Not, Or

TIMEOUT = 15000
TARGETS = (
    "Type",
    "Parameter",
    "Init",
    "MemberProperty",
    "MemberFunction",
    "MemberVariable",
    "EnumConstructor",
    "GlobalFunction",
    "GlobalVariable",
    "Extension",
)


def one(x, *values):
    return Or(*[x == v for v in values])


def query(name, expected, *terms):
    solver = z.Solver()
    solver.set(timeout=TIMEOUT)
    solver.add(*terms)
    result = solver.check()
    if result != expected:
        why = (
            solver.reason_unknown()
            if result == z.unknown
            else (solver.model() if result == z.sat else "no witness")
        )
        raise AssertionError(f"{name} expected {expected}, got {result} ({why})")
    if result == z.sat:
        return solver.model()


def prove(name, domain, spec, checker):
    # Independent non-vacuity checks also catch a contradictory domain.
    query(name + " accepted", z.sat, domain, spec, checker)
    query(name + " rejected", z.sat, domain, Not(spec), Not(checker))
    query(name + " Soundness", z.unsat, domain, checker, Not(spec))
    query(name + " Completeness", z.unsat, domain, spec, Not(checker))
    print(f"[SMT] {name}  Soundness UNSAT  Completeness UNSAT")


def mutant(name, domain, spec, changed, unsound):
    direction = "Soundness" if unsound else "Completeness"
    query(name, z.sat, domain, changed if unsound else Not(changed), Not(spec) if unsound else spec)
    print(f"[SMT control] {name} violates {direction} SAT")


def finite(name, labels):
    v = z.Int(name)
    codes = dict(zip(labels.split(), range(len(labels.split()))))

    def is_a(*names):
        return one(v, *(codes[key] for key in names))

    return is_a, And(0 <= v, v < len(codes))


def expression():
    # Ch16 Const Expressions 157-202. A child may itself have any form.
    kind, domain = finite(
        "form",
        """
        number bool unit rune string interpolate tuple varray array constant param local
        constName lambda returned call construct memberCall enum arithmetic relational bitwise
        if match try throw return is as field property tupleIndex varrayIndex this super
        external effect loop assign""",
    )
    ctx, pure, callee, scalar, base, first, rest = Bools(
        "constBody lambdaConforms calleeConst supportedOperands baseConst firstConst tailConst"
    )
    children = And(first, rest)  # absent operands contribute true
    spec = Or(
        kind("number", "bool", "unit", "rune", "string", "constant", "constName"),
        And(kind("param", "local", "this", "super"), ctx),
        And(kind("lambda"), pure),
        And(kind("returned"), base, children),
        And(kind("call", "construct", "memberCall"), callee, base, children),
        And(kind("tuple", "varray", "enum", "if", "match", "try", "throw", "return", "is", "as"), children),
        And(kind("arithmetic", "relational", "bitwise"), scalar, children),
        And(kind("field"), base),
        And(kind("tupleIndex"), base, children),
    )
    # Negative dispatch table with individual operand checks.
    ignores_args = kind(
        "number",
        "bool",
        "unit",
        "rune",
        "string",
        "constant",
        "constName",
        "param",
        "local",
        "this",
        "super",
        "lambda",
        "field",
    )
    reject = Or(
        kind("interpolate", "array", "property", "varrayIndex", "external", "effect", "loop", "assign"),
        And(Not(ctx), kind("this", "super", "param", "local")),
        And(kind("lambda"), Not(pure)),
        And(Not(base), kind("call", "construct", "memberCall", "returned", "field", "tupleIndex")),
        And(Not(callee), kind("call", "construct", "memberCall")),
        And(Not(scalar), kind("arithmetic", "relational", "bitwise")),
        And(Not(ignores_args), Or(Not(first), Not(rest))),
    )
    check = Not(reject)
    prove("16 expressions and nested purity", domain, spec, check)
    mutant("property as field", domain, spec, Or(check, And(kind("property"), base)), True)
    mutant("ban enum construction", domain, spec, And(check, Not(kind("enum"))), False)
    # Fold invariant for any finite list of children or annotation arguments.
    # Empty list has no rejection. A checked prefix is summarized by an
    # error bit, the specification counts illegal subexpressions.
    count = z.Int("badChildren")
    failed = z.Bool("prefixFailed")
    induction = And(domain, count >= 0, failed == (count != 0))
    prove(
        "16/17 child-list induction step",
        induction,
        count + z.If(spec, 0, 1) == 0,
        Not(Or(failed, Not(check))),
    )
    return domain, spec, check


def declarations(expr):
    ed, es, ec = expr
    place, pd = finite("place", "global local static instance extend")
    initialized, value, typed = Bools("initialized valueProduced typeSupported")
    spec = And(place("global", "local", "static"), initialized, typed, es, value)
    check = Not(Or(place("extend", "instance"), Not(initialized), Not(typed), Not(ec), Not(value)))
    prove("16 variable and compile-time result", And(ed, pd), spec, check)
    mutant(
        "defer failed initializer",
        And(ed, pd),
        spec,
        Or(check, And(Not(value), initialized, typed, ec, place("local"))),
        True,
    )

    depth = z.Int("memberDepth")
    op, od = finite("access", "read call mut store")
    # A store at any nonnegative depth would modify a const-qualified value.
    prove(
        "16 transitive immutability",
        And(od, depth >= 0),
        op("read", "call"),
        Not(Or(op("mut"), And(op("store"), depth >= 0))),
    )
    required, const_fn, args, ok = Bools("required constFunction argsConstant successful")
    prove(
        "16 context versus ordinary call",
        True,
        Or(Not(required), And(const_fn, args, ok)),
        Not(And(required, Or(Not(args), Not(ok), Not(const_fn)))),
    )

    own, d = finite("owner", "top static scalar enum class struct interface init")
    marked, var, body, writes, has_init, opened, mut = Bools(
        "marked localVar bodyExpressionsConst writesOnlyFields hasConstInit open mut"
    )
    read, rd = finite("externalRead", "none constant instance other")
    store, sd = finite("store", "none field other")
    pure = And(
        marked,
        Not(var),
        body,
        Or(read("none", "constant"), And(read("instance"), own("class", "struct", "init"))),
        Or(store("none"), And(own("init"), store("field"), writes)),
    )
    fn = And(
        pure,
        Implies(own("class", "struct"), has_init),
        Implies(own("class"), Not(opened)),
        Implies(own("struct"), Not(mut)),
    )
    bad_body = Or(
        var,
        Not(body),
        read("other"),
        And(read("instance"), own("top", "static", "scalar", "enum", "interface")),
        store("other"),
        And(store("field"), Or(Not(own("init")), Not(writes))),
    )
    checked = And(
        marked,
        Not(bad_body),
        Not(And(own("class"), Or(opened, Not(has_init)))),
        Not(And(own("struct"), Or(mut, Not(has_init)))),
    )
    prove("16 functions, reads and writes", And(d, rd, sd), fn, checked)
    mutant("allow mutable local", And(d, rd, sd), fn, z.substitute(checked, (var, z.BoolVal(False))), True)
    req, impl, use, constrained = Bools("interfaceConst implementationConst useInterface genericConstraint")
    prove(
        "16 interface implementation and use",
        True,
        And(Implies(req, impl), Implies(And(req, use), constrained)),
        Or(Not(req), And(impl, Or(Not(use), constrained))),
    )

    cls, inst_var, static_var, defaults = Bools("isClass instanceVar staticVar defaultsConstant")
    parent, sup = finite("superCall", "none object explicit implicit missing nonconst")
    super_ok = parent("none", "object", "explicit", "implicit")
    init = And(fn, defaults, Implies(cls, And(Not(inst_var), super_ok)))
    init_check = And(checked, defaults, Not(And(cls, Or(inst_var, parent("missing", "nonconst")))))
    domain = And(d, rd, sd, own("init"), sup)
    prove("16 const init, superclass and field defaults", domain, init, init_check)
    mutant("ban static var in class", domain, init, And(init_check, Not(And(cls, static_var))), False)


def arithmetic():
    # Ch4 Arithmetic Expressions 2517-2600. Exact add/subtract.
    # -1 absent, 0 throwing, 1 wrapping, 2 saturating.
    flag, attr = z.Ints("option attribute")
    d = And(-1 <= flag, flag <= 2, -1 <= attr, attr <= 2)
    mode = z.If(attr >= 0, attr, z.If(flag >= 0, flag, 0))
    wrap = Or(attr == 1, And(attr == -1, flag == 1))
    sat = Or(attr == 2, And(attr == -1, flag == 2))
    x, y = z.Ints("x y")
    sub = z.Bool("subtract")
    for signed, width in [(sg, w) for sg in (False, True) for w in (8, 16, 32, 64)]:
        lo = -(1 << (width - 1)) if signed else 0
        hi = lo + (1 << width) - 1
        domain = And(d, x >= lo, x <= hi, y >= lo, y <= hi)
        exact = z.If(sub, x - y, x + y)
        valid = Or(mode != 0, And(lo <= exact, exact <= hi))
        overflow = z.If(
            sub,
            Or(And(y < 0, x > hi + y), And(y > 0, x < lo + y)),
            Or(And(y > 0, x > hi - y), And(y < 0, x < lo - y)),
        )
        if not signed:
            overflow = z.If(sub, x < y, x > hi - y)
        accept = Or(wrap, sat, Not(overflow))
        prove(f"4/16 {'' if signed else 'U'}Int{width} add/sub legality", domain, valid, accept)
        # Mathematical modulus versus one correction and BCHIR's saturation test.
        wanted = z.If(
            mode == 1, lo + (exact - lo) % (1 << width), z.If(exact < lo, lo, z.If(exact > hi, hi, exact))
        )
        bits = z.If(exact < lo, exact + (1 << width), z.If(exact > hi, exact - (1 << width), exact))
        got = z.If(And(overflow, sat), z.If(bits > x, lo, hi), bits)
        query("wrong integer result", z.unsat, domain, valid, got != wanted)
    lo, hi = -(1 << 63), (1 << 63) - 1
    domain = And(d, x >= lo, x <= hi, y >= lo, y <= hi)
    op, od = finite("operation", "divide modulo multiply")
    zero = And(y == 0, op("divide", "modulo"))
    boundary = Or(And(x == lo, y == -1), And(op("multiply"), y == lo, x == -1))
    domain = And(domain, od, Or(zero, boundary))
    valid = And(Not(zero), Or(op("modulo"), mode != 0))
    accept = Or(And(op("modulo"), y != 0), And(Or(wrap, sat), boundary))
    prove("4/16 Int64 MIN and zero divisor (uncaught)", domain, valid, accept)
    query(
        "wrong MIN result",
        z.unsat,
        domain,
        valid,
        z.If(op("modulo"), 0, z.If(mode == 1, lo, hi))
        != z.If(sat, z.If(op("modulo"), 0, hi), z.If(op("modulo"), 0, lo)),
    )
    mutant("swallow zero divisor", domain, valid, Or(accept, zero), True)


def annotations(expr):
    ed, es, ec = expr
    # Ch17 Custom Annotations 73-85, 212-310. Two overload slots
    # represent the selected init and the existence of another const init.
    decl, dd = finite("decl", "class struct enum interface function other")
    abstract, opened, sealed, chosen, other, specified, named, typed, elements = Bools(
        "abstract open sealed chosenConst otherConst specified namedTarget kindArray constantElements"
    )
    meta = And(
        decl("class"),
        Not(abstract),
        Not(opened),
        Not(sealed),
        Or(chosen, other),
        Implies(specified, And(named, typed, elements)),
    )
    meta_check = Not(
        Or(
            decl("struct", "enum", "interface", "function", "other"),
            abstract,
            opened,
            sealed,
            And(Not(other), Not(chosen)),
            And(specified, Or(Not(named), Not(typed), Not(elements))),
        )
    )
    prove("17 built-in @Annotation", dd, meta, meta_check)
    # Ten independent bits. Sites 10..12 denote local, expression, local parameter.
    site, mask = z.Int("site"), z.BitVec("targets", len(TARGETS))
    td = And(0 <= site, site <= 12)
    allowed = Or(*[And(site == i, Or(Not(specified), z.Extract(i, i, mask) == 1)) for i in range(10)])
    effective = z.If(specified, mask, z.BitVecVal(1023, 10))
    member = And(site < 10, (effective & (z.BitVecVal(1, 10) << z.Int2BV(site, 10))) != 0)
    prove("17 all 1024 target sets plus omitted", td, allowed, member)
    mutant("explicit empty treated as omitted", td, allowed, Or(member, And(site < 10, mask == 0)), True)
    mutant("drop Extension", td, allowed, And(member, site != 9), False)

    form, fd = finite("syntax", "bare positional named mixed empty malformed trailing")
    nullary, binds, tail, produced = Bools("parameterless binds restArgsConstant constructed")
    args = Or(
        And(form("bare"), nullary), And(form("positional", "named", "mixed", "trailing"), binds, es, tail)
    )
    checked_args = And(
        Not(form("empty", "malformed")),
        z.If(form("bare"), nullary, Not(Or(Not(binds), Not(ec), Not(tail)))),
    )
    use = And(meta, allowed, chosen, args, produced)
    check = And(meta_check, member, chosen, checked_args, produced)
    domain = And(dd, td, fd, ed)
    prove("17 selected const init and const arguments", domain, use, check)
    mutant("skip tail argument", domain, use, z.substitute(check, (tail, z.BoolVal(True))), True)
    mutant("accept ordinary overload", domain, use, And(meta_check, member, checked_args, produced), True)
    copies, parent_count, emitted = z.Ints("copies parentCopies emitted")
    counts = And(domain, copies > 0, parent_count >= 0, emitted >= 0)
    # A batch of identical legal occurrences contributes once per use.
    # A source-order constraint would be stronger than Ch17 L172.
    # Start at zero locally emitted instances independently of the parent.
    # Each valid occurrence appends one instance to the processed prefix.
    prefix = z.Int("alreadyEmitted")
    prove(
        "17 multiplicity and non-inheritance",
        And(counts, prefix == copies - 1),
        And(use, emitted == copies),
        And(check, emitted == prefix + 1),
    )
    mutant(
        "inherit metadata",
        counts,
        And(use, emitted == copies),
        And(check, emitted == copies + parent_count),
        True,
    )
    mutant("reject repeated annotations", counts, use, And(check, copies == 1), False)
    macro, bang, inherited, reflection, compile_time = Bools(
        "macroResolved bang inherited reflection compileTime"
    )
    # Output metadata for one occurrence. Repeat by multiset union.
    visible = And(Not(macro), use, Not(inherited))
    generated = And(Not(inherited), check, Not(macro))
    prove(
        "17 macro precedence and visibility",
        domain,
        And(Or(macro, use), reflection == visible, compile_time == And(bang, visible)),
        z.If(
            macro,
            And(Not(reflection), Not(compile_time)),
            And(check, reflection == Not(inherited), compile_time == And(generated, bang)),
        ),
    )


def main():
    print(f"[SMT] Z3 {z.get_version_string()} timeout={TIMEOUT}ms per query")
    expr = expression()
    declarations(expr)
    arithmetic()
    annotations(expr)


if __name__ == "__main__":
    main()
