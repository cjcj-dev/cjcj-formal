#!/usr/bin/env python3
"""Run the bounded models, mutation controls, source witnesses and SMT obligations."""
import argparse
from collections import deque
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
import check_tools_trace_head_compat_smt as smt

HERE = Path(__file__).resolve().parent
MODEL = "ToolsTraceHeadCompat"
TRACE = "packages/cjtrace-recover/src/cjtrace-recover.cj"
HEAD = "packages/cjhead/src/HeaderEmitter.cj"
COMP = "packages/cjcompat/src/Comparison.cj"


def require(test, message):
    if not test:
        raise ValueError(message)


def sources(root):
    anchors = json.loads((HERE / "anchors.json").read_text(encoding="utf8"))
    require(anchors["suite"] == "tla/tools_trace_head_compat", "wrong suite")
    files = {}
    count = 0
    for item in anchors["anchors"]:
        path = item["file"]
        require(item["repo"] == "cjcj-tools" and item["model"] == MODEL + ".tla", path)
        text = files[path] = (root / path).read_text(encoding="utf8")
        for symbol in item["symbols"]:
            require(re.search(r"^\s*(?:(?:public|private) )?(?:func|class|var) "
                              + re.escape(symbol) + r"\b", text, re.M), f"{path} missing {symbol}")
            count += 1
    # Also check the branch predicates on which the abstractions depend.
    for path, fragments in {
        TRACE: ["items.size < 2 || items.size > 3", "existName != oriName",
                "existPath != path && existPath.size != 0 && path.size != 0",
                "symbolMap.add(obfName, (oriName, path))", "name = name[1..name.size]",
                "matchString() != Some(strLine)", "if (needFilt(oriName))"],
        HEAD: ['visible.contains(pkg + ".*") || visible.contains(pkg + "." + decl.identifier.Val())',
               'mod.ToString() == "public" && addImport(spec.content)',
               "decl.TestAttr(Attribute.COMPILER_ADD) || localSignature(decl)",
               "source(start(decl), block.leftCurlPos)", "if (!visibility.allows(file, decl))"],
        COMP: ["options.api && rule.api || options.abi && rule.abi", "usedFindings.add(key)",
               "a.TestAttr(Attribute.STD_CALL) != b.TestAttr(Attribute.STD_CALL)",
               "Identity(a) == Identity(b)", "if (score < distance)"],
    }.items():
        for fragment in fragments:
            require(fragment in files[path], f"{path} model drift at {fragment}")
    print(f"[OK] {len(files)} source files, {count} declarations under {root}")
    return files


def subsets(items):
    for n in range(len(items) + 1):
        yield from map(frozenset, itertools.combinations(items, n))


def bfs(name, starts, step, invariant, mutants):
    """Non-stuttering successors. Require each mutant to reach a bad state."""
    def search(fault):
        queue = deque(starts)
        seen = set(queue)
        while queue:
            state = queue.popleft()
            if not invariant(state):
                if fault is None:
                    raise RuntimeError(f"{name} invariant violated at {state}")
                return None
            for child in step(state, fault):
                if child not in seen:
                    seen.add(child)
                    queue.append(child)
        return len(seen)

    count = search(None)
    require(count > len(starts), f"{name} has no progress")
    print(f"[BFS] {name} {count} distinct states")
    for fault in mutants:
        require(search(fault) is None, f"{name} survived mutation {fault}")
        print(f"[NEG] {name} caught {fault}")
    return count


def split(data, sep, delete=True):
    return [s for s in data.replace(b"\r", b"").split(sep) if s or not delete]


def runes(data):
    # byteArrayListToString converts individual bytes to Rune.
    return "".join(map(chr, data))


def merge(table, row, fault=None):
    fields = list(map(runes, split(row, b" ")))
    if len(fields) not in (2, 3):
        return False
    original, key = fields[:2]
    path = fields[2] if len(fields) == 3 else ""
    if key in table:
        name, known = table[key]
        if name != original or (known and path and path != known):
            return False
        if not path and fault != "erase path":
            return True
    table[key] = (original, path)
    return True


