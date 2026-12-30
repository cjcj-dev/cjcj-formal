------------------------ MODULE ZgcMarkTermination ------------------------
(* rt_zgc mark-stack stripes, zMarkTerminate and the mark-end pause, with  *)
(* one mutator running the SATB pre-store barrier and the weak-load        *)
(* barrier. The strong load barrier only remaps; it does not mark.         *)
(*                                                                         *)
(* Heap: objects 1 -> 2 -> 3 through one field each, 1 is the root, and 4  *)
(* is reachable only through a weak load. Two stripes, two workers.        *)
(* A chunk holds one entry, so it is named by its object and every second  *)
(* push to a stripe rolls over. Published and overflowed lists are merged, *)
(* since zMarkStripeSetSteal and zMarkStripeSetIsEmpty use both.           *)
(*                                                                         *)
(* working = 0 ends the worker job, not the phase: mutators still hold     *)
(* buffered stores and may have published since. zPauseMarkEnd flushes     *)
(* them with the world stopped, then zTryFinishMark drains the stripes or  *)
(* hands them back (PauseMarkContinue).                                    *)
(*                                                                         *)
(* PauseStopsMutator = FALSE models a storing thread the pause does not    *)
(* stop. zPreStoreSlow has such a path (owner = 0, zMarkObjectGlobal), but *)
(* no caller that reaches it without a mutator was confirmed, so this is a *)
(* negative control and not a finding.                                     *)
EXTENDS Integers, FiniteSets

CONSTANTS
  MaxStores,
  StoreBarrier,        \* zPreStore records the overwritten reference
  WeakMark,            \* a weak load marks its referent while marking
  FinalFlush,          \* zPauseBegin runs zMutatorFlush
  RecheckStripes,      \* zTryFinishMark drains the stripes in the pause
  PauseStopsMutator,   \* the pause waits for the mutator to leave a store
  RolloverPublishes,   \* zMarkTlsPush publishes a full chunk
  ClearSlotOnDestroy   \* zMarkTlsPop clears the slot of a destroyed chunk

VARIABLES
  phase, f, good, regs, marked, followed,   \* heap, field color, ghosts
  cst, lst, tls,                            \* chunk state, stripes, TLS slots
  wpc, cur, ln, working,                    \* workers and ZH_MARK_WORKING
  mpc, mo, mv, mprev, mcur, buf, stores,    \* mutator and its store buffer
  dfree                                     \* a chunk was destroyed twice

heapVars == <<phase, f, good, regs>>
workVars == <<wpc, cur, ln, working>>
mutVars == <<mpc, mo, mv, mprev, mcur, buf, stores>>
vars == <<heapVars, marked, followed, cst, lst, tls, workVars, mutVars, dfree>>

Obj == 1..4
Weak == 4
Workers == 1..2
Mut == 3
Stripes == 0..1
StripeOf(x) == x % 2
Pending == \E i \in Stripes : lst[i] # {}

Init ==
  /\ phase = "idle"
  /\ f = <<2, 3, 0, 0>>
  /\ good = [o \in Obj |-> TRUE]
  /\ regs = {1}
  /\ marked = {} /\ followed = {}
  /\ cst = [x \in Obj |-> "free"]
  /\ lst = [i \in Stripes |-> {}]
  /\ tls = [p \in 1..3 |-> [i \in Stripes |-> 0]]
  /\ wpc = [w \in Workers |-> "done"]
  /\ cur = [w \in Workers |-> 0]
  /\ ln = [w \in Workers |-> 0]
  /\ working = 0
  /\ mpc = "idle" /\ mo = 0 /\ mv = 0 /\ mprev = 0 /\ mcur = 0
  /\ buf = 0 /\ stores = 0
  /\ dfree = FALSE

