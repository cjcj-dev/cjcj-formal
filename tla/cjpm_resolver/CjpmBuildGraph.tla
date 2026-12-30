--------------------------- MODULE CjpmBuildGraph ---------------------------
EXTENDS Naturals, Sequences, FiniteSets

\* Fixed package-level protocol. See AUDIT.md for the source/model boundary.
\* g[p] is the set required by p, after alias selection and duplicate removal.
CONSTANT Workers
ASSUME Workers \in 1..4

CaseOf(k, g, e) == [kind |-> k, deps |-> g, edit |-> e]
Chain == <<{}, {1}, {2}>>
Diamond == <<{}, {1}, {1}, {2,3}>>
Graphs == [1..3 -> SUBSET (1..3)]
LoopFree == {g \in Graphs : \A p \in 1..3 : p \notin g[p]}
Cases ==
    {CaseOf("Cold", g, {}) : g \in Graphs}
    \cup {CaseOf("Edit", g, e) : g \in LoopFree, e \in SUBSET (1..3)}
    \cup {CaseOf("Edit", Diamond, e) : e \in SUBSET (1..4)}
    \cup {CaseOf("Cold", Diamond, {}), CaseOf("Cold", <<>>, {}),
          CaseOf("Cold", <<{}, {1}>>, {}), CaseOf("Cold", <<{1}>>, {}),
          CaseOf("Missing", <<{2}>>, {}), CaseOf("Alias", <<{}, {3}>>, {1}),
          CaseOf("BinaryCycle", <<{2},{1},{}>>, {}),
          CaseOf("Binary", <<{}, {1}>>, {1}),
          CaseOf("Options", Chain, {1}), CaseOf("Artifact", Chain, {}),
          CaseOf("Archive", Chain, {1}), CaseOf("Failure", Chain, {1})}
    \cup {CaseOf(k, Chain, {}) : k \in
          {"Pinned", "Fallback", "BadVersion", "BadSource", "BadChecksum"}}

VARIABLES scenario, phase, banned, version, usesX, order, wave, todo, dirty,
          waiting, running, published, done, hits, changed, cache
vars == <<scenario, phase, banned, version, usesX, order, wave, todo, dirty,
          waiting, running, published, done, hits, changed, cache>>

K == scenario.kind
P == DOMAIN scenario.deps
\* replaceRealPkg prefers the available alternative 1 over missing name 3.
G == IF K = "Alias" /\ 1 \in P
     THEN [scenario.deps EXCEPT ![2] = {1}] ELSE scenario.deps
Binary == CASE K = "Binary" -> {1}
            [] K = "BinaryCycle" -> {1,2}
            [] OTHER -> {}
Nodes(s) == {s[i] : i \in DOMAIN s}
Remaining == P \ Nodes(order)
Zero(left) == {p \in left : G[p] \cap left = {}}
Missing == ~((UNION {G[p] : p \in P}) \subseteq P)

\* Independent positive-length reachability oracle. Two squarings cover every
\* simple path and shortest cycle on <= 4 vertices. Ignore unresolved names.
Square(r) == [p \in P |-> r[p] \cup UNION {r[q] : q \in r[p]}]
Anc == Square(Square([p \in P |-> G[p] \cap P]))
Cyclic == \E p \in P : p \in Anc[p]

\* One registry decision with two candidate versions. A v1 pin cannot
\* silently fall back. Fallback has a conflicting child constraint at v2.
Pinned == K \in {"Pinned","BadVersion","BadSource","BadChecksum"}
Allowed == IF K = "BadVersion" THEN {2} ELSE {1,2}
Candidates == (IF Pinned THEN Allowed \cap {1} ELSE Allowed) \ banned
LockMismatch == K \in {"BadSource","BadChecksum"}
Old == <<FALSE, FALSE, {}>>
Init ==
    /\ scenario \in Cases
    /\ phase = "Resolve"
    /\ banned = {}
    /\ version = 0
    /\ usesX = FALSE
    /\ order = <<>>
    /\ wave = {}
    /\ todo = <<>>
    /\ dirty = {}
    /\ waiting = {}
    /\ running = {}
    /\ published = {}
    /\ done = {}
    /\ hits = {}
    /\ changed = {}
    /\ cache = [p \in P |-> IF K = "Cold" THEN <<>> ELSE Old]

