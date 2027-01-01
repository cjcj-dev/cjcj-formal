"""DAG induction, workspace boundaries, cache key material and reuse."""

import re
from z3 import (
    And,
    BitVecVal,
    BitVecs,
    Bool,
    Bools,
    Concat,
    Contains,
    Distinct,
    If,
    Implies,
    IndexOf,
    Int,
    IntVal,
    Ints,
    Not,
    Or,
    String,
    SubString,
)
from vcgen import Source, count, in_range, read

GRAPH = "cjpm/src/util/graph"
WS = "cjpm/src/config/workspace"
BUILD = "cjpm/src/implement/build_parallel"
s = Source(GRAPH, "DAGBuilder.add")
s.need(
    "assertion { !graph.contains(id) }",
    "assertion { graph.contains(all: incoming) }",
    "if (graph.contains(id)) { return }",
    "roots.add(id)",
    "where graph.contains(node)",
    "out.add(id)",
    "toposort.add(id)",
    "graph.add(id, (incoming, ArrayList()))",
)
size, p, q, i = Ints("size predecessor other id")
existing = in_range(i, 0, size - 1)
# Ranks model graph membership in the insertion order, -1 denotes absent.
add = Not(s.expr("graph.contains(id)", {"graph.contains(id)": existing}).val)
s.v(
    "dag_duplicate_idempotent",
    [existing],
    If(add, size + 1, size),
    size + 1,
    size,
    "remove duplicate return",
)
old = [in_range(p, 0, size - 1), in_range(q, 0, size - 1), i == size]
s.v(
    "dag_append_preserves_ranks",
    old,
    If(add, size, -1),
    size - 1,
    lambda t: And(p < t, q < t),
    "insert before final predecessor",
)
# Insert a fourth vertex into an arbitrary ordered three-node DAG.
# Check the diagonal of the transitive closure, independently of ranks.
old01, old02, old12, in0, in1, in2 = Bools("old01 old02 old12 in0 in1 in2")


def cyclic(reverse=False):
    edges = {(0, 1): old01, (0, 2): old02, (1, 2): old12}
    for k, edge in enumerate((in0, in1, in2)):
        edges[(3, k) if reverse and k == 0 else (k, 3)] = And(add, edge)
    for k in range(4):
        edges = {
            (u, v): Or(edges.get((u, v), False), And(edges.get((u, k), False), edges.get((k, v), False)))
            for u in range(4)
            for v in range(4)
        }
    return Or([edges[u, u] for u in range(4)])


s.v(
    "dag_extension_no_cycle",
    [size == 3, i == size],
    cyclic(),
    cyclic(True),
    False,
    "reverse one incoming edge",
)
root = s.expr("incoming.size == 0", {"incoming.size": p})
root.case("dag_root_exact", [p >= 0], Not(p > 0), "==", "!=")
debug = Source("cjpm/src/util/errors", "assertion", 58)
debug.need("(_: () -> Bool): Unit { }")
assert read(debug.anchor["file"])[0][56] == "@When[!debug]"
s.discrepancy(
    "release_self_edge",
    43,
    "graph.add(id, (incoming, ArrayList()))",
    [size == 0, i == 0, p == i, add, Not(in_range(p, 0, size - 1))],
    dict(size=size, node=i, incoming=p),
)
hasData = Bool("dataPresent")
s.need("if (let Some(data) <- data) { this.data.add(id, data) }")
s = Source(GRAPH, "DAG.filterGraph").need(
    "cond(id, this._data[id])", "state.filterEdges", "if (state.indeg.isEmpty()) { Some(id) }"
)
s.discrepancy(
    "optional_data",
    101,
    "this._data[id]",
    [size == 0, i == 0, add, Not(hasData)],
    dict(node=i, stored=hasData),
)
a, b, c, d, e, f = Bools("ab ac ad bc bd cd")
u, v = Bools("keepA keepB")
s.v(
    "dag_filtered_root_promotion",
    [Or(a, b)],
    Not(Or(And(a, u), And(b, v))),
    Not(Or(a, b)),
    And(Implies(a, Not(u)), Implies(b, Not(v))),
    "use original indegree",
)
s = Source(GRAPH, "DAG.filterVertices").need(
    "for (k in removed)",
    "adj[i].add(j)",
    "where !removed.contains(j)",
    "where !removed.contains(i)",
    "incoming.add(i)",
)
g = s.expr(
    "adj[i].contains(k) && adj[k].contains(j)", {"adj[i].contains(k)": a, "adj[k].contains(j)": d}
)


