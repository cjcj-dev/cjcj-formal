--------------------------- MODULE SpecLocalMode ---------------------------
(*
 * Spec-Driven Bidirectional (Soundness + Completeness) TLA+ Model for:
 *   Cangjie Local Mode / Modal Types (@~local, @local!, @local?)
 *   - Modal sub-mode lattice & Copyable copy-crossing rules
 *   - Region & lifetime confinement (return, field/store, exclave, synchronized)
 *   - Closure capture & spawn isolation (FULL never capturable; HALF borrow-only)
 *   - Method & constructor receiver mode disambiguation & overload ambiguity
 *   - CHIR region lifecycle (ArenaSetMemRegion START_REGION / END_REGION / EXCLAVE)
 *
 * Verified by TLC and an independent Python BFS model checker, with 5 fault-injection
 * negative controls that mirror real or potential compiler soundness/FP bugs.
 *)
EXTENDS Integers, Sequences, FiniteSets, TLC

CONSTANTS
    (* Fault-injection toggles for negative controls; all FALSE in normative config *)
    BugHalfCtorFieldStore,       \* Mirrors LocalModeAnalysis.cj:466-475 (FULL/HALF store into this.f in init/fin @local?)
    BugSpawnHalfCapture,         \* Allows spawn to capture a @local? (HALF) closure
    BugOrdinaryBreaksAmbiguity,  \* Mirrors TypeCheckCall.cj:1744-1752 (blanket hasOrdinary drops modal candidate on tie)
    BugSyncExprFP,               \* Mirrors LocalModeAnalysis.cj:1046-1048 (SynchronizedExpr rejects local body)
    BugMissingEndRegion          \* Omits END_REGION before EXCLAVE in CHIR region lifecycle

(* ========================================================================= *)
(* 1. Modal Lattice & Subtyping (ASTModalInfo.cj, ModalValue.cj)             *)
(* ========================================================================= *)
Modes   == {"NOT", "FULL", "HALF"}
Origins == {"HEAP", "EXT", "INT", "BOTH"}

(* NOT (@~local) and FULL (@local!) are incomparable; both are sub-modes of HALF (@local?) *)
IsSubMode(a, b) == (a = b) \/ (b = "HALF")

JoinMode(a, b) == IF a = b THEN a ELSE "HALF"

(* ========================================================================= *)
(* 2. Field Store Confinement Scenarios (LocalModeAnalysis.CheckStore)       *)
(* ========================================================================= *)
(*
 * Each store scenario has:
 *   id      : 1..9
 *   dstKind : "PLAIN_FIELD", "DEMODE_FIELD", "FULL_FIELD", "HALF_FIELD_METHOD",
 *             "HALF_FIELD_CTOR", "HALF_FIELD_FIN"
 *   dstOrig : "HEAP", "EXT", "INT"
 *   srcMode : "NOT", "FULL", "HALF"
 *   srcOrig : "HEAP", "EXT", "INT", "BOTH"
 *   copy    : BOOLEAN (whether field/value is Copyable)
 *)
StoreScenarios == 1..9

StoreCase(id) ==
    CASE id = 1 -> [dstKind |-> "PLAIN_FIELD",       dstOrig |-> "HEAP", srcMode |-> "NOT",  srcOrig |-> "HEAP", copy |-> FALSE]
      [] id = 2 -> [dstKind |-> "PLAIN_FIELD",       dstOrig |-> "HEAP", srcMode |-> "FULL", srcOrig |-> "INT",  copy |-> FALSE]
      [] id = 3 -> [dstKind |-> "DEMODE_FIELD",      dstOrig |-> "INT",  srcMode |-> "NOT",  srcOrig |-> "HEAP", copy |-> FALSE]
      [] id = 4 -> [dstKind |-> "DEMODE_FIELD",      dstOrig |-> "INT",  srcMode |-> "FULL", srcOrig |-> "INT",  copy |-> FALSE]
      [] id = 5 -> [dstKind |-> "FULL_FIELD",        dstOrig |-> "INT",  srcMode |-> "FULL", srcOrig |-> "INT",  copy |-> FALSE]
      [] id = 6 -> [dstKind |-> "FULL_FIELD",        dstOrig |-> "EXT",  srcMode |-> "FULL", srcOrig |-> "INT",  copy |-> FALSE]
      [] id = 7 -> [dstKind |-> "HALF_FIELD_METHOD", dstOrig |-> "EXT",  srcMode |-> "NOT",  srcOrig |-> "HEAP", copy |-> FALSE]
      [] id = 8 -> [dstKind |-> "HALF_FIELD_CTOR",   dstOrig |-> "EXT",  srcMode |-> "FULL", srcOrig |-> "INT",  copy |-> FALSE]
      [] id = 9 -> [dstKind |-> "HALF_FIELD_FIN",    dstOrig |-> "EXT",  srcMode |-> "FULL", srcOrig |-> "INT",  copy |-> FALSE]

