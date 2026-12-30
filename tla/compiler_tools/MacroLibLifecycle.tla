------------------------- MODULE MacroLibLifecycle -------------------------
(***************************************************************************)
(* cjcj packages/macro: macro dylib handles, macro tasks and CloseRuntime. *)
(*                                                                         *)
(* OpenMacroLibrary looks a path up in openedLibHandles under              *)
(* openedLibHandlesLock, releases the lock, maps the image, and only       *)
(* afterwards does its caller publish it with SetOpenedLibHandles.         *)
(* Production is safe from the resulting check-then-act race only because  *)
(* evalServerCalls / ResolveMacroCall resolve every call on one thread     *)
(* before EvaluateReadyNativeCalls starts workers (SerialResolve).         *)
(* AtomicOpen is the lock-owned alternative.                               *)
(*                                                                         *)
(* LLHandles (packages/lltext) is NOT a dylib table: it maps LLVM-text IR  *)
(* objects to integer ids and is released when the last LLContext is       *)
(* disposed.  It shares no variable with openedLibHandles, so there is no  *)
(* cross-table property to check; each table has its own invariants here.  *)
(* `focus` picks which independent half steps in a behaviour, giving the   *)
(* sum of the two state spaces instead of their product.                   *)
(*                                                                         *)
(* Handle ids are the ids of the workers that created them.  The Load*,    *)
(* Lookup* and Open* labels abstract LoadCJLibrary / dlmopen.  Memory is   *)
(* sequentially consistent; crashes of the worker process are not modeled. *)
(***************************************************************************)
EXTENDS Integers, FiniteSets

CONSTANTS NumWorkers, NumLibs, NumClosers, NumUnits,
          AtomicOpen,             \* lookup, map and publish under one lock
          SerialResolve,          \* resolve all calls before any task starts
          TrackOnRegisterFailure, \* publish an image whose registration failed
          WaitOutstanding,        \* CloseRuntime drains outstandingTasks
          SerializeClosers,       \* second closer waits for the first
          KeepMapped,             \* CloseRuntime never unmaps macro images
          DisposeOnce,            \* LLVMContextHandle.close checks `closed`
          NeverReuseIds           \* LLHandles.next is monotonic

Workers == 1..NumWorkers
Libs    == 1..NumLibs
Closers == 1..NumClosers
Units   == 1..NumUnits

VARIABLES focus,
          lib, wpc, hold,                       \* macro calls
          native, registry, bad, loads, closes, \* images and openedLibHandles
          closing, closed, closeFailed, fini, cpc, snap,
          upc, ident, table, live, nextId       \* LLHandles

callVars  == <<lib, wpc, hold>>
imageVars == <<native, registry, bad, loads, closes>>
closeVars == <<closing, closed, closeFailed, fini, cpc, snap>>
llVars    == <<upc, ident, table, live, nextId>>
vars      == <<focus, callVars, imageVars, closeVars, llVars>>

Init ==
  /\ focus \in {"macro", "ll"}
  /\ lib \in [Workers -> Libs]
  /\ wpc = [w \in Workers |-> "idle"]
  /\ hold = [w \in Workers |-> 0]
  /\ native = {} /\ registry = {} /\ bad = {}
  /\ loads = [l \in Libs |-> 0]
  /\ closes = [w \in Workers |-> 0]
  /\ closing = FALSE /\ closed = FALSE /\ closeFailed = FALSE
  /\ fini = 0
  /\ cpc = [c \in Closers |-> "start"]
  /\ snap = [c \in Closers |-> {}]
  /\ upc = [u \in Units |-> "none"]
  /\ ident = [u \in Units |-> 0]
  /\ table = {}
  /\ live = 0
  /\ nextId = 1

----------------------------------------------------------------------------
(* Resolution: FindMacroDefMethod -> OpenMacroLibrary -> SetOpenedLibHandles *)

Known(w)      == {h \in registry : lib[h] = lib[w]}
MayResolve(w) == SerialResolve =>
                   \A v \in Workers \ {w} : wpc[v] \notin {"miss", "loaded"}

UseKnown(w) ==
  LET h == CHOOSE x \in Known(w) : TRUE IN
    IF h \in bad
      THEN /\ wpc' = [wpc EXCEPT ![w] = "error"]
           /\ UNCHANGED hold
      ELSE /\ wpc' = [wpc EXCEPT ![w] = "resolved"]
           /\ hold' = [hold EXCEPT ![w] = h]

LookupHit(w) ==
  /\ wpc[w] = "idle" /\ MayResolve(w) /\ Known(w) # {}
  /\ UseKnown(w)
  /\ UNCHANGED <<focus, lib, imageVars, closeVars, llVars>>

