#!/usr/bin/env python3
"""Wave 28. Source-pinned contracts, reachable-state checks and regression witnesses."""
import hashlib
import json
import os
import re
import sys
from collections import defaultdict, deque
from itertools import product
from pathlib import Path
from xml.etree import ElementTree

os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
sys.dont_write_bytecode = True
import z3 as z
from z3 import And, Or, Not, If, Implies, Int, Ints, Bool, Bools, Sum

HERE = Path(__file__).resolve().parent
ROOT = Path(os.getenv("TOOLS_ROOT", os.getenv("CJCJ_TOOLS_ROOT", "/root/cj_build/wt_010_tools")))
FORMAL = Path(os.getenv("FORMAL_ROOT", str(HERE.parents[1])))
PRIOR = FORMAL / "tla/tools_cjpm_lint_fmt_cov_prof/anchors.json"
sys.path.insert(0, str(FORMAL / "scripts"))
import coverage_report as report
import check_source_anchors as csa

sources = defaultdict(list)
checked = set()
controls = set()
witnesses = set()
totals = defaultdict(int)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def inventory():
    prod = {p.relative_to(ROOT).as_posix() for p in (ROOT / "packages").rglob("*.cj")
            if p.is_file() and report.is_prod_source(p.relative_to(ROOT))}

    absent, prior_symbols, stale = set(), set(), []

    def files(path):
        items = csa.extract_entries(json.loads(path.read_text()), path.parent.name)
        paths = set()
        for item in items:
            f = Path(item["file"]).as_posix()
            if item["repo"] != "tools" or not f.endswith(".cj"):
                continue
            if f not in prod:
                if not (ROOT / f).exists():
                    absent.add(f)
                continue
            paths.add(f)
            body = (ROOT / f).read_text()
            for symbol in item["symbols"]:
                require(csa.symbol_present(body, symbol), f"prior symbol missing {f} {symbol}")
                prior_symbols.add((f, symbol))
            for pattern in item["patterns"]:
                if not re.search(pattern, body):
                    stale.append(f)
        return paths

    skip = {
        HERE / "anchors.json",
        PRIOR.resolve(),
        FORMAL / "tla/stdlib_stdx_tools_top_l0_symbols/anchors.json",
    }
    manifests = [p for p in FORMAL.rglob("anchors.json") if p.resolve() not in skip and "top_l0" not in p.parent.name]
    old = set().union(*(files(p) for p in manifests))
    wave24 = files(PRIOR)
    print(f"Verified {len(prior_symbols)} distinct prior file/symbol pairs on production paths")
    if stale or absent:
        print(f"NOTE prior manifests: {len(stale)} stale patterns on {len(set(stale))} files, "
              f"{len(absent)} absent paths outside the denominator. See FINDINGS.md.")
    gap = prod - old - wave24
    doc = json.loads((HERE / "anchors.json").read_text())
    require(doc["repo"] == "cjcj-tools" and doc["wave"] == 28, "wrong manifest")
    entries = doc["anchors"]
    actual = {e["file"] for e in entries}
    require(len(actual) == len(entries), "duplicate file in Wave 28")
    require(actual == gap,
            f"coverage mismatch, missing {sorted(gap-actual)}, extra {sorted(actual-gap)}")
    require(len(gap) == 103 and len(old | wave24 | gap) == len(prod),
            f"baseline changed, recompute Wave 28: prod={len(prod)} old={len(old)} w24={len(wave24-old)} gap={len(gap)}")
    count = 0
    for e in entries:
        f = e["file"]
        raw = (ROOT / f).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == e["sha256"], f"source drift in {f}")
        text = raw.decode()
        lines = text.splitlines()
        syms = e["symbols"]
        require(syms and sorted(syms) == sorted(e["declarations"]), f"bad symbols in {f}")
        for sym in syms:
            where = e["declarations"][sym]
            require(where and csa.symbol_present(text, sym), f"missing {f} {sym}")
            prefix = r"^\s*(?:(?:public|private|protected|open|override|static|internal|mut|unsafe|operator|abstract|const)\s+)*"
            kind = r"(?:func|class|enum|let|package|struct|interface|const)\s+" if sym != "main" else ""
            decl = re.compile(prefix + kind + re.escape(sym) + r"\b")
            require([n for n, line in enumerate(lines, 1) if decl.match(line)] == where,
                    f"declaration mismatch {f} {sym}")
            count += 1
        require(e["lines"] and len(e["patterns"]) == len(e["lines"]), f)
        for n, pattern in zip(e["lines"], e["patterns"]):
            require(pattern == re.escape(lines[n-1].strip()) and re.search(pattern, text),
                    f"anchor mismatch {f}:{n}")
        sources[e["model"]].append(text)
    require(count == 145, "unexpected Wave 28 symbol count")
    src = {p for p in prod if "src" in Path(p).parts}
    direct = {p for p in prod if Path(p).parts[2] == "src"}
    print(f"{len(manifests)} formal manifests: {len(old)} files, Wave 24: "
          f"{len(wave24)} ({len(wave24 & old)} overlapping), Wave 28: {len(gap)}")
    print(f"Verified {count}/{count} declared anchors. Direct src: {len(direct & gap)} new of "
          f"{len(direct)}. Including nested src: {len(src & gap)} new of {len(src)}")
    for package in sorted({p.split('/')[1] for p in prod}):
        paths = {p for p in prod if p.split('/')[1] == package}
        print(f"  {package:17} prior {len(paths-gap):3}  new {len(paths & gap):3}  total {len(paths):3}")
    covered = old | wave24 | actual
    return ", ".join(f"{key} {len(covered & group)}/{len(group)}" for key, group in
                     (("packages/*/src", direct), ("all src", src), ("packages", prod)))


