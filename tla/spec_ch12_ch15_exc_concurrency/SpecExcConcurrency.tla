------------------------ MODULE SpecExcConcurrency ------------------------
(*
 * Spec-Driven Formal Model for Cangjie Language Specification:
 *   - Chapter 12: Exceptions (Chapter_12_Exceptions.md)
 *       * Exception/Error hierarchy, throw typing, wildcard '_' == Exception
 *       * try / catch / finally evaluation order, return-value caching,
 *         finally control-transfer override
 *       * try-with-resources: declaration-order acquisition, acquisition-failure
 *         LIFO rollback, reverse-order (LIFO) close() gated by !isClosed(),
 *         continued cleanup when close() throws, exception priority
 *         (body/acq > first close > subsequent close)
 *   - Chapter 15: Concurrency (Chapter_15_Concurrency.md)
 *       * spawn + Thread-start happens-before
 *       * Future<T>.get() blocking + uncaught exception propagation +
 *         Thread-termination happens-before
 *       * Future<T>.cancel() cooperative cancellation + hasPendingCancellation HB
 *       * synchronized(mtx) reentrant mutex + single unlock per block +
 *         automatic unlock on exception unwind / return / break
 *       * Memory-model visibility under happens-before (no data race)
 *
 * Uses disjoint `mode \in {"ExcTWR", "ConcSync"}` so TLC exhaustively checks
 * both state spaces (including exception unwind inside synchronized & across
 * spawn/Future) without spurious cross-product blowup.
 *)

EXTENDS Integers, Sequences, FiniteSets

CONSTANTS
    BUG_RETHROW_OVERRIDES_FINALLY,  \* Negative control 1 (cjcj TranslatorException.cj:364-374)
    BUG_FIFO_CLOSE,                 \* Negative control 2 (close in FIFO instead of LIFO)
    BUG_SKIP_UNLOCK_ON_UNWIND,      \* Negative control 3 (missing unlock on exception unwind)
    BUG_CLOSE_OVERRIDES_BODY_EXC    \* Negative control 4 (close exc masks try-body exc)

VARIABLES
    mode,
    \* ---- Part A: Chapter 12 (try-with-resources + try/catch/finally) ----
    exPhase,        \* "Acq1"|"Acq2"|"TryBody"|"Close2"|"Close1"|"Catch1"|"Catch2"|"CatchBody"|"Finally"|"Done"
    acqCount,       \* 0..2 resources successfully acquired
    r1Closed,       \* BOOLEAN: whether r1 is closed
    r2Closed,       \* BOOLEAN: whether r2 is closed
    closeOrder,     \* Sequence of resource ids (1 or 2) on which close() was called
    bodyExc,        \* "None"|"ExcSub"|"ExcBase"|"Err" (primary exc from acq or try body)
    firstCloseExc,  \* "None"|"ExcClose" (first exc thrown by close())
    pendingCtrl,    \* "None"|"Normal"|"Return"|"Break"|"ExcSub"|"ExcBase"|"Err"|"ExcClose"|"ExcCatch"|"ExcFin"
    pendingVal,     \* 0 (none) | 1 (cached try return) | 2 (finally return)
    localX,         \* 1 initially, mutated to 2 in finally to verify cached return value
    caughtBy,       \* "None"|"Catch1"|"Catch2"
    finallyRan,     \* BOOLEAN
    finallyOverride,\* BOOLEAN: TRUE iff finally executed return/break/throw

    \* ---- Part B: Chapter 15 (spawn / Future / synchronized / HB) ----
    mainPc,         \* "Start"|"Spawned"|"Lock1"|"Lock2"|"InSync"|"Unlock2"|"Unlock1"|"WaitGet"|"Done"|"DoneExc"
    workerPc,       \* "Idle"|"Ready"|"Lock1"|"InSync"|"Unwind"|"DoneVal"|"DoneExc"
    mtxOwner,       \* "None"|"Main"|"Worker"
    mtxCount,       \* 0..2 (reentrancy count)
    futState,       \* "Unspawned"|"Running"|"DoneVal"|"DoneExc"
    cancelReq,      \* BOOLEAN: Main invoked future.cancel()
    cancelObserved, \* BOOLEAN: Worker observed hasPendingCancellation
    sharedVal,      \* 0 (init) | 1 (written before spawn) | 2 (written by Worker)
    workerSawMain,  \* BOOLEAN: Worker read sharedVal >= 1
    mainSawWorker,  \* BOOLEAN: Main read sharedVal == 2 after fut.get()
    spawnHB,        \* BOOLEAN: Main spawn -> Worker start
    joinHB,         \* BOOLEAN: Worker finish -> Main fut.get()
    cancelHB,       \* BOOLEAN: Main cancel() -> Worker hasPendingCancellation
    workerUsedCancel \* BOOLEAN: Worker exited early after observing cancel

