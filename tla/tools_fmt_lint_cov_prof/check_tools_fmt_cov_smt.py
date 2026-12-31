#!/usr/bin/env python3
"""Symbolic obligations for ToolsPipelineModel. Run standalone or via the runner."""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
try:
    import z3 as z
except ModuleNotFoundError:
    # Also support the verification image's shared z3-solver installation.
    sys.path.extend(map(str, Path("/tmp/cjcj_ext_tools/v/lib").glob("python*/site-packages")))
    import z3 as z


def check(name, domain, claim, mutant=False):
    solver = z.Solver()
    solver.set(timeout=15000)
    solver.add(*domain)
    if solver.check() != z.sat:
        raise RuntimeError(f"{name} has an empty or undecided domain")
    solver.add(z.Not(claim))
    result = solver.check()
    if result == z.unknown:
        raise RuntimeError(f"{name} unknown ({solver.reason_unknown()})")
    if result != (z.sat if mutant else z.unsat):
        evidence = solver.model() if result == z.sat else "mutant survived"
        raise AssertionError(f"{name} {evidence}")
    print(f"[SMT] {result} {name}" + (" (negative control)" if mutant else ""))


def formatter():
    # Arbitrary finite sequences of interned AST kinds, (kind,key) pairs
    # and comment keys. Main.formatBytes accepts only sameProgram.
    seq = z.SeqSort(z.IntSort())
    original = z.Consts("shape code comments", seq)
    proposal = z.Consts("ast tokens notes", seq)
    valid = z.Bool("valid")
    same = [a == b for a, b in zip(original, proposal)]

    def preserves(test):
        return z.And(*(z.If(test, b, a) == a for a, b in zip(original, proposal)))

    check("cjfmt guarded token, comment and shape preservation", [],
          preserves(z.And(valid, *same)))
    check("omit tokenKey comparison", [], preserves(z.And(valid, same[0], same[2])), True)

    # Merge lexer streams at the minimum offset. Prefix induction, including
    # comment placement (stronger than sameProgram's separate projections).
    prefix, tail = z.Consts("prefix tail", seq)
    code, comment, x, y = z.Ints("codeId commentId x y")
    left, right = z.Unit(code), z.Unit(comment)
    head = z.If(x < y, left, right)
    rest = z.If(x < y, right, left)
    ordered = z.If(x < y, z.Concat(left, right), z.Concat(right, left))
    check("cjfmt interleaved emission step", [x != y],
          z.Concat(prefix, head, rest, tail) == z.Concat(prefix, ordered, tail))

    # One gap at an arbitrary position. Stable AST, token keys, options,
    # measured receiver/suffix widths and canonical comment spellings.
    # Gap class: 0 tight, 1 space, 2 hard, 3 comment, 4 dot, 5 interpolation.
    kind, gap, indent, width, column, rest, suffix = z.Ints(
        "kind gap indent width column remaining suffix")
    force, auto, flat, line, multi, many = z.Bools("force auto flat line multi many")
    inputs = [kind >= 0, kind <= 5, gap >= 0, indent >= 0, width > 0,
              column >= 0, rest >= 0, suffix >= 0]
    expand = z.Or(force, line, z.And(auto, z.Not(flat), column + rest + suffix > width))

    def layout(g, accumulate=False):
        capped = z.If(g > 1, 2, z.If(z.Or(line, g > 0), 1, 0))
        lines = z.If(kind == 2, 1, z.If(kind == 3, capped,
                z.If(kind == 4, z.If(expand, 1, 0),
                z.If(z.And(kind == 5, z.Or(multi, line), many), 1, 0))))
        pad = z.If(lines > 0, indent, z.If(z.Or(kind == 1, kind == 3, kind == 5), 1, 0))
        return (lines + g if accumulate else lines), pad

    def stable(broken):
        a, b = layout(gap, broken)
        c, d = layout(a, broken)
        return z.And(a == c, b == d)

    check("cjfmt stable-AST layout f(f(x)) = f(x)", inputs, stable(False))
    check("accumulate breaks on reformat", inputs, stable(True), True)
    check("cjfmt line comment before chain dot forces a break",
          inputs + [kind == 4, line], layout(gap)[0] == 1)