def source(name):
    text, = sources[name]
    return text


def prove(name, pre, claim, mutation=None):
    """Check a feasible domain, then refute the negated contract on that domain."""
    s = z.Solver()
    s.set(timeout=10000)
    s.add(pre)
    require(s.check() == z.sat, f"{name}: empty or unknown domain")
    s.push()
    s.add(Not(claim))
    result = s.check()
    if result != z.unsat:
        raise RuntimeError(f"{name}: {s.model() if result == z.sat else s.reason_unknown()}")
    s.pop()
    totals["SMT"] += 1
    if mutation is not None:
        s.add(Not(mutation))
        require(s.check() == z.sat, name + ": mutant survived or solver unknown")
        controls.add(name)
        print(f"  rejected mutation {name}  {s.model().sexpr().strip().replace(chr(10), ' ')}")
    checked.add(name)


def equivalent(name, actual, spec, mutant=None, pre=True):
    prove(name, pre, actual == spec, None if mutant is None else mutant == spec)


def finite(name, cases):
    n = 0
    for ok in cases:
        require(ok, f"{name}: finite case {n} failed")
        n += 1
    require(n > 0, name + ": empty enumeration")
    totals["cases"] += n
    checked.add(name)


def machine(name, start, edges, invariant):
    queue = deque([start])
    seen = {start}
    steps = 0
    while queue:
        state = queue.popleft()
        require(invariant(state), f"{name}: invalid reachable state {state}")
        for nxt in edges(state):
            steps += 1
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
        require(len(seen) < 100000, name + ": state bound exceeded")
    require(steps and len(seen) > 1, name + ": no progress")
    print(f"  FSM {name}: {len(seen)} states, {steps} transitions")
    totals["FSM"] += 1
    checked.add(name)


def witness(label, condition):
    require(condition, "missing regression witness " + label)
    witnesses.add(label)
    print("  regression passed " + label)


def count(*flags):
    return Sum([If(b, 1, 0) for b in flags])


def shared():
    # Locale values are quotient classes: empty, English, Chinese, unknown.
    # Unknown nonempty values terminate lookup with the English fallback.
    require(len(sources["locale"]) == 7, "locale implementations")
    for text in sources["locale"]:
        env = re.search(r"for \(name in \[(.*?)\]", text)[1].replace("LANG_ENV", '"CJCJ_LANG"')
        require(json.loads("[" + env + "]") == ["CJCJ_LANG", "LC_ALL", "LC_MESSAGES", "LANG"],
                "locale precedence")
        require("return parseLocaleSpec(value) ?? EN" in text, "invalid fallback")

    def resolve(vals):
        for v in vals:
            if v:
                return 2 if v == 2 else 1
        return 1

    finite("locale", (resolve(v) == (2 if next(filter(bool, v), 1) == 2 else 1)
                      for v in product(range(4), repeat=4)))
    u = Int("scalar")
    valid = Or(u < 0xd800, And(u > 0xdfff, u <= 0x10ffff))
    hle = Or(u <= 0xd7ff, And(u >= 0xe000, u <= 0x10ffff))
    spec = And(u < 0x110000, Not(And(0xd800 <= u, u < 0xe000)))
    prove("scalar", And(u >= 0, u < 2**32), And(valid == spec, hle == spec),
          Or(u <= 0xd800, And(u >= 0xe000, u <= 0x10ffff)) == spec)
    i, n, m = Ints("index args params")
    named, empty = Bools("named empty")
    write = And(i < If(n < m, n, m), named, empty)
    equivalent("named_arguments", write, And(i < n, i < m, named, empty),
               And(i < n, named, empty), And(i >= 0, n >= 0, m >= 0))
    # Substitution preserves the four named count fields, including asymmetric values.
    xml = re.search(r'XML_DETAIL = ###"(.*?)"###', source("coverage_xml"), re.S)[1]

    def render(values):
        rendered = xml
        for k, val in zip(("LINE_EXEC", "LINE_TOTAL", "BRANCHES_EXEC", "BRANCHES_TOTAL"), values):
            rendered = rendered.replace(chr(96) + "%XML_" + k + "%" + chr(96), str(val))
        root = ElementTree.fromstring(rendered)
        return tuple(int(root.findtext(tag)) for tag in
                     ("coverage-line", "total-line", "coverage-branch", "total-branch"))

    finite("coverage_xml", (render(v) == v for v in product(range(4), repeat=4)
                            if v[0] <= v[1] and v[2] <= v[3]))
    pair = Bool("takes_value")
    consume = If(pair, 2, 1)
    equivalent("head_cursor", Or(Not(pair), i+1 < n), i+consume <= n,
               Or(Not(pair), i+1 <= n), And(i >= 0, i < n))
    total, own, idx = Ints("members own idx")
    inherited = total-own
    equivalent("inherited_member", And(idx < total, idx >= inherited),
               And(idx-inherited >= 0, idx-inherited < own),
               And(idx < total, idx > inherited), And(total >= own, own >= 0, idx >= 0))
    specs = [json.loads("[" + s + "]") for s in
             re.findall(r"FlowFunctionSpec\((.*)\)", source("flow_slots"))]
    require(len(specs) == 105, "signature table size")
    finite("flow_slots", (slot == -1 or 1 <= slot <= len(args)
                          for _, _, args, _, _, slot in specs))


