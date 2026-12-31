#!/usr/bin/env python3
"""Wave 31. Source-extracted tables and scoped transition models for cjcj."""
import hashlib
import json
import re
from pathlib import Path

from z3 import (And, Array, BitVec, Bool, Bools, If, Implies, Int, Ints, IntSort,
                Not, Or, Solver, Store, sat, unsat)

import os

ROOT = Path(os.environ.get("CJCJ_ROOT") or os.environ.get("CJCJ") or "/root/cj_build/wt_010_cjcj").resolve()
manifest = json.loads(Path(__file__).with_name("anchors.json").read_text())
entries = manifest["anchors"]
sources, body, proved = {}, {}, set()


def require(test, reason):
    if not test:
        raise RuntimeError(reason)


def bind():
    for path, digest in manifest["sha256"].items():
        data = (ROOT / path).read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, "Review source drift in " + path)
        sources[Path(path).stem] = data.decode("utf-8-sig")
    require(len(entries) == len({e["model"] for e in entries}) == 35, "bad inventory")
    for i, e in enumerate(entries, 1):
        lines = sources[Path(e["file"]).stem].splitlines()
        first = lines[e["line"] - 1]
        name = e["symbols"][0]
        require(e["rank"] == i and e["repo"] == "cjcj" and first.strip() in e["patterns"]
                and first[e["column"]-1:].startswith("func " + name.split(".")[-1] + "(")
                and name.replace(".", "_") == e["model"], "bad declaration " + name)
        body[i] = "\n".join(lines[e["line"]-1:e["end_line"]])


def solve(expected, *constraints):
    s = Solver()
    s.set(timeout=5000)
    s.add(*constraints)
    result = s.check()
    if result != expected:
        detail = s.model() if result == sat else s.reason_unknown()
        raise RuntimeError(f"expected {expected}, got {result} {detail}")
    if result == sat:
        return s.model()


def check(i, claim, domain, property_for, change):
    """Only mutate the implementation. Keep inputs and postcondition fixed."""
    name = entries[i-1]["model"]
    print("MODEL", name, flush=True)
    require(i not in proved, "duplicate model")
    solve(sat, domain)
    solve(unsat, domain, Not(property_for(False)))
    print("[PASS] UNSAT", claim)
    witness = solve(sat, domain, Not(property_for(True)))
    if i in (16, 20):
        failed = sorted(str(k) for k in witness if str(witness[k]) == "False")
        detail = "failed checks " + ", ".join(failed)
    else:
        detail = " ".join(str(witness).split())
    print("[NEG] SAT mutant rejected", change, detail)
    proved.add(i)


def lookup(key, mapping, default=-1):
    out = default
    for k, v in reversed(list(mapping.items())):
        out = If(key == k, v, out)
    return out


def enum(file, name):
    section = sources[file].split("enum " + name + " {")[1].split("}")[0]
    return re.findall(r"\| (\w+)", section)


def indexes(text, name):
    return {k: int(v) for k, v in re.findall(r"case " + name + r"\.(\w+) => (\d+)", text)}


def table_proof(i, label, actual, expected, limit, fault, replacement, change):
    # Integer codes represent interned names, with -1 reserved for rejection.
    k = Int("tag")
    require(fault in actual and actual[fault] != replacement, "bad table mutation")
    def property_for(mut):
        table = dict(actual)
        if mut:
            table[fault] = replacement
        observed = lookup(k, table)
        if all(j == expected.get(j) for j in range(limit)):
            return observed == k
        return And(*[Implies(k == j, observed == expected.get(j, -1)) for j in range(limit)])
    check(i, label, And(k >= 0, k < limit), property_for, change)


