------------------------ MODULE SpecChirCjoRoundtrip ------------------------
EXTENDS Naturals, Sequences
CONSTANT Mutant
VARIABLES pc, profile, fault, wire, imported, final, artifacts, pending, temp, backend
vars == <<pc,profile,fault,wire,imported,final,artifacts,pending,temp,backend>>
disk == <<final,artifacts,pending,temp,backend>>
codec == <<profile,fault,wire,imported>>

\* Independent producer / consumer packages share an export spelling.
\* Each row represents a generic declaration, a constraint, one inherited
\* interface and one member. Body IDs stand for interned expression trees.
Profiles == 0..5
Faults == {"ok","older","patch","magic","major","future","absent","mode",
           "arity","short","crMagic","ref","tag","length","unverified"}
Requests == {"same","collision","changed","differentOwner","args","version",
             "missing","source","depSig","depBody","invalid","noCjo","object"}
Source(i) ==
    [owner |-> i % 2, exportId |-> 7, param |-> i, upper |-> 5-i,
     kind |-> IF i % 2 = 0 THEN "extend" ELSE "interface",
     parent |-> (i+1) % 6, member |-> 5-i,
     modes |-> IF i = 0 THEN <<0,0>> ELSE <<i % 3,(i+1) % 3>>,
     ret |-> (i+2) % 3, inline |-> i \in {1,3,5}, constFn |-> i \in {2,3},
     body |-> i+10, op |-> IF i % 2 = 0 THEN "add" ELSE "branch",
     args |-> <<i % 2,1>>, resultTy |-> 5-i]
Want(s) == [s EXCEPT !.body = IF s.constFn \/ s.inline THEN s.body ELSE 0]
Imports == <<1,0>>
Encode(s,f) ==
    [magic |-> IF f="magic" THEN "CJXX" ELSE "CJOF",
     major |-> IF f="major" THEN 1 ELSE 2,
     minor |-> CASE f="older" -> 2 [] f="future" -> 4 [] OTHER -> 3,
     patch |-> IF f="patch" THEN 255 ELSE 0, present |-> f # "absent",
     size |-> IF f="short" THEN 7 ELSE 128, verified |-> f # "unverified",
     pkgSlot |-> 1-s.owner, name |-> s.exportId,
     generic |-> <<s.param+1,s.upper+1>>,
     decl |-> IF s.kind="extend" THEN 10 ELSE 2,
     inherited |-> s.parent+1, member |-> s.member+1,
     slots |-> CASE f="mode" -> <<3,0>> [] f="arity" -> <<1>>
                 [] s.modes = <<0,0>> -> <<>> [] OTHER -> s.modes,
     ret |-> s.ret, flags |-> <<s.constFn,s.inline>>,
     expr |-> IF s.inline \/ s.constFn THEN s.body+1 ELSE 0,
     chir |-> IF f="crMagic" THEN "CR00" ELSE "CR01",
     opcode |-> IF s.op="add" THEN 25 ELSE 2,
     tag |-> IF f="tag" THEN 1 ELSE IF s.op="branch" THEN 5 ELSE 4,
     tags |-> IF f="length" THEN 1 ELSE 2,
     operands |-> <<IF f="ref" THEN 0 ELSE s.args[1]+1,s.args[2]+1>>,
     ty |-> s.resultTy+1]
