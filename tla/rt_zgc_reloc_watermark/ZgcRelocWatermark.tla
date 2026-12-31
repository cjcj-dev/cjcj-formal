------------------------- MODULE ZgcRelocWatermark -------------------------
(* cjcj-runtime ZGC: two-pause stack repin, forwarding CAS, shared TLAB.
   Mode = "reloc": zPauseRelocateStart (z_driver.cj), zSwitchStack
   (z_mutator.cj), zForwardObject / zRelocatePage / zCompactInPlace
   (z_relocate.cj), with one from-space page holding one object.
   Mode = "tlab": zRefillTLAB / zReserveSharedTLAB / zRetireTLAB.
   Neg # "none" removes one protection; see the _neg_*.cfg files. *)
EXTENDS Naturals, FiniteSets

CONSTANTS Carriers, Tasks, Mode, Neg, Pages, SlicesPerPage, MaxRefill

VARIABLES
  d,        \* driver pc
  armed,    \* ZH_PAUSE_ARMED / ZH_CARRIER_PAUSE
  cst,      \* carrier: run, safe, chk (saw disarmed), leave (left safe, must recheck)
  on,       \* carrier -> task or "none" (ZM_TASK)
  raw,      \* task -> its stack holds a raw from-space address
  twm,      \* task -> TASK_WATERMARK = current epoch
  act,      \* ZH_STACK_ACTION is REPIN
  pin,      \* ZP_STACK_PIN
  flip,     \* relocate colors published
  mpc,      \* carrier barrier pc: idle, look, copy (page retained), wait
  got,      \* carrier -> address its last slow-path load returned
  entry,    \* forwarding entry
  claimed, done, page,
  tp, kind, slot, eden, tl, rd, tgt, lock, grant, n

rvars == <<d, armed, cst, on, raw, twm, act, pin, flip, mpc, got, entry, claimed, done, page>>
tvars == <<tp, kind, slot, eden, tl, rd, tgt, lock, grant, n>>
vars == <<rvars, tvars>>

Running(t) == \E c \in Carriers : on[c] = t
Stopped == \A c \in Carriers : cst[c] \in {"safe", "chk"}
RawRunning == \E t \in Tasks : Running(t) /\ raw[t]
Copying == \E c \in Carriers : mpc[c] = "copy"

Init ==
  /\ d = "idle" /\ armed = FALSE
  /\ cst = [c \in Carriers |-> "run"] /\ on = [c \in Carriers |-> "none"]
  /\ raw \in [Tasks -> IF Mode = "reloc" THEN BOOLEAN ELSE {FALSE}]
  /\ twm = [t \in Tasks |-> FALSE]
  /\ act = FALSE /\ pin = FALSE /\ flip = FALSE
  /\ mpc = [c \in Carriers |-> "idle"] /\ got = [c \in Carriers |-> "nil"]
  /\ entry = "nil" /\ claimed = FALSE /\ done = FALSE /\ page = "from"
  /\ tp = [p \in Pages |-> 0] /\ kind = [p \in Pages |-> "free"]
  /\ slot = [s \in {"init", "eden"} |-> 0]
  /\ eden = [c \in Carriers |-> 0] /\ tl = [c \in Carriers |-> "idle"]
  /\ rd = [c \in Carriers |-> 0] /\ tgt = [c \in Carriers |-> 0]
  /\ lock = "none" /\ grant = [p \in Pages |-> [i \in 0..(SlicesPerPage-1) |-> 0]]
  /\ n = [c \in Carriers |-> 0]

---------------------------------------------------------------------------
(* Driver *)
Arm(from, to) == d = from /\ d' = to /\ armed' = TRUE
  /\ UNCHANGED <<cst, on, raw, twm, act, pin, flip, mpc, got, entry, claimed, done, page>>
Observe(from, to) == d = from /\ Stopped /\ d' = to
  /\ UNCHANGED <<armed, cst, on, raw, twm, act, pin, flip, mpc, got, entry, claimed, done, page>>
Pause1 == d = "p1" /\ d' = "sweep" /\ armed' = FALSE /\ act' = TRUE
  /\ twm' = [t \in Tasks |-> Running(t)] /\ pin' = RawRunning
  /\ UNCHANGED <<cst, on, raw, flip, mpc, got, entry, claimed, done, page>>
Sweep(t) == d = "sweep" /\ ~twm[t] /\ twm' = [twm EXCEPT ![t] = TRUE]
  /\ pin' = (pin \/ raw[t])
  /\ UNCHANGED <<d, armed, cst, on, raw, act, flip, mpc, got, entry, claimed, done, page>>
SweepDone == (Neg = "noSweep" \/ \A t \in Tasks : twm[t]) /\ Arm("sweep", "stop2")
Pause2 == d = "p2" /\ armed' = FALSE /\ act' = FALSE /\ flip' = TRUE
  /\ pin' = (pin \/ (Neg # "noCommitVisit" /\ RawRunning))
  /\ d' = (IF pin' THEN "done" ELSE "reloc")
  /\ UNCHANGED <<cst, on, raw, twm, mpc, got, entry, claimed, done, page>>