def dispatch():
    ast = sources["ASTKind"]
    kinds = enum("ASTKind", "ASTKind")
    codes = indexes(ast, "ASTKind")
    names = re.findall(r'"([^"]+)"', ast.split("AST_KIND_VALUES: Array<String> = [")[1].split("]")[0])
    printed = dict(re.findall(r'case ASTKind\.(\w+) => "([^"]+)"', body[1]))
    require(len(kinds) == len(codes) == len(set(names)) == len(printed) == 117, "AST inventory")
    actual = {j: names.index(printed[k]) for j, k in enumerate(kinds)}
    expected = {j: codes[k] for j, k in enumerate(kinds)}
    table_proof(1, "ASTKindName agrees with AST_KIND_VALUES[ASTKindIndex]", actual, expected,
                117, 116, 115, "give global asm the inline asm name")

    # Ordered casts for the VarDecl family. More specific handlers should win.
    hierarchy = sources["MacroNodes"] + sources["DeclNodes"]
    parents = dict(re.findall(r"class (\w+) <: (\w+)", hierarchy))
    family = ["VarDecl", "PropDecl", "FuncParam", "MacroExpandParam"]
    arms = re.findall(r"node as (\w+)\)\) \{ print(\w+)\(", body[2])
    def ancestors(t):
        while t in family:
            yield t
            t = parents[t]
    routes = {j: family.index(next(dest for src, dest in arms if src in set(ancestors(t))))
              for j, t in enumerate(family)}
    k = Int("class_id")
    check(2, "VarDecl, PropDecl, FuncParam and MacroExpandParam use distinct printers",
          And(k >= 0, k < len(family)), lambda m: lookup(k, {**routes, 3: 2} if m else routes) == k,
          "move FuncParam ahead of MacroExpandParam")

    # Compare numeric dispatch against symbolic handler names, ignoring comments.
    walk = re.findall(r"case (\d+)u8 => walk(\w+)Children\(curNode(, hasWalkedDesugar)?\)", body[3])
    require(len(walk) == 95, "walker extraction")
    norm = {k.replace("_", "").lower(): k for k in kinds}
    flags = set("TRY_EXPR RETURN_EXPR ASSIGN_EXPR UNARY_EXPR BINARY_EXPR SUBSCRIPT_EXPR "
                "LIT_CONST_EXPR CALL_EXPR REF_EXPR OPTIONAL_CHAIN_EXPR SYNCHRONIZED_EXPR".split())
    actual, expected = {}, {}
    for tag, handler, flag in walk:
        kind = norm[handler.lower()]
        code = codes[kind]
        actual[int(tag)] = 2 * code + bool(flag)
        expected[code] = 2 * code + (kind in flags)
    table_proof(3, "UInt8 walker dispatch and desugar forwarding match symbolic kinds",
                actual, expected, 256, 78, 156, "drop TryExpr desugar argument")

    pairs = re.findall(r"ASTKind\.(\w+)\)\) \{\s+return Serialize(\w+)\(expr\)", body[15])
    require(len(pairs) == 41 and "return 0u32" in body[15], "macro serializers")
    normalized = dict(norm, trailingclosureexpr="TRAIL_CLOSURE_EXPR", blockexpr="BLOCK")
    actual = {codes[k]: codes[normalized[fn.lower()]] for k, fn in pairs}
    excluded = {"INVALID_EXPR", "POINTER_EXPR", "IF_AVAILABLE_EXPR", "INTERPOLATION_EXPR",
                "STR_INTERPOLATION_EXPR", "EXCLAVE_EXPR", "INLINE_ASM_EXPR"}
    expressions = set(kinds[48:94]) | {"EXCLAVE_EXPR", "INLINE_ASM_EXPR"}
    table_proof(15, "macro serializer preserves supported tags and rejects unsupported ones",
                actual, {codes[k]: codes[k] for k in expressions - excluded}, 117,
                62, 61, "route binary to unary serializer")

    enc = {op: int(n) for op, n in re.findall(r"kind == TokenKind\.(\w+)\) \{ return (\d+)u8",
                                                sources["CjoWireMapping"])}
    dec = {int(n): op for n, op in re.findall(r"kind == (\d+)u8\) \{ return TokenKind\.(\w+)", body[11])}
    require(len(enc) == len(dec) == 44 and "throw IllegalArgumentException" in body[11], "wire operators")
    table_proof(11, "decode then encode is identity on 0..43 and rejects all other bytes",
                {n: enc[t] for n, t in dec.items()}, {j: j for j in range(44)}, 256,
                36, 35, "decode SUB_ASSIGN as ADD_ASSIGN")


def annotations():
    kinds = enum("Node", "AnnotationKind")
    fields = enum("MacroCall", "ExprFieldKind")
    for i, tags, typename, count in [(14, kinds, "AnnotationKind", 40), (22, fields, "ExprFieldKind", 36)]:
        ids = indexes(body[i], typename)
        require(len(tags) == len(ids) == count, typename)
        a, b = Ints("first second")
        def prop(m):
            codes = {j: ids[k] for j, k in enumerate(tags)}
            if m:
                codes[count-1] = codes[count-2]
            x, y = lookup(a, codes), lookup(b, codes)
            return And(x >= 0, x < count, (x == y) == (a == b))
        check(i, typename + " index is a bijection onto its dense range",
              And(a >= 0, b >= 0, a < count, b < count), prop,
              "alias " + tags[-1] + " with " + tags[-2])

    display = dict(re.findall(r'case AnnotationKind\.(\w+) => "(\w+)"', body[17]))
    parse = {}
    for guard, tag in re.findall(r'if \(([^)]+)\) \{\s*return AnnotationKind\.(\w+)', body[18]):
        for word in re.findall(r'name == "(\w+)"', guard):
            parse[word] = tag
    require(len(display) == len(parse) == 40 and "return AnnotationKind.CUSTOM" in body[18], "annotation maps")
    custom = kinds.index("CUSTOM")
    actual = {i: kinds.index(parse.get(display[t], "CUSTOM")) for i, t in enumerate(kinds)}
    expected = {i: custom if t in ("UNKNOWN", "NUMERIC_OVERFLOW") else i for i, t in enumerate(kinds)}
    table_proof(17, "display then parse with Unknown and Overflow display-only exceptions",
                actual, expected, 40, kinds.index("JS_EXPORT"), kinds.index("JS"), "print JSExport as JS")
    strings = sorted(set(display.values()) | set(parse))
    aliases = {"OverflowThrowing", "OverflowWrapping", "OverflowSaturating"}
    actual = {strings.index(w): kinds.index(t) for w, t in parse.items()}
    def expected_kind(word):
        if word in aliases:
            return kinds.index("NUMERIC_OVERFLOW")
        return next((kinds.index(t) for t, w in display.items()
                     if w == word and t not in ("NUMERIC_OVERFLOW", "UNKNOWN")), custom)
    word = Int("spelling")
    spec = {j: expected_kind(w) for j, w in enumerate(strings)}
    def classify(m):
        impl = dict(actual)
        if m:
            del impl[strings.index("OverflowWrapping")]
        return lookup(word, impl, custom) == lookup(word, spec, custom)
    check(18, "all builtin spellings, overflow aliases and the other-string class",
          And(word >= 0, word <= len(strings)), classify, "omit OverflowWrapping")


