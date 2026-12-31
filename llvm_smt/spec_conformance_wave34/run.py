#!/usr/bin/env python3
"""Replay Wave 34 against the pinned production sources. See README.md for scope."""

import sys

sys.dont_write_bytecode = True
import time

start = time.monotonic()
import json, re, operator
import os
from hashlib import sha256
from inventory import D, sc, symbols, source
import z3 as z
from z3 import And, Or, Not, ULT, ULE, UGT, UGE

SUITE = "spec_conformance_wave34"
pins = json.loads((D / "sites.json").read_text())
manifest = json.loads((D / "anchors.json").read_text())
anchors = {a["model"]: a for a in manifest["anchors"]}
done = set()
receipts = {}
solver = z.Solver()
solver.set(timeout=5000)


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def body(site):
    p = site["file"]
    rows, status = sc.resolve(symbols(p), site["symbol"], {site["line"]})
    require(status == "matched" and len(rows) == 1 and rows[0]["has_body"], (site, status))
    row = rows[0]
    lines = source(p).splitlines()[row["line"] - 1 : row["end_line"]]
    require(
        sha256("\n".join(lines).encode()).hexdigest() == site["sha256"],
        f"Source changed, review the slice for {p}:{row['line']}",
    )
    return dict(enumerate(lines, row["line"]))


# Split only at depth zero. Calls, field reads, pattern bindings and option
# destructuring are semantic inputs. Keep their complete spellings in sites.json.
ops = {
    "||": Or,
    "&&": And,
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    ">": operator.gt,
    "<=": operator.le,
    ">=": operator.ge,
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
}


def parse(s, values, names, unsigned):
    s = s.strip()
    depth = 0
    tokens = []
    for m in re.finditer(r'"[^"\n]*"|<-|\|\||&&|==|!=|<=|>=|[()<>+*\[\]-]', s):
        t = m[0]
        if t in ("(", "["):
            depth += 1
        elif t in (")", "]"):
            depth -= 1
            if depth == 0 and s[0] == "(" and not tokens and m.end() == len(s):
                return parse(s[1:-1], values, names, unsigned)
        elif not depth and t in ops and m.start() > 0:
            tokens.append(m)
    require(depth == 0, s)
    for level in [("||",), ("&&",), ("==", "!="), ("<", ">", "<=", ">="), ("+", "-"), ("*",)]:
        for m in reversed(tokens):
            if m[0] in level:
                fn = ops[m[0]]
                if unsigned:
                    fn = {"<": ULT, ">": UGT, "<=": ULE, ">=": UGE}.get(m[0], fn)
                return fn(
                    parse(s[: m.start()], values, names, unsigned),
                    parse(s[m.end() :], values, names, unsigned),
                )
    if s.startswith("!"):
        return Not(parse(s[1:], values, names, unsigned))
    if s in ("true", "false"):
        return z.BoolVal(s == "true")
    if re.fullmatch(r"-?\d+(?:[iu]\d+)?", s):
        return int(re.split("[iu]", s)[0])
    names.append(s)
    return next(values)


class Slice:
    def __init__(self, key, mutation=None):
        self.key = key
        self.lines = body(pins[key])
        self.mutation = mutation
        self.used = False
        self.children = {}
        self.trace = set()
        if isinstance(mutation, tuple):
            line, old, new = mutation
            require(self.lines[line].count(old) == 1, (key, line, old))
            self.lines[line] = self.lines[line].replace(old, new)

    def dep(self, key):
        if key not in self.children:
            self.children[key] = Slice(key)
        return self.children[key]

    def text(self, i, j=None):
        self.trace.update(range(i, (j or i) + 1))
        return " ".join(self.lines[k].strip() for k in range(i, (j or i) + 1))

    def accessed(self):
        out = {self.key: sorted(self.trace)}
        for child in self.children.values():
            for key, lines in child.accessed().items():
                out[key] = sorted(set(out.get(key, [])) | set(lines))
        return out

    def grab(self, i, rx, j=None):
        m = re.search(rx, self.text(i, j))
        require(m, (self.key, i, rx))
        return m[1]

    def __call__(self, loc, *args, u=False):
        i, j = loc if isinstance(loc, tuple) else (loc, loc)
        s = self.text(i, j)
        if re.search(r"\b(?:if|while)\s*\(", s):
            s = re.split(r"\b(?:if|while)\s*\(", s, maxsplit=1)[1]
            s = re.split(r"\)\s*\{", s, maxsplit=1)[0]
        elif "return " in s:
            s = s.split("return ", 1)[1].split("}")[0]
        elif " = " in s:
            s = s.split(" = ", 1)[1]
        s = re.sub(r"^UInt64\((.*)\)$", r"\1", s)
        names = []
        values = iter(args)
        try:
            result = parse(s, values, names, u)
        except StopIteration:
            raise RuntimeError((self.key, i, s, names, "missing operand"))
        require(next(values, None) is None, (self.key, i, s, names, "extra operands"))
        bindings = pins[self.key]["operands"]
        if not self.mutation:
            require(bindings[str(i)] == names, (self.key, i, names))
        if i == self.mutation:
            self.used = True
            return Not(result)
        return result


