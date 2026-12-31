#!/usr/bin/env python3
"""Wave 25. Local semantic refinements, finite machines and source-linked checks."""

import argparse
import hashlib
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
from collections import Counter, deque
from itertools import product
from pathlib import Path

os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
sys.dont_write_bytecode = True
import z3 as z  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = Path(os.getenv("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj"))
SRC = "packages/sema/src/"
sources = {}
proved, rejected, witnesses = set(), set(), set()
machines = {}
finite = Counter()
B = (False, True)


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def equal(group, actual, expected, *inputs):
    require(actual == expected, (group, inputs, actual, expected))
    finite[group] += 1


def anchors(audit):
    data = json.loads((HERE / "anchors.json").read_text())
    require(data["repo"] == "cjcj" and data["suite"] == "sema_remaining_100pct", "manifest")
    prod = {
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / SRC).rglob("*.cj")
        if not p.name.endswith("_test.cj")
        and not p.name.startswith("test_")
        and not {"tests", "test", "unittest"}.intersection(p.parts)
    }
    old = set(data["baseline"]["prior_paths"])
    require(old <= prod and len(old) == 151, "baseline mismatch")
    if audit:
        formal = Path(os.getenv("FORMAL_ROOT", str(HERE.parents[1])))
        previous = formal / "llvm_smt/sema_flow_patterns_generics/anchors.json"
        extract = runpy.run_path(str(formal / "scripts/check_source_anchors.py"))["extract_entries"]

        def paths(files):
            return {
                e["file"]
                for p in files
                for e in extract(json.loads(p.read_text()), p.stem)
                if e["repo"] == "cjcj"
            } & prod

        base, wave = paths(formal.rglob("anchors.json")), paths([previous])
        require(old == base | wave, ("baseline changed", old ^ (base | wave)))
        print(f"Baseline audit passed ({len(base)} formal, {len(wave - base)} additional in Wave 24)")
    files = set()
    total = 0
    for row in data["anchors"]:
        f = row["file"]
        require(
            row["repo"] == "cjcj"
            and f in prod
            and f not in files
            and not f.startswith(SRC + "Test/")
            and row["new"] is (f not in old),
            f,
        )
        files.add(f)
        raw = (ROOT / f).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == row["sha256"], "source drift " + f)
        source = raw.decode()
        sources[f[len(SRC) : -3]] = source
        lines = source.splitlines()
        require(len(row["symbols"]) == len(set(row["lines"])) == len(row["lines"]) > 0, f)
        for name, n in zip(row["symbols"], row["lines"]):
            require(
                re.fullmatch(r"\w+", name)
                and 1 <= n <= len(lines)
                and re.match(r"^\s*(?:\w+\s+)*func\s+" + name + r"\(", lines[n - 1]),
                (f, n, name),
            )
            total += 1
    require({r["model"] for r in data["anchors"]} == {m.__name__ for m in MODELS}, "model map")
    require(len(files - old) >= 84 and len(files | old) >= 0.9 * len(prod), "coverage regression")
    print(
        f"Verified {total} declarations in {len(files)} files, {len(files - old)} new. "
        f"Combined {len(files | old)}/{len(prod)} ({len(files | old) / len(prod):.2%})"
    )


def solve(name, expected, *facts):
    s = z.Solver()
    s.set(timeout=15000)
    s.add(*facts)
    result = s.check()
    if result != expected:
        detail = s.model() if result == z.sat else s.reason_unknown()
        raise AssertionError((name, expected, result, detail))
    if result == z.sat:
        return s.model()


def prove(name, claim, *pre):
    require(name not in proved, name)
    solve(name, z.sat, *pre)
    solve(name, z.unsat, *pre, z.Not(claim))
    proved.add(name)


def reject(name, correct, mutant, contract, *pre):
    """Find a mutant counterexample and replay its exact inputs and output."""
    prove(name, contract(correct), *pre)
    m = solve(name, z.sat, *pre, z.Not(contract(mutant)))
    variables = {v for t in (*pre, correct, mutant, contract(mutant)) for v in z.z3util.get_vars(t)}
    fixed = [v == m.eval(v, model_completion=True) for v in sorted(variables, key=str)]
    bad = m.eval(mutant, model_completion=True)
    solve(name, z.sat, *pre, *fixed, mutant == bad)
    solve(name, z.unsat, *pre, *fixed, correct == bad)
    rejected.add(name)
    print("  REJECT", name, "UNSAT replay of", bad, "at", ", ".join(map(str, fixed)))


def discrepancy(name, observed, allowed, *facts):
    m = solve(name, z.sat, *facts, observed, z.Not(allowed))
    witnesses.add(name)
    print("  SAT witness", name, str(m).replace("\n", " "))


def explore(name, initial, successors, invariant, rank, terminal):
    """All reachable states, including deadlocks. Rank proves finite progress."""
    todo, seen = deque(initial), set(initial)
    edges = ends = 0
    while todo:
        s = todo.popleft()
        require(invariant(s) and rank(s) >= 0, (name, "invariant", s))
        out = list(successors(s))
        require(bool(out) != terminal(s), (name, "deadlock or late transition", s))
        if not out:
            ends += 1
        for t in out:
            require(rank(t) < rank(s), (name, "progress", s, t))
            edges += 1
            if t not in seen:
                todo.append(t)
                seen.add(t)
    require(ends and edges, name)
    machines[name] = len(seen), edges, ends
    print(f"  {name} verified {len(seen)} states, {edges} edges, {ends} terminal states")


def section(file, first, last):
    return "\n".join(sources[file].splitlines()[first - 1 : last])