(* zMarkTlsPush: a full local chunk is published, then replaced. *)
Push(p, x) ==
  LET i == StripeOf(x)
      old == tls[p][i] IN
  /\ tls' = [tls EXCEPT ![p][i] = x]
  /\ cst' = [c \in Obj |-> IF c = x THEN "tls"
                           ELSE IF c = old
                           THEN (IF RolloverPublishes THEN "list" ELSE "lost")
                           ELSE cst[c]]
  /\ lst' = IF old # 0 /\ RolloverPublishes
            THEN [lst EXCEPT ![i] = @ \cup {old}] ELSE lst

(* One published chunk per object, and both workers dispatched. *)
Dispatch(S) ==
  /\ cst' = [x \in Obj |-> IF x \in S THEN "list" ELSE "free"]
  /\ lst' = [i \in Stripes |-> {x \in S : StripeOf(x) = i}]
  /\ wpc' = [w \in Workers |-> "pop"]
  /\ working' = 2

(* The color flip makes every field store-bad. *)
MarkStart ==
  /\ phase = "idle"
  /\ phase' = "mark"
  /\ good' = [o \in Obj |-> FALSE]
  /\ marked' = regs
  /\ Dispatch(regs)
  /\ UNCHANGED <<f, regs, followed, tls, cur, ln, mutVars, dfree>>

(* Pop and the destruction of an emptied chunk are private to the owner. *)
WorkerPop(w) ==
  /\ phase = "mark" /\ wpc[w] = "pop"
  /\ \E i \in Stripes :
       LET x == tls[w][i] IN
       /\ x # 0
       /\ cst' = [cst EXCEPT ![x] = "free"]
       /\ dfree' = (dfree \/ cst[x] = "free")
       /\ tls' = IF ClearSlotOnDestroy THEN [tls EXCEPT ![w][i] = 0] ELSE tls
       /\ cur' = [cur EXCEPT ![w] = x]
  /\ wpc' = [wpc EXCEPT ![w] = "follow"]
  /\ UNCHANGED <<heapVars, marked, followed, lst, ln, working, mutVars>>

WorkerSteal(w) ==
  /\ phase = "mark" /\ wpc[w] = "pop"
  /\ \E i \in Stripes : \E x \in lst[i] :
       /\ tls[w][i] = 0
       /\ cst' = [cst EXCEPT ![x] = "free"]
       /\ lst' = [lst EXCEPT ![i] = @ \ {x}]
       /\ cur' = [cur EXCEPT ![w] = x]
  /\ wpc' = [wpc EXCEPT ![w] = "follow"]
  /\ UNCHANGED <<heapVars, marked, followed, tls, ln, working, mutVars, dfree>>

WorkerFollow(w) ==
  /\ phase = "mark" /\ wpc[w] = "follow"
  /\ followed' = followed \cup {cur[w]}
  /\ LET y == f[cur[w]] IN
     IF y # 0 /\ y \notin marked
     THEN marked' = marked \cup {y} /\ Push(w, y)
     ELSE UNCHANGED <<marked, cst, lst, tls>>
  /\ cur' = [cur EXCEPT ![w] = 0]
  /\ wpc' = [wpc EXCEPT ![w] = "pop"]
  /\ UNCHANGED <<heapVars, ln, working, mutVars, dfree>>

(* The sweep over the stripes is not atomic, so a worker may arrive here   *)
(* while work is pending. Only the last active worker refuses to leave.    *)
TermRead(w) ==
  /\ phase = "mark" /\ wpc[w] = "pop"
  /\ \A i \in Stripes : tls[w][i] = 0
  /\ ~(working = 1 /\ Pending)
  /\ ln' = [ln EXCEPT ![w] = working]
  /\ wpc' = [wpc EXCEPT ![w] = "cas"]
  /\ UNCHANGED <<heapVars, marked, followed, cst, lst, tls, cur, working, mutVars, dfree>>

TermCas(w) ==
  /\ phase = "mark" /\ wpc[w] = "cas"
  /\ IF working = ln[w]
     THEN /\ working' = working - 1
          /\ wpc' = [wpc EXCEPT ![w] = IF ln[w] = 1 THEN "done" ELSE "idle"]
     ELSE /\ wpc' = [wpc EXCEPT ![w] = "pop"]
          /\ UNCHANGED working
  /\ ln' = [ln EXCEPT ![w] = 0]
  /\ UNCHANGED <<heapVars, marked, followed, cst, lst, tls, cur, mutVars, dfree>>

