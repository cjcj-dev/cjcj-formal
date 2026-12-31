# Overload resolution and type inference audit

    python3 run_compiler_sema_overload_inference.py [--cjcj DIR]

Sources: cjcj `5c5686f4f7` in `/tmp/wt_cjcj_integrated`. The models are hand transcriptions; the run checks
the anchors and the solver results, and never calls the compiler.

## Findings

All three were reproduced with the programs in `repro/` on two cjcj builds (the integrated tree and the SDK
in `/root/verify_each_work/sdk`, which reports `0.0.9 (cjcj)`). The official C++ compiler has the same code
(`cangjie_compiler/src/Sema`, 1.2.0 sources), but no C++ binary was run.

**F1. `packages/sema/src/TypeCheckCall.cj:1742`: a valid call loses both candidates.**
When the left candidate is more specific, line 1737 drops the right one. The code then still tests
`IsInterfaceFuncWithSameSignature` and, if it holds, drops the left one too. An interface that inherits
`f(x: Int64)` and `f<T>(x: T)` from two parents hits this if the plain method's interface is declared first:
`j.f(1)` reports "no matching function declaration". Declaring the generic one first compiles.
Suggested fix: make the test at 1742 an `else` branch; the suite proves that this keeps the best candidate.
C++: `TypeCheckCall.cpp:843`. Programs: `iface_pair_plain_first.cj`, `iface_pair_generic_first.cj`.

**F2. `packages/sema/src/LocalTypeArgumentSynthesis.cj:1299`: the last of several incomparable solutions wins.**
`!IsSubtype(tyI, tyJ)` is also true for unrelated types, so the earlier solution is dropped and no ambiguity
is reported. With `C <: I<Int64> & I<String>` the inferred type follows the order of the interface list;
the swapped list is rejected in the test program. `FindSmallestTy` in `JoinAndMeet.cj` checks its result
against all types and does not have this problem.
C++: `LocalTypeArgumentSynthesis.cpp:909`. Programs: `infer_string_last.cj`, `infer_string_first.cj`.

**F3. `packages/sema/src/LocalTypeArgumentSynthesis.cj:1015`: a tuple element after a branching one fails.**
`UnifyTupleTy` calls `UnifyOne` in a loop. If one element leaves two solutions, the guard at line 651
(`cms.Size() != 1`) rejects the next element. `UnifyFuncTy` uses `UnifyAndTrim` and has no such limit.
`(I<T>, U)` is rejected where `(U, I<T>)` compiles.
C++: `LocalTypeArgumentSynthesis.cpp:497`, guard at 237. Programs: `tuple_branch_first.cj`, `tuple_branch_last.cj`.

Run them with `CANGJIE_HOME=<sdk> repro/run_repro.sh <cjc> <scratch-dir>`.

## What the proofs cover

- **Specificity** (`verify_overload.py`): two arguments, all four branches of `CompareFuncCandidates`, receiver
  and parameter modes. The strict relation is `C(l, r) && !C(r, l)`, so it is irreflexive and asymmetric by
  construction. The proofs with content are those on mutual preference, the mode tie-break, 3-cycles through
  parameter types, and the pair loop with four candidates.
- **Inference** (`verify_inference.py`): four type variables. Unification is modelled by its termination measure
  and by its bounds, not as a full algorithm.
- **Matching** (`verify_arity.py`): up to four parameters and four arguments, compared with a separate
  statement of the language rule.

## Assumptions and limits

- Subtyping is a partial order, Nothing is its bottom, and only Nothing lies below a numeric type.
- Unification terminates only if upper-bound chains are acyclic and the set of types it meets is finite.
- No proof excludes cycles that mix generic candidates, modes and parameter types.
- Transitivity also needs numeric types to share their supertypes. An interface extended by only some integer
  types breaks it. No program that shows a wrong result was found, so this is not a finding.
- The occurs check is proved on the model only. The programs tried to reach it (`fix({x => [x]})` and similar)
  were rejected earlier, because the lambda parameters needed annotations.
- Grouping of variadic candidates is not modelled. With `f(x: Int64, a: Array<Int64>)` and `f(a: Array<Int64>)`,
  `f(1, 2, 3)` reports "extra argument given" although an ambiguity error was expected from the source. The
  call is rejected either way; the cause of the message was not investigated.
- "The best candidate survives" covers the pair loop only, not the local-mode filter after it
  (`TypeCheckCall.cj:1750-1758`).
- The matching proofs cover candidates without variadic parameters and calls without a trailing closure.
- In the F1 model the same-signature test is assumed to hold for the pair, as it does in the test program.
- Coercion is covered for numeric literals only, operators for their exact arity only. Option wrapping and
  the built-in operator tables are not modelled.
