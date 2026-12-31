------------------------- MODULE SpecFuncsOverload -------------------------
(*
 * Spec-Driven Bidirectional (Soundness + Completeness) TLA+ Model for:
 *   - Cangjie Official Spec Chapter 05: Functions (Parameters, Named/Default,
 *     Trailing Lambdas, Variadic Parameters, Closures & var-Capture Escape)
 *   - Cangjie Official Spec Chapter 10: Overloading (Candidate Set, Scope-Level
 *     Precedence, Best-Match Specificity Partial Order, Ambiguity)
 *   - Cangjie Official Spec Chapter 09: Generic Function Overloading
 *
 * Models the normative semantics as a finite-state verification machine and
 * asserts BOTH Soundness (no illegal program/call/escape accepted) and
 * Completeness (every spec-valid program/call/escape accepted).
 *)
EXTENDS Integers, Sequences, FiniteSets, TLC

CONSTANTS
    (* Fault-injection toggles for negative controls; all FALSE in normative config *)
    BugSinglePassCapture,
    BugStopNowCapture,
    BugTrailingLambdaFP,
    BugDropAmbigVariadic

(* ========================================================================= *)
(* 1. Type Subtyping & Overload Specificity Relation (Ch10 §Best-Match Rule) *)
(* ========================================================================= *)
(*
 * Type universe:
 *   Sub <: Base <: Any
 *   C <: I1 <: Any,  C <: I2 <: Any   (diamond: I1 and I2 are incomparable)
 *   GenT = unconstrained generic type parameter <T>
 *   GenTBase = bounded generic type parameter <T> where T <: Base
 *)
Types == {"Sub", "Base", "Any", "I1", "I2", "C", "GenT", "GenTBase"}

(* Subtype(a, b): concrete/bounded subtype relation a <: b *)
Subtype(a, b) ==
    \/ a = b
    \/ b = "Any"
    \/ (a = "Sub" /\ b = "Base")
    \/ (a = "C" /\ b \in {"I1", "I2"})
    \/ (a = "GenTBase" /\ b = "Base")

(*
 * CanPassParam(fromTy, toTy):
 * Normative Ch10 §Best-Match Rule (lines 629-650):
 * Can a parameter of type `fromTy` be passed as an argument to a candidate
 * expecting `toTy`?
 *   - If toTy = GenT (unconstrained generic), any type can instantiate T.
 *   - If toTy = GenTBase (T <: Base), any subtype of Base instantiates T.
 *   - Otherwise standard subtype check Subtype(fromTy, toTy).
 *)
CanPassParam(fromTy, toTy) ==
    IF toTy = "GenT" THEN TRUE
    ELSE IF toTy = "GenTBase" THEN Subtype(fromTy, "Base")
    ELSE Subtype(fromTy, toTy)

(* BetterType(a, b): a is strictly more specific than b *)
BetterType(a, b) == CanPassParam(a, b) /\ ~CanPassParam(b, a)

(*
 * Candidate records: [id, scope, variadic, p1, p2, matches]
 * Evaluated across 6 representative normative call scenarios:
 *   1: ScopePrecedence   - inner scope (2, Base) beats outer scope (1, Sub)
 *   2: SpecificityUnique - same scope (1): (Sub, Base) beats (Base, Base)
 *   3: DiamondAmbiguous  - same scope (1): (I1, Any) vs (I2, Any) for C -> AMBIGUOUS
 *   4: GenericVsConcrete - same scope (1): (Base, Any) beats (GenT, Any)
 *   5: VariadicFallback  - non-variadic (Base, Any) beats variadic (Sub, Any)
 *   6: VariadicAmbiguous - two ambiguous variadic matches at arity-group 0 vs 1 at arity-group 1
 *)
Scenarios == 1..6

