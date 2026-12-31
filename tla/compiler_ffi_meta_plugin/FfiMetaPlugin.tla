-------------------------- MODULE FfiMetaPlugin --------------------------
EXTENDS Naturals, Sequences

\* Independent APIs. Choose a scenario, never impose a pipeline between them.
\* Fault 1..4 enables one erroneous transition for a negative control.
CONSTANT Fault
VARIABLE s

Tokens == 1..2
Registry == [api |-> "host", opened |-> {}, live |-> {},
             count |-> [t \in Tokens |-> 0], ok |-> {}, loaded |-> {}]
\* Each lock-protected update is atomic. entry runs outside the lock.
HostNext ==
  \/ \E t \in Tokens \ s.opened :
        s' = [s EXCEPT !.opened = @ \cup {t}, !.live = @ \cup {t}]
  \/ \E t \in Tokens :
        IF t \in s.live /\ (s.count[t] = 0 \/ Fault = 1)
        THEN s' = [s EXCEPT !.count[t] = @ + 1]
        ELSE s' = s
  \/ \E t \in s.live, success \in BOOLEAN :
        s' = [s EXCEPT !.live = @ \ {t},
                       !.ok = IF success THEN @ \cup {t} ELSE @,
                       !.loaded = IF success /\ s.count[t] = 1 THEN @ \cup {t} ELSE @]
HostSafe ==
  /\ s.live \subseteq s.opened /\ s.ok \subseteq (s.opened \ s.live)
  /\ s.count \in [Tokens -> 0..1]
  /\ \A t \in Tokens \ s.opened : s.count[t] = 0
  /\ s.loaded = {t \in s.ok : s.count[t] = 1}

\* 0 describe, 1 parse, 2 sema, 3 pre, 4 post, 5 unknown.
\* Two distinguishable hooks per nonempty list. One lowering registration
\* populates both lists. Output 16 is a sentinel for no descriptor.
Bit(i) == <<1,2,4,8>>[i]
Has(m,i) == (m \div Bit(i)) % 2 = 1
Request(m,k) == [api |-> "sdk", mask |-> m, stage |-> k, reg |-> 0,
                 built |-> 0, calls |-> <<>>, result |-> "open", descriptor |-> 16]
Delta(m,r) == CASE r = 0 -> m % 2
                [] r = 1 -> ((m \div 2) % 2) * 2
                [] OTHER -> (m \div 4) * 4
DispatchNext ==
  IF s.result /= "open" THEN s' = s
  ELSE IF s.reg < 3 THEN
      s' = [s EXCEPT !.reg = @+1, !.built = @ + Delta(s.mask,s.reg)]
  ELSE IF s.stage = 0 THEN
      s' = [s EXCEPT !.result = "describe", !.descriptor = s.built]
  ELSE IF s.stage = 5 THEN s' = [s EXCEPT !.result = "error"]
  ELSE LET k == IF Fault = 2 /\ s.stage = 3 THEN 4 ELSE s.stage
       IN IF Has(s.built,k) /\ Len(s.calls) < 2
          THEN s' = [s EXCEPT !.calls = Append(@, <<k,Len(@)+1>>)]
          ELSE s' = [s EXCEPT !.result = "plan"]
ExpectedHooks(m,k) ==
    IF k \in 1..4 THEN IF Has(m,k) THEN << <<k,1>>, <<k,2>> >> ELSE <<>>
    ELSE <<>>
Prefix(a,b) == Len(a) <= Len(b) /\ a = SubSeq(b,1,Len(a))
DispatchSafe ==
  LET wanted == ExpectedHooks(s.mask,s.stage) IN
  /\ s.reg \in 0..3 /\ s.built = s.mask % <<1,2,4,16>>[s.reg+1]
  /\ Prefix(s.calls,wanted)
  /\ s.descriptor = IF s.result = "describe" THEN s.mask ELSE 16
  /\ s.reg < 3 => (s.calls = <<>> /\ s.result = "open")
  /\ s.result /= "open" =>
       /\ s.result = CASE s.stage = 0 -> "describe" [] s.stage = 5 -> "error" [] OTHER -> "plan"
       /\ s.calls = wanted

\* Callback order determines transform order. IDs 0,3 have valid bodies,
\* 1 is absent, 2 has ARENA_INVALID_ID. Event 4 denotes the whole package.
Passes(order) == [api |-> "chir", order |-> order, queue |-> <<>>,
                  pass |-> 1, id |-> 0, trace |-> <<>>, status |-> "open"]
PassNext ==
  IF s.status /= "open" THEN s' = s
  ELSE IF Len(s.queue) < 3 THEN
      s' = [s EXCEPT !.queue = Append(@,s.order[Len(@)+1])]
  ELSE IF s.pass > 3 THEN s' = [s EXCEPT !.status = "ok"]
  ELSE LET f == s.queue[s.pass]
           visit == f = "pkg" \/ (f = "fn" /\ (s.id \in {0,3} \/ (Fault = 3 /\ s.id = 2)))
           event == IF f = "pkg" THEN 4 ELSE s.id
           more == f = "fn" /\ s.id < 3
       IN \/ s' = [s EXCEPT !.trace = IF visit THEN Append(@,event) ELSE @,
                            !.pass = IF more THEN @ ELSE @+1,
                            !.id = IF more THEN @+1 ELSE 0]
          \/ /\ visit
             /\ s' = [s EXCEPT !.status = "failed"]
