------------------------- MODULE LlvmCjStructGcMeta -------------------------
EXTENDS Integers, Sequences, FiniteSets

CONSTANT Fault
VARIABLES abi, legacy, phase, todo, bits, refs, sp, saves, slots,
          bodies, rows, desc, entry
vars == <<abi,legacy,phase,todo,bits,refs,sp,saves,slots,bodies,rows,desc,entry>>

ABIs == {"xELF","xCOFF","xMach","aELF","aMach"}
Mach == abi \in {"xMach","aMach"}
Arm == abi \in {"aELF","aMach"}
\* Positions are relative to the frame record. The Windows FP adjustment
\* and arbitrary save counts are checked symbolically in the SMT module.
SaveBytes == IF Arm THEN 32 ELSE 16
Direction == IF abi = "aELF" THEN 1 ELSE -1
LocalBase == IF abi = "aELF" THEN -48 ELSE -48 - SaveBytes
Fns == 1..4
\* 1 = plain, 2 = verbatim xplain, 3 = cjinit, 4 = COMDAT + cjinit.
Bucket(f) == IF f = 4 THEN 3 ELSE IF f = 3 THEN 2 ELSE 1
Elems(s) == {s[i] : i \in DOMAIN s}
Ordered == SelectSeq(bodies, LAMBDA f: Bucket(f) = 1)
           \o SelectSeq(bodies, LAMBDA f: Bucket(f) = 2)
           \o SelectSeq(bodies, LAMBDA f: Bucket(f) = 3)
Stride == IF Mach THEN 40 ELSE 32
MapBytes == IF legacy THEN 16 ELSE 8
\* Packed outer = i8, packed(i8, packed(i8[6], AS1)), AS0, AS1[2].
\* Leaf offsets below are a flat oracle independent of the traversal.
Managed == {1,3,4}
Leaf == <<8,16,24,32>>
Expected == {Leaf[i] : i \in (Managed \ todo)}
Addr(i) == CASE i = 1 -> 1 + 1 + 6
             [] i = 2 -> 16
             [] OTHER -> 24 + (i-3)*8

Init ==
  /\ abi \in ABIs /\ legacy \in BOOLEAN /\ phase = "walk"
  /\ todo = 1..4 /\ bits = {} /\ refs = {} /\ slots = {}
  /\ sp = 0 /\ saves = <<>> /\ bodies = <<>> /\ rows = <<>>
  /\ desc = 4096 /\ entry = 8192

Walk(i) ==
  /\ phase = "walk" /\ i \in todo
  /\ todo' = todo \ {i}
  /\ refs' = IF i \in Managed THEN refs \cup {Addr(i)} ELSE refs
  /\ bits' = IF i \in Managed \/ Fault = "native"
              THEN bits \cup {IF Fault = "round" /\ i = 1 THEN 6 \div 8
                             ELSE Addr(i) \div 8} ELSE bits
  /\ phase' = IF todo' = {} THEN "save" ELSE "walk"
  /\ UNCHANGED <<abi,legacy,sp,saves,slots,bodies,rows,desc,entry>>

Prologue ==
  /\ phase = "save" /\ phase' = "map"
  /\ sp' = sp - SaveBytes - 48
  /\ saves' = <<Direction*8, Direction*(IF Fault = "spill" THEN 12 ELSE 16)>>
  /\ UNCHANGED <<abi,legacy,todo,bits,refs,slots,bodies,rows,desc,entry>>

StackMap ==
  /\ phase = "map" /\ phase' = "restore"
  /\ LET top == CHOOSE m \in refs: \A r \in refs: r <= m
     IN slots' = {(top-r) \div (IF Fault = "slot" THEN 4 ELSE 8) : r \in refs}
  /\ UNCHANGED <<abi,legacy,todo,bits,refs,sp,saves,bodies,rows,desc,entry>>

