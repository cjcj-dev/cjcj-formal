"""Source bindings, finite serialization oracles and source-specific witnesses."""
from itertools import product
import re
import struct

from model import IDENT, decode, escape, quote, require, unquote


STAGES = """LOAD_PLUGINS PARSE CONDITION_COMPILE IMPORT_PACKAGE MACRO_EXPAND AST_DIFF SEMA
DESUGAR_AFTER_SEMA GENERIC_INSTANTIATION OVERFLOW_STRATEGY MANGLING SAVE_CJO CHIR CODEGEN SAVE_RESULTS""".split()
METHODS = """PerformPluginLoad PerformParse PerformConditionCompile PerformImportPackage PerformMacroExpand
PerformIncrementalScopeAnalysis PerformSema PerformDesugarAfterSema PerformGenericInstantiation
PerformOverflowStrategy PerformMangling PerformCjoSaving PerformCHIRCompilation PerformCodeGen PerformResultsSaving""".split()


def body(code, name):
    """Select a multiline declaration ending at the same indentation."""
    m = re.search(rf"^( *)[^\n/]*?\bfunc {name}\(.*?^\1\}}", code, re.M | re.S)
    require(m, f"missing function body {name}")
    return m[0]


def ordered(code, *parts):
    start = 0
    for part in parts:
        pos = code.find(part, start)
        require(pos >= 0, f"{code.splitlines()[0]}: missing/out of order {part!r}")
        start = pos + len(part)


def pipeline(files):
    code = files["CompileStages"][1]
    indexes = re.findall(r'case CompileStage\.(\w+) => (\d+)', code)
    expected = STAGES + ["COMPILE_STAGE_NUMBER"]
    require(sorted(indexes) == sorted((k, str(i)) for i, k in enumerate(expected)), indexes)
    actual = re.search(r'let pipeline = \[([^\]]+)\]', code)
    require(actual, "missing pipeline")
    names = re.findall(r'CompileStage\.(\w+)', actual[1])
    require(names == STAGES, names)
    dispatch = re.findall(r'case CompileStage\.(\w+) => stages\.(\w+)\(\)', code)
    require(sorted(dispatch) == sorted(zip(STAGES, METHODS)), dispatch)
    ci = files["CompilerInstance"][1]
    tool = files["FrontendTool"][1]
    default = files["DefaultCompilerInstance"][1]
    incremental = files["IncrementalCompilerInstance"][1]
    for method in METHODS[:11] + [METHODS[12]]:
        require(f"core.{method}()" in body(default, method), method)
    for method in ("PerformSema", "PerformCHIRCompilation", "PerformCjoSaving"):
        ordered(body(incremental, method), "kind == IncreKind.NO_CHANGE || kind == IncreKind.EMPTY_PKG",
                "return true", f"super.{method}()")
    ordered(body(ci, "PerformMacroExpand"), "MacroExpand() && plugins.parse(this)", "if (ret)",
            "ReindexSourcePackagesAfterMacroExpand", "return ret")
    ordered(body(ci, "PerformSema"), ".Sema()", "ret && RunRealSema() && plugins.sema(this)", "return ret && realSemaOk")
    ordered(body(ci, "RunRealSema"), "TypeCheckForPackages", "return diag.GetErrorCount() == 0")
    ordered(body(ci, "PerformCHIRCompilation"), "GetBuildOrders()", "ret = ret && GenerateCHIRForPkg(pkg)",
            "ret = ret && GenerateCHIRForPkg(pkg)", "EmitCategoryDiagnostics", "return ret")
    ordered(body(files["CodeGenBridge"][1], "RunLoweredArenaPipeline"),
            "PerformPlugin(lowered) ?? return None", "outputMode == OutputMode.CHIR", "return Some(arena)",
            "passes.Canonicalize", "CandidateEmitCHIRPhase.RAW", "return Some(arena)", "passes.Run(",
            "?? return None", "PLUGIN_STAGE_CHIR_POST_OPT", "return Some(optimized)")
    ordered(body(tool, "CompileInputs"), "HandleEmptyInputFileSituation(instance)",
            "outputMode == OutputMode.CJO", "return false", "return instance.CompileCjoInterface()",
            "ProcessObjectOnlyFrontendInputs", "PerformDumpAction(",
            "CompileStage.CHIR", "!isEmitCHIR", "instance.PerformCodeGen()", "if (!isEmitCHIR && res)",
            "instance.PerformResultsSaving()", "return res")
    ordered(body(tool, "ExecuteCompile"), "!opts.enableOptRemarks", "OptRemarks.Enable(", "CompileInputs(instance)",
            "OptRemarks.Flush()", "OptRemarks.Reset()")
    ordered(body(tool, "PerformDumpAction"), "DumpAction.DUMP_SYMBOLS", "CompileStage.SEMA",
            "DumpAction.TYPE_CHECK", "CompileStage.CHIR", "DumpAction.DUMP_DEP_PKG", "CompileStage.IMPORT_PACKAGE")
    for name, cache in (("ExecuteFrontendWithResult", "UpdateAndWriteCachedInfoToDisk"),
                        ("ExecuteFrontendByDriver", "StageCachedInfoToDisk")):
        ordered(body(tool, name), "if (ExecuteCompile(instance))", "instance.close()", cache)
    print("[PASS] 15 stage indices and dispatch targets, tool stops, hook order and cache gates")
    return tuple(int(dict(indexes)[k]) for k in names)