def replacement():
    tags = enum("MacroCall", "ExprFieldKind")
    routes = re.findall(r"exprField == ExprFieldKind\.(\w+)\) \{\s*if \(let Some\((\w+)\) <- "
                        r"\(parentNode as (\w+)\)\) \{\s*\2\.(\w+) = Some\(expr\)\s*return true", body[4])
    require(len(routes) == 35 and {t for t, *_ in routes} == set(tags[1:]), "replacement arms")
    # One symbolic cast result per selected arm. A concrete slot is (parent type, field).
    slots = sorted(set((parent, field) for _, _, parent, field in routes))
    route = {tags.index(t): slots.index((parent, field)) for t, _, parent, field in routes}
    # Cross-check the upstream collector wherever it constructs a target.
    collector = sources["MacroUpdateInfo"].split("public func UpdateMacroInfo(")[1]
    owners = dict(re.findall(r"Some\((\w+)\) <- \(node as (\w+)\)", collector))
    targets = re.findall(r"updateExprField\((\w+)\.(\w+), \1, ExprFieldKind\.(\w+)", collector)
    expected = {tags.index(tag): slots.index((owners[var], slot)) for var, slot, tag in targets}
    require(len(expected) == len(targets) == 33, "collector field extraction")
    field, other = Ints("field other")
    present, cast, box = Bools("parent cast box")
    def prop(m):
        impl = dict(route)
        if m:
            impl[8] = impl[7]
        dest = lookup(field, impl)
        slot = If(And(present, cast, dest >= 0), dest, If(box, -2, -1))
        direct = And(present, cast, field != 0)
        registered = lookup(field, expected)
        return And(Implies(And(direct, registered >= 0), slot == registered),
                   (slot != -1) == Or(direct, box), (slot == -2) == And(box, Not(direct)),
                   Implies(direct, And(slot >= 0, slot != lookup(other, route))))
    check(4, "typed parent wins, otherwise use box, distinct fields cannot alias",
          And(field >= 0, field < 36, other > 0, other < 36, other != field),
          prop, "write binary right into left")
    # For a direct macro child, the collector must construct the same field
    # that the replacement code can write. Compare optional and paren bases.
    optional = tags.index("OPTIONAL_BASE_EXPR")
    paren = tags.index("PAREN_EXPR_VALUE")
    require(all(expected[t] == route[t] for t in (optional, paren)), "optional/paren base collected")
    solve(unsat, field == optional, lookup(field, expected) != lookup(field, route))
    missing_optional = {k: v for k, v in expected.items() if k != optional}
    solve(sat, field == optional, lookup(field, missing_optional) != lookup(field, route))


def copy_fields(i, cls, plain, cloned, fault, wrong_source=None):
    """Project one paired cast onto direct fields and optional clone calls.

    An uninterpreted function gives each clone helper's result for each input.
    No freshness assumption is needed for this field-routing theorem.
    """
    from z3 import Function
    region = body[i].split("source as " + cls + ")", 1)[1].split("source as ", 1)[0]
    require("target as " + cls + ")" in region, cls)
    spec = {k: "" for k in plain.split()}
    spec.update(cloned)
    ids = {k: j for j, k in enumerate(spec)}
    actions = re.findall(r"dst\.(\w+) = (?:(clone\w+)\()?src\.(\w+)", region)
    transfers = [(dst, op, src) for dst, op, src in actions if dst in spec]
    require(len(transfers) == len(spec), "incomplete projection " + cls)
    source = Array("src", IntSort(), IntSort())
    target = Array("dst", IntSort(), IntSort())
    slot = Int("observed_field")
    paired = Bool("both_casts")
    def apply(op, k):
        val = source[ids[k]]
        return Function(op, IntSort(), IntSort())(val) if op else val
    def prop(m):
        out = target
        for dst, op, src in transfers:
            if m and dst == fault:
                op, src = ("", src) if op else ("", wrong_source)
            out = Store(out, ids[dst], apply(op, src))
        observed = If(paired, out[slot], target[slot])
        return And(Implies(Not(paired), observed == target[slot]),
                   *[Implies(And(paired, slot == ids[k]), observed == apply(op, k))
                     for k, op in spec.items()])
    check(i, cls + " paired-cast field routing and no write on cast failure",
          And(slot >= 0, slot < len(spec)), prop,
          ("shallow-copy " if spec[fault] else "misroute ") + cls + "." + fault)


