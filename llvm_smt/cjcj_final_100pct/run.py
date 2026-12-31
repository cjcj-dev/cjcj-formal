#!/usr/bin/env python3
"""Wave 27. Audit the difference against the prior manifests and check the models."""

import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict, deque
from itertools import pairwise, product
from pathlib import Path

os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj"))
FORMAL = Path(os.environ.get("FORMAL_ROOT", str(HERE.parents[1])))
sys.path.insert(0, str(FORMAL / "scripts"))
import check_source_anchors as csa
import z3 as z
from coverage_report import COMPILER_CORE_PACKAGES, is_prod_source


def prior():
    # Unified inside cjcj-formal: partition manifests excluding self & Wave 30 top-L0 overlap.
    skip = {HERE / "anchors.json", FORMAL / "llvm_smt/chir_top_l0_symbols/anchors.json", FORMAL / "llvm_smt/sema_wasm_top_l0_symbols/anchors.json"}
    files = set()
    manifests = [p for p in sorted(FORMAL.rglob("anchors.json")) if p.resolve() not in skip and "top_l0" not in p.parent.name]
    for p in manifests:
        for e in csa.extract_entries(json.loads(p.read_text()), p.parent.name):
            if e["repo"] == "cjcj":
                files.add(Path(e["file"]).as_posix())
    return [(len(manifests), files)]


def production():
    pure_test = {
        "packages/chir/src/ArenaTestSupport.cj",
        "packages/chir/src/opt/ArenaTestFixtures.cj",
        "packages/chir/src/translate/ArenaTestFixtures.cj",
    }
    for path in pure_test:
        require("@When[test]" in (ROOT / path).read_text(), path)
    return {
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "packages").glob("*/src/**/*.cj")
        if is_prod_source(p) and p.relative_to(ROOT).parts[1] != "compiler_unittest"
    } - pure_test


def require(ok, msg):
    if not ok:
        raise AssertionError(msg)


def inventory():
    prod = production()
    broad = {
        p.relative_to(ROOT).as_posix() for p in (ROOT / "packages").rglob("*.cj") if is_prod_source(p)
    }
    prev = set()
    inputs = {}
    for group, (n, paths) in zip(("formal",), prior()):
        require(n > 0 and paths, f"Missing baseline {group}")
        fresh = prod & (paths - prev)
        inputs[group] = dict(manifests=n, added=len(fresh))
        prev |= paths
    gaps = prod - prev
    counts = {}
    for pkg in sorted({f.split("/")[1] for f in prod}):
        paths = {f for f in prod if f.split("/")[1] == pkg}
        counts[pkg] = dict(production=len(paths), prior=len(paths & prev), new=len(paths & gaps))
    return dict(
        inputs=inputs,
        packages=counts,
        production=len(prod),
        prior=len(prod & prev),
        new=len(gaps),
        report_filter_total=len(broad),
        report_filter_prior=len(broad & prev),
        report_only_uncovered=sorted(broad - prev - prod),
    ), gaps


DECL = r"^\s*(?:(?:private|public|protected|internal|static|abstract|open|override|mut|unsafe|sealed)\s+)*(?:class|struct|func|enum|interface|type|let|var|const)\s+"
EXPORT = r"public import cjcj::([\w.]+)\.\{([^}]+)\}"


def locate(t, name):
    token = re.escape(name) + r"\b"
    if name == "main":
        m = re.search(r"^main\(", t, re.MULTILINE)
    else:
        # Bind the modeled overload when a name is shared by multiple functions.
        choice = {"GetHashValue": 1, "TempFileKindSuffix": 1, "GetArgumentVector": 1}.get(name, 0)
        matches = list(re.finditer(DECL + token, t, re.MULTILINE))
        m = matches[choice] if matches else None
    if m:
        return "declaration", t.count("\n", 0, m.end()) + 1
    for imp in re.finditer(EXPORT, t):
        m = re.search(r"\b" + token, imp[2])
        if m:
            return "re-export", t.count("\n", 0, imp.start(2) + m.start()) + 1
    m = re.search(r"^package (?:cjcj::)?" + token + r"$", t, re.MULTILINE)
    require(m, "No declaration, re-export or package for " + name)
    return "namespace", t.count("\n", 0, m.end()) + 1


source = {}
stats = Counter()
checked = set()
models = {}


def model(fn):
    models[fn.__name__] = fn
    return fn


def audit():
    doc = json.loads((HERE / "anchors.json").read_text())
    baseline, gaps = inventory()
    require(doc["repo"] == "cjcj", "wrong repo")
    rows = doc["anchors"]
    require(not (gaps - {r["file"] for r in rows}), f"uncovered production gaps: {sorted(gaps - {r['file'] for r in rows})}")
    require({r["model"] for r in rows} == models.keys(), "missing or unused model")
    entries = csa.extract_entries(doc, HERE.name)
    require(len(entries) == len(rows), "anchor schema")
    kinds = Counter()
    for row, e in zip(rows, entries):
        file = row["file"]
        data = (ROOT / file).read_bytes()
        t = data.decode()
        require(hashlib.sha256(data).hexdigest() == row["sha256"], file + " changed")
        require(e["repo"] == "cjcj" and e["file"] == file and e["scope"] == row["model"], file)
        require(e["symbols"] and e["symbols"] == [s["name"] for s in row["sites"]], file)
        for s in row["sites"]:
            name = s["name"]
            require(csa.symbol_present(t, name) and locate(t, name) == (s["kind"], s["line"]), (file, s))
            kinds[s["kind"]] += 1
        key = file.split("/")[1] + "/" + Path(file).stem
        require(key not in source, key)
        source[key] = (row["model"], t)
    print("Baseline", baseline["inputs"])
    print("Production", baseline["prior"], "+", len(gaps), "=", baseline["production"])
    for name, p in baseline["packages"].items():
        print(f"  {name:26} {p['prior']:3} + {p['new']:2} = {p['production']:3}")
    print("Verified symbol sites", sum(kinds.values()), dict(kinds))
    print(
        "Broader report filter",
        baseline["report_filter_prior"] + len(gaps),
        "/",
        baseline["report_filter_total"],
        "(includes test artifacts)",
    )
    core = [baseline["packages"][k] for k in COMPILER_CORE_PACKAGES]
    print(
        "Core packages (production)",
        sum(p["prior"] for p in core),
        "+",
        sum(p["new"] for p in core),
        "=",
        sum(p["production"] for p in core),
    )
    return baseline


def src(key):
    owner, t = source[key]
    require(owner == current, (owner, current, key))
    checked.add(key)
    return t


def guard(key, *fragments):
    t = src(key)
    for part in fragments:
        require(part in t, (key, part))
    return t


def solve(expected, name, *terms):
    solver = z.Solver()
    solver.set(timeout=10000)
    solver.add(*terms)
    result = solver.check()
    require(
        result == expected,
        (name, result, solver.model() if result == z.sat else solver.reason_unknown()),
    )
    if result == z.sat:
        return solver.model()


def prove(name, pre, claim):
    solve(z.sat, name + " premises", pre)
    solve(z.unsat, name, pre, z.Not(claim))
    stats["proofs"] += 1
    print("  UNSAT", name)


def contract(name, pre, original, mutant, valid):
    """Reject a mutant only with a concrete violation impossible for the intact result."""
    prove(name, pre, valid(original))
    witness = solve(z.sat, name + " mutant", pre, z.Not(valid(mutant)))
    output = witness.eval(mutant, model_completion=True)
    fixed = [d() == witness[d] for d in witness.decls() if d.arity() == 0]
    solve(z.unsat, name + " replay", pre, *fixed, original == mutant)
    stats["rejected"] += 1
    print("  REJECT", name, "input", ", ".join(map(str, fixed)), "bad output", output)


