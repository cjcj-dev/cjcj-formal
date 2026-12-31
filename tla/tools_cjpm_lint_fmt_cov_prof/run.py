#!/usr/bin/env python3
"""Source-linked SMT obligations, exhaustive transition systems and negative controls.

Run with python3 run.py [--repo /path/to/cjcj-tools]. Requires z3-solver.
See FINDINGS.md for the abstraction boundaries and expected counterexamples.
"""
import argparse
import itertools
import json
import os
import re
from collections import Counter
from pathlib import Path

os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
import z3 as z
from z3 import And, Bool, Bools, If, Implies, Int, Ints, Not, Or, Sum

HERE = Path(__file__).resolve().parent
MAX = 2**63 - 1
U64 = 2**64 - 1
counts = Counter()
source = {}
manifest = json.loads((HERE / "anchors.json").read_text())
rows = manifest["anchors"]


def require(test, why):
    if not test:
        raise AssertionError(why)


def solve(name, premises, property_, *, violation=None, show=()):
    """Reject vacuity, solver unknown/timeouts, and missing negative witnesses."""
    s = z.Solver()
    s.set(timeout=15000)
    s.add(*premises)
    feasible = s.check()
    require(feasible == z.sat, f"{name} has {feasible} premises {s.reason_unknown()}")
    s.add(Not(property_))
    result = s.check()
    if result == z.unknown:
        raise RuntimeError(f"{name} unknown {s.reason_unknown()}")
    if violation:
        require(result == z.sat, f"{name} expected a violation, got {result}")
        values = ", ".join(f"{k}={s.model().eval(v, model_completion=True)}" for k, v in show)
        print(f"  SAT {violation} {name}  {values}")
        counts[violation] += 1
    else:
        if result == z.sat:
            raise AssertionError(f"{name} failed with {s.model()}")
        print(f"  UNSAT negation  {name}")
        counts["proved"] += 1


def violate(name, premises, invariant, *, finding=False, **values):
    solve(name, premises, invariant, violation="finding" if finding else "mutant",
          show=values.items())


def between(x, low, high):
    return And(low <= x, x <= high)


def audit(root, models):
    require(manifest["repo"] == "cjcj-tools", "wrong repository")
    require({r["model"] for r in rows} == {m.__name__ for m in models}, "unlinked model")
    for r in rows:
        path = r["file"]
        require(path not in source and path.startswith("packages/") and ".." not in Path(path).parts,
                f"duplicate or invalid path {path}")
        src = source[path] = (root / path).read_text(encoding="utf-8")
        require(r["symbols"] and r["patterns"], path)
        for name in r["symbols"]:
            pattern = r"\b(?:func|class|let|struct|enum|var|const)\s+" + re.escape(name) + r"\b"
            require(re.search(pattern, src), f"{path} missing declaration {name}")
        for pattern in r["patterns"]:
            require(re.search(pattern, src), f"{path} missing pattern {pattern}")
    new = sum(r["new"] and r["file"].endswith(".cj") for r in rows)
    require(new >= 35, "insufficient newly anchored production sources")
    print(f"Anchors OK  {len(source)} files, {new} new .cj at manifest baseline,"
          f" {sum(len(r['symbols']) for r in rows)} declarations")


