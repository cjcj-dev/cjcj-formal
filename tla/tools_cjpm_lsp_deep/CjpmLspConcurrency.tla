------------------------ MODULE CjpmLspConcurrency ------------------------
EXTENDS Integers, FiniteSets

(*
 * Formal concurrency, incremental cache, and lifecycle specification for
 * cjcj-tools (pinned commit 3ae7f9fddb918f5ca9e46c512bd18443931cb1c8):
 *
 *   1. cjpm (packages/cjpm/src/implement/build_parallel.cj, jobserver.cj):
 *      - Bounded parallel ready-queue worker pool + semaphore/jobserver cap
 *      - Finite diamond DAG with type-info-only CJO early cutoff and
 *        transitive archive link dependencies (linkConsumesTransitiveArchives)
 *      - Failure/missing-hash cache invalidation and deadlock freedom
 *
 *   2. LSPServer (packages/lsp/server/src/Worker.cj, main.cj, Analysis.cj):
 *      - Versioned semantic snapshot worker queue with single-slot coalescing
 *      - Monotonic diagnostic publication guarded by ticket == generation
 *      - Document close invalidation stickiness, AST/macro cache reclamation,
 *        and deferred request freshness across document supersession/close
 *)

CONSTANT Fault

Tasks == 1..5
MaxJobs == 2
MaxVer == 3
MaxGen == 5

\* 5-node fanout-diamond DAG (3-way concurrency competing for MaxJobs = 2):
\*   1 = leaf (Static), 2..4 = midA/midB/midC (Static, type-info only),
\*   5 = app (Exe, transitive archive link over {1, 2, 3, 4})
DirectDeps(t) ==
    CASE t = 1 -> {}
      [] t = 2 -> {1}
      [] t = 3 -> {1}
      [] t = 4 -> {1}
      [] t = 5 -> {2, 3, 4}

WaitDeps(t) ==
    IF t = 5 THEN {1, 2, 3, 4} ELSE DirectDeps(t)

VARIABLES
    subsys,
    \* --- cjpm state ---
    srcChanged,
    cjoChanged,
    missingOutput,
    failTask2,
    taskState,
    activeJobs,
    cacheHash,
    depHashSeen,
    cjpmDone,
    \* --- LSPServer state ---
    docOpen,
    docVer,
    gen,
    completedGen,
    hasPending,
    pendingVer,
    invalidated,
    closePending,
    macroCacheDirty,
    workerState,
    workerTicket,
    workerVer,
    workerOpen,
    committedVer,
    committedOpen,
    lastPubVer,
    deferredGen,
    deferredClaimed,
    staleDiagPublished,
    staleCommitted,
    deferredSentStale

cjpmVars == <<srcChanged, cjoChanged, missingOutput, failTask2,
              taskState, activeJobs, cacheHash, depHashSeen, cjpmDone>>

lspVars == <<docOpen, docVer, gen, completedGen, hasPending, pendingVer,
             invalidated, closePending, macroCacheDirty, workerState,
             workerTicket, workerVer, workerOpen, committedVer, committedOpen,
             lastPubVer, deferredGen, deferredClaimed, staleDiagPublished,
             staleCommitted, deferredSentStale>>

vars == <<subsys, srcChanged, cjoChanged, missingOutput, failTask2,
          taskState, activeJobs, cacheHash, depHashSeen, cjpmDone,
          docOpen, docVer, gen, completedGen, hasPending, pendingVer,
          invalidated, closePending, macroCacheDirty, workerState,
          workerTicket, workerVer, workerOpen, committedVer, committedOpen,
          lastPubVer, deferredGen, deferredClaimed, staleDiagPublished,
          staleCommitted, deferredSentStale>>

CjpmIdleDefaults ==
    /\ srcChanged = FALSE
    /\ cjoChanged = FALSE
    /\ missingOutput = FALSE
    /\ failTask2 = FALSE
    /\ taskState = [t \in Tasks |-> "cached"]
    /\ activeJobs = 0
    /\ cacheHash = [t \in Tasks |-> 1]
    /\ depHashSeen = [t \in Tasks |-> 1]
    /\ cjpmDone = TRUE

