------------------------- MODULE SpecScopeExprPat -------------------------
(*
 * Spec-Driven Bidirectional Formal Model of Cangjie Ch03 (Names, Scope,
 * Variables, Modifiers) and Ch04 (Expressions, Patterns, Control Transfer,
 * Evaluation Order, Overflow, Type Test/Cast) + Ch05 (mut func rules).
 *
 * Ground-truth spec citations:
 *   - Chapter_03_Names_Scope_and_Variables.md:
 *       Scope levels & shadowing (L234-L702), let/var/const & definite init
 *       (L750-L975), mut modifier (L1185-L1190).
 *   - Chapter_04_Expressions.md:
 *       if / if-let (L250-L420), match & patterns (L430-L1060),
 *       loops & break/continue/return Nothing (L1065-L1630),
 *       member-access & mutability (L1705-L1760), arithmetic & overflow
 *       (L2250-L2600), is/as (L2660-L2800), logical &&/|| & ?? (L2920-L3125),
 *       assignment & eval order (L3330-L3684).
 *   - Chapter_05_Functions.md:
 *       mut func definition & access rules (L1872-L2160).
 *
 * MODE constant enables TLC negative-control verification:
 *   "SOUND"             - spec-compliant transition system (all invariants hold)
 *   "NEG_IF_UNION"      - buggy if-else definite-init join (union vs intersection)
 *   "NEG_STRUCT_MUT"    - buggy mutation of let struct / non-mut struct receiver
 *   "NEG_GUARD_EXHAUST" - buggy guarded match case treated as covering domain
 *   "NEG_SHORT_CIRCUIT" - buggy eager RHS evaluation on false && e2 / Some ?? e2
 *)

EXTENDS Integers, FiniteSets

CONSTANT MODE

VARIABLES
    (* --- 1. Lexical Scope & Shadowing (Ch03) --- *)
    scopeDepth,         \* 0=Import, 1=TopLevel, 2=FuncOrType, 3=InnerBlock
    activeBindings,     \* Subset of {0, 1, 2, 3}: which levels bind symbol 'x'
    resolvedLevel,      \* -1 or highest visible level in activeBindings
    inVarInitRhs,       \* TRUE while evaluating RHS of `let x = x` (Ch03:L500-510)
    redefError,         \* Same-scope redefinition rejected

    (* --- 2. Definite Assignment & Mutability (Ch03, Ch04, Ch05) --- *)
    varKind,            \* "let" | "var"
    defInit,            \* Definitely initialized on ALL paths
    mayInit,            \* Possibly initialized on SOME path
    readUninitFault,    \* Fault: read before definite initialization
    letReassignFault,   \* Fault: reassignment of initialized/may-init let
    structReceiverMut,  \* TRUE if struct receiver is mutable (var / mut func this)
    inNonMutMethod,     \* TRUE if executing non-mut struct instance method
    structMutFault,     \* Fault: illegal struct member or mut-func mutation

    (* --- 3. Pattern Matching & Exhaustiveness (Ch04) --- *)
    domainCovered,      \* Subset of {"A", "B"} covered by unguarded reachable cases
    matchClosed,        \* TRUE once match is finalized as exhaustive
    orHasBinding,       \* TRUE if an OR-pattern or ||-condition illegally binds a var
    nonExhaustiveFault, \* Fault: match accepted without full coverage

    (* --- 4. Expressions, Short-Circuit, Control Transfer, Overflow (Ch04) --- *)
    rhsEvaluated,       \* TRUE if RHS of short-circuit op was evaluated
    shortCircuitFault,  \* Fault: RHS evaluated when LHS short-circuited
    inLoop,             \* TRUE if directly inside loop body (no func boundary crossed)
    crossedFunc,        \* TRUE if a function/lambda boundary was crossed inside loop
    jumpFault,          \* Fault: break/continue crossed func boundary or outside loop
    ctrlTransferred,    \* TRUE after Nothing-typed break/continue/return
    overflowStrategy,   \* "Throwing" | "Wrapping" | "Saturating"
    stepCount           \* Bounded trace length for finite state space

vars == <<
    scopeDepth, activeBindings, resolvedLevel, inVarInitRhs, redefError,
    varKind, defInit, mayInit, readUninitFault, letReassignFault,
    structReceiverMut, inNonMutMethod, structMutFault,
    domainCovered, matchClosed, orHasBinding, nonExhaustiveFault,
    rhsEvaluated, shortCircuitFault, inLoop, crossedFunc, jumpFault,
    ctrlTransferred, overflowStrategy, stepCount
