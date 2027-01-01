#!/usr/bin/env python3
"""Run the IncrDriverOpt reference model, negative controls and source checks.

Use --cjcj PATH or CJCJ_ROOT for an alternate compiler checkout. Z3 is
required. TLC runs when java and tla2tools.jar (TLA2TOOLS_JAR) are available.

Scope: opaque raw names, correct dependency recording, stable hash equality,
a single package, and two abstract backend partitions. The closure proof
starts from a complete set of changed events. Name resolution, filesystem
contents, LLVM execution and the correctness of the compiler's cache keys
are outside that proof. The options proof covers the flag domains listed in
check_incr_driver_opt_smt.py. It applies to the normalized reference rules.
Findings describe deviations in the selected source, separately from the
model results. A finding does not imply an observed end-to-end miscompile.
"""
import argparse
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, replace
from itertools import product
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
HERE = Path(__file__).resolve().parent
DEFAULT = "repos/cjcj"
EMPTY = frozenset()


def require(ok, reason):
    if not ok:
        raise AssertionError(reason)


def sources(root):
    data = json.loads((HERE / "anchors.json").read_text())
    require(data["repo"] == "cjcj" and data["anchors"], "anchor schema")
    files = {}
    count = 0
    for a in data["anchors"]:
        path = a["file"]
        require(a["repo"] == "cjcj" and a["symbols"], path)
        code = (root / path).read_text(encoding="utf-8")
        for sym in a["symbols"]:
            require(re.search(r"\b(?:class|func|enum|struct)\s+" + re.escape(sym) + r"\b", code),
                    f"{path} missing declaration {sym}")
            count += 1
        for pattern in a.get("patterns", []):
            require(re.search(pattern, code), f"{path} missing pattern {pattern}")
        files[Path(path).stem] = (path, code)
    print(f"[PASS] {len(files)} source files, {count} declarations under {root}")
    return files


# Inputs are tokens, including the terminator and both forms of separated
# values. This projection omits filesystem I/O, help, and warning ordering.
VALUES = {
    "--target": (), "--sysroot": (), "--backend": ("llvm",),
    "--output-type": ("exe", "dylib", "staticlib", "obj", "cjo", "chir"),
    "--compile-target": ("exe", "dylib", "staticlib"),
    "--lto": ("thin", "full"), "--lto-staticlib-format": ("native", "bitcode"),
    "--sanitize": ("address", "thread", "hwaddress"),
}
FLAGS = set("""--experimental --coverage --compile-macro --incremental-compile --wpd
--fwhole-program-devirt --fobf-all --fobf-string --static --dy-std --static-std
--sanitize-set-rpath --set-runtime-rpath --discard-eh-frame --wasm-threads --wasm-async""".split())
GNU = "x86_64-linux-gnu"
ARM = "aarch64-linux-gnu"
WIN = "x86_64-windows-gnu"
IOS = "aarch64-apple-ios11"
P3 = "wasm32-wasip3"


def triple(raw):
    """Canonical spelling for the modeled targets, keeping OS distinct from LLVM aliases."""
    raw = re.sub("^arm64-", "aarch64-", raw)
    raw = re.sub(r"^([^-]+)-unknown-(?!(?:apple|unknown)-)", r"\1-", raw)
    raw = re.sub(r"-w64-mingw32$", "-windows-gnu", raw)
    if raw == "wasm32-wasip1":
        return "wasm32-wasi"
    if re.fullmatch(r"wasm32-(?:wasi|wasip2|wasip3|js)", raw):
        return raw
    if re.fullmatch(r"(?:aarch64|x86_64)-apple-(?:darwin|ios(?:\d+(?:\.\d+)*)?(?:-simulator)?)", raw):
        return re.sub(r"ios(?=-|$)", "ios11", raw)
    if re.fullmatch(r"(?:x86_64|aarch64|arm)-(?:linux-(gnu|ohos)|windows-gnu)", raw):
        return raw
    m = re.fullmatch(r"(?:x86_64|aarch64|arm)-linux-android(\d*)", raw)
    if m and 23 <= int(m[1] or 23) <= 10000:
        return raw if m[1] else raw + "23"
    raise ValueError(raw)


