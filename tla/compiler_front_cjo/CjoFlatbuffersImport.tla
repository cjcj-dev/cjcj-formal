------------------------ MODULE CjoFlatbuffersImport ------------------------
(* CJO import resolution and FlatBuffers verification, cjcj HEAD 042dc4a365.

   mode = "import": every import graph over NumPkgs packages.
     Walk      GetAllDependencyPackageNames / AddPackageDeclMap: worklist and
               visited set (packageNames, visitedPkgs)
     Close     transitive closure, standing in for TarjanForSCC
     Decide    ResolveDependence rejects components of size > 1; a self import
               is a size-1 component and is caught only by the
               package_import_itself_illegal check in ImportDiagnostics.cj

   mode = "flat": every buffer of NumTables table slots with two child offsets.
     Enter     VerifyTableStart + VerifyComplexity (numTables is a wrapping UInt32)
     Step      VerifyOffset: zero is an absent slot, negative is rejected, and a
               target past the end is rejected
     Publish   LoadOwnedPackageDependenciesImpl exposes data only when verified

   MaxTables is a finite cap here.  Production sets maxTables = UInt32.Max,
   i.e. MaxTables = WrapMod - 1, which can never fail; the [FIND] probe in
   bfs_compiler_front_cjo.py checks that setting against TableBudget. *)
EXTENDS Integers, Sequences, FiniteSets

CONSTANTS NumPkgs, NumTables, MaxOffset, MaxDepth,
          MaxTables,     \* VerifierOptions.maxTables
          WrapMod,       \* modulus of the numTables counter
          TableBudget,   \* work bound required of the verifier
          VisitedGuard, SccCheck, SelfCheck, BoundsCheck, VerifyFirst

VARIABLES mode, edges, work, visited, reach, k, steps, verdict,
          child, fstack, pend, tabs, count, maxRead, verified, exported

ivars == <<edges, work, visited, reach, k, steps>>
fvars == <<child, fstack, pend, tabs, count, maxRead, verified, exported>>

Pkgs == 1..NumPkgs
Slots == 1..2

InitImport ==
  /\ mode = "import"
  /\ edges \in SUBSET (Pkgs \X Pkgs)
  /\ work = <<1>>
  /\ child = <<>> /\ pend = 0

InitFlat ==
  /\ mode = "flat"
  /\ edges = {} /\ work = <<>>
  /\ child \in [1..NumTables -> [Slots -> -1..MaxOffset]]
  /\ pend = 1

Init ==
  /\ InitImport \/ InitFlat
  /\ visited = {} /\ reach = edges /\ k = 1 /\ steps = 0 /\ verdict = "none"
  /\ fstack = <<>> /\ tabs = 0 /\ count = 0 /\ maxRead = 0
  /\ verified = {} /\ exported = {}

----------------------------------------------------------------------------
StepBound == Cardinality(edges) + 1

Succs(p) == {q \in Pkgs : <<p, q>> \in edges}
(* The successors in ascending order (the source sorts edge names). *)
SuccSeq(p) == SelectSeq([i \in 1..NumPkgs |-> i], LAMBDA q : q \in Succs(p))

Walk ==
  /\ mode = "import" /\ Len(work) > 0 /\ steps <= StepBound
  /\ LET p == work[Len(work)]
         rest == SubSeq(work, 1, Len(work) - 1)
     IN /\ work' = IF VisitedGuard /\ p \in visited THEN rest ELSE rest \o SuccSeq(p)
        /\ visited' = visited \cup {p}
  /\ steps' = steps + 1
  /\ UNCHANGED <<mode, edges, reach, k, verdict>> /\ UNCHANGED fvars

Close ==
  /\ mode = "import" /\ Len(work) = 0 /\ k <= NumPkgs
  /\ reach' = reach \cup {e \in Pkgs \X Pkgs : <<e[1], k>> \in reach /\ <<k, e[2]>> \in reach}
  /\ k' = k + 1
  /\ UNCHANGED <<mode, edges, work, visited, steps, verdict>> /\ UNCHANGED fvars