def solve(condition, expected, name):
    solver.push()
    try:
        solver.add(condition)
        result = solver.check()
        if result != expected:
            raise RuntimeError(
                f"{name} expected {expected}, got {result} "
                f"{solver.model() if result == z.sat else solver.reason_unknown()}"
            )
        if result == z.sat:
            model = solver.model()
            # Z3 can omit don't-care inputs. Complete these so every stored
            # witness includes a concrete valuation even for total inversions.
            pending, seen = [condition], set()
            while pending:
                expr = pending.pop()
                if expr.get_id() in seen:
                    continue
                seen.add(expr.get_id())
                if z.is_const(expr) and expr.decl().kind() == z.Z3_OP_UNINTERPRETED:
                    model.eval(expr, model_completion=True)
                pending.extend(expr.children())
            require(z.is_true(model.eval(condition, model_completion=True)), name)
            return str(model)
        return ""
    finally:
        solver.pop()


def mismatch(a, b):
    if isinstance(b, (list, tuple)):
        require(len(a) == len(b), "result shape")
        return Or(*[mismatch(x, y) for x, y in zip(a, b)])
    require(z.is_expr(a) and (z.is_bool(a) or z.is_bv(a)), f"non-symbolic output {a}")
    return a != b


def prove(key, ref, description, impl, expected, mutation, pre=True):
    require(key in anchors and key not in done, key)
    a = anchors[key]
    require(all(a[k] == pins[key][k] for k in ("file", "line", "symbol")), key)
    fixed = Slice(key)
    mutant = Slice(key, mutation)
    require(a["pattern"] in fixed.lines[a["line"]], key)
    bad = mismatch(impl(fixed), expected)
    changed = mismatch(impl(mutant), expected)
    if isinstance(mutation, tuple):
        line, old, new = mutation
        label = f"L{line} {old} -> {new}"
    else:
        require(mutant.used, key)
        label = f"invert predicate at L{mutation}"
    require(fixed.trace and (mutation[0] if isinstance(mutation, tuple) else mutation) in mutant.trace, key)
    solve(And(pre, bad), z.unsat, key)
    witness = solve(And(pre, changed), z.sat, key + "/neg")
    print(f"[PASS] {key}/fixed: z3 UNSAT ({ref} {description})")
    print(f"[PASS] {key}/neg: z3 SAT ({label})")
    done.add(key)
    receipts[key] = dict(
        reference=ref,
        claim=description,
        read_lines=fixed.accessed(),
        assumptions=str(pre),
        positive="UNSAT",
        mutant=label,
        negative="SAT",
        countermodel=witness,
    )


def main():
    from rules import verify

    verify()
    from counterexamples import replay

    replay(verbose=False)
    require(done == anchors.keys() and len(done) == len(manifest["anchors"]) >= 120, "coverage mismatch")
    if os.environ.get("WAVE34_RECORD") == "1":
        (D / "receipts.json").write_text(json.dumps(receipts, indent=2) + "\n")
    print(
        f"PASS {SUITE}: {len(done)} proofs UNSAT, {len(done)} negative controls caught ({time.monotonic() - start:.3f}s)"
    )


if __name__ == "__main__":
    sys.modules["run"] = sys.modules[__name__]
    main()
