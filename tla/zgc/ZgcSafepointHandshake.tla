----------------------- MODULE ZgcSafepointHandshake ------------------------
(* Driver pause (zStopMutators/zResumeMutators) against zMutatorPark/Resume, *)
(* reached through the saferegion hooks rtPark/rtResume; nesting, overflow   *)
(* slab slot, detach/attach; optional syncGcPauseBegin/End gate.             *)
EXTENDS Integers
CONSTANTS MaxRounds, UseDriver, UseSyncGate,
          Recheck,        \* zMutatorResume re-reads the armed words after leaving
          ArmFirst,       \* driver arms before observing
          InnerKeeps,     \* inner leave only decrements depth
          ValueCheck,     \* futex compares ZH_CARRIER_PAUSE
          BalanceDetach   \* syncReleaseCarrier zeroes depth/inSafe
VARIABLES armed, carrier, lock, pause, dpc, dk, rounds, spc, sk, pc, hs, nest, ret, slots
drv == <<armed, carrier, lock, dpc, dk, rounds>>
syn == <<pause, spc, sk>>
mut == <<pc, hs, nest, ret, slots>>
vars == <<drv, syn, mut>>
M == {1, 2}
Free == [tid |-> 0, depth |-> 0, safe |-> 0]
Init == /\ armed = 0 /\ carrier = 0 /\ lock = 0 /\ pause = 0 /\ dk = 1 /\ rounds = 0 /\ sk = 1
        /\ dpc = (IF UseDriver THEN "idle" ELSE "end") /\ spc = (IF UseSyncGate THEN "idle" ELSE "end")
        /\ pc = [m \in M |-> IF UseSyncGate THEN "run" ELSE "off"]
        /\ hs = [m \in M |-> IF UseSyncGate THEN 0 ELSE 1] /\ nest = [m \in M |-> 0] /\ ret = [m \in M |-> "run"]
        /\ slots = [i \in M |-> IF UseSyncGate THEN [Free EXCEPT !.tid = i] ELSE Free]
(* driver *)
DriverStop == dpc = "idle" /\ rounds = MaxRounds /\ dpc' = "end" /\ UNCHANGED <<armed, carrier, lock, dk, rounds, syn, mut>>
LockRegistry == dpc = "idle" /\ rounds < MaxRounds /\ lock = 0 /\ lock' = 1 /\ dk' = 1
  /\ dpc' = (IF ArmFirst THEN "arm" ELSE "observe") /\ UNCHANGED <<armed, carrier, rounds, syn, mut>>
ArmPause == dpc = "arm" /\ armed' = 1 /\ dpc' = "armCarrier" /\ UNCHANGED <<carrier, lock, dk, rounds, syn, mut>>
ArmCarrier == dpc = "armCarrier" /\ carrier' = 1 /\ dpc' = (IF ArmFirst THEN "observe" ELSE "paused")
  /\ UNCHANGED <<armed, lock, dk, rounds, syn, mut>>
ObserveSafe == dpc = "observe" /\ dk \in M /\ hs[dk] = 1 /\ dk' = dk + 1 /\ UNCHANGED <<armed, carrier, lock, dpc, rounds, syn, mut>>
AllObserved == dpc = "observe" /\ dk = 3 /\ dpc' = (IF ArmFirst THEN "paused" ELSE "arm")
  /\ UNCHANGED <<armed, carrier, lock, dk, rounds, syn, mut>>
PauseEnd == dpc = "paused" /\ armed' = 0 /\ dpc' = "disarm" /\ UNCHANGED <<carrier, lock, dk, rounds, syn, mut>>
DisarmCarrier == dpc = "disarm" /\ carrier' = 0 /\ dpc' = "wake" /\ UNCHANGED <<armed, lock, dk, rounds, syn, mut>>
WakeCarriers == dpc = "wake" /\ dpc' = "idle" /\ lock' = 0 /\ rounds' = rounds + 1
  /\ pc' = [m \in M |-> IF pc[m] = "csleep" THEN "wait" ELSE pc[m]] /\ UNCHANGED <<armed, carrier, dk, syn, hs, nest, ret, slots>>
(* syncGcPauseBegin / syncGcPauseEnd *)
SyncPauseBegin == spc = "idle" /\ pause' = 1 /\ spc' = "observe" /\ sk' = 1 /\ UNCHANGED <<drv, mut>>
SyncObserve == spc = "observe" /\ sk \in M /\ (slots[sk].tid = 0 \/ slots[sk].safe = 1) /\ sk' = sk + 1
  /\ UNCHANGED <<pause, spc, drv, mut>>
