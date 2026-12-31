"""Source-to-SSA lowering of local straight-line regions.

A contract records observations in execution order. The operational semantics
uses a program counter and temporary registers. Its specification substitutes
bindings and describes each event by the set of earlier calls that must
have completed. A call is abstract and may raise, including a nested call.
"""

import re

import z3 as z

from syntax import render, statements, words, walk
from vcgen import VC, NAME, brief, number

TARGET = re.compile(r"(?:[\w`]+(?:<[\w.,`<>? ]+>)?)(?:\.[\w`]+(?:<[\w.,`<>? ]+>)?)*")
STOPS = {
    "if",
    "match",
    "for",
    "while",
    "do",
    "try",
    "catch",
    "finally",
    "synchronized",
    "spawn",
    "loop",
    "func",
    "case",
    "=>",
    "break",
    "continue",
    "??",
    "&&",
    "||",
}


def arguments(nodes):
    """Split named and positional arguments, preserving commas inside types."""
    depth = start = 0
    for i, n in enumerate(nodes):
        if n.word == "<":
            depth += 1
        elif n.word in (">", ">>"):
            depth = max(depth - len(n.word), 0)
        elif n.word == "," and not depth:
            yield nodes[start:i]
            start = i + 1
    if start < len(nodes):
        yield nodes[start:]


def value(ns):
    """Build a term. Leave expressions outside the subset as observations."""
    if words(ns[-3:]) in (["@", "local", "!"], ["@", "local", "?"]):
        ns = ns[:-3]
    if not ns:
        raise ValueError("empty operand")
    w = words(ns)
    if "|>" in w:
        k = w.index("|>")
        return ["apply", "|>", ["", ""], [value(ns[:k]), value(ns[k + 1 :])]]
    if w[-1] == "{}" and "=>" in words(ns[-1].parts):
        if TARGET.fullmatch(render(ns[:-1])):
            return ["call", render(ns[:-1]), ["closure"], [["opaque", render(ns[-1:])]]]
        if w[-2:-1] == ["()"]:
            call = value(ns[:-1])
            if call[0] == "call":
                call[2].append("closure")
                call[3].append(["opaque", render(ns[-1:])])
                return call
    if w[-2:] == ["()", "()"]:
        args = [value(a) for a in arguments(ns[-1].parts)]
        return ["call", "invoke", ["callee"] + [""] * len(args), [value(ns[:-1])] + args]
    if w[-2:] == ["()", "[]"] and ns[-1].parts:
        return ["index", "[]", ["this", ""], [value(ns[:-1]), value(ns[-1].parts)]]
    if w == ["unsafe", "{}"] and len(list(statements(ns[1].parts))) == 1:
        return value(ns[1].parts)
    if w == ["()"] and ns[0].parts and "," not in words(ns[0].parts):
        return value(ns[0].parts)
    if w == ["[]"] or w == ["()"] and "," in words(ns[0].parts):
        values = [value(part) for part in arguments(ns[0].parts)]
        return ["apply", "tuple" if w == ["()"] else "array", [""] * len(values), values]
    if "as" in w and w.index("as") > 0 and TARGET.fullmatch(render(ns[w.index("as") + 1 :])):
        k = w.index("as")
        return ["apply", "as " + render(ns[k + 1 :]), [""], [value(ns[:k])]]
    if w[-1] == "()" and TARGET.fullmatch(render(ns[:-1])):
        target = render(ns[:-1])
        labels, args = [], []
        for part in arguments(ns[-1].parts):
            if len(part) > 2 and part[1].word == ":":
                labels.append(part[0].word)
                part = part[2:]
            else:
                labels.append("")
            args.append(value(part))
        return ["call", target, labels, args]
    # Preserve the receiver data dependency in chained calls and projections.
    if "." in w and not set(w) & {
        "+",
        "-",
        "*",
        "/",
        "!",
        "==",
        "!=",
        "&",
        "|",
        "??",
        "?",
        "as",
        "|>",
    }:
        k = len(w) - 1 - w[::-1].index(".")
        if k and (any(x in w[:k] for x in ("()", "[]")) or w[0].startswith('"')):
            member = value(ns[k + 1 :])
            if member[0] in ("call", "index"):
                op, name, labels, args = member
                return [op, "." + name, ["this"] + labels, [value(ns[:k])] + args]
            if member[0] == "read":
                return ["apply", "." + member[1], ["this"], [value(ns[:k])]]
    if w[-1] == "[]" and ns[-1].parts and re.fullmatch(NAME, render(ns[:-1])):
        return ["index", render(ns[:-1]), [""], [value(ns[-1].parts)]]
    if "+" in w and w[0] != "+" and not set(w) & {"-", "==", "!=", "||", "&&", "??", "=>"}:
        k = len(w) - 1 - w[::-1].index("+")
        # Overloaded + is an uninterpreted operator, e.g. String concatenation.
        return ["apply", "+", ["", ""], [value(ns[:k]), value(ns[k + 1 :])]]
    text = render(ns)
    if TARGET.fullmatch(text) or number(text) is not None or (len(ns) == 1 and text[0] in "\"'"):
        return ["read", text]
    return ["opaque", text]


