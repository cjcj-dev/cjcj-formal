-------------------------- MODULE SignalStackGuard --------------------------
(* Stack-guard overflow -> StackOverflowError -> unwind -> re-arm, interleaved
   with sysmon preemption, the GC safepoint trap and async signal delivery.

   In cjcj-runtime e319d3de the live guard is a software word, not a page:
   TLD+40 (protectAddr) is compared by prologues and the C2N stub, and TLD+464
   keeps the value to restore.  "Guard page armed" is therefore guard = G.
     Save, Disarm      rtStackGrow / ehThrowStackOverflowStandalone
     ConstructDone     ehRaiseStackOverflowObject (managed raiser, may poll)
     Take              ehTakeStackOverflowObject / the INIT_RETURN boundary
     Transfer          ehPrepareTransfer
     BeginCatch        ehMccPostThrowException
     EndCatch          ehEndCatch
     Poll              rtSafepoint = ehReArmStackGuard + poll + preempt check
     Switch            dispatchSlot + cjtEffectiveGuard
     NotifyA, NotifyB  notifyPendingSignal (pending count, then semaphore)
     DLoad, DCas       takePendingSignal
     DBlock            blockForSignal
   sp abstracts the stack pointer: 2 far above the guard, 1 above it but inside
   the frame that overflowed (large frame), 0 at or below it.
   Assumed: a handler frame has SP strictly above the guard, because its own
   prologue was admitted by the guard check.                                  *)
EXTENDS Naturals, Sequences

CONSTANTS
  MaxSof, MaxReq, MaxSig, MaxNest,
  SharedWord,        \* TRUE: disarming the guard also wipes the preempt request
  PublishToTask,     \* TRUE: sysmon writes the flag of the TLD the task runs on
  SaveIfNonzero,     \* TRUE: a raise with the guard already 0 keeps TLD+464
  RearmOnCatch,      \* TRUE: Transfer, BeginCatch and EndCatch re-arm
  RearmInConstruct,  \* TRUE: Poll and Switch re-arm while the error is built
  SemFirst           \* TRUE: the semaphore is posted before the pending count

VARIABLES
  pc, sp, guard, saved, stack, taskFlag, owed, gc, nsof, nreq,
  pend, sem, npc, dpc, dcur, nsig

vars == <<pc, sp, guard, saved, stack, taskFlag, owed, gc, nsof, nreq,
          pend, sem, npc, dpc, dcur, nsig>>
sigVars == <<pend, sem, npc, dpc, dcur, nsig>>
reqVars == <<taskFlag, owed, gc, nreq>>

G == 1
Managed == {"run", "construct", "handler"}
Rearm(on) == IF on /\ guard = 0 /\ saved # 0 THEN saved ELSE guard

TypeOK ==
  /\ pc \in {"run", "save", "disarm", "construct", "take", "unwind", "land", "handler"}
  /\ sp \in 0..2
  /\ guard \in {0, G}
  /\ saved \in {0, G}
  /\ Len(stack) <= MaxNest
  /\ taskFlag \in BOOLEAN
  /\ owed \in BOOLEAN
  /\ gc \in BOOLEAN
  /\ npc \in {"idle", "second"}
  /\ dpc \in {"load", "cas", "block"}

Init ==
  /\ pc = "run"
  /\ sp = 2
  /\ guard = G
  /\ saved = 0
  /\ stack = <<>>
  /\ taskFlag = FALSE
  /\ owed = FALSE
  /\ gc = FALSE
  /\ nsof = 0
  /\ nreq = 0
  /\ pend = 0
  /\ sem = 0
  /\ npc = "idle"
  /\ dpc = "load"
  /\ dcur = 0
  /\ nsig = 0

(* A prologue finds sp - size below the guard: ordinary code or a handler. *)
Overflow ==
  /\ pc \in {"run", "handler"}
  /\ guard = G
  /\ nsof < MaxSof
  /\ \E s \in 0..1 : sp' = s
  /\ pc' = "save"
  /\ nsof' = nsof + 1
  /\ UNCHANGED <<guard, saved, stack, reqVars, sigVars>>

(* Overflow again while the error is being built.  With the guard armed the
   prologue check fires; with it disarmed only a failed native-call reservation
   raises (ehThrowStackOverflowStandalone with curGuard = 0). *)
NestedOverflow ==
  /\ pc = "construct"
  /\ Len(stack) < MaxNest
  /\ stack' = Append(stack, sp)
  /\ sp' = 0
  /\ pc' = "save"
  /\ UNCHANGED <<guard, saved, nsof, reqVars, sigVars>>

Save ==
  /\ pc = "save"
  /\ saved' = (IF SaveIfNonzero /\ guard = 0 THEN saved ELSE guard)
  /\ pc' = "disarm"
  /\ UNCHANGED <<sp, guard, stack, nsof, reqVars, sigVars>>

Disarm ==
  /\ pc = "disarm"
  /\ guard' = 0
  /\ taskFlag' = (IF SharedWord THEN FALSE ELSE taskFlag)
  /\ pc' = "construct"
  /\ UNCHANGED <<sp, saved, stack, owed, gc, nsof, nreq, sigVars>>

ConstructDone ==
  /\ pc = "construct"
  /\ pc' = "take"
  /\ UNCHANGED <<sp, guard, saved, stack, nsof, reqVars, sigVars>>

(* A nested error unwinds only to the raiser boundary of the outer one, which
   then returns the newer object to its own caller. *)