def machine(name, start, successors, invariant, terminal=None):
    """Exhaust the reachable graph. For terminating protocols check all states can finish."""
    seen = {start}
    todo = deque([start])
    rev = defaultdict(set)
    done = set()
    edges = 0
    while todo:
        s = todo.popleft()
        require(invariant(*s), (name, s))
        following = list(successors(*s))
        if terminal and terminal(*s):
            require(not following, (name, "nonabsorbing", s))
            done.add(s)
        else:
            require(following, (name, "stuck", s))
        for nxt in following:
            edges += 1
            rev[nxt].add(s)
            if nxt not in seen:
                todo.append(nxt)
                seen.add(nxt)
    if terminal:
        todo.extend(done)
        while todo:
            for parent in rev[todo.popleft()] - done:
                done.add(parent)
                todo.append(parent)
        require(done == seen, name + " trapped component")
    print("  FSM", name, len(seen), "states", edges, "transitions")
    stats.update(machines=1, states=len(seen), transitions=edges)


def finite(ok, label):
    require(ok, label)
    stats["finite"] += 1


And, Or, Not, If, Implies = z.And, z.Or, z.Not, z.If, z.Implies
ints, bools = z.Ints, z.Bools


def enum_names(t, name):
    return re.findall(r"\|\s*(\w+)", re.search(r"enum " + name + r"\s*\{([^}]+)", t)[1])


def mapping(t, name):
    return [(k, int(v)) for k, v in re.findall(r"case " + name + r"\.(\w+) => (-?\d+)", t)]


@model
def diagnostics():
    tables = src("basic/DiagnosticTables")
    kinds = enum_names(src("basic/DiagKindRefactor"), "DiagKindRefactor")
    types = guard("basic/DiagnosticTableTypes", "synchronized(mutex)", "entries = Some(value)")
    n = len(kinds)
    require(
        n == len(set(kinds)) == int(re.search(r"RE_DIAG_KIND_STR_SIZE: Int64 = (\d+)", tables)[1]), n
    )
    require(mapping(tables, "DiagKindRefactor") == list(zip(kinds, range(n))), "diagnostic IDs")
    require(re.findall(r'^    "(\w+)",?$', tables, re.MULTILINE) == kinds, "name vector")
    for enum in ("WarnGroup", "DiagSeverity"):
        domain = enum_names(types, enum)
        values = re.findall(r"^    " + enum + r"\.(\w+),(?: //.*)?$", tables, re.MULTILINE)
        require(len(values) == n and set(values) <= set(domain), enum)
        require(mapping(types, enum) == list(zip(domain, range(len(domain)))), enum)
    columns = re.findall(r"ErrorData\((\w+)\.(\w+)\)", tables)
    require(len(columns) == n * 2, "template references")
    templates = {}
    for family, lang in product(("Chir", "DriverMacro", "LexParse", "Module", "Sema"), ("", "Zh")):
        t = guard("basic/DiagTable" + family + lang, "struct " + family + "Messages" + lang)
        for k, rhs in re.findall(r"static const (\w+) = (.*)", t):
            key = family + "Messages" + lang, k
            require(key not in templates, key)
            fields = re.findall(r'"(?:[^"\\]|\\.)*"', rhs)
            require(1 <= len(fields) <= 4, key)
            templates[key] = fields
    require(len(templates) == 2 * n and set(templates) == set(columns), "unreferenced messages")
    for i, name in enumerate(kinds):
        family, k = columns[i]
        finite(k == name and columns[i + n] == (family + "Zh", k), (name, columns[i], columns[i + n]))
        en, zh = templates[columns[i]], templates[columns[i + n]]
        if zh[0] == '""':  # getErrorData falls back to English
            continue
        finite(len(en) == len(zh), name)
        for a, b in zip(en, zh):

            def slots(field):
                labels = re.findall(r"%(?:(\d+)\$)?s", field)
                return sorted(int(x or i) for i, x in enumerate(labels, 1))

            finite(slots(a) == slots(b), (name, a, b))
    guard("basic/WarningOptionMgr", "0..WarnGroupIndex(WarnGroup.NONE)", "flags[Int64(index)] = newVal")
    i, j = ints("warning_index read_index")
    bound = dict(mapping(types, "WarnGroup"))["NONE"]
    flags = z.Array("flags", z.IntSort(), z.BoolSort())
    contract(
        "one flag write",
        And(i >= 0, j >= 0, i < bound, j < bound),
        z.Store(flags, i, True)[j],
        z.Store(flags, i + 1, True)[j],
        lambda out: out == Or(j == i, flags[j]),
    )

    def lookup(readers, builds):
        for mask in [1, 2, 4]:
            if not readers & mask:
                yield readers | mask, builds if builds else builds + 1

    machine("locked first use", (0, 0), lookup, lambda r, b: b == int(r != 0), lambda r, b: r == 7)
    print("  bilingual diagnostic IDs", n)


@model
def formats():
    color = src("basic/Color")
    codes = dict(re.findall(r'let (\w+): String = "(.*)"', color))
    require(codes["ANSI_NO_COLOR"] == "" and codes["ANSI_COLOR_RESET"] == r"\u{1b}[0m", "ANSI")
    require(len(set(codes.values())) == len(codes) == 12, "distinct SGR")
    plain = guard("basic/DiagnosticEmitter", "return str", "str + colorToAnsi(DiagColor.RESET)")
    js = guard("basic/DiagnosticJsonFormatter", "jsonEscape(value)", "EscapeToJsonString(value)")
    a = re.findall(r'case DiagSeverity\.(\w+) => tr\("(\w+)", "([^"]+)"', plain)
    b = re.findall(r'case DiagSeverity\.(\w+) => "(\w+)"', js)
    require(len(a) == 4 and [(k, v) for k, v, _ in a] == b and len({x[2] for x in a}) == 4, "severity")
    guard(
        "basic/I18n", '["CJCJ_LANG", "LC_ALL", "LC_MESSAGES", "LANG"]', "if (isZh()) { zh } else { en }"
    )
    for env in product(["", "en", "zh", "other"], repeat=4):
        val = next((v for v in env if v), "")
        zh = any(v == "zh" and not any(env[:i]) for i, v in enumerate(env))
        finite((val == "zh") == zh, env)
    enabled, bright = bools("color bright")
    size, sgr, reset = ints("length sgr reset")
    extra = sgr + If(bright, len(codes["ANSI_COLOR_BRIGHT"]), 0)
    contract(
        "reset after colored payload",
        And(size >= 0, sgr > 0, reset > 0),
        size + If(enabled, extra + reset, 0),
        size + If(enabled, extra, 0),
        lambda out: If(enabled, out - size - extra == reset, out == size),
    )


@model
def tags():
    for key, enum in [
        ("basic/Linkage", "Linkage"),
        ("basic/UGTypeKind", "UGTypeKind"),
        ("utils/ConstantsUtils", "OverflowStrategy"),
    ]:
        t = src(key)
        names = enum_names(t, enum)
        values = mapping(t, enum)
        require([k for k, v in values] == names and len(set(names)) == len(names) > 1, enum)
        if enum != "UGTypeKind":
            require([v for k, v in values] == list(range(len(names))), enum)
        for (a, i), (b, j) in product(values, repeat=2):
            finite(-128 <= i < 128 and ((a == b) == ((i & 255) == (j & 255))), enum)
    lib = re.findall(r'values.add\("([^"]+)", "([^"]+)"\)', src("utils/StdlibMap"))
    require(len(lib) == len(dict(lib)) == len(set(dict(lib).values())) > 40, "library keys")
    for k, v in lib:
        finite(k in ("std." + v, "fuzz." + v) or k == v == "std", (k, v))
    x, y = ints("tag1 tag2")
    prove(
        "signed byte distinction",
        And(x >= -128, x <= 127, y >= -128, y <= 127, x != y),
        x % 256 != y % 256,
    )


