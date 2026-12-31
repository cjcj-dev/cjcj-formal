"""Source conformance checks and focused, non-blocking counterexamples.

The paths are relative to the selected checkout. Static replays describe
the direct builder and scanner, without pretending to run the CJ frontend.
"""

import json
import re
import subprocess
from itertools import product
from pathlib import Path

from runtime_probe import assert_equal, leb, run

HERE = Path(__file__).resolve().parent


def sources(root):
    schema = json.loads((HERE / "anchors.json").read_text())
    assert_equal((schema["repo"], schema["suite"]), ("cjcj", "tla/spec_cjcj_wasm_js_codegen"))
    files, paths = {}, {}
    for item in schema["anchors"]:
        assert_equal((item["repo"], item["model"]), ("cjcj", "SpecWasmJsCodegen"))
        path = item["file"]
        key = Path(path).stem
        code = (root / path).read_text(encoding="utf8")
        for sym in item["symbols"]:
            if not re.search(r"\b(?:class|struct|func|let|const)\s+" + re.escape(sym) + r"\b", code):
                raise ValueError(f"missing declaration {path} {sym}")
        for pattern in item["patterns"]:
            if not re.search(pattern, code, re.MULTILINE):
                raise ValueError(f"anchor drift {path} {pattern}")
        files[key], paths[key] = code, path
    if (root / ".git").exists():
        rev = subprocess.check_output(
            ["git", "--no-optional-locks", "-C", str(root), "rev-parse", "HEAD"], text=True
        ).strip()
        print(f"[HEAD] {rev}" + ("" if rev.startswith("a406e35d") else " (different revision)"))
    print(f"[ANCHORS] {len(paths)} files and all declarations and patterns verified")
    return files, paths


def part(code, begin, end):
    i = code.index(begin)
    return code[i : code.index(end, i + len(begin))]


def check_types(files):
    chir = files["ChirToWasm"]
    kinds = dict(re.findall(r"case TypeKind\.(TYPE_\w+) => (\d+)", files["Enums"]))
    decode = part(chir, "func wireTypeKind(", "func typeKind(")
    rows = re.findall(r"case (\d+)u8 => TypeKind\.(TYPE_\w+)", decode)
    assert_equal({name: num for num, name in rows}, {name: n for name, n in kinds.items() if n != "0"})
    assert_equal(len(rows), 31)

    def cases(begin, end):
        text = part(chir, "func " + begin + "(", "func " + end + "(")
        arms = {}
        for keys, rhs in re.findall(r"case (.*?) => (\w+(?:\.\w+)?)", text):
            for key in keys.split(" | "):
                arms[key.removeprefix("TypeKind.TYPE_")] = rhs.removeprefix("f.")
        return arms

    wasm = cases("wasmValType", "wasmSignatureOf")
    loads = cases("emitLoadScalar", "emitStoreScalar")
    stores = cases("emitStoreScalar", "emitExpr")

    def lookup(table, key):
        return table.get(key, table["_"])

    # Half precision is stored as binary16 bits and lives in an f32 local.
    arm = lambda text: re.search(r"case TypeKind.TYPE_FLOAT16 =>\s+(.*?)\s+case ", text, re.S)[1].split()
    assert_equal(arm(part(chir, "func emitLoadScalar(", "func emitStoreScalar(")),
                 ["f.i32Load16U(offset:", "offset)", "unpackHalf(f)"])
    assert_equal(arm(part(chir, "func emitStoreScalar(", "func emitExpr(")),
                 ["f.op(0xBBu8)", "packHalf(f)", "f.i32Store16(offset:", "offset)"])
    for num, name in rows:
        key = name[5:]
        if key == "FLOAT16":
            assert_equal(lookup(wasm, key), "WASM_F32")
            continue
        t = {4: "i64", 9: "i64", 11: "f32", 12: "f32", 13: "f64"}.get(int(num), "i32")
        assert_equal(lookup(wasm, key), "WASM_" + t.upper())
        byte = key in ("INT8", "UINT8", "BOOLEAN")
        half = key in ("INT16", "UINT16")
        width = "8" if byte else "16" if half else ""
        signed = ("S" if key.startswith("INT") else "U") if width else ""
        assert_equal(lookup(loads, key), t + "Load" + width + signed)
        assert_equal(lookup(stores, key), t + "Store" + width)
    print("[TYPES] 31 CHIR wire kinds, value types, typed scalar loads and stores")