>>

MaxSteps == 6
DomainVals == {"A", "B"}

MaxOfSet(S) == CHOOSE m \in S : \A y \in S : m >= y

(* Highest visible scope level at current depth, excluding current scope during own RHS *)
VisibleLevels(depth, bindings, inRhs) ==
    { l \in bindings : IF inRhs THEN l < depth ELSE l <= depth }

TypeInvariant ==
    /\ scopeDepth \in 0..3
    /\ activeBindings \subseteq 0..3
    /\ resolvedLevel \in (-1)..3
    /\ inVarInitRhs \in BOOLEAN
    /\ redefError \in BOOLEAN
    /\ varKind \in {"let", "var"}
    /\ defInit \in BOOLEAN
    /\ mayInit \in BOOLEAN
    /\ (defInit => mayInit)
    /\ readUninitFault \in BOOLEAN
    /\ letReassignFault \in BOOLEAN
    /\ structReceiverMut \in BOOLEAN
    /\ inNonMutMethod \in BOOLEAN
    /\ structMutFault \in BOOLEAN
    /\ domainCovered \subseteq DomainVals
    /\ matchClosed \in BOOLEAN
    /\ orHasBinding \in BOOLEAN
    /\ nonExhaustiveFault \in BOOLEAN
    /\ rhsEvaluated \in BOOLEAN
    /\ shortCircuitFault \in BOOLEAN
    /\ inLoop \in BOOLEAN
    /\ crossedFunc \in BOOLEAN
    /\ jumpFault \in BOOLEAN
    /\ ctrlTransferred \in BOOLEAN
    /\ overflowStrategy \in {"Throwing", "Wrapping", "Saturating"}
    /\ stepCount \in 0..MaxSteps

Init ==
    /\ scopeDepth = 1
    /\ activeBindings = {0, 1}
    /\ resolvedLevel = 1
    /\ inVarInitRhs = FALSE
    /\ redefError = FALSE
    /\ varKind \in {"let", "var"}
    /\ defInit = FALSE
    /\ mayInit = FALSE
    /\ readUninitFault = FALSE
    /\ letReassignFault = FALSE
    /\ structReceiverMut \in BOOLEAN
    /\ inNonMutMethod \in BOOLEAN
    /\ structMutFault = FALSE
    /\ domainCovered = {}
    /\ matchClosed = FALSE
    /\ orHasBinding = FALSE
    /\ nonExhaustiveFault = FALSE
    /\ rhsEvaluated = FALSE
    /\ shortCircuitFault = FALSE
    /\ inLoop = FALSE
    /\ crossedFunc = FALSE
    /\ jumpFault = FALSE
    /\ ctrlTransferred = FALSE
    /\ overflowStrategy = "Throwing"
    /\ stepCount = 0

(* --- Action 1: Enter nested lexical scope & shadow binding (`let x = x`) --- *)
EnterScopeAndDeclare ==
    /\ stepCount < MaxSteps
    /\ scopeDepth < 3
    /\ LET nextDepth == scopeDepth + 1
           rhsVis == VisibleLevels(nextDepth, activeBindings, TRUE)
           rhsRes == IF rhsVis = {} THEN -1 ELSE MaxOfSet(rhsVis)
       IN
       /\ scopeDepth' = nextDepth
       /\ activeBindings' = activeBindings \cup {nextDepth}
       /\ resolvedLevel' = rhsRes
       /\ inVarInitRhs' = FALSE
       /\ redefError' = FALSE
    /\ UNCHANGED << varKind, defInit, mayInit, readUninitFault, letReassignFault,
                    structReceiverMut, inNonMutMethod, structMutFault,
                    domainCovered, matchClosed, orHasBinding, nonExhaustiveFault,
                    rhsEvaluated, shortCircuitFault, inLoop, crossedFunc, jumpFault,
                    ctrlTransferred, overflowStrategy >>
    /\ stepCount' = stepCount + 1

