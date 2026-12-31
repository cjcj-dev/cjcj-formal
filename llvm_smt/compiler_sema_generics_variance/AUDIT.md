# Sema generic variance, overrides, bounds and type aliases: Z3 suite

Source: cjcj `3ee59075d3`, `packages/sema/src/`. Run `python3 run_compiler_sema_generics_variance.py`
(about 1 s; Z3 is taken from the environment, `Z3_PYTHONPATH`, or a sibling `.deps`/`.tools`).

The solver works on a hand transcription of the source rules and **does not run the compiler**.
The four findings were also reproduced with a real cjcj binary, as described below.

## What is proved

Subtyping queries are one step of an induction on type depth: the rule at the root is transcribed and
the relation on components is uninterpreted. They hold at every depth, given the hypotheses listed here.

| Group | Statement |
|---|---|
| `order.*` | Strict subtyping is reflexive, transitive and antisymmetric |
| `alias.*-modulo` | The same laws hold on expanded types, and fail on unexpanded alias names |
| `variance.*` | Calls through a function supertype are safe (parameters contravariant, returns covariant). `Array<T>` and generic class arguments are invariant, so writes and reads through another view are safe |
| `bounds.*` | Checking every bound justifies every use of `T <: B0 & B1 & B2`; reducing bounds to their meet keeps the same solutions; the bound worklist terminates |
| `override.*` | An accepted override can be called through the parent signature, keeps the return layout, never narrows visibility, and has bounds that every legal caller meets |
| `alias.unmarked-edge...`, `alias.re-expansion...` | Every alias cycle has a marked member, so expansion terminates. The marking is also executed on all alias graphs with up to 4 declarations |
| `alias.shared-pair...` | The per-call memo makes `type P2 = (P1, P1)` chains linear |

Every proof has at least one control, a broken rule for which the solver finds a counterexample. Each
proof also checks that its hypotheses are satisfiable.

**Assumed, not proved:** inheritance is acyclic and transitively closed, and supertype arguments compose
under substitution. `override.return-keeps-layout` covers bare return types;
`override.tuple-return...` covers pairs only when the generic bounds are classes. F1 is the other case.

**There is no expansion depth cap.** The task asked for a proof that one prevents blowup, but the source
has none. Termination is proved from cycle marks instead, and the missing size limit is finding F4.

## Findings

Binary: `/tmp/wt_cjcj_fix_target/release/bin/cjc` (built 2026-12-30, reports `1.2.0-alpha.20260721165458
(cjcj)`), with the runtime from `/root/verify_each_work/sdk`. Its exact commit is unknown. `TypeManager.cj`,
`TypeCheck.cj` and `InheritanceChecker/` last changed in the audited tree on 2026-12-29. "Official" is
cjc LTS 1.0.5. Reproduce with `repro/run_repro.sh`.

**[FIND] F1. An override can return `(T, T)` where the parent returns `(I, I)`.**
`InheritanceChecker/StructInheritanceChecker.cj:1468`. `CheckReturnOverrideByGeneric` rejects a bare `T`
over `I` but not a tuple of them. The program compiles without an error and dies with SIGSEGV when `T` is a
struct. With a class it prints the right answer. The official compiler also accepts the program and
crashes, with a class too.

**[FIND] F2. `(T, T)` converts to `(I, I)` without boxing.** `TypeManager.cj:3967`. This is the cause of F1:
`isGenericSubtype` accepts `T <: I` even with `implicitBoxed: false`. It needs no override:
`func g<T>(x: (T, T)): (I, I) where T <: I { return x }` crashes for a struct, on the official compiler too.

**[FIND] F3. `f(Option<Base>)` counts as overriding `f(Option<Derived>)`.** `TypeManager.cj:2283`.
`CheckTypeCompatibility` answers IDENTICAL for enums whose arguments are merely compatible. The `override`
is accepted, but a call through the parent still runs the parent's method. The official compiler rejects
this program, so cjcj differs.

**[FIND] F4. Acyclic aliases can hang the compiler.** `TypeManager.cj:3854`. With
`type A2<T> = A1<A1<T>>`, `type A3<T> = A2<A2<T>>` and so on, alias `n` is `2^(n-1)` levels deep and nothing
limits it. Compile times in ms:

| Aliases | 5 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|
| cjcj | 360 | 451 | 934 | 4768 | over 20000 (killed) |
| official | 437 | 574 | 488 | 623 | 794 |

The official compiler also grows, needing 4.7 s for 13 aliases. The type only doubles per alias while cjcj
time grows about fivefold, so cjcj has an additional cost. A likely source, from reading only, is
`TypeManager.cj:1449`: `GetInstantiatedTy` calls `NeedsInstantiation` at every level, and each call may
rescan the rest of the type. The `depth >= 8` test at line 1439 only switches that scan to a visited set;
it is not an expansion limit. Commit `069e3bf86f` fixed the shared-pair form of this hang, not this one.

F1 to F3 restate F2, F1 and F3 of `../compiler_sema_generics_types/AUDIT.md`, which had not
reproduced them. F4 is new.

## Not a defect

In `A->B, A->C, B->A, C->B`, the DFS leaves `C` unmarked although it is on a cycle. Expansion still stops
at `A` or `B`, and the program is rejected (`repro/alias_cycle_partial_mark.cj`).

## Not modelled

Boxed subtyping (a coercion, not transitive), placeholders and `Unify`, `Quest`, ArkTS and common/specific
types, unions, `noCast` functions, parameter and return modes, `RefEnum`, and `const` or `static` matching.
