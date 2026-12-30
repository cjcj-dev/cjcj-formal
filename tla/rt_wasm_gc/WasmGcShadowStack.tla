------------------------- MODULE WasmGcShadowStack -------------------------
(***************************************************************************)
(* Shadow-stack roots, mark-sweep GC and the coalescing free-run heap of   *)
(* packages/rt_wasm/{wasm_roots,wasm_gc,wasm_heap}.cj (cjcj-runtime).      *)
(*                                                                         *)
(* Block-granular abstraction: one chunk of NBlocks blocks, a SMALL block  *)
(* holds one cell, a large object is BK_LARGE_HEAD + BK_LARGE_CONT blocks. *)
(* Every object has one reference field.  Mapping to the source:           *)
(*   frames       chain at WORKER_ROOT walked by markChain/markFrameWord   *)
(*   parked       chain of a suspended context (cjw_trace_contexts /       *)
(*                cjw_trace_suspended, called by traceRuntimeRoots)        *)
(*   globalRoot   g_rootTables / g_internalRoots slot (markAllRoots)       *)
(*   run          CjwBlock.run: length at free head/tail and LARGE_HEAD,   *)
(*                back offset in LARGE_CONT                                *)
(*   freeHeads    heads linked in g_freeRuns (linkRun / unlinkRun)         *)
(*   sweepB, released   locals b / released of sweepHeap                   *)
(*   boundary     root top saved by leaveExportThunk/leaveExclusiveThunk/  *)
(*                cjw_selfhost_invoke_finalizer and restored on unwind     *)
(*   depth        ghost: the depth the running code expects                *)
(* The world is stopped for a collection, so marking is one atomic step.   *)
(* Not modelled: weak refs, finalizers, multi-cell bitmaps, newChunk.      *)
(* Negative controls (set FALSE): TraceParkedChains -> NoLiveSweep,        *)
(* UnlinkNeighbour -> FreeListDisjoint,                                    *)
(* RestoreRootTopOnUnwind -> ShadowDepthBalanced.                          *)
(***************************************************************************)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS NBlocks, MaxDepth,
          TraceParkedChains, UnlinkNeighbour, RestoreRootTopOnUnwind

VARIABLES kind, run, freeHeads, ptr, frames, parked, globalRoot,
          boundary, depth, mode, mark, sweepB, released

heapVars  == <<kind, run, freeHeads, ptr>>
stackVars == <<frames, parked, boundary, depth>>
gcVars    == <<mode, mark, sweepB, released>>
vars == <<kind, run, freeHeads, ptr, frames, parked, globalRoot,
          boundary, depth, mode, mark, sweepB, released>>

Blocks == 1..NBlocks
None == MaxDepth + 1
Rng(s) == {s[i] : i \in DOMAIN s}
IsObj(b) == kind[b] \in {"SMALL", "HEAD"}

RECURSIVE Close(_)
Close(S) == LET T == S \cup ({ptr[x] : x \in S} \ {0})
            IN IF T = S THEN S ELSE Close(T)
RealRoots   == (Rng(frames) \cup Rng(parked) \cup {globalRoot}) \ {0}
TracedRoots == (Rng(frames) \cup {globalRoot}
                \cup (IF TraceParkedChains THEN Rng(parked) ELSE {})) \ {0}

Init ==
  /\ kind = [b \in Blocks |-> "FREE"]
  /\ run = [b \in Blocks |-> IF b \in {1, NBlocks} THEN NBlocks ELSE 0]
  /\ freeHeads = {1}
  /\ ptr = [b \in Blocks |-> 0]
  /\ frames = <<>> /\ parked = <<>> /\ globalRoot = 0
  /\ boundary = None /\ depth = 0
  /\ mode = "run" /\ mark = {} /\ sweepB = 0 /\ released = 0

(* releaseRun(h, n): merge with the FREE left and right neighbours.        *)
Release(k, r, fh, h, n) ==
  LET left  == IF h > 1 /\ k[h-1] = "FREE" THEN r[h-1] ELSE 0
      nh    == h - left
      m     == n + left
      right == IF nh + m <= NBlocks /\ k[nh+m] = "FREE" THEN r[nh+m] ELSE 0
      t     == m + right
      fh1   == IF UnlinkNeighbour THEN fh \ {nh, nh + m} ELSE fh
  IN [run |-> [r EXCEPT ![nh] = t, ![nh+t-1] = t], heads |-> fh1 \cup {nh}]

