-------------------------- MODULE AsmTransitionAbi --------------------------
(***************************************************************************)
(* rt_asm C2N / N2C / context-switch stubs with rt_api/rt_transition.cj,   *)
(* the rt_sys vmem and futex PALs, and rt_diag, HEAD 1e9787ce.             *)
(*                                                                         *)
(* Init picks one of five independent workloads, so their state spaces add *)
(* instead of multiplying:                                                 *)
(*  "xfer"   one carrier nests C2N and N2C frames, grows its stack and is  *)
(*           preempted while a GC stops the world.  A frame's number is    *)
(*           its depth; the unwind context holds the C2N frame it names.   *)
(*  "vmem"   two callers race diagBuffer's commit + CAS publication; one   *)
(*           reserve/commit/touch/release region.                          *)
(*  "futex"  one FUTEX_WAIT caller, one waker posting twice, one thief     *)
(*           that puts the word back to its old value (ABA).               *)
(*  "diag"   CPU profile start/stop, one sampler, a GC request.            *)
(*  "dump"   two header writers.                                           *)
(*                                                                         *)
(* Callee-saved registers are one token: a body running at depth n leaves  *)
(* n in them.  Stack alignment and the x86-64 red zone are arithmetic, not *)
(* interleaving; bfs_rt_abi_sys.py checks them on the real asm text.       *)
(*                                                                         *)
(* The cfg describes the FIXED protocol.  HEAD's rt_diag differs in        *)
(* SkipUncommitted, HeaderPrivate and WriteInSaferegion, all FALSE there   *)
(* ([FIND] D1..D3 in bfs_rt_abi_sys.py).                                   *)
(* Not modelled: exceptions crossing stubs, foreign thread attach, OHOS UI *)
(* stacks, weak memory.  Saferegion enter/leave is atomic (see rt_sync).   *)
(***************************************************************************)
EXTENDS Integers, Sequences, FiniteSets

CONSTANTS MaxDepth,             \* nested transition frames
          CtxBeforeSafe,        \* context stored before syncEnterSaferegion
          RestoresCalleeSaved,  \* stub epilogues reload callee-saved registers
          SaveBeforePublish,    \* CjCtxSave precedes making the task runnable
          PinBalanced,          \* MRT_SetNativeStackPin(1) undoes (0)
          GrowInPlace,          \* rtExtendStack never moves a stack
          LoserFreesOwn,        \* the CAS loser unmaps only its candidate
          CommitChecked,        \* vmemCommitReserved's result is honoured
          KernelValueCheck,     \* FUTEX_WAIT compares the word before sleeping
          WaiterRechecks,       \* a futex return is only a hint
          SkipUncommitted,      \* Stop exports only fully written samples
          HeaderPrivate,        \* each dump formats its own header buffer
          WriteInSaferegion     \* a blocking diagnostic write is in a saferegion

VARIABLES mode, gcs,
          pc, stk, ctx, insafe, pin, reg, tcb, stable, moved, grown, cpuok,
          slot, map, vpc, buf, uaf, arena, apc,
          word, wpc, kpc, posts, thief, phantom,
          prof, cnt, tag, sess, rpc, ridx, rsess, cpc, n, torn,
          hbuf, hpc, hbad

xferVars  == <<pc, stk, ctx, insafe, pin, reg, tcb, stable, moved, grown, cpuok>>
vmemVars  == <<slot, map, vpc, buf, uaf, arena, apc>>
futexVars == <<word, wpc, kpc, posts, thief, phantom>>
diagVars  == <<prof, cnt, tag, sess, rpc, ridx, rsess, cpc, n, torn>>
dumpVars  == <<hbuf, hpc, hbad>>
vars == <<mode, gcs, xferVars, vmemVars, futexVars, diagVars, dumpVars>>

Two == {1, 2}
Fresh == 99     \* registers written by CJThreadContextInit, never a depth

Init ==
  /\ mode \in {"xfer", "vmem", "futex", "diag", "dump"}
  /\ gcs = "idle"
  /\ pc = "gate" /\ stk = <<>> /\ ctx = 0 /\ insafe = FALSE /\ pin = 0
  /\ reg = 0 /\ tcb = Fresh /\ moved = FALSE /\ grown = FALSE
  /\ stable \in BOOLEAN /\ cpuok \in BOOLEAN
  /\ (mode # "xfer") => (stable /\ cpuok)
  /\ slot = 0 /\ map = [i \in Two |-> "none"] /\ vpc = [i \in Two |-> "load"]
  /\ buf = [i \in Two |-> 0] /\ uaf = FALSE /\ arena = "none" /\ apc = "reserve"
  /\ word = 0 /\ wpc = "load" /\ kpc = "post" /\ posts = 0 /\ thief = FALSE
  /\ phantom = FALSE
  /\ prof = 0 /\ cnt = 0 /\ tag = [i \in Two |-> 0] /\ sess = 0 /\ rpc = "idle"
  /\ ridx = 0 /\ rsess = 0 /\ cpc = "off" /\ n = 0 /\ torn = FALSE
  /\ hbuf = [i \in Two |-> 0] /\ hpc = [i \in Two |-> "fill"] /\ hbad = FALSE

(********************************** xfer ***********************************)
XferOnly == mode = "xfer" /\ UNCHANGED <<mode, vmemVars, futexVars, diagVars, dumpVars>>
Top == IF Len(stk) = 0 THEN [kind |-> "none", csr |-> 0, saved |-> 0, pinned |-> FALSE]
       ELSE Head(stk)
Below == IF Len(stk) = 0 THEN <<>> ELSE Tail(stk)
Number(i) == Len(stk) - i + 1
C2nFrames == {i \in 1..Len(stk) : stk[i].kind = "c2n"}
(* The innermost C2N frame: what a stack walker must find in the context.  *)
C2nTop == IF C2nFrames = {} THEN 0
          ELSE Number(CHOOSE i \in C2nFrames : \A j \in C2nFrames : i <= j)
Push(k) == <<[kind |-> k, csr |-> reg, saved |-> 0, pinned |-> FALSE]>> \o stk
Popped == IF RestoresCalleeSaved THEN Top.csr ELSE reg

(* _CGP_cjcj_cpu_gate runs before any other runtime code.                  *)
CpuGate ==
  /\ XferOnly /\ pc = "gate"
  /\ pc' = IF cpuok THEN "managed" ELSE "halt"
  /\ UNCHANGED <<gcs, stk, ctx, insafe, pin, reg, tcb, stable, moved, grown, cpuok>>

C2nCall ==
  /\ XferOnly /\ pc = "managed" /\ Len(stk) < MaxDepth
  /\ stk' = Push("c2n") /\ reg' = Len(stk) + 1 /\ pc' = "c2nEnter1"
  /\ UNCHANGED <<gcs, ctx, insafe, pin, tcb, stable, moved, grown, cpuok>>

(* rtEnterC2N: rtSaveC2N, then syncEnterSaferegion.                        *)
C2nEnter1 ==
  /\ XferOnly /\ pc = "c2nEnter1" /\ pc' = "c2nEnter2"
  /\ IF CtxBeforeSafe THEN ctx' = Len(stk) /\ insafe' = insafe
                      ELSE ctx' = ctx /\ insafe' = TRUE
  /\ UNCHANGED <<gcs, stk, pin, reg, tcb, stable, moved, grown, cpuok>>
C2nEnter2 ==
  /\ XferOnly /\ pc = "c2nEnter2" /\ pc' = "native"
  /\ ctx' = Len(stk) /\ insafe' = TRUE
  /\ UNCHANGED <<gcs, stk, pin, reg, tcb, stable, moved, grown, cpuok>>

(* rtLeaveC2N: syncLeaveSaferegion (waits out a stop), then rtDeleteC2N.   *)
C2nLeave1 ==
  /\ XferOnly /\ pc = "native" /\ Top.kind = "c2n" /\ gcs # "stopped"
  /\ pc' = "c2nLeave2" /\ insafe' = FALSE
  /\ UNCHANGED <<gcs, stk, ctx, pin, reg, tcb, stable, moved, grown, cpuok>>
C2nLeave2 ==
  /\ XferOnly /\ pc = "c2nLeave2"
  /\ pc' = "managed" /\ ctx' = 0 /\ reg' = Popped /\ stk' = Below
  /\ UNCHANGED <<gcs, insafe, pin, tcb, stable, moved, grown, cpuok>>

N2cCall ==
  /\ XferOnly /\ pc = "native" /\ Len(stk) < MaxDepth
  /\ stk' = Push("n2c") /\ reg' = Len(stk) + 1 /\ pc' = "n2cEnter1"
  /\ UNCHANGED <<gcs, ctx, insafe, pin, tcb, stable, moved, grown, cpuok>>

(* CJ_MCC_N2CStub: LeaveSaferegion, SaveTopManagedContext, SetNativePin(0).*)
N2cEnter1 ==
  /\ XferOnly /\ pc = "n2cEnter1" /\ gcs # "stopped"
  /\ pc' = "n2cEnter2" /\ insafe' = FALSE
  /\ UNCHANGED <<gcs, stk, ctx, pin, reg, tcb, stable, moved, grown, cpuok>>
N2cEnter2 ==
  /\ XferOnly /\ pc = "n2cEnter2"
  /\ pc' = "n2cEnter3" /\ ctx' = 0
  /\ stk' = <<[Top EXCEPT !.saved = ctx]>> \o Below
  /\ UNCHANGED <<gcs, insafe, pin, reg, tcb, stable, moved, grown, cpuok>>
(* rtPinNativeStack is a no-op on a stable stack.                          *)
N2cEnter3 ==
  /\ XferOnly /\ pc = "n2cEnter3" /\ pc' = "managed"
  /\ pin' = IF stable THEN pin ELSE pin + 1
  /\ stk' = <<[Top EXCEPT !.pinned = ~stable]>> \o Below
  /\ UNCHANGED <<gcs, ctx, insafe, reg, tcb, stable, moved, grown, cpuok>>

(* SetNativePin(1), RestoreTopManagedContext, EnterSaferegion, epilogue.   *)
N2cLeave1 ==
  /\ XferOnly /\ pc = "managed" /\ Top.kind = "n2c"
  /\ pc' = "n2cLeave2"
  /\ pin' = IF Top.pinned /\ PinBalanced THEN pin - 1 ELSE pin
  /\ stk' = <<[Top EXCEPT !.pinned = FALSE]>> \o Below
  /\ UNCHANGED <<gcs, ctx, insafe, reg, tcb, stable, moved, grown, cpuok>>
N2cLeave2 ==
  /\ XferOnly /\ pc = "n2cLeave2" /\ pc' = "n2cLeave3"
  /\ IF CtxBeforeSafe THEN ctx' = Top.saved /\ insafe' = insafe
                      ELSE ctx' = ctx /\ insafe' = TRUE
  /\ UNCHANGED <<gcs, stk, pin, reg, tcb, stable, moved, grown, cpuok>>
N2cLeave3 ==
  /\ XferOnly /\ pc = "n2cLeave3" /\ pc' = "native"
  /\ ctx' = Top.saved /\ insafe' = TRUE /\ reg' = Popped /\ stk' = Below
  /\ UNCHANGED <<gcs, pin, tcb, stable, moved, grown, cpuok>>

(* rtExtendStack: only stable stacks grow, by committing below the base.   *)
Grow ==
  /\ XferOnly /\ pc = "managed" /\ stable /\ ~grown
  /\ grown' = TRUE
  /\ moved' = (~GrowInPlace /\ \E i \in 1..Len(stk) : stk[i].kind = "n2c")
  /\ UNCHANGED <<gcs, pc, stk, ctx, insafe, pin, reg, tcb, stable, cpuok>>

(* CJThreadMcall saves into the task before cjthread0 publishes it;        *)
(* CJThreadExecute reloads it, possibly on another worker.                 *)
Preempt ==
  /\ XferOnly /\ pc = "managed" /\ pc' = "switched"
  /\ tcb' = IF SaveBeforePublish THEN reg ELSE tcb
  /\ UNCHANGED <<gcs, stk, ctx, insafe, pin, reg, stable, moved, grown, cpuok>>
Resume ==
  /\ XferOnly /\ pc = "switched" /\ gcs # "stopped" /\ pc' = "managed"
  /\ reg' = tcb /\ tcb' = Fresh
  /\ UNCHANGED <<gcs, stk, ctx, insafe, pin, stable, moved, grown, cpuok>>

SafepointPoll ==
  /\ XferOnly /\ pc = "managed" /\ gcs = "req" /\ pc' = "parked"
  /\ UNCHANGED <<gcs, stk, ctx, insafe, pin, reg, tcb, stable, moved, grown, cpuok>>

(****************************** stop the world *****************************)
GcRequest ==
  /\ mode \in {"xfer", "diag"} /\ gcs = "idle" /\ gcs' = "req"
  /\ UNCHANGED <<mode, xferVars, vmemVars, futexVars, diagVars, dumpVars>>
(* In "diag" every step but a write into a full pipe is bounded.           *)
GcStop ==
  /\ gcs = "req" /\ gcs' = "stopped"
  /\ mode = "xfer" => insafe \/ pc \in {"parked", "switched", "halt"}
  /\ mode = "diag" => cpc # "write" \/ WriteInSaferegion
  /\ UNCHANGED <<mode, xferVars, vmemVars, futexVars, diagVars, dumpVars>>
GcResume ==
  /\ gcs = "stopped" /\ gcs' = "idle"
  /\ pc' = IF pc = "parked" THEN "managed" ELSE pc
  /\ UNCHANGED <<mode, stk, ctx, insafe, pin, reg, tcb, stable, moved, grown, cpuok,
                 vmemVars, futexVars, diagVars, dumpVars>>

(********************************** vmem ***********************************)
VmemOnly == mode = "vmem" /\ UNCHANGED <<mode, gcs, xferVars, futexVars, diagVars, dumpVars>>

BufLoad(i) ==
  /\ VmemOnly /\ vpc[i] = "load"
  /\ buf' = [buf EXCEPT ![i] = slot]
  /\ vpc' = [vpc EXCEPT ![i] = IF slot # 0 THEN "use" ELSE "commit"]
  /\ UNCHANGED <<slot, map, uaf, arena, apc>>
BufCommit(i) ==
  /\ VmemOnly /\ vpc[i] = "commit"
  /\ map' = [map EXCEPT ![i] = "rw"]
  /\ vpc' = [vpc EXCEPT ![i] = "cas"]
  /\ UNCHANGED <<slot, buf, uaf, arena, apc>>
BufPublish(i) ==
  /\ VmemOnly /\ vpc[i] = "cas"
  /\ slot' = IF slot = 0 THEN i ELSE slot
  /\ buf' = [buf EXCEPT ![i] = IF slot = 0 THEN i ELSE slot]
  /\ vpc' = [vpc EXCEPT ![i] = IF slot = 0 THEN "use" ELSE "lose"]
  /\ UNCHANGED <<map, uaf, arena, apc>>
BufLose(i) ==
  /\ VmemOnly /\ vpc[i] = "lose"
  /\ map' = [map EXCEPT ![IF LoserFreesOwn THEN i ELSE slot] = "gone"]
  /\ vpc' = [vpc EXCEPT ![i] = "use"]
  /\ UNCHANGED <<slot, buf, uaf, arena, apc>>
BufUse(i) ==
  /\ VmemOnly /\ vpc[i] = "use"
  /\ uaf' = (uaf \/ map[buf[i]] # "rw")
  /\ vpc' = [vpc EXCEPT ![i] = "done"]
  /\ UNCHANGED <<slot, map, buf, arena, apc>>

ArenaReserve ==
  /\ VmemOnly /\ apc = "reserve" /\ apc' = "commit" /\ arena' = "reserved"
  /\ UNCHANGED <<slot, map, vpc, buf, uaf>>
ArenaCommit ==
  /\ VmemOnly /\ apc = "commit"
  /\ \E ok \in BOOLEAN :
       /\ arena' = IF ok THEN "rw" ELSE "reserved"
       /\ apc' = IF ok \/ ~CommitChecked THEN "touch" ELSE "release"
  /\ UNCHANGED <<slot, map, vpc, buf, uaf>>
ArenaTouch ==
  /\ VmemOnly /\ apc = "touch" /\ apc' = "release"
  /\ uaf' = (uaf \/ arena # "rw")
  /\ UNCHANGED <<slot, map, vpc, buf, arena>>
ArenaRelease ==
  /\ VmemOnly /\ apc = "release" /\ apc' = "end" /\ arena' = "gone"
  /\ UNCHANGED <<slot, map, vpc, buf, uaf>>

(********************************** futex **********************************)
FutexOnly == mode = "futex" /\ UNCHANGED <<mode, gcs, xferVars, vmemVars, diagVars, dumpVars>>

WaitLoad ==
  /\ FutexOnly /\ wpc = "load"
  /\ wpc' = IF word = 1 THEN "got" ELSE "wait"
  /\ word' = 0
  /\ UNCHANGED <<kpc, posts, thief, phantom>>
WaitSyscall ==
  /\ FutexOnly /\ wpc = "wait"
  /\ wpc' = IF KernelValueCheck /\ word # 0 THEN "back" ELSE "asleep"
  /\ UNCHANGED <<word, kpc, posts, thief, phantom>>
WaitInterrupted ==     \* EINTR: osAddrWait32 returns 0 without a wake
  /\ FutexOnly /\ wpc = "asleep" /\ wpc' = "back"
  /\ UNCHANGED <<word, kpc, posts, thief, phantom>>
WaitReturn ==
  /\ FutexOnly /\ wpc = "back"
  /\ wpc' = IF WaiterRechecks THEN "load" ELSE "got"
  /\ phantom' = ~WaiterRechecks
  /\ UNCHANGED <<word, kpc, posts, thief>>
WakePost ==
  /\ FutexOnly /\ kpc = "post" /\ posts < 2
  /\ word' = 1 /\ posts' = posts + 1 /\ kpc' = "wake"
  /\ UNCHANGED <<wpc, thief, phantom>>
WakeSyscall ==
  /\ FutexOnly /\ kpc = "wake" /\ kpc' = "post"
  /\ wpc' = IF wpc = "asleep" THEN "back" ELSE wpc
  /\ UNCHANGED <<word, posts, thief, phantom>>
Steal ==
  /\ FutexOnly /\ word = 1 /\ ~thief /\ word' = 0 /\ thief' = TRUE
  /\ UNCHANGED <<wpc, kpc, posts, phantom>>

(********************************** diag ***********************************)
DiagOnly == mode = "diag" /\ gcs # "stopped"
            /\ UNCHANGED <<mode, gcs, xferVars, vmemVars, futexVars, dumpVars>>
Capped == IF cnt > 2 THEN 2 ELSE cnt

ProfStart ==
  /\ DiagOnly /\ cpc = "off" /\ sess < 2
  /\ prof' = 1 /\ sess' = sess + 1 /\ cpc' = "reset"
  /\ UNCHANGED <<cnt, tag, rpc, ridx, rsess, n, torn>>
ProfReset ==
  /\ DiagOnly /\ cpc = "reset" /\ cnt' = 0 /\ cpc' = "on"
  /\ UNCHANGED <<prof, tag, sess, rpc, ridx, rsess, n, torn>>
ProfStop ==
  /\ DiagOnly /\ cpc = "on" /\ prof' = 0 /\ cpc' = "count"
  /\ UNCHANGED <<cnt, tag, sess, rpc, ridx, rsess, n, torn>>
ProfCount ==
  /\ DiagOnly /\ cpc = "count" /\ n' = Capped /\ cpc' = "write"
  /\ UNCHANGED <<prof, cnt, tag, sess, rpc, ridx, rsess, torn>>
ProfWrite ==
  /\ DiagOnly /\ cpc = "write" /\ cpc' = "off"
  /\ torn' = (torn \/ (~SkipUncommitted /\ \E i \in 1..n : tag[i] # sess))
  /\ UNCHANGED <<prof, cnt, tag, sess, rpc, ridx, rsess, n>>

SampleCheck ==
  /\ DiagOnly /\ rpc = "idle" /\ prof = 1 /\ rpc' = "reserve"
  /\ UNCHANGED <<prof, cnt, tag, sess, ridx, rsess, cpc, n, torn>>
SampleReserve ==
  /\ DiagOnly /\ rpc = "reserve"
  /\ cnt' = IF cnt < 3 THEN cnt + 1 ELSE cnt
  /\ IF cnt < 2 THEN rpc' = "pc" /\ ridx' = cnt + 1 /\ rsess' = sess
                ELSE rpc' = "idle" /\ ridx' = 0 /\ rsess' = 0
  /\ UNCHANGED <<prof, tag, sess, cpc, n, torn>>
SampleWritePc ==
  /\ DiagOnly /\ rpc = "pc" /\ rpc' = "tid"
  /\ tag' = [tag EXCEPT ![ridx] = 0]
  /\ UNCHANGED <<prof, cnt, sess, ridx, rsess, cpc, n, torn>>
SampleWriteTid ==
  /\ DiagOnly /\ rpc = "tid" /\ rpc' = "idle"
  /\ tag' = [tag EXCEPT ![ridx] = rsess]
  /\ ridx' = 0 /\ rsess' = 0
  /\ UNCHANGED <<prof, cnt, sess, cpc, n, torn>>

(********************************** dump ***********************************)
DumpOnly == mode = "dump" /\ UNCHANGED <<mode, gcs, xferVars, vmemVars, futexVars, diagVars>>
HeaderOf(i) == IF HeaderPrivate THEN i ELSE 1
HeaderFill(i) ==
  /\ DumpOnly /\ hpc[i] = "fill"
  /\ hbuf' = [hbuf EXCEPT ![HeaderOf(i)] = i]
  /\ hpc' = [hpc EXCEPT ![i] = "emit"]
  /\ UNCHANGED <<hbad>>
HeaderEmit(i) ==
  /\ DumpOnly /\ hpc[i] = "emit"
  /\ hbad' = (hbad \/ hbuf[HeaderOf(i)] # i)
  /\ hpc' = [hpc EXCEPT ![i] = "done"]
  /\ UNCHANGED <<hbuf>>

Next ==
  \/ CpuGate \/ C2nCall \/ C2nEnter1 \/ C2nEnter2 \/ C2nLeave1 \/ C2nLeave2
  \/ N2cCall \/ N2cEnter1 \/ N2cEnter2 \/ N2cEnter3
  \/ N2cLeave1 \/ N2cLeave2 \/ N2cLeave3
  \/ Grow \/ Preempt \/ Resume \/ SafepointPoll
  \/ GcRequest \/ GcStop \/ GcResume
  \/ ArenaReserve \/ ArenaCommit \/ ArenaTouch \/ ArenaRelease
  \/ WaitLoad \/ WaitSyscall \/ WaitInterrupted \/ WaitReturn
  \/ WakePost \/ WakeSyscall \/ Steal
  \/ ProfStart \/ ProfReset \/ ProfStop \/ ProfCount \/ ProfWrite
  \/ SampleCheck \/ SampleReserve \/ SampleWritePc \/ SampleWriteTid
  \/ \E i \in Two :
       \/ BufLoad(i) \/ BufCommit(i) \/ BufPublish(i) \/ BufLose(i) \/ BufUse(i)
       \/ HeaderFill(i) \/ HeaderEmit(i)

Spec == Init /\ [][Next]_vars

(******************************** invariants *******************************)
(* A stack walker may read the context whenever the thread is in a         *)
(* saferegion; it must then name the innermost C2N frame.  Managed code    *)
(* runs with an empty context, every completed N2C entry still holds the   *)
(* context of the C2N frame under it, and callee-saved registers survive.  *)
NoCorruptedSavedContext ==
  /\ insafe => ctx = C2nTop
  /\ pc \in {"managed", "parked", "switched"} => ctx = 0
  /\ pc \in {"managed", "parked", "native"} => reg = Len(stk)
  /\ \A i \in 1..Len(stk) :
       (stk[i].kind = "n2c" /\ ~(i = 1 /\ pc \in {"n2cEnter1", "n2cEnter2"}))
         => stk[i].saved = Number(i) - 1
  /\ pc \notin {"gate", "halt"} => cpuok

(* No stack moves under a native frame, and the pin count is the number of *)
(* live N2C entries that took a pin.                                       *)
StackPinPreservedAcrossN2C ==
  /\ ~moved
  /\ pin = Cardinality({i \in 1..Len(stk) : stk[i].pinned})
  /\ pc = "managed" =>
       \A i \in 1..Len(stk) : stk[i].kind = "n2c" => (stable \/ stk[i].pinned)

VmemNoUseAfterRelease == ~uaf
VmemLoserDoesNotLeak ==
  (\A i \in Two : vpc[i] = "done") => Cardinality({i \in Two : map[i] = "rw"}) = 1

(* A sleeper whose word is already set still has a wake coming.  ABA (the  *)
(* thief) is harmless because the word is the predicate itself.            *)
FutexNoLostWake == (wpc = "asleep" /\ word = 1) => kpc = "wake"
FutexReturnIsOnlyAHint == ~phantom

(* A requested stop never waits for a diagnostic write.                    *)
DiagNeverBlocksSafepoint == ~(gcs = "req" /\ cpc = "write" /\ ~WriteInSaferegion)
DiagNoTornSample == ~torn
DiagHeaderNotTorn == ~hbad
=============================================================================
