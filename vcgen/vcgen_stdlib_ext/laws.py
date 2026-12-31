"""Independent small specifications with syntax-checked, source-derived operands."""

import re
import z3 as z
from terms import spelling, leaf, lit
from inventory import ROOT, PREFIX


def validity():
    src = (ROOT / PREFIX / "fs/utils.cj").read_text()
    invalid = re.findall(r"let InvalidHandle: FileHandle = (-?\d+)", src)
    bodies = re.findall(
        r"func isHandleValid\(fileHandle: FileHandle\): Bool \{\s*return fileHandle (.+)\n", src
    )
    if invalid != ["-1", "0"] or bodies != ["> 0", "!= InvalidHandle"]:
        raise ValueError("validity changed")
    return list(map(int, invalid))


def specialized(row, ts):
    key = row["qualified"]
    text = spelling(ts)
    line = ts[0].line
    if key in ("sort2Asc", "sort2Desc"):
        pat = (
            r"unsafe\{letva=data.getUnchecked\(a\)letvb=data.getUnchecked\(b\)"
            r"let(lt|gt)=vb([<>])va"
            r"data.setUnchecked\(a,if\(\1\)\{(v[ab])\}else\{(v[ab])\}\)"
            r"data.setUnchecked\(b,if\(\1\)\{(v[ab])\}else\{(v[ab])\}\)\}"
        )
        _, op, x, y, u, v = re.fullmatch(pat, text).groups()
        guard = [op, "b", leaf("vb", "i64"), leaf("va", "i64")]
        return dict(
            kind="sort2", site=line, tests=[guard], actions=[x + "," + u, y + "," + v], orderBy=key
        )
    if key in (
        "IPv4Prefix.hostmaskBits",
        "IPv4Prefix.netmaskBits",
        "IPv6Prefix.hostmaskBits",
        "IPv6Prefix.netmaskBits",
    ):
        width = 32 if key.startswith("IPv4") else 128
        ty = "u" + str(width)
        op, base, fallback = re.fullmatch(
            r"UInt"
            + str(width)
            + r"\.Max\.(checkedSh[lr])\((?:(\d+)-)?UInt64\(_prefixLength\)\)\.getOrDefault\(\{=>(0|UInt128.Min)\}\)",
            text,
        ).groups()
        length = ["cast", ty, leaf("_prefixLength", "u8")]
        distance = ["-", ty, lit(int(base), ty), length] if base else length
        e = [
            "checkedLeft" if op.endswith("l") else "checkedRight",
            ty,
            ["Max", ty],
            distance,
            lit(0, ty),
        ]
        return dict(kind="mask", site=line, values=[["mask", e]], prefix=key)
    if key == "castUInt32ToBytes" and row["signature"].endswith("Array<UInt8>"):
        cap, lo, hi, shift = map(
            int,
            re.fullmatch(
                r"varb:Array<UInt8>=Array<UInt8>\((\d+),repeat:0\)varn=vfor\(iin(\d+)\.\.(\d+)\)\{b\[i\]=UInt8\(n\)n=\(n>>(\d+)\)\}returnb",
                text,
            ).groups(),
        )
        if (lo, hi, cap) != (0, 4, 4):
            raise ValueError("array extent")
        vals = []
        n = leaf("v", "u32")
        for i in range(lo, hi):
            vals.append([f"b[{i}]", ["cast", "u8", n]])
            n = [">>", "u32", n, lit(shift, "u32")]
        return dict(kind="bytes", site=line, values=vals)
    if key in ("SocketHolder.use", "SocketHolder.read", "SocketHolder.write"):
        acquire, release = re.fullmatch(
            r"let\(socket,state\)=(\w+)\(\)\?\?returnNonetry\{block\(socket,state\)\}finally\{(\w+)\(\)\}",
            text,
        ).groups()
        return dict(
            kind="finally",
            site=line,
            tests=[["fn:some", "b", leaf(acquire + "()")]],
            actions=["block then " + release, "return None"],
            resource=[acquire, release],
        )
    if key == "File.~init" and "CJ_FS_CloseFile" in text:
        test, close, reset = re.fullmatch(
            r"if\(isHandleValid\(([\w.]+)\)\)\{unsafe\{CJ_FS_CloseFile\(([\w.]+)\)\}([\w.]+)=InvalidHandle\}",
            text,
        ).groups()
        unix, win = validity()
        guard = [
            "||",
            "b",
            ["&&", "b", leaf("windows", "b"), ["!=", "b", leaf(test, "in"), lit(win, "in")]],
            [
                "&&",
                "b",
                ["not", "b", leaf("windows", "b")],
                [">", "b", leaf(test, "in"), lit(0, "in")],
            ],
        ]
        return dict(
            kind="close",
            site=line,
            tests=[guard],
            sentinels=[unix, win],
            actions=["close " + close + ", invalidate " + reset, "skip"],
            handles=[test, close, reset],
        )


def branch_errors(l, m, hits):
    k = m["kind"]
    if k == "sort2":
        env = {x: l.spec(leaf(x, "i64")) for x in ("va", "vb")}
        a, b = env.values()
        yes, no = [a.split(",") for a in m["actions"]]
        x, y = [z.If(hits[0], env[u], env[v]) for u, v in zip(yes, no)]
        return [
            x > y if m["orderBy"] == "sort2Asc" else x < y,
            z.Not(z.Or(z.And(x == a, y == b), z.And(x == b, y == a))),
        ]
    if k == "finally":
        start, end = m["resource"]
        expected = {
            "startReading": "leaveRead",
            "startWriting": "leaveWrite",
            "startUsingSocket": "leave",
        }[start]
        acquired = l.spec(["fn:some", "b", leaf(start + "()")])
        exception = z.Bool("callback_throws")
        normal = z.And(hits[0], z.Not(exception))
        abrupt = z.And(hits[0], exception)
        releases = z.If(normal, 1, 0) + z.If(abrupt, 1, 0) if end == expected else z.IntVal(0)
        return [releases != z.If(acquired, 1, 0), abrupt != z.And(acquired, exception)]
    if k == "close":
        test, close, reset = m["handles"]
        old = l.spec(leaf(test, "in"))
        unix, win = m["sentinels"]
        invalid = z.If(l.spec(leaf("windows", "b")), z.BitVecVal(win, l.n), z.BitVecVal(unix, l.n))
        return [
            z.And(hits[0], l.spec(leaf(close, "in")) != old),
            z.And(hits[0], z.If(test == reset, invalid, old) != invalid),
            z.And(hits[0], old == invalid),
        ]
    return []


def data_errors(l, m, outputs):
    if m["kind"] == "bytes":
        return [z.Concat(*reversed(list(outputs.values()))) != l.spec(leaf("v", "u32"))]
    if m["kind"] == "mask":
        value = outputs["mask"]
        width = value.size()
        n = l.spec(leaf("_prefixLength", "u8"))
        l.domain.append(z.ULE(n, width))
        # Count from the MSB. An arbitrary position belongs to the network iff pos < length.
        pos = z.BitVec("msb_index", 8)
        l.domain.append(z.ULT(pos, width))
        mask = z.BitVecVal(1, width) << z.ZeroExt(width - 8, width - 1 - pos)
        expect = z.ULT(pos, n) if m["prefix"].endswith(".netmaskBits") else z.UGE(pos, n)
        return [(value & mask != 0) != expect]
    return []
