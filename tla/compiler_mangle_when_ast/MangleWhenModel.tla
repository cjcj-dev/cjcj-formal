------------------------- MODULE MangleWhenModel -------------------------
EXTENDS Naturals, Sequences, FiniteSets
CONSTANTS Depth, Fault
VARIABLE s

\* Product properties are independent. Split the union at one root.
Init == s = [mode |-> "root"]
Prefix(a,b) == Len(a) <= Len(b) /\ a = SubSeq(b,1,Len(a))
Names == {<<"a">>, <<"a","b">>, <<"b","c","d">>}
Field(n) == << <<"1","2","3">>[Len(n)] >> \o n
Pkg(p) == IF p = 1 THEN <<"a","t">> ELSE Field(<<"p">>)
\* Lengths use one decimal digit here. "#" denotes the external
\* end of a symbol. The compressor does not emit this sentinel.
Keys == [pkg : 1..2, name : Names, kind : 1..5]
Wire(k) ==
    LET stem == Pkg(k.pkg) \o Field(k.name)
        ty == <<"C","N">> \o stem \o <<"E">>
        fn == <<"_","C","N">> \o stem \o <<"H","i">>
    IN CASE k.kind = 1 -> ty
         [] k.kind = 2 -> <<"C","N">> \o stem \o <<"I","G","_","E">>
         [] k.kind = 3 -> fn \o (IF Fault = "EOF" THEN <<>> ELSE <<"#">>)
         [] k.kind = 4 -> fn \o <<"E","L","_","E">>
         [] OTHER -> <<"_","C","N">> \o Pkg(k.pkg) \o <<"X">> \o ty
                       \o <<"U","f","$","K","_","E">>
WireCase == \E a,b \in Keys : s' = [mode |-> "wire", a |-> a, b |-> b]

\* RecursionHelper at leaf boundaries. Table slots are one-based here.
Slot(d,n) == CHOOSE i \in DOMAIN d : d[i] = n
Ref(i) == IF i = 1 THEN <<"Y","_">> ELSE <<"Y",<<"0","1">>[i-1],"_">>
Empty == [mode |-> "compress", dict |-> <<>>, input |-> <<>>, output |-> <<>>]
Emit(n) ==
    LET d == s.dict
        seen == \E i \in DOMAIN d : d[i] = n
        id == IF seen THEN Slot(d,n) ELSE Len(d)+1
        token == IF seen /\ Len(Ref(id)) < Len(Field(n))
                 THEN Ref(IF Fault = "backref" THEN (IF id = 1 THEN 2 ELSE 1) ELSE id)
                 ELSE Field(n)
    IN s' = [s EXCEPT !.dict = IF seen THEN d ELSE Append(d,n),
                       !.input = Append(@,n), !.output = Append(@,token)]
RefOK(i) ==
    LET tok == s.output[i]
        n == s.input[i]
    IN IF tok[1] = "Y"
       THEN /\ \E j \in 1..(i-1) : s.input[j] = n
            /\ \E k \in DOMAIN s.dict : tok = Ref(k) /\ s.dict[k] = n
            /\ Len(tok) < Len(Field(n))
       ELSE tok = Field(n)
CompressionOK ==
    /\ Len(s.input) = Len(s.output)
    /\ Len(s.dict) = Cardinality({s.input[i] : i \in DOMAIN s.input})
    /\ \A i \in DOMAIN s.input : RefOK(i)

\* Release keys follow compiler_model.TARGETS, 12..14 are WASI P1/P2/P3.
Arch(t) == IF t >= 12 THEN "wasm32" ELSE IF t \in {1,4,5,9,11} THEN "x86_64" ELSE "aarch64"
Env(t) == CASE t \in {1,2,5} -> "gnu" [] t = 6 -> "android"
            [] t \in {8,9} -> "simulator" [] t \in {10,11} -> "ohos" [] OTHER -> ""
OS(t) == CASE t \in {3,4} -> "macOS" [] t = 5 -> "Windows" [] t \in 7..9 -> "iOS"
           [] t \in 12..14 -> "WASI" [] t = 15 -> "JS" [] OTHER -> "Linux"
