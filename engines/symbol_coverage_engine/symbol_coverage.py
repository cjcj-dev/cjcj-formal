#!/usr/bin/env python3
"""Source-level Cangjie and native formal coverage. No imports from the scanned trees.

Run without flags on the wave29 host. --rt/--cjcj/--stdlib/--stdx/--tools
accept either checkouts or scan directories. --formal selects the suite tree.
Evidence is read-only. Without matching replay receipts only L0/L1 are possible.
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import os
import re
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = Path("/root/cj_build")
os.environ.setdefault("TMPDIR", tempfile.gettempdir())
FORMAL = HERE.parents[1] if HERE.parent.name == "engines" else (HERE.parent if HERE.name == "scripts" else BUILD / "cjcj-formal")
REPOS = {
    "rt": ("cjcj-runtime", "wt_010_int_rt", "packages"),
    "cjcj": ("cjcj", "wt_010_int_cjcj", "packages"),
    # The third field is a receipt key, also used by the frozen VCGen inventories.
    "stdlib": ("cjcj-std", "wt_010_int_stdlib", "stdlib/libs/std"),
    "stdx": ("cjcj-stdx", "wt_010_perf_stdx_v2", "src/stdx"),
    "tools": ("cjcj-tools", "wt_010_int_tools", "packages"),
}
LEVELS = ("L0", "L1", "L2", "L3")
CJ_DECISIONS = frozenset("if match case while for && || ??".split())
C_DECISIONS = frozenset("if switch case while for && || ?".split())
TOKEN = re.compile(r'''//[^\n]*|/\*|\#+["']|"""|'{3}|["']|`[^`\n]+`|\w+|&&|\|\||\?\?|::|=>|<:|\S''')
BLOCK = re.compile(r"/\*|\*/")
ESC = re.compile(r"""[\\'"]|\$\{""")
IDENT = re.compile(r"`[^`]+`|[^\W\d]\w*")
DIRECTIVE = re.compile(r"(?m)^[ \t]*#(?:[^\n]*\\\r?\n)*[^\n]*")
TYPES = {"class", "enum", "struct", "interface", "extend"}
START = TYPES | set("func prop macro init main package import var let type alias foreign".split())
MODS = set(
    "public private protected internal open sealed abstract override static mut operator unsafe const redef foreign native synchronized exclave".split()
)


def lex(source, native=False):
    """Tokens and original character positions. Re-enter code inside string interpolation."""
    if native:
        source = DIRECTIVE.sub(lambda m: " " * len(m[0]), source)
    tokens, offsets = [], []

    def code(i, embedded=False):
        depth = 0
        while m := TOKEN.search(source, i):
            word = m[0]
            i = m.end()
            if word.startswith("//"):
                continue
            if word == "/*":
                level = 1
                while level and (b := BLOCK.search(source, i)):
                    level += 1 if b[0] == "/*" and not native else -int(b[0] == "*/")
                    i = b.end()
                if level:
                    raise ValueError(f"unclosed block comment at {m.start()}")
                continue
            if word[0] in "'\"#":
                if word.startswith("#") and len(word) > 1:
                    end = word[-1] + word[:-1]
                    i = source.find(end, i)
                    if i < 0:
                        raise ValueError(f"unclosed raw string at {m.start()}")
                    i += len(end)
                elif word[0] != "#":
                    while e := ESC.search(source, i):
                        i = e.end()
                        if e[0] == "\\":
                            i += 1
                        elif e[0] == "${" and not native:
                            i = code(i, True)
                        elif source.startswith(word, e.start()):
                            i = e.start() + len(word)
                            break
                    else:
                        raise ValueError(f"unclosed literal at {m.start()}")
                continue
            if embedded:
                if word == "{":
                    depth += 1
                if word == "}":
                    if not depth:
                        return i
                    depth -= 1
            tokens.append(word)
            offsets.append(m.start())
        return len(source)

    code(0)
    return tokens, offsets


def delimiters(words):
    pairs = {}
    stacks = {x: [] for x in "({["}
    close = dict(zip(")}]", "({["))
    for i, w in enumerate(words):
        if w in stacks:
            stacks[w].append(i)
        elif w in close and stacks[close[w]]:
            j = stacks[close[w]].pop()
            pairs[j] = i
            pairs[i] = j
    return pairs


def extract_symbols(source, native=False):
    """Return one record per explicit declaration, with exclusive decision counts."""
    t, pos = lex(source, native)
    pairs = delimiters(t)
    if not native:
        # Macro templates contain syntax as data. Discard before brace matching.
        a, b = [], []
        skip = 0
        for i, w in enumerate(t):
            if i < skip:
                continue
            if w == "quote" and t[i + 1 : i + 2] == ["("] and i + 1 in pairs:
                skip = pairs[i + 1] + 1
                continue
            a.append(w)
            b.append(pos[i])
        t, pos = a, b
        pairs = delimiters(t)
    nl = [m.start() for m in re.finditer("\n", source)]
    line = lambda i: bisect.bisect_left(nl, pos[i]) + 1
    n = len(t)
    t += [""] * 5
    pos += [len(source)] * 5
    symbols = []

    def record(i, j, end, kind, name, owner, body):
        signature = " ".join(source[pos[i] : pos[j] if body else pos[end] + len(t[end])].split())
        s = dict(
            name=name,
            qualified=".".join((*owner, name)),
            kind=kind,
            line=line(i),
            column=pos[i] - source.rfind("\n", 0, pos[i]),
            end_line=line(end),
            signature=signature,
            has_body=body,
            decisions=Counter(),
        )
        symbols.append(s)
        return s

    if native:
        # Walk all conditional source alternatives without relying on host predefines.
        i = 0
        while i < n:
            # A preprocessor fork can supply two alternative opening braces
            # with one common tail. Keep both conditions in the source metric.
            if t[i] == "{" and i not in pairs and (not pos[i] or source[pos[i] - 1] == "\n"):
                close = next(
                    (k for k in range(i + 1, n) if t[k] == "}" and source[pos[k] - 1] == "\n"), None
                )
                if close is not None:
                    pairs[i] = close
            if t[i] != "{" or i not in pairs:
                i += 1
                continue
            j = i - 1
            while j >= 0 and t[j] in ("const", "override", "final", "noexcept", "volatile", "&"):
                j -= 1
            if j < 1 or t[j] != ")" or j not in pairs:
                i += 1
                continue
            k = pairs[j] - 1
            if (
                k < 0
                or not IDENT.fullmatch(t[k])
                or t[k] in ("if", "while", "switch", "for", "catch", "__attribute__")
            ):
                i += 1
                continue
            start = k
            while start >= 2 and t[start - 1] == "::":
                start -= 2
            end = pairs[i]
            s = record(start, i, end, "native", t[k], t[start:k:2], True)
            s["decisions"].update(x for x in t[i + 1 : end] if x in C_DECISIONS)
            i = end + 1
    else:
        for k, w in enumerate(t[:n]):
            if w in ("{", "}") and k not in pairs:
                raise ValueError(f"unpaired {w} at line {line(k)}")

        def header(j, limit):
            while j < limit:
                w = t[j]
                if w in ("{", "}", ";") or w in START or w in MODS:
                    break
                if w == "@" and t[j + 1] not in ("local", "Local"):
                    break
                if w in ("(", "[") and j in pairs:
                    j = pairs[j] + 1
                else:
                    j += 1
            return j

        def visit(lo, hi, owner=(), parent=None, typ=None):
            i = lo
            test = False
            while i < hi:
                w = t[i]
                if w == "@":
                    j = i + 1
                    while j + 2 < hi and t[j + 1] in (".", "::"):
                        j += 2
                    test |= t[j] in ("Test", "TestCase", "Bench", "BenchCase")
                    i = j + 1
                    if t[i] in ("[", "(") and i in pairs:
                        i = pairs[i] + 1
                    continue
                if (
                    w in TYPES
                    and t[i + 1] not in (".", "::", "{")
                    and (i == 0 or t[i - 1] not in (".", "::"))
                ):
                    j = i + 1
                    if w == "extend" and t[j] == "<":
                        d = 1
                        j += 1
                        while j < hi and d:
                            d += (t[j] == "<") - (t[j] == ">")
                            j += 1
                    name = t[j]
                    op = header(j + 1, hi)
                    if t[op] == "{" and op in pairs:
                        if not test:
                            visit(
                                op + 1,
                                pairs[op],
                                (*owner, name),
                                None,
                                name if w in ("class", "struct") else None,
                            )
                        test = False
                        i = pairs[op] + 1
                        continue
                kind = w
                name = None
                j = i + 1
                if w in ("func", "prop", "macro") and t[j] != "package":
                    op_start = i
                    while op_start > 0 and t[op_start - 1] in MODS:
                        op_start -= 1
                    if w == "func" and "operator" in t[op_start:i]:
                        kind = "operator func"
                        first = j
                        if t[j : j + 3] == ["(", ")", "("]:
                            j += 2
                        else:
                            while j < hi and t[j] != "(" and j - first < 4:
                                j += 1
                        name = "".join(t[first:j])
                    elif IDENT.fullmatch(t[j]):
                        name = t[j]
                        j += 1
                        if t[j] == "<":
                            while j < hi and t[j] not in ("(", "{", ";", "}"):
                                j += 1
                elif (
                    w in ("init", "main", typ)
                    and t[j] == "("
                    and (i == 0 or t[i - 1] not in (".", "::", "func"))
                ):
                    if w == typ:
                        kind = "primary init"
                        name = "init"
                    elif w == "init" and i and t[i - 1] == "~":
                        name = kind = "~init"
                    else:
                        name = w
                if name and (kind == "prop" and t[j] == ":" or t[j] == "(" and j in pairs):
                    after = j + 1 if kind == "prop" else pairs[j] + 1
                    op = header(after, hi)
                    body = op < hi and t[op] == "{" and op in pairs
                    if kind in ("primary init", "main") and not body:
                        i += 1
                        continue
                    end = pairs[op] if body else op - 1
                    if not test:
                        start = (
                            op_start + t[op_start:i].index("operator")
                            if kind == "operator func"
                            else i - int(kind == "~init")
                        )
                        s = record(start, op, end, kind, name, owner, body)
                        if kind != "prop":
                            s["decisions"].update(x for x in t[j + 1 : after - 1] if x in CJ_DECISIONS)
                        if body:
                            visit(op + 1, end, (*owner, name), s)
                    test = False
                    i = end + 1
                    continue
                if w in ("var", "let", ";", "}"):
                    test = False
                if parent is not None and w in CJ_DECISIONS:
                    parent["decisions"][w] += 1
                i += 1

        visit(0, n)
    for row in symbols:
        row["branches"] = sum(row["decisions"].values())
    return symbols


def production(path):
    if path.suffix not in (".cj", ".c", ".cpp", ".h", ".hpp", ".cc", ".inc"):
        return False
    if set(path.parts[:-1]) & {
        "tests",
        "test",
        "testdata",
        "compiler_unittest",
        "target",
        ".git",
        "fixtures",
        "__tests__",
    }:
        return False
    # std.unittest and stdx.unittest ship as libraries. sema/src/Test implements the compiler.
    if path.name.startswith("test_") and "unittest" not in path.parts:
        return False
    return not path.stem.endswith(("_test", "TestFixtures", "TestSupport"))


def checkout(key):
    name, fallback, _ = REPOS[key]
    if root := os.environ.get(key.upper() + "_ROOT"):
        return Path(root).resolve()
    for candidate in (FORMAL / "repos" / name, FORMAL.parent / name):
        if candidate.is_dir():
            return candidate.resolve()
    return (BUILD / fallback).resolve()


def checkout_path(key, rel):
    return rel.removeprefix("stdlib/") if key == "stdlib" else rel


def sources(args=None):
    for key, (_, wt, prefix) in REPOS.items():
        root = getattr(args, key, checkout(key)).resolve()
        physical = checkout_path(key, prefix)
        tree = root / physical if (root / physical).is_dir() else root / prefix
        if not tree.is_dir() and root.as_posix().endswith("/" + physical):
            tree = root
        if not tree.is_dir():
            raise ValueError(f"Expected checkout or {physical} at {root}")
        for path in sorted(tree.rglob("*")):
            rel = Path(prefix) / path.relative_to(tree)
            if production(rel) and path.is_file():
                yield key, rel.as_posix(), path


ALIASES = {k: k for k in REPOS}
ALIASES.update({v[0]: k for k, v in REPOS.items()})
ALIASES.update(compiler="cjcj", runtime="stdlib", cjcjruntime="rt")
ALIASES["cangjie-compiler"] = "cjcj"
ALIASES.update({"cangjie-runtime": "stdlib", "cangjie-stdx": "stdx", "std": "stdlib"})


def entries(item, scope="", repo=""):
    """Flatten manifests without merging records from different files or models."""
    if isinstance(item, list):
        for row in item:
            yield from entries(row, scope, repo)
        return
    if not isinstance(item, dict):
        return
    repo = str(item.get("repo") or item.get("repository") or repo).lower().replace("_", "-")
    scope = str(
        item.get("proof")
        or item.get("model")
        or item.get("case")
        or item.get("harness")
        or item.get("name")
        or scope
    )
    rel = item.get("file") or item.get("path")
    if rel:
        key = ALIASES.get(repo, repo)
        if key == "stdlib" and rel.startswith("libs/std/"):
            rel = "stdlib/" + rel
        yield key, str(Path(rel)), scope, item
        return
    for name, rows in item.get("models", {}).items():
        yield from entries(rows, name, repo)
    for k in ("anchors", "harnesses", "targets", "sources", "files", "cases", "specs"):
        if k in item:
            yield from entries(item[k], scope, repo)
    for k, v in item.items():
        if "/" in k and isinstance(v, list):
            yield from entries(dict(file=k, symbols=v), scope, repo)


def references(row):
    for field in ("symbols", "symbol", "functions", "function", "identifiers", "anchors"):
        vals = row.get(field, [])
        for val in vals if isinstance(vals, list) else [vals]:
            line = row.get("line")
            if isinstance(val, dict):
                line = val.get("line", val.get("lines", line))
                val = val.get("name") or val.get("symbol") or val.get("function")
            if not isinstance(val, str):
                continue
            for key in ("declarations", "declaration_lines", "lines"):
                if isinstance(row.get(key), dict):
                    line = row[key].get(val, line)
            for site in row.get("sites", []):
                if site.get("name") == val:
                    line = site.get("line")
            if isinstance(line, str) and re.fullmatch(r"\d+-\d+", line):
                line = int(line.split("-")[0])
            lines = line if isinstance(line, list) else [line]
            yield val.strip(), {x for x in lines if isinstance(x, int)}


DECL = re.compile(
    r"(?:(?:public|private|internal|protected|override|static|mut|unsafe|open|const|foreign|exclave|operator|redef|abstract)\s+)*(?P<decl>(?:func|macro|prop)\s+|~?init\s*\()"
)
SIMPLE = re.compile(r"(?:`[^`]+`|[^\W\d]\w*)(?:(?:\.|::)(?:`[^`]+`|[^\W\d]\w*))*")


def resolve(rows, ref, lines):
    """Require a unique declaration. A call, type name or body substring is insufficient."""
    if not ref:
        return [], "empty"
    m = DECL.match(ref)
    if m:
        # Compare the actual declaration prefix, with a token boundary at its end.
        prefix = " ".join(ref[m.start("decl") :].split())
        requires_body = prefix.endswith("{")
        if requires_body:
            prefix = prefix[:-1].rstrip()
        rx = re.compile(
            re.escape(prefix) + (r"(?!\w)" if prefix[-1].isalnum() or prefix[-1] == "_" else "")
        )
        candidates = [
            s
            for s in rows
            if (not requires_body or s["has_body"])
            and rx.match(re.sub(r"^operator (?:const )?", "", s["signature"]))
        ]
    elif lines and "." in ref and re.fullmatch(r"[\w.`]+\.[^\w\s.]+", ref):
        # Qualified operators (e.g. Key.!=) require the exact owner, token
        # and declaration line. Never use a bare punctuation substring.
        candidates = [s for s in rows if s["kind"] == "operator func" and s["qualified"] == ref]
    elif SIMPLE.fullmatch(ref):
        q = ref.replace("::", ".")
        candidates = [s for s in rows if s["qualified"] == q or ("." not in q and s["name"] == q)]
    elif re.fullmatch(r"(?:[\w`]+\.)*[\w`]+\(.*", ref):
        q = ref.split("(")[0]
        # A bare call expression can be an arbitrary use site in a manifest.
        # Accept a parameterized selector only when a typed signature was supplied.
        if ":" not in ref:
            return [], "non_declaration"
        candidates = [
            s
            for s in rows
            if (s["name"] == q or s["qualified"] == q)
            and s["signature"].removeprefix("func ").startswith(ref.rsplit(".", 1)[-1])
        ]
    else:
        return [], "non_declaration"
    if not candidates:
        return [], "unresolved"
    if lines:
        chosen = [s for s in candidates if s["line"] in lines]
        if chosen and len(chosen) == len({s["line"] for s in chosen}):
            return chosen, "matched"
        if not chosen:
            return [], "line_mismatch"
    if len(candidates) != 1:
        return [], "ambiguous"
    return candidates, "matched"


def manifests(formal, wave24=None, wave25=None):
    for sub in ("tla", "cbmc", "llvm_smt", "vcgen", "abi_matrix"):
        for path in sorted((formal / sub).rglob("anchors.json")):
            yield path.parent.relative_to(formal).as_posix(), path
    for label, root in [("wave24", wave24), ("wave25", wave25)]:
        if root and Path(root).is_dir():
            for path in sorted(Path(root).glob("*/**/anchors.json")):
                yield label + "/" + path.parent.relative_to(root).as_posix(), path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fingerprint(folder):
    h = hashlib.sha256()
    suffixes = (".py", ".cfg", ".tla", ".ll", ".json", ".c", ".cj", ".h", ".inc", ".sh")
    if (folder / "paired_smt.py").is_file():
        # Paired suites can load theorem definitions, policies and source pins as data.
        suffixes += (".txt", ".sha256")
    for p in sorted(folder.rglob("*")):
        if p.suffix not in suffixes or not p.is_file():
            continue
        # TLC writes timestamped trace-explorer modules alongside specs
        # after negative controls. These ignored outputs vary on every run.
        if re.fullmatch(r".+_TTrace_\d+\.tla", p.name) and not p.with_suffix(".cfg").exists():
            continue
        if p.parent != folder and p.relative_to(folder).parts[0] in (
            "build",
            "probe",
            "nested",
            "scratch",
            "tool",
        ):
            continue
        h.update(str(p.relative_to(folder)).encode() + b"\0" + bytes.fromhex(digest(p)))
    return h.hexdigest()


def abi_guards(script):
    """Explicit symbol checks from check_abi_6repos.py. Never expand a package glob."""
    code = script.read_text()
    for path, name in re.findall(r'\("(packages/rt_\w+/[^"]+\.cj)", "(\w+)"\)', code):
        yield "rt", path, name
    guards = [
        ("rt", "packages/rt_wasm/wasm_threads.cj", "ctxPtr", "func ctxPtr"),
        ("cjcj", "packages/codegen/src/IRBuilderTypeInfo.cj", "GetAlign", '"ti.align"'),
        (
            "cjcj",
            "packages/codegen/src/EmitPackageIR.cj",
            "EmitPrespecializedTypeInfoRecord",
            "EmitPrespecializedTypeInfoRecord",
        ),
        (
            "tools",
            "packages/cjpm/src/config/wasm_target.cj",
            "canonicalWasmTarget",
            "canonicalWasmTarget",
        ),
        ("stdx", "src/stdx/net/tls/native/provider_helper.c", "GetCertSha256Hex", "GetCertSha256Hex"),
    ]
    for name in ("CJ_TLS_DYN_SetSession", "CJ_TLS_DYN_AddSession"):
        guards.append(("stdx", "src/stdx/net/tls/native/sessions.c", name, name))
    for key, path, name, needle in guards:
        if needle in code and Path(path).name in code:
            yield key, path, name


def add_hit(sym, level, suite, scope):
    sym["level"] = max(level, sym["level"])
    hit = dict(level=level, suite=suite, scope=scope)
    if hit not in sym.setdefault("evidence", []):
        sym["evidence"].append(hit)


def score(files, args):
    book = json.loads(args.evidence.read_text()) if args.evidence.is_file() else {}
    runs = book.get("runs", {})
    checks = book.get("sources", {})
    suites = {}
    misses = []

    def current(key, rel):
        return checks.get(key + "/" + rel) == files[key, rel]["sha256"]

    for suite, path in manifests(args.formal, args.wave24, args.wave25):
        run = runs.get(suite, {})
        valid = bool(run) and run.get("suite_hash") == fingerprint(path.parent)
        models = (
            run.get("models", {})
            if (
                valid
                and run.get("exit_code") == 0
                and not suite.startswith(("cbmc", "abi_matrix"))
                and "mc_binary_lowering" not in suite
            )
            else {}
        )
        counts = Counter()
        detail = suites[suite] = dict(
            manifest=str(path),
            exit_code=run.get("exit_code"),
            suite_hash_matches=valid,
            models=models,
            counts=counts,
        )
        data = json.loads(path.read_text())
        for key, rel, scope, row in entries(data):
            counts["entries"] += 1
            if (key, rel) not in files:
                counts["outside_inventory"] += 1
                continue
            counts["in_inventory"] += 1
            src = files[key, rel]
            model = models.get(scope)
            deep = model and model.get("positive") and model.get("negative") and current(key, rel)
            if model and not current(key, rel):
                counts["stale_receipt"] += 1
            for ref, lines in references(row):
                resolved, reason = resolve(src["symbols"], ref, lines)
                counts[reason] += 1
                if not resolved:
                    if reason in ("ambiguous", "line_mismatch"):
                        misses.append([suite, key, rel, ref, reason])
                    continue
                for sym in resolved:
                    add_hit(sym, "L2" if deep else "L1", suite, scope)
        if not counts["entries"]:
            raise ValueError(f"Unrecognized manifest schema: {path}")
        if not counts["in_inventory"]:
            detail["note"] = "no inventory paths"
    # The earliest models predate anchors.json. Their module headers explicitly
    # pair a production path with the names of the racing operations.
    legacy = args.formal / "tla/existing"
    if legacy.is_dir():
        run = runs.get("tla/existing", {})
        valid = run.get("exit_code") == 0 and run.get("suite_hash") == fingerprint(legacy)
        models = run.get("models", {}) if valid else {}
        suites["tla/existing"] = dict(
            exit_code=run.get("exit_code"), models=models, suite_hash_matches=valid
        )
        for spec in sorted(legacy.glob("*.tla")):
            head = spec.read_text().split("EXTENDS")[0]
            for rel in re.findall(r"packages/rt_\w+/[\w/]+\.cj", head):
                if ("rt", rel) not in files:
                    continue
                for name in sorted(set(re.findall(r"\b[a-z]\w*[A-Z]\w*\b", head))):
                    for sym in resolve(files["rt", rel]["symbols"], name, set())[0]:
                        level = "L2" if spec.stem in models and current("rt", rel) else "L1"
                        add_hit(sym, level, "tla/existing", spec.name)
    abi = args.formal / "abi_matrix/check_abi_6repos.py"
    if abi.exists():
        hits = 0
        for key, path, name in abi_guards(abi):
            if (key, path) not in files:
                continue
            for sym in resolve(files[key, path]["symbols"], name, set())[0]:
                add_hit(sym, "L1", "abi_matrix", "check_abi_6repos.py")
                hits += 1
        suites["abi_matrix"] = dict(script=str(abi), matched=hits)
    probes = []
    for profile in book.get("profiles", []):
        suite = profile["suite"]
        if not suites.get(suite, {}).get("suite_hash_matches") or profile.get("exit_code") != 0:
            continue
        harness = profile["harness"]
        # Some harnesses include the same C file more than once under different
        # platform defines. gcov reports the macro-expanded function name.
        # Only accept plain renames in this exact harness at the same source line.
        harness_path = args.formal / harness
        if not harness_path.is_file() or not harness_path.resolve().is_relative_to(
            (args.formal / suite).resolve()
        ):
            continue
        aliases = defaultdict(set)
        for original, alias in re.findall(
            r"(?m)^[ \t]*#define[ \t]+(\w+)[ \t]+(\w+)[ \t]*$", harness_path.read_text()
        ):
            aliases[alias].add(original)
        accepted = 0
        for key, rel, name, line, count in profile["hits"]:
            if count <= 0 or (key, rel) not in files or not current(key, rel):
                continue
            found = [
                s
                for s in files[key, rel]["symbols"]
                if s["kind"] == "native" and s["name"] in ({name} | aliases[name]) and s["line"] == line
            ]
            if len(found) == 1:
                add_hit(found[0], "L3", suite, harness)
                accepted += 1
        probes.append(dict(harness=harness, matched=accepted, executed=len(profile["hits"])))
    for suite, run in runs.items():
        if not suites.get(suite, {}).get("suite_hash_matches") or run.get("exit_code") != 0:
            continue
        for probe in run.get("direct", []):
            matches = 0
            for key, rel, ref in probe["calls"]:
                if (key, rel) not in files or not current(key, rel):
                    continue
                for sym in resolve(files[key, rel]["symbols"], ref, set())[0]:
                    if sym["has_body"]:
                        add_hit(sym, "L3", suite, probe["file"])
                        matches += 1
            probes.append(
                dict(
                    suite=suite,
                    harness=probe["file"],
                    matched=matches,
                    bindings=len(probe["calls"]),
                    result=probe["result"],
                )
            )
    standalone = []
    for family in ("tla", "cbmc", "llvm_smt", "vcgen", "abi_matrix"):
        for f in sorted((args.formal / family).rglob("*.py")):
            if not (f.parent / "anchors.json").is_file():
                standalone.append(str(f.relative_to(args.formal)))
    return dict(
        suites=suites,
        manifest_count=sum("manifest" in s for s in suites.values()),
        standalone_scripts=standalone,
        ambiguous_or_stale=misses,
        live_probes=probes,
    )


def aggregate(rows):
    totals = Counter(
        dict.fromkeys(["files", "total_symbols", "branches", "declarations_only", *LEVELS], 0)
    )
    by_level = Counter(dict.fromkeys(LEVELS, 0))
    bodies = Counter(dict.fromkeys(LEVELS, 0))
    decisions = Counter()
    kinds = Counter()
    for row in rows:
        if "level" in row:
            totals["branches"] += row["branches"]
            totals["total_symbols"] += 1
            totals[row["level"]] += 1
            totals["declarations_only"] += int(not row["has_body"])
            if row["has_body"]:
                bodies[row["level"]] += 1
            by_level[row["level"]] += row["branches"]
            kinds[row["kind"]] += 1
        else:
            for key in totals:
                totals[key] += row[key]
            bodies.update(row["implementations_by_level"])
            by_level.update(row["branches_by_level"])
            kinds.update(row["kinds"])
        decisions.update(row["decisions"])
    if (
        totals["total_symbols"] != sum(totals[k] for k in LEVELS)
        or sum(by_level.values()) != sum(decisions.values())
        or totals["branches"] != sum(decisions.values())
    ):
        raise ValueError("Inconsistent aggregation")
    return dict(
        totals,
        branches_by_level=by_level,
        implementations_by_level=bodies,
        decisions=decisions,
        kinds=kinds,
    )


def package(key, rel, src):
    decl = re.search(r"(?m)^\s*(?:macro\s+)?package\s+([\w.\x3a`]+)", src)
    name = decl[1] if decl else None
    if key in ("rt", "cjcj", "tools"):
        return rel.split("/")[1], name
    parts = Path(rel).parts[len(Path(REPOS[key][2]).parts) : -1]
    if "native" in parts:
        parts = parts[: parts.index("native")]
    return name or ".".join(("std" if key == "stdlib" else "stdx", *parts)), name


def analyze(args):
    files = {}
    for key, rel, path in sources(args):
        data = path.read_bytes()
        src = data.decode("utf-8-sig")
        try:
            syms = extract_symbols(src, path.suffix != ".cj")
        except ValueError as e:
            raise ValueError(f"{path}: {e}") from e
        pkg, decl = package(key, rel, src)
        for s in syms:
            s["level"] = "L0"
        files[key, rel] = dict(
            package=pkg, declared_package=decl, sha256=hashlib.sha256(data).hexdigest(), symbols=syms
        )
    audit = score(files, args)
    repos = {}
    for key, (name, wt, prefix) in REPOS.items():
        tree = {}
        groups = defaultdict(list)
        for (repo, rel), row in files.items():
            if repo != key:
                continue
            stats = aggregate(row["symbols"])
            stats["files"] = 1
            row.update(stats)
            tree[checkout_path(key, rel)] = row
            groups[row["package"]].append(row)
        if not tree:
            raise ValueError(f"No production files for {name}")
        packages = {k: aggregate(groups[k]) for k in sorted(groups)}
        totals = aggregate(packages.values())
        if totals != aggregate(tree.values()):
            raise ValueError(f"Package roll-up mismatch in {name}")
        repos[name] = dict(
            totals, source=str(getattr(args, key)), prefix=checkout_path(key, prefix), packages=packages, by_file=tree
        )
    return dict(schema_version=1, totals=aggregate(repos.values()), repos=repos, audit=audit)


def top(repo):
    rows = [
        (s["branches"], path, s["line"], s["column"], s["qualified"])
        for path, f in repo["by_file"].items()
        for s in f["symbols"]
        if s["level"] == "L0"
    ]
    return sorted(rows, key=lambda x: (-x[0], *x[1:]))[:50]


def markdown(report):
    audit = report["audit"]
    nmodel = sum(bool(r.get("models")) for r in audit["suites"].values())
    incomplete = [
        suite for suite, row in audit["suites"].items() if row.get("exit_code") not in (0, None)
    ]
    lines = [
        "# 五仓符号级形式化覆盖报告",
        "",
        "| 仓库 | 包 | 文件 | 符号 | L0 | L1 | L2 | L3 | L2 + L3 占比 | 源码决策点 | L0 决策点 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    repos = report["repos"]
    npkg = sum(len(r["packages"]) for r in repos.values())
    for name, r in [*repos.items(), ("**合计**", report["totals"])]:
        pct = 100 * (r["L2"] + r["L3"]) / max(1, r["total_symbols"])
        vals = [
            len(r["packages"]) if "packages" in r else npkg,
            r["files"],
            r["total_symbols"],
            *(r[k] for k in LEVELS),
        ]
        lines.append(
            "| "
            + name
            + " | "
            + " | ".join(f"{v:,}" for v in vals)
            + f" | {pct:.2f}% | {r['branches']:,} | {r['branches_by_level']['L0']:,} |"
        )
    t = report["totals"]
    bodies = t["implementations_by_level"]
    lines.extend(
        [
            "",
            f"仅统计有函数体的实现时，共 {sum(bodies.values()):,} 个，其中 L0 {bodies['L0']:,} 个、L1 {bodies['L1']:,} 个、L2 {bodies['L2']:,} 个、L3 {bodies['L3']:,} 个。",
            "",
            "## 统计口径",
            "",
            f"- 按声明位置去重，每个符号只计最高等级。共读取 {audit['manifest_count']} 份锚点清单，另查 ABI 守卫与早期 TLA+ 模型。{nmodel} 个套件有可定位的正向验证与负对照记录。",
            "- **L0** 暂无可唯一归属的引用。仅文件命中、类型名、普通代码片段和无法区分的重载均不加分。",
            "- **L1** 有明确声明锚点或结构、ABI、MC 检查。未通过、超时或缺少对应负对照证据的模型最多计入此级。",
            "- **L2** 声明明确关联到形式模型，回放成功且有相应负对照被拒绝的记录。模型只覆盖选定性质。",
            "- **L3** 有生产代码直连证据。统计 CBMC 验证桩正向运行中 gcov 实测调用的原生函数，以及已编译运行的探针中能定位到特定声明的直接调用。执行命中不代表所有路径已证明。",
            f"- 包含仓颉显式声明和 C/C++ 函数定义，按源码统计各平台变体。其中 {t['declarations_only']:,} 个仓颉声明没有函数体，单独标记。保留随库发布的 unittest API，排除测试目录、测试文件、测试夹具、构建产物及测试注解作用域。",
            "- 运行时、编译器和工具按 packages 下的项目分组，两个标准库按声明包分组，原生实现随所属目录归包。文件路径相对仓库根目录。",
            "- 每个 if（含 else if）、match、case、while、for、&&、||、?? 各计一次。原生代码以 switch 和三元问号替代 match 和 ??。局部函数单独计数。决策点用于排序，不能用来推算已执行的分支比例。",
            "- 证据与套件、源码摘要绑定。可在 JSON 的 audit 中查阅模型回放、未消歧的引用和探针命中情况，在各仓 by_file 中查看签名、位置、决策点及证据。",
            "",
        ]
    )
    if incomplete:
        lines.extend(
            [
                "## 回放限制",
                "",
                f"以下 {len(incomplete)} 个套件的完整回放未成功，原因包括锚点变化、超时或缺少 CBMC。其回放不计入 L2。单独编译并成功运行的正向探针仍可提供 L3 证据。",
                "",
                "、".join(f"`{suite}`" for suite in incomplete),
                "",
            ]
        )
    for name, repo in repos.items():
        lines.extend(
            [
                f"## {name} · L0 决策点最多的 50 个符号",
                "",
                "| 排名 | 决策点 | 符号 | 源文件与行列 |",
                "|---:|---:|---|---|",
            ]
        )
        for rank, (branches, path, line, col, symbol) in enumerate(top(repo), 1):
            clean = symbol.replace("|", r"\|").replace("`", "")
            lines.append(f"| {rank} | {branches} | `{clean}` | `{path}:{line}:{col}` |")
        lines.append("")
    return "\n".join(lines)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as tmp:
        tmp.write(text)
        os.fchmod(tmp.fileno(), 0o644)
    os.replace(tmp.name, path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key, (_, wt, _) in REPOS.items():
        parser.add_argument("--" + key, type=Path, default=checkout(key))
    parser.add_argument("--formal", type=Path, default=FORMAL)
    for n in (24, 25):
        parser.add_argument(f"--wave{n}", type=Path, default=None)
    parser.add_argument("--json", type=Path, default=HERE / "coverage_summary.json")
    parser.add_argument("--markdown", type=Path, default=HERE / "SYMBOL_COVERAGE_REPORT.md")
    parser.add_argument("--evidence", type=Path, default=HERE / "verification_evidence.json")
    args = parser.parse_args(argv)
    if not args.evidence.exists():
        print("No replay receipts. Only structural credit can be assigned.", file=sys.stderr)
    if not args.formal.is_dir():
        parser.error(f"Missing suite directory {args.formal}")
    result = analyze(args)
    write(args.json, json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    write(args.markdown, markdown(result))
    for name, row in [*result["repos"].items(), ("Total", result["totals"])]:
        print(name, *(f"{k}={row[k]}" for k in ("files", "total_symbols", *LEVELS, "branches")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