def operators():
    # Read actual fixed tables independently of the inheritance decision tree.
    util = "TypeCheckUtil"

    def pairs(lo, hi):
        return dict(
            re.findall(r"out.add\(\(TypeKind.TYPE_(\w+), TypeKind.TYPE_(\w+)\)\)", section(util, lo, hi))
        )

    ints = pairs(101, 115)
    nums = {**ints, **pairs(116, 123)}
    rel = pairs(124, 146)
    expected = {s + w for s in ("INT", "UINT") for w in ("8", "16", "32", "64", "_NATIVE")}
    expected.add("IDEAL_INT")
    floats = set("FLOAT16 FLOAT32 FLOAT64 IDEAL_FLOAT".split())
    equal("numeric table", ints, {k: k for k in expected})
    equal("numeric table", nums, {k: k for k in expected | floats})
    equal("numeric table", rel, {k: "BOOLEAN" for k in set(nums) | {"RUNE"}})
    # Reject any change to the two links that identify shared evaluated expressions.
    require(
        "callBase.baseExpr.getOrThrow().mapExpr = assignExpr.leftValue"
        in section("Desugar/DesugarInTypeCheck", 580, 620),
        "compound receiver identity",
    )
    require(
        "preserveMapExpr: expr.isCompound" in section("Desugar/DesugarInTypeCheck", 537, 578),
        "compound index identity",
    )
    arith = set("ADD SUB MUL DIV".split())
    bit = set("BITAND BITOR BITXOR MOD".split())
    shifts, logic = {"LSHIFT", "RSHIFT"}, {"AND", "OR"}
    order, eq = {"LT", "LE", "GT", "GE"}, {"EQUAL", "NOTEQ"}
    powers = {("INT64", "UINT64"), ("FLOAT64", "FLOAT64"), ("FLOAT64", "INT64")}
    compound = arith | bit | shifts | logic | {"EXP"}
    base = dict(
        re.findall(
            r"case TokenKind\.(\w+) => TokenKind\.(\w+)", section("Desugar/DesugarInTypeCheck", 39, 56)
        )
    )
    equal("compound map", base, {op + "_ASSIGN": op for op in compound})
    overload = set(re.findall(r"TokenKind\.(\w+)", section("TypeCheckExpr/Diags", 34, 41)))
    equal("overload diagnostics", overload, (compound - logic) | order | eq | {"NOT"})
    overflow = set(re.findall(r"TokenKind\.(\w+) => true", section("TypeCheckOverflow", 7, 25)))
    equal("overflow flags", {base[k] for k in base if k in overflow}, arith | {"EXP", "MOD"})
    bool_ty = "BOOLEAN"
    signatures = {}
    for op, table in [
        (arith, nums),
        (bit, ints),
        (order, rel),
        (eq, dict(rel, UNIT=bool_ty, BOOLEAN=bool_ty)),
        (logic, {bool_ty: bool_ty}),
    ]:
        for o in op:
            for ty, result in table.items():
                signatures[o, ty, ty] = result
    for o, left, right in product(shifts, ints, ints):
        signatures[o, left, right] = left
    for left, right in powers:
        signatures["EXP", left, right] = left

    def inherited(o, left, right):
        if o == "EXP":
            if (left == "INT64" and right == "UINT64") or (left == "FLOAT64" and right in ("FLOAT64", "INT64")):
                return left
        elif o in shifts:
            if left in expected and right in expected:
                return left
        elif left == right:
            if o in arith and left in expected | floats or o in bit and left in expected:
                return left
            if o in order | eq and left in expected | floats | {"RUNE"}:
                return bool_ty
            if o in eq and left in (bool_ty, "UNIT") or o in logic and left == bool_ty:
                return bool_ty
        return None

    kinds = set(rel) | {bool_ty, "UNIT", "USER"}
    for o, left, right in product(compound | eq | order, kinds, kinds):
        equal("binary inheritance", inherited(o, left, right), signatures.get((o, left, right)), o, left, right)
    for o, k in product(("SUB", "NOT", "INCR", "DECR"), kinds):
        returns = k in expected or (o == "SUB" and k in floats) or (o == "NOT" and k == bool_ty)
        equal(
            "unary inheritance",
            returns,
            k in {"SUB": nums, "NOT": dict(ints, BOOLEAN=bool_ty), "INCR": ints, "DECR": ints}[o],
        )
    names = section("Desugar/AfterTypeCheck/CallExpr", 21, 63)
    table = {}
    for cond, op in re.findall(r"if \((.*?)\) \{\s*return TokenKind\.(\w+)", names, re.S):
        for key in re.findall(r'"(\w+)"', cond):
            table[key] = op
    suffixes = dict(
        Less="LT", Greater="GT", LessOrEqual="LE", GreaterOrEqual="GE", Equal="EQUAL", NotEqual="NOTEQ"
    )
    types = [
        p + w for p in ("Int", "UInt", "Float") for w in ("8", "16", "32", "64") if p + w != "Float8"
    ]
    equal("intrinsic table", table, {t + s: op for t in types for s, op in suffixes.items()})
    for (key, op), arity, done in product(table.items(), range(4), B):
        k = re.match(r"[A-Za-z]+\d+", key)[0].upper()
        lowered = signatures.get((op, k, k)) if not done and arity == 2 else None
        equal("comparison lowering", lowered, bool_ty if (arity, done) == (2, False) else None)
    abstract, operator, ext, found, same = z.Bools("abstract operator extension builtin same_result")
    handled = z.And(abstract, operator, ext, found)
    created = z.And(handled, same)
    diagnosed = z.And(handled, z.Not(same))
    prove(
        "synthesis partitions handled signatures",
        z.And(handled == z.Xor(created, diagnosed), z.Not(z.And(created, diagnosed))),
    )
    reject("incompatible builtin stub", created, handled, lambda emit: z.Implies(emit, same))

    # Functional syntax filtering retains the best nonempty tier for diagnostics.
    # One positional lambda, no named/default arguments.
    for params in product(("missing", "int", "func", "any", "generic"), repeat=4):
        groups = [[], [], []]
        for i, k in enumerate(params):
            tier = 2 if k == "missing" else int(k == "int")
            groups[tier].append(i)
        result = next(g for g in groups if g)
        penalty = [("missing", "int").index(k) if k in ("missing", "int") else 2 for k in params]
        equal("syntax candidates", result, [i for i, p in enumerate(penalty) if p == max(penalty)])
    # Shadowing is signature-local. Higher lexical levels remove matching
    # imported (-1) or outer candidates. Preserve declaration order for ties.
    for candidates in product(list(product((-1, 0, 1), ("Int8", "Int64"), B)), repeat=3):
        retained = list(candidates)
        for level, ty, gen in candidates:
            retained = [(d, t, g) for d, t, g in retained if d >= level or (t, g) != (ty, gen)]
        highest = {}
        for d, t, g in candidates:
            highest[t, g] = max(highest.get((t, g), -1), d)
        equal("scope shadowing", retained, [c for c in candidates if c[0] == highest[c[1:]]])
    # Same instantiated inputs, modes and arity, two non-generic member owners.
    li, la, ri, ra = z.Bools("left_interface left_abstract right_interface right_abstract")
    left = z.And(z.Or(ri, ra), z.Not(li), z.Not(la))
    right = z.And(z.Or(li, la), z.Not(ri), z.Not(ra))
    prove(
        "strict implementation preference",
        z.And(z.Not(z.And(left, right)), z.Or(left, right) == z.Xor(z.Or(li, la), z.Or(ri, ra))),
    )
    reject(
        "abstract body preferred",
        left,
        z.And(z.Or(ri, ra), z.Not(li)),
        lambda winner: z.Implies(winner, z.Not(la)),
    )


def assignment():
    # Ordinary overloaded value update. Smaller rank denotes a more specific class.
    ret, lhs, count, width = z.Ints("result lhs count width")
    writable, resolved, function, alone = z.Bools("mutable resolved function bare_this")
    place = z.And(writable, z.Not(z.Or(function, alone)))
    inferred = z.And(resolved, place, ret <= lhs)
    reject(
        "widening operator writeback",
        inferred,
        z.And(resolved, place),
        lambda ok: z.Implies(ok, ret <= lhs),
        ret >= 0,
        lhs >= 0,
    )
    reject(
        "immutable writeback",
        inferred,
        z.And(resolved, ret <= lhs),
        lambda ok: z.Implies(ok, writable),
        z.Not(function),
        z.Not(alone),
    )
    valid = z.And(count >= 0, count < width)
    reject(
        "shift by full width",
        valid,
        z.And(count >= 0, count <= width),
        lambda ok: z.Implies(ok, width - count >= 1),
        z.Or(*[width == w for w in (8, 16, 32, 64)]),
    )
    prove("negative shift excluded", z.Not(valid), count < 0, width > 0)
    # Trial diagnostics have one owner. Consume before rollback, replay only on failure.
    for trial, builtin, ok, kind in product(B, B, B, ("value", "func", "enum ctor", "macro", "this")):
        trial_ok = trial and kind == "value"
        saved = ["overload note" if trial_ok else "overload error"]
        emitted = []
        if trial_ok:
            emitted.extend(saved)
            chosen = "recovered builtin" if builtin else "call"
        else:
            chosen = "fallback"
            if kind != "value" or not ok:
                emitted.extend(saved)
                emitted.append("invalid " + kind if kind != "value" else "incompatible")
        saved.clear()
        equal(
            "diagnostic replay",
            emitted.count("overload error"),
            int(not trial_ok and (kind != "value" or not ok)),
        )
        equal("trial commitment", chosen == "call", trial and not builtin and kind == "value")
    for target, position, call in product(B, repeat=3):
        note = "decl" if target and position else "call" if call else None
        equal("immutable note", note is not None, (target and position) or call)

    # Trial, report/rollback, and close. Diagnostics are never both stashed and
    # published. Model only overload success and ordinary builtin fallback.
    def trial_step(s):
        trial, builtin, fallback, pc, ast, visible, saved = s
        if pc == 0:
            yield trial, builtin, fallback, 1, "call", (), ("note" if trial else "error",)
        elif pc == 1:
            if trial:
                ast = "source" if builtin else "call"
                visible, saved = saved, ()
            else:
                ast = "source"
            yield trial, builtin, fallback, 2, ast, visible, saved
        elif pc == 2:
            if not trial and not fallback:
                visible += saved + ("incompatible",)
            yield trial, builtin, fallback, 3, ast, visible, ()

    def trial_inv(s):
        trial, builtin, fallback, pc, ast, visible, saved = s
        if set(visible) & set(saved) or pc < 2 and visible:
            return False
        if pc >= 2 and (ast == "call") != (trial and not builtin):
            return False
        if pc == 3:
            expected = ("note",) if trial else () if fallback else ("error", "incompatible")
            return visible == expected and not saved
        return True

    explore(
        "overload rollback",
        [(a, b, c, 0, "source", (), ()) for a, b, c in product(B, repeat=3)],
        trial_step,
        trial_inv,
        lambda s: 3 - s[3],
        lambda s: s[3] == 3,
    )

    # Shape recursion keeps a separate flattened index for successful lowered leaves.
    def match(left, right, lowered, pos):
        if isinstance(left, tuple):
            return (
                isinstance(right, tuple)
                and len(left) == len(right)
                and all(match(lhs, rhs, lowered, pos) for lhs, rhs in zip(left, right))
            )
        i = pos[0]
        pos[0] += 1
        return lowered[i] or (isinstance(right, int) and right <= left)

    for a, b, c, ok in product(range(3), range(3), range(3), product(B, repeat=3)):
        for rhs in ((a, (b, c)), (a, b, c), ((a, b), c), (a, (b,))):
            good = match((0, (1, 0)), rhs, ok, [0])
            equal(
                "nested assignment",
                good,
                rhs == (a, (b, c)) and all(x or y <= t for x, y, t in zip(ok, (a, b, c), (0, 1, 0))),
            )

    # Extern updates use explicit temporaries. Other paths assume mapExpr sharing.
    # Integer pc indexes the operational stages. The invariant uses an independent event trace.
    def steps(s):
        mode, index, short, pc, events = s
        if pc == 6:
            return
        action = ("base", "key", "read", "rhs", "apply", "write")[pc]
        skip = (
            (pc == 1 and not index)
            or (pc in (2, 4) and mode == "plain")
            or (pc == 3 and mode == "logical" and short)
        )
        yield mode, index, short, pc + 1, events + (() if skip else (action,))

    def ordered(s):
        mode, index, short, pc, events = s
        ref = ["base"] + ["key"] * index
        if mode != "plain":
            ref.append("read")
        if not (mode == "logical" and short):
            ref.append("rhs")
        if mode != "plain":
            ref.append("apply")
        ref.append("write")
        return list(events) == ref[: len(events)] and (pc < 6 or len(ref) == len(events))

    explore(
        "lvalue evaluation",
        [(m, i, h, 0, ()) for m, i, h in product(("plain", "extern", "overloaded", "logical"), B, B)],
        steps,
        ordered,
        lambda s: 6 - s[3],
        lambda s: s[3] == 6,
    )
    indexed, logical, runtime = z.Bools("indexed logical runtime")
    arity = z.Int("indices_or_type_args")
    shape = z.If(indexed, arity == 1, arity == 0)
    reject(
        "extern logical update",
        z.And(runtime, shape, z.Not(logical)),
        z.And(runtime, shape),
        lambda ok: z.Implies(ok, z.Not(logical)),
        arity >= 0,
    )
    # Access/update sites coincide because both refer to the same temporary.
    update = section("TypeCheckExpr/ExternDesugaring", 189, 221)
    for tmp in ("$externReceiver", "$externIndex", "$externOp"):
        require(update.count(tmp) == 1, tmp)
    reads, keys = z.Ints("receiver_evals key_evals")
    reject(
        "duplicate receiver",
        reads,
        reads + 1,
        lambda n: n + keys == z.If(indexed, 2, 1),
        reads == 1,
        keys == z.If(indexed, 1, 0),
    )


