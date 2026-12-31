------------------------- MODULE SpecRtSchmonIoUring -------------------------
(* Three independent components, chosen by the initial value of comp, so state counts add.
   schmon : sched_live.cj wakeSchmon/signalSchmon/schmonDelay/schedTrampSchmonEntry
   width  : width_ctl.cj widthCtlStep (telemetry abstracted to booleans, floor = ceil(pEff/2))
   uring  : iouring_worker.cj startStream/streamCompletion/retireStreams (one stream slot)
   Assumptions: sequentially consistent interleaving (the fences are justified in the SMT suite);
   environment events are finite and unfair; schmon, workers, the clock and kernel completion are
   weakly fair. The idle netpoll poller (pollIdle, 100 ms bound) is NOT modelled.
   mv = (sleepWord # curW), i.e. the word moved since schmon sampled it; u32 wrap needs 2^32
   signals within one iteration and is ignored. retry is cleared by the rescue pass. uid is the unbounded identity of an op; its wire
   generation is uid % GenMod. Bug selects a negative control. *)
EXTENDS Naturals, Sequences, FiniteSets
CONSTANTS Bug, Comps, NW, Jobs, Timers, Fails, Cap, Sustain, CD, MaxUid, GenMod
VARIABLES comp, s, w, u
vars == <<comp, s, w, u>>
Min(a,b) == IF a < b THEN a ELSE b
Max(a,b) == IF a > b THEN a ELSE b

(* ------------------------------- schmon ------------------------------- *)
S0 == [pc|->"sample", mv|->FALSE, mw|->0, sl|->"short", run|->0, tm|->"none",
       retry|->FALSE, ex|->FALSE, xs|->FALSE, wk|->[i \in 1..NW |-> "idle"], pr|->"idle",
       jobs|->Jobs, tms|->Timers, fails|->Fails, q|->0]
Free(x) == \A i \in 1..NW : x.wk[i] \in {"idle","probe"}
IdleW(x) == {i \in 1..NW : x.wk[i] = "idle"}
MinW(x) == CHOOSE i \in IdleW(x) : \A j \in IdleW(x) : i <= j
Signal(x) == [x EXCEPT !.mv = TRUE, !.pc = IF @ = "blocked" THEN "post" ELSE @]
Short(x) == [x EXCEPT !.mw = 0, !.sl = "short", !.pc = "pre"]
TrulyIdle(x) == Free(x) /\ x.run = 0 /\ ~x.retry /\ x.tm = "none" /\ x.pr = "idle"
AfterChecks(x) == IF Bug = "late_arm" THEN [x EXCEPT !.pc = "armlate"] ELSE [x EXCEPT !.pc = "pre"]

Schmon ==
  \/ s.pc = "sample" /\ s' = [s EXCEPT !.mv = FALSE, !.pc = "st",
                               !.q = IF TrulyIdle(s) THEN Min(s.q+1, 3) ELSE 0]
  \/ s.pc = "st" /\ s' = [s EXCEPT !.pc = IF s.ex THEN "done" ELSE "chk"]
  \/ s.pc = "chk" /\ s' = IF ~Free(s) THEN Short(s)
                          ELSE [s EXCEPT !.pc = IF Bug = "late_arm" THEN "rexit" ELSE "arm"]
  \/ s.pc = "arm" /\ s' = [s EXCEPT !.mw = 1, !.pc = "rexit"]
  \/ s.pc = "rexit" /\ s' = IF s.ex THEN Short(s) ELSE [s EXCEPT !.pc = "rretry"]
  \/ s.pc = "rretry" /\ s' = IF s.retry THEN Short(s) ELSE [s EXCEPT !.pc = "rfree"]
  \/ s.pc = "rfree" /\ s' = IF ~Free(s) THEN Short(s) ELSE [s EXCEPT !.pc = "rrunq"]
  \/ s.pc = "rrunq" /\ s' = IF s.run > 0 THEN Short(s) ELSE [s EXCEPT !.pc = "rtimer"]
  \/ s.pc = "rtimer" /\ s' = IF s.tm = "due" \/ (Bug = "no_disarm" /\ s.tm = "none") THEN Short(s)
                             ELSE AfterChecks([s EXCEPT !.sl = IF s.tm = "future" THEN "timed" ELSE "inf"])
  \/ s.pc = "armlate" /\ s' = [s EXCEPT !.mw = 1, !.pc = "pre"]
  \/ s.pc = "pre" /\ s' = IF s.ex THEN [s EXCEPT !.mw = 0, !.pc = "done"]
                          ELSE [s EXCEPT !.pc = "futex", !.mv = IF Bug = "late_sample" THEN FALSE ELSE @]
  \/ s.pc = "futex" /\ s' = [s EXCEPT !.pc = IF s.mv THEN "post" ELSE "blocked"]
  \/ s.pc = "blocked" /\ (s.sl = "short" \/ (s.sl = "timed" /\ s.tm = "due"))
       /\ s' = [s EXCEPT !.pc = "post"]
  \/ s.pc = "post" /\ s' = [s EXCEPT !.mw = 0, !.pc = "st2"]
  \/ s.pc = "st2" /\ s' = [s EXCEPT !.pc = IF s.ex THEN "done" ELSE "rtm"]
  \/ s.pc = "rtm" /\ s' = IF s.tm = "due" THEN [s EXCEPT !.tm = "none", !.run = @+1, !.pc = "resc"]
                          ELSE [s EXCEPT !.pc = "resc"]
  \/ s.pc = "resc" /\ s' = IF (s.run > 0 \/ s.retry) /\ ~s.ex /\ IdleW(s) # {}
                           THEN [s EXCEPT !.wk[MinW(s)] = "run", !.retry = FALSE, !.pc = "sample"]
                           ELSE [s EXCEPT !.retry = FALSE, !.pc = "sample"]
  \/ s.pc = "resc" /\ s.run > 0 /\ s.fails > 0 /\ ~s.ex /\ IdleW(s) # {}
       /\ s' = [s EXCEPT !.retry = TRUE, !.fails = @-1, !.pc = "sample"]

