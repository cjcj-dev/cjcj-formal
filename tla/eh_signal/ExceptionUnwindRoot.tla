------------------------- MODULE ExceptionUnwindRoot -------------------------
(* Visibility of an in-flight exception to the collector from throw to catch,
   through cleanup pads, nested throws and rethrow, plus the unwind cursor.

   cjcj-runtime e319d3de, standalone path:
     Throw, Rethrow    CJ_MCC_ThrowException: the reference is only in registers
     Record            ehPrepareTransfer / ehRecordThrow: EX_REF := exception
     WalkStep, Land    the frame loop of ehPrepareTransfer
     PostThrow         ehMccPostThrowException: read EX_REF, ehClearWrapper
     Spill             generated pad code stores the result in its own frame
     ImplicitRaise,
     RaiserDone, Take  ehImplicitObject, ehTakeStackOverflowObject
     InnerThrow ..     an exception raised and handled inside a finally body
     Gc                zVisitEhTableRoots (EX_REF) and the stack scan; both run
                       with the mutators stopped, hence one atomic step
   fin holds the exceptions kept by active finally bodies in managed stack
   slots.  owed is a ghost: exceptions thrown and not yet caught, replaced by an
   escaping newer one, or dropped with the process.  Frame 1 is the innermost;
   Depth + 1 is the end of the stack.  link is the saved frame-pointer chain and
   may contain one corrupt back edge.                                         *)
EXTENDS Naturals, Sequences

CONSTANTS
  Depth, MaxEx,
  DrainAtPad,     \* TRUE: a cleanup pad moves EX_REF to its frame first
  ClearOnCatch,   \* TRUE: PostThrow zeroes EX_REF
  PollInRuntime,  \* TRUE: runtime code holding only a raw reference may stop
  CheckMonotone   \* TRUE: the walk rejects a caller frame that is not higher

VARIABLES pc, cur, slot, fin, top, cursor, prevc, pad, link, owed, freed, nex

vars == <<pc, cur, slot, fin, top, cursor, prevc, pad, link, owed, freed, nex>>

Frames == 1..Depth
Links == {[f \in Frames |-> f + 1]} \cup
         {[f \in Frames |-> IF f = b THEN 1 ELSE f + 1] : b \in Frames}
Roots == {slot} \cup {fin[i] : i \in 1..Len(fin)}
RawHeld == IF pc \in {"throwing", "held", "raised"} THEN {cur} ELSE {}
AtSafepoint == \/ pc \in {"run", "cleanup", "raiser", "term"}
               \/ PollInRuntime /\ pc \in {"throwing", "held", "raised"}
LastFin == IF Len(fin) = 0 THEN 0 ELSE fin[Len(fin)]

TypeOK ==
  /\ pc \in {"run", "throwing", "walk", "land", "held", "cleanup", "raiser",
             "raised", "inner", "term", "done"}
  /\ cur \in 0..MaxEx
  /\ slot \in 0..MaxEx
  /\ Len(fin) <= 2
  /\ top \in 1..(Depth + 1)
  /\ cursor \in 0..(Depth + 1)
  /\ nex \in 0..MaxEx

Init ==
  /\ pc = "run"
  /\ cur = 0
  /\ slot = 0
  /\ fin = <<>>
  /\ top = 1
  /\ cursor = 0
  /\ prevc = 0
  /\ pad \in [Frames -> {"none", "cleanup", "catch"}]
  /\ link \in Links
  /\ owed = {}
  /\ freed = {}
  /\ nex = 0

(* A throw that leaves the current frame replaces whatever was in flight. *)
Throw ==
  /\ pc \in {"run", "cleanup"}
  /\ nex < MaxEx
  /\ nex' = nex + 1
  /\ cur' = nex + 1
  /\ owed' = {nex + 1}
  /\ fin' = <<>>
  /\ pc' = "throwing"
  /\ UNCHANGED <<slot, top, cursor, prevc, pad, link, freed>>

ImplicitRaise ==
  /\ pc \in {"run", "cleanup"}
  /\ nex < MaxEx
  /\ slot' = 0
  /\ pc' = "raiser"
  /\ UNCHANGED <<cur, fin, top, cursor, prevc, pad, link, owed, freed, nex>>

RaiserDone ==
  /\ pc = "raiser"
  /\ nex' = nex + 1
  /\ cur' = nex + 1
  /\ slot' = nex + 1
  /\ owed' = owed \cup {nex + 1}
  /\ pc' = "raised"
  /\ UNCHANGED <<fin, top, cursor, prevc, pad, link, freed>>

Take ==
  /\ pc = "raised"
  /\ slot' = 0
  /\ owed' = {cur}
  /\ fin' = <<>>
  /\ pc' = "throwing"
  /\ UNCHANGED <<cur, top, cursor, prevc, pad, link, freed, nex>>

Record ==
  /\ pc = "throwing"
  /\ slot' = cur
  /\ cur' = 0
  /\ cursor' = top
  /\ prevc' = 0
  /\ pc' = "walk"
  /\ UNCHANGED <<fin, top, pad, link, owed, freed, nex>>

WalkStep ==
  /\ pc = "walk"
  /\ cursor <= Depth
  /\ pad[cursor] = "none"
  /\ IF CheckMonotone /\ link[cursor] <= cursor
       THEN /\ pc' = "term"
            /\ UNCHANGED <<cursor, prevc>>
       ELSE /\ cursor' = link[cursor]
            /\ prevc' = cursor
            /\ pc' = "walk"
  /\ UNCHANGED <<cur, slot, fin, top, pad, link, owed, freed, nex>>

