"""Interpret emitted instructions and CHIR type/branch templates."""

from engine import *
from binary import BIN

CH = "wasmemit/src/ChirToWasm"
RT = "wasmemit/src/WasmRuntimeHelpers"


def signature(b):
    params, results = grab(b, r"mod.addFunc\(\[([^]]*)\], \[([^]]*)\]\)")
    return tuple(len(a.split(",")) if a else 0 for a in (params, results))


def helper_stacks():
    names = "Alloc RawArrayNew StrNew StrPrint StrPrintln StrConcat StrEq I64ToStr U64ToStr BoolToStr RuneToStr SbInit SbAppendStr SbAppendWrapped SbToStr PrintlnWrapped PanicWithMsg".split()
    calls = {"fn" + k: signature(body(RT, "emit" + k)) for k in names}
    calls.update(impPrint=(3, 0), impPanic=(2, 0), fnToStr=(1, 1))
    effects = {
        "localGet": (0, 1),
        "localTee": (1, 1),
        "localSet": (1, 0),
        "globalSet": (1, 0),
        "globalGet": (0, 1),
        "i32Const": (0, 1),
        "i64Const": (0, 1),
        "i32Load": (1, 1),
        "i32Load8U": (1, 1),
        "i32Store": (2, 0),
        "i32Store8": (2, 0),
        "memoryCopy": (3, 0),
        "memoryFill": (3, 0),
        "memorySize": (0, 1),
        "memoryGrow": (1, 1),
    }
    unary = {0x45, 0x50, 0xAD, 0xA7}
    binary = {
        0x46,
        0x47,
        0x49,
        0x4B,
        0x4F,
        0x51,
        0x53,
        0x56,
        0x6A,
        0x6B,
        0x6C,
        0x71,
        0x72,
        0x76,
        0x7C,
        0x7D,
        0x7E,
        0x80,
        0x82,
    }
    for name in names:
        b = body(RT, "emit" + name)
        ops = [(op, arg) for op, arg in re.findall(r"f\.(\w+)\(([^)]*)\)", b) if op != "addLocal"]
        results = signature(b)[1]

        def violation(m):
            # Structured stack induction. Each frame protects the prefix below
            # its entry height. Symbolic branch choices range over both arms.
            base = Int("prefix")
            h = base
            frames = []
            bad = []
            path_cond = base >= 0
            removed = False
            for pc, (op, arg) in enumerate(ops):
                floor = frames[-1][0] if frames else base
                if op in ("block", "loop", "ifOp"):
                    if op == "ifOp":
                        h = h - 1
                        bad.append(And(path_cond, h < floor))
                    choice = Bool(f"branch{pc}") if op == "ifOp" else BoolVal(True)
                    frames.append((h, int("bt:" in arg), path_cond, choice))
                    path_cond = And(path_cond, choice)
                elif op in ("elseOp", "end"):
                    start, k, outer, choice = frames[-1]
                    bad.append(And(path_cond, h != start + k))
                    if op == "elseOp":
                        h, path_cond = start, And(outer, Not(choice))
                    else:
                        frames.pop()
                        h, path_cond = start + k, outer
                elif op in ("brIf", "br", "returnOp", "unreachable"):
                    if op == "brIf":
                        h = h - 1
                    if op.startswith("br"):
                        depth = int(arg.split("u")[0])
                        target = frames[-1 - depth][0]
                        bad.append(And(path_cond, Or(h != target, h < floor)))
                    if op == "returnOp":
                        bad.append(And(path_cond, Or(h != base + results, h - results < floor)))
                    path_cond = And(path_cond, Not(Bool(f"taken{pc}"))) if op == "brIf" else BoolVal(False)
                else:
                    if op == "op":
                        code = int(arg[:-2], 16)
                        require(code in unary | binary, hex(code))
                        take, give = (1 if code in unary else 2), 1
                    elif op == "call":
                        take, give = calls[arg]
                    else:
                        take, give = effects[op]
                    if m and not removed and op in ("localGet", "i32Const"):
                        removed = True
                        continue
                    bad.append(And(path_cond, h - take < floor))
                    h = h - take + give
            require(not frames, name)
            return Or(*bad, And(path_cond, h != base + results))

        prove(
            b,
            "stack_" + name.lower(),
            name + " preserves frame floors, branch heights and return arity",
            "delete first operand producer",
            violation,
        )