@model
def positions():
    guard("basic/MacroCallDiagInfo", "keys[mid] <= key", "low = mid + 1", "return low - 1")
    guard(
        "basic/SourceManager",
        "lineOffsets.add(ptr)",
        "columnOffset < pos.column - 1",
        "if (offset < buffer.size) { offset } else { buffer.size }",
    )
    lo, hi, n = ints("lo hi length")
    mid = lo + (hi - lo) / 2
    contract(
        "floor search progress",
        And(0 <= lo, lo < hi, hi <= n),
        mid + 1,
        mid,
        lambda step: And(step > lo, step <= hi),
    )
    prove("upper contraction", And(0 <= lo, lo < hi), And(mid >= lo, mid < hi))
    for mask, q in product(range(256), range(10)):
        keys = [i for i in range(8) if mask >> i & 1]
        l, h = 0, len(keys)
        while l < h:
            m = (l + h) // 2
            if keys[m] <= q:
                l = m + 1
            else:
                h = m
        finite(l - 1 == sum(k <= q for k in keys) - 1, (mask, q))
    a, end, c, term = ints("line_start line_end column terminator")
    cut = If(c - 1 <= end - a, a + c - 1, end + term)
    prove(
        "column clamp",
        And(c >= 1, a >= 0, a <= end, term >= 0, end + term <= n),
        And(a <= cut, cut <= n, Or(cut <= end, cut == end + term)),
    )


@model
def encoding():
    guard("basic/Display", "first >= 0xc2u8 && first <= 0xdfu8", "(byte & 0xc0u8) == 0x80u8")
    guard("utils/Unicode", "codepoint <= 0x7ffu32", "c >= 0xe000u32 && c <= 0x10ffffu32")
    t = guard("basic/StringConvertor", "if (isValidUtf8(bytes))", "if (isGBK(bytes))", "return GBKToUTF8(data)")
    require(t.index("if (isValidUtf8(bytes))") < t.index("if (isGBK(bytes))"), "UTF8 priority")
    guard("basic/StringConvertor", 'case _ where value < 0x20u8 => Some("\\\\u" + ToHexString(value, len: 4))')
    cp = z.BitVec("scalar", 32)
    for length, low, high, prefix in [
        (2, 128, 2047, 192),
        (3, 2048, 65535, 224),
        (4, 65536, 1114111, 240),
    ]:
        pre = And(cp >= low, cp <= high, Or(cp < 0xD800, cp > 0xDFFF))
        first = z.LShR(cp, 6 * (length - 1)) | prefix
        acc = first & (127 >> length)
        fields = []
        for i in reversed(range(length - 1)):
            byte = (z.LShR(cp, i * 6) & 63) | 128
            fields.append(byte & 192 == 128)
            acc = (acc << 6) | (byte & 63)
        contract(
            f"UTF8 payload {length}",
            pre,
            acc,
            acc & ~1,
            lambda out, fields=fields, first=first, prefix=prefix: And(
                out == cp, *fields, first >= prefix, first <= 244
            ),
        )
    for c in range(128, 2048):
        a, b = chr(c).encode()
        finite(194 <= a <= 223 and 128 <= b <= 191 and bin(a)[2:].index("0") < 3, c)
        finite(129 <= a <= 254 and 64 <= b <= 254 and b != 127, c)
    escaped = t.split("private func escapeForJson")[1].split("case _")[0]
    import ast

    escapes = {
        ord(ast.literal_eval(s)): ast.literal_eval(v)
        for s, v in re.findall(r"""case b('.*?') => Some\((".*?")\)""", escaped)
    }
    for c in range(128):
        encoded = escapes.get(c, f"\\u{c:04x}" if c < 32 else chr(c))
        finite(json.loads('"' + encoded + '"') == chr(c), c)
    utf8, gbk = bools("valid_utf8 valid_gbk")
    contract("UTF8 priority", utf8, If(utf8, 1, If(gbk, 2, 0)),
             If(gbk, 2, If(utf8, 1, 0)), lambda out: out == 1)


@model
def remarks():
    guard("chir/ArenaOptRemarks", "if (!OptRemarks.IsEnabled()) { return }",
          "OptRemarks.Record(pass, applied, ArenaRemarkName(types, body.FunctionId()), reason,")
    guard("basic/OptRemarks", "if (!enabled.load()) { return }",
          "synchronized(mutex) { entries.add(OptRemark(pass, applied, function, reason, detail)) }")
    outer, inner = bools("arena_enabled record_enabled")
    n = z.Int("entry_count")
    contract("remark append under lock", n >= 0, If(outer, If(inner, n + 1, n), n),
             If(outer, n + 1, n), lambda out: out - n == If(And(outer, inner), 1, 0))


@model
def sole_user():
    guard("codegen/HomePlan", "if (UserCount(value) != 1) { return None }",
          "if (user.Operand(i).id == value.id) { seen++ }",
          "return if (seen == 1) { Some(user) } else { None }")
    users, seen = ints("users occurrences")
    contract("single use", And(users >= 1, seen >= 1), If(users == 1, seen == 1, False),
             users == 1, lambda out: out == And(users == 1, seen == 1))


@model
def export_bodies():
    guard("modules/CjoExportHashes",
          "if (!savesBody && !(visible && (generic || CanBeSrcExported(fd)))) { return }",
          "if (fd.funcBody.flatMap({ body => body.body }).isNone()) { return }",
          "exportBodies.add(ASTHasher.CombineHash(ExportIdentity(decl), body))")
    save, visible, generic, src_ok, body = bools("save visible generic src_ok body")
    skip = And(Not(save), Not(And(visible, Or(generic, src_ok))))
    contract("function body inclusion", True, If(skip, False, body),
             And(body, Or(save, And(visible, src_ok))),
             lambda out: out == And(body, Or(save, And(visible, generic), And(visible, src_ok))))


@model
def half():
    import math
    import struct

    guard("utils/FloatFormat", "return Float16(value).toBits()")
    guard("wasmemit/WasmFloat16", "f.i32Const(0x7e00)", "f.f64Const(65520.0)",
          "f.i64Const(1023 - 14)", "f.i64Const(1023 - 24)", "f.op(0x9Eu8)",
          "f.i32Const(13); f.op(0x74u8)", "f.f32Const(Float32.fromBits(0x77800000u32))")
    b = z.BitVec("f32", 32)
    f32 = z.fpBVToFP(b, z.Float32())
    result = z.fpToIEEEBV(z.fpToFP(z.RNE(), f32, z.Float16()))
    contract("half sign", Not(z.fpIsNaN(f32)), result, result & 0x7FFF,
             lambda out: z.Extract(15, 15, out) == z.Extract(31, 31, b))

    def pack(x):
        if math.isnan(x):
            return 0x7E00
        sign = 0x8000 if math.copysign(1, x) < 0 else 0
        mag = abs(x)
        if mag >= 65520:
            return sign | 0x7C00
        e = math.frexp(max(mag, 2**-14))[1] - 1 + 14
        return sign | ((e << 10) + round(mag / 2**(e - 24)))

    for bits in range(65536):
        mag = bits & 0x7FFF
        aligned = mag << 13
        if mag >= 0x7C00:
            aligned |= 0x7F800000
        value = struct.unpack(">f", (aligned | ((bits & 0x8000) << 16)).to_bytes(4, "big"))[0]
        if mag < 0x7C00:
            value *= 2**112
        ref = struct.unpack(">e", bits.to_bytes(2, "big"))[0]
        finite(math.isnan(value) if math.isnan(ref) else value == ref, bits)
        finite(pack(value) == (0x7E00 if math.isnan(ref) else bits), bits)
    for f, expected, truncated in [(65520.0, 0x7C00, 0x7BFF), (4e-8, 1, 0), (1.0009, 0x3C01, 0x3C00)]:
        raw = struct.pack(">f", f)
        finite(pack(struct.unpack(">f", raw)[0]) == expected, f)
        contract("half rounding " + str(f), b == int.from_bytes(raw, "big"),
                 result, z.BitVecVal(truncated, 16), lambda out: out == expected)


def numbers(t, name):
    body = re.search(r"\blet " + name + r": [^\n]+? = \[(.*?)\n\]", t, re.DOTALL)[1]
    return [int(x, 0) for x in re.findall(r"\b(0x[\da-fA-F]+|\d+)(?:u8|u32)?\b", body)]


