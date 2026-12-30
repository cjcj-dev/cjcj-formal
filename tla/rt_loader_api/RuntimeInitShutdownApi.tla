----------------------- MODULE RuntimeInitShutdownApi -----------------------
(* Runtime lifecycle, foreign attach, C2N transition and rtApply root ranges.
   Source: cjcj-runtime e319d3de, packages/rt_api/src: rt_runtime_state.cj,
   rt_transition.cj, rt_apply.cj, plus rt_carrier.cj and rt_mn.cj for the
   attach, finalizer and worker actors.

   users is g_runtimeUsers: 0 = down, Trans = RT_TRANSITION, otherwise a
   retain count that starts at 1. Each step boundary is a possible safepoint.

   StopWorkers = TRUE is the REPAIRED protocol. e319d3de is StopWorkers =
   FALSE: rtApiStateShutdown neither stops the schedule nor joins the workers
   created by rtWorkerStart, and those take no rtRetainRuntime reference. *)
EXTENDS Naturals, FiniteSets

CONSTANTS InitCAS, ShutdownCasTwo, BootOnly, DetachBeforeRelease,
          JoinFinalizer, StopWorkers, C2NSavesFirst, RootBeforeCall,
          UnregisterBeforeFree

VARIABLES users, gs, boot, dbl, fin, worker,
          pc, mut, ctx, safe, root, blk, obj, badScan

Threads == 1..2
Trans == 9
lv == <<users, gs, boot, dbl, fin, worker>>
av == <<ctx, safe, root, blk, obj, badScan>>
vars == <<lv, pc, mut, av>>
InCall == {"c1", "c2", "c3", "c4", "c5"}
Retainable == users # 0 /\ users # Trans

Init ==
  /\ users = 0 /\ gs = "none" /\ boot = 0 /\ dbl = FALSE
  /\ fin = "none" /\ worker = "none"
  /\ pc = [t \in Threads |-> "out"] /\ mut = [t \in Threads |-> FALSE]
  /\ ctx = [t \in Threads |-> "managed"] /\ safe = [t \in Threads |-> FALSE]
  /\ root = [t \in Threads |-> FALSE] /\ blk = [t \in Threads |-> FALSE]
  /\ obj = [t \in Threads |-> FALSE] /\ badScan = FALSE

(* ---- rtInitStateWithHeap / rtBuildState ---- *)
InitCas(t) ==
  /\ InitCAS /\ pc[t] = "out" /\ users = 0
  /\ users' = Trans /\ gs' = "building" /\ dbl' = (dbl \/ gs # "none")
  /\ pc' = [pc EXCEPT ![t] = "build"]
  /\ UNCHANGED <<boot, fin, worker, mut, av>>

InitLoad(t) ==
  /\ ~InitCAS /\ pc[t] = "out" /\ users = 0
  /\ pc' = [pc EXCEPT ![t] = "chk"]
  /\ UNCHANGED <<lv, mut, av>>

InitStore(t) ==
  /\ pc[t] = "chk"
  /\ users' = Trans /\ gs' = "building" /\ dbl' = (dbl \/ gs # "none")
  /\ pc' = [pc EXCEPT ![t] = "build"]
  /\ UNCHANGED <<boot, fin, worker, mut, av>>

BuildOk(t) ==
  /\ pc[t] = "build"
  /\ users' = 1 /\ gs' = "up" /\ boot' = t
  /\ mut' = [mut EXCEPT ![t] = TRUE] /\ pc' = [pc EXCEPT ![t] = "home"]
  /\ UNCHANGED <<dbl, fin, worker, av>>

BuildFail(t) ==
  /\ pc[t] = "build"
  /\ users' = 0 /\ gs' = "none" /\ pc' = [pc EXCEPT ![t] = "out"]
  /\ UNCHANGED <<boot, dbl, fin, worker, mut, av>>

(* ---- rtAttachForeign / rtDetachForeign ---- *)
Attach(t) ==
  /\ pc[t] = "out" /\ Retainable
  /\ users' = users + 1
  /\ mut' = [mut EXCEPT ![t] = TRUE] /\ pc' = [pc EXCEPT ![t] = "home"]
  /\ UNCHANGED <<gs, boot, dbl, fin, worker, av>>

