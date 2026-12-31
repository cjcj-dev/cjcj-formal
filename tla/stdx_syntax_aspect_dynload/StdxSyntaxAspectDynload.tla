---------------------- MODULE StdxSyntaxAspectDynload ----------------------
EXTENDS Naturals, Sequences, FiniteSets
CONSTANT Fault
VARIABLE s

\* Disjoint initial states avoid a product of four independent algorithms.
\* Tokens are normalized rune strings represented by names. "br" is LF,
\* "pad" is two spaces, "comment" is /*c*/, "id" is one rune.
Gap == {"pad", "br", "comment", "empty"}
Width(t) == CASE t = "pad" -> 2 [] t = "comment" -> 5
              [] t = "empty" -> 0 [] OTHER -> 1
Move(p,t) == IF t = "br" THEN <<p[1]+1,1>> ELSE <<p[1],p[2]+Width(t)>>
LE(p,q) == p[1] < q[1] \/ (p[1] = q[1] /\ p[2] <= q[2])
Emit(t) == IF t = "empty" THEN <<>> ELSE <<t>>
\* Independent position oracle: count breaks and sum widths after the last.
RECURSIVE Columns(_, _), Text(_, _)
Columns(a,n) == IF n = 0 THEN 1 ELSE IF a[n] = "br" THEN 1
                ELSE Width(a[n]) + Columns(a,n-1)
EndAt(a,n) == <<1 + Cardinality({i \in 1..n : a[i] = "br"}), Columns(a,n)>>
Text(a,n) == IF n = 0 THEN <<>> ELSE Text(a,n-1) \o Emit(a[n])
Tokens(a) == SelectSeq(a, LAMBDA t : t \notin Gap)

\* preWhiteSpace belongs to the printed root but precedes its nodePos.
TreeInit ==
    \E lead \in Gap \ {"comment"}, x,y \in Gap :
      s = [tag |-> "tree", a |-> <<lead,"id",x,"+",y,"id">>, i |-> 0,
           pos |-> <<1,1>>, spans |-> <<>>, leaves |-> <<>>, out |-> <<>>]
TreeStep ==
    IF s.i < Len(s.a) THEN
      LET t == s.a[s.i+1]
          p == Move(s.pos,t)
          printed == IF Fault = "gap" /\ t = "pad" THEN <<>> ELSE Emit(t)
      IN s' = [s EXCEPT !.i = @+1, !.pos = p,
                !.spans = Append(@, <<s.pos,p>>), !.leaves = @ \o printed]
    ELSE IF Len(s.out) < Len(s.leaves) THEN
      s' = [s EXCEPT !.out = Append(@,s.leaves[Len(@)+1])]
    ELSE UNCHANGED s

SpanOrder == IF s.tag # "tree" THEN TRUE ELSE
   /\ Len(s.spans) = s.i /\ s.pos = EndAt(s.a,s.i)
   /\ \A j \in 1..s.i :
       LET b == s.spans[j][1] e == s.spans[j][2]
       IN /\ b = (IF j = 1 THEN <<1,1>> ELSE s.spans[j-1][2])
          /\ e = EndAt(s.a,j) /\ LE(b,e) /\ LE(e,EndAt(s.a,6))
          /\ (j > 1 => LE(EndAt(s.a,1),b))
TriviaCoverage == IF s.tag # "tree" THEN TRUE ELSE
   s.leaves = Text(s.a,s.i)
RoundTrip == IF s.tag # "tree" THEN TRUE ELSE
   /\ s.out = SubSeq(s.leaves,1,Len(s.out))
   /\ (s.i = 6 /\ Len(s.out) = Len(s.leaves) =>
          s.out = Text(s.a,6) /\ Tokens(s.out) = <<"id","+","id">>)

\* One annotation and one CHIR body. miss models a failing collection or
\* target equality check. sig is compared after removing the receiver.
Kinds == {"entry","exit","replace"}
AspectInit ==
    \E k \in Kinds, miss \in {"none","mixed","body","pkg","method","static","sig"},
       outer \in {"same","base","other"}, rec \in BOOLEAN, n \in 0..2 :
       s = [tag |-> "aspect", k |-> k, miss |-> miss, outer |-> outer,
            rec |-> rec, n |-> n, pc |-> 0, calls |-> <<>>]
