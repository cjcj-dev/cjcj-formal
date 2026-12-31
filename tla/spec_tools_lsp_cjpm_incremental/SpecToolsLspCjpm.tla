------------------------ MODULE SpecToolsLspCjpm ------------------------
EXTENDS Naturals, FiniteSets, Sequences
CONSTANTS MaxGen, Jobs, Fault
VARIABLE s
vars == <<s>>

\* Disjoint components avoid enumerating unrelated interleavings. One document,
\* no disk project. g is a worker ticket, v an editor version (0 = closed).
\* A unit can be shared on an identical-content edit. held is the other
\* snapshot's unit: candidate before commit, predecessor after commit.
L0 == [kind |-> "L", g |-> 0, v |-> 0, done |-> 0, pending |-> 0,
       phase |-> "idle", ticket |-> 0, view |-> 0, stop |-> FALSE,
       closeAt |-> 0, invalid |-> FALSE, current |-> 0, held |-> 0,
       live |-> {}, diag |-> 0, sent |-> FALSE, sentAt |-> 0, sentV |-> 0,
       acceptedAt |-> 0, polled |-> FALSE]
Units(x,y) == {x,y} \ {0}
Fresh == ~s.stop /\ s.ticket = s.g
Submit(v) ==
    /\ ~s.stop /\ s.g < MaxGen
    /\ s' = [s EXCEPT !.g = @+1, !.v = v,
             !.pending = IF Fault = "drop" /\ @ # 0 THEN @ ELSE s.g+1,
             !.invalid = v = 0 \/ (@ /\ Fault # "forget"),
             !.closeAt = IF v = 0 THEN s.g+1 ELSE @,
             !.diag = IF v = 0 THEN 0 ELSE @]
Take ==
    /\ s.phase = "idle" /\ s.pending > 0
    /\ \E u \in (IF s.v = 0 THEN {0}
                 ELSE IF s.current # 0 /\ ~s.invalid THEN {s.current,s.g}
                 ELSE {s.g}) :
        s' = [s EXCEPT !.phase = "macro", !.ticket = s.pending,
              !.view = s.v, !.pending = 0, !.held = u,
              !.live = @ \cup Units(u,0), !.polled = FALSE, !.sent = FALSE]
\* Cancellation is cooperative at a checkpoint, not preemption of Compile.
Poll ==
    /\ s.phase = "macro"
    /\ s' = [s EXCEPT !.phase = IF Fresh \/ Fault = "spin" THEN "check" ELSE "retire",
             !.polled = TRUE, !.acceptedAt = IF Fresh THEN s.ticket ELSE 0]
Commit ==
    /\ s.phase = "check"
    /\ IF Fresh \/ Fault = "stale"
       THEN s' = [s EXCEPT !.phase = "notify", !.done = s.ticket,
                  !.acceptedAt = IF s.stop THEN 0 ELSE s.g, !.current = s.held, !.held = s.current,
                  !.invalid = FALSE]
       ELSE s' = [s EXCEPT !.phase = "retire"]
Notify ==
    /\ s.phase = "notify"
    /\ LET emit == s.view # 0 /\ (Fresh \/ Fault = "publish")
       IN s' = [s EXCEPT !.phase = "retire", !.sent = emit,
                !.sentAt = IF emit /\ ~s.stop THEN s.g ELSE 0,
                !.sentV = IF emit THEN s.v ELSE 0,
                !.diag = IF emit THEN s.ticket ELSE @]
Retire ==
    /\ s.phase = "retire"
    /\ s' = [s EXCEPT !.phase = "idle", !.held = 0,
             !.live = IF Fault = "leak" THEN @
                      ELSE @ \ (Units(s.held,0) \ {s.current})]
Stop == ~s.stop /\ s' = [s EXCEPT !.stop = TRUE, !.pending = 0]
Join ==
    /\ s.stop /\ s.phase = "idle"
    /\ s' = [s EXCEPT !.phase = "joined", !.current = 0, !.live = {}]
LWork == Take \/ Poll \/ Commit \/ Notify \/ Retire \/ Join
LNext == Submit(s.v+1) \/ (s.v > 0 /\ Submit(0)) \/ Stop \/ LWork
LStable == s.phase = "idle" /\ s.pending = 0 /\ ~s.stop
LSound ==
    /\ s.done <= s.g /\ s.ticket <= s.g /\ s.v <= s.g
    /\ s.pending \in {0,s.g}
    /\ s.invalid = (s.closeAt > s.done)
    /\ s.phase = "check" => (s.polled /\ s.acceptedAt = s.ticket)
    /\ s.phase = "notify" => (s.done = s.ticket /\ s.acceptedAt = s.ticket)
    /\ s.sent => (s.ticket = s.sentAt /\ s.view = s.sentV /\ s.view > 0)
    /\ s.v = 0 => s.diag = 0
    /\ s.live = Units(s.current,s.held)
    /\ Cardinality(s.live) <= 2
    /\ s.phase = "joined" => (s.live = {} /\ s.stop)
