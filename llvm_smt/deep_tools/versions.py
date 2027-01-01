"""Numeric version triples, candidate selection and lock serialization."""

import re
import operator
from z3 import (
    And,
    Array,
    BitVecs,
    Bool,
    BoolVal,
    Bools,
    Concat,
    Distinct,
    If,
    Int,
    IntSort,
    IntVal,
    Ints,
    Not,
    Or,
    UGT,
    ULT,
)
from vcgen import Source, count, in_range, ordered, read, swap_sort

VER = "cjpm/src/config/dep_version"
DEP = "cjpm/src/implement/dep_engine"
LOCK = "cjpm/src/config/lock"
MAX = 2**63 - 1
s = Source(VER, "SingleVersion.init", 33)
indices = [
    int(s.capture(r"this." + c + r"Version = Int64.parse\(verArr\[(\d+)\]\)")[0])
    for c in ("major", "minor", "patch")
]
x, y, z = Ints("major minor patch")
parts = [x, y, z]
valid = [in_range(t, 0, MAX) for t in parts]
s.v(
    "version_triple_decoding",
    valid,
    [parts[i] for i in indices],
    [x, z, y],
    parts,
    "swap minor and patch indices",
)
n = Int("components")
s.need('let verArr = version.split(".")')
# The constructor has no sign check. A negative input lies outside the
# nonnegative domain of the comparator and carry proofs.
s.discrepancy(
    "negative_component",
    35,
    "Int64.parse(verArr[0])",
    [x == -1, y == 0, z == 0, Not(And(valid))],
    dict(major=x, minor=y, patch=z),
)
s.discrepancy(
    "short_version", 36, "verArr[1]", [n == 1, n <= indices[1]], dict(fields=n, index=IntVal(indices[1]))
)
s.discrepancy(
    "extra_version",
    37,
    "verArr[2]",
    [n == 4, n > max(indices) + 1],
    dict(fields=n, consumed=IntVal(max(indices) + 1)),
)

s = Source(VER, "SingleVersion.compare")
fields = re.findall(
    r"if \(this\.(\w+) != that\.\1\) \{ return if \(this\.\1 (>|<) that\.\1\) \{ Ordering.GT \} else \{ Ordering.LT \}",
    s.text,
)
s.need("return Ordering.EQ")
keys = ["majorVersion", "minorVersion", "patchVersion"]
assert [k for k, _ in fields] == keys
a, b, c = [BitVecs(t + "0 " + t + "1 " + t + "2", 63) for t in "abc"]


def compare(p, q, reverse="", skip="", eq=0):
    result = IntVal(eq)
    for key, op in reversed(fields):
        if key == skip:
            continue
        i = keys.index(key)
        gt = (UGT if (op == ">") != (key == reverse) else ULT)(p[i], q[i])
        result = If(p[i] == q[i], result, If(gt, 1, -1))
    return result


ab = compare(a, b)
s.v(
    "version_major_dominates",
    [UGT(a[0], b[0]), ULT(a[1], b[1])],
    ab,
    compare(a, b, keys[0]),
    1,
    "reverse major",
)
s.v(
    "version_minor_before_patch",
    [a[0] == b[0], ULT(a[1], b[1]), UGT(a[2], b[2])],
    ab,
    compare(a, b, skip=keys[1]),
    -1,
    "omit minor",
)
s.v(
    "version_order_embedding",
    [],
    ab,
    compare(a, b, keys[2]),
    lambda r: (r > 0) == UGT(Concat(*a), Concat(*b)),
    "reverse patch",
)
s.v(
    "version_antisymmetric",
    [],
    ab + compare(b, a),
    compare(a, b, eq=1) + compare(b, a, eq=1),
    0,
    "equal branch GT",
)
s.v(
    "version_transitive",
    [ab > 0, compare(b, c) > 0],
    compare(a, c),
    compare(a, c, skip=keys[0]),
    1,
    "drop major at composed comparison",
)