class Recovery:
    """Use the checkout's four regexes for the shared ASCII regex subset."""
    def __init__(self, text):
        self.frame, self.name, self.path, self.number = map(
            re.compile, re.findall(r'let \w+Patten = Regex\(#"(.*?)"#\)', text))
        body = text.split("func needFilt(", 1)[1].split("for (i", 1)[0]
        self.hidden = set(re.findall(r'"([^"]+)"', body))
        require(self.hidden == {"user.main", "cj_entry$", "_CN8std$core", "rt$"}, "needFilt drift")

    def recover(self, raw, table, fault=None):
        line = runes(raw)
        matcher = (
            re.compile(self.frame.pattern.lstrip("^").rstrip("$"))
            if fault == "partial match"
            else self.frame
        )
        found = matcher.search(line)
        if not found or (found.group() != line and fault != "partial match"):
            return line
        key = self.name.search(line).group()[3:-1].removeprefix("_")
        if key not in table:
            return line
        original, path = table[key]
        if original in self.hidden and fault != "runtime leak":
            return None
        # Demangler is an oracle on one known ordinary symbol, identity on failures.
        display = "default.probe()" if original == "_CN7default5probeHv" else original
        line = self.name.sub(lambda _: f"at {display}(", line)
        line = self.path.sub(lambda _: f"({path}:", line)
        return self.number.sub(")", line)


def trace_bfs(recovery):
    name = "_CN7default5probeHv"
    rows = [f"{name} a", f"{name} a p", f"{name} a q", "user.main a",
            f"{name} b q", "user.main b", "invalid"]
    lines = [b"prefix at a(SOURCE:3)", b"  at _a(SOURCE:17)", b"at b(SOURCE:0)",
             b"at a(SOURCE:0)", b"at z(SOURCE:4)", b"at b(SOURCE:7)"]

    def step(state, fault):
        hist, pairs, bad, pos, out = state
        if bad:
            return
        if len(hist) < 3:
            for row in rows:
                table = dict(pairs)
                ok = merge(table, row.encode(), fault)
                yield hist + (row,), tuple(sorted(table.items())), not ok, 0, ()
        elif pos < len(lines):
            value = recovery.recover(lines[pos], dict(pairs), fault)
            if value is not None:
                item = ((pos, value),)
                out = item + out if fault == "prepend" else out + item
            yield hist, pairs, False, pos + 1, out

    def invariant(state):
        hist, pairs, bad, pos, out = state
        # Reconstruct constraints over the entire input, independently of merge order.
        expected = {}
        conflict = "invalid" in hist
        for key in "ab":
            matches = [r.split() for r in hist if r != "invalid" and r.split()[1] == key]
            names = {r[0] for r in matches}
            paths = {r[2] for r in matches if len(r) == 3}
            conflict |= len(names) > 1 or len(paths) > 1
            if names:
                expected[key] = (next(iter(names)), next(iter(paths), ""))
        if conflict or bad:
            return conflict and bad and pos == 0 and not out
        if expected != dict(pairs):
            return False
        want = []
        for i, raw in enumerate(lines[:pos]):
            key = (None, "a", "b", "a", None, "b")[i]
            if key not in expected:
                want.append((i, raw.decode()))
            elif expected[key][0] == name:
                suffix = ("", ":17", "", "", "", ":7")[i]
                indent = "  " if i == 1 else ""
                want.append((i, f"{indent}at default.probe()({expected[key][1]}{suffix})"))
        return tuple(want) == out

    require(split(b"a,,b,", b",", False) == [b"a", b"", b"b", b""], "map list")
    require(split(b"x\r\n\ny", b"\n") == [b"x", b"y"], "CRLF")
    require(not merge({}, b"a b c d") and merge({}, b"x   y  path"), "row arity")
    for runtime in recovery.hidden:
        require(recovery.recover(b"at a(SOURCE:0)", {"a": (runtime, "")}) is None, runtime)
    return bfs("trace", [((), (), False, 0, ())], step, invariant,
               ["erase path", "partial match", "runtime leak", "prepend"])


