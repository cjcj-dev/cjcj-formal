---------------------- MODULE DynLibMetadataLifecycle ----------------------
(* Dynamic library lifecycle of rt_loader: LoadCJLibrary, InitCJLibrary,
   FindCJSymbol, UnloadCJLibrary, TypeInfo lookups and loaderPurgeImageMetadata.

   An image and its true CJFileHeaderV2 address share one name ("guest" or
   "host"). "cell" is the address of the Darwin pointer cell
       __CJMetadataStart: .quad L_CJMetadataHeader
   which dlsym returns on Mach-O. ELF exports the header itself, and PE walks
   the section table of the HMODULE.

   One catalog entry (one basename) is modelled. Calls that return at the first
   catalog check without changing state are omitted. Each action is one
   critical section, or one step between critical sections, of
   dynamic_loader.cj / image_registry.cj / type_info_manager.cj.

   Abstractions: loaderLibraryOnLoad (register + index) is one step; RETAINED
   images (Android/OHOS only) and symbol tables are not modelled; liveness of
   the yield loops is not claimed. *)
EXTENDS Naturals

CONSTANTS
  Loaders, MaxOps,
  DerefCell,        \* dynResolveMetadataHeaderSymbol follows the Mach-O cell
  DrainSym,         \* Unload waits for DYN_L_SYM_READERS = 0
  DrainTim,         \* Purge waits for TIM_OFF_READERS = 0
  InitBlocksUnload, \* Unload refuses while DYN_L_INIT_OWNER # 0
  AtomicUnload,     \* proposed fix: unregister + purge are one step
  AllowHostAlias,   \* the opened name may resolve to a live host image
  AllowExit         \* loaderBeginProcessExit may run

VARIABLES plat, target, refs, slot, ti, entry, symPc, symImg, timPc, timImg,
          pc, meta, ops, spurious, exiting

vars == <<plat, target, refs, slot, ti, entry, symPc, symImg, timPc, timImg,
          pc, meta, ops, spurious, exiting>>
scenario == <<plat, target>>
readers  == <<symPc, symImg, timPc, timImg>>

Images == {"guest", "host"}
Valid(a) == a \in Images                    \* cjHeaderIsValid
FreeEntry == [st |-> "free", hdr |-> "none", init |-> "no"]
Pcs == {"idle", "dlopen", "resolve", "resolved", "onload", "failclose", "bind",
        "dupclose", "irun", "ipurge", "iwait", "udrain", "unreg", "purge",
        "purgewait", "udlclose", "uclear"}

(* dynMetadataHeader per platform. *)
Symbol == IF plat = "macho" THEN "cell" ELSE target
Resolved == IF Valid(Symbol) THEN Symbol
            ELSE IF DerefCell THEN target ELSE Symbol

Init ==
  /\ plat \in {"elf", "macho", "pe"}
  /\ target \in (IF AllowHostAlias THEN Images ELSE {"guest"})
  /\ refs = [guest |-> 0, host |-> 1]       \* host is linked at startup
  /\ slot = {"host"} /\ ti = {"host"}
  /\ entry = FreeEntry
  /\ symPc = "idle" /\ symImg = "none"
  /\ timPc = "idle" /\ timImg = "none"
  /\ pc = [t \in Loaders |-> "idle"]
  /\ meta = [t \in Loaders |-> "none"]
  /\ ops = [t \in Loaders |-> 0]
  /\ spurious = FALSE /\ exiting = FALSE

Goto(t, p) == pc' = [pc EXCEPT ![t] = p]
Return(t) == Goto(t, "idle") /\ meta' = [meta EXCEPT ![t] = "none"]
Begin(t) == pc[t] = "idle" /\ ops[t] < MaxOps /\ ops' = [ops EXCEPT ![t] = @ + 1]
Register(h) == slot' = slot \cup {h} /\ ti' = ti \cup {h}

(* dlclose; the last reference runs __CJ_Fini_End -> loaderLibraryUnLoad. *)
Dlclose ==
  LET fini == refs[target] = 1 /\ ~exiting /\ target \in slot
  IN /\ fini => (~DrainTim \/ timPc = "idle")
     /\ refs' = [refs EXCEPT ![target] = @ - 1]
     /\ slot' = IF fini THEN slot \ {target} ELSE slot
     /\ ti'   = IF fini THEN ti \ {target} ELSE ti

------------------------------- (* LoadCJLibrary *) -------------------------------
LoadCheck(t) ==
  /\ Begin(t) /\ entry.st = "free" /\ Goto(t, "dlopen")
  /\ UNCHANGED <<scenario, refs, slot, ti, entry, readers, meta, spurious, exiting>>

LoadDlopen(t) ==                            \* first map runs __CJ_Init_Start
  /\ pc[t] = "dlopen" /\ Goto(t, "resolve")
  /\ refs' = [refs EXCEPT ![target] = @ + 1]
  /\ IF refs[target] = 0 THEN Register(target) ELSE UNCHANGED <<slot, ti>>
  /\ UNCHANGED <<scenario, entry, readers, meta, ops, spurious, exiting>>