exVars == <<exPhase, acqCount, r1Closed, r2Closed, closeOrder, bodyExc,
            firstCloseExc, pendingCtrl, pendingVal, localX, caughtBy,
            finallyRan, finallyOverride>>

concVars == <<mainPc, workerPc, mtxOwner, mtxCount, futState, cancelReq,
              cancelObserved, sharedVal, workerSawMain, mainSawWorker,
              spawnHB, joinHB, cancelHB, workerUsedCancel>>

vars == <<mode, exVars, concVars>>

ExcKinds == {"ExcSub", "ExcBase", "Err", "ExcClose", "ExcCatch", "ExcFin"}
IsExc(c) == c \in ExcKinds
\* Per Ch12 line 107: Wildcard `_` is equivalent to `e: Exception` (matches ExcSub, ExcBase, ExcClose, NOT Err)
IsExceptionSubtype(c) == c \in {"ExcSub", "ExcBase", "ExcClose"}

InitExc ==
    /\ mode = "ExcTWR"
    /\ exPhase = "Acq1"
    /\ acqCount = 0
    /\ r1Closed = FALSE
    /\ r2Closed = FALSE
    /\ closeOrder = <<>>
    /\ bodyExc = "None"
    /\ firstCloseExc = "None"
    /\ pendingCtrl = "None"
    /\ pendingVal = 0
    /\ localX = 1
    /\ caughtBy = "None"
    /\ finallyRan = FALSE
    /\ finallyOverride = FALSE
    \* Idle defaults for concVars
    /\ mainPc = "Start" /\ workerPc = "Idle" /\ mtxOwner = "None" /\ mtxCount = 0
    /\ futState = "Unspawned" /\ cancelReq = FALSE /\ cancelObserved = FALSE
    /\ sharedVal = 0 /\ workerSawMain = FALSE /\ mainSawWorker = FALSE
    /\ spawnHB = FALSE /\ joinHB = FALSE /\ cancelHB = FALSE /\ workerUsedCancel = FALSE

InitConc ==
    /\ mode = "ConcSync"
    /\ mainPc = "Start"
    /\ workerPc = "Idle"
    /\ mtxOwner = "None"
    /\ mtxCount = 0
    /\ futState = "Unspawned"
    /\ cancelReq = FALSE
    /\ cancelObserved = FALSE
    /\ sharedVal = 0
    /\ workerSawMain = FALSE
    /\ mainSawWorker = FALSE
    /\ spawnHB = FALSE
    /\ joinHB = FALSE
    /\ cancelHB = FALSE
    /\ workerUsedCancel = FALSE
    \* Idle defaults for exVars
    /\ exPhase = "Done" /\ acqCount = 0 /\ r1Closed = FALSE /\ r2Closed = FALSE
    /\ closeOrder = <<>> /\ bodyExc = "None" /\ firstCloseExc = "None"
    /\ pendingCtrl = "Normal" /\ pendingVal = 0 /\ localX = 1
    /\ caughtBy = "None" /\ finallyRan = TRUE /\ finallyOverride = FALSE

Init == InitExc \/ InitConc

\* =========================================================================
\* PART A: Chapter 12 — Exceptions, try/catch/finally, try-with-resources
\* =========================================================================

\* Acquire r1: succeed or fail (Ch12 lines 429-431)
ExAcq1Ok ==
    /\ mode = "ExcTWR" /\ exPhase = "Acq1"
    /\ acqCount' = 1
    /\ exPhase' = "Acq2"
    /\ UNCHANGED <<mode, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingCtrl, pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