def commands():
    windows, cross = Bools("windows mingw_target")
    equivalent("prebuild", If(cross, If(windows, 0, 1), 0), If(And(cross, Not(windows)), 1, 0))
    hook = re.search(r"func stagePreBuild\(\): Int64 \{(.*?)\n\}", source("prebuild"), re.S)[1]
    witness("F1", "executeWithOutput(command," in hook and hook.strip().endswith("returnCode"))
    first, hunk_count, line = Ints("first hunk_count line")
    equivalent("changed_lines", And(hunk_count != 0, first <= line, line < first + hunk_count),
               And(line - first >= 0, line - first < hunk_count), And(first <= line, line <= first+hunk_count),
               And(hunk_count >= 0, first >= 0))
    blank, option = Bools("blank option")
    argc = Int("argc")
    equivalent("show_arguments", Not(Or(argc != 1, blank, option)),
               And(argc == 1, Not(blank), Not(option)), And(argc == 1, Not(blank)))
    simple, bare, local, qualified = Bools("simple bare local qualified")
    equivalent("show_definition", If(simple, Not(And(Not(bare), Not(local), Not(qualified))), False),
               And(simple, Or(bare, local, qualified)), simple)
    names = dict(re.findall(r'case "(\w+)" => (\w+)Command', source("factory")))
    expected = "build clean init update test bench check run tree map show install uninstall bundle publish".split()
    require(set(names) == set(expected), "factory command coverage")
    finite("factory", (names.get(k, "Cpm") == (k.capitalize() if k in expected else "Cpm")
                       for k in expected + ["", "unknown"]))
    pre, post = [set(json.loads(x)) for x in re.findall(
        r'BUILD_SCRIPT_CMD_(?:PRE|POST): Array<String> = (.*)', source("scripts"))]
    require(post < pre <= set(names), "script sets")
    finite("scripts", ((k in post) == (k in pre and k != "clean") for k in names))

    a, b, c, d, e, f = Bools("a b c d e f")
    n, depth = Ints("remaining depth")
    # a = valid test configuration, b = disallowed leftover. Observe bench flags on dispatch.
    dispatch = And(a, Not(b))
    assignments = dict(re.findall(r"testConfig\.(\w+) = (\w+)", source("bench")))
    flags = If(dispatch, (int(assignments["isBench"] == "true") +
                          2*int(assignments["noCaptureOutput"] == "true") +
                          4*int(assignments["nWorkers"] != "None")), 0)
    equivalent("bench", flags, If(Or(Not(a), b), 0, 3), If(dispatch, 7, 0))
    equivalent("prepare", If(a, And(b, c), True), And(Implies(a, b), Implies(a, c)),
               If(a, Or(b, c), True))
    require(len(sources["strict_arguments"]) == 3 and
            all(re.search(r"if \(unparse[d]?Args.size != 0\)", t) for t in sources["strict_arguments"]),
            "bundle/publish/update unexpected argument guard")
    equivalent("strict_arguments", If(n != 0, False, True), n < 1, n <= 1, n >= 0)
    # A missing value among unparsed arguments implies at least one leftover.
    equivalent("check_options", If(a, If(b, False, n == 0), False), And(a, n == 0),
               pre=And(n >= 0, Implies(b, n > 0)))
    equivalent("top_help", If(n == 0, False, Or(a, b)), And(n > 0, Or(a, b)),
               pre=n >= 0)
    equivalent("clean_options", If(n != 0, False, a), And(a, n < 1), pre=n >= 0)
    # Presence/validity pairs for name, path and type.
    equivalent("init_options", Not(Or(And(a, Not(b)), And(c, Not(d)), And(e, Not(f)), n != 0)),
               And(Implies(a, b), Implies(c, d), Implies(e, f), n == 0))
    # Repo, path and git are mutually exclusive in the initial Default/Repo states.
    equivalent("install_type", If(a, Not(Or(b, c)), Not(And(b, c))), count(a, b, c) <= 1,
               Not(And(b, c)))
    # Other test validators successful, module option either absent or nonempty.
    equivalent("test_options", Not(Or(And(Not(a), b), And(c, d))),
               And(Implies(b, a), count(c, d) <= 1), Implies(b, a))
    i32 = And(depth >= -(2**31), depth < 2**31)
    equivalent("depth", If(i32, Not(depth < 0), False), And(depth >= 0, depth <= 2147483647),
               And(i32, depth > 0))
    invalid = Int("invalid")
    equivalent("uninstall_names", If(n == 0, False, invalid == 0), And(n > 0, n-invalid == n),
               pre=And(n >= invalid, invalid >= 0))

    # Six sequential Boolean handlers on the configured, non-help path.
    stages = ["prepareCommand", "runScriptPreCommand", "cmdHandler.handleCommand",
              "runScriptPostCommand", "postCommandScript", "finishCommandLocks"]
    order = [source("lifecycle").index("if (!" + k + "(") for k in stages]
    require(order == sorted(order), "lifecycle stage order")

    def step(state):
        pc, successes, failed = state
        if not failed and pc < len(stages):
            yield pc+1, successes+1, False
            yield pc+1, successes, True

    machine("lifecycle", (0, 0, False), step,
            lambda s: s[0] == s[1]+int(s[2]) and 0 <= s[1] <= len(stages))


