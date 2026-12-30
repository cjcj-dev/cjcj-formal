--------------------------- MODULE ZgcLocalRegion ---------------------------
(* z_mcc_local.cj: per-carrier region frames, overflow counting, roots,     *)
(* finalizers, bump allocation.  Steps are record updates of the state S.   *)
EXTENDS Integers, Sequences
CONSTANTS InitCap, MaxDepth, MaxObjs, MaxFins, ChunkCap,
          Growable, TrackOverflow, CheckOwner, RootsAfterFinalizers,
          RootByOwner, ReloadFrame, DrainLoop, EndOnUnwind,      \* repairs, absent in source
          StoreToOuter, FinalizerOpens, FinalizerRegisters,      \* environment assumptions
          ExceptionUnwinds, TaskInterleaves
VARIABLES act, frames, cap, gen, ovf, chunks, roots, fins, objs, pc, ctx, bad
vars == <<act, frames, cap, gen, ovf, chunks, roots, fins, objs, pc, ctx, bad>>
S == [act |-> act, frames |-> frames, cap |-> cap, gen |-> gen, ovf |-> ovf, chunks |-> chunks,
      roots |-> roots, fins |-> fins, objs |-> objs, pc |-> pc, ctx |-> ctx, bad |-> bad]
Become(r) == /\ act' = r.act /\ frames' = r.frames /\ cap' = r.cap /\ gen' = r.gen /\ ovf' = r.ovf
             /\ chunks' = r.chunks /\ roots' = r.roots /\ fins' = r.fins /\ objs' = r.objs
             /\ pc' = r.pc /\ ctx' = r.ctx /\ bad' = r.bad
NoCtx == [fa |-> 0, gen |-> 0, i |-> 0]
Empty == [act |-> <<>>, frames |-> <<>>, cap |-> InitCap, gen |-> 0, ovf |-> 0, chunks |-> <<>>,
          roots |-> <<>>, fins |-> <<>>, objs |-> <<>>, pc |-> "run", ctx |-> NoCtx, bad |-> "none"]
Init == /\ act = <<>> /\ frames = <<>> /\ cap = InitCap /\ gen = 0 /\ ovf = 0 /\ chunks = <<>>
        /\ roots = <<>> /\ fins = <<>> /\ objs = <<>> /\ pc = "run" /\ ctx = NoCtx /\ bad = "none"
Rng(q) == {q[k] : k \in 1..Len(q)}
Last(q) == q[Len(q)]
Front(q) == SubSeq(q, 1, Len(q) - 1)
Min(a, b) == IF a < b THEN a ELSE b
Take(q, n) == SubSeq(q, 1, Min(n, Len(q)))
Top == Last(frames)

(* act: [fa, pushed]; frame: [fa, ch, top, fin, root], ch 0-based, -1 = no chunk;     *)
(* obj: [id, fa, live, ch, off, ref]; fin: [obj, st], st 1 = run or removed           *)
Close(r, fa) == LET keep(a) == a.fa # fa IN
  [r EXCEPT !.act = SelectSeq(@, keep),
            !.objs = [k \in 1..Len(@) |-> IF @[k].fa = fa THEN [@[k] EXCEPT !.live = 0] ELSE @[k]]]
Pop(r, fa) ==
  LET f == Last(r.frames)
      gone == {o.id : o \in {x \in Rng(r.objs) : x.ch > f.ch \/ (x.ch = f.ch /\ x.off >= f.top)}}
      early == \E o \in Rng(r.objs) : o.id \in gone /\ o.live = 1 /\ o.fa # fa
      keepR(x) == x \notin gone
      keepO(o) == o.id \notin gone
  IN Close([r EXCEPT !.frames = Front(@), !.bad = IF early THEN "premature" ELSE @,
              !.roots = IF RootByOwner THEN SelectSeq(@, keepR) ELSE Take(@, f.root),
              !.fins = Take(@, f.fin),
              !.chunks = IF f.ch < 0 THEN <<>> ELSE Append(SubSeq(@, 1, f.ch), f.top),
              !.objs = SelectSeq(@, keepO)], fa)