ExAcq1Fail ==
    /\ mode = "ExcTWR" /\ exPhase = "Acq1"
    /\ bodyExc' = "ExcBase"
    /\ pendingCtrl' = "ExcBase"
    /\ exPhase' = "Catch1"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, firstCloseExc,
                   pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

\* Acquire r2: succeed or fail (if r2 fails, rollback r1 in LIFO, ignore r1 close exc)
ExAcq2Ok ==
    /\ mode = "ExcTWR" /\ exPhase = "Acq2"
    /\ acqCount' = 2
    /\ exPhase' = "TryBody"
    /\ UNCHANGED <<mode, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingCtrl, pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

ExAcq2Fail ==
    /\ mode = "ExcTWR" /\ exPhase = "Acq2"
    /\ bodyExc' = "ExcBase"
    /\ pendingCtrl' = "ExcBase"
    /\ exPhase' = "Close1"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, firstCloseExc,
                   pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

\* Execute TryBody: normal, return(cached localX=1), break, or throw ExcSub / ExcBase / Err
ExTryNormal ==
    /\ mode = "ExcTWR" /\ exPhase = "TryBody"
    /\ pendingCtrl' = "Normal"
    /\ exPhase' = IF BUG_FIFO_CLOSE THEN "Close1" ELSE "Close2"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

ExTryReturn ==
    /\ mode = "ExcTWR" /\ exPhase = "TryBody"
    /\ pendingCtrl' = "Return"
    /\ pendingVal' = localX
    /\ exPhase' = IF BUG_FIFO_CLOSE THEN "Close1" ELSE "Close2"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   localX, caughtBy, finallyRan, finallyOverride, concVars>>

ExTryBreak ==
    /\ mode = "ExcTWR" /\ exPhase = "TryBody"
    /\ pendingCtrl' = "Break"
    /\ exPhase' = IF BUG_FIFO_CLOSE THEN "Close1" ELSE "Close2"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

ExTryThrow ==
    /\ mode = "ExcTWR" /\ exPhase = "TryBody"
    /\ \E e \in {"ExcSub", "ExcBase", "Err"}:
        /\ bodyExc' = e
        /\ pendingCtrl' = e
    /\ exPhase' = IF BUG_FIFO_CLOSE THEN "Close1" ELSE "Close2"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, firstCloseExc,
                   pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

\* Close r2 (if !r2Closed, call close(); close() may succeed or throw ExcClose)
ExClose2Ok ==
    /\ mode = "ExcTWR" /\ exPhase = "Close2" /\ acqCount = 2
    /\ r2Closed' = TRUE
    /\ closeOrder' = Append(closeOrder, 2)
    /\ exPhase' = IF BUG_FIFO_CLOSE THEN "Catch1" ELSE "Close1"
    /\ UNCHANGED <<mode, acqCount, r1Closed, bodyExc, firstCloseExc,
                   pendingCtrl, pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

ExClose2Throw ==
    /\ mode = "ExcTWR" /\ exPhase = "Close2" /\ acqCount = 2
    /\ r2Closed' = TRUE
    /\ closeOrder' = Append(closeOrder, 2)
    /\ firstCloseExc' = IF firstCloseExc = "None" THEN "ExcClose" ELSE firstCloseExc
    /\ pendingCtrl' =
        IF BUG_CLOSE_OVERRIDES_BODY_EXC THEN "ExcClose"
        ELSE IF bodyExc # "None" THEN bodyExc
        ELSE IF firstCloseExc = "None" THEN "ExcClose"
        ELSE pendingCtrl
    /\ exPhase' = IF BUG_FIFO_CLOSE THEN "Catch1" ELSE "Close1"
    /\ UNCHANGED <<mode, acqCount, r1Closed, bodyExc, pendingVal, localX,
                   caughtBy, finallyRan, finallyOverride, concVars>>

\* Close r1 (Ch12 lines 433-439: even if r2.close() threw, r1 MUST still be closed!)
ExClose1Ok ==
    /\ mode = "ExcTWR" /\ exPhase = "Close1" /\ acqCount >= 1
    /\ r1Closed' = TRUE
    /\ closeOrder' = Append(closeOrder, 1)
    /\ exPhase' = IF BUG_FIFO_CLOSE /\ acqCount = 2 THEN "Close2" ELSE "Catch1"
    /\ UNCHANGED <<mode, acqCount, r2Closed, bodyExc, firstCloseExc,
                   pendingCtrl, pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

