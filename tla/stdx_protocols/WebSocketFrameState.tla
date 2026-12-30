------------------------ MODULE WebSocketFrameState ------------------------
(***************************************************************************)
(* WebSocket endpoint of cangjie-stdx (HEAD 1d65f0de): WebSocket.read,     *)
(* checkFragmentationState, validateTextFrameUtf8, validateCloseFrame,     *)
(* writeFrame, writeCloseFrame, failTheWebSocketConnection (websocket.cj), *)
(* frame types (websocket_frame.cj), Utf8Validator (websocket_utf8.cj) and *)
(* the drain-then-close teardown of websocket_conn.cj.                     *)
(*                                                                         *)
(* The peer is untrusted: any frame may arrive in any state. One reader    *)
(* and one writer run concurrently; the API documents read() and write()   *)
(* as not thread-safe against themselves.                                  *)
(*                                                                         *)
(* All flags TRUE is the fixed protocol checked by the .cfg.               *)
(*   RequireMinimalLength    reject a payload length not encoded in the    *)
(*                           minimal number of bytes; HEAD accepts it      *)
(*                                                          [FIND WS-1]    *)
(*   StopReadAfterClose      no frame is delivered after the peer's Close; *)
(*                           HEAD keeps delivering          [FIND WS-2]    *)
(*   ValidateSentClose       never send a Close that this same read()      *)
(*                           would reject; HEAD does        [FIND WS-3]    *)
(*   SingleCloseFrame        at most one Close is sent; HEAD sends another *)
(*                           when read() fails afterwards   [FIND WS-4]    *)
(* The remaining flags hold at HEAD; FALSE is a negative control.          *)
(***************************************************************************)
EXTENDS Integers, Sequences

CONSTANTS Bytes, MaxMsg,
          RequireMinimalLength, StopReadAfterClose, ValidateSentClose,
          SingleCloseFrame, RejectFragmentedControl, BoundControlLength,
          CheckContinuation, CheckInterleave, KeepValidatorState,
          ConstrainFirstContinuation, CheckUtf8Complete, RecheckCloseInWrite

VARIABLES phase, frag, inText, utf8, msgKind, msg, peerClosed, sentClose,
          closes, writing, lastRead, lastSent, fail

vars == <<phase, frag, inText, utf8, msgKind, msg, peerClosed, sentClose,
          closes, writing, lastRead, lastSent, fail>>

Control == {"CLOSE", "PING", "PONG"}
Fresh == [ok |-> TRUE, rem |-> 0, lo |-> 128, hi |-> 191]
NoRead == [type |-> "none", fin |-> TRUE, prev |-> "NONE", after |-> FALSE,
           enc |-> "min", len |-> "ok", text |-> FALSE, msg |-> <<>>]
NoSent == [type |-> "none", after |-> FALSE, body |-> "ok"]
NoFail == [why |-> "none", fin |-> FALSE, msg |-> <<>>]

(* ---- frames ---- *)
Frame(t, fn, pl, enc, len, body) ==
  [type |-> t, fin |-> fn, pl |-> pl, enc |-> enc, len |-> len, body |-> body]
Payloads == {<<>>} \cup {<<b>> : b \in Bytes}
Frames ==
  {Frame(t, fn, pl, "min", "ok", "ok") :
     t \in {"TEXT", "CONT"}, fn \in BOOLEAN, pl \in Payloads}
  \cup {Frame("BINARY", fn, <<>>, "min", "ok", "ok") : fn \in BOOLEAN}
  \cup {Frame(t, fn, <<>>, "min", len, "ok") :
          t \in Control, fn \in BOOLEAN, len \in {"ok", "big"}}
  \cup {Frame("PING", TRUE, <<>>, "nonmin", "ok", "ok")}
  \cup {Frame("CLOSE", TRUE, <<>>, "min", "ok", b) :
          b \in {"one", "badcode", "badutf8"}}
  \cup {Frame("BAD", TRUE, <<>>, "min", "ok", "ok")}   (* mask, RSV, opcode *)

(* ---- Utf8Validator.feed ---- *)
Lead(rem, lo, hi) ==
  [ok |-> TRUE, rem |-> rem,
   lo |-> IF ConstrainFirstContinuation THEN lo ELSE 128,
   hi |-> IF ConstrainFirstContinuation THEN hi ELSE 191]
FeedByte(v, b) ==
  IF v.rem > 0
  THEN IF b < v.lo \/ b > v.hi THEN [v EXCEPT !.ok = FALSE]
       ELSE [ok |-> TRUE, rem |-> v.rem - 1, lo |-> 128, hi |-> 191]
  ELSE IF b <= 127 THEN v
  ELSE IF b \in 194..223 THEN Lead(1, 128, 191)
  ELSE IF b = 224 THEN Lead(2, 160, 191)
  ELSE IF b \in (225..236) \cup {238, 239} THEN Lead(2, 128, 191)
  ELSE IF b = 237 THEN Lead(2, 128, 159)
  ELSE IF b = 240 THEN Lead(3, 144, 191)
  ELSE IF b \in 241..243 THEN Lead(3, 128, 191)
  ELSE IF b = 244 THEN Lead(3, 128, 143)
  ELSE [v EXCEPT !.ok = FALSE]

RECURSIVE Feed(_, _)
Feed(v, s) == IF Len(s) = 0 \/ ~v.ok THEN v
              ELSE Feed(FeedByte(v, Head(s)), Tail(s))

(* ---- reference UTF-8: decode the scalar value (RFC 3629 section 3) ---- *)
Tail6(s, i) == s[i] - 128
AllCont(s) == \A i \in 2..Len(s) : s[i] \in 128..191
CharOk(s) ==
  CASE Len(s) = 1 -> s[1] \in 0..127
    [] Len(s) = 2 -> /\ s[1] \in 192..223 /\ AllCont(s)
                     /\ (s[1] - 192) * 64 + Tail6(s, 2) >= 128
    [] Len(s) = 3 -> /\ s[1] \in 224..239 /\ AllCont(s)
                     /\ LET cp == (s[1] - 224) * 4096 + Tail6(s, 2) * 64
                                  + Tail6(s, 3)
                        IN cp >= 2048 /\ cp \notin 55296..57343
    [] Len(s) = 4 -> /\ s[1] \in 240..247 /\ AllCont(s)
                     /\ LET cp == (s[1] - 240) * 262144 + Tail6(s, 2) * 4096
                                  + Tail6(s, 3) * 64 + Tail6(s, 4)
                        IN cp \in 65536..1114111
    [] OTHER -> FALSE

RECURSIVE ValidUtf8(_)
ValidUtf8(s) ==
  IF Len(s) = 0 THEN TRUE
  ELSE \E k \in 1..4 : /\ k <= Len(s)
                       /\ CharOk(SubSeq(s, 1, k))
                       /\ ValidUtf8(SubSeq(s, k + 1, Len(s)))
Completions == UNION {[1..n -> {128, 160}] : n \in 0..3}
ValidPrefix(s) == \E t \in Completions : ValidUtf8(s \o t)

(* ---- read(): checks in source order ---- *)
IsText(f) == f.type = "TEXT" \/ (f.type = "CONT" /\ inText)
FedUtf8(f) == Feed(IF f.type = "TEXT" \/ ~KeepValidatorState
                   THEN Fresh ELSE utf8, f.pl)
FullMsg(f) == IF f.type = "TEXT" THEN f.pl ELSE msg \o f.pl

FailReason(f) ==
  IF f.type = "BAD" THEN "malformed"
  ELSE IF RequireMinimalLength /\ f.enc # "min" THEN "length"
  ELSE IF BoundControlLength /\ f.type \in Control /\ f.len = "big"
       THEN "controlLength"
  ELSE IF RejectFragmentedControl /\ f.type \in Control /\ ~f.fin
       THEN "controlFragment"
  ELSE IF CheckContinuation /\ f.type = "CONT" /\ ~frag THEN "continuation"
  ELSE IF CheckInterleave /\ f.type \in {"TEXT", "BINARY"} /\ frag
       THEN "interleave"
  ELSE IF IsText(f) /\ ~FedUtf8(f).ok THEN "utf8"
  ELSE IF IsText(f) /\ CheckUtf8Complete /\ f.fin /\ FedUtf8(f).rem # 0
       THEN "utf8"
  ELSE IF f.type = "CLOSE" /\ f.body # "ok" THEN "closeBody"
  ELSE "none"

Init ==
  /\ phase = "open" /\ frag = FALSE /\ inText = FALSE /\ utf8 = Fresh
  /\ msgKind = "NONE" /\ msg = <<>> /\ peerClosed = FALSE
  /\ sentClose = FALSE /\ closes = 0 /\ writing = FALSE
  /\ lastRead = NoRead /\ lastSent = NoSent /\ fail = NoFail

Deliver(f) ==
  LET data == f.type \notin Control
      starts == f.type \in {"TEXT", "BINARY"}
  IN /\ frag' = (IF data THEN ~f.fin ELSE frag)
     /\ inText' = (IF f.type = "TEXT" THEN ~f.fin
                   ELSE IF f.type = "CONT" /\ f.fin THEN FALSE ELSE inText)
     /\ utf8' = (IF ~IsText(f) THEN utf8
                 ELSE IF f.fin THEN Fresh ELSE FedUtf8(f))
     /\ msgKind' = (IF ~data THEN msgKind
                    ELSE IF f.fin THEN "NONE"
                    ELSE IF starts THEN f.type ELSE msgKind)
     /\ msg' = (IF ~data THEN msg
                ELSE IF IsText(f) /\ ~f.fin THEN FullMsg(f) ELSE <<>>)
     /\ peerClosed' = (peerClosed \/ f.type = "CLOSE")
     /\ lastRead' = [type |-> f.type, fin |-> f.fin, prev |-> msgKind,
                     after |-> peerClosed, enc |-> f.enc, len |-> f.len,
                     text |-> IsText(f) /\ f.fin,
                     msg |-> IF IsText(f) /\ f.fin THEN FullMsg(f) ELSE <<>>]
     /\ lastSent' = NoSent
     /\ UNCHANGED <<phase, sentClose, closes, writing, fail>>

