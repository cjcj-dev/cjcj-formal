# Wave 37 source findings

Run `python3 counterexamples.py` here to replay the ten Z3 SAT witnesses below against the unmutated source. Paths are relative to `CJCJ_ROOT`. These queries are separate from the 339 negative controls. Each solver has a 5000 ms timeout.

F1–F4 show local classification or traversal discrepancies. F5–F6 show arithmetic boundaries. F7–F9 depend on the supplied intermediate representation and include two cases for F7. The queries establish behavior of the named routines under the stated inputs. They do not establish end-to-end reachability from a legal program or a downstream miscompilation.

## Sema

### F1 — Completed sibling mistaken for recursion

`packages/sema/src/FFI/CFFICheck.cj:106`, `IsStructZeroSized`, checks every prior visit. Line 112 adds the current struct, line 118 passes the same list down and line 125 returns without removing the completed struct.

**Z3 SAT** `parent=1 first=2 second=2 zero=False`. Let 2 be an empty struct and 1 have two non-static fields of type 2. The first succeeds and leaves 2 in the list. The second fails the cycle test. Both fields have zero size and there is no back edge.

**Fix** Track only the current recursion path, removing the current type in a finally block. Cache completed results separately if useful.

### F2 — An inline VArray edge is absent from the recursive-type graph

`packages/sema/src/EliminateRecursiveTypes.cj:113`, `RecursiveTypeGraph.AddField`, adds struct and enum edges and descends through tuples at lines 115–116. The VArray branch is absent. `packages/codegen/src/ArenaCGTypeLayouts.cj:463`, `ArenaCGTypeLayouts.ContainsActiveEnum`, walks the array argument and detects the active enum at line 443. The layout fallback at line 262 explicitly handles VArray.

**Z3 SAT** `length=1 sema_cycle=False layout_cycle=True`. A closed enum E with a payload containing one inline E in a VArray has an E-to-E storage dependency. Sema omits that edge. Codegen has a separate recursion fallback.

**Fix** Traverse the instantiated element of inline VArrays and define the zero-length policy jointly with layout construction. Keep pointer and already-boxed edges out of the value graph.

### F3 — Nested tuple discovery and member rewriting disagree

`packages/sema/src/EliminateRecursiveTypes.cj:116`, `RecursiveTypeGraph.AddField`, recursively descends tuples. In the same file, `checkAndUpdateDeclTyWithNewTy` at lines 219–226 checks only immediate elements and returns before rebuilding a nested occurrence. Lines 229–243 replace only direct matches.

**Z3 SAT** `depth=2 edge=True rewrite=False`. A writable concrete field of type `((E, Unit), Unit)` contributes E to the graph. Selecting E for boxing leaves the inner E unchanged in the field's type. The global flag set at line 290 is independent of this local rewrite.

**Fix** Rebuild each tuple along the discovered path, preserve tuple metadata and reuse unchanged children. Keep the shared-catalog AST protection at lines 293–296.

### F4 — SCC reconstruction changes the documented boxing tie order

`packages/sema/src/EliminateRecursiveTypes.cj:155`, `RecursiveTypeGraph.SubGraph`, promises original insertion order. Lines 162–165 add each vertex together with its edges. `RecursiveTypeGraph.AddArc` inserts the destination at line 106. `RecursiveTypeGraph.PeekEnumToBox` at line 76 keeps the first equal maximum.

**Z3 SAT** `degree_B=1 degree_C=1 expected=1 chosen=2`. Insert X→A, X→B, A→C, C→B, B→A in that order. The SCC consists of struct A (0) and enums B (1), C (2). Its sorted order is A,B,C. Adding A→C immediately inserts C, so reconstruction yields A,C,B and C wins the tie. The SCC membership itself is correct.

**Fix** Add all sorted vertices in a first pass. Copy the induced edges in a second pass.

### F5 — Folded array rank can exceed UInt64

`packages/sema/src/TypeManager.cj:1312`, `TypeManager.GetArrayTy`, adds the inner array rank to the outer rank without a local range check.

**Z3 SAT** `outer=18446744073709551615 inner=1 mathematical_rank=18446744073709551616`. The sum needs 65 bits. This is an API boundary case for a nested array with a valid element. The rank-preservation proof assumes a representable sum.

