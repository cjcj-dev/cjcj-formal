# Wave 24 Formal Suite 3 — CHIR Lowering, Closure Conversion, VTable & BCHIR Audit Findings

- **Target repository (read-only audited):** `/root/cj_build/wt_010_cjcj` (`packages/chir/src/**`)
- **Suite path:** `/tmp/wave24_codex_formal/chir_lowering_closure_vtable/`
- **Coverage:** **56** CHIR source files anchored (`53` previously uncovered non-test files in `packages/chir/src/`), **307** verified symbols, **15** Z3 SMT & state-machine proofs, **10/10** negative-control mutants caught (~1.1s runtime).

---

## Confirmed Real Soundness & Correctness Bugs

### Bug 1 (CRITICAL — Live Segfault `rc=139` & Silent Wrong-Code Miscompilation): Universal vs. Existential Quantifier Error in `ArenaTypeHierarchy.Subtype`

- **Exact location:**
  - `packages/chir/src/ArenaTypeQueries.cj:673-679` (`ArenaTypeHierarchy.Subtype`)
  - Called by `packages/chir/src/ArenaTypeQueries.cj:627` (`ExtensionBindings`) -> `packages/chir/src/opt/ArenaVTable.cj:888` (`VTableGenerator.Generate`) and `packages/chir/src/ArenaTypeQueries.cj:1040` (`ArenaGetExpectedFunc`)
- **Faulty code (`packages/chir/src/ArenaTypeQueries.cj:673-679`):**
  ```cangjie
  if (ArenaOptKind(types, childDeref, TypeKind.TYPE_GENERIC)) {
      for (i in 0..types.ReadType(childDeref).auxLen) {
          let bound = StripAllRefs(types, types.TypeAuxiliary(childDeref, i))
          if (!Subtype(bound, parentDeref, checking)) { return false }
      }
      return true
  }
  ```
- **Root cause:** A generic type parameter `T <: B_0 & B_1 & ... & B_{k-1}` is a subtype of `P` iff **there exists** (`ANY`) an upper bound `B_i` such that `B_i <: P` (the `P == Any` case is already handled at line 656). The implementation instead checks **universal** (`ALL`) quantification and defaults to `return true`. This breaks BOTH soundness and completeness in opposite directions:
  1. **Bug 1A — Multi-bound generic incompleteness (`auxLen >= 2`, Live Segfault `rc=139`):**
     For `T <: A & B` (where `A` and `B` are unrelated interfaces), `Subtype(T, A)` checks `Subtype(A, A) && Subtype(B, A)` = `false`. When `VTableGenerator.Generate` (`ArenaVTable.cj:888`) builds the vtable for `extend<T> Box<T> <: HasBar where T <: A & B` (where `HasBar <: HasFoo`), `ExtensionBindings` checks whether sibling `extend<T> Box<T> <: HasFoo where T <: A` applies via `Subtype(T, A)`, gets `false`, and **omits `HasFoo::foo` from the vtable** (leaving an abstract/null vtable slot).
     - **Z3 counterexample (`P07_generic_subtype_quantifier_soundness`):** `aux_len=2, sub_b0=True, sub_b1=False` -> `buggy_subtype=False` (must be `True`).
     - **Live `wt_010_cjcj` `cjc` reproducer (`vtable_multibound.cj`):**
       ```cangjie
       interface A { func a(): Int64 }
       interface B { func b(): Int64 }
       interface HasFoo { func foo(): Int64 }
       interface HasBar <: HasFoo { func bar(): Int64 }
       class AB <: A & B { public func a(): Int64 { 10 }; public func b(): Int64 { 20 } }
       class Box<T> { let v: T; init(v: T) { this.v = v } }
       extend<T> Box<T> <: HasFoo where T <: A { public func foo(): Int64 { v.a() + 100 } }
       extend<T> Box<T> <: HasBar where T <: A & B { public func bar(): Int64 { v.b() + 200 } }
       func callViaBar(x: HasBar): Int64 { x.foo() + x.bar() }
       main() { let hb: HasBar = Box<AB>(AB()); println(callViaBar(hb)) }
       ```
       Compiles cleanly (`compile_rc=0`), **faults at runtime with `SIGSEGV` (`run_rc=139`)**.
  2. **Bug 1B — Unbounded generic unsoundness (`auxLen == 0`, Live Type Confusion `rc=139` & Silent Wrong-Code Miscompilation):**
     For an unbounded generic `U` (`auxLen == 0`), the `for (i in 0..0)` loop executes zero times and returns `true` for **every** non-`Any` target `P` (`Subtype(U, Special) == true`!). In `VTableGenerator.Generate`, an unconstrained `extend<U> Wrap<U> <: Sub` (where `Sub <: Base`) falsely matches a constrained sibling `extend<T> Wrap<T> <: Base where T <: Special` and merges the constrained override into `Wrap<U>`'s vtable for ALL `U` (including `Wrap<Int64>`!).
     - **Z3 counterexample (`P07_generic_subtype_quantifier_soundness`):** `aux_len=0` -> `buggy_subtype=True` (must be `False`).
     - **Live `wt_010_cjcj` `cjc` reproducer 1 (`vtable_unbounded2.cj` — Type Confusion / `SIGSEGV`):**
       `extend<T> Wrap<T> <: Base where T <: Special { public func pick(): Int64 { v.magic() + 900 } }` + `extend<U> Wrap<U> <: Sub {}` called on `Wrap<Int64>(7)` dispatches `Special::magic()` on an unboxed `Int64`: compiles cleanly (`compile_rc=0`), **faults at runtime with `SIGSEGV` (`run_rc=139`)**.
     - **Live `wt_010_cjcj` `cjc` reproducer 2 (`vtable_unbounded4.cj` — Silent Wrong-Code Miscompilation):**
       When `pick()` returns `999` (default in `Base` is `1`), `Wrap<Int64>(7)` as `Base` compiles cleanly (`compile_rc=0`, `run_rc=0`) and prints **`unbounded4_pick=999 (expected 1)`**.
