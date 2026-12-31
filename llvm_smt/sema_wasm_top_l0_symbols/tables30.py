"""Partial wire codecs, stable option IDs, and runtime/reflection dispatch."""

from core import (
    body,
    dispatch,
    enum,
    lookup,
    one,
    pairs,
    prove,
    re,
    read,
    reject,
    require,
    source,
    witness,
    z,
)


def attributes():
    tags = enum(source["encode"], "Attribute")
    a = pairs(r"case Attribute\.(\w+) => (\d+)", body["encode"])
    d = pairs(r"case (\d+) => Some\(Attribute\.(\w+)\)", body["decode"])
    require(
        len(tags) == 109 and set(tags) == set(a) and "case _ => None" in body["decode"],
        "attribute arms",
    )
    return (
        tags,
        {tags.index(k): int(i) for k, i in a.items()},
        {int(i): tags.index(k) for i, k in d.items()},
    )


def encode():
    tags, a, _d = attributes()
    x, e = dispatch(a, {i: i for i in range(len(tags))}, "AttributeIndex")
    prove("no alias", z.Distinct(*map(z.IntVal, a.values())))
    prove("bit address", z.And(e / 64 < 2, e % 64 >= 0, e / 64 * 64 + e % 64 == x), x >= 0, x < 109)
    reject("alias JS_ASYNC to JS_EXPORT_IGNORE", z.And(x == 108, z.If(x == 108, 107, e) != x), tag=x)


def decode():
    tags, a, d = attributes()
    excluded = {tags.index(t) for t in ("AST_ATTR_END", "ARKTS")}
    require(excluded == {97, 98} and len(d) == 107, "wire exclusions")
    valid = {i: i for i in a if i not in excluded}
    x, y = dispatch(d, valid, "flat tags")
    prove("holes and unknown", y == -1, z.Or(x < 0, x >= 109, one(x, excluded)))
    # Compose the extracted maps in both directions, without assuming enum order.
    for left, right in [(a, d), (d, a)]:
        comp = {k: right.get(v, -1) for k, v in left.items()}
        prove("two-sided partial inverse", lookup(x, comp) == x, one(x, valid))
    raw = z.BitVec("attribute_words", 128)
    mask = sum(1 << i for i in valid)
    restored = z.BitVecVal(0, 128)
    for i, t in d.items():
        restored |= z.ZeroExt(127, z.Extract(i, i, raw)) << a[t]
    prove("flat pack filter", restored == raw & mask)
    for i in sorted(excluded):
        witness("non-flat " + tags[i], z.And(x == i, y != x), {"bit": x, "decoded": y})
    reject("decode reserved sentinel", z.And(x == 97, z.If(x == 97, x, y) != y), index=x)
    reject("truncate at word boundary", z.And(x == 64, lookup(x % 64, d) != x), index=x)


def ids():
    tags = enum(source["ids"], "ID")
    a = pairs(r"case ID\.(\w+) => (\d+)", body["ids"])
    require(len(tags) == 198 and set(tags) == set(a), "ID coverage")
    holes = {45, 46, 59, 60, 168, 193, 194}
    valid = sorted(set(range(205)) - holes)
    # Case order is the stable allocation order, unlike enum order.
    expected = {tags.index(k): v for k, v in zip(a, valid)}
    actual = {tags.index(k): int(v) for k, v in a.items()}
    x, e = dispatch(actual, expected, "IDIndex")
    prove("no holes used", z.And(e >= 0, e <= 204, z.Not(one(e, holes))), x >= 0, x < len(tags))
    prove("no equal IDs", z.Distinct(*map(z.IntVal, actual.values())))
    reject(
        "use declaration ordinal",
        z.And(x == tags.index("LTO_STATICLIB_FORMAT"), e != x),
        ordinal=x,
        allocated=e,
    )