IdleStep(w) ==
  /\ phase = "mark" /\ wpc[w] = "idle"
  /\ \/ /\ working = 0
        /\ wpc' = [wpc EXCEPT ![w] = "done"]
        /\ UNCHANGED working
     \/ /\ working # 0 /\ Pending
        /\ wpc' = [wpc EXCEPT ![w] = "pop"]
        /\ working' = working + 1
  /\ UNCHANGED <<heapVars, marked, followed, cst, lst, tls, cur, ln, mutVars, dfree>>

MutLoad ==
  /\ phase = "mark" /\ mpc = "idle"
  /\ \E o \in regs :
       /\ f[o] # 0 /\ f[o] \notin regs
       /\ regs' = regs \cup {f[o]}
  /\ UNCHANGED <<phase, f, good, marked, followed, cst, lst, tls, workVars, mutVars, dfree>>

MutWeakLoad ==
  /\ phase = "mark" /\ mpc = "idle" /\ Weak \notin regs
  /\ regs' = regs \cup {Weak}
  /\ IF WeakMark /\ Weak \notin marked
     THEN marked' = marked \cup {Weak} /\ Push(Mut, Weak)
     ELSE UNCHANGED <<marked, cst, lst, tls>>
  /\ UNCHANGED <<phase, f, good, followed, workVars, mutVars, dfree>>

(* zPreStore: only a store-bad, non-null previous value is buffered. *)
MutPreStore ==
  /\ phase = "mark" /\ mpc = "idle" /\ stores < MaxStores
  /\ \E o \in regs : \E v \in (regs \cup {0}) \ {o, f[o]} :
       /\ mo' = o /\ mv' = v
       /\ IF StoreBarrier /\ f[o] # 0 /\ ~good[o]
          THEN IF buf = 0
               THEN buf' = f[o] /\ mpc' = "store" /\ UNCHANGED mprev
               ELSE mprev' = f[o] /\ mpc' = "drain" /\ UNCHANGED buf
          ELSE mpc' = "store" /\ UNCHANGED <<buf, mprev>>
  /\ stores' = stores + 1
  /\ UNCHANGED <<heapVars, marked, followed, cst, lst, tls, workVars, mcur, dfree>>

MutStore ==
  /\ phase = "mark" /\ mpc = "store"
  /\ f' = [f EXCEPT ![mo] = mv]
  /\ good' = [good EXCEPT ![mo] = TRUE]
  /\ mpc' = "idle" /\ mo' = 0 /\ mv' = 0
  /\ UNCHANGED <<phase, regs, marked, followed, cst, lst, tls, workVars, mprev, mcur, buf,
                 stores, dfree>>

(* The buffer is full: zMutatorFlush marks, pushes, then publishes. *)
MutDrain ==
  /\ phase = "mark" /\ mpc = "drain"
  /\ buf' = 0
  /\ IF buf \in marked
     THEN mpc' = "flush" /\ UNCHANGED <<mcur, marked>>
     ELSE mpc' = "push" /\ mcur' = buf /\ marked' = marked \cup {buf}
  /\ UNCHANGED <<heapVars, followed, cst, lst, tls, workVars, mo, mv, mprev, stores, dfree>>

MutPush ==
  /\ phase = "mark" /\ mpc = "push"
  /\ Push(Mut, mcur)
  /\ mcur' = 0 /\ mpc' = "flush"
  /\ UNCHANGED <<heapVars, marked, followed, workVars, mo, mv, mprev, buf, stores, dfree>>

MutFlush ==
  /\ phase = "mark" /\ mpc = "flush"
  /\ cst' = [x \in Obj |-> IF tls[Mut][StripeOf(x)] = x THEN "list" ELSE cst[x]]
  /\ lst' = [i \in Stripes |-> lst[i] \cup ({tls[Mut][i]} \ {0})]
  /\ tls' = [tls EXCEPT ![Mut] = [i \in Stripes |-> 0]]
  /\ buf' = mprev /\ mprev' = 0 /\ mpc' = "store"
  /\ UNCHANGED <<heapVars, marked, followed, workVars, mo, mv, mcur, stores, dfree>>

