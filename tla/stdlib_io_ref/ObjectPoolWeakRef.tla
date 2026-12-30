---- MODULE ObjectPoolWeakRef ----
(***************************************************************************)
(* std.objectpool.ObjectPool (objectpool.cj) and std.ref.WeakRef           *)
(* (weak_ref.cj), one shard shared by two callers.                         *)
(*                                                                         *)
(* The pool in the source holds its objects strongly: it has no WeakRef    *)
(* and no eviction. So the GC and the WeakRef are an outside observer of   *)
(* object 1, which may sit in the pool, be owned by a caller, or have been *)
(* dropped by one.                                                         *)
(*                                                                         *)
(* Slots: st/sl slotState and slotItem, s2/i2 secondState and secondItem   *)
(* (0 EMPTY, 1 WRITING, 2 FULL, 3 READING), ov/q the lazily created        *)
(* overflow queue, whose add/remove are atomic here (its own model is      *)
(* tla/stdlib_concurrent/NonBlockingQueue). Object 0 is None, nx is the    *)
(* next object newFunc returns, dt marks objects used since their last     *)
(* reset, dr objects a caller dropped instead of returning.                *)
(* Callers: pc, it (the object in hand), rn (finished rounds).             *)
(* GC: gp 0 marking, 1 resurrection blocked, 2 WeakRef cleaned,            *)
(* 3 unblocked, 4 reclaimed; lv is object 1 in the mark result, fr         *)
(* reclaimed. WeakRef: wr is Some; the reader has done rc loads, holds the *)
(* object (rh) and has once seen None (nu).                                *)
(***************************************************************************)
EXTENDS Integers, Sequences, FiniteSets
CONSTANTS
  TakeCas,            \* get claims the fast slot with compareAndSwap
  PublishLast,        \* put writes the item before it stores FULL
  OverflowCas,        \* the overflow queue is installed with compareAndSwap
  ResetOnGet,         \* get applies resetFunc to every object
  PoolIsStrong,       \* marking follows the pool's slots and queue
  WeakLoadChecksMark  \* a blocked weak load returns null for an unmarked object
VARIABLES s
vars == <<s>>

Callers == 0..1
Objs == 0..7
\* rounds of T1, rounds of T2, pooled objects, callers start by returning
\* objects of their own (1) or not (0), GC and WeakRef run (1) or not (0)
Work == << <<2, 2, 0, 0, 0>>, <<1, 1, 3, 0, 1>>, <<2, 1, 1, 0, 1>>, <<2, 1, 2, 1, 0>> >>
Rounds(t) == Work[s.work + 1][t + 1]
HasGc == Work[s.work + 1][5] = 1
Range(q) == {q[j] : j \in 1..Len(q)}

Init ==
  \E w \in 0..3 :
    LET fill == Work[w + 1][3]
        own == Work[w + 1][4]
        first == fill + 1 + 2 * own
    IN s = [work |-> w, st |-> IF fill >= 1 THEN 2 ELSE 0, sl |-> IF fill >= 1 THEN 1 ELSE 0,
            s2 |-> IF fill >= 2 THEN 2 ELSE 0, i2 |-> IF fill >= 2 THEN 2 ELSE 0,
            ov |-> fill >= 3, q |-> IF fill >= 3 THEN <<3>> ELSE <<>>, nx |-> first,
            dt |-> [o \in Objs |-> 1 <= o /\ o < first], dr |-> [o \in Objs |-> FALSE],
            pc |-> [t \in Callers |-> IF own = 1 THEN "us" ELSE "st"],
            it |-> [t \in Callers |-> IF own = 1 THEN 3 + t ELSE 0], rn |-> [t \in Callers |-> 0],
            wr |-> TRUE, gp |-> 0, lv |-> FALSE, fr |-> FALSE, rc |-> 0, rh |-> FALSE, nu |-> FALSE]

(* ---- get(): fast slot, takeSlow, newFunc, resetFunc ---- *)
Go(t, x) == [s EXCEPT !.pc[t] = x]
Get(t) ==
  \/ /\ s.pc[t] = "st"
     /\ s' = IF s.st # 2 THEN Go(t, "g4")
             ELSE IF TakeCas THEN [Go(t, "g1") EXCEPT !.st = 3]
             ELSE Go(t, "gx")
  \/ s.pc[t] = "gx" /\ s' = [Go(t, "g1") EXCEPT !.st = 3]
  \/ s.pc[t] = "g1" /\ s' = [Go(t, "g2") EXCEPT !.it[t] = s.sl]
  \/ s.pc[t] = "g2" /\ s' = [Go(t, "g3") EXCEPT !.sl = 0]
  \/ s.pc[t] = "g3" /\ s' = [Go(t, IF s.it[t] = 0 THEN "g4" ELSE "rs") EXCEPT !.st = 0]
  \/ s.pc[t] = "g4" /\ s' = Go(t, IF s.s2 = 2 THEN "g5" ELSE "g8")
  \/ s.pc[t] = "g5" /\ s' = IF s.s2 = 2 THEN [Go(t, "g6") EXCEPT !.s2 = 3] ELSE Go(t, "g8")
  \/ s.pc[t] = "g6" /\ s' = [Go(t, "g7") EXCEPT !.it[t] = s.i2, !.i2 = 0]
  \/ s.pc[t] = "g7" /\ s' = [Go(t, "rs") EXCEPT !.s2 = 0]
  \/ /\ s.pc[t] = "g8"
     /\ s' = IF Len(s.q) = 0
             THEN [Go(t, "rs") EXCEPT !.it[t] = s.nx, !.nx = @ + 1]
             ELSE [Go(t, "rs") EXCEPT !.it[t] = Head(s.q), !.q = Tail(@)]
  \/ /\ s.pc[t] = "rs"
     /\ s' = IF ResetOnGet THEN [Go(t, "ow") EXCEPT !.dt[s.it[t]] = FALSE] ELSE Go(t, "ow")
  \/ s.pc[t] = "ow" /\ s' = [Go(t, "us") EXCEPT !.dt[s.it[t]] = TRUE]