def step(up, values, fault=""):
    src = Source(VER, "SingleVersion." + ("upgrade" if up else "downgrade"))
    dst = list(values)
    for i, key in enumerate(keys):
        test, limit = src.capture(r"if \(this\." + key + r" ([<>]) (Int64.Max|0)\)")
        op, amount = src.capture(r"this\." + key + r" ([+-])= (\d+)")
        cond = (operator.lt if test == "<" else operator.gt)(
            values[i], MAX if limit == "Int64.Max" else 0
        )
        if fault == "stop" + str(i):
            cond = BoolVal(False)
        adj = (1 if op == "+" else -1) * int(amount)
        branch = list(values)
        branch[i] = values[i] + adj
        for j in range(i + 1, 3):
            reset = src.capture(
                r"if \(this\." + key + r" [^{}]+\) \{ [^{}]*?this\." + keys[j] + r" = (0|Int64.Max)"
            )[0]
            branch[j] = values[j] if fault == "keep" + str(j) else (0 if reset == "0" else MAX)
        dst = [If(cond, new, old) for new, old in zip(branch, dst)]
    return src, dst


def rank(t):
    return (t[0] * (MAX + 1) + t[1]) * (MAX + 1) + t[2]


top = (MAX + 1) ** 3 - 1
for up, word, edge, reset, delta in [(True, "upgrade", MAX, 0, 1), (False, "downgrade", 0, MAX, -1)]:
    s, out = step(up, parts)

    def broken(f):
        return step(up, parts, f)[1]

    s.v(
        word + "_unit_distance",
        valid + [rank(parts) != (top if up else 0)],
        rank(out),
        rank(broken("stop2")),
        rank(parts) + delta,
        "omit patch update",
    )
    s.v(
        word + "_minor_carry",
        valid + [z == edge, y != edge],
        out,
        broken("keep2"),
        [x, y + delta, reset],
        "omit patch reset",
    )
    s.v(
        word + "_major_carry",
        valid + [z == edge, y == edge, x != edge],
        out,
        broken("keep1"),
        [x + delta, reset, reset],
        "omit minor reset",
    )
    s.v(
        word + "_inverse",
        valid + [x != edge],
        step(not up, out)[1],
        step(not up, broken("stop0"))[1],
        parts,
        "disable major transition",
    )

s = Source(VER, "RequireRange.isMatchWith")
l, h, v = Ints("floor ceil candidate")
g = s.expr(
    "(this.floor <= version) && (this.ceil >= version)", {"this.floor": l, "this.ceil": h, "version": v}
)
g.case("range_inclusive_lower", [v == l, l < h], True, "<=", "<")
g.case("range_inclusive_upper", [v == h, l < h], True, ">=", ">")
g.case("range_empty_reject", [l > h], False, "&&", "||")
s = Source(VER, "RequireVersion.init", 124)
s.need(
    "floor == SingleVersion.maxVersion()",
    "valid = false",
    "floor.upgrade()",
    "ceil == SingleVersion.minVersion()",
    "valid = false",
    "ceil.downgrade()",
    "if (valid && floor <= ceil)",
    "ranges.add(RequireRange(floor, ceil))",
)
lo, hi = Bools("openLow openHigh")


def accepts(dropLo=False, dropHi=False, allowInvalid=False):
    low = If(And(lo, l < top, not dropLo), l + 1, l)
    high = If(And(hi, h > 0, not dropHi), h - 1, h)
    ok = Or(allowInvalid, Not(Or(And(lo, l == top), And(hi, h == 0))))
    return And(ok, low <= high, g(updates={"this.floor": low, "this.ceil": high}))