LookupMiss(w) ==
  /\ ~AtomicOpen
  /\ wpc[w] = "idle" /\ MayResolve(w) /\ Known(w) = {}
  /\ wpc' = [wpc EXCEPT ![w] = "miss"]
  /\ UNCHANGED <<focus, lib, hold, imageVars, closeVars, llVars>>

\* LoadCJLibrary / dlmopen succeeded, handle not yet published.
LoadImage(w) ==
  /\ wpc[w] = "miss"
  /\ native' = native \cup {w}
  /\ loads' = [loads EXCEPT ![lib[w]] = @ + 1]
  /\ wpc' = [wpc EXCEPT ![w] = "loaded"]
  /\ hold' = [hold EXCEPT ![w] = w]
  /\ UNCHANGED <<focus, lib, registry, bad, closes, closeVars, llVars>>

SetOpened(w) ==
  /\ wpc[w] = "loaded"
  /\ registry' = registry \cup {w}
  /\ wpc' = [wpc EXCEPT ![w] = "resolved"]
  /\ UNCHANGED <<focus, lib, hold, native, bad, loads, closes, closeVars, llVars>>

OpenAtomic(w) ==
  /\ AtomicOpen
  /\ wpc[w] = "idle" /\ MayResolve(w) /\ Known(w) = {}
  /\ native' = native \cup {w}
  /\ registry' = registry \cup {w}
  /\ loads' = [loads EXCEPT ![lib[w]] = @ + 1]
  /\ wpc' = [wpc EXCEPT ![w] = "resolved"]
  /\ hold' = [hold EXCEPT ![w] = w]
  /\ UNCHANGED <<focus, lib, bad, closes, closeVars, llVars>>

\* The image cannot be mapped at all: nothing to track.
LoadFails(w) ==
  /\ \/ wpc[w] = "miss"
     \/ AtomicOpen /\ wpc[w] = "idle" /\ MayResolve(w) /\ Known(w) = {}
  /\ wpc' = [wpc EXCEPT ![w] = "error"]
  /\ UNCHANGED <<focus, lib, hold, imageVars, closeVars, llVars>>

\* OpenMacroInNamespace: dlmopen succeeded, RegisterMacroHostDispatchInNamespace
\* returned a message.  Production returns a fresh, closed RuntimeHandle(path).
RegisterFails(w) ==
  /\ \/ wpc[w] = "miss"
     \/ AtomicOpen /\ wpc[w] = "idle" /\ MayResolve(w) /\ Known(w) = {}
  /\ native' = native \cup {w}
  /\ loads' = [loads EXCEPT ![lib[w]] = @ + 1]
  /\ bad' = bad \cup {w}
  /\ registry' = IF TrackOnRegisterFailure THEN registry \cup {w} ELSE registry
  /\ wpc' = [wpc EXCEPT ![w] = "error"]
  /\ UNCHANGED <<focus, lib, hold, closes, closeVars, llVars>>

----------------------------------------------------------------------------
(* Tasks: SubmitTask / CompleteTask *)

Running == {w \in Workers : wpc[w] = "running"}
Stuck   == {w \in Workers : wpc[w] = "stuck"}

MaySubmit == SerialResolve =>
               \A v \in Workers : wpc[v] \notin {"idle", "miss", "loaded"}

SubmitTask(w) ==
  /\ wpc[w] = "resolved" /\ MaySubmit
  /\ wpc' = [wpc EXCEPT ![w] = IF closing THEN "rejected" ELSE "running"]
  /\ UNCHANGED <<focus, lib, hold, imageVars, closeVars, llVars>>

CompleteTask(w) ==
  /\ wpc[w] = "running"
  /\ wpc' = [wpc EXCEPT ![w] = "done"]
  /\ UNCHANGED <<focus, lib, hold, imageVars, closeVars, llVars>>

\* GetTaskRet failed: taskFailure is set and the future stays outstanding.
TaskWaitFails(w) ==
  /\ wpc[w] = "running"
  /\ wpc' = [wpc EXCEPT ![w] = "stuck"]
  /\ UNCHANGED <<focus, lib, hold, imageVars, closeVars, llVars>>

----------------------------------------------------------------------------
(* CloseRuntime *)

BeginClose(c) ==
  /\ cpc[c] = "start"
  /\ (SerializeClosers /\ closing) => (closed \/ closeFailed)
  /\ closing' = TRUE
  /\ cpc' = [cpc EXCEPT ![c] = IF closeFailed THEN "threw"
                               ELSE IF closed THEN "returned" ELSE "draining"]
  /\ snap' = [snap EXCEPT ![c] = IF KeepMapped \/ closed \/ closeFailed
                                 THEN {} ELSE registry]
  /\ UNCHANGED <<focus, callVars, imageVars, closed, closeFailed, fini, llVars>>

CloseThrows(c) ==
  /\ cpc[c] = "draining" /\ WaitOutstanding /\ Stuck # {}
  /\ closeFailed' = TRUE
  /\ cpc' = [cpc EXCEPT ![c] = "threw"]
  /\ UNCHANGED <<focus, callVars, imageVars, closing, closed, fini, snap, llVars>>

