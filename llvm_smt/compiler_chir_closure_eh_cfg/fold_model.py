"""FoldInteger, OverflowChecker, KnownIntegerTrap and IsDead against exact wide arithmetic.

Operands sit sign- or zero-extended in a host register of H bits, as in the compiler. The specification
never uses the compiler's predicates: it computes in enough extra bits that nothing can wrap."""
from harness import prove, z3

NA, CHECKED, WRAPPING, THROWING, SATURATING = range(5)
strategy = z3.Int("strategy")
STRATEGIES = [strategy >= NA, strategy <= SATURATING]
FALSE, TRUE = z3.BoolVal(False), z3.BoolVal(True)


def extend(value, bits, signed):
    grow = bits - value.size()
    return value if grow == 0 else (z3.SignExt if signed else z3.ZeroExt)(grow, value)


def lt(a, b, signed):
    return a < b if signed else z3.ULT(a, b)


def div(a, b, signed):
    return a / b if signed else z3.UDiv(a, b)


def rem(a, b, signed):
    return z3.SRem(a, b) if signed else z3.URem(a, b)


def limits(width, host, signed):
    low = -(1 << (width - 1)) if signed else 0
    high = (1 << (width - 1)) - 1 if signed else (1 << width) - 1
    return z3.BitVecVal(low, host), z3.BitVecVal(high, host)


def raw(kind, x, y, signed):
    return {"ADD": lambda: x + y, "SUB": lambda: x - y, "NEG": lambda: 0 - y, "MUL": lambda: x * y,
            "DIV": lambda: div(x, y, signed), "MOD": lambda: rem(x, y, signed)}[kind]()


def spec(kind, x, y, width, signed):
    """(divides by zero, overflows, exact value in wide bits)."""
    host = x.size()
    wide = 2 * host + 1 if kind == "MUL" else host + 2
    a, b = extend(x, wide, signed), extend(y, wide, signed)
    exact = raw(kind, a, b, True)                # wide enough that signed arithmetic is exact for both
    low, high = limits(width, wide, signed)
    zero = y == 0 if kind in ("DIV", "MOD") else FALSE
    overflow = z3.Or(exact < low, exact > high)
    if kind == "MOD":                            # MIN % -1 is 0 but the machine division overflows
        overflow = z3.And(signed, b == -1, a == low)
    return zero, z3.And(z3.Not(zero), overflow), exact


def checker(kind, x, y, width, signed, drop=False):
    """OverflowChecker.Is{Signed,Unsigned}*Overflow: (isOverflow, value). drop removes one disjunct."""
    host = x.size()
    low, high = limits(width, host, signed)
    if kind == "NEG":
        kind, x = "SUB", z3.BitVecVal(0, host)
    wrapped = extend(z3.Extract(width - 1, 0, raw(kind, x, y, signed)), host, signed)
    clamp = z3.If(lt(x, wrapped, signed), low, high)
    if kind == "ADD":
        over = z3.Or(z3.And(y > 0, x > high - y), z3.And(y < 0, x < low - y, not drop)) if signed \
            else z3.UGT(x, high - y)
    elif kind == "SUB":
        over = z3.Or(z3.And(y < 0, x > high + y), z3.And(y > 0, x < low + y, not drop)) if signed \
            else z3.ULT(x, y)
    elif kind == "MUL" and signed:
        corner = z3.Or(z3.And(x == low, y == -1), z3.And(y == low, x == -1))
        both_negative = FALSE if drop else y < high / x
        over = z3.If(z3.Or(x == 0, y == 0), FALSE, z3.If(corner, TRUE,
                     z3.If(x > 0, z3.If(y > 0, x > high / y, y < low / x), z3.If(y > 0, x < low / y, both_negative))))
        clamp = z3.If(z3.Or(z3.And(x < 0, y < 0), z3.And(x >= 0, y >= 0)), high, low)
    elif kind == "MUL":
        over, clamp = z3.And(y != 0, z3.UGT(x, z3.UDiv(high, y))), high
    elif kind == "DIV" and signed:
        over = z3.And(x == low, y == -1, not drop)
        wrapped = z3.If(over, z3.If(strategy == WRAPPING, low, z3.BitVecVal(0, host)), wrapped)
        clamp = high
    else:                                        # unsigned DIV, MOD; signed MIN % -1 is defined as 0
        over = FALSE
        if signed:
            wrapped = z3.If(z3.And(x == low, y == -1), z3.BitVecVal(0, host), wrapped)
    return over, z3.If(z3.And(over, strategy == SATURATING), clamp, wrapped)


