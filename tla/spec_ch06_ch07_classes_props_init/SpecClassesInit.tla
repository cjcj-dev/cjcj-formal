---- MODULE SpecClassesInit ----
\* Formal TLA+ Specification of Cangjie Official Spec:
\*   - Chapter 06: Classes and Interfaces (modifiers, sealed, abstract, open,
\*     constructors, primary vs init delegation, definite initialization,
\*     this-escape & inheritable-ctor restrictions, finalizer ~init())
\*   - Chapter 07: Properties (mut vs non-mut, immutable-type prohibition)
\*
\* Ground truth:
\*   repos/cangjie-spec/docs/Chapter_06_Classes.md
\*   repos/cangjie-spec/docs/Chapter_07_Properties.md

EXTENDS Naturals

CONSTANTS
    \* Negative-control mutation flags (all FALSE in the sound spec):
    MUTATE_ALLOW_OPEN_CTOR_ESCAPE,      \* Drop inheritable-class ctor this-escape/call guard
    MUTATE_SKIP_DELEGATING_DEF_INIT,    \* Drop definite-init check (models FIND-04)
    MUTATE_ALLOW_FINALIZER_INST_CALL    \* Drop finalizer instance-call guard (models FIND-02)

VARIABLES
    classKind,              \* "final", "open", "abstract", "sealed"
    samePkg,                \* BOOLEAN: subtype/usage in same package as sealed class
    hasFinalizer,           \* BOOLEAN: class declares ~init()
    ctorKind,               \* "primary", "init_super", "init_this", "init_implicit"
    superHasNoArg,          \* BOOLEAN: direct superclass has accessible 0-arg ctor
    propMut,                \* BOOLEAN: declares mut prop (vs non-mut prop)
    ownerImmutable,         \* BOOLEAN: owner type is immutable (enum/String/Range/primitive/tuple/func)
    phase,                  \* "START", "DECL_OK", "DELEGATED", "BODY", "READY", "FINALIZING", "DEAD", "REJECTED"
    superInitDone,          \* BOOLEAN: superclass constructor has completed
    f1Init,                 \* BOOLEAN: instance var field f1 initialized
    f2Init,                 \* BOOLEAN: instance let field f2 initialized
    f2AssignCount,          \* 0..2: assignment count to immutable let field f2
    thisEscaped,            \* BOOLEAN: standalone `this` or this-capturing lambda escaped in ctor
    calledOverridable,      \* BOOLEAN: instance method/prop called in ctor
    usedUninitField,        \* BOOLEAN: read uninitialized field
    illegalDelegation,      \* BOOLEAN: primary called this(), or missing super()
    calledInstInFinalizer,  \* BOOLEAN: instance method/prop called inside ~init()
    thisEscapedInFinalizer, \* BOOLEAN: `this` escaped inside ~init()
    propWriteOk             \* BOOLEAN: a property assignment succeeded

vars == <<
    classKind, samePkg, hasFinalizer, ctorKind, superHasNoArg,
    propMut, ownerImmutable, phase, superInitDone, f1Init, f2Init,
    f2AssignCount, thisEscaped, calledOverridable, usedUninitField,
    illegalDelegation, calledInstInFinalizer, thisEscapedInFinalizer,
    propWriteOk
>>

ClassKinds == {"final", "open", "abstract", "sealed"}
CtorKinds == {"primary", "init_super", "init_this", "init_implicit"}
Phases == {"START", "DECL_OK", "DELEGATED", "BODY", "READY", "FINALIZING", "DEAD", "REJECTED"}

IsInheritable(k) == k \in {"open", "abstract", "sealed"}

\* Spec Ch06:134-147, 194-224, 1561-1565; Ch07:97-105
DeclValid ==
    /\ classKind # "abstract"                     \* Ch06:208: abstract class cannot be instantiated
    /\ (classKind = "sealed" => samePkg)          \* Ch06:134: sealed only inheritable within declaring package
    /\ (hasFinalizer => ~IsInheritable(classKind))\* Ch06:1561: only non-open/non-inheritable class may have ~init()
    /\ ~(propMut /\ ownerImmutable)               \* Ch07:97: immutable types cannot declare mut prop

\* Spec Ch06:713, 953-962
DelegationValid ==
    /\ ~(ctorKind = "primary" /\ FALSE)           \* primary uses super() only (modeled via ctorKind)
    /\ (ctorKind = "init_implicit" => superHasNoArg) \* Ch06:957: implicit super() requires accessible no-arg super ctor

