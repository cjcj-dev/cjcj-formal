// Compiled together with the selected source declarations in a scratch directory.
import std.collection.*
import std.fs.*
import cjcj::chir.*
import cjcj::utils.OverflowStrategy
import cjcj::basic.{DiagnosticEngine as LexerDiagnostics, SourceManager}
import cjcj::lex.{Lexer, TokenKind, TokenKindIndex, TokenView}

func emitFixture(which: String): Unit {
    let types = ChirTypeArena()
    let pkg = ChirArenaPackage(types, name: "probe")
    let names = HashMap<String, String>()
    func declare(name: String, ty: ChirTypeId): FuncId {
        var row = FuncSlot()
        row.name = types.strings.Intern(name)
        row.sourceName = row.name
        row.signature = types.GetFuncTy([], ty)
        row.defined = true
        types.AddFunction(row)
    }
    if (which == "init") {
        let id = declare("initialize", types.GetUnitTy())
        let body = ChirFuncArena(types, functionId: id)
        let group = body.CreateGroup()
        let entry = body.CreateBlock(group)
        body.SetRootGroup(group)
        body.SetGroupEntry(group, entry)
        body.SetGroupParameters(group, [])
        body.AppendExpr(entry, ExprKind.EXIT, [])
        body.Freeze(verify: true)
        pkg.AddFunctionBody(id, body)
        types.SetPackageInitFuncIds(id, ARENA_INVALID_ID)
    }
    let ty = if (which == "fabs") { types.GetFloat32Ty() } else { types.GetInt32Ty() }
    let id = declare(if (which == "init" || which == "plain") { "user.main" } else { "probe" }, ty)
    let body = ChirFuncArena(types, functionId: id)
    let group = body.CreateGroup()
    let entry = body.CreateBlock(group)
    body.SetRootGroup(group)
    body.SetGroupEntry(group, entry)
    let ret = body.CreateValue(ARENA_LOCAL, ty)
    body.SetGroupParameters(group, [], returnValue: ret)
    func lit(n: Int64): ValId {
        body.CreateValue(ARENA_LITERAL, ty, meta: types.InternIntConstant(ty, n))
    }
    if (which == "div" || which == "exp") {
        let ok = body.CreateBlock(group)
        let handler = body.CreateBlock(group)
        let op = if (which == "div") { ExprKind.TRY_DIV } else { ExprKind.TRY_EXP }
        body.AppendExpr(entry, op, [lit(1), lit(0), body.ReadBlock(ok).value, body.ReadBlock(handler).value],
            result: ret, payload: [3u64])
        body.AppendExpr(ok, ExprKind.EXIT, [])
        body.AppendExpr(handler, ExprKind.EXIT, [])
    } else {
        if (which == "abs" || which == "fabs") {
            let kind = if (which == "abs") { IntrinsicKind.ABS } else { IntrinsicKind.FABS }
            let arg = if (which == "abs") { lit(-7) } else {
                body.CreateValue(ARENA_LITERAL, ty, meta: types.InternFloatConstant(ty, -1.0))
            }
            body.AppendExpr(entry, ExprKind.INTRINSIC, [arg], result: ret,
                payload: [0u64, UInt64(ArenaIntrinsicOrdinal(kind))])
        } else {
            body.AppendExpr(entry, ExprKind.CONSTANT, [lit(7)], result: ret)
        }
        body.AppendExpr(entry, ExprKind.EXIT, [])
    }
    body.Freeze(verify: true)
    pkg.AddFunctionBody(id, body)
    names["probe"] = if (which == "collision") { "memory" } else if (which == "glue") { "instance" } else { "probe" }
    let result = EmitChirPackageToWasm(pkg, options: WasmEmitOptions(exportMap: names))
    if (result.ok) {
        File.writeTo(which + ".wasm", result.wasmBytes)
    } else {
        println(which + " " + String.join(result.diagnostics, delimiter: ", "))
    }
}

