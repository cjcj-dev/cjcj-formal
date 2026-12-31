"""Z3 operational trace vs. frozen path postconditions. No solver results cached."""

import operator
from copy import deepcopy

import z3 as z

from extract import negate
from laws import obligation

TAGS = {"FirstRow": 0, "Override": 1, "Custom": 2, "HttpRequest": 3, "HttpResponse": 4}
FLIP = {"==": "!=", "!=": "==", "<": ">=", ">=": "<", "<=": ">", ">": "<="}
BINARY = {
    "*": operator.mul,
    "+": operator.add,
    "-": operator.sub,
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    ">": operator.gt,
    "<=": operator.le,
    ">=": operator.ge,
}
END = {
    "return": "normal",
    "unit": "normal",
    "fallthrough": "normal",
    "throw": "unwind",
    "assert-fail": "assertion",
    "backedge": "loop",
}


def width(t):
    return int(t.lstrip("abcdefghijklmnopqrstuvwxyz"))


def var(t, n):
    return z.Bool(n) if t == "bool" else z.BitVec(n, width(t))


def complement(e):
    op, t, *a = e
    if op in FLIP:
        return [FLIP[op], t, *a]
    if op == "!":
        return a[0]
    if op in ("&&", "||"):
        return ["||" if op == "&&" else "&&", t, *map(complement, a)]
    return negate(e)


def project(code, guards=None, events=None):
    """Path splitting for the specification only. Store ordered observations
    in terms of entry inputs, including rejection guards for else edges."""
    guards = [] if guards is None else guards
    events = [] if events is None else events
    for i, ins in enumerate(code):
        if ins[0] == "event":
            events = events + [ins[1:]]
        elif ins[0] == "if":
            _, cond, yes, no, _ = ins
            yield from project(yes + code[i + 1 :], guards + [cond], events)
            yield from project(no + code[i + 1 :], guards + [complement(cond)], events)
            return
        elif ins[0] == "exit":
            yield {"when": guards, "events": events, "finish": END[ins[1]]}
            return
        else:
            raise ValueError(ins)
    raise ValueError("unterminated path")


def mutate(program):
    """One implementation-side edit. Keep both the inputs and the oracle fixed."""
    code = deepcopy(program)
    tests = [i for i in code if i[0] == "if"]
    if tests:
        # For the validation chains, tighten the inclusive preheat lower bound.
        inst = tests[2] if len(tests) >= 3 else tests[0]
        cond = inst[1]
        if cond[0] == "&&" and cond[2][0] == "<=":
            cond[2][0] = "<"
            edit = "<= to <"
        elif cond[0] in FLIP:
            old = cond[0]
            cond[0] = FLIP[old]
            edit = f"{old} to {cond[0]}"
        else:
            inst[2], inst[3] = inst[3], inst[2]
            edit = "exchange successors"
        return code, f"L{inst[4]} {edit}"
    for ins in code:
        if ins[0] != "event":
            continue

        for e in ins[2]:
            if e[0] == "==":
                e[0] = "!="
                return code, ins[1] + " == to !="
            if e[0] == "*":
                e[0] = "+"
                return code, ins[1] + " multiply to add"
            if e[0] == "ite":
                e[3], e[4] = e[4], e[3]
                return code, ins[1] + " swap supplied and default"
            if e[0] == "val":
                if e[1] == "bool":
                    e[2] = not e[2]
                elif e[1] == "opt65":
                    e[2] ^= 1 << 64
                else:
                    e[2] ^= 1
                return code, ins[1] + " change constant"
    for i, ins in enumerate(code):
        if ins[0] != "event":
            continue
        for other in code[i + 1 :]:
            if (
                other[0] == "event"
                and ins[1].startswith("capture ")
                and other[1].startswith("capture ")
                and ins[2][0][1] not in ("ref64", "opt65")
                and ins[2][0][1] == other[2][0][1]
                and ins[2][0] != other[2][0]
            ):
                ins[2][0] = other[2][0]
                return code, ins[1] + " substitute operand from " + other[1]
        # A bypass edge skips an actual field store/call in the lowered CFG.
        return code[:i] + code[i + 1 :], "bypass " + ins[1]
    (exit_op,) = code
    if exit_op[0] != "exit" or END[exit_op[1]] != "normal":
        raise ValueError(code)
    return [["exit", "throw"]], exit_op[1] + " edge to unwind"


