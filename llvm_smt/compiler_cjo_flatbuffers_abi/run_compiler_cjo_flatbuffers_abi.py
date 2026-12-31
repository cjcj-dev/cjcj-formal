#!/usr/bin/env python3
"""Runs the .cjo FlatBuffers proofs, checks every source citation, and prints the findings.

Exit status: 0 all proofs, controls, citations and anchors hold; 1 something failed; 3 no Z3.
Findings do not affect the exit status.
"""
import argparse
import json
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
LIMIT = 180.0

V = "packages/flatbuffers/src/CjoVerifier.cj"
R = "packages/flatbuffers/src/FlatBufferRuntime.cj"
M = "packages/modules/src/"

# case -> [(file, line, text that must be on that line)]
CITES = {
    "A1": [(R, 524, "elemLen < size_ && elem <= size_ - elemLen")],
    "A2": [(V, 130, "if (vtSize < 4) { return false }"), (V, 138, "slot < vtSize"),
           (R, 650, "Check((vtableSize & 1u16) == 0u16) && Verify(vtable, Int64(vtableSize))")],
    "A3": [(V, 132, "if (size < 4 || !verifier.Verify(pos, size)) { return false }"),
           (V, 147, "if (offset < 4 || !verifyField(pos + offset, size - offset, fields[i], previous))"),
           (V, 157, "return width <= available && verifier.VerifyAlignment(pos, alignment)")],
    "A4": [(R, 596, "let maxElems = opts.maxSize / elemSize"), (R, 597, "Int64(vectorSize) < maxElems"),
           (R, 600, "let byteSize = 4 + elemSize * Int64(vectorSize)")],
    "A5": [(R, 705, "offset != 0u32"), (R, 708, "Int32(offset) >= 0"), (R, 711, "Verify(start + Int64(offset), 1)")],
    "A6": [(V, 162, "let target = pos + offset"), (V, 187, "let pos = vec + 4 + i * 4")],
    "A7": [(R, 722, "depth < opts.maxDepth && numTables < opts.maxTables"), (V, 90, "options.maxDepth = 128u32")],
    "A8": [(V, 95, "data.size >= Int64(MAX_CJO_MAX_TABLES / 4u32)"), (V, 98, "UInt32(data.size) * 4u32")],
    "A9": [(M + "CjoReader.cj", 98, "IsInBounds(pos, 1)"), (M + "CjoReader.cj", 215, "pos <= data.size - width")],
    "A10": [(M + "CjoReader.cj", 72, "slot > vtableSize - 2")],
    "A11": [(M + "CjoPackageIndex.cj", 49, "Int64(typeIndex) > typeCount"),
            (M + "CjoPackageIndex.cj", 176, "wire == 0 || Int64(wire) > rows.size")],
    "B2": [("packages/ast/src/ASTModalInfo.cj", 21, "func WireValue(): UInt8"),
           ("packages/ast/src/ASTModalInfo.cj", 29, "func FromWire(value: UInt8): ASTMode")],
    "B3": [(M + "CjoDeclWriter.cj", 1171, "targets & 0xff80u16"), (M + "CjoDeclLoader.cj", 1046, "(UInt16(anno2) << 7) | UInt16(anno1)")],
    "B4": [(M + "CjoTypeWriter.cj", 295, "words[wordIndex] | (1u64 << bitIndex)"),
           (M + "CjoPackageIndex.cj", 55, "UInt64(AttributeIndex(attr) % 64)")],
    "B7": [(M + "CjoTypeWriter.cj", 472, "AppendU32(out, UInt32(Int32(value)))")],
    "C1": [(M + "CjoTypeWriter.cj", 203, "values[index].String() <= valueText")],
    "C2": [(M + "CjoWriter.cj", 427, "sort(pending, by:")],
}