def range_bfs():
    rows = [(k, a, b) for k in (1, 2) for a in range(1, 4) for b in range(a, 4)]

    def step(table, fault):
        for k, a, b in rows:
            gap = int(fault == "allow shared endpoint")
            if all(k != h or b < c + gap or d < a + gap for h, c, d in table):
                yield table | {(k, a, b)}

    def invariant(table):
        for k, n in itertools.product((1, 2), range(5)):
            hit = [r for r in table if r[0] == k and n in range(r[1], r[2] + 1)]
            last = max((r for r in table if r[0] == k and r[1] <= n), default=None)
            if hit != ([last] if last and last[2] >= n else []):
                return False
        return True

    return bfs("interval extension", [frozenset()], step, invariant, ["allow shared endpoint"])


def head_bfs():
    edges = [(1, 2), (2, 3), (3, 2), (1, 4)]
    starts = [(e, frozenset({1}), 0, frozenset()) for e in subsets(edges)]

    def step(state, fault):
        imports, visible, i, out = state
        more = {b for a, b in imports if a in visible} - visible
        if more:
            for b in more:
                yield imports, visible | {b}, i, out
        elif i < 8:
            i += 1
            wildcard = (2 if i == 8 else 3) in visible
            named = 4 in visible and (i == 1 or fault == "widen named import")
            public = i != 5
            omitted = {4, 6, 7} if fault == "local leak" else {3, 4, 6, 7}
            if (wildcard or named) and public and i not in omitted:
                out = out | {i}
            yield imports, visible, i, out

    def invariant(state):
        imports, visible, i, out = state
        closure, exports = {1}, set()
        if (1, 2) in imports:
            closure.add(2)
            exports.add(8)
            if (2, 3) in imports:
                closure.add(3)
                exports.update({1, 2})
        if (1, 4) in imports:
            closure.add(4)
            exports.add(1)
        return visible <= closure and (not i or closure == visible) and out == {x for x in exports if x <= i}

    return bfs("header", starts, step, invariant, ["widen named import", "local leak"])


def compat_bfs(rules):
    checks = ["FUNC_ACCESS_MODIFIER_MODIFIED", "FUNC_NUM_PARAMS", "FUNC_C_ANNO_ADD",
              "FUNC_CALLINGCONV_ANNO", "FUNC_CALLINGCONV_ANNO"]
    starts = [(d, mask, 0, ()) for d in subsets(range(1, 6)) for mask in (1, 2, 3)]

    def step(state, fault):
        d, mask, i, out = state
        if i == len(checks):
            return
        bad = [1 in d, 2 in d, 3 in d and 5 not in d, bool(d & {3, 4}), bool(d & {3, 4})]
        key = checks[i]
        api, abi = rules[key]
        enabled = (api and mask & 1) or (abi and mask & 2)
        if bad[i] and (enabled or fault == "ignore mode") and (key not in out or fault == "no dedup"):
            out += (key,)
        yield d, mask, i + 1, out

    def invariant(state):
        d, mask, i, out = state
        wanted = {j for j in (1, 2) if j in d}
        if 3 in d and 5 not in d:
            wanted.add(3)
        if mask != 1 and d & {3, 4}:
            wanted.add(4)
        return out == tuple(checks[j-1] for j in sorted(wanted) if j <= i)

    return bfs("compat", starts, step, invariant, ["ignore mode", "no dedup"])


