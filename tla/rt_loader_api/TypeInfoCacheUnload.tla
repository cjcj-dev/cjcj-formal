------------------------ MODULE TypeInfoCacheUnload ------------------------
(* TypeInfo lookup cache, generic fast map and growable extension slab racing
   with image unload. Source: cjcj-runtime e319d3de, packages/rt_loader/src.

   kind[r] selects the path of reader r. "dispatch" is
   loaderGetMTableAndOuterTI, timDispatchMiss
   (READERS pin, then epoch, then slab lookup, then timRemember).
   "generic" is loaderGetOrCreateTypeInfo, timGenericMiss
   (epoch, generation, probe, generation recheck, locked insert). It takes no
   READERS pin: generic TypeInfos live in the loader arena, not in an image.

   "tab" is the slab at TIM_OFF_EXT_LIST, which grows under lock-free readers
   (timGrowOuterLocked / timReleaseRetiredOuterSlabs). "fast" is the generic
   fast map: at this commit it has a fixed capacity and is cleared in place;
   the header of type_info_fast_map.cj leaves resizing to the C++ owner.

   Abstractions: one image, one representative slot per cache, sequentially
   consistent memory, one operation per actor. The PC-list protocol in
   image_registry.cj (publishPcList / findPcSlow) is NOT modelled here. *)
EXTENDS Naturals, FiniteSets

CONSTANTS PurgeDrains, PinReaders, StampSampledEpoch, InvalidateAfterClear,
          GrowHoldsLock, CopyBeforePublish, GrowDrains, HitPins

VARIABLES epoch, gen, img, lock, readers, invalidated,
          tab, active, freed, fast, stamp, val,
          kind, pc, re, rg, rt, res, late, bad,
          ppc, gpc, reg

Threads == 1..2
Kinds == {"dispatch", "generic"}
Busy == 1
rv == <<pc, re, rg, rt, res, late, bad>>
cv == <<stamp, val>>
tv == <<tab, active, freed, fast>>
mv == <<epoch, gen, img, lock, readers, invalidated>>
wv == <<ppc, gpc, reg>>
vars == <<kind, mv, tv, cv, rv, wv>>

B(x) == IF x THEN 1 ELSE 0

Init ==
  /\ epoch = 2 /\ gen = 1 /\ img = "live" /\ lock = "none"
  /\ readers = 0 /\ invalidated = FALSE
  /\ tab = [i \in 1..2 |-> IF i = 1 THEN {"img"} ELSE {}]
  /\ active = 1 /\ freed = [i \in 1..2 |-> FALSE] /\ fast = "none"
  /\ kind \in [Threads -> Kinds]
  /\ stamp = [k \in Kinds |-> 0] /\ val = [k \in Kinds |-> "none"]
  /\ pc = [r \in Threads |-> "idle"]
  /\ re = [r \in Threads |-> 0] /\ rg = [r \in Threads |-> 0]
  /\ rt = [r \in Threads |-> 1] /\ res = [r \in Threads |-> "none"]
  /\ late = [r \in Threads |-> FALSE] /\ bad = [r \in Threads |-> FALSE]
  /\ ppc = "idle" /\ gpc = "idle" /\ reg = FALSE

(* ---- cache hit path: the slot is validated against the SAMPLED epoch ---- *)
Start(r) ==
  /\ pc[r] = "idle"
  /\ readers' = readers + B(HitPins /\ kind[r] = "dispatch")
  /\ re' = [re EXCEPT ![r] = epoch]
  /\ late' = [late EXCEPT ![r] = invalidated]
  /\ pc' = [pc EXCEPT ![r] = "hit"]
  /\ UNCHANGED <<kind, epoch, gen, img, lock, invalidated, tv, cv, rg, rt, res, bad, wv>>