Worker(i) ==
  LET pc == s.wk[i]  z == [s EXCEPT !.q = 0] IN
  \/ pc = "run" /\ s' = IF s.run > 0 THEN [z EXCEPT !.run = @-1] ELSE [z EXCEPT !.wk[i] = "commit"]
  \/ pc = "commit" /\ s' = [z EXCEPT !.wk[i] = "probe"]
  \/ pc = "probe" /\ s' = [z EXCEPT !.wk[i] = IF s.run > 0 /\ ~s.ex THEN "wk" ELSE "idle"]
  \/ pc = "wk" /\ s' = IF s.mw = 1 THEN [z EXCEPT !.mw = 0, !.wk[i] = "sig"] ELSE [z EXCEPT !.wk[i] = "run"]
  \/ pc = "sig" /\ s' = Signal([z EXCEPT !.wk[i] = "run"])

ProdStart ==
  /\ s.pr = "idle" /\ ~s.ex
  /\ \/ s.jobs > 0 /\ s' = [s EXCEPT !.q = 0, !.jobs = @-1, !.run = @+1, !.pr = "elect"]
     \/ s.tms > 0 /\ s.tm = "none" /\ s' = [s EXCEPT !.q = 0, !.tms = @-1, !.tm = "future", !.pr = "wk"]
ProdCont ==
  LET z == [s EXCEPT !.q = 0] IN
  \/ s.pr = "elect" /\ s' = IF IdleW(s) # {} /\ ~s.ex
                            THEN [z EXCEPT !.wk[MinW(s)] = "run", !.pr = "wk"] ELSE [z EXCEPT !.pr = "idle"]
  \/ s.pr = "elect" /\ s.fails > 0 /\ IdleW(s) # {} /\ ~s.ex
       /\ s' = [z EXCEPT !.retry = TRUE, !.fails = @-1, !.pr = "sig"]
  \/ s.pr = "wk" /\ s' = IF s.mw = 1 THEN [z EXCEPT !.mw = 0, !.pr = "sig"] ELSE [z EXCEPT !.pr = "idle"]
  \/ s.pr = "sig" /\ s' = Signal([z EXCEPT !.pr = "idle"])