- **Fix:** Replace universal loop with existential check:
  ```cangjie
  if (ArenaOptKind(types, childDeref, TypeKind.TYPE_GENERIC)) {
      for (i in 0..types.ReadType(childDeref).auxLen) {
          let bound = StripAllRefs(types, types.TypeAuxiliary(childDeref, i))
          if (Subtype(bound, parentDeref, checking)) { return true }
      }
      return false
  }
  ```

---

### Bug 2 (HIGH — Const-Eval vs. Runtime Divergence): Signed `Int64 -> Float32` Double-Rounding in `BCHIRInterpreter`

- **Exact location:** `packages/chir/src/bchir/BCHIRInterpreter.cj:1709-1717` (`CastIntegerToTypeKind`) + `packages/chir/src/bchir/InterpreterValue.cj:131-139` (`InterpreterValue.MakeFloat`)
- **Faulty code (`packages/chir/src/bchir/BCHIRInterpreter.cj:1709-1717`):**
  ```cangjie
  if (IsFloatTypeKind(targetKind)) {
      if (IsUnsignedIntegerTypeKind(sourceKind)) {
          let unsignedRaw = BCHIRUInt64FromCell(
              if (sourceKind == TypeKind.TYPE_UINT_NATIVE && is32BitPointer) { TruncateUnsigned(raw, 32) } else { raw })
          let converted = if (targetKind == TypeKind.TYPE_FLOAT32) { Float64(Float32(unsignedRaw)) }
              else { Float64(unsignedRaw) }
          return FloatValueForTypeKind(targetKind, converted)
      }
      return FloatValueForTypeKind(targetKind, Float64(raw))
  }
  ```
- **Root cause:** Unsigned integers explicitly avoid double-rounding for `TYPE_FLOAT32` via `Float64(Float32(unsignedRaw))`, but the signed path at line 1716 passes `Float64(raw)` to `FloatValueForTypeKind(TYPE_FLOAT32, ...)` -> `InterpreterValue.MakeFloat(IFLOAT32, ...)` -> `Float64(Float32(Float64(raw)))`.
- **Z3 IEEE-754 FP counterexample (`P14_float_double_rounding_and_const_eval`):**
  - Input: `x = 18014399583223809` ($2^{54} + 2^{30} + 1$, strictly above the `Float32` midpoint $2^{54} + 2^{30}$).
  - Direct runtime conversion `Float32(x)` (single rounding, LLVM `sitofp i64 to float`): rounds UP to `18014400656965632.0f32` (`0x5A800001` = `1518338049`).
  - `BCHIRInterpreter` double-rounded `Float32(Float64(x))`: `Float64(x)` first rounds DOWN to exact `Float32` midpoint `18014399583223808.0`, then `Float32(...)` ties-to-even DOWN to `18014398509481984.0f32` (`0x5A800000` = `1518338048`) — **off by 1 ULP**.