def byte_checks(p):
    esc = body(p, "Escape")
    test = r"""b < 32 || b > 126 || b == b'"' || b == b'\\'"""
    require(esc.count(test) == 2, "clean scan and escaping branch diverged")
    ordered(esc, test, "clean = false", "if (clean)", "return String.fromUtf8(bytes)", test,
            r'sb.append("\\")', "AppendHex(sb, UInt64(b), 2)", "sb.append(Rune(UInt32(b)))")
    ordered(body(p, "QuoteName"), "name.size > 0 && !(name[0] >= b'0' && name[0] <= b'9')",
            "(b >= b'a' && b <= b'z') || (b >= b'A' && b <= b'Z') || (b >= b'0' && b <= b'9')",
            "b == b'-'", "b == b'$' || b == b'.' || b == b'_'", "if (!ok)", "plain = false",
            r'if (plain) { name } else { "\"" + Escape(name.toArray()) + "\"" }')
    for n in (0, 1, 2):
        for word in product(range(256), repeat=n):
            raw = bytes(word)
            wire, name = escape(raw), quote(raw)
            require(decode(wire) == raw and unquote(name) == raw, (raw, wire, name))
            require((name == raw) == bool(IDENT.fullmatch(raw)), (raw, name))
    for raw in (bytes(range(256)), '仓颉 λ'.encode(), b'\\00\\FF"\n\x00', b'1alpha', b'_0.$-'):
        require(decode(escape(raw)) == raw and unquote(quote(raw)) == raw, raw)
    print("[PASS] 65,793 byte strings of length 0..2, full alphabet and UTF-8 fixtures")


def memory_checks(p):
    modref = re.findall(r'"(\w+)"', body(p, "ModRef"))
    mem = body(p, "MemoryText")
    names = re.findall(r'"(\w+)"', mem)
    require(modref == ["none", "read", "write", "readwrite"], modref)
    require(names == ["argmem", "inaccessiblemem", "errnomem"], names)
    ordered(mem, "(value >> 6) & 3", "ModRef(other)", "i in 0..3", "UInt64(i * 2)) & 3",
            "if (bits != other)", "names[i]", "ModRef(bits)")
    for value in range(256):
        base = modref[value >> 6]
        tokens = [base]
        for i, loc in enumerate(names):
            access = modref[(value >> (2*i)) & 3]
            if access != base:
                tokens.append(loc + ": " + access)
        wire = "memory(" + ", ".join(tokens) + ")"
        fields = wire[7:-1].split(", ")
        parsed = dict(field.split(": ") for field in fields[1:])
        restored = sum(modref.index(parsed.get(loc, fields[0])) * 4**i
                       for i, loc in enumerate(names + ["other"]))
        require(restored == value, (wire, value))


