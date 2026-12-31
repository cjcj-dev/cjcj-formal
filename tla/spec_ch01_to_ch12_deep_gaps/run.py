#!/usr/bin/env python3
"""Wave 25. Run from any directory with python3 and z3-solver."""
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj"))
SPEC = Path(os.environ.get("CANGJIE_SPEC_DOCS", "/tmp/cangjie_spec/docs"))
CJC = ROOT / "target/release/bin/cjc"
SDK = Path(os.environ.get("CANGJIE_SDK", "/root/verify_each_work/sdk"))
TMP = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
os.environ.setdefault("TMPDIR", str(TMP))

import z3 as z
from z3 import And, Or, Not, If
from cases import CASES

TOPICS = ("numeric", "options", "members", "resources", "locks", "values")


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def sources():
    doc = json.loads((BASE / "anchors.json").read_text())
    anchors = doc["anchors"]
    require(doc["repo"] == "cjcj" and len({a["file"] for a in anchors}) >= 30,
            "insufficient source coverage")
    require({a["model"] for a in anchors} == set(TOPICS), "missing model anchors")
    count = 0
    for a in anchors:
        path = ROOT / a["file"]
        require(a["repo"] == "cjcj" and path.resolve().is_relative_to(ROOT / "packages")
                and a["symbols"] and len(a["symbols"]) == len(a["lines"]), str(path))
        lines = path.read_text().splitlines()
        for n, signature in zip(a["lines"], a["symbols"]):
            require("func " in signature and lines[n-1].strip() == signature,
                    f"source drift {path}:{n} expected {signature}")
            count += 1
    clauses = json.loads((BASE / "clauses.json").read_text())
    require({int(c["file"][8:10]) for c in clauses} == {*range(1, 13), 15}
            and len({(c["file"], c["line"]) for c in clauses}) == 71, "spec coverage")
    if SPEC.is_dir():
        for c in clauses:
            path = SPEC / c["file"]
            lines = path.read_text().splitlines()
            n = c["line"]
            heading = next(s for s in reversed(lines[:n]) if s.startswith("#"))
            require(c["section"] == heading and c["text"] == lines[n-1].strip(),
                    f"spec drift {path}:{n} ({heading})")
    print(f"PASS {len(anchors)} compiler files, {count} declarations, {len(clauses)} spec anchors")


class Checks:
    """Refinement by refutation. Each mutant faces exactly the same invariant."""
    def __init__(self):
        self.proofs = self.controls = 0

    def compare(self, label, domain, spec, lowering, **mutants):
        solver = z.Solver()
        solver.set(timeout=15000)
        solver.add(domain)
        require(solver.check() == z.sat, f"{label} empty or unknown domain")
        for name, result in [("reference", lowering), *mutants.items()]:
            require(len(spec) == len(result), label)
            solver.push()
            solver.add(Or(*[a != b for a, b in zip(spec, result)]))
            verdict = solver.check()
            if verdict == z.unknown:
                raise RuntimeError(f"{label} {solver.reason_unknown()}")
            if name == "reference":
                if verdict != z.unsat:
                    raise RuntimeError(f"{label} counterexample {solver.model()}")
                self.proofs += 1
                print(f"UNSAT {label}")
            else:
                require(verdict == z.sat, f"{label} missed mutation {name}")
                model = solver.model()
                witness = ", ".join(f"{x}={model[x]}" for x in sorted(model, key=str))
                print(f"  SAT control {name} [{witness}]")
                self.controls += 1
            solver.pop()


def concrete(expr, *bindings):
    pairs = [(v, z.BoolVal(x) if type(x) is bool else z.IntVal(x)) for v, x in bindings]
    result = z.simplify(z.substitute(expr, *pairs))
    if z.is_bool(result):
        require(z.is_true(result) or z.is_false(result), str(result))
        return z.is_true(result)
    return result.as_long()


