"""Symbolic successful instruction steps and stack/environment simulation."""

from core import BC, Body, CE, EM, ENV, LK, ST, VM, bit, calc, grab, re, require, z


def dispatch(run):
    arms = {}
    for part in re.split(r"^            (?:\} else )?if \(", "\n".join(run.lines), flags=re.M)[1:]:
        cond, body = part.split(") {", 1)
        if cond.startswith("Is"):
            cond = Body(VM, cond.split("(")[0])
        for op in re.findall(r"opCode == OpCode\.(\w+)", cond):
            if op in arms:
                raise ValueError(op)
            arms[op] = " ".join(re.sub("//[^\n]*", "", body).split())
    return arms


def tables():
    sizes = {}
    for cases, n in re.findall(r"case (.*?) => (\d+)", Body("OpCodes", "GetOpCodeArgSize")):
        for op in re.findall(r"OpCode\.(\w+)", cases):
            sizes[op] = int(n)
    exceptional = set(re.findall(r"OpCode\.(\w+)", Body("OpCodes", "OpHasExceptionHandler")))
    return sizes, exceptional


def instructions(check, run, arms, sizes, exc):
    # ABI contract (operand cells excluding opcode, stack inputs, outputs).
    # Counts n refer to the count operand, independently of incoming height.
    pc, end, h, n, j = z.Ints("pc end height count j")
    layout = {}

    def add(names, width, pops=0, pushes=1):
        for name in names.split():
            layout[name] = width, pops, pushes

    add("INT8 UINT8 INT16 UINT16 INT32 UINT32 FLOAT16 FLOAT32 BOOL RUNE LVAR GVAR FUNC STRING", 1)
    add("INT64 UINT64 INTNAT UINTNAT FLOAT64", 2)
    add("UNIT NULLPTR GET_EXCEPTION ALLOCATE", 0)
    add("ALLOCATE_EXC ALLOCATE_STRUCT", 1)
    add("ALLOCATE_STRUCT_EXC ALLOCATE_CLASS", 2)
    add("ALLOCATE_CLASS_EXC", 3)
    add("FRAME", 1, 0, 0)
    add("LVAR_SET GVAR_SET", 1, 1, 0)
    add("DROP", 0, 1, 0)
    add("STORE", 0, 2, 0)
    add("ASG", 0, 2)
    add("UNBOX UNBOX_REF DEREF", 0, 1)
    add("FIELD INSTANCEOF BOX", 1, 1)
    add("TYPECAST", 3, 1)
    add("TYPECAST_EXC", 4, 1)
    add("ALLOCATE_RAW_ARRAY", 0, 1)
    add("ALLOCATE_RAW_ARRAY_EXC", 1, 1)
    add("TUPLE ARRAY VARRAY ALLOCATE_RAW_ARRAY_LITERAL", 1, n)
    add("ALLOCATE_RAW_ARRAY_LITERAL_EXC", 2, n)
    add("GETREF FIELD_TPL", 1 + n, 1)
    add("STOREINREF", 1 + n, 2)
    add("RAW_ARRAY_LITERAL_INIT VARRAY_GET", 1, n + 1)
    add("RAW_ARRAY_INIT_BY_VALUE", 0, 3)
    add("UN_NEG UN_BITNOT UN_NOT UN_INC UN_DEC", 2, 1)
    add("UN_NEG_EXC", 3, 1)
    for suffix in ("", "_EXC"):
        add(" ".join("BIN_" + op + suffix for op in "ADD SUB MUL MOD DIV EXP".split()), 2 + bool(suffix), 2)
        add("BIN_LSHIFT" + suffix + " BIN_RSHIFT" + suffix, 3 + bool(suffix), 2)
    add("BIN_LT BIN_GT BIN_LE BIN_GE BIN_EQUAL BIN_NOTEQ BIN_BITOR BIN_BITAND BIN_BITXOR", 2, 2)
    enter = Body(VM, "TryDispatchBuiltinException")
    require(enter, "OpHasExceptionHandler(opCode)", "Get(sourcePc + GetOpCodeArgSize(opCode))")
    encode = {
        k: int(v) for k, v in re.findall(r"case OpCode\.(\w+) => (\d+)", Body("OpCodes", "OpCodeIndex"))
    }
    decode = {
        int(k): v for k, v in re.findall(r"case (\d+) => OpCode\.(\w+)", Body("OpCodes", "OpCodeFromIndex"))
    }
    require(run, "let opCode = OpCodeFromIndex(code.Get(pc))")
    code = z.Array("code", z.IntSort(), z.IntSort())
    stack = z.Array("stack", z.IntSort(), z.IntSort())
    checked = Body(VM, "PushIfNotOverflow")
    # Normal successful paths. Both checked and plain results push once.
    require(
        checked,
        "if (strategy == OverflowStrategy.CHECKED)",
        "ArgsPush(InterpreterValue.MakeTuple(fields))",
        "else { interpStack.ArgsPush(value)",
    )
    plain = checked.split("} else {")[-1]
    unary = Body(VM, "EvaluateUnary")
    binary = Body(VM, "BinOp")
    reg = Body(VM, "BinRegOpInt")
    for op, (width, need, out) in layout.items():
        wire = encode[op]
        decoded = decode[wire]
        body = arms[decoded]
        advance = grab(r"pc \+= (\d+(?: \+ (?:GetOpCodeArgSize\(opCode\)|code.Get\(pc \+ \d+\)))?)", body)
        stride = calc(
            advance.replace("GetOpCodeArgSize(opCode)", "w").replace("code.Get(pc + 1)", "n"),
            w=sizes[op],
            n=n,
        )
        reads = []
        for wide, off in re.findall(r"code\.Get(8Bytes)?\(pc \+ (\d+)\)", body):
            reads.extend(range(int(off), int(off) + 1 + bool(wide)))
        if op in exc:
            reads.append(sizes[op])
        # Dynamic paths are read by a helper, bounded by the length cell.
        path = op in ("GETREF", "STOREINREF", "FIELD_TPL")
        if path:
            start = int(grab(r"pc \+ (\d+), code.Get", body))
            helper = Body(VM, "TuplePathValue" if op == "FIELD_TPL" else "PointerWithCodePath")
            require(helper, "while (pathIdx < pathSize)", "code.Get(firstPathCell + pathIdx)", "pathIdx++")
        if op.startswith("UN_"):
            require(body, "EvaluateUnary(")
            body += unary.split("if (operand.IsIntLike")[0]
            if op == "UN_NOT":
                body += unary.split("opCode == OpCode.UN_NOT)")[1]
            elif op == "UN_BITNOT":
                body += unary.split("case OpCode.UN_BITNOT =>")[1].split("case ")[0]
            else:
                require(unary, "OpCode." + op, "PushIfNotOverflow(")
                body += plain
        elif op.startswith("BIN_"):
            require(body, "BinOp(")
            require(
                binary,
                "right = interpStack.ArgsPopIVal()",
                "left = interpStack.ArgsPopIVal()",
                "return BinRegOpInt(",
            )
            body += binary.split("if (left.IsIntLike")[0]
            if "SHIFT" in op:
                require(reg, "OpCode." + op, "return BinShiftOpIntCase(")
                body += Body(VM, "BinShiftOpIntCase")
            elif "case OpCode." + op + " =>" in reg:
                body += reg.split("if (result.IsInvalid())")[-1]
            else:
                require(reg, "OpCode." + op, "return PushIfNotOverflow(")
                body += plain
        for fn in ["InterpretString", "InterpretVArrayGet", "RawArrayInitByValue", "RawArrayLiteralInit"]:
            if fn + "(" in body:
                body += Body(VM, fn)
                if fn == "InterpretVArrayGet":
                    reads.append(int(grab(r"Get\(varrayGetPc \+ (\d+)", body)))
        pops = body.count("ArgsPopIVal()") + body.count("ArgsPopBack()") + n * body.count("ArgsPop(")
        pushes = body.count("ArgsPush(")
        if op.startswith(("BIN_LSHIFT", "BIN_RSHIFT")):
            reads.append(3)  # ABI right-type cell, skipped by VM
        domain = [
            code[pc] == wire,
            pc >= 0,
            n >= int(op in ("FIELD_TPL", "VARRAY_GET")),
            h >= need,
            pc + 1 + width <= end,
            end < 2**63,
            j >= 0,
        ]
        if path or body.count("ArgsPop("):
            domain.extend([code[pc + 1] == n, n < 2**63])
        bounds = z.And(*[z.And(pc + r > pc, pc + r <= pc + width) for r in reads])
        if path:
            bounds = z.And(bounds, z.Implies(j < n, z.And(pc + start + j > pc, pc + start + j <= pc + width)))
        # An extra pop is observable even if the net push/pop delta cancels.
        result = z.Int("result")

        def step(consume, produce, span):
            post = z.Store(stack, h - consume, result) if produce else stack
            return (
                h - consume + produce,
                h >= consume,
                pc + span,
                bounds,
                pc + sizes[op] + (n if path else 0),
                z.BoolVal(op in exc),
                code[pc] == encode[decoded],
                post[j],
            )

        expected = (
            h - need + out,
            z.BoolVal(True),
            pc + 1 + width,
            z.BoolVal(True),
            pc + width,
            z.BoolVal(op.endswith("_EXC")),
            code[pc] == encode[op],
            z.If(z.And(out == 1, j == h - need), result, stack[j]),
        )
        if pushes:
            mutant = step(pops, pushes - 1, stride)
            change = "omit result push"
        elif type(need) == int and need:
            mutant = step(pops - 1, pushes, stride)
            change = "omit stack pop"
        else:
            mutant = step(pops, pushes, stride - 1)
            change = "advance one cell short"
        check(
            run,
            "step_" + op.lower(),
            domain,
            step(pops, pushes, stride),
            expected,
            mutant,
            op + " successful stack effect, operand span and continuation",
            change,
        )


