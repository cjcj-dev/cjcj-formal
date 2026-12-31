#!/usr/bin/env python3
"""Z3 proofs over mathematical integers, symbolic AST flags and the live rule catalog."""
import argparse
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
try:
    import z3 as z
except ModuleNotFoundError:
    # The formal workspace also provides Z3Py in a separate virtualenv.
    for site in Path("/tmp/cjcj_ext_tools/v/lib").glob("python*/site-packages"):
        if (site / "z3/z3.py").is_file():
            sys.path.append(str(site))
    import z3 as z

DEFAULT = "/root/cj_build/wt_010_tools"
TIMEOUT = 15000


def catalog(root):
    source = (root / "packages/cjcompat/src/Rules.cj").read_text(encoding="utf8")
    entries = re.findall(r'^\s*out\["(\w+)"\]\s*=\s*Rule\((true|false),\s*(true|false),', source, re.M)
    rules = {name: (api == "true", abi == "true") for name, api, abi in entries}
    if len(entries) != len(rules) or not rules or any(not any(pair) for pair in rules.values()):
        raise ValueError("empty, duplicate or disabled compatibility rules")
    return rules


def check(name, assumptions, claim, *, mutant=False):
    """Reject vacuity and unknown. Mutants must violate the same contract."""
    solver = z.Solver()
    solver.set(timeout=TIMEOUT)
    solver.add(*assumptions)
    if solver.check() != z.sat:
        raise RuntimeError(f"{name} premises infeasible or unknown")
    solver.add(z.Not(claim))
    result = solver.check()
    expected = z.sat if mutant else z.unsat
    if result != expected:
        detail = solver.model() if result == z.sat else solver.reason_unknown()
        raise RuntimeError(f"{name} expected {expected}, got {result} {detail}")
    print(f"[{'NEG' if mutant else 'SMT'}] {name} {result}")


def mapping():
    # Existing key: 0 is missing path, positive numbers are interned names/paths.
    a, b, p, q = z.Ints("a b p q")
    valid = [a > 0, b > 0, p >= 0, q >= 0]
    reject = z.Or(a != b, z.And(p != q, p != 0, q != 0))
    merged = z.If(q == 0, p, q)
    consistent = z.And(a == b, z.Or(p == 0, p == merged), z.Or(q == 0, q == merged))
    check("duplicate rejection iff incompatible", valid, reject == z.Not(consistent))
    check("optional path merge commutes", valid + [z.Not(reject)], merged == z.If(p == 0, q, p))
    check("erase known path", valid + [z.Not(reject)], q == merged, mutant=True)

    k, key = z.Ints("k key")
    paths = z.Array("paths", z.IntSort(), z.IntSort())
    update = z.If(reject, paths, z.Store(paths, k, merged))
    check("symbol map preserves other keys and rejects atomically", valid + [paths[k] == p],
          update[key] == z.If(z.Or(key != k, reject, q == 0), paths[key], q))

    # Separate closed-interval extension. The two entries below are arbitrary
    # distinct rows, including equal start points. Source symbolMap is key-only.
    k, h, key, a, b, c, d, line = z.Ints("k h key lo hi lo2 hi2 line")
    well = [a > 0, a <= b, c > 0, c <= d, line >= 0]
    separated = z.Or(k != h, b < c, d < a)
    hit1 = z.And(key == k, a <= line, line <= b)
    hit2 = z.And(key == h, c <= line, line <= d)
    overlap = z.And(k == h, z.If(a > c, a, c) <= z.If(b < d, b, d))
    check("insertion guard exactly rejects nonempty intersection", well,
          separated == z.Not(overlap))
    check("closed lookup unique including endpoints", well + [separated], z.Not(z.And(hit1, hit2)))
    check("touching intervals accepted", well + [z.Or(k != h, b <= c, d <= a)],
          z.Not(z.And(hit1, hit2)), mutant=True)
    # If a covering row exists it must be the predecessor of the query.
    check("no later eligible start can mask a hit", well + [separated, hit1, h == key, c <= line], c < a)
    check("predecessor with expired end cannot hide earlier hit",
          well + [separated, key == k, h == k, c <= a, b < line], z.Not(hit2))
    check("exclusive upper endpoint", well + [hit1], line < b, mutant=True)
    # Local insertion into a sorted bucket, checking just the two neighbours.
    lo, hi = z.Ints("newLo newHi")
    check("three-way sorted insertion preserves non-overlap",
          well + [b < c, lo <= hi, b < lo, hi < c],
          z.AtMost(hit1, hit2, z.And(lo <= line, line <= hi), 1))