def numeric(q):
    # Ch04 Arithmetic Expressions. Exact widened product and addition, then
    # reduce modulo 256, versus reducing at both compound assignments.
    x, y = z.BitVecs("x y", 8)
    sx, sy = z.SignExt(8, x), z.SignExt(8, y)
    exact = sx * sy + sy
    low = lambda term: z.Extract(7, 0, term)
    clamp = If(sx * sy > 127, 127, If(sx * sy < -128, -128, x*y))
    q.compare("04 wrap multiply-add and unary minus", True,
              (low(exact), low(-sx)), (x*y+y, -x),
              saturate_first=(clamp+y, -x))
    # Ch04 Bitwise Expressions. The LLVM-style guard uses the ORIGINAL count
    # as unsigned, before the cast to the left operand width.
    for w in (8, 16, 32, 64):
        k = z.BitVec("count", 64)
        b = z.BitVec("bits", w)
        valid = And(k >= 0, k < w)
        guard = z.ULT(k, w)
        q.compare(f"04 {w}-bit shift guard", True, (valid,), (guard,),
                  masked_count=(z.ULT(k & (w-1), w),),
                  narrow_first=(z.ULT(z.Extract(6, 0, k), w),))
        small = z.Extract(w-1, 0, k)
        # Infinite signed/unsigned padding simulated by doubling storage.
        pad, sign = z.ZeroExt(w, b), z.SignExt(w, b)
        distance = z.ZeroExt(w, small)
        trunc = lambda term: z.Extract(w-1, 0, term)
        ref = (trunc(pad << distance), trunc(z.LShR(pad, distance)),
               trunc(z.LShR(sign, distance)))
        q.compare(f"04 {w}-bit fill and discard", valid, ref,
                  (b << small, z.LShR(b, small), b >> small),
                  zero_fill_negative=(b << small, z.LShR(b, small), z.LShR(b, small)))
    # INT_MIN / -1 and % -1 have separate table rows in Ch04.
    signed = lambda n: (n + 128) % 256 - 128
    out = [signed(-128 * -1 - 1), signed(128), 0, signed(128), 256 % 256,
           min(127, 128), 0, "overflow", 0]
    for k in (-256, -1, 0, 1, 7, 8, 9, 256, 4294967296):
        out.extend([-65 >> k, 191 >> k, signed(-65 << k)] if 0 <= k < 8
                   else ["invalid"] * 3)
    return list(map(str, out))


def options(q):
    # Ch04 Question-Mark Operator, Coalescing Expressions and Evaluation Order.
    # Side effects form a free monoid. R=root C=child I=index G=get S=set
    # V=value O=second Option F=last fallback. Include result in the trace.
    a, b, c = z.Bools("root child other")
    alphabet = "_RCIG5O6F7VS."
    radix = len(alphabet)
    def append(trace, events):
        for event in events:
            trace = trace * radix + alphabet.index(event)
        return trace

    def decode(number):
        text = ""
        while number:
            number, digit = divmod(number, radix)
            text = alphabet[digit] + text
        return text

    live = And(a, b)
    prefix = If(a, append(0, "RC"), append(0, "R"))
    read = If(live, append(prefix, "IG5"), append(prefix, "O"))
    read = If(live, read, If(c, append(read, "6"), append(read, "F7")))
    write = append(If(live, append(prefix, "VIS"), prefix), ".")
    # Independent nested match lowering, one arm per stopping point.
    def fallback(start):
        return If(c, append(0, start + "O6"), append(0, start + "OF7"))
    get = If(a, If(b, append(0, "RCIG5"), fallback("RC")), fallback("R"))
    put = If(a, If(b, append(0, "RCVIS."), append(0, "RC.")), append(0, "R."))
    q.compare("04 optional subscript and chained ?? traces", True, (read, write), (get, put),
              eager_rhs=(If(live, append(get, "O"), get), put),
              eager_index=(get, If(live, put, append(prefix, "I."))),
              index_before_value=(get, If(live, append(0, "RCIVS."), put)))
    return [decode(concrete(expr, *zip((a, b, c), row)))
            for row in product([False, True], repeat=3) for expr in (read, write)]


