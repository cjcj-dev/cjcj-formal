------------------------ MODULE LspFramingRecovery ------------------------
(***************************************************************************)
(* cjcj-tools packages/lsp/protocol/src/Framing.cj, class MessageFramer,   *)
(* driven by the read loop of packages/lsp/server/src/main.cj: read a      *)
(* chunk, FeedChunk, then TryReadMessage until it returns None; a framing  *)
(* exception is answered with -32700 and TryReadMessage is called again.   *)
(*                                                                         *)
(* The byte stream is abstracted to tokens:                                *)
(*   junk  a unit of an over-long header line preceding Content-Length     *)
(*   hdr   the complete "Content-Length: <value>" line                     *)
(*   sep   the blank line that ends the header block                       *)
(*   body  one unit of body text, which contains no line break             *)
(* A hdr token starts a line unless a body token precedes it: that is how  *)
(* leftover body text hides the next header from trimmed.startsWith.       *)
(* Reads split the stream at any token, not inside a token.                *)
(*                                                                         *)
(* ResyncScan = FALSE is the production code.  After a header whose length *)
(* is unknown it consumes only the header block, so the body is parsed as  *)
(* the start of the next header.  ResyncScan = TRUE is the intended        *)
(* protocol: drop input up to the next well-formed Content-Length line.    *)
(* That scan is sound for JSON bodies, where a raw line break cannot occur *)
(* inside a string and so no body can contain such a line.                 *)
(*                                                                         *)
(* $/cancelRequest: the server is one sequential loop that ignores the     *)
(* notification, so a cancel cannot race the reply it refers to; what is   *)
(* checked is that it neither produces nor suppresses a reply.             *)
(***************************************************************************)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS NumFrames, MaxHeader, MaxContent, MaxChunk,
          ResyncScan,       \* scan for the next header after a bad one
          DiscardOversize,  \* skip the body of an oversized frame
          BoundLength,      \* reject Content-Length > MaxContent
          KeepRemainder,    \* keep bytes that follow a delivered body
          WaitForBody,      \* deliver only complete bodies
          ReplyToCancel     \* defect: answer the notification

Frames == 1..NumFrames
Kinds  == {"req", "cancel", "over", "bad", "junk"}

BodyLen(k) == CASE k = "req" -> 2
                [] k = "over" -> MaxContent + 1
                [] OTHER -> 1

Tok(t, f, n) == [t |-> t, f |-> f, n |-> n]

BodyOf(f, k) == [n \in 1..BodyLen(k) |-> Tok("body", f, n)]

FrameOf(f, k) ==
  (IF k = "junk" THEN [n \in 1..(MaxHeader + 1) |-> Tok("junk", f, n)] ELSE <<>>)
    \o <<Tok("hdr", f, 0), Tok("sep", f, 0)>> \o BodyOf(f, k)

RECURSIVE Concat(_, _)
Concat(ks, i) == IF i > NumFrames THEN <<>> ELSE FrameOf(i, ks[i]) \o Concat(ks, i + 1)

VARIABLES kinds, stream, fed, pending, contentLength, discard, resync,
          mode, delivered, replies

vars == <<kinds, stream, fed, pending, contentLength, discard, resync,
          mode, delivered, replies>>

Init ==
  /\ kinds \in [Frames -> Kinds]
  /\ stream = Concat(kinds, 1)
  /\ fed = 0
  /\ pending = <<>>
  /\ contentLength = 0
  /\ discard = 0
  /\ resync = FALSE
  /\ mode = "feed"
  /\ delivered = <<>>
  /\ replies = [f \in Frames |-> 0]

----------------------------------------------------------------------------
Min(a, b) == IF a < b THEN a ELSE b

MinOf(S) == CHOOSE x \in S : \A y \in S : x <= y

Drop(s, n) == IF n >= Len(s) THEN <<>> ELSE SubSeq(s, n + 1, Len(s))

Seps     == {i \in 1..Len(pending) : pending[i].t = "sep"}
Boundary == IF Seps = {} THEN 0 ELSE MinOf(Seps)

