#!/usr/bin/env python3
"""Replay bounded counterexamples on unmodified production slices, outside proof totals."""

import sys

sys.dont_write_bytecode = True
from engine import (
    A,
    B,
    I,
    K,
    N,
    O,
    ROOT,
    V,
    absent,
    binary,
    bind,
    bits,
    body,
    capture,
    expr,
    flags,
    re,
    solve,
    z,
)
from frontend import INC, PM, fallback
from incremental import REV, AST
from plugins import RUNTIME, WIRE, HOST, SYM, IR
from macros import CACHE, RES


def witness(label, bad, **fields):
    model = solve(bad, z.sat, label)
    print(label, "SAT", ", ".join(f"{k}={model.eval(v, model_completion=True)}" for k, v in fields.items()))


def when():
    tag = "c/ConditionalCompilationCache"
    body(tag, "AppendCacheField").need("key.append(field)", "String.fromUtf8([0u8])")
    body(tag, "AppendEnumCacheField@10").need("value.toString()", "String.fromUtf8([0u8])")
    body(tag, "AppendConditionExprCacheKey").need(
        "condition.astKind",
        "be.op",
        "left, key",
        "right, key",
        "identifier.Val()",
        "lit.kind",
        '"0"',
        "lit.stringValue",
    )
    body("c/ConditionalCompilation", "EvalCachedConditionExpr").need(
        "return cached", "CheckConditionExpr(condition)", "conditionExprCache.add(key, result)"
    )

    def index(path, name):
        return capture("case " + re.escape(name) + r" => (\d+)", (ROOT / "packages" / path).read_text())

    binary_tag = index("ast/src/ASTKind.cj", "ASTKind.BINARY_EXPR")
    eq = index("lex/src/Tokens.cj", "TokenKind.EQUAL")
    disj = index("lex/src/Tokens.cj", "TokenKind.OR")
    ref = index("ast/src/ASTKind.cj", "ASTKind.REF_EXPR")
    lit = index("ast/src/ASTKind.cj", "ASTKind.LIT_CONST_EXPR")
    string = index("ast/src/ExprNodes.cj", "LitConstKind.STRING")

    def fields(*args):
        return "\0".join(args) + "\0"

    def header(name):
        return fields(binary_tag, eq, ref, name, lit, string, "0")

    def key(left, right):
        return fields(binary_tag, disj) + header("x") + fields(left) + header("y") + fields(right)

    sep = "\0" + header("y")
    first = ("a", "b" + sep + "c")
    second = ("a" + sep + "b", "c")
    x, y = z.Strings("x y")
    val = lambda vals: O(x == vals[0], y == vals[1])
    same = z.StringVal(key(*first)) == z.StringVal(key(*second))
    witness(
        "W01",
        A(x == "a", y == "d", same, val(first), N(val(second))),
        same_key=same,
        initial=val(first),
        fresh=val(second),
        key_bytes=z.Length(z.StringVal(key(*first))),
    )