def inference():
    # Both paths unbox the target and reject explicit suffix mismatches
    # before considering the more permissive general boxing fallback.
    for start, end, primitive in [(65, 98, "Integer"), (100, 129, "Floating")]:
        block = section("TypeCheckExpr/LitConstExpr", start, end)
        order = 0
        for fragment in ("let inner = UnboxOptionType(target)", "inner.Is" + primitive + "SubType()",
                         "suffixKind == inner.kind", "lce.SetTy(inner)", "return false",
                         "typeManager.IsLitBoxableType(basicTy, target)"):
            order = block.index(fragment, order) + len(fragment)
    tm = section("TypeManager", 2210, 2225)
    for family_name in ("Integer", "Floating"):
        require("root.Is" + family_name + "() && leaf.Is" + family_name + "()" in tm, family_name)
    require("return IsLitBoxableType(leaf, root.TypeArgAt(0))" in tm, "recursive literal boxing")
    # Raw integer ranges and bit-level reconstruction use independent encodings.
    for w in (8, 16, 32, 64):
        v = z.Int("value")
        signed = z.Bool("signed")
        lo = z.If(signed, -(1 << (w - 1)), 0)
        hi = z.If(signed, 1 << (w - 1), 1 << w)
        fits = z.And(lo <= v, v < hi)
        residue = v % (1 << w)
        decoded = z.If(z.And(signed, residue >= 1 << (w - 1)), residue - (1 << w), residue)
        prove(f"range roundtrip {w}", fits == (decoded == v))
        bits = z.BitVec("operand", 64)
        mask = (1 << w) - 1
        masked = bits & mask
        full = z.If(masked & (1 << (w - 1)) != 0, masked | ~mask, masked)
        prove(f"asm sign extension {w}", full == z.SignExt(64 - w, z.Extract(w - 1, 0, bits)))
    reject(
        "signed upper endpoint",
        fits,
        z.And(lo <= v, v <= hi),
        lambda ok: z.Implies(ok, decoded == v),
        signed,
    )
    # A suffix fixes the primitive kind even through nested Option layers.
    suffix, target, depth, value = z.Ints("suffix target depth value")
    # 0 ideal, 1 Int8, 2 Int64, 3 Float32, 4 Float64.
    agreement = z.Or(suffix == 0, suffix == target)
    family = z.Or(suffix == 0, (suffix <= 2) == (target <= 2))
    fit = z.If(
        target == 1,
        z.And(value >= -128, value < 128),
        z.If(target == 2, z.And(value >= -(1 << 63), value < 1 << 63), True),
    )
    impl = z.And(fit, z.Or(suffix == target, suffix == 0))
    old_boxing = z.And(fit, z.If(depth == 0, agreement, family))
    spec = z.And(fit, agreement)
    domain = [target >= 1, target <= 4, suffix >= 0, suffix <= 4, depth >= 0]
    prove("direct primitive suffix", impl == spec, *domain, depth == 0)
    prove("ideal in same literal family", impl == spec, *domain, suffix == 0)
    prove("boxed primitive suffix", impl == spec, *domain, depth > 0)
    for name, s, t, v in [("I1.int", 2, 1, 1), ("I1.range", 1, 2, 128), ("I1.float", 4, 3, 1)]:
        reject(name, impl, old_boxing, lambda result: result == spec,
               *domain, depth == 1, suffix == s, target == t, value == v)

    # Two ordinary primitive operands. Either side may supply a fixed context.
    # The selected kind is passed to Check for the other operand and call argument.
    def check(arg, context):
        k, x = arg
        size = context if k == 0 else k
        return size if size == context and -(1 << (size - 1)) <= x < 1 << (size - 1) else None

    args = list(product((0, 8, 16, 64), (-129, -128, 0, 127, 128, 32768)))
    for a, b, context in product(args, args, (None, 8, 16, 64)):
        chosen = context or a[0] or b[0] or 64
        got = chosen if check(a, chosen) and check(b, chosen) else None
        possible = [
            k
            for k in (8, 16, 64)
            if context in (None, k)
            and all(s in (0, k) and -(2 ** (k - 1)) <= n <= 2 ** (k - 1) - 1 for s, n in (a, b))
        ]
        equal("bidirectional integer", got, max(possible, default=None), a, b, context)
    defaults = re.findall(
        r"== TypeKind.TYPE_IDEAL_(\w+)\) \{ TypeKind.TYPE_(\w+)",
        section("TypeCheckExpr/LitConstExpr", 25, 31),
    )
    equal("default literal", dict(defaults), {"INT": "INT64", "FLOAT": "FLOAT64"})
    for a, b in product(("Int8", "UInt64", "Float32"), repeat=2):
        syn = a if all("Int" in t for t in (a, b)) else None
        equal("shift synthesis", syn, a if "Float32" not in (a, b) else None)