LspIdleDefaults ==
    /\ docOpen = FALSE
    /\ docVer = 0
    /\ gen = 0
    /\ completedGen = 0
    /\ hasPending = FALSE
    /\ pendingVer = 0
    /\ invalidated = FALSE
    /\ closePending = FALSE
    /\ macroCacheDirty = FALSE
    /\ workerState = "idle"
    /\ workerTicket = 0
    /\ workerVer = 0
    /\ workerOpen = FALSE
    /\ committedVer = 0
    /\ committedOpen = FALSE
    /\ lastPubVer = 0
    /\ deferredGen = 0
    /\ deferredClaimed = FALSE
    /\ staleDiagPublished = FALSE
    /\ staleCommitted = FALSE
    /\ deferredSentStale = FALSE

InitCjpm ==
    /\ subsys = "cjpm"
    /\ srcChanged \in BOOLEAN
    /\ cjoChanged \in (IF srcChanged THEN BOOLEAN ELSE {FALSE})
    /\ missingOutput \in (IF srcChanged THEN BOOLEAN ELSE {FALSE})
    /\ failTask2 \in (IF srcChanged THEN BOOLEAN ELSE {FALSE})
    /\ taskState = [t \in Tasks |->
                        IF ~srcChanged THEN "cached"
                        ELSE IF t = 1 THEN "ready"
                        ELSE "pending"]
    /\ activeJobs = 0
    /\ cacheHash = [t \in Tasks |-> 1]
    /\ depHashSeen = [t \in Tasks |-> 1]
    /\ cjpmDone = ~srcChanged
    /\ LspIdleDefaults

InitLsp ==
    /\ subsys = "lsp"
    /\ CjpmIdleDefaults
    /\ LspIdleDefaults

Init == InitCjpm \/ InitLsp

\* ==================== CJPM TRANSITIONS ====================

TerminalTaskStates == {"cached", "rebuilt", "failed"}

CjpmStartTask(t) ==
    /\ subsys = "cjpm"
    /\ ~cjpmDone
    /\ taskState[t] = "ready"
    /\ (Fault = "cjpm_exceed_cap" \/ activeJobs < MaxJobs)
    /\ taskState' = [taskState EXCEPT ![t] = "running"]
    /\ activeJobs' = activeJobs + 1
    /\ UNCHANGED <<subsys, srcChanged, cjoChanged, missingOutput, failTask2,
                   cacheHash, depHashSeen, cjpmDone, lspVars>>

EffectiveInputVer(t) ==
    CASE t = 1 -> IF srcChanged THEN 2 ELSE 1
      [] t = 2 -> IF cjoChanged THEN 2 ELSE 1
      [] t = 3 -> IF cjoChanged THEN 2 ELSE 1
      [] t = 4 -> IF cjoChanged THEN 2 ELSE 1
      [] t = 5 ->
            IF Fault = "cjpm_skip_dep_invalidation" THEN
                \* Mutant: ignores transitive archive dep 1, checks only direct CJO-cutoff deps {2,3,4}
                IF cacheHash[2] = 2 \/ cacheHash[3] = 2 \/ cacheHash[4] = 2 THEN 2 ELSE 1
            ELSE
                \* Clean: linkConsumesTransitiveArchives includes task 1 archive
                IF srcChanged \/ cacheHash[1] /= 1 \/ cacheHash[2] /= 1
                   \/ cacheHash[3] /= 1 \/ cacheHash[4] /= 1
                THEN 2 ELSE 1

