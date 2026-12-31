--------------------------- MODULE EhSignalUnwind ---------------------------
(* Fault -> throw -> ehPrepareTransfer walk -> pad / N2C boundary / abort.    *)
(* Frames are 1 (throw site) .. N (outermost). For StackOverflowError the     *)
(* frames with index >= g have context.SP > savedGuard (TLD+464).             *)
(* The null/div signal stage is the INTENDED protocol: see AUDIT.md, the      *)
(* Cangjie sources contain no caller that turns SIGSEGV/SIGFPE into a throw.  *)
EXTENDS Integers
CONSTANTS N, MaxGc, MaxRethrow,
          BugSkipRearm, BugEarlyRearm, BugMissN2C, BugDropRoot,
          InitRearm          \* FALSE = eh_api.cj ehCallInitializer as written
VARIABLES phase, stack, g, fault, pos, guard, saved, slot, mref, obj, sofp, gc, rt, seen
vars == <<phase, stack, g, fault, pos, guard, saved, slot, mref, obj, sofp, gc, rt, seen>>

None == -1
Kinds == {"plain", "cleanup", "catch", "init", "apply", "unmapped"}
Faults == {"null", "div", "sof"}
Terminal == {"done", "swallowed", "abort"}

Init == /\ phase = "run" /\ stack \in [1..N -> Kinds] /\ fault \in Faults
        /\ g \in (IF fault = "sof" THEN 1..(N+1) ELSE {1})
        /\ pos = 1 /\ guard = "armed" /\ saved = FALSE
        /\ slot = None /\ mref = None /\ obj = 0 /\ sofp = FALSE
        /\ gc = 0 /\ rt = 0 /\ seen = {}

Rearm == IF /\ guard = "off" /\ saved /\ ~BugSkipRearm
            /\ (pos >= g \/ BugEarlyRearm)
         THEN "armed" ELSE guard

Trap == /\ phase = "run" /\ fault # "sof" /\ phase' = "sigframe"
        /\ UNCHANGED <<stack, g, fault, pos, guard, saved, slot, mref, obj, sofp, gc, rt, seen>>
SigReturn == /\ phase = "sigframe" /\ phase' = "construct"
             /\ UNCHANGED <<stack, g, fault, pos, guard, saved, slot, mref, obj, sofp, gc, rt, seen>>
\* rtStackGrow / ehThrowStackOverflowStandalone: save guard, then disarm.
Grow == /\ phase = "run" /\ fault = "sof" /\ phase' = "construct"
        /\ saved' = TRUE /\ guard' = "off"
        /\ UNCHANGED <<stack, g, fault, pos, slot, mref, obj, sofp, gc, rt, seen>>
Construct == /\ phase = "construct" /\ phase' = "throw" /\ slot' = obj
             /\ sofp' = (fault = "sof")
             /\ UNCHANGED <<stack, g, fault, pos, guard, saved, mref, obj, gc, rt, seen>>
Enter == /\ phase = "throw" /\ phase' = "walk" /\ sofp' = FALSE
         /\ UNCHANGED <<stack, g, fault, pos, guard, saved, slot, mref, obj, gc, rt, seen>>
WalkOn == /\ pos' = pos + 1 /\ UNCHANGED <<phase, guard, seen>>
Walk == /\ phase = "walk"
        /\ IF pos > N THEN phase' = "abort" /\ UNCHANGED <<pos, guard, seen>>
           ELSE CASE stack[pos] \in {"init", "apply"} ->
                       IF BugMissN2C THEN WalkOn
                       ELSE phase' = "boundary" /\ UNCHANGED <<pos, guard, seen>>
                  [] stack[pos] = "unmapped" -> phase' = "abort" /\ UNCHANGED <<pos, guard, seen>>
                  [] stack[pos] = "plain" -> WalkOn
                  [] stack[pos] \in {"cleanup", "catch"} ->
                       /\ phase' = stack[pos] /\ guard' = Rearm
                       /\ seen' = seen \cup {pos} /\ UNCHANGED pos
        /\ UNCHANGED <<stack, g, fault, saved, slot, mref, obj, sofp, gc, rt>>
Resume == /\ phase = "cleanup" /\ phase' = "throw" /\ pos' = pos + 1
          /\ UNCHANGED <<stack, g, fault, guard, saved, slot, mref, obj, sofp, gc, rt, seen>>
