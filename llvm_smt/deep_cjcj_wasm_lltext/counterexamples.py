#!/usr/bin/env python3
"""Independent SAT replays of source boundaries. Never counted as mutants."""

from paired_smt import check_z3
import sys

sys.dont_write_bytecode = True
from binary import BUF, FB
from core import body, bv, need, num, source, verify_sources, z
from layout import L
from printing import C, P, strings
from structure import CHIR, MOD


def sat(label, condition, **terms):
    solver = z.Solver()
    solver.set(timeout=5000)
    solver.add(condition)
    result = check_z3(solver)
    if result != z.sat:
        raise RuntimeError((label, result))
    model = solver.model()

    def show(term):
        value = model.eval(term)
        return repr(value.as_string()) if z.is_string_value(value) else str(value)

    print(label, "z3 SAT", ", ".join(f"{k}={show(v)}" for k, v in terms.items()))


def wasm():
    raw = source("WasmBinary")[1]
    start = num(r"nextDataOffset: UInt32 = (\d+)u32", raw)
    pages = num(r"initialPages: UInt32 = (\d+)u32", raw)
    finish = body(MOD + "finish")
    need(
        finish,
        "memSec.u32(initialPages)",
        "memSec.u32(maxPages)",
        "s.i32(Int32(seg.offset))",
        "s.bytes(seg.bytes)",
    )
    need(body(CHIR + "internStringData"), "mod.addData(bytes, align: 1u32)")
    need(body(MOD + "addData"), "nextDataOffset = off + UInt32(bytes.size)")
    size, offset, align, n, i = z.BitVecs("size offset align n i", 32)
    end = z.ZeroExt(1, size) + start
    sat(
        "W01",
        z.And(size == 1047553, z.UGT(end, pages * 65536)),
        size=size,
        end=end,
        capacity=bv(pages * 65536),
    )
    sat("W02", z.And(n == 1, i == 0, z.UGT(n, i)), initial=n, maximum=i)
    bias = num(r"align - (\d+)u32", body(MOD + "addData"))
    mask = align - bias
    off = (offset + mask) & ~mask
    sat(
        "W03a",
        z.And(offset == start, align == 3, z.URem(off, align) != 0),
        align=align,
        offset=off,
        remainder=z.URem(off, align),
    )
    sat("W03b", z.And(align == 0, z.ULT(align, bias)), align=align, subtrahend=bv(bias))
    rounding = num(r"nextDataOffset \+ (\d+)u32", body(MOD + "currentDataEnd"))
    out = z.ZeroExt(1, offset) + rounding
    sat("W04a", z.And(offset == 0xFFFFFFF8, z.UGT(out, 0xFFFFFFFF)), cursor=offset, sum=out)
    sat(
        "W04b",
        z.And(offset == 0xFFFFFFF8, align == 16, z.ULT(off, offset)),
        cursor=offset,
        alignment=align,
        low32=off,
    )
    sat(
        "W04c",
        z.And(offset == 0xFFFFFFF8, align == 1, size == 8, z.ULT(off + size, off)),
        cursor=offset,
        size=size,
        low32=off + size,
    )
    cast = num(r"u32\(UInt(\d+)\(v\)\)", body(BUF + "u32#Int64"))
    length = z.BitVec("length", 64)
    narrow = z.Extract(cast - 1, 0, length)
    sat(
        "W05", z.And(length == 2**32, z.ZeroExt(64 - cast, narrow) != length), size=length, low32=narrow
    )
    need(body(FB + "addLocal"), "paramCount + UInt32(localTypes.size)")
    sat("W06", z.And(n == 0xFFFFFFFF, i == 1, z.ULT(n + i, n)), params=n, locals=i, low32=n + i)
    need(body(MOD + "addFunc"), "UInt32(imports.size + funcs.size)")
    need(body(MOD + "addImportFunc"), "UInt32(imports.size)")
    sat(
        "W07",
        z.And(n == 0, i == 0, n + i == n, n + i != n + 1 + i),
        imports=n,
        definitions=i,
        old_definition=n + i,
        late_import=n,
        new_definition=n + 1 + i,
    )
    need(
        body(MOD + "setGlobalI32"),
        "let old = globals[Int64(idx)]",
        "old.valType, old.mutable, initI32: value",
    )
    sat("W08a", z.And(n == 0, i == 0, z.UGE(i, n)), global_count=n, index=i)
    default = num(r"initI64!: Int64 = (\d+)", raw)
    sat(
        "W08b", z.And(length == 7, length != default), old_i64=length, reconstructed_i64=bv(default, 64)
    )
    table = num(r"return (\d+)u32", body(CHIR + "tableSlotOf"))
    block = num(r"\?\? (\d+)", body(CHIR + "blockTargetIndex"))
    cached, known = z.Bools("cached known")
    sat(
        "W09a",
        z.And(z.Not(cached), z.Not(known), n == 0, z.UGE(bv(table), n)),
        cached=cached,
        known=known,
        slot=bv(table),
        slots=n,
    )
    sat(
        "W09b",
        z.And(z.Not(known), n == 1, i == 0, bv(table) == i, z.ULT(i, n)),
        known=known,
        unrelated_slot=i,
        returned=bv(table),
    )
    sat(
        "W10",
        z.And(z.Not(known), n == 1, i == 0, bv(block) == i, z.ULT(i, n)),
        target_found=known,
        entry=i,
        returned=bv(block),
    )
    for label, ref, fragment in [
        ("W11a", FB + "localGet", "code.u32(idx)"),
        ("W11b", FB + "call", "code.u32(funcIdx)"),
        ("W11c", FB + "callIndirect", "code.u32(typeIdx)"),
        ("W11d", MOD + "addTableFunc", "tableEntries.add(funcIdx)"),
        ("W11e", MOD + "addExport", "WasmExportEntry(name, kind, idx)"),
    ]:
        need(body(ref), fragment)
        sat(label, z.And(i == 1, n == 1, z.UGE(i, n)), count=n, index=i)
    last = num(r"body.byte\((0x\w+)u8", body(FB + "encode"))
    op = num(r"code.byte\((0x\w+)u8", body(FB + "block"))
    remaining = n + bv(int(op == 2)) - bv(int(last == 11))
    sat("W12", z.And(n == 1, remaining != 0), initial_frames=n, remaining=remaining)
    need(body(MOD + "internType"), "typeList.add((params, results))", "typeMap[key] = idx")
    first = num(r"WASM_I32: UInt8 = (0x\w+)u8", raw)
    second = num(r"WASM_I64: UInt8 = (0x\w+)u8", raw)
    sat("W13", z.And(n == first, i == second, n != i), cached_parameter=n, aliased_parameter=i)
    need(body(CHIR + "emitFunctionBody"), "for (i in 0..params.len)", "valToLocal[pid] = i")
    sat(
        "W14",
        z.And(n == 0, size == 1, i == 0, z.ULT(i, size), z.UGE(i, n)),
        signature_arity=n,
        root_arity=size,
        slot=i,
    )