def intrinsic():
    s = read("chir/src/IntrinsicKind.cj")
    ks = enum(s, "IntrinsicKind")
    lo, hi = [ks.index("REFLECTION_INTRINSIC_" + k + "_FLAG") for k in ("START", "END")]
    names = pairs(r'case IntrinsicKind\.(\w+) => Some\("(\w+)"\)', body["runtime"])
    reflect = re.findall(r"kind == IntrinsicKind\.(\w+)", body["reflect"])
    require(len(ks) == 387 and len(names) == 108 and "case _ => None" in body["runtime"], "intrinsics")
    require(len(set(reflect)) == len(reflect) == 87 and hi - lo == 88, "reflection")
    return s, ks, lo, hi, names, reflect


def runtime():
    s, ks, lo, hi, names, _ = intrinsic()
    aliases = {v: k for k, v in re.findall(r'case "(\w+)" => IntrinsicKind\.(\w+)', s)}
    overrides = {
        "GET_THREAD_OBJECT": "GetCurrentCJThreadObject",
        "SET_THREAD_OBJECT": "SetCurrentCJThreadObject",
        "MONITOR_INIT": "WaitQueueForMonitorInit",
        "GET_TYPE_BY_QUALIFIED_NAME": "getTypeByQualifiedName",
        "GET_TYPE_QUALIFIED_NAME_LENGTH": "GetQualifiedNameLength",
        "GET_TYPE_QUALIFIED_NAME": "GetQualifiedName",
    }
    other = [
        "FUTURE_INIT",
        "FUTURE_IS_COMPLETE",
        "FUTURE_WAIT",
        "FUTURE_NOTIFYALL",
        "IS_THREAD_OBJECT_INITED",
        "GET_THREAD_OBJECT",
        "SET_THREAD_OBJECT",
        "MUTEX_INIT",
        "CJ_MUTEX_LOCK",
        "MUTEX_TRY_LOCK",
        "MUTEX_CHECK_STATUS",
        "MUTEX_UNLOCK",
        "WAITQUEUE_INIT",
        "MONITOR_INIT",
        "MOITIOR_WAIT",
        "MOITIOR_NOTIFY",
        "MOITIOR_NOTIFY_ALL",
        "MULTICONDITION_WAIT",
        "MULTICONDITION_NOTIFY",
        "MULTICONDITION_NOTIFY_ALL",
        "SLEEP",
    ]
    spec = {}
    for k in other + ks[lo + 1 : hi]:
        a = aliases[k]
        spec[ks.index(k)] = (
            "CJ_MRT_Sleep" if k == "SLEEP" else "CJ_MCC_" + overrides.get(k, a[0].upper() + a[1:])
        )
    pool = sorted(set(names.values()) | set(spec.values()))
    actual = {ks.index(k): pool.index(v) for k, v in names.items()}
    x, y = dispatch(
        actual, {i: pool.index(spec[i]) if i in spec else -1 for i in range(len(ks))}, "runtime names"
    )
    prove("unique runtime destinations", z.Distinct(*map(z.IntVal, actual.values())))
    mutated = z.If(x == ks.index("SLEEP"), len(pool), y)  # new string id for CJ_MCC_Sleep
    reject("route sleep to MCC", z.And(x == ks.index("SLEEP"), mutated != y), kind=x)
    reject("drop final reflection runtime", z.And(x == hi - 1, z.If(x == hi - 1, -1, y) != y), kind=x)


def reflect():
    _, ks, lo, hi, names, items = intrinsic()
    keys = [ks.index(k) for k in items]
    x, y = dispatch(
        {i: 1 for i in keys}, {i: int(lo < i < hi) for i in range(len(ks))}, "reflection range", 0
    )
    prove("classifier agrees with flags", one(x, keys) == z.And(x > lo, x < hi))
    prove("reflection implies runtime", one(x, [ks.index(k) for k in names]), y == 1)
    reject("inclusive end marker", z.And(x > lo, x <= hi, y == 0), kind=x)