@dataclass(frozen=True)
class Options:
    cpu: str = GNU
    output: str = "exe"
    level: str = "0"
    ct: str = ""
    lto: str = ""
    fmt: str = ""
    san: str = ""
    root: str = ""
    explicit: bool = False
    flags: frozenset = EMPTY
    inputs: tuple = ()


def parse(argv):
    tokens = iter(argv)
    flags, values, inputs = set(), {}, []
    for token in tokens:
        if token == "--":
            inputs.extend(tokens)
            break
        if not token.strip():
            continue
        if not token.startswith("-"):
            inputs.append(token)
            continue
        name, eq, value = token.partition("=")
        if name in VALUES:
            value = value if eq else next(tokens, None)
            if not value or (VALUES[name] and value not in VALUES[name]):
                raise ValueError(token)
            values[name] = triple(value) if name == "--target" else value
        elif token in FLAGS:
            if token in ("--dy-std", "--static-std"):
                flags.difference_update(("--dy-std", "--static-std"))
            flags.add(token)
        elif re.fullmatch(r"-O(?:[sz]|\d+)?", token):
            lev = token[2:] or "1"
            values["-O"] = lev if lev in ("s", "z") else str(min(3, int(lev)))
        else:
            raise ValueError(token)
    get = values.get
    return Options(get("--target", GNU), get("--output-type", "exe"), get("-O", "0"),
                   get("--compile-target", ""), get("--lto", ""), get("--lto-staticlib-format", ""),
                   get("--sanitize", ""), get("--sysroot", ""), "--output-type" in values,
                   frozenset(flags), tuple(inputs))


def normalize(o):
    f = set(o.flags)
    out = "dylib" if "--compile-macro" in f else o.output
    if "--fobf-all" in f:
        f.add("--fobf-string")  # representative enabled pass, no per-pass opt-outs in this slice
    if o.cpu == P3:
        f.add("--wasm-async")
    if out != "exe" or o.cpu.startswith("wasm") or o.cpu.endswith("-ohos"):
        f.discard("--static")
    if o.cpu.endswith("-ohos"):
        f.discard("--static-std")
        f.add("--dy-std")
    return replace(o, output=out, flags=frozenset(f), level="0" if "--coverage" in f else o.level,
                   ct=(o.ct or "exe") if out == "obj" else "")


def conflicts(o, runtime=True):
    f, t, m = o.flags, o.cpu, o.output
    exp, macro = "--experimental" in f, "--compile-macro" in f
    ios = "-apple-ios" in t
    return any((
        macro and o.explicit, m in ("cjo", "chir") and not exp,
        m == "cjo" and "--incremental-compile" in f,
        "--wasm-threads" in f and t not in ("wasm32-js", "wasm32-wasi"),
        "--wasm-async" in f and t != P3,
        t in (P3, "wasm32-wasip2") and o.root == "missing",
        o.san and (not runtime or "-linux-" not in t or o.lto or macro or "--discard-eh-frame" in f),
        o.san == "hwaddress" and not t.startswith("aarch64-linux-"),
        "--sanitize-set-rpath" in f and (not o.san or "--set-runtime-rpath" in f),
        o.lto and ("-windows-" in t or t.endswith("-darwin") or m == "obj" or o.level in ("s", "z")),
        o.lto and ios and (not exp or "--fobf-string" in f),
        o.lto and m == "staticlib" and o.fmt != "native" and any(x.endswith(".bc") for x in o.inputs),
        o.fmt and not (ios and o.lto and m == "staticlib"),
        f.intersection(("--wpd", "--fwhole-program-devirt")) and o.lto != "thin",
        "--static" in f and "--dy-std" in f,
    ))