def resolution():
    path, git, repo, name, syntax, empty = Bools("path git repo name syntax empty")
    accept = And(Or(path, git, repo), Not(Or(And(path, git), And(path, repo), And(git, repo))),
                 Implies(repo, And(name, syntax, Not(empty))))
    solve("exactly one source and a nonempty valid registry request", [],
          accept == And(Sum([If(b, 1, 0) for b in [path, git, repo]]) == 1,
                        Or(Not(repo), And(name, syntax, Not(empty)))))
    commit, tip, expected, actual = Ints("commit tip expected actual")
    pin, checked = Bools("pinned hasChecksum")
    checkout = If(pin, commit, tip)
    downloaded = Or(Not(checked), expected == actual)
    solve("commit precedence and locked download checksum gate", [downloaded],
          And(Implies(pin, checkout == commit), Implies(checked, expected == actual)))

    # Order embedding of numeric triples. Open endpoints use carry and borrow.
    major, minor, patch = Ints("major minor patch")
    base = MAX + 1
    def rank(a, b, c):
        return (a * base + b) * base + c
    v = rank(major, minor, patch)
    valid = [between(x, 0, MAX) for x in (major, minor, patch)]
    up = If(patch < MAX, v + 1,
            If(minor < MAX, rank(major, minor + 1, 0), rank(major + 1, 0, 0)))
    down = If(patch > 0, v - 1,
              If(minor > 0, rank(major, minor - 1, MAX), rank(major - 1, MAX, MAX)))
    solve("open range normalization, including carry and borrow", valid,
          And(Implies(v < base**3 - 1, up == v + 1), Implies(v > 0, down == v - 1)))
    a, b, c = Ints("major2 minor2 patch2")
    solve("lexicographic version order", valid + [between(i, 0, MAX) for i in (a, b, c)],
          (v < rank(a, b, c)) == Or(major < a, And(major == a, minor < b),
                                     And(major == a, minor == b, patch < c)))

    # Three distinct ascending ranks, one union, one additional constraint.
    vs = Ints("v0 v1 v2")
    low, high, single, floor, ceil, locked = Ints("low high single floor ceil locked")
    hard = Bool("identityLock")
    banned, yanked = Bools("b0 b1 b2"), Bools("y0 y1 y2")
    pre = [0 <= vs[0], vs[0] < vs[1], vs[1] < vs[2], vs[2] < base**3,
           low <= high, floor <= ceil, locked >= -1, Implies(hard, locked >= 0)]
    ok = [And(Or(between(x, low, high), x == single), between(x, floor, ceil),
              Not(ban), Not(yank)) for x, ban, yank in zip(vs, banned, yanked)]
    hit = Or([And(good, locked == x) for x, good in zip(vs, ok)])
    best = -1
    for x, good in zip(vs, ok):
        best = If(good, x, best)
    choice = If(hit, locked, If(hard, -1, best))
    solve("no yanked, banned or incompatible choice", pre,
          (choice != -1) == Or([And(choice == x, good) for x, good in zip(vs, ok)]))
    solve("v0 fallback is maximal, v1 pin cannot drift", pre,
          And(Implies(hit, choice == locked), Implies(And(hard, Not(hit)), choice == -1),
              Implies(And(Not(hit), Not(hard)), And(
                  (choice == -1) == Not(Or(ok)),
                  *[Implies(good, choice >= x) for x, good in zip(vs, ok)]))))
    violate("ignore identity on fallback", pre + [hard, Not(hit), Or(ok)],
            Or(best == -1, best == locked), pin=locked, wrong=best)
    src_match, sum_match = Bools("registryMatches indexChecksumMatches")
    verified = Or(Not(hard), And(choice == locked, src_match, sum_match))
    solve("identity-locked registry result has matching index metadata",
          pre + [verified, choice != -1, hard], And(hit, src_match, sum_match))

    # State search for A -> B. Independent admissible subsets for each A
    # version's requirements on B. A failure bans only the parent just tried.
    cases = backtracks = 0
    for allowed_a, allowed_b, r0, r1, r2 in itertools.product(range(8), repeat=5):
        constraints = [r0, r1, r2]
        left, answer = allowed_a, None
        while left:
            parent = left.bit_length()-1
            avail = constraints[parent] & allowed_b
            if avail:
                answer = (parent, avail.bit_length()-1)
                break
            left &= ~(1 << parent)
            backtracks += 1
        oracle = max(((a, b) for a in range(3) for b in range(3)
                      if allowed_a & (1 << a) and allowed_b & (1 << b)
                      and constraints[a] & (1 << b)), default=None)
        require(oracle == answer, ("backjump", constraints, oracle, answer))
        cases += 1
    counts["machines"] += 1
    print(f"  FSM {cases} dependency problems, {backtracks} parent bans")
    # The decimal grammar itself has no Int64 upper bound.
    decimal = Int("decimal")
    grammar = re.search(r'let FORMAT_OF_VERSION: String = "(.+)"',
                        source["packages/cjpm/src/config/verify.cj"]).group(1).replace("\\\\", "\\")
    require(re.fullmatch(grammar, f"{MAX+1}.0.0"), "version grammar changed")
    violate("F1 decimal component exceeds SingleVersion", [decimal >= 0, decimal <= MAX+1],
            decimal <= MAX, finding=True, major=decimal)


def locks():
    # Integer ranks represent names in lexical order. 0 is a removed duplicate.
    def canonical(seq, dedup):
        data = list(seq)
        for j in range(1, len(data)):
            for k in range(j, 0, -1):
                l, r = data[k-1:k+1]
                data[k-1:k+1] = If(l > r, r, l), If(l > r, l, r)
        if dedup:
            # Compact three sorted names, padding the right side only.
            a, b, c = data
            data = [a, If(a == b, If(a == c, 0, c), b),
                    If(Or(a == b, b == c), 0, c)]
        return data
    names = Ints("n1 n2 n3")
    values = z.Array("payload", z.IntSort(), z.IntSort())
    def serialize(keys):
        return [part for k in canonical(keys, False) for part in (k, values[k])]
    def same(left, right):
        return And([a == b for a, b in zip(left, right)])
    for dedup in (False, True):
        emit = (lambda keys: canonical(keys, True)) if dedup else serialize
        pre = [n > 0 for n in names] + ([] if dedup else [z.Distinct(names)])
        solve("v1 " + ("dependency set" if dedup else "section with payloads") + " permutation independence",
              pre, And([same(emit(names), emit(p)) for p in itertools.permutations(names)]))
    a, b = Ints("keyA keyB")
    solve("v1 duplicate removal preserves unique array order", [a > 0, b > a],
          And(same(canonical([b, a, b], True), [a, b, 0]),
              same(canonical([a, a, b], True), [a, b, 0])))
    legacy, req, script, empty, exists, equal = Bools("legacy req script empty exists equal")
    v1 = Not(And(legacy, Or(Not(req), And(Not(empty), Not(script)))))
    write = Or(Not(exists), Not(equal))
    solve("legacy migration requires both sections, identical bytes skip write", [],
          And(Implies(legacy, v1 == And(req, Or(empty, script))),
              Implies(And(exists, equal), Not(write))))
    violate("iteration order in place of sorted keys", [a > 0, a < b],
            same([a, b], [b, a]), first=a, second=b)