def order(q):
    # Ch04 Assignment Expressions. Times (address, getter, RHS, store),
    # -1 for skipped events. An optional receiver has already been tested.
    compound, throws, present = z.Bools("compound rhs_throws present")
    address = If(Or(Not(present), And(Not(compound), throws)), -1, If(compound, 0, 1))
    getter = If(And(present, compound), 1, -1)
    rhs = If(present, If(compound, 2, 0), -1)
    store = If(And(present, Not(throws)), If(compound, 3, 2), -1)
    def schedule(lhs_first):
        simple = (0, -1, 1, If(throws, -1, 2)) if lhs_first else (
            If(throws, -1, 1), -1, 0, If(throws, -1, 2))
        update = (0, 1, 2, If(throws, -1, 3))
        return tuple(If(present, If(compound, u, v), -1) for u, v in zip(update, simple))
    spec = (address, getter, rhs, store)
    q.compare("04 ordinary vs compound assignment, throwing RHS", True, spec,
              schedule(False), setter_lhs_first=schedule(True))
    # Emit the specification's event words for order.cj. Indexing a built-in
    # container has no instrumented getter or setter.
    def trace(lhs, update=False, abort=False, active=True, accessor=True):
        times = [concrete(e, (compound, update), (throws, abort), (present, active)) for e in spec]
        events = (lhs, "G" if accessor else "", "V", "S" if accessor else "")
        return "".join(e for t, e in sorted(zip(times, events)) if t >= 0) + (
            "!" if active and abort else ".")
    return [trace("BI"), trace("BI", True), trace("B"), trace("B", True),
            trace("I", accessor=False), trace("I", True, accessor=False),
            trace("BI", abort=True), trace("I", abort=True), trace("I", abort=True, active=False),
            trace("I", accessor=False), trace("I", True, accessor=False), trace("B", accessor=False)]


# One-based trace lines. Pin BOTH sides, so a changed spec oracle, a new
# mismatch, a missing probe, or a compiler fix cannot be silently accepted.
KNOWN = {
    "options": {14: ("RCVIS.", "RCIVS."), 16: ("RCVIS.", "RCIVS.")},
    "order": {1: ("VBIS.", "BIVS."), 3: ("VBS.", "BVS."), 5: ("VI.", "IV."),
              7: ("V!", "BIV!"), 8: ("V!", "IV!")},
}


def members(q):
    # Ch03/05/07/08. The binding reached by the closure matters, including
    # implicit field access, a shadowing let, and a synthesized struct setter.
    setter, mut, nested, explicit, shadow, bare = z.Bools(
        "setter mut nested explicit shadow bare")
    scope = And(Or(setter, mut), z.Implies(bare, explicit), Not(And(setter, mut)))
    forbidden = Or(bare, And(nested, Or(explicit, Not(shadow))))
    local = And(shadow, Not(explicit))
    def check(active, receiver):
        return And(active, receiver, Or(bare, nested))
    q.compare("03/05/07/08 receiver escape through bindings", scope, (forbidden,),
              (check(Or(setter, mut), Not(local)),),
              forget_setter=(check(mut, Not(local)),),
              explicit_only=(check(True, explicit),),
              shadow_is_field=(check(True, True),))

    # Ch06/07/10/11. Dispatch independently for reads and writes. Model an
    # open concrete base, arbitrary visibility levels, and a legal override.
    g, s, write, prop = z.Bools("get set write property")
    base, child, caller = z.Ints("base child caller")
    levels = And(base >= 1, base <= 3, child >= 0, child <= 3, caller >= 0, caller <= 3)
    selected = If(write, s, g)
    valid = And(Or(g, s), child >= base)
    visible = caller <= If(Or(prop, selected), child, base)
    # The overriding property has one visibility, index forms have their own.
    read_level = If(Or(g, prop), child, base)
    write_level = If(Or(s, prop), child, base)
    lookup = If(write, caller <= write_level, caller <= read_level)
    q.compare("06/07/10/11 partial override and visibility", levels,
              (valid, And(valid, visible), And(valid, visible, selected)),
              (And(Or(g, s), Not(child < base)), And(valid, lookup),
               And(valid, lookup, Or(And(write, s), And(Not(write), g)))),
              merged_slots=(valid, And(valid, lookup), And(valid, lookup, Or(g, s))),
              split_property=(valid, And(valid, caller <= If(selected, child, base)),
                              And(valid, lookup, selected)),
              narrow_override=(Or(g, s), And(valid, lookup), And(valid, lookup, selected)))
    # One public and one private overload, called outside the declaring type.
    get_public, set_public = z.Bools("get_public set_public")
    expected = If(write, set_public, get_public)
    q.compare("06/10 index access selects by value marker", True, (expected,),
              (Or(And(write, set_public), And(Not(write), get_public)),),
              either_public=(Or(get_public, set_public),))
    lines = []
    for read, store in ((True, False), (False, True)):
        for index in (False, True):
            n = 3 + int(index) + 20 * store
            trace = ("W" if index else "S") + ("I" if index else "G")
            trace = (trace[0].lower() if store else trace[0]) + (trace[1].lower() if read else trace[1])
            lines.append(trace + str(n + 2 * index + 10 * read))
    return lines + ["1", "2"]