def aggregates():
    n, k, i = z.Ints("arity expected index")
    literal, int64, assignable, generic, const, steps64 = z.Bools(
        "literal int64 assignable generic constant step_Int64"
    )
    bounds = z.And(i >= 0, i < n)
    tuple_ok = z.And(literal, int64, bounds, assignable)
    reject(
        "tuple subscript boundary",
        tuple_ok,
        z.And(literal, int64, i >= 0, i <= n, assignable),
        lambda ok: z.Implies(ok, i < n),
        n >= 2,
    )
    reject(
        "dynamic tuple index",
        tuple_ok,
        z.And(int64, bounds, assignable),
        lambda ok: z.Implies(ok, literal),
        n >= 2,
    )
    varray = z.And(int64, assignable)
    prove("VArray index does not require literal", varray, int64, assignable, z.Not(literal))
    bad = z.BitVec("bad_elements", 8)
    fixed = z.And(n == k, bad == 0)
    reject("wrong VArray length", fixed, bad == 0, lambda ok: z.Implies(ok, n == k), n >= 0, k >= 0)

    # Compare the public standalone helper with the active TypeChecker method.
    require(
        "ChkArrayLit(ctx, realTarget, arrayLit)" in section("TypeCheckExpr/TypeChecker", 723, 727),
        "array dispatch changed",
    )
    helper = (ROOT / SRC / "TypeCheckBuiltinExpr.cj").read_text().split("public func ChkArrayLit(")[1]
    require(helper.index("varrayTy.size != arrayLit.children.size") <
            helper.index("if (arrayLit.children.isEmpty())", helper.index("if (let Some(varrayTy)")),
            "size check precedes empty array acceptance")
    shape = [n >= 0, k >= 0, z.Implies(n == 0, bad == 0)]
    standalone = z.And(n == k, z.Or(n == 0, bad == 0))
    reject("A1.helper", standalone, z.Or(n == 0, fixed), lambda ok: ok == fixed, *shape)
    # The legality pass has an additional unsigned bound test after Int64 checking.
    uint_index = z.If(i < 0, i + (1 << 64), i)
    prove(
        "constant VArray subscript",
        (uint_index < n) == bounds,
        i >= -(1 << 63),
        i < (1 << 63),
        n >= 0,
        n < (1 << 63),
    )
    reject(
        "negative VArray index",
        uint_index < n,
        i < n,
        lambda ok: z.Implies(ok, i >= 0),
        i >= -(1 << 63),
        i < (1 << 63),
        n >= 0,
        n < (1 << 63),
    )
    # Nonempty elements of a chain have a least upper bound. The missing
    # context case for [] cannot be inferred this way.
    for length in range(5):
        for elements in product(range(4), repeat=length):
            join = None
            for t in elements:
                if join is None or t > join:
                    join = t
            upper = [u for u in range(4) if all(x <= u for x in elements)]
            equal("array synthesis", join, min(upper) if length else None)

    step = z.Int("step")
    typed = z.And(assignable, generic, steps64)
    zero_diag = z.And(steps64, const, step == 0)
    reject(
        "zero range diagnostic lost",
        z.And(typed, z.Not(zero_diag)),
        typed,
        lambda accepted: z.Implies(z.And(accepted, const), step != 0),
    )
    prove("step checked independently", z.Not(typed), z.Not(steps64))
    # Domain of endpoint hints: None absent, 0 ideal literal, 8/64 typed variables.
    for start, stop, target in product((None, 0, 8, 64), (None, 0, 8, 64), (None, 8, 64)):
        pick = start if start is not None and (start != 0 or stop == 0) else stop
        elem = target or pick or 64
        ok = all(x in (None, 0, elem) for x in (start, stop))
        explicit = {x for x in (start, stop, target) if x}
        equal(
            "range hints",
            elem if ok else None,
            (next(iter(explicit), 64) if len(explicit) <= 1 else None),
        )
    # One child pass checks each expected type, then commits the aggregate
    # type only on success. The oracle instead compares the whole result shape.
    for size in range(5):
        for elems in product((0, 8, 64), repeat=size):
            for kind in ("tuple", "array", "varray"):
                for dim in range(5) if kind != "array" else [None]:
                    params = (8, 64, 8, 64)[:dim] if kind == "tuple" else (8,) * size
                    matches = dim is None or size == dim
                    for e, t in zip(elems, params):
                        if e and e != t:
                            matches = False
                            break
                    actual = params if matches else None
                    solved = tuple(e or t for e, t in zip(elems, params))
                    expected = (
                        solved
                        if len(solved) == size and solved == params and (kind != "varray" or dim == size)
                        else None
                    )
                    equal("aggregate context", actual, expected, kind, dim, elems)
            # Synthesis defaults ideal children before forming the tuple. Applying
            # the synthesized shape as context must accept every original child.
            raw = tuple(x or 64 for x in elems)
            require(all(t in (8, 64) and x in (0, t) for x, t in zip(elems, raw)), elems)
        for markers in product(B, repeat=size):
            for arity in range(5):
                needs = False
                for j in range(min(size, arity)):
                    if markers[j]:
                        needs = True
                equal("tuple auto-box", needs, any(markers[:arity]))
                array_box = arity == 1 and any(markers)
                equal("array auto-box", array_box, arity == 1 and True in markers)
    for what, unsafe in product(
        ("literal", "ref", "array", "tuple", "subscript", "range", "block", "call"), B
    ):
        clean = what in {"literal", "ref", "array", "tuple", "subscript", "range"} or (
            what == "block" and unsafe
        )
        equal("default line cleanup", clean, what != "call" and (what != "block" or unsafe))
    # Repeated option peeling decreases the target depth without changing its leaf.
    for depth, got, leaf in product(range(7), range(7), B):
        remaining = depth
        while remaining and remaining != got:
            remaining -= 1
        equal("option equality path", leaf and remaining == got, leaf and depth >= got)

    def next_chain(s):
        flags, write, pos, result = s
        if result is not None:
            return
        if pos == len(flags):
            yield flags, write, pos, "write" if write else "Some"
        elif flags[pos]:
            yield flags, write, pos + 1, None
        else:
            yield flags, write, pos + 1, "unit" if write else "None"

    def chain_inv(s):
        path, write, pos, result = s
        if result is None:
            return all(path[:pos])
        ok = all(path)
        visits = len(path) if ok else path.index(False) + 1
        expected = (("None", "Some"), ("unit", "write"))[write][ok]
        return result == expected and pos == visits

    explore(
        "optional chain",
        [(p, w, 0, None) for length in range(1, 7) for p in product(B, repeat=length) for w in B],
        next_chain,
        chain_inv,
        lambda s: 0 if s[-1] else len(s[0]) + 1 - s[2],
        lambda s: s[-1] is not None,
    )


def lookup():
    # Relation is the minimum access rank admitted by package visibility.
    decl, imp, rel = z.Ints("declaration import_rank relation")
    bounds = [z.And(v >= 0, v <= 3) for v in (decl, imp, rel)]
    visible = z.Or(decl == 3, rel == 0, z.And(decl == 2, rel != 3), z.And(decl == 1, rel == 1))
    imported = z.And(visible, imp <= decl)
    prove("package threshold", imported == z.And(decl >= rel, decl >= imp), *bounds)
    reject(
        "public re-export of internal",
        imported,
        visible,
        lambda ok: z.Implies(ok, decl >= imp),
        *bounds,
        imp == 3,
        decl == 1,
    )
    owner, derived, extension = z.Bools("owner derived extension_visible")
    member = z.And(
        z.Or(rel == 0, extension),
        z.If(decl == 0, owner, z.Or(visible, z.And(decl == 2, z.Or(owner, derived)))),
    )
    reject(
        "private member inherited",
        member,
        z.Or(member, derived),
        lambda ok: z.Implies(z.And(ok, decl == 0), owner),
        *bounds,
    )
    prove("foreign extension gate", z.Not(member), *bounds, rel > 0, z.Not(extension))
    prove("protected through subclass", member, *bounds, decl == 2, derived, extension)
    # Two bindings of one name and a mismatched alias. The index is first-wins.
    decls = (("x", 1), ("x", 2), ("y", 3))
    for mask in range(8):
        ordered = [d for i, d in enumerate(decls) if mask >> i & 1]
        index = {}
        for key in ("alias", "full"):
            for n, d in ordered:
                index.setdefault((key, n), d)
        for key, name in product(("alias", "full", "absent"), ("x", "y", "z")):
            for resolved in ([], [("y", 9), ("x", 8)], [("z", 7)]):
                hit = next((d for n, d in resolved if n == name), index.get((key, name)))
                choices = resolved + (ordered if key != "absent" else [])
                equal("package priority", hit, dict(reversed(choices)).get(name))
    for candidates in product(("good", "broken", "property"), repeat=4):
        filtered = list(candidates)
        if "good" in candidates:
            filtered = [x for x in filtered if x != "broken"]
        equal(
            "broken suppression",
            Counter(filtered),
            Counter(x for x in candidates if x != "broken" or not candidates.count("good")),
        )
        # Heterogeneous exposed targets collect unique declarations for diagnostics.
        hits = [x for x in candidates if x != "broken"]
        mixed = len(set(hits)) > 1
        notes = []
        if "property" in hits and "good" in hits:
            for h in hits:
                if h not in notes:
                    notes.append(h)
        equal("mixed upper bounds", len(notes), len(set(hits)) if mixed else 0)
    for exposed, base, owner_id in product(B, range(3), range(3)):
        used = set()
        parents = set()
        ty = owner_id if exposed else base
        parents.add(ty)
        used.add(ty)
        equal("qualified usage", (parents, used), ({ty}, {owner_id if exposed else base}))

    for statics, request in product(product(B, repeat=5), B):
        targets = list(enumerate(statics))
        i = 0
        while i < len(targets):
            if request != targets[i][1]:
                targets.pop(i)
            else:
                i += 1
        equal(
            "upper bound receiver kind",
            [i for i, _ in targets],
            [j for j, flag in enumerate(statics) if flag == request],
        )

    # A reference chain has a lexical root and possibly a different resolved use.
    def root(node):
        return node[1] if node[0] == "ref" else root(node[1])

    for ops in product(("member", "call", "optional", "subscript"), repeat=4):
        tree = ("ref", "x", 0)
        for idx, op in enumerate(ops, 1):
            tree = (op, tree, idx)
        target = tree[2] if tree[0] in ("ref", "member", "call") else None
        equal(
            "root and direct use",
            (root(tree), target),
            ("x", 4 if ops[-1] in ("member", "call") else None),
        )
    # Append candidates encode (unary, same type, compatible mode, local receiver).
    choices = list(product(B, repeat=4))
    for pair in product(choices, repeat=2):
        hit = next(
            (
                i
                for i, (one, same, mode, local) in enumerate(pair)
                if one and same and mode and not local
            ),
            None,
        )
        ideal = (True, True, True, False)
        equal("append overload", hit, pair.index(ideal) if ideal in pair else None)


