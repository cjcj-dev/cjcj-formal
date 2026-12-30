------------------------- MODULE ZgcRemsetBarrier -------------------------
(* Store barrier and double-buffered remembered set of rt_zgc_cycle, racing  *)
(* with young collections. "f" is a field of an object promoted in cycle     *)
(* PromoteCycle, "g" a field of an old object; both bits share one word.     *)
(* A colour is <<m, p, both>>: the young mark/remembered epoch (they flip    *)
(* together), the young remap epoch, and "both remembered bits set", which   *)
(* is never store-good. Epochs are one bit, so a colour recurs after two     *)
(* young cycles. Pauses need every mutator outside a barrier.                *)
(*                                                                           *)
(* RecolorAtPromotion = TRUE is the repaired protocol. HEAD e319d3de behaves *)
(* as FALSE and violates NoMissedRemsetRef: see [FIND] in the BFS script.    *)
EXTENDS Naturals

CONSTANTS Mutators, MaxCycles, PromoteCycle, AtomicBitSet, FlushBeforeFlip,
          ForceStoreBad, RecolorAtPromotion

VARIABLES markP, remapP,   \* colour epochs; markP also selects the current bitmap
          cycle, gpc,      \* young cycle number and collector program counter
          map, ghost,      \* the two bitmap words; every bit set since the last flip
          atStart,         \* old-to-young slots at Mark Start
          bits, fld, tgt,  \* scan worker: loaded word, field, loaded target
          val, col, fOld,  \* slot targets ("Y"oung/"O"ld), colours, f is promoted
          mpc, buf, tmp    \* mutator pc, store buffer, non-atomic RMW temporary

vars == <<markP, remapP, cycle, gpc, map, ghost, atStart, bits, fld, tgt,
          val, col, fOld, mpc, buf, tmp>>
gcv  == <<markP, remapP, cycle, gpc, atStart, bits, fld, tgt, fOld>>

Slots     == {"f", "g"}
Prev      == 1 - markP
IsOld(s)  == s = "g" \/ fOld
Both      == <<0, remapP, TRUE>>
Good      == <<markP, remapP, FALSE>>
Safe      == \A m \in Mutators : mpc[m] = "idle"
Buffered  == UNION {buf[m] : m \in Mutators}
Flushed   == {s \in Buffered : IsOld(s)}
NoBuf     == [m \in Mutators |-> {}]
StorePc(s) == IF s = "f" THEN "storef" ELSE "storeg"
RmwPc(s)   == IF s = "f" THEN "rmwf" ELSE "rmwg"

Init ==
  /\ markP = 0 /\ remapP = 0 /\ cycle = 0 /\ gpc = "idle"
  /\ map = [i \in 0..1 |-> {}] /\ ghost = {} /\ atStart = {}
  /\ bits = {} /\ fld = "f" /\ tgt = "O"
  /\ val = [s \in Slots |-> "O"]
  /\ col = [s \in Slots |-> <<0, 0, s = "g">>]
  /\ fOld = FALSE
  /\ mpc = [m \in Mutators |-> "idle"] /\ buf = NoBuf /\ tmp = NoBuf

(* zPreStore: a store-good previous value skips the buffer push.             *)
MCheck(m, s) ==
  /\ mpc[m] = "idle"
  /\ mpc' = [mpc EXCEPT ![m] = StorePc(s)]
  /\ buf' = IF col[s] = Good THEN buf ELSE [buf EXCEPT ![m] = @ \cup {s}]
  /\ UNCHANGED <<gcv, map, ghost, val, col, tmp>>

(* zStoreColored *)
MStore(m, s, v) ==
  /\ mpc[m] = StorePc(s)
  /\ val' = [val EXCEPT ![s] = v]
  /\ col' = [col EXCEPT ![s] = Good]
  /\ mpc' = [mpc EXCEPT ![m] = "idle"]
  /\ UNCHANGED <<gcv, map, ghost, buf, tmp>>

(* zLoadBarrier: healing a load-bad slot sets both remembered bits.          *)
MLoad(m, s) ==
  /\ mpc[m] = "idle" /\ col[s][2] # remapP
  /\ col' = [col EXCEPT ![s] = Both]
  /\ UNCHANGED <<gcv, map, ghost, val, mpc, buf, tmp>>