CjpmFinishTask(t) ==
    /\ subsys = "cjpm"
    /\ ~cjpmDone
    /\ taskState[t] = "running"
    /\ LET depFailed == \E d \in WaitDeps(t) : taskState[d] = "failed"
           selfFail == (t = 2 /\ failTask2)
           effVer == EffectiveInputVer(t)
           willFail == depFailed \/ selfFail
           cutoff == ~willFail /\ (effVer = cacheHash[t]) /\ (cacheHash[t] /= 0)
           newState == IF willFail THEN "failed"
                       ELSE IF cutoff THEN "cached"
                       ELSE "rebuilt"
           newCache == IF willFail THEN 0
                       ELSE IF cutoff THEN cacheHash[t]
                       ELSE IF (t = 1 /\ missingOutput) THEN
                           (IF Fault = "cjpm_stale_on_missing_hash" THEN cacheHash[1] ELSE 0)
                       ELSE effVer
           newDepSeen == IF willFail THEN 0 ELSE effVer
           baseStates == [taskState EXCEPT ![t] = newState]
           nextStates == [c \in Tasks |->
               IF baseStates[c] = "pending"
                  /\ t \in WaitDeps(c)
                  /\ (\A d \in WaitDeps(c) : baseStates[d] \in TerminalTaskStates)
                  /\ ~(Fault = "cjpm_deadlock_no_release" /\ t = 1 /\ c = 2)
               THEN "ready"
               ELSE baseStates[c]]
       IN /\ taskState' = nextStates
          /\ cacheHash' = [cacheHash EXCEPT ![t] = newCache]
          /\ depHashSeen' = [depHashSeen EXCEPT ![t] = newDepSeen]
          /\ activeJobs' = activeJobs - 1
    /\ UNCHANGED <<subsys, srcChanged, cjoChanged, missingOutput, failTask2,
                   cjpmDone, lspVars>>

CjpmFinishBuild ==
    /\ subsys = "cjpm"
    /\ ~cjpmDone
    /\ activeJobs = 0
    /\ \A t \in Tasks : taskState[t] \in TerminalTaskStates
    /\ cjpmDone' = TRUE
    /\ UNCHANGED <<subsys, srcChanged, cjoChanged, missingOutput, failTask2,
                   taskState, activeJobs, cacheHash, depHashSeen, lspVars>>

\* ==================== LSP TRANSITIONS ====================

LspDidOpen ==
    /\ subsys = "lsp"
    /\ ~docOpen
    /\ gen < MaxGen
    /\ docOpen' = TRUE
    /\ docVer' = 1
    /\ gen' = gen + 1
    /\ hasPending' = TRUE
    /\ pendingVer' = 1
    /\ lastPubVer' = 0
    /\ UNCHANGED <<subsys, cjpmVars, completedGen, invalidated, closePending,
                   macroCacheDirty, workerState, workerTicket, workerVer,
                   workerOpen, committedVer, committedOpen, deferredGen,
                   deferredClaimed, staleDiagPublished, staleCommitted, deferredSentStale>>

LspDidChange ==
    /\ subsys = "lsp"
    /\ docOpen
    /\ docVer < MaxVer
    /\ gen < MaxGen
    /\ docVer' = docVer + 1
    /\ gen' = gen + 1
    /\ hasPending' = TRUE
    /\ pendingVer' = docVer + 1
    /\ invalidated' = IF Fault = "lsp_close_drops_invalidation" THEN FALSE ELSE invalidated
    /\ UNCHANGED <<subsys, cjpmVars, docOpen, completedGen, closePending,
                   macroCacheDirty, workerState, workerTicket, workerVer,
                   workerOpen, committedVer, committedOpen, lastPubVer,
                   deferredGen, deferredClaimed, staleDiagPublished,
                   staleCommitted, deferredSentStale>>

LspDidClose ==
    /\ subsys = "lsp"
    /\ docOpen
    /\ gen < MaxGen
    /\ docOpen' = FALSE
    /\ docVer' = 0
    /\ gen' = gen + 1
    /\ hasPending' = TRUE
    /\ pendingVer' = 0
    /\ invalidated' = TRUE
    /\ closePending' = TRUE
    /\ lastPubVer' = 0
    /\ UNCHANGED <<subsys, cjpmVars, completedGen, macroCacheDirty,
                   workerState, workerTicket, workerVer, workerOpen,
                   committedVer, committedOpen, deferredGen, deferredClaimed,
                   staleDiagPublished, staleCommitted, deferredSentStale>>