def bounds(check):
    # Compare both ends of each *actual* guard with half-open interval membership.
    i, n = z.Ints("index size")
    specs = [
        (BC, "Set Get SetOp Get8Bytes GetString GetFileName GetDefaultFunctionPointer"),
        ("bchir/InterpreterArena", "Get Set"),
        (ENV, "GetGlobal GetLocal IsGlobalIndexValid"),
        (ST, "ArgsGet"),
        (
            VM,
            "ReadValuePath WriteValuePath FieldValue TuplePathValue InterpretVArrayGet InterpretArrayGetUnchecked",
        ),
        (LK, "MapIndex"),
        (CE, "StringValue"),
    ]
    for file, names in specs:
        for name in names.split():
            b = Body(
                file,
                "BCHIRDefinition.Set" if file == BC and name == "Set" else name,
                "ArgsGet(index" if name == "ArgsGet" else "Set(index" if file == BC and name == "Set" else "",
            )
            guards = re.findall(r"(\w+) (>=|<) 0 (&&|\|\|) \1( \+ \d+)? (<=|>=|<|>) \w+\.size", b)
            if not guards:
                raise ValueError(name)
            for var, lo, join, plus, hi in guards:
                count = 2 if name == "Get8Bytes" else 1

                def test(op):
                    e = calc(f"i {lo} 0 {join} i{plus} {op} n", i=i, n=n)
                    return z.Not(e) if join == "||" else e

                check(
                    b,
                    "bounds_" + file.split("/")[-1].lower() + "_" + name.lower() + "_" + var.lower(),
                    [n >= 0, n < 2**63, i >= -(2**63), i < 2**63 - count + 1],
                    test(hi),
                    z.And(i >= 0, i + count <= n),
                    test({"<": "<=", ">=": ">", ">": ">=", "<=": "<"}[hi]),
                    f"{var} and its {count}-cell span are inside the backing store",
                    "accept past-end cell",
                )
    for name in ["AddString", "AddFileName", "Allocate"]:
        b = Body("bchir/InterpreterArena" if name == "Allocate" else BC, name)
        require(b, ".add(", ".size - ")
        idx = n + b.count(".add(") - int(grab(r"\.size - (\d+)", b))
        check(
            b,
            "pool_" + name.lower(),
            [n >= 0, n < 2**63 - 1],
            (idx, z.And(idx >= 0, idx < n + 1)),
            (n, z.BoolVal(True)),
            (idx + 1, z.And(idx + 1 >= 0, idx + 1 < n + 1)),
            "fresh index valid after append",
            "return post-append size",
        )
    b = Body(BC, "AddType")
    require(
        b,
        "typeIds.get(key)) { return index }",
        "let index = types.size",
        "types.add(key)",
        "typeIds[key] = index",
    )
    hit = z.Bool("hit")
    check(
        b,
        "pool_type_intern",
        [n >= 0, z.Implies(hit, z.And(i >= 0, i < n))],
        [z.If(hit, i, n), n + bit(z.Not(hit))],
        [z.If(hit, i, n), z.If(hit, n, n + 1)],
        [n, n + 1],
        "type cache hit preserves index and pool height",
        "always allocate",
    )
    push = Body(BC, "Push8Bytes")
    get = Body(BC, "Get8Bytes")
    x = z.BitVec("payload", 64)
    a, b = re.findall(r"bytecode.add\((.*?0x\w+)\)", push)
    lo, hi = calc(a, value=x), calc(b, value=x)
    shift = int(grab(r"<< (\d+)", get))
    require(get, "return bytecode[index] | (bytecode[index + 1]")
    check(
        push,
        "wide_cell_roundtrip",
        [],
        lo | (hi << shift),
        x,
        lo | (hi << (shift - 1)),
        "two encoded cells reconstruct all signed and unsigned bit patterns",
        "overlap high cell by one bit",
    )