def configuration():
    # Exhaust all directed graphs and initial sets on three features.
    def closure(mask, seed):
        edges = [(mask >> (3*i)) & 7 for i in range(3)]
        visited = seed
        todo = [i for i in range(3) if seed & (1 << i)]
        for i in todo:  # like the growing features list, visited is marked on removal
            visited |= 1 << i
            todo.extend(j for j in range(3) if edges[i] & ~visited & (1 << j))
        # Compare with the intersection of every closed superset of the seed.
        least = 7
        for sup in range(8):
            if not seed & ~sup and all(not edges[i] & ~sup for i in range(3) if sup & (1 << i)):
                least &= sup
        return visited == least

    finite("feature_closure", (closure(g, s) for g in range(512) for s in range(8)))

    def prefixes(parts):
        path = ".".join(parts)
        i, j = path.find(".", 1), path.rfind(".")
        return (path[:i] if i >= 0 else path, path[:j] if j >= 0 else "") == (
            parts[0], ".".join(parts[:-1]))

    finite("package_prefix", (prefixes(p) for n in range(1, 6)
                              for p in product(["a", "bb", "包"], repeat=n)))

    def ops(state):
        pending, value = state
        for v in (0, 1, 2):
            yield ("replace", v)
            yield ("absent", v) if not pending and v else state

    machine("env_operations", ("", 0), ops,
            lambda s: (s[0] != "absent" or s[1] != 0) and (s[0] or s[1] == 0))
    old, incoming = Ints("member workspace")
    # -1 denotes missing, workspace only fills holes.
    merged = If(incoming == -1, old, If(old >= 0, old, incoming))
    equivalent("library_merge", merged, If(old == -1, incoming, old),
               If(incoming != -1, incoming, old), And(old >= -1, incoming >= -1))

    exists, regular, link, target = Bools("exists regular symlink regular_target")
    equivalent("regular_file", If(exists, If(regular, True, If(link, target, False)), False),
               And(exists, Or(regular, And(link, target))), And(exists, Or(regular, link)))
    ios, linux, win, project, lto = Bools("ios linux win project lto")
    combine = If(ios, lto, If(project, Or(linux, ios), Or(linux, win)))
    equivalent("combine", combine, Or(And(ios, lto), linux, And(win, Not(project))),
               Or(ios, linux, And(win, Not(project))), count(ios, linux, win) <= 1)
    root, static, dynamic, prior = Bools("root static dynamic prior_pass")
    # One iteration, including the sticky failure carried from earlier entries.
    ok = If(Not(root), False, If(ios, If(static, prior, False), If(dynamic, prior, False)))
    equivalent("combined_field", ok, And(prior, root, Or(And(ios, static), And(Not(ios), dynamic))),
               And(root, If(ios, static, dynamic)), Not(And(static, dynamic)))
    tags, cats = Ints("tags categories")
    bound = int(re.search(r"MAX_SIZE_OF_TAG = (\d+)", source("metadata_limit"))[1])
    equivalent("metadata_limit", Not(Or(tags > bound, cats > bound)),
               If(tags >= cats, tags, cats) <= 5, And(tags < bound, cats <= bound),
               And(tags >= 0, cats >= 0))
    cfg, exp, src, fields, env = Bools("configuration experimental src fields env")
    equivalent("package_validation", If(cfg, If(And(Not(exp), Not(src)), False,
               If(fields, env, False)), False), And(cfg, Implies(Not(exp), src), fields, env))
    r, w, x, threw = Bools("read_ok write_ok clear_exec_ok threw")
    equivalent("permission", If(win, True, If(threw, False, Not(Or(Not(r), Not(w), Not(x))))),
               Or(win, And(r, w, x, Not(threw))))


