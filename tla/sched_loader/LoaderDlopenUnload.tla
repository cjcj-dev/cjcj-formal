------------------------- MODULE LoaderDlopenUnload -------------------------
(* packages/rt_loader/src/dynamic_loader.cj and type_info_manager.cj.       *)
(* Library X is loaded by loaderLoadPackage, pc l0-l9, closed by            *)
(* loaderUnloadCJLibrary, pc u0-u5. Library C holds a sub-package of X and is*)
(* closed independently, pc c0-c3. r* is an outer-extension reader holding  *)
(* TIM_OFF_READERS; g* grows the outer slab and retires the old mapping.    *)
(* A dynLock or timLock section is one step. RETAINED images, init failure  *)
(* and TIM_OFF_BUILD_OWNER are not modelled.                                *)
(* FINDINGS: the last three protocol constants are FALSE in the source at   *)
(* c7c74817. The shipped cfg checks the protocol with those fixes.          *)
EXTENDS Naturals

CONSTANTS ReVerify,             \* re-lookup, hdr and CLOSING check after init
          PinSnapshot,          \* DYN_L_SYM_READERS held across the snapshot
          PurgeDrains,          \* purge waits for TIM_OFF_READERS = 0
          GrowDrains,           \* retired slab waits for TIM_OFF_READERS = 0
          BindWaitsForClosing,  \* F1: bind never reuses a CLOSING entry
          BindDropsDuplicate,   \* F3: a second dlopen reference is closed
          PinSnapshotChildren,  \* F2: sub-package libraries are pinned too
          Loaders, ChildUnload, TimActors

VARIABLES ex, refs, inst, regd, pins, pkl, ini, busy, lpc, cap, upc,
          exC, pinC, regC, mapC, cpc, tr, rpc, rs, red, gpc, cur, slab1, ed, bad

vars == <<ex, refs, inst, regd, pins, pkl, ini, busy, lpc, cap, upc,
          exC, pinC, regC, mapC, cpc, tr, rpc, rs, red, gpc, cur, slab1, ed, bad>>
flags == <<pins, pkl, ini, busy>>
child == <<exC, pinC, regC, mapC, cpc>>
tim == <<tr, rpc, rs, red, gpc, cur, slab1>>
LS == 1..2

(* ex: 0 absent, 1 live, 2 CLOSING. refs is the dlopen count; inst names    *)
(* the current mapping of X. ed[s] is the mapping whose ED slab s holds.    *)
Init ==
  /\ ex \in {0, 1} /\ refs = ex /\ inst = ex /\ regd = (ex = 1)
  /\ pins = 0 /\ pkl = FALSE /\ ini = FALSE /\ busy = FALSE
  /\ lpc = [i \in LS |-> IF i <= Loaders THEN "l0" ELSE "ld"]
  /\ cap = [i \in LS |-> 0] /\ upc = "u0"
  /\ exC = 1 /\ pinC = 0 /\ regC = TRUE /\ mapC = TRUE
  /\ cpc = (IF ChildUnload THEN "c0" ELSE "cd")
  /\ tr = 0 /\ rs = 0 /\ red = 0 /\ cur = 1 /\ slab1 = TRUE
  /\ rpc = (IF TimActors THEN "r0" ELSE "rd")
  /\ gpc = (IF TimActors THEN "g0" ELSE "gd")
  /\ ed = [s \in LS |-> IF s = 1 THEN ex ELSE 0] /\ bad = {}

Flag(b, x) == bad' = (IF b THEN bad \cup {x} ELSE bad)
Go(i, x) == lpc' = [lpc EXCEPT ![i] = x]
(* loaderLibraryOnLoad when loaderImageSlot(hdr) = 0 *)
Reg(n) == IF regd THEN UNCHANGED <<regd, ed>>
                  ELSE regd' = TRUE /\ ed' = [ed EXCEPT ![cur] = n]

(* ---- loaderLoadPackage ---- *)
CheckCatalog(i) ==
  /\ lpc[i] = "l0"
  /\ Go(i, IF ex = 0 THEN "l1" ELSE IF ex = 2 \/ pkl THEN "ld" ELSE "l3")
  /\ UNCHANGED <<ex, refs, inst, regd, flags, cap, upc, child, tim, ed, bad>>
Dlopen(i) ==
  /\ lpc[i] = "l1" /\ Go(i, "l2") /\ refs' = refs + 1
  /\ inst' = (IF refs = 0 THEN inst + 1 ELSE inst)
  /\ Reg(IF refs = 0 THEN inst + 1 ELSE inst)
  /\ UNCHANGED <<ex, flags, cap, upc, child, tim, bad>>
Bind(i) ==
  /\ lpc[i] = "l2" /\ Go(i, "l3") /\ Reg(inst)
  /\ \/ /\ ex = 0 /\ ex' = 1 /\ pkl' = FALSE /\ ini' = FALSE
        /\ UNCHANGED <<refs, bad>>
     \/ /\ ex = 1 /\ refs' = (IF BindDropsDuplicate THEN refs - 1 ELSE refs)
        /\ UNCHANGED <<ex, pkl, ini, bad>>
     \/ /\ ex = 2 /\ ~BindWaitsForClosing /\ Flag(TRUE, "bind")
        /\ UNCHANGED <<ex, refs, pkl, ini>>
  /\ UNCHANGED <<inst, pins, busy, cap, upc, child, tim>>