def dag():
    members, build, tests = z.BitVecs("members build tests", 16)
    selected = If(build == 0, members, build)
    checked = If(tests == 0, selected, tests)
    solve("workspace defaults and membership checks preserve test subset",
          [members != 0, build & ~members == 0, checked & ~selected == 0],
          And(checked != 0, checked & ~members == 0, selected & ~members == 0))
    # All directed graphs on four resolved packages, including self-dependencies.
    # Kahn's batch queue vs. independent bitset Warshall transitive closure.
    n, full = 4, 15
    acyclic = steps = 0
    for edges in itertools.product(range(16), repeat=n):
        reach = list(edges)  # edges[i] contains i's prerequisites
        for k in range(n):
            for i in range(n):
                if reach[i] & (1 << k):
                    reach[i] |= reach[k]
        cycle = any(mask & (1 << i) for i, mask in enumerate(reach))
        done = 0
        degree = [mask.bit_count() for mask in edges]
        order = []
        while done != full:
            level = [i for i in range(n) if not done & (1 << i) and degree[i] == 0]
            if not level:
                break
            for i in level:
                require(not edges[i] & ~done, ("premature release", edges, i))
                done |= 1 << i
                order.append(i)
                steps += 1
                for j in range(n):
                    degree[j] -= (edges[j] >> i) & 1
        require((done == full) != cycle, ("cycle verdict", edges, order))
        if done == full:
            acyclic += 1
            # Project combine moves a sink to the end, only if no package imports it.
            for root in range(n):
                if any(mask & (1 << root) for mask in edges):
                    continue
                moved = [i for i in order if i != root] + [root]
                prefix = 0
                for i in moved:
                    require(not edges[i] & ~prefix, ("combine order", edges, root))
                    prefix |= 1 << i
    require(acyclic == 543, "unexpected DAG count")
    counts["machines"] += 1
    print(f"  FSM 65536 graphs, {acyclic} DAGs, {steps} releases")
    a, b, remaining = Ints("depRank userRank remaining")
    solve("strict dependency descent excludes any return path (induction step)",
          [a < b, remaining <= a], remaining < b)
    violate("release with one unmet prerequisite", [remaining >= 0, remaining <= 1],
            remaining == 0, unmet=remaining)


def incremental():
    # Inputs are already computed content hashes and length-framed argv.
    src, argv, tests, old_src, old_argv, old_tests = Ints("src argv tests oldSrc oldArgv oldTests")
    test, legacy = Bools("test legacy")
    hit = And(Not(legacy), src == old_src, argv == old_argv,
              If(test, tests == old_tests, True))
    changed = Or(src != old_src, argv != old_argv, And(test, tests != old_tests))
    solve("legacy, source and option changes invalidate the scan",
          [], Implies(Or(legacy, changed), Not(hit)))
    solve("production scans ignore test-only edits",
          [Not(test), Not(legacy), tests != old_tests, src == old_src, argv == old_argv], hit)
    cli, profile, dep_clean, hash_ok, valid = Bools("cli profile depsClean hashOK validValue")
    clean = And(If(profile, True, cli), dep_clean, hash_ok, valid)
    solve("ordinary task requires enabled incremental mode, unchanged inputs and valid outputs",
          [], Not(clean) == Or(And(Not(cli), Not(profile)), Not(dep_clean), Not(hash_ok), Not(valid)))
    # A changed persistent input in a four-task chain propagates dirty state.
    changed_at = Int("changedAt")
    dirty = [z.BoolVal(False)]
    for j in range(4):
        dirty.append(Not(And(Or(cli, profile), Not(dirty[-1]), j != changed_at, valid)))
    solve("pre-execution transitive invalidation", [between(changed_at, 0, 3), valid, Or(cli, profile)],
          And([dirty[j+1] == (j >= changed_at) for j in range(4)]))
    old_time, time = Ints("oldTime time")
    violate("mtime-only scan reuse", [old_time == time, old_src != src],
            Implies(old_time == time, old_src == src), old=old_src, new=src, stamp=time)
    def frame(args):
        return b"".join(str(len(s)).encode() + b":" + s for s in args)
    alphabet = [b"", b" ", b":", b"a", b"b", b"a b", b"\0", b"1:a"]
    inputs = [v for n in range(4) for v in itertools.product(alphabet, repeat=n)]
    require(len(set(map(frame, inputs))) == len(inputs), "framed argv ambiguity")
    require(frame([b"a b"]) != frame([b"a", b"b"]), "argv boundaries lost")

    # Exhaust all six-step histories. Each edit toggles one of two input
    # versions. A missing output forces a rebuild even after an edit is undone.
    histories = reuses = 0
    for actions in itertools.product(("source", "option", "remove", "build", "clean-build"), repeat=6):
        state, cached, artifact = [0, 0], None, None
        for event in actions:
            if event in ("source", "option"):
                state[int(event == "option")] ^= 1
            elif event == "remove":
                artifact = None
            else:
                fingerprint = frame([str(v).encode() for v in state])
                hit = event == "build" and cached == fingerprint and artifact is not None
                if hit:
                    reuses += 1
                else:
                    cached, artifact = fingerprint, tuple(state)
                require(artifact == tuple(state), ("stale artifact", actions))
        histories += 1
    require(reuses > 0, "no incremental cache hits")
    counts["machines"] += 1
    print(f"  FSM {histories} edit/build histories, {reuses} reuses")