Tick == s.tm = "future" /\ s' = [s EXCEPT !.q = 0, !.tm = "due"]
Exit1 == ~s.ex /\ s' = [s EXCEPT !.q = 0, !.ex = TRUE]
Exit2 == s.ex /\ ~s.xs /\ s' = Signal([s EXCEPT !.q = 0, !.xs = TRUE])

Dormant(x) == x.pc = "blocked" /\ x.sl = "inf"
NoLostWakeup ==
  (Dormant(s) /\ s.pr = "idle" /\ \A i \in 1..NW : s.wk[i] \notin {"wk","sig"}) =>
    (* after closeAdmission queued work is abandoned; only the exit signal still matters *)
    /\ ~s.xs
    /\ s.ex \/ (/\ ~s.retry /\ s.tm = "none" /\ Free(s)
               /\ (s.run = 0 \/ \E i \in 1..NW : s.wk[i] = "probe"))
QuiescentBound == s.q <= 2

(* -------------------------------- width ------------------------------- *)
W0(p) == [t|->p, p|->p, c|->0, r|->0, sc|->0, sp|->0, ph|->"C", since|->CD, ok|->TRUE]
Reject(x) == LET cd == IF Bug = "no_cooldown" THEN 0 ELSE CD * (2 ^ Min(x.r, 4)) IN
             [x EXCEPT !.c = cd, !.r = Min(@+1, 4), !.ph = IF cd > 0 THEN "D" ELSE "C"]
Dec(x) == IF x.c > 0 THEN [x EXCEPT !.c = @-1, !.ph = IF x.c = 1 THEN "C" ELSE @] ELSE x
WCore(x0, p, cfs, psi, mem, gain, busy) ==
  LET old == x0.p
      x == [x0 EXCEPT !.p = p]
      cont == cfs \/ psi
      chg == p # old
      down1 == IF x.t > 1 THEN x.t - 1 ELSE x.t
      sc2 == IF cfs THEN Min(x.sc+1, Sustain) ELSE 0
      sp2 == IF psi THEN Min(x.sp+1, Sustain) ELSE 0
      half == Max((x.t+1) \div 2, 1)
      nxt == Max(Max((3*x.t) \div 4, (p+1) \div 2), half)
      cl == [x EXCEPT !.sc = 0, !.sp = 0]
      cd == IF Bug = "no_cooldown" THEN 0 ELSE CD
  IN IF Bug # "no_clamp" /\ chg /\ x.ph # "P" /\ x.t > p
       THEN LET y == [x EXCEPT !.t = p, !.sc = 0, !.sp = 0] IN
            IF ~cont /\ y.c > 0 THEN Dec(y) ELSE IF y.c = 0 THEN [y EXCEPT !.ph = "C"] ELSE y
     ELSE IF chg /\ x.ph # "P" /\ x.t = old /\ x.t < p /\ ~cont /\ ~mem /\ x.c = 0 /\ x.sc = 0 /\ x.sp = 0
       THEN [x EXCEPT !.t = p]
     ELSE IF cont THEN
       IF x.ph = "P" THEN [Reject([x EXCEPT !.t = Min(down1, p)])
                            EXCEPT !.sc = IF cfs THEN Min(x.sc+1, Sustain) ELSE x.sc,
                                   !.sp = IF psi THEN Min(x.sp+1, Sustain) ELSE x.sp]
       ELSE IF ~((cfs /\ sc2 >= Sustain) \/ (psi /\ sp2 >= Sustain)) \/ nxt >= x.t
         THEN [x EXCEPT !.sc = sc2, !.sp = sp2]
       ELSE [x EXCEPT !.t = nxt, !.c = cd, !.ph = IF cd > 0 THEN "D" ELSE "C", !.r = 0, !.sc = 0, !.sp = 0]
     ELSE IF cl.ph = "P" THEN
       IF ~gain \/ mem THEN Reject([cl EXCEPT !.t = Min(down1, p)])
       ELSE [cl EXCEPT !.ph = "C", !.r = 0, !.t = Min(@, p)]
     ELSE IF cl.c > 0 THEN Dec(cl)
     ELSE IF cl.t < p THEN
       IF ~busy THEN (IF mem THEN cl ELSE [cl EXCEPT !.t = p, !.r = 0])
       ELSE IF mem THEN cl ELSE [cl EXCEPT !.t = @+1, !.ph = "P"]
     ELSE cl