def exports():
    intr, foreign, cabi, owner, outer = z.Bools("intrinsic foreign C_abi owner_exported outer_exported")
    export = z.And(owner, outer)
    inline = z.Or(intr, z.And(z.Not(foreign), z.Not(cabi), export))
    reject(
        "inline leaks private owner",
        inline,
        z.Or(intr, z.And(outer, z.Not(foreign), z.Not(cabi))),
        lambda ok: z.Implies(z.And(ok, z.Not(intr)), owner),
    )
    getter, setter, mutable = z.Bools("getter_ok setter_ok mutable")
    reject(
        "unexportable setter",
        z.And(getter, z.Or(z.Not(mutable), setter)),
        getter,
        lambda ok: z.Implies(z.And(ok, mutable), setter),
    )
    # Linkage updates are a finite closure on the star function -> owner, property, defaults.
    for global_, outer_kind, prop, defaults in product(B, ("none", "function", "type"), B, range(4)):
        graph = {"function": set(range(defaults)) | ({"property"} if prop else set())}
        if outer_kind == "type":
            graph["function"].add("type")
        external = set()
        if outer_kind == "type":
            external.add("type")
        if outer_kind != "function" and (outer_kind != "none" or global_):
            external.add("function")
            if prop:
                external.add("property")
            external.update(range(defaults))
        expected = {"function"} if (outer_kind == "type" or global_ and outer_kind == "none") else set()
        for item in list(expected):
            expected |= graph[item]
        equal("external linkage", external, expected)
    for level, sub, implicit, multi, position, alias in product((None, 0, 1, 2, 3), B, B, B, B, B):
        modifier = level or 0
        check = not (implicit or multi or not position or modifier >= 2 or modifier == 1 and sub)
        expected = (
            (level in (None, 0) or (level == 1 and not sub)) and position and not implicit and not multi
        )
        name = "alias" if alias else "original"
        equal(
            "unused import eligibility",
            [name] if check else [],
            [["original", "alias"][alias]] if expected else [],
        )

    # Exported types enqueue arguments, parameter and result types, or bounds.
    # Graphs include cycles and self edges. The reference uses Warshall closure.
    def edges(graph, v):
        return (graph >> (3 * v)) & 7

    def closure(graph):
        rows = [edges(graph, v) | (1 << v) for v in range(3)]
        for k in range(3):
            for i in range(3):
                if rows[i] >> k & 1:
                    rows[i] |= rows[k]
        return rows[0]

    def schedule(s):
        graph, processed, queued = s
        if queued:
            bit = queued & -queued
            reached = queued | processed
            new = edges(graph, bit.bit_length() - 1) & ~reached
            yield graph, processed | bit, (queued ^ bit) | new

    def closed(s):
        graph, processed, queued = s
        reachable = closure(graph)
        discovered = processed | queued
        return (
            not (processed & queued)
            and not (discovered & ~reachable)
            and all(not (edges(graph, j) & ~discovered) for j in range(3) if processed >> j & 1)
            and (queued != 0 or processed == reachable)
        )

    explore(
        "exported type closure",
        [(g, 0, 1) for g in range(512)],
        schedule,
        closed,
        lambda s: 3 - s[1].bit_count(),
        lambda s: s[2] == 0,
    )

    # A change to an instance member cannot by itself invalidate a static initializer.
    for changed in product(B, repeat=6):
        # instance field, constructor, static field, static initializer, enum case, class
        dirty = {j for j, v in enumerate(changed) if v}
        marked = set()
        if dirty & {0, 1, 5}:
            marked.update([0, 1])
        if dirty & {2, 3}:
            marked.update([2, 3])
        equal(
            "constructor dependencies",
            marked,
            {i for i in range(4) if any(changed[j] for j in ((0, 1, 5) if i < 2 else (2, 3)))},
        )
    for args, ret in product(
        ((), ("Array<String>",), ("Array<Int8>",), ("Array<String>",) * 2), ("Int64", "Unit", "Bool")
    ):
        bad = len(args) > 1 or any(t != "Array<String>" for t in args)
        equal(
            "entry signature",
            not bad and ret != "Bool",
            args in ((), ("Array<String>",)) and ret in ("Unit", "Int64"),
        )


def inheritance():
    # A prefix summary is sufficient to check parent order. I = interface,
    # C = open class, F = final class, X = non-classlike, S = imported sealed interface.
    def advance(s):
        kind, path, pc, seen, ok = s
        if pc == len(path):
            return
        t = path[pc]
        if t in "CF":
            ok &= kind == "class" and not seen and pc == 0 and t == "C"
            seen = True
        elif t != "I":
            ok = False
        yield kind, path, pc + 1, seen, ok

    def prefix(s):
        kind, path, pc, seen, ok = s
        pat = "C?I*" if kind == "class" else "I*"
        return seen == any(t in "CF" for t in path[:pc]) and ok == bool(re.fullmatch(pat, path[:pc]))

    explore(
        "parent lists",
        [
            (kind, "".join(p), 0, False, True)
            for kind in ("class", "interface", "struct", "enum")
            for p in product("ICFXS", repeat=4)
        ],
        advance,
        prefix,
        lambda s: 4 - s[2],
        lambda s: s[2] == 4,
    )

    # C structs reject type parameters and even otherwise legal interface lists.
    generic, implements, c_layout = z.Bools("generic implements c_layout")
    constrained = z.Not(z.And(c_layout, z.Or(generic, implements)))
    reject(
        "C struct implements interface",
        constrained,
        z.Not(z.And(c_layout, generic)),
        lambda ok: z.Implies(z.And(ok, c_layout), z.Not(implements)),
    )
    for members in product(("function", "readonly", "mutable"), repeat=4):
        diagnostics = [idx for idx, m in enumerate(members) if m == "mutable"]
        equal("enum mut property", len(diagnostics), members.count("mutable"))
    p, c, extra = z.Ints("parent_access child_access other_access")
    limits = [z.And(q >= 0, q <= 3) for q in (p, c, extra)]
    weak = z.Or(z.And(p == 3, c != 3), z.And(p == 2, c < 2), z.And(p == 1, c == 0))
    prove("visibility diagnostic", weak == (c < p), *limits)
    prove("visibility transitive", c >= extra, *limits, z.Not(weak), p >= extra)
    inherited, child, other = z.BitVecs("base_ret child_ret other_ret", 8)

    def sub(x, y):
        return x & ~y == 0

    virtual, signature, modes, labels = z.Bools("virtual same_inputs modes labels")
    same = z.And(virtual, signature, modes, labels)
    covariant = z.And(sub(child, inherited), sub(child, other))
    ok = z.And(same, z.Not(weak), covariant)
    reject(
        "weaker override",
        ok,
        z.And(same, covariant),
        lambda accepted: z.Implies(accepted, c >= p),
        *limits,
    )
    reject(
        "inconsistent second interface",
        ok,
        z.And(same, z.Not(weak), sub(child, inherited)),
        lambda accepted: z.Implies(accepted, sub(child, inherited & other)),
        *limits,
        child != 0,
    )
    reject(
        "renamed named parameter",
        ok,
        z.And(virtual, signature, modes, z.Not(weak), covariant),
        lambda accepted: z.Implies(accepted, labels),
        *limits,
    )
    prove("joint return bound", covariant == sub(child, inherited & other))
    # Sets of (declaration, instantiated type) pairs. Erase only covered instances.
    universe = list(product(range(2), range(3)))
    for mask, override, virt in product(range(64), range(3), B):
        existing = {pair for j, pair in enumerate(universe) if mask >> j & 1}
        buckets = {d: {ty for key, ty in existing if d == key} for d in (0, 1)}
        for d in list(buckets):
            for ty in list(buckets[d]):
                if virt and d == 0 and override <= ty:
                    buckets[d].remove(ty)
            if not buckets[d]:
                del buckets[d]
        equal(
            "override removal",
            {(d, t) for d in buckets for t in buckets[d]},
            existing - ({(0, t) for t in range(override, 3)} if virt else set()),
        )
    for mapping in product(range(3), repeat=3):
        for mask in range(8):
            original = {i for i in range(3) if mask >> i & 1}
            replaced = {mapping[x] for x in original}
            equal(
                "simultaneous bound substitution",
                replaced,
                {i for i in range(3) if any(mapping[x] == i for x in original)},
            )
    for imported, funcprop, a, b, same_owner in product(B, repeat=5):
        test = not imported and funcprop and a and b and not same_owner
        equal(
            "foreign name gate",
            test,
            (imported, funcprop, a, b, same_owner) == (False, True, True, True, False),
        )


def platform():
    # Specific implementations shadow only their own common declaration.
    for seq in product(("common", "specific", "unrelated"), repeat=4):
        remaining = list(seq)
        i = 0
        while i < len(remaining):
            if remaining[i] == "common" and "specific" in remaining:
                remaining.pop(i)
            else:
                i += 1
        equal("platform shadow", remaining, [x for x in seq if x != "common" or "specific" not in seq])
    params = list(product(B, ("x", "y"), B))
    for (a, x, m), (b, y, n) in product(params, repeat=2):
        match = a == b and (not a or x == y) and m == n
        equal("named/member parameters", match, (x if a else None, m) == (y if b else None, n))
    # The matching bitmap must consume duplicate literal annotations at most once.
    annotations = (("A", "x", "int", "1"), ("A", "x", "str", "1"), ("A", "y", "int", "1"))
    lists = [s for length in range(4) for s in product(annotations, repeat=length)]
    for source, target in product(lists, repeat=2):
        used = set()
        for ann in source:
            for j, item in enumerate(target):
                if j not in used and item == ann:
                    used.add(j)
                    break
        equal("annotation multiplicity", len(used), sum((Counter(source) & Counter(target)).values()))
    for triples in product(("0", "1", "01", "99", "100", "", "-1", "a"), repeat=3):
        valid = all(
            s.isascii() and s.isdigit() and str(int(s)) == s and int(j == 0) <= int(s) <= 99
            for j, s in enumerate(triples)
        )
        equal(
            "availability version",
            valid,
            bool(re.fullmatch(r"[1-9][0-9]?(?:\.(?:0|[1-9][0-9]?)){2}", ".".join(triples))),
        )
    x, y, t, a, b, c = z.Ints("major minor patch target_major target_minor target_patch")
    order = z.Or(x < a, z.And(x == a, z.Or(y < b, z.And(y == b, t < c))))
    pre = [z.And(u >= 0, u <= 99) for u in (x, y, t, a, b, c)]
    prove("API level encoding", order == (x * 10**6 + y * 1000 + t < a * 10**6 + b * 1000 + c), *pre)
    scope, global_, need = z.Ints("scope global required")
    allow = z.If(scope != 0, scope, global_) >= need
    reject(
        "missing availability fallback",
        allow,
        scope >= need,
        lambda ok: z.Implies(z.And(scope == 0, global_ >= need), ok),
        need > 0,
    )
    # JSON strings consumed by the availability plugin. Track quote escaping by parity.
    for s in product("\\a", repeat=8):
        escaped = False
        for ch in s:
            escaped = not escaped if ch == "\\" else False
        count = 0
        for ch in reversed(s):
            if ch != "\\":
                break
            count += 1
        equal("JSON delimiter", not escaped, count % 2 == 0)