def resources(q):
    # Ch12:423,429,477. 0 means no exception, 1..3 acquisition, 4 body,
    # 5..7 close. Decimal digits encode observed resource identifiers in order.
    fail, skip = z.Ints("acquisition_failure already_closed")
    body = z.Bool("body_throws")
    bad = dict(enumerate(z.Bools("close1 close2 close3"), 1))
    domain = And(0 <= fail, fail <= 3, 0 <= skip, skip <= 3)
    acquired = If(fail == 0, 3, fail-1)
    attempts = If(fail == 1, 1, If(fail == 2, 12, 123))
    eligible = {i: And(i <= acquired, skip != i) for i in bad}
    # Flat priority specification: highest eligible throwing index wins
    # exactly when there is neither an acquisition nor a body exception.
    first = 0
    for i in (1, 2, 3):
        first = If(And(eligible[i], bad[i]), i+4, first)
    winner = If(fail != 0, fail, If(body, 4, first))
    closes = 0
    for i in (3, 2, 1):
        closes = If(eligible[i], 10*closes+i, closes)
    spec = (attempts, fail == 0, closes, winner)

    # Nested try/finally translation. A failed constructor is outside its own
    # try. One saved exception per successfully acquired resource.
    def nested(i=1, prefix=0, mutation=""):
        if i == 4:
            return prefix, True, 0, If(body, 4, 0)
        prefix = 10*prefix+i
        seen, ran, order, saved = nested(i+1, prefix, mutation)
        release = Or(skip != i, mutation == "double_close")
        can_replace = Or(saved == 0, mutation == "last_wins",
                         And(mutation == "lose_acq", saved >= 1, saved <= 3))
        pending = If(And(release, bad[i], can_replace), i+4, saved)
        return (If(fail == i, prefix, seen), And(fail != i, ran),
                If(fail == i, 0, If(release, 10*order+i, order)),
                If(fail == i, i, pending))
    q.compare("12 nested resource acquisition, release trace and exception", domain,
              spec, nested(), **{m: nested(mutation=m)
                                 for m in ("last_wins", "lose_acq", "double_close")})
    lines = []
    tags = ["", "!A1", "!A2", "!A3", "!B", "!C1", "!C2", "!C3"]
    for a, mask, s, b in product(range(4), range(8), range(4), [False, True]):
        bindings = [(fail, a), (skip, s), (body, b)]
        bindings += [(bad[i], bool(mask & (1 << (i-1)))) for i in bad]
        seen, ran, order, exc = [concrete(e, *bindings) for e in spec]
        tail = "".join("-"+i for i in str(order) if i != "0")
        lines.append(str(seen) + ("B" if ran else "") + tail + tags[exc] + ".")
    return lines