bounds = [in_range(i, 0, top) for i in (l, h, v)]
raw = And(If(lo, v > l, v >= l), If(hi, v < h, v <= h))
s.v("range_open_normalization", bounds, accepts(), accepts(dropLo=True), raw, "skip lower upgrade")
s.v(
    "range_adjacent_open_gap",
    bounds + [lo, hi, h == l + 1],
    accepts(),
    accepts(dropHi=True),
    False,
    "skip upper downgrade",
)
s.v(
    "range_extreme_open_empty",
    bounds + [Or(And(lo, l == top), And(hi, h == 0))],
    accepts(),
    accepts(allowInvalid=True),
    False,
    "forget invalid marker",
)
s = Source(VER, "RequireVersion.isMatchWith", 197).need(
    "for (reqRange in this.ranges)", "if (reqRange.isMatchWith(version)) { return true }", "return false"
)
r2 = g(updates={"this.floor": h + 2, "this.ceil": h + 5})
s.v(
    "range_disjunction_gap",
    [l <= h],
    Or(g.val, r2),
    And(g.val, r2),
    And(v >= l, v <= h + 5, v != h + 1),
    "require all ranges",
)
s = Source(VER, "RequireVersion.isSingleVersion")
g1 = s.expr(
    "(this.ranges.size == 1) && (this.ranges[0].floor == this.ranges[0].ceil)",
    {"this.ranges.size": n, "this.ranges[0].floor": l, "this.ranges[0].ceil": h},
)
g1.case("singleton_multiple_ranges", [n > 1, l == h], False, "&&", "||")
g1.case("singleton_nonzero_span", [n == 1, l < h], False, "== this.ranges", "<= this.ranges")

s = Source(DEP, "DepRecord.combineRecords")
s.need(
    "if (!combineOutputType(other.outputType)) { return false }",
    "this.requires.add(all: other.requires)",
)
sources = re.findall(
    r"for \(version in (\w+)\.available\) \{ var conflictFlag = false for \(req in this.requires\) \{ if \(!req.isMatchWith\(version\)\) \{ conflictFlag = true break \} \} if \(!conflictFlag\) \{ combinedAvailable.add\(version\)",
    s.text,
)
assert sources == ["this", "other"]
(direction,) = s.capture(r"SingleVersion\(l\) ([<>]) SingleVersion\(r\)")
a0, b0, ok = Bools("catalogA catalogB compatible")
l2, h2 = Ints("floor2 ceil2")
p, q = g.val, g(updates={"this.floor": l2, "this.ceil": h2})


def combine(paths=sources, reqs=(p, q), compat=ok):
    return And(compat, Or([{"this": a0, "other": b0}[t] for t in paths]), *reqs)


s.v(
    "merge_intersection",
    [ok, a0],
    combine(),
    combine(reqs=(p,)),
    And(v >= l, v >= l2, v <= h, v <= h2),
    "omit incoming constraints",
)
s.v("merge_right_only", [ok, Not(a0), b0, q], combine(), combine(sources[:1]), p, "omit other catalog")
s.v(
    "merge_commutes",
    [p, q],
    combine(),
    combine(sources[1:]),
    And(ok, Or(b0, a0)),
    "omit original catalog",
)
s.v("merge_output_conflict", [Not(ok)], combine(), combine(compat=True), False, "ignore output type")
s = Source(DEP, "DepRecord.getNextAvailable")
s.need(
    "locked.version.getOrThrow()",
    "return lockedVersion",
    'if (locked.source.isSome()) { return "" }',
    "for (version in this.available)",
    "if (!this.banned.contains(version)) { return version }",
    'return ""',
)
lock = Int("lock")
pinned, bx, by, bz = Bools("v1 banX banY banZ")
catalog = [x, y, z]
bans = [bx, by, bz]
present = Or([lock == i for i in catalog])
blocked = Or([And(lock == i, b) for i, b in zip(catalog, bans)])
elig = s.expr(
    "this.available.contains(lockedVersion) && !this.banned.contains(lockedVersion)",
    {"this.available.contains(lockedVersion)": present, "this.banned.contains(lockedVersion)": blocked},
)


def pick(guard=elig.val, strict=pinned, reverse=False, allow=False, miss=-1):
    result = IntVal(miss)
    pairs = list(zip(catalog, bans))
    if (direction == ">") != reverse:
        pairs.reverse()
    for item, ban in pairs:
        result = If(Or(allow, Not(ban)), item, result)
    return If(lock < 0, result, If(guard, lock, If(strict, -1, result)))