Hit(r) ==
  /\ pc[r] = "hit"
  /\ LET ok == stamp[kind[r]] = re[r] /\ val[kind[r]] = "img" IN
       /\ res' = [res EXCEPT ![r] = IF ok THEN "img" ELSE "none"]
       /\ pc' = [pc EXCEPT ![r] = IF ok THEN "recheck" ELSE "miss"]
       /\ readers' = readers - B(~ok /\ HitPins /\ kind[r] = "dispatch")
  /\ UNCHANGED <<kind, epoch, gen, img, lock, invalidated, tv, cv, re, rg, rt, late, bad, wv>>

Recheck(r) ==
  /\ pc[r] = "recheck"
  /\ LET ok == stamp[kind[r]] = re[r] IN
       /\ res' = [res EXCEPT ![r] = IF ok THEN "img" ELSE "none"]
       /\ pc' = [pc EXCEPT ![r] = IF ok THEN "done" ELSE "miss"]
       /\ bad' = [bad EXCEPT ![r] = ok /\ kind[r] = "dispatch" /\ img = "unmapped"]
  /\ readers' = readers - B(HitPins /\ kind[r] = "dispatch")
  /\ UNCHANGED <<kind, epoch, gen, img, lock, invalidated, tv, cv, re, rg, rt, late, wv>>

(* ---- dispatch miss ---- *)
MissPin(r) ==
  /\ kind[r] = "dispatch" /\ pc[r] = "miss"
  /\ readers' = readers + B(PinReaders)
  /\ pc' = [pc EXCEPT ![r] = "epoch"]
  /\ UNCHANGED <<kind, epoch, gen, img, lock, invalidated, tv, cv, re, rg, rt, res, late, bad, wv>>

MissEpoch(r) ==
  /\ pc[r] = "epoch"
  /\ re' = [re EXCEPT ![r] = epoch]
  /\ pc' = [pc EXCEPT ![r] = "load"]
  /\ UNCHANGED <<kind, mv, tv, cv, rg, rt, res, late, bad, wv>>

MissLoadTable(r) ==
  /\ pc[r] = "load"
  /\ rt' = [rt EXCEPT ![r] = active]
  /\ pc' = [pc EXCEPT ![r] = "probe"]
  /\ UNCHANGED <<kind, mv, tv, cv, re, rg, res, late, bad, wv>>

MissProbe(r) ==
  /\ pc[r] = "probe"
  /\ LET found == "img" \in tab[rt[r]] IN
       /\ res' = [res EXCEPT ![r] = IF found THEN "img" ELSE "none"]
       /\ pc' = [pc EXCEPT ![r] = IF found THEN "fill" ELSE "unpin"]
  /\ UNCHANGED <<kind, mv, tv, cv, re, rg, rt, late, bad, wv>>

(* ---- generic miss ---- *)
GenEpoch(r) ==
  /\ kind[r] = "generic" /\ pc[r] = "miss"
  /\ re' = [re EXCEPT ![r] = epoch]
  /\ pc' = [pc EXCEPT ![r] = "gen"]
  /\ UNCHANGED <<kind, mv, tv, cv, rg, rt, res, late, bad, wv>>

GenSample(r) ==
  /\ pc[r] = "gen"
  /\ rg' = [rg EXCEPT ![r] = gen]
  /\ pc' = [pc EXCEPT ![r] = "gprobe"]
  /\ UNCHANGED <<kind, mv, tv, cv, re, rt, res, late, bad, wv>>

GenProbe(r) ==
  /\ pc[r] = "gprobe"
  /\ res' = [res EXCEPT ![r] = fast]
  /\ pc' = [pc EXCEPT ![r] = "gcheck"]
  /\ UNCHANGED <<kind, mv, tv, cv, re, rg, rt, late, bad, wv>>

GenCheck(r) ==
  /\ pc[r] = "gcheck"
  /\ LET ok == res[r] = "img" /\ gen = rg[r] IN
       /\ res' = [res EXCEPT ![r] = IF ok THEN "img" ELSE "none"]
       /\ pc' = [pc EXCEPT ![r] = IF ok THEN "fill" ELSE "insert"]
  /\ UNCHANGED <<kind, mv, tv, cv, re, rg, rt, late, bad, wv>>