BigScc == \E a, b \in Pkgs : a # b /\ <<a, b>> \in reach /\ <<b, a>> \in reach
SelfImport == \E a \in Pkgs : <<a, a>> \in edges

Decide ==
  /\ mode = "import" /\ Len(work) = 0 /\ k > NumPkgs /\ verdict = "none"
  /\ verdict' = IF (SccCheck /\ BigScc) \/ (SelfCheck /\ SelfImport) THEN "reject" ELSE "ok"
  /\ UNCHANGED mode /\ UNCHANGED ivars /\ UNCHANGED fvars

----------------------------------------------------------------------------
Reject == verdict' = "reject" /\ UNCHANGED <<fstack, pend, verified>>

Enter ==
  /\ mode = "flat" /\ verdict = "none" /\ pend > 0
  /\ IF BoundsCheck /\ pend > NumTables
     THEN Reject /\ UNCHANGED <<tabs, count, maxRead>>
     ELSE /\ maxRead' = (IF pend > maxRead THEN pend ELSE maxRead)
          /\ tabs' = (tabs + 1) % WrapMod
          /\ count' = count + 1
          /\ IF Len(fstack) + 1 > MaxDepth \/ (tabs + 1) % WrapMod > MaxTables
             THEN Reject
             ELSE /\ fstack' = Append(fstack, <<pend, 1>>)
                  /\ verified' = verified \cup {pend}
                  /\ pend' = 0 /\ UNCHANGED verdict
  /\ UNCHANGED <<mode, child, exported>> /\ UNCHANGED ivars

Step ==
  /\ mode = "flat" /\ verdict = "none" /\ pend = 0 /\ Len(fstack) > 0
  /\ LET n == Len(fstack)
         p == fstack[n][1]
         s == fstack[n][2]
     IN IF s > 2
        THEN /\ fstack' = SubSeq(fstack, 1, n - 1)
             /\ verdict' = (IF n = 1 THEN "ok" ELSE "none")
             /\ UNCHANGED <<pend, verified>>
        ELSE IF child[p][s] < 0 THEN Reject
        ELSE /\ fstack' = [fstack EXCEPT ![n] = <<p, s + 1>>]
             /\ pend' = (IF child[p][s] = 0 THEN 0 ELSE p + child[p][s])
             /\ UNCHANGED <<verdict, verified>>
  /\ UNCHANGED <<mode, child, tabs, count, maxRead, exported>> /\ UNCHANGED ivars

RawRefs == {1} \cup {p + child[p][s] : p \in 1..NumTables, s \in Slots}

Publish ==
  /\ mode = "flat" /\ verdict # "none" /\ exported = {}
  /\ (verdict = "ok" \/ ~VerifyFirst)
  /\ exported' = IF VerifyFirst THEN verified ELSE RawRefs
  /\ UNCHANGED <<mode, verdict, child, fstack, pend, tabs, count, maxRead, verified>>
  /\ UNCHANGED ivars

Next == Walk \/ Close \/ Decide \/ Enter \/ Step \/ Publish

----------------------------------------------------------------------------
TypeOK ==
  /\ mode \in {"import", "flat"}
  /\ verdict \in {"none", "ok", "reject"}
  /\ visited \subseteq Pkgs
  /\ tabs \in 0..(WrapMod - 1)
  /\ Len(fstack) <= MaxDepth

(* Independent oracle: a graph is acyclic iff it has a strict ranking. *)
Acyclic == \E r \in [Pkgs -> Pkgs] : \A e \in edges : r[e[1]] < r[e[2]]

NoInfiniteImportCycle ==
  /\ steps <= StepBound
  /\ (mode = "import" /\ verdict = "ok") => Acyclic
  /\ (mode = "import" /\ verdict = "reject") => ~Acyclic

BoundedTableVerification ==
  /\ count <= TableBudget + 1
  /\ maxRead <= NumTables
  /\ (mode = "flat" /\ verdict = "ok") => count <= TableBudget

ExportTableConsistent ==
  /\ exported \subseteq verified
  /\ exported # {} => verdict = "ok"
=============================================================================