def constants(p):
    val = body(p, "V")
    ordered(val, "v.ty.bits == 1", 'if (v.intBits == 0) { "false" } else { "true" }',
            "v.ty.bits > 64 && !v.negWide", "v.intBits.toString()", "LLContext.Signed(v).toString()",
            'case 12 => "null"', 'case 16 => "none"', 'case _ => "zeroinitializer"',
            r'case CStr => "c\"" + Escape(v.bytes) + "\""', "case CAgg", "case CExpr")
    ordered(body(p, "FpText"), 'sb.append("0xH")', "Float16(value).toBits()), 4",
            'sb.append("0x")', "value.toBits(), 16")
    for width in (1, 2, 8, 16, 31, 32, 63, 64, 65, 128):
        for raw, signed in product((0, 1, 127, 128, (1 << 63)-1, 1 << 63, (1 << 64)-1), (False, True)):
            mask = (1 << width) - 1
            bits = raw & mask
            top = 1 << (min(64, width)-1)
            if width == 1:
                text = "true" if bits else "false"
            elif width > 64 and not (signed and raw >> 63):
                text = str(bits)
            else:
                text = str((bits ^ top) - top)
            parsed = int(text == "true") if width == 1 else int(text)
            oracle = int.from_bytes(raw.to_bytes(8, "big"), "big", signed=signed)
            require(parsed & mask == oracle & mask, (width, signed, raw, text))


def printer(files):
    p = files["Printer"][1]
    byte_checks(p)
    constants(p)
    memory_checks(p)
    linkage = {int(i): v for i, v in re.findall(r'case (\d+) => "([^"]*)"', body(p, "Linkage"))}
    expected = {0: "", 1: "available_externally ", 2: "linkonce ", 3: "linkonce_odr ",
                5: "weak ", 6: "weak_odr ", 7: "appending ", 8: "internal ", 9: "private ",
                12: "extern_weak ", 14: "common "}
    require(linkage == expected, linkage)
    ordered(body(p, "GVar"), 'g.isDecl && g.linkage == 0) { "external " }', 'Linkage(g.linkage)',
            'Visibility(g)', 'Unnamed(g)', 'T(g.valueTy)')
    ordered(body(p, "Function"), 'Linkage(f.linkage) + Visibility(f)', 'if (f.cc != 0)',
            '"cc " + f.cc.toString() + " "', "f.attrs.At(0)", "T(f.valueTy.elem.getOrThrow())", "V(f)",
            "f.attrs.At(UInt32(i + 1))", 'f.valueTy.vararg', 'f.attrs.At(0xFFFFFFFF)')
    ordered(body(p, "CallText"), 'if (i.cc != 0)', '"cc " + i.cc.toString() + " "', 'i.attrs.At(0)',
            'if (fnTy.vararg) { T(fnTy) }', 'V(i.callee)', 'i.attrs.At(UInt32(n + 1))',
            'i.attrs.At(0xFFFFFFFF)', 'i.Op(i.ops.size - 3)', 'i.Op(i.ops.size - 2)')
    ordered(body(p, "Attr"), 'Escape(a.key.toArray())', 'Escape(a.strValue.toArray())', 'a.typeValue',
            '"align "', '"alignstack"', '"dereferenceable"', '"memory" => MemoryText', '"captures(none)"')
    ordered(body(p, "M"), r'case 0 => return "!\"" + Escape(m.str.toArray()) + "\""',
            'case 2 => return TV', 'DIExpression', 'm.slot < 0', 'mdQueue.add(m)')
    ordered(body(p, "MDBody"), "m.isDistinct", 'sb.append("!{")', 'Some(op) => M(op)', 'None => "null"')
    # Parse the printed tokens back using an independent header grammar.
    pattern = re.compile(rb'(?:(\w+) )?(?:cc (\d+) )?zeroext i8 @("[^"]+"|[-A-Za-z0-9$._]+)\(ptr align 8\) nounwind')
    for k, cc, name in product(linkage, [0, 8, 9, 42, 1023], [b'foo', b'1', b'a"\n']):
        header = (linkage[k] + (f"cc {cc} " if cc else "") + "zeroext i8 @").encode()
        match = pattern.fullmatch(header + quote(name) + b"(ptr align 8) nounwind")
        require(match and (match[1] or b'') == expected[k].strip().encode()
                and int(match[2] or 0) == cc and unquote(match[3]) == name, (k, cc, name))
    print("[PASS] linkage, cc and attribute placement, 256 memory masks, constants and metadata")