(* ---- put(): fast slot, putSlow; or the caller drops the object ---- *)
Done(t) == [s EXCEPT !.pc[t] = "st", !.it[t] = 0, !.rn[t] = @ + 1]
Put(t) ==
  \/ s.pc[t] = "us" /\ s' = Go(t, "p0")
  \/ s.pc[t] = "us" /\ s' = [Done(t) EXCEPT !.dr[s.it[t]] = TRUE]
  \/ s.pc[t] = "p0" /\ s' = IF s.st = 0 THEN [Go(t, "p1") EXCEPT !.st = 1] ELSE Go(t, "p3")
  \/ /\ s.pc[t] = "p1"
     /\ s' = IF PublishLast THEN [Go(t, "p2") EXCEPT !.sl = s.it[t]] ELSE [Go(t, "p2") EXCEPT !.st = 2]
  \/ /\ s.pc[t] = "p2"
     /\ s' = IF PublishLast THEN [Done(t) EXCEPT !.st = 2] ELSE [Done(t) EXCEPT !.sl = s.it[t]]
  \/ s.pc[t] = "p3" /\ s' = Go(t, IF s.s2 = 0 THEN "p4" ELSE "p7")
  \/ s.pc[t] = "p4" /\ s' = IF s.s2 = 0 THEN [Go(t, "p5") EXCEPT !.s2 = 1] ELSE Go(t, "p7")
  \/ s.pc[t] = "p5" /\ s' = [Go(t, "p6") EXCEPT !.i2 = s.it[t]]
  \/ s.pc[t] = "p6" /\ s' = [Done(t) EXCEPT !.s2 = 2]
  \/ s.pc[t] = "p7" /\ s' = Go(t, IF s.ov THEN "p9" ELSE "p8")
  \/ /\ s.pc[t] = "p8"
     /\ s' = IF s.ov /\ OverflowCas THEN Go(t, "p9") ELSE [Go(t, "p9") EXCEPT !.ov = TRUE, !.q = <<>>]
  \/ s.pc[t] = "p9" /\ s' = [Done(t) EXCEPT !.q = Append(@, s.it[t])]

(* ---- GC cycle over object 1 and its WeakRef ---- *)
Held == s.rh \/ \E t \in Callers : s.it[t] = 1
Stored == s.sl = 1 \/ s.i2 = 1 \/ 1 \in Range(s.q)
Gc ==
  \/ s.gp = 0 /\ s.nx > 1 /\ s' = [s EXCEPT !.gp = 1, !.lv = Held \/ (PoolIsStrong /\ Stored)]
  \/ s.gp = 1 /\ s' = [s EXCEPT !.gp = 2, !.wr = @ /\ s.lv]
  \/ s.gp = 2 /\ s' = [s EXCEPT !.gp = 3]
  \/ s.gp = 3 /\ s' = [s EXCEPT !.gp = 4, !.fr = ~s.lv]

(* ---- WeakRef.value, WeakRef.clear() ---- *)
Reader ==
  \/ s.nx > 1 /\ s.wr /\ s' = [s EXCEPT !.wr = FALSE]
  \/ /\ s.nx > 1 /\ s.rc < 2 /\ ~s.rh
     /\ LET blocked == s.gp \in {1, 2} /\ WeakLoadChecksMark IN
        s' = IF s.wr /\ (s.lv \/ ~blocked) THEN [s EXCEPT !.rc = @ + 1, !.rh = TRUE]
             ELSE [s EXCEPT !.rc = @ + 1, !.nu = TRUE]
  \/ s.rh /\ s' = [s EXCEPT !.rh = FALSE]

Finished ==
  /\ \A t \in Callers : s.rn[t] = Rounds(t)
  /\ HasGc => (s.gp = 4 /\ s.rc = 2 /\ ~s.rh)
Next ==
  \/ \E t \in Callers : s.rn[t] < Rounds(t) /\ (Get(t) \/ Put(t))
  \/ HasGc /\ (Gc \/ Reader)
  \/ Finished /\ UNCHANGED vars
Spec == Init /\ [][Next]_vars

(* ---- safety ---- *)
\* From the moment get() has an object until put() is called, one caller owns it.
Owns(t) == s.pc[t] \in {"rs", "ow", "us"}
NoDoubleCheckout == ~(Owns(0) /\ Owns(1) /\ s.it[0] = s.it[1])
\* get() returns ("ow") only objects that were reset after their last use.
ResetBeforeReuse == \A t \in Callers : s.pc[t] = "ow" => ~s.dt[s.it[t]]
\* After WeakRef.value returned None, or the object was reclaimed, no load returns it.
ClearedWeakRefNeverResurrected == ~(s.rh /\ (s.nu \/ s.fr))
NoReclaimedInUse == ~(s.fr /\ (Held \/ Stored))
\* An object that was not dropped is in a slot, in the queue or in a caller's hand.
NoLostPooledObject ==
  \A o \in 1..(s.nx - 1) :
    \/ s.dr[o]
    \/ o \in {s.sl, s.i2, s.it[0], s.it[1]}
    \/ o \in Range(s.q)
SlotStateMatchesItem ==
  /\ (s.st = 2 => s.sl # 0) /\ (s.st = 0 => s.sl = 0)
  /\ (s.s2 = 2 => s.i2 # 0) /\ (s.s2 = 0 => s.i2 = 0)
====
