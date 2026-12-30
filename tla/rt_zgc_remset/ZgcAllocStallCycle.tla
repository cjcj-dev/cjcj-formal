------------------------ MODULE ZgcAllocStallCycle ------------------------
(* Allocation stall and GC driver protocol of rt_zgc_cycle at HEAD e319d3de. *)
(* There is no waiter queue: a stalled allocator is a futex waiter on the    *)
(* completion number ZH_COMPLETE. delta[a] = min(2, ZH_COMPLETE - value a    *)
(* waits to change), which keeps the model finite. Before the driver thread  *)
(* exists, collections run inline under ZH_REQUEST_LOCK. An allocation needs *)
(* one page and is at most the maximum capacity (larger ones fail at once).  *)
(* Teardown (Z_STOP) and the bounded retry of large objects are not modelled.*)
EXTENDS Naturals, FiniteSets

CONSTANTS Allocators, MaxPages, MaxAllocs, FutexCompares, InlineUnderLock,
          OomNeedsMajor, BusyDoubleWait

VARIABLES free, live, gY, gO,     \* pages: free, live, young garbage, old garbage
          request, active, drv,   \* ZH_REQUEST, ZH_ACTIVE (1 minor, 2 major), driver pc
          lock, pro,              \* inline owner holds ZH_REQUEST_LOCK; proactive budget
          pc, delta, maj, dbl,    \* allocator pc, epoch distance, cycles # 0, second wait
          prog, armed, full, left \* progress seen; major began / ended during the stall

vars   == <<free, live, gY, gO, request, active, drv, lock, pro,
            pc, delta, maj, dbl, prog, armed, full, left>>
pages  == <<free, live, gY, gO>>
driver == <<request, active, drv, pro>>
local  == <<delta, maj, dbl, armed, full, left>>

All(v)  == [a \in Allocators |-> v]
Waiting == {"await", "fwait", "asleep"}
Stalled == Waiting \cup {"collect"}
Unlocked == lock = {}
Max(x, y) == IF x > y THEN x ELSE y
Goto(a, p) == pc' = [pc EXCEPT ![a] = p]

Init ==
  /\ live \in 0..MaxPages /\ gY \in 0..(MaxPages - live)
  /\ gO = MaxPages - live - gY /\ free = 0
  /\ request = 0 /\ active = 0 /\ drv \in {"off", "idle"} /\ lock = {} /\ pro = TRUE
  /\ pc = All("try") /\ delta = All(0) /\ maj = All(FALSE) /\ dbl = All(FALSE)
  /\ prog = All(FALSE) /\ armed = All(FALSE) /\ full = All(FALSE) /\ left = All(MaxAllocs)

ResetStall(a) ==
  /\ delta' = [delta EXCEPT ![a] = 0] /\ maj' = [maj EXCEPT ![a] = FALSE]
  /\ dbl' = [dbl EXCEPT ![a] = FALSE] /\ armed' = [armed EXCEPT ![a] = FALSE]
  /\ full' = [full EXCEPT ![a] = FALSE]

(* zDriverCollectMinor / zDriverCollectMajor, reduced to their page effect.  *)
Reclaim(major) ==
  LET k == gY + (IF major THEN gO ELSE 0) IN
  /\ free' = free + k /\ gY' = 0 /\ gO' = (IF major THEN 0 ELSE gO) /\ live' = live
  /\ prog' = IF k > 0 THEN All(TRUE) ELSE prog

(* zTryAllocRaw succeeds: the page changes ZH_EDEN_PAGES for every staller.  *)
AllocOk(a) ==
  /\ pc[a] \in {"try", "retry"} /\ free > 0 /\ free' = free - 1
  /\ \/ live' = live + 1 /\ gY' = gY
     \/ live' = live /\ gY' = gY + 1
  /\ gO' = gO /\ prog' = [All(TRUE) EXCEPT ![a] = FALSE]
  /\ left' = [left EXCEPT ![a] = @ - 1]
  /\ Goto(a, IF left[a] = 1 THEN "done" ELSE "try")
  /\ ResetStall(a) /\ UNCHANGED <<driver, lock>>

AllocFail(a) ==
  /\ pc[a] = "try" /\ free = 0 /\ Goto(a, "collect")
  /\ ResetStall(a) /\ prog' = [prog EXCEPT ![a] = FALSE]
  /\ UNCHANGED <<pages, driver, lock, left>>

RetryFail(a) ==
  /\ pc[a] = "retry" /\ free = 0 /\ Goto(a, "decide")
  /\ UNCHANGED <<pages, driver, lock, local, prog>>

