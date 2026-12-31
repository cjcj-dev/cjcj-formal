------------------------- MODULE LexParseRecovery -------------------------
EXTENDS Naturals, Sequences

(* Context-sensitive events. "q2" means the opening quote kind followed
   by two hashes. "other" includes the opposite quote in raw text. Surplus
   hashes stay outside the token (checked at byte level by Python and SMT).
   "hole" begins inside a single-line interpolation, excluding newlines.
   "quote" starts after quote(. The splice frame abstracts the expression
   parser, tracking its parentheses separately from literal quote tokens.
   "keep" and "take" model ConsumeUntilAny({SEMI, NL}, targetTokenConsumed).
   A pair close combines ConsumeUntil(false)'s return with the caller's Next.
   END is sticky, so each outstanding call can return without advancing it.
   Every prefix up to Limit is explored, including truncation at every depth.
   The rank is checked on all nonterminal transitions. *)
CONSTANTS Limit, Fault
VARIABLES mode, s, left, outcome, ok
vars == <<mode, s, left, outcome, ok>>
Sync == {"keep", "take"}
Modes == Sync \cup {"comment", "raw", "hole", "quote"}
Raw == {"r1", "r2"}
Strings == {"sq", "dq"}
Pairs == {"(", "[", "{"}
Closes == {")", "]", "}"}
Frame == Pairs \cup Strings \cup Raw \cup {"/*", "splice"}
Top == IF s = <<>> THEN "root" ELSE s[Len(s)]
Pop == SubSeq(s, 1, Len(s) - 1)

Init ==
    /\ mode \in Modes
    /\ s \in CASE mode \in Sync -> {<<>>}
               [] mode = "raw" -> {<<"r1">>, <<"r2">>}
               [] mode = "hole" -> {<<"{">>}
               [] mode = "quote" -> {<<"(">>}
               [] OTHER -> {<<"/*">>}
    /\ left = Limit /\ outcome = "run" /\ ok = TRUE

Alphabet ==
    CASE mode \in Sync -> Pairs \cup Closes \cup {";", "NL", "other"}
      [] mode = "quote" -> {"(", ")", "$(", "$id", "esc)", "esc(", "esc$", "other"}
      [] Top = "/*" -> {"/*", "*/", "other"}
      [] Top \in Raw -> {"q0", "q1", "q2", "q3", "other"}
      [] Top \in Strings -> Strings \cup {"holeOpen", "}", "escape", "other"}
      [] OTHER -> Strings \cup Raw \cup {"{", "}", "/*", "other"}

Mate(t) == CASE t = "(" \/ t = "splice" -> ")"
             [] t = "[" -> "]" [] t = "{" -> "}"
             [] t = "/*" -> "*/" [] OTHER -> t
Open(c) ==
    CASE c = "$(" -> "splice"
      [] c = "holeOpen" -> "{"
      [] c \in Frame /\ Top \notin Strings ->
           IF c = "/*" /\ Top = "/*" /\ Fault = "flatComment" THEN "none" ELSE c
      [] OTHER -> "none"
Close(c) ==
    CASE Top \in Raw -> c \in {"q2", "q3"} \/
                           (c = "q1" /\ (Top = "r1" \/ Fault = "shortRaw"))
      [] Fault = "escape" /\ c = "esc)" -> TRUE
      [] Fault = "brace" /\ Top \in Strings /\ c = "}" -> TRUE
      [] OTHER -> c = Mate(Top)
Stop(c) == mode \in Sync /\ c \in {";", "NL"} /\ (s = <<>> \/ Fault = "earlySync")

(* Independent relation checking both missed and premature closes. *)
Matches(c) ==
    \/ <<Top, c>> \in {<<"(", ")">>, <<"[", "]">>, <<"{", "}">>,
                       <<"splice", ")">>, <<"/*", "*/">>, <<"sq", "sq">>, <<"dq", "dq">>}
    \/ Top = "r1" /\ c \in {"q1", "q2", "q3"}
    \/ Top = "r2" /\ c \in {"q2", "q3"}

Rank(n, stack, state) == IF state = "run" THEN 2*n + Len(stack) + 1 ELSE 0
Progress == Rank(left', s', outcome') < Rank(left, s, outcome)

Read(c) ==
    /\ left > 0
    /\ s' = IF Close(c) THEN Pop
            ELSE IF Open(c) # "none" THEN Append(s, Open(c)) ELSE s
    /\ outcome' = IF Stop(c) THEN "sync"
                  ELSE IF mode \notin Sync /\ s' = <<>> THEN "closed" ELSE "run"
    /\ left' = IF (Stop(c) /\ mode = "keep" /\ c = ";") \/
                  (Fault = "stall" /\ c = "other") THEN left ELSE left - 1
    /\ ok' = (Progress
              /\ (Len(s') < Len(s) <=> Matches(c))
              /\ (Matches(c) => s' = SubSeq(s, 1, Len(s) - 1))
              /\ (c \in Pairs \cup Raw \cup {"/*"} => s' = Append(s, c))
              /\ (c \in Strings /\ Top = "{" => s' = Append(s, c))
              /\ (Top \in Strings /\ c \notin {Top, "holeOpen"} => s' = s)
              /\ (Top \in Raw /\ ~Matches(c) => s' = s)
              /\ (c = "$(" => s' = Append(s, "splice"))
              /\ (c = "holeOpen" => s' = Append(s, "{"))
              /\ (c \in {"esc)", "esc(", "esc$", "$id", "escape"} => s' = s)
              /\ (Stop(c) <=> mode \in Sync /\ s = <<>> /\ c \in {";", "NL"})
              /\ (left' = left <=> outcome' = "sync" /\ c = ";" /\ mode = "keep"))

End ==
    /\ left = 0
    /\ left' = left
    /\ IF mode \in Sync /\ s # <<>>
       THEN s' = Pop /\ outcome' = "run"
       ELSE s' = s /\ outcome' = IF mode \in Sync THEN "end" ELSE "truncated"
    /\ ok' = Progress

Next ==
    \/ /\ outcome = "run" /\ UNCHANGED mode
       /\ (End \/ (\E c \in Alphabet : Read(c)))
    \/ /\ outcome # "run" /\ UNCHANGED vars

Safety ==
    /\ ok /\ mode \in Modes /\ left \in 0..Limit
    /\ Len(s) + left <= Limit + 1
    /\ outcome \in {"run", "end", "sync", "closed", "truncated"}
    /\ \A i \in DOMAIN s :
           s[i] \in CASE mode \in Sync -> Pairs
                      [] mode = "quote" -> {"(", "splice"}
                      [] mode = "comment" -> {"/*"}
                      [] mode = "raw" -> Raw
                      [] OTHER -> Frame \ {"(", "[", "splice"}
    /\ (mode \notin Sync => (s = <<>> <=> outcome = "closed"))
    /\ (outcome \in {"sync", "end"} => mode \in Sync /\ s = <<>>)
    /\ (outcome = "truncated" => left = 0 /\ s # <<>>)
=============================================================================