func checkWit(): Unit {
    let scalars = ["bool", "s8", "u8", "s16", "u16", "s32", "u32", "s64", "u64", "f32", "f64", "char"]
    let codes = ["i", "i", "i", "i", "i", "i", "i", "l", "l", "f", "d", "i"]
    for (i in 0..scalars.size) {
        let wit = scalars[i]
        let code = codes[i]
        let world = WitWorldParser("world w { export f: async func(a: " + wit + ") -> " + wit + "; }").Exports("w")
        for (actual in ["i", "l", "f", "d"]) {
            let core = CoreSurface()
            core.types.add(actual + ">" + code)
            core.functions.add(0)
            core.exports["f"] = (0, 0)
            var accepted = true
            try { CheckP3Exports(core, world) } catch (_: WasmP3Error) { accepted = false }
            if (accepted != (actual == code)) { throw Exception("WIT scalar mismatch") }
        }
    }
}

main() {
    checkWit()
    for (which in ["plain", "init", "abs", "fabs", "collision", "div", "exp", "glue"]) { emitFixture(which) }
    File.writeTo("glue.mjs", generateStandaloneGlue(["instance", "memory"]).toArray())
    for (n in [0i64, 1, 255, 256, 65535, 65536, MAX_JSON, MAX_CHIR]) {
        let bytes = PluginLength(n)
        for (i in 0..4) {
            if (Int64(bytes[i]) != ((n >> (8 * i)) & 255)) { throw Exception("frame byte") }
        }
        if (n < 256) {
            let input = bytes.concat(Array<UInt8>(n, repeat: 0))
            if (LengthAt(input, 0, MAX_JSON) != n) { throw Exception("length") }
        }
    }
    for (n in [0i64, 63, 64, 127, 128, 8191, 8192, 4294967295]) {
        let bytes = WriteSleb33(WasmWriter(), n).ToArray()
        if (WasmReader(bytes).SignedS33() != n) { throw Exception("s33 roundtrip") }
    }
    let names = HashMap<String, String>()
    scanJsExports("@JSExport @!APILevel[1] public func `match`() {}\n" +
        "@JSExport[name: \"read\"] public func readValue() {}\n" +
        "@JSExport public class C { @JSExport[ignore: true] public func helper() {} }\n" +
        "// @JSExport func hidden() {}", names)
    for (key in ["match", "readValue", "helper", "hidden"]) { println(key + "=" + (names.get(key) ?? "-")) }

    scanJsExports("@JSExport @!APILevel[[1]] public /* a /* b */ */ func nested() {}\n" +
        "@JSExport ; func stale() {}\n@JSExport[1", names)
    if (!names.contains("nested") || names.contains("stale")) { throw Exception("scanner control") }

    let mod = WasmModuleBuilder()
    let rt = WasmRuntime(mod)
    mod.addExport("fnRuneToStr", WASM_EXPORT_FUNC, rt.fnRuneToStr)
    mod.addExport("fnAlloc", WASM_EXPORT_FUNC, rt.fnAlloc)
    mod.addExport("fnRawArrayNew", WASM_EXPORT_FUNC, rt.fnRawArrayNew)
    mod.addExport("heap", WASM_EXPORT_GLOBAL, rt.gHeapPtr)
    mod.addExport("memory", WASM_EXPORT_MEMORY, 0u32)
    rt.finalizeHeapBase()
    File.writeTo("native.wasm", mod.finish())
    let _ = mod.addData(Array<UInt8>(1047459, repeat: 0), align: 1u32)
    rt.finalizeHeapBase()
    File.writeTo("oversize.wasm", mod.finish())
    let base = WasmWriter().Bytes(COMPONENT_HEADER).Section(1, WasmWriter().Bytes(CORE_HEADER))
        .Section(2, WasmWriter().Bytes([1,0,0,0])).Section(7, WasmWriter().Bytes([1,0x6a,0,0]))
        .Section(11, WasmWriter().Unsigned(1).ExternName(P3_RUN_INTERFACE).Bytes([3,0,0])).ToArray()
    try {
        ValidateWasiP3Component(base)
        println("type accepted")
    } catch (_: WasmP3Error) { println("type rejected") }
}