SyncAllObserved == spc = "observe" /\ sk = 3 /\ spc' = "paused" /\ UNCHANGED <<pause, sk, drv, mut>>
SyncPauseEnd == spc = "paused" /\ pause' = 0 /\ spc' = "wake" /\ UNCHANGED <<sk, drv, mut>>
SyncWakeAll == spc = "wake" /\ spc' = "end" /\ pc' = [m \in M |-> IF pc[m] = "ssleep" THEN "sgate" ELSE pc[m]]
  /\ UNCHANGED <<pause, sk, drv, hs, nest, ret, slots>>
(* mutator *)
Env == UNCHANGED <<drv, syn>>
At(m, p) == pc[m] = p
Go(m, p) == pc' = [pc EXCEPT ![m] = p]
Has(m) == \E i \in M : slots[i].tid = m
Slot(m) == CHOOSE i \in M : slots[i].tid = m
Depth(m) == IF Has(m) THEN slots[Slot(m)].depth ELSE 0
SetD(m, d) == slots' = [slots EXCEPT ![Slot(m)].depth = d]
SetS(m, v) == slots' = [slots EXCEPT ![Slot(m)].safe = v]
SetH(m, v) == hs' = [hs EXCEPT ![m] = v]
SetN(m, v) == nest' = [nest EXCEPT ![m] = v]
SetR(m, v) == ret' = [ret EXCEPT ![m] = v]
Armed == armed = 1 \/ carrier = 1
Attach(m) == At(m, "off") /\ lock = 0 /\ SetH(m, 0) /\ Go(m, "run") /\ Env /\ UNCHANGED <<nest, ret, slots>>
PollPark(m) == At(m, "run") /\ Armed /\ SetH(m, 1) /\ SetR(m, "run") /\ Go(m, "wait") /\ Env /\ UNCHANGED <<nest, slots>>
EnterBegin(m) == At(m, "run") /\ Go(m, "claim") /\ Env /\ UNCHANGED <<hs, nest, ret, slots>>
ClaimOwn(m) == At(m, "claim") /\ Has(m) /\ Go(m, "enter") /\ Env /\ UNCHANGED <<hs, nest, ret, slots>>
ClaimPrimary(m) == At(m, "claim") /\ ~Has(m) /\ slots[1].tid = 0 /\ slots' = [slots EXCEPT ![1].tid = m]
  /\ Go(m, "enter") /\ Env /\ UNCHANGED <<hs, nest, ret>>
ClaimOverflow(m) == At(m, "claim") /\ ~Has(m) /\ slots[1].tid # 0 /\ slots' = [slots EXCEPT ![2].tid = m]
  /\ Go(m, "enter") /\ Env /\ UNCHANGED <<hs, nest, ret>>
EnterPublish(m) == At(m, "enter") /\ Depth(m) = 0 /\ SetS(m, 1) /\ Go(m, "enterDepth") /\ Env /\ UNCHANGED <<hs, nest, ret>>
EnterInherited(m) == At(m, "enter") /\ Depth(m) > 0 /\ SetD(m, Depth(m) + 1) /\ SetN(m, 1) /\ Go(m, "native") /\ Env /\ UNCHANGED <<hs, ret>>
EnterDepth(m) == At(m, "enterDepth") /\ SetD(m, 1) /\ Go(m, "enterHook") /\ Env /\ UNCHANGED <<hs, nest, ret>>
EnterHook(m) == At(m, "enterHook") /\ SetH(m, 1) /\ SetN(m, 1) /\ Go(m, "native") /\ Env /\ UNCHANGED <<ret, slots>>
EnterNested(m) == At(m, "native") /\ nest[m] < 2 /\ SetD(m, Depth(m) + 1) /\ SetN(m, 2) /\ Env /\ UNCHANGED <<pc, hs, ret>>
LeaveInner(m) == At(m, "native") /\ nest[m] = 2 /\ SetN(m, 1) /\ Env /\ UNCHANGED <<pc, ret>>
  /\ IF InnerKeeps THEN SetD(m, IF Depth(m) > 1 THEN Depth(m) - 1 ELSE Depth(m)) /\ hs' = hs
     ELSE slots' = [slots EXCEPT ![Slot(m)].depth = 0, ![Slot(m)].safe = 0] /\ SetH(m, 0)
LeaveOuter(m) == At(m, "native") /\ nest[m] < 2 /\ SetR(m, "leave") /\ Go(m, "wait") /\ Env /\ UNCHANGED <<hs, nest, slots>>
CarrierLoaded(m) == At(m, "wait") /\ carrier = 1 /\ Go(m, "cwait") /\ Env /\ UNCHANGED <<hs, nest, ret, slots>>
Disarmed(m) == At(m, "wait") /\ ~Armed /\ Go(m, "unsafe") /\ Env /\ UNCHANGED <<hs, nest, ret, slots>>
CarrierSleep(m) == At(m, "cwait") /\ (carrier = 1 \/ ~ValueCheck) /\ Go(m, "csleep") /\ Env /\ UNCHANGED <<hs, nest, ret, slots>>
CarrierStale(m) == At(m, "cwait") /\ carrier = 0 /\ ValueCheck /\ Go(m, "wait") /\ Env /\ UNCHANGED <<hs, nest, ret, slots>>
LeaveSafe(m) == At(m, "unsafe") /\ SetH(m, 0) /\ Go(m, "recheck") /\ Env /\ UNCHANGED <<nest, ret, slots>>
Reenter(m) == At(m, "recheck") /\ Recheck /\ Armed /\ SetH(m, 1) /\ Go(m, "wait") /\ Env /\ UNCHANGED <<nest, ret, slots>>
Resumed(m) == At(m, "recheck") /\ ~(Recheck /\ Armed) /\ Go(m, IF ret[m] = "run" THEN "run" ELSE "sgate")
  /\ Env /\ UNCHANGED <<hs, nest, ret, slots>>