base = [x > y, y > z, z >= 0]
s.v(
    "resolution_highest_unlocked",
    base + [lock == -1, Not(bx)],
    pick(),
    pick(reverse=True),
    x,
    "reverse candidate order",
)
s.v(
    "resolution_skip_banned_prefix",
    base + [lock == -1, bx, by, Not(bz)],
    pick(),
    pick(allow=True),
    z,
    "remove fallback ban guard",
)
s.v(
    "resolution_prefer_older_lock",
    base + [lock == z, Not(bz), Not(bx)],
    pick(),
    pick(guard=False),
    z,
    "disable eligible lock",
)
s.v(
    "resolution_v1_no_fallback",
    base + [pinned, lock > x],
    pick(),
    pick(strict=False),
    -1,
    "drop pin barrier",
)
s.v(
    "resolution_v0_banned_lock",
    base + [Not(pinned), lock == x, bx, Not(by)],
    pick(),
    pick(elig("!", "")),
    y,
    "invert locked ban",
)
s.v(
    "resolution_no_phantom_lock",
    base + [lock > x, Not(pinned)],
    pick(),
    pick(elig("&&", "||")),
    lambda t: t <= x,
    "weaken availability test",
)
s.v(
    "resolution_exhaustion", base + [bx, by, bz], pick(), pick(miss=0), -1, "empty fallback returns zero"
)
s.discrepancy(
    "selection_policy",
    826,
    "return version",
    base + [lock == -1, x == 3, y == 2, z == 1, Not(bx), Not(by), Not(bz), pick() != z],
    dict(selected=pick(), minimal=z),
)

s = Source(LOCK, "ModuleLock.outputVersion")
s.need(
    "if (version == 0)", "for (deps in [requires, scripts])", "return 0", "return MODULE_LOCK_VERSION"
)
assert "let MODULE_LOCK_VERSION: UInt64 = 1" in read(s.anchor["file"])[0]
rv, rs, sv, ss, legacy = Bools("reqV reqS scriptV scriptS legacy")
miss = s.expr(
    "dep.version.isNone() || dep.source.isNone()",
    {"dep.version.isNone()": Not(rv), "dep.source.isNone()": Not(rs)},
)
m2 = miss(updates={"dep.version.isNone()": Not(sv), "dep.source.isNone()": Not(ss)})


def output(r=miss.val, t=m2, v0=legacy):
    return If(And(v0, Or(r, t)), 0, 1)


