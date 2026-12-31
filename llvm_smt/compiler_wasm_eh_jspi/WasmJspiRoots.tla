---------------------------- MODULE WasmJspiRoots ----------------------------
(* JSPI suspend/resume with per-context shadow roots. Same transition system   *)
(* as jspi_model.py; the two must report the same number of distinct states.   *)
EXTENDS Naturals, Sequences
CONSTANTS Rule,    \* "local4" (shipped), "global", "split" (current SP only for an async rejection)
          Nested,  \* may a running fiber or export start a promising export?
          MaxSuspends
Fibers == {1, 2}
Ctxs == {0, 1, 2}
E == 3             \* the ordinary export, also the name of its root
VARIABLES ctl, sp, active, ctx, root, parked, status, hostSP, parent, host, local4, left
vars == <<ctl, sp, active, ctx, root, parked, status, hostSP, parent, host, local4, left>>

Idle == ctl = <<>>
Top == IF Idle THEN 0 ELSE ctl[Len(ctl)]
Pop == SubSeq(ctl, 1, Len(ctl) - 1)

Init == /\ ctl = <<>> /\ sp = <<0, 0>> /\ active = 0 /\ ctx = 0 /\ root = 0
        /\ parked = [c \in Ctxs |-> 0]
        /\ status = [i \in Fibers |-> "new"]
        /\ hostSP = [i \in Fibers |-> <<0, 0>>]
        /\ parent = [i \in Fibers |-> 0] /\ host = [i \in Fibers |-> 0]
        /\ local4 = [i \in Fibers |-> <<0, 0>>]
        /\ left = [i \in Fibers |-> MaxSuspends]

\* enterFiberEx: park the current context, load the fiber's.
Enter(i, h, newCtl) ==
    /\ hostSP' = [hostSP EXCEPT ![i] = h]
    /\ parent' = [parent EXCEPT ![i] = active]
    /\ host' = [host EXCEPT ![i] = ctx]
    /\ parked' = [parked EXCEPT ![ctx] = root]
    /\ active' = i /\ ctx' = i /\ sp' = <<i, 1>> /\ ctl' = newCtl
    /\ status' = [status EXCEPT ![i] = "run"]
    /\ UNCHANGED <<local4, left>>

Start(i) == /\ status[i] = "new" /\ (Idle \/ Nested)
            /\ Enter(i, sp, Append(ctl, i)) /\ root' = i
Resolve(i) == /\ status[i] = "susp" /\ Idle
              /\ Enter(i, sp, <<i>>) /\ root' = parked[i]
Reject(i) == /\ status[i] = "susp" /\ Idle
             /\ Enter(i, IF Rule = "local4" THEN local4[i] ELSE sp, <<i>>) /\ root' = parked[i]

Suspend(i) == /\ Top = i /\ left[i] > 0
              /\ parked' = [parked EXCEPT ![i] = root] /\ root' = parked[host[i]]
              /\ ctx' = host[i] /\ active' = parent[i] /\ sp' = hostSP[i] /\ ctl' = Pop
              /\ status' = [status EXCEPT ![i] = "susp"]
              /\ local4' = [local4 EXCEPT ![i] = hostSP[i]]
              /\ left' = [left EXCEPT ![i] = @ - 1]
              /\ UNCHANGED <<hostSP, parent, host>>
\* Suspend, then the import throws synchronously with its own frame still on the host stack.
SyncThrow(i) == /\ Top = i /\ left[i] > 0
                /\ parked' = [parked EXCEPT ![i] = root]
                /\ hostSP' = [hostSP EXCEPT ![i] = IF Rule = "global" THEN <<@[1], @[2] + 1>> ELSE @]
                /\ local4' = [local4 EXCEPT ![i] = hostSP[i]]
                /\ left' = [left EXCEPT ![i] = @ - 1]
                /\ UNCHANGED <<ctl, sp, active, ctx, root, status, parent, host>>
Finish(i) == /\ Top = i
             /\ parked' = [parked EXCEPT ![i] = 0] /\ root' = parked[host[i]]
             /\ ctx' = host[i] /\ active' = parent[i] /\ sp' = hostSP[i] /\ ctl' = Pop
             /\ status' = [status EXCEPT ![i] = "done"]
             /\ UNCHANGED <<hostSP, parent, host, local4, left>>

Export == /\ Idle /\ active = 0 /\ ctl' = <<E>> /\ sp' = <<0, sp[2] + 1>> /\ root' = E
          /\ UNCHANGED <<active, ctx, parked, status, hostSP, parent, host, local4, left>>
ExportReturn == /\ Top = E /\ ctl' = Pop /\ sp' = <<sp[1], sp[2] - 1>> /\ root' = 0
                /\ UNCHANGED <<active, ctx, parked, status, hostSP, parent, host, local4, left>>

Next == Export \/ ExportReturn \/ \E i \in Fibers :
            Start(i) \/ Resolve(i) \/ Reject(i) \/ Suspend(i) \/ SyncThrow(i) \/ Finish(i)
Spec == Init /\ [][Next]_vars

SpNotFreed == sp[1] \in Fibers => status[sp[1]] # "done"
SpBalanced == Idle => sp = <<0, 0>>
IdleOnHost == Idle => active = 0 /\ ctx = 0
OwnStack == Top \in Fibers => sp[1] = Top /\ ctx = Top /\ active = Top
Live == {i \in Fibers : status[i] \in {"run", "susp"}} \cup {ctl[k] : k \in {j \in DOMAIN ctl : ctl[j] = E}}
Attached == {0} \cup {i \in Fibers : status[i] # "done"}
Visible == {root} \cup {parked[c] : c \in Attached \ {ctx}}
RootsLive == Live \subseteq Visible
=============================================================================