class Machine:
    def __init__(self):
        self.literals = {}
        self.labels = {}
        self.inputs = {}
        self.conditions = []

    def label(self, key):
        return z.BitVecVal(self.labels.setdefault(key, len(self.labels) + 1), 16)

    def term(self, e):
        op, t, x, *rest = e
        if op == "val":
            return z.BoolVal(x) if t == "bool" else z.BitVecVal(x, width(t))
        if op == "tag":
            return z.BitVecVal(TAGS[x], 8)
        if op == "literal":
            return z.BitVecVal(self.literals.setdefault(x, len(self.literals) + 1), width(t))
        if op == "in":
            key = (t, x)
            if key not in self.inputs:
                v = var(t, "in." + t + "." + x)
                self.inputs[key] = v
                if t == "opt65":
                    self.conditions.append(z.Or(v == 0, z.Extract(64, 64, v) == 1))
                if x == "header.tag":
                    self.conditions.append(z.ULE(v, 2))
            return self.inputs[key]
        if op == "duration":
            scale = self.term(rest[0])
            return z.Function(x, scale.sort(), z.BitVecSort(64))(scale)
        a = self.term(x)
        if op == "present":
            return z.Extract(64, 64, a) == 1
        if op == "payload":
            return z.Extract(63, 0, a)
        if op == "some":
            return z.Concat(z.BitVecVal(1, 1), a)
        if op == "neg":
            return -a
        if op == "!":
            return z.Not(a)
        if op == "cast":
            w = width(t)
            if w < a.size():
                return z.Extract(w - 1, 0, a)
            return (z.ZeroExt if x[1].startswith("u") else z.SignExt)(w - a.size(), a)
        b = self.term(rest[0])
        if op == "ite":
            return z.If(a, b, self.term(rest[1]))
        if op == "&&":
            return z.And(a, b)
        if op == "||":
            return z.Or(a, b)
        if op == "**":
            result = z.BitVecVal(1, a.size())
            for _ in range(rest[0][2]):
                result = result * a
            return result
        if x[1].startswith("u") and op in ("<", ">", "<=", ">="):
            return {"<": z.ULT, ">": z.UGT, "<=": z.ULE, ">=": z.UGE}[op](a, b)
        return BINARY[op](a, b)

    def jump(self, guard, yes, no):
        op, _, x, *xs = guard
        if op == "&&":
            return self.jump(x, self.jump(xs[0], yes, no), no)
        if op == "||":
            return self.jump(x, yes, self.jump(xs[0], yes, no))
        if op == "!":
            return self.jump(x, no, yes)
        return z.If(self.term(guard), yes, no)

    def slot(self, i, j, t):
        return var(t, f"out.{i}.{j}.{t}")

    def transition(self, code, index=0):
        """Compile a relation on typed trace registers and caller continuations.
        A call/write advances the cursor. An exit aborts the remaining sequence."""
        eq = []
        for k, ins in enumerate(code):
            if ins[0] == "if":
                _, guard, yes, no, _ = ins
                tail = code[k + 1 :]
                eq.append(
                    self.jump(
                        guard, self.transition(yes + tail, index), self.transition(no + tail, index)
                    )
                )
                break
            if ins[0] == "exit":
                edge = END[ins[1]]
                eq.extend([self.pc == self.targets[edge], self.after == self.before + index])
                break
            if ins[0] != "event":
                raise ValueError(ins)
            _, label, args = ins
            eq.append(
                self.slot(index, "event", "u16") == self.label((label, tuple(a[1] for a in args)))
            )
            for j, e in enumerate(args):
                eq.append(self.slot(index, j, e[1]) == self.term(e))
            index += 1
        else:
            raise ValueError("missing exit")
        return z.And(*eq)

    def mismatch(self, path):
        events = path["events"]
        errors = [self.pc != self.targets[path["finish"]], self.after - self.before != len(events)]
        for i, (label, args) in enumerate(events):
            errors.append(
                self.slot(i, "event", "u16") != self.label((label, tuple(a[1] for a in args)))
            )
            for j, e in enumerate(args):
                out = self.slot(i, j, e[1])
                if e[0] == "ite":
                    errors.append(
                        z.Or(
                            z.And(self.term(e[2]), out != self.term(e[3])),
                            z.And(self.term(complement(e[2])), out != self.term(e[4])),
                        )
                    )
                elif e[0] == "==" and label == "result":
                    errors.append(out != ((self.term(e[2]) ^ self.term(e[3])) == 0))
                elif e[1] == "bool":
                    errors.append(out == self.term(complement(e)))
                else:
                    errors.append(out != self.term(e))
        return z.Or(*errors)

    def compile(self, code, post, key):
        self.before, self.after = z.BitVecs("cursor.in cursor.out", 32)
        self.pc = z.BitVec("resume", 32)
        self.targets = {s: z.BitVec("continuation." + s, 32) for s in sorted(set(END.values()))}
        mutated, change = mutate(code)
        fixed = self.transition(code)
        mutant = self.transition(mutated)
        paths = [z.And(*map(self.term, p["when"])) for p in post]
        violations = [z.And(g, self.mismatch(p)) for g, p in zip(paths, post)]
        # Reject a contract with missing cases even when all supplied clauses hold.
        wrong = z.Or(z.Not(z.Or(*paths)), *violations)
        self.law, bad = obligation(self, key, post)
        negative = wrong
        if bad is not None:
            negative = z.And(wrong, bad)
            wrong = z.Or(wrong, bad)
        domain = z.And(z.Distinct(*self.targets.values()), *self.conditions)
        return (
            z.And(domain, fixed, wrong),
            z.And(domain, mutant, negative),
            [z.And(domain, fixed, g) for g in paths],
            change,
        )


class Checks:
    def __init__(self):
        self.s = z.Solver()
        self.s.set(timeout=5000)

    def check(self, query, expected):
        self.s.push()
        try:
            self.s.add(query)
            status = self.s.check()
            if status == z.unknown:
                raise RuntimeError(self.s.reason_unknown())
            if status != expected:
                raise RuntimeError(
                    f"wanted {expected}, got {status} "
                    + (str(self.s.model()) if status == z.sat else "")
                )
            if status == z.sat:
                return self.s.model()
        finally:
            self.s.pop()

    def prove(self, code, post, key):
        machine = Machine()
        fixed, neg, paths, change = machine.compile(code, post, key)
        self.check(fixed, z.unsat)
        for p in paths:
            self.check(p, z.sat)
        witness = self.check(neg, z.sat)
        return change, witness, machine.law
