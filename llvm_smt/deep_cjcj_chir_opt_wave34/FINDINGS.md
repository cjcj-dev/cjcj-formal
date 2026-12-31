# Wave 34 CHIR optimization and codegen

The replay passed **184 proofs and 184 negative controls** on the read-only checkout at `CJCJ_ROOT`. Both anchor checks passed 184 of 184 entries across 80 distinct declarations in 19 files. There were no skipped, ambiguous or mismatched entries.

| Module | UNSAT | SAT mutants |
| --- | ---: | ---: |
| Constant evaluation and folding | 60 | 60 |
| Range analysis | 38 | 38 |
| CHIR transforms | 33 | 33 |
| Codegen lowering | 53 | 53 |

Each proof asks whether an input can violate a postcondition under the stated assumptions. Its negative control changes a guard, operation, width or data flow and requires a concrete counterexample. The separate arithmetic checks below explore what happens outside those assumptions. They do not contribute to the totals.

## Source findings

### Trace lengths can differ from the common extent

In `packages/chir/src/opt/ArenaLatePasses.cj:956–974`, `ArenaCoverageRun.TraceMemoryComparison` takes the minimum for strings. For array equality it multiplies only the left count by the element width. The CString branch also uses only the left size. The comparison hook is emitted before the original call. The proof `trace_array_conditional` therefore assumes the right operand is at least as long and that the byte count fits UInt32.

Z3 returned SAT for these length calculations on the unmodified model.

| Path | Input | Result |
| --- | --- | --- |
| Array, lines 969–974 | Left 2, right 1, width 4 | The emitted length is 8 bytes. The common extent is 4. |
| CString, lines 957–959 | Left length 2, right length 1 | The length argument is 2. The shorter string has 1 byte of content. |
| Array conversion, lines 971–974 and `ArenaCoverageRun.Cast` at 840–843 | Both counts 536,870,912, width 8 | The product is 2³² bytes. Narrowing to UInt32 gives 0. |

Use both operand lengths when computing the common extent. Check the product against the hook width before narrowing and explicitly handle larger traces. The witnesses concern length arithmetic. Runtime hook behavior and allocation feasibility were outside this replay.

### Layout limits require upstream bounds

Two local arithmetic checks returned SAT when their input bounds were removed. Whether a valid compilation can supply such extreme values remains unverified.

- `packages/codegen/src/CGUtils.cj:192–194`, `AlignedUpTo`. For offset 18,446,744,073,709,551,608 and alignment 8, the input is already aligned, but the intermediate sum is 2⁶⁴. Compute the padding from the remainder and check that adding the padding fits UInt64.
- `packages/codegen/src/ArenaCGTypeInfos.cj:259–260`, `ArenaCGTypeInfos.DefineConcrete`, and line 525, `ArenaCGTypeInfos.EnumCtorOffsets`. An offset of 4,294,967,296 becomes zero in i32 metadata. Require each offset to fit UInt32 before emission or document the earlier size check that guarantees it.

No further source defect was established in the modeled paths. In particular, the four-byte global alignment failure is a **mutant**. The current implementation at `packages/codegen/src/EmitGlobalVariableIR.cj:36–47` includes the storage ABI alignment.

## Proof scope

- `field_path_injective` models two canonical decimal components from 0 through 99 in six bytes. It suppresses leading zeroes and pads after the final slash. Removing the middle slash lets `11/1/` and `1/11/` both encode as `111/`. Across 30 timed repetitions the proof and mutant together took 2.45–3.98 ms per pair.
- Power checks cover all literal exponents 0 through 8, modular i64 results, the shared multiplication budget, overflow propagation and saturation. Exact intermediate products suffice for the overflow predicate because the first overflow remains set. The dynamic step checks exponent decomposition.
- Integer casts cover every pair of signed and unsigned 8-, 16-, 32- and 64-bit types. Floating-point checks cover finite-value classification. Rune checks cover scalar validity and unsigned extension.
- Layout checks assume natural pointer alignment of 4 or 8 bytes, power-of-two alignment through 64 bytes for rounding, and representable intermediate sums. The field permutation proof covers all three-field permutations. TypeInfo checks use the generated 64-bit map and a 32-bit projection with four bytes removed per preceding pointer. LLVM layout operations are modeled by their contracts. No target compiler or runtime was executed.