ExClose1Throw ==
    /\ mode = "ExcTWR" /\ exPhase = "Close1" /\ acqCount >= 1
    /\ r1Closed' = TRUE
    /\ closeOrder' = Append(closeOrder, 1)
    /\ firstCloseExc' = IF firstCloseExc = "None" THEN "ExcClose" ELSE firstCloseExc
    /\ pendingCtrl' =
        IF BUG_CLOSE_OVERRIDES_BODY_EXC THEN "ExcClose"
        ELSE IF bodyExc # "None" THEN bodyExc
        ELSE IF firstCloseExc = "None" THEN "ExcClose"
        ELSE pendingCtrl
    /\ exPhase' = IF BUG_FIFO_CLOSE /\ acqCount = 2 THEN "Close2" ELSE "Catch1"
    /\ UNCHANGED <<mode, acqCount, r2Closed, bodyExc, pendingVal, localX,
                   caughtBy, finallyRan, finallyOverride, concVars>>

\* Catch dispatch (Ch12 lines 88-112):
\*   Catch1 matches ExcSub; Catch2 is wildcard `_` (== Exception: ExcSub, ExcBase, ExcClose, NOT Err).
ExCatch1SkipNonExc ==
    /\ mode = "ExcTWR" /\ exPhase = "Catch1"
    /\ ~IsExc(pendingCtrl)
    /\ exPhase' = "Finally"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingCtrl, pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

ExCatch1Match ==
    /\ mode = "ExcTWR" /\ exPhase = "Catch1"
    /\ pendingCtrl = "ExcSub"
    /\ caughtBy' = "Catch1"
    /\ exPhase' = "CatchBody"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingCtrl, pendingVal, localX, finallyRan, finallyOverride, concVars>>

ExCatch1Miss ==
    /\ mode = "ExcTWR" /\ exPhase = "Catch1"
    /\ IsExc(pendingCtrl) /\ pendingCtrl # "ExcSub"
    /\ exPhase' = "Catch2"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingCtrl, pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

ExCatch2Match ==
    /\ mode = "ExcTWR" /\ exPhase = "Catch2"
    /\ IsExceptionSubtype(pendingCtrl)
    /\ caughtBy' = "Catch2"
    /\ exPhase' = "CatchBody"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingCtrl, pendingVal, localX, finallyRan, finallyOverride, concVars>>

ExCatch2Miss ==
    /\ mode = "ExcTWR" /\ exPhase = "Catch2"
    /\ ~IsExceptionSubtype(pendingCtrl)  \* e.g. Err is NOT caught by `_` (== Exception)
    /\ exPhase' = "Finally"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingCtrl, pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

\* Execute CatchBody: handle normally, or throw ExcCatch (Ch12 lines 331-345)
ExCatchBodyNormal ==
    /\ mode = "ExcTWR" /\ exPhase = "CatchBody"
    /\ pendingCtrl' = "Normal"
    /\ exPhase' = "Finally"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

ExCatchBodyThrow ==
    /\ mode = "ExcTWR" /\ exPhase = "CatchBody"
    /\ pendingCtrl' = "ExcCatch"
    /\ exPhase' = "Finally"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingVal, localX, caughtBy, finallyRan, finallyOverride, concVars>>

\* Execute Finally (Ch12 lines 258-347):
\*   1. Normal completion (mutates localX := 2, preserves cached pendingVal & pendingCtrl)
\*   2. Return(2) overrides prior pendingCtrl (UNLESS BUG_RETHROW_OVERRIDES_FINALLY when IsExc(pendingCtrl))
\*   3. Break overrides prior pendingCtrl (UNLESS BUG_RETHROW_OVERRIDES_FINALLY when IsExc(pendingCtrl))
\*   4. Throw(ExcFin) always overrides prior pendingCtrl
ExFinallyNormal ==
    /\ mode = "ExcTWR" /\ exPhase = "Finally"
    /\ localX' = 2
    /\ finallyRan' = TRUE
    /\ exPhase' = "Done"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingCtrl, pendingVal, caughtBy, finallyOverride, concVars>>