Init ==
    /\ classKind \in ClassKinds
    /\ samePkg \in BOOLEAN
    /\ hasFinalizer \in BOOLEAN
    /\ ctorKind \in CtorKinds
    /\ superHasNoArg \in BOOLEAN
    /\ propMut \in BOOLEAN
    /\ ownerImmutable \in BOOLEAN
    /\ phase = "START"
    /\ superInitDone = FALSE
    /\ f1Init = FALSE
    /\ f2Init = FALSE
    /\ f2AssignCount = 0
    /\ thisEscaped = FALSE
    /\ calledOverridable = FALSE
    /\ usedUninitField = FALSE
    /\ illegalDelegation = FALSE
    /\ calledInstInFinalizer = FALSE
    /\ thisEscapedInFinalizer = FALSE
    /\ propWriteOk = FALSE

\* Step 1: Validate declaration & instantiation legality (Ch06:134-224, 1561; Ch07:97)
CheckDeclAndStart ==
    /\ phase = "START"
    /\ IF DeclValid
       THEN phase' = "DECL_OK"
       ELSE phase' = "REJECTED"
    /\ UNCHANGED <<classKind, samePkg, hasFinalizer, ctorKind, superHasNoArg,
                   propMut, ownerImmutable, superInitDone, f1Init, f2Init,
                   f2AssignCount, thisEscaped, calledOverridable, usedUninitField,
                   illegalDelegation, calledInstInFinalizer, thisEscapedInFinalizer,
                   propWriteOk>>

\* Step 2a: Primary or init ctor delegates to super() / implicit super() / this()
\* Ch06:713 (primary cannot call this()), Ch06:953-962 (super/this first expr)
DoDelegation ==
    /\ phase = "DECL_OK"
    /\ IF ~DelegationValid
       THEN /\ phase' = "REJECTED"
            /\ illegalDelegation' = TRUE
            /\ UNCHANGED <<superInitDone, f1Init, f2Init, f2AssignCount>>
       ELSE IF ctorKind = "init_this"
            THEN \* Delegating to another init(): delegated init() completes super + all fields
                 /\ phase' = "BODY"
                 /\ superInitDone' = TRUE
                 /\ f1Init' = TRUE
                 /\ f2Init' = TRUE
                 /\ f2AssignCount' = 1
                 /\ illegalDelegation' = FALSE
            ELSE \* primary / init_super / init_implicit: super() runs, fields still uninit
                 /\ phase' = "BODY"
                 /\ superInitDone' = TRUE
                 /\ UNCHANGED <<f1Init, f2Init, f2AssignCount, illegalDelegation>>
    /\ UNCHANGED <<classKind, samePkg, hasFinalizer, ctorKind, superHasNoArg,
                   propMut, ownerImmutable, thisEscaped, calledOverridable,
                   usedUninitField, calledInstInFinalizer, thisEscapedInFinalizer,
                   propWriteOk>>

\* Step 2b: Primary constructor attempting illegal this(...) delegation is rejected (Ch06:713)
RejectPrimaryThisCall ==
    /\ phase = "DECL_OK"
    /\ ctorKind = "primary"
    /\ phase' = "REJECTED"
    /\ illegalDelegation' = TRUE
    /\ UNCHANGED <<classKind, samePkg, hasFinalizer, ctorKind, superHasNoArg,
                   propMut, ownerImmutable, superInitDone, f1Init, f2Init,
                   f2AssignCount, thisEscaped, calledOverridable, usedUninitField,
                   calledInstInFinalizer, thisEscapedInFinalizer, propWriteOk>>

\* Step 3a: Initialize/assign mutable instance var field f1 (Ch06:967)
AssignVarF1 ==
    /\ phase = "BODY"
    /\ ~f1Init
    /\ f1Init' = TRUE
    /\ UNCHANGED <<classKind, samePkg, hasFinalizer, ctorKind, superHasNoArg,
                   propMut, ownerImmutable, phase, superInitDone, f2Init,
                   f2AssignCount, thisEscaped, calledOverridable, usedUninitField,
                   illegalDelegation, calledInstInFinalizer, thisEscapedInFinalizer,
                   propWriteOk>>

\* Step 3b: Initialize immutable instance let field f2 (single assignment, Ch06:1132, InitChecker)
AssignLetF2 ==
    /\ phase = "BODY"
    /\ ~f2Init
    /\ f2AssignCount = 0
    /\ f2Init' = TRUE
    /\ f2AssignCount' = 1
    /\ UNCHANGED <<classKind, samePkg, hasFinalizer, ctorKind, superHasNoArg,
                   propMut, ownerImmutable, phase, superInitDone, f1Init,
                   thisEscaped, calledOverridable, usedUninitField,
                   illegalDelegation, calledInstInFinalizer, thisEscapedInFinalizer,
                   propWriteOk>>

