"""SAT replays on production paths. Never counted as theorems or mutants."""

import sys

sys.dont_write_bytecode = True
from engine import *
from binary import BIN, EXP
from lowering import CH
from browser import BR, LAY
from driver import imports, ADAPTER
from ffi import FF
from plugin import PL, HOST


def replay(verbose=False):
    results = {}

    def case(name, *conditions, **outputs):
        solver = Solver()
        solver.set(timeout=5000)
        solver.add(*conditions)
        require(solver.check() == sat, name)
        model = solver.model()
        results[name] = {k: str(model.eval(v, model_completion=True)) for k, v in outputs.items()}
        if verbose:
            print(name, "SAT", results[name])

    # Each model is a query for the supplied witness class on the unmutated path.
    k, n, m = Ints("kind n m")
    b = body(EXP, "VerifyWasmJsHostImports").need('moduleName == "wasi_snapshot_preview1"')
    case("D1", k == 2, Not(Or(*[k == i for i in imports()])), kind=k)
    b = body(EXP, "VerifyWasmFunctionExports").need(
        "kinds.add(entry.name, entry.kind)", "if (kind != WASM_EXPORT_KIND_FUNC)"
    )
    require("SignatureOf" not in b and "entry.index" not in b, b)
    case("D2", k == 0, n == 1, m == 0, n != m, kind=k, expected=n, actual=m)
    b = body(EXP, "ParseWasmExports").need("exports.add(WasmExportEntry(name, kind, UInt32(idx)))")
    require("contains(name)" not in b and "names.add(" not in b, b)
    row0, row1 = Ints("row0 row1")
    distinct = If(row0 == row1, 1, 2)
    case("D3", n == 2, row0 == ord("f"), row1 == ord("f"), n > distinct, rows=n, distinct_names=distinct)
    bin_source = source(path(BIN))
    base, pages = numbers(
        bin_source, r"nextDataOffset: UInt32 = (\d+)u32.*?initialPages: UInt32 = (\d+)u32"
    )
    body(BIN, "WasmModuleBuilder.finish").need("memSec.u32(initialPages)", "s.i32(Int32(seg.offset))")
    body(CH, "internStringData").need("mod.addData(bytes, align: 1u32)")
    case("W1", n > 0, base + n > pages * 65536, base + n - 1 <= pages * 65536, bytes=n, end=base + n)
    b = body(BIN, "WasmModuleBuilder.addData").need(
        "mask = align - 1u32", "(nextDataOffset + mask) & (!mask)"
    )
    align = BitVec("align", 32)
    off = (base + align - 1) & ~(align - 1)
    case("W2", align == 3, URem(off, align) != 0, alignment=align, offset=off)
    case("W3", n == 2**32 - base, base + n >= 2**32, length=n, next_offset=base + n)
    body(BIN, "WasmModuleBuilder.addImportFunc").need("UInt32(imports.size)", "imports.add")
    body(BIN, "WasmModuleBuilder.addFunc").need("UInt32(imports.size + funcs.size)")
    case("W4", n == 0, m == 0, n + m == n, defined=n + m, late_import=n)
    b = body(BR, "browserCompileImpl").need(
        "lastWasmArtifact = Array<UInt8>()",
        "lastLlArtifact = Array<UInt8>()",
        "lastLlArtifact = irBytesList[0]",
        "lastWasmArtifact = emitRes.wasmBytes",
    )
    require("synchronized(" not in b and "busy" not in b, b)
    a0, b0, b1, a1 = Ints("reset_fast reset_llvm publish_llvm publish_fast")
    # Fast outer invocation and nested LLVM success. No clearing between commits.
    case(
        "B1",
        a0 == 0,
        a0 < b0,
        b0 < b1,
        b1 < a1,
        a1 <= 3,
        If(b1 > a0, 1, 0) + If(a1 > b0, 1, 0) > 1,
        fast_reset=a0,
        llvm_reset=b0,
        llvm_commit=b1,
        fast_commit=a1,
    )
    b = body(BR, "parseCompileRequest").need(
        "if (c.peek() != b'{') { return req }", "req.parseError = c.error"
    )
    case("B2a", n == ord("["), n != ord("{"), m == 1, m > 0, first=n, old_work_files=m)
    require(b.endswith("req.parseError = c.error return req }"), b)
    case("B2b", n == len("{}!"), m == len("{}"), m < n, consumed=m, length=n)
    body(BR, "JsonCursor.skipValue").need("if (readWord().isEmpty())")
    body(BR, "JsonCursor.readString").need("out.add(b) continue")
    case(
        "B2c",
        n == len("bad"),
        n > 0,
        m == 1,
        m < 32,
        m != 34,
        m != 92,
        unrecognized_word_bytes=n,
        raw_control=m,
    )
    body(BR, "JsonCursor.skipValue").need("while (more) { skipValue()")
    # The array branch descends once per opening bracket, with no depth test.
    depth = Int("depth")
    skip = body(BR, "JsonCursor.skipValue")
    step = skip.split("if (ch == b'[')")[1].count("skipValue()")
    case("B2d", n == 10000, depth == n * step, depth > 9999, nested_array_calls=depth)
    b = body(BR, "collectBrowserSources").need(
        "VfsWriteFile(absPath", "srcPaths.add(absPath)", "scanJsExports(content"
    )
    # /work/a.cj and /work/./a.cj normalize to the same sequence.
    body("basic/src/Vfs", "VfsNormalize").need('seg == "."', "continue")
    first, second = Ints("path1 path2")
    files = If(first == second, 1, 2)
    case("B3", n == 2, first == second, n > files, paths=n, files=files)
    b = body(BR, "browserCompileImpl").need(
        "let _ = invocation.ParseArgs(argv)", "let options = invocation.globalOptions", "instance.Compile("
    )
    body("frontend/src/CompilerInvocation", "ParseArgs", 14).need(
        "return false", "globalOptions = frontendOptions"
    )
    gate = "if (!invocation.ParseArgs" in b
    reached = If(Or(n != 0, not gate), 1, 0)
    case("B4", n == 0, n < reached, parse_success=n, compile_reached=reached)
    b = body(BR, "jsonEscape")
    (cut,) = numbers(b, r"UInt32\(r\) < (0x\w{2})u32")
    case("B5", n == 1, m == 32, n != m, If(n < cut, 32, n) == m, control=n, space=m)
    browser = body(BR, "browserCompileImpl").need(
        "for (idx in 0..modules.size)", "VfsRemovePath(llPath)", "lastLlArtifact = irBytesList[0]"
    )
    published = If(n > 0, browser.count("lastLlArtifact = irBytesList["), 0)
    case("B6", n == 2, published < n, modules=n, retrievable=published)
    case("B6b", n == 0, published == 0, modules=n, retrievable=published)
    body(BR, "parseCompileRequest").need("req.entry = c.readString()")
    require("req.entry" not in body(BR, "browserCompileImpl"), "entry now used")
    uses_entry = browser.count("req.entry")
    case(
        "B7", n == 1, m == 2, n != m, n * uses_entry == m * uses_entry, first_entry_id=n, second_entry_id=m
    )
    case("B8", n == 1, m == 1, If(n >= m, n - m, 0) == 0, initial_work_depth=n, parent_segments=m)
    b = body(LAY, "AlignTo")
    (bias,) = numbers(b, r"value \+ align - (\d+)")
    case("L1", n == 2**64 - 1, m == 1, n + m >= 2**64, n + m - bias < 2**64, value=n, alignment=m)
    case("L1b", n == 1, m == 0, m <= 0, value=n, divisor=m)
    b = body(LAY, "SizeBits").need("AllocSize(ty.elem.getOrThrow()) * ty.count * 8")
    case("L2", n == 2**61, n * 8 >= 2**64, count=n, bits=n * 8)
    body(LAY, "ElementAt").need("var found = 0", "return found")
    case("L3", n == 0, m == 0, m >= n, fields=n, index=m)
    b = body(PL + "Runtime", "PluginRuntime.dispatch").need(
        'let stage = str(req, "stage")', "plugin.registerGenerators(gen)"
    )
    require("abiVersion" not in b, b)
    case("P1", n == 2, n != 1, Or(n == 1, "abiVersion" not in b), request_abi=n)
    b = body(HOST, "ProtocolPlugin.describe").need('v2 = d.field("protocol")?.numberValue() == Some(2i64)')
    abi, priority = Ints("abi priority")
    case(
        "P2",
        n == 3,
        m == 1,
        n != 2,
        n != 1,
        abi == 1,
        m > 0,
        m <= 15,
        priority == 0,
        priority >= -(2**31),
        priority < 2**31,
        protocol=n,
        stages=m,
    )
    b = body(PL + "Runtime", "writeField")
    width, shift = numbers(b, r"Array<UInt8>\((\d+).*?i \* (\d+)")
    case("P3", n == 2**32, n % (1 << (width * shift)) != n, payload=n, header=n % (1 << (width * shift)))
    body(FF + "Utils", "GetParamTys").need("if (let Some(ty) <- param.GetTy()) { paramTys.add(ty) }")
    typed = Bools("param0 param1")
    accepted = sum(If(t, 1, 0) for t in typed)
    case("J1", typed[0], Not(typed[1]), accepted < len(typed), declared=IntVal(len(typed)), typed=accepted)
    mangler = body(FF + "ObjC/TypeMapper", "MangleTypedefName")
    first, replacement, second, sub = grab(
        mangler, r'replace\("([^"]+)", "([^"]+)"\).replace\("([^"]+)", "([^"]+)"'
    )

    def mangle(s):
        return Replace(Replace(s, first, replacement), second, sub)

    a, c = Strings("a c")
    case("O1", a == "a_b", c == "a.1b", a != c, mangle(a) == mangle(c), left=a, right=c, result=mangle(a))
    adapter = source(path(ADAPTER))
    require(
        "return present ? lift(arg," in adapter and "v == null ? 0 : 1" in adapter,
        "option representation changed",
    )
    body(FF + "WasmJS/ManagedValues", "copiedValue").need("|| copiedValue(inner)")
    outer, inner = Bools("some inner_present")
    lifted_null = Or(Not(outer), Not(inner))
    case(
        "F1",
        outer,
        Not(inner),
        Not(lifted_null) != outer,
        outer=outer,
        inner=inner,
        relowered=Not(lifted_null),
    )
    body(FF + "WasmJS/ManagedValues", "buildDescriptorWrite").need(
        '"isNull"', 'CreateReturnExpr(CreateRefExpr("p"))'
    )
    (span,) = numbers(adapter, r"const d = region\(v >>> 0,(\d+)\), present")
    case("F2", n == 0, n >= 0, n + span <= 65536, m == 0, m <= 1, pointer=n, presence=m)
    require("const values = raw.map((v,i) => lift(f.args[i],v))" in adapter, "import marshaling changed")
    case("F3", n == 1, m == 0, n > m, declared=n, raw=m)
    return results


if __name__ == "__main__":
    replay(True)
