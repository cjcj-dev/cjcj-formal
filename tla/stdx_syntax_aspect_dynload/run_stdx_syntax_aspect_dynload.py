#!/usr/bin/env python3
"""Read-only source checks, algorithmic BFS, SMT and TLC. No stdx build or FFI.

Use Python 3.10+ with z3-solver. Pass --stdx CHECKOUT or set STDX_ROOT.
The positive models use normalized CSTs with root-only preWhiteSpace,
supported constructor exits, and serialized POSIX selection followed by
quiescent terminal unload. Findings exercise source cases separately.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import deque
from dataclasses import dataclass, replace
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = "StdxSyntaxAspectDynload"
DEFAULT_ROOT = "/root/cj_build/wt_010_stdx"
BOOL = (False, True)


def require(test, detail):
    if not test:
        raise RuntimeError(detail)


def anchors(root):
    spec = json.loads((HERE / "anchors.json").read_text())
    require(spec["repo"] == "cangjie-stdx", "wrong source repository")
    sources = {}
    count = 0
    for entry in spec["models"][MODEL]:
        name = entry["file"]
        src = (root / name).read_text(encoding="utf-8")
        sources[name.removeprefix("src/stdx/")] = src
        for symbol in entry["symbols"]:
            require(re.search(r"\b" + re.escape(symbol) + r"\b", src),
                    f"missing {name} symbol {symbol}")
            count += 1
        for pattern in entry.get("patterns", []):
            require(re.search(pattern, src), f"missing {name} pattern {pattern}")
    require(count > 0, "empty anchors")
    print(f"[OK] {root}  {len(sources)} source files, {count} symbols")
    return sources


class Violation(Exception):
    """A named invariant failure. An unrelated exception never kills a mutant."""


def check(condition, name):
    if not condition:
        raise Violation(name)


def bfs(label, seeds, step, mutants):
    initial = tuple(seeds)

    def explore(fault):
        seen = set(initial)
        queue = deque(seen)
        edges = terminals = 0
        while queue:
            state = queue.popleft()
            outgoing = 0
            try:
                for nxt in step(state, fault):
                    edges += 1
                    outgoing += 1
                    if nxt not in seen:
                        seen.add(nxt)
                        queue.append(nxt)
            except Violation as exc:
                if fault and exc.args[0] == mutants[fault]:
                    return
                raise RuntimeError(f"{label} {exc} at {state!r}") from exc
            terminals += outgoing == 0
        require(not fault, f"{label} failed to detect {fault}")
        require(edges and terminals, f"{label} incomplete exploration")
        print(f"[BFS] {label}  {len(seen)} states, {edges} edges, {terminals} terminal states")

    explore(None)
    for fault in mutants:
        explore(fault)
    print(f"[NEG] {label} detected " + ", ".join(mutants))


# The normalized syntax fragment is an addition of identifiers or parenthesized
# additions. Recover internal gaps from positions rather than copying whitespace.
def advance(pos, text):
    parts = text.replace("\r\n", "\n").split("\n")
    return (pos[0] + len(parts) - 1, (pos[1] if len(parts) == 1 else 1) + len(parts[-1]))


def location(text):
    return text.count("\n") + 1, len(text) - text.rfind("\n")


def leading(text):
    text = text.replace("\r\n", "\n")
    runs, n = [], 0
    for i, c in enumerate(text):
        if c not in " \n":
            break
        n += 1
        if i + 1 < len(text) and text[i + 1] != c:
            runs.append(c * n)
            n = 0
    return "".join(runs)


def parse(text):
    raw = text.replace("\r\n", "\n")
    pre = leading(text)
    matches = list(re.finditer(r"/\*[^*]*\*/|\w+|[+()]", raw))
    # Build terminals and trivia from source locations, grouping parentheses.
    levels = [[]]
    at = location(pre)
    for match in matches:
        dest = location(raw[:match.start()])
        if dest[0] > at[0]:
            levels[-1].append("\n" * (dest[0] - at[0]))
            at = dest[0], 1
        if dest[1] > at[1]:
            levels[-1].append(" " * (dest[1] - at[1]))
        tok = match.group()
        if tok == "(":
            levels.append([])
        levels[-1].append(tok)
        if tok == ")":
            child = tuple(levels.pop())
            levels[-1].append(child)
        at = advance(dest, tok)
    require(len(levels) == 1, "unbalanced input")
    # Group operands with the operator and reject missing/extra operands.
    def expr(items):
        significant = [x for x in items if isinstance(x, tuple) or
                       not (x.isspace() or x.startswith("/*"))]
        require(len(significant) == 3 and significant[1] == "+", "expected binary expression")
        for item in significant[::2]:
            if isinstance(item, tuple):
                expr(item[1:-1])
            else:
                require(item.isidentifier(), "expected identifier")
    expr(levels[0])
    return pre, tuple(levels[0])


def endpoint(node, pos):
    if isinstance(node, str):
        return advance(pos, node)
    for child in node:
        pos = endpoint(child, pos)
    return pos


def trees():
    gaps = ("", "  ", "\n", "\r\n  ", " /*文*/ ", "/*x\ny*/")
    for lead, left, a, b in product(("", " ", "\r\n  "), ("文", "(ab + 文)"), gaps, gaps):
        src = lead + left + a + "+" + b + "y"
        pre, root = parse(src)
        start = advance((1, 1), pre)
        yield src.replace("\r\n", "\n"), root, ((root, start, endpoint(root, start)),), pre


def tree_step(state, fault):
    raw, root, stack, out = state
    check(raw.startswith(out), "printed prefix")
    if not stack:
        check(out == raw and parse(out)[1] == root, "round trip")
        return
    node, start, end = stack[-1]
    check(start == location(out), "cursor")
    if isinstance(node, str):
        printed = "" if fault == "drop comment" and node.startswith("/*") else node
        check(raw[len(out):len(out)+len(node)] == printed, "trivia coverage")
        check(end == location(out + printed), "leaf span")
        yield raw, root, stack[:-1], out + printed
        return
    cursor = start
    children = []
    for child in node:
        stop = endpoint(child, cursor)
        if fault == "byte columns" and child == "文":
            stop = cursor[0], cursor[1] + len(child.encode())
        check(start <= cursor <= stop <= end, "containment")
        children.append((child, cursor, stop))
        cursor = stop
    check(cursor == end, "containment")
    if fault != "reverse print":
        children.reverse()
    yield raw, root, stack[:-1] + tuple(children), out


def check_pos(tokens):
    seen = set()
    current = None
    for file, pos, value in tokens:
        if current != file:
            if file in seen:
                return False
            seen.add(file)
            current, cursor = file, (0, 0)
        if pos < cursor:
            return False
        cursor = advance(pos, value)
    return True


def positions():
    n = 0
    for files, points in product(product(range(2), repeat=3),
                                 product(((1, 1), (1, 2), (1, 3), (2, 1)), repeat=3)):
        values = ("文", "\r\n", "t")
        ordered = all(files[i] != files[i+1] or
                      (points[i][0] + i, 1 if i else points[i][1]+1) <= points[i+1]
                      for i in range(2))
        contiguous = files[0] != files[2] or files[1] == files[0]
        check(check_pos(zip(files, points, values)) == (ordered and contiguous), "file order")
        n += 1
    print(f"[OK] checkPos  {n} file and token order cases")


def aspects():
    # Instance target Child.f(x). Its CHIR signature also contains this.
    # n counts forwarded parameters before the optional original. Include
    # metadata rejected by collection or argument preparation.
    for kind, miss, outer, rec, n in product(
            ("entry", "exit", "replace"),
            ("none", "mixed", "invalid", "body", "pkg", "name", "static", "sig"),
            ("Child", "Base", "Other"), BOOL, range(3)):
        yield (kind, miss, outer, rec, n), 0, ()


def aspect_step(state, fault):
    spec, pc, calls = state
    kind, miss, outer, rec, n = spec
    if pc == 0:
        mixed = miss == "mixed"
        insert = kind != "replace" or mixed
        replace_body = kind == "replace" or mixed
        invalid = miss == "invalid" or (kind == "replace" and n == 0)
        if (invalid or (insert and replace_body)) and fault != "skip collection":
            yield spec, 5, ()
            return
        pointcut = ("p", "f", False, "(Int64)->Unit")
        target = ("q" if miss == "pkg" else "p", "g" if miss == "name" else "f",
                  miss == "static", "()->Unit" if miss == "sig" else "(Int64)->Unit")
        matched = (target == pointcut and miss != "body" and
                   (outer == "Child" or (rec or fault == "force recursion") and outer == "Base"))
        expected = n + int(kind == "replace")
        if kind == "replace" and fault != "count original":
            expected -= 1
        yield spec, 1 if matched and expected in (0, 2) else 5, ()
    elif pc <= 4:
        site = ("entry", "lambda", "return1", "return2")[pc-1]
        if kind == "exit" and (pc > 2 or pc == 2 and fault == "visit lambda"):
            calls += (site,)
        elif pc == 1 and kind != "exit":
            calls += ("wrapper(original)" if kind == "replace" else site,)
        yield spec, pc+1, calls
    else:
        arity_ok = n == 2 or (n == 0 and kind != "replace")
        eligible = miss == "none" and arity_ok and outer in (("Child", "Base") if rec else ("Child",))
        want = {"entry": ("entry",), "exit": ("return1", "return2"),
                "replace": ("wrapper(original)",)}[kind]
        check(calls == (want if eligible else ()), "advice")


def constructors():
    for flags in product(BOOL, repeat=5):
        for path in ("return", "fall", "exception", "contractException"):
            yield (*flags, path), "gate", ("super",)


def ctor_step(state, fault):
    spec, pc, trace = state
    en, pre, post, active, allowed, path = spec
    if pc == "gate":
        event, nxt = "gate", "require" if en else "body"
        if not en and fault == "disabled snapshot":
            nxt = "snapshot"
    elif pc == "require":
        event, nxt = "requires", "snapshot" if pre or fault == "ignore pre" else "preFailure"
    elif pc == "snapshot":
        event, nxt = "snapshot", "body"
    elif pc == "body":
        event = path
        if path in ("exception", "contractException"):
            nxt = "catch"
        elif not en or path == "return" and fault == "skip early post":
            nxt = "success"
        else:
            nxt = "normal"
    elif pc == "normal":
        event, nxt = "throws", "throwFailure" if active else "post"
    elif pc == "catch":
        event = "catch"
        nxt = "throwFailure" if en and active and path == "exception" and not allowed else "rethrow"
        if fault == "exception post":
            nxt = "post"
    elif pc == "post":
        event, nxt = "ensures", "success" if post else "postFailure"
    else:
        # Reference trace specified by exit category, independently of pc.
        want = ("super", "gate")
        if en:
            want += ("requires",)
        if en and not pre:
            result = "preFailure"
        else:
            want += (("snapshot",) if en else ()) + (path,)
            if path in ("exception", "contractException"):
                want += ("catch",)
                result = ("rethrow" if not en or not active or allowed or path == "contractException"
                          else "throwFailure")
            elif not en:
                result = "success"
            elif active:
                want += ("throws",)
                result = "throwFailure"
            else:
                want += ("throws", "ensures")
                result = "success" if post else "postFailure"
        check((pc, trace) == (result, want), "guards")
        return
    yield spec, nxt, trace + (event,)


@dataclass(frozen=True)
class Loader:
    mode: str = "cold"
    configured: bool = False
    slots: tuple = (0, 0)
    owned: tuple = ()
    opened: int = 0
    closed: int = 0
    cache: int = 0
    users: int = 0


def resolve(x, ssl_first, hits, fault=None):
    if x.mode == "main":
        return 3 if 3 in hits else 0
    if x.mode != "dl":
        return 0
    a, b = x.slots[::-1] if ssl_first else x.slots
    if a in hits:
        return a
    if b != a and b in hits and fault != "skip fallback":
        return b
    return 0


def loader_step(x, fault):
    live = (3,) if x.mode == "main" else x.owned
    check(x.opened - x.closed == len(x.owned), "credits")
    check(not x.users or x.cache in live, "live use")
    if x.mode == "dead":
        check(not x.owned and x.slots == (0, 0), "cleared")
        return
    check(not x.cache or x.cache in live, "cache")
    if x.mode in ("cold", "fallback"):
        if x.mode == "cold":
            if not x.configured:
                yield replace(x, configured=True)
            yield replace(x, mode="main")
        for crypto, ssl in product(BOOL, repeat=2):
            refs = tuple(i for i, ok in enumerate((crypto, ssl), 1) if ok)
            if x.mode == "cold" and len(refs) < 2:
                yield replace(x, mode="absent" if x.configured else "fallback",
                              opened=len(refs), closed=0 if fault == "leak partial" else len(refs))
            elif refs:
                yield replace(x, mode="dl", slots=(1 if crypto else 2, 2 if ssl else 1),
                              owned=refs, opened=x.opened + len(refs))
            else:
                yield replace(x, mode="absent")
        return
    if x.users:
        yield replace(x, users=x.users - 1)
    if not x.users or fault == "close busy":
        release = len(x.owned)
        if fault == "close alias" and x.mode == "dl":
            release = len(x.slots)
        yield replace(x, mode="dead", closed=x.closed + release, owned=(), slots=(0, 0))
    if x.users < 2:
        for ssl_first, mask in product(BOOL, range(8)):
            hits = {i for i in (1, 2, 3) if mask & (1 << (i-1))}
            r = resolve(x, ssl_first, hits, fault)
            preferred = 2 if ssl_first else 1
            available = hits.intersection(live)
            want = preferred if preferred in available else min(available, default=0)
            check(r == want, "lookup order")
            # One symbol per exploration. A second resolver can lose the CAS.
            published = (r or x.cache) if fault == "overwrite cache" else (x.cache or r)
            check(not x.cache or published == x.cache, "first winner")
            yield replace(x, cache=published, users=x.users + bool(published))


def symbol_routes(sources):
    """Compare the C prefix/exact classifier with the two lookup orders."""
    src = sources["dynamicLoader/opensslSymbols.c"]
    classifier = src.partition("static bool IsSslSymbol(")[2].partition("\n}")[0]
    starts = tuple(re.findall(r'strncmp\(name, "([^"]+)",', classifier))
    exact = set(re.findall(r'strcmp\(name, "([^"]+)"\)', classifier))
    names = set(re.findall(r"DEFINEFUNCTION(?:CB)?\d\(\s*(\w+),",
                           sources["dynamicLoader/defineFunction.inc"]))
    require(names and starts and exact, "empty generated symbol table or classifier")
    pair = Loader(mode="dl", slots=(1, 2), owned=(1, 2), opened=2)
    for name in names:
        ssl = name in exact or name.startswith(starts)
        expected = name.startswith(("SSL_", "TLS_", "DTLS_", "i2d_SSL_", "d2i_SSL_",
                                    "OPENSSL_init_ssl")) or name == "OPENSSL_cipher_name"
        preferred = 2 if expected else 1
        check(resolve(pair, ssl, {1, 2}) == preferred, "preferred handle")
        check(resolve(pair, ssl, {3-preferred}) == 3-preferred, "other handle")
    print(f"[OK] IsSslSymbol  {len(names)} generated names with preferred and fallback hits")


def algorithms(sources):
    symbol_routes(sources)
    positions()
    bfs("CST", trees(), tree_step, {"drop comment": "trivia coverage", "byte columns": "containment",
                                    "reverse print": "cursor"})
    bfs("aspects", aspects(), aspect_step, dict.fromkeys(
        ("skip collection", "force recursion", "visit lambda", "count original"), "advice"))
    bfs("constructor", constructors(), ctor_step, dict.fromkeys(
        ("disabled snapshot", "ignore pre", "exception post", "skip early post"), "guards"))
    bfs("loader", [Loader()], loader_step, {"leak partial": "credits", "close alias": "credits",
        "close busy": "live use", "skip fallback": "lookup order", "overwrite cache": "first winner"})


def findings(sources):
    """Replay source-level edge cases separately from the safe model domain.

    Resolve the site against this checkout. Do not keep reporting a witness
    when its source pattern has disappeared or guess line numbers after edits.
    """
    count = 0

    def report(witness, message, *sites):
        nonlocal count
        locations = []
        for path, pattern in sites:
            src = sources[path]
            match = re.search(pattern, src, re.MULTILINE)
            if not match:
                return
            line = src.count("\n", 0, match.start()) + 1
            locations.append(f"src/stdx/{path}:{line}")
        if witness:
            count += 1
            print(f"[FIND] {', '.join(locations)}  {message}")

    # A byte-sized range escapes even a one-terminal SymbolRef("文", []).
    name = "文"
    node_end = advance((1, 1), name)[1]
    id_end = 1 + len(name.encode())
    for file in ("expr", "decl", "syntax_tree_node", "type_annotation", "package"):
        path = f"syntax/{file}.cj"
        lines = []
        for i, line in enumerate(sources[path].splitlines(), 1):
            if re.search(r"\b(?:name|aliasName|identifier|id|(?:texts|prefixes|packageNameIdentifiers|"
                         r"featureNameIdentifiers_)\[i\])\.size\b", line):
                if "Pos" in line or "positions[" in line or "var nameSize" in line:
                    lines.append(f"src/stdx/{path}:{i}")
        if lines and id_end > node_end and "value.toRuneArray().size" in sources["syntax/syntax_node_impl.cj"]:
            count += 1
            print(f"[FIND] {', '.join(lines)}  Byte-sized text ranges disagree with rune offsets."
                  f" For 文 at column 1 the getter ends at {id_end}, the token at {node_end}.")

    # createBinaryExprImpl adds the parsed RHS directly. NonTerminal.getOffset
    # walks children only, but transNode adds the embedded preWhiteSpace.
    rhs = "  y"
    prefix, body = leading(rhs), rhs.lstrip()
    parent_end = endpoint(("x", " ", "+", " ", body), (1, 1))
    child_end = advance(advance(location("x + "), prefix), body)
    report(child_end > parent_end,
           f"Embedding parsed '  y' as BinaryExpr RHS drops its prefix in the parent. "
           f"Parent ends at {parent_end}, translated child at {child_end}.",
           ("syntax/syntax_node_impl_creator.cj", r"parts.add\(rhs.nodeImpl\)\s+builder.buildNonTerminal\(SyntaxNodeKind.BinaryExpr"),
           ("syntax/syntax_node_impl.cj", r"offset.moveNode\(child\)"),
           ("syntax/syntax_node_impl_translator.cj", r"let lp = LocalParser\(node.preWhiteSpace\)"))
    # Reconstruct a binary tree whose left operand needs parentheses.
    printed = " + ".join(("x", "y")) + " * z"
    x, y, z = 2, 3, 4
    report((x+y)*z != x+y*z,
           f"Building Mul(Add(x,y),z) prints {printed!r}. Reparse groups the multiplication first.",
           ("syntax/syntax_node_impl_creator.cj", r"parts.add\(lhs.nodeImpl\)\s+parts.add\(builder.buildSpace\(1\)\)\s+let opToken"))
    parser = "syntax/parser_impl.cj"
    report(leading("\t x") != "\t ", "getPreChildren stops at a leading tab and loses the remaining indentation.",
           (parser, r"if \(cur != b'\\n' && cur != b' '\)"))
    report(leading(" \n  ") != " \n  ", "getPreChildren drops the final run on whitespace-only input (helper scope).",
           (parser, r"if \(i < tmpText.size - 1 && tmpText\[i \+ 1\] != cur\)"))
    report(advance((1, 1), "\n\n") != (2, 1),
           "moveCursorLine(2) increments by one regardless of its argument. No current caller.",
           (parser, r"cursorLine \+= 1\s*\n    \}"))
    # A filtered child still occupies space in the list's source span.
    report(advance((1, 1), " ") != advance((1, 1), "foreign "),
           "transList skips the offset of a filtered foreign modifier. A later same-line child shifts left by seven.",
           ("syntax/syntax_node_impl_translator.cj", r"if \(child.kind == SyntaxNodeKind.Modifier && isForeignModifier\(child\)\) \{\s+continue"))
    # Two constructors can both load k before either increments it.
    next_id, ids = 0, []
    for op in ("read", "read", "increment", "increment"):
        if op == "read":
            ids.append(next_id)
        else:
            next_id += 1
    report(ids[0] == ids[1], "Concurrent node construction can duplicate IDs. Equal ranges then compare equal.",
           ("syntax/syntax_node_impl.cj", r"this.id = SyntaxNodeImplID.load\(\)\s+SyntaxNodeImplID.fetchAdd\(1\)"),
           ("syntax/syntax_tree_node.cj", r"nodeImpl.id == that.nodeImpl.id"))
    report(check_pos([(1, (1, 1), "x"), (1, (1, 2), "+")]) and 2 < 1 + len('"x"'),
           "checkPos advances by literal payload only. A string token with value x at column 1 can overlap a token at 2.",
           ("syntax/public_parse_apis.cj", r"cur.moveString\(token.value\)"),
           ("syntax/syntax_tree_node.cj", r"Token\(tokenKind, strVal\).addPosition"))
    nls = ["NL"]
    i = 0
    while i < len(nls) and nls[i] == "NL":
        i += 1
    report(i == len(nls), "With refreshPos=false, an all-NL list indexes past the end if parsing returns diagnostics and no node.",
           ("syntax/parser.cj", r"let startPos = CodePosition\(tokens.get\(startIndex\)"),
           (parser, r'if \(nodePtr.isNull\(\)\) \{\s+if \(diagPtr.isNull\(\)\)'))

    collect = "aspect_cj/plugins/collect_aspects/collect_aspects.cj"
    weave = "aspect_cj/plugins/weave_aspects/weave_aspects.cj"
    signature = "(Int64)->(Bool)->Unit"
    prefix = signature[:signature.rindex(")") + 1]
    report(prefix != "(Int64)", "lastIndexOf includes the function-valued result in the parameter list. "
           f"Matching Int64 insert advice is rejected for {signature}.",
           (collect, r'wovenFuncTypeStr.lastIndexOf\("\)"\)'))
    params, target = ("this",), ("this", "x")
    report(len(params)-1 == 0 and len(params) not in (0, len(target)),
           "Receiver-only instance insert advice passes collection but weaving rejects it on a target with one explicit parameter.",
           (collect, r"if \(funcExplicitParamSize\(f\) == 0\)"),
           (weave, r"if \(f.parameters.size != expectedParamsNum\)"))
    report("q.C".split(".")[-1] == "C" and "q.C" != "p.C",
           "Global insert advice can pass receiver validation for q.C when the instance target is p.C.",
           (collect, r"if \(c.def.srcCodeName != className\)"))

    ctor = "contract/macros/generate/constructor.cj"
    # insertExitCheck injects inside try, before finally can change state.
    field = 1
    passed = field == 1
    field = 2
    report(passed and field != 1,
           "A bare return inside try checks ensures before finally. A finalizer changing x from 1 to 2 defeats ensures x == 1.",
           (ctor, r"output.add\(parseExpr\(check\)\)\s+output.add\(node\)"),
           (ctor, r"insertExitCheckInBlock\(tryExpr.tryBlock, check\)"))
    visitor = sources[ctor].split("func insertExitCheckInChildren(", 1)[1].split("\n}", 1)[0]
    inv_visitor = sources[ctor].split("func injectCtorInvariantsInChildren(", 1)[1].split("\n}", 1)[0]
    report("AssignExpr" not in visitor and "AssignExpr" not in inv_visitor,
           "The exit visitors skip assignment RHS expressions. A return inside x = if (b) { return } else { 1 } "
           "bypasses ensures and the type invariant.",
           (ctor, r"if \(expression is IfExpr\) \{\s+insertExitCheckInIf"),
           (ctor, r"if \(expression is IfExpr\) \{\s+return injectCtorInvariantsInIf"))
    dl = "dynamicLoader/opensslSymbols.c"
    # A second thread sees the first store before InitOnce has completed.
    slots = (1, 0)
    waits = not any(slots)
    report(not waits and not slots[1],
           "Windows FindFunction can bypass InitOnce between the two handle stores and miss an SSL-only symbol.",
           (dl, r"if \(g_singletonHandle == NULL && g_singletonHandleSsl == NULL\) \{\s+EnsureLoaded\(\)"),
           (dl, r"g_singletonHandle = crypto;\s+g_singletonHandleSsl = ssl;"))
    report("g_hasStartedOpenSslLoad" not in sources[dl].split("if (MainImageBackendAvailable()) {")[-1].split("return;")[0],
           "Apple AUTO main-image selection writes the backend mode outside the configuration lock while SetPath can read it.",
           (dl, r"g_backendMode = OPENSSL_BACKEND_MAIN_IMAGE;"),
           (dl, r"if \(g_backendMode != OPENSSL_BACKEND_UNINITIALIZED\)"))
    report(resolve(Loader(mode="absent"), False, {3}) == 0,
           "ELF AUTO with a weak miss and no opened library returns before the RTLD_DEFAULT probe, even for a default-scope hit.",
           (dl, r"if \(g_backendMode == OPENSSL_BACKEND_UNAVAILABLE\)"),
           (dl, r"func = dlsym\(RTLD_DEFAULT, name\)"))
    print(f"[INFO] {count} non-blocking finding groups from source-level models")


def tlc(work):
    kit = Path("/tmp/npt_tlc_dl")
    jar = kit / "tla2tools.jar"
    bundled = kit / "jre/bin/java"
    java = str(bundled) if bundled.is_file() else shutil.which("java")
    if not jar.is_file() or not java:
        print("[SKIP] TLC requires tla2tools.jar in /tmp/npt_tlc_dl and a Java runtime")
        return
    cfg = (HERE / f"{MODEL}.cfg").read_text()
    for fault, invariant in (("none", None), ("alias", "Ownership"), ("gap", "TriviaCoverage")):
        case = work / fault
        case.mkdir()
        shutil.copyfile(HERE / f"{MODEL}.tla", case / f"{MODEL}.tla")
        (case / f"{MODEL}.cfg").write_text(cfg.replace('"none"', f'"{fault}"'))
        command = [java, "-XX:-UsePerfData", "-XX:+UseParallelGC", "-XX:ActiveProcessorCount=2",
                   "-Xmx384m", f"-Djava.io.tmpdir={case}", f"-Duser.home={case}",
                   "-cp", str(jar), "tlc2.TLC", "-workers", "1", "-cleanup", MODEL]
        proc = subprocess.run(command, cwd=case, text=True, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=120)
        if invariant:
            require(proc.returncode != 0 and f"Invariant {invariant} is violated" in proc.stdout,
                    f"unexpected TLC result for {fault}\n{proc.stdout}")
            print(f"[NEG] TLC {fault} violated {invariant}")
        else:
            stats = re.search(r"^.* distinct states found.*$", proc.stdout, re.M)
            require(proc.returncode == 0 and "No error has been found" in proc.stdout and stats,
                    proc.stdout)
            print("[OK] TLC " + stats.group())


def main():
    started = time.monotonic()
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--stdx", type=Path, default=os.environ.get("STDX_ROOT") or DEFAULT_ROOT,
                     help="cangjie-stdx checkout (defaults to STDX_ROOT or %(default)s)")
    args = cli.parse_args()
    sources = anchors(args.stdx.resolve())
    findings(sources)
    algorithms(sources)
    with tempfile.TemporaryDirectory(dir=HERE, prefix=".verify-") as d:
        work = Path(d)
        os.environ["TMPDIR"] = d
        sys.stdout.flush()
        subprocess.run([sys.executable, "-B", str(HERE / "check_stdx_syntax_aspect_dynload_smt.py")],
                       cwd=work, timeout=120, check=True)
        tlc(work)
    print(f"[OK] Verification complete in {time.monotonic()-started:.2f}s")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, Violation, subprocess.SubprocessError) as exc:
        sys.exit(f"[FAIL] {exc}")