FinishRuntime(c) ==
  /\ cpc[c] = "draining"
  /\ WaitOutstanding => (Running = {} /\ Stuck = {})
  /\ fini' = fini + 1
  /\ closed' = TRUE
  /\ cpc' = [cpc EXCEPT ![c] = "returned"]
  /\ native' = native \ snap[c]
  /\ registry' = registry \ snap[c]
  /\ closes' = [w \in Workers |-> IF w \in snap[c] THEN closes[w] + 1 ELSE closes[w]]
  /\ UNCHANGED <<focus, callVars, bad, loads, closing, closeFailed, snap, llVars>>

----------------------------------------------------------------------------
(* LLHandles: one LLVMContextHandle per codegen unit *)

ContextCreated(u) ==
  /\ upc[u] = "none"
  /\ upc' = [upc EXCEPT ![u] = "live"]
  /\ live' = live + 1
  /\ UNCHANGED <<focus, callVars, imageVars, closeVars, ident, table, nextId>>

HandleOf(u) ==
  /\ upc[u] = "live"
  /\ upc' = [upc EXCEPT ![u] = "handled"]
  /\ ident' = [ident EXCEPT ![u] = nextId]
  /\ table' = table \cup {<<nextId, u>>}
  /\ nextId' = nextId + 1
  /\ UNCHANGED <<focus, callVars, imageVars, closeVars, live>>

ContextDisposed(u) ==
  /\ \/ upc[u] = "handled"
     \/ ~DisposeOnce /\ upc[u] = "disposed"
  /\ upc' = [upc EXCEPT ![u] = IF upc[u] = "handled" THEN "disposed" ELSE "redisposed"]
  /\ live' = live - 1
  /\ table' = IF live - 1 = 0 THEN {} ELSE table
  /\ nextId' = IF live - 1 = 0 /\ ~NeverReuseIds THEN 1 ELSE nextId
  /\ UNCHANGED <<focus, callVars, imageVars, closeVars, ident>>

----------------------------------------------------------------------------
MacroNext ==
  \/ \E w \in Workers :
       \/ LookupHit(w) \/ LookupMiss(w) \/ LoadImage(w) \/ SetOpened(w)
       \/ OpenAtomic(w) \/ LoadFails(w) \/ RegisterFails(w)
       \/ SubmitTask(w) \/ CompleteTask(w) \/ TaskWaitFails(w)
  \/ \E c \in Closers : BeginClose(c) \/ CloseThrows(c) \/ FinishRuntime(c)

LLNext == \E u \in Units : ContextCreated(u) \/ HandleOf(u) \/ ContextDisposed(u)

Next == \/ focus = "macro" /\ MacroNext
        \/ focus = "ll" /\ LLNext

Spec == Init /\ [][Next]_vars

----------------------------------------------------------------------------
TypeOK ==
  /\ focus \in {"macro", "ll"}
  /\ lib \in [Workers -> Libs]
  /\ wpc \in [Workers -> {"idle", "miss", "loaded", "resolved", "running",
                          "stuck", "done", "rejected", "error"}]
  /\ hold \in [Workers -> 0..NumWorkers]
  /\ native \subseteq Workers /\ registry \subseteq Workers /\ bad \subseteq Workers
  /\ cpc \in [Closers -> {"start", "draining", "returned", "threw"}]
  /\ fini \in 0..NumClosers
  /\ upc \in [Units -> {"none", "live", "handled", "disposed", "redisposed"}]

\* An image is never unmapped while a call still holds its symbol pointer.
NoCloseWhileHeld ==
  \A w \in Workers : wpc[w] \in {"loaded", "resolved", "running", "stuck"}
                       => hold[w] \in native

\* First loads of one path, however interleaved, map the image once.
SingleLoadPerLibrary == \A l \in Libs : loads[l] <= 1

\* Every mapped image is in openedLibHandles, except inside the publish window.
RegistryMatchesMapped ==
  /\ registry \subseteq native
  /\ \A h \in native : h \in registry \/ wpc[h] = "loaded"

NoDoubleClose == \A w \in Workers : closes[w] <= 1

FiniOnlyWhenQuiescent == fini > 0 => (Running = {} /\ Stuck = {})

AtMostOneFini == fini <= 1

LiveHandleResolves == \A u \in Units : upc[u] = "handled" => <<ident[u], u>> \in table

StaleHandleNeverAliases ==
  \A u \in Units : upc[u] \in {"disposed", "redisposed"}
                     => \A v \in Units \ {u} : <<ident[u], v>> \notin table

TableReleasedWhenIdle ==
  (\A u \in Units : upc[u] \in {"none", "disposed"}) => table = {}
=============================================================================
