#!/usr/bin/env python3
"""Wave 37 proof replay. Authoring and manifest validation live in verify.py."""

import ast
import json
import re
import sys
import time

sys.dont_write_bytecode = True
from z3 import And, Or, Not, Bool, BitVec, Solver, sat, unsat
from paired_smt import check_z3
from source import HOME, anchor, effect, describe, fingerprints

SUITE = "deep_cjcj_sema_expr_flow_w37"


def policies():
    for raw in (HOME / "policies.txt").read_text().splitlines():
        if not raw or raw.startswith("#"):
            continue
        if raw.startswith("@"):
            key = raw[1:]
            continue
        loc, name, formula, flip = raw.split()
        n, _, start = loc.partition("/")
        yield key, int(n), int(start) if start else None, name, formula, flip


def binding(key, n, start):
    first, tree, statement = effect(key, n, start)
    _, leaves = describe(tree)
    return tree, dict(
        entry=first, effect=statement, inputs={chr(97 + i): v for i, v in enumerate(leaves)}
    )


def specification(expr, inputs):
    """Independent policy grammar: conjunction, disjunction and complement."""

    def visit(node):
        if isinstance(node, ast.Name):
            return inputs[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Invert):
            return Not(visit(node.operand))
        if isinstance(node, ast.BinOp):
            op = {ast.BitAnd: And, ast.BitOr: Or}[type(node.op)]
            return op(visit(node.left), visit(node.right))
        raise ValueError(ast.dump(node))

    return visit(ast.parse(expr, mode="eval").body)


def variables(inputs):
    """Shared tag and size fields. Helper outcomes are uninterpreted predicates."""
    enum = {}

    def decode(a):
        if a.endswith(".isSome()"):
            return Bool("some:" + a[:-9])
        if a.endswith(".isNone()"):
            return Not(Bool("some:" + a[:-9]))
        m = re.fullmatch(r"(.+?)==(ASTKind|TokenKind|TypeKind|SynPos)\.(\w+)", a)
        if m:
            return BitVec(m[1], 16) == enum.setdefault(m[2] + m[3], len(enum) + 1)
        m = re.fullmatch(r"([.\w]+)(==|<|>|>=|<=)(\d+)", a)
        if m:
            x = BitVec(m[1], 64)
            y = int(m[3])
            return {"==": x == y, "<": x < y, ">": x > y, ">=": x >= y, "<=": x <= y}[m[2]]
        return Bool(a)

    return {k: decode(v) for k, v in inputs.items()}


def lower(t, env, flip):
    if isinstance(t, bool):
        return t
    if t[0] == "p":
        v = env[t[1]]
        return Not(v) if t[1] == flip else v
    args = [lower(c, env, flip) for c in t[1:]]
    return {"&": And, "|": Or, "!": Not}[t[0]](*args)


def models():
    pins = json.loads((HOME / "bindings.json").read_text())
    for key, n, start, name, formula, flip in policies():
        tree, pin = binding(key, n, start)
        if pin != pins[name]:
            raise ValueError(f"{name}: changed CFG inputs or effect at {key}:{n}")
        inputs = pin["inputs"]
        vs = variables(inputs)
        env = {v: vs[k] for k, v in inputs.items()}
        expected = specification(formula, vs)
        actual = lower(tree, env, None)
        mutant = lower(tree, env, inputs[flip])
        # Reachability of both outcomes is checked separately from the contract.
        yield (
            key,
            n,
            name,
            actual != expected,
            mutant != expected,
            f"line {n} reach {name.replace('_',' ')} iff {formula}",
            "invert " + inputs[flip],
            (actual, Not(actual)),
        )
    from semantics import obligations

    yield from obligations()


def check(s, query, want, label):
    s.push()
    try:
        s.add(query)
        result = check_z3(s)
        if result != want:
            detail = s.model() if result == sat else s.reason_unknown() if result != unsat else ""
            raise RuntimeError(f"{label}: expected {want}, got {result} {detail}")
    finally:
        s.pop()


def main():
    start = time.monotonic()
    manifest = json.loads((HOME / "anchors.json").read_text())
    records = manifest["anchors"]
    s = Solver()
    s.set(timeout=5000)
    names = set()
    for i, (key, n, name, bad, mutant, claim, mutation, paths) in enumerate(models()):
        if name in names or records[i] != anchor(key, n, name):
            raise ValueError(f"duplicate or stale model {name}")
        names.add(name)
        for pc in paths:
            check(s, pc, sat, name + "/reach")
        check(s, bad, unsat, name + "/fixed")
        print(f"[PASS] {name}/fixed: z3 UNSAT ({claim})")
        check(s, mutant, sat, name + "/neg")
        print(f"[PASS] {name}/neg: z3 SAT ({mutation})")
    total = len(names)
    if total != len(records) or total < 220:
        raise ValueError("incomplete manifest")
    if fingerprints(records) != json.loads((HOME / "source_pins.json").read_text()):
        raise ValueError(
            "Source changed outside the observed predicates. Review supporting code before updating pins."
        )
    print(
        f"PASS {SUITE}: {total} proofs UNSAT, {total} negative controls caught ({time.monotonic()-start:.3f}s)"
    )


if __name__ == "__main__":
    main()