s.v(
    "lock_incomplete_requires",
    [legacy, sv, ss],
    output(),
    output(miss("||", "&&")),
    If(And(rv, rs), 1, 0),
    "require both fields missing",
)
s.v(
    "lock_incomplete_scripts",
    [legacy, rv, rs, Not(ss)],
    output(),
    output(t=False),
    0,
    "omit script section",
)
s.v("lock_current_never_downgrades", [Not(legacy)], output(), output(v0=True), 1, "remove v0 condition")
s = Source(LOCK, "serializeLockDep").need(
    "validateLockSource(dep)",
    "let names = HashSet<String>(dep.dependencies).toArray()",
    "sort(names)",
    'field("dependencies", names)',
)
u, w, t = Ints("nameA nameB nameC")
names = swap_sort([u, w, t])
unique = 1 + count([names[0] != names[1], names[1] != names[2]])
s.v("lock_duplicate_elimination", [u == t, u != w], unique, IntVal(3), 2, "array instead of set")
s.v(
    "lock_edge_order_invariant",
    [Distinct(u, w, t)],
    names,
    [u, w, t],
    swap_sort([t, u, w]),
    "remove dependency sort",
)
s = Source(LOCK, "serializeLockDeps").need(
    "deps.keys().toArray()",
    "sort(names)",
    "for (name in names)",
    "Field(name, if (version == 0) { deps[name].serialize() } else { serializeLockDep(deps[name]) }",
)
s.v(
    "lock_struct_field_order",
    [Distinct(u, w, t)],
    names,
    swap_sort([u, w]) + [t],
    ordered,
    "leave final key unsorted",
)
s = Source(LOCK, "writeLockSection").need(
    "if (deps.isEmpty())",
    "return",
    "sort(names)",
    "for (name in names)",
    "TomlString(name)",
    "serializeLockDep(deps[name])",
)
payload = Array("payload", IntSort(), IntSort())
s.v(
    "lock_payload_stays_with_name",
    [Distinct(u, w, t)],
    [payload[k] for k in names],
    [payload[k] for k in [u, w, t]],
    [payload[k] for k in swap_sort([w, t, u])],
    "index payload in traversal order",
)
s = Source(LOCK, "creatLockFile").need(
    'writeLockSection(buffer, "requires"',
    'writeLockSection(buffer, "scripts"',
    "let bytes = buffer.bytes()",
    "File.writeTo(lockFilePath, bytes)",
)
exists = Bool("exists")
write = s.expr(
    "!fileExists(lockFilePath) || File.readFrom(lockFilePath) != bytes",
    {"fileExists(lockFilePath)": exists, "File.readFrom(lockFilePath)": u, "bytes": w},
)
write.case("lock_no_rewrite_if_equal", [exists, u == w], False, "!=", "==")
write.case("lock_new_file_written", [Not(exists)], True, "||", "&&")
s = Source(LOCK, "encodeLockRef")
hexchars, div, mod = s.capture(r'let hex = "(\w+)".*?value / (\d+).*?value % (\d+)')
assert hexchars == "0123456789ABCDEF"
byte = Int("byte")
hi, lo = byte / int(div), byte % int(mod)
s.v(
    "lock_hex_index_bounds",
    [in_range(byte, 0, 255)],
    [hi, lo],
    [byte / 15, lo],
    lambda d: And(*[in_range(i, 0, len(hexchars) - 1) for i in d]),
    "divide by 15",
)
s = Source(LOCK, "decodeLockRef")
mul, advance = map(int, s.capture(r"hi \* (\d+) \+ lo\)\) i \+= (\d+)"))
s.v(
    "lock_selector_byte_roundtrip",
    [in_range(byte, 0, 255)],
    hi * mul + lo,
    hi + lo * mul,
    byte,
    "swap nibbles",
)
i = Int("i")
truncated = s.expr("i + 2 >= bytes.size", {"i": i, "bytes.size": n})
truncated.case("lock_truncated_escape", [i >= 0, i < n], n - i < advance, ">=", ">")

s = Source(VER, "RequireVersion.init", 124)
idx, fields, upperSize = Ints("idx fields upperSize")
nextIndex = s.expr("index + 1", {"index": idx})
s.need("let ceilSign = brokenRequireArr[index + 1][brokenRequireArr[index + 1].size - 1..]")
s.discrepancy(
    "missing_upper_field",
    154,
    "brokenRequireArr[index + 1]",
    [idx == 0, fields == 1, idx < fields, nextIndex.val >= fields],
    dict(fields=fields, index=nextIndex.val),
)
s.discrepancy(
    "missing_upper_sign",
    154,
    "size - 1..",
    [idx == 0, fields == 2, nextIndex.val < fields, upperSize == 0, upperSize - 1 < 0],
    dict(fields=fields, sliceStart=upperSize - 1),
)

s = Source(DEP, "DepRecord.addNewRequirement")
s.need(
    "this.requires.add(RequireVersion(this.fullName, require))",
    "for (version in this.available)",
    "for (req in this.requires)",
    "if (!req.isMatchWith(version)) { this.banned.add(version) break }",
    "for (version in indexMap[this.fullName].keys())",
    "this.requires[this.requires.size - 1].isMatchWith(version)",
)
previous = Bool("banned")


def ban(v):
    return Or(
        previous,
        Not(g(updates={"version": v})),
        Not(g(updates={"version": v, "this.floor": l2, "this.ceil": h2})),
    )


s.v(
    "resolution_bans_monotone",
    [previous],
    ban(v),
    Or(Not(p), Not(q)),
    True,
    "replace accumulated ban set",
)
s.v(
    "resolution_refine_feasible",
    [Not(previous)],
    Not(ban(v)),
    And(p, Not(previous)),
    And(v >= l, v <= h, v >= l2, v <= h2),
    "skip latest requirement",
)
s = Source(DEP, "DepAnalysisEngine.pushExistedDep")
s.need(
    "!this.currentState.depRecordMap[depName].addNewRequirement",
    "this.resetState(targetModuleName, fixedVersion)",
    "return false",
    "combineOutputType",
    "this.resetState(targetModuleName, fixedVersion)",
    "return false",
    "fixedVersionMap.contains(depName)",
    "this.resetState(targetModuleName, fixedVersion)",
    "return false",
    "banned.size == this.currentState.depRecordMap[depName].available.size",
    "this.resetState(targetModuleName, fixedVersion)",
    "return false",
    "return true",
)
chosen, requireOk, typeOk = Bools("chosen requireOk typeOk")