def tools(o, available=("user-ld", "ld.lld", "sysroot-ld", "path-ld")):
    """Representative non-Windows host. Availability is abstract, never probed."""
    t = o.cpu
    custom = o.root not in ("", "missing")
    root = o.root if custom else "default"
    if t.startswith("wasm"):
        return ("wasm-ld", root if custom and t in (P3, "wasm32-wasip2") else "bundled")
    if "-apple-" in t:
        return ("ld64.lld", root if custom else "sdk")
    if "-android" in t and not custom:
        root = "ndk"
    if not t.endswith("-linux-gnu") or o.lto or o.san == "hwaddress":
        return ("ld.lld" if "ld.lld" in available else None, root)
    candidates = ["user-ld", "ld.lld"] + (["sysroot-ld"] if custom else []) + ["path-ld"]
    return (next((x for x in candidates if x in available), None), root)


PROFILES = {
    "gnu": "", "archive": "--output-type=staticlib", "thin": "--lto=thin",
    "fullArchive": "--lto=full --output-type=staticlib",
    "iosNative": "--target arm64-apple-ios --output-type staticlib --lto=full --lto-staticlib-format=native",
    "macro": "--compile-macro", "obj": "--output-type=obj", "cjo": "--output-type=cjo",
    "chir": "--output-type=chir", "mingw": "--target=x86_64-w64-mingw32",
    "wasip3": "--target wasm32-unknown-wasip3 --sysroot=custom", "coverage": "--coverage -O3",
    "hwarm": "--target aarch64-linux-gnu --sanitize hwaddress",
    "badMacro": "--output-type=exe --compile-macro", "badSan": "--lto full --sanitize=address",
    "badSize": "-Oz --lto=thin", "badWin": "--target x86_64-windows-gnu --lto=thin",
    "badRoot": "--sysroot missing --target wasm32-wasip3",
}


def cli_checks():
    for argv in ("--backend gcc", "--sanitize", "--lto=x", "--output-type=no", "--target=arm-linux-android22",
                 "--target wasm32-apple-js", "--target=x86_64-apple-darwin-junk", "-O-1", "--unknown"):
        try:
            parse(argv.split())
        except ValueError:
            continue
        raise AssertionError(argv)
    o = parse("--backend=llvm -O -O9 --lto full --lto=thin -- --lto=full".split())
    require((o.level, o.lto, o.inputs) == ("3", "thin", ("--lto=full",)), "token precedence")
    for bad in ("--compile-macro --output-type exe", "--sanitize=thread --discard-eh-frame",
                "--sanitize-set-rpath", "--sanitize=address --sanitize-set-rpath --set-runtime-rpath",
                "--static --dy-std", "--wpd --lto full", "--output-type cjo",
                "--experimental --output-type=cjo --incremental-compile",
                "--lto=thin --output-type=staticlib a.bc", "--target=wasm32-wasip3 --wasm-threads"):
        require(conflicts(normalize(parse(bad.split()))), bad)
    require(conflicts(parse(["--sanitize=address"]), runtime=False), "sanitizer runtime")
    require(not conflicts(normalize(parse("-Os --coverage --lto=full".split()))), "coverage priority")
    require(normalize(parse(["--output-type=obj"])).ct == "exe", "default obj target")
    require(triple("x86_64-w64-mingw32") == WIN and triple("arm64-linux-gnu") == ARM, "target aliases")
    require(tools(Options(cpu=IOS, root="custom")) == ("ld64.lld", "custom"), "sdk override")
    require(tools(Options(cpu=triple("arm-linux-android"))) == ("ld.lld", "ndk"), "NDK")
    require(tools(Options(cpu="arm-linux-ohos"))[0] == "ld.lld", "OHOS")
    for bits in product((False, True), repeat=4):
        names = ("user-ld", "ld.lld", "sysroot-ld", "path-ld")
        available = {name for name, bit in zip(names, bits) if bit}
        for root, lto in product(("", "custom"), ("", "thin")):
            o = Options(root=root, lto=lto)
            valid = available - (set() if root else {"sysroot-ld"})
            if lto:
                valid &= {"ld.lld"}
            want = min(valid, key=names.index, default=None)
            require(tools(o, available)[0] == want, (o, available))
    print("[PASS] CLI parsing, option precedence, target/sysroot and 64 GNU linker searches")