def arkts():
    experimental, target, ohos, imported = z.Bools("experimental option ohos imported")
    enabled = z.And(experimental, target, ohos, z.Not(imported))
    write_only, wrapper, mutable, read_modify, generated = z.Bools(
        "write_only wrapper mutable rmw generated"
    )
    base = z.And(enabled, write_only, wrapper, mutable, z.Not(generated))
    # Ordinary left-value suppression is bypassed on the compound read.
    diagnostic = z.And(base, read_modify)
    suppressed = z.And(diagnostic, z.Not(read_modify))
    reject(
        "write-only compound read",
        diagnostic,
        suppressed,
        lambda diag: z.Implies(z.And(base, read_modify), diag),
    )
    prove("plain store permitted by read check", z.Not(diagnostic), z.Not(read_modify))
    prop, annotated = z.Bools("property arkts_classlike")
    placement = z.And(prop, annotated, mutable)
    reject(
        "write-only immutable property",
        placement,
        z.And(prop, annotated),
        lambda ok: z.Implies(ok, mutable),
    )
    for generic, sealed, js, foreign, prepared, shape_ok in product(B, repeat=6):
        selected = foreign and not prepared and not generic
        ready = selected and not sealed and shape_ok and js
        # Valid source options, module and accessor assumed.
        outputs = ["accessor", "impl"] if ready else []
        equal(
            "interface preparation",
            len(outputs),
            2 if (not any((generic, sealed, prepared)) and all((js, foreign, shape_ok))) else 0,
        )
    # Class reference storage is introduced once, at the wrapper root.
    for length in range(1, 7):
        fields, ctors = [], []
        for j in range(length):
            parent = j != 0
            if not parent:
                fields.append(j)
            for thunk in B:
                ctors.append((j, thunk, "super" if parent else "init"))
            require(parent or j in fields, "orphan wrapper")
        for thunk in B:
            actions = [action for j, t, action in reversed(ctors) if t == thunk]
            equal("reference constructors", actions, ["super"] * (length - 1) + ["init"])
        equal("wrapper field", fields, [0])
    for parents in product(("prepared", "broken", "native"), repeat=3):
        ok = True
        for p in parents:
            if p != "prepared":
                ok = False
                break
        equal("foreign parents", ok, set(parents) == {"prepared"})
    # A generated pair is recognized by location, wrapper target, name and back-reference.
    for public, foreign, wrapped, lowered, broken, imported, available in product(B, repeat=7):

        def prepare(roots):
            entry = not (foreign or wrapped or lowered or imported)
            if not (entry and public and not broken and available):
                return roots
            pair = (("entry_0", 7, "f"), ("registration_0", 7, "f", "entry_0"))
            if all(item in roots for item in pair):
                return roots
            return roots + pair

        once = prepare(())
        equal("entry idempotence", prepare(once), once)
        equal(
            "entry pair",
            len(once),
            2 * int(public and available and not any((broken, wrapped, lowered, foreign, imported))),
        )
    for alias, existing, other_pkg, resolves in product(B, repeat=4):
        present = existing and (alias or not other_pkg)

        def inject(bound):
            return bound + int(resolves and not bound)

        equal("support imports", inject(inject(int(present))), int(present or resolves))
    # Two nested wrappers restore their caller even when the inner call throws.
    prev, ctx, inner = z.Ints("previous current inner")
    throws = z.Bool("throws")

    def exit_wrapper(stack, current, omit_finally=False):
        saved, *rest = stack
        return rest, z.If(z.And(throws, omit_finally), current, saved)

    outer_stack = [prev]
    rest, after_inner = exit_wrapper([ctx] + outer_stack, inner)
    _, after_outer = exit_wrapper(rest, after_inner)
    _, mutant = exit_wrapper(rest, after_inner, True)
    prove("nested context restoration", after_inner == ctx)
    reject("context leaked on throw", after_outer, mutant, lambda end: end == prev, ctx != prev)


def java():
    # Read stage order from the anchored dispatcher. Simulate precheck queue flushes.
    path = "NativeFFI/Java/BeforeTypeCheck/"
    stages = re.findall(r"Process\(ctx, (\w+)\(\)\)", sources[path + "JavaInteropManager"])
    equal(
        "java precheck",
        stages,
        [
            "GenerateJavaMirrorReferenceWrapperClass",
            "GenerateJavaImplRegistryCompanion",
            "RewriteJavaMirrorFields",
            "GenerateJavaMirrorInterfaceDefaultMethodStub",
        ],
    )
    require("jim.Process(pkg)" in sources[path + "PreTypeCheck"], "precheck dispatch")
    vis = re.findall(r"from.TestAttr\(Attribute\.(\w+)\)", section(path + "Utils", 12, 23))
    equal("visibility cloning", vis, ["PUBLIC", "INTERNAL", "PROTECTED", "PRIVATE"])
    for kind, access in product(("interface", "abstract", "class", "impl"), vis):
        mirror = kind != "impl"
        children, declmap, actions = [], {}, []
        for stage in stages:
            pending = []
            if stage == stages[0] and mirror and kind in ("interface", "abstract"):
                parents = (["JObject"] if kind == "interface" else []) + ["T"]
                pending.append(("T$impl", access, parents))
            if stage == stages[1] and not mirror:
                pending.append(("T$reg", access, []))
            if stage == stages[2] and mirror and kind != "interface":
                actions.append("fields")
            if stage == stages[3] and kind == "interface":
                actions.append("defaults")
            for decl in pending:
                declmap[decl[0]] = decl
                children.append(decl)
            pending.clear()
            equal("java flush", list(declmap.values()), children)
        equal("mirror generation", len(children), int(kind != "class"))
        if children:
            equal("companion visibility", children[0][1], access)
            equal(
                "wrapper parents",
                children[0][2],
                {"interface": ["JObject", "T"], "abstract": ["T"], "impl": []}[kind],
            )
        equal("java stages", actions, {"interface": ["defaults"], "impl": []}.get(kind, ["fields"]))
    interface, static, method, mirror = z.Bools("interface static method mirror")
    legal = z.And(mirror, interface, method, z.Not(static))
    reject(
        "static Java default",
        legal,
        z.And(mirror, interface, method),
        lambda ok: z.Implies(ok, z.Not(static)),
    )
    for default, static, abstract, getter, synthetic in product(B, repeat=5):
        # Mirror interface. Invalid static+default combinations diagnosed separately.
        if default and static:
            continue
        attrs = {"abstract"} if abstract else set()
        if default:
            attrs.discard("abstract")
            attrs.update(["default", "throwing_stub"])
        clone = synthetic and "abstract" in attrs and not getter
        populate = not getter and (static or default)
        equal("foreign abstract stub", clone, all((synthetic, abstract, not getter, not default)))
        if default and not getter:
            require(populate and "abstract" not in attrs, "default left abstract")
    for cls, broken, mutable in product(("JArray", "JObject", "JString", "Other", "Interface"), B, B):
        generated = set()
        if not broken:
            if cls == "Interface":
                generated.add("abstractRef")
            else:
                generated.update(("wrappingCtor", "finalizer"))
                if cls == "JObject":
                    generated.update(("publicRefField", "refGetter"))
                if cls == "JArray":
                    generated.update(("get", "set"))
                if cls == "JString":
                    generated.add("stringCtor")
            generated.add("propGet")
            if mutable:
                generated.add("propSet")
        equal("Java property", "propSet" in generated, not broken and mutable)
        equal("Java reference field", "publicRefField" in generated, not broken and cls == "JObject")
        equal(
            "Java special members",
            len(generated),
            0
            if broken
            else 1
            + int(mutable)
            + {"Interface": 1, "JArray": 4, "JObject": 4, "JString": 3, "Other": 2}[cls],
        )