\* ehMccPostThrowException: clear wrapper, re-arm, hand the object to the handler.
BeginCatch == /\ phase = "catch" /\ phase' = "handler"
              /\ mref' = slot /\ slot' = None /\ guard' = Rearm
              /\ UNCHANGED <<stack, g, fault, pos, saved, obj, sofp, gc, rt, seen>>
HandlerDone == /\ phase = "handler" /\ phase' = "done"
               /\ UNCHANGED <<stack, g, fault, pos, guard, saved, slot, mref, obj, sofp, gc, rt, seen>>
Rethrow == /\ phase = "handler" /\ rt < MaxRethrow /\ phase' = "throw"
           /\ slot' = mref /\ mref' = None /\ pos' = pos + 1 /\ rt' = rt + 1
           /\ UNCHANGED <<stack, g, fault, guard, saved, obj, sofp, gc, seen>>
\* ehCallInitializer: clears the wrapper and returns 1.
InitBoundary == /\ phase = "boundary" /\ stack[pos] = "init" /\ phase' = "swallowed"
                /\ slot' = None /\ guard' = (IF InitRearm THEN Rearm ELSE guard)
                /\ UNCHANGED <<stack, g, fault, pos, saved, mref, obj, sofp, gc, rt, seen>>
\* ehLeaveApplyBoundary, then rtApply rethrows through ehArmRethrowC2R.
ApplyBoundary == /\ phase = "boundary" /\ stack[pos] = "apply" /\ phase' = "escaped"
                 /\ mref' = slot /\ slot' = None
                 /\ UNCHANGED <<stack, g, fault, pos, guard, saved, obj, sofp, gc, rt, seen>>
ApplyRethrow == /\ phase = "escaped" /\ phase' = "throw"
                /\ slot' = mref /\ mref' = None /\ pos' = pos + 1
                /\ UNCHANGED <<stack, g, fault, guard, saved, obj, sofp, gc, rt, seen>>
\* Moving GC at a safepoint; EH slot is visited by zVisitEhTableRoots.
Gc == /\ phase \in {"cleanup", "catch", "handler", "escaped"} /\ gc < MaxGc
      /\ gc' = gc + 1 /\ obj' = 1 - obj
      /\ slot' = (IF slot = None \/ BugDropRoot THEN slot ELSE 1 - obj)
      /\ mref' = (IF mref = None THEN None ELSE 1 - obj)
      /\ UNCHANGED <<phase, stack, g, fault, pos, guard, saved, sofp, rt, seen>>
Stop == phase \in Terminal /\ UNCHANGED vars

Next == Trap \/ SigReturn \/ Grow \/ Construct \/ Enter \/ Walk \/ Resume
        \/ BeginCatch \/ HandlerDone \/ Rethrow \/ InitBoundary
        \/ ApplyBoundary \/ ApplyRethrow \/ Gc \/ Stop
Spec == Init /\ [][Next]_vars

TypeOK == /\ guard \in {"armed", "off"} /\ slot \in {None, 0, 1} /\ mref \in {None, 0, 1}
          /\ pos \in 1..(N+1) /\ seen \subseteq 1..N
ExceptionPreserved ==
  /\ phase \in {"throw", "walk", "cleanup", "catch", "boundary", "abort"} => slot = obj
  /\ phase \in {"handler", "escaped", "done"} => mref = obj
GuardRestoredAtPad ==
  (saved /\ pos >= g /\ phase \in {"cleanup", "catch", "handler", "done"}) => guard = "armed"
GuardNotRestoredEarly == (saved /\ pos < g) => guard = "off"
GuardOffOnlyForSof == guard = "off" => (saved /\ fault = "sof")
\* An init boundary is final; an apply boundary is only passed by its own rethrow.
BoundaryStops == /\ \A j \in 1..N : (j < pos /\ stack[j] = "init") => FALSE
                 /\ phase = "abort" => \/ pos > N \/ stack[pos] = "unmapped"
NoMissedPad == \A j \in 1..N : (j < pos /\ stack[j] \in {"cleanup", "catch"}) => j \in seen
SofPendingConsumed == sofp => (phase = "throw" /\ pos = 1 /\ rt = 0)
\* Not satisfied by ehCallInitializer itself: [FIND] 1. rtSafepoint (not modeled)
\* re-arms later, so the violation is a window, not a permanent loss.
GuardRestoredAfterInit == (phase = "swallowed" /\ saved /\ pos >= g) => guard = "armed"
=============================================================================
