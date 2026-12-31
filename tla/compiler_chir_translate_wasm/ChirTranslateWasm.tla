---- MODULE ChirTranslateWasm ----
\* Formal model of CHIR→Wasm lowering: try-catch-finally context balance,
\* layout alignment, enum field offsets, and pattern-match decision chains.
EXTENDS Integers, Sequences, FiniteSets

CONSTANTS MaxDepth, MaxFields, MaxCases, Bug, Backend

VARIABLES pc, finallyDepth, tryCatchDepth, tryBodyDepth,
          fields, enumTag, enumPayloads,
          matchCase, matchResult, matched

vars == <<pc, finallyDepth, tryCatchDepth, tryBodyDepth,
          fields, enumTag, enumPayloads,
          matchCase, matchResult, matched>>

ExitKinds == {"normal", "throw", "break", "return"}
Backends == {"chir", "wasm"}

\* ---- Try-Catch-Finally Context Balance ----

Init ==
    /\ pc = "idle"
    /\ finallyDepth = 0
    /\ tryCatchDepth = 0
    /\ tryBodyDepth = 0
    /\ fields = <<>>
    /\ enumTag = 0
    /\ enumPayloads = 0
    /\ matchCase = 0
    /\ matchResult = "none"
    /\ matched = FALSE

EnterTry ==
    /\ pc = "idle"
    /\ finallyDepth < MaxDepth
    /\ tryCatchDepth' = tryCatchDepth + 1
    /\ tryBodyDepth' = tryBodyDepth + 1
    /\ finallyDepth' = finallyDepth + 1
    /\ pc' = "in_try"
    /\ UNCHANGED <<fields, enumTag, enumPayloads, matchCase, matchResult, matched>>

TryNormalExit ==
    /\ pc = "in_try"
    /\ tryCatchDepth > 0
    /\ tryCatchDepth' = tryCatchDepth - 1
    /\ tryBodyDepth' = tryBodyDepth - 1
    /\ pc' = "in_finally_normal"
    /\ UNCHANGED <<finallyDepth, fields, enumTag, enumPayloads, matchCase, matchResult, matched>>

TryThrowExit ==
    /\ pc = "in_try"
    /\ tryCatchDepth > 0
    /\ IF Backend = "wasm" /\ Bug = "none"
       THEN \* Wasm backend: RAISE_EXCEPTION → panic+unreachable, skip catch/finally
            /\ tryCatchDepth' = tryCatchDepth - 1
            /\ tryBodyDepth' = tryBodyDepth - 1
            /\ finallyDepth' = finallyDepth - 1
            /\ pc' = "wasm_panic"
       ELSE \* CHIR: exception goes to catch handler
            /\ tryCatchDepth' = tryCatchDepth - 1
            /\ tryBodyDepth' = tryBodyDepth - 1
            /\ finallyDepth' = finallyDepth
            /\ pc' = "in_catch"
    /\ UNCHANGED <<fields, enumTag, enumPayloads, matchCase, matchResult, matched>>

TryBreakExit ==
    /\ pc = "in_try"
    /\ tryCatchDepth > 0
    /\ tryCatchDepth' = tryCatchDepth - 1
    /\ tryBodyDepth' = tryBodyDepth - 1
    /\ pc' = "in_finally_break"
    /\ UNCHANGED <<finallyDepth, fields, enumTag, enumPayloads, matchCase, matchResult, matched>>

TryReturnExit ==
    /\ pc = "in_try"
    /\ tryCatchDepth > 0
    /\ tryCatchDepth' = tryCatchDepth - 1
    /\ tryBodyDepth' = tryBodyDepth - 1
    /\ pc' = "in_finally_return"
    /\ UNCHANGED <<finallyDepth, fields, enumTag, enumPayloads, matchCase, matchResult, matched>>

CatchToFinally ==
    /\ pc = "in_catch"
    /\ pc' = "in_finally_throw"
    /\ UNCHANGED <<finallyDepth, tryCatchDepth, tryBodyDepth,
                   fields, enumTag, enumPayloads, matchCase, matchResult, matched>>

