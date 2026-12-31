--------------------------- MODULE IncrDriverOpt ---------------------------
EXTENDS Naturals, FiniteSets
CONSTANT CutCHIR
VARIABLES profile, edit, fault, phase, seen, todo, reuse, done, artifact
vars == <<profile, edit, fault, phase, seen, todo, reuse, done, artifact>>

\* Finite CLI profiles. Experimental features are enabled here. The SMT
\* model covers the independent flag domains, including experimental gates.
Profiles == {"gnu", "archive", "thin", "fullArchive", "iosNative", "macro", "obj",
             "cjo", "chir", "mingw", "wasip3", "coverage", "hwarm",
             "badMacro", "badSan", "badSize", "badWin", "badRoot"}
Edits == {"same","add","delete","sig","srcUse","body","alias"}
Faults == {"ok","ast","args","specs","plugin","duplicate","imports","cjo","published","bc","obj","split","ccOut"}
Names == 1..5
Target == CASE profile = "iosNative" -> "ios"
            [] profile \in {"mingw","badWin"} -> "windows"
            [] profile \in {"wasip3","badRoot"} -> "wasip3"
            [] OTHER -> "linux"
Macro == profile \in {"macro","badMacro"}
Out == CASE Macro -> "dylib"
         [] profile \in {"obj","chir","cjo"} -> profile
         [] profile \in {"archive","fullArchive","iosNative"} -> "staticlib"
         [] OTHER -> "exe"
LTO == profile \in {"thin","fullArchive","iosNative","badSize","badSan","badWin"}
San == profile \in {"hwarm","badSan"}
Level == IF profile = "coverage" THEN "O0"
         ELSE IF profile = "badSize" THEN "Oz" ELSE "O2"
Conflict == (Macro /\ profile = "badMacro") \/ (San /\ LTO) \/
            (LTO /\ (Target = "windows" \/ Level = "Oz" \/ Out = "obj")) \/
            (Target = "wasip3" /\ profile = "badRoot")
Linker == CASE Target = "ios" -> "ld64.lld"
            [] Target = "wasip3" -> "wasm-ld"
            [] Target = "windows" \/ LTO \/ San -> "ld.lld"
            [] OTHER -> "user-ld"
Root == CASE profile = "badRoot" -> "invalid"
          [] profile = "wasip3" -> "custom"
          [] Target = "ios" -> "sdk"
          [] OTHER -> "default"
Early == Out \in {"cjo","chir"}
Full == Early \/ profile = "coverage" \/ fault \in {"ast","args","specs","plugin","duplicate","imports","cjo"}
        \/ edit = "alias"
Late == IF edit = "same"
        THEN fault \in {"published","split", IF LTO THEN "bc" ELSE "obj"}
        ELSE fault \in {"split","ccOut"}
Rollback == Full \/ Late

\* Each integer represents a distinct raw mangle. 1..5 are API events,
\* 6..10 body events. An API and a body visit must not suppress each other.
\* 1 -> 2 (API), 2 -> 3 (body), 3 -> 4 (CHIR), 4 is untyped.
\* The CHIR edge 1 -> 5 is also a body use in PollutionMapGen.
Owner(e) == IF e > 5 THEN e - 5 ELSE e
Owners(s) == {Owner(e) : e \in s}
Users(e) == CASE e = 1 -> {2,10}
              [] e = 2 -> {8}
              [] e = 6 -> {10}
              [] e = 8 -> IF CutCHIR THEN {} ELSE {9}
              [] e = 9 -> {4,8}
              [] e = 4 -> {2,8}
              [] OTHER -> {}
Cache == IF edit = "add" THEN Names \ {1} ELSE Names
Current == IF edit = "delete" THEN Names \ {1} ELSE Names
\* Equal old digests represented by zero. A bit indicates an unequal
\* digest in the new revision. Alias edits trigger rollback before Visit.
Old == [x \in Cache |-> <<0,0,0>>]
New == [x \in Current |-> IF x # 1 THEN <<0,0,0>> ELSE
         CASE edit = "sig" -> <<1,0,0>>
           [] edit = "srcUse" -> <<0,1,0>>
           [] edit = "body" -> <<0,0,1>>
           [] OTHER -> <<0,0,0>>]