def locks(q):
    # Ch04 delegates to Ch15. Observe only synchronized points, never timing.
    # An unrelated contender can acquire iff there are zero held levels.
    fail = z.Bool("worker_throws")
    incoming, payload, exception = z.Ints("prior_depth payload exception")
    domain = And(incoming >= 0, payload >= 0, exception < 0)
    outcome = If(fail, exception, payload)
    def worker(mutation=""):
        outer = incoming + 1
        inner = outer + 1
        during_return = inner - (1 if mutation == "early_unlock" else 0)
        after_return = inner - 1
        # Another nested block throws and is caught inside the outer block.
        after_catch = 0 if mutation == "release_all" else after_return + 1 - 1
        last = after_catch + 1
        after_last = If(And(fail, mutation == "leak"), last, last-1)
        exit_depth = after_last - 1
        future = If(And(fail, mutation == "swallow"), payload, outcome)
        second = If(And(fail, mutation == "consume"), payload, future)
        return (during_return, after_catch, exit_depth, future, second)
    q.compare("04/15 reentry, caught inner throw, return/unwind and repeated get", domain,
              (incoming+2, incoming+1, incoming, outcome, outcome), worker(),
              **{m: worker(m) for m in ("early_unlock", "release_all", "leak", "swallow", "consume")})
    # Boundaries of the live trial, including a separate single-level return.
    lines = []
    for throws in (False, True):
        lines.extend(["OBS alone=false", "OBS inner=false", "OBS outer=false"])
        lines.extend(["OBS error=worker" if throws else "OBS value=42"] * 2)
        lines.append("OBS free=true")
    return lines


def values(q):
    # Ch02 VArray type and copy rules. Concrete element identifiers are
    # canonical. Encode the pair (length, element type) as a bit-vector key.
    n, m, t, u = z.BitVecs("length1 length2 type1 type2", 64)
    q.compare("02 VArray type identity", True, (And(n == m, t == u),),
              (z.Concat(n, t) == z.Concat(m, u),), ignore_length=(t == u,),
              ignore_element=(n == m,))
    data = z.Array("data", z.IntSort(), z.IntSort())
    i, j, v = z.Ints("written observed new")
    updated = z.Store(data, i, v)
    q.compare("02 VArray snapshot", And(i >= 0, i < 2, j >= 0, j < 2),
              (data[j], If(i == j, v, data[j])), (data[j], updated[j]),
              shared_storage=(updated[j], updated[j]))

    # Ch02/04. For (a, (b, c)) use one mismatch predicate per leaf, plus
    # an independent binary tree for equality. Pattern columns are tested
    # left-to-right in the source and factored by Bool in the decision tree.
    a, c = z.Ints("a c")
    b = z.Bool("b")
    eq = And(a == 1, And(b, c == 3))
    diff = Or(a != 1, Not(b), c != 3)
    case = If(And(a == 1, b), c, If(Not(b), -c, 0))
    tree = If(b, If(a == 1, c, 0), -c)
    q.compare("02/04 nested tuple equality and first matched binding", True,
              (eq, Not(eq), case), (Not(diff), diff, tree),
              drop_final_leaf=(And(a == 1, b), diff, tree),
              ignore_outer_constant=(Not(diff), diff, If(b, c, -c)))
    leaves = z.Bools("outer_eq inner_eq1 inner_eq2")
    mask = sum(If(x, 1 << k, 0) for k, x in enumerate(leaves))
    q.compare("02 nested tuple operator eligibility", True, (And(*leaves),),
              (mask == 7,), skip_nested=(leaves[0],))
    lines = ["1", "3"]
    for row in product((1, 2), (False, True), (3, 4)):
        for term in (eq, Not(eq), case):
            lines.append(str(concrete(term, *zip((a, b, c), row))).lower())
    return lines


def invoke(args, work, timeout=120):
    runtime = SDK / "runtime/lib/linux_x86_64_cjnative"
    env = dict(os.environ, CANGJIE_HOME=str(SDK), TMPDIR=str(TMP), HOME=str(work),
               LD_LIBRARY_PATH=f"{runtime}:{SDK}/tools/lib",
               PATH=f"{SDK}/bin:{SDK}/tools/bin:{os.environ['PATH']}")
    p = subprocess.run(args, cwd=work, env=env, capture_output=True, text=True, timeout=timeout)
    clean = lambda s: re.sub(r"\x1b\[[0-9;]*m", "", s)
    return p.returncode, clean(p.stdout), clean(p.stderr)