Resolve ==
    /\ phase = "Resolve"
    /\ UNCHANGED <<scenario, order, todo, dirty, waiting, running, published,
                    done, hits, changed, cache>>
    /\ IF Candidates = {} \/ LockMismatch THEN
          /\ phase' = "LockError"
          /\ UNCHANGED <<banned, version, usesX, wave>>
       ELSE IF K = "Fallback" /\ 2 \in Candidates THEN
          \* Only candidate 2 references replacement X. Its next child
          \* conflicts, so restoring the snapshot must also forget X.
          /\ UNCHANGED <<phase, wave>>
          /\ IF version = 0 THEN
                /\ version' = 2 /\ usesX' = TRUE /\ UNCHANGED banned
             ELSE
                /\ banned' = {2} /\ version' = 0 /\ usesX' = FALSE
       ELSE
          /\ version' = IF 2 \in Candidates THEN 2 ELSE 1
          /\ phase' = IF Missing THEN "Missing" ELSE "Sort"
          /\ wave' = IF Missing THEN {} ELSE Zero(P)
          /\ UNCHANGED <<banned, usesX>>

\* dependencyAnalysis sorts each complete BFS layer before the next layer.
\* An empty queue is success only when all vertices were peeled.
Peel ==
    /\ phase = "Sort"
    /\ wave # {}
    /\ LET p == CHOOSE i \in wave : \A j \in wave : i <= j
           rest == wave \ {p}
       IN /\ order' = Append(order,p)
          /\ wave' = IF rest = {} THEN Zero(Remaining \ {p}) ELSE rest
    /\ UNCHANGED <<scenario, phase, banned, version, usesX, todo, dirty, waiting,
                    running, published, done, hits, changed, cache>>

EndSort ==
    /\ phase = "Sort"
    /\ wave = {}
    /\ phase' = IF Remaining = {} THEN "Scan" ELSE "Cycle"
    /\ todo' = IF Remaining = {} THEN order ELSE <<>>
    /\ UNCHANGED <<scenario, banned, version, usesX, order, wave, dirty, waiting,
                    running, published, done, hits, changed, cache>>

\* Two-build abstraction. Keys encode changes relative to a successful warm
\* build. The last field tracks changed producer fingerprints by identity.
\* In Archive, 1 changes its archive but preserves its CJO. Static 2 consumes
\* only the CJO, while the final link at 3 also consumes the archive of 1.
Inputs(p) == IF K = "Archive" /\ p = 3 THEN Anc[p] ELSE G[p]
Visible(p, delta) ==
    IF K = "Archive" /\ p = 2 THEN {} ELSE Inputs(p) \cap delta
Key(p, delta) ==
    <<p \in scenario.edit /\ K # "Options",
      p \in scenario.edit /\ K = "Options", Visible(p, delta)>>
Valid(p) == K # "Artifact" \/ p # 1
Matches(p) == Valid(p) /\ cache[p] = Key(p, changed)
Edges == {e \in dirty \X dirty : e[2] \in Inputs(e[1])}

\* processAskedTasks propagates dirtiness in topological order. Binary
\* inputs are read here, have no compiler invocation, and are content keyed.
CheckCache ==
    /\ phase = "Scan"
    /\ UNCHANGED <<scenario, banned, version, usesX, order, wave, running, published>>
    /\ IF Len(todo) = 0 THEN
          /\ phase' = "Run"
          /\ waiting' = Edges
          /\ UNCHANGED <<todo, dirty, done, hits, changed, cache>>
       ELSE
          LET p == Head(todo)
              clean == Matches(p) /\ G[p] \cap dirty = {}
          IN /\ todo' = Tail(todo)
             /\ UNCHANGED <<phase, waiting>>
             /\ IF p \in Binary THEN
                   /\ done' = done \cup {p}
                   /\ changed' = changed \cup ({p} \cap scenario.edit)
                   /\ cache' = [cache EXCEPT ![p] = Key(p, changed)]
                   /\ UNCHANGED <<dirty, hits>>
                ELSE
                   /\ dirty' = IF clean THEN dirty ELSE dirty \cup {p}
                   /\ done' = IF clean THEN done \cup {p} ELSE done
                   /\ hits' = IF clean THEN hits \cup {p} ELSE hits
                   /\ UNCHANGED <<changed, cache>>

\* waiting stores outstanding edges, equivalent to per-task indegrees.
\* Any ready worker may run. Release is atomic under Rebuilder.stateMutex.
Ready == {p \in dirty \ (done \cup running) : ~(\E e \in waiting : e[1] = p)}
Release(p) ==
    /\ done' = done \cup {p}
    /\ waiting' = {e \in waiting : e[2] # p}

Dispatch(p) ==
    /\ phase = "Run"
    /\ p \in Ready
    /\ Cardinality(running) < Workers
    /\ UNCHANGED <<scenario, phase, banned, version, usesX, order, wave, todo,
                    dirty, published, changed, cache>>
    /\ IF Matches(p) /\ Visible(p, changed) = {} THEN
          /\ Release(p)
          /\ hits' = hits \cup {p}
          /\ UNCHANGED running
       ELSE
          /\ running' = running \cup {p}
          /\ UNCHANGED <<waiting, done, hits>>

