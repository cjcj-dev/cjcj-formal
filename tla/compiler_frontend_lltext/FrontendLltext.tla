------------------------- MODULE FrontendLltext -------------------------
EXTENDS Integers, Sequences, FiniteSets, TLC
CONSTANT Fault
VARIABLE s
RangeOf(seq) == {seq[i] : i \in DOMAIN seq}

\* Three independent state spaces. No scheduling interleavings between them.
\* CompileStageIndex uses 0..14, request 15 is the sentinel. -1 is init.
\* Tool requests 16..19 denote native, CHIR output, emit-only, CJO interface.
Limit(r) == CASE r <= 14 -> r [] r = 15 -> 14 [] r = 19 -> 11 [] OTHER -> 12
TailPlan(r) == CASE r = 16 -> <<13,14>> [] r = 17 -> <<14>> [] OTHER -> <<>>
Prefix(n) == [i \in 1..(n+2) |-> i-2]
CorePlan(r, lower) ==
  LET n == Limit(r) IN
  IF lower /\ n >= 11
  THEN Prefix(10) \o <<12,11>> \o [i \in 1..(n-12) |-> i+12]
  ELSE Prefix(n)

FrontInit ==
  \E r \in 0..19, l \in BOOLEAN :
    s = [tag |-> "front", req |-> r, lower |-> l, pc |-> -1, pending |-> FALSE,
         closed |-> FALSE, trace |-> <<>>, errorAt |-> 0]

\* pc stays at SAVE_CJO during the two short-circuited calls, then jumps by 2.
\* closed marks the finally in RunCompileStages, before the external tool tail.
\* A signal can be false return (1) or an error diagnostic (2). The default
\* checks the strict contract. The runner separately tests source deviations.
FrontStep ==
  IF s.pc = 16 THEN UNCHANGED s ELSE
  \E signal \in 0..2 :
    LET pair == s.pc = 11 /\ s.lower /\ ~s.pending
        stage == IF pair THEN 12 ELSE IF Fault = "order" /\ s.pc = 4 THEN 6 ELSE s.pc
        trace == Append(s.trace, stage)
        stop == signal # 0 /\ ~(Fault = "gate" /\ signal = 2)
                            /\ ~(Fault = "tool" /\ s.closed /\ stage = 13)
        idx == IF pair THEN s.pc ELSE IF s.pending THEN s.pc+2 ELSE s.pc+1
        leave == ~s.closed /\ idx > Limit(s.req)
        tail == CASE s.req = 16 -> 13 [] s.req = 17 -> 14 [] OTHER -> 16
        pc == IF stop THEN 16 ELSE IF leave THEN tail
              ELSE IF idx = 15 THEN 16 ELSE idx
    IN s' = [s EXCEPT !.trace = trace, !.pc = pc, !.pending = pair /\ ~stop,
             !.closed = s.closed \/ leave \/ stop,
             !.errorAt = IF signal # 0 /\ @ = 0 THEN Len(trace) ELSE @]

PhaseOrder ==
  IF s.tag # "front" THEN TRUE ELSE
  LET core == CorePlan(s.req, s.lower)
      plan == core \o TailPlan(s.req)
      n == Len(s.trace)
  IN /\ n <= Len(plan) /\ s.trace = SubSeq(plan,1,n)
     /\ (s.pc = 16 /\ s.errorAt = 0 => n = Len(plan))
     /\ (s.closed = (s.pc = 16 \/ n >= Len(core)))
     /\ (s.pending => s.lower /\ s.pc = 11 /\ ~s.closed)
     /\ (6 \in RangeOf(s.trace) => 4 \in RangeOf(s.trace))
     /\ (12 \in RangeOf(s.trace) => 6 \in RangeOf(s.trace))

FailClosed ==
  IF s.tag # "front" THEN TRUE ELSE
    s.errorAt > 0 => s.closed /\ s.pc = 16 /\ s.errorAt = Len(s.trace)