Common == DOMAIN Old \cap DOMAIN New
Seeds == (Cache \ Current) \cup (Current \ Cache)
         \cup {x \in Common : Old[x][1] # New[x][1] \/ Old[x][2] # New[x][2]}
         \cup {x + 5 : x \in {j \in Common : Old[j][3] # New[j][3]}}
\* Independent closure for this particular graph. Additions and deletions
\* use the union of old and new identities, including the removed name.
Required == CASE edit = "same" -> {}
              [] edit = "body" -> {1,5}
              [] OTHER -> Names
Kind == IF Rollback THEN "ROLLBACK" ELSE IF seen = {} THEN "NO_CHANGE" ELSE "INCR"

Init == /\ profile \in Profiles /\ edit \in Edits /\ fault \in Faults
        /\ phase = "parse" /\ seen = {} /\ todo = {} /\ reuse = {}
        /\ done = {} /\ artifact = "none"
Parse == /\ phase = "parse"
         /\ phase' = IF Conflict THEN "reject" ELSE "diff"
         /\ UNCHANGED <<seen,todo,reuse,done,artifact>>
Diff == /\ phase = "diff" /\ phase' = "walk"
        /\ todo' = IF Full THEN {} ELSE Seeds
        /\ UNCHANGED <<seen,reuse,done,artifact>>
Visit == /\ phase = "walk" /\ todo # {}
         /\ \E e \in todo :
              /\ seen' = seen \cup {e}
              /\ todo' = ((todo \ {e}) \cup Users(e)) \ seen'
         /\ UNCHANGED <<phase,reuse,done,artifact>>
Select == /\ phase = "walk" /\ todo = {} /\ phase' = "run"
          /\ reuse' = IF Kind = "ROLLBACK" THEN {} ELSE Cache \ Owners(seen)
          /\ artifact' = IF Kind # "NO_CHANGE" THEN "none"
                         ELSE IF LTO THEN "bc" ELSE "obj"
          /\ UNCHANGED <<seen,todo,done>>

\* The frontend finishes before backend batches. Each llc waits for its
\* own opt. A no-change LTO job must still preprocess the cached bitcode.
Last == CASE Early -> {}
          [] Out = "staticlib" -> IF LTO /\ profile # "iosNative" THEN {} ELSE {"archive"}
          [] Out = "obj" -> {"emit"}
          [] OTHER -> {"link"}
Opt == IF Early \/ artifact = "obj" THEN {} ELSE {"opt1","opt2"}
LLC == IF LTO \/ Opt = {} THEN {} ELSE {"llc1","llc2"}
Prepare == IF profile = "iosNative" THEN {"nativeLTO"} ELSE {}
Plan == {"frontend"} \cup Prepare \cup Opt \cup LLC \cup Last
Needs(s) == CASE s = "frontend" -> {}
              [] s = "llc1" -> {"opt1"}
              [] s = "llc2" -> {"opt2"}
              [] s \in Prepare -> Opt
              [] s \in Last -> {"frontend"} \cup Opt \cup LLC \cup Prepare
              [] OTHER -> {"frontend"}
Run == /\ phase = "run"
       /\ \E s \in Plan \ done : Needs(s) \subseteq done /\ done' = done \cup {s}
       /\ UNCHANGED <<phase,seen,todo,reuse,artifact>>
Finish == /\ phase = "run"
          /\ (phase' = "discard" \/ (done = Plan /\ phase' = "commit"))
          /\ UNCHANGED <<seen,todo,reuse,done,artifact>>
Terminal == phase \in {"commit","discard","reject"}
Next == /\ UNCHANGED <<profile,edit,fault>>
        /\ (Parse \/ Diff \/ Visit \/ Select \/ Run \/ Finish \/ (Terminal /\ UNCHANGED vars))
Spec == Init /\ [][Next]_vars

TypeOK == /\ profile \in Profiles /\ edit \in Edits /\ fault \in Faults
          /\ phase \in {"parse","diff","walk","reject","run","discard","commit"}
          /\ seen \subseteq 1..10 /\ todo \subseteq 1..10 /\ todo \cap seen = {}
          /\ reuse \subseteq Names /\ done \subseteq Plan /\ artifact \in {"none","obj","bc"}
NoStale == phase \in {"run","commit","discard"} =>
           /\ (~Rollback /\ edit \notin {"same","body"} => {1,2,4,8,9,10} \subseteq seen)
           /\ reuse \cap Required = {} /\ reuse \subseteq (Cache \cap Current)
           /\ IF Rollback THEN reuse = {} ELSE reuse = Cache \ Required
           /\ (artifact # "none" <=> (~Rollback /\ edit = "same"))
           /\ (artifact = "bc" => LTO) /\ (artifact = "obj" => ~LTO)
StageOrder == /\ \A s \in done : Needs(s) \subseteq done
              /\ (phase = "commit" => done = Plan)
              /\ (LTO => done \cap {"llc1","llc2"} = {})
              /\ (Early => done \subseteq {"frontend"})
              /\ (phase = "run" /\ done # Plan =>
                     \E s \in Plan \ done : Needs(s) \subseteq done)
OptionsOK == /\ (phase # "parse" => ((phase = "reject") <=> Conflict))
             /\ (Macro => Out = "dylib")
             /\ (profile = "coverage" => Level = "O0")
             /\ (profile \in {"gnu","obj","macro"} => Linker = "user-ld")
             /\ (profile = "iosNative" => Linker = "ld64.lld" /\ Root = "sdk")
             /\ (profile = "wasip3" => Linker = "wasm-ld" /\ Root = "custom")
             /\ (profile \in {"thin","fullArchive","hwarm","mingw"} => Linker = "ld.lld")
=============================================================================