\* Model the publication/completion distinction. Only completion releases
\* consumers under the full-package contract. Completion can beat the watcher.
Publish(p) ==
    /\ phase = "Run"
    /\ p \in running \ published
    /\ published' = published \cup {p}
    /\ UNCHANGED <<scenario, phase, banned, version, usesX, order, wave, todo, dirty,
                    waiting, running, done, hits, changed, cache>>

Complete(p) ==
    /\ phase = "Run"
    /\ p \in running
    /\ UNCHANGED <<scenario, banned, version, usesX, order, wave, todo, dirty, hits>>
    /\ IF K = "Failure" /\ p = 2 THEN
          \* Collapse fatal propagation, joins and eviction of incomplete jobs.
          /\ phase' = "Failed"
          /\ cache' = [q \in P |-> IF q \in dirty \ done THEN <<>> ELSE cache[q]]
          /\ running' = {}
          /\ published' = {}
          /\ UNCHANGED <<waiting, done, changed>>
       ELSE
          /\ Release(p)
          /\ running' = running \ {p}
          /\ published' = published \ {p}
          /\ cache' = [cache EXCEPT ![p] = Key(p, changed)]
          /\ changed' = IF K = "Cold" \/ Key(p, changed) # Old
                        THEN changed \cup {p} ELSE changed
          /\ UNCHANGED phase

Success ==
    /\ phase = "Run"
    /\ done = P
    /\ phase' = "OK"
    /\ UNCHANGED <<scenario, banned, version, usesX, order, wave, todo, dirty,
                    waiting, running, published, done, hits, changed, cache>>

Terminal == phase \in {"OK","Failed","LockError","Cycle","Missing"}
Next ==
    \/ Resolve \/ Peel \/ EndSort \/ CheckCache \/ Success
    \/ \E p \in P : Dispatch(p) \/ Publish(p) \/ Complete(p)
    \/ Terminal /\ UNCHANGED vars

Spec == Init /\ [][Next]_vars /\ WF_vars(Next)
Terminates == <>Terminal

TypeOK ==
    /\ Cardinality(P) <= 4
    /\ phase \in {"Resolve","Sort","Scan","Run","OK","Failed","LockError","Cycle","Missing"}
    /\ usesX \in BOOLEAN /\ version \in 0..2 /\ banned \subseteq {2}
    /\ Nodes(order) \subseteq P /\ Cardinality(Nodes(order)) = Len(order)
    /\ wave \subseteq Remaining /\ Nodes(todo) \subseteq P
    /\ dirty \subseteq P \ Binary /\ done \subseteq P
    /\ running \subseteq dirty \ done /\ Cardinality(running) <= Workers
    /\ published \subseteq running /\ hits \subseteq done /\ changed \subseteq done
    /\ waiting \subseteq (dirty \X dirty) /\ DOMAIN cache = P

TopologicalOrder ==
    /\ \A i \in DOMAIN order : G[order[i]] \subseteq {order[j] : j \in 1..(i-1)}
    /\ phase \in {"Scan","Run","OK","Failed"} => Remaining = {}
    /\ phase = "OK" => done = P
    /\ phase = "Missing" <=> (Missing /\ phase # "Resolve")

LockConsistent ==
    /\ usesX => phase = "Resolve" /\ K = "Fallback" /\ version = 2
    /\ phase = "LockError" <=> (phase # "Resolve" /\ (LockMismatch \/ Allowed \cap {1} = {}))
    /\ phase \notin {"Resolve","LockError"} =>
         version = (IF Pinned \/ K = "Fallback" THEN 1 ELSE 2)

NoBuildBeforeDepsReady == \A p \in running \cup done : Anc[p] \subseteq done
\* Safety rules out every escape and false positive. Terminates adds the
\* progress obligation, including on a cycle behind an acyclic prefix.
CycleAlwaysRejected ==
    /\ Cyclic => phase \in {"Resolve","Sort","Cycle"}
    /\ phase = "Cycle" => Cyclic /\ Remaining # {} /\ Zero(Remaining) = {}

\* Independent oracle for the scenarios above, not the dirty propagation rule.
Affected == {p \in P : ({p} \cup Anc[p]) \cap scenario.edit # {}}
Expected == CASE K = "Cold" -> P
              [] K = "Archive" -> {1,3}
              [] OTHER -> Affected
IncrementalCacheConsistent ==
    /\ hits \cap Expected = {}
    /\ (K = "Artifact" => 1 \notin hits)
    /\ changed = done \cap Expected
    /\ \A p \in done : cache[p] = Key(p, Expected)
    /\ phase \in {"Run","OK","Failed"} =>
        (Affected \ Binary) \subseteq dirty
    /\ phase = "Failed" => \A p \in dirty \ done : cache[p] = <<>>
=============================================================================
