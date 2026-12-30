-------------------------- MODULE ProcessLifecycle --------------------------
(***************************************************************************)
(* SubProcess on Unix: process/sub_process.cj, process.cj, process_stream.cj *)
(* and native/process_ffi_unix.c. Actors: concurrent wait() callers (some    *)
(* with a timeout), one terminate(), one reader of stdOutPipe (what          *)
(* waitOutput spawns at sub_process.cj:260), the kernel.                     *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS Waiters, Timed,
          WaitMutex,          \* pollSubProcessExit :468; FALSE = control
          StreamMutex,        \* subProcessCloseStdStream :287; FALSE = control
          TerminateLocked,    \* FALSE = production; TRUE = proposed fix
          ReaderHoldsStream   \* FALSE = production; TRUE = proposed fix

VARIABLES child, pid, reaped, wlock, slock, fd, handle, closes, pc, res,
          term, rdr, rlocal, output, bad
vars == <<child, pid, reaped, wlock, slock, fd, handle, closes, pc, res,
          term, rdr, rlocal, output, bad>>

Init == /\ child = "run"        \* run | zombie | gone
        /\ pid = "child"        \* who owns the pid number: child | free | other
        /\ reaped = FALSE       \* _waitReaped (exit code cached with it)
        /\ wlock = "free" /\ slock = "free"
        /\ fd = "open"          \* parent pipe fd number: open | closed | other
        /\ handle = TRUE        \* _fileHandle != INVALID_HANDLE
        /\ closes = 0
        /\ pc = [w \in Waiters |-> "poll"] /\ res = [w \in Waiters |-> "none"]
        /\ term = "check" /\ rdr = "check" /\ rlocal = FALSE
        /\ output = 1           \* bytes the child wrote and nobody read yet
        /\ bad = {}

Go(w, l) == pc' = [pc EXCEPT ![w] = l]
Kern == <<child, pid, fd>>
Strm == <<slock, handle, closes, rdr, rlocal, output>>

ChildExit == /\ child = "run" /\ child' = "zombie"
             /\ UNCHANGED <<pid, reaped, wlock, slock, fd, handle, closes, pc, res, term, rdr, rlocal, output, bad>>
PidReuse == /\ pid = "free" /\ pid' = "other"
            /\ UNCHANGED <<child, reaped, wlock, slock, fd, handle, closes, pc, res, term, rdr, rlocal, output, bad>>
FdReuse == /\ fd = "closed" /\ fd' = "other"
           /\ UNCHANGED <<child, pid, reaped, wlock, slock, handle, closes, pc, res, term, rdr, rlocal, output, bad>>

\* pollSubProcessExit :467
PollLock(w) == /\ pc[w] = "poll" /\ (WaitMutex => wlock = "free")
               /\ wlock' = IF WaitMutex THEN w ELSE wlock
               /\ IF reaped THEN /\ res' = [res EXCEPT ![w] = "code"] /\ Go(w, "unlock")
                            ELSE UNCHANGED res /\ Go(w, "waitpid")
               /\ UNCHANGED <<Kern, reaped, Strm, term, bad>>
\* CJ_OS_WaitSubProcessExitNonBlocking: waitpid(pid, WNOHANG)
WaitPid(w) == /\ pc[w] = "waitpid"
              /\ CASE child = "zombie" -> /\ child' = "gone" /\ pid' = "free"
                                          /\ res' = [res EXCEPT ![w] = "code"]
                                          /\ Go(w, "store")
                   [] child = "run" -> Go(w, "unlock") /\ UNCHANGED <<child, pid, res>>
                   [] OTHER -> /\ res' = [res EXCEPT ![w] = "echild"]
                               /\ Go(w, "unlock") /\ UNCHANGED <<child, pid>>
              /\ UNCHANGED <<fd, reaped, wlock, Strm, term, bad>>
Store(w) == /\ pc[w] = "store" /\ reaped' = TRUE /\ Go(w, "unlock")
            /\ UNCHANGED <<Kern, wlock, Strm, res, term, bad>>
\* getWaitExitCode :406 loop: return, retry after 1ms, or TimeoutException
Unlock(w) == /\ pc[w] = "unlock"
             /\ wlock' = IF wlock = w THEN "free" ELSE wlock
             /\ IF res[w] # "none" THEN Go(w, "slock") /\ UNCHANGED res
                ELSE \/ Go(w, "poll") /\ UNCHANGED res
                     \/ w \in Timed /\ res' = [res EXCEPT ![w] = "timeout"] /\ Go(w, "done")
             /\ UNCHANGED <<Kern, reaped, Strm, term, bad>>

\* subProcessCloseStdStream :286 -> PipeInputStream.close process_stream.cj:168
CloseLock(w) == /\ pc[w] = "slock" /\ (StreamMutex => slock = "free")
                /\ (ReaderHoldsStream => rdr \notin {"load", "read"})
                /\ slock' = IF StreamMutex THEN w ELSE slock
                /\ Go(w, IF handle THEN "closefd" ELSE "sunlock")
                /\ UNCHANGED <<Kern, reaped, wlock, handle, closes, rdr, rlocal, output, res, term, bad>>
CloseFd(w) == /\ pc[w] = "closefd" /\ Go(w, "invalidate")       \* :173
              /\ closes' = closes + 1
              /\ bad' = IF fd = "other" THEN bad \cup {"close_foreign_fd"} ELSE bad
              /\ fd' = "closed"
              /\ UNCHANGED <<child, pid, reaped, wlock, slock, handle, rdr, rlocal, output, res, term>>
Invalidate(w) == /\ pc[w] = "invalidate" /\ handle' = FALSE /\ Go(w, "sunlock")  \* :174
                 /\ UNCHANGED <<Kern, reaped, wlock, slock, closes, rdr, rlocal, output, res, term, bad>>
CloseUnlock(w) == /\ pc[w] = "sunlock" /\ Go(w, "done")
                  /\ slock' = IF slock = w THEN "free" ELSE slock
                  /\ UNCHANGED <<Kern, reaped, wlock, handle, closes, rdr, rlocal, output, res, term, bad>>

\* terminateAliveProcess process.cj:326. A zombie still has /proc start time,
\* so CJ_OS_GetProcessAliveStatus reports ALIVE until it is reaped.
TermCheck == /\ term = "check" /\ (TerminateLocked => wlock = "free")
             /\ wlock' = IF TerminateLocked THEN "term" ELSE wlock
             /\ term' = IF pid = "child" THEN "kill" ELSE "notalive"
             /\ UNCHANGED <<Kern, reaped, Strm, pc, res, bad>>
TermKill == /\ term = "kill" /\ term' = IF pid = "free" THEN "esrch" ELSE "sent"
            /\ child' = IF pid = "child" /\ child = "run" THEN "zombie" ELSE child
            /\ bad' = IF pid = "other" THEN bad \cup {"kill_foreign_pid"} ELSE bad
            /\ UNCHANGED <<pid, fd, reaped, wlock, Strm, pc, res>>
TermUnlock == /\ wlock = "term" /\ term # "kill" /\ wlock' = "free"
              /\ UNCHANGED <<Kern, reaped, Strm, pc, res, term, bad>>

\* PipeInputStream.read :148 validity test, :191 field load, read(2).
\* "refused": the stream was closed before this reader read anything.
RdCheck == /\ rdr = "check" /\ (ReaderHoldsStream => slock = "free")
           /\ rdr' = IF handle THEN "load" ELSE (IF output = 1 THEN "refused" ELSE "error")
           /\ UNCHANGED <<Kern, reaped, wlock, slock, handle, closes, rlocal, output, pc, res, term, bad>>
RdLoad == /\ rdr = "load" /\ rlocal' = handle /\ rdr' = "read"
          /\ UNCHANGED <<Kern, reaped, wlock, slock, handle, closes, output, pc, res, term, bad>>
RdRead == /\ rdr = "read"
          /\ IF ~rlocal \/ fd = "closed"
             THEN rdr' = "error" /\ UNCHANGED <<output, bad>>
             ELSE IF fd = "other"
             THEN rdr' = "error" /\ bad' = bad \cup {"read_foreign_fd"} /\ UNCHANGED output
             ELSE /\ UNCHANGED bad
                  /\ \/ output = 1 /\ output' = 0 /\ rdr' = (IF ReaderHoldsStream THEN "load" ELSE "check")
                     \/ output = 0 /\ child # "run" /\ rdr' = "eof" /\ UNCHANGED output
          /\ UNCHANGED <<Kern, reaped, wlock, slock, handle, closes, rlocal, pc, res, term>>

AllDone == /\ \A w \in Waiters : pc[w] = "done"
           /\ term \in {"notalive", "sent", "esrch"} /\ rdr \in {"eof", "error", "refused"} /\ wlock = "free"
Terminated == AllDone /\ UNCHANGED vars

Next == \/ ChildExit \/ PidReuse \/ FdReuse
        \/ \E w \in Waiters : PollLock(w) \/ WaitPid(w) \/ Store(w) \/ Unlock(w)
                              \/ CloseLock(w) \/ CloseFd(w) \/ Invalidate(w) \/ CloseUnlock(w)
        \/ TermCheck \/ TermKill \/ TermUnlock \/ RdCheck \/ RdLoad \/ RdRead \/ Terminated

Spec == Init /\ [][Next]_vars

TypeOK == /\ child \in {"run", "zombie", "gone"} /\ pid \in {"child", "free", "other"}
          /\ fd \in {"open", "closed", "other"} /\ closes \in 0..Cardinality(Waiters)
\* Every successful wait() reports the one real exit status, never -1/ECHILD.
WaitersAgree == \A w \in Waiters : res[w] # "echild"
ReapOnce == reaped => child = "gone"
TimeoutKeepsChild == \A w \in Waiters : res[w] = "timeout" => pc[w] = "done"
CloseOnce == closes <= 1 /\ "close_foreign_fd" \notin bad
NoZombieAfterWait == (\E w \in Waiters : pc[w] = "done" /\ res[w] = "code") => child = "gone"

\* [FIND] PROC-1: violated with TerminateLocked = FALSE
NeverKillStranger == "kill_foreign_pid" \notin bad
\* [FIND] PROC-2: violated with ReaderHoldsStream = FALSE
NeverReadStranger == "read_foreign_fd" \notin bad
\* A reader that started on an open stream must reach end of file.
ReaderGetsAllOutput == rdr # "error"
=============================================================================