(* zRetryAfterCollection: exhaustion needs cycles # 0, no progress, no cycle.*)
Decide(a) ==
  /\ pc[a] = "decide"
  /\ IF (maj[a] \/ ~OomNeedsMajor) /\ ~prog[a] /\ active = 0
       THEN Goto(a, "oom") /\ UNCHANGED <<maj, prog>>
       ELSE /\ Goto(a, "collect") /\ maj' = [maj EXCEPT ![a] = TRUE]
            /\ prog' = [prog EXCEPT ![a] = FALSE]
  /\ UNCHANGED <<pages, driver, lock, delta, dbl, armed, full, left>>

(* zRuntimeCollect with a driver: sample and post under ZH_REQUEST_LOCK.     *)
Collect(a) ==
  /\ pc[a] = "collect" /\ drv # "off" /\ Unlocked /\ Goto(a, "await")
  /\ request' = IF maj[a] \/ active = 0
                  THEN Max(request, IF maj[a] THEN 2 ELSE 1) ELSE request
  /\ delta' = [delta EXCEPT ![a] = 0]
  /\ dbl' = [dbl EXCEPT ![a] = maj[a] /\ active # 0 /\ BusyDoubleWait]
  /\ UNCHANGED <<pages, active, drv, pro, lock, maj, prog, armed, full, left>>

(* zRuntimeCollect without a driver: collect while holding the lock.         *)
InlineBegin(a) ==
  /\ pc[a] = "collect" /\ drv = "off" /\ (Unlocked \/ ~InlineUnderLock)
  /\ Goto(a, "inline") /\ lock' = IF InlineUnderLock THEN {a} ELSE {}
  /\ UNCHANGED <<pages, driver, local, prog>>

InlineEnd(a) ==
  /\ pc[a] = "inline" /\ Goto(a, "retry") /\ lock' = {} /\ Reclaim(maj[a])
  /\ full' = [full EXCEPT ![a] = @ \/ maj[a]]
  /\ UNCHANGED <<driver, delta, maj, dbl, armed, left>>

(* zAwaitChange: load; the second wait only if exactly the busy cycle ended. *)
Await(a) ==
  /\ pc[a] = "await"
  /\ IF delta[a] = 0 THEN Goto(a, "fwait") /\ UNCHANGED <<delta, dbl>>
     ELSE /\ delta' = [delta EXCEPT ![a] = 0] /\ dbl' = [dbl EXCEPT ![a] = FALSE]
          /\ IF dbl[a] /\ delta[a] = 1 THEN pc' = pc ELSE Goto(a, "retry")
  /\ UNCHANGED <<pages, driver, lock, maj, prog, armed, full, left>>

(* osAddrWait32 compares the word again, atomically with going to sleep.     *)
FutexWait(a) ==
  /\ pc[a] = "fwait"
  /\ Goto(a, IF delta[a] = 0 \/ ~FutexCompares THEN "asleep" ELSE "await")
  /\ UNCHANGED <<pages, driver, lock, local, prog>>

DriverStart ==
  /\ drv = "off" /\ drv' = "idle"
  /\ UNCHANGED <<pages, request, active, pro, lock, pc, local, prog>>

PostProactive ==
  /\ drv = "idle" /\ pro /\ request = 0 /\ Unlocked /\ request' = 1 /\ pro' = FALSE
  /\ UNCHANGED <<pages, active, drv, lock, pc, local, prog>>

(* zDriverMain *)
DriverTake ==
  /\ drv = "idle" /\ request # 0 /\ Unlocked
  /\ active' = request /\ request' = 0 /\ drv' = "run"
  /\ armed' = [a \in Allocators |-> armed[a] \/ (request = 2 /\ pc[a] \in Stalled)]
  /\ UNCHANGED <<pages, pro, lock, pc, delta, maj, dbl, prog, full, left>>

DriverReclaim ==
  /\ drv = "run" /\ drv' = "finish" /\ Reclaim(active = 2)
  /\ UNCHANGED <<request, active, pro, lock, pc, local>>

DriverFinish ==
  /\ drv = "finish" /\ Unlocked /\ active' = 0 /\ drv' = "wake"
  /\ full' = [a \in Allocators |-> full[a] \/ armed[a]] /\ armed' = All(FALSE)
  /\ delta' = [a \in Allocators |->
       IF pc[a] \in Waiting /\ delta[a] < 2 THEN delta[a] + 1 ELSE delta[a]]
  /\ UNCHANGED <<pages, request, pro, lock, pc, maj, dbl, prog, left>>

DriverWake ==
  /\ drv = "wake" /\ drv' = "idle"
  /\ pc' = [a \in Allocators |-> IF pc[a] = "asleep" THEN "await" ELSE pc[a]]
  /\ UNCHANGED <<pages, request, active, pro, lock, local, prog>>

Next ==
  \/ \E a \in Allocators :
       \/ AllocOk(a) \/ AllocFail(a) \/ RetryFail(a) \/ Decide(a) \/ Collect(a)
       \/ InlineBegin(a) \/ InlineEnd(a) \/ Await(a) \/ FutexWait(a)
  \/ DriverStart \/ PostProactive
  \/ DriverTake \/ DriverReclaim \/ DriverFinish \/ DriverWake

Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ {free, live, gY, gO} \subseteq 0..MaxPages
  /\ request \in 0..2 /\ active \in 0..2 /\ pro \in BOOLEAN /\ lock \subseteq Allocators
  /\ drv \in {"off", "idle", "run", "finish", "wake"}
  /\ pc \in [Allocators -> {"try", "collect", "inline", "await", "fwait", "asleep",
                            "retry", "decide", "done", "oom"}]
  /\ delta \in [Allocators -> 0..2] /\ left \in [Allocators -> 0..MaxAllocs]
  /\ {maj, dbl, prog, armed, full} \subseteq [Allocators -> BOOLEAN]

(* A waiter for the current epoch always has a running or requested cycle    *)
(* ahead of it, and a sleeper whose epoch ended has its wake-up pending.     *)
NoLostAllocWakeup == \A a \in Allocators :
  /\ (pc[a] \in Waiting /\ delta[a] = 0) => (drv # "off" /\ (active # 0 \/ request # 0))
  /\ (pc[a] = "asleep" /\ delta[a] # 0) => drv = "wake"

SingleActiveCycle ==
  (IF drv \in {"run", "finish"} THEN 1 ELSE 0)
    + Cardinality({a \in Allocators : pc[a] = "inline"}) <= 1

(* A complete major cycle both began and ended inside the reported stall.    *)
OomOnlyAfterFullGC == \A a \in Allocators : pc[a] = "oom" => full[a]

PageConservation == free + live + gY + gO = MaxPages
=============================================================================