CandSet(s) ==
    CASE s = 1 -> {
            [id |-> 1, scope |-> 2, variadic |-> FALSE, arityGrp |-> 0, p1 |-> "Base", p2 |-> "Any"],
            [id |-> 2, scope |-> 1, variadic |-> FALSE, arityGrp |-> 0, p1 |-> "Sub",  p2 |-> "Any"]
        }
      [] s = 2 -> {
            [id |-> 1, scope |-> 1, variadic |-> FALSE, arityGrp |-> 0, p1 |-> "Sub",  p2 |-> "Base"],
            [id |-> 2, scope |-> 1, variadic |-> FALSE, arityGrp |-> 0, p1 |-> "Base", p2 |-> "Base"],
            [id |-> 3, scope |-> 1, variadic |-> FALSE, arityGrp |-> 0, p1 |-> "Any",  p2 |-> "Any"]
        }
      [] s = 3 -> {
            [id |-> 1, scope |-> 1, variadic |-> FALSE, arityGrp |-> 0, p1 |-> "I1",   p2 |-> "Any"],
            [id |-> 2, scope |-> 1, variadic |-> FALSE, arityGrp |-> 0, p1 |-> "I2",   p2 |-> "Any"]
        }
      [] s = 4 -> {
            [id |-> 1, scope |-> 1, variadic |-> FALSE, arityGrp |-> 0, p1 |-> "GenT", p2 |-> "Any"],
            [id |-> 2, scope |-> 1, variadic |-> FALSE, arityGrp |-> 0, p1 |-> "Base", p2 |-> "Any"]
        }
      [] s = 5 -> {
            [id |-> 1, scope |-> 1, variadic |-> FALSE, arityGrp |-> 0, p1 |-> "Base", p2 |-> "Any"],
            [id |-> 2, scope |-> 2, variadic |-> TRUE,  arityGrp |-> 0, p1 |-> "Sub",  p2 |-> "Any"]
        }
      [] s = 6 -> {
            [id |-> 1, scope |-> 1, variadic |-> TRUE,  arityGrp |-> 0, p1 |-> "I1",   p2 |-> "Any"],
            [id |-> 2, scope |-> 1, variadic |-> TRUE,  arityGrp |-> 0, p1 |-> "I2",   p2 |-> "Any"],
            [id |-> 3, scope |-> 1, variadic |-> TRUE,  arityGrp |-> 1, p1 |-> "Any",  p2 |-> "Any"]
        }

(* Compare two candidates on 2 parameters (Ch10 §Best-Match Rule) *)
CanPassCand(c1, c2) == CanPassParam(c1.p1, c2.p1) /\ CanPassParam(c1.p2, c2.p2)
BetterCand(c1, c2)  == CanPassCand(c1, c2) /\ ~CanPassCand(c2, c1)

(* Normative Spec Oracle for overload resolution on candidate set C *)
NonVarCands(C) == {c \in C : ~c.variadic}
TierNonVar(C)  == IF NonVarCands(C) # {} THEN NonVarCands(C) ELSE C
MaxScope(C)    == CHOOSE m \in {c.scope : c \in C} : \A c \in C : c.scope <= m
TopTier(C)     == {c \in TierNonVar(C) : c.scope = MaxScope(TierNonVar(C))}

IsUniqueBest(w, T) == w \in T /\ \A other \in T : other.id # w.id => BetterCand(w, other)

SpecOverloadOutcome(s) ==
    LET T == TopTier(CandSet(s)) IN
    IF T = {} THEN "NO_MATCH"
    ELSE IF \E w \in T : IsUniqueBest(w, T)
         THEN "UNIQUE"
         ELSE "AMBIGUOUS"

SpecOverloadWinner(s) ==
    LET T == TopTier(CandSet(s)) IN
    IF \E w \in T : IsUniqueBest(w, T)
    THEN (CHOOSE w \in T : IsUniqueBest(w, T)).id
    ELSE 0

(* Modelled resolution (with optional BugDropAmbigVariadic fault injection) *)
MaximalIn(T) == {c \in T : ~\E other \in T : BetterCand(other, c)}

ModelOverloadOutcome(s) ==
    LET C == CandSet(s) IN
    IF NonVarCands(C) # {} THEN
        LET T == TopTier(C)
            M == MaximalIn(T)
        IN IF Cardinality(M) = 1 THEN "UNIQUE" ELSE "AMBIGUOUS"
    ELSE IF BugDropAmbigVariadic THEN
        (* Mirrors cjcj TypeCheckCall.cj:543-563: groups by arityGrp, drops groups with size != 1 *)
        LET grp0 == {c \in C : c.arityGrp = 0}
            grp1 == {c \in C : c.arityGrp = 1}
            m0   == MaximalIn(grp0)
            m1   == MaximalIn(grp1)
            res  == (IF Cardinality(m0) = 1 THEN m0 ELSE {}) \union
                    (IF Cardinality(m1) = 1 THEN m1 ELSE {})
        IN IF Cardinality(res) = 1 THEN "UNIQUE"
           ELSE IF res = {} THEN "NO_MATCH"
           ELSE "AMBIGUOUS"
    ELSE
        LET T == TopTier(C)
            M == MaximalIn(T)
        IN IF Cardinality(M) = 1 THEN "UNIQUE" ELSE "AMBIGUOUS"