def publication():
    # Quotient by a single watched path. Another path is always a stutter.
    # OS observations are abstracted independently of whether a compiler finished.
    platform = Int("os")
    close_write, directory, sentinel, cjo, regular, exact, backend_seen = Bools(
        "closeWrite directory sentinel cjo regular exact backendSeen")
    take = If(platform == 0, And(close_write, Not(directory)),
              If(platform == 1, And(Not(sentinel), Not(backend_seen)),
                 If(platform == 2, And(Not(sentinel), cjo, Not(backend_seen)), And(sentinel, regular))))
    pending, stopped = Bools("pending stopped")
    published = Int("published")
    callback = And(Not(stopped), pending, exact, take)
    after = published + If(callback, 1, 0)
    rest = And(pending, Not(callback))
    inv = lambda p, n: n == If(p, 0, 1)
    solve("watcher base", [], inv(z.BoolVal(True), z.IntVal(0)))
    solve("watcher step, exactly one pending or published, stop is absorbing",
          [between(platform, 0, 3), inv(pending, published)],
          And(inv(rest, after), between(after, 0, 1),
              Implies(Or(stopped, Not(exact)), after == published),
              Implies(And(callback, platform == 2), And(cjo, Not(sentinel))),
              Implies(And(callback, platform == 0), And(close_write, Not(directory))),
              Implies(And(callback, platform == 1), Not(sentinel)),
              Implies(And(callback, platform == 3), And(sentinel, regular))))
    violate("repeat callback after pending removal", [inv(pending, published), Not(pending),
            take, exact, Not(stopped), platform == 0], published + 1 <= 1, previous=published)


def routing():
    # The published aliases and the actual equality branches are checked independently.
    text = source["packages/cjpm/src/config/wasm_target.cj"]
    groups = ["WASI", "WASIP2", "WASIP3", "JS"]
    literals = dict(re.findall(r'const (WASM_\w+): String = "([^"]+)"', text))
    aliases = {}
    for idx, group in enumerate(groups, 1):
        for spelling in literals[f"WASM_{group}_ALIASES"].split(", "):
            require(spelling not in aliases, "ambiguous alias")
            aliases[spelling] = idx
    actual = {}
    body = text.split("func canonicalWasmTarget(", 1)[1].split("return None", 1)[0]
    for cond, group in re.findall(r"if \((.*?)\) \{\s*return Some\(WASM_(\w+)_TARGET\)", body, re.S):
        for atom in cond.split("||"):
            token = atom.split("==")[1].strip()
            actual[literals.get(token, token.strip('"'))] = groups.index(group) + 1
    require(len(actual) == 10 and actual == aliases, "alias implementation differs from declarations")
    for group in groups:
        name = literals[f"WASM_{group}_TARGET"]
        require(actual[name] == groups.index(group)+1, "canonical target must be a fixed point")
    # 0 host or equivalent, 1..4 supported, 5 unsupported Wasm, 6 foreign native.
    t = Int("target")
    threads, node, adapter, binary, lto, dup, unittest = Bools("threads node adapter binary lto dup unittest")
    wasm = between(t, 1, 4)
    component = Or(t == 2, t == 3)
    cross = And(t != 0, t != 5)
    valid = And(t != 5, Implies(threads, And(cross, wasm, Not(component))))
    build = And(valid, Not(And(wasm, Or(lto, dup))))
    run_cli = And(valid, Or(Not(cross), wasm))
    js = t == 4
    runner = And(Not(component), node, Implies(js, adapter))
    launched = And(run_cli, binary, If(cross, runner, True))
    test_ready = And(valid, Implies(And(cross, wasm), unittest))
    pre = [between(t, 0, 6)]
    solve("host, native cross, unsupported triple, component and Node routes", pre,
          And(launched == And(binary, Or(And(t == 0, Not(threads)),
                                          And(t == 1, node), And(t == 4, node, adapter))),
              Implies(And(build, wasm), Not(Or(lto, dup))),
              Implies(And(test_ready, wasm), unittest),
              Implies(And(build, threads), Or(t == 1, t == 4))))
    # Interned directory components. Host uses no target subdirectory.
    target_dir = If(cross, t, 0)
    test_dir = If(And(cross, wasm), t, 0)
    solve("Wasm test and build select the same non-host directory",
          pre + [wasm, valid], And(test_dir == target_dir, target_dir != 0))
    has_wasm = Bool("hasWasm")
    def append_count(already):
        return If(And(wasm, Not(already)), 1, 0)
    solve("Wasm product suffix is added once", pre + [wasm],
          And(If(has_wasm, 1, 0) + append_count(has_wasm) == 1,
              append_count(Or(has_wasm, append_count(has_wasm) == 1)) == 0))
    violate("treat all Wasm products as Node modules", pre + [run_cli, wasm, binary, node, adapter],
            Not(component), target=t)