def contract(order, mut=False):
    adj = {(0, 1): a, (0, 2): b, (0, 3): c, (1, 2): d, (1, 3): e, (2, 3): f}
    for k in order:
        for i in range(4):
            for j in range(4):
                args = {
                    "adj[i].contains(k)": adj.get((i, k), False),
                    "adj[k].contains(j)": adj.get((k, j), False),
                }
                edge = g("&&", "||", args) if mut else g(updates=args)
                adj[i, j] = Or(adj.get((i, j), False), edge)
    return adj


ab = contract([1, 2])
s.v(
    "dag_contraction_reachability",
    [],
    ab[0, 3],
    contract([1])[0, 3],
    Or(c, And(a, e), And(b, f), And(a, d, f)),
    "omit second removed vertex",
)
s.v(
    "dag_contraction_order_independent",
    [],
    ab[0, 3],
    contract([2])[0, 3],
    contract([2, 1])[0, 3],
    "skip first intermediate",
)
s.v(
    "dag_contraction_no_back_edges",
    [],
    ab[3, 0],
    contract([1, 2], True)[3, 0],
    False,
    "disjoin path legs",
)
s = Source(GRAPH, "DAG.traverseReverse", 167).need(
    "visited.add(from)", "graph[cur].indeg", "visited.add(item)", "stack.addLast(item)"
)
g = s.expr(
    "!visited.contains(item) && entryCondition(item)",
    {"visited.contains(item)": u, "entryCondition(item)": v},
)
g.case("dag_reverse_respects_boundary", [Not(v)], False, "&&", "||")
take2 = g(updates={"visited.contains(item)": Or(u, g.val)})
s.v(
    "dag_diamond_single_enqueue",
    [Not(u), v],
    count([g.val, take2]),
    count([g.val, g.val]),
    1,
    "mark visited only after dequeue",
)

s = Source("cjpm/src/config/common_util", "checkParentDir").need(
    "dir1.split(PATH_SPLIT_CHAR)",
    "dir2.split(PATH_SPLIT_CHAR)",
    "for (index in 0..arr1.size)",
    "return true",
)
n, m = Ints("parentDepth childDepth")
x, y, z, t = Ints("x y z t")
longer = s.expr("arr1.size > arr2.size", {"arr1.size": n, "arr2.size": m})
diff = s.expr("arr1[index] != arr2[index]", {"arr1[index]": x, "arr2[index]": y})


def prefix(tooLong=longer.val, second=True):
    return Not(
        Or(tooLong, diff.val, And(n == 2, second, diff(updates={"arr1[index]": z, "arr2[index]": t})))
    )


