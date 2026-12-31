"""Independent bit layout and addressing specifications."""

import z3 as z

PACK = {
    "appendU32LE",
    "appendUInt16",
    "appendUInt32",
    "AppendU32",
    "MFAppendU16",
    "MFAppendU32",
    "AppendUInt16",
    "AppendUInt32",
}
VECTOR = {"CjoFlatBuffer.VectorU32", "CjoFlatBuffer.VectorU64", "CjoFlatBuffer.VectorOffsetElement"}
LAWS = (
    PACK
    | VECTOR
    | {
        "jsHex",
        "ChirFuncArena.SetNumberedName",
        "byteSwapUTF32",
        "LLPrinter.ModRef",
        "Node.LazyFieldLock",
        "NextNameRefLazyLock",
    }
)


def word(name, t):
    return z.BitVec("in." + t + "." + name, int(t[1:]))


def law(key, visible):
    args = [v for dst, v, _ in visible if dst.endswith(".arg0")]
    if key == "jsHex":
        hi, lo = [v for dst, v, _ in visible if dst.endswith(".start")]
        u, v = [v for dst, v, _ in visible if dst.endswith(".stop")]
        byte = z.ZeroExt(56, word("b", "u8"))
        return (
            z.Or(
                hi < 0, hi >= 16, lo < 0, lo >= 16, u != hi + 1, v != lo + 1, hi * 16 + lo != byte
            ),
            "two single-digit hex slices in range, radix-16 reconstruction",
        )
    if key == "ChirFuncArena.SetNumberedName":
        # The arena builder's table sizes are 1024 and 256. Prove the
        # stronger property for all ordinals fitting the 28-bit field.
        packed = next(v for dst, v, _ in visible if dst == "write tags[i]")
        ordinal = word("ordinal", "u32")
        tag = word("ArenaValueTag#4.result", "i64")
        domain = z.And(z.ULT(ordinal, 1 << 28), z.ULT(tag, 8))
        return (
            z.And(
                domain,
                packed
                != z.Concat(z.BitVecVal(1, 1), z.Extract(27, 0, ordinal), z.Extract(2, 0, tag)),
            ),
            "numbered-name flag, 28-bit ordinal and 3-bit tag recovery",
        )
    if key in PACK:
        w = 16 if "16" in key else 32
        return (
            z.Concat(*reversed(args)) != word("value", "u" + str(w)),
            f"little-endian bytes reconstruct UInt{w} input",
        )
    if key in VECTOR:
        stride = 8 if key.endswith("U64") else 4
        (pos,) = args
        return (
            pos - word("vector", "i64") - 4 != word("index", "i64") * (stride),
            f"vector element byte offset after 4-byte header, stride {stride}",
        )
    if key == "byteSwapUTF32":
        v = word("value", "u32")
        out = dict((k, v) for k, v, _ in visible)["return"]
        return (
            out != z.Concat(*(z.Extract(i + 7, i, v) for i in range(0, 32, 8))),
            "reverse four UTF32 byte lanes",
        )
    (index,) = [v for dst, v, _ in visible if dst.endswith(".index")]
    if key == "LLPrinter.ModRef":
        bits = word("bits", "u64")
        return (
            z.Or(index < 0, index >= 4, z.Extract(1, 0, index) != z.Extract(1, 0, bits)),
            "4-entry access indexed by low two bits",
        )
    bad = z.Or(index < 0, index >= 64)
    if key == "NextNameRefLazyLock":
        bad = z.Or(bad, args[0] != 1)
    return bad, "stripe index in [0,64)"