def check_abi(files):
    p3 = files["WasmP3Component"]
    rows = re.findall(
        r'case "(\w+)" => \(0x(\w+), "(.)"\)', part(p3, "func WitScalar(", "func IsWitWord(")
    )
    assert_equal([n for n, _, _ in rows], "bool s8 u8 s16 u16 s32 u32 s64 u64 f32 f64 char".split())
    assert_equal([int(code, 16) for _, code, _ in rows], list(range(127, 115, -1)))
    assert_equal("".join(t for _, _, t in rows), "iiiiiiillfdi")
    core = dict(
        re.findall(r"case r'(.)' => 0x(\w+)", part(p3, "func CoreValueCode(", "class CoreSurface"))
    )
    assert_equal(core, dict(zip("ilfd", ["7f", "7e", "7d", "7c"])))
    for key in ["P3_ASYNC_FUNCS", "P3_SOCKETS_FUNCS"]:
        group = part(p3, "let " + key + ":", "\n]")
        entries = re.findall(r'\("([^"]+)", "([^"]*)", "([^"]*)"\)', group)
        if not entries or len(entries) != len(set(n for n, _, _ in entries)):
            raise ValueError(f"empty or duplicate {key}")
        for name, args, res in entries:
            if len(res) > 1 or set(args + res) - set(core):
                raise ValueError(f"unexpected trampoline type {name}")
    # Compare nonnegative signed indices with an independent decoder.
    shift = int(re.search(r"rest >>= (\d+)", part(p3, "func WriteSleb33(", "class WasmReader"))[1])
    for i in (0, 1, 63, 64, 127, 128, 8191, 8192, 2**28 - 1, 2**31, 2**32 - 1):
        x = i
        out = bytearray()
        while x >= 64:
            out.append((x & 127) | 128)
            x >>= shift
        out.append(x)
        assert_equal(bytes(out), leb(i, True))
        assert_equal(sum((b & 127) << (7 * j) for j, b in enumerate(out)), i)
    frontend = files["WasmPluginHost"]
    sizes = dict(re.findall(r"const (MAX_\w+) = (\d+)", frontend))
    assert_equal((int(sizes["MAX_JSON"]), int(sizes["MAX_CHIR"])), (2**24, 2**28))
    headers = re.findall(r"header\[4\.\.8\] (?:==|!=) \[(.*?)\]", frontend)
    assert_equal(
        [int.from_bytes(bytes(map(int, re.findall(r"(\d+)u8", v))), "little") for v in headers],
        [1, 65549],
    )
    # Independent arity computation by deleting hidden slots in reverse order.
    for n, slot, owner in product(range(18), range(2), range(2)):
        params = list(range(n))
        managed = ["sret"] * slot + params + ["fiber"] * owner
        inner = managed[slot:]
        public = inner[: len(inner) - owner]
        assert_equal(public, params)
        if owner:
            assert_equal(inner[(n + slot) - slot], "fiber")
    print(
        "[ABI] component EH flags, WIT scalar table, trampolines, s33, WASI headers and lengths, JSPI slots"
    )


def scan(tokens):
    """Replay the anchored token loop on lexer tokens, including opaque literals."""
    stream = iter(t for t in tokens if t not in ("NL", "COMMENT"))
    pending = False
    out = {}
    for token in stream:
        if token in ("@", "@!"):
            pending = next(stream, None) == "JSExport" or pending
        elif token == "[":
            depth = 1
            for arg in stream:
                depth += int(arg == "[") - int(arg == "]")
                if not depth:
                    break
        elif token == "func" and pending:
            name = next(stream, "")
            if re.fullmatch(r"`\w+`|\w+", name):
                name = name.strip("`")
                out[name] = name
            pending = False
        elif token not in ("public", "static", "const"):
            pending = False
    return out