WStep(x, p, cfs, psi, mem, gain, busy) ==
  LET y == WCore(x, p, cfs, psi, mem, gain, busy)
      (* An entitlement clamp (lines 378 and 472) is not a contention drop: tracking a quota that
         itself moves every epoch is required, so NoThrash speaks of controller drops only. *)
      clamp == p # x.p /\ x.t > p /\ (x.ph # "P" \/ (~cfs /\ ~psi /\ gain /\ ~mem))
      drop == y.t < x.t /\ ~clamp
  IN [y EXCEPT !.ok = x.ok /\ ~(y.t > x.t /\ x.since < CD),
               !.since = IF drop THEN 0 ELSE Min(x.since+1, CD)]
Width == \E p \in 1..Cap, cfs, psi, mem, gain, busy \in BOOLEAN :
           w' = WStep(w, p, cfs, psi, mem, gain, busy)
WidthBounds == 1 <= w.t /\ w.t <= w.p /\ w.p <= Cap
NoThrash == w.ok

(* -------------------------------- uring ------------------------------- *)
U0 == [live|->FALSE, clo|->FALSE, arm|->FALSE, can|->FALSE, infl|->0, fd|->FALSE, uid|->0,
       kops|->{}, kcan|->{}, kdy|->{}, cq|-><<>>, ex|->FALSE, bad|->FALSE]
G(n) == n % GenMod
ArmOp(x) == [x EXCEPT !.uid = @+1, !.arm = TRUE, !.infl = @+1, !.kops = @ \cup {x.uid+1}]
UStart == ~u.live /\ ~u.ex /\ u.uid + 2 <= MaxUid
          /\ u' = ArmOp([u EXCEPT !.live = TRUE, !.fd = TRUE, !.clo = FALSE, !.can = FALSE, !.infl = 0])
UClose == u.live /\ ~u.clo /\ u' = [u EXCEPT !.clo = TRUE]
UExit == ~u.ex /\ u' = [u EXCEPT !.ex = TRUE, !.clo = u.live]
KPoll == Len(u.cq) < 2 /\ \E k \in u.kops : u' = [u EXCEPT !.cq = Append(@, <<"op", k, TRUE>>)]
KFinal == Len(u.cq) < 3 /\ \E k \in u.kops :
            u' = [u EXCEPT !.cq = Append(@, <<"op", k, FALSE>>), !.kops = @ \ {k}]
KCancel == Len(u.cq) <= 2 /\ \E c \in u.kcan :
  LET m == {k \in u.kops : G(k) = G(c)}
      x == [u EXCEPT !.kcan = @ \ {c}]
      cc == <<"cancel", c, FALSE>>
  IN IF m = {} THEN u' = [x EXCEPT !.cq = Append(@, cc)]
     ELSE \E k \in m :
       LET f == <<"op", k, FALSE>>  y == [x EXCEPT !.kops = @ \ {k}] IN
       \/ u' = [y EXCEPT !.cq = @ \o <<cc, f>>]
       \/ u' = [y EXCEPT !.cq = @ \o <<f, cc>>]
       \/ u' = [y EXCEPT !.cq = Append(@, cc), !.kdy = @ \cup {k}]
KDie == Len(u.cq) < 4 /\ \E k \in u.kdy :
          u' = [u EXCEPT !.cq = Append(@, <<"op", k, FALSE>>), !.kdy = @ \ {k}]