Take ==
  /\ pc = "take"
  /\ IF Len(stack) = 0
       THEN /\ pc' = "unwind"
            /\ UNCHANGED <<sp, stack>>
       ELSE /\ sp' = stack[Len(stack)]
            /\ stack' = SubSeq(stack, 1, Len(stack) - 1)
            /\ pc' = "take"
  /\ UNCHANGED <<guard, saved, nsof, reqVars, sigVars>>

Transfer ==
  /\ pc = "unwind"
  /\ sp' = 2
  /\ guard' = Rearm(RearmOnCatch)
  /\ pc' = "land"
  /\ UNCHANGED <<saved, stack, nsof, reqVars, sigVars>>

BeginCatch ==
  /\ pc = "land"
  /\ guard' = Rearm(RearmOnCatch)
  /\ pc' = "handler"
  /\ UNCHANGED <<sp, saved, stack, nsof, reqVars, sigVars>>

EndCatch ==
  /\ pc = "handler"
  /\ guard' = Rearm(RearmOnCatch)
  /\ pc' = "run"
  /\ UNCHANGED <<sp, saved, stack, nsof, reqVars, sigVars>>

MayRearm == sp > 0 /\ (pc # "construct" \/ RearmInConstruct)

Poll ==
  /\ pc \in Managed
  /\ gc \/ taskFlag
  /\ guard' = Rearm(MayRearm)
  /\ gc' = FALSE
  /\ taskFlag' = FALSE
  /\ owed' = (IF taskFlag THEN FALSE ELSE owed)
  /\ UNCHANGED <<pc, sp, saved, stack, nsof, nreq, sigVars>>

(* Park and later dispatch of the same task: the guard word is recomputed. *)
Switch ==
  /\ pc \in Managed
  /\ guard' = (IF MayRearm THEN G ELSE 0)
  /\ saved' = G
  /\ UNCHANGED <<pc, sp, stack, nsof, reqVars, sigVars>>

RequestPreempt ==
  /\ nreq < MaxReq
  /\ nreq' = nreq + 1
  /\ owed' = TRUE
  /\ taskFlag' = (IF PublishToTask THEN TRUE ELSE taskFlag)
  /\ UNCHANGED <<pc, sp, guard, saved, stack, gc, nsof, sigVars>>

ArmGc ==
  /\ ~gc
  /\ gc' = TRUE
  /\ UNCHANGED <<pc, sp, guard, saved, stack, taskFlag, owed, nsof, nreq, sigVars>>

NotifyA ==
  /\ npc = "idle"
  /\ nsig < MaxSig
  /\ nsig' = nsig + 1
  /\ npc' = "second"
  /\ pend' = (IF SemFirst THEN pend ELSE pend + 1)
  /\ sem' = (IF SemFirst THEN sem + 1 ELSE sem)
  /\ UNCHANGED <<pc, sp, guard, saved, stack, nsof, reqVars, dpc, dcur>>

NotifyB ==
  /\ npc = "second"
  /\ npc' = "idle"
  /\ pend' = (IF SemFirst THEN pend + 1 ELSE pend)
  /\ sem' = (IF SemFirst THEN sem ELSE sem + 1)
  /\ UNCHANGED <<pc, sp, guard, saved, stack, nsof, reqVars, dpc, dcur, nsig>>

DLoad ==
  /\ dpc = "load"
  /\ dcur' = pend
  /\ dpc' = (IF pend > 0 THEN "cas" ELSE "block")
  /\ UNCHANGED <<pc, sp, guard, saved, stack, nsof, reqVars, pend, sem, npc, nsig>>

DCas ==
  /\ dpc = "cas"
  /\ pend' = (IF pend = dcur THEN pend - 1 ELSE pend)
  /\ dpc' = (IF pend = dcur THEN "load" ELSE "block")
  /\ dcur' = 0
  /\ UNCHANGED <<pc, sp, guard, saved, stack, nsof, reqVars, sem, npc, nsig>>

DBlock ==
  /\ dpc = "block"
  /\ sem > 0
  /\ sem' = sem - 1
  /\ dpc' = "load"
  /\ UNCHANGED <<pc, sp, guard, saved, stack, nsof, reqVars, pend, npc, dcur, nsig>>

Next ==
  \/ Overflow
  \/ NestedOverflow
  \/ Save
  \/ Disarm
  \/ ConstructDone
  \/ Take
  \/ Transfer
  \/ BeginCatch
  \/ EndCatch
  \/ Poll
  \/ Switch
  \/ RequestPreempt
  \/ ArmGc
  \/ NotifyA
  \/ NotifyB
  \/ DLoad
  \/ DCas
  \/ DBlock

Spec == Init /\ [][Next]_vars

(* An unanswered preempt request stays visible in the flag the task polls. *)
PreemptNotLost == owed => taskFlag

(* User code, including a catch handler, never runs with the guard disarmed. *)
GuardRearmed == (pc \in {"run", "handler"}) => (guard = G)

(* However raises nest, a disarmed guard can always be restored, and a nested
   raise is gone by the time user code runs again. *)
NestedSofSane ==
  /\ (guard = 0) => (saved = G)
  /\ (pc \in {"run", "handler", "unwind", "land"}) => (Len(stack) = 0)

(* The guard stays down for the whole construction of the error object. *)
ConstructUnguarded == (pc = "construct") => (guard = 0)

(* The dispatcher never sleeps on a signal that was fully published. *)
SignalNotStranded == (dpc = "block" /\ sem = 0 /\ npc = "idle") => (pend = 0)
=============================================================================