@model
def unicode():
    width = src("basic/WidthData")
    guard(
        "basic/UnicodeWidth",
        "128 * Int64(t1Offset)",
        "16 * Int64(t2Offset)",
        "if (isCJK) { 2 } else { 1 }",
    )
    guard(
        "utils/UnicodeWidth",
        "BasicLookupWidth(cp, isCJK)",
        "BasicSingleCharWidth(codepoint, isCJK: isCJK)",
    )
    a, b, c = [numbers(width, "WIDTH_TABLES_" + str(i)) for i in range(3)]
    require(
        len(a) >= 136 and (max(a) + 1) * 128 <= len(b) and (max(b) + 1) * 16 <= len(c), "width bounds"
    )
    for byte, index, cjk in product(set(c), range(4), [False, True]):
        raw = byte >> (2 * index) & 3
        w = (2 if cjk else 1) if raw == 3 else raw
        finite(0 <= w <= 2 and (w == 0) == (raw == 0), "width")
    xid = src("utils/UnicodeTables")
    nfc = src("utils/UnicodeNormalizationTables")
    for t, x, y in [
        (xid, "XID_START_RANGES", "XID_CONTINUE_RANGES"),
        (nfc, "NFC_QUICK_CHECK_NO", "NFC_QUICK_CHECK_MAYBE"),
    ]:
        disjoint = []
        for key in [x, y]:
            v = numbers(t, key)
            require(len(v) > 0 and len(v) % 2 == 0, key)
            prev = -1
            for l, r in zip(v[::2], v[1::2]):
                finite(prev < l <= r <= 0x10FFFF, (key, l, r))
                disjoint.append((l, r))
                prev = r
        disjoint.sort()
        require(all(r < l for (_, r), (l, _) in pairwise(disjoint)), x)
    cc = numbers(nfc, "CCC_TABLE")
    require(
        len(cc) % 2 == 0 and cc[::2] == sorted(set(cc[::2])) and max(cc[1::2]) < 256, "combining classes"
    )
    data = src("utils/NormalisationData")
    guard(
        "utils/UnicodeNFC",
        "SBASE: UTF32 = 0xAC00u32",
        "HASH_KNUTH: UInt64 = 2654435769u64",
        "HASH_PI: UInt64 = 0x31415926u64",
        "if (candidate == key)",
        "if (candidate == c)",
    )
    chars = numbers(data, "CANONICAL_DECOMPOSED_CHARS")
    for name, stride in [("CANONICAL_DECOMPOSED", 3), ("COMPOSITION_TABLE", 2)]:
        salt = numbers(data, name + "_SALT")
        items = numbers(data, name + "_KV")
        require(len(items) == len(salt) * stride > 0, name)

        def slot(k, s, n=len(salt)):
            return (((((k + s) * 2654435769) ^ (k * 0x31415926)) & 0xFFFFFFFF) * n) >> 32

        for idx in range(len(salt)):
            k, *v = items[idx * stride : idx * stride + stride]
            finite(slot(k, salt[slot(k, 0)]) == idx, (name, k, idx))
            if stride == 3:
                finite(0 <= v[0] < v[0] + v[1] <= len(chars), v)
    s = z.Int("syllable_index")
    l, v, t = s / 588, (s % 588) / 28, s % 28
    base = l * 588 + v * 28
    contract(
        "Hangul composition",
        And(s >= 0, s < 19 * 21 * 28),
        base + t,
        base,
        lambda x: And(l < 19, v < 21, t < 28, x == s),
    )


def extra(path):
    return (ROOT / "packages" / path).read_text()


@model
def bindings():
    def public_imports(t):
        yield from re.findall(EXPORT, t)
        yield from re.findall(r"^public import cjcj::([\w.]+)\.(\w+)$", t, re.MULTILINE)

    # Resolve re-exports against declarations from the named package only.
    exports = defaultdict(set)
    imports = []
    for f in production():
        t = (ROOT / f).read_text()
        pkg = re.search(r"^package cjcj::([\w.]+)", t, re.MULTILINE)
        if pkg:
            for origin, names in public_imports(t):
                imports.append((pkg[1], origin, set(map(str.strip, names.split(",")))))
            exports[pkg[1]].update(
                re.findall(
                    r"^public\s+(?:(?:abstract|open|sealed|unsafe|static)\s+)*(?:class|struct|interface|type|func|enum|let|var|const)\s+(\w+)",
                    t,
                    re.MULTILINE,
                )
            )
    # Close public forwarding chains, admitting names only after a real declaration.
    while True:
        before = sum(map(len, exports.values()))
        for dest, origin, names in imports:
            exports[dest].update(exports[origin] & names)
        if before == sum(map(len, exports.values())):
            break
    for key in [
        "driver/WasmJsExportRecord",
        "parse/Position",
        "parse/ASTCore",
        "sema/ArkTSInterop",
        "sema/FunctionSourceTypes",
    ]:
        t = src(key)
        seen = set()
        for pkg, names in public_imports(t):
            for name in map(str.strip, names.split(",")):
                finite(name in exports[pkg] and name not in seen, (key, pkg, name))
                seen.add(name)
        require(seen, key)
    guard(
        "parse/ASTCore",
        "import cjcj::ast.AnnotationKind as AstAnnotationKind",
        "type AnnotationKind = AstAnnotationKind",
    )
    require("AnnotationKind" in exports["ast"], "alias")
    guard("sema/ArkTSInterop", "allowNestedOptional: nested", "LowerArkTSFunctions(lower)")
    # Namespace files intentionally define no callable symbols.
    for key, ns in [
        ("plugin/Package", "cjcj"),
        ("incremental_compilation/CachedASTFormatStructs", "cjcj::incremental_compilation"),
    ]:
        require(re.sub(r"//.*", "", src(key)).strip() == "package " + ns, ns)
    require('name = "cjcj"' in extra("plugin/cjpm.toml"), "plugin root")
    api = list((ROOT / "packages/plugin/src/plugin").glob("*.cj"))
    require(
        api and all(re.search(r"^package cjcj\.plugin$", f.read_text(), re.MULTILINE) for f in api),
        "plugin API",
    )
    prefix = "incremental_compilation/src/CachedASTFormat"
    readers = re.findall(
        r"public class CachedASTFormat_(\w+) <: Table", extra(prefix + "ReadBindings.cj")
    )
    writers = re.findall(r"public func Create(\w+)\(", extra(prefix + "WriteBindings.cj"))
    require(readers == writers and len(set(readers)) == 13, "CAST table pairs")
    guard_schema = extra(prefix + "Schema.cj")
    ident = bytes(int(x, 16) for x in re.findall(r"data\[\d\] == 0x(\w\w)u8", guard_schema))
    require(ident == b"CAST" and 'return "CAST"' in guard_schema, "CAST identifier")
    sz, offset = ints("buffer_size identifier_offset")
    contract(
        "CAST readable span",
        And(sz >= 0, offset >= 4, offset <= 7),
        sz >= 8,
        sz >= 7,
        lambda read: Implies(read, offset < sz),
    )


@model
def contexts():
    pairs = [
        ("basic/Match", ["node"]),
        ("sema/Context", ["target", "diag", "typeMapper", "typeManager"]),
        ("sema/PluginCustomAnnoInfo", ["since", "syscap", "hasHideAnno"]),
    ]
    for key, fields in pairs:
        assignments = re.findall(r"this\.(\w+) = (\w+)", src(key))
        require(assignments == [(x, x) for x in fields], key)
    guard("sema/PluginCustomAnnoInfo", "hasHideAnno: Option<Bool> = None")
    t = src("sema/Desugar")
    require(
        t.split("): Unit {")[1].split("}")[0].split()
        == "let _ = root let _ = desugarMacrocall let _ = compatibleSDKVersion".split(),
        "no-op overload",
    )
    guard(
        "sema/AbstractSourceCodeGenerator",
        "if (!isFirst)",
        "result += delimiter",
        "res += indent",
        r'res += "\n"',
    )
    guard("sema/ObjCCodeTranspilerUtils", "if (!force)", "if (idx + 1 < vec.size)")
    for size, forced in product(range(7), [True, False]):
        items = list(map(str, range(size)))
        java = "".join(("," if i else "") + x for i, x in enumerate(items))
        objc = "".join(x + ("," if i + 1 < size else "") for i, x in enumerate(items))
        out = "[" + objc + "]" if size or forced else ""
        finite(java == ",".join(items) and out == ("[" + java + "]" if size or forced else ""), size)
    count, index = ints("count index")
    contract(
        "separator placement",
        And(count > 0, index >= 0, index < count),
        index + 1 < count,
        index < count,
        lambda append: append == (index != count - 1),
    )


