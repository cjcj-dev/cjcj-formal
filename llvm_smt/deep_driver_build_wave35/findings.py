"""SAT probes for production discrepancies. Excluded from proof and kill counts."""

import re

from z3 import And, Bool, BoolVal, If, Int, IntVal, Or, String, StringVal

from cli import act, defs, modes, opt, table, vals
from driver import d
from engine import I, expr, finding, need, one, tag

# Two aggressive requests: an explicit count followed by the bare alias.
a = act("parseJobs")
post = opt("RefactAggressiveParallelCompileOption")
need(defs, 'alias: "--apc", occurrence: Occurrence.SINGLE_OCCURRENCE')
need(opt("OccurrenceCheck"), "The last one is chosen.")
need(a, "opts.aggressiveParallelCompile = MaybeUInt64(count)")
bare = one(a, r"if \(arg.value.isEmpty\(\) && aggressive\) \{ (.*?) return handled")
num, jobs = I("firstAPC jobs")
hasCount = BoolVal("opts.aggressiveParallelCompile =" not in bare)
without = expr(one(bare, r"WithoutArg = (\w+)"))
preferCount = post.index("if (aggressiveParallelCompile.hasValue) { return }") < post.index(
    "if (aggressiveParallelCompileWithoutArg)"
)
effective = If(And(preferCount, hasCount), num, If(without, jobs, 0))
finding(
    "apc_last_occurrence",
    [num == 1, jobs == 4, effective != jobs],
    explicit=num,
    jobs=jobs,
    bare=without,
    result=effective,
)

# Check the closed list against the action decoder, independently of
# whether the extra spelling is intended to be exposed.
outputs = re.findall(r'value\("(\w+)"', one(vals, r"case OptionValueKind.OutputTypeList => (.*?) case "))
need(table("checkValue"), "if (item.value == value) { return true } } return false")
out = String("spelling")
inTable = Or(*[out == k for k in outputs])
handled = Or(*[out == k for k in modes])
finding("output_vocabulary", [handled, ~inTable], value=out, action=handled, table=inTable)


def diff(n, line=None):
    return d("DiffOpt", n, line)


probe = diff("HasDiffOptFlag")
need(d("Main", "RunDriverMain"), "if (HasDiffOptFlag(args))", "return RunDiffOpt(")
need(defs, 'OptionDefinition("--output", ID.OUTPUT_FILE, Kind.SEPARATED', 'alias: "-o"')
need(table("ParseArgs"), "arg.value = argsStrs[idx]")
operand = String("operand")
trigger = operand == one(probe, r'arg == "(.*?)"')
skip = operand == one(diff("DiffCompileArgs"), r'if \(args\[i\] == "([^"]+)"\) \{ continue')
partial = expr(
    one(table("ParseOptionArg"), r"let partial = (.*?) arg.argType"),
    {
        "arg.hasJoinedValue": BoolVal(False),
        "arg.info.GetKind()": tag("Kind.SEPARATED"),
        "joinedWithoutSpace": BoolVal(False),
    },
)
finding(
    "diff_operand",
    [partial, trigger, skip],
    outputName=operand,
    consumedAsValue=partial,
    dispatch=trigger,
    removed=skip,
)
copy = diff("CopyStdin")
got = Int("got")
breakRead = expr(copy.guard("got <="), {"got": got})
need(copy, "if (got <= 0) { break }", "return true }")
finding("diff_stdin", [got == -1, breakRead], read=got, breakAsEOF=breakRead)
# Test each signed arithmetic edge against the representable Int64 range.
maximum = 2**63 - 1
timeout = diff("ParseTimeout")
base = int(one(timeout, r"value = value \* (\d+)"))
prefix, digit = I("prefix digit")
seconds = prefix * base + digit
finding(
    "diff_decimal",
    [prefix == maximum // base, digit == 8, seconds > maximum],
    prefix=prefix,
    digit=digit,
    mathematicalSeconds=seconds,
)
run = diff("RunDiffExecutable")
factor = int(one(run, r"timeoutMs = timeoutSeconds \* (\d+)"))
sec = Int("seconds")
finding(
    "diff_milliseconds",
    [sec == maximum // factor + 1, sec * factor > maximum],
    seconds=sec,
    milliseconds=sec * factor,
)
# EINTR is 4 in the existing retry branch. On timeout no retry occurs.
block = one(run, r"if \(elapsed >= timeoutMs\) \{ (.*?) timedOut = true")
rc, errno = I("waitpid errno")
need(run, "reap >= 0 || CurrentWaitErrorNumber() != 4")
count = IntVal(block.count("waitpid("))
retry = BoolVal("continue" in block or "while" in block)
finding(
    "diff_timeout_reap",
    [rc == -1, errno == 4, count == 1, ~retry],
    result=rc,
    errno=errno,
    attempts=count,
    retry=retry,
)
report = diff("RunDiffOpt", 253)
need(
    report,
    "if (left.timedOut || right.timedOut)",
    "if (left.status != simulatedStatus)",
    "if (!report.isEmpty())",
    "return 0",
)
need(diff("FirstDifference"), 'if (index == limit && left.size == right.size) { return "" }')


def compare(codeA, codeB, textA, textB):
    # No simulation, identical stderr, no timeouts.
    mismatch = expr(report.guard("left.status"), {"left.status": codeA, "simulatedStatus": codeB})
    return If(Or(mismatch, textA != textB), 1, 0)


sentinel = int(one(run, r'if \(pid < 0\).*?return DiffRunResult\((-?\d+), "", "", false\)'))
pidA, pidB = I("pidA pidB")
statusA = If(pidA < 0, sentinel, 0)
statusB = If(pidB < 0, sentinel, 0)
empty = StringVal("")
result = compare(statusA, statusB, empty, empty)
finding(
    "diff_launch",
    [pidA == -1, pidB == -1, result == 0],
    leftPid=pidA,
    rightPid=pidB,
    leftCode=statusA,
    rightCode=statusB,
    exit=result,
)
failure = StringVal(one(diff("ReadText"), r'catch \(e: Exception\) \{ return "(.*?)"'))
badRead = Bool("readThrew")
textA = If(badRead, failure, StringVal("X"))
result = compare(IntVal(0), IntVal(0), textA, empty)
finding(
    "diff_capture",
    [badRead, result == 0],
    exception=badRead,
    observedLeft=textA,
    observedRight=empty,
    exit=result,
)
compileVariant = diff("CompileDiffVariant")
throws = Bool("throws")
closed = Or(~throws, BoolVal("finally" in compileVariant.split("diag.close()")[0]))
finding("diff_variant_close", [throws, ~closed], compileThrows=throws, diagnosticClosed=closed)


level = diff("DiffOptLevel")
fallback = StringVal(one(level, r'var level = "(.*?)"'))
recognized = re.findall(r'arg == "(-O\w)"', level)
chosen = If(Or(*[operand == item for item in recognized]), operand, fallback)
finding(
    "diff_level_operand",
    [partial, operand == "-Oz", chosen != fallback],
    outputName=operand,
    selected=chosen,
    expected=fallback,
)
