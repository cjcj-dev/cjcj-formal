"""Independent checks on source declarations and the pre-existing probe snapshots.
Parsers deliberately accept the probe subset only. Unsupported encodings fail closed.
"""

import itertools
import re
import shutil
import struct
import subprocess
from collections import Counter

import z3 as z

from models import number, require

TARGETS = {
    "SysV": "x86_64-unknown-linux-gnu",
    "Win64": "x86_64-w64-mingw32",
    "AAPCS64": "aarch64-unknown-linux-gnu",
}
WIDTH = dict(i8=1, i16=2, i32=4, i64=8, float=4, double=8, ptr=8)
# fixture name, field types, packed, requested alignment
RECORDS = dict(
    Mix=("Mixed", ("double", "i32"), False, 1),
    Hfa=("Triple", ("double",) * 3, False, 1),
    Odd=("Small", ("i8",) * 3, False, 1),
    Align=("BigAlign", ("i8",), False, 16),
    Pack=("Misaligned", ("i8", "i64"), True, 1),
    Duo=("Duo", ("i64", "i64"), False, 1),
)


def record(types, packed=False, request=1):
    cursor, align, offsets = 0, request, []
    for ty in types:
        w = WIDTH[ty]
        a = 1 if packed else w
        cursor += -cursor % a
        offsets.append(cursor)
        cursor += w
        align = max(align, a)
    return offsets, cursor + (-cursor % align), align


def schemas(src, suite):
    layout, cg = src["RuntimeLayout"], src["CGCommonDef"]
    fields = re.findall(r"body\[TypeInfoLayout\.(\w+)Index\] = (\w+)", cg)

    def raw(t):
        if "Ptr" in t or "Pointer" in t:
            return "ptr"
        return "i" + re.search(r"(8|16|32)", t).group()

    types = [raw(t) for _, t in fields]
    offsets, size, align = record(types)
    require(
        len(fields) == number(layout, r"FieldCount: Int64 = (\d+)") == 18
        and size == number(layout, r"TypeInfoSize: UInt64 = (\d+)") == 96
        and align == 8,
        "TI extent",
    )
    for i, (name, _) in enumerate(fields):
        for suffix, want in (("Index", i), ("Offset", offsets[i])):
            require(number(layout, rf"\b{name}{suffix}: \w+ = (\d+)") == want, name + suffix)
    result = {"TypeInfo": types}
    for typ, fn, expected, extent in [
        ("TypeTemplate", "GetOrCreateTypeTemplateType", [0, 8, 9, 10, 12, 16, 24, 32, 40, 48, 56], 64),
        ("ExtensionDef", "GetOrCreateExtensionDefType", [0, 4, 5, 6, 8, 16, 24, 32], 40),
        ("ext_class_type_ver_1", "GetClassTTExtTypeVer1", [0, 8, 12, 16], 24),
    ]:
        part = cg.split("func " + fn + "(")[1].split("SetStructTypeBody")[0]
        result[typ] = [raw(t) for t in re.findall(r"body.add\((.+)\)", part)]
        require(record(result[typ]) == (expected, extent, 8), typ)
    for typ, tys in result.items():
        # Independent constraint encoding of first legal field positions. A
        # nonnegative gap smaller than alignment forbids gratuitous holes.
        positions = [z.Int(f"{typ}_{i}") for i in range(len(tys) + 1)]
        prev = z.IntVal(0)
        rules = []
        for x, t in zip(positions, tys + ["ptr"], strict=True):
            w = WIDTH[t]
            rules.extend([x >= prev, x < prev + w, x % w == 0])
            prev = x + w
        offsets, extent, _ = record(tys)
        suite.check(
            "rtti/" + typ + " offsets and stride unique",
            z.And(rules),
            z.And([x == v for x, v in zip(positions, offsets + [extent], strict=True)]),
        )
    config = src["InProcessBackend"].split("struct NativeBackendConfig {")[1].split("init(")[0]
    cfields = [
        {"CString": "ptr", "Int32": "i32", "UInt8": "i8"}[t]
        for t in re.findall(r"let \w+: (\w+)", config)
    ]
    require(
        record(cfields) == ([0, 8, 16, 24, 32, 40, 44, 48, 52, 53, 54, 55, 56, 57, 64, 72], 80, 8),
        "NativeBackendConfig C layout",
    )
    enc = dict(re.findall(r'case LLVMLinkage\.(\w+) => "(\w+)"', cg))
    dec = dict(re.findall(r'case "(\w+)" => LLVMLinkage\.(\w+)', cg))
    require(len(enc) == 11 and all(dec[v] == k for k, v in enc.items()), "parallel linkage codec")
    print(
        "Source layouts verified for TI, TT, ExtensionDef, class extension, backend config and 11 linkage tags"
    )
    return result


