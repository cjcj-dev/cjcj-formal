---- MODULE BufferedStreamCursor ----
(***************************************************************************)
(* std.io buffered streams: BufferedOutputStream, ByteBuffer,              *)
(* BufferedInputStream and StringReader.read/ensureAvailable.              *)
(*                                                                         *)
(* sc = 0: a writer sends bytes 1..NBytes through a BufferedOutputStream   *)
(* (ob outBuf, op curPos) into a ByteBuffer (bd myData, bs start,          *)
(* bl _length) that a BufferedInputStream (ib inBuf, cp curPos,            *)
(* al availLen) reads. wn is the next byte to write, got the bytes the     *)
(* reader received. close() closes the write end only (cl); wa counts      *)
(* bytes accepted after that. A read() is split at every source read       *)
(* (pc, rl bytes still wanted, ub the caller's array). A source read       *)
(* returns everything available, or one byte, or 0 at the end, and may     *)
(* throw once (ft). Bytes 2 3 4 form one three-byte rune.                  *)
(* sc = 1: a ByteBuffer alone against its reference contents rf, on        *)
(* counts operations. bad records a copy outside myData or a wrong read.   *)
(*                                                                         *)
(* ByteBuffer.seek may legally move start past the end, which makes        *)
(* _length negative and can make start exceed the capacity. The end        *)
(* start + _length is always inside the array, so CursorBoundsValid        *)
(* bounds the end, and readIdx <= writeIdx <= cap holds when _length >= 0. *)
(*                                                                         *)
(* The first three constants are FALSE in the current source. The capacity *)
(* of a StringReader is 4096 in the source and 3 here.                     *)
(* Not modelled: readln, readToEnd, StringWriter number formatting,        *)
(* ChainedInputStream (its boundaries look like short reads), sinks that   *)
(* throw after a partial write.                                            *)
(***************************************************************************)
EXTENDS Integers, Sequences
CONSTANTS
  ResetCursorFirst,     \* ensureAvailable sets curPos = 0 together with the compaction
  WriteChecksClosed,    \* BufferedOutputStream.write rejects a closed stream
  KeepPartialOnThrow,   \* read returns its partial count when a later source read throws
  FlushOnClose,         \* close writes outBuf out first
  FlushBeforeRefill,    \* write flushes outBuf before reusing it
  SeekSubtractsUnread,  \* seek(Current) accounts for the read-ahead
  ReserveFromStart,     \* reserve grows from start when _length is negative
  SetLengthClears       \* setLength zeroes the bytes past the new end
VARIABLES s
vars == <<s>>

OCap == 2
ICap == 3
NBytes == 5
NOps == 4
Max(a, b) == IF a >= b THEN a ELSE b
Min(a, b) == IF a <= b THEN a ELSE b
Zeros(n) == [j \in 1..n |-> 0]
\* n bytes of q from the zero-based offset k
Cut(q, k, n) == SubSeq(q, k + 1, k + n)
\* copyTo: d overwrites q from the zero-based offset k
PutAt(q, k, d) == [j \in 1..Len(q) |-> IF k < j /\ j <= k + Len(d) THEN d[j - k] ELSE q[j]]
\* bytes needed by a rune with this lead byte, 0 for a continuation byte
RSize(b) == IF b = 1 \/ b = 5 THEN 1 ELSE IF b = 2 THEN 3 ELSE 0

Init ==
  \E c \in 0..1 :
    s = [sc |-> c, wn |-> 1, ob |-> Zeros(OCap), op |-> 0, cl |-> FALSE, wa |-> 0,
         bd |-> Zeros(2), bs |-> 0, bl |-> 0, ib |-> Zeros(ICap), cp |-> 0, al |-> 0,
         pc |-> "idle", rl |-> 0, ub |-> <<>>, got |-> <<>>, ft |-> 1,
         rf |-> <<>>, bad |-> FALSE, on |-> 0]

(* ---- ByteBuffer: each operator maps a state record to the next one ---- *)
Grow(t, need) ==
  LET cap == Max(Len(t.bd) + (Len(t.bd) \div 2), need)
      end == t.bs + t.bl
  IN [t EXCEPT !.bd = [j \in 1..cap |-> IF j <= end THEN t.bd[j] ELSE 0]]
Reserve(t, n) ==
  IF \/ t.bl >= 0 /\ Len(t.bd) - t.bs - t.bl >= n
     \/ t.bl < 0 /\ Len(t.bd) - t.bs >= n
  THEN t
  ELSE Grow(t, (IF t.bl >= 0 \/ ~ReserveFromStart THEN Len(t.bd) ELSE t.bs) + n)
BufWrite(t, d) ==
  LET length == Max(t.bl, 0)
      pos == t.bs + length
      g == IF Len(d) > Len(t.bd) - pos THEN Reserve(t, Len(d)) ELSE t
  IN IF pos + Len(d) > Len(g.bd) THEN [g EXCEPT !.bad = TRUE]
     ELSE [g EXCEPT !.bd = PutAt(g.bd, pos, d), !.bl = length + Len(d)]
BufData(t, n) == Cut(t.bd, t.bs, n)
BufTake(t, n) == [t EXCEPT !.bs = @ + n, !.bl = @ - n]

(* ---- BufferedOutputStream ---- *)
Flushed(t) == IF t.op > 0 THEN [BufWrite(t, SubSeq(t.ob, 1, t.op)) EXCEPT !.op = 0] ELSE t
Write(n) ==
  LET d == [j \in 1..n |-> s.wn + j - 1]
      f == IF FlushBeforeRefill THEN Flushed(s) ELSE [s EXCEPT !.op = 0]
      g == [f EXCEPT !.wn = @ + n]
      fits == n < OCap /\ n <= OCap - s.op
  IN /\ s.wn + n - 1 <= NBytes
     /\ ~(s.cl /\ WriteChecksClosed)
     /\ \/ /\ fits
           /\ s' = [s EXCEPT !.ob = PutAt(s.ob, s.op, d), !.op = @ + n, !.wn = @ + n,
                             !.wa = @ + (IF s.cl THEN n ELSE 0)]
        \/ /\ ~fits /\ ~s.cl  \* a closed underlying stream throws here
           /\ s' = IF n >= OCap THEN BufWrite(g, d)
                   ELSE [g EXCEPT !.ob = PutAt(g.ob, 0, d), !.op = n]
Output ==
  \/ \E n \in 1..3 : Write(n)
  \/ ~s.cl /\ s' = Flushed(s)
  \/ ~s.cl /\ s' = [(IF FlushOnClose THEN Flushed(s) ELSE s) EXCEPT !.cl = TRUE]

(* ---- BufferedInputStream.read, seek; StringReader.read ---- *)
\* results of a source read into a slice of the given size
Amounts(room) == LET full == Min(Max(s.bl, 0), room) IN {full, Min(full, 1)}
Returns(t, d) == [t EXCEPT !.pc = "idle", !.rl = 0, !.ub = <<>>, !.got = @ \o d]
Filled(n) ==
  IF n = 0 THEN [s EXCEPT !.al = -1]
  ELSE [BufTake(s, n) EXCEPT !.ib = PutAt(s.ib, 0, BufData(s, n)), !.cp = 0, !.al = n]
Throws(d) == s.ft > 0 /\ s' = [Returns(s, d) EXCEPT !.ft = 0]

StartRead(n) ==
  /\ s.al # -1
  /\ s' = IF n <= s.al
          THEN [Returns(s, Cut(s.ib, s.cp, n)) EXCEPT !.cp = @ + n, !.al = @ - n]
          ELSE [s EXCEPT !.pc = IF s.al = 0 /\ n = ICap THEN "ex" ELSE "lp", !.rl = n]
SeekCurrent ==
  LET unread == IF SeekSubtractsUnread THEN Max(s.al, 0) ELSE 0
  IN s' = [BufTake(s, 0 - unread) EXCEPT !.cp = 0, !.al = 0]
LeadByte ==
  LET size == RSize(s.ib[s.cp + 1])
  IN s' = IF size = 0 THEN [s EXCEPT !.pc = "idle"] ELSE [s EXCEPT !.pc = "en", !.rl = size]
StartRune ==
  \/ s.al > 0 /\ LeadByte
  \/ /\ s.al <= 0
     /\ \E n \in Amounts(ICap) :
          s' = IF n = 0 THEN Filled(n) ELSE [Filled(n) EXCEPT !.pc = "ru"]
  \/ s.al <= 0 /\ s.ft > 0 /\ s' = [s EXCEPT !.ft = 0]

ExactRead ==
  \/ \E n \in Amounts(s.rl) :
       s' = IF n = 0 THEN [Returns(s, <<>>) EXCEPT !.al = -1]
            ELSE IF n = s.rl THEN Returns(BufTake(s, n), BufData(s, n))
            ELSE [BufTake(s, n) EXCEPT !.pc = "lp", !.rl = @ - n, !.ub = BufData(s, n)]
  \/ Throws(<<>>)
ReadLoop ==
  \/ s.rl = 0 /\ s' = Returns(s, s.ub)
  \/ /\ s.rl > 0 /\ s.al > 0
     /\ LET n == Min(s.al, s.rl)
        IN s' = [s EXCEPT !.ub = @ \o Cut(s.ib, s.cp, n), !.cp = @ + n, !.al = @ - n, !.rl = @ - n]
  \/ /\ s.rl > 0 /\ s.al <= 0
     /\ LET direct == s.rl >= ICap
        IN \E n \in Amounts(IF direct THEN s.rl - (s.rl % ICap) ELSE ICap) :
             s' = IF n = 0 THEN [Returns(s, s.ub) EXCEPT !.al = -1]
                  ELSE IF direct THEN [BufTake(s, n) EXCEPT !.ub = @ \o BufData(s, n), !.rl = @ - n]
                  ELSE Filled(n)
  \/ s.rl > 0 /\ s.al <= 0 /\ Throws(IF KeepPartialOnThrow THEN s.ub ELSE <<>>)
Ensure ==
  s' = IF s.rl <= s.al
       THEN [Returns(s, Cut(s.ib, s.cp, s.rl)) EXCEPT !.cp = @ + s.rl, !.al = @ - s.rl]
       ELSE [s EXCEPT !.pc = "er", !.ib = PutAt(s.ib, 0, Cut(s.ib, s.cp, s.al)),
                      !.cp = IF ResetCursorFirst THEN 0 ELSE @]
EnsureRefill ==
  \/ \E n \in Amounts(ICap - s.al) :
       s' = IF n = 0 THEN Returns(s, <<>>)  \* ContentFormatException
            ELSE [BufTake(s, n) EXCEPT !.pc = "en", !.ib = PutAt(s.ib, s.al, BufData(s, n)),
                                       !.cp = 0, !.al = @ + n]
  \/ Throws(<<>>)
Input ==
  \/ s.pc = "idle" /\ ((\E n \in 1..(ICap + 1) : StartRead(n)) \/ SeekCurrent \/ StartRune)
  \/ s.pc = "ru" /\ LeadByte
  \/ s.pc = "ex" /\ ExactRead
  \/ s.pc = "lp" /\ ReadLoop
  \/ s.pc = "en" /\ Ensure
  \/ s.pc = "er" /\ EnsureRefill

(* ---- ByteBuffer alone ---- *)
BufferOps ==
  LET t == [s EXCEPT !.on = @ + 1]
      end == s.bs + s.bl
  IN \/ \E n \in 1..2 :
          LET d == [j \in 1..n |-> s.on + 1]
          IN s' = [BufWrite(t, d) EXCEPT !.rf = @ \o Zeros(Max(s.bs - end, 0)) \o d]
     \/ \E pos \in 0..4 : s' = BufTake(t, pos - s.bs)
     \/ /\ s.bl > 0
        /\ LET n == Min(s.bl, 2)
           IN s' = [BufTake(t, n) EXCEPT !.bad = @ \/ BufData(s, n) # Cut(s.rf, s.bs, n)]
     \/ \E n \in {0, 1, 3} :
          LET g == IF n > Len(s.bd) THEN Grow(t, n) ELSE t
              h == IF SetLengthClears
                   THEN [g EXCEPT !.bd = [j \in 1..Len(g.bd) |-> IF j > n THEN 0 ELSE g.bd[j]]]
                   ELSE g
          IN s' = [h EXCEPT !.bs = Min(s.bs, n), !.bl = n - Min(s.bs, n),
                            !.rf = [j \in 1..n |-> IF j <= Len(s.rf) THEN s.rf[j] ELSE 0]]
     \/ s' = Reserve(t, 2)
     \/ s' = [t EXCEPT !.bd = [j \in 1..Len(s.bd) |-> IF j <= end THEN 0 ELSE s.bd[j]],
                       !.bs = 0, !.bl = 0, !.rf = <<>>]

