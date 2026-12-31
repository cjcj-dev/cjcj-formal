--------------------------- MODULE SpecTypesGenerics ---------------------------
(*****************************************************************************)
(* SPEC-DRIVEN Bidirectional (Soundness + Completeness) TLA+ Formal Model    *)
(* Ground Truth: Cangjie Language Specification                              *)
(*   - Chapter 02: Types (Chapter_02_Types.md)                               *)
(*     * Nothing bottom (L560-573), Tuple (L859-910), Function (L1126-1185)  *)
(*     * Enum recursion (L1350-1380), Option invariance & wrapping (L1616-   *)
(*       1660), Struct value-recursion rule 6 (L2274-2353)                   *)
(*     * Type Aliases (L2989-3222), Type Equality (L3231-3260),              *)
(*       Subtypes (L3261-3304), LUB/Join (L3306-3335), GLB/Meet (L3337-3366) *)
(*   - Chapter 09: Generics (Chapter_09_Generics.md)                         *)
(*     * Type params & where-clause upper bounds (L9-137)                    *)
(*     * Type variance: Generic invariance (L168-189), Function contra/co-   *)
(*       variance (L190-196), Tuple covariance (L198-204), Variance          *)
(*       Restrictions (L206-238)                                             *)
(*     * Implicit upper-bound propagation (L240-298)                         *)
(*     * Generic constraint well-formedness & use checking including         *)
(*       interface static-member completeness (L376-548)                     *)
(*     * Generic instantiation depth / infinite instantiation (L549-573)     *)
(*   - Chapter 06: Any top interface (Chapter_06_Classes_and_Interfaces.md   *)
(*       L2528-2566)                                                         *)
(*                                                                           *)
(* Bidirectional verification:                                               *)
(*   - Soundness invariants: no spec-invalid judgment is accepted            *)
(*   - Completeness invariants: no spec-valid judgment is rejected           *)
(*   - 6 parameterized Bug* constants serve as exact negative controls       *)
(*     (including models of real cjcj compiler findings).                    *)
(*****************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS
    BugCovariantGeneric,     \* Allows Box<Sub> <: Box<A> (violates Ch09:168)
    BugAbstractStaticBypass, \* Allows incomplete abstract class for T<:I_static (FIND-UNSOUND-1)
    BugVarianceBoxingLeak,   \* Allows non-class Int64<:Any in func/override variance (FIND-UNSOUND-2)
    BugAllowOptionSubtype,   \* Allows Int64 <: Option<Int64> in generic constraints (FIND-UNSOUND-3)
    BugUnionPolarityInvert,  \* UnionTy(Int64,String) visible Join returns Nothing (FIND-UNSOUND-4)
    BugMeetNoNothing,        \* BatchMeet returns Invalid instead of Nothing/unique GLB (FIND-FP-1)
    BugCyclicAliasAccept     \* Accepts cyclic type alias definition (violates Ch02:3090)

VARIABLES
    phase,
    lastOp,
    qArg1,
    qArg2,
    lastDecision,
    lastResult,
    subSoundViol,
    subCompViol,
    varSoundViol,
    varCompViol,
    jmSoundViol,
    jmCompViol,
    genSoundViol,
    genCompViol,
    cycSoundViol,
    cycCompViol

vars == <<phase, lastOp, qArg1, qArg2, lastDecision, lastResult,
          subSoundViol, subCompViol, varSoundViol, varCompViol,
          jmSoundViol, jmCompViol, genSoundViol, genCompViol,
          cycSoundViol, cycCompViol>>

-----------------------------------------------------------------------------
(* Type Universe *)
-----------------------------------------------------------------------------
CoreTypes == {
    "Nothing", "Int64", "String", "StructS",
    "Object", "ClassA", "ClassB", "ClassSub",
    "Iface1", "Iface2", "Any", "AliasA",
    "Box_Sub", "Box_A", "Opt_Int",
    "Tup_Sub_A", "Tup_A_Obj",
    "Fn_Obj_Sub", "Fn_A_A", "Fn_Sub_Obj",
    "Fn_Int_Int", "Fn_Str_Int", "Fn_Nothing_Int",
    "Fn_A_Int", "Fn_A_Any"
}

(* Compact subsets to keep full exhaustive pair/triple exploration fast *)
SubQueryTypes == {
    "Nothing", "Int64", "StructS", "Object", "ClassA", "ClassB",
    "ClassSub", "Iface1", "Iface2", "Any", "AliasA",
    "Box_Sub", "Box_A", "Opt_Int"
}

TransTypes == {
    "Nothing", "StructS", "ClassSub", "ClassA", "AliasA",
    "Object", "Iface1", "Any"
}

VarQueryTypes == {
    "Box_Sub", "Box_A", "Opt_Int", "Int64",
    "Tup_Sub_A", "Tup_A_Obj",
    "Fn_Obj_Sub", "Fn_A_A", "Fn_Sub_Obj",
    "Fn_Int_Int", "Fn_Str_Int", "Fn_Nothing_Int",
    "Fn_A_Int", "Fn_A_Any"
}

JMQueryTypes == {
    "Nothing", "Int64", "String", "StructS",
    "Object", "ClassA", "ClassB", "ClassSub",
    "Iface1", "Iface2", "Any", "AliasA",
    "Box_Sub", "Box_A",
    "Fn_Int_Int", "Fn_Str_Int", "Fn_Nothing_Int",
    "Tup_Sub_A", "Tup_A_Obj"
}

GenericCases == {
    "MultiBoundOk",          \* ClassSub <: ClassA & Iface1 (valid)
    "MultiBoundMissing",     \* ClassA <: ClassA & Iface1 (invalid)
    "ImplicitBoundOk",       \* T <: Ord<T> => T <: Eq<T> satisfied by ClassSub (valid)
    "ImplicitBoundMissing",  \* T <: Ord<T> violated when Eq<T> missing (invalid)
    "FBoundOk",              \* T <: Comparable<T> satisfied by ClassSub (valid)
    "ClassChainSameOk",      \* T <: Object & ClassA (same chain, valid)
    "ClassChainDisjointBad", \* T <: ClassA & ClassB (disjoint classes, invalid)
    "StaticConcreteOk",      \* Concrete class implementing IfaceStatic (valid)
    "StaticIfaceBad",        \* Interface with unimplemented static func (invalid)
    "StaticAbstractBad",     \* Abstract class missing static func impl (invalid, Ch09:530)
    "StaticNothingBad",      \* Nothing cannot instantiate static-member constraint (invalid)
    "OptionBoxConstraintBad" \* Int64 must NOT satisfy T <: Option<Int64> (invalid, Ch02:1640)
}

CycleAliasCases == {
    "AliasAcyclicOk",        \* type AliasChain = AliasA (= ClassA) (valid)
    "AliasDirectCycleBad",   \* type T = (Int64) -> T (invalid, Ch02:3090)
    "AliasGenericCycleBad",  \* type V = GenericClass<Int64, V> (invalid, Ch02:3095)
    "AliasMutualCycleBad",   \* type A = B; type B = A (invalid, Ch02:3102)
    "AliasConstraintPropOk", \* Generic alias propagates target's where-bounds (valid, Ch02:3065)
    "AliasVisTooWideBad",    \* public type A = internal B (invalid, Ch02:3125)
    "StructDirectCycleBad",  \* struct R1 { let x: R1 } (invalid, Ch02:2274)
    "StructMutualCycleBad",  \* struct R3 { x: R4 }; struct R4 { x: R3 } (invalid, Ch02:2337)
    "StructViaArrayOk",      \* struct R2 { let x: Array<R2> } (valid, Ch02:2333)
    "StructViaEnumOk",       \* struct R5 { let x: E1 }; enum E1 { A(R5) } (valid, Ch02:2347)
    "EnumRecursiveOk",       \* enum E { Leaf | Node(E, E) } (valid, Ch02:1350)
    "GenericDirectCycleBad", \* func f<T, U>() where T <: U, U <: T (invalid)
    "InfiniteInstBad"        \* class A<T> { func f(x: A<(A<T>, A<T>)>) } (invalid, Ch09:549)
}

-----------------------------------------------------------------------------
(* Ground-Truth Specification Semantics (Ch02 & Ch09) *)
-----------------------------------------------------------------------------

(* Canonical representative up to type alias equivalence: AliasA == ClassA *)
Canon(t) == IF t = "AliasA" THEN "ClassA" ELSE t

(* Class-like predicate for Variance Restrictions (Ch09:206-238):
   class implementing interface or interface inheriting interface permits variance;
   non-class (struct/enum/primitive) implementing interface does NOT. *)
IsClassLike(t) ==
    Canon(t) \in {"Object", "ClassA", "ClassB", "ClassSub", "Iface1", "Iface2", "Any"}

(* Spec Subtyping Preorder <: (Ch02:3261-3304, Ch02:560, Ch06:2528, Ch09:168-238) *)
SpecSub(a, b) ==
    LET ca == Canon(a)
        cb == Canon(b)
    IN
    \/ ca = cb                                   \* Reflexivity + Alias equivalence
    \/ ca = "Nothing"                            \* Nothing is bottom (Ch02:562, 3273)
    \/ cb = "Any"                                \* Any is top (Ch06:2530)
    \* Nominal class/interface/struct inheritance & implementation
    \/ (ca = "ClassSub" /\ cb \in {"ClassA", "Object", "Iface1", "Iface2"})
    \/ (ca = "ClassA"   /\ cb = "Object")
    \/ (ca = "ClassB"   /\ cb \in {"Object", "Iface1", "Iface2"})
    \/ (ca = "StructS"  /\ cb = "Iface1")
    \* Tuple covariance (Ch02:3277, Ch09:198)
    \/ (ca = "Tup_Sub_A" /\ cb = "Tup_A_Obj")
    \* Function variance: contravariant param, covariant return (Ch02:3281, Ch09:190)
    \* Note: Fn_A_Int </: Fn_A_Any because Int64 </:v Any (Ch09:206-238)
    \/ (ca = "Fn_Obj_Sub" /\ cb \in {"Fn_A_A", "Fn_Sub_Obj"})
    \/ (ca = "Fn_A_A"     /\ cb = "Fn_Sub_Obj")
    \/ (ca \in {"Fn_Int_Int", "Fn_Str_Int"} /\ cb = "Fn_Nothing_Int")

(* Variance-restricted subtype relation <:v (Ch09:206-238):
   Non-class implementing interface (incl. Any) cannot be used for co/contravariance *)
SpecVarSub(a, b) ==
    LET ca == Canon(a)
        cb == Canon(b)
    IN
    IF ca = cb \/ ca = "Nothing" THEN TRUE
    ELSE IF cb \in {"Iface1", "Iface2", "Any"} /\ ~IsClassLike(ca) THEN FALSE
    ELSE SpecSub(ca, cb)

(* Canonical type domain (deduplicated modulo alias equivalence) for LUB/GLB *)
CanonCoreTypes == { Canon(t) : t \in CoreTypes }

CommonSupers(a, b) ==
    { u \in CanonCoreTypes : SpecSub(a, u) /\ SpecSub(b, u) }

CommonSubs(a, b) ==
    { l \in CanonCoreTypes : SpecSub(l, a) /\ SpecSub(l, b) }

(* Spec LUB / Least Common Supertype (Ch02:3306-3335):
   Unique least element among all common supertypes, or "NoUniqueBound". *)
SpecLUB(a, b) ==
    LET cs == CommonSupers(a, b)
        leasts == { u \in cs : \A w \in cs : SpecSub(u, w) }
    IN IF Cardinality(leasts) = 1 THEN CHOOSE u \in leasts : TRUE
       ELSE "NoUniqueBound"

(* Spec GLB / Greatest Common Subtype (Ch02:3337-3366):
   Unique greatest element among all common subtypes, or "NoUniqueBound". *)
SpecGLB(a, b) ==
    LET cs == CommonSubs(a, b)
        greatests == { l \in cs : \A w \in cs : SpecSub(w, l) }
    IN IF Cardinality(greatests) = 1 THEN CHOOSE l \in greatests : TRUE
       ELSE "NoUniqueBound"

(* Spec ground truth for generic constraint & instantiation cases *)
SpecGenericValid(c) ==
    c \in {"MultiBoundOk", "ImplicitBoundOk", "FBoundOk",
           "ClassChainSameOk", "StaticConcreteOk"}

(* Spec ground truth for cycle & type-alias cases *)
SpecCycleAliasValid(c) ==
    c \in {"AliasAcyclicOk", "AliasConstraintPropOk",
           "StructViaArrayOk", "StructViaEnumOk", "EnumRecursiveOk"}

-----------------------------------------------------------------------------
(* Implementation Model Under Test (normative when all Bug* = FALSE) *)
-----------------------------------------------------------------------------

ImplSub(a, b) ==
    LET ca == Canon(a)
        cb == Canon(b)
    IN
    IF BugCovariantGeneric /\ ca = "Box_Sub" /\ cb = "Box_A" THEN TRUE
    ELSE IF BugVarianceBoxingLeak /\ ca = "Fn_A_Int" /\ cb = "Fn_A_Any" THEN TRUE
    ELSE SpecSub(ca, cb)

ImplVarSub(a, b) ==
    LET ca == Canon(a)
        cb == Canon(b)
    IN
    IF BugVarianceBoxingLeak /\ ca = "Fn_A_Int" /\ cb = "Fn_A_Any" THEN TRUE
    ELSE IF BugCovariantGeneric /\ ca = "Box_Sub" /\ cb = "Box_A" THEN TRUE
    ELSE SpecSub(ca, cb)

ImplJoin(a, b) ==
    LET ca == Canon(a)
        cb == Canon(b)
    IN
    IF BugUnionPolarityInvert /\ ((ca = "Int64" /\ cb = "String") \/ (ca = "String" /\ cb = "Int64"))
    THEN "Nothing"
    ELSE IF BugMeetNoNothing /\ ((ca = "Fn_Int_Int" /\ cb = "Fn_Str_Int") \/ (ca = "Fn_Str_Int" /\ cb = "Fn_Int_Int"))
    THEN "Invalid"
    ELSE SpecLUB(ca, cb)

ImplMeet(a, b) ==
    LET ca == Canon(a)
        cb == Canon(b)
    IN
    IF BugMeetNoNothing /\ ~SpecSub(ca, cb) /\ ~SpecSub(cb, ca)
    THEN "Invalid"
    ELSE SpecGLB(ca, cb)

ImplGenericValid(c) ==
    IF BugAbstractStaticBypass /\ c = "StaticAbstractBad" THEN TRUE
    ELSE IF BugAllowOptionSubtype /\ c = "OptionBoxConstraintBad" THEN TRUE
    ELSE SpecGenericValid(c)

ImplCycleAliasValid(c) ==
    IF BugCyclicAliasAccept /\ c \in {"AliasDirectCycleBad", "AliasGenericCycleBad", "AliasMutualCycleBad"}
    THEN TRUE
    ELSE SpecCycleAliasValid(c)

-----------------------------------------------------------------------------
(* State Machine Transitions *)
-----------------------------------------------------------------------------

Init ==
    /\ phase = "INIT"
    /\ lastOp = "None"
    /\ qArg1 = "None"
    /\ qArg2 = "None"
    /\ lastDecision = "None"
    /\ lastResult = "None"
    /\ subSoundViol = FALSE
    /\ subCompViol = FALSE
    /\ varSoundViol = FALSE
    /\ varCompViol = FALSE
    /\ jmSoundViol = FALSE
    /\ jmCompViol = FALSE
    /\ genSoundViol = FALSE
    /\ genCompViol = FALSE
    /\ cycSoundViol = FALSE
    /\ cycCompViol = FALSE

(* Phase 1: Subtyping Preorder (reflexivity, antisymmetry/alias, Nothing/Any/Object) *)
DoCheckSubtype ==
    /\ phase = "INIT"
    /\ \E t1 \in SubQueryTypes, t2 \in SubQueryTypes :
        LET impl == ImplSub(t1, t2)
            spec == SpecSub(t1, t2)
        IN
        /\ phase' = "SUBTYPE_DONE"
        /\ lastOp' = "Subtype"
        /\ qArg1' = t1
        /\ qArg2' = t2
        /\ lastDecision' = IF impl THEN "Accept" ELSE "Reject"
        /\ lastResult' = "None"
        /\ subSoundViol' = (subSoundViol \/ (impl /\ ~spec))
        /\ subCompViol'  = (subCompViol  \/ (~impl /\ spec))
        /\ UNCHANGED <<varSoundViol, varCompViol, jmSoundViol, jmCompViol,
                       genSoundViol, genCompViol, cycSoundViol, cycCompViol>>

AdvanceToTrans ==
    /\ phase = "SUBTYPE_DONE"
    /\ phase' = "READY_TRANS"
    /\ lastOp' = "None"
    /\ qArg1' = "None"
    /\ qArg2' = "None"
    /\ lastDecision' = "None"
    /\ lastResult' = "None"
    /\ UNCHANGED <<subSoundViol, subCompViol, varSoundViol, varCompViol,
                   jmSoundViol, jmCompViol, genSoundViol, genCompViol,
                   cycSoundViol, cycCompViol>>

DoCheckTransitivity ==
    /\ phase = "READY_TRANS"
    /\ \E t1 \in TransTypes, t2 \in TransTypes, t3 \in TransTypes :
        LET p12 == ImplSub(t1, t2)
            p23 == ImplSub(t2, t3)
            p13 == ImplSub(t1, t3)
            reflViol == ~ImplSub(t1, t1)
            transViol == (p12 /\ p23 /\ ~p13)
        IN
        /\ phase' = "TRANS_DONE"
        /\ lastOp' = "Transitivity"
        /\ qArg1' = t1
        /\ qArg2' = t3
        /\ lastDecision' = IF p13 THEN "Accept" ELSE "Reject"
        /\ lastResult' = t2
        /\ subSoundViol' = (subSoundViol \/ (p13 /\ ~SpecSub(t1, t3)))
        /\ subCompViol'  = (subCompViol \/ reflViol \/ transViol)
        /\ UNCHANGED <<varSoundViol, varCompViol, jmSoundViol, jmCompViol,
                       genSoundViol, genCompViol, cycSoundViol, cycCompViol>>

AdvanceToVariance ==
    /\ phase = "TRANS_DONE"
    /\ phase' = "READY_VARIANCE"
    /\ lastOp' = "None"
    /\ qArg1' = "None"
    /\ qArg2' = "None"
    /\ lastDecision' = "None"
    /\ lastResult' = "None"
    /\ UNCHANGED <<subSoundViol, subCompViol, varSoundViol, varCompViol,
                   jmSoundViol, jmCompViol, genSoundViol, genCompViol,
                   cycSoundViol, cycCompViol>>

(* Phase 2: Variance (Generic invariance, Function contra/co, Tuple co, Variance Restrictions) *)
DoCheckVariance ==
    /\ phase = "READY_VARIANCE"
    /\ \E t1 \in VarQueryTypes, t2 \in VarQueryTypes :
        LET impl == ImplVarSub(t1, t2)
            spec == SpecSub(t1, t2)
        IN
        /\ phase' = "VARIANCE_DONE"
        /\ lastOp' = "Variance"
        /\ qArg1' = t1
        /\ qArg2' = t2
        /\ lastDecision' = IF impl THEN "Accept" ELSE "Reject"
        /\ lastResult' = "None"
        /\ varSoundViol' = (varSoundViol \/ (impl /\ ~spec))
        /\ varCompViol'  = (varCompViol  \/ (~impl /\ spec))
        /\ UNCHANGED <<subSoundViol, subCompViol, jmSoundViol, jmCompViol,
                       genSoundViol, genCompViol, cycSoundViol, cycCompViol>>

AdvanceToJoinMeet ==
    /\ phase = "VARIANCE_DONE"
    /\ phase' = "READY_JOIN_MEET"
    /\ lastOp' = "None"
    /\ qArg1' = "None"
    /\ qArg2' = "None"
    /\ lastDecision' = "None"
    /\ lastResult' = "None"
    /\ UNCHANGED <<subSoundViol, subCompViol, varSoundViol, varCompViol,
                   jmSoundViol, jmCompViol, genSoundViol, genCompViol,
                   cycSoundViol, cycCompViol>>

(* Phase 3: Join (LUB) and Meet (GLB) *)
DoCheckJoin ==
    /\ phase = "READY_JOIN_MEET"
    /\ \E t1 \in JMQueryTypes, t2 \in JMQueryTypes :
        LET impl == ImplJoin(t1, t2)
            spec == SpecLUB(t1, t2)
            isConcrete == impl \in CanonCoreTypes
            soundBad == IF isConcrete THEN (impl # spec) ELSE FALSE
            compBad  == (spec \in CanonCoreTypes) /\ (impl # spec)
        IN
        /\ phase' = "JOIN_MEET_DONE"
        /\ lastOp' = "Join"
        /\ qArg1' = t1
        /\ qArg2' = t2
        /\ lastDecision' = IF isConcrete THEN "Accept" ELSE "Reject"
        /\ lastResult' = impl
        /\ jmSoundViol' = (jmSoundViol \/ soundBad)
        /\ jmCompViol'  = (jmCompViol  \/ compBad)
        /\ UNCHANGED <<subSoundViol, subCompViol, varSoundViol, varCompViol,
                       genSoundViol, genCompViol, cycSoundViol, cycCompViol>>

DoCheckMeet ==
    /\ phase = "READY_JOIN_MEET"
    /\ \E t1 \in JMQueryTypes, t2 \in JMQueryTypes :
        LET impl == ImplMeet(t1, t2)
            spec == SpecGLB(t1, t2)
            isConcrete == impl \in CanonCoreTypes
            soundBad == IF isConcrete THEN (impl # spec) ELSE FALSE
            compBad  == (spec \in CanonCoreTypes) /\ (impl # spec)
        IN
        /\ phase' = "JOIN_MEET_DONE"
        /\ lastOp' = "Meet"
        /\ qArg1' = t1
        /\ qArg2' = t2
        /\ lastDecision' = IF isConcrete THEN "Accept" ELSE "Reject"
        /\ lastResult' = impl
        /\ jmSoundViol' = (jmSoundViol \/ soundBad)
        /\ jmCompViol'  = (jmCompViol  \/ compBad)
        /\ UNCHANGED <<subSoundViol, subCompViol, varSoundViol, varCompViol,
                       genSoundViol, genCompViol, cycSoundViol, cycCompViol>>

AdvanceToGeneric ==
    /\ phase = "JOIN_MEET_DONE"
    /\ phase' = "READY_GENERIC"
    /\ lastOp' = "None"
    /\ qArg1' = "None"
    /\ qArg2' = "None"
    /\ lastDecision' = "None"
    /\ lastResult' = "None"
    /\ UNCHANGED <<subSoundViol, subCompViol, varSoundViol, varCompViol,
                   jmSoundViol, jmCompViol, genSoundViol, genCompViol,
                   cycSoundViol, cycCompViol>>

(* Phase 4: Generic where-clause constraints, F-bound, implicit upper bounds, static-member completeness *)
DoCheckGeneric ==
    /\ phase = "READY_GENERIC"
    /\ \E c \in GenericCases :
        LET impl == ImplGenericValid(c)
            spec == SpecGenericValid(c)
        IN
        /\ phase' = "GENERIC_DONE"
        /\ lastOp' = "GenericInst"
        /\ qArg1' = c
        /\ qArg2' = "None"
        /\ lastDecision' = IF impl THEN "Accept" ELSE "Reject"
        /\ lastResult' = "None"
        /\ genSoundViol' = (genSoundViol \/ (impl /\ ~spec))
        /\ genCompViol'  = (genCompViol  \/ (~impl /\ spec))
        /\ UNCHANGED <<subSoundViol, subCompViol, varSoundViol, varCompViol,
                       jmSoundViol, jmCompViol, cycSoundViol, cycCompViol>>

AdvanceToCycleAlias ==
    /\ phase = "GENERIC_DONE"
    /\ phase' = "READY_CYCLE_ALIAS"
    /\ lastOp' = "None"
    /\ qArg1' = "None"
    /\ qArg2' = "None"
    /\ lastDecision' = "None"
    /\ lastResult' = "None"
    /\ UNCHANGED <<subSoundViol, subCompViol, varSoundViol, varCompViol,
                   jmSoundViol, jmCompViol, genSoundViol, genCompViol,
                   cycSoundViol, cycCompViol>>

(* Phase 5: Cycle rules (alias cycles, struct value cycles, enum recursion, infinite instantiation) *)
DoCheckCycleAlias ==
    /\ phase = "READY_CYCLE_ALIAS"
    /\ \E c \in CycleAliasCases :
        LET impl == ImplCycleAliasValid(c)
            spec == SpecCycleAliasValid(c)
        IN
        /\ phase' = "DONE"
        /\ lastOp' = "CycleCheck"
        /\ qArg1' = c
        /\ qArg2' = "None"
        /\ lastDecision' = IF impl THEN "Accept" ELSE "Reject"
        /\ lastResult' = "None"
        /\ cycSoundViol' = (cycSoundViol \/ (impl /\ ~spec))
        /\ cycCompViol'  = (cycCompViol  \/ (~impl /\ spec))
        /\ UNCHANGED <<subSoundViol, subCompViol, varSoundViol, varCompViol,
                       jmSoundViol, jmCompViol, genSoundViol, genCompViol>>

StutterDone ==
    /\ phase = "DONE"
    /\ UNCHANGED vars

Next ==
    \/ DoCheckSubtype
    \/ AdvanceToTrans
    \/ DoCheckTransitivity
    \/ AdvanceToVariance
    \/ DoCheckVariance
    \/ AdvanceToJoinMeet
    \/ DoCheckJoin
    \/ DoCheckMeet
    \/ AdvanceToGeneric
    \/ DoCheckGeneric
    \/ AdvanceToCycleAlias
    \/ DoCheckCycleAlias
    \/ StutterDone

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
(* Bidirectional Safety Invariants *)
-----------------------------------------------------------------------------
TypeInvariant ==
    /\ phase \in {"INIT", "SUBTYPE_DONE", "READY_TRANS", "TRANS_DONE",
                  "READY_VARIANCE", "VARIANCE_DONE", "READY_JOIN_MEET",
                  "JOIN_MEET_DONE", "READY_GENERIC", "GENERIC_DONE",
                  "READY_CYCLE_ALIAS", "DONE"}
    /\ lastDecision \in {"None", "Accept", "Reject"}
    /\ subSoundViol \in BOOLEAN /\ subCompViol \in BOOLEAN
    /\ varSoundViol \in BOOLEAN /\ varCompViol \in BOOLEAN
    /\ jmSoundViol  \in BOOLEAN /\ jmCompViol  \in BOOLEAN
    /\ genSoundViol \in BOOLEAN /\ genCompViol \in BOOLEAN
    /\ cycSoundViol \in BOOLEAN /\ cycCompViol \in BOOLEAN

InvSubtypeSoundness            == ~subSoundViol
InvSubtypeCompleteness         == ~subCompViol
InvVarianceSoundness           == ~varSoundViol
InvVarianceCompleteness        == ~varCompViol
InvJoinMeetSoundness           == ~jmSoundViol
InvJoinMeetCompleteness        == ~jmCompViol
InvGenericConstraintSoundness  == ~genSoundViol
InvGenericConstraintCompleteness == ~genCompViol
InvCycleAndAliasSoundness      == ~cycSoundViol
InvCycleAndAliasCompleteness   == ~cycCompViol

=============================================================================