(* Normative Spec Oracle: when is a field store memory-safe & invariant-preserving? *)
SpecStoreAllowed(id) ==
    LET c == StoreCase(id) IN
    IF c.copy THEN TRUE
    ELSE CASE c.dstKind = "PLAIN_FIELD"       -> c.srcMode = "NOT"
           [] c.dstKind = "DEMODE_FIELD"      -> c.srcMode = "NOT"
           [] c.dstKind = "FULL_FIELD"        -> c.srcMode = "FULL" /\ c.srcOrig = c.dstOrig /\ c.srcOrig # "BOTH"
           [] c.dstKind = "HALF_FIELD_METHOD" -> FALSE
           [] c.dstKind = "HALF_FIELD_CTOR"   -> c.srcMode = "NOT"
           [] c.dstKind = "HALF_FIELD_FIN"    -> c.srcMode = "NOT"

(* Modelled Store Checker (with optional BugHalfCtorFieldStore mirroring LocalModeAnalysis.cj:466-475) *)
ModelStoreAllowed(id) ==
    LET c == StoreCase(id) IN
    IF c.copy THEN TRUE
    ELSE CASE c.dstKind = "PLAIN_FIELD"       -> IsSubMode(c.srcMode, "NOT")
           [] c.dstKind = "DEMODE_FIELD"      -> IsSubMode(c.srcMode, "NOT")
           [] c.dstKind = "FULL_FIELD"        -> IsSubMode(c.srcMode, "FULL") /\ c.srcOrig = c.dstOrig /\ c.srcOrig # "BOTH"
           [] c.dstKind = "HALF_FIELD_METHOD" -> FALSE
           [] c.dstKind = "HALF_FIELD_CTOR"   -> IF BugHalfCtorFieldStore THEN IsSubMode(c.srcMode, "HALF") ELSE c.srcMode = "NOT"
           [] c.dstKind = "HALF_FIELD_FIN"    -> IF BugHalfCtorFieldStore THEN IsSubMode(c.srcMode, "HALF") ELSE c.srcMode = "NOT"

(* ========================================================================= *)
(* 3. Return, Exclave & Synchronized Confinement Scenarios                   *)
(* ========================================================================= *)
ReturnScenarios == 1..8

(*
 * 1: Return internal @local! outside exclave to @local!       -> REJECT (escapes callee region)
 * 2: Return external @local! outside exclave to @local!       -> ACCEPT (stays in caller region)
 * 3: Return external @local? outside exclave to @local?       -> ACCEPT (valid borrow return)
 * 4: Return Copyable value to @local! outside exclave         -> ACCEPT (CopyReturnExclave boxing)
 * 5: Return exclave-allocated @local! inside exclave          -> ACCEPT (allocated in caller region)
 * 6: Reference callee-local var inside exclave                -> REJECT (callee region closed)
 * 7: Return synchronized(m) { internal @local! } into local!  -> ACCEPT (mode preserved within region)
 * 8: Return internal @local? outside exclave to @~local       -> REJECT (escapes to heap)
 *)
