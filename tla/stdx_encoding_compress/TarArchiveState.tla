-------------------------- MODULE TarArchiveState --------------------------
EXTENDS Naturals, Sequences

\* Successful writes followed by reads of the same immutable archive.
\* A header is abstracted to its validated payload size. The byte model
\* checks the header fields and corruption cases. Offsets count bytes.
CONSTANTS Block, Sizes, MaxEntries
VARIABLES entries, phase, written, cursor, completed, remaining
vars == <<entries, phase, written, cursor, completed, remaining>>

\* Independent extent in whole blocks, excluding the two end records.
RECURSIVE Extent(_)
Extent(n) == IF n = 0 THEN 0
             ELSE Extent(n-1) + Block * (1 + (entries[n]+Block-1) \div Block)
count == Len(entries)
total == Extent(count)
Reading == {"header", "data", "pad", "done"}

Init == /\ entries = <<>> /\ phase = "ready"
        /\ written = 0 /\ cursor = 0 /\ completed = 0 /\ remaining = 0

WriteHeader ==
    /\ phase = "ready" /\ count < MaxEntries
    /\ \E size \in Sizes : entries' = Append(entries, size)
    /\ written' = written + Block /\ phase' = "payload"
    /\ UNCHANGED <<cursor, completed, remaining>>

WritePayload ==
    /\ phase = "payload"
    /\ written' = written + entries[count] /\ phase' = "align"
    /\ UNCHANGED <<entries, cursor, completed, remaining>>

WritePadding ==
    /\ phase = "align"
    /\ LET gap == Block - (entries[count] % Block)
       IN written' = written + (IF gap = Block THEN 0 ELSE gap)
    /\ phase' = "ready"
    /\ UNCHANGED <<entries, cursor, completed, remaining>>

Finish ==
    /\ phase \in {"ready", "zero"}
    /\ written' = written + Block
    /\ phase' = IF phase = "ready" THEN "zero" ELSE "header"
    /\ UNCHANGED <<entries, cursor, completed, remaining>>

ReadHeader ==
    /\ phase = "header"
    /\ cursor' = cursor + Block
    /\ IF completed = count
       THEN phase' = "done" /\ remaining' = 0
       ELSE phase' = "data" /\ remaining' = entries[completed+1]
    /\ UNCHANGED <<entries, written, completed>>

\* Short reads or discardRemaining (all unread data in one abstract step).
Consume ==
    /\ phase = "data"
    /\ \E n \in {remaining, remaining \div 2, Block} :
         /\ n <= remaining /\ (n > 0 \/ remaining = 0)
         /\ remaining' = remaining - n /\ cursor' = cursor + n
         /\ phase' = IF n = remaining THEN "pad" ELSE "data"
    /\ UNCHANGED <<entries, written, completed>>

SkipPadding ==
    /\ phase = "pad"
    /\ cursor' = cursor + ((Block - (entries[completed+1] % Block)) % Block)
    /\ completed' = completed + 1 /\ phase' = "header"
    /\ UNCHANGED <<entries, written, remaining>>

Next == WriteHeader \/ WritePayload \/ WritePadding \/ Finish \/
        ReadHeader \/ Consume \/ SkipPadding \/ (phase = "done" /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars

TypeOK == /\ entries \in Seq(Sizes) /\ count <= MaxEntries
          /\ phase \in Reading \cup {"ready", "payload", "align", "zero"}
          /\ completed \in 0..count /\ remaining \in Nat
          /\ cursor \in 0..written /\ written \in Nat
WriterLayout ==
    /\ (phase = "ready" => written = total)
    /\ (phase = "payload" => written = Extent(count-1) + Block)
    /\ (phase = "align" => written = Extent(count-1) + Block + entries[count])
    /\ (phase = "zero" => written = total + Block)
    /\ (phase \in Reading => written = total + 2 * Block)
ReaderLayout ==
    /\ (phase = "header" => cursor = Extent(completed) /\ cursor % Block = 0)
    /\ (phase \in {"data", "pad"} =>
          /\ completed < count /\ remaining <= entries[completed+1]
          /\ cursor + remaining = Extent(completed) + Block + entries[completed+1])
    /\ (phase # "data" => remaining = 0)
\* tryGetNextEntry returns None on the first zero header.
EndPosition == phase = "done" => completed = count /\ cursor + Block = written
=============================================================================