def findings(files, recovery, rules):
    """Small source-level counterexamples, separate from verified subcontracts.

    Values stand for parsed declarations/fields. Only print a witness if the
    corresponding branch still exists at a uniquely identifiable source line.
    """
    count = 0

    def observe(path, needle, actual, expected, explanation, *guards, within=None):
        nonlocal count
        text = files[path]
        start = 0
        if within:
            start = text.index("func " + within + "(")
        end = text.find("\n}", start) if within else len(text)
        lines = [i for i, line in enumerate(text[start:end].splitlines(), 1 + text.count("\n", 0, start))
                 if needle in line]
        if len(lines) != 1 or any(g not in text for g in guards):
            print(f"[REVIEW] {path} witness no longer anchored at {needle!r}")
        elif actual != expected:
            count += 1
            print(f"[FIND] {path}:{lines[0]} {explanation} (got {actual!r}, expected {expected!r})")

    observe(TRACE, "arr[i] = Rune(arrList[i])", recovery.recover("异常".encode(), {}), "异常",
            "Byte-wise Rune conversion corrupts UTF-8 passthrough text and mapping paths")
    raw = b"first\n\nlast\n"
    output = "".join(recovery.recover(x, {}) + "\n" for x in split(raw, b"\n"))
    observe(TRACE, "var lines = splitByChar", output, raw.decode(),
            "Default empty-field deletion loses interior blank lines in trace text",
            "deleteEmpty!: Bool = true", within="recoverTrace")
    # '(' is legal in a path and non-whitespace. The greedy second regex
    # consumes the path prefix and uses the wrong key even on a whole frame.
    data = b"at a(src(1)/file.cj:9)"
    observe(TRACE, "let replaceNamePatten", recovery.recover(data, {"a": ("orig", "")}),
            "at orig(src(1)/file.cj:9)", "A parenthesis in the source path defeats symbol lookup")

    # runHead compiles each directory separately, then keys package-mode
    # outputs by full package name without merging across the units.
    units = [("p", "X"), ("p", "Y")]
    outputs = {}
    for package, decl in units:
        outputs[package + ".cj.d"] = decl
    observe("packages/cjhead/src/main.cj", "outputs[path] = emitter.emitFiles(files, true)",
            outputs["p.cj.d"], "XY", "Two input directories declaring p silently lose the first unit in -p mode",
            'unit.pkg.fullPackageName + ".cj.d"')

    # CompareDecls is locally optimal but takes fallback matches before
    # reserving identities of the remaining old overloads.
    def deletions(old, new):
        remaining = list(new)
        lost = []
        for ty in old:
            if ty in remaining:
                remaining.remove(ty)
            elif remaining:  # all candidates are same-kind f with one parameter
                remaining.pop(0)
            else:
                lost.append(ty)
        return lost

    old = ["Int64", "Bool"]
    observe(COMP, "if (score < distance)", deletions(old, ["Bool"]), deletions(old[::-1], ["Bool"]),
            "Deleting f(Int64) can consume f(Bool) as fallback and misidentify the deletion",
            "matched.add(b)")
    def generic(ty):
        return "<T>" in ty

    a, b = "Box<T>", "Other<T>"
    observe(COMP, "if (left.HasGeneric() && right.HasGeneric())", generic(a) and generic(b) or a == b,
            False, "SameType equates distinct nominal generic types Box<T> and Other<T>")

    # A visible public alias with unchanged target becomes internal. Neither
    # the access switch nor the target comparison issues a finding.
    access_switch = files[COMP].split("public func CompareModifiers(", 1)[1].split(
        "public func CompareAnnotations(", 1)[0]
    observe(COMP, 'Check("MOD_TYPE_ALIAS"', '"TYPE_ALIAS"' in access_switch, True,
            "A matched public type alias losing public access has no access check",
            'case ASTKind.TYPE_ALIAS_DECL => "TYPE_ALIAS"')

    # Named parameters are represented by (identifier, type, hasDefault).
    before = [("x", "Int64", True), ("y", "Int64", False)]
    after = [before[1], ("x", "Int64", False)]
    reordered = (any(x[0] != y[0] for x, y in zip(before, after)) and
                 all(any(x[:2] == y[:2] for y in after) for x in before))
    reorder_api = rules["FUNC_CHANGE_ORDER_OF_NAMED_PARAMETER"][0]
    observe(COMP, "if (!reordered)", reorder_api if reordered else True, True,
            "Reordering named parameters skips the API diagnostic for dropping x's default",
            'Check("FUNC_DROP_DEFAUT_VALUE_OF_NAMED_PARAMETER"')
    # Same prefix types/names, old default removed, new optional tail.
    ctor = [("x", "Int64", False), ("y", "Int64", True)]
    appended = len(ctor) == 2 and ctor[0][:2] == before[0][:2] and ctor[-1][2]
    observe(COMP, "appendedDefault = appendedDefault &&", rules["FUNC_PARAM_ADDED_ABI"][0] if appended else True,
            True, "Appending defaulted y hides loss of constructor parameter x's default in API mode",
            "if (ap.size == bp.size)")

    # CompareGenerics projects constraints to counts before comparing shared keys.
    def bound_diff(left, right):
        if len(left) != len(right):
            return True
        if sum(map(len, left.values())) != sum(map(len, right.values())):
            return True
        for key, bounds in left.items():
            if key in right:
                if len(bounds) != len(right[key]):
                    return False
                if set(bounds) != set(right[key]):
                    return True
        return False

    observe(COMP, "if (let Some(newBounds) <- now.get(name))",
            bound_diff({"T": ["A"]}, {"U": ["A"]}), True,
            "Moving a bound from T to U with unchanged parameter list and counts escapes comparison")
    observe(COMP, "if (newBounds.size != bounds.size)",
            bound_diff({"T": ["A", "B"], "U": ["C"]}, {"T": ["A"], "U": ["B", "C"]}), True,
            "Offsetting per-parameter bound changes return early despite different constraints")
    observe(COMP, "let relaxed = bounds.size != 1", rules["FUNC_GENERIC_CONSTRAINT_CHANGED"][0], True,
            "Replacing B by unrelated C in bounds A & B is always classified as relaxed in API mode",
            "if (relaxed)")
    observe("packages/cjcompat/src/GenericRules.cj", "return r.ref.identifier.Val()",
            "I<Int64>".split("<")[0] == "I<Bool>".split("<")[0], False,
            "BoundName discards RefType arguments when comparing I<Int64> with I<Bool>",
            "if (let Some(r) <- (t as RefType))")

    old_fields, new_fields = ["x", "y"], ["y", "x", "z"]
    same_size = len(old_fields) == len(new_fields)
    observe(COMP, "if (left.size != right.size)", same_size and old_fields != new_fields, True,
            "CompareOrder misses swapped fields when a closed class also appends z",
            "CLASS_MEMBER_VAR_ADDED_ABI", "!AtEnd(b, old, now)")
    def non_exhaustive_rule(old_count, new_count, exhaustive, first_payload, at_end):
        return (old_count <= 256 < new_count or
                (not exhaustive and (first_payload or not at_end)))

    fire = non_exhaustive_rule(256, 257, exhaustive=True, first_payload=False, at_end=True)
    observe(COMP, 'Emit("ENUM_CONSTRUCTOR_ADDED_NON_EXHAUSTIVE"', fire, False,
            "An exhaustive enum growing from 256 to 257 also triggers the non-exhaustive rule",
            "oldCount <= 256 && newCount > 256 ||")
    old_public, new_public = True, False
    observe(COMP, 'Emit("ADD_IMPORT_STATEMENT", !i.TestAttr', not old_public and new_public,
            True, "Same-key public import becoming private drops the re-export without a diagnostic",
            "if (now.contains(name))")
    # Tuples hold the AST kind, compared token/callee and evaluated value.
    def same_value(x, y):
        if x[0] == y[0] and x[0] in ("literal", "ref", "call"):
            return x[1] == y[1]
        return True

    call1, call2 = ("call", "identity", 1), ("call", "identity", 2)
    observe("packages/cjcompat/src/VariableRules.cj", "return (left as RefExpr)",
            same_value(call1, call2), call1[2] == call2[2],
            "SameValue ignores changed arguments in identity(1) versus identity(2) initializers")
    # A literal and a reference do not enter any of the like-kind branches.
    literal, ref = ("literal", "1", 1), ("ref", "TWO", 2)
    observe("packages/cjcompat/src/VariableRules.cj", "    return true",
            same_value(literal, ref), literal[2] == ref[2],
            "SameValue falls through to equality for a literal 1 versus a reference to a constant 2",
            "if (let Some(y) <- (rightExpr as LitConstExpr))", within="SameValue")
    return count