GateUnsafe(m) == At(m, "sgate") /\ SetS(m, 0) /\ Go(m, "scheck") /\ Env /\ UNCHANGED <<hs, nest, ret>>
GateLoad(m) == At(m, "scheck") /\ Go(m, IF pause = 1 THEN "sback" ELSE "leaveDepth") /\ Env /\ UNCHANGED <<hs, nest, ret, slots>>
GateBack(m) == At(m, "sback") /\ SetS(m, 1) /\ Go(m, "sfutex") /\ Env /\ UNCHANGED <<hs, nest, ret>>
GateSleep(m) == At(m, "sfutex") /\ pause = 1 /\ Go(m, "ssleep") /\ Env /\ UNCHANGED <<hs, nest, ret, slots>>
GateStale(m) == At(m, "sfutex") /\ pause = 0 /\ Go(m, "sgate") /\ Env /\ UNCHANGED <<hs, nest, ret, slots>>
LeaveDepth(m) == At(m, "leaveDepth") /\ SetD(m, 0) /\ SetN(m, 0) /\ SetR(m, "run") /\ Go(m, "run") /\ Env /\ UNCHANGED hs
DetachActive(m) == ~UseSyncGate /\ At(m, "run") /\ Go(m, "park") /\ Env /\ UNCHANGED <<hs, nest, ret>>
  /\ slots' = [i \in M |-> IF slots[i].tid = m THEN [slots[i] EXCEPT !.tid = 0] ELSE slots[i]]
DetachBalance(m) == ~UseSyncGate /\ At(m, "native") /\ SetN(m, 0) /\ Go(m, "park") /\ Env /\ UNCHANGED <<hs, ret>>
  /\ slots' = [slots EXCEPT ![Slot(m)] = IF BalanceDetach THEN Free ELSE [@ EXCEPT !.tid = 0]]
DetachPark(m) == At(m, "park") /\ SetH(m, 1) /\ Go(m, "retire") /\ Env /\ UNCHANGED <<nest, ret, slots>>
DetachDone(m) == At(m, "retire") /\ lock = 0 /\ Go(m, "off") /\ Env /\ UNCHANGED <<hs, nest, ret, slots>>

Next == \/ DriverStop \/ LockRegistry \/ ArmPause \/ ArmCarrier \/ ObserveSafe \/ AllObserved \/ PauseEnd \/ DisarmCarrier
  \/ WakeCarriers \/ SyncPauseBegin \/ SyncObserve \/ SyncAllObserved \/ SyncPauseEnd \/ SyncWakeAll
  \/ \E m \in M : \/ Attach(m) \/ PollPark(m) \/ EnterBegin(m) \/ ClaimOwn(m) \/ ClaimPrimary(m) \/ ClaimOverflow(m)
       \/ EnterPublish(m) \/ EnterInherited(m) \/ EnterDepth(m) \/ EnterHook(m) \/ EnterNested(m) \/ LeaveInner(m)
       \/ LeaveOuter(m) \/ CarrierLoaded(m) \/ Disarmed(m) \/ CarrierSleep(m) \/ CarrierStale(m) \/ LeaveSafe(m)
       \/ Reenter(m) \/ Resumed(m) \/ GateUnsafe(m) \/ GateLoad(m) \/ GateBack(m) \/ GateSleep(m) \/ GateStale(m)
       \/ LeaveDepth(m) \/ DetachActive(m) \/ DetachBalance(m) \/ DetachPark(m) \/ DetachDone(m)

HandshakeSound == (dpc = "paused" \/ spc = "paused") => \A m \in M : pc[m] # "run"
NestedLeaveSafe == \A m \in M : pc[m] = "native" => hs[m] = 1 /\ \E i \in M : slots[i] = [tid |-> m, depth |-> nest[m], safe |-> 1]
FreeSlotClean == \A i \in M : slots[i].tid = 0 => slots[i] = Free
NoLostWakeup == \A m \in M : /\ pc[m] = "csleep" => carrier = 1 \/ dpc = "wake"
                             /\ pc[m] = "ssleep" => pause = 1 \/ spc = "wake"
=============================================================================
