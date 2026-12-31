------------------------ MODULE DigestStreamState ------------------------
EXTENDS Naturals

\* Equal length profiles are observationally equivalent here (SHA256, SM3).
\* Compression is opaque. blocks counts inner blocks, including the HMAC
\* prefix. outer counts the keyed outer block and the padded inner result.
CONSTANTS MaxBlocks, LatePad
Profiles == {<<64,16>>, <<64,20>>, <<64,28>>, <<64,32>>, <<128,48>>, <<128,64>>}
VARIABLES profile, keyLen, normalized, total, blocks, used, finishes, output, outer
vars == <<profile, keyLen, normalized, total, blocks, used, finishes, output, outer>>
B == profile[1]
D == profile[2]
Trailer == B \div 8
Prefix == IF keyLen = 0 THEN 0 ELSE 1
Limit == MaxBlocks * B + 1
Keys == {0, 1, B, B + 1}
Chunks == {0, 1, B - Trailer - 1, B - Trailer, B - 1, B, B + 1, 2 * B}
\* Zero denotes an unkeyed digest. HMAC constructors reject empty keys.
Init ==
    /\ profile \in Profiles
    /\ keyLen \in Keys
    /\ normalized = IF keyLen > B THEN D ELSE keyLen
    /\ total = 0 /\ blocks = Prefix /\ used = 0
    /\ finishes = 0 /\ output = 0 /\ outer = 0

Write(n) ==
    /\ total + n <= Limit
    /\ IF finishes > 0 THEN UNCHANGED vars
       ELSE /\ total' = total + n
            /\ blocks' = blocks + ((used + n) \div B)
            /\ used' = (used + n) % B
            /\ UNCHANGED <<profile, keyLen, normalized, finishes, output, outer>>

\* Marker first, then reserve the length field. LatePad is a negative control.
PadBlocks(r) == IF r + 1 > B - Trailer + (IF LatePad THEN 1 ELSE 0)
                THEN 2 ELSE 1
Finish(size) ==
    IF finishes > 0 \/ size # D THEN UNCHANGED vars
    ELSE /\ blocks' = blocks + PadBlocks(used)
         /\ used' = 0
         /\ outer' = IF keyLen = 0 THEN 0 ELSE 1 + PadBlocks(D)
         /\ output' = size /\ finishes' = finishes + 1
         /\ UNCHANGED <<profile, keyLen, normalized, total>>

Reset ==
    /\ total' = 0 /\ used' = 0 /\ blocks' = Prefix
    /\ finishes' = 0 /\ output' = 0 /\ outer' = 0
    /\ UNCHANGED <<profile, keyLen, normalized>>

Next == (\E n \in Chunks : Write(n))
     \/ (\E size \in {D - 1, D, D + 1} : Finish(size))
     \/ Reset

TypeOK ==
    /\ profile \in Profiles /\ keyLen \in Keys
    /\ total \in 0..Limit /\ used \in 0..(B - 1)
    /\ blocks \in 0..(MaxBlocks + 3) /\ outer \in 0..2
    /\ output \in {0, D} /\ finishes \in 0..1
KeyOK ==
    /\ normalized \in 0..B
    /\ IF keyLen <= B THEN normalized = keyLen ELSE normalized = D
Conservation ==
    finishes = 0 => /\ blocks * B + used = total + Prefix * B
                    /\ output = 0 /\ outer = 0
\* Independent ceiling division of the entire message with its marker and trailer.
FinalOK ==
    finishes = 1 => /\ used = 0 /\ output = D
                    /\ blocks = Prefix + ((total + Trailer + B) \div B)
                    /\ outer = Prefix * (1 + ((D + Trailer + B) \div B))
=============================================================================