ExFinallyReturn ==
    /\ mode = "ExcTWR" /\ exPhase = "Finally"
    /\ localX' = 2
    /\ finallyRan' = TRUE
    /\ finallyOverride' = TRUE
    /\ IF BUG_RETHROW_OVERRIDES_FINALLY /\ IsExc(pendingCtrl)
       THEN \* Models cjcj TranslatorException.cj:364-374 rethrowContext bug!
            /\ pendingCtrl' = pendingCtrl
            /\ pendingVal' = pendingVal
       ELSE
            /\ pendingCtrl' = "Return"
            /\ pendingVal' = 2
    /\ exPhase' = "Done"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   caughtBy, concVars>>

ExFinallyBreak ==
    /\ mode = "ExcTWR" /\ exPhase = "Finally"
    /\ localX' = 2
    /\ finallyRan' = TRUE
    /\ finallyOverride' = TRUE
    /\ IF BUG_RETHROW_OVERRIDES_FINALLY /\ IsExc(pendingCtrl)
       THEN pendingCtrl' = pendingCtrl
       ELSE pendingCtrl' = "Break"
    /\ exPhase' = "Done"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingVal, caughtBy, concVars>>

ExFinallyThrow ==
    /\ mode = "ExcTWR" /\ exPhase = "Finally"
    /\ localX' = 2
    /\ finallyRan' = TRUE
    /\ finallyOverride' = TRUE
    /\ pendingCtrl' = "ExcFin"
    /\ exPhase' = "Done"
    /\ UNCHANGED <<mode, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
                   pendingVal, caughtBy, concVars>>

ExStutter ==
    /\ mode = "ExcTWR" /\ exPhase = "Done"
    /\ UNCHANGED vars

\* =========================================================================
\* PART B: Chapter 15 — Concurrency (spawn, Future<T>, synchronized, HB)
\* =========================================================================

\* Main writes sharedVal := 1, spawns Worker (Thread-start HB: Ch15 lines 526-532)
ConcMainSpawn ==
    /\ mode = "ConcSync" /\ mainPc = "Start"
    /\ sharedVal' = 1
    /\ futState' = "Running"
    /\ workerPc' = "Ready"
    /\ spawnHB' = TRUE
    /\ mainPc' = "Lock1"
    /\ UNCHANGED <<mode, exVars, mtxOwner, mtxCount, cancelReq, cancelObserved,
                   workerSawMain, mainSawWorker, joinHB, cancelHB, workerUsedCancel>>

\* Main optionally sends future.cancel() (Ch15 lines 322-355: non-destructive request)
ConcMainCancel ==
    /\ mode = "ConcSync"
    /\ mainPc \in {"Lock1", "WaitGet"}
    /\ futState = "Running"
    /\ ~cancelReq
    /\ cancelReq' = TRUE
    /\ UNCHANGED <<mode, exVars, mainPc, workerPc, mtxOwner, mtxCount, futState,
                   cancelObserved, sharedVal, workerSawMain, mainSawWorker,
                   spawnHB, joinHB, cancelHB, workerUsedCancel>>

\* Main enters outer synchronized(mtx) (Ch15 lines 435-445)
ConcMainLock1 ==
    /\ mode = "ConcSync" /\ mainPc = "Lock1"
    /\ mtxOwner \in {"None", "Main"}
    /\ mtxOwner' = "Main"
    /\ mtxCount' = mtxCount + 1
    /\ mainPc' = "Lock2"
    /\ UNCHANGED <<mode, exVars, workerPc, futState, cancelReq, cancelObserved,
                   sharedVal, workerSawMain, mainSawWorker, spawnHB, joinHB,
                   cancelHB, workerUsedCancel>>

\* Main enters nested reentrant synchronized(mtx) (Ch15 lines 441-445)
ConcMainLock2 ==
    /\ mode = "ConcSync" /\ mainPc = "Lock2"
    /\ mtxOwner = "Main" /\ mtxCount = 1
    /\ mtxCount' = 2
    /\ mainPc' = "InSync"
    /\ UNCHANGED <<mode, exVars, workerPc, mtxOwner, futState, cancelReq, cancelObserved,
                   sharedVal, workerSawMain, mainSawWorker, spawnHB, joinHB,
                   cancelHB, workerUsedCancel>>

