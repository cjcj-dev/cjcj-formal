------------------------- MODULE HpackDynamicTable -------------------------
(***************************************************************************)
(* HPACK decoder dynamic table of cangjie-stdx (HEAD 1d65f0de):            *)
(* HeaderTable.insert / reduceSizeTo / growRing / get / headerTableSize    *)
(* (hpack_header_table.cj) driven by Decoder.decode (hpack_decoder.cj).    *)
(*                                                                         *)
(* The implementation state (ring, cap, inserted, evicted, currentSize,    *)
(* maxSize) runs in lockstep with a reference table written directly from  *)
(* RFC 7541 section 4 (table, refMax). rfcError says whether the RFC       *)
(* requires a decoding error for the instructions seen so far.             *)
(*                                                                         *)
(* All flags TRUE is the fixed protocol checked by the .cfg.               *)
(*   LimitWaitsForAck        a local SETTINGS_HEADER_TABLE_SIZE below 4096 *)
(*                           binds the peer only once it is ACKed; HEAD    *)
(*                           applies it at startup       [FIND HPACK-1]    *)
(*   UpdateRequiredAfterAck  after an ACKed reduction the next block must  *)
(*                           start with a size update (RFC 9113 4.3.1);    *)
(*                           HEAD does not check         [FIND HPACK-2]    *)
(* The remaining flags hold at HEAD; FALSE is a negative control.          *)
(* InitRing is 2 here and 16 in the source, to reach growth and wrap.      *)
(***************************************************************************)
EXTENDS Integers, Sequences

CONSTANTS Payloads, SizeUpdates, InitialMax, Limit, InitRing, MaxInserts,
          LimitWaitsForAck, UpdateRequiredAfterAck, EvictBeforeInsert,
          OversizedClears, EvictOnShrink, ChargeOverhead, StrictIndexBound,
          RehashOnGrow, BoundSizeUpdate

VARIABLES ring, cap, inserted, evicted, currentSize, maxSize, nextId,
          table, refMax, acked, needUpdate, atStart, lastInsert, status,
          rfcError

impl == <<ring, cap, inserted, evicted, currentSize, maxSize>>
vars == <<ring, cap, inserted, evicted, currentSize, maxSize, nextId, table,
          refMax, acked, needUpdate, atStart, lastInsert, status, rfcError>>

Overhead == 32
FirstDynamic == 62
Indexes == {0, 1, 61} \cup (FirstDynamic..(FirstDynamic + MaxInserts))
Empty == [id |-> 0, pl |-> 0]
Count == inserted - evicted

(* ---- implementation: hpack_header_table.cj ---- *)
RECURSIVE Reduce(_, _, _, _)
Reduce(r, ev, sz, lim) ==
  IF sz > lim /\ ev < inserted
  THEN LET s == ev % cap
           dec == r[s].pl + (IF ChargeOverhead THEN Overhead ELSE 0)
       IN Reduce([r EXCEPT ![s] = Empty], ev + 1, sz - dec, lim)
  ELSE [ring |-> r, evicted |-> ev, size |-> sz]

Grow(r, ev) ==
  [s \in 0..(2 * cap - 1) |->
     IF RehashOnGrow
     THEN IF \E o \in ev..(inserted - 1) : o % (2 * cap) = s
          THEN r[(CHOOSE o \in ev..(inserted - 1) : o % (2 * cap) = s) % cap]
          ELSE Empty
     ELSE IF s < cap THEN r[s] ELSE Empty]

ImplIndexOk(i) ==
  \/ i > 0 /\ i < FirstDynamic
  \/ /\ i - FirstDynamic >= 0
     /\ IF StrictIndexBound THEN i - FirstDynamic < Count
                            ELSE i - FirstDynamic <= Count

(* ---- reference: RFC 7541 sections 2.3.2, 4.1 - 4.4 ---- *)
RECURSIVE RefSize(_)
RefSize(t) == IF Len(t) = 0 THEN 0
              ELSE Head(t).pl + Overhead + RefSize(Tail(t))

RECURSIVE Trim(_, _)
Trim(t, lim) == IF Len(t) = 0 THEN t
                ELSE IF RefSize(t) <= lim THEN t
                ELSE Trim(SubSeq(t, 1, Len(t) - 1), lim)

RefInsert(e) == IF e.pl + Overhead > refMax THEN <<>>
                ELSE <<e>> \o Trim(table, refMax - e.pl - Overhead)

RefIndexOk(i) == i \in 1..(FirstDynamic - 1 + Len(table))

(* ---- transitions ---- *)
Init ==
  /\ ring = [s \in 0..(InitRing - 1) |-> Empty]
  /\ cap = InitRing /\ inserted = 0 /\ evicted = 0 /\ currentSize = 0
  /\ maxSize = (IF LimitWaitsForAck THEN InitialMax ELSE Limit)
  /\ nextId = 1 /\ table = <<>> /\ refMax = InitialMax
  /\ acked = FALSE /\ needUpdate = FALSE /\ atStart = TRUE
  /\ lastInsert = "none" /\ status = "ok" /\ rfcError = FALSE

Reject(rfc) ==
  /\ status' = "error" /\ rfcError' = rfc /\ lastInsert' = "none"
  /\ UNCHANGED <<impl, nextId, table, refMax, acked, needUpdate, atStart>>

MissingUpdate == UpdateRequiredAfterAck /\ needUpdate

