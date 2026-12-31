----------------------- MODULE BufferedStreamSeek -----------------------
EXTENDS Integers, Sequences
CONSTANT Fault
VARIABLE s
vars == <<s>>

\* Three independent clients. All offsets are zero based. No system calls,
\* concurrent access, allocation failures, or exceptions from the sink.
\* A ByteBuffer write appends and leaves its *read* position unchanged.
Cap == 2
Limit == 4
Source == <<1,2,3,4>>
Parts == <<<<>>, <<1,2>>, <<>>, <<3,4>>, <<>>>>
Max(a,b) == IF a > b THEN a ELSE b
Min(a,b) == IF a < b THEN a ELSE b
Cut(q,i,n) == SubSeq(q,i+1,i+n)
Resize(q,n) == [j \in 1..n |-> IF j <= Len(q) THEN q[j] ELSE 0]
Origins == {"Begin","Current","End"}
Offsets(o) == IF o = "Begin" THEN 0..(Limit+1) ELSE -1..1
Target(o,d,p,e) == CASE o = "Begin" -> d [] o = "Current" -> p+d [] OTHER -> e+d

Init ==
  \/ s = [kind |-> "input", phys |-> 0, pos |-> 0, buf |-> <<>>,
          cur |-> 0, avail |-> 0, todo |-> 0, bad |-> FALSE]
  \/ s = [kind |-> "output", data |-> <<>>, start |-> 0, len |-> 0,
          pending |-> <<>>, closed |-> FALSE, ref |-> <<>>, pos |-> 0, bad |-> FALSE]
  \/ s = [kind |-> "chain", ix |-> 1, off |-> 0, got |-> <<>>]