# Opaque, distinct raw names. API and body have independent visited sets.
A, B, C, D, E = NAMES = ("pkg.T", "pkg.f", "pkg.g", "pkg.h", "pkg.k")
EDITS = ("same", "add", "delete", "sig", "srcUse", "body", "alias")
FAULTS = ("ok", "ast", "args", "specs", "plugin", "duplicate", "imports", "cjo", "published", "bc", "obj", "split", "ccOut")


def diff(edit):
    old = dict.fromkeys(NAMES, (0, 0, 0))
    new = old.copy()
    if edit == "add":
        del old[A]
    elif edit == "delete":
        del new[A]
    elif edit in ("sig", "srcUse", "body", "alias"):
        new[A] = (int(edit in ("sig", "alias")), int(edit == "srcUse"), int(edit == "body"))
    seeds = {(x, "api") for x in old.keys() ^ new.keys()}
    for x in old.keys() & new.keys():
        if old[x][:2] != new[x][:2]:
            seeds.add((x, "api"))
        if old[x][2] != new[x][2]:
            seeds.add((x, "body"))
    return frozenset(old), frozenset(new), frozenset(seeds)


def reverse_graph(mutant):
    edges = defaultdict(set)
    # Rebuild provider -> user from the serialized user -> used names.
    for user, kind, used in [(B, "api", A), (C, "body", B), (B, "api", D)]:
        edges[used, "api"].add((user, kind))
    for src, dst in [(A, E), (C, D), (D, C)]:
        if mutant == "cut-CHIR" and src == C:
            continue
        for kind in ("api", "body"):
            edges[src, kind].add((dst, "body"))
    if mutant != "skip-promotion":
        edges[D, "body"].add((D, "api"))  # inferred return type
    return edges


def stages(o, artifact):
    deps = {"frontend": set()}
    if o.output in ("cjo", "chir"):
        return deps
    if artifact != "obj":
        for i in ("1", "2"):
            deps["opt" + i] = {"frontend"}
            if not o.lto:
                deps["llc" + i] = {"opt" + i}
    if o.output == "staticlib":
        if o.lto:
            if o.fmt != "native":
                return deps
            deps["nativeLTO"] = {"opt1", "opt2"}
        deps["archive"] = set(deps)
    else:
        deps["emit" if o.output == "obj" else "link"] = set(deps)
    return deps


@dataclass(frozen=True)
class State:
    phase: str = "parse"
    seen: frozenset = EMPTY
    todo: frozenset = EMPTY
    reuse: frozenset = EMPTY
    artifact: str = "none"
    done: frozenset = EMPTY