RetCase(id) ==
    CASE id = 1 -> [kind |-> "RET",  retMode |-> "FULL", valMode |-> "FULL", orig |-> "INT",  inExclave |-> FALSE, copy |-> FALSE]
      [] id = 2 -> [kind |-> "RET",  retMode |-> "FULL", valMode |-> "FULL", orig |-> "EXT",  inExclave |-> FALSE, copy |-> FALSE]
      [] id = 3 -> [kind |-> "RET",  retMode |-> "HALF", valMode |-> "HALF", orig |-> "EXT",  inExclave |-> FALSE, copy |-> FALSE]
      [] id = 4 -> [kind |-> "RET",  retMode |-> "FULL", valMode |-> "NOT",  orig |-> "HEAP", inExclave |-> FALSE, copy |-> TRUE]
      [] id = 5 -> [kind |-> "RET",  retMode |-> "FULL", valMode |-> "FULL", orig |-> "EXT",  inExclave |-> TRUE,  copy |-> FALSE]
      [] id = 6 -> [kind |-> "REF",  retMode |-> "FULL", valMode |-> "FULL", orig |-> "INT",  inExclave |-> TRUE,  copy |-> FALSE]
      [] id = 7 -> [kind |-> "SYNC", retMode |-> "FULL", valMode |-> "FULL", orig |-> "INT",  inExclave |-> FALSE, copy |-> FALSE]
      [] id = 8 -> [kind |-> "RET",  retMode |-> "NOT",  valMode |-> "HALF", orig |-> "INT",  inExclave |-> FALSE, copy |-> FALSE]