def classify(arch, fields, packed, requested, param):
    offsets, size, align = record(fields, packed, requested)
    if arch == "Win64":
        return [f"i{8 * size}"] if size in (1, 2, 4, 8) else []
    if arch == "AAPCS64":
        if (
            len(set(fields)) == 1
            and fields[0] in ("float", "double")
            and len(fields) <= 4
            and size == WIDTH[fields[0]] * len(fields)
        ):
            return [f"[{len(fields)} x {fields[0]}]"]
        if size > 16:
            return []
        natural = record(fields, packed)[2]
        return ["i64" if size <= 8 else "i128" if (natural if param else align) >= 16 else "[2 x i64]"]
    if size > 16 or any(o % WIDTH[t] for o, t in zip(offsets, fields)):
        return []
    parts = []
    for base in (0, 8):
        leaves = [t for o, t in zip(offsets, fields) if base <= o < base + 8]
        if not leaves:
            continue
        if len(leaves) == 1:
            parts.append(leaves[0])
        elif all(t == "float" for t in leaves):
            parts.append("<2 x float>")
        else:
            parts.append(f"i{8 * min(8, size - base)}")
    return parts


def enumerate_records():
    # Compare the source-shaped lowering against an independent byte ownership
    # map, including padding and cutoffs. Restricted to flat scalar records.
    cases = 0
    for arity in range(1, 5):
        for fields in itertools.product(WIDTH, repeat=arity):
            for packed, request in ((False, 1), (True, 1), (False, 16)):
                offs, n, a = record(fields, packed, request)
                if not packed and request == 1 and arity >= 3:
                    perm = sorted(range(arity), key=lambda j: (-WIDTH[fields[j]], j))
                    ordered = tuple(fields[j] for j in perm)
                    phys, extent, _ = record(ordered)
                    require(
                        extent <= n
                        and all(phys[i] == sum(WIDTH[t] for t in ordered[:i]) for i in range(arity)),
                        "stable alignment sort",
                    )
                    # The compiler accepts strict savings only and preserves
                    # an existing offset-zero non-null reference niche.
                    if extent >= n or (fields[0] == "ptr" and ordered[0] != "ptr"):
                        perm = list(range(arity))
                    inverse = [perm.index(j) for j in range(arity)]
                    require(all(perm[inverse[j]] == j for j in range(arity)), "logical roundtrip")
                owners = [None] * n
                for i, (o, t) in enumerate(zip(offs, fields)):
                    for j in range(o, o + WIDTH[t]):
                        require(owners[j] is None, "overlapping fields")
                        owners[j] = i
                require(n % a == 0 and n - offs[-1] - WIDTH[fields[-1]] < a, "tail")
                chunks = []
                for i in range(0, n, 8):
                    members = {fields[k] for k in owners[i : i + 8] if k is not None}
                    if members:
                        chunks.append("S" if members <= {"float", "double"} else "I")
                bad = any(owners.index(i) % WIDTH[t] for i, t in enumerate(fields))
                sysv = classify("SysV", fields, packed, request, True)
                banks = ["S" if t in ("float", "double", "<2 x float>") else "I" for t in sysv]
                require(banks == ([] if n > 16 or bad else chunks), f"SysV {fields}")
                win = classify("Win64", fields, packed, request, True)
                require(bool(win) == (n <= 8 and n & (n - 1) == 0), "Win64 widths")
                hfa = (
                    None not in owners
                    and all(t == "double" for t in fields)
                    or (None not in owners and all(t == "float" for t in fields))
                )
                arm = classify("AAPCS64", fields, packed, request, True)
                require(
                    bool(arm) == (hfa or n <= 16)
                    and any("float" in t or "double" in t for t in arm) == hfa,
                    "HFA classification",
                )
                cases += 1
    print(f"Compared {cases} record layouts against byte ownership across all three ABIs")


