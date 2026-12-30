---- MODULE ConcurrentHashMapResize ----
(***************************************************************************)
(* std.collection.concurrent.ConcurrentHashMap: add / remove / get racing  *)
(* with a table resize (concurrent_hash_map.cj).                           *)
(*                                                                         *)
(* There is no forwarding node in the bucket. The forwarding protocol is:  *)
(* freezeFlags[i] on the old table, an Option bucket on the new table      *)
(* (None = not migrated) and HNode.pre as the reader's one-level fallback. *)
(*                                                                         *)
(* t0 is the old table with one bucket, so keys 0 and 1 collide. t1 is the *)
(* new table, where key k lives in bucket k. l0 and l1 are the stripe      *)
(* mutexes of each generation. Writer 0 runs add(0,2); writer 1 runs       *)
(* remove(1) then add(1,3); one reader runs get(rkey); the resizer         *)
(* publishes t1, migrates both stripes and detaches pre. Value 0 = absent. *)
(* Copy-on-write lists are published by one atomic store, so a commit and  *)
(* the unlock that follows it are one step.                                *)
(***************************************************************************)
EXTENDS Integers, Sequences, FiniteSets
CONSTANTS
  FreezeTakesLock,    \* HNode.freeze holds the old stripe mutex
  DropNeedsNoPre,     \* copyRemoveWith drops a bucket to None only if pre is None
  MigrateFilters,     \* KVList.migrate keeps only hash & mask == index
  RecheckAfterDetach  \* getFromPrevious re-reads the bucket when pre is None
VARIABLES s
vars == <<s>>

Keys == 0..1
None == [some |-> FALSE, l |-> <<>>]
Some(q) == [some |-> TRUE, l |-> q]
Has(b, k) == \E j \in 1..Len(b.l) : b.l[j][1] = k
Find(b, k) == IF Has(b, k) THEN b.l[CHOOSE j \in 1..Len(b.l) : b.l[j][1] = k][2] ELSE 0
Put(b, k, v) ==
  IF Has(b, k)
  THEN Some([j \in 1..Len(b.l) |-> IF b.l[j][1] = k THEN <<k, v>> ELSE b.l[j]])
  ELSE Some(Append(b.l, <<k, v>>))
Without(b, k) == SelectSeq(b.l, LAMBDA e : e[1] # k)
Migrated(i) == IF MigrateFilters THEN Some(SelectSeq(s.t0.l, LAMBDA e : e[1] = i)) ELSE s.t0

Script == [w \in 0..1 |-> IF w = 0 THEN << <<"put", 0, 2>> >>
                                   ELSE << <<"rem", 1, 0>>, <<"put", 1, 3>> >>]

Init ==
  \E old \in {Some(<< <<0, 1>>, <<1, 1>> >>), Some(<< <<1, 1>> >>)}, rk \in Keys :
    s = [head |-> 0, t0 |-> old, fz |-> FALSE, t1 |-> [i \in 0..1 |-> None], pre |-> TRUE,
         l0 |-> 0, l1 |-> [i \in 0..1 |-> 0], cur |-> [k \in Keys |-> Find(old, k)],
         wpc |-> [w \in 0..1 |-> "load"], wop |-> [w \in 0..1 |-> 0],
         wtab |-> [w \in 0..1 |-> 0], went |-> [w \in 0..1 |-> None],
         rkey |-> rk, rpc |-> "start", rtab |-> 0, res |-> 0, seen |-> {}, mpc |-> "pub"]

(* ---- writers: putInternal / removeInternal over tryGetBucketWithEntries ---- *)
WLoad(w) ==
  /\ s.wpc[w] = "load"
  /\ s' = [s EXCEPT !.wpc[w] = "fz", !.wtab[w] = s.head]

WFreeze(w, k) ==  \* freezePrevious(index)
  /\ s.wpc[w] = "fz"
  /\ IF s.wtab[w] = 1 /\ ~s.t1[k].some /\ s.pre
     THEN /\ (FreezeTakesLock => s.l0 = 0)
          /\ s' = [s EXCEPT !.wpc[w] = "lock", !.fz = TRUE]
     ELSE s' = [s EXCEPT !.wpc[w] = "lock"]

WLock(w, k) ==
  /\ s.wpc[w] = "lock"
  /\ IF s.wtab[w] = 0
     THEN s.l0 = 0 /\ s' = [s EXCEPT !.wpc[w] = "chk", !.l0 = w + 1]
     ELSE s.l1[k] = 0 /\ s' = [s EXCEPT !.wpc[w] = "chk", !.l1[k] = w + 1]

WCheck(w, k) ==  \* freezeFlags[index], then refList()
  /\ s.wpc[w] = "chk"
  /\ IF s.wtab[w] = 0 /\ s.fz
     THEN s' = [s EXCEPT !.wpc[w] = "load", !.l0 = 0, !.wtab[w] = 0]
     ELSE LET ent == IF s.wtab[w] = 0 THEN s.t0 ELSE s.t1[k]
              nxt == IF s.wtab[w] = 1 /\ ~ent.some THEN "mig" ELSE "commit"
          IN s' = [s EXCEPT !.wpc[w] = nxt, !.went[w] = ent]

WMigrate(w, k) ==  \* on-demand migration of this bucket
  /\ s.wpc[w] = "mig"
  /\ IF s.pre /\ s.t0.some
     THEN s' = [s EXCEPT !.wpc[w] = "commit", !.went[w] = Migrated(k), !.t1[k] = Migrated(k)]
     ELSE s' = [s EXCEPT !.wpc[w] = "commit"]

WCommit(w, kind, k, v) ==  \* copyPutWith / copyRemoveWith, store, unlock
  LET ent  == s.went[w]
      drop == s.wtab[w] = 0 \/ ~s.pre \/ ~DropNeedsNoPre
      new  == IF kind = "put" THEN Put(ent, k, v)
              ELSE IF ~ent.some \/ (drop /\ Without(ent, k) = <<>>) THEN None
              ELSE Some(Without(ent, k))
      n    == [s EXCEPT !.wpc[w] = "load", !.wop[w] = @ + 1, !.wtab[w] = 0, !.went[w] = None,
                        !.cur[k] = v,
                        !.seen = IF s.rkey = k /\ s.rpc \notin {"start", "done"}
                                 THEN @ \cup {v} ELSE @]
  IN /\ s.wpc[w] = "commit"
     /\ s' = IF s.wtab[w] = 0 THEN [n EXCEPT !.t0 = new, !.l0 = 0]
                              ELSE [n EXCEPT !.t1[k] = new, !.l1[k] = 0]

Writer(w) ==
  /\ s.wop[w] < Len(Script[w])
  /\ LET op == Script[w][s.wop[w] + 1] IN
       \/ WLoad(w)
       \/ WFreeze(w, op[2])
       \/ WLock(w, op[2])
       \/ WCheck(w, op[2])
       \/ WMigrate(w, op[2])
       \/ WCommit(w, op[1], op[2], op[3])

(* ---- reader: HNode.getValue / getFromPrevious ---- *)
RDone(v) == [s EXCEPT !.rpc = "done", !.res = v, !.rtab = 0]
Reader ==
  LET k == s.rkey IN
  \/ /\ s.rpc = "start"
     /\ s' = [s EXCEPT !.rpc = "b1", !.rtab = s.head, !.seen = {s.cur[k]}]
  \/ /\ s.rpc = "b1"
     /\ LET b == IF s.rtab = 0 THEN s.t0 ELSE s.t1[k] IN
        s' = IF b.some \/ s.rtab = 0 THEN RDone(Find(b, k)) ELSE [s EXCEPT !.rpc = "pre"]
  \/ /\ s.rpc = "pre"
     /\ s' = IF s.pre THEN [s EXCEPT !.rpc = "old"]
             ELSE IF RecheckAfterDetach THEN [s EXCEPT !.rpc = "re"] ELSE RDone(0)
  \/ s.rpc = "old" /\ s' = RDone(Find(s.t0, k))
  \/ s.rpc = "re" /\ s' = RDone(Find(s.t1[k], k))

(* ---- resizer: tryResizeWithTable / HNode.migrate, one stripe at a time ---- *)
Fz == <<"fz0", "fz1">>
Lk == <<"lk0", "lk1">>
Cp == <<"cp0", "cp1">>
Resizer ==
  \/ s.mpc = "pub" /\ s' = [s EXCEPT !.head = 1, !.mpc = "fz0"]
  \/ \E i \in 0..1 :
       \/ /\ s.mpc = Fz[i + 1]
          /\ IF ~s.t1[i].some /\ s.pre
             THEN /\ (FreezeTakesLock => s.l0 = 0)
                  /\ s' = [s EXCEPT !.fz = TRUE, !.mpc = Lk[i + 1]]
             ELSE s' = [s EXCEPT !.mpc = Lk[i + 1]]
       \/ /\ s.mpc = Lk[i + 1] /\ s.l1[i] = 0
          /\ s' = [s EXCEPT !.l1[i] = 3, !.mpc = Cp[i + 1]]
       \/ /\ s.mpc = Cp[i + 1]
          /\ s' = [s EXCEPT !.t1[i] = IF ~@.some /\ s.t0.some THEN Migrated(i) ELSE @,
                            !.l1[i] = 0, !.mpc = IF i = 0 THEN "fz1" ELSE "det"]
  \/ s.mpc = "det" /\ s' = [s EXCEPT !.pre = FALSE, !.mpc = "done"]

Finished ==
  /\ \A w \in 0..1 : s.wop[w] = Len(Script[w])
  /\ s.rpc = "done" /\ s.mpc = "done"

Next == (\E w \in 0..1 : Writer(w)) \/ Reader \/ Resizer \/ (Finished /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars

(* ---- safety ---- *)
Lookup(k) ==
  Find(IF s.head = 0 THEN s.t0 ELSE IF ~s.t1[k].some /\ s.pre THEN s.t0 ELSE s.t1[k], k)

NoLostAckedWrite == \A k \in Keys : Lookup(k) = s.cur[k]

Count(q, k) == Cardinality({j \in 1..Len(q) : q[j][1] = k})
NoDuplicateKey ==
  \A k \in Keys : Count(s.t0.l, k) <= 1 /\ Count(s.t1[0].l \o s.t1[1].l, k) <= 1

\* A finished get returned a value that was current at some point during the call.
ReaderNeverHalfMigrated == s.rpc = "done" => s.res \in s.seen
====
