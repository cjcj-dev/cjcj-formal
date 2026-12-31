#!/usr/bin/env python3
"""Replay concrete counterexamples to stronger contracts against unmutated code."""

from paired_smt import check_z3
import sys

sys.dont_write_bytecode = True
from core import BC, Body, CE, ENV, HERE, IV, LK, ST, UT, VM, calc, grab, re, require, source, z
from machine import dispatch

report = [
    "# Wave 36 BCHIR and lowering findings",
    "",
    "Each witness is a separate Z3 SAT query on the source behavior. Run `python3 findings.py` to replay and check this document. These queries do not count toward the paired proof total. The listed inputs are concrete local states, with counts in cells or elements. Unless stated otherwise, reachability from a well-typed Cangjie program has not been established. In particular, malformed definitions and manual interpreter API calls are separate from ordinary compiler output.",
    "",
]
total = 0


def finding(title, sites, inputs, bad, outputs, why, fix):
    global total
    s = z.Solver()
    s.set(timeout=5000)
    for x, v in inputs.items():
        s.add(x == v)
    s.add(bad)
    if check_z3(s) != z.sat:
        raise RuntimeError(title)
    model = s.model()
    vals = {**{str(x): x for x in inputs}, **outputs}
    data = ", ".join(f"{key}={model.eval(expr, model_completion=True)}" for key, expr in vals.items())
    refs = []
    for b, token in sites:
        line = next(i for i, x in enumerate(b.lines, b.anchor["line"]) if token in x)
        refs.append(f"`{b.anchor['file']}:{line}` in `{b.anchor['symbol']}`")
    total += 1
    report.extend(
        [
            f"### {total}. {title}",
            "",
            " and ".join(refs) + ".",
            "",
            why,
            "",
            f"Z3 SAT with `{data}`.",
            "",
            f"**Recommended fix**  {fix}",
            "",
        ]
    )
    print("SAT", total, title, data)