\* Main exits inner synchronized (single unlock: mtxCount 2 -> 1, still holds lock!)
ConcMainUnlock2 ==
    /\ mode = "ConcSync" /\ mainPc = "InSync"
    /\ mtxOwner = "Main" /\ mtxCount = 2
    /\ mtxCount' = 1
    /\ mainPc' = "Unlock1"
    /\ UNCHANGED <<mode, exVars, workerPc, mtxOwner, futState, cancelReq, cancelObserved,
                   sharedVal, workerSawMain, mainSawWorker, spawnHB, joinHB,
                   cancelHB, workerUsedCancel>>

\* Main exits outer synchronized (mtxCount 1 -> 0, releases mtxOwner := "None")
ConcMainUnlock1 ==
    /\ mode = "ConcSync" /\ mainPc = "Unlock1"
    /\ mtxOwner = "Main" /\ mtxCount = 1
    /\ mtxCount' = 0
    /\ mtxOwner' = "None"
    /\ mainPc' = "WaitGet"
    /\ UNCHANGED <<mode, exVars, workerPc, futState, cancelReq, cancelObserved,
                   sharedVal, workerSawMain, mainSawWorker, spawnHB, joinHB,
                   cancelHB, workerUsedCancel>>

\* Worker starts: observes sharedVal >= 1 via spawnHB, may check hasPendingCancellation
ConcWorkerCheckCancel ==
    /\ mode = "ConcSync" /\ workerPc = "Ready"
    /\ cancelReq /\ ~cancelObserved
    /\ cancelObserved' = TRUE
    /\ cancelHB' = TRUE
    /\ workerSawMain' = (sharedVal >= 1)
    /\ UNCHANGED <<mode, exVars, mainPc, workerPc, mtxOwner, mtxCount, futState,
                   cancelReq, sharedVal, mainSawWorker, spawnHB, joinHB, workerUsedCancel>>

\* Worker optionally exits early if it observed cancellation
ConcWorkerEarlyExit ==
    /\ mode = "ConcSync" /\ workerPc = "Ready"
    /\ cancelObserved
    /\ sharedVal' = 2
    /\ workerSawMain' = (sharedVal >= 1)
    /\ workerUsedCancel' = TRUE
    /\ workerPc' = "DoneVal"
    /\ futState' = "DoneVal"
    /\ UNCHANGED <<mode, exVars, mainPc, mtxOwner, mtxCount, cancelReq,
                   cancelObserved, mainSawWorker, spawnHB, joinHB, cancelHB>>

\* Worker acquires mtx in synchronized(mtx)
ConcWorkerLock ==
    /\ mode = "ConcSync" /\ workerPc = "Ready"
    /\ mtxOwner \in {"None", "Worker"}
    /\ mtxOwner' = "Worker"
    /\ mtxCount' = mtxCount + 1
    /\ workerSawMain' = (sharedVal >= 1)
    /\ workerPc' = "InSync"
    /\ UNCHANGED <<mode, exVars, mainPc, futState, cancelReq, cancelObserved,
                   sharedVal, mainSawWorker, spawnHB, joinHB, cancelHB, workerUsedCancel>>

\* Worker writes sharedVal := 2 inside synchronized and completes normally (unlocking mtx)
ConcWorkerNormalUnlock ==
    /\ mode = "ConcSync" /\ workerPc = "InSync"
    /\ mtxOwner = "Worker" /\ mtxCount = 1
    /\ sharedVal' = 2
    /\ mtxCount' = 0
    /\ mtxOwner' = "None"
    /\ workerPc' = "DoneVal"
    /\ futState' = "DoneVal"
    /\ UNCHANGED <<mode, exVars, mainPc, cancelReq, cancelObserved,
                   workerSawMain, mainSawWorker, spawnHB, joinHB, cancelHB, workerUsedCancel>>