Epilogue ==
  /\ phase = "restore" /\ phase' = "record"
  /\ sp' = sp + 48 + SaveBytes - (IF Fault = "pop" THEN 8 ELSE 0)
  /\ UNCHANGED <<abi,legacy,todo,bits,refs,saves,slots,bodies,rows,desc,entry>>

Record(f) ==
  /\ phase = "record" /\ f \in Fns \ Elems(bodies)
  /\ bodies' = Append(bodies,f)
  /\ phase' = IF Len(bodies') = 4 THEN "emit" ELSE "record"
  /\ UNCHANGED <<abi,legacy,todo,bits,refs,sp,saves,slots,rows,desc,entry>>

Emit ==
  /\ phase = "emit"
  /\ LET f == Ordered[Len(rows)+1]
         owner == IF Fault = "name" /\ Mach /\ f = 2 THEN 1 ELSE f
         start == 16384 + 256*f
         finish == start + 12*f
         base == IF legacy THEN 0 ELSE entry
         eh == IF Mach THEN 8 ELSE 4
         flags == 4 + 4 + 4*4 + eh
     IN /\ rows' = Append(rows,[fn |-> owner, at |-> desc, pc |-> start-base,
                                 size |-> finish-start, poll |-> flags,
                                 ptr |-> desc-base-(IF Fault = "rel" /\ ~legacy
                                                   THEN 4 ELSE 0)])
        /\ desc' = desc + flags + 4 + (IF Mach /\ Fault # "pad" THEN 4 ELSE 0)
  /\ entry' = entry + (IF legacy THEN 2*8 ELSE 2*4)
  /\ phase' = IF Len(rows') = 4 THEN "done" ELSE "emit"
  /\ UNCHANGED <<abi,legacy,todo,bits,refs,sp,saves,slots,bodies>>

Next == (\E i \in todo: Walk(i)) \/ Prologue \/ StackMap \/ Epilogue
        \/ (\E f \in Fns: Record(f)) \/ Emit
        \/ (phase = "done" /\ UNCHANGED vars)

TypeOK ==
  /\ abi \in ABIs /\ legacy \in BOOLEAN
  /\ phase \in {"walk","save","map","restore","record","emit","done"}
  /\ todo \subseteq 1..4 /\ bits \subseteq 0..4 /\ refs \subseteq 0..39
  /\ slots \subseteq 0..6 /\ sp \in -80..0 /\ Len(saves) \in {0,2}
  /\ Elems(bodies) \subseteq Fns /\ Len(rows) <= Len(bodies)
  /\ desc \in 4096..4256 /\ entry \in 8192..8256
RootExact == refs = Expected /\ {8*b : b \in bits} = Expected
FrameOK ==
  /\ (phase \in {"map","restore"} => sp % 16 = 0 /\ -sp = SaveBytes + 48)
  /\ (phase \in {"record","emit","done"} => sp = 0)
  /\ \A i \in DOMAIN saves: saves[i] = Direction * 8 * i
SlotExact == phase \in {"restore","record","emit","done"} =>
             {LocalBase+32 - 8*b : b \in slots} = {LocalBase+r : r \in Expected}
Owners ==
  /\ Cardinality(Elems(bodies)) = Len(bodies)
  /\ Cardinality({rows[i].fn : i \in DOMAIN rows}) = Len(rows)
  /\ \A i \in DOMAIN rows: rows[i].fn = Ordered[i]
  /\ (phase = "done" => {rows[i].fn : i \in DOMAIN rows} = Fns)
Packing ==
  /\ desc = 4096 + Stride*Len(rows) /\ entry = 8192 + MapBytes*Len(rows)
  /\ \A i \in DOMAIN rows:
       LET r == rows[i]
           base == IF legacy THEN 0 ELSE 8192 + MapBytes*(i-1)
       IN /\ r.at = 4096 + Stride*(i-1) /\ r.at % 8 = 0
          /\ r.ptr + base = r.at /\ r.pc + base = 16384 + 256*r.fn
          /\ r.size = 12*r.fn /\ r.poll = (IF Mach THEN 32 ELSE 28)
=============================================================================