LspQueueDeferred ==
    /\ subsys = "lsp"
    /\ docOpen
    /\ gen > 0
    /\ deferredGen = 0
    /\ ~deferredClaimed
    /\ deferredGen' = gen
    /\ UNCHANGED <<subsys, cjpmVars, docOpen, docVer, gen, completedGen,
                   hasPending, pendingVer, invalidated, closePending,
                   macroCacheDirty, workerState, workerTicket, workerVer,
                   workerOpen, committedVer, committedOpen, lastPubVer,
                   deferredClaimed, staleDiagPublished, staleCommitted, deferredSentStale>>

LspWorkerTakePending ==
    /\ subsys = "lsp"
    /\ workerState = "idle"
    /\ hasPending
    /\ workerState' = "analyzing"
    /\ workerTicket' = gen
    /\ workerVer' = pendingVer
    /\ workerOpen' = (pendingVer > 0)
    /\ hasPending' = FALSE
    /\ macroCacheDirty' = IF invalidated THEN FALSE ELSE macroCacheDirty
    /\ UNCHANGED <<subsys, cjpmVars, docOpen, docVer, gen, completedGen,
                   pendingVer, invalidated, closePending, committedVer,
                   committedOpen, lastPubVer, deferredGen, deferredClaimed,
                   staleDiagPublished, staleCommitted, deferredSentStale>>

LspWorkerFinishAnalysis ==
    /\ subsys = "lsp"
    /\ workerState = "analyzing"
    /\ LET canCommit == (workerTicket = gen) \/ (Fault = "lsp_commit_after_close")
       IN IF canCommit THEN
              /\ committedVer' = workerVer
              /\ committedOpen' = workerOpen
              /\ completedGen' = workerTicket
              /\ invalidated' = IF workerTicket = gen THEN FALSE ELSE invalidated
              /\ closePending' = IF workerTicket = gen THEN FALSE ELSE closePending
              /\ staleCommitted' = (staleCommitted \/ (workerTicket /= gen))
              /\ macroCacheDirty' = IF workerOpen THEN TRUE ELSE FALSE
              /\ workerState' = IF workerOpen THEN "publishing" ELSE "idle"
          ELSE
              /\ workerState' = "idle"
              /\ UNCHANGED <<committedVer, committedOpen, completedGen,
                             invalidated, closePending, staleCommitted, macroCacheDirty>>
    /\ UNCHANGED <<subsys, cjpmVars, docOpen, docVer, gen, hasPending,
                   pendingVer, workerTicket, workerVer, workerOpen, lastPubVer,
                   deferredGen, deferredClaimed, staleDiagPublished,
                   deferredSentStale>>

LspWorkerPublishDiag ==
    /\ subsys = "lsp"
    /\ workerState = "publishing"
    /\ LET allowSend == (workerTicket = gen) \/ (Fault = "lsp_publish_superseded")
       IN IF allowSend THEN
              /\ staleDiagPublished' =
                     (staleDiagPublished \/ ~docOpen \/ (workerVer < docVer) \/ (workerVer < lastPubVer))
              /\ lastPubVer' = IF docOpen THEN workerVer ELSE lastPubVer
              /\ workerState' = "idle"
          ELSE
              /\ workerState' = "idle"
              /\ UNCHANGED <<staleDiagPublished, lastPubVer>>
    /\ UNCHANGED <<subsys, cjpmVars, docOpen, docVer, gen, completedGen,
                   hasPending, pendingVer, invalidated, closePending,
                   macroCacheDirty, workerTicket, workerVer, workerOpen,
                   committedVer, committedOpen, deferredGen, deferredClaimed,
                   staleCommitted, deferredSentStale>>