- **Fix:** Mirror the unsigned path on line 1716:
  ```cangjie
  let converted = if (targetKind == TypeKind.TYPE_FLOAT32) { Float64(Float32(raw)) } else { Float64(raw) }
  return FloatValueForTypeKind(targetKind, converted)
  ```

---

### Bug 3 (HIGH — Const-Eval vs. Runtime Divergence): `IsTypecastOverflowForFloat` Rejects Truncating Boundary Values

- **Exact location:** `packages/chir/src/bchir/BCHIRInterpreter.cj:1550-1567` (`IsTypecastOverflowForFloat`)
- **Faulty code (`packages/chir/src/bchir/BCHIRInterpreter.cj:1555-1565`):**
  ```cangjie
  case TypeKind.TYPE_INT8 => value < Float64(Int8.Min) || value > Float64(Int8.Max)
  case TypeKind.TYPE_INT16 => value < Float64(Int16.Min) || value > Float64(Int16.Max)
  case TypeKind.TYPE_INT32 => value < Float64(Int32.Min) || value > Float64(Int32.Max)
  ...
  case TypeKind.TYPE_UINT8 => value < 0.0 || value > Float64(UInt8.Max)
  case TypeKind.TYPE_UINT16 => value < 0.0 || value > Float64(UInt16.Max)
  case TypeKind.TYPE_UINT32 => value < 0.0 || value > Float64(UInt32.Max)
  case TypeKind.TYPE_UINT64 => value < 0.0 || value >= 18446744073709551616.0
  ```
- **Root cause:** Float-to-integer conversion truncates toward zero BEFORE range checking. Live runtime verification on `wt_010_cjcj` `cjc` (`f2i_rt.cj`) outputs:
  `Int8(127.5)=127 Int8(-128.5)=-128 UInt8(-0.5)=0 UInt8(255.5)=255`
  However, `IsTypecastOverflowForFloat` compares raw `value` against `[Min, Max]` without truncating toward zero, so `BCHIRInterpreter` falsely raises `OverflowException` under default `@OverflowThrowing` for every fractional float in `(-1.0, 0.0)` (unsigned targets), `(Max, Max + 1.0)` (8/16/32-bit targets), and `(Min - 1.0, Min)` (signed 8/16/32-bit targets).
- **Z3 IEEE-754 FP counterexample (`P14_float_double_rounding_and_const_eval`):** `fv = 127.5` (and `-0.5`, `-128.5`, `255.5`).
- **Fix:** Check `trunc(value)` (or equivalently `value <= Float64(Min) - 1.0 || value >= Float64(Max) + 1.0` for 8/16/32-bit signed, `value <= -1.0 || value >= Float64(Max) + 1.0` for 8/16/32-bit unsigned, `value <= -1.0 || value >= 2^64` for `UInt64`).

---

### Bug 4 (MEDIUM — Assertion Abort & Metadata Loss): `BCHIR.Clone()` Aborts on Unlinked `BCHIR` and Drops Bytecode Annotations

- **Exact location:** `packages/chir/src/bchir/BCHIR.cj:70-75` (`BCHIRDefinition.Resize`) & `packages/chir/src/bchir/BCHIR.cj:274-279` (`BCHIR.Clone`)
- **Faulty code:**
  ```cangjie
  // BCHIR.cj:70-72
  public func Resize(newSize: Int64): Unit {
      CJC_ASSERT(newSize > bytecode.size)
      ...
  }
  // BCHIR.cj:274-279
  out.GetLinkedByteCode().Resize(linkedByteCode.Size())
  var cellIdx: Int64 = 0
  while (cellIdx < linkedByteCode.Size()) {
      out.Set(cellIdx, linkedByteCode.Get(cellIdx))
      cellIdx++
  }
  ```
- **Root cause:**
  1. For any unlinked `BCHIR` (`linkedByteCode.Size() == 0`), `out.GetLinkedByteCode().Resize(0)` executes `CJC_ASSERT(0 > 0)` and **aborts**.
  2. Even when `linkedByteCode.Size() > 0`, `BCHIR.Clone()` copies only raw bytecode cells and silently drops `mangledNamesAnnotations`, `codePositionsAnnotations`, `numArgs`, and `numLVars` on `linkedByteCode` (whereas `functions` and `globalVars` properly invoke `.Clone()`).
- **Fix:** Guard `if (linkedByteCode.Size() > 0)` and copy `linkedByteCode` metadata (or delegate to `linkedByteCode.Clone()`).

---

### Bug 5 (MEDIUM — Structural ABI Shape Comparison): `VTableShapeMatch` Omits `defId` and `auxBits`