def findings(files):
    """Report deviations separately from proof failures. Resolve lines in the selected checkout."""
    count = 0

    def at(key, needle, within=None):
        path, code = files[key]
        region = body(code, within) if within else code
        require(region.count(needle) == 1, f"{path}: ambiguous or missing site {needle}")
        offset = code.index(region) + region.index(needle)
        return f"{path}:{1 + code.count(chr(10), 0, offset)}"

    def report(where, text):
        nonlocal count
        count += 1
        print(f"[FIND] {where} {text}")

    tool = files["FrontendTool"][1]
    ci = files["CompilerInstance"][1]
    run = body(files["CompileStages"][1], "RunPipeline")
    strategy = files["CompileStrategy"][1]
    parse = body(ci, "PerformParse")
    if ("GetErrorCount" not in run + parse and "return ret" in parse
            and "ci.diag.EmitCategoryGroup()\n        return ret" in strategy
            and "return (pkg, success)" in strategy):
        conflict = re.search(r"module_read_file_conflicted,\s*DEFAULT_POSITION, arguments: \[filePath\]\)\s*continue", strategy)
        if conflict:
            report(at("CompileStrategy", conflict[0]),
                   "Duplicate file ID diagnoses a conflict but leaves success true. A PARSE-only request can succeed "
                   f"with errors at {at('CompileStages', 'return success', 'RunPipeline')}. Later sema can reject them.")
        cached = re.search(r"module_read_file_conflicted,\s*DEFAULT_POSITION, arguments: \[path\]\)\s*\}\s*s.fileIds.add\(fileID\)\s*fileInfoQueue.add", strategy)
        if cached:
            report(at("CompileStrategy", cached[0]),
                   "A conflicting cached file ID is also diagnosed without setting success=false. "
                   "This branch still enqueues the duplicate for parsing.")
    macro = body(strategy, "MacroExpand")
    if ("GetErrorCount" not in run and "beforeErrCnt == ci.diag.GetErrorCount()" in macro
            and "beforeErrCnt == basicDiag.GetErrorCount()" in body(strategy, "ConditionCompile")):
        report(at("CompileStages", "if (!PerformStage", "RunPipeline"),
               "The return-only gate can continue with a prior error. With count 1 before and after, conditional "
               f"compilation and macro expansion both pass their delta checks at "
               f"{at('CompileStrategy', 'return beforeErrCnt', 'ConditionCompile')} and "
               f"{at('CompileStrategy', 'return beforeErrCnt', 'MacroExpand')}.")
    tokens = body(ci, "DumpTokens")
    if "return instance.DumpTokens()" in tool and "GetErrorCount" not in tokens and "return ret" in tokens:
        report(at("FrontendTool", "return instance.DumpTokens()"),
               f"DUMP_TOKENS bypasses the diagnostic check. A readable file with a lexer error can return true "
               f"at {at('CompilerInstance', 'return ret', 'DumpTokens')}.")
    execute = body(tool, "ExecuteCompile")
    save = "res = instance.PerformResultsSaving() && res"
    inc = body(files["IncrementalCompilerInstance"][1], "PerformResultsSaving")
    if save in execute and "if (!isEmitCHIR) {\n        " + save in execute and "WriteBufferToASTFile" in inc:
        report(at("FrontendTool", save),
               "Native codegen=false still invokes result saving. Incremental compilation can write a CJO signature "
               f"at {at('IncrementalCompilerInstance', 'ret = ret && FileUtil.WriteBufferToASTFile', 'PerformResultsSaving')}. "
               "The final return remains false.")

    p, ctx, model = (files[key][1] for key in ("Printer", "Context", "Model"))
    anon = body(p, "NameAnonymousGlobals")
    auto = re.search(r'g.name = "([^"]+)" \+ unnamed.toString\(\)', anon)
    if auto and "symtab" not in anon and "var unnamed = 0" in anon:
        explicit = auto[1] + '0'
        report(at("Printer", auto[0]),
               f"Adding an unnamed global beside @{explicit} produces two identical names. Direct assignment "
               "also bypasses the module symbol table.")
    for func, site in [("GVar", "body.append(V(g)"), ("Function", 'body.append(" " + Linkage')]:
        if "var dllStorage" in model and "dllStorage" not in p:
            report(at("Printer", site, func),
                   f"{func} emits identical text for dllStorage=0 and 1, dropping the import storage class.")
    attr = body(p, "Attr")
    if ("allocsize" in files["Handles"][1] and "allocsize" not in attr and "case _ => a.key" in attr
            and "a.intValue = value" in ctx):
        report(at("Printer", "case _ => a.key", "Attr"),
               "EnumAttr accepts allocsize, but distinct argument indices both serialize as bare allocsize.")
    inst = body(p, "InstText")
    for op, token in ((56, "cmpxchg"), (57, "atomicrmw")):
        branch = inst.split(f"case {op} =>")[1].split("case ")[0]
        if not any(flag in branch for flag in ("volatile", "Scope(", "singleThread", "+ vol")):
            report(at("Printer", f'"{token} "', "InstText"),
                   f"{token} loses volatile and singleThread. Toggling either LLInst flag leaves the output unchanged.")
    if 'for ((name, _) in mod.comdats)' in p and ' = comdat any' in p:
        report(at("Printer", ' = comdat any'),
               "COMDAT selection values in LLModule.comdats are ignored. Entries with 0 and 1 both emit any.")
    if 'body.append("!" + n.name + " = !{")' in p:
        report(at("Printer", 'body.append("!" + n.name'),
               'NamedMD("a b") emits the unescaped name !a b, splitting the metadata identifier.')
    if 'sep + "!" + LLNames.Name(kind)' in p:
        report(at("Printer", 'sep + "!" + LLNames.Name(kind)'),
               'An attachment kind "a b" also emits !a b without escaping the space.')
    node = body(ctx, "NodeOf")
    if "if (m.kind == 2)" in node and "else { m }" in node and "return v.md.getOrThrow()" in ctx:
        report(at("Context", "return if (m.kind == 2)"),
               'NodeOf(MDValue(MDString("x"))) returns a bare !"x" where an attachment requires a node.')
    printing = body(p, "Run")
    if "finally" not in printing and "m.slot = -1" in printing and "if (m.slot < 0)" in p:
        # A first global enqueues !0, then another throws on unsupported linkage.
        # Repair the linkage and retry with a fresh printer over the same module.
        slots = {}

        def attempt(fail):
            queue = []
            if slots.get("node", -1) < 0:
                slots["node"] = len(queue)
                queue.append("node")
            ref = slots["node"]
            if fail:
                return None
            definitions = set(range(len(queue)))
            for node in queue:
                slots[node] = -1
            return ref in definitions

        require(attempt(True) is None and not attempt(False), "expected dangling slot on retry")
        report(at("Printer", "m.slot = -1", "Run"),
               "An exception after assigning !0 skips slot reset. Retrying after fixing an unsupported linkage "
               "reuses !0 without enqueuing its definition.")
    replace = body(ctx, "ReplaceAll")
    if "valueMDs.remove(from.handle)" in replace and "valueMDs[" not in replace:
        refs = {"a": ["a"]}
        original = refs["a"]
        for old, new in [("a", "b"), ("b", "c")]:
            if old in refs:
                refs.pop(old)[0] = new
        require(original[0] == "b", "metadata chain")
        report(at("Context", "valueMDs.remove(from.handle)"),
               "ReplaceAll(a,b) then ReplaceAll(b,c) leaves ValueMD(a) pointing to b. The map lost the new owner.")
    if "Float64(v.intBits)" in body(ctx, "FoldCast") and "Float64(Float32(value))" in ctx:
        # A binary32 ULP at 2^60 is 2^37. One above the midpoint is lost in binary64.
        base, step = 1 << 60, 1 << 37
        n = base + step//2 + 1
        via_double = int(struct.unpack(">f", struct.pack(">f", float(n)))[0])
        nearest = min((base, base + step), key=lambda x: abs(n-x))
        require(via_double != nearest, "double-rounding witness")
        report(at("Context", "Float64(v.intBits)", "FoldCast"),
               f"Folding i64 {n} to float via Float64 gives {via_double}, nearest binary32 is {nearest}.")
    return count