# (id, kind, summary, citations)
FINDS = [
    (1, "confirmed in source",
     "The verifier layouts stop short of slots the writer emits and the loader reads: Decl 20 (isRawIdentifier) and "
     "21 (pluginMeta), Func 8 (runtime annotations), Reference 5 (isRaw), Binary 1 (hasSideEffect), Try 2-4 "
     "(handlers). Reader bounds checks keep this memory safe, but a malformed file passes verification with wrong "
     "values, and an unchecked pluginMeta or handler vector length can drive up to 2^32-1 loop iterations.",
     [(V, 44, "Record(funcBody), byteField, byteField, Record(autoDiff)"),
      (M + "ModuleFormatWriteBindings.cj", 41, "builder.StartTable(22)"),
      (M + "ModuleFormatWriteBindings.cj", 109, "builder.StartTable(6)"),
      (M + "ModuleFormatWriteBindings.cj", 84, "builder.StartTable(2)"),
      (M + "ModuleFormatWriteBindings.cj", 187, "builder.StartTable(if (hasHandlers) { 5 } else { 2 })"),
      (M + "CjoDeclWriter.cj", 386, "builder.AddU8(8, runtimeAnnoBits)"),
      (M + "CjoDeclLoader.cj", 687, "reader.U8Field(infoTable, 20, 0u8)"),
      (M + "CjoDeclLoader.cj", 123, "for (i in 0..reader.VectorLength(entries))"),
      (M + "CjoExprLoader.cj", 564, "while (handlerIdx < handlerCount)"),
      (M + "CjoExprLoader.cj", 880, "MF_BINARY_INFO_VT_HASSIDEEFFECT"),
      (M + "CjoExprLoader.cj", 1010, "MF_REFERENCE_INFO_VT_ISRAW")]),
    (2, "confirmed in source",
     "GetFormatExprByIndex checks only for zero, so a malformed index makes the loader treat a word past the vector "
     "as an offset. Indirect keeps the read in the buffer; the result is a wrong table or an exception.",
     [(M + "CjoSignatureMaterializer.cj", 366, "VectorOffsetElement(flatAllExprs, Int64(exprIndex) - 1)"),
      (M + "CjoReader.cj", 141, "let pos = vector + 4 + index * 4")]),
    (3, "confirmed in source",
     "SetTypeTy loads type arguments before caching the type, so a self-referential non-generic type in a malformed "
     "file recurses without limit. The verifier's acyclicity covers table offsets, not type indices.",
     [(M + "CjoTypeLoader.cj", 283, "LoadType(args.GetUInt32(0u32))"), (M + "CjoTypeLoader.cj", 323, "CacheType(tyIndex, ty)")]),
    (4, "confirmed in source",
     "LoadPos indexes allFileIds with an unchecked file index: a malformed position throws instead of being rejected.",
     [(M + "CjoSignatureMaterializer.cj", 380, "allFileIds[Int64(fileIndex - 1u32)]")]),
    (5, "possibly intended",
     "INTERNAL and PRIVATE package access share wire value 2, so PRIVATE loads back as INTERNAL.",
     [(M + "CjoWireMapping.cj", 220, "AccessLevel.INTERNAL => 2u8"), (M + "CjoWireMapping.cj", 221, "AccessLevel.PRIVATE => 2u8")]),
    (6, "latent",
     "The 7 + 8 bit split drops annotation target bit 15. Only targets 0-9 exist today.",
     [(M + "CjoDeclWriter.cj", 1173, "UInt8((anno2 >> 7) & 0xffu16)")]),
    (7, "latent, no differing output observed",
     "Declaration and implicit-import order follow HashSet iteration. Newer stdlib trees on this machine iterate in "
     "hash-slot order and Node hashes its process-wide objectId, so output order can depend on earlier allocations.",
     [(M + "CjoWriter.cj", 346, "for (dependentFileNode in dependentFiles)"),
      (M + "CjoWriter.cj", 383, "for (implicitAddedPkgName in importedDeclPkgNames)"),
      ("packages/ast/src/Node.cj", 251, "return objectId.hashCode()")]),
    (8, "latent",
     "Upper bounds with equal String() keep their input order, so the order is canonical only for distinct strings.",
     [(M + "CjoTypeWriter.cj", 203, "values[index].String() <= valueText")]),
    (9, "latent",
     "Export writes withImplicitExport = false into the AST and never restores it, so exporting the same Package "
     "again with different needs can keep a stale false.",
     [(M + "CjoWriter.cj", 377, "importSpec.withImplicitExport = false")]),
    (10, "confirmed in source",
     "The table budget does not count strings. Many tables sharing one long string vector make verification cost "
     "tables x strings.",
     [(V, 192, "case Texts => verifier.VerifyString(Some(target))"), (R, 726, "numTables++")]),
]


def check_cites(root):
    bad, seen = [], {}
    groups = list(CITES.items()) + [(f"FIND {n}", c) for n, _, _, c in FINDS]
    for name, cites in groups:
        for path, line, text in cites:
            if path not in seen:
                try:
                    with open(os.path.join(root, path), encoding="utf-8") as f:
                        seen[path] = f.read().split("\n")
                except OSError as e:
                    seen[path] = []
                    bad.append(f"{name}: {e}")
            rows = seen[path]
            if line > len(rows) or text not in rows[line - 1]:
                near = [i + 1 for i, row in enumerate(rows) if text in row]
                bad.append(f"{name}: {path}:{line} lacks {text!r}; found at {near or 'no line'}")
    return bad, sum(len(c) for _, c in groups)


def check_anchors(root):
    with open(os.path.join(HERE, "anchors.json"), encoding="utf-8") as f:
        anchors = json.load(f)["anchors"]
    bad, count = [], 0
    for a in anchors:
        with open(os.path.join(root, a["file"]), encoding="utf-8") as f:
            text = f.read()
        for s in a["symbols"]:
            count += 1
            if s not in text:
                bad.append(f"{a['case']}: {a['file']} lacks {s!r}")
    return bad, count


def main():
    began = time.time()
    ap = argparse.ArgumentParser()
    ap.add_argument("--cjcj", "--cjcj-root", dest="cjcj_root", default=os.environ.get("CJCJ_ROOT", "/tmp/wt_cjcj_integrated"))
    ap.add_argument("-v", "--verbose", action="store_true", help="print every counterexample")
    args = ap.parse_args()
    os.environ["CJCJ_ROOT"] = args.cjcj_root
    import check_cjo_flatbuffers_abi_smt as suite           # exits 3 without Z3
    results = suite.run_all()
    failed = [r for r in results if not r[1]]
    for name, ok, detail in results:
        if not ok or args.verbose or "/ control" not in name:
            print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if args.verbose or not ok else ""))
    bad_cites, cites = check_cites(args.cjcj_root)
    bad_anchors, anchors = check_anchors(args.cjcj_root)
    for b in bad_cites + bad_anchors:
        print(f"[FAIL] {b}")
    for n, kind, summary, where in FINDS:
        print(f"[FIND] {n} ({kind}): {summary}")
        print("       " + ", ".join(f"{p}:{line}" for p, line, _ in where))
    proofs = sum(d == "proved" for _, ok, d in results)
    controls = sum("/ control" in n and ok for n, ok, _ in results)
    took = time.time() - began
    late = took >= LIMIT
    print(f"{proofs} proofs, {controls} negative controls, {len(results) - proofs - controls - len(failed)} source checks, "
          f"{cites} citations, {anchors} anchor symbols, {len(FINDS)} findings, "
          f"{len(failed) + len(bad_cites) + len(bad_anchors) + late} failures, {took:.1f}s")
    return 1 if failed or bad_cites or bad_anchors or late else 0


if __name__ == "__main__":
    sys.exit(main())