def lint():
    def read(name):
        return source[f"packages/cjlint/src/{name}.cj"]
    def inventory(file, key):
        field = re.search(r"let " + key + r"[^=]*= \[([^\]]+)\]", read(file)).group(1)
        return json.loads("[" + field + "]")
    ids = inventory("Reference", "allRuleIds")
    ported = inventory("Rules", "portedRuleIds")
    typed = inventory("TypeRules", "resolvedTypeRuleIds")
    flow = inventory("DataflowRules", "dataflowRuleIds")
    require(len(ids) == len(set(ids)) >= 60 and set(ported + typed + flow) == set(ids),
            "incomplete rule inventory")
    bits = len(ids)
    def bit(key):
        return 1 << ids.index(key)
    def mask(keys):
        return sum(bit(k) for k in set(keys))
    selection = z.BitVec("selection", bits)
    enabled = lambda rid: selection & bit(rid) != 0
    semantic = selection & ~mask(["G.DCL.02", "G.FMT.01"]) != 0
    chir = selection & mask(flow) != 0
    # Link the selector in each guarded call to its handler's diagnostic family.
    # A well-formed run supplies its AST/CHIR. Individual rule predicates are inputs.
    calls = []
    for r in rows:
        for d in r.get("dispatch", []):
            rule = d["id"]
            guard = read(d["guard"])
            pat = (r'if \((?:engine\.)?selected\.contains\("([^"]+)"\)\) \{[^}]*?\b'
                   + re.escape(d["call"]) + r'\(')
            guarded = re.findall(pat, guard)
            require(len(guarded) == 1 and rule.replace(".", "_") in source[r["file"]],
                    f"dispatch drift {rule} {guarded}")
            phase = (And(semantic, chir) if d["guard"] == "DataflowRules" else
                     z.BoolVal(True) if d["call"] == "checkRestrictedSyntax" else semantic)
            calls.append(And(phase, enabled(guarded[0])) == enabled(rule))
    require(len(calls) >= 35, "too few implementation guards")
    solve(f"{len(calls)} guarded calls agree with rule selection over all 60-bit sets", [], And(calls))
    first, second = z.BitVecs("ruleA ruleB", bits)
    solve("duplicate and reordered config entries leave selection unchanged", [],
          ((selection | first) | second | first) == (selection | second | first))
    # UTF-8 scalar decode for a single multibyte sequence.
    lead, tail, avail = Ints("firstByte secondByte available")
    width = If(between(lead, 194, 223), 2, If(between(lead, 224, 239), 3,
               If(between(lead, 240, 244), 4, 0)))
    good = And(width > 0, width <= avail, between(tail, 128, 191),
               Not(Or(And(lead == 224, tail < 160), And(lead == 237, tail >= 160),
                      And(lead == 240, tail < 144), And(lead == 244, tail >= 144))))
    solve("UTF-8 rejects truncation, surrogate and out-of-range prefixes",
          [good], And(avail >= 2, Implies(lead == 237, tail < 160), Implies(lead == 244, tail < 144)))
    obj, array, strings, unknown, frontend, bad, exception = Bools(
        "object array strings unknown frontend badEncoding exception")
    config_ok = And(obj, array, strings, Not(unknown))
    encoding_rule = enabled("G.FMT.01")
    abort = Or(exception, Not(config_ok), And(bad, Not(encoding_rule)))
    code = If(abort, 1, If(Or(And(bad, encoding_rule), Not(frontend)), 1, 0))
    issues = Int("reported")
    solve("normal invocation exit status is independent of findings", [issues >= 0],
          (code == 0) == And(config_ok, Not(exception), Not(bad), frontend))
    violate("exit 1 on every diagnostic", [code == 0, issues > 0], If(issues > 0, 1, 0) == code,
            findings=issues, correct=code)

    line, start, end = Ints("line start end")
    matched, excluded, input_file = Bools("matched excluded inputFile")
    retain = And(input_file, Not(excluded),
                 Not(And(matched, Or(line == start, And(end > 0, line > start, line < end)))))
    solve("ignore intervals are half-open with a single-line fallback",
          [input_file, Not(excluded), matched, line > 0, start > 0],
          Not(retain) == between(line, start, If(end > start, end-1, start)))

    # Set of nonzero keys, represented pointwise at an arbitrary key. Prove
    # an induction step for a stream of findings and separately check tie order.
    key, k1, k2 = Ints("key k1 k2")
    zeros = Bools("zero1 zero2")
    seen = z.Array("seen", z.IntSort(), z.BoolSort())
    def consume(table, k, zero):
        return (If(zero, table, z.Store(table, k, True)), Or(zero, Not(table[k])))
    t1, out1 = consume(seen, k1, zeros[0])
    t2, out2 = consume(t1, k2, zeros[1])
    solve("dedup step, no duplicate at nonzero point, zero points survive", [],
          And(t1[key] == Or(seen[key], And(key == k1, Not(zeros[0]))),
              Implies(And(k1 == k2, Not(Or(zeros))), Not(out2)),
              Implies(zeros[1], out2), Implies(And(k1 != k2, Not(seen[k2])), out2)))
    # Exercise the actual length-prefixed key format with paths and descriptions
    # containing separators, different end positions and the zero-point bypass.
    def normalize(items):
        kept, seen_keys = [], set()
        for index, item in enumerate(items):
            fid, path, row, col, message, end = item
            zero = (fid, row, col) == (0, 0, 0)
            key = f"{fid}/{len(path.encode())}:{path}/{row}/{col}/{message}"
            if not zero:
                if key in seen_keys:
                    continue
                seen_keys.add(key)
            rank = (0, -index) if zero else (1, fid, path, row, col, -index)
            kept.append((rank, item))
        return [item for _, item in sorted(kept)]
    x = (1, "a/中.cj", 4, 2, "one: /", 8)
    y = (*x[:4], "two", 9)
    other_path = (1, "b/中.cj", *x[2:])
    zero = (0, "-", 0, 0, "unknown", 0)
    require(normalize([x, y, (*x[:-1], 17), zero, other_path, zero]) ==
            [zero, zero, y, x, other_path], "dedup and ordering contract")
    require(normalize(normalize([x, y])) == [x, y] != normalize([x, y]), "tie witness")
    # Compare-by-position with descending insertion index reverses a tie on each pass.
    i, j = Ints("firstIndex secondIndex")
    violate("F2 re-normalizing a positional tie reverses it", [i == 0, j == 1, k1 != k2,
            Not(Or(zeros)), out1, out2], If(j > i, k2, k1) == If(j > i, k1, k2),
            finding=True, first=k1, second=k2)


