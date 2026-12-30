-------------------------- MODULE LexParseProgress --------------------------
(* Lexer nesting and parser recovery progress, cjcj HEAD 042dc4a365.

   mode = "lex": packages/lex/src/Lexer.cj.  Input is revealed one delimiter at
   a time; the source's recursive scanners are an explicit stack of contexts:
     cmt   ScanMultiLineComment (one entry per level)   raw  ScanMultiLineRawString
     str   ScanStringOrJString                          mls  ScanMultiLineString
     hole  ScanInterpolationString                      brace nested "{" in a hole
   A failed hole or string returns false to its caller, up to the nearest
   multi-line string, which keeps scanning (Unwind).
   Symbols: CO "/*"  CC "*/"  Q quote  MQ triple quote  RO #"  RQ "#  IO ${
            LB {  RB }  NL newline  BAD invalid UTF-8 (consumes >= 1 byte)  X other

   mode = "parse": the ParseClassBody loop, CheckSkipRcurOrPrematureEnd,
   DetectPrematureEnd (the "deadlocked" watchdog), ImplementConsumeStrategy,
   ConsumeUntilAny, ConsumeCommon and SkipPairedBrackets in packages/parse.
   Any declaration may fail without consuming a token (adversarial).

   Abstractions: digraphs are atomic, and line comments, escapes and J-strings
   are omitted. *)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS MaxLen,      \* maximum number of input symbols
          EofGuard,    \* scanners stop at currentChar == -1
          PopGuard,    \* "}" only closes an open hole or brace
          Watchdog,    \* DetectPrematureEnd tests "deadlocked"
          LateBroken   \* ParseClassBody sets HAS_BROKEN only after its loop

VARIABLES mode, cursor, prevCursor, stack, opens, closes, err, done, underflow,
          stall, la, phase, dead

vars == <<mode, cursor, prevCursor, stack, opens, closes, err, done, underflow,
          stall, la, phase, dead>>

Chars == {"CO", "CC", "Q", "MQ", "RO", "RQ", "IO", "LB", "RB", "NL", "BAD", "X"}
Ctxs == {"cmt", "raw", "str", "mls", "hole", "brace"}
Toks == {"decl", "other", "lp", "rp", "lb", "rb", "nl"}
Closers == {"rp", "rb"}

Top(s) == IF Len(s) = 0 THEN "base" ELSE s[Len(s)]
Pop(s) == IF Len(s) = 0 THEN s ELSE SubSeq(s, 1, Len(s) - 1)

(* Longest prefix ending in a multi-line string, or empty. *)
Unwind(s) ==
  LET ms == {i \in 1..Len(s) : s[i] = "mls"}
  IN  IF ms = {} THEN <<>>
      ELSE SubSeq(s, 1, CHOOSE i \in ms : \A j \in ms : j <= i)

(* allowNewLine: true outside strings, else decided by the innermost string. *)
AllowNL(s) ==
  LET ss == {i \in 1..Len(s) : s[i] \in {"str", "mls"}}
  IN  \/ ss = {}
      \/ s[CHOOSE i \in ss : \A j \in ss : j <= i] = "mls"

(* Effect of symbol c in context t: a context to push, or an action. *)
Effect(t, c) ==
  CASE c = "BAD" -> "bad"
    [] t = "cmt" /\ c = "CO" -> "cmt"
    [] t = "cmt" /\ c = "CC" -> "pop"
    [] t = "cmt" /\ c = "NL" -> "line"
    [] t = "raw" /\ c = "RQ" -> "pop"
    [] t = "mls" /\ c = "MQ" -> "pop"
    [] t \in {"str", "mls"} /\ c = "IO" -> "hole"
    [] t = "str" /\ c \in {"Q", "MQ", "RO", "RQ"} -> "pop"
    [] t = "str" /\ c = "NL" -> "fail"
    [] t \in {"base", "hole", "brace"} /\ c = "CO" -> "cmt"
    [] t \in {"base", "hole", "brace"} /\ c \in {"Q", "RQ"} -> "str"
    [] t \in {"base", "hole", "brace"} /\ c = "MQ" -> "mls"
    [] t \in {"base", "hole", "brace"} /\ c = "RO" -> "raw"
    [] t \in {"hole", "brace"} /\ c \in {"LB", "IO"} -> "brace"
    [] t \in {"hole", "brace"} /\ c = "RB" -> "pop"
    [] t \in {"hole", "brace"} /\ c = "NL" -> "line"
    [] t = "base" /\ c = "RB" /\ ~PopGuard -> "pop"
    [] OTHER -> "skip"

Init ==
  /\ mode \in {"lex", "parse"}
  /\ cursor = 0 /\ prevCursor = 0 /\ stack = <<>>
  /\ opens = 0 /\ closes = 0
  /\ err = FALSE /\ done = FALSE /\ underflow = FALSE
  /\ stall = 0 /\ phase = "body" /\ dead = FALSE
  /\ IF mode = "lex" THEN la = "none" ELSE la \in Toks \cup {"end"}