def runtime():
    helper_stacks()
    b = body(RT, "emitAlloc")
    constants = [int(v, 0) for v in re.findall(r"f.i32Const\(([-\w]+)\)", b)]
    cap, bias, mask, minimum, replacement, maximum, shift, low, zero, inc, failure, fill = constants
    b.need(
        "f.op(0x4Bu8)",
        "f.unreachable()",
        "f.op(0x6Au8)",
        "f.op(0x71u8)",
        "f.op(0x49u8)",
        "f.op(0x6Bu8)",
        "f.op(0x4Bu8)",
        "f.unreachable()",
        "f.op(0x76u8)",
        "f.op(0x71u8)",
        "f.op(0x47u8)",
        "f.memoryGrow()",
        "f.op(0x46u8)",
        "f.unreachable()",
        "f.globalSet(gHeapPtr)",
    )
    x, p = BitVecs("size ptr", 32)

    def align(m):
        rounded = (x + bias) & mask
        return If(ULT(rounded, minimum), BitVecVal(0 if m else replacement, 32), rounded)

    a = align(False)
    prove(
        b,
        "alloc_minimum",
        "positive aligned allocation covers size with at most eight bytes slack",
        "permit zero-size aliasing",
        lambda m: Or(align(m) == 0, ULT(align(m), x), align(m) & 7 != 0, UGT(align(m) - x, 8)),
        ULE(x, cap),
    )
    prove(
        b,
        "alloc_next",
        "accepted bump strictly advances without pointer wrap",
        "signed comparison in next guard",
        lambda m: And(Not(a > maximum - p if m else UGT(a, maximum - p)), ULE(p + a, p)),
        ULE(x, cap),
        p & 7 == 0,
    )
    prove(
        b,
        "alloc_pages",
        "required pages are the exact ceiling even near 4 GiB",
        "drop high bit of page remainder",
        lambda m: (
            ZeroExt(1, LShR(p, shift) + If(p & (low >> 1 if m else low) != zero, BitVecVal(inc, 32), 0))
            != LShR(ZeroExt(1, p) + 65535, 16)
        ),
    )
    pages, cur, growth = Ints("required current grow_result")
    prove(
        b,
        "alloc_grow_failure",
        "unsuccessful growth traps before committing heap pointer",
        "test zero instead of failure sentinel",
        lambda m: And(pages > cur, growth != (0 if m else failure), growth < 0),
        cur >= 0,
        pages <= 65536,
        Or(growth == -1, growth == cur),
    )
    b = body(RT, "emitRawArrayNew")
    limit, header, cap = numbers(b, r"i64Const\((0x\w+)\).*?i64Const\((\d+)\).*?i64Const\((0x\w+)\)")
    b.need("0x56u8", "f.unreachable()", "0xADu8", "0x7Eu8", "0x7Cu8", "0x56u8", "f.unreachable()", "0xA7u8")
    n = BitVec("length", 64)
    prove(
        b,
        "array_length",
        "u32 length gate rejects every negative or lossy length",
        "signed comparison",
        lambda m: And(n <= limit if m else ULE(n, limit), ZeroExt(32, Extract(31, 0, n)) != n),
    )
    # Product is exact because (2^32-1)^2 + 8 fits in unsigned 64.
    total = n * ZeroExt(32, x) + header
    prove(
        b,
        "array_alloc_size",
        "accepted array with supported stride fits allocator including header and rounding",
        "compare after truncation",
        lambda m: And(ULE(Extract(31, 0, total) if m else total, cap), UGT(total, 0xFFFFFFF8)),
        ULE(n, limit),
        Or(*[x == k for k in (1, 2, 4, 8)]),
    )
    b = body(RT, "emitSbAppendStr")
    b.need("f.op(0x6Au8); f.localTee(lNewLen) f.localGet(lCurLen); f.op(0x49u8)", "f.unreachable()")
    prove(
        b,
        "builder_wrap",
        "append trap exactly detects unsigned carry for nonempty appends",
        "signed less-than",
        lambda m: (
            (p + x < p if m else ULT(p + x, p)) != (Extract(32, 32, ZeroExt(1, p) + ZeroExt(1, x)) == 1)
        ),
        x != 0,
    )
    cap, k, lim, slack = numbers(
        b,
        r"lCap\); f.i32Const\((0x\w+)\).*?lCap\); f.i32Const\((\d+)\).*?lNewLen\); f.i32Const\((-\d+)\).*?lNewLen\); f.i32Const\((\d+)\)",
    )
    prove(
        b,
        "builder_growth",
        "successful doubling or slack covers new length",
        "allow one extra slack input",
        lambda m: And(Or(UGE(p * k, x), ULE(x, lim + int(m))), ULT(If(ULT(p * k, x), x + slack, p * k), x)),
        ULE(p, cap),
        UGT(x, p),
    )
    b = body(RT, "emitRuneToStr")
    hi, lo, span = numbers(b, r"i32Const\((0x\w+)\).*?i32Const\((0x\w+)\).*?i32Const\((0x\w+)\)")
    b.need("0x4Bu8", "unreachable()", "0x6Bu8", "0x49u8", "unreachable()")
    prove(
        b,
        "rune_scalar",
        "unsigned subtraction excludes exactly UTF-16 surrogates below scalar ceiling",
        "shorten excluded interval",
        lambda m: (
            And(ULE(x, hi), UGE(x - lo, span - int(m)))
            != Or(ULT(x, 0xD800), And(UGE(x, 0xE000), ULE(x, 0x10FFFF)))
        ),
    )
    b = body(RT, "finalizeHeapBase")
    cut, value = numbers(b, r"base < (\d+)u32\) \{ (\d+)u32")
    prove(
        b,
        "heap_floor",
        "heap cannot overlap data or low scratch area",
        "halve low address floor",
        lambda m: ULT(
            If(ULT(p, cut), BitVecVal(value >> int(m), 32), p), If(ULT(p, 4096), BitVecVal(4096, 32), p)
        ),
    )