\* Target has two CHIR parameters. A replacement also receives original.
AspectStep ==
    IF s.pc = 0 THEN
      LET collected == s.miss # "mixed" /\ (s.k # "replace" \/ s.n > 0)
          ok == /\ collected /\ s.miss \notin {"body","pkg","method","static","sig"}
                /\ (s.outer = "same" \/ (s.rec /\ s.outer = "base"))
                /\ (s.n = 0 \/ s.n = 2)
      IN s' = [s EXCEPT !.pc = IF ok THEN 1 ELSE 5]
    ELSE IF s.pc \in 1..4 THEN
      LET site == <<"start","lambdaExit","exit1","exit2">>[s.pc]
          apply == IF s.k = "exit" THEN s.pc >= 3 ELSE s.pc = 1
          event == IF s.k = "replace" THEN "wrapper(original)" ELSE site
      IN s' = [s EXCEPT !.pc = @+1, !.calls = IF apply THEN Append(@,event) ELSE @]
    ELSE UNCHANGED s
Advice == IF s.tag # "aspect" THEN TRUE ELSE
    LET reject == s.miss # "none" \/ s.n = 1 \/ s.outer = "other"
                  \/ (s.k = "replace" /\ s.n = 0)
                  \/ (s.outer = "base" /\ ~s.rec)
        want == CASE reject -> <<>> [] s.k = "entry" -> <<"start">>
                  [] s.k = "exit" -> <<"exit1","exit2">>
                  [] OTHER -> <<"wrapper(original)">>
    IN /\ s.calls = SubSeq(want,1,Len(s.calls))
       /\ (s.pc = 5 => s.calls = want)

\* Constructor with a $pre snapshot and a throws clause. One gate read
\* after super. Model supported bare return and fallthrough separately.
CtorInit ==
    \E en,pre,post,active \in BOOLEAN, path \in {"return","fall","throw"} :
      s = [tag |-> "ctor", en |-> en, pre |-> pre, post |-> post,
           active |-> active, path |-> path, pc |-> "gate", events |-> <<"super">>]
Goto(p,e) == s' = [s EXCEPT !.pc = p, !.events = Append(@,e)]
CtorStep ==
    CASE s.pc = "gate" -> Goto(IF s.en THEN "require" ELSE "body","gate")
      [] s.pc = "require" -> Goto(IF s.pre THEN "snap" ELSE "done","requires")
      [] s.pc = "snap" -> Goto("body","snapshot")
      [] s.pc = "body" -> Goto(IF ~s.en \/ s.path = "throw" THEN "done"
                                ELSE "normal",s.path)
      [] s.pc = "normal" -> Goto(IF s.active THEN "done" ELSE "post","throws")
      [] s.pc = "post" -> Goto("done",IF s.post THEN "ensures" ELSE "postFailure")
      [] OTHER -> UNCHANGED s
Guards == IF s.tag # "ctor" THEN TRUE ELSE
    LET tail == CASE ~s.en \/ s.path = "throw" -> <<>>
                  [] s.active -> <<"throws">>
                  [] OTHER -> <<"throws", IF s.post THEN "ensures" ELSE "postFailure">>
        trace == <<"super","gate">> \o
            (IF ~s.en THEN <<s.path>> ELSE IF ~s.pre THEN <<"requires">>
             ELSE <<"requires","snapshot",s.path>> \o tail)
    IN /\ s.events = SubSeq(trace,1,Len(s.events))
       /\ (s.pc = "done" => s.events = trace)

\* POSIX once-selection. Numbers denote successful open references, not
\* pointer values. A fallback alias gets a second slot but no new credit.
H == {1,2}
LoaderInit ==
    s = [tag |-> "loader", phase |-> "cold", configured |-> FALSE,
         slots |-> <<0,0>>, owns |-> {}, opened |-> 0, closed |-> 0,
         cache |-> 0, users |-> 0, result |-> 0]
Install(refs) ==
    LET c == IF 1 \in refs THEN 1 ELSE 2
        l == IF 2 \in refs THEN 2 ELSE 1
    IN s' = [s EXCEPT !.phase = "dl", !.slots = <<c,l>>, !.owns = refs,
                       !.opened = @ + Cardinality(refs)]