\* BufferedInputStream over a fixed ByteBuffer. pos is the independent
\* logical cursor. A read can consume the cache, bypass it in multiples of
\* Cap, or fill it. A zero read latches EOF until a successful seek.
Unread == Max(0,s.avail)
Take(n,q) ==
  [s EXCEPT !.todo = @-n, !.pos = @+n, !.bad = @ \/ q # Cut(Source,s.pos,n)]
ReadStep ==
  IF Unread > 0 THEN
    LET n == Min(Unread,s.todo)
    IN s' = [Take(n,Cut(s.buf,s.cur,n)) EXCEPT !.cur = @+n, !.avail = @-n]
  ELSE IF s.phys >= Len(Source) THEN s' = [s EXCEPT !.avail = -1, !.todo = 0]
  ELSE IF s.todo >= Cap THEN
    LET n == Min(s.todo - (s.todo % Cap),Len(Source)-s.phys)
    IN s' = [Take(n,Cut(Source,s.phys,n)) EXCEPT !.phys = @+n]
  ELSE
    LET n == Min(Cap,Len(Source)-s.phys)
    IN s' = [s EXCEPT !.buf = Cut(Source,s.phys,n), !.avail = n, !.cur = 0, !.phys = @+n]

InputSeek(o,d) ==
  LET delta == IF o = "Current" /\ Fault # "omitUnread" THEN d-Unread ELSE d
      p == Target(o,delta,s.phys,Len(Source))
      want == Target(o,d,s.pos,Len(Source))
  IN /\ want <= Limit+1
     /\ s' = IF p < 0 THEN [s EXCEPT !.bad = want >= 0]
             ELSE [s EXCEPT !.phys = p, !.pos = want, !.cur = 0,
                            !.avail = IF Fault = "stale" THEN @ ELSE 0]
Input ==
  IF s.todo > 0 THEN ReadStep
  ELSE \/ \E n \in 1..3 : s' = [s EXCEPT !.todo = IF s.avail = -1 THEN 0 ELSE n]
       \/ \E o \in Origins : \E d \in Offsets(o) : InputSeek(o,d)

\* ByteBuffer data is the allocated live prefix. Abstract away spare space.
\* len may be negative after a seek past the end. ref eagerly realizes
\* writes, including a zero-filled hole. Flush has no effect on ref.
BufAppend(t,q) ==
  LET n == Max(t.len,0)
  IN [t EXCEPT !.data = Resize(@,t.start+n) \o q, !.len = n+Len(q)]
Flush(t) ==
  IF t.pending = <<>> THEN t
  ELSE [BufAppend(t,t.pending) EXCEPT !.pending = <<>>]
Write(q) ==
  LET n == Len(q)
      fits == n < Cap /\ n + Len(s.pending) <= Cap
      t == IF fits THEN [s EXCEPT !.pending = @ \o q]
           ELSE IF n >= Cap THEN BufAppend(Flush(s),q)
           ELSE [Flush(s) EXCEPT !.pending = q]
      r == Resize(s.ref,Max(Len(s.ref),s.pos)) \o q
  IN /\ Len(r) <= Limit
     /\ s' = [t EXCEPT !.ref = r]
OutputSeek(o,d) ==
  LET t == IF Fault = "skipFlush" THEN s ELSE Flush(s)
      p == Target(o,d,t.start,t.start+t.len)
      want == Target(o,d,s.pos,Len(s.ref))
  IN /\ want <= Limit+1
     /\ s' = IF p < 0 THEN [t EXCEPT !.bad = want >= 0]
             ELSE [t EXCEPT !.start = p, !.len = IF Fault = "moveEnd" THEN @ ELSE @+t.start-p,
                            !.pos = want,
                            !.bad = t.pending # <<>>]
BufferRead(k) ==
  LET n == Min(k,Max(s.len,0))
      m == Min(k,Max(Len(s.ref)-s.pos,0))
  IN s' = [s EXCEPT !.start = @+n, !.len = @-n, !.pos = @+m,
                   !.bad = Cut(s.data,s.start,n) # Cut(s.ref,s.pos,m)]
SetLength(n) ==
  [s EXCEPT !.data = Resize(@,n), !.start = Min(@,n), !.len = n-Min(s.start,n),
            !.pos = Min(@,n), !.ref = Resize(@,n)]
Output ==
  IF s.closed THEN UNCHANGED vars
  ELSE \/ \E q \in {<<1>>,<<2>>,<<1,2>>,<<2,1,2>>} : Write(q)
       \/ s' = Flush(s)
       \/ s' = [Flush(s) EXCEPT !.closed = TRUE]
       \/ \E o \in Origins : \E d \in Offsets(o) : OutputSeek(o,d)
       \/ /\ s.pending = <<>>
          /\ \/ \E k \in 1..2 : BufferRead(k)
             \/ \E n \in 0..Limit : s' = SetLength(n)

\* One loop iteration of ChainedInputStream.read. No seeking on a chain.
Chain ==
  IF s.ix > Len(Parts) THEN UNCHANGED vars
  ELSE LET q == Parts[s.ix]
       IN IF s.off = Len(q) THEN s' = [s EXCEPT !.ix = @+1, !.off = 0]
          ELSE \E n \in 1..Min(2,Len(q)-s.off) :
               s' = [s EXCEPT !.off = @+n, !.got = @ \o Cut(q,s.off,n),
                              !.ix = IF Fault = "skipPart" THEN @+1 ELSE @]

Next == CASE s.kind = "input" -> Input
          [] s.kind = "output" -> Output
          [] OTHER -> Chain
Spec == Init /\ [][Next]_vars

 \* position/length/remainLength use a physical Current(0), End(0)
 \* and (if needed) Begin(oldPhysicalPos). Output queries flush first.
QueryOK(p,e,u,pos,size) ==
  LET old == Target("Current",0,p,e)
      last == Target("End",0,old,e)
      back == IF last = old THEN last ELSE Target("Begin",old,last,e)
  IN /\ back = p /\ old-u = pos /\ last = size /\ last-(old-u) = size-pos

InputOK ==
  /\ ~s.bad /\ s.todo \in 0..3 /\ s.pos \in 0..(Limit+1)
  /\ s.avail \in -1..Cap /\ s.cur \in 0..Len(s.buf) /\ Len(s.buf) <= Cap
  /\ s.cur+Unread <= Len(s.buf)
  /\ s.avail = -1 => s.phys >= Len(Source)
  /\ QueryOK(s.phys,Len(Source),Unread,s.pos,Len(Source))
  /\ Cut(s.buf,s.cur,Unread) = Cut(Source,s.pos,Unread)
OutputOK ==
  /\ ~s.bad /\ s.start = s.pos /\ s.pos \in 0..(Limit+1)
  /\ s.start+s.len = Len(s.data) /\ Len(s.ref) <= Limit
  /\ Len(s.pending) <= Cap /\ (s.closed => s.pending = <<>>)
  /\ LET t == Flush(s)
     IN t.data = s.ref /\ QueryOK(t.start,t.start+t.len,0,s.pos,Len(s.ref))
ChainOK ==
  /\ s.ix \in 1..(Len(Parts)+1)
  /\ s.off \in 0..(IF s.ix <= Len(Parts) THEN Len(Parts[s.ix]) ELSE 0)
  /\ Len(s.got) = <<0,0,2,2,4,4>>[s.ix]+s.off
  /\ s.got = SubSeq(Source,1,Len(s.got))
Safety == CASE s.kind = "input" -> InputOK
            [] s.kind = "output" -> OutputOK
            [] OTHER -> ChainOK
=============================================================================