s.v(
    "workspace_component_not_text_prefix",
    [x == y, z != t, n == 2, m >= 2],
    prefix(),
    prefix(second=False),
    False,
    "skip last component",
)
s.v(
    "workspace_canonical_alias",
    [n == m, in_range(n, 1, 2), x == y, z == t],
    prefix(),
    prefix(longer(">", ">=")),
    True,
    "make depth check strict",
)
s.v("workspace_parent_depth", [n == 2, m == 1], prefix(), prefix(False), False, "drop depth check")
s = Source(WS, "verifyMembers").need(
    "getCanonicalPath(rootPath)",
    "getCanonicalPath(realPath)",
    "COMMON_INFO.members.add(absoluteMemberPath)",
    "if (k == v) { continue }",
    "checkParentDir(COMMON_INFO.members[k], COMMON_INFO.members[v])",
    "verifyBuildMembers",
    "verifyTestMembers",
    "for (mem in COMMON_INFO.testMembers)",
    "!COMMON_INFO.buildMembers.contains(mem)",
)
strict, equal, within = Bools("check rootEqual child")
g = s.expr(
    "checkWorkspaceDir && (absoluteMemberPath == currentPath || !checkParentDir(currentPath, absoluteMemberPath))",
    {
        "checkWorkspaceDir": strict,
        "absoluteMemberPath": x,
        "currentPath": y,
        "checkParentDir(currentPath, absoluteMemberPath)": within,
    },
)
g.case("workspace_root_excluded", [strict, within, x == y], True, "==", "!=")
g.case("workspace_outside_excluded", [strict, Not(within), x != y], True, "||", "&&")
g.case("workspace_strict_child_allowed", [strict, within, x != y], False, "!", "")
s.v(
    "workspace_nesting_symmetric",
    [Not(And(u, v))],
    Not(Or(u, v)),
    Not(u),
    And(Not(v), Not(u)),
    "inspect only forward pair",
)
members, build, test = BitVecs("members build test", 8)


def subset(left, right):
    return left & ~right == 0


ok = And(subset(build, members), subset(test, members), subset(test, build))
s.v(
    "workspace_test_implies_build",
    [],
    ok,
    And(subset(build, members), subset(test, members)),
    lambda valid: Implies(valid, subset(test, build)),
    "omit final test subset loop",
)
for kind, default, request in [("Build", members, build), ("Test", build, test)]:
    s = Source(WS, "verify" + kind + "Members")
    target = kind.lower() + "Members"
    src = "members" if kind == "Build" else "buildMembers"
    s.need(
        "if (" + target + ".isEmpty())",
        "COMMON_INFO." + target + ".add(all: COMMON_INFO." + src + ")",
        "!directoryExists(memberPath)",
        "getCanonicalPath(memberPath)",
        "!COMMON_INFO.members.contains(absolutePath)",
        "COMMON_INFO." + target + ".add(absolutePath)",
    )
    final = If(request == 0, default, request)
    s.v(
        "workspace_" + kind.lower() + "_defaults",
        [request == 0, subset(default, members)],
        final,
        request,
        default,
        "drop default expansion",
    )
    s.v(
        "workspace_" + kind.lower() + "_explicit_isolation",
        [request != 0, subset(request, default)],
        final,
        default | request,
        request,
        "merge omitted defaults",
    )
    s.v(
        "workspace_" + kind.lower() + "_reject_foreign",
        [Not(subset(request, members))],
        subset(request, members),
        request & members != 0,
        False,
        "accept any matching member",
    )

s = Source(BUILD, "Rebuilder.init")
s.need(
    "dirtyGraph.toposort.size",
    "BoundedFileLogger(tasksCount)",
    "match (jobs) { case None => None case Some(maxJobs) => Some(Semaphore(maxJobs)) }",
    "match (jobs) { case None => None case Some(maxJobs) => createJobserver(maxJobs) }",
)
jobs = Int("jobs")
specified = Bool("specified")
s.v(
    "cache_rebuild_parallel_budget",
    [jobs > 0],
    If(specified, jobs, -1),
    If(specified, jobs + 1, -1),
    lambda sem: And((sem > 0) == specified, Implies(specified, sem == jobs)),
    "off by one semaphore",
)
s.v(
    "cache_rebuild_jobserver_optional",
    [jobs > 0],
    If(specified, jobs, -1),
    If(specified, jobs, 1),
    lambda arg: Implies(Not(specified), arg == -1),
    "create jobserver on None",
)
s = Source(BUILD, "PackageSource.incHash")
s.need(
    "it.isRegular()",
    "let name = it.name",
    "File.readFrom(it.path)",
    '"${name.size}:${name}${source.size}:${source}"',
    "unorderedHash",
)
reg, cj, testing = Bools("reg cj test")
g = s.expr(
    'it.isRegular() && it.name.endsWith(".cj") && !it.name.endsWith("_test.cj")',
    {"it.isRegular()": reg, 'it.name.endsWith(".cj")': cj, 'it.name.endsWith("_test.cj")': testing},
)
g.case("cache_production_input", [reg, cj, Not(testing)], True, "!", "")
g.case("cache_test_exclusion", [reg, cj, testing], False, "&& !", "|| !")
g.case("cache_regular_files_only", [cj, Not(reg)], False, "it.isRegular()", "true")
# Explicit byte sequences before hashing. Two nonempty chunks, lengths 1+2 or 2+1.
left, right = Bools("leftSplit rightSplit")
a1, b1, c1, a2, b2, c2 = BitVecs("a1 b1 c1 a2 b2 c2", 8)