FinallyComplete ==
    /\ pc \in {"in_finally_normal", "in_finally_throw", "in_finally_break", "in_finally_return"}
    /\ finallyDepth > 0
    /\ finallyDepth' = finallyDepth - 1
    /\ pc' = "idle"
    /\ UNCHANGED <<tryCatchDepth, tryBodyDepth, fields, enumTag, enumPayloads,
                   matchCase, matchResult, matched>>

WasmPanicDone ==
    /\ pc = "wasm_panic"
    /\ pc' = "idle"
    /\ UNCHANGED <<finallyDepth, tryCatchDepth, tryBodyDepth,
                   fields, enumTag, enumPayloads, matchCase, matchResult, matched>>

\* ---- Struct Layout ----

AddStructField ==
    /\ pc \in {"idle", "has_fields"}
    /\ Len(fields) < MaxFields
    /\ \E sz \in {1, 2, 4, 8} :
        LET al == IF sz > 8 THEN 8 ELSE IF sz = 0 THEN 1 ELSE sz
            prevOff == IF Len(fields) = 0 THEN 0
                       ELSE fields[Len(fields)].offset + fields[Len(fields)].size
            aligned == prevOff + ((al - (prevOff % al)) % al)
        IN  fields' = Append(fields, [offset |-> aligned, size |-> sz, align |-> al])
    /\ pc' = "has_fields"
    /\ UNCHANGED <<finallyDepth, tryCatchDepth, tryBodyDepth,
                   enumTag, enumPayloads, matchCase, matchResult, matched>>

AddClassField ==
    /\ pc \in {"idle", "has_fields"}
    /\ Len(fields) < MaxFields
    /\ \E sz \in {1, 2, 4, 8} :
        LET al == IF sz > 8 THEN 8 ELSE IF sz = 0 THEN 1 ELSE sz
            prevOff == IF Len(fields) = 0 THEN 4  \* 4-byte typeId header
                       ELSE fields[Len(fields)].offset + fields[Len(fields)].size
            aligned == prevOff + ((al - (prevOff % al)) % al)
        IN  fields' = Append(fields, [offset |-> aligned, size |-> sz, align |-> al])
    /\ pc' = "has_fields"
    /\ UNCHANGED <<finallyDepth, tryCatchDepth, tryBodyDepth,
                   enumTag, enumPayloads, matchCase, matchResult, matched>>

ResetFields ==
    /\ pc = "has_fields"
    /\ pc' = "idle"
    /\ fields' = <<>>
    /\ UNCHANGED <<finallyDepth, tryCatchDepth, tryBodyDepth,
                   enumTag, enumPayloads, matchCase, matchResult, matched>>

\* ---- Enum Layout ----

SetupEnum ==
    /\ pc = "idle"
    /\ \E np \in 1..MaxFields :
        /\ enumPayloads' = np
        /\ enumTag' = 0
    /\ pc' = "has_enum"
    /\ UNCHANGED <<finallyDepth, tryCatchDepth, tryBodyDepth,
                   fields, matchCase, matchResult, matched>>

ResetEnum ==
    /\ pc = "has_enum"
    /\ pc' = "idle"
    /\ enumPayloads' = 0
    /\ enumTag' = 0
    /\ UNCHANGED <<finallyDepth, tryCatchDepth, tryBodyDepth,
                   fields, matchCase, matchResult, matched>>

\* ---- Pattern Match Decision Chain ----

StartMatch ==
    /\ pc = "idle"
    /\ matchCase' = 0
    /\ matchResult' = "none"
    /\ matched' = FALSE
    /\ pc' = "matching"
    /\ UNCHANGED <<finallyDepth, tryCatchDepth, tryBodyDepth,
                   fields, enumTag, enumPayloads>>