Consume ==
  /\ u.cq # <<>>
  /\ LET e == Head(u.cq)
         x == [u EXCEPT !.cq = Tail(@)]
         acc == u.live /\ G(e[2]) = G(u.uid)
         y == [x EXCEPT !.bad = @ \/ e[2] # u.uid]
     IN u' = IF ~acc THEN x
             ELSE IF e[1] = "cancel" THEN
               (IF Bug = "cancel_is_drain" THEN [y EXCEPT !.can = FALSE, !.arm = FALSE, !.infl = 0]
                ELSE [y EXCEPT !.can = FALSE, !.infl = IF @ > 0 /\ Bug # "infl_leak" THEN @-1 ELSE @])
             ELSE IF e[3] THEN y
             ELSE LET z == [y EXCEPT !.arm = FALSE, !.infl = IF @ > 0 THEN @-1 ELSE 0] IN
                  IF ~u.clo /\ u.uid + 2 <= MaxUid THEN ArmOp(z) ELSE z
SubmitCancel == Bug # "no_cancel" /\ u.live /\ u.clo /\ u.arm /\ ~u.can
                /\ u' = [u EXCEPT !.can = TRUE, !.infl = @+1, !.kcan = @ \cup {u.uid}]
Recycle == /\ u.live /\ u.clo
           /\ IF Bug = "no_gate" THEN u.can \/ ~u.arm ELSE u.infl = 0 /\ ~u.arm /\ ~u.can
           /\ u' = [u EXCEPT !.live = FALSE, !.fd = FALSE, !.clo = FALSE, !.arm = FALSE,
                             !.can = FALSE, !.infl = 0, !.uid = @+1]
NoAba == ~u.bad
DrainGate == ~u.live => u.kops = {} /\ u.kcan = {} /\ u.kdy = {} /\ u.cq = <<>>
FdHeld == (u.kops # {} \/ u.kdy # {}) => u.fd
InflightExact == u.infl = (IF u.arm THEN 1 ELSE 0) + (IF u.can THEN 1 ELSE 0)

(* -------------------------------- spec -------------------------------- *)
OnS(A) == comp = "schmon" /\ A /\ UNCHANGED <<comp, w, u>>
OnW(A) == comp = "width" /\ A /\ UNCHANGED <<comp, s, u>>
OnU(A) == comp = "uring" /\ A /\ UNCHANGED <<comp, s, w>>
Init == /\ comp \in Comps /\ s = S0 /\ u = U0
        /\ IF comp = "width" THEN \E p \in 1..Cap : w = W0(p) ELSE w = W0(1)
Next == \/ OnS(Schmon) \/ (\E i \in 1..NW : OnS(Worker(i)))
        \/ OnS(ProdStart) \/ OnS(ProdCont) \/ OnS(Tick) \/ OnS(Exit1) \/ OnS(Exit2)
        \/ OnW(Width)
        \/ OnU(UStart) \/ OnU(UClose) \/ OnU(UExit) \/ OnU(KPoll) \/ OnU(KFinal)
        \/ OnU(KCancel) \/ OnU(KDie) \/ OnU(Consume) \/ OnU(SubmitCancel) \/ OnU(Recycle)
Fair == /\ WF_vars(OnS(Schmon)) /\ (\A i \in 1..NW : WF_vars(OnS(Worker(i))))
        /\ WF_vars(OnS(ProdCont)) /\ WF_vars(OnS(Tick)) /\ WF_vars(OnS(Exit2))
        /\ WF_vars(OnU(KCancel)) /\ WF_vars(OnU(KDie)) /\ WF_vars(OnU(Consume))
        /\ WF_vars(OnU(SubmitCancel)) /\ WF_vars(OnU(Recycle))
Spec == Init /\ [][Next]_vars /\ Fair

WorkServed == (comp = "schmon" /\ s.run > 0) ~> (s.run = 0 \/ s.ex)
TimerServed == (comp = "schmon" /\ s.tm # "none") ~> (s.tm = "none" \/ s.ex)
SchmonExits == (comp = "schmon" /\ s.ex) ~> (s.pc = "done")
EventuallyQuiescent == (comp = "schmon") ~> [](s.pc = "done" \/ Dormant(s))
CloseDrains == (comp = "uring" /\ u.clo) ~> ~u.live
ShutdownDrains == (comp = "uring" /\ u.ex) ~> [](~u.live)
=============================================================================