SpecRetAllowed(id) ==
    LET c == RetCase(id) IN
    IF c.copy THEN TRUE
    ELSE IF c.kind = "REF" THEN
        ~(c.inExclave /\ c.orig = "INT" /\ c.valMode # "NOT")
    ELSE IF c.kind = "SYNC" THEN
        IsSubMode(c.valMode, c.retMode)
    ELSE \* RET
        IsSubMode(c.valMode, c.retMode) /\
        (c.retMode = "NOT" \/ c.valMode = "NOT" \/ c.inExclave \/ c.orig = "EXT")

ModelRetAllowed(id) ==
    LET c == RetCase(id) IN
    IF c.copy THEN TRUE
    ELSE IF c.kind = "REF" THEN
        ~(c.inExclave /\ c.orig = "INT" /\ c.valMode # "NOT")
    ELSE IF c.kind = "SYNC" THEN
        IF BugSyncExprFP THEN (c.valMode = "NOT")
        ELSE IsSubMode(c.valMode, c.retMode)
    ELSE
        IsSubMode(c.valMode, c.retMode) /\
        (c.retMode = "NOT" \/ c.valMode = "NOT" \/ c.inExclave \/ c.orig = "EXT")

(* ========================================================================= *)
(* 4. Closure Capture & Spawn Confinement Scenarios                          *)
(* ========================================================================= *)
CaptureScenarios == 1..8

(*
 * 1: Lambda captures @local! (FULL) non-Copyable var          -> REJECT (FULL never capturable)
 * 2: Lambda captures @local? (HALF) var, called directly      -> ACCEPT (inferred HALF closure)
 * 3: Lambda captures @local? (HALF) var, returned as @~local  -> REJECT (escapes region)
 * 4: Explicit `@local? func` captures @local? var             -> ACCEPT
 * 5: Ordinary `func` captures @local? var                     -> REJECT (not @local? func)
 * 6: `spawn { use(x) }` captures @local? var                  -> REJECT (spawn requires NOT task)
 * 7: `spawn { use(x) }` captures @local! var                  -> REJECT
 * 8: `spawn { use(n) }` captures Copyable @local! Int64       -> ACCEPT (Copyable copied by value)
 *)
CapCase(id) ==
    CASE id = 1 -> [site |-> "LAMBDA_DIRECT", capMode |-> "FULL", copy |-> FALSE]
      [] id = 2 -> [site |-> "LAMBDA_DIRECT", capMode |-> "HALF", copy |-> FALSE]
      [] id = 3 -> [site |-> "LAMBDA_ESCAPE", capMode |-> "HALF", copy |-> FALSE]
      [] id = 4 -> [site |-> "HALF_FUNC",     capMode |-> "HALF", copy |-> FALSE]
      [] id = 5 -> [site |-> "PLAIN_FUNC",    capMode |-> "HALF", copy |-> FALSE]
      [] id = 6 -> [site |-> "SPAWN",         capMode |-> "HALF", copy |-> FALSE]
      [] id = 7 -> [site |-> "SPAWN",         capMode |-> "FULL", copy |-> FALSE]
      [] id = 8 -> [site |-> "SPAWN",         capMode |-> "FULL", copy |-> TRUE]

SpecCapAllowed(id) ==
    LET c == CapCase(id) IN
    IF c.copy \/ c.capMode = "NOT" THEN TRUE
    ELSE IF c.capMode = "FULL" THEN FALSE
    ELSE \* capMode = "HALF"
        c.site \in {"LAMBDA_DIRECT", "HALF_FUNC"}

ModelCapAllowed(id) ==
    LET c == CapCase(id) IN
    IF c.copy \/ c.capMode = "NOT" THEN TRUE
    ELSE IF c.capMode = "FULL" THEN FALSE
    ELSE IF c.site = "SPAWN" /\ BugSpawnHalfCapture THEN TRUE
    ELSE c.site \in {"LAMBDA_DIRECT", "HALF_FUNC"}

(* ========================================================================= *)
(* 5. Overload & Constructor Receiver Mode Selection                         *)
(* ========================================================================= *)
(*
 * Type hierarchy: B <: A <: Any, D <: I1, D <: I2 (I1 and I2 incomparable)
 * Scenarios:
 *   1: ExactRecvNOT    - method on @~local receiver: NOT beats HALF
 *   2: ExactRecvFULL   - method on @local! receiver: FULL beats HALF
 *   3: BorrowRecvHALF  - method on @local! receiver with only HALF available -> HALF wins (Completeness!)
 *   4: CtorDefaultNOT  - C() with no expected mode: init(@~local) beats init(@local!)
 *   5: CtorTargetHALF  - let c: C @local? = C(B()): init(A) vs init(this @local!, B) -> B wins
 *   6: CtorCopyStruct  - struct S <: Copyable, let s: S @local! = S(B()): init(B) beats init(this @local!, A)
 *   7: AmbigMixedModal - h(I1) vs h(I2 @local?) on D <: I1 & I2 -> MUST BE AMBIGUOUS!
 *)
OverloadScenarios == 1..7

SubTy(a, b) ==
    \/ a = b
    \/ b = "Any"
    \/ (a = "B" /\ b = "A")
    \/ (a = "D" /\ b \in {"I1", "I2"})

OvSpec(s) ==
    CASE s = 1 -> [out |-> "UNIQUE",    win |-> 1]
      [] s = 2 -> [out |-> "UNIQUE",    win |-> 2]
      [] s = 3 -> [out |-> "UNIQUE",    win |-> 1]
      [] s = 4 -> [out |-> "UNIQUE",    win |-> 1]
      [] s = 5 -> [out |-> "UNIQUE",    win |-> 2]
      [] s = 6 -> [out |-> "UNIQUE",    win |-> 1]
      [] s = 7 -> [out |-> "AMBIGUOUS", win |-> 0]

OvCands(s) ==
    CASE s = 1 -> { [id |-> 1, isCtor |-> FALSE, rMode |-> "NOT",  pTy |-> "A", pMode |-> "NOT",  copyRecv |-> FALSE],
                    [id |-> 2, isCtor |-> FALSE, rMode |-> "HALF", pTy |-> "A", pMode |-> "NOT",  copyRecv |-> FALSE] }
      [] s = 2 -> { [id |-> 1, isCtor |-> FALSE, rMode |-> "HALF", pTy |-> "A", pMode |-> "NOT",  copyRecv |-> FALSE],
                    [id |-> 2, isCtor |-> FALSE, rMode |-> "FULL", pTy |-> "A", pMode |-> "NOT",  copyRecv |-> FALSE] }
      [] s = 3 -> { [id |-> 1, isCtor |-> FALSE, rMode |-> "HALF", pTy |-> "A", pMode |-> "NOT",  copyRecv |-> FALSE] }
      [] s = 4 -> { [id |-> 1, isCtor |-> TRUE,  rMode |-> "NOT",  pTy |-> "A", pMode |-> "NOT",  copyRecv |-> FALSE],
                    [id |-> 2, isCtor |-> TRUE,  rMode |-> "FULL", pTy |-> "A", pMode |-> "NOT",  copyRecv |-> FALSE] }
      [] s = 5 -> { [id |-> 1, isCtor |-> TRUE,  rMode |-> "NOT",  pTy |-> "A", pMode |-> "NOT",  copyRecv |-> FALSE],
                    [id |-> 2, isCtor |-> TRUE,  rMode |-> "FULL", pTy |-> "B", pMode |-> "NOT",  copyRecv |-> FALSE] }
      [] s = 6 -> { [id |-> 1, isCtor |-> TRUE,  rMode |-> "NOT",  pTy |-> "B", pMode |-> "NOT",  copyRecv |-> TRUE],
                    [id |-> 2, isCtor |-> TRUE,  rMode |-> "FULL", pTy |-> "A", pMode |-> "NOT",  copyRecv |-> TRUE] }
      [] s = 7 -> { [id |-> 1, isCtor |-> FALSE, rMode |-> "NOT",  pTy |-> "I1", pMode |-> "NOT",  copyRecv |-> FALSE],
                    [id |-> 2, isCtor |-> FALSE, rMode |-> "NOT",  pTy |-> "I2", pMode |-> "HALF", copyRecv |-> FALSE] }

OvQuery(s) ==
    CASE s = 1 -> [actualRecv |-> "NOT",  expected |-> "NONE"]
      [] s = 2 -> [actualRecv |-> "FULL", expected |-> "NONE"]
      [] s = 3 -> [actualRecv |-> "FULL", expected |-> "NONE"]
      [] s = 4 -> [actualRecv |-> "NONE", expected |-> "NONE"]
      [] s = 5 -> [actualRecv |-> "NONE", expected |-> "HALF"]
      [] s = 6 -> [actualRecv |-> "NONE", expected |-> "FULL"]
      [] s = 7 -> [actualRecv |-> "NOT",  expected |-> "NONE"]

(* Viable candidates after PermitsModalCall & Receiver filtering *)
OvViable(s) ==
    LET C == OvCands(s)
        q == OvQuery(s)
        permitted == { c \in C :
            IF c.isCtor THEN
                c.copyRecv \/ q.expected = "NONE" \/ IsSubMode(c.rMode, q.expected)
            ELSE
                c.copyRecv \/ IsSubMode(q.actualRecv, c.rMode) }
        hasExactMethod == \E c \in permitted : ~c.isCtor /\ c.rMode = q.actualRecv
        hasNotCtor     == \E c \in permitted : c.isCtor /\ c.rMode = "NOT"
    IN
    { c \in permitted :
        IF c.isCtor /\ q.expected = "NONE" /\ hasNotCtor THEN c.rMode = "NOT"
        ELSE IF ~c.isCtor /\ hasExactMethod THEN c.rMode = q.actualRecv
        ELSE TRUE }

BetterOv(c1, c2) ==
    \/ (SubTy(c1.pTy, c2.pTy) /\ ~SubTy(c2.pTy, c1.pTy))
    \/ (c1.pTy = c2.pTy /\ IsSubMode(c1.pMode, c2.pMode) /\ ~IsSubMode(c2.pMode, c1.pMode))

HasLocalInput(c) == (c.rMode # "NOT") \/ (c.pMode # "NOT")

ModelOvResult(s) ==
    LET V == OvViable(s)
        M == { c \in V : ~\E o \in V : o.id # c.id /\ BetterOv(o, c) }
        hasOrd == \E c \in M : ~HasLocalInput(c)
        F == IF BugOrdinaryBreaksAmbiguity /\ hasOrd
             THEN { c \in M : ~HasLocalInput(c) }
             ELSE M
    IN
    IF Cardinality(F) = 1 THEN [out |-> "UNIQUE", win |-> (CHOOSE c \in F : TRUE).id]
    ELSE IF F = {} THEN [out |-> "NO_MATCH", win |-> 0]
    ELSE [out |-> "AMBIGUOUS", win |-> 0]

(* ========================================================================= *)
(* 6. State Machine Variables & Transitions                                  *)
(* ========================================================================= *)
VARIABLES
    phase,          \* "STORE" | "RETURN" | "CAPTURE" | "OVERLOAD" | "CHIR_REGION" | "DONE"
    storeChecked,   \* subset of StoreScenarios checked: set of [id, allowed]
    retChecked,     \* subset of ReturnScenarios checked: set of [id, allowed]
    capChecked,     \* subset of CaptureScenarios checked: set of [id, allowed]
    ovChecked,      \* subset of OverloadScenarios checked: set of [s, out, win]
    regPc,          \* CHIR region execution PC: "ENTRY" | "STARTED" | "ALLOCED" | "ENDED" | "EXCLAVE" | "EXITED"
    regDepth,       \* Active callee local-region stack depth (0 or 1)
    regInExclave,   \* Whether execution is inside caller's exclave
    regBadOp        \* TRUE if a local alloc occurs outside active region/exclave or exits unbalanced

vars == <<phase, storeChecked, retChecked, capChecked, ovChecked, regPc, regDepth, regInExclave, regBadOp>>

Init ==
    /\ phase = "STORE"
    /\ storeChecked = {}
    /\ retChecked = {}
    /\ capChecked = {}
    /\ ovChecked = {}
    /\ regPc = "ENTRY"
    /\ regDepth = 0
    /\ regInExclave = FALSE
    /\ regBadOp = FALSE

StepStore ==
    /\ phase = "STORE"
    /\ IF {r.id : r \in storeChecked} = StoreScenarios THEN
           /\ phase' = "RETURN"
           /\ UNCHANGED <<storeChecked, retChecked, capChecked, ovChecked, regPc, regDepth, regInExclave, regBadOp>>
       ELSE
           \E id \in StoreScenarios \ {r.id : r \in storeChecked} :
               /\ storeChecked' = storeChecked \union {[id |-> id, allowed |-> ModelStoreAllowed(id)]}
               /\ UNCHANGED <<phase, retChecked, capChecked, ovChecked, regPc, regDepth, regInExclave, regBadOp>>

StepReturn ==
    /\ phase = "RETURN"
    /\ IF {r.id : r \in retChecked} = ReturnScenarios THEN
           /\ phase' = "CAPTURE"
           /\ UNCHANGED <<storeChecked, retChecked, capChecked, ovChecked, regPc, regDepth, regInExclave, regBadOp>>
       ELSE
           \E id \in ReturnScenarios \ {r.id : r \in retChecked} :
               /\ retChecked' = retChecked \union {[id |-> id, allowed |-> ModelRetAllowed(id)]}
               /\ UNCHANGED <<phase, storeChecked, capChecked, ovChecked, regPc, regDepth, regInExclave, regBadOp>>

StepCapture ==
    /\ phase = "CAPTURE"
    /\ IF {r.id : r \in capChecked} = CaptureScenarios THEN
           /\ phase' = "OVERLOAD"
           /\ UNCHANGED <<storeChecked, retChecked, capChecked, ovChecked, regPc, regDepth, regInExclave, regBadOp>>
       ELSE
           \E id \in CaptureScenarios \ {r.id : r \in capChecked} :
               /\ capChecked' = capChecked \union {[id |-> id, allowed |-> ModelCapAllowed(id)]}
               /\ UNCHANGED <<phase, storeChecked, retChecked, ovChecked, regPc, regDepth, regInExclave, regBadOp>>

StepOverload ==
    /\ phase = "OVERLOAD"
    /\ IF {r.s : r \in ovChecked} = OverloadScenarios THEN
           /\ phase' = "CHIR_REGION"
           /\ UNCHANGED <<storeChecked, retChecked, capChecked, ovChecked, regPc, regDepth, regInExclave, regBadOp>>
       ELSE
           \E s \in OverloadScenarios \ {r.s : r \in ovChecked} :
               LET res == ModelOvResult(s) IN
               /\ ovChecked' = ovChecked \union {[s |-> s, out |-> res.out, win |-> res.win]}
               /\ UNCHANGED <<phase, storeChecked, retChecked, capChecked, regPc, regDepth, regInExclave, regBadOp>>

(* CHIR ArenaSetMemRegion lifecycle: ENTRY -> START_REGION -> LOCAL_ALLOC -> (END_REGION -> EXIT | END_REGION -> EXCLAVE -> EXIT) *)
StepChirRegion ==
    /\ phase = "CHIR_REGION"
    /\ \/ (regPc = "ENTRY" /\ regPc' = "STARTED" /\ regDepth' = regDepth + 1 /\
           UNCHANGED <<phase, storeChecked, retChecked, capChecked, ovChecked, regInExclave, regBadOp>>)
       \/ (regPc = "STARTED" /\ regPc' = "ALLOCED" /\
           regBadOp' = (regBadOp \/ (regDepth = 0 /\ ~regInExclave)) /\
           UNCHANGED <<phase, storeChecked, retChecked, capChecked, ovChecked, regDepth, regInExclave>>)
       \/ (regPc = "ALLOCED" /\ regPc' = "ENDED" /\
           regDepth' = (IF regDepth > 0 THEN regDepth - 1 ELSE 0) /\
           UNCHANGED <<phase, storeChecked, retChecked, capChecked, ovChecked, regInExclave, regBadOp>>)
       \/ (regPc = "ALLOCED" /\ BugMissingEndRegion /\ regPc' = "EXCLAVE" /\
           regInExclave' = TRUE /\
           regBadOp' = (regBadOp \/ (regDepth # 0)) /\
           UNCHANGED <<phase, storeChecked, retChecked, capChecked, ovChecked, regDepth>>)
       \/ (regPc = "ENDED" /\ regPc' = "EXCLAVE" /\ regInExclave' = TRUE /\
           regBadOp' = (regBadOp \/ (regDepth # 0)) /\
           UNCHANGED <<phase, storeChecked, retChecked, capChecked, ovChecked, regDepth>>)
       \/ (regPc \in {"ENDED", "EXCLAVE"} /\ regPc' = "EXITED" /\ phase' = "DONE" /\
           regInExclave' = FALSE /\
           regBadOp' = (regBadOp \/ (regDepth # 0)) /\
           UNCHANGED <<storeChecked, retChecked, capChecked, ovChecked, regDepth>>)

StepDone ==
    /\ phase = "DONE"
    /\ UNCHANGED vars

Next ==
    \/ StepStore
    \/ StepReturn
    \/ StepCapture
    \/ StepOverload
    \/ StepChirRegion
    \/ StepDone

Spec == Init /\ [][Next]_vars

(* ========================================================================= *)
(* 7. Bidirectional Safety & Completeness Invariants                         *)
(* ========================================================================= *)
TypeOK ==
    /\ phase \in {"STORE", "RETURN", "CAPTURE", "OVERLOAD", "CHIR_REGION", "DONE"}
    /\ regPc \in {"ENTRY", "STARTED", "ALLOCED", "ENDED", "EXCLAVE", "EXITED"}
    /\ regDepth \in 0..1
    /\ regInExclave \in BOOLEAN
    /\ regBadOp \in BOOLEAN

(* Soundness: no unsafe field/region store accepted *)
InvFieldStoreSoundness ==
    \A r \in storeChecked : r.allowed => SpecStoreAllowed(r.id)

(* Soundness: no escaping local return or dead-region exclave reference accepted *)
InvReturnExclaveSoundness ==
    \A r \in retChecked : r.allowed => SpecRetAllowed(r.id)

(* Soundness: no FULL capture or HALF escape via plain func / lambda escape / spawn accepted *)
InvClosureSpawnSoundness ==
    \A r \in capChecked : r.allowed => SpecCapAllowed(r.id)

(* Soundness: no wrong or falsely-disambiguated overload winner accepted *)
InvOverloadSoundness ==
    \A r \in ovChecked :
        r.out = "UNIQUE" => (OvSpec(r.s).out = "UNIQUE" /\ r.win = OvSpec(r.s).win)

(* Completeness: every spec-valid store, return/sync, borrow capture, and unique overload is accepted *)
InvCompleteness ==
    /\ (\A r \in storeChecked : SpecStoreAllowed(r.id) => r.allowed)
    /\ (\A r \in retChecked   : SpecRetAllowed(r.id)   => r.allowed)
    /\ (\A r \in capChecked   : SpecCapAllowed(r.id)   => r.allowed)
    /\ (\A r \in ovChecked    : OvSpec(r.s).out = "UNIQUE" => (r.out = "UNIQUE" /\ r.win = OvSpec(r.s).win))

(* CHIR Region Balance: region depth 0 at exclave & exit, active region at local alloc *)
InvRegionBalance ==
    /\ ~regBadOp
    /\ (regPc = "EXITED" => regDepth = 0)
    /\ (regInExclave => regDepth = 0)

=============================================================================
