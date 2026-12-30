------------------------- MODULE JsonParserState -------------------------
EXTENDS Naturals, Sequences

\* Token abstraction of native.cj parseJson, parseJsonObject and parseJsonArray.
\* Python checks the lexer. A bad string, number or literal yields "bad".
CONSTANT MaxDepth
VARIABLES stack, mode, pending
vars == <<stack, mode, pending>>

Atoms == {"string", "number", "literal"}
Tokens == Atoms \cup {"[", "]", "{", "}", ",", ":", "ws", "bad", "eof"}
Modes == {"value", "firstItem", "firstKey", "key", "colon", "after",
          "accept", "reject"}
Init == stack = <<>> /\ mode = "value" /\ pending = <<"v", "end">>

\* stack holds opening delimiters, innermost first. "first" allows an
\* empty container. A comma switches to a mandatory key or value instead.
Parse(t) ==
    LET top == IF stack = <<>> THEN "root" ELSE Head(stack)
        want == mode \in {"value", "firstItem"}
        stay(m) == <<stack, m>>
    IN CASE t = "ws" -> stay(mode)
         [] want /\ t \in Atoms -> stay("after")
         [] want /\ t \in {"[", "{"} /\ Len(stack) < MaxDepth ->
              << <<t>> \o stack, IF t = "[" THEN "firstItem" ELSE "firstKey" >>
         [] mode \in {"firstKey", "key"} /\ t = "string" -> stay("colon")
         [] mode = "colon" /\ t = ":" -> stay("value")
         [] mode = "after" /\ top # "root" /\ t = "," ->
              stay(IF top = "[" THEN "value" ELSE "key")
         [] mode \in {"firstItem", "after"} /\ top = "[" /\ t = "]" ->
              <<Tail(stack), "after">>
         [] mode \in {"firstKey", "after"} /\ top = "{" /\ t = "}" ->
              <<Tail(stack), "after">>
         [] top = "root" /\ mode = "after" /\ t = "eof" -> stay("accept")
         [] OTHER -> stay("reject")

\* Independent predictive grammar. A member expands to key : v, an
\* array continuation to (, v)* ], and an object continuation to (, member)* }.
Bad == <<"error">>
Grammar(t) ==
    LET sym == Head(pending)
        rest == Tail(pending)
        value == sym \in {"v", "items?"}
        cont == IF sym = "items?" THEN <<"items">> \o rest ELSE rest
        \* A value has one continuation per surrounding container plus end.
        room == Len(cont) <= MaxDepth
    IN CASE t = "ws" -> pending
         [] value /\ t \in Atoms -> cont
         [] value /\ t = "[" /\ room -> <<"items?">> \o cont
         [] value /\ t = "{" /\ room -> <<"members?">> \o cont
         [] sym \in {"members?", "name"} /\ t = "string" ->
             <<":", "v", "members">> \o rest
         [] sym = ":" /\ t = ":" -> rest
         [] sym = "members" /\ t = "," -> <<"name">> \o rest
         [] sym = "items" /\ t = "," -> <<"v">> \o pending
         [] sym \in {"members?", "members"} /\ t = "}" -> rest
         [] sym \in {"items?", "items"} /\ t = "]" -> rest
         [] sym = "end" /\ t = "eof" -> rest
         [] OTHER -> Bad

Next ==
    IF mode \in {"accept", "reject"} THEN UNCHANGED vars
    ELSE \E t \in Tokens :
        /\ stack' = Parse(t)[1] /\ mode' = Parse(t)[2]
        /\ pending' = Grammar(t)

Spec == Init /\ [][Next]_vars
TypeOK == /\ mode \in Modes
          /\ stack \in Seq({"[", "{"})
          /\ pending \in Seq({"v", "end", "items?", "items", "members?",
                              "members", "name", ":", "error"})
DepthBound == Len(stack) <= MaxDepth /\ Len(pending) <= MaxDepth + 3
ContextOK ==
    /\ (mode \in {"firstKey", "key", "colon"} =>
           stack # <<>> /\ Head(stack) = "{")
    /\ (mode = "firstItem" => stack # <<>> /\ Head(stack) = "[")
    /\ (mode = "accept" => stack = <<>>)
GrammarAgreement ==
    /\ (mode = "reject" <=> pending = Bad)
    /\ (mode = "accept" <=> pending = <<>>)
    /\ (mode = "after" /\ stack = <<>> <=> pending = <<"end">>)
=============================================================================
