import re

import z3 as z
from z3 import And, Bool, Bools, BoolVal, If, Implies, Ints, Not, Or

from toml import toml
from vc import lower, src
from versions import versions

workspace = src("cjpm/src/config/workspace")
target = src("cjpm/src/config/target")
profile = src("cjpm/src/config/profile")
wasm = src("cjpm/src/config/wasm_target")
topo = src("cjpm/src/implement/topological_sorting")


def config():
    member, exists, child, same, check, build, test, empty = Bools(
        "member exists child same check build test empty"
    )
    s = workspace("verifyMembers")
    g = s.guard(
        "checkWorkspaceDir && (absoluteMemberPath == currentPath || !checkParentDir(currentPath, absoluteMemberPath))",
        {
            "checkWorkspaceDir": check,
            "absoluteMemberPath == currentPath": same,
            "checkParentDir(currentPath, absoluteMemberPath)": child,
        },
    )
    s.branch(
        "workspace_descendant",
        g,
        True,
        lambda bad: Implies(And(check, Not(bad)), And(Not(same), child)),
        "verified directory is a strict descendant",
        And(check, Not(child)),
        "ignore equality",
    )
    s.need(
        "for (mem in COMMON_INFO.testMembers)",
        "if (!COMMON_INFO.buildMembers.contains(mem))",
        "return false",
    )
    g = s.guard(
        "!COMMON_INFO.buildMembers.contains(mem)", {"COMMON_INFO.buildMembers.contains(mem)": build}
    )
    s.branch(
        "workspace_test_subset",
        And(test, g),
        True,
        lambda bad: Implies(Not(bad), Implies(test, build)),
        "accepted test set is contained in build set",
    )
    s = workspace("verifyBuildMembers").need(
        "COMMON_INFO.buildMembers.add(all: COMMON_INFO.members)",
        "return false",
        "COMMON_INFO.buildMembers.add(absolutePath)",
    )
    allMembers = s.guard("buildMembers.isEmpty()", {"buildMembers.isEmpty()": empty})
    missing = s.guard("!directoryExists(memberPath)", {"directoryExists(memberPath)": exists})
    foreign = s.guard(
        "!COMMON_INFO.members.contains(absolutePath)",
        {"COMMON_INFO.members.contains(absolutePath)": member},
    )
    s.branch(
        "workspace_build_default",
        If(allMembers, member, And(build, Not(missing), Not(foreign))),
        True,
        lambda selected: And(Implies(selected, member), Implies(empty, selected == member)),
        "default build uses members and explicit selection excludes outsiders",
        If(empty, member, And(build, exists)),
        "skip canonical membership",
    )
    s = workspace("verifyTestMembers").need("COMMON_INFO.testMembers.add(all: COMMON_INFO.buildMembers)")
    g = s.guard("testMembers.isEmpty()", {"testMembers.isEmpty()": empty})
    s.branch(
        "workspace_default_tests",
        If(g, build, test),
        And(empty, Implies(build, member)),
        lambda yes: yes == build,
        "default tests follow restricted build set",
        member,
        "inherit all members",
    )
    s = workspace("CommonInfo.replaceTargetInfo").need(
        "if (this.isReplaced) { return true }",
        "this.isReplaced = true",
        "if (!mergeTargetConfig",
        "return false",
        "this.compileOption = currentInfo.compileOption",
    )
    replaced, success = Bools("replaced success")
    skip = s.guard("this.isReplaced", {"this.isReplaced": replaced})
    s.branch(
        "workspace_merge_once",
        Not(skip),
        replaced,
        lambda called: Not(called),
        "already replaced workspace bypasses merge",
    )
    nextFlag = Or(skip, BoolVal("this.isReplaced = true" in s.body))
    s.witness(
        "workspace_retry",
        Not(replaced),
        Not(success),
        nextFlag,
        firstReturn=Or(skip, success),
        flag=nextFlag,
        retry=Or(nextFlag, success),
    )
    s = target("resolveTargetInfo").need(
        "return (true, None)",
        "targetConfig.debugTargetInfo",
        "targetConfig.releaseTargetInfo",
        "return (false, None)",
        "return (true, Some(targetInfo))",
    )
    debug, present = Bools("debug present")
    absent = s.guard(
        "!targetConfigMap.contains(targetName)", {"targetConfigMap.contains(targetName)": present}
    )
    select = s.guard("isDebug", {"isDebug": debug})
    s.check(
        "target_profile",
        True,
        If(absent, 0, If(select, 1, 2)),
        If(absent, 0, If(select, 2, 1)),
        lambda tag: And((tag == 0) == Not(present), (tag == 1) == And(present, debug)),
        "missing target bypasses profiles and debug selects debug info",
        "exchange profiles",
    )
    failed = s.guard(
        "!replaceTargetInfo(path, targetInfo, profileTargetInfo, targetName, isTest)",
        {"replaceTargetInfo(path, targetInfo, profileTargetInfo, targetName, isTest)": success},
    )
    s.check(
        "target_resolution",
        True,
        (Or(absent, Not(failed)), And(Not(absent), Not(failed))),
        (Or(absent, Not(failed)), Not(absent)),
        lambda ok, some: And(Implies(some, ok), some == And(present, success), Implies(Not(present), ok)),
        "profile merge failure returns no usable target",
        "publish failed target",
    )
    s = target("mergeTargetConfig").need(
        "if (!success) { return false }", "resolvedTargetInfo ?? return true", "return replaceTargetInfo"
    )
    g = s.guard("!success", {"success": success})
    applied = Bool("applied")
    s.branch(
        "target_merge_result",
        If(g, False, Or(Not(present), applied)),
        True,
        lambda ok: And(Implies(ok, success), Implies(And(ok, present), applied)),
        "application failure propagates and resolution errors cannot be ignored",
        Or(Not(present), applied),
        "drop resolution failure",
    )
    s = target("replaceTargetInfo")
    g = s.guard(
        "isTest && !combineDependencies(path, oriInfo.testDependencies, newInfo.testDependencies, targetName)",
        {
            "isTest": test,
            "combineDependencies(path, oriInfo.testDependencies, newInfo.testDependencies, targetName)": success,
        },
    )
    s.branch(
        "target_test_dependencies",
        g,
        True,
        lambda bad: Not(bad) == Implies(test, success),
        "test map merge required only for test profile",
        Not(success),
        "remove test gate",
    )
    s = profile("TestProfile.compilationBoolOptionByName")
    s.need(
        "if (let Some(value) <- compilationOptionByName(name)) { value.asBool().getValue() } else { false }"
    )
    default = s.find(r"else \{ (false|true) \}")[1] == "true"
    val = Bool("value")
    s.branch(
        "profile_bool",
        If(present, val, default),
        True,
        lambda on: on == And(present, val),
        "missing boolean option cannot enable a feature",
        If(present, val, True),
        "enable missing option",
    )
    s = profile("TestProfile.compilationOptionByName").need("if (k == name) { return v }", "return None")
    k1, k2, q, v1, v2 = Ints("k1 k2 q v1 v2")

    def hit(k):
        return s.guard("k == name", {"k": k, "name": q})

    s.check(
        "profile_lookup",
        And(k1 != k2, v1 >= 0, v2 >= 0),
        If(hit(k1), v1, If(hit(k2), v2, -1)),
        If(hit(k1), v1, v2),
        lambda v: And((v >= 0) == Or(q == k1, q == k2), Implies(k2 == q, v == v2)),
        "two-field name lookup returns None for missing key",
        "return final field on miss",
    )
    s = wasm("canonicalWasmTarget")
    constants = dict(re.findall(r'const (WASM_\w+_TARGET): String = "([^"]+)"', s.prefix))
    groups = re.findall(r'const WASM_(\w+)_ALIASES: String = "([^"]+)"', s.prefix)
    entries = [
        (alias, constants["WASM_" + name + "_TARGET"])
        for name, text in groups
        for alias in text.split(", ")
    ]
    keys = [a for a, b in entries]
    rules = re.findall(r"if \((.*?)\) \{ return Some\((\w+)\)", s.body)

    def canonical(key, drop=False):
        env = {
            **{'"' + k + '"': j for j, k in enumerate(keys)},
            **{k: keys.index(v) for k, v in constants.items()},
            "target": key,
        }
        ret = z.IntVal(-1)
        for test, name in reversed(rules[int(drop) :]):
            ret = If(lower(test, env), env[name], ret)
        return ret

    out = canonical(q)
    s.check(
        "target_aliases",
        True,
        out,
        canonical(q, True),
        lambda v: And(
            *[Implies(q == j, v == keys.index(b)) for j, (_, b) in enumerate(entries)],
            (v < 0) == Or(q < 0, q >= len(keys)),
        ),
        "all advertised aliases and unknown spelling agree with canonical targets",
        "drop preview 1 group",
    )
    s.check(
        "target_idempotence",
        out >= 0,
        canonical(out),
        canonical(out, True),
        lambda v: v == out,
        "canonicalization is idempotent",
        "omit preview 1 on repeat",
    )
    s = wasm("canonicalizeWasmTargetKeys").need(
        "targetConfigMap.remove(keys[0])", "targetConfigMap.add(canonical, config)"
    )
    g = s.guard("keys.size == 1 && keys[0] != canonical", {"keys.size": q, "keys[0]": k1, "canonical": k2})
    s.branch(
        "target_unique_move",
        g,
        q >= 0,
        lambda move: Implies(move, And(q > 0, q < 2, k1 != k2)),
        "rename only a unique noncanonical key",
        And(q >= 1, k1 != k2),
        "permit conflicting aliases",
    )
    s = wasm("checkWasmTargetSections").need("continue", "valid = false")
    g = s.guard("keys.size <= 1", {"keys.size": q})
    s.branch(
        "target_conflict",
        And(success, g),
        q >= 0,
        lambda valid: And(Implies(valid, q < 2), Implies(Not(success), Not(valid))),
        "conflicts accumulate across target sections",
        g,
        "reset previous failure",
    )