def coverage():
    hits, misses, seen, taken, a, b = z.Ints("hits misses seen taken a b")
    # mergeBranchData sums execution counts, coverage counts the key once.
    domain = [a >= 0, b >= 0, a + b <= 2**63-1, taken >= 0, seen >= taken]
    new = taken + z.If(a + b > 0, 1, 0)
    check("cjcov merged edge hit iff either run hit and totals bounded",
          domain, z.And((a + b > 0) == z.Or(a > 0, b > 0), new >= 0, new <= seen + 1))
    check("count executions as taken branches", domain, taken + a + b <= seen + 1, True)
    check("cjcov sum of file numerators bounded by sum of denominators",
          [hits >= 0, misses >= 0, taken >= 0, taken <= seen],
          z.And(hits <= hits + misses, hits + taken <= hits + misses + seen))

    # Bound pre-round drift. For positive Int64 counts all conversions,
    # multiplication and division are normal. Use a conservative relative
    # error <= 2^-52 for each operation. The inequalities below use the
    # product of the computed ratio and rounded denominator to avoid /0.
    k0, t0, fk, ft, product, ratio = z.Reals("k0 t0 fk ft product ratio")
    eps = z.RealVal(1) / 2**52

    def nearby(result, exact):
        return z.And((1-eps)*exact <= result, result <= (1+eps)*exact)

    numeric = [k0 >= 1, k0 <= t0, t0 <= 2**63-1,
               nearby(fk, k0), nearby(ft, t0), nearby(product, 1000*fk),
               nearby(ratio*ft, product)]
    check("cjcov Float64 envelope before nearest rounding", numeric,
          z.Abs(ratio*t0 - 1000*k0)*4 <= t0)

    # calculateCoverage: nearest integer tenths. Allow either tie direction.
    # Combine half a unit of rounding with the quarter-unit bound above.
    # Dividing q by ten is monotone and 0 and 100 are exactly representable.
    k, t, q = z.Ints("covered total rounded")
    error = 4*t*q - 4000*k
    rounding = z.If(z.Or(k == 0, t == 0), q == 0, z.And(-3*t <= error, error <= 3*t))
    check("cjcov line/branch percentage in [0,100] including empty files",
          [0 <= k, k <= t, rounding], z.And(q >= 0, q <= 1000))
    check("cjcov full coverage rounds to 100.0", [t > 0, k == t, rounding], q == 1000)


def profiler():
    # Induction at an arbitrary prefix. Terminal mass is tracked separately
    # from child sums. Each accepted stack visits a path at most once, even
    # when two of its frames have the same name.
    inc, children, exclusive, weight = z.Ints("inc children exclusive weight")
    visits, ends = z.Bools("visits ends")
    domain = [exclusive >= 0, children >= 0, inc == exclusive + children,
              weight >= 0, z.Implies(ends, visits), inc + weight < 2**64]
    after = inc + z.If(visits, weight, 0)
    self_after = exclusive + z.If(ends, weight, 0)
    sub_after = children + z.If(z.And(visits, z.Not(ends)), weight, 0)
    check("cjprof inclusive = exclusive + immediate children at every prefix",
          domain, z.And(after == self_after + sub_after, after >= self_after, self_after >= 0))
    check("drop terminal update", domain, after == exclusive + sub_after, True)

    # Independent whole-path check, including an endpoint inside the tree.
    stacks = [("a",), ("b",), ("a","a"), ("b","a"), ("a","b","a")]
    weights = z.Ints("a b aa ba aba")
    node = {(): 0}
    for stack, count in zip(stacks, weights):
        path = ()
        node[path] += count
        for frame in reversed(stack):
            path += (frame,)
            node[path] = node.get(path, 0) + count
    terminals = {p: n - sum(v for c, v in node.items() if c and c[:-1] == p)
                 for p, n in node.items()}
    props = [node[()] == sum(weights), sum(terminals.values()) == sum(weights)]
    for path, value in terminals.items():
        expected = sum(w for s, w in zip(stacks, weights) if s == path[::-1])
        props.extend([value == expected, value >= 0, node[path] >= value])
    check("cjprof weighted root and all endpoint samples conserved",
          [w >= 0 for w in weights] + [sum(weights) < 2**64], z.And(*props))

    pos, limit, length, n = z.Ints("pos limit length n")
    for stride in (4, 8):
        check(f"cjprof recordEnd and count guard stride {stride}",
              [0 <= pos, pos <= limit, limit < 2**63, length >= 0, length <= limit-pos,
               n >= 0, n <= length / stride],
              z.And(pos + n*stride <= pos + length, pos + length <= limit))


def main():
    print(f"[SMT] Z3 {z.get_version_string()} timeout=15000 ms per query")
    formatter()
    coverage()
    profiler()


if __name__ == "__main__":
    main()