def revision():
    x, y, r, t = bits(4)
    walk = body(AST, "WalkFileWithMemo")
    walk.need(
        "let path = file.filePath",
        '"file-input:" + path',
        '"file-walk:" + path',
        "SetInput",
        "Query",
        "memoizedFiles[path] = result",
        "return memoizedFiles[path]",
    )
    body(AST, "Walk").need(
        "fileQueries.BeginRevision()", "HasUniqueFileNames", "MergeFileResult(WalkFileWithMemo"
    )
    body(REV, "Query").need("Define(key, compute)", "return Evaluate(key)")
    body(REV, "Define").need("memo.compute = compute", "} else")
    ev = body(REV, "Evaluate")
    old, new = V("first", 64), V("second", 64)
    changed = expr(body(REV, "SetInput").g(2), {"old.value": old, "value": new})
    fast = expr(ev.g(4), {"memo.verifiedAt": t, "revision": r})
    hit = A(x == y, fast)
    result = I(hit, old, new)
    witness(
        "W02",
        A(x == 0, y == 0, t == 2, r == 2, old == 11, new == 22, changed, result != new),
        same_path=x == y,
        revision=r,
        first=old,
        second=new,
        returned=result,
    )
    stale = expr(capture(r"var stale = (.*?) if", ev), {"memo.verifiedAt": t})
    # Both closures are constants. The dependency loop has zero iterations.
    reuse = expr(ev.g(7), {"stale": stale})
    result = I(O(fast, reuse), old, new)
    witness(
        "W03",
        A(t == 1, r == 2, old == 7, new == 8, result != new),
        verified=t,
        revision=r,
        replacement=new,
        returned=result,
    )
    body(REV, "Publish").need("memo.reads = reads", "memo.verifiedAt = revision")
    body(REV, "Dependencies").need("return memo.reads")
    probe = body(REV, "CanReuse")
    retained = B("retained")
    dirty = expr(probe.g(2), {"ChangedAt(dependency)": r, "memo.verifiedAt": t}, True)
    reused = O(fast, A(t != 0, N(A(retained, dirty))))
    witness(
        "W04",
        A(t == 1, r == 2, N(retained), dirty, reused),
        verified=t,
        changed=r,
        edge_retained=retained,
        reused=reused,
    )
    ev.need("active.contains(key)", "Evaluate(dependency)", "active.add(key)")
    active = B("active")
    enter = absent(expr(ev.g(1), {"active.contains(key)": active}), fast, stale)
    witness(
        "W05", A(N(active), t == 1, r == 2, x == y, enter), self_read=x == y, active=active, reenter=enter
    )


def outputs():
    for lto, fn, num in [(False, "CheckCachedObjFile", "W06"), (True, "CheckCachedBitcodeInfoForLTO", "W07")]:
        exists = B("exists")
        size = V("size", 64)
        s = body(INC, fn)
        s.need("for (fileName in cachedInfo.bitcodeFilesName)", "return false", "return true")
        ok = N(expr(s.g(), {"FileUtil.FileExist(objFile)": exists}))
        mode = fallback(
            body(INC, "PerformIncrementalScopeAnalysis"),
            K(0, 64),
            True,
            False,
            True,
            True,
            True,
            False,
            lto,
            ok,
            ok,
        )
        witness(
            num, A(size == 0, exists, mode == 0), exists=exists, bytes=size, accepted=ok, no_change=mode == 0
        )
    s = body(PM, "ResolveDependence")
    pred = capture(r"ret = (ret .*?) for", s)
    low, idx = bits(2)
    tarjan = body(PM, "TarjanForSCC")
    low_next = I(binary(tarjan.g(3), low, idx), low, idx)
    root = binary(tarjan.g(4), low_next, idx)
    size = I(root, K(1, 64), K(0, 64))
    ok = expr(pred, {"ret": z.BoolVal(True), "component.size": size})
    witness("W08", A(idx == 1, low == idx, ok), self_loop_low=low_next, component_size=size, accepted=ok)


def macros():
    x, y = bits(2)
    s = body(RES, "GetValidFuncDecl")
    env = bind("argsSize1;argsSize2;MACRO_ATTR_ARGS;MACRO_COMMON_ARGS", x, y, 2, 1)
    chosen = I(expr(s.g(14), env), x, y)
    witness("W09", A(x == 1, y == 3, N(expr(s.g(12), env)), chosen != 2), first=x, second=y, selected=chosen)
    body(CACHE, "init").need("slots = Array<String>(capacity")
    store = body(CACHE, "Store")
    store.need("slots[next]", "(next + 1) % slots.size")
    env = bind(
        "key.isEmpty();call.isDataReady;call.status;MacroEvalStatus.FAIL;independentExpansion(call);call.libraryVersion;macroLibraryVersion(call.libPath);MacroExpandFailed(tokens);generation;call.cacheGeneration;entries.contains(key)",
        False,
        True,
        K(3, 8),
        4,
        True,
        K(1, 64),
        K(1, 64),
        False,
        K(0, 64),
        K(0, 64),
        False,
    )
    enter = absent(*[expr(store.g(i), env) for i in range(3)])
    witness("W10", A(enter, x == 0, y == 0, y >= x), capacity=x, next_slot=y, store=enter)