WorkerCas == d = "reloc" /\ d' = "mark"
  /\ entry' = (IF entry = "nil" THEN "w" ELSE entry)
  /\ UNCHANGED <<armed, cst, on, raw, twm, act, pin, flip, mpc, got, claimed, done, page>>
WorkerNoSpace == d = "reloc" /\ entry = "nil" /\ d' = "compact" /\ claimed' = TRUE
  /\ UNCHANGED <<armed, cst, on, raw, twm, act, pin, flip, mpc, got, entry, done, page>>
Compact == d = "compact" /\ ~Copying /\ d' = "done" /\ page' = "inplace" /\ done' = TRUE
  /\ entry' = (IF entry = "nil" THEN "ip" ELSE entry)
  /\ UNCHANGED <<armed, cst, on, raw, twm, act, pin, flip, mpc, got, claimed>>
MarkDone == d = "mark" /\ d' = "drain" /\ done' = TRUE /\ claimed' = TRUE
  /\ UNCHANGED <<armed, cst, on, raw, twm, act, pin, flip, mpc, got, entry, page>>
Free == d = "drain" /\ (Neg = "noDrain" \/ ~Copying) /\ d' = "done" /\ page' = "freed"
  /\ UNCHANGED <<armed, cst, on, raw, twm, act, pin, flip, mpc, got, entry, claimed, done>>
Driver == \/ Arm("idle", "stop1") \/ Observe("stop1", "p1") \/ Pause1
          \/ (\E t \in Tasks : Sweep(t)) \/ SweepDone \/ Observe("stop2", "p2") \/ Pause2
          \/ WorkerCas \/ WorkerNoSpace \/ Compact \/ MarkDone \/ Free

---------------------------------------------------------------------------
(* Carriers *)
SetCst(c, a, b) == cst[c] = a /\ cst' = [cst EXCEPT ![c] = b]
  /\ UNCHANGED <<d, armed, on, raw, twm, act, pin, flip, mpc, got, entry, claimed, done, page>>
Poll(c) == Neg # "noPoll" /\ armed /\ mpc[c] = "idle" /\ SetCst(c, "run", "safe")
Leave(c) == \/ ~armed /\ SetCst(c, "safe", "chk")
            \/ Neg # "noRecheck" /\ SetCst(c, "chk", "leave")
            \/ Neg = "noRecheck" /\ SetCst(c, "chk", "run")
            \/ armed /\ SetCst(c, "leave", "safe")
            \/ ~armed /\ SetCst(c, "leave", "run")
Free4(c) == cst[c] = "run" /\ mpc[c] = "idle"
Dispatch(c, t) == Free4(c) /\ on[c] = "none" /\ ~Running(t)
  /\ on' = [on EXCEPT ![c] = t] /\ twm' = [twm EXCEPT ![t] = TRUE]
  /\ pin' = (pin \/ (act /\ ~twm[t] /\ raw[t]))
  /\ UNCHANGED <<d, armed, cst, raw, act, flip, mpc, got, entry, claimed, done, page>>
Park(c) == Free4(c) /\ on[c] # "none" /\ on' = [on EXCEPT ![c] = "none"]
  /\ pin' = (pin \/ (Neg # "noSwitchRepin" /\ act /\ raw[on[c]]))
  /\ UNCHANGED <<d, armed, cst, raw, twm, act, flip, mpc, got, entry, claimed, done, page>>
