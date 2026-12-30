# Sema generics and type system: bounded verification

Source: cjcj `22ab17cb0b`, `packages/sema/src/`. Run `python3 run_compiler_sema_generics_types.py`
(about 8 s, standard library only). Add `--cjcj DIR` to check the 38 file:line citations.

The verifier is a Python transcription of the source rules, checked exhaustively over small finite
universes. **It does not run the compiler.** A PASS or a [FIND] is a statement about the transcribed
rules. No finding has been reproduced with a Cangjie program.

## Invariants that hold

| Check | Statement | Bound |
|---|---|---|
| order | Strict subtyping (`implicitBoxed: false`) is reflexive, transitive and antisymmetric on ground types, and never relates two runtime layouts | about 100 ground types |
| rules | Function parameters contravariant, returns covariant; tuples covariant; arrays, class and enum arguments invariant; strict implies boxed | expectation table; all pairs for the last |
| override | An accepted override has identical parameters and is a layout-preserving function subtype of its parent | 100 x 100 signatures, no enum parameters |
| subst | Substitution terminates, and is idempotent for every mapping that `HaveCyclicSubstitution` does not flag | 512 mappings, 3 variables |
| compose | `t[m1][m2] = t[m2 after m1]` if `m2` introduces no variable of `dom(m1)` | acyclic `m1`, 2 variables |
| stable | Strict subtyping survives instantiation when bounds are **classes** | `T <: Base`, `U <: Derived` |
| bounds | Bound climbing terminates without the cache for every legal bound set; `T <: Cmp<T>` is legal | 512 bound sets |
| mono | The worklist always halts; the recursion limit fires exactly on a reachable growing call cycle | 484 two-function programs, limit scaled from 128 to 24 |
| joins | Joins are least upper bounds; solver results satisfy all constraints | 9 class-like types |
| merge | Two distinct defaults are always flagged; a single default is never lost | 3 inherited members |
| gates | Visibility never weakens; `HALF` is the top mode | full tables |

34 of 34 mutants are killed, each by a named witness. Three of them (`sealed`, `superclass_open`,
`static_match`) are weak: the check restates the source condition, so it only pins the transcription.

## Findings

**[FIND] F1. Interface-bounded generics break strict subtyping after instantiation.**
`isGenericSubtype` (`TypeManager.cj:3953`) accepts `T <: I` in strict mode when `I` is a bound of `T`,
so `(T) <: (I)` and `()->T <: ()->I`. With `T = S`, a struct implementing `I`, `(S) <: (I)` is false
because it needs boxing. The same function refuses `T <: Any` for this reason, so `T <: I <: Any` is
also not transitive.

**[FIND] F2. The override return guard covers only a bare generic.**
`CheckReturnOverrideByGeneric` (`StructInheritanceChecker.cj:1464`) rejects returning `T` over `I`, but
returning `(T, T)` over `(I, I)` passes it and then passes through F1. At `T = S` the layouts differ.
This is the finding to try first with a real program.

**[FIND] F3. Parameter identity is directional for enums.**
`CheckTypeCompatibility` (`TypeManager.cj:2266`) returns IDENTICAL for two enums whose arguments are
merely not INCOMPATIBLE. `Option<Derived>` against `Option<Base>` is IDENTICAL, the reverse is not.
`IsFuncParameterTypesIdentical` relies on it, so `f(Option<Base>)` counts as overriding
`f(Option<Derived>)`, although neither type is a strict subtype of the other.

**[FIND] F4. `Option<T>` and `Option<U>` are identical parameter types.**
For two distinct generics without bounds, `checkGenericType` (`TypeManager.cj:4210`) compares only
whether each has bounds. Callers may map one declaration's generics onto the other's first, which
would make this harmless; that was not modelled.

**[FIND] F5. `RefEnum` is covariant.** `ref E<Derived> <: E<Base>` holds through
`isStructOrEnumSubtype`, while plain enums are invariant. `RefEnumTy` comes from
`EliminateRecursiveTypes.cj`; whether differing arguments can reach this path is not established.

**[FIND] F6. Equivalent bounds can be rejected.** `CheckGenericTypeBoundsMapped` rejects a child bound
`{Derived}` against parent bounds `{Derived, Base}`. It is likely unreachable: `CheckAndReduceUpperBounds`
prunes redundant bounds, and `GetAllGenericUpperBounds` folds several bounds into one intersection.

## Behaviour that is not a defect

- **N1.** With cyclic bounds, a query can leave a wrong negative cache entry. Such bounds are diagnosed
  as illegal, so this matters only before that check runs.
- **N2.** Boxed subtyping is a coercion and is not transitive: `Option<Int64> <: Any <: Option<Any>`.
- **N3.** One plain default inherited through two interfaces must be implemented again.
  `tests/modal_iface_diamond/neg_plain_diamond.cj` expects this and says the official std does the same.
- Swap mappings `{T:=U, U:=T}` act as the identity; `TypeInstantiationSubstitution_test.cj` asserts it.

A finding fence never fails the run. If the model stops reproducing one, it prints `[FENCE-STALE]`.

## Not modelled

Placeholder type variables, `Quest`, ArkTS and common/specific types, union types, `noCast` functions,
`MultiTypeSubst` expansion, modal default merging, access checks beyond visibility, and full constraint
collection in `Unify`. Bound legality is abstracted to "a generic reaches itself through bare generic
bounds". Upstream C++ parity was not checked: no C++ reference was located.

The `joins` check transcribes only the scan-and-verify step of `FindSmallestTy` and the check of lower
bounds against upper bounds. `BatchJoin` and `BatchMeet`, which use boxed subtyping, are not transcribed.
Parameter and return modes are left out of the override check; `gates` checks only the mode order itself.