(* failTheWebSocketConnection: send Close, drain, close the connection *)
FailConnection(f, why) ==
  /\ phase' = "failing"
  /\ fail' = [why |-> why, fin |-> f.fin,
              msg |-> IF why = "utf8" THEN FullMsg(f) ELSE <<>>]
  /\ IF SingleCloseFrame /\ sentClose
     THEN lastSent' = NoSent /\ UNCHANGED <<closes, sentClose>>
     ELSE /\ lastSent' = [type |-> "CLOSE", after |-> sentClose, body |-> "ok"]
          /\ closes' = closes + 1 /\ sentClose' = TRUE
  /\ msg' = <<>> /\ lastRead' = NoRead
  /\ UNCHANGED <<frag, inText, utf8, msgKind, peerClosed, writing>>

Read(f) ==
  /\ phase = "open" /\ ~(StopReadAfterClose /\ peerClosed)
  /\ IF IsText(f) THEN Len(FullMsg(f)) <= MaxMsg ELSE Len(f.pl) = 0
  /\ IF FailReason(f) = "none" THEN Deliver(f)
     ELSE FailConnection(f, FailReason(f))

ReadStep == \E f \in Frames : Read(f)

FinishFail ==
  /\ phase = "failing" /\ phase' = "closed"
  /\ UNCHANGED <<frag, inText, utf8, msgKind, msg, peerClosed, sentClose,
                 closes, writing, lastRead, lastSent, fail>>