Load(c) == Free4(c) /\ on[c] # "none"
  /\ (IF flip /\ ~pin
     THEN mpc' = [mpc EXCEPT ![c] = "look"] /\ UNCHANGED raw
     ELSE raw' = [raw EXCEPT ![on[c]] = TRUE] /\ UNCHANGED mpc)
  /\ UNCHANGED <<d, armed, cst, on, twm, act, pin, flip, got, entry, claimed, done, page>>
Drop(c) == Free4(c) /\ on[c] # "none" /\ raw' = [raw EXCEPT ![on[c]] = FALSE]
  /\ UNCHANGED <<d, armed, cst, on, twm, act, pin, flip, mpc, got, entry, claimed, done, page>>
MStep(c, pc, g, e) == mpc' = [mpc EXCEPT ![c] = pc] /\ got' = [got EXCEPT ![c] = g] /\ entry' = e
  /\ UNCHANGED <<d, armed, cst, on, raw, twm, act, pin, flip, claimed, done, page>>
Barrier(c) ==
  \/ mpc[c] = "look" /\ entry # "nil" /\ MStep(c, "idle", entry, entry)
  \/ mpc[c] = "look" /\ entry = "nil" /\ MStep(c, IF claimed THEN "wait" ELSE "copy", got[c], entry)
  \/ mpc[c] = "copy" /\ MStep(c, "wait", got[c], entry)       \* target allocation failed
  \/ mpc[c] = "copy" /\ LET w == IF entry = "nil" \/ Neg = "noCas" THEN c ELSE entry
                        IN MStep(c, "idle", w, w)
  \/ mpc[c] = "wait" /\ (done \/ entry # "nil") /\ MStep(c, "look", got[c], entry)
RelocNext == Driver \/ \E c \in Carriers :
  Poll(c) \/ Leave(c) \/ Park(c) \/ Load(c) \/ Drop(c) \/ Barrier(c) \/ \E t \in Tasks : Dispatch(c, t)

---------------------------------------------------------------------------
(* Shared / private TLAB refill. A slice is one unit of tp. *)
Full(p) == IF p = 0 THEN TRUE ELSE tp[p] = SlicesPerPage
FreePages == {p \in Pages : kind[p] = "free"}
Retire(c) == tl[c] = "idle" /\ n[c] < MaxRefill /\ tl' = [tl EXCEPT ![c] = "want"]
  /\ (LET e == eden[c] IN
     IF e # 0 /\ kind[e] = "shared"
     THEN /\ eden' = (IF Neg = "keepEden" THEN eden ELSE [eden EXCEPT ![c] = 0])
          /\ UNCHANGED <<tp, grant>>
     ELSE /\ UNCHANGED eden
          /\ \/ UNCHANGED <<tp, grant>>
             \/ e # 0 /\ tp[e] > 0      \* unused tail returned by its only owner
                /\ tp' = [tp EXCEPT ![e] = @ - 1]
                /\ grant' = [grant EXCEPT ![e][tp[e]-1] = @ - 1])
  /\ UNCHANGED <<kind, slot, rd, tgt, lock, n>>
PrivateRead(c) == tl[c] = "want" /\ ~Full(eden[c])
  /\ tl' = [tl EXCEPT ![c] = "bump"] /\ tgt' = [tgt EXCEPT ![c] = eden[c]]
  /\ rd' = [rd EXCEPT ![c] = tp[eden[c]]]
  /\ UNCHANGED <<tp, kind, slot, eden, lock, grant, n>>
PrivatePage(c) == tl[c] = "want" /\ Full(eden[c]) /\ \E p \in FreePages :
  /\ kind' = [kind EXCEPT ![p] = "private"] /\ eden' = [eden EXCEPT ![c] = p]
  /\ UNCHANGED <<tp, slot, tl, rd, tgt, lock, grant, n>>
SharedRead(c, s) == tl[c] = "want" /\ (lock = "none" \/ Neg = "noLock")
  /\ (LET o == IF s = "init" THEN "eden" ELSE "init"
         take(p) == /\ tgt' = [tgt EXCEPT ![c] = p] /\ rd' = [rd EXCEPT ![c] = tp[p]]
                    /\ lock' = c /\ tl' = [tl EXCEPT ![c] = "sbump"] /\ UNCHANGED n
     IN IF ~Full(slot[s]) THEN take(slot[s]) /\ UNCHANGED <<kind, slot>>
        ELSE IF FreePages # {}
        THEN \E p \in FreePages : take(p) /\ kind' = [kind EXCEPT ![p] = "shared"]
                                  /\ slot' = [slot EXCEPT ![s] = p]
        ELSE IF ~Full(slot[o]) THEN take(slot[o]) /\ UNCHANGED <<kind, slot>>
        ELSE /\ tl' = [tl EXCEPT ![c] = "idle"] /\ n' = [n EXCEPT ![c] = @ + 1]
             /\ UNCHANGED <<kind, slot, tgt, rd, lock>>)
  /\ UNCHANGED <<tp, eden, grant>>
Bump(c) == tl[c] \in {"bump", "sbump"}
  /\ tp' = [tp EXCEPT ![tgt[c]] = rd[c] + 1]
  /\ grant' = [grant EXCEPT ![tgt[c]][rd[c]] = @ + 1]
  /\ eden' = [eden EXCEPT ![c] = tgt[c]] /\ tl' = [tl EXCEPT ![c] = "idle"]
  /\ lock' = (IF tl[c] = "sbump" THEN "none" ELSE lock)
  /\ n' = [n EXCEPT ![c] = @ + 1]
  /\ UNCHANGED <<kind, slot, rd, tgt>>
TlabDone == \A c \in Carriers : n[c] = MaxRefill /\ tl[c] = "idle"
TlabNext == \/ \E c \in Carriers : Retire(c) \/ PrivateRead(c) \/ PrivatePage(c) \/ Bump(c)
                                   \/ \E s \in {"init", "eden"} : SharedRead(c, s)
            \/ TlabDone /\ UNCHANGED tvars

Next == \/ Mode = "reloc" /\ RelocNext /\ UNCHANGED tvars
        \/ Mode = "tlab" /\ TlabNext /\ UNCHANGED rvars

RDriver == Mode = "reloc" /\ Driver /\ UNCHANGED tvars
RLeave(c) == Mode = "reloc" /\ Leave(c) /\ UNCHANGED tvars
RBarrier(c) == Mode = "reloc" /\ Barrier(c) /\ UNCHANGED tvars
RPoll(c) == Mode = "reloc" /\ Poll(c) /\ UNCHANGED tvars
Spec == Init /\ [][Next]_vars /\ WF_vars(RDriver)
        /\ \A c \in Carriers : WF_vars(RLeave(c)) /\ WF_vars(RBarrier(c)) /\ SF_vars(RPoll(c))

---------------------------------------------------------------------------
(* (1) stacks *)
ScannedBeforeMove == page # "from" => \A t \in Tasks : twm[t]
NoStaleStackPointer == page # "from" => \A t \in Tasks : ~raw[t]
RunningIsScanned == d \in {"sweep", "stop2", "p2"} => \A t \in Tasks : Running(t) => twm[t]
(* (2) forwarding *)
UniqueWinner == \A c \in Carriers : got[c] # "nil" => got[c] = entry
NoCopyFromFreedPage == page # "from" => ~Copying
(* (3) TLAB *)
NoOverlap == \A p \in Pages : \A i \in 0..(SlicesPerPage-1) : grant[p][i] \in 0..1
TopInBounds == \A p \in Pages : tp[p] \in 0..SlicesPerPage
SharedTopMonotonic == [][\A p \in Pages : kind[p] = "shared" => tp'[p] >= tp[p]]_vars
(* (4) handshake *)
PauseExcludesMutators == d \in {"p1", "p2"} => \A c \in Carriers : cst[c] # "run"
CycleCompletes == <>(d = "done")
WaitersReturn == \A c \in Carriers : (mpc[c] = "wait") ~> (mpc[c] = "idle")
CarriersResume == \A c \in Carriers : (cst[c] # "run") ~> (cst[c] = "run")
=============================================================================