def frame(cut, a, b, c):
    return If(
        cut,
        Concat(BitVecVal(49, 8), BitVecVal(58, 8), a, BitVecVal(50, 8), BitVecVal(58, 8), b, c),
        Concat(BitVecVal(50, 8), BitVecVal(58, 8), a, b, BitVecVal(49, 8), BitVecVal(58, 8), c),
    )


distinct = Or(left != right, a1 != a2, b1 != b2, c1 != c2)
encoded = frame(left, a1, b1, c1) != frame(right, a2, b2, c2)
s.v(
    "cache_filename_content_boundary",
    [distinct],
    encoded,
    Concat(a1, b1, c1) != Concat(a2, b2, c2),
    True,
    "remove name and source lengths",
)
s = Source(BUILD, "CompilerOptions.fromArgs").need(
    'map { arg: String => "${arg.size}:${arg}" }', 'collectString(delimiter: "")', "encoded.hashCode()"
)
s.v(
    "cache_argument_split",
    [left != right, a1 == a2, b1 == b2, c1 == c2],
    encoded,
    Concat(a1, b1, c1) != Concat(a2, b2, c2),
    True,
    "join argv with no framing",
)
s.v(
    "cache_option_order",
    [a1 != c1],
    frame(left, a1, b1, c1) != frame(Not(left), If(left, b1, c1), If(left, c1, a1), If(left, a1, b1)),
    a1 + b1 + c1 != c1 + b1 + a1,
    True,
    "replace ordered encoding by commutative sum",
)
s = Source(BUILD, "pluginCacheKey").need(
    'if (pkg.pluginArgs.isEmpty()) { return "" }',
    "pkg.pluginArgs.clone()",
    "inputs.add(all: pkg.pluginHashes)",
    "CompilerOptions.fromArgs(inputs)",
)


# One plugin argument followed by two hashes, all one byte here.
def plugin_changed(start=0, end=3):
    p = [a1, b1, c1][start:end]
    q = [a2, b2, c2][start:end]
    return Or([x != y for x, y in zip(p, q)])


s.v(
    "cache_plugin_content_invalidation",
    [Or(b1 != b2, c1 != c2)],
    plugin_changed(),
    plugin_changed(end=1),
    True,
    "omit plugin hashes",
)
s.v(
    "cache_plugin_flag_invalidation",
    [a1 != a2],
    plugin_changed(),
    plugin_changed(start=1),
    True,
    "omit plugin arguments",
)
s = Source(BUILD, "IncrementalCache.hashDependencies").need(
    "sort(pairs, by: { a, b => a[0].compare(b[0]) })",
    "hasher.write(id.hashCode())",
    "hasher.write(hash)",
)


def stream(i, j, h, k):
    return [If(i < j, i, j), If(i < j, h, k), If(i < j, j, i), If(i < j, k, h)]


s.v(
    "cache_dependency_permutation",
    [x != y],
    stream(x, y, z, t),
    [x, z, y, t],
    stream(y, x, t, z),
    "skip task sort",
)
# The second association is held fixed, with distinct task IDs.
peer = Int("peer")


