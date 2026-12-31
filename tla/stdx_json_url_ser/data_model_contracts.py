"""Typed Serializable roundtrips for the seven built-in DataModel variants."""
from typing import NamedTuple


class Some(NamedTuple):
    value: object


class Model(NamedTuple):
    tag: str
    payload: object = None


NULL = Model("DataModelNull")
SCALARS = {"Bool": bool, "Int": int, "Float": float, "String": str}


def serialize(schema, value):
    if isinstance(schema, tuple):
        kind, child = schema
        if kind == "Option":
            if value is None:
                return NULL
            if isinstance(value, Some):
                return serialize(child, value.value)
        if kind == "Array" and isinstance(value, list):
            return Model("DataModelSeq", tuple(serialize(child, v) for v in value))
        if kind == "Map" and isinstance(value, dict) and all(type(k) is str for k in value):
            fields = tuple((k, serialize(child, v)) for k, v in value.items())
            return Model("DataModelStruct", fields)
    elif type(value) is SCALARS[schema]:
        if schema == "Int" and not -(1 << 63) <= value < (1 << 63):
            raise ValueError("Int64 carrier")
        return Model("DataModel" + schema, value)
    raise ValueError("type mismatch")


def deserialize(schema, dm):
    tag, data = dm
    if isinstance(schema, tuple):
        kind, child = schema
        if kind == "Option":
            return None if tag == "DataModelNull" else Some(deserialize(child, dm))
        if kind == "Array" and tag == "DataModelSeq":
            return [deserialize(child, v) for v in data]
        if kind == "Map" and tag == "DataModelStruct":
            return {k: deserialize(child, v) for k, v in data}
    elif schema == "Float" and tag == "DataModelInt":
        if -(2**53-1) <= data <= 2**53-1:
            return float(data)
    elif tag == "DataModel" + schema and type(data) is SCALARS[schema]:
        return data
    raise ValueError("invalid DataModel for requested type")


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError((fn.__name__, args))


def check_models():
    samples = {"Bool": [True, False], "Int": [-(1 << 63), -1, 0, (1 << 63)-1],
               "Float": [-0.0, 0.125, 1e300], "String": ["", "Ω", "\0", "😀"]}
    tags, count = set(), 0
    for schema, values in samples.items():
        optional = ("Option", schema)
        cases = [(schema, v) for v in values]
        cases += [(optional, v) for v in [None, *map(Some, values)]]
        for size in (0, 1, 8, 9, 10):
            seq = [values[i % len(values)] for i in range(size)]
            fields = {str(i): v for i, v in enumerate(seq)}
            cases += [(("Array", schema), seq), (("Map", schema), fields),
                      (("Map", ("Array", optional)), {"": [None, *map(Some, seq)]})]
        for kind, value in cases:
            dm = serialize(kind, value)
            tags.add(dm.tag)
            restored = deserialize(kind, dm)
            if restored != value or serialize(kind, restored) != dm:
                raise AssertionError((kind, value, dm))
            count += 1
    if tags != {"DataModel" + name for name in (*SCALARS, "Null", "Seq", "Struct")}:
        raise AssertionError(tags)

    # Probe cross-tag dispatch. Float64 explicitly permits safe DataModelInt.
    examples = [NULL, Model("DataModelSeq", ()), Model("DataModelStruct", ())]
    examples += [serialize(k, vs[0]) for k, vs in samples.items() if k != "Int"]
    examples.append(serialize("Int", -(1 << 63)))  # Outside Float64's safe interval.
    expected = {**{k: "DataModel" + k for k in SCALARS},
                ("Array", "Int"): "DataModelSeq", ("Map", "Int"): "DataModelStruct"}
    for schema, tag in expected.items():
        for dm in examples:
            if dm.tag != tag:
                reject(deserialize, schema, dm)
    for sign in (-1, 1):
        edge = sign * (2**53 - 1)
        if deserialize("Float", serialize("Int", edge)) != edge:
            raise AssertionError(edge)
        reject(deserialize, "Float", serialize("Int", edge + sign))
    reject(serialize, "Int", 1 << 63)
    reject(serialize, ("Map", "String"), {1: "x"})
    reject(deserialize, ("Array", "Bool"), serialize(("Array", "Int"), [1]))
    print(f"[PASS] DataModel {count} typed roundtrips, {len(tags)} constructors")
    print("[NEG] DataModel mismatched tags, numeric range and non-string keys rejected")

    nested = ("Option", ("Option", "Int"))
    if deserialize(nested, serialize(nested, Some(None))) is None:
        print("[FIND] src/stdx/serialization/serialization/serializable.cj:564 "
              "Some(None) serializes as DataModelNull, decoded as outer None at line 579.")