def cloning():
    copy_fields(5, "MemberAccess", "dotPos target isExposedAccess isPattern",
                dict(baseExpr="cloneExpr", field="cloneSrcIdentifier"), "baseExpr")
    copy_fields(7, "ImportSpec", "importPos withImplicitExport isCompilerInjectedImport "
                "hidesFromNameLookup implicitDependencyPackage", {}, "hidesFromNameLookup", "withImplicitExport")
    copy_fields(12, "OptionType", "questNum",
                dict(componentType="cloneType", desugarType="cloneRefType"), "desugarType")
    copy_fields(21, "ResumeExpr", "resumePos withPos throwingPos enclosing",
                dict(withExpr="cloneExpr", throwingExpr="cloneExpr"), "throwingExpr")
    copy_fields(28, "TypePattern", "colonPos needRuntimeTypeCheck matchBeforeRuntime",
                dict(pattern="clonePattern", typeNode="cloneType", desugarExpr="cloneExpr"),
                "needRuntimeTypeCheck", "matchBeforeRuntime")
    copy_fields(29, "IfExpr", "ifPos leftParenPos rightParenPos elsePos isElseIf hasElse sugarKind",
                dict(condExpr="cloneExpr", thenBody="cloneBlock", elseBody="cloneExpr"), "elseBody")

    src, dst, link = Ints("source fresh mapExpr")
    # 0 encodes None. Observe a valid fresh expression before the visitor.
    def map_link(m):
        copied = If(link == 0, 0, link if m else If(link == src, dst, link))
        return And((copied == dst) == (link == src), Implies(link != src, copied == link))
    check(8, "fresh valid expression redirects only a self mapExpr before visit",
          And(src > 0, dst > 0, src != dst, link >= 0, link != dst),
          map_link, "retain a mapExpr self-link to the original")
    # New literal, default visitor. Check both the presence bit and source position.
    semi, pos = Bool("source_hasSemi"), Int("semicolon_column")
    copied_semi = semi if "clonedExpr.hasSemi = source.hasSemi" in body[8] else False
    copied_pos = pos if "clonedExpr.semiPos = source.semiPos" in body[8] else 0
    solve(unsat, semi, pos > 0, Not(And(copied_semi, copied_pos == pos)))
    dropped_pos = 0
    solve(sat, semi, pos > 0, Not(And(copied_semi, dropped_pos == pos)))


