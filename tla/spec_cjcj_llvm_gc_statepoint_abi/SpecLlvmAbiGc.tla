--------------------------- MODULE SpecLlvmAbiGc ---------------------------
(***************************************************************************)
(* mode "abi": left-to-right C argument assignment.  Need is the cjcj      *)
(*   classifier's result per shape; SpecNeed is recomputed from layout     *)
(*   facts (size, alignment, leaves).  Placement is judged only from locs. *)
(* mode "gc": one statepoint over a base `a`, a pointer `d` derived from   *)
(*   it and an independent base `c`, plus the bitmap of a struct layout.   *)
(* Fault selects one seeded defect; "none" is the shipped behaviour.       *)
(***************************************************************************)
EXTENDS Integers, Sequences, FiniteSets

CONSTANTS Fault, MaxArgs

VARIABLES mode, abi, pre, args, locs, gpr, fpr, live, layout, phase, map, addr
vars == <<mode, abi, pre, args, locs, gpr, fpr, live, layout, phase, map, addr>>

ABIs   == {"sysv", "win64", "aapcs64", "darwin", "wasm32"}
Shapes == {"i32x2", "bool", "pair128", "mix", "hfa", "big", "packed"}
Refs   == {"a", "d", "c"}
BaseOf == [a |-> "a", d |-> "a", c |-> "c"]
Unbounded == 99

MaxG(b) == CASE b = "sysv" -> 6 [] b = "win64" -> 4 [] b = "wasm32" -> Unbounded [] OTHER -> 8
MaxF(b) == IF b = "win64" THEN 4 ELSE IF b = "wasm32" THEN Unbounded ELSE 8
Arm(b)  == b \in {"aapcs64", "darwin"}
Min(x, y) == IF x < y THEN x ELSE y
Max(x, y) == IF x > y THEN x ELSE y
AlignUp(x, n) == ((x + n - 1) \div n) * n

(* ---- implementation: classifier output ---- *)
N(g, f, ind, even) == [g |-> g, f |-> f, ind |-> ind, even |-> even]
Need(b, s) ==
  CASE b = "sysv" ->
         (CASE s = "i32x2" -> N(1, 0, FALSE, FALSE)
            [] s = "bool" -> N(1, 0, FALSE, FALSE)
            [] s = "pair128" -> N(2, 0, FALSE, FALSE)
            [] s = "mix" -> N(1, 1, FALSE, FALSE)
            [] s = "hfa" -> N(0, 2, FALSE, FALSE)
            [] s = "packed" /\ Fault = "PackedInReg" -> N(1, 0, FALSE, FALSE)
            [] OTHER -> N(0, 0, FALSE, FALSE))
    [] b = "win64" -> N(1, 0, s \notin {"i32x2", "bool"}, FALSE)
    [] b = "wasm32" -> N(1, 0, s # "bool", FALSE)
    [] OTHER ->
         (CASE s \in {"i32x2", "bool", "packed"} -> N(1, 0, FALSE, FALSE)
            [] s = "pair128" -> N(2, 0, FALSE, b = "aapcs64" /\ Fault # "OddPair")
            [] s = "mix" -> N(2, 0, FALSE, FALSE)
            [] s = "hfa" -> N(0, 2, FALSE, FALSE)
            [] OTHER -> N(1, 0, TRUE, FALSE))

(* ---- specification: layout facts and psABI rules ---- *)
Facts(s) ==   \* leaves: set of <<offset, size, isFloat>>
  CASE s = "i32x2"   -> [size |-> 8,  align |-> 4,  leaves |-> {<<0, 4, FALSE>>, <<4, 4, FALSE>>}]
    [] s = "bool"    -> [size |-> 1,  align |-> 1,  leaves |-> {<<0, 1, FALSE>>}]
    [] s = "pair128" -> [size |-> 16, align |-> 16, leaves |-> {<<0, 8, FALSE>>, <<8, 8, FALSE>>}]
    [] s = "mix"     -> [size |-> 16, align |-> 8,  leaves |-> {<<0, 4, FALSE>>, <<8, 8, TRUE>>}]
    [] s = "hfa"     -> [size |-> 16, align |-> 8,  leaves |-> {<<0, 8, TRUE>>, <<8, 8, TRUE>>}]
    [] s = "big"     -> [size |-> 24, align |-> 8,
                         leaves |-> {<<0, 8, FALSE>>, <<8, 8, FALSE>>, <<16, 8, FALSE>>}]
    [] OTHER         -> [size |-> 5,  align |-> 1,  leaves |-> {<<0, 1, FALSE>>, <<1, 4, FALSE>>}]

SpecNeed(b, s) ==
  LET t == Facts(s)
      words == {l[1] \div 8 : l \in t.leaves}
      intWords == {l[1] \div 8 : l \in {m \in t.leaves : ~m[3]}}
      memory == t.size > 16 \/ \E l \in t.leaves : l[1] % l[2] # 0
      isHfa == Cardinality(t.leaves) <= 4 /\ \A l \in t.leaves : l[3]
  IN CASE b = "sysv" -> IF memory THEN N(0, 0, FALSE, FALSE)
                        ELSE N(Cardinality(intWords), Cardinality(words \ intWords), FALSE, FALSE)
       [] b = "win64" -> N(1, 0, t.size \notin {1, 2, 4, 8}, FALSE)
       [] b = "wasm32" -> N(1, 0, Cardinality(t.leaves) # 1, FALSE)
       [] OTHER -> IF isHfa THEN N(0, Cardinality(t.leaves), FALSE, FALSE)
                   ELSE IF t.size > 16 THEN N(1, 0, TRUE, FALSE)
                   ELSE N(AlignUp(t.size, 8) \div 8, 0, FALSE, b = "aapcs64" /\ t.align = 16)

(* ---- struct layout and GC bitmap ---- *)
Layouts == {<<"r">>, <<"w", "r">>, <<"r", "w", "r">>, <<"w", "w", "w", "r">>, <<"w", "w">>}
Ptr(b) == IF b = "wasm32" THEN 4 ELSE 8
FieldSize(b, k) == IF k = "r" THEN Ptr(b) ELSE 4
RECURSIVE Offset(_, _, _)
Offset(b, l, i) ==
  IF i = 1 THEN 0
  ELSE AlignUp(Offset(b, l, i - 1) + FieldSize(b, l[i - 1]), FieldSize(b, l[i]))
StructSize(b, l) == Offset(b, l, Len(l)) + FieldSize(b, l[Len(l)])
SlotWidth(b) == IF Fault = "NativeSlotOnWasm" THEN 8 ELSE Ptr(b)
Bitmap(b, l) == {Offset(b, l, i) \div SlotWidth(b) : i \in {j \in 1..Len(l) : l[j] = "r"}}
NumSlots(b, l) == AlignUp(StructSize(b, l), Ptr(b)) \div Ptr(b)

(* ---- behaviour ---- *)
Addr0 == [r \in Refs |-> "old"]
Init ==
  \/ /\ mode = "abi" /\ abi \in ABIs /\ pre \in {0, 1, 5}
     /\ args = <<>> /\ locs = <<>>
     /\ gpr = Min(pre, MaxG(abi)) /\ fpr = 0
     /\ live = {} /\ layout = <<>> /\ phase = "args" /\ map = {} /\ addr = Addr0
  \/ /\ mode = "gc" /\ abi \in ABIs /\ pre = 0
     /\ args = <<>> /\ locs = <<>> /\ gpr = 0 /\ fpr = 0
     /\ live \in SUBSET Refs /\ layout \in Layouts
     /\ phase = "running" /\ map = {} /\ addr = Addr0

Assign(s) ==
  /\ mode = "abi" /\ Len(args) < MaxArgs
  /\ LET nd == Need(abi, s)
         g0 == IF nd.even THEN AlignUp(gpr, 2) ELSE gpr
         fits == nd.g + nd.f > 0 /\ (nd.g = 0 \/ g0 + nd.g <= MaxG(abi)) /\ fpr + nd.f <= MaxF(abi)
     IN /\ args' = Append(args, s)
        /\ locs' = Append(locs, [reg |-> fits, g0 |-> IF nd.g = 0 THEN 0 ELSE g0,
                                 g |-> nd.g, f0 |-> IF nd.f = 0 THEN 0 ELSE fpr,
                                 f |-> nd.f, ind |-> nd.ind])
        /\ gpr' = IF nd.g = 0 THEN gpr
                  ELSE IF fits THEN g0 + nd.g
                  ELSE IF Arm(abi) \/ Fault = "SpillConsumesRegs" THEN MaxG(abi) ELSE gpr
        /\ fpr' = IF nd.f = 0 THEN fpr
                  ELSE IF fits THEN fpr + nd.f
                  ELSE IF Arm(abi) THEN MaxF(abi) ELSE fpr
  /\ UNCHANGED <<mode, abi, pre, live, layout, phase, map, addr>>

Record ==
  /\ mode = "gc" /\ phase = "running" /\ phase' = "parked"
  /\ map' = {<<IF Fault = "WrongBase" THEN r ELSE BaseOf[r], r>> :
               r \in IF Fault = "DropDerived" THEN live \ {"d"} ELSE live}
  /\ UNCHANGED <<mode, abi, pre, args, locs, gpr, fpr, live, layout, addr>>

Collect ==   \* moves every object; only recorded locations are rewritten
  /\ mode = "gc" /\ phase = "parked" /\ phase' = "resumed"
  /\ addr' = [r \in Refs |->
       IF Fault # "SkipReloc" /\ \E p \in map : r = p[1] \/ r = p[2] THEN "new" ELSE addr[r]]
  /\ UNCHANGED <<mode, abi, pre, args, locs, gpr, fpr, live, layout, map>>

Next == (\E s \in Shapes : Assign(s)) \/ Record \/ Collect
Spec == Init /\ [][Next]_vars

(* ---- invariants ---- *)
TypeOK ==
  /\ mode \in {"abi", "gc"} /\ abi \in ABIs /\ Len(args) = Len(locs)
  /\ gpr \in 0..MaxG(abi) /\ fpr \in 0..MaxF(abi)
  /\ phase \in {"args", "running", "parked", "resumed"}
  /\ live \subseteq Refs /\ map \subseteq (Refs \X Refs)

EndG(i) == LET ends == {locs[j].g0 + locs[j].g : j \in {k \in 1..(i - 1) : locs[k].reg /\ locs[k].g > 0}}
           IN CHOOSE m \in ends \cup {Min(pre, MaxG(abi))} :
                \A x \in ends \cup {Min(pre, MaxG(abi))} : x <= m
EndF(i) == LET ends == {locs[j].f0 + locs[j].f : j \in {k \in 1..(i - 1) : locs[k].reg /\ locs[k].f > 0}}
           IN CHOOSE m \in ends \cup {0} : \A x \in ends \cup {0} : x <= m
Closed(i, bankG) ==   \* AAPCS64 C.13/C.4: once an argument spills, its bank is closed
  Arm(abi) /\ \E j \in 1..(i - 1) : ~locs[j].reg /\ (IF bankG THEN locs[j].g > 0 ELSE locs[j].f > 0)
FirstG(i, nd) == IF nd.even THEN AlignUp(EndG(i), 2) ELSE EndG(i)
Fits(i, nd) ==
  /\ nd.g + nd.f > 0
  /\ nd.g > 0 => ~Closed(i, TRUE) /\ FirstG(i, nd) + nd.g <= MaxG(abi)
  /\ nd.f > 0 => ~Closed(i, FALSE) /\ EndF(i) + nd.f <= MaxF(abi)

ClassExact == \A i \in 1..Len(args) :
  LET nd == SpecNeed(abi, args[i])
  IN locs[i].g = nd.g /\ locs[i].f = nd.f /\ locs[i].ind = nd.ind
RegSound == \A i \in 1..Len(args) : locs[i].reg =>
  LET nd == SpecNeed(abi, args[i])
  IN Fits(i, nd) /\ (nd.g > 0 => locs[i].g0 = FirstG(i, nd)) /\ (nd.f > 0 => locs[i].f0 = EndF(i))
RegComplete == \A i \in 1..Len(args) : Fits(i, SpecNeed(abi, args[i])) => locs[i].reg

Mapped == phase \in {"parked", "resumed"}
MapSound == Mapped => \A p \in map : p[2] \in live /\ p[1] = BaseOf[p[2]]
MapComplete == Mapped => \A r \in live : \E p \in map : p[2] = r
NoStaleRef == phase = "resumed" => \A r \in live : addr[r] = "new"
BitmapExact == mode = "gc" =>
  /\ \A k \in 0..(NumSlots(abi, layout) - 1) :
       (k \in Bitmap(abi, layout)) <=>
       (\E i \in 1..Len(layout) : layout[i] = "r" /\ Offset(abi, layout, i) = k * Ptr(abi))
  /\ \A k \in Bitmap(abi, layout) : k < NumSlots(abi, layout)
=============================================================================