RECURSIVE Trace(_, _)
Trace(S, m) ==
  LET new == {f[x] : x \in S} \ (m \cup {0}) IN
  IF new = {} THEN m ELSE Trace(new, m \cup new)

(* World stopped and all workers joined. *)
PauseReady ==
  /\ phase = "mark"
  /\ \A w \in Workers : wpc[w] = "done"
  /\ PauseStopsMutator => mpc = "idle"

Flushed == IF FinalFlush THEN ({buf} \ {0}) \ marked ELSE {}
Work ==
  lst[0] \cup lst[1] \cup Flushed \cup
  (IF FinalFlush THEN {tls[Mut][i] : i \in Stripes} \ {0} ELSE {})

PauseMarkEnd ==
  /\ PauseReady
  /\ marked' = IF RecheckStripes THEN Trace(Work, marked \cup Flushed)
               ELSE marked \cup Flushed
  /\ followed' = marked'
  /\ phase' = "complete"
  /\ cst' = [x \in Obj |-> "free"]
  /\ lst' = [i \in Stripes |-> {}]
  /\ tls' = [p \in 1..3 |-> [i \in Stripes |-> 0]]
  /\ buf' = 0
  /\ UNCHANGED <<f, good, regs, workVars, mpc, mo, mv, mprev, mcur, stores, dfree>>

(* Over the 8 KiB pause budget: publish and resume concurrent marking. *)
PauseMarkContinue ==
  /\ PauseReady /\ RecheckStripes /\ PauseStopsMutator /\ Work # {}
  /\ marked' = marked \cup Flushed
  /\ Dispatch(Work)
  /\ tls' = [p \in 1..3 |-> [i \in Stripes |-> 0]]
  /\ buf' = 0
  /\ UNCHANGED <<heapVars, followed, cur, ln, mpc, mo, mv, mprev, mcur, stores, dfree>>

Next ==
  \/ MarkStart
  \/ \E w \in 1..2 :
       \/ WorkerPop(w) \/ WorkerSteal(w) \/ WorkerFollow(w)
       \/ TermRead(w) \/ TermCas(w) \/ IdleStep(w)
  \/ MutLoad \/ MutWeakLoad \/ MutPreStore \/ MutStore
  \/ MutDrain \/ MutPush \/ MutFlush
  \/ PauseMarkEnd \/ PauseMarkContinue

Spec == Init /\ [][Next]_vars

---------------------------------------------------------------------------
RECURSIVE Reach(_)
Reach(S) ==
  LET new == {f[x] : x \in S} \ (S \cup {0}) IN
  IF new = {} THEN S ELSE Reach(S \cup new)

TypeOK ==
  /\ working \in 0..2
  /\ marked \subseteq Obj /\ followed \subseteq marked

MarkCompleteness == phase = "complete" => Reach(regs) \subseteq marked

(* A marked object not yet followed is held by a chunk or a thread. *)
NoLostEntry ==
  phase = "mark" =>
    \A x \in marked \ followed :
      \/ cst[x] \in {"tls", "list"}
      \/ \E w \in Workers : cur[w] = x
      \/ mcur = x

NoDoubleFree == ~dfree

ChunkOwnership ==
  \A x \in Obj :
    LET slots == {p \in 1..3 : tls[p][StripeOf(x)] = x}
        listed == x \in lst[StripeOf(x)] IN
    CASE cst[x] = "list" -> listed /\ slots = {}
      [] cst[x] = "tls" -> ~listed /\ Cardinality(slots) = 1
      [] OTHER -> ~listed /\ slots = {}

(* Zero is terminal: working counts exactly the workers that may take work. *)
ZeroIsTerminal ==
  phase = "mark" =>
    working = Cardinality({w \in Workers : wpc[w] \in {"pop", "follow", "cas"}})
===========================================================================