def segment(block):
    ops = []
    for st in statements(block):
        if len(ops) >= 12 or len(render(st)) > 1500:
            break
        w = words(st)
        if (
            set(w) & STOPS
            or ("?" in w and not ("=" in w and w.index("?") < w.index("=")))
            or any(x in w for x in ("++", "--", "+=", "-=", "|=", "&="))
        ):
            break
        kind, dst = "eval", ""
        if "=" in w:
            k = w.index("=")
            kind = "bind" if w[0] in ("let", "var") else "store"
            dst = w[1] if kind == "bind" else render(st[:k])
            if kind == "bind" and dst == "()" and k == 2 and st[k + 1 :]:
                names = [render(a) for a in arguments(st[1].parts)]
                rhs = value(st[k + 1 :])
                if rhs[0] != "call" or not all(x.isidentifier() for x in names):
                    break
                tmp = f"$tuple{len(ops)}"
                ops.append(["bind", tmp, rhs])
                for j, name in enumerate(names):
                    if name != "_":
                        ops.append(
                            ["bind", name, ["apply", f"component{j}", ["this"], [["read", tmp]]]]
                        )
                continue
            if k == 4 and w[1:3] == ["()", "."] and st[k + 1 :]:
                ops.append(
                    [
                        "eval",
                        "",
                        [
                            "apply",
                            "store." + w[3],
                            ["receiver", "value"],
                            [value(st[:2]), value(st[k + 1 :])],
                        ],
                    ]
                )
                continue
            if not re.fullmatch(NAME, dst) or not st[k + 1 :]:
                break
            st = st[k + 1 :]
        elif w[0] in ("return", "throw"):
            kind, st = w[0], st[1:]
        elif w[0] in ("var", "let", "const", "@"):
            break
        if not st or words(st) == ["()"] and not st[0].parts:
            break
        term = value(st)
        if term[0] == "opaque" or (
            kind == "eval"
            and term[0] == "read"
            and not ops
            and not (len(st) == 1 and st[0].word.startswith('"'))
        ):
            break
        if kind == "eval" and st[-1] is block[-1] and term[0] in ("index", "apply"):
            # Expose the final expression value, whether consumed or discarded.
            kind = "value"
        ops.append([kind, dst, term])
        if kind in ("return", "throw"):
            break
    if ops and any(k != "bind" or v[0] in ("call", "index", "apply") for k, _, v in ops):
        return dict(kind="flow", line=block[0].line, ops=ops)


def flows(body):
    blocks = set()
    for ns in walk(body):
        if not ns:
            continue
        # Only actual blocks, never argument lists, condition lists or type lists.
        if ns is body or id(ns) in blocks:
            c = segment(ns)
            if c:
                yield c
        for n in ns:
            if n.word == "{}" and n.parts:
                blocks.add(id(n.parts))


