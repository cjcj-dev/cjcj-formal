---- MODULE CjpmWorkspaceLock ----
(***************************************************************************)
(* Pure-algorithmic formal specification of cjpm workspace discovery,      *)
(* deterministic v1 lockfile pinning & diamond conflict resolution,        *)
(* cross-compilation host-macro vs target artifact isolation, incremental  *)
(* fingerprint cutoff, and parallel build DAG topological scheduling.      *)
(*                                                                         *)
(* Anchored to /root/cj_build/wt_010_tools/packages/cjpm/src/:             *)
(*   - config/workspace.cj (verifyMembers/verifyBuildMembers/TestMembers)  *)
(*   - config/lock.cj & config/dependencies.cj (ModuleLock, isAlternative) *)
(*   - implement/dep_engine.cj & dep_model.cj & update.cj                  *)
(*   - implement/cross_compile.cj & build_script.cj & build_parallel.cj    *)
(*   - implement/topological_sorting.cj & util/graph.cj                    *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANT Fault

(*
 * Fault values:
 *   "none"                     - clean reference algorithm
 *   "F_TestMembersFromAll"     - workspace.cj:302 default test-members from members
 *   "F_DropGitStackFrame"      - dep_model.cj:1219 freshGitPathDep uses UPDATE_GLOBAL_CONFIG
 *   "F_IgnoreV1Pin"            - ignore v1 lock pin in DepRecord.getNextAvailable
 *   "F_OverwriteOnConflict"    - update.cj:171 overwrite finalDepMap on diamond conflict
 *   "F_WasmTargetMacro"        - dep_model.cj:1106 allow someTargetMacros on wasm
 *   "F_InvertHostScriptTarget" - build_script.cj:406 host script links with cross target
 *   "F_StaleCutoff"            - reuse stale cache despite changed dep fingerprint
 *   "F_SkipTopoGuard"          - schedule consumer before producer completes
 *   "F_AcceptCycle"            - skip topoSort cycle rejection before building
 *)

VARIABLES
    mode,           \* "workspace" | "lock_resolve" | "cross_dag"
    phase,          \* "init" | "step1" | "step2" | "building" | "resolved" | "rejected"
    \* --- Mode 1: workspace ---
    wsMembers,      \* subset of {1, 2}
    wsBuildCfg,     \* subset of {1, 2} ({} = omitted)
    wsTestCfg,      \* subset of {1, 2} ({} = omitted)
    wsNested,       \* BOOLEAN: nested or out-of-workspace member detected
    wsBuildEff,     \* effective build-members
    wsTestEff,      \* effective test-members
    \* --- Mode 2: lock_resolve ---
    lockMode,       \* "none" | "v0" | "v1"
    depScenario,    \* "diamond_backjump" | "diamond_v1_pin" | "diamond_conflict" | "git_nested_path"
    verA,           \* 0 (unfixed) | 1 | 2
    verB,           \* 0 (unfixed) | 1 | 2
    verC,           \* 0 (unfixed) | 1 | 2
    bannedA,        \* subset of {1, 2}
    kindC,          \* "none" | "registry" | "git" | "path" | "git_path"
    lockCanonical,  \* BOOLEAN: sorted canonical lock serialization produced
    lockVerified,   \* BOOLEAN: v1 lock source + checksum verified
    conflictOverwritten, \* BOOLEAN: diamond conflict mutated finalDepMap
    \* --- Mode 3: cross_dag ---
    crossTarget,    \* "aarch64_linux" | "wasm32_wasi"
    reqTargetMacro, \* BOOLEAN: manifest requests compile-macros-for-target = ["M"]
    hasCycle,       \* BOOLEAN: package graph contains a cycle
    sourceChanged,  \* BOOLEAN: helper H source fingerprint changed
    macroTargetBuilt, \* BOOLEAN: macro M scheduled for target platform
    scriptTarget,   \* "unset" | "host" | "aarch64_linux" | "wasm32_wasi"
    taskStatus      \* [H_host, H_target, M_host, App_target] -> "pending" | "cached" | "rebuilt"

vars == <<
    mode, phase,
    wsMembers, wsBuildCfg, wsTestCfg, wsNested, wsBuildEff, wsTestEff,
    lockMode, depScenario, verA, verB, verC, bannedA, kindC,
    lockCanonical, lockVerified, conflictOverwritten,
    crossTarget, reqTargetMacro, hasCycle, sourceChanged,
    macroTargetBuilt, scriptTarget, taskStatus
>>

Tasks == {"H_host", "H_target", "M_host", "App_target"}

DefaultTaskStatus == [t \in Tasks |-> "pending"]

InitWorkspace ==
    /\ mode = "workspace"
    /\ phase = "init"
    /\ wsMembers \in {{1}, {1, 2}}
    /\ wsBuildCfg \in {{}, {1}, {1, 2}}
    /\ wsBuildCfg \subseteq wsMembers
    /\ wsTestCfg \in {{}, {1}, {2}}
    /\ wsNested \in {FALSE, TRUE}
    /\ wsBuildEff = {}
    /\ wsTestEff = {}
    /\ lockMode = "none"
    /\ depScenario = "diamond_backjump"
    /\ verA = 0 /\ verB = 0 /\ verC = 0 /\ bannedA = {}
    /\ kindC = "none" /\ lockCanonical = FALSE /\ lockVerified = FALSE
    /\ conflictOverwritten = FALSE
    /\ crossTarget = "aarch64_linux" /\ reqTargetMacro = FALSE
    /\ hasCycle = FALSE /\ sourceChanged = FALSE
    /\ macroTargetBuilt = FALSE /\ scriptTarget = "unset"
    /\ taskStatus = DefaultTaskStatus

InitLockResolve ==
    /\ mode = "lock_resolve"
    /\ phase = "init"
    /\ wsMembers = {} /\ wsBuildCfg = {} /\ wsTestCfg = {}
    /\ wsNested = FALSE /\ wsBuildEff = {} /\ wsTestEff = {}
    /\ lockMode \in {"none", "v0", "v1"}
    /\ depScenario \in {"diamond_backjump", "diamond_v1_pin", "diamond_conflict", "git_nested_path"}
    /\ verA = 0 /\ verB = 0 /\ verC = 0 /\ bannedA = {}
    /\ kindC = "none" /\ lockCanonical = FALSE /\ lockVerified = FALSE
    /\ conflictOverwritten = FALSE
    /\ crossTarget = "aarch64_linux" /\ reqTargetMacro = FALSE
    /\ hasCycle = FALSE /\ sourceChanged = FALSE
    /\ macroTargetBuilt = FALSE /\ scriptTarget = "unset"
    /\ taskStatus = DefaultTaskStatus

InitCrossDag ==
    /\ mode = "cross_dag"
    /\ phase = "init"
    /\ wsMembers = {} /\ wsBuildCfg = {} /\ wsTestCfg = {}
    /\ wsNested = FALSE /\ wsBuildEff = {} /\ wsTestEff = {}
    /\ lockMode = "none"
    /\ depScenario = "diamond_backjump"
    /\ verA = 0 /\ verB = 0 /\ verC = 0 /\ bannedA = {}
    /\ kindC = "none" /\ lockCanonical = FALSE /\ lockVerified = FALSE
    /\ conflictOverwritten = FALSE
    /\ crossTarget \in {"aarch64_linux", "wasm32_wasi"}
    /\ reqTargetMacro \in {FALSE, TRUE}
    /\ hasCycle \in {FALSE, TRUE}
    /\ sourceChanged \in {FALSE, TRUE}
    /\ macroTargetBuilt = FALSE
    /\ scriptTarget = "unset"
    /\ taskStatus = DefaultTaskStatus

Init == InitWorkspace \/ InitLockResolve \/ InitCrossDag

-----------------------------------------------------------------------------
(* Mode 1 Transitions: Workspace Member Discovery & Subset Verification *)

WsCheckNesting ==
    /\ mode = "workspace"
    /\ phase = "init"
    /\ phase' = IF wsNested THEN "rejected" ELSE "step1"
    /\ UNCHANGED <<mode, wsMembers, wsBuildCfg, wsTestCfg, wsNested, wsBuildEff, wsTestEff,
                   lockMode, depScenario, verA, verB, verC, bannedA, kindC,
                   lockCanonical, lockVerified, conflictOverwritten,
                   crossTarget, reqTargetMacro, hasCycle, sourceChanged,
                   macroTargetBuilt, scriptTarget, taskStatus>>

WsVerifySubsets ==
    /\ mode = "workspace"
    /\ phase = "step1"
    /\ LET buildEff == IF wsBuildCfg = {} THEN wsMembers ELSE wsBuildCfg
           testEff  == IF wsTestCfg = {}
                       THEN IF Fault = "F_TestMembersFromAll" THEN wsMembers ELSE buildEff
                       ELSE wsTestCfg
           ok       == (buildEff \subseteq wsMembers) /\ (testEff \subseteq buildEff)
       IN /\ wsBuildEff' = buildEff
          /\ wsTestEff' = testEff
          /\ phase' = IF ok THEN "resolved" ELSE "rejected"
    /\ UNCHANGED <<mode, wsMembers, wsBuildCfg, wsTestCfg, wsNested,
                   lockMode, depScenario, verA, verB, verC, bannedA, kindC,
                   lockCanonical, lockVerified, conflictOverwritten,
                   crossTarget, reqTargetMacro, hasCycle, sourceChanged,
                   macroTargetBuilt, scriptTarget, taskStatus>>

-----------------------------------------------------------------------------
(* Mode 2 Transitions: Dependency Resolution, Backjump & Canonical Locking *)

LockPickA ==
    /\ mode = "lock_resolve"
    /\ phase = "init"
    /\ IF depScenario = "diamond_backjump" THEN
           LET nextA == IF 2 \notin bannedA THEN 2 ELSE 1
           IN /\ verA' = nextA
              /\ verB' = 0
              /\ verC' = nextA
              /\ kindC' = "registry"
              /\ phase' = "step1"
              /\ UNCHANGED <<bannedA, lockCanonical, lockVerified, conflictOverwritten>>
       ELSE IF depScenario = "diamond_v1_pin" THEN
           LET pickedC == IF lockMode = "v1" /\ Fault # "F_IgnoreV1Pin"
                          THEN 1
                          ELSE IF lockMode = "v0" THEN 1 ELSE 2
           IN /\ verA' = 1
              /\ verB' = 1
              /\ verC' = pickedC
              /\ kindC' = "registry"
              /\ phase' = "step1"
              /\ UNCHANGED <<bannedA, lockCanonical, lockVerified, conflictOverwritten>>
       ELSE IF depScenario = "diamond_conflict" THEN
           /\ verA' = 1
           /\ verB' = 0
           /\ verC' = 1
           /\ kindC' = "git"
           /\ phase' = "step1"
           /\ UNCHANGED <<bannedA, lockCanonical, lockVerified, conflictOverwritten>>
       ELSE \* depScenario = "git_nested_path"
           \* A is a git dep whose nested path dep C should be normalized via gitStack.
           /\ verA' = 1
           /\ verB' = 0
           /\ verC' = 1
           /\ kindC' = IF Fault = "F_DropGitStackFrame" THEN "path" ELSE "git_path"
           /\ phase' = "step1"
           /\ UNCHANGED <<bannedA, lockCanonical, lockVerified, conflictOverwritten>>
    /\ UNCHANGED <<mode, wsMembers, wsBuildCfg, wsTestCfg, wsNested, wsBuildEff, wsTestEff,
                   lockMode, depScenario,
                   crossTarget, reqTargetMacro, hasCycle, sourceChanged,
                   macroTargetBuilt, scriptTarget, taskStatus>>

LockCheckB ==
    /\ mode = "lock_resolve"
    /\ phase = "step1"
    /\ IF depScenario = "diamond_backjump" THEN
           IF verC # 1 THEN
               \* Diamond conflict on C (A=2 needs C=2, B=1 needs C=1) -> backjump & ban A=2
               /\ bannedA' = bannedA \cup {verA}
               /\ verA' = 0 /\ verB' = 0 /\ verC' = 0
               /\ kindC' = "none"
               /\ phase' = "init"
               /\ UNCHANGED <<lockCanonical, lockVerified, conflictOverwritten>>
           ELSE
               /\ verB' = 1
               /\ phase' = "step2"
               /\ UNCHANGED <<verA, verC, bannedA, kindC, lockCanonical, lockVerified, conflictOverwritten>>
       ELSE IF depScenario = "diamond_v1_pin" THEN
           /\ phase' = "step2"
           /\ UNCHANGED <<verA, verB, verC, bannedA, kindC, lockCanonical, lockVerified, conflictOverwritten>>
       ELSE IF depScenario = "diamond_conflict" THEN
           \* B requires C as unrelated local path -> incompatible with A's git dep
           /\ IF Fault = "F_OverwriteOnConflict" THEN
                  /\ kindC' = "path"
                  /\ conflictOverwritten' = TRUE
                  /\ phase' = "rejected"
              ELSE
                  /\ kindC' = kindC
                  /\ conflictOverwritten' = FALSE
                  /\ phase' = "rejected"
           /\ UNCHANGED <<verA, verB, verC, bannedA, lockCanonical, lockVerified>>
       ELSE \* depScenario = "git_nested_path"
           \* B requires C via same git url/commit; compatible iff C was normalized to git_path
           IF kindC = "git_path" THEN
               /\ verB' = 1
               /\ phase' = "step2"
               /\ UNCHANGED <<verA, verC, bannedA, kindC, lockCanonical, lockVerified, conflictOverwritten>>
           ELSE
               /\ phase' = "rejected"
               /\ UNCHANGED <<verA, verB, verC, bannedA, kindC, lockCanonical, lockVerified, conflictOverwritten>>
    /\ UNCHANGED <<mode, wsMembers, wsBuildCfg, wsTestCfg, wsNested, wsBuildEff, wsTestEff,
                   lockMode, depScenario,
                   crossTarget, reqTargetMacro, hasCycle, sourceChanged,
                   macroTargetBuilt, scriptTarget, taskStatus>>

LockWriteCanonical ==
    /\ mode = "lock_resolve"
    /\ phase = "step2"
    /\ lockCanonical' = TRUE
    /\ lockVerified' = (lockMode # "v1" \/ verC = 1)
    /\ phase' = "resolved"
    /\ UNCHANGED <<mode, wsMembers, wsBuildCfg, wsTestCfg, wsNested, wsBuildEff, wsTestEff,
                   lockMode, depScenario, verA, verB, verC, bannedA, kindC,
                   conflictOverwritten,
                   crossTarget, reqTargetMacro, hasCycle, sourceChanged,
                   macroTargetBuilt, scriptTarget, taskStatus>>

-----------------------------------------------------------------------------
(* Mode 3 Transitions: Cross-Compile Isolation, TopoSort & Parallel Rebuild *)

CrossConfigure ==
    /\ mode = "cross_dag"
    /\ phase = "init"
    /\ LET wasmReject == (crossTarget = "wasm32_wasi") /\ reqTargetMacro /\ (Fault # "F_WasmTargetMacro")
       IN IF wasmReject THEN
              /\ phase' = "rejected"
              /\ macroTargetBuilt' = FALSE
              /\ scriptTarget' = "host"
          ELSE
              /\ phase' = "step1"
              /\ macroTargetBuilt' = reqTargetMacro
              /\ scriptTarget' = IF Fault = "F_InvertHostScriptTarget" THEN crossTarget ELSE "host"
    /\ UNCHANGED <<mode, wsMembers, wsBuildCfg, wsTestCfg, wsNested, wsBuildEff, wsTestEff,
                   lockMode, depScenario, verA, verB, verC, bannedA, kindC,
                   lockCanonical, lockVerified, conflictOverwritten,
                   crossTarget, reqTargetMacro, hasCycle, sourceChanged, taskStatus>>

CrossTopoCheck ==
    /\ mode = "cross_dag"
    /\ phase = "step1"
    /\ phase' = IF hasCycle /\ (Fault # "F_AcceptCycle") THEN "rejected" ELSE "building"
    /\ UNCHANGED <<mode, wsMembers, wsBuildCfg, wsTestCfg, wsNested, wsBuildEff, wsTestEff,
                   lockMode, depScenario, verA, verB, verC, bannedA, kindC,
                   lockCanonical, lockVerified, conflictOverwritten,
                   crossTarget, reqTargetMacro, hasCycle, sourceChanged,
                   macroTargetBuilt, scriptTarget, taskStatus>>

TaskDone(t) == taskStatus[t] \in {"cached", "rebuilt"}

DepsReady(t) ==
    IF t = "H_host" THEN TRUE
    ELSE IF t = "H_target" THEN TRUE
    ELSE IF t = "M_host" THEN TaskDone("H_host")
    ELSE \* App_target depends on H_target and M_host
         (Fault = "F_SkipTopoGuard") \/ (TaskDone("H_target") /\ TaskDone("M_host"))

CrossRunTask(t) ==
    /\ mode = "cross_dag"
    /\ phase = "building"
    /\ taskStatus[t] = "pending"
    /\ DepsReady(t)
    /\ LET nextStatus ==
           IF ~sourceChanged THEN "cached"
           ELSE IF t = "App_target" /\ Fault = "F_StaleCutoff" THEN "cached"
           ELSE "rebuilt"
       IN taskStatus' = [taskStatus EXCEPT ![t] = nextStatus]
    /\ UNCHANGED <<mode, phase, wsMembers, wsBuildCfg, wsTestCfg, wsNested, wsBuildEff, wsTestEff,
                   lockMode, depScenario, verA, verB, verC, bannedA, kindC,
                   lockCanonical, lockVerified, conflictOverwritten,
                   crossTarget, reqTargetMacro, hasCycle, sourceChanged,
                   macroTargetBuilt, scriptTarget>>

CrossFinishBuild ==
    /\ mode = "cross_dag"
    /\ phase = "building"
    /\ \A t \in Tasks : TaskDone(t)
    /\ phase' = "resolved"
    /\ UNCHANGED <<mode, wsMembers, wsBuildCfg, wsTestCfg, wsNested, wsBuildEff, wsTestEff,
                   lockMode, depScenario, verA, verB, verC, bannedA, kindC,
                   lockCanonical, lockVerified, conflictOverwritten,
                   crossTarget, reqTargetMacro, hasCycle, sourceChanged,
                   macroTargetBuilt, scriptTarget, taskStatus>>

TerminalStutter ==
    /\ phase \in {"resolved", "rejected"}
    /\ UNCHANGED vars

Next ==
    \/ WsCheckNesting
    \/ WsVerifySubsets
    \/ LockPickA
    \/ LockCheckB
    \/ LockWriteCanonical
    \/ CrossConfigure
    \/ CrossTopoCheck
    \/ \E t \in Tasks : CrossRunTask(t)
    \/ CrossFinishBuild
    \/ TerminalStutter

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
(* Safety Invariants *)

WorkspaceInvariant ==
    (mode = "workspace") =>
        /\ (phase = "resolved" =>
                /\ ~wsNested
                /\ wsBuildEff \subseteq wsMembers
                /\ wsTestEff \subseteq wsBuildEff)
        /\ ((~wsNested /\ wsBuildCfg \subseteq wsMembers /\ wsTestCfg = {}) =>
                phase # "rejected")

LockInvariant ==
    (mode = "lock_resolve") =>
        /\ ~conflictOverwritten
        /\ (phase = "resolved" =>
                /\ lockCanonical
                /\ depScenario # "diamond_conflict"
                /\ (depScenario = "diamond_backjump" => (verA = 1 /\ verB = 1 /\ verC = 1))
                /\ ((depScenario = "diamond_v1_pin" /\ lockMode = "v1") =>
                        (verC = 1 /\ lockVerified)))
        /\ (depScenario = "git_nested_path" => phase # "rejected")

HostMacroTargetIsolation ==
    (mode = "cross_dag" /\ phase \in {"step1", "building", "resolved"}) =>
        /\ scriptTarget = "host"
        /\ (crossTarget = "wasm32_wasi" => ~macroTargetBuilt)

TopoExecutionSound ==
    (mode = "cross_dag") =>
        /\ (hasCycle => phase \notin {"building", "resolved"})
        /\ (TaskDone("M_host") => TaskDone("H_host"))
        /\ (TaskDone("App_target") => (TaskDone("H_target") /\ TaskDone("M_host")))

IncrementalFingerprintSound ==
    (mode = "cross_dag" /\ sourceChanged) =>
        \A t \in Tasks : taskStatus[t] # "cached"

Safety ==
    /\ WorkspaceInvariant
    /\ LockInvariant
    /\ HostMacroTargetIsolation
    /\ TopoExecutionSound
    /\ IncrementalFingerprintSound

====