(* ---- mutator: prologue/epilogue and reference moves -------------------- *)
PushFrame ==
  /\ mode = "run" /\ Len(frames) + Len(parked) < MaxDepth
  /\ frames' = Append(frames, 0) /\ depth' = depth + 1
  /\ UNCHANGED <<heapVars, gcVars, parked, globalRoot, boundary>>

PopFrame ==
  /\ mode = "run"
  /\ Len(frames) > (IF boundary = None THEN 0 ELSE boundary)
  /\ frames' = SubSeq(frames, 1, Len(frames) - 1) /\ depth' = depth - 1
  /\ UNCHANGED <<heapVars, gcVars, parked, globalRoot, boundary>>

LoadRef ==
  /\ mode = "run" /\ Len(frames) > 0
  /\ \E v \in {0, globalRoot} \cup {ptr[x] : x \in Rng(frames) \ {0}} :
       frames' = [frames EXCEPT ![Len(frames)] = v]
  /\ UNCHANGED <<heapVars, gcVars, parked, globalRoot, boundary, depth>>

StoreRef ==
  /\ mode = "run" /\ Len(frames) > 0 /\ frames[Len(frames)] # 0
  /\ \E y \in Rng(frames) : ptr' = [ptr EXCEPT ![frames[Len(frames)]] = y]
  /\ UNCHANGED <<kind, run, freeHeads, gcVars, stackVars, globalRoot>>

StoreGlobal ==
  /\ mode = "run" /\ Len(frames) > 0
  /\ globalRoot' = frames[Len(frames)]
  /\ UNCHANGED <<heapVars, gcVars, stackVars>>

EnterBoundary ==
  /\ mode = "run" /\ boundary = None /\ boundary' = Len(frames)
  /\ UNCHANGED <<heapVars, gcVars, frames, parked, depth, globalRoot>>

LeaveBoundary ==
  /\ mode = "run" /\ boundary # None /\ Len(frames) = boundary
  /\ boundary' = None
  /\ UNCHANGED <<heapVars, gcVars, frames, parked, depth, globalRoot>>

ThrowUnwind ==
  /\ mode = "run" /\ boundary # None
  /\ frames' = IF RestoreRootTopOnUnwind
               THEN SubSeq(frames, 1, boundary) ELSE frames
  /\ depth' = boundary /\ boundary' = None
  /\ UNCHANGED <<heapVars, gcVars, parked, globalRoot>>

SuspendStack ==
  /\ mode = "run" /\ boundary = None /\ parked = <<>> /\ Len(frames) > 0
  /\ parked' = frames /\ frames' = <<>> /\ depth' = 0
  /\ UNCHANGED <<heapVars, gcVars, globalRoot, boundary>>

ResumeStack ==
  /\ mode = "run" /\ boundary = None /\ parked # <<>> /\ frames = <<>>
  /\ frames' = parked /\ parked' = <<>> /\ depth' = Len(parked)
  /\ UNCHANGED <<heapVars, gcVars, globalRoot, boundary>>

(* ---- allocator: takeRun best fit + split, carveBlock/tryAllocLarge ----- *)
Alloc(n) ==
  /\ mode = "run" /\ Len(frames) > 0
  /\ \E h \in freeHeads :
       /\ run[h] >= n
       /\ \A o \in freeHeads : run[o] >= n => run[h] <= run[o]
       /\ LET rest == run[h] - n
              r1 == IF rest > 0
                    THEN [run EXCEPT ![h+n] = rest, ![h+n+rest-1] = rest]
                    ELSE run
          IN /\ freeHeads' = (freeHeads \ {h})
                             \cup (IF rest > 0 THEN {h+n} ELSE {})
             /\ kind' = [b \in Blocks |->
                          IF b = h THEN (IF n = 1 THEN "SMALL" ELSE "HEAD")
                          ELSE IF b > h /\ b < h + n THEN "CONT" ELSE kind[b]]
             /\ run' = [b \in Blocks |->
                          IF n = 1 THEN r1[b]
                          ELSE IF b = h THEN n
                          ELSE IF b > h /\ b < h + n THEN b - h ELSE r1[b]]
             /\ ptr' = [ptr EXCEPT ![h] = 0]
             /\ frames' = [frames EXCEPT ![Len(frames)] = h]
  /\ UNCHANGED <<gcVars, parked, globalRoot, boundary, depth>>