def semantic_fields():
    bits = {name: int(n) for name, n in re.findall(r"let (\w+Bit): UInt16 = (\d+)",
                                                    sources["PackageSemaTable"])}
    lanes = re.findall(r"sparse & (\w+Bit)\) != 0u16\) \{\s*if \(\(let Some\(map\) <- bucket\.(\w+)", body[9])
    expected = ("desugarExpr targets constNumValues mapExprs symbols symbolTargets callInfo "
                "nameRefInfo aliasTys initializers").split()
    require(len(lanes) == 10 and len(set(bits.values())) == 11, "sparse bit extraction")
    sparse = BitVec("sparse", 16)
    ready = BitVec("map_key_and_receiver_present", 16)
    def writes(m):
        props = []
        for bit, name in lanes:
            mask = bits[bit]
            j = expected.index(name)
            valid = (ready & (1 << j)) != 0
            if m and name == "symbolTargets":
                mask = bits["symbolBit"]
            actual = And(sparse != 0, (sparse & mask) != 0, valid)
            props.append(actual == (((sparse & ready) & (1 << j)) != 0))
        return And(props)
    check(9, "ten sparse fields flush only from their own active lane with data", True, writes,
          "gate symbolTargets with symbolBit")

    desugared, replaced, stop_arg, stop_default = Bools("desugared desugarArgs stopArg stopDefault")
    def walk(m):
        args = desugared if m else Or(desugared, replaced)
        first_stop = And(args, stop_arg)
        defaults = And(Not(first_stop), replaced)
        stopped = Or(first_stop, And(defaults, stop_default))
        return And(stopped == Or(And(desugared, stop_arg), And(replaced, Or(stop_arg, stop_default))),
                   defaults == And(replaced, Not(stop_arg)))
    check(10, "extra call arguments stop before defaults and propagate STOP_NOW",
          True, walk, "ignore desugarArgs-only calls")

    # Decimal suffix width after Stoi succeeds, with widths accepted by Lexer.
    types = indexes(sources["TypeKind"], "TypeKind")
    w, kind = Ints("width family")
    prefix = ["INT", "UINT", "FLOAT"]
    cases = [(j, n, types["TYPE_" + t + str(n)]) for j, t in enumerate(prefix)
             for n in (8, 16, 32, 64) if j != 2 or n != 8]
    integer, floating = body[13].split("if (kind == LitConstKind.FLOAT)")
    def cases_for(part):
        return {int(j): types[t] for j, t in re.findall(r"case (\d+) => TypeKind\.(\w+)", part)}
    def numeric(m):
        value, power = w, 0
        for _ in range(6):  # at most six factors of two in 64
            even = And(value != 0, value % 2 == 0)
            power = If(even, power+1, power)
            value = If(even, value/2, value)
        base = If(kind == 0, types["TYPE_INT8"], If(kind == 1, types["TYPE_UINT8"], types["TYPE_FLOAT16"]))
        idx = base + power - If(kind == 2, 3 if m else 4, 3)
        result = If(kind == 2, lookup(idx, cases_for(floating)), lookup(idx, cases_for(integer)))
        return And(*[Implies(And(kind == j, w == n), result == code) for j, n, code in cases])
    check(13, "signed, unsigned and float suffix widths select their exact TypeKindIndex",
          Or(*[And(kind == j, w == n) for j, n, _ in cases]), numeric, "use integer exponent bias for floats")

    pos, size, run = Ints("pos size identifier_run")
    ch, nxt = Ints("byte next_byte")
    single = Or(*[ch == ord(b) for b in " \t\n\r:*(),!=<>"])
    ident = Or(And(ch >= 97, ch <= 122), And(ch >= 65, ch <= 90), And(ch >= 48, ch <= 57),
               *[ch == ord(b) for b in "_-.$"])
    def token_step(m):
        two = Or(And(ch == ord("&"), nxt == ord("&")), And(ch == ord("|"), nxt == ord("|")),
                 And(Or(ch == ord("<"), ch == ord(">")), nxt == ord("=")))
        fallback = If(run == 0, 0 if m else 1, run)
        advance = If(And(pos+1 < size, two), 2, If(single, 1, fallback))
        return And(pos + advance <= size, size - (pos + advance) < size - pos,
                   Implies(And(pos+1 < size, two), advance == 2))
    check(32, "query tokenizer consumes a bounded nonempty span or a maximal two-byte operator",
          And(pos >= 0, size > pos, run >= 0, run <= size-pos, ch >= 0, ch <= 255,
              nxt >= 0, nxt <= 255, (run > 0) == ident), token_step, "omit progress on unrecognized byte")