- **Exact location:** `packages/chir/src/opt/ArenaVTable.cj:945-953` (`VTableShapeMatch`)
- **Faulty code:**
  ```cangjie
  private func VTableShapeMatch(types: ChirTypeReader, a: ChirTypeId, b: ChirTypeId): Bool {
      if (a == b) { return true }
      let left = types.ReadType(a)
      let right = types.ReadType(b)
      if (left.kind != right.kind || left.argLen != right.argLen) { return false }
      ...
  ```
- **Root cause:** `VTableShapeMatch` checks only `kind` and `argLen` without comparing `defId`, `auxBits`, or `flags`. Consequently, any two distinct `TYPE_STRUCT` or `TYPE_ENUM` definitions with the same generic arity, or two `TYPE_VARRAY` types with different lengths (e.g., `VArray<Int64, $2>` vs `VArray<Int64, $8>`, whose length lives in `auxBits`), are reported as ABI-identical by `VTableAbiMatch`.
- **Z3 counterexample (`P06_vtable_abi_wrapper_and_shape_match`):** `kind=TYPE_STRUCT, d1=0, d2=1` (or `kind=TYPE_VARRAY, x1=2, x2=8`).
- **Fix:** Include `left.defId != right.defId || left.auxBits != right.auxBits || left.flags != right.flags` in `VTableShapeMatch`.

---

### Bug 6 (MEDIUM — Subtype Over-Matching on Generic Parents): `ArenaTypeHierarchy.Subtype` Treats Generic Parent Args as Wildcards

- **Exact location:** `packages/chir/src/ArenaTypeQueries.cj:699-702`
- **Faulty code:**
  ```cangjie
  if (ArenaOptSameType(types, ancestor, parentDeref) ||
      ArenaOptBind(types, parentDeref, ancestor, HashMap<ChirTypeId, ChirTypeId>())) {
      return true
  }
  ```
- **Root cause:** Calling `ArenaOptBind(types, parentDeref, ancestor, ...)` treats any `TYPE_GENERIC` occurring inside `parentDeref` as an existential pattern variable that unifies with concrete type arguments of `ancestor`. Thus, if `class C <: I<Int64>`, then `Subtype(C, I<T>)` falsely returns `true` for an unrelated universally quantified type parameter `T`.
- **Fix:** Remove the `ArenaOptBind` fallback from `Subtype` (pattern unification belongs only in `ExtensionBindings` / `ArenaBindReceiver`, not in nominal subtyping).

---

### Bug 7 (LOW / LATENT CFG & Opt Edge Cases)

1. **`packages/chir/src/translate/TranslatorCondition.cj:209-214` (`TranslateTrivialPatternAsTable`):**
   In the `WILDCARD_PATTERN` branch, `patternBlock = CreateBlock()` is set as `defaultBlock = Some(patternBlock)` without emitting `CreateGoto(trueBlock, patternBlock)`, leaving an unterminated basic block. Currently unreachable only because `CanOptimizeLetPatternToSwitch` (`TranslatorMatch.cj:62`) rejects `patterns[0].astKind == WILDCARD_PATTERN`.
2. **`packages/chir/src/opt/ArenaClosureConversion.cj:3201-3214` (`SamePhysicalClosureSlotABI`):**
   Line 3205 returns `true` for any pair of `ccRefKind` types without checking whether two closure-reference types (`Ref<$Ci_A>` vs `Ref<$Ci_B>`) have compatible `$InstVirtualFunc` slot ABIs. Currently mitigated by Sema rejecting struct-to-interface variance inside function types, but structurally unsound for higher-order closure variance whenever two inner closure bases differ in `$i` ABI (e.g., `Nothing` vs value-type return or future value-subtype function variance).
3. **`packages/chir/src/opt/ArenaTailRecursion.cj:141, 177-184, 251-263` (`Rewrite`):**
   - Line 141 counts only `ExprKind.APPLY` (not `ExprKind.TRY_APPLY`) when checking `recursiveCalls != sites.size`.
   - Lines 177-184 move all expressions from `entry` (including local `ALLOCATE` slots) into the loop `header`, relying on downstream codegen hoisting allocas out of loops.
   - Lines 251-263 wrap every `STORE` to `group.returnValue` with `acc op source` without verifying that `group.returnValue` is never loaded and re-stored along a non-exiting path (which would apply `acc` twice).

---

## Formal Verification Suite Summary (`run.py`)

