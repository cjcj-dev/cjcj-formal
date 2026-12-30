----------------------- MODULE ParallelDriverPipeline -----------------------
(***************************************************************************)
(* One cjc invocation, cjcj HEAD 042dc4a365: the frontend stages with      *)
(* compiler plugins (RunCompileStages / CompilerPlugins), then the driver  *)
(* job (Job.Execute / ExecuteBatch / CheckExecuteResult).                  *)
(*                                                                         *)
(* Batches run one after another.  Inside a batch at most Slots tools run; *)
(* llc_i is a successor of opt_i and becomes pending once opt_i is         *)
(* observed SUCCESS.  HEAD does not cancel peers when a tool fails: it     *)
(* stops admission and the finally block joins every started child.        *)
(* Each Boolean constant is TRUE for the code as written; FALSE removes    *)
(* that rule and is a negative control.                                    *)
(***************************************************************************)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS Slots, CloseInFinally, CloseClearsOrdered, CloseStopsRunner,
          SaveCjoAfterLowering, ChainOnSuccess, StopOnFailure, JoinOnFailure,
          DrainIgnoresPending

VARIABLES fe, pc, lowering, lowered, cjo, ordered, torn, runner, hookAfter,
          drv, batch, ts, free, res

vars == <<fe, pc, lowering, lowered, cjo, ordered, torn, runner, hookAfter,
          drv, batch, ts, free, res>>
feVars == <<fe, pc, lowering, lowered, cjo, ordered, torn, runner, hookAfter>>
drvVars == <<drv, batch, ts, free, res>>

EarlySave == <<"load", "parse", "sema", "savecjo", "chirpre", "chirpost",
               "codegen">>
LateSave == <<"load", "parse", "sema", "chirpre", "chirpost", "savecjo",
              "codegen">>
Pipe == IF lowering /\ SaveCjoAfterLowering THEN LateSave ELSE EarlySave
HookStages == {"parse", "sema", "chirpre", "chirpost"}

Tools == {"opt1", "opt2", "llc1", "llc2", "copy", "link"}
Batches == <<{"opt1", "opt2"}, {"copy"}, {"link"}>>
Succ(t) == IF t = "opt1" THEN {"llc1"} ELSE IF t = "opt2" THEN {"llc2"} ELSE {}
Inputs(t) == IF t = "llc1" THEN {"opt1"} ELSE IF t = "llc2" THEN {"opt2"}
             ELSE IF t \in {"copy", "link"} THEN {"llc1", "llc2"} ELSE {}
Live == {"run", "exitok", "exitfail"}
Complete(t) == ts[t] \in {"exitok", "ok"}

----------------------------------------------------------------------------
Init ==
  /\ fe = "run" /\ pc = 1 /\ lowering \in BOOLEAN /\ lowered = FALSE
  /\ cjo = "none" /\ ordered = FALSE /\ torn = FALSE /\ runner = FALSE
  /\ hookAfter = FALSE
  /\ drv = "fe" /\ batch = 0 /\ ts = [t \in Tools |-> "new"]
  /\ free = Slots /\ res = "none"

InStage(S) == fe = "run" /\ pc <= Len(Pipe) /\ Pipe[pc] \in S

LoadPlugins ==
  /\ InStage({"load"})
  /\ ordered' = TRUE /\ pc' = pc + 1
  /\ UNCHANGED <<fe, lowering, lowered, cjo, torn, runner, hookAfter>>
  /\ UNCHANGED drvVars

\* CompilerPlugins.run iterates `ordered`; an empty list runs no hook.
HookStage ==
  /\ InStage(HookStages)
  /\ runner' = (runner \/ ordered)
  /\ hookAfter' = (hookAfter \/ (ordered /\ torn))
  /\ lowered' = (lowered \/ Pipe[pc] = "chirpost")
  /\ pc' = pc + 1
  /\ UNCHANGED <<fe, lowering, cjo, ordered, torn>>
  /\ UNCHANGED drvVars

SaveCjo ==
  /\ InStage({"savecjo"})
  /\ cjo' = IF lowering /\ ~lowered THEN "premature" ELSE "final"
  /\ pc' = pc + 1
  /\ UNCHANGED <<fe, lowering, lowered, ordered, torn, runner, hookAfter>>
  /\ UNCHANGED drvVars

CodeGen ==
  /\ InStage({"codegen"})
  /\ fe' = "ok" /\ pc' = pc + 1
  /\ UNCHANGED <<lowering, lowered, cjo, ordered, torn, runner, hookAfter>>
  /\ UNCHANGED drvVars

\* A diagnostic, or a hook exception (WasiRunner.invoke stops its worker).
StageFail ==
  /\ fe = "run"
  /\ fe' = "fail" /\ runner' = FALSE
  /\ UNCHANGED <<pc, lowering, lowered, cjo, ordered, torn, hookAfter>>
  /\ UNCHANGED drvVars

ClosePlugins ==
  /\ ~torn
  /\ CloseInFinally => fe # "run"
  /\ torn' = TRUE
  /\ ordered' = IF CloseClearsOrdered THEN FALSE ELSE ordered
  /\ runner' = IF CloseStopsRunner THEN FALSE ELSE runner
  /\ UNCHANGED <<fe, pc, lowering, lowered, cjo, hookAfter>>
  /\ UNCHANGED drvVars

