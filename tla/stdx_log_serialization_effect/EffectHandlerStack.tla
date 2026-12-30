----------------------- MODULE EffectHandlerStack -----------------------
EXTENDS Naturals, Sequences, FiniteSets

\* One thread-local box. A frame lists cases in registration order.
\* A uses the throwing default; B has a returning override.
CONSTANTS MaxDepth, MaxTokens
Commands == {"A", "B"}
Frames == {<<"A">>, <<"B">>, <<"A","B">>, <<"A","B","A","A">>}
Tokens == 1..MaxTokens
Outcomes == {"Result", "Exc", "Err"}
Prefix(s,n) == SubSeq(s,1,n)
Pop(s) == Prefix(s,Len(s)-1)
Top(s) == s[Len(s)]

\* common.cj:79-104. Try extra backwards, second, first, then parent.
RECURSIVE Scan(_,_,_,_)
Scan(s,i,j,c) ==
    IF i = 0 THEN <<0,0>>
    ELSE IF j = 0 THEN Scan(s,i-1,IF i = 1 THEN 0 ELSE Len(s[i-1]),c)
    ELSE IF s[i][j] = c THEN <<i,j>>
    ELSE Scan(s,i,j-1,c)

VARIABLES stack, active, finalizing, calls, spent, deliveries, event
vars == <<stack, active, finalizing, calls, spent, deliveries, event>>
Issued == Len(calls) + Cardinality(spent)
Running == IF Len(calls) = 0 THEN TRUE ELSE ~Top(calls).deferred
Init ==
    /\ stack = <<>> /\ active = <<>> /\ finalizing = FALSE
    /\ calls = <<>> /\ spent = {}
    /\ deliveries = [t \in Tokens |-> 0]
    /\ event = "Init"

\* ImmediateFrame.start. Keep the physical frame until finalizer return.
Push ==
    /\ calls = <<>> /\ ~finalizing /\ Len(stack) < MaxDepth
    /\ \E f \in Frames : stack' = Append(stack,f)
    /\ active' = stack' /\ event' = "Push"
    /\ UNCHANGED <<finalizing,calls,spent,deliveries>>

Leave ==
    /\ calls = <<>> /\ ~finalizing /\ Len(stack) > 0
    /\ active' = Pop(active) /\ finalizing' = TRUE /\ event' = "Leave"
    /\ UNCHANGED <<stack,calls,spent,deliveries>>

Finalize ==
    /\ finalizing /\ stack' = Pop(stack) /\ finalizing' = FALSE
    /\ event' = "Finalize"
    /\ UNCHANGED <<active,calls,spent,deliveries>>

Perform(c) ==
    LET n == Len(active)
        hit == Scan(active,n,IF n = 0 THEN 0 ELSE Len(Top(active)),c)
    IN
    /\ ~finalizing /\ Running
    /\ UNCHANGED <<stack,finalizing,spent,deliveries>>
    /\ IF hit[1] = 0
       THEN /\ event' = IF c = "A" THEN "Unhandled" ELSE "Default"
            /\ UNCHANGED <<calls,active>>
       ELSE /\ Issued < MaxTokens
            /\ calls' = Append(calls, [id |-> Issued+1, cmd |-> c,
                   saved |-> n, owner |-> hit[1], slot |-> hit[2],
                   deferred |-> FALSE])
            /\ active' = Prefix(active,hit[1]-1)
            /\ event' = "Handle"

\* Contract extension: a parked token keeps its dynamic scope and cannot
\* dispatch nested commands. It may resume later, still exactly once if used.
Defer ==
    /\ Len(calls) > 0 /\ Running
    /\ calls' = [calls EXCEPT ![Len(calls)].deferred = TRUE]
    /\ event' = "Defer"
    /\ UNCHANGED <<stack,active,finalizing,spent,deliveries>>

Resume(later) ==
    /\ Len(calls) > 0
    /\ LET k == Top(calls) IN
       /\ k.deferred = later
       /\ k.id \notin spent
       /\ deliveries' = [deliveries EXCEPT ![k.id] = @ + 1]
       /\ spent' = spent \cup {k.id}
       /\ active' = Prefix(stack,k.saved)
    /\ calls' = Pop(calls)
    /\ event' \in Outcomes
    /\ UNCHANGED <<stack,finalizing>>

DoubleResume ==
    /\ spent # {} /\ event' = "DoubleResumeException"
    /\ UNCHANGED <<stack,active,finalizing,calls,spent,deliveries>>

Next == Push \/ Leave \/ Finalize \/ (\E c \in Commands : Perform(c))
        \/ Defer \/ Resume(FALSE) \/ Resume(TRUE) \/ DoubleResume
Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ Len(stack) <= MaxDepth /\ stack \in Seq(Frames) /\ active \in Seq(Frames)
    /\ finalizing \in BOOLEAN /\ spent \subseteq Tokens
    /\ calls \in Seq([id:Tokens, cmd:Commands, saved:1..MaxDepth,
                      owner:1..MaxDepth, slot:1..4, deferred:BOOLEAN])
    /\ deliveries \in [Tokens -> Nat] /\ Issued <= MaxTokens
    /\ event \in Outcomes \cup {"Init","Push","Leave","Finalize","Handle",
                          "Defer","Unhandled","Default","DoubleResumeException"}

\* Independent characterization of the winning (frame,case) pair.
Absent(f,c) == \A j \in 1..Len(f) : f[j] # c
NearestMatch ==
    \A i \in 1..Len(calls) :
        LET k == calls[i] IN
        /\ k.owner <= k.saved
        /\ stack[k.owner][k.slot] = k.cmd
        /\ \A j \in (k.slot+1)..Len(stack[k.owner]) : stack[k.owner][j] # k.cmd
        /\ \A j \in (k.owner+1)..k.saved : Absent(stack[j],k.cmd)

DefaultOnlyOnMiss ==
    /\ (event = "Unhandled" => \A i \in 1..Len(active) : Absent(active[i],"A"))
    /\ (event = "Default" => \A i \in 1..Len(active) : Absent(active[i],"B"))

ScopeRestored ==
    /\ (finalizing => (calls = <<>> /\ Len(stack) > 0))
    /\ active = IF finalizing THEN Pop(stack)
                ELSE IF calls = <<>> THEN stack
                ELSE Prefix(stack,Top(calls).owner-1)
    /\ \A i \in 1..Len(calls) :
        /\ calls[i].saved = IF i = 1 THEN Len(stack) ELSE calls[i-1].owner-1
        /\ (calls[i].deferred => i = Len(calls))

OneShot ==
    LET live == {calls[i].id : i \in 1..Len(calls)} IN
    /\ live \cap spent = {} /\ live \cup spent = 1..Issued
    /\ Cardinality(live) = Len(calls)
    /\ \A t \in Tokens : deliveries[t] = IF t \in spent THEN 1 ELSE 0

\* Check edges too: removing spent IDs could mask a second delivery in
\* state-local counts. Only the innermost token can be consumed.
TokenStep ==
    /\ spent \subseteq spent'
    /\ IF event' \in Outcomes
       THEN /\ Len(calls) > 0
            /\ spent' \ spent = {Top(calls).id}
            /\ calls' = Pop(calls)
       ELSE /\ spent' = spent
            /\ deliveries' = deliveries
    /\ (event' = "DoubleResumeException" =>
          UNCHANGED <<stack,active,finalizing,calls,spent,deliveries>>)
    /\ (~Running => event' \in Outcomes \cup {"DoubleResumeException"})

ResumptionSafety == [][TokenStep]_vars
=============================================================================
