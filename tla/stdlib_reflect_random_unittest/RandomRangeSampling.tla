------------------------ MODULE RandomRangeSampling ------------------------
EXTENDS Integers, FiniteSets

\* random/random.cj:305-475. Abstract the word source by a full cycle:
\* every initial word, every odd stride modulo a power of two. The Python
\* model separately checks finite prefixes of the actual MT recurrence.
CONSTANT Bits
ASSUME Bits \in 2..8
Size == 2 ^ Bits
Words == 0..(Size - 1)
Max(s) == IF s THEN (Size \div 2) - 1 ELSE Size - 1
Decode(s, w) == IF w > Max(s) THEN w - Size ELSE w
Limit(m, u) == m - (((m % u) + 1) % u)
Accept(s, u, r) == r >= 0 /\ r <= Limit(Max(s), u)

VARIABLES signed, upper, seed, stride, word, draws, phase, out
vars == <<signed, upper, seed, stride, word, draws, phase, out>>

Init ==
    /\ signed \in BOOLEAN
    /\ upper \in (IF signed THEN (-(Size \div 2))..Max(signed) ELSE Words)
    /\ seed \in Words
    /\ stride \in {i \in Words : i % 2 = 1}
    /\ word = seed
    /\ draws = 0
    /\ phase = "check"
    /\ out = -1

Check ==
    /\ phase = "check"
    /\ phase' = IF upper <= 0 THEN "error" ELSE "sample"
    /\ UNCHANGED <<signed, upper, seed, stride, word, draws, out>>

Draw ==
    /\ phase = "sample"
    /\ LET r == Decode(signed, word)
       IN IF Accept(signed, upper, r)
          THEN /\ phase' = "done"
               /\ out' = r % upper
          ELSE /\ phase' = "sample"
               /\ UNCHANGED out
    /\ word' = (word + stride) % Size
    /\ draws' = draws + 1
    /\ UNCHANGED <<signed, upper, seed, stride>>

Finished == phase \in {"done", "error"}
Step == Check \/ Draw
Next == Step \/ (Finished /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Step)
Termination == <>Finished

TypeOK ==
    /\ signed \in BOOLEAN
    /\ seed \in Words /\ word \in Words
    /\ stride \in Words /\ stride % 2 = 1
    /\ upper \in (IF signed THEN (-(Size \div 2))..Max(signed) ELSE Words)
    /\ phase \in {"check", "sample", "error", "done"}
    /\ draws \in 0..Size /\ out \in (-1)..Max(signed)

\* Independent oracle: the largest whole number of complete residue blocks.
Copies == (Max(signed) + 1) \div upper
Good(i) == (seed + i * stride) % Size < Copies * upper

Guard ==
    /\ (phase = "error" <=> (phase # "check" /\ upper <= 0))
    /\ (phase \in {"check", "error"} => draws = 0)
    /\ (phase # "done" => out = -1)

FirstAccepted ==
    /\ word = (seed + draws * stride) % Size
    /\ CASE phase = "sample" ->
                /\ draws < Size
                /\ \A i \in 0..(draws - 1) : ~Good(i)
         [] phase = "done" ->
                /\ draws > 0 /\ Good(draws - 1)
                /\ \A i \in 0..(draws - 2) : ~Good(i)
                /\ out \in 0..(upper - 1)
                /\ out = ((seed + (draws - 1) * stride) % Size) % upper
         [] OTHER -> TRUE

\* Count accepted raw words, not the distribution of entire retry traces.
Balanced ==
    IF upper <= 0 THEN TRUE
    ELSE /\ Limit(Max(signed), upper) + 1 = Copies * upper
         /\ \A k \in 0..(upper - 1) :
              Cardinality({w \in Words :
                  Accept(signed, upper, Decode(signed, w)) /\ w % upper = k})
              = Copies
=============================================================================