def parsing():
    # ParseDecl 392-425. IsLocalModeAnalysis returns enableLocalMode.
    enabled, modal, func = Bools("enabled hasMode function")
    scope, mode = Ints("scope mode")  # top/member/local and NOT/HALF/FULL
    def local_mode(m):
        on_function = Or(mode == 2, False if m else scope == 1,
                         And(scope == 0, mode != 0), Not(enabled))
        diagnostic = And(modal, enabled, If(func, on_function, True))
        permitted = And(func, Or(And(scope == 0, mode == 0), And(scope == 2, mode != 2)))
        return diagnostic == And(enabled, modal, Not(permitted))
    check(6, "local-mode diagnostics separate members, top-level, local and non-functions",
          And(scope >= 0, scope <= 2, mode >= 0, mode <= 2), local_mode, "permit member mode suffixes")
    branch = body[6].split("let decl = ParseFuncDecl(")[1].split("return decl")[0]
    ann, keyword, count = Ints("annotation_line keyword_line annotation_count")
    require(branch.index("decl.begin = annos[0].begin") < branch.index("annos.clear()"),
            "annotation start captured before clearing")
    start = If(And(count > 0, Or(keyword == 0, ann < keyword)), ann, keyword)
    solve(unsat, count > 0, ann < keyword, start != ann)
    solve(sat, count > 0, ann < keyword, keyword != start)

    # Ordinary bodyless non-CJMP declarations with a FuncBody container,
    # no explicit abstract modifier and no foreign owner. Model the final diagnostics.
    ctor, common, interface, ffi, broken, abstract, final, ret = Bools(
        "ctor common interface external broken abstract finalizer retType")
    def body_check(m):
        exempt = Or(ctor, And(common, interface), ffi, broken)
        abstract_path = Or(abstract, True if m else Not(final))
        diag = If(exempt, 0, If(abstract_path, If(ret, 0, 1), If(common, 0, 2)))
        eligible = And(Not(ctor), Not(ffi), Not(broken), Not(And(interface, common)))
        return And((diag == 1) == And(eligible, Not(ret), Or(Not(final), abstract)),
                   (diag == 2) == And(eligible, final, Not(abstract), Not(common)))
    check(24, "bodyless ordinary members distinguish return-type and missing-body errors",
          Implies(final, And(Not(interface), Not(ctor), Not(abstract), Not(common))),
          body_check, "treat a finalizer as an ordinary bodyless function")

    # Placement stage for an active JS/JSExport annotation, after syntax checks.
    scope = Int("scope")  # top, aggregate, unknown, other
    js, foreign, access, topkind, aggregate, extra, ignore, bad = Bools(
        "JS foreign memberAccess topKind memberExport constOrStruct ignore invalidName")
    top, member, unknown = scope == 0, scope == 1, scope == 2
    def placement(m):
        js_error = If(And(Not(foreign), access), False,
                      Or(And(Not(top), Not(unknown)), Not(foreign), Not(topkind)))
        location = Or(And(top, Or(topkind, extra)), And(member, aggregate), unknown)
        export_error = Or(False if m else foreign, Not(location), And(top, Or(ignore, bad)))
        accepted = Not(If(js, js_error, export_error))
        import_ok = Or(And(access, Not(foreign)), And(Or(top, unknown), foreign, topkind))
        export_ok = And(Not(foreign), Or(unknown, And(member, aggregate),
                                         And(top, Or(topkind, extra), Not(ignore), Not(bad))))
        return accepted == Or(And(js, import_ok), And(Not(js), export_ok))
    check(27, "JS member exception and JSExport scope, name and foreign restrictions",
          And(scope >= 0, scope <= 3, Implies(access, member)), placement,
          "accept foreign JSExport")

    parsed = re.findall(r"case ExprKind\.(\w+) => AstExprKind\.(\w+)", body[30])
    ids = {name: j for j, (name, _) in enumerate(parsed)}
    require(len(ids) == 14, "macro expression kinds")
    kind = Int("exprKind")
    let, custom, avail, assignment, macro = Bools("let custom ifAvailable assignment macro")
    def parse(m):
        early = And(kind == ids["UNKNOWN_EXPR"], let)
        idx = kind == ids["INDEX_EXPR"]
        custom_path = And(custom, avail)
        init = kind == ids["VAR_INIT"]
        route = If(early, 0, If(idx, 1, If(custom_path, 2, If(init, 3, 4))))
        error = And(assignment, route == 3)
        mapping = {ids[a]: ids[b] for a, b in parsed}
        if m:
            mapping[ids["VAR_INIT"]] = ids["ALL"]
        stamp = If(And(macro, route != 0), lookup(kind, mapping), -1)
        return And(error == And(init, Not(custom_path), assignment),
                   stamp == If(Or(Not(macro), early), -1, kind),
                   Implies(idx, route == 1))
    check(30, "index priority, initializer assignment diagnostic and macro context preservation",
          And(kind >= 0, kind < 14, Implies(macro, Not(assignment))), parse,
          "stamp a macro initializer as ALL")

    # Before the next non-END token. Skip(COMMA) consumes one token on success.
    def separator(has, connected, param, commas, newline, m=False, double_skip=False):
        need = And(has, connected)
        missing = And(need, commas == 0)
        left = commas - If(And(need, commas > 0), 1, 0)
        test_param = And(param, Or(Not(need), double_skip))
        skip_again = And(test_param, left > 0)
        connected_next = If(test_param, skip_again, connected)
        left = left - If(skip_again, 1, 0)
        missing_line = And(has, Not(connected_next), Not(newline))
        return And(Not(missing) if not m else True, Not(missing_line)), connected_next, left
    comma_list, newline = Bools("commaList newline")
    commas = Int("commaCount")
    def nonparam(m):
        ok, _, left = separator(True, comma_list, False, commas, newline, m)
        return And(ok == If(comma_list, commas == 1, newline),
                   Implies(And(ok, comma_list), left == 0))
    check(31, "non-parameter macro separators require comma or statement boundary by parent",
          And(commas >= 0, commas <= 1), nonparam, "ignore missing comma")
    first, state, _ = separator(False, False, True, 0, False)
    second, state, _ = separator(True, state, True, commas, False)
    third, _, left = separator(True, state, True, commas, False)
    require("} else if (isParamMacro)" in body[31], "consume the parameter comma once")
    solve(unsat, commas == 1, Not(And(first, second, third, left == 0)))
    bad_third, _, _ = separator(True, state, True, commas, False, double_skip=True)
    solve(sat, commas == 1, first, second, third, left == 0, Not(bad_third))

    # Inductive step for a fold over RestParam occurrences in the first list.
    seen, named, qualified, owner_foreign, struct, foreign = Bools(
        "seenRest named hasArkTS arktsForeignOwner struct foreign")
    before, i, n = Ints("mixErrors index params")
    inherited = And(owner_foreign, Not(struct))
    eligible = Or(And(qualified, foreign), inherited)
    def rest(m):
        already = And(seen, eligible, named)
        emit = And(eligible, named, True if m else Not(already))
        misplaced = And(eligible, Not(named), i + 1 != n)
        return And(before + If(emit, 1, 0) == If(And(eligible, named), 1, 0),
                   misplaced == And(Not(named), eligible, i < n-1),
                   Implies(And(struct, Not(foreign)), Not(eligible)))
    check(35, "one mix error per eligible list, otherwise only the last position is valid",
          And(i >= 0, i < n, Implies(seen, i > 0), Implies(named, n >= 2),
              before == If(And(seen, named, eligible), 1, 0)), rest, "repeat mix diagnostic")