def frames():
    # Induction over the successful prefix. At length n, source indices are
    # increasing and in [0,n). Append n exactly once unless filtered.
    n, size, i, j = z.Ints("n size i j")
    old = z.Array("origins", z.IntSort(), z.IntSort())
    frame, mapped, runtime = z.Bools("frame mapped runtime")
    keep = z.Not(z.And(frame, mapped, runtime))
    count = size + z.If(keep, 1, 0)
    base = [size >= 0, size <= n]
    check("empty prefix emits nothing", base + [n == 0], size == 0)
    check("prefix size and passthrough", base,
          z.And(count <= n + 1, count >= size,
                z.Implies(z.Or(z.Not(frame), z.Not(mapped)), count == size + 1)))
    after = z.If(keep, z.Store(old, size, n), old)
    check("append origin including first output, or filter without change", base,
          z.If(keep, z.And(count == size + 1, after[size] == n),
               z.And(count == size, after == old)))
    check("filter or append preserves every previous origin", base + [i >= 0, i < size],
          z.And(after[i] == old[i], z.If(keep, after[size] == n, count == size)))
    pair = base + [i >= 0, i < j, j < count, old[i] >= 0, old[i] < n,
                   z.Implies(j < size, z.And(old[i] < old[j], old[j] < n))]
    ordered = lambda seq: z.And(seq[i] >= 0, seq[i] < seq[j], seq[j] < n + 1)
    check("strict source order for arbitrary output pair", pair, ordered(after))
    check("overwrite first origin", pair + [keep, size >= 2], ordered(z.Store(old, 0, n)), mutant=True)


def headers():
    # Four packages, arbitrary public wildcard graph including self loops.
    # Every closed superset of the public roots contains the worklist result.
    nodes = range(4)
    edge = [[z.Bool(f"e{i}_{j}") for j in nodes] for i in nodes]
    roots = z.Bools("r0 r1 r2 r3")
    sup = z.Bools("u0 u1 u2 u3")

    def expand(v):
        return [z.Or(v[j], *[z.And(v[i], edge[i][j]) for i in nodes]) for j in nodes]

    v = roots
    for _ in range(3):
        v = expand(v)
    closed = [z.Implies(roots[i], sup[i]) for i in nodes] + [expand(sup)[i] == sup[i] for i in nodes]
    check("wildcard closure is least fixed point on four packages", closed,
          z.And(*[z.And(v[i] == expand(v)[i], z.Implies(v[i], sup[i])) for i in nodes]))
    named, forbidden, public, sealed, local, generated, assembly = z.Bools(
        "named forbidden public sealed local generated assembly")
    allowed = z.And(z.Not(forbidden), z.Or(v[3], named))
    emit = z.And(allowed, z.Or(public, sealed), z.Not(z.Or(local, generated, assembly)))
    hidden = z.Or(forbidden, z.Not(z.Or(v[3], named)), z.And(z.Not(public), z.Not(sealed)),
                  local, generated, assembly)
    check("ordinary top-level export excludes hidden or local declarations", [], emit == z.Not(hidden))
    leak = z.And(allowed, z.Or(public, sealed), z.Not(z.Or(generated, assembly)))
    check("skip localSignature guard", [], leak == z.Not(hidden), mutant=True)
    op, abstract, prot, pub, owner_sealed = z.Bools("open abstract protected memberPublic ownerSealed")
    member = z.Or(pub, z.And(prot, z.Not(owner_sealed), z.Or(op, abstract)))
    check("protected-only class member requires extensible owner", [prot, z.Not(pub), member],
          z.And(z.Not(owner_sealed), z.Or(op, abstract)))
    exported, target, bounds, same, iface, member_exp, implements = z.Bools(
        "exported target bounds same iface memberExported implements")
    ext = z.And(exported, target, bounds, z.Or(same, iface))
    gate = z.And(member_exp, z.Or(same, implements))
    check("external extension needs a public contract match", [ext, gate, z.Not(same)],
          z.And(iface, implements, target, bounds, member_exp))
    start, brace, end, token = z.Ints("start brace end token")
    block = z.Bool("block")
    stop = z.If(block, brace, end)
    check("function signature excludes body tokens", [start <= brace, brace < end, token >= start, token < stop],
          z.Or(z.Not(block), token < brace))


