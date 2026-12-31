---------------------- MODULE LlvmZgcStatepoint ----------------------
EXTENDS Integers, Sequences, FiniteSets, TLC
CONSTANTS
  NumBlocks, NumSlots, SlotSize,
  ElideAcrossSafepoint, DropBase, SkipReload
ASSUME NumBlocks \in 1..6
ASSUME NumSlots \in 1..8
ASSUME SlotSize \in {4, 8}
ASSUME ElideAcrossSafepoint \in BOOLEAN
ASSUME DropBase \in BOOLEAN
ASSUME SkipReload \in BOOLEAN

Blocks == 1..NumBlocks
Slots == 1..NumSlots

VARIABLES
  gc_color, barrier_active, has_safepoint, elided, dominator,
  bdv_status, bdv_base,
  slot_offset, slot_live, spilled, reloaded, pc

vars == <<gc_color, barrier_active, has_safepoint, elided, dominator,
          bdv_status, bdv_base, slot_offset, slot_live, spilled, reloaded, pc>>

TypeOK ==
  /\ gc_color \in {0, 1}
  /\ barrier_active \in [Blocks -> BOOLEAN]
  /\ has_safepoint \in [Blocks -> BOOLEAN]
  /\ elided \in [Blocks -> BOOLEAN]
  /\ dominator \in [Blocks -> 0..NumBlocks]
  /\ bdv_status \in [Slots -> {"Unknown","Base","Conflict"}]
  /\ bdv_base \in [Slots -> 0..NumSlots]
  /\ slot_offset \in [Slots -> Int]
  /\ slot_live \in [Slots -> BOOLEAN]
  /\ spilled \in [Slots -> BOOLEAN]
  /\ reloaded \in [Slots -> BOOLEAN]
  /\ pc \in {"init","barriers","bdv","stackmap","spill","done"}

(* --- Safety invariants (always required, flags do NOT weaken them) --- *)
BarrierElisionSound ==
  \A b \in Blocks :
    elided[b] =>
      /\ dominator[b] # 0
      /\ barrier_active[dominator[b]]
      /\ ~(\E mid \in Blocks :
            mid # b /\ mid # dominator[b] /\
            dominator[b] < mid /\ mid < b /\
            has_safepoint[mid])