def verify_table(i, family, layout, omit):
    """Build the verifier trace from the && chain, compare with the field layout.

    A Boolean represents each primitive check on the same table. Trace safety
    also requires that a payload check is reachable only after its offset.
    """
    prefix = "MF_" + family + "_VT_"
    offsets = {key: int(value) for key, value in re.findall(
        r"const " + prefix + r"(\w+): UInt16 = (\d+)u16", sources["ModuleFormatSchema"])}
    if family == "DECL":
        offsets["MODE"] = 42  # literal in the generated binding
    require(sorted(offsets.values()) == list(range(4, 4 + 2*len(layout), 2)), "field layout")
    trace = ["start"]
    for term in body[i].split("return ")[1].split("&&")[1:-1]:
        field = re.search(prefix + r"(\w+)", term)
        key = field[1] if field else ("INFO" if "VerifyDeclInfo" in term else "MODE")
        op = re.search(r"Verify(\w+)", term)[1]
        if op in ("Table", "VectorOfTables"):
            op += "_" + re.search(r"(\w+)\(data, p\)", term)[1].removeprefix("PackageFormat_")
        elif op == "Field":
            op += "_" + re.search(r"<(\w+)>", term)[1] + "_" + re.search(r", (\d+)\)", term)[1]
        elif op in ("StructField", "Vector"):
            op += "_" + "_".join(re.findall(r", (\d+)", term))
        trace.append(f"{offsets[key]}_{op}")
    trace.append("end")
    require(len(trace) == entries[i-1]["decisions"] + 1 and "VerifyTableStart(verifier)" in body[i]
            and "verifier.EndTable()" in body[i], "incomplete verifier chain")
    required, prior = ["start", "end"], {}
    for j, desc in enumerate(layout):
        slot = str(4+2*j) + "_"
        ops = desc.split("/")
        required.extend(slot + op for op in ops)
        for a, b in zip(ops, ops[1:]):
            prior[slot+b] = slot+a
    results = {key: Bool("ok_"+key) for key in set(trace + required)}
    def prop(m):
        running, guarded = True, []
        for key in trace:
            if m and key == omit:
                continue
            if key in prior:
                guarded.append(Implies(running, results[prior[key]]))
            running = And(running, results[key])
        return And(running == And(*[results[k] for k in required]), *guarded)
    check(i, family + " field checks match schema and guard payload access", True,
          prop, "omit " + omit)


def schemas():
    string, strings = "Offset/String", "Offset/Vector_4/VectorOfStrings"
    def tables(name):
        return "Offset/Vector_4/VectorOfTables_" + name
    verify_table(16, "PACKAGE", [
        string, "StructField_3_1", string, string, strings, strings, tables("Imports"),
        tables("SemaTy"), tables("Decl"), tables("Expr"), tables("CompositeValue"),
        "Field_UInt8_1", "Field_UInt8_1", string, tables("FileInfo"), strings,
        "Offset/Table_CompilationOptions", "StructField_16_8"], "20_VectorOfTables_Decl")
    position = "StructField_20_4"
    verify_table(20, "DECL", [
        "Field_UInt16_2", "Field_Bool_1", string, "Offset/Table_FullId", "Offset/Table_Generic",
        position, position, string, position, "Offset/Vector_8", tables("Anno"), "Field_UInt32_4",
        string, string, string, "StructField_40_8", "Field_UInt8_1", "Offset/DeclInfo",
        tables("FullId"), "Offset/Table_Mode", "Field_Bool_1", tables("PluginSymbolMetaTable")],
        "38_DeclInfo")


