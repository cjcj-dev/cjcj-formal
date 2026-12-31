"""Independent runtime-specific specifications (no implementation equations)."""

import z3 as z

LAWS = {
    "ioUringPackUserData",
    "ioUringUnpackTag",
    "ioUringUnpackGen",
    "ioUringUnpackSlot",
    "ioUringNextGen",
    "netSockHandleMake",
    "netSockFdGet",
    "netSockNetTypeGet",
    "dmLen",
    "dmStr",
    "dmIsDigit",
    "dmIsLower",
    "elfRangeValid",
    "omReflectVersion",
    "SysResult.isErr",
    "SysResult.isOk",
    "RawAddr.alignUp",
    "RawAddr.alignDown",
    "RawAddr.isAligned",
}


def word(name, t="u64"):
    return z.BitVec("in." + t + "." + name, int(t[1:]))


def field(v, hi, lo, w=64):
    return z.ZeroExt(w - (hi - lo + 1), z.Extract(hi, lo, v))


def law(key, outputs):
    r = outputs["return"]
    domain = []
    if key == "ioUringPackUserData":
        wrong = z.Or(
            z.Extract(63, 61, r) != 0,
            field(r, 60, 58) != field(word("tag"), 2, 0),
            field(r, 57, 32) != field(word("gen"), 25, 0),
            field(r, 31, 0) != field(word("slot"), 31, 0),
        )
        return [], wrong, "3/26/32 bit field recovery and reserved bits zero"
    if key.startswith("ioUringUnpack"):
        hi, lo = {"Tag": (60, 58), "Gen": (57, 32), "Slot": (31, 0)}[key[13:]]
        expected = field(word("ud"), hi, lo)
    elif key == "ioUringNextGen":
        g = field(word("cur"), 25, 0)
        return (
            [],
            z.Or(
                r == 0,
                z.UGT(r, 0x3FFFFFF),
                z.And(g != 0x3FFFFFF, r != g + 1),
                z.And(g == 0x3FFFFFF, r != 1),
            ),
            "26-bit generation advances and skips zero",
        )
    elif key == "netSockHandleMake":
        fd = word("rawFd", "u32")
        net = word("netType", "u32")
        kind = word("handleType", "u32")
        expected = z.Concat(z.Extract(25, 0, kind), z.Extract(5, 0, net), fd)
    elif key in ("netSockFdGet", "netSockNetTypeGet"):
        h = word("handle", "i64")
        expected = field(h, 31, 0, 32) if key == "netSockFdGet" else field(h, 37, 32, 32)
    elif key == "dmLen":
        expected = field(word("s"), 31, 0)
    elif key == "dmStr":
        off, n = word("off"), word("len")
        domain = [z.ULE(off, 0xFFFFFFFF), z.ULE(n, 0xFFFFFFFF)]
        expected = z.Concat(z.Extract(31, 0, off), z.Extract(31, 0, n))
    elif key in ("dmIsDigit", "dmIsLower"):
        chars = range(48, 58) if key == "dmIsDigit" else range(97, 123)
        expected = z.Or(*[word("ch", "u8") == c for c in chars])
    elif key == "elfRangeValid":
        wide = lambda k: z.ZeroExt(1, word(k))
        expected = z.ULE(wide("off") + wide("len"), wide("total"))
    elif key == "omReflectVersion":
        expected = field(word("modifier", "u32"), 30, 28, 32)
    elif key in ("SysResult.isErr", "SysResult.isOk"):
        raw = word("raw@0", "i64")
        err = z.UGE(raw, -4095)
        expected = err if key.endswith("Err") else z.Not(err)
    elif key.startswith("RawAddr."):
        a = word("align")
        domain = [a != 0, a & (a - 1) == 0]
        if key.endswith("isAligned"):
            x = word("raw@0")
            expected = z.Or(
                *[z.And(a == 1 << k, field(x, k - 1, 0) == 0) for k in range(1, 64)], a == 1
            )
        else:
            x = word("raw@1")
            addr = outputs["RawAddr.make#1.arg0"]
            gap = addr - x if key.endswith("Up") else x - addr
            return (
                domain,
                z.Or(addr & (a - 1) != 0, z.UGE(gap, a)),
                "power-of-two alignment and modular distance < alignment",
            )
    else:
        raise KeyError(key)
    return domain, r != expected, key + " independent return law"