ModelOverloadWinner(s) ==
    LET C == CandSet(s) IN
    IF NonVarCands(C) # {} THEN
        LET M == MaximalIn(TopTier(C)) IN
        IF Cardinality(M) = 1 THEN (CHOOSE c \in M : TRUE).id ELSE 0
    ELSE IF BugDropAmbigVariadic THEN
        LET grp0 == {c \in C : c.arityGrp = 0}
            grp1 == {c \in C : c.arityGrp = 1}
            m0   == MaximalIn(grp0)
            m1   == MaximalIn(grp1)
            res  == (IF Cardinality(m0) = 1 THEN m0 ELSE {}) \union
                    (IF Cardinality(m1) = 1 THEN m1 ELSE {})
        IN IF Cardinality(res) = 1 THEN (CHOOSE c \in res : TRUE).id ELSE 0
    ELSE
        LET M == MaximalIn(TopTier(C)) IN
        IF Cardinality(M) = 1 THEN (CHOOSE c \in M : TRUE).id ELSE 0

(* ========================================================================= *)
(* 2. Closure Capture & Escape Model (Ch05 §Closures & §Trailing Lambdas)    *)
(* ========================================================================= *)
(*
 * Program topology:
 *   root() {
 *     var xOuter = 2
 *     let yLet = 10
 *     func gOuter() { xOuter }                // directly captures xOuter (var)
 *     func f1() { f2() }                      // declared BEFORE f2! Calls f2 -> gOuter
 *     func f2() { gOuter() }                  // declared AFTER f1! Calls gOuter
 *     func gLet() { yLet }                    // captures only let -> first-class OK!
 *     func mid() {
 *       var xLocal = 1
 *       func gLocal() { xLocal }              // directly captures xLocal (var)
 *       func fb() { gLocal(); gOuter() }      // calls gLocal FIRST, then gOuter!
 *       fb()
 *     }
 *     func gTrail(cb) { xOuter; cb() }        // captures xOuter, called via gTrail { => () }
 *   }
 *)
Funcs == {"gOuter", "f1", "f2", "gLet", "gLocal", "fb", "mid", "gTrail"}
Vars  == {"xOuter", "xLocal"}   (* mutable `var`s; `let` does not restrict escape *)

(* Local mutable vars declared inside each function *)
LocalVars(f) == IF f = "mid" THEN {"xLocal"} ELSE {}

(* Direct mutable var captures *)
DirectCap(f) ==
    CASE f = "gOuter" -> {"xOuter"}
      [] f = "gLocal" -> {"xLocal"}
      [] f = "gTrail" -> {"xOuter"}
      [] OTHER        -> {}

(* Ordered list of callees inside each function body *)
Callees(f) ==
    CASE f = "f1"  -> <<"f2">>
      [] f = "f2"  -> <<"gOuter">>
      [] f = "fb"  -> <<"gLocal", "gOuter">>
      [] f = "mid" -> <<"fb">>
      [] OTHER     -> <<>>

(* Normative Spec Fixpoint of Transitive var-Capture (Ch05 §Closures lines 1506-1617) *)
SpecCap(f) ==
    CASE f = "gOuter" -> {"xOuter"}
      [] f = "f2"     -> {"xOuter"}
      [] f = "f1"     -> {"xOuter"}
      [] f = "gLet"   -> {}
      [] f = "gLocal" -> {"xLocal"}
      [] f = "fb"     -> {"xLocal", "xOuter"}
      [] f = "mid"    -> {"xOuter"}    (* xLocal is local to mid, xOuter escapes! *)
      [] f = "gTrail" -> {"xOuter"}