def fold(kind, x, y, width, signed, throwing_checked=True, drop=False, na_guard=True, zero_guard=True):
    """FoldInteger: (folded, value)."""
    checked = z3.And(strategy != WRAPPING, strategy != SATURATING)
    if not throwing_checked:
        checked = z3.And(checked, strategy != THROWING)
    over, value = checker(kind, x, y, width, signed, drop)
    refuse = [z3.And(checked, over)]
    if kind in ("DIV", "MOD"):
        if zero_guard:
            refuse.append(y == 0)
        if signed and na_guard:
            refuse.append(z3.And(strategy == NA, y == -1, x == limits(width, x.size(), True)[0]))
    return z3.Not(z3.Or(refuse)), value


def operands(tag, width, host, signed):
    small = z3.BitVecs(f"{tag}_x {tag}_y", width)
    return [extend(v, host, signed) for v in small]


def fold_sound(kind, x, y, width, signed, **weak):
    folded, value = fold(kind, x, y, width, signed, **weak)
    zero, overflow, exact = spec(kind, x, y, width, signed)
    low, high = limits(width, x.size(), signed)
    wrap = extend(z3.Extract(width - 1, 0, exact), x.size(), signed)
    clamp = z3.If(exact < 0, low, high)
    if kind == "MOD":                            # MIN % -1: 0 under every strategy that may fold it
        want, legal = wrap, z3.Or(z3.Not(overflow), strategy != NA)
    else:
        want = z3.If(z3.And(overflow, strategy == SATURATING), clamp, wrap)
        legal = z3.Or(z3.Not(overflow), strategy == WRAPPING, strategy == SATURATING)
    return z3.Implies(folded, z3.And(z3.Not(zero), legal, value == want))


def arithmetic():
    ok = z3.Bool("fold_ok")
    jobs = [(kind, 64, (8, 32, 64)) for kind in ("ADD", "SUB", "NEG")] + \
           [("MUL", 8, (8,)), ("MUL", 10, (8,)), ("DIV", 8, (8,)), ("MOD", 8, (8,))]
    for kind, host, widths in jobs:
        for signed in (True, False):
            for width in widths:
                name = f"fold.{kind.lower()}.{'i' if signed else 'u'}{width}_in_{host}"
                x, y = operands(name, width, host, signed)
                case = lambda **weak: STRATEGIES + [ok == fold_sound(kind, x, y, width, signed, **weak)]
                mutants = {}
                if kind not in ("DIV", "MOD") or (signed and kind == "DIV"):
                    mutants["THROWING folds a wrapped value"] = case(throwing_checked=False)
                if signed and kind in ("ADD", "SUB", "MUL", "DIV"):
                    mutants["overflow disjunct dropped"] = case(drop=True)
                if kind == "MOD" and signed:
                    mutants["NA guard dropped"] = case(na_guard=False)
                if kind in ("DIV", "MOD"):
                    mutants["zero check dropped"] = case(zero_guard=False)
                prove(name, case(), ok, mutants)


def shifts():
    ok = z3.Bool("shift_ok")
    for width in (8, 32, 64):
        for signed in (True, False):
            for left in (True, False):
                name = f"fold.{'shl' if left else 'shr'}.{'i' if signed else 'u'}{width}"
                x = extend(z3.BitVec(name + "_x", width), 64, signed)
                y = z3.BitVec(name + "_y", 64)   # a negative Int64 count is a huge UInt64 here
                def case(count=lambda c: c, guard=lambda c: z3.ULT(c, width)):
                    c = count(y)
                    bits = x << c if left else (x >> c if signed else z3.LShR(x, c))
                    value = extend(z3.Extract(width - 1, 0, bits), 64, signed)
                    a = z3.Extract(width - 1, 0, x)
                    n = z3.Extract(width - 1, 0, y)
                    want = extend(a << n if left else (a >> n if signed else z3.LShR(a, n)), 64, signed)
                    in_range = z3.And(y >= 0, y < width)
                    # A refused count is exactly what KnownIntegerTrap sends to the handler, so the two must coincide.
                    return [ok == z3.And(guard(c) == in_range, z3.Implies(guard(c), value == want))]
                prove(name, case(), ok, {
                    "count masked like the hardware": case(count=lambda c: c & (width - 1)),
                    "count equal to the width accepted": case(guard=lambda c: z3.ULE(c, width)),
                    "signed bound check": case(guard=lambda c: c < width)})