def stack(check, run, arms, sizes):
    h, n, k, bp, local, pc, depth = z.Ints("height n k bp local pc depth")
    for name in ["ArgsPop", "ArgsRemove"]:
        b = Body(ST, name)
        cond = grab(r"while \((.*?)\) \{", b).replace("argStack.isEmpty()", "empty")
        require(b, "ArgsPop", "remaining--")
        good = calc(cond, remaining=n - k, empty=h == k)
        limit = z.If(n < h, n, h)
        check(
            b,
            "stack_" + name.lower(),
            [h >= 0, n >= 0, k >= 0, k <= limit],
            good,
            k < limit,
            calc(cond.replace("> 0", ">= 0"), remaining=n - k, empty=h == k),
            "loop continues exactly until min(count,height) removals",
            "allow one excess removal",
        )
    for name, var in [("ArgsPopIVal", "argStack"), ("CtrlPop", "controlStack")]:
        b = Body(ST, name)
        require(
            b, "if (" + var + ".isEmpty())", "return", "let lastIndex", "[lastIndex]", "remove(at: lastIndex)"
        )
        top = calc(grab(r"lastIndex = (\w+.size - \d+)", b).replace(var + ".size", "h"), h=h)
        check(
            b,
            "stack_" + name.lower(),
            [h >= 0],
            z.If(h == 0, -1, top),
            h - 1,
            z.If(h == 0, -1, top + 1),
            "empty sentinel or previous top index",
            "select size instead of last index",
        )
    b = Body(ST, "ReverseValues")
    require(b, "values[left] = values[right]", "values[right] = tmp", "left++", "right--")
    right = n - int(grab(r"right: Int64 = values.size - (\d+)", b)) - k
    require(Body(ST, "ArgsPop"), "out.add(ArgsPopIVal())", "ReverseValues(out)")
    check(
        b,
        "stack_argument_order",
        [n > 0, n <= h, k >= 0, k < n],
        h - 1 - right,
        h - n + k,
        h - 1 - k,
        "reverse of LIFO pop reconstructs left-to-right tuple slots",
        "omit reversal",
    )
    b = Body(ST, "ArgsGet", "offsetFromEnd")
    idx = calc(
        grab(r"realIndex = (.*?) return", b).replace("argStack.size", "h"), h=h, offsetFromEnd=n, index=k
    )
    check(
        b,
        "call_relative_slot",
        [h >= n, k >= 0, k < n],
        (idx >= 0, idx < h, h - idx),
        (True, True, n - k),
        (idx >= 0, idx < h, h - idx - 1),
        "relative argument lookup stays inside call segment",
        "shift segment start",
    )
    enter = Body(VM, "EnterCall")
    save = grab(r"ControlState\(opCode, (.*?), (.*?), env.GetBP", enter, 0)
    require(enter, "CtrlPush", "env.GetBP()", "env.StartStackFrame()")
    require(Body(ENV, "StartStackFrame"), "basePointer = localValues.size")
    restore = Body(ENV, "RestoreStackFrameTo")
    require(
        restore,
        "while (localValues.size > basePointer)",
        "remove(at: localValues.size - 1)",
        "basePointer = newBasePointer",
    )
    check(
        restore,
        "locals_truncate_rank",
        [0 <= bp, bp <= local, local < h],
        (h - 1 - local >= 0, h - 1 - local < h - local),
        (True, True),
        (h - 1 - bp >= 0, h - 1 - bp < h - local),
        "unwind removes exactly one callee local per iteration",
        "truncate against saved caller BP",
    )
    b = Body(ST, "ArgsRemoveAfter")
    guard = grab(r"while \((.*?)\)", b).replace("argStack.size", "h")
    check(
        b,
        "stack_trim_rank",
        [h >= n, n >= 0],
        calc(guard, h=h, count=n),
        h != n,
        calc(guard.replace(">", ">="), h=h, count=n),
        "nonnegative saved depth is exact loop fixed point",
        "trim at equality",
    )
    unw = Body(VM, "UnwindToHandler")
    require(
        unw,
        "CtrlPop()",
        "RestoreStackFrameTo(frame.envBP)",
        "ArgsRemoveAfter(frame.argStackPtr)",
        "OpHasExceptionHandler",
    )
    require(
        arms["RETURN"],
        "CtrlPop()",
        "RestoreStackFrameTo(state.envBP)",
        "ArgsRemoveAfter(state.argStackPtr)",
        "ArgsPush(returnValue)",
        "pc = state.byteCodePtr",
    )
    caller = z.Array("caller_locals", z.IntSort(), z.IntSort())
    callee = z.Array("callee_locals", z.IntSort(), z.IntSort())
    saved = z.Int("saved")
    require(Body(ENV, "GetBP"), "return basePointer")
    require(Body(EM, "Block"), "if (dynamic) { code.PushOp(OpCode.NULLPTR) }")
    require(Body(EM, "Instruction"), "case ExprKind.INVOKE | ExprKind.TRY_INVOKE", "code.PushCell(count - 1)")
    for op in ["APPLY", "INVOKE"]:
        g = grab(r"if \((argCount .*?)\) \{", arms[op]).replace("interpStack.ArgsSize()", "h")
        check(
            run,
            "call_" + op.lower() + "_window",
            [h >= 0],
            z.Not(calc(g, h=h, argCount=n)),
            z.And(n >= 1, n <= h),
            z.Not(calc(g.replace("<=", "<"), h=h, argCount=n)),
            "callee/receiver slot exists before frame entry",
            "admit empty call",
        )
        for suf in ["", "_EXC"]:
            opcode = op + suf
            seg = calc(save.split(", ")[1].replace("interpStack.ArgsSize()", "h"), h=h, argCount=n)
            ret = calc(save.split(", ")[2].replace("GetOpCodeArgSize(opCode)", "w"), pc=pc, w=sizes[opcode])
            # INVOKE counts receiver and parameters but excludes the dummy. The
            # callee prologue consumes that dummy too, so trimming is min, not assignment.
            dummy = int(op == "INVOKE")
            base = h - n - dummy
            d = [n >= 1, base >= 0, bp >= 0, local >= bp, pc >= 0, saved == bp, k >= 0, depth >= 0]
            gate = grab(r"if \((newBasePointer .*?)\) \{", restore).replace("localValues.size", "length")
            reject = calc(gate, newBasePointer=saved, length=local + depth)
            restoredBP = z.If(reject, local, saved)
            retained = z.If(reject, local + depth, local)
            restored = z.If(k < retained, z.If(k < local, caller[k], callee[k - local]), -1)
            visible = z.If(k < local, caller[k], -1)
            require(Body(EM, "Run"), "i--", "LocalOp(OpCode.LVAR_SET", "PushOp(OpCode.DROP)")
            prologue = Body(EM, "Run")
            params = n - 1 + dummy
            after = (
                h - params * prologue.count("LocalOp(OpCode.LVAR_SET") - prologue.count("PushOp(OpCode.DROP)")
            )
            height = z.If(after > seg, seg, after) + arms["RETURN"].count("ArgsPush(")
            expectedPC = pc + 2 + dummy + int(bool(suf))
            check(
                enter,
                "return_" + opcode.lower(),
                d,
                [height, restoredBP, retained, ret, restored],
                [base + 1, bp, local, expectedPC, visible],
                [height, local, retained, ret, restored],
                "balanced prologue and RETURN restore caller BP, height and PC",
                "restore callee BP",
            )
            if suf:
                off = int(grab(r"frame.byteCodePtr - (\d+)", unw))
                check(
                    unw,
                    "unwind_" + opcode.lower(),
                    d,
                    [height - 1, restoredBP, ret - off, restored],
                    [base, bp, expectedPC - 1, visible],
                    [height - 1, restoredBP, ret, restored],
                    "balanced exceptional exit restores caller and reads trailing handler",
                    "use normal PC for handler",
                )
    handler = z.Bool("handler")
    ctrl = Body(ST, "CtrlPop")
    step = ctrl.count("controlStack.remove(")
    check(
        unw,
        "unwind_nearest_handler",
        [depth > 0, k >= 0, k < depth],
        z.If(handler, depth - k, depth - k - step),
        depth - k - bit(z.Not(handler)),
        depth - k - step,
        "stop at first protected frame or strictly reduce remaining depth",
        "skip protected frame",
    )