def llvm():
    p = body(P + "NameAnonymousGlobals")
    need(p, "g.name = candidate", "used.add(candidate)")
    need(body("Model:LLSymtab.Add"), "if (v.name.isEmpty())", "if (map.contains(v.name))")
    prefix = strings(p)[0]
    seed = num(r"var unnamed = (\d+)", p)
    named = z.String("named")
    # For an initially empty symbol table, Add skips the anonymous name.
    # NameAnonymousGlobals assigns directly, without reinserting it.
    registered = z.BoolVal("symtab.Add(" in p or "mod.Rename(" in p)
    assigned = z.StringVal(prefix + str(seed))
    new = z.If(registered, z.Concat(named, z.StringVal(".1")), named)
    sat(
        "L01",
        z.And(z.Not(registered), named == assigned, new == assigned),
        registered=registered,
        printed=assigned,
        added=new,
    )
    need(body(P + "Attachments"), '"!" + LLNames.Name(kind) +')
    ch = z.BitVec("first", 8)
    sat("L02", z.And(ch == 48, z.UGE(ch, 48), z.ULE(ch, 57)), first_byte=ch)
    run = body(P + "Run")
    need(run, "+ mod.layoutText +", "+ mod.triple +", 'mod.inlineAsm.split("\\n", removeEmpty: true)')
    for label, attr in [("L03a", "layoutText"), ("L03b", "triple")]:
        line = next(x for x in run.splitlines() if "+ mod." + attr + " +" in x)
        before, after = strings(line)
        raw = z.String("raw")
        rendered = z.Concat(z.StringVal(before), raw, z.StringVal(after))
        sat(
            label,
            z.And(raw == 'x"y', z.Contains(rendered, z.StringVal('x"y'))),
            raw=raw,
            printed=rendered,
        )
    first, blank, last = z.Strings("first blank last")
    lines = z.Concat(first, z.StringVal("\n"), blank, z.StringVal("\n"), last)
    kept = z.Sum(*[z.If(z.Length(x) > 0, 1, 0) for x in (first, blank, last)])
    sat(
        "L04",
        z.And(first == "a", blank == "", last == "b", kept != 3),
        input_lines=lines,
        nonempty_lines=kept,
    )
    need(body(C + "DINode"), 'sb.append("|${f.key}=")', "sb.append(f.text)", "nodes.get(key)")
    a, b, c = z.Strings("a b c")
    one = z.Concat(z.StringVal("T|k="), a)
    two = z.Concat(z.StringVal("T|k="), b, z.StringVal("|q="), c)
    sat(
        "L05",
        z.And(b == "x", c == "y", one == two, a != b),
        one_field=a,
        two_first=b,
        two_second=c,
        key=one,
    )
    t = body(L + "AlignTo")
    unit = num(r"value \+ align - (\d+)\) / align", t)
    v, align, count = z.BitVecs("value align count", 64)
    sat("L06a", z.And(v == 8, align == 0, v + align - unit != 0), value=v, divisor=align)
    wide = z.ZeroExt(1, v) + z.ZeroExt(1, align)
    sat(
        "L06b",
        z.And(v == 2**64 - 8, align == 8, z.UGT(wide, 2**64 - 1), v & 7 == 0),
        value=v,
        align=align,
        intermediate=wide,
    )
    t = body(L + "ParseNumber")
    radix = num(r"value = value \* (\d+)", t)
    need(t, "b >= b'0' && b <= b'9'")
    sat(
        "L07a",
        z.And(ch == 120, z.UGT(ch, 57), v == 3, v * radix + 2 == 32),
        skipped_ascii=ch,
        parsed=v * radix + 2,
    )
    exact = z.ZeroExt(4, v) * radix + 6
    sat(
        "L07b",
        z.And(v == 1844674407370955161, z.UGT(exact, 2**64 - 1)),
        prefix=v,
        digit=bv(6),
        exact=exact,
    )
    div = num(r"ParseNumber\(fields\[1\]\) / (\d+)", body(L + "init"))
    sat("L08", z.And(v == 7, z.UDiv(v, div) == 0), pointer_bits=v, pointer_bytes=z.UDiv(v, div))
    need(
        body(L + "SizeBits"),
        "AllocSize(ty.elem.getOrThrow()) * ty.count * 8",
        "SizeBits(ty.elem.getOrThrow()) * ty.count",
    )
    sat(
        "L09a",
        z.And(v == 1, count == 2**61, (v * count * 8) == 0),
        element_bytes=v,
        count=count,
        low_bits=v * count * 8,
    )
    bias = num(r"SizeBits\(ty\) \+ (\d+)", body(L + "StoreSize"))
    sat("L09b", z.And(v == 2**64 - 1, z.ULT(v + bias, v)), bits=v, bias=bv(bias), low_sum=v + bias)
    found = num(r"var found = (\d+)", body(L + "ElementAt"))
    sat("L10", z.And(count == 0, z.UGE(bv(found, 64), count)), fields=count, result=bv(found))
    need(body(P + "AlignText"), "if (a == 0)", "a.toString()")
    sat("L11", z.And(align == 3, align != 0, align & (align - 1) != 0), printed_align=align)
    need(body(P + "EscapeMDName"), "var clean = name.isEmpty()", "if (clean) { return name }")
    need(run, "EscapeMDName(n.name)")
    sat("L12", z.And(named == "", z.Length(z.Concat(z.StringVal("!"), named)) == 1), name=named)


if __name__ == "__main__":
    verify_sources()
    wasm()
    llvm()
