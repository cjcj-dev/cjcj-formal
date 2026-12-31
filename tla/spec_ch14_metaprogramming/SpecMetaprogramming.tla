----------------------- MODULE SpecMetaprogramming -----------------------
EXTENDS Integers, Sequences, FiniteSets
CONSTANT Fault
VARIABLE s

\* Ch.14.1-14.1.2. Lexical units after escape and hole recognition.
\* A call head is data, not an invocation at quote evaluation time.
Drop == {"comment", "nl", "end"}
Bad == {"@", "$", "badHole", "eagerQuote"}
Alphabet == Drop \cup Bad \cup {"x", "(", ")", "esc(", "esc)", "esc@",
                                 "esc$", "sep", "hole", "emptyHole", "@M"}
QuoteWords == (UNION {[1..n -> Alphabet] : n \in 0..2})
         \cup {<<"@M", "(", "hole", ")">>, <<"x", "sep", "x">>,
               <<"(", "esc)", ")">>, <<"x", "hole", "x">>,
               <<"(", "(", "x", ")", ")">>, <<"quote","(","x",")">>}
\* 14.2.2. Input balances parentheses only, attribute balances brackets only.
Modes == {"quote", "arg", "attr"}
Words(m) ==
    IF m = "quote" THEN QuoteWords
    ELSE LET a == {"x","@","esc@","(",")","[","]"} \cup
                  (IF m = "attr" THEN {"esc[","esc]"} ELSE {"esc(","esc)"})
         IN (UNION {[1..n -> a] : n \in 0..2})
            \cup (IF m = "attr" THEN {<<"[","esc]","]">>} ELSE {<<"(","esc)",")">>})
Literal(t) == CASE t = "esc(" -> "(" [] t = "esc)" -> ")"
                 [] t = "esc[" -> "[" [] t = "esc]" -> "]"
                 [] t = "esc@" -> "@" [] t = "esc$" -> "$" [] OTHER -> t
Indexes(w,t,n) == {i \in 1..n : w[i] = t}
Depth(w,n) ==
    IF s.mode = "attr"
    THEN Cardinality(Indexes(w,"[",n)) - Cardinality(Indexes(w,"]",n))
    ELSE Cardinality(Indexes(w,"(",n)) - Cardinality(Indexes(w,")",n))
Legal(w) ==
    /\ \E i \in DOMAIN w : w[i] \notin Drop
    /\ \A i \in DOMAIN w : w[i] \notin Bad /\ Depth(w,i) >= 0
    /\ Depth(w,Len(w)) = 0
RECURSIVE Expected(_)
Expected(w) ==
    IF w = <<>> THEN <<>>
    ELSE (CASE Head(w) \in Drop \cup {"emptyHole"} -> <<>>
             [] Head(w) = "hole" -> <<"u","v">>
             [] OTHER -> <<Literal(Head(w))>>) \o Expected(Tail(w))

QuoteInit == \E m \in Modes : \E w \in Words(m) :
    s = [kind |-> "quote", mode |-> m, w |-> w, pos |-> 1, level |-> 0, ok |-> TRUE,
         seen |-> FALSE, out |-> <<>>, done |-> FALSE, accept |-> FALSE]
Scan ==
    IF s.done THEN s' = s
    ELSE IF s.pos > Len(s.w)
    THEN s' = [s EXCEPT !.done = TRUE,
                 !.accept = s.ok /\ s.level = 0 /\ (s.seen \/ Fault = 1)]
    ELSE LET t == s.w[s.pos]
             push == t = (IF s.mode = "attr" THEN "[" ELSE "(")
             pop == t = (IF s.mode = "attr" THEN "]" ELSE ")")
             skip == t \in {"comment","end","nl"}
             chunk == CASE skip \/ t = "emptyHole" -> <<>>
                         [] t = "hole" -> IF Fault = 2 THEN <<"v","u">> ELSE <<"u","v">>
                         [] OTHER -> <<Literal(t)>>
         IN s' = [s EXCEPT !.pos = @ + 1, !.out = @ \o chunk,
                   !.seen = @ \/ ~skip,
                   !.ok = @ /\ t \notin {"@", "$", "badHole", "eagerQuote"}
                            /\ (~pop \/ s.level > 0),
                   !.level = IF push THEN @+1 ELSE IF pop THEN @-1 ELSE @]

\* 14.1.1. Recognize one complete raw interpolation before the quote scan.
\* E is a parsed expression, X has a type without ToTokens.
Holes == (UNION {[1..n -> {"$", "(", ")", "E", "X"}] : n \in 0..4})
         \cup {<<"$id">>, <<"$","(","(","E",")",")">>, <<"$","(","E",")",")">>}
HoleLegal(w) == w \in {<<"$id">>, <<"$","(","E",")">>, <<"$","(","(","E",")",")">>}
HoleInit == \E w \in Holes :
    s = [kind |-> "splice", w |-> w, pos |-> 1, phase |-> "start", level |-> 0,
         done |-> FALSE, accept |-> FALSE]
ReadHole ==
    IF s.done THEN s' = s
    ELSE IF s.pos > Len(s.w)
    THEN s' = [s EXCEPT !.done = TRUE, !.accept = s.phase = "end" /\ s.level = 0]
    ELSE LET t == s.w[s.pos]
             push == s.phase = "open" /\ t = "("
             pop == s.phase = "close" /\ t = ")"
         IN s' = [s EXCEPT !.pos = @ + 1,
             !.level = IF push THEN @+1 ELSE IF pop THEN @-1 ELSE @,
             !.phase = CASE @ = "start" /\ t = "$id" -> "end"
                         [] @ = "start" /\ t = "$" -> "open"
                         [] push -> "open"
                         [] @ = "open" /\ s.level > 0 /\ t = "E" -> "close"
                         [] pop -> IF s.level = 1 THEN "end" ELSE "close"
                         [] OTHER -> "invalid"]