def push(conflict=And(chosen, bx), allGone=count(bans) == 3):
    return Not(Or(Not(requireOk), Not(typeOk), conflict, allGone))


s.v(
    "resolution_backtrack_chosen",
    [chosen, bx, Not(by)],
    push(),
    push(False),
    False,
    "skip fixed version ban check",
)
s.v(
    "resolution_backtrack_exhausted",
    [Not(chosen), bx, by, bz],
    push(),
    push(allGone=False),
    False,
    "skip set cardinality comparison",
)
s.v(
    "resolution_nonempty_progress",
    [Not(chosen), requireOk, typeOk],
    push(),
    push(conflict=bx),
    Or(Not(bx), Not(by), Not(bz)),
    "forget fixed membership check",
)

# Connect the optional lock argument with its only production population path.
s = Source(DEP, "DepAnalysisEngine.recordLock").need(
    "this.lockRepoDepMap.add(name, depInfo)", "locked.remove(all: this.lockRepoDepMap.keys())"
)
repoDep, hasVersion = Bools("central hasVersion")
collect = s.expr(
    "depInfo.isCenterRepoDep() && let Some(version) <- depInfo.version",
    {"depInfo.isCenterRepoDep()": repoDep, "let Some(version) <- depInfo.version": hasVersion},
)
collect.case("lock_version_unwrap_safe", [Not(hasVersion)], False, "&&", "||")
collect.case(
    "lock_local_dependency_retained",
    [Not(repoDep), hasVersion],
    False,
    "depInfo.isCenterRepoDep()",
    "true",
)
s = Source(DEP, "DepAnalysisEngine.checkRegistryLock").need(
    "?? return true",
    "locked.source.isSome()",
    "return false",
    "let Some(source) <- locked.source",
    "return false",
    "return true",
)
source, planned, check, index = Ints("source planned checksum indexChecksum")
mismatch = s.expr(
    "locked.source.isSome() && locked.version != Some(version)",
    {"locked.source.isSome()": pinned, "locked.version": lock, "Some(version)": v},
)
metadata = s.expr(
    "source != expectedSource || locked.checksum != Some(expectedChecksum)",
    {
        "source": source,
        "expectedSource": planned,
        "locked.checksum": check,
        "Some(expectedChecksum)": index,
    },
)


def allowed(wrongVersion=mismatch.val, wrongMeta=metadata.val):
    return Not(Or(wrongVersion, And(pinned, wrongMeta)))


s.v(
    "lock_v1_registry_identity",
    [pinned],
    allowed(),
    allowed(wrongMeta=metadata("||", "&&")),
    And(lock == v, source == planned, check == index),
    "require both metadata mismatches",
)
s.v(
    "lock_v1_registry_version",
    [pinned, lock != v],
    allowed(),
    allowed(wrongVersion=False),
    False,
    "skip version comparison",
)
s.v(
    "lock_v0_registry_migration",
    [Not(pinned)],
    allowed(),
    allowed(wrongVersion=mismatch("&&", "||")),
    True,
    "apply v1 version barrier to legacy lock",
)
s = Source("cjpm/src/config/verify", "isValidVersion")
syntax, components = Bools("syntax components")
validVer = s.expr(
    "versionPattern.matches(text) && versionComponentsInRange(text)",
    {"versionPattern.matches(text)": syntax, "versionComponentsInRange(text)": components},
)
validVer.case("version_manifest_syntax", [Not(syntax), components], False, "&&", "||")
validVer.case(
    "version_manifest_component_overflow",
    [syntax, Not(components)],
    False,
    "versionComponentsInRange(text)",
    "true",
)