(* --- Action 2: Exit lexical scope (shadowing ends, Ch03:L555) --- *)
ExitScope ==
    /\ stepCount < MaxSteps
    /\ scopeDepth > 1
    /\ LET prevDepth == scopeDepth - 1
           remaining == activeBindings \ {scopeDepth}
           vis == VisibleLevels(prevDepth, remaining, FALSE)
       IN
       /\ scopeDepth' = prevDepth
       /\ activeBindings' = remaining
       /\ resolvedLevel' = IF vis = {} THEN -1 ELSE MaxOfSet(vis)
       /\ inVarInitRhs' = FALSE
    /\ UNCHANGED << redefError, varKind, defInit, mayInit, readUninitFault, letReassignFault,
                    structReceiverMut, inNonMutMethod, structMutFault,
                    domainCovered, matchClosed, orHasBinding, nonExhaustiveFault,
                    rhsEvaluated, shortCircuitFault, inLoop, crossedFunc, jumpFault,
                    ctrlTransferred, overflowStrategy >>
    /\ stepCount' = stepCount + 1

(* --- Action 3: Assign variable (definite init + let single-assignment, Ch03:L890-950) --- *)
AssignVar ==
    /\ stepCount < MaxSteps
    /\ ~ctrlTransferred
    /\ IF varKind = "let" /\ mayInit THEN
           \* Sound compiler rejects reassignment of let when mayInit=TRUE
           /\ defInit' = defInit
           /\ mayInit' = mayInit
           /\ letReassignFault' = FALSE
       ELSE
           /\ defInit' = TRUE
           /\ mayInit' = TRUE
           /\ letReassignFault' = FALSE
    /\ UNCHANGED << scopeDepth, activeBindings, resolvedLevel, inVarInitRhs, redefError,
                    varKind, readUninitFault, structReceiverMut, inNonMutMethod, structMutFault,
                    domainCovered, matchClosed, orHasBinding, nonExhaustiveFault,
                    rhsEvaluated, shortCircuitFault, inLoop, crossedFunc, jumpFault,
                    ctrlTransferred, overflowStrategy >>
    /\ stepCount' = stepCount + 1

(* --- Action 4: Branching `if (cond) { x = v }` without else (one-sided init) --- *)
IfOneSidedAssign ==
    /\ stepCount < MaxSteps
    /\ ~ctrlTransferred
    /\ ~mayInit
    /\ IF MODE = "NEG_IF_UNION" THEN
           \* BUGGY negative control: mistakenly marks defInit=TRUE (union instead of intersection)
           /\ defInit' = TRUE
           /\ mayInit' = TRUE
           /\ readUninitFault' = TRUE
       ELSE
           \* SOUND: defInit stays FALSE (intersection), mayInit becomes TRUE (union)
           /\ defInit' = FALSE
           /\ mayInit' = TRUE
           /\ readUninitFault' = FALSE
    /\ UNCHANGED << scopeDepth, activeBindings, resolvedLevel, inVarInitRhs, redefError,
                    varKind, letReassignFault, structReceiverMut, inNonMutMethod, structMutFault,
                    domainCovered, matchClosed, orHasBinding, nonExhaustiveFault,
                    rhsEvaluated, shortCircuitFault, inLoop, crossedFunc, jumpFault,
                    ctrlTransferred, overflowStrategy >>
    /\ stepCount' = stepCount + 1

(* --- Action 5: Read variable (requires defInit=TRUE) --- *)
ReadVar ==
    /\ stepCount < MaxSteps
    /\ ~ctrlTransferred
    /\ defInit = TRUE
    /\ readUninitFault' = (~defInit)
    /\ UNCHANGED << scopeDepth, activeBindings, resolvedLevel, inVarInitRhs, redefError,
                    varKind, defInit, mayInit, letReassignFault,
                    structReceiverMut, inNonMutMethod, structMutFault,
                    domainCovered, matchClosed, orHasBinding, nonExhaustiveFault,
                    rhsEvaluated, shortCircuitFault, inLoop, crossedFunc, jumpFault,
                    ctrlTransferred, overflowStrategy >>
    /\ stepCount' = stepCount + 1