----------------------------------------------------------------------------
StartDriver ==
  /\ drv = "fe" /\ torn /\ fe # "run"
  /\ IF fe = "ok"
     THEN /\ drv' = "loop" /\ batch' = 1 /\ res' = res
          /\ ts' = [t \in Tools |-> IF t \in Batches[1] THEN "pending"
                                    ELSE ts[t]]
     ELSE /\ drv' = "ret" /\ res' = "fail" /\ UNCHANGED <<batch, ts>>
  /\ UNCHANGED free
  /\ UNCHANGED feVars

Admit ==
  /\ drv = "loop" /\ free > 0
  /\ \E t \in Tools :
       /\ ts[t] = "pending"
       /\ ts' = [u \in Tools |->
                   IF u = t THEN "run"
                   ELSE IF ~ChainOnSuccess /\ u \in Succ(t) THEN "pending"
                   ELSE ts[u]]
  /\ free' = free - 1
  /\ UNCHANGED <<drv, batch, res>>
  /\ UNCHANGED feVars

\* The failed spawn returned its admission itself.
SpawnFail ==
  /\ drv = "loop" /\ free > 0
  /\ \E t \in Tools : ts[t] = "pending" /\ ts' = [ts EXCEPT ![t] = "nospawn"]
  /\ drv' = "drain" /\ res' = "fail"
  /\ UNCHANGED <<batch, free>>
  /\ UNCHANGED feVars

ToolExit ==
  /\ \E t \in Tools : /\ ts[t] = "run"
                      /\ \E r \in {"exitok", "exitfail"} :
                           ts' = [ts EXCEPT ![t] = r]
  /\ UNCHANGED <<drv, batch, free, res>>
  /\ UNCHANGED feVars

\* RecordFinishedTool; successors are published only from the main loop.
ObserveOk ==
  /\ drv \in {"loop", "drain"}
  /\ \E t \in Tools :
       /\ ts[t] = "exitok"
       /\ ts' = [u \in Tools |->
                   IF u = t THEN "ok"
                   ELSE IF drv = "loop" /\ u \in Succ(t) /\ ts[u] = "new"
                        THEN "pending" ELSE ts[u]]
  /\ free' = free + 1
  /\ UNCHANGED <<drv, batch, res>>
  /\ UNCHANGED feVars

ObserveFail ==
  /\ drv \in {"loop", "drain"}
  /\ \E t \in Tools : ts[t] = "exitfail" /\ ts' = [ts EXCEPT ![t] = "fail"]
  /\ free' = free + 1
  /\ drv' = IF StopOnFailure THEN "drain" ELSE drv
  /\ res' = IF StopOnFailure THEN "fail" ELSE res
  /\ UNCHANGED batch
  /\ UNCHANGED feVars

NextBatch ==
  /\ drv = "loop"
  /\ \A t \in Tools : ts[t] \notin (Live \cup {"pending"})
  /\ IF batch < Len(Batches)
     THEN /\ batch' = batch + 1
          /\ ts' = [t \in Tools |-> IF t \in Batches[batch + 1]
                                    THEN "pending" ELSE ts[t]]
          /\ UNCHANGED <<drv, res>>
     ELSE /\ drv' = "ret" /\ res' = "ok" /\ UNCHANGED <<batch, ts>>
  /\ UNCHANGED free
  /\ UNCHANGED feVars

\* The finally block: CheckExecuteResult(childWorkers, ...).
JoinDone ==
  /\ drv = "drain"
  /\ JoinOnFailure => \A t \in Tools : ts[t] \notin Live
  /\ DrainIgnoresPending \/ \A t \in Tools : ts[t] # "pending"
  /\ drv' = "ret"
  /\ UNCHANGED <<batch, ts, free, res>>
  /\ UNCHANGED feVars

Next == \/ LoadPlugins \/ HookStage \/ SaveCjo \/ CodeGen \/ StageFail
        \/ ClosePlugins \/ StartDriver \/ Admit \/ SpawnFail \/ ToolExit
        \/ ObserveOk \/ ObserveFail \/ NextBatch \/ JoinDone

Spec == Init /\ [][Next]_vars

----------------------------------------------------------------------------
TypeOK ==
  /\ fe \in {"run", "ok", "fail"} /\ pc \in 1..8
  /\ lowering \in BOOLEAN /\ lowered \in BOOLEAN
  /\ cjo \in {"none", "final", "premature"}
  /\ ordered \in BOOLEAN /\ torn \in BOOLEAN /\ runner \in BOOLEAN
  /\ hookAfter \in BOOLEAN
  /\ drv \in {"fe", "loop", "drain", "ret"} /\ batch \in 0..3
  /\ ts \in [Tools -> {"new", "pending", "nospawn", "ok", "fail"} \cup Live]
  /\ free \in 0..Slots /\ res \in {"none", "ok", "fail"}

\* A tool that has started only ever read finished inputs, and the interface
\* is not published before plugin lowering has attached its metadata.
NoUseBeforeCompile ==
  /\ \A t \in Tools : ts[t] \in (Live \cup {"ok", "fail"}) =>
       /\ fe = "ok"
       /\ \A i \in Inputs(t) : Complete(i)
  /\ cjo # "premature"

PluginLifecycleSafe == ~hookAfter /\ (torn => ~runner)

\* A failure reaches the result, every child is joined and every slot is
\* returned, and no state before the return is stuck.
ErrorPropagated ==
  /\ drv = "ret" => /\ \A t \in Tools : ts[t] \notin Live
                    /\ free = Slots
                    /\ (fe = "fail" \/ \E t \in Tools :
                          ts[t] \in {"fail", "nospawn"}) => res = "fail"
  /\ res = "ok" => ts["link"] = "ok"
  /\ drv # "ret" => ENABLED Next
=============================================================================