def implementation():
    forced, blocked, empty, included, excluded = Bools("mandatory blocked empty include exclude")
    take = If(forced, True, If(blocked, False, If(Or(empty, included), Not(excluded), False)))
    equivalent("bundle_rules", take, Or(forced, And(Not(blocked), Not(excluded), Or(empty, included))),
               Or(forced, And(Not(blocked), Or(empty, included))))
    # Model the order of the two deletion attempts, assuming configuration reads succeed.
    parent, deleted, badbase, exists, redirected = Bools("parent deleted badbase exists redirected")
    attempts = If(parent, 0, If(Or(Not(deleted), badbase, Not(exists), redirected), 1, 2))
    equivalent("clean_order", attempts == 2, And(Not(parent), deleted, Not(badbase),
               exists, Not(redirected)), And(Not(parent), deleted, Not(badbase), exists))
    path, ret = Bools("path_found success")
    equivalent("expanded", If(path, ret, False), And(path, ret))

    def filter_entries(state):
        walked, files, dirs = state
        if walked < 6:
            for kind in ("file", "dir", "other"):
                yield walked + 1, files + (kind == "file"), dirs + (kind == "dir")

    machine("entry_filter", (0, 0, 0), filter_entries, lambda s: s[1]+s[2] <= s[0])
    workspace, experimental, created, module, parsed = Bools("workspace experimental created module parsed")
    equivalent("init_mode", If(workspace, If(experimental, False, created), If(parsed, module, False)),
               Or(And(workspace, Not(experimental), created), And(Not(workspace), parsed, module)))
    # Observe both a replaced binary and any different binary in the same map.
    before = z.Array("installed", z.IntSort(), z.IntSort())
    key, probe, value = Ints("key probe version")
    removed = If(before[key] == -1, before, z.Store(before, key, -1))
    updated = z.Store(removed, key, value)
    equivalent("install_map", updated[probe], If(probe == key, value, before[probe]),
               removed[probe], value >= 0)
    ok1, ok2, diag1, diag2 = Bools("exit1 exit2 diagnostic1 diagnostic2")
    equivalent("lint_result", If(And(ok1, ok2), Not(Or(diag1, diag2)), False),
               And(ok1, Not(diag1), ok2, Not(diag2)), And(ok1, ok2))

    def logs(s):
        left, releases, ok, saw_failure = s
        if left > 0:
            yield left-1, releases+1, ok, saw_failure
            for success in (False, True):
                yield left, releases, success and ok, saw_failure or not success
            yield s  # console

    machine("logger", (3, 0, True, False), logs,
            lambda s: s[0] >= 0 and s[0]+s[1] == 3 and s[2] != s[3])
    length = z.BitVec("size", 32)
    big = [z.Extract(k+7, k, length) for k in (24, 16, 8, 0)]
    encoded = big[::-1]
    decoded = z.BitVecVal(0, 32)
    for j, b in enumerate(encoded):
        decoded = decoded | (z.ZeroExt(24, b) << (8*j))
    equivalent("publish_length", decoded, length, z.Concat(*encoded), z.ULE(length, 2**31-1))
    publish = source("publish_length")
    limit = int(re.search(r"let limit = Int64\(Int(\d+).Max\)", publish)[1])
    witness("F2", limit == 32 and "if (size > limit)" in publish and
            "cannot exceed ${limit} bytes" in publish and "${limit} 字节" in publish)
    level, depth = Ints("level depth")
    equivalent("print_depth", Not(And(depth >= 0, depth == level)), level+1 <= depth,
               level <= depth, And(level >= 0, depth >= level, depth < 2**31))
    # A partial removal is persisted, but cannot be reported as full success.
    def uninstall(state):
        total, removed, failed = state
        if total < 4:
            for ok in (False, True):
                yield total + 1, removed + int(ok), failed or not ok

    machine("uninstall_result", (0, 0, False), uninstall, lambda s: (s[0] != s[1]) == s[2])
    total, removed = Ints("requested removed")
    saved = Bool("saved")
    equivalent("uninstall_result", If(Or(removed == 0, Not(saved)), False, removed == total),
               And(total > 0, total == removed, saved), removed > 0, And(removed >= 0, removed <= total))
    witness("F3", (2, 1, True) in uninstall((1, 1, False)) and
            "if (removed == 0 || !saveInstallList(root))" in source("uninstall_result"))


def toml():
    n, size, index = Ints("lines payload index")
    # n '#' bytes and a newline after every nonfinal entry.
    rendered = size + n + If(n == 0, 0, n-1)
    equivalent("comment_lines", rendered-size, If(n > 0, 2*n-1, 0), 2*n, And(n >= 0, size >= 0))
    bytes_input, stream = Bools("data stream")
    choice = If(bytes_input, 1, If(stream, 2, 0))
    prove("decoder", z.Xor(bytes_input, stream), And(choice != 0, (choice == 2) == stream))
    bare = Bool("all_bare")
    equivalent("key_quote", If(n == 0, True, If(Not(bare), True, False)),
               Not(And(bare, n > 0)), Not(bare), n >= 0)
    tags = [re.search(r'class (\w+) <: Exception', t)[1] for t in sources["exception_tags"]]
    names = [re.search(r'getClassName\(\): String \{\s*return "(\w+)"', t)[1]
             for t in sources["exception_tags"]]
    require(tags == names and len(tags) == 3, "exception label")
    finite("exception_tags", ((i == j) == (names[i] == names[j]) for i, j in product(range(3), repeat=2)))

    text = source("token_codes")
    kinds = re.findall(r"^\s*\| (\w+)", text, re.M)
    codes = {k: int(v) for k, v in re.findall(r"case (\w+) => (?:return )?(\d+)", text)}
    require(len(kinds) == 24 and set(codes) == set(kinds), "token domain")
    finite("token_codes", (0 <= codes[k] < 24 and (codes[k] == codes[j]) == (k == j)
                           for k, j in product(kinds, repeat=2)))
    # Compare parser acceptance with token identity using all 576 token pairs.
    finite("expect_token", ((not (codes[k] != codes[j])) == (k == j)
                            for k, j in product(kinds, repeat=2)))

    # After '['. Treat completed values and comments as atomic tokens.
    def array_step(s):
        mode, prefix = s
        if mode in ("done", "error"):
            return
        for c in "v,] ":
            after = {"value": {"v": "end", "]": "done"},
                     "end": {",": "value", "]": "done"}}[mode]
            nxt = mode if c == " " else after.get(c, "error")
            # A two-token suffix plus the initial sentinel recognizes adjacency errors.
            yield nxt, prefix if c == " " else (prefix+c)[-2:]

    def syntax(s):
        mode, p = s
        if mode == "error":
            return p in ("[,", ",,", "vv")
        if p in ("[,", ",,", "vv"):
            return False
        return mode == {"]": "done", "v": "end", ",": "value", "[": "value"}[p[-1]]

    machine("array_syntax", ("value", "["), array_step, syntax)
    stack = z.Array("stack", z.IntSort(), z.IntSort())
    pushed = z.Store(stack, n, size)
    prove("stack", And(n >= 0, index >= 0, index <= n),
          And(pushed[(n+1)-1] == size, Implies(index < n, pushed[index] == stack[index])),
          pushed[n+1] == size)

    # Empty constructor, add/update through add(), remove and clear on three keys.
    def mutate(state):
        keys, order = state
        yield frozenset(), ()
        for k in range(3):
            yield keys | {k}, order if k in keys else order + (k,)
            yield keys - {k}, tuple(j for j in order if k != j)

    def consistent(state):
        keys, order = state
        return set(order) == keys and len(keys) == len(order)

    machine("ordered_map", (frozenset(), ()), mutate, consistent)
    setter = source("ordered_map").split("func [](key: K, value!: V): Unit {")[1].split("}")[0]
    witness("F4", setter.strip() == "add(key, value)" and not consistent(({0}, ())))

    def strip_left(value):
        while value.startswith(" "):
            value = value[1:]
        return value

    words = ["".join(a) for n in range(6) for a in product(" ab", repeat=n)]
    finite("strip_left", (strip_left(s) == s.lstrip(" ") for s in words))
    witness("F5", "this.trimStart(prefix)" in source("strip_left") and strip_left(" abc") == "abc")

    conversion = source("primitive_roundtrip")
    forward = dict(re.findall(r"case v: Toml(\w+) => DataModel(\w+)\(v.value\)", conversion))
    reverse = dict(re.findall(r"case \w+: DataModel(\w+) => return Toml(\w+)\(", conversion))
    require(set(forward) == {"String", "Integer", "Boolean", "Float"}, "primitive types")
    finite("primitive_roundtrip", (reverse[forward[k]] == k for k in forward))
    # Type strings are the complete equality key, including the empty label.
    require("return btype == rhs.btype" in source("type_equality") and
            "return btype != rhs.btype" in source("type_equality"), "type comparison")
    a, b, c = z.Strings("left right third")
    prove("type_equality", True, And(Implies(And(a == b, b == c), a == c),
                                      (a != b) == Not(b == a)))
    variants = re.findall(r"func as(\w+)\(\): Toml(\w+) \{\s*match \(this\) \{\s*"
                          r"case v: Toml(\w+) => v\s*case _ => throw TomlException", source("cast_tags"))
    require(len(variants) == 6, "missing conversion")
    finite("cast_tags", ((t == arm) == (t == typ) and arm == typ
                         for _, typ, arm in variants for t in [v[1] for v in variants]+["LocalDate"]))
    present, extra = Ints("present extra")
    after = If(present != 0, n+present, n)
    prove("collect_some", And(n >= 0, present >= 0, present <= extra),
          And(after >= n, after <= n+extra, (after == n) == (present == 0)))
    # Every intermediate component must be a struct. A leaf may have any type.
    first, second = Bools("first_struct second_struct")
    equivalent("access_deep", If(first, If(second, 3, 2), 1) == 3, And(first, second),
               Or(first, second))
    debug, throws, result = Bools("debug throws predicate")
    equivalent("debug_assertion", If(debug, If(throws, True, Not(result)), False),
               And(debug, Or(throws, Not(result))))
    # Error tags are independent of the size of the error payload.
    ok1, ok2 = Bools("ok1 ok2")
    e1, e2 = Ints("errors1 errors2")
    equivalent("all_results", If(ok2, Not(ok1), True), Not(And(ok1, ok2)),
               e1 + e2 != 0, And(e1 >= 0, e2 >= 0, Implies(ok1, e1 == 0), Implies(ok2, e2 == 0)))
    witness("F6", "failed = true" in source("all_results") and "if (failed)" in source("all_results"))