Relookup(i) ==
  /\ lpc[i] = "l3"
  /\ IF ex # 0 /\ regd THEN Go(i, "l4") /\ cap' = [cap EXCEPT ![i] = inst]
                       ELSE Go(i, "ld") /\ UNCHANGED cap
  /\ UNCHANGED <<ex, refs, inst, regd, flags, upc, child, tim, ed, bad>>
InitBegin(i) ==
  /\ lpc[i] = "l4" /\ (ex # 1 \/ ini \/ ~busy)
  /\ IF ex # 1 THEN Go(i, "ld") /\ UNCHANGED busy
     ELSE IF ini THEN Go(i, "l6") /\ UNCHANGED busy
     ELSE Go(i, "l5") /\ busy' = TRUE
  /\ UNCHANGED <<ex, refs, inst, regd, pins, pkl, ini, cap, upc, child, tim, ed, bad>>
InitEnd(i) ==
  /\ lpc[i] = "l5" /\ Go(i, "l6") /\ ini' = TRUE /\ busy' = FALSE
  /\ Flag(refs = 0, "uaf")
  /\ UNCHANGED <<ex, refs, inst, regd, pins, pkl, cap, upc, child, tim, ed>>
Reverify(i) ==
  /\ lpc[i] = "l6"
  /\ IF ReVerify /\ (ex # 1 \/ cap[i] # inst)
       THEN Go(i, "ld") /\ UNCHANGED <<pkl, pins, bad>>
       ELSE /\ Go(i, "l7") /\ pkl' = TRUE /\ Flag(ex # 1, "slot")
            /\ pins' = (IF PinSnapshot THEN pins + 1 ELSE pins)
  /\ UNCHANGED <<ex, refs, inst, regd, ini, busy, cap, upc, child, tim, ed>>
(* loaderCollectSubPackages returns raw child pointers and drops the lock.  *)
SnapshotRoot(i) ==
  /\ lpc[i] = "l7" /\ Flag(refs = 0 \/ cap[i] # inst, "uaf")
  /\ IF PinSnapshotChildren
       THEN IF exC = 1 THEN Go(i, "l8") /\ pinC' = pinC + 1
                       ELSE Go(i, "l9") /\ UNCHANGED pinC
       ELSE Go(i, IF regC THEN "l8" ELSE "l9") /\ UNCHANGED pinC
  /\ UNCHANGED <<ex, refs, inst, regd, flags, cap, upc, exC, regC, mapC, cpc, tim, ed>>
SnapshotChild(i) ==
  /\ lpc[i] = "l8" /\ Go(i, "l9") /\ Flag(~mapC, "uaf")
  /\ pinC' = (IF PinSnapshotChildren THEN pinC - 1 ELSE pinC)
  /\ UNCHANGED <<ex, refs, inst, regd, flags, cap, upc, exC, regC, mapC, cpc, tim, ed>>
Unpin(i) ==
  /\ lpc[i] = "l9" /\ Go(i, "ld")
  /\ pins' = (IF PinSnapshot /\ pins > 0 THEN pins - 1 ELSE pins)
  /\ UNCHANGED <<ex, refs, inst, regd, pkl, ini, busy, cap, upc, child, tim, ed, bad>>

(* ---- loaderUnloadCJLibrary ---- *)
UnloadBegin ==
  /\ upc = "u0"
  /\ IF ex = 1 /\ ~busy THEN ex' = 2 /\ upc' = "u1"
                        ELSE upc' = "ud" /\ UNCHANGED ex
  /\ UNCHANGED <<refs, inst, regd, flags, lpc, cap, child, tim, ed, bad>>
UnloadDrain ==
  /\ upc = "u1" /\ pins = 0 /\ upc' = "u2"
  /\ UNCHANGED <<ex, refs, inst, regd, flags, lpc, cap, child, tim, ed, bad>>
PurgeImage ==
  /\ upc = "u2" /\ upc' = "u3" /\ regd' = FALSE /\ ed' = [ed EXCEPT ![cur] = 0]
  /\ UNCHANGED <<ex, refs, inst, flags, lpc, cap, child, tim, bad>>
PurgeDrain ==
  /\ upc = "u3" /\ (tr = 0 \/ ~PurgeDrains) /\ upc' = "u4"
  /\ UNCHANGED <<ex, refs, inst, regd, flags, lpc, cap, child, tim, ed, bad>>
Held == \/ rpc = "r3" /\ red = inst
        \/ \E i \in LS : lpc[i] \in {"l7", "l8", "l9"} /\ cap[i] = inst
Dlclose ==
  /\ upc = "u4" /\ upc' = "u5" /\ refs' = refs - 1
  /\ Flag(refs = 1 /\ Held, "unmap")
  /\ UNCHANGED <<ex, inst, regd, flags, lpc, cap, child, tim, ed>>
RetireEntry ==
  /\ upc = "u5" /\ upc' = "ud"
  /\ ex' = 0 /\ pins' = 0 /\ pkl' = FALSE /\ ini' = FALSE
  /\ UNCHANGED <<refs, inst, regd, busy, lpc, cap, child, tim, ed, bad>>

(* ---- unload of the library that owns the sub-package ---- *)
xv == <<ex, refs, inst, regd, flags, lpc, cap, upc>>
ChildCloseBegin == /\ cpc = "c0" /\ cpc' = "c1" /\ exC' = 2
                   /\ UNCHANGED <<xv, pinC, regC, mapC, tim, ed, bad>>
ChildDrain == /\ cpc = "c1" /\ pinC = 0 /\ cpc' = "c2"
              /\ UNCHANGED <<xv, exC, pinC, regC, mapC, tim, ed, bad>>
ChildUnregister == /\ cpc = "c2" /\ cpc' = "c3" /\ regC' = FALSE
                   /\ UNCHANGED <<xv, exC, pinC, mapC, tim, ed, bad>>
ChildUnmap == /\ cpc = "c3" /\ cpc' = "cd" /\ exC' = 0 /\ mapC' = FALSE
              /\ Flag(\E i \in LS : lpc[i] = "l8", "child")
              /\ UNCHANGED <<xv, pinC, regC, tim, ed>>

(* ---- outer-extension reader and slab growth ---- *)
TimPin == /\ rpc = "r0" /\ rpc' = "r1" /\ tr' = 1
          /\ UNCHANGED <<xv, child, rs, red, gpc, cur, slab1, ed, bad>>
TimLoadList == /\ rpc = "r1" /\ rpc' = "r2" /\ rs' = cur
               /\ UNCHANGED <<xv, child, tr, red, gpc, cur, slab1, ed, bad>>
TimReadSlab == /\ rpc = "r2" /\ red' = ed[rs]
               /\ rpc' = (IF ed[rs] # 0 THEN "r3" ELSE "r4")
               /\ Flag(rs = 1 /\ ~slab1, "uaf")
               /\ UNCHANGED <<xv, child, tr, rs, gpc, cur, slab1, ed>>
TimDeref == /\ rpc = "r3" /\ rpc' = "r4" /\ Flag(refs = 0 \/ red # inst, "uaf")
            /\ UNCHANGED <<xv, child, tr, rs, red, gpc, cur, slab1, ed>>
TimUnpin == /\ rpc = "r4" /\ rpc' = "rd" /\ tr' = 0
            /\ UNCHANGED <<xv, child, rs, red, gpc, cur, slab1, ed, bad>>
GrowOuterSlab == /\ gpc = "g0" /\ gpc' = "g1" /\ cur' = 2
                 /\ ed' = [ed EXCEPT ![2] = ed[1]]
                 /\ UNCHANGED <<xv, child, tr, rpc, rs, red, slab1, bad>>
GrowDrain == /\ gpc = "g1" /\ (tr = 0 \/ ~GrowDrains) /\ gpc' = "g2"
             /\ UNCHANGED <<xv, child, tr, rpc, rs, red, cur, slab1, ed, bad>>
UnmapRetiredSlab == /\ gpc = "g2" /\ gpc' = "gd" /\ slab1' = FALSE
                    /\ Flag(rpc = "r2" /\ rs = 1, "slab")
                    /\ UNCHANGED <<xv, child, tr, rpc, rs, red, cur, ed>>

Step ==
  \/ \E i \in LS :
       \/ CheckCatalog(i) \/ Dlopen(i) \/ Bind(i) \/ Relookup(i) \/ InitBegin(i)
       \/ InitEnd(i) \/ Reverify(i) \/ SnapshotRoot(i) \/ SnapshotChild(i)
       \/ Unpin(i)
  \/ UnloadBegin \/ UnloadDrain \/ PurgeImage \/ PurgeDrain \/ Dlclose
  \/ RetireEntry \/ ChildCloseBegin \/ ChildDrain \/ ChildUnregister
  \/ ChildUnmap \/ TimPin \/ TimLoadList \/ TimReadSlab \/ TimDeref \/ TimUnpin
  \/ GrowOuterSlab \/ GrowDrain \/ UnmapRetiredSlab

AllDone == /\ \A i \in LS : lpc[i] = "ld"
           /\ upc = "ud" /\ cpc = "cd" /\ rpc = "rd" /\ gpc = "gd"
Next == Step \/ (AllDone /\ UNCHANGED vars)

NoUnmapWhilePinned == "unmap" \notin bad
NoChildUnmapDuringSnapshot == "child" \notin bad
RetiredSlabNotUnmappedWhileRead == "slab" \notin bad
NoFlagWriteToRetiredSlot == "slot" \notin bad
NoBindToClosingEntry == "bind" \notin bad
NoUseAfterUnmap == "uaf" \notin bad
NoLeakedHandle == AllDone => refs = (IF ex = 1 THEN 1 ELSE 0)
Progress == ~(ENABLED Step) => AllDone
=============================================================================