**Fix** Check the outer rank against UInt64.Max minus the inner rank before folding. Return a diagnostic or invalid type on overflow.

### F9 — A repeated extension parameter can pass the mapping count check

`packages/sema/src/MultiTypeSubstUtils.cj:255`, `generateTypeMappingByArgs`, calls Put on every occurrence. `packages/ast/src/TypeSubst.cj:100`, `TypeSubst.Put`, delegates to `SubstOrderedMap.Set`, which replaces an existing value at line 51. `packages/sema/src/GenericInstantiation/MonoCollector.cj:381`, `MonoCollector.Instantiate`, checks map cardinality and then checks for open values at line 385.

**Z3 SAT** `map_size=1 actual0=10 actual1=11 stored=11 pattern_ok=False`. For the hypothetical pattern `Pair<T,T>` and concrete arguments 10,11, one concrete mapping remains for one formal. These two checks alone cannot establish consistency. This matters if earlier validation has not already excluded that input.

**Fix** Validate repeated bindings for type equality before insertion and propagate a conflict explicitly to the collector.

## CHIR

### F7 — Extension owner binding can diverge from structural pattern matching

`packages/chir/src/opt/ArenaVTable.cj:994`, `VTableGenerator.BindOwner`, assigns top-level generic parameters positionally. `VTableGenerator.MergeType` visits nominal extensions at line 1002. `packages/chir/src/ArenaTypeQueries.cj:395`, `ArenaExtensions`, retrieves the nominal bucket. The structural matcher `ArenaBindPattern` checks repeated bindings at line 264 and descends recursively at line 274.

**Z3 SAT F7** `first=7 second=7 arg0=10 arg1=11 bound=11 pattern_ok=False`. If `Pair<T,T>` reaches this loop for `Pair<A,B>`, the second assignment replaces the first even though the structural matcher rejects the pair.

**Z3 SAT F7b** `wrapper=20 needed=10 stored_or_missing=4294967295`. For `Owner<Struct<T>>` matched to `Owner<Struct<A>>`, the outer argument is a struct (wire kind 20). With no prior binding for T, the positional loop skips it. Structural descent would bind T to A (10). The sentinel represents a missing entry.

**Fix** Match each extension in an isolated binding map using the recursive receiver matcher. Merge successful, applicable mappings only. Verify that the front end permits each shape before treating these local cases as source-language regressions.

### F8 — A closed clone signature does not guarantee a closed body

`packages/chir/src/opt/ArenaDevirtualization.cj:1691`, `ArenaFrozenInstances.CreateInstFuncIfPossible`, rejects an open substituted signature. Lines 1692–1697 register body value types without an equivalent rejection. The clone clears its generic parameters at line 1736. `ArenaFrozenInstances.RegisterType` at line 1769 delegates generic leaves to `packages/chir/src/ArenaTypeQueries.cj:236`, `ArenaOptSubstitute`, which preserves an unmapped leaf.

**Z3 SAT** `formal=7 local_binder=8 signature=10 local_after=8`. A clone with T→10 and signature leaf T passes. A body-only, unbound U with a distinct name survives. The example assumes U is free in the clone and has no independent nested binder.

**Fix** Before publishing a clone, check all registered type roots for remaining free variables relative to their scopes. Retain the original call if any required binding is missing.

## Codegen

### F6 — The inline enum tag can push a representable payload past the LLVM length limit

`packages/codegen/src/ArenaCGTypeLayouts.cj:315`, `ArenaCGTypeLayouts.EnumLayout`, adds four bytes to the union size. Line 316 converts the total to UInt32 without a preceding limit check. The payload sum at line 277 also uses a finite-width accumulator.

**Z3 SAT** `payload=4294967292 total=4294967296 low_bits=0`. Consider the non-Android, exhaustive, non-generic, reference-free path with three constructors and one populated payload. A payload of 4,294,967,292 bytes fits UInt32. The tagged total exceeds UInt32.Max. Zero is the low word, without assuming a particular overflow mode for the conversion.

**Fix** Use checked accumulation and require union size at most UInt32.Max minus four before narrowing, or use a validated wider array API.

## Scope

No other source discrepancy was established in the modeled paths. In particular, the SCC partition check covers every directed three-vertex graph. It cannot establish that graph construction included every required storage edge. The two enum traversal findings address that distinction.