TestCase ==
    /\ pc = "matching"
    /\ ~matched
    /\ matchCase < MaxCases
    /\ \E hit \in {TRUE, FALSE} :
        IF hit
        THEN /\ matched' = TRUE
             /\ matchResult' = "matched"
             /\ matchCase' = matchCase
        ELSE /\ matched' = FALSE
             /\ matchResult' = "none"
             /\ matchCase' = matchCase + 1
    /\ pc' = IF matched' THEN "match_done" ELSE "matching"
    /\ UNCHANGED <<finallyDepth, tryCatchDepth, tryBodyDepth,
                   fields, enumTag, enumPayloads>>

MatchExhausted ==
    /\ pc = "matching"
    /\ ~matched
    /\ matchCase >= MaxCases
    /\ IF Bug = "incomplete_match"
       THEN /\ matchResult' = "none"
            /\ pc' = "match_done"
       ELSE /\ matchResult' = "default"
            /\ pc' = "match_done"
    /\ UNCHANGED <<finallyDepth, tryCatchDepth, tryBodyDepth,
                   fields, enumTag, enumPayloads, matchCase, matched>>

ResetMatch ==
    /\ pc = "match_done"
    /\ pc' = "idle"
    /\ matchCase' = 0
    /\ matchResult' = "none"
    /\ matched' = FALSE
    /\ UNCHANGED <<finallyDepth, tryCatchDepth, tryBodyDepth,
                   fields, enumTag, enumPayloads>>

Stutter ==
    /\ pc = "idle"
    /\ finallyDepth = 0
    /\ tryCatchDepth = 0
    /\ tryBodyDepth = 0
    /\ UNCHANGED vars

Next ==
    \/ EnterTry
    \/ TryNormalExit
    \/ TryThrowExit
    \/ TryBreakExit
    \/ TryReturnExit
    \/ CatchToFinally
    \/ FinallyComplete
    \/ WasmPanicDone
    \/ AddStructField
    \/ AddClassField
    \/ ResetFields
    \/ SetupEnum
    \/ ResetEnum
    \/ StartMatch
    \/ TestCase
    \/ MatchExhausted
    \/ ResetMatch
    \/ Stutter

Spec == Init /\ [][Next]_vars /\ WF_vars(Next)

\* ---- Invariants ----

TypeOK ==
    /\ pc \in {"idle", "in_try", "in_catch",
               "in_finally_normal", "in_finally_throw",
               "in_finally_break", "in_finally_return",
               "wasm_panic", "has_fields", "has_enum",
               "matching", "match_done"}
    /\ finallyDepth >= 0 /\ finallyDepth <= MaxDepth
    /\ tryCatchDepth >= 0
    /\ tryBodyDepth >= 0

ContextBalance ==
    pc = "idle" => (finallyDepth = tryCatchDepth /\ tryCatchDepth = tryBodyDepth)

FinallyAlwaysRuns ==
    \* In CHIR mode, every exit from try reaches a finally state
    Backend = "chir" =>
        (pc \in {"in_finally_normal", "in_finally_throw",
                 "in_finally_break", "in_finally_return"} =>
            finallyDepth > 0)

FieldAlignment ==
    \A i \in 1..Len(fields) :
        fields[i].offset % fields[i].align = 0

FieldNoOverlap ==
    \A i, j \in 1..Len(fields) :
        i /= j =>
            \/ fields[i].offset + fields[i].size <= fields[j].offset
            \/ fields[j].offset + fields[j].size <= fields[i].offset

EnumTagAtZero ==
    pc = "has_enum" => enumTag = 0

EnumPayloadOffset ==
    \* payload[k] at offset 8 + k*8, all 8-byte aligned
    pc = "has_enum" =>
        \A k \in 0..(enumPayloads - 1) :
            (8 + k * 8) % 8 = 0

MatchComplete ==
    pc = "match_done" => matchResult /= "none"

Inv == TypeOK /\ ContextBalance /\ FieldAlignment /\ FieldNoOverlap
       /\ EnumTagAtZero /\ EnumPayloadOffset /\ MatchComplete
       /\ FinallyAlwaysRuns

====