(* AST post-order in which SetFuncBodyCaptureKind visits functions *)
PostOrder == <<"gOuter", "f1", "f2", "gLet", "gLocal", "fb", "mid", "gTrail">>

(* Usage modes checked by CheckLegalUseOfClosure *)
UseModes == {"FIRST_CLASS_RETURN", "DIRECT_CALL", "TRAILING_LAMBDA_NO_PAREN"}

(* Spec legality of using function f in mode m *)
SpecUseLegal(f, m) ==
    IF m = "FIRST_CLASS_RETURN" THEN SpecCap(f) = {}
    ELSE TRUE   (* Both DIRECT_CALL and TRAILING_LAMBDA_NO_PAREN are calls, NOT escapes! *)

(* ========================================================================= *)
(* 3. Function Parameter Ordering Model (Ch05 §Parameters lines 142-286)     *)
(* ========================================================================= *)
(* Parameter kinds: POS (positional), NAMED (named no default), DEF (named with default) *)
ParamLists == {
    <<"POS", "POS">>,
    <<"POS", "NAMED", "DEF">>,
    <<"POS", "DEF", "NAMED">>,
    <<"NAMED", "POS">>,        (* illegal: positional after named *)
    <<"POS", "BAD_POS_DEF">>   (* illegal: default without `!` *)
}

SpecParamListValid(pl) ==
    /\ \A i \in 1..Len(pl) : pl[i] # "BAD_POS_DEF"
    /\ \A i, j \in 1..Len(pl) : (i < j /\ pl[i] \in {"NAMED", "DEF"}) => pl[j] \in {"NAMED", "DEF"}

(* ========================================================================= *)
(* 4. State Machine Variables & Transitions                                  *)
(* ========================================================================= *)
VARIABLES
    phase,         (* "INIT" | "CLOSURE_PROP" | "CHECK_USES" | "CHECK_OVERLOAD" | "CHECK_PARAMS" | "DONE" *)
    capMap,        (* [Funcs -> SUBSET Vars] computed capture map *)
    passIdx,       (* index into PostOrder *)
    changed,       (* fixpoint convergence flag *)
    useChecked,    (* set of <<f, m, allowed>> checked closure uses *)
    ovChecked,     (* set of <<s, outcome, winner>> checked overload scenarios *)
    paramChecked   (* set of <<pl, accepted>> checked parameter lists *)

vars == <<phase, capMap, passIdx, changed, useChecked, ovChecked, paramChecked>>

TypeOK ==
    /\ phase \in {"INIT", "CLOSURE_PROP", "CHECK_USES", "CHECK_OVERLOAD", "CHECK_PARAMS", "DONE"}
    /\ capMap \in [Funcs -> SUBSET Vars]
    /\ passIdx \in 1..(Len(PostOrder) + 1)
    /\ changed \in BOOLEAN

Init ==
    /\ phase = "INIT"
    /\ capMap = [f \in Funcs |-> DirectCap(f)]
    /\ passIdx = 1
    /\ changed = FALSE
    /\ useChecked = {}
    /\ ovChecked = {}
    /\ paramChecked = {}

StartClosureProp ==
    /\ phase = "INIT"
    /\ phase' = "CLOSURE_PROP"
    /\ UNCHANGED <<capMap, passIdx, changed, useChecked, ovChecked, paramChecked>>

(* Propagate transitive var captures for PostOrder[passIdx] *)
PropagateOneFunc ==
    /\ phase = "CLOSURE_PROP"
    /\ passIdx <= Len(PostOrder)
    /\ LET f == PostOrder[passIdx]
           cs == Callees(f)
           (* If BugStopNowCapture is TRUE, stop after the first callee that adds any var *)
           added ==
               IF Len(cs) = 0 THEN {}
               ELSE IF Len(cs) = 1 THEN capMap[cs[1]] \ LocalVars(f)
               ELSE LET firstAdd == capMap[cs[1]] \ LocalVars(f)
                        secondAdd == capMap[cs[2]] \ LocalVars(f)
                    IN IF BugStopNowCapture /\ (capMap[f] \union firstAdd) # {}
                       THEN firstAdd
                       ELSE firstAdd \union secondAdd
           newSet == capMap[f] \union added
       IN /\ capMap' = [capMap EXCEPT ![f] = newSet]
          /\ changed' = (changed \/ (newSet # capMap[f]))
          /\ passIdx' = passIdx + 1
          /\ UNCHANGED <<phase, useChecked, ovChecked, paramChecked>>