Detach(t) ==
  /\ pc[t] = "home" /\ boot # t
  /\ mut' = IF DetachBeforeRelease THEN [mut EXCEPT ![t] = FALSE] ELSE mut
  /\ users' = IF DetachBeforeRelease THEN users ELSE users - 1
  /\ pc' = [pc EXCEPT ![t] = "det"]
  /\ UNCHANGED <<gs, boot, dbl, fin, worker, av>>

Release(t) ==
  /\ pc[t] = "det"
  /\ mut' = [mut EXCEPT ![t] = FALSE]
  /\ users' = IF DetachBeforeRelease THEN users - 1 ELSE users
  /\ pc' = [pc EXCEPT ![t] = "out"]
  /\ UNCHANGED <<gs, boot, dbl, fin, worker, av>>

(* ---- rtApply with an off-heap sret root range around a C2N transition ---- *)
ApplyRegister(t) ==
  /\ pc[t] = "home"
  /\ root' = [root EXCEPT ![t] = RootBeforeCall]
  /\ blk' = [blk EXCEPT ![t] = TRUE] /\ obj' = [obj EXCEPT ![t] = TRUE]
  /\ pc' = [pc EXCEPT ![t] = "c1"]
  /\ UNCHANGED <<lv, mut, ctx, safe, badScan>>

(* rtEnterC2N: save the unwind context, then enter the saferegion. *)
C2NSave(t) ==
  /\ pc[t] = "c1"
  /\ ctx' = IF C2NSavesFirst THEN [ctx EXCEPT ![t] = "native"] ELSE ctx
  /\ safe' = IF C2NSavesFirst THEN safe ELSE [safe EXCEPT ![t] = TRUE]
  /\ pc' = [pc EXCEPT ![t] = "c2"]
  /\ UNCHANGED <<lv, mut, root, blk, obj, badScan>>

C2NEnter(t) ==
  /\ pc[t] = "c2"
  /\ ctx' = [ctx EXCEPT ![t] = "native"] /\ safe' = [safe EXCEPT ![t] = TRUE]
  /\ pc' = [pc EXCEPT ![t] = "c3"]
  /\ UNCHANGED <<lv, mut, root, blk, obj, badScan>>

(* rtLeaveC2N: leave the saferegion, then delete the context. *)
C2NLeave(t) ==
  /\ pc[t] = "c3"
  /\ safe' = [safe EXCEPT ![t] = FALSE] /\ pc' = [pc EXCEPT ![t] = "c4"]
  /\ UNCHANGED <<lv, mut, ctx, root, blk, obj, badScan>>

C2NDelete(t) ==
  /\ pc[t] = "c4"
  /\ ctx' = [ctx EXCEPT ![t] = "managed"] /\ pc' = [pc EXCEPT ![t] = "c5"]
  /\ UNCHANGED <<lv, mut, safe, root, blk, obj, badScan>>

(* The result is boxed by now. rtApply unregisters, then releases the block. *)
ApplyUnregister(t) ==
  /\ pc[t] = "c5"
  /\ root' = IF UnregisterBeforeFree THEN [root EXCEPT ![t] = FALSE] ELSE root
  /\ blk' = IF UnregisterBeforeFree THEN blk ELSE [blk EXCEPT ![t] = FALSE]
  /\ pc' = [pc EXCEPT ![t] = "c6"]
  /\ UNCHANGED <<lv, mut, ctx, safe, obj, badScan>>

ApplyFree(t) ==
  /\ pc[t] = "c6"
  /\ root' = [root EXCEPT ![t] = FALSE] /\ blk' = [blk EXCEPT ![t] = FALSE]
  /\ obj' = [obj EXCEPT ![t] = FALSE] /\ pc' = [pc EXCEPT ![t] = "home"]
  /\ UNCHANGED <<lv, mut, ctx, safe, badScan>>

