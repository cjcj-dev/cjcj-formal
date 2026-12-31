#!/usr/bin/env python3
"""Wave 26. Run from any cwd with Python 3 and z3-solver. Read-only."""

import ast
import hashlib
import json
import os
import re
from collections import Counter, deque
from itertools import permutations, product
from pathlib import Path

import z3 as z

ROOT = Path(os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj"))
MANIFEST = Path(__file__).with_name("anchors.json")
MAX32 = 2**32 - 1
sources, groups, used = {}, {}, set()
counts = Counter()
controls = set()


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def anchors():
    data = json.loads(MANIFEST.read_text())
    check(data["repo"] == "cjcj", "wrong repo")
    new = Counter()
    for a in data["anchors"]:
        path = Path(a["file"])
        check(a["repo"] == "cjcj" and re.fullmatch(r"packages/\w+/src/\w+\.cj", str(path)), path)
        raw = (ROOT / path).read_bytes()
        check(hashlib.sha256(raw).hexdigest() == a["sha256"], f"source drift at {path}")
        lines = raw.decode().splitlines()
        check(a["symbols"] and set(a["symbols"]) == set(a["lines"]), path)
        for symbol, line in a["lines"].items():
            decl = r"\b(?:func|let|class|struct|type|interface|enum) " + re.escape(symbol) + r"\b"
            check(re.search(decl, lines[line - 1].split("//")[0]), f"{path}:{line} {symbol}")
            counts["symbols"] += 1
        name = path.stem
        check(name not in sources, f"duplicate {path}")
        sources[name] = raw.decode()
        groups[name] = a["model"]
        if not a["previously_anchored"]:
            new[a["role"]] += 1
    check(
        new["implementation"] >= 65 and len(sources) >= 110 and counts["symbols"] >= 250,
        "incomplete manifest",
    )
    print(
        f"{len(sources)} files, {counts['symbols']} declarations verified, "
        f"{new['implementation']} new implementation files + {new['fixture']} new fixtures"
    )


def src(name, *ordered):
    """Check significant operations appear in order in the pinned source."""
    check(groups[name] == current, f"{name} mapped to wrong model")
    used.add(name)
    text = sources[name]
    start = 0
    for token in ordered:
        at = text.find(token, start)
        check(at >= 0, f"{name} missing or out of order: {token}")
        start = at + len(token)
    return text


def prove(name, pre, invariant, mutant=None):
    """Refute the negation. A control must violate the same contract under pre."""
    s = z.Solver()
    s.set(timeout=8000)
    s.add(pre)
    check(s.check() == z.sat, f"{name}: vacuous or unknown domain")
    for label, prop, required in [("proof", invariant, z.unsat), ("mutant", mutant, z.sat)]:
        if prop is None:
            continue
        s.push()
        s.add(z.Not(prop))
        result = s.check()
        if result != required:
            detail = s.model() if result == z.sat else s.reason_unknown()
            raise AssertionError(f"{name}: {label} got {result} {detail}")
        if label == "mutant":
            check(name not in controls, name)
            controls.add(name)
            print(f"  REJECT {name}  {str(s.model()).replace(chr(10), ' ')}")
        s.pop()
        counts[label] += 1


def explore(name, initial, transitions, invariant):
    """Reachability fixed point over a finite abstraction, checking every edge."""
    queue, seen = deque([initial]), {initial}
    edges = 0
    while queue:
        state = queue.popleft()
        check(invariant(state), (name, state))
        for nxt in transitions(state):
            edges += 1
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    check(len(seen) > 1 and edges >= len(seen) - 1, name)
    counts["machines"] += 1
    print(f"  {name}: {len(seen)} reachable states, {edges} transitions")
    return seen


def lowering():
    src(
        "ExprDispatcher",
        "ExprKind.CONSTANT",
        "HandleConstantExpression",
        "MajorKind()",
        "HandleUnaryExpression",
    )
    src(
        "ConstantExprDispatcher",
        "ResultType()",
        "CreateLiteralValue(chirConst.Operand(0), resultTy)",
        "LLVMNullValue",
    )
    src(
        "UnaryExprDispatcher",
        "OperandCount() == 0",
        "THROWING",
        "SATURATING",
        "CHECKED",
        "ExprKind.NEG",
        "IsInteger()",
        "GenerateOverflowUnary",
        "CreateUnaryTyped",
    )
    src("LogicalOpImpl", "OperandCount() < 2", "IsNothing()", "GetTrue()", "GetFalse()", "CreateFCmpUNE")
    src("IntLiteral", "bitness == 64u64", "UInt64(UInt8(value))", "Int64(Int8(value))")
    # Paths 0=null, 1=literal, 2=overflow helper, 3=ordinary unary, 4=comparison.
    k, n = z.Ints("kind operands")
    ty, integer, neg, guarded = z.Bools("typed integer neg guarded")
    route = z.If(
        k == 0,
        z.If(ty, 1, 0),
        z.If(k == 1, z.If(n == 0, 0, z.If(z.And(ty, integer, neg, guarded), 2, 3)), z.If(n < 2, 0, 4)),
    )
    prove(
        "typed constants and operand guards",
        z.And(k >= 0, k <= 2, n >= 0),
        z.And(
            (route == 0) == z.Or(z.And(k == 0, z.Not(ty)), z.And(k != 0, n < k)),
            (route == 2) == z.And(k == 1, n > 0, ty, integer, neg, guarded),
        ),
    )
    x, y = z.FPs("x y", z.Float32())
    une = z.Or(z.fpIsNaN(x), z.fpIsNaN(y), z.fpLT(x, y), z.fpGT(x, y))
    prove(
        "float != must be unordered",
        True,
        une == z.Not(z.fpEQ(x, y)),
        z.Or(z.fpLT(x, y), z.fpGT(x, y)) == z.Not(z.fpEQ(x, y)),
    )
    scalar = z.BitVec("rune", 32)
    rune = src(
        "RuneParse",
        "NextRuneExpr(raw, 2",
        "NextRuneExpr(load, 1",
        "TryEmitRuneParse",
        "EXHAUSTIVE_ASSOCIATED_OPTION_LIKE_NONREF",
        "IsAntiOptionLike()",
        "CreateZExtOrTrunc",
    )
    zero, limit = map(int, re.findall(r"ir.GetInt32\((\d+)\)", rune))
    digit = scalar - zero
    good = z.And(z.UGE(scalar, 48), z.ULE(scalar, 57))
    prove(
        "signed digit comparison",
        z.And(z.ULE(scalar, 0x10FFFF), z.Or(z.ULT(scalar, 0xD800), z.UGT(scalar, 0xDFFF))),
        z.And(
            z.ULE(digit, limit) == good, z.Implies(good, z.ZeroExt(24, z.Extract(7, 0, digit)) == digit)
        ),
        (digit <= limit) == good,
    )
    intr = src(
        "IntrinsicsDispatcher",
        "IsMathIntrinsic(kind)",
        "func GenerateArrayIndex",
        "args.size < 2",
        "args.size >= 3",
        "CallArrayIntrinsicSet",
        "CallArrayIntrinsicGet",
    )
    names = re.findall(r"IntrinsicKind\.(\w+)", intr.split("func IsMathIntrinsic(")[1].split("}")[0])
    ir = src(
        "IRBuilderIntrinsic",
        "func CallMathIntrinsics",
        "POWI",
        "parameters.size == 2",
        "LLVMTypeOf(parameters[1])",
        "IntrinsicKind.ABS",
        "parameters.add(GetFalse())",
        "func CallIntrinsicForUninitialized",
        "CreateRunTimeInvalidGenericParamException",
        "CreateUnreachable",
    )
    mapping = dict(re.findall(r'case IntrinsicKind\.(\w+) => Some\("(llvm\.\w+)"\)', ir))
    check(
        len(set(names)) == 16 and all(mapping[key] == "llvm." + key.lower() for key in names),
        "math lowering",
    )
    for key in names:
        inputs = 2 if key in ("POW", "POWI") else 1
        signature = (inputs + (key == "ABS"), 1 + (key == "POWI"))
        check(signature == {"ABS": (2, 1), "POW": (2, 1), "POWI": (2, 2)}.get(key, (1, 1)), key)
    src(
        "IRBuilderIntrinsic",
        "func CallIntrinsicFuncRefEq",
        "parameters.size == 2",
        "GetRealUUIDForAutoEnvClass(parameters[0]",
        "GetRealUUIDForAutoEnvClass(parameters[1]",
        "CreateICmp(LLVMIntPredicate.EQ, realUUID0, realUUID1",
    )
    for width in (8, 16, 32, 64):
        v = z.BitVec("integer64", 64)
        low = z.Extract(width - 1, 0, v)
        absolute = z.If(low < 0, -low, low)  # llvm.abs(x, false) retains INT_MIN
        prove(
            f"wrapping and abs i{width}",
            True,
            z.And(
                z.Extract(width - 1, 0, -v) == -low,
                z.Extract(width - 1, 0, z.SignExt(64 - width, low)) == low,
                (absolute < 0) == (low == 1 << (width - 1)),
            ),
        )
    arr = z.Bool("array")
    op = z.If(z.Or(n < 2, z.Not(arr)), 0, z.If(n >= 3, 2, 1))
    prove(
        "array get/set arity",
        n >= 0,
        z.And((op == 1) == z.And(arr, n == 2), (op == 2) == z.And(arr, n > 2)),
    )
    nothing, ref = z.Bools("nothing ref")
    # Generic zero value branches to exception before classifying the type.
    path = z.If(nothing, -1, z.If(ref, 0, 1))
    prove(
        "generic Nothing has no join edge",
        True,
        (path >= 0) == z.Not(nothing),
        (z.If(nothing, 1, path) >= 0) == z.Not(nothing),
    )


def closures():
    src(
        "OtherExprDispatcher",
        "func HandleOthersExpression",
        "ExprKind.LAMBDA",
        "GenerateLambdaExpression",
    )
    src("LambdaImpl", "throw IllegalStateException", "ClosureConversion")
    src(
        "SpawnExprImpl",
        "GenerateSpawnWithExecuteFuture",
        "GenerateSpawnWithExecuteClosure",
        "CallSpawnIntrinsic(futureObj",
        "SetFutureRuntimeThreadHandle",
        "CallSpawnIntrinsic(closureObj",
        "threadCtx, false",
        "Some(futureTypeInfo)",
        "GenerateCheckSpawnResult",
    )
    # Residual lambdas trap. Only future receivers get a handle write.
    raw, closure, has_ty, execute, success = z.Bools("lambda closure result_type execute success")
    call = z.And(z.Not(raw), z.If(closure, has_ty, execute))
    write = z.And(call, success, z.Not(closure))
    pass_ti = z.And(call, closure)
    prove(
        "closure handle ownership",
        True,
        z.And(
            z.Implies(raw, z.Not(call)),
            z.Implies(pass_ti, z.And(has_ty, z.Not(write))),
            write == z.And(z.Not(raw), z.Not(closure), execute, success),
        ),
        z.Implies(pass_ti, z.Not(z.And(call, success))),
    )
    src(
        "ASTCasting",
        "func IsClassLikeTy",
        "TYPE_CLASS || ty.kind == TypeKind.TYPE_INTERFACE",
        "func IsArrayTy",
    )
    src(
        "ReferenceType",
        "IsReferenceType(elemTy) && !elemTy.IsCoreOptionType()",
        "ty.IsClassLike() || ty.IsArray()",
    )
    src(
        "TypeCastImpl",
        "func EmitBoxExpression",
        "GenerateGenericTypeCast",
        "sourceCGType.IsReference()",
        "sourceCGType.GetSize().isSome()",
        "GetPayloadFromObject",
        "GCWriteStrength.STRONG",
        "IsInterface()",
        "CallIntrinsicAssignGeneric",
        "func EmitUnBoxExpression",
        "targetCGType.IsReference()",
        "targetTy.IsRef()",
        "GetPayloadFromObject",
        "unbox.value",
    )
    # Fixed-size, non-generic, non-ref-wrapper case. Model payload storage as a heap array.
    kind, depth, obj, other, value = z.Ints("base_kind option_depth object other value")
    heap = z.Array("payload", z.IntSort(), z.IntSort())
    base = z.Or(kind == 0, kind == 1, kind == 2)  # class/interface/array
    ref = z.If(depth == 0, base, z.And(depth == 1, base))
    after = z.If(ref, heap, z.Store(heap, obj, value))
    boxed = z.If(ref, value, obj)
    unboxed = z.If(ref, boxed, after[boxed])
    prove(
        "payload store omitted",
        z.And(depth >= 0, kind >= 0, obj != other),
        z.And(unboxed == value, after[other] == heap[other], z.Implies(depth > 1, z.Not(ref))),
        z.If(ref, boxed, heap[boxed]) == value,
    )
    src(
        "InterfaceExtensionDef",
        "NeedGenerateFnForGenericType",
        "!HasRepeatedTypeArgIds",
        "func CheckGenericParams",
        "values.size <= 1",
        "values[idx], values[idx + 1]",
        "func GenerateOuterTiFn",
        "IsPureAbstract()",
        "LLVMConstNull",
    )
    # Each wrapper unwraps via the managed payload slot. Model acyclic chains
    # by their remaining depth and terminal UUID. Prove the loop rank decreases.
    src(
        "IRBuilderTypeInfo",
        "func GetRealUUIDForAutoEnvClass",
        "CJ_MCC_IsWrapperClassForAutoEnv",
        "GetPayloadFromObject(newObj1)",
        "GetInt32(2)",
        "CallGCRead",
        "CreateStore(loadInst, newObjPtr)",
        "CreateBr(judgeBB)",
        "GetUUIDFromTypeInfo(GetTypeInfoFromObject(newObj2))",
    )
    depth, uuid, wrapper_uuid = z.Ints("depth underlying_uuid wrapper_uuid")
    prove("wrapper traversal rank", depth > 0, z.And(depth - 1 >= 0, depth - 1 < depth))
    # A single wrapper and its payload must compare equal even when their class UUIDs differ.
    wrapped, leaf = z.Ints("wrapper leaf")
    uuids = z.Array("uuids", z.IntSort(), z.IntSort())
    uuids = z.Store(z.Store(uuids, leaf, uuid), wrapped, wrapper_uuid)
    payload = z.Store(z.Array("links", z.IntSort(), z.IntSort()), wrapped, leaf)
    prove(
        "function identity uses terminal UUID",
        wrapped != leaf,
        uuids[payload[wrapped]] == uuids[leaf],
        uuids[wrapped] == uuids[leaf],
    )
    src(
        "TypeCastImpl",
        "func GenerateGenericTypeCast",
        "sourceTy.IsGeneric() && targetTy.IsGeneric()",
        "IsGenericRef(targetTy)",
        "CreateStore(sourceValue, result)",
        "IsGenericRef(sourceTy)",
        "CreateLoad(targetCGType.GetLLVMType(), sourceValue)",
        "GetPayloadFromObject(sourceValue)",
        "CallIntrinsicAllocaGeneric",
        "GetPayloadFromObject(temp)",
        "GCWriteStrength.STRONG",
    )
    address = z.Int("generic_reference")
    generic_ref = z.Store(heap, address, boxed)
    prove("generic ref preserves boxed identity", True, generic_ref[address] == boxed)
    src("IRBuilderTypeInfo", "chirArgIdx + 1 == chirArgNum", "{ 0 } else { chirArgIdx + 1 }")
    tests = src(
        "ExtensionPredicateArity_test",
        "HasRepeatedTypeArgIds(distinct), false",
        "HasRepeatedTypeArgIds(repeated), true",
    )
    i, n = z.Ints("arg arity")
    rotate = lambda j, size: z.If(j + 1 == size, 0, j + 1)
    slot = rotate(i, n)

    def invertible(s):
        return z.And(s >= 0, s < n, z.If(s == 0, n - 1, s - 1) == i)

    prove("return slot rotation", z.And(i >= 0, i < n), invertible(slot), invertible(i))
    examples = re.findall(r"GetRuntimeFuncTypeArgIndex\((\d+), (\d+)\), (\d+)", tests)
    check(
        len(examples) == 4 and all((int(a) + 1) % int(b) == int(c) for a, b, c in examples),
        "slot vectors",
    )
    a, b, c, d = z.Ints("ti0 ti1 ti2 ti3")
    same = z.And(a == b, a == c, a == d)
    prove(
        "missing generic equality",
        True,
        z.And(a == b, b == c, c == d) == same,
        z.And(a == b, c == d) == same,
    )
    src(
        "MonoItem",
        "RecordResolvedMethod",
        "ref.objectId, subst, snapshot: true",
        "FindResolvedMethod",
        "ref.objectId, subst",
        "RecordCallee",
        "node.objectId, subst, snapshot: true",
    )
    table = z.Array("methods", z.IntSort(), z.ArraySort(z.IntSort(), z.IntSort()))
    updated = z.Store(table[a], b, c)
    prove(
        "specialization isolation",
        b != d,
        z.And(updated[b] == c, updated[d] == table[a][d]),
        c == table[a][d],
    )


def locality():
    src(
        "CallerLocality",
        "functions.size <= 2",
        "SortedCallerLocalityFunctions",
        "incoming.add",
        "IsCallerLocalityRoot",
        "visited.add(id)",
        "result.add(fn)",
        "stack.add(next[index])",
        "for (root in roots)",
        "!visited.contains(fn.id)",
    )
    src(
        "CallerLocality_test",
        "caller.GetIdentifierWithoutPrefix(), callee.GetIdentifierWithoutPrefix()",
        "mutualRecursionTerminatesAndKeepsEveryFunction",
        "ordered.size, 3",
    )
    # Sorted node IDs stand for (name,id) ranks. Include self loops, cycles, and all root masks.
    nodes = range(3)
    for mask in range(512):
        adj = [[j for j in nodes if mask & (1 << (3 * i + j))] for i in nodes]
        for public in range(8):
            roots = [i for i in nodes if public & (1 << i) or all(i not in row for row in adj)]
            order = []
            for start in roots + list(nodes):
                stack = [start]
                while stack:
                    v = stack.pop()
                    if v not in order:
                        order.append(v)
                        stack.extend(reversed(adj[v]))
            check(sorted(order) == list(nodes), "DFS lost or duplicated a function")
            if mask == 8 and not public:
                check(order == [1, 0, 2], "caller adjacency")
    print("  DFS: 4096 graph/root combinations")


def targets():
    backend = src(
        "CJNATIVEBackend",
        "target.IsWasm()",
        "OSType.LINUX",
        "EnvironmentType.OHOS",
        "EnvironmentType.ANDROID",
        "EnvironmentType.GNU",
        "EnvironmentType.NOT_AVAILABLE",
        "OSType.WINDOWS",
        "EnvironmentType.GNU",
        "OSType.DARWIN",
        "OSType.IOS",
    )
    chains = re.findall(r"TC = (\w+)_CJNATIVE\(", backend)
    check(chains == ["Wasm", "Ohos", "Android", "Linux", "MinGW", "Darwin", "IOS"], "toolchain branches")
    # OS Linux, Windows, Darwin, iOS, unknown. Environment OHOS, Android, GNU, absent, other.
    os_id, env = z.Ints("os env")
    wasm = z.Bool("wasm")
    domain = z.And(os_id >= 0, os_id <= 4, env >= 0, env <= 4)
    linux = z.If(env == 0, 1, z.If(env == 1, 2, z.If(env <= 3, 3, -1)))
    native = z.If(
        os_id == 0,
        linux,
        z.If(os_id == 1, z.If(env == 2, 4, -1), z.If(os_id == 2, 5, z.If(os_id == 3, 6, -1))),
    )
    choice = z.If(wasm, 0, native)
    rules = [wasm] + [
        z.And(z.Not(wasm), cond)
        for cond in (
            z.And(os_id == 0, env == 0),
            z.And(os_id == 0, env == 1),
            z.And(os_id == 0, z.Or(env == 2, env == 3)),
            z.And(os_id == 1, env == 2),
            os_id == 2,
            os_id == 3,
        )
    ]

    def contract(tc):
        return z.And((tc == -1) == z.Not(z.Or(rules)), *[(tc == i) == r for i, r in enumerate(rules)])

    prove(
        "target triple priority",
        domain,
        contract(choice),
        contract(z.If(wasm, z.If(os_id == 0, linux, 0), native)),
    )
    link = src(
        "ToolChain", "func GetDynamicLinkerPath", "EnvironmentType.OHOS", "EnvironmentType.ANDROID"
    )
    paths = re.findall(r'"(/[^"]+)"', link.split("func GetDynamicLinkerPath")[1].split('return ""')[0])
    check(
        paths
        == [f"/lib/ld-musl-{a}.so.1" for a in ("aarch64", "arm", "x86_64")]
        + [
            "/system/bin/linker",
            "/system/bin/linker64",
            "/lib64/ld-linux-x86-64.so.2",
            "/lib/ld-linux-aarch64.so.1",
            "/lib/ld-linux.so.3",
        ],
        "Linux family interpreters",
    )
    src(
        "DriverOptions",
        "func CheckTargetCPUOption",
        'value == "generic"',
        "AARCH64 || target.arch == ArchType.ARM64",
        'value == "native"',
        "target.arch == host.arch",
        "AARCH64_TARGET_CPUS.contains",
        "X86_64_TARGET_CPUS.contains",
    )
    src(
        "MachO",
        "func GetTargetArchString",
        "ArchType.AARCH64",
        "ArchType.ARM64",
        'return "arm64"',
        'return "x86_64"',
    )
    cpus = src("TargetCPUs")
    x86, arm = [
        re.findall(r'"([^"]+)"', block)
        for block in re.findall(r"Array<String> = \[(.*?)\]", cpus, re.DOTALL)
    ]
    check(
        len(x86) == len(set(x86)) and len(arm) == len(set(arm)) and set(x86) & set(arm) == {"generic"},
        "ambiguous architecture-specific CPU",
    )
    for cpu in set(x86 + arm) - {"generic"}:
        allowed = {
            arch
            for arch in ("AARCH64", "ARM64", "X86_64", "ARM32")
            if (arch in ("AARCH64", "ARM64") and cpu in arm) or (arch == "X86_64" and cpu in x86)
        }
        check(allowed == ({"X86_64"} if cpu in x86 else {"AARCH64", "ARM64"}), cpu)
    options = src(
        "ToolOptions",
        "func GetPassPluginFileName",
        "OSType.WINDOWS",
        '".dll"',
        "OSType.DARWIN",
        '".dylib"',
        '".so"',
        "func GetLTOPostlinkPipeline",
    )
    mac = src(
        "Darwin_CJNATIVE",
        '"-platform_version"',
        '"macos"',
        "DARWIN_DEFAULT_DEPLOYMENT_VERSION",
        "GetPassPluginFileName(driverOptions.host.os)",
        "item != postlinkPipeline",
        "GenerateStaticLibObjects(objFiles)",
        "MakeSingleToolBatch(removeArchive)",
        "MakeSingleToolBatch(archiveTool)",
        "func GenerateLinkingTool",
        "IsLTOEnabled()",
        "!driverOptions.IsFullLTOEnabled()",
        '"-cache_path_lto"',
        '"-dylib"',
        '"-arch"',
        '"-syslibroot"',
        '"-install_name"',
        '"-pie"',
    )
    src(
        "Utils",
        'pair.key == "Version"',
        "return Some(pair.valueStr[0])",
        "func PrepareArchiveOutput",
        "FileUtil.IsDir(path)",
        "FileUtil.FileExist(path) && !FileUtil.Remove(path)",
    )
    src(
        "Archive_output_test",
        "old LTO archive",
        'commands[1][0].GetName(), "RemoveFile"',
        "FileUtil.FileExist(output), false",
    )
    hosts = dict(
        re.findall(
            r'\(OSType\.(\w+), "(\.\w+)"\)',
            src("MachO_cross_host_test")
            .split("func LtoPassPluginFollowsTheHost")[1]
            .split("@TestCase")[0],
        )
    )
    check(hosts == {"WINDOWS": ".dll", "DARWIN": ".dylib", "LINUX": ".so"}, "host matrix")
    levels = dict(
        re.findall(
            r'case OptimizationLevel\.(\w+) => "(\w+)"',
            options.split("func GetLTOPostlinkPipeline")[1].split("return (if")[0],
        )
    )
    tests = src("LTO_postlink_test", "PipelineKeepsTheLtoModeAndLevel", "disableBackendOpt = true")
    check(
        len(levels) == 6
        and all(f'OptimizationLevel.{key}, "<{val}>"' in tests for key, val in levels.items()),
        "LTO levels",
    )
    for mode in ("thinlto", "lto"):
        check(f"cangjie-{mode}-postlink<" in options and f'cangjie-{mode}-postlink"' in tests, mode)
    check('sysroot.isEmpty()) { "/" }' in mac, "root fallback")
    host = z.Int("host_os")

    def suffix(system):
        return z.If(system == 1, 1, z.If(system == 2, 2, 0))  # DLL, dylib, ELF

    expected = z.If(host == 0, 0, z.If(host == 1, 1, 2))
    prove(
        "host plugin for Darwin target",
        z.And(host >= 0, host <= 2),
        suffix(host) == expected,
        suffix(2) == expected,
    )
    enabled, full, shared, strip = z.Bools("lto full shared strip")
    cache = z.And(enabled, z.Not(full))
    install, pie = z.And(shared, strip), z.Not(shared)
    prove(
        "Darwin full LTO cache",
        z.Implies(full, enabled),
        z.And(z.Not(z.And(cache, full)), z.Or(full, cache) == enabled, z.Implies(install, z.Not(pie))),
        z.Not(z.And(enabled, full)),
    )

    # State records successful LTO, old archive removal, and new archive creation.
    def steps(state):
        lto, removed, archived, failed = state
        if failed or archived:
            return
        yield lto, removed, archived, True
        if not lto:
            yield True, False, False, False
        elif not removed:
            yield True, True, False, False
        else:
            yield True, True, True, False

    states = explore(
        "Darwin LTO archive", (False,) * 4, steps, lambda s: (not s[2] or s[1]) and (not s[1] or s[0])
    )
    check((True, True, True, False) in states, "archive unreachable")
    directory, exists, removed = z.Bools("directory exists removed")
    ready = z.If(directory, False, z.Not(z.And(exists, z.Not(removed))))
    prove("archive preparation", True, ready == z.And(z.Not(directory), z.Or(z.Not(exists), removed)))


def windows():
    src(
        "WindowsEntry",
        "count <= 0",
        "length == 0u32 || length >= 32768u32",
        "attributes == 0xffffffffu32",
        "attributes & 0x10u32",
        "written != bytes",
        'candidate + ".exe"',
        "return FindWindowsEntry(argv0)",
        '"PATH"',
    )
    length = z.Int("length")
    flags = z.BitVec("attributes", 32)
    accepted = z.And(length != 0, length < 32768, flags != MAX32, flags & 16 == 0)
    prove(
        "full path has terminator space",
        length >= 0,
        z.Implies(accepted, z.And(length + 1 <= 32768, z.Extract(4, 4, flags) == 0)),
    )
    rsp = src(
        "WindowsResponseFile",
        "commandLength >= WINDOWS_LINKER_RSP_THRESHOLD",
        "2 * backslashes + 1",
        "0..(2 * backslashes)",
        "for (i in 1..arguments.size)",
        "CreateResponseFile(body)",
        "return direct",
    )
    threshold = int(re.search(r"THRESHOLD: Int64 = (\d+)", rsp)[1])
    tools = set(re.findall(r'name == "([^"]+)"', rsp))
    tests = src(
        "WindowsResponseFile_test",
        "CrtEscapingPreservesArgumentBoundaries",
        "OnlyTheWindowsLinkerUsesTheSizeFallback",
    )
    vectors = re.findall(r'WindowsLinkerNeedsResponseFile\(("[^"]+"), (\d+)\), (true|false)', tests)
    check(len(vectors) == 11, "Windows boundary vectors")
    for program, n, expected in vectors:
        name = json.loads(program).replace("\\", "/").split("/")[-1].lower()
        check((int(n) >= threshold and name in tools) == (expected == "true"), name)
    slashes, argc, i = z.Ints("slashes argc rsp_index")
    quote = z.Bool("literal_quote")
    encoded = 2 * slashes + z.If(quote, 1, 0)

    def roundtrip(k):
        return z.And(k / 2 == slashes, (k % 2 == 1) == quote)

    prove(
        "CRT trailing slash doubling",
        slashes >= 0,
        roundtrip(encoded),
        roundtrip(z.If(quote, encoded, slashes)),
    )
    prove(
        "response excludes argv zero", z.And(i >= 0, i < argc - 1), z.And(i + 1 > 0, i + 1 < argc), i > 0
    )


def wasm():
    export = src(
        "WasmExportVerify",
        "func VerifyWasmFunctionExports",
        "kind != WASM_EXPORT_KIND_FUNC",
        "failures.add(symbol)",
    )
    pack = src(
        "WasmJsProviderPackager",
        "func RuntimeFeatures",
        'if (stackSwitching) { "jspi\tstack-switching" }'.replace("\t", "\\t"),
    )
    readers = [
        text.split("func " + fn + "(")[1].split("\n}")[0]
        for text, fn in [(export, "readExportUleb128"), (pack, "readWasmUleb128")]
    ]
    check(readers[0] == readers[1] and "shift == 28 && (b & 0xF0) != 0" in readers[0], "ULEB readers")
    w = z.BitVec("wasm_word", 32)
    decoded = z.BitVecVal(0, 32)
    for shift in range(0, 35, 7):
        byte = (z.LShR(w, shift) & 127) | (128 if shift < 28 else 0)
        decoded = decoded | ((byte & 127) << shift)
    prove("ULEB32 five-byte encoding", True, z.And(decoded == w, byte & 240 == 0))
    b = z.BitVec("last", 8)
    prove(
        "ULEB32 final byte overflow",
        True,
        (b & 240 == 0) == z.ULT(b, 16),
        (b & 128 == 0) == z.ULT(b, 16),
    )
    src(
        "WasmExportVerify_test",
        'missing, ["cjw_demo_greet", "cjw_demo_format"]',
        "rejectsNonFunctionExportKind",
        "failures.size, 2",
    )
    kind = z.Int("export_kind")  # -1 means missing
    fail = z.If(kind < 0, True, kind != 0)
    prove(
        "non-function export",
        z.And(kind >= -1, kind <= 4),
        fail == (kind != 0),
        (kind < 0) == (kind != 0),
    )
    src(
        "WasmJsDependencies",
        "old == declaration",
        "flags.add(all: record.features)",
        'row[0] == "features" || row[0] == "module"',
        'primary.rows where row[0] == "module"',
    )
    features, dep = z.BitVecs("features dependency", 8)
    jspi, switching = z.Bools("jspi switching")
    merged = (
        features
        | dep
        | z.If(switching, z.BitVecVal(3, 8), z.If(jspi, z.BitVecVal(1, 8), z.BitVecVal(0, 8)))
    )
    prove(
        "runtime features preserve dependencies",
        True,
        z.And(
            merged & dep == dep, z.Implies(switching, merged & 3 == 3), z.Implies(jspi, merged & 1 == 1)
        ),
    )
    dts = src(
        "WasmJsDtsGenerator",
        'case "Int64" | "UInt64" => "bigint"',
        'case "Option" => ts(jsInner(t), input: input)',
    )
    check(
        'case "Array" => if (input) { "Uint8Array | ArrayBuffer" } else { "Uint8Array" }' in dts,
        "array direction",
    )
    options = src("WasmJsAnnotationInfo")
    defaults = dict(re.findall(r"public var (\w+): [^=\n]+ = (\w+)", options))
    check(
        {k for k, v in defaults.items() if v == "None"} == {"name", "moduleName", "globalObject"}
        and {k for k, v in defaults.items() if v == "false"}
        == {"property", "getter", "setter", "ignore", "isAsync"},
        "absent annotations must not opt into async or property export",
    )


def revision():
    src(
        "RevisionTable",
        "old.value != value",
        "old.changedAt = revision",
        "func CanReuse",
        "memo.verifiedAt == revision",
        "ChangedAt(dependency) > memo.verifiedAt",
        "func Publish",
        "memo.verifiedAt == 0u64 || memo.value != value",
        "func Evaluate",
        "depChangedAt > memo.verifiedAt",
        "memo.reads = reader.ReadLog()",
    )
    src(
        "RevisionTable_test",
        'SetInput("source", 10u64)',
        "value % 2u64",
        'SetInput("source", 12u64)',
        'ComputeCount("root"), 1',
        'SetInput("source", 4u64)',
        'ComputeCount("root"), 2',
    )
    src(
        "ASTCacheCalculator",
        "assembly.templates.size",
        "assembly.optionsMask",
        "GetTrimmedPath",
        "globalAsm-v1",
        "fileQueries.BeginRevision()",
        "HasUniqueFileNames(pkg.files)",
        "fileQueries.SetInput",
        "fileQueries.CanReuse",
        "results[missIndex].get()",
        "fileQueries.Publish",
        "missIndex++",
        "MergeFileResult(result)",
        "func WalkFileWithMemo",
        "fileQueries.SetInput",
        "fileQueries.Query",
        "decl.hashCode()",
        "BodyHash",
        "SigHash",
        "SrcUseHash",
        "members.size",
        "func FileRevisionFingerprint",
        "HashSpecs",
        "file.hashCode()",
        "GlobalAsmFingerprint",
        "HashDeclForRevision",
        "file.decls.size",
    )
    src(
        "ASTCacheCalculator_test",
        "parallelWalkMatchesSerialDeterministically",
        "duplicateFileNameFallsBack",
        "repeatedWalkReusesUnchangedFileResults",
        "calculator.fileMap.size, 6",
    )
    # One stable query function per key. Fresh input snapshot before the first read each revision.
    t, v, old_stamp, old, new = z.Ints("revision verified changed old new")
    pre = z.And(
        0 < old_stamp, old_stamp <= v, v < t, t < 2**64, old >= 0, new >= 0, old < 2**64, new < 2**64
    )
    changed = z.If(old == new, old_stamp, t)
    reuse = z.Not(changed > v)
    prove("input invalidation", pre, reuse == (old == new), (old_stamp <= v) == (old == new))
    mid = z.If(reuse, old % 2, new % 2)
    mid_stamp = z.If(mid == old % 2, old_stamp, t)
    rerun = mid_stamp > v
    root = z.If(rerun, mid + 100, old % 2 + 100)
    prove(
        "early cutoff on equal intermediate",
        pre,
        z.And(root == new % 2 + 100, rerun == (new % 2 != old % 2)),
        (changed > v) == (new % 2 != old % 2),
    )

    # Quotient revision timestamps by the only observable relation, changed since last read.
    def transitions(s):
        x, cached_x, parity, result, dirty = s
        for nxt in range(4):  # another immutable revision, possibly skipped by the reader
            yield nxt, cached_x, parity, result, dirty or nxt != x
        p = x % 2 if dirty else parity
        yield x, x, p, (p + 100 if p != parity else result), False

    explore(
        "lazy revision chain",
        (0, 0, 0, 100, False),
        transitions,
        lambda s: s[2] == s[1] % 2 and s[3] == s[2] + 100 and (s[4] or s[0] == s[1]),
    )
    for hits in product((False, True), repeat=6):
        misses = [i for i, hit in enumerate(hits) if not hit]
        for schedule in permutations(misses):
            results = [None] * len(misses)
            for file in schedule:
                results[misses.index(file)] = file
            cursor = iter(results)
            check(
                [i if h else next(cursor) for i, h in enumerate(hits)] == list(range(6)),
                "merge by completion",
            )
    src(
        "ASTDiff",
        "return sig || srcUse || body",
        "change.instVar",
        "change.virtFun",
        "func CommonCompare",
        "left.sigHash != right.sigHash",
        "left.srcUse != right.srcUse",
        "left.bodyHash != right.bodyHash",
        "ASTKind.BUILTIN_DECL",
        "ASTKind.GLOBAL_ASM_DECL",
        "ret.commons[decl]",
    )
    src(
        "ASTDiff_test",
        "BUILTIN_DECL, 1u64",
        "GLOBAL_ASM_DECL, 3u64",
        "BUILTIN_DECL, 2u64",
        "GLOBAL_ASM_DECL, 4u64",
    )
    f, g = z.BitVecs("previous_fields current_fields", 192)
    diffs = [z.Extract(i + 63, i, f) != z.Extract(i + 63, i, g) for i in (0, 64, 128)]
    prove("common change drops body", True, z.Or(diffs) == (f != g), z.Or(diffs[:2]) == (f != g))
    mangle = src(
        "CachedMangleMap",
        "func UpdateImportedInlineDeclsMangle",
        "importedInlineDecls.clear()",
        "importedInlineDecls.add(decl.mangledName)",
    )
    fields = set(re.findall(r"let (\w+): HashSet", mangle))
    check(
        len(fields) == 4
        and set(re.findall(r"(\w+)\.clear\(\)", mangle.split("func Clear")[1].split("}")[0])) == fields,
        "stale mangles after clear",
    )
    states = src("SrcCodeCacheInfo", "var state: SrcCodeChangeState = SrcCodeChangeState.ADDED")
    check(
        dict(re.findall(r"case SrcCodeChangeState\.(\w+) => (\d)", states))
        == {"UNCHANGED": "0", "CHANGED": "1", "ADDED": "2", "DELETED": "3"},
        "change state aliases",
    )
    src(
        "SourceText",
        'return (true, text, "")',
        'return (false, "", failedReason.value)',
        "for (token in lexer.GetTokens())",
        "out.add(token)",
    )
    # Integration contract: a failed read cannot be treated as a successful empty edit.
    ok, prior, equal = z.Bools("read_ok present equal_text")
    state = z.If(ok, z.If(prior, z.If(equal, 0, 1), 2), -1)
    prove(
        "empty read failure",
        True,
        (state == 0) == z.And(ok, prior, equal),
        (z.If(prior, z.If(equal, 0, 1), 2) == 0) == z.And(ok, prior, equal),
    )


def fingerprints():
    src(
        "ASTHasher",
        "func HashTupleLit",
        "SuperHash(te.children.size",
        "SuperHash(te.children,",
        "return acc ^ (value + 0x9e3779b9u64 + (acc << 6) + (acc >> 2))",
    )
    src("PatternNodes", "parts.add(value.ToString())", 'joinPatternStrings(patterns, ", ")')
    src(
        "PrintNode",
        "func printTupleLit",
        "for (child in expr.children)",
        "PrintAstNode(child",
        "func printTuplePattern",
        "for (subpattern in pattern.patterns)",
        "PrintAstNode(subpattern",
    )
    src("Comment", "leadingComments.isEmpty() && innerComments.isEmpty() && trailingComments.isEmpty()")
    tests = src("ASTHasherTuple_test", "ASTHasher.BodyHash(fn1) != ASTHasher.BodyHash(fn2)")
    trees = [ast.literal_eval(x) for x in re.findall(r"pick\((.+)\) }", tests)]

    def visit(tree):
        if isinstance(tree, tuple):
            yield ("tuple", len(tree))
            for child in tree:
                yield from visit(child)
        else:
            yield ("leaf", tree)

    events = [list(visit(t)) for t in trees]
    check(
        len(events) == 2
        and events[0] != events[1]
        and all([n for tag, n in stream if tag == "leaf"] == [1, 2, 3] for stream in events),
        "tuple nesting",
    )
    # Fixed component stream. No assumption that distinct trees always hash differently.
    a, b, c = z.BitVecs("seed body signature", 64)

    def combine(acc, value):
        return acc ^ (value + 0x9E3779B9 + (acc << 6) + z.LShR(acc, 2))

    def combine_wide(acc, value):
        u = z.ZeroExt(3, acc)
        return z.Extract(63, 0, u ^ (z.ZeroExt(3, value) + 0x9E3779B9 + 64 * u + z.LShR(u, 2)))

    prove(
        "fingerprint logical right shift",
        True,
        combine(a, b) == combine_wide(a, b),
        (a ^ (b + 0x9E3779B9 + (a << 6) + (a >> 2))) == combine_wide(a, b),
    )
    prove("stable fold after equal inputs", b == c, combine(a, b) == combine(a, c))
    comment_counts = z.Ints("leading inner trailing")
    prove(
        "empty comment groups",
        z.And([v >= 0 for v in comment_counts]),
        z.And([v == 0 for v in comment_counts]) == (sum(comment_counts) == 0),
    )
    src(
        "PluginFingerprint",
        "pluginPaths.isEmpty() && options.pluginOptions.isEmpty()",
        "cjcj-plugin-v1/",
        "hash.field(path.toArray())",
        "hash.field(data)",
        "sort(entries",
        "hash.field(id",
        "hash.field(key",
        "hash.field(value",
        "writeLength(bytes.size)",
        "write(bytes)",
        "(7 - i) * 8",
    )
    src(
        "PluginFingerprint_test",
        "cacheKeyTracksOrderedBinariesAndCanonicalOptions",
        '("a=b", "c")',
        '("a", "b=c")',
        '["p:a"]',
        '("a:b", "c")',
    )

    def stream(paths, options):
        if not (paths or options):
            return b""
        fields = [f"cjcj-plugin-v1/{len(paths)}"] + [
            s for row in list(paths) + sorted(options) for s in row
        ]
        return b"".join(
            len(x).to_bytes(8, "big") + x
            for x in (s.encode() if isinstance(s, str) else s for s in fields)
        )

    paths = [("a.wasm", bytes([0, 1])), ("b.so", bytes([2, 3]))]
    opts = [("id", "x", "2"), ("id", "z", "1"), ("id", "é", "")]
    check(
        len({stream(paths, p) for p in permutations(opts)}) == 1
        and stream(paths, opts) != stream(paths[::-1], opts),
        "ordered plugin inputs",
    )
    for left, right in [(("p", "a=b", "c"), ("p", "a", "b=c")), (("p:a", "b", "c"), ("p", "a:b", "c"))]:
        check(stream([], [left]) != stream([], [right]), "ambiguous option delimiters")
    dep = src(
        "DependencySerialization",
        "sort(names)",
        "conditions.add(usage.hasUnqualifiedUsage)",
        "conditions.add(usage.hasUnqualifiedUsageOfImported)",
        "sort(parents)",
        "sort(qualifiers)",
        "sort(usedDecls)",
        "sort(orderedNames)",
        "sort(boxedTypes)",
        "func CreateAddedRelations",
        "sort(related)",
        "func CreateRelations",
        "sort(orderedNames)",
        "conditions.Get(0u32",
        "conditions.Get(1u32",
    )
    # Preserve the actual lack of outer sort as an expected finding.
    block = dep.split("func CreateAddedRelations")[1].split("func CreateRelations")[0]
    check(re.findall(r"sort\((\w+)\)", block) == ["related"], "revisit outer ordering finding")
    entries = [("a", ("y", "x")), ("b", ("z",))]
    variants = {tuple((k, tuple(sorted(v))) for k, v in perm) for perm in permutations(entries)}
    check(len(variants) == 2 and len({tuple(sorted(v)) for v in variants}) == 1, "order witness")
    print("  FINDING compiler-added relations have two possible outer orders")
    flags = z.BitVec("usage_flags", 2)
    packed = z.Concat(z.Extract(1, 1, flags), z.Extract(0, 0, flags))
    prove("inverted usage flags", True, packed == flags, z.RotateLeft(packed, 1) == flags)


def cache_wire():
    schema = src("CachedASTFormatSchema", "data.size >= 8")
    tag = re.search(r'return "(\w+)"', schema)[1].encode()
    octets = re.findall(r"data\[(\d+)\] == (0x\w{2})u8", schema)
    check(
        tag == b"CAST" and [(int(i), int(b, 16)) for i, b in octets] == list(enumerate(tag, 4)),
        "CAST bytes",
    )
    writer = src("CachedASTFormatWriteBindings", "builder.Finish(root, HashedPackageIdentifier())")
    reader = src(
        "CachedASTFormatReadBindings",
        "return HashedPackageBufferHasIdentifier(data) &&",
        "verifier.VerifyBuffer",
    )
    src(
        "CompilationCacheSerialization",
        "func SetSemanticInfo",
        "CreateVectorOffsets(CreateAddedRelations",
        "func TryDeserializeData",
        "if (!VerifyData()) { return None }",
        "GetHashedPackage(serializedData)",
        "packageInfo.version() ?? return None",
        "version.str() != CANGJIE_VERSION",
        "fileMap.clear()",
    )
    length = z.Int("buffer_length")
    tagged, structural, present, equal = z.Bools("CAST structural version_present version_equal")
    verified = z.And(length >= 8, tagged, structural)
    accept = z.If(verified, z.If(present, equal, False), False)
    prove(
        "cache version check",
        length >= 0,
        accept == z.And(length >= 8, tagged, structural, present, equal),
        z.And(verified, present) == z.And(length >= 8, tagged, structural, present, equal),
    )
    tests = src("CachedASTFormatBindings_test", "func roundTripAllFields")
    tables = re.findall(
        r"public func Create(\w+)\(.*?builder.StartTable\((\d+)\)(.*?)return builder.EndTable",
        writer,
        re.DOTALL,
    )
    check(len(tables) == 13, "table count")
    total = 0
    for name, width, body in tables:
        stores = re.findall(r"builder.Add(\w+)\((\d+), " + r"(\x60?\w+\x60?)", body)
        block = reader.split(f"class CachedASTFormat_{name} <: Table")[1].split("public func Verify")[0]
        loads = re.findall(
            r"public func (\x60?\w+\x60?)\(\): (\w+).*?Get(Pointer|Field)\((\d+)u16", block, re.DOTALL
        )
        check(len(stores) == len(loads) == int(width), name)
        check(sorted(int(i) for _, i, _ in stores) == list(range(int(width))), f"{name} slot bijection")
        for typ, i, k in stores:
            expected = {
                "U64": "UInt64",
                "U8": "UInt8",
                "I32": "Int32",
                "Bool": "Bool",
                "Offset": "Option",
            }[typ]
            check(
                (k, expected, "Pointer" if typ == "Offset" else "Field", str(4 + 2 * int(i))) in loads,
                (name, k),
            )
            total += 1
    check(all("Create" + name + "(" in tests for name, _, _ in tables), "fixture table coverage")
    print(f"  CAST: {total} fields across {len(tables)} writer/reader pairs")
    i, j = z.Ints("slot other_slot")
    prove(
        "vtable byte stride",
        z.And(0 <= i, i < 16, 0 <= j, j < 16, i != j),
        z.Abs((4 + 2 * i) - (4 + 2 * j)) >= 2,
        z.Abs((4 + i) - (4 + j)) >= 2,
    )


def cjo():
    src(
        "ASTSerializationTypeDef",
        "FormattedIndex = UInt32",
        "INVALID_FORMAT_INDEX: FormattedIndex = 0u32",
    )
    src("CjoPackageIndex", "wire == 0 || Int64(wire) > rows.size", "return wire - 1", "1..rows.size + 1")
    src(
        "CjoSignatureMaterializer",
        "allLoadedDecls.get(declIndex)",
        "index.SlotForWire(declIndex)",
        "slot == ABSENT_CJO_SLOT",
        "index.Row(slot)",
        "CJC_ASSERT(declIndex != 0u32)",
    )
    src(
        "CjoWriter",
        "func GetDeclIndex",
        "declKeyToIndex.get(key)",
        "return existing",
        "UInt32(allDecls.size + 1)",
        "declKeyToIndex[key] = next",
        "allDecls.add(0u32)",
        "SaveDecl(decl, next",
        "func PreSaveDecl",
        "declKeyToIndex.get(key)",
        "UInt32(allDecls.size + 1)",
        "preSavedDecls.add(decl)",
    )
    src(
        "CjoDeclWriter",
        "func SaveDeclBody",
        "preSavedDecls.remove(decl)",
        "allDecls[Int64(index) - 1] = offset",
    )

    # Three declaration identities. Reserve before traversing references,
    # allowing both forward references and recursive reentry during SaveDecl.
    def advance(state):
        rows, pending, writing, done = state
        for decl in range(3):
            bit = 1 << decl
            if decl not in rows:
                yield rows + (decl,), pending | bit, writing, done
                yield rows + (decl,), pending, writing | bit, done
            elif pending & bit:
                yield rows, pending ^ bit, writing | bit, done
            else:
                yield state  # lookup even while writing must reuse the wire ID
            if writing & bit:
                yield rows, pending, writing ^ bit, done | bit

    def coherent(state):
        rows, pending, writing, done = state
        return (
            len(rows) == len(set(rows))
            and pending | writing | done == sum(1 << d for d in rows)
            and not (pending & writing or pending & done or done & writing)
            and all(rows[rows.index(d)] == d for d in rows)
        )

    states = explore("CJO reservation and publication", ((), 0, 0, 0), advance, coherent)
    check(sum(done == 7 for _, _, _, done in states) == 6, "full CJO emission orders")
    n, wire, pos, width = z.Ints("size wire pos width")
    slot = z.If(z.Or(wire == 0, wire > n), -1, wire - 1)
    valid = z.And(wire >= 1, wire <= n)
    prove(
        "one-based declaration index",
        z.And(n >= 0, n <= MAX32, wire >= 0, wire <= MAX32),
        z.And((slot >= 0) == valid, z.Implies(valid, z.And(slot < n, slot + 1 == wire))),
        z.Implies(valid, wire < n),
    )
    src(
        "CjoReader",
        "rest & 1u64",
        "rest = rest >> 1u64",
        "bit++",
        "pos >= 0 && width >= 0 && pos <= data.size - width",
        "IsInBounds(pos, 4)",
    )
    src("CjoWireAttrBits_test", "0b1011u64, 64), [64, 65, 67]", "1u64 << 63u64, 64), [127]")
    word = z.BitVec("attrs", 64)
    visited = z.BitVecVal(0, 64)
    rest = word
    for i in range(64):
        visited = visited | ((rest & 1) << i)
        rest = z.LShR(rest, 1)
    prove(
        "attribute bit 63 omitted",
        True,
        z.And(rest == 0, visited == word),
        (visited & (2**63 - 1)) == word,
    )
    bounds = z.And(pos >= 0, width >= 0, pos <= n - width)
    prove(
        "complete scalar fits",
        z.And(n >= 0, n < 2**63, z.Or(width == 2, width == 4, width == 8)),
        bounds == z.And(pos >= 0, pos + width <= n),
        (z.And(pos >= 0, pos < n)) == bounds,
    )
    flat = src("CjoFlatBuffer_test", "backing[1..10]", "returnsZeroWhenTheScalarDoesNotFit")
    backing = bytes(ast.literal_eval(re.search(r"backing: Array<UInt8> = (.+)", flat)[1]))[1:10]
    vectors = re.findall(r"reader.U(16|32|64)At\((-?\d+|Int64.Max)\), (0x\w+?|0)u\d+", flat)
    check(len(vectors) == 13, "scalar fixture extraction")
    for bits, off, expected in vectors:
        i = 2**63 - 1 if off == "Int64.Max" else int(off)
        end = i + int(bits) // 8
        actual = int.from_bytes(backing[i:end], "little") if 0 <= i and end <= len(backing) else 0
        check(actual == int(expected, 0), (bits, off))
    layout = src(
        "ModuleFormatStructs",
        "func PackPosition",
        "MFAppendU32(bytes, file)",
        "MFAppendU32(bytes, pkgId)",
        "MFAppendI32(bytes, line)",
        "MFAppendI32(bytes, column)",
        "MFAppendU8(bytes, if (ignore)",
        "MFAppendU8(bytes, 0u8)",
        "MFAppendU16(bytes, 0u16)",
    )
    fields = z.BitVecs("file package line column", 32)
    ignore = z.Bool("ignore")
    data = [z.Extract(8 * i + 7, 8 * i, x) for x in fields for i in range(4)]
    data += [z.If(ignore, z.BitVecVal(1, 8), z.BitVecVal(0, 8))] + [z.BitVecVal(0, 8)] * 3
    offsets = [
        int(x)
        for x in re.findall(r"ReadScalar\(data, pos \+ (\d+)", layout.split("func PackPosition")[0])
    ]
    check(len(offsets) == 5 and len(data) == 20, "position size")

    def read(i):
        return z.Concat(*reversed(data[i : i + 4]))

    prove(
        "position column offset",
        True,
        z.And(((data[offsets[4]] != 0) == ignore), *[read(i) == x for i, x in zip(offsets, fields)]),
        read(8) == fields[3],
    )
    writer = src(
        "CjoDeclWriter",
        "func FuncRuntimeAnnoBits",
        "bits |= 0x05u8",
        "func AddClassAnnotationTargets",
        "targets == 0xffffu16",
        "anno2 >> 7",
        "targets & 0x007fu16",
    )
    loader = src(
        "CjoDeclLoader",
        "func ApplyFlatFuncRuntimeAnnos",
        "!funcDecl.HasAnno(kind)",
        "func LoadAnnoTargets",
        "anno1 == 0xffu8",
        "UInt16(anno2) << 7",
    )
    src(
        "CjoCacheLoader",
        "decl.toBeCompiled && !decl.TestAttr(Attribute.CONSTRUCTOR)",
        "PRIMARY_CTOR_DECL",
        "TYPE_ALIAS_DECL",
        "FUNC_PARAM",
        "anno1 == 0xffu8",
        "UInt16(info.GetAnnoTargets2()) << 7",
        "IsChangedDeclMayOmitType(astDecl) || DoNotLoadCache(astDecl)",
        "LoadCachedTypeForDecl(decl, astDecl)",
    )
    node = src("Node", "func AnnotationTargetIndex", "this.target = 0xffffu16")
    indices = [int(s) for s in re.findall(r"case AnnotationTarget\.\w+ => (\d+)", node)]
    check(indices == list(range(10)), "target range")
    target = z.BitVec("target", 16)
    lo = z.If(target == 65535, z.BitVecVal(255, 16), target & 127)
    hi = z.LShR(target & 0xFF80, 7) & 255
    decode = lambda shift: z.If(lo == 255, z.BitVecVal(65535, 16), lo | (hi << shift))
    prove(
        "annotation shift",
        z.Or(target == 65535, z.ULT(target, 1 << len(indices))),
        decode(7) == target,
        decode(8) == target,
    )
    mask = {
        k: int(v, 16)
        for k, v in re.findall(r"HasAnno\(AstAnnotationKind\.(\w+)\)\) \{ bits \|= (0x..)u8", writer)
    }
    imported = {k: int(v, 16) for v, k in re.findall(r"\((0x..)u8, AstAnnotationKind\.(\w+),", loader)}
    check(mask == imported and sorted(mask.values()) == [1, 2, 4, 8, 16], "runtime masks")
    tests = src("CjoRuntimeAnno_test")
    expected = dict(re.findall(r'bitsByName.get\("(\w+)"\), Some\((0x..)u8\)', tests))
    check(
        [
            int(expected[k], 16)
            for k in ("plainFn", "noHeapFn", "noWBFn", "noWBRecFn", "allRuntimeAnnosFn")
        ]
        == [0, 1, 2, 4, 31],
        "runtime annotation vectors",
    )
    bits, prior = z.BitVecs("runtime prior", 8)
    pure = z.Bool("pure_default_init")
    emitted = z.If(z.And(bits & 5 != 5, pure), bits | 5, bits)
    loaded = prior
    for m in imported.values():
        loaded = z.If(z.And(emitted & m != 0, loaded & m == 0), loaded | m, loaded)
    prove(
        "runtime annotations retained",
        z.ULT(bits, 32),
        loaded == (prior | bits | z.If(pure, z.BitVecVal(5, 8), z.BitVecVal(0, 8))),
    )
    changed, ctor, generic, ordinary, forbidden = z.Bools("changed ctor generic func_or_var forbidden")
    skip = z.Or(forbidden, z.And(changed, z.Not(ctor), z.Or(ordinary, generic)))
    prove(
        "changed generic cache exclusion",
        z.And(changed, generic, z.Not(ctor)),
        skip,
        z.Or(forbidden, z.And(changed, ordinary, z.Not(ctor))),
    )


def types():
    mapping = src("Mapping")
    wire = src("CjoWireMapping")
    emitted = dict(re.findall(r"case (\w+\.\w+) => (\d+)u", wire))
    emitted.update(re.findall(r"kind == (TokenKind\.\w+)\) \{ return (\d+)u", wire))
    tables = re.findall(r"public let (\w+)_MAP:", mapping)
    total = 0
    for name in tables:
        fwd = mapping.split(name + "_MAP:")[1].split("}()")[0]
        rev = mapping.split(name + "_RMAP:")[1].split("}()")[0]
        pairs = re.findall(r"values.add\(\((\w+\.\w+), (\d+)u", fwd)
        inverse = re.findall(r"values\[(\d+)u\d+\] = \(?(\w+\.\w+)", rev)
        check(
            len(pairs) == len(dict(pairs)) == len(inverse) == len(dict(inverse)) > 0
            and all(dict(inverse)[v] == k for k, v in pairs),
            name,
        )
        if name in {
            "BUILTIN_TYPE",
            "TYPE_KIND",
            "STRATEGY",
            "OP_KIND",
            "CALL_KIND",
            "LIT_CONST_KIND",
            "STRING_KIND",
        }:
            check(all(emitted.get(k) == v for k, v in pairs), f"writer mismatch {name}")
        total += len(pairs)
    check(len(tables) == 10 and total == 116, "mapping coverage")
    kinds = src("TypeKind", 'case _ => "UnknownType"', "case _ => TypeKind.TYPE_INVALID")
    spelling = dict(re.findall(r'case TypeKind\.(\w+) => "(\w+)"', kinds))
    parse = dict(re.findall(r'case "(\w+)" => TypeKind\.(\w+)', kinds))
    index = {k: int(i) for k, i in re.findall(r"case TypeKind\.(\w+) => (\d+)", kinds)}
    check(sorted(index.values()) == list(range(37)), "type indices")
    missing = {s for s, k in parse.items() if spelling.get(k, "UnknownType") != s}
    check(missing == {"Any", "Intersection", "Union", "Quest", "Initial"}, "revisit type name finding")
    print("  FINDING type names rendered as UnknownType:", sorted(missing))
    arena = src(
        "TyArena",
        "func InitBuiltins",
        "func Builtin(",
        "TypeKindIndex(TypeKind.TYPE_BOOLEAN)",
        "raw >= maxCount",
        "argLen > maxCount - argCount",
        "index >= Int64(count)",
    )
    builtins = arena.split("let values: Array<Ty> = [")[1].split("]")[0]
    rows = re.findall(r"PrimitiveTy\(TypeKind\.(\w+)\)|(\w+)Ty\(\)", builtins)
    extra = {k: int(i) for k, i in re.findall(r"case TypeKind\.(\w+) => (\d+)", arena)}
    check(len(rows) == 24, "builtin count")
    for i, (primitive, cls) in enumerate(rows):
        k = primitive or "TYPE_" + cls.upper()
        check(extra.get(k, index[k]) == i, k)
    start, count, i = z.Ints("start count index")
    prove(
        "arena pool capacity",
        z.And(start >= 0, count >= 0, count <= MAX32 - start, 0 <= i, i < count),
        z.And(start <= start + i, start + i < start + count, start + i < MAX32),
    )
    match = src("Match")
    dynamic, static = [
        dict(re.findall(r"case ASTKind\.(\w+) =>\s*(?:if .*?<- )?\w+Cast<(\w+)>", part))
        for part in match.split("func StaticAs")
    ]
    check(dynamic == static and len(static) == 117, "cast table disagreement")
    service = src("CjoServices").split("interface CjoTypeManager")[1]
    adapter = src(
        "TypeManager",
        "NewWriterTypes(): CjoTypeManager { return TypeManager() }",
        "impl.GetTupleTy(typeArgs, isClosureTy: isClosureTy)",
        "impl.GetFunctionTy(paramTys, retTy, cfg: cfg)",
    )
    methods = re.findall(r"func (\w+)\(", service)
    check(
        len(methods) == 23 and all("func " + m + "(" in adapter for m in methods),
        "writer service surface",
    )
    for m in methods:
        if m.startswith("Get"):
            params = re.search(r"func " + m + r"\((.*?)\)", service)[1]
            args = re.search(r"\." + m + r"\((.*?)\)", adapter)[1]
            check(re.findall(r"(\w+)!?:", params) == re.findall(r"(?:^|, )(?:\w+: )?(\w+)", args), m)
    print(f"  {total} wire mappings, {len(static)} AST casts, {len(rows)} builtin slots")


def imports():
    src(
        "FreestandingCore",
        "func registerFreestandingExport",
        "decl.astKind == ASTKind.EXTEND_DECL",
        "decl.exportId.isEmpty()",
        "!exportMap.contains(key)",
        "exportMap[key] = decl",
        "func SupplementFreestandingCorePackageIfNeeded",
        "if (!opts.freestanding)",
        "Attribute.IMPORTED",
        "populateMissingFreestandingCoreDecls",
        "CJO_EXPORT_EPOCH.fetchAdd(1)",
        "RebuildSourcePackageDeclMap",
    )
    src(
        "SemaImportManager",
        "func CollectUnseenImportedDecls",
        "let _ = includeGlobal",
        "GetAllImportedDecls(file)",
        "!seen.contains(decl)",
        "out.add(decl)",
    )
    src(
        "MergeAnnoFromCjd",
        "func UniqueCjdTarget",
        "!refEq(previous, decl)",
        "return None",
        "result = decl",
    )
    src("TestManager", "for (pkg in pkgs)", "impl.PrepareToMock(pkg)", "func GetImpl", "return impl")
    src(
        "OverrideFunctionIdentity",
        "func compare(right: FuncDecl)",
        "if (SameDecl(this, right))",
        "return Ordering.EQ",
        "CompNodeByPos(this, right)",
    )
    old, first, second = z.Ints("existing first second")
    extend = z.Bool("extend")
    put = lambda prior, decl: z.If(z.Or(extend, prior != 0), prior, decl)
    prove(
        "freestanding export overwrite",
        z.And(old >= 0, first > 0, second > 0),
        put(put(old, first), second) == put(old, first),
        z.If(extend, old, second) == put(old, first),
    )
    # The default unseen filter compares to the incoming set, preserving multiplicity.
    # UniqueCjdTarget then accepts repeats of the same reference.
    for seq in product(range(3), repeat=4):
        for seen in range(8):
            filtered = [ref for ref in seq if not (seen >> ref) & 1]
            result = None
            for ref in filtered:
                if result is not None and result != ref:
                    result = None
                    break
                result = ref
            check((result is not None) == (len(set(filtered)) == 1), "ambiguous import")
    # Wrapper dispatch preserves input order and duplicate package references.
    wrapper = sources["TestManager"].split("func PrepareToMock")[1].split("func GetImpl")[0]
    check(re.findall(r"impl\.PrepareToMock\((\w+)\)", wrapper) == ["pkg"], "mock dispatch")


def identity():
    src("SafePointer", "symbol.GetPtrSortKey()", "refEq(value, right.value)", "return id < right.id")
    src(
        "Symbol",
        "hash64 == right.hash64 && fieldID == right.fieldID",
        "func GetPtrSortKey",
        "symbolId.raw & 63u32",
        "symbolId.raw >> 6",
        "cachedPtrSortKey = objectId",
        "published.Publish(slot)",
    )
    src(
        "SymbolArena",
        "old != UInt32.Max",
        "last.compareAndSwap(old, old + 1)",
        "word = slot >> 6",
        "fetchOr(1u64 << (slot & 63))",
        "UInt64(symbol.GetPtrSortKey()) << 32",
        "0xFFFFFFFFu32 - id",
    )
    sid, other = z.BitVecs("symbol other", 32)
    ptr = z.BitVec("ptr", 64)

    def key(idx):
        return (ptr << 32) | z.ZeroExt(32, MAX32 - idx)

    slot = z.LShR(sid, 6)
    recomposed = (z.LShR(slot, 6) << 12) | ((slot & 63) << 6) | (sid & 63)
    prove(
        "symbol stripe and ID reconstruction",
        True,
        z.And(recomposed == sid, MAX32 - z.Extract(31, 0, key(sid)) == sid),
    )
    prove(
        "equal pointer keys retain both IDs",
        z.And(sid != 0, z.ULT(sid, other)),
        z.UGT(key(sid), key(other)),
        z.UGT(ptr << 32, ptr << 32),
    )
    src(
        "BodyTypeckResults",
        "body commit requires joined workers",
        "UInt32(identity >> 32) != owner",
        "offset < 0 || offset >= count || ownerSlotByNodeId[id] != slot",
        "if (IsFresh(node)) { return -1 }",
        "throw ForeignBodyWriteException",
        "sealed || IsBodySemaWorker()",
        "class BodyTypeckDelta",
        "RequireBodyCommitPhase()",
        "if (applied)",
        "applied = true",
    )
    src(
        "BodyTypeckResults_test",
        "expectedLocalModeIsolatesOwnedWritesAndRejectsForeignWrites",
        "applyingBodyDeltaTwiceRejectsSecondPublication",
        "@Expect(rejected)",
    )

    # Open worker, checking finished, sealed delta, joined, applied. Failed re-apply stutters.
    def steps(state):
        phase, writes = state
        if phase < 3:
            yield phase + 1, writes
        elif phase == 3:
            yield 4, writes + 1
        else:
            yield state

    explore("body publication", (0, 0), steps, lambda s: s[1] == int(s[0] == 4))
    offset, count = z.Ints("offset count")
    owner, owned_slot, fresh = z.Bools("owner owned_slot fresh")
    ok = z.Or(fresh, z.And(owner, offset >= 0, offset < count, owned_slot))
    prove(
        "foreign slot write",
        z.And(z.Not(fresh), z.Not(owned_slot)),
        z.Not(ok),
        z.Not(z.And(owner, offset >= 0, offset < count)),
    )
    bucket = src("PackageSemaTable").split("class SemaBucket")[1].split("class WriteGuard")[0]
    fields = set(re.findall(r"var (\w+): Option<", bucket))
    clears = set(re.findall(r"(\w+) = None", bucket.split("func Clear()")[1]))
    check(fields == clears and len(fields) == 12, "sema facts survive clear")
    src(
        "Cache",
        "SameBodyReference(target, right.target)",
        "isDesugared == right.isDesugared",
        "diagKey == right.diagKey",
        "expectedMode == right.expectedMode",
        "func PutSynCache",
        "storedSynCache = Some(cache)",
        "func PutChkCache",
        "storedChkCache = Some(cache)",
    )
    # Two maps over one composite key. The mode is part of identity.
    diag, target = z.BitVecs("diagnostic target_id", 64)
    m1, m2 = z.BitVecs("mode1 mode2", 8)
    key1, key2 = [z.Concat(target, diag, z.BitVecVal(1, 1), m) for m in (m1, m2)]
    syn = z.Array("syn", key1.sort(), z.IntSort())
    chk = z.Array("chk", key1.sort(), z.IntSort())
    value = z.Int("entry")
    changed = z.Store(syn, key1, value)
    prove(
        "mode alias in cache",
        z.And(m1 == 0, m2 == 1),
        z.And(changed[key1] == value, changed[key2] == syn[key2]),
        changed[key1] == syn[key1],
    )
    syn_map = z.Lambda([m1], z.If(m1 == 0, syn, chk))
    prove(
        "synthesis cannot clobber checking", True, z.Store(syn_map, z.BitVecVal(0, 8), changed)[1] == chk
    )
    src(
        "RecoverDesugar",
        "func RecoverFromVariadicCallExpr",
        "source == ce",
        "if (ce.baseFunc.isNone())",
        "ce.baseFunc = callExpr.baseFunc",
        "ce.desugarExpr = None",
    )
    base, packed = z.Ints("base packed")
    own = z.Bool("source_matches")
    recovered = z.If(z.And(own, base == 0), packed, base)
    prove("recovery preserves existing callee", z.Or(base != 0, z.Not(own)), recovered == base)


def scopes():
    src(
        "ScopeManagerApi",
        "func GetScopeNameWithoutTail",
        "b'_', true",
        "func GetChildScopeName",
        "b'_', false",
        "func GetScopeGateName",
        "b'0', true",
    )
    src(
        "ScopeArena",
        "func ResolveSpellings",
        "name.lastIndexOf(b'_')",
        "name.indexOf(b'_')",
        "tail.lastIndexOf(b'0')",
    )
    tests = src("StrScopeArena_test").split("func ScopeNameParityAndPrefixOrder")[1]
    fixtures = ast.literal_eval(re.search(r"let names = (.+)", tests)[1])
    for name in fixtures + ["".join(s) for n in range(7) for s in product("a0_", repeat=n)]:
        # Byte scan versus suffix/prefix splitting on ASCII names.
        tail = name[: name.rfind("_")] if "_" in name else name
        i, j = name.find("_"), tail.rfind("0")
        child = name if i < 0 else name[:i] + "0" + name[i + 1 :]
        gate = "" if j < 0 else tail[:j] + "_" + tail[j + 1 :]
        t = name.rsplit("_", 1)[0]
        check(
            (tail, child, gate)
            == (t, name.replace("_", "0", 1), "_".join(t.rsplit("0", 1)) if "0" in t else ""),
            name,
        )
    block = src("Query").split("class ScopeLevelQuery")[1].split("class FileHashQuery")[0]
    handled = dict(
        re.findall(
            r"comparator == PositionCompare\.(\w+)\) \{\s*return node.scopeLevel (\S+) level", block
        )
    )
    shown = dict(re.findall(r'case PositionCompare\.(\w+) => "(.*?)"', block))
    check(
        set(shown) - set(handled) == {"GT", "GE"} and "return false" in block,
        "revisit comparison finding",
    )
    indexed = src("Searcher").split("func GetIDsByScopeLevel")[1].split("func GetIDsByASTKind")[0]
    check(
        set(re.findall(r"query.comparator == PositionCompare\.(\w+)", indexed)) == set(handled)
        and "return SymbolIdSet()" in indexed,
        "direct/indexed scope agreement",
    )
    import operator

    ops = {
        "=": operator.eq,
        "==": operator.eq,
        "<": operator.lt,
        "<=": operator.le,
        ">": operator.gt,
        ">=": operator.ge,
    }
    for mode in shown:
        a, b = z.Ints("scope threshold")
        if mode in handled:
            prove(
                "scope " + mode,
                z.And(a >= 0, b >= 0),
                ops[shown[mode]](a, b) == ops[handled[mode]](a, b),
            )
        else:
            check(ops[shown[mode]](2, 1), "scope counterexample")
    print("  FINDING scope level 2 vs 1: GT and GE both fall through")


def parser():
    src(
        "FFIParserImpl",
        "first.kind == AnnotationKind.ARKTS",
        "!arktsConflict || parser.compileOptions.experimentalMode",
        "anno.args.size > 1 || !IsLitStringArg",
        "func CheckClassLikeSignature",
        "java.CheckImplSignature",
        "objc.CheckImplSignature",
    )
    java, objc = [
        src(
            name,
            "func CheckImplSignature",
            "Attribute.NO_REFLECT_INFO",
            "decl.generic",
            "Attribute.ABSTRACT",
            "Attribute.SEALED",
        )
        .split("func CheckImplSignature")[1]
        .split("\n    }")[0]
        for name in ("JFFIParserImpl", "OCFFIParserImpl")
    ]
    for block in (java, objc):
        check(
            "Attribute.COMMON, Attribute.SPECIFIC" in block and "ASTKind.INTERFACE_DECL" in block,
            "FFI class flags",
        )
    check("Attribute.OPEN" in java and "Attribute.OPEN" not in objc, "Java open class guard")
    gen, ab, sealed, common, specific, iface, opened = z.Bools(
        "generic abstract sealed common specific interface open"
    )
    bad_objc = z.Or(gen, ab, sealed, common, specific, iface)
    bad_java = z.Or(bad_objc, z.And(z.Not(iface), opened))
    prove(
        "generic implementation export",
        True,
        z.And(z.Implies(gen, z.And(bad_objc, bad_java)), z.Implies(z.Not(bad_java), z.Not(bad_objc))),
    )
    src(
        "ParseCJMPDecl",
        "decl.IsCommonOrSpecific()",
        "decl.TestAttr(Attribute.GENERIC) && !CheckGenericDeclFrozen",
        "func CompileCommon",
        "OutputMode.CHIR",
        "func CompilePlatform",
        "commonPartCjos.size > 0",
        "func CheckGenericDeclFrozen",
        "HasAnno(AnnotationKind.FROZEN)",
        "return false",
        "return true",
    )
    opts, chir, frozen = z.Bools("options chir frozen")
    imports_count = z.Int("cjos")
    experimental, arkts, different = z.Bools("experimental arkts different")
    diag = z.And(different, z.Or(z.Not(arkts), experimental))
    prove(
        "ArkTS conflict gate",
        True,
        z.And(
            z.Implies(z.Not(arkts), diag == different),
            z.Implies(arkts, diag == z.And(different, experimental)),
        ),
    )
    common_build = z.And(opts, chir)
    platform = z.And(opts, imports_count > 0)
    allowed = z.If(z.And(z.Or(common, specific), gen), z.Not(frozen), True)
    prove(
        "CJMP option gates",
        imports_count >= 0,
        z.And(
            z.Implies(z.Not(opts), z.Not(z.Or(common_build, platform))),
            z.Implies(z.And(specific, gen, frozen), z.Not(allowed)),
            z.Implies(platform, imports_count > 0),
            z.Implies(z.And(opts, chir), common_build),
        ),
    )
    src(
        "ArkTSParserImpl",
        "if (AcceptBlockOption",
        "anno.args.remove(at: i)",
        'name == "globalVar"',
        "LitConstKind.BOOL",
        "LitConstKind.STRING",
        "if (!seen.add(name))",
        "trimAscii().isEmpty()",
        'value.contains("..")',
    )
    # Type-valid values reserve their names before the namespace or empty-value check.
    for args in product(("bad-type", "empty", "valid"), repeat=4):
        seen, kept = False, []
        for i, arg in enumerate(args):
            if arg == "bad-type" or seen:
                continue
            seen = True
            if arg == "valid":
                kept.append(i)
        first = next((i for i, x in enumerate(args) if x != "bad-type"), None)
        check(
            kept == ([first] if first is not None and args[first] == "valid" else []), "option filtering"
        )
    src(
        "ParseFeatures",
        "func ParseFeaturesSet",
        "if (Seeing(TokenKind.IDENTIFIER))",
        "ParseFeatureId(features)",
        "func ParseFeatureId",
        "identifier.IsRaw()",
        "if (Seeing(token.kind))",
        "lastView.kind != TokenKind.IDENTIFIER",
        "content.isBroken = true",
    )
    for n in range(1, 8):
        for suffix in product("i.r", repeat=n - 1):
            tokens = "i" + "".join(suffix)
            bad = any(x == "r" or (i + 1 < n and tokens[i + 1] == x) for i, x in enumerate(tokens))
            valid = not bad and tokens[-1] == "i"
            check(valid == bool(re.fullmatch(r"i(?:\.i)*", tokens)), tokens)


def plugins():
    src(
        "ExecutePlugin",
        "func close()",
        "CloseSymbolTable(handle)",
        "pluginResult = PluginResult()",
        "serializedData.close()",
        "func SetSerializedData",
        "serializedData.close()",
        "pluginResult = PluginResult()",
        "serializedData = data",
        "if (serializedData.isEmpty()) { return false }",
        "if (!pluginResult.success) { return None }",
        "func FreeCachedData",
        "pluginResult.data.toUIntNative() == serializedData.GetBufferPointer().toUIntNative()",
        "freeSerializedMemory()",
        "pluginResult = PluginResult()",
    )

    # Abstract a successful load, the callback and resource lifetime. Borrowed replies
    # without a deallocator stay usable until the input owner is reset.
    def steps(s):
        data, handle, reply = s
        yield False, False, 0  # close
        yield True, handle, 0  # replace input
        if data and not handle:
            yield True, True, 0
        if data and handle:
            yield True, True, 1  # successful alias
            yield True, True, 2  # successful plugin-owned output
            yield True, True, 0  # failure or explicit deallocation
        if reply == 1:
            yield s

    states = explore("plugin lifetime", (False, False, 0), steps, lambda s: s[2] == 0 or (s[0] and s[1]))
    check({s[2] for s in states} == {0, 1, 2}, "plugin ownership modes")
    src(
        "PluginDiagnostics",
        "n < 0 || n > Int64(Int32.Max)",
        "Int32(n)",
        's.coordinate("startLine")',
        's.coordinate("startCol")',
        's.coordinate("endLine")',
        's.coordinate("endCol")',
    )
    src("PrintSymbolTable", "func PrintPosition", "pos.line.toString()", "pos.column.toString()")
    src(
        "ASTTypeValidator",
        "func hasNonZeroRange",
        "!node.begin.IsZero()",
        "func invalidNodeDiagnosticRange",
        "node.begin + 1",
        "fallback.HasZero()",
        "fallback.begin + 1",
    )
    n = z.BitVec("coordinate", 64)
    fits = z.And(n >= 0, n <= 2**31 - 1)
    prove("diagnostic coordinate narrowing", fits, z.SignExt(32, z.Extract(31, 0, n)) == n)
    direct, ancestor = z.Ints("begin enclosing")
    start = z.If(direct != 0, direct, ancestor)
    end = z.If(start == 0, 0, start + 1)
    prove(
        "diagnostic location fallback",
        z.And(direct >= 0, ancestor >= 0, z.Or(direct > 0, ancestor > 0)),
        z.And(start > 0, end - start == 1, z.Implies(direct > 0, start == direct)),
    )


def main():
    global current
    anchors()
    for model in (
        lowering,
        closures,
        locality,
        targets,
        windows,
        wasm,
        revision,
        fingerprints,
        cache_wire,
        cjo,
        types,
        imports,
        identity,
        scopes,
        parser,
        plugins,
    ):
        current = model.__name__
        print(f"[{current}]")
        model()
    check(used == set(sources), f"unused anchors {set(sources) - used}")
    check(len(controls) >= 34 and counts["proof"] >= 61 and counts["machines"] >= 5, "missing checks")
    print(
        f"PASS Wave 26: {counts['proof']} SMT proofs, {counts['machines']} finite machines, "
        f"{len(controls)} violated-invariant controls rejected"
    )


if __name__ == "__main__":
    main()