FinishClosurePass ==
    /\ phase = "CLOSURE_PROP"
    /\ passIdx > Len(PostOrder)
    /\ IF (~BugSinglePassCapture) /\ changed THEN
           /\ passIdx' = 1
           /\ changed' = FALSE
           /\ UNCHANGED <<phase, capMap, useChecked, ovChecked, paramChecked>>
       ELSE
           /\ phase' = "CHECK_USES"
           /\ UNCHANGED <<capMap, passIdx, changed, useChecked, ovChecked, paramChecked>>

(* Check all closure uses across Funcs x UseModes *)
CheckClosureUses ==
    /\ phase = "CHECK_USES"
    /\ useChecked' = {
           <<f, m,
             IF m = "FIRST_CLASS_RETURN" THEN (capMap[f] = {})
             ELSE IF m = "TRAILING_LAMBDA_NO_PAREN" /\ BugTrailingLambdaFP THEN (capMap[f] = {})
             ELSE TRUE
           >> : f \in Funcs, m \in UseModes
       }
    /\ phase' = "CHECK_OVERLOAD"
    /\ UNCHANGED <<capMap, passIdx, changed, ovChecked, paramChecked>>

(* Check all 6 overload resolution scenarios *)
CheckOverloads ==
    /\ phase = "CHECK_OVERLOAD"
    /\ ovChecked' = { <<s, ModelOverloadOutcome(s), ModelOverloadWinner(s)>> : s \in Scenarios }
    /\ phase' = "CHECK_PARAMS"
    /\ UNCHANGED <<capMap, passIdx, changed, useChecked, paramChecked>>

(* Check all parameter list orderings *)
CheckParams ==
    /\ phase = "CHECK_PARAMS"
    /\ paramChecked' = { <<pl, SpecParamListValid(pl)>> : pl \in ParamLists }
    /\ phase' = "DONE"
    /\ UNCHANGED <<capMap, passIdx, changed, useChecked, ovChecked>>

StutterDone ==
    /\ phase = "DONE"
    /\ UNCHANGED vars

Next ==
    \/ StartClosureProp
    \/ PropagateOneFunc
    \/ FinishClosurePass
    \/ CheckClosureUses
    \/ CheckOverloads
    \/ CheckParams
    \/ StutterDone

Spec == Init /\ [][Next]_vars

(* ========================================================================= *)
(* 5. Bidirectional Safety Invariants (Soundness + Completeness)             *)
(* ========================================================================= *)

(* Soundness: No function capturing a mutable var (directly or transitively) may escape *)
InvClosureSoundness ==
    \A rec \in useChecked :
        (rec[3] = TRUE) => SpecUseLegal(rec[1], rec[2])

(* Completeness: Every spec-legal closure use (let-only escape, direct call, trailing lambda) is allowed *)
InvClosureCompleteness ==
    \A rec \in useChecked :
        SpecUseLegal(rec[1], rec[2]) => (rec[3] = TRUE)

(* Soundness: Overload resolution never picks a wrong/ambiguous winner *)
InvOverloadSoundness ==
    \A rec \in ovChecked :
        (rec[2] = "UNIQUE") =>
            (SpecOverloadOutcome(rec[1]) = "UNIQUE" /\ rec[3] = SpecOverloadWinner(rec[1]))

(* Completeness: Whenever a unique spec best match exists, overload resolution finds it *)
InvOverloadCompleteness ==
    \A rec \in ovChecked :
        (SpecOverloadOutcome(rec[1]) = "UNIQUE") =>
            (rec[2] = "UNIQUE" /\ rec[3] = SpecOverloadWinner(rec[1]))

(* Ambiguity soundness: Diamond/incomparable highest-tier candidates yield AMBIGUOUS *)
InvOverloadAmbiguity ==
    \A rec \in ovChecked :
        (SpecOverloadOutcome(rec[1]) = "AMBIGUOUS") => (rec[2] = "AMBIGUOUS")

(* Parameter ordering soundness & completeness *)
InvParamOrdering ==
    \A rec \in paramChecked : rec[2] = SpecParamListValid(rec[1])

=============================================================================