Finished == s.sc = 1 /\ s.on = NOps
Next ==
  \/ s.sc = 0 /\ s.pc = "idle" /\ Output
  \/ s.sc = 0 /\ Input
  \/ s.sc = 1 /\ s.on < NOps /\ BufferOps
  \/ Finished /\ UNCHANGED vars
Spec == Init /\ [][Next]_vars

(* ---- safety ---- *)
CursorBoundsValid ==
  /\ 0 <= s.op /\ s.op <= OCap
  /\ 0 <= s.cp /\ s.al >= -1 /\ s.cp + Max(s.al, 0) <= ICap
  /\ 0 <= s.bs /\ 0 <= s.bs + s.bl /\ s.bs + s.bl <= Len(s.bd)
  /\ ~s.bad
\* Between calls, received + read-ahead + ByteBuffer + outBuf are exactly the
\* bytes written so far, in order, and a closed stream strands nothing.
ByteStreamLossless ==
  (s.sc = 0 /\ s.pc = "idle") =>
    /\ s.got \o Cut(s.ib, s.cp, Max(s.al, 0)) \o BufData(s, Max(s.bl, 0)) \o SubSeq(s.ob, 1, s.op)
         = [j \in 1..(s.wn - 1) |-> j]
    /\ ~(s.cl /\ s.op > 0)
ClosedStreamRejectsWrites == s.wa = 0
\* myData up to the end equals the reference, and everything past the end is zero.
ByteBufferMatchesReference ==
  s.sc = 1 =>
    /\ SubSeq(s.bd, 1, s.bs + s.bl) = s.rf
    /\ \A j \in 1..Len(s.bd) : j > s.bs + s.bl => s.bd[j] = 0
====