\* Worker throws inside synchronized(mtx): MUST unlock on unwind (Ch15 line 456)
\* and propagate uncaught exception to Future<T> (Ch15 line 222)
ConcWorkerThrowUnwind ==
    /\ mode = "ConcSync" /\ workerPc = "InSync"
    /\ mtxOwner = "Worker" /\ mtxCount = 1
    /\ sharedVal' = 2
    /\ IF BUG_SKIP_UNLOCK_ON_UNWIND
       THEN /\ mtxCount' = mtxCount
            /\ mtxOwner' = mtxOwner
       ELSE /\ mtxCount' = 0
            /\ mtxOwner' = "None"
    /\ workerPc' = "DoneExc"
    /\ futState' = "DoneExc"
    /\ UNCHANGED <<mode, exVars, mainPc, cancelReq, cancelObserved,
                   workerSawMain, mainSawWorker, spawnHB, joinHB, cancelHB, workerUsedCancel>>

\* Main calls future.get(): blocks until futState \in {"DoneVal", "DoneExc"};
\* establishes joinHB (Ch15 lines 554-560) and rethrows if DoneExc (Ch15 line 222)
ConcMainGetVal ==
    /\ mode = "ConcSync" /\ mainPc = "WaitGet"
    /\ futState = "DoneVal"
    /\ joinHB' = TRUE
    /\ mainSawWorker' = (sharedVal = 2)
    /\ mainPc' = "Done"
    /\ UNCHANGED <<mode, exVars, workerPc, mtxOwner, mtxCount, futState,
                   cancelReq, cancelObserved, sharedVal, workerSawMain,
                   spawnHB, cancelHB, workerUsedCancel>>

ConcMainGetExc ==
    /\ mode = "ConcSync" /\ mainPc = "WaitGet"
    /\ futState = "DoneExc"
    /\ joinHB' = TRUE
    /\ mainSawWorker' = (sharedVal = 2)
    /\ mainPc' = "DoneExc"
    /\ UNCHANGED <<mode, exVars, workerPc, mtxOwner, mtxCount, futState,
                   cancelReq, cancelObserved, sharedVal, workerSawMain,
                   spawnHB, cancelHB, workerUsedCancel>>

ConcStutter ==
    /\ mode = "ConcSync" /\ mainPc \in {"Done", "DoneExc"}
    /\ UNCHANGED vars

Next ==
    \/ ExAcq1Ok \/ ExAcq1Fail \/ ExAcq2Ok \/ ExAcq2Fail
    \/ ExTryNormal \/ ExTryReturn \/ ExTryBreak \/ ExTryThrow
    \/ ExClose2Ok \/ ExClose2Throw \/ ExClose1Ok \/ ExClose1Throw
    \/ ExCatch1SkipNonExc \/ ExCatch1Match \/ ExCatch1Miss
    \/ ExCatch2Match \/ ExCatch2Miss \/ ExCatchBodyNormal \/ ExCatchBodyThrow
    \/ ExFinallyNormal \/ ExFinallyReturn \/ ExFinallyBreak \/ ExFinallyThrow
    \/ ExStutter
    \/ ConcMainSpawn \/ ConcMainCancel \/ ConcMainLock1 \/ ConcMainLock2
    \/ ConcMainUnlock2 \/ ConcMainUnlock1 \/ ConcWorkerCheckCancel
    \/ ConcWorkerEarlyExit \/ ConcWorkerLock \/ ConcWorkerNormalUnlock
    \/ ConcWorkerThrowUnwind \/ ConcMainGetVal \/ ConcMainGetExc \/ ConcStutter

Spec == Init /\ [][Next]_vars

\* =========================================================================
\* SAFETY INVARIANTS (Bidirectional Spec Properties)
\* =========================================================================

TypeOK ==
    /\ mode \in {"ExcTWR", "ConcSync"}
    /\ exPhase \in {"Acq1", "Acq2", "TryBody", "Close2", "Close1", "Catch1",
                    "Catch2", "CatchBody", "Finally", "Done"}
    /\ acqCount \in 0..2
    /\ r1Closed \in BOOLEAN /\ r2Closed \in BOOLEAN
    /\ bodyExc \in {"None", "ExcSub", "ExcBase", "Err"}
    /\ firstCloseExc \in {"None", "ExcClose"}
    /\ pendingCtrl \in {"None", "Normal", "Return", "Break", "ExcSub",
                        "ExcBase", "Err", "ExcClose", "ExcCatch", "ExcFin"}
    /\ pendingVal \in 0..2 /\ localX \in 1..2
    /\ caughtBy \in {"None", "Catch1", "Catch2"}
    /\ finallyRan \in BOOLEAN /\ finallyOverride \in BOOLEAN
    /\ mainPc \in {"Start", "Lock1", "Lock2", "InSync", "Unlock1", "WaitGet", "Done", "DoneExc"}
    /\ workerPc \in {"Idle", "Ready", "InSync", "DoneVal", "DoneExc"}
    /\ mtxOwner \in {"None", "Main", "Worker"}
    /\ mtxCount \in 0..2
    /\ futState \in {"Unspawned", "Running", "DoneVal", "DoneExc"}