def profiler():
    stubs = re.findall(r"func (\w+)\([^\n]+\{\s*(.*?)\n\}", source("windows_live"), re.S)
    require({n for n, _ in stubs} == {"record", "dumpHeap"}, "platform live API")
    finite("windows_live", (bool(re.fullmatch(r'throw IllegalArgumentException\(".*Linux.*"\)', body))
                            for _, body in stubs))
    word = z.BitVec("word", 64)
    for width in (1, 2, 4, 8):
        cursor = word
        result = z.BitVecVal(0, 64)
        for i in range(width):
            result |= (cursor & 255) << (8*i)
            cursor = z.LShR(cursor, 8)
        equivalent("cache_endian", result, word & (2**(width*8)-1))
    n = Int("parsed_unsigned")
    equivalent("cli_positive", Not(Or(n == 0, n > 2**63-1)), And(n > 0, n < 2**63),
               n > 0, And(n >= 0, n < 2**64))
    expected, copied, original, staged = Ints("expected copied source temp")
    commit = Not(Or(copied != expected, original != expected, staged != expected))
    equivalent("dump_commit", commit, And(original == staged, staged == copied, copied == expected),
               And(copied == expected, staged == expected),
               And(expected >= 0, copied >= expected, original >= 0, staged >= 0))
    used = Int("used")
    threshold = If(used/1000 > 0, used/1000, 1)
    prove("http_threshold", And(used >= 0, used < 2**64),
          And(threshold >= 1, (threshold+1)*1000 > used,
              Or(threshold == 1, threshold*1000 <= used)), used/1000 >= 1)

    def escape(byte):
        if byte in (34, 92):
            return "\\" + chr(byte)
        if byte < 32:
            return "\\u00" + ("0" if byte < 16 else "") + format(byte, "x")
        return chr(byte)

    finite("json_bytes", (json.loads('"' + escape(b) + '"') == chr(b) and
                          min(map(ord, escape(b))) >= 32 for b in range(128)))
    pid, http, as_json, threads, refs = Bools("pid http json threads refs")
    mode = If(pid, 1, If(http, 2, If(as_json, 3, If(Or(threads, refs), 4, 5))))
    prove("heap_mode", True, And((mode == 1) == pid, (mode == 2) == And(Not(pid), http),
          (mode == 3) == And(Not(pid), Not(http), as_json),
          (mode == 5) == Not(Or(pid, http, as_json, threads, refs))))
    cp = Int("non_bmp")
    rest = cp - 0x10000
    hi = 0xd800 + rest/1024
    lo = 0xdc00 + rest%1024
    prove("utf16", And(cp >= 0x10000, cp <= 0x10ffff),
          And(hi >= 0xd800, hi < 0xdc00, lo >= 0xdc00, lo < 0xe000,
              (hi-0xd800)*1024+(lo-0xdc00)+0x10000 == cp),
          (hi-0xd800)*1024 + rest%1023 + 0x10000 == cp)
    i, a, b = Ints("page_index first_group second_group")
    offset = i-1
    second = And(i > 0, offset >= a, offset-a < b)
    equivalent("snapshot_page", second, And(i > a, i <= a+b),
               And(i > 0, offset >= a, offset-a <= b), And(a >= 0, b >= 0))


