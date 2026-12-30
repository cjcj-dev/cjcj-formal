---- MODULE NonBlockingQueue ----
(***************************************************************************)
(* std.collection.concurrent.ConcurrentLinkedQueue (= NonBlockingQueue):   *)
(* a linked list of fixed-size blocks (non_blocking_queue.cj).             *)
(*                                                                         *)
(* Block state: al allocated, cm committed, rs reserved, nx next is Some,  *)
(* ex isExtended, buf buffer. BUF_SIZE is 2 here and 128 in the source.    *)
(* fr and re are the queue's front and rear. sv is a ghost copy of every   *)
(* written slot, tk the ghost order of reservations, got the returned      *)
(* values, and snap the adds that had returned when a remove() started.    *)
(* Two producers and two consumers; Init picks one Work row.               *)
(* Not modelled: peek/iterator views, takeSlot's deferred slot clearing    *)
(* and allocation failure in newBlock.                                     *)
(***************************************************************************)
EXTENDS Integers, Sequences, FiniteSets
CONSTANTS
  CheckInFlight,  \* pop retries while committed != allocated
  ReserveCas,     \* pop claims a slot with compareAndSwap
  ExtendCas,      \* newBlock elects one producer through isExtended
  WaitTail        \* nextBlock spins until rear has left the block
VARIABLES s
vars == <<s>>

Cap == 2
Blocks == 0..2
Slots == 0..(Cap - 1)
\* adds by P1, adds by P2, removes by C1, removes by C2
Work == << <<2, 1, 2, 1>>, <<2, 2, 1, 0>> >>
Items(p) == Work[s.work + 1][p + 1]
Ops(c) == Work[s.work + 1][c + 3]
Item(p, n) == 10 * (p + 1) + n
Two(v) == [x \in 0..1 |-> v]

Init ==
  \E w \in 0..1 :
    s = [work |-> w, fr |-> 0, re |-> 0,
         al |-> [b \in Blocks |-> 0], cm |-> [b \in Blocks |-> 0], rs |-> [b \in Blocks |-> 0],
         nx |-> [b \in Blocks |-> FALSE], ex |-> [b \in Blocks |-> FALSE],
         buf |-> [b \in Blocks |-> [i \in Slots |-> 0]], sv |-> [b \in Blocks |-> [i \in Slots |-> 0]],
         ppc |-> Two("ld"), pn |-> Two(0), pt |-> Two(0), pi |-> Two(0),
         cpc |-> Two("st"), cn |-> Two(0), ch |-> Two(0), ci |-> Two(0), cc |-> Two(0),
         snap |-> Two(Two(0)), tk |-> <<>>, got |-> <<>>, fe |-> FALSE]

(* ---- add(): push, newBlock ---- *)
Producer(p) ==
  LET t == s.pt[p]
      i == s.pi[p]
  IN /\ s.pn[p] < Items(p)
     /\ \/ s.ppc[p] = "ld" /\ s' = [s EXCEPT !.ppc[p] = "chk", !.pt[p] = s.re]
        \/ /\ s.ppc[p] = "chk"
           /\ s' = [s EXCEPT !.ppc[p] = IF s.al[t] >= Cap THEN "ex" ELSE "fa"]
        \/ /\ s.ppc[p] = "fa"
           /\ s' = IF s.al[t] >= Cap
                   THEN [s EXCEPT !.al[t] = @ + 1, !.ppc[p] = "ex"]
                   ELSE [s EXCEPT !.al[t] = @ + 1, !.ppc[p] = "wr", !.pi[p] = s.al[t]]
        \/ /\ s.ppc[p] = "wr"
           /\ s' = [s EXCEPT !.ppc[p] = "cm", !.buf[t][i] = Item(p, s.pn[p]),
                             !.sv[t][i] = Item(p, s.pn[p])]
        \/ /\ s.ppc[p] = "cm"
           /\ s' = [s EXCEPT !.ppc[p] = "ld", !.cm[t] = @ + 1, !.pn[p] = @ + 1,
                             !.pt[p] = 0, !.pi[p] = 0]
        \/ /\ s.ppc[p] = "ex"
           /\ s' = IF s.ex[t] /\ ExtendCas THEN [s EXCEPT !.ppc[p] = "wt"]
                   ELSE [s EXCEPT !.ppc[p] = "nx", !.ex[t] = TRUE]
        \/ s.ppc[p] = "wt" /\ s.nx[t] /\ s' = [s EXCEPT !.ppc[p] = "ld", !.pt[p] = 0]
        \/ /\ s.ppc[p] = "nx"  \* next.store(Block(version + 1)), a fresh block
           /\ s' = [s EXCEPT !.ppc[p] = "tl", !.nx[t] = TRUE, !.al[t + 1] = 0, !.cm[t + 1] = 0,
                             !.rs[t + 1] = 0, !.buf[t + 1] = [j \in Slots |-> 0]]
        \/ s.ppc[p] = "tl" /\ s' = [s EXCEPT !.ppc[p] = "ld", !.re = t + 1, !.pt[p] = 0]