LoadResolve(t) ==
  /\ pc[t] = "resolve" /\ Goto(t, "resolved")
  /\ meta' = [meta EXCEPT ![t] = Resolved]
  /\ UNCHANGED <<scenario, refs, slot, ti, entry, readers, ops, spurious, exiting>>

LoadSlotCheck(t) ==                         \* loaderImageSlot(meta) == 0 ?
  /\ pc[t] = "resolved"
  /\ Goto(t, IF meta[t] \in slot THEN "bind" ELSE "onload")
  /\ UNCHANGED <<scenario, refs, slot, ti, entry, readers, meta, ops, spurious, exiting>>

LoadOnLoad(t) ==
  /\ pc[t] = "onload"
  /\ IF Valid(meta[t]) THEN Register(meta[t]) /\ Goto(t, "bind")
     ELSE UNCHANGED <<slot, ti>> /\ Goto(t, "failclose")
  /\ UNCHANGED <<scenario, refs, entry, readers, meta, ops, spurious, exiting>>

LoadFailClose(t) ==                         \* E_ARGS for a valid library
  /\ pc[t] = "failclose" /\ Dlclose /\ Return(t) /\ spurious' = TRUE
  /\ UNCHANGED <<scenario, entry, readers, ops, exiting>>

LoadBind(t) ==                              \* loaderBindLibraryImage
  /\ pc[t] = "bind" /\ entry.st # "closing"
  /\ IF meta[t] \notin slot
       THEN Register(meta[t]) /\ UNCHANGED <<entry, pc, meta>>
       ELSE /\ UNCHANGED <<slot, ti>>
            /\ IF entry.st = "free"
                 THEN entry' = [st |-> "open", hdr |-> meta[t], init |-> "no"] /\ Return(t)
                 ELSE UNCHANGED <<entry, meta>> /\ Goto(t, "dupclose")
  /\ UNCHANGED <<scenario, refs, readers, ops, spurious, exiting>>

LoadDupClose(t) ==
  /\ pc[t] = "dupclose" /\ Dlclose /\ Return(t)
  /\ UNCHANGED <<scenario, entry, readers, ops, spurious, exiting>>

------------------------------- (* InitCJLibrary *) -------------------------------
InitBegin(t) ==
  /\ Begin(t) /\ entry.st = "open" /\ entry.init = "no" /\ Goto(t, "irun")
  /\ entry' = [entry EXCEPT !.init = "busy"]
  /\ meta' = [meta EXCEPT ![t] = entry.hdr]
  /\ UNCHANGED <<scenario, refs, slot, ti, readers, spurious, exiting>>

InitOk(t) ==
  /\ pc[t] = "irun" /\ Return(t) /\ entry' = [entry EXCEPT !.init = "ok"]
  /\ UNCHANGED <<scenario, refs, slot, ti, readers, ops, spurious, exiting>>

InitFail(t) ==
  /\ pc[t] = "irun" /\ Goto(t, "ipurge")
  /\ UNCHANGED <<scenario, refs, slot, ti, entry, readers, meta, ops, spurious, exiting>>

InitPurge(t) ==
  /\ pc[t] = "ipurge" /\ Goto(t, "iwait") /\ ti' = ti \ {meta[t]}
  /\ UNCHANGED <<scenario, refs, slot, entry, readers, meta, ops, spurious, exiting>>

InitFailed(t) ==
  /\ pc[t] = "iwait" /\ (~DrainTim \/ timPc = "idle") /\ Return(t)
  /\ entry' = [entry EXCEPT !.init = "failed"]
  /\ UNCHANGED <<scenario, refs, slot, ti, readers, ops, spurious, exiting>>