(* zMutatorFlush by the owner, one entry at a time; zBitSet is a CAS loop.   *)
MFlush(m, s) ==
  /\ AtomicBitSet /\ mpc[m] = "idle" /\ s \in buf[m]
  /\ buf' = [buf EXCEPT ![m] = @ \ {s}]
  /\ IF IsOld(s) THEN /\ map' = [map EXCEPT ![markP] = @ \cup {s}]
                      /\ ghost' = ghost \cup {s}
                 ELSE UNCHANGED <<map, ghost>>
  /\ UNCHANGED <<gcv, val, col, mpc, tmp>>

MFlushRead(m, s) ==
  /\ ~AtomicBitSet /\ mpc[m] = "idle" /\ s \in buf[m] /\ IsOld(s)
  /\ mpc' = [mpc EXCEPT ![m] = RmwPc(s)]
  /\ tmp' = [tmp EXCEPT ![m] = map[markP]]
  /\ UNCHANGED <<gcv, map, ghost, val, col, buf>>

MFlushWrite(m, s) ==
  /\ mpc[m] = RmwPc(s)
  /\ map' = [map EXCEPT ![markP] = tmp[m] \cup {s}]
  /\ ghost' = ghost \cup {s}
  /\ tmp' = [tmp EXCEPT ![m] = {}]
  /\ buf' = [buf EXCEPT ![m] = @ \ {s}]
  /\ mpc' = [mpc EXCEPT ![m] = "idle"]
  /\ UNCHANGED <<gcv, val, col>>

(* zPauseMarkStart: zPauseBegin flushes every buffer, then zRemsetFlip.      *)
MarkStart ==
  /\ gpc = "idle" /\ cycle < MaxCycles /\ Safe
  /\ markP' = Prev /\ cycle' = cycle + 1 /\ gpc' = "scanload"
  /\ atStart' = {s \in Slots : IsOld(s) /\ val[s] = "Y"}
  /\ buf' = NoBuf
  /\ IF FlushBeforeFlip
       THEN map' = [map EXCEPT ![markP] = @ \cup Flushed] /\ ghost' = {}
       ELSE map' = [map EXCEPT ![Prev] = @ \cup Flushed] /\ ghost' = Flushed
  /\ UNCHANGED <<remapP, bits, fld, tgt, val, col, fOld, mpc, tmp>>

(* zRemsetScanPage: plain load, then plain store of zero, on `previous`.     *)
ScanLoad ==
  /\ gpc = "scanload" /\ gpc' = "scanclear"
  /\ bits' = map[Prev] /\ atStart' = {}
  /\ UNCHANGED <<markP, remapP, cycle, map, ghost, fld, tgt, val, col, fOld, mpc, buf, tmp>>

ScanClear ==
  /\ gpc = "scanclear" /\ gpc' = "scanfield"
  /\ map' = [map EXCEPT ![Prev] = {}]
  /\ UNCHANGED <<markP, remapP, cycle, ghost, atStart, bits, fld, tgt, val, col, fOld, mpc, buf, tmp>>

ScanDone ==
  /\ gpc = "scanfield" /\ bits = {} /\ gpc' = "markend"
  /\ UNCHANGED <<markP, remapP, cycle, map, ghost, atStart, bits, fld, tgt, val, col, fOld, mpc, buf, tmp>>

(* zScanRememberedField: zMarkField loads (and heals) the slot ...           *)
ScanMark(s) ==
  /\ gpc = "scanfield" /\ s \in bits /\ gpc' = "scanact"
  /\ fld' = s /\ tgt' = val[s]
  /\ col' = IF col[s][2] = remapP THEN col ELSE [col EXCEPT ![s] = Both]
  /\ UNCHANGED <<markP, remapP, cycle, map, ghost, atStart, bits, val, fOld, mpc, buf, tmp>>

(* ... then re-remembers a young target or forces the slot store-bad.        *)
ScanAct ==
  /\ gpc = "scanact" /\ gpc' = "scanfield"
  /\ bits' = bits \ {fld} /\ fld' = "f" /\ tgt' = "O"
  /\ IF tgt = "Y"
       THEN /\ map' = [map EXCEPT ![markP] = @ \cup {fld}]
            /\ ghost' = ghost \cup {fld} /\ col' = col
       ELSE /\ UNCHANGED <<map, ghost>>
            /\ col' = IF ForceStoreBad THEN [col EXCEPT ![fld] = <<0, @[2], TRUE>>] ELSE col
  /\ UNCHANGED <<markP, remapP, cycle, atStart, val, fOld, mpc, tmp, buf>>

