# Wave 36 source findings

The seven SAT queries in `findings.py` use the source behavior without mutations. They describe six discrepancies or limits on stronger properties. Run `python3 findings.py` to replay them. Paths are relative to `CJCJ_ROOT`. These are counterexamples in the extracted models. They do not establish that every path is reachable through a complete compiler invocation.

## Modules

### 1. Imported-only back edges can succeed during header resolution

`packages/modules/src/ImportResolution.cj:354` in `ImportManager.ResolveImportedPackageForFile` rejects the edge from an imported package back to a source package. At line 359 the other branch calls `ImportManager.HandleParsedPackage`. Its macro promotion test at `packages/modules/src/ImportResolution.cj:397` falls through to success at line 405 for ordinary packages.

**Z3 SAT** `imported_cycle` gives `current_imported=True target_imported=True active_ancestor=True macro_only=False success=True`. Take source R importing A, A importing B and B importing A. Assume both imported headers have paths, there is no prior failure, and A is already parsed but still active. The last edge passes this branch. The model distinguishes that edge from the separately checked direct self-import diagnostic at `packages/modules/src/ImportDiagnostics.cj:339` in `ImportManager.CheckImports`. No claim is made about later diagnostics.

**Recommended fix.** If all dependency cycles must fail here, track active headers separately from completed headers. Reject edges to active ancestors, retain completed-header sharing for diamonds and remove active entries on all exits.

### 2. A diamond can cache the first importer's visibility

`packages/modules/src/ImportLookup.cj:182` in `ImportManager.AddPackageDeclMap` checks only the package name. It marks the package at line 186, computes the importer relation at line 190 and filters re-exports at line 215. `ImportManager.BuildPackageMembers` has the same structure at `packages/modules/src/ImportLookup.cj:357`, lines 360, 380 and 392. `IsVisibleFromPackage` distinguishes a child from a sibling for internal declarations at `packages/modules/src/ImportLookup.cj:516`.

**Z3 SAT** for both `AddPackageDeclMap` and `BuildPackageMembers` gives `access=1 first_relation=1 other_relation=2 child_first=True sibling_first=False`. Let the diamond arms be m.p.child and m.sibling. Both visit m.p, which internally re-exports an otherwise eligible public declaration. Starting with empty caches, the child causes inclusion and the sibling causes exclusion. The second visit returns immediately in either order. This is a difference in the constructed maps before any subsequent lookup filters.

**Recommended fix.** Cache candidate declarations with their re-export conditions and evaluate those conditions per importer, or key both the visited state and the materialized maps by package and visibility context.

### 3. Direct dependency order depends on macro re-export iteration

`packages/modules/src/PackageDependencies.cj:108` in `DependencyGraph.GetDirectDependencyPackageDecls` iterates the re-export set. It deduplicates at line 111, appends ordinary results at line 117 and caches the list at line 123. Only the direct edge names were sorted. In contrast, `DependencyGraph.GetAllDependencyPackageNames` sorts the final name list at `packages/modules/src/PackageDependencies.cj:197`.

**Z3 SAT** `macro_reexport_order` gives `first=1 second=2 xy=258 yx=513`. For two previously unseen ordinary leaves of a macro package, the two possible set enumerations yield byte pairs 0x0102 and 0x0201. The sets agree. This demonstrates dependence on enumeration order, conditional on that order varying. It does not predict a particular hash implementation's iteration order.

**Recommended fix.** Sort the re-export names before each enqueue or append step if list order is part of the contract. Otherwise specify set semantics for callers.

### 4. Reusing a generic declaration maps only the common prefix

`packages/modules/src/CjoDeclLoader.cj:610` in `CjoSignatureMaterializer.MapFlatGenericParameters` takes the minimum of the wire and existing arities. The assignment at line 616 maps this prefix. The reuse branch of `CjoSignatureMaterializer.SetFlatGeneric` at `packages/modules/src/CjoDeclLoader.cj:530` returns after that call.

**Z3 SAT** `partial_binder_mapping` gives `wire=2 existing=1 mapped=1 unmapped=1`. With two distinct wire binders and one existing parameter, the second binder gets no association in this call. The common-prefix bounds theorem passes. Full signature preservation on this branch requires matching arities. The query makes no assumption about whether earlier cache selection already guarantees that condition.

**Recommended fix.** Check equal arity before reuse, or make the equality precondition explicit and rebuild the generic when it fails.

## FlatBuffers

### 5. The two range predicates disagree on the exact whole buffer

`packages/flatbuffers/src/FlatBufferRuntime.cj:524` in `VerifierTemplate.Verify` requires the requested length to be strictly smaller than the buffer. `packages/modules/src/CjoReader.cj:215` in `CjoFlatBuffer.IsInBounds` allows equality at position zero.

**Z3 SAT** `full_span` gives `start=0 length=16 size=16 reader=True verifier=False`. Both predicates agree for positive starting positions in the modeled nonnegative range. This boundary distinction may be intentional for FlatBuffers compatibility. It alone does not show rejection of a valid package.

**Recommended fix.** Document the strict verifier contract if intentional. Otherwise use an inclusive length comparison and retain the subtraction-based end check. Test both whole-buffer and nonzero exact-end reads.

## CHIR serialization

### 6. MultiBranch source-expression field is absent from the verifier projection

`packages/chir/src/ser/CHIRFlatBufferWriteBindingsExpression.cj:355` in `MultiBranchBuilder.add_sourceExpr` writes slot 2. `PackageFormat_MultiBranch.GetSourceExpr` at `packages/chir/src/ser/CHIRFlatBufferBindingsExpression.cj:288` reads VT 8. `PackageFormat_MultiBranch.Verify` at `packages/chir/src/ser/CHIRFlatBufferBindingsExpression.cj:291` checks the base and case vector, then ends the table at line 297. `WireBodyDecoder.Payload` at `packages/chir/src/ser/ChirArenaDeserializer.cj:1177` consumes the getter.

**Z3 SAT** `multibranch_projection` gives `value=1 vt=8 verified=False`. The ordinary non-default field is emitted and read. VT 8 is absent from the set of fields mentioned by the verifier. The field round-trip theorem covers the writer and reader only for this field.

**Recommended fix.** Include the UInt8 field with alignment one in the table verifier and test that the verifier projection covers all consumed scalar fields.

## Sema

No additional discrepancy was established in the modeled sema paths. The checks cover visibility agreement, generic arity, constraint and cache logic, and selected extension and interface rules. Subtyping, identity, and the results of external lookups are abstract inputs.