def replay():
    report.extend(["## BCHIR interpreter, storage and linker", ""])
    run = Body(VM, "Run")
    arms = dispatch(run)
    pc, n, i, h, count, bp, target, steps, depth = z.Ints("pc size index height count bp target steps depth")
    cap = int(grab(r"MAX_STEPS: Int64 = ([0-9_]+)", source(VM)))
    trim = Body(ST, "ArgsRemoveAfter")
    back = Body(ST, "ArgsPopBack")
    require(back, "if (!argStack.isEmpty())", "remove(")
    guard = calc(grab(r"while \((.*?)\)", trim).replace("argStack.size", "height"), height=h, count=count)
    after = z.If(h > 0, h - 1, h)
    finding(
        "Negative trim depth can stall the stack loop",
        [(trim, "while"), (back, "if (!argStack")],
        {h: 0, count: -1},
        z.And(guard, after == h),
        {"next_height": after, "loop_guard": guard},
        "The public trim helper can repeat forever on an empty stack. The checked call-entry path saves nonnegative depths, so this witness concerns the helper API.",
        "Reject a negative depth before entering the loop.",
    )
    pop = Body(ST, "ArgsPop")
    require(pop, "remaining > 0 && !argStack.isEmpty()", "ReverseValues(out)")
    require(arms["TUPLE"], "ArgsPush", "MakeTuple", "ArgsPop(")
    length = z.If(count < 0, 0, z.If(count < h, count, h))
    finding(
        "A short stack silently changes aggregate arity",
        [(run, "MakeTuple(interpStack.ArgsPop"), (pop, "while")],
        {h: 1, count: 2},
        z.And(count > h, length != count),
        {"tuple_length": length},
        "TUPLE accepts a partial pop. ARRAY, VARRAY and raw-array-literal allocation use the same truncating helper. Empty scalar pops also produce an invalid value instead of a stack error.",
        "Check nonnegative arity and available operands before consuming any values. Fail the instruction on underflow.",
    )
    lone = Body(ST, "ArgsPopIVal")
    branch = arms["BRANCH"]
    truth = Body(UT, "IsTruthy")
    require(lone, "if (argStack.isEmpty())", "return InterpreterValue.MakeInvalid()")
    require(truth, "IINVALID) { return false }")
    require(branch, "condition = interpStack.ArgsPopIVal()", "IValUtils.IsTruthy(condition)")
    tf, ff = map(int, re.findall(r"code.Get\(pc \+ (\d+)\)", branch))
    taken = z.If(h == 0, pc + ff, pc + tf)
    finding(
        "A missing branch condition silently selects false",
        [(run, "let condition = interpStack.ArgsPopIVal()"), (lone, "MakeInvalid()"), (truth, "IINVALID")],
        {h: 0, pc: 0, n: 3},
        z.And(h < 1, taken == pc + 2, taken < n),
        {"selected_operand": taken},
        "BRANCH consumes an invalid sentinel from an empty stack. IsTruthy maps it to false and control transfers through the false operand.",
        "Require a present, valid condition before choosing a successor.",
    )
    get = Body(BC, "Get8Bytes")
    require(get, "CJC_ASSERT(index >= 0 && index + 1 < bytecode.size)", "bytecode[index + 1]")
    off = int(grab(r"Get8Bytes\(pc \+ (\d+)", arms["INT64"]))
    finding(
        "An in-range opcode does not guarantee its operand span",
        [(run, "code.Get8Bytes(pc + 1)"), (get, "CJC_ASSERT"), (Body(BC, "Get"), "CJC_ASSERT")],
        {pc: 0, n: 2},
        z.And(pc >= 0, pc < n, pc + off < n, pc + off + 1 >= n),
        {"last_read": pc + off + 1},
        "An INT64 with one payload cell reaches the second indexed read. The bytecode accessors use CJC_ASSERT, which aborts in debug and discards the condition in release (`packages/utils/src/CheckUtils.cj:18` and `packages/utils/src/CheckUtils.cj:25`). Neither path reports a BCHIR decoding error. The same assumption affects single-cell reads and linker traversal.",
        "Validate the full fixed and variable instruction spans with checked arithmetic before decoding or linking.",
    )
    switch = Body(VM, "InterpretSwitchWithType")
    base = int(grab(r"caseStart = switchPc \+ (\d+)", switch))
    stride = int(grab(r"defaultTargetIndex = caseStart \+ caseCount \* (\d+)", switch))
    default = pc + base + count * stride
    finding(
        "Switch size arithmetic exceeds the cell domain",
        [(switch, "let defaultTargetIndex"), (Body(LK, "GetLinkedInstructionSize"), "caseCount * 2")],
        {pc: 0, count: 2**62},
        z.And(count >= 0, default > 2**63 - 1),
        {"mathematical_default_index": default},
        "The negative-count check admits positive counts whose key vector cannot fit in Int64. The linker also forms a linear size before checking the remaining cells.",
        "Require a complete header and bound count by the remaining payload divided by three before multiplying.",
    )
    traverse = Body(LK, "TraverseAndLink")
    width = Body(LK, "GetLinkedInstructionSize")
    require(
        traverse,
        "while (current < definition.Size())",
        "current + GetLinkedInstructionSize",
        "current = next",
    )
    step = int(grab(r"return (\d+) \+ definition.Get\(current \+ 1\) \} return 1", width)) + count
    finding(
        "Invalid path lengths can stop linker progress",
        [(width, "return 2 + definition.Get"), (traverse, "current = next"), (run, "pc += 2 + code.Get")],
        {pc: 0, n: 2, count: -2},
        z.And(pc < n, pc + step <= pc),
        {"next_pc": pc + step},
        "GETREF, STOREINREF and FIELD_TPL share this stride. The copy loop skips the negative-length payload and traversal can repeat the same opcode. Negative SYSCALL and CAPPLY counts similarly invalidate their strides.",
        "Reject negative lengths and require a strictly increasing next index within the definition.",
    )
    require(
        run,
        "while (pc >= 0 && pc < code.Size())",
        "if (expectsReturn && interpStack.ArgsSize() > 0)",
        "ValueToResult",
    )
    gate = Body(CE, "EvaluateInitializers")
    require(
        gate, "value.kind == InterpreterValueKind.IBOOL", "value.GetBool()", "diag.GetErrorCount() == errors"
    )
    success = z.And(z.Or(target < 0, target >= n), h > 0)
    finding(
        "A jump outside code can return a stale true value",
        [(run, "pc = code.Get(pc + 1)"), (run, "let result = if (expectsReturn"), (gate, "ISuccess(value)")],
        {n: 7, pc: 2, target: 8, h: 1},
        z.And(pc + 1 < n, target > n, success),
        {"fallthrough_success": success},
        "With expectsReturn enabled, BOOL true followed by a bad JUMP bypasses the intended terminal BOOL true and EXIT. A clean Boolean result alone cannot establish that the initializer sequence completed. This is a local linked-code state.",
        "Validate all control targets and require the designated completion PC before committing initializer results.",
    )
    enter = Body(VM, "EnterCall")
    require(enter, "CtrlPush", "StartStackFrame()")
    prefix = run.split("var pc =")[0]
    require(prefix, "ArgsClear()", "currentException = None", "pendingExceptionTarget = None")
    if "CtrlClear" in prefix or "RestoreStackFrame" in prefix:
        raise RuntimeError("recheck run reset")
    current = depth + enter.count("CtrlPush(") - arms["ABORT"].count("CtrlPop(")
    finding(
        "Interpreter reuse retains abandoned call frames",
        [(run, "interpStack.ArgsClear()"), (enter, "CtrlPush"), (run, "opCode == OpCode.ABORT")],
        {depth: 0},
        current > 0,
        {"depth_at_restart": current},
        "A nested interpreter failure can return IException directly. A second Run on the same object clears arguments but retains control frames and locals. A later RETURN can resume an earlier invocation. ArenaConstEval constructs a fresh interpreter for each sequence.",
        "Reset per-run control, environment and error state, or enforce single use explicitly.",
    )
    local = Body(ENV, "SetLocal")
    read = Body(ENV, "GetLocal")
    require(local, "basePointer + index", "if (realIndex < 0)", "localValues[realIndex]")
    require(read, "basePointer + index", "realIndex < 0 || realIndex >= localValues.size")
    real = bp + i
    finding(
        "Negative local offsets alias caller slots",
        [(local, "let realIndex"), (read, "let realIndex")],
        {bp: 1, i: -1, n: 2},
        z.And(real >= 0, real < n, real < bp),
        {"resolved_slot": real},
        "Both paths validate the absolute slot. A malformed local operand can select a slot below the active base pointer.",
        "Reject negative frame-relative indices before checked addition and constrain accesses to the declared frame.",
    )
    restore = Body(ENV, "RestoreStackFrameTo")
    require(
        restore,
        "newBasePointer > localValues.size",
        "while (localValues.size > basePointer)",
        "basePointer = newBasePointer",
    )
    finding(
        "Frame restoration accepts a base above the retained storage",
        [(restore, "if (newBasePointer"), (restore, "basePointer = newBasePointer")],
        {bp: 1, n: 2, target: 2},
        z.And(target >= 0, target <= n, bp < n, target > bp),
        {"retained_length": bp},
        "An invalid saved base passes the pre-trim length check and lies beyond the post-trim size. Valid nested calls save monotone bases.",
        "Require the saved base to be at most the current base before removing locals.",
    )
    arr = Body(VM, "PathElementIndex")
    pos = i + int(grab(r"return rawIndex \+ (\d+)", arr))
    finding(
        "Array path minus one reaches the length header",
        [
            (arr, "rawIndex +"),
            (Body(VM, "ReadValuePath"), "if (index"),
            (Body(VM, "WriteValuePath"), "if (finalIndex"),
            (Body(VM, "InterpretArrayGetUnchecked"), "GetInt() + 1"),
        ],
        {i: -1, n: 2},
        z.And(i < 0, pos >= 0, pos < n, pos == 0),
        {"physical_slot": pos},
        "For header-prefixed arrays the path conversion shifts before validating. Both read and write paths accept slot zero. The unchecked intrinsic has the same behavior if its caller violates the index precondition.",
        "Validate the logical element index against the payload length before adding one. Route intentional header access through a distinct operation.",
    )
    access = Body(ENV, "SetGlobal")
    require(access, "if (index < 0)", "EnsureGlobalSize(index + 1)")
    finding(
        "One-past arithmetic overflows before resizing",
        [
            (access, "EnsureGlobalSize"),
            (local, "EnsureLocalSize"),
            (Body(VM, "RawArrayInitByValue"), "size + 1"),
            (get, "index + 1 <"),
        ],
        {i: 2**63 - 1},
        z.And(i >= 0, i + 1 > 2**63 - 1),
        {"required_size": i + 1},
        "A nonnegative maximal Int64 passes the sign guard. Array length checks and two-cell reads also form the successor before establishing representability.",
        "Bound sizes by capacity before incrementing and use checked index arithmetic throughout.",
    )
    require(arms["ALLOCATE_STRUCT"], "while (fieldIdx < code.Get(pc + 1))", "fieldIdx++")
    if any("steps" in arms[k] for k in ["FRAME", "ALLOCATE_STRUCT", "ALLOCATE_CLASS"]):
        raise RuntimeError("recheck fuel")
    finding(
        "Allocation work can exceed remaining evaluation fuel",
        [
            (run, "while (fieldIdx < code.Get"),
            (run, "while (fieldIdx < fieldCount)"),
            (Body(ENV, "AllocateLocalVarsForFrame"), "while (idx < number)"),
            (access, "EnsureGlobalSize"),
        ],
        {steps: cap - 1, count: 2},
        z.And(steps < cap, count > cap - steps - 1),
        {"remaining_after_dispatch": cap - steps - 1, "loop_iterations": count},
        "Unlike raw-array allocation, struct, class and FRAME loops do not charge element work. Sparse local or global writes can also grow storage without a charge. The dispatch limit alone bounds neither allocation work nor total memory.",
        "Charge checked growth before entering allocation loops, including sparse writes, and reject negative field counts.",
    )
    mapper = Body(LK, "MapIndex")
    require(mapper, "oldIndex >= 0 && oldIndex < map.size", "return map[oldIndex]", "return oldIndex")
    require(Body(BC, "GetString"), 'return ""')
    mapped = z.If(z.And(i >= 0, i < n), -1, i)
    finding(
        "Unmapped pool indices can acquire unrelated meanings",
        [
            (mapper, "return oldIndex"),
            (Body(LK, "LinkInstructionArguments"), "MapIndex(stringMap"),
            (Body(BC, "GetString"), 'return ""'),
        ],
        {i: 0, n: 0, count: 1},
        z.And(i >= n, mapped >= 0, mapped < count),
        {"linked_index": mapped},
        "With an empty local pool and one previously linked string, the fallback resolves an invalid local reference to the other pool. An index still out of range becomes the empty string. Type and file mappings also use MapIndex.",
        "Return a checked mapping result and reject unmapped mandatory operands. Retain only documented optional sentinels.",
    )
    link = Body(LK, "LinkClass")
    require(
        link,
        "if (topBchir.ClassExists(classId))",
        "LinkClass(pkg, superName)",
        "topBchir.AddClass(classId, classInfo)",
    )
    known = z.Bool("published")
    finding(
        "Superclass linking can revisit an unfinished class",
        [
            (link, "if (topBchir.ClassExists"),
            (link, "LinkClass(pkg, superName)"),
            (link, "topBchir.AddClass("),
        ],
        {i: 1, n: 1, known: False},
        z.And(z.Not(known), i == n),
        {"recursive_id": n, "published_at_recursive_call": known},
        "With a self-parent serialized class, the recursive call precedes publication. ClassExists remains false for the same ID. This affects malformed metadata during linking, before interpreter fuel applies.",
        "Mark names in progress before walking superclasses and reject a back edge.",
    )
    subclass = Body(VM, "IsSubclass")
    require(
        subclass, "if (lhs == rhs)", "for (superClass in info.superClasses)", "IsSubclass(superClass, rhs)"
    )
    finding(
        "Cyclic superclass metadata admits recursion without a smaller state",
        [(subclass, "IsSubclass(superClass"), (Body(LK, "AddUniqueClassId"), "superClasses.add")],
        {i: 1, target: 2, n: 1},
        z.And(i != target, n == i, n != target),
        {"next_class": n},
        "For an already populated class table, a self-parent class with ID 1 and query class 2 recurs with the same arguments. The dispatch fuel and call-depth counters do not apply inside this helper. Normal acyclic class hierarchies exclude this case.",
        "Reject cyclic metadata or use a visited set in the subclass walk.",
    )
    report.extend(["## Constant evaluation and materialization", ""])
    seq = Body(CE, "Sequence")
    require(seq, "if (tuple && content.size !=", "elements.add(Convert", "Some(Emit")
    if "auxBits" in seq:
        raise RuntimeError("recheck varray")
    tuple_kind = z.Bool("tuple")
    accepted = z.Not(z.And(tuple_kind, n != 1))
    finding(
        "Fixed-array reconstruction omits the declared length",
        [(seq, "if (tuple && content.size"), (Body("ChirTypeArena", "GetVArrayTy"), "bits: size")],
        {tuple_kind: False, n: 1, count: 2},
        z.And(accepted, n != count),
        {"accepted": accepted},
        "An IARRAY with one convertible element passes Sequence for a VArray declared with two elements. Only tuple reconstruction checks arity.",
        "Compare VArray content length with the type’s auxBits before converting any elements.",
    )
    scalar = Body(CE, "Scalar")
    convert = Body(CE, "Convert")
    require(scalar, "case _ => if (val.kind == InterpreterValueKind.INULLPTR)", "LiteralKind.NULL")
    require(
        convert, "Scalar(ty, val)", "case TypeKind.TYPE_TUPLE => Sequence", "case TypeKind.TYPE_UNIT => Some"
    )
    kinds = {
        k: int(v)
        for k, v in re.findall(
            r"case InterpreterValueKind\.(\w+) => (\d+)", Body(IV, "InterpreterValueKindIndex")
        )
    }
    finding(
        "A null interpreter value bypasses tuple validation",
        [(scalar, "val.kind == InterpreterValueKind.INULLPTR"), (convert, "<- Scalar(ty, val)")],
        {i: kinds["INULLPTR"]},
        z.And(i == kinds["INULLPTR"], i != kinds["ITUPLE"]),
        {"expected_tuple_tag": z.IntVal(kinds["ITUPLE"])},
        "For a declared tuple, the nonnumeric fallback creates a NULL scalar before Convert reaches Sequence.",
        "Restrict null materialization to types with a null representation and check IUNIT explicitly.",
    )
    finding(
        "Unit materialization discards an incompatible value",
        [(convert, "case TypeKind.TYPE_UNIT =>")],
        {i: kinds["IBOOL"]},
        z.And(i != kinds["IUNIT"], i != kinds["INULLPTR"]),
        {"materialized_tag": z.IntVal(kinds["IUNIT"])},
        "A declared Unit with an incoming IBOOL misses Scalar. The unconditional Unit conversion then fabricates a successful result. This is a type-consistency gap for mismatched imported values.",
        "Require IUNIT in this arm or document and enforce the language conversion that permits discarding the input.",
    )
    string = Body(CE, "StringValue")
    require(
        string,
        "size < 0 || size >= data.size",
        "data[i + 1].kind != InterpreterValueKind.IUINT8",
        "String.fromUtf8Unchecked(bytes)",
    )
    finding(
        "String conversion trusts byte validity",
        [(string, "String.fromUtf8Unchecked"), (string, "if (size < 0")],
        {n: 2, count: 1, i: 255},
        z.And(count >= 0, count < n, i >= 128, i <= 255),
        {"valid_single_byte_utf8": i < 128},
        "With a valid header, offset zero, size one and a UInt8 payload of 0xff, all shape checks pass. A one-byte UTF-8 string requires ASCII. This requires inconsistent backing data.",
        "Use checked UTF-8 conversion when provenance is unknown and decline the fold on invalid data.",
    )
    literal = Body(VM, "InterpretString")
    equal = Body(UT, "Equals")
    require(literal, "AllocateValue(array)", "fields.add(pointer)", "MakeTuple(fields)")
    require(equal, "GetPointerIndex() != right.GetPointerIndex()", "!Equals(leftItems[idx], rightItems[idx])")
    finding(
        "Generic equality distinguishes separately allocated string tuples",
        [
            (literal, "AllocateValue(array)"),
            (Body(VM, "BinOp"), "IValUtils.Equals"),
            (equal, "GetPointerIndex() !="),
        ],
        {i: 0, n: 1},
        z.And(n == i + 1, i != n),
        {"tuple_pointer_equal": i == n},
        'Two executions of STRING for the same text (for example "a") allocate roots 0 and 1. Direct BIN_EQUAL falls through to structural tuple comparison and fails on the first field. The ISTRING branch compares text. This is a bytecode-level representation difference. Source string operators may call a library equality implementation instead.',
        "Normalize string representations for string equality, or reject direct tuple BIN_EQUAL when string-content semantics are required.",
    )
    finding(
        "An oversized byte count narrows in the string header",
        [(literal, "IUINT32, text.size"), (Body(IV, "NormalizeIntegerForKind"), "IUINT32 =>")],
        {n: 2**32},
        n % (2**32) != n,
        {"stored_length": n % (2**32)},
        "If a host string larger than UInt32 is admitted, the backing array uses the full size and the tuple length wraps. This is a representability boundary, without a claim that a source literal can reach this size.",
        "Reject lengths outside UInt32 or enforce the upper bound at the producer.",
    )
    report.extend(
        [
            "## AST lowering and closure conversion",
            "",
            "No concrete discrepancy was established in the inspected `translate` control-flow paths or in `opt/ArenaClosureConversion.cj` under the stated well-formed arena assumptions. Bounded traces do not establish correctness for all programs.",
            "",
        ]
    )


if __name__ == "__main__":
    replay()
    path = HERE / "FINDINGS.md"
    text = "\n".join(report)
    if sys.argv[1:] == ["--write"]:
        path.write_text(text)
    elif path.read_text() != text:
        raise RuntimeError("counterexample report drift")
    print(f"{total} source witnesses SAT")