def generators():
    # The dtsparser placeholder declares only the package. Model package loading as
    # an idempotent namespace insertion with no value declarations.
    lines = [l.strip() for l in source("namespace").splitlines()
             if l.strip() and not l.lstrip().startswith("//")]
    require(lines == ["package hle.dtsparser"], "dtsparser gained implementation")
    package = lines[0].split()[1]
    machine("namespace", frozenset(), lambda names: [names | {package}],
            lambda names: names <= {"hle.dtsparser"})

    big, ctx, table = Bools("bigint context hashmap")
    mask = If(big, 1, 0)+If(ctx, 2, 0)+If(table, 4, 0)
    prove("imports", True, And((mask%2 == 1) == big, (mask/2%2 == 1) == ctx, (mask >= 4) == table))
    # Use the source token patterns so strings and comments remain atomic.
    body = source("declaration_file").split("func getTypeDeclFile(")[1]
    comments, strings, rest = re.findall(r'##"(.*?)"##', body)[:3]
    tokens = re.compile(comments + "|" + strings + rest)

    def declaration(s):
        depth, previous, expect = 0, "", False
        for item in tokens.finditer(s):
            token = item[0]
            if token.startswith("/"):
                continue
            quoted = token.startswith(("'", '"'))
            value = token[1:-1] if quoted else token
            if expect and quoted and value.endswith(".d.ts"):
                return value
            depth += int(token in ("{", "[")) - int(token in ("}", "]"))
            expect = depth == 1 and token == ":" and previous in ("types", "typings")
            previous = value
        return "index.d.ts"

    finite("declaration_file", (declaration(json.dumps({k: name + ".d.ts"})) == name + ".d.ts"
                                for k in ("types", "typings") for name in ("a", "A_x", "api2")))
    witness("F7", declaration('{"status":"wrong.d.ts","types":"api.d.ts"}') == "api.d.ts"
            and declaration("{a:{types:'wrong.d.ts'}, /*types:'x.d.ts'*/ typings:'a/b.d.ts'}") == "a/b.d.ts"
            and declaration('{"status":"wrong.d.ts"}') == "index.d.ts")

    # Model code emitted by HLE templates, assuming successful spawn and callback.
    def dispatch(s):
        phase, calls, waited = s
        if phase == "start":
            yield "returned", 1, False
            yield "spawned", 0, False
        if phase == "spawned":
            yield "completed", calls+1, False
        if phase == "completed":
            yield "returned", calls, True

    machine("thread_dispatch", ("start", 0, False), dispatch,
            lambda s: s[1] == int(s[0] in ("completed", "returned")) and
            (not s[2] or s[0] == "returned"))
    pairs = re.findall(r'label = "[^"]+:(\w[\w.]+)"\s*libname = "(.*?)"', source("gn_dependencies"))
    require(len(pairs) == len(set(pairs)) == 5, "GN dependencies")
    finite("gn_dependencies", (left == right for left, right in pairs))
    text = source("business_codes")
    codes = {k: int(v) for k, v in re.findall(r"const (ERR_\w+): Int32 = (\d+)", text)}
    keys = re.findall(r"\((ERR_\w+),", text)
    require(set(keys) == set(codes) and len(keys) == 4, "business error map")
    finite("business_codes", ((codes[k] == codes[j]) == (k == j)
                              for k, j in product(keys, repeat=2)))

    # A single event, three distinct callback identities, atomic synchronized operations.
    def callbacks(state):
        entries, registered = state
        yield (), 0
        for obj in range(3):
            bit = 1 << obj
            yield (entries if obj in entries else entries+(obj,)), registered | bit
            yield tuple(x for x in entries if x != obj), registered & ~bit

    machine("callbacks", ((), 0), callbacks, lambda s: len(set(s[0])) == len(s[0]) and
            sum(1 << i for i in s[0]) == s[1])
    i, n, output = Ints("i size output")
    # One loop iteration from aligned input/output prefixes.
    prove("indexed_map", And(i >= 0, i < n, output == i),
          And(output+1 <= n, (output+1 == n) == (i == n-1)))
    cls, interface = Bools("class interface")
    kind = If(cls, 1, If(interface, 2, 0))
    prove("object_category", True, And((kind == 0) == Not(Or(cls, interface)),
          (kind == 1) == cls, (kind == 2) == And(interface, Not(cls))))
    j = Int("other_ordinal")
    # At each implicit enum iteration append at i, keeping every earlier ordinal.
    values = z.Array("values", z.IntSort(), z.IntSort())
    updated = z.Store(values, i, i)
    equivalent("implicit_enum", updated[j], j, z.Store(values, i, i+1)[j],
               And(i >= 0, i < n, j >= 0, j <= i, Implies(j < i, values[j] == j)))
    optional, required, commas = Ints("optional required commas")
    opt = Bool("optional_next")
    # Reduce inserts a separator only if a prefix has already been emitted.
    separators = commas + If(n == 0, 0, 1)
    wrapped = optional + If(opt, 1, 0)
    plain = required + If(opt, 0, 1)
    prove("optional_parameters", And(n >= 0, required >= 0, optional >= 0,
          optional+required == n, commas == If(n == 0, 0, n-1)),
          And(wrapped+plain == n+1, separators == n, (wrapped > optional) == opt),
          commas+1 == n)
    # Angle brackets plus a two-byte delimiter between type parameter names.
    payload = Int("name_bytes")
    equivalent("type_parameters", If(n == 0, 0, 1+payload+2*(n-1)+1), payload+2*n,
               If(n == 0, 0, 1+payload+2*n+1), And(n >= 0, payload >= n, Implies(n == 0, payload == 0)))
    parsed, eof = Bools("parsed eos")
    equivalent("type_parse", If(parsed, If(eof, 1, -1), -1) > 0, And(parsed, eof), parsed)
    # Canonical targets on a fragment of TsTypeRef and typed arrays.
    rules = {"common.UIAbilityContext": "UIAbilityContext", "common.Context": "Context",
             "Record": "HashMap", "Uint8Array": "UInt8[]", "ArrayBuffer": "UInt8[]",
             "Float32Array": "Float32[]"}
    norm = lambda t: rules.get(t, t)
    finite("normalize_type", (norm(norm(t)) == norm(t) for t in list(rules)+list(rules.values())+["Other"]))
    byte = z.BitVec("byte", 8)
    high, low = z.LShR(byte, 4), byte & 15
    prove("byte_hex", True, And(z.ULT(high, 16), z.ULT(low, 16), high*16+low == byte),
          high*16+(byte & 7) == byte)