(* A collection scans each registered range and drops unrooted results. *)
Gc ==
  /\ gs = "up"
  /\ obj' = [t \in Threads |-> obj[t] /\ (root[t] \/ pc[t] = "c6")]
  /\ badScan' = (badScan \/ \E t \in Threads : root[t] /\ ~blk[t])
  /\ UNCHANGED <<lv, pc, mut, ctx, safe, root, blk>>

(* ---- rtApiStateShutdown ---- *)
ShutRetain(t) ==
  /\ pc[t] = "home" /\ Retainable
  /\ users' = users + 1 /\ pc' = [pc EXCEPT ![t] = "sd1"]
  /\ UNCHANGED <<gs, boot, dbl, fin, worker, mut, av>>

ShutCas(t) ==
  /\ pc[t] = "sd1"
  /\ LET ok == /\ (BootOnly => boot = t)
               /\ (ShutdownCasTwo => users = 2) IN
       /\ users' = IF ok THEN Trans ELSE users - 1
       /\ gs' = IF ok THEN "tearing" ELSE gs
       /\ dbl' = (dbl \/ (ok /\ gs # "up"))
       /\ pc' = [pc EXCEPT ![t] = IF ok THEN "sd2" ELSE "home"]
  /\ UNCHANGED <<boot, fin, worker, mut, av>>

ShutDrain(t) ==
  /\ pc[t] = "sd2"
  /\ fin' = IF JoinFinalizer THEN "none" ELSE fin
  /\ worker' = IF StopWorkers THEN "none" ELSE worker
  /\ pc' = [pc EXCEPT ![t] = "sd3"]
  /\ UNCHANGED <<users, gs, boot, dbl, mut, av>>

ShutTear(t) ==
  /\ pc[t] = "sd3"
  /\ users' = 0 /\ gs' = "none" /\ boot' = 0
  /\ mut' = [mut EXCEPT ![t] = FALSE] /\ pc' = [pc EXCEPT ![t] = "out"]
  /\ UNCHANGED <<dbl, fin, worker, av>>

(* rtEnsureFinalizerCarrier retains only while it starts the thread. *)
FinalizerStart ==
  /\ gs = "up" /\ fin = "none" /\ Retainable
  /\ fin' = "run"
  /\ UNCHANGED <<users, gs, boot, dbl, worker, pc, mut, av>>

(* rtWorkerStart binds a mutator and takes no runtime reference. *)
WorkerStart ==
  /\ gs = "up" /\ worker = "none"
  /\ worker' = "run"
  /\ UNCHANGED <<users, gs, boot, dbl, fin, pc, mut, av>>

WorkerExit ==
  /\ worker = "run"
  /\ worker' = "none"
  /\ UNCHANGED <<users, gs, boot, dbl, fin, pc, mut, av>>

Next ==
  \/ \E t \in Threads :
       \/ InitCas(t) \/ InitLoad(t) \/ InitStore(t) \/ BuildOk(t) \/ BuildFail(t)
       \/ Attach(t) \/ Detach(t) \/ Release(t) \/ ApplyRegister(t)
       \/ C2NSave(t) \/ C2NEnter(t) \/ C2NLeave(t) \/ C2NDelete(t)
       \/ ApplyUnregister(t) \/ ApplyFree(t)
       \/ ShutRetain(t) \/ ShutCas(t) \/ ShutDrain(t) \/ ShutTear(t)
  \/ Gc \/ FinalizerStart \/ WorkerStart \/ WorkerExit

Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ users \in 0..9 /\ boot \in 0..2
  /\ gs \in {"none", "building", "up", "tearing"}

NoDoubleLifecycle == ~dbl

ShutdownDrains ==
  gs = "none" => /\ \A t \in Threads : ~mut[t]
                 /\ fin = "none" /\ worker = "none"

RetainCoversMutators ==
  gs = "up" => users >= Cardinality({t \in Threads : mut[t]})

SafeImpliesNativeContext == \A t \in Threads : safe[t] => ctx[t] = "native"

RootPinnedAcrossCall == \A t \in Threads : pc[t] \in InCall => obj[t]

NoFreedRootScan == ~badScan
=============================================================================
