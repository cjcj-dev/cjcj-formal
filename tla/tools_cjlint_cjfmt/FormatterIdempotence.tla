----------------------- MODULE FormatterIdempotence -----------------------
EXTENDS Integers, Sequences, FiniteSets

\* Whole-file block fragment. Each item has a spelling and a leading gap:
\* -1 is inline, 0.. is indentation after a break (or at file start).
\* One statement atom stands for a complete leaf, not an arbitrary identifier.
CONSTANTS MaxLen, Widths
ASSUME /\ MaxLen \in Nat /\ Widths \subseteq Nat /\ Widths # {}

Raw == {"{", "}", "x", "y", "// c  ", "/*d*/"}
Comments == {"// c  ", "// c", "/*d*/", "/* d */"}
Alphabet == Raw \cup Comments
Line(t) == t \in {"// c  ", "// c"}
Print(t) == CASE Line(t) -> "// c"
              [] t = "/*d*/" -> "/* d */"
              [] OTHER -> t
CommentKey(t) == IF Line(t) THEN "// c" ELSE "/*d"

Spell(d) == [i \in DOMAIN d |-> d[i].sym]
Code(d) == SelectSeq(Spell(d), LAMBDA t : t \notin Comments)
CommentKeys(d) ==
    LET s == SelectSeq(Spell(d), LAMBDA t : t \in Comments)
    IN [i \in DOMAIN s |-> CommentKey(s[i])]
Shape(d) ==
    LET s == SelectSeq(Code(d), LAMBDA t : t # "}")
    IN [i \in DOMAIN s |-> IF s[i] = "{" THEN "Block" ELSE "Stmt"]
Depth(s, n) ==
    Cardinality({i \in 1..n : s[i] = "{"}) -
    Cardinality({i \in 1..n : s[i] = "}"})
Balanced(s) == /\ Depth(s, Len(s)) = 0
               /\ \A i \in DOMAIN s : Depth(s, i) >= 0

\* Two source profiles exercise both sides of the comment separator rule.
Input(s, compact) ==
    [i \in DOMAIN s |-> [sym |-> s[i],
        gap |-> IF i = 1 THEN 3
                ELSE IF compact /\ ~Line(s[i-1]) THEN -1 ELSE 3]]

\* Layout.sequence, separator and Renderer.nest for hard-break blocks.
BreakAt(d, i) ==
    IF i = 1 THEN TRUE
    ELSE LET a == d[i-1].sym
             b == d[i].sym
         IN IF a = "{" /\ b = "}" THEN FALSE
            ELSE IF a = "{" \/ b = "}" \/ Line(a) THEN TRUE
            ELSE IF a \in Comments \/ b \in Comments THEN d[i].gap >= 0
            ELSE TRUE

\* The parser is abstract. Exercise each rejection independently, including
\* a different AST preorder with an unchanged lexical stream.
Faults == {"invalid", "shape", "token", "comment"}
Candidate(d, f) ==
    CASE f = "token" -> Append(d, [sym |-> "x", gap |-> 0])
      [] f = "comment" -> Append(d, [sym |-> "// c", gap |-> 0])
      [] OTHER -> d
SameProgram(a, b, valid, kinds) ==
    /\ valid /\ Shape(a) = kinds
    /\ Code(a) = Code(b) /\ CommentKeys(a) = CommentKeys(b)

VARIABLES src, width, pass, doc, level, out, fault, accepted
vars == <<src, width, pass, doc, level, out, fault, accepted>>

Init ==
    /\ \E n \in 0..MaxLen, compact \in BOOLEAN :
          \E s \in [1..n -> Raw] : Balanced(s) /\ src = Input(s, compact)
    /\ width \in Widths
    /\ pass = 1 /\ doc = src /\ level = 0 /\ out = <<>> /\ fault = "none" /\ accepted = FALSE

Emit ==
    /\ pass < 3 /\ Len(out) < Len(doc)
    /\ LET i == Len(out) + 1
           t == doc[i].sym
           base == IF t = "}" THEN level - 1 ELSE level
           g == IF BreakAt(doc, i) THEN base * width ELSE -1
       IN /\ out' = Append(out, [sym |-> Print(t), gap |-> g])
          /\ level' = IF t = "{" THEN base + 1 ELSE base
    /\ UNCHANGED <<src, width, pass, doc, fault, accepted>>

\* Normal commit feeds the actual first result into a fresh renderer.
\* A perturbed reparse ends a separate one-pass rollback experiment.
Commit ==
    /\ pass < 3 /\ Len(out) = Len(doc)
    /\ \E f \in (IF pass = 1 THEN Faults \cup {"none"} ELSE {"none"}) :
        LET b == Candidate(out, f)
            kinds == IF f = "shape" THEN Append(Shape(out), "Extra") ELSE Shape(out)
            \* Faults alter just one projection of the reparse.
            accept == SameProgram(doc, b, f # "invalid", kinds)
            result == IF accept THEN b ELSE doc
        IN /\ fault' = f /\ accepted' = accept
           /\ IF pass = 1 /\ f = "none"
              THEN /\ pass' = 2 /\ doc' = result /\ out' = <<>>
              ELSE /\ pass' = 3 /\ doc' = doc /\ out' = result
    /\ UNCHANGED <<src, width, level>>

Next == Emit \/ Commit \/ (pass = 3 /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars

WellTyped(d) ==
    /\ Len(d) <= MaxLen
    /\ \A i \in DOMAIN d : d[i].sym \in Alphabet /\ d[i].gap >= -1
TypeOK ==
    /\ pass \in 1..3 /\ width \in Widths /\ fault \in Faults \cup {"none"}
    /\ accepted \in BOOLEAN
    /\ WellTyped(src) /\ WellTyped(doc) /\ WellTyped(out)
    /\ level \in 0..MaxLen /\ Len(out) <= Len(doc)

TokensPreserved == Code(doc) = Code(src) /\ (pass = 3 => Code(out) = Code(src))
CommentsPreserved ==
    /\ CommentKeys(doc) = CommentKeys(src)
    /\ pass = 3 => CommentKeys(out) = CommentKeys(src)
ShapePreserved == Shape(doc) = Shape(src) /\ (pass = 3 => Shape(out) = Shape(src))

\* Check the incremental stack against counts, and the emitted stream against
\* the original interleaving (stronger than comparing the two projections).
LayoutOK ==
    /\ level = Depth(Spell(src), Len(out))
    /\ (Len(out) = Len(doc) => level = 0)
    /\ fault = "none" =>
        \A i \in DOMAIN out :
            /\ out[i].sym = Print(src[i].sym)
            /\ IF out[i].gap >= 0
               THEN /\ out[i].gap = width * Depth(Spell(src), IF out[i].sym = "}" THEN i ELSE i-1)
                    /\ i > 1 => ~(out[i-1].sym = "{" /\ out[i].sym = "}")
               ELSE /\ i > 1 /\ ~Line(out[i-1].sym)
                    /\ (out[i-1].sym = "{" <=> out[i].sym = "}")
                    /\ (out[i].sym = "}" \/ out[i-1].sym \in Comments \/ out[i].sym \in Comments)
GuardOK == /\ (accepted <=> (pass > 1 /\ fault = "none"))
           /\ (fault # "none" => out = src)
Idempotent == (pass = 3 /\ fault = "none") => out = doc
=============================================================================