\* Step 3c: Read already-initialized field inside ctor (explicitly allowed by Ch06:979-983)
ReadInitFieldInCtor ==
    /\ phase = "BODY"
    /\ (f1Init \/ f2Init)
    /\ UNCHANGED vars

\* Step 3d: Escape `this` or call instance method/prop inside ctor
\* Spec Ch06:971-983:
\*   - Forbidden before all instance fields are initialized (f1Init /\ f2Init /\ superInitDone)
\*   - Strictly forbidden in ANY inheritable class (open/abstract/sealed) ctor even after all fields init
UseThisOrCallMethodInCtor ==
    /\ phase = "BODY"
    /\ ~thisEscaped
    /\ ~calledOverridable
    /\ f1Init /\ f2Init /\ superInitDone
    /\ (MUTATE_ALLOW_OPEN_CTOR_ESCAPE \/ ~IsInheritable(classKind))
    /\ thisEscaped' = TRUE
    /\ calledOverridable' = TRUE
    /\ UNCHANGED <<classKind, samePkg, hasFinalizer, ctorKind, superHasNoArg,
                   propMut, ownerImmutable, phase, superInitDone, f1Init, f2Init,
                   f2AssignCount, usedUninitField, illegalDelegation,
                   calledInstInFinalizer, thisEscapedInFinalizer, propWriteOk>>

\* Step 4: Return from constructor -> object becomes READY
\* Spec Ch06:967-970: all declared instance fields must be definitely initialized before return
FinishCtor ==
    /\ phase = "BODY"
    /\ (MUTATE_SKIP_DELEGATING_DEF_INIT \/ (f1Init /\ f2Init /\ superInitDone))
    /\ phase' = "READY"
    /\ UNCHANGED <<classKind, samePkg, hasFinalizer, ctorKind, superHasNoArg,
                   propMut, ownerImmutable, superInitDone, f1Init, f2Init,
                   f2AssignCount, thisEscaped, calledOverridable, usedUninitField,
                   illegalDelegation, calledInstInFinalizer, thisEscapedInFinalizer,
                   propWriteOk>>

\* Step 5: Property write on READY object (Ch07:89-135)
WriteProperty ==
    /\ phase = "READY"
    /\ propMut
    /\ ~ownerImmutable
    /\ ~propWriteOk
    /\ propWriteOk' = TRUE
    /\ UNCHANGED <<classKind, samePkg, hasFinalizer, ctorKind, superHasNoArg,
                   propMut, ownerImmutable, phase, superInitDone, f1Init, f2Init,
                   f2AssignCount, thisEscaped, calledOverridable, usedUninitField,
                   illegalDelegation, calledInstInFinalizer, thisEscapedInFinalizer>>

\* Step 6a: GC triggers finalizer ~init() on READY object (Ch06:1544-1595)
StartFinalizer ==
    /\ phase = "READY"
    /\ hasFinalizer
    /\ phase' = "FINALIZING"
    /\ UNCHANGED <<classKind, samePkg, hasFinalizer, ctorKind, superHasNoArg,
                   propMut, ownerImmutable, superInitDone, f1Init, f2Init,
                   f2AssignCount, thisEscaped, calledOverridable, usedUninitField,
                   illegalDelegation, calledInstInFinalizer, thisEscapedInFinalizer,
                   propWriteOk>>

\* Step 6b: GC reclaims READY object that has no finalizer
ReclaimWithoutFinalizer ==
    /\ phase = "READY"
    /\ ~hasFinalizer
    /\ phase' = "DEAD"
    /\ UNCHANGED <<classKind, samePkg, hasFinalizer, ctorKind, superHasNoArg,
                   propMut, ownerImmutable, superInitDone, f1Init, f2Init,
                   f2AssignCount, thisEscaped, calledOverridable, usedUninitField,
                   illegalDelegation, calledInstInFinalizer, thisEscapedInFinalizer,
                   propWriteOk>>

\* Negative-control action: only enabled when MUTATE_ALLOW_FINALIZER_INST_CALL is TRUE
FinalizerMutatedInstCall ==
    /\ phase = "FINALIZING"
    /\ MUTATE_ALLOW_FINALIZER_INST_CALL
    /\ ~calledInstInFinalizer
    /\ calledInstInFinalizer' = TRUE
    /\ UNCHANGED <<classKind, samePkg, hasFinalizer, ctorKind, superHasNoArg,
                   propMut, ownerImmutable, phase, superInitDone, f1Init, f2Init,
                   f2AssignCount, thisEscaped, calledOverridable, usedUninitField,
                   illegalDelegation, thisEscapedInFinalizer, propWriteOk>>

