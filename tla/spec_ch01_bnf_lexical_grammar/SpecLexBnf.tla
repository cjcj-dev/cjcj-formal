---------------------------- MODULE SpecLexBnf ----------------------------
EXTENDS Integers, Sequences, FiniteSets
\* One token / production per trace. Delimiters are relative to the opener.
\* -1 is a rejecting sink, not a recovery transition to the next token.
CONSTANT Fault
VARIABLES mode, w, q
vars == <<mode, w, q>>
Modes == {"name","rawId","comment","line","triple","raw2","rune",
          "lineHole","multiHole","digits","decimal","hex","binding","break"}
Max(m) == CASE m = "binding" -> 2 [] m = "break" -> 1
          [] m = "comment" -> 6 [] OTHER -> 4
Alphabet(m) ==
  CASE m \in {"name","rawId"} -> {"start","_","tail","bad","hard"}
    [] m = "comment" -> {"open","close","text"}
    [] m \in {"lineHole","multiHole"} -> {"item",";","nl","bad"}
    [] m = "digits" -> {"digit","_","bad","suffix"}
    [] m \in {"decimal","hex"} -> {"whole","frac","e","p","suffix","bad"}
    [] m = "binding" -> 0..14
    [] m = "break" -> {";","unary","call","index","dollar","more","end"}
    [] m = "raw2" -> {"text","oneHash","end","badEscape","hole","nl"}
    [] OTHER -> {"text","escape","end","badEscape","hole","nl"}