\* Inv1 (Ch12 lines 429-439): All acquired resources are closed in strict LIFO order
InvLifoCleanup ==
    (mode = "ExcTWR" /\ exPhase \in {"Catch1", "Catch2", "CatchBody", "Finally", "Done"}) =>
        /\ (acqCount = 0 => ~r1Closed /\ ~r2Closed /\ closeOrder = <<>>)
        /\ (acqCount = 1 => r1Closed /\ ~r2Closed /\ closeOrder = <<1>>)
        /\ (acqCount = 2 => r1Closed /\ r2Closed /\ closeOrder = <<2, 1>>)

\* Inv2 (Ch12 line 93, 300): finally block ALWAYS executes before try finishes
InvFinallyAlwaysRuns ==
    (mode = "ExcTWR" /\ exPhase = "Done") => finallyRan

\* Inv3 (Ch12 lines 433-439): Body/acquisition exception beats close() exception;
\* otherwise first close() exception propagates
InvExceptionPriority ==
    (mode = "ExcTWR" /\ exPhase = "Catch1") =>
        /\ (bodyExc # "None" => pendingCtrl = bodyExc)
        /\ (bodyExc = "None" /\ firstCloseExc # "None" => pendingCtrl = firstCloseExc)

\* Inv4 (Ch12 lines 278-303): Any control transfer in finally overrides prior transfer/exception
InvFinallyOverride ==
    (mode = "ExcTWR" /\ exPhase = "Done" /\ finallyOverride) =>
        pendingCtrl \in {"Return", "Break", "ExcFin"}

\* Inv5 (Ch12 lines 260-275): Return value cached before finally runs; localX mutation does not alter it
InvCachedReturnVal ==
    (mode = "ExcTWR" /\ exPhase = "Done" /\ ~finallyOverride /\ pendingCtrl = "Return") =>
        pendingVal = 1

\* Inv6 (Ch12 lines 88-112): Catch order & wildcard `_` == Exception (never catches Error)
InvCatchOrderAndWildcard ==
    (mode = "ExcTWR") =>
        /\ (caughtBy = "Catch1" => bodyExc = "ExcSub")
        /\ (caughtBy = "Catch2" => (bodyExc # "ExcSub" /\ bodyExc # "Err"))

\* Inv7 (Ch15 lines 435-460): Reentrant lock consistency & no leaked lock on unwind/termination
InvLockMutualExclusionAndUnwind ==
    (mode = "ConcSync") =>
        /\ (mtxCount = 0 <=> mtxOwner = "None")
        /\ (mtxOwner = "Main" => mainPc \in {"Lock2", "InSync", "Unlock1"})
        /\ (mtxOwner = "Worker" => workerPc = "InSync")
        /\ (workerPc \in {"DoneVal", "DoneExc"} => mtxOwner # "Worker")

\* Inv8 (Ch15 lines 199-243, 526-560): Future exception propagation & Happens-Before visibility
InvFuturePropagationAndHB ==
    (mode = "ConcSync") =>
        /\ (workerPc \in {"InSync", "DoneVal", "DoneExc"} => (spawnHB /\ workerSawMain))
        /\ (mainPc = "Done" => (futState = "DoneVal" /\ joinHB /\ mainSawWorker))
        /\ (mainPc = "DoneExc" => (futState = "DoneExc" /\ joinHB /\ mainSawWorker))

\* Inv9 (Ch15 lines 322-355): Cancellation is strictly cooperative
InvCancelCooperative ==
    (mode = "ConcSync") =>
        /\ (cancelObserved => (cancelReq /\ cancelHB))
        /\ (workerUsedCancel => cancelObserved)

=============================================================================
