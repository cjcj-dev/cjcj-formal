----------------------- MODULE Http2StreamFlowModel -----------------------
EXTENDS Integers

\* A connection viewed from either endpoint. Each slot abstracts a distinct
\* stream. Model successful frames at their logical commit point, without
\* queues, thread scheduling, or recovery from a connection error.
CONSTANTS Streams, Start, Limit
ASSUME /\ Start \in 1..Limit /\ Streams # {}
VARIABLES phase, conn, win, initial
vars == <<phase, conn, win, initial>>

Live == {"ReservedLocal", "ReservedRemote", "Open",
         "HalfClosedLocal", "HalfClosedRemote"}
Sending == {"Open", "HalfClosedRemote"}
Receiving == {"Open", "HalfClosedLocal"}
States == Live \cup {"Idle", "Closed"}

Init ==
    /\ phase = [i \in Streams |-> "Idle"]
    /\ conn = Start
    /\ initial = Start
    /\ win = [i \in Streams |-> Start]

Move(i, target) ==
    /\ phase' = [phase EXCEPT ![i] = target]
    /\ UNCHANGED <<conn, win, initial>>

\* PUSH_PROMISE reserves a fresh slot. HEADERS can include END_STREAM.
\* End actions also cover empty final DATA, including at zero credit.
Lifecycle(i) ==
    \/ /\ phase[i] = "Idle"
       /\ \E t \in Live : Move(i, t)
    \/ /\ phase[i] = "ReservedLocal"
       /\ Move(i, "HalfClosedRemote")
    \/ /\ phase[i] = "ReservedRemote"
       /\ Move(i, "HalfClosedLocal")
    \/ /\ phase[i] \in Sending
       /\ Move(i, IF phase[i] = "Open" THEN "HalfClosedLocal" ELSE "Closed")
    \/ /\ phase[i] \in Receiving
       /\ Move(i, IF phase[i] = "Open" THEN "HalfClosedRemote" ELSE "Closed")
    \/ /\ phase[i] \in Live
       /\ Move(i, "Closed")  \* RST_STREAM or final push HEADERS

\* Positive DATA + END_STREAM is factored into a debit and a local end.
Data(i, n) ==
    /\ phase[i] \in Sending
    /\ n <= conn /\ n <= win[i]
    /\ conn' = conn - n
    /\ win' = [win EXCEPT ![i] = @ - n]
    /\ UNCHANGED <<phase, initial>>

ConnUpdate(n) ==
    /\ conn + n <= Limit
    /\ conn' = conn + n
    /\ UNCHANGED <<phase, win, initial>>

StreamUpdate(i, n) ==
    /\ phase[i] \in Live
    /\ win[i] + n <= Limit
    /\ win' = [win EXCEPT ![i] = @ + n]
    /\ UNCHANGED <<phase, conn, initial>>

\* One ordered SETTINGS_INITIAL_WINDOW_SIZE element. Idle slots track the
\* default for future opens. Purged slots retain their last value.
Settings(v) ==
    LET adjusted == [i \in Streams |->
          CASE phase[i] = "Idle" -> v
            [] phase[i] = "Closed" -> win[i]
            [] OTHER -> win[i] + (v - initial)]
    IN /\ \A i \in Streams : adjusted[i] <= Limit
       /\ win' = adjusted
       /\ initial' = v
       /\ UNCHANGED <<phase, conn>>

Next ==
    \/ \E i \in Streams : Lifecycle(i)
    \/ \E n \in 1..Limit :
          \/ ConnUpdate(n)
          \/ \E i \in Streams : Data(i,n) \/ StreamUpdate(i,n)
    \/ \E v \in 0..Limit : Settings(v)

Bounds ==
    /\ phase \in [Streams -> States]
    /\ conn \in 0..Limit /\ initial \in 0..Limit
    /\ win \in [Streams -> ((-Limit)..Limit)]
    /\ \A i \in Streams :
          /\ phase[i] = "Idle" => win[i] = initial
          /\ phase[i] \in Live => win[i] >= initial - Limit

\* Independent step checks. No stream can regain a closed direction.
Closure ==
    \A i \in Streams :
        /\ phase[i] = "Closed" => phase'[i] = "Closed"
        /\ phase[i] # "Idle" => phase'[i] # "Idle"
        /\ phase[i] \in {"ReservedLocal", "HalfClosedRemote"} =>
              phase'[i] \in {phase[i], "HalfClosedRemote", "Closed"}
        /\ phase[i] \in {"ReservedRemote", "HalfClosedLocal"} =>
              phase'[i] \in {phase[i], "HalfClosedLocal", "Closed"}
        /\ phase[i] = "Open" => phase'[i] \in Sending \cup Receiving \cup {"Closed"}

Accounting ==
    CASE initial' # initial ->
           /\ UNCHANGED <<conn, phase>>
           /\ \A i \in Streams :
                  IF phase[i] = "Closed" THEN win'[i] = win[i]
                  ELSE win'[i] - initial' = win[i] - initial
      [] conn' < conn ->
           /\ UNCHANGED phase
           /\ \E i \in Streams :
                 /\ phase[i] \in Sending
                 /\ win'[i] >= 0 /\ win[i] - win'[i] = conn - conn'
                 /\ \A j \in Streams \ {i} : win'[j] = win[j]
      [] conn' > conn -> UNCHANGED <<win, phase>>
      [] win' # win ->
           /\ UNCHANGED phase
           /\ \E i \in Streams :
                 /\ phase[i] \in Live /\ win'[i] > win[i]
                 /\ \A j \in Streams \ {i} : win'[j] = win[j]
      [] OTHER -> TRUE

Spec == Init /\ [][Next]_vars
StepSafety == [][Closure /\ Accounting]_vars
=========================================================================
