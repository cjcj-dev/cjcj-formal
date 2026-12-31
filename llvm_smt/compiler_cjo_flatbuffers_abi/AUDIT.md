# .cjo FlatBuffers serialization: proofs and source audit

Source: `/tmp/wt_cjcj_integrated` at `5c5686f4f`. Run `python3 run_compiler_cjo_flatbuffers_abi.py`
(`-v` prints counterexamples, `--cjcj-root` selects another tree).

## What is proved

| Cases | Claim |
|---|---|
| A1-A4 | Range checks do not wrap; vtable, slot, inline field and vector element reads stay in the buffer; length * elemSize cannot overflow |
| A5-A8 | Every table offset moves forward, so the table graph is acyclic; depth and table counts stay within limits; the table budget does not wrap |
| A9-A12 | The reader's own checks, 1-based index checks, and the length bound of a verified vector |
| B1-B2 | The 13 tag tables in `CjoWireMapping.cj` do not alias, except INTERNAL/PRIVATE package access; local modes are a bijection |
| B3-B8 | Annotation targets, attribute words, runtime annotation bits, index flags, positions and omitted defaults round trip |
| C1-C5 | Sorted insertion, unique order for distinct keys, dense type indices, allocation-independent order, repeatable import marking |
| D1-D2 | Verifier layouts cover every slot written, for the 19 of 24 compared tables that have no recorded gap |

Every solver claim has at least one negative control that must produce a counterexample.

## Limits

- These are models of the checks, not a proof about the compiled code. The tag tables, modes, masks, flags,
  attribute numbers and layout sizes are parsed from the sources; the bounds and ordering logic is transcribed by hand
  and tied to the sources by the line citations.
- Acyclicity covers table offsets only. Type, declaration and expression indices are plain data and can form cycles (FIND 3).
- Generic constraints, macro and plugin metadata are covered through the encodings and layouts above. There is no end-to-end
  proof that a whole package survives export and import.
- C4 assumes the slot of an integer hash is its low bits. It shows how the order can change, not that it did.
- D1 compares slot counts, not field types.
- B1 covers the encoders in `CjoWireMapping.cj`. The decoders and the reverse maps in `Mapping.cj` are not modelled.
- FIND 1 is about `VerifyCjoPackage`, the path used by `CjoReader.cj:176`. The bindings verifier in `ModuleFormatReadBindings.cj` checks the Decl, Reference, Binary and Try slots; the schema has no constant for Func slot 8.

## Findings

All findings come from reading the source. None was reproduced with a running cjcj.
The runner prints them with exact `file:line`; findings do not affect the exit status.

1. **Confirmed in source.** The verifier layouts stop short of slots the writer emits and the loader reads: Decl 20 (isRawIdentifier) and 21 (pluginMeta), Func 8 (runtime annotations), Reference 5 (isRaw), Binary 1 (hasSideEffect), Try 2-4 (handlers). Reader bounds checks keep this memory safe, but a malformed file passes verification with wrong values, and an unchecked pluginMeta or handler vector length can drive up to 2^32-1 loop iterations.
   `packages/flatbuffers/src/CjoVerifier.cj:44`, `packages/modules/src/ModuleFormatWriteBindings.cj:41`, `packages/modules/src/ModuleFormatWriteBindings.cj:109`, `packages/modules/src/ModuleFormatWriteBindings.cj:84`, `packages/modules/src/ModuleFormatWriteBindings.cj:187`, `packages/modules/src/CjoDeclWriter.cj:386`, `packages/modules/src/CjoDeclLoader.cj:687`, `packages/modules/src/CjoDeclLoader.cj:123`, `packages/modules/src/CjoExprLoader.cj:564`, `packages/modules/src/CjoExprLoader.cj:880`, `packages/modules/src/CjoExprLoader.cj:1010`
2. **Confirmed in source.** GetFormatExprByIndex checks only for zero, so a malformed index makes the loader treat a word past the vector as an offset. Indirect keeps the read in the buffer; the result is a wrong table or an exception.
   `packages/modules/src/CjoSignatureMaterializer.cj:366`, `packages/modules/src/CjoReader.cj:141`
3. **Confirmed in source.** SetTypeTy loads type arguments before caching the type, so a self-referential non-generic type in a malformed file recurses without limit. The verifier's acyclicity covers table offsets, not type indices.
   `packages/modules/src/CjoTypeLoader.cj:283`, `packages/modules/src/CjoTypeLoader.cj:323`
4. **Confirmed in source.** LoadPos indexes allFileIds with an unchecked file index: a malformed position throws instead of being rejected.
   `packages/modules/src/CjoSignatureMaterializer.cj:380`
5. **Possibly intended.** INTERNAL and PRIVATE package access share wire value 2, so PRIVATE loads back as INTERNAL.
   `packages/modules/src/CjoWireMapping.cj:220`, `packages/modules/src/CjoWireMapping.cj:221`
6. **Latent.** The 7 + 8 bit split drops annotation target bit 15. Only targets 0-9 exist today.
   `packages/modules/src/CjoDeclWriter.cj:1173`
7. **Latent, no differing output observed.** Declaration and implicit-import order follow HashSet iteration. Newer stdlib trees on this machine iterate in hash-slot order and Node hashes its process-wide objectId, so output order can depend on earlier allocations.
   `packages/modules/src/CjoWriter.cj:346`, `packages/modules/src/CjoWriter.cj:383`, `packages/ast/src/Node.cj:251`
8. **Latent.** Upper bounds with equal String() keep their input order, so the order is canonical only for distinct strings.
   `packages/modules/src/CjoTypeWriter.cj:203`
9. **Latent.** Export writes withImplicitExport = false into the AST and never restores it, so exporting the same Package again with different needs can keep a stale false.
   `packages/modules/src/CjoWriter.cj:377`
10. **Confirmed in source.** The table budget does not count strings. Many tables sharing one long string vector make verification cost tables x strings.
   `packages/flatbuffers/src/CjoVerifier.cj:192`, `packages/flatbuffers/src/FlatBufferRuntime.cj:726`