def formatter():
    # Interned (kind, tokenKey) pairs, normalized comment keys and AST kinds
    # are three separate sequences. None of the sequences includes trivia gaps.
    seq = z.SeqSort(z.IntSort())
    before, after, c0, c1, ast, parsed = z.Consts("tokens rendered comments rc tree rt", seq)
    valid, checked, utf8 = Bools("valid checked utf8")
    accept = And(utf8, valid, checked, ast == parsed, before == after, c0 == c1)
    emitted = If(accept, after, before)
    solve("arbitrary-length reparse guard preserves token and comment projections", [],
          And(emitted == before, If(accept, c1, c0) == c0, If(accept, parsed, ast) == ast))
    violate("accept on token count alone", [z.Length(before) == 1, z.Length(after) == 1],
            after == before, old=before, new=after)
    # Stable document fragment. Gaps: 0 tight, 1 space, 2 newline, 3 blank line.
    # Mode: adjacent punctuation, space, hard, soft group, line-sensitive, blank.
    # A preserved break in the last-but-one mode is sticky on reparse.
    def step(mode, gap, col, size, suffix, width, indent, token_width):
        flat = size + suffix <= width - col
        out = If(mode == 0, 0, If(mode == 1, 1, If(mode == 2, 2,
                 If(mode == 3, If(flat, 1, 2), If(mode == 4, If(gap >= 2, 2, 1), 3)))))
        return out, If(out >= 2, indent, col + out) + token_width
    m, gap, col, size, suffix, width, indent, length = Ints("mode gap col size suffix width indent length")
    pre = [between(m, 0, 5), between(gap, 0, 3), col >= 0, size >= 0, suffix >= 0,
           width > 0, indent >= 0, length > 0]
    out, next_col = step(m, gap, col, size, suffix, width, indent, length)
    again, twice_col = step(m, out, col, size, suffix, width, indent, length)
    solve("two-pass layout induction step with equal incoming columns", pre,
          And(again == out, twice_col == next_col, next_col >= 0, between(out, 0, 3)))
    # Compose the transitions with independent original gaps. The second pass
    # recomputes every column, including the width decisions after a line break.
    modes, gaps, lengths = (Ints(" ".join(f"{k}{i}" for i in range(4))) for k in ("m", "g", "n"))
    def fmt(xs):
        result, column = [], 0
        for i, (mode, g, length) in enumerate(zip(modes, xs, lengths)):
            decision, column = step(mode, g, column, length + 1, Sum(lengths[i+1:]),
                                    width, indent, length)
            result.append(decision)
        return result
    once = fmt(gaps)
    twice = fmt(once)
    solve("fmt(fmt(x)) == fmt(x), four gaps with stable document structure",
          [width > 0, indent >= 0] + [between(x, 0, 5) for x in modes] +
          [between(g, 0, 3) for g in gaps] + [n > 0 for n in lengths],
          And([a == b for a, b in zip(once, twice)]))
    violate("toggle a line break on each pass", [between(gap, 1, 2)],
            3 - (3 - gap) == 3 - gap, original=gap, once=3-gap, twice=gap)
    # Exact characters for a second small fragment. Retokenize rendered text
    # with a separate lexer so token fusion or missing punctuation are visible.
    lex = re.compile(r"[A-Za-z]+|[(),]")
    def format_call(text):
        matches = list(lex.finditer(text))
        f, op, x, comma, y, close = [match.group() for match in matches]
        # separateLines(call.args) and closing delimiter on its own line.
        def broken(i, j):
            return "\n" in text[matches[i].end():matches[j].start()]
        forced = broken(2, 4) and broken(4, 5)
        start, middle, finish = ("\n    ", "\n    ", "\n") if forced else ("", " ", "")
        return f + op + start + x + comma + middle + y + finish + close + "\n"
    example = ("f", "(", "left", ",", "right", ")")
    cases = 0
    for whitespace in itertools.product(["", " ", "\t", "\r\n"], repeat=7):
        raw = "".join(g+t for g, t in zip(whitespace, example)) + whitespace[-1]
        rendered = format_call(raw)
        require(tuple(lex.findall(rendered)) == example and format_call(rendered) == rendered,
                ("call layout", raw))
        cases += 1
    counts["machines"] += 1
    print(f"  FSM {cases} wide call layouts, exact retokenization and second pass")

    # A width-dependent fill can change the parser's forcedList classification.
    # Four FillItems for '(x, abcdefgh)' at column 5, indent 4, no suffix.
    # Enumerate every break vector. Minimize overflow, then penalty, then lines.
    def cost(breaks, w):
        col, overflow = 6, 0  # '    f('
        for i, (indentation, item_width) in enumerate(((8, 2), (8, 8), (4, 1))):
            if breaks[i]:
                overflow += If(col > w, col - w, 0)
                col = indentation
            elif i == 1:
                col += 1
            col += item_width
        overflow += If(col > w, col - w, 0)
        penalty = sum(p for p, br in zip((60, 30, 60), breaks) if br)
        return overflow, penalty, 1+sum(breaks)
    w = Int("lineLimit")
    plans = list(itertools.product((False, True), repeat=3))
    costs = [cost(plan, w) for plan in plans]
    # Unique optimum, so no tie rule is needed for this witness.
    best = []
    for i, (overflow, price, lines_used) in enumerate(costs):
        best.append(And([Or(overflow < ov, And(overflow == ov, (price, lines_used) < (penalty, num)))
                         for j, (ov, penalty, num) in enumerate(costs) if j != i]))
    plan = [Or([win for win, candidate in zip(best, plans) if candidate[k]]) for k in range(3)]
    # The first layout splits the arguments and separates ')' so reparse forces
    # all three breaks, including the previously unbroken first separator.
    forced = And(plan[1], plan[2])
    stable = And([If(forced, True, br) == br for br in plan])
    solve("unique width-16 fill optimum keeps the first argument inline", [w == 16],
          And(Or(best), Not(plan[0]), plan[1], plan[2]))
    violate("F8 fill changes call classification on reparse", [w == 16, Or(best)],
            stable, finding=True, width=w, opening=plan[0], comma=plan[1], closing=plan[2])
    require(format_call("f(x,\n        abcdefgh\n    )").startswith("f(\n"),
            "forced-list classification")