def flatten(ops):
    events = []

    def visit(t):
        if t[0] in ("read", "opaque"):
            return t
        kind, target, labels, args = t
        leaves = [visit(x) for x in args]
        result = ["tmp", len(events)]
        events.append([kind, target, labels, leaves])
        return result

    for kind, dst, expr in ops:
        arg = visit(expr)
        if kind != "eval" or arg[0] != "tmp":
            events.append([kind, dst, [""], [arg]])
    return events


def trace(actual, contract):
    steps = flatten(actual["ops"])
    spec = contract["events"]
    if len(spec) != len(steps):
        raise ValueError("changed flow length")
    ids = {}
    symbols = {}

    def code(x):
        return z.BitVecVal(ids.setdefault(x, len(ids) + 1), 32)

    def lookup(term, regs, i):
        k, name = term
        if k == "tmp":
            return regs[("tmp", name)]
        if k == "read":
            if ("local", name) in regs:
                return regs[("local", name)]
            n = number(name)
            if n is not None:
                return z.BitVecVal(n, 64)
            if name.startswith(('"', "'")) and "${" not in name:
                return z.ZeroExt(32, code(("literal", name)))
        key = (name, i if k == "opaque" or "." in name else None)
        return z.BitVec("obs_" + str(symbols.setdefault(key, len(symbols))), 64)

    # Each call outcome is fresh per site. Reads of a bound local use its
    # current SSA version. Fields, complex operands and call outputs are
    # observations, without purity or alias assumptions about callees.
    def label(ev):
        return code((ev[0], ev[1], tuple(ev[2])))

    def update(regs, ev, i, args):
        k, name = ev[:2]
        if k == "bind" or k == "store" and ("local", name) in regs:
            regs["local", name] = args[0]
        if k in ("call", "index", "apply"):
            regs["tmp", i] = z.BitVec(f"outcome_{i}", 64)

    expected, need, refs = [], [z.Bool("entered")], {}
    for i, ev in enumerate(spec):
        values = [lookup(x, refs, i) for x in ev[3]]
        expected.append((z.And(*need), label(ev), values))
        update(refs, ev, i, values)
        if ev[0] in ("call", "index", "apply"):
            need.append(z.Bool(f"ok_{i}"))

    # Select a dataflow edge to mutate. If the region consists entirely of
    # nullary calls, exchange the last normal and exceptional successors.
    normal_exit = z.And(*need)
    fault = next((j for j in reversed(range(len(steps))) if steps[j][3]), None)

    def lower(change):
        regs, equations, errors, live = {}, [], [], []
        pc = z.Bool("entered")
        for i, ev in enumerate(steps):
            reach = z.Bool(f"active_{i}")
            event = z.BitVec(f"event_{i}", 32)
            equations += [reach == pc, event == label(ev)]
            want, target, inputs = expected[i]
            errors.extend([reach != want, z.And(reach, event != target)])
            live.append(reach)
            args = []
            for j, t in enumerate(ev[3]):
                value = lookup(t, regs, i)
                if change and fault == i and j == 0:
                    value = value ^ 1
                slot = z.BitVec(f"arg_{i}_{j}", 64)
                equations.append(slot == value)
                args.append(slot)
                errors.append(z.And(reach, slot != inputs[j]))
            update(regs, ev, i, args)
            pc = reach
            if ev[0] in ("call", "index", "apply"):
                ok = z.Bool(f"ok_{i}")
                swap = change and fault is None and i == len(steps) - 1
                pc = z.And(reach, z.Not(ok) if swap else ok)
        # Completion here concerns evaluation of the region's operands. Its
        # last instruction may itself be a return or a throw.
        errors.append(pc != normal_exit)
        return z.And(*equations, z.Or(*errors)), z.And(*equations, *live, pc)

    fixed, live = lower(False)
    mutant, _ = lower(True)
    names = " -> ".join(e[1] or e[0] for e in steps)
    change = (
        "swap normal and exceptional call successors"
        if fault is None
        else f"xor first operand of event {fault + 1} with 1"
    )
    return VC(
        [z.Bool("entered")],
        fixed,
        mutant,
        [live],
        f"L{actual['line']} {len(steps)} events {brief(names)}",
        change,
    )
