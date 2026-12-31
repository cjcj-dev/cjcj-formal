from engine import *
from driver import host_map

BR = "browser/src/BrowserCompiler"
VFS = "basic/src/Vfs"
LAY = "lltext/src/Layout"


def browser():
    v = body(VFS, "VfsNormalize")
    skip, parent, step = grab(
        v, r'seg.isEmpty\(\) \|\| seg == "(.*?)".*?seg == "(.*?)".*?parts.size - (\d+)'
    )
    v.need(
        'raw.split("/")',
        "if (!parts.isEmpty())",
        "parts.remove",
        "continue",
        "parts.add(seg)",
        'return "/"',
    )
    # Stack depth induction with four token classes.
    d, token = Ints("depth segment")

    def transition(depth, t, m=False):
        return If(
            Or(t == 0, t == ["", ".", "..", "name"].index(skip)),
            depth,
            If(
                t == ["", ".", "..", "name"].index(parent),
                If(Or(m, depth > 0), depth - int(step), depth),
                depth + 1,
            ),
        )

    prove(
        v,
        "vfs_root_clamp",
        "one segment stays above root and can push at most once",
        "pop an empty stack",
        lambda m: Or(transition(d, token, m) < 0, transition(d, token, m) > d + 1),
        d >= 0,
        token >= 0,
        token <= 3,
    )
    prove(
        v,
        "vfs_reduce",
        "ordinary segment followed by parent cancels at every depth",
        "push parent as ordinary name",
        lambda m: transition(transition(d, 3), 3 if m else 2) != d,
        d >= 0,
    )
    # A bounded nonempty stack model includes segment identity. Canonical
    # output is absolute, so reprocessing starts with an empty stack.
    segments = [Int(f"part{i}") for i in range(4)]
    v.need('sb.append("/")', "sb.append(p)")

    def normalize(parts, mutate=False):
        depth = IntVal(0)
        stack = K(IntSort(), IntVal(0))
        for seg in parts:
            push = seg >= 3
            stack = If(push, Store(stack, depth, seg), stack)
            depth = transition(depth, If(And(seg == 1, mutate), 3, seg))
            if mutate:
                stack = If(seg == 1, Store(stack, depth - 1, seg), stack)
        return [If(i < depth, Select(stack, i), 0) for i in range(len(parts))]

    def unstable(m):
        once = normalize(segments, m)
        twice = normalize(once, m)
        return Or(*[Or(x != y, x == 1, x == 2) for x, y in zip(once, twice)])

    prove(
        v,
        "vfs_canonical_form",
        "four segments produce an absolute path fixed by normalization",
        "treat dot as ordinary",
        unstable,
        *[x >= 0 for x in segments],
    )
    b = body(VFS, "VfsList")
    lead = grab(b, r'else \{ p \+ "([^"]+)" \}')
    b.need("k == p || k.startsWith(lead)")
    first = BitVec("next_byte", 8)
    prove(
        b,
        "vfs_prefix",
        "non-root prefix on a longer matching key must end at slash boundary",
        "use raw textual prefix",
        lambda m: Or(m, first == ord(lead)) != (first == 47),
    )
    b = body(VFS, "VfsRemovePath")
    root = grab(b, r'\|\| p == "(.*?)"\) \{ return false')
    b.need("k.startsWith(prefix)", "k == p || k.startsWith(prefix)")
    rootpath, exists = Bools("root exists")
    prove(
        b,
        "vfs_remove_root",
        "root survives every directory removal",
        "drop root exception",
        lambda m: And(rootpath, exists, Not(And(root == "/", rootpath, not m))),
    )
    b = body(BR, "collectBrowserSources")
    prefix = grab(b, r'else \{ VfsNormalize\("([^"]+)" \+ rawPath')
    absPath = Bool("absolute")
    prove(
        b,
        "source_base",
        "relative source starts at work depth, absolute starts at root",
        "prefix absolute paths too",
        lambda m: (
            transition(If(And(absPath, not m), 0, len(prefix.strip("/").split("/"))), token)
            != transition(If(absPath, 0, 1), token)
        ),
        token >= 0,
        token <= 3,
    )
    b.need(
        "if (!files.isEmpty())",
        'VfsList("/work")',
        "VfsRemovePath(p)",
        "VfsWriteFile(absPath",
        "if (srcPaths.isEmpty())",
        "VfsReadFile(p)",
    )
    suffix = re.findall(r'p.endsWith\("(\.\w+)"\)', b.split("VfsRemovePath")[0])
    incoming = Bool("incoming")
    prove(
        b,
        "source_cleanup",
        "replacement clears work source and IR only, empty request preserves both",
        "omit .ll cleanup",
        lambda m: (
            And(
                incoming,
                Or(*[token == [".cj", ".ll", ".txt"].index(t) for t in suffix[: 1 if m else None]]),
            )
            != And(incoming, token < 2)
        ),
        token >= 0,
        token < 3,
    )
    b = body(BR, "browserCompileImpl")
    before = b.split("let req =")[0]
    writes = re.findall(r'last(\w+)Artifact = (?:Array<UInt8>\(\)|"")', before)
    old = BitVec("prior_artifacts", 3)

    def clear(m):
        state = old
        for key in writes[int(m) :]:
            state = state & ~(1 << ["Wasm", "Mjs", "Ll"].index(key))
        return state

    prove(
        b,
        "session_reset",
        "every early parse failure observes three empty artifacts",
        "skip first reset",
        lambda m: clear(m) != 0,
    )
    b.need(
        'if (req.backend == "llvm")',
        "lastLlArtifact = irBytesList[0]",
        "return buildLlResultJson(true",
        "lastWasmArtifact = emitRes.wasmBytes",
        "return buildResultJson(true",
    )
    # Two serial calls. Bits denote nonempty data, not mandatory artifacts.
    llvm, hasIR = Bools("llvm hasIR")
    prove(
        b,
        "session_backend",
        "old opposite-backend output never survives a serial success",
        "keep old Wasm slot",
        lambda m: (
            (clear(m) | If(llvm, If(hasIR, BitVecVal(6, 3), 2), 3)) & If(llvm, BitVecVal(1, 3), 4) != 0
        ),
    )
    cleanup = grab(b, r"\} finally \{ (instance.DestroyASTResources.*?) \} \}")
    names = re.findall(r"(\w+\.\w+)\(\)", cleanup)
    dirty = BitVec("dirty", 4)

    def cleaned(m):
        state = dirty
        for item in names[: len(names) - int(m)]:
            state &= ~(
                1
                << [
                    "instance.DestroyASTResources",
                    "OverrideFunctionResolver.ClearCache",
                    "OptRemarks.Reset",
                    "TimeTrace.Reset",
                ].index(item)
            )
        return state

    prove(
        b,
        "session_finally",
        "return or throw inside compile try clears all four resources if cleanup succeeds",
        "omit last cleanup",
        lambda m: cleaned(m) != 0,
    )
    b = body(BR, "browserTakeArtifactImpl")
    bindings = dict(re.findall(r'name == "(\w+)"\) \{ return last(\w+)Artifact', b))
    table(
        b,
        "artifact_select",
        "distinct successful artifact selectors cannot alias",
        bindings,
        {"wasm": "Wasm", "mjs": "Mjs", "ll": "Ll"},
        True,
    )
    b = body(BR, "generateStandaloneGlue")
    args = {k: "i" * len(a.split(",")) + ">" for k, a in re.findall(r"(print|panic)\(([^)]*)\) \{", b)}
    table(
        b,
        "glue_host_arity",
        "standalone host formal arities agree with verified imports",
        args,
        {k: host_map()[k] for k in ("print", "panic")},
    )
    b = body(BR, "buildWasmJsLdArgs")
    js, rec = Bools("option feature")
    guard(
        b,
        "browser_jspi",
        "stack-switching roots follow either option or linked record",
        r"if \((options.wasmStackSwitching.*?)\) \{ args.add",
        {"options.wasmStackSwitching": js, 'record.features.contains("stack-switching")': rec},
        Or(rec, js),
        ("||", "&&"),
    )
    b = body(BR, "JsonCursor.readUnicodeEscape")
    hi, low = BitVecs("high low", 32)
    base, h, k, l = numbers(
        b, r"return Some\((0x\w{5})u32 \+ \(\(unit - (0x\w{4})u32\) << (\d+)\) \+ \(low - (0x\w{4})u32"
    )
    prove(
        b,
        "browser_unicode",
        "supplementary scalar reconstructs both surrogate payloads",
        "overlap payloads by one bit",
        lambda m: (
            base + ((hi - h) << (k - int(m))) + (low - l)
            != 65536 + ZeroExt(12, Concat(Extract(9, 0, hi), Extract(9, 0, low)))
        ),
        UGE(hi, 0xD800),
        ULE(hi, 0xDBFF),
        UGE(low, 0xDC00),
        ULE(low, 0xDFFF),
    )
    layout()


