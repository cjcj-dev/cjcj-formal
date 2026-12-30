----------------------- MODULE WasmExecContextThreads -----------------------
(* --wasm-threads concurrent CjwExecContext registry, targeted single-field *)
(* writes, and atomic futex wait/notify                                     *)
(* (packages/rt_wasm/wasm_threads.cj, wasm_eh_reactor_jspi.cj,              *)
(*  asm/wasm_worker.cj).                                                    *)
(*                                                                          *)
(* Fixed protocol (all three toggles TRUE):                                 *)
(* - registerContext / unregisterContext hold g_registryLock and update     *)
(*   only targeted u32 fields (next @ +0, id @ +32).                        *)
(* - CJ_MCC_ThrowException (inFlightException @ +16) and                    *)
(*   CJ_MCC_SetCurrentCJThreadObject (currentThreadObj @ +20) perform       *)
(*   targeted single-field writes without holding g_registryLock.           *)
(* - cjw_wait_word / cjw_notify_word lower to memory.atomic.wait32 /        *)
(*   memory.atomic.notify under --wasm-threads (e.g. CJ_MCC_PackageInitBegin*)
(*   and finishPackageInit).                                                *)
(*                                                                          *)
(* Negative controls:                                                       *)
(* - TargetedFieldWrites = FALSE models the pre-fix 76B whole-struct        *)
(*   CjwExecContext read-modify-write, violating NoListUaf (stale prev.next *)
(*   resurrects a freed node) and NoLostException (unregisterContext on a   *)
(*   neighbor clobbers an active thread's inFlightException).               *)
(* - AtomicWaitCheck = FALSE models split check-then-park without atomic    *)
(*   expected-value validation, violating NoLostAtomicWake.                 *)
(* - AtomicNotify = FALSE models missing default memory.atomic.notify under *)
(*   --wasm-threads, violating NoLostAtomicWake.                            *)
EXTENDS Naturals, FiniteSets

CONSTANTS
  Threads,              \* e.g. {1, 2}
  Waiter,               \* thread executing cjw_wait_word (CJ_MCC_PackageInitBegin)
  Notifier,             \* thread executing store + cjw_notify_word (finishPackageInit)
  TargetedFieldWrites,  \* TRUE = single-field u32 writes; FALSE = 76B struct RMW
  AtomicWaitCheck,      \* TRUE = memory.atomic.wait32 atomic check+park; FALSE = split
  AtomicNotify          \* TRUE = memory.atomic.notify wakes parked; FALSE = no-op

VARIABLES
  head,         \* g_contextsHead (0 or t \in Threads)
  regLock,      \* g_registryLock owner (0 or t \in Threads)
  next,         \* [Threads -> {0} \union Threads]   CjwExecContext.next @ +0
  exc,          \* [Threads -> {0, 1}]               CjwExecContext.inFlightException @ +16
  thrObj,       \* [Threads -> {0, 1}]               CjwExecContext.currentThreadObj @ +20
  freed,        \* [Threads -> BOOLEAN]              TRUE after cjw_thread_detach zeroes/frees
  thrown,       \* [Threads -> BOOLEAN]              ghost: active thread threw uncaught exc
  life,         \* [Threads -> {"init","reg_lock","active","unreg_lock","unreg_write","freed"}]
  opPc,         \* [Threads -> {"idle","setobj_read","done"}]
  unregPrev,    \* [Threads -> {0} \union Threads]
  unregNext,    \* [Threads -> {0} \union Threads]
  unregSnapExc, \* [Threads -> {0, 1}]
  unregSnapObj, \* [Threads -> {0, 1}]
  objSnapNext,  \* [Threads -> {0} \union Threads]
  objSnapExc,   \* [Threads -> {0, 1}]
  futexWord,    \* {1, 2}: 1 = CJW_ST_RUNNING, 2 = CJW_ST_DONE
  waitPc,       \* [Threads -> {"idle","checked","parked","done"}]
  notifierPc    \* {"idle","stored","done"}

vars == <<head, regLock, next, exc, thrObj, freed, thrown, life, opPc,
          unregPrev, unregNext, unregSnapExc, unregSnapObj,
          objSnapNext, objSnapExc, futexWord, waitPc, notifierPc>>

RECURSIVE Reach(_, _)
Reach(n, k) ==
  IF n = 0 \/ k = 0 THEN {}
  ELSE {n} \union Reach(next[n], k - 1)

ListNodes == Reach(head, Cardinality(Threads) + 1)

Init ==
  /\ head = 0
  /\ regLock = 0
  /\ next = [t \in Threads |-> 0]
  /\ exc = [t \in Threads |-> 0]
  /\ thrObj = [t \in Threads |-> 0]
  /\ freed = [t \in Threads |-> FALSE]
  /\ thrown = [t \in Threads |-> FALSE]
  /\ life = [t \in Threads |-> "init"]
  /\ opPc = [t \in Threads |-> "idle"]
  /\ unregPrev = [t \in Threads |-> 0]
  /\ unregNext = [t \in Threads |-> 0]
  /\ unregSnapExc = [t \in Threads |-> 0]
  /\ unregSnapObj = [t \in Threads |-> 0]
  /\ objSnapNext = [t \in Threads |-> 0]
  /\ objSnapExc = [t \in Threads |-> 0]
  /\ futexWord = 1
  /\ waitPc = [t \in Threads |-> "idle"]
  /\ notifierPc = "idle"

(* ---- Context Registration (spawnTask / attachContext + registerContext) ---- *)
RegLock(t) ==
  /\ life[t] = "init"
  /\ regLock = 0
  /\ regLock' = t
  /\ life' = [life EXCEPT ![t] = "reg_lock"]
  /\ UNCHANGED <<head, next, exc, thrObj, freed, thrown, opPc,
                 unregPrev, unregNext, unregSnapExc, unregSnapObj,
                 objSnapNext, objSnapExc, futexWord, waitPc, notifierPc>>

RegFinish(t) ==
  /\ life[t] = "reg_lock"
  /\ next' = [next EXCEPT ![t] = head]
  /\ head' = t
  /\ regLock' = 0
  /\ life' = [life EXCEPT ![t] = "active"]
  /\ UNCHANGED <<exc, thrObj, freed, thrown, opPc,
                 unregPrev, unregNext, unregSnapExc, unregSnapObj,
                 objSnapNext, objSnapExc, futexWord, waitPc, notifierPc>>

(* ---- Context Unregistration & Free (cjw_thread_detach + unregisterContext) - *)
UnregLock(t) ==
  /\ life[t] = "active"
  /\ opPc[t] \in {"idle", "done"}
  /\ waitPc[t] \in {"idle", "done"}
  /\ (t # Notifier \/ notifierPc \in {"idle", "done"})
  /\ regLock = 0
  /\ regLock' = t
  /\ life' = [life EXCEPT ![t] = "unreg_lock"]
  /\ UNCHANGED <<head, next, exc, thrObj, freed, thrown, opPc,
                 unregPrev, unregNext, unregSnapExc, unregSnapObj,
                 objSnapNext, objSnapExc, futexWord, waitPc, notifierPc>>

UnregTraverse(t) ==
  /\ life[t] = "unreg_lock"
  /\ \E p \in {0} \union ListNodes :
       /\ IF p = 0 THEN head = t ELSE next[p] = t
       /\ unregPrev' = [unregPrev EXCEPT ![t] = p]
       /\ unregNext' = [unregNext EXCEPT ![t] = next[t]]
       /\ unregSnapExc' = [unregSnapExc EXCEPT ![t] = IF p = 0 THEN 0 ELSE exc[p]]
       /\ unregSnapObj' = [unregSnapObj EXCEPT ![t] = IF p = 0 THEN 0 ELSE thrObj[p]]
  /\ life' = [life EXCEPT ![t] = "unreg_write"]
  /\ UNCHANGED <<head, regLock, next, exc, thrObj, freed, thrown, opPc,
                 objSnapNext, objSnapExc, futexWord, waitPc, notifierPc>>

UnregWriteAndFree(t) ==
  /\ life[t] = "unreg_write"
  /\ LET p == unregPrev[t]
         nx == unregNext[t]
     IN /\ head' = IF p = 0 THEN nx ELSE head
        /\ next' = IF p = 0
                   THEN [next EXCEPT ![t] = 0]
                   ELSE [next EXCEPT ![p] = nx, ![t] = 0]
        /\ exc' = IF TargetedFieldWrites \/ p = 0
                  THEN exc
                  ELSE [exc EXCEPT ![p] = unregSnapExc[t]]
        /\ thrObj' = IF TargetedFieldWrites \/ p = 0
                     THEN thrObj
                     ELSE [thrObj EXCEPT ![p] = unregSnapObj[t]]
  /\ freed' = [freed EXCEPT ![t] = TRUE]
  /\ regLock' = 0
  /\ life' = [life EXCEPT ![t] = "freed"]
  /\ UNCHANGED <<thrown, opPc, unregPrev, unregNext, unregSnapExc, unregSnapObj,
                 objSnapNext, objSnapExc, futexWord, waitPc, notifierPc>>

(* ---- Lock-free Targeted Single-Field Writes on Active Contexts ------------- *)
(* CJ_MCC_ThrowException writes only CjwExecContext.inFlightException @ +16.    *)
ThrowExc(t) ==
  /\ life[t] = "active"
  /\ opPc[t] \in {"idle", "done"}
  /\ waitPc[t] \in {"idle", "done"}
  /\ ~thrown[t]
  /\ exc' = [exc EXCEPT ![t] = 1]
  /\ thrown' = [thrown EXCEPT ![t] = TRUE]
  /\ UNCHANGED <<head, regLock, next, thrObj, freed, life, opPc,
                 unregPrev, unregNext, unregSnapExc, unregSnapObj,
                 objSnapNext, objSnapExc, futexWord, waitPc, notifierPc>>

(* CJ_MCC_SetCurrentCJThreadObject writes only currentThreadObj @ +20.          *)
(* Pre-fix 76B RMW read whole CjwExecContext before writing back stale next/exc.*)
SetObjRead(t) ==
  /\ life[t] = "active"
  /\ opPc[t] = "idle"
  /\ waitPc[t] \in {"idle", "done"}
  /\ objSnapNext' = [objSnapNext EXCEPT ![t] = next[t]]
  /\ objSnapExc' = [objSnapExc EXCEPT ![t] = exc[t]]
  /\ opPc' = [opPc EXCEPT ![t] = "setobj_read"]
  /\ UNCHANGED <<head, regLock, next, exc, thrObj, freed, thrown, life,
                 unregPrev, unregNext, unregSnapExc, unregSnapObj,
                 futexWord, waitPc, notifierPc>>

SetObjWrite(t) ==
  /\ life[t] = "active"
  /\ opPc[t] = "setobj_read"
  /\ thrObj' = [thrObj EXCEPT ![t] = 1]
  /\ next' = IF TargetedFieldWrites THEN next ELSE [next EXCEPT ![t] = objSnapNext[t]]
  /\ exc' = IF TargetedFieldWrites THEN exc ELSE [exc EXCEPT ![t] = objSnapExc[t]]
  /\ opPc' = [opPc EXCEPT ![t] = "done"]
  /\ UNCHANGED <<head, regLock, freed, thrown, life,
                 unregPrev, unregNext, unregSnapExc, unregSnapObj,
                 objSnapNext, objSnapExc, futexWord, waitPc, notifierPc>>

(* ---- Atomic Wait / Notify (CJ_MCC_PackageInitBegin / finishPackageInit) ---- *)
WaitLoad(t) ==
  /\ t = Waiter
  /\ life[t] = "active"
  /\ opPc[t] \in {"idle", "done"}
  /\ waitPc[t] = "idle"
  /\ waitPc' = [waitPc EXCEPT ![t] = IF futexWord = 1 THEN "checked" ELSE "done"]
  /\ UNCHANGED <<head, regLock, next, exc, thrObj, freed, thrown, life, opPc,
                 unregPrev, unregNext, unregSnapExc, unregSnapObj,
                 objSnapNext, objSnapExc, futexWord, notifierPc>>

WaitAtomicPark(t) ==
  /\ t = Waiter
  /\ life[t] = "active"
  /\ waitPc[t] = "checked"
  /\ waitPc' = [waitPc EXCEPT ![t] =
       IF AtomicWaitCheck /\ futexWord # 1 THEN "done" ELSE "parked"]
  /\ UNCHANGED <<head, regLock, next, exc, thrObj, freed, thrown, life, opPc,
                 unregPrev, unregNext, unregSnapExc, unregSnapObj,
                 objSnapNext, objSnapExc, futexWord, notifierPc>>

InitStore(t) ==
  /\ t = Notifier
  /\ life[t] = "active"
  /\ opPc[t] \in {"idle", "done"}
  /\ notifierPc = "idle"
  /\ futexWord' = 2
  /\ notifierPc' = "stored"
  /\ UNCHANGED <<head, regLock, next, exc, thrObj, freed, thrown, life, opPc,
                 unregPrev, unregNext, unregSnapExc, unregSnapObj,
                 objSnapNext, objSnapExc, waitPc>>

InitNotify(t) ==
  /\ t = Notifier
  /\ life[t] = "active"
  /\ notifierPc = "stored"
  /\ waitPc' = IF AtomicNotify
               THEN [w \in Threads |-> IF waitPc[w] = "parked" THEN "done" ELSE waitPc[w]]
               ELSE waitPc
  /\ notifierPc' = "done"
  /\ UNCHANGED <<head, regLock, next, exc, thrObj, freed, thrown, life, opPc,
                 unregPrev, unregNext, unregSnapExc, unregSnapObj,
                 objSnapNext, objSnapExc, futexWord>>

Next ==
  \E t \in Threads :
    \/ RegLock(t)
    \/ RegFinish(t)
    \/ UnregLock(t)
    \/ UnregTraverse(t)
    \/ UnregWriteAndFree(t)
    \/ ThrowExc(t)
    \/ SetObjRead(t)
    \/ SetObjWrite(t)
    \/ WaitLoad(t)
    \/ WaitAtomicPark(t)
    \/ InitStore(t)
    \/ InitNotify(t)

Spec == Init /\ [][Next]_vars

(* ---- Safety Invariants ----------------------------------------------------- *)
(* g_contextsHead list never contains a freed/unregistered node.                *)
NoListUaf ==
  \A t \in ListNodes : ~freed[t]

(* unregisterContext on a neighbor never erases an active thread's exception.   *)
NoLostException ==
  \A t \in Threads : (life[t] = "active" /\ thrown[t]) => exc[t] = 1

(* cjw_notify_word never leaves a waiter permanently parked after word changes. *)
NoLostAtomicWake ==
  (notifierPc = "done") => \A t \in Threads : waitPc[t] # "parked"
=============================================================================