def compatibility(rules):
    api, abi = z.Bools("api abi")
    mode = [z.Or(api, abi)]

    def emit(rule, bad):
        use_api, use_abi = rules[rule]
        return z.And(bad, z.Or(z.And(api, use_api), z.And(abi, use_abi)))

    # CompareDecls scans candidates for one old declaration. Exact identity
    # dominates the distance score. Ties keep the first unmatched candidate.
    available = z.Bools("free0 free1 free2")
    exact = z.Bools("exact0 exact1 exact2")
    score = z.IntVector("score", 3)
    candidates = range(3)
    chosen, best = -1, 0
    for i in candidates:
        take = z.And(available[i], z.Or(chosen == -1, score[i] < best))
        chosen, best = z.If(take, i, chosen), z.If(take, score[i], best)
    for i in reversed(candidates):
        chosen = z.If(z.And(available[i], exact[i]), i, chosen)

    def precedes(i, j):
        return z.Or(z.And(exact[i], z.Not(exact[j])),
                    z.And(exact[i] == exact[j],
                          z.If(exact[i], i < j, z.Or(score[i] < score[j],
                                                   z.And(score[i] == score[j], i < j)))))

    optimal = [z.Implies(chosen == i, z.And(available[i], *[
        z.Implies(available[j], precedes(i, j)) for j in candidates if j != i]))
        for i in candidates]
    check("one overload selection among eligible same-name peers", [v >= 0 for v in score],
          z.And((chosen == -1) == z.Not(z.Or(*available)), *optimal))

    # All masks taken from the selected checkout. The contracts below are
    # independent of the table and cover pairs reaching the indicated branch.
    field, visible, present = z.Bools("isVar visible present")
    removed = z.And(visible, z.Not(present))
    report = z.If(field, emit("VAR_DELETED", removed), emit("FUNC_DELETED", removed))
    check("visible top-level deletion in either mode", mode, report == removed)
    a, b = z.Ints("accessBefore accessAfter")  # hidden, protected, public
    reduced = z.Or(z.And(a > 0, b == 0), z.And(a == 2, b == 1))
    check("class function access lattice", mode + [a >= 0, b >= 0, a <= 2, b <= 2],
          emit("CLASS_INSTANCE_MEMBER_FUNC_VISIBILITY_CHANGED", reduced) == (a > b))
    old, new = z.Ints("oldArity newArity")
    ctor, prefix, named, default = z.Bools("ctor prefix named default")
    extra = z.And(ctor, new == old + 1, prefix, named, default)
    report = z.Or(emit("FUNC_NUM_PARAMS", z.And(z.Not(extra), old != new)),
                  emit("FUNC_PARAM_ADDED_ABI", extra))
    check("arity change with default constructor exception", mode + [old >= 0, new >= 0],
          report == z.And(old != new, z.Or(abi, z.Not(extra))))
    widening, opened = z.Bools("paramWidened openInstance")
    parameter = z.Or(emit("FUNC_CHANGE_TYPE_OF_PARAMETER_OPEN", opened),
                     emit("FUNC_CHANGE_TYPE_OF_PARAMETER", z.And(z.Not(opened), widening)),
                     emit("FUNC_CHANGE_TYPE_OF_PARAMETER_NOT_PARENT_TYPE",
                          z.And(z.Not(opened), z.Not(widening))))
    check("changed ordinary parameter in positional comparison", mode,
          parameter == z.Or(abi, opened, z.Not(widening)))
    sub, cl1, cl2 = z.Bools("sub classOld classNew")
    ret = z.Or(emit("FUNC_RETURN_TYPE_SUBTYPE", z.Not(sub)),
               emit("FUNC_RETURN_TYPE_CLASS_LIKE", z.And(sub, z.Not(z.And(cl1, cl2)))))
    check("changed ordinary return type under exact subtype oracle", mode,
          ret == z.Or(z.Not(sub), z.And(abi, z.Or(z.Not(cl1), z.Not(cl2)))))
    c1, c2, std1, std2, unsafe = z.Bools("oldC newC oldStd newStd unsafe")
    changed = z.Or(c1 != c2, std1 != std2)
    conv = emit("FUNC_CALLINGCONV_ANNO", changed)
    annotation = z.Or(conv, emit("FUNC_C_ANNO_ADD", z.And(z.Not(c1), c2, z.Not(unsafe))),
                      emit("FUNC_C_ANNO_DEL", z.And(c1, z.Not(c2))))
    check("C annotation and calling convention mode selection", mode,
          annotation == z.Or(z.And(abi, changed), z.And(api, z.Not(c1), c2, z.Not(unsafe))))
    check("ignore STD_CALL", mode + [abi], emit("FUNC_CALLINGCONV_ANNO", c1 != c2) == changed, mutant=True)
    struct_annotation = z.Or(emit("STRUCT_C_ANNO_ADD", z.And(z.Not(c1), c2)),
                             emit("STRUCT_C_ANNO_DEL", z.And(c1, z.Not(c2))))
    check("struct C layout annotation change is ABI-only", mode,
          struct_annotation == z.And(abi, c1 != c2))
    # A fixed permutation of distinct field identities: some position changes
    # iff there is an inversion. CompareOrder skips unequal lengths.
    pos = z.IntVector("pos", 4)
    layout = [z.Distinct(*pos)] + [z.And(x >= 0, x < 4) for x in pos]
    moved = z.Or(*[x != i for i, x in enumerate(pos)])
    inversion = z.Or(*[pos[i] > pos[j] for j in range(4) for i in range(j)])
    check("struct field permutation detected exactly in ABI mode", mode + layout,
          emit("STRUCT_MEMBER_VAR_ORDER_MODIFIED", moved) == z.And(abi, inversion))


def run(root):
    rules = catalog(root)
    print(f"[Z3] {z.get_version_string()} timeout={TIMEOUT} ms, {len(rules)} catalog entries")
    mapping()
    frames()
    headers()
    compatibility(rules)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, default=os.environ.get("TOOLS_ROOT", DEFAULT))
    run(parser.parse_args().tools)