Counted == TrackOverflow /\ ovf > 0
Matches(fa) == ~CheckOwner \/ Top.fa = fa
Matched(fa) == [S EXCEPT !.pc = "fin", !.ctx = [fa |-> fa, gen |-> gen, i |-> Len(fins)],
                         !.roots = IF RootsAfterFinalizers THEN @ ELSE Take(@, Top.root)]
EndState(fa) == IF Counted THEN [Close(S, fa) EXCEPT !.ovf = @ - 1]
                ELSE IF frames = <<>> \/ ~Matches(fa) THEN Close(S, fa) ELSE Matched(fa)
Run == pc = "run"
(* zMccStartLocalRegion *)
Used == {a.fa : a \in Rng(act)} \cup {f.fa : f \in Rng(frames)}
CanStart(fa) == Run /\ fa \notin Used /\ (\A g \in 1..(fa - 1) : g \in Used) /\ Len(act) < MaxDepth
Untracked(fa) == [S EXCEPT !.act = Append(@, [fa |-> fa, pushed |-> 0])]
Pushed(fa) == [S EXCEPT !.act = Append(@, [fa |-> fa, pushed |-> 1]),
  !.frames = Append(@, [fa |-> fa, ch |-> Len(chunks) - 1, top |-> IF chunks = <<>> THEN 0 ELSE Last(chunks),
                        fin |-> Len(fins), root |-> Len(roots)])]
Full == ~Counted /\ Len(frames) >= cap
StartOverflow(fa) == CanStart(fa) /\ Counted /\ Become([Untracked(fa) EXCEPT !.ovf = @ + 1])
StartPush(fa) == CanStart(fa) /\ ~Counted /\ Len(frames) < cap /\ Become(Pushed(fa))
StartGrow(fa) == CanStart(fa) /\ Full /\ Growable /\ Become([Pushed(fa) EXCEPT !.cap = @ * 2, !.gen = @ + 1])
StartOom(fa) == CanStart(fa) /\ Full /\ Growable /\ Become([Untracked(fa) EXCEPT !.ovf = IF TrackOverflow THEN @ + 1 ELSE @])
StartDropped(fa) == CanStart(fa) /\ Full /\ ~Growable /\ Become(Untracked(fa))
(* zMccEndLocalRegion *)
Running(fa) == Run /\ act # <<>> /\ (IF TaskInterleaves THEN \E a \in Rng(act) : a.fa = fa ELSE Last(act).fa = fa)
EndOverflow(fa) == Running(fa) /\ Counted /\ Become(EndState(fa))
EndEmpty(fa) == Running(fa) /\ ~Counted /\ frames = <<>> /\ Become(EndState(fa))
EndMismatch(fa) == Running(fa) /\ ~Counted /\ frames # <<>> /\ ~Matches(fa) /\ Become(EndState(fa))
EndMatch(fa) == Running(fa) /\ ~Counted /\ frames # <<>> /\ Matches(fa) /\ Become(EndState(fa))
EndForeign == Run /\ Become(IF Counted THEN [S EXCEPT !.ovf = @ - 1]          \* an End whose ownerFA has no frame
  ELSE IF frames = <<>> \/ CheckOwner THEN S ELSE Matched(0))
InFin == pc = "fin" /\ ctx.i > Top.fin
AfterFin == pc = "fin" /\ ctx.i <= Top.fin
Ran == [S EXCEPT !.fins[ctx.i].st = 1, !.ctx.i = @ - 1]
RunFinalizer == InFin /\ Become(Ran)
FinalizerOpen == InFin /\ FinalizerOpens /\ fins[ctx.i].st = 0
  /\ Become(IF Len(frames) >= cap THEN [Ran EXCEPT !.cap = @ * 2, !.gen = @ + 1] ELSE Ran)
FinalizerRegister == InFin /\ FinalizerRegisters /\ fins[ctx.i].st = 0 /\ Len(fins) < MaxFins
  /\ Become([Ran EXCEPT !.fins = Append(@, [obj |-> fins[ctx.i].obj, st |-> 0])])
