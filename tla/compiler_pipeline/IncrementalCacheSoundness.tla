---------------------- MODULE IncrementalCacheSoundness ----------------------
(***************************************************************************)
(* Incremental compilation of one package, cjcj HEAD 042dc4a365.           *)
(*                                                                         *)
(* Three declarations.  Decl 2 uses 1 in its API, decl 3 uses 2 in its     *)
(* body, and CHIR optimisation inlined the body of 1 into 3:               *)
(*   ApiUses  = p.directUses.api  (PolluteAPIOfDecl, transitive)           *)
(*   BodyUses = p.directUses.body (PolluteBodyOfDecl)                      *)
(*   OptUses  = chirOptMap        (PolluteCHIROptAffectDecl)               *)
(* `cache` is the .cachedast file, `bcc` the cached bitcode the frontend   *)
(* writes, `obj` the cached .o files the backend CacheCopy batch writes.   *)
(* `args` is GlobalOptions.ToSerialized(), incl. the plugin fingerprint.   *)
(*                                                                         *)
(* CommitMode (when the digests reach .cachedast):                         *)
(*   "invalidate" drop the digests before the backend, write them after    *)
(*                its last cache copy.  This is the FIXED protocol.        *)
(*   "early"      HEAD: ExecuteFrontendByDriver writes them before         *)
(*                Job.Execute.  Violates NoStaleArtifactReuse  [FIND].     *)
(*   "late"       write after the backend without invalidating first.      *)
(*   "never"      never write them.                                        *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS MaxEdits, MaxRuns, CommitMode, ApiPropagation, OptPropagation,
          ArgsCheck, OrderGuard

VARIABLES phase, args, sig, body, cache, bcc, obj, kind, polluted, todo,
          tocopy, dirty, redundant, edits, runs

vars == <<phase, args, sig, body, cache, bcc, obj, kind, polluted, todo,
          tocopy, dirty, redundant, edits, runs>>

Decls == 1..3
Vals == 0..1
NA == 2

ApiUses == {<<1, 2>>}
BodyUses == {<<2, 3>>}
OptUses == {<<1, 3>>}
Deps == <<{}, {1}, {1, 2}>>
\* Ground truth: whose signature / body the artifact of d is built from.
SigIn == <<{1}, {1, 2}, {1, 2, 3}>>
BodyIn == <<{1}, {2}, {1, 3}>>

NoArtifact == [args |-> NA, sig |-> [e \in Decls |-> NA],
               body |-> [e \in Decls |-> NA]]
Want(d) == [args |-> args,
            sig |-> [e \in Decls |-> IF e \in SigIn[d] THEN sig[e] ELSE NA],
            body |-> [e \in Decls |-> IF e \in BodyIn[d] THEN body[e] ELSE NA]]
CurrentDigests == [valid |-> TRUE, args |-> args, sig |-> sig, body |-> body]

----------------------------------------------------------------------------
\* ASTDiff + PollutionAnalyzer.Get
SigChanged == {d \in Decls : cache.sig[d] # sig[d]}
BodyChanged == {d \in Decls : cache.body[d] # body[d]}
Users(rel, S) == {v \in Decls : \E u \in S : <<u, v>> \in rel}
ApiClose(S) == IF ApiPropagation
               THEN S \cup Users(ApiUses, S)
                      \cup Users(ApiUses, Users(ApiUses, S))
               ELSE S
Pollution == ApiClose(SigChanged) \cup BodyChanged
             \cup Users(BodyUses, ApiClose(SigChanged))
             \cup (IF OptPropagation THEN Users(OptUses, BodyChanged) ELSE {})

\* CheckCachedObjFile: existence only.
ObjFilesExist == \A d \in Decls : obj[d].args # NA

Decision == IF ~cache.valid \/ (ArgsCheck /\ cache.args # args)
            THEN "ROLLBACK"
            ELSE IF Pollution # {} THEN "INCR"
            ELSE IF ObjFilesExist THEN "NO_CHANGE" ELSE "ROLLBACK"
DecisionSet == IF Decision = "ROLLBACK" THEN Decls
               ELSE IF Decision = "INCR" THEN Pollution ELSE {}

----------------------------------------------------------------------------
Init ==
  /\ phase = "idle" /\ args = 0
  /\ sig = [d \in Decls |-> 0] /\ body = [d \in Decls |-> 0]
  /\ cache = [valid |-> FALSE, args |-> 0, sig |-> [d \in Decls |-> 0],
              body |-> [d \in Decls |-> 0]]
  /\ bcc = [d \in Decls |-> NoArtifact]
  /\ obj = [d \in Decls |-> NoArtifact]
  /\ kind = "INVALID" /\ polluted = {} /\ todo = {} /\ tocopy = {}
  /\ dirty = TRUE /\ redundant = 0 /\ edits = 0 /\ runs = 0

EditSig ==
  /\ phase \in {"idle", "linked"} /\ edits < MaxEdits
  /\ \E d \in Decls : sig' = [sig EXCEPT ![d] = 1 - @]
  /\ phase' = "idle" /\ dirty' = TRUE /\ edits' = edits + 1
  /\ UNCHANGED <<args, body, cache, bcc, obj, kind, polluted, todo, tocopy,
                 redundant, runs>>

EditBody ==
  /\ phase \in {"idle", "linked"} /\ edits < MaxEdits
  /\ \E d \in Decls : body' = [body EXCEPT ![d] = 1 - @]
  /\ phase' = "idle" /\ dirty' = TRUE /\ edits' = edits + 1
  /\ UNCHANGED <<args, sig, cache, bcc, obj, kind, polluted, todo, tocopy,
                 redundant, runs>>

EditArgs ==
  /\ phase \in {"idle", "linked"} /\ edits < MaxEdits
  /\ args' = 1 - args
  /\ phase' = "idle" /\ dirty' = TRUE /\ edits' = edits + 1
  /\ UNCHANGED <<sig, body, cache, bcc, obj, kind, polluted, todo, tocopy,
                 redundant, runs>>

\* IncrementalScopeAnalysis; NO_CHANGE links the cached objects directly.
Analyze ==
  /\ phase \in {"idle", "linked"} /\ runs < MaxRuns
  /\ kind' = Decision /\ polluted' = DecisionSet /\ todo' = DecisionSet
  /\ redundant' = IF dirty THEN redundant
                  ELSE redundant + Cardinality(DecisionSet)
  /\ phase' = IF Decision = "NO_CHANGE" THEN "linked" ELSE "compiling"
  /\ dirty' = IF Decision = "NO_CHANGE" THEN FALSE ELSE dirty
  /\ runs' = runs + 1
  /\ UNCHANGED <<args, sig, body, cache, bcc, obj, tocopy, edits>>

CompileDecl ==
  /\ phase = "compiling"
  /\ \E d \in todo :
       /\ OrderGuard => Deps[d] \cap todo = {}
       /\ todo' = todo \ {d}
  /\ UNCHANGED <<phase, args, sig, body, cache, bcc, obj, kind, polluted,
                 tocopy, dirty, redundant, edits, runs>>

\* Codegen wrote the bitcode; UpdateAndWriteCachedInfoToDisk runs here in HEAD.
FrontendEnd ==
  /\ phase = "compiling" /\ todo = {}
  /\ bcc' = [d \in Decls |-> IF d \in polluted THEN Want(d) ELSE bcc[d]]
  /\ cache' = IF CommitMode = "early" THEN CurrentDigests
              ELSE IF CommitMode = "late" THEN cache
              ELSE [cache EXCEPT !.valid = FALSE]
  /\ phase' = "backend" /\ tocopy' = Decls
  /\ UNCHANGED <<args, sig, body, obj, kind, polluted, todo, dirty,
                 redundant, edits, runs>>

\* opt + llc + CacheCopy of one object.
CopyObj ==
  /\ phase = "backend"
  /\ \E d \in tocopy : /\ obj' = [obj EXCEPT ![d] = bcc[d]]
                       /\ tocopy' = tocopy \ {d}
  /\ UNCHANGED <<phase, args, sig, body, cache, bcc, kind, polluted, todo,
                 dirty, redundant, edits, runs>>

BackendEnd ==
  /\ phase = "backend" /\ tocopy = {}
  /\ cache' = IF CommitMode \in {"invalidate", "late"} THEN CurrentDigests
              ELSE cache
  /\ phase' = "linked" /\ dirty' = FALSE
  /\ UNCHANGED <<args, sig, body, bcc, obj, kind, polluted, todo, tocopy,
                 redundant, edits, runs>>

\* A compile error, a failing opt/llc/copy job, or the process being killed.
Fail ==
  /\ phase \in {"compiling", "backend"}
  /\ phase' = "idle" /\ dirty' = TRUE /\ todo' = {} /\ tocopy' = {}
  /\ UNCHANGED <<args, sig, body, cache, bcc, obj, kind, polluted, redundant,
                 edits, runs>>

Next == \/ EditSig \/ EditBody \/ EditArgs \/ Analyze \/ CompileDecl
        \/ FrontendEnd \/ CopyObj \/ BackendEnd \/ Fail

Spec == Init /\ [][Next]_vars

----------------------------------------------------------------------------
TypeOK ==
  /\ phase \in {"idle", "compiling", "backend", "linked"}
  /\ args \in Vals /\ sig \in [Decls -> Vals] /\ body \in [Decls -> Vals]
  /\ kind \in {"INVALID", "ROLLBACK", "INCR", "NO_CHANGE"}
  /\ polluted \subseteq Decls /\ todo \subseteq polluted
  /\ tocopy \subseteq Decls /\ dirty \in BOOLEAN
  /\ redundant \in Nat /\ edits \in 0..MaxEdits /\ runs \in 0..MaxRuns

\* Whatever is reused was built from exactly the current inputs.
NoStaleArtifactReuse ==
  /\ (phase \in {"compiling", "backend"} /\ kind = "INCR") =>
       \A d \in Decls \ polluted : bcc[d] = Want(d)
  /\ phase = "linked" => \A d \in Decls : obj[d] = Want(d)

DependencyOrderPreserved ==
  phase = "compiling" => \A d \in polluted \ todo : Deps[d] \cap todo = {}

\* Rebuilding an unchanged, successfully built package invalidates nothing.
IdempotentRebuild == redundant = 0
=============================================================================