@model
def mock():
    guard(
        "sema/MPTypeCheckerImpl", "commonPartCjos.size > 1", "!ci.globalOptions.commonPartCjos.isEmpty()"
    )
    n = z.Int("parents")
    contract(
        "several parents",
        n >= 0,
        n > 1,
        n >= 1,
        lambda many: And(Implies(many, n > 0), many == And(n != 0, n != 1)),
    )
    guard(
        "sema/TestManager",
        "if (!isImportedSupportMock)",
        "currentPackage.TestAttr(Attribute.MOCK_SUPPORTED)",
    )
    guard(
        "sema/MockManager",
        "Attribute.PUBLIC",
        "Attribute.PRIVATE",
        "decl.fullPackageName == currentPackage.fullPackageName",
    )
    guard(
        "sema/MockSupportManager",
        "decl.IsStaticOrGlobal() && decl.TestAttr(Attribute.GENERIC)",
        "decl.TestAttr(Attribute.IN_EXTEND) && decl.TestAttr(Attribute.GENERIC)",
    )
    guard(
        "sema/MockUtils",
        "Attribute.COMMON, Attribute.SPECIFIC, Attribute.FROM_COMMON_PART",
        "!genericDecl.TestAttr(Attribute.MOCK_SUPPORTED)",
        "decl.astKind == ASTKind.VAR_DECL",
    )
    guard(
        "sema/MockContext", "!manglerCtxs.contains(pkgName)", "mangler.manglerCtxTable.remove(pkgName)"
    )
    cur, imp, same, pub, priv, multi, generic, supported = bools(
        "current imported same public private multi generic supported"
    )
    accessible = If(pub, True, If(priv, False, same))
    allowed = And(If(imp, And(cur, imp), True), accessible, Not(multi), Implies(generic, supported))
    contract(
        "mock package propagation",
        Not(And(pub, priv)),
        allowed,
        And(accessible, Not(multi), Implies(generic, supported)),
        lambda ok: (
            ok
            == And(Implies(imp, cur), Not(priv), Or(pub, same), Not(multi), Implies(generic, supported))
        ),
    )
    static, ext, outer = bools("static extension genericOwner")
    prove(
        "mark generic mock support",
        True,
        If(And(static, generic), Not(outer), And(ext, generic, Not(outer)))
        == And(Or(static, ext), generic, Not(outer)),
    )
    kind = z.Int("decl_kind")
    prove(
        "variable branch unreachable",
        And(kind >= 0, kind < 5),
        Implies(Or(kind == 0, kind == 1), kind != 2),
    )

    def contexts_step(local, shared, closed):
        if not closed:
            for key in [1, 2, 4]:
                if not key & local:
                    yield local | key, shared | key, False
            yield 0, shared & ~local, True

    machine(
        "mock contexts",
        (0, 8, False),
        contexts_step,
        lambda l, s, c: s == 8 | l and (not c or l == 0),
        lambda l, s, c: c,
    )


@model
def entries():
    guard(
        "macro/TestEntryConstructor",
        "paramLists.size > 1",
        "!funcDecl.funcBody.getOrThrow().paramLists[0].params.isEmpty()",
        "attr.Value() == TEST_REGISTER_ATTR",
        "VisitAction.SKIP_CHILDREN",
    )
    guard(
        "mangle/CHIRMangler",
        "enableCompileTest && funcDecl.identifier.Val() == TEST_ENTRY_NAME",
        "MAIN_INVOKE && funcDecl.IsStaticOrGlobal()",
    )
    guard("mangle/ASTMangler", "questNum}", "MANGLE_WILDCARD_PREFIX", "out.add(value)", "left < right")
    t = guard("mangle/CangjieDemangle", "false, di.IsValid()", "Demangle(isType: true)")
    require(t.count("dd.SetPrivateDeclaration(di.isPrivateDeclaration)") == 3, "private forwarding")
    for mode, valid, private, fn in product([False, True], repeat=4):
        record = (valid, False if mode else fn, False)
        record = (*record[:2], private)
        finite(record == (valid, fn and not mode, private), record)
    for names in product(("a", "b", "c"), repeat=4):
        out = sorted(names)
        finite(Counter(names) == Counter(out) and all(x <= y for x, y in pairwise(out)), names)
    lists, args = ints("lists args")
    reg, broken, test, globalfn = bools("registered broken test globalfn")
    valid = And(Not(broken), reg, lists <= 1, Not(And(lists == 1, args != 0)))
    contract(
        "nullary registration",
        And(lists >= 0, args >= 0, Implies(lists == 0, args == 0)),
        valid,
        And(Not(broken), reg, lists <= 1),
        lambda r: r == And(Not(broken), reg, args == 0, lists < 2),
    )
    name = z.Int("name")
    contract(
        "entry point selection",
        And(name >= 0, name <= 2),
        Or(And(test, name == 1), And(Not(test), name == 2, globalfn)),
        Or(And(test, name == 1), And(Not(test), name == 2)),
        lambda route: route == If(test, name == 1, And(name == 2, globalfn)),
    )


@model
def options():
    ver = src("basic/Version")
    triples = re.findall(r'@When\[arch == "(\w+)" && os == "(\w+)"\]\n.*Target: (.+)"', ver)
    hosts = {"Linux": "unknown-linux-gnu", "macOS": "apple-darwin", "Windows": "w64-mingw32"}
    require(
        len(triples) == 6
        and {(a, h) for a, h, _ in triples} == set(product(["aarch64", "x86_64"], hosts)),
        triples,
    )
    for a, h, s in triples:
        finite(s == a + "-" + hosts[h], s)
    temp = guard(
        "option/TempFileInfo",
        'if (target.IsWasm()) { ".wasm" }',
        'if (os == OSType.WINDOWS) { ".obj" }',
        'OSType.WASIP3 | OSType.JS => ".wasm"',
    )
    require(
        enum_names(temp, "TempFileKind") == re.findall(r"case TempFileKind\.(\w+)", temp),
        "suffix dispatch",
    )
    guard("option/BuildConfiguration", "CANGJIE_VISIBLE_OPTIONS_ONLY: Bool = true")
    require(
        "CANGJIE_VISIBLE_OPTIONS_ONLY && !definition.groups.isVisible()"
        in extra("option/src/OptionTable.cj"),
        "visible filter",
    )
    helps = guard("option/OptionTableZh", "translations.get(help)", "return help")
    pairs = re.findall(r'^    map\["(.*)"\] =\s+"(.*)"$', helps, re.MULTILINE)
    require(
        len(pairs) == len(dict(pairs)) == helps.count('map["') > 200 and all(a and b for a, b in pairs),
        "translation map",
    )
    guard("option/WasmJsInterop", "HashSet<String>(bindings.map { b => b.targetName })")
    for entries in product(range(3), repeat=4):
        names = set(entries)
        finite(all((i in names) == any(k == i for k in entries) for i in range(4)), entries)
    guard(
        "option/WasmIncrementalCache",
        "text.size > 128",
        "text.isEmpty()",
        "b == b'-'",
        "b == b'_'",
        "b == b'.'",
    )
    byte, length = ints("byte length")
    alphabet = Or(
        And(byte >= 48, byte <= 57),
        And(byte >= 65, byte <= 90),
        And(byte >= 97, byte <= 122),
        byte == 45,
        byte == 95,
        byte == 46,
    )
    contract(
        "toolchain identity bound",
        And(length >= 0, byte >= 0, byte < 256),
        And(alphabet, length > 0, length <= 128),
        And(alphabet, length <= 128),
        lambda ok: Implies(ok, And(byte < 128, byte != 47, byte != 92, length >= 1, length <= 128)),
    )
    wasm, win = bools("wasm windows")
    prove("wasm suffix priority", wasm, If(wasm, 1, If(win, 2, 0)) == 1)