def bfs(name, o, edit, fault, mutant=""):
    old, cur, seeds = diff(edit)
    graph = reverse_graph(mutant)
    disabled = ("--incremental-compile" not in o.flags or o.output == "chir"
                or "--coverage" in o.flags or o.cpu == "wasm32-js")
    full = disabled or fault in ("ast", "cjo", "args", "specs", "plugin", "duplicate", "imports") or edit == "alias"
    file = "bc" if o.lto else "obj"
    # Independent expected result for the fixed graph; no traversal calls.
    expected = EMPTY if edit == "same" else {A, E} if edit == "body" else set(NAMES)
    rollback = full or fault == "split" or (fault in ("published", file) if not expected else fault == "ccOut")
    todo = deque([State()])
    visited = set()
    terminals = Counter()
    while todo:
        s = todo.popleft()
        if s in visited:
            continue
        visited.add(s)
        require(not s.seen & s.todo, "duplicate processing")
        if s.phase == "parse":
            bad = conflicts(o)
            require(bad == name.startswith("bad"), f"conflict {name}")
            todo.append(replace(s, phase="reject" if bad else "diff"))
        elif s.phase == "diff":
            todo.append(replace(s, phase="walk", todo=EMPTY if full else seeds))
        elif s.phase == "walk" and s.todo:
            for node in sorted(s.todo):
                seen = s.seen | {node}
                nxt = (s.todo | graph[node]) - seen
                todo.append(replace(s, todo=nxt, seen=seen))
        elif s.phase == "walk":
            late = fault == "split" or (fault == "ccOut" if s.seen else fault in (file, "published"))
            fallback = full or (late and mutant != "skip-preflight")
            reuse = EMPTY if fallback else old - {x for x, _ in s.seen}
            hit = "none" if fallback or s.seen else file
            todo.append(replace(s, phase="run", reuse=reuse, artifact=hit))
        elif s.phase == "reject":
            terminals[s.phase] += 1
        else:
            require(not s.reuse & expected and s.reuse <= cur, "stale cached declaration")
            if expected and edit != "body" and not rollback:
                require((D, "api") in s.seen, "missing untyped promotion")
            require(s.reuse == (EMPTY if rollback else old - expected), "rollback or over-invalidation")
            require(s.artifact == (file if not rollback and not expected else "none"), "wrong cache artifact")
            plan = stages(o, s.artifact)
            require(s.done <= plan.keys() and all(plan[x] <= s.done for x in s.done), "stage order")
            if s.phase == "run":
                # Any failed stage discards the pending AST. Only successful
                # completion of every planned tool permits publication.
                todo.append(replace(s, phase="discard"))
                if s.done == plan.keys() or mutant == "early-commit":
                    todo.append(replace(s, phase="commit"))
                ready = [x for x in plan if x not in s.done and plan[x] <= s.done]
                require(ready or s.done == plan.keys(), "deadlocked driver DAG")
                for x in ready:
                    todo.append(replace(s, done=s.done | {x}))
            else:
                if s.phase == "commit":
                    require(s.done == plan.keys(), "premature publication")
                terminals[s.phase] += 1
    require(terminals["reject" if name.startswith("bad") else "commit"] == 1, "missing terminal")
    return len(visited)


def check_bfs():
    total = 0
    configs = {}
    for name, argv in PROFILES.items():
        prefix = "--experimental -O2 " + ("" if name == "cjo" else "--incremental-compile ")
        raw = parse((prefix + argv).split())
        o = configs[name] = normalize(raw)
        require(o == normalize(o), "non-idempotent normalization")
        if not name.startswith("bad"):
            expected_tool = {"iosNative": "ld64.lld", "wasip3": "wasm-ld", "hwarm": "ld.lld",
                             "thin": "ld.lld", "fullArchive": "ld.lld", "mingw": "ld.lld"}
            require(tools(o)[0] == expected_tool.get(name, "user-ld"), name)
        for edit, fault in product(EDITS, FAULTS):
            total += bfs(name, o, edit, fault)
    print(f"[PASS] Python BFS {total} distinct states across {len(configs)*len(EDITS)*len(FAULTS)} inputs")
    for mutant, name, edit, fault, expected in (
        ("cut-CHIR", "gnu", "delete", "ok", "stale cached declaration"),
        ("skip-promotion", "thin", "srcUse", "ok", "missing untyped promotion"),
        ("skip-preflight", "thin", "same", "bc", "rollback or over-invalidation"),
        ("early-commit", "iosNative", "body", "ok", "premature publication"),
    ):
        try:
            bfs(name, configs[name], edit, fault, mutant)
        except AssertionError as error:
            require(str(error) == expected, str(error))
            print(f"[NEG] BFS {mutant} detected ({error})")
        else:
            raise AssertionError(f"surviving mutant {mutant}")
    return total