def cycles():
    s = topo("dependencyAnalysis")
    d, q, r = Ints("degree queue deferred")
    zero = s.guard("topoData.indegrees[i] == 0", {"topoData.indegrees[i]": d})
    delta = int(s.find(r"indegrees\[v\] -= (\d+)")[1])
    release = s.guard("topoData.indegrees[v] == 0", {"topoData.indegrees[v]": d - delta})
    s.branch(
        "graph_release",
        release,
        d >= 1,
        lambda ready: ready == (d == 1),
        "exactly last removed dependency releases vertex",
        zero,
        "test before decrement",
    )
    s.check(
        "graph_degree",
        d >= 1,
        d - delta,
        d + delta,
        lambda new: And(new >= 0, new < d),
        "edge removal decreases nonnegative degree",
        "increment indegree",
    )
    g = s.guard("queue.size == 0 && curQueue.size != 0", {"queue.size": q, "curQueue.size": r})
    s.need("queue.add(all: curQueue)", "curQueue.clear()")
    s.check(
        "graph_frontier",
        And(q >= 0, r >= 0),
        (If(g, r, q), If(g, 0, r)),
        (If(g, r, q), r),
        lambda a, b: And(a + b == q + r, Implies(q + r > 0, a > 0)),
        "batch rollover preserves queued work and avoids premature stop",
        "retain transferred batch",
    )
    s = topo("lackPackageCheck")
    source, binary = Bools("source binary")
    g = s.guard(
        "!topoData.sourceCodePkgList.contains(packageName) && !topoData.binaryPkgList.contains(packageName)",
        {
            "topoData.sourceCodePkgList.contains(packageName)": source,
            "topoData.binaryPkgList.contains(packageName)": binary,
        },
    )
    s.branch(
        "graph_missing",
        g,
        True,
        lambda missing: Not(missing) == Or(source, binary),
        "source or binary availability discharges dependency",
        Not(source),
        "ignore binary list",
    )
    s = topo("topoSort").need(
        "if (numModules == 0) { return true }",
        "indegrees[name] += 1",
        "dependencyAnalysis(topoData)",
        "printCyclicDependency(topoData) return false",
    )
    # Exhaustive symbolic directed graph on three named modules, self loops
    # included. Batch Kahn elimination versus transitive closure (Warshall).
    V = range(3)
    edges = [[Bool(f"e{u}{v}") for v in V] for u in V]
    paths = edges
    for w in V:
        paths = [[Or(paths[u][v], And(paths[u][w], paths[w][v])) for v in V] for u in V]
    cyclic = Or(*[paths[v][v] for v in V])
    done = [BoolVal(False)] * 3
    for _ in V:
        degree = [sum(If(And(edges[u][v], Not(done[u])), 1, 0) for u in V) for v in V]
        done = [Or(done[v], z.substitute(zero, (d, degree[v]))) for v in V]
    count = sum(If(v, 1, 0) for v in done)
    failed = s.guard(
        "topoData.readyPkgs.size != numModules", {"topoData.readyPkgs.size": count, "numModules": 3}
    )
    s.branch(
        "graph_cycle_3",
        failed,
        True,
        lambda reject: reject == cyclic,
        "Kahn count rejects exactly graphs with a cycle on three vertices",
        count == 0,
        "miss cycles alongside independent work",
    )
    s = topo("checkSubPkgDep")
    seen, ok = Bools("seen ok")
    g = s.guard(
        "!usedPkg.contains(subPkg) && !checkSubPkgDep(superPkg, edges, subPkg, usedPkg)",
        {"usedPkg.contains(subPkg)": seen, "checkSubPkgDep(superPkg, edges, subPkg, usedPkg)": ok},
    )
    s.branch(
        "graph_visited",
        g,
        True,
        lambda fail: If(seen, Not(fail), fail == Not(ok)),
        "visited descendants are skipped and fresh errors propagate",
        Not(ok),
        "revisit known descendant",
    )


def cjpm():
    versions()
    toml()
    config()
    cycles()