def foreign_types():
    for generated, signature in product(B, ((), ("Int32",), ("Int32", "String"), ("Int32", "Struct"))):
        is_size = signature == ("Int32",)
        is_jni = generated and signature == ("Int32", "String")
        equal("JArray constructors", is_size and is_jni, False)
        equal("JNI argument", is_jni, generated and len(signature) == 2 and signature[-1] == "String")
    for argc, ty, jni, wrapped in product(
        range(4), ("primitive", "class", "option", "string", "struct"), B, B
    ):
        path = None
        if argc in (1, 2) and ty != "struct":
            access = "get" if argc == 1 else "set"
            if jni:
                if wrapped:
                    path = ("primitive" if ty == "primitive" else "object", access)
            elif ty != "primitive":
                path = ("fallback", access)
        equal(
            "array replacement",
            path is not None,
            0 < argc < 3 and ty != "struct" and (wrapped if jni else ty != "primitive"),
        )
        if path:
            equal("JArray value argument", path[1] == "set", argc == 2)

    obj, cast, mirror, impl = z.Bools("source_classlike target_classlike mirror impl")
    java_target = z.And(cast, z.Or(mirror, impl))
    reject(
        "cast without classlike source",
        z.And(obj, java_target),
        java_target,
        lambda lowered: z.Implies(lowered, obj),
    )
    for scope, some in product(B, repeat=2):
        cause = "cause" if some else None
        thrown = (cause or "ex") if scope else "ex"
        equal("exclusive exception", thrown, "cause" if scope and some else "ex")

    # Check that the type argument and instantiated call receive the same type expression.
    text = sources["NativeFFI/ZeroValue"]
    arg = re.search(r"ref.instTys.add\((\w+)\)", text)[1]
    result = re.search(r"call.SetTy\((\w+)\)", text)[1]
    equal("zeroValue instantiation", (arg, result), ("ty", "ty"))
    require("call.resolvedFunction = Some(decl)" in text, "intrinsic target")


def caches():
    # Separate namespaces for classes, field IDs and method IDs, two keys each.
    # A flush transfers ownership to the file. A hit must never enqueue a second copy.
    def step(s):
        todo, cache, queue, published = s
        if not todo:
            if queue:
                yield (), cache, (), published + queue
            return
        item, tail = todo[0], todo[1:]
        if item is None:
            yield tail, cache, (), published + queue
        elif item in cache:
            yield tail, cache, queue, published
        else:
            yield tail, cache + (item,), queue + (item,), published

    def valid(s):
        todo, cache, queue, published = s
        return len(set(cache)) == len(cache) and published + queue == cache

    items = list(product(("class", "field", "method"), range(2))) + [None]
    explore(
        "declaration publication",
        [(ops, (), (), ()) for ops in product(items, repeat=4)],
        step,
        valid,
        lambda s: 2 * len(s[0]) + bool(s[2]),
        lambda s: not s[0] and not s[2],
    )
    for path in ("JClassCache", "JFieldIdCache", "JMethodIdCache"):
        body = section("NativeFFI/Java/" + path, 42, 62)
        attrs = re.findall(r"EnableAttr\(Attribute\.(\w+)\)", body)
        equal("cache linkage", set(attrs), {"INTERNAL", "GLOBAL", "INITIALIZED", "NO_REFLECT_INFO"})
        require(body.index("return found") < body.index("cache[") < body.index("AddGeneratedDecl"), path)
    clear = section("NativeFFI/ObjC/DeclarationCache", 11, 14)
    equal(
        "ObjC clear",
        set(re.findall(r"(\w+)\.clear\(\)", clear)),
        {"cachedSelectorDecls", "cachedClassDecls"},
    )
    hits, q = z.Ints("hits pending")
    reject(
        "duplicate cache publication",
        z.If(hits > 0, q, q + 1),
        q + 1,
        lambda count: z.Implies(hits > 0, count == q),
        q >= 0,
        hits >= 0,
    )


def objc():
    # Use returns a new ordered chain. An earlier diagnostic must survive later success.
    for abstract, mirror, init, explicit, same in product(B, repeat=5):
        errors = []
        check_class = (lambda: abstract,)
        chain = check_class + (lambda: mirror and init and explicit and not same,)
        for i, test in enumerate(chain):
            if test():
                errors.append(i)
        equal(
            "ObjC handler chain",
            (len(check_class), errors),
            (1, [0] * abstract + [1] * int(all((mirror, init, explicit, not same)))),
        )
    for parents in product(("broken", "good", "native"), repeat=5):
        found = False
        for parent in parents:
            if parent == "native":
                break
            if parent == "broken":
                found = True
                break
        equal("ObjC inheritance", found, "broken" in parents[: (parents + ("native",)).index("native")])
    block = section("NativeFFI/ObjC/MoveImplMembersToRegCompanion", 40, 45)
    remove = set(re.findall(r"DisableAttr\(Attribute\.(\w+)", block))
    add = set(re.findall(r"EnableAttr\(Attribute\.(\w+)", block))
    for level in ("PRIVATE", "PUBLIC", "PROTECTED", "INTERNAL"):
        equal("companion access", ({level} - remove) | add, {"PROTECTED"})

    member, ref, this, super_, resolved, cls = z.Bools("member ref this super resolved class")
    another = z.And(
        member, z.Or(z.Not(ref), z.And(z.Not(this), z.Not(super_), z.Or(z.Not(resolved), z.Not(cls))))
    )
    reject(
        "self requalified as other",
        another,
        z.And(member, z.Not(cls)),
        lambda other: z.Implies(other, z.Not(z.And(ref, z.Or(this, super_)))),
    )

    for base in ("bare", "this", "super", "class", "unresolved", "other", "call"):
        other = base != "bare" and base not in ("this", "super", "class")
        equal("qualified receiver", other, base in ("unresolved", "other", "call"))
    for rw in B:
        accessors = {}
        for getter in B:
            if getter or rw:
                accessors["get" if getter else "set"] = ("owner", "property", getter)
        text = "readwrite" if rw else "readonly"
        text += ", getter=x"
        if rw:
            text += ", setter=setX:"
        equal(
            "ObjC property",
            ("setter=" in text, "getter=" in text),
            ("set" in accessors, "get" in accessors),
        )


def wasm():
    def parse(t):
        for head in ("Option", "Array", "CPointer"):
            if t.startswith(head + "<") and t.endswith(">"):
                return head, parse(t[len(head) + 1 : -1])
        return t

    for parts in product(("Option", "Array", "CPointer"), repeat=4):
        t = shape = "Int8"
        for p in parts:
            t, shape = p + "<" + t + ">", (p, shape)
        equal("Wasm type nesting", parse(t), shape)
    prop, get, set_, async_, static, local, generic, unit = z.Bools(
        "property getter setter async_ static local generic unit"
    )
    argc = z.Int("arity")
    access = z.Or(prop, get, set_)
    shape = z.And(
        access,
        z.Not(async_),
        z.Not(z.And(get, set_)),
        z.Not(z.And(prop, z.Or(get, set_))),
        z.Implies(get, argc == 0),
        z.Implies(set_, argc == 1),
        argc <= 1,
    )
    valid = z.And(shape, z.Not(static), z.Not(local), z.Not(generic))
    typed = z.And(valid, unit == (argc != 0))
    reject(
        "setter returns a value", typed, valid, lambda ok: z.Implies(z.And(ok, set_), unit), argc >= 0
    )
    reject("static imported property", valid, shape, lambda ok: z.Implies(ok, z.Not(static)), argc >= 0)
    prove(
        "accessors disjoint",
        z.Implies(typed, z.Xor(z.And(unit, argc == 1), z.And(z.Not(unit), argc == 0))),
        argc >= 0,
    )
    for mutable, p, g, s, asynchronous in product(B, repeat=5):
        ok = not (p or g or s) or (not asynchronous and (not g and not s if p else g and s == mutable))
        expected = {(False, False, False)}
        if not asynchronous:
            expected.update([(True, False, False), (False, True, mutable)])
        equal("JS variable access", ok, (p, g, s) in expected)
    for mutable, visible in product(B, repeat=2):
        global_accessors = [((), "T")]
        if mutable:
            global_accessors.append((("T",), "Unit"))
        bridges = [(("self",), "T")] if visible else []
        if mutable and visible:
            bridges.append((("self", "T"), "Unit"))
        equal(
            "JS accessor types",
            [(args[1:], ret) for args, ret in bridges],
            global_accessors if visible else [],
        )
    for ctor_count, params, method, prop_ in product(range(3), (("x", "y"), ("y", "x"), ("x",)), B, B):
        fields = ("x", "y")
        boxed = method or prop_ or ctor_count != 1 or len(params) != len(fields)
        if not boxed:
            boxed = any(a != b for a, b in zip(fields, params))
        equal(
            "struct receiver",
            not boxed,
            (ctor_count, params, method, prop_) == (1, fields, False, False),
        )
    for export, bridge, arity, future in product(B, B, range(3), B):
        observers = []
        if (export or bridge) and future and arity == 1:
            observers.extend([("ready", "Bool"), ("get", "T")])
        equal("JS observers", len(observers), 2 * int(future and arity == 1 and any((export, bridge))))


