# Audit Report: `cjcj` Sema Definite Init, Visibility/Sealed, Extend Coherence & Const Eval

This directory contains Z3 SMT formal models, proofs, negative controls, and bug-finding witnesses auditing four core subsystems of `cjcj` semantic analysis and compile-time constant evaluation against `/tmp/wt_cjcj_integrated`.

## Formal Proofs Summary

1. **`verify_init.py`** (`InitializationChecker.cj`):
   - `MergeFlow` semilattice laws (associativity, commutativity, idempotence, unreachable identity) and lattice monotonicity.
   - `CheckInitInIfExpr` and `CheckConditionFlow` (`&&` short-circuit) definiteness soundness.
   - `CheckInitInWhileExpr` (0-trip edge), `CheckInitInDoWhileExpr` (pre-write `break` bypass).
   - `CheckInitInTryExpr` and `ApplyFinallyState` definiteness preservation & entry-diff guard.
   - `NotAssignableVariable` / `possibleReassignments` / outer-loop `let` single-assignment and standalone `this` escape blocking.
2. **`verify_vis_sealed.py`** (`TypeCheckAccess.cj`, `DeclAttributeChecker.cj`, `TypeCheckClassLike.cj`, `StructInheritanceChecker.cj`, `CheckInternalTypeUse.cj`):
   - `AccessIsVisible` monotonicity over `PRIVATE < INTERNAL < PROTECTED < PUBLIC` and `NONE < SAME_MODULE < CHILD < SAME_PACKAGE`, plus `INTERNAL` non-leakage across sibling packages in `SAME_MODULE`.
   - `CheckAccessVisibility` override visibility non-weakening and multi-level transitivity.
   - `sealed` / `open` / `abstract` class & member rules and `OPEN_TO_MOCK` subclassing rejection.
   - `CheckInternalTypeUse` (`IsCompatibleAccessLevel`) non-leakage through top-level and generic type arguments.
3. **`verify_extend.py`** (`TypeCheckExtend.cj`, `StructInheritanceChecker.cj`, `TypeManager.cj`):
   - `CheckExtendOrphanRule` coherence across direct and transitive super-interfaces.
   - `SetExtendExternalAttr` visibility bounds and non-export of direct extensions on imported types.
   - Plain interface diamond conflict symmetry (`UpdateInheritedMemberIfNeeded`) and modal default specificity merge commutativity/associativity (`MergeModalDefaults`).
   - `DeterminingSkipExtendByInheritanceRelationship` sequence conflict symmetry and `CheckExtendExportDependence`.
4. **`verify_const_eval.py`** (`OverflowChecking.cj`, `BCHIRInterpreter.cj`, `ConstEvaluationChecker.cj`):
   - Bit-exact Z3 BitVec equivalence of `IsSignedAddOverflow` (64-bit), `IsSignedSubOverflow` (64-bit), `IsSignedMulOverflow` (16-bit), `IsUnsignedAddOverflow` (64-bit), `IsUnsignedSubOverflow` (64-bit) with mathematical overflow, wrapping, and saturation.
   - Signed 64-bit division (`MIN / -1` overflow) and remainder (`MIN % -1 == 0` non-overflow) semantics.
   - `BinShiftOpIntCase` shift width safety across 8/16/32/64-bit widths (including unsigned values with MSB set).
   - Integer typecast signed->unsigned range exactness and `BCHIRInterpreter` `MAX_STEPS` / `MAX_CALL_DEPTH` termination variant.

## Real Soundness / Crash Bugs Discovered (`[FIND]`)

