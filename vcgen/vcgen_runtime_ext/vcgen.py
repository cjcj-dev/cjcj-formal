"""Symbolic operational semantics, postcondition generation and refutation."""

import operator
from dataclasses import dataclass
import z3 as z
from extract import BOOL, CMP, LEAF, LOGIC, Unsupported
from laws import law


@dataclass
class VC:
    fixed: object
    mutant: object
    live: list
    summary: str
    change: str


class Checks:
    def __init__(self):
        self.s = z.Then("simplify", "solve-eqs", "simplify", "smt").solver()
        self.s.set(timeout=5000)

    def check(self, f):
        self.s.push()
        try:
            self.s.add(f)
            result = self.s.check()
            if result == z.unknown:
                raise RuntimeError(self.s.reason_unknown())
            return result
        finally:
            self.s.pop()

    def prove(self, vc):
        if self.check(vc.fixed) != z.unsat:
            raise RuntimeError("contract violation: " + vc.summary)
        if any(self.check(p) != z.sat for p in vc.live):
            return "infeasible"
        if self.check(vc.mutant) != z.sat:
            return "surviving mutant"
        return "proved"


def width(t):
    return int(t[1:])


def variable(t, key):
    return z.Bool(key) if t == BOOL else z.BitVec(key, width(t))


BINARY = {
    "==": operator.eq,
    "!=": operator.ne,
    "&": operator.and_,
    "|": operator.or_,
    "^": operator.xor,
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "<<": operator.lshift,
    "&&": z.And,
    "||": z.Or,
}
SIGNED = {
    ">": operator.gt,
    "<": operator.lt,
    ">=": operator.ge,
    "<=": operator.le,
    ">>": operator.rshift,
    "/": operator.truediv,
    "%": z.SRem,
}
UNSIGNED = {
    ">": z.UGT,
    "<": z.ULT,
    ">=": z.UGE,
    "<=": z.ULE,
    ">>": z.LShR,
    "/": z.UDiv,
    "%": z.URem,
}


def lower(e, slots=()):
    op, t, x, *args = e
    if op == "val":
        return z.BoolVal(x) if t == BOOL else z.BitVecVal(x, width(t))
    if op == "input":
        return variable(t, "in." + t + "." + x)
    if op == "ref":
        return slots[x]
    a = lower(x, slots)
    if op == "cast":
        w = width(t)
        if a.size() >= w:
            return z.Extract(w - 1, 0, a)
        extend = z.ZeroExt if x[1].startswith("u") else z.SignExt
        return extend(w - a.size(), a)
    if op == "!":
        return z.Not(a) if t == BOOL else ~a
    if op == "neg":
        return -a
    b = lower(args[0], slots)
    if op == "ite":
        return z.If(a, b, lower(args[1], slots))
    if op in BINARY:
        return BINARY[op](a, b)
    return (UNSIGNED if x[1][0] == "u" else SIGNED)[op](a, b)


def complement(e):
    op, t, *args = e
    if op in LOGIC:
        return ["||" if op == "&&" else "&&", t, *map(complement, args)]
    if op == "!":
        return args[0]
    if op in CMP:
        return [CMP[op], t, *args]
    return ["!", t, e]


def jump(e, yes, no):
    """Compile short-circuit control flow by threading the two continuations."""
    op = e[0]
    if op == "&&":
        return jump(e[2], jump(e[3], yes, no), no)
    if op == "||":
        return jump(e[2], yes, jump(e[3], yes, no))
    if op == "!":
        return jump(e[2], no, yes)
    return z.If(lower(e), yes, no)


def brief(x):
    return " ".join(x.split())[:88]


def show(e):
    op, _, x, *args = e
    if op in LEAF:
        return str(x)
    if not args:
        return f"{op}({show(x)})"
    if op == "ite":
        return f"if {show(x)} then {show(args[0])} else {show(args[1])}"
    return f"({show(x)} {op} {show(args[0])})"


def table(d):
    return dict(
        kind=d["kind"],
        line=d["line"],
        reject=[[complement(g), a] for g, a in d["rules"]],
        default=d["default"],
    )


def dispatch(d, c, key=""):
    labels = {}

    def label(a):
        return z.BitVecVal(labels.setdefault(a, len(labels)), 16)

    pc = z.BitVec("edge", 16)
    path = z.BoolVal(True)
    errors = []
    for miss, event in c["reject"]:
        test = lower(miss)
        errors.append(z.And(path, z.Not(test), pc != label(event)))
        path = z.And(path, test)
    errors.append(z.And(path, pc != label(c["default"])))
    wrong = z.Or(*errors)
    # Two independent safety checks in addition to dispatch equivalence.
    # The widened range sum fits even when the machine-width sum wraps.
    extra = ""
    if key == "rtApiMemCopy":
        dst, src, n, cap = [
            variable("u64", "in.u64." + k) for k in ("dest", "src", "count", "destMax")
        ]
        safe = z.And(n != 0, dst != 0, src != 0, z.ULE(n, cap))
        wrong = z.Or(wrong, (pc == label("rawMemCopy ( dest , src , count )")) != safe)
        extra = ", copy iff nonzero addresses and 0 < count <= capacity"
    if key == "dmSub":
        i, n, size = [
            z.ZeroExt(1, variable("u64", "in.u64." + k)) for k in ("index", "len", "total")
        ]
        wrong = z.Or(wrong, (pc == label("return 0u64")) != z.UGT(i + n, size))
        extra = ", reject iff 65-bit end exceeds total"
    dest = label(d["default"])
    for guard, event in reversed(d["rules"][1:]):
        dest = jump(guard, label(event), dest)
    g, event = d["rules"][0]
    normal = jump(g, label(event), dest)
    mutant = jump(g, dest, label(event))
    line = d["line"]
    descr = (
        f"L{line} {d['kind']} {len(d['rules'])} guards, {brief(show(g))} -> {brief(event)}{extra}"
    )
    return VC(
        z.And(pc == normal, wrong),
        z.And(pc == mutant, wrong),
        [lower(g), z.Not(lower(g))],
        descr,
        f"L{line} swap first pair of successors",
    )