GenInsert(r) ==
  /\ pc[r] = "insert" /\ lock = "none"
  /\ LET ok == img = "live" IN
       /\ fast' = IF ok THEN "img" ELSE fast
       /\ res' = [res EXCEPT ![r] = IF ok THEN "img" ELSE "none"]
       /\ pc' = [pc EXCEPT ![r] = IF ok THEN "fill" ELSE "unpin"]
  /\ UNCHANGED <<kind, mv, tab, active, freed, cv, re, rg, rt, late, bad, wv>>

(* ---- timRemember / timCacheFill: claim, then publish the sampled epoch ---- *)
FillClaim(r) ==
  /\ pc[r] = "fill"
  /\ LET ok == /\ stamp[kind[r]] # Busy /\ stamp[kind[r]] < re[r]
               /\ (kind[r] = "dispatch" => epoch = re[r]) IN
       /\ stamp' = IF ok THEN [stamp EXCEPT ![kind[r]] = Busy] ELSE stamp
       /\ pc' = [pc EXCEPT ![r] = IF ok THEN "publish" ELSE "unpin"]
  /\ UNCHANGED <<kind, mv, tv, val, re, rg, rt, res, late, bad, wv>>

FillPublish(r) ==
  /\ pc[r] = "publish"
  /\ val' = [val EXCEPT ![kind[r]] = res[r]]
  /\ stamp' = [stamp EXCEPT ![kind[r]] =
                 IF StampSampledEpoch THEN re[r] ELSE epoch]
  /\ pc' = [pc EXCEPT ![r] = "unpin"]
  /\ UNCHANGED <<kind, mv, tv, re, rg, rt, res, late, bad, wv>>

Unpin(r) ==
  /\ pc[r] = "unpin"
  /\ readers' = readers - B(PinReaders /\ kind[r] = "dispatch")
  /\ pc' = [pc EXCEPT ![r] = "done"]
  /\ UNCHANGED <<kind, epoch, gen, img, lock, invalidated, tv, cv, re, rg, rt, res, late, bad, wv>>

(* ---- loaderPurgeImageMetadata, then dlclose ---- *)
PurgeLock ==
  /\ ppc = "idle" /\ lock = "none"
  /\ lock' = "purge" /\ ppc' = "clear"
  /\ epoch' = epoch + B(~InvalidateAfterClear)
  /\ UNCHANGED <<kind, gen, img, readers, invalidated, tv, cv, rv, gpc, reg>>

PurgeClear ==
  /\ ppc = "clear"
  /\ tab' = [tab EXCEPT ![active] = @ \ {"img"}]
  /\ fast' = "none" /\ img' = "detached" /\ ppc' = "gen"
  /\ UNCHANGED <<kind, epoch, gen, lock, readers, invalidated, active, freed, cv, rv, gpc, reg>>

PurgeGeneration ==
  /\ ppc = "gen"
  /\ gen' = gen + 1 /\ ppc' = "inv"
  /\ UNCHANGED <<kind, epoch, img, lock, readers, invalidated, tv, cv, rv, gpc, reg>>

PurgeInvalidate ==
  /\ ppc = "inv"
  /\ epoch' = epoch + B(InvalidateAfterClear)
  /\ invalidated' = TRUE /\ lock' = "none" /\ ppc' = "drain"
  /\ UNCHANGED <<kind, gen, img, readers, tv, cv, rv, gpc, reg>>

PurgeUnmap ==
  /\ ppc = "drain" /\ (PurgeDrains => readers = 0)
  /\ img' = "unmapped" /\ ppc' = "done"
  /\ UNCHANGED <<kind, epoch, gen, lock, readers, invalidated, tv, cv, rv, gpc, reg>>