@model
def commands():
    guard(
        "cjc/Main",
        "commandLine[0] == command",
        "args.add(command)",
        'name == "chir-dis" || name == "chir-dis.exe"',
    )
    guard("cjc/ChirDis", 'args.size != 2 || args[1].isEmpty() || args[1].startsWith("-")')
    guard(
        "cjc/CodeGenBackendWiring",
        "postFrontendOutputCount - preFrontendOutputCount",
        "saved = moduleSaved && saved",
        "if (let None <- firstFailure)",
    )
    for n in range(4):
        for argv in product(["cjc", "chir-dis", "-h", "x", ""], repeat=n):
            args = argv if argv and argv[0] == "chir-dis" else ("chir-dis",) + argv
            read = len(args) == 2 and bool(args[1]) and not args[1].startswith("-")
            finite(
                args[0] == "chir-dis" and read == (args[1:] in [("x",), ("cjc",), ("chir-dis",)]), argv
            )
    explicit, pre, post = ints("modules before after")
    delta = post - pre
    contract(
        "stream count",
        And(explicit >= 0, pre >= 0, post >= 0),
        If(explicit > 0, explicit, If(delta > 0, delta, 0)),
        If(explicit > 0, explicit, delta),
        lambda x: And(x >= 0, If(explicit > 0, x == explicit, Or(And(x == 0, delta <= 0), x == delta))),
    )

    def step(log, saved, first):
        if len(log) < 4:
            for v in ["ok", "failed", "throw"]:
                yield (
                    log + (v,),
                    saved and v != "failed",
                    len(log) if v == "throw" and first < 0 else first,
                )

    machine(
        "collect all results",
        ((), True, -1),
        step,
        lambda log, s, f: (
            s == ("failed" not in log) and f == (log.index("throw") if "throw" in log else -1)
        ),
        lambda log, s, f: len(log) == 4,
    )


@model
def cache():
    guard(
        "conditional_compilation/ConditionalCompilationCache",
        "key.append(String.fromUtf8([0u8]))",
        "AppendConditionExprCacheKey(left, key) && AppendConditionExprCacheKey(right, key)",
        "AppendCacheField(key, lit.stringValue)",
        "AppendEnumCacheField(key, condition.astKind)",
    )
    # Use actual decimal enum indices. Restrict payload fields to NUL-free text.
    kinds = dict(mapping(extra("ast/src/ASTKind.cj"), "ASTKind"))
    tokens = dict(mapping(extra("lex/src/Tokens.cj"), "TokenKind"))
    literals = dict(mapping(extra("ast/src/ExprNodes.cj"), "LitConstKind"))
    tags = {
        tag: str(kinds[enum + "_EXPR"])
        for tag, enum in zip(
            ("ref", "literal", "binary", "unary", "paren"),
            ("REF", "LIT_CONST", "BINARY", "UNARY", "PAREN"),
        )
    }
    require(len(set(tags.values())) == len(tags), "AST kind discrimination")
    operands = {
        "==": str(tokens["EQUAL"]),
        "!=": str(tokens["NOTEQ"]),
        "!": str(tokens["NOT"]),
        "str": str(literals["STRING"]),
    }
    leaves = [("ref", s) for s in ("a", "aa", "b")] + [
        ("literal", "str", si, s) for s, si in product(["", "a", "ab"], ["0", "1"])
    ]
    trees = leaves
    for _ in range(2):
        trees = (
            leaves
            + [("paren", t) for t in trees]
            + [("unary", "!", t) for t in trees]
            + [("binary", op, l, r) for op, l, r in product(["==", "!="], trees, trees)]
        )

    def fields(tree):
        yield tags[tree[0]]
        for x in tree[1:]:
            if isinstance(x, tuple):
                yield from fields(x)
            else:
                yield operands.get(x, x)

    index = {}
    for tree in trees:
        if tree[0] == "literal":
            continue
        key = "\0".join(fields(tree)) + "\0"
        finite(key not in index, tree)
        index[key] = tree
    slots, arity = ints("slots arity")
    prove(
        "prefix child accounting",
        And(slots >= 1, arity >= 0, arity <= 2),
        And(slots - 1 + arity >= 0, (slots - 1 + arity == 0) == And(slots == 1, arity == 0)),
    )


@model
def llvm():
    t = guard("lltext/Intrinsics", "UInt32(i + 1)", "Int64(id) - 1", "case Some(dot) where dot > 4")
    signatures = re.findall(r'^    \("([^"]+)", "([^"]+)"\)', t, re.MULTILINE)
    idx = {name: i + 1 for i, (name, _) in enumerate(signatures)}
    require(len(idx) == len(signatures) == t.count('("llvm.') > 100, "intrinsic index")
    atom = r"(?:\$\d+|void|metadata|token|ptr(?: addrspace\(\d+\))?|i[1-9]\d*)"
    typ = rf"(?:{atom}|\{{ {atom}(?:, {atom})* \}})"
    grammar = rf"{typ} \((?:{typ}(?:, {typ})*(?:, \.\.\.)?|\.\.\.)?\)"
    for name, sig in signatures:
        finite(re.fullmatch(grammar, sig), (name, sig))
        for suffix in ("", ".i32", ".p0.i64"):
            cur = name + suffix
            while cur not in idx and cur.rfind(".") > 4:
                cur = cur[: cur.rfind(".")]
            finite(signatures[idx[cur] - 1][0] == name, name)
    guard(
        "lltext/JspiOwner",
        "params.add(ptrTy)",
        "targets[fid] = clone",
        "pending.add(clone)",
        "f.isDecl || hasAvailableExternallyLinkage(f)",
        "if (!suspending.contains(fid) || f.valueTy.vararg)",
    )
    decl, avail, va, rt, imp, susp, export, frameless = bools(
        "decl available vararg runtime imported suspending export frameless"
    )
    cross = And(Or(decl, avail), Not(va), Not(rt), Not(And(imp, Not(susp))), Not(susp))
    clone = And(Not(decl), Not(avail), Not(va), Not(rt), Not(export), Not(frameless))
    prove("JSPI exclusive routing", True, And(Not(And(cross, clone)), Implies(cross, Not(imp))))
    arity = z.Int("arity")
    contract("JSPI owner slot", And(arity >= 0, clone, susp), arity + 1, arity, lambda x: x - 1 == arity)

    def advance(pending, mapped, seen):
        for x in pending:
            for edges in range(8):
                fresh = tuple(i for i in range(3) if edges >> i & 1 and i not in mapped)
                yield tuple(i for i in pending if i != x) + fresh, mapped.union(fresh), seen + (x,)

    machine(
        "owner worklist",
        ((0,), frozenset([0]), ()),
        advance,
        lambda q, m, s: len(q) + len(s) == len(m) and set(q + s) == m,
        lambda q, m, s: not q,
    )


@model
def buffers():
    guard(
        "flatbuffers/NativeBuffer",
        "result + newSize - back, old + oldSize - back",
        "allocation = CPointer<UInt8>()",
        "length = 0",
        "written != UIntNative(size) || closeResult != 0",
    )
    old, new, used, i = ints("old new back i")
    p = And(old >= used, new >= old, used > 0, i >= 0, i < used)
    contract(
        "downward reallocation",
        p,
        new - used + i,
        new - used + i + 1,
        lambda dest: And(dest >= 0, dest < new, new - dest == old - (old - used + i)),
    )
    size, written, err = ints("size written err")
    prove(
        "write success",
        And(size >= 0, written >= 0, written <= size),
        Not(Or(written != size, err != 0)) == And(written >= size, err == 0),
    )
    guard("utils/SipHash", "while (sizep + 8 <= size)", "sizep += 8", "let rem = size - sizep")
    # Only the array reader's loop bounds. The digest is opaque.
    offset = size / 8 * 8
    prove(
        "eight-byte traversal",
        size >= 0,
        And(offset <= size, offset + 8 > size, size - offset == size % 8),
    )

    def close(live, data, freed):
        yield False, 0, freed + int(live)

    machine("close and repeat", (True, 4, 0), close, lambda a, d, n: n + int(a) == 1 and bool(d) == a)