def probe(name, oracles, work):
    path = work / name
    path.mkdir()
    execute = name in oracles
    if execute:
        source = (BASE / "probes" / (name + ".cj")).read_text()
        diagnostic = None
    else:
        diagnostic, source = CASES[name]
        if "main()" not in source:
            source += "\nmain() {}"
    (path / "test.cj").write_text(source + "\n")
    artifact = path / ("test" if execute else "test.o")
    flags = [] if execute else ["--output-type=obj"]
    rc, out, err = invoke([CJC, *flags, "test.cj", "-o", artifact], path)
    log = out + err
    errors = [s for s in log.splitlines() if s.startswith("error:")]
    if diagnostic is not None:
        require(rc == 1 and any(diagnostic in line for line in errors)
                and "test.cj:" in log and "internal compiler error" not in log.lower(),
                f"{name} wanted diagnostic {diagnostic!r}, got rc={rc}\n{log[:1600]}")
        tag = "OBSERVATION" if name == "varray_equality" else "REJECT"
        return f"{tag} {name} {errors[0]}"
    require(rc == 0 and not errors and artifact.is_file() and artifact.stat().st_size > 0,
            f"{name} failed to compile rc={rc}\n{log[:1600]}")
    if not execute:
        return f"ACCEPT {name}"
    rc, out, err = invoke([artifact], path, timeout=30)
    require(rc == 0, f"{name} execution failed rc={rc}\n{out[-500:]}\n{err[:800]}")
    lines = out.splitlines()
    if name == "locks":
        # Future prints an implementation-dependent stack trace on failure.
        require("IllegalArgumentException: worker" in out+err, "missing worker exception report")
        lines = [line for line in lines if line.startswith("OBS ")]
    expected = oracles[name]
    require(len(lines) == len(expected), f"{name} trace length {len(lines)} expected {len(expected)}")
    diff = {i: pair for i, pair in enumerate(zip(expected, lines), 1) if pair[0] != pair[1]}
    require(diff == KNOWN.get(name, {}), f"{name} changed differences (spec, observed) {diff}")
    result = [f"EXEC {name} {len(lines)-len(diff)}/{len(lines)} lines conform"]
    result += [f"XFAIL W25-01 {name} line {i} spec={a} cjcj={b}" for i, (a, b) in diff.items()]
    return "\n".join(result)


def main():
    sources()
    q = Checks()
    oracles = {f.__name__: f(q) for f in (numeric, options, members, resources, locks, values)}
    oracles["order"] = order(q)
    require(set(oracles) == {*TOPICS, "order"} and q.controls >= 8, "model coverage")
    print(f"Z3 {z.get_version_string()} {q.proofs} UNSAT proofs, {q.controls} SAT controls", flush=True)
    if CJC.is_file() and SDK.is_dir():
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="wave25-spec-", dir=TMP) as tmp:
            work = Path(tmp)
            rc, out, err = invoke([CJC, "-v"], work)
            require(rc == 0 and "(cjcj)" in out+err, f"{CJC} {out+err}")
            print(CJC, (out+err).strip(), flush=True)
            with ThreadPoolExecutor(max_workers=3) as pool:
                for result in pool.map(lambda n: probe(n, oracles, work), [*oracles, *CASES]):
                    print(result, flush=True)
        failures = sum(map(len, KNOWN.values()))
        if "--strict" in sys.argv:
            require(not failures, f"{failures} known nonconforming trace lines")
        print(f"PASS regression suite, {q.proofs} proofs, {q.controls} controls, {len(CASES)} compile probes "
              f"(including one observation), {len(oracles)} executables, "
              f"{sum(map(len, oracles.values()))} trace lines, {failures} XFAIL (W25-01)")
    else:
        print(f"[SKIP] live compiler/SDK unavailable ({CJC}); source anchors, Z3 proofs and controls verified")
        print(f"PASS regression suite, {q.proofs} proofs, {q.controls} controls")


if __name__ == "__main__":
    main()