def layout():
    def get(name):
        return body(LAY, "LLLayout." + name)

    b = get("ParseAlignment")
    minimum, scale, ps = numbers(
        b, r"abi = max\((\d+)u64, ParseNumber\(fields\[index\]\) / (\d+)\).*?fields\[index \+ 1\]\) / (\d+)"
    )
    b.need("max(abi, preferred)")
    a, p, n = Ints("abi preferred count")
    actual = If(a / scale < minimum, minimum, a / scale)
    prove(
        b,
        "layout_align_pair",
        "preferred is never below ABI and zero aggregate adds no constraint",
        "use raw preferred alignment",
        lambda m: Or(actual < 1, If(Or(m, p / ps >= actual), p / ps, actual) < actual),
        a >= 0,
        p >= 0,
        a % 8 == 0,
        p % 8 == 0,
    )
    b = get("init")
    (divisor,) = numbers(b, r"ptrBytes\[space\] = \(ParseNumber\(fields\[1\]\) / (\d+)")
    get("PtrSize").need("ptrBytes.get(space) ?? ptrBytes[0])[0]")
    prove(
        b,
        "layout_wasm_ptr",
        "32-bit default and 8-bit auxiliary address spaces give correct array stride",
        "divide pointer bits by four",
        lambda m: (
            (If(Or(a == 10, a == 20), 8, 32) / (divisor >> int(m))) * n
            != If(Or(a == 10, a == 20), n, 4 * n)
        ),
        n >= 1,
        a >= 0,
    )
    b = get("AlignTo")
    (k,) = numbers(b, r"\(value \+ align - (\d+)\) / align \* align")

    def round_up(x, y, m=False):
        return (x + y - k - int(m)) / y * y

    valid = Or(*[a == j for j in (1, 2, 4, 8, 16)])
    prove(
        b,
        "layout_round",
        "least aligned address above arbitrary byte count",
        "under-round one byte",
        lambda m: Or(
            *[
                And(
                    a == j,
                    Or(round_up(n, j, m) < n, round_up(n, j, m) >= n + j, round_up(n, j, m) % j != 0),
                )
                for j in [1, 2, 4, 8, 16]
            ]
        ),
        n >= 0,
        valid,
    )
    b = get("StoreSize")
    bias, scale = numbers(b, r"SizeBits\(ty\) \+ (\d+)\) / (\d+)")
    prove(
        b,
        "layout_store",
        "minimum whole bytes for any bit width",
        "truncate partial byte",
        lambda m: Or(
            ((n + (0 if m else bias)) / scale) * 8 < n, ((n + (0 if m else bias)) / scale) * 8 >= n + 8
        ),
        n >= 0,
    )
    b = get("Alignment").need(
        "case 11 => Alignment(ty.elem.getOrThrow())",
        "if (ty.packed) { 1u64 } else { max(fields, aggregate.abi) }",
        "max(fields, aggregate.preferred)",
    )
    packed = Bool("packed")
    fields = Int("fields")
    prove(
        b,
        "layout_packed",
        "packed ABI stays byte-aligned despite larger preferred alignment",
        "apply aggregate alignment to packed structs",
        lambda m: (
            If(And(packed, not m), 1, If(a > fields, a, fields)) != If(packed, 1, If(fields < a, a, fields))
        ),
        valid,
        fields > 0,
    )
    b = get("StructLayout")
    b.need(
        "if (!ty.packed) { offset = AlignTo(offset, Align(ty.elems[i]))",
        "offsets[i] = offset",
        "offset += AllocSize(ty.elems[i])",
        "AlignTo(offset, FieldAlignment(ty))",
    )
    get("Align").need("Alignment(ty).abi")
    get("PrefAlign").need("Alignment(ty).preferred")
    prove(
        b,
        "layout_struct",
        "byte prefix followed by wasm32 pointer uses ABI 4 despite preference 8",
        "place using preferred alignment",
        lambda m: If(packed, n, round_up(n, 8 if m else 4)) != If(packed, n, n + (-n) % 4),
        n >= 0,
    )
    b = get("SizeBits")
    (scale,) = numbers(b, r"case 11 => AllocSize\(ty.elem.getOrThrow\(\)\) \* ty.count \* (\d+)")
    get("AllocSize").need("AlignTo(StoreSize(ty), Align(ty))")
    prove(
        b,
        "layout_array",
        "array of three-word records with aggregate ABI 8 has 16-byte stride",
        "stride by store size",
        lambda m: (12 if m else round_up(IntVal(12), 8)) * n * scale != 128 * n,
        n >= 0,
        n < 2**32,
    )
    b = get("IntAlign")
    b.need("width >= bits && width < (best ??", "if (width > widest)", "best ?? widest")
    widths = [int(x) for x in re.findall(r"intAlign\[(\d+)\]", get("init"))]

    def best(m):
        r = IntVal(max(widths))
        for w in widths[::-1]:
            r = If(And(w >= n + int(m), w < r), w, r)
        return r

    prove(
        b,
        "layout_integer_width",
        "smallest covering integer or widest fallback for default widths",
        "skip exact width",
        lambda m: best(m) != If(n <= 8, 8, If(n <= 16, 16, If(n <= 32, 32, 64))),
        n > 0,
        n < 2**32,
    )