BDVLatticeSound ==
  \A s \in Slots :
    /\ (bdv_status[s] = "Conflict" => bdv_base[s] = 0)
    /\ (bdv_status[s] = "Base" => bdv_base[s] # 0)

SlotAlignmentSound ==
  \A s \in Slots :
    slot_live[s] => (slot_offset[s] % SlotSize = 0)

SlotNonOverlap ==
  \A s1, s2 \in Slots :
    (s1 # s2 /\ slot_live[s1] /\ slot_live[s2]) =>
      (slot_offset[s1] # slot_offset[s2])

SpillReloadInvariant ==
  \A s \in Slots :
    reloaded[s] => spilled[s]

Inv ==
  /\ TypeOK
  /\ BarrierElisionSound
  /\ BDVLatticeSound
  /\ SlotAlignmentSound
  /\ SlotNonOverlap
  /\ SpillReloadInvariant

(* --- Initial state --- *)
Init ==
  /\ gc_color = 0
  /\ barrier_active = [b \in Blocks |-> FALSE]
  /\ has_safepoint = [b \in Blocks |-> FALSE]
  /\ elided = [b \in Blocks |-> FALSE]
  /\ dominator = [b \in Blocks |-> 0]
  /\ bdv_status = [s \in Slots |-> "Unknown"]
  /\ bdv_base = [s \in Slots |-> 0]
  /\ slot_offset = [s \in Slots |-> (s - 1) * SlotSize]
  /\ slot_live = [s \in Slots |-> FALSE]
  /\ spilled = [s \in Slots |-> FALSE]
  /\ reloaded = [s \in Slots |-> FALSE]
  /\ pc = "init"

(* --- Transitions --- *)
(* Flags weaken the TRANSITIONS to allow unsound behavior that the
   invariants should then catch. *)

SetupBarriers ==
  /\ pc = "init"
  /\ \E ba \in [Blocks -> BOOLEAN],
        sp \in [Blocks -> BOOLEAN],
        dom \in [Blocks -> 0..NumBlocks] :
     /\ \A b \in Blocks : dom[b] < b
     /\ barrier_active' = ba
     /\ has_safepoint' = sp
     /\ dominator' = dom
     /\ pc' = "barriers"
  /\ UNCHANGED <<gc_color, elided, bdv_status, bdv_base,
                 slot_offset, slot_live, spilled, reloaded>>

ElideBarriers ==
  /\ pc = "barriers"
  /\ \E el \in [Blocks -> BOOLEAN] :
     /\ \A b \in Blocks :
          el[b] =>
            /\ dominator[b] # 0
            /\ barrier_active[dominator[b]]
            \* When ElideAcrossSafepoint=TRUE, skip the safepoint check (unsound)
            /\ (~ElideAcrossSafepoint =>
                ~(\E mid \in Blocks :
                    mid # b /\ mid # dominator[b] /\
                    dominator[b] < mid /\ mid < b /\
                    has_safepoint[mid]))
     /\ elided' = el
  /\ pc' = "bdv"
  /\ UNCHANGED <<gc_color, barrier_active, has_safepoint, dominator,
                 bdv_status, bdv_base, slot_offset, slot_live, spilled, reloaded>>

ComputeBDV ==
  /\ pc = "bdv"
  /\ \E st \in [Slots -> {"Unknown","Base","Conflict"}],
        bs \in [Slots -> 0..NumSlots] :
     /\ \A s \in Slots :
          /\ (st[s] = "Conflict" => bs[s] = 0)
          /\ (st[s] = "Unknown" => bs[s] = 0)
          \* When DropBase=TRUE, allow Base with bs=0 (unsound)
          /\ (~DropBase => (st[s] = "Base" => bs[s] # 0))
     /\ bdv_status' = st
     /\ bdv_base' = bs
  /\ pc' = "stackmap"
  /\ UNCHANGED <<gc_color, barrier_active, has_safepoint, elided, dominator,
                 slot_offset, slot_live, spilled, reloaded>>

SetupStackmap ==
  /\ pc = "stackmap"
  /\ \E off \in [Slots -> {i * SlotSize : i \in 0..(NumSlots - 1)}],
        lv \in [Slots -> BOOLEAN] :
     /\ \A s1, s2 \in Slots :
          (s1 # s2 /\ lv[s1] /\ lv[s2]) => off[s1] # off[s2]
     /\ slot_offset' = off
     /\ slot_live' = lv
  /\ pc' = "spill"
  /\ UNCHANGED <<gc_color, barrier_active, has_safepoint, elided, dominator,
                 bdv_status, bdv_base, spilled, reloaded>>

DoSpillReload ==
  /\ pc = "spill"
  /\ \E sp \in [Slots -> BOOLEAN],
        rl \in [Slots -> BOOLEAN] :
     \* When SkipReload=TRUE, allow reload without spill (unsound)
     /\ (~SkipReload => \A s \in Slots : rl[s] => sp[s])
     /\ spilled' = sp
     /\ reloaded' = rl
  /\ gc_color' = 1 - gc_color
  /\ pc' = "done"
  /\ UNCHANGED <<barrier_active, has_safepoint, elided, dominator,
                 bdv_status, bdv_base, slot_offset, slot_live>>

Terminated ==
  /\ pc = "done"
  /\ UNCHANGED vars

Next == SetupBarriers \/ ElideBarriers \/ ComputeBDV \/ SetupStackmap \/ DoSpillReload \/ Terminated

Spec == Init /\ [][Next]_vars /\ WF_vars(Next)
======================================================================