def audit(root, mode="auto"):
    from native_checks import run_native

    files, paths = sources(root)
    check_types(files)
    check_abi(files)
    chir, bin_, browser, p3 = [
        files[k] for k in ("ChirToWasm", "WasmBinary", "BrowserCompiler", "WasmP3Component")
    ]
    probe = run(bin_, files["WasmRuntimeHelpers"])
    dynamic = run_native(root, files, mode)
    found = []

    def finding(kind, key, marker, msg, after="", test=None):
        evidence = "static"
        if test and dynamic is not None:
            if not dynamic.get(test, False):
                return
            evidence = "native"
        code = files[key]
        pos = code.index(marker, code.index(after))
        line = code.count("\n", 0, pos) + 1
        entry = f"[FIND-{kind}] {paths[key]}:{line} ({evidence}) {msg}"
        print(entry)
        found.append(entry)

    # The source and the binary control differ only by a drop for each Unit.
    wrap = part(chir, "let (wrapIdx, wf)", "let mrow = types.ReadFunction(mid)")
    void = part(chir, "func isVoidType(", "func isAggregateValueType(")
    if (
        "TYPE_UNIT" not in void
        and "TYPE_VOID" in void
        and wrap.count("wf.call(wInit)") == 2
        and "wf.drop(" not in wrap
        and "wf.localSet(" not in wrap
    ):
        finding(
            "UNSOUND",
            "ChirToWasm",
            "wf.call(wInit)",
            "main with a defined Unit initializer retains i32 below its i64 result. V8 rejects one or two init calls and accepts both with drop.",
            test="init",
        )
    if (
        bin_.count("initialPages") == 2
        and ".initialPages" not in chir + files["WasmRuntimeHelpers"]
        and "dataSegments.add(WasmDataSegment(off, bytes))" in bin_
    ):
        finding(
            "UNSOUND",
            "WasmBinary",
            "memSec.u32(initialPages)",
            f"Active data [{probe['start']}, {probe['start'] + probe['len']}) exceeds {probe['lo']} pages by one byte. V8 fails instantiation and succeeds with one extra page.",
            test="data",
        )

    term = part(chir, "case ExprKind.TRY_APPLY |", "case _ =>")
    if (
        "nonTryEquivalent(kind)" in term
        and "body.Operand(eid, firstSucc)" in term
        and term.count("firstSucc") == 1
        and "f.call(rt.fnPanicDivByZero)" in chir
        and "f.unreachable()" in files["WasmRuntimeHelpers"].split("func emitPanicWithMsg(")[1]
    ):
        finding(
            "UNSOUND",
            "ChirToWasm",
            "let nonTry = nonTryEquivalent(kind)",
            "TRY_DIV(1,0,ok,catch) emits a panic/trap. Only ok is wired, so the catch block is lost.",
            test="div",
        )
    raising = part(chir, "case ExprKind.RAISE_EXCEPTION =>", "case ExprKind.TRY_APPLY |")
    if (
        "f.call(rt.fnPanicDefault)" in raising
        and "f.unreachable()" in raising
        and "Operand(" not in raising
    ):
        finding(
            "UNSOUND",
            "ChirToWasm",
            "f.call(rt.fnPanicDefault)",
            "RAISE_EXCEPTION(value, handler) discards both the exception and the explicit handler and always panics.",
            "case ExprKind.RAISE_EXCEPTION =>",
        )
    abs_arm = part(chir, "case IntrinsicKind.ABS =>", "case IntrinsicKind.SQRT =>")
    if (
        "emitVal(a)" in abs_arm
        and "setRes()" in abs_arm
        and re.findall(r"f.op\((.*?)\)", abs_arm) == ["0x99u8", "0x8Bu8"]
        and abs_arm.count("wty == WASM_F") == 2
        and "else {" not in abs_arm
    ):
        finding(
            "UNSOUND",
            "ChirToWasm",
            "emitVal(a)",
            "ABS(Int32(-7)) reaches setRes unchanged as -7. LLVM integer abs returns 7.",
            "case IntrinsicKind.ABS =>",
            test="abs",
        )
    intrinsic = chir.split("func emitIntrinsic(")[1]
    if (
        "IntrinsicKind.FABS" not in intrinsic
        and "unsupported CHIR intrinsic" in intrinsic
        and "0x8Bu8" in abs_arm
    ):
        finding(
            "FP",
            "ChirToWasm",
            "unsupported CHIR intrinsic",
            "FABS(Float32(-1)) is rejected. The available f32.abs opcode is dispatched under integer ABS.",
            test="fabs",
        )
    expr = part(chir, "func emitExpr(", "func emitFinishSmallInt(")
    for name in re.findall(r"case ExprKind.TRY_\w+ => ExprKind\.(\w+)", chir):
        if not re.search(r"\bExprKind\." + name + r"\b", expr) and "unsupported CHIR expression" in expr:
            finding(
                "FP",
                "ChirToWasm",
                "case ExprKind.TRY_" + name + " =>",
                f"TRY_{name} maps to {name}, which has no emitExpr case even on its normal path.",
                test="exp" if name == "EXP" else None,
            )

    scan_body = part(browser, "func scanJsExports(", "func generateStandaloneGlue(")
    attr = ["@", "JSExport"]
    assert_equal(
        scan(
            attr
            + ["NL", "@!", "APILevel", "[", "[", "1", "]", "]", "public", "COMMENT", "func", "`match`"]
        ),
        {"match": "match"},
    )
    for tail in [[";", "func", "other"], ["main", "func", "other"], ["[", "func", "other"]]:
        assert_equal(scan(attr + tail), {})
    if "out[name] = name" in scan_body and 'token.Value() == "JSExport"' in scan_body:
        alias = scan(attr + ["[", "name", ":", '"read"', "]", "public", "func", "readValue"])
        if alias.get("readValue") != "read":
            finding(
                "UNSOUND",
                "BrowserCompiler",
                "out[name] = name",
                'Standalone @JSExport[name: "read"] func readValue exports readValue instead of read.',
                test="alias",
            )
        if scan(attr + ["[", "ignore", ":", "true", "]", "public", "func", "helper"]):
            finding(
                "UNSOUND",
                "BrowserCompiler",
                "out[name] = name",
                "An exported class member marked @JSExport[ignore: true] still enters the standalone export map.",
                test="ignore",
            )
    fallback = part(browser, 'for (p in VfsList("/work"))', 'return makeErrorJson("E_NO_INPUT"')
    if (
        "srcPaths.add(p)" in fallback
        and browser.count("scanJsExports(") == 2
        and "scanJsExports(" not in fallback
    ):
        finding(
            "FP",
            "BrowserCompiler",
            "srcPaths.add(p)",
            "With only /work/lib.cj in the VFS and no request files, standalone compilation adds the path but never scans its @JSExport functions.",
        )
    if (
        "if (exportedNames.contains(name)) { return }" in bin_
        and chir.index("mod.addExport(exportAs") < chir.index('mod.addExport("memory"')
        and 'exportedList.add("memory")' in chir
    ):
        finding(
            "UNSOUND",
            "WasmBinary",
            "if (exportedNames.contains(name))",
            "An exportMap entry naming a function memory wins before the mandatory memory export. Metadata lists both but the binary omits linear memory.",
            test="collision",
        )
    if "return { ...inst.exports, memory, instance: inst, dispose() {} };" in browser:
        finding(
            "UNSOUND",
            "BrowserCompiler",
            "return { ...inst.exports",
            "Standalone glue overwrites the user function named instance after spreading the Wasm exports.",
            test="glue",
        )

    # A component can have a main core instance and export a type at index
    # zero under the run interface name. LoadIndex checks that type space,
    # while ExportRun requires an instance carrying run.
    load = part(p3, "private func LoadExport(", "private func One(")
    if (
        "hasRun = true" in load
        and "P3_INSTANCE" not in load
        and "if (hasRun) { return }" in p3
        and "let run = component.HasExport(P3_RUN_INTERFACE)" in p3
    ):
        finding(
            "UNSOUND",
            "WasmP3Component",
            "hasRun = true",
            "The built-in command check counts a type export named wasi:cli/run@0.3.0 as the run instance. ExportRun then skips generation.",
            "private func LoadExport(",
            test="command",
        )
    return found