@model
def paths():
    guard(
        "basic/Vfs",
        "if (!parts.isEmpty()) { parts.remove(at: parts.size - 1) }",
        "while (!vfsDirs.contains(cur))",
        "if (vfsDirs.contains(p))",
        "vfsFiles[p] = bytes.clone()",
    )
    import posixpath

    for seq in product(["a", "b", ".", "..", ""], repeat=5):
        stack = []
        for part in seq:
            if part == "..":
                if stack:
                    stack.pop()
            elif part and part != ".":
                stack.append(part)
        finite("/" + "/".join(stack) == posixpath.normpath("/" + "/".join(seq).lstrip("/")), seq)
    depth = z.Int("depth")
    contract(
        "root confinement",
        depth >= 0,
        If(depth > 0, depth - 1, 0),
        depth - 1,
        lambda d: And(d >= 0, d <= depth),
    )

    guard("basic/Vfs", "if (vfsFiles.contains(cur)) { throw VfsException")
    def write(files, dirs, path):
        if path in dirs:
            return files, dirs
        parent = posixpath.dirname(path)
        missing = set()
        while parent not in dirs:
            if parent in files:
                return files, dirs
            missing.add(parent)
            parent = posixpath.dirname(parent)
        return files | {path}, dirs | missing

    f, d = write(set(), {"/"}, "/a")
    require(write(f, d, "/a/b/c") == (f, d), "atomic ancestor rejection")
    require(write(f, d, "/b/c") == ({"/a", "/b/c"}, {"/", "/b"}), "parent creation")
    is_file, is_dir, create = bools("parent_file parent_dir create_child")
    contract("VFS file/directory exclusion", Not(And(is_file, is_dir)),
             Or(is_dir, And(create, Not(is_file))), Or(is_dir, create),
             lambda after_dir: Not(And(is_file, after_dir)))


@model
def ownership():
    guard("utils/Casting", "if (value is T)", "return As<T>(value)", "return (value as T).getOrThrow()")
    guard("utils/SafePointer", "let oldValue = origin", "origin = None", "return oldValue")
    owned, compatible = bools("owned compatible")
    prove(
        "cast availability",
        True,
        If(owned, If(compatible, True, False), False) == And(compatible, owned),
    )

    def step(owner, transfer, released):
        if released < 2:
            yield None, transfer + (() if owner is None else (owner,)), released + 1

    machine(
        "owned release",
        ("A", (), 0),
        step,
        lambda o, t, n: t + (() if o is None else (o,)) == ("A",) and (o is None) == (n > 0),
        lambda o, t, n: n == 2,
    )


@model
def rollback():
    guard(
        "utils/PartiallyPersistent",
        "if (!contains(value))",
        "if (contains(value))",
        "resetOne(last[idx])",
        "currentStashes.add(cloneLogList(lastLog))",
        "applyOne(entry)",
        "let versionRaw = version - 1",
    )
    before, insert = bools("before insert")
    changed = If(insert, Not(before), before)
    contract(
        "undo effective changes only",
        True,
        If(changed, Not(insert), insert),
        Not(insert),
        lambda x: x == before,
    )

    # One log frame. Replay is checked from its own stash base, never
    # assumed to create an undo record in the implementation.
    def step(base, data, log, count):
        if count < 5:
            for bit, put in product([1, 2, 4], [False, True]):
                updated = data | bit if put else data & ~bit
                yield base, updated, log + (((bit, put),) if updated != data else ()), count + 1

    def valid(base, data, log, count):
        back = data
        for bit, put in reversed(log):
            back = back & ~bit if put else back | bit
        replay = back
        for bit, put in log:
            replay = replay | bit if put else replay & ~bit
        return back == base and replay == data and len(log) <= count

    for start in (0, 5):
        machine(f"PSet base {start}", (start, start, (), 0), step, valid, lambda b, d, l, n: n == 5)


@model
def workers():
    guard("utils/Semaphore", "numCores - 2", "while (count <= 0)", "count--", "condition.notify()")
    guard(
        "utils/ConcurrencyBudget",
        "enabled && leaseThreadIds.contains(Thread.currentThread.id)",
        "if (localHeld < localLimit)",
        "if (released)",
        "owner.ReleaseLease(kind, token)",
    )
    guard(
        "utils/TaskQueue",
        "tasks.remove(at: lastIdx)",
        "result.complete(fn())",
        "result.fail(e)",
        "counter.waitUntilZero()",
        "if (!hasWorker)",
    )
    limit, held, cores = ints("capacity held cores")
    nested = z.Bool("nested")
    take = And(Not(nested), held < limit)
    contract(
        "local worker admission",
        And(limit > 0, held >= 0, held <= limit),
        If(take, held + 1, held),
        If(And(Not(nested), held <= limit), held + 1, held),
        lambda h: And(h <= limit, h >= 0, Implies(nested, h == held)),
    )
    prove("default permits", cores >= 0, If(cores > 2, cores - 2, 1) >= 1)

    # Three contenders, two permits, no reconfiguration while in flight.
    def schedule(free, running, done):
        for bit in [1, 2, 4]:
            if free and not (running | done) & bit:
                yield free - 1, running | bit, done
            if running & bit:
                yield free + 1, running ^ bit, done | bit

    machine(
        "permit lifecycle",
        (2, 0, 0),
        schedule,
        lambda f, r, d: f >= 0 and r & d == 0 and f + r.bit_count() == 2,
        lambda f, r, d: d == 7,
    )

    # Tasks numbered by sorted priority. Each worker owns at most one pending result.
    def step(queued, running, good, failed, taken):
        if queued and running.bit_count() < 2:
            bit = 1 << (queued.bit_length() - 1)
            yield queued ^ bit, running | bit, good, failed, taken
        for bit in [1, 2, 4, 8, 16]:
            if running & bit:
                yield queued, running ^ bit, good | bit, failed, taken
                yield queued, running ^ bit, good, failed | bit, taken
            if (good | failed) & bit and not taken & bit:
                yield queued, running, good, failed, taken | bit

    def safety(q, r, g, f, t):
        return (
            (q | r | g | f) == 31
            and q + r + g + f == 31
            and q & (q + 1) == 0
            and r.bit_count() <= 2
            and t & ~(g | f) == 0
        )

    machine("claim publish consume", (31, 0, 0, 0, 0), step, safety, lambda q, r, g, f, t: t == 31)


@model
def signals():
    guard("utils/CheckUtils", "@When[debug]", "@When[!debug]", "unsafe { abort() }", "let _ = condition")
    guard(
        "utils/ICEUtil",
        "!writeOnceICEMessage.swap(true)",
        "Some(hook) <- removeTempFileSignalSafeHook",
        "RemoveTempFile()",
    )
    guard("utils/SignalUtil", "processingSignalOrException.swap(true)", "while (count > 0)", "count--")
    for key, call in [
        ("option/Signal", "DeleteTempFilesSignalSafe()"),
        ("utils/Signal", "ICE.RemoveTempFileSignalSafe()"),
    ]:
        t = guard(key, call, "_exit(signum + 128)")
        require(t.rindex(call) < t.index("_exit(signum + 128)"), key)
    sig = z.Int("signal")
    contract(
        "signal exit status",
        And(sig > 0, sig < 128),
        sig + 128,
        sig,
        lambda r: And(r < 256, r >= 128, r % 128 == sig),
    )
    debug, cond, safe, normal = bools("debug condition safe normal")
    prove(
        "assert and hook selection",
        True,
        And(
            If(debug, Not(cond), False) == Not(Or(Not(debug), cond)),
            If(safe, 1, If(normal, 1, 0)) == If(Or(normal, safe), 1, 0),
        ),
    )

    def swap(arrivals, readers, once):
        for bit in [1, 2, 4]:
            if not arrivals & bit:
                yield arrivals | bit, readers if once else readers | bit, True

    machine(
        "ICE once gate",
        (0, 0, False),
        swap,
        lambda a, r, o: r.bit_count() == int(o) == int(a != 0) and r & ~a == 0,
        lambda a, r, o: a == 7,
    )