(* ---- timGrowOuterLocked, then timReleaseRetiredOuterSlabs ---- *)
GrowLock ==
  /\ gpc = "idle" /\ (GrowHoldsLock => lock = "none")
  /\ lock' = IF GrowHoldsLock THEN "grow" ELSE lock
  /\ gpc' = "copy"
  /\ UNCHANGED <<kind, epoch, gen, img, readers, invalidated, tv, cv, rv, ppc, reg>>

GrowCopy ==
  /\ gpc = "copy"
  /\ tab' = IF CopyBeforePublish THEN [tab EXCEPT ![2] = tab[1]] ELSE tab
  /\ active' = IF CopyBeforePublish THEN active ELSE 2
  /\ gpc' = "pub"
  /\ UNCHANGED <<kind, mv, freed, fast, cv, rv, ppc, reg>>

GrowPublish ==
  /\ gpc = "pub"
  /\ tab' = [tab EXCEPT ![2] =
       (IF CopyBeforePublish THEN tab[2] ELSE tab[1]) \cup {"grown"}]
  /\ active' = 2 /\ epoch' = epoch + 1
  /\ lock' = IF GrowHoldsLock THEN "none" ELSE lock
  /\ gpc' = "drain"
  /\ UNCHANGED <<kind, gen, img, readers, invalidated, freed, fast, cv, rv, ppc, reg>>

GrowRelease ==
  /\ gpc = "drain" /\ (GrowDrains => readers = 0)
  /\ freed' = [freed EXCEPT ![1] = TRUE] /\ gpc' = "done"
  /\ UNCHANGED <<kind, mv, tab, active, fast, cv, rv, ppc, reg>>

(* loaderTimRegisterOuterExtension by another image: insert under the lock. *)
Register ==
  /\ ~reg /\ lock = "none"
  /\ tab' = [tab EXCEPT ![active] = @ \cup {"late"}]
  /\ reg' = TRUE /\ epoch' = epoch + 1
  /\ UNCHANGED <<kind, gen, img, lock, readers, invalidated, active, freed, fast, cv, rv, ppc, gpc>>

Next ==
  \/ \E r \in Threads :
       \/ Start(r) \/ Hit(r) \/ Recheck(r) \/ MissPin(r) \/ MissEpoch(r)
       \/ MissLoadTable(r) \/ MissProbe(r) \/ GenEpoch(r) \/ GenSample(r)
       \/ GenProbe(r) \/ GenCheck(r) \/ GenInsert(r) \/ FillClaim(r)
       \/ FillPublish(r) \/ Unpin(r)
  \/ PurgeLock \/ PurgeClear \/ PurgeGeneration \/ PurgeInvalidate \/ PurgeUnmap
  \/ GrowLock \/ GrowCopy \/ GrowPublish \/ GrowRelease \/ Register

Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ epoch \in 2..5 /\ gen \in 1..2 /\ readers \in 0..2 /\ active \in 1..2
  /\ img \in {"live", "detached", "unmapped"} /\ stamp \in [Kinds -> 0..5]

(* A lookup that begins after the purge invalidated the caches never returns
   the unloaded image's TypeInfo. Overlapping lookups may linearize earlier. *)
NoStaleTypeInfo ==
  \A r \in Threads : (pc[r] = "done" /\ late[r]) => res[r] # "img"

(* The dispatch miss dereferences image metadata only while it is mapped. *)
NoUseAfterUnmap ==
  \A r \in Threads :
    (/\ kind[r] = "dispatch" /\ res[r] = "img"
     /\ pc[r] \in {"fill", "publish", "unpin"}) => img # "unmapped"

NoRetiredTableUse == \A r \in Threads : pc[r] = "probe" => ~freed[rt[r]]

NoLostEntry ==
  /\ img = "live" => "img" \in tab[active]
  /\ reg => "late" \in tab[active]
  /\ gpc \in {"drain", "done"} => "grown" \in tab[active]

(* Probe only, not in the cfg: HEAD (HitPins = FALSE) violates it. An
   overlapping hit can hand out an image pointer after the image is unmapped. *)
StrictReturnResident == \A r \in Threads : ~bad[r]
=============================================================================