\* 14.2.1, 14.2.4. Well-formed names and body, effective result type.
Cases == [mp : BOOLEAN, isMacro : BOOLEAN, public : BOOLEAN, top : BOOLEAN,
          attr : BOOLEAN, arity : 0..3, typed : BOOLEAN, reexport : BOOLEAN,
          targetMP : BOOLEAN]
PackageLegal(c) ==
    /\ (c.isMacro => c.mp /\ c.top /\ c.public /\ c.typed
                   /\ c.arity = (IF c.attr THEN 2 ELSE 1))
    /\ (c.mp /\ c.public => c.isMacro)
    /\ (c.reexport => c.mp = c.targetMP)
CheckDecl(c) ==
    IF c.isMacro
    THEN c.top /\ c.mp /\ c.public /\ c.typed /\ c.arity \in 1..2
         /\ (c.attr = (c.arity = 2))
    ELSE ~(c.mp /\ c.public)
PackageInit == \E c \in Cases :
    s = [kind |-> "package", c |-> c, done |-> FALSE, accept |-> FALSE]
CheckPackage ==
    IF s.done THEN s' = s
    ELSE s' = [s EXCEPT !.done = TRUE,
         !.accept = CheckDecl(s.c) /\ (IF s.c.reexport
                       THEN IF s.c.mp THEN s.c.targetMP ELSE ~s.c.targetMP
                       ELSE Fault # 3)]

\* 14.2.2, 14.2.5. I and J are two Inner calls, U is unrelated.
\* G is generated by O. An event here is a completed atomic call.
Calls == {"I","J","O","G","U"}
Children == {"I","J"}
Edges == {<<"I","O">>, <<"J","O">>, <<"O","G">>}
RangeOf(h) == {h[i] : i \in DOMAIN h}
Required(h) == {x \in Calls \ RangeOf(h) :
                  \A e \in Edges : e[2] = x => e[1] \in RangeOf(h)}
Ready(h) == {x \in Calls \ RangeOf(h) :
                (x # "O" \/ Children \subseteq RangeOf(h) \/ Fault = 4)
             /\ (x # "G" \/ "O" \in RangeOf(h))
             /\ (Fault # 5 \/ x # "J" \/ "I" \in RangeOf(h))}
SetItem(x) == [key1 |-> x, key2 |-> IF x = "I" THEN 1 ELSE 2]
AssertParentContext(x) == IF x \in Children THEN "ok" ELSE "error"
GetChildMessages(mail) == {m \in mail : m.key1 \in Children}
OrderInit ==
    s = [kind |-> "order", h |-> <<>>, mail |-> {}, received |-> {},
         errors |-> {}, arg |-> <<>>, result |-> [x \in Children |-> ""]]
Run ==
    IF Len(s.h) = Cardinality(Calls) THEN s' = s
    ELSE \E x \in Ready(s.h) :
       s' = [s EXCEPT !.h = Append(@,x),
               !.errors = IF AssertParentContext(x) = "error" THEN @ \cup {x} ELSE @,
               !.mail = IF x \in Children /\ Fault # 6 THEN @ \cup {SetItem(x)} ELSE @,
               !.received = IF x = "O" THEN GetChildMessages(s.mail) ELSE @,
               !.result = IF x \in Children THEN [@ EXCEPT ![x] = x] ELSE @,
               !.arg = IF x = "O" THEN <<s.result["I"], "+", s.result["J"]>> ELSE @]
Ordered(h) == \A i \in DOMAIN h : \A e \in Edges :
                  h[i] = e[2] => \E j \in 1..(i-1) : h[j] = e[1]
ContextOK ==
    /\ s.errors = RangeOf(s.h) \ Children
    /\ IF "O" \in RangeOf(s.h)
       THEN s.received = {[key1 |-> "I", key2 |-> 1], [key1 |-> "J", key2 |-> 2]}
            /\ s.arg = <<"I","+","J">>
       ELSE s.received = {} /\ s.arg = <<>>

Init == HoleInit \/ QuoteInit \/ PackageInit \/ OrderInit
Next == CASE s.kind = "splice" -> ReadHole [] s.kind = "quote" -> Scan [] s.kind = "package" -> CheckPackage
          [] s.kind = "order" -> Run
Soundness ==
    CASE s.kind = "splice" -> (s.done /\ s.accept => HoleLegal(s.w))
      [] s.kind = "quote" -> (s.done /\ s.accept => Legal(s.w) /\ s.out = Expected(s.w))
      [] s.kind = "package" -> (s.done /\ s.accept => PackageLegal(s.c))
      [] s.kind = "order" -> Ordered(s.h) /\ Ready(s.h) \subseteq Required(s.h)
Completeness ==
    CASE s.kind = "splice" -> (s.done /\ HoleLegal(s.w) => s.accept)
      [] s.kind = "quote" -> (s.done /\ Legal(s.w) => s.accept /\ s.out = Expected(s.w))
      [] s.kind = "package" -> (s.done /\ PackageLegal(s.c) => s.accept)
      [] s.kind = "order" -> Required(s.h) \subseteq Ready(s.h)
Messages == IF s.kind = "order" THEN ContextOK ELSE TRUE
=============================================================================