Gate(w) ==
    /\ w.verified /\ w.size >= 12 /\ (w.magic="CJOF" \/ Mutant="magic")
    /\ w.present /\ w.major=2 /\ w.minor <= 3
    /\ (Mutant # "old" \/ w.minor=3)
    /\ Len(w.slots) \in {0,2} /\ \A j \in DOMAIN w.slots : w.slots[j] \in 0..2
    /\ w.ret \in 0..2 /\ w.chir="CR01" /\ w.tags = 2
    /\ (Mutant="tag" \/ <<w.opcode,w.tag>> \in {<<25,4>>,<<2,5>>})
    /\ \A j \in 1..2 : w.operands[j] \in 1..2
Decode(w) ==
    [owner |-> Imports[1+w.pkgSlot], exportId |-> w.name,
     param |-> w.generic[1]-1, upper |-> w.generic[2]-1,
     kind |-> IF w.decl=2 THEN "interface" ELSE "extend",
     parent |-> w.inherited-1, member |-> w.member-1,
     modes |-> IF Len(w.slots)=0 \/ Mutant="mode" THEN <<0,0>> ELSE w.slots,
     ret |-> w.ret, inline |-> w.flags[2], constFn |-> w.flags[1],
     body |-> IF w.expr # 0 /\ (w.flags[1] \/ w.flags[2]) THEN w.expr-1 ELSE 0,
     op |-> IF w.opcode=25 THEN "add" ELSE "branch",
     args |-> <<w.operands[1]-1,w.operands[2]-1>>, resultTy |-> w.ty-1]

\* The hash equalities are an abstraction of UInt64 observations. "collision"
\* varies semantic input while keeping the observed key. The strengthened
\* contract has an independent identity witness. See SMT for the target gap.
\* Each word holds four 16-bit limbs, most significant first.
Snapshot(q) ==
    [owner |-> IF q="differentOwner" THEN 2 ELSE 1,
     input |-> IF q \in {"changed","collision"} THEN 2 ELSE 1,
     hash |-> IF q="changed" THEN <<32768,0,0,1>> ELSE <<0,0,0,1>>,
     localRev |-> IF q="source" THEN 2 ELSE 1,
     sig |-> IF q="depSig" THEN 2 ELSE 1,
     body |-> IF q="depBody" THEN 2 ELSE 1]
Reusable(q) ==
    LET available == q \notin {"missing","invalid","noCjo","object"}
        compatible == q \notin {"version","args"}
        old == Snapshot("same")
        now == Snapshot(q)
        hashEq == old.hash=now.hash
        witness == old.owner=now.owner /\ (old.input=now.input \/ Mutant="hash")
        unaffected == old.localRev=now.localRev /\ old.sig=now.sig /\ old.body=now.body
    IN available /\ compatible /\ hashEq /\ witness /\ unaffected /\ Mutant # "miss"

Init ==
    /\ (\/ /\ pc="encode" /\ profile \in Profiles /\ fault \in Faults
        \/ /\ pc="lookup" /\ profile=0 /\ fault \in Requests)
    /\ wire=0 /\ imported=0
    /\ final=IF fault="missing" THEN 0 ELSE 1
    /\ artifacts=1 /\ pending=0 /\ temp=0 /\ backend=FALSE

Write ==
    /\ pc="encode" /\ pc'="decode" /\ wire'=Encode(Source(profile),fault)
    /\ UNCHANGED <<profile,fault,imported,disk>>
Read ==
    /\ pc="decode"
    /\ pc'=IF Gate(wire) THEN "accepted" ELSE "rejected"
    /\ imported'=IF Gate(wire) THEN Decode(wire) ELSE 0
    /\ UNCHANGED <<profile,fault,wire,disk>>
Lookup ==
    /\ pc="lookup" /\ pc'=IF Reusable(fault) THEN "hit" ELSE "invalidate"
    /\ UNCHANGED <<codec,disk>>
Invalidate ==
    /\ pc="invalidate" /\ pc'="codegen" /\ final'=0
    /\ UNCHANGED <<codec,artifacts,pending,temp,backend>>
Generate ==
    /\ pc="codegen" /\ pc'="stage" /\ artifacts'=2
    /\ UNCHANGED <<codec,final,pending,temp,backend>>
Stage ==
    /\ pc="stage" /\ pc'="build" /\ pending'=2
    /\ final'=IF Mutant="early" THEN 2 ELSE final
    /\ UNCHANGED <<codec,artifacts,temp,backend>>
Build ==
    /\ pc="build" /\ pc'="copy" /\ backend'=TRUE
    /\ UNCHANGED <<codec,final,artifacts,pending,temp>>
Copy ==
    /\ pc="copy" /\ pc'="rename" /\ temp'=pending
    /\ UNCHANGED <<codec,final,artifacts,pending,backend>>
Replace ==
    /\ pc="rename" /\ pc'="committed"
    /\ final'=IF Mutant="drop" THEN 0 ELSE temp
    /\ temp'=0 /\ pending'=0 /\ UNCHANGED <<codec,artifacts,backend>>
Active == {"invalidate","codegen","stage","build","copy","rename"}
Abort ==
    /\ pc \in Active /\ pc'="aborted" /\ pending'=0 /\ temp'=0
    /\ UNCHANGED <<codec,final,artifacts,backend>>
Crash ==
    /\ pc \in Active /\ pc'="crashed" /\ UNCHANGED <<codec,disk>>
Done == {"aborted","crashed","committed","hit","accepted","rejected"}
Advance == Write \/ Read \/ Lookup \/ Invalidate \/ Generate \/ Stage \/ Build \/ Copy \/ Replace
Next == Advance \/ Abort \/ Crash \/ (pc \in Done /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars

\* A fault-free successor must exist even when abort/crash are enabled.
ProgressPossible == pc \in Done \/ ENABLED Advance
TypeOK ==
    /\ pc \in Done \cup Active \cup {"encode","decode","lookup"}
    /\ profile \in Profiles /\ fault \in Faults \cup Requests
    /\ final \in 0..2 /\ artifacts \in 1..2 /\ pending \in {0,2}
    /\ temp \in {0,2} /\ backend \in BOOLEAN
Compatible == fault \in {"ok","older","patch"}
RoundtripSoundness ==
    /\ (pc="accepted" => Compatible /\ imported=Want(Source(profile)))
    /\ (pc="rejected" => imported=0)
RoundtripCompleteness ==
    pc \in {"accepted","rejected"} /\ Compatible => pc="accepted"
InvalidationSoundness == pc="hit" => fault="same" /\ final=artifacts
InvalidationCompleteness == fault="same" => pc \in {"lookup","hit"}
CommitSoundness ==
    /\ (final # 0 => final=artifacts)
    /\ (final=2 => backend /\ pc="committed")
    /\ (pc \in {"committed","aborted"} => pending=0 /\ temp=0)
    /\ (temp # 0 => backend /\ pending=temp)
CommitCompleteness == pc="committed" => final=2
=============================================================================