----------------------------------------------------------------------------
LexRead ==
  /\ mode = "lex" /\ ~done /\ cursor < MaxLen
  /\ \E c \in Chars :
       LET e == Effect(Top(stack), c)
           failed == e = "fail" \/ (e = "line" /\ ~AllowNL(stack) /\ (~err \/ Top(stack) # "cmt"))
       IN /\ stack' = IF e \in Ctxs THEN Append(stack, e)
                      ELSE IF e = "pop" THEN Pop(stack)
                      ELSE IF failed THEN Unwind(stack) ELSE stack
          /\ opens' = IF e \in Ctxs THEN opens + 1 ELSE opens
          /\ closes' = IF e = "pop" THEN closes + 1 ELSE closes
          /\ underflow' = (underflow \/ (e = "pop" /\ Len(stack) = 0))
          /\ err' = (err \/ failed \/ e = "bad")
  /\ cursor' = cursor + 1 /\ prevCursor' = cursor /\ stall' = 0
  /\ UNCHANGED <<mode, done, la, phase, dead>>

(* End of input: each step unwinds at least one scanner, then Scan returns END. *)
LexEof ==
  /\ mode = "lex" /\ ~done
  /\ prevCursor' = cursor
  /\ IF Len(stack) = 0
     THEN done' = TRUE /\ UNCHANGED <<stack, err, stall>>
     ELSE IF EofGuard
     THEN /\ stack' = IF Top(stack) = "mls" THEN Unwind(Pop(stack)) ELSE Unwind(stack)
          /\ err' = TRUE
          /\ UNCHANGED <<done, stall>>
     ELSE stall < 2 /\ stall' = stall + 1 /\ UNCHANGED <<stack, err, done>>
  /\ UNCHANGED <<mode, cursor, opens, closes, underflow, la, phase, dead>>

----------------------------------------------------------------------------
(* Next(): consume la and load the following token.  END stays END.  Loading a
   token in PeekView clears the watchdog. *)
Advance ==
  /\ dead' = FALSE
  /\ prevCursor' = cursor
  /\ IF la = "end" THEN UNCHANGED <<cursor, la, stall>>
     ELSE /\ cursor' = cursor + 1
          /\ stall' = 0
          /\ la' \in (IF cursor + 1 >= MaxLen THEN {"end"} ELSE Toks \cup {"end"})

Stay == prevCursor' = cursor /\ UNCHANGED <<cursor, la, dead, stall>>

(* Loop head: SkipNLOrSemi, then CheckSkipRcurOrPrematureEnd. *)
ParseBody ==
  /\ mode = "parse" /\ ~done /\ phase = "body"
  /\ IF la = "nl" THEN Advance /\ UNCHANGED <<phase, done, err>>
     ELSE IF la = "rb" THEN Advance /\ done' = TRUE /\ UNCHANGED <<phase, err>>
     ELSE IF (Watchdog /\ dead) \/ la = "end"
     THEN IF LateBroken
          THEN Advance /\ done' = TRUE /\ err' = TRUE /\ UNCHANGED phase
          ELSE /\ stall < 2 /\ stall' = stall + 1 /\ phase' = "decl"
               /\ prevCursor' = cursor /\ dead' = FALSE
               /\ UNCHANGED <<cursor, la, done, err>>
     ELSE /\ stall < 2 /\ stall' = stall + 1 /\ phase' = "decl" /\ dead' = TRUE
          /\ prevCursor' = cursor /\ UNCHANGED <<cursor, la, done, err>>
  /\ UNCHANGED <<mode, stack, opens, closes, underflow>>

(* ParseDeclWithModifiers: parse, fail in place, or start recovery. *)
ParseDecl ==
  /\ mode = "parse" /\ ~done /\ phase = "decl"
  /\ IF la = "decl"
     THEN /\ phase' = "body"
          /\ \/ Advance /\ UNCHANGED err
             \/ Stay /\ err' = TRUE
     ELSE Stay /\ err' = TRUE /\ phase' = "consume"
  /\ UNCHANGED <<mode, stack, opens, closes, done, underflow>>

(* ConsumeUntilAny(SeeingDecl || RCURL); stack holds SkipPairedBrackets targets. *)
ParseConsume ==
  /\ mode = "parse" /\ ~done /\ phase = "consume"
  /\ IF Len(stack) = 0 /\ la \in {"decl", "rb", "end"}
     THEN Stay /\ phase' = "body" /\ UNCHANGED <<stack, opens, closes>>
     ELSE /\ Advance /\ UNCHANGED phase
          /\ IF la = "lp" \/ la = "lb"
             THEN /\ stack' = Append(stack, IF la = "lp" THEN "rp" ELSE "rb")
                  /\ opens' = opens + 1 /\ UNCHANGED closes
             ELSE IF Len(stack) > 0 /\ (la = Top(stack) \/ la = "end")
             THEN stack' = Pop(stack) /\ closes' = closes + 1 /\ UNCHANGED opens
             ELSE UNCHANGED <<stack, opens, closes>>
  /\ UNCHANGED <<mode, done, err, underflow>>

Next == LexRead \/ LexEof \/ ParseBody \/ ParseDecl \/ ParseConsume

Spec == Init /\ [][Next]_vars

----------------------------------------------------------------------------
TypeOK ==
  /\ mode \in {"lex", "parse"}
  /\ cursor \in 0..MaxLen /\ prevCursor \in 0..MaxLen
  /\ \A i \in 1..Len(stack) : stack[i] \in (IF mode = "lex" THEN Ctxs ELSE Closers)
  /\ la \in Toks \cup {"end", "none"}
  /\ phase \in {"body", "decl", "consume"}
  /\ stall \in 0..2

(* The cursor never moves back.  Every lexer step advances, unwinds or stops.
   A parser body iteration may consume nothing at most once in a row. *)
MonotonicCursorProgress ==
  /\ cursor >= prevCursor
  /\ stall <= (IF mode = "lex" THEN 0 ELSE 1)

BoundedNestingDepth ==
  /\ ~underflow
  /\ Len(stack) <= cursor
  /\ done => Len(stack) = 0

(* opens and closes count delimiters, independently of the unwinding stack. *)
BalancedDelimitersOnValidInput ==
  /\ (mode = "lex" /\ ~err) => opens = closes + Len(stack)
  /\ (mode = "lex" /\ done /\ ~err) => opens = closes
=============================================================================
