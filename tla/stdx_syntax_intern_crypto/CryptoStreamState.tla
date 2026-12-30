------------------------- MODULE CryptoStreamState -------------------------
EXTENDS Naturals, Sequences

\* A symbol records one input position's value. No primitive is evaluated.
\* "cipher" covers the plain update loop, "gcm" the decrypt tail loop.
CONSTANTS Limit, Tag
ASSUME /\ Limit \in Nat /\ Tag \in 1..Limit

Kinds == {"digest", "cipher", "gcm"}
Words == UNION {[1..n -> {0, 1}] : n \in 0..Limit}
VARIABLES kind, closed, fed, tail, receipt, message, outcome, reply, expected
ctx == <<closed, fed, tail, receipt>>
vars == <<kind, ctx, message, outcome, reply, expected>>

\* receipt is a list of successful finalizations, each labelled with the
\* transcript passed to Update. << <<>> >> distinguishes empty from absent.
Fresh ==
    /\ closed = FALSE /\ fed = <<>> /\ tail = <<>> /\ receipt = <<>>
    /\ message = <<>> /\ outcome = "open"
    /\ reply = "ready" /\ expected = "ready"

Init == kind \in Kinds /\ Fresh

\* The independent observer retains the unsplit input and predicts whether
\* an attempt should be accepted, rejected, or terminate in a stream error.
Observe(c, final, badSize, nativeOK) ==
    LET want == CASE outcome # "open" \/ badSize -> "reject"
                    [] ~final -> "updated"
                    [] ~nativeOK \/ (kind = "gcm" /\ Len(message) < Tag) -> "error"
                    [] OTHER -> "done"
    IN /\ expected' = want
       /\ message' = IF want = "updated" THEN message \o c ELSE message
       /\ outcome' = IF want \in {"done", "error"} THEN want ELSE outcome

Reject == /\ UNCHANGED ctx /\ reply' = "reject"

\* sm4.cj:644-688. Drain the old tail before taking data from a long
\* read. For a short read, move just the overflow out of the old tail.
Feed(c) ==
    LET n == Len(c)
        t == Len(tail)
        overflow == t + n - Tag
    IN CASE kind # "gcm" -> <<fed \o c, tail>>
         [] t + n <= Tag -> <<fed, tail \o c>>
         [] n >= Tag -> <<fed \o tail \o SubSeq(c, 1, n - Tag),
                          SubSeq(c, n - Tag + 1, n)>>
         [] OTHER -> <<fed \o SubSeq(tail, 1, overflow),
                       SubSeq(tail, overflow + 1, t) \o c>>

Update(c) ==
    /\ closed \/ Len(message) + Len(c) <= Limit
    /\ Observe(c, FALSE, FALSE, TRUE)
    /\ IF closed THEN Reject
       ELSE /\ reply' = "updated"
            /\ fed' = Feed(c)[1] /\ tail' = Feed(c)[2]
            /\ UNCHANGED <<closed, receipt>>

Finish(badSize, nativeOK) ==
    /\ badSize => kind = "digest"
    /\ ~nativeOK => kind = "gcm"
    /\ Observe(<<>>, TRUE, badSize, nativeOK)
    /\ IF closed \/ badSize THEN Reject
       ELSE /\ closed' = TRUE /\ UNCHANGED <<fed, tail>>
            /\ IF kind = "gcm" /\ (Len(tail) < Tag \/ ~nativeOK)
               THEN /\ reply' = "error" /\ UNCHANGED receipt
               ELSE /\ reply' = "done" /\ receipt' = Append(receipt, fed)

\* Reset represents successful digest reset or a fresh SM4 invocation.
Reset == /\ kind = "digest" \/ closed
         /\ closed' = FALSE /\ fed' = <<>> /\ tail' = <<>> /\ receipt' = <<>>
         /\ message' = <<>> /\ outcome' = "open"
         /\ reply' = "ready" /\ expected' = "ready"

Next ==
    /\ UNCHANGED kind
    /\ \/ \E c \in Words : Update(c)
       \/ \E b, ok \in BOOLEAN : Finish(b, ok)
       \/ Reset

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ kind \in Kinds /\ closed \in BOOLEAN
    /\ message \in Words /\ fed \in Words /\ tail \in Words
    /\ receipt \in Seq(Words)
    /\ outcome \in {"open", "done", "error"}
    /\ reply \in {"ready", "updated", "reject", "done", "error"}

NoReuseWithoutReset ==
    /\ reply = expected
    /\ closed = (outcome # "open")
    /\ Len(receipt) <= 1

PayloadLength ==
    IF kind # "gcm" THEN Len(message)
    ELSE IF Len(message) < Tag THEN 0 ELSE Len(message) - Tag

ChunkEquivalence ==
    /\ fed \o tail = message
    /\ Len(fed) = PayloadLength
    /\ IF outcome = "done"
       THEN receipt = <<SubSeq(message, 1, PayloadLength)>>
       ELSE receipt = <<>>

ResetClears == reply = "ready" => Fresh
=============================================================================