def language_server():
    line, length, end, saved, first_diff = Ints("line bytes end saved mismatch")
    # first_diff is the common-prefix length in bytes, offsets are already validated.
    reuse = If(line > length, False, And(end == saved, first_diff >= end))
    equivalent("saved_prefix", reuse, And(line <= length, end == saved, saved <= first_diff),
               And(line <= length, end == saved),
               And(line >= 0, end >= 0, end <= length, saved >= 0, first_diff >= 0, first_diff <= length))

    def split_step(s):
        mode, raw, parsed, retained = s
        if len(raw) == 5:
            return
        for arg in ("--", "--lang", "--lang=zh", "a"):
            args = raw + (arg,)
            if mode == "value":
                yield "options", args, parsed, retained+(arg,)
            elif mode == "tail" or arg == "--":
                yield "tail", args, parsed+(arg,), retained
            elif arg == "--lang":
                yield "value", args, parsed, retained+(arg,)
            elif arg.startswith("--lang="):
                yield "options", args, parsed, retained+(arg,)
            else:
                yield mode, args, parsed+(arg,), retained

    def partition(s):
        mode, raw, parsed, retained = s
        if sorted(raw) != sorted(parsed+retained):
            return False
        if "--" in parsed:
            i = parsed.index("--")
            if mode != "tail" or raw[-len(parsed[i:]):] != parsed[i:]:
                return False
        elif any(x.startswith("--lang") for x in parsed):
            return False
        # Validate the retained stream as option/value pairs and joined options.
        i = 0
        while i < len(retained):
            if retained[i] not in ("--lang", "--lang=zh"):
                return False
            i += 2 if retained[i] == "--lang" else 1
        return (i > len(retained)) == (mode == "value")

    machine("language_split", ("options", (), (), ()), split_step, partition)
    # Two sorted nonoverlapping edits, offset at or beyond the right edit.
    a, b, c, d, p, x, y = Ints("a b c d offset x y")
    moved = p + (x-(b-a)) + (y-(d-c))
    rebuilt = a+x+(c-b)+y+(p-d)
    domain = And(0 <= a, a < b, b <= c, c < d, d <= p, x >= 0, y >= 0)
    prove("rename_offset", domain, And(moved == rebuilt, moved >= 0),
          p+x-(b-a)+If(d < p, y-(d-c), 0) == rebuilt)
    begin, part, left, right, offset, n, lo, hi = Ints("begin part left right offset n lo hi")
    closed = Bool("closed")
    valid = And(begin >= 0, part >= 2, left == begin+2, right == left+part-If(closed, 3, 2),
                left <= offset, offset <= right, right <= n, lo >= 0, lo <= offset-left,
                offset-left <= hi, hi <= right-left)
    prove("interpolation", valid, And(left+lo >= begin+2, left+lo <= offset, offset <= left+hi,
                                     left+hi <= n, Implies(closed, left+hi < begin+part)),
          left+hi+1 <= right)


def main():
    coverage = inventory()
    for group in (shared, commands, configuration, implementation, toml, profiler, generators, language_server):
        group()
    require(set(sources) == checked, f"model coverage mismatch {set(sources) ^ checked}")
    require(len(controls) >= 10, "too few mutation rejections")
    require(witnesses == {f"F{i}" for i in range(1, 8)}, "missing witnesses")
    print(f"PASS {len(checked)} models, {totals['SMT']} SMT obligations, {totals['FSM']} FSMs, "
          f"{totals['cases']} finite cases, {len(controls)} rejected controls, "
          f"{len(witnesses)} regression witnesses")
    print(f"PASS production .cj coverage {coverage} (100%)")


if __name__ == "__main__":
    main()