Signature(t) == <<Arch(t),Env(t),OS(t),t=13,t=14>>
Backend(x) == IF x = "cjcj" THEN "cjnative" ELSE x
MatchOS(t,x) == CASE x = "Android" -> Env(t) = "android"
                  [] x = "OHOS" -> Env(t) = "ohos"
                  [] OTHER -> OS(t) = x
WhenCase == \E t \in 1..15, d,u,f,w \in BOOLEAN :
    s' = [mode |-> "when", t |-> t, debug |-> d, test |-> u, feature |-> f,
          stack |-> w, wasi |-> (t=12 \/ t=13 \/ (t=14 /\ Fault # "profile")), js |-> (t=15)]
DM(a,b) == /\ (~(a /\ b)) = (~a \/ ~b)
           /\ (~(a \/ b)) = (~a /\ ~b)
WhenOK ==
    LET t == s.t
        a == s.debug /\ (s.feature \/ s.test)
        b == s.stack \/ s.wasi
        mobile == MatchOS(t,"OHOS") \/ MatchOS(t,"Android")
    IN /\ DM(a,b) /\ DM(s.debug,s.test)
       /\ (s.wasi \/ s.js) = (Arch(t) = "wasm32")
       /\ s.wasi = (OS(t) = "WASI")
       /\ mobile = (t \in {6,10,11})
       /\ (mobile => MatchOS(t,"Linux"))
       /\ Backend("cjcj") = Backend("cjnative")
       /\ DM(mobile,s.feature)
       /\ \A j \in 1..15 : Signature(j) = Signature(t) => j = t

Points == (0..1) \X (0..1)
Less(a,b) == a[1] < b[1] \/ (a[1] = b[1] /\ a[2] < b[2] /\ Fault # "column")
PosCase == \E a,b,c \in Points : s' = [mode |-> "pos", a |-> a, b |-> b, c |-> c]
PosOK == /\ Less(s.a,s.b) = (~Less(s.b,s.a) /\ s.a # s.b)
         /\ ((Less(s.a,s.b) /\ Less(s.b,s.c)) => Less(s.a,s.c))

\* Postorder for a binary DAG. Child slots can alias. Renumber all owned
\* nodes into a disjoint arena, preserving slot order and source coordinates.
AstCase == \E l,r \in 1..2, op \in {"AND","OR"} :
    s' = [mode |-> "clone", src |-> << <<"ref",1>>, <<"lit",2>>, <<op,l,r>> >>, dst |-> <<>>]
Copy ==
    LET i == Len(s.dst)+1
        n == s.src[i]
        v == IF i < 3 THEN n ELSE <<n[1],n[2]+3,IF Fault = "alias" THEN n[3] ELSE n[3]+3>>
    IN s' = [s EXCEPT !.dst = Append(@,<<i+3,v>>)]
CloneOK ==
    \A i \in DOMAIN s.dst :
        /\ s.dst[i][1] = i+3
        /\ s.dst[i][2][1] = s.src[i][1]
        /\ IF i < 3 THEN s.dst[i][2][2] = s.src[i][2]
           ELSE \A j \in 2..3 : s.dst[i][2][j] = s.dst[s.src[i][j]][1]

Next ==
    CASE s.mode = "root" -> WireCase \/ s' = Empty \/ WhenCase \/ PosCase \/ AstCase
      [] s.mode = "compress" -> IF Len(s.input) < Depth THEN \E n \in Names : Emit(n) ELSE UNCHANGED s
      [] s.mode = "clone" -> IF Len(s.dst) < 3 THEN Copy ELSE UNCHANGED s
      [] OTHER -> UNCHANGED s

Safety ==
    CASE s.mode = "wire" -> (Prefix(Wire(s.a), Wire(s.b)) => s.a = s.b)
      [] s.mode = "compress" -> CompressionOK
      [] s.mode = "when" -> WhenOK
      [] s.mode = "pos" -> PosOK
      [] s.mode = "clone" -> CloneOK
      [] OTHER -> s.mode = "root"
=============================================================================
