# Wave 37 source findings

Run `python3 findings.py` to replay W01–W17 using the unmodified sources. Each entry below gives a Z3 SAT witness and a proposed change. Paths are relative to `CJCJ_ROOT`. These checks are separate from all 307 proof pairs. They establish behavior at the named function boundary under the stated inputs. They do not establish that a normal CLI invocation can produce every input.

## Conditional compilation

**W01. Two expression trees can share a cache key.** In `packages/conditional_compilation/src/ConditionalCompilationCache.cj:6`, `AppendCacheField` appends the field verbatim followed by NUL. `AppendConditionExprCacheKey` concatenates the left and right encodings at `packages/conditional_compilation/src/ConditionalCompilationCache.cj:56` and appends the literal at `packages/conditional_compilation/src/ConditionalCompilationCache.cj:91`. `ConditionalCompilation.EvalCachedConditionExpr` returns a hit before validation at `packages/conditional_compilation/src/ConditionalCompilation.cj:155`.

Z3 SAT with user conditions `x="a"`, `y="d"`. Let `S` be a NUL followed by the fields `62,60,52,y,57,4,0` in decimal/text, each terminated by NUL. For `x == L || y == R`, use first `(L,R)=("a","b"+S+"c")`, then `("a"+S+"b","c")`. Both keys have the same 66 bytes. The cached result is true and the second fresh result is false. This assumes embedded NULs in AST string values. Prefix variable-length fields with byte lengths or disable caching when a field contains the separator.

**W17. Repeated conditions overwrite earlier results.** The three `ConditionalCompilation.EvalNodeCondition` overloads assign the latest result at `packages/conditional_compilation/src/ConditionalCompilation.cj:520`, `packages/conditional_compilation/src/ConditionalCompilation.cj:539` and `packages/conditional_compilation/src/ConditionalCompilation.cj:558`. Z3 SAT for two conditions visited in order `false,true` gives `kept=true`. This case requires repeated annotations reaching this pass. Reject duplicates here if invalid, or explicitly combine their results according to the language rule.

## Incremental compilation

**W02. Distinct files with the same path can reuse one walk.** `ASTCacheCalculator.Walk` starts one revision at `packages/incremental_compilation/src/ASTCacheCalculator.cj:391`. The serial fallback still calls `WalkFileWithMemo` at `packages/incremental_compilation/src/ASTCacheCalculator.cj:447`. It keys input and query by path at `packages/incremental_compilation/src/ASTCacheCalculator.cj:458` and returns the shared slot at `packages/incremental_compilation/src/ASTCacheCalculator.cj:469`. `RevisionQueryEngine.Evaluate` takes the same-revision fast path at `packages/incremental_compilation/src/RevisionTable.cj:179`. Z3 SAT for two files with the same empty path, revision 2 and successive fingerprints 11 and 22 gives the first memo, 11, again. Equal basenames with distinct paths do not trigger this witness. Bypass memoization for missing or repeated paths, or give each distinct file a stable unique identity.

**W03. Replacing a computation can retain its previous value.** `RevisionQueryEngine.Define` replaces only the callback at `packages/incremental_compilation/src/RevisionTable.cj:116`. `Evaluate` returns the previous value at `packages/incremental_compilation/src/RevisionTable.cj:198`. Z3 SAT for a dependency-free query that returned 7 at revision 1, then a replacement returning 8 at revision 2, gives 7. This requires changing the semantics associated with the same key. Include a definition version in the key or invalidate on an explicit definition change.

**W04. A caller can change a memo's dependency list after publication.** `RevisionQueryEngine.Publish` stores the supplied list at `packages/incremental_compilation/src/RevisionTable.cj:160` and `Dependencies` exposes it at `packages/incremental_compilation/src/RevisionTable.cj:133`. `CanReuse` iterates that list at `packages/incremental_compilation/src/RevisionTable.cj:144`. Z3 SAT for a memo verified at 1 with one dependency changed at 2 gives `edge_retained=false, reused=true` after the caller clears the shared list. Copy the list on publication and return a copy or immutable view.

**W05. Revalidation can reenter a published cycle before marking the query active.** `RevisionQueryEngine.Evaluate` checks the stack at `packages/incremental_compilation/src/RevisionTable.cj:168`, recursively evaluates saved reads at `packages/incremental_compilation/src/RevisionTable.cj:188` and pushes the key only at `packages/incremental_compilation/src/RevisionTable.cj:201`. Z3 SAT for `Publish("q",7,["q"])` in revision 1 and evaluation in revision 2 gives `active=false, reenter=true` at the same key and stamps. This is a one-step recurrence witness for an invalid published graph. Guard both validation and computation with the active stack and unwind it in a finally block.

## Frontend tool

**W06. Existing empty objects pass preflight.** `CheckCachedObjFile` tests existence at `packages/frontend_tool/src/IncrementalCompilerInstance.cj:416`. `IncrementalCompilerInstance.PerformIncrementalScopeAnalysis` relies on that result at `packages/frontend_tool/src/IncrementalCompilerInstance.cj:80`. Z3 SAT with one required object, `LTO=false, exists=true, bytes=0` and all other checks successful leaves `NO_CHANGE`. Require readable nonempty objects and roll back on failure, as `CopyCachedObjectToOutput` already checks at `packages/incremental_compilation/src/CGUObjectCache.cj:454`.