def stream_changes(ids=True):
    lhs, rhs = stream(x, peer, z, t), stream(y, peer, z, t)
    return Or([lhs[i] != rhs[i] for i in (range(4) if ids else (1, 3))])


s.v(
    "cache_dependency_identity",
    [Distinct(x, y, peer)],
    stream_changes(),
    stream_changes(False),
    True,
    "erase task name hash",
)
s.v(
    "cache_dependency_reassignment",
    [x != y, z != t],
    stream(x, y, z, t)[1] != stream(x, y, t, z)[1],
    z + t != t + z,
    True,
    "sum payloads independently of keys",
)
s = Source(BUILD, "IncrementalCache.cachedDependencies").need(
    "for (id in dependencies)",
    "if (let Some(hash) <- readOutputHash(id))",
    "pairs.add((id.toString(), hash))",
)
present = count([a, b, c])
s.v(
    "cache_missing_not_materialized",
    [Not(a)],
    present,
    1 + count([b, c]),
    lambda n: n < 3,
    "assume zero for first missing output",
)
s = Source(BUILD, "IncrementalCache.computeDependenciesHash").need(
    "return None", "Some(hashDependencies(cachedDeps))"
)
miss = s.expr(
    "dependencies.size != cachedDeps.size", {"dependencies.size": IntVal(3), "cachedDeps.size": present}
)
miss.case("cache_complete_before_reuse", [], Not(And(a, b, c)), "!=", "<")
s = Source(BUILD, "ArtifactGroup.incHash").need(
    "case (Some(ph), Some(ch))",
    "primary.path",
    "cjo.path",
    "artifact.incHash() ?? return None",
    "additional:",
    "case _ => None",
)
s.v(
    "cache_primary_and_cjo",
    [c],
    And(a, b, c),
    And(Or(a, b), c),
    Not(Or(Not(a), Not(b))),
    "allow just one primary output",
)
s.v(
    "cache_additional_required", [a, b, Not(c)], And(a, b, c), And(a, b), False, "skip missing companion"
)
s = Source(BUILD, "Task.readValidCachedValue").need(
    "cache.readValue(id)", "T.deserialize(dm)", "this.value = result", "return true", "return false"
)
gate = s.expr(
    "validateCached(result) && let Some(storedHash) <- cache.readOutputHash(id) && result.incHash() == storedHash",
    {
        "validateCached(result)": a,
        "let Some(storedHash) <- cache.readOutputHash(id)": b,
        "result.incHash()": x,
        "storedHash": y,
    },
)
gate.case("cache_schema_invalid", [Not(a), b, x == y], False, "validateCached(result)", "true")
gate.case("cache_output_changed", [a, b, x != y], False, "==", "!=")
gate.case(
    "cache_absent_output_hash",
    [a, Not(b)],
    False,
    "let Some(storedHash) <- cache.readOutputHash(id)",
    "true",
)
s = Source(BUILD, "Rebuilder.canCutoffEarly").need(
    "if (id.isDerived) { return false }", "case (Some(depsHash), Some(inputHash))", "case _ => false"
)
gate = s.expr(
    "depsHash == inputHash && taskStorage[id].readValidCachedValue()",
    {"depsHash": x, "inputHash": y, "taskStorage[id].readValidCachedValue()": a},
)
s.v("cache_derived_must_rebuild", [b], And(Not(b), gate.val), gate.val, False, "remove derived guard")
gate.case("cache_stale_input", [a, x != y], False, "==", "!=")
gate.case("cache_failed_validation", [Not(a), x == y], False, "&&", "||")

# The lexical key is a sequence of field values when components contain
# no separator. Read both the writer's interpolation order and reader indices.
writer = Source(BUILD, "TaskId.toString")
reader = Source(BUILD, "TaskId.fromString")
sep, limit, bar = reader.capture(
    r'value.split\("(.)", (\d+)\) let values = splitted\[1\].split\("(.)"\)'
)
assert limit == "2" and sep == "~" and bar == "|"
compile_fields = ["fullName", "target", "debug", "mock", "outputType", "sourceSetDir"]