AllocSmall == Alloc(1)
AllocLarge == Alloc(2)

(* ---- collectLocked: markAllRoots + drainMarkStack, then sweepHeap ------ *)
AllocTriggersGc ==
  /\ mode = "run" /\ Len(frames) > 0
  /\ mark' = Close(TracedRoots)
  /\ mode' = "sweep" /\ sweepB' = 1 /\ released' = 0
  /\ UNCHANGED <<heapVars, stackVars, globalRoot>>

SweepStep ==
  /\ mode = "sweep" /\ sweepB <= NBlocks
  /\ LET b == sweepB
         n == IF kind[b] = "SMALL" THEN 1 ELSE run[b]
         R == Release(kind, run, freeHeads, b - released, released)
     IN IF IsObj(b) /\ b \notin mark
        THEN /\ kind' = [i \in Blocks |->
                          IF i >= b /\ i < b + n THEN "FREE" ELSE kind[i]]
             /\ ptr' = [ptr EXCEPT ![b] = 0]
             /\ released' = released + n
             /\ UNCHANGED <<run, freeHeads>>
        ELSE /\ IF released > 0
                THEN run' = R.run /\ freeHeads' = R.heads
                ELSE UNCHANGED <<run, freeHeads>>
             /\ released' = 0
             /\ UNCHANGED <<kind, ptr>>
  /\ sweepB' = sweepB + (IF kind[sweepB] = "SMALL" THEN 1 ELSE run[sweepB])
  /\ UNCHANGED <<mode, mark, stackVars, globalRoot>>

SweepEnd ==
  /\ mode = "sweep" /\ sweepB > NBlocks
  /\ LET R == Release(kind, run, freeHeads, sweepB - released, released)
     IN IF released > 0
        THEN run' = R.run /\ freeHeads' = R.heads
        ELSE UNCHANGED <<run, freeHeads>>
  /\ mode' = "run" /\ mark' = {} /\ sweepB' = 0 /\ released' = 0
  /\ UNCHANGED <<kind, ptr, stackVars, globalRoot>>

Next ==
  \/ PushFrame \/ PopFrame \/ LoadRef \/ StoreRef \/ StoreGlobal
  \/ EnterBoundary \/ LeaveBoundary \/ ThrowUnwind
  \/ SuspendStack \/ ResumeStack
  \/ AllocSmall \/ AllocLarge \/ AllocTriggersGc \/ SweepStep \/ SweepEnd

Spec == Init /\ [][Next]_vars

(* ---- invariants -------------------------------------------------------- *)
NoLiveSweep == \A x \in Close(RealRoots) : IsObj(x)

Span(h) == h..(h + run[h] - 1)
FreeListDisjoint ==
  /\ \A h \in freeHeads :
       /\ run[h] >= 1 /\ h + run[h] - 1 <= NBlocks
       /\ \A b \in Span(h) : kind[b] = "FREE"
       /\ run[h + run[h] - 1] = run[h]
  /\ \A g, h \in freeHeads : g # h => Span(g) \cap Span(h) = {}

FreeListComplete ==
  mode = "run" =>
    /\ \A b \in Blocks : kind[b] = "FREE" => \E h \in freeHeads : b \in Span(h)
    /\ \A g, h \in freeHeads : h # g + run[g]

HeadersIntact ==
  \A b \in Blocks :
    /\ kind[b] = "HEAD" =>
         /\ b + run[b] - 1 <= NBlocks
         /\ \A i \in 1..(run[b] - 1) : kind[b+i] = "CONT" /\ run[b+i] = i
    /\ kind[b] = "CONT" =>
         run[b] < b /\ kind[b - run[b]] = "HEAD" /\ run[b - run[b]] > run[b]

ShadowDepthBalanced == Len(frames) = depth
=============================================================================
