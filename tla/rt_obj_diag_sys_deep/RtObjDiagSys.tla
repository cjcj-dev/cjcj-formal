------------------------- MODULE RtObjDiagSys -------------------------
EXTENDS Integers, FiniteSets
CONSTANTS Slots, Frames, Steps
VARIABLE s
Min(a,b) == IF a < b THEN a ELSE b
Prefix(n) == 0..(n-1)

\* Independent state spaces. A single constructor, 5-bit address field,
\* real header offsets and alignments, reduced exclusive size sentinel.
Size(n,w) == IF n < 0 THEN 48 ELSE IF w = 0 THEN 16
             ELSE IF n >= 32 \div w THEN 48 ELSE 16+n*w
ObjectInit == \E n \in -1..6, w \in {0,1,3,8} :
    s = [kind |-> "obj", n |-> n, w |-> w, super |-> 0, uuid |-> 0,
         bytes |-> 0, len |-> -1, word |-> 0]
ObjectNext ==
    \/ /\ s.uuid = 0
       /\ \E p \in {8,16} : s' = [s EXCEPT !.super = p]
    \/ /\ s.super # 0 /\ s.uuid = 0
       /\ s' = [s EXCEPT !.uuid = 1]
    \/ /\ s.uuid # 0 /\ s.bytes = 0 /\ Size(s.n,s.w) < 48
       /\ s' = [s EXCEPT !.bytes = 8*((Size(s.n,s.w)+7) \div 8)]
    \/ /\ s.bytes > 0 /\ s.len = -1
       /\ s' = [s EXCEPT !.len = s.n]
    \/ /\ s.len >= 0 /\ s.word = 0
       /\ s' = [s EXCEPT !.word = 24]
    \/ /\ s.word # 0
       /\ s' = [s EXCEPT !.word = IF @ < 32 THEN @+4*32 ELSE @-4*32]
ObjectSafe ==
    /\ (s.uuid # 0 => s.super \in {8,16})
    /\ (s.bytes # 0 => /\ s.uuid # 0 /\ s.n >= 0 /\ s.bytes % 8 = 0
                       /\ s.bytes \in (16+s.n*s.w)..(23+s.n*s.w) /\ s.bytes <= 48)
    /\ (s.word # 0 => /\ s.bytes >= 16 /\ s.len = s.n
                      /\ s.word % 32 = 24 /\ s.word \div 32 \in {0,4})

\* A reservation abstracts a successful second active check and fetch-add.
\* Pending samplers can commit out of order while stop waits. Saturate at
\* one rejected ticket. Tags survive restart. Ignore raw UInt64 rollover
\* in this small model. Transfers are counted in eight-byte words.
ProfileInit ==
    s = [kind |-> "prof", phase |-> "off", gen |-> 0, raw |-> 0,
         pending |-> {}, tags |-> [i \in Prefix(Slots) |-> 0],
         scan |-> 0, mask |-> {}, sent |-> 0]
Count == Min(s.raw,Slots)
Total == 4+2*Cardinality(s.mask)
ProfileNext ==
    \/ /\ s.phase = "off" /\ s.gen < 2
       /\ s' = [s EXCEPT !.phase = "on", !.gen = @+1, !.raw = 0,
                 !.scan = 0, !.mask = {}, !.sent = 0]
    \/ /\ s.phase = "on" /\ s.raw < Slots
       /\ s' = [s EXCEPT !.pending = @ \cup {s.raw}, !.raw = @+1,
                 !.tags[s.raw] = 0]
    \/ /\ s.phase = "on" /\ s.raw = Slots
       /\ s' = [s EXCEPT !.raw = @+1]
    \/ \E i \in s.pending :
         s' = [s EXCEPT !.tags[i] = s.gen, !.pending = @ \ {i}]
    \/ /\ s.phase = "on" /\ s' = [s EXCEPT !.phase = "drain"]
    \/ /\ s.phase = "drain" /\ s.pending = {}
       /\ s' = [s EXCEPT !.phase = "scan"]
    \/ /\ s.phase = "scan" /\ s.scan < Count
       /\ s' = [s EXCEPT !.scan = @+1,
                 !.mask = IF s.tags[s.scan] = s.gen THEN @ \cup {s.scan} ELSE @]
    \/ /\ s.phase = "scan" /\ s.scan = Count
       /\ s' = [s EXCEPT !.phase = "write"]
    \/ /\ s.phase = "write"
       /\ \/ \E k \in 1..(Total-s.sent) : s' = [s EXCEPT !.sent = @+k]
          \/ s' = [s EXCEPT !.phase = "off"]  \* complete or fd error
ProfileSafe ==
    /\ s.raw \in 0..(Slots+1) /\ s.pending \subseteq Prefix(Count)
    /\ s.scan \in 0..Count /\ s.mask \subseteq Prefix(s.scan)
    /\ \A i \in Prefix(Count) : (s.tags[i] = s.gen) <=> (i \notin s.pending)
    /\ (s.phase \in {"scan","write","off"} => s.pending = {})
    /\ (s.phase = "write" => s.mask = Prefix(Count))
    /\ s.sent \in 0..Total /\ Total <= 4+2*Slots