PassSafe ==
  LET wanted == IF s.order[1] = "pkg" THEN <<4,0,3>> ELSE <<0,3,4>> IN
  /\ Prefix(s.queue,s.order) /\ Prefix(s.trace,wanted)
  /\ Len(s.queue) < 3 => (s.trace = <<>> /\ s.pass = 1)
  /\ s.status = "ok" => (s.trace = wanted /\ s.pass = 4)
  /\ s.status = "failed" => Len(s.trace) < 3

\* Representative fully resolved types. OptRef is a mirror/foreign class,
\* Bytes is Array<UInt8>, Nested is Option<Option<Int32>>. Ordinary functions.
Backends == {"Java","ObjC","ArkTS","WasmJS"}
Kinds == {"Unit","Int32","UInt32","OptRef","Bytes","Nested","Nothing","Bad"}
Boundary(b,t,out) == [api |-> "ffi", backend |-> b, ty |-> t, output |-> out,
                       phase |-> "pending", repr |-> "none"]
Eligible(b,t,out) ==
  CASE t = "Unit" -> out \/ b = "ArkTS" \/ Fault = 4
    [] t = "UInt32" -> b /= "Java"
    [] t = "Bytes" -> b \in {"ArkTS","WasmJS"}
    [] t = "Nested" -> b = "WasmJS"
    [] t = "Nothing" -> b = "ArkTS" /\ out
    [] OTHER -> t \in {"Int32","OptRef"}
Marshal(b,t) ==
  CASE t = "Unit" -> IF b = "ArkTS" THEN "undefined" ELSE "void"
    [] t = "Nothing" -> "throw"
    [] t = "OptRef" -> CASE b = "Java" -> "jobject" [] b = "ObjC" -> "retained"
                         [] b = "ArkTS" -> "nullable" [] OTHER -> "descriptor"
    [] t \in {"Nested","Bytes"} -> IF b = "ArkTS" THEN "copy" ELSE "descriptor"
    [] OTHER -> IF b = "ArkTS" THEN "number" ELSE "word"
BoundaryNext ==
  CASE s.phase = "pending" ->
            s' = [s EXCEPT !.phase = IF Eligible(s.backend,s.ty,s.output) THEN "checked" ELSE "reject"]
    [] s.phase = "checked" ->
            s' = [s EXCEPT !.phase = "sent", !.repr = Marshal(s.backend,s.ty)]
    [] OTHER -> s' = s
BoundarySafe ==
  LET b == s.backend
      allowed == (CASE b = "Java" -> {"Int32","OptRef"}
                    [] b = "ObjC" -> {"Int32","UInt32","OptRef"}
                    [] b = "ArkTS" -> {"Unit","Int32","UInt32","OptRef","Bytes"}
                    [] OTHER -> {"Int32","UInt32","OptRef","Bytes","Nested"})
                 \cup (IF s.output THEN IF b = "ArkTS" THEN {"Unit","Nothing"} ELSE {"Unit"} ELSE {})
  IN /\ s.phase /= "pending" => ((s.ty \in allowed) = (s.phase /= "reject"))
     /\ (s.phase = "sent") = (s.repr /= "none")
     /\ s.repr = "retained" => (b = "ObjC" /\ s.ty = "OptRef")
     /\ s.repr = "descriptor" => (b = "WasmJS" /\ s.ty \in {"OptRef","Nested","Bytes"})
     /\ s.repr = "void" => (s.output /\ b /= "ArkTS" /\ s.ty = "Unit")
     /\ s.repr = "undefined" => (s.ty = "Unit" /\ b = "ArkTS")
     /\ s.repr = "throw" => (s.output /\ s.ty = "Nothing" /\ b = "ArkTS")
     /\ s.repr = "jobject" => (s.ty = "OptRef" /\ b = "Java")
     /\ s.repr = "nullable" => (s.ty = "OptRef" /\ b = "ArkTS")
     /\ s.repr = "copy" => (s.ty = "Bytes" /\ b = "ArkTS")
     /\ s.repr \in {"word","number"} =>
             (s.ty \in {"Int32","UInt32"} /\ ((s.repr = "number") = (b = "ArkTS")))

Init == \/ s = Registry
        \/ \E m \in 0..15, k \in 0..5 : s = Request(m,k)
        \/ \E o \in {<<"fn","skip","pkg">>, <<"pkg","skip","fn">>} : s = Passes(o)
        \/ \E b \in Backends, t \in Kinds, out \in BOOLEAN : s = Boundary(b,t,out)
Next == CASE s.api = "host" -> HostNext
          [] s.api = "sdk" -> DispatchNext
          [] s.api = "chir" -> PassNext
          [] s.api = "ffi" -> BoundaryNext
Safety == CASE s.api = "host" -> HostSafe
            [] s.api = "sdk" -> DispatchSafe
            [] s.api = "chir" -> PassSafe
            [] s.api = "ffi" -> BoundarySafe
=============================================================================