Pending == \E k \in (Top.fin + 1)..Len(fins) : fins[k].st = 0
DrainAgain == AfterFin /\ Pending /\ DrainLoop /\ Become([S EXCEPT !.ctx.i = Len(fins)])
FinishEnd == AfterFin /\ ~(Pending /\ DrainLoop)
  /\ Become(Pop([S EXCEPT !.pc = "run", !.ctx = NoCtx,
       !.bad = IF gen # ctx.gen /\ ~ReloadFrame THEN "stale" ELSE IF Pending THEN "dropped" ELSE @], ctx.fa))
(* region body *)
NewId(o) == o \notin {x.id : x \in Rng(objs)} /\ \A j \in 1..(o - 1) : j \in {x.id : x \in Rng(objs)}
Fits == chunks # <<>> /\ Last(chunks) < ChunkCap
Obj(o, fa, c, off) == [id |-> o, fa |-> fa, live |-> 1, ch |-> c, off |-> off, ref |-> 0]
AllocBump(fa) == Running(fa) /\ Fits /\ \E o \in 1..MaxObjs : NewId(o) /\ Become([S EXCEPT
  !.chunks = Append(Front(@), Last(@) + 1), !.objs = Append(@, Obj(o, fa, Len(chunks) - 1, Last(chunks)))])
AllocNewChunk(fa) == Running(fa) /\ ~Fits /\ \E o \in 1..MaxObjs : NewId(o) /\ Become([S EXCEPT
  !.chunks = Append(@, 1), !.objs = Append(@, Obj(o, fa, Len(chunks), 0))])
Body == Run /\ act # <<>>
StoreRef(o) == Body /\ \E k \in 1..Len(objs) :
  /\ objs[k].id = o /\ objs[k].live = 1 /\ objs[k].ref = 0 /\ (objs[k].fa = Last(act).fa \/ StoreToOuter)
  /\ Become([S EXCEPT !.objs[k].ref = 1, !.roots = IF o \in Rng(@) THEN @ ELSE Append(@, o)])
AddFinalizer(o) == Body /\ Len(fins) < MaxFins /\ (\A f \in Rng(fins) : f.obj # o)
  /\ (\E x \in Rng(objs) : x.id = o /\ x.live = 1 /\ x.fa = Last(act).fa)
  /\ Become([S EXCEPT !.fins = Append(@, [obj |-> o, st |-> 0])])
RemoveFinalizer(o) == Body /\ \E k \in 1..Len(fins) : fins[k] = [obj |-> o, st |-> 0] /\ Become([S EXCEPT !.fins[k].st = 1])
ExceptionUnwind == Body /\ ExceptionUnwinds /\ Len(act) > 1
  /\ Become(IF EndOnUnwind THEN EndState(Last(act).fa) ELSE Close(S, Last(act).fa))
GcScan == Run /\ roots # <<>> /\ Become(S)      \* visits exactly roots
DetachThread == Run /\ Become(Empty)

Next == \/ EndForeign \/ RunFinalizer \/ FinalizerOpen \/ FinalizerRegister \/ DrainAgain \/ FinishEnd
        \/ ExceptionUnwind \/ GcScan \/ DetachThread
        \/ \E fa \in 1..MaxDepth : \/ StartOverflow(fa) \/ StartPush(fa) \/ StartGrow(fa) \/ StartOom(fa)
             \/ StartDropped(fa) \/ EndOverflow(fa) \/ EndEmpty(fa) \/ EndMismatch(fa) \/ EndMatch(fa)
             \/ AllocBump(fa) \/ AllocNewChunk(fa)
        \/ \E o \in 1..MaxObjs : StoreRef(o) \/ AddFinalizer(o) \/ RemoveFinalizer(o)

NoOuterPop == \A a \in Rng(act) : a.pushed = 1 => \E f \in Rng(frames) : f.fa = a.fa
LiveRefsVisible == \A o \in Rng(objs) : o.live = 1 /\ o.ref = 1 => o.id \in Rng(roots)
NoPrematureRelease == bad # "premature"
RootsMapped == \A r \in Rng(roots) : \E o \in Rng(objs) : o.id = r
NoStaleFrameRead == bad # "stale"
NoDroppedFinalizer == bad # "dropped"
NoStrandedFrame == \A f \in Rng(frames) : \E a \in Rng(act) : a.fa = f.fa
=============================================================================