| # | Proof / Check | Method | Covered CHIR Areas |
|---|---|---|---|
| P01 | `capture_box_return_copy_protocol` | Z3 SMT (BV64 + Bool/Int) | `ArenaClosureConversion.cj`, `ChirArenaClone.cj` |
| P02 | `generic_lambda_instantiation_tail` | Z3 SMT (LIA) | `ArenaClosureConversion.cj`, `TranslatorExpr.cj`, `TranslatorMember.cj` |
| P03 | `closure_slot_abi_and_adapter` | Z3 SMT (BV64 + UF) | `ArenaClosureConversion.cj`, `CHIRMangling.cj` |
| P04 | `arena_compaction_and_intern_commit` | Z3 SMT (BV32 + LIA) | `ChirArenaCompaction.cj`, `ArenaLocalInternPool.cj`, `ArenaCHIRType.cj` |
| P05 | `vtable_slot_ordering_and_operator_split` | Z3 SMT + SM | `ArenaVTable.cj`, `NominalDeclTranslator.cj`, `DeclTranslator.cj` |
| P06 | `vtable_abi_wrapper_and_shape_match` | Z3 SMT + CE Witness | `ArenaVTable.cj` (exposes Bug 5) |
| P07 | `generic_subtype_quantifier_soundness` | Z3 SMT + CE Witnesses | `ArenaTypeQueries.cj`, `ArenaVTable.cj` (exposes Bugs 1A & 1B) |
| P08 | `method_index_and_variance_subtyping` | Z3 SMT (UF + Quantifiers) | `ArenaTypeQueries.cj`, `ArenaMethodIndex.cj` |
| P09 | `try_finally_and_forin_delay_exit_sm` | Exhaustive State Machine | `TranslatorException.cj`, `TranslatorLoop.cj`, `ArenaFlatForIn.cj`, `TranslatorExpr.cj` |
| P10 | `primitive_range_last_element_exact` | Z3 SMT (BV8/BV64 + Int) | `TranslatorLoop.cj` (`PreparePrimitiveRange`) |
| P11 | `short_circuit_and_let_pattern_cfg` | Z3 SMT + CFG Audit | `TranslatorCondition.cj` (exposes Bug 7.1) |
| P12 | `gc_leaf_prover_and_runtime_constraints` | Z3 SMT + Graph Check | `ArenaGCLeaf.cj`, `ArenaRuntimeChecks.cj` |
| P13 | `bchir_8byte_switch_and_clone` | Z3 SMT (BV64) + SM | `BCHIR.cj`, `CHIR2BCHIRAtomic.cj`, `BCHIRIntrinsic.cj`, `InterpreterValueUtils.cj` (exposes Bug 4) |
| P14 | `float_double_rounding_and_const_eval` | Z3 IEEE-754 FP + BV64 | `BCHIRInterpreter.cj`, `ArenaConstEval.cj` (exposes Bugs 2 & 3) |
| P15 | `tail_recursion_monoid_and_local_opts` | Z3 SMT (BV64 + LIA) | `ArenaTailRecursion.cj`, `ArenaRecursiveBaseCase.cj`, `ArenaPrivateFields.cj`, `ArenaDataflowFramework.cj`, `ArenaCallGraph.cj`, `ArenaTypeInfoHoist.cj`, `ArenaPruneUnusedStdInits.cj` |

### Negative-Control Mutants (10/10 Caught)
1. `M1_vtable_generic_subtype_universal_bug` — Real `ArenaTypeQueries.cj:673-679` universal quantifier bug
2. `M2_vtable_shape_match_ignores_defid` — Real `ArenaVTable.cj:945-953` missing `defId`/`auxBits`
3. `M3_closure_slot_abi_ignores_nested_closure_abi` — Real `ArenaClosureConversion.cj:3205` raw `ccRefKind` match
4. `M4_finally_skips_cleanup_on_break` — Missing finally execution on `break`
5. `M5_forin_delay_exit_wrong_stride` — Delay-exit stride `1` instead of `2` per crossed `for-in`
6. `M6_primitive_range_off_by_one_exclusive` — Missing `skipEnd` on half-open `..` range
7. `M7_short_circuit_evaluates_rhs_eagerly` — Eager RHS evaluation violating `false && rhs` trap suppression
8. `M8_bchir_int64_to_f32_double_rounding` — Real `BCHIRInterpreter.cj:1716` signed `Int64 -> Float64 -> Float32` double-rounding
9. `M9_bchir_clone_unconditional_resize` — Real `BCHIR.cj:274` `Resize(0)` assertion abort
10. `M10_tailrec_non_wrapping_mul_accumulator` — Reordering `THROWING` `MUL` into accumulator loop