def plugins():
    x, y = bits(2)
    for tag, fn, fragment, num in [
        (WIRE, "readSpan", 'Int32(j.required("startLine").numberValue())', "W11"),
        (RUNTIME, "dispatch", "Int32(key.numberValue())", "W12"),
    ]:
        s = body(tag, fn)
        s.need(fragment)
        width = int(capture(r"Int(\d+)\(", fragment))
        fits = z.SignExt(64 - width, z.Extract(width - 1, 0, x)) == x
        witness(num, A(x == 2**31, N(fits)), number=x, fits_int32=fits)
    s = body(RUNTIME, "writeField")
    width = int(capture(r"Array<UInt8>\((\d+)", s)) * 8
    declared = z.ZeroExt(64 - width, z.Extract(width - 1, 0, x))
    witness("W13", A(x == 2**32, declared != x), bytes=x, declared=declared)
    ast = body(SYM, "RunAstHook")
    ast.need("ReportPluginReply", "for (patch", "snapshot.writeMeta")
    meta = expr(ast.g(1), {"op": y, '"meta"': 1})
    halted = expr(body(HOST, "run").g(), {"ci.diag.GetErrorCount()": x})
    apply = expr(body(IR, "RunIrHook").g(2), {"ci.diag.GetErrorCount()": x})
    witness(
        "W14",
        A(y == 1, x == 1, meta, halted, N(apply)),
        errors=x,
        metadata_write=meta,
        ir_apply=apply,
        halted=halted,
    )


def boundary_inputs():
    s = body(RES, "GetValidFuncDecl")
    macro, func, parens = flags(3)
    env = bind(
        "decl.TestAttr(Attribute.MACRO_FUNC);ASTKindEquals(decl.astKind, ASTKind.FUNC_DECL);invocation.hasParenthesis;let None <- decl.curFile;let None <- decl.curFile.getOrThrow().curPackage;decl.curFile.getOrThrow().curPackage.getOrThrow().isMacroPackage;let Some(fd) <- (decl as FuncDecl)",
        macro,
        func,
        parens,
        False,
        False,
        True,
        func,
    )
    rejected = A(expr(s.g(), env), expr(s.g(1), env))
    added = A(N(rejected), N(expr(s.g(2), env)), expr(s.g(3), env))
    witness("W15", A(N(macro), func, N(parens), added), macro=macro, parens=parens, added=added)
    body(PM, "CollectDeps").need("packageInfoMap[pkg.fullPackageName] = PackageInfo")
    body(PM, "ResolveDependence").need("sortPackageMap[pkg.fullPackageName] = pkg", "pkgs[pkgIndex] = pkg")
    a, b = bits(2)
    # With equal names, both maps retain one key. The second object
    # overwrites the first, then slot 0 is replaced from that map.
    first = I(a == b, 1, 0)
    witness("W16", A(a == b, first == 1), equal_names=a == b, slot0=first, slot1=z.IntVal(1))
    for line in (511, 530, 549):
        body("c/ConditionalCompilation", "EvalNodeCondition@" + str(line)).need(
            "evalResult.add(true)",
            "evalResult[0] = EvalCachedConditionExpr(condExpr)",
            "return evalResult[0]",
        )
    left, right = z.Bools("left right")
    store = z.K(z.BitVecSort(8), z.BoolVal(True))
    for test in (left, right):
        store = z.Store(store, K(0, 8), test)
    kept = z.Select(store, K(0, 8))
    witness("W17", A(N(left), right, kept != A(left, right)), left=left, right=right, kept=kept)


if __name__ == "__main__":
    when()
    revision()
    outputs()
    macros()
    plugins()
    boundary_inputs()
