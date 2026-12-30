------------------------- MODULE WasmJspiSuspendEh -------------------------
(***************************************************************************)
(* JSPI suspend/resume, exception hand-off and WASI P3 waiter lifecycle of *)
(* packages/rt_wasm/wasm_eh_reactor_jspi.cj, asm/wasm_eh_jspi.cj,          *)
(* wasm_threads.cj (context switch) and wasm_wasip3.cj (cjcj-runtime).     *)
(*                                                                         *)
(* Contexts: 0 = the worker's local (host) context, 1..2 = JSPI fibers     *)
(* (cjw_jspi_entry), 3 = a scheduler task context (runTask) that suspends  *)
(* through the legacy cjw_jspi_call path.  Mapping to the source:          *)
(*   active      WORKER_CONTEXT            rootTop    WORKER_ROOT          *)
(*   exc[c]      CjwExecContext.inFlightException (+16)                    *)
(*   parkedTop   CjwExecContext.parkedTop (CjwTaskScope.parentTop for 0)   *)
(*   reg         contexts linked in g_contextsHead                         *)
(*   recExc/recTop   CjwJspiSuspension.inFlightException / rootTop         *)
(*   mode[c]     "fly" while a Wasm exception unwinds c's frames           *)
(*   waiters, wready, pending, joined   g_p3Waiters, CjwP3Waiter.ready,    *)
(*               g_p3Pending, waitable-set membership                      *)
(*   want, depth ghosts: exception / shadow depth each task must observe   *)
(* Shadow chains are abstracted to their depth.  Assumption: one in-flight *)
(* exception per context at a time (no throw over an unfinished catch in   *)
(* the host).  Fibers are entered and resumed from the host context.       *)
(* Negative controls (set FALSE): SwitchSavesRootTop -> UnwindOwnFrames,   *)
(* UnwindMovesException -> ContextIsolation, UnregisterOnDestroy ->        *)
(* NoLeakedTaskState, CancelOnUnwind -> P3NoLeak.                          *)
(* LegacyExitMovesExc = TRUE is the intended protocol.  FALSE transcribes  *)
(* jspiExitSuspend/finishImportThunk at HEAD e319d3de; it violates         *)
(* ContextIsolation IF a managed exception crosses the import of a task    *)
(* in cjw_jspi_call.  Production reachability is unverified: see the       *)
(* [FIND] candidates in bfs_rt_wasm_gc.py.                                 *)
(***************************************************************************)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS MaxTop, SwitchSavesRootTop, UnwindMovesException,
          UnregisterOnDestroy, CancelOnUnwind, LegacyExitMovesExc

VARIABLES active, st, exc, parkedTop, rootTop, reg, mode,
          leg, recExc, recTop, want, depth, waiters, wready, pending, joined

vars == <<active, st, exc, parkedTop, rootTop, reg, mode,
          leg, recExc, recTop, want, depth, waiters, wready, pending, joined>>
p3Vars  == <<waiters, wready, pending, joined>>
recVars == <<leg, recExc, recTop>>

Ctx == 0..3
Fibers == {1, 2}
Task == 3
Tasks == Fibers \cup {Task}
ImportExc == 5
Rng(s) == {s[i] : i \in DOMAIN s}
Idle == leg = "none" /\ waiters = <<>>
HostRuns == active = 0 /\ mode[0] = "run"

Init ==
  /\ active = 0 /\ st = [t \in Tasks |-> "none"]
  /\ exc = [c \in Ctx |-> 0] /\ parkedTop = [c \in Ctx |-> 0]
  /\ rootTop = 0 /\ reg = {0} /\ mode = [c \in Ctx |-> "run"]
  /\ leg = "none" /\ recExc = 0 /\ recTop = 0
  /\ want = [c \in Ctx |-> 0] /\ depth = [c \in Ctx |-> 0]
  /\ waiters = <<>> /\ wready = [w \in {1, 2} |-> FALSE]
  /\ pending = 0 /\ joined = {}

(* cjw_switch_context(next, false) *)
Switch(next) ==
  /\ parkedTop' = [parkedTop EXCEPT
       ![active] = IF SwitchSavesRootTop THEN rootTop ELSE 0, ![next] = 0]
  /\ rootTop' = parkedTop[next]
  /\ active' = next

(* ---- code running in the active context -------------------------------- *)
Push ==
  /\ Idle /\ mode[active] = "run" /\ rootTop < MaxTop
  /\ rootTop' = rootTop + 1
  /\ depth' = [depth EXCEPT ![active] = @ + 1]
  /\ UNCHANGED <<active, st, exc, parkedTop, reg, mode, recVars, want, p3Vars>>

Pop ==
  /\ Idle /\ mode[active] = "run" /\ rootTop > 0 /\ depth[active] > 0
  /\ rootTop' = rootTop - 1
  /\ depth' = [depth EXCEPT ![active] = @ - 1]
  /\ UNCHANGED <<active, st, exc, parkedTop, reg, mode, recVars, want, p3Vars>>

Throw ==
  /\ Idle /\ mode[active] = "run" /\ exc[active] = 0
  /\ exc' = [exc EXCEPT ![active] = active + 1]
  /\ want' = [want EXCEPT ![active] = active + 1]
  /\ mode' = [mode EXCEPT ![active] = "fly"]
  /\ UNCHANGED <<active, st, parkedTop, rootTop, reg, recVars, depth, p3Vars>>

Catch ==
  /\ Idle /\ mode[active] = "fly"
  /\ mode' = [mode EXCEPT ![active] = "run"]
  /\ rootTop' = 0 /\ depth' = [depth EXCEPT ![active] = 0]
  /\ UNCHANGED <<active, st, exc, parkedTop, reg, recVars, want, p3Vars>>

EndCatch ==
  /\ Idle /\ mode[active] = "run" /\ exc[active] # 0
  /\ exc' = [exc EXCEPT ![active] = 0]
  /\ want' = [want EXCEPT ![active] = 0]
  /\ UNCHANGED <<active, st, parkedTop, rootTop, reg, mode, recVars, depth, p3Vars>>

(* ---- cjw_fiber_create / runTask, suspend, resume, destroy -------------- *)
Start(t) ==
  /\ Idle /\ HostRuns /\ st[t] = "none"
  /\ t = Task => exc[0] = 0
  /\ Switch(t) /\ st' = [st EXCEPT ![t] = "running"] /\ reg' = reg \cup {t}
  /\ UNCHANGED <<exc, mode, recVars, want, depth, p3Vars>>
StartTask == \E t \in Tasks : Start(t)

SuspendFiber ==
  /\ Idle /\ active \in Fibers /\ mode[active] = "run"
  /\ Switch(0) /\ st' = [st EXCEPT ![active] = "suspended"]
  /\ UNCHANGED <<exc, reg, mode, recVars, want, depth, p3Vars>>

ResumeFiber ==
  /\ Idle /\ HostRuns
  /\ \E f \in Fibers : /\ st[f] = "suspended" /\ Switch(f)
                       /\ st' = [st EXCEPT ![f] = "running"]
  /\ UNCHANGED <<exc, reg, mode, recVars, want, depth, p3Vars>>

(* The import threw on the host: cjw_fiber_resume_unwind.                  *)
ResumeFiberUnwind ==
  /\ Idle /\ HostRuns /\ exc[0] = 0
  /\ \E f \in Fibers :
       /\ st[f] = "suspended" /\ Switch(f)
       /\ st' = [st EXCEPT ![f] = "running"]
       /\ exc' = IF UnwindMovesException THEN [exc EXCEPT ![f] = ImportExc]
                 ELSE [exc EXCEPT ![0] = ImportExc]
       /\ want' = [want EXCEPT ![f] = ImportExc]
       /\ mode' = [mode EXCEPT ![f] = "fly"]
  /\ UNCHANGED <<reg, recVars, depth, p3Vars>>

Finish ==
  /\ rootTop' = parkedTop[0] /\ parkedTop' = [parkedTop EXCEPT ![0] = 0]
  /\ active' = 0 /\ st' = [st EXCEPT ![active] = "done"]
  /\ reg' = IF UnregisterOnDestroy THEN reg \ {active} ELSE reg

CompleteTask ==
  /\ Idle /\ active # 0 /\ mode[active] = "run" /\ exc[active] = 0
  /\ rootTop = 0 /\ depth[active] = 0
  /\ Finish
  /\ UNCHANGED <<exc, mode, recVars, want, depth, p3Vars>>

DestroyUnwind ==
  /\ Idle /\ active # 0 /\ mode[active] = "fly" /\ exc[0] = 0
  /\ Finish
  /\ exc' = [exc EXCEPT ![0] = exc[active], ![active] = 0]
  /\ want' = [want EXCEPT ![0] = want[active], ![active] = 0]
  /\ mode' = [mode EXCEPT ![0] = "fly", ![active] = "run"]
  /\ depth' = [depth EXCEPT ![active] = 0]
  /\ UNCHANGED <<recVars, p3Vars>>

(* ---- cjw_jspi_call: jspiEnterSuspend / jspiExitSuspend ----------------- *)
LegacySuspend ==
  /\ Idle /\ active = Task /\ mode[Task] = "run"
  /\ leg' = "susp" /\ recExc' = exc[Task] /\ recTop' = rootTop
  /\ exc' = [exc EXCEPT ![Task] = 0] /\ rootTop' = 0 /\ active' = 0
  /\ st' = [st EXCEPT ![Task] = "suspended"]
  /\ UNCHANGED <<parkedTop, reg, mode, want, depth, p3Vars>>

LegacyLeave ==
  /\ leg = "susp" /\ leg' = "none" /\ recExc' = 0 /\ recTop' = 0
  /\ rootTop' = recTop /\ active' = Task
  /\ st' = [st EXCEPT ![Task] = "running"]

LegacyResume ==
  /\ LegacyLeave /\ exc' = [exc EXCEPT ![Task] = recExc]
  /\ UNCHANGED <<parkedTop, reg, mode, want, depth, p3Vars>>

(* The import threw while WORKER_CONTEXT was the local context.            *)
LegacyResumeUnwind ==
  /\ LegacyLeave
  /\ exc' = IF LegacyExitMovesExc THEN [exc EXCEPT ![Task] = ImportExc]
            ELSE [exc EXCEPT ![0] = ImportExc, ![Task] = recExc]
  /\ want' = [want EXCEPT ![Task] = ImportExc]
  /\ mode' = [mode EXCEPT ![Task] = "fly"]
  /\ UNCHANGED <<parkedTop, reg, depth, p3Vars>>

(* ---- WASI P3 waiters (explored from the quiescent host state) ---------- *)
P3Quiet == /\ HostRuns /\ rootTop = 0 /\ exc[0] = 0 /\ leg = "none"
           /\ \A t \in Tasks : st[t] = "none"
coreVars == <<active, st, exc, parkedTop, rootTop, reg, mode, recVars, want, depth>>

P3Enter ==
  /\ P3Quiet
  /\ \E w \in {1, 2} \ Rng(waiters) :
       waiters' = <<w>> \o waiters /\ joined' = joined \cup {w}
  /\ pending' = pending + 1
  /\ UNCHANGED <<coreVars, wready>>

P3Dispatch ==
  /\ P3Quiet
  /\ \E w \in Rng(waiters) :
       ~wready[w] /\ wready' = [wready EXCEPT ![w] = TRUE]
  /\ pending' = pending - 1
  /\ UNCHANGED <<coreVars, waiters, joined>>

P3Leave ==
  /\ P3Quiet /\ waiters # <<>> /\ wready[Head(waiters)]
  /\ waiters' = Tail(waiters) /\ joined' = joined \ {Head(waiters)}
  /\ wready' = [wready EXCEPT ![Head(waiters)] = FALSE]
  /\ UNCHANGED <<coreVars, pending>>

(* Exception or deadline while pending: p3LeaveEventThunk -> p3Cancel.     *)
P3Unwind ==
  /\ P3Quiet /\ waiters # <<>> /\ ~wready[Head(waiters)]
  /\ waiters' = Tail(waiters)
  /\ IF CancelOnUnwind
     THEN pending' = pending - 1 /\ joined' = joined \ {Head(waiters)}
     ELSE UNCHANGED <<pending, joined>>
  /\ UNCHANGED <<coreVars, wready>>

Next ==
  \/ Push \/ Pop \/ Throw \/ Catch \/ EndCatch
  \/ StartTask \/ SuspendFiber \/ ResumeFiber \/ ResumeFiberUnwind
  \/ CompleteTask \/ DestroyUnwind
  \/ LegacySuspend \/ LegacyResume \/ LegacyResumeUnwind
  \/ P3Enter \/ P3Dispatch \/ P3Leave \/ P3Unwind

Spec == Init /\ [][Next]_vars

(* ---- invariants -------------------------------------------------------- *)
SlotOf(c) == IF c = Task /\ leg = "susp" THEN recExc ELSE exc[c]
TopOf(c) == IF leg = "susp" THEN (IF c = Task THEN recTop ELSE parkedTop[c])
            ELSE IF c = active THEN rootTop ELSE parkedTop[c]

ContextIsolation == \A c \in Ctx : SlotOf(c) = want[c]
UnwindOwnFrames  == \A c \in Ctx : TopOf(c) = depth[c]
NoLeakedTaskState ==
  /\ \A t \in Tasks : st[t] \in {"none", "done"} =>
       /\ t \notin reg /\ exc[t] = 0 /\ parkedTop[t] = 0 /\ mode[t] = "run"
  /\ \A t \in Tasks : st[t] \in {"running", "suspended"} => t \in reg
  /\ leg = "none" => recExc = 0 /\ recTop = 0
P3NoLeak ==
  /\ joined = Rng(waiters)
  /\ pending = Cardinality({w \in Rng(waiters) : ~wready[w]})
=============================================================================