def findings(files):
    """Report discrepancies only when the corresponding source branch is present.
    These are source-level witnesses, not executions of a compiled compiler.
    """
    def code(key):
        return files[key][1]

    def part(key, start, end):
        return code(key).partition(start)[2].partition(end)[0]

    def loc(key, token):
        path, src = files[key]
        return f"{path}:{src.count(chr(10), 0, src.index(token)) + 1}"

    found = []

    def report(key, token, text):
        if token in code(key):
            found.append(f"[FIND] {loc(key, token)} {text}")

    # Delete a cached type with a property accessor. Contrast the direct
    # children emitted by CollectDeletedTopLevelDecl with recursive cache
    # storage and recursive removal of the entire old subtree.
    children = {"T": ("T.p",), "T.p": ("T.p.get",)}
    removed = {"T", *children["T"]}
    required = {"T"}
    queue = ["T"]
    while queue:
        for child in children.get(queue.pop(), ()):
            required.add(child)
            queue.append(child)
    deletion = part("ASTDiff", "func CollectDeletedTopLevelDecl(", "func CompareMemberDecl(")
    if (required - removed == {"T.p.get"} and "for (member in topDecl.members) { ret.deletes.add(member.rawMangle) }" in deletion
            and "member.members" not in deletion and "VisitMember(member)" in code("ASTCacheCalculator")):
        report("ASTDiff", "for (member in topDecl.members) { ret.deletes.add",
               "Deleting T records T and property T.p but omits its cached getter T.p.get. "
               "Member deletion separately includes children at " + loc("ASTDiff", "for (child in sortedCache"))
    ser = part("Option", "func ToSerialized():", "private func AggressiveParallelCompileToSerializedString")
    full = part("Triple", "func ToFullTripleString()", "func GetEffectiveTripleString()")
    ios_targets = {triple(f"arm64-apple-ios{v}") for v in (11, 17)}
    serialized = {re.sub(r"ios[0-9.]+$", "ios-", t) for t in ios_targets}
    if (len(serialized) < len(ios_targets) and "target.ToFullTripleString()" in ser and "apiLevel" not in ser + full
            and "if (os == OSType.IOS) { triple += apiLevel }" in code("Triple")):
        report("Option", "target.ToFullTripleString(),",
               "iOS 11 and 17 have the same serialized cache target despite distinct LLVM triples. "
               "ToFullTripleString drops the deployment version at " + loc("Triple", "var systemStr = OSToString()"))
    backend = "CJNATIVEBackend"
    normal = part(backend, "func ProcessGenerationOfNormalCompile", "private func GenerateObjectCacheCopies")
    hit = part(backend, "func ProcessGenerationOfIncrementalNoChangeCompile", "private func ChainCompile")
    # The package and flag vector are unchanged. Only the foreign file's
    # content changes. Represent opt+llc by a version-preserving constructor.
    old_bc, new_bc = ("lib.bc", 1), ("lib.bc", 2)
    object_cache = {Path(old_bc[0]).stem: ("obj", old_bc[1])}
    stale = object_cache[Path(new_bc[0]).stem] != ("obj", new_bc[1])
    if (stale and "bcInputFiles" not in ser and "isForeignInput" not in hit.partition("var fileIdx:")[2]
            and "for (bcFile in driverOptions.bcInputFiles)" in code(backend)
            and "GenerateObjectCacheCopies(objFiles, bcPathToObjPath)" in normal):
        report(backend, 'let objFile = driverOptions.GetHashedObjFileName(file.fileName) + ".o"',
               "Non-LTO NO_CHANGE substitutes a cached .o even for foreign .bc inputs. "
               "Replacing lib.bc at the same path can reuse the old lib.o.")
    if ("GeneratePreprocessTools(frontendOutputFiles)" in normal and "GeneratePreprocessTools(inputs)" in hit
            and "inputs.add(tempFile)" in hit):
        report(backend, "let preprocessedFiles = GeneratePreprocessTools(inputs)",
               "LTO NO_CHANGE sends foreign bitcode through opt, while the normal path passes it through at "
               + loc(backend, "preprocessedFiles.add(fileInfo)"))
    target = "OptionAction"
    android = part(target, 'else if (StartsWith(envStr, "android"))', 'else if (envStr == "simulator")')
    if ("return false" not in android and "Errorln(" in android
            and "eprintln(RED_ERROR_MARK + value)" in code("Print")
            and "BasicErrorln(value)" in code("OptionSupport")):
        report(target, "if (apiLevel < 23 || apiLevel > 10000)",
               "aarch64-linux-android22 prints a range error but ParseTargetTriple returns true.")
        if "while (idx < envStr.size)" in android and "var idx: Int64 = 0" in android:
            report(target, "while (idx < envStr.size)",
                   "Scanning for the first digit accepts androidjunk31 as android31. "
                   "A digit-free suffix can retain a preceding target's API level.")
    darwin = part(target, 'if (parts[2] == "darwin")', 'if (StartsWith(parts[2], "ios"))')
    if "return true" in darwin and "parts.size" not in darwin:
        report(target, 'if (parts[2] == "darwin")',
               "x86_64-apple-darwin-junk succeeds because the fourth component is ignored.")
    ios = part(target, 'if (StartsWith(parts[2], "ios"))', "public func ParseTargetTriple")
    if "parts[2][3..]" in ios and "parts.size == 3" in ios and "parse(" not in ios:
        report(target, "opts.target.apiLevel = parts[2][3..]",
               "arm64-apple-iosjunk is accepted with a nonnumeric deployment version.")
    sysroot = part("DriverOptions", "if (id == ID.SYSROOT)", "if (id == ID.LINK_OPTION)")
    roots = ["missing", "custom"]
    last = parse(["--target", P3] + [f"--sysroot={root}" for root in roots])
    if ("invalidSysroot = true" in sysroot and "invalidSysroot = false" not in sysroot
            and "missing" in roots and not conflicts(normalize(last))):
        report("DriverOptions", "invalidSysroot = true",
               "A missing --sysroot followed by a valid one still rejects WASIp3 despite last-value precedence at "
               + loc("Option", "The last one is chosen."))
    ndk = part("Android_CJNATIVE", "func DeduceToolchainLibPath", "func AddCRuntimeLibraryPaths")
    if 'ArchType.ARM32' in ndk and "ArchType.X86_64" not in ndk and "lib/linux/x86_64" not in ndk:
        report("Android_CJNATIVE", 'FileUtil.JoinPath(selectedClangPath, "lib/linux/aarch64")',
               "For x86_64-linux-android31 the Clang runtime search adds the aarch64 subdirectory.")
    before = parse("--experimental --target arm64-apple-ios --lto=full --fobf-all".split())
    check = "if (target.os == OSType.IOS && IsObfuscationEnabled())"
    post = part("Option", "protected open func PerformPostActions()", "private func RefactAggressive")
    if (check in post and post.find(check) < post.find("if (!ReprocessObfuseOption())")
            and "enableObfAll" not in part("DriverOptions", "func IsObfuscationEnabled()", "func ParseOption(")
            and not conflicts(before) and conflicts(normalize(before))):
        report("Option", check, "--experimental --target arm64-apple-ios --lto=full --fobf-all passes the "
               "conflict check before obfuscation expands at " + loc("Option", "if (!ReprocessObfuseOption())"))
    paths = part("Option", "private func ReprocessOutputs()", "public func CheckWasmComponentOutput")
    def reprocess(output, directory):
        return None if output.is_absolute() else directory / output

    directory = Path("/build")
    first = reprocess(Path("app"), directory)
    if (first != reprocess(first, directory) and "outputDir = MaybeString(outputDirAbs)" in paths
            and "output = if (outputIsDir)" in paths):
        report("Option", "if (IsAbsolutePath(output))",
               "With --output-dir /build -o app, ReprocessOutputs produces /build/app and rejects it on a second pass.")
    for message in found:
        print(message)
    return len(found)


