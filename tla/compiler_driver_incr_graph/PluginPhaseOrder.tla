------------------------- MODULE PluginPhaseOrder -------------------------
EXTENDS Naturals, Sequences, FiniteSets
CONSTANT Fault
VARIABLES cli, lowering, reg, pc, stage, cursor, log, saved, live, done
vars == <<cli,lowering,reg,pc,stage,cursor,log,saved,live,done>>

\* One package, full pipeline. Registration identities are CLI occurrences.
\* Stages 1..4 are parse, sema, pre-opt and post-opt respectively.
Ids == 1..3
Priority == <<2,1,2>>
Mask == <<{1,2,3,4},{1,3},{1,2,4}>>
Perms == {p \in [Ids -> Ids] : {p[i] : i \in Ids} = Ids}
Insert(q,x) ==
    LET before(y) == Priority[y] < Priority[x] \/
                      (Fault # "unstable" /\ Priority[y] = Priority[x])
    IN SelectSeq(q,LAMBDA y : before(y)) \o <<x>> \o SelectSeq(q,LAMBDA y : ~before(y))

\* Reference order via the original CLI, independent of insertion.
Sorted == <<2>> \o SelectSeq(cli,LAMBDA x : x # 2)
Hooks(s) == SelectSeq(Sorted,LAMBDA x : s \in Mask[x])
Calls(s) == [i \in 1..Len(Hooks(s)) |-> <<s,Hooks(s)[i]>>]
Expected == Calls(1) \o Calls(2) \o Calls(3) \o Calls(4)

Init ==
    /\ cli \in Perms /\ lowering \in BOOLEAN
    /\ reg = <<>> /\ pc = "load" /\ stage = 1 /\ cursor = 1
    /\ log = <<>> /\ saved = FALSE /\ live = {} /\ done = {}
Register ==
    /\ pc = "load"
    /\ reg' = Insert(reg,cli[Len(reg)+1])
    /\ pc' = IF Len(reg) = 2 THEN "hook" ELSE "load"
    /\ UNCHANGED <<cli,lowering,stage,cursor,log,saved,live,done>>
Dispatch ==
    /\ pc = "hook" /\ cursor <= 3
    /\ LET x == reg[cursor] IN
       IF stage \in Mask[x]
       THEN /\ log' = Append(log,<<stage,x>>) /\ pc' \in {"hook","error"}
       ELSE /\ log' = log /\ pc' = "hook"
    /\ cursor' = cursor + 1
    /\ UNCHANGED <<cli,lowering,reg,stage,saved,live,done>>
Advance ==
    /\ pc = "hook" /\ cursor = 4
    /\ stage' = stage + 1 /\ cursor' = 1
    /\ saved' = (saved \/ (stage = (IF lowering THEN 4 ELSE 2)))
    /\ pc' = IF stage = 4 THEN "batch" ELSE "hook"
    /\ UNCHANGED <<cli,lowering,reg,log,live,done>>

\* Two preprocess -> compile chains, then a separate link batch.
Jobs == 1..5
Deps == <<{},{},{1},{2},{1,2,3,4}>>
Launch(j) ==
    /\ pc = "batch" /\ Cardinality(live) < 2 /\ j \notin live \cup done
    /\ (Deps[j] \subseteq done \/ (Fault = "early" /\ j = 5))
    /\ live' = live \cup {j}
    /\ UNCHANGED <<cli,lowering,reg,pc,stage,cursor,log,saved,done>>
Join(j) ==
    /\ pc \in {"batch","drain"} /\ j \in live /\ live' = live \ {j}
    /\ (\/ /\ done' = done \cup {j}
           /\ pc' = IF j = 5 THEN "ok" ELSE pc
        \/ /\ done' = done /\ pc' = "drain")
    /\ UNCHANGED <<cli,lowering,reg,stage,cursor,log,saved>>
Drained ==
    /\ pc = "drain" /\ live = {} /\ pc' = "error"
    /\ UNCHANGED <<cli,lowering,reg,stage,cursor,log,saved,live,done>>
Next == Register \/ Dispatch \/ Advance \/ Drained
        \/ (\E j \in Jobs : Launch(j) \/ Join(j))
        \/ (pc \in {"ok","error"} /\ UNCHANGED vars)

Safety ==
    /\ (Len(reg) = 3 => reg = Sorted)
    /\ Len(log) <= Len(Expected) /\ log = SubSeq(Expected,1,Len(log))
    /\ (stage = 5 => log = Expected)
    /\ (saved <=> stage > (IF lowering THEN 4 ELSE 2))
    /\ live \cap done = {} /\ Cardinality(live) <= 2
    /\ (\A j \in live \cup done : Deps[j] \subseteq done)
    /\ (pc \in {"ok","error"} => live = {})
    /\ (pc = "ok" => done = Jobs /\ saved)
============================================================================