def signatures(arch, ir, clang):
    # Parse only carrier types, extension attributes, sret, byval and alignment.
    # Noalias, noundef, lifetime and other optimization attributes are ignored.
    def parse(text, op):
        out = {}
        for result, name, params in re.findall(
            op + r" (.+?) @probe(\w+)\((.*)\)(?: #\d+|, !dbg)", text, re.M
        ):
            result = result.removeprefix("dso_local ")
            argv = []
            for param in params.split(", "):
                ty = re.match(r"\[.+?\]|\w+", param).group()
                ext = re.search(r"\b(signext|zeroext)\b", param)
                transfer = re.search(r"\b(byval|sret)\([^)]+\) align (\d+)", param)
                if transfer:
                    ty = transfer[1] + transfer[2]
                argv.append(ty + (" " + ext[1] if ext else ""))
            require(name not in out, "duplicate probe " + name)
            out[name] = (result, argv)
        return out

    decl = parse(ir, "^declare")
    call = parse(ir, r"^  (?:%\w+ = )?call")
    ref = parse(clang, "^define")
    expected = {}
    for key, (name, fields, packed, request) in RECORDS.items():
        ret = classify(arch, fields, packed, request, False)
        args = classify(arch, fields, packed, request, True)
        a = str(record(fields, packed, request)[2])
        if not ret:
            result = "void"
            args = ["sret" + a, "byval" + a if arch == "SysV" else "ptr"]
        else:
            result = ret[0] if len(ret) == 1 else "{ " + ", ".join(ret) + " }"
        expected[key] = result, args
    expected["Spill"] = (
        "void",
        ["i64"] * 5 + [{"Win64": "ptr", "SysV": "byval8", "AAPCS64": "[2 x i64]"}[arch], "i64"],
    )
    expected["Ext"] = {
        "SysV": ("signext i8", ["i8 signext", "i16 zeroext", "i1 zeroext"]),
        "Win64": ("i8", ["i8", "i16", "i1 zeroext"]),
        "AAPCS64": ("i8", ["i8", "i16", "i1"]),
    }[arch]
    require(decl == call == expected, f"{arch} decl/call discrepancy\n{decl}\n{call}\n{expected}")
    # Pin the specific observed differences, so a new or resolved difference
    # requires reviewing FINDINGS.md.
    if arch == "SysV":
        expected["Pack"] = "void", ["sret1", "byval8"]
    if arch == "AAPCS64":
        expected["Odd"] = "i24", ["i64"]
        expected["Hfa"] = "%struct.Triple", ["[3 x double]"]
        require(
            "[3 x double] alignstack(8)" in clang and "[3 x double] alignstack(8)" not in ir, "HFA stack"
        )
    require(ref == expected, f"{arch} Clang contract changed {ref}")