LComplete ==
    /\ (~s.stop /\ s.g > s.done /\ (s.phase = "idle" \/ s.ticket # s.g))
        => s.pending = s.g
    /\ LStable => (s.done = s.g /\ IF s.v = 0 THEN s.live = {}
                                  ELSE s.diag = s.g /\ s.current # 0)

\* Equality classes w.r.t. a successful cache entry. Hashes are opaque.
\* Source incorporates name and bytes, options ordered argv, plugin live
\* digest and arguments. Dependency IDs and output roles are significant.
Fields == {"source","argv","plugin","depA","depB","primary","cjo","extra",
           "schema","missing","failed","disabled"}
Inputs == {"source","argv","plugin","depA","depB"}
Outputs == {"primary","cjo","extra"}
Key(d,fs) == [f \in fs |-> f \in d]
Hit(d) ==
    /\ d \cap {"missing","failed","disabled","schema"} = {}
    /\ Key(d,Inputs \ (IF Fault = "omit" THEN {"plugin"} ELSE {}))
         = Key({},Inputs \ (IF Fault = "omit" THEN {"plugin"} ELSE {}))
    /\ Key(d,Outputs) = Key({},Outputs)
    /\ Fault # "miss"
CacheStart(d) ==
    s = [kind |-> "C", diff |-> d, checked |-> FALSE, reuse |-> FALSE, result |-> "lookup"]
CacheInit == \E d \in SUBSET Fields : CacheStart(d)
CacheProbe == CacheStart({}) \/ CacheStart({"plugin"})
\* A miss runs the build. Project away the old diff after execution and
\* re-probe the same inputs with incremental mode enabled. A failure can
\* leave byte-identical old files on disk, so removal is required.
CacheNext ==
    \/ ~s.checked /\ s' = [s EXCEPT !.checked = TRUE, !.reuse = Hit(s.diff)]
    \/ /\ s.checked /\ ~s.reuse /\ s.result = "lookup"
       /\ \E outcome \in {"ok","failed","missing"} :
          s' = [s EXCEPT !.result = outcome, !.checked = FALSE,
                !.diff = IF outcome = "ok" \/ Fault = "retain" THEN {} ELSE {outcome}]
CSound == s.reuse => (s.diff = {} /\ s.result \in {"lookup","ok"})
CComplete == s.checked /\ (s.diff = {} \/ s.result = "ok") => s.reuse

\* Binary digest 1 or 2, sidecar 0 absent or 3 malformed. Stage then
\* atomically rename. Replacement may race either step. IDs stand for the
\* manifest payload (id, version, target, artifact) for a matching digest.
PluginInit == \E h \in 0..3 :
    s = [kind |-> "P", binary |-> 1, side |-> h, tmp |-> 0, step |-> 0,
         read |-> FALSE, digest |-> 0, id |-> 0]
PluginNext ==
    /\ ~s.read
    /\ \/ s.binary = 1 /\ s' = [s EXCEPT !.binary = 2]
       \/ s.step = 0 /\ s' = [s EXCEPT !.tmp = s.binary, !.step = 1]
       \/ s.step = 1 /\ s' = [s EXCEPT !.side = s.tmp, !.tmp = 0, !.step = 2]
       \/ s' = [s EXCEPT !.read = TRUE,
                !.digest = IF Fault = "sidecar" THEN s.side ELSE s.binary,
                !.id = IF s.side = s.binary THEN s.side ELSE 0]
PSound == s.read => (s.digest = s.binary /\ (s.id # 0 => s.id = s.binary /\ s.id = s.side))
PComplete == s.read /\ s.side = s.binary => s.id = s.side

\* Non-monitor tasks. A set abstracts unspecified ordering among ready tasks.
Tasks == 1..5
Deps(i) == CASE i = 4 -> {1,2} [] i = 5 -> {3,4} [] OTHER -> {}
Q0 == [kind |-> "Q", ready |-> {1,2,3}, running |-> {}, done |-> {}]
Ready(d,r) == {i \in Tasks \ (d \cup r) : Deps(i) \subseteq d}
QNext ==
    \/ /\ Cardinality(s.running) < Jobs \/ Fault = "cap"
       /\ \E i \in s.ready :
            s' = [s EXCEPT !.running = @ \cup {i}, !.ready = @ \ {i}]
    \/ \E i \in s.running :
         LET d == s.done \cup {i}
             wake == {j \in Tasks : i \in Deps(j) /\ Deps(j) \subseteq d}
         IN s' = [s EXCEPT !.running = @ \ {i}, !.done = d,
                  !.ready = IF Fault = "starve" THEN @ ELSE @ \cup wake]
QSound ==
    /\ Cardinality(s.running) <= Jobs
    /\ s.running \cap s.done = {}
    /\ s.ready \subseteq Ready(s.done,s.running)
    /\ \A i \in s.running \cup s.done : Deps(i) \subseteq s.done
QComplete == Ready(s.done,s.running) \subseteq s.ready /\
             (s.done # Tasks => s.running \cup s.ready # {})

\* All three-node directed graphs. Raw SCC helper includes loops. Coupling
\* counts distinct cross-package edges only, as buildMapReport does.
V == 1..3
Pairs == V \X V
MapStart(e) ==
    s = [kind |-> "M", e |-> e, via |-> 0, reach |-> e, hot |-> {}]
MapInit == \E e \in SUBSET Pairs : MapStart(e)
MapProbe == MapStart({<<1,2>>,<<2,1>>})
FanIn(i) == Cardinality({j \in V \ {i} : <<j,i>> \in s.e})
Score(i) == FanIn(i) + Cardinality({j \in V \ {i} : <<i,j>> \in s.e})
\* Package lines equal, numeric IDs in lexical order.
Better(i,j) == \/ Score(i) > Score(j)
               \/ /\ Score(i) = Score(j)
                  /\ (FanIn(i) > FanIn(j) \/ (FanIn(i) = FanIn(j) /\ i < j))
Top == {i \in V : Cardinality({j \in V : Better(j,i)}) < 2}
MapNext ==
    /\ s.via < 3
    /\ LET k == s.via + 1
           extra == {p \in Pairs : <<p[1],k>> \in s.reach /\ <<k,p[2]>> \in s.reach}
       IN s' = [s EXCEPT !.via = k,
                !.reach = IF Fault = "cycle" THEN @ ELSE @ \cup extra,
                !.hot = IF k = 3 /\ Fault # "rank" THEN Top ELSE {}]
Path(i,j) == \/ <<i,j>> \in s.e
             \/ \E a \in V : <<i,a>> \in s.e /\
                 (<<a,j>> \in s.e \/ \E b \in V : <<a,b>> \in s.e /\ <<b,j>> \in s.e)
Reported(i,j) == <<i,j>> \in s.reach /\ <<j,i>> \in s.reach
MSound == s.via = 3 =>
    /\ \A i,j \in V : Reported(i,j) => (Path(i,j) /\ Path(j,i))
    /\ \A i \in s.hot, j \in V \ s.hot : Better(i,j)
MComplete == s.via = 3 =>
    /\ \A i,j \in V : Path(i,j) /\ Path(j,i) => Reported(i,j)
    /\ Cardinality(s.hot) = 2

LInit == s = L0
QInit == s = Q0
Init == LInit \/ QInit \/ CacheInit \/ PluginInit \/ MapInit
Terminal == CASE s.kind = "L" -> s.phase = "joined" \/ LStable
              [] s.kind = "Q" -> s.done = Tasks
              [] s.kind = "C" -> s.checked /\ (s.reuse \/ s.result # "lookup")
              [] s.kind = "P" -> s.read
              [] s.kind = "M" -> s.via = 3
Step == CASE s.kind = "L" -> LNext
          [] s.kind = "Q" -> QNext
          [] s.kind = "C" -> CacheNext
          [] s.kind = "P" -> PluginNext
          [] s.kind = "M" -> MapNext
Next == Step \/ (Terminal /\ UNCHANGED vars)
Soundness == CASE s.kind = "L" -> LSound
               [] s.kind = "Q" -> QSound
               [] s.kind = "C" -> CSound
               [] s.kind = "P" -> PSound
               [] s.kind = "M" -> MSound
Completeness == CASE s.kind = "L" -> LComplete
                  [] s.kind = "Q" -> QComplete
                  [] s.kind = "C" -> CComplete
                  [] s.kind = "P" -> PComplete
                  [] s.kind = "M" -> MComplete
Monotone == IF s.kind = "L" THEN s'.done >= s.done /\ s'.g >= s.g ELSE TRUE
\* Fairness applies to worker progress, never to edits or shutdown.
Internal == IF s.kind = "L" THEN LWork ELSE Step
Spec == Init /\ [][Next]_vars /\ WF_vars(Internal)
Progress == []<>Terminal
SnapshotOrder == [][Monotone]_vars
=============================================================================