------------------------------ (* UnloadCJLibrary *) ------------------------------
UnloadBegin(t) ==
  /\ Begin(t) /\ entry.st = "open" /\ (~InitBlocksUnload \/ entry.init # "busy")
  /\ Goto(t, "udrain") /\ meta' = [meta EXCEPT ![t] = entry.hdr]
  /\ entry' = [entry EXCEPT !.st = "closing"]
  /\ UNCHANGED <<scenario, refs, slot, ti, readers, spurious, exiting>>

UnloadDrain(t) ==
  /\ pc[t] = "udrain" /\ (~DrainSym \/ symPc = "idle") /\ Goto(t, "unreg")
  /\ UNCHANGED <<scenario, refs, slot, ti, entry, readers, meta, ops, spurious, exiting>>

UnloadUnregister(t) ==                      \* returns early if exiting / no slot
  /\ pc[t] = "unreg"
  /\ IF exiting \/ meta[t] \notin slot
       THEN Goto(t, "udlclose") /\ UNCHANGED <<slot, ti>>
       ELSE /\ slot' = slot \ {meta[t]}
            /\ IF AtomicUnload THEN ti' = ti \ {meta[t]} /\ Goto(t, "purgewait")
               ELSE UNCHANGED ti /\ Goto(t, "purge")
  /\ UNCHANGED <<scenario, refs, entry, readers, meta, ops, spurious, exiting>>

UnloadPurge(t) ==                           \* detach under the manager lock
  /\ pc[t] = "purge" /\ Goto(t, "purgewait") /\ ti' = ti \ {meta[t]}
  /\ UNCHANGED <<scenario, refs, slot, entry, readers, meta, ops, spurious, exiting>>

UnloadPurgeWait(t) ==
  /\ pc[t] = "purgewait" /\ (~DrainTim \/ timPc = "idle") /\ Goto(t, "udlclose")
  /\ UNCHANGED <<scenario, refs, slot, ti, entry, readers, meta, ops, spurious, exiting>>

UnloadDlclose(t) ==
  /\ pc[t] = "udlclose" /\ Dlclose /\ Goto(t, "uclear")
  /\ UNCHANGED <<scenario, entry, readers, meta, ops, spurious, exiting>>

UnloadClear(t) ==
  /\ pc[t] = "uclear" /\ Return(t) /\ entry' = FreeEntry
  /\ UNCHANGED <<scenario, refs, slot, ti, readers, ops, spurious, exiting>>

---------------------------------- (* Readers *) ----------------------------------
FindBegin ==                                \* pin under the catalog lock
  /\ symPc = "idle" /\ entry.st = "open" /\ entry.init # "failed"
  /\ symPc' = "dlsym" /\ symImg' = entry.hdr
  /\ UNCHANGED <<scenario, refs, slot, ti, entry, timPc, timImg, pc, meta, ops, spurious, exiting>>

FindEnd ==
  /\ symPc = "dlsym" /\ symPc' = "idle" /\ symImg' = "none"
  /\ UNCHANGED <<scenario, refs, slot, ti, entry, timPc, timImg, pc, meta, ops, spurious, exiting>>

LookupPin ==                                \* fetchAdd(TIM_OFF_READERS)
  /\ timPc = "idle" /\ timPc' = "pinned"
  /\ UNCHANGED <<scenario, refs, slot, ti, entry, symPc, symImg, timImg, pc, meta, ops, spurious, exiting>>

LookupFollow ==
  /\ timPc = "pinned" /\ timPc' = "hold" /\ \E h \in ti : timImg' = h
  /\ UNCHANGED <<scenario, refs, slot, ti, entry, symPc, symImg, pc, meta, ops, spurious, exiting>>

LookupEnd ==
  /\ timPc \in {"pinned", "hold"} /\ timPc' = "idle" /\ timImg' = "none"
  /\ UNCHANGED <<scenario, refs, slot, ti, entry, symPc, symImg, pc, meta, ops, spurious, exiting>>

BeginExit ==
  /\ AllowExit /\ ~exiting /\ exiting' = TRUE
  /\ UNCHANGED <<scenario, refs, slot, ti, entry, readers, pc, meta, ops, spurious>>

Next ==
  \/ \E t \in Loaders :
       \/ LoadCheck(t) \/ LoadDlopen(t) \/ LoadResolve(t) \/ LoadSlotCheck(t)
       \/ LoadOnLoad(t) \/ LoadFailClose(t) \/ LoadBind(t) \/ LoadDupClose(t)
       \/ InitBegin(t) \/ InitOk(t) \/ InitFail(t) \/ InitPurge(t) \/ InitFailed(t)
       \/ UnloadBegin(t) \/ UnloadDrain(t) \/ UnloadUnregister(t) \/ UnloadPurge(t)
       \/ UnloadPurgeWait(t) \/ UnloadDlclose(t) \/ UnloadClear(t)
  \/ FindBegin \/ FindEnd \/ LookupPin \/ LookupFollow \/ LookupEnd \/ BeginExit

Spec == Init /\ [][Next]_vars

-------------------------------- (* Invariants *) --------------------------------
TypeOK ==
  /\ refs \in [Images -> 0..4] /\ slot \subseteq Images /\ ti \subseteq Images
  /\ entry \in [st : {"free", "open", "closing"}, hdr : Images \cup {"none"},
                init : {"no", "busy", "ok", "failed"}]
  /\ pc \in [Loaders -> Pcs] /\ meta \in [Loaders -> Images \cup {"none", "cell"}]
  /\ ops \in [Loaders -> 0..MaxOps]

(* dynMetadataHeader returns the header __CJ_Init_Start registered. Stated on
   the resolved value: the buggy path never reaches a loaded state. *)
LoadedImageMatchesRegisteredHeader ==
  \A t \in Loaders : pc[t] = "resolved" => meta[t] = target

NoSpuriousDlclose == ~spurious

RegisteredImageMapped == \A h \in slot \cup ti : refs[h] > 0
SymReaderQuiescence == symPc = "dlsym" => refs[symImg] > 0
TypeInfoReaderQuiescence == timPc = "hold" => refs[timImg] > 0
InitImageMapped == \A t \in Loaders : pc[t] = "irun" => refs[meta[t]] > 0
HostTypeInfoNeverPurged == refs["host"] > 0 => "host" \in slot /\ "host" \in ti

(* A usable open library keeps its slot and TypeInfo. *)
OpenLibraryIndexed ==
  entry.st = "open" /\ entry.init \in {"no", "ok"} =>
    entry.hdr \in slot /\ entry.hdr \in ti
=============================================================================