Uncaught ==
  /\ pc = "walk"
  /\ cursor = Depth + 1
  /\ pc' = "term"
  /\ UNCHANGED <<cur, slot, fin, top, cursor, prevc, pad, link, owed, freed, nex>>

Land ==
  /\ pc = "walk"
  /\ cursor <= Depth
  /\ pad[cursor] # "none"
  /\ pc' = "land"
  /\ UNCHANGED <<cur, slot, fin, top, cursor, prevc, pad, link, owed, freed, nex>>

PostThrow ==
  /\ pc = "land"
  /\ IF pad[cursor] = "cleanup" /\ ~DrainAtPad
       THEN /\ pc' = "cleanup"
            /\ fin' = <<0>>
            /\ top' = cursor + 1
            /\ UNCHANGED <<cur, slot>>
       ELSE /\ pc' = "held"
            /\ cur' = slot
            /\ slot' = (IF ClearOnCatch THEN 0 ELSE slot)
            /\ UNCHANGED <<fin, top>>
  /\ UNCHANGED <<cursor, prevc, pad, link, owed, freed, nex>>

Spill ==
  /\ pc = "held"
  /\ top' = cursor + 1
  /\ IF pad[cursor] = "cleanup"
       THEN /\ pc' = "cleanup"
            /\ fin' = <<cur>>
            /\ UNCHANGED owed
       ELSE /\ pc' = "run"
            /\ fin' = <<>>
            /\ owed' = owed \ {cur}
  /\ cur' = 0
  /\ UNCHANGED <<slot, cursor, prevc, pad, link, freed, nex>>

(* A callee of the finally body throws and reaches a pad of its own. *)
InnerThrow ==
  /\ pc = "cleanup"
  /\ nex < MaxEx
  /\ nex' = nex + 1
  /\ slot' = nex + 1
  /\ owed' = owed \cup {nex + 1}
  /\ pc' = "inner"
  /\ UNCHANGED <<cur, fin, top, cursor, prevc, pad, link, freed>>

InnerCatch ==
  /\ pc = "inner"
  /\ owed' = owed \ {slot}
  /\ slot' = (IF ClearOnCatch THEN 0 ELSE slot)
  /\ pc' = "cleanup"
  /\ UNCHANGED <<cur, fin, top, cursor, prevc, pad, link, freed, nex>>

InnerFinally ==
  /\ pc = "inner"
  /\ Len(fin) < 2
  /\ fin' = Append(fin, slot)
  /\ slot' = (IF ClearOnCatch THEN 0 ELSE slot)
  /\ pc' = "cleanup"
  /\ UNCHANGED <<cur, top, cursor, prevc, pad, link, owed, freed, nex>>

(* The inner finally rethrows into a catch still inside the outer finally. *)
InnerDone ==
  /\ pc = "cleanup"
  /\ Len(fin) = 2
  /\ owed' = owed \ {LastFin}
  /\ fin' = SubSeq(fin, 1, 1)
  /\ UNCHANGED <<pc, cur, slot, top, cursor, prevc, pad, link, freed, nex>>

Rethrow ==
  /\ pc = "cleanup"
  /\ cur' = (IF LastFin = 0 THEN slot ELSE LastFin)
  /\ owed' = {IF LastFin = 0 THEN slot ELSE LastFin}
  /\ fin' = <<>>
  /\ pc' = "throwing"
  /\ UNCHANGED <<slot, top, cursor, prevc, pad, link, freed, nex>>

(* Whatever is still owed but not reachable from a root is reclaimed or moved. *)
Gc ==
  /\ AtSafepoint
  /\ freed' = freed \cup (owed \ Roots)
  /\ UNCHANGED <<pc, cur, slot, fin, top, cursor, prevc, pad, link, owed, nex>>

Finish ==
  /\ pc = "run"
  /\ pc' = "done"
  /\ UNCHANGED <<cur, slot, fin, top, cursor, prevc, pad, link, owed, freed, nex>>

Next ==
  \/ Throw
  \/ ImplicitRaise
  \/ RaiserDone
  \/ Take
  \/ Record
  \/ WalkStep
  \/ Uncaught
  \/ Land
  \/ PostThrow
  \/ Spill
  \/ InnerThrow
  \/ InnerCatch
  \/ InnerFinally
  \/ InnerDone
  \/ Rethrow
  \/ Gc
  \/ Finish

Spec == Init /\ [][Next]_vars

(* At every point where the collector can run, all owed exceptions are roots. *)
RootVisible == AtSafepoint => (owed \subseteq Roots)

InflightAlive == owed \cap freed = {}

(* No owed exception is ever without a holder, safepoint or not: a nested throw
   in a finally body cannot overwrite the only reference to the outer one. *)
OuterNotOrphaned == owed \subseteq (Roots \cup RawHeld)

(* EX_REF is empty while user code runs, so it neither leaks a caught object
   nor makes ehCallInitializer refuse to run. *)
SlotClean == (pc \in {"run", "cleanup", "raiser", "done"}) => (slot = 0)

(* The cursor only moves outwards, so a walk takes at most Depth steps. *)
CursorMonotone == (pc \in {"walk", "land"}) => (cursor > prevc)
=============================================================================