| ID | Location (`file:line`) | Defect Summary |
|---|---|---|
| `FIND-INIT-1` | `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:2640` | `GetNonFuncDeclsInSuperClass` checks `if (superClasses.contains(superClass))` (inverted `!`) on an initially empty `HashSet` (line 817), immediately returning before visiting any grandparent superclass (and infinitely recursing if already present). |
| `FIND-INIT-2` | `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:1644` | Inside a concrete non-open class `init()`, a lambda assigning `this.x = 1` before `this.x = 2` bypasses `ClosureCapture.cj:131` (exempts non-open concrete classes), `CheckLetFlagInMemberAccess` (`GetOutMostSymbol` finds `init()`), and `CheckInitInAssignExpr:1644` (`needCheck` only checks `REF_EXPR`, not `MEMBER_ACCESS`), violating both `let` single-assignment and pre-init capture rules. |
| `FIND-INIT-3` | `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:2501` | `CheckInitInConstructors` skips `DisableAttr(Attribute.INITIALIZED)` when `IsOtherInit(fd.constructorCall)` is true, leaving uninitialized fields marked `INITIALIZED` (from `CheckInitInTypeDecl:2472`) during delegating `this(...)` argument evaluation, allowing pre-init field reads and `this` escape inside `this(...)` arguments. |
| `FIND-VIS-1` | `packages/sema/src/TypeCheckExpr/DeclCheck.cj:750` | `DeclCheck` gates `TypeCheckClassLikeCheckSealedInheritance` (and `CheckThreadContextInheritance`) on `(inheritedType as RefType).isSome()` (while `TypeCheckClassLikeCheckClassInheritedTypes` is dead/uncalled). Writing `class Evil <: otherpkg.SealedBase {}` uses a `QualifiedType`, completely bypassing cross-package `sealed` inheritance protection. |
| `FIND-VIS-2` | `packages/sema/src/TypeCheckExtend.cj:1030` | `CheckExtendDeclAfterBodies` passes `decl` (`extendedType.GetTarget()`) instead of `extendDecl` to `TypeCheckClassLikeCheckSealedInheritance` and `CheckThreadContextInheritance`. For imported extended types, `decl.TestAttr(IMPORTED)` is `true` so `!child.TestAttr(IMPORTED)` is `false` (bypassing sealed check); for primitive types (`target == None`), both checks are skipped completely. |
| `FIND-VIS-3` | `packages/sema/src/TypeCheckAccess.cj:329` | `IsLegalAccess` immediately returns `true` for any `Decl` that is not `VarDecl`, `FuncDecl`, or `ClassLikeDecl`. Since `StructDecl`, `EnumDecl`, and `TypeAliasDecl` do not inherit `ClassLikeDecl`, `TypeCheckTypeCheckAccessLegality` (`TypeCheckType.cj:43`) allows accessing `private`/`internal` structs, enums, and type aliases. |
| `FIND-VIS-4` | `packages/sema/src/TypeCheckAccess.cj:412` | `IsTargetMemberVisibleToNode` short-circuits `if (IsSameFile(node, target)) { return true }` before `IsLegalAccess`. Called from `LookUpImpl.cj:989` on members collected across superclasses by `fieldLookupClass`, this lets a subclass in the same file resolve its superclass's `private` members. |
| `FIND-VIS-5` | `packages/sema/src/LegalityOfUsage/CheckInternalTypeUse.cj:126` | `CheckNominalDeclAccessLevelValidity` returns early on `ASTKind.EXTEND_DECL`, allowing `public` members inside exported `extend` blocks to expose `private`/`internal` types in their signatures. |
| `FIND-EXT-1` | `packages/sema/src/TypeManager.cj:3111` | `IsExtendInheritRelation(r, l)` builds a one-way substitution `GenerateTypeMappingByTy(r.GetTy(), l.GetTy())`, violating symmetry between generic and specialized extends, and never resets `isRSuper` across outer loop iterations while `break` only exits the inner loop. |
| `FIND-EXT-2` | `packages/sema/src/TypeCheckExtend.cj:1246` | `CheckSpecializationExtendDupImstantation` skips any `compareSuperInterfaceTy` with `HasGeneric() || typeArgs.isEmpty()` (and omits transitive super-interfaces on `compareExtend`), silently accepting overlapping generic extends (e.g., `extend<T> Box<T> <: I<T>` + `extend<U> Box<Array<U>> <: I<Array<U>>`) and non-generic sub-interface duplicates (`SubI <: I<Int64>`). |
| `FIND-CONST-1` | `packages/chir/src/bchir/BCHIRInterpreter.cj:661` | `CastOrRaiseExceptionForInt` passes `TypeKind.TYPE_RUNE` directly into `OverflowChecker.IsTypecastOverflowForInt`, where `OverflowChecking.cj:123` calls `UnsignedWidth(TYPE_RUNE)` and throws an unhandled `IllegalArgumentException`, crashing the compiler on `const` integer-to-`Rune` casts. |
| `FIND-CONST-2a` | `packages/chir/src/bchir/BCHIRInterpreter.cj:1506` | `IsTypecastOverflowForFloat` checks `value > bounds[1] || value < bounds[0]`, which evaluates to `false` for IEEE-754 `NaN`, bypassing `RaiseOverflowException` and passing `NaN` to host `Int64(raw)` / `UInt64(raw)`. |
| `FIND-CONST-2b` | `packages/chir/src/bchir/BCHIRInterpreter.cj:1498` | `Float64(Int64.Max)` rounds up in IEEE-754 double to `2^63` (`9223372036854775808.0 > Int64.Max`), and `Float64(UInt64.Max)` (line 1502) rounds up to `2^64`. Inputs `2^63` / `2^64` pass `value > bounds[1]` as `false` and overflow host `Int64`/`UInt64` casts; additionally `InterpretTypeCastForFloat` (line 712) ignores `OverflowStrategy`. |
| `FIND-CONST-3` | `packages/chir/src/bchir/BCHIRInterpreter.cj:1304` | Unlike `BIN_DIV_EXC`/`BIN_MOD_EXC` by zero (line 1240), `PushIfNotOverflow` (line 1304), `BinShiftOpIntCase` (lines 1332, 1336), and `CastOrRaiseExceptionForInt` (line 667) never call `TryDispatchBuiltinException`, aborting const eval instead of unwinding to a `const` `try/catch` handler. |