LspWorkerHandleDeferred ==
    /\ subsys = "lsp"
    /\ workerState = "idle"
    /\ ~hasPending
    /\ deferredGen > 0
    /\ ~deferredClaimed
    /\ IF deferredGen /= gen THEN
           \* Superseded deferred request cancelled with -32801
           /\ deferredGen' = 0
           /\ UNCHANGED <<workerState, deferredClaimed>>
       ELSE IF completedGen = gen /\ ~invalidated THEN
           IF Fault = "lsp_deferred_after_close" THEN
               \* Mutant ([FIND-5]): release mutex before sending response
               /\ workerState' = "responding"
               /\ deferredClaimed' = TRUE
               /\ UNCHANGED deferredGen
           ELSE
               \* Atomic check-and-send under generation mutex
               /\ deferredGen' = 0
               /\ UNCHANGED <<workerState, deferredClaimed>>
       ELSE
           FALSE
    /\ UNCHANGED <<subsys, cjpmVars, docOpen, docVer, gen, completedGen,
                   hasPending, pendingVer, invalidated, closePending,
                   macroCacheDirty, workerTicket, workerVer, workerOpen,
                   committedVer, committedOpen, lastPubVer, staleDiagPublished,
                   staleCommitted, deferredSentStale>>

LspWorkerSendDeferred ==
    /\ subsys = "lsp"
    /\ workerState = "responding"
    /\ deferredClaimed
    /\ deferredSentStale' = (deferredSentStale \/ (deferredGen /= gen) \/ ~docOpen)
    /\ deferredGen' = 0
    /\ deferredClaimed' = FALSE
    /\ workerState' = "idle"
    /\ UNCHANGED <<subsys, cjpmVars, docOpen, docVer, gen, completedGen,
                   hasPending, pendingVer, invalidated, closePending,
                   macroCacheDirty, workerTicket, workerVer, workerOpen,
                   committedVer, committedOpen, lastPubVer, staleDiagPublished,
                   staleCommitted>>

DoneStutter ==
    /\ (   (subsys = "cjpm" /\ cjpmDone)
        \/ (subsys = "lsp" /\ gen = MaxGen /\ workerState = "idle"
            /\ ~hasPending /\ deferredGen = 0 /\ ~deferredClaimed))
    /\ UNCHANGED vars

Next ==
    \/ (\E t \in Tasks : CjpmStartTask(t) \/ CjpmFinishTask(t))
    \/ CjpmFinishBuild
    \/ LspDidOpen
    \/ LspDidChange
    \/ LspDidClose
    \/ LspQueueDeferred
    \/ LspWorkerTakePending
    \/ LspWorkerFinishAnalysis
    \/ LspWorkerPublishDiag
    \/ LspWorkerHandleDeferred
    \/ LspWorkerSendDeferred
    \/ DoneStutter

Spec == Init /\ [][Next]_vars

\* ==================== SAFETY INVARIANTS ====================

TypeOK ==
    /\ subsys \in {"cjpm", "lsp"}
    /\ srcChanged \in BOOLEAN
    /\ cjoChanged \in BOOLEAN
    /\ missingOutput \in BOOLEAN
    /\ failTask2 \in BOOLEAN
    /\ taskState \in [Tasks -> {"pending", "ready", "running", "cached", "rebuilt", "failed"}]
    /\ activeJobs \in 0..(MaxJobs + 1)
    /\ cacheHash \in [Tasks -> 0..2]
    /\ depHashSeen \in [Tasks -> 0..2]
    /\ cjpmDone \in BOOLEAN
    /\ docOpen \in BOOLEAN
    /\ docVer \in 0..MaxVer
    /\ gen \in 0..MaxGen
    /\ completedGen \in 0..MaxGen
    /\ hasPending \in BOOLEAN
    /\ pendingVer \in 0..MaxVer
    /\ invalidated \in BOOLEAN
    /\ closePending \in BOOLEAN
    /\ macroCacheDirty \in BOOLEAN
    /\ workerState \in {"idle", "analyzing", "publishing", "responding"}
    /\ workerTicket \in 0..MaxGen
    /\ workerVer \in 0..MaxVer
    /\ workerOpen \in BOOLEAN
    /\ committedVer \in 0..MaxVer
    /\ committedOpen \in BOOLEAN
    /\ lastPubVer \in 0..MaxVer
    /\ deferredGen \in 0..MaxGen
    /\ deferredClaimed \in BOOLEAN
    /\ staleDiagPublished \in BOOLEAN
    /\ staleCommitted \in BOOLEAN
    /\ deferredSentStale \in BOOLEAN