\* Step 7: Finalizer finishes cleanly without escaping `this` or calling instance methods
FinishFinalizer ==
    /\ phase = "FINALIZING"
    /\ phase' = "DEAD"
    /\ UNCHANGED <<classKind, samePkg, hasFinalizer, ctorKind, superHasNoArg,
                   propMut, ownerImmutable, superInitDone, f1Init, f2Init,
                   f2AssignCount, thisEscaped, calledOverridable, usedUninitField,
                   illegalDelegation, calledInstInFinalizer, thisEscapedInFinalizer,
                   propWriteOk>>

\* Terminal stuttering for DEAD and REJECTED
StutterTerminal ==
    /\ phase \in {"DEAD", "REJECTED"}
    /\ UNCHANGED vars

Next ==
    \/ CheckDeclAndStart
    \/ DoDelegation
    \/ RejectPrimaryThisCall
    \/ AssignVarF1
    \/ AssignLetF2
    \/ ReadInitFieldInCtor
    \/ UseThisOrCallMethodInCtor
    \/ FinishCtor
    \/ WriteProperty
    \/ StartFinalizer
    \/ ReclaimWithoutFinalizer
    \/ FinalizerMutatedInstCall
    \/ FinishFinalizer
    \/ StutterTerminal

Spec == Init /\ [][Next]_vars

\* ======================= SAFETY INVARIANTS =======================

TypeOK ==
    /\ classKind \in ClassKinds
    /\ samePkg \in BOOLEAN
    /\ hasFinalizer \in BOOLEAN
    /\ ctorKind \in CtorKinds
    /\ superHasNoArg \in BOOLEAN
    /\ propMut \in BOOLEAN
    /\ ownerImmutable \in BOOLEAN
    /\ phase \in Phases
    /\ superInitDone \in BOOLEAN
    /\ f1Init \in BOOLEAN
    /\ f2Init \in BOOLEAN
    /\ f2AssignCount \in 0..2
    /\ thisEscaped \in BOOLEAN
    /\ calledOverridable \in BOOLEAN
    /\ usedUninitField \in BOOLEAN
    /\ illegalDelegation \in BOOLEAN
    /\ calledInstInFinalizer \in BOOLEAN
    /\ thisEscapedInFinalizer \in BOOLEAN
    /\ propWriteOk \in BOOLEAN

ActivePhase == phase \in {"DECL_OK", "DELEGATED", "BODY", "READY", "FINALIZING", "DEAD"}

InvNoAbstractInstantiation ==
    ActivePhase => classKind # "abstract"

InvNoCrossPkgSealed ==
    ActivePhase => (classKind = "sealed" => samePkg)

InvNoFinalizerInInheritable ==
    ActivePhase => (hasFinalizer => ~IsInheritable(classKind))

InvNoMutPropOnImmutable ==
    ActivePhase => ~(propMut /\ ownerImmutable)

InvDefiniteInitAtReady ==
    phase \in {"READY", "FINALIZING", "DEAD"} => (f1Init /\ f2Init /\ superInitDone)

InvImmutableLetSingleAssign ==
    f2AssignCount <= 1

InvNoThisEscapeOrCallInOpenOrPartialCtor ==
    (thisEscaped \/ calledOverridable) => (f1Init /\ f2Init /\ superInitDone /\ ~IsInheritable(classKind))

InvNoUninitFieldRead ==
    ~usedUninitField

InvNoPrimaryThisDelegation ==
    phase \in {"BODY", "READY", "FINALIZING", "DEAD"} => ~illegalDelegation

InvPropWriteValid ==
    propWriteOk => (propMut /\ ~ownerImmutable /\ phase \in {"READY", "FINALIZING", "DEAD"})

InvNoFinalizerViolation ==
    ~calledInstInFinalizer /\ ~thisEscapedInFinalizer

InvOverallSafety ==
    /\ TypeOK
    /\ InvNoAbstractInstantiation
    /\ InvNoCrossPkgSealed
    /\ InvNoFinalizerInInheritable
    /\ InvNoMutPropOnImmutable
    /\ InvDefiniteInitAtReady
    /\ InvImmutableLetSingleAssign
    /\ InvNoThisEscapeOrCallInOpenOrPartialCtor
    /\ InvNoUninitFieldRead
    /\ InvNoPrimaryThisDelegation
    /\ InvPropWriteValid
    /\ InvNoFinalizerViolation

====
