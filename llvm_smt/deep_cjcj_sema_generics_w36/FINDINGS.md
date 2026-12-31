# Wave 36 compiler findings

These six SAT results use unmodified production branches. Run `python3 counterexamples.py` to replay them. They are separate from the 360 mutated controls in `run.py`. Paths are relative to `CJCJ_ROOT`. Each finding identifies the scope of the failure. No end-to-end compilation of a Cangjie reproducer was performed.

## packages/sema/src

### S1. Direct self-bound disappears before cycle checking

`packages/sema/src/Assumption.cj:306` in `LookUpConstraintCollection` treats pointer identity as an existing constraint. At `packages/sema/src/Assumption.cj:363`, `PerformAssumptionForOneGenericConstraint` skips the insertion. Even a pre-existing self-edge is removed by `ExposeGenericUpperBounds` at `packages/sema/src/Assumption.cj:272`. In `CheckAssumption`, `packages/sema/src/PreCheck.cj:725-726`, exposure runs before the sanity check.

**Z3 SAT** for an initially empty collection and one explicit constraint `T <: T` gives `T=1, bound=1, stored=False, cycleDiagnostic=False`. The recursion test in `ValidRecursiveConstraintCheck` at `packages/sema/src/Assumption.cj:107` never sees this edge. The DFS proofs cover the graph supplied to the DFS. This loss occurs earlier. It establishes a gap in this diagnostic path, without establishing that every frontend accepts the declaration.

**Recommended fix.** Check explicit self-bounds at the constraint site before deduplication. Keep reflexive inference queries separate from syntactic recursion diagnostics. Exercise a single self-edge alongside two-variable cycles and legal class-like recursive bounds.

### S2. Extension member visibility depends on interface order

`packages/sema/src/TypeCheckAccess.cj:324-325` in `AccessIsExtendMemberImported` returns the accessibility of the first implementing interface. `AccessFindImplementInterface` recognizes a matching member at `packages/sema/src/TypeCheckAccess.cj:299-300`. The outer extension check at `packages/sema/src/TypeCheckAccess.cj:282` accepts any imported interface when the other requirements hold.

**Z3 SAT** for an exported foreign extension, exported member, accessible receiver and imported bounds gives `implementsA=True, implementsB=True, importedA=False, importedB=True, AB=False, BA=True`. One member implements the same signature in A and B. Reversing the inherited list changes the result. The witness assumes both matches reach the helper. It does not establish reachability of every such declaration through earlier conflict checks.

**Recommended fix.** Search all matching interfaces for an accessible implementation before rejecting the member. Apply the same rule to the parallel implementation in `packages/modules/src/ImportManager.cj:1077-1085` and test both orders.

### S3. Function conversions with mixed noCast flags fail transitivity

`packages/sema/src/TypeManager.cj:2150-2151` in `TypeManager.IsFuncSubtype` permits result boxing if either endpoint sets `noCast`. The argument path uses the same policy in `TypeManager.IsFuncParametersSubtype` at `packages/sema/src/TypeManager.cj:2164-2167`. The relevant Option injection is in `TypeManager.isStructOrEnumSubtype` at `packages/sema/src/TypeManager.cj:4208` and `4213-4216`.

**Z3 SAT** with equal modes, ABI and empty parameter lists gives `A_noCast=False, B_noCast=True, C_noCast=False, AB=True, BC=True, AC=False`. A returns Int64. B and C return Option<Int64>. The first comparison boxes Int64, the second has identical results, and the direct comparison disallows boxing.

**Scope and recommended fix.** This is a counterexample to a global order law. The temporary target constructed in `packages/sema/src/TypeCheckExpr/CallExpr.cj:294` by `TypeChecker.ChkCurryCallBase` uses this flag for contextual checking. No miscompiled program is established. Separate contextual conversion from the stable subtype order, or exclude contextual targets from consumers that infer transitive edges.

## packages/macro/src

### M1. An ordinary function can enter macro binding

In `GetValidFuncDecl`, `packages/macro/src/MacroCallResolve.cj:105-110` rejects an unmarked function only if the invocation has parentheses. At `packages/macro/src/MacroCallResolve.cj:115-116`, a successful function cast adds the declaration. The one-candidate path binds it at line 141.

**Z3 SAT** gives `macro=False, func=True, parens=False, macroPackage=True, arity=1, bind=True` for a plain invocation with one candidate, a body and a nonempty parameter list. The resolver receives an ordinary function from a macro package. Whether import lookup exposes that helper is an upstream condition.

**Recommended fix.** Skip non-macro declarations after the optional diagnostic. Require both the function kind and macro marker before candidate insertion. Test a helper with the same name and arity as an invocation without parentheses.

### M2. Missing macro function body is unwrapped before validation

`packages/macro/src/MacroCallResolve.cj:130` in `GetValidFuncDecl` reads `fds[0].funcBody.getOrThrow()` after testing only the candidate count. The two-candidate branch at lines 144–145 does the same for both candidates.

**Z3 SAT** gives `macro=True, candidates=1, body=False` with a function in a macro package. The first count condition succeeds and the next operand attempts to unwrap None. This is an unguarded malformed-AST path. The normal macro parser populates the body at `packages/parse/src/ParseDecl.cj:764-765`.

**Recommended fix.** Bind each optional body once, check the parameter list, and diagnose incomplete candidates before reading arity.

### M3. The two-candidate fallback can select the wrong arity

`packages/macro/src/MacroCallResolve.cj:148-155` in `GetValidFuncDecl` rejects equal arities and otherwise tests only the first candidate against the requested shape. The second is selected without checking its arity.

**Z3 SAT** gives `first=1, second=3, attributedArity=3` for an attributed call requiring two parameters. Both parameter lists exist. The candidate pair passes the inequality check, then selects the three-parameter definition. The parser diagnoses this malformed arity at `packages/parse/src/ParseDecl.cj:824-832`. This witness concerns erroneous or incomplete input reaching the resolver. The suite proves selection for valid complementary arities.

**Recommended fix.** Filter both candidates against the required arity first. Bind a unique valid match and diagnose zero or multiple matches.