def tlc_command():
    # The local formal-workbench installation is outside PATH on some images.
    local = Path(os.getenv("TLC_HOME", ".tools/tla"))
    jars = [Path(os.environ[k]).expanduser().resolve()
            for k in ("TLA2TOOLS_JAR", "TLA2TOOLS", "TLC_JAR") if os.getenv(k)]
    jars += [p / "tla2tools.jar" for p in
             (HERE, Path.home(), Path.home()/".local/lib", Path("/usr/share/java"),
              Path("/usr/local/lib"), Path("/opt/tla"), local)]
    jar = next((p for p in jars if p.is_file()), None)
    java = shutil.which("java") or shutil.which(str(Path(os.environ.get("JAVA_HOME", local/"jre"))/"bin/java"))
    if java and jar:
        return [java, "-Xmx512m", "-XX:+UseParallelGC", "-cp", str(jar), "tlc2.TLC"]
    if shutil.which("tlc"):
        return [shutil.which("tlc")]
    return None


def check_tlc(states):
    command = tlc_command()
    if not command:
        print("[SKIP] TLC unavailable (set JAVA_HOME and TLA2TOOLS_JAR)")
        return
    for negative in (False, True):
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as td:
            work = Path(td)
            shutil.copyfile(HERE/"IncrDriverOpt.tla", work/"IncrDriverOpt.tla")
            cfg = (HERE/"IncrDriverOpt.cfg").read_text()
            if negative:
                cfg = cfg.replace("CutCHIR = FALSE", "CutCHIR = TRUE")
            (work/"IncrDriverOpt.cfg").write_text(cfg)
            env = dict(os.environ, HOME=td, TMPDIR=td, TMP=td, TEMP=td,
                       JAVA_TOOL_OPTIONS=f"-XX:-UsePerfData -Djava.io.tmpdir={td} -Duser.home={td}")
            result = subprocess.run(command + ["-workers", "1", "-metadir", "states", "-config",
                                    "IncrDriverOpt.cfg", "IncrDriverOpt.tla"], cwd=td, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
            log = result.stdout
            if negative:
                require(result.returncode != 0 and "Invariant NoStale is violated" in log, log[-2500:])
                print("[NEG] TLC caught the omitted CHIR dependency (NoStale)")
            else:
                count = re.search(r"([\d,]+) distinct states found, 0 states left", log)
                require(result.returncode == 0 and "No error has been found" in log and count, log[-2500:])
                actual = int(count[1].replace(",", ""))
                require(actual == states, f"TLC {actual} vs BFS {states} distinct states")
                print(f"[PASS] TLC checked {actual} distinct states, matching Python BFS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cjcj", type=Path, default=os.environ.get("CJCJ_ROOT") or DEFAULT,
                        help="compiler checkout (default CJCJ_ROOT or %(default)s)")
    args = parser.parse_args()
    start = time.monotonic()
    files = sources(args.cjcj.expanduser().resolve())
    count = findings(files)
    cli_checks()
    states = check_bfs()
    import check_incr_driver_opt_smt
    check_incr_driver_opt_smt.main()
    check_tlc(states)
    print(f"[PASS] IncrDriverOpt in {time.monotonic()-start:.2f}s, {count} non-blocking findings")


if __name__ == "__main__":
    try:
        main()
    except (OSError, AssertionError, RuntimeError, subprocess.SubprocessError, ImportError) as error:
        sys.exit(f"[FAIL] {error}")