def coverage():
    # Each line goes through a priority join. Count the final unique line once.
    # 0 absent, 1 noncode, 2 uncovered, 3 covered.
    def join(a, b):
        return If(Or(a == 3, b == 3), 3, If(Or(a == 2, b == 2), 2,
                  If(Or(a == 1, b == 1), 1, 0)))
    a, b, c = Ints("a b c")
    solve("line merge is associative, commutative and idempotent",
          [between(x, 0, 3) for x in (a, b, c)],
          And(join(a, b) == join(b, a), join(a, a) == a,
              join(a, join(b, c)) == join(join(a, b), c), join(a, b) >= a))
    n, delta = Ints("hits delta")
    sat = If(n > MAX - delta, MAX, n + delta)
    solve("nonnegative branch saturation preserves the hit predicate",
          [between(n, 0, MAX), between(delta, 0, MAX)],
          And(between(sat, n, MAX), (sat > 0) == Or(n > 0, delta > 0)))
    short_opt, long_opt, branch, shared = Bools("shortB longB branch overlap")
    total, covered = Ints("total covered")
    enabled = And(Not(shared), Or(Not(branch), short_opt, long_opt))
    eligible = And(enabled, Or(branch, join(a, b) >= 2))
    hit = And(enabled, If(branch, sat > 0, join(a, b) == 3))
    t = total + If(eligible, 1, 0)
    h = covered + If(hit, 1, 0)
    solve("coverage base", [], between(z.IntVal(0), 0, 0))
    solve("line and branch counting step, excluded data leaves counters unchanged",
          [between(covered, 0, total), total < MAX, between(n, 0, MAX), between(delta, 0, MAX)],
          And(between(h, 0, t), t <= MAX, Implies(Not(enabled), And(h == covered, t == total))))
    x, y = Ints("fileCovered fileTotal")
    solve("root report sums preserve bounds",
          [between(covered, 0, total), between(x, 0, y), total + y <= MAX],
          between(covered + x, 0, total + y))
    # Rounded tenths: admit either tie rule by bounding the error to half a unit.
    q = Int("tenths")
    rounded = If(Or(total == 0, covered == 0), q == 0,
                 z.Abs(2 * (1000*covered - q*total)) <= total)
    solve("zero-default and rounded mathematical ratio in [0,100] percent",
          [between(covered, 0, total), total <= MAX, rounded], between(q, 0, 1000))
    violate("count executions instead of hit branches", [total == 0, covered == 0, between(n, 1, MAX)],
            covered + n <= total + 1, executions=n)


def fold():
    n, delta, m = Ints("samples increment laterSamples")
    cap = 2**32 - 1
    wire = lambda v: If(v > cap, cap, v)
    plus = lambda a, b: If(a > U64 - b, U64, a+b)
    solve("sample writer clamp and repeated-record aggregation are monotone",
          [between(n, 0, m), m <= U64, between(delta, 0, U64)],
          And(wire(n) <= wire(m), between(plus(delta, wire(n)), delta, U64),
              plus(delta, wire(n)) <= plus(delta, wire(m))))
    # Induction at an arbitrary node in the reversed (root-first) stack trie.
    # A sample visits either no child here or exactly one child.
    root, parent, children, child = Ints("total parent sumChild child")
    visit, descend, chosen = Bools("visit descend chosen")
    inv = lambda r, p, s, c: And(between(c, 0, s), s <= p, p <= r, r <= U64)
    solve("empty flame trie", [], inv(0, 0, 0, 0))
    p2, s2, c2 = [value + If(flag, delta, 0)
                  for value, flag in [(parent, visit), (children, descend), (child, chosen)]]
    solve("trie step preserves monotonicity and child mass at every prefix",
          [inv(root, parent, children, child), between(delta, 0, U64-root),
           Implies(chosen, descend), Implies(descend, visit)],
          And(inv(root+delta, p2, s2, c2), p2 >= parent, s2 >= children, c2 >= child))
    violate("increment child twice", [child == parent, parent >= 0, delta > 0, parent+2*delta <= U64],
            child+2*delta <= parent+delta, weight=delta)
    # Independent weighted-stream machine, leaf first on input.
    stacks = [s for length in (1, 2, 3) for s in itertools.product("ab", repeat=length)]
    cases = 0
    for stream in itertools.product(stacks, repeat=3):
        tree = Counter()
        for weight, stack in enumerate(stream, 1):
            old = tree.copy()
            path = stack[::-1]
            for depth in range(len(path)+1):
                tree[path[:depth]] += weight
            for key in tree:
                expected = sum(i for i, s in enumerate(stream[:weight], 1) if s[::-1][:len(key)] == key)
                require(old[key] <= tree[key] == expected, (stream, key))
        cases += 1
    counts["machines"] += 1
    print(f"  FSM {cases} weighted stack streams with independent prefix sums")
    # Flat report: per-occurrence children with a single-frame subtraction.
    depth, occurrences = Ints("depth occurrences")
    contribution = n * occurrences - If(depth == 1, n, 0)
    flat_pre = [between(n, 1, cap), between(occurrences, 1, depth), depth <= 3]
    solve("flat contributions never decrease for representable totals", flat_pre, contribution >= 0)
    violate("F3 repeated symbol exceeds sample mass", flat_pre + [depth == 2, n == 1],
            contribution <= n, finding=True, frames=occurrences, children=contribution, total=n)
    violate("F4 singleton omitted from inclusive count", flat_pre + [depth == 1, n == 1],
            contribution >= n, finding=True, children=contribution, self=n)