\* Numeric ASCII codes. The byte model checks every prefix up to length 2.
Alphabet == {0,10,31,32,34,36,45,46,48,57,65,92,95,97,126,127,255}
Letter(b) == b \in 65..90 \/ b \in 97..122 \/ b \in {36,45,46,95}
Legal(b) == Letter(b) \/ b \in 48..57
Hex(d) == IF d < 10 THEN 48+d ELSE 55+d
Atom(b) ==
  IF b < 32 \/ b > 126 \/ b = 34 \/ (b = 92 /\ Fault # "slash")
  THEN <<92, Hex(b \div 16), Hex(b % 16)>> ELSE <<b>>
Digit(b) == CASE b \in 48..57 -> b-48 [] b \in 65..70 -> b-55 [] OTHER -> -1
RECURSIVE Decode(_)
Decode(w) ==
  IF w = <<>> THEN <<>>
  ELSE IF Head(w) # 92 THEN <<Head(w)>> \o Decode(Tail(w))
  ELSE IF Len(w) < 3 THEN <<-1>>
  ELSE IF Digit(w[2]) < 0 \/ Digit(w[3]) < 0 THEN <<-1>>
  ELSE <<16*Digit(w[2])+Digit(w[3])>> \o Decode(SubSeq(w,4,Len(w)))

ByteInit == s = [tag |-> "bytes", raw |-> <<>>, wire |-> <<>>, plain |-> FALSE]
ByteStep ==
  IF Len(s.raw) = 2 THEN UNCHANGED s ELSE
  \E b \in Alphabet :
    s' = [s EXCEPT !.raw = Append(@,b), !.wire = @ \o Atom(b),
          !.plain = Legal(b) /\ (IF s.raw = <<>> THEN b \notin 48..57 ELSE @)]
RoundTrip ==
  IF s.tag # "bytes" THEN TRUE ELSE
  LET name == IF s.plain THEN s.raw ELSE <<34>> \o s.wire \o <<34>>
      quoted == Head(name) = 34
  IN /\ Decode(s.wire) = s.raw
     /\ \A c \in RangeOf(s.wire) : c \in 32..126 /\ c # 34
     /\ quoted = (IF Len(s.raw) = 0 THEN TRUE ELSE
                  ~Letter(Head(s.raw)) \/ ~(\A b \in RangeOf(s.raw) : Legal(b)))
     /\ (IF quoted THEN name[Len(name)] = 34 /\ Decode(SubSeq(name,2,Len(name)-1)) = s.raw
         ELSE name = s.raw)

\* M and Run with three numbered nodes, one nullable edge per node.
\* First reference allocates a slot. MDBody can grow the queue during printing.
Nodes == 1..3
EmptySlots == [i \in Nodes |-> -1]
MetaInit ==
  \E edges \in [Nodes -> 0..3] :
    s = [tag |-> "md", edges |-> edges, queue |-> <<1>>, next |-> 0,
         slots |-> [EmptySlots EXCEPT ![1] = 0], clean |-> FALSE]
MetaStep ==
  IF s.clean THEN UNCHANGED s
  ELSE IF s.next = Len(s.queue)
    THEN s' = [s EXCEPT !.clean = TRUE, !.slots = EmptySlots]
  ELSE LET ref == s.edges[s.queue[s.next+1]]
           fresh == IF ref = 0 THEN FALSE ELSE s.slots[ref] < 0
       IN s' = [s EXCEPT !.next = @+1,
                !.queue = IF fresh THEN Append(@,ref) ELSE @,
                !.slots = IF fresh /\ Fault # "slot"
                          THEN [@ EXCEPT ![ref] = Len(s.queue)] ELSE @]
Metadata ==
  IF s.tag # "md" THEN TRUE ELSE
  /\ s.next \in 0..Len(s.queue)
  /\ Cardinality(RangeOf(s.queue)) = Len(s.queue)
  /\ \A i \in 1..s.next : s.edges[s.queue[i]] \in RangeOf(s.queue) \cup {0}
  /\ IF s.clean THEN s.slots = EmptySlots /\ s.next = Len(s.queue)
     ELSE \A i \in DOMAIN s.queue : s.slots[s.queue[i]] = i-1

Init == FrontInit \/ ByteInit \/ MetaInit
Next == CASE s.tag = "front" -> FrontStep
          [] s.tag = "bytes" -> ByteStep
          [] s.tag = "md" -> MetaStep
Spec == Init /\ [][Next]_s
=============================================================================
