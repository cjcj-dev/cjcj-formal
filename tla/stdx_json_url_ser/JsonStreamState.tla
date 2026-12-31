-------------------------- MODULE JsonStreamState --------------------------
EXTENDS Naturals, Sequences
CONSTANTS Limit, AllowUnnamed
VARIABLES writer, haveName, reader, peeked, comma
vars == <<writer, haveName, reader, peeked, comma>>

\* Contract for one JSON text. Head is innermost. The text frame counts
\* toward Limit, as in both stream put() methods. Name includes its colon.
\* Writer selects an operation, the reader peeks, then both commit.
Atoms == {"null", "bool", "number", "string"}
Opens == {"[", "{"}
Values == Atoms \cup Opens
Tokens == Values \cup {"name", "]", "}"}
Init == /\ writer = <<"T">> /\ haveName = FALSE
        /\ reader = <<"root">> /\ peeked = "-" /\ comma = FALSE

Writable ==
    LET w == Head(writer)
        v == IF Len(writer) < Limit THEN Values ELSE Atoms
    IN CASE w = "T" \/ haveName -> v
         [] w \in {"A", "A+"} -> v \cup {"]"}
         \* Negative control reproduces beforeValue's unguarded EmptyObject.
         [] w \in {"O", "O+"} ->
              IF w = "O" /\ AllowUnnamed THEN {"name", "}", "null"} ELSE {"name", "}"}
         [] OTHER -> {}
Separator(t) == (Head(writer) = "A+" /\ t \in Values)
                \/ (Head(writer) = "O+" /\ t = "name")
Write(t) ==
    LET rest == Tail(writer)
        used == CASE Head(writer) = "T" -> "T+"
                  [] Head(writer) \in {"A","A+"} -> "A+"
                  [] OTHER -> "O+"
        parent == <<used>> \o rest
    IN CASE t \in {"]","}"} -> rest
         [] t = "[" -> <<"A">> \o parent
         [] t = "{" -> <<"O">> \o parent
         [] OTHER -> parent

\* Independent grammar on the reader side. A comma changes "items" to a
\* mandatory value or "members" to a mandatory name. Neither permits close.
Expect == CASE ~comma -> Head(reader)
            [] Head(reader) = "items" -> "item"
            [] Head(reader) = "members" -> "key"
            [] OTHER -> "invalid"
Readable ==
    CASE peeked = "name" -> Expect \in {"object", "key"}
      [] peeked = "]" -> Expect \in {"array","items"}
      [] peeked = "}" -> Expect \in {"object","members"}
      [] OTHER -> /\ Expect \in {"root","array","item","value"}
                  /\ (peeked \in Opens => Len(reader) < Limit)
Read(t) ==
    LET rest == Tail(reader)
        after == CASE Expect = "root" -> "done"
                   [] Expect = "value" -> "members"
                   [] OTHER -> "items"
        parent == <<after>> \o rest
    IN CASE t = "name" -> <<"value">> \o rest
         [] t \in {"]","}"} -> rest
         [] t = "[" -> <<"array">> \o parent
         [] t = "{" -> <<"object">> \o parent
         [] OTHER -> parent

Next ==
    IF peeked = "-" THEN
        IF writer = <<"T+">> THEN UNCHANGED vars
        ELSE \E t \in Writable :
            /\ peeked' = t /\ comma' = Separator(t)
            /\ UNCHANGED <<writer, haveName, reader>>
    ELSE /\ Readable
         /\ writer' = Write(peeked) /\ haveName' = (peeked = "name")
         /\ reader' = Read(peeked) /\ peeked' = "-" /\ comma' = FALSE

Spec == Init /\ [][Next]_vars
Depth == Len(writer) = Len(reader) /\ Len(reader) \in 1..Limit
PeekOK == IF peeked = "-" THEN ~comma ELSE peeked \in Tokens /\ Readable
Agreement ==
    /\ (writer = <<"T+">> <=> reader = <<"done">>)
    /\ (haveName => Head(writer) = "O+")
    /\ \A i \in DOMAIN writer :
        reader[i] = CASE writer[i] = "T" -> "root"
                      [] writer[i] = "T+" -> "done"
                      [] writer[i] = "A" -> "array"
                      [] writer[i] = "A+" -> "items"
                      [] writer[i] = "O" -> "object"
                      [] writer[i] = "O+" -> IF i = 1 /\ haveName THEN "value" ELSE "members"
============================================================================