\* 1. cjpm concurrency cap: active workers never exceed MaxJobs.
CjpmBoundedConcurrency ==
    subsys = "cjpm" => activeJobs <= MaxJobs

\* 2. cjpm deadlock freedom: when no worker runs and ready queue is empty, all tasks completed.
CjpmNoDeadlock ==
    (subsys = "cjpm" /\ activeJobs = 0 /\ (\A t \in Tasks : taskState[t] /= "ready"))
        => (\A t \in Tasks : taskState[t] \in TerminalTaskStates)

\* 3. cjpm incremental soundness: no task skips rebuild when an effective dependency hash changed.
CjpmNoStaleCacheHit ==
    subsys = "cjpm" =>
        /\ (taskState[5] \in {"cached", "rebuilt"} /\ srcChanged
                => (taskState[5] = "rebuilt" /\ depHashSeen[5] = 2))
        /\ (\A t \in {2, 3, 4} :
                (taskState[t] \in {"cached", "rebuilt"} /\ cjoChanged
                    => (taskState[t] = "rebuilt" /\ depHashSeen[t] = 2)))

\* 4. cjpm cache coherence on missing output hash: rebuilt task with unreadable output cannot keep stale hash.
CjpmCacheCoherent ==
    (subsys = "cjpm" /\ missingOutput /\ taskState[1] = "rebuilt")
        => cacheHash[1] = 0

\* 5. cjpm dependency ordering: no task runs or finishes before all WaitDeps finished.
CjpmDepOrder ==
    subsys = "cjpm" =>
        \A t \in Tasks :
            taskState[t] \in {"ready", "running", "cached", "rebuilt", "failed"} =>
                \A d \in WaitDeps(t) : taskState[d] \in TerminalTaskStates

\* 6. LSP diagnostic monotonicity: never publish diagnostics for a superseded or closed version.
LspNoStaleDiag ==
    subsys = "lsp" => (~staleDiagPublished /\ (docOpen => lastPubVer <= docVer))

\* 7. LSP close invalidation & reclamation:
\*    - closePending keeps invalidated sticky across intervening edits until committed
\*    - committed close clears committedOpen, committedVer, and macroCacheDirty
LspCloseReclaims ==
    subsys = "lsp" =>
        /\ (closePending => invalidated)
        /\ ((completedGen = gen /\ ~docOpen /\ workerState = "idle")
                => (~committedOpen /\ committedVer = 0 /\ ~macroCacheDirty /\ ~invalidated))
        /\ ((~docOpen /\ workerState = "idle" /\ completedGen = gen) => ~committedOpen)

\* 8. LSP no stale commit after supersession/close: a superseded ticket never commits.
LspNoStaleCommitAfterClose ==
    subsys = "lsp" =>
        /\ ~staleCommitted
        /\ ((completedGen > 0 /\ ~docOpen /\ ~hasPending /\ workerState = "idle")
            => (~committedOpen /\ committedVer = 0))

\* 9. LSP deferred request freshness at send time.
LspDeferredFreshAtSend ==
    subsys = "lsp" => ~deferredSentStale

Safety ==
    /\ TypeOK
    /\ CjpmBoundedConcurrency
    /\ CjpmNoDeadlock
    /\ CjpmNoStaleCacheHit
    /\ CjpmCacheCoherent
    /\ CjpmDepOrder
    /\ LspNoStaleDiag
    /\ LspCloseReclaims
    /\ LspNoStaleCommitAfterClose
    /\ LspDeferredFreshAtSend

===========================================================================