\* Chapter 01 Ident, IntegerLiteral, DelimitedComment, RuneLiteral,
\* lineStringLiteral, multiLineStringLiteral and their expression bodies.
\* RawId has already matched its two outside ticks. Digits follow a radix prefix.
\* Comment starts just after /*. Hole items are whole expressions/declarations.
Start(m) == IF m = "comment" THEN 1 ELSE 0
NonChain == {0,5,9,10}
Step(m,s,x) ==
  IF s = -1 THEN -1 ELSE
  CASE m = "comment" ->
         IF s = 0 THEN -1 ELSE IF x = "open" THEN s+1
         ELSE IF x = "close" THEN (IF Fault = 1 THEN 0 ELSE s-1) ELSE s
    [] m \in {"name","rawId"} ->
         IF x = "bad" \/ (s = 0 /\ x = "tail") THEN -1
         ELSE IF s = 0 /\ (x = "_" \/ (m = "name" /\ x = "hard")) THEN 1 ELSE 2
    [] m = "digits" ->
         IF s = 2 \/ x = "bad" THEN -1 ELSE IF x = "digit" THEN 1
         ELSE IF s = 0 THEN -1 ELSE IF x = "suffix" THEN 2 ELSE s
    [] m \in {"lineHole","multiHole"} ->
         IF x = "bad" \/ (x = "nl" /\ m = "lineHole") THEN -1
         ELSE IF x = "item" THEN (IF s = 1 THEN -1 ELSE 1)
         ELSE IF s = 1 THEN 2 ELSE s
    [] m = "break" -> IF x = "more" THEN 0 ELSE 1
    \* Chapter 01 FloatLiteral. Prefix consumed. Each fragment includes its
    \* marker and valid body. "bad" includes a malformed or empty fragment.
    [] m \in {"decimal","hex"} ->
         CASE x = "whole" /\ s = 0 -> 1
           [] x = "frac" /\ s \in {0,1} -> 2
           [] x = (IF m = "decimal" THEN "e" ELSE "p") /\ s \in {1,2} -> 3
           [] x = "suffix" /\ m = "decimal" /\ s \in {2,3} -> 4
           [] OTHER -> -1
    [] m = "binding" ->
         IF s = 0 THEN x+1
         ELSE IF x = 0 \/ (s-1 = x /\ x \in NonChain) THEN -1
         ELSE IF s-1 < x THEN 16 ELSE 17
    [] OTHER ->
         IF s = 3 THEN -1
         ELSE IF m = "triple" /\ s = 0 THEN (IF x = "nl" THEN 1 ELSE -1)
         ELSE IF x = "end" THEN (IF m = "rune" /\ s # 1 THEN -1 ELSE 3)
         ELSE IF m = "raw2" THEN 1
         ELSE IF x = "badEscape" \/ (x = "nl" /\ m # "triple") THEN -1
         ELSE IF m = "rune" /\ (s = 1 \/ x = "hole") THEN -1 ELSE 1

\* An independent, whole-word predicate. Count balanced *prefixes*, not just
\* total delimiters. For binding, 16 = second op nested, 17 = first nested.
Count(x,k) == Cardinality({i \in 1..k : w[i] = x})
Depth(k) == 1 + Count("open",k) - Count("close",k)
Grammar ==
  LET n == Len(w) IN
  IF n = 0 THEN FALSE ELSE
  CASE mode = "comment" -> Depth(n) = 0 /\ \A i \in 1..(n-1) : Depth(i) > 0
    [] mode \in {"name","rawId"} ->
         /\ w[1] \in {"start","_","hard"} /\ Count("bad",n) = 0
         /\ w # <<"_">> /\ (mode = "rawId" \/ w # <<"hard">>)
    [] mode = "digits" ->
         /\ w[1] = "digit" /\ Count("bad",n) = 0 /\ Count("suffix",n-1) = 0
    [] mode \in {"lineHole","multiHole"} ->
         /\ Count("item",n) > 0 /\ Count("bad",n) = 0
         /\ (mode = "multiHole" \/ Count("nl",n) = 0)
         /\ \A i \in 2..n : w[i] = "item" => w[i-1] # "item"
    [] mode = "decimal" ->
         \E base \in {<<"whole","e">>, <<"frac">>, <<"whole","frac">>,
                    <<"frac","e">>, <<"whole","frac","e">>} :
             w = base \/ w = Append(base,"suffix")
    [] mode = "hex" -> w \in {<<"whole","p">>, <<"frac","p">>, <<"whole","frac","p">>}
    [] mode = "break" -> w[1] \in {";","end","unary","call","index","dollar"}
    [] mode = "binding" ->
         /\ n = 2 /\ w[2] # 0
         /\ (w[1] # w[2] \/ w[1] \in {1,2,3,4,6,7,8,11,12,13,14})
    [] mode = "rune" -> w \in {<<"text","end">>, <<"escape","end">>}
    [] OTHER ->
         /\ w[n] = "end" /\ Count("end",n) = 1
         /\ (mode = "raw2" \/ Count("badEscape",n) = 0)
         /\ (mode # "line" \/ Count("nl",n) = 0)
         /\ (mode # "triple" \/ w[1] = "nl")
Accepted ==
  CASE mode = "comment" -> q = 0
    [] mode \in {"name","rawId"} -> q = 2 /\ ~(Fault = 2 /\ mode = "rawId")
    [] mode \in {"digits","lineHole","multiHole"} -> q \in {1,2}
    [] mode = "decimal" -> q \in {2,3,4}
    [] mode = "hex" -> q = 3
    [] mode = "break" -> q = 1
    [] mode = "binding" -> q \in {16,17}
    [] OTHER -> q = 3
TypeOK == mode \in Modes /\ q \in -1..17 /\ Len(w) <= Max(mode)
Soundness == Accepted => Grammar
Completeness == Grammar => Accepted
Grouping == (mode = "binding" /\ Accepted) =>
            ((q = 16 => w[2] > w[1]) /\ (q = 17 => w[1] >= w[2]))
Init == mode \in Modes /\ w = <<>> /\ q = Start(mode)
Next == IF Len(w) = Max(mode) THEN UNCHANGED vars
        ELSE \E x \in Alphabet(mode) :
              /\ UNCHANGED mode /\ w' = Append(w,x) /\ q' = Step(mode,q,x)
Spec == Init /\ [][Next]_vars
=============================================================================