Select ==
    \/ s.phase = "cold" /\ ~s.configured /\ s' = [s EXCEPT !.configured = TRUE]
    \/ s.phase = "cold" /\ s' = [s EXCEPT !.phase = "main"]
    \/ s.phase = "cold" /\ Install(H)
    \/ s.phase = "cold" /\ \E partial \in 0..1 :
         s' = [s EXCEPT !.phase = IF s.configured THEN "absent" ELSE "fallback",
                         !.opened = partial, !.closed = partial]
    \/ s.phase = "fallback" /\ Install({1})
    \/ s.phase = "fallback" /\ Install({2})
    \/ s.phase = "fallback" /\ Install(H)
    \/ s.phase = "fallback" /\ s' = [s EXCEPT !.phase = "absent"]
Resolve(k,hits) ==
    LET a == s.slots[k] b == s.slots[3-k]
    IN CASE s.cache # 0 -> s.cache
         [] s.phase = "main" -> IF 3 \in hits THEN 3 ELSE 0
         [] s.phase = "absent" -> 0
         [] a \in hits -> a
         [] b # a /\ b \in hits -> b
         [] OTHER -> 0
Lookup ==
    /\ s.users < 2
    /\ \E k \in H, hits \in SUBSET {1,2,3} :
         LET r == Resolve(k,hits)
         IN s' = [s EXCEPT !.result = r, !.cache = IF @ = 0 THEN r ELSE @,
                  !.users = IF r = 0 THEN @ ELSE @+1]
Shutdown ==
    /\ s.users = 0
    /\ s' = [s EXCEPT !.phase = "dead", !.slots = <<0,0>>, !.owns = {},
             !.closed = @ + (IF Fault = "alias" /\ s.phase = "dl"
                              THEN 2 ELSE Cardinality(s.owns)), !.result = 0]
LoaderStep ==
    CASE s.phase \in {"cold","fallback"} -> Select
      [] s.phase = "dead" -> UNCHANGED s
      [] OTHER -> Lookup \/ Shutdown \/
                 (s.users > 0 /\ s' = [s EXCEPT !.users = @-1])
Ownership == IF s.tag # "loader" THEN TRUE ELSE
    /\ s.opened = s.closed + Cardinality(s.owns)
    /\ IF s.phase = "dl" THEN
         /\ s.owns # {} /\ \A k \in H : s.slots[k] \in s.owns
         /\ \A k \in s.owns : s.slots[k] = k
       ELSE s.slots = <<0,0>> /\ s.owns = {}
Calls == IF s.tag # "loader" THEN TRUE ELSE
    /\ s.users \in 0..2
    /\ (s.users > 0 => s.cache # 0 /\ s.phase \in {"main","dl"})
    /\ (s.phase = "dead" => s.users = 0 /\ s.result = 0)
    /\ (s.phase # "dead" => s.cache \in ({0} \cup s.owns \cup
                                    (IF s.phase = "main" THEN {3} ELSE {})))
    /\ (s.result # 0 => s.result = s.cache)

TypeOK ==
    CASE s.tag = "tree" -> s.i \in 0..6 /\ Len(s.out) <= Len(s.leaves)
      [] s.tag = "aspect" -> s.k \in Kinds /\ s.pc \in 0..5
      [] s.tag = "ctor" -> s.pc \in {"gate","require","snap","body","normal","post","done"}
      [] s.tag = "loader" ->
           /\ s.phase \in {"cold","fallback","dl","main","absent","dead"}
           /\ s.owns \subseteq H /\ s.slots \in [1..2 -> 0..2]
           /\ s.cache \in 0..3 /\ s.result \in 0..3
           /\ s.closed \in 0..3 /\ s.opened \in 0..3
           /\ (s.configured => s.phase # "fallback")
      [] OTHER -> FALSE

Init == TreeInit \/ AspectInit \/ CtorInit \/ LoaderInit
Next == CASE s.tag = "tree" -> TreeStep [] s.tag = "aspect" -> AspectStep
          [] s.tag = "ctor" -> CtorStep [] s.tag = "loader" -> LoaderStep
=============================================================================