def order(kind):
    (template,) = writer.capture(r"case " + kind + r'\([^)]*\) => "([^"]+)"')
    tag, raw = template.split(sep, 1)
    fields = [re.fullmatch(r"\$\{(\w+)\}", part)[1] for part in raw.split(bar)]
    return tag, fields


def decoder(tag):
    (block,) = reader.capture('case "' + tag + r'" => (.*?) case ')
    return list(map(int, re.findall(r"values(?:\[|\.get\()(\d+)", block)))


for kind in ["Compile", "Link", "Monitor"]:
    tag, order_fields = order(kind)
    assert tag == kind.lower()
    schema = [key for key in compile_fields if kind != "Monitor" or key != "outputType"]
    args = {k: (Bool(k) if k in ("debug", "mock") else Int(k)) for k in schema}
    fields = [args[k] for k in order_fields]
    decode = decoder(tag)
    out = [fields[i] for i in decode]
    mut = list(out)
    if kind == "Compile":
        mut[2], mut[3] = out[3], out[2]
    if kind == "Link":
        mut[1] = out[0]
    if kind == "Monitor":
        mut[-1] = IntVal(0)
    reader.v(
        "cache_" + tag + "_roundtrip",
        [],
        out,
        mut,
        list(args.values()),
        {
            "Compile": "swap debug and mock reads",
            "Link": "use module for target",
            "Monitor": "ignore source set",
        }[kind],
    )
    # Two keys differ only in these fields. Compare the symbolic token streams.
    selected = {
        "Compile": ("debug", "mock"),
        "Link": ("target", "outputType"),
        "Monitor": ("sourceSetDir",),
    }[kind]
    changes = {k: Bool("changed_" + k) for k in schema}
    writer.v(
        "cache_" + tag + "_discriminates_variants",
        [Or([changes[k] for k in selected])],
        Or([changes[k] for k in order_fields]),
        Or([changes[k] for k in order_fields if k != selected[0]]),
        True,
        "drop " + selected[0] + " from " + tag,
    )
tag, read_fields = order("ReadPackageSource")
assert read_fields == ["fullName", "sourceSetDir"] and decoder(tag) == [0, 1]
srcDir = String("srcDir")
cut = IndexOf(srcDir, bar, 0)
decoded = If(cut < 0, srcDir, SubString(srcDir, 0, cut))
reader.v(
    "cache_package_directory_with_tilde",
    [Not(Contains(srcDir, bar)), Contains(srcDir, sep)],
    decoded,
    SubString(srcDir, 0, IndexOf(srcDir, sep, 0)),
    srcDir,
    "split on every tilde",
)
reader.discrepancy(
    "task_dir_delimiter",
    1061,
    "values.get(1)",
    [srcDir == "src|extra", decoded != srcDir],
    dict(directory=srcDir, readBack=decoded),
)
raw = String("rawTask")
num = If(Contains(raw, sep), 2, 1)
reader.discrepancy(
    "task_missing_separator",
    1059,
    "splitted[1]",
    [raw == "read", num <= 1],
    dict(raw=raw, parts=num, readIndex=IntVal(1)),
)
arity = Int("arity")
for tag, line in [("compile", 1071), ("link", 1089), ("monitor", 1080)]:
    required = max(decoder(tag)[:-1])
    data = ["pkg", "native", "true", "false"][:required]
    encoded = tag + sep + bar.join(data)
    reader.discrepancy(
        "task_short_" + tag,
        line,
        "values[" + str(required) + "]",
        [raw == encoded, arity == len(encoded.split(sep, 1)[1].split(bar)), arity <= required],
        dict(raw=raw, fields=arity, requiredIndex=IntVal(required)),
    )