def trap_edges():
    """KnownIntegerTrap may route to the handler only when the exception is certain."""
    ok = z3.Bool("trap_ok")
    for kind in ("ADD", "SUB", "NEG", "MUL", "DIV", "MOD"):
        for signed in (True, False):
            name = f"trap_edge.{kind.lower()}.{'i8' if signed else 'u8'}"
            x, y = operands(name, 8, 8, signed)
            folded, _ = fold(kind, x, y, 8, signed)
            zero, overflow, _ = spec(kind, x, y, 8, signed)
            certain = z3.Or(zero, z3.And(overflow, strategy == THROWING))
            division = kind in ("DIV", "MOD")
            # Translator and inliner build TRY_ADD/SUB/MUL/NEG only for THROWING; TRY_DIV/MOD for any strategy.
            base = STRATEGIES + [strategy != CHECKED if division else strategy == THROWING]
            known = z3.Or(y == 0, strategy != NA) if division else TRUE
            case = lambda rule: base + [ok == z3.Implies(rule, certain)]
            mutants = {"fold result ignored": case(known)}
            if division and signed:
                mutants["NA clause dropped"] = case(z3.Not(folded))
            prove(name, case(z3.And(z3.Not(folded), known)), ok, mutants)


def shortcuts():
    """Evaluate folds some operations with one unknown operand; none of them may hide a trap."""
    ok = z3.Bool("shortcut_ok")
    for signed in (True, False):
        tag = "i8" if signed else "u8"
        x, y = operands("short_" + tag, 8, 8, signed)
        rules = {"SUB": (x == y, 0), "MUL": (z3.Or(x == 0, y == 0), 0), "MOD": (y == 1, 0)}
        def sound(kind, when, value):
            zero, overflow, exact = spec(kind, x, y, 8, signed)
            return z3.Implies(when, z3.And(z3.Not(zero), z3.Not(overflow), z3.Extract(7, 0, exact) == value))
        base = [ok == z3.And([sound(k, *r) for k, r in rules.items()])]
        prove("fold.shortcuts." + tag, base, ok, {
            "x / x is 1": [ok == sound("DIV", x == y, 1)], "0 % y is 0": [ok == sound("MOD", x == 0, 0)]})


KINDS = ("ADD", "SUB", "NEG", "MUL", "DIV", "MOD", "LSHIFT", "RSHIFT", "NUMERIC_CAST", "LOAD", "STORE", "APPLY")


def dead_code():
    """IsDead: a deleted expression has no users, no effect and cannot throw."""
    kind, ok = z3.Int("kind"), z3.Bool("dead_ok")
    used, protected, rune = z3.Bools("used protected rune_result")
    x, y = z3.BitVecs("dce_x dce_y", 8)
    source = z3.BitVec("cast_source", 32)
    code = {name: i for i, name in enumerate(KINDS)}
    is_kind = lambda *names: z3.Or([kind == code[n] for n in names])
    scalar = z3.And(z3.Not(source < 0), source <= 0x10FFFF, z3.Or(source < 0xD800, source > 0xDFFF))
    throws = [z3.And(is_kind("LSHIFT", "RSHIFT"), z3.Or(y < 0, y >= 8)),
              z3.And(is_kind("NUMERIC_CAST"), z3.If(rune, z3.Not(scalar), z3.And(
                  strategy == THROWING, z3.Or(source < -128, source > 127))))]
    for name in KINDS[:6]:
        zero, overflow, _ = spec(name, x, y, 8, True)
        throws.append(z3.And(is_kind(name), z3.Or(zero, z3.And(overflow, strategy == THROWING))))
    observable = z3.Or(used, protected, is_kind("STORE", "APPLY"), *throws)

    def case(arithmetic=strategy != THROWING, never=("DIV", "MOD", "LSHIFT", "RSHIFT", "STORE", "APPLY"),
             rune_check=True, users=True):
        cast = z3.And(strategy != THROWING, z3.Not(rune) if rune_check else TRUE)
        dead = z3.And(z3.Not(protected), z3.Not(used) if users else TRUE, z3.Not(is_kind(*never)),
                      z3.Implies(is_kind("ADD", "SUB", "NEG", "MUL"), arithmetic),
                      z3.Implies(is_kind("NUMERIC_CAST"), cast))
        return STRATEGIES + [kind >= 0, kind < len(KINDS), ok == z3.Implies(dead, z3.Not(observable))]
    prove("dce.dead_expression_is_unobservable", case(), ok, {
        "THROWING arithmetic removed": case(arithmetic=TRUE),
        "DIV and MOD removed": case(never=("LSHIFT", "RSHIFT", "STORE", "APPLY")),
        "shifts removed": case(never=("DIV", "MOD", "STORE", "APPLY")),
        "calls removed": case(never=("DIV", "MOD", "LSHIFT", "RSHIFT", "STORE")),
        "Rune range check removed": case(rune_check=False), "users ignored": case(users=False)})


def run():
    arithmetic()
    shifts()
    trap_edges()
    shortcuts()
    dead_code()