def prove(check):
    run = Body(VM, "Run")
    arms = dispatch(run)
    sizes, exc = tables()
    instructions(check, run, arms, sizes, exc)
    bounds(check)
    stack(check, run, arms, sizes)
    control(check, run, arms, sizes)


def control(check, run, arms, sizes):
    pc, n, i, h, off, target = z.Ints("pc count position height base handler")
    t, f = z.Ints("truePC falsePC")
    cond = z.Bool("cond")
    emit = Body(EM, "Instruction")
    link = Body(LK, "LinkInstructionArguments")
    branch = arms["BRANCH"]
    require(branch, "ArgsPopIVal()", "IValUtils.IsTruthy(condition)")
    order = re.findall(r"Target\(id, (\d+)\)", grab(r"case ExprKind.BRANCH => (.*?) case", emit))
    cells = [t, f]
    targets = [cells[int(pos)] for pos in order]
    arg = grab(r"OpCode.BRANCH\) \{ (.*?) \} else", link)
    offsets = re.findall(r"Get\(current \+ (\d+)\) \+ offset", arg)
    linked = [targets[int(o) - 1] + off for o in offsets]
    a, b = [linked[int(o) - 1] for o in re.findall(r"code.Get\(pc \+ (\d+)\)", branch)]
    dom = [h >= 1, t >= 0, t < n, f >= 0, f < n, off >= 0, n + off < 2**63]
    check(
        link,
        "branch_link_execute",
        dom,
        [z.If(cond, a, b), h - branch.count("ArgsPopIVal()")],
        [off + z.If(cond, t, f), h - 1],
        [z.If(cond, b, a), h - 1],
        "emission, linker relocation and branch agree on both successors",
        "swap relocated targets",
    )
    b = Body(EM, "TryJumps")
    order = [int(v) for v in re.findall(r"Target\(id, (\d+)\)", b)]
    require(b, "LocalOp(OpCode.LVAR_SET", "PushOp(OpCode.JUMP)")
    normal = z.Bool("normal")
    check(
        b,
        "try_jump_order",
        dom,
        z.If(normal, cells[order[-1]], cells[order[0]]),
        z.If(normal, t, f),
        z.If(normal, cells[order[0]], cells[order[-1]]),
        "try success and exceptional targets follow successor ordinals",
        "reverse try continuations",
    )
    b = Body(LK, "CopyExceptionOpArgs")
    require(
        b,
        "while (argIndex <= argSize)",
        "let isLast = argIndex == argSize",
        "Get(current + argIndex) + offset",
        "else",
        "Get(current + argIndex)",
    )
    original = z.Array("operands", z.IntSort(), z.IntSort())
    check(
        b,
        "handler_relocation",
        [n > 0, i >= 1, i <= n, off > 0],
        original[i] + z.If(i == n, off, 0),
        z.If(i < n, original[i], off + original[n]),
        original[i] + z.If(i == 1, off, 0),
        "relocate final handler cell while preserving every ordinary operand",
        "relocate first operand",
    )
    b = Body(VM, "TryDispatchBuiltinException")
    require(
        b,
        "OpHasExceptionHandler",
        "Some(encoded)",
        "UnwindToHandler()",
        "currentException = Some(exc)",
        "pendingExceptionTarget = Some(target)",
        "return true",
    )
    has = z.Bool("protected")
    test = grab(r"if \((encoded .*?)\)", b)
    check(
        b,
        "handler_precedence",
        [off > 0],
        z.If(z.And(has, calc(test, encoded=target)), target, off),
        z.If(z.Or(z.Not(has), target <= 0), off, target),
        z.If(z.And(has, calc(test.replace(">", ">="), encoded=target)), target, off),
        "positive local target takes precedence, otherwise unwind",
        "treat zero as handler",
    )
    get = arms["GET_EXCEPTION"]
    require(
        get,
        "Some(exceptionValue) <- currentException",
        "ArgsPush(exceptionValue)",
        "currentException = None",
        "pc += 1",
        "return IException",
    )
    present = z.Bool("pending")
    check(
        run,
        "exception_linear_consume",
        [h >= 0],
        [z.If(present, h + get.count("ArgsPush("), h), z.And(present, "currentException = None" not in get)],
        [h + bit(present), False],
        [h + bit(present), present],
        "GET_EXCEPTION consumes pending value at most once",
        "leave exception pending",
    )
    for op in ["BIN_ADD", "UN_NEG", "TYPECAST", "ALLOCATE_RAW_ARRAY"]:
        body = arms[op]
        require(
            body,
            "Some(target) <- pendingExceptionTarget",
            "pendingExceptionTarget = None",
            "pc = target",
            "continue",
        )
        cleared = body.count("pendingExceptionTarget = None")
        check(
            run,
            "dispatch_" + op.lower(),
            [target > 0, pc >= 0],
            (z.If(present, target, pc + 1 + sizes[op]), bit(present) * (1 - cleared)),
            (z.If(z.Not(present), pc + 1 + sizes[op], target), 0),
            (pc + 1 + sizes[op], bit(present) * (1 - cleared)),
            "pending " + op + " handler consumes target without normal PC increment",
            "advance normally on exception",
        )
    for kind in ["Strings", "Files", "Types"]:
        b = Body(LK, "Unlinked" + kind + "2Linked" + kind)
        found = z.Bool("already_present")
        if kind == "Types":
            require(b, "for (key in types)", "out.add(topBchir.AddType(key))")
            require(
                Body(BC, "AddType"),
                "typeIds.get(key)) { return index }",
                "index = types.size",
                "types.add(key)",
            )
        else:
            require(b, "Some(index)", "out.add(index)", "let next = topBchir.Add", "out.add(next)")
        d = [n >= 0, pc >= 0, z.Implies(found, z.And(i >= 0, i < n))]
        fresh = z.If(found, i, n)
        size = n + bit(z.Not(found))
        check(
            b,
            "pool_map_" + kind.lower(),
            d,
            [z.And(fresh >= 0, fresh < size), pc + 1, size - n],
            [True, pc + 1, bit(z.Not(found))],
            [z.And(fresh >= 0, fresh < n), pc + 1, size - n],
            "linked " + kind + " indices stay in range after one memoized insertion",
            "skip pool growth on miss",
        )
    b = Body(LK, "MapOptionalTypeIndex")
    special = int(grab(r"oldIndex == (\d+)", b))
    mapping = z.Array("map", z.IntSort(), z.IntSort())
    check(
        b,
        "pool_type_sentinel",
        [i >= 0, i < 2**32],
        z.If(i == special, i, mapping[i]),
        z.If(i < 2**32 - 1, mapping[i], 2**32 - 1),
        mapping[i],
        "preserve all-ones optional type sentinel",
        "look up reserved slot",
    )
    b = Body(LK, "GenerateCallsToConstInitFunctions")
    require(b, "PushOp(OpCode.FUNC)", "PushOp(OpCode.APPLY)", "PushCell(1)", "PushOp(OpCode.DROP)")
    count = int(grab(r"PushCell\((\d+)\)", b))
    check(
        b,
        "init_call_balance",
        [h >= 0],
        h + b.count("OpCode.FUNC") - count + 1 - b.count("OpCode.DROP"),
        h,
        h + 1 - count + 1,
        "each zero-parameter initializer call leaves original stack height",
        "omit DROP after initializer",
    )