def effects():
    # A single promoted Command<R> supplies the result and the resume target.
    count = z.Int("promotions")
    cls, valid, checked, old = z.Bools("class_type valid checked already_lowered")
    inferred = z.And(valid, count == 1, cls)
    add = z.And(inferred, z.Not(old), checked)
    reject(
        "ambiguous command",
        add,
        z.And(valid, cls, count > 0, z.Not(old), checked),
        lambda emit: z.Implies(emit, count == 1),
        count >= 0,
    )
    prove("one-shot perform", z.Not(z.And(add, z.Or(old, z.Not(checked)))))
    for handler, kind, unit, match, exc, err in product(B, ("throw", "with", "empty"), B, B, B, B):
        result = "Nothing" if handler else "invalid"
        if (
            kind == "throw"
            and not (exc or err)
            or kind == "with"
            and not match
            or kind == "empty"
            and not unit
        ):
            result = "invalid"
        lowered = ("throwing" if kind == "throw" else "result") if result == "Nothing" else None
        equal(
            "resume eligibility",
            lowered is not None,
            handler and {"throw": exc or err, "with": match, "empty": unit}[kind],
        )
    # Quote serialization uses little-endian fields of two different widths.
    for w in (16, 32):
        bits = z.BitVec("token", w)
        octets = [z.Extract(7, 0, z.LShR(bits, 8 * i)) for i in range(w // 8)]
        prove(f"quote bytes {w}", z.Concat(*reversed(octets)) == bits)
    for tokens in product((b"", b"abc", b"xy"), repeat=3):
        stream = len(tokens).to_bytes(4, "little")
        for i, value in enumerate(tokens):
            stream += i.to_bytes(2, "little") + len(value).to_bytes(4, "little") + value + bytes(14)
        equal("quote length", len(stream), 4 + 20 * len(tokens) + sum(map(len, tokens)))
    for self_, imp, desugar, syn, sub, check in product(B, repeat=6):
        missing = not self_ and not imp
        typed = desugar and syn and sub and check
        equal(
            "quote import and target",
            typed and not missing,
            all((self_ or imp, desugar, syn, sub, check)),
        )


def workers():
    # The small tail exception can exceed the nominal budget. Prove accounting,
    # progress and unique claims without assuming a hard cap.
    budget, small = 4, 1

    def transitions(s):
        sizes, left, right, live, done, cost = s
        if left <= right:
            index = None
            if not cost or sizes[left] <= budget - cost:
                index = left
            elif sizes[right] <= budget - cost or sizes[right] <= small:
                index = right
            if index is not None:
                yield (
                    sizes,
                    left + (index == left),
                    right - (index != left),
                    live | {index},
                    done,
                    cost + sizes[index],
                )
        for j in live:
            yield sizes, left, right, live - {j}, done | {j}, cost - sizes[j]

    def inv(s):
        sizes, left, right, live, done, cost = s
        todo = set(range(left, right + 1))
        return (
            live | done | todo == set(range(len(sizes)))
            and len(live) + len(done) + len(todo) == len(sizes)
            and cost == sum(sizes[j] for j in live)
        )

    explore(
        "body scheduling",
        [(sizes, 0, 3, frozenset(), frozenset(), 0) for sizes in product((1, 2, 4, 6), repeat=4)],
        transitions,
        inv,
        lambda s: 2 * (s[2] - s[1] + 1) + len(s[3]),
        lambda s: len(s[4]) == len(s[0]),
    )
    cost, n = z.Ints("in_flight released")
    reject("release counted twice", cost - n, cost - 2 * n, lambda after: after >= 0, cost >= n, n > 0)


MODELS = (
    operators,
    assignment,
    inference,
    aggregates,
    lookup,
    exports,
    inheritance,
    platform,
    arkts,
    java,
    foreign_types,
    caches,
    objc,
    wasm,
    effects,
    workers,
)

# Pinned observations. Each snippet is a separate compilation unit, even for expected errors.
CASES = {
    "empty_fixed": ("func test(): VArray<Int8, $2> { [] }", "expected size is 2, found 0"),
    "empty_zero": ("func test(): VArray<Int8, $0> { [] }", ""),
    "array_exact": ("func test(): VArray<Int8, $2> { [1,2] }", ""),
    "empty_dynamic": ("func test(): Array<Int8> { [] }", ""),
    "nested_box": ("func test(x: Int64): ??Int8 { 1i64 }", ""),
    "sign_change": ("func test(x: Int64): ?Int8 { 1u64 }", ""),
    "int_plain": ("func test(x: Int64): Int8 { 1i64 }", "cannot convert"),
    "int_boxed": ("func test(x: Int64): ?Int8 { 1i64 }", ""),
    "int_variable": ("func test(x: Int64): ?Int8 { x }", "mismatched types"),
    "suffix_range": ("func test(x: Int64): Int8 { 128i8 }", "exceeds the value range"),
    "boxed_range": ("func test(x: Int64): ?Int64 { 128i8 }", ""),
    "float_plain": ("func test(x: Int64): Float32 { 1.0f64 }", "cannot convert"),
    "float_boxed": ("func test(x: Int64): ?Float32 { 1.0f64 }", ""),
    "ideal": ("func test(): ?Int8 { 127 }", ""),
    "too_large": ("func test(): ?Int8 { 128 }", "exceeds the value range"),
    "tuple": ("func test(): ?(Int8, Int8) { (1, 2) }", ""),
    "index": ("func test(): Int64 { (1,true)[0+0] }", "tuple index must be an integer literal"),
    "range": ("func test(): Unit { let a = 1..3:(1-1) }", "step cannot be zero"),
    "shift": ("func test(): Unit { var a: Int8 = 3; a <<= 8 }", "shift count overflow"),
    "wild": ("func test(): Unit { _ += 1 }", "unexpected _ wildcard"),
    "overload": (
        """struct V {
    operator func +(x: Int64): V { V() }
}
func test(): Unit { var v = V(); v += 1 }""",
        "",
    ),
    "wrong_result": (
        """struct V {
    operator func +(x: Int64): Int64 { x }
}
func test(): Unit { var v = V(); v += 1 }""",
        "incompatible",
    ),
    "inherit": (
        """interface I { func f(): Int64 }
struct S <: I { public func f(): Int64 { 1 } }
enum E <: I { A | B
    public func f(): Int64 { 1 }
}""",
        "",
    ),
    "weak_override": (
        """open class A { public open func f(): Int64 { 1 } }
class B <: A { protected override func f(): Int64 { 2 } }""",
        "at least as visible",
    ),
    "private": (
        """class A { private let x = 1 }
func f(a: A): Int64 { a.x }""",
        "can not access field",
    ),
    "super_order": (
        """interface I {}
open class A {}
class B <: I & A {}""",
        "beginning of supertype",
    ),
    "array": ("func test(): VArray<Int8, $2> { [1, 2, 3] }", "size"),
    "optional": (
        """class A { public let x: Int8 = 1 }
func test(a: ?A): ?Int8 { a?.x }""",
        "",
    ),
}


def probes():
    sdk = Path(os.getenv("SEMA_SDK", "/root/cj_build/v010_work/v5_build/stage1_sdk/cangjie"))
    compiler = ROOT / "target/release/bin/cjc"
    env = dict(
        os.environ,
        CANGJIE_HOME=str(sdk),
        PATH=f"{sdk}/bin:{os.environ['PATH']}",
        LD_LIBRARY_PATH=f"{sdk}/runtime/lib/linux_x86_64_cjnative:{sdk}/tools/lib",
    )
    for name, (src, needle) in CASES.items():
        with tempfile.TemporaryDirectory(dir=env["TMPDIR"]) as tmp:
            (Path(tmp) / "case.cj").write_text(src + "\n")
            proc = subprocess.run(
                [compiler, "--output-type=staticlib", "case.cj"],
                env=env,
                cwd=tmp,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=100,
            )
            log = re.sub(r"\x1b\[[0-9;]*m", "", proc.stdout)
            require(proc.returncode == int(bool(needle)) and needle in log, (name, proc.returncode, log))
            print("  cjc", name, proc.returncode, flush=True)
    print(f"All {len(CASES)} compiler observations matched")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", action="store_true", help="recompute the prior file set")
    parser.add_argument("--probes", action="store_true", help="also compile isolated Cangjie probes")
    args = parser.parse_args()
    anchors(args.audit)
    for model in MODELS:
        before = len(proved)
        print(model.__name__)
        model()
        require(len(proved) > before, ("no SMT checks", model.__name__))
        print("  proved", len(proved) - before, "SMT obligations")
    require(len(rejected) >= 33 and len(machines) >= 7, "missing negative controls or machines")
    require({"I1.int", "I1.range", "I1.float", "A1.helper"} <= rejected, "missing regression controls")
    if args.probes:
        probes()
    print(
        f"PASS {len(proved)} SMT proofs, {len(rejected)} rejected mutations, "
        f"{len(machines)} machines ({sum(n for n, _, _ in machines.values())} states), "
        f"{sum(finite.values())} finite comparisons, {len(witnesses)} discrepancy witnesses"
    )


if __name__ == "__main__":
    main()