\* Each processed frame consumes a raw step even when filtered. A final
\* broken link just stops. Decode one representative frame, counting full
\* dictionary output separately from the truncated, terminated prefix.
TraceInit == \E cap \in 0..3 :
    s = [kind |-> "trace", cap |-> cap, phase |-> "walk", steps |-> 0,
         kept |-> 0, pos |-> 0, copied |-> 0, term |-> -1]
TraceNext ==
    \/ /\ s.phase = "walk" /\ s.steps < Steps /\ s.kept < Frames
       /\ \E keep \in 0..1 : s' = [s EXCEPT !.steps = @+1, !.kept = @+keep]
    \/ /\ s.phase = "walk" /\ s.kept > 0
       /\ s' = [s EXCEPT !.phase = "decode"]
    \/ /\ s.phase = "decode" /\ s.pos < 4
       /\ s' = [s EXCEPT !.pos = @+1, !.copied = IF s.pos < s.cap-1 THEN @+1 ELSE @]
    \/ /\ s.phase = "decode"
       /\ s' = [s EXCEPT !.phase = "done", !.term = Min(s.pos,s.cap-1)]
TraceSafe ==
    /\ s.steps \in 0..Steps /\ s.kept \in 0..Min(Frames,s.steps)
    /\ s.copied = (IF s.cap = 0 THEN 0 ELSE Min(s.pos,s.cap-1))
    /\ (s.phase = "done" => IF s.cap = 0 THEN s.term = -1
                            ELSE s.term = s.copied /\ s.term < s.cap)

\* Nonzero hint. Assume supported fixed requests honor it. On OHOS a
\* failed fixed call may retry as a hint. Model successful cleanup only.
MapInit == \E os \in {"Linux","Darwin","Windows","OHOS"} :
    s = [kind |-> "vm", os |-> os, phase |-> "request", base |-> 0, live |-> {}]
MapNext ==
    \/ /\ s.phase = "request" /\ s.os \in {"OHOS","Darwin"}
       /\ s' = [s EXCEPT !.phase = "hint"]
    \/ /\ s.phase \in {"request","hint"}
       /\ \/ s' = [s EXCEPT !.phase = "failed"]
          \/ /\ s.phase = "hint" \/ s.os # "Darwin"
             /\ s' = [s EXCEPT !.phase = "reserved", !.base = 4, !.live = {4}]
    \/ /\ s.phase = "hint"
       /\ s' = [s EXCEPT !.phase = "cleanup", !.live = {8}]
    \/ /\ s.phase = "cleanup"
       /\ s' = [s EXCEPT !.phase = "failed", !.live = {}]
    \/ /\ s.phase \in {"reserved","guard"}
       /\ s' = [s EXCEPT !.phase = "rw"]
    \/ /\ s.phase = "rw" /\ s' = [s EXCEPT !.phase = "guard"]
    \/ /\ s.phase \in {"reserved","guard","rw"}
       /\ s' = [s EXCEPT !.phase = "released", !.base = 0, !.live = {}]
MapSafe ==
    IF s.phase \in {"reserved","guard","rw"}
    THEN s.base = 4 /\ s.live = {s.base}
    ELSE s.base = 0 /\ s.live = (IF s.phase = "cleanup" THEN {8} ELSE {})

\* Linux/OHOS sysPoll1 reuses the shortened timespec after EINTR.
\* Model finite waits in ticks. A zero-duration retry can stutter.
\* Windows sysNanosleep uses finite chunks below the infinite sentinel
\* (scaled to four). Darwin timed waits use a single relative interval.
TimeInit == \E os \in {"Linux","OHOS","Windows","Darwin"}, t \in 0..8 :
    s = [kind |-> "time", os |-> os, budget |-> t, left |-> t,
         spent |-> 0, chunk |-> 0, phase |-> "wait"]
TimeNext ==
    /\ s.phase = "wait"
    /\ \/ /\ s.os \in {"Linux","OHOS"}
          /\ \E elapsed \in 0..s.left :
              s' = [s EXCEPT !.left = @-elapsed, !.spent = @+elapsed]
       \/ /\ s.os = "Windows" /\ s.left > 0
          /\ LET k == Min(s.left,3) IN
               s' = [s EXCEPT !.left = @-k, !.spent = @+k, !.chunk = k]
       \/ /\ s.os # "Windows" \/ s.left = 0
          /\ s' = [s EXCEPT !.phase = "done", !.spent = @+s.left, !.left = 0]
TimeSafe ==
    /\ s.left \in 0..s.budget /\ s.spent + s.left = s.budget
    /\ (s.phase = "done" => s.left = 0)
    /\ (s.os = "Windows" => s.chunk \in 0..3)

Init == ObjectInit \/ ProfileInit \/ TraceInit \/ MapInit \/ TimeInit
Step == CASE s.kind = "obj" -> ObjectNext
          [] s.kind = "prof" -> ProfileNext
          [] s.kind = "trace" -> TraceNext
          [] s.kind = "vm" -> MapNext
          [] s.kind = "time" -> TimeNext
Next == Step \/ UNCHANGED s
Safe == CASE s.kind = "obj" -> ObjectSafe
          [] s.kind = "prof" -> ProfileSafe
          [] s.kind = "trace" -> TraceSafe
          [] s.kind = "vm" -> MapSafe
          [] s.kind = "time" -> TimeSafe
=============================================================================