MarkEnd ==
  /\ gpc = "markend" /\ Safe /\ gpc' = "prepare"
  /\ map' = [map EXCEPT ![markP] = @ \cup Flushed]
  /\ ghost' = ghost \cup Flushed /\ buf' = NoBuf
  /\ UNCHANGED <<markP, remapP, cycle, atStart, bits, fld, tgt, val, col, fOld, mpc, tmp>>

(* zPreparePromotion: runs in zSelectRelocationSet, concurrently.            *)
Prepare ==
  /\ gpc = "prepare" /\ gpc' = "relstart"
  /\ col' = IF cycle = PromoteCycle THEN [col EXCEPT !["f"] = Both] ELSE col
  /\ UNCHANGED <<markP, remapP, cycle, map, ghost, atStart, bits, fld, tgt, val, fOld, mpc, buf, tmp>>

(* zPauseRelocateStart: flush while f is still young, then flip and age.     *)
RelocStart ==
  /\ gpc = "relstart" /\ Safe /\ gpc' = "promo"
  /\ map' = [map EXCEPT ![markP] = @ \cup Flushed]
  /\ ghost' = ghost \cup Flushed /\ buf' = NoBuf
  /\ remapP' = 1 - remapP
  /\ fOld' = (fOld \/ cycle = PromoteCycle)
  /\ UNCHANGED <<markP, cycle, atStart, bits, fld, tgt, val, col, mpc, tmp>>

(* zRememberPromotedFields, concurrent with mutators.                        *)
PromoFields ==
  /\ gpc = "promo" /\ gpc' = "idle"
  /\ IF cycle = PromoteCycle /\ val["f"] = "Y"
       THEN map' = [map EXCEPT ![markP] = @ \cup {"f"}] /\ ghost' = ghost \cup {"f"}
       ELSE UNCHANGED <<map, ghost>>
  /\ col' = IF cycle = PromoteCycle /\ val["f"] # "Y" /\ RecolorAtPromotion
              THEN [col EXCEPT !["f"] = <<0, @[2], TRUE>>] ELSE col
  /\ UNCHANGED <<markP, remapP, cycle, atStart, bits, fld, tgt, val, fOld, mpc, buf, tmp>>

Next ==
  \/ \E m \in Mutators, s \in Slots :
       \/ MCheck(m, s) \/ MLoad(m, s) \/ MFlush(m, s)
       \/ MFlushRead(m, s) \/ MFlushWrite(m, s)
       \/ \E v \in {"Y", "O"} : MStore(m, s, v)
  \/ MarkStart \/ ScanLoad \/ ScanClear \/ ScanDone \/ ScanAct
  \/ \E s \in Slots : ScanMark(s)
  \/ MarkEnd \/ Prepare \/ RelocStart \/ PromoFields

Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ markP \in 0..1 /\ remapP \in 0..1 /\ cycle \in 0..MaxCycles
  /\ gpc \in {"idle", "scanload", "scanclear", "scanfield", "scanact",
              "markend", "prepare", "relstart", "promo"}
  /\ map \in [0..1 -> SUBSET Slots] /\ ghost \subseteq Slots
  /\ atStart \subseteq Slots /\ bits \subseteq Slots
  /\ fld \in Slots /\ tgt \in {"Y", "O"} /\ val \in [Slots -> {"Y", "O"}]
  /\ col \in [Slots -> (0..1) \X (0..1) \X BOOLEAN] /\ fOld \in BOOLEAN
  /\ mpc \in [Mutators -> {"idle", "storef", "storeg", "rmwf", "rmwg"}]
  /\ buf \in [Mutators -> SUBSET Slots] /\ tmp \in [Mutators -> SUBSET Slots]

(* No bit is lost or resurrected: the current word is exactly the bits set   *)
(* since the flip (so the scan also handed back a fully cleared buffer).     *)
NoBitmapWordCorruption == map[markP] = ghost

(* Every old-to-young edge present at Mark Start is in the scanned buffer,   *)
(* and every current one is recorded or still owned by a pending recorder.   *)
NoMissedRemsetRef ==
  /\ gpc = "scanload" => atStart \subseteq map[Prev]
  /\ \A s \in Slots : (IsOld(s) /\ val[s] = "Y") =>
       \/ s \in map[markP] \/ s \in bits \/ s \in Buffered
       \/ gpc = "scanload" /\ s \in map[Prev]
       \/ gpc = "promo" /\ s = "f" /\ cycle = PromoteCycle
=============================================================================