(* Literal with incremental indexing: Decoder.decode -> HeaderTable.insert *)
Insert(p) ==
  /\ status = "ok" /\ nextId <= MaxInserts
  /\ IF MissingUpdate THEN Reject(TRUE)
     ELSE
       LET e == [id |-> nextId, pl |-> p]
           sz == p + Overhead
       IN /\ IF sz > maxSize
             THEN LET red == IF OversizedClears
                             THEN Reduce(ring, evicted, currentSize, 0)
                             ELSE [ring |-> ring, evicted |-> evicted,
                                   size |-> currentSize]
                  IN /\ ring' = red.ring /\ evicted' = red.evicted
                     /\ currentSize' = red.size
                     /\ lastInsert' = "oversized"
                     /\ UNCHANGED <<cap, inserted>>
             ELSE LET red == IF EvictBeforeInsert
                             THEN Reduce(ring, evicted, currentSize,
                                         maxSize - sz)
                             ELSE [ring |-> ring, evicted |-> evicted,
                                   size |-> currentSize]
                      full == inserted - red.evicted = cap
                      c2 == IF full THEN 2 * cap ELSE cap
                      r2 == IF full THEN Grow(red.ring, red.evicted)
                                    ELSE red.ring
                  IN /\ ring' = [r2 EXCEPT ![inserted % c2] = e]
                     /\ cap' = c2 /\ evicted' = red.evicted
                     /\ inserted' = inserted + 1
                     /\ currentSize' = red.size + sz
                     /\ lastInsert' = "stored"
          /\ nextId' = nextId + 1 /\ table' = RefInsert(e)
          /\ atStart' = FALSE /\ rfcError' = needUpdate
          /\ UNCHANGED <<maxSize, refMax, acked, needUpdate, status>>

(* Indexed field: Decoder.decode -> HeaderTable.get *)
Indexed(i) ==
  /\ status = "ok"
  /\ IF MissingUpdate \/ ~ImplIndexOk(i)
     THEN Reject(needUpdate \/ ~RefIndexOk(i))
     ELSE /\ atStart' = FALSE /\ lastInsert' = "none"
          /\ rfcError' = (needUpdate \/ ~RefIndexOk(i))
          /\ UNCHANGED <<impl, nextId, table, refMax, acked, needUpdate,
                         status>>

(* Dynamic table size update: Decoder.updateDynamicTableSize *)
SizeUpdate(v) ==
  LET implLimit == IF LimitWaitsForAck /\ ~acked THEN InitialMax ELSE Limit
      rfcBad == ~atStart \/ v > (IF acked THEN Limit ELSE InitialMax)
      red == IF v < maxSize /\ EvictOnShrink
             THEN Reduce(ring, evicted, currentSize, v)
             ELSE [ring |-> ring, evicted |-> evicted, size |-> currentSize]
  IN /\ status = "ok"
     /\ IF ~atStart \/ (BoundSizeUpdate /\ v > implLimit)
        THEN Reject(rfcBad)
        ELSE /\ ring' = red.ring /\ evicted' = red.evicted
             /\ currentSize' = red.size /\ maxSize' = v
             /\ table' = Trim(table, v) /\ refMax' = v
             /\ needUpdate' = FALSE /\ rfcError' = rfcBad
             /\ lastInsert' = "none"
             /\ UNCHANGED <<cap, inserted, nextId, acked, atStart, status>>

EndBlock ==
  /\ status = "ok" /\ ~atStart /\ atStart' = TRUE /\ lastInsert' = "none"
  /\ UNCHANGED <<impl, nextId, table, refMax, acked, needUpdate, status,
                 rfcError>>

(* The peer's SETTINGS ACK arrives between two field blocks. *)
ReceiveAck ==
  /\ status = "ok" /\ atStart /\ ~acked
  /\ acked' = TRUE /\ needUpdate' = (Limit < refMax) /\ lastInsert' = "none"
  /\ UNCHANGED <<impl, nextId, table, refMax, atStart, status, rfcError>>

Next ==
  \/ \E p \in Payloads : Insert(p)
  \/ \E i \in Indexes : Indexed(i)
  \/ \E v \in SizeUpdates : SizeUpdate(v)
  \/ EndBlock
  \/ ReceiveAck

Spec == Init /\ [][Next]_vars

(* ---- invariants ---- *)
TypeOK ==
  /\ cap \in {InitRing, 2 * InitRing, 4 * InitRing}
  /\ DOMAIN ring = 0..(cap - 1)
  /\ evicted \in 0..inserted /\ inserted \in 0..MaxInserts
  /\ Count <= cap /\ status \in {"ok", "error"}

TableBytesWithinMaxSize == currentSize >= 0 /\ currentSize <= maxSize

RECURSIVE LivePayload(_)
LivePayload(o) == IF o >= inserted THEN 0
                  ELSE ring[o % cap].pl + LivePayload(o + 1)

EntrySizeAccountingExact ==
  currentSize = LivePayload(evicted) + Overhead * Count

(* Every index accepted by get() is valid in the RFC table and vice versa, *)
(* and resolves to the same entry.                                         *)
ValidIndexInBounds ==
  status = "ok" =>
    \A i \in Indexes :
      /\ ImplIndexOk(i) <=> RefIndexOk(i)
      /\ (i >= FirstDynamic /\ i - FirstDynamic < Count) =>
           ring[(inserted - 1 - (i - FirstDynamic)) % cap].id
             = table[i - FirstDynamic + 1].id

OversizedEntryClearsTable ==
  /\ lastInsert = "oversized" => Count = 0 /\ currentSize = 0
  /\ lastInsert = "stored" =>
       Count > 0 /\ ring[(inserted - 1) % cap].id = nextId - 1

AcceptsExactlyRfc == (status = "error") <=> rfcError
=============================================================================