def chir():
    def get(name):
        return body(CH, "ChirWasmEmitter." + name)

    b = get("emitFunctionBody").need(
        "if (blockOrder.isEmpty())",
        "return",
        "f.loop()",
        "0..nBlocks) { f.block() }",
        "UInt32(i)",
        "f.brTable",
        "f.end()",
    )
    n, i = Ints("blocks block_index")
    default, delta = numbers(
        b, r"brTable\(targets, UInt32\(nBlocks - (\d+)\).*?UInt32\(nBlocks - (\d+) - bi\)"
    )
    prove(
        b,
        "dispatch_depth",
        "each block reaches dispatch loop past exactly the remaining labels",
        "miss one closed label",
        lambda m: n - delta - i + int(m) != n - (i + 1),
        n > 0,
        n <= 2**31,
        i >= 0,
        i < n,
    )
    prove(
        b,
        "dispatch_default",
        "out-of-range selector lands on last block and never the loop",
        "branch to outer loop",
        lambda m: Or(n - default + int(m) >= n, n - default + int(m) < 0),
        n >= 1,
    )
    b = get("emitTerminator")
    (k,) = numbers(b, r"f.br\(loopDepth \+ (\d+)u32\)")
    b.need("case ExprKind.MULTIBRANCH", "f.ifOp()", "f.br(loopDepth +", "f.end()")
    prove(
        b,
        "switch_depth",
        "matched case crosses extra if label",
        "reuse default depth",
        lambda m: i + (0 if m else k) - 1 != i,
        i >= 0,
        i < 2**31,
    )
    a, c = grab(
        b,
        r"case ExprKind.BRANCH .*?f.i32Const\((\w+)\) f.i32Const\((\w+)\) emitVal\(condVal\) f.select\(\) f.localSet",
    )
    cond = BitVec("condition", 32)
    loc = {"tIdx": i, "fIdx": n}
    prove(
        b,
        "branch_select",
        "select updates PC from the correct successor for every i32 condition",
        "reverse select operands",
        lambda m: If(cond != 0, loc[c if m else a], loc[a if m else c]) != If(cond == 0, n, i),
        i >= 0,
        n >= 0,
    )
    b = get("nonTryEquivalent")
    pairs = dict(re.findall(r"case ExprKind.TRY_(\w+) => ExprKind.(\w+)", b))
    table(
        b,
        "try_operation",
        "projection strips TRY and preserves distinct operation kinds",
        pairs,
        {k: k for k in pairs},
        True,
    )
    b = get("wasmSignatureOf").need(
        "row.argLen == 0u32",
        "nParams",
        "Array<UInt8>(nParams",
        "UInt32(nParams)",
        "isVoidType(retTy)) { [] } else { [wasmValType(retTy)]",
    )
    (k,) = numbers(b, r"Int64\(row.argLen\) - (\d+)")
    void = Bool("void")
    prove(
        b,
        "chir_call_arity",
        "result slot excluded from argument list and void yields no stack value",
        "count return as parameter",
        lambda m: n - k + int(m) + If(void, 0, 1) != If(void, n - 1, n),
        n >= 1,
        n < 2**32,
    )
    b = get("emitNarrowInt32")
    x = BitVec("word", 32)
    for w in (8, 16):
        for signed in (True, False):
            name = ("INT" if signed else "UINT") + str(w)
            arm = grab(b, "TYPE_" + name + r" => (.*?) case")
            if signed:
                left, right = numbers(
                    arm, r"i32Const\((\d+)\); f.op\(0x74u8\).*?i32Const\((\d+)\); f.op\(0x75u8\)"
                )
                extend = lambda m: (x << left) >> (right - int(m))
            else:
                (mask,) = numbers(arm, r"i32Const\((0x\w+)\); f.op\(0x71u8\)")
                extend = lambda m: x & (mask >> int(m))
            want = (SignExt if signed else ZeroExt)(32 - w, Extract(w - 1, 0, x))
            prove(
                b,
                "narrow_" + name.lower(),
                name + " canonical extension after arithmetic",
                "reduce final shift or mask width",
                lambda m: extend(m) != want,
            )
    b = get("layoutOfDef")
    cap, al, bias, subtract = numbers(
        b, r"if \(sz > (\d+)u32\) \{ (\d+)u32.*?off = \(off \+ al - (\d+)u32\) & \(!\(al - (\d+)u32\)"
    )
    sz = BitVec("field_size", 32)
    align = If(UGT(sz, cap), BitVecVal(al, 32), sz)
    prove(
        b,
        "object_fields",
        "field step on legal storage widths is aligned, monotone and nonoverlapping",
        "reduce bias by one",
        lambda m: Or(
            *[
                f((x + align - bias - int(m)) & ~(align - subtract))
                for f in [lambda o: ULT(o, x), lambda o: o & (sz - 1) != 0, lambda o: UGE(o - x, sz)]
            ]
        ),
        ULE(x, 0xFFFFFFF0),
        Or(*[sz == k for k in [1, 2, 4, 8]]),
    )
    b = get("byteSizeOf")
    b.need("row.auxBits > UInt64(UInt32.Max / stride)", "return 0u32", "UInt32(row.auxBits) * stride")
    prove(
        b,
        "varray_capacity",
        "stride guard precisely matches wasm32 product capacity",
        "compare against rounded-up quotient",
        lambda m: Or(
            *[And(i == k, (n <= ((2**32 - 1) // k) + int(m)) != (n * k < 2**32)) for k in [1, 2, 4, 8]]
        ),
        n >= 0,
        n < 2**64,
    )

    # Compare load/store instruction widths with the independently emitted layout.
    def cases(b, rx):
        pairs = {}
        for lhs, val in re.findall(r"case (.*?) => " + rx, b):
            for k in re.findall(r"TYPE_(\w+)|(_)$", lhs):
                pairs[k[0] or k[1]] = val
        return pairs

    size = cases(get("scalarByteSize"), r"(\d+)u32")
    for action in ["Load", "Store"]:
        b = get("emit" + action + "Scalar")
        ops = cases(Body(b.replace("f.op(0xBBu8) packHalf(f) ", "")), r"f\.(\w+)\(offset: offset\)")
        expected = {
            k: int(size.get(k, size["_"]))
            for k in [
                "INT8",
                "INT32",
                "INT16",
                "UINT8",
                "UINT16",
                "BOOLEAN",
                "FLOAT16",
                "FLOAT32",
                "FLOAT64",
                "INT64",
                "UINT64",
                "INT_NATIVE",
            ]
        }
        actual = {}
        for k in expected:
            name = ops.get(k, ops["_"])
            (code,) = numbers(body(BIN, "WasmFuncBuilder." + name), r"memOp\((0x\w{2})u8")
            actual[k] = dict(
                zip([*range(40, 48), *range(54, 60)], [4, 8, 4, 8, 1, 1, 2, 2, 4, 8, 4, 8, 1, 2])
            )[code]
        table(
            b,
            "scalar_" + action.lower(),
            action + " footprint agrees with CHIR storage width",
            actual,
            expected,
        )
    b = get("Run")
    guard(
        b,
        "allocator_export",
        "allocation-free module can prune allocator unless requested",
        r"if \((rt\.usesHeapAlloc.*?)\) \{ mod.addExport",
        {"rt.usesHeapAlloc": Bool("heap"), "opts.requireHostAlloc": Bool("host")},
        Or(Bool("host"), Bool("heap")),
        ("||", "&&"),
    )