(* ---- remove(): pop, nextBlock ---- *)
Range(q) == {q[j] : j \in 1..Len(q)}
TakenValues == {s.sv[x[1]][x[2]] : x \in Range(s.tk)}
Return(c) == [s EXCEPT !.cpc[c] = "st", !.cn[c] = @ + 1, !.ch[c] = 0, !.ci[c] = 0, !.cc[c] = 0,
                       !.snap[c] = Two(0)]
ReturnNone(c) ==
  LET acked == UNION {{Item(p, n) : n \in 0..(s.snap[c][p] - 1)} : p \in 0..1}
  IN [Return(c) EXCEPT !.fe = @ \/ ~(acked \subseteq TakenValues)]

Consumer(c) ==
  LET h == s.ch[c]
      i == s.ci[c]
  IN /\ s.cn[c] < Ops(c)
     /\ \/ s.cpc[c] = "st" /\ s' = [s EXCEPT !.cpc[c] = "rs", !.ch[c] = s.fr, !.snap[c] = s.pn]
        \/ s.cpc[c] = "ld" /\ s' = [s EXCEPT !.cpc[c] = "rs", !.ch[c] = s.fr]
        \/ /\ s.cpc[c] = "rs"
           /\ s' = IF s.rs[h] >= Cap THEN [s EXCEPT !.cpc[c] = "nb", !.ci[c] = 0]
                   ELSE [s EXCEPT !.cpc[c] = "cm", !.ci[c] = s.rs[h]]
        \/ /\ s.cpc[c] = "cm"
           /\ LET full == s.cm[h] = Cap \/ ~CheckInFlight IN
              s' = IF full /\ s.cm[h] = i THEN ReturnNone(c)
                   ELSE [s EXCEPT !.cpc[c] = IF full THEN "cas" ELSE "al", !.cc[c] = s.cm[h]]
        \/ /\ s.cpc[c] = "al"
           /\ s' = IF s.cc[c] # s.al[h] THEN [s EXCEPT !.cpc[c] = "rs", !.ci[c] = 0, !.cc[c] = 0]
                   ELSE IF s.cc[c] = i THEN ReturnNone(c)
                   ELSE [s EXCEPT !.cpc[c] = "cas"]
        \/ /\ s.cpc[c] = "cas"
           /\ s' = IF s.rs[h] = i \/ ~ReserveCas
                   THEN [s EXCEPT !.cpc[c] = "tk", !.rs[h] = i + 1, !.tk = Append(@, <<h, i>>),
                                  !.cc[c] = 0]
                   ELSE [s EXCEPT !.cpc[c] = "rs", !.ci[c] = 0, !.cc[c] = 0]
        \/ /\ s.cpc[c] = "tk"
           /\ s' = [Return(c) EXCEPT !.got = Append(@, s.buf[h][i]), !.buf[h][i] = 0]
        \/ s.cpc[c] = "nb" /\ s' = [s EXCEPT !.cpc[c] = IF s.fr # h THEN "ld" ELSE "nn"]
        \/ /\ s.cpc[c] = "nn"
           /\ s' = IF s.nx[h] THEN [s EXCEPT !.cpc[c] = IF WaitTail THEN "sp" ELSE "hd"]
                   ELSE ReturnNone(c)
        \/ s.cpc[c] = "sp" /\ s.re # h /\ s' = [s EXCEPT !.cpc[c] = "hd"]
        \/ s.cpc[c] = "hd" /\ s' = [s EXCEPT !.cpc[c] = "ld", !.fr = IF @ = h THEN h + 1 ELSE @]

Finished == \A x \in 0..1 : s.pn[x] = Items(x) /\ s.cn[x] = Ops(x)
Next == (\E x \in 0..1 : Producer(x) \/ Consumer(x)) \/ (Finished /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars

(* ---- safety ---- *)
\* Reservations follow slot order, and slot order follows each producer's order.
Before(b, i, d, j) == b < d \/ (b = d /\ i < j)
FifoOrder ==
  /\ \A n \in 1..Len(s.tk) : s.tk[n] = <<(n - 1) \div Cap, (n - 1) % Cap>>
  /\ \A b, d \in Blocks, i, j \in Slots :
       (/\ Before(b, i, d, j) /\ s.sv[b][i] # 0 /\ s.sv[d][j] # 0
        /\ s.sv[b][i] \div 10 = s.sv[d][j] \div 10) => s.sv[b][i] <= s.sv[d][j]

\* An element whose add() returned is queued, being taken, or already returned.
NoLostElement ==
  \A p \in 0..1 : \A n \in 0..(s.pn[p] - 1) :
    LET e == Item(p, n) IN
    \/ \E b \in Blocks, i \in Slots :
         s.buf[b][i] = e /\ b >= s.fr /\ i >= s.rs[b] /\ <<b, i>> \notin Range(s.tk)
    \/ e \in Range(s.got)
    \/ \E c \in 0..1 : s.cpc[c] = "tk" /\ s.sv[s.ch[c]][s.ci[c]] = e

NoDuplicateDequeue ==
  Cardinality(Range(s.tk)) = Len(s.tk) /\ Cardinality(Range(s.got)) = Len(s.got)
NoUnwrittenDequeue == 0 \notin Range(s.got)
TailNotBehindHead == s.re >= s.fr
NoFalseEmpty == ~s.fe
====