def tlc(expected):
    bundle = Path(os.getenv("TLC_HOME", ".tools/tla"))
    java = os.environ.get("JAVA") or shutil.which("java")
    if not java:
        java = str(Path(os.environ.get("JAVA_HOME", bundle / "jre")) / "bin/java")
    launcher = shutil.which("tlc")
    jar = os.environ.get("TLA2TOOLS_JAR") or os.environ.get("TLC_JAR")
    if not jar:
        jar = next((p for p in (HERE / "tla2tools.jar", HERE.parent / "existing/tla2tools.jar",
                               Path("/usr/local/lib/tla2tools.jar"), Path("/usr/share/java/tla2tools.jar"),
                               Path("/opt/tla2tools.jar"),
                               bundle / "tla2tools.jar") if p.is_file()), None)
    if not launcher and (not jar or not shutil.which(java)):
        print("[SKIP] TLC requires Java and tla2tools.jar")
        return
    with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as work:
        for ext in (".cfg", ".tla"):
            shutil.copyfile(HERE / (MODEL + ext), Path(work) / (MODEL + ext))
        # Keep TLC metadata, Java temp files, and user preferences in the suite.
        env = dict(os.environ, HOME=work, TMPDIR=work)
        flags = ["-XX:-UsePerfData", "-Djava.io.tmpdir=" + work, "-Duser.home=" + work]
        if jar and shutil.which(java):
            command = [str(Path(shutil.which(java)).resolve()), *flags, "-XX:+UseParallelGC", "-Xmx384m",
                       "-cp", str(Path(jar).resolve()), "tlc2.TLC"]
        else:
            command = [str(Path(launcher).resolve())]
            env["JAVA_TOOL_OPTIONS"] = " ".join(flags)
        command += ["-workers", "1", "-cleanup", MODEL]
        proc = subprocess.run(command, cwd=work, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
        match = re.search(r"([\d,]+) distinct states found, 0 states left", proc.stdout)
        require(proc.returncode == 0 and match and "No error has been found" in proc.stdout,
                "TLC failed\n" + proc.stdout[-4000:])
        count = int(match[1].replace(",", ""))
        require(count == expected, f"TLC {count} != Python BFS {expected}")
        print(f"[TLC] all invariants passed, {count} distinct states agree with Python BFS")

        # Mutate only the disposable copy. A parse error is not a counterexample.
        spec = Path(work) / (MODEL + ".tla")
        text = spec.read_text(encoding="utf8")
        guard = "y[3] < x[2]"
        require(text.count(guard) == 1, "TLC interval mutant needs a unique insertion guard")
        spec.write_text(text.replace(guard, "y[3] <= x[2]"), encoding="utf8")
        mutant = subprocess.run(command, cwd=work, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, timeout=120)
        require(mutant.returncode != 0 and re.search(
            r"Invariant (NonOverlap|UniqueLookup) is violated", mutant.stdout),
            "TLC did not reject the shared endpoint mutant as expected\n" + mutant.stdout[-1800:])
        print("[NEG] TLC rejected the shared endpoint mutant")


def main():
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, default=os.environ.get("TOOLS_ROOT", smt.DEFAULT),
                        help="cjcj-tools checkout (default TOOLS_ROOT or %(default)s)")
    root = parser.parse_args().tools.resolve()
    files = sources(root)
    recovery = Recovery(files[TRACE])
    rules = smt.catalog(root)
    print("[SCOPE] symbol-only recovery, separate closed interval extension, .cj.d headers and API/ABI rules")
    count = trace_bfs(recovery) + range_bfs() + head_bfs() + compat_bfs(rules)
    tlc(count)
    smt.run(root)
    total = findings(files, recovery, rules)
    print(f"[PASS] {count} BFS states, {total} non-blocking findings, {time.monotonic()-start:.2f}s")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired, KeyError) as error:
        sys.exit(f"[FAIL] {error}")