readSide == <<frag, inText, utf8, msgKind, msg, peerClosed, fail>>

AppCloseConn ==
  /\ phase = "open" /\ phase' = "closed" /\ lastRead' = NoRead
  /\ lastSent' = NoSent
  /\ UNCHANGED <<readSide, sentClose, closes, writing>>

AppWriteClose(b) ==
  /\ phase # "closed" /\ closes < 2
  /\ ~(ValidateSentClose /\ b # "ok") /\ ~(SingleCloseFrame /\ sentClose)
  /\ closes' = closes + 1 /\ sentClose' = TRUE /\ lastRead' = NoRead
  /\ lastSent' = [type |-> "CLOSE", after |-> sentClose, body |-> b]
  /\ UNCHANGED <<phase, readSide, writing>>

(* writeDataFrames of a two-fragment message; writeMutex is taken per frame *)
WriteFirst ==
  /\ phase # "closed" /\ ~writing /\ ~sentClose
  /\ writing' = TRUE /\ lastRead' = NoRead
  /\ lastSent' = [type |-> "TEXT", after |-> sentClose, body |-> "ok"]
  /\ UNCHANGED <<phase, readSide, sentClose, closes>>

WriteLast ==
  /\ phase # "closed" /\ writing /\ writing' = FALSE /\ lastRead' = NoRead
  /\ lastSent' = (IF RecheckCloseInWrite /\ sentClose THEN NoSent
                  ELSE [type |-> "CONT", after |-> sentClose, body |-> "ok"])
  /\ UNCHANGED <<phase, readSide, sentClose, closes>>

Next ==
  \/ ReadStep
  \/ FinishFail
  \/ AppCloseConn
  \/ \E b \in {"ok", "reserved"} : AppWriteClose(b)
  \/ WriteFirst
  \/ WriteLast

Spec == Init /\ [][Next]_vars

(* ---- invariants ---- *)
TypeOK ==
  /\ phase \in {"open", "failing", "closed"} /\ closes \in 0..3
  /\ utf8.rem \in 0..3 /\ msgKind \in {"NONE", "TEXT", "BINARY"}
  /\ sentClose <=> closes > 0

NoInterleavedDataFragments ==
  /\ lastRead.type \in {"TEXT", "BINARY"} => lastRead.prev = "NONE"
  /\ lastRead.type = "CONT" => lastRead.prev # "NONE"
  /\ phase = "open" => (frag <=> msgKind # "NONE")

ControlFramesNeverFragmented ==
  lastRead.type \in Control => lastRead.fin /\ lastRead.len = "ok"

CloseHandshakeTerminatesCleanly ==
  /\ ~lastRead.after
  /\ lastSent.type \in {"TEXT", "CONT"} => ~lastSent.after
  /\ closes <= 1
  /\ fail.why # "none" => closes >= 1 /\ phase # "open"

InvalidUtf8Rejected ==
  /\ lastRead.text => ValidUtf8(lastRead.msg)
  /\ (phase = "open" /\ inText) => ValidPrefix(msg)

ValidUtf8Accepted ==
  fail.why = "utf8" =>
    \/ ~ValidPrefix(fail.msg)
    \/ fail.fin /\ ~ValidUtf8(fail.msg)

PayloadLengthMinimal == lastRead.enc = "min"

SentCloseWellFormed == lastSent.type = "CLOSE" => lastSent.body = "ok"
=============================================================================