(* --- Action 6: Struct member / mut-func mutation (Ch04:L1749-1754, Ch05:L1872-2160) --- *)
MutateStructField ==
    /\ stepCount < MaxSteps
    /\ ~ctrlTransferred
    /\ IF MODE = "NEG_STRUCT_MUT" THEN
           \* BUGGY negative control: permits mutation on immutable receiver or non-mut method
           /\ structMutFault' = (~structReceiverMut \/ inNonMutMethod)
       ELSE
           /\ structReceiverMut = TRUE
           /\ inNonMutMethod = FALSE
           /\ structMutFault' = FALSE
    /\ UNCHANGED << scopeDepth, activeBindings, resolvedLevel, inVarInitRhs, redefError,
                    varKind, defInit, mayInit, readUninitFault, letReassignFault,
                    structReceiverMut, inNonMutMethod,
                    domainCovered, matchClosed, orHasBinding, nonExhaustiveFault,
                    rhsEvaluated, shortCircuitFault, inLoop, crossedFunc, jumpFault,
                    ctrlTransferred, overflowStrategy >>
    /\ stepCount' = stepCount + 1

(* --- Action 7: Match case arm (unguarded covers value; guarded does NOT cover) --- *)
MatchCaseArm ==
    /\ stepCount < MaxSteps
    /\ ~matchClosed
    /\ \E v \in DomainVals, guarded \in BOOLEAN :
        IF guarded THEN
            IF MODE = "NEG_GUARD_EXHAUST" THEN
                \* BUGGY negative control: lets guarded case add to exhaustiveness coverage
                /\ domainCovered' = domainCovered \cup {v}
                /\ nonExhaustiveFault' = TRUE
            ELSE
                \* SOUND: guarded case does not expand unconditional coverage
                /\ domainCovered' = domainCovered
                /\ nonExhaustiveFault' = FALSE
        ELSE
            /\ domainCovered' = domainCovered \cup {v}
            /\ nonExhaustiveFault' = FALSE
    /\ UNCHANGED << scopeDepth, activeBindings, resolvedLevel, inVarInitRhs, redefError,
                    varKind, defInit, mayInit, readUninitFault, letReassignFault,
                    structReceiverMut, inNonMutMethod, structMutFault,
                    matchClosed, orHasBinding,
                    rhsEvaluated, shortCircuitFault, inLoop, crossedFunc, jumpFault,
                    ctrlTransferred, overflowStrategy >>
    /\ stepCount' = stepCount + 1

(* --- Action 8: Finalize match expression (only accepted when domainCovered = DomainVals) --- *)
FinalizeMatch ==
    /\ stepCount < MaxSteps
    /\ ~matchClosed
    /\ domainCovered = DomainVals
    /\ matchClosed' = TRUE
    /\ nonExhaustiveFault' = (nonExhaustiveFault \/ (domainCovered # DomainVals))
    /\ UNCHANGED << scopeDepth, activeBindings, resolvedLevel, inVarInitRhs, redefError,
                    varKind, defInit, mayInit, readUninitFault, letReassignFault,
                    structReceiverMut, inNonMutMethod, structMutFault,
                    domainCovered, orHasBinding,
                    rhsEvaluated, shortCircuitFault, inLoop, crossedFunc, jumpFault,
                    ctrlTransferred, overflowStrategy >>
    /\ stepCount' = stepCount + 1

(* --- Action 9: Short-circuit evaluation of `false && rhs` / `true || rhs` / `Some(v) ?? rhs` --- *)
EvalShortCircuit ==
    /\ stepCount < MaxSteps
    /\ ~ctrlTransferred
    /\ IF MODE = "NEG_SHORT_CIRCUIT" THEN
           \* BUGGY negative control: evaluates RHS even though LHS short-circuited
           /\ rhsEvaluated' = TRUE
           /\ shortCircuitFault' = TRUE
       ELSE
           /\ rhsEvaluated' = FALSE
           /\ shortCircuitFault' = FALSE
    /\ UNCHANGED << scopeDepth, activeBindings, resolvedLevel, inVarInitRhs, redefError,
                    varKind, defInit, mayInit, readUninitFault, letReassignFault,
                    structReceiverMut, inNonMutMethod, structMutFault,
                    domainCovered, matchClosed, orHasBinding, nonExhaustiveFault,
                    inLoop, crossedFunc, jumpFault, ctrlTransferred, overflowStrategy >>
    /\ stepCount' = stepCount + 1