def lines():
    # Mapping union for repeated records with optional path (0 absent).
    name, other, path, newpath = Ints("name other path newpath")
    ok = And(name == other, Or(path == newpath, path == 0, newpath == 0))
    merged = If(newpath == 0, path, newpath)
    solve("compatible paths merge in either order without erasing detail",
          [ok], And(merged == If(path == 0, newpath, path), Implies(path != 0, merged == path)))
    # Wire order follows Cursor.number(4). JNI stores the low 32 bits in Java int.
    bytes_ = [z.BitVec(f"octet{i}", 8) for i in range(4)]
    word = z.BitVecVal(0, 64)
    for b in bytes_:
        word = (word << 8) | z.ZeroExt(56, b)
    wire = z.Concat(*bytes_)
    java = z.Extract(31, 0, word)
    solve("big-endian frame decoding and Java line equality in signed range",
          [z.ULT(wire, 2**31)], And(word == z.ZeroExt(32, wire), z.SignExt(32, java) == word))
    violate("F5 unsigned frame line outside Java int range", [wire == 2**31],
            z.SignExt(32, java) == word, finding=True, wire=word, java=z.BV2Int(java, is_signed=True))
    tid, owner, depth, slot = Ints("thread localThread depth slot")
    found, resolves = Bools("frameFound objectFound")
    local = And(found, resolves, tid == owner, slot == depth)
    solve("JNI locals stay at original trace depth even after a skipped frame",
          [depth > 0, slot >= 0], Implies(local, And(owner == tid, slot != depth-1)))

    # For a syntactically matched single frame, a nonzero decimal location is
    # unchanged. -1 means omitted, -2 means the frame is filtered, -3 aborts.
    line, file, mapped_path = Ints("line file mappedPath")
    matched, mapped, filtered, demangled = Bools("matched mapped filtered demangled")
    lookup = And(matched, mapped)
    output = If(Not(lookup), line, If(filtered, -2, If(Not(demangled), -3, If(line == 0, -1, line))))
    result_path = If(And(lookup, file == 0), mapped_path, file)
    solve("trace location mapping, passthrough, filter and zero-line suppression", [line >= 0],
          And(Implies(Not(lookup), And(output == line, result_path == file)),
              Implies(And(lookup, filtered), output == -2),
              Implies(And(lookup, Not(filtered), demangled),
                      And((output == -1) == (line == 0), Implies(line > 0, output == line),
                          Implies(file != 0, result_path == file),
                          Implies(file == 0, result_path == mapped_path)))))
    # cjd consumer contract only. There is no cjd implementation in this tree.
    size = Int("sourceLines")
    index = output-1
    solve("cjd contract: one-based positive line to zero-based row and back",
          [between(output, 1, size)], And(between(index, 0, size-1), index+1 == line))
    violate("zero-based consumer off by one", [size > 0, output == size],
            between(output, 0, size-1), lines=size, row=output)
    exact, stripped = Ints("exact stripped")
    underscore = Bool("underscore")
    key_result = If(underscore, stripped, exact)
    violate("F6 underscore removal hides exact mapping", [underscore, exact == 1, stripped == 0],
            key_result == exact, finding=True, exact=exact, lookup=key_result)
    # Byte transition system for line delimiters, ignoring a final empty field.
    def logical(data):
        return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")
    def split(data):
        return data.replace(b"\r", b"").split(b"\n")
    for chunks in itertools.product([b"A", b"B", b"\n", b"\r\n"], repeat=5):
        data = b"".join(chunks)
        require(logical(data) == split(data), data)
    counts["machines"] += 1
    cr, lf, crlf = Ints("bareCR LF CRLF")
    violate("F7 bare CR merges adjacent frames", [cr == 1, lf == 0, crlf == 0],
            1+lf+crlf == 1+lf+crlf+cr, finding=True, actual=1+lf+crlf, expected=1+lf+crlf+cr)
    require(split(b"A\rB") == [b"AB"], "bare CR witness")
    print("  FSM 1024 LF/CRLF streams")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(os.environ.get(
        "CJCJ_TOOLS_ROOT", "/root/cj_build/wt_010_tools")))
    args = parser.parse_args()
    models = [resolution, locks, dag, incremental, publication, routing, lint, formatter, coverage, fold, lines]
    audit(args.repo, models)
    for model in models:
        print(f"\n[{model.__name__}]")
        model()
    require(counts["mutant"] >= 6 and counts["finding"] == 8 and counts["machines"] == 6,
            "missing expected checks")
    print(f"\nPASS  {counts['proved']} SMT proofs, {counts['machines']} finite machines,"
          f" {counts['mutant']} killed mutants, {counts['finding']} expected discrepancy witnesses")


if __name__ == "__main__":
    main()