def modules():
    aliases = re.findall(r'\("(\w+)", TypeKind.TYPE_(\w+), "_CNat\d+\w+E"\)', body[19])
    expected = {"Byte": "UINT8", "Int": "INT64", "UInt": "UINT64"}
    types = indexes(sources["TypeKind"], "TypeKind")
    require(len(aliases) == 3, "alias extraction")
    which, count, old = Ints("alias existing_count prior_type")
    def complete(m):
        n, ty = count, old
        for name, target in aliases:
            insert = And(which == list(expected).index(name), n <= 1 if m else n == 0)
            ty = If(insert, types["TYPE_"+target], ty)
            n = If(insert, n+1, n)
        wanted = lookup(which, {j: types["TYPE_"+t] for j, t in enumerate(expected.values())})
        return And(n == If(count == 0, 1, count), ty == If(count == 0, wanted, old))
    check(19, "freestanding Byte, Int and UInt fill only absent names with the specified types",
          And(which >= 0, which < 3, count >= 0), complete, "insert a second alias for an existing name")

    jump = Bool("jump")
    loop, mapped = Ints("loopIndex mapIndex")
    def map_expr(m):
        general = If(mapped > 0, mapped, 0)
        saved = If(jump, If(loop > 0, loop, general if m else 0), general)
        return And(Implies(jump, saved == loop), Implies(Not(jump), saved == mapped))
    check(23, "jumps use only refLoop, other nodes use mapExpr, zero means absent",
          And(loop >= 0, mapped >= 0, loop < 2**32, mapped < 2**32, Implies(Not(jump), loop == 0)),
          map_expr, "fall back to mapExpr for a jump with no loop")

    # One iteration on the normal-return paths. A prior failure must be sticky.
    acc, multi, implicit, cached, conflict, handle, legal, load, found, headers = Bools(
        "acc multi implicit cached conflict handle legal load found headers")
    macro, recursive, visible, related = Bools("macro recursive visible related")
    def step(m):
        skip = Or(multi, Not(implicit))
        removed = And(macro, recursive, Not(visible), related)
        cached_result = If(conflict, False, And(handle, acc))
        loaded_result = If(Or(Not(legal), Not(load)), False,
                           If(And(found, Not(removed)), headers if m else And(headers, acc), acc))
        result = If(skip, acc, If(cached, cached_result, loaded_result))
        fails = Or(And(cached, Or(conflict, Not(handle))),
                   And(Not(cached), Or(Not(legal), Not(load), And(found, Not(removed), Not(headers)))))
        return result == And(acc, Or(skip, Not(fails)))
    check(25, "import loop preserves all earlier failures and accumulates per-import errors",
          True, step, "overwrite previous failure with header status")

    ark = Bool("declArkTS")
    prior = Int("earlier_options")
    is_ark, args = Bools("ArkTS args")
    def marker(m):
        write = And(is_ark, ark, args)
        count = prior + If(write, 1, 0)
        flag = write if m else Or(prior > 0, write)
        fallback = And(ark, Not(flag))
        return And(fallback == And(ark, count == 0),
                   (count + If(fallback, 1, 0) > 0) == ark)
    check(26, "ArkTS option flag is sticky and marker is exclusive with options",
          And(prior >= 0, Implies(prior > 0, ark)), marker,
          "reset the options flag on a later unrelated annotation")

    # Writer emits the try block, zero or more catches, then an optional-finally
    # index (zero when absent). Observe the loader at an arbitrary operand.
    catches, j = Ints("catchCount operand")
    def layout(m):
        length = catches + 2
        catch = And(j >= 1, j < length if m else j < length-1)
        final = j == length-1
        return And(catch == And(j > 0, j <= catches), final == (j == catches+1),
                   If(j == 0, 1, 0) + If(catch, 1, 0) + If(final, 1, 0) == 1)
    check(33, "writer-produced try, catch and finally operand indices partition the vector",
          And(catches >= 0, catches <= 2**32-3, j >= 0, j < catches+2), layout,
          "include the finally slot in the catch loop")

    # Eligible variable-like declarations past the invalid-cache early return.
    # 0 = NOT, 1 = HALF, 2 = FULL. Observe an existing or successfully wrapped type.
    dm, tm = Ints("declaration_mode type_mode")
    exists, alias, fn = Bools("hasTypeNode alias functionType")
    def refs(m):
        wrap = And(Not(exists), Or(alias, fn, dm != 0))
        has = Or(exists, wrap)
        out = If(And(has, dm != 0, True if m else tm == 0), dm, tm)
        return And(Implies(dm != 0, has), Implies(tm != 0, out == tm),
                   Implies(tm == 0, out == dm), Implies(Not(has), And(Not(alias), Not(fn))))
    check(34, "explicit type modes survive and absent modes inherit the declaration mode",
          And(dm >= 0, dm <= 2, tm >= 0, tm <= 2, Implies(Not(exists), tm == 0)),
          refs, "overwrite an explicit type mode")


def main():
    bind()
    dispatch()
    annotations()
    replacement()
    cloning()
    semantic_fields()
    parsing()
    schemas()
    modules()
    require(proved == set(range(1, 36)), "missing evidence")
    print(f"[PASS] {len(proved)} nonvacuous Z3 proofs, {len(proved)} mutants rejected")


if __name__ == "__main__":
    main()