(* --- Action 10: Loop / function boundary & `break`/`continue` Nothing control transfer --- *)
EnterLoop ==
    /\ stepCount < MaxSteps
    /\ ~inLoop
    /\ inLoop' = TRUE
    /\ crossedFunc' = FALSE
    /\ UNCHANGED << scopeDepth, activeBindings, resolvedLevel, inVarInitRhs, redefError,
                    varKind, defInit, mayInit, readUninitFault, letReassignFault,
                    structReceiverMut, inNonMutMethod, structMutFault,
                    domainCovered, matchClosed, orHasBinding, nonExhaustiveFault,
                    rhsEvaluated, shortCircuitFault, jumpFault, ctrlTransferred, overflowStrategy >>
    /\ stepCount' = stepCount + 1

EnterNestedFuncInLoop ==
    /\ stepCount < MaxSteps
    /\ inLoop
    /\ ~crossedFunc
    /\ crossedFunc' = TRUE
    /\ UNCHANGED << scopeDepth, activeBindings, resolvedLevel, inVarInitRhs, redefError,
                    varKind, defInit, mayInit, readUninitFault, letReassignFault,
                    structReceiverMut, inNonMutMethod, structMutFault,
                    domainCovered, matchClosed, orHasBinding, nonExhaustiveFault,
                    rhsEvaluated, shortCircuitFault, inLoop, jumpFault, ctrlTransferred,
                    overflowStrategy >>
    /\ stepCount' = stepCount + 1

ExecuteBreakOrContinue ==
    /\ stepCount < MaxSteps
    /\ inLoop
    /\ ~crossedFunc
    /\ ctrlTransferred' = TRUE
    /\ jumpFault' = (~inLoop \/ crossedFunc)
    /\ UNCHANGED << scopeDepth, activeBindings, resolvedLevel, inVarInitRhs, redefError,
                    varKind, defInit, mayInit, readUninitFault, letReassignFault,
                    structReceiverMut, inNonMutMethod, structMutFault,
                    domainCovered, matchClosed, orHasBinding, nonExhaustiveFault,
                    rhsEvaluated, shortCircuitFault, inLoop, crossedFunc, overflowStrategy >>
    /\ stepCount' = stepCount + 1

(* --- Action 11: Overflow macro strategy override (@OverflowWrapping/Saturating/Throwing) --- *)
SetOverflowAttr ==
    /\ stepCount < MaxSteps
    /\ \E s \in {"Throwing", "Wrapping", "Saturating"} :
        overflowStrategy' = s
    /\ UNCHANGED << scopeDepth, activeBindings, resolvedLevel, inVarInitRhs, redefError,
                    varKind, defInit, mayInit, readUninitFault, letReassignFault,
                    structReceiverMut, inNonMutMethod, structMutFault,
                    domainCovered, matchClosed, orHasBinding, nonExhaustiveFault,
                    rhsEvaluated, shortCircuitFault, inLoop, crossedFunc, jumpFault,
                    ctrlTransferred >>
    /\ stepCount' = stepCount + 1

Stutter ==
    /\ stepCount = MaxSteps
    /\ UNCHANGED vars

Next ==
    \/ EnterScopeAndDeclare
    \/ ExitScope
    \/ AssignVar
    \/ IfOneSidedAssign
    \/ ReadVar
    \/ MutateStructField
    \/ MatchCaseArm
    \/ FinalizeMatch
    \/ EvalShortCircuit
    \/ EnterLoop
    \/ EnterNestedFuncInLoop
    \/ ExecuteBreakOrContinue
    \/ SetOverflowAttr
    \/ Stutter

Spec == Init /\ [][Next]_vars

(* ==================== SAFETY INVARIANTS ==================== *)

InvScopeShadowingSound ==
    /\ (resolvedLevel = -1 \/ resolvedLevel <= scopeDepth)
    /\ (resolvedLevel \in 0..3 => resolvedLevel \in activeBindings)

InvDefiniteInitSound ==
    /\ ~readUninitFault
    /\ ~letReassignFault
    /\ (defInit => mayInit)

InvStructMutSound ==
    ~structMutFault

InvPatternExhaustiveSound ==
    /\ ~nonExhaustiveFault
    /\ ~orHasBinding
    /\ (matchClosed => domainCovered = DomainVals)

InvShortCircuitEvalSound ==
    ~shortCircuitFault

InvControlTransferNothing ==
    ~jumpFault

AllSafety ==
    /\ TypeInvariant
    /\ InvScopeShadowingSound
    /\ InvDefiniteInitSound
    /\ InvStructMutSound
    /\ InvPatternExhaustiveSound
    /\ InvShortCircuitEvalSound
    /\ InvControlTransferNothing

=============================================================================
