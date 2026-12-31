-------------------------- MODULE TarZlibStream --------------------------
EXTENDS Naturals

\* Disjoint initial states check independent archive and stream machines.
\* Successful I/O is atomic. Repeated empty flush/close calls stutter.
CONSTANTS Headers, Input, Chunk, Capacity, Output
VARIABLE s
Min(a,b) == IF a < b THEN a ELSE b
Pad(n) == (512 - (n % 512)) % 512
Sizes == {0, 1, 511, 512, 513}

\* wire is the byte cursor. blocks predicts the next boundary independently.
\* A local PAX extension carries the twelve bytes "12 size=513\n".
TarInit ==
    s = [kind |-> "tar", phase |-> "Header", count |-> 0, wire |-> 0,
         blocks |-> 0, size |-> 0, left |-> 0, pax |-> FALSE, zeros |-> 0]

StartEntry(n, ext) ==
    s' = [s EXCEPT !.phase = IF n = 0 THEN "Pad" ELSE "Data",
          !.count = @ + 1, !.wire = @ + 512,
          !.blocks = @ + 1 + ((n + 511) \div 512),
          !.size = n, !.left = n, !.pax = ext]

Reject == s' = [s EXCEPT !.phase = "Error"]
TarNext ==
    \/ /\ s.phase = "Header"
       /\ \/ Reject  \* invalid checksum or size
          \/ /\ s.count < Headers
             /\ \E n \in Sizes : StartEntry(IF s.pax THEN 513 ELSE n, FALSE)
          \/ /\ ~s.pax /\ s.count + 1 < Headers
             /\ StartEntry(12, TRUE)
          \/ /\ ~s.pax
             /\ s' = [s EXCEPT !.phase = "Zero", !.zeros = 1, !.wire = @ + 512]
    \/ /\ s.phase = "Data"
       /\ \/ Reject  \* premature EOF
          \/ \E k \in {Min(s.left, 255), s.left} :
                 s' = [s EXCEPT !.wire = @ + k, !.left = @ - k,
                       !.phase = IF k = s.left THEN "Pad" ELSE "Data"]
    \/ /\ s.phase = "Pad"
       /\ \/ /\ Pad(s.size) > 0 /\ Reject
          \/ s' = [s EXCEPT !.phase = "Header", !.wire = @ + Pad(s.size), !.size = 0]
    \/ /\ s.phase = "Zero" \* TarWriter.finish writes the second zero block
       /\ s' = [s EXCEPT !.phase = "Done", !.zeros = 2, !.wire = @ + 512]

TarSafety ==
    IF s.kind # "tar" THEN TRUE ELSE
    /\ s.phase \in {"Header","Data","Pad","Zero","Done","Error"}
    /\ s.count \in 0..Headers /\ s.left \in 0..s.size
    /\ s.zeros \in 0..2 /\ s.wire \in Nat
    /\ (s.phase = "Data" => s.left > 0)
    /\ (s.phase = "Pad" => s.left = 0)
    /\ (s.pax => s.count < Headers /\ s.size \in {0,12})
    /\ (s.phase \in {"Data","Pad"} =>
          s.wire + s.left + Pad(s.size) = 512 * s.blocks)
    /\ (s.phase \in {"Header","Zero","Done"} =>
          s.left = 0 /\ s.wire = 512 * (s.blocks + s.zeros))
    /\ (s.phase = "Done" => s.zeros = 2 /\ ~s.pax)

\* One bounded write, with flush at a write boundary. Chunk scales UInt32.Max.
\* Native calls return smaller/equal avail counts. OK makes progress, END
\* can have zero output, and a stalled call (Z_BUF_ERROR) exits via Error.
\* Only exact single streams are considered. Output bounds the exploration,
\* and is not a compression ratio. No payload semantics are assumed.
ZInit ==
    \E mode \in {"deflate","inflate"}, n \in {0,Input} :
        s = [kind |-> mode, phase |-> "Open", total |-> n, supplied |-> 0,
             used |-> 0, availIn |-> 0, cursor |-> 0, made |-> 0, sent |-> 0,
             ended |-> FALSE]

Load ==
    /\ s.phase = "Open" /\ s.supplied < s.total
    /\ LET k == Min(Chunk, s.total - s.supplied)
       IN s' = [s EXCEPT !.phase = "NoFlush", !.supplied = @ + k, !.availIn = k]