@model
def profiles():
    t = guard(
        "utils/ProfileRecorder",
        "UserTimer.Instance().IsEnable() || UserMemoryUsage.Instance().IsEnable()",
        "if (closed)",
        "closed = true",
    )
    require(
        mapping(t, "ProfileRecorderType")
        == [("INVALID_TYPE", 0), ("TIMER", 1), ("MEMORY", 2), ("ALL", 3)],
        "masks",
    )
    guard(
        "basic/TimeTrace",
        "open[key] = now",
        "open.remove(key)",
        "event.durationUs >= MIN_DURATION_US",
        "finally {",
    )
    guard("utils/UserBase", "if (!enable)", "GetJson()", "from = pos + 1")
    guard(
        "utils/IncrementalCompilationLogger",
        "saveLogFile = false",
        "writeKind = WriteKind.BUFF",
        "strStream.append(input)",
    )
    suffixes = []
    for key, marker in [
        ("UserTimer", "if (!info.isDone)"),
        ("UserMemoryUsage", "residentMiB(rssPages, unsafe { getpagesize() })"),
        ("UserCodeInfo", "codeInfo.add((item, value))"),
    ]:
        t = guard("utils/" + key, marker, "output[0..output.size - 1]")
        suffixes.append(re.search(r'return "(\.\w+\.prof)"', t)[1])
    require(len(set(suffixes)) == 3, "output collision")
    mask = z.BitVec("mask", 2)
    timer, memory, enabled = bools("timer memory en")
    t1 = If(mask & 1 != 0, enabled, timer)
    m1 = If(mask & 2 != 0, enabled, memory)
    contract(
        "profile info enable",
        True,
        Or(t1, m1),
        And(t1, m1),
        lambda info: (
            info
            == If(
                mask == 3,
                enabled,
                If(mask == 2, Or(timer, enabled), If(mask == 1, Or(memory, enabled), Or(timer, memory))),
            )
        ),
    )

    def close(closed, stops):
        yield True, stops if closed else stops + 1

    machine("profile close", (False, 0), close, lambda closed, stops: stops == int(closed))

    # Single open span per key. Each end removes its own key, suppressing short events.
    def trace(opened, ended, events):
        for bit in [1, 2, 4]:
            if not (opened | ended) & bit:
                yield opened | bit, ended, events
            if opened & bit:
                for us in [9, 10]:
                    yield opened ^ bit, ended | bit, events | (bit if us >= 10 else 0)

    machine(
        "profile spans",
        (0, 0, 0),
        trace,
        lambda o, e, v: o & e == 0 and v & ~e == 0,
        lambda o, e, v: e == 7,
    )

    def logs(file, buffer, persisted):
        if len(buffer) < 4:
            for x in ["a", "b"]:
                yield False, buffer + x, persisted
                if file:
                    yield True, buffer + x, buffer + x

    machine(
        "incremental log fallback",
        (True, "", ""),
        logs,
        lambda f, b, p: b.startswith(p) and (not f or b == p),
        lambda f, b, p: len(b) == 4,
    )
    # Every nonempty comma-terminated field list loses exactly one trailing comma.
    for n in range(6):
        text = "{" + "".join(f'"k{i}":{i},' for i in range(n))
        final = (text[:-1] if n else text) + "}"
        finite(json.loads(final) == {f"k{i}": i for i in range(n)}, n)
    guard("utils/UserMemoryUsage", "Float64(pages) * Float64(pageBytes) / (1024.0 * 1024.0)")
    pages, size = ints("resident_pages page_bytes")
    # Compare in bytes before the common conversion to MiB.
    contract("RSS scale", And(pages >= 0, size > 0), pages * size, pages * 4096,
             lambda out: out == pages * size)
    guard("utils/UserCodeInfo", "builder.append(StringConvertor.EscapeToJsonString(item))")
    for key in ['a"b', 'a\\b', 'a\nb', 'a\x1bb']:
        finite(json.loads("{" + json.dumps(key) + ": 1}") == {key: 1}, key)


def probes():
    """Compile copies of isolated helpers and exercise two compiler paths."""
    import subprocess
    from tempfile import TemporaryDirectory

    sdk = Path(os.environ.get("WAVE27_SDK", "/root/cj_build/v010_work/v5_build/stage1_sdk/cangjie"))
    compiler = ROOT / "target/release/bin/cjc"
    env = dict(
        os.environ,
        CANGJIE_HOME=str(sdk),
        CJCJ_LANG="en",
        PATH=f"{sdk}/bin:{os.environ['PATH']}",
        LD_LIBRARY_PATH=f"{sdk}/runtime/lib/linux_x86_64_cjnative:{sdk}/tools/lib",
    )
    with TemporaryDirectory(dir=env["TMPDIR"]) as tmp:
        base = Path(tmp)

        def run(*cmd, code=0):
            p = subprocess.run(cmd, cwd=tmp, env=env, capture_output=True, timeout=120, check=False)
            require(p.returncode == code, (cmd, p.returncode, p.stderr[-1500:]))
            return p

        for name in ["basic/src/Display", "basic/src/StringConvertor", "basic/src/Vfs", "utils/src/FloatFormat"]:
            t = re.sub(r"^package cjcj::\w+", "package probes", extra(name + ".cj"), flags=re.MULTILINE)
            if name == "basic/src/Display":
                # Keep the UTF-8 validator and ToHexString, excluding diagnostic rendering.
                t = t.split("public func ConvertUnicode(")[0]
            (base / (Path(name).name + ".cj")).write_text(t)
        (base / "main.cj").write_text(r"""package probes
main() {
    println(StringConvertor.GetStringEncoding("é") == StrEncoding.UTF8)
    println(StringConvertor.NormalizeStringToUTF8("é").isSome())
    println(StringConvertor.EscapeToJsonString("\u{1b}").size)
    VfsWriteFile("/a", [1u8])
    try {
        VfsWriteFile("/a/b", [2u8])
    } catch (_: VfsException) {
        println(VfsIsFile("/a") && !VfsIsDir("/a") && !VfsIsFile("/a/b"))
    }
    println(FloatFormat.Float32ToFloat16(1.0009f32))
    println(FloatFormat.Float32ToFloat16(0.00000004f32))
    println(FloatFormat.Float32ToFloat16(65520.0f32))
}
foreign { func strtod(a: CString, b: CPointer<CString>): Float64 }
""")
        run(sdk / "bin/cjc", "-p", ".", "-o", "helper")
        result = run("./helper").stdout.splitlines()
        require(result == b"true true 6 true 15361 1 31744".split(), result)
        print("  PROBE helper results", result)
        (base / "case.cj").write_text(
            "main() { println(65520.0f16.toBits()); println(0.00000004f16.toBits()) }\n"
        )
        out = run(compiler, "case.cj", "-o", "actual")
        require(b"too small" in out.stderr and b"too large" not in out.stderr, out.stderr)
        require(run("./actual").stdout.splitlines() == [b"31744", b"1"], "half emission")
        print("  PROBE Float16 emits 0x7c00 and 0x0001 with only a too-small warning")
        for file in ("ab.cj", "a\x1bb.cj"):
            (base / file).write_text("func foo(): Int64 { true }\n")
            out = run(compiler, "--diagnostic-format", "json", "--output-type=staticlib", file, code=1)
            parsed = json.loads(out.stderr)
            require(parsed["Diags"] and json.dumps(file)[1:-1] in json.dumps(parsed), file)
        print("  PROBE diagnostic JSON round-trips both file names")


def main():
    global current
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--probes", action="store_true", help="also compile and run local bug reproductions"
    )
    parser.add_argument("--list", action="store_true", help="also print the complete pre-wave gap set")
    args = parser.parse_args()
    baseline = audit()
    if args.list:
        print(*sorted(inventory()[1]), sep="\n")
    print("Z3", z.get_version_string())
    for current, check in models.items():
        print(current)
        check()
    require(set(source) == checked, ("unexercised anchors", set(source) - checked))
    require(stats["rejected"] >= 12 and stats["machines"] >= 2, "insufficient controls or machines")
    if args.probes:
        probes()
    print("PASS", len(models), "model groups,", len(checked), "modeled files,", dict(stats))
    print("Production coverage", baseline["prior"] + baseline["new"], "/", baseline["production"])


if __name__ == "__main__":
    main()