**W07. Existing empty LTO bitcode passes preflight.** `CheckCachedBitcodeInfoForLTO` at `packages/frontend_tool/src/IncrementalCompilerInstance.cj:428` and `IncrementalCompilerInstance.PerformIncrementalScopeAnalysis` at `packages/frontend_tool/src/IncrementalCompilerInstance.cj:84` yield Z3 SAT for one required file, `LTO=true, exists=true, bytes=0, no_change=true`. Check readability, length and bitcode validity before reuse. W06 and W07 concern the frontend decision, independent of whether a later backend rejects the file.

## Package ordering used by the frontend

**W08. A singleton self-import passes the component-size check.** `PackageManager.CollectDepsInFile` adds an internal edge at `packages/modules/src/PackageManager.cj:105`. `TarjanForSCC` updates the lowlink at `packages/modules/src/PackageManager.cj:133`. `ResolveDependence` accepts singleton components at `packages/modules/src/PackageManager.cj:62`. Z3 SAT for a resolved edge A → A gives index 1, lowlink 1, size 1 and success. If self-imports can reach this layer, reject the edge explicitly or check for a self-loop before accepting the component.

**W16. Duplicate package names can duplicate the last object in the output.** `PackageManager.CollectDeps` indexes by name at `packages/modules/src/PackageManager.cj:81`. `ResolveDependence` overwrites the name binding at `packages/modules/src/PackageManager.cj:57` and rewrites the list at `packages/modules/src/PackageManager.cj:65`. Z3 SAT for input objects 0 and 1 with the same name gives output `[1,1]`. Require unique input names or merge partial packages before sorting.

## Macro dispatch

**W09. A malformed overload pair can bind the wrong arity.** `GetValidFuncDecl` checks for equal arity at `packages/macro/src/MacroCallResolve.cj:148` and defaults to the second candidate at `packages/macro/src/MacroCallResolve.cj:153` and `packages/macro/src/MacroCallResolve.cj:155`. Z3 SAT for an attributed call with arities 1 and 3 selects 3 instead of the required 2. Validate both candidates and require exactly one with the requested arity. The ordinary pair of 1 and 2 is covered by the main suite.

**W10. Zero cache capacity has no insertion path.** `MacroExpansionCache.init` allocates the supplied capacity at `packages/macro/src/MacroExpansionCache.cj:99`. `Store` indexes the ring at `packages/macro/src/MacroExpansionCache.cj:138` and uses its length as a divisor at `packages/macro/src/MacroExpansionCache.cj:140`. Z3 SAT for an eligible fresh successful result with matching generations, capacity 0 and next slot 0 reaches an invalid index before the remainder operation. The production singleton uses 2048 at `packages/macro/src/MacroExpansionCache.cj:161`. Reject nonpositive capacities or treat zero as disabled.

**W15. A non-macro function can enter the candidate list.** In `GetValidFuncDecl` the rejection at `packages/macro/src/MacroCallResolve.cj:105` depends on parentheses. The addition at `packages/macro/src/MacroCallResolve.cj:116` checks the function cast. Z3 SAT for an ordinary function in a macro package, file and package present, `MACRO_FUNC=false, hasParenthesis=false` gives `added=true`. Skip such candidates after any optional diagnostic.

## Plugin SDK and frontend hooks

**W11. Span coordinates are narrowed without a range check.** `readSpan` at `packages/plugin/src/plugin/Wire.cj:71` and `packages/plugin/src/plugin/Wire.cj:72` casts four protocol numbers to Int32. Z3 SAT for `startLine=2147483648` gives `fits_int32=false`. Validate nonnegative Int32 bounds before conversion, as `PluginJson.coordinate` does at `packages/frontend/src/PluginDiagnostics.cj:35`.

**W12. Stable keys are narrowed without a range check.** `PluginRuntime.dispatch` at `packages/plugin/src/plugin/Runtime.cj:130` accepts a numeric stable key and casts to Int32. Z3 SAT for `stableKey=2147483648` gives `fits_int32=false`. Reject out-of-range keys at the SDK boundary. W11 and W12 use out-of-domain protocol numbers and establish failure of representability without assuming a particular runtime conversion behavior.

**W13. The response length can exceed its four-byte field.** `writeField` emits four low bytes at `packages/plugin/src/plugin/Runtime.cj:74` and writes the whole nonempty array at `packages/plugin/src/plugin/Runtime.cj:75`. Z3 SAT for length 4294967296 gives declared length 0. This is an arithmetic boundary case on platforms capable of representing that size. Enforce the response limit and UInt32 representability before writing any prefix.

**W14. AST and CHIR hooks differ after a diagnostic error.** `RunAstHook` reports diagnostics at `packages/frontend/src/PluginSymbols.cj:323` and permits a metadata edit at `packages/frontend/src/PluginSymbols.cj:329`. `CompilerPlugins.run` checks errors after invocation at `packages/frontend/src/CompilerPlugins.cj:183`. `RunIrHook` gates application at `packages/frontend/src/PluginIr.cj:16`. Z3 SAT for one reported error and one valid local metadata patch gives `metadata_write=true, ir_apply=false, halted=true`. The AST mutation happens before the host stops. If failed replies must have no effects, check the error count before processing AST patches too.

## Diagnostic budgeting

No additional discrepancy was established in the modeled `basic` diagnostic paths. `CompilerDiagnosticHandler.EmitDiagnose` at `packages/basic/src/DiagnosticEngine.cj:599` limits output. Frontend phase return values and error checks independently control further work.