def metadata(ir, schemas, arch):
    for name, types in schemas.items():
        require("%" + name + " = type { " + ", ".join(types) + " }" in ir, name + " schema")
    md = dict(re.findall(r"^!(\d+) = (.*)$", ir, re.M))
    globals_ = dict(re.findall(r'^@"([^"]+)" = (.*)$', ir, re.M))
    for _, (name, fields, packed, request) in RECORDS.items():
        offsets, size, align = record(fields, packed, request)
        ti = globals_["default:" + name + ".ti"]
        require(f"i16 {len(fields)}, i32 {size}, ptr null, i32 0, i8 {align}," in ti, name + " TI")
        arr = globals_["default:" + name + ".ti.offsets"]
        got = (
            [0] * len(fields)
            if "zeroinitializer" in arr
            else list(map(int, re.findall(r"i32 (\d+)", arr)))
        )
        require(got == offsets, name + " offsets")
        check_members(md, name, offsets, size, align, [WIDTH[t] * 8 for t in fields])
    check_members(md, "Tuple<UInt8,UInt64>", [0, 8], 16, None, [8, 64])
    check_members(md, "E2$Maybe", [0, 8], 16, None, [1, 64])
    check_members(md, "Payload_ctor_0", [0, 4, 5], 13, None, [32, 8, 64])
    require(
        "i16 0, i32 13," in globals_["default:Payload.ti"]
        and "i16 3, i32 0," in globals_["default:Payload:0.ti"]
        and "[i32 0, i32 4, i32 5]" in globals_["default:Payload:0.ti.offsets"],
        "packed enum witness",
    )
    related = re.search(r"!RelatedType !(\d+)", globals_["default:Payload:0.ti"])[1]
    require(
        md[related] == '!{%"ObjLayout.default:Payload:0" undef}'
        and '%"ObjLayout.default:Payload:0" = type { i32, i8, i64 }' in ir
        and record(("i32", "i8", "i64")) == ([0, 4, 8], 16, 8),
        "ctor related layout",
    )
    linkage = "internal" if arch == "Win64" else "linkonce_odr hidden"
    require(
        globals_["std.core:Option<default:Node>.ti"].startswith(linkage + " global %TypeInfo"),
        "generic TI",
    )
    table = re.search(r"^@NonExternalExtensionDefs = private global \[(\d+) x ptr\] \[(.+)\]", ir, re.M)
    names = re.findall(r'ptr @"([^"]+)"', table[2])
    require(table[2].endswith("ptr null") and len(names) + 1 == int(table[1]) == 7, "extension sentinel")
    used = re.search(r"^@llvm.used = (.*)$", ir, re.M)[1]
    require("@NonExternalExtensionDefs" in used, "retention")
    for cls in ("Node", "MyErr"):
        ext = "ext_default:" + cls + ".ti"
        require(
            ext in used
            and globals_[ext].startswith("private unnamed_addr constant")
            and "i16 1, i32 24, i8 1" in globals_[ext],
            ext,
        )
        ti = globals_["default:" + cls + ".ti"]
        start = (
            0
            if "ptr @NonExternalExtensionDefs, ptr" in ti
            else number(ti, r"@NonExternalExtensionDefs, i32 0, i32 (\d+)")
        )
        require(
            start == next(i for i, n in enumerate(names) if n.startswith("default:" + cls + "_ed_")), cls
        )
        descriptor = 2**64 - number(ti, r"inttoptr \(i64 -(\d+) to ptr\)")
        require(descriptor == (1 << 63) + (cls == "MyErr"), "inline mask or tag")
    for name in names:
        ed = globals_[name]
        count = number(ed, r"i16 (\d+), ptr")
        require(ed.startswith("private global %ExtensionDef"), "ED visibility")
        if count:
            ft = globals_[name + ".ft"]
            require(
                f'ptr @"{name}.ft"' in ed
                and ft.startswith(f"private global [{2 * count} x ptr]")
                and ft.count("ptr @") == ft.count("ptr inttoptr") == count,
                "method/outer table",
            )
        else:
            require(ed.split(" }")[0].endswith("ptr null"), "empty mtable")
    return md


def check_members(md, name, offsets, size, alignment, widths):
    key, node = next(
        (k, v)
        for k, v in md.items()
        if "DICompositeType(tag: DW_TAG_structure_type" in v and f'name: "{name}"' in v
    )
    require(number(node, r"size: (\d+)") == size * 8, name + " bits")
    if alignment is not None:
        # Known discrepancy. Pin actual bytes passed to the bit-valued API.
        require(number(node, r"align: (\d+)") == alignment, name + " DI alignment changed")
    members = md[re.search(r"elements: !(\d+)", node)[1]]
    got = []
    for m in re.findall(r"!(\d+)", members):
        child = md[m]
        if "tag: DW_TAG_member," in child:
            require(f"scope: !{key}," in child, name + " scope")
            off = number(child, r"offset: (\d+)") if "offset: " in child else 0
            width = number(child, r"size: (\d+)")
            require(off + width <= size * 8, name + " bounds")
            got.append((off, width))
    require(got == list(zip([8 * x for x in offsets], widths)), f"{name} DI members {got}")


def debug_graph(ir, md):
    def ref(node, field):
        return re.search(r"\b" + field + r": !(\d+)", node)[1]

    unit = re.search(r"^!llvm.dbg.cu = !\{!(\d+)\}", ir, re.M)[1]
    require("!DICompileUnit(" in md[unit] and "!DIFile(" in md[ref(md[unit], "file")], "CU file")
    require('!"Dwarf Version", i32 4' in ir and '!"Debug Info Version", i32 3' in ir, "module versions")
    roots = {}
    for idx, node in md.items():
        if not node.startswith(("!DILocation(", "!DILocalVariable(")):
            continue
        scope = ref(node, "scope")
        seen = set()
        while "!DILexicalBlock" in md[scope]:
            require(scope not in seen, "cycle in lexical scopes")
            seen.add(scope)
            require("!DIFile(" in md[ref(md[scope], "file")], "block file")
            scope = ref(md[scope], "scope")
        sp = md[scope]
        require(
            "!DISubprogram(" in sp and "DISPFlagDefinition" in sp and ref(sp, "unit") == unit,
            "scope root of !" + idx,
        )
        if node.startswith("!DILocalVariable"):
            require("type: !" in node and ref(node, "type") in md, "orphan local !" + idx)
            if "arg: " in node:
                require(number(node, r"arg: (\d+)") >= 1, "argument numbering")
        roots[idx] = scope
    require(roots and "!DILexicalBlock(" in ir, "empty debug graph")
    return roots