\* hdr tokens of the current header block that TryReadMessage recognises
LineHdrs == {i \in 1..(Boundary - 1) :
               /\ pending[i].t = "hdr"
               /\ (i = 1 \/ pending[i - 1].t # "body")}

HeaderFrame  == pending[MinOf(LineHdrs)].f
HeaderOk     == LineHdrs # {} /\ kinds[HeaderFrame] # "bad"
HeaderLength == BodyLen(kinds[HeaderFrame])

\* hdr tokens the resynchronising scan accepts, wherever they start
ScanHits == {i \in 1..Len(pending) :
               pending[i].t = "hdr" /\ kinds[pending[i].f] # "bad"}

Parsing == mode = "drain" /\ ~resync /\ contentLength = 0

----------------------------------------------------------------------------
FeedChunk(n) ==
  /\ mode = "feed" /\ fed + n <= Len(stream)
  /\ LET bytes == SubSeq(stream, fed + 1, fed + n) IN
       IF discard >= n
         THEN discard' = discard - n /\ UNCHANGED pending
         ELSE discard' = 0 /\ pending' = pending \o Drop(bytes, discard)
  /\ fed' = fed + n
  /\ mode' = "drain"
  /\ UNCHANGED <<kinds, stream, contentLength, resync, delivered, replies>>

ResyncFound ==
  /\ mode = "drain" /\ resync /\ ScanHits # {}
  /\ pending' = Drop(pending, MinOf(ScanHits) - 1)
  /\ resync' = FALSE
  /\ UNCHANGED <<kinds, stream, fed, contentLength, discard, mode, delivered, replies>>

ResyncMore ==
  /\ mode = "drain" /\ resync /\ ScanHits = {}
  /\ pending' = <<>>
  /\ mode' = "feed"
  /\ UNCHANGED <<kinds, stream, fed, contentLength, discard, resync, delivered, replies>>

HeaderIncomplete ==
  /\ Parsing /\ Boundary = 0 /\ Len(pending) <= MaxHeader
  /\ mode' = "feed"
  /\ UNCHANGED <<kinds, stream, fed, pending, contentLength, discard, resync,
                 delivered, replies>>

HeaderTooLarge ==
  /\ Parsing /\ Boundary = 0 /\ Len(pending) > MaxHeader
  /\ pending' = <<>>
  /\ resync' = ResyncScan
  /\ UNCHANGED <<kinds, stream, fed, contentLength, discard, mode, delivered, replies>>

RejectHeader ==
  /\ Parsing /\ Boundary > 0 /\ ~HeaderOk
  /\ pending' = Drop(pending, Boundary)
  /\ resync' = ResyncScan
  /\ UNCHANGED <<kinds, stream, fed, contentLength, discard, mode, delivered, replies>>

RejectOversize ==
  /\ Parsing /\ Boundary > 0 /\ HeaderOk
  /\ BoundLength /\ HeaderLength > MaxContent
  /\ LET rest == Drop(pending, Boundary) IN
       IF ~DiscardOversize
         THEN pending' = rest /\ UNCHANGED discard
         ELSE IF Len(rest) <= HeaderLength
           THEN pending' = <<>> /\ discard' = HeaderLength - Len(rest)
           ELSE pending' = Drop(rest, HeaderLength) /\ UNCHANGED discard
  /\ UNCHANGED <<kinds, stream, fed, contentLength, resync, mode, delivered, replies>>

AcceptHeader ==
  /\ Parsing /\ Boundary > 0 /\ HeaderOk
  /\ BoundLength => HeaderLength <= MaxContent
  /\ contentLength' = HeaderLength
  /\ pending' = Drop(pending, Boundary)
  /\ UNCHANGED <<kinds, stream, fed, discard, resync, mode, delivered, replies>>

BodyIncomplete ==
  /\ mode = "drain" /\ contentLength > 0 /\ Len(pending) < contentLength
  /\ WaitForBody \/ pending = <<>>
  /\ mode' = "feed"
  /\ UNCHANGED <<kinds, stream, fed, pending, contentLength, discard, resync,
                 delivered, replies>>

Deliver ==
  /\ mode = "drain" /\ contentLength > 0
  /\ \/ Len(pending) >= contentLength
     \/ ~WaitForBody /\ pending # <<>>
  /\ LET body == SubSeq(pending, 1, Min(contentLength, Len(pending)))
         f    == body[1].f IN
       /\ delivered' = Append(delivered, body)
       /\ replies' = IF kinds[f] = "cancel" /\ ~ReplyToCancel THEN replies
                     ELSE [replies EXCEPT ![f] = @ + 1]
  /\ pending' = IF KeepRemainder THEN Drop(pending, contentLength) ELSE <<>>
  /\ contentLength' = 0
  /\ UNCHANGED <<kinds, stream, fed, discard, resync, mode>>

Next ==
  \/ \E n \in 1..MaxChunk : FeedChunk(n)
  \/ ResyncFound \/ ResyncMore
  \/ HeaderIncomplete \/ HeaderTooLarge \/ RejectHeader \/ RejectOversize
  \/ AcceptHeader \/ BodyIncomplete \/ Deliver

Spec == Init /\ [][Next]_vars

----------------------------------------------------------------------------
Max(a, b) == IF a > b THEN a ELSE b

TypeOK ==
  /\ kinds \in [Frames -> Kinds]
  /\ fed \in 0..Len(stream)
  /\ mode \in {"feed", "drain"}
  /\ resync \in BOOLEAN
  /\ discard \in Nat /\ contentLength \in Nat

\* Whatever length the peer announces, buffering stays bounded.
BoundedBuffer ==
  /\ contentLength <= MaxContent
  /\ Len(pending) <= Max(MaxHeader, MaxContent) + MaxChunk

DiscardImpliesEmpty == discard > 0 => pending = <<>>

FrameAt(i) == delivered[i][1].f

DeliveredIntact ==
  \A i \in 1..Len(delivered) : delivered[i] = BodyOf(FrameAt(i), kinds[FrameAt(i)])

FifoOrder ==
  \A i, j \in 1..Len(delivered) : i < j => FrameAt(i) < FrameAt(j)

WasDelivered(f) == \E i \in 1..Len(delivered) : FrameAt(i) = f

Drained == mode = "feed" /\ fed = Len(stream)

\* Resynchronisation: a rejected frame never costs a later well-formed one.
NoValidFrameLost ==
  Drained => \A f \in Frames : kinds[f] \in {"req", "cancel"} => WasDelivered(f)

OneReplyPerRequest ==
  \A f \in Frames :
    replies[f] = IF WasDelivered(f) /\ kinds[f] # "cancel" THEN 1 ELSE 0
=============================================================================