def project(stores):
    """Compute entry-state postconditions by eliminating local definitions."""
    terms = []
    budget = 3000

    def expand(e):
        nonlocal budget
        budget -= 1
        if budget < 0:
            raise Unsupported("large projection")
        op, t, *args = e
        if op == "ref":
            return terms[args[0]]
        if op in LEAF:
            return e
        return [op, t, *map(expand, args)]

    slots = []
    for dst, rhs, line, out in stores:
        expr = expand(rhs)
        if len(str(expr)) > 6000:
            raise Unsupported("large term")
        terms.append(expr)
        if out:
            slots.append([dst, expr])
    return dict(kind="transfer", slots=slots)


def violation(slot, e):
    """Check a projection by inverse arithmetic, mask partition, or two
    predicate implications. The expected terms have no SSA references."""
    op, t, x, *args = e
    if t == BOOL:
        return z.Or(z.And(slot, lower(complement(e))), z.And(z.Not(slot), lower(e)))
    if op == "+":
        return slot - lower(args[0]) != lower(x)
    if op == "-":
        return slot + lower(args[0]) != lower(x)
    if op == "^":
        return slot ^ lower(args[0]) != lower(x)
    if op in ("&", "|"):
        mask = lower(args[0])
        diff = slot ^ lower(x)
        if op == "&":
            return z.Or(slot & ~mask != 0, diff & mask != 0)
        return z.Or(slot & mask != mask, diff & ~mask != 0)
    if op == "ite":
        return z.Or(
            z.And(lower(x), slot != lower(args[0])),
            z.And(lower(complement(x)), slot != lower(args[1])),
        )
    return slot != lower(e)


FLIPS = {
    **CMP,
    "&&": "||",
    "||": "&&",
    "+": "-",
    "-": "+",
    "&": "|",
    "|": "&",
    "^": "|",
    ">>": "<<",
    "<<": ">>",
    "*": "+",
    "/": "%",
    "%": "/",
}


def edits(rhs):
    op, t, x, *args = rhs
    if op in FLIPS:
        yield [FLIPS[op], t, x, *args], f"{op} to {FLIPS[op]}"
    if op == "ite":
        yield [op, t, x, *reversed(args)], "swap arms"
    if op == "!":
        yield x, "remove !"
    if op == "val":
        yield [op, t, not x if t == BOOL else x ^ 1], "toggle constant low bit"
    elif t == BOOL:
        yield ["!", t, rhs], "invert Boolean"
    else:
        yield ["^", t, rhs, ["val", t, 1]], "XOR value with 1"


def changes(stores):
    # Prefer a changed operator/constant on a path to a visible effect.
    live = set()

    def visit(e):
        if e[0] == "ref":
            live.add(e[2])
        elif e[0] not in LEAF:
            for child in e[2:]:
                visit(child)

    for i in reversed(range(len(stores))):
        if stores[i][3] or i in live:
            live.add(i)
            visit(stores[i][1])

    def rank(i):
        dst, rhs, _, _ = stores[i]
        return (
            rhs[0] in FLIPS or rhs[0] in ("ite", "!"),
            rhs[0] == "val",
            dst.startswith("write "),
            ".arg" in dst,
        )

    for i in sorted(live, key=rank, reverse=True):
        for mutant, description in edits(stores[i][1]):
            yield i, mutant, description


def transfer(stores, contract, key):
    slots = []
    equations = []
    visible = []
    for dst, rhs, line, out in stores:
        v = variable(rhs[1], "ssa." + str(len(slots)))
        equations.append(v == lower(rhs, slots))
        slots.append(v)
        if out:
            visible.append((dst, v))
    if contract["kind"] == "law":
        domain, wrong, desc = law(key, dict(visible))
    else:
        post = contract["slots"]
        if [x[0] for x in visible] != [x[0] for x in post]:
            raise RuntimeError("different transfer destinations")
        errors = [violation(v, e) for (_, v), (_, e) in zip(visible, post)]
        wrong = z.Or(*errors)
        domain = []
        dst, rhs = max(
            post, key=lambda p: (p[1][0] not in LEAF, p[0].startswith("write "), ".arg" in p[0])
        )
        desc = f"{len(post)} outputs, {dst} <- {brief(show(rhs))}"
    base = z.And(*domain, *equations)
    fixed = z.And(base, wrong)
    for i, edit, reason in changes(stores):
        modified = equations.copy()
        modified[i] = slots[i] == lower(edit, slots)
        mutant = z.And(*domain, *modified, wrong)
        dst, _, line, _ = stores[i]
        yield VC(fixed, mutant, [base], f"L{stores[0][2]} {desc}", f"L{line} {dst}: {reason}")