Flush ==
    /\ s.cursor > 0
    /\ s.phase = "Open" \/ (s.phase \in {"NoFlush","Finish"} /\ s.cursor = Capacity)
    /\ s' = [s EXCEPT !.sent = @ + s.cursor, !.cursor = 0]

Close ==
    /\ s.phase = "Open" /\ s.supplied = s.total
    /\ s' = [s EXCEPT !.phase = IF s.total > 0 THEN "Finish"
                                 ELSE IF s.kind = "deflate" THEN "Done" ELSE "Error"]

\* Finish means close-time pumping: Finish for deflate, NoFlush for inflate.
Pump ==
    /\ s.phase \in {"NoFlush","Finish"} /\ s.cursor < Capacity
    /\ LET room == Min(Chunk, Capacity - s.cursor)
       IN \/ Reject
          \/ \E ai \in 0..s.availIn, ao \in 0..room, stop \in BOOLEAN :
              LET took == s.availIn - ai
                  put == room - ao
              IN /\ s.made + put <= Output
                 /\ stop \/ took + put > 0
                 /\ stop => (s.phase = "Finish" \/ s.kind = "inflate")
                             /\ s.used + took = s.total
                 \* finishInflate throws on zero output, including END.
                 /\ IF s.phase = "Finish" /\ s.kind = "inflate" /\ put = 0
                    THEN Reject
                    ELSE s' = [s EXCEPT !.used = @ + took, !.availIn = ai,
                            !.cursor = @ + put, !.made = @ + put, !.ended = stop,
                            !.phase = IF stop THEN "Drain"
                                     ELSE IF ai = 0 /\ s.phase = "NoFlush"
                                          THEN "Open" ELSE s.phase]

Drain ==
    /\ s.phase = "Drain"
    /\ s' = [s EXCEPT !.sent = @ + s.cursor, !.cursor = 0, !.phase = "Done"]

ZlibSafety ==
    IF s.kind = "tar" THEN TRUE ELSE
    /\ s.kind \in {"deflate","inflate"}
    /\ s.phase \in {"Open","NoFlush","Finish","Drain","Done","Error"}
    /\ s.availIn \in 0..Chunk /\ s.cursor \in 0..Capacity
    /\ s.supplied \in 0..s.total /\ s.used \in 0..s.supplied
    /\ s.supplied = s.used + s.availIn
    /\ s.sent \in 0..s.made /\ s.made \in 0..Output
    /\ s.sent + s.cursor = s.made
    /\ (s.phase = "NoFlush" => s.availIn > 0)
    /\ (s.phase = "Open" => s.availIn = 0)
    /\ (s.phase \in {"Finish","Drain","Done"} => s.used = s.total)
    /\ (s.ended <=> s.phase = "Drain" \/ (s.phase = "Done" /\ s.total > 0))
    /\ (s.phase = "Done" => s.cursor = 0 /\ (s.ended \/ s.kind = "deflate"))

Init == TarInit \/ ZInit
Terminal == s.phase \in {"Done","Error"}
Next == IF Terminal THEN UNCHANGED s
        ELSE IF s.kind = "tar" THEN TarNext ELSE Load \/ Flush \/ Close \/ Pump \/ Drain

TransitionOK ==
    IF s.kind = "tar" THEN
        /\ (s.phase = "Header" /\ s.pax /\ s'.phase # "Error" =>
                s'.phase = "Data" /\ s'.size = 513 /\ ~s'.pax)
        /\ (s.phase = "Data" /\ s'.phase # "Error" =>
                s'.left < s.left /\ s'.wire - s.wire = s.left - s'.left)
    ELSE
        /\ (s.phase = "Finish" => s'.phase \in {"Finish","Drain","Error"})
        /\ (s.phase = "Open" /\ s'.phase = "Open" =>
                s'.sent = s.sent + s.cursor /\ s'.cursor = 0 /\ ~s'.ended)
        /\ (s.phase \in {"NoFlush","Finish"} /\ s.cursor < Capacity /\
            s'.phase # "Error" =>
                s'.used > s.used \/ s'.made > s.made \/ s'.ended)
        /\ (s.ended => s'.ended)

StepSafety == [][TransitionOK]_s

\* With weak fairness, bounded work cannot cycle forever in a pump/drain.
Spec == Init /\ [][Next]_s /\ WF_s(Next)
Terminates == <>Terminal
=============================================================================