def functions(ir, roots):
    sites = {}
    for header, body in re.findall(r"^(define [^\n]+ \{)\n(.*?)^\}", ir, re.M | re.S):
        name = re.search(r'@("[^"]+"|[\w.$]+)\(', header)[1].strip('"')
        for idx in re.findall(r"!dbg !(\d+)", body):
            require(f"!dbg !{roots[idx]} " in header, name + " foreign scope " + idx)
        if "invoke " not in body and "landingpad " not in body:
            continue
        require('personality ptr @"__cj_personality_v0$"' in header, name + " personality")
        parts = re.split(r"^([\w.$-]+):[^\n]*\n", body, flags=re.M)
        blocks = dict(zip(parts[1::2], parts[2::2]))
        require(len(blocks) == len(parts) // 2, name + " duplicate label")
        pads, edges, normal = {}, [], set()
        for label, block in blocks.items():
            ins = [x.strip() for x in block.splitlines() if x.strip() and not x.strip().startswith(";")]
            ordinary = [line for line in ins if " = phi " not in line]
            if "landingpad " in block:
                pad = re.fullmatch(r"(%\w+) = landingpad token", ordinary[0])
                require(pad and block.count(" = landingpad ") == 1, name + " pad position or type")
                if ordinary[1] == "cleanup":
                    require(
                        "call void @CJ_MCC_PackageInitFail" in ordinary[2]
                        and ordinary[-1] == "resume token " + pad[1],
                        name + " cleanup token",
                    )
                    pads[label] = "cleanup"
                else:
                    require(
                        ordinary[1] in ('catch ptr @"default:MyErr.ti"', "catch ptr null"),
                        name + " catch",
                    )
                    pads[label] = "typed" if "MyErr" in ordinary[1] else "catchall"
            if re.search(r"\binvoke ", block):
                require("invoke " in ins[-2] and block.count("invoke ") == 1, name + " invoke terminator")
                edge = re.fullmatch(
                    r"to label %([\w.$]+) unwind label %([\w.$]+)(?:, !dbg !\d+)?", ins[-1]
                )
                require(
                    edge and edge[1] != edge[2] and edge[1] in blocks and edge[2] in blocks,
                    name + " edges",
                )
                edges.append(edge[2])
            normal.update(re.findall(r"(?<!unwind )label %([\w.$]+)", block))
        require(set(edges) == set(pads) and normal.isdisjoint(pads), name + " unwind predecessors")
        sites[name] = Counter(pads[x] for x in edges)
    require(
        len(sites) == 4 and sum(sum(x.values()) for x in sites.values()) == 17,
        f"unexpected invoke count {sites}",
    )
    return sites


def elf_sections(path):
    data = path.read_bytes()
    require(data[:6] == b"\x7fELF\x02\x01", "ELF64 little endian expected")
    (start,) = struct.unpack_from("<Q", data, 40)
    stride, count, strings = struct.unpack_from("<HHH", data, 58)

    def section(i):
        name, _, _, _, off, n = struct.unpack_from("<IIQQQQ", data, start + stride * i)
        return name, data[off : off + n]

    names = section(strings)[1]
    for i in range(count):
        pos, raw = section(i)
        yield names[pos : names.index(0, pos)].decode(), raw


def lsda(data, extent, calls):
    """CJ probe LSDA subset: omitted LPStart, ULEB sites, at most one positive filter."""
    cursor = 0

    def byte():
        nonlocal cursor
        b = data[cursor]
        cursor += 1
        return b

    def uleb():
        value = 0
        for shift in range(0, 64, 7):
            b = byte()
            value |= (b & 127) << shift
            if b < 128:
                return value
        raise ValueError("oversized ULEB")

    require(byte() == 255, "LPStart")
    enc = byte()
    require(enc in (255, 155, 156), "type table encoding")
    if enc != 255:
        delta = uleb()
        base = cursor + delta
        require(base == len(data), "type table base")
    require(byte() == 1, "call site encoding")
    length = uleb()
    stop = cursor + length
    require(stop <= len(data), "call site end")
    last = 0
    out = Counter()
    while cursor < stop:
        start, length, pad, action = (uleb() for _ in range(4))
        require(last <= start < start + length <= extent and pad < extent, "LSDA range")
        last = start + length
        # One LSDA interval may cover multiple adjacent throwing calls.
        covered = sum(start <= pc < last for pc in calls)
        require(not pad or covered, "landing pad interval without calls")
        if not pad:
            require(action == 0, "action without pad")
        elif not action:
            out["cleanup"] += covered
        else:
            offset = stop + action - 1
            require(
                enc != 255
                and offset + 2 <= base - ({155: 4, 156: 8}[enc])
                and data[offset : offset + 2] == b"\x01\x00",
                "invalid filter or unterminated action",
            )
            out["catch"] += covered
    require(cursor == stop, "truncated call site")
    return out


def check_elf(path, sites):
    sec = dict(elf_sections(path))
    require(
        {x.removeprefix(".gcc_except_table.") for x in sec if x.startswith(".gcc_except_table.")}
        == sites.keys(),
        "LSDA function set",
    )
    for name, counts in sites.items():
        table = ".gcc_except_table." + name
        text = sec.get(".text." + name, sec.get(".cjinit_function." + name))
        require(text, name + " function section")
        section = (".text." if ".text." + name in sec else ".cjinit_function.") + name
        asm = subprocess.check_output(
            ["llvm-objdump", "-d", "--no-show-raw-insn", "--section=" + section, str(path)], text=True
        )
        calls = [
            int(pc, 16) for pc in re.findall(r"^\s*([0-9a-f]+):\s+(?:bl|blr|callq?|calll)\s", asm, re.M)
        ]
        got = lsda(sec[table], len(text), calls)
        expected = Counter(cleanup=counts["cleanup"], catch=counts["typed"] + counts["catchall"])
        require(
            got == expected and ((".rela" + table in sec) == bool(counts["typed"])),
            f"{name} action counts {got} expected {expected} or type relocation mismatch",
        )


def nested_fixture(path):
    ir = path.read_text()
    require(
        '%"record.default:Wrapped" = type { i8, { %"record.default:Aligned", [0 x <16 x i8>] } }' in ir,
        "missing zero-length vector alignment marker",
    )
    require(
        '@"default:Wrapped.ti.offsets" = private constant [2 x i32] [i32 0, i32 16]' in ir
        and "i16 2, i32 32, ptr null, i32 0, i8 16," in ir,
        "nested record offsets",
    )
    md = dict(re.findall(r"^!(\d+) = (.*)$", ir, re.M))
    check_members(md, "Wrapped", [0, 16], 32, 16, [8, 128])
    require(ir.count('byval(%"record.default:Wrapped") align 16') == 2, "nested byval call/decl")


def replay(root, src, suite):
    sc = schemas(src, suite)
    nested_fixture(root.parent / "nested" / "nested.ll")
    enumerate_records()
    for arch, triple in TARGETS.items():
        path = root / triple
        ir = (path / "m.ll").read_text()
        clang = (path / "c.ll").read_text()
        for module in (ir, clang):
            triple_text = re.search(r'target triple = "(.+)"', module)[1]
            require(
                triple_text.startswith(triple.split("-")[0])
                and ("linux" in triple_text) == (arch != "Win64"),
                triple_text,
            )
        signatures(arch, ir, clang)
        if arch == "Win64":
            asm = (path / "abi.s").read_text()
            temps = re.findall(r"leaq\s+(-?\d+)\(%rbp\), %rdx\s+movq\s+probe\w+.CJStubGV", asm)
            require(len(temps) == 6 and all(int(x) % 16 == 0 for x in temps), "Win64 temp offsets")
            require("leaq\t-48(%rbp), %rcx" in asm and ".seh_setframe %rbp, 128" in asm, "Win64 spill")
        md = metadata(ir, sc, arch)
        roots = debug_graph(ir, md)
        sites = functions(ir, roots)
        obj = path / "abi.o"
        if obj.is_file():
            if arch != "Win64":
                check_elf(obj, sites)
            dwarf = shutil.which("llvm-dwarfdump")
            if dwarf:
                result = subprocess.run([dwarf, "--verify", str(obj)], capture_output=True, text=True)
                require(
                    result.returncode == 0 and "No errors." in result.stdout,
                    result.stdout[-800:] + result.stderr[-800:],
                )
        else:
            dwarf = None
        print(
            f"{arch} 8 signatures, RTTI, {len(roots)} debug scopes/uses, 17 invokes, "
            + ("4 ELF LSDAs" if (obj.is_file() and arch != "Win64") else "IR-only (no binary .o committed)")
            + (", DWARF verified" if dwarf else ", IR debug checks verified")
        )
